"""주소 시도명 규칙 — 실제 사례: 한국철도공사_역명(한글_영어_한자)정보"""

from app.core.config import Settings
from app.parsing.csv_io import read_csv
from app.validation.engine import validate
from app.validation.korean import suggest_sido

ROWS = [
    "전남 장성군 북이면 사거리", "전남 순천시 역전길 1", "경북 상주시 무양동", "경북 김천시 평화동",
    "충남 천안시 동남구", "충북 청주시 흥덕구", "경남 밀양시 중앙로", "대구 동구 동대구로 550",
]


def _a001(rows: list[str]):
    data = ("번호,역명,주소\n" + "\n".join(f"{i},역{i},{a}" for i, a in enumerate(rows))).encode()
    return [i for i in validate(read_csv(data), Settings()).issues if i.rule_code == "A001"]


def test_suggest_sido_typo() -> None:
    assert suggest_sido("경뷱") == "경북"
    assert suggest_sido("상주시") is None
    assert suggest_sido("경북") is None


def test_typo_is_error_with_suggestion() -> None:
    [issue] = _a001(ROWS * 3 + ["경뷱 상주시 함창읍 가야로 2"])
    assert issue.severity == "error"
    assert "'경북'" in issue.message
    assert issue.row_index == len(ROWS) * 3


def test_minority_full_name_is_flagged() -> None:
    [issue] = _a001(ROWS * 3 + ["전라남도 장성군 장성읍 안평리"])
    assert issue.severity == "warning"
    assert "'전남'" in issue.message


def test_city_style_and_missing_sido() -> None:
    issues = _a001(ROWS * 3 + ["대구시 북구 태평로", "보성군 보성읍 역전길"])
    messages = " ".join(i.message for i in issues)
    assert "'대구' 로 통일" in messages
    assert "시도명 없이 '보성군'" in messages


def test_consistent_column_has_no_issue() -> None:
    assert _a001(ROWS * 3) == []


def test_sigungu_dictionary_counts() -> None:
    from app.validation.sigungu import SIGUNGU

    # 기초자치단체 226 + 2026-07 인천 개편(중구·동구 → 제물포구·영종구, 서구 → 서구·검단구)으로 +1, 제주 행정시 2
    assert sum(len(v) for k, v in SIGUNGU.items() if k != "제주") == 227
    assert len(SIGUNGU) == 17


def test_sigungu_not_in_sido_is_error_with_suggestion() -> None:
    [issue] = _a001(ROWS * 3 + ["경북 순천시 역전길 1"])
    assert issue.severity == "error"
    assert "경북에는 '순천시' 이(가) 없습니다" in issue.message and "'전남'" in issue.message


def test_sigungu_suggestion_follows_row_style() -> None:
    [issue] = _a001(["경상북도 상주시 무양동"] * 20 + ["경상북도 순천시 역전길 1"])
    assert "'전라남도'" in issue.message


def test_ambiguous_sigungu_lists_candidates() -> None:
    [issue] = _a001(ROWS * 3 + ["경북 중구 중앙로 1"])
    assert "경북에는 '중구'" in issue.message and "서울" in issue.message and "부산" in issue.message


def test_old_and_unknown_sigungu_are_not_flagged() -> None:
    # 옛 이름(경북 군위군 → 대구, 경남 마산시 → 창원시)과 사전에 없는 둘째 단어(도로명, 읍)는 판단하지 않음
    old = [
        "경북 군위군 군위읍", "대구 군위군 군위읍", "경남 마산시 합포구", "인천 중구 제물량로", "세종 조치원읍 대첩로",
    ]
    assert _a001(ROWS * 3 + old) == []


def test_old_and_new_sido_name_mixed() -> None:
    rows = ["강원특별자치도 춘천시 중앙로 1"] * 10 + ["강원도 강릉시 경강로 2"] * 3
    issues = _a001(rows)
    assert len(issues) == 3 and {i.row_index for i in issues} == {10, 11, 12}
    assert "'강원특별자치도' 로 통일" in issues[0].message
    assert _a001(["강원도 강릉시 경강로 2"] * 5) == []  # 옛 이름만 쓰면 (예전 자료) 표시 안 함


def test_style_fix_prefers_current_full_name() -> None:
    rows = ["강원특별자치도 춘천시"] * 5 + ["강원도 강릉시"] * 6 + ["경기도 수원시"] * 10 + ["강원 원주시"]
    issues = _a001(rows)
    [style] = [i for i in issues if "표기 혼용" in i.message]
    assert "'강원특별자치도' 로 통일" in style.message


def test_station_name_ending_in_gu_is_not_missing_sido() -> None:
    # 실제 사례: 차세대예약발매_자동발매기설정내역 '도착예발역명'
    # (서울·대전·부산 등 역 이름이 시도명과 같아 주소 컬럼으로 판정됨)
    assert _a001(ROWS * 3 + ["동대구", "서대구"]) == []


def test_sido_glued_to_sigungu() -> None:
    # 실제 사례: 임대 관리 현황 '경북영천시 완산동 891-3'
    [issue] = _a001(ROWS * 3 + ["경북영천시 완산동 891-3"])
    assert "띄어쓰기" in issue.message and "'경북 영천시'" in issue.message


def test_missing_sido_suggests_owner() -> None:
    issues = _a001(ROWS * 3 + ["보성군 보성읍 역전길", "중구 세종대로 110"])
    messages = [i.message for i in issues]
    assert any("'전남 보성군' 처럼" in m for m in messages)
    assert any("'중구' 으로 시작합니다. 다른 주소처럼" in m for m in messages)


