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
    # 정상 숫자 사이에 섞인 소수의 쉼표·결측 표기 → 셀 단위 경고 (과반이면 컬럼 단위로 바뀜, 아래 테스트)
    rows = "\n".join(["화물,3001,매일"] * 10 + ['화물,"1,234",매일', "화물,-,매일"])
    issues = _issues("열차종별,열차번호,운행요일\n" + rows + "\n")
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


# ---- 컬럼 값의 과반이 정의와 다르면: 데이터가 아니라 정의(형식)를 고칠 문제 → 컬럼 단위 1건 ----

def _result(csv_text: str):
    meta = {"columns": parse_column_defs(HTML)}
    return validate(read_csv(csv_text.encode()), Settings(), portal_meta=meta)


def _rows(n: int, *, train: str = "3001", days: str = "매일") -> list[str]:
    return [f"화물,{train},{days}"] * n


def test_max_length_on_most_values_is_definition_issue() -> None:
    # 실제 사례: 예약집계 '집계일자' 최대길이 5 로 정의, 값은 전부 '2023-01-01'(10자) → 정의를 고쳐야 함
    result = _result("열차종별,열차번호,운행요일\n" + "\n".join(_rows(40, days="가" * 15)) + "\n")  # 최대 14자 정의
    c003 = [i for i in result.issues if i.rule_code == "C003"]
    assert len(c003) == 1  # 셀 40건이 아니라 컬럼 단위 1건
    [issue] = c003
    assert issue.row_index is None and issue.column_name == "운행요일"
    assert issue.message.startswith("[컬럼 정의 수정 필요]") and "최대길이를 15 이상으로" in issue.message
    [fix] = result.summary["spec_fixes"]
    assert (fix["rule"], fix["field"], fix["current"], fix["suggested"], fix["kind"]) == (
        "C003", "최대길이", "14", "15", "definition")
    assert (fix["violations"], fix["checked"]) == (40, 40)


def test_minority_violations_stay_cell_level() -> None:
    result = _result("열차종별,열차번호,운행요일\n" + "\n".join(_rows(30) + ["화물,30011,매일"]) + "\n")
    [c003] = [i for i in result.issues if i.rule_code == "C003"]
    assert c003.row_index == 30 and c003.value == "30011"
    assert result.summary["spec_fixes"] == []


def test_numeric_definition_with_mostly_text_suggests_varchar() -> None:
    rows = [f"화물,P{3000 + i},매일" for i in range(30)] + _rows(5)
    result = _result("열차종별,열차번호,운행요일\n" + "\n".join(rows) + "\n")
    [c002] = [i for i in result.issues if i.rule_code == "C002"]
    assert c002.row_index is None and c002.severity == "error"
    assert "가변문자형(VARCHAR), 최대길이 5" in c002.message
    assert result.summary["spec_fixes"][0]["field"] == "데이터타입"


def test_numeric_column_written_with_commas_is_format_issue() -> None:
    rows = ['화물,"1,234",매일'] * 20 + _rows(5)
    result = _result("열차종별,열차번호,운행요일\n" + "\n".join(rows) + "\n")
    [c002] = [i for i in result.issues if i.rule_code == "C002"]
    assert c002.message.startswith("[표기 형식 일괄 수정 필요]") and c002.severity == "warning"
    assert result.summary["spec_fixes"][0]["kind"] == "format"


def test_format_mask_on_most_values_suggests_actual_mask() -> None:
    # 열차번호 표현방식 9999(정수 4자리)인데 대부분 5자리 → C003·C004 모두 컬럼 단위로 정의 수정 제안
    rows = [f"화물,{30000 + i},매일" for i in range(20)] + _rows(3)
    result = _result("열차종별,열차번호,운행요일\n" + "\n".join(rows) + "\n")
    by_rule = Counter(i.rule_code for i in result.issues)
    assert by_rule["C003"] == 1 and by_rule["C004"] == 1
    [c004] = [i for i in result.issues if i.rule_code == "C004"]
    assert "'99999' 로 수정" in c004.message
    assert {f["field"] for f in result.summary["spec_fixes"]} == {"최대길이", "표현방식"}


# ---- 최대길이·자릿수 초과는 과반이 아니어도, 반복되거나 5% 이상이면 정의 문제 ----

def _tids(values: list[str]):
    """실제 사례: 한국철도공사_여객행선안내(TIDS)_열차조성정보 '총량수' 가변문자형 최대길이 1."""
    meta = {"columns": [{"name": "총량수", "data_type": "가변문자형(VARCHAR)", "max_length": "1"}]}
    data = "총량수\n" + "\n".join(values) + "\n"
    return validate(read_csv(data.encode()), Settings(), portal_meta=meta)


