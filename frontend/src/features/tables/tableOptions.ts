import type { DatasetDetail, Version } from "@/api/types";

/** ZIP 처럼 표가 여러 개인 데이터셋에서 고를 수 있는 표 하나 */
export interface TableOption {
  member: string;
  /** 이 표를 고르면 열 버전: 최신 포털 원본, 없으면 그 표의 가장 최근 버전 */
  versionId: number;
  label: string;
}

/** 이 버전과 같은 표의 버전인지 (수정본은 고친 원본의 표 경로를 물려받는다) */
export function sameTable(a: Version, b: Version): boolean {
  return (a.member_path ?? null) === (b.member_path ?? null);
}

/**
 * 표 목록. 최신 포털 원본의 표를 경로 순으로 먼저, 그 뒤에 예전 다운로드에만 있던 표.
 * 표가 하나뿐인 파일(member_path 없음)이면 빈 목록.
 */
export function listTables(dataset: Pick<DatasetDetail, "versions" | "current_version_ids">): TableOption[] {
  const byMember = new Map<string, TableOption>();
  const byId = new Map(dataset.versions.map((v) => [v.id, v]));
  for (const id of dataset.current_version_ids) {
    const v = byId.get(id);
    if (v?.member_path) byMember.set(v.member_path, { member: v.member_path, versionId: v.id, label: label(v) });
  }
  // versions 는 최신순이므로 처음 만난 버전이 그 표의 가장 최근 버전
  for (const v of dataset.versions) {
    if (v.member_path && !byMember.has(v.member_path)) {
      byMember.set(v.member_path, { member: v.member_path, versionId: v.id, label: `${label(v)} (이전 다운로드)` });
    }
  }
  return [...byMember.values()];
}

function label(v: Version): string {
  const run = v.latest_run;
  if (!run) return v.member_path ?? v.table_name;
  const counts = run.error_count + run.warning_count === 0 ? "이상 없음" : `오류 ${run.error_count} · 경고 ${run.warning_count}`;
  return `${v.member_path} — ${counts}`;
}
