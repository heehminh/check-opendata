"""데이터셋 검토: 포털에서 파일을 내려받아 원본 버전으로 저장하고 검증한다."""

import hashlib
import logging
from datetime import UTC, datetime
from pathlib import PurePath

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Dataset, DatasetVersion, Note, ReviewStatus, ValidationRun, VersionKind
from app.parsing import ARCHIVE_EXTENSIONS, PARSERS, parse_file
from app.parsing.archive import ArchiveError, is_zip, read_archive
from app.parsing.table import Table
from app.services.version_service import create_version, current_originals, run_validation
from app.sources.base import DataSource, DownloadedFile, SourceFileUnavailable
from app.storage import get_storage

log = logging.getLogger(__name__)

REVIEW_TARGET_STATUSES = (ReviewStatus.PENDING, ReviewStatus.STALE, ReviewStatus.FAILED)


def find_review_targets(db: Session, source_name: str, *, include_all: bool = False) -> list[int]:
    """검토 대상 데이터셋 id. include_all=True 면 미검토/재검토필요뿐 아니라 검토 대상 전체.

    검토 대상 여부는 상태로 판단한다 (목록 동기화가 형식에 따라 UNSUPPORTED 를 매김. catalog_service 참고).
    """
    stmt = select(Dataset.id).where(Dataset.source == source_name).order_by(Dataset.id)
    if include_all:
        stmt = stmt.where(Dataset.review_status != ReviewStatus.UNSUPPORTED)
    else:
        stmt = stmt.where(Dataset.review_status.in_(REVIEW_TARGET_STATUSES))
    return list(db.scalars(stmt))


def review_dataset(db: Session, dataset: Dataset, source: DataSource) -> list[ValidationRun]:
    """다운로드 → (내용이 바뀌었으면) 새 원본 버전 → 검증 → 상태 갱신. 실패 시 예외를 올린다.

    ZIP 이면 그 안의 표(CSV·DBF)마다 원본 버전을 하나씩 만들어 따로 검증한다. 검증 결과를 표 순서대로 돌려준다.
    """
    downloaded = source.download(dataset.external_id)
    ext = PurePath(downloaded.file_name).suffix.lstrip(".").lower() or (dataset.ext or "csv")
    if ext in PARSERS and is_zip(downloaded.content):
        ext = "zip"  # 이름은 csv 등인데 실제로는 ZIP 으로 내려온 경우 (xlsx 등은 원래 ZIP 구조라 제외)
    mismatch = bool(dataset.ext) and ext != dataset.ext
    if mismatch and not _reviewable(ext):
        raise SourceFileUnavailable(
            f"목록에는 {dataset.ext.upper()} 로 표기되어 있으나 실제 파일은 {ext.upper()} 입니다 "
            f"({downloaded.file_name})"
        )
    dataset.portal_meta = {**dataset.portal_meta, "detail": downloaded.portal_meta}

    # 목록 표기와 실제 형식이 달라도 검토할 수 있는 형식이면 검토하고, 분류 오류는 메모로 남긴다
    if ext in ARCHIVE_EXTENSIONS:
        runs = _review_archive(db, dataset, downloaded)
    else:
        runs = [_review_single_file(db, dataset, downloaded, ext)]

    if mismatch:
        _note_format_mismatch(db, dataset, dataset.current_version_id, ext, downloaded.file_name)
    dataset.review_status = ReviewStatus.REVIEWED
    dataset.last_reviewed_at = datetime.now(UTC)
    dataset.reviewed_portal_updated_on = dataset.portal_updated_on
    dataset.last_error = None
    db.flush()
    return runs


def _review_single_file(db: Session, dataset: Dataset, downloaded: DownloadedFile, ext: str) -> ValidationRun:
    table = parse_file(ext, downloaded.content)
    current = dataset.current_version
    digest = hashlib.sha256(downloaded.content).hexdigest()
    if current is not None and current.sha256 == digest and not current.container_sha256:
        version = current
        _restore_file(version, downloaded.content)
        version.remote_updated_at = downloaded.remote_updated_at or version.remote_updated_at
    else:
        version = create_version(
            db, dataset, content=downloaded.content, file_name=downloaded.file_name,
            kind=VersionKind.ORIGINAL, table=table, remote_updated_at=downloaded.remote_updated_at,
        )
        _set_current(db, dataset, version)
    return run_validation(db, version, table)


