"""주소 규칙: 시도명 오타·표기 혼용·옛 이름 혼용·누락, 시도와 시군구 불일치, 시와 일반구 불일치·붙여쓰기."""

from collections import Counter
from collections.abc import Callable, Iterator
from enum import StrEnum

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
from app.validation.sigungu import GU_NAMES, SIGUNGU_OWNERS, gu_mismatch, parse_sigungu, split_si_gu
from app.validation.values import ValueType

ADDRESS_HINTS = ("주소", "소재지", "address", "Address", "ADDRESS")
STYLE_LABEL = {SidoStyle.SHORT: "약칭", SidoStyle.FULL: "정식 명칭", SidoStyle.CITY: "'OO시' 표기"}
_SIDO_BY_SHORT = {s.short: s for s in SIDO_LIST}
PreferredFull = Callable[[Sido], str | None]


class Convention(StrEnum):
    """컬럼 전체의 시도명 표기 방식. 도는 정식 명칭과 평소 표기가 같아서(경기도) 두 방식 모두에 맞는다."""

    OFFICIAL = "official"  # 서울특별시, 부산광역시, 경기도
    COMMON = "common"  # 서울시, 부산시, 경기도 (광역시만 'OO시')
    SHORT = "short"  # 서울, 부산, 경기


CONVENTION_LABEL = {
    Convention.OFFICIAL: "정식 명칭(서울특별시·경기도)",
    Convention.COMMON: "'서울시·경기도' 식 표기",
    Convention.SHORT: "약칭(서울·경기)",
}


def _conventions(sido: Sido, style: SidoStyle) -> frozenset[Convention]:
    """이 시도 표기가 맞는 표기 방식들. 'OO시' 표기가 없는 시도(도, 광주)는 정식 명칭이 곧 평소 표기다."""
    if style == SidoStyle.SHORT:
        return frozenset({Convention.SHORT})
    if style == SidoStyle.CITY:
        return frozenset({Convention.COMMON})
    if sido.city:  # 서울특별시: 평소에는 '서울시'로 쓰므로 정식 명칭 방식에만 해당
        return frozenset({Convention.OFFICIAL})
    return frozenset({Convention.OFFICIAL, Convention.COMMON})


def _form(sido: Sido, conv: Convention, prefer_full: str | None) -> str:
    """시도를 주어진 표기 방식으로 쓴 이름."""
    if conv == Convention.SHORT:
        return sido.short
    if conv == Convention.COMMON and sido.city:
        return sido.city
    return prefer_full or sido.full


def _first_token(value: str) -> str:
    parts = value.split()
    return parts[0] if parts else ""


def _after_first(value: str) -> str:
    """주소에서 첫 단어(시도명)를 뺀 나머지."""
    parts = value.split(maxsplit=1)
    return parts[1] if len(parts) > 1 else ""


def _replace_first_token(value: str, new: str) -> str:
    """첫 단어(시도명)만 바꾼 주소 (나머지 공백은 그대로)."""
    v = value.strip()
    token = _first_token(v)
    return new + v[len(token):]


def _replace_once(value: str, old: str, new: str) -> str | None:
    return value.strip().replace(old, new, 1) if old in value else None


def _split_glued(token: str) -> tuple[str, str] | None:
    """시도 표기 뒤에 시군구가 붙어 있으면 나눈다.

    '경북영천시' → ('경북', '영천시'), '경북포항시남구' → ('경북', '포항시 남구')
    """
    for form in sorted(SIDO_LOOKUP, key=len, reverse=True):
        if not token.startswith(form):
            continue
        rest = token[len(form):]
        if rest in SIGUNGU_OWNERS:
            return form, rest
        if si_gu := split_si_gu(rest):
            return form, f"{si_gu[0]} {si_gu[1]}"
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
    """값이 시군구로 시작하는 컬럼 (예: '양양군', '수원시 장안구', '포항시남구'). 주소 컬럼은 제외."""
    if p.inferred_type != ValueType.TEXT or not p.non_empty or _is_address_column(p):
        return False
    return sum(1 for v in p.values if parse_sigungu(v)) / p.non_empty >= 0.6


