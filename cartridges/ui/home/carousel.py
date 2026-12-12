# carousel.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The two ways of browsing the selection: the 3D carousel and the shelf."""

import math

from gi.repository import Adw, GLib, Graphene, Gtk

from cartridges.ui.home.cartridge_render import HEIGHT_RATIO, Pose, draw_cartridge, point, rect, rgba, stops
from cartridges.ui.home.motion import animate
from cartridges.ui.home.selection import Selection
from cartridges.ui.home.textures import TEXTURES


class CoverFlow(Gtk.Widget):
    """The 3D carousel. The selected cartridge faces you, slightly turned, and
    follows the pointer; the others turn aside, darken and leave the stage."""
    __gtype_name__ = "CartuchosCoverFlow"

    SPACING = 0.9      # separación entre cartuchos, en anchos de cartucho
    DEPTH = 0.75       # cuánto se alejan los de los costados, en anchos

    def __init__(self, selection: Selection) -> None:
        super().__init__()
        self.selection = selection
        self.parallax = (0.0, 0.0)
        self._parallax_target = (0.0, 0.0)
        self._parallax_tick = 0
        self._parallax_time = 0
        self.hits: list[tuple[int, Graphene.Rect]] = []
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_focusable(False)
        selection.connect("moved", lambda *_: self.queue_draw())

        click = Gtk.GestureClick()
        click.connect("released", self._clicked)
        self.add_controller(click)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._motion)
        motion.connect("leave", lambda *_: self._set_parallax(0, 0))
        self.add_controller(motion)
        scroll = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.BOTH_AXES
                                               | Gtk.EventControllerScrollFlags.DISCRETE)
        scroll.connect("scroll", self._scrolled)
        self.add_controller(scroll)

    def do_measure(self, orientation, _for_size):
        return (200, 300, -1, -1) if orientation == Gtk.Orientation.VERTICAL else (300, 600, -1, -1)

    def _card_width(self) -> float:
        return max(80.0, min(self.get_height() * 0.84 / HEIGHT_RATIO, self.get_width() / 4.2))

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        games = self.selection.games
        if not games:
            return
        width = self._card_width()
        ox, oy = self.get_width() / 2, self.get_height() / 2
        position = self.selection.position
        poses = []
        for index, game in enumerate(games):
            d = index - position
            a = abs(d)
            if a > 2.6:
                continue
            near = min(a, 1.0)
            side = math.copysign(1, d) if d else 0
            px, py = self.parallax
            focus = 1 - near
            poses.append((a, index, game, Pose(
                origin_x=ox, origin_y=oy, width=width, perspective=width * 6,
                x=d * width * self.SPACING, z=-a * width * self.DEPTH,
                # Solo el del centro sigue al mouse.
                rot_y=-side * near * 40 - focus * 12 + focus * px * 22,
                rot_x=focus * 4 - focus * py * 12,
                scale=1 - near * 0.18,
                dim=min(0.96, near * 0.45 + max(0.0, a - 1.6) * 0.55))))
        self.hits = []
        for _a, index, game, pose in sorted(poses, key=lambda item: -item[0]):
            bounds = draw_cartridge(snapshot, pose, TEXTURES.get(game), game.name,
                                    self, self.get_scale_factor() * 1.25)
            self.hits.append((index, bounds))

    def _clicked(self, _gesture, _n, x: float, y: float) -> None:
        for index, bounds in reversed(self.hits):   # el de adelante primero
            if bounds.contains_point(point(x, y)):
                if index == self.selection.index:
                    self.selection.emit("activated")
                else:
                    self.selection.go(index)
                return

    def _motion(self, _controller, x: float, y: float) -> None:
        self._set_parallax(x / max(1, self.get_width()) - .5, y / max(1, self.get_height()) - .5)

    def _set_parallax(self, x: float, y: float) -> None:
        """Sets where the focused card should lean; it gets there smoothly
        (leaving the area used to snap it straight back)."""
        self._parallax_target = (x, y)
        if not self._parallax_tick:
            self._parallax_time = 0
            self._parallax_tick = self.add_tick_callback(self._ease_parallax)

    def _ease_parallax(self, _widget, clock) -> bool:
        now = clock.get_frame_time()
        dt = (now - self._parallax_time) / 1e6 if self._parallax_time else 1 / 60
        self._parallax_time = now
        keep = math.exp(-min(dt, 0.1) / 0.09)      # ~90 ms de constante de tiempo
        (x, y), (tx, ty) = self.parallax, self._parallax_target
        x, y = tx + (x - tx) * keep, ty + (y - ty) * keep
        done = abs(x - tx) < 1e-3 and abs(y - ty) < 1e-3
        self.parallax = (tx, ty) if done else (x, y)
        self.queue_draw()
        if done:
            self._parallax_tick = 0
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def _scrolled(self, _controller, dx: float, dy: float) -> bool:
        step = dy or dx
        if step:
            self.selection.go(self.selection.index + (1 if step > 0 else -1))
        return True


