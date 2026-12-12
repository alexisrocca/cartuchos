# backdrop.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The selected cover, enlarged and blurred, behind the library."""

from typing import Optional

from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk

from cartridges.ui.home.cartridge_render import cover_rect, point, rect, rgba, stops
from cartridges.ui.home.motion import animate, renderer_of


class Backdrop(Gtk.Widget):
    """The selected cover, enlarged and blurred, with a crossfade.

    The blur is computed once per cover, small, and kept: re-blurring the
    whole window on every frame made the carousel stutter."""
    __gtype_name__ = "CartuchosBackdrop"

    SIZE = (320, 200)      # resolución del fondo desenfocado (se estira; es borroso igual)

    def __init__(self) -> None:
        super().__init__()
        self.current: Optional[Gdk.Texture] = None
        self.previous: Optional[Gdk.Texture] = None
        self.blurred: dict = {}
        self.waiting: set = set()
        self.mix = 1.0
        self.animation = None
        self.set_hexpand(True)
        self.set_vexpand(True)

    def set_texture(self, texture: Optional[Gdk.Texture]) -> None:
        if texture is self.current:
            return
        self.previous, self.current = self.current, texture
        if self.animation:
            self.animation.skip()
        self.mix = 0.0
        self.animation = animate(self, 0, 1, 650, self._step)

    def _step(self, value: float) -> None:
        self.mix = value
        self.queue_draw()

    def _blur(self, texture: Optional[Gdk.Texture]) -> Optional[Gdk.Texture]:
        """The blurred cover; if missing, it is rendered right after this frame."""
        if texture is None:
            return None
        cached = self.blurred.get(texture)
        if cached is None and texture not in self.waiting:
            self.waiting.add(texture)
            GLib.idle_add(self._render_blur, texture)
        return cached

    def _render_blur(self, texture: Gdk.Texture) -> bool:
        self.waiting.discard(texture)
        if self._make_blur(texture) is not None:
            self.queue_draw()
        return False

    def _make_blur(self, texture: Gdk.Texture) -> Optional[Gdk.Texture]:
        renderer = renderer_of(self)
        if renderer is None:
            return None
        width, height = self.SIZE
        pad = 18
        snap = Gtk.Snapshot()
        # Saturación algo más alta y brillo a la mitad.
        matrix = Graphene.Matrix()
        s, b = 1.35, 0.5
        lr, lg, lb = 0.2126 * (1 - s), 0.7152 * (1 - s), 0.0722 * (1 - s)
        matrix.init_from_float([(lr + s) * b, lr * b, lr * b, 0,
                                lg * b, (lg + s) * b, lg * b, 0,
                                lb * b, lb * b, (lb + s) * b, 0,
                                0, 0, 0, 1])
        offset = Graphene.Vec4()
        offset.init(0, 0, 0, 0)
        snap.push_color_matrix(matrix, offset)
        snap.push_blur(11)
        snap.append_scaled_texture(texture, Gsk.ScalingFilter.LINEAR,
                                   cover_rect(texture, -pad, -pad, width + 2 * pad, height + 2 * pad))
        snap.pop()
        snap.pop()
        node = snap.to_node()
        if node is None:
            return None
        result = renderer.render_texture(node, rect(0, 0, width, height))
        if len(self.blurred) > 32:
            self.blurred.pop(next(iter(self.blurred)))
        self.blurred[texture] = result
        return result

    def _layer(self, snapshot: Gtk.Snapshot, texture: Optional[Gdk.Texture], width: float, height: float) -> None:
        blurred = self._blur(texture)
        if blurred is not None:
            snapshot.append_scaled_texture(blurred, Gsk.ScalingFilter.LINEAR,
                                           cover_rect(blurred, 0, 0, width, height))

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        width, height = self.get_width(), self.get_height()
        area = rect(0, 0, width, height)
        snapshot.append_color(rgba(.043, .051, .071), area)
        if self.previous is not None and self.mix < 1:
            self._layer(snapshot, self.previous, width, height)
        snapshot.push_opacity(self.mix)
        self._layer(snapshot, self.current, width, height)
        snapshot.pop()
        # Viñeta y oscurecido abajo, para que se lean el texto y el estante.
        center = point(width / 2, height * .38)
        snapshot.append_radial_gradient(area, center, width * .75, height * .85, 0, 1,
                                        stops((0.35, rgba(0, 0, 0, 0)), (1, rgba(.02, .027, .047, .8))))
        snapshot.append_linear_gradient(area, point(0, height * .62), point(0, height),
                                        stops((0, rgba(0, 0, 0, 0)), (1, rgba(.02, .027, .047, .85))))
