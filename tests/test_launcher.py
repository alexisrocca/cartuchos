from cartridges import geforce_now, launcher
from cartridges.launcher import Launcher, forwardable_environment, host_command

from conftest import make_game, shared


def test_forwardable_environment_keeps_only_what_the_caller_set():
    environ = {"MANGOHUD": "1", "PROTON_LOG": "1", "PATH": "/app/bin", "FLATPAK_ID": "x",
               "XDG_DATA_HOME": "/x", "LD_PRELOAD": "x", "HOME": "/h", "DISPLAY": ":0"}
    assert forwardable_environment(environ) == {"MANGOHUD": "1", "PROTON_LOG": "1"}


def test_host_command_outside_flatpak_is_the_command():
    assert host_command("game --flag", {"A": "1"}) == "game --flag"


def test_host_command_inside_flatpak_quotes_everything(monkeypatch):
    monkeypatch.setenv("FLATPAK_ID", shared.APP_ID)
    command = host_command("echo 'hi there'", {"A": "x y"})
    assert command == "flatpak-spawn --host --env='A=x y' /bin/sh -c 'echo '\"'\"'hi there'\"'\"''"


def test_plain_games_run_as_they_are():
    ran = []
    game_launcher = Launcher(runner=ran.append, is_geforce_now_running=lambda: True)
    plan = game_launcher.plan(make_game(executable="steam steam://rungameid/1"))
    assert plan.confirm is None
    game_launcher.run(plan)
    assert ran == ["steam steam://rungameid/1"]


def test_geforce_now_games_close_the_app_when_the_session_ends():
    game = make_game(source="geforcenow", executable="open-gfn")
    plan = Launcher(runner=print, is_geforce_now_running=lambda: False).plan(game)
    assert plan.confirm is None
    assert plan.command == geforce_now.session_command("open-gfn")


def test_geforce_now_session_watch_can_be_turned_off():
    shared.schema.set_boolean("geforcenow-close", False)
    game = make_game(source="geforcenow", executable="open-gfn")
    assert Launcher(runner=print, is_geforce_now_running=lambda: False).plan(game).command == "open-gfn"


def test_open_geforce_now_needs_confirming_a_restart():
    game = make_game(source="geforcenow", executable="open-gfn")
    plan = Launcher(runner=print, is_geforce_now_running=lambda: True).plan(game)
    assert plan.confirm == "restart-geforce-now"
    assert plan.command.startswith(geforce_now.close_command() + "; sleep 1; ")


def test_run_on_host_uses_the_fake_shell(isolated, monkeypatch):
    calls = []
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda *args, **kwargs: calls.append((args, kwargs)))
    launcher.run_on_host("game", {"MANGOHUD": "1"})
    (args, kwargs), = calls
    assert args == ("game",)
    assert kwargs["shell"] and kwargs["start_new_session"]
    assert kwargs["env"]["MANGOHUD"] == "1"
