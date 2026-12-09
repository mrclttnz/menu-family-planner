"""S67 / SEC-F06 (#143): an import cannot exhaust memory or CPU, whatever the file.

The audit probe (docs/SECURITY_AUDIT.md, section 10) was a 4.8 KB xlsx with one cell at XFD20000:
parsed in full mode it allocated 20000 x 16384 cells and went past 2.7 GB. Three review rounds then found
xlsx shapes that openpyxl keeps whole in memory even in read_only mode (styles, shared strings, a wide row,
children of a cell, unknown or namespaced elements, parts renamed through rels). The xlsx is now parsed
in a child process with its own address-space and CPU limits (app/services/xlsx_parse_worker.py): these
tests check the result and the time, since the parent's tracemalloc cannot see the child.
"""
import io
import json
import time
import tracemalloc
import zipfile

import openpyxl
import pytest

from app.services import dishes_import_export as svc
from app.services.dishes_import_export import (
    IMPORT_BUSY_MESSAGE,
    MAX_IMPORT_ROWS,
    MAX_IMPORT_SCANNED_ROWS,
    MAX_XLSX_UNCOMPRESSED_SIZE,
    MAX_XLSX_ZIP_ENTRIES,
    TOO_MANY_ROWS_MESSAGE,
    TOO_MANY_SCANNED_ROWS_MESSAGE,
    XLSX_TOO_COMPLEX_MESSAGE,
    XLSX_TOO_LARGE_MESSAGE,
    _parse_rows_from_bytes,
)

IMPORT = "/api/v1/dishes/import"
HEADER = "title,status,courses"
# Every crafted file must be refused well within the worker's wall-clock timeout.
MAX_SECONDS = svc.XLSX_WORKER_TIMEOUT_SECONDS


def _xlsx(rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _sparse_xlsx(cell: str) -> bytes:
    """The audit probe: a valid header and a single far-away cell."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(HEADER.split(","))
    ws[cell] = "x"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _rewrite(xlsx: bytes, edit) -> bytes:
    """Copies an xlsx through `edit(name, data) -> [(name, data), ...]` (rename, replace or drop entries)."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(xlsx)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            for name, data in edit(info.filename, src.read(info.filename)):
                dst.writestr(name, data)
    return out.getvalue()


def _with_extra_entries(xlsx: bytes, entries: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(xlsx)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info.filename))
        for name, data in entries.items():
            dst.writestr(name, data)
    return out.getvalue()


SHEET = "xl/worksheets/sheet1.xml"


def _sheet_edit(xlsx: bytes, transform) -> bytes:
    return _rewrite(xlsx, lambda n, d: [(n, transform(d) if n == SHEET else d)])


def _base() -> bytes:
    return _xlsx([HEADER.split(","), ["Lasagne", "Da provare", "Primo"]])


def _rows_appended(rows_xml: bytes) -> bytes:
    return _sheet_edit(_base(), lambda d: d.replace(b"</sheetData>", rows_xml + b"</sheetData>"))


def _tail_appended(tail_xml: bytes) -> bytes:
    return _sheet_edit(_base(), lambda d: d.replace(b"</sheetData>", b"</sheetData>" + tail_xml))


def _timed(fn, *args):
    start = time.monotonic()
    result = fn(*args)
    return result, time.monotonic() - start


# --- shapes that stay legitimate ----------------------------------------------------------------

def test_audit_probe_xfd20000_imports_nothing_quickly():
    data = _sparse_xlsx("XFD20000")
    assert len(data) < 10_000
    result, seconds = _timed(_parse_rows_from_bytes, data, "probe.xlsx")
    # The far cell is past the columns read and its row is otherwise blank: nothing to import.
    assert result == ([], [])
    assert seconds < MAX_SECONDS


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
    assert _parse_rows_from_bytes(data, "far.xlsx") == ([], [TOO_MANY_SCANNED_ROWS_MESSAGE])


def test_xlsx_with_a_dish_on_the_last_scanned_row_is_still_read():
    data = _sparse_xlsx(f"A{MAX_IMPORT_SCANNED_ROWS}")
    rows, errors = _parse_rows_from_bytes(data, "far.xlsx")
    assert errors == []
    assert [(r["title"], r["_row_number"]) for r in rows] == [("x", str(MAX_IMPORT_SCANNED_ROWS))]


def test_xlsx_with_more_dishes_than_the_limit_is_rejected():
    data = _xlsx([HEADER.split(",")] + [[f"Dish {i}", "Da provare", "Primo"] for i in range(MAX_IMPORT_ROWS + 1)])
    assert _parse_rows_from_bytes(data, "many.xlsx") == ([], [TOO_MANY_ROWS_MESSAGE])


