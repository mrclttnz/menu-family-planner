import csv
import io
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.quotas import (
    DISH_LIMIT_IMPORT_MESSAGE,
    MAX_DISHES_PER_HOUSEHOLD,
    MAX_TAGS_PER_HOUSEHOLD,
    TAG_LIMIT_IMPORT_MESSAGE,
)
from app.models.dish import Dish, DishCourse, DishTag, Tag
from app.models.taxonomy import CourseType, DishStatus, SourceType
from app.schemas.dish import DishImportResult, DishImportRowError
from app.schemas.validators import normalize_title

# Security: formula injection triggers
DANGEROUS_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB
FILE_TOO_LARGE_MESSAGE = "Il file supera la dimensione massima consentita di 5 MB."

# SEC-F06 (#143): bounds on what one import may parse. openpyxl keeps parts of a workbook whole in memory
# even in read_only mode and resolves them through rels and content types, so no check on the zip can
# predict its memory use (three review rounds found new vectors each time). The xlsx is therefore parsed
# in a child process (xlsx_parse_worker.py) that caps its own address space and CPU time; the cheap zip
# checks below only reject obvious cases before spawning it.
MAX_IMPORT_ROWS = 5000  # non-empty data rows (dishes) per file, every format
MAX_IMPORT_SCANNED_ROWS = 100_000  # physical xlsx rows read, blank ones included
MAX_IMPORT_COLUMNS = 64  # xlsx columns read per row; headers are mapped by name, extra columns are ignored
MAX_XLSX_UNCOMPRESSED_SIZE = 32 * 1024 * 1024  # sum of the declared sizes of every zip entry (fast reject)
MAX_XLSX_ZIP_ENTRIES = 1000  # fast reject
# Child process limits. Measured: a realistic 5,000-dish 9-column file peaks at 42 MB RSS and 0.7 s, the
# widest sheet the row and column caps allow at 54 MB and 2.9 s; every crafted file from the S67 reviews
# stops at the address-space limit (about 190 MB RSS). The app container has 512 MB and one parse runs
# at a time (_XLSX_PARSE_LOCK).
XLSX_WORKER_ADDRESS_SPACE = 192 * 1024 * 1024
XLSX_WORKER_CPU_SECONDS = 10
XLSX_WORKER_TIMEOUT_SECONDS = 20  # wall clock, covers a child stuck without using CPU
XLSX_WORKER_MAX_OUTPUT = 16 * 1024 * 1024  # JSON bytes the child may send back
# Taxonomy explosion (S67 security audit): a 5 MB JSON or CSV could create hundreds of thousands of tags in
# one transaction (2.1 GB, minutes). Real dishes carry a handful of courses and tags.
MAX_COURSES_PER_DISH = 20
MAX_TAGS_PER_DISH = 20
MAX_NEW_TAXONOMY_PER_FILE = 500  # new courses, sources and tags created by one import, together
TOO_MANY_COURSES_MESSAGE = f"Un piatto può avere al massimo {MAX_COURSES_PER_DISH} portate."
TOO_MANY_TAGS_MESSAGE = f"Un piatto può avere al massimo {MAX_TAGS_PER_DISH} tag."
TOO_MANY_NEW_TAXONOMY_MESSAGE = (
    f"Il file creerebbe più di {MAX_NEW_TAXONOMY_PER_FILE} nuove portate, fonti o tag: riga non importata."
)
XLSX_WORKER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "xlsx_parse_worker.py")
TOO_MANY_ROWS_MESSAGE = f"Il file contiene più di {MAX_IMPORT_ROWS} piatti: dividilo in più file."
TOO_MANY_SCANNED_ROWS_MESSAGE = (
    f"Il file contiene più di {MAX_IMPORT_SCANNED_ROWS} righe, comprese quelle vuote: "
    "elimina le righe vuote in fondo e riprova."
)
XLSX_TOO_LARGE_MESSAGE = "Il file Excel è troppo grande una volta decompresso."
TOO_MANY_FIELDS_MESSAGE = f"Il file ha più di {MAX_IMPORT_COLUMNS} colonne: tieni solo quelle dei piatti."
XLSX_TOO_COMPLEX_MESSAGE = (
    "Il file Excel è troppo complesso da leggere: salvalo di nuovo con solo i dati dei piatti, o usa CSV."
)
IMPORT_CONFLICT_MESSAGE = "Un piatto con lo stesso nome è stato creato nel frattempo: nessun piatto importato, riprova."
IMPORT_BUSY_MESSAGE = "Ci sono già altre importazioni in corso: riprova tra qualche secondo."
HOUSEHOLD_IMPORT_BUSY_MESSAGE = "Hai già un'importazione in corso: aspetta che finisca e riprova."
# A free slot is waited for briefly instead of refusing at once, so a short burst of uploads from different
# households is served in turn (SEC-F16/F20); a longer wait would hold threadpool workers.
IMPORT_SLOT_WAIT_SECONDS = 5.0

