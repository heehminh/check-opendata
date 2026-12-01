"""주소 규칙: 시도명 오타, 시도명 표기 혼용, 시도명 누락."""

from collections import Counter
from collections.abc import Iterator

from app.db.models import Severity
from app.validation.base import IssueRecord, Rule, ValidationContext
from app.validation.korean import (
    AMBIGUOUS_SIDO_TOKENS,
    SIDO_LOOKUP,
    Sido,
    SidoStyle,
    sido_form,
    suggest_sido,
)
from app.validation.profile import ColumnProfile
from app.validation.registry import register
from app.validation.values import ValueType

ADDRESS_HINTS = ("주소", "소재지", "address", "Address", "ADDRESS")
STYLE_LABEL = {SidoStyle.SHORT: "약칭", SidoStyle.FULL: "정식 명칭", SidoStyle.CITY: "'시' 표기"}
_SIGUNGU_SUFFIX = ("시", "군", "구")


def _first_token(value: str) -> str:
    parts = value.split()
    return parts[0] if parts else ""


def _is_address_column(p: ColumnProfile) -> bool:
    if p.inferred_type != ValueType.TEXT or not p.non_empty:
        return False
    if any(h in p.name for h in ADDRESS_HINTS):
        return True
    known = sum(1 for v in p.values if _first_token(v) in SIDO_LOOKUP)
    return known / p.non_empty >= 0.6


@register
class SidoNameRule(Rule):
    code = "A001"
    title = "주소 시도명"
    description = (
        "주소 컬럼의 첫 단어(시도명)를 검사합니다. 사전에 없는 오타(예: 경뷱→경북), "
        "같은 컬럼 안의 표기 혼용(전남/전라남도, 대구/대구시), 시도명 없이 시군구로 시작하는 주소를 찾습니다."
    )
    severity = Severity.WARNING
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for p in ctx.profiles:
            if _is_address_column(p):
                yield from self._check_column(ctx, p)

    def _check_column(self, ctx: ValidationContext, p: ColumnProfile) -> Iterator[IssueRecord]:
        parsed: list[tuple[int, str, Sido | None, SidoStyle | None]] = []
        style_counts: Counter[SidoStyle] = Counter()
        full_forms: Counter[tuple[str, str]] = Counter()  # (시도 약칭, 실제 쓴 정식 명칭)
        for r, v in enumerate(p.values):
            token = _first_token(v)
            if not token or token in AMBIGUOUS_SIDO_TOKENS:
                continue
            hit = SIDO_LOOKUP.get(token)
            if hit:
                sido, style = hit
                style_counts[style] += 1
                if style == SidoStyle.FULL:
                    full_forms[(sido.short, token)] += 1
                parsed.append((r, token, sido, style))
            else:
                parsed.append((r, token, None, None))

        major_style = style_counts.most_common(1)[0][0] if style_counts else None

        def preferred_full(short: str) -> str | None:
            cands = [(n, form) for (s, form), n in full_forms.items() if s == short]
            return max(cands)[1] if cands else None

        for r, token, sido, style in parsed:
            v = p.values[r]
            if sido is None:
                suggestion = suggest_sido(token)
                if suggestion:
                    s, _ = SIDO_LOOKUP[suggestion]
                    fixed = sido_form(s, major_style, preferred_full(s.short)) if major_style else suggestion
                    yield self.issue(f"시도명 '{token}' 은(는) 존재하지 않습니다. '{fixed}' 의 오타로 보입니다.",
                                     row=r, col=p.index, ctx=ctx, value=v, severity=Severity.ERROR)
                elif token.endswith(_SIGUNGU_SUFFIX) and style_counts:
                    yield self.issue(f"시도명 없이 '{token}' 으로 시작합니다. 다른 주소처럼 시도명을 앞에 붙여 주세요.",
                                     row=r, col=p.index, ctx=ctx, value=v)
                continue
            assert style is not None and major_style is not None
            if style != major_style and style_counts[style] < style_counts[major_style]:
                fixed = sido_form(sido, major_style, preferred_full(sido.short))
                yield self.issue(
                    f"시도명 표기 혼용: 대부분 {STYLE_LABEL[major_style]}({style_counts[major_style]}건)인데 "
                    f"'{token}' 은 {STYLE_LABEL[style]}입니다. '{fixed}' 로 통일을 권장합니다.",
                    row=r, col=p.index, ctx=ctx, value=v,
                )
