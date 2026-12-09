"""ZIP 이라서 원본확인필요로 분류했던 데이터셋을 미검토로 되돌린다 (이제 ZIP 안의 표를 검토할 수 있음)

원본확인필요는 포털 수정일이 바뀔 때만 다시 보므로, 되돌리지 않으면 계속 검토되지 않는다.

Revision ID: b47e0d2c9a15
Revises: 8f2d4c6a1e93
Create Date: 2026-12-09 13:00:00
"""
from collections.abc import Sequence

from alembic import op


revision: str = 'b47e0d2c9a15'
down_revision: str | None = '8f2d4c6a1e93'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE datasets
           SET review_status = 'pending'
         WHERE review_status = 'unavailable'
           AND last_error LIKE '목록에는 % 로 표기되어 있으나 실제 파일은 ZIP 입니다%'
        """
    )


def downgrade() -> None:
    pass  # 다시 검토한 결과를 되돌릴 수 없으므로 아무것도 하지 않는다
