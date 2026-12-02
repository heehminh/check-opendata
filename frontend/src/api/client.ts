import type {
  DatasetDetail,
  DatasetListItem,
  DatasetQuery,
  Diff,
  EditRequest,
  IssuesResponse,
  Job,
  JobKind,
  Note,
  NoteCreate,
  NoteLocation,
  Page,
  Rule,
  RunDetail,
  StatusSummary,
  TableData,
  Version,
} from "./types";

/** 표를 한 번에 받는 최대 행 수. 이보다 긴 파일은 구간으로 나눠 받는다 (브라우저 메모리 보호) */
export const TABLE_CHUNK = 300_000;

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, init);
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      /* JSON 이 아닌 응답 */
    }
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

function toQuery(params: Record<string, unknown>): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => qs.append(k, String(x)));
    else qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `?${s}` : "";
}

export const api = {
  summary: () => request<StatusSummary>("/summary"),
  datasets: (q: DatasetQuery) => request<Page<DatasetListItem>>(`/datasets${toQuery({ ...q })}`),
  dataset: (id: number) => request<DatasetDetail>(`/datasets/${id}`),
  setManualCheck: (id: number, checked: boolean) =>
    request<DatasetListItem>(`/datasets/${id}/manual-check`, json("PUT", { checked })),
  reviewDataset: (id: number) => request<DatasetDetail>(`/datasets/${id}/review`, { method: "POST" }),

  dismiss: (datasetId: number, issueIds: number[], reason?: string) =>
    request<{ changed: number }>(`/datasets/${datasetId}/dismissals`, json("POST", { issue_ids: issueIds, reason })),
  restore: (datasetId: number, issueIds: number[]) =>
    request<{ changed: number }>(`/datasets/${datasetId}/dismissals/restore`, json("POST", { issue_ids: issueIds })),

  table: (versionId: number, offset = 0, limit = TABLE_CHUNK) =>
    request<TableData>(`/versions/${versionId}/table${toQuery({ offset, limit })}`),
  issues: (versionId: number) => request<IssuesResponse>(`/versions/${versionId}/issues`),
  diff: (versionId: number) => request<Diff>(`/versions/${versionId}/diff`),
  revalidate: (versionId: number) => request<RunDetail>(`/versions/${versionId}/validate`, { method: "POST" }),
  saveEdits: (versionId: number, body: EditRequest) =>
    request<Version>(`/versions/${versionId}/edits`, json("POST", body)),
  upload: (versionId: number, file: File, note?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (note) form.append("note", note);
    return request<Version>(`/versions/${versionId}/upload`, { method: "POST", body: form });
  },
  exportXlsxUrl: (versionId: number) => `/api/versions/${versionId}/export.xlsx`,
  exportCsvUrl: (versionId: number, encoding: "original" | "utf-8" | "cp949") =>
    `/api/versions/${versionId}/export.csv?encoding=${encoding}`,

  rules: () => request<Rule[]>("/rules"),
  jobs: (limit = 10) => request<Job[]>(`/jobs?limit=${limit}`),
  startJob: (kind: JobKind) => request<Job>("/jobs", json("POST", { kind })),

  notes: (q?: string) => request<Note[]>(`/notes${toQuery({ q })}`),
  datasetNotes: (datasetId: number) => request<Note[]>(`/datasets/${datasetId}/notes`),
  createNote: (datasetId: number, body: NoteCreate) => request<Note>(`/datasets/${datasetId}/notes`, json("POST", body)),
  /** location 을 주면 위치도 바꾼다 */
  updateNote: (id: number, body: string, location?: NoteLocation) =>
    request<Note>(`/notes/${id}`, json("PATCH", { body, location })),
  deleteNote: (id: number) => request<void>(`/notes/${id}`, { method: "DELETE" }),
};
