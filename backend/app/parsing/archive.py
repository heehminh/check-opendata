"""ZIP 안의 표 파일 꺼내기.

포털의 ZIP 은 CSV 여러 개, 셰이프파일 한 벌(dbf + shp/shx/prj/cpg), 코드북 xlsx, 사진 등이 섞여 있다.
표로 검토할 수 있는 파일(TABLE_EXTENSIONS)만 꺼내고 나머지는 이름만 알려 준다.
"""

import io
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from app.parsing.dbf import encoding_from_cpg

TABLE_EXTENSIONS = ("csv", "dbf")
MAX_TOTAL_UNCOMPRESSED = 1024 * 1024 * 1024  # 압축 폭탄 방지 (표 파일 합계)
# 운영체제가 남기는 파일. 사람이 넣은 파일이 아니므로 '검토하지 않은 파일' 목록에도 넣지 않는다
_JUNK_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}


class ArchiveError(ValueError):
    pass


@dataclass
class ArchiveMember:
    path: str  # ZIP 안의 경로 (한글 이름을 바로잡고 NFC 로 정규화한 값)
    ext: str
    content: bytes
    encoding: str | None = None  # dbf: 같은 이름의 .cpg 에 적힌 인코딩


@dataclass
class ArchiveContents:
    tables: list[ArchiveMember] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # 표가 아니라 검토하지 않은 파일


def is_zip(data: bytes) -> bool:
    return data[:4] == b"PK\x03\x04"


def member_name(info: zipfile.ZipInfo) -> str:
    """ZIP 항목 이름. UTF-8 표시가 없으면 파이썬은 CP437 로 읽으므로 원래 바이트로 되돌려 다시 읽는다.

    macOS 에서 만든 ZIP 은 한글이 자모로 풀어진(NFD) UTF-8 이라 NFC 로 모은다.
    """
    name = info.filename
    if not info.flag_bits & 0x800:
        try:
            raw = name.encode("cp437")
        except UnicodeEncodeError:
            raw = None  # 유니코드 경로 확장 필드로 이미 바르게 읽힌 이름
        if raw is not None:
            for enc in ("utf-8", "cp949"):
                try:
                    name = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
    return unicodedata.normalize("NFC", name)


def _is_junk(path: PurePosixPath) -> bool:
    return (
        "__MACOSX" in path.parts
        or path.name.lower() in _JUNK_NAMES
        or path.name.startswith("._")
    )


def read_archive(data: bytes) -> ArchiveContents:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ArchiveError(f"ZIP 파일을 열 수 없습니다: {exc}") from exc

    entries: list[tuple[PurePosixPath, zipfile.ZipInfo]] = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        path = PurePosixPath(member_name(info))
        if not _is_junk(path):
            entries.append((path, info))

    # 셰이프파일의 .cpg (같은 폴더·같은 이름) → dbf 인코딩
    cpg = {
        path.with_suffix("").as_posix().lower(): encoding_from_cpg(zf.read(info).decode("ascii", errors="ignore"))
        for path, info in entries if path.suffix.lower() == ".cpg"
    }

    result = ArchiveContents()
    total = 0
    for path, info in sorted(entries, key=lambda e: e[0].as_posix()):
        ext = path.suffix.lstrip(".").lower()
        if ext not in TABLE_EXTENSIONS:
            result.skipped.append(path.as_posix())
            continue
        total += info.file_size
        if total > MAX_TOTAL_UNCOMPRESSED:
            raise ArchiveError("ZIP 안의 표 파일이 너무 큽니다 (압축 해제 1GB 초과)")
        result.tables.append(ArchiveMember(
            path=path.as_posix(),
            ext=ext,
            content=zf.read(info),
            encoding=cpg.get(path.with_suffix("").as_posix().lower()) if ext == "dbf" else None,
        ))
    return result
