# catalog.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Wolf app catalog of the Local Cloud, read over SSH and merged into the
library. The catalog is untrusted input: everything is validated and bounded,
and nothing from it reaches a command line."""

import base64
import hashlib
import json
import logging
import re
import select
import socket
import subprocess
import tempfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from time import monotonic, time
from typing import Optional

from PIL import Image

from cartridges import covers
from cartridges.game import Game
from cartridges.homelab.host import host_argv
from cartridges.homelab.settings import catalog_key
from cartridges.store.store import Store

SOURCE = "homelab"
MAX_CATALOG_SIZE = 2 * 1024 * 1024
MAX_GAMES = 500
MAX_LOCAL_ART = 8 * 1024 * 1024
MAX_COVER_SIZE = 256 * 1024
FETCH_SECONDS = 20
COVER_PREFIX = re.compile(r"data:image/(jpeg|png|webp);base64,")
IDENTIFIER = re.compile(r"[a-zA-Z0-9._:-]{1,128}")
SELECTION = re.compile(r"[a-z][a-z0-9-]*:[a-zA-Z0-9._-]+")
STATUS = re.compile(r"[a-z][a-z0-9-]*")
DESTINATION = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.@:-]{0,253}")


@dataclass(frozen=True)
class CatalogGame:
    id: str
    name: str
    app: str
    selection: Optional[str] = None
    status_channel: Optional[str] = None
    relative_mouse: Optional[bool] = None
    cover: Optional[bytes] = None
    # sha256 of the image as the catalog sent it: the conversion is not
    # byte for byte repeatable, so it can't tell whether the art changed
    cover_digest: str = ""


def valid_destination(destination: str) -> bool:
    return bool(DESTINATION.fullmatch(destination))


def read_cover(value: object) -> Optional[bytes]:
    """A catalog cover (a data: URI) as a cover file, or None."""
    if not isinstance(value, str) or len(value) > (MAX_COVER_SIZE + 2) // 3 * 4 + 32:
        return None
    prefix = COVER_PREFIX.match(value)
    if prefix is None:
        return None
    try:
        payload = base64.b64decode(value[prefix.end():], validate=True)
        if len(payload) > MAX_COVER_SIZE:
            return None
        with Image.open(BytesIO(payload), formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > 4_000_000:
                return None
            image.thumbnail((600, 900))
            with BytesIO() as output:
                covers.write_static(image, output)
                return output.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def parse_catalog(payload: bytes) -> list[CatalogGame]:
    if len(payload) > MAX_CATALOG_SIZE:
        raise ValueError(_("The Local Cloud catalog is too large."))
    try:
        catalog = json.loads(payload)
    except (ValueError, RecursionError) as error:
        raise ValueError(_("The Local Cloud returned an invalid game catalog.")) from error

    if (not isinstance(catalog, dict) or type(catalog.get("version")) is not int
            or catalog["version"] != 1 or not isinstance(catalog.get("games"), list)):
        raise ValueError(_("The Local Cloud returned an unsupported game catalog."))
    if len(catalog["games"]) > MAX_GAMES:
        raise ValueError(_("The Local Cloud catalog is too large."))

    seen: set[str] = set()
    items = []
    cover_budget = MAX_LOCAL_ART
    for entry in catalog["games"]:
        if not isinstance(entry, dict):
            raise ValueError(_("The Local Cloud catalog contains an invalid game."))
        identifier, name, app = (entry.get(key) for key in ("id", "name", "app"))
        if (not isinstance(identifier, str) or not IDENTIFIER.fullmatch(identifier)
                or identifier in seen
                or not all(isinstance(value, str) and 0 < len(value.strip()) <= 256
                           and value.isprintable() for value in (name, app))):
            raise ValueError(_("The Local Cloud catalog contains an invalid game."))

        selection = entry.get("selection")
        status = entry.get("status_channel")
        mouse = entry.get("relative_mouse")
        for value, pattern in ((selection, SELECTION), (status, STATUS)):
            if value is not None and (not isinstance(value, str) or len(value) > 128
                                      or (value and not pattern.fullmatch(value))):
                raise ValueError(_("The Local Cloud catalog contains invalid launch settings."))
        if mouse is not None and type(mouse) is not bool:
            raise ValueError(_("The Local Cloud catalog contains invalid launch settings."))

        cover = read_cover(entry.get("cover")) if cover_budget else None
        cover_digest = hashlib.sha256(entry["cover"].encode()).hexdigest() if cover else ""
        if cover and len(cover) <= cover_budget:
            cover_budget -= len(cover)
        else:
            cover = None
        seen.add(identifier)
        items.append(CatalogGame(identifier, name.strip(), app.strip(), selection, status,
                                 mouse, cover, cover_digest if cover else ""))
    return items


def server_answers(host: str, port: int, timeout: float = 2) -> bool:
    """Whether Wolf's port answers: the server is on. Runs in a worker thread.
    Only a TCP connection, so it can't turn the server on (an ssh can: the
    ssh alias of the Local Cloud setup wakes the server before connecting)."""
    if not host:
        return False
    try:
        socket.create_connection((host, port), timeout=timeout).close()
    except OSError:
        return False
    return True


def fetch_catalog(destination: str) -> list[CatalogGame]:
    """Read the catalog over SSH. Runs in a worker thread."""
    if not valid_destination(destination):
        raise RuntimeError(_("Set the Local Cloud SSH destination in Preferences."))
    # The remote command is constant: catalog data never reaches a command line
    command, env = host_argv([
        "ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=4",
        "-o", "StrictHostKeyChecking=yes", "--", destination,
        '"$HOME/.local/share/homelab-wolf/bin/wolf-game" catalog',
    ])
    deadline = monotonic() + FETCH_SECONDS
    payload = bytearray()
    failed = _("Could not retrieve the Local Cloud catalog over SSH.")
    try:
        with subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
            try:
                while select.select([process.stdout], [], [], max(0, deadline - monotonic()))[0]:
                    chunk = process.stdout.read1(MAX_CATALOG_SIZE + 1 - len(payload))
                    if not chunk:
                        if process.wait(timeout=max(0, deadline - monotonic())):
                            raise RuntimeError(failed)
                        return parse_catalog(bytes(payload))
                    payload.extend(chunk)
                    if len(payload) > MAX_CATALOG_SIZE:
                        raise ValueError(_("The Local Cloud catalog is too large."))
                    if monotonic() >= deadline:
                        break
                raise RuntimeError(failed)
            finally:
                if process.poll() is None:
                    process.kill()
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError(failed) from error


def merge_catalog(store: Store, destination: str, items: list[CatalogGame]) -> int:
    """Apply a validated catalog: add new games, update the launch settings
    of known ones. Games missing from it stay, and covers the user chose are
    kept. Main thread. Returns how many games the catalog has."""
    count = 0
    library = [game for game in store if not game.removed]
    for item in items:
        catalog_id = catalog_key(destination, item.id)
        game = next((existing for existing in library if existing.remote_catalog_id == catalog_id), None)
        if game is None:
            # Each Wolf app title is unique: it identifies games added by hand,
            # which keep their art and settings
            matches = [existing for existing in library if existing.remote_app == item.app]
            if len(matches) == 1:
                game = matches[0]

        details = {
            "remote_catalog_id": catalog_id,
            "remote_catalog_game_id": item.id,
            "remote_app": item.app,
            "remote_selection": item.selection or "",
            "remote_status": item.status_channel,
            "remote_relative_mouse": item.relative_mouse,
        }
        details = {key: value for key, value in details.items() if value is not None}
        is_new = game is None
        if game is None:
            game = Game({"name": item.name, "game_id": f"{SOURCE}_{catalog_id}", "source": SOURCE,
                         "executable": "", "added": int(time()), **details})
            store.add_game(game, {}, run_pipeline=False)
            library.append(game)
        changed = is_new or any(getattr(game, key) != value for key, value in details.items())
        if changed:
            game.update_values(details)

        # The catalog owns the art of its games: a new or changed cover
        # replaces the current one, unless the user picked one by hand
        if item.cover and game.remote_cover_digest != "manual" and (
                game.remote_cover_digest != item.cover_digest or covers.find(game.game_id) is None):
            if save_cover(game.game_id, item.cover):
                game.remote_cover_digest = item.cover_digest
                changed = True
        if changed:
            game.save()
            game.update()
        count += 1
    return count


def save_cover(game_id: str, cover: bytes) -> bool:
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / f"cover{covers.STATIC}"
        try:
            path.write_bytes(cover)
            covers.save(game_id, path)
        except OSError as error:
            logging.warning("Could not save the Local Cloud cover of %s: %s", game_id, error)
            return False
    return True
