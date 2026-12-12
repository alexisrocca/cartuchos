# main.py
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

"""The application: where the pieces are made and wired together.

Everything else receives what it needs (the store, the launcher, the game
actions) instead of reaching for globals.
"""

import json
import logging
import lzma
import os
import sys
from time import monotonic, time
from typing import Any, Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

# pylint: disable=wrong-import-position
from gi.repository import Adw, Gio, GLib, Gtk

from cartridges import covers, shared
from cartridges.game import Game
from cartridges.homelab import catalog, migration
from cartridges.homelab.agent import HomeLabAgent
from cartridges.homelab.service import HomeLab
from cartridges.launcher import Launcher, forwardable_environment, run_on_host
from cartridges.library_migration import migrate_library
from cartridges.logging.setup import log_system_info, setup_logging
from cartridges.store.managers.cover_manager import CoverManager
from cartridges.store.managers.file_manager import FileManager
from cartridges.store.managers.sgdb_manager import SgdbManager
from cartridges.store.managers.steam_api_manager import SteamAPIManager
from cartridges.store.store import Store
from cartridges.ui.game_actions import GameActions
from cartridges.ui.import_flow import ImportFlow
from cartridges.ui.preferences import CartridgesPreferences
from cartridges.ui.window import CartridgesWindow
from cartridges.utils.tasks import run_async

DEVELOPERS = (
    "kramo https://kramo.page",
    "Geoffrey Coulaud https://geoffrey-coulaud.fr",
    "Rilic https://rilic.red",
    "Arcitec https://github.com/Arcitec",
    "Paweł Lidwin https://github.com/imLinguin",
    "Domenico https://github.com/Domefemia",
    "Rafael Mardojai CM https://mardojai.com",
    "Clara Hobbs https://github.com/Ratfink",
    "Sabri Ünal https://github.com/sabriunal",
)


def option(long_name: str, short_name: str, description: str, arg_description: str) -> GLib.OptionEntry:
    entry = GLib.OptionEntry()
    entry.long_name = long_name
    entry.short_name = ord(short_name)
    entry.flags = int(GLib.OptionFlags.NONE)
    entry.arg = int(GLib.OptionArg.STRING)
    entry.arg_data = None
    entry.description = description
    entry.arg_description = arg_description
    return entry


def read_log_files() -> str:
    """The logs of the last runs, for the About dialog's debug info."""
    runs = []
    for path in shared.log_files:
        opener = lzma.open if path.name.endswith(".xz") else open
        try:
            with opener(path, "rt", encoding="utf-8") as log_file:
                runs.append(log_file.read())
        except OSError:
            continue
    return ("─" * 37 + "\n").join(runs)


class CartridgesApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=shared.APP_ID)
        self.store = Store()
        self.launcher = Launcher()
        # The Local Cloud add-on is optional: without it, games stream to the
        # server set in Preferences
        self.agent = HomeLabAgent()
        self.homelab = HomeLab(self.agent)
        self.actions = GameActions(self, self.store, self.launcher, self.homelab)
        self.import_flow = ImportFlow(self, self.store, self.open_preferences)
        self.window: Optional[CartridgesWindow] = None
        self.init_search_term: Optional[str] = None
        self._catalog_synced_at = 0.0
        self._server_was_online = False

        self.add_main_option_entries((
            option("search", "s", "Open the app with this term in the search entry", "TERM"),
            option("launch", "l", "Run a game with the given game_id", "GAME_ID"),
        ))

    # ------------------------------------------------------------ lifecycle --
    def do_startup(self) -> None:  # pylint: disable=arguments-differ
        Adw.Application.do_startup(self)
        # A console look: dark everywhere (dialogs and menus too), unless the
        # system asks for light
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.PREFER_DARK)
        self._add_actions()

    def do_activate(self) -> None:  # pylint: disable=arguments-differ
        if self.window:
            self.window.present()
            return

        try:
            setup_logging()
        except ValueError:
            pass
        log_system_info()

        migrate_library()
        migration.migrate()     # games of the old Home Lab edition, once
        self._load_library()
        self.agent.start()
        if shared.schema.get_boolean("homelab-wake-on-start"):
            self.agent.wake_when_known()

        self.window = CartridgesWindow(self.store, self.actions, self.undo, application=self)
        if self.init_search_term:
            self.window.home.search(self.init_search_term)
        self.window.present()

        if shared.schema.get_boolean("auto-import"):
            self.import_flow.start(quiet=True)
        # Keep imported Local Cloud games in step with the server's catalog,
        # now if it is on and again whenever it comes on. Never turning it on
        if any(game.remote_catalog_id for game in self.store):
            self.import_homelab(quiet=True)
            self.agent.connect("changed", lambda *_: self._sync_when_online())

    def _load_library(self) -> None:
        # Managers first: loaded games get their signals connected too
        for manager in (FileManager(), CoverManager(), SteamAPIManager(), SgdbManager()):
            self.store.add_manager(manager)
        self.store.load()

        # Covers saved by older versions with WebP compression do not load
        # any more: rewrite them once, off the main thread.
        def done(rewritten: Optional[int], _error: Optional[Exception]) -> None:
            if rewritten:
                self.store.notify_changed()

        run_async(covers.migrate_webp_covers, done)

    # -------------------------------------------------------- command line --
    def do_handle_local_options(self, options: GLib.VariantDict) -> int:  # pylint: disable=arguments-differ
        if search := options.lookup_value("search"):
            self.init_search_term = search.get_string()
        elif game_id := options.lookup_value("launch"):
            return self._launch_from_command_line(game_id.get_string())
        return -1

    def _launch_from_command_line(self, game_id: str) -> int:
        """`cartridges --launch ID`: start the game without opening the
        library. Variables set for this call reach the game."""
        path = shared.games_dir / f"{game_id}.json"
        try:
            with path.open(encoding="utf-8") as file:
                data = json.load(file)
            game = Game(data)
        except (OSError, ValueError, TypeError):
            return 1
        if not game.executable:
            return 1

        run_on_host(self.launcher.command_for(game), forwardable_environment(os.environ))

        data["last_played"] = int(time())
        try:
            tmp = path.with_name(f".{path.name}.tmp")
            with tmp.open("w", encoding="utf-8") as file:
                json.dump(data, file, indent=4, sort_keys=True)
            os.replace(tmp, path)
        except OSError:
            pass

        self.register()
        self.send_notification("launch", Gio.Notification.new(_("{} launched").format(game.name)))
        # A notification stays up ~5 s: leave one more for the animation
        GLib.usleep(6_000_000)
        self.withdraw_notification("launch")
        return 0

    # ------------------------------------------------------------- actions --
    def _add_actions(self) -> None:
        # app.shortcuts comes from libadwaita: it finds shortcuts-dialog.ui
        # at the root of the app's resources.
        simple: tuple[tuple[str, Callable[[], Any], tuple[str, ...]], ...] = (
            ("quit", self.quit, ("<primary>q",)),
            ("about", self.show_about, ()),
            ("preferences", self.open_preferences, ("<primary>comma",)),
            ("add_game", self.add_game, ("<primary>n",)),
            ("import", self.import_flow.start, ("<primary>i",)),
            ("import_homelab", self.import_homelab, ()),
            ("toggle-fullscreen", self.toggle_fullscreen, ("F11",)),
        )
        for name, callback, accels in simple:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_args, callback=callback: callback())
            self.add_action(action)
            if accels:
                self.set_accels_for_action(f"app.{name}", self._platform_accels(accels))

        # "Search on…" for the selected game; the site is the target
        search_on = Gio.SimpleAction.new("search_on", GLib.VariantType.new("s"))
        search_on.connect("activate", self._search_on)
        self.add_action(search_on)

    @staticmethod
    def _platform_accels(accels: tuple[str, ...]) -> list[str]:
        if sys.platform.startswith("darwin"):
            return [accel.replace("<primary>", "<meta>") for accel in accels]
        return list(accels)

    def _search_on(self, _action: Gio.SimpleAction, site: GLib.Variant) -> None:
        if self.window and (game := self.window.home.game):
            self.actions.search_web(game, site.get_string())

    def _sync_when_online(self) -> None:
        online = self.agent.online
        # Once per time it comes on; not again right after a sync
        if online and not self._server_was_online and monotonic() - self._catalog_synced_at > 60:
            self.import_homelab(quiet=True)
        self._server_was_online = online

    def import_homelab(self, quiet: bool = False) -> None:
        """Add the games of the Local Cloud's catalog, and update known ones.
        Asked for by hand, it reaches the server even if that turns it on;
        quietly (the automatic sync), only if the server is already on."""
        connection = self.homelab.connection()
        destination = connection.ssh_host
        if not catalog.valid_destination(destination):
            if not quiet:
                self._toast(_("Set the Local Cloud SSH destination in Preferences."))
            return

        def work() -> Optional[list[catalog.CatalogGame]]:
            if quiet and not catalog.server_answers(connection.host, connection.port):
                return None
            return catalog.fetch_catalog(destination)

        def done(items: Optional[list[catalog.CatalogGame]], error: Optional[Exception]) -> None:
            if error is None and items is None:
                logging.info("Local Cloud is off: its catalog will sync when it is on")
                return
            if error is not None or items is None:
                logging.info("Local Cloud catalog unavailable: %s", error)
                if not quiet:
                    self._toast(str(error) or _("Could not retrieve the Local Cloud catalog over SSH."))
                return
            self._catalog_synced_at = monotonic()
            count = catalog.merge_catalog(self.store, destination, items)
            if not quiet:
                self._toast(ngettext("{} game in the Local Cloud", "{} games in the Local Cloud",
                                     count).format(count))

        run_async(work, done)

    def _toast(self, title: str) -> None:
        if self.window:
            self.window.add_toast(Adw.Toast(title=title, use_markup=False))

    def undo(self) -> bool:
        """Undo the last import if there is one to undo, else the last
        hide or removal."""
        return self.import_flow.undo() or self.actions.undo_last()

    def add_game(self) -> None:
        def reveal(game: Game) -> None:
            if self.window:
                self.window.home.reveal(game)

        self.actions.add(on_done=reveal)

    def toggle_fullscreen(self) -> None:
        if window := self.get_active_window():
            if window.is_fullscreen():
                window.unfullscreen()
            else:
                window.fullscreen()

    def open_preferences(self, page_name: Optional[str] = None,
                         expander_row: Optional[str] = None) -> Optional[CartridgesPreferences]:
        if CartridgesPreferences.is_open:
            return None
        preferences = CartridgesPreferences(self.store, self.agent)
        if page_name:
            preferences.set_visible_page_name(page_name)
        if expander_row:
            getattr(preferences, expander_row).set_expanded(True)
        preferences.present(self.get_active_window())
        return preferences

    def show_about(self) -> None:
        about = Adw.AboutDialog.new_from_appdata(
            shared.PREFIX + "/" + shared.APP_ID + ".metainfo.xml", shared.VERSION
        )
        about.set_developers(DEVELOPERS)
        about.set_designers(("kramo https://kramo.page",))
        about.set_copyright("© 2022-2024 kramo")
        # Translators: Replace this with Your Name, Your Name <your.email@example.com>, or Your Name https://your-site.com for it to show up in the About dialog.
        about.set_translator_credits(_("translator-credits"))
        about.set_debug_info(read_log_files())
        about.set_debug_info_filename("cartridges.log")
        about.add_legal_section(
            "Steam Branding",
            "© 2023 Valve Corporation",
            Gtk.License.CUSTOM,
            "Steam and the Steam logo are trademarks and/or registered trademarks of Valve Corporation in the U.S. and/or other countries.",  # pylint: disable=line-too-long
        )
        about.present(self.get_active_window())


def main(_version: int) -> Any:
    """App entry point"""
    app = CartridgesApplication()
    return app.run(sys.argv)
