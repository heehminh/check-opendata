import { useMemo, useState } from "react";

import { useDismiss, useRules } from "@/api/hooks";
import type { Issue, IssuesResponse, Severity } from "@/api/types";
import { Icon } from "@/components/Icon";
import { displayRow } from "@/lib/format";
import { SEVERITY_LABEL, SEVERITY_RANK } from "@/lib/labels";

const PAGE = 300;
const SEVERITIES: Severity[] = ["error", "warning", "info"];

export interface CellFocus {
  row: number; // 데이터 행 index
  col: number | null; // null 이면 행 번호 열(행 전체)
  label: string; // 예: '287행 · 주소'
}

interface Props {
  datasetId: number;
  data: IssuesResponse | undefined;
  onSelect: (issue: Issue) => void;
  /** '여기서부터 수정': 이 항목부터 수정 모드로 하나씩 고치기 */
  onStartEdit?: (issue: Issue) => void;
  /** 표에서 선택한 셀. 지정되면 그 셀(과 그 행 전체)에 대한 이슈를 심각도·규칙 필터와 무관하게 모두 보여 준다 */
  focus?: CellFocus | null;
  onClearFocus?: () => void;
}

export function IssuePanel({ datasetId, data, onSelect, onStartEdit, focus, onClearFocus }: Props) {
  const { data: rules } = useRules();
  const ruleTitle = useMemo(() => new Map(rules?.map((r) => [r.code, r.title])), [rules]);
  const [severities, setSeverities] = useState<Set<Severity>>(new Set(["error", "warning"]));
  const [rule, setRule] = useState<string>("");
  const [showDismissed, setShowDismissed] = useState(false);
  const [limit, setLimit] = useState(PAGE);
  // 검토해제 사유를 입력받는 중인 이슈와 입력 창 위치 (null 이면 닫아 둠).
  // 한 건이면 그 항목 바로 아래, '보이는 항목 모두'면 그 버튼이 있는 위쪽에 띄운다
  const [pending, setPending] = useState<{ ids: number[]; at: number | "bulk" } | null>(null);
  const [reason, setReason] = useState("");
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

  const bySeverityThenRow = (a: Issue, b: Issue) =>
    SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity] || (a.row_index ?? -1) - (b.row_index ?? -1);

  const focused = useMemo(
    () =>
      focus
        ? issues
            .filter(
              (i) =>
                i.row_index === focus.row &&
                (i.column_index === null || focus.col === null || i.column_index === focus.col),
            )
            .sort((a, b) => Number(a.dismissed) - Number(b.dismissed) || bySeverityThenRow(a, b))
        : null,
    [issues, focus],
  );

  const filtered = useMemo(
    () =>
      focused ??
      (showDismissed ? issues.filter((i) => i.dismissed) : active)
        .filter((i) => severities.has(i.severity) && (!rule || i.rule_code === rule))
        .sort(bySeverityThenRow),
    [focused, issues, active, severities, rule, showDismissed],
  );

  const toggle = (s: Severity) => {
    const next = new Set(severities);
    if (next.has(s)) next.delete(s);
    else next.add(s);
    setSeverities(next);
    setLimit(PAGE);
  };

  /** 검토해제는 사유를 받는 입력 창을 연다. 해제 취소는 바로 처리 */
  const setDismissed = (ids: number[], value: boolean, at: number | "bulk") => {
    if (!value) {
      dismiss.mutate({ ids, dismiss: false });
      return;
    }
    setReason("");
    setPending({ ids, at });
  };

  const confirmDismiss = () => {
    if (!pending) return;
    dismiss.mutate(
      { ids: pending.ids, dismiss: true, reason: reason.trim() || undefined },
      { onSuccess: () => setPending(null) },
    );
  };

  const truncated = data?.run?.summary.truncated ?? {};

  const dismissForm = pending && (
    <form
      className="dismiss-form"
      onSubmit={(e) => {
        e.preventDefault();
        confirmDismiss();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") setPending(null);
      }}
    >
      <label htmlFor="dismiss-reason">
        {pending.ids.length > 1
          ? `${pending.ids.length.toLocaleString("ko-KR")}건을 '문제 아님'으로 검토해제합니다.`
          : "'문제 아님'으로 검토해제합니다."}{" "}
        사유 (선택)
      </label>
      <input
        id="dismiss-reason"
        className="input"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder="예: 원래 비워 두는 컬럼"
        autoFocus
      />
      <div className="dismiss-form-actions">
        <button type="submit" className="btn primary small" disabled={dismiss.isPending}>
          {dismiss.isPending ? "처리 중…" : "검토해제"}
        </button>
        <button type="button" className="btn ghost small" onClick={() => setPending(null)}>
          취소
        </button>
      </div>
    </form>
  );

  return (
    <aside className="issue-panel" aria-label="정합성 의심 항목">
      <div className="issue-head">
        {focus && focused && (
          <div className="focus-banner">
            <span>
              <strong>{focus.label}</strong> 의 의심 사유{" "}
              <strong>{focused.filter((i) => !i.dismissed).length.toLocaleString("ko-KR")}건</strong>
              {focused.some((i) => i.dismissed) && (
                <span className="muted"> (검토해제 {focused.filter((i) => i.dismissed).length}건 포함 표시)</span>
              )}
            </span>
            <button className="btn ghost small-btn" onClick={onClearFocus}>
              전체 보기
              <Icon name="close" />
            </button>
          </div>
        )}
        {!focus && (
          <>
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
                  onClick={() => setDismissed(filtered.map((i) => i.id), !showDismissed, "bulk")}
                  title="현재 필터에 보이는 항목 전체에 적용"
                >
                  {showDismissed
                    ? "보이는 항목 모두 해제 취소"
                    : `보이는 ${filtered.length.toLocaleString("ko-KR")}건 모두 검토해제`}
                </button>
              )}
            </div>
          </>
        )}
        {pending?.at === "bulk" && dismissForm}
        {dismiss.error && (
          <p className="error-text small" role="alert">
            {dismiss.error.message}
          </p>
        )}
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
      {focus && focused?.length === 0 && <p className="empty">이 셀에는 의심 항목이 없습니다.</p>}
      {!focus && data?.run && active.length === 0 && !showDismissed && (
        <p className="empty ok-text">확인이 필요한 항목이 없습니다.</p>
      )}

      <ul className="issue-list">
        {filtered.slice(0, limit).map((i) => (
          <li key={i.id} className={`issue-row ${i.dismissed ? "dismissed" : ""}`}>
            <button className={`issue-item sev-border-${i.severity}`} onClick={() => onSelect(i)}>
              <div className="issue-meta">
                <span className={`dot dot-${i.severity}`} aria-hidden="true" />
                <span className="sr-only">{SEVERITY_LABEL[i.severity]}</span>
                <span className="code">{i.rule_code}</span>
                <span className="rule-title">{ruleTitle.get(i.rule_code)}</span>
                <span className="loc">{location(i)}</span>
              </div>
              <div className="issue-msg">{i.message}</div>
              {i.value !== null && i.value !== "" && <code className="issue-value">{i.value}</code>}
              {i.dismissed && i.dismissal_reason && (
                <div className="dismiss-reason">해제 사유: {i.dismissal_reason}</div>
              )}
            </button>
            <div className="issue-actions">
              {onStartEdit && i.row_index !== null && !i.dismissed && (
                <button
                  className="btn ghost small"
                  onClick={() => onStartEdit(i)}
                  aria-label={`${location(i)}부터 수정`}
                >
                  <Icon name="edit" />
                  여기서부터 수정
                </button>
              )}
              <label className="dismiss-check" title="담당자가 확인한 결과 문제가 아니면 체크">
                <input
                  type="checkbox"
                  checked={i.dismissed}
                  disabled={dismiss.isPending}
                  aria-label={`${i.rule_code} ${location(i)} 검토해제`}
                  onChange={(e) => setDismissed([i.id], e.target.checked, i.id)}
                />
                검토해제
              </label>
            </div>
            {pending?.at === i.id && dismissForm}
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
  if (i.row_index !== null && i.column_name) return `${displayRow(i.row_index)}행 · ${i.column_name}`;
  if (i.row_index !== null) return `${displayRow(i.row_index)}행`;
  if (i.column_name) return `컬럼 · ${i.column_name}`;
  return "파일 전체";
}
