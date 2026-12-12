# navigation.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Moving through the library without a mouse: keyboard and gamepad.

In the carousel, directions move the selection. Anywhere else (a dialog, the
details panel, the grid) they move the focus, the way GTK does with the keys.
"""

from typing import TYPE_CHECKING

from gi.repository import Gdk, Gtk

from cartridges.ui.home.gamepad import Gamepads

if TYPE_CHECKING:
    from cartridges.ui.home.view import LibraryHome

PAGE = 5  # games that Page Up / Page Down and the shoulder buttons jump

DIRECTIONS = {"up": Gtk.DirectionType.UP, "down": Gtk.DirectionType.DOWN,
              "left": Gtk.DirectionType.LEFT, "right": Gtk.DirectionType.RIGHT}


class Navigation:
    def __init__(self, home: "LibraryHome") -> None:
        self.home = home
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key_pressed)
        home.add_controller(keys)
        self.gamepads = Gamepads(self.gamepad, home.window.is_active)

    def _typing(self) -> bool:
        focus = self.home.window.get_focus()
        return isinstance(focus, (Gtk.Text, Gtk.SpinButton))

    def _in_carousel(self) -> bool:
        home = self.home
        window = home.window
        focus = window.get_focus()
        return (window.get_visible_dialog() is None
                and not (focus and focus.get_ancestor(Gtk.Popover))
                and home.page == "carousel" and not home.launching
                and home.stack.get_visible_child_name() == "carousel"
                and not home.panel.get_reveal_child()
                and not (focus and focus.is_ancestor(home.search_bar)))

    # -- keyboard --
    def _key_pressed(self, _controller: Gtk.EventControllerKey, keyval: int, _code: int,
                     state: Gdk.ModifierType) -> bool:
        home = self.home
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        focus = home.window.get_focus()
        if focus and focus.is_ancestor(home.search_bar):
            if keyval in (Gdk.KEY_Down, Gdk.KEY_Tab):
                home.play.grab_focus()
                return True
            return False   # Escape is the search bar's own
        if self._typing() or (focus and focus.is_ancestor(home.panel)):
            if keyval == Gdk.KEY_Escape:
                home.panel.set_reveal_child(False)
                home.play.grab_focus()
                return True
            return False
        if keyval == Gdk.KEY_Escape:
            return home.back()
        if not self._in_carousel():
            return False
        selection = home.selection
        moves = {Gdk.KEY_Left: -1, Gdk.KEY_KP_Left: -1, Gdk.KEY_Right: 1, Gdk.KEY_KP_Right: 1,
                 Gdk.KEY_Page_Up: -PAGE, Gdk.KEY_KP_Page_Up: -PAGE,
                 Gdk.KEY_Page_Down: PAGE, Gdk.KEY_KP_Page_Down: PAGE}
        if keyval in moves:
            selection.move(moves[keyval])
        elif keyval in (Gdk.KEY_Home, Gdk.KEY_KP_Home):
            selection.go(0)
        elif keyval in (Gdk.KEY_End, Gdk.KEY_KP_End):
            selection.go(len(selection.games) - 1)
        elif keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            home.launch()
        elif keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete) and home.game is not None:
            # Only here, never as an app shortcut: in a text field Delete
            # deletes text, not the game (upstream #337).
            home.actions.remove(home.game)
        else:
            return False
        return True

    # -- gamepad --
    def gamepad(self, action: str) -> None:
        home = self.home
        if self._in_carousel():
            moves = {"left": -1, "right": 1, "page-left": -PAGE, "page-right": PAGE}
            if action in moves:
                home.selection.move(moves[action])
            elif action == "activate":
                home.launch()
            elif action == "details" and home.game is not None:
                home.panel.set_reveal_child(True)
                home.panel.child_focus(Gtk.DirectionType.TAB_FORWARD)
            elif action == "view" and home.selection.games:
                home.show_page("all", focus=True)
            elif action == "back":
                home.back()
            return

        window = home.window
        dialog = window.get_visible_dialog()
        focus = window.get_focus()
        popover = focus.get_ancestor(Gtk.Popover) if focus else None
        if action in DIRECTIONS:
            if not window.child_focus(DIRECTIONS[action]) and dialog is not None:
                dialog.child_focus(Gtk.DirectionType.TAB_FORWARD)
        elif action == "activate":
            if focus is not None:
                focus.activate()
        elif action == "back":
            if popover is not None:
                popover.popdown()
            elif dialog is not None:
                dialog.close()
            else:
                home.back()
        elif action == "view" and dialog is None and home.page == "all":
            home.show_page("carousel")
            home.play.grab_focus()
