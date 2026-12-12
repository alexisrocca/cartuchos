# textures.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Cover textures by game, loaded once and reloaded when the file changes."""

import logging
import os
from typing import Optional

from gi.repository import Gdk, GLib

from cartridges import covers
from cartridges.game import Game


class Textures:
    def __init__(self) -> None:
        self.cache: dict[str, tuple[str, float, Optional[Gdk.Texture]]] = {}

    def get(self, game: Game) -> Optional[Gdk.Texture]:
        path = covers.find(game.game_id)
        if path is None:
            return None
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            return None
        cached = self.cache.get(game.game_id)
        if cached and cached[0] == str(path) and cached[1] == mtime:
            return cached[2]
        try:
            # Animated covers show their first frame
            texture = Gdk.Texture.new_from_filename(str(path))
        except GLib.Error as error:
            logging.warning("Could not load the cover of %s: %s", game.name, error)
            texture = None
        self.cache[game.game_id] = (str(path), mtime, texture)
        return texture

    def forget(self, game_id: str) -> None:
        self.cache.pop(game_id, None)


# One cache for the whole app: the carousel, the shelf and the grid share covers.
TEXTURES = Textures()
