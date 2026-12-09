"""값 규칙: 누락, 타입 불일치, 공백, 날짜, 표기 형식, 결측 표기."""

import re
from collections.abc import Iterator

from app.core.config import get_settings
from app.db.models import Severity
from app.validation.base import IssueRecord, Rule, ValidationContext
from app.validation.column_spec import SpecType
from app.validation.profile import ColumnProfile
from app.validation.registry import register
from app.validation.values import ValueType, is_missing_token

MAX_PLAUSIBLE_YEAR = 2100  # 계약/사용 종료일 등 먼 미래 날짜도 있으므로 넉넉하게

_TYPE_LABEL = {
    ValueType.NUMBER: "숫자",
    ValueType.DATE: "날짜",
    ValueType.DATETIME: "일시",
    ValueType.YEAR_MONTH: "연월",
    ValueType.TIME: "시각",
    ValueType.TEXT: "문자",
}
_DATE_TYPES = (ValueType.DATE, ValueType.DATETIME, ValueType.YEAR_MONTH)


def _pct(ratio: float) -> str:
    """99.5% 처럼 필요한 자리까지만 (99.0% → 99%). 100% 미만이 '100%'로 반올림되지 않게 자릿수를 늘린다."""
    for digits in range(1, 5):
        text = f"{ratio * 100:.{digits}f}"
        if ratio >= 1 or not text.startswith("100"):
            break
    return text.rstrip("0").rstrip(".") + "%"


@register
class MissingValueRule(Rule):
    code = "V001"
    title = "필수값 누락 의심"
    description = (
        "거의 다 채워진(필수로 보이는) 컬럼의 빈칸을 찾습니다. 필수 판정 기준은 전체 행 수에 따라 달라집니다: "
        + ", ".join(
            f"{'그 이상' if n is None else f'{n:,}행 이하'} {r * 100:g}%" for n, r in get_settings().required_fill_tiers
        )
        + " 이상 채워진 컬럼."
    )
    severity = Severity.INFO  # 원래 비워 두는 칸일 수도 있어 참고로만 표시
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        total = ctx.table.row_count
        threshold = ctx.settings.required_fill_ratio(total)
        for p in ctx.profiles:
            if not p.values or p.fill_ratio < threshold or p.fill_ratio == 1.0:
                continue
            blanks = len(p.values) - p.non_empty
            for r, v in enumerate(p.values):
                if not v.strip():
                    yield self.issue(
                        f"'{p.name}' 컬럼은 {total:,}행 중 {p.non_empty:,}행({_pct(p.fill_ratio)}) 채워져 있어 "
                        f"필수로 보이는데 이 값이 비어 있습니다 "
                        f"(빈칸 {blanks:,}개, {total:,}행 기준 필수 판정 {_pct(threshold)} 이상).",
                        row=r, col=p.index, ctx=ctx, value=v,
                    )


@register
class TypeMismatchRule(Rule):
    code = "V002"
    title = "타입 불일치"
    description = "컬럼의 주된 타입(숫자/날짜 등)과 맞지 않는 값을 찾습니다."
    severity = Severity.ERROR
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for p in ctx.profiles:
            if p.inferred_type == ValueType.TEXT:
                continue
            spec = ctx.column_specs.get(p.index)
            if spec is not None and spec.data_type == SpecType.NUMERIC:
                continue  # 포털에 숫자형으로 정의된 컬럼은 C002(정의된 데이터타입)가 판정한다
            spec_is_text = spec is not None and spec.data_type in (SpecType.CHAR, SpecType.VARCHAR)
            expected = _TYPE_LABEL[p.inferred_type]
            # 코드/번호 컬럼(예: 열차번호 3001 / P3092)은 영문이 섞인 코드가 정상일 수 있어 경고로 낮춘다.
            # 포털 정의가 문자형이면 문자 값이 허용되므로 역시 경고로 낮춘다.
            is_code = (p.inferred_type == ValueType.NUMBER and p.looks_like_identifier) or spec_is_text
            for r, (v, cls) in enumerate(zip(p.values, p.classified, strict=True)):
                if cls.type in (ValueType.EMPTY, p.inferred_type) or is_missing_token(v):
                    continue
                if is_code:
                    note = f" (포털 정의: {spec.data_type_label})" if spec_is_text and spec else ""
                    yield self.issue(
                        f"'{p.name}' 컬럼은 대부분({p.dominant_ratio:.0%}) {expected}인데 형식이 다른 값입니다{note}.",
                        row=r, col=p.index, ctx=ctx, value=v, severity=Severity.WARNING,
                    )
                else:
                    yield self.issue(
                        f"'{p.name}' 컬럼은 {expected} 컬럼({p.dominant_ratio:.0%})인데 "
                        f"{_TYPE_LABEL.get(cls.type, '문자')} 값이 들어 있습니다.",
                        row=r, col=p.index, ctx=ctx, value=v,
                    )


