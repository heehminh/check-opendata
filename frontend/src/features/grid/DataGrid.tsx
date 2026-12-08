import "ag-grid-community/styles/ag-grid.css";
import "ag-grid-community/styles/ag-theme-quartz.css";

import type {
  CellClassParams,
  CellClickedEvent,
  CellValueChangedEvent,
  ColDef,
  FirstDataRenderedEvent,
  GridApi,
  GridReadyEvent,
  ICellRendererParams,
  IRowNode,
  ITooltipParams,
} from "ag-grid-community";
import { AgGridReact } from "ag-grid-react";
import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef } from "react";

import type { ColumnProfile, Issue, TableData } from "@/api/types";
import { cellKey, describe, type IssueIndex, worstSeverity } from "@/features/issues/issueIndex";
import { displayRow } from "@/lib/format";
import { COLUMN_TYPE_LABEL, SEVERITY_LABEL } from "@/lib/labels";

type RowData = { __i: number } & Record<string, string | number>;

export interface DataGridHandle {
  focusCell: (row: number | null, col: number | null) => void;
  /** 셀이 보이게 스크롤하고 깜빡이기만 한다 (키보드 포커스는 옮기지 않음 — 다른 입력 창에서 계속 입력) */
  revealCell: (row: number, col: number | null) => void;
  /**
   * 표에 보이는 셀 값만 바꾼다 (지금 받아 둔 구간의 행만). 한 번의 트랜잭션으로 처리하고 onEdit 은 부르지 않는다:
   * 변경 목록(pendingEdits)은 부른 쪽이 한 번에 갱신 (셀마다 onEdit → Map 복사가 일어나면 수만 칸에서 O(N²))
   */
  setValues: (edits: { row: number; col: number; value: string }[]) => void;
  selectedRows: () => number[];
}

interface Props {
  table: TableData;
  index: IssueIndex;
  editable: boolean;
  onlyIssues: boolean;
  pendingEdits: Map<string, string>;
  deletedRows: Set<number>;
  changedCells?: Set<string>; // 이전 버전 대비 바뀐 셀 (수정본 비교)
  onEdit: (row: number, col: number, value: string) => void;
  /** 셀 클릭 시 (데이터 행 index, 열 index — 행 번호 열이면 null) */
  onCellSelect?: (row: number, col: number | null) => void;
  /** 메모가 있는 셀 (cellKey) 과 행 (행 전체 메모) */
  notedCells?: Set<string>;
  notedRows?: Set<number>;
  /** 처음 그릴 때 스크롤해 둘 위치 (메모 화면에서 이동해 온 경우) */
  initialFocus?: { row: number; col: number | null } | null;
  /** 수정 모드에서 지금 고치는 곳 (테두리 강조). col 이 null 이면 행 번호 칸 */
  activeCell?: { row: number; col: number | null } | null;
  /** 표를 처음 그린 뒤 (구간을 바꿔 다시 그린 경우 포함) */
  onDataRendered?: () => void;
}

const colId = (c: number) => `c${c}`;

type BadgeCellProps = ICellRendererParams<RowData> & { issuesOf: (row: number) => Issue[] | undefined };

/**
 * 셀 값 + 가장 심각한 사유의 모양(○ 오류 / △ 경고 / ◇ 참고, 색과 무관하게 구분) + (사유가 2건 이상이면) 개수 배지.
 * React 가 텍스트를 이스케이프하므로 신뢰할 수 없는 값도 안전
 */
function BadgeCell({ value, data, issuesOf }: BadgeCellProps) {
  const issues = data ? issuesOf(data.__i) : undefined;
  const count = issues?.length ?? 0;
  const sev = worstSeverity(issues);
  return (
    <span className="cell-content">
      {sev && (
        <>
          <span className={`dot dot-${sev}`} aria-hidden="true" />
          <span className="sr-only">{SEVERITY_LABEL[sev]} </span>
        </>
      )}
      <span className="cell-text">{value == null ? "" : String(value)}</span>
      {count > 1 && (
        <span className="cell-badge" title={`의심 사유 ${count}건`}>
          {count}
        </span>
      )}
    </span>
  );
}

