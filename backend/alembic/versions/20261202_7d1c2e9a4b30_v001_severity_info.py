"""V001(필수값 누락 의심) 심각도를 경고 → 참고로: 이미 저장된 이슈와 실행별 개수도 맞춘다

Revision ID: 7d1c2e9a4b30
Revises: 188ead1f42b5
Create Date: 2026-12-02 18:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '7d1c2e9a4b30'
down_revision: str | None = '188ead1f42b5'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# V001 이슈가 있는 실행의 경고/참고 개수를 다시 센다
# (검토해제한 이슈는 제외: dismissal_service.recount_run 과 같은 기준)
_RECOUNT = sa.text("""
    UPDATE validation_runs r
       SET warning_count = c.w, info_count = c.i
      FROM (
        SELECT i.run_id,
               count(*) FILTER (WHERE i.severity = 'warning') AS w,
               count(*) FILTER (WHERE i.severity = 'info') AS i
          FROM issues i
          JOIN validation_runs vr ON vr.id = i.run_id
          JOIN dataset_versions v ON v.id = vr.version_id
         WHERE i.run_id IN (SELECT DISTINCT run_id FROM issues WHERE rule_code = 'V001')
           AND NOT EXISTS (
                 SELECT 1 FROM issue_dismissals d
                  WHERE d.dataset_id = v.dataset_id AND d.fingerprint = i.fingerprint)
         GROUP BY i.run_id
      ) c
     WHERE r.id = c.run_id
""")


def _set_v001_severity(old: str, new: str) -> None:
    op.execute(
        sa.text("UPDATE issues SET severity = :new WHERE rule_code = 'V001' AND severity = :old")
        .bindparams(old=old, new=new)
    )
    op.execute(_RECOUNT)


def upgrade() -> None:
    _set_v001_severity("warning", "info")


def downgrade() -> None:
    _set_v001_severity("info", "warning")