# One xlsx parse at a time per process, so concurrent child processes cannot add up their memory. A second
# upload is refused at once rather than queued: a queue would hold threadpool workers.
_XLSX_PARSE_LOCK = threading.Lock()
# SEC-F18: CSV and JSON parse in the server process, so concurrent uploads add up (one 5 MB CSV peaked at
# +153 MB). At most two parses of any format run at once (one of them xlsx at most): with the 192 MB
# worker the total stays under the 512 MB container. Others are refused at once, like the xlsx lock.
MAX_CONCURRENT_IMPORT_PARSES = 2
_IMPORT_PARSE_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_IMPORT_PARSES)

# One import at a time per household (SEC-F16/F20): without it a single household's uploads could occupy
# every slot and every other household would be refused. Covers parsing and the database work.
_HOUSEHOLDS_IMPORTING: set = set()
_HOUSEHOLDS_IMPORTING_LOCK = threading.Lock()

logger = logging.getLogger(__name__)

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


def _xlsx_zip_bounds_error(file_bytes: bytes) -> Optional[str]:
    """Fast reject before spawning the worker: too many zip entries or too many declared bytes (SEC-F06).

    Declared sizes are binding (zipfile fails the CRC check past them). This is not the memory bound:
    the worker's own limits are.
    """
    with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_XLSX_ZIP_ENTRIES:
            return XLSX_TOO_LARGE_MESSAGE
        if sum(info.file_size for info in entries) > MAX_XLSX_UNCOMPRESSED_SIZE:
            return XLSX_TOO_LARGE_MESSAGE
    return None


_WORKER_ERRORS = {
    "empty": "Il file Excel è vuoto.",
    "too_many_rows": TOO_MANY_ROWS_MESSAGE,
    "too_many_scanned_rows": TOO_MANY_SCANNED_ROWS_MESSAGE,
    "output_too_large": XLSX_TOO_LARGE_MESSAGE,
    "unreadable": "Impossibile leggere il file Excel: il file non è un Excel valido.",
}


def _run_xlsx_worker(file_bytes: bytes) -> Optional[Dict[str, Any]]:
    """Parses the xlsx in the limited child process; None if it crashed, hit a limit or timed out."""
    args = [
        sys.executable, "-I", "-W", "ignore", XLSX_WORKER_PATH,
        str(XLSX_WORKER_ADDRESS_SPACE), str(XLSX_WORKER_CPU_SECONDS), str(MAX_IMPORT_COLUMNS),
        str(MAX_IMPORT_SCANNED_ROWS), str(MAX_IMPORT_ROWS), str(XLSX_WORKER_MAX_OUTPUT),
    ]
    try:
        proc = subprocess.run(  # noqa: S603 - fixed interpreter and script, no shell, input only on stdin
            args, input=file_bytes, stdout=subprocess.PIPE, timeout=XLSX_WORKER_TIMEOUT_SECONDS,
            # stderr discarded (SEC-F19: openpyxl warnings per cell reached 54 MB held by the parent);
            # cwd in the temp dir so nothing the child might write lands in the app directory.
            stderr=subprocess.DEVNULL, cwd=tempfile.gettempdir(),
            env={"PATH": os.environ.get("PATH", "")},
        )
    except subprocess.TimeoutExpired:
        logger.warning("xlsx import worker timed out after %s s", XLSX_WORKER_TIMEOUT_SECONDS)
        return None
    if proc.returncode != 0 or len(proc.stdout) > XLSX_WORKER_MAX_OUTPUT:
        # The status (a negative value is the signal, e.g. -24 for the CPU limit) helps spot a limit that
        # refuses real files; the file content is never logged.
        logger.warning("xlsx import worker failed: status %s, %s output bytes", proc.returncode, len(proc.stdout))
        return None
    try:
        result = json.loads(proc.stdout)
    except ValueError:
        return None
    return result if isinstance(result, dict) else None


