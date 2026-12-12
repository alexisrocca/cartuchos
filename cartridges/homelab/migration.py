# migration.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Bring in the Home Lab edition (io.github.alexisrocca.CartuchosHomeLab),
now part of Cartuchos: its games, covers and stream settings, once.

The old edition is only read: nothing of it is changed or removed.
Wake-up settings stay behind, because turning the server on is the Local Cloud
add-on's job now.
"""

import json
import logging
import os
import re
from pathlib import Path
from shutil import copyfile
from typing import Optional

from gi.repository import GLib

from cartridges import shared

OLD_APP_ID = "io.github.alexisrocca.CartuchosHomeLab"
SETTINGS = ("remote-host", "remote-port", "remote-client", "remote-ssh-host", "remote-readiness-check",
            "remote-resolution", "remote-codec", "remote-bitrate")
IMPORTED = re.compile(r"imported_(\d+)")
COVER_SUFFIXES = (".tiff", ".gif")


def old_root() -> Path:
    return Path.home() / ".var" / "app" / OLD_APP_ID


def marker() -> Path:
    return shared.games_dir.parent / ".home-lab-edition-imported"


def migrate(root: Optional[Path] = None) -> int:
    """Copy the old edition's library and settings, the first time only.
    Returns how many games were brought in."""
    if shared.PROFILE != "cartuchos" or marker().exists():
        return 0
    root = root or old_root()
    games = import_games(root / "data" / "cartridges")
    import_settings(root / "config" / "glib-2.0" / "settings" / "keyfile")
    try:
        marker().parent.mkdir(parents=True, exist_ok=True)
        marker().touch()
    except OSError as error:
        logging.warning("Could not mark the Home Lab edition as imported: %s", error)
    if games:
        logging.info("Brought %d games from the Home Lab edition", games)
    return games


def import_games(library: Path) -> int:
    games_dir = library / "games"
    if not games_dir.is_dir():
        return 0
    shared.games_dir.mkdir(parents=True, exist_ok=True)
    shared.covers_dir.mkdir(parents=True, exist_ok=True)
    taken = {path.stem for path in shared.games_dir.glob("*.json")}
    count = 0
    for path in sorted(games_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            logging.warning("Skipping %s of the Home Lab edition: %s", path.name, error)
            continue
        old_id = data.get("game_id") if isinstance(data, dict) else None
        if not isinstance(old_id, str) or not old_id or not data.get("source"):
            continue
        # Games added by hand are numbered: renumber if the number is taken
        new_id = old_id
        if IMPORTED.fullmatch(old_id) and old_id in taken:
            new_id = next_free_imported(taken)
        elif old_id in taken:
            continue        # already here (brought before, or the same game)
        data["game_id"] = new_id
        if write_json(shared.games_dir / f"{new_id}.json", data):
            taken.add(new_id)
            count += 1
            for suffix in COVER_SUFFIXES:
                cover = library / "covers" / f"{old_id}{suffix}"
                if cover.is_file():
                    try:
                        copyfile(cover, shared.covers_dir / f"{new_id}{suffix}")
                    except OSError as error:
                        logging.warning("Could not copy the cover of %s: %s", old_id, error)
    return count


def next_free_imported(taken: set[str]) -> str:
    numbers = [int(match.group(1)) for game_id in taken if (match := IMPORTED.fullmatch(game_id))]
    return f"imported_{max(numbers, default=0) + 1}"


def write_json(path: Path, data: dict) -> bool:
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=4, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as error:
        tmp.unlink(missing_ok=True)
        logging.warning("Could not write %s: %s", path.name, error)
        return False
    return True


def import_settings(keyfile_path: Path) -> None:
    """Stream settings the user has not changed here yet."""
    if not keyfile_path.is_file():
        return
    keyfile = GLib.KeyFile()
    try:
        keyfile.load_from_file(str(keyfile_path), GLib.KeyFileFlags.NONE)
    except GLib.Error as error:
        logging.warning("Could not read the Home Lab edition's settings: %s", error.message)
        return
    group = OLD_APP_ID.replace(".", "/")
    keys = set(shared.schema.list_keys())
    for key in SETTINGS:
        if key not in keys or shared.schema.get_user_value(key) is not None:
            continue
        try:
            text = keyfile.get_value(group, key)
            value = GLib.Variant.parse(shared.schema.get_value(key).get_type(), text, None, None)
        except GLib.Error:
            continue
        shared.schema.set_value(key, value)
