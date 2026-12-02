"""정기 실행: 매일 목록 동기화 → 미검토/재검토 대상 검토.

로컬 PC 에서 돌리는 경우를 위해 '놓친 실행'을 따라잡는다.
- 서버가 켜진 채 PC 가 잠깐 절전이었다가 깨어나면: misfire_grace_time 안이면 늦게라도 1번 실행
- 예정 시각에 서버가 꺼져 있었다면(PC 꺼짐·재부팅): 서버가 다시 뜰 때 마지막 예정 시각 이후
  전체 실행이 없었으면 잠시 뒤(네트워크가 잡힐 시간) 1번 실행
"""

import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import Job, JobKind, JobStatus
from app.db.session import session_scope
from app.services import job_runner

log = logging.getLogger(__name__)
TIMEZONE = "Asia/Seoul"
_scheduler: BackgroundScheduler | None = None


def _run_full(triggered_by: str) -> None:
    try:
        job_id = job_runner.submit(JobKind.FULL, triggered_by=triggered_by)
        log.info("정기 작업 시작 #%s (%s)", job_id, triggered_by)
    except job_runner.JobAlreadyRunning as exc:
        log.info("정기 작업 건너뜀: %s", exc)


def previous_fire_time(trigger: CronTrigger, now: datetime) -> datetime | None:
    """now 이전(포함)의 가장 최근 예정 시각. 최근 8일 안에서 찾는다."""
    t = trigger.get_next_fire_time(None, now - timedelta(days=8))
    last = None
    while t is not None and t <= now:
        last = t
        t = trigger.get_next_fire_time(t, t + timedelta(seconds=1))
    return last


def needs_catch_up(last_scheduled: datetime | None, last_full_started: datetime | None) -> bool:
    """마지막 예정 시각 이후 전체 실행(수동·자동 무관)이 한 번도 시작되지 않았으면 따라잡는다."""
    if last_scheduled is None:
        return False
    return last_full_started is None or last_full_started < last_scheduled


def _last_full_run_started() -> datetime | None:
    with session_scope() as db:
        return db.scalar(
            select(Job.started_at)
            .where(Job.kind == JobKind.FULL, Job.started_at.is_not(None))
            .where(Job.status.in_([JobStatus.RUNNING, JobStatus.SUCCESS, JobStatus.QUEUED]))
            .order_by(Job.started_at.desc())
            .limit(1)
        )


def _schedule_catch_up_if_missed(scheduler: BackgroundScheduler, trigger: CronTrigger) -> None:
    settings = get_settings()
    now = datetime.now(trigger.timezone)
    last_scheduled = previous_fire_time(trigger, now)
    if not needs_catch_up(last_scheduled, _last_full_run_started()):
        return
    run_at = now + timedelta(seconds=settings.catch_up_delay_seconds)
    scheduler.add_job(_run_full, "date", run_date=run_at, args=["catchup"], id="catch-up", replace_existing=True)
    log.info("놓친 정기 실행(%s)을 %s 에 따라잡습니다", last_scheduled, run_at)


def start_scheduler() -> None:
    global _scheduler
    settings = get_settings()
    if not settings.scheduler_enabled or _scheduler is not None:
        return
    trigger = CronTrigger.from_crontab(settings.schedule_cron, timezone=TIMEZONE)
    _scheduler = BackgroundScheduler(timezone=TIMEZONE)
    _scheduler.add_job(
        _run_full, trigger, args=["schedule"], id="full-run", replace_existing=True,
        misfire_grace_time=settings.misfire_grace_seconds,  # 절전 등으로 늦게 깨어나도 이 시간 안이면 실행
        coalesce=True,  # 여러 번 놓쳤어도 1번만
    )
    _scheduler.start()
    log.info("스케줄러 시작: %s", settings.schedule_cron)
    try:
        _schedule_catch_up_if_missed(_scheduler, trigger)
    except Exception:  # 따라잡기 실패가 서버 시작을 막지 않도록
        log.exception("놓친 실행 확인 실패")


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
