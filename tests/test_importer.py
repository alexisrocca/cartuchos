import time

from gi.repository import GLib

from cartridges.importer.importer import Importer, scan
from cartridges.importer.location import UnresolvableLocationError
from cartridges.store.store import Store

from conftest import make_game


class FakeSource:
    is_available = True
    import_time = 0

    def __init__(self, source_id: str, games=(), fail_after=None, unresolvable=False):
        self.source_id = source_id
        self.games = list(games)
        self.fail_after = fail_after
        self.unresolvable = unresolvable

    def __iter__(self):
        if self.unresolvable:
            raise UnresolvableLocationError()
        return self._games()

    def _games(self):
        for index, game in enumerate(self.games):
            if index == self.fail_after:
                raise ValueError("broken source")
            yield game if index % 2 else (game, {"local_image_path": None})


def run(importer: Importer, timeout: float = 10):
    summaries = []
    importer.connect("finished", lambda _importer, summary: summaries.append(summary))
    importer.run()
    context = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while not summaries and time.monotonic() < end:
        context.iteration(True)
    assert summaries, "the import never finished"
    return summaries[0]


def steam(number: int):
    return make_game(game_id=f"steam_{number}", name=f"Game {number}")


def test_scan_reads_games_and_their_data():
    result = scan(FakeSource("steam", [steam(1), steam(2)]))
    assert [game.game_id for game, _data in result.found] == ["steam_1", "steam_2"]
    assert result.complete and not result.errors


def test_scan_reports_a_broken_source_as_incomplete():
    result = scan(FakeSource("steam", [steam(1), steam(2)], fail_after=1))
    assert len(result.found) == 1 and not result.complete
    assert isinstance(result.errors[0], ValueError)


def test_scan_skips_a_source_it_cannot_find():
    result = scan(FakeSource("steam", unresolvable=True))
    assert not result.found and not result.complete and not result.errors


def test_import_adds_removes_missing_and_undoes():
    store = Store()
    for number in (1, 2):
        store.add_game(steam(number), {}, run_pipeline=False)
    gfn = make_game(game_id="geforcenow_1", source="geforcenow")
    store.add_game(gfn, {}, run_pipeline=False)

    sources = [FakeSource("steam", [steam(2), steam(3)]),
               FakeSource("geforcenow", unresolvable=True)]  # unreadable: keeps its games
    importer = Importer(store, sources, remove_missing=True)
    summary = run(importer)

    assert (summary.added, summary.removed) == (1, 1)
    assert store["steam_1"].removed and not store["steam_2"].removed
    assert "steam_3" in {game.game_id for game in store} and not gfn.removed

    importer.undo()
    assert not store["steam_1"].removed and store["steam_3"].removed
    assert not importer.can_undo


def test_import_with_a_broken_source_removes_nothing():
    store = Store()
    store.add_game(steam(1), {}, run_pipeline=False)
    summary = run(Importer(store, [FakeSource("steam", [steam(2), steam(3)], fail_after=1)],
                           remove_missing=True))
    assert summary.removed == 0 and not store["steam_1"].removed


class LazySource(FakeSource):
    """Finds out its files are missing only once iterated (GeForce NOW)."""

    def __iter__(self):
        def games():
            raise UnresolvableLocationError()
            yield  # pragma: no cover

        return games()


def test_scan_skips_a_lazy_source_it_cannot_find():
    result = scan(LazySource("geforcenow"))
    assert not result.found and not result.complete and not result.errors
