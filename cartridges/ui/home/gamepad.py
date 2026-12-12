# gamepad.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Gamepads: move through the library with a controller.

libmanette (in the GNOME runtime) maps most controllers to a standard layout
and reports their buttons with Linux input codes. Holding a direction repeats
it, like a key. Input only counts while Cartridges' window is active, so a
game played in front of it (GeForce NOW, for one) never moves the library.
"""

import logging
from typing import Callable

import gi
from gi.repository import GLib

try:
    gi.require_version("Manette", "0.2")
    from gi.repository import Manette  # type: ignore
except (ValueError, ImportError):
    Manette = None

# Linux input codes (linux/input-event-codes.h)
BUTTONS = {
    304: "activate",      # BTN_SOUTH: A / Cross
    305: "back",          # BTN_EAST: B / Circle
    307: "details",       # BTN_NORTH: Y / Triangle (X on some pads)
    308: "view",          # BTN_WEST: X / Square
    310: "page-left",     # BTN_TL
    311: "page-right",    # BTN_TR
    315: "activate",      # BTN_START
    544: "up",            # BTN_DPAD_UP
    545: "down",
    546: "left",
    547: "right",
}
REPEATING = {"up", "down", "left", "right", "page-left", "page-right"}
STICK = {0: ("left", "right"), 1: ("up", "down")}     # ABS_X, ABS_Y
HAT = {16: ("left", "right"), 17: ("up", "down")}     # ABS_HAT0X, ABS_HAT0Y
PRESS, RELEASE = 0.6, 0.35
FIRST_REPEAT, REPEAT = 350, 110


class Gamepads:
    """Turns every connected controller into actions for `on_action`."""

    def __init__(self, on_action: Callable[[str], None], is_active: Callable[[], bool]) -> None:
        self.on_action = on_action
        self.is_active = is_active
        self.held: dict[tuple, str] = {}   # (device, axis) → direction held
        self.repeat_id = 0
        self.monitor = None
        if Manette is None:
            logging.info("libmanette is not available: no gamepad support")
            return
        self.monitor = Manette.Monitor.new()
        self.monitor.connect("device-connected", lambda _monitor, device: self._add(device))
        iterator = self.monitor.iterate()
        while True:
            found, device = iterator.next()
            if not found:
                break
            self._add(device)

    def _add(self, device) -> None:
        logging.info("Gamepad connected: %s", device.get_name())
        device.connect("button-press-event", self._button_pressed)
        device.connect("button-release-event", self._button_released)
        device.connect("absolute-axis-event", self._axis)
        device.connect("hat-axis-event", self._hat)
        device.connect("disconnected", lambda *_: self._stop())

    # -- events --
    def _button_pressed(self, _device, event) -> None:
        found, button = event.get_button()
        if found and button in BUTTONS:
            self._press(BUTTONS[button])

    def _button_released(self, _device, event) -> None:
        found, button = event.get_button()
        if found and BUTTONS.get(button) in REPEATING:
            self._stop()

    def _axis(self, device, event) -> None:
        found, axis, value = event.get_absolute()
        if found and axis in STICK:
            self._direction(device, axis, value, STICK[axis])

    def _hat(self, device, event) -> None:
        found, axis, value = event.get_hat()
        if found and axis in HAT:
            self._direction(device, axis, float(value), HAT[axis])

    def _direction(self, device, axis: int, value: float, names: tuple[str, str]) -> None:
        key = (device, axis)
        if abs(value) >= PRESS:
            name = names[value > 0]
            if self.held.get(key) != name:
                self.held[key] = name
                self._press(name)
        elif abs(value) <= RELEASE and key in self.held:
            del self.held[key]
            self._stop()

    # -- actions, with repeat while held --
    def _press(self, name: str) -> None:
        self._stop()
        if not self.is_active():
            return
        self.on_action(name)
        if name in REPEATING:
            self.repeat_id = GLib.timeout_add(FIRST_REPEAT, self._first_repeat, name)

    def _first_repeat(self, name: str) -> bool:
        if self._repeat(name):
            self.repeat_id = GLib.timeout_add(REPEAT, self._repeat, name)
        return False

    def _repeat(self, name: str) -> bool:
        if not self.is_active():
            self.repeat_id = 0
            return False
        self.on_action(name)
        return True

    def _stop(self) -> None:
        if self.repeat_id:
            GLib.source_remove(self.repeat_id)
            self.repeat_id = 0
