"""파일을 보관하지 않는 설정(store_files=False)과 내용 복구."""

import hashlib
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app import storage as storage_module
from app.core.config import get_settings
from app.db.models import Dataset, DatasetVersion, VersionKind
from app.db.session import get_db
from app.main import app
from app.parsing.csv_io import read_csv
from app.services import version_service
from app.services.content import FileContentUnavailable, TableCache, resolve_table
from app.storage import LocalFileStorage, storage_key_for

CSV = "역명,인원\n서울,10\n".encode()
SHA = hashlib.sha256(CSV).hexdigest()
KEY = storage_key_for(CSV, ".csv")[0]


def _resolve(tmp_path, *, store_files=False, kind=VersionKind.ORIGINAL, cache=None, fetch=None):
    calls: list[int] = []

    def default_fetch() -> bytes:
        calls.append(1)
        return CSV

    storage = LocalFileStorage(tmp_path / "files")
    cache = cache if cache is not None else TableCache(1_000)
    table = resolve_table(
        sha256=SHA, kind=kind, storage_key=KEY, ext="csv", storage=storage, cache=cache,
        store_files=store_files, fetch=fetch or default_fetch,
    )
    return table, calls, cache


def test_original_is_refetched_and_never_written_when_not_storing(tmp_path) -> None:
    table, calls, cache = _resolve(tmp_path)
    assert table.header == ["역명", "인원"] and calls == [1]
    assert not (tmp_path / "files").exists()  # 디스크에 아무것도 만들지 않는다
    _, calls2, _ = _resolve(tmp_path, cache=cache)
    assert calls2 == []  # 두 번째는 메모리에서


def test_store_mode_writes_back_missing_file(tmp_path) -> None:
    _resolve(tmp_path, store_files=True)
    assert (tmp_path / "files" / KEY).read_bytes() == CSV
    _, calls, _ = _resolve(tmp_path, store_files=True)  # 새 캐시여도 저장소에서 읽는다
    assert calls == []


def test_changed_portal_file_is_not_shown_as_old_version(tmp_path) -> None:
    with pytest.raises(FileContentUnavailable) as exc:
        _resolve(tmp_path, fetch=lambda: "역명,인원\n서울,11\n".encode())
    assert exc.value.status == 409 and "포털 파일이 바뀌었" in str(exc.value)


def test_fetch_failure_and_lost_revision(tmp_path) -> None:
    def boom() -> bytes:
        raise RuntimeError("연결 실패")

    with pytest.raises(FileContentUnavailable) as exc:
        _resolve(tmp_path, fetch=boom)
    assert exc.value.status == 502
    with pytest.raises(FileContentUnavailable) as exc:
        _resolve(tmp_path, kind=VersionKind.REVISION)
    assert exc.value.status == 410


def test_cache_evicts_refetchable_but_keeps_revisions() -> None:
    table = read_csv(CSV)
    cache = TableCache(max_bytes=100)
    cache.put("revision", table, 90, pinned=True)
    cache.put("a", table, 60)
    cache.put("b", table, 60)  # 한도 초과 → 오래된 원본 a 를 버림
    assert cache.get("a") is None and cache.get("b") is not None
    cache.put("huge", table, 500)  # 한도보다 커도 방금 넣은 것은 남긴다
    assert cache.get("huge") is not None and cache.get("b") is None
    assert cache.get("revision") is not None


class _FakeDb:
    def add(self, _obj) -> None: ...
    def flush(self) -> None: ...


@pytest.fixture
def no_store(monkeypatch, tmp_path):
    monkeypatch.setenv("STORE_FILES", "false")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "files"))
    get_settings.cache_clear()
    monkeypatch.setattr(storage_module, "_storage", None)
    version_service.table_cache.cache_clear()
    yield tmp_path / "files"
    get_settings.cache_clear()
    version_service.table_cache.cache_clear()


def test_create_version_does_not_write_files_when_not_storing(no_store) -> None:
    dataset = Dataset(id=1)
    for kind in (VersionKind.ORIGINAL, VersionKind.REVISION):
        version = version_service.create_version(
            _FakeDb(), dataset, content=CSV, file_name="역.csv", kind=kind, table=read_csv(CSV),
        )
        assert version.sha256 == SHA and version.storage_key == KEY
    assert not no_store.exists()
    # 수정본은 메모리에 남아 있어 바로 열 수 있다
    assert version_service.table_cache().get(SHA) is not None


def test_api_reports_lost_revision_instead_of_500(no_store) -> None:
    version = DatasetVersion(
        id=7, dataset_id=1, kind=VersionKind.REVISION, sha256=SHA, storage_key=KEY, file_name="x.csv",
        encoding="utf-8", size_bytes=len(CSV), row_count=1, column_count=2, created_at=datetime.now(UTC),
    )

    class Db:
        def get(self, _model, _id):
            return version

    app.dependency_overrides[get_db] = lambda: Db()
    try:
        client = TestClient(app)  # with 블록을 쓰지 않아 스케줄러(lifespan)는 돌지 않는다
        response = client.get("/api/versions/7/table")
        assert response.status_code == 410
        assert "수정본 내용은 남지 않습니다" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()
