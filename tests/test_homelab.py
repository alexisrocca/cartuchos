"""Providers and the Local Cloud: catalog, streams, the add-on's connection and
bringing in the old Home Lab edition. No real server, plug or add-on."""

import base64
import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from cartridges import covers, library, providers
from cartridges.homelab import catalog, migration
from cartridges.homelab.settings import Connection, StreamSettings, catalog_key
from cartridges.homelab.stream import RemoteStream
from cartridges.store.store import Store

from conftest import make_game, shared


def homelab_game(**values: object):
    data = {"game_id": "imported_1", "source": "imported", "executable": "", "remote_app": "Hades"}
    data.update(values)
    return make_game(**data)


# -- providers --
def test_provider_of_each_game():
    assert providers.provider_of(make_game()) == providers.LOCAL
    assert providers.provider_of(make_game(game_id="geforcenow_1", source="geforcenow")) == providers.GEFORCENOW
    assert providers.provider_of(homelab_game()) == providers.HOMELAB


def test_providers_in_use_keep_the_interface_order():
    games = [homelab_game(), make_game(game_id="geforcenow_1", source="geforcenow"), make_game()]
    assert providers.in_use(games) == [providers.LOCAL, providers.HOMELAB, providers.GEFORCENOW]
    assert providers.in_use([make_game()]) == [providers.LOCAL]


def test_query_by_provider():
    games = [make_game(name="Local"), homelab_game(name="Streamed"),
             make_game(game_id="geforcenow_1", source="geforcenow", name="Cloud")]
    names = lambda provider: [game.name for game in library.query(  # noqa: E731
        games, hidden=False, text="", source="all", sort="a-z", provider=provider)]
    assert names(providers.ALL) == ["Cloud", "Local", "Streamed"]
    assert names(providers.HOMELAB) == ["Streamed"]
    assert names(providers.GEFORCENOW) == ["Cloud"]
    assert names(providers.LOCAL) == ["Local"]


# -- games --
def test_saved_games_carry_only_the_home_lab_fields_they_use():
    local = make_game().to_dict()
    assert not any(key.startswith("remote_") for key in local)
    streamed = homelab_game(remote_fps=120, remote_vsync=False).to_dict()
    assert streamed["remote_app"] == "Hades"
    assert streamed["remote_fps"] == 120
    assert streamed["remote_vsync"] is False
    assert "remote_codec" not in streamed


# -- connection --
def test_the_add_on_connection_falls_back_to_the_preferences():
    shared.schema.set_string("remote-ssh-host", "server")
    connection = Connection.from_agent({"host": "100.64.0.2", "wolf_port": 47999,
                                        "stream_client": "/home/me/.local/bin/hestia-gnome"})
    assert connection.host == "100.64.0.2"
    assert connection.port == 47999
    assert connection.client == "/home/me/.local/bin/hestia-gnome"
    assert connection.ssh_host == "server"
    assert connection.by_agent


# -- streams --
def stream_for(game, connection: Connection, wake=None) -> RemoteStream:
    return RemoteStream(StreamSettings.from_game(game, connection, screen_fps=144), wake)


def test_stream_command():
    connection = Connection(host="10.0.0.2", ssh_host="server", client="hestia-gnome",
                            readiness_check="/usr/bin/ready")
    game = homelab_game(remote_selection="steam:620", remote_relative_mouse=True, remote_audio="stereo")
    args, env = stream_for(game, connection).command(Path("/tmp/marker"))
    assert args[0] == "hestia-gnome"
    assert args[1] == "--1080"
    assert args[args.index("--fps") + 1] == "144"         # the display's, as no FPS is set
    assert "--no-absolute-mouse" in args
    assert args[args.index("--audio-config") + 1] == "stereo"
    assert args[-3:] == ["stream", "10.0.0.2", "Hades"]
    assert env["HESTIA_FPS_FROM_DISPLAY"] == "1"
    assert env["HESTIA_GAME_TARGET"] == "620"
    assert env["HESTIA_GAME_READY_CHECK"] == "/usr/bin/ready"
    assert env["HESTIA_SSH_HOST"] == "server"


def test_stream_command_with_the_games_own_video_and_another_port():
    connection = Connection(host="fd00::2", port=48000, client="hestia-gnome")
    game = homelab_game(remote_fps=90, remote_resolution="4K", remote_vsync=False)
    args, env = stream_for(game, connection).command(Path("/tmp/marker"))
    assert "--4K" in args and "--no-vsync" in args and "--no-frame-pacing" in args
    assert args[args.index("--fps") + 1] == "90"
    assert args[-2] == "[fd00::2]:48000"
    assert "HESTIA_FPS_FROM_DISPLAY" not in env
    assert "HESTIA_GAME_TARGET" not in env


