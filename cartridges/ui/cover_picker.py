"""Cover picker: browse SteamGridDB (and Steam, for Steam games) and choose a
cover instead of taking the first automatic match."""

import logging
import tempfile
from typing import Callable, Optional

import requests
from gi.repository import Adw, Gdk, GLib, Gtk, Pango

from cartridges import shared
from cartridges.ui.cover_image import CoverImage
from cartridges.utils.steam import STEAM_COVER_URL
from cartridges.utils.tasks import run_async

API = "https://www.steamgriddb.com/api/v2/"
STEAM_COVER = STEAM_COVER_URL
STEAM_COVER_SMALL = STEAM_COVER_URL.replace("_2x.jpg", ".jpg")

# Covers are 2:3, like the cartridges they end up in
TILE_WIDTH, TILE_HEIGHT = 140, 210


class CoverTile(Gtk.FlowBoxChild):
    """One cover to choose: the image (a spinner until it arrives), who made
    it, and a tag for the official Steam one."""

    def __init__(self, option: dict) -> None:
        super().__init__(tooltip_text=option["label"], css_classes=["cover-option"])
        self.option = option
        self.image = CoverImage(TILE_WIDTH, TILE_HEIGHT, css_classes=["cover-option-image"])
        self.spinner = Adw.Spinner(width_request=24, height_request=24,
                                   halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        frame = Gtk.Overlay(child=self.image, halign=Gtk.Align.CENTER)
        frame.add_overlay(self.spinner)
        if option.get("tag"):
            frame.add_overlay(Gtk.Label(label=option["tag"], css_classes=["cover-option-tag"],
                                        halign=Gtk.Align.START, valign=Gtk.Align.START))

        caption = Gtk.Label(label=option["label"], ellipsize=Pango.EllipsizeMode.END,
                            max_width_chars=1, hexpand=True, css_classes=["caption", "dim-label"])
        cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, width_request=TILE_WIDTH)
        cell.append(frame)
        cell.append(caption)
        self.set_child(cell)

    def show_image(self, texture: Gdk.Texture) -> None:
        self.image.set_paintable(texture)
        self.spinner.set_visible(False)

    def set_busy(self, busy: bool) -> None:
        self.spinner.set_visible(busy)


