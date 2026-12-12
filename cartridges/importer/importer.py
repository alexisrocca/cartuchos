# importer.py
#
# Copyright 2022-2023 kramo
# Copyright 2023 Geoffrey Coulaud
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

"""Importing: scan the enabled sources and add what they find to the store.

Sources are scanned in threads. What they find is handed to the store in the
main thread, where the managers' pipelines start (their own work runs in
threads again). The importer shows nothing: the interface listens to its
`progress` and `finished` signals (see ui/import_flow.py).
"""

import logging
from dataclasses import dataclass, field
from time import time
from typing import Any, Iterable

from gi.repository import Gio, GLib, GObject

from cartridges.errors.error_producer import ErrorProducer
from cartridges.errors.friendly_error import FriendlyError
from cartridges.game import Game
from cartridges.importer.location import UnresolvableLocationError
from cartridges.importer.source import Source
from cartridges.store.managers.async_manager import AsyncManager
from cartridges.store.pipeline import Pipeline
from cartridges.store.store import Store


@dataclass
class ImportSummary:
    added: int = 0
    removed: int = 0
    # (title, subtitle) of the errors worth showing, without repetitions
    errors: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class ScanResult:
    found: list[tuple[Game, dict]] = field(default_factory=list)
    errors: list[Exception] = field(default_factory=list)
    # Whether the source was read whole: only then can missing games be removed
    complete: bool = False


def scan(source: Source) -> ScanResult:
    """Everything a source yields, and the errors it raised.
    Runs in a thread: touches nothing but the source."""
    result = ScanResult()
    if not source.is_available:
        logging.info("Source %s skipped, not available", source.source_id)
        return result
    try:
        iterator = iter(source)
    except UnresolvableLocationError:
        logging.info("Source %s skipped, bad location", source.source_id)
        return result
    except Exception as error:  # pylint: disable=broad-exception-caught
        logging.exception("%s opening %s", type(error).__name__, source.source_id)
        result.errors.append(error)
        return result

    logging.info("Scanning source %s", source.source_id)
    while True:
        try:
            item = next(iterator)
        except StopIteration:
            break
        except UnresolvableLocationError:
            # Sources that look for their files lazily: same as above
            logging.info("Source %s skipped, bad location", source.source_id)
            return result
        except Exception as error:  # pylint: disable=broad-exception-caught
            # A generator that raised is finished: report it and stop.
            logging.exception("%s in %s", type(error).__name__, source.source_id)
            result.errors.append(error)
            return result
        if isinstance(item, Game):
            result.found.append((item, {}))
        elif isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], Game):
            result.found.append((item[0], dict(item[1] or {})))
        elif item is not None:
            logging.warning("%s produced an invalid result %s", source.source_id, type(item))
    result.complete = True
    return result


