"""S30 / TG-3: characterization of dish import/export edge cases (tests only).

Tests named `*_currently_*` pin behavior that looks questionable; each one is referenced from the S30
findings in docs/TEST_PLAN.md and must not be "fixed" here.
"""
import csv
import io
import json

import openpyxl
import pytest
from dialects import ON_BOTH_DIALECTS

from app.routers.dishes import IMPORT_READ_CHUNK_SIZE
from app.services.dishes_import_export import MAX_FILE_SIZE

IMPORT = "/api/v1/dishes/import"
HEADER = "title,description,notes,status,source_type,courses,tags,source_reference,source_url\n"


def _import(client, headers, content, filename="dishes.csv", mode="skip", content_type="text/csv"):
    if isinstance(content, str):
        content = content.encode("utf-8")
    return client.post(IMPORT, headers=headers, files={"file": (filename, content, content_type)}, data={"mode": mode})


def _dishes(client, headers):
    return client.get("/api/v1/dishes", headers=headers).json()


def _xlsx_bytes(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _register_second_household(client):
    res = client.post("/api/v1/auth/register", json={"name": "Altri", "email": "altri@example.com", "password": "Password123!"})
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


# --- request level -------------------------------------------------------------------------------

def test_import_requires_authentication(client):
    res = client.post(IMPORT, files={"file": ("a.csv", b"x", "text/csv")})
    assert res.status_code == 401


def test_import_without_file_is_422(client, auth_headers):
    assert client.post(IMPORT, headers=auth_headers, data={"mode": "skip"}).status_code == 422


def test_import_with_invalid_mode_is_400(client, auth_headers):
    res = _import(client, auth_headers, HEADER, mode="overwrite")
    assert res.status_code == 400


def test_import_without_mode_defaults_to_skip(client, auth_headers):
    row = '"Pasta","","","OK","","Primo","","",""\n'
    _import(client, auth_headers, HEADER + row)
    res = client.post(IMPORT, headers=auth_headers, files={"file": ("d.csv", (HEADER + row).encode(), "text/csv")})
    assert res.status_code == 200
    assert res.json()["skipped"] == 1 and res.json()["created"] == 0


# --- empty / malformed files -------------------------------------------------------------------------

@pytest.mark.parametrize("filename,expected", [
    ("empty.csv", "vuoto"),
    ("empty.xlsx", "Impossibile leggere il file Excel"),
    ("empty.json", "Impossibile leggere il file JSON"),
])
def test_empty_file_reports_a_parse_error_without_creating_anything(client, auth_headers, filename, expected):
    res = _import(client, auth_headers, b"", filename=filename)
    assert res.status_code == 200
    body = res.json()
    assert body["total_rows"] == 0 and body["created"] == 0
    assert body["errors"][0]["row"] == 0
    assert expected in body["errors"][0]["error"]
    assert _dishes(client, auth_headers) == []


def test_header_only_csv_imports_nothing_without_errors(client, auth_headers):
    body = _import(client, auth_headers, HEADER).json()
    assert body == {"total_rows": 0, "created": 0, "updated": 0, "skipped": 0, "errors": [],
                    "created_courses": [], "created_sources": []}


def test_malformed_xlsx_reports_error(client, auth_headers):
    body = _import(client, auth_headers, b"this is not a zip archive", filename="broken.xlsx").json()
    assert body["created"] == 0
    assert "Impossibile leggere il file Excel" in body["errors"][0]["error"]


def test_malformed_json_reports_error(client, auth_headers):
    body = _import(client, auth_headers, '[{"title": "x",', filename="broken.json").json()
    assert body["created"] == 0
    assert "Impossibile leggere il file JSON" in body["errors"][0]["error"]


@pytest.mark.parametrize("payload,message", [
    ('"just a string"', "array di piatti"),
    ("42", "array di piatti"),
    ('{"foo": []}', "array di piatti o una chiave 'dishes'"),
    ('{"dishes": "nope"}', "array di piatti o una chiave 'dishes'"),
])
def test_json_with_unsupported_top_level_shape_reports_error(client, auth_headers, payload, message):
    body = _import(client, auth_headers, payload, filename="x.json").json()
    assert body["created"] == 0
    assert message in body["errors"][0]["error"]


def test_json_accepts_dishes_and_items_wrapper_keys_and_skips_non_object_items(client, auth_headers):
    dish = {"title": "Zuppa", "status": "OK", "courses": ["Primo"]}
    wrapped = json.dumps({"dishes": [dish, "junk", 7, None]})
    body = _import(client, auth_headers, wrapped, filename="w.json").json()
    assert body["created"] == 1 and body["errors"] == []

    other = json.dumps({"items": [{"title": "Frittata", "status": "OK", "courses": "Secondo"}]})
    assert _import(client, auth_headers, other, filename="i.json").json()["created"] == 1


def test_json_row_numbers_are_item_indexes_unlike_csv_which_count_the_header(client, auth_headers):
    """Kept by decision (#62, 2026-12-08): JSON errors carry the 1-based item index, CSV/XLSX the spreadsheet
    row (header is row 1, so data starts at 2). The UI labels them 'Item N' and 'Row N' respectively."""
    items = json.dumps([{"title": "", "status": "OK", "courses": ["Primo"]}])
    assert _import(client, auth_headers, items, filename="r.json").json()["errors"][0]["row"] == 1
    csv_body = HEADER + '"","","","OK","","Primo","","",""\n'
    assert _import(client, auth_headers, csv_body).json()["errors"][0]["row"] == 2


# --- extension / content-type handling ---------------------------------------------------------------

@pytest.mark.parametrize("filename,content_type", [
    ("dishes.txt", "text/plain"), ("dishes.pdf", "application/pdf"), ("noext", ""), ("dishes.csv.txt", "text/csv"),
])
def test_unknown_extension_is_rejected_even_with_csv_content(client, auth_headers, filename, content_type):
    """#62 (decision 2026-12-08): only .xlsx, .csv and .json are accepted, as the UI states; valid CSV content
    under another name is not guessed. Same shape as the other file-level errors (row 0, nothing created)."""
    res = _import(client, auth_headers, HEADER + '"Minestrone","","","OK","","Primo","","",""\n',
                  filename=filename, content_type=content_type or "application/octet-stream")
    assert res.status_code == 200
    body = res.json()
    assert body["created"] == 0 and body["total_rows"] == 0
    assert [e["row"] for e in body["errors"]] == [0]
    assert "Formato non supportato" in body["errors"][0]["error"]
    assert _dishes(client, auth_headers) == []


def test_extension_is_matched_case_insensitively(client, auth_headers):
    xlsx = _xlsx_bytes([["title", "status", "courses"], ["Gnocchi", "OK", "Primo"]])
    assert _import(client, auth_headers, xlsx, filename="DISHES.XLSX").json()["created"] == 1


def test_binary_content_named_csv_creates_nothing(client, auth_headers):
    body = _import(client, auth_headers, _xlsx_bytes([["title"], ["x"]]), filename="fake.csv").json()
    assert body["created"] == 0


# --- size limit ---------------------------------------------------------------------------------------

def test_file_over_max_size_is_rejected_with_row_zero_error(client, auth_headers):
    big = b"a" * (MAX_FILE_SIZE + 1)
    body = _import(client, auth_headers, big).json()
    assert body["total_rows"] == 0 and body["created"] == 0
    assert len(body["errors"]) == 1
    assert body["errors"][0]["row"] == 0 and "5 MB" in body["errors"][0]["error"]


# fixes #55: the upload is read in chunks and abandoned as soon as the limit is exceeded
def test_oversized_upload_is_not_read_in_full(client, auth_headers, monkeypatch):
    from starlette.datastructures import UploadFile

    read_bytes = []
    original_read = UploadFile.read

    async def counting_read(self, size=-1):
        data = await original_read(self, size)
        read_bytes.append(len(data))
        return data

    monkeypatch.setattr(UploadFile, "read", counting_read)
    big = b"a" * (MAX_FILE_SIZE * 3)
    body = _import(client, auth_headers, big).json()
    assert body["errors"][0]["row"] == 0 and "5 MB" in body["errors"][0]["error"]
    assert sum(read_bytes) <= MAX_FILE_SIZE + IMPORT_READ_CHUNK_SIZE
    assert sum(read_bytes) < len(big)


def test_upload_just_over_the_limit_is_rejected_by_the_chunked_reader(client, auth_headers):
    body = _import(client, auth_headers, b"a" * (MAX_FILE_SIZE + 1)).json()
    assert body["total_rows"] == 0 and "5 MB" in body["errors"][0]["error"]


def test_file_of_exactly_max_size_is_still_parsed(client, auth_headers):
    row = '"Pasta","","","OK","","Primo","","",""\n'
    padding = MAX_FILE_SIZE - len((HEADER + row).encode())
    content = HEADER + row + "\n" * padding  # trailing blank lines are ignored by the parser
    assert len(content.encode()) == MAX_FILE_SIZE
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 1


# --- encodings, delimiters, headers ------------------------------------------------------------------

def test_utf8_bom_csv_is_supported(client, auth_headers):
    content = ("﻿" + HEADER + '"Crème brûlée","","","OK","","Dolce","","",""\n').encode("utf-8")
    assert _import(client, auth_headers, content).json()["created"] == 1
    assert _dishes(client, auth_headers)[0]["title"] == "Crème brûlée"


# fixes #54: the CSV delimiter is detected from the header line
def test_semicolon_delimited_csv_is_supported(client, auth_headers):
    content = "title;description;notes;status;source_type;courses\nPasta;Buona;;OK;;Primo\n"
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 1 and body["errors"] == []
    dish = _dishes(client, auth_headers)[0]
    assert dish["title"] == "Pasta" and dish["description"] == "Buona"


def test_semicolon_csv_keeps_commas_inside_values(client, auth_headers):
    content = 'titolo;stato;portate;tag\n"Pasta, fagioli";OK;Primo;Veloce, Light\n'
    assert _import(client, auth_headers, content).json()["created"] == 1
    dish = _dishes(client, auth_headers)[0]
    assert dish["title"] == "Pasta, fagioli"
    assert sorted(t["name"] for t in dish["tags"]) == ["Light", "Veloce"]


def test_tab_delimited_file_is_supported(client, auth_headers):
    """Tab-delimited content is detected inside a .csv file (a .tsv name is rejected since #62)."""
    content = "title\tstatus\tcourses\nPasta\tOK\tPrimo\n"
    assert _import(client, auth_headers, content, filename="d.csv").json()["created"] == 1


def test_comma_remains_the_default_delimiter(client, auth_headers):
    body = _import(client, auth_headers, "title,status,courses\nPasta,OK,Primo\n").json()
    assert body["created"] == 1


def test_a_semicolon_inside_a_comma_csv_value_does_not_change_the_delimiter(client, auth_headers):
    content = 'title,status,courses,notes\nPasta,OK,Primo,"a; b; c"\n'
    assert _import(client, auth_headers, content).json()["created"] == 1
    assert _dishes(client, auth_headers)[0]["notes"] == "a; b; c"


def test_delimiters_inside_quoted_header_names_do_not_count(client, auth_headers):
    content = '"a;b;c;d;e;f",title,status,courses\nx,Pasta,OK,Primo\n'
    assert _import(client, auth_headers, content).json()["created"] == 1


def test_italian_headers_are_recognized(client, auth_headers):
    content = ("titolo,descrizione,note,stato,fonte,portate,etichette,riferimento,link\n"
               "Pasta,Buona,Al dente,OK,Famiglia,Primo,Veloce,Nonna,example.org/p\n")
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 1 and body["errors"] == []
    dish = _dishes(client, auth_headers)[0]
    assert (dish["title"], dish["description"], dish["notes"]) == ("Pasta", "Buona", "Al dente")
    assert dish["source"]["source_reference"] == "Nonna" and dish["source"]["source_url"] == "https://example.org/p"
    assert [t["name"] for t in dish["tags"]] == ["Veloce"]


def test_italian_headers_work_in_json_too(client, auth_headers):
    items = json.dumps([{"titolo": "Pasta", "stato": "OK", "portate": ["Primo"], "etichette": ["Veloce", "Light"]}])
    assert _import(client, auth_headers, items, filename="t.json").json()["created"] == 1
    assert sorted(t["name"] for t in _dishes(client, auth_headers)[0]["tags"]) == ["Light", "Veloce"]


def test_an_exported_file_is_imported_back_with_a_semicolon_delimiter(client, auth_headers):
    _import(client, auth_headers, "title,status,courses\nPasta,OK,Primo\n")
    exported = client.get("/api/v1/dishes/export?format=csv", headers=auth_headers).content.decode("utf-8-sig")
    semicolon = "\n".join(";".join(f'"{c}"' for c in row) for row in csv.reader(io.StringIO(exported)))
    body = _import(client, auth_headers, semicolon).json()
    assert body["skipped"] == 1 and body["errors"] == []


def test_header_aliases_case_spaces_and_dashes_are_normalized(client, auth_headers):
    content = "Name,Desc,Note,Status,Source,Course,Reference,URL\nPasta,Buona,Al dente,OK,Famiglia,Primo,Nonna,example.org/p\n"
    assert _import(client, auth_headers, content).json()["created"] == 1
    dish = _dishes(client, auth_headers)[0]
    assert dish["title"] == "Pasta" and dish["description"] == "Buona" and dish["notes"] == "Al dente"
    assert dish["source"]["source_reference"] == "Nonna"
    assert dish["source"]["source_url"] == "https://example.org/p"  # scheme added when missing


def test_unknown_columns_are_ignored(client, auth_headers):
    content = "title,status,courses,calories\nPasta,OK,Primo,500\n"
    assert _import(client, auth_headers, content).json()["created"] == 1


def test_rows_shorter_than_header_and_blank_rows_are_tolerated(client, auth_headers):
    content = "title,status,courses,notes\nPasta,OK,Primo\n,,,\n\nRiso,OK,Primo,x\n"
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 2 and body["errors"] == []
    assert body["total_rows"] == 2  # blank rows are not counted


def test_xlsx_import_with_numeric_cells_and_header_aliases(client, auth_headers):
    xlsx = _xlsx_bytes([["Title", "Status", "Courses", "Notes"], [2024, "OK", "Primo", 3.5]])
    assert _import(client, auth_headers, xlsx, filename="n.xlsx").json()["created"] == 1
    dish = _dishes(client, auth_headers)[0]
    assert dish["title"] == "2024" and dish["notes"] == "3.5"


def test_courses_accepted_in_json_array_brackets_parentheses_and_plain_forms(client, auth_headers):
    rows = [
        ("A", '"[""Primo"", ""Secondo""]"'),
        ("B", '"Primo, Secondo"'),
        ("C", '"(Primo, Dolce)"'),
        ("D", '"[\'Primo\']"'),
    ]
    content = "title,status,courses\n" + "\n".join(f"{t},OK,{c}" for t, c in rows) + "\n"
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 4 and body["errors"] == []
    by_title = {d["title"]: sorted(c["name"] for c in d["courses"]) for d in _dishes(client, auth_headers)}
    assert by_title == {"A": ["Primo", "Secondo"], "B": ["Primo", "Secondo"], "C": ["Dolce", "Primo"], "D": ["Primo"]}


def test_empty_courses_brackets_is_a_row_error(client, auth_headers):
    content = 'title,status,courses\nPasta,OK,[]\n'
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 0 and "portata" in body["errors"][0]["error"]


# --- unknown lookup values -----------------------------------------------------------------------------

def test_status_can_be_matched_by_code_by_name_and_by_custom_label(client, auth_headers):
    statuses = client.get("/api/v1/taxonomies/statuses", headers=auth_headers).json()
    to_try = next(s for s in statuses if s["code"] == "to_try")
    client.put(f"/api/v1/taxonomies/statuses/{to_try['id']}", headers=auth_headers, json={"custom_label": "Sperimentale"})
    content = "title,status,courses\nA,to_try,Primo\nB,DA PROVARE,Primo\nC,sperimentale,Primo\nD,favorite,Primo\n"
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 4, body["errors"]


# fixes #54: still created, but reported in the result so a typo is visible
def test_unknown_course_is_created_and_reported_in_the_result(client, auth_headers):
    body = _import(client, auth_headers, "title,status,courses\nPasta,OK,Piattino\n").json()
    assert body["created"] == 1 and body["errors"] == []
    assert body["created_courses"] == ["Piattino"] and body["created_sources"] == []
    courses = client.get("/api/v1/taxonomies/courses", headers=auth_headers).json()
    assert next(c for c in courses if c["name"] == "Piattino")["is_custom"] is True


def test_unknown_source_type_is_created_and_reported_in_the_result(client, auth_headers):
    body = _import(client, auth_headers, "title,status,courses,source_type\nPasta,OK,Primo,Rivista di cucina\n").json()
    assert body["created_sources"] == ["Rivista di cucina"] and body["created_courses"] == []
    sources = client.get("/api/v1/taxonomies/sources", headers=auth_headers).json()
    created = next(s for s in sources if s["name"] == "Rivista di cucina")
    assert created["is_custom"] is True and created["icon"] == "book"


def test_a_new_course_used_by_several_rows_is_reported_once(client, auth_headers):
    content = "title,status,courses\nA,OK,Piattino\nB,OK,piattino\nC,OK,Primo\n"
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 3 and body["created_courses"] == ["Piattino"]


def test_existing_courses_and_sources_are_not_reported(client, auth_headers):
    # "Primo" and "Sito Web" are default entries of every household, matched case-insensitively
    body = _import(client, auth_headers, "title,status,courses,source_type\nPasta,OK,PRIMO,sito web\n").json()
    assert body["created"] == 1 and body["created_courses"] == [] and body["created_sources"] == []


def test_a_skipped_row_creates_no_course_source_or_tag(client, auth_headers):
    # S69: skip mode decides before creating anything. It used to leave the row's new course (and source, tags)
    # behind as orphans and reported the course; the characterization of that behavior is replaced on purpose.
    _import(client, auth_headers, "title,status,courses\nPasta,OK,Primo\n")
    before = [c["name"] for c in client.get("/api/v1/taxonomies/courses", headers=auth_headers).json()]
    tags_before = client.get("/api/v1/taxonomies/tags", headers=auth_headers).json()
    body = _import(client, auth_headers, "title,status,courses,source_type,tags\nPasta,OK,Piattino,Libro,nuovo\n").json()
    assert body["skipped"] == 1 and body["created_courses"] == [] and body["created_sources"] == []
    assert [c["name"] for c in client.get("/api/v1/taxonomies/courses", headers=auth_headers).json()] == before
    assert client.get("/api/v1/taxonomies/tags", headers=auth_headers).json() == tags_before


def test_courses_and_sources_of_rejected_rows_are_not_reported(client, auth_headers):
    content = f"title,status,courses,source_type\nA,NOPE,Novita,NuovaFonte\nB,OK,Primo,{'s' * 51}\n"
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 0 and body["created_courses"] == [] and body["created_sources"] == []


def test_course_and_source_matching_is_case_insensitive_and_reuses_existing_records(client, auth_headers):
    before = len(client.get("/api/v1/taxonomies/courses", headers=auth_headers).json())
    _import(client, auth_headers, "title,status,courses,source_type\nPasta,OK,PRIMO,famiglia\n")
    assert len(client.get("/api/v1/taxonomies/courses", headers=auth_headers).json()) == before


def test_row_without_status_is_an_error(client, auth_headers):
    body = _import(client, auth_headers, "title,status,courses\nPasta,,Primo\n").json()
    assert body["created"] == 0 and "'status' è obbligatorio" in body["errors"][0]["error"]


# --- long values -----------------------------------------------------------------------------------------
# PostgreSQL enforces VARCHAR lengths (SQLite does not), so these also run there (Issue #60).

# fixes #49: the column limits are enforced per row (PostgreSQL would otherwise fail the whole import at commit)
@ON_BOTH_DIALECTS
def test_title_over_200_chars_is_reported_as_a_row_error_and_valid_rows_are_imported(client, auth_headers):
    content = f"title,status,courses\n{'T' * 201},OK,Primo\nPasta,OK,Primo\n{'T' * 200},OK,Primo\n"
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 2
    assert [e["row"] for e in body["errors"]] == [2]
    assert "200" in body["errors"][0]["error"]
    assert sorted(len(d["title"]) for d in _dishes(client, auth_headers)) == [5, 200]


@ON_BOTH_DIALECTS
def test_source_reference_and_url_over_the_column_limit_are_row_errors(client, auth_headers):
    content = ("title,status,courses,source_reference,source_url\n"
               f"A,OK,Primo,{'r' * 256},\n"
               f"B,OK,Primo,,https://x.example/{'u' * 1000}\n"
               f"C,OK,Primo,{'r' * 255},https://x.example/{'u' * 900}\n")
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 1
    assert [(e["row"], e["dish_title"]) for e in body["errors"]] == [(2, "A"), (3, "B")]
    assert [d["title"] for d in _dishes(client, auth_headers)] == ["C"]


@ON_BOTH_DIALECTS
def test_a_row_rejected_for_length_does_not_create_courses_tags_or_sources(client, auth_headers):
    content = f"title,status,courses,tags,source_type,source_reference\nA,OK,Novita,NuovoTag,NuovaFonte,{'r' * 256}\n"
    assert _import(client, auth_headers, content).json()["created"] == 0
    assert "Novita" not in [c["name"] for c in client.get("/api/v1/taxonomies/courses", headers=auth_headers).json()]
    assert client.get("/api/v1/taxonomies/tags", headers=auth_headers).json() == []
    assert "NuovaFonte" not in [x["name"] for x in client.get("/api/v1/taxonomies/sources", headers=auth_headers).json()]


@ON_BOTH_DIALECTS
def test_course_and_source_names_over_50_chars_are_row_errors(client, auth_headers):
    content = ("title,status,courses,source_type\n"
               f"A,OK,{'c' * 51},\n"
               f"B,OK,Primo,{'s' * 51}\n"
               f"C,OK,{'c' * 50},{'s' * 50}\n")
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 1
    assert [e["row"] for e in body["errors"]] == [2, 3]


@ON_BOTH_DIALECTS
def test_create_dish_api_does_enforce_title_limit(client, auth_headers):
    status_id = client.get("/api/v1/taxonomies/statuses", headers=auth_headers).json()[0]["id"]
    course_id = client.get("/api/v1/taxonomies/courses", headers=auth_headers).json()[0]["id"]
    res = client.post("/api/v1/dishes", headers=auth_headers,
                      json={"title": "T" * 201, "status_id": status_id, "course_ids": [course_id]})
    assert res.status_code == 422


@ON_BOTH_DIALECTS
def test_long_description_and_notes_are_stored_in_full(client, auth_headers):
    text = "lorem " * 5000
    content = f'title,status,courses,description,notes\nPasta,OK,Primo,"{text}","{text}"\n'
    assert _import(client, auth_headers, content).json()["created"] == 1
    dish = _dishes(client, auth_headers)[0]
    assert dish["description"] == text.strip() and dish["notes"] == text.strip()


@ON_BOTH_DIALECTS
def test_imported_tag_longer_than_50_chars_is_truncated(client, auth_headers):
    content = f"title,status,courses,tags\nPasta,OK,Primo,{'x' * 80}\n"
    assert _import(client, auth_headers, content).json()["created"] == 1
    assert [t["name"] for t in _dishes(client, auth_headers)[0]["tags"]] == ["x" * 50]


# --- tags ----------------------------------------------------------------------------------------------------

def test_import_creates_missing_tags_with_default_color_and_reuses_existing_ones_case_insensitively(client, auth_headers):
    client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": "Veloce", "color": "#112233"})
    content = 'title,status,courses,tags\nPasta,OK,Primo,"veloce, Estivo, ESTIVO, , Nuovo"\n'
    assert _import(client, auth_headers, content).json()["created"] == 1

    tags = {t["name"]: t["color"] for t in client.get("/api/v1/taxonomies/tags", headers=auth_headers).json()}
    assert tags == {"Veloce": "#112233", "Estivo": "#16a34a", "Nuovo": "#16a34a"}
    assert sorted(t["name"] for t in _dishes(client, auth_headers)[0]["tags"]) == ["Estivo", "Nuovo", "Veloce"]


# fixes #50
def test_json_import_accepts_tags_as_a_list(client, auth_headers):
    items = json.dumps([{"title": "Pasta", "status": "OK", "courses": ["Primo"], "tags": ["Veloce", "Light"]}])
    assert _import(client, auth_headers, items, filename="t.json").json()["created"] == 1
    names = sorted(t["name"] for t in _dishes(client, auth_headers)[0]["tags"])
    assert names == ["Light", "Veloce"]


def test_json_export_then_import_preserves_tags(client, auth_headers):
    _import(client, auth_headers, "title,status,courses,tags\nPasta,OK,Primo,\"Veloce, Light\"\n")
    exported = client.get("/api/v1/dishes/export?format=json", headers=auth_headers).content
    assert json.loads(exported)[0]["tags"] == ["Veloce", "Light"]
    body = _import(client, auth_headers, exported, filename="r.json", mode="update").json()
    assert (body["updated"], body["errors"]) == (1, [])
    assert sorted(t["name"] for t in _dishes(client, auth_headers)[0]["tags"]) == ["Light", "Veloce"]
    assert sorted(t["name"] for t in client.get("/api/v1/taxonomies/tags", headers=auth_headers).json()) == ["Light", "Veloce"]


def test_json_tags_as_a_plain_string_are_still_split_on_commas(client, auth_headers):
    items = json.dumps([{"title": "Pasta", "status": "OK", "courses": ["Primo"], "tags": "Veloce, Light"}])
    _import(client, auth_headers, items, filename="t.json")
    assert sorted(t["name"] for t in _dishes(client, auth_headers)[0]["tags"]) == ["Light", "Veloce"]


def test_update_mode_replaces_tags_and_courses(client, auth_headers):
    _import(client, auth_headers, "title,status,courses,tags\nPasta,OK,Primo,Veloce\n")
    body = _import(client, auth_headers, "title,status,courses,tags\npasta,OK,Secondo,Light\n", mode="update").json()
    assert body["updated"] == 1 and body["created"] == 0
    dish = _dishes(client, auth_headers)[0]
    assert dish["title"] == "pasta"  # title takes the casing of the imported row
    assert [t["name"] for t in dish["tags"]] == ["Light"]
    assert [c["name"] for c in dish["courses"]] == ["Secondo"]


# --- partial failure / duplicates ----------------------------------------------------------------------------

def test_valid_rows_are_committed_even_when_other_rows_fail(client, auth_headers):
    content = "title,status,courses\nA,OK,Primo\nB,NOPE,Primo\nC,OK,\nD,OK,Primo\n"
    body = _import(client, auth_headers, content).json()
    assert body["total_rows"] == 4 and body["created"] == 2
    assert [e["row"] for e in body["errors"]] == [3, 4]
    assert {e["dish_title"] for e in body["errors"]} == {"B", "C"}
    assert sorted(d["title"] for d in _dishes(client, auth_headers)) == ["A", "D"]


def test_duplicates_inside_the_same_file_are_skipped_in_skip_mode(client, auth_headers):
    content = "title,status,courses\nPasta,OK,Primo\n pasta ,OK,Primo\nPASTA,OK,Secondo\n"
    body = _import(client, auth_headers, content).json()
    assert (body["created"], body["skipped"], body["updated"]) == (1, 2, 0)


# fixes #51
def test_duplicates_inside_the_same_file_in_update_mode_last_row_wins(client, auth_headers):
    content = "title,status,courses,tags,notes\nPasta,OK,Primo,Veloce,prima\npasta,OK,Secondo,Light,seconda\n"
    body = _import(client, auth_headers, content, mode="update").json()
    assert (body["created"], body["updated"]) == (1, 1)
    dish = _dishes(client, auth_headers)[0]
    assert [c["name"] for c in dish["courses"]] == ["Secondo"]
    assert [t["name"] for t in dish["tags"]] == ["Light"]
    assert dish["notes"] == "seconda" and dish["title"] == "pasta"
    assert len(_dishes(client, auth_headers)) == 1


def test_two_duplicates_with_only_courses_in_update_mode_last_row_wins(client, auth_headers):
    # No new tag is created here, so nothing else flushes the session between the two rows.
    content = "title,status,courses\nPasta,OK,Primo\npasta,OK,Secondo\n"
    body = _import(client, auth_headers, content, mode="update").json()
    assert (body["created"], body["updated"]) == (1, 1)
    assert [c["name"] for c in _dishes(client, auth_headers)[0]["courses"]] == ["Secondo"]


def test_three_duplicates_in_update_mode_keep_only_the_last_courses(client, auth_headers):
    content = "title,status,courses\nPasta,OK,Primo\nPasta,OK,Secondo\nPasta,OK,Dolce\n"
    assert _import(client, auth_headers, content, mode="update").json()["updated"] == 2
    assert [c["name"] for c in _dishes(client, auth_headers)[0]["courses"]] == ["Dolce"]


def test_skip_mode_leaves_existing_dish_untouched(client, auth_headers):
    _import(client, auth_headers, "title,status,courses,notes\nPasta,OK,Primo,originale\n")
    body = _import(client, auth_headers, "title,status,courses,notes\nPasta,OK,Primo,nuova\n").json()
    assert body["skipped"] == 1
    assert _dishes(client, auth_headers)[0]["notes"] == "originale"


def test_update_mode_clears_optional_fields_missing_from_the_file(client, auth_headers):
    _import(client, auth_headers, "title,status,courses,notes,description\nPasta,OK,Primo,n,d\n")
    _import(client, auth_headers, "title,status,courses\nPasta,OK,Primo\n", mode="update")
    dish = _dishes(client, auth_headers)[0]
    assert dish["notes"] is None and dish["description"] is None


# --- formula injection ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("payload", ["=1+2", "+1", "-1", "@SUM(A1)"])
def test_export_neutralizes_formula_prefixes_in_all_formats(client, auth_headers, payload):
    status_id = client.get("/api/v1/taxonomies/statuses", headers=auth_headers).json()[0]["id"]
    course_id = client.get("/api/v1/taxonomies/courses", headers=auth_headers).json()[0]["id"]
    res = client.post("/api/v1/dishes", headers=auth_headers, json={
        "title": payload, "description": payload, "notes": payload, "source_reference": payload,
        "status_id": status_id, "course_ids": [course_id],
    })
    assert res.status_code == 201, res.text
    expected = f"'{payload}"

    csv_rows = list(csv.DictReader(io.StringIO(client.get("/api/v1/dishes/export?format=csv", headers=auth_headers).content.decode("utf-8-sig"))))
    assert [csv_rows[0][k] for k in ("title", "description", "notes", "source_reference")] == [expected] * 4

    ws = openpyxl.load_workbook(io.BytesIO(client.get("/api/v1/dishes/export?format=xlsx", headers=auth_headers).content)).active
    header = [c.value for c in ws[1]]
    row = {h: c.value for h, c in zip(header, ws[2])}
    assert [row[k] for k in ("title", "description", "notes", "source_reference")] == [expected] * 4
    assert all(ws.cell(row=2, column=i).data_type != "f" for i in range(1, len(header) + 1))

    data = client.get("/api/v1/dishes/export?format=json", headers=auth_headers).json()
    assert [data[0][k] for k in ("title", "description", "notes", "source_reference")] == [expected] * 4


def test_export_neutralizes_formula_in_tags_and_custom_status_label(client, auth_headers):
    statuses = client.get("/api/v1/taxonomies/statuses", headers=auth_headers).json()
    ok = next(s for s in statuses if s["code"] == "ok")
    client.put(f"/api/v1/taxonomies/statuses/{ok['id']}", headers=auth_headers, json={"custom_label": "=EVIL()"})
    course_id = client.get("/api/v1/taxonomies/courses", headers=auth_headers).json()[0]["id"]
    client.post("/api/v1/dishes", headers=auth_headers, json={
        "title": "Pasta", "status_id": ok["id"], "course_ids": [course_id], "tags": [{"name": "=1+1"}]})

    rows = list(csv.DictReader(io.StringIO(client.get("/api/v1/dishes/export?format=csv", headers=auth_headers).content.decode("utf-8-sig"))))
    assert rows[0]["status"] == "'=EVIL()"
    assert rows[0]["tags"] == "'=1+1"
    # JSON is not a spreadsheet format: the tag list is exported verbatim (pinned).
    assert client.get("/api/v1/dishes/export?format=json", headers=auth_headers).json()[0]["tags"] == ["=1+1"]


def test_leading_tab_and_carriage_return_are_stripped_before_the_prefix_check(client, auth_headers):
    body = _import(client, auth_headers, 'title,status,courses\n"\t=cmd",OK,Primo\n').json()
    assert body["created"] == 1
    assert _dishes(client, auth_headers)[0]["title"] == "'=cmd"


def test_imported_formula_is_stored_with_a_quote_prefix(client, auth_headers):
    _import(client, auth_headers, 'title,status,courses,description\n=1+2,OK,Primo,@x\n')
    dish = _dishes(client, auth_headers)[0]
    assert dish["title"] == "'=1+2" and dish["description"] == "'@x"


# fixes #52: the canonical stored form is the neutralized one, and importing an exported file is idempotent
@pytest.mark.parametrize("fmt,name", [("csv", "r.csv"), ("xlsx", "r.xlsx"), ("json", "r.json")])
def test_export_then_import_roundtrip_of_a_formula_title_is_idempotent(client, auth_headers, fmt, name):
    _import(client, auth_headers, "title,status,courses\n=1+2,OK,Primo\n")
    exported = client.get(f"/api/v1/dishes/export?format={fmt}", headers=auth_headers).content
    body = _import(client, auth_headers, exported, filename=name).json()
    assert body["created"] == 0 and body["skipped"] == 1, body
    assert [d["title"] for d in _dishes(client, auth_headers)] == ["'=1+2"]


def test_roundtrip_of_a_formula_title_in_update_mode_updates_instead_of_duplicating(client, auth_headers):
    _import(client, auth_headers, "title,status,courses\n=1+2,OK,Primo\n")
    exported = client.get("/api/v1/dishes/export?format=csv", headers=auth_headers).content
    body = _import(client, auth_headers, exported, mode="update").json()
    assert body["created"] == 0 and body["updated"] == 1
    assert [d["title"] for d in _dishes(client, auth_headers)] == ["'=1+2"]


def test_raw_and_already_escaped_formula_titles_are_the_same_dish(client, auth_headers):
    body = _import(client, auth_headers, "title,status,courses\n=1+2,OK,Primo\n'=1+2,OK,Primo\n").json()
    assert (body["created"], body["skipped"]) == (1, 1)


@pytest.mark.parametrize("payload", ["=1+2", "+1", "-1", "@SUM(A1)"])
def test_formula_defense_is_unchanged_after_a_roundtrip(client, auth_headers, payload):
    _import(client, auth_headers, f"title,status,courses,description\nPasta,OK,Primo,{payload}\n")
    exported = client.get("/api/v1/dishes/export?format=csv", headers=auth_headers).content
    _import(client, auth_headers, exported, mode="update")
    assert _dishes(client, auth_headers)[0]["description"] == f"'{payload}"
    rows = list(csv.DictReader(io.StringIO(client.get("/api/v1/dishes/export?format=csv", headers=auth_headers).content.decode("utf-8-sig"))))
    assert rows[0]["description"] == f"'{payload}"


def _create_dish_via_api(client, headers, title, tags=()):
    status_id = client.get("/api/v1/taxonomies/statuses", headers=headers).json()[0]["id"]
    course_id = client.get("/api/v1/taxonomies/courses", headers=headers).json()[0]["id"]
    res = client.post("/api/v1/dishes", headers=headers, json={
        "title": title, "status_id": status_id, "course_ids": [course_id], "tags": [{"name": t} for t in tags]})
    assert res.status_code == 201, res.text


@pytest.mark.parametrize("fmt,name", [("csv", "r.csv"), ("xlsx", "r.xlsx"), ("json", "r.json")])
def test_dish_and_tag_created_via_api_with_a_trigger_prefix_roundtrip_without_duplicates(client, auth_headers, fmt, name):
    # The API stores titles and tags raw ("-Zuppa"); the export escapes them ("'-Zuppa").
    _create_dish_via_api(client, auth_headers, "-Zuppa", tags=["-veloce"])
    exported = client.get(f"/api/v1/dishes/export?format={fmt}", headers=auth_headers).content
    body = _import(client, auth_headers, exported, filename=name).json()
    assert body["created"] == 0 and body["skipped"] == 1 and body["errors"] == [], body
    assert [d["title"] for d in _dishes(client, auth_headers)] == ["-Zuppa"]
    assert [t["name"] for t in client.get("/api/v1/taxonomies/tags", headers=auth_headers).json()] == ["-veloce"]


def test_update_mode_keeps_the_raw_title_of_an_api_created_dish(client, auth_headers):
    _create_dish_via_api(client, auth_headers, "-Zuppa")
    exported = client.get("/api/v1/dishes/export?format=csv", headers=auth_headers).content
    body = _import(client, auth_headers, exported, mode="update").json()
    assert body["updated"] == 1 and body["created"] == 0
    assert [d["title"] for d in _dishes(client, auth_headers)] == ["-Zuppa"]


def test_a_200_char_title_with_a_trigger_prefix_is_skipped_on_reimport(client, auth_headers):
    title = "-" + "z" * 199
    _create_dish_via_api(client, auth_headers, title)
    exported = client.get("/api/v1/dishes/export?format=csv", headers=auth_headers).content
    body = _import(client, auth_headers, exported).json()  # the exported form is 201 characters long
    assert body["skipped"] == 1 and body["errors"] == []
    body = _import(client, auth_headers, exported, mode="update").json()
    assert body["updated"] == 1 and body["errors"] == []
    assert [d["title"] for d in _dishes(client, auth_headers)] == [title]


def test_a_too_long_source_name_with_a_new_course_creates_nothing(client, auth_headers):
    content = f"title,status,courses,source_type\nA,OK,CorsoNuovo,{'s' * 51}\n"
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 0 and len(body["errors"]) == 1
    assert "CorsoNuovo" not in [c["name"] for c in client.get("/api/v1/taxonomies/courses", headers=auth_headers).json()]


def test_tags_that_differ_only_after_50_chars_are_one_tag(client, auth_headers):
    content = f'title,status,courses,tags\nA,OK,Primo,"{"t" * 50}x, {"t" * 50}y"\n'
    assert _import(client, auth_headers, content).json()["created"] == 1
    tags = client.get("/api/v1/taxonomies/tags", headers=auth_headers).json()
    assert [t["name"] for t in tags] == ["t" * 50]
    assert len(_dishes(client, auth_headers)[0]["tags"]) == 1


def test_export_import_roundtrip_of_regular_dishes_is_lossless(client, auth_headers):
    content = ('title,description,notes,status,source_type,courses,tags,source_reference,source_url\n'
               '"Pasta, fagioli","Con virgola","Riga1","OK","Famiglia","[""Primo"", ""Secondo""]","Veloce, Light","Nonna","https://x.example/a"\n')
    _import(client, auth_headers, content)
    before = _dishes(client, auth_headers)
    for fmt, name in (("csv", "r.csv"), ("xlsx", "r.xlsx"), ("json", "r.json")):
        exported = client.get(f"/api/v1/dishes/export?format={fmt}", headers=auth_headers).content
        body = _import(client, auth_headers, exported, filename=name).json()
        assert body["skipped"] == 1 and body["errors"] == [], (fmt, body)
    assert _dishes(client, auth_headers) == before


def test_export_rejects_unknown_format(client, auth_headers):
    assert client.get("/api/v1/dishes/export?format=pdf", headers=auth_headers).status_code == 422
    assert client.get("/api/v1/dishes/import-template?format=pdf", headers=auth_headers).status_code == 422


def test_export_and_template_require_authentication(client):
    assert client.get("/api/v1/dishes/export").status_code == 401
    assert client.get("/api/v1/dishes/import-template").status_code == 401


# --- tenant isolation ----------------------------------------------------------------------------------------------

def test_import_and_export_are_scoped_to_the_household(client, auth_headers):
    other = _register_second_household(client)
    _import(client, auth_headers, "title,status,courses,tags\nPasta,OK,Primo,Veloce\n")

    # Same title in the other household is not a duplicate and does not touch the first one.
    assert _import(client, other, "title,status,courses,notes\nPasta,OK,Primo,altro\n", mode="update").json()["created"] == 1
    assert [d["notes"] for d in _dishes(client, auth_headers)] == [None]
    assert [d["notes"] for d in _dishes(client, other)] == ["altro"]

    exported = client.get("/api/v1/dishes/export?format=json", headers=other).json()
    assert [d["title"] for d in exported] == ["Pasta"] and exported[0]["tags"] == []


def test_courses_sources_and_tags_created_by_import_are_not_visible_to_other_households(client, auth_headers):
    other = _register_second_household(client)
    _import(client, auth_headers, "title,status,courses,source_type,tags\nPasta,OK,Piattino,Rivista X,Privato\n")
    assert "Piattino" not in [c["name"] for c in client.get("/api/v1/taxonomies/courses", headers=other).json()]
    assert "Rivista X" not in [s["name"] for s in client.get("/api/v1/taxonomies/sources", headers=other).json()]
    assert client.get("/api/v1/taxonomies/tags", headers=other).json() == []


# --- #95: two headers of one file pointing at the same column ---

@pytest.mark.parametrize("header", ["titolo,title", "title,name", "title,status,source,fonte", "title,note,nota"])
def test_conflicting_headers_in_a_csv_are_rejected_with_a_clear_error(client, auth_headers, header):
    cols = header.split(",")
    content = header + "\n" + ",".join("x" for _ in cols) + "\n"
    body = _import(client, auth_headers, content).json()
    assert body["created"] == 0 and len(body["errors"]) == 1
    assert body["errors"][0]["row"] == 0 and "stesso campo" in body["errors"][0]["error"]
    assert _dishes(client, auth_headers) == []


def test_exported_source_type_and_source_columns_together_are_rejected(client, auth_headers):
    body = _import(client, auth_headers, "title,source_type,source\nPasta,Famiglia,Nonna\n").json()
    assert body["created"] == 0 and "source_type" in body["errors"][0]["error"]


def test_conflicting_headers_in_json_and_xlsx_are_rejected(client, auth_headers):
    items = json.dumps([{"title": "Pasta", "titolo": "Pizza"}])
    body = _import(client, auth_headers, items, filename="d.json").json()
    assert body["created"] == 0 and "stesso campo" in body["errors"][0]["error"]
    xlsx = _xlsx_bytes([["title", "nome"], ["Pasta", "Pizza"]])
    body = _import(client, auth_headers, xlsx, filename="d.xlsx").json()
    assert body["created"] == 0 and "stesso campo" in body["errors"][0]["error"]


def test_blank_headers_do_not_count_as_conflicts(client, auth_headers):
    assert _import(client, auth_headers, "title,,,status,courses\nPasta,,,OK,Primo\n").json()["created"] == 1


# --- #92: tag of exactly 50 characters starting with a formula trigger ---

def test_fifty_character_tag_with_a_trigger_prefix_does_not_create_a_duplicate(client, auth_headers):
    name = "-" + "a" * 49
    client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": name, "color": "#112233"})
    for _ in range(2):
        body = _import(client, auth_headers, f"title,status,courses,tags\nPasta,OK,Primo,{name}\n", mode="update").json()
        assert body["errors"] == []
    tags = client.get("/api/v1/taxonomies/tags", headers=auth_headers).json()
    assert [t["name"] for t in tags] == [name]


def test_new_fifty_character_trigger_tag_is_not_duplicated_on_reimport(client, auth_headers):
    name = "-" + "b" * 49
    for _ in range(3):
        _import(client, auth_headers, f"title,status,courses,tags\nPasta,OK,Primo,{name}\n", mode="update")
    tags = client.get("/api/v1/taxonomies/tags", headers=auth_headers).json()
    assert len(tags) == 1 and len(tags[0]["name"]) <= 50


def test_repeated_unknown_columns_are_still_ignored(client, auth_headers):
    assert _import(client, auth_headers, "title,extra,extra,status,courses\nPasta,a,b,OK,Primo\n").json()["created"] == 1


def test_a_repeated_known_header_is_rejected_with_its_own_message(client, auth_headers):
    body = _import(client, auth_headers, "title,title,status\nPasta,x,OK\n").json()
    assert body["created"] == 0 and "più di una volta" in body["errors"][0]["error"]


def test_two_trigger_tags_differing_only_at_character_50_in_one_row_do_not_crash(client, auth_headers):
    a, b = "-" + "a" * 48 + "X", "-" + "a" * 48 + "Y"
    body = _import(client, auth_headers, f'title,status,courses,tags\nD,OK,Primo,"{a},{b}"\n').json()
    assert body["created"] == 1 and body["errors"] == []
    assert len(_dishes(client, auth_headers)[0]["tags"]) == 1


# --- #92: exact stored form wins over the quote-insensitive match ---

@pytest.mark.parametrize("order", [("-x", "'-x"), ("'-x", "-x")])
def test_dishes_differing_only_by_the_neutralizing_quote_are_updated_separately(client, auth_headers, order):
    for title in order:  # the old "last loaded wins" made the outcome depend on this order
        _create_dish_via_api(client, auth_headers, title)
    # The neutralized form "'-x" hits the exact entry; the raw "-x" is not touched by this row.
    for _ in range(2):
        body = _import(client, auth_headers, "title,status,courses,notes\n'-x,OK,Primo,nota\n", mode="update").json()
        assert body["updated"] == 1 and body["created"] == 0 and body["errors"] == []
    notes = {d["title"]: d["notes"] for d in _dishes(client, auth_headers)}
    assert set(notes) == {"-x", "'-x"} and notes["'-x"] == "nota" and not notes["-x"]


def test_fifty_character_trigger_tag_is_not_merged_with_a_different_49_character_tag(client, auth_headers):
    short = "-" + "c" * 48
    long = "-" + "c" * 49
    client.post("/api/v1/taxonomies/tags", headers=auth_headers, json={"name": short, "color": "#112233"})
    assert _import(client, auth_headers, f"title,status,courses,tags\nPasta,OK,Primo,{long}\n").json()["created"] == 1
    names = sorted(t["name"] for t in client.get("/api/v1/taxonomies/tags", headers=auth_headers).json())
    assert len(names) == 2 and short in names
    assert [t["name"] for t in _dishes(client, auth_headers)[0]["tags"]] != [short]


def test_too_long_title_with_a_trigger_prefix_explains_the_199_limit(client, auth_headers):
    title = "-" + "t" * 199
    body = _import(client, auth_headers, f"title,status,courses\n{title},OK,Primo\n").json()
    assert body["created"] == 0 and "199" in body["errors"][0]["error"]
    plain = _import(client, auth_headers, f"title,status,courses\n{'t' * 201},OK,Primo\n").json()
    assert "199" not in plain["errors"][0]["error"]