def _review_archive(db: Session, dataset: Dataset, downloaded: DownloadedFile) -> list[ValidationRun]:
    try:
        archive = read_archive(downloaded.content)
    except ArchiveError as exc:
        raise SourceFileUnavailable(f"{exc} ({downloaded.file_name})") from exc
    if not archive.tables:
        raise SourceFileUnavailable(
            f"ZIP 안에 검토할 표 파일(CSV·DBF)이 없습니다 "
            f"({downloaded.file_name}: {_short_list(archive.skipped, 10) or '빈 ZIP'})"
        )

    container = hashlib.sha256(downloaded.content).hexdigest()
    current = dataset.current_version
    existing: dict[str | None, DatasetVersion] = {}
    if current is not None and current.container_sha256 == container:
        existing = {v.member_path: v for v in current_originals(db, dataset)}
        if set(existing) != {m.path for m in archive.tables}:  # 표 목록이 달라졌으면(이름 해석 변경 등) 새로 만든다
            existing = {}
    pairs: list[tuple[DatasetVersion, Table]] = []
    for member in archive.tables:
        table = parse_file(member.ext, member.content, member.encoding)
        version = existing.get(member.path)
        if version is not None:  # 지난번과 같은 ZIP
            _restore_file(version, member.content)
            version.remote_updated_at = downloaded.remote_updated_at or version.remote_updated_at
        else:
            version = create_version(
                db, dataset, content=member.content, file_name=downloaded.file_name, kind=VersionKind.ORIGINAL,
                table=table, remote_updated_at=downloaded.remote_updated_at,
                member_path=member.path, container_sha256=container,
            )
        pairs.append((version, table))
    if not existing:
        _set_current(db, dataset, pairs[0][0])  # 첫 표가 대표. 나머지는 container_sha256 로 찾는다
    if archive.skipped:
        _note_skipped_members(db, dataset, pairs[0][0].id, downloaded.file_name, archive.skipped)
    return [run_validation(db, version, table) for version, table in pairs]


def _short_list(items: list[str], limit: int) -> str:
    rest = len(items) - limit
    return ", ".join(items[:limit]) + (f" 외 {rest}개" if rest > 0 else "")


def _set_current(db: Session, dataset: Dataset, version: DatasetVersion) -> None:
    dataset.current_version_id = version.id
    db.flush()
    db.refresh(dataset)


def _restore_file(version: DatasetVersion, content: bytes) -> None:
    """저장소에서 파일이 없어졌을 수 있으니 다시 채운다 (같으면 아무것도 안 함)."""
    if get_settings().store_files:
        get_storage().put(content, PurePath(version.storage_key).suffix)


def _reviewable(ext: str) -> bool:
    return (ext in PARSERS or ext in ARCHIVE_EXTENSIONS) and ext in get_settings().target_extensions


AUTO_NOTE_PREFIX = "[자동]"


def _note_format_mismatch(
    db: Session, dataset: Dataset, version_id: int | None, actual: str, file_name: str
) -> None:
    """목록의 형식 분류가 실제 파일과 다르다는 메모 (같은 내용이 이미 있으면 다시 남기지 않음)."""
    listed = (dataset.ext or "").upper()
    head = f"{AUTO_NOTE_PREFIX} 포털 목록에는 {listed} 로 분류되어 있으나 실제 파일은 {actual.upper()} 입니다"
    exists = db.scalar(
        select(Note.id).where(Note.dataset_id == dataset.id, Note.body.startswith(head, autoescape=True)).limit(1)
    )
    if exists is None:
        db.add(Note(
            dataset_id=dataset.id,
            version_id=version_id,
            body=f"{head} ({file_name}). 목록의 형식 분류가 잘못되어 있습니다.",
        ))


def _note_skipped_members(
    db: Session, dataset: Dataset, version_id: int, file_name: str, skipped: list[str]
) -> None:
    """ZIP 안에서 표가 아니라 검토하지 않은 파일 목록 메모 (같은 내용이 이미 있으면 다시 남기지 않음)."""
    body = (
        f"{AUTO_NOTE_PREFIX} {file_name} 안의 다음 파일은 표(CSV·DBF)가 아니라 검토하지 않았습니다: "
        f"{_short_list(skipped, 20)}"
    )
    exists = db.scalar(select(Note.id).where(Note.dataset_id == dataset.id, Note.body == body).limit(1))
    if exists is None:
        db.add(Note(dataset_id=dataset.id, version_id=version_id, body=body))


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
