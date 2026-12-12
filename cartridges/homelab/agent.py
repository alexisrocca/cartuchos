# agent.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Local Cloud add-on, seen from Cartuchos.

Power and connection are not Cartuchos' business: the add-on (home-lab-agent,
a D-Bus service of the session) knows whether the server is on, turns it on
and off, and says where Wolf and Hestia are. Cartuchos uses it when it is
installed and the preferences allow it; without it, games stream to the
server set by hand, and Cartuchos can't turn it on.
"""

import logging
from typing import Any, Optional

from gi.repository import Gio, GLib, GObject

from cartridges import shared

BUS_NAME = "io.github.alexisrocca.HomeLab"
OBJECT_PATH = "/io/github/alexisrocca/HomeLab"
INTERFACE = "io.github.alexisrocca.HomeLab1"
TIMEOUT_MS = 5000

# States the add-on reports
ONLINE, OFFLINE, WAKING, BOOTING, UNPLUGGED, POWERING_OFF, UNKNOWN = (
    "online", "offline", "waking", "booting", "unplugged", "powering-off", "unknown")


class HomeLabAgent(GObject.Object):
    """`available` once the add-on answered; "changed" whenever its state,
    its connection or its availability change."""

    __gtype_name__ = "CartuchosHomeLabAgent"

    def __init__(self) -> None:
        super().__init__()
        self.proxy: Optional[Gio.DBusProxy] = None
        self.available = False
        self.last_error = ""
        self._wake_pending = False
        shared.schema.connect("changed::homelab-agent", lambda *_: self.start())
        self.connect("changed", lambda *_: self._wake_if_pending())

    @GObject.Signal(name="changed")
    def changed(self):  # type: ignore
        """The add-on appeared, went away, or its state changed"""

    @GObject.Signal(name="failed", arg_types=[str, str])
    def failed(self, _operation, _message):  # type: ignore
        """Waking or powering off failed"""

    @property
    def enabled(self) -> bool:
        return shared.schema.get_boolean("homelab-agent")

    @property
    def in_use(self) -> bool:
        return self.enabled and self.available

    # -- connecting --
    def start(self) -> None:
        """Look for the add-on (D-Bus starts it if it is installed)."""
        if not self.enabled:
            self._set_proxy(None)
            return
        if self.proxy is not None:
            return
        Gio.DBusProxy.new_for_bus(Gio.BusType.SESSION, Gio.DBusProxyFlags.NONE, None, BUS_NAME,
                                  OBJECT_PATH, INTERFACE, None, self._proxy_ready)

    def _proxy_ready(self, _source: Any, result: Gio.AsyncResult) -> None:
        try:
            proxy = Gio.DBusProxy.new_for_bus_finish(result)
        except GLib.Error as error:
            logging.info("Local Cloud add-on unavailable: %s", error.message)
            return
        proxy.connect("g-properties-changed", lambda *_: self.emit("changed"))
        proxy.connect("notify::g-name-owner", lambda *_: self._owner_changed())
        proxy.connect("g-signal", self._signal)
        self._set_proxy(proxy)
        # The first call starts the service: it says whether it is installed
        self.refresh()

    def _set_proxy(self, proxy: Optional[Gio.DBusProxy]) -> None:
        self.proxy = proxy
        if proxy is None and self.available:
            self.available = False
            self.emit("changed")

    def _owner_changed(self) -> None:
        available = self.proxy is not None and self.proxy.get_name_owner() is not None
        if available != self.available:
            self.available = available
            self.emit("changed")

    def _signal(self, _proxy: Gio.DBusProxy, _sender: str, signal: str, parameters: GLib.Variant) -> None:
        if signal == "Failed":
            operation, message = parameters.unpack()
            self.last_error = message
            self.emit("failed", operation, message)

    # -- what it says --
    def _property(self, name: str, default: Any) -> Any:
        if self.proxy is None or (value := self.proxy.get_cached_property(name)) is None:
            return default
        return value.unpack()

    @property
    def state(self) -> str:
        return self._property("State", UNKNOWN) if self.in_use else UNKNOWN

    @property
    def online(self) -> bool:
        return self.state == ONLINE

    def connection(self) -> dict[str, Any]:
        """host, wolf_port, wolf_hostname, ssh_host, stream_client, readiness_check"""
        return self._property("Connection", {}) if self.in_use else {}

    # -- asking --
    def _call(self, method: str, parameters: Optional[GLib.Variant] = None) -> None:
        if self.proxy is None:
            return

        def done(proxy: Gio.DBusProxy, result: Gio.AsyncResult) -> None:
            try:
                proxy.call_finish(result)
            except GLib.Error as error:
                if error.matches(Gio.dbus_error_quark(), Gio.DBusError.SERVICE_UNKNOWN):
                    logging.info("Local Cloud add-on not installed")
                    self.available = False
                else:
                    self.last_error = remote_message(error)
                    logging.warning("Local Cloud add-on: %s failed: %s", method, self.last_error)
                    self.emit("failed", method, self.last_error)
                self.emit("changed")
                return
            self._owner_changed()

        self.proxy.call(method, parameters, Gio.DBusCallFlags.NONE, TIMEOUT_MS, None, done)

    def refresh(self) -> None:
        self._call("Refresh")

    def wake(self) -> None:
        self._call("Wake", GLib.Variant("(b)", (False,)))

    def power_off(self) -> None:
        self._call("PowerOff")

    def wake_when_known(self, give_up_seconds: int = 30) -> None:
        """Turn the server on as soon as the add-on says it is off. If it is
        on, starting or turning off, nothing: it was already taken care of."""
        self._wake_pending = True
        GLib.timeout_add_seconds(give_up_seconds, self._give_up_waking)
        self._wake_if_pending()

    def _wake_if_pending(self) -> None:
        if not self._wake_pending or not self.in_use:
            return
        state = self.state
        if state == UNKNOWN:
            return              # not known yet: the next "changed" says
        self._wake_pending = False
        if state in (OFFLINE, UNPLUGGED):
            logging.info("Turning the Local Cloud on as Cartuchos opens")
            self.wake()

    def _give_up_waking(self) -> bool:
        self._wake_pending = False
        return GLib.SOURCE_REMOVE

    def wake_blocking(self) -> None:
        """From a worker thread: ask the add-on to turn the server on.
        Waiting for Wolf is the stream's job."""
        if self.proxy is None:
            raise RuntimeError(_("The Local Cloud add-on is not available."))
        try:
            self.proxy.call_sync("Wake", GLib.Variant("(b)", (False,)), Gio.DBusCallFlags.NONE,
                                 TIMEOUT_MS, None)
        except GLib.Error as error:
            raise RuntimeError(remote_message(error)) from error


def remote_message(error: GLib.Error) -> str:
    """The message of a D-Bus error, without the "GDBus.Error:name:" prefix."""
    Gio.DBusError.strip_remote_error(error)
    return error.message
