"""Process hardening applied at startup (S69, SEC-F20 residual).

The xlsx worker runs as the same user as the server, so it could read `/proc/<server pid>/environ` (the
SECRET_KEY and the database password) if a parser exploit gave it code execution. A non-dumpable process
has its /proc files owned by root, which a same-uid process cannot read, and cannot be ptraced by a peer.
Side effects: no core dump of the server on a crash and no attaching a debugger (py-spy, gdb) without root.
"""
import logging
import sys

PR_SET_DUMPABLE = 4
logger = logging.getLogger(__name__)


def make_process_non_dumpable() -> bool:
    """Returns True if the flag was set. Linux only; any failure is logged and ignored."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes

        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
            logger.warning("prctl(PR_SET_DUMPABLE) failed with errno %s", ctypes.get_errno())
            return False
        return True
    except Exception:  # pragma: no cover - platform specific
        logger.warning("Could not make the process non-dumpable", exc_info=True)
        return False
