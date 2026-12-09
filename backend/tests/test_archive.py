"""ZIP 안의 표 꺼내기, DBF 읽기, ZIP 안 표의 내용 복구."""

import hashlib
import io
import struct
import zipfile

import pytest

from app.db.models import Dataset, DatasetVersion, VersionKind
from app.parsing import parse_file
from app.parsing.archive import member_name, read_archive
from app.parsing.dbf import read_dbf
from app.services import dismissal_service, version_service
from app.services.content import FileContentUnavailable, TableCache, resolve_table
from app.storage import LocalFileStorage, storage_key_for
from app.validation.base import IssueRecord, Severity


def make_dbf(fields: list[tuple[str, str, int]], rows: list[list[str]], *, encoding: str = "cp949",
             deleted: set[int] = frozenset(), ldid: int = 0) -> bytes:
    """테스트용 dBASE III 파일. fields = [(이름, 'C'|'N', 너비)]"""
    record_len = 1 + sum(w for _, _, w in fields)
    header_len = 32 + 32 * len(fields) + 1
    head = struct.pack("<B3BIHH", 3, 124, 1, 1, len(rows), header_len, record_len)
    head += b"\0" * 17 + bytes([ldid]) + b"\0\0"
    desc = b""
    for name, kind, width in fields:
        raw = name.encode(encoding)[:11]
        desc += raw.ljust(11, b"\0") + kind.encode() + b"\0" * 4 + bytes([width, 0]) + b"\0" * 14
    body = b""
    for i, row in enumerate(rows):
        body += b"*" if i in deleted else b" "
        for (_, kind, width), value in zip(fields, row, strict=True):
            raw = value.encode(encoding)
            body += raw.rjust(width) if kind == "N" else raw.ljust(width)
    return head + desc + b"\r" + body + b"\x1a"


SIGUNGU_FIELDS = [("시도명", "C", 10), ("동해선", "N", 10)]
SIGUNGU_ROWS = [["전남", "19"], ["전남", "**********"], ["삭제됨", "1"]]


def make_zip(entries: dict[str, bytes], *, cp949_names: bool = False) -> bytes:
    buf = io.BytesIO()
    renames: list[tuple[bytes, bytes]] = []
    with zipfile.ZipFile(buf, "w") as zf:
        for i, (name, data) in enumerate(entries.items()):
            if cp949_names:
                # 윈도우 압축 프로그램처럼 UTF-8 표시 없이 CP949 바이트로 기록: zipfile 은 그렇게 쓰지 못하므로
                # 같은 길이의 ASCII 이름으로 쓴 뒤 바이트를 바꿔 넣는다
                raw = name.encode("cp949")
                placeholder = f"~{i:03d}".encode().ljust(len(raw), b"_")
                renames.append((placeholder, raw))
                name = placeholder.decode()
            zf.writestr(name, data)
    out = buf.getvalue()
    for placeholder, raw in renames:
        out = out.replace(placeholder, raw)
    return out


def test_dbf_keeps_overflow_values_and_skips_deleted() -> None:
    data = make_dbf(SIGUNGU_FIELDS, SIGUNGU_ROWS, deleted={2})
    table = read_dbf(data, "cp949")
    assert table.header == ["시도명", "동해선"]
    assert table.rows == [["전남", "19"], ["전남", "**********"]]  # '*' 채움은 그대로 → 타입 규칙이 잡는다
    assert table.encoding == "cp949" and not table.decode_errors


def test_dbf_encoding_without_cpg() -> None:
    assert read_dbf(make_dbf(SIGUNGU_FIELDS, SIGUNGU_ROWS[:1], ldid=0x79)).encoding == "cp949"
    utf8 = make_dbf(SIGUNGU_FIELDS, SIGUNGU_ROWS[:1], encoding="utf-8")
    assert read_dbf(utf8).rows == [["전남", "19"]]


