"""수정본 생성: 셀 편집 적용, 업로드 파일 가져오기, 버전 간 비교."""

from pathlib import PurePath

from sqlalchemy.orm import Session

from app.db.models import DatasetVersion
from app.parsing.csv_io import read_csv
from app.parsing.table import Table
from app.services import excel_service
from app.services.version_service import create_revision_from_table, load_table, run_validation


class EditError(ValueError):
    pass


def apply_edits(
    db: Session,
    base: DatasetVersion,
    edits: list[tuple[int, int, str]],
    delete_rows: list[int],
    header: list[str] | None,
    note: str | None,
) -> DatasetVersion:
    table = load_table(base).copy()
    if header is not None:
        if len(header) != table.column_count:
            raise EditError("헤더의 컬럼 수는 바꿀 수 없습니다")
        table.header = header
    for row, col, value in edits:
        if row >= table.row_count:
            raise EditError(f"존재하지 않는 행입니다: {row}")
        cells = table.rows[row]
        if col >= max(len(cells), table.column_count):
            raise EditError(f"존재하지 않는 열입니다: {col}")
        if col >= len(cells):
            cells.extend([""] * (col + 1 - len(cells)))
        cells[col] = value
    if delete_rows:
        drop = set(delete_rows)
        table.rows = [r for i, r in enumerate(table.rows) if i not in drop]
    if not edits and not delete_rows and header is None:
        raise EditError("변경 사항이 없습니다")
    return _save_revision(db, base, table, note)


def import_upload(db: Session, base: DatasetVersion, file_name: str, content: bytes,
                  note: str | None) -> DatasetVersion:
    base_table = load_table(base)
    suffix = PurePath(file_name).suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        table = excel_service.import_xlsx(content, base_table.encoding, base_table.delimiter)
    elif suffix == ".csv":
        table = read_csv(content)
    else:
        raise EditError("xlsx 또는 csv 파일만 업로드할 수 있습니다")
    if not table.header:
        raise EditError("업로드한 파일에 데이터가 없습니다")
    return _save_revision(db, base, table, note or f"업로드: {file_name}")


def _save_revision(db: Session, base: DatasetVersion, table: Table, note: str | None) -> DatasetVersion:
    version = create_revision_from_table(db, base, table, note)
    run_validation(db, version, table)
    return version


def diff_tables(before: Table, after: Table) -> tuple[list[tuple[int, int, str, str]], bool]:
    """행 위치 기준 셀 비교. (변경 셀 목록, 헤더 변경 여부)"""
    changes = []
    for r in range(max(before.row_count, after.row_count)):
        b = before.rows[r] if r < before.row_count else []
        a = after.rows[r] if r < after.row_count else []
        for c in range(max(len(a), len(b))):
            bv = b[c] if c < len(b) else ""
            av = a[c] if c < len(a) else ""
            if av != bv:
                changes.append((r, c, bv, av))
    return changes, before.header != after.header
