const dateTimeFmt = new Intl.DateTimeFormat("ko-KR", {
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return dateTimeFmt.format(new Date(iso));
}

export function formatDate(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 10) : "—";
}

export function formatNumber(n: number | null | undefined): string {
  return n == null ? "—" : n.toLocaleString("ko-KR");
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** 데이터 행 index(0부터) → 화면에 보이는 행 번호 (첫 데이터 행이 1행. 엑셀로 받은 파일에서는 헤더가 1행이라 하나 더 큼) */
export const displayRow = (rowIndex: number) => rowIndex + 1;
