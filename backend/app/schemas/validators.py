"""Shared input validators (S68: SEC-F11, SEC-F12). Used by request schemas only: response schemas must keep
reading whatever legacy value is already stored."""
import re
import unicodedata
from typing import Optional

HEX_COLOR_RE = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
KEPT_FORMAT_CHARS = frozenset("\u200c\u200d")  # ZWNJ, ZWJ
MAX_PASSWORD_BYTES = 72  # bcrypt ignores or rejects anything past 72 bytes


def validate_hex_color(value: Optional[str], *, what: str = "Color") -> Optional[str]:
    """Returns the stripped color if it is `#rgb` or `#rrggbb`, None for None or blank; raises otherwise."""
    if value is None or not value.strip():
        return None
    clean = value.strip()
    if not HEX_COLOR_RE.fullmatch(clean):
        raise ValueError(f"{what} must be a valid hex color (e.g. #16a34a or #fff)")
    return clean


def validate_password_bytes(value: str) -> str:
    if len(value.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise ValueError("Password must be at most 72 bytes.")
    return value


def normalize_title(value: str) -> str:
    """NFC, no invisible separators or control characters, trimmed (SEC-F10).

    Stripped: zero-width space, word joiner, BOM, soft hyphen, directional marks and every control character
    (tabs and newlines included). Kept on purpose: ZWJ and ZWNJ, which emoji sequences and Persian or Indic
    text need. Combining marks such as variation selectors are not stripped: the duplicate check is best
    effort against look-alikes, not a homoglyph defense."""
    composed = unicodedata.normalize("NFC", value)
    cleaned = "".join(
        ch for ch in composed
        if unicodedata.category(ch) != "Cc" and (unicodedata.category(ch) != "Cf" or ch in KEPT_FORMAT_CHARS)
    )
    return cleaned.strip()


def escape_like(value: str) -> str:
    """Escapes `%`, `_` and the escape character so user text matches literally in LIKE/ILIKE (SEC-F09).
    Pair every use with `escape=LIKE_ESCAPE`."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


LIKE_ESCAPE = "\\"
