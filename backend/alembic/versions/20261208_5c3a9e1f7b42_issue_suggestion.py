"""이슈에 자동 수정 제안값(suggestion) 추가: 화면 편집에서 바꿀 값을 미리 채운다

Revision ID: 5c3a9e1f7b42
Revises: 3b8e51f0c6a2
Create Date: 2026-12-08 12:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '5c3a9e1f7b42'
down_revision: str | None = '3b8e51f0c6a2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('issues', sa.Column('suggestion', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('issues', 'suggestion')
