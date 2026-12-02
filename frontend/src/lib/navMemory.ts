/**
 * 목록 ↔ 데이터 화면을 오갈 때의 편의 기능 (이 브라우저에만 저장).
 * - 마지막으로 연 데이터: 목록에서 그 행을 표시
 * - 목록 스크롤 위치: 필터·페이지(주소의 쿼리)별로 기억했다가 돌아오면 복원
 * 저장소를 못 쓰는 환경(사생활 보호 모드 등)에서는 조용히 기능만 빠진다.
 */
import { useEffect, useLayoutEffect, useRef } from "react";

const LAST_VIEWED_KEY = "lastViewedDataset";
const LIST_SEARCH_KEY = "listSearch";
const SCROLL_KEY_PREFIX = "listScroll:";

export function rememberViewed(datasetId: number) {
  try {
    localStorage.setItem(LAST_VIEWED_KEY, String(datasetId));
  } catch {
    /* 저장 불가 */
  }
}

/** 목록의 정렬·필터·페이지(주소 쿼리)를 기억. 데이터 화면의 '← 목록'이 같은 상태로 돌아가기 위함 */
export function rememberListSearch(search: string) {
  try {
    sessionStorage.setItem(LIST_SEARCH_KEY, search);
  } catch {
    /* 저장 불가 */
  }
}

export function listHref(): string {
  try {
    return `/${sessionStorage.getItem(LIST_SEARCH_KEY) ?? ""}`;
  } catch {
    return "/";
  }
}

export function lastViewed(): number | null {
  try {
    const v = Number(localStorage.getItem(LAST_VIEWED_KEY));
    return Number.isFinite(v) && v > 0 ? v : null;
  } catch {
    return null;
  }
}

/**
 * 창 스크롤 위치를 key 별로 기억하고, ready 가 처음 true 가 될 때(목록이 그려진 뒤) 복원한다.
 * 떠날 때(언마운트) 마지막 위치를 저장한다.
 */
export function useScrollMemory(key: string, ready: boolean) {
  const storageKey = SCROLL_KEY_PREFIX + key;
  const lastY = useRef(0);
  const restored = useRef(false);

  useEffect(() => {
    const onScroll = () => {
      lastY.current = window.scrollY;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      try {
        sessionStorage.setItem(storageKey, String(lastY.current));
      } catch {
        /* 저장 불가 */
      }
    };
  }, [storageKey]);

  // 필터·페이지가 바뀌면(같은 화면 안에서 key 변경) 그 key 의 위치를 다시 복원 대상으로
  useEffect(() => {
    restored.current = false;
  }, [storageKey]);

  useLayoutEffect(() => {
    if (!ready || restored.current) return;
    restored.current = true;
    let y = 0;
    try {
      y = Number(sessionStorage.getItem(storageKey)) || 0;
    } catch {
      /* 저장 불가 */
    }
    if (y > 0) window.scrollTo(0, y);
    lastY.current = y;
  }, [ready, storageKey]);
}
