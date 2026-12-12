# header.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The bar over the library: brand, filter, Local Cloud, pages, search and menus."""

from typing import Callable

from gi.repository import Adw, Gio, GLib, Gtk

from cartridges.homelab.agent import HomeLabAgent
from cartridges.ui.home.library_filter import LibraryFilter
from cartridges.ui.home.server_status import ServerStatus

SORTS = ((lambda: _("A-Z"), "a-z"), (lambda: _("Z-A"), "z-a"), (lambda: _("Newest"), "newest"),
         (lambda: _("Oldest"), "oldest"), (lambda: _("Last Played"), "last_played"))


def main_menu() -> Gio.Menu:
    sort_menu = Gio.Menu()
    for label, target in SORTS:
        item = Gio.MenuItem.new(label(), None)
        item.set_action_and_target_value("win.sort_by", GLib.Variant("s", target))
        sort_menu.append_item(item)
    library = Gio.Menu()
    library.append_submenu(_("Sort"), sort_menu)
    library.append(_("Show Hidden"), "win.show_hidden")
    app = Gio.Menu()
    app.append(_("Preferences"), "app.preferences")
    app.append(_("Keyboard Shortcuts"), "app.shortcuts")
    app.append(_("About Cartridges"), "app.about")
    menu = Gio.Menu()
    menu.append_section(None, library)
    menu.append_section(None, app)
    return menu


def add_menu() -> Gio.Menu:
    add = Gio.Menu()
    add.append(_("Add Game"), "app.add_game")
    imports = Gio.Menu()
    imports.append(_("Import"), "app.import")
    imports.append(_("Import from Local Cloud"), "app.import_homelab")
    menu = Gio.Menu()
    menu.append_section(None, add)
    menu.append_section(None, imports)
    return menu


class HomeHeader(Adw.Bin):
    """Brand and library filter on the left; the Local Cloud, the view, search,
    adding and the menu on the right; nothing in the middle, so the art of
    the game shows. `on_source`, `on_provider`, `on_page(name)` and
    `on_back_from_hidden()` report what the user picked. Adw.HeaderBar
    cannot be subclassed: this wraps one."""

    __gtype_name__ = "CartuchosHomeHeader"

    def __init__(self, on_source: Callable[[str], None], on_page: Callable[[str], None],
                 on_back_from_hidden: Callable[[], None], on_provider: Callable[[str], None],
                 agent: HomeLabAgent, on_toast: Callable[[Adw.Toast], None]) -> None:
        super().__init__()
        self.bar = Adw.HeaderBar(css_classes=["flat", "home-header"], show_title=False)
        self.set_child(self.bar)

        self.bar.pack_start(Gtk.Label(label="CARTUCHOS", css_classes=["home-brand"]))
        self.filter = LibraryFilter(on_provider, on_source)
        self.bar.pack_start(self.filter)
        self.hidden_badge = Gtk.Button(css_classes=["flat", "home-chip"], tooltip_text=_("Back to the library"),
                                       visible=False)
        chip = Gtk.Box(spacing=6)
        chip.append(Gtk.Label(label=_("Hidden Games")))
        chip.append(Gtk.Image(icon_name="window-close-symbolic", pixel_size=12))
        self.hidden_badge.set_child(chip)
        self.hidden_badge.connect("clicked", lambda *_: on_back_from_hidden())
        self.bar.pack_start(self.hidden_badge)

        self.menu = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text=_("Main Menu"),
                                   menu_model=main_menu())
        self.bar.pack_end(self.menu)
        self.bar.pack_end(Gtk.MenuButton(icon_name="list-add-symbolic", tooltip_text=_("Add Games"),
                                         menu_model=add_menu()))
        self.search_button = Gtk.ToggleButton(icon_name="system-search-symbolic", tooltip_text=_("Search"))
        self.bar.pack_end(self.search_button)

        # Carousel or every cartridge in a grid
        self.pages = Adw.ToggleGroup(css_classes=["flat", "home-pages"])
        self.pages.add(Adw.Toggle(name="carousel", icon_name="view-paged-symbolic", tooltip=_("Carousel")))
        self.pages.add(Adw.Toggle(name="all", icon_name="view-grid-symbolic", tooltip=_("All Games")))
        self.pages.set_active_name("carousel")
        self.pages.connect("notify::active-name",
                           lambda group, _p: (name := group.get_active_name()) and on_page(name))
        self.bar.pack_end(self.pages)

        self.server = ServerStatus(agent, on_toast)
        self.bar.pack_end(self.server)

    def show_page(self, name: str) -> None:
        if self.pages.get_active_name() != name:
            self.pages.set_active_name(name)

    def set_hidden(self, hidden: bool) -> None:
        self.hidden_badge.set_visible(hidden)
