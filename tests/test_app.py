"""The app put together, with every call that would change Windows replaced."""

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from comp_alert import win32
from comp_alert.app import App, load_corrections, save_corrections
from comp_alert.classify import Window
from comp_alert.engine import Mode
from comp_alert.overlay import in_words


@pytest.fixture
def pc(monkeypatch):
    """What the app would see and do on a real PC."""

    class Pc:
        def __init__(self) -> None:
            self.windows: list[Window] = []
            self.folders: list[str] = []
            self.startup: list[str | None] = []

    pc = Pc()
    monkeypatch.setattr(win32, "set_start_with_windows", pc.startup.append)
    monkeypatch.setattr(win32, "find_game_folders", lambda: pc.folders)
    monkeypatch.setattr(win32.WindowReader, "read", lambda self, rules: pc.windows)
    monkeypatch.setattr(win32, "idle_seconds", lambda: 0.0)
    monkeypatch.setattr(win32, "keep_awake", lambda on: None)
    monkeypatch.setattr(win32, "play_chime", lambda sound: None)
    return pc


def make_app(folder, settings="") -> App:
    (folder / "settings.toml").write_text(settings, encoding="utf-8")
    return App(QApplication.instance() or QApplication([]), folder, fast=False)


def test_a_typo_at_launch_leaves_startup_alone(pc, tmp_path):
    make_app(tmp_path, "[app]\nstart_with_windows = tru")
    assert pc.startup == []


def test_startup_follows_a_good_settings_file(pc, tmp_path):
    make_app(tmp_path, "[app]\nstart_with_windows = true")
    assert len(pc.startup) == 1 and "-m comp_alert" in pc.startup[0]


def test_a_game_installed_while_running_is_recognised(pc, tmp_path):
    app = make_app(tmp_path)
    app._tick()
    pc.folders = [r"D:\Epic\NewGame"]
    path = r"D:\Epic\NewGame\new.exe"
    pc.windows = [Window(5, "new.exe", path=path, foreground=True, fullscreen=True)]
    assert app._detect().game_visible


def test_bad_chime_falls_back_and_says_so(pc, tmp_path):
    fake = tmp_path / "song.wav"
    fake.write_bytes(b"not a wav")
    app = make_app(tmp_path, f"[app]\nchime_file = '{fake}'")
    assert app._chime.name == "chime.wav"
    app._tick()
    assert "chime_file" in app.tray.problem.text()


def test_tray_ticks_the_mode_of_the_app_it_names(pc, tmp_path):
    app = make_app(tmp_path)
    pc.windows = [Window(1, "Anki.exe", foreground=True)]
    app._tick()
    pc.windows = [Window(2, "b.exe", foreground=True)]
    app._tick()
    assert app.engine.mode is Mode.STUDYING
    assert app.tray.app_name.text() == "Mode for b.exe:"
    assert app.tray.modes[Mode.NORMAL].isChecked()
    assert app.tray.switching.text() == "Switching to Normal soon"


def test_overlay_starts_clear_after_being_hidden_abruptly(pc, tmp_path):
    overlay = make_app(tmp_path).overlay
    overlay._show_shades(1.0, 1.0)
    overlay.hide()
    overlay._sync_layers()
    assert all(layer.windowOpacity() == 0 for layer in overlay.layers.values())
    overlay.hide()


def test_one_bad_correction_does_not_lose_the_rest(tmp_path):
    path = tmp_path / "corrections.json"
    path.write_text(json.dumps({"A.exe": "studying", "b.exe": "study", "c.exe": [1]}))
    assert load_corrections(path) == {"a.exe": Mode.STUDYING}


def test_unreadable_corrections_are_kept_aside(tmp_path):
    path = tmp_path / "corrections.json"
    path.write_text('{"a.exe": "stu')
    assert load_corrections(path) == {}
    assert (tmp_path / "corrections.broken.json").read_text() == '{"a.exe": "stu'


def test_corrections_survive_a_round_trip(tmp_path):
    path = tmp_path / "corrections.json"
    save_corrections(path, {"a.exe": Mode.GAMING})
    assert load_corrections(path) == {"a.exe": Mode.GAMING}
    assert [p.name for p in tmp_path.iterdir()] == ["corrections.json"]


def start_a_break(app) -> None:
    """Put the engine on a dark screen, as if a break had come due."""
    app.engine.break_seconds = 120
    app.engine._go_dark()
    app.refresh()


@pytest.mark.parametrize(
    "button, reply",
    [
        ("problem", "Okay, finish your problem.\nI'll look for a pause in 5 min"),
        ("more", "Okay, 15 more minutes."),
        ("skip", "Break skipped.\nThe next one is in 40 minutes."),
        ("match", "Okay, finish your match.\nYour break starts when you"),
    ],
)
def test_every_choice_replies_and_clears_the_screen(pc, tmp_path, button, reply):
    app = make_app(tmp_path)
    app._tick()
    start_a_break(app)
    getattr(app.overlay.panel, button).click()
    assert app.overlay.panel.sentence.text().startswith(reply)
    assert not app.engine.overlay_up
    assert app.engine.waiting_for_match is (button == "match")
    app.overlay.hide()


def test_escape_replies_like_the_more_button(pc, tmp_path):
    app = make_app(tmp_path)
    app._tick()
    start_a_break(app)
    app.overlay.escape()
    assert app.overlay.panel.sentence.text() == "Okay, 15 more minutes."
    assert not app.engine.overlay_up
    app.overlay.hide()


def test_a_reply_is_cleared_at_once_when_a_game_appears(pc, tmp_path):
    app = make_app(tmp_path)
    app._tick()
    start_a_break(app)
    app.overlay.panel.match.click()
    assert app.overlay.visible and app.timer.interval() == 250
    pc.windows = [Window(1, "RainbowSix.exe", foreground=True)]
    app._tick()
    assert not app.overlay.visible


def test_the_next_break_shows_its_buttons_again(pc, tmp_path):
    app = make_app(tmp_path)
    app._tick()
    start_a_break(app)
    app.overlay.panel.more.click()
    assert app.overlay.panel.controls.isHidden()
    start_a_break(app)
    assert not app.overlay.panel.controls.isHidden()
    assert app.overlay.panel.sentence.text() == "Look at something far away"
    app.overlay.hide()


@pytest.mark.parametrize(
    "seconds, plain, more",
    [
        (900, "15 minutes", "15 more minutes"),
        (60, "1 minute", "1 more minute"),
        (15, "15 seconds", "15 more seconds"),
        (5400, "1 h 30 min", "1 h 30 min more"),
    ],
)
def test_times_in_words(seconds, plain, more):
    assert in_words(seconds) == plain
    assert in_words(seconds, "more") == more
