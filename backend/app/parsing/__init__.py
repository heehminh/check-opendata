"""파일 형식별 파서. 새 형식은 read_<format>(bytes, encoding) -> Table 을 추가하고 PARSERS 에 등록한다.

ZIP 은 표 하나가 아니라 여러 표를 담는 묶음이므로 여기에 없다 (app/parsing/archive.py).
"""

from collections.abc import Callable

from app.parsing.csv_io import read_csv
from app.parsing.dbf import read_dbf
from app.parsing.table import Table

# encoding: 파일 밖에서 알려 준 인코딩 (dbf 의 .cpg). CSV 는 내용으로 판별하므로 쓰지 않는다
PARSERS: dict[str, Callable[[bytes, str | None], Table]] = {
    "csv": lambda data, encoding: read_csv(data),
    "dbf": read_dbf,
}

ARCHIVE_EXTENSIONS = ("zip",)


def parse_file(ext: str, data: bytes, encoding: str | None = None) -> Table:
    try:
        parser = PARSERS[ext.lower()]
    except KeyError as exc:
        raise ValueError(f"지원하지 않는 형식입니다: {ext}") from exc
    return parser(data, encoding)
