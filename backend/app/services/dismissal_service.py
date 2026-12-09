"""검토해제(담당자가 '문제 아님'으로 판단한 이슈) 관리.

이슈는 검증할 때마다 새로 만들어지므로, 해제 여부는 이슈 ID 가 아니라 지문(fingerprint)으로 기억한다.
지문 = 규칙 코드 + 컬럼명 + (행 이슈면) 그 행의 전체 내용 (+ ZIP 안의 표면 그 경로). 행 위치가 바뀌어도 유지되고,
행 내용이 실제로 바뀌면 지문이 달라져 다시 표시된다.
"""

import hashlib

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import Dataset, DatasetVersion, Issue, IssueDismissal, Severity, ValidationRun
from app.parsing.table import Table
from app.validation.base import IssueRecord

_SEP = "\x1f"


def fingerprint(issue: IssueRecord, table: Table, member_path: str | None = None) -> str:
    """member_path: ZIP 안의 표 경로. 같은 모양의 표(연도별 파일 등)끼리 검토해제가 섞이지 않게 붙인다."""
    parts = [issue.rule_code, issue.column_name or (str(issue.column_index) if issue.column_index is not None else "")]
    if issue.row_index is not None and issue.row_index < table.row_count:
        parts.append(_SEP.join(c.strip() for c in table.rows[issue.row_index]))
    elif issue.row_index is None and issue.column_index is None:
        parts.append("file")
    if issue.variant:  # 비어 있으면 붙이지 않아 기존 지문(이미 해제한 기록)과 호환
        parts.append(issue.variant)
    if member_path:  # 표가 하나인 파일은 붙이지 않아 기존 지문과 호환
        parts.append(f"member:{member_path}")
    return hashlib.sha1(_SEP.join(parts).encode("utf-8")).hexdigest()


def dismissed_fingerprints(db: Session, dataset_id: int) -> dict[str, IssueDismissal]:
    rows = db.scalars(select(IssueDismissal).where(IssueDismissal.dataset_id == dataset_id))
    return {d.fingerprint: d for d in rows}


def dismiss(db: Session, dataset: Dataset, issue_ids: list[int], reason: str | None) -> int:
    issues = _issues_of_dataset(db, dataset, issue_ids)
    existing = dismissed_fingerprints(db, dataset.id)
    added = 0
    for i in issues:
        if not i.fingerprint or i.fingerprint in existing:
            continue
        d = IssueDismissal(dataset_id=dataset.id, fingerprint=i.fingerprint, rule_code=i.rule_code,
                           column_name=i.column_name, value=i.value, message=i.message, reason=reason)
        db.add(d)
        existing[i.fingerprint] = d
        added += 1
    db.flush()
    recount_dataset_runs(db, dataset.id)
    return added


def restore(db: Session, dataset: Dataset, issue_ids: list[int]) -> int:
    fps = {i.fingerprint for i in _issues_of_dataset(db, dataset, issue_ids) if i.fingerprint}
    if not fps:
        return 0
    result = db.execute(
        delete(IssueDismissal).where(IssueDismissal.dataset_id == dataset.id, IssueDismissal.fingerprint.in_(fps))
    )
    db.flush()
    recount_dataset_runs(db, dataset.id)
    return int(result.rowcount or 0)  # type: ignore[attr-defined]


def recount_run(db: Session, run: ValidationRun, dismissed: set[str]) -> None:
    """해제된 이슈를 뺀 심각도별 개수로 갱신 (목록/요약 화면은 이 값을 사용)."""
    stmt = select(Issue.severity, func.count()).where(Issue.run_id == run.id).group_by(Issue.severity)
    if dismissed:
        stmt = stmt.where(Issue.fingerprint.is_(None) | Issue.fingerprint.not_in(dismissed))
    counts = dict(db.execute(stmt).all())
    run.error_count = counts.get(Severity.ERROR.value, 0)
    run.warning_count = counts.get(Severity.WARNING.value, 0)
    run.info_count = counts.get(Severity.INFO.value, 0)
    run.summary = {**run.summary, "dismissed_count": _dismissed_in_run(db, run.id, dismissed)}


def recount_dataset_runs(db: Session, dataset_id: int) -> None:
    dismissed = set(dismissed_fingerprints(db, dataset_id))
    runs = db.scalars(
        select(ValidationRun).join(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id)
    ).all()
    for run in runs:
        recount_run(db, run, dismissed)
    db.flush()
    dataset = db.get(Dataset, dataset_id)
    if dataset is not None:
        from app.services.version_service import refresh_dataset_counts  # 순환 import 방지

        refresh_dataset_counts(db, dataset)
        db.flush()


def _dismissed_in_run(db: Session, run_id: int, dismissed: set[str]) -> int:
    if not dismissed:
        return 0
    return db.scalar(
        select(func.count()).where(Issue.run_id == run_id, Issue.fingerprint.in_(dismissed))
    ) or 0


def _issues_of_dataset(db: Session, dataset: Dataset, issue_ids: list[int]) -> list[Issue]:
    if not issue_ids:
        return []
    return list(
        db.scalars(
            select(Issue)
            .join(ValidationRun)
            .join(DatasetVersion)
            .where(Issue.id.in_(issue_ids), DatasetVersion.dataset_id == dataset.id)
        )
    )
