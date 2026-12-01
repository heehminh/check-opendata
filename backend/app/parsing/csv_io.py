"""CSV 읽기/쓰기. 인코딩(UTF-8/CP949 등)과 구분자를 자동 판별한다."""

import csv
import io

from charset_normalizer import from_bytes

from app.parsing.table import Table

_CANDIDATE_ENCODINGS = ("utf-8-sig", "cp949")
_CANDIDATE_DELIMITERS = ",\t;|"


def decode_bytes(data: bytes) -> tuple[str, str, bool]:
    """(텍스트, 인코딩, 대체문자 사용 여부)"""
    for enc in _CANDIDATE_ENCODINGS:
        try:
            return data.decode(enc), ("utf-8" if enc == "utf-8-sig" else enc), False
        except UnicodeDecodeError:
            continue
    best = from_bytes(data).best()
    if best is not None and best.encoding:
        try:
            return data.decode(best.encoding), best.encoding, False
        except (UnicodeDecodeError, LookupError):
            pass
    return data.decode("cp949", errors="replace"), "cp949", True


def _detect_delimiter(text: str) -> str:
    sample = text[:8192]
    try:
        return csv.Sniffer().sniff(sample, delimiters=_CANDIDATE_DELIMITERS).delimiter
    except csv.Error:
        return ","


def read_csv(data: bytes) -> Table:
    text, encoding, had_errors = decode_bytes(data)
    delimiter = _detect_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    all_rows = list(reader)
    # 파일 끝의 완전히 빈 줄은 제거 (중간 빈 줄은 검증 대상이므로 유지)
    while all_rows and not any(cell.strip() for cell in all_rows[-1]):
        all_rows.pop()
    if not all_rows:
        return Table(header=[], rows=[], encoding=encoding, delimiter=delimiter, decode_errors=had_errors)
    header, *rows = all_rows
    return Table(header=header, rows=rows, encoding=encoding, delimiter=delimiter, decode_errors=had_errors)


def write_csv(table: Table, encoding: str | None = None) -> bytes:
    """Table → CSV 바이트. encoding 미지정 시 원본 인코딩 사용.

    CP949 로 표현할 수 없는 문자가 있으면 UnicodeEncodeError 가 발생한다.
    """
    enc = encoding or table.encoding
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, delimiter=table.delimiter, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(table.header)
    writer.writerows(table.rows)
    text = buf.getvalue()
    if enc.lower().replace("-", "") == "utf8":
        return text.encode("utf-8-sig")  # 엑셀에서 한글이 깨지지 않도록 BOM 포함
    return text.encode(enc)
