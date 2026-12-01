from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.api.deps import DB
from app.api.schemas import JobCreate, JobOut, RuleOut
from app.db.models import Job, JobKind
from app.services import job_runner
from app.validation.engine import rule_catalog

router = APIRouter(prefix="/jobs", tags=["jobs"])
rules_router = APIRouter(tags=["rules"])


@router.post("", response_model=JobOut, status_code=202)
def create_job(db: DB, body: JobCreate) -> Job:
    try:
        kind = JobKind(body.kind)
    except ValueError as exc:
        raise HTTPException(400, f"알 수 없는 작업 종류: {body.kind}") from exc
    try:
        job_id = job_runner.submit(kind)
    except job_runner.JobAlreadyRunning as exc:
        raise HTTPException(409, str(exc)) from exc
    job = db.get(Job, job_id)
    assert job is not None
    return job


@router.get("", response_model=list[JobOut])
def list_jobs(db: DB, limit: int = Query(20, ge=1, le=200)) -> list[Job]:
    return list(db.scalars(select(Job).order_by(Job.id.desc()).limit(limit)))


@router.get("/{job_id}", response_model=JobOut)
def get_job(db: DB, job_id: int) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, "작업을 찾을 수 없습니다")
    return job


@rules_router.get("/rules", response_model=list[RuleOut])
def list_rules() -> list[dict[str, str]]:
    return rule_catalog()
