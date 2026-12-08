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