def _parse_xlsx_rows(file_bytes: bytes) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Reads the active sheet of an xlsx through the limited worker (caller holds _XLSX_PARSE_LOCK)."""
    try:
        zip_error = _xlsx_zip_bounds_error(file_bytes)
    except Exception:
        return [], [_WORKER_ERRORS["unreadable"]]
    if zip_error:
        return [], [zip_error]
    result = _run_xlsx_worker(file_bytes)
    if result is None:
        return [], [XLSX_TOO_COMPLEX_MESSAGE]
    if "error" in result:
        return [], [_WORKER_ERRORS.get(result["error"], XLSX_TOO_COMPLEX_MESSAGE)]

    header_raw = [str(h) for h in result.get("header", [])]
    conflict = _header_conflict_error(header_raw)
    if conflict:
        return [], [conflict]
    col_map = {idx: _normalize_header(h) for idx, h in enumerate(header_raw) if h}
    rows: List[Dict[str, Any]] = []
    for row_number, values in result.get("rows", []):
        row_dict: Dict[str, Any] = {col_map[idx]: str(val) for idx, val in enumerate(values) if idx in col_map}
        row_dict["_row_number"] = str(row_number)
        rows.append(row_dict)
    return rows, []


def _parse_rows_from_bytes(file_bytes: bytes, filename: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Extracts rows as dictionaries with normalized English field names from xlsx, csv, or json."""
    # One deadline covers the slot and the xlsx lock: the whole wait is at most IMPORT_SLOT_WAIT_SECONDS.
    deadline = time.monotonic() + IMPORT_SLOT_WAIT_SECONDS
    if not _IMPORT_PARSE_SLOTS.acquire(timeout=IMPORT_SLOT_WAIT_SECONDS):
        return [], [IMPORT_BUSY_MESSAGE]
    try:
        return _parse_rows_in_slot(file_bytes, filename, deadline)
    finally:
        _IMPORT_PARSE_SLOTS.release()


def _parse_rows_in_slot(
    file_bytes: bytes, filename: str, deadline: float
) -> Tuple[List[Dict[str, Any]], List[str]]:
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
                if len(item) > MAX_IMPORT_COLUMNS:  # SEC-F18: same column bound as xlsx and CSV
                    return [], [f"Elemento {item_idx}: {TOO_MANY_FIELDS_MESSAGE}"]
                conflict = _header_conflict_error(list(item.keys()))
                if conflict:
                    return [], [f"Elemento {item_idx}: {conflict}"]
                row_dict: Dict[str, Any] = {}
                for k, v in item.items():
                    norm_k = _normalize_header(str(k))
                    # Lists are cut one past the per-dish cap before converting: the cap check still fires,
                    # without stringifying hundreds of thousands of items first (SEC-F18).
                    if norm_k == "courses" and isinstance(v, list):
                        row_dict["courses"] = json.dumps([str(x) for x in v[: MAX_COURSES_PER_DISH + 1]],
                                                         ensure_ascii=False)
                    elif norm_k == "tags" and isinstance(v, list):
                        row_dict["tags"] = [str(x) for x in v[: MAX_TAGS_PER_DISH + 1]]
                    elif v is not None:
                        row_dict[norm_k] = str(v).strip()
                    else:
                        row_dict[norm_k] = ""
                row_dict["_row_number"] = str(item_idx)
                rows.append(row_dict)
        except Exception:
            return [], ["Impossibile leggere il file JSON."]

    elif fname.endswith(".xlsx"):
        if not _XLSX_PARSE_LOCK.acquire(timeout=max(0.0, deadline - time.monotonic())):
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
            if len(header_values) > MAX_IMPORT_COLUMNS:  # SEC-F18: a 600k-column header peaked at +128 MB
                return [], [TOO_MANY_FIELDS_MESSAGE]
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
        except Exception:
            return [], ["Impossibile leggere il file CSV."]

    else:
        # #62: only the formats the UI offers; anything else (.txt, .pdf, no extension) is not guessed as CSV.
        return [], [UNSUPPORTED_FORMAT_MESSAGE]

    return rows, errors


def _busy_result(message: str) -> DishImportResult:
    return DishImportResult(
        total_rows=0, created=0, updated=0, skipped=0, errors=[DishImportRowError(row=0, error=message)]
    )


def import_dishes_from_bytes(
    db: Session,
    household_id: int,
    file_bytes: bytes,
    filename: str,
    mode: str = "skip",  # "skip" or "update"
) -> DishImportResult:
    """Parses, validates, and imports dishes into the current household catalog (one import per household)."""
    if len(file_bytes) > MAX_FILE_SIZE:
        return file_too_large_result()
    with _HOUSEHOLDS_IMPORTING_LOCK:
        if household_id in _HOUSEHOLDS_IMPORTING:
            return _busy_result(HOUSEHOLD_IMPORT_BUSY_MESSAGE)
        _HOUSEHOLDS_IMPORTING.add(household_id)
    try:
        return _import_dishes(db, household_id, file_bytes, filename, mode)
    finally:
        with _HOUSEHOLDS_IMPORTING_LOCK:
            _HOUSEHOLDS_IMPORTING.discard(household_id)


