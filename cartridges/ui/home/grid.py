# grid.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""All the games at once: a grid of cartridges, for mouse, keyboard or gamepad."""

from typing import Callable

from gi.repository import Gdk, Gtk, Pango

from cartridges.game import Game
from cartridges.ui.home.cartridge_render import HEIGHT_RATIO, Pose, draw_cartridge
from cartridges.ui.home.motion import animate
from cartridges.ui.home.providers import ProviderBadge
from cartridges.ui.home.textures import TEXTURES


class CartridgeTile(Gtk.Widget):
    """One cartridge for the "all games" grid; it straightens and rises on hover."""
    __gtype_name__ = "CartuchosCartridgeTile"

    WIDTH = 96

    def __init__(self, game, on_hover: Callable) -> None:
        super().__init__()
        self.game = game
        self.lift = 0.0
        self.animation = None
        self.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        motion = Gtk.EventControllerMotion()
        motion.connect("enter", lambda *_: self.raise_(on_hover))
        motion.connect("leave", lambda *_: self.lower())
        self.add_controller(motion)

    def raise_(self, on_hover: Callable) -> None:
        self._to(1.0)
        on_hover(self.game)

    def lower(self) -> None:
        self._to(0.0)

    def do_measure(self, orientation, _for_size):
        size = int(self.WIDTH * 1.3) if orientation == Gtk.Orientation.HORIZONTAL else int(self.WIDTH * HEIGHT_RATIO + 26)
        return (size, size, -1, -1)

    def _to(self, target: float) -> None:
        if self.animation:
            self.animation.pause()

        def step(value):
            self.lift = value
            self.queue_draw()
        self.animation = animate(self, self.lift, target, 300, step)

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        pose = Pose(origin_x=self.get_width() / 2, origin_y=self.get_height() / 2 + 6, width=self.WIDTH,
                    perspective=700, y=-self.lift * 8, rot_y=-14 * (1 - self.lift),
                    scale=1 + self.lift * 0.05, dim=0.0)
        draw_cartridge(snapshot, pose, TEXTURES.get(self.game), self.game.name,
                       self, self.get_scale_factor() * 1.25)


class LibraryGrid(Gtk.ScrolledWindow):
    """The grid page. `on_hover(game)` when a cartridge is pointed at or
    focused, `on_pick(index)` when one is chosen."""

    __gtype_name__ = "CartuchosLibraryGrid"

    MAX_COLUMNS = 8

    def __init__(self, on_hover: Callable[[Game], None], on_pick: Callable[[int], None]) -> None:
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.on_hover = on_hover
        self.flowbox = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, valign=Gtk.Align.START,
            halign=Gtk.Align.CENTER, column_spacing=6, row_spacing=10,
            max_children_per_line=self.MAX_COLUMNS, margin_top=64, margin_bottom=24,
            margin_start=24, margin_end=24, css_classes=["home-grid"])
        # Clicks, Enter and the gamepad all activate the child
        self.flowbox.connect("child-activated", lambda _box, child: on_pick(child.get_index()))
        self.set_child(self.flowbox)

    def fill(self, games: list[Game]) -> None:
        while child := self.flowbox.get_first_child():
            self.flowbox.remove(child)
        # As many columns as games (up to the max): a short row stays centered
        self.flowbox.set_max_children_per_line(max(1, min(self.MAX_COLUMNS, len(games))))
        for game in games:
            cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            tile = CartridgeTile(game, self.on_hover)
            # Streamed games carry their provider in a corner
            overlay = Gtk.Overlay(child=tile)
            badge = ProviderBadge(compact=True)
            badge.set_halign(Gtk.Align.END)
            badge.set_valign(Gtk.Align.START)
            badge.set_margin_top(6)
            badge.set_margin_end(10)
            badge.show_game(game)
            overlay.add_overlay(badge)
            cell.append(overlay)
            cell.append(Gtk.Label(label=game.name, css_classes=["home-grid-name"],
                                  ellipsize=Pango.EllipsizeMode.END, max_width_chars=14))
            self.flowbox.append(cell)
            # With keyboard or gamepad the focused cartridge rises, as with the mouse
            focus = Gtk.EventControllerFocus()
            focus.connect("enter", lambda _c, tile=tile: tile.raise_(self.on_hover))
            focus.connect("leave", lambda _c, tile=tile: tile.lower())
            cell.get_parent().add_controller(focus)

    def focus_index(self, index: int) -> None:
        if (child := self.flowbox.get_child_at_index(index)) is not None:
            child.grab_focus()
