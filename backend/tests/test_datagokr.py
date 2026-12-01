from app.sources.datagokr import _filename_from_headers, parse_portal_meta

HTML = """
<ul>
  <li class="half"><strong class="key">확장자</strong>
    <div class="value">CSV</div></li>
  <li class="half"><strong class="key">전체 행</strong>
    <div class="value">29</div></li>
</ul>
"""


def test_parse_portal_meta() -> None:
    meta = parse_portal_meta(HTML)
    assert meta["전체 행"] == "29"
    assert meta["확장자"] == "CSV"


def test_filename_from_raw_utf8_header() -> None:
    raw = [(b"Content-Disposition", 'attachment; filename="한국철도공사_운임.csv"'.encode())]
    assert _filename_from_headers(raw) == "한국철도공사_운임.csv"
