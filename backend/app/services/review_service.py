"""데이터셋 검토: 포털에서 파일을 내려받아 원본 버전으로 저장하고 검증한다."""

import hashlib
import logging
from datetime import UTC, datetime
from pathlib import PurePath

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Dataset, ReviewStatus, ValidationRun, VersionKind
from app.parsing import parse_file
from app.services.version_service import create_version, run_validation
from app.sources.base import DataSource, SourceFileUnavailable

log = logging.getLogger(__name__)

REVIEW_TARGET_STATUSES = (ReviewStatus.PENDING, ReviewStatus.STALE, ReviewStatus.FAILED)


def find_review_targets(db: Session, source_name: str, *, include_all: bool = False) -> list[int]:
    """검토 대상 데이터셋 id. include_all=True 면 미검토/재검토필요뿐 아니라 검토 대상 확장자 전체."""
    stmt = (
        select(Dataset.id)
        .where(Dataset.source == source_name)
        .where(Dataset.ext.in_(get_settings().target_extensions))
        .order_by(Dataset.id)
    )
    if include_all:
        stmt = stmt.where(Dataset.review_status != ReviewStatus.UNSUPPORTED)
    else:
        stmt = stmt.where(Dataset.review_status.in_(REVIEW_TARGET_STATUSES))
    return list(db.scalars(stmt))


def review_dataset(db: Session, dataset: Dataset, source: DataSource) -> ValidationRun:
    """다운로드 → (내용이 바뀌었으면) 새 원본 버전 → 검증 → 상태 갱신. 실패 시 예외를 올린다."""
    downloaded = source.download(dataset.external_id)
    ext = PurePath(downloaded.file_name).suffix.lstrip(".").lower() or (dataset.ext or "csv")
    if dataset.ext and ext != dataset.ext:
        raise SourceFileUnavailable(
            f"목록에는 {dataset.ext.upper()} 로 표기되어 있으나 실제 파일은 {ext.upper()} 입니다 "
            f"({downloaded.file_name})"
        )
    table = parse_file(ext, downloaded.content)

    dataset.portal_meta = {**dataset.portal_meta, "detail": downloaded.portal_meta}
    current = dataset.current_version
    digest = hashlib.sha256(downloaded.content).hexdigest()
    if current is not None and current.sha256 == digest:
        version = current
        version.remote_updated_at = downloaded.remote_updated_at or version.remote_updated_at
    else:
        version = create_version(
            db, dataset, content=downloaded.content, file_name=downloaded.file_name,
            kind=VersionKind.ORIGINAL, table=table, remote_updated_at=downloaded.remote_updated_at,
        )
        dataset.current_version_id = version.id
        db.flush()
        db.refresh(dataset)

    run = run_validation(db, version, table)
    dataset.review_status = ReviewStatus.REVIEWED
    dataset.last_reviewed_at = datetime.now(UTC)
    dataset.reviewed_portal_updated_on = dataset.portal_updated_on
    dataset.last_error = None
    db.flush()
    return run


def mark_failed(db: Session, dataset: Dataset, error: Exception) -> None:
    """검토 실패 처리.

    - SourceFileUnavailable: 데이터 자체의 문제 → UNAVAILABLE(원본확인필요). 검토한 것으로 보고
      포털 수정일이 바뀔 때만 다시 확인한다.
    - 그 외: 일시적 오류일 수 있으므로 FAILED → 다음 작업에서 재시도
    """
    if isinstance(error, SourceFileUnavailable):
        dataset.review_status = ReviewStatus.UNAVAILABLE
        dataset.last_error = str(error)[:2000]
        dataset.last_reviewed_at = datetime.now(UTC)
        dataset.reviewed_portal_updated_on = dataset.portal_updated_on
    else:
        dataset.review_status = ReviewStatus.FAILED
        dataset.last_error = f"{type(error).__name__}: {error}"[:2000]
    db.flush()
