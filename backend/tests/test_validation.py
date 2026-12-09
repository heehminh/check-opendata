from collections import Counter
from datetime import date

from app.core.config import Settings
from app.db.models import Dataset, ReviewStatus, Severity
from app.parsing.csv_io import read_csv, write_csv
from app.services.catalog_service import _mark_stale_if_changed
from app.services.excel_service import export_xlsx, import_xlsx
from app.validation.engine import validate


def _csv(text: str, enc: str = "utf-8") -> bytes:
    return text.encode(enc)


def _codes(data: bytes, **meta: str) -> Counter[str]:
    result = validate(read_csv(data), Settings(), portal_meta=meta)
    return Counter(i.rule_code for i in result.issues)


def test_reads_cp949_and_roundtrips() -> None:
    raw = _csv('"역명","승차인원"\r\n"서울","100"\r\n', "cp949")
    table = read_csv(raw)
    assert table.encoding == "cp949"
    assert table.header == ["역명", "승차인원"]
    assert read_csv(write_csv(table)).rows == [["서울", "100"]]


def test_clean_file_has_no_errors() -> None:
    rows = "\n".join(f"역{i},{i * 10},2024-01-{i % 28 + 1:02d}" for i in range(40))
    codes = _codes(_csv("역명,인원,일자\n" + rows))
    assert not {c for c in codes if c.startswith(("S", "V"))}


def test_structure_issues() -> None:
    codes = _codes(_csv("a,a,\n1,2,3\n1,2\n,,\n4,5,6\n"))
    assert codes["S001"] == 3  # 중복된 'a' 2개 + 빈 컬럼명 1개
    assert codes["S002"] == 1
    assert codes["S003"] == 1


def test_type_mismatch_and_dates() -> None:
    body = "\n".join(f"{i},2024-01-01" for i in range(30))
    codes = _codes(_csv("n,d\n" + body + "\nabc,2024-02-30\n"))
    assert codes["V002"] == 1  # 'abc' in numeric column
    assert codes["V004"] == 1  # 2024-02-30


def test_open_end_sentinel_and_2400() -> None:
    body = "\n".join(["2020-01-01,9999-12-31,24:00"] * 10 + ["2020-01-01,2199-12-31,23:59"])
    issues = [i for i in validate(read_csv(_csv("시작,종료,시각\n" + body + "\n")), Settings()).issues
              if i.rule_code == "V004"]
    # 9999/2199 자체는 정상, 24:00 정상 — 섞여 쓴 소수 표기(2199) 1건만 경고
    assert [(i.row_index, i.severity) for i in issues] == [(10, "warning")]
    assert "9999-12-31 로 통일" in issues[0].message


def test_required_fill_tiers_by_row_count() -> None:
    s = Settings()
    assert [s.required_fill_ratio(n) for n in (10, 20, 21, 100, 1_000, 5_000, 10_001)] == [
        0.90, 0.90, 0.95, 0.95, 0.98, 0.995, 0.999,
    ]


def _v001(rows: int, blanks: int) -> int:
    body = "\n".join(f"{i}," for i in range(blanks)) + "\n" + "\n".join(f"{i},x" for i in range(blanks, rows))
    return _codes(_csv("id,v\n" + body + "\n"))["V001"]


def test_missing_value_small_table_flags_single_blank() -> None:
    assert _v001(30, 1) == 1  # 30행 중 1칸(96.7%) ≥ 95% → 필수 컬럼의 누락


def test_missing_value_large_table_needs_higher_fill() -> None:
    assert _v001(2_000, 20) == 0  # 99% < 99.5% → 원래 비워 두는 컬럼으로 보고 표시 안 함
    assert _v001(2_000, 5) == 5  # 99.75% ≥ 99.5% → 누락 의심


def test_missing_value_message_shows_basis() -> None:
    from app.validation.rules.values import _pct

    assert _pct(0.995) == "99.5%" and _pct(0.99) == "99%" and _pct(0.9996) == "99.96%"
    body = "\n".join([",x"] + [f"{i},x" for i in range(1, 30)])
    [issue] = [i for i in validate(read_csv(_csv("id,v\n" + body + "\n")), Settings()).issues if i.rule_code == "V001"]
    assert "30행 중 29행(96.7%)" in issue.message and "필수 판정 95% 이상" in issue.message