def test_archive_extracts_tables_and_lists_the_rest() -> None:
    dbf = make_dbf(SIGUNGU_FIELDS, SIGUNGU_ROWS[:2])
    data = make_zip({
        "지도/구역.dbf": dbf, "지도/구역.cpg": b"949", "지도/구역.shp": b"x", "지도/구역.prj": b"x",
        "역목록.csv": "역명\n서울\n".encode("cp949"),
        "코드북.xlsx": b"x",
        "__MACOSX/._역목록.csv": b"x", "지도/.DS_Store": b"x",
    }, cp949_names=True)
    archive = read_archive(data)
    assert [m.path for m in archive.tables] == ["역목록.csv", "지도/구역.dbf"]
    assert archive.tables[1].encoding == "cp949"
    assert archive.skipped == ["지도/구역.cpg", "지도/구역.prj", "지도/구역.shp", "코드북.xlsx"]
    assert parse_file("dbf", archive.tables[1].content, archive.tables[1].encoding).rows[1][1] == "**********"


def test_member_name_from_macos_zip_is_nfc() -> None:
    import unicodedata

    nfd = unicodedata.normalize("NFD", "열차.csv")
    info = zipfile.ZipInfo(nfd.encode("utf-8").decode("cp437"))
    assert member_name(info) == "열차.csv"


def test_fingerprint_separates_same_rows_in_different_members() -> None:
    table = parse_file("csv", "역명\n서울\n".encode())
    issue = IssueRecord(rule_code="X", severity=Severity.WARNING, message="m", row_index=0, column_index=0,
                        column_name="역명")
    plain = dismissal_service.fingerprint(issue, table)
    assert dismissal_service.fingerprint(issue, table, None) == plain  # 표 하나짜리 파일은 기존 지문 그대로
    a = dismissal_service.fingerprint(issue, table, "2023.csv")
    b = dismissal_service.fingerprint(issue, table, "2024.csv")
    assert len({plain, a, b}) == 3


def test_member_validation_meta_drops_total_rows() -> None:
    dataset = Dataset(id=1, portal_meta={"detail": {"전체 행": "1", "columns": []}})
    plain = DatasetVersion(dataset=dataset, member_path=None)
    member = DatasetVersion(dataset=dataset, member_path="a.csv")
    assert version_service.validation_meta(plain) == {"전체 행": "1", "columns": []}
    assert version_service.validation_meta(member) == {"columns": []}


# --- ZIP 안 표의 내용 복구 (파일을 보관하지 않는 설정) ---

A_CSV = "역명\n서울\n".encode()
B_CSV = "역명\n부산\n".encode()
ZIP = make_zip({"a.csv": A_CSV, "b.csv": B_CSV, "설명.pdf": b"x"})


def _resolve_member(tmp_path, member: str, content: bytes, *, fetch, cache: TableCache | None = None):
    cache = cache if cache is not None else TableCache(1_000_000)
    table = resolve_table(
        sha256=hashlib.sha256(content).hexdigest(), kind=VersionKind.ORIGINAL,
        storage_key=storage_key_for(content, ".csv")[0], ext="csv",
        storage=LocalFileStorage(tmp_path / "files"), cache=cache, store_files=False, fetch=fetch,
        member_path=member, container_sha256=hashlib.sha256(ZIP).hexdigest(),
    )
    return table, cache


def test_member_is_extracted_from_refetched_zip_and_siblings_are_cached(tmp_path) -> None:
    calls: list[int] = []

    def fetch() -> bytes:
        calls.append(1)
        return ZIP

    table, cache = _resolve_member(tmp_path, "a.csv", A_CSV, fetch=fetch)
    assert table.rows == [["서울"]]
    other, _ = _resolve_member(tmp_path, "b.csv", B_CSV, fetch=fetch, cache=cache)
    assert other.rows == [["부산"]]
    assert calls == [1]  # 같은 ZIP 의 다른 표는 다시 받지 않는다
    assert not (tmp_path / "files").exists()


def test_member_of_changed_zip_is_not_shown(tmp_path) -> None:
    changed = make_zip({"a.csv": A_CSV, "b.csv": "역명\n대구\n".encode()})
    with pytest.raises(FileContentUnavailable) as exc:
        _resolve_member(tmp_path, "a.csv", A_CSV, fetch=lambda: changed)
    assert exc.value.status == 409
