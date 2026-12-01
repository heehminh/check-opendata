"""한국어 데이터 검증용 사전·유틸 (시도명, 자모 분해)."""

from dataclasses import dataclass
from enum import StrEnum


class SidoStyle(StrEnum):
    SHORT = "short"  # 약칭: 경북, 서울, 전남
    FULL = "full"  # 정식 명칭: 경상북도, 서울특별시, 전라남도
    CITY = "city"  # 비공식 '시' 표기: 서울시, 대구시


@dataclass(frozen=True)
class Sido:
    short: str
    full: str  # 현행 정식 명칭
    aliases_full: tuple[str, ...] = ()  # 이전/다른 정식 명칭 (예: 강원도, 전라북도)
    city: str | None = None  # 'OO시' 표기 (광역시/특별시만)


SIDO_LIST: tuple[Sido, ...] = (
    Sido("서울", "서울특별시", city="서울시"),
    Sido("부산", "부산광역시", city="부산시"),
    Sido("대구", "대구광역시", city="대구시"),
    Sido("인천", "인천광역시", city="인천시"),
    Sido("광주", "광주광역시"),  # '광주시'는 경기도 광주시와 혼동되므로 제외
    Sido("대전", "대전광역시", city="대전시"),
    Sido("울산", "울산광역시", city="울산시"),
    Sido("세종", "세종특별자치시", city="세종시"),
    Sido("경기", "경기도"),
    Sido("강원", "강원특별자치도", aliases_full=("강원도",)),
    Sido("충북", "충청북도"),
    Sido("충남", "충청남도"),
    Sido("전북", "전북특별자치도", aliases_full=("전라북도",)),
    Sido("전남", "전라남도"),
    Sido("경북", "경상북도"),
    Sido("경남", "경상남도"),
    Sido("제주", "제주특별자치도", aliases_full=("제주도",)),
)

# 표기 → (시도, 표기 방식)
SIDO_LOOKUP: dict[str, tuple[Sido, SidoStyle]] = {}
for _s in SIDO_LIST:
    SIDO_LOOKUP[_s.short] = (_s, SidoStyle.SHORT)
    SIDO_LOOKUP[_s.full] = (_s, SidoStyle.FULL)
    for _a in _s.aliases_full:
        SIDO_LOOKUP[_a] = (_s, SidoStyle.FULL)
    if _s.city:
        SIDO_LOOKUP[_s.city] = (_s, SidoStyle.CITY)

AMBIGUOUS_SIDO_TOKENS = frozenset({"광주시"})


def sido_form(sido: Sido, style: SidoStyle, prefer_full: str | None = None) -> str:
    """시도를 주어진 표기 방식으로. prefer_full: 데이터에서 실제로 많이 쓴 정식 명칭(예: '강원도')."""
    if style == SidoStyle.SHORT:
        return sido.short
    if style == SidoStyle.CITY and sido.city:
        return sido.city
    return prefer_full or sido.full


# ---------- 자모 ----------
_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_JONG = " ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"


def to_jamo(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch) - 0xAC00
        if 0 <= code < 11172:
            out.append(_CHO[code // 588])
            out.append(_JUNG[(code % 588) // 28])
            if code % 28:
                out.append(_JONG[code % 28])
        else:
            out.append(ch)
    return "".join(out)


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def suggest_sido(token: str, max_jamo_distance: int = 1) -> str | None:
    """사전에 없는 토큰이 자모 1개 차이로 단 하나의 시도 표기와 가까우면 그 표기를 돌려준다. (경뷱 → 경북)"""
    if not token or token in SIDO_LOOKUP:
        return None
    jt = to_jamo(token)
    scored = sorted((edit_distance(jt, to_jamo(form)), form) for form in SIDO_LOOKUP)
    best_d, best = scored[0]
    if best_d > max_jamo_distance:
        return None
    if len(scored) > 1 and scored[1][0] == best_d and SIDO_LOOKUP[scored[1][1]][0] != SIDO_LOOKUP[best][0]:
        return None  # 서로 다른 시도와 똑같이 가까우면 판단 보류
    return best
