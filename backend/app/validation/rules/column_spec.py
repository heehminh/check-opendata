"""컬럼 정의 규칙: 포털이 게시한 '데이터 항목(컬럼) 정보'와 실제 값 대조.

포털 정의가 없는 데이터셋에서는 아무것도 하지 않는다.

정의와 다른 값이 컬럼의 소수면 '데이터 오류'로 보고 셀마다 표시한다.
컬럼 값의 과반(settings.spec_definition_ratio)이 정의와 다르면 데이터가 아니라 정의(또는 파일 전체의
표기 형식)가 틀린 것으로 보고, 셀마다 표시하지 않고 컬럼 단위 이슈 1건과 수정 제안(ctx.spec_fixes)을 낸다.
(예: '집계일자' 최대길이 5 로 정의 → 값 전부가 '2023-01-01'(10자) → 최대길이 10 으로 정의 수정)

최대길이(C003)·숫자 자릿수 표현방식(C004)은 기준이 더 넓다. 정의보다 길 뿐 형식이 정상인 값은 원본에 실제로
있는 값이라 대개 정의가 좁은 것이므로, 위반이 settings.spec_overflow_min_ratio(5%) 이상이거나 같은 위반값이
settings.spec_overflow_repeat(2)번 이상 반복되거나 위반이 settings.spec_overflow_min_count(100)건 이상이어도
정의 문제로 본다. (예: TIDS '총량수' 최대길이 1 →
'10' 265건·'20' 200건, 46.5%) 드물고 서로 다른 위반만 데이터 오류로 셀마다 표시한다.
"""

import re
from collections import Counter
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

DEFINITION_TAG = "[컬럼 정의 수정 필요]"
FORMAT_TAG = "[표기 형식 일괄 수정 필요]"
COLUMN_WIDE_VARIANT = "column-wide"  # 컬럼 단위 이슈를 셀 이슈와 구분 (검토해제 지문에 포함)


def _digits(value: str) -> int:
    return sum(ch.isdigit() for ch in value)


def _is_number(v: str) -> bool:
    return bool(_NUMERIC_PLAIN.match(v) or _NUMERIC_COMMA.match(v))


def _pct(part: int, whole: int) -> str:
    return f"{part / whole:.0%}" if whole else "0%"


def _examples(values: list[str], limit: int = 3) -> str:
    distinct = list(dict.fromkeys(v.strip() for v in values))[:limit]
    return ", ".join(f"'{v}'" for v in distinct)


def _shape(value: str) -> str:
    """값의 형식 모양: 숫자 → 9, 영문 → A, 한글 → 가 (예: '2023-01-01' → '9999-99-99')."""
    out = []
    for ch in value.strip():
        if ch.isdigit():
            out.append("9")
        elif "가" <= ch <= "힣":
            out.append("가")
        elif ch.isascii() and ch.isalpha():
            out.append("A")
        else:
            out.append(ch)
    return "".join(out)


def _column_wide(ctx: ValidationContext, violations: int, checked: int) -> bool:
    """정의와 다른 값이 컬럼의 과반이면 데이터가 아니라 정의·형식의 문제로 본다."""
    return checked > 0 and violations / checked >= ctx.settings.spec_definition_ratio


def _overflow_reason(ctx: ValidationContext, bad: list[str], checked: int) -> str | None:
    """C003·C004: 정의보다 긴 값들이 정의 문제로 보이면 판단 근거 문장, 데이터 오류로 보이면 None.

    과반이 넘거나, 같은 위반값이 spec_overflow_repeat 번 이상 반복되거나, 위반이 spec_overflow_min_ratio 이상이거나
    spec_overflow_min_count 건 이상.
    """
    if not bad or not checked:
        return None
    n = len(bad)
    if n / checked >= ctx.settings.spec_definition_ratio:
        return "값 대부분이 정의와 맞지 않아"
    value, count = Counter(v.strip() for v in bad).most_common(1)[0]
    if count >= ctx.settings.spec_overflow_repeat:
        return f"같은 값이 반복돼(예: '{value}' {count:,}건) 입력 실수가 아니라 원래 있는 값으로 보여"
    if n / checked >= ctx.settings.spec_overflow_min_ratio:
        return f"{_pct(n, checked)}나 돼 드문 입력 실수로 보기 어려워"
    if n >= ctx.settings.spec_overflow_min_count:
        return f"{n:,}건이나 돼 입력 실수로 보기 어려워"
    return None


