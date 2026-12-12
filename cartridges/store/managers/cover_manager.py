# local_cover_manager.py
#
# Copyright 2023 Geoffrey Coulaud
# Copyright 2023 kramo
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

from pathlib import Path
from typing import Optional

import requests
from gi.repository import Gio
from requests.exceptions import HTTPError, SSLError

from cartridges import covers
from cartridges.covers import ImageSize
from cartridges.game import Game
from cartridges.store.managers.async_manager import AsyncManager
from cartridges.store.managers.steam_api_manager import SteamAPIManager


class CoverManager(AsyncManager):
    """
    Manager in charge of adding the cover image of the game

    Order of priority is:
    1. local cover
    2. icon cover
    3. online cover

    It runs in its own thread: downloading used to block whatever thread
    added the game.
    """

    run_after = (SteamAPIManager,)
    retryable_on = (HTTPError, SSLError, ConnectionError)

    @staticmethod
    def download_image(url: str) -> Optional[Path]:
        """The image at url in a temporary file; None if there is no such image
        (only network errors are worth retrying)."""
        with requests.get(url, timeout=10) as response:
            if response.status_code in (403, 404, 410):
                return None
            response.raise_for_status()
            path = Path(Gio.File.new_tmp()[0].get_path())
            path.write_bytes(response.content)
        return path

    def main(self, game: Game, additional_data: dict) -> None:
        if game.blacklisted:
            return
        for key in ("local_image_path", "local_icon_path", "online_cover_url"):
            if not (value := additional_data.get(key)):
                continue
            image_path = self.download_image(value) if key == "online_cover_url" else Path(value)
            if image_path is None or not image_path.is_file():
                continue

            if key == "local_icon_path":
                pixbuf = covers.composite(image_path, scale=0.7, blur_size=ImageSize(1, 2))
            else:
                pixbuf = covers.composite(image_path)
            covers.save(game.game_id, covers.convert(pixbuf=pixbuf))
            return
