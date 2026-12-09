"""백그라운드 작업 실행기.

작업은 단일 워커 스레드에서 순서대로 실행되며, 동시에 하나만 돈다(포털에 부담을 주지 않기 위함).
진행 상황은 jobs 테이블에 기록되어 화면에서 폴링한다.
"""

import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import Dataset, Job, JobKind, JobStatus
from app.db.session import session_scope
from app.services import catalog_service, review_service
from app.services.version_service import current_originals, load_table, run_validation
from app.sources import create_source
from app.sources.base import DataSource, SourceFileUnavailable

log = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="job")
_lock = threading.Lock()


class JobAlreadyRunning(RuntimeError):
    def __init__(self, job_id: int) -> None:
        super().__init__(f"이미 실행 중인 작업이 있습니다 (#{job_id})")
        self.job_id = job_id


def submit(kind: JobKind, triggered_by: str = "manual", source_name: str = "korail") -> int:
    with _lock, session_scope() as db:
        active = db.scalar(
            select(Job.id).where(Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING])).limit(1)
        )
        if active is not None:
            raise JobAlreadyRunning(active)
        job = Job(kind=kind, triggered_by=triggered_by, status=JobStatus.QUEUED, stats={})
        db.add(job)
        db.flush()
        job_id = job.id
    _executor.submit(_run, job_id, kind, source_name)
    return job_id


def recover_interrupted_jobs() -> None:
    """서버 재시작으로 중단된 작업을 실패 처리."""
    with session_scope() as db:
        for job in db.scalars(select(Job).where(Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))):
            job.status = JobStatus.FAILED
            job.error = "서버 재시작으로 중단됨"
            job.finished_at = datetime.now(UTC)


def _update(job_id: int, **fields: object) -> None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job is not None
        for k, v in fields.items():
            setattr(job, k, v)


def _run(job_id: int, kind: JobKind, source_name: str) -> None:
    _update(job_id, status=JobStatus.RUNNING, started_at=datetime.now(UTC))
    stats: dict[str, object] = {}
    source = create_source(source_name)
    try:
        if kind in (JobKind.SYNC, JobKind.FULL):
            _update(job_id, message="목록 수집 중")
            with session_scope() as db:
                stats["sync"] = catalog_service.sync_catalog(db, source).as_dict()
            _update(job_id, stats=dict(stats))
        # 파일을 보관하지 않으면 '전체 재검증'도 어차피 다시 받아야 하므로, 바뀐 파일까지 반영하는 재수집으로 처리
        refetch_all = kind == JobKind.REFRESH or (kind == JobKind.REVALIDATE and not get_settings().store_files)
        if kind in (JobKind.REVIEW, JobKind.FULL) or refetch_all:
            stats["review"] = _review_all(
                job_id, source, lambda s: _update(job_id, stats={**stats, "review": s}),
                include_all=refetch_all,
            )
        elif kind == JobKind.REVALIDATE:
            stats["revalidate"] = _revalidate_all(job_id, source)
        _update(job_id, status=JobStatus.SUCCESS, finished_at=datetime.now(UTC), message="완료", stats=stats)
    except Exception as exc:
        log.exception("작업 #%s 실패", job_id)
        _update(job_id, status=JobStatus.FAILED, finished_at=datetime.now(UTC), error=str(exc), stats=stats)
    finally:
        source.close()


def _review_all(
    job_id: int, source: DataSource, report: Callable[[dict[str, int]], None], *, include_all: bool = False
) -> dict[str, int]:
    with session_scope() as db:
        targets = review_service.find_review_targets(db, source.name, include_all=include_all)
    result = {"total": len(targets), "reviewed": 0, "unavailable": 0, "failed": 0}
    _update(job_id, progress_total=len(targets), progress_done=0, message="검토 중")

    for n, dataset_id in enumerate(targets, start=1):
        try:
            with session_scope() as db:
                ds = db.get(Dataset, dataset_id)
                assert ds is not None
                review_service.review_dataset(db, ds, source)
            result["reviewed"] += 1
        except Exception as exc:
            log.warning("데이터셋 %s 검토 실패: %s", dataset_id, exc)
            with session_scope() as db:
                ds = db.get(Dataset, dataset_id)
                if ds is not None:
                    review_service.mark_failed(db, ds, exc)
            result["unavailable" if isinstance(exc, SourceFileUnavailable) else "failed"] += 1
        _update(job_id, progress_done=n)
        report(dict(result))
    return result


def _revalidate_all(job_id: int, source: DataSource) -> dict[str, int]:
    """데이터셋마다 최신 포털 원본의 표 전부(ZIP 이면 그 안의 표마다)를 다시 검증."""
    with session_scope() as db:
        targets = list(
            db.scalars(
                select(Dataset.id)
                .where(Dataset.source == source.name, Dataset.current_version_id.is_not(None))
                .order_by(Dataset.id)
            )
        )
    result = {"total": len(targets), "done": 0, "failed": 0}
    _update(job_id, progress_total=len(targets), progress_done=0, message="재검증 중")
    for n, dataset_id in enumerate(targets, start=1):
        try:
            with session_scope() as db:
                ds = db.get(Dataset, dataset_id)
                assert ds is not None
                for version in current_originals(db, ds):
                    run_validation(db, version, load_table(version, source))
            result["done"] += 1
        except Exception:
            log.exception("데이터셋 %s 재검증 실패", dataset_id)
            result["failed"] += 1
        _update(job_id, progress_done=n, stats={"revalidate": dict(result)})
    return result


def review_single(dataset_id: int) -> None:
    """데이터셋 1건 즉시 재검토 (API 에서 동기 호출)."""
    with session_scope() as db:
        ds = db.get(Dataset, dataset_id)
        if ds is None:
            raise LookupError(dataset_id)
        source = create_source(ds.source)
    try:
        try:
            with session_scope() as db:
                ds = db.get(Dataset, dataset_id)
                assert ds is not None
                review_service.review_dataset(db, ds, source)
        except Exception as exc:
            with session_scope() as db:
                ds = db.get(Dataset, dataset_id)
                assert ds is not None
                review_service.mark_failed(db, ds, exc)
            if not isinstance(exc, SourceFileUnavailable):  # 원본확인필요는 정상적인 검토 결과
                raise
    finally:
        source.close()
