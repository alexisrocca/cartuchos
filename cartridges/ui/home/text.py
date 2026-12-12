# text.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""How a game is described under its title."""

from time import time
from typing import Optional

from cartridges.game import Game
from cartridges.homelab.settings import game_video
from cartridges.importer.registry import source_name


def last_played_text(timestamp: int, now: Optional[float] = None) -> str:
    if not timestamp:
        return _("Never played")
    days = int(((now or time()) - timestamp) // 86400)
    if days <= 0:
        return _("Played today")
    if days == 1:
        return _("Played yesterday")
    return _("Played {} days ago").format(days)


def stream_text(game: Game) -> str:
    """"1080p · 60 FPS" for a Local Cloud game."""
    video = game_video(game)
    fps = _("display FPS") if video["fps_auto"] else f"{video['fps']} FPS"
    resolution = video["resolution"] if video["resolution"] == "4K" else f"{video['resolution']}p"
    return f"{resolution} · {fps}"


def meta_text(game: Game) -> str:
    parts = [game.developer] if game.developer else []
    if game.streamed:
        parts.append(stream_text(game))
    if game.base_source not in ("imported", "homelab"):
        parts.append(source_name(game.base_source))
    parts.append(last_played_text(game.last_played))
    return "   ·   ".join(parts)
