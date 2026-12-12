# launcher.py
#
# Copyright 2022-2024 kramo
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Starting games: the command a game needs, and running it on the host.

Nothing here knows about windows or dialogs. The decision that needs the user
(GeForce NOW is open and has to restart) is returned as a `LaunchPlan`; the
interface asks, then runs the plan's command.
"""

import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from shlex import quote
from typing import Callable, Mapping, Optional

from cartridges import geforce_now, shared
from cartridges.game import Game

# Variables that describe the sandbox or the session, not the game: never
# forwarded to the host.
SANDBOX_PREFIXES = ("FLATPAK_", "XDG_", "GI_", "GIO_", "GST_", "GTK_", "GDK_", "PYTHON", "LD_",
                    "DBUS_", "G_", "WAYLAND_", "PULSE_", "PIPEWIRE_", "SSH_", "GPG_", "BROADWAY_")
SANDBOX_NAMES = {"PATH", "HOME", "PWD", "OLDPWD", "SHLVL", "_", "container", "DISPLAY", "XAUTHORITY",
                 "HOSTNAME", "USER", "LOGNAME", "SHELL", "TERM", "LANG", "LANGUAGE", "TZ", "TMPDIR",
                 "MAIL", "COLORTERM"}


def in_flatpak() -> bool:
    return os.getenv("FLATPAK_ID") == shared.APP_ID


def forwardable_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """The variables a caller set for the game (`FOO=1 cartridges --launch
    id`), without those of the sandbox or the session."""
    return {
        name: value
        for name, value in environ.items()
        if name not in SANDBOX_NAMES and not name.startswith(SANDBOX_PREFIXES) and "=" not in name
    }


def host_command(command: str, env: Optional[Mapping[str, str]] = None) -> str:
    """The shell command line that runs `command` on the host."""
    if in_flatpak():
        env_args = "".join(f" --env={quote(f'{name}={value}')}" for name, value in (env or {}).items())
        return f"flatpak-spawn --host{env_args} /bin/sh -c {quote(command)}"
    return command


def run_on_host(command: str, env: Optional[Mapping[str, str]] = None) -> None:
    """Start a command detached from Cartridges, outside the sandbox if any."""
    logging.info("Launching `%s`", command)
    if sys.platform == "win32":
        # /s: cmd strips exactly the outer quotes, so commands that start with
        # a quoted path ("C:\Games\a b.exe" -arg) reach it unchanged.
        subprocess.Popen(  # pylint: disable=consider-using-with
            f'cmd.exe /d /s /c "{command}"',
            cwd=shared.home,
            env={**os.environ, **(env or {})},
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,  # type: ignore[attr-defined]
        )
        return
    full_env = {**os.environ, **(env or {})} if env and not in_flatpak() else None
    subprocess.Popen(  # pylint: disable=consider-using-with
        host_command(command, env),
        cwd=shared.home,
        shell=True,
        start_new_session=True,
        env=full_env,
    )


@dataclass(frozen=True)
class LaunchPlan:
    """How to start a game. With `confirm`, the user has to agree first."""

    command: str
    confirm: Optional[str] = None  # what needs confirming: "restart-geforce-now"


class Launcher:
    """Decides how each game starts; `runner` actually starts it."""

    def __init__(self, runner: Callable[[str], None] = run_on_host,
                 is_geforce_now_running: Callable[[], bool] = geforce_now.is_running) -> None:
        self.runner = runner
        self.is_geforce_now_running = is_geforce_now_running

    def command_for(self, game: Game) -> str:
        if game.base_source == "geforcenow" and shared.schema.get_boolean("geforcenow-close"):
            return geforce_now.session_command(game.executable)
        return game.executable

    def plan(self, game: Game) -> LaunchPlan:
        """GeForce NOW only opens a game when it starts: if it is open, it has
        to restart, and that ends whatever is being played in the cloud."""
        command = self.command_for(game)
        if game.base_source == "geforcenow" and self.is_geforce_now_running():
            return LaunchPlan(f"{geforce_now.close_command()}; sleep 1; {command}",
                              confirm="restart-geforce-now")
        return LaunchPlan(command)

    def run(self, plan: LaunchPlan) -> None:
        self.runner(plan.command)