def _import_dishes(
    db: Session,
    household_id: int,
    file_bytes: bytes,
    filename: str,
    mode: str,
) -> DishImportResult:

    # The request's session already holds a pooled connection (authentication queried through it): give it back
    # before a possible wait for a slot, so waiting imports cannot exhaust the connection pool.
    db.rollback()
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
    new_taxonomy_count = 0
    new_tags_count = 0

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

        clean_title = normalize_title(sanitize_from_import(raw_title))  # same normalization as the API (SEC-F10)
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

        if len({c.strip().lower() for c in parsed_courses}) > MAX_COURSES_PER_DISH:
            errors.append(DishImportRowError(row=row_num, dish_title=clean_title, error=TOO_MANY_COURSES_MESSAGE))
            continue

        raw_tags = r.get("tags", "")
        raw_tag_names: List[str] = []
        if isinstance(raw_tags, list):
            raw_parts = [str(item) for item in raw_tags]
        elif isinstance(raw_tags, str) and raw_tags.strip():
            raw_parts = raw_tags.split(",")
        else:
            raw_parts = []
        seen_raw_tag_keys = set()
        for part in raw_parts:
            clean_part = sanitize_from_import(part)
            if clean_part:
                # The cap counts distinct tags: a repeated name is one tag, as it is once stored
                part_key = _unescape_formula(clean_part.replace(",", "").strip())[:MAX_TAXONOMY_NAME_LENGTH].lower()
                if part_key in seen_raw_tag_keys:
                    continue
                seen_raw_tag_keys.add(part_key)
                raw_tag_names.append(clean_part)
                if len(raw_tag_names) > MAX_TAGS_PER_DISH:
                    break  # over the cap: no need to clean the rest
        if len(raw_tag_names) > MAX_TAGS_PER_DISH:
            errors.append(DishImportRowError(row=row_num, dish_title=clean_title, error=TOO_MANY_TAGS_MESSAGE))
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

        # Skip mode ignores an existing dish: decide now, so nothing is created for a row that is then skipped
        # (before this, its new courses, sources and tags stayed behind as orphans).
        if existing_dish and mode == "skip":
            skipped_count += 1
            continue

        # Household quota (#169): a new dish past the limit is reported and not created; updates are always fine.
        if not existing_dish and len(existing_dishes) + created_count >= MAX_DISHES_PER_HOUSEHOLD:
            errors.append(DishImportRowError(row=row_num, dish_title=clean_title, error=DISH_LIMIT_IMPORT_MESSAGE))
            continue

        # Count what this row would create before creating anything, so a row over the budget leaves no trace.
        new_here = len({c.strip().lower() for c in parsed_courses} - set(course_map))
        if raw_source_type and raw_source_type.lower() not in source_map:
            new_here += 1
        new_tag_keys = set()
        for t_name in raw_tag_names:
            clean_t = t_name.replace(",", "").strip()
            base = _unescape_formula(clean_t)
            if not base:
                continue
            t_key = base[:MAX_TAXONOMY_NAME_LENGTH].lower()
            if tag_exact.get(_exact_key(clean_t[:MAX_TAXONOMY_NAME_LENGTH])) is None and t_key not in tag_map:
                new_tag_keys.add(t_key)
        new_here += len(new_tag_keys)
        if len(tag_objs) + new_tags_count + len(new_tag_keys) > MAX_TAGS_PER_HOUSEHOLD:
            errors.append(DishImportRowError(row=row_num, dish_title=clean_title, error=TAG_LIMIT_IMPORT_MESSAGE))
            continue
        if new_taxonomy_count + new_here > MAX_NEW_TAXONOMY_PER_FILE:
            errors.append(DishImportRowError(row=row_num, dish_title=clean_title, error=TOO_MANY_NEW_TAXONOMY_MESSAGE))
            continue
        new_taxonomy_count += new_here
        new_tags_count += len(new_tag_keys)

        matched_courses: List[CourseType] = []
        seen_course_keys = set()
        for c_name in parsed_courses:
            key = c_name.strip().lower()
            if key in seen_course_keys:
                continue  # a repeated course is one course: a second link row would break the primary key
            seen_course_keys.add(key)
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

        # Optional Tags (names parsed above)
        matched_tags: List[Tag] = []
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
            if mode == "update":  # skip mode was decided above, before anything was created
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

    try:
        db.commit()
    except IntegrityError:
        # A concurrent create or a title variant the in-memory keys did not match: nothing is imported.
        db.rollback()
        return DishImportResult(
            total_rows=len(rows), created=0, updated=0, skipped=0,
            errors=[DishImportRowError(row=0, dish_title="", error=IMPORT_CONFLICT_MESSAGE)],
            created_courses=[], created_sources=[],
        )

    return DishImportResult(
        total_rows=len(rows),
        created=created_count,
        updated=updated_count,
        skipped=skipped_count,
        errors=errors,
        created_courses=created_courses,
        created_sources=created_sources,
    )
