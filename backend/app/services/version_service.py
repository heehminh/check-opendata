"""버전(파일) 저장·로드와 검증 실행."""

from datetime import UTC, datetime
from functools import lru_cache
from pathlib import PurePath

from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Dataset, DatasetVersion, Issue, Severity, ValidationRun, VersionKind
from app.parsing import parse_file
from app.parsing.csv_io import write_csv
from app.parsing.table import Table
from app.services import dismissal_service
from app.services.content import TableCache, resolve_table
from app.sources import create_source
from app.sources.base import DataSource
from app.storage import get_storage, storage_key_for
from app.validation.engine import validate

ISSUE_INSERT_BATCH = 2000
EPHEMERAL_REVISION_NOTE = "서버에 보관하지 않는 수정본입니다. 서버를 끄면 사라지니 바로 내려받으세요."


@lru_cache
def table_cache() -> TableCache:
    return TableCache(get_settings().table_cache_mb * 1024 * 1024)


def load_table(version: DatasetVersion, source: DataSource | None = None) -> Table:
    """버전의 파일을 Table 로. 캐시된 객체를 공유하므로 수정이 필요하면 .copy() 할 것.

    파일이 저장소에 없으면 원본은 포털에서 다시 받는다. 여러 건을 처리할 때는 source 를 넘겨 재사용한다.
    내용을 알 수 없으면 FileContentUnavailable.
    """

    def fetch() -> bytes:
        src = source or create_source(version.dataset.source)
        try:
            return src.download(version.dataset.external_id).content
        finally:
            if source is None:
                src.close()

    return resolve_table(
        sha256=version.sha256,
        kind=version.kind,
        storage_key=version.storage_key,
        ext=PurePath(version.storage_key).suffix.lstrip(".") or "csv",
        storage=get_storage(),
        cache=table_cache(),
        store_files=get_settings().store_files,
        fetch=fetch,
    )


def create_version(
    db: Session,
    dataset: Dataset,
    *,
    content: bytes,
    file_name: str,
    kind: VersionKind,
    table: Table,
    parent: DatasetVersion | None = None,
    note: str | None = None,
    remote_updated_at: datetime | None = None,
) -> DatasetVersion:
    suffix = PurePath(file_name).suffix.lower() or ".csv"
    key, digest = storage_key_for(content, suffix)
    if get_settings().store_files:
        get_storage().put(content, suffix)
    elif kind == VersionKind.REVISION:
        # 포털에서 다시 받을 수 없으므로 서버가 켜져 있는 동안 메모리에 둔다 (디스크에는 쓰지 않음)
        table_cache().put(digest, parse_file(suffix.lstrip("."), content), len(content), pinned=True)
    version = DatasetVersion(
        dataset_id=dataset.id,
        kind=kind,
        parent_id=parent.id if parent else None,
        note=note,
        file_name=file_name,
        encoding=table.encoding,
        sha256=digest,
        storage_key=key,
        size_bytes=len(content),
        row_count=table.row_count,
        column_count=table.column_count,
        remote_updated_at=remote_updated_at,
    )
    db.add(version)
    db.flush()
    return version


def create_revision_from_table(
    db: Session, base: DatasetVersion, table: Table, note: str | None
) -> DatasetVersion:
    """수정된 Table 을 원본과 같은 인코딩(불가하면 UTF-8)으로 저장해 새 수정본 버전을 만든다."""
    try:
        content = write_csv(table)
    except UnicodeEncodeError:
        table.encoding = "utf-8"
        content = write_csv(table, "utf-8")
    stem = PurePath(base.file_name).stem
    file_name = f"{stem}_수정본.csv"
    if not get_settings().store_files:
        note = f"{note} · {EPHEMERAL_REVISION_NOTE}" if note else EPHEMERAL_REVISION_NOTE
    return create_version(
        db, base.dataset, content=content, file_name=file_name, kind=VersionKind.REVISION,
        table=table, parent=base, note=note,
    )


def run_validation(db: Session, version: DatasetVersion, table: Table | None = None) -> ValidationRun:
    table = table or load_table(version)
    # 규칙에는 상세 페이지 메타('전체 행', 'columns' 등)를 넘긴다. (portal_meta 는 {listing, detail} 구조)
    result = validate(table, get_settings(), (version.dataset.portal_meta or {}).get("detail") or {})
    run = ValidationRun(
        version_id=version.id,
        error_count=result.count(Severity.ERROR),
        warning_count=result.count(Severity.WARNING),
        info_count=result.count(Severity.INFO),
        summary=result.summary,
    )
    db.add(run)
    db.flush()

    rows = [
        {
            "run_id": run.id,
            "rule_code": i.rule_code,
            "severity": i.severity.value,
            "row_index": i.row_index,
            "column_index": i.column_index,
            "column_name": i.column_name,
            "value": i.value,
            "message": i.message,
            "suggestion": i.suggestion,
            "fingerprint": dismissal_service.fingerprint(i, table),
        }
        for i in result.issues
    ]
    for start in range(0, len(rows), ISSUE_INSERT_BATCH):
        db.execute(insert(Issue), rows[start:start + ISSUE_INSERT_BATCH])

    # 담당자가 검토해제한 이슈는 개수에서 제외
    dismissal_service.recount_run(db, run, set(dismissal_service.dismissed_fingerprints(db, version.dataset_id)))
    run.finished_at = datetime.now(UTC)
    if version.kind == VersionKind.ORIGINAL and version.dataset.current_version_id == version.id:
        version.dataset.current_run_id = run.id
    db.flush()
    return run
