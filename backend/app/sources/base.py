"""데이터 출처(기관) 추상화.

새 기관을 추가하려면 DataSource 를 구현하고 registry 에 등록하면 된다.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class DatasetListing:
    """목록에서 얻은 데이터셋 메타."""

    external_id: str
    title: str
    ext: str | None
    list_type: str | None
    category: str | None
    page_url: str | None
    created_on: date | None
    updated_on: date | None
    extra: dict[str, Any] = field(default_factory=dict)


class SourceFileUnavailable(Exception):
    """포털에서 검토할 파일을 받을 수 없는 '데이터 자체의 문제' (일시적 오류와 구분).

    예: 목록에는 CSV 로 표기되어 있으나 실제로는 외부 웹페이지 링크로만 제공됨
    """


@dataclass(frozen=True)
class DownloadedFile:
    file_name: str
    content: bytes
    remote_updated_at: datetime | None
    portal_meta: dict[str, Any]


class DataSource(Protocol):
    name: str

    def list_datasets(self) -> list[DatasetListing]: ...

    def download(self, listing_external_id: str) -> DownloadedFile: ...

    def close(self) -> None: ...