def _record_fix(ctx: ValidationContext, rule: str, col: int, spec: ColumnSpec, *, kind: str, field: str,
                current: str, suggested: str, violations: int, checked: int) -> None:
    ctx.spec_fixes.append({
        "rule": rule, "column": spec.name, "column_index": col,
        "kind": kind,  # definition: 포털 컬럼 정의 수정 / format: 파일 표기 형식 일괄 수정
        "field": field, "current": current, "suggested": suggested,
        "violations": violations, "checked": checked,
    })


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
    description = (
        "포털에 숫자형(NUMERIC)으로 정의된 컬럼에 숫자가 아닌 값이 있는지 확인합니다. "
        "컬럼 값의 과반이 숫자가 아니면 정의(또는 파일 표기 형식)를 고칠 문제로 보고 컬럼 단위로 1건만 표시합니다."
    )
    severity = Severity.ERROR
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for i, spec in ctx.column_specs.by_index.items():
            if spec.data_type != SpecType.NUMERIC:
                continue
            values = ctx.table.column_values(i)
            text: list[tuple[int, str]] = []
            comma: list[tuple[int, str]] = []
            missing: list[tuple[int, str]] = []
            checked = 0
            for r, raw in enumerate(values):
                v = raw.strip()
                if not v:
                    continue
                checked += 1
                if _NUMERIC_PLAIN.match(v):
                    continue
                if _NUMERIC_COMMA.match(v):
                    comma.append((r, raw))
                elif is_missing_token(v):
                    missing.append((r, raw))
                else:
                    text.append((r, raw))

            if _column_wide(ctx, len(text) + len(comma) + len(missing), checked):
                yield self._column_issue(ctx, i, spec, values, text, comma, missing, checked)
                continue
            for r, raw in comma:
                yield self.issue(f"'{spec.name}' 은(는) 숫자형(NUMERIC)인데 천단위 쉼표가 들어 있습니다.",
                                 row=r, col=i, ctx=ctx, value=raw, severity=Severity.WARNING,
                                 suggestion=raw.strip().replace(",", ""))
            for r, raw in missing:
                yield self.issue(f"'{spec.name}' 은(는) 숫자형(NUMERIC)인데 결측을 '{raw.strip()}' 로 표기했습니다.",
                                 row=r, col=i, ctx=ctx, value=raw, severity=Severity.WARNING, suggestion="")
            for r, raw in text:
                yield self.issue(f"'{spec.name}' 은(는) 포털에 숫자형(NUMERIC)으로 정의돼 있는데 숫자가 아닙니다.",
                                 row=r, col=i, ctx=ctx, value=raw)

    def _column_issue(self, ctx: ValidationContext, i: int, spec: ColumnSpec, values: list[str],
                      text: list[tuple[int, str]], comma: list[tuple[int, str]],
                      missing: list[tuple[int, str]], checked: int) -> IssueRecord:
        kind, found = max((("text", text), ("comma", comma), ("missing", missing)), key=lambda kv: len(kv[1]))
        n = len(found)
        examples = _examples([raw for _, raw in found])
        share = f"값의 {_pct(n, checked)}({n:,}/{checked:,}건)"
        if kind == "text":
            longest = max(len(v.strip()) for v in values if v.strip())
            suggested = f"가변문자형(VARCHAR), 최대길이 {longest}"
            _record_fix(ctx, self.code, i, spec, kind="definition", field="데이터타입",
                        current=spec.data_type_label or "숫자형(NUMERIC)", suggested=suggested,
                        violations=n, checked=checked)
            return self.issue(
                f"{DEFINITION_TAG} '{spec.name}' 은(는) 숫자형(NUMERIC)으로 정의돼 있지만 {share}가 숫자가 아닙니다 "
                f"(예: {examples}). 데이터가 아니라 정의가 실제 값과 맞지 않는 것으로 보여요 — "
                f"데이터타입을 '{suggested}' 로 수정하는 것을 권장합니다.",
                col=i, ctx=ctx, value=examples, variant=COLUMN_WIDE_VARIANT,
            )
        if kind == "comma":
            _record_fix(ctx, self.code, i, spec, kind="format", field="표기 형식", current="천단위 쉼표 (예: 1,234)",
                        suggested="쉼표 없는 숫자 (예: 1234)", violations=n, checked=checked)
            return self.issue(
                f"{FORMAT_TAG} '{spec.name}' 은(는) {share}가 천단위 쉼표 표기입니다 (예: {examples}). "
                "숫자형(NUMERIC) 정의에 맞게 쉼표를 뺀 숫자로 파일을 일괄 변환하는 것을 권장합니다.",
                col=i, ctx=ctx, value=examples, severity=Severity.WARNING, variant=COLUMN_WIDE_VARIANT,
            )
        _record_fix(ctx, self.code, i, spec, kind="format", field="결측 표기", current=examples,
                    suggested="빈칸", violations=n, checked=checked)
        return self.issue(
            f"{FORMAT_TAG} '{spec.name}' 은(는) {share}가 결측 표기({examples})입니다. "
            "숫자형(NUMERIC) 컬럼의 결측은 빈칸으로 일괄 변경하는 것을 권장합니다.",
            col=i, ctx=ctx, value=examples, severity=Severity.WARNING, variant=COLUMN_WIDE_VARIANT,
        )


