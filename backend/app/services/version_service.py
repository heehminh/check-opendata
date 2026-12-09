"""버전(파일) 저장·로드와 검증 실행."""

from datetime import UTC, datetime
from functools import lru_cache
from pathlib import PurePath
from typing import Any

from sqlalchemy import insert, select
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
        ext=version.ext,
        storage=get_storage(),
        cache=table_cache(),
        store_files=get_settings().store_files,
        fetch=fetch,
        member_path=version.member_path,
        container_sha256=version.container_sha256,
        encoding=version.encoding,
    )


def current_originals(db: Session, dataset: Dataset) -> list[DatasetVersion]:
    """최신 포털 원본의 표 버전들 (보통 1개, ZIP 이면 그 안의 표마다 1개). 표 경로 순.

    current_version 은 그중 첫 표(id 가 가장 작음)이고, 같은 다운로드에서 같은 ZIP(container_sha256)으로
    함께 만든 원본이 나머지다.
    """
    current = dataset.current_version
    if current is None:
        return []
    if not current.container_sha256:
        return [current]
    versions = db.scalars(
        select(DatasetVersion)
        .where(
            DatasetVersion.dataset_id == dataset.id,
            DatasetVersion.kind == VersionKind.ORIGINAL,
            DatasetVersion.container_sha256 == current.container_sha256,
            DatasetVersion.id >= current.id,  # 같은 ZIP 을 예전에 받아 만든 버전은 빼고, 이번 다운로드의 표만
        )
        .order_by(DatasetVersion.id)
    ).all()
    latest = {v.member_path: v for v in versions}  # 혹시 같은 표가 여러 번 있으면 최근 것
    return sorted(latest.values(), key=lambda v: v.member_path or "")


def refresh_dataset_counts(db: Session, dataset: Dataset) -> None:
    """목록 화면용 이슈 수 = 최신 포털 원본 표들의 최신 검증 결과 합 (검증 전이면 None)."""
    totals = [0, 0, 0]
    validated = False
    for version in current_originals(db, dataset):
        run = db.scalar(
            select(ValidationRun).where(ValidationRun.version_id == version.id)
            .order_by(ValidationRun.id.desc()).limit(1)
        )
        if run is None:
            continue
        validated = True
        totals[0] += run.error_count
        totals[1] += run.warning_count
        totals[2] += run.info_count
    dataset.error_count, dataset.warning_count, dataset.info_count = totals if validated else (None, None, None)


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
    member_path: str | None = None,
    container_sha256: str | None = None,
) -> DatasetVersion:
    """content 는 표 파일 자체 (ZIP 안의 표면 꺼낸 파일). file_name 은 포털에서 받은 파일 이름.

    저장 키의 확장자는 표 파일의 형식을 따른다: ZIP 안의 표는 member_path, 그 밖에는 file_name.
    """
    suffix = PurePath(member_path if container_sha256 else file_name).suffix.lower() or ".csv"
    key, digest = storage_key_for(content, suffix)
    if get_settings().store_files:
        get_storage().put(content, suffix)
    elif kind == VersionKind.REVISION:
        # 포털에서 다시 받을 수 없으므로 서버가 켜져 있는 동안 메모리에 둔다 (디스크에는 쓰지 않음)
        table_cache().put(digest, parse_file(suffix.lstrip("."), content, table.encoding), len(content), pinned=True)
    version = DatasetVersion(
        dataset_id=dataset.id,
        kind=kind,
        parent_id=parent.id if parent else None,
        note=note,
        file_name=file_name,
        member_path=member_path,
        container_sha256=container_sha256,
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
    stem = PurePath(base.table_name).stem.removesuffix("_수정본")
    file_name = f"{stem}_수정본.csv"
    if not get_settings().store_files:
        note = f"{note} · {EPHEMERAL_REVISION_NOTE}" if note else EPHEMERAL_REVISION_NOTE
    # 수정본은 CSV 한 파일이지만 표 경로(member_path)는 물려받아 같은 표의 버전으로 묶는다
    return create_version(
        db, base.dataset, content=content, file_name=file_name, kind=VersionKind.REVISION,
        table=table, parent=base, note=note, member_path=base.member_path,
    )


def run_validation(db: Session, version: DatasetVersion, table: Table | None = None) -> ValidationRun:
    table = table or load_table(version)
    result = validate(table, get_settings(), validation_meta(version))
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
            "fingerprint": dismissal_service.fingerprint(i, table, version.member_path),
        }
        for i in result.issues
    ]
    for start in range(0, len(rows), ISSUE_INSERT_BATCH):
        db.execute(insert(Issue), rows[start:start + ISSUE_INSERT_BATCH])

    # 담당자가 검토해제한 이슈는 개수에서 제외
    dismissal_service.recount_run(db, run, set(dismissal_service.dismissed_fingerprints(db, version.dataset_id)))
    run.finished_at = datetime.now(UTC)
    if version.kind == VersionKind.ORIGINAL:
        db.flush()
        refresh_dataset_counts(db, version.dataset)
    db.flush()
    return run


def validation_meta(version: DatasetVersion) -> dict[str, Any]:
    """규칙에 넘길 상세 페이지 메타('전체 행', 'columns' 등). (portal_meta 는 {listing, detail} 구조)

    ZIP 안의 표는 포털의 '전체 행'이 그 표 하나의 행 수가 아니므로 빼고 넘긴다 (M001 오탐 방지).
    """
    detail = dict((version.dataset.portal_meta or {}).get("detail") or {})
    if version.member_path:
        detail.pop("전체 행", None)
    return detail
