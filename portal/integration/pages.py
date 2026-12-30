"""HTML sent to Portal. Live values arrive separately, as portal.state, or portal.data before Portal 0.5.0."""

from __future__ import annotations

import json
import re
from html import escape
from pathlib import Path
from typing import Any

_ASSETS = Path(__file__).parent / "pages"
_HEAD = re.compile(r"<head\b[^>]*>", re.IGNORECASE)
_DOCTYPE = re.compile(r"\s*<!doctype[^>]*>", re.IGNORECASE)

_cache: dict[str, str] = {}


def load() -> None:
    """Read the page files. Does blocking I/O."""
    for path in _ASSETS.iterdir():
        _cache[path.name] = path.read_text(encoding="utf-8")


def custom_page(html: str) -> str:
    """Add the live value helper to a page, before any of its own scripts."""
    runtime = f"<script>{_cache['runtime.js']}{_cache['camera.js']}</script>"
    if match := _HEAD.search(html) or _DOCTYPE.match(html):
        return html[: match.end()] + runtime + html[match.end() :]
    return runtime + html


def is_ours(preview: str) -> bool:
    """Tell from the start of a page whether it has the live value helper."""
    return f"<script>{_cache['runtime.js'][:24]}" in preview


def without_helper(content: str) -> str:
    """Return a page of ours as it was before the live value helper was added.

    The helper changes between versions, and the rest shows which page it is.
    """
    before, start, rest = content.partition(f"<script>{_cache['runtime.js'][:24]}")
    return before + rest.partition("</script>")[2] if start else content


def tile_page(title: str, tiles: list[str], note: str | None, clock: bool) -> str:
    """Return the built-in layout, one tile per entity."""
    config: dict[str, Any] = {
        "title": title,
        "tiles": tiles,
        "note": note,
        "clock": clock,
    }
    encoded = json.dumps(config).replace("<", "\\u003c")
    return custom_page(_cache["tiles.html"].replace("__CONFIG__", encoded))


def message_overlay(message: str, title: str | None = None) -> str:
    """Return a banner for a short message."""
    heading = f"<b>{escape(title)}</b><br>" if title else ""
    return (
        "<style>body{margin:0;font-family:system-ui,sans-serif}</style>"
        '<div style="position:fixed;top:4vh;left:5vw;right:5vw;padding:3vh 4vw;'
        "border-radius:24px;background:#1c1f26f2;color:#fff;text-align:center;"
        "font-size:clamp(24px,5vmin,72px);line-height:1.3;overflow-wrap:anywhere;"
        'box-shadow:0 12px 48px #0009">'
        f"{heading}{escape(message)}</div>"
    )


def sound(url: str) -> str:
    """Return an invisible page that plays a sound, then answers with what went wrong, if anything."""
    return (
        "<script>const sound = new Audio(" + json.dumps(url).replace("<", "\\u003c") + ");"
        "sound.onended = () => portal.resolve('');"
        "sound.play().catch(error => portal.resolve(error.name || 'Error'))</script>"
    )


def timer_overlay(timers: list[dict[str, Any]]) -> str:
    """Return the countdowns to show over a screen, which count by themselves."""
    encoded = json.dumps(timers).replace("<", "\\u003c")
    return _cache["timers.html"].replace("__TIMERS__", encoded)


def camera_overlay(name: str, source: dict[str, Any]) -> str:
    """Return a pop-up with a camera's live video."""
    encoded = json.dumps({"name": name, "source": source}).replace("<", "\\u003c")
    return (
        _cache["camera.html"]
        .replace("__SCRIPT__", _cache["camera.js"])
        .replace("__CAMERA__", encoded)
    )
