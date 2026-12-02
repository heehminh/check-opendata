"""주소 규칙: 시도명 오타, 시도명 표기 혼용, 옛 이름·새 이름 혼용, 시도명 누락, 시도와 시군구 불일치."""

from collections import Counter
from collections.abc import Callable, Iterator

from app.db.models import Severity
from app.validation.base import IssueRecord, Rule, ValidationContext
from app.validation.korean import (
    AMBIGUOUS_SIDO_TOKENS,
    SIDO_LIST,
    SIDO_LOOKUP,
    Sido,
    SidoStyle,
    sido_form,
    suggest_sido,
)
from app.validation.profile import ColumnProfile
from app.validation.registry import register
from app.validation.sigungu import SIGUNGU_OWNERS
from app.validation.values import ValueType

ADDRESS_HINTS = ("주소", "소재지", "address", "Address", "ADDRESS")
STYLE_LABEL = {SidoStyle.SHORT: "약칭", SidoStyle.FULL: "정식 명칭", SidoStyle.CITY: "'시' 표기"}
_SIDO_BY_SHORT = {s.short: s for s in SIDO_LIST}
PreferredFull = Callable[[Sido], str | None]


def _first_token(value: str) -> str:
    parts = value.split()
    return parts[0] if parts else ""


def _second_token(value: str) -> str:
    parts = value.split()
    return parts[1] if len(parts) > 1 else ""


def _split_glued(token: str) -> tuple[str, str] | None:
    """'경북영천시' → ('경북', '영천시'): 시도 표기 뒤에 시군구가 붙어 있으면 나눠서 돌려준다."""
    for form in sorted(SIDO_LOOKUP, key=len, reverse=True):
        rest = token[len(form):]
        if token.startswith(form) and rest in SIGUNGU_OWNERS:
            return form, rest
    return None


def _only_owner(sigungu: str) -> Sido | None:
    """그 이름의 시군구가 한 시도에만 있으면 그 시도 (중구·동구·고성군처럼 여러 곳이면 None)."""
    owners = SIGUNGU_OWNERS.get(sigungu, frozenset())
    return _SIDO_BY_SHORT[next(iter(owners))] if len(owners) == 1 else None


def _is_address_column(p: ColumnProfile) -> bool:
    if p.inferred_type != ValueType.TEXT or not p.non_empty:
        return False
    if any(h in p.name for h in ADDRESS_HINTS):
        return True
    known = sum(1 for v in p.values if _first_token(v) in SIDO_LOOKUP)
    return known / p.non_empty >= 0.6


def _is_sido_column(p: ColumnProfile) -> bool:
    """값이 시도명 하나뿐인 컬럼 (예: 우편번호 표의 '시도'). 역 이름 컬럼과 섞이지 않게 90% 이상으로 본다."""
    if p.inferred_type != ValueType.TEXT or not p.non_empty:
        return False
    return sum(1 for v in p.values if v.strip() in SIDO_LOOKUP) / p.non_empty >= 0.9


def _is_sigungu_column(p: ColumnProfile) -> bool:
    """값이 시군구로 시작하는 컬럼 (예: '양양군', '수원시 장안구')."""
    if p.inferred_type != ValueType.TEXT or not p.non_empty:
        return False
    return sum(1 for v in p.values if _first_token(v) in SIGUNGU_OWNERS) / p.non_empty >= 0.6


