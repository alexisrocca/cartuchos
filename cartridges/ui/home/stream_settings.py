# stream_settings.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""How one Home Lab game streams, edited in place and saved on each change."""

from typing import Callable, Optional

from gi.repository import Adw, GObject, Gtk

from cartridges.game import Game
from cartridges.homelab.settings import (AUDIO_CONFIGS, BITRATE_RANGE, CODECS, DISPLAY_MODES, FPS_RANGE,
                                         RESOLUTIONS, game_video)


class StreamSettingsGroup(Adw.PreferencesGroup):
    __gtype_name__ = "CartuchosStreamSettingsGroup"

    def __init__(self, on_changed: Callable[[Game], None]) -> None:
        super().__init__(title=_("Streaming"))
        self.on_changed = on_changed
        self.game: Optional[Game] = None
        self.loading = False
        self.resolution = Adw.ComboRow(title=_("Resolution"), model=Gtk.StringList.new(list(RESOLUTIONS)))
        self.codec = Adw.ComboRow(title=_("Video codec"), model=Gtk.StringList.new(list(CODECS)))
        self.fps_auto = Adw.SwitchRow(title=_("Match the display"),
                                      subtitle=_("Frames per second = refresh rate of the screen"))
        self.fps = Adw.SpinRow.new_with_range(*FPS_RANGE, 1)
        self.fps.set_title(_("Frames per second"))
        self.fps_auto.bind_property("active", self.fps, "sensitive",
                                    GObject.BindingFlags.SYNC_CREATE | GObject.BindingFlags.INVERT_BOOLEAN)
        self.bitrate = Adw.SpinRow.new_with_range(*BITRATE_RANGE, 1000)
        self.bitrate.set_title(_("Bitrate (kbps)"))
        self.vsync = Adw.SwitchRow(title=_("V-Sync"), subtitle=_("No tearing; adds a little latency"))
        self.frame_pacing = Adw.SwitchRow(title=_("Frame pacing"),
                                          subtitle=_("Evenly spaced frames; needs V-Sync"))
        self.vsync.bind_property("active", self.frame_pacing, "sensitive", GObject.BindingFlags.SYNC_CREATE)
        self.window_mode = Adw.ComboRow(title=_("Window"), model=Gtk.StringList.new(
            [_("Borderless"), _("Fullscreen"), _("Windowed")]))
        self.audio = Adw.ComboRow(title=_("Audio"), model=Gtk.StringList.new(
            [_("Client default"), _("Stereo"), _("5.1 surround"), _("7.1 surround")]))
        self.mouse = Adw.SwitchRow(title=_("Relative mouse"))
        self.app_row = Adw.ActionRow(title=_("Wolf app"), subtitle_selectable=True)
        for row in (self.resolution, self.codec, self.fps_auto, self.fps, self.bitrate, self.vsync,
                    self.frame_pacing, self.window_mode, self.audio, self.mouse, self.app_row):
            self.add(row)
        for row in (self.resolution, self.codec, self.window_mode, self.audio):
            row.connect("notify::selected", self._changed)
        for row in (self.fps, self.bitrate):
            row.connect("notify::value", self._changed)
        for row in (self.mouse, self.fps_auto, self.vsync, self.frame_pacing):
            row.connect("notify::active", self._changed)

    def show_game(self, game: Optional[Game]) -> None:
        self.game = game
        self.set_visible(bool(game and game.streamed))
        if game is None or not game.streamed:
            return
        self.loading = True
        video = game_video(game)
        self.resolution.set_selected(RESOLUTIONS.index(video["resolution"])
                                     if video["resolution"] in RESOLUTIONS else 1)
        self.codec.set_selected(CODECS.index(video["codec"]) if video["codec"] in CODECS else 0)
        self.fps_auto.set_active(video["fps_auto"])
        self.fps.set_value(video["fps"])
        self.bitrate.set_value(video["bitrate"])
        self.window_mode.set_selected(DISPLAY_MODES.index(video["display_mode"]))
        self.audio.set_selected(AUDIO_CONFIGS.index(video["audio"]))
        self.mouse.set_active(game.remote_relative_mouse)
        self.vsync.set_active(game.remote_vsync)
        self.frame_pacing.set_active(game.remote_frame_pacing)
        self.app_row.set_subtitle(game.remote_app)
        self.loading = False

    def _changed(self, *_args: object) -> None:
        if self.loading or (game := self.game) is None:
            return
        game.remote_resolution = RESOLUTIONS[self.resolution.get_selected()]
        game.remote_codec = CODECS[self.codec.get_selected()]
        game.remote_fps = 0 if self.fps_auto.get_active() else round(self.fps.get_value())
        game.remote_bitrate = round(self.bitrate.get_value())
        game.remote_display_mode = DISPLAY_MODES[self.window_mode.get_selected()]
        game.remote_audio = AUDIO_CONFIGS[self.audio.get_selected()]
        game.remote_relative_mouse = self.mouse.get_active()
        game.remote_vsync = self.vsync.get_active()
        game.remote_frame_pacing = self.frame_pacing.get_active()
        game.save()
        self.on_changed(game)
