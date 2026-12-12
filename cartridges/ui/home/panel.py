# panel.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The selected game's sheet: what it is, and everything about it edited in
place — cover, name, command, how it streams — without leaving the library.
Text fields apply with Enter or their ✓; switches and choices at once."""

from pathlib import Path
from typing import Callable, Optional

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from cartridges import covers, providers
from cartridges.game import Game
from cartridges.importer.registry import source_name
from cartridges.providers import HOMELAB, LOCAL
from cartridges.ui.cover_image import CoverImage
from cartridges.ui.game_actions import SEARCH_SITES, GameActions
from cartridges.ui.home.providers import ProviderBadge
from cartridges.ui.home.stream_settings import StreamSettingsGroup
from cartridges.utils.relative_date import relative_date


class GamePanel(Gtk.Box):
    __gtype_name__ = "CartuchosGamePanel"

    def __init__(self, actions: GameActions, on_stream_changed: Callable[[Game], None]) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=24, width_request=360,
                         css_classes=["home-panel"])
        self.actions = actions
        self.game: Optional[Game] = None
        self.append(self._head())
        self.append(self._game_group())
        self.home_lab = self._home_lab_group()
        self.append(self.home_lab)
        self.stream = StreamSettingsGroup(on_stream_changed)
        self.append(self.stream)
        self.append(self._info_group())
        self.append(self._manage_group())

    # -- building --
    def _head(self) -> Gtk.Widget:
        head = Gtk.Box(spacing=16)
        # Always the same size: covers come in many resolutions
        self.cover = CoverImage(112, 168, css_classes=["home-panel-cover"], valign=Gtk.Align.START)
        head.append(self.cover)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, valign=Gtk.Align.CENTER,
                         hexpand=True)
        self.badge = ProviderBadge()
        self.badge.set_halign(Gtk.Align.START)
        self.title = Gtk.Label(xalign=0, wrap=True, css_classes=["title-2"])
        self.developer = Gtk.Label(xalign=0, wrap=True, css_classes=["home-meta"])
        for widget in (self.badge, self.title, self.developer):
            column.append(widget)
        head.append(column)
        return head

    def _game_group(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(title=_("Game"))
        self.name = self._entry(_("Name"), lambda text: self._apply_name(text))
        self.developer_row = self._entry(_("Developer"), lambda text: self._change(developer=text or None))
        self.command = self._entry(_("Command"), lambda text: self._apply_command(text))
        for row in (self.name, self.developer_row, self.command):
            group.add(row)

        self.cover_row = Adw.ActionRow(title=_("Cover"))
        self.cover_spinner = Adw.Spinner(visible=False)
        self.cover_row.add_suffix(self.cover_spinner)
        choose = Gtk.Button(icon_name="document-open-symbolic", tooltip_text=_("Choose an Image"),
                            valign=Gtk.Align.CENTER, css_classes=["flat"])
        choose.connect("clicked", lambda *_: self._choose_cover())
        search = Gtk.Button(icon_name="system-search-symbolic", tooltip_text=_("Search SteamGridDB"),
                            valign=Gtk.Align.CENTER, css_classes=["flat"])
        search.connect("clicked", lambda *_: self._search_cover())
        self.remove_cover = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=_("Remove the Cover"),
                                       valign=Gtk.Align.CENTER, css_classes=["flat"])
        self.remove_cover.connect("clicked", lambda *_: self.game and self.actions.remove_cover(self.game))
        for button in (choose, search, self.remove_cover):
            self.cover_row.add_suffix(button)
        group.add(self.cover_row)
        return group

    def _home_lab_group(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(title=_("Local Cloud"))
        self.wolf_app = self._entry(_("Wolf App"), lambda text: self._apply_wolf_app(text))
        self.steam_id = self._entry(_("Steam Game ID (Optional)"), lambda text: self._apply_steam_id(text))
        self.steam_id.set_input_purpose(Gtk.InputPurpose.DIGITS)
        self.mouse = Adw.SwitchRow(title=_("Relative Mouse"),
                                   subtitle=_("For games that capture the pointer"))
        self.mouse.connect("notify::active", lambda row, _p: self._change(remote_relative_mouse=row.get_active()))
        for row in (self.wolf_app, self.steam_id, self.mouse):
            group.add(row)
        return group

    def _info_group(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(title=_("Information"))
        self.facts: dict[str, Adw.ActionRow] = {}
        for key, title in (("provider", _("Plays on")), ("source", _("Source")),
                           ("added", _("Added")), ("played", _("Last played"))):
            row = Adw.ActionRow(title=title, css_classes=["property"])
            group.add(row)
            self.facts[key] = row
        lookup = Adw.ExpanderRow(title=_("Look Up Online"))
        for key, (label, _url) in SEARCH_SITES.items():
            row = Adw.ActionRow(title=label, activatable=True)
            row.add_suffix(Gtk.Image(icon_name="adw-external-link-symbolic"))
            row.connect("activated", lambda _row, key=key: self.game and self.actions.search_web(self.game, key))
            lookup.add_row(row)
        group.add(lookup)
        return group

    def _manage_group(self) -> Gtk.Widget:
        buttons = Gtk.Box(spacing=10, homogeneous=True)
        self.hide_label = Gtk.Label()
        self.hide_icon = Gtk.Image()
        self.hide_button = Gtk.Button(child=_icon_label(self.hide_icon, self.hide_label),
                                      css_classes=["home-ghost"])
        self.hide_button.connect("clicked", lambda *_: self.game and self.actions.toggle_hidden(self.game))
        remove = Gtk.Button(child=_icon_label(Gtk.Image(icon_name="user-trash-symbolic"),
                                              Gtk.Label(label=_("Remove"))),
                            css_classes=["home-ghost", "home-danger"], tooltip_text=_("Remove from Library"))
        remove.connect("clicked", lambda *_: self.game and self.actions.remove(self.game))
        buttons.append(self.hide_button)
        buttons.append(remove)
        return buttons

    @staticmethod
    def _entry(title: str, on_apply: Callable[[str], None]) -> Adw.EntryRow:
        row = Adw.EntryRow(title=title, show_apply_button=True)
        row.connect("apply", lambda entry: on_apply(entry.get_text().strip()))
        return row

    # -- showing --
    def show(self, game: Optional[Game]) -> None:
        """Show a game; refreshing the same game keeps what is being typed."""
        new = game is not self.game
        self.game = game
        if game is None:
            return
        provider = providers.provider_of(game)
        self.badge.show_game(game, local_too=True)
        self.title.set_label(game.name)
        self.developer.set_label(game.developer or "")
        self.developer.set_visible(bool(game.developer))
        self._show_cover(game)

        for row, value in ((self.name, game.name), (self.developer_row, game.developer or ""),
                           (self.command, game.executable), (self.wolf_app, game.remote_app),
                           (self.steam_id, self._steam_id(game))):
            if new or not row.has_focus():
                self._set_text(row, value)
        # GeForce NOW builds its command; Local Cloud games have none
        self.command.set_visible(provider == LOCAL)
        self.home_lab.set_visible(provider == HOMELAB)
        self.mouse.set_active(game.remote_relative_mouse)
        self.stream.show_game(game)

        info = providers.get(provider)
        self.facts["provider"].set_subtitle(info.name)
        self.facts["provider"].set_tooltip_text(info.description)
        self.facts["source"].set_subtitle(source_name(game.base_source))
        self.facts["added"].set_subtitle(relative_date(game.added) if game.added else "—")
        self.facts["played"].set_subtitle(relative_date(game.last_played) if game.last_played else _("Never"))
        self.hide_label.set_label(_("Unhide") if game.hidden else _("Hide"))
        self.hide_icon.set_from_icon_name("view-reveal-symbolic" if game.hidden else "view-conceal-symbolic")
        if new:
            self.cover_spinner.set_visible(False)
            # A new game starts at the top of its sheet
            if (scrolled := self.get_ancestor(Gtk.ScrolledWindow)) is not None:
                scrolled.get_vadjustment().set_value(0)

    def _show_cover(self, game: Game) -> None:
        path = covers.find(game.game_id)
        texture = None
        if path is not None:
            try:
                texture = Gdk.Texture.new_from_filename(str(path))
            except GLib.Error:
                texture = None
        self.cover.set_paintable(texture)
        self.cover.set_visible(texture is not None)
        self.remove_cover.set_visible(path is not None)

    @staticmethod
    def _set_text(row: Adw.EntryRow, text: str) -> None:
        if row.get_text() != text:
            row.set_text(text)

    @staticmethod
    def _steam_id(game: Game) -> str:
        kind, _sep, steam_id = game.remote_selection.partition(":")
        return steam_id if kind == "steam" else ""

    # -- applying --
    def _change(self, **values: object) -> None:
        if self.game is not None:
            self.actions.change(self.game, **values)

    def _refuse(self, row: Adw.EntryRow, value: str, message: str) -> None:
        """Put back the saved value and say why."""
        row.add_css_class("error")
        GLib.timeout_add(1500, lambda: row.remove_css_class("error") or GLib.SOURCE_REMOVE)
        self._set_text(row, value)
        self.actions.show_toast(Adw.Toast(title=message))

    def _apply_name(self, name: str) -> None:
        if self.game is None:
            return
        if not name:
            self._refuse(self.name, self.game.name, _("Game title cannot be empty."))
            return
        self._change(name=name)

    def _apply_command(self, command: str) -> None:
        if self.game is None:
            return
        if not command:
            self._refuse(self.command, self.game.executable, _("Executable cannot be empty."))
            return
        self._change(executable=command)

    def _apply_wolf_app(self, app: str) -> None:
        if self.game is None:
            return
        if not app:
            self._refuse(self.wolf_app, self.game.remote_app, _("Local Cloud games need their Wolf app."))
            return
        self._change(remote_app=app)

    def _apply_steam_id(self, steam_id: str) -> None:
        if self.game is None:
            return
        if steam_id and not steam_id.isdigit():
            self._refuse(self.steam_id, self._steam_id(self.game), _("The Steam game ID must be a number."))
            return
        self._change(remote_selection=f"steam:{steam_id}" if steam_id else "")

    # -- cover --
    def _choose_cover(self) -> None:
        images = Gtk.FileFilter(name=_("Images"))
        images.add_pixbuf_formats()
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(images)
        dialog = Gtk.FileDialog(filters=filters, default_filter=images)

        def chosen(_dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
            try:
                file = dialog.open_finish(result)
            except GLib.Error:
                return
            if file is not None and file.get_path():
                self._use_cover(Path(file.get_path()))

        dialog.open(self.get_root(), None, chosen)

    def _search_cover(self) -> None:
        from cartridges.ui.cover_picker import CoverPicker  # pylint: disable=import-outside-toplevel

        if (game := self.game) is None:
            return
        steam_id = self._steam_id(game)
        if not steam_id and game.base_source == "steam" and game.game_id.rpartition("_")[2].isdigit():
            steam_id = game.game_id.rpartition("_")[2]
        CoverPicker(game.name, steam_id, lambda path: self._use_cover(Path(path))).present(self.get_root())

    def _use_cover(self, image: Path) -> None:
        if (game := self.game) is None:
            return
        self.cover_spinner.set_visible(True)
        self.actions.set_cover(game, image, lambda _ok: self.cover_spinner.set_visible(False))


def _icon_label(icon: Gtk.Image, label: Gtk.Label) -> Gtk.Widget:
    box = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
    box.append(icon)
    box.append(label)
    return box
