"""시도별 시군구 사전 (A001 의 '시도와 시군구 불일치' 검사용).

- 현재 이름: 2026-07-01 인천 행정체제 개편(제물포구·영종구·검단구) 반영
- 옛 이름: 통합·편입·개편으로 없어졌지만 예전 자료의 주소로는 맞는 이름. 불일치로 보지 않기 위해 함께 둔다
  (예: 경북 군위군 → 2023 대구 편입, 경남 마산시 → 2010 창원시 통합)
- 일반구(수원시 장안구 등)는 넣지 않는다. 주소의 두 번째 단어(시·군·구)만 대조한다.
"""

from collections import defaultdict

SIGUNGU: dict[str, tuple[str, ...]] = {
    "서울": (
        "종로구", "중구", "용산구", "성동구", "광진구", "동대문구", "중랑구", "성북구", "강북구", "도봉구",
        "노원구", "은평구", "서대문구", "마포구", "양천구", "강서구", "구로구", "금천구", "영등포구", "동작구",
        "관악구", "서초구", "강남구", "송파구", "강동구",
    ),
    "부산": (
        "중구", "서구", "동구", "영도구", "부산진구", "동래구", "남구", "북구", "해운대구", "사하구",
        "금정구", "강서구", "연제구", "수영구", "사상구", "기장군",
    ),
    "대구": ("중구", "동구", "서구", "남구", "북구", "수성구", "달서구", "달성군", "군위군"),
    "인천": (
        "제물포구", "영종구", "미추홀구", "연수구", "남동구", "부평구", "계양구", "서구", "검단구",
        "강화군", "옹진군",
    ),
    "광주": ("동구", "서구", "남구", "북구", "광산구"),
    "대전": ("동구", "중구", "서구", "유성구", "대덕구"),
    "울산": ("중구", "남구", "동구", "북구", "울주군"),
    "세종": (),
    "경기": (
        "수원시", "성남시", "의정부시", "안양시", "부천시", "광명시", "평택시", "동두천시", "안산시", "고양시",
        "과천시", "구리시", "남양주시", "오산시", "시흥시", "군포시", "의왕시", "하남시", "용인시", "파주시",
        "이천시", "안성시", "김포시", "화성시", "광주시", "양주시", "포천시", "여주시", "연천군", "가평군",
        "양평군",
    ),
    "강원": (
        "춘천시", "원주시", "강릉시", "동해시", "태백시", "속초시", "삼척시", "홍천군", "횡성군", "영월군",
        "평창군", "정선군", "철원군", "화천군", "양구군", "인제군", "고성군", "양양군",
    ),
    "충북": (
        "청주시", "충주시", "제천시", "보은군", "옥천군", "영동군", "증평군", "진천군", "괴산군", "음성군",
        "단양군",
    ),
    "충남": (
        "천안시", "공주시", "보령시", "아산시", "서산시", "논산시", "계룡시", "당진시", "금산군", "부여군",
        "서천군", "청양군", "홍성군", "예산군", "태안군",
    ),
    "전북": (
        "전주시", "군산시", "익산시", "정읍시", "남원시", "김제시", "완주군", "진안군", "무주군", "장수군",
        "임실군", "순창군", "고창군", "부안군",
    ),
    "전남": (
        "목포시", "여수시", "순천시", "나주시", "광양시", "담양군", "곡성군", "구례군", "고흥군", "보성군",
        "화순군", "장흥군", "강진군", "해남군", "영암군", "무안군", "함평군", "영광군", "장성군", "완도군",
        "진도군", "신안군",
    ),
    "경북": (
        "포항시", "경주시", "김천시", "안동시", "구미시", "영주시", "영천시", "상주시", "문경시", "경산시",
        "의성군", "청송군", "영양군", "영덕군", "청도군", "고령군", "성주군", "칠곡군", "예천군", "봉화군",
        "울진군", "울릉군",
    ),
    "경남": (
        "창원시", "진주시", "통영시", "사천시", "김해시", "밀양시", "거제시", "양산시", "의령군", "함안군",
        "창녕군", "고성군", "남해군", "하동군", "산청군", "함양군", "거창군", "합천군",
    ),
    "제주": ("제주시", "서귀포시"),
}

OLD_SIGUNGU: dict[str, tuple[str, ...]] = {
    "인천": ("중구", "동구", "남구"),  # 2026 제물포구·영종구로 개편, 남구 → 2018 미추홀구
    "경기": ("여주군", "화성군", "광주군", "양주군", "포천군"),  # 시 승격
    "충북": ("청원군",),  # 2014 청주시 통합
    "충남": ("당진군", "연기군"),  # 2012 당진시 승격, 연기군 → 세종
    "경북": ("군위군",),  # 2023 대구 편입
    "경남": ("마산시", "진해시"),  # 2010 창원시 통합
    "제주": ("북제주군", "남제주군"),  # 2006 제주시·서귀포시 통합
}


