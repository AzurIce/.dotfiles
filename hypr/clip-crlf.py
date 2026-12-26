#!/usr/bin/env python3
"""Convert Wayland clipboard plain text line endings to Windows CRLF (idempotent).

Designed for pasting multi-line FF14 macros into Wine's winewayland.drv, which
currently does not convert LF -> CRLF in import_unicode_text.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from typing import Callable, Iterable, Sequence

# Ordered by preference when reading plain text from the Wayland clipboard.
# Comparison is performed after lowercasing and stripping spaces.
_PREFERRED_TEXT_MIMES: tuple[str, ...] = (
    "text/plain;charset=utf-8",
    "utf8_string",
    "text/plain",
    "text",
    "string",
)

# If any of these non-text prefixes/types is offered, avoid clobbering the
# clipboard (e.g. an image or copied file that also provides a fallback text
# filename).
_NON_TEXT_PREFIXES: tuple[str, ...] = (
    "image/",
    "audio/",
    "video/",
)
_NON_TEXT_EXACT: frozenset[str] = frozenset(
    {
        "x-special/gnome-copied-files",
    }
)


def _norm_mime(mime: str) -> str:
    return "".join(mime.strip().lower().split())


def pick_text_mime(offered_types: Sequence[str]) -> str | None:
    """Return the best offered plain-text MIME type, or None if non-text/empty."""
    cleaned = [t.strip() for t in offered_types if t.strip()]
    if not cleaned:
        return None

    normalized = [(_norm_mime(t), t) for t in cleaned]

    for norm, _orig in normalized:
        if norm in _NON_TEXT_EXACT or any(norm.startswith(p) for p in _NON_TEXT_PREFIXES):
            return None

    for preferred in _PREFERRED_TEXT_MIMES:
        for norm, orig in normalized:
            if norm == preferred:
                return orig

    # Also accept other explicit UTF-8 text/plain parameter orders, if any.
    for norm, orig in normalized:
        if norm.startswith("text/plain;") and "charset=utf-8" in norm:
            return orig

    return None


def has_utf8_plain_mime(offered_types: Iterable[str]) -> bool:
    """Return True if the clipboard already offers text/plain;charset=utf-8."""
    return any(_norm_mime(t) == "text/plain;charset=utf-8" for t in offered_types)


def normalize_to_crlf(text: str) -> str:
    """Idempotently normalize any mix of CRLF, CR, and LF to CRLF."""
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")


def convert_clipboard_bytes(raw: bytes) -> tuple[bytes, int, bool]:
    """Decode UTF-8 bytes and idempotently normalize newlines to CRLF.

    Returns (converted_bytes, line_count, changed).
    Raises ValueError if raw is empty, contains NUL bytes, or is not valid UTF-8.
    """
    if not raw:
        raise ValueError("empty")
    if b"\x00" in raw:
        raise ValueError("binary")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("invalid-utf8") from exc

    converted = normalize_to_crlf(text)
    converted_bytes = converted.encode("utf-8")
    line_count = len(converted.splitlines()) or 1
    changed = converted_bytes != raw
    return converted_bytes, line_count, changed


def send_notification(summary: str, body: str) -> None:
    """Send a brief low-urgency transient notification; fail silently if unavailable."""
    busctl = shutil.which("busctl")
    if busctl:
        try:
            res = subprocess.run(
                [
                    busctl,
                    "--user",
                    "call",
                    "org.freedesktop.Notifications",
                    "/org/freedesktop/Notifications",
                    "org.freedesktop.Notifications",
                    "Notify",
                    "susssasa{sv}i",
                    "clip-crlf",
                    "0",
                    "",
                    summary,
                    body,
                    "0",
                    "3",
                    "urgency",
                    "y",
                    "0",
                    "transient",
                    "b",
                    "true",
                    "x-canonical-private-synchronous",
                    "s",
                    "clip-crlf",
                    "2000",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            if res.returncode == 0:
                return
        except (OSError, subprocess.SubprocessError):
            pass

    notify_send = shutil.which("notify-send")
    if notify_send:
        try:
            subprocess.run(
                [
                    notify_send,
                    "-a",
                    "clip-crlf",
                    "-u",
                    "low",
                    "-t",
                    "2000",
                    "-h",
                    "boolean:transient:true",
                    "-h",
                    "string:x-canonical-private-synchronous:clip-crlf",
                    summary,
                    body,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
        except (OSError, subprocess.SubprocessError):
            pass


def _wl_list_types() -> list[str]:
    res = subprocess.run(
        ["wl-paste", "--list-types"],
        capture_output=True,
        timeout=3,
    )
    if res.returncode != 0:
        return []
    return res.stdout.decode("utf-8", errors="replace").splitlines()


def _wl_read_bytes(mime_type: str) -> bytes | None:
    res = subprocess.run(
        ["wl-paste", "--no-newline", "--type", mime_type],
        capture_output=True,
        timeout=3,
    )
    if res.returncode != 0:
        return None
    return res.stdout


def _wl_write_utf8(data: bytes) -> None:
    # Redirect stdout/stderr to DEVNULL so we never wait on wl-copy's forked
    # background daemon holding inherited pipes open.
    subprocess.run(
        ["wl-copy", "--type", "text/plain;charset=utf-8"],
        input=data,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=5,
    )


def run_conversion(
    list_types_fn: Callable[[], Sequence[str]] = _wl_list_types,
    read_fn: Callable[[str], bytes | None] = _wl_read_bytes,
    write_fn: Callable[[bytes], None] = _wl_write_utf8,
    notify_fn: Callable[[str, str], None] = send_notification,
) -> str:
    """Execute one clipboard CRLF conversion cycle and return a status tag."""
    offered = [t.strip() for t in list_types_fn() if t.strip()]
    if not offered:
        notify_fn("剪贴板未转换", "当前剪贴板为空")
        return "empty"

    mime = pick_text_mime(offered)
    if mime is None:
        notify_fn("剪贴板未转换", "当前内容非纯文本，已保持原样")
        return "non-text"

    raw = read_fn(mime)
    if raw is None or len(raw) == 0:
        notify_fn("剪贴板未转换", "当前剪贴板为空")
        return "empty"

    try:
        converted, line_count, changed = convert_clipboard_bytes(raw)
    except ValueError:
        notify_fn("剪贴板未转换", "当前内容非有效 UTF-8 文本，已保持原样")
        return "invalid-utf8"

    if changed or not has_utf8_plain_mime(offered):
        write_fn(converted)
        if changed:
            notify_fn("剪贴板已转 CRLF", f"共 {line_count} 行，可直接 Ctrl+V 粘贴")
            return "converted"
        notify_fn("剪贴板已就绪 (CRLF)", f"共 {line_count} 行，可直接 Ctrl+V 粘贴")
        return "retyped"

    if b"\r\n" in raw:
        notify_fn("剪贴板已是 CRLF", f"共 {line_count} 行，无需重复转换")
        return "already-crlf"

    notify_fn("单行文本无需转换", "内容无换行符，可直接 Ctrl+V 粘贴")
    return "single-line"


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--filter"]:
        raw = sys.stdin.buffer.read()
        if not raw:
            return 0
        converted, _lines, _changed = convert_clipboard_bytes(raw)
        sys.stdout.buffer.write(converted)
        return 0
    if args:
        sys.stderr.write("Usage: clip-crlf.py [--filter]\n")
        return 2

    try:
        run_conversion()
    except (OSError, subprocess.SubprocessError) as exc:
        send_notification("剪贴板转换失败", str(exc))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
