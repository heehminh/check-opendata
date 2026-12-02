from datetime import date, datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RunSummary(ORMModel):
    id: int
    started_at: datetime
    finished_at: datetime | None
    error_count: int
    warning_count: int
    info_count: int


class RunDetail(RunSummary):
    summary: dict[str, Any]


class VersionOut(ORMModel):
    id: int
    kind: str
    parent_id: int | None
    note: str | None
    file_name: str
    encoding: str
    sha256: str
    size_bytes: int
    row_count: int
    column_count: int
    remote_updated_at: datetime | None
    created_at: datetime
    latest_run: RunSummary | None = None


class DatasetListItem(ORMModel):
    id: int
    external_id: str
    title: str
    category: str | None
    ext: str | None
    page_url: str | None
    portal_updated_on: date | None
    review_status: str
    last_reviewed_at: datetime | None
    reviewed_portal_updated_on: date | None
    last_error: str | None
    manual_checked_at: datetime | None
    manual_check_current: bool
    current_run: RunSummary | None


class ManualCheckRequest(BaseModel):
    checked: bool


class DatasetDetail(DatasetListItem):
    list_type: str | None
    portal_created_on: date | None
    portal_meta: dict[str, Any]
    current_version_id: int | None
    versions: list[VersionOut]


T = TypeVar("T")


class Page(BaseModel, Generic[T]):  # noqa: UP046
    items: list[T]
    total: int
    page: int
    size: int


class StatusSummary(BaseModel):
    total: int
    by_status: dict[str, int]
    by_ext: dict[str, int]
    issue_totals: dict[str, int]
    datasets_with_errors: int
    last_job: "JobOut | None"


class TableOut(BaseModel):
    version_id: int
    header: list[str]
    rows: list[list[str]]
    offset: int
    total: int
    encoding: str
    columns: list[dict[str, Any]]  # 최신 검증의 컬럼 프로파일
    specs: list["ColumnSpecOut | None"] = []  # 헤더 index 별 포털 컬럼 정의 (없으면 None)


class ColumnSpecOut(BaseModel):
    name: str
    data_type: str  # NUMERIC | CHAR | VARCHAR | OTHER
    data_type_label: str  # 포털 표기 (예: '숫자형(NUMERIC)')
    max_length: int | None
    format: str | None
    unit: str | None
    description: str
    summary: str  # 툴팁용 한 줄 요약


class IssueOut(ORMModel):
    id: int
    rule_code: str
    severity: str
    row_index: int | None
    column_index: int | None
    column_name: str | None
    value: str | None
    message: str
    dismissed: bool = False
    dismissal_reason: str | None = None


class DismissRequest(BaseModel):
    issue_ids: list[int]
    reason: str | None = None


class DismissResult(BaseModel):
    changed: int


class DismissalOut(ORMModel):
    id: int
    rule_code: str
    column_name: str | None
    value: str | None
    message: str
    reason: str | None
    created_at: datetime


class IssuesOut(BaseModel):
    run: RunDetail | None
    issues: list[IssueOut]


class CellEdit(BaseModel):
    row: int = Field(ge=0)
    col: int = Field(ge=0)
    value: str


class EditRequest(BaseModel):
    edits: list[CellEdit] = []
    delete_rows: list[int] = []
    header: list[str] | None = None  # 컬럼명 수정 시
    note: str | None = None


class CellChange(BaseModel):
    row: int
    col: int
    before: str
    after: str


class DiffOut(BaseModel):
    base_version_id: int | None
    changes: list[CellChange]
    row_count_before: int | None
    row_count_after: int
    header_changed: bool


class RuleOut(BaseModel):
    code: str
    title: str
    description: str
    severity: str
    category: str


class JobCreate(BaseModel):
    kind: str = "full"


class JobOut(ORMModel):
    id: int
    kind: str
    status: str
    triggered_by: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    progress_total: int
    progress_done: int
    message: str | None
    stats: dict[str, Any]
    error: str | None


StatusSummary.model_rebuild()
TableOut.model_rebuild()
