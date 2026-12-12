# geforcenow_source.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Import the GeForce NOW library: each game opens directly in the cloud."""

import logging

import requests

from cartridges.game import Game
from cartridges.geforce_now import launch_command, read_library, steam_app_ids
from cartridges.importer.location import UnresolvableLocationError
from cartridges.importer.source import Source, SourceIterable
from cartridges.utils.steam import STEAM_COVER_URL as STEAM_COVER


class GeforcenowSourceIterable(SourceIterable):
    source: "GeforcenowSource"

    def __iter__(self):
        try:
            library = read_library()
        except FileNotFoundError as error:
            # Not "no games": the source can't be read, so its games are kept
            logging.info("GeForce NOW has no library on this computer; open it once and sign in")
            raise UnresolvableLocationError() from error
        steam_ids = steam_app_ids() if library else {}

        for entry in library:
            values = {
                "added": self.source.import_time,
                "source": self.source.source_id,
                "name": entry["title"],
                "game_id": self.source.game_id_format.format(game_id=entry["app_id"]),
                "executable": launch_command(entry["cms_id"], entry["short_name"]),
            }
            yield (Game(values), {"online_cover_url": self.cover_url(entry, steam_ids)})

    @staticmethod
    def cover_url(entry: dict, steam_ids: dict) -> str:
        """Steam's portrait cover when the game is on Steam, else NVIDIA's banner
        (Cartridges fits a landscape image over its own blur)."""
        for cms_id in entry["all_cms_ids"]:
            if app_id := steam_ids.get(cms_id):
                url = STEAM_COVER.format(app_id)
                try:
                    if requests.head(url, timeout=5, allow_redirects=True).ok:
                        return url
                except requests.RequestException:
                    pass
                break
        return entry["banner"]


class GeforcenowSource(Source):
    source_id = "geforcenow"
    name = "GeForce NOW"
    iterable_class = GeforcenowSourceIterable
    available_on = frozenset({"linux"})

    def __init__(self) -> None:
        super().__init__()
        self.locations = ()

    def make_executable(self, *args, **kwargs) -> str:
        return launch_command(*args, **kwargs)