def test_realistic_xlsx_with_exactly_the_dish_limit_is_read():
    header = ["title", "description", "notes", "status", "source_type", "courses", "tags", "source_reference",
              "source_url"]
    body = [[f"Piatto {i}", "Una descrizione realistica del piatto " * 4, "Note di preparazione " * 3, "Da provare",
             "Libro", "Primo, Secondo", "veloce, vegetariano", "Pagina 123", f"https://example.com/r/{i}"]
            for i in range(MAX_IMPORT_ROWS)]
    rows, errors = _parse_rows_from_bytes(_xlsx([header] + body), "many.xlsx")
    assert errors == []
    assert len(rows) == MAX_IMPORT_ROWS
    assert rows[-1]["source_url"] == f"https://example.com/r/{MAX_IMPORT_ROWS - 1}"


def test_xlsx_columns_are_mapped_by_name_past_the_ninth_column():
    extra = [f"extra{i}" for i in range(30)]
    data = _xlsx([extra + ["title", "status", "courses"], ["-"] * 30 + ["Lasagne", "Da provare", "Primo"]])
    rows, errors = _parse_rows_from_bytes(data, "wide.xlsx")
    assert errors == []
    assert rows[0]["title"] == "Lasagne"
    assert rows[0]["courses"] == "Primo"


def test_xlsx_rich_text_cells_merges_and_links_still_import():
    rich = (b'<row r="3"><c r="A3" t="inlineStr"><is><r><rPr><b/><sz val="11"/></rPr><t>Pasta e</t></r>'
            b'<r><t xml:space="preserve"> fagioli</t></r></is></c>'
            b'<c r="B3" t="inlineStr"><is><t>Da provare</t></is></c><c r="C3" t="inlineStr"><is><t>Primo</t></is></c></row>')
    data = _sheet_edit(_rows_appended(rich), lambda d: d.replace(
        b"</sheetData>", b'</sheetData><mergeCells count="1"><mergeCell ref="D1:E1"/></mergeCells>'))
    rows, errors = _parse_rows_from_bytes(data, "rich.xlsx")
    assert errors == []
    assert [r["title"] for r in rows] == ["Lasagne", "Pasta e fagioli"]


def test_xlsx_rows_past_a_wrong_dimension_tag_are_still_read():
    # read_only trusts <dimension>; the worker resets it so a wrong tag cannot drop dishes silently.
    data = _rows_appended(b'<row r="3"><c r="A3" t="inlineStr"><is><t>Dish 3</t></is></c></row>')
    with zipfile.ZipFile(io.BytesIO(data)) as src:
        assert b'<dimension ref="A1:C2"' in src.read(SHEET)
    rows, errors = _parse_rows_from_bytes(data, "dim.xlsx")
    assert errors == []
    assert [r["title"] for r in rows] == ["Lasagne", "Dish 3"]


# --- fast rejects before the worker -------------------------------------------------------------

def test_xlsx_whose_declared_uncompressed_size_is_too_large_is_rejected():
    data = _with_extra_entries(_base(), {"xl/media/pad.bin": b"\0" * (MAX_XLSX_UNCOMPRESSED_SIZE + 1)})
    assert len(data) < 1024 * 1024  # a zip bomb: small upload, large once inflated
    assert _parse_rows_from_bytes(data, "bomb.xlsx") == ([], [XLSX_TOO_LARGE_MESSAGE])


def test_xlsx_with_too_many_zip_entries_is_rejected():
    data = _with_extra_entries(_base(), {f"xl/media/{i}.bin": b"" for i in range(MAX_XLSX_ZIP_ENTRIES)})
    assert _parse_rows_from_bytes(data, "entries.xlsx") == ([], [XLSX_TOO_LARGE_MESSAGE])


def test_not_a_zip_is_unreadable_without_spawning_the_worker(monkeypatch):
    monkeypatch.setattr(svc, "_run_xlsx_worker", lambda _b: pytest.fail("worker spawned"))
    rows, errors = _parse_rows_from_bytes(b"this is not a zip archive", "broken.xlsx")
    assert rows == []
    assert errors[0].startswith("Impossibile leggere il file Excel")


# --- the memory bound: crafted files stop at the worker's limits ---------------------------------
# Each was measured at 0.2-5.8 GB in one process before the worker; sizes here are scaled to exceed the
# 192 MB address space quickly. The vector names match docs/SECURITY_AUDIT.md section 11 and the reviews.

def _styles_padded() -> bytes:
    return _rewrite(_base(), lambda n, d: [(n, d.replace(b"</cellXfs>", b"<xf/>" * 2_000_000 + b"</cellXfs>", 1)
                                           if n == "xl/styles.xml" else d)])


