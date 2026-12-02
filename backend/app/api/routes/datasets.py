from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.api.deps import DB, get_dataset_or_404
from app.api.schemas import (
    DatasetDetail,
    DatasetListItem,
    DismissalOut,
    DismissRequest,
    DismissResult,
    ManualCheckRequest,
    Page,
    RunSummary,
    StatusSummary,
    VersionOut,
)
from app.db.models import Dataset, DatasetVersion, IssueDismissal, Job, ValidationRun
from app.services import dismissal_service, job_runner, manual_check_service

router = APIRouter(prefix="/datasets", tags=["datasets"])
summary_router = APIRouter(tags=["summary"])

SortKey = Literal["updated", "reviewed", "errors", "title"]


@summary_router.get("/summary", response_model=StatusSummary)
def get_summary(db: DB) -> StatusSummary:
    by_status = dict(db.execute(select(Dataset.review_status, func.count()).group_by(Dataset.review_status)).all())
    by_ext = dict(
        db.execute(select(func.coalesce(Dataset.ext, "link"), func.count()).group_by(Dataset.ext)).all()
    )
    totals = db.execute(
        select(
            func.coalesce(func.sum(ValidationRun.error_count), 0),
            func.coalesce(func.sum(ValidationRun.warning_count), 0),
            func.coalesce(func.sum(ValidationRun.info_count), 0),
            func.count().filter(ValidationRun.error_count > 0),
        ).join(Dataset, Dataset.current_run_id == ValidationRun.id)
    ).one()
    last_job = db.scalar(select(Job).order_by(Job.id.desc()).limit(1))
    return StatusSummary(
        total=sum(by_status.values()),
        by_status=by_status,
        by_ext=by_ext,
        issue_totals={"error": totals[0], "warning": totals[1], "info": totals[2]},
        datasets_with_errors=totals[3],
        last_job=last_job,
    )


@router.get("", response_model=Page[DatasetListItem])
def list_datasets(
    db: DB,
    status: list[str] | None = Query(None),
    ext: str | None = None,
    q: str | None = None,
    has_errors: bool | None = None,
    manual_checked: bool | None = None,
    sort: SortKey = "updated",
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=500),
) -> Page[DatasetListItem]:
    stmt = select(Dataset).outerjoin(ValidationRun, Dataset.current_run_id == ValidationRun.id)
    if status:
        stmt = stmt.where(Dataset.review_status.in_(status))
    if ext:
        stmt = stmt.where(Dataset.ext == ext.lower())
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Dataset.title.ilike(like), Dataset.external_id == q, Dataset.category.ilike(like)))
    if has_errors is True:
        stmt = stmt.where(ValidationRun.error_count > 0)
    elif has_errors is False:
        stmt = stmt.where(or_(ValidationRun.error_count == 0, ValidationRun.id.is_(None)))
    if manual_checked is True:
        stmt = stmt.where(manual_check_service.current_clause())
    elif manual_checked is False:
        stmt = stmt.where(~manual_check_service.current_clause())

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    # 마지막은 항상 id: 값이 같은 행(오류 0건 등)의 순서가 요청마다 바뀌지 않도록
    order = {
        "updated": [Dataset.portal_updated_on.desc().nulls_last()],
        "reviewed": [Dataset.last_reviewed_at.desc().nulls_last()],
        "errors": [ValidationRun.error_count.desc().nulls_last(), ValidationRun.warning_count.desc().nulls_last()],
        "title": [Dataset.title],
    }[sort] + [Dataset.id]
    rows = db.scalars(
        stmt.options(selectinload(Dataset.current_run)).order_by(*order).offset((page - 1) * size).limit(size)
    ).all()
    return Page(items=[DatasetListItem.model_validate(r) for r in rows], total=total, page=page, size=size)


@router.get("/{dataset_id}", response_model=DatasetDetail)
def get_dataset(db: DB, dataset_id: int) -> DatasetDetail:
    ds = get_dataset_or_404(db, dataset_id)
    versions = db.scalars(
        select(DatasetVersion)
        .where(DatasetVersion.dataset_id == ds.id)
        .options(selectinload(DatasetVersion.runs))
        .order_by(DatasetVersion.id.desc())
    ).all()
    detail = DatasetDetail.model_validate(ds)
    detail.versions = [
        VersionOut.model_validate(v).model_copy(
            update={"latest_run": RunSummary.model_validate(v.runs[0]) if v.runs else None}
        )
        for v in versions
    ]
    return detail


@router.put("/{dataset_id}/manual-check", response_model=DatasetListItem)
def set_manual_check(db: DB, dataset_id: int, body: ManualCheckRequest) -> Dataset:
    """수작업 검토 체크/해제. 담당자가 파일을 직접 확인했다는 표시."""
    ds = get_dataset_or_404(db, dataset_id)
    manual_check_service.set_checked(ds, body.checked)
    db.commit()
    db.refresh(ds)
    return ds


@router.post("/{dataset_id}/dismissals", response_model=DismissResult)
def dismiss_issues(db: DB, dataset_id: int, body: DismissRequest) -> DismissResult:
    """검토해제: 담당자가 '문제 아님'으로 판단한 이슈. 재검증/새 버전에서도 유지된다."""
    ds = get_dataset_or_404(db, dataset_id)
    changed = dismissal_service.dismiss(db, ds, body.issue_ids, body.reason)
    db.commit()
    return DismissResult(changed=changed)


@router.post("/{dataset_id}/dismissals/restore", response_model=DismissResult)
def restore_issues(db: DB, dataset_id: int, body: DismissRequest) -> DismissResult:
    """검토해제 취소: 다시 의심 항목으로 표시."""
    ds = get_dataset_or_404(db, dataset_id)
    changed = dismissal_service.restore(db, ds, body.issue_ids)
    db.commit()
    return DismissResult(changed=changed)


@router.get("/{dataset_id}/dismissals", response_model=list[DismissalOut])
def list_dismissals(db: DB, dataset_id: int) -> list[IssueDismissal]:
    get_dataset_or_404(db, dataset_id)
    return list(
        db.scalars(
            select(IssueDismissal).where(IssueDismissal.dataset_id == dataset_id).order_by(IssueDismissal.id.desc())
        )
    )


@router.post("/{dataset_id}/review", response_model=DatasetDetail)
def review_now(db: DB, dataset_id: int) -> DatasetDetail:
    """포털에서 다시 내려받아 즉시 재검토."""
    get_dataset_or_404(db, dataset_id)
    try:
        job_runner.review_single(dataset_id)
    except Exception as exc:
        raise HTTPException(502, f"재검토 실패: {exc}") from exc
    db.expire_all()
    return get_dataset(db, dataset_id)
