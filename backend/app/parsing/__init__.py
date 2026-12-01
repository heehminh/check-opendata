"""파일 형식별 파서. 새 형식은 read_<format>(bytes) -> Table 을 추가하고 PARSERS 에 등록한다."""

from collections.abc import Callable

from app.parsing.csv_io import read_csv
from app.parsing.table import Table

PARSERS: dict[str, Callable[[bytes], Table]] = {
    "csv": read_csv,
}


def parse_file(ext: str, data: bytes) -> Table:
    try:
        parser = PARSERS[ext.lower()]
    except KeyError as exc:
        raise ValueError(f"지원하지 않는 형식입니다: {ext}") from exc
    return parser(data)