@register
class NegativeQuantityRule(Rule):
    code = "V007"
    title = "음수 불가"
    description = (
        "건수·인원·횟수·거리·금액처럼 음수가 될 수 없는 수량 컬럼의 음수를 찾습니다(오류). "
        "이름으로 알 수 없는 숫자 컬럼이라도 값의 99% 이상이 0 이상인데 음수가 섞여 있으면 경고합니다. "
        "증감·차이·온도·좌표, 조정·보정처럼 음수가 정상일 수 있는 컬럼은 제외합니다."
    )
    severity = Severity.ERROR
    category = "value"

    NON_NEGATIVE_RATIO = 0.99

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for p in ctx.profiles:
            spec = ctx.column_specs.get(p.index)
            spec_numeric = spec is not None and spec.data_type == SpecType.NUMERIC
            if p.named_as_signed or not (p.inferred_type == ValueType.NUMBER or spec_numeric):
                continue
            nums = p.numbers
            negatives = [(r, n) for r, n in nums if n < 0]
            if not negatives:
                continue
            if p.named_as_quantity:
                severity, why = Severity.ERROR, "수량 컬럼은 음수가 될 수 없습니다"
            elif (ratio := 1 - len(negatives) / len(nums)) >= self.NON_NEGATIVE_RATIO:
                severity, why = Severity.WARNING, f"이 컬럼 값의 {ratio:.1%}가 0 이상인데 음수입니다"
            else:
                continue  # 음수가 흔한 컬럼은 음수가 정상인 데이터로 본다
            for r, _ in negatives:
                yield self.issue(f"'{p.name}' 에 음수가 있습니다 — {why}.", row=r, col=p.index, ctx=ctx,
                                 value=p.values[r], severity=severity)


@register
class WhitespaceRule(Rule):
    code = "V003"
    title = "공백 이상"
    description = "값 앞뒤 공백, 연속 공백을 찾습니다. 둘 다 있으면 각각 표시합니다."
    severity = Severity.WARNING
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for r, row in enumerate(ctx.table.rows):
            for c, v in enumerate(row):
                stripped = v.strip()
                if not stripped:
                    continue
                # 두 문제가 다 있어도 각각의 제안은 둘 다 고친 값 (어느 쪽을 먼저 적용해도 같은 결과)
                fixed = re.sub(r" {2,}", " ", stripped)
                if v != stripped:
                    yield self.issue("값 앞뒤에 공백이 있습니다.", row=r, col=c, ctx=ctx, value=v, suggestion=fixed)
                if "  " in stripped:
                    yield self.issue("연속된 공백이 있습니다.", row=r, col=c, ctx=ctx, value=v,
                                     severity=Severity.INFO, variant="double-space", suggestion=fixed)


