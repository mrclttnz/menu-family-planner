"""S67 / SEC-F06 (#143): an import cannot exhaust memory or CPU, whatever the file.

The audit probe (docs/SECURITY_AUDIT.md, section 10) was a 4.8 KB xlsx with one cell at XFD20000:
parsed in full mode it allocated 20000 x 16384 cells and went past 2.7 GB.
"""
import io
import json
import tracemalloc
import zipfile

import openpyxl
import pytest

from app.services import dishes_import_export as svc
from app.services.dishes_import_export import (
    IMPORT_BUSY_MESSAGE,
    MAX_IMPORT_ROWS,
    MAX_IMPORT_SCANNED_ROWS,
    MAX_XLSX_CELL_TEXT,
    MAX_XLSX_CELLS_PER_ROW,
    MAX_XLSX_ELEMENTS_PER_ROW,
    MAX_XLSX_OTHER_XML_SIZE,
    MAX_XLSX_OUTSIDE_ROW_ELEMENTS,
    MAX_XLSX_ROW_CHARS,
    MAX_XLSX_SHARED_STRINGS_SIZE,
    MAX_XLSX_UNCOMPRESSED_SIZE,
    MAX_XLSX_ZIP_ENTRIES,
    TOO_MANY_ROWS_MESSAGE,
    TOO_MANY_SCANNED_ROWS_MESSAGE,
    XLSX_ROW_TOO_LARGE_MESSAGE,
    XLSX_TOO_LARGE_MESSAGE,
    _parse_rows_from_bytes,
)

IMPORT = "/api/v1/dishes/import"
HEADER = "title,status,courses"


def _sparse_xlsx(cell: str) -> bytes:
    """The audit probe: a valid header and a single far-away cell."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(HEADER.split(","))
    ws[cell] = "x"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _xlsx(rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _with_extra_entries(xlsx: bytes, entries: dict) -> bytes:
    """Copies an xlsx and adds raw zip entries (deflated, so they stay small on disk)."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(xlsx)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info.filename))
        for name, data in entries.items():
            dst.writestr(name, data)
    return out.getvalue()


