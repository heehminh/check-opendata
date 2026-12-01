import type { JobKind, JobStatus, ReviewStatus, Severity } from "@/api/types";

export const STATUS_LABEL: Record<ReviewStatus, string> = {
  pending: "미검토",
  reviewed: "검토완료",
  stale: "재검토필요",
  unavailable: "원본확인필요",
  failed: "수집오류",
  unsupported: "검토대상 아님",
};

export const STATUS_HINT: Record<ReviewStatus, string> = {
  pending: "아직 한 번도 검토하지 않은 데이터",
  reviewed: "검토를 마친 데이터 (포털 수정일 기준)",
  stale: "검토 후 포털 수정일이 갱신되어 다시 검토해야 하는 데이터",
  unavailable: "목록 표기와 달리 포털에 CSV 파일이 없거나(외부 링크) 다른 형식인 데이터",
  failed: "일시적인 수집/검증 오류. 다음 작업에서 다시 시도합니다",
  unsupported: "CSV 가 아닌 데이터 (현재 검토 대상 아님)",
};

export const STATUS_ORDER: ReviewStatus[] = ["pending", "stale", "reviewed", "unavailable", "failed", "unsupported"];

export const SEVERITY_LABEL: Record<Severity, string> = {
  error: "오류",
  warning: "경고",
  info: "참고",
};

export const SEVERITY_RANK: Record<Severity, number> = { error: 0, warning: 1, info: 2 };

export const JOB_KIND_LABEL: Record<JobKind, string> = {
  full: "전체 실행",
  sync: "목록 동기화",
  review: "검토 실행",
  revalidate: "전체 재검증",
  refresh: "전체 재수집",
};

export const JOB_STATUS_LABEL: Record<JobStatus, string> = {
  queued: "대기",
  running: "실행 중",
  success: "완료",
  failed: "실패",
};

export const COLUMN_TYPE_LABEL: Record<string, string> = {
  number: "숫자",
  date: "날짜",
  datetime: "일시",
  year_month: "연월",
  time: "시각",
  text: "문자",
};
