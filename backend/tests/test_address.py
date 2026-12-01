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
