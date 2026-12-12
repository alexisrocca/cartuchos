# tasks.py
#
# SPDX-License-Identifier: GPL-3.0-or-later

"""Slow work off the main thread, with its result back on it."""

import logging
from threading import Thread
from typing import Any, Callable, Optional

from gi.repository import GLib


def run_async(work: Callable[[], Any], done: Callable[[Any, Optional[Exception]], None]) -> None:
    """Run work() in a thread, then done(result, error) in the main thread,
    where widgets may be touched."""

    def finish(result: Any, error: Optional[Exception]) -> bool:
        done(result, error)
        return GLib.SOURCE_REMOVE

    def target() -> None:
        try:
            result, error = work(), None
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logging.debug("Background task failed", exc_info=exc)
            result, error = None, exc
        GLib.idle_add(finish, result, error)

    Thread(target=target, daemon=True).start()
