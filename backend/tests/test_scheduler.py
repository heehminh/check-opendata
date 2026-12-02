"""놓친 정기 실행 따라잡기 판단."""

from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger

from app.scheduler import needs_catch_up, previous_fire_time

KST = ZoneInfo("Asia/Seoul")
TRIGGER = CronTrigger.from_crontab("0 3 * * *", timezone="Asia/Seoul")


def test_previous_fire_time_is_most_recent_3am() -> None:
    morning = datetime(2026, 12, 2, 9, 0, tzinfo=KST)
    assert previous_fire_time(TRIGGER, morning) == datetime(2026, 12, 2, 3, 0, tzinfo=KST)
    # 새벽 3시 전이면 전날 3시
    assert previous_fire_time(TRIGGER, datetime(2026, 12, 2, 2, 59, tzinfo=KST)) == datetime(
        2026, 12, 1, 3, 0, tzinfo=KST
    )


def test_needs_catch_up() -> None:
    last_3am = datetime(2026, 12, 2, 3, 0, tzinfo=KST)
    # PC 가 꺼져 있어 오늘 3시 실행이 없었음 (마지막 실행은 어제)
    assert needs_catch_up(last_3am, datetime(2026, 12, 1, 3, 0, 5, tzinfo=KST))
    # 한 번도 실행한 적 없음
    assert needs_catch_up(last_3am, None)
    # 오늘 3시 이후 이미 실행됨 (정기 또는 수동)
    assert not needs_catch_up(last_3am, datetime(2026, 12, 2, 3, 0, 1, tzinfo=KST))
    assert not needs_catch_up(None, None)