def _sheet_renamed(new_name: str) -> bytes:
    """H1: the sheet stored under another name, with rels and content types pointing to it."""
    payload = _rows_appended(b'<row r="3">' + b"<x/>" * 3_000_000 + b"</row>")
    short = new_name.split("xl/", 1)[1]

    def edit(name, data):
        if name == SHEET:
            return [(new_name, data)]
        if name in ("xl/_rels/workbook.xml.rels", "[Content_Types].xml"):
            return [(name, data.replace(b"worksheets/sheet1.xml", short.encode()))]
        return [(name, data)]
    return _rewrite(payload, edit)


CRAFTED = {
    "styles padded with xf": _styles_padded,
    "one row of 1.5M cells": lambda: _rows_appended(b'<row r="3">' + b"<c><v>1</v></c>" * 1_500_000 + b"</row>"),
    "non-cell children of a row": lambda: _rows_appended(b'<row r="3">' + b"<x/>" * 3_000_000 + b"</row>"),
    "children of one cell": lambda: _rows_appended(b'<row r="3"><c r="A3">' + b"<x/>" * 3_000_000 + b"</c></row>"),
    "unknown sheet-level element": lambda: _tail_appended(b"<foo>" + b"<x/>" * 3_000_000 + b"</foo>"),
    "mergeCells": lambda: _tail_appended(
        b"<mergeCells>" + b"".join(b'<mergeCell ref="A%d:B%d"/>' % (i, i) for i in range(3, 800_000)) + b"</mergeCells>"),
    "rows in another namespace": lambda: _tail_appended(
        b'<foo xmlns="urn:o">' + (b"<row>" + b"<x/>" * 8000 + b"</row>") * 400 + b"</foo>"),
    "sheet renamed to .XML": lambda: _sheet_renamed("xl/worksheets/sheet1.XML"),
    "sheet moved to xl/data/sheet1": lambda: _sheet_renamed("xl/data/sheet1"),
}


@pytest.mark.parametrize("vector", sorted(CRAFTED))
def test_crafted_xlsx_is_refused_by_the_worker_limits(vector):
    data = CRAFTED[vector]()
    assert len(data) < svc.MAX_FILE_SIZE, f"{vector}: {len(data)} bytes, over the upload limit"
    tracemalloc.start()
    try:
        result, seconds = _timed(_parse_rows_from_bytes, data, "crafted.xlsx")
        _, parent_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert result == ([], [XLSX_TOO_COMPLEX_MESSAGE]), vector
    assert seconds < MAX_SECONDS, f"{vector}: {seconds:.1f} s"
    # The parent only holds the upload and the child's (empty) output.
    assert parent_peak < 64 * 1024 * 1024, f"{vector}: parent peak {parent_peak / 2**20:.0f} MB"


def test_crafted_file_through_the_api_creates_nothing(client, auth_headers):
    res = client.post(IMPORT, headers=auth_headers,
                      files={"file": ("crafted.xlsx", CRAFTED["non-cell children of a row"](), "application/octet-stream")},
                      data={"mode": "skip"})
    assert res.status_code == 200
    assert [e["error"] for e in res.json()["errors"]] == [XLSX_TOO_COMPLEX_MESSAGE]
    assert client.get("/api/v1/dishes", headers=auth_headers).json() == []


# --- worker failure paths -----------------------------------------------------------------------

def test_worker_address_space_limit_is_what_refuses(monkeypatch):
    # A normal file with an absurdly small limit fails the same way: the limit, not a check, is the bound.
    monkeypatch.setattr(svc, "XLSX_WORKER_ADDRESS_SPACE", 16 * 1024 * 1024)
    assert _parse_rows_from_bytes(_base(), "small.xlsx") == ([], [XLSX_TOO_COMPLEX_MESSAGE])


def test_worker_wall_clock_timeout_is_handled(monkeypatch, tmp_path):
    sleeper = tmp_path / "sleep.py"
    sleeper.write_text("import time\ntime.sleep(30)\n")
    monkeypatch.setattr(svc, "XLSX_WORKER_PATH", str(sleeper))
    monkeypatch.setattr(svc, "XLSX_WORKER_TIMEOUT_SECONDS", 1)
    result, seconds = _timed(_parse_rows_from_bytes, _base(), "slow.xlsx")
    assert result == ([], [XLSX_TOO_COMPLEX_MESSAGE])
    assert seconds < 10


@pytest.mark.parametrize("script", [
    "import sys\nsys.exit(3)\n",
    "import sys\nsys.stdout.write('not json')\n",
    "import sys\nsys.stdout.write('[1, 2]')\n",
    "import sys\nsys.stdout.write('{\"error\": \"unknown_code\"}')\n",
])
def test_worker_crash_or_bad_output_is_one_generic_message(monkeypatch, tmp_path, script):
    worker = tmp_path / "w.py"
    worker.write_text(script)
    monkeypatch.setattr(svc, "XLSX_WORKER_PATH", str(worker))
    assert _parse_rows_from_bytes(_base(), "x.xlsx") == ([], [XLSX_TOO_COMPLEX_MESSAGE])


