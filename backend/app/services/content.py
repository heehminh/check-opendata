"""버전의 파일 내용을 어디서 가져올지 정하는 곳.

settings.store_files 가 켜져 있으면 저장소의 파일을 읽고, 꺼져 있으면 아무 파일도 쓰지 않고
표를 메모리에만 둔다.

- 메모리에 있으면 그대로 사용
- 저장소에 파일이 있으면 읽기
- 포털 원본: 다시 받아서 검토 당시와 같은 내용(sha256)인지 확인. 다르면 보여 주지 않는다
- 수정본: 포털에서 받을 수 없으므로, 메모리에 없으면 알 수 없다
"""

import hashlib
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

from app.db.models import VersionKind
from app.parsing import parse_file
from app.parsing.table import Table
from app.storage import FileStorage


class FileContentUnavailable(Exception):
    """버전의 파일 내용을 보여 줄 수 없음. status 는 API 응답 코드."""

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class _Entry:
    table: Table
    size: int
    pinned: bool  # 다시 받을 수 없는 내용(수정본)은 밀어내지 않는다


class TableCache:
    """sha256 → Table. 다시 받을 수 있는 항목은 원본 크기 합이 한도를 넘으면 오래된 것부터 버린다."""

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        self._entries: OrderedDict[str, _Entry] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, sha256: str) -> Table | None:
        with self._lock:
            entry = self._entries.get(sha256)
            if entry is None:
                return None
            self._entries.move_to_end(sha256)
            return entry.table

    def put(self, sha256: str, table: Table, size: int, *, pinned: bool = False) -> None:
        with self._lock:
            old = self._entries.pop(sha256, None)
            self._entries[sha256] = _Entry(table, size, pinned or (old is not None and old.pinned))
            self._evict(keep=sha256)

    def _evict(self, keep: str) -> None:
        used = sum(e.size for e in self._entries.values() if not e.pinned)
        for key in [k for k, e in self._entries.items() if not e.pinned and k != keep]:
            if used <= self.max_bytes:
                return
            used -= self._entries.pop(key).size

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


def resolve_table(
    *,
    sha256: str,
    kind: str,
    storage_key: str,
    ext: str,
    storage: FileStorage,
    cache: TableCache,
    store_files: bool,
    fetch: Callable[[], bytes],
) -> Table:
    """버전의 파일을 Table 로. fetch 는 포털에서 원본을 다시 받는 함수(원본 버전에서만 호출)."""
    table = cache.get(sha256)
    if table is not None:
        return table

    try:
        content = storage.get(storage_key)
    except FileNotFoundError:
        content = _recover(sha256=sha256, kind=kind, store_files=store_files, fetch=fetch)
        if store_files:  # 저장하는 설정인데 파일이 없었으면(DB 만 복원 등) 다시 채운다
            storage.put(content, f".{ext}")

    table = parse_file(ext, content)
    cache.put(sha256, table, len(content))
    return table


def _recover(*, sha256: str, kind: str, store_files: bool, fetch: Callable[[], bytes]) -> bytes:
    if kind != VersionKind.ORIGINAL:
        reason = (
            "수정본 파일이 저장소에 없습니다."
            if store_files
            else "파일을 보관하지 않는 설정이라, 서버를 다시 시작하면 수정본 내용은 남지 않습니다."
        )
        raise FileContentUnavailable(reason, status=410)
    try:
        content = fetch()
    except Exception as exc:
        raise FileContentUnavailable(f"포털에서 파일을 다시 받지 못했습니다: {exc}", status=502) from exc
    if hashlib.sha256(content).hexdigest() != sha256:
        raise FileContentUnavailable(
            "포털 파일이 바뀌었거나 이전 버전이라 이 버전의 내용은 볼 수 없습니다. "
            "'포털에서 다시 받아 검토'를 실행해 주세요.",
            status=409,
        )
    return content
