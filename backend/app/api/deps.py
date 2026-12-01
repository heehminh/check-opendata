from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.models import Dataset, DatasetVersion
from app.db.session import get_db

DB = Annotated[Session, Depends(get_db)]


def get_dataset_or_404(db: Session, dataset_id: int) -> Dataset:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(404, "데이터셋을 찾을 수 없습니다")
    return ds


def get_version_or_404(db: Session, version_id: int) -> DatasetVersion:
    v = db.get(DatasetVersion, version_id)
    if v is None:
        raise HTTPException(404, "버전을 찾을 수 없습니다")
    return v