def test_worker_gets_no_environment_secrets(monkeypatch, tmp_path):
    monkeypatch.setenv("SECRET_KEY", "must-not-reach-the-worker-" + "k" * 10)
    dump = tmp_path / "env.py"
    dump.write_text("import json, os, sys\nsys.stdout.write(json.dumps({'error': 'empty', 'env': sorted(os.environ)}))\n")
    monkeypatch.setattr(svc, "XLSX_WORKER_PATH", str(dump))
    seen = svc._run_xlsx_worker(_base())
    assert seen["env"] == ["PATH"] or set(seen["env"]) <= {"PATH", "LC_CTYPE"}


def test_a_second_concurrent_xlsx_parse_is_refused_not_queued():
    data = _base()
    assert svc._XLSX_PARSE_LOCK.acquire(blocking=False)
    try:
        assert _parse_rows_from_bytes(data, "busy.xlsx") == ([], [IMPORT_BUSY_MESSAGE])
        # CSV and JSON do not take the lock.
        assert _parse_rows_from_bytes(f"{HEADER}\nLasagne,Da provare,Primo\n".encode(), "a.csv")[1] == []
    finally:
        svc._XLSX_PARSE_LOCK.release()
    assert _parse_rows_from_bytes(data, "free.xlsx")[1] == []


# --- CSV and JSON -------------------------------------------------------------------------------

def _peak_mb(fn, *args):
    tracemalloc.start()
    try:
        result = fn(*args)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return result, peak / (1024 * 1024)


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
    data = (HEADER + "\n" + "x\n" * 2_500_000).encode()
    (rows, errors), peak = _peak_mb(_parse_rows_from_bytes, data, "lines.csv")
    assert (rows, errors) == ([], [TOO_MANY_ROWS_MESSAGE])
    assert peak < 60, f"peak {peak:.1f} MB"


def test_json_with_more_dishes_than_the_limit_is_rejected():
    payload = [{"title": f"Dish {i}", "courses": ["Primo"]} for i in range(MAX_IMPORT_ROWS + 1)]
    assert _parse_rows_from_bytes(json.dumps(payload).encode(), "many.json") == ([], [TOO_MANY_ROWS_MESSAGE])


def test_limits_are_read_at_call_time(monkeypatch):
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


# --- taxonomy explosion (S67 security audit: 450,000 tags from a 4.8 MB JSON, 2.1 GB, 164 s) -----

def _post(client, headers, name, data):
    res = client.post(IMPORT, headers=headers, files={"file": (name, data, "application/octet-stream")},
                      data={"mode": "skip"})
    assert res.status_code == 200
    return res.json()


def _tags(client, headers):
    return client.get("/api/v1/taxonomies/tags", headers=headers).json()


def test_dish_with_more_tags_than_the_cap_is_refused_and_creates_no_tag(client, auth_headers):
    before = len(_tags(client, auth_headers))
    payload = [{"title": "Lasagne", "status": "Da provare", "courses": ["Primo"], "tags": [f"t{i}" for i in range(svc.MAX_TAGS_PER_DISH + 1)]}]
    body = _post(client, auth_headers, "tags.json", json.dumps(payload).encode())
    assert body["created"] == 0
    assert [e["error"] for e in body["errors"]] == [svc.TOO_MANY_TAGS_MESSAGE]
    assert len(_tags(client, auth_headers)) == before


def test_dish_with_exactly_the_tag_cap_imports(client, auth_headers):
    tags = ",".join(f"t{i}" for i in range(svc.MAX_TAGS_PER_DISH))
    body = _post(client, auth_headers, "tags.csv", f'title,status,courses,tags\nLasagne,Da provare,Primo,"{tags}"\n'.encode())
    assert body["created"] == 1, body


def test_dish_with_more_courses_than_the_cap_is_refused(client, auth_headers):
    payload = [{"title": "Lasagne", "status": "Da provare", "courses": [f"c{i}" for i in range(svc.MAX_COURSES_PER_DISH + 1)]}]
    body = _post(client, auth_headers, "courses.json", json.dumps(payload).encode())
    assert body["created"] == 0
    assert [e["error"] for e in body["errors"]] == [svc.TOO_MANY_COURSES_MESSAGE]


