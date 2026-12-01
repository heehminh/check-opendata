"""공공데이터포털(data.go.kr) 파일데이터 다운로드 클라이언트.

흐름 (브라우저의 '다운로드' 버튼과 동일):
1. /data/{id}/fileData.do 상세 페이지 → publicDataDetailPk(uddi), 메타(전체 행 등)
2. POST /tcs/dss/selectFileDataDownload.do → atchFileId, fileDetailSn, 수정 시각(updtDt)
3. GET /cmm/cmm/fileDownload.do?atchFileId=..&fileDetailSn=.. → 파일 본문
"""

import json
import re
from datetime import datetime
from typing import Any
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from selectolax.lexbor import LexborHTMLParser

from app.sources.base import DownloadedFile, SourceFileUnavailable
from app.sources.http import PoliteClient

KST = ZoneInfo("Asia/Seoul")
_DETAIL_PK_RE = re.compile(r'id="publicDataDetailPk"[^>]*value="([^"]+)"')
_FILENAME_RE = re.compile(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", re.IGNORECASE)


class DataGoKrError(RuntimeError):
    pass


class DataGoKrClient:
    def __init__(self, http: PoliteClient, base_url: str) -> None:
        self.http = http
        self.base_url = base_url.rstrip("/")

    def fetch_file(self, public_data_pk: str) -> DownloadedFile:
        html = self.http.get(f"{self.base_url}/data/{public_data_pk}/fileData.do").text
        meta = parse_portal_meta(html)
        meta["columns"] = parse_column_defs(html)  # 포털이 게시한 컬럼 정의 (데이터타입·최대길이·표현방식)
        if "fn_fileDataDown(" not in html and "fn_fileDataGoLink(" in html:
            link = self._link_url(public_data_pk)
            raise SourceFileUnavailable(
                f"포털에 파일이 없고 기관 페이지 링크로 제공됩니다 ({meta.get('제공형태', '외부 링크')}): {link}"
            )
        detail_pk = self._extract_detail_pk(html)

        info = self._request_download_info(public_data_pk, detail_pk)
        atch_file_id = info.get("atchFileId")
        file_sn = info.get("fileDetailSn") or "1"
        if not atch_file_id:
            raise DataGoKrError("다운로드 정보에 atchFileId 가 없습니다")

        resp = self.http.get(
            f"{self.base_url}/cmm/cmm/fileDownload.do",
            params={"atchFileId": atch_file_id, "fileDetailSn": file_sn},
        )
        if not resp.content:
            raise SourceFileUnavailable("포털에서 내려받은 파일이 비어 있습니다 (0바이트)")
        detail = info.get("dataSetFileDetailInfo") or {}
        file_name = _filename_from_headers(resp.headers.raw) or f"{detail.get('dataNm', public_data_pk)}.csv"
        return DownloadedFile(
            file_name=file_name,
            content=resp.content,
            remote_updated_at=_parse_dt(detail.get("updtDt")),
            portal_meta=meta,
        )

    def _link_url(self, public_data_pk: str) -> str:
        try:
            payload = json.loads(
                self.http.get(f"{self.base_url}/tcs/dss/selectLinkUrl.do", params={"publicDataPk": public_data_pk}).text
            )
            return str(payload.get("linkUrl") or "(링크 정보 없음)")
        except Exception:
            return "(링크 조회 실패)"

    @staticmethod
    def _extract_detail_pk(html: str) -> str:
        m = _DETAIL_PK_RE.search(html)
        if not m:
            raise DataGoKrError("상세 페이지에서 publicDataDetailPk 를 찾지 못했습니다")
        return m.group(1)

    def _request_download_info(self, public_data_pk: str, detail_pk: str) -> dict[str, Any]:
        resp = self.http.post(
            f"{self.base_url}/tcs/dss/selectFileDataDownload.do",
            data={
                "publicDataDetailPk": detail_pk,
                "publicDataPk": public_data_pk,
                "fileDetailSn": "1",
                "publicDataTyCode": "PR0051",
            },
        )
        try:
            payload: dict[str, Any] = json.loads(resp.text)
        except json.JSONDecodeError as exc:
            raise DataGoKrError("다운로드 정보 응답이 JSON 이 아닙니다") from exc
        if not payload.get("status"):
            raise DataGoKrError(payload.get("error") or "다운로드 정보 조회 실패")
        return payload


COLUMN_DEF_FIELDS = (
    "name", "name_en", "description", "domain", "data_type", "max_length", "format", "unit",
    "source_system", "source_db", "source_table", "code",
)


def parse_column_defs(html: str) -> list[dict[str, str]]:
    """상세 페이지 '데이터 항목(컬럼) 정보' 표 → [{name, data_type, max_length, format, ...}, ...]

    표 열: 항목명, 항목명(영문명), 항목 설명, 도메인분류, 데이터타입, 최대길이, 표현방식, 단위,
           생성출처(정보시스템명, DB명, Table명), 코드
    """
    tree = LexborHTMLParser(html)
    table = tree.css_first("table.tbl.col.data")
    if table is None:
        return []
    columns = []
    for tr in table.css("tbody tr"):
        cells = [" ".join(td.text(strip=True).split()) for td in tr.css("td")]
        if len(cells) < len(COLUMN_DEF_FIELDS) or not cells[0]:
            continue
        columns.append(dict(zip(COLUMN_DEF_FIELDS, cells, strict=False)))
    return columns


def parse_portal_meta(html: str) -> dict[str, Any]:
    """상세 페이지의 '키: 값' 메타 목록을 dict 로. (예: {'전체 행': '29', '업데이트 주기': ...})"""
    tree = LexborHTMLParser(html)
    meta: dict[str, Any] = {}
    for key_node in tree.css("strong.key"):
        key = key_node.text(strip=True)
        value_node = key_node.next
        while value_node is not None and value_node.tag != "div":
            value_node = value_node.next
        if key and value_node is not None and key not in meta:
            meta[key] = value_node.text(strip=True)
    return meta


def _filename_from_headers(raw_headers: list[tuple[bytes, bytes]]) -> str | None:
    for name, value in raw_headers:
        if name.lower() == b"content-disposition":
            text = value.decode("utf-8", errors="replace")
            m = _FILENAME_RE.search(text)
            if m:
                return unquote(m.group(1)).strip()
    return None


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=KST)
        except ValueError:
            continue
    return None
