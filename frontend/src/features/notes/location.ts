import type { Note } from "@/api/types";
import { displayRow } from "@/lib/format";

/** 메모를 남긴 위치를 사람이 읽는 문구로. 예: "#12 · 5행 · 역명" */
export function noteLocation(n: Pick<Note, "version_id" | "row_index" | "column_index" | "column_name">): string {
  if (n.row_index === null) return "파일 전체";
  const parts = [`${displayRow(n.row_index)}행`];
  if (n.column_index !== null) parts.push(n.column_name || `${n.column_index + 1}번째 열`);
  return parts.join(" · ");
}

/** 메모 위치로 이동하는 데이터셋 화면 주소 (버전·행·열을 쿼리로 넘기면 그 셀로 스크롤) */
export function noteHref(n: Note): string {
  const qs = new URLSearchParams();
  if (n.version_id !== null) qs.set("v", String(n.version_id));
  if (n.row_index !== null) qs.set("row", String(n.row_index));
  if (n.column_index !== null) qs.set("col", String(n.column_index));
  const s = qs.toString();
  return `/datasets/${n.dataset_id}${s ? `?${s}` : ""}`;
}
