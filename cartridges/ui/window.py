# window.py
#
# Copyright 2022-2024 kramo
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

"""The main window: the library and the toasts over it."""

from typing import Any, Callable

from gi.repository import Adw, Gio, GLib, Gtk

from cartridges import shared
from cartridges.library import SORT_MODES
from cartridges.store.store import Store
from cartridges.ui.game_actions import GameActions
from cartridges.ui.home.view import LibraryHome


@Gtk.Template(resource_path=shared.PREFIX + "/gtk/window.ui")
class CartridgesWindow(Adw.ApplicationWindow):
    __gtype_name__ = "CartridgesWindow"

    toast_overlay: Adw.ToastOverlay = Gtk.Template.Child()

    def __init__(self, store: Store, actions: GameActions, undo: Callable[[], bool], **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.undo = undo
        if shared.PROFILE == "development":
            self.add_css_class("devel")

        sort = shared.state_schema.get_string("sort-mode")
        self.home = LibraryHome(self, store, actions, sort if sort in SORT_MODES else "last_played")
        self.toast_overlay.set_child(self.home)

        for name, callback, accels in (
            ("show_hidden", lambda *_: self.home.toggle_hidden(), ["<primary>h"]),
            ("toggle_search", lambda *_: self.home.toggle_search(), ["<primary>f"]),
            ("undo", lambda *_: self.undo(), ["<primary>z"]),
            ("open_menu", lambda *_: self.home.menu.popup(), ["F10"]),
            ("close", lambda *_: self.close(), ["<primary>w"]),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            self.add_action(action)
            self.get_application().set_accels_for_action(f"win.{name}", accels)

        sort_action = Gio.SimpleAction.new_stateful("sort_by", GLib.VariantType.new("s"),
                                                    GLib.Variant("s", self.home.sort))
        sort_action.connect("activate", self._sort_by)
        self.add_action(sort_action)

        for key in ("width", "height"):
            shared.state_schema.bind(key, self, f"default-{key}", Gio.SettingsBindFlags.DEFAULT)
        shared.state_schema.bind("is-maximized", self, "maximized", Gio.SettingsBindFlags.DEFAULT)
        if shared.schema.get_boolean("fullscreen"):
            self.fullscreen()

    def add_toast(self, toast: Adw.Toast) -> None:
        self.toast_overlay.add_toast(toast)

    def _sort_by(self, action: Gio.SimpleAction, state: GLib.Variant) -> None:
        action.set_state(state)
        mode = state.get_string()
        shared.state_schema.set_string("sort-mode", mode)
        self.home.set_sort(mode)
