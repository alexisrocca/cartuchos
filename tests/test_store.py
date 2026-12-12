import json

from gi.repository import GLib

from cartridges.store.store import Store

from conftest import make_game, shared


def drain():
    context = GLib.MainContext.default()
    while context.pending():
        context.iteration(False)


def write_game(name: str, data) -> None:
    shared.games_dir.mkdir(parents=True, exist_ok=True)
    (shared.games_dir / name).write_text(data if isinstance(data, str) else json.dumps(data))


def test_load_skips_broken_files():
    write_game("steam_1.json", {"game_id": "steam_1", "source": "steam", "name": "Good", "executable": ["a", "b c"]})
    write_game("broken.json", "{not json")
    write_game("list.json", "[]")
    write_game("no_source.json", {"game_id": "x", "name": "Bad"})
    write_game("notes.txt", "ignored")
    store = Store()
    store.load()
    assert [game.name for game in store] == ["Good"]
    assert store["steam_1"].executable == "a 'b c'"


def test_changes_are_coalesced():
    store = Store()
    changes = []
    store.connect("changed", lambda *_: changes.append(1))
    for number in range(5):
        store.add_game(make_game(game_id=f"steam_{number}"), {}, run_pipeline=False)
    store["steam_1"].update()
    drain()
    assert changes == [1]


def test_duplicates_are_not_added_twice():
    store = Store()
    store.add_game(make_game(), {}, run_pipeline=False)
    store.add_game(make_game(name="Other"), {}, run_pipeline=False)
    assert len(store) == 1 and store["steam_1"].name == "Game"
    assert store.duplicate_game_ids == {"steam_1"}


def test_removed_game_files_are_purged():
    shared.covers_dir.mkdir(parents=True)
    (shared.covers_dir / "steam_1.tiff").write_bytes(b"x")
    write_game("steam_1.json", {})
    store = Store()
    purged = []
    store.connect("game-purged", lambda _store, game: purged.append(game.game_id))
    store.add_game(make_game(removed=True), {}, run_pipeline=False)
    assert purged == ["steam_1"]
    assert not list(shared.covers_dir.iterdir()) and not list(shared.games_dir.iterdir())


def test_next_imported_id():
    store = Store()
    assert store.next_imported_id() == "imported_1"
    store.add_game(make_game(game_id="imported_7", source="imported"), {}, run_pipeline=False)
    store.add_game(make_game(game_id="imported_x", source="imported"), {}, run_pipeline=False)
    assert store.next_imported_id() == "imported_8"