def test_new_taxonomy_budget_per_file_stops_rows_and_leaves_no_partial_row(client, auth_headers, monkeypatch):
    monkeypatch.setattr(svc, "MAX_NEW_TAXONOMY_PER_FILE", 5)
    before = len(_tags(client, auth_headers))
    payload = [
        {"title": "A", "status": "Da provare", "courses": ["Primo"], "tags": ["n1", "n2", "n3"]},  # Primo exists: 3 new
        {"title": "B", "status": "Da provare", "courses": ["Primo"], "tags": ["n1", "n4", "n5"]},  # n1 now exists: 2 new, total 5
        {"title": "C", "status": "Da provare", "courses": ["Primo"], "tags": ["n6"]},              # 6th new entry: refused
        {"title": "D", "status": "Da provare", "courses": ["Primo"], "tags": ["n2"]},              # only existing tags: fine
    ]
    body = _post(client, auth_headers, "budget.json", json.dumps(payload).encode())
    assert body["created"] == 3, body
    assert [(e["row"], e["error"]) for e in body["errors"]] == [(3, svc.TOO_MANY_NEW_TAXONOMY_MESSAGE)]
    names = {t["name"] for t in _tags(client, auth_headers)}
    assert len(names) == before + 5
    assert "n6" not in names


def test_audit_tag_explosion_json_is_refused_quickly(client, auth_headers):
    # The audit shape, scaled: one dish with many tags, then many dishes with distinct tags.
    payload = [{"title": "Boom", "status": "Da provare", "courses": ["Primo"], "tags": [f"tag{i}" for i in range(50_000)]}]
    payload += [{"title": f"D{i}", "status": "Da provare", "courses": ["Primo"], "tags": [f"x{i}-{j}" for j in range(20)]} for i in range(200)]
    start = time.monotonic()
    body = _post(client, auth_headers, "boom.json", json.dumps(payload).encode())
    assert time.monotonic() - start < 30
    assert len(_tags(client, auth_headers)) <= svc.MAX_NEW_TAXONOMY_PER_FILE + 10
    assert body["errors"][0]["error"] == svc.TOO_MANY_TAGS_MESSAGE


# --- final review fixes (S67): core dumps, stderr, concurrent CSV/JSON, wide CSV/JSON --------------

def test_worker_disables_core_dumps_before_parsing(tmp_path):
    # SIGXCPU (the CPU limit) dumps core by default: the worker must set RLIMIT_CORE to 0.
    probe = (
        "import importlib.util, resource, sys\n"
        f"spec = importlib.util.spec_from_file_location('w', {svc.XLSX_WORKER_PATH!r})\n"
        "w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)\n"
        "w._set_limits(512 * 1024 * 1024, 5)\n"
        "print(resource.getrlimit(resource.RLIMIT_CORE))\n"
    )
    import subprocess
    import sys
    out = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "(0, 0)"


def test_worker_runs_in_the_temp_dir_with_stderr_discarded(monkeypatch, tmp_path):
    noisy = tmp_path / "noisy.py"
    noisy.write_text(
        "import json, os, sys\n"
        "sys.stderr.write('w' * 50_000_000)\n"
        "sys.stdout.write(json.dumps({'error': 'empty', 'cwd': os.getcwd()}))\n"
    )
    monkeypatch.setattr(svc, "XLSX_WORKER_PATH", str(noisy))
    tracemalloc.start()
    try:
        seen = svc._run_xlsx_worker(_base())
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    import os
    import tempfile
    assert os.path.realpath(seen["cwd"]) == os.path.realpath(tempfile.gettempdir())
    assert peak < 20 * 1024 * 1024, f"parent peak {peak / 2**20:.0f} MB: stderr was buffered"


def test_worker_failure_is_logged_without_content(monkeypatch, tmp_path, caplog):
    worker = tmp_path / "w.py"
    worker.write_text("import sys\nsys.exit(3)\n")
    monkeypatch.setattr(svc, "XLSX_WORKER_PATH", str(worker))
    with caplog.at_level("WARNING", logger=svc.__name__):
        assert _parse_rows_from_bytes(_base(), "x.xlsx") == ([], [XLSX_TOO_COMPLEX_MESSAGE])
    assert "status 3" in caplog.text


def test_imports_beyond_the_concurrent_slots_are_refused_in_every_format(monkeypatch):
    monkeypatch.setattr(svc, "IMPORT_SLOT_WAIT_SECONDS", 0.05)
    held = 0
    try:
        while svc._IMPORT_PARSE_SLOTS.acquire(blocking=False):
            held += 1
        assert held == svc.MAX_CONCURRENT_IMPORT_PARSES
        csv_data = f"{HEADER}\nLasagne,Da provare,Primo\n".encode()
        json_data = json.dumps([{"title": "Lasagne", "status": "Da provare", "courses": ["Primo"]}]).encode()
        for name, data in (("a.csv", csv_data), ("a.json", json_data), ("a.xlsx", _base())):
            assert _parse_rows_from_bytes(data, name) == ([], [IMPORT_BUSY_MESSAGE]), name
    finally:
        for _ in range(held):
            svc._IMPORT_PARSE_SLOTS.release()
    assert _parse_rows_from_bytes(f"{HEADER}\nLasagne,Da provare,Primo\n".encode(), "a.csv")[1] == []


