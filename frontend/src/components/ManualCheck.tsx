import { useManualCheck } from "@/api/hooks";
import type { DatasetListItem } from "@/api/types";
import { formatDateTime } from "@/lib/format";

/**
 * 수작업 검토 체크박스. 목록(체크박스만)과 데이터 화면(문구 포함)에서 같이 쓴다.
 * 체크 후 포털 파일이 수정됐으면 체크를 풀어 보여주고 '다시 확인'으로 안내한다.
 */
export function ManualCheck({ dataset: d, withLabel = false }: { dataset: DatasetListItem; withLabel?: boolean }) {
  const mutation = useManualCheck();
  const outdated = !!d.manual_checked_at && !d.manual_check_current;
  const title = d.manual_checked_at
    ? `${formatDateTime(d.manual_checked_at)} 확인${outdated ? " · 이후 포털 파일이 수정되어 다시 확인 필요" : ""}`
    : "직접 확인했으면 체크";
  return (
    <label className={withLabel ? "manual-check labeled" : "manual-check"} title={title}>
      <input
        type="checkbox"
        checked={d.manual_check_current}
        disabled={mutation.isPending}
        onChange={(e) => mutation.mutate({ id: d.id, checked: e.target.checked })}
        aria-label={`${d.title} 수작업 검토`}
      />
      {withLabel && (
        <span>
          수작업 검토
          {d.manual_check_current && d.manual_checked_at && (
            <span className="muted small"> · {formatDateTime(d.manual_checked_at)}</span>
          )}
        </span>
      )}
      {outdated && <span className="sev-text-warning small">다시 확인</span>}
    </label>
  );
}
