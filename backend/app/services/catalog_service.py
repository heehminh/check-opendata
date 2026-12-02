"""목록 동기화 + 변경 감지.

- 새 데이터셋: 검토 대상 확장자면 PENDING(미검토), 아니면 UNSUPPORTED
- 검토완료/원본확인필요 데이터셋의 포털 수정일이 마지막 검토 기준일보다 새로우면 STALE(재검토필요)
"""

import logging
from dataclasses import asdict, dataclass
from pathlib import PurePath

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import Dataset, ReviewStatus
from app.sources.base import DatasetListing, DataSource

log = logging.getLogger(__name__)


@dataclass
class SyncStats:
    total: int = 0
    created: int = 0
    updated: int = 0
    became_stale: int = 0
    delisted: int = 0

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


def is_target(ext: str | None) -> bool:
    return (ext or "").lower() in get_settings().target_extensions


def _actual_ext(ds: Dataset) -> str | None:
    """내려받아 확인한 실제 파일 형식 (최신 포털 원본 기준). 아직 받은 적 없으면 None."""
    version = ds.current_version
    return PurePath(version.file_name).suffix.lstrip(".").lower() if version else None


def sync_catalog(db: Session, source: DataSource) -> SyncStats:
    listings = source.list_datasets()
    stats = SyncStats(total=len(listings))
    existing = {d.external_id: d for d in db.scalars(select(Dataset).where(Dataset.source == source.name))}

    for listing in listings:
        ds = existing.pop(listing.external_id, None)
        if ds is None:
            db.add(_new_dataset(source.name, listing))
            stats.created += 1
            continue
        if _apply_listing(ds, listing):
            stats.updated += 1
        if _mark_stale_if_changed(ds):
            stats.became_stale += 1

    # 목록에서 사라진 데이터셋은 삭제하지 않고 표시만 한다 (검토 이력 보존)
    for ds in existing.values():
        if not ds.portal_meta.get("delisted"):
            ds.portal_meta = {**ds.portal_meta, "delisted": True}
            stats.delisted += 1

    db.flush()
    log.info("목록 동기화 완료: %s", stats)
    return stats


def _new_dataset(source: str, listing: DatasetListing) -> Dataset:
    ds = Dataset(source=source, external_id=listing.external_id, portal_meta={})
    _apply_listing(ds, listing)
    ds.review_status = ReviewStatus.PENDING if is_target(listing.ext) else ReviewStatus.UNSUPPORTED
    return ds


def _apply_listing(ds: Dataset, listing: DatasetListing) -> bool:
    """목록 메타를 반영. 값이 바뀌었으면 True."""
    new_values = {
        "title": listing.title,
        "ext": listing.ext,
        "list_type": listing.list_type,
        "category": listing.category,
        "page_url": listing.page_url,
        "portal_created_on": listing.created_on,
        "portal_updated_on": listing.updated_on,
    }
    changed = False
    for key, value in new_values.items():
        if getattr(ds, key, None) != value:
            setattr(ds, key, value)
            changed = True
    meta = {**(ds.portal_meta or {}), "listing": listing.extra}
    meta.pop("delisted", None)
    if meta != ds.portal_meta:
        ds.portal_meta = meta
    # 확장자가 바뀌어 검토 대상 여부가 달라진 경우.
    # 목록 표기는 검토 대상이 아니어도 실제로 받아 본 파일이 검토 대상 형식이면 계속 검토한다 (분류 오류)
    target = is_target(listing.ext) or (ds.id is not None and is_target(_actual_ext(ds)))
    if ds.review_status == ReviewStatus.UNSUPPORTED and target:
        ds.review_status = ReviewStatus.PENDING
    elif ds.review_status is not None and ds.review_status != ReviewStatus.UNSUPPORTED and not target:
        ds.review_status = ReviewStatus.UNSUPPORTED
    return changed


def _mark_stale_if_changed(ds: Dataset) -> bool:
    if ds.review_status not in (ReviewStatus.REVIEWED, ReviewStatus.UNAVAILABLE):
        return False
    if ds.portal_updated_on and (
        ds.reviewed_portal_updated_on is None or ds.portal_updated_on > ds.reviewed_portal_updated_on
    ):
        ds.review_status = ReviewStatus.STALE
        return True
    return False
