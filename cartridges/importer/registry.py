# registry.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Every source of games, in one place: which setting enables it, its name.

The app used to list the sources twice (a chain of `if`s to import, and a
lookup in `globals()` by class name to show their names); adding one meant
touching both, and a class named differently silently lost its name.
"""

from typing import Iterator

from cartridges import shared
from cartridges.importer.bottles_source import BottlesSource
from cartridges.importer.desktop_source import DesktopSource
from cartridges.importer.flatpak_source import FlatpakSource
from cartridges.importer.geforcenow_source import GeforcenowSource
from cartridges.importer.heroic_source import HeroicSource
from cartridges.importer.itch_source import ItchSource
from cartridges.importer.legendary_source import LegendarySource
from cartridges.importer.lutris_source import LutrisSource
from cartridges.importer.retroarch_source import RetroarchSource
from cartridges.importer.source import Source
from cartridges.importer.steam_source import SteamSource

# The setting that enables each source is its source_id.
SOURCES: tuple[type[Source], ...] = (
    SteamSource,
    LutrisSource,
    HeroicSource,
    BottlesSource,
    FlatpakSource,
    DesktopSource,
    ItchSource,
    LegendarySource,
    RetroarchSource,
    GeforcenowSource,
)

BY_ID = {source.source_id: source for source in SOURCES}


def enabled_sources() -> Iterator[Source]:
    """A fresh instance of every source turned on in the preferences."""
    keys = shared.schema.list_keys()
    for source_class in SOURCES:
        if source_class.source_id in keys and shared.schema.get_boolean(source_class.source_id):
            yield source_class()


def source_name(source_id: str) -> str:
    """The name to show for a source id ("heroic_epic" is shown as Heroic)."""
    if source_id == "all":
        return _("All Games")
    if source_id == "imported":
        return _("Added")
    if source_id == "homelab":
        return _("Local Cloud")
    source = BY_ID.get(source_id.split("_")[0])
    return source.name if source else source_id