def test_csv_header_wider_than_the_column_cap_is_refused():
    header = ",".join(f"c{i}" for i in range(svc.MAX_IMPORT_COLUMNS + 1))
    assert _parse_rows_from_bytes(f"{header}\n".encode(), "wide.csv") == ([], [svc.TOO_MANY_FIELDS_MESSAGE])


def test_csv_header_at_the_column_cap_is_read():
    header = ["title", "status", "courses"] + [f"c{i}" for i in range(svc.MAX_IMPORT_COLUMNS - 3)]
    rows, errors = _parse_rows_from_bytes((",".join(header) + "\nLasagne,Da provare,Primo\n").encode(), "ok.csv")
    assert errors == [] and rows[0]["title"] == "Lasagne"


def test_json_item_with_too_many_keys_is_refused():
    item = {"title": "Lasagne", **{f"k{i}": "x" for i in range(svc.MAX_IMPORT_COLUMNS)}}
    rows, errors = _parse_rows_from_bytes(json.dumps([item]).encode(), "wide.json")
    assert rows == [] and errors == [f"Elemento 1: {svc.TOO_MANY_FIELDS_MESSAGE}"]


def test_huge_json_tag_and_course_lists_are_cut_before_conversion_and_still_refused(client, auth_headers):
    payload = [{"title": "Lasagne", "status": "Da provare", "courses": [f"c{i}" for i in range(100_000)],
                "tags": [f"t{i}" for i in range(100_000)]}]
    rows, errors = _parse_rows_from_bytes(json.dumps(payload).encode(), "lists.json")
    assert errors == []
    assert len(rows[0]["tags"]) == svc.MAX_TAGS_PER_DISH + 1
    assert len(json.loads(rows[0]["courses"])) == svc.MAX_COURSES_PER_DISH + 1
    body = _post(client, auth_headers, "lists.json", json.dumps(payload).encode())
    assert body["created"] == 0
    assert [e["error"] for e in body["errors"]] == [svc.TOO_MANY_COURSES_MESSAGE]


# --- S69: upload body limit (SEC-F07), one import per household (SEC-F16/F20), release, skip mode ----------

def _multipart(name: str, payload: bytes) -> tuple[bytes, str]:
    boundary = "----s69boundary"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="mode"\r\n\r\nskip\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + payload + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def test_oversized_upload_is_refused_from_content_length_without_reading_it(client, auth_headers, monkeypatch):
    spooled = []
    from starlette import formparsers

    original = formparsers.MultiPartParser.parse

    async def spying_parse(self):
        spooled.append(1)
        return await original(self)

    monkeypatch.setattr(formparsers.MultiPartParser, "parse", spying_parse)
    body, content_type = _multipart("big.csv", b"x" * (svc.MAX_FILE_SIZE + 200_000))
    res = client.post(IMPORT, headers={**auth_headers, "Content-Type": content_type}, content=body)
    assert res.status_code == 200
    assert res.json()["errors"][0]["error"] == svc.FILE_TOO_LARGE_MESSAGE
    assert spooled == [], "the multipart parser ran: the body was spooled before the size check"


def test_oversized_chunked_upload_without_content_length_is_stopped_while_streaming(client, auth_headers):
    body, content_type = _multipart("big.csv", b"x" * (svc.MAX_FILE_SIZE + 200_000))

    def chunks():  # a generator body is sent chunked: no Content-Length for the middleware to trust
        for i in range(0, len(body), 65536):
            yield body[i:i + 65536]

    res = client.post(IMPORT, headers={**auth_headers, "Content-Type": content_type}, content=chunks())
    assert res.status_code == 200
    assert res.json()["errors"][0]["error"] == svc.FILE_TOO_LARGE_MESSAGE


def test_upload_just_under_the_limit_still_reaches_the_import(client, auth_headers):
    csv_data = (f"{HEADER}\nLasagne,Da provare,Primo\n").encode()
    body, content_type = _multipart("ok.csv", csv_data)
    res = client.post(IMPORT, headers={**auth_headers, "Content-Type": content_type}, content=body)
    assert res.status_code == 200 and res.json()["created"] == 1


def test_a_second_import_of_the_same_household_is_refused_while_one_runs(monkeypatch):
    monkeypatch.setattr(svc, "IMPORT_SLOT_WAIT_SECONDS", 0.05)
    with svc._HOUSEHOLDS_IMPORTING_LOCK:
        svc._HOUSEHOLDS_IMPORTING.add(41)
    try:
        result = svc.import_dishes_from_bytes(db=None, household_id=41, file_bytes=b"title\n", filename="a.csv")
        assert [e.error for e in result.errors] == [svc.HOUSEHOLD_IMPORT_BUSY_MESSAGE]
    finally:
        with svc._HOUSEHOLDS_IMPORTING_LOCK:
            svc._HOUSEHOLDS_IMPORTING.discard(41)


