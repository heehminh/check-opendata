import { useMemo, useState } from "react";

import { useDismiss, useRules } from "@/api/hooks";
import type { Issue, IssuesResponse, Severity } from "@/api/types";
import { excelRow } from "@/lib/format";
import { SEVERITY_LABEL, SEVERITY_RANK } from "@/lib/labels";

const PAGE = 300;
const SEVERITIES: Severity[] = ["error", "warning", "info"];

interface Props {
  datasetId: number;
  data: IssuesResponse | undefined;
  onSelect: (issue: Issue) => void;
}

export function IssuePanel({ datasetId, data, onSelect }: Props) {
  const { data: rules } = useRules();
  const ruleTitle = useMemo(() => new Map(rules?.map((r) => [r.code, r.title])), [rules]);
  const [severities, setSeverities] = useState<Set<Severity>>(new Set(["error", "warning"]));
  const [rule, setRule] = useState<string>("");
  const [showDismissed, setShowDismissed] = useState(false);
  const [limit, setLimit] = useState(PAGE);
  const dismiss = useDismiss(datasetId);

  const issues = data?.issues ?? [];
  const dismissedCount = useMemo(() => issues.filter((i) => i.dismissed).length, [issues]);
  const active = useMemo(() => issues.filter((i) => !i.dismissed), [issues]);

  const counts = useMemo(() => {
    const c: Record<Severity, number> = { error: 0, warning: 0, info: 0 };
    active.forEach((i) => c[i.severity]++);
    return c;
  }, [active]);

  const byRule = useMemo(() => {
    const m = new Map<string, number>();
    for (const i of active) m.set(i.rule_code, (m.get(i.rule_code) ?? 0) + 1);
    return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [active]);

  const filtered = useMemo(
    () =>
      (showDismissed ? issues.filter((i) => i.dismissed) : active)
        .filter((i) => severities.has(i.severity) && (!rule || i.rule_code === rule))
        .sort(
          (a, b) =>
            SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity] || (a.row_index ?? -1) - (b.row_index ?? -1),
        ),
    [issues, active, severities, rule, showDismissed],
  );

  const toggle = (s: Severity) => {
    const next = new Set(severities);
    if (next.has(s)) next.delete(s);
    else next.add(s);
    setSeverities(next);
    setLimit(PAGE);
  };

  const setDismissed = (ids: number[], value: boolean) => {
    let reason: string | undefined;
    if (value) {
      const input = window.prompt(
        ids.length > 1
          ? `${ids.length.toLocaleString("ko-KR")}건을 '문제 아님'으로 검토해제합니다. 사유를 입력하세요 (선택).`
          : "'문제 아님'으로 검토해제합니다. 사유를 입력하세요 (선택).",
        "",
      );
      if (input === null) return; // 취소
      reason = input.trim() || undefined;
    }
    dismiss.mutate({ ids, dismiss: value, reason });
  };

  const truncated = data?.run?.summary.truncated ?? {};

  return (
    <aside className="issue-panel">
      <div className="issue-head">
        <h3>정합성 의심 항목</h3>
        <div className="sev-toggles" role="group" aria-label="심각도 필터">
          {SEVERITIES.map((s) => (
            <button
              key={s}
              className={`chip sev-${s} ${severities.has(s) ? "on" : ""}`}
              onClick={() => toggle(s)}
              aria-pressed={severities.has(s)}
            >
              {SEVERITY_LABEL[s]} {counts[s].toLocaleString("ko-KR")}
            </button>
          ))}
        </div>
        <select
          className="input"
          value={rule}
          onChange={(e) => {
            setRule(e.target.value);
            setLimit(PAGE);
          }}
          aria-label="규칙 필터"
        >
          <option value="">모든 규칙 ({active.length.toLocaleString("ko-KR")})</option>
          {byRule.map(([code, count]) => (
            <option key={code} value={code}>
              {code} {ruleTitle.get(code) ?? ""} ({count.toLocaleString("ko-KR")})
            </option>
          ))}
        </select>
        <div className="panel-tools">
          <label className="check small">
            <input
              type="checkbox"
              checked={showDismissed}
              onChange={(e) => {
                setShowDismissed(e.target.checked);
                setLimit(PAGE);
              }}
            />
            검토해제한 항목 보기 ({dismissedCount.toLocaleString("ko-KR")})
          </label>
          {filtered.length > 0 && (
            <button
              className="btn ghost small-btn"
              disabled={dismiss.isPending}
              onClick={() => setDismissed(filtered.map((i) => i.id), !showDismissed)}
              title="현재 필터에 보이는 항목 전체에 적용"
            >
              {showDismissed ? "보이는 항목 모두 해제 취소" : `보이는 ${filtered.length.toLocaleString("ko-KR")}건 모두 검토해제`}
            </button>
          )}
        </div>
        {dismiss.error && <p className="error-text small">{dismiss.error.message}</p>}
        {Object.keys(truncated).length > 0 && (
          <p className="muted small">
            일부 규칙은 이슈가 너무 많아 앞부분만 저장했습니다:{" "}
            {Object.entries(truncated)
              .map(([k, v]) => `${k} 총 ${v.toLocaleString("ko-KR")}건`)
              .join(", ")}
          </p>
        )}
      </div>

      {!data?.run && <p className="empty">아직 검증하지 않았습니다.</p>}
      {data?.run && active.length === 0 && !showDismissed && (
        <p className="empty ok-text">확인이 필요한 항목이 없습니다 👍</p>
      )}

      <ul className="issue-list">
        {filtered.slice(0, limit).map((i) => (
          <li key={i.id} className={`issue-row ${i.dismissed ? "dismissed" : ""}`}>
            <button className={`issue-item sev-border-${i.severity}`} onClick={() => onSelect(i)}>
              <div className="issue-meta">
                <span className={`dot dot-${i.severity}`} />
                <span className="code">{i.rule_code}</span>
                <span className="rule-title">{ruleTitle.get(i.rule_code)}</span>
                <span className="loc">{location(i)}</span>
              </div>
              <div className="issue-msg">{i.message}</div>
              {i.value !== null && i.value !== "" && <code className="issue-value">{i.value}</code>}
              {i.dismissed && i.dismissal_reason && <div className="dismiss-reason">해제 사유: {i.dismissal_reason}</div>}
            </button>
            <label className="dismiss-check" title="담당자가 확인한 결과 문제가 아니면 체크">
              <input
                type="checkbox"
                checked={i.dismissed}
                disabled={dismiss.isPending}
                onChange={(e) => setDismissed([i.id], e.target.checked)}
              />
              검토해제
            </label>
          </li>
        ))}
      </ul>
      {filtered.length > limit && (
        <button className="btn ghost full" onClick={() => setLimit(limit + PAGE)}>
          더 보기 ({(filtered.length - limit).toLocaleString("ko-KR")}건 남음)
        </button>
      )}
    </aside>
  );
}

function location(i: Issue): string {
  if (i.row_index !== null && i.column_name) return `${excelRow(i.row_index)}행 · ${i.column_name}`;
  if (i.row_index !== null) return `${excelRow(i.row_index)}행`;
  if (i.column_name) return `컬럼 · ${i.column_name}`;
  return "파일 전체";
}