export const DataGrid = forwardRef<DataGridHandle, Props>(function DataGrid(
  {
    table,
    index,
    editable,
    onlyIssues,
    pendingEdits,
    deletedRows,
    changedCells,
    onEdit,
    onCellSelect,
    notedCells,
    notedRows,
    initialFocus,
    activeCell,
    onDataRendered,
  },
  ref,
) {
  const apiRef = useRef<GridApi<RowData> | null>(null);

  // 행이 헤더보다 긴 경우(열 개수 불일치)도 보이도록 가장 긴 행 기준으로 열을 만든다
  const width = useMemo(
    () => table.rows.reduce((w, r) => Math.max(w, r.length), table.header.length),
    [table],
  );

  const rowData = useMemo<RowData[]>(
    () =>
      table.rows.map((r, i) => {
        const obj: RowData = { __i: table.offset + i };
        for (let c = 0; c < width; c++) obj[colId(c)] = r[c] ?? "";
        return obj;
      }),
    [table, width],
  );

  // 셀 스타일/툴팁 계산에 필요한 최신 상태는 ref 로 전달 (columnDefs 를 매번 다시 만들지 않기 위함)
  const state = useRef({ index, pendingEdits, deletedRows, changedCells, notedCells, notedRows, activeCell });
  state.current = { index, pendingEdits, deletedRows, changedCells, notedCells, notedRows, activeCell };

  const columnDefs = useMemo<ColDef<RowData>[]>(() => {
    const profiles = new Map<number, ColumnProfile>(table.columns.map((p) => [p.index, p]));
    const rowNumber: ColDef<RowData> = {
      headerName: "행",
      colId: "__row",
      valueGetter: (p) => (p.data ? displayRow(p.data.__i) : ""),
      pinned: "left",
      width: 84,
      editable: false,
      sortable: false,
      checkboxSelection: editable,
      headerCheckboxSelection: false,
      cellClass: (p) => {
        const i = p.data?.__i;
        if (i === undefined) return "";
        const classes = ["row-num"];
        const sev = worstSeverity(state.current.index.byRow.get(i));
        if (sev) classes.push(`cell-${sev}`);
        if (state.current.deletedRows.has(i)) classes.push("row-deleted-num");
        if (state.current.notedRows?.has(i)) classes.push("cell-noted");
        const a = state.current.activeCell;
        if (a && a.row === i && a.col === null) classes.push("cell-active");
        return classes.join(" ");
      },
      cellRenderer: BadgeCell,
      cellRendererParams: {
        issuesOf: (row: number) => state.current.index.byRow.get(row),
      },
      tooltipValueGetter: (p) => (p.data ? describe(state.current.index.byRow.get(p.data.__i)) : undefined),
    };

    const cols: ColDef<RowData>[] = [];
    for (let c = 0; c < width; c++) {
      const name = table.header[c] ?? `(헤더 없음 ${c + 1})`;
      const prof = profiles.get(c);
      const colIssues = index.byColumn.get(c);
      const spec = table.specs?.[c];
      const tip = [
        spec ? `포털 정의: ${spec.summary}${spec.description ? `\n${spec.description}` : ""}` : "",
        prof ? `추론 타입: ${COLUMN_TYPE_LABEL[prof.type] ?? prof.type} · 채움 ${(prof.fill_ratio * 100).toFixed(0)}%` : "",
        describe(colIssues) ?? "",
      ]
        .filter(Boolean)
        .join("\n");
      const sev = worstSeverity(colIssues);
      cols.push({
        colId: colId(c),
        field: colId(c),
        headerName: name,
        headerTooltip: tip || undefined,
        headerClass: [
          c >= table.header.length ? "header-extra" : "",
          sev ? `header-${sev}` : "",
          spec?.data_type === "NUMERIC" ? "header-numeric" : "", // 머리글 뒤 '#' 는 CSS 로 (낭독기가 읽지 않게)
        ].join(" "),
        editable: (p) => editable && !!p.data && !state.current.deletedRows.has(p.data.__i),
        cellClass: (p: CellClassParams<RowData>) => cellClasses(p, c),
        cellRenderer: BadgeCell,
        cellRendererParams: {
          issuesOf: (row: number) => state.current.index.byCell.get(cellKey(row, c)),
        },
        tooltipValueGetter: (p: ITooltipParams<RowData>) => {
          if (!p.data) return undefined;
          const s = state.current;
          const issues = s.index.byCell.get(cellKey(p.data.__i, c));
          return describe(issues);
        },
        minWidth: 90,
      });
    }
    return [rowNumber, ...cols];

    function cellClasses(p: CellClassParams<RowData>, c: number): string {
      if (!p.data) return "";
      const s = state.current;
      const i = p.data.__i;
      const key = cellKey(i, c);
      const classes: string[] = [];
      const sev = worstSeverity(s.index.byCell.get(key));
      if (sev) classes.push(`cell-${sev}`);
      if (s.pendingEdits.has(key)) classes.push("cell-edited");
      else if (s.changedCells?.has(key)) classes.push("cell-changed");
      if (s.deletedRows.has(i)) classes.push("row-deleted");
      if (c >= table.header.length) classes.push("cell-extra");
      if (s.notedCells?.has(key)) classes.push("cell-noted");
      if (s.activeCell && s.activeCell.row === i && s.activeCell.col === c) classes.push("cell-active");
      return classes.join(" ");
    }
  }, [table, width, editable, index]);

  // 상태 변경 시 셀 클래스 다시 계산
  useEffect(() => {
    apiRef.current?.refreshCells({ force: true });
  }, [index, pendingEdits, deletedRows, changedCells, notedCells, notedRows, activeCell]);

  useEffect(() => {
    apiRef.current?.onFilterChanged();
  }, [onlyIssues, index]);

  const onlyIssuesRef = useRef(onlyIssues);
  onlyIssuesRef.current = onlyIssues;

  const handle: DataGridHandle = {
    focusCell(row, col) {
      const api = apiRef.current;
      if (!api || row === null) {
        if (api && col !== null) api.ensureColumnVisible(colId(col), "middle");
        return;
      }
      const node = api.getRowNode(String(row));
      if (!node || node.rowIndex === null) return;
      api.ensureNodeVisible(node, "middle");
      const target = col !== null ? colId(col) : "__row";
      api.ensureColumnVisible(target, "middle");
      api.setFocusedCell(node.rowIndex, target);
      api.flashCells({ rowNodes: [node], columns: col !== null ? [target] : undefined });
    },
    revealCell(row, col) {
      const api = apiRef.current;
      const node = api?.getRowNode(String(row));
      if (!api || !node || node.rowIndex === null) return;
      api.ensureNodeVisible(node, "middle");
      const target = col !== null ? colId(col) : "__row";
      api.ensureColumnVisible(target, "middle");
      api.flashCells({ rowNodes: [node], columns: col !== null ? [target] : undefined });
    },
    setValues(edits) {
      const api = apiRef.current;
      if (!api || !edits.length) return;
      const updated = new Map<number, RowData>();
      for (const e of edits) {
        let data = updated.get(e.row);
        if (!data) {
          const node = api.getRowNode(String(e.row));
          if (!node?.data) continue;
          data = { ...node.data };
          updated.set(e.row, data);
        }
        data[colId(e.col)] = e.value;
      }
      if (updated.size) api.applyTransaction({ update: [...updated.values()] });
    },
    selectedRows() {
      return apiRef.current?.getSelectedRows().map((r) => r.__i) ?? [];
    },
  };
  useImperativeHandle(ref, () => handle);

  const initialFocusRef = useRef(initialFocus);
  const onDataRenderedRef = useRef(onDataRendered);
  onDataRenderedRef.current = onDataRendered;
  const onFirstDataRendered = useCallback((_: FirstDataRenderedEvent<RowData>) => {
    const f = initialFocusRef.current;
    if (f) handle.focusCell(f.row, f.col);
    onDataRenderedRef.current?.();
  }, []);

  const onGridReady = useCallback((e: GridReadyEvent<RowData>) => {
    apiRef.current = e.api;
  }, []);

  const onCellValueChanged = useCallback(
    (e: CellValueChangedEvent<RowData>) => {
      const id = e.colDef.colId;
      if (!id || !id.startsWith("c") || !e.data) return;
      onEdit(e.data.__i, Number(id.slice(1)), e.newValue == null ? "" : String(e.newValue));
    },
    [onEdit],
  );

  const onCellClicked = useCallback(
    (e: CellClickedEvent<RowData>) => {
      const id = e.colDef.colId;
      if (!onCellSelect || !e.data || !id) return;
      onCellSelect(e.data.__i, id.startsWith("c") ? Number(id.slice(1)) : null);
    },
    [onCellSelect],
  );

  return (
    <div className="ag-theme-quartz grid">
      <AgGridReact<RowData>
        rowData={rowData}
        columnDefs={columnDefs}
        defaultColDef={{ resizable: true, sortable: true, filter: true, flex: 0, width: 150 }}
        getRowId={(p) => String(p.data.__i)}
        onGridReady={onGridReady}
        onCellValueChanged={onCellValueChanged}
        onCellClicked={onCellClicked}
        onFirstDataRendered={onFirstDataRendered}
        isExternalFilterPresent={() => onlyIssuesRef.current}
        doesExternalFilterPass={(node: IRowNode<RowData>) =>
          !!node.data && state.current.index.rowsWithIssues.has(node.data.__i)
        }
        rowSelection={editable ? "multiple" : undefined}
        suppressRowClickSelection
        tooltipShowDelay={150}
        tooltipInteraction
        enableCellTextSelection={!editable}
        stopEditingWhenCellsLoseFocus
        undoRedoCellEditing
        animateRows={false}
        rowBuffer={20}
      />
    </div>
  );
});