@register
class SidoNameRule(Rule):
    code = "A001"
    title = "주소 시도·시군구"
    description = (
        "주소 컬럼의 첫 단어(시도명)와 둘째 단어(시군구)를 검사합니다. 사전에 없는 오타(예: 경뷱→경북), "
        "같은 컬럼 안의 표기 혼용(전남/전라남도, 대구/대구시), 같은 시도의 옛 이름·새 이름 혼용"
        "(강원도/강원특별자치도), 시도명 없이 시군구로 시작하는 주소, "
        "시도와 맞지 않는 시군구(예: 경북 순천시)를 찾습니다. 시도와 시군구가 따로 된 컬럼(우편번호 표 등)도 "
        "같은 행끼리 대조합니다. 시군구는 통합·편입 전 옛 이름(예: 경북 군위군, 경남 마산시)도 맞는 것으로 봅니다."
    )
    severity = Severity.WARNING
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for p in ctx.profiles:
            if _is_address_column(p):
                yield from self._check_column(ctx, p)
        yield from self._check_column_pairs(ctx)

    def _check_column_pairs(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        """시도 컬럼과 시군구 컬럼이 따로 있으면 같은 행끼리 대조 (시군구 컬럼 왼쪽의 가장 가까운 시도 컬럼과 짝)."""
        sido_cols = [p for p in ctx.profiles if _is_sido_column(p)]
        if not sido_cols:
            return
        for sg in ctx.profiles:
            if sg in sido_cols or not _is_sigungu_column(sg):
                continue
            left = [p for p in sido_cols if p.index < sg.index]
            sd = left[-1] if left else sido_cols[0]
            for r, (sv, gv) in enumerate(zip(sd.values, sg.values, strict=False)):
                hit = SIDO_LOOKUP.get(sv.strip())
                sigungu = _first_token(gv)
                owners = SIGUNGU_OWNERS.get(sigungu)
                if not hit or not owners or hit[0].short in owners:
                    continue
                owner = _only_owner(sigungu)
                where = (f"{owner.short}에 있습니다. '{sd.name}' 이(가) '{sido_form(owner, hit[1])}' 이어야 하는지 "
                         "확인해 주세요." if owner else f"{', '.join(sorted(owners))}에 있습니다.")
                yield self.issue(
                    f"시도와 시군구 불일치: 같은 행의 '{sd.name}' 은(는) '{sv.strip()}' 인데 "
                    f"'{sigungu}' 은(는) {where}",
                    row=r, col=sg.index, ctx=ctx, value=gv, severity=Severity.ERROR, variant="sigungu",
                )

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

        def preferred_full(sido: Sido) -> str | None:
            """정식 명칭으로 고칠 때 쓸 이름: 현재 이름을 쓴 행이 있으면 현재 이름, 아니면 가장 많이 쓴 이름."""
            if full_forms[(sido.short, sido.full)]:
                return sido.full
            cands = [(n, form) for (s, form), n in full_forms.items() if s == sido.short]
            return max(cands)[1] if cands else None

        for r, token, sido, style in parsed:
            v = p.values[r]
            if sido is None:
                yield from self._check_unknown_sido(ctx, p, r, token, major_style, preferred_full, bool(style_counts))
                continue
            assert style is not None and major_style is not None
            if style != major_style and style_counts[style] < style_counts[major_style]:
                fixed = sido_form(sido, major_style, preferred_full(sido))
                yield self.issue(
                    f"시도명 표기 혼용: 대부분 {STYLE_LABEL[major_style]}({style_counts[major_style]}건)인데 "
                    f"'{token}' 은 {STYLE_LABEL[style]}입니다. '{fixed}' 로 통일을 권장합니다.",
                    row=r, col=p.index, ctx=ctx, value=v,
                )
            elif token in sido.aliases_full and full_forms[(sido.short, sido.full)]:
                yield self.issue(
                    f"시도 옛 이름·새 이름 혼용: 같은 컬럼에 현재 이름 '{sido.full}'"
                    f"({full_forms[(sido.short, sido.full)]}건)과 옛 이름 '{token}'"
                    f"({full_forms[(sido.short, token)]}건)이 섞여 있습니다. '{sido.full}' 로 통일을 권장합니다.",
                    row=r, col=p.index, ctx=ctx, value=v, variant="old-name",
                )
            yield from self._check_sigungu(ctx, p, r, sido, style, preferred_full)

    def _check_unknown_sido(
        self, ctx: ValidationContext, p: ColumnProfile, r: int, token: str,
        major_style: SidoStyle | None, preferred_full: PreferredFull, has_sido: bool,
    ) -> Iterator[IssueRecord]:
        """첫 단어가 시도 사전에 없을 때: 오타, 시도명이 빠진 주소, 시도명과 시군구를 붙여 쓴 주소.

        시도명 누락은 첫 단어가 실제 시군구 이름일 때만 본다 ('동대구' 같은 역 이름은 '구'로 끝나도 제외).
        """
        v = p.values[r]
        suggestion = suggest_sido(token)
        if suggestion:
            s, _ = SIDO_LOOKUP[suggestion]
            fixed = sido_form(s, major_style, preferred_full(s)) if major_style else suggestion
            yield self.issue(f"시도명 '{token}' 은(는) 존재하지 않습니다. '{fixed}' 의 오타로 보입니다.",
                             row=r, col=p.index, ctx=ctx, value=v, severity=Severity.ERROR)
        elif not has_sido:
            return
        elif token in SIGUNGU_OWNERS:
            owner = _only_owner(token)
            how = (f"'{sido_form(owner, major_style, preferred_full(owner))} {token}' 처럼"
                   if owner and major_style else "다른 주소처럼")
            yield self.issue(f"시도명 없이 '{token}' 으로 시작합니다. {how} 시도명을 앞에 붙여 주세요.",
                             row=r, col=p.index, ctx=ctx, value=v)
        elif glued := _split_glued(token):
            yield self.issue(f"시도명과 시군구 사이에 띄어쓰기가 없습니다. '{token}' → '{glued[0]} {glued[1]}'",
                             row=r, col=p.index, ctx=ctx, value=v)

    def _check_sigungu(
        self, ctx: ValidationContext, p: ColumnProfile, r: int,
        sido: Sido, style: SidoStyle, preferred_full: PreferredFull,
    ) -> Iterator[IssueRecord]:
        """둘째 단어가 아는 시군구인데 그 시도에 없으면 불일치. 사전에 없는 단어(도로명, 읍면 등)는 판단하지 않는다."""
        v = p.values[r]
        sigungu = _second_token(v)
        owners = SIGUNGU_OWNERS.get(sigungu)
        if not owners or sido.short in owners:
            return
        owner = _only_owner(sigungu)
        if owner:
            fixed = sido_form(owner, style, preferred_full(owner))
            hint = f"'{sigungu}' 은(는) {owner.short}에 있습니다. 시도명이 '{fixed}' 이어야 하는지 확인해 주세요."
        else:
            hint = f"'{sigungu}' 은(는) {', '.join(sorted(owners))}에 있습니다."
        yield self.issue(f"시도와 시군구 불일치: {sido.short}에는 '{sigungu}' 이(가) 없습니다. {hint}",
                         row=r, col=p.index, ctx=ctx, value=v, severity=Severity.ERROR, variant="sigungu")
