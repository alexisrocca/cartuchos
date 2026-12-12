# server_status.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Local Cloud in the header: a server icon with a light (green on, amber
changing, grey off) whose menu says the state and turns the server on or
off. Only there when the Local Cloud add-on is: Cartuchos only shows what the
add-on says and asks it to act."""

from typing import Callable

from gi.repository import Adw, Gtk

from cartridges.homelab import agent as states
from cartridges.homelab.agent import HomeLabAgent


def state_text(state: str) -> str:
    return {
        states.ONLINE: _("On"),
        states.OFFLINE: _("Off"),
        states.UNPLUGGED: _("No power"),
        states.BOOTING: _("Starting…"),
        states.WAKING: _("Turning on…"),
        states.POWERING_OFF: _("Turning off…"),
    }.get(state, "…")


def light(state: str) -> str:
    if state == states.ONLINE:
        return "on"
    if state in (states.WAKING, states.BOOTING, states.POWERING_OFF):
        return "waking"
    return "off"


class ServerStatus(Gtk.MenuButton):
    __gtype_name__ = "CartuchosServerStatus"

    def __init__(self, agent: HomeLabAgent, on_toast: Callable[[Adw.Toast], None]) -> None:
        super().__init__(css_classes=["flat", "home-server"])
        self.agent = agent
        self.light = ""

        icon = Gtk.Overlay(child=Gtk.Image(icon_name="network-server-symbolic"))
        self.dot = Gtk.Box(css_classes=["home-server-light"], halign=Gtk.Align.END, valign=Gtk.Align.END)
        icon.add_overlay(self.dot)
        self.set_child(icon)

        menu = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["home-server-menu"])
        menu.append(Gtk.Label(label=_("Local Cloud"), xalign=0, css_classes=["heading"]))
        self.state = Gtk.Label(xalign=0, css_classes=["dim-label"])
        menu.append(self.state)
        self.wake = Gtk.Button(label=_("Turn On"), css_classes=["suggested-action", "pill"], margin_top=8)
        self.wake.connect("clicked", lambda *_: (self.popdown(), agent.wake()))
        menu.append(self.wake)
        self.power_off = Gtk.Button(label=_("Turn Off"), css_classes=["pill"], margin_top=8)
        self.power_off.connect("clicked", lambda *_: self._confirm_power_off())
        menu.append(self.power_off)
        self.set_popover(Gtk.Popover(child=menu))
        self.connect("notify::active", lambda button, _p: button.get_active() and agent.refresh())

        agent.connect("changed", lambda *_: self.update())
        agent.connect("failed", lambda _agent, _operation, message: on_toast(
            Adw.Toast(title=_("Local Cloud: {}").format(message), use_markup=False)))
        self.update()

    def update(self) -> None:
        self.set_visible(self.agent.in_use)
        state = self.agent.state
        text = state_text(state)
        self.state.set_label(text)
        # The variable is the state of the server: on, off, turning on…
        self.set_tooltip_text(_("Local Cloud: {}").format(text))
        if self.light:
            self.dot.remove_css_class(self.light)
        self.light = light(state)
        self.dot.add_css_class(self.light)
        self.wake.set_visible(state in (states.OFFLINE, states.UNPLUGGED))
        self.power_off.set_visible(state == states.ONLINE)

    def _confirm_power_off(self) -> None:
        self.popdown()
        dialog = Adw.AlertDialog.new(_("Turn Off the Local Cloud?"),
                                     _("Games streaming from it will close."))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("off", _("Turn Off"))
        dialog.set_response_appearance("off", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", lambda _d, response: response == "off" and self.agent.power_off())
        dialog.present(self.get_root())
