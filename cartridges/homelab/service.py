# service.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""The Local Cloud as the rest of Cartuchos sees it: where Wolf is, and the
launch going on (one at a time), told through signals in the main thread."""

import logging
import subprocess
from threading import Thread
from time import time
from typing import Optional

from gi.repository import GLib, GObject

from cartridges.game import Game
from cartridges.homelab.agent import HomeLabAgent
from cartridges.homelab.settings import Connection, StreamSettings
from cartridges.homelab.stream import RemoteStream


class HomeLab(GObject.Object):
    __gtype_name__ = "CartuchosHomeLab"

    def __init__(self, agent: HomeLabAgent) -> None:
        super().__init__()
        self.agent = agent
        self.stream: Optional[RemoteStream] = None
        self.game: Optional[Game] = None

    @GObject.Signal(name="launch-started", arg_types=[object])
    def launch_started(self, _game):  # type: ignore
        """A Local Cloud game started launching"""

    @GObject.Signal(name="launch-stage", arg_types=[object, str])
    def launch_stage(self, _game, _stage):  # type: ignore
        """The launch reached a stage (see homelab.stages)"""

    @GObject.Signal(name="launch-ended", arg_types=[object, str])
    def launch_ended(self, _game, _error):  # type: ignore
        """The launch ended: with the first frame (empty error) or failing"""

    # -- where --
    def connection(self) -> Connection:
        if self.agent.in_use:
            return Connection.from_agent(self.agent.connection())
        return Connection.from_preferences()

    @property
    def configured(self) -> bool:
        return bool(self.connection().host)

    @property
    def launching(self) -> bool:
        return self.stream is not None

    # -- launching --
    def launch(self, game: Game, screen_fps: int = 60) -> None:
        if self.stream is not None:
            self.emit("launch-ended", game, _("Another Local Cloud launch is in progress."))
            return
        settings = StreamSettings.from_game(game, self.connection(), screen_fps)
        wake = self.agent.wake_blocking if self.agent.in_use else None
        self.stream = stream = RemoteStream(settings, wake)
        self.game = game
        self.emit("launch-started", game)
        Thread(target=self._run, args=(stream, game), daemon=True).start()

    def cancel(self) -> None:
        if self.stream is not None:
            self.stream.cancel()

    def _run(self, stream: RemoteStream, game: Game) -> None:
        error = ""
        reached_video = False

        def emit(stage: str) -> None:
            nonlocal reached_video
            reached_video = reached_video or stage == "video"
            GLib.idle_add(self._stage, stream, game, stage)

        try:
            stream.run(emit)
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            error = str(exc) or type(exc).__name__
        except Exception as exc:  # noqa: BLE001  pylint: disable=broad-exception-caught
            # Never leave the launch screen on "Preparing…" without saying why
            logging.exception("Local Cloud launch of %s failed", game.name)
            error = str(exc) or type(exc).__name__
        if not error and not reached_video and not stream.cancelled.is_set():
            error = _("The connection ended before the game showed up.")
        GLib.idle_add(self._ended, stream, game, error)

    def _stage(self, stream: RemoteStream, game: Game, stage: str) -> bool:
        if stream is self.stream:
            if stage == "video":
                game.last_played = int(time())
                game.save()
                game.update()
            self.emit("launch-stage", game, stage)
        return GLib.SOURCE_REMOVE

    def _ended(self, stream: RemoteStream, game: Game, error: str) -> bool:
        if stream is self.stream:
            self.stream = None
            self.game = None
            self.emit("launch-ended", game, error)
        return GLib.SOURCE_REMOVE