def test_one_household_cannot_starve_another(client, auth_headers, monkeypatch):
    # Household 1 is importing (it holds its registry entry and one slot): it can take no second slot, so
    # another household's import still finds a free one.
    monkeypatch.setattr(svc, "IMPORT_SLOT_WAIT_SECONDS", 0.05)
    other = client.post("/api/v1/auth/register", json={"name": "Altra", "email": "altra@example.com",
                                                      "password": "Password123!"}).json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=auth_headers).json()["id"]
    assert svc._IMPORT_PARSE_SLOTS.acquire(blocking=False)
    with svc._HOUSEHOLDS_IMPORTING_LOCK:
        svc._HOUSEHOLDS_IMPORTING.add(me)
    try:
        csv_data = f"{HEADER}\nLasagne,OK,Primo\n".encode()
        refused = _post(client, auth_headers, "a.csv", csv_data)
        assert refused["errors"][0]["error"] == svc.HOUSEHOLD_IMPORT_BUSY_MESSAGE
        served = _post(client, other_headers, "a.csv", csv_data)
        assert served["created"] == 1 and served["errors"] == []
    finally:
        with svc._HOUSEHOLDS_IMPORTING_LOCK:
            svc._HOUSEHOLDS_IMPORTING.discard(me)
        svc._IMPORT_PARSE_SLOTS.release()


def test_a_free_slot_is_waited_for_briefly_instead_of_refusing_at_once(monkeypatch):
    import threading

    monkeypatch.setattr(svc, "IMPORT_SLOT_WAIT_SECONDS", 3.0)
    held = 0
    while svc._IMPORT_PARSE_SLOTS.acquire(blocking=False):
        held += 1
    threading.Timer(0.3, lambda: svc._IMPORT_PARSE_SLOTS.release()).start()
    try:
        rows, errors = _parse_rows_from_bytes(f"{HEADER}\nLasagne,Da provare,Primo\n".encode(), "a.csv")
        assert errors == [] and rows[0]["title"] == "Lasagne"
    finally:
        for _ in range(held - 1):
            svc._IMPORT_PARSE_SLOTS.release()


def test_household_entry_slot_and_lock_are_released_after_an_exception(client, auth_headers, db_session, monkeypatch):
    me = client.get("/api/v1/auth/me", headers=auth_headers).json()["id"]

    def boom(*args, **kwargs):
        raise RuntimeError("parser crashed")

    monkeypatch.setattr(svc, "_parse_xlsx_rows", boom)
    with pytest.raises(RuntimeError):
        svc.import_dishes_from_bytes(db=db_session, household_id=me, file_bytes=_base(), filename="a.xlsx")
    assert me not in svc._HOUSEHOLDS_IMPORTING
    assert svc._XLSX_PARSE_LOCK.acquire(blocking=False)
    svc._XLSX_PARSE_LOCK.release()
    held = 0
    while svc._IMPORT_PARSE_SLOTS.acquire(blocking=False):
        held += 1
    for _ in range(held):
        svc._IMPORT_PARSE_SLOTS.release()
    assert held == svc.MAX_CONCURRENT_IMPORT_PARSES


def test_per_dish_caps_count_distinct_courses_and_tags(client, auth_headers):
    tags = json.dumps(["Veloce", "veloce", "VELOCE"] * 20)
    payload = [{"title": "Ripetuto", "status": "OK", "courses": ["Primo"] * 30, "tags": json.loads(tags)}]
    body = _post(client, auth_headers, "rep.json", json.dumps(payload).encode())
    assert body["created"] == 1 and body["errors"] == [], body


def test_skip_mode_budget_and_orphans_cover_sources_and_tags_too(client, auth_headers):
    _post(client, auth_headers, "a.csv", f"{HEADER}\nPasta,OK,Primo\n".encode())
    before = _tags(client, auth_headers)
    content = "title,status,courses,source_type,tags\nPasta,OK,Primo,FonteNuova,tagnuovo\n"
    body = _post(client, auth_headers, "b.csv", content.encode())
    assert body["skipped"] == 1 and body["created_sources"] == []
    assert _tags(client, auth_headers) == before
    sources = [s["name"] for s in client.get("/api/v1/taxonomies/sources", headers=auth_headers).json()]
    assert "FonteNuova" not in sources


