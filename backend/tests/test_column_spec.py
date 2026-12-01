"""포털 컬럼 정의(데이터 항목 정보) 수집과 대조 규칙 — 실제 사례: 한국철도공사_화물열차운행 시간표"""

from collections import Counter

from app.core.config import Settings
from app.parsing.csv_io import read_csv
from app.sources.datagokr import parse_column_defs
from app.validation.column_spec import SpecType, match_specs
from app.validation.engine import validate

HTML = """
<table class="tbl col data bg"><caption>데이터 항목 표</caption>
<thead><tr><th>항목명</th></tr></thead>
<tbody>
<tr><td>열차종별</td><td></td><td><div class="inner-wrap">열차를 종류에 따라 구별함</div></td><td>명칭_명</td>
    <td>고정문자형(CHAR)</td><td>4</td><td>해당없음</td><td>해당없음</td><td></td><td></td><td></td><td>-</td></tr>
<tr><td>열차번호</td><td></td><td><div class="inner-wrap">열차를 식별하기 위해 붙이는 숫자</div></td>
    <td>번호_일련번호</td><td>숫자형(NUMERIC)</td><td>4</td><td>9999</td><td>해당없음</td><td></td><td></td><td></td>
    <td>-</td></tr>
<tr><td>운행요일</td><td></td><td>열차가 운행을 한 요일</td><td>내용_내용</td><td>가변문자형(VARCHAR)</td><td>14</td>
    <td>해당없음</td><td>해당없음</td><td></td><td></td><td></td><td>-</td></tr>
</tbody></table>
"""


def test_parse_column_defs_from_detail_page() -> None:
    cols = parse_column_defs(HTML)
    assert [c["name"] for c in cols] == ["열차종별", "열차번호", "운행요일"]
    assert cols[1]["data_type"] == "숫자형(NUMERIC)"
    assert cols[1]["max_length"] == "4"
    assert cols[1]["format"] == "9999"
    assert parse_column_defs("<html></html>") == []


def test_match_specs_by_normalized_name() -> None:
    specs = match_specs(["열차 종별", "열차번호", "비고"], parse_column_defs(HTML))
    assert specs.available
    assert specs.get(0) is not None and specs.get(0).data_type == SpecType.CHAR  # 공백 차이 무시
    assert specs.get(1).max_length == 4 and specs.get(1).format == "9999"
    assert specs.unmatched_columns == [2]  # '비고' 는 정의에 없음
    assert [s.name for s in specs.unmatched_specs] == ["운행요일"]


def _issues(csv_text: str):
    meta = {"columns": parse_column_defs(HTML)}
    return validate(read_csv(csv_text.encode()), Settings(), portal_meta=meta).issues


def test_spec_rules_against_real_case() -> None:
    rows = ["화물,3001,매일"] * 30 + ["화물,P3092,매일", "화물,30011,매일", "화물,1,월화수목금토일반복"]
    issues = _issues("열차종별,열차번호,운행요일\n" + "\n".join(rows) + "\n")
    by_rule = Counter(i.rule_code for i in issues)
    # P3092: 숫자형으로 정의됐는데 숫자 아님 (C002 오류), 추론 기반 V002 는 중복으로 내지 않음
    [c002] = [i for i in issues if i.rule_code == "C002"]
    assert c002.value == "P3092" and c002.severity == "error"
    assert by_rule["V002"] == 0
    # 30011: 최대 4자리 초과 (C003), 표현방식 9999 불일치 (C004)
    c003 = [i for i in issues if i.rule_code == "C003"]
    assert [(i.value, i.column_name) for i in c003] == [("30011", "열차번호"), ("월화수목금토일반복", "운행요일")] or \
        [i.value for i in c003] == ["30011"]
    # 표현방식 9999 = 정수 최대 4자리 → 30011(5자리)만 위반, 1(1자리)은 정상
    assert {i.value for i in issues if i.rule_code == "C004"} == {"30011"}
    assert by_rule["C001"] == 0


def test_spec_structure_mismatch_and_no_spec() -> None:
    issues = _issues("열차종별,열차번호,비고\n화물,3001,x\n")
    msgs = [i.message for i in issues if i.rule_code == "C001"]
    assert any("'운행요일' 컬럼이 파일에 없습니다" in m for m in msgs)
    assert any("'비고' 컬럼은 포털 컬럼 정의에 없습니다" in m for m in msgs)
    # 포털 정의가 없으면 C 규칙은 아무것도 내지 않는다
    plain = validate(read_csv(b"a,b\n1,x\n"), Settings()).issues
    assert not [i for i in plain if i.rule_code.startswith("C")]


def test_numeric_spec_comma_and_missing_token_are_warnings() -> None:
    issues = _issues("열차종별,열차번호,운행요일\n화물,\"1,234\",매일\n화물,-,매일\n")
    c002 = sorted((i.value, i.severity) for i in issues if i.rule_code == "C002")
    assert c002 == [("-", "warning"), ("1,234", "warning")]


def test_row_count_meta_rule_receives_detail_meta() -> None:
    # M001 은 상세 페이지 메타('전체 행')를 받아야 동작한다 (version_service 가 portal_meta['detail'] 을 넘김)
    issues = validate(read_csv(b"a\n1\n2\n"), Settings(), portal_meta={"전체 행": "3"}).issues
    assert [i.rule_code for i in issues if i.rule_code == "M001"] == ["M001"]


def test_digit_mask_is_upper_bound_of_digits() -> None:
    from app.validation.column_spec import ColumnSpec
    from app.validation.rules.column_spec import _format_matcher

    def ok(fmt: str, v: str) -> bool:
        m = _format_matcher(ColumnSpec("x", SpecType.NUMERIC, "숫자형(NUMERIC)", 20, fmt, None))
        assert m is not None
        return m.check(v)

    assert ok("9999999", "1303") and ok("9999999", "1,234,567") and not ok("9999999", "12373198")
    assert ok("9|99", "7") and ok("9|99", "42") and not ok("9|99", "100")
    assert not ok("9", "2.5")  # 소수점 없는 마스크 → 정수만
    assert ok("99|999|999.999", "12.345") and not ok("99|999|999.999", "1.2345")
