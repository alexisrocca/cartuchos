"""The GeForce NOW session watch, run for real against a fake app: the
"app" is a sleep, the log a temporary file and closing it writes a line."""

import subprocess
import time

from cartridges import geforce_now

DONE = "[I] Advancing to state: Done\n"


def watch(tmp_path, monkeypatch, app_seconds: float):
    log = tmp_path / "console.log"
    log.write_text(DONE)  # an earlier session: must not count
    closed = tmp_path / "closed"
    monkeypatch.setattr(geforce_now, "close_command", lambda: f"touch {closed}")
    command = geforce_now.session_command(f"sleep {app_seconds}", log)
    process = subprocess.Popen(["/bin/sh", "-c", command])
    time.sleep(0.5)
    return log, closed, process


def test_closes_when_the_session_ends(tmp_path, monkeypatch):
    log, closed, process = watch(tmp_path, monkeypatch, 30)
    with log.open("a") as file:
        file.write("[I] session deleted\n")
        file.flush()
        time.sleep(1.5)
        assert not closed.exists()  # not before Done
        file.write(DONE)
    process.wait(timeout=10)
    assert closed.exists()


def test_does_nothing_when_the_app_is_closed_by_hand(tmp_path, monkeypatch):
    _log, closed, process = watch(tmp_path, monkeypatch, 1)
    process.wait(timeout=10)
    assert not closed.exists()


def test_launch_command_quotes_the_route():
    command = geforce_now.launch_command("123", "bad name; rm -rf ~")
    assert "shortName=&" in command
    assert command.endswith("'--url-route=#?cmsId=123&launchSource=External&shortName=&parentGameId='")
