# launch.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""While a Local Cloud game opens: its cartridge turning slowly and the stages
of the launch going by."""

import math
from typing import Callable, Optional

from gi.repository import Adw, GLib, Gtk

from cartridges.game import Game
from cartridges.homelab.stages import stage_text
from cartridges.ui.home.cartridge_render import Pose, draw_cartridge
from cartridges.ui.home.textures import TEXTURES


class LaunchScreen(Gtk.Box):
    __gtype_name__ = "CartuchosLaunchScreen"

    def __init__(self, on_cancel: Callable[[], None]) -> None:
        super().__init__(spacing=36, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                         css_classes=["home-launch"])
        self.cart = SpinningCartridge()
        self.append(self.cart)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.CENTER,
                         width_request=300)
        self.title = Gtk.Label(xalign=0, wrap=True, css_classes=["title-2"])
        self.stage = Gtk.Label(xalign=0, wrap=True, css_classes=["heading"])
        self.detail = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"])
        self.spinner = Adw.Spinner(halign=Gtk.Align.START, width_request=22, height_request=22)
        self.action = Gtk.Button(label=_("Cancel"), halign=Gtk.Align.START, css_classes=["pill"])
        self.action.connect("clicked", lambda *_: on_cancel())
        for widget in (self.title, self.spinner, self.stage, self.detail, self.action):
            column.append(widget)
        self.append(column)

    def start(self, game: Game) -> None:
        self.cart.game = game
        self.title.set_label(game.name)
        self.show_stage("locate")
        self.spinner.set_visible(True)
        self.action.set_label(_("Cancel"))
        self.stage.remove_css_class("error")
        self.action.grab_focus()

    def show_stage(self, stage: str) -> None:
        title, description = stage_text(stage)
        if title:
            self.stage.set_label(title)
            self.detail.set_label(description)

    def failed(self, message: str) -> None:
        self.spinner.set_visible(False)
        self.stage.set_label(_("Could not open the game"))
        self.stage.add_css_class("error")
        self.detail.set_label(message)
        self.action.set_label(_("Close"))


class SpinningCartridge(Gtk.Widget):
    __gtype_name__ = "CartuchosSpinningCartridge"

    def __init__(self) -> None:
        super().__init__()
        self.game: Optional[Game] = None
        self.set_size_request(190, 300)
        self.tick = 0
        self.connect("map", lambda *_: self._start())
        self.connect("unmap", lambda *_: self._stop())

    def _start(self) -> None:
        if not self.tick:
            self.tick = self.add_tick_callback(lambda *_: self.queue_draw() or True)

    def _stop(self) -> None:
        if self.tick:
            self.remove_tick_callback(self.tick)
            self.tick = 0

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        if self.game is None:
            return
        t = GLib.get_monotonic_time() / 1e6
        pose = Pose(origin_x=self.get_width() / 2, origin_y=self.get_height() / 2, width=160,
                    perspective=900, rot_y=math.sin(t * 1.25) * 18 - 3, y=-3 - math.sin(t * 2.5) * 3)
        draw_cartridge(snapshot, pose, TEXTURES.get(self.game), self.game.name,
                       self, self.get_scale_factor() * 1.25)
