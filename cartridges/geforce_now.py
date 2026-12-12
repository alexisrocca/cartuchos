# geforce_now.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""GeForce NOW: read the library its app keeps on disk and open a game in it.

NVIDIA's Linux app (the com.nvidia.geforcenow Flatpak) caches the answers of
its own service, among them the "Library" panel: every game of the account,
with one ID per store (`cmsId`) and which of them the account owns. Launching
`/app/cef/GeForceNOW --url-route="#?cmsId=…"` opens that game directly.

Two things learned by testing, which shape this module:
* NVIDIA's launcher script drops its arguments, so the binary inside the
  Flatpak is started directly (`--command`), from its own folder.
* An app that is already open only takes the focus and ignores the route, so
  it has to be closed first to open another game.
* When a cloud session ends the app stays open on its own library. Its log
  (console.log, started anew on every launch) says when: after the session is
  deleted in the cloud, the streamer reaches its "Done" state. Closing the app
  any earlier could leave the session running (and counting time) up there.
"""

import json
import logging
import os
import re
import subprocess
from pathlib import Path
from shlex import quote
from typing import Optional

from cartridges import shared

APP_ID = "com.nvidia.geforcenow"
CACHE_STORAGE = (
    Path.home() / ".var" / "app" / APP_ID / ".local" / "state" / "NVIDIA" / "GeForceNOW"
    / "CefCache" / "Default" / "Service Worker" / "CacheStorage"
)
CONSOLE_LOG = (
    Path.home() / ".var" / "app" / APP_ID / ".local" / "state" / "NVIDIA" / "GeForceNOW"
    / "console.log"
)
PUBLIC_LIST = "https://static.nvidiagrid.net/supported-public-game-list/locales/gfnpc-en-US.json"
SHORT_NAME = re.compile(r"[a-z0-9_]*")


def launch_command(cms_id: str, short_name: str = "") -> str:
    """The shell command that opens one game in GeForce NOW."""
    if not SHORT_NAME.fullmatch(short_name):
        short_name = ""
    route = f"--url-route=#?cmsId={int(cms_id)}&launchSource=External&shortName={short_name}&parentGameId="
    return f"flatpak run --cwd=/app/cef --command=/app/cef/GeForceNOW {APP_ID} {quote(route)}"


def close_command() -> str:
    return f"flatpak kill {APP_ID}"


def session_command(command: str, log: Path = CONSOLE_LOG) -> str:
    """Run `command`, which opens a game in GeForce NOW, and close the app
    when that cloud session ends.

    The log is followed from its end (`-n 0`), so the lines of an earlier run
    never count; `-F` keeps up when the app starts a new log, and `--pid`
    stops following if the app is closed by hand."""
    return (
        f"( {command} ) & pid=$!; "
        f"tail -F -n 0 --pid=$pid {quote(str(log))} 2>/dev/null | "
        "while IFS= read -r line; do case $line in "
        '*"Advancing to state: Done"*) '
        f"{close_command()}; break;; "
        "esac; done"
    )


def _host(argv: list[str]) -> list[str]:
    if os.getenv("FLATPAK_ID") == shared.APP_ID:
        return ["flatpak-spawn", "--host", *argv]
    return argv


def is_running() -> bool:
    """Whether the GeForce NOW app is open (then it ignores launch routes)."""
    try:
        result = subprocess.run(_host(["flatpak", "ps", "--columns=application"]),
                                capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return APP_ID in result.stdout.split()


# ------------------------------------------------------------- biblioteca --

def _cached_panels(name: str) -> list[tuple[float, Path]]:
    """Cached responses of one panel of the service, newest first."""
    marker = f"requestType=panels/{name}&".encode()
    found = []
    for path in CACHE_STORAGE.glob("*/*/*_0"):
        try:
            with path.open("rb") as file:
                head = file.read(2048)
            if marker in head:
                found.append((path.stat().st_mtime, path))
        except OSError:
            continue
    return sorted(found, reverse=True)


def _panel_json(path: Path) -> Optional[dict]:
    data = path.read_bytes()
    start = data.find(b'{"data"')
    if start < 0:
        return None
    try:
        obj, _end = json.JSONDecoder().raw_decode(data[start:].decode("utf-8", "replace"))
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def _owned_variant(app: dict) -> Optional[dict]:
    """The store version the account plays: the selected one, else one it owns."""
    variants = [v for v in app.get("variants") or [] if str(v.get("id", "")).isdigit()]

    def library(variant: dict) -> dict:
        return ((variant.get("gfn") or {}).get("library")) or {}

    for test in (lambda v: library(v).get("selected"),
                 lambda v: library(v).get("status") not in (None, "NOT_OWNED")):
        for variant in variants:
            if test(variant):
                return variant
    return None


def read_library() -> list[dict]:
    """The games of the GeForce NOW library, as the app last saw it.

    Each one: app_id (stable across stores), title, cms_id, short_name, store,
    all_cms_ids and banner (a landscape image). Raises FileNotFoundError when
    the app has never shown its library on this computer."""
    panels = _cached_panels("Library")
    if not panels:
        raise FileNotFoundError(CACHE_STORAGE)
    for _mtime, path in panels:
        obj = _panel_json(path)
        if obj is None:
            continue
        games: dict[str, dict] = {}
        for panel in (obj.get("data") or {}).get("panels") or []:
            for section in panel.get("sections") or []:
                for item in section.get("items") or []:
                    app = item.get("app") or {}
                    variant = _owned_variant(app)
                    if not app.get("id") or not app.get("title") or variant is None:
                        continue
                    images = app.get("images") or {}
                    games.setdefault(app["id"], {
                        "app_id": app["id"],
                        "title": app["title"],
                        "cms_id": str(variant["id"]),
                        "short_name": variant.get("shortName") or "",
                        "store": variant.get("appStore") or "",
                        "all_cms_ids": [str(v.get("id")) for v in app.get("variants") or []],
                        "banner": images.get("TV_BANNER") or images.get("HERO_IMAGE") or "",
                    })
        if games:
            return list(games.values())
        logging.warning("GeForce NOW library cache %s has no games", path)
    return []


def steam_app_ids() -> dict[str, str]:
    """cmsId → Steam app ID, from NVIDIA's public list (for portrait covers)."""
    import requests  # pylint: disable=import-outside-toplevel

    try:
        response = requests.get(PUBLIC_LIST, timeout=10)
        response.raise_for_status()
        entries = response.json()
    except (requests.RequestException, ValueError) as error:
        logging.warning("Could not get the GeForce NOW public game list: %s", error)
        return {}
    ids = {}
    for entry in entries if isinstance(entries, list) else []:
        match = re.search(r"/app/(\d+)", entry.get("steamUrl") or "")
        if match and entry.get("id"):
            ids[str(entry["id"])] = match.group(1)
    return ids
