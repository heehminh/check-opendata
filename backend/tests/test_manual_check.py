"""수작업 검토 체크가 현재 포털 파일 기준으로 유효한지 판단."""

from datetime import UTC, date, datetime

from app.services.manual_check_service import is_current

CHECKED = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


def test_unchecked_is_not_current() -> None:
    assert not is_current(None, None, date(2026, 12, 1))


def test_checked_and_portal_unchanged() -> None:
    assert is_current(CHECKED, date(2026, 12, 1), date(2026, 12, 1))


def test_portal_updated_after_check_needs_recheck() -> None:
    assert not is_current(CHECKED, date(2026, 12, 1), date(2026, 12, 5))


def test_portal_date_unknown() -> None:
    # 포털 수정일이 없으면 체크만으로 유효
    assert is_current(CHECKED, None, None)
    # 체크할 땐 수정일이 없었는데 나중에 생겼으면 다시 확인
    assert not is_current(CHECKED, None, date(2026, 12, 5))