def test_multiple_problems_in_one_cell_are_all_reported() -> None:
    from app.services.dismissal_service import fingerprint

    table = read_csv(_csv('a,b\n" x  y ",1\n"ok\n\x01",2\n'))
    issues = validate(table, Settings()).issues
    cell0 = [i for i in issues if (i.row_index, i.column_index) == (0, 0) and i.rule_code == "V003"]
    assert {i.message for i in cell0} == {"값 앞뒤에 공백이 있습니다.", "연속된 공백이 있습니다."}
    cell1 = [i for i in issues if (i.row_index, i.column_index) == (1, 0) and i.rule_code == "S005"]
    assert len(cell1) == 2  # 제어문자 + 줄바꿈
    # 같은 셀·같은 규칙이어도 지문이 달라 각각 검토해제할 수 있다
    assert fingerprint(cell0[0], table) != fingerprint(cell0[1], table)


def test_negative_quantity_is_error_and_big_counts_are_not_outliers() -> None:
    # 실제 사례: 철도고객센터DB 예약집계 — 신청건수가 큰 건 정상, 음수는 오류
    counts = [str(25 + i % 10) for i in range(200)] + ["87", "99", "-3"]
    issues = validate(read_csv(_csv("집계일자,신청건수\n" + "\n".join(f"2023-01-01,{c}" for c in counts) + "\n")),
                      Settings()).issues
    v007 = [i for i in issues if i.rule_code == "V007"]
    assert [(i.value, i.severity) for i in v007] == [("-3", "error")]
    assert not [i for i in issues if i.rule_code == "D002"]  # 87, 99 는 이상치로 보지 않음


def test_negative_in_unnamed_column_is_warning_and_signed_columns_are_skipped() -> None:
    vals = [str(i) for i in range(1, 200)] + ["-9"]
    body = "\n".join(f"{v},{v}" for v in vals)
    issues = validate(read_csv(_csv("측정값,기온\n" + body + "\n")), Settings()).issues
    v007 = [(i.column_name, i.severity) for i in issues if i.rule_code == "V007"]
    assert v007 == [("측정값", "warning")]  # 99.5% 가 0 이상 → 경고, '기온'은 음수가 정상일 수 있어 제외


def test_delay_or_adjustment_columns_are_not_assumed_quantities() -> None:
    # 실제 사례: '발생지연시간수' -1 은 조기 도착일 수 있음 → 이름만으로 오류 처리하지 않고 분포로 판단
    common = [str(i % 30) for i in range(100)] + ["-1"] * 20  # 음수가 흔함(17%) → 정상 데이터로 보고 표시 안 함
    issues = validate(read_csv(_csv("발생지연시간수\n" + "\n".join(common) + "\n")), Settings()).issues
    assert not [i for i in issues if i.rule_code == "V007"]
    rare = [str(i % 30 + 1) for i in range(300)] + ["-1"]  # 음수가 드묾(0.3%) → 경고
    issues = validate(read_csv(_csv("발생지연시간수\n" + "\n".join(rare) + "\n")), Settings()).issues
    assert [i.severity for i in issues if i.rule_code == "V007"] == ["warning"]
    # 조정·보정 컬럼은 수량·건수라도 음수가 정상 (깎는 조정) → 드물어도 표시하지 않음
    for name in ("조정시간수", "조정 배분 량수", "보정건수"):
        issues = validate(read_csv(_csv(f"{name}\n" + "\n".join(rare) + "\n")), Settings()).issues
        assert not [i for i in issues if i.rule_code == "V007"], name


def test_code_column_mismatch_is_warning() -> None:
    body = "\n".join(str(3000 + i) for i in range(30))
    result = validate(read_csv(_csv("열차번호\n" + body + "\nP3092\n")), Settings())
    [issue] = [i for i in result.issues if i.rule_code == "V002"]
    assert issue.severity == "warning"


