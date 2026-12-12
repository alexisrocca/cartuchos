# panel.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The details of the selected game, and what can be done with it."""

from typing import Callable, Optional

from gi.repository import Gio, GLib, Gtk

from cartridges import providers
from cartridges.game import Game
from cartridges.importer.registry import source_name
from cartridges.ui.game_actions import SEARCH_SITES, GameActions
from cartridges.ui.home.providers import ProviderBadge
from cartridges.ui.home.stream_settings import StreamSettingsGroup
from cartridges.utils.relative_date import relative_date


class GamePanel(Gtk.Box):
    __gtype_name__ = "CartuchosGamePanel"

    def __init__(self, actions: GameActions, on_stream_changed: Callable[[Game], None]) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=14, width_request=300)
        self.add_css_class("home-panel")
        self.actions = actions
        self.game: Optional[Game] = None
        self.badge = ProviderBadge()
        self.badge.set_halign(Gtk.Align.START)
        self.title = Gtk.Label(xalign=0, wrap=True, css_classes=["title-3"])
        self.developer = Gtk.Label(xalign=0, wrap=True, css_classes=["home-meta"])
        self.append(self.badge)
        self.append(self.title)
        self.append(self.developer)

        facts = Gtk.Grid(column_spacing=14, row_spacing=6, margin_top=4)
        self.facts: dict[str, Gtk.Label] = {}
        for row, (key, label) in enumerate((("provider", _("Plays on")), ("source", _("Source")),
                                            ("added", _("Added")), ("played", _("Last played")))):
            facts.attach(Gtk.Label(label=label, xalign=0, css_classes=["home-meta"]), 0, row, 1, 1)
            value = Gtk.Label(xalign=0, wrap=True, hexpand=True)
            facts.attach(value, 1, row, 1, 1)
            self.facts[key] = value
        self.append(facts)

        buttons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10)
        edit = Gtk.Button(label=_("Edit"), css_classes=["home-ghost"])
        edit.connect("clicked", lambda *_: self.game and actions.edit(self.game))
        self.hide_button = Gtk.Button(css_classes=["home-ghost"])
        self.hide_button.connect("clicked", lambda *_: self.game and actions.toggle_hidden(self.game))
        remove = Gtk.Button(label=_("Remove"), css_classes=["home-ghost", "home-danger"])
        remove.connect("clicked", lambda *_: self.game and actions.remove(self.game))
        search_menu = Gio.Menu()
        for key, (label, _url) in SEARCH_SITES.items():
            item = Gio.MenuItem.new(label, None)
            item.set_action_and_target_value("app.search_on", GLib.Variant("s", key))
            search_menu.append_item(item)
        search = Gtk.MenuButton(label=_("Search on…"), menu_model=search_menu, css_classes=["home-ghost"])
        for widget in (edit, self.hide_button, search, remove):
            buttons.append(widget)
        self.append(buttons)

        # Home Lab games: how they stream
        self.stream = StreamSettingsGroup(on_stream_changed)
        self.stream.set_margin_top(10)
        self.append(self.stream)

    def show(self, game: Optional[Game]) -> None:
        self.game = game
        if game is None:
            return
        self.badge.show_game(game, local_too=True)
        self.title.set_label(game.name)
        self.developer.set_label(game.developer or "")
        self.developer.set_visible(bool(game.developer))
        provider = providers.get(providers.provider_of(game))
        self.facts["provider"].set_label(f"{provider.name} · {provider.description}")
        self.facts["source"].set_label(source_name(game.base_source))
        self.facts["added"].set_label(relative_date(game.added) if game.added else "—")
        self.facts["played"].set_label(relative_date(game.last_played) if game.last_played else _("Never"))
        self.hide_button.set_label(_("Unhide") if game.hidden else _("Hide"))
        self.stream.show_game(game)
