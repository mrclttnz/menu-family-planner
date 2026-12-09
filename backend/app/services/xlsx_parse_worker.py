"""Isolated xlsx reader for the dish import (SEC-F06, #143). Not imported by the app: run as a child process.

openpyxl keeps parts of a workbook whole in memory even in read_only mode (styles, shared strings, the
workbook, each sheet row and any element it does not recognize), and it resolves parts through the
workbook rels and content types, so no check on the zip can predict its memory use. This process caps
its own address space and CPU time before importing openpyxl: whatever the file, the parse fails here
instead of exhausting the server.

Protocol: argv = [address-space bytes, CPU seconds, max columns, max scanned rows, max data rows,
max output bytes]; stdin = the xlsx bytes; stdout = one JSON object, either
{"header": [str, ...], "rows": [[row_number, [str, ...]], ...]} or {"error": code}. Codes: "empty",
"too_many_rows", "too_many_scanned_rows", "output_too_large", "unreadable". Any crash, kill or limit
hit ends the process with a non-zero status and no valid JSON; the parent maps that to one message.

Imports only the standard library and openpyxl (the app package is not importable here).
"""
import resource
import sys


def _set_limits(address_space: int, cpu_seconds: int) -> None:
    resource.setrlimit(resource.RLIMIT_AS, (address_space, address_space))
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
    # The CPU limit ends the process with SIGXCPU, whose default action dumps core: without this, every
    # refused upload could leave a file of up to the address-space size on disk.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    # S69: the parser needs no file writes (it reads stdin and answers on a pipe, which RLIMIT_FSIZE does not
    # count) and no further processes: a parser exploit could neither fill the disk nor fork.
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))


def _cell_text(value) -> str:
    if value is None:
        return ""
    # A cell can hold a lone surrogate (an "_xD800_" escape is decoded to one): it cannot be written as UTF-8,
    # so it becomes "?" instead of crashing the whole read.
    return str(value).strip().encode("utf-8", "replace").decode("utf-8")


def _read(data: bytes, max_columns: int, max_scanned_rows: int, max_rows: int) -> dict:
    import io

    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except MemoryError:
        raise
    except Exception:
        return {"error": "unreadable"}
    try:
        ws = wb.active
        # read_only trusts the sheet's <dimension> tag, which some writers get wrong: without the reset,
        # rows past it would be dropped silently (the full-load parser before S67 read them all).
        ws.reset_dimensions()
        row_iter = ws.iter_rows(values_only=True, max_col=max_columns)
        header = next(row_iter, None)
        if header is None:
            return {"error": "empty"}
        rows = []
        for row_number, values in enumerate(row_iter, start=2):
            if row_number > max_scanned_rows:
                return {"error": "too_many_scanned_rows"}
            texts = [_cell_text(v) for v in values]
            if not any(texts):
                continue
            if len(rows) >= max_rows:
                return {"error": "too_many_rows"}
            rows.append([row_number, texts])
        return {"header": [_cell_text(c) for c in header], "rows": rows}
    except MemoryError:
        raise
    except Exception:
        return {"error": "unreadable"}
    finally:
        wb.close()


def main() -> int:
    address_space, cpu_seconds, max_columns, max_scanned_rows, max_rows, max_output = (int(a) for a in sys.argv[1:7])
    _set_limits(address_space, cpu_seconds)
    import json

    data = sys.stdin.buffer.read()
    result = _read(data, max_columns, max_scanned_rows, max_rows)
    out = json.dumps(result, ensure_ascii=False).encode("utf-8")
    if len(out) > max_output:
        out = b'{"error": "output_too_large"}'
    sys.stdout.buffer.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
