import csv
import io
import json
import re
import threading
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from xml.parsers import expat

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.dish import Dish, DishCourse, DishTag, Tag
from app.models.taxonomy import CourseType, DishStatus, SourceType
from app.schemas.dish import DishImportResult, DishImportRowError

# Security: formula injection triggers
DANGEROUS_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB
FILE_TOO_LARGE_MESSAGE = "Il file supera la dimensione massima consentita di 5 MB."

# SEC-F06 (#143): bounds on what one import may parse. openpyxl keeps some parts whole in memory even in
# read_only mode, with measured amplification over the XML size: styles ~130x, shared strings ~8x, and
# one sheet <row> ~30x (the row is built in full before max_col applies). Each of those is capped
# separately. The sheet streams row by row, but openpyxl builds every element it meets (a row's whole
# subtree, children of a cell, and any element outside the rows such as mergeCells or unknown tags), so
# an expat pre-scan bounds elements, text and attributes per row, per cell and outside the rows.
MAX_IMPORT_ROWS = 5000  # non-empty data rows (dishes) per file, every format
MAX_IMPORT_SCANNED_ROWS = 100_000  # physical xlsx rows read, blank ones included
MAX_IMPORT_COLUMNS = 64  # xlsx columns read per row; headers are mapped by name, extra columns are ignored
MAX_XLSX_UNCOMPRESSED_SIZE = 32 * 1024 * 1024  # sum of the declared sizes of every zip entry
MAX_XLSX_ZIP_ENTRIES = 1000
MAX_XLSX_SHARED_STRINGS_SIZE = 10 * 1024 * 1024  # xl/sharedStrings.xml, loaded whole (~8x)
MAX_XLSX_OTHER_XML_SIZE = 512 * 1024  # styles, workbook, theme, rels, docProps: each (styles ~130x)
MAX_XLSX_CELLS_PER_ROW = 1024  # <c> elements in one sheet <row>
MAX_XLSX_ELEMENTS_PER_ROW = 8 * MAX_XLSX_CELLS_PER_ROW  # any element in one <row> subtree (rich text included)
MAX_XLSX_CELL_TEXT = 64 * 1024  # characters of text in one sheet cell
MAX_XLSX_ROW_CHARS = 1024 * 1024  # text plus attribute values in one <row> subtree
MAX_XLSX_OUTSIDE_ROW_ELEMENTS = 20_000  # elements outside every <row> (cols, merges, validations, views...)
MAX_XLSX_OUTSIDE_ROW_CHARS = 1024 * 1024  # text plus attribute values outside every <row>
XLSX_SHEET_PREFIX = "xl/worksheets/"
TOO_MANY_ROWS_MESSAGE = f"Il file contiene più di {MAX_IMPORT_ROWS} piatti: dividilo in più file."
TOO_MANY_SCANNED_ROWS_MESSAGE = (
    f"Il file contiene più di {MAX_IMPORT_SCANNED_ROWS} righe, comprese quelle vuote: "
    "elimina le righe vuote in fondo e riprova."
)
XLSX_TOO_LARGE_MESSAGE = "Il file Excel è troppo grande una volta decompresso."
XLSX_ROW_TOO_LARGE_MESSAGE = "Il file Excel contiene una riga o una cella troppo grande."
IMPORT_BUSY_MESSAGE = "Un'altra importazione da Excel è in corso: riprova tra qualche secondo."

# One xlsx parse at a time per process, so concurrent uploads cannot add up their peak memory. A second
# upload is refused at once rather than queued: a queue would hold threadpool workers.
_XLSX_PARSE_LOCK = threading.Lock()

# Column limits of the `dishes` and taxonomy tables (PostgreSQL enforces them, SQLite does not)
MAX_TITLE_LENGTH = 200
MAX_SOURCE_REFERENCE_LENGTH = 255
MAX_SOURCE_URL_LENGTH = 1000
MAX_TAXONOMY_NAME_LENGTH = 50

# Canonical English headers for consistency across Excel, CSV and JSON
HEADER_COLUMNS = [
    "title",
    "description",
    "notes",
    "status",
    "source_type",
    "courses",
    "tags",
    "source_reference",
    "source_url",
]


def title_too_long_message(stored_title: str) -> str:
    message = f"Il titolo supera i {MAX_TITLE_LENGTH} caratteri consentiti."
    if stored_title.startswith("'") and stored_title[1:2] in DANGEROUS_FORMULA_PREFIXES:
        message += (
            f" Un titolo che inizia con uno di {' '.join(p for p in DANGEROUS_FORMULA_PREFIXES if p.strip())}"
            f" può averne al massimo {MAX_TITLE_LENGTH - 1}, perché viene salvato con un apice iniziale."
        )
    return message


def file_too_large_result() -> DishImportResult:
    """Import result returned when the uploaded file exceeds MAX_FILE_SIZE."""
    return DishImportResult(
        total_rows=0,
        created=0,
        updated=0,
        skipped=0,
        errors=[DishImportRowError(row=0, error=FILE_TOO_LARGE_MESSAGE)],
    )


