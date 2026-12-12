# settings.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""How a Local Cloud game streams: the server from the preferences, the video
from the game (or the preferences' defaults)."""

import hashlib
from dataclasses import dataclass
from typing import Any

from cartridges import shared
from cartridges.game import Game

RESOLUTIONS = ("720", "1080", "1440", "4K")
CODECS = ("auto", "H.264", "HEVC", "AV1")
DISPLAY_MODES = ("borderless", "fullscreen", "windowed")
AUDIO_CONFIGS = ("default", "stereo", "5.1-surround", "7.1-surround")
FPS_RANGE = (30, 240)
BITRATE_RANGE = (1000, 150000)
DEFAULT_PORT = 47989


def catalog_key(destination: str, game_id: str) -> str:
    return hashlib.sha256(f"{destination}\0{game_id}".encode()).hexdigest()


def stream_authority(host: str, port: int) -> str:
    authority = f"[{host}]" if ":" in host else host
    return authority if port == DEFAULT_PORT else f"{authority}:{port}"


def game_video(game: Game, screen_fps: int = 60) -> dict[str, Any]:
    """Resolution, codec, FPS and bitrate of a game: its own, or the default
    of the preferences. FPS at 0 means "match the display": Hestia picks it
    from the screen its window opens on, `screen_fps` is only the fallback."""
    schema = shared.schema
    fps = game.remote_fps
    fps_set = type(fps) is int and FPS_RANGE[0] <= fps <= FPS_RANGE[1]
    bitrate = game.remote_bitrate
    vsync = bool(game.remote_vsync)
    return {
        "display_mode": game.remote_display_mode if game.remote_display_mode in DISPLAY_MODES
        else DISPLAY_MODES[0],
        "audio": game.remote_audio if game.remote_audio in AUDIO_CONFIGS else AUDIO_CONFIGS[0],
        "resolution": game.remote_resolution if game.remote_resolution in RESOLUTIONS
        else schema.get_string("remote-resolution"),
        "codec": game.remote_codec if game.remote_codec in CODECS else schema.get_string("remote-codec"),
        "fps": fps if fps_set else min(FPS_RANGE[1], max(FPS_RANGE[0], screen_fps)),
        "fps_auto": not fps_set,
        "vsync": vsync,
        # Moonlight ignores frame pacing without V-Sync
        "frame_pacing": vsync and bool(game.remote_frame_pacing),
        "bitrate": bitrate if type(bitrate) is int and BITRATE_RANGE[0] <= bitrate <= BITRATE_RANGE[1]
        else schema.get_int("remote-bitrate"),
    }


@dataclass(frozen=True)
class Connection:
    """Where Wolf is and how to reach it: from the Local Cloud add-on when it is
    in use, from the preferences otherwise."""

    host: str
    port: int = DEFAULT_PORT
    ssh_host: str = ""
    client: str = ""
    readiness_check: str = ""
    by_agent: bool = False     # said by the Local Cloud add-on

    @classmethod
    def from_preferences(cls) -> "Connection":
        string = shared.schema.get_string
        return cls(host=string("remote-host").strip(), port=shared.schema.get_int("remote-port"),
                   ssh_host=string("remote-ssh-host").strip(), client=string("remote-client").strip(),
                   readiness_check=string("remote-readiness-check").strip())

    @classmethod
    def from_agent(cls, data: dict[str, Any]) -> "Connection":
        fallback = cls.from_preferences()
        return cls(host=data.get("host") or fallback.host,
                   port=int(data.get("wolf_port") or fallback.port),
                   ssh_host=data.get("ssh_host") or fallback.ssh_host,
                   client=data.get("stream_client") or fallback.client,
                   readiness_check=data.get("readiness_check") or fallback.readiness_check,
                   by_agent=True)


@dataclass(frozen=True)
class StreamSettings:
    connection: Connection
    resolution: str
    fps: int
    bitrate: int
    codec: str
    app: str
    title: str
    app_id: str
    selection: str
    relative_mouse: bool
    display_mode: str = "borderless"
    audio: str = "default"
    vsync: bool = True
    frame_pacing: bool = True
    fps_from_display: bool = False
    catalog_id: str = ""
    catalog_game_id: str = ""

    @classmethod
    def from_game(cls, game: Game, connection: Connection, screen_fps: int = 60) -> "StreamSettings":
        video = game_video(game, screen_fps)
        return cls(
            connection=connection,
            resolution=video["resolution"], fps=video["fps"], bitrate=video["bitrate"],
            codec=video["codec"], display_mode=video["display_mode"], audio=video["audio"],
            vsync=video["vsync"], frame_pacing=video["frame_pacing"],
            fps_from_display=video["fps_auto"],
            app=game.remote_app, title=game.name, app_id=f"{shared.APP_ID}.Game",
            selection=game.remote_selection, relative_mouse=game.remote_relative_mouse,
            catalog_id=game.remote_catalog_id, catalog_game_id=game.remote_catalog_game_id,
        )
