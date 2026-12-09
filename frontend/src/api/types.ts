// 백엔드 app/api/schemas.py 와 1:1 대응

export type ReviewStatus = "pending" | "reviewed" | "stale" | "unavailable" | "failed" | "unsupported";
export type Severity = "error" | "warning" | "info";
export type JobKind = "sync" | "review" | "full" | "revalidate" | "refresh";
export type JobStatus = "queued" | "running" | "success" | "failed";

export interface RunSummary {
  id: number;
  started_at: string;
  finished_at: string | null;
  error_count: number;
  warning_count: number;
  info_count: number;
}

export interface ColumnProfile {
  index: number;
  name: string;
  type: string;
  fill_ratio: number;
  dominant_ratio: number;
}

export interface RunDetail extends RunSummary {
  summary: {
    by_rule?: Record<string, number>;
    truncated?: Record<string, number>;
    rule_errors?: Record<string, string>;
    columns?: ColumnProfile[];
  };
}

export interface Version {
  id: number;
  kind: "original" | "revision";
  parent_id: number | null;
  note: string | null;
  /** 포털에서 받은 파일 이름 (ZIP 이면 ZIP 이름). 수정본은 내려받을 CSV 이름 */
  file_name: string;
  /** ZIP 안의 표면 그 경로 (수정본은 고친 원본의 경로를 물려받음). null 이면 파일이 곧 표 */
  member_path: string | null;
  /** 화면에 보여 줄 표 이름 */
  table_name: string;
  encoding: string;
  sha256: string;
  size_bytes: number;
  row_count: number;
  column_count: number;
  remote_updated_at: string | null;
  created_at: string;
  latest_run: RunSummary | null;
  content_kept?: boolean; // false 면 서버가 파일을 보관하지 않음
}

export interface DatasetListItem {
  id: number;
  external_id: string;
  title: string;
  category: string | null;
  ext: string | null;
  page_url: string | null;
  portal_updated_on: string | null;
  review_status: ReviewStatus;
  last_reviewed_at: string | null;
  reviewed_portal_updated_on: string | null;
  last_error: string | null;
  /** 수작업 검토 체크 시각 (해제하면 null) */
  manual_checked_at: string | null;
  /** 체크가 있고, 그 뒤 포털 파일이 수정되지 않았으면 true */
  manual_check_current: boolean;
  /** 최신 포털 원본(ZIP 이면 그 안의 표 전부)의 이슈 수 합. 검증 전이면 null */
  issue_counts: IssueCountsData | null;
}

export type IssueCountsData = Pick<RunSummary, "error_count" | "warning_count" | "info_count">;

export interface DatasetDetail extends DatasetListItem {
  list_type: string | null;
  portal_created_on: string | null;
  portal_meta: { detail?: PortalDetail; listing?: Record<string, unknown>; delisted?: boolean };
  current_version_id: number | null;
  /** 최신 포털 원본의 표 버전 id (ZIP 이면 그 안의 표마다 하나, 경로 순) */
  current_version_ids: number[];
  versions: Version[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
}

export interface Job {
  id: number;
  kind: JobKind;
  status: JobStatus;
  triggered_by: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  progress_total: number;
  progress_done: number;
  message: string | null;
  stats: Record<string, Record<string, number>>;
  error: string | null;
}

export interface StatusSummary {
  total: number;
  by_status: Partial<Record<ReviewStatus, number>>;
  by_ext: Record<string, number>;
  issue_totals: Record<Severity, number>;
  datasets_with_errors: number;
  last_job: Job | null;
}

/** data.go.kr 상세 페이지 메타. '전체 행', '업데이트 주기' 등 키-값 + 컬럼 정의 */
export interface PortalDetail {
  [key: string]: unknown;
  columns?: PortalColumnDef[];
}

/** 포털 '데이터 항목(컬럼) 정보' 표 한 줄 (원문 그대로) */
export interface PortalColumnDef {
  name: string;
  name_en?: string;
  description?: string;
  domain?: string;
  data_type?: string;
  max_length?: string;
  format?: string;
  unit?: string;
}

/** 파일 컬럼과 매칭된 포털 컬럼 정의 */
export interface ColumnSpec {
  name: string;
  data_type: "NUMERIC" | "CHAR" | "VARCHAR" | "OTHER";
  data_type_label: string;
  max_length: number | null;
  format: string | null;
  unit: string | null;
  description: string;
  summary: string;
}

export interface TableData {
  version_id: number;
  header: string[];
  rows: string[][];
  offset: number;
  total: number;
  encoding: string;
  columns: ColumnProfile[];
  specs: (ColumnSpec | null)[]; // 헤더 index 별 포털 컬럼 정의
}

export interface Issue {
  id: number;
  rule_code: string;
  severity: Severity;
  row_index: number | null;
  column_index: number | null;
  column_name: string | null;
  value: string | null;
  message: string;
  suggestion: string | null; // 자동으로 고칠 수 있으면 바꿀 값 ('' = 비우기). null 이면 사람이 판단
  dismissed: boolean; // 담당자가 '문제 아님'으로 검토해제
  dismissal_reason: string | null;
}

export interface IssuesResponse {
  run: RunDetail | null;
  issues: Issue[];
}

export interface Rule {
  code: string;
  title: string;
  description: string;
  severity: Severity;
  category: string;
}

export interface CellEdit {
  row: number;
  col: number;
  value: string;
}

export interface EditRequest {
  edits: CellEdit[];
  delete_rows: number[];
  header?: string[] | null;
  note?: string | null;
}

export interface Diff {
  base_version_id: number | null;
  changes: { row: number; col: number; before: string; after: string }[];
  row_count_before: number | null;
  row_count_after: number;
  header_changed: boolean;
}

export interface DatasetQuery {
  status?: ReviewStatus[];
  q?: string;
  has_errors?: boolean;
  manual_checked?: boolean;
  sort?: "updated" | "reviewed" | "errors" | "title";
  page?: number;
  size?: number;
}

export interface Note {
  id: number;
  dataset_id: number;
  dataset_title: string;
  /** 메모를 남긴 파일 버전 (버전이 지워졌거나 파일 전체 메모면 null) */
  version_id: number | null;
  /** 0부터, 헤더 제외. null 이면 파일 전체 메모 */
  row_index: number | null;
  /** null 이면 행 전체 메모 */
  column_index: number | null;
  column_name: string | null;
  /** 메모를 남길 때의 셀 값 */
  cell_value: string | null;
  body: string;
  created_at: string;
  updated_at: string;
}

/** 메모 위치. row_index 가 null 이면 파일 전체, column_index 가 null 이면 행 전체 */
export type NoteLocation = Pick<Note, "version_id" | "row_index" | "column_index" | "column_name" | "cell_value">;

export interface NoteCreate extends Partial<NoteLocation> {
  body: string;
}
