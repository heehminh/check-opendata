from pathlib import PurePath
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import select

from app.api.deps import DB, get_version_or_404
from app.api.schemas import (
    CellChange,
    ColumnSpecOut,
    DiffOut,
    EditRequest,
    IssueOut,
    IssuesOut,
    RunDetail,
    RunSummary,
    TableOut,
    VersionOut,
)
from app.db.models import DatasetVersion, Issue, ValidationRun, VersionKind
from app.parsing.csv_io import write_csv
from app.services import dismissal_service, excel_service, revision_service
from app.services.version_service import load_table, run_validation
from app.validation.column_spec import match_specs

router = APIRouter(prefix="/versions", tags=["versions"])

MAX_UPLOAD_BYTES = 100 * 1024 * 1024


def _latest_run(db: DB, version_id: int) -> ValidationRun | None:
    return db.scalar(
        select(ValidationRun).where(ValidationRun.version_id == version_id).order_by(ValidationRun.id.desc()).limit(1)
    )


def _download(content: bytes, file_name: str, media_type: str) -> Response:
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(file_name)}"},
    )


@router.get("/{version_id}/table", response_model=TableOut)
def get_table(
    db: DB, version_id: int, offset: int = Query(0, ge=0), limit: int = Query(300_000, ge=1, le=500_000)
) -> TableOut:
    version = get_version_or_404(db, version_id)
    table = load_table(version)
    run = _latest_run(db, version_id)
    detail = (version.dataset.portal_meta or {}).get("detail") or {}
    matched = match_specs(table.header, detail.get("columns"))
    specs = []
    for i in range(len(table.header)):
        s = matched.get(i)
        specs.append(
            ColumnSpecOut(
                name=s.name, data_type=s.data_type.value, data_type_label=s.data_type_label,
                max_length=s.max_length, format=s.format, unit=s.unit, description=s.description,
                summary=s.describe(),
            )
            if s else None
        )
    return TableOut(
        version_id=version.id,
        header=table.header,
        rows=table.rows[offset:offset + limit],
        offset=offset,
        total=table.row_count,
        encoding=table.encoding,
        columns=(run.summary.get("columns", []) if run else []),
        specs=specs,
    )


@router.get("/{version_id}/issues", response_model=IssuesOut)
def get_issues(db: DB, version_id: int) -> IssuesOut:
    version = get_version_or_404(db, version_id)
    run = _latest_run(db, version_id)
    if run is None:
        return IssuesOut(run=None, issues=[])
    issues = db.scalars(
        select(Issue).where(Issue.run_id == run.id).order_by(Issue.row_index.nulls_first(), Issue.column_index)
    ).all()
    dismissed = dismissal_service.dismissed_fingerprints(db, version.dataset_id)
    out = []
    for i in issues:
        item = IssueOut.model_validate(i)
        d = dismissed.get(i.fingerprint or "")
        if d is not None:
            item.dismissed, item.dismissal_reason = True, d.reason
        out.append(item)
    return IssuesOut(run=RunDetail.model_validate(run), issues=out)


@router.post("/{version_id}/validate", response_model=RunDetail)
def revalidate(db: DB, version_id: int) -> RunDetail:
    """현재 규칙으로 이 버전을 다시 검증 (파일은 다시 받지 않음)."""
    version = get_version_or_404(db, version_id)
    run = run_validation(db, version)
    db.commit()
    return RunDetail.model_validate(run)


@router.post("/{version_id}/edits", response_model=VersionOut)
def save_edits(db: DB, version_id: int, body: EditRequest) -> VersionOut:
    base = get_version_or_404(db, version_id)
    try:
        version = revision_service.apply_edits(
            db, base, [(e.row, e.col, e.value) for e in body.edits], body.delete_rows, body.header, body.note
        )
    except revision_service.EditError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _version_out(db, version)


@router.post("/{version_id}/upload", response_model=VersionOut)
async def upload_revision(
    db: DB, version_id: int, file: Annotated[UploadFile, File()], note: Annotated[str | None, Form()] = None
) -> VersionOut:
    base = get_version_or_404(db, version_id)
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "파일이 너무 큽니다 (최대 100MB)")
    try:
        version = revision_service.import_upload(db, base, file.filename or "upload.xlsx", content, note)
    except revision_service.EditError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.commit()
    return _version_out(db, version)


@router.get("/{version_id}/diff", response_model=DiffOut)
def get_diff(db: DB, version_id: int, base_id: int | None = None) -> DiffOut:
    version = get_version_or_404(db, version_id)
    base_vid = base_id or version.parent_id
    after = load_table(version)
    if base_vid is None:
        return DiffOut(base_version_id=None, changes=[], row_count_before=None, row_count_after=after.row_count,
                       header_changed=False)
    before = load_table(get_version_or_404(db, base_vid))
    changes, header_changed = revision_service.diff_tables(before, after)
    return DiffOut(
        base_version_id=base_vid,
        changes=[CellChange(row=r, col=c, before=b, after=a) for r, c, b, a in changes[:20000]],
        row_count_before=before.row_count,
        row_count_after=after.row_count,
        header_changed=header_changed,
    )


@router.get("/{version_id}/export.xlsx")
def export_xlsx(db: DB, version_id: int) -> Response:
    version = get_version_or_404(db, version_id)
    run = _latest_run(db, version_id)
    issues = db.scalars(select(Issue).where(Issue.run_id == run.id)).all() if run else []
    dismissed = set(dismissal_service.dismissed_fingerprints(db, version.dataset_id))
    content = excel_service.export_xlsx(load_table(version), issues, dismissed)
    name = f"{PurePath(_export_name(version)).stem}_검토결과.xlsx"
    return _download(content, name, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/{version_id}/export.csv")
def export_csv(db: DB, version_id: int, encoding: Literal["original", "utf-8", "cp949"] = "original") -> Response:
    version = get_version_or_404(db, version_id)
    table = load_table(version)
    try:
        content = write_csv(table, None if encoding == "original" else encoding)
    except UnicodeEncodeError as exc:
        raise HTTPException(400, "CP949로 표현할 수 없는 문자가 있습니다. UTF-8로 내려받으세요.") from exc
    return _download(content, _export_name(version), "text/csv")


def _export_name(version: DatasetVersion) -> str:
    """내려받을 CSV 이름. 수정본은 이미 '..._수정본.csv', ZIP 안의 dbf 등도 CSV 로 내려주므로 확장자를 csv 로."""
    if version.kind == VersionKind.REVISION:
        return version.file_name
    return f"{PurePath(version.table_name).stem}.csv"


def _version_out(db: DB, version: DatasetVersion) -> VersionOut:
    run = _latest_run(db, version.id)
    return VersionOut.model_validate(version).model_copy(
        update={"latest_run": RunSummary.model_validate(run) if run else None}
    )
