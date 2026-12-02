"""메모 입력 검증."""

import pytest
from pydantic import ValidationError

from app.api.schemas import NoteCreate, NoteUpdate


def test_note_body_is_trimmed() -> None:
    assert NoteCreate(body="  확인 필요  ").body == "확인 필요"


@pytest.mark.parametrize("body", ["", "   ", "\n\t"])
def test_blank_note_rejected(body: str) -> None:
    with pytest.raises(ValidationError):
        NoteCreate(body=body)
    with pytest.raises(ValidationError):
        NoteUpdate(body=body)


def test_negative_position_rejected() -> None:
    with pytest.raises(ValidationError):
        NoteCreate(body="x", version_id=1, row_index=-1)


def test_update_location_is_optional() -> None:
    assert NoteUpdate(body="x").location is None
    moved = NoteUpdate(body="x", location={"version_id": 3, "row_index": 5, "column_index": 2})
    assert moved.location is not None and moved.location.row_index == 5
    # 파일 전체로 옮기기: 위치 필드 없이
    assert NoteUpdate(body="x", location={}).location.row_index is None  # type: ignore[union-attr]
