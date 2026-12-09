"""Shared input validators (S68: SEC-F11, SEC-F12). Used by request schemas only: response schemas must keep
reading whatever legacy value is already stored."""
import re
import unicodedata
from typing import Optional

HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
MAX_PASSWORD_BYTES = 72  # bcrypt ignores or rejects anything past 72 bytes


def validate_hex_color(value: Optional[str], *, what: str = "Color") -> Optional[str]:
    """Returns the stripped color if it is `#rgb` or `#rrggbb`, None for None or blank; raises otherwise."""
    if value is None or not value.strip():
        return None
    clean = value.strip()
    if not HEX_COLOR_RE.match(clean):
        raise ValueError(f"{what} must be a valid hex color (e.g. #16a34a or #fff)")
    return clean


def validate_password_bytes(value: str) -> str:
    if len(value.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError("Password must be at most 72 bytes.")
    return value


def normalize_title(value: str) -> str:
    """NFC, no format/control characters (zero-width space, BOM...), single-line trim (SEC-F10)."""
    composed = unicodedata.normalize("NFC", value)
    cleaned = "".join(ch for ch in composed if unicodedata.category(ch) not in ("Cf", "Cc") or ch in "\t")
    return cleaned.strip()


def escape_like(value: str) -> str:
    """Escapes `%`, `_` and the escape character so user text matches literally in LIKE/ILIKE (SEC-F09).
    Pair every use with `escape=LIKE_ESCAPE`."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


LIKE_ESCAPE = "\\"
