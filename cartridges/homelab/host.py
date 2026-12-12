# host.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Running programs of the Local Cloud setup (Hestia, ssh, the wake command) on
the host, as argv lists: nothing here goes through a shell."""

import os
from typing import Mapping, Optional

from cartridges.launcher import in_flatpak


def host_argv(argv: list[str], environment: Optional[Mapping[str, str]] = None
              ) -> tuple[list[str], Optional[dict[str, str]]]:
    """The command and environment that run `argv` on the host."""
    environment = dict(environment or {})
    if in_flatpak():
        return ["flatpak-spawn", "--host", "--watch-bus",
                *(f"--env={key}={value}" for key, value in environment.items()), *argv], None
    return list(argv), {**os.environ, **environment}