def test_update_mode_new_taxonomy_counts_against_the_file_budget(client, auth_headers):
    _post(client, auth_headers, "a.csv", f"{HEADER}\nPasta,OK,Primo\n".encode())
    names = [f"extra{i}" for i in range(svc.MAX_NEW_TAXONOMY_PER_FILE + 1)]
    rows = "".join(f"Pasta,OK,{n}\n" for n in names)
    res = client.post(IMPORT, headers=auth_headers, data={"mode": "update"},
                      files={"file": ("u.csv", (HEADER + "\n" + rows).encode(), "text/csv")})
    body = res.json()
    assert svc.TOO_MANY_NEW_TAXONOMY_MESSAGE in [e["error"] for e in body["errors"]]
    assert len(body["created_courses"]) <= svc.MAX_NEW_TAXONOMY_PER_FILE


def test_a_repeated_course_in_one_row_is_one_course(client, auth_headers):
    # Before S69 the second "Primo" queued a duplicate link row and the commit failed.
    body = _post(client, auth_headers, "dup.csv", f'{HEADER}\nPasta,OK,"Primo, primo"\n'.encode())
    assert body["created"] == 1 and body["errors"] == [], body


def test_worker_also_forbids_file_writes_and_new_processes():
    probe = (
        "import importlib.util, resource, sys\n"
        f"spec = importlib.util.spec_from_file_location('w', {svc.XLSX_WORKER_PATH!r})\n"
        "w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)\n"
        "w._set_limits(512 * 1024 * 1024, 5)\n"
        "print(resource.getrlimit(resource.RLIMIT_FSIZE), resource.getrlimit(resource.RLIMIT_NPROC))\n"
    )
    import subprocess
    import sys
    out = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "(0, 0) (0, 0)"


def test_worker_still_reads_a_normal_file_under_every_limit():
    rows, errors = _parse_rows_from_bytes(_base(), "ok.xlsx")
    assert errors == [] and rows[0]["title"] == "Lasagne"


def test_a_lone_surrogate_in_a_cell_is_replaced_not_reported_as_too_complex():
    data = _xlsx([HEADER.split(","), ["Lasagne_xD800_", "Da provare", "Primo"]])
    rows, errors = _parse_rows_from_bytes(data, "sur.xlsx")
    assert errors == [] and rows[0]["title"].startswith("Lasagne")
    rows[0]["title"].encode("utf-8")  # valid UTF-8: it can reach PostgreSQL


def test_non_dumpable_process_hides_its_environ_from_a_peer():
    import os
    import subprocess
    import sys

    if os.geteuid() == 0:
        pytest.skip("root reads every /proc file")
    probe = (
        "import os, sys\n"
        f"sys.path.insert(0, {os.getcwd()!r})\n"
        "from app.core.process_hardening import make_process_non_dumpable\n"
        "assert make_process_non_dumpable()\n"
        "print(os.stat('/proc/self/environ').st_uid)\n"
    )
    out = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, text=True, check=True,
                         env={"PATH": os.environ.get("PATH", "")}).stdout
    assert out.strip() == "0"


def test_replaced_too_large_answer_carries_the_cors_headers(client, auth_headers):
    from app.core.config import settings

    origin = settings.cors_origin_list[0]
    body, content_type = _multipart("big.csv", b"x" * (svc.MAX_FILE_SIZE + 200_000))
    res = client.post(IMPORT, headers={**auth_headers, "Content-Type": content_type, "Origin": origin}, content=body)
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == origin  # a cross-origin SPA can read the message


def test_body_limit_matches_the_route_path_behind_a_root_path_prefix():
    from app.core.body_limit import BodyLimitMiddleware

    route = BodyLimitMiddleware._route_path
    assert route({"path": "/pfx/api/v1/dishes/import", "root_path": "/pfx"}) == "/api/v1/dishes/import"
    assert route({"path": "/api/v1/dishes/import", "root_path": ""}) == "/api/v1/dishes/import"
    assert route({"path": "/pfxother/api", "root_path": "/pfx"}) == "/pfxother/api"


def test_body_limit_stops_an_oversized_upload_behind_a_root_path(db_session):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, root_path="/pfx") as prefixed:
        body, content_type = _multipart("big.csv", b"x" * (svc.MAX_FILE_SIZE + 200_000))
        res = prefixed.post("/pfx" + IMPORT, headers={"Content-Type": content_type}, content=body)
    assert res.status_code == 200
    assert res.json()["errors"][0]["error"] == svc.FILE_TOO_LARGE_MESSAGE


def test_the_whole_slot_wait_is_bounded_by_one_deadline(monkeypatch):
    monkeypatch.setattr(svc, "IMPORT_SLOT_WAIT_SECONDS", 0.4)
    assert svc._XLSX_PARSE_LOCK.acquire(blocking=False)
    try:
        started = time.monotonic()
        assert _parse_rows_from_bytes(_base(), "a.xlsx") == ([], [IMPORT_BUSY_MESSAGE])
        assert time.monotonic() - started < 0.4 + 0.3  # slot free at once, so the lock wait fills the deadline
    finally:
        svc._XLSX_PARSE_LOCK.release()
