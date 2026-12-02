"""수작업 검토 체크.

담당자가 파일을 직접 열어 확인했다는 표시. 자동 검증(review_status)과 별개로 관리한다.
체크한 뒤 포털 파일이 수정되면 체크 기록은 남기되 '현재 파일 기준으로는 미확인'으로 본다.
"""

from datetime import UTC, date, datetime

from sqlalchemy import ColumnElement, and_, or_

from app.db.models import Dataset


def is_current(checked_at: datetime | None, checked_on: date | None, portal_updated_on: date | None) -> bool:
    """체크가 있고, 체크 이후 포털 수정일이 바뀌지 않았으면 True."""
    if checked_at is None:
        return False
    if portal_updated_on is None:
        return True
    return checked_on is not None and checked_on >= portal_updated_on


def current_clause() -> ColumnElement[bool]:
    """is_current 와 같은 조건의 SQL 식 (목록 필터용)."""
    return and_(
        Dataset.manual_checked_at.is_not(None),
        or_(
            Dataset.portal_updated_on.is_(None),
            Dataset.manual_checked_portal_updated_on >= Dataset.portal_updated_on,
        ),
    )


def set_checked(ds: Dataset, checked: bool) -> None:
    if checked:
        ds.manual_checked_at = datetime.now(UTC)
        ds.manual_checked_portal_updated_on = ds.portal_updated_on
    else:
        ds.manual_checked_at = None
        ds.manual_checked_portal_updated_on = None
