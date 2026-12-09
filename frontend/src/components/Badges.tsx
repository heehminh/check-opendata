import type { IssueCountsData, ReviewStatus, Severity } from "@/api/types";
import { SEVERITY_LABEL, STATUS_LABEL } from "@/lib/labels";

export function StatusBadge({ status }: { status: ReviewStatus }) {
  return <span className={`badge status-${status}`}>{STATUS_LABEL[status]}</span>;
}

export function SeverityBadge({ severity, count }: { severity: Severity; count?: number }) {
  return (
    <span className={`badge sev-${severity}`}>
      {SEVERITY_LABEL[severity]}
      {count !== undefined && <strong>{count.toLocaleString("ko-KR")}</strong>}
    </span>
  );
}

/** 검증 결과 요약: 0인 항목은 흐리게 */
export function IssueCounts({ run }: { run: IssueCountsData | null }) {
  if (!run) return <span className="muted">—</span>;
  const items: [Severity, number][] = [
    ["error", run.error_count],
    ["warning", run.warning_count],
    ["info", run.info_count],
  ];
  if (items.every(([, n]) => n === 0)) return <span className="ok-text">이상 없음</span>;
  return (
    <span className="issue-counts">
      {items.map(([sev, n]) => (
        <span key={sev} className={`count sev-text-${sev} ${n === 0 ? "zero" : ""}`} title={SEVERITY_LABEL[sev]}>
          <i className={`dot dot-${sev}`} aria-hidden="true" />
          <span className="sr-only">{SEVERITY_LABEL[sev]} </span>
          {n.toLocaleString("ko-KR")}
        </span>
      ))}
    </span>
  );
}
