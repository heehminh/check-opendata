"""이슈의 자동 수정 제안값(suggestion): 화면 편집에서 바꿀 값으로 미리 채운다."""

from app.core.config import Settings
from app.parsing.csv_io import read_csv
from app.validation.engine import validate
from app.validation.rules.values import convert_format


def _suggestions(text: str, code: str, **meta) -> list[tuple[str | None, str | None]]:
    issues = validate(read_csv(text.encode()), Settings(), portal_meta=meta).issues
    return [(i.value, i.suggestion) for i in issues if i.rule_code == code]


def test_whitespace_suggestion_fixes_both_problems() -> None:
    got = _suggestions('a,b\n"  서울  역 ",x\n', "V003")
    assert got == [("  서울  역 ", "서울 역"), ("  서울  역 ", "서울 역")]


def test_missing_token_suggests_blank() -> None:
    body = "\n".join(f"{i}" for i in range(30))
    assert ("-", "") in _suggestions("n\n" + body + "\n-\n", "V006")


def test_category_variant_suggests_major() -> None:
    body = "\n".join(["서울역"] * 5 + ["서울 역"])
    assert _suggestions("역\n" + body + "\n", "D003") == [("서울 역", "서울역")]


def test_newline_and_control_chars() -> None:
    got = _suggestions('a\n"첫줄\n둘째\x07줄"\n', "S005")
    assert {s for _, s in got} == {"첫줄 둘째줄"}


def test_convert_format() -> None:
    assert convert_format("1,234.5", "plain") == "1234.5"
    assert convert_format("-1234567", "comma") == "-1,234,567"
    assert convert_format("2024.1.5", "YYYY-MM-DD") == "2024-01-05"
    assert convert_format("2024/01/05 10:30", "YYYY-MM-DD hh:mm") == "2024-01-05 10:30"
    assert convert_format("2024.3", "YYYY-MM") == "2024-03"


def test_format_mix_suggests_major_format() -> None:
    body = "\n".join(f"2024-01-{d:02d}" for d in range(1, 21))
    assert _suggestions("d\n" + body + "\n2024.02.01\n", "V005") == [("2024.02.01", "2024-02-01")]


def test_address_typo_suggests_fixed_address() -> None:
    rows = ["경북 상주시 무양동", "경북 김천시 평화동", "전남 순천시 역전길 1"] * 4 + ["경뷱 상주시 함창읍"]
    data = "번호,주소\n" + "\n".join(f"{i},{a}" for i, a in enumerate(rows)) + "\n"
    assert ("경뷱 상주시 함창읍", "경북 상주시 함창읍") in _suggestions(data, "A001")


def test_judgement_rules_have_no_suggestion() -> None:
    meta = {"columns": [{"name": "총량수", "data_type": "가변문자형(VARCHAR)", "max_length": "1"}]}
    got = _suggestions("총량수\n" + "\n".join(["6"] * 30 + ["10"]) + "\n", "C003", **meta)  # 드문 1건 → 셀
    assert got == [("10", None)]


def test_convert_format_returns_none_when_unsure() -> None:
    assert convert_format("007", "comma") is None  # 앞자리 0 이 사라지므로 제안하지 않음
    assert convert_format("abc", "comma") is None
    assert convert_format("20240105", "YYYY-MM-DD") is None  # 구분자 없는 값은 나누지 않음
    assert convert_format("2024-01-05", "YYYYMMDD") is None  # 구분자 없는 형식으로는 바꾸지 않음
    assert convert_format("0", "comma") == "0"
    assert convert_format("+1234.50", "comma") == "+1,234.50"


def test_open_end_sentinel_suggests_major_year() -> None:
    body = "\n".join(["2020-01-01,9999-12-31"] * 10 + ["2020-01-01,2199-12-31"])
    assert _suggestions("시작,종료\n" + body + "\n", "V004") == [("2199-12-31", "9999-12-31")]


def test_numeric_spec_comma_suggests_plain_number() -> None:
    meta = {"columns": [{"name": "수량", "data_type": "숫자형(NUMERIC)"}]}
    got = _suggestions("수량\n" + "\n".join(["1234"] * 30 + ['"1,234"']) + "\n", "C002", **meta)
    assert got == [("1,234", "1234")]


def _address(rows: list[str]) -> list[tuple[str | None, str | None]]:
    return _suggestions("번호,주소\n" + "\n".join(f"{i},{a}" for i, a in enumerate(rows)) + "\n", "A001")


def test_address_suggestions() -> None:
    # 시와 구 붙여쓰기 → 띄어쓰기
    assert _address(["경기 수원시 장안구 정자동"] * 6 + ["경기 수원시장안구 영화동"]) == [
        ("경기 수원시장안구 영화동", "경기 수원시 장안구 영화동"),
    ]
    # 시도명과 시군구 붙여쓰기
    assert _address(["경북 상주시 무양동"] * 6 + ["경북상주시 함창읍"]) == [("경북상주시 함창읍", "경북 상주시 함창읍")]
    # 시도명 없음 (시도가 하나로 정해지면 앞에 붙임, 시·구 붙여쓰기도 함께)
    assert _address(["경기 수원시 장안구 정자동"] * 6 + ["수원시장안구 영화동", "상주시 무양동"]) == [
        ("수원시장안구 영화동", "경기 수원시 장안구 영화동"),
        ("상주시 무양동", "경북 상주시 무양동"),
    ]
    # 시도명 표기 혼용 → 컬럼의 주된 표기로
    assert _address(["경상북도 상주시 무양동"] * 6 + ["경북 상주시 함창읍"]) == [
        ("경북 상주시 함창읍", "경상북도 상주시 함창읍"),
    ]