# 일반구(자치구가 아닌 행정구)가 있는 시 → 일반구. 주소에서는 '수원시 장안구'처럼 시 다음에 온다.
GENERAL_GU: dict[str, tuple[str, ...]] = {
    "수원시": ("장안구", "권선구", "팔달구", "영통구"),
    "성남시": ("수정구", "중원구", "분당구"),
    "안양시": ("만안구", "동안구"),
    "안산시": ("상록구", "단원구"),
    "고양시": ("덕양구", "일산동구", "일산서구"),
    "용인시": ("처인구", "기흥구", "수지구"),
    "부천시": ("원미구", "소사구", "오정구"),  # 2016 폐지 → 2024 다시 설치
    "화성시": ("만세구", "효행구", "병점구", "동탄구"),  # 2026-02 신설
    "청주시": ("상당구", "서원구", "흥덕구", "청원구"),
    "천안시": ("동남구", "서북구"),
    "전주시": ("완산구", "덕진구"),
    "포항시": ("남구", "북구"),
    "창원시": ("의창구", "성산구", "마산합포구", "마산회원구", "진해구"),
}

OLD_GENERAL_GU: dict[str, tuple[str, ...]] = {
    "고양시": ("일산구",),  # 2005 일산동구·일산서구로 분구
    "마산시": ("합포구", "회원구"),  # 2010 창원시 통합 → 마산합포구·마산회원구
}


def _build_general_gu() -> dict[str, frozenset[str]]:
    merged: dict[str, set[str]] = defaultdict(set)
    for table in (GENERAL_GU, OLD_GENERAL_GU):
        for si, names in table.items():
            merged[si].update(names)
    return {si: frozenset(s) for si, s in merged.items()}


GENERAL_GU_ALL: dict[str, frozenset[str]] = _build_general_gu()  # 시 → 일반구 (현재 + 옛 이름)

# 구 이름 전체 (일반구 + 광역시 자치구). 시 다음의 단어가 이 중 하나일 때만 '구'로 보고 대조한다
GU_NAMES: frozenset[str] = frozenset(
    {gu for names in GENERAL_GU_ALL.values() for gu in names}
    | {name for table in (SIGUNGU, OLD_SIGUNGU) for names in table.values() for name in names if name.endswith("구")}
)

GU_CITIES: dict[str, frozenset[str]] = {  # 일반구 → 그 구가 있는(있었던) 시들
    gu: frozenset(si for si, names in GENERAL_GU_ALL.items() if gu in names)
    for gu in {g for names in GENERAL_GU_ALL.values() for g in names}
}


def split_si_gu(token: str) -> tuple[str, str] | None:
    """'포항시남구' → ('포항시', '남구'): 시 뒤에 구가 붙어 있으면 나눠서 돌려준다."""
    for si in _CITIES_LONGEST_FIRST:
        if token.startswith(si) and token[len(si):] in GU_NAMES:
            return si, token[len(si):]
    return None


def gu_mismatch(si: str, gu: str) -> str | None:
    """시 다음의 구가 그 시의 일반구가 아니면 설명 문구. 구 이름이 아니면(읍·면·동, 도로명 등) None."""
    own = GENERAL_GU_ALL.get(si, frozenset())
    if gu not in GU_NAMES or gu in own:
        return None
    where = f"{si}의 구: {', '.join(GENERAL_GU.get(si) or sorted(own))}" if own else f"{si}에는 구가 없습니다"
    others = sorted(GU_CITIES.get(gu, ()))
    hint = f" '{gu}' 은(는) {', '.join(others)}에 있습니다." if others else ""
    return f"{si}에는 '{gu}' 이(가) 없습니다 ({where}).{hint}"


def _build() -> dict[str, frozenset[str]]:
    owners: dict[str, set[str]] = defaultdict(set)
    for table in (SIGUNGU, OLD_SIGUNGU):
        for sido, names in table.items():
            for name in names:
                owners[name].add(sido)
    return {name: frozenset(s) for name, s in owners.items()}


SIGUNGU_OWNERS: dict[str, frozenset[str]] = _build()  # 시군구 → 그 이름이 있는(있었던) 시도 약칭들
_CITIES_LONGEST_FIRST = sorted((n for n in SIGUNGU_OWNERS if n.endswith("시")), key=len, reverse=True)


def parse_sigungu(text: str) -> tuple[str, str, bool] | None:
    """시군구 부분 '수원시 장안구' / '포항시남구' / '양양군' → (시군구, 구, 붙여 썼는지). 아는 시군구가 아니면 None.

    text 는 시군구로 시작하는 문자열 (주소에서 시도명을 뺀 나머지, 또는 시군구 컬럼 값).
    """
    parts = text.split()
    if not parts:
        return None
    if parts[0] in SIGUNGU_OWNERS:
        gu = parts[1] if len(parts) > 1 and parts[0].endswith("시") else ""
        return parts[0], gu, False
    if glued := split_si_gu(parts[0]):
        return glued[0], glued[1], True
    return None
