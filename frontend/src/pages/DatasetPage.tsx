import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";

import {
  useDataset,
  useDatasetNotes,
  useDiff,
  useIssues,
  useReviewDataset,
  useRevalidate,
  useSaveEdits,
  useTable,
  useUpload,
} from "@/api/hooks";
import { api, TABLE_CHUNK } from "@/api/client";
import type { DatasetDetail, Issue, Note, PortalColumnDef, Version } from "@/api/types";
import { IssueCounts, StatusBadge } from "@/components/Badges";
import { Icon } from "@/components/Icon";
import { ListLink } from "@/components/ListLink";
import { ManualCheck } from "@/components/ManualCheck";
import { DataGrid, type DataGridHandle } from "@/features/grid/DataGrid";
import { buildStops, EditNavigator } from "@/features/edit/EditNavigator";
import { autoFixSuggestion, buildIssueIndex, cellKey } from "@/features/issues/issueIndex";
import { type CellFocus, IssuePanel } from "@/features/issues/IssuePanel";
import { type NoteTarget, NotesCard } from "@/features/notes/NotesCard";
import { listTables, sameTable } from "@/features/tables/tableOptions";
import { displayRow, formatBytes, formatDate, formatDateTime, formatNumber } from "@/lib/format";
import { rememberViewed } from "@/lib/navMemory";

/** 화면을 벗어나지 않고 파일 내려받기 */
function downloadFile(url: string) {
  const link = document.createElement("a");
  link.href = url;
  link.download = "";
  document.body.appendChild(link);
  link.click();
  link.remove();
}

/** active 가 ms 이상 이어지면 true. 오래 걸리는 로딩에만 추가 안내를 보여 주기 위함 */
function useAfter(active: boolean, ms: number) {
  const [late, setLate] = useState(false);
  useEffect(() => {
    if (!active) {
      setLate(false);
      return;
    }
    const t = setTimeout(() => setLate(true), ms);
    return () => clearTimeout(t);
  }, [active, ms]);
  return late;
}

export function DatasetPage() {
  const id = Number(useParams().id);
  const { data: dataset, error } = useDataset(id);
  // 목록에서 '최근 본 데이터'로 표시하기 위해 기억. 목록의 스크롤 위치를 이어받지 않도록 맨 위에서 시작
  useEffect(() => {
    rememberViewed(id);
    window.scrollTo(0, 0);
  }, [id]);
  if (error)
    return (
      <div className="page">
        <p className="error-text" role="alert">
          {error.message}
        </p>
      </div>
    );
  if (!dataset) return <div className="page"><p className="muted">불러오는 중…</p></div>;
  return <DatasetView dataset={dataset} />;
}

function DatasetView({ dataset }: { dataset: DatasetDetail }) {
  const [params, setParams] = useSearchParams();
  // 저장·업로드·재검증 결과를 낭독기에 알리는 영역 (버전이 바뀌면 VersionWorkspace 가 새로 만들어지므로 여기 둔다)
  const [announcement, setAnnouncement] = useState("");
  const versionId =
    Number(params.get("v")) || dataset.current_version_ids[0] || dataset.current_version_id || dataset.versions[0]?.id;
  const version = dataset.versions.find((v) => v.id === versionId);
  const selectVersion = (vid: number) => setParams({ v: String(vid) }, { replace: true });

  return (
    <div className="page dataset-page">
      <div className="sr-only" role="status" aria-live="polite">
        {announcement}
      </div>
      <DatasetHeader dataset={dataset} />
      {dataset.versions.length === 0 ? (
        <section className="card">
          <p className="empty">아직 내려받은 파일이 없습니다. '포털에서 다시 받아 검토'를 눌러 주세요.</p>
          <ReviewButton datasetId={dataset.id} onAnnounce={setAnnouncement} />
        </section>
      ) : (
        version && (
          <VersionWorkspace
            key={version.id}
            dataset={dataset}
            version={version}
            onSelectVersion={selectVersion}
            onAnnounce={setAnnouncement}
          />
        )
      )}
    </div>
  );
}

function DatasetHeader({ dataset }: { dataset: DatasetDetail }) {
  const detail = dataset.portal_meta.detail ?? {};
  return (
    <section className="card dataset-header">
      <div className="crumbs">
        <ListLink>← 목록</ListLink>
      </div>
      <div className="dataset-title">
        <h1>{dataset.title}</h1>
        <StatusBadge status={dataset.review_status} />
        {dataset.portal_meta.delisted && <span className="badge status-failed">목록에서 사라짐</span>}
        <ManualCheck dataset={dataset} withLabel />
      </div>
      <dl className="meta-grid">
        <Meta label="포털 수정일" value={formatDate(dataset.portal_updated_on)} />
        <Meta label="최근 검토일" value={formatDateTime(dataset.last_reviewed_at)} />
        <Meta label="검토 기준 수정일" value={formatDate(dataset.reviewed_portal_updated_on)} />
        <Meta label="분류" value={dataset.category ?? "—"} />
        <Meta label="업데이트 주기" value={String(detail["업데이트 주기"] ?? "") || "—"} />
        <Meta label="포털 표기 행 수" value={String(detail["전체 행"] ?? "") || "—"} />
        <Meta
          label="원본"
          value={
            dataset.page_url ? (
              <a href={dataset.page_url} target="_blank" rel="noreferrer">
                공공데이터포털 {dataset.external_id} ↗
              </a>
            ) : (
              dataset.external_id
            )
          }
        />
      </dl>
      {dataset.last_error && (
        <p className="error-text">
          {dataset.review_status === "unavailable" ? "원본 확인 필요: " : "최근 오류: "}
          {dataset.last_error}
        </p>
      )}
      <ColumnDefinitions columns={detail.columns} />
    </section>
  );
}

