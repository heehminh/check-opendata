import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "./client";
import type { DatasetQuery, EditRequest, JobKind, NoteCreate, NoteLocation } from "./types";

export const keys = {
  summary: ["summary"] as const,
  datasets: (q: DatasetQuery) => ["datasets", q] as const,
  dataset: (id: number) => ["dataset", id] as const,
  table: (vid: number, offset: number) => ["table", vid, offset] as const,
  issues: (vid: number) => ["issues", vid] as const,
  diff: (vid: number) => ["diff", vid] as const,
  rules: ["rules"] as const,
  jobs: ["jobs"] as const,
  notes: (q?: string) => ["notes", "all", q ?? ""] as const,
  datasetNotes: (id: number) => ["notes", "dataset", id] as const,
};

export const useSummary = () => useQuery({ queryKey: keys.summary, queryFn: api.summary });

export const useDatasets = (q: DatasetQuery) =>
  useQuery({ queryKey: keys.datasets(q), queryFn: () => api.datasets(q), placeholderData: (prev) => prev });

export const useDataset = (id: number) => useQuery({ queryKey: keys.dataset(id), queryFn: () => api.dataset(id) });

/** 표 데이터 (offset 부터 TABLE_CHUNK 행). 큰 파일은 구간을 바꿔 가며 받으므로 지난 구간은 빨리 버린다 */
export const useTable = (vid: number | undefined, offset = 0) =>
  useQuery({
    queryKey: keys.table(vid ?? 0, offset),
    queryFn: () => api.table(vid!, offset),
    enabled: !!vid,
    staleTime: Infinity,
    gcTime: 30_000,
  });

export const useIssues = (vid: number | undefined) =>
  useQuery({ queryKey: keys.issues(vid ?? 0), queryFn: () => api.issues(vid!), enabled: !!vid });

export const useDiff = (vid: number | undefined, enabled: boolean) =>
  useQuery({ queryKey: keys.diff(vid ?? 0), queryFn: () => api.diff(vid!), enabled: !!vid && enabled });

export const useRules = () => useQuery({ queryKey: keys.rules, queryFn: api.rules, staleTime: Infinity });

/** 실행 중인 작업이 있으면 2초마다 갱신 */
export const useJobs = () =>
  useQuery({
    queryKey: keys.jobs,
    queryFn: () => api.jobs(5),
    refetchInterval: (query) =>
      query.state.data?.some((j) => j.status === "running" || j.status === "queued") ? 2000 : 15000,
  });

export function useStartJob() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (kind: JobKind) => api.startJob(kind),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.jobs }),
  });
}

function useInvalidateDataset(datasetId: number) {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: keys.dataset(datasetId) });
    qc.invalidateQueries({ queryKey: keys.summary });
    qc.invalidateQueries({ queryKey: ["datasets"] });
  };
}

export function useReviewDataset(datasetId: number) {
  const invalidate = useInvalidateDataset(datasetId);
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.reviewDataset(datasetId),
    onSuccess: () => {
      invalidate();
      qc.invalidateQueries({ queryKey: ["issues"] });
    },
  });
}

export function useRevalidate(datasetId: number) {
  const invalidate = useInvalidateDataset(datasetId);
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (vid: number) => api.revalidate(vid),
    onSuccess: (_, vid) => {
      invalidate();
      qc.invalidateQueries({ queryKey: keys.issues(vid) });
    },
  });
}

/** 목록의 수작업 검토 체크/해제 */
export function useManualCheck() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, checked }: { id: number; checked: boolean }) => api.setManualCheck(id, checked),
    onSuccess: (_, { id }) => {
      qc.invalidateQueries({ queryKey: ["datasets"] });
      qc.invalidateQueries({ queryKey: keys.dataset(id) });
    },
  });
}

/** 검토해제/해제취소. dismiss=false 면 복원 */
export function useDismiss(datasetId: number) {
  const invalidate = useInvalidateDataset(datasetId);
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ ids, dismiss, reason }: { ids: number[]; dismiss: boolean; reason?: string }) =>
      dismiss ? api.dismiss(datasetId, ids, reason) : api.restore(datasetId, ids),
    onSuccess: () => {
      invalidate();
      qc.invalidateQueries({ queryKey: ["issues"] });
    },
  });
}

export function useSaveEdits(datasetId: number) {
  const invalidate = useInvalidateDataset(datasetId);
  return useMutation({
    mutationFn: ({ vid, body }: { vid: number; body: EditRequest }) => api.saveEdits(vid, body),
    onSuccess: invalidate,
  });
}

export function useUpload(datasetId: number) {
  const invalidate = useInvalidateDataset(datasetId);
  return useMutation({
    mutationFn: ({ vid, file }: { vid: number; file: File }) => api.upload(vid, file),
    onSuccess: invalidate,
  });
}

// ---- 메모 ----

export const useNotes = (q?: string) =>
  useQuery({ queryKey: keys.notes(q), queryFn: () => api.notes(q), placeholderData: (prev) => prev });

export const useDatasetNotes = (datasetId: number) =>
  useQuery({ queryKey: keys.datasetNotes(datasetId), queryFn: () => api.datasetNotes(datasetId) });

/** 메모 작성·수정·삭제. 성공하면 메모 목록(전체·데이터셋별)을 모두 새로 읽는다 */
export function useNoteMutations(datasetId?: number) {
  const qc = useQueryClient();
  const onSuccess = () => qc.invalidateQueries({ queryKey: ["notes"] });
  return {
    create: useMutation({ mutationFn: (body: NoteCreate) => api.createNote(datasetId!, body), onSuccess }),
    update: useMutation({
      mutationFn: ({ id, body, location }: { id: number; body: string; location?: NoteLocation }) =>
        api.updateNote(id, body, location),
      onSuccess,
    }),
    remove: useMutation({ mutationFn: (id: number) => api.deleteNote(id), onSuccess }),
  };
}
