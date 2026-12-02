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