class Shelf(Gtk.Widget):
    """A row of small cartridges facing you, to jump to any game. The selected
    one comes forward and straightens."""
    __gtype_name__ = "CartuchosShelf"

    CART = 46

    def __init__(self, selection: Selection) -> None:
        super().__init__()
        self.selection = selection
        self.hits: list[tuple[int, Graphene.Rect]] = []
        self.hover = -1
        self.raise_by: dict[int, float] = {}
        self.animations: dict[int, Adw.Animation] = {}
        self.set_hexpand(True)
        selection.connect("selected", lambda *_: self._retarget())
        selection.connect("games-changed", lambda *_: self._reset())
        selection.connect("moved", lambda *_: self.queue_draw())
        click = Gtk.GestureClick()
        click.connect("released", self._clicked)
        self.add_controller(click)
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._motion)
        motion.connect("leave", lambda *_: self._set_hover(-1))
        self.add_controller(motion)

    def do_measure(self, orientation, _for_size):
        if orientation == Gtk.Orientation.VERTICAL:
            size = int(self.CART * HEIGHT_RATIO + 44)
            return (size, size, -1, -1)
        count = max(1, len(self.selection.games))
        size = count * (self.CART + 20)
        return (min(size, 200), min(size, 900), -1, -1)

    def _target(self, index: int) -> float:
        if index == self.selection.index:
            return 1.0
        return 0.35 if index == self.hover else 0.0

    def _reset(self) -> None:
        self.raise_by = {index: self._target(index) for index in range(len(self.selection.games))}
        self.queue_resize()

    def _retarget(self) -> None:
        for index in range(len(self.selection.games)):
            target = self._target(index)
            start = self.raise_by.get(index, 0.0)
            if abs(start - target) < 1e-3:
                continue
            if index in self.animations:
                self.animations[index].pause()

            def step(value, index=index):
                self.raise_by[index] = value
                self.queue_draw()
            self.animations[index] = animate(self, start, target, 320, step)

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        games = self.selection.games
        if not games:
            return
        gap = 20
        step = self.CART + gap
        width = self.get_width()
        total = len(games) * self.CART + (len(games) - 1) * gap
        if total <= width:
            x0 = (width - total) / 2
        else:
            # Más juegos que lugar: el estante corre para que el elegido
            # quede en el centro, siguiendo al carrusel.
            x0 = width / 2 - self.selection.position * step - self.CART / 2
            total = width
        base_y = self.get_height() - 18
        height = self.CART * HEIGHT_RATIO
        # Brillo suave en el piso.
        floor_x = x0 if total < width else 0
        floor = rect(floor_x - 40, base_y - 6, total + 80, 26)
        snapshot.append_radial_gradient(floor, point(floor_x + total / 2, base_y + 6), total / 2 + 40, 13, 0, 1,
                                        stops((0, rgba(1, 1, 1, .08)), (1, rgba(1, 1, 1, 0))))
        self.hits = []
        for index, game in enumerate(games):
            lift = self.raise_by.get(index, 0.0)
            cx = x0 + index * step + self.CART / 2
            if cx < -self.CART or cx > width + self.CART:
                continue
            pose = Pose(origin_x=cx, origin_y=base_y - height / 2, width=self.CART, perspective=420,
                        y=-lift * 10, z=lift * 14, rot_y=-12 + lift * 6, rot_x=10 - lift * 4,
                        scale=1 + lift * 0.14, dim=0.4 * (1 - lift))
            self.hits.append((index, draw_cartridge(snapshot, pose, TEXTURES.get(game), game.name,
                                    self, self.get_scale_factor() * 1.25)))

    def _index_at(self, x: float, y: float) -> int:
        for index, bounds in self.hits:
            if bounds.contains_point(point(x, y)):
                return index
        return -1

    def _clicked(self, _gesture, _n, x: float, y: float) -> None:
        index = self._index_at(x, y)
        if index >= 0:
            self.selection.go(index)

    def _motion(self, _controller, x: float, y: float) -> None:
        self._set_hover(self._index_at(x, y))

    def _set_hover(self, index: int) -> None:
        if index != self.hover:
            self.hover = index
            self._retarget()