def _pairs(rows: list[tuple[str, str]]):
    data = ("우편번호,시도,시군구,읍면동\n" + "\n".join(f"{i},{s},{g},가동" for i, (s, g) in enumerate(rows))).encode()
    return [i for i in validate(read_csv(data), Settings()).issues if i.rule_code == "A001"]


PAIRS = [("강원", "양양군"), ("경기", "수원시 장안구"), ("인천", "남동구"), ("대구", "군위군"), ("경북", "군위군"),
         ("서울", "중구"), ("세종", "세종시"), ("전남", "순천시")]


def test_separate_sido_and_sigungu_columns_match() -> None:
    assert _pairs(PAIRS * 3) == []


def test_separate_columns_mismatch_is_error_on_sigungu_cell() -> None:
    [issue] = _pairs(PAIRS * 3 + [("경북", "순천시")])
    assert issue.severity == "error" and issue.column_name == "시군구" and issue.row_index == len(PAIRS) * 3
    assert "'시도' 은(는) '경북' 인데 '순천시' 은(는) 전남에 있습니다" in issue.message


def test_general_gu_dictionary() -> None:
    from app.validation.sigungu import GENERAL_GU, SIGUNGU, gu_mismatch, split_si_gu

    cities = {n for v in SIGUNGU.values() for n in v}
    assert set(GENERAL_GU) <= cities  # 일반구가 있는 시는 모두 시군구 사전에 있어야 함
    assert split_si_gu("포항시남구") == ("포항시", "남구")
    assert split_si_gu("수원시장안구") == ("수원시", "장안구")
    assert split_si_gu("남양주시") is None and split_si_gu("동대구") is None
    assert gu_mismatch("수원시", "장안구") is None
    assert gu_mismatch("수원시", "조원동") is None  # 구가 아닌 단어는 판단하지 않음
    assert gu_mismatch("마산시", "합포구") is None  # 옛 이름
    assert "성남시" in (gu_mismatch("수원시", "분당구") or "")
    assert "구가 없습니다" in (gu_mismatch("광명시", "중구") or "")


GU_ROWS = ["경기 수원시 장안구 정자로 1", "경기 성남시 분당구 판교로 2", "경북 포항시 남구 대잠동",
           "충남 천안시 동남구 대흥로 3", "경남 창원시 마산합포구 3·15대로", "경기 광명시 광명로 4"]


def test_gu_not_in_city_is_error() -> None:
    [issue] = _a001(GU_ROWS * 3 + ["경기 수원시 분당구 정자일로 5"])
    assert issue.severity == "error" and "수원시에는 '분당구'" in issue.message and "성남시" in issue.message


def test_si_gu_glued_in_address() -> None:
    issues = _a001(GU_ROWS * 3 + ["경북 포항시남구 대잠동", "포항시북구 흥해읍"])
    messages = " ".join(i.message for i in issues)
    assert "'포항시남구' → '포항시 남구'" in messages
    assert "'경북 포항시 북구' 처럼 써 주세요" in messages
    assert all(i.severity == "warning" for i in issues)


def test_glued_si_gu_with_wrong_gu_reports_both() -> None:
    issues = _a001(GU_ROWS * 3 + ["경기 수원시분당구 정자일로 5"])
    assert {i.severity for i in issues} == {"warning", "error"}


def test_gu_in_sigungu_column() -> None:
    pairs = [("경기", "수원시 장안구"), ("경북", "포항시 남구"), ("강원", "양양군"), ("인천", "남동구")] * 3
    [issue] = _pairs(pairs + [("경기", "수원시 분당구")])
    assert issue.column_name == "시군구" and "수원시에는 '분당구'" in issue.message


def test_glued_minority_in_sigungu_column() -> None:
    pairs = [("경기", "수원시 장안구"), ("경북", "포항시 남구"), ("강원", "양양군")] * 3
    [issue] = _pairs(pairs + [("경북", "포항시북구")])
    assert "시와 구 표기 혼용" in issue.message and "'포항시 북구'" in issue.message
    # 컬럼 전체가 붙여 쓰기로 일관되면 표시하지 않음
    assert _pairs([("경기", "수원시장안구"), ("경북", "포항시남구"), ("강원", "양양군")] * 3) == []


def test_province_full_name_does_not_outvote_city_style() -> None:
    # 실제 사례: 임대 관리 현황 '소재지'
    # 경기도·강원도가 많아 '정식 명칭이 대부분'으로 잘못 보고 서울시 → 서울특별시를 권장했음
    rows = ["경기도 수원시 팔달구"] * 40 + ["강원도 춘천시"] * 20 + ["서울시 중구 봉래동"] * 13 + ["인천시 부평구"] * 8
    rows += ["광주광역시 북구"] * 10  # 광주는 'OO시' 표기가 없어 정식 명칭이 곧 평소 표기
    assert _a001(rows) == []


def test_minority_official_name_among_city_style() -> None:
    rows = ["경기도 수원시 팔달구"] * 40 + ["서울시 중구 봉래동"] * 13 + ["서울특별시 종로구"] * 2
    issues = _a001(rows)
    assert len(issues) == 2 and all("'서울시' 로 통일" in i.message for i in issues)
    assert "'서울시·경기도' 식 표기" in issues[0].message


def test_short_names_among_city_style_suggest_common_form() -> None:
    rows = ["경기도 수원시 팔달구"] * 40 + ["서울시 중구"] * 13 + ["부산 동구 좌천동", "충남 아산시 온천동"]
    messages = sorted(i.message for i in _a001(rows))
    assert any("'부산시' 로 통일" in m for m in messages) and any("'충청남도' 로 통일" in m for m in messages)
