# details_dialog.py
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

"""Adding a game by hand, or editing one: name, developer, command, cover."""

import shlex
from pathlib import Path
from sys import platform
from time import time
from typing import Any, Callable, Optional

from gi.repository import Adw, Gdk, Gio, GLib, Gtk
from PIL import Image

from cartridges import covers, shared
from cartridges.errors.friendly_error import FriendlyError
from cartridges.game import Game
from cartridges.store.managers.sgdb_manager import SgdbManager
from cartridges.store.store import Store
from cartridges.ui.cover_picker import CoverPicker
from cartridges.ui.dialogs import create_dialog
from cartridges.utils.tasks import run_async


@Gtk.Template(resource_path=shared.PREFIX + "/gtk/details-dialog.ui")
class DetailsDialog(Adw.Dialog):
    __gtype_name__ = "DetailsDialog"

    cover_overlay: Gtk.Overlay = Gtk.Template.Child()
    cover: Gtk.Picture = Gtk.Template.Child()
    cover_button_edit: Gtk.Button = Gtk.Template.Child()
    cover_button_search: Gtk.Button = Gtk.Template.Child()
    cover_button_delete_revealer: Gtk.Revealer = Gtk.Template.Child()
    cover_button_delete: Gtk.Button = Gtk.Template.Child()
    spinner: Adw.Spinner = Gtk.Template.Child()

    name: Adw.EntryRow = Gtk.Template.Child()
    developer: Adw.EntryRow = Gtk.Template.Child()
    executable: Adw.EntryRow = Gtk.Template.Child()

    exec_info_label: Gtk.Label = Gtk.Template.Child()
    exec_info_popover: Gtk.Popover = Gtk.Template.Child()
    file_chooser_button: Gtk.Button = Gtk.Template.Child()

    apply_button: Gtk.Button = Gtk.Template.Child()

    # Only one dialog at a time
    is_open: bool = False

    placeholder = None

    def __init__(self, store: Store, game: Optional[Game] = None,
                 on_done: Optional[Callable[[Game], None]] = None, **kwargs: Any):
        super().__init__(**kwargs)
        self.__class__.is_open = True
        self.connect("closed", lambda *_: self._closed())

        self.store = store
        self.game = game
        self.on_done = on_done
        # The cover shown, and whether Apply has to save it (None: no cover)
        self.cover_path: Optional[Path] = covers.find(game.game_id) if game else None
        self.cover_changed = False

        if self.game:
            self.set_title(_("Game Details"))
            self.name.set_text(self.game.name)
            if self.game.developer:
                self.developer.set_text(self.game.developer)
            self.executable.set_text(self.game.executable)
            self.apply_button.set_label(_("Apply"))
        else:
            self.set_title(_("Add New Game"))
            self.apply_button.set_label(_("Add"))
        self._add_home_lab_rows(game)
        self._show_cover()

        image_filter = Gtk.FileFilter(name=_("Images"))

        # .palm and .pdf are write-only
        for extension in set(Image.registered_extensions()) - {".palm", ".pdf"}:
            image_filter.add_suffix(extension[1:])

        image_filter.add_suffix("svg")  # Gdk.Texture supports .svg but PIL doesn't

        image_filters = Gio.ListStore.new(Gtk.FileFilter)
        image_filters.append(image_filter)

        exec_filter = Gtk.FileFilter(name=_("Executables"))
        exec_filter.add_mime_type("application/x-executable")

        exec_filters = Gio.ListStore.new(Gtk.FileFilter)
        exec_filters.append(exec_filter)

        self.image_file_dialog = Gtk.FileDialog()
        self.image_file_dialog.set_filters(image_filters)
        self.image_file_dialog.set_default_filter(image_filter)

        self.exec_file_dialog = Gtk.FileDialog()
        self.exec_file_dialog.set_filters(exec_filters)
        self.exec_file_dialog.set_default_filter(exec_filter)

        # Translate this string as you would translate "file"
        file_name = _("file.txt")
        # As in software
        exe_name = _("program")

        if platform == "win32":
            exe_name += ".exe"
            # Translate this string as you would translate "path to {}"
            exe_path = _("C:\\path\\to\\{}").format(exe_name)
            # Translate this string as you would translate "path to {}"
            file_path = _("C:\\path\\to\\{}").format(file_name)
            command = "start"
        else:
            # Translate this string as you would translate "path to {}"
            exe_path = _("/path/to/{}").format(exe_name)
            # Translate this string as you would translate "path to {}"
            file_path = _("/path/to/{}").format(file_name)
            command = "open" if platform == "darwin" else "xdg-open"

        # pylint: disable=line-too-long
        exec_info_text = _(
            'To launch the executable "{}", use the command:\n\n<tt>"{}"</tt>\n\nTo open the file "{}" with the default application, use:\n\n<tt>{} "{}"</tt>\n\nIf the path contains spaces, make sure to wrap it in double quotes!'
        ).format(exe_name, exe_path, file_name, command, file_path)

        self.exec_info_label.set_label(exec_info_text)

        self.exec_info_popover.update_property(
            (Gtk.AccessibleProperty.LABEL,),
            (
                exec_info_text.replace("<tt>", "").replace("</tt>", ""),
            ),  # Remove formatting, else the screen reader reads it
        )

        def set_exec_info_a11y_label(*_args: Any) -> None:
            self.set_focus(self.exec_info_popover)

        self.exec_info_popover.connect("show", set_exec_info_a11y_label)

        self.cover_button_delete.connect("clicked", self.delete_pixbuf)
        self.cover_button_edit.connect("clicked", self.choose_cover)
        self.cover_button_search.connect("clicked", self.search_cover)
        self.file_chooser_button.connect("clicked", self.choose_executable)
        self.apply_button.connect("clicked", self.apply_preferences)

        self.name.connect("entry-activated", self.focus_executable)
        self.developer.connect("entry-activated", self.focus_executable)
        self.executable.connect("entry-activated", self.apply_preferences)

        self.set_focus(self.name)

    def _add_home_lab_rows(self, game: Optional[Game]) -> None:
        """A game streamed from the Local Cloud: the Wolf app that opens it and,
        for a Steam game, its ID (to wait until it is running)."""
        group = Adw.PreferencesGroup(title=_("Local Cloud"),
                                     description=_("Leave the Wolf app empty for games on this PC"))
        self.remote_app = Adw.EntryRow(title=_("Wolf App"))
        self.remote_steam_id = Adw.EntryRow(title=_("Steam Game ID (Optional)"),
                                            input_purpose=Gtk.InputPurpose.DIGITS)
        self.remote_relative_mouse = Adw.SwitchRow(title=_("Relative Mouse"))
        if game:
            self.remote_app.set_text(game.remote_app)
            kind, _sep, steam_id = game.remote_selection.partition(":")
            self.remote_steam_id.set_text(steam_id if kind == "steam" else "")
            self.remote_relative_mouse.set_active(game.remote_relative_mouse)
        for row in (self.remote_app, self.remote_steam_id, self.remote_relative_mouse):
            group.add(row)
        self.executable.get_ancestor(Adw.PreferencesPage).add(group)

    # -- cover --
    def _show_cover(self) -> None:
        texture = None
        if self.cover_path:
            try:
                texture = Gdk.Texture.new_from_filename(str(self.cover_path))
            except GLib.Error:
                texture = None
        if texture is None:
            texture = Gdk.Texture.new_from_resource(shared.PREFIX + "/library_placeholder.svg")
        self.cover.set_paintable(texture)
        self.cover_button_delete_revealer.set_reveal_child(self.cover_path is not None)

    def delete_pixbuf(self, *_args: Any) -> None:
        self.cover_path = None
        self.cover_changed = True
        self._show_cover()

    def set_cover(self, _source: Any, result: Gio.Task, *_args: Any) -> None:
        try:
            path = self.image_file_dialog.open_finish(result).get_path()
        except GLib.Error:
            return
        self.use_cover_file(path)

    def search_cover(self, *_args: Any) -> None:
        CoverPicker(self.name.get_text().strip(), self.steam_id(), self.use_cover_file).present(self)

    def steam_id(self) -> str:
        """The Steam app ID of the game, to offer its own cover."""
        if (remote_id := self.remote_steam_id.get_text().strip()).isdigit():
            return remote_id
        if self.game and self.game.base_source == "steam":
            app_id = self.game.game_id.rpartition("_")[2]
            if app_id.isdigit():
                return app_id
        return ""

    def use_cover_file(self, path: str) -> None:
        """Show the image at path as the new cover (saved on Apply). The image
        is converted in a thread; the dialog is only touched back here."""

        def done(cover: Optional[Path], _error: Optional[Exception]) -> None:
            self.toggle_loading()
            if cover is None:
                create_dialog(self, _("Couldn't Use the Image"), _("The file is not an image Cartridges can read."))
                return
            self.cover_path = cover
            self.cover_changed = True
            self._show_cover()

        self.toggle_loading()
        run_async(lambda: covers.cover_from_image(Path(path)), done)

    def toggle_loading(self) -> None:
        self.apply_button.set_sensitive(not self.apply_button.get_sensitive())
        self.spinner.set_visible(not self.spinner.get_visible())
        self.cover_overlay.set_opacity(not self.cover_overlay.get_opacity())

    # -- applying --
    def apply_preferences(self, *_args: Any) -> None:
        final_name = self.name.get_text().strip()
        final_developer = self.developer.get_text().strip()
        final_executable = self.executable.get_text().strip()
        remote_app = self.remote_app.get_text().strip()
        steam_id = self.remote_steam_id.get_text().strip()

        title = _("Couldn't Apply Preferences") if self.game else _("Couldn't Add Game")
        if not final_name:
            create_dialog(self, title, _("Game title cannot be empty."))
            return
        # A Local Cloud game needs no executable: Wolf opens it
        if not final_executable and not remote_app:
            create_dialog(self, title, _("Executable cannot be empty."))
            return
        if steam_id and not steam_id.isdigit():
            create_dialog(self, title, _("The Steam game ID must be a number."))
            return

        is_new = self.game is None
        if self.game is None:
            self.game = Game({
                "game_id": self.store.next_imported_id(),
                "hidden": False,
                "source": "imported",
                "added": int(time()),
            })

        game = self.game
        game.name = final_name
        game.developer = final_developer or None
        game.executable = final_executable
        if remote_app != game.remote_app:
            game.remote_status = ""     # the catalog's status channel was for the old app
        game.remote_app = remote_app
        game.remote_selection = f"steam:{steam_id}" if steam_id else ""
        game.remote_relative_mouse = self.remote_relative_mouse.get_active()
        if self.cover_changed:
            covers.save(game.game_id, self.cover_path)
            if game.remote_catalog_id:
                # Chosen by hand: the Local Cloud catalog must not replace it
                game.remote_cover_digest = "manual"

        if is_new:
            self.store.add_game(game, {}, run_pipeline=False)
        game.save()
        game.update()

        # Without a cover, try SteamGridDB
        if covers.find(game.game_id) is None:
            sgdb = self.store.managers.get(SgdbManager)
            if sgdb is not None:
                sgdb.reset_cancellable()
                sgdb.process_game(game, {}, lambda manager: self._sgdb_done(game, manager))

        self.close()
        if self.on_done:
            self.on_done(game)

    def _sgdb_done(self, game: Game, manager: SgdbManager) -> None:
        game.update()
        app = Gio.Application.get_default()
        for error in manager.collect_errors():
            if isinstance(error, FriendlyError):
                create_dialog(
                    app.get_active_window(), error.title, error.subtitle, "open_preferences", _("Preferences")
                ).connect("response", lambda _d, response: response == "open_preferences"
                          and app.open_preferences(page_name="sgdb"))
                break

    # -- executable --
    def focus_executable(self, *_args: Any) -> None:
        self.set_focus(self.executable)

    def set_executable(self, _source: Any, result: Gio.Task, *_args: Any) -> None:
        try:
            path = self.exec_file_dialog.open_finish(result).get_path()
        except GLib.Error:
            return
        self.executable.set_text(shlex.quote(path))

    def choose_executable(self, *_args: Any) -> None:
        self.exec_file_dialog.open(self.get_root(), None, self.set_executable)

    def choose_cover(self, *_args: Any) -> None:
        self.image_file_dialog.open(self.get_root(), None, self.set_cover)

    def _closed(self) -> None:
        self.__class__.is_open = False
