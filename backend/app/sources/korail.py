"""한국철도공사 공공데이터 개방 페이지(info.korail.com/info/publicData.do).

목록은 /apis.do JSON API 로 제공되고, 실제 파일은 data.go.kr 에 있다.
"""

from datetime import date
from typing import Any

from app.core.config import Settings
from app.sources.base import DatasetListing, DownloadedFile
from app.sources.datagokr import DataGoKrClient
from app.sources.http import PoliteClient

PAGE_SIZE = 200


class KorailSource:
    name = "korail"

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.korail_base_url.rstrip("/")
        self.http = PoliteClient(settings)
        self.portal = DataGoKrClient(self.http, settings.datagokr_base_url)

    def list_datasets(self) -> list[DatasetListing]:
        listings: dict[str, DatasetListing] = {}
        page = 1
        while True:
            payload = self.http.get(
                f"{self.base_url}/apis.do", params={"page": page, "perPage": PAGE_SIZE}
            ).json()
            items: list[dict[str, Any]] = payload.get("data") or []
            for item in items:
                listing = _to_listing(item)
                listings[listing.external_id] = listing
            match_count = int(payload.get("matchCount") or 0)
            if not items or page * PAGE_SIZE >= match_count:
                break
            page += 1
        return list(listings.values())

    def download(self, listing_external_id: str) -> DownloadedFile:
        return self.portal.fetch_file(listing_external_id)

    def close(self) -> None:
        self.http.close()


def _to_listing(item: dict[str, Any]) -> DatasetListing:
    return DatasetListing(
        external_id=str(item["id"]),
        title=item.get("title") or "",
        ext=(item.get("ext") or None) and str(item["ext"]).lower(),
        list_type=item.get("list_type"),
        category=item.get("new_category_nm") or item.get("category_nm"),
        page_url=item.get("page_url"),
        created_on=_parse_date(item.get("created_at")),
        updated_on=_parse_date(item.get("updated_at")),
        extra={
            k: item.get(k)
            for k in ("register_status", "keywords", "view_cnt", "download_cnt", "ownership_grounds")
        },
    )


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
