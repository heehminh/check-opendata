"""컬럼 정의 규칙: 포털이 게시한 '데이터 항목(컬럼) 정보'와 실제 값 대조.

포털 정의가 없는 데이터셋에서는 아무것도 하지 않는다.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from app.db.models import Severity
from app.validation.base import IssueRecord, Rule, ValidationContext
from app.validation.column_spec import ColumnSpec, SpecType
from app.validation.registry import register
from app.validation.values import is_missing_token

_NUMERIC_PLAIN = re.compile(r"^[+-]?(\d+(\.\d+)?|\.\d+)$")
_NUMERIC_COMMA = re.compile(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$")
_DIGIT_MASK = re.compile(r"^[9.]+$")  # 9 = 숫자 한 자리, '.' = 소수점


def _digits(value: str) -> int:
    return sum(ch.isdigit() for ch in value)


@register
class ColumnStructureRule(Rule):
    code = "C001"
    title = "컬럼 구성 불일치"
    description = "포털 '데이터 항목(컬럼) 정보'에 정의된 컬럼과 파일의 컬럼(헤더)을 비교합니다."
    severity = Severity.WARNING
    category = "meta"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        specs = ctx.column_specs
        if not specs.available:
            return
        for spec in specs.unmatched_specs:
            yield self.issue(f"포털 컬럼 정의에 있는 '{spec.name}' 컬럼이 파일에 없습니다 (컬럼명이 다르거나 누락).",
                             value=spec.name)
        for i in specs.unmatched_columns:
            name = ctx.table.header[i]
            yield self.issue(f"'{name}' 컬럼은 포털 컬럼 정의에 없습니다.", col=i, ctx=ctx, value=name)


@register
class SpecDataTypeRule(Rule):
    code = "C002"
    title = "정의된 데이터타입 불일치"
    description = "포털에 숫자형(NUMERIC)으로 정의된 컬럼에 숫자가 아닌 값이 있는지 확인합니다."
    severity = Severity.ERROR
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for i, spec in ctx.column_specs.by_index.items():
            if spec.data_type != SpecType.NUMERIC:
                continue
            for r, raw in enumerate(ctx.table.column_values(i)):
                v = raw.strip()
                if not v or _NUMERIC_PLAIN.match(v):
                    continue
                if _NUMERIC_COMMA.match(v):
                    yield self.issue(f"'{spec.name}' 은(는) 숫자형(NUMERIC)인데 천단위 쉼표가 들어 있습니다.",
                                     row=r, col=i, ctx=ctx, value=raw, severity=Severity.WARNING)
                elif is_missing_token(v):
                    yield self.issue(f"'{spec.name}' 은(는) 숫자형(NUMERIC)인데 결측을 '{v}' 로 표기했습니다.",
                                     row=r, col=i, ctx=ctx, value=raw, severity=Severity.WARNING)
                else:
                    yield self.issue(f"'{spec.name}' 은(는) 포털에 숫자형(NUMERIC)으로 정의돼 있는데 숫자가 아닙니다.",
                                     row=r, col=i, ctx=ctx, value=raw)


@register
class SpecMaxLengthRule(Rule):
    code = "C003"
    title = "정의된 최대길이 초과"
    description = (
        "포털에 정의된 최대길이를 넘는 값을 찾습니다. "
        "문자형은 글자 수, 숫자형은 자릿수(부호·소수점·쉼표 제외)로 셉니다."
    )
    severity = Severity.ERROR
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for i, spec in ctx.column_specs.by_index.items():
            if not spec.max_length or spec.data_type == SpecType.OTHER:
                continue
            numeric = spec.data_type == SpecType.NUMERIC
            for r, raw in enumerate(ctx.table.column_values(i)):
                v = raw.strip()
                if not v or (numeric and not (_NUMERIC_PLAIN.match(v) or _NUMERIC_COMMA.match(v))):
                    continue  # 숫자가 아닌 값은 C002 에서 처리
                size = _digits(v) if numeric else len(v)
                if size > spec.max_length:
                    unit = "자리" if numeric else "자"
                    yield self.issue(
                        f"'{spec.name}' 의 최대길이는 {spec.max_length}{unit}인데 이 값은 {size}{unit}입니다.",
                        row=r, col=i, ctx=ctx, value=raw,
                    )


@register
class SpecFormatRule(Rule):
    code = "C004"
    title = "정의된 표현방식 불일치"
    description = (
        "포털에 정의된 표현방식과 값의 형식을 비교합니다. '9' 마스크는 자릿수 상한으로 봅니다 "
        "(예: '9999999' = 정수 최대 7자리, '999.999' = 정수 3자리·소수 3자리까지, 소수점이 없으면 정수만). "
        "YYYY 는 4자리 연도, MM 은 01~12 월입니다. 그 밖의 설명형 표현방식은 검사하지 않습니다."
    )
    severity = Severity.WARNING
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for i, spec in ctx.column_specs.by_index.items():
            matcher = _format_matcher(spec)
            if matcher is None:
                continue
            numeric = spec.data_type == SpecType.NUMERIC
            for r, raw in enumerate(ctx.table.column_values(i)):
                v = raw.strip()
                if not v or is_missing_token(v):
                    continue
                if numeric and not (_NUMERIC_PLAIN.match(v) or _NUMERIC_COMMA.match(v)):
                    continue  # 숫자형인데 숫자가 아닌 값은 C002 에서 한 번만 표시
                if not matcher.check(v):
                    yield self.issue(
                        f"'{spec.name}' 의 표현방식은 '{spec.format}'({matcher.label}) 인데 이 값은 맞지 않습니다.",
                        row=r, col=i, ctx=ctx, value=raw,
                    )


@dataclass(frozen=True)
class _FormatMatcher:
    check: Callable[[str], bool]
    label: str  # 사람이 읽는 설명 (예: '정수 최대 7자리')


def _digit_mask_limits(alternatives: list[str]) -> tuple[int, int]:
    """'9' 마스크들 → (정수 최대 자릿수, 소수 최대 자릿수). 실제 데이터상 마스크는 '정확히'가 아닌 '최대' 자릿수."""
    max_int = max_frac = 0
    for a in alternatives:
        int_part, _, frac_part = a.partition(".")
        max_int, max_frac = max(max_int, len(int_part)), max(max_frac, len(frac_part))
    return max_int, max_frac


def _format_matcher(spec: ColumnSpec) -> _FormatMatcher | None:
    fmt = (spec.format or "").replace(" ", "")
    if not fmt:
        return None
    if fmt == "YYYY":
        return _FormatMatcher(lambda v: bool(re.fullmatch(r"\d{4}", v)), "4자리 연도")
    if fmt == "MM":
        return _FormatMatcher(lambda v: bool(re.fullmatch(r"0[1-9]|1[0-2]", v)), "01~12 월")
    alternatives = fmt.split("|")
    if all(_DIGIT_MASK.match(a) for a in alternatives):
        max_int, max_frac = _digit_mask_limits(alternatives)

        def check(v: str) -> bool:
            m = re.fullmatch(r"[+-]?(\d*)(?:\.(\d+))?", v.replace(",", ""))
            return bool(m) and len(m.group(1)) <= max_int and len(m.group(2) or "") <= max_frac

        label = f"정수 최대 {max_int}자리" + (f", 소수 {max_frac}자리까지" if max_frac else ", 소수 불가")
        return _FormatMatcher(check, label)
    return None  # 설명형 표현방식(예: 'WGS84 좌표계…')은 기계적으로 검사하지 않음
