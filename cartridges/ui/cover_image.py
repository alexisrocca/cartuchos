# cover_image.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""A cover at a fixed size, whatever the size of its image.

Gtk.Picture asks for the size of its image: a 600x900 cover and a 300x450
one would take different room. This one always takes the size it was given
and crops the image to fill it."""

from gi.repository import Gtk


class CoverImage(Gtk.Picture):
    __gtype_name__ = "CartuchosCoverImage"

    def __init__(self, width: int, height: int, **kwargs) -> None:
        super().__init__(content_fit=Gtk.ContentFit.COVER, can_shrink=True,
                         overflow=Gtk.Overflow.HIDDEN, **kwargs)
        self.width = width
        self.height = height

    def do_measure(self, orientation: Gtk.Orientation, _for_size: int) -> tuple[int, int, int, int]:
        size = self.width if orientation == Gtk.Orientation.HORIZONTAL else self.height
        return size, size, -1, -1
