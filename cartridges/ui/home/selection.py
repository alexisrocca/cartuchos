# selection.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The games a view shows and the selected one."""

from typing import Optional

from gi.repository import GObject, Gtk

from cartridges.game import Game
from cartridges.ui.home.motion import animate


class Selection(GObject.Object):
    """Games and the selected one; `position` slides between indexes."""

    __gtype_name__ = "CartuchosSelection"
    __gsignals__ = {  # noqa: RUF012
        "moved": (GObject.SignalFlags.RUN_FIRST, None, ()),          # position changed (animating)
        "selected": (GObject.SignalFlags.RUN_FIRST, None, ()),       # index changed
        "activated": (GObject.SignalFlags.RUN_FIRST, None, ()),      # play the selected game
        "games-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, owner: Gtk.Widget) -> None:
        super().__init__()
        self.owner = owner
        self.games: list[Game] = []
        self.index = 0
        self.position = 0.0
        self.animation = None

    @property
    def game(self) -> Optional[Game]:
        return self.games[self.index] if self.games else None

    def set_games(self, games: list[Game]) -> None:
        current = self.game
        self.games = games
        if current in games:
            self.index = games.index(current)
        else:
            # The selected game was hidden or removed: its neighbour takes its place
            self.index = max(0, min(self.index, len(games) - 1))
        self.position = float(self.index)
        self.emit("games-changed")
        self.emit("selected")
        self.emit("moved")

    def go(self, index: int) -> None:
        if not self.games:
            return
        index = max(0, min(len(self.games) - 1, index))
        if index == self.index:
            return
        self.index = index
        if self.animation:
            self.animation.pause()
        self.animation = animate(self.owner, self.position, float(index), 520, self._step)
        self.emit("selected")

    def move(self, delta: int) -> None:
        self.go(self.index + delta)

    def _step(self, value: float) -> None:
        self.position = value
        self.emit("moved")
