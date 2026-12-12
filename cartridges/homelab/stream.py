# stream.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""One Local Cloud launch: wait for Wolf (asking the add-on to turn the server
on if needed), then run Hestia and follow it until the first frame.

Runs in a worker thread and reports stages through `emit(stage)`; it touches
nothing of the interface. Every child process takes an argv list.
"""

import os
import re
import subprocess
import tempfile
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Callable, Optional
from urllib.parse import urlunsplit
from urllib.request import urlopen

from cartridges import shared
from cartridges.homelab.host import host_argv
from cartridges.homelab.settings import StreamSettings, catalog_key, stream_authority

# Hestia's log lines and the stage each one starts
STAGE_MESSAGES = {
    "Preparing session": "prepare",
    "Starting RTSP handshake": "connect",
    "Waiting for game window before showing stream": "wait-game",
    "Steam is processing the game shaders": "shaders",
    "Launcher sign-in required": "sign-in",
}
SELECTION = re.compile(r"steam:[0-9]+")
CATALOG_GAME_ID = re.compile(r"[a-zA-Z0-9._:-]{1,128}")
HOST = re.compile(r"[\w.:-]+")
BOOT_SECONDS = 240
FIRST_FRAME_SECONDS = 180


class RemoteStream:
    def __init__(self, settings: StreamSettings, wake: Optional[Callable[[], None]] = None) -> None:
        """`wake` asks the Local Cloud add-on to turn the server on; without it
        an offline server is an error."""
        self.settings = settings
        self.wake = wake
        self.cancelled = Event()

    def cancel(self) -> None:
        self.cancelled.set()

    def ready(self) -> bool:
        """Whether Wolf answers (and can start a session)."""
        connection = self.settings.connection
        authority = f"[{connection.host}]" if ":" in connection.host else connection.host
        url = urlunsplit(("http", f"{authority}:{connection.port}", "/serverinfo", "", ""))
        try:
            with urlopen(url, timeout=2) as response:  # noqa: S310 (http only, host validated)
                return b"<currentgame>" in response.read(131072)
        except OSError:
            return False

    def check(self) -> None:
        config = self.settings
        connection = config.connection
        if not connection.host or not connection.client:
            raise RuntimeError(_("Set up the Local Cloud in Preferences → Providers, or install the Local Cloud add-on."))
        if not HOST.fullmatch(connection.host):
            raise RuntimeError(_("Enter a hostname or IP address without a URL or port."))
        if config.selection and not SELECTION.fullmatch(config.selection):
            raise RuntimeError(_("The Steam game must be a number."))
        if config.catalog_game_id and (
            not CATALOG_GAME_ID.fullmatch(config.catalog_game_id)
            or config.catalog_id != catalog_key(connection.ssh_host, config.catalog_game_id)
        ):
            raise RuntimeError(_("Import the game again from the configured Local Cloud."))

    def run(self, emit: Callable[[str], None]) -> None:
        self.check()
        self.wait_for_host(emit)
        if not self.cancelled.is_set():
            self.stream(emit)

    def wait_for_host(self, emit: Callable[[str], None]) -> None:
        if self.ready() or self.cancelled.is_set():
            return
        if self.wake is None:
            raise RuntimeError(_("The Local Cloud is off. Turn it on, or install the Local Cloud add-on "
                                 "so Cartuchos can do it."))
        emit("power-on")
        self.wake()
        emit("boot")
        deadline = monotonic() + BOOT_SECONDS
        while not self.cancelled.wait(1):
            if self.ready():
                return
            if monotonic() >= deadline:
                raise RuntimeError(_("The Local Cloud did not become available in time."))

    def command(self, marker: Path) -> tuple[list[str], dict[str, str]]:
        """Hestia's argv and environment for this stream."""
        config = self.settings
        connection = config.connection
        environment = {
            "HESTIA_DIRECT_STREAM": "1", "HESTIA_FORCE_NORMAL": "1",
            "HESTIA_APP_ID": config.app_id, "HESTIA_WINDOW_TITLE": config.title,
            "HESTIA_LOADING_MARKER": str(marker),
        }
        if connection.ssh_host:
            environment["HESTIA_SSH_HOST"] = connection.ssh_host
        # "Match the display": Hestia knows which screen its window opens
        # on (not always Cartuchos' one); --fps is only the fallback
        if config.fps_from_display:
            environment["HESTIA_FPS_FROM_DISPLAY"] = "1"
        # Steam games: the check waits for the game to start in Wolf's
        # session before showing the video
        kind, _sep, steam_id = config.selection.partition(":")
        if kind == "steam" and steam_id.isdigit() and connection.readiness_check:
            environment["HESTIA_GAME_READY_CHECK"] = os.path.expanduser(connection.readiness_check)
            environment["HESTIA_GAME_TARGET"] = steam_id
        args = [
            os.path.expanduser(connection.client), f"--{config.resolution}",
            "--fps", str(config.fps), "--bitrate", str(config.bitrate),
            "--video-codec", config.codec, "--no-hdr", "--display-mode", config.display_mode,
            "--quit-after", "--no-absolute-mouse" if config.relative_mouse else "--absolute-mouse",
            "--vsync" if config.vsync else "--no-vsync",
            "--frame-pacing" if config.frame_pacing else "--no-frame-pacing",
        ]
        if config.audio != "default":
            args.extend(["--audio-config", config.audio])
        args.extend(["stream", stream_authority(connection.host, connection.port), config.app])
        return args, environment

    def stream(self, emit: Callable[[str], None]) -> None:
        runtime = shared.data_dir / "hestia-sessions"
        runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=runtime) as temp:
            marker = Path(temp) / "first-frame"
            args, environment = self.command(marker)
            command, env = host_argv(args, environment)
            emit("prepare")
            self.monitor(command, env, marker, emit)

    def monitor(self, command: list[str], environment: Optional[dict[str, str]], marker: Path,
                emit: Callable[[str], None]) -> None:
        log_path = marker.with_name("hestia.log")
        with log_path.open("w") as writer, log_path.open(errors="replace") as reader:
            with subprocess.Popen(command, env=environment, stdout=writer, stderr=writer) as child:
                deadline = monotonic() + FIRST_FRAME_SECONDS
                last_stage = None
                last_line = ""
                try:
                    while not self.cancelled.wait(0.1):
                        for line in reader:
                            last_line = line.strip() or last_line
                            for message, stage in STAGE_MESSAGES.items():
                                if message in line and stage != last_stage:
                                    emit(stage)
                                    last_stage = stage
                        if marker.is_file():
                            emit("video")
                            child.wait()
                            return
                        if child.poll() is not None or monotonic() >= deadline:
                            raise RuntimeError(last_line or _("The stream did not deliver a video frame."))
                finally:
                    if child.poll() is None:
                        child.terminate()
                        try:
                            child.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            child.kill()
                            child.wait()