class CoverPicker(Adw.Dialog):
    """Lists SteamGridDB matches for a search and their 600x900 covers.
    Choosing one downloads it and calls on_chosen(path)."""

    def __init__(self, game_name: str, steam_id: str, on_chosen: Callable[[str], None]) -> None:
        super().__init__(title=_("Choose a Cover"), content_width=820, content_height=720)
        self.on_chosen = on_chosen
        self.steam_id = steam_id
        self.games: list[dict] = []
        self.generation = 0
        self.headers = {"Authorization": f"Bearer {shared.schema.get_string('sgdb-key')}"}

        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())

        search_row = Gtk.Box(spacing=8, margin_start=16, margin_end=16, margin_bottom=8)
        self.search = Gtk.SearchEntry(text=game_name, hexpand=True,
                                      placeholder_text=_("Search SteamGridDB"))
        self.search.connect("activate", lambda *_: self.find_games())
        # Which game of the search the covers are of
        self.matches = Gtk.DropDown(model=Gtk.StringList(), width_request=280,
                                    tooltip_text=_("Game"))
        self.matches.connect("notify::selected", lambda *_: self.load_covers())
        search_row.append(self.search)
        search_row.append(self.matches)
        view.add_top_bar(search_row)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)

        loading = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                          halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        loading.append(Adw.Spinner(width_request=32, height_request=32))
        self.loading_label = Gtk.Label(css_classes=["dim-label"])
        loading.append(self.loading_label)
        self.stack.add_named(loading, "loading")

        self.message = Adw.StatusPage(icon_name="image-missing-symbolic", css_classes=["compact"])
        self.stack.add_named(self.message, "message")

        self.grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                min_children_per_line=2, max_children_per_line=8,
                                row_spacing=16, column_spacing=8, valign=Gtk.Align.START,
                                margin_top=8, margin_bottom=16, margin_start=12, margin_end=12,
                                css_classes=["cover-options"])
        self.grid.connect("child-activated", self.choose)
        scroller = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.grid)
        self.stack.add_named(scroller, "covers")

        view.set_content(self.stack)
        self.toasts = Adw.ToastOverlay(child=view)
        self.set_child(self.toasts)

        if not shared.schema.get_string("sgdb-key") and not steam_id:
            self.show_message(_("No SteamGridDB Key"),
                              _("Add a SteamGridDB API key in Preferences → SteamGridDB to browse covers."))
            return
        self.find_games(initial=True)

    # States -----------------------------------------------------------------

    def show_loading(self, text: str) -> None:
        self.loading_label.set_label(text)
        self.stack.set_visible_child_name("loading")

    def show_message(self, title: str, description: str = "") -> None:
        self.message.set_title(title)
        self.message.set_description(description)
        self.stack.set_visible_child_name("message")

    # Searching --------------------------------------------------------------

    def find_games(self, initial: bool = False) -> None:
        query = self.search.get_text().strip()
        use_steam = initial and self.steam_id
        if not query and not use_steam:
            return
        self.show_loading(_("Searching…"))

        def work() -> list[dict]:
            if use_steam:
                res = requests.get(f"{API}games/steam/{self.steam_id}", headers=self.headers, timeout=8)
                if res.ok:
                    return [res.json()["data"]]
            res = requests.get(f"{API}search/autocomplete/{requests.utils.quote(query)}",
                               headers=self.headers, timeout=8)
            res.raise_for_status()
            return res.json()["data"]

        def done(games: Optional[list[dict]], error: Optional[Exception]) -> None:
            if error:
                if self.steam_id:
                    self.show_covers([])     # Steam's own cover is still there
                else:
                    self.show_message(_("Could not search SteamGridDB: {}").format(error))
                return
            self.games = games or []
            labels = []
            for game in self.games:
                year = GLib.DateTime.new_from_unix_utc(game["release_date"]).get_year() \
                    if game.get("release_date") else None
                labels.append(f"{game['name']} ({year})" if year else game["name"])
            self.matches.set_model(Gtk.StringList.new(labels))
            self.matches.set_sensitive(len(self.games) > 1)
            if not self.games:
                self.show_message(_("No games found. Try another name."))
            else:
                self.matches.set_selected(0)
                self.load_covers()

        run_async(work, done)

    def load_covers(self) -> None:
        index = self.matches.get_selected()
        if index == Gtk.INVALID_LIST_POSITION or index >= len(self.games):
            return
        game_id = self.games[index]["id"]
        self.generation += 1
        generation = self.generation
        self.show_loading(_("Loading covers…"))
        animated = shared.schema.get_boolean("sgdb-animated")

        def work() -> list[dict]:
            types = "static,animated" if animated else "static"
            res = requests.get(f"{API}grids/game/{game_id}?dimensions=600x900&types={types}"
                               "&nsfw=false&humor=false", headers=self.headers, timeout=8)
            res.raise_for_status()
            return res.json()["data"]

        def done(grids: Optional[list[dict]], error: Optional[Exception]) -> None:
            if generation != self.generation:
                return
            if error:
                self.show_message(_("Could not load covers: {}").format(error))
                return
            self.show_covers(grids or [])

        run_async(work, done)

    # Showing ----------------------------------------------------------------

    def show_covers(self, grids: list[dict]) -> None:
        while child := self.grid.get_first_child():
            self.grid.remove(child)
        options = []
        if self.steam_id:
            options.append({"thumb": STEAM_COVER_SMALL.format(self.steam_id),
                            "url": STEAM_COVER.format(self.steam_id),
                            "fallback": STEAM_COVER_SMALL.format(self.steam_id),
                            "label": "Steam", "tag": _("Official")})
        for grid in grids:
            options.append({"thumb": grid.get("thumb") or grid["url"], "url": grid["url"],
                            "label": grid.get("author", {}).get("name", "") or "SteamGridDB"})
        if not options:
            self.show_message(_("No Covers"), _("This game has no 600×900 covers on SteamGridDB."))
            return
        self.stack.set_visible_child_name("covers")
        for option in options:
            tile = CoverTile(option)
            self.grid.append(tile)
            self.load_thumb(tile, self.generation)

    def load_thumb(self, tile: CoverTile, generation: int) -> None:
        def work() -> Gdk.Texture:
            res = requests.get(tile.option["thumb"], timeout=10)
            res.raise_for_status()
            return Gdk.Texture.new_from_bytes(GLib.Bytes.new(res.content))

        def done(texture: Optional[Gdk.Texture], error: Optional[Exception]) -> None:
            if generation != self.generation:
                return
            if texture is not None:
                tile.show_image(texture)
                return
            # A cover that can't be seen can't be chosen: leave it out
            logging.debug("Cover thumbnail failed: %s", error)
            if tile.get_parent() is self.grid:
                self.grid.remove(tile)
            if self.grid.get_first_child() is None:
                self.show_message(_("No Covers"), _("None of the covers of this game could be loaded."))

        run_async(work, done)

    # Choosing ---------------------------------------------------------------

    def choose(self, _box: Gtk.FlowBox, tile: CoverTile) -> None:
        option = tile.option
        tile.set_busy(True)
        self.grid.set_sensitive(False)

        def work() -> str:
            res = requests.get(option["url"], timeout=20)
            if not res.ok and option.get("fallback"):
                res = requests.get(option["fallback"], timeout=20)
            res.raise_for_status()
            suffix = "." + option["url"].rsplit(".", 1)[-1].split("?")[0][:4]
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as file:
                file.write(res.content)
                return file.name

        def done(path: Optional[str], error: Optional[Exception]) -> None:
            tile.set_busy(False)
            self.grid.set_sensitive(True)
            if error or not path:
                self.toasts.add_toast(Adw.Toast(title=_("Could not download the cover: {}").format(error),
                                                use_markup=False))
                return
            self.on_chosen(path)
            self.close()

        run_async(work, done)