def test_an_unset_server_is_explained():
    with pytest.raises(RuntimeError, match="Preferences"):
        stream_for(homelab_game(), Connection(host="", client="hestia-gnome")).check()
    with pytest.raises(RuntimeError, match="without a URL"):
        stream_for(homelab_game(), Connection(host="http://x/", client="hestia-gnome")).check()


def test_an_offline_server_without_the_add_on_is_an_error(monkeypatch: pytest.MonkeyPatch):
    stream = stream_for(homelab_game(), Connection(host="10.0.0.2", client="hestia-gnome"))
    monkeypatch.setattr(stream, "ready", lambda: False)
    with pytest.raises(RuntimeError, match="add-on"):
        stream.wait_for_host(lambda _stage: None)


def test_the_add_on_wakes_an_offline_server(monkeypatch: pytest.MonkeyPatch):
    woken = []
    stream = stream_for(homelab_game(), Connection(host="10.0.0.2", client="hestia-gnome"),
                        wake=lambda: woken.append(True))
    answers = iter([False, True])
    monkeypatch.setattr(stream, "ready", lambda: next(answers))
    stages = []
    stream.wait_for_host(stages.append)
    assert woken == [True]
    assert stages == ["power-on", "boot"]


def test_a_catalog_game_from_another_server_is_refused():
    game = homelab_game(remote_catalog_game_id="hades", remote_catalog_id=catalog_key("old-server", "hades"))
    with pytest.raises(RuntimeError, match="Import the game again"):
        stream_for(game, Connection(host="10.0.0.2", ssh_host="server", client="hestia-gnome")).check()


# -- catalog --
def cover_uri() -> str:
    with BytesIO() as output:
        Image.new("RGB", (60, 90), "red").save(output, "PNG")
        return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode()


def catalog_payload(*games: dict) -> bytes:
    return json.dumps({"version": 1, "games": list(games)}).encode()


def test_parse_catalog():
    items = catalog.parse_catalog(catalog_payload(
        {"id": "hades", "name": "Hades", "app": "Hades", "selection": "steam:1145360",
         "relative_mouse": False, "cover": cover_uri()},
        {"id": "desktop", "name": "Desktop", "app": "Desktop"},
    ))
    assert [item.id for item in items] == ["hades", "desktop"]
    assert items[0].selection == "steam:1145360"
    assert items[0].cover and items[0].cover_digest
    assert items[1].cover is None


@pytest.mark.parametrize("payload", [
    b"not json",
    json.dumps({"version": 2, "games": []}).encode(),
    catalog_payload({"id": "a b", "name": "A", "app": "A"}),
    catalog_payload({"id": "a", "name": "A", "app": "A"}, {"id": "a", "name": "B", "app": "B"}),
    catalog_payload({"id": "a", "name": "A", "app": "A", "selection": "steam:1; rm -rf ~"}),
    catalog_payload({"id": "a", "name": "A", "app": "A", "relative_mouse": "yes"}),
])
def test_parse_catalog_refuses_bad_input(payload: bytes):
    with pytest.raises(ValueError):
        catalog.parse_catalog(payload)


def test_destination_must_be_a_plain_host():
    assert catalog.valid_destination("server")
    assert catalog.valid_destination("me@100.64.0.2")
    assert not catalog.valid_destination("-oProxyCommand=x")
    assert not catalog.valid_destination("")


def test_merge_catalog_adds_updates_and_keeps_manual_covers():
    store = Store()
    by_hand = homelab_game(name="My Hades", remote_app="Hades")
    store.add_game(by_hand, {}, run_pipeline=False)
    items = catalog.parse_catalog(catalog_payload(
        {"id": "hades", "name": "Hades", "app": "Hades", "selection": "steam:1145360"},
        {"id": "celeste", "name": "Celeste", "app": "Celeste", "cover": cover_uri()},
    ))
    assert catalog.merge_catalog(store, "server", items) == 2

    # Matched by its Wolf app: keeps its name, gains the catalog's settings
    assert by_hand.name == "My Hades"
    assert by_hand.remote_catalog_id == catalog_key("server", "hades")
    assert by_hand.remote_selection == "steam:1145360"
    celeste = store[f"homelab_{catalog_key('server', 'celeste')}"]
    assert celeste.source == "homelab" and celeste.remote_app == "Celeste"
    assert covers.find(celeste.game_id) is not None

    # A cover chosen by hand stays
    celeste.remote_cover_digest = "manual"
    before = covers.find(celeste.game_id).read_bytes()
    catalog.merge_catalog(store, "server", items)
    assert covers.find(celeste.game_id).read_bytes() == before
    assert len([game for game in store]) == 2


