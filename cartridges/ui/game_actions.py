# game_actions.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the user can do to a game, with the dialogs and toasts it takes.

Views call these; they never change games themselves. Undoing works the same
from the toast's button and from Ctrl+Z.
"""

import logging
from pathlib import Path
from time import time
from typing import Callable, Optional
from urllib.parse import quote

from gi.repository import Adw, Gio, Gtk

from cartridges import covers, shared
from cartridges.game import Game
from cartridges.homelab.service import HomeLab
from cartridges.launcher import Launcher, LaunchPlan
from cartridges.providers import HOMELAB, provider_of
from cartridges.store.store import Store
from cartridges.utils.tasks import run_async

SEARCH_SITES = {
    "igdb": ("IGDB", "https://www.igdb.com/search?type=1&q="),
    "sgdb": ("SteamGridDB", "https://www.steamgriddb.com/search/grids?term="),
    "protondb": ("ProtonDB", "https://www.protondb.com/search?q="),
    "pcgw": ("PCGamingWiki", "https://www.pcgamingwiki.com/w/index.php?search="),
    "lutris": ("Lutris", "https://lutris.net/games?q="),
    "hltb": ("HowLongToBeat", "https://howlongtobeat.com/?q="),
}

HIDE, REMOVE = "hide", "remove"


class GameActions:
    def __init__(self, app: Adw.Application, store: Store, launcher: Launcher,
                 homelab: HomeLab) -> None:
        self.app = app
        self.store = store
        self.launcher = launcher
        self.homelab = homelab
        # Undoable changes, oldest first: (game, kind) → its toast
        self.toasts: dict[tuple[Game, str], Adw.Toast] = {}
        store.connect("game-purged", lambda _store, game: self._forget(game))

    @property
    def window(self) -> Optional[Gtk.Window]:
        return self.app.get_active_window()

    def show_toast(self, toast: Adw.Toast) -> None:
        if (window := self.window) is not None and hasattr(window, "add_toast"):
            window.add_toast(toast)

    # -- playing --
    def launch(self, game: Game) -> None:
        if provider_of(game) == HOMELAB:
            # The view shows the launch screen from the service's signals
            self.homelab.launch(game, self._screen_fps())
            return
        plan = self.launcher.plan(game)
        if plan.confirm == "restart-geforce-now":
            self._confirm_geforce_now_restart(game, plan)
        else:
            self._start(game, plan)

    def _screen_fps(self) -> int:
        """The refresh rate of the display the window is on, for streams
        that take their FPS from it."""
        window = self.window
        surface = window.get_surface() if window is not None else None
        monitor = surface.get_display().get_monitor_at_surface(surface) if surface else None
        rate = monitor.get_refresh_rate() if monitor is not None else 0    # millihertz
        return round(rate / 1000) if rate > 0 else 60

    def _confirm_geforce_now_restart(self, game: Game, plan: LaunchPlan) -> None:
        dialog = Adw.AlertDialog.new(
            _("GeForce NOW Is Open"),
            # The variable is the title of the game
            _("To open {} directly, GeForce NOW has to restart. "
              "A game you are playing in the cloud will be closed.").format(game.name),
        )
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("restart", _("Restart GeForce NOW"))
        # Restarting ends the game in the cloud: Enter or the gamepad's A must
        # never do it by default.
        dialog.set_response_appearance("restart", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", lambda _d, response: response == "restart" and self._start(game, plan))
        dialog.present(self.window)

    def _start(self, game: Game, plan: LaunchPlan) -> None:
        game.last_played = int(time())
        game.save()
        game.update()
        self.launcher.run(plan)
        if shared.schema.get_boolean("exit-after-launch"):
            self.app.quit()
            return
        # The variable is the title of the game
        self.show_toast(Adw.Toast(title=_("{} launched").format(game.name), use_markup=False))

    # -- hiding and removing, undoable --
    def toggle_hidden(self, game: Game, undoable: bool = True) -> None:
        game.hidden = not game.hidden
        game.save()
        game.update()
        if undoable:
            # The variable is the title of the game
            title = _("{} hidden") if game.hidden else _("{} unhidden")
            self._undoable(game, HIDE, title.format(game.name))

    def remove(self, game: Game) -> None:
        game.removed = True
        game.save()
        game.update()
        # The variable is the title of the game
        self._undoable(game, REMOVE, _("{} removed").format(game.name))

    def undo(self, game: Game, kind: str) -> None:
        if (toast := self.toasts.pop((game, kind), None)) is not None:
            toast.dismiss()
        if kind == HIDE:
            self.toggle_hidden(game, undoable=False)
        elif kind == REMOVE:
            game.removed = False
            game.save()
            game.update()

    def undo_last(self) -> bool:
        """Undo the most recent change that can still be undone."""
        if not self.toasts:
            return False
        game, kind = next(reversed(self.toasts))
        self.undo(game, kind)
        return True

    def _undoable(self, game: Game, kind: str, title: str) -> None:
        if (old := self.toasts.pop((game, kind), None)) is not None:
            old.dismiss()
        toast = Adw.Toast(title=title, use_markup=False, priority=Adw.ToastPriority.HIGH,
                          button_label=_("Undo"))
        toast.connect("button-clicked", lambda *_: self.undo(game, kind))
        toast.connect("dismissed", lambda *_: self._dismissed(game, kind, toast))
        self.toasts[(game, kind)] = toast
        self.show_toast(toast)

    def _dismissed(self, game: Game, kind: str, toast: Adw.Toast) -> None:
        if self.toasts.get((game, kind)) is toast:
            del self.toasts[(game, kind)]

    def _forget(self, game: Game) -> None:
        for kind in (HIDE, REMOVE):
            if (toast := self.toasts.pop((game, kind), None)) is not None:
                toast.dismiss()

    # -- editing in place --
    def change(self, game: Game, **values: object) -> None:
        """Set fields of a game (name, developer, executable, remote_*) and
        save it. Views refresh from the store."""
        if values.get("remote_app", game.remote_app) != game.remote_app:
            values.setdefault("remote_status", "")    # the catalog's channel was for the old app
        changed = {key: value for key, value in values.items() if getattr(game, key) != value}
        if not changed:
            return
        for key, value in changed.items():
            setattr(game, key, value)
        game.save()
        game.update()

    def set_cover(self, game: Game, image: Path, on_done: Optional[Callable[[bool], None]] = None) -> None:
        """Make an image the game's cover. The conversion runs in a thread."""

        def done(cover: Optional[Path], _error: Optional[Exception]) -> None:
            if cover is not None:
                covers.save(game.game_id, cover)
                self._cover_changed(game)
            else:
                self.show_toast(Adw.Toast(title=_("The file is not an image Cartridges can read.")))
            if on_done:
                on_done(cover is not None)

        run_async(lambda: covers.cover_from_image(image), done)

    def remove_cover(self, game: Game) -> None:
        covers.save(game.game_id, None)
        self._cover_changed(game)

    def _cover_changed(self, game: Game) -> None:
        if game.remote_catalog_id:
            # Chosen by hand: the Local Cloud catalog must not replace it
            game.remote_cover_digest = "manual"
        game.save()
        game.update()

    # -- the rest --
    def add(self, on_done: Optional[Callable[[Game], None]] = None) -> None:
        """Add a game by hand. Games already in the library are edited in
        place, in the library's side panel."""
        from cartridges.ui.details_dialog import DetailsDialog  # pylint: disable=import-outside-toplevel

        if DetailsDialog.is_open:
            return
        DetailsDialog(self.store, on_done=on_done).present(self.window)

    def search_web(self, game: Game, site: str) -> None:
        if site not in SEARCH_SITES:
            logging.warning("Unknown search site %s", site)
            return
        Gio.AppInfo.launch_default_for_uri(f"{SEARCH_SITES[site][1]}{quote(game.name)}")
