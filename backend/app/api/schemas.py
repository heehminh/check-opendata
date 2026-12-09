from datetime import date, datetime
from typing import Annotated, Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.config import get_settings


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
    # ZIP 안의 표면 그 경로 (수정본은 고친 원본의 경로). None 이면 파일이 곧 표
    member_path: str | None
    table_name: str
    encoding: str
    sha256: str
    size_bytes: int
    row_count: int
    column_count: int
    remote_updated_at: datetime | None
    created_at: datetime
    latest_run: RunSummary | None = None
    # 서버가 파일을 보관하는지. False 면 수정본을 바로 내려받아야 한다 (settings.store_files)
    content_kept: bool = Field(default_factory=lambda: get_settings().store_files)


class IssueCounts(BaseModel):
    """최신 포털 원본(ZIP 이면 그 안의 표 전부)의 심각도별 이슈 수 합 (검토해제 제외)."""

    error_count: int
    warning_count: int
    info_count: int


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
    issue_counts: IssueCounts | None


class ManualCheckRequest(BaseModel):
    checked: bool


# 공백만 있는 메모는 받지 않는다 (앞뒤 공백 제거 후 1자 이상)
NoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class NoteLocation(BaseModel):
    """메모 위치. row_index 가 없으면 파일 전체, column_index 가 없으면 행 전체."""

    version_id: int | None = None
    row_index: int | None = Field(None, ge=0)
    column_index: int | None = Field(None, ge=0)
    column_name: str | None = None
    cell_value: str | None = None


class NoteCreate(NoteLocation):
    body: NoteText


class NoteUpdate(BaseModel):
    body: NoteText
    # 주면 위치를 이 값으로 통째로 바꾼다 (파일 전체로 옮기려면 row_index 없이)
    location: NoteLocation | None = None


class NoteOut(ORMModel):
    id: int
    dataset_id: int
    dataset_title: str
    version_id: int | None
    row_index: int | None
    column_index: int | None
    column_name: str | None
    cell_value: str | None
    body: str
    created_at: datetime
    updated_at: datetime


class DatasetDetail(DatasetListItem):
    list_type: str | None
    portal_created_on: date | None
    portal_meta: dict[str, Any]
    current_version_id: int | None
    # 최신 포털 원본의 표 버전 id (보통 1개, ZIP 이면 그 안의 표마다 1개. 표 경로 순)
    current_version_ids: list[int] = []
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
    suggestion: str | None = None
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
