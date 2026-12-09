"""dBASE(.dbf) 읽기. 셰이프파일의 속성 표가 이 형식이다.

- 인코딩: 함께 있는 .cpg 값(호출하는 쪽이 넘김) → 헤더의 언어 드라이버 바이트 → UTF-8/CP949 순서로 시도
- 삭제 표시(*)된 레코드는 건너뛴다
- 값은 앞뒤 공백만 걷어 내고 그대로 둔다. 숫자 칸이 '*' 로 채워진 값(너비 초과·결측)도
  원문 그대로 두어 검증 규칙이 잡게 한다
"""

import struct

from app.parsing.table import Table

# 언어 드라이버 ID → 인코딩 (자주 쓰는 것만)
_LDID_ENCODINGS = {
    0x01: "cp437", 0x02: "cp850", 0x03: "cp1252", 0x57: "cp1252",
    0x79: "cp949",  # Korean (ArcGIS 가 쓰는 값)
    0x4A: "cp949",
}
# .cpg 에 적히는 값 → 파이썬 코덱 이름
_CPG_ALIASES = {"949": "cp949", "ansi 949": "cp949", "euc-kr": "cp949", "ks_c_5601-1987": "cp949",
                "65001": "utf-8", "utf8": "utf-8", "utf-8": "utf-8"}


class DbfError(ValueError):
    pass


def encoding_from_cpg(text: str) -> str | None:
    value = text.strip().lower()
    if not value:
        return None
    return _CPG_ALIASES.get(value, value)


def read_dbf(data: bytes, encoding: str | None = None) -> Table:
    if len(data) < 32:
        raise DbfError("DBF 헤더가 짧습니다")
    record_count, header_len, record_len = struct.unpack("<IHH", data[4:12])
    raw_fields: list[tuple[bytes, int]] = []
    pos = 32
    while pos + 32 <= len(data) and data[pos] != 0x0D:
        desc = data[pos:pos + 32]
        raw_fields.append((desc[:11].split(b"\0", 1)[0], desc[16]))
        pos += 32
    if not raw_fields:
        raise DbfError("DBF 에 필드 정의가 없습니다")

    raw_rows: list[list[bytes]] = []
    pos = header_len
    for _ in range(record_count):
        if pos >= len(data) or data[pos] == 0x1A:  # 파일 끝 표시
            break
        record = data[pos:pos + record_len]
        pos += record_len
        if record[:1] == b"*":  # 삭제된 레코드
            continue
        cells, offset = [], 1
        for _, length in raw_fields:
            cells.append(record[offset:offset + length])
            offset += length
        raw_rows.append(cells)

    enc, had_errors = _pick_encoding(encoding, data[29], [name for name, _ in raw_fields], raw_rows)

    def text(b: bytes) -> str:
        return b.decode(enc, errors="replace").replace("\0", "").strip()

    return Table(
        header=[text(name) for name, _ in raw_fields],
        rows=[[text(c) for c in row] for row in raw_rows],
        encoding=enc,
        delimiter=",",
        decode_errors=had_errors,
    )


def _pick_encoding(hint: str | None, ldid: int, names: list[bytes], rows: list[list[bytes]]) -> tuple[str, bool]:
    sample = b"\x1f".join(names + [c for row in rows[:500] for c in row])
    candidates = [hint, _LDID_ENCODINGS.get(ldid), "utf-8", "cp949"]
    for enc in dict.fromkeys(c for c in candidates if c):
        try:
            sample.decode(enc)
            return enc, False
        except (UnicodeDecodeError, LookupError):
            continue
    return hint or "cp949", True