@register
class SpecMaxLengthRule(Rule):
    code = "C003"
    title = "정의된 최대길이 초과"
    description = (
        "포털에 정의된 최대길이를 넘는 값을 찾습니다. "
        "문자형은 글자 수, 숫자형은 자릿수(부호·소수점·쉼표 제외)로 셉니다. "
        "정의보다 긴 값이 컬럼의 5% 이상 또는 100건 이상이거나 같은 값이 반복되면(원래 있는 값) "
        "정의를 고칠 문제로 보고 "
        "컬럼 단위로 1건만 표시합니다(실제 최대 길이로 수정 제안). 드물고 서로 다른 값만 셀마다 표시합니다."
    )
    severity = Severity.ERROR
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for i, spec in ctx.column_specs.by_index.items():
            if not spec.max_length or spec.data_type == SpecType.OTHER:
                continue
            numeric = spec.data_type == SpecType.NUMERIC
            unit = "자리" if numeric else "자"
            sizes: list[int] = []
            over: list[tuple[int, str, int]] = []
            for r, raw in enumerate(ctx.table.column_values(i)):
                v = raw.strip()
                if not v or (numeric and not _is_number(v)):
                    continue  # 숫자가 아닌 값은 C002 에서 처리
                size = _digits(v) if numeric else len(v)
                sizes.append(size)
                if size > spec.max_length:
                    over.append((r, raw, size))

            reason = _overflow_reason(ctx, [raw for _, raw, _ in over], len(sizes))
            if reason:
                longest = max(sizes)
                _record_fix(ctx, self.code, i, spec, kind="definition", field="최대길이",
                            current=str(spec.max_length), suggested=str(longest),
                            violations=len(over), checked=len(sizes))
                examples = _examples([raw for _, raw, _ in over])
                share = f"값의 {_pct(len(over), len(sizes))}({len(over):,}/{len(sizes):,}건)"
                yield self.issue(
                    f"{DEFINITION_TAG} '{spec.name}' 의 최대길이는 {spec.max_length}{unit}로 정의돼 있지만 {share}가 "
                    f"이보다 깁니다 (실제 최대 {longest}{unit}, 예: {examples}). {reason} 데이터가 아니라 정의가 "
                    f"실제 값과 맞지 않는 것으로 보여요 — 최대길이를 {longest} 이상으로 수정하는 것을 권장합니다 "
                    "(운영 중 더 긴 값이 나올 수 있으니 여유 있게).",
                    col=i, ctx=ctx, value=examples, variant=COLUMN_WIDE_VARIANT,
                )
                continue
            for r, raw, size in over:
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
        "YYYY 는 4자리 연도, MM 은 01~12 월입니다. 그 밖의 설명형 표현방식은 검사하지 않습니다. "
        "컬럼 값의 과반이 맞지 않으면 표현방식을 고칠 문제로 보고 "
        "컬럼 단위로 1건만 표시합니다(실제 값 형식으로 수정 제안). 숫자 자릿수 마스크는 최대길이처럼 "
        "위반이 5% 이상 또는 100건 이상이거나 같은 값이 반복돼도 정의 문제로 봅니다."
    )
    severity = Severity.WARNING
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for i, spec in ctx.column_specs.by_index.items():
            matcher = _format_matcher(spec)
            if matcher is None:
                continue
            numeric = spec.data_type == SpecType.NUMERIC
            checked: list[str] = []
            bad: list[tuple[int, str]] = []
            for r, raw in enumerate(ctx.table.column_values(i)):
                v = raw.strip()
                if not v or is_missing_token(v):
                    continue
                if numeric and not _is_number(v):
                    continue  # 숫자형인데 숫자가 아닌 값은 C002 에서 한 번만 표시
                checked.append(v)
                if not matcher.check(v):
                    bad.append((r, raw))

            # 정의 문제로 볼 근거가 되는 위반(wide). 숫자 자릿수 마스크에서 과반이 아니면,
            # 자릿수만 넘친 숫자만 근거로 삼는다. 숫자가 아닌 값(문자형 컬럼의 '미정' 등)은
            # 정의가 좁은 게 아니라 형식 자체가 틀린 것이라 셀마다 표시
            wide: list[tuple[int, str]] = []
            reason: str | None = None
            if _column_wide(ctx, len(bad), len(checked)):
                wide, reason = bad, "값 대부분이 정의와 맞지 않아"
            elif matcher.digit_mask:
                wide = [(r, raw) for r, raw in bad if _is_number(raw.strip())]
                reason = _overflow_reason(ctx, [raw for _, raw in wide], len(checked))
            suggested = _suggest_format(matcher, checked, [raw for _, raw in wide]) if reason else ""
            if reason and _same_format(suggested, spec.format):
                reason = None  # 제안이 지금 정의와 같으면 정의를 고칠 문제가 아님 → 셀마다 표시
            if reason:
                share = f"값의 {_pct(len(wide), len(checked))}({len(wide):,}/{len(checked):,}건)"
                _record_fix(ctx, self.code, i, spec, kind="definition", field="표현방식",
                            current=spec.format or "", suggested=suggested,
                            violations=len(wide), checked=len(checked))
                examples = _examples([raw for _, raw in wide])
                yield self.issue(
                    f"{DEFINITION_TAG} '{spec.name}' 의 표현방식은 '{spec.format}'({matcher.label})로 정의돼 있지만 "
                    f"{share}가 맞지 않습니다 (예: {examples}). {reason} 데이터가 아니라 정의가 실제 값과 맞지 않는 "
                    f"것으로 보여요 — 표현방식을 '{suggested}' 로 수정하는 것을 권장합니다.",
                    col=i, ctx=ctx, value=examples, variant=COLUMN_WIDE_VARIANT,
                )
                # 정의 문제로 묶은 위반은 빼고, 남은 위반(숫자가 아닌 값 등)만 셀마다 표시
                in_wide = {r for r, _ in wide}
                bad = [(r, raw) for r, raw in bad if r not in in_wide]
            for r, raw in bad:
                yield self.issue(
                    f"'{spec.name}' 의 표현방식은 '{spec.format}'({matcher.label}) 인데 이 값은 맞지 않습니다.",
                    row=r, col=i, ctx=ctx, value=raw,
                )