def format_tags_field(tags: List[Any]) -> str:
    """Formats tags as a clean comma-separated list of names."""
    names = [dt.tag.name for dt in tags if dt.tag and dt.tag.name]
    return ", ".join(names)


def sanitize_for_export(val: Optional[str]) -> str:
    """Neutralizes spreadsheet formula injection by prepending a single quote."""
    if not val:
        return ""
    s = str(val).strip()
    if s.startswith(DANGEROUS_FORMULA_PREFIXES):
        return f"'{s}"
    return s


def sanitize_from_import(val: Optional[str]) -> Optional[str]:
    """Sanitizes text extracted from import file.

    The canonical stored form of a value that starts with a formula trigger is the neutralized one (leading
    single quote). A value already neutralized by our own export is un-escaped first and then neutralized again,
    so importing an exported file yields the same stored value (idempotent round-trip).
    """
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    s = _unescape_formula(s)
    if s.startswith(DANGEROUS_FORMULA_PREFIXES):
        s = f"'{s}"
    return s.strip()


def _unescape_formula(value: str) -> str:
    """Removes the single quote that neutralizes a leading formula trigger (inverse of the export escape)."""
    if value.startswith("'") and len(value) > 1 and value[1] in DANGEROUS_FORMULA_PREFIXES:
        return value[1:]
    return value


def _exact_key(value: str) -> str:
    """Case-insensitive key that keeps the neutralizing quote: looked up before the looser _match_key."""
    return value.strip().lower()


def _match_key(value: str) -> str:
    """Case-insensitive key used to match titles and tag names, ignoring the neutralizing quote.

    Dishes and tags created through the API are stored raw (e.g. "-Zuppa") while our export writes them
    escaped ("'-Zuppa") and the import stores the escaped form: all three must match the same entry.
    """
    return _unescape_formula(value.strip()).lower()


def parse_courses_field(raw_val: Any) -> List[str]:
    """Parses native list, single course, comma-separated list, or JSON array of courses."""
    if not raw_val:
        return []
    if isinstance(raw_val, list):
        return [str(x).strip().strip("'\"") for x in raw_val if str(x).strip()]

    s = str(raw_val).strip()
    if not s:
        return []

    # Check if enclosed in brackets: e.g. ["Secondo", "Piatto unico"]
    if (s.startswith("[") and s.endswith("]")) or (s.startswith("(") and s.endswith(")")):
        inner = s[1:-1].strip()
        if not inner:
            return []
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                res = [str(item).strip() for item in parsed if str(item).strip()]
                return [r.strip("'\"") for r in res if r]
        except Exception:
            pass
        parts = [p.strip().strip("'\"").strip() for p in inner.split(",")]
        return [p for p in parts if p]

    # Simple comma-separated or single string
    parts = [p.strip().strip("'\"").strip() for p in s.split(",")]
    return [p for p in parts if p]


def format_courses_field(courses: List[CourseType]) -> str:
    """Formats courses as JSON array string for clean Excel/CSV export."""
    names = [c.name for c in courses if c.name]
    if not names:
        return "[]"
    return json.dumps(names, ensure_ascii=False)


