# store.py
#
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


"""The games of the app, by source, and what happens when one is added.

The store is only touched from the main thread. Views listen to `changed`
(emitted once per main loop turn, however many games changed) instead of
being called by the store or by the managers.
"""

import logging
import json
from pathlib import Path
from typing import Any, Iterator, Optional

from gi.repository import GLib, GObject

from cartridges import covers, shared
from cartridges.game import Game
from cartridges.store.managers.manager import Manager
from cartridges.store.pipeline import Pipeline


class Store(GObject.Object):
    """Class in charge of handling games being added to the app."""

    __gtype_name__ = "CartridgesStore"

    def __init__(self) -> None:
        super().__init__()
        self.managers: dict[type[Manager], Manager] = {}
        self.pipeline_managers: set[Manager] = set()
        self.pipelines: dict[str, Pipeline] = {}
        self.source_games: dict[str, dict[str, Game]] = {}
        self.new_game_ids: set[str] = set()
        self.duplicate_game_ids: set[str] = set()
        self._changed_pending = False

    @GObject.Signal(name="changed")
    def changed(self):  # type: ignore
        """Emitted after games were added or changed (coalesced)"""

    @GObject.Signal(name="game-purged", arg_types=[object])
    def game_purged(self, _game):  # type: ignore
        """Emitted when the files of a removed game are deleted"""

    def __contains__(self, obj: object) -> bool:
        if not isinstance(obj, Game):
            return False
        return obj.game_id in self.source_games.get(obj.base_source, {})

    def __iter__(self) -> Iterator[Game]:
        for games in self.source_games.values():
            yield from games.values()

    def __len__(self) -> int:
        return sum(len(games) for games in self.source_games.values())

    def __getitem__(self, game_id: str) -> Game:
        for game in self:
            if game.game_id == game_id:
                return game
        raise KeyError(game_id)

    def get(self, game_id: str, default: Any = None) -> Game | Any:
        try:
            return self[game_id]
        except KeyError:
            return default

    def notify_changed(self, *_args: Any) -> None:
        """Ask views to refresh, once, at the next main loop turn."""
        if not self._changed_pending:
            self._changed_pending = True
            GLib.idle_add(self._emit_changed)

    def _emit_changed(self) -> bool:
        self._changed_pending = False
        self.emit("changed")
        return False

    # -- managers --
    def add_manager(self, manager: Manager, in_pipeline: bool = True) -> None:
        self.managers[type(manager)] = manager
        self.toggle_manager_in_pipelines(type(manager), in_pipeline)

    def toggle_manager_in_pipelines(self, manager_type: type[Manager], enable: bool) -> None:
        """Change if a manager should run in new pipelines"""
        if enable:
            self.pipeline_managers.add(self.managers[manager_type])
        else:
            self.pipeline_managers.discard(self.managers[manager_type])

    # -- games --
    def load(self, games_dir: Optional[Path] = None) -> None:
        """Add the games saved on disk, without running any pipeline."""
        games_dir = games_dir or shared.games_dir
        if not games_dir.is_dir():
            return
        for game_file in games_dir.glob("*.json"):
            try:
                with game_file.open(encoding="utf-8") as file:
                    data = json.load(file)
            except (OSError, ValueError) as error:
                logging.warning("Skipping unreadable game file %s: %s", game_file.name, error)
                continue
            if not isinstance(data, dict) or not data.get("game_id") or not data.get("source"):
                logging.warning("Skipping invalid game file %s", game_file.name)
                continue
            self.add_game(Game(data), {"skip_save": True}, run_pipeline=False)

    def cleanup_game(self, game: Game) -> None:
        """Delete the files of a removed game."""
        (shared.games_dir / f"{game.game_id}.json").unlink(missing_ok=True)
        covers.delete(game.game_id)
        self.emit("game-purged", game)

    def add_game(self, game: Game, additional_data: dict, run_pipeline: bool = True) -> Optional[Pipeline]:
        """Add a game to the app"""

        # Ignore games from a newer spec version
        if game.version > shared.SPEC_VERSION:
            return None

        # Scanned game is already removed, just clean it up
        if game.removed:
            self.cleanup_game(game)
            return None

        stored_game = self.get(game.game_id)
        if not stored_game:
            logging.debug("New store game %s (%s)", game.name, game.game_id)
            self.new_game_ids.add(game.game_id)
        elif stored_game.removed:
            logging.debug("New store game %s (%s) (replacing a removed one)", game.name, game.game_id)
            self.cleanup_game(stored_game)
            self.source_games[stored_game.base_source].pop(stored_game.game_id, None)
            self.new_game_ids.add(game.game_id)
        else:
            logging.debug("Duplicate store game %s (%s)", game.name, game.game_id)
            self.duplicate_game_ids.add(game.game_id)
            return None

        for manager in self.managers.values():
            for signal in manager.signals:
                game.connect(signal, manager.run)
        game.connect("update-ready", self.notify_changed)

        self.source_games.setdefault(game.base_source, {})[game.game_id] = game
        self.notify_changed()

        if not run_pipeline:
            return None
        pipeline = Pipeline(game, additional_data, self.pipeline_managers)
        pipeline.connect("advanced", self.notify_changed)
        self.pipelines[game.game_id] = pipeline
        pipeline.advance()
        return pipeline

    def next_imported_id(self) -> str:
        """The id for a game added by hand: imported_1, imported_2…"""
        numbers = [0]
        for game_id in self.source_games.get("imported", {}):
            number = game_id.removeprefix("imported_")
            if number.isdigit():
                numbers.append(int(number))
        return f"imported_{max(numbers) + 1}"
