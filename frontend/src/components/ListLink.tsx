import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

import { listHref } from "@/lib/navMemory";

/** 목록으로 가는 링크. 마지막으로 보던 정렬·필터·페이지 그대로 돌아간다 */
export function ListLink({ children, className }: { children: ReactNode; className?: string }) {
  useLocation(); // 화면 이동마다 다시 그려 최신 목록 상태를 반영
  return (
    <Link to={listHref()} className={className}>
      {children}
    </Link>
  );
}