def export_dishes_to_xlsx(dishes: List[Dish]) -> bytes:
    """Generates an Excel workbook (.xlsx) containing dishes with English headers."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Dishes"

    # Style Header
    header_font = Font(name="Calibri", size=11, bold=True, color="1F2937")
    header_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")
    header_alignment = Alignment(horizontal="left", vertical="center")

    ws.append(HEADER_COLUMNS)
    for col_idx in range(1, len(HEADER_COLUMNS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment

    # Data Rows
    for dish in dishes:
        status_name = dish.status.custom_label if dish.status.custom_label else dish.status.lookup.name
        source_type_name = dish.source_type.name if dish.source_type else ""
        courses_str = format_courses_field([dc.course_type for dc in dish.courses if dc.course_type])
        tags_str = format_tags_field(dish.tags)

        row_data = [
            sanitize_for_export(dish.title),
            sanitize_for_export(dish.description or ""),
            sanitize_for_export(dish.notes or ""),
            sanitize_for_export(status_name),
            sanitize_for_export(source_type_name),
            courses_str,
            sanitize_for_export(tags_str),
            sanitize_for_export(dish.source_reference or ""),
            sanitize_for_export(dish.source_url or ""),
        ]
        ws.append(row_data)

    # Auto-fit column widths
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val_str = str(cell.value or "")
            if len(val_str) > max_len:
                max_len = len(val_str)
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 14), 50)

    # Freeze header row
    ws.freeze_panes = "A2"

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def export_dishes_to_csv(dishes: List[Dish]) -> bytes:
    """Generates a CSV file with RFC-4180 quoting, UTF-8 BOM encoding and English headers."""
    output = io.StringIO()
    writer = csv.writer(output, delimiter=",", quoting=csv.QUOTE_MINIMAL)

    writer.writerow(HEADER_COLUMNS)
    for dish in dishes:
        status_name = dish.status.custom_label if dish.status.custom_label else dish.status.lookup.name
        source_type_name = dish.source_type.name if dish.source_type else ""
        courses_str = format_courses_field([dc.course_type for dc in dish.courses if dc.course_type])
        tags_str = format_tags_field(dish.tags)

        writer.writerow([
            sanitize_for_export(dish.title),
            sanitize_for_export(dish.description or ""),
            sanitize_for_export(dish.notes or ""),
            sanitize_for_export(status_name),
            sanitize_for_export(source_type_name),
            courses_str,
            sanitize_for_export(tags_str),
            sanitize_for_export(dish.source_reference or ""),
            sanitize_for_export(dish.source_url or ""),
        ])

    return output.getvalue().encode("utf-8-sig")


def export_dishes_to_json(dishes: List[Dish]) -> bytes:
    """Generates a formatted JSON array with English keys."""
    data = []
    for dish in dishes:
        status_name = dish.status.custom_label if dish.status.custom_label else dish.status.lookup.name
        source_type_name = dish.source_type.name if dish.source_type else ""
        courses_list = [dc.course_type.name for dc in dish.courses if dc.course_type and dc.course_type.name]
        tags_list = [dt.tag.name for dt in dish.tags if dt.tag and dt.tag.name]

        data.append({
            "title": sanitize_for_export(dish.title),
            "description": sanitize_for_export(dish.description or ""),
            "notes": sanitize_for_export(dish.notes or ""),
            "status": sanitize_for_export(status_name),
            "source_type": sanitize_for_export(source_type_name),
            "courses": courses_list,
            "tags": tags_list,
            "source_reference": sanitize_for_export(dish.source_reference or ""),
            "source_url": sanitize_for_export(dish.source_url or ""),
        })

    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def generate_import_template(fmt: str) -> Tuple[bytes, str, str]:
    """Generates an example template in xlsx, csv, or json format with English keys."""
    example_dishes = [
        {
            "title": "Pasta al Pomodoro Fresco",
            "description": "Primo piatto tradizionale della cucina italiana con pomodoro e basilico fresco.",
            "notes": "Spolverare con Parmigiano Reggiano grattugiato a piacere.",
            "status": "OK",
            "source_type": "Famiglia",
            "courses_str": '["Primo"]',
            "courses_list": ["Primo"],
            "tags_str": "Veloce, Vegetariano",
            "tags_list": ["Veloce", "Vegetariano"],
            "source_reference": "Ricetta della nonna",
            "source_url": "",
        },
        {
            "title": "Arrosto di Vitello con Patate Novelle",
            "description": "Secondo piatto di carne con patate novelle al rosmarino.",
            "notes": "Cottura a fuoco lento 180°C per 90 minuti coperto con alluminio.",
            "status": "OK",
            "source_type": "Libro / Rivista",
            "courses_str": '["Secondo", "Piatto unico"]',
            "courses_list": ["Secondo", "Piatto unico"],
            "tags_str": "Carne, Invernale",
            "tags_list": ["Carne", "Invernale"],
            "source_reference": "Il Cucchiaio d'Argento p. 112",
            "source_url": "https://www.cucchiaio.it/ricetta/arrosto-di-vitello/",
        },
    ]

    f = fmt.lower()
    if f == "xlsx":
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Dishes Template"

        header_font = Font(name="Calibri", size=11, bold=True, color="1F2937")
        header_fill = PatternFill(start_color="F3F4F6", end_color="F3F4F6", fill_type="solid")
        header_alignment = Alignment(horizontal="left", vertical="center")

        ws.append(HEADER_COLUMNS)
        for col_idx in range(1, len(HEADER_COLUMNS) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_alignment

        for d in example_dishes:
            ws.append([
                d["title"],
                d["description"],
                d["notes"],
                d["status"],
                d["source_type"],
                d["courses_str"],
                d["tags_str"],
                d["source_reference"],
                d["source_url"],
            ])

        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            col_letter = get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = min(max(max_len + 3, 14), 50)

        ws.freeze_panes = "A2"
        out = io.BytesIO()
        wb.save(out)
        return (
            out.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "template_import_piatti.xlsx",
        )

    elif f == "json":
        json_data = [
            {
                "title": d["title"],
                "description": d["description"],
                "notes": d["notes"],
                "status": d["status"],
                "source_type": d["source_type"],
                "courses": d["courses_list"],
                "tags": d["tags_list"],
                "source_reference": d["source_reference"],
                "source_url": d["source_url"],
            }
            for d in example_dishes
        ]
        return (
            json.dumps(json_data, ensure_ascii=False, indent=2).encode("utf-8"),
            "application/json; charset=utf-8",
            "template_import_piatti.json",
        )

    else:
        output = io.StringIO()
        writer = csv.writer(output, delimiter=",", quoting=csv.QUOTE_MINIMAL)
        writer.writerow(HEADER_COLUMNS)
        for d in example_dishes:
            writer.writerow([
                d["title"],
                d["description"],
                d["notes"],
                d["status"],
                d["source_type"],
                d["courses_str"],
                d["tags_str"],
                d["source_reference"],
                d["source_url"],
            ])
        return (
            output.getvalue().encode("utf-8-sig"),
            "text/csv; charset=utf-8",
            "template_import_piatti.csv",
        )


# Header aliases: English names plus the Italian ones used by Italian spreadsheets
_HEADER_ALIASES = {
    "title": "title", "name": "title", "titolo": "title", "nome": "title", "piatto": "title",
    "description": "description", "desc": "description", "descrizione": "description",
    "notes": "notes", "note": "notes", "nota": "notes",
    "status": "status", "stato": "status",
    "source_type": "source_type", "source": "source_type", "tipo_fonte": "source_type",
    "tipo_di_fonte": "source_type", "fonte": "source_type",
    "courses": "courses", "course": "courses", "portate": "courses", "portata": "courses",
    "tags": "tags", "tag": "tags", "etichette": "tags", "etichetta": "tags",
    "source_reference": "source_reference", "reference": "source_reference",
    "riferimento": "source_reference", "riferimento_fonte": "source_reference",
    "source_url": "source_url", "url": "source_url", "link": "source_url",
}


def _normalize_header(h: str) -> str:
    """Normalizes header field names (English or Italian) to the canonical English ones."""
    clean = h.strip().lower().replace(" ", "_").replace("-", "_")
    return _HEADER_ALIASES.get(clean, clean)


def _header_conflict_error(headers: List[str]) -> Optional[str]:
    """Error message if two headers of the same file map to the same known column, else None.

    Unknown columns are ignored by the importer, so repeating them is harmless and not reported.
    """
    known = set(_HEADER_ALIASES.values())
    seen: Dict[str, str] = {}
    for h in headers:
        label = str(h).strip()
        if not label:
            continue
        canonical = _normalize_header(label)
        if canonical not in known:
            continue
        if canonical in seen:
            if seen[canonical] == label:
                return f"La colonna '{label}' compare più di una volta: lasciane una sola."
            return (
                f"Le colonne '{seen[canonical]}' e '{label}' corrispondono allo stesso campo "
                f"('{canonical}'): lasciane una sola."
            )
        seen[canonical] = label
    return None


def _detect_csv_delimiter(text: str) -> str:
    """Picks the delimiter of a CSV from its header line: ',' (default), ';' (Italian Excel) or tab."""
    header_line = re.sub(r'"[^"]*"', "", text.split("\n", 1)[0])  # delimiters inside quotes do not count
    counts = {d: header_line.count(d) for d in (",", ";", "\t")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] > counts[","] else ","


UNSUPPORTED_FORMAT_MESSAGE = "Formato non supportato: usa un file Excel (.xlsx), CSV (.csv) o JSON (.json)."


class _SheetTooLarge(Exception):
    pass


def _check_sheet_rows(stream) -> None:
    """Streams a sheet's XML with expat (constant memory) and raises if openpyxl would hold too much.

    Every element, character of text and attribute value counts: inside a <row> against that row's
    budgets (openpyxl frees a row once parsed), outside the rows against one budget for the whole sheet
    (openpyxl keeps those elements, or the objects built from them, until the end).
    """
    depth_in_row = 0  # 0 = outside every <row>
    row_cells = row_elements = row_chars = cell_chars = 0
    outside_elements = outside_chars = 0

    def local(name: str) -> str:
        return name.rsplit(":", 1)[-1]

    def add_chars(count: int) -> None:
        nonlocal row_chars, cell_chars, outside_chars
        if depth_in_row:
            row_chars += count
            cell_chars += count
            if row_chars > MAX_XLSX_ROW_CHARS or cell_chars > MAX_XLSX_CELL_TEXT:
                raise _SheetTooLarge()
        else:
            outside_chars += count
            if outside_chars > MAX_XLSX_OUTSIDE_ROW_CHARS:
                raise _SheetTooLarge()

    def start(name, attrs):
        nonlocal depth_in_row, row_cells, row_elements, row_chars, cell_chars, outside_elements
        tag = local(name)
        if depth_in_row:
            depth_in_row += 1
            row_elements += 1
            if row_elements > MAX_XLSX_ELEMENTS_PER_ROW:
                raise _SheetTooLarge()
            if tag == "c" and depth_in_row == 2:
                row_cells += 1
                cell_chars = 0
                if row_cells > MAX_XLSX_CELLS_PER_ROW:
                    raise _SheetTooLarge()
        elif tag == "row":
            depth_in_row = 1
            row_cells = row_elements = row_chars = cell_chars = 0
        else:
            outside_elements += 1
            if outside_elements > MAX_XLSX_OUTSIDE_ROW_ELEMENTS:
                raise _SheetTooLarge()
        add_chars(sum(len(k) + len(v) for k, v in attrs.items()))

    def end(_name):
        nonlocal depth_in_row
        if depth_in_row:
            depth_in_row -= 1

    def chars(data):
        add_chars(len(data))

    parser = expat.ParserCreate()
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = chars
    # expat hands a start tag to the handler only once it is complete, buffering it first: a 30 MB
    # attribute would be held whole before `start` could refuse it. A run of bytes with no '>' longer
    # than any legitimate tag or text is refused before it reaches expat.
    since_gt = 0
    while True:
        chunk = stream.read(64 * 1024)
        first_gt = chunk.find(b">")
        if first_gt == -1:
            since_gt += len(chunk)
        else:
            if since_gt + first_gt > MAX_XLSX_ROW_CHARS:
                raise _SheetTooLarge()
            since_gt = len(chunk) - 1 - chunk.rfind(b">")
        if since_gt > MAX_XLSX_ROW_CHARS:
            raise _SheetTooLarge()
        parser.Parse(chunk, not chunk)
        if not chunk:
            break


def _xlsx_zip_bounds_error(file_bytes: bytes) -> Optional[str]:
    """Rejects an xlsx whose parts would make openpyxl use too much memory (SEC-F06).

    Declared sizes are binding: zipfile stops at the declared size and fails the CRC check if an entry
    holds more, so a lying header cannot get past these bounds.
    """
    with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_XLSX_ZIP_ENTRIES:
            return XLSX_TOO_LARGE_MESSAGE
        if sum(info.file_size for info in entries) > MAX_XLSX_UNCOMPRESSED_SIZE:
            return XLSX_TOO_LARGE_MESSAGE
        for info in entries:
            name = info.filename
            if name.startswith(XLSX_SHEET_PREFIX):
                continue  # streamed by openpyxl; rows and cells are checked below
            if name == "xl/sharedStrings.xml":
                if info.file_size > MAX_XLSX_SHARED_STRINGS_SIZE:
                    return XLSX_TOO_LARGE_MESSAGE
            elif name.endswith((".xml", ".rels")) and info.file_size > MAX_XLSX_OTHER_XML_SIZE:
                return XLSX_TOO_LARGE_MESSAGE
        for info in entries:
            if info.filename.startswith(XLSX_SHEET_PREFIX) and info.filename.endswith(".xml"):
                try:
                    with archive.open(info) as stream:
                        _check_sheet_rows(stream)
                except _SheetTooLarge:
                    return XLSX_ROW_TOO_LARGE_MESSAGE
    return None


def _parse_xlsx_rows(file_bytes: bytes) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Reads the active sheet of an xlsx within the SEC-F06 bounds (caller holds _XLSX_PARSE_LOCK)."""
    rows: List[Dict[str, Any]] = []
    try:
        zip_error = _xlsx_zip_bounds_error(file_bytes)
        if zip_error:
            return [], [zip_error]
        # read_only streams the sheet XML instead of building every cell (SEC-F06): a single cell at
        # XFD20000 no longer allocates 20000 x 16384 cells. max_col only bounds the yielded tuple; what
        # openpyxl builds per row and outside the rows is bounded by the pre-scan (_check_sheet_rows).
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
        try:
            ws = wb.active
            # read_only trusts the sheet's <dimension> tag, which some writers get wrong: without the reset,
            # rows past it would be dropped silently (the full-load parser before S67 read them all).
            ws.reset_dimensions()
            row_iter = ws.iter_rows(values_only=True, max_col=MAX_IMPORT_COLUMNS)
            header_values = next(row_iter, None)
            if header_values is None:
                return [], ["Il file Excel è vuoto."]
            header_raw = [str(c or "").strip() for c in header_values]
            conflict = _header_conflict_error(header_raw)
            if conflict:
                return [], [conflict]
            col_map = {idx: _normalize_header(h) for idx, h in enumerate(header_raw) if h}

            for row_idx, row_values in enumerate(row_iter, start=2):
                if row_idx > MAX_IMPORT_SCANNED_ROWS:
                    return [], [TOO_MANY_SCANNED_ROWS_MESSAGE]
                if not any(v is not None and str(v).strip() for v in row_values):
                    continue
                if len(rows) >= MAX_IMPORT_ROWS:
                    return [], [TOO_MANY_ROWS_MESSAGE]
                row_dict: Dict[str, Any] = {}
                for idx, val in enumerate(row_values):
                    if idx in col_map:
                        val_str = str(val).strip() if val is not None else ""
                        row_dict[col_map[idx]] = val_str
                row_dict["_row_number"] = str(row_idx)
                rows.append(row_dict)
        finally:
            wb.close()
    except Exception as e:
        return [], [f"Impossibile leggere il file Excel: {str(e)}"]
    return rows, []


