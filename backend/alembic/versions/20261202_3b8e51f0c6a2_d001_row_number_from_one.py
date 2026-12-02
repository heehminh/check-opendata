"""D001(중복 행) 메시지의 행 번호를 화면 기준(첫 데이터 행 = 1행)으로: 'N행과 값이 같은' 의 N 을 1 줄인다

화면의 행 번호를 엑셀 기준(헤더가 1행)에서 데이터 1행부터로 바꾸면서, 이미 저장된 메시지도 맞춘다.

Revision ID: 3b8e51f0c6a2
Revises: 7d1c2e9a4b30
Create Date: 2026-12-02 20:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '3b8e51f0c6a2'
down_revision: str | None = '7d1c2e9a4b30'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _shift(delta: int) -> None:
    op.execute(sa.text("""
        UPDATE issues
           SET message = (substring(message from '^([0-9]+)')::int + :delta)::text
                         || substring(message from '^[0-9]+(행과 값이 같은 .*)$')
         WHERE rule_code = 'D001' AND message ~ '^[0-9]+행과 값이 같은 '
    """).bindparams(delta=delta))


def upgrade() -> None:
    _shift(-1)


def downgrade() -> None:
    _shift(1)