@dataclass(frozen=True)
class _FormatMatcher:
    check: Callable[[str], bool]
    label: str  # 사람이 읽는 설명 (예: '정수 최대 7자리')
    digit_mask: bool = False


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
        return _FormatMatcher(check, label, digit_mask=True)
    return None  # 설명형 표현방식(예: 'WGS84 좌표계…')은 기계적으로 검사하지 않음


def _suggest_format(matcher: _FormatMatcher, values: list[str], bad: list[str]) -> str:
    """실제 값에 맞는 표현방식 제안. 숫자 마스크면 실제 최대 자릿수, 그 밖에는 가장 흔한 값 모양."""
    if matcher.digit_mask:
        max_int = max_frac = 0
        for v in values:
            if not _is_number(v):
                continue  # 숫자가 아닌 값('미정' 등)의 글자 수를 자릿수로 세지 않는다
            int_part, _, frac_part = v.replace(",", "").lstrip("+-").partition(".")
            max_int, max_frac = max(max_int, len(int_part)), max(max_frac, len(frac_part))
        return "9" * max(max_int, 1) + ("." + "9" * max_frac if max_frac else "")
    return Counter(_shape(v) for v in bad).most_common(1)[0][0]


def _same_format(suggested: str, current: str | None) -> bool:
    """제안한 표현방식이 지금 정의와 사실상 같은지 (숫자 마스크는 정수·소수 최대 자릿수로 비교)."""
    cur = (current or "").replace(" ", "")
    if suggested == cur:
        return True
    a, b = suggested.split("|"), cur.split("|")
    if all(_DIGIT_MASK.match(x) for x in a + b):
        return _digit_mask_limits(a) == _digit_mask_limits(b)
    return False
