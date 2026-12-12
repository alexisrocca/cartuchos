# library.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Questions about the library that views ask: which games, in what order."""

from collections import Counter
from typing import Iterable

from cartridges.game import Game
from cartridges.providers import ALL, provider_of

SORT_MODES = ("a-z", "z-a", "newest", "oldest", "last_played")


def sort_name(game: Game) -> str:
    return game.name.lower().removeprefix("the ")


def sort_games(games: Iterable[Game], mode: str) -> list[Game]:
    """The orders of the Sort menu. Ties fall back to the name."""
    by_name = sorted(games, key=sort_name)
    if mode == "z-a":
        return by_name[::-1]
    if mode in ("newest", "oldest"):
        return sorted(by_name, key=lambda game: game.added or 0, reverse=mode == "newest")
    if mode == "last_played":
        return sorted(by_name, key=lambda game: game.last_played or 0, reverse=True)
    return by_name


def matches(game: Game, text: str) -> bool:
    """Whether a search (already lowercase) finds the game."""
    return (not text or text in game.name.lower()
            or bool(game.developer and text in game.developer.lower()))


def shelf(games: Iterable[Game], hidden: bool) -> list[Game]:
    """The games of the library, or the hidden ones, before any search."""
    return [game for game in games if game.in_library and bool(game.hidden) == hidden]


def sources_by_size(games: Iterable[Game]) -> list[str]:
    """The sources that have games, the one with most games first."""
    counts = Counter(game.base_source for game in games)
    return sorted(counts, key=lambda source: (-counts[source], source))


def of_provider(games: Iterable[Game], provider: str) -> list[Game]:
    return [game for game in games if provider in (ALL, provider_of(game))]


def query(games: Iterable[Game], *, hidden: bool, text: str, source: str, sort: str,
          provider: str = ALL) -> list[Game]:
    """What a view shows: shelf, provider, search and source filter, sorted."""
    text = text.lower()
    return sort_games(
        (game for game in of_provider(shelf(games, hidden), provider)
         if matches(game, text) and source in ("all", game.base_source)),
        sort,
    )