/** 포털 '데이터 항목(컬럼) 정보' — 정의된 데이터타입·최대길이·표현방식이 C001~C004 검증의 기준 */
function ColumnDefinitions({ columns }: { columns?: PortalColumnDef[] }) {
  if (!columns) return <p className="muted small">포털 컬럼 정의: 아직 수집하지 않았습니다 ('전체 재수집' 또는 '포털에서 다시 받아 검토').</p>;
  if (columns.length === 0) return <p className="muted small">포털 컬럼 정의: 포털에 게시된 정의가 없습니다.</p>;
  return (
    <details className="column-defs">
      <summary>포털 컬럼 정의 {columns.length}개 (데이터타입·최대길이·표현방식 검증 기준)</summary>
      <div className="table-wrap">
        <table className="table compact">
          <thead>
            <tr>
              <th>항목명</th>
              <th>데이터타입</th>
              <th>최대길이</th>
              <th>표현방식</th>
              <th>단위</th>
              <th>설명</th>
            </tr>
          </thead>
          <tbody>
            {columns.map((c, i) => (
              <tr key={`${c.name}-${i}`}>
                <td>{c.name}</td>
                <td>{c.data_type || "—"}</td>
                <td>{c.max_length || "—"}</td>
                <td>{c.format || "—"}</td>
                <td>{c.unit || "—"}</td>
                <td className="wrap">{c.description || ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function Meta({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

function ReviewButton({ datasetId, onAnnounce }: { datasetId: number; onAnnounce?: (message: string) => void }) {
  const review = useReviewDataset(datasetId);
  return (
    <>
      <button
        className="btn"
        disabled={review.isPending}
        onClick={() =>
          review.mutate(undefined, { onSuccess: () => onAnnounce?.("포털에서 다시 받아 검토를 마쳤습니다.") })
        }
      >
        {review.isPending ? "내려받는 중…" : "포털에서 다시 받아 검토"}
      </button>
      {review.error && (
        <span className="error-text small" role="alert">
          {review.error.message}
        </span>
      )}
    </>
  );
}

function versionLabel(v: Version, dataset: DatasetDetail) {
  const base = v.kind === "original" ? "포털 원본" : "수정본";
  const current = dataset.current_version_ids.includes(v.id) ? " (최신 원본)" : "";
  return `#${v.id} ${base}${current} · ${formatDateTime(v.created_at)}`;
}

function VersionWorkspace({
  dataset,
  version,
  onSelectVersion,
  onAnnounce,
}: {
  dataset: DatasetDetail;
  version: Version;
  onSelectVersion: (id: number) => void;
  onAnnounce: (message: string) => void;
}) {
  const [params, setParams] = useSearchParams();
  // 메모 화면 등에서 ?row=&col= 로 이동해 온 경우 처음 그릴 때 그 셀로 스크롤
  const [initialFocus] = useState(() => {
    const row = params.get("row");
    if (row === null) return null;
    const col = params.get("col");
    return { row: Number(row), col: col === null ? null : Number(col) };
  });
  // 행이 TABLE_CHUNK 보다 많은 파일은 구간으로 나눠 받는다. offset = 지금 보고 있는 구간의 첫 행
  const [offset, setOffset] = useState(() => (initialFocus ? chunkStart(initialFocus.row) : 0));
  // 구간을 바꾼 뒤 새 표를 처음 그릴 때 스크롤할 위치
  const [gridFocus, setGridFocus] = useState(initialFocus);
  const { data: table, isLoading: tableLoading, error: tableError } = useTable(version.id, offset);
  const slowLoad = useAfter(tableLoading, 1500);
  const { data: issuesData } = useIssues(version.id);
  const [showDiff, setShowDiff] = useState(version.kind === "revision");
  const { data: diff } = useDiff(version.id, showDiff && version.parent_id !== null);

  const [editMode, setEditMode] = useState(false);
  const [onlyIssues, setOnlyIssues] = useState(false);
  const [pendingEdits, setPendingEdits] = useState<Map<string, string>>(new Map());
  const [deletedRows, setDeletedRows] = useState<Set<number>>(new Set());
  const [note, setNote] = useState("");
  // 수정 모드에서 하나씩 들르는 의심 항목의 현재 위치, 참고 항목 포함 여부
  const [navPos, setNavPos] = useState(0);
  const [navInfo, setNavInfo] = useState(false);
  // 다른 행 구간의 항목부터 수정하려고 구간을 바꾸는 중이면 그 위치 (새 구간이 그려지면 수정 시작)
  const [pendingStart, setPendingStart] = useState<{ row: number; col: number | null } | null>(null);
  // 다른 이유로 구간이 바뀌면(구간 선택, 셀 이동) 기다리던 시작 위치는 버린다 — 나중에 그 구간을 열 때 갑자기 수정 시작 방지
  useEffect(() => {
    setPendingStart((p) => (p && chunkStart(p.row) !== offset ? null : p));
  }, [offset]);
  // 확실한 수정을 미리 채워 둔 구간의 offset (수정 모드에서 구간마다 한 번씩)
  const prefilledOffset = useRef<number | null>(null);
  // 내비게이터 입력 창으로 포커스를 옮길 때만 올린다 (표에서 셀을 고른 경우엔 포커스를 빼앗지 않음)
  const [navFocus, setNavFocus] = useState(0);
  const [gridKey, setGridKey] = useState(0);
  const [cellFocus, setCellFocus] = useState<CellFocus | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [noteTarget, setNoteTarget] = useState<NoteTarget | null>(null);
  // 오른쪽 패널 탭. 메모 화면에서 위치를 눌러 들어오면 메모 탭부터
  const [sideTab, setSideTab] = useState<"issues" | "notes">(initialFocus ? "notes" : "issues");
  const { data: notes } = useDatasetNotes(dataset.id);
  const [csvEncoding, setCsvEncoding] = useState<"original" | "utf-8" | "cp949">("original");
  const gridRef = useRef<DataGridHandle>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const revalidate = useRevalidate(dataset.id);
  const save = useSaveEdits(dataset.id);
  const upload = useUpload(dataset.id);

  const index = useMemo(() => buildIssueIndex(issuesData?.issues ?? []), [issuesData]);
  /** 받아 둔 구간의 행 범위 [시작, 끝) */
  const rowRange = useMemo<[number, number]>(
    () => (table ? [table.offset, table.offset + table.rows.length] : [0, 0]),
    [table],
  );
  const stops = useMemo(
    () => buildStops(issuesData?.issues ?? [], table?.header ?? [], rowRange, navInfo),
    [issuesData, table, rowRange, navInfo],
  );
  const outsideCount = useMemo(() => {
    if (!table || table.total <= table.rows.length) return 0;
    const all = buildStops(issuesData?.issues ?? [], table.header, [0, Number.MAX_SAFE_INTEGER], navInfo);
    return all.length - stops.length;
  }, [issuesData, table, navInfo, stops]);

  /** 포털 컬럼 정의 규칙(C…)의 컬럼 단위 이슈 = 데이터가 아니라 정의·표기 형식을 고쳐야 하는 경우 */
  const definitionIssues = useMemo(
    () =>
      (issuesData?.issues ?? []).filter(
        (i) => i.rule_code.startsWith("C") && i.row_index === null && i.column_index !== null && !i.dismissed,
      ),
    [issuesData],
  );
  const changedCells = useMemo(
    () => (showDiff && diff ? new Set(diff.changes.map((c) => cellKey(c.row, c.col))) : undefined),
    [diff, showDiff],
  );

  // 이 버전에 남긴 메모 위치 (그리드에 표시)
  const { notedCells, notedRows } = useMemo(() => {
    const cells = new Set<string>();
    const rows = new Set<number>();
    for (const n of notes ?? []) {
      if (n.version_id !== version.id || n.row_index === null) continue;
      if (n.column_index === null) rows.add(n.row_index);
      else cells.add(cellKey(n.row_index, n.column_index));
    }
    return { notedCells: cells, notedRows: rows };
  }, [notes, version.id]);

  /** 셀로 이동. 다른 구간의 행이면 그 구간을 받아 온 뒤 이동 */
  const focusCell = (row: number | null, col: number | null) => {
    setNotice(null);
    if (row === null || chunkStart(row) === offset) {
      gridRef.current?.focusCell(row, col);
      return;
    }
    if (dirty > 0) {
      setNotice("수정 중인 내용을 저장하거나 취소한 뒤 다른 행 구간으로 이동할 수 있습니다.");
      return;
    }
    setGridFocus({ row, col });
    setOffset(chunkStart(row));
  };

  const goToNote = (n: Note) => {
    if (n.version_id === null) return; // 버전이 지워졌거나 파일 전체 메모
    if (n.version_id !== version.id) {
      const next: Record<string, string> = { v: String(n.version_id) };
      if (n.row_index !== null) next.row = String(n.row_index);
      if (n.column_index !== null) next.col = String(n.column_index);
      setParams(next, { replace: true });
      return;
    }
    if (n.row_index !== null) focusCell(n.row_index, n.column_index);
  };

  /** 셀 클릭: 메모 위치로 잡고, 의심 항목(검토해제 포함)이 있으면 이슈 패널을 그 셀의 사유 목록으로 전환 */
  const selectCell = useCallback(
    (row: number, col: number | null) => {
      setNoteTarget({
        row,
        col,
        columnName: col === null ? null : (table?.header[col] ?? null),
        value: col === null ? null : (table?.rows[row - (table?.offset ?? 0)]?.[col] ?? ""),
      });
      const hasIssues = issuesData?.issues.some(
        (i) => i.row_index === row && (i.column_index === null || col === null || i.column_index === col),
      );
      if (!hasIssues) return;
      if (editMode) {
        // 수정 중 표에서 셀을 고르면 하나씩 고치기 위치도 그 셀로
        const pos = stops.findIndex((s) => s.row === row && (s.col === col || (col === null && s.col === null)));
        if (pos >= 0) setNavPos(pos);
      }
      const colName = col === null ? null : (table?.header[col] ?? `${col + 1}번째 열`);
      setCellFocus({ row, col, label: colName ? `${displayRow(row)}행 · ${colName}` : `${displayRow(row)}행` });
    },
    [issuesData, table, editMode, stops],
  );

  const onEdit = useCallback(
    (row: number, col: number, value: string) => {
      const original = table?.rows[row - (table?.offset ?? 0)]?.[col] ?? "";
      setPendingEdits((prev) => {
        const next = new Map(prev);
        if (value === original) next.delete(cellKey(row, col));
        else next.set(cellKey(row, col), value);
        return next;
      });
    },
    [table],
  );

  const originalValue = useCallback(
    (row: number, col: number) => table?.rows[row - (table?.offset ?? 0)]?.[col] ?? "",
    [table],
  );
  const currentValue = (row: number, col: number) => pendingEdits.get(cellKey(row, col)) ?? originalValue(row, col);

  /** 여러 셀 값을 한 번에 바꾼다 (변경 목록은 한 번만 복사해 갱신하고, 표는 한 번의 트랜잭션으로) */
  const applyEdits = (edits: { row: number; col: number; value: string }[]) => {
    if (!edits.length) return;
    setPendingEdits((prev) => {
      const next = new Map(prev);
      for (const e of edits) {
        if (e.value === originalValue(e.row, e.col)) next.delete(cellKey(e.row, e.col));
        else next.set(cellKey(e.row, e.col), e.value);
      }
      return next;
    });
    gridRef.current?.setValues(edits);
  };

  /** 표의 셀 값을 바꾼다 (표와 변경 목록을 함께 갱신) */
  const setCellValue = (row: number, col: number, value: string) => applyEdits([{ row, col, value }]);

  const moveNav = (pos: number) => {
    setNavPos(pos);
    setNavFocus((k) => k + 1);
    const s = stops[pos];
    if (s) gridRef.current?.revealCell(s.row, s.col);
  };

  /** from 위치(또는 그 뒤 첫 의심 항목)의 순번. 참고 항목만 있는 곳에서 시작하면 참고 항목도 들르게 한다 */
  const startPosition = (from: { row: number; col: number | null } | null) => {
    if (!from) return { pos: 0, include: navInfo, list: stops };
    const here = (issuesData?.issues ?? []).filter(
      (i) => !i.dismissed && i.row_index === from.row && (from.col === null || i.column_index === from.col),
    );
    const onlyInfo = here.length > 0 && here.every((i) => i.severity === "info" && i.suggestion === null);
    const include = navInfo || onlyInfo;
    const list = include === navInfo ? stops : buildStops(issuesData?.issues ?? [], table?.header ?? [], rowRange, include);
    const pos = list.findIndex(
      (s) => s.row > from.row || (s.row === from.row && (s.col ?? -1) >= (from.col ?? -1)),
    );
    return { pos: pos < 0 ? 0 : pos, include, list };
  };

  /**
   * '화면에서 수정': 확실히 고칠 수 있는 셀(공백·줄바꿈·제어문자·천단위 쉼표)만 제안 값으로 미리 바꿔 두고 의심 항목으로 이동.
   * 그 밖의 제안(표기 통일, 주소 오타 추정, 결측 → 빈칸 등)은 '제안 값 넣기'로 하나씩 확인한 뒤에만 적용한다.
   * from 을 주면 그 위치부터 (다른 행 구간이면 구간을 받아 온 뒤 시작). 이미 수정 중이면 위치만 옮긴다
   */
  const startEditing = (from: { row: number; col: number | null } | null = null) => {
    if (from && chunkStart(from.row) !== offset) {
      if (dirty > 0) {
        setNotice("수정 중인 내용을 저장하거나 취소한 뒤 다른 행 구간의 항목부터 수정할 수 있습니다.");
        return;
      }
      setPendingStart(from);
      setGridFocus(from);
      setOffset(chunkStart(from.row));
      return;
    }
    const { pos, include, list } = startPosition(from);
    setNavInfo(include);
    setNavPos(pos);
    setNavFocus((k) => k + 1);
    if (list[pos]) gridRef.current?.revealCell(list[pos].row, list[pos].col);
    setEditMode(true);
    prefillChunk();
  };

  /**
   * 지금 구간에서 확실히 고칠 수 있는 셀을 제안 값으로 미리 바꿔 둔다. 구간마다 한 번만
   * (수정 모드에서 다른 구간으로 옮겨 와도 그 구간에 적용되도록 — 어느 경로로 들어왔든 같은 동작)
   */
  const prefillChunk = () => {
    // 이슈를 아직 못 받았으면 채울 게 없다고 기록하지 않는다 (받은 뒤 다시 시도할 수 있게)
    if (!table || !issuesData || prefilledOffset.current === offset) return;
    prefilledOffset.current = offset;
    const edits: { row: number; col: number; value: string }[] = [];
    for (const [key, issues] of index.byCell) {
      const [row, col] = key.split(":").map(Number);
      if (row < rowRange[0] || row >= rowRange[1]) continue;
      const value = autoFixSuggestion(issues);
      if (value !== null && value !== originalValue(row, col)) edits.push({ row, col, value });
    }
    applyEdits(edits);
    setNotice(
      edits.length
        ? `공백·줄바꿈·제어문자·천단위 쉼표처럼 확실히 고칠 수 있는 ${formatNumber(edits.length)}칸을 미리 바꿔 ` +
            "두었습니다 (초록 표시). 아래에서 '다음'을 눌러 하나씩 확인하고, 다른 제안은 '제안 값 넣기'로 적용하세요."
        : "미리 고쳐 둘 칸은 없습니다. 아래에서 '다음'을 눌러 의심 항목을 하나씩 확인하세요.",
    );
  };

  /** 구간을 바꿔 새 표가 그려진 뒤: 기다리던 위치부터 수정 시작 */
  const onGridRendered = () => {
    if (pendingStart && pendingStart.row >= rowRange[0] && pendingStart.row < rowRange[1]) {
      const from = pendingStart;
      setPendingStart(null);
      startEditing(from);
    } else if (editMode) {
      prefillChunk(); // 수정 모드에서 구간 선택으로 옮겨 온 경우
    }
  };

  /** 표에서 고른 셀 (의심 항목이 있는 곳만 '여기서부터 수정'의 시작점으로) */
  const selectedStart =
    noteTarget && index.rowsWithIssues.has(noteTarget.row) ? { row: noteTarget.row, col: noteTarget.col } : null;

  const resetEdits = () => {
    setPendingEdits(new Map());
    setDeletedRows(new Set());
    setNote("");
    setNotice(null);
    prefilledOffset.current = null; // 다시 수정을 시작하면 미리 채우기도 다시
    setGridKey((k) => k + 1); // 그리드 값을 원래대로 되돌림
  };

  const toggleDeleted = (row: number) =>
    setDeletedRows((prev) => {
      const next = new Set(prev);
      if (next.has(row)) next.delete(row);
      else next.add(row);
      return next;
    });

  const markDeleted = () => {
    const rows = gridRef.current?.selectedRows() ?? [];
    setDeletedRows((prev) => {
      const next = new Set(prev);
      rows.forEach((r) => (next.has(r) ? next.delete(r) : next.add(r)));
      return next;
    });
  };

  const submit = () => {
    const edits = [...pendingEdits.entries()].map(([k, value]) => {
      const [row, col] = k.split(":").map(Number);
      return { row, col, value };
    });
    save.mutate(
      { vid: version.id, body: { edits, delete_rows: [...deletedRows], note: note || null } },
      {
        onSuccess: (v) => {
          resetEdits();
          setEditMode(false);
          // 서버가 파일을 보관하지 않으면 수정본은 서버를 끄면 사라지므로 바로 내려받는다
          if (v.content_kept === false) downloadFile(api.exportCsvUrl(v.id, csvEncoding));
          onSelectVersion(v.id);
          onAnnounce(
            `수정본 #${v.id}을 저장하고 다시 검증했습니다.${v.content_kept === false ? " 파일이 내려받아졌습니다." : ""}`,
          );
        },
      },
    );
  };

  const onUpload = (file: File | undefined) => {
    if (!file) return;
    upload.mutate(
      { vid: version.id, file },
      {
        onSuccess: (v) => {
          onSelectVersion(v.id);
          onAnnounce(`업로드한 파일로 수정본 #${v.id}을 만들고 검증했습니다.`);
        },
      },
    );
    if (fileInput.current) fileInput.current.value = "";
  };

  const dirty = pendingEdits.size + deletedRows.size;
  // ZIP 처럼 표가 여러 개면 표를 먼저 고르고, 버전 목록은 그 표의 버전만
  const tables = useMemo(() => listTables(dataset), [dataset]);
  const tableVersions = useMemo(
    () => dataset.versions.filter((v) => sameTable(v, version)),
    [dataset.versions, version],
  );
  const run = issuesData?.run ?? null;

  // 오른쪽 패널 탭: 방향키·Home·End 로 이동 (ARIA tabs 패턴)
  const SIDE_TABS = ["issues", "notes"] as const;
  const onTabKey = (e: React.KeyboardEvent) => {
    const i = SIDE_TABS.indexOf(sideTab);
    let next = i;
    if (e.key === "ArrowRight") next = (i + 1) % SIDE_TABS.length;
    else if (e.key === "ArrowLeft") next = (i + SIDE_TABS.length - 1) % SIDE_TABS.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = SIDE_TABS.length - 1;
    else return;
    e.preventDefault();
    setSideTab(SIDE_TABS[next]);
    document.getElementById(`side-tab-${SIDE_TABS[next]}`)?.focus();
  };

  return (
    <>
      <section className="card version-bar">
        <div className="version-row">
          {tables.length > 1 && (
            <label className="field">
              <span>표 ({tables.length}개)</span>
              <select
                className="input"
                value={version.member_path ?? ""}
                onChange={(e) => {
                  const t = tables.find((x) => x.member === e.target.value);
                  if (t) onSelectVersion(t.versionId);
                }}
                disabled={dirty > 0}
              >
                {tables.map((t) => (
                  <option key={t.member} value={t.member}>
                    {t.label}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="field">
            <span>버전</span>
            <select
              className="input"
              value={version.id}
              onChange={(e) => onSelectVersion(Number(e.target.value))}
              disabled={dirty > 0}
            >
              {tableVersions.map((v) => (
                <option key={v.id} value={v.id}>
                  {versionLabel(v, dataset)}
                </option>
              ))}
            </select>
          </label>
          <div className="version-facts">
            <span>{version.table_name}</span>
            {version.member_path && version.kind === "original" && (
              <span className="muted">{version.file_name} 안의 표</span>
            )}
            <span className="muted">
              {formatNumber(version.row_count)}행 × {version.column_count}열 · {version.encoding.toUpperCase()} ·{" "}
              {formatBytes(version.size_bytes)}
            </span>
            {version.note && <span className="muted">메모: {version.note}</span>}
          </div>
          <div className="version-run">
            <IssueCounts run={run} />
            <span className="muted small">검증 {formatDateTime(run?.finished_at)}</span>
          </div>
        </div>

        <div className="actions">
          {!editMode ? (
            <>
              <button
                className="btn primary"
                onClick={() => startEditing(selectedStart)}
                disabled={!table || !issuesData} // 이슈를 받기 전에 시작하면 미리 채우기·들를 곳이 비어 버림
                title={selectedStart ? "표에서 고른 셀부터 의심 항목을 하나씩 고칩니다" : undefined}
              >
                <Icon name="edit" />
                화면에서 수정{selectedStart && ` (${displayRow(selectedStart.row)}행부터)`}
              </button>
              <a className="btn" href={api.exportXlsxUrl(version.id)}>
                <Icon name="download" />
                엑셀로 받기 (의심 셀 표시)
              </a>
              <button className="btn" disabled={upload.isPending} onClick={() => fileInput.current?.click()}>
                {upload.isPending ? (
                  "업로드 중…"
                ) : (
                  <>
                    <Icon name="upload" />
                    수정한 엑셀/CSV 올리기
                  </>
                )}
              </button>
              <input
                ref={fileInput}
                type="file"
                accept=".xlsx,.csv"
                hidden
                onChange={(e) => onUpload(e.target.files?.[0])}
              />
              <span className="split-btn">
                <a className="btn" href={api.exportCsvUrl(version.id, csvEncoding)}>
                  <Icon name="download" />
                  CSV
                </a>
                <select
                  className="input"
                  value={csvEncoding}
                  onChange={(e) => setCsvEncoding(e.target.value as typeof csvEncoding)}
                  aria-label="CSV 인코딩"
                >
                  <option value="original">원본 인코딩</option>
                  <option value="utf-8">UTF-8</option>
                  <option value="cp949">CP949</option>
                </select>
              </span>
              <span className="spacer" />
              <button
                className="btn ghost"
                disabled={revalidate.isPending}
                onClick={() =>
                  revalidate.mutate(version.id, { onSuccess: () => onAnnounce("현재 규칙으로 다시 검증했습니다.") })
                }
              >
                {revalidate.isPending ? (
                  "검증 중…"
                ) : (
                  <>
                    <Icon name="refresh" />
                    다시 검증
                  </>
                )}
              </button>
              <ReviewButton datasetId={dataset.id} onAnnounce={onAnnounce} />
            </>
          ) : (
            <>
              <span className="edit-hint">
                셀을 더블클릭해 수정 · 행 체크 후 삭제 표시 · Ctrl+Z 되돌리기 · 변경 {dirty}건
              </span>
              <button className="btn" onClick={markDeleted}>
                선택 행 삭제/복원
              </button>
              <input
                className="input note"
                aria-label="수정 메모"
                placeholder="수정 메모 (선택)"
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
              <button className="btn primary" disabled={dirty === 0 || save.isPending} onClick={submit}>
                {save.isPending ? "저장 중…" : "수정본으로 저장 + 재검증"}
              </button>
              <button
                className="btn ghost"
                onClick={() => {
                  resetEdits();
                  setEditMode(false);
                }}
              >
                취소
              </button>
            </>
          )}
        </div>
        {(save.error || upload.error || revalidate.error) && (
          <p className="error-text" role="alert">
            {(save.error ?? upload.error ?? revalidate.error)?.message}
          </p>
        )}
        {editMode && table && (
          <EditNavigator
            stops={stops}
            position={Math.min(navPos, Math.max(stops.length - 1, 0))}
            onMove={moveNav}
            focusRequest={navFocus}
            includeInfo={navInfo}
            onIncludeInfo={(v) => {
              setNavInfo(v);
              setNavPos(0);
            }}
            outsideCount={outsideCount}
            original={originalValue}
            current={currentValue}
            deleted={(row) => deletedRows.has(row)}
            onSetValue={setCellValue}
            onToggleDelete={toggleDeleted}
          />
        )}
        {notice && (
          <p className="notice" role="status">
            {notice}
            <button className="btn ghost small" onClick={() => setNotice(null)}>
              닫기
            </button>
          </p>
        )}
        <div className="view-options">
          <label className="check">
            <input type="checkbox" checked={onlyIssues} onChange={(e) => setOnlyIssues(e.target.checked)} />
            의심 행만 보기 ({formatNumber(index.rowsWithIssues.size)}행)
          </label>
          {version.parent_id !== null && (
            <label className="check">
              <input type="checkbox" checked={showDiff} onChange={(e) => setShowDiff(e.target.checked)} />
              이전 버전 대비 변경 셀 표시 {diff ? `(${formatNumber(diff.changes.length)}칸)` : ""}
            </label>
          )}
          <span className="legend">
            <i className="sw sw-error">
              <i className="dot dot-error" />
            </i>
            오류{" "}
            <i className="sw sw-warning">
              <i className="dot dot-warning" />
            </i>
            경고{" "}
            <i className="sw sw-info">
              <i className="dot dot-info" />
            </i>
            참고
            <i className="sw sw-edited" />수정 중 <i className="sw sw-changed" />변경됨 <i className="sw sw-noted" />메모
          </span>
        </div>
      </section>

      {index.fileLevel.length > 0 && (
        <section className="file-alerts">
          {index.fileLevel.map((i) => (
            <div key={i.id} className={`alert sev-border-${i.severity}`}>
              <strong>[{i.rule_code}]</strong> {i.message}
            </div>
          ))}
        </section>
      )}

      {definitionIssues.length > 0 && (
        <section className="file-alerts spec-fixes">
          <h3>
            컬럼 정의·형식 수정 필요 <span className="muted small">{definitionIssues.length}개 컬럼</span>
          </h3>
          <p className="muted small">
            데이터가 아니라 포털 정의(또는 파일 전체의 표기 형식)를 고쳐야 하는 경우라 셀마다 표시하지 않고
            컬럼별로 한 건씩 모았습니다. 펼치면 판단 근거와 수정 제안을 볼 수 있어요.
          </p>
          {definitionIssues.map((i) => {
            // 메시지 앞의 '[컬럼 정의 수정 필요]' 같은 꼬리표는 제목으로, 나머지(판단 근거·수정 제안)는 접어 둔다
            const m = /^\[([^\]]+)\]\s*/.exec(i.message);
            const tag = m ? m[1] : "컬럼 정의 수정 필요";
            const reason = m ? i.message.slice(m[0].length) : i.message;
            return (
              <details key={i.id} className={`alert spec-fix sev-border-${i.severity}`}>
                <summary>
                  <strong>[{i.rule_code}]</strong> {i.column_name} · {tag}
                </summary>
                <p className="spec-fix-reason">{reason}</p>
                <button className="btn small" onClick={() => gridRef.current?.focusCell(null, i.column_index)}>
                  표에서 이 컬럼으로 이동
                </button>
              </details>
            );
          })}
        </section>
      )}

      <section className="workspace">
        <div className="card grid-card">
          {tableLoading && (
            <p className="muted" role="status">
              표를 불러오는 중…
              {slowLoad &&
                version.content_kept === false &&
                " 파일을 보관하지 않는 설정이라, 처음 여는 큰 파일은 포털에서 다시 받아 오느라 10~20초 걸릴 수 있어요."}
            </p>
          )}
          {tableError && (
            <p className="error-text" role="alert">
              {tableError.message}
            </p>
          )}
          {table && (
            <>
              {table.total > TABLE_CHUNK && (
                <RangeBar
                  total={table.total}
                  offset={offset}
                  issueRows={index.rowsWithIssues}
                  disabled={dirty > 0}
                  onChange={(o) => {
                    setGridFocus(null);
                    setOffset(o);
                  }}
                />
              )}
              <DataGrid
                key={`${gridKey}-${offset}`}
                ref={gridRef}
                table={table}
                index={index}
                editable={editMode}
                onlyIssues={onlyIssues}
                pendingEdits={pendingEdits}
                deletedRows={deletedRows}
                changedCells={changedCells}
                onEdit={onEdit}
                onCellSelect={selectCell}
                notedCells={notedCells}
                notedRows={notedRows}
                initialFocus={gridFocus}
                onDataRendered={onGridRendered}
                activeCell={editMode ? (stops[Math.min(navPos, stops.length - 1)] ?? null) : null}
              />
            </>
          )}
        </div>
        <div className="side-panel">
          <div className="side-tabs" role="tablist" aria-label="오른쪽 패널" onKeyDown={onTabKey}>
            <button
              role="tab"
              id="side-tab-issues"
              aria-controls="side-panel-issues"
              tabIndex={sideTab === "issues" ? 0 : -1}
              aria-selected={sideTab === "issues"}
              className={sideTab === "issues" ? "on" : ""}
              onClick={() => setSideTab("issues")}
            >
              정합성 의심 항목
            </button>
            <button
              role="tab"
              id="side-tab-notes"
              aria-controls="side-panel-notes"
              tabIndex={sideTab === "notes" ? 0 : -1}
              aria-selected={sideTab === "notes"}
              className={sideTab === "notes" ? "on" : ""}
              onClick={() => setSideTab("notes")}
            >
              메모 {notes && notes.length > 0 && <span className="tab-count">{notes.length}</span>}
            </button>
          </div>
          {/* 두 패널을 모두 두고 숨김으로 전환: 탭을 오가도 필터·입력 중인 메모가 유지된다 */}
          <div
            role="tabpanel"
            id="side-panel-issues"
            aria-labelledby="side-tab-issues"
            className="side-tabpanel"
            hidden={sideTab !== "issues"}
          >
            <IssuePanel
              datasetId={dataset.id}
              data={issuesData}
              onSelect={(i: Issue) => focusCell(i.row_index, i.column_index)}
              onStartEdit={(i: Issue) => i.row_index !== null && startEditing({ row: i.row_index, col: i.column_index })}
              focus={cellFocus}
              onClearFocus={() => setCellFocus(null)}
            />
          </div>
          <div
            role="tabpanel"
            id="side-panel-notes"
            aria-labelledby="side-tab-notes"
            className="side-tabpanel"
            hidden={sideTab !== "notes"}
          >
            <NotesCard
              datasetId={dataset.id}
              versionId={version.id}
              target={noteTarget}
              onClearTarget={() => setNoteTarget(null)}
              onGo={goToNote}
            />
          </div>
        </div>
      </section>
    </>
  );
}

const chunkStart = (row: number) => Math.floor(row / TABLE_CHUNK) * TABLE_CHUNK;

/** 행이 아주 많은 파일: 보고 있는 행 구간 선택 (구간마다 의심 행 수 표시) */
function RangeBar({
  total,
  offset,
  issueRows,
  disabled,
  onChange,
}: {
  total: number;
  offset: number;
  issueRows: Set<number>;
  disabled: boolean;
  onChange: (offset: number) => void;
}) {
  const ranges = useMemo(() => {
    const out: { start: number; end: number; issues: number }[] = [];
    for (let start = 0; start < total; start += TABLE_CHUNK) out.push({ start, end: Math.min(start + TABLE_CHUNK, total), issues: 0 });
    for (const r of issueRows) {
      const range = out[Math.floor(r / TABLE_CHUNK)];
      if (range) range.issues += 1;
    }
    return out;
  }, [total, issueRows]);
  return (
    <div className="range-bar">
      <label className="field">
        <span>행 구간</span>
        <select
          className="input"
          value={offset}
          disabled={disabled}
          title={disabled ? "수정 중에는 구간을 바꿀 수 없습니다" : undefined}
          onChange={(e) => onChange(Number(e.target.value))}
        >
          {ranges.map((r) => (
            <option key={r.start} value={r.start}>
              {formatNumber(displayRow(r.start))} ~ {formatNumber(displayRow(r.end - 1))}행 · 의심 {formatNumber(r.issues)}행
            </option>
          ))}
        </select>
      </label>
      <span className="muted small">
        전체 {formatNumber(total)}행이라 {formatNumber(TABLE_CHUNK)}행씩 나눠 보여줍니다. 의심 항목·메모를 누르면 해당 구간으로 이동합니다.
      </span>
    </div>
  );
}
