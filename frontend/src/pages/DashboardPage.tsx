import { useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";

import { useDatasets, useSummary } from "@/api/hooks";
import type { DatasetQuery, ReviewStatus } from "@/api/types";
import { IssueCounts, StatusBadge } from "@/components/Badges";
import { Icon } from "@/components/Icon";
import { JobPanel } from "@/components/JobPanel";
import { ManualCheck } from "@/components/ManualCheck";
import { formatDate, formatDateTime, formatNumber } from "@/lib/format";
import { lastViewed, rememberListSearch, useScrollMemory } from "@/lib/navMemory";
import { STATUS_HINT, STATUS_LABEL, STATUS_ORDER } from "@/lib/labels";

const PAGE_SIZE = 50;

export function DashboardPage() {
  const [params, setParams] = useSearchParams();
  const status = (params.get("status") as ReviewStatus | null) ?? undefined;
  const query: DatasetQuery = {
    status: status ? [status] : undefined,
    q: params.get("q") ?? undefined,
    has_errors: params.get("errors") === "1" ? true : undefined,
    manual_checked: params.get("manual") === "0" ? false : undefined,
    sort: (params.get("sort") as DatasetQuery["sort"]) ?? "errors",
    page: Number(params.get("page") ?? 1),
    size: PAGE_SIZE,
  };
  const update = (patch: Record<string, string | undefined>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (!("page" in patch)) next.delete("page");
    setParams(next, { replace: true });
  };

  return (
    <div className="page">
      <h1 className="sr-only">공공데이터 정합성 검토 대시보드</h1>
      <SummaryCards activeStatus={status} onSelect={(s) => update({ status: s === status ? undefined : s })} />
      <JobPanel />
      <DatasetTable query={query} onChange={update} />
    </div>
  );
}

function SummaryCards({
  activeStatus,
  onSelect,
}: {
  activeStatus?: ReviewStatus;
  onSelect: (s: ReviewStatus) => void;
}) {
  const { data } = useSummary();
  const reviewTargets = STATUS_ORDER.filter((s) => s !== "unsupported").reduce(
    (acc, s) => acc + (data?.by_status[s] ?? 0),
    0,
  );
  return (
    <section className="stats">
      <div className="stat stat-total">
        <span className="stat-label">전체 공개 데이터</span>
        <span className="stat-value">{formatNumber(data?.total)}</span>
        <span className="stat-sub">CSV 검토 대상 {formatNumber(reviewTargets)}건</span>
      </div>
      {STATUS_ORDER.filter((s) => s !== "unsupported").map((s) => (
        <button
          key={s}
          className={`stat stat-btn status-card-${s} ${activeStatus === s ? "active" : ""}`}
          title={STATUS_HINT[s]}
          onClick={() => onSelect(s)}
          aria-pressed={activeStatus === s}
        >
          <span className="stat-label">{STATUS_LABEL[s]}</span>
          <span className="stat-value">{formatNumber(data?.by_status[s] ?? 0)}</span>
        </button>
      ))}
      <div className="stat">
        <span className="stat-label">오류가 있는 데이터</span>
        <span className="stat-value sev-text-error">{formatNumber(data?.datasets_with_errors)}</span>
        <span className="stat-sub">
          오류 {formatNumber(data?.issue_totals.error)} · 경고 {formatNumber(data?.issue_totals.warning)}
        </span>
      </div>
    </section>
  );
}

function DatasetTable({
  query,
  onChange,
}: {
  query: DatasetQuery;
  onChange: (patch: Record<string, string | undefined>) => void;
}) {
  const { data, isFetching, error } = useDatasets(query);
  const [search, setSearch] = useState(query.q ?? "");
  // 데이터 화면에서 돌아오면: 마지막으로 연 데이터 행을 표시하고 스크롤 위치를 복원
  const [recentId] = useState(lastViewed);
  const { search: listSearch } = useLocation();
  useScrollMemory(listSearch, !!data);
  useEffect(() => rememberListSearch(listSearch), [listSearch]);
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const page = query.page ?? 1;

  return (
    <section className="card">
      <div className="card-head">
        <h2>
          데이터 목록 <span className="muted small">{data ? `${formatNumber(data.total)}건` : ""}</span>
        </h2>
        <div className="toolbar">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              onChange({ q: search.trim() || undefined });
            }}
          >
            <input
              className="input"
              type="search"
              aria-label="데이터명·분류·ID 검색"
              placeholder="데이터명·분류·ID 검색"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </form>
          <label className="check">
            <input
              type="checkbox"
              checked={!!query.has_errors}
              onChange={(e) => onChange({ errors: e.target.checked ? "1" : undefined })}
            />
            오류 있는 것만
          </label>
          <label className="check">
            <input
              type="checkbox"
              checked={query.manual_checked === false}
              onChange={(e) => onChange({ manual: e.target.checked ? "0" : undefined })}
            />
            수작업 검토 안 한 것만
          </label>
          <select
            className="input"
            value={query.sort}
            onChange={(e) => onChange({ sort: e.target.value })}
            aria-label="정렬"
          >
            <option value="errors">오류 많은 순</option>
            <option value="updated">포털 수정일 순</option>
            <option value="reviewed">최근 검토 순</option>
            <option value="title">이름 순</option>
          </select>
          {query.status && (
            <button className="btn ghost" onClick={() => onChange({ status: undefined })}>
              상태 필터 해제: {STATUS_LABEL[query.status[0]]}
              <Icon name="close" />
            </button>
          )}
        </div>
      </div>
      {error && (
        <p className="error-text" role="alert">
          {error.message}
        </p>
      )}
      <div className={`table-wrap ${isFetching ? "loading" : ""}`}>
        <table className="table">
          <thead>
            <tr>
              <th className="manual-col">수작업 검토</th>
              <th>데이터명</th>
              <th>형식</th>
              <th>상태</th>
              <th>포털 수정일</th>
              <th>최근 검토</th>
              <th>검토 기준 수정일</th>
              <th>이슈 (오류·경고·참고)</th>
            </tr>
          </thead>
          <tbody>
            {data?.items.map((d) => (
              <tr
                key={d.id}
                className={[d.manual_check_current ? "row-manual-checked" : "", d.id === recentId ? "row-recent" : ""]
                  .filter(Boolean)
                  .join(" ") || undefined}
              >
                <td className="manual-col">
                  <ManualCheck dataset={d} />
                </td>
                <td className="title-cell">
                  <Link to={`/datasets/${d.id}`}>{d.title}</Link>
                  {d.id === recentId && <span className="badge recent-badge">최근 본 데이터</span>}
                  <span className="muted small">
                    {d.category} · {d.external_id}
                  </span>
                  {d.last_error && <span className="error-text small">{d.last_error}</span>}
                </td>
                <td>
                  <span className="ext">{d.ext ?? "link"}</span>
                </td>
                <td>
                  <StatusBadge status={d.review_status} />
                </td>
                <td>{formatDate(d.portal_updated_on)}</td>
                <td>{formatDateTime(d.last_reviewed_at)}</td>
                <td>{formatDate(d.reviewed_portal_updated_on)}</td>
                <td>
                  <IssueCounts run={d.issue_counts} />
                </td>
              </tr>
            ))}
            {data && data.items.length === 0 && (
              <tr>
                <td colSpan={8} className="empty">
                  조건에 맞는 데이터가 없습니다.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="pager">
        <button className="btn" disabled={page <= 1} onClick={() => onChange({ page: String(page - 1) })}>
          이전
        </button>
        <span>
          {page} / {pages}
        </span>
        <button className="btn" disabled={page >= pages} onClick={() => onChange({ page: String(page + 1) })}>
          다음
        </button>
      </div>
    </section>
  );
}