def test_outlier_skips_heavy_tailed_columns() -> None:
    # 소수의 튀는 값만 잡는다
    body = "\n".join(["10"] * 200 + ["11"] * 200 + ["9999"])
    assert _codes(_csv("측정값\n" + body + "\n"))["D002"] == 1
    # 넓게 퍼진 분포(10% 가 큰 값)는 건너뛴다
    body = "\n".join(["10"] * 180 + ["11"] * 180 + ["9999"] * 40)
    assert _codes(_csv("측정값\n" + body + "\n"))["D002"] == 0
    # '인원' 같은 수량 컬럼은 큰 값이 정상일 수 있어 이상치로 보지 않는다
    assert _codes(_csv("인원\n" + "\n".join(["10"] * 200 + ["11"] * 200 + ["9999"]) + "\n"))["D002"] == 0


def test_format_mix_and_whitespace_and_duplicates() -> None:
    body = "\n".join(f"x{i},2024-01-{i + 1:02d}" for i in range(20))
    codes = _codes(_csv("k,d\n" + body + "\n x1 ,2024.01.05\nx2,2024-01-03\n"))
    assert codes["V005"] == 1
    assert codes["V003"] == 1
    assert codes["D001"] == 1  # 'x2,2024-01-03' 중복


def test_duplicates_ignore_row_sequence_column() -> None:
    # 실제 사례: 한국철도공사_스크린도어 설치년월 — 순번만 다르고 나머지가 같은 행이 2개씩 반복
    rows = ["용산선,효창공원,2016,05", "용산선,효창공원,2016,05", "용산선,공덕,2012,12", "용산선,공덕,2012,12",
            "용산선,서강대,2012,12"]
    body = "\n".join(f"{n},{r}" for n, r in enumerate(rows, start=1))
    result = validate(read_csv(_csv("순번,노선,역명,년,월\n" + body + "\n")), Settings())
    dups = [i for i in result.issues if i.rule_code == "D001"]
    assert [i.row_index for i in dups] == [1, 3]
    assert "'순번' 제외" in dups[0].message
    assert "1행과" in dups[0].message  # 첫 데이터 행이 1행


def test_non_sequential_number_column_is_compared() -> None:
    # 열차번호처럼 반복되는 번호는 행 번호가 아니므로 비교에 포함 → 중복 아님
    result = validate(read_csv(_csv("열차번호,역\n3001,서울\n3002,서울\n")), Settings())
    assert not [i for i in result.issues if i.rule_code == "D001"]


def test_fingerprint_survives_row_shift_but_not_content_change() -> None:
    from app.services.dismissal_service import fingerprint
    from app.validation.base import IssueRecord

    t1 = read_csv(_csv("a,b\nx,1\ny,2\n"))
    t2 = read_csv(_csv("a,b\nnew,0\nx,1\ny,2\n"))  # 행이 한 칸 밀림
    t3 = read_csv(_csv("a,b\nx,9\ny,2\n"))  # 행 내용 변경
    rec = lambda row: IssueRecord("V003", Severity.WARNING, "m", row_index=row, column_index=0, column_name="a")  # noqa: E731
    assert fingerprint(rec(0), t1) == fingerprint(rec(1), t2)
    assert fingerprint(rec(0), t1) != fingerprint(rec(0), t3)


def test_category_variant() -> None:
    body = "\n".join(["서울역"] * 5 + ["부산역"] * 5 + ["서울 역"])
    codes = _codes(_csv("역\n" + body + "\n"))
    assert codes["D003"] == 1


def test_meta_row_count() -> None:
    assert _codes(_csv("a\n1\n2\n"), **{"전체 행": "3"})["M001"] == 1
    assert _codes(_csv("a\n1\n2\n"), **{"전체 행": "2"})["M001"] == 0


def test_excel_roundtrip_preserves_text() -> None:
    table = read_csv(_csv("코드,값\n0012,1.50\n0013,\n"))
    restored = import_xlsx(export_xlsx(table, []))
    assert restored.header == table.header
    assert restored.rows == table.rows


def test_stale_detection() -> None:
    ds = Dataset(review_status=ReviewStatus.REVIEWED, portal_updated_on=date(2026, 11, 13),
                 reviewed_portal_updated_on=date(2026, 11, 1))
    assert _mark_stale_if_changed(ds)
    assert ds.review_status == ReviewStatus.STALE
    ds2 = Dataset(review_status=ReviewStatus.REVIEWED, portal_updated_on=date(2026, 11, 1),
                  reviewed_portal_updated_on=date(2026, 11, 1))
    assert not _mark_stale_if_changed(ds2)
