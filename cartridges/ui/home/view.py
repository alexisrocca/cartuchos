# view.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The library: a carousel of 3D cartridges over the blurred cover of the
selected game, a shelf to jump between games, an "all games" grid with the
same backdrop, and a side panel with the selected game's details.

The view only shows the store and forwards what the user asks for to
GameActions; it refreshes when the store says it `changed`.
"""

from typing import Optional

from gi.repository import Adw, GObject, Gtk, Pango

from cartridges import library, providers, shared
from cartridges.game import Game
from cartridges.store.store import Store
from cartridges.ui.game_actions import GameActions
from cartridges.ui.home.backdrop import Backdrop
from cartridges.ui.home.carousel import CoverFlow, Shelf
from cartridges.ui.home.grid import LibraryGrid
from cartridges.ui.home.header import HomeHeader
from cartridges.ui.home.launch import LaunchScreen
from cartridges.ui.home.navigation import Navigation
from cartridges.ui.home.panel import GamePanel
from cartridges.ui.home.providers import ProviderBadge
from cartridges.ui.home.selection import Selection
from cartridges.ui.home.text import meta_text
from cartridges.ui.home.textures import TEXTURES

CAROUSEL, ALL, EMPTY, LAUNCH = "carousel", "all", "empty", "launch"


class LibraryHome(Adw.Bin):
    __gtype_name__ = "CartuchosLibraryHome"

    def __init__(self, window: Gtk.Window, store: Store, actions: GameActions, sort: str) -> None:
        super().__init__(css_classes=["home"])
        self.window = window
        self.store = store
        self.actions = actions
        self.sort = sort
        self.hidden = False
        self.source = "all"
        self.provider = shared.state_schema.get_string("provider") or providers.ALL
        self.page = CAROUSEL
        self.launching: Optional[Game] = None
        self.selection = Selection(self)
        self.homelab = actions.homelab

        view = Adw.ToolbarView(extend_content_to_top_edge=True)
        self.header = HomeHeader(self._source_picked, self.show_page, self.toggle_hidden,
                                 self._provider_picked, self.homelab.agent, window.add_toast)
        self.menu = self.header.menu
        view.add_top_bar(self.header)

        # Search: as in Cartridges, typing anywhere starts searching
        self.search_entry = Gtk.SearchEntry(placeholder_text=_("Search"), width_chars=30)
        self.search_entry.connect("search-changed", lambda *_: self.refresh())
        self.search_entry.connect("activate", lambda *_: self.play.grab_focus())
        self.search_bar = Gtk.SearchBar(child=self.search_entry, css_classes=["home-search"],
                                        show_close_button=False)
        self.search_bar.connect_entry(self.search_entry)
        self.search_bar.set_key_capture_widget(self)
        self.search_bar.bind_property("search-mode-enabled", self.header.search_button, "active",
                                      GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE)
        self.search_bar.connect("notify::search-mode-enabled", self._search_mode)
        view.add_top_bar(self.search_bar)

        overlay = Gtk.Overlay()
        self.backdrop = Backdrop()
        overlay.set_child(self.backdrop)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=380)
        overlay.add_overlay(self.stack)

        self.stack.add_named(self._build_carousel(), CAROUSEL)
        self.grid = LibraryGrid(self._show_backdrop_of, self._grid_picked)
        self.stack.add_named(self.grid, ALL)
        self.empty = Adw.StatusPage(css_classes=["home-status"])
        self.stack.add_named(self.empty, EMPTY)
        self.launch_screen = LaunchScreen(self._cancel_or_close_launch)
        self.stack.add_named(self.launch_screen, LAUNCH)

        # The selected game, from the right
        self.panel = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT,
                                  transition_duration=380, halign=Gtk.Align.END, valign=Gtk.Align.FILL)
        self.details = GamePanel(actions, lambda _game: self._show_info())
        self.panel.set_child(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                css_classes=["home-panel-scroll"], child=self.details))
        self.panel.connect("notify::reveal-child", self._panel_toggled)
        overlay.add_overlay(self.panel)

        view.set_content(overlay)
        self.set_child(view)

        self.selection.connect("selected", lambda *_: self._selected())
        self.selection.connect("activated", lambda *_: self.launch())
        self.navigation = Navigation(self)
        store.connect("changed", lambda *_: self.refresh())
        self.homelab.connect("launch-started", lambda _h, game: self._launch_started(game))
        self.homelab.connect("launch-stage", lambda _h, game, stage: self._launch_stage(game, stage))
        self.homelab.connect("launch-ended", lambda _h, game, error: self._launch_ended(game, error))
        self.refresh()

    def _build_carousel(self) -> Gtk.Widget:
        carousel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=52)
        carousel.append(CoverFlow(self.selection))
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.CENTER, margin_top=6)
        self.title = Gtk.Label(css_classes=["home-title"], ellipsize=Pango.EllipsizeMode.END, max_width_chars=40)
        self.meta = Gtk.Label(css_classes=["home-meta"], ellipsize=Pango.EllipsizeMode.END, max_width_chars=70)
        buttons = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, margin_top=4)
        self.play = Gtk.Button(label=_("Play"), css_classes=["home-play"])
        self.play.connect("clicked", lambda *_: self.launch())
        self.details_button = Gtk.ToggleButton(label=_("Details"), css_classes=["home-ghost"])
        self.details_button.connect("toggled", lambda button: self.panel.set_reveal_child(button.get_active()))
        buttons.append(self.play)
        buttons.append(self.details_button)
        self.badge = ProviderBadge()
        for widget in (self.badge, self.title, self.meta, buttons):
            info.append(widget)
        carousel.append(info)
        shelf = Shelf(self.selection)
        shelf.set_margin_top(8)
        carousel.append(shelf)
        return carousel

    @property
    def game(self) -> Optional[Game]:
        return self.selection.game

    # -- data --
    def refresh(self) -> None:
        shelf = library.shelf(self.store, self.hidden)
        in_use = providers.in_use(shelf)
        if self.provider not in in_use:
            self.provider = providers.ALL
        of_provider = library.of_provider(shelf, self.provider)
        sources = library.sources_by_size(of_provider)
        if self.source not in sources:
            self.source = "all"
        self.header.filter.update(
            [(provider, len(library.of_provider(shelf, provider))) for provider in in_use], self.provider,
            [(source, sum(game.base_source == source for game in of_provider)) for source in sources], self.source)
        games = library.query(self.store, hidden=self.hidden, text=self.search_entry.get_text(),
                              source=self.source, sort=self.sort, provider=self.provider)
        if [g.game_id for g in games] != [g.game_id for g in self.selection.games]:
            self.selection.set_games(games)
            self.grid.fill(games)
        else:
            self.selection.games = games
            self.selection.emit("moved")   # same games, maybe new covers or names
            self.grid.queue_draw()
        self._show_info()
        if self.page == CAROUSEL:
            self._show_backdrop_of(self.game)   # its cover may have just arrived
        if self.launching is not None:
            pass        # the launch screen stays until the launch ends
        elif not games:
            self._show_empty(filtered=bool(shelf))
            self.panel.set_reveal_child(False)
            self.stack.set_visible_child_name(EMPTY)
        elif self.stack.get_visible_child_name() == EMPTY:
            self.stack.set_visible_child_name(self.page)
        self.play.set_sensitive(bool(games))

    def set_sort(self, sort: str) -> None:
        self.sort = sort
        self.refresh()

    def _show_empty(self, filtered: bool) -> None:
        if filtered:
            icon, title, description = "system-search-symbolic", _("No Games Found"), _("Try a different search")
        elif self.hidden:
            icon, title, description = ("view-conceal-symbolic", _("No Hidden Games"),
                                        _("Games you hide will appear here"))
        else:
            icon, title, description = ("applications-games-symbolic", _("No Games"),
                                        _("Use the + button to add games"))
        self.empty.set_icon_name(icon)
        self.empty.set_title(title)
        self.empty.set_description(description)

    def _source_picked(self, source: str) -> None:
        if source != self.source:
            self.source = source
            self.refresh()

    def _provider_picked(self, provider: str) -> None:
        if provider != self.provider:
            self.provider = provider
            self.source = "all"     # sources belong to a provider
            shared.state_schema.set_string("provider", provider)
            self.refresh()

    def _show_info(self) -> None:
        if (game := self.game) is None:
            return
        self.badge.show_game(game)
        self.title.set_label(game.name)
        self.meta.set_label(meta_text(game))
        if self.panel.get_reveal_child():
            self.details.show(game)

    def _selected(self) -> None:
        self._show_backdrop_of(self.game)
        self._show_info()
        self.details.show(self.game)

    def _show_backdrop_of(self, game: Optional[Game]) -> None:
        self.backdrop.set_texture(TEXTURES.get(game) if game else None)

    # -- pages --
    def show_page(self, name: str, focus: bool = False) -> None:
        self.page = name
        if name == ALL:
            self.panel.set_reveal_child(False)
        if self.selection.games:
            self.stack.set_visible_child_name(name)
        self.header.show_page(name)
        if name == CAROUSEL:
            self._show_backdrop_of(self.game)
        elif focus:
            self.grid.focus_index(self.selection.index)

    def _grid_picked(self, index: int) -> None:
        self.selection.go(index)
        self.show_page(CAROUSEL)
        self.play.grab_focus()

    def toggle_hidden(self) -> None:
        """Show the hidden games instead of the library, or go back."""
        self.hidden = not self.hidden
        self.header.set_hidden(self.hidden)
        self.source = "all"
        self.search_bar.set_search_mode(False)
        self.refresh()

    # -- search --
    def toggle_search(self) -> None:
        self.search_bar.set_search_mode(not self.search_bar.get_search_mode())

    def search(self, text: str) -> None:
        self.search_bar.set_search_mode(True)
        self.search_entry.set_text(text)
        self.search_entry.set_position(-1)

    def _search_mode(self, *_args: object) -> None:
        if self.search_bar.get_search_mode():
            self.search_entry.grab_focus()
        else:
            self.search_entry.set_text("")
            self.play.grab_focus()

    # -- details panel --
    def _panel_toggled(self, *_args: object) -> None:
        shown = self.panel.get_reveal_child()
        if self.details_button.get_active() != shown:
            self.details_button.set_active(shown)
        if shown:
            self.details.show(self.game)

    def reveal(self, game: Game) -> None:
        """Show a game (one just added, say): leave filters, select it."""
        if bool(game.hidden) != self.hidden:
            self.toggle_hidden()
        self.source = "all"
        self.provider = providers.ALL
        self.search_bar.set_search_mode(False)
        self.refresh()
        if game in self.selection.games:
            self.selection.go(self.selection.games.index(game))
            self.show_page(CAROUSEL)

    # -- actions --
    def launch(self) -> None:
        if (game := self.game) is not None:
            self.actions.launch(game)

    # -- Local Cloud launches --
    def _launch_started(self, game: Game) -> None:
        self.launching = game
        self.panel.set_reveal_child(False)
        self.launch_screen.start(game)
        self._show_backdrop_of(game)
        self.stack.set_visible_child_name(LAUNCH)

    def _launch_stage(self, game: Game, stage: str) -> None:
        if game is self.launching:
            self.launch_screen.show_stage(stage)

    def _launch_ended(self, game: Game, error: str) -> None:
        if game is not self.launching:
            return
        if error:
            self.launch_screen.failed(error)     # stays until closed
        else:
            self._close_launch()

    def _close_launch(self) -> None:
        self.launching = None
        self.stack.set_visible_child_name(self.page if self.selection.games else EMPTY)
        self.refresh()
        self.play.grab_focus()

    def _cancel_or_close_launch(self) -> None:
        if self.homelab.launching:
            self.homelab.cancel()
        self._close_launch()

    def back(self) -> bool:
        """What Escape does: close the innermost thing that is open."""
        if self.launching is not None:
            self._cancel_or_close_launch()
        elif self.panel.get_reveal_child():
            self.panel.set_reveal_child(False)
            self.play.grab_focus()
        elif self.search_bar.get_search_mode():
            self.search_bar.set_search_mode(False)
        elif self.page == ALL:
            self.show_page(CAROUSEL)
            self.play.grab_focus()
        elif self.hidden:
            self.toggle_hidden()
        else:
            return False
        return True
