"""ZIP 안의 표를 따로 검토: 버전에 ZIP 안 경로(member_path)·ZIP sha256 추가,
데이터셋의 이슈 수를 current_run 하나가 아니라 최신 원본 표 전체의 합으로 저장

Revision ID: 8f2d4c6a1e93
Revises: 5c3a9e1f7b42
Create Date: 2026-12-09 12:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '8f2d4c6a1e93'
down_revision: str | None = '5c3a9e1f7b42'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('dataset_versions', sa.Column('member_path', sa.Text(), nullable=True))
    op.add_column('dataset_versions', sa.Column('container_sha256', sa.String(length=64), nullable=True))
    op.create_index(
        op.f('ix_dataset_versions_container_sha256'), 'dataset_versions', ['container_sha256'], unique=False
    )

    op.add_column('datasets', sa.Column('error_count', sa.Integer(), nullable=True))
    op.add_column('datasets', sa.Column('warning_count', sa.Integer(), nullable=True))
    op.add_column('datasets', sa.Column('info_count', sa.Integer(), nullable=True))
    # 지금까지는 표가 하나뿐이었으므로 current_run 의 값이 곧 합계
    op.execute(
        """
        UPDATE datasets d
           SET error_count = r.error_count, warning_count = r.warning_count, info_count = r.info_count
          FROM validation_runs r
         WHERE r.id = d.current_run_id
        """
    )
    op.drop_constraint(op.f('fk_datasets_current_run_id_validation_runs'), 'datasets', type_='foreignkey')
    op.drop_column('datasets', 'current_run_id')


def downgrade() -> None:
    op.add_column('datasets', sa.Column('current_run_id', sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f('fk_datasets_current_run_id_validation_runs'), 'datasets', 'validation_runs',
        ['current_run_id'], ['id'], ondelete='SET NULL',
    )
    op.execute(
        """
        UPDATE datasets d
           SET current_run_id = (SELECT max(r.id) FROM validation_runs r WHERE r.version_id = d.current_version_id)
        """
    )
    op.drop_column('datasets', 'info_count')
    op.drop_column('datasets', 'warning_count')
    op.drop_column('datasets', 'error_count')
    op.drop_index(op.f('ix_dataset_versions_container_sha256'), table_name='dataset_versions')
    op.drop_column('dataset_versions', 'container_sha256')
    op.drop_column('dataset_versions', 'member_path')
