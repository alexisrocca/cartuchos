# providers.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The badges that say where each game is played."""

from typing import Optional

from gi.repository import Gtk

from cartridges import providers
from cartridges.game import Game


class ProviderBadge(Gtk.Box):
    """A pill with the provider of a game: "Local Cloud", "GeForce NOW"…"""

    __gtype_name__ = "CartuchosProviderBadge"

    def __init__(self, compact: bool = False) -> None:
        super().__init__(spacing=5, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                         css_classes=["provider-badge"])
        self.compact = compact
        self.icon = Gtk.Image(pixel_size=12)
        self.label = Gtk.Label(visible=not compact)
        self.append(self.icon)
        self.append(self.label)
        if compact:
            self.add_css_class("compact")
        self.provider: Optional[str] = None

    def show_game(self, game: Optional[Game], local_too: bool = False) -> None:
        """Badges mark where a game is played; games on this PC go unmarked
        unless `local_too`."""
        provider_id = providers.provider_of(game) if game else None
        if self.provider:
            self.remove_css_class(self.provider)
        self.provider = provider_id
        if provider_id is None or (provider_id == providers.LOCAL and not local_too):
            self.set_visible(False)
            return
        provider = providers.get(provider_id)
        self.add_css_class(provider_id)
        self.icon.set_from_icon_name(provider.icon_name)
        self.label.set_label(provider.name)
        self.set_tooltip_text(f"{provider.name} · {provider.description}")
        self.set_visible(True)
