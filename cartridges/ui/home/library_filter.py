# library_filter.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""What part of the library is shown, as one button: "All Games", "Local Cloud",
"This PC · Steam"… Its menu picks where games are played and where they
came from, with how many games each has."""

from typing import Callable, Optional

from gi.repository import Gtk

from cartridges import providers
from cartridges.importer.registry import source_name
from cartridges.providers import ALL

# Sources that ship their own symbolic icon
SOURCE_ICONS = {"bottles", "flatpak", "heroic", "itch", "legendary", "lutris", "retroarch", "steam"}


def source_icon(source: str) -> str:
    base = source.split("_")[0]
    if base in SOURCE_ICONS:
        return f"{base}-source-symbolic"
    return {"geforcenow": "weather-overcast-symbolic", "homelab": "network-server-symbolic",
            "desktop": "computer-symbolic"}.get(base, "applications-games-symbolic")


class LibraryFilter(Gtk.MenuButton):
    """`on_provider(provider_id)` and `on_source(source_id)` report picks;
    "all" means no filter."""

    __gtype_name__ = "CartuchosLibraryFilter"

    def __init__(self, on_provider: Callable[[str], None], on_source: Callable[[str], None]) -> None:
        super().__init__(css_classes=["flat", "home-filter"], tooltip_text=_("Filter the Library"),
                         visible=False)
        self.on_provider = on_provider
        self.on_source = on_source
        self.shown: Optional[tuple] = None

        self.icon = Gtk.Image()
        self.label = Gtk.Label()
        button = Gtk.Box(spacing=8)
        button.append(self.icon)
        button.append(self.label)
        button.append(Gtk.Image(icon_name="pan-down-symbolic", css_classes=["dim-label"]))
        self.set_child(button)

        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.set_popover(Gtk.Popover(child=self.content, css_classes=["menu", "home-filter-menu"]))

    def update(self, provider_counts: list[tuple[str, int]], provider: str,
               source_counts: list[tuple[str, int]], source: str) -> None:
        """Counts are of the games on the shelf: per provider, and per source
        within the chosen provider."""
        state = (tuple(provider_counts), provider, tuple(source_counts), source)
        if state == self.shown:
            return
        self.shown = state

        if provider == ALL:
            icon, label = "applications-games-symbolic", _("All Games")
        else:
            icon, label = providers.get(provider).icon_name, providers.get(provider).name
        if source != ALL:
            icon = source_icon(source)
            # Where games are played · where they came from, e.g. "This PC · Steam"
            label = f"{label} · {source_name(source)}" if provider != ALL else source_name(source)
        self.icon.set_from_icon_name(icon)
        self.label.set_label(label)

        while (child := self.content.get_first_child()) is not None:
            self.content.remove(child)
        if len(provider_counts) > 1:
            rows = [(ALL, "applications-games-symbolic", _("All Games"), sum(n for _p, n in provider_counts))]
            rows += [(pid, providers.get(pid).icon_name, providers.get(pid).name, count)
                     for pid, count in provider_counts]
            self._section(_("Plays On"), rows, provider, self._provider_picked)
        # Sources narrow a provider down; with every provider shown they
        # would repeat them (Local Cloud, GeForce NOW…)
        if (provider != ALL or len(provider_counts) < 2) and (len(source_counts) > 1 or source != ALL):
            rows = [(ALL, "view-grid-symbolic", _("All Sources"), sum(n for _s, n in source_counts))]
            rows += [(sid, source_icon(sid), source_name(sid), count) for sid, count in source_counts]
            self._section(_("Source"), rows, source, self._source_picked)
        self.set_visible(self.content.get_first_child() is not None)

    def _section(self, title: str, rows: list[tuple[str, str, str, int]], current: str,
                 picked: Callable[[str], None]) -> None:
        self.content.append(Gtk.Label(label=title, xalign=0, css_classes=["heading", "home-filter-title"]))
        box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["home-filter-list"])
        for item_id, icon, name, count in rows:
            row = Gtk.Box(spacing=10)
            row.append(Gtk.Image(icon_name=icon))
            row.append(Gtk.Label(label=name, xalign=0, hexpand=True))
            row.append(Gtk.Label(label=str(count), css_classes=["dim-label", "numeric"]))
            row.append(Gtk.Image(icon_name="object-select-symbolic", opacity=1 if item_id == current else 0))
            list_row = Gtk.ListBoxRow(child=row)
            list_row.item_id = item_id   # type: ignore[attr-defined]
            box.append(list_row)
        box.connect("row-activated", lambda _box, row: picked(row.item_id))
        self.content.append(box)

    def _provider_picked(self, provider: str) -> None:
        self.popdown()
        self.on_provider(provider)

    def _source_picked(self, source: str) -> None:
        self.popdown()
        self.on_source(source)
