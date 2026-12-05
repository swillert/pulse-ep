"""Text streams that survive a character their encoding lacks."""

from __future__ import annotations

import sys


def tolerant_text_streams() -> None:
    """Keep a message from ending the program when the output encoding lacks a character.

    On Windows, redirected output is encoded with the ANSI code page (cp1252 on
    a Western European system), which has no arrow, check mark or Greek letter.
    A character the encoding lacks is then written as an escape sequence
    instead of raising ``UnicodeEncodeError``. Streams that already encode
    everything (UTF-8, the Windows console) are not touched.
    """
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if encoding in ("utf8", "utf16", "utf32"):
            continue
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass  # not a text stream that can be reconfigured, or already closed