@register
class SidoNameRule(Rule):
    code = "A001"
    title = "주소 시도·시군구"
    description = (
        "주소 컬럼의 시도명, 시군구, 일반구를 검사합니다. 사전에 없는 오타(예: 경뷱→경북), "
        "같은 컬럼 안의 표기 혼용(전남/전라남도, 서울/서울시/서울특별시. 경기도처럼 'OO시' 표기가 없는 도는 "
        "정식 명칭과 '서울시·경기도' 식 표기 양쪽에 맞는 것으로 셈), 같은 시도의 옛 이름·새 이름 혼용"
        "(강원도/강원특별자치도), 시도명 없이 시군구로 시작하는 주소, "
        "시도와 맞지 않는 시군구(예: 경북 순천시), 시와 맞지 않는 구(예: 수원시 분당구), "
        "시와 구를 붙여 쓴 주소(예: 포항시남구)를 찾습니다. 시도와 시군구가 따로 된 컬럼(우편번호 표 등)도 "
        "같은 행끼리 대조합니다. 통합·편입 전 옛 이름(예: 경북 군위군, 경남 마산시 합포구)도 맞는 것으로 봅니다."
    )
    severity = Severity.WARNING
    category = "value"

    def check(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        for p in ctx.profiles:
            if _is_address_column(p):
                yield from self._check_column(ctx, p)
        yield from self._check_column_pairs(ctx)

    def _check_column_pairs(self, ctx: ValidationContext) -> Iterator[IssueRecord]:
        """시군구 컬럼(예: 우편번호 표의 '시군구'): 시와 구가 맞는지, 시와 구를 붙여 쓴 표기가 섞였는지,
        시도 컬럼이 따로 있으면 같은 행의 시도와 맞는지 (시군구 컬럼 왼쪽의 가장 가까운 시도 컬럼과 짝)."""
        sido_cols = [p for p in ctx.profiles if _is_sido_column(p)]
        for sg in ctx.profiles:
            if not _is_sigungu_column(sg):
                continue
            left = [p for p in sido_cols if p.index < sg.index]
            sd = left[-1] if left else (sido_cols[0] if sido_cols else None)
            rows = [(r, parsed) for r, gv in enumerate(sg.values) if (parsed := parse_sigungu(gv))]
            # 시와 구를 붙여 쓴 값('포항시남구')과 띄어 쓴 값('수원시 장안구')이 섞이면 적은 쪽을 표시
            # (같은 수면 붙여 쓴 쪽). 컬럼 전체가 한 가지로 일관되면 표시하지 않는다.
            n_glued = sum(1 for _, (_, _, glued) in rows if glued)
            n_spaced = sum(1 for _, (_, gu, glued) in rows if not glued and gu in GU_NAMES)
            flag_glued = n_glued <= n_spaced
            for r, (si, gu, glued) in rows:
                if n_glued and n_spaced and gu in GU_NAMES and glued == flag_glued:
                    msg = (f"대부분 시와 구를 띄어 쓰는데({n_spaced}건) '{si}{gu}' 는 붙여 썼습니다. '{si} {gu}'"
                           if glued else
                           f"대부분 시와 구를 붙여 쓰는데({n_glued}건) '{si} {gu}' 는 띄어 썼습니다. '{si}{gu}'")
                    old, new = (f"{si}{gu}", f"{si} {gu}") if glued else (f"{si} {gu}", f"{si}{gu}")
                    yield self.issue(f"시와 구 표기 혼용: 같은 컬럼에서 {msg} 로 맞추기를 권장합니다.",
                                     row=r, col=sg.index, ctx=ctx, value=sg.values[r], variant="gu-space",
                                     suggestion=_replace_once(sg.values[r], old, new))
                hit = SIDO_LOOKUP.get(sd.values[r].strip()) if sd and r < len(sd.values) else None
                if sd and hit and hit[0].short not in SIGUNGU_OWNERS[si]:
                    yield self._pair_sido_mismatch(ctx, sg, sd, r, si, hit[1])
                else:
                    yield from self._gu_issue(ctx, sg, r, si, gu)

    def _pair_sido_mismatch(
        self, ctx: ValidationContext, sg: ColumnProfile, sd: ColumnProfile, r: int, si: str, style: SidoStyle,
    ) -> IssueRecord:
        owner = _only_owner(si)
        if owner:
            where = (f"{owner.short}에 있습니다. '{sd.name}' 이(가) '{sido_form(owner, style)}' 이어야 "
                     "하는지 확인해 주세요.")
        else:
            where = f"{', '.join(sorted(SIGUNGU_OWNERS[si]))}에 있습니다."
        return self.issue(
            f"시도와 시군구 불일치: 같은 행의 '{sd.name}' 은(는) '{sd.values[r].strip()}' 인데 '{si}' 은(는) {where}",
            row=r, col=sg.index, ctx=ctx, value=sg.values[r], severity=Severity.ERROR, variant="sigungu",
        )

    def _gu_issue(self, ctx: ValidationContext, p: ColumnProfile, r: int, si: str, gu: str) -> Iterator[IssueRecord]:
        """시 다음의 구가 그 시의 구가 아니면 오류 (예: 수원시 분당구 → 분당구는 성남시)."""
        if gu and (problem := gu_mismatch(si, gu)):
            yield self.issue(f"시와 구 불일치: {problem}", row=r, col=p.index, ctx=ctx, value=p.values[r],
                             severity=Severity.ERROR, variant="gu")

    def _check_column(self, ctx: ValidationContext, p: ColumnProfile) -> Iterator[IssueRecord]:
        parsed: list[tuple[int, str, Sido | None, SidoStyle | None]] = []
        conv_counts: Counter[Convention] = Counter()  # 표기 방식별로 맞는 행 수 (한 행이 여러 방식에 맞을 수 있음)
        full_forms: Counter[tuple[str, str]] = Counter()  # (시도 약칭, 실제 쓴 정식 명칭)
        for r, v in enumerate(p.values):
            token = _first_token(v)
            if not token or token in AMBIGUOUS_SIDO_TOKENS:
                continue
            hit = SIDO_LOOKUP.get(token)
            if hit:
                sido, style = hit
                conv_counts.update(_conventions(sido, style))
                if style == SidoStyle.FULL:
                    full_forms[(sido.short, token)] += 1
                parsed.append((r, token, sido, style))
            else:
                parsed.append((r, token, None, None))

        # 가장 많은 행이 맞는 표기 방식 (같은 수면 정식 명칭 → 'OO시' 표기 → 약칭 순)
        major = max(Convention, key=lambda c: conv_counts[c]) if conv_counts else None

        def preferred_full(sido: Sido) -> str | None:
            """정식 명칭으로 고칠 때 쓸 이름: 현재 이름을 쓴 행이 있으면 현재 이름, 아니면 가장 많이 쓴 이름."""
            if full_forms[(sido.short, sido.full)]:
                return sido.full
            cands = [(n, form) for (s, form), n in full_forms.items() if s == sido.short]
            return max(cands)[1] if cands else None

        for r, token, sido, style in parsed:
            v = p.values[r]
            if sido is None:
                yield from self._check_unknown_sido(ctx, p, r, token, major, preferred_full, bool(conv_counts))
                continue
            assert style is not None and major is not None
            convs = _conventions(sido, style)
            fixed = _form(sido, major, preferred_full(sido))
            if major not in convs and max(conv_counts[c] for c in convs) < conv_counts[major] and fixed != token:
                yield self.issue(
                    f"시도명 표기 혼용: 이 컬럼은 대부분 {CONVENTION_LABEL[major]}로 씁니다({conv_counts[major]}건). "
                    f"'{token}' 은(는) {STYLE_LABEL[style]}입니다. '{fixed}' 로 통일을 권장합니다.",
                    row=r, col=p.index, ctx=ctx, value=v, suggestion=_replace_first_token(v, fixed),
                )
            elif token in sido.aliases_full and full_forms[(sido.short, sido.full)]:
                yield self.issue(
                    f"시도 옛 이름·새 이름 혼용: 같은 컬럼에 현재 이름 '{sido.full}'"
                    f"({full_forms[(sido.short, sido.full)]}건)과 옛 이름 '{token}'"
                    f"({full_forms[(sido.short, token)]}건)이 섞여 있습니다. '{sido.full}' 로 통일을 권장합니다.",
                    row=r, col=p.index, ctx=ctx, value=v, variant="old-name",
                    suggestion=_replace_first_token(v, sido.full),
                )
            yield from self._check_sigungu(ctx, p, r, sido, style, preferred_full)

    def _check_unknown_sido(
        self, ctx: ValidationContext, p: ColumnProfile, r: int, token: str,
        major: Convention | None, preferred_full: PreferredFull, has_sido: bool,
    ) -> Iterator[IssueRecord]:
        """첫 단어가 시도 사전에 없을 때: 오타, 시도명이 빠진 주소, 시도명과 시군구를 붙여 쓴 주소.

        시도명 누락은 첫 단어가 실제 시군구 이름일 때만 본다 ('동대구' 같은 역 이름은 '구'로 끝나도 제외).
        """
        v = p.values[r]
        suggestion = suggest_sido(token)
        if suggestion:
            s, _ = SIDO_LOOKUP[suggestion]
            fixed = _form(s, major, preferred_full(s)) if major else suggestion
            yield self.issue(f"시도명 '{token}' 은(는) 존재하지 않습니다. '{fixed}' 의 오타로 보입니다.",
                             row=r, col=p.index, ctx=ctx, value=v, severity=Severity.ERROR,
                             suggestion=_replace_first_token(v, fixed))
        elif not has_sido:
            return
        elif parsed := parse_sigungu(v):
            si, gu, glued = parsed
            owner = _only_owner(si)
            prefix = f"{_form(owner, major, preferred_full(owner))} " if owner and major else ""
            if glued:
                msg = (f"시도명 없이 '{token}' 으로 시작하고, 시와 구 사이 띄어쓰기도 없습니다. "
                       f"'{prefix}{si} {gu}' 처럼 써 주세요.")
                spaced = _replace_once(v, f"{si}{gu}", f"{si} {gu}")
                fix = f"{prefix}{spaced}" if spaced else None
            else:
                how = f"'{prefix}{si}' 처럼" if prefix else "다른 주소처럼"
                msg = f"시도명 없이 '{si}' 으로 시작합니다. {how} 시도명을 앞에 붙여 주세요."
                fix = f"{prefix}{v.strip()}" if prefix else None  # 시도가 하나로 정해질 때만
            yield self.issue(msg, row=r, col=p.index, ctx=ctx, value=v, suggestion=fix)
            yield from self._gu_issue(ctx, p, r, si, gu)
        elif glued := _split_glued(token):
            yield self.issue(f"시도명과 시군구 사이에 띄어쓰기가 없습니다. '{token}' → '{glued[0]} {glued[1]}'",
                             row=r, col=p.index, ctx=ctx, value=v,
                             suggestion=_replace_first_token(v, f"{glued[0]} {glued[1]}"))

    def _check_sigungu(
        self, ctx: ValidationContext, p: ColumnProfile, r: int,
        sido: Sido, style: SidoStyle, preferred_full: PreferredFull,
    ) -> Iterator[IssueRecord]:
        """시도명 다음의 시군구(와 일반구) 검사. 사전에 없는 단어(도로명, 읍면 등)는 판단하지 않는다.

        - 시와 구를 붙여 씀 ('경북 포항시남구') → 띄어쓰기 안내
        - 시군구가 그 시도에 없음 ('경북 순천시') → 오류
        - 구가 그 시에 없음 ('경기 수원시 분당구') → 오류
        """
        v = p.values[r]
        parsed = parse_sigungu(_after_first(v))
        if not parsed:
            return
        si, gu, glued = parsed
        if glued:
            yield self.issue(f"시와 구 사이에 띄어쓰기가 없습니다. '{si}{gu}' → '{si} {gu}'",
                             row=r, col=p.index, ctx=ctx, value=v, variant="gu-space",
                             suggestion=_replace_once(v, f"{si}{gu}", f"{si} {gu}"))
        owners = SIGUNGU_OWNERS[si]
        if sido.short not in owners:
            owner = _only_owner(si)
            if owner:
                fixed = sido_form(owner, style, preferred_full(owner))
                hint = f"'{si}' 은(는) {owner.short}에 있습니다. 시도명이 '{fixed}' 이어야 하는지 확인해 주세요."
            else:
                hint = f"'{si}' 은(는) {', '.join(sorted(owners))}에 있습니다."
            yield self.issue(f"시도와 시군구 불일치: {sido.short}에는 '{si}' 이(가) 없습니다. {hint}",
                             row=r, col=p.index, ctx=ctx, value=v, severity=Severity.ERROR, variant="sigungu")
            return
        yield from self._gu_issue(ctx, p, r, si, gu)
