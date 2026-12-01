"""정기 실행: 매일 목록 동기화 → 미검토/재검토 대상 검토."""

import logging

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import get_settings
from app.db.models import JobKind
from app.services import job_runner

log = logging.getLogger(__name__)
_scheduler: BackgroundScheduler | None = None


def _scheduled_full_run() -> None:
    try:
        job_id = job_runner.submit(JobKind.FULL, triggered_by="schedule")
        log.info("정기 작업 시작 #%s", job_id)
    except job_runner.JobAlreadyRunning as exc:
        log.info("정기 작업 건너뜀: %s", exc)


def start_scheduler() -> None:
    global _scheduler
    settings = get_settings()
    if not settings.scheduler_enabled or _scheduler is not None:
        return
    _scheduler = BackgroundScheduler(timezone="Asia/Seoul")
    _scheduler.add_job(_scheduled_full_run, CronTrigger.from_crontab(settings.schedule_cron, timezone="Asia/Seoul"),
                       id="full-run", replace_existing=True)
    _scheduler.start()
    log.info("스케줄러 시작: %s", settings.schedule_cron)


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
