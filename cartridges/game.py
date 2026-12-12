# game.py
#
# Copyright 2022-2024 kramo
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""A game of the library: its data, and nothing about how it is shown or run.

Games used to be widgets of the old grid as well, which made them unusable
outside the main thread and tied every part of the app to the window. Now the
store, the managers and the importers handle plain data, and the views draw it.
"""

import shlex
from typing import Any, Optional

from gi.repository import GObject

from cartridges import shared

# What is written to (and read from) each games/<game_id>.json file.
FIELDS = (
    "added",
    "executable",
    "game_id",
    "source",
    "hidden",
    "last_played",
    "name",
    "developer",
    "removed",
    "blacklisted",
    "version",
)

# Games streamed from the Local Cloud (Wolf, through Hestia). Saved only when
# they differ from these defaults, so other games' files stay as they were.
REMOTE_FIELDS: dict[str, Any] = {
    "remote_app": "",               # the Wolf app that opens the game
    "remote_selection": "",         # "steam:<appid>": wait for it to start
    "remote_status": "",
    "remote_relative_mouse": False,
    "remote_catalog_id": "",        # set by the Local Cloud catalog import
    "remote_catalog_game_id": "",
    # sha256 of the cover the catalog sent; "manual" when the user chose one
    # (then the catalog leaves it alone)
    "remote_cover_digest": "",
    # Streaming of this game; empty or 0 uses the default of the preferences
    "remote_resolution": "",
    "remote_codec": "",
    "remote_fps": 0,                # 0: match the display
    "remote_bitrate": 0,
    "remote_display_mode": "",
    "remote_audio": "",
    "remote_vsync": True,
    "remote_frame_pacing": True,
}


class Game(GObject.Object):
    __gtype_name__ = "CartridgesGame"

    added: int = 0
    executable: str = ""
    game_id: str = ""
    source: str = ""
    hidden: bool = False
    last_played: int = 0
    name: str = ""
    developer: Optional[str] = None
    removed: bool = False
    blacklisted: bool = False
    version: float = 0

    remote_app: str = ""
    remote_selection: str = ""
    remote_status: str = ""
    remote_relative_mouse: bool = False
    remote_catalog_id: str = ""
    remote_catalog_game_id: str = ""
    remote_cover_digest: str = ""
    remote_resolution: str = ""
    remote_codec: str = ""
    remote_fps: int = 0
    remote_bitrate: int = 0
    remote_display_mode: str = ""
    remote_audio: str = ""
    remote_vsync: bool = True
    remote_frame_pacing: bool = True

    def __init__(self, data: dict[str, Any]) -> None:
        super().__init__()
        self.version = shared.SPEC_VERSION
        self.update_values(data)

    def __repr__(self) -> str:
        return f"<Game {self.game_id} {self.name!r}>"

    @property
    def base_source(self) -> str:
        """The source without its variant: "heroic" for "heroic_epic"."""
        return self.source.split("_")[0]

    @property
    def in_library(self) -> bool:
        """Whether the game is shown at all (hidden games included)."""
        return not (self.removed or self.blacklisted)

    def update_values(self, data: dict[str, Any]) -> None:
        for key, value in data.items():
            if key == "executable" and isinstance(value, list):
                value = shlex.join(value)
            setattr(self, key, value)

    @property
    def streamed(self) -> bool:
        """Whether the game is streamed from the Local Cloud."""
        return bool(self.remote_app)

    def to_dict(self) -> dict[str, Any]:
        data = {field: getattr(self, field) for field in FIELDS}
        data.update((field, value) for field, default in REMOTE_FIELDS.items()
                    if (value := getattr(self, field)) != default)
        return data

    def update(self) -> None:
        """Tell the app the game changed: views refresh."""
        self.emit("update-ready", {})

    def save(self) -> None:
        """Tell the app the game has to be written to disk."""
        self.emit("save-ready", {})

    @GObject.Signal(name="update-ready", arg_types=[object])
    def update_ready(self, _additional_data):  # type: ignore
        """Emitted when views showing the game have to refresh"""

    @GObject.Signal(name="save-ready", arg_types=[object])
    def save_ready(self, _additional_data):  # type: ignore
        """Emitted when the game has to be saved"""
