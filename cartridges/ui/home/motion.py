# motion.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Animation helpers shared by the library widgets."""

from typing import Callable, Optional

from gi.repository import Adw, Gsk, Gtk

EASE = Adw.Easing.EASE_OUT_CUBIC


def animate(widget: Gtk.Widget, start: float, end: float, ms: int,
            step: Callable[[float], None], done: Optional[Callable[[], None]] = None) -> Adw.Animation:
    """Play an eased animation from start to end, calling step on every frame."""
    animation = Adw.TimedAnimation.new(widget, start, end, ms, Adw.CallbackAnimationTarget.new(step))
    animation.set_easing(EASE)
    if done:
        animation.connect("done", lambda *_: done())
    animation.play()
    return animation


def renderer_of(widget: Gtk.Widget) -> Optional[Gsk.Renderer]:
    native = widget.get_native()
    return native.get_renderer() if native is not None else None
