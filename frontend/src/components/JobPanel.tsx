import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { useJobs, useStartJob } from "@/api/hooks";
import type { Job, JobKind } from "@/api/types";
import { formatDateTime } from "@/lib/format";
import { JOB_KIND_LABEL, JOB_STATUS_LABEL } from "@/lib/labels";

const TRIGGER_LABEL: Record<string, string> = { schedule: "자동", catchup: "놓친 실행 따라잡기", manual: "수동" };

const KINDS: { kind: JobKind; hint: string }[] = [
  { kind: "full", hint: "목록을 다시 받고, 미검토·재검토필요 데이터를 검토합니다" },
  { kind: "sync", hint: "목록만 받아 새 데이터와 수정일 변경을 감지합니다" },
  { kind: "review", hint: "현재 미검토·재검토필요·수집오류 데이터만 검토합니다" },
  { kind: "refresh", hint: "상태와 무관하게 CSV 전체를 포털에서 다시 받아 검토합니다 (컬럼 정의 등 수집 항목이 늘었을 때)" },
  { kind: "revalidate", hint: "최신 원본 전체를 현재 규칙으로 다시 검증합니다 (파일을 보관하지 않는 설정이면 포털에서 다시 받습니다)" },
];

export function JobPanel() {
  const { data: jobs } = useJobs();
  const start = useStartJob();
  const qc = useQueryClient();
  const current = jobs?.[0];
  const running = current && (current.status === "running" || current.status === "queued");

  // 작업이 진행되는 동안/끝났을 때 목록·요약 갱신
  const lastSeen = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (!current) return;
    const key = `${current.id}:${current.status}:${current.progress_done}`;
    if (lastSeen.current !== undefined && lastSeen.current !== key) {
      qc.invalidateQueries({ queryKey: ["summary"] });
      qc.invalidateQueries({ queryKey: ["datasets"] });
    }
    lastSeen.current = key;
  }, [current, qc]);

  return (
    <section className="card job-panel">
      <div className="card-head">
        <h2>수집·검토 작업</h2>
        <span className="muted small">매일 03:00 자동 실행</span>
      </div>
      <div className="job-actions">
        {KINDS.map(({ kind, hint }) => (
          <button
            key={kind}
            className={kind === "full" ? "btn primary" : "btn"}
            disabled={!!running || start.isPending}
            title={hint}
            onClick={() => start.mutate(kind)}
          >
            {JOB_KIND_LABEL[kind]}
          </button>
        ))}
      </div>
      {start.error && (
        <p className="error-text" role="alert">
          {start.error.message}
        </p>
      )}
      {current && <JobStatusView job={current} />}
      {/* 작업이 끝나거나 실패하면 낭독기에 알린다 (진행 중에는 비워 둠) */}
      <p className="sr-only" role="status">
        {current && !running ? `작업 #${current.id} ${JOB_STATUS_LABEL[current.status]}` : ""}
      </p>
    </section>
  );
}

function JobStatusView({ job }: { job: Job }) {
  const pct = job.progress_total ? Math.round((job.progress_done / job.progress_total) * 100) : 0;
  const sync = job.stats.sync;
  const review = job.stats.review;
  return (
    <div className="job-status">
      <div className="job-line">
        <span className={`badge job-${job.status}`}>{JOB_STATUS_LABEL[job.status]}</span>
        <span>
          #{job.id} {JOB_KIND_LABEL[job.kind]} · {TRIGGER_LABEL[job.triggered_by] ?? job.triggered_by}
        </span>
        <span className="muted small">{formatDateTime(job.started_at ?? job.created_at)}</span>
      </div>
      {job.status === "running" && job.progress_total > 0 && (
        <div
          className="progress"
          role="progressbar"
          aria-label="작업 진행률"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
          aria-valuetext={`${job.progress_done}/${job.progress_total}`}
        >
          <div className="progress-bar" style={{ width: `${pct}%` }} />
          <span>
            {job.message} {job.progress_done}/{job.progress_total} ({pct}%)
          </span>
        </div>
      )}
      <ul className="job-stats">
        {sync && (
          <li>
            목록 {sync.total}건 · 신규 {sync.created} · 재검토필요 전환 {sync.became_stale}
            {sync.delisted ? ` · 목록에서 사라짐 ${sync.delisted}` : ""}
          </li>
        )}
        {review && (
          <li>
            검토 대상 {review.total}건 · 완료 {review.reviewed}
            {review.unavailable ? ` · 원본확인필요 ${review.unavailable}` : ""} · 실패 {review.failed}
          </li>
        )}
        {job.stats.revalidate && (
          <li>
            재검증 {job.stats.revalidate.total}건 · 완료 {job.stats.revalidate.done} · 실패 {job.stats.revalidate.failed}
          </li>
        )}
      </ul>
      {job.error && (
        <p className="error-text" role="alert">
          {job.error}
        </p>
      )}
    </div>
  );
}