def _replace_entry(xlsx: bytes, name: str, data: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(xlsx)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            dst.writestr(info.filename, data if info.filename == name else src.read(info.filename))
    return out.getvalue()


def _with_sheet_rows(rows_xml: str, base: bytes = None) -> bytes:
    """Appends raw <row> elements to the first sheet of a header-only workbook."""
    base = base or _xlsx([HEADER.split(",")])
    with zipfile.ZipFile(io.BytesIO(base)) as src:
        sheet = src.read("xl/worksheets/sheet1.xml").decode()
    return _replace_entry(base, "xl/worksheets/sheet1.xml", sheet.replace("</sheetData>", rows_xml + "</sheetData>").encode())


def _peak_mb(fn, *args):
    tracemalloc.start()
    try:
        result = fn(*args)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return result, peak / (1024 * 1024)


# --- xlsx ---------------------------------------------------------------------------------------

def test_audit_probe_xfd20000_is_parsed_with_little_memory():
    data = _sparse_xlsx("XFD20000")
    assert len(data) < 10_000
    (rows, errors), peak = _peak_mb(_parse_rows_from_bytes, data, "probe.xlsx")
    # The far cell is past the columns read and its row is otherwise blank: nothing to import.
    assert (rows, errors) == ([], [])
    assert peak < 20, f"peak {peak:.1f} MB"


def test_audit_probe_xfd20000_through_the_api(client, auth_headers):
    res = client.post(
        IMPORT,
        headers=auth_headers,
        files={"file": ("probe.xlsx", _sparse_xlsx("XFD20000"), "application/octet-stream")},
        data={"mode": "skip"},
    )
    assert res.status_code == 200
    body = res.json()
    assert (body["total_rows"], body["created"], body["errors"]) == (0, 0, [])


def test_xlsx_with_a_cell_past_the_scanned_row_limit_is_rejected():
    data = _sparse_xlsx(f"A{MAX_IMPORT_SCANNED_ROWS + 1}")
    (rows, errors), peak = _peak_mb(_parse_rows_from_bytes, data, "far.xlsx")
    assert (rows, errors) == ([], [TOO_MANY_SCANNED_ROWS_MESSAGE])
    assert peak < 20, f"peak {peak:.1f} MB"


def test_xlsx_with_a_dish_on_the_last_scanned_row_is_still_read():
    data = _sparse_xlsx(f"A{MAX_IMPORT_SCANNED_ROWS}")
    rows, errors = _parse_rows_from_bytes(data, "far.xlsx")
    assert errors == []
    assert [(r["title"], r["_row_number"]) for r in rows] == [("x", str(MAX_IMPORT_SCANNED_ROWS))]


def test_xlsx_with_more_dishes_than_the_limit_is_rejected():
    data = _xlsx([HEADER.split(",")] + [[f"Dish {i}", "Da provare", "Primo"] for i in range(MAX_IMPORT_ROWS + 1)])
    assert _parse_rows_from_bytes(data, "many.xlsx") == ([], [TOO_MANY_ROWS_MESSAGE])


def test_xlsx_with_exactly_the_dish_limit_is_read():
    data = _xlsx([HEADER.split(",")] + [[f"Dish {i}", "Da provare", "Primo"] for i in range(MAX_IMPORT_ROWS)])
    rows, errors = _parse_rows_from_bytes(data, "many.xlsx")
    assert errors == []
    assert len(rows) == MAX_IMPORT_ROWS


def test_xlsx_columns_are_mapped_by_name_past_the_ninth_column():
    # Headers are matched by name: extra leading columns must not push real fields out of the read window.
    extra = [f"extra{i}" for i in range(30)]
    data = _xlsx([extra + ["title", "status", "courses"], ["-"] * 30 + ["Lasagne", "Da provare", "Primo"]])
    rows, errors = _parse_rows_from_bytes(data, "wide.xlsx")
    assert errors == []
    assert rows[0]["title"] == "Lasagne"
    assert rows[0]["courses"] == "Primo"


def test_xlsx_whose_declared_uncompressed_size_is_too_large_is_rejected():
    base = _xlsx([HEADER.split(",")])
    data = _with_extra_entries(base, {"xl/media/pad.bin": b"\0" * (MAX_XLSX_UNCOMPRESSED_SIZE + 1)})
    assert len(data) < 1024 * 1024  # a zip bomb: small upload, large once inflated
    assert _parse_rows_from_bytes(data, "bomb.xlsx") == ([], [XLSX_TOO_LARGE_MESSAGE])


def test_xlsx_with_too_many_zip_entries_is_rejected():
    base = _xlsx([HEADER.split(",")])
    data = _with_extra_entries(base, {f"xl/media/{i}.bin": b"" for i in range(MAX_XLSX_ZIP_ENTRIES)})
    assert _parse_rows_from_bytes(data, "entries.xlsx") == ([], [XLSX_TOO_LARGE_MESSAGE])


# The code review vectors of S67: parts openpyxl keeps whole in memory even in read_only mode.
# Before the per-part caps, a 73 KB styles file reached 5.8 GB and a 96 KB single wide row 1.47 GB.

def test_xlsx_with_an_oversized_styles_part_is_rejected():
    base = _xlsx([HEADER.split(",")])
    with zipfile.ZipFile(io.BytesIO(base)) as src:
        styles = src.read("xl/styles.xml").decode()
    padding = "<xf/>" * (MAX_XLSX_OTHER_XML_SIZE // 5 + 1)
    data = _replace_entry(base, "xl/styles.xml", styles.replace("</cellXfs>", padding + "</cellXfs>", 1).encode())
    assert len(data) < 100_000
    (rows, errors), peak = _peak_mb(_parse_rows_from_bytes, data, "styles.xlsx")
    assert (rows, errors) == ([], [XLSX_TOO_LARGE_MESSAGE])
    assert peak < 20, f"peak {peak:.1f} MB"


def test_xlsx_with_an_oversized_shared_strings_part_is_rejected():
    base = _xlsx([HEADER.split(",")])
    sst = '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>' + "a" * (
        MAX_XLSX_SHARED_STRINGS_SIZE + 1) + "</t></si></sst>"
    data = _with_extra_entries(base, {"xl/sharedStrings.xml": sst.encode()})
    assert _parse_rows_from_bytes(data, "sst.xlsx") == ([], [XLSX_TOO_LARGE_MESSAGE])


def test_xlsx_row_with_too_many_cells_is_rejected_before_openpyxl_builds_it():
    wide = '<row r="2">' + "<c><v>1</v></c>" * (MAX_XLSX_CELLS_PER_ROW + 1) + "</row>"
    (rows, errors), peak = _peak_mb(_parse_rows_from_bytes, _with_sheet_rows(wide), "wide.xlsx")
    assert (rows, errors) == ([], [XLSX_ROW_TOO_LARGE_MESSAGE])
    assert peak < 20, f"peak {peak:.1f} MB"


def test_xlsx_row_with_exactly_the_cell_limit_is_read():
    row = '<row r="2"><c r="A2" t="inlineStr"><is><t>Lasagne</t></is></c>' + "<c><v>1</v></c>" * (
        MAX_XLSX_CELLS_PER_ROW - 1) + "</row>"
    rows, errors = _parse_rows_from_bytes(_with_sheet_rows(row), "wide.xlsx")
    assert errors == []
    assert rows[0]["title"] == "Lasagne"


def test_xlsx_cell_with_too_much_text_is_rejected():
    big = '<row r="2"><c r="A2" t="inlineStr"><is><t>' + "a" * (MAX_XLSX_CELL_TEXT + 1) + "</t></is></c></row>"
    assert _parse_rows_from_bytes(_with_sheet_rows(big), "cell.xlsx") == ([], [XLSX_ROW_TOO_LARGE_MESSAGE])


# Second re-review of S67: openpyxl builds every element it meets in the sheet, not only cells.
# Each of these 35 KB files reached 0.7-2.5 GB before the pre-scan counted all elements.

def _with_sheet_tail(tail_xml: str) -> bytes:
    """Adds raw XML after </sheetData> (sheet-level elements)."""
    base = _xlsx([HEADER.split(","), ["Lasagne", "Da provare", "Primo"]])
    with zipfile.ZipFile(io.BytesIO(base)) as src:
        sheet = src.read("xl/worksheets/sheet1.xml").decode()
    return _replace_entry(base, "xl/worksheets/sheet1.xml", sheet.replace("</sheetData>", "</sheetData>" + tail_xml).encode())


@pytest.mark.parametrize("vector,data_fn", [
    ("non-cell children of a row", lambda: _with_sheet_rows(
        '<row r="2">' + "<x/>" * (MAX_XLSX_ELEMENTS_PER_ROW + 1) + "</row>")),
    ("children of one cell", lambda: _with_sheet_rows(
        '<row r="2"><c r="A2">' + "<x/>" * (MAX_XLSX_ELEMENTS_PER_ROW + 1) + "</c></row>")),
    ("unknown sheet-level element", lambda: _with_sheet_tail(
        "<foo>" + "<x/>" * (MAX_XLSX_OUTSIDE_ROW_ELEMENTS + 1) + "</foo>")),
    ("mergeCells", lambda: _with_sheet_tail(
        "<mergeCells>" + "".join(f'<mergeCell ref="A{i}:B{i}"/>' for i in range(3, MAX_XLSX_OUTSIDE_ROW_ELEMENTS + 4))
        + "</mergeCells>")),
    ("elements in sheetData outside rows", lambda: _with_sheet_rows("<x/>" * (MAX_XLSX_OUTSIDE_ROW_ELEMENTS + 1))),
    ("huge attribute on a cell", lambda: _with_sheet_rows(
        f'<row r="2"><c r="A2" foo="{"a" * (MAX_XLSX_ROW_CHARS + 1)}"><v>1</v></c></row>')),
    ("huge attribute outside rows", lambda: _with_sheet_tail(f'<foo bar="{"a" * (MAX_XLSX_ROW_CHARS + 1)}"/>')),
    ("attributes over the row budget, each tag under it", lambda: _with_sheet_rows(
        '<row r="2">' + "".join(f'<c r="{c}2" foo="{"a" * 400_000}"><v>1</v></c>' for c in "ABC") + "</row>")),
    ("20 MB attribute, refused before expat buffers it", lambda: _with_sheet_rows(
        f'<row r="2"><c r="A2" foo="{"a" * 20_000_000}"><v>1</v></c></row>')),
    ("row text over the row budget", lambda: _with_sheet_rows(
        '<row r="2">' + "".join(f'<c r="{c}2" t="inlineStr"><is><t>{"a" * 60_000}</t></is></c>' for c in "ABCDEFGHIJKLMNOPQR")
        + "</row>")),
])
def test_xlsx_sheet_elements_openpyxl_would_hold_are_bounded(vector, data_fn):
    data = data_fn()
    (rows, errors), peak = _peak_mb(_parse_rows_from_bytes, data, "vector.xlsx")
    assert (rows, errors) == ([], [XLSX_ROW_TOO_LARGE_MESSAGE]), vector
    assert peak < 20, f"{vector}: peak {peak:.1f} MB"


def test_xlsx_rich_text_cells_and_ordinary_sheet_elements_still_import():
    rich = ('<row r="2"><c r="A2" t="inlineStr"><is><r><rPr><b/><sz val="11"/><rFont val="Calibri"/></rPr>'
            "<t>Lasa</t></r><r><t>gne</t></r></is></c>"
            '<c r="B2" t="inlineStr"><is><t>Da provare</t></is></c><c r="C2" t="inlineStr"><is><t>Primo</t></is></c></row>')
    data = _with_sheet_rows(rich)
    with zipfile.ZipFile(io.BytesIO(data)) as src:
        sheet = src.read("xl/worksheets/sheet1.xml").decode()
    tail = ('<mergeCells count="1"><mergeCell ref="D1:E1"/></mergeCells>'
            '<hyperlinks><hyperlink ref="A2" display="x"/></hyperlinks>')
    data = _replace_entry(data, "xl/worksheets/sheet1.xml", sheet.replace("</sheetData>", "</sheetData>" + tail).encode())
    rows, errors = _parse_rows_from_bytes(data, "rich.xlsx")
    assert errors == []
    assert [(r["title"], r["status"]) for r in rows] == [("Lasagne", "Da provare")]


def test_xlsx_rows_past_a_wrong_dimension_tag_are_still_read():
    # read_only trusts <dimension>; the parser resets it so a wrong tag cannot drop dishes silently.
    rows_xml = "".join(f'<row r="{r}"><c r="A{r}" t="inlineStr"><is><t>Dish {r}</t></is></c></row>' for r in (2, 3))
    data = _with_sheet_rows(rows_xml)
    with zipfile.ZipFile(io.BytesIO(data)) as src:
        assert '<dimension ref="A1:C1"' in src.read("xl/worksheets/sheet1.xml").decode()
    rows, errors = _parse_rows_from_bytes(data, "dim.xlsx")
    assert errors == []
    assert [r["title"] for r in rows] == ["Dish 2", "Dish 3"]


def test_a_second_concurrent_xlsx_parse_is_refused_not_queued():
    data = _xlsx([HEADER.split(","), ["Lasagne", "Da provare", "Primo"]])
    assert svc._XLSX_PARSE_LOCK.acquire(blocking=False)
    try:
        assert _parse_rows_from_bytes(data, "busy.xlsx") == ([], [IMPORT_BUSY_MESSAGE])
        # CSV and JSON do not take the lock.
        assert _parse_rows_from_bytes(f"{HEADER}\nLasagne,Da provare,Primo\n".encode(), "a.csv")[1] == []
    finally:
        svc._XLSX_PARSE_LOCK.release()
    assert _parse_rows_from_bytes(data, "free.xlsx")[1] == []


# --- CSV and JSON -------------------------------------------------------------------------------

def test_csv_with_more_dishes_than_the_limit_is_rejected():
    text = HEADER + "\n" + "".join(f"Dish {i},Da provare,Primo\n" for i in range(MAX_IMPORT_ROWS + 1))
    assert _parse_rows_from_bytes(text.encode(), "many.csv") == ([], [TOO_MANY_ROWS_MESSAGE])


def test_csv_blank_lines_are_not_capped_by_the_scanned_row_limit():
    # Unlike xlsx, CSV blank lines are bounded by the 5 MB upload limit only (see the edge-case suite).
    text = HEADER + "\nLasagne,Da provare,Primo\n" + "\n" * (MAX_IMPORT_SCANNED_ROWS + 1)
    rows, errors = _parse_rows_from_bytes(text.encode(), "blank.csv")
    assert errors == []
    assert [r["title"] for r in rows] == ["Lasagne"]


def test_csv_of_one_character_lines_is_rejected_with_little_memory():
    # About 5 MB of "x\n": millions of rows that used to be materialized by list(reader).
    data = (HEADER + "\n" + "x\n" * 2_500_000).encode()
    (rows, errors), peak = _peak_mb(_parse_rows_from_bytes, data, "lines.csv")
    assert (rows, errors) == ([], [TOO_MANY_ROWS_MESSAGE])
    assert peak < 60, f"peak {peak:.1f} MB"


def test_json_with_more_dishes_than_the_limit_is_rejected():
    payload = [{"title": f"Dish {i}", "courses": ["Primo"]} for i in range(MAX_IMPORT_ROWS + 1)]
    assert _parse_rows_from_bytes(json.dumps(payload).encode(), "many.json") == ([], [TOO_MANY_ROWS_MESSAGE])


def test_limits_are_read_at_call_time(monkeypatch):
    # The parser reads the module constants, so a lower limit applies (and the API test below can use it).
    monkeypatch.setattr(svc, "MAX_IMPORT_ROWS", 2)
    text = HEADER + "\n" + "".join(f"Dish {i},Da provare,Primo\n" for i in range(3))
    assert _parse_rows_from_bytes(text.encode(), "three.csv") == ([], [TOO_MANY_ROWS_MESSAGE])


def test_too_many_dishes_through_the_api_creates_nothing(client, auth_headers, monkeypatch):
    monkeypatch.setattr(svc, "MAX_IMPORT_ROWS", 2)
    text = HEADER + "\n" + "".join(f"Dish {i},Da provare,Primo\n" for i in range(3))
    res = client.post(
        IMPORT, headers=auth_headers, files={"file": ("three.csv", text.encode(), "text/csv")}, data={"mode": "skip"}
    )
    assert res.status_code == 200
    body = res.json()
    assert body["created"] == 0
    assert [e["error"] for e in body["errors"]] == [TOO_MANY_ROWS_MESSAGE]
    assert client.get("/api/v1/dishes", headers=auth_headers).json() == []


@pytest.mark.parametrize("filename", ["a.xlsx", "a.csv", "a.json"])
def test_normal_small_files_still_import(client, auth_headers, filename):
    if filename.endswith(".xlsx"):
        data = _xlsx([HEADER.split(","), ["Lasagne", "Da provare", "Primo"]])
    elif filename.endswith(".csv"):
        data = f"{HEADER}\nLasagne,Da provare,Primo\n".encode()
    else:
        data = json.dumps([{"title": "Lasagne", "status": "Da provare", "courses": ["Primo"]}]).encode()
    res = client.post(IMPORT, headers=auth_headers, files={"file": (filename, data, "application/octet-stream")},
                      data={"mode": "skip"})
    assert res.status_code == 200
    assert res.json()["created"] == 1, res.json()
