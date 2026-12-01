// 백엔드 app/api/schemas.py 와 1:1 대응

export type ReviewStatus = "pending" | "reviewed" | "stale" | "unavailable" | "failed" | "unsupported";
export type Severity = "error" | "warning" | "info";
export type JobKind = "sync" | "review" | "full" | "revalidate";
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
  file_name: string;
  encoding: string;
  sha256: string;
  size_bytes: number;
  row_count: number;
  column_count: number;
  remote_updated_at: string | null;
  created_at: string;
  latest_run: RunSummary | null;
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
  current_run: RunSummary | null;
}

export interface DatasetDetail extends DatasetListItem {
  list_type: string | null;
  portal_created_on: string | null;
  portal_meta: { detail?: Record<string, string>; listing?: Record<string, unknown>; delisted?: boolean };
  current_version_id: number | null;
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

export interface TableData {
  version_id: number;
  header: string[];
  rows: string[][];
  offset: number;
  total: number;
  encoding: string;
  columns: ColumnProfile[];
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
  sort?: "updated" | "reviewed" | "errors" | "title";
  page?: number;
  size?: number;
}
