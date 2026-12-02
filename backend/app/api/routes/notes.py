"""담당자 메모. 데이터셋 화면에서 파일/행/셀에 남기고, 메모 화면에서 한꺼번에 본다."""

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import DB, get_dataset_or_404, get_version_or_404
from app.api.schemas import NoteCreate, NoteLocation, NoteOut, NoteUpdate
from app.db.models import Dataset, Note

router = APIRouter(prefix="/notes", tags=["notes"])
dataset_router = APIRouter(prefix="/datasets/{dataset_id}/notes", tags=["notes"])


def _get_note_or_404(db: Session, note_id: int) -> Note:
    note = db.get(Note, note_id)
    if note is None:
        raise HTTPException(404, "메모를 찾을 수 없습니다")
    return note


def _check_location(db: Session, dataset_id: int, loc: NoteLocation) -> None:
    if loc.version_id is not None and get_version_or_404(db, loc.version_id).dataset_id != dataset_id:
        raise HTTPException(400, "이 데이터셋의 버전이 아닙니다")
    if loc.row_index is not None and loc.version_id is None:
        raise HTTPException(400, "행/셀 메모에는 버전이 필요합니다")
    if loc.column_index is not None and loc.row_index is None:
        raise HTTPException(400, "셀 메모에는 행이 필요합니다")


@router.get("", response_model=list[NoteOut])
def list_notes(db: DB, q: str | None = None, limit: int = Query(500, ge=1, le=2000)) -> list[Note]:
    """전체 메모 (최근 작성 순)."""
    stmt = select(Note).join(Dataset).options(selectinload(Note.dataset))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Note.body.ilike(like), Dataset.title.ilike(like), Note.column_name.ilike(like)))
    return list(db.scalars(stmt.order_by(Note.id.desc()).limit(limit)))


@router.patch("/{note_id}", response_model=NoteOut)
def update_note(db: DB, note_id: int, body: NoteUpdate) -> Note:
    note = _get_note_or_404(db, note_id)
    note.body = body.body
    if body.location is not None:
        _check_location(db, note.dataset_id, body.location)
        for field, value in body.location.model_dump().items():
            setattr(note, field, value)
    db.commit()
    db.refresh(note)
    return note


@router.delete("/{note_id}", status_code=204)
def delete_note(db: DB, note_id: int) -> None:
    db.delete(_get_note_or_404(db, note_id))
    db.commit()


@dataset_router.get("", response_model=list[NoteOut])
def list_dataset_notes(db: DB, dataset_id: int) -> list[Note]:
    get_dataset_or_404(db, dataset_id)
    stmt = select(Note).where(Note.dataset_id == dataset_id).options(selectinload(Note.dataset))
    return list(db.scalars(stmt.order_by(Note.id.desc())))


@dataset_router.post("", response_model=NoteOut, status_code=201)
def create_note(db: DB, dataset_id: int, body: NoteCreate) -> Note:
    get_dataset_or_404(db, dataset_id)
    _check_location(db, dataset_id, body)
    note = Note(dataset_id=dataset_id, **body.model_dump())
    db.add(note)
    db.commit()
    db.refresh(note)
    return note