# -- the old Home Lab edition --
def write_old_game(root: Path, data: dict) -> None:
    games = root / "data" / "cartridges" / "games"
    games.mkdir(parents=True, exist_ok=True)
    (games / f"{data['game_id']}.json").write_text(json.dumps(data))


def test_migration_brings_games_once_and_renumbers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(shared, "PROFILE", "cartuchos")
    old = tmp_path / "old"
    write_old_game(old, {"game_id": "imported_1", "source": "imported", "name": "Hades", "remote_app": "Hades"})
    write_old_game(old, {"game_id": "homelab_abc", "source": "homelab", "name": "Celeste"})
    write_old_game(old, {"game_id": "steam_1", "source": "steam", "name": "Already here"})
    (old / "data" / "cartridges" / "covers").mkdir()
    (old / "data" / "cartridges" / "covers" / "imported_1.tiff").write_bytes(b"cover")
    shared.games_dir.mkdir(parents=True)
    (shared.games_dir / "imported_1.json").write_text("{}")
    (shared.games_dir / "steam_1.json").write_text("{}")

    keyfile = old / "config" / "glib-2.0" / "settings" / "keyfile"
    keyfile.parent.mkdir(parents=True)
    group = migration.OLD_APP_ID.replace(".", "/")
    keyfile.write_text(f"[{group}]\nremote-host='10.0.0.2'\nremote-port=48000\nremote-codec='AV1'\n")
    shared.schema.set_string("remote-codec", "H.264")      # set here already: stays

    assert migration.migrate(old) == 2
    hades = json.loads((shared.games_dir / "imported_2.json").read_text())
    assert hades["game_id"] == "imported_2" and hades["remote_app"] == "Hades"
    assert (shared.covers_dir / "imported_2.tiff").read_bytes() == b"cover"
    assert (shared.games_dir / "homelab_abc.json").exists()
    assert (shared.games_dir / "steam_1.json").read_text() == "{}"
    assert shared.schema.get_string("remote-host") == "10.0.0.2"
    assert shared.schema.get_int("remote-port") == 48000
    assert shared.schema.get_string("remote-codec") == "H.264"

    # Only once
    write_old_game(old, {"game_id": "imported_9", "source": "imported", "name": "Later"})
    assert migration.migrate(old) == 0
    assert not (shared.games_dir / "imported_9.json").exists()


def test_migration_is_only_for_the_cartuchos_profile(tmp_path: Path):
    write_old_game(tmp_path / "old", {"game_id": "imported_1", "source": "imported", "name": "Hades"})
    assert migration.migrate(tmp_path / "old") == 0


# -- turning on as Cartuchos opens --
class StubAgent:
    """What wake_when_known needs of HomeLabAgent, without D-Bus."""

    def __init__(self, initial: str) -> None:
        from cartridges.homelab.agent import HomeLabAgent  # pylint: disable=import-outside-toplevel

        class Agent(HomeLabAgent):
            __gtype_name__ = f"StubAgent_{initial.replace('-', '_')}"
            woke = 0
            current = initial

            @property
            def in_use(self) -> bool:
                return True

            @property
            def state(self) -> str:
                return self.current

            def wake(self) -> None:
                self.woke += 1

        self.agent = Agent()


@pytest.mark.parametrize("state, wakes", [("offline", 1), ("unplugged", 1), ("online", 0),
                                          ("booting", 0), ("waking", 0), ("powering-off", 0)])
def test_wake_on_start_only_when_off(state: str, wakes: int):
    agent = StubAgent(state).agent
    agent.wake_when_known()
    agent.emit("changed")       # later news change nothing: it was decided once
    assert agent.woke == wakes


def test_wake_on_start_waits_for_the_state():
    agent = StubAgent("unknown").agent
    agent.wake_when_known()
    assert agent.woke == 0
    agent.current = "offline"
    agent.emit("changed")
    agent.emit("changed")
    assert agent.woke == 1


# -- the automatic catalog sync never turns the server on --
def test_server_answers_only_when_its_port_does():
    import socket  # pylint: disable=import-outside-toplevel

    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        assert catalog.server_answers("127.0.0.1", port)
    assert not catalog.server_answers("127.0.0.1", port, timeout=0.5)
    assert not catalog.server_answers("", port)
