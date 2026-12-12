# providers_page.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Preferences of where games play besides this PC: the Local Cloud (your own
server) and GeForce NOW (NVIDIA's cloud)."""

from sys import platform

from gi.repository import Adw, Gio, Gtk

from cartridges import shared
from cartridges.homelab.agent import HomeLabAgent
from cartridges.homelab.settings import BITRATE_RANGE, CODECS, RESOLUTIONS
from cartridges.providers import GEFORCENOW, HOMELAB, get

BIND = Gio.SettingsBindFlags.DEFAULT


class ProvidersPage(Adw.PreferencesPage):
    __gtype_name__ = "CartuchosProvidersPage"

    def __init__(self, agent: HomeLabAgent) -> None:
        super().__init__(name="providers", title=_("Providers"), icon_name="network-server-symbolic")
        self.agent = agent
        self.add(self._home_lab())
        self.add(self._stream_defaults())
        if platform.startswith("linux"):
            self.add(self._geforce_now())
        handler = agent.connect("changed", lambda *_: self._agent_changed())
        self.connect("destroy", lambda *_: agent.disconnect(handler))
        self._agent_changed()

    # -- Local Cloud --
    def _home_lab(self) -> Adw.PreferencesGroup:
        provider = get(HOMELAB)
        group = Adw.PreferencesGroup(title=provider.name, description=provider.description)

        self.use_agent = Adw.SwitchRow(title=_("Use the Local Cloud Add-on"))
        self.use_agent.add_prefix(Gtk.Image.new_from_icon_name("system-shutdown-symbolic"))
        shared.schema.bind("homelab-agent", self.use_agent, "active", BIND)
        group.add(self.use_agent)

        # When the server turns on: as Cartuchos opens, or with the first game
        self.wake_on_start = Adw.SwitchRow(title=_("Turn On When Cartuchos Opens"))
        self.wake_on_start.add_prefix(Gtk.Image.new_from_icon_name("media-playback-start-symbolic"))
        shared.schema.bind("homelab-wake-on-start", self.wake_on_start, "active", BIND)
        self.wake_on_start.connect("notify::active", lambda *_: self._agent_changed())
        group.add(self.wake_on_start)

        self.manual = Adw.ExpanderRow(title=_("Server"),
                                      subtitle=_("Where Wolf is, when the add-on doesn't say it"))
        self.manual.add_prefix(Gtk.Image.new_from_icon_name(provider.icon_name))
        for key, title in (("remote-host", _("Address")),
                           ("remote-ssh-host", _("SSH Destination")),
                           ("remote-client", _("Streaming Client")),
                           ("remote-readiness-check", _("Readiness Check"))):
            row = Adw.EntryRow(title=title)
            shared.schema.bind(key, row, "text", BIND)
            self.manual.add_row(row)
        port = Adw.SpinRow.new_with_range(1, 65535, 1)
        port.set_title(_("Port"))
        shared.schema.bind("remote-port", port, "value", BIND)
        self.manual.add_row(port)
        group.add(self.manual)

        import_row = Adw.ButtonRow(title=_("Import from Local Cloud"), start_icon_name="list-add-symbolic",
                                   action_name="app.import_homelab")
        group.add(import_row)
        return group

    def _agent_changed(self) -> None:
        agent = self.agent
        if agent.in_use:
            subtitle = _("Turns the server on and says where it is")
        elif agent.enabled:
            subtitle = _("Not installed: games stream to the server set below, which you turn on yourself")
        else:
            subtitle = _("Off: games stream to the server set below, which you turn on yourself")
        self.use_agent.set_subtitle(subtitle)
        # Only the add-on can turn the server on
        self.wake_on_start.set_sensitive(agent.in_use)
        self.wake_on_start.set_subtitle(
            _("Ready by the time you choose a game") if self.wake_on_start.get_active()
            else _("Off: the server turns on when you play one of its games"))
        # What the add-on says wins: the manual settings are only its fallback
        self.manual.set_subtitle(_("Set by the add-on") if agent.in_use
                                 else _("Where Wolf is, when the add-on doesn't say it"))

    # -- stream defaults --
    def _stream_defaults(self) -> Adw.PreferencesGroup:
        group = Adw.PreferencesGroup(title=_("Streaming"),
                                     description=_("Defaults for Local Cloud games; each game can have its own"))
        resolution = Adw.ComboRow(title=_("Resolution"), model=Gtk.StringList.new(list(RESOLUTIONS)))
        self._bind_choice(resolution, "remote-resolution", RESOLUTIONS)
        codec = Adw.ComboRow(title=_("Video codec"), model=Gtk.StringList.new(list(CODECS)))
        self._bind_choice(codec, "remote-codec", CODECS)
        bitrate = Adw.SpinRow.new_with_range(*BITRATE_RANGE, 1000)
        bitrate.set_title(_("Bitrate (kbps)"))
        shared.schema.bind("remote-bitrate", bitrate, "value", BIND)
        for row in (resolution, codec, bitrate):
            group.add(row)
        return group

    @staticmethod
    def _bind_choice(row: Adw.ComboRow, key: str, choices: tuple[str, ...]) -> None:
        current = shared.schema.get_string(key)
        row.set_selected(choices.index(current) if current in choices else 0)
        row.connect("notify::selected",
                    lambda *_: shared.schema.set_string(key, choices[row.get_selected()]))

    # -- GeForce NOW --
    @staticmethod
    def _geforce_now() -> Adw.PreferencesGroup:
        provider = get(GEFORCENOW)
        group = Adw.PreferencesGroup(title=provider.name, description=provider.description)
        expander = Adw.ExpanderRow(title=_("Import the Cloud Library"), show_enable_switch=True,
                                   subtitle=_("Games open directly in the cloud"))
        expander.add_prefix(Gtk.Image.new_from_icon_name(provider.icon_name))
        shared.schema.bind("geforcenow", expander, "enable-expansion", BIND)
        close = Adw.SwitchRow(title=_("Close When the Game Ends"),
                              subtitle=_("Go back to Cartridges after playing"))
        shared.schema.bind("geforcenow-close", close, "active", BIND)
        expander.add_row(close)
        group.add(expander)
        return group