@register
class InvalidDateRule(Rule):
    code = "V004"
    title = "날짜 오류"
    description = (
        "존재하지 않는 날짜/시각(예: 2023-02-30, 25:00)이나 비정상 연도를 찾습니다. "
        "무기한 표기(9999-12-31 등)와 24:00 은 정상으로 보되, 한 컬럼에 무기한 표기가 여러 가지면 알립니다."
    )
    severity = Severity.ERROR
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for p in ctx.profiles:
            sentinels: dict[int, int] = {}  # 무기한 표기 연도 → 건수
            for r, (v, cls) in enumerate(zip(p.values, p.classified, strict=True)):
                if cls.type not in (*_DATE_TYPES, ValueType.TIME):
                    continue
                if not cls.valid:
                    yield self.issue("존재하지 않는 날짜/시각입니다.", row=r, col=p.index, ctx=ctx, value=v)
                elif cls.is_open_end_sentinel:
                    assert cls.year is not None
                    sentinels[cls.year] = sentinels.get(cls.year, 0) + 1
                elif cls.year is not None and not (1900 <= cls.year <= MAX_PLAUSIBLE_YEAR):
                    yield self.issue(f"연도({cls.year})가 비정상 범위입니다.", row=r, col=p.index, ctx=ctx,
                                     value=v, severity=Severity.WARNING)
            if len(sentinels) > 1:
                yield from self._mixed_sentinels(ctx, p, sentinels)

    def _mixed_sentinels(self, ctx: ValidationContext, p: ColumnProfile,
                         sentinels: dict[int, int]) -> Iterator[IssueRecord]:
        major = max(sentinels, key=lambda y: sentinels[y])
        kinds = ", ".join(f"{y}-12-31({n}건)" for y, n in sorted(sentinels.items()))
        for r, (v, cls) in enumerate(zip(p.values, p.classified, strict=True)):
            if cls.is_open_end_sentinel and cls.year != major:
                yield self.issue(
                    f"'{p.name}' 의 무기한 표기가 섞여 있습니다: {kinds}. {major}-12-31 로 통일을 권장합니다.",
                    row=r, col=p.index, ctx=ctx, value=v, severity=Severity.WARNING,
                    suggestion=v.strip().replace(str(cls.year), str(major), 1),
                )


@register
class FormatConsistencyRule(Rule):
    code = "V005"
    title = "표기 형식 혼용"
    description = "같은 컬럼 안에서 날짜 구분자(-, ., /)나 천단위 쉼표 표기가 섞여 있는 값을 찾습니다."
    severity = Severity.WARNING
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for p in ctx.profiles:
            if p.inferred_type == ValueType.TEXT or len(p.format_counts) < 2:
                continue
            major = p.format_counts.most_common(1)[0][0]
            for r, (v, cls) in enumerate(zip(p.values, p.classified, strict=True)):
                if cls.type == p.inferred_type and cls.fmt is not None and cls.fmt != major:
                    yield self.issue(
                        f"'{p.name}' 컬럼의 주된 표기({_fmt_label(major)})와 다른 표기({_fmt_label(cls.fmt)})입니다.",
                        row=r, col=p.index, ctx=ctx, value=v, suggestion=convert_format(v, major),
                    )


@register
class MissingTokenRule(Rule):
    code = "V006"
    title = "결측 표기값"
    description = "'-', 'null', 'N/A', '없음' 처럼 빈 값을 문자로 표기한 셀을 찾습니다 (빈 칸과 혼용 시 혼란)."
    severity = Severity.INFO
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for p in ctx.profiles:
            for r, v in enumerate(p.values):
                if is_missing_token(v):
                    sev = Severity.WARNING if p.inferred_type != ValueType.TEXT else Severity.INFO
                    yield self.issue(f"결측을 '{v.strip()}' 로 표기했습니다.", row=r, col=p.index, ctx=ctx,
                                     value=v, severity=sev, suggestion="")


_DATE_PARTS = re.compile(r"^(\d{4})[-./](\d{1,2})(?:[-./](\d{1,2}))?\.?(.*)$")


def convert_format(raw: str, target: str) -> str | None:
    """값을 컬럼의 주된 표기 형식(V005 의 fmt)으로 바꾼다. 바꿀 수 없으면 None.

    'plain' ↔ 'comma' (천단위 쉼표), 날짜·연월·일시는 구분자와 두 자리 월·일을 주된 형식에 맞춘다.
    """
    v = raw.strip()
    if target == "plain":
        return v.replace(",", "")
    if target == "comma":
        sign = v[0] if v[:1] in "+-" else ""
        int_part, dot, frac = v.lstrip("+-").partition(".")
        if not int_part.isdigit() or (len(int_part) > 1 and int_part.startswith("0")):
            return None  # 앞자리 0('007')은 쉼표를 넣으면 0 이 사라지므로 사람이 판단
        return f"{sign}{int(int_part):,}{dot}{frac}"
    m = _DATE_PARTS.match(v)
    sep = re.match(r"YYYY([-./])MM", target)
    if not m or not sep:
        return None
    y, mo, d, rest = m.groups()
    parts = [y, mo.zfill(2)] + ([d.zfill(2)] if d else [])
    return sep.group(1).join(parts) + rest


def _fmt_label(fmt: str) -> str:
    return {"plain": "쉼표 없는 숫자", "comma": "천단위 쉼표 숫자"}.get(fmt, fmt)