def _parse_rows_from_bytes(file_bytes: bytes, filename: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Extracts rows as dictionaries with normalized English field names from xlsx, csv, or json."""
    rows: List[Dict[str, Any]] = []
    errors: List[str] = []
    fname = filename.lower()

    if fname.endswith(".json"):
        try:
            text = file_bytes.decode("utf-8-sig", errors="replace")
            payload = json.loads(text)
            if isinstance(payload, dict):
                if "dishes" in payload and isinstance(payload["dishes"], list):
                    raw_items = payload["dishes"]
                elif "items" in payload and isinstance(payload["items"], list):
                    raw_items = payload["items"]
                else:
                    return [], ["Il JSON deve contenere un array di piatti o una chiave 'dishes'."]
            elif isinstance(payload, list):
                raw_items = payload
            else:
                return [], ["Il formato JSON deve essere un array di piatti."]

            if len(raw_items) > MAX_IMPORT_ROWS:
                return [], [TOO_MANY_ROWS_MESSAGE]
            for item_idx, item in enumerate(raw_items, start=1):
                if not isinstance(item, dict):
                    continue
                conflict = _header_conflict_error(list(item.keys()))
                if conflict:
                    return [], [f"Elemento {item_idx}: {conflict}"]
                row_dict: Dict[str, Any] = {}
                for k, v in item.items():
                    norm_k = _normalize_header(str(k))
                    if norm_k == "courses" and isinstance(v, list):
                        row_dict["courses"] = json.dumps([str(x) for x in v], ensure_ascii=False)
                    elif norm_k == "tags" and isinstance(v, list):
                        row_dict["tags"] = [str(x) for x in v]
                    elif v is not None:
                        row_dict[norm_k] = str(v).strip()
                    else:
                        row_dict[norm_k] = ""
                row_dict["_row_number"] = str(item_idx)
                rows.append(row_dict)
        except Exception as e:
            return [], [f"Impossibile leggere il file JSON: {str(e)}"]

    elif fname.endswith(".xlsx"):
        if not _XLSX_PARSE_LOCK.acquire(blocking=False):
            return [], [IMPORT_BUSY_MESSAGE]
        try:
            return _parse_xlsx_rows(file_bytes)
        finally:
            _XLSX_PARSE_LOCK.release()

    elif fname.endswith(".csv"):
        try:
            text = file_bytes.decode("utf-8-sig", errors="replace")
            reader = csv.reader(io.StringIO(text), delimiter=_detect_csv_delimiter(text))
            header_values = next(reader, None)
            if header_values is None:
                return [], ["Il file CSV è vuoto."]
            header_raw = [str(c or "").strip() for c in header_values]
            conflict = _header_conflict_error(header_raw)
            if conflict:
                return [], [conflict]
            col_map = {idx: _normalize_header(h) for idx, h in enumerate(header_raw) if h}

            # Iterated lazily (SEC-F06): a 5 MB file of one-character lines is millions of rows. Blank lines
            # are not capped: the 5 MB limit already bounds them and skipping one costs no memory.
            for row_idx, row_values in enumerate(reader, start=2):
                if not any(v and v.strip() for v in row_values):
                    continue
                if len(rows) >= MAX_IMPORT_ROWS:
                    return [], [TOO_MANY_ROWS_MESSAGE]
                row_dict: Dict[str, Any] = {}
                for idx, val in enumerate(row_values):
                    if idx in col_map:
                        row_dict[col_map[idx]] = val.strip() if val else ""
                row_dict["_row_number"] = str(row_idx)
                rows.append(row_dict)
        except Exception as e:
            return [], [f"Impossibile leggere il file CSV: {str(e)}"]

    else:
        # #62: only the formats the UI offers; anything else (.txt, .pdf, no extension) is not guessed as CSV.
        return [], [UNSUPPORTED_FORMAT_MESSAGE]

    return rows, errors


def import_dishes_from_bytes(
    db: Session,
    household_id: int,
    file_bytes: bytes,
    filename: str,
    mode: str = "skip",  # "skip" or "update"
) -> DishImportResult:
    """Parses, validates, and imports dishes into the current household catalog."""
    if len(file_bytes) > MAX_FILE_SIZE:
        return file_too_large_result()

    rows, parse_errors = _parse_rows_from_bytes(file_bytes, filename)
    if parse_errors:
        return DishImportResult(
            total_rows=0,
            created=0,
            updated=0,
            skipped=0,
            errors=[DishImportRowError(row=0, error=err) for err in parse_errors],
        )

    # 1. Preload lookup tables for household
    household_statuses = db.query(DishStatus).filter(DishStatus.household_id == household_id).all()
    status_map: Dict[str, DishStatus] = {}
    default_status: Optional[DishStatus] = None
    for st in household_statuses:
        if st.is_default:
            default_status = st
        if st.custom_label:
            status_map[st.custom_label.strip().lower()] = st
        if st.lookup and st.lookup.name:
            status_map[st.lookup.name.strip().lower()] = st
        if st.lookup and st.lookup.code:
            status_map[st.lookup.code.strip().lower()] = st

    if not default_status and household_statuses:
        default_status = household_statuses[0]

    # Preload CourseTypes (household-specific or global)
    course_objs = db.query(CourseType).filter(
        or_(CourseType.household_id.is_(None), CourseType.household_id == household_id)
    ).all()
    course_map: Dict[str, CourseType] = {c.name.strip().lower(): c for c in course_objs if c.name}

    # Preload SourceTypes (household-specific or global)
    source_objs = db.query(SourceType).filter(
        or_(SourceType.household_id.is_(None), SourceType.household_id == household_id)
    ).all()
    source_map: Dict[str, SourceType] = {s.name.strip().lower(): s for s in source_objs if s.name}

    # Preload existing tags for household
    tag_objs = db.query(Tag).filter(Tag.household_id == household_id).all()
    tag_map: Dict[str, Tag] = {_match_key(t.name): t for t in tag_objs if t.name}
    tag_exact: Dict[str, Tag] = {_exact_key(t.name): t for t in tag_objs if t.name}

    # Preload existing dishes for household (case-insensitive title map)
    existing_dishes = db.query(Dish).filter(Dish.household_id == household_id).all()
    dish_map: Dict[str, Dish] = {_match_key(d.title): d for d in existing_dishes}
    dish_exact: Dict[str, Dish] = {_exact_key(d.title): d for d in existing_dishes}

    created_count = 0
    updated_count = 0
    skipped_count = 0
    errors: List[DishImportRowError] = []
    created_courses: List[str] = []
    created_sources: List[str] = []

    for r in rows:
        row_num = int(r.get("_row_number", 0))
        raw_title = r.get("title", "")
        if isinstance(raw_title, str):
            raw_title = raw_title.strip()
        else:
            raw_title = str(raw_title).strip() if raw_title is not None else ""

        # Mandatory validation 1: Title
        if not raw_title:
            errors.append(DishImportRowError(row=row_num, dish_title="", error="Il campo 'title' è obbligatorio."))
            continue

        clean_title = sanitize_from_import(raw_title)
        if not clean_title:
            errors.append(DishImportRowError(row=row_num, dish_title="", error="Il campo 'title' non può essere vuoto."))
            continue

        # An existing dish created through the API keeps its raw title: its stored form must not gain the quote
        title_key = _match_key(clean_title)
        # The exact stored form wins over the quote-insensitive one, so "-x" and "'-x" stay distinct entries
        existing_dish = dish_exact.get(_exact_key(clean_title)) or dish_map.get(title_key)
        stored_title = clean_title
        if existing_dish and existing_dish.title.strip().startswith(DANGEROUS_FORMULA_PREFIXES):
            stored_title = _unescape_formula(clean_title)
        if len(stored_title) > MAX_TITLE_LENGTH and not (existing_dish and mode == "skip"):
            errors.append(
                DishImportRowError(
                    row=row_num,
                    dish_title=clean_title[:MAX_TITLE_LENGTH],
                    error=title_too_long_message(stored_title),
                )
            )
            continue

        # Source reference and URL: validated before anything is created for the row (taxonomies, tags)
        clean_source_ref = sanitize_from_import(r.get("source_reference", ""))
        clean_source_url = sanitize_from_import(r.get("source_url", ""))
        if clean_source_url and not (clean_source_url.startswith("http://") or clean_source_url.startswith("https://")):
            clean_source_url = f"https://{clean_source_url}"
        if clean_source_ref and len(clean_source_ref) > MAX_SOURCE_REFERENCE_LENGTH:
            errors.append(
                DishImportRowError(
                    row=row_num,
                    dish_title=clean_title,
                    error=f"Il riferimento della fonte supera i {MAX_SOURCE_REFERENCE_LENGTH} caratteri consentiti.",
                )
            )
            continue
        if clean_source_url and len(clean_source_url) > MAX_SOURCE_URL_LENGTH:
            errors.append(
                DishImportRowError(
                    row=row_num,
                    dish_title=clean_title,
                    error=f"L'URL della fonte supera i {MAX_SOURCE_URL_LENGTH} caratteri consentiti.",
                )
            )
            continue

        # Mandatory validation 2: Status
        raw_status = str(r.get("status", "")).strip()
        matched_status: Optional[DishStatus] = None
        if raw_status:
            matched_status = status_map.get(raw_status.lower())
            if not matched_status:
                errors.append(
                    DishImportRowError(
                        row=row_num,
                        dish_title=clean_title,
                        error=f"Stato '{raw_status}' non valido o non riconosciuto per la famiglia.",
                    )
                )
                continue
        else:
            errors.append(
                DishImportRowError(
                    row=row_num,
                    dish_title=clean_title,
                    error="Il campo 'status' è obbligatorio (es. 'OK', 'Da provare').",
                )
            )
            continue

        # Mandatory validation 3: Courses
        raw_courses = r.get("courses", "")
        parsed_courses = parse_courses_field(raw_courses)
        if not parsed_courses:
            errors.append(
                DishImportRowError(
                    row=row_num,
                    dish_title=clean_title,
                    error="È necessario specificare almeno una portata valida in 'courses' (es. 'Primo' o '[\"Secondo\", \"Piatto unico\"]').",
                )
            )
            continue

        too_long_course = next((c for c in parsed_courses if len(c.strip()) > MAX_TAXONOMY_NAME_LENGTH), None)
        if too_long_course is not None:
            errors.append(
                DishImportRowError(
                    row=row_num,
                    dish_title=clean_title,
                    error=f"Il nome della portata supera i {MAX_TAXONOMY_NAME_LENGTH} caratteri consentiti.",
                )
            )
            continue

        raw_source_type = str(r.get("source_type", "")).strip()
        if len(raw_source_type) > MAX_TAXONOMY_NAME_LENGTH:
            errors.append(
                DishImportRowError(
                    row=row_num,
                    dish_title=clean_title,
                    error=f"Il nome della fonte supera i {MAX_TAXONOMY_NAME_LENGTH} caratteri consentiti.",
                )
            )
            continue

        matched_courses: List[CourseType] = []
        for c_name in parsed_courses:
            key = c_name.strip().lower()
            if key in course_map:
                matched_courses.append(course_map[key])
            else:
                new_c = CourseType(
                    household_id=household_id,
                    name=c_name.strip(),
                    sort_order=len(course_map) + 1,
                    is_active=True,
                )
                db.add(new_c)
                db.flush()
                course_map[key] = new_c
                created_courses.append(new_c.name)
                matched_courses.append(new_c)

        # Optional Source Type
        matched_source: Optional[SourceType] = None
        if raw_source_type:
            s_key = raw_source_type.lower()
            if s_key in source_map:
                matched_source = source_map[s_key]
            else:
                new_s = SourceType(
                    household_id=household_id,
                    name=raw_source_type,
                    icon="book",
                    is_active=True,
                )
                db.add(new_s)
                db.flush()
                source_map[s_key] = new_s
                created_sources.append(new_s.name)
                matched_source = new_s

        # Optional Tags
        raw_tags = r.get("tags", "")
        matched_tags: List[Tag] = []
        raw_tag_names: List[str] = []
        if isinstance(raw_tags, list):
            for item in raw_tags:
                clean_item = sanitize_from_import(str(item))
                if clean_item:
                    raw_tag_names.append(clean_item)
        elif isinstance(raw_tags, str) and raw_tags.strip():
            for part in raw_tags.split(","):
                clean_part = sanitize_from_import(part)
                if clean_part:
                    raw_tag_names.append(clean_part)

        seen_tkeys = set()
        for t_name in raw_tag_names:
            clean_t = t_name.replace(",", "").strip()
            # Match on the name before the neutralizing quote is added, so a 50-character tag that starts with a
            # formula trigger still finds its existing entry; a new one is stored as quote + 49 characters.
            base = _unescape_formula(clean_t)
            if not base:
                continue
            t_key = base[:MAX_TAXONOMY_NAME_LENGTH].lower()
            if t_key in seen_tkeys:
                continue
            seen_tkeys.add(t_key)

            # Exact stored form first (a new tag is stored as quote + 49 characters), then the raw API form
            existing_tag = tag_exact.get(_exact_key(clean_t[:MAX_TAXONOMY_NAME_LENGTH])) or tag_map.get(t_key)
            if existing_tag is not None:
                if not any(existing_tag is m for m in matched_tags):  # two keys of one row may resolve to one tag
                    matched_tags.append(existing_tag)
            else:
                new_tag = Tag(
                    household_id=household_id,
                    name=clean_t[:MAX_TAXONOMY_NAME_LENGTH],
                    color="#16a34a"
                )
                db.add(new_tag)
                db.flush()
                tag_map[_match_key(new_tag.name)] = new_tag
                tag_exact[_exact_key(new_tag.name)] = new_tag
                matched_tags.append(new_tag)

        clean_desc = sanitize_from_import(r.get("description", ""))
        clean_notes = sanitize_from_import(r.get("notes", ""))

        if existing_dish:
            if mode == "skip":
                skipped_count += 1
                continue
            elif mode == "update":
                existing_dish.title = stored_title
                existing_dish.status_id = matched_status.id
                existing_dish.source_type_id = matched_source.id if matched_source else None
                existing_dish.description = clean_desc
                existing_dish.notes = clean_notes
                existing_dish.source_reference = clean_source_ref
                existing_dish.source_url = clean_source_url
                existing_dish.updated_at = datetime.now(timezone.utc)

                # A duplicate title inside the same file: flush what the previous row queued so the DELETEs below
                # see it and the last row wins instead of merging courses and tags.
                db.flush()
                db.query(DishCourse).filter(DishCourse.dish_id == existing_dish.id).delete()
                for c in matched_courses:
                    db.add(DishCourse(dish_id=existing_dish.id, course_type_id=c.id))

                db.query(DishTag).filter(DishTag.dish_id == existing_dish.id).delete()
                for t in matched_tags:
                    db.add(DishTag(dish_id=existing_dish.id, tag_id=t.id))

                updated_count += 1
        else:
            new_dish = Dish(
                household_id=household_id,
                status_id=matched_status.id,
                source_type_id=matched_source.id if matched_source else None,
                title=clean_title,
                description=clean_desc,
                notes=clean_notes,
                source_reference=clean_source_ref,
                source_url=clean_source_url,
            )
            db.add(new_dish)
            db.flush()

            for c in matched_courses:
                db.add(DishCourse(dish_id=new_dish.id, course_type_id=c.id))

            for t in matched_tags:
                db.add(DishTag(dish_id=new_dish.id, tag_id=t.id))

            dish_map[title_key] = new_dish
            dish_exact[_exact_key(new_dish.title)] = new_dish
            created_count += 1

    db.commit()

    return DishImportResult(
        total_rows=len(rows),
        created=created_count,
        updated=updated_count,
        skipped=skipped_count,
        errors=errors,
        created_courses=created_courses,
        created_sources=created_sources,
    )
