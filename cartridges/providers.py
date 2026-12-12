# providers.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where a game runs: on this computer, streamed from the Home Lab (the local
cloud) or from GeForce NOW (NVIDIA's cloud).

Sources say where a game was found; providers say where it is played. Each
game has exactly one, derived from its data, so nothing has to be stored.
"""

from dataclasses import dataclass
from typing import Iterable

from cartridges import shared
from cartridges.game import Game

LOCAL, HOMELAB, GEFORCENOW = "local", "homelab", "geforcenow"
ALL = "all"


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    description: str
    icon_name: str


def providers() -> tuple[Provider, ...]:
    """Every provider, in the order the interface shows them."""
    return (
        Provider(LOCAL, _("This PC"), _("Installed on this computer"), "computer-symbolic"),
        Provider(HOMELAB, _("Home Lab"), _("Local cloud, streamed from your server"),
                 "network-server-symbolic"),
        Provider(GEFORCENOW, _("GeForce NOW"), _("NVIDIA's cloud"), "weather-overcast-symbolic"),
    )


def get(provider_id: str) -> Provider:
    return next(provider for provider in providers() if provider.id == provider_id)


def provider_of(game: Game) -> str:
    if game.remote_app:
        return HOMELAB
    if game.base_source == "geforcenow":
        return GEFORCENOW
    return LOCAL


def in_use(games: Iterable[Game]) -> list[str]:
    """The providers that have games, in the interface's order."""
    found = {provider_of(game) for game in games}
    return [provider.id for provider in providers() if provider.id in found]


def homelab_configured() -> bool:
    """Whether the Home Lab has a server to stream from."""
    return bool(shared.schema.get_string("remote-host").strip())