def test_tids_total_cars_is_definition_issue() -> None:
    # 실제 분포: 1,000행 중 '10' 265건, '20' 200건 (46.5%, 과반 미만)이 최대길이 1 초과
    values = ["10"] * 265 + ["6"] * 217 + ["20"] * 200 + ["4"] * 104 + ["3"] * 92 + ["7"] * 122
    result = _tids(values)
    [c003] = [i for i in result.issues if i.rule_code == "C003"]
    assert c003.row_index is None and c003.message.startswith("[컬럼 정의 수정 필요]")
    assert "46%" in c003.message or "47%" in c003.message
    assert "'10' 265건" in c003.message and "최대길이를 2 이상으로" in c003.message
    [fix] = result.summary["spec_fixes"]
    assert (fix["current"], fix["suggested"], fix["violations"], fix["checked"]) == ("1", "2", 465, 1000)


def test_repeated_overflow_value_is_definition_issue_even_if_rare() -> None:
    # 1% 뿐이지만 같은 값이 반복 → 원래 있는 값 (예: 문화시설 '중분류' 비대면드라이브인문화생활 3,434건)
    result = _tids(["5"] * 198 + ["12", "12"])
    [c003] = [i for i in result.issues if i.rule_code == "C003"]
    assert c003.row_index is None and "반복" in c003.message


def test_overflow_over_five_percent_is_definition_issue() -> None:
    result = _tids(["5"] * 90 + [str(10 + i) for i in range(6)])  # 서로 다른 6건 = 6.25%
    [c003] = [i for i in result.issues if i.rule_code == "C003"]
    assert c003.row_index is None and "드문 입력 실수로 보기 어려워" in c003.message


def test_rare_distinct_overflow_stays_cell_level() -> None:
    result = _tids(["5"] * 97 + ["12", "34", "56"])  # 서로 다른 3건 = 3%
    c003 = [i for i in result.issues if i.rule_code == "C003"]
    assert [i.value for i in c003] == ["12", "34", "56"] and all(i.row_index is not None for i in c003)
    assert result.summary["spec_fixes"] == []


def test_many_distinct_overflows_are_definition_issue_even_if_rare() -> None:
    # 실제 사례: 역간최단거리 '구간거리내용' — 서로 다른 긴 값 2,860건(1.3%) → 입력 실수로 보기 어려움
    result = _tids(["5"] * 9900 + [str(10 + i) for i in range(100)])  # 서로 다른 100건 = 1%
    [c003] = [i for i in result.issues if i.rule_code == "C003"]
    assert c003.row_index is None and "100건이나 돼" in c003.message


# ---- 숫자 자릿수 표현방식(C004): 숫자가 아닌 값은 정의 문제의 근거가 아님 ----

def _masked(values: list[str]):
    """문자형 컬럼에 숫자 자릿수 표현방식(9999)이 정의된 경우."""
    meta = {"columns": [{"name": "코드", "data_type": "가변문자형(VARCHAR)", "format": "9999"}]}
    data = "코드\n" + "\n".join(values) + "\n"
    return validate(read_csv(data.encode()), Settings(), portal_meta=meta)


def test_repeated_non_numeric_in_digit_mask_stays_cell_level() -> None:
    # '미정' 이 반복돼도 자릿수가 넘친 게 아니라 형식이 틀린 값 → '9999 → 9999' 같은 무의미한 정의 수정 제안 금지
    result = _masked(["1234"] * 98 + ["미정", "미정"])
    c004 = [i for i in result.issues if i.rule_code == "C004"]
    assert [i.value for i in c004] == ["미정", "미정"] and all(i.row_index is not None for i in c004)
    assert result.summary["spec_fixes"] == []


def test_digit_overflow_is_definition_issue_but_non_numeric_still_flagged() -> None:
    # 자릿수만 넘친 값 반복 → 정의 문제(실제 최대 자릿수로 제안). 섞여 있는 숫자 아닌 값은 따로 셀마다 표시
    result = _masked(["1234"] * 96 + ["12345", "12345", "미정", "A-1"])
    c004 = [i for i in result.issues if i.rule_code == "C004"]
    [wide] = [i for i in c004 if i.row_index is None]
    assert "'99999' 로 수정" in wide.message and "미정" not in wide.message
    assert sorted(i.value for i in c004 if i.row_index is not None) == ["A-1", "미정"]
    [fix] = result.summary["spec_fixes"]
    assert (fix["suggested"], fix["violations"]) == ("99999", 2)
