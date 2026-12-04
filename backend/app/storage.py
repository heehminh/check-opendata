"""파일 저장소. 내용 해시(sha256) 기반 키로 저장해 같은 파일은 한 번만 보관한다.

settings.store_files 가 꺼져 있으면 아무것도 쓰지 않는다 (app/services/content.py 참고).
나중에 S3 등으로 바꾸려면 FileStorage 인터페이스만 구현하면 된다.
"""

import hashlib
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


def storage_key_for(data: bytes, suffix: str) -> tuple[str, str]:
    """내용으로 정해지는 (storage_key, sha256). 저장하지 않아도 계산할 수 있다."""
    digest = hashlib.sha256(data).hexdigest()
    return f"{digest[:2]}/{digest}{suffix}", digest


class FileStorage(Protocol):
    def put(self, data: bytes, suffix: str) -> tuple[str, str]:
        """저장 후 (storage_key, sha256) 반환."""
        ...

    def get(self, key: str) -> bytes:
        """없으면 FileNotFoundError."""
        ...


class LocalFileStorage:
    def __init__(self, root: Path) -> None:
        self.root = root  # 폴더는 처음 저장할 때 만든다 (저장하지 않는 설정에서는 생기지 않음)

    def put(self, data: bytes, suffix: str) -> tuple[str, str]:
        key, digest = storage_key_for(data, suffix)
        path = self.root / key
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
        return key, digest

    def get(self, key: str) -> bytes:
        return (self.root / key).read_bytes()


_storage: FileStorage | None = None


def get_storage() -> FileStorage:
    global _storage
    if _storage is None:
        _storage = LocalFileStorage(get_settings().storage_dir)
    return _storage