class Importer(GObject.Object, ErrorProducer):
    """One import run over some sources."""

    __gtype_name__ = "CartridgesImporter"

    def __init__(self, store: Store, sources: Iterable[Source], remove_missing: bool = False) -> None:
        GObject.Object.__init__(self)
        ErrorProducer.__init__(self)
        self.store = store
        self.sources = list(sources)
        self.remove_missing = remove_missing
        self.import_time = int(time())
        self.n_sources_done = 0
        self.complete_sources: set[str] = set()
        self.pipelines: set[Pipeline] = set()
        self.imported_game_ids: set[str] = set()
        self.removed_game_ids: set[str] = set()
        self.running = False

    @GObject.Signal(name="progress", arg_types=[float])
    def progress_signal(self, _fraction):  # type: ignore
        """Emitted while importing, with the progress between 0 and 1"""

    @GObject.Signal(name="finished", arg_types=[object])
    def finished_signal(self, _summary):  # type: ignore
        """Emitted once everything is done, with an ImportSummary"""

    # -- progress --
    @property
    def sources_progress(self) -> float:
        return self.n_sources_done / len(self.sources) if self.sources else 1

    @property
    def pipelines_progress(self) -> float:
        if not self.pipelines:
            return 0
        return sum(pipeline.progress for pipeline in self.pipelines) / len(self.pipelines)

    @property
    def done(self) -> bool:
        return self.n_sources_done == len(self.sources) and all(p.is_done for p in self.pipelines)

    # -- running --
    def run(self) -> None:
        self.running = True
        self.store.new_game_ids = set()
        self.store.duplicate_game_ids = set()
        # Every import starts fresh: old errors and cancelled tasks are forgotten
        for manager in self.store.managers.values():
            manager.collect_errors()
            if isinstance(manager, AsyncManager):
                manager.reset_cancellable()

        for source in self.sources:
            source.import_time = self.import_time
            results: dict[str, ScanResult] = {}

            def work(task: Gio.Task, _obj: Any, _data: Any, _cancel: Any,
                     src: Source = source, out: dict = results) -> None:
                out["result"] = scan(src)
                task.return_boolean(True)

            task = Gio.Task.new(None, None, self._source_scanned, (source, results))
            task.run_in_thread(work)
        GLib.timeout_add(100, self._monitor)

    def _source_scanned(self, _obj: Any, _task: Gio.Task, data: tuple[Source, dict]) -> None:
        """Main thread: register what a source found."""
        source, results = data
        result: ScanResult = results.get("result") or ScanResult()
        for game, additional_data in result.found:
            pipeline = self.store.add_game(game, additional_data)
            if pipeline is not None:
                logging.info("Imported %s (%s)", game.name, game.game_id)
                self.pipelines.add(pipeline)
        for error in result.errors:
            self.report_error(error)
        if result.complete:
            self.complete_sources.add(source.source_id)
        self.n_sources_done += 1
        logging.debug("Import done for source %s", source.source_id)

    def _monitor(self) -> bool:
        if not self.done:
            self.emit("progress", 0.1 * self.sources_progress + 0.9 * self.pipelines_progress)
            return True
        self._finish()
        return False

    def _finish(self) -> None:
        logging.info("Import done")
        if self.remove_missing:
            self._remove_missing_games()
        self.imported_game_ids = {game_id for game_id in self.store.new_game_ids
                                  if (game := self.store.get(game_id)) and game.in_library}
        self.store.new_game_ids = set()
        self.store.duplicate_game_ids = set()
        self.running = False
        self.emit("finished", ImportSummary(
            added=len(self.imported_game_ids),
            removed=len(self.removed_game_ids),
            errors=self._friendly_errors(),
        ))

    def _remove_missing_games(self) -> None:
        """Mark as removed the games that are gone from sources read whole.
        A source that could not be read (moved, unreadable) keeps its games."""
        for game in self.store:
            if (game.removed or game.base_source not in self.complete_sources
                    or game.game_id in self.store.duplicate_game_ids
                    or game.game_id in self.store.new_game_ids):
                continue
            logging.debug("Removing missing game %s (%s)", game.name, game.game_id)
            game.removed = True
            game.save()
            game.update()
            self.removed_game_ids.add(game.game_id)

    def _friendly_errors(self) -> list[tuple[str, str]]:
        errors = self.collect_errors()
        for manager in self.store.managers.values():
            errors.extend(manager.collect_errors())
        unique: dict[tuple[str, str], None] = {}
        for error in errors:
            if isinstance(error, FriendlyError):
                unique[(error.title, error.subtitle)] = None
        return list(unique)

    def undo(self) -> None:
        """Take back what the import did."""
        for game_id in self.imported_game_ids:
            self._set_removed(game_id, True)
        for game_id in self.removed_game_ids:
            self._set_removed(game_id, False)
        self.imported_game_ids = set()
        self.removed_game_ids = set()
        logging.info("Import undone")

    @property
    def can_undo(self) -> bool:
        return bool(self.imported_game_ids or self.removed_game_ids)

    def _set_removed(self, game_id: str, removed: bool) -> None:
        if (game := self.store.get(game_id)) is not None:
            game.removed = removed
            game.save()
            game.update()
