"""The Windows reader, with Windows itself replaced by a stand-in."""

from types import SimpleNamespace

import pytest

from comp_alert import win32
from comp_alert.classify import Rules

RULES = Rules(("Game.exe",), (), (), ())
HOST, GAME, BROWSER = 10, 20, 30


@pytest.mark.parametrize(
    "then, now, elapsed",
    [(1000, 6000, 5000), (0xFFFFFF00, 0x100, 0x200), (5010, 5000, 0)],
)
def test_elapsed_time_between_tick_counts(then, now, elapsed):
    assert win32.elapsed_ms(then, now) == elapsed


@pytest.fixture
def desktop(monkeypatch):
    """windows: handle -> (pid, how it's cloaked). front: the active window."""
    d = SimpleNamespace(windows={}, front=0, child={}, minimized=set())
    names = {HOST: "ApplicationFrameHost.exe", GAME: "Game.exe", BROWSER: "b.exe"}
    fake = SimpleNamespace(
        EnumWindows=lambda collect, _: [collect(h, 0) for h in d.windows],
        IsWindowVisible=lambda h: True,
        IsIconic=lambda h: h in d.minimized,
        GetForegroundWindow=lambda: d.front,
        FindWindowExW=lambda h, *_: d.child.get(h),
        GetClassNameW=lambda *_: 0,
        GetWindowTextW=lambda *_: 0,
    )
    monkeypatch.setattr(win32, "user32", fake)
    monkeypatch.setattr(win32, "_process_names", lambda: names)
    monkeypatch.setattr(win32, "_fills_monitor", lambda h: False)
    monkeypatch.setattr(win32, "_cloaked", lambda h: d.windows[h][1])
    monkeypatch.setattr(
        win32, "_pid", lambda h: d.windows[h][0] if h in d.windows else GAME
    )
    return d


def game(windows):
    return next((w for w in windows if w.exe == "Game.exe"), None)


def test_store_game_is_recognised_behind_other_windows(desktop):
    desktop.windows = {1: (HOST, 0), 2: (BROWSER, 0)}
    desktop.child, desktop.front = {1: 99}, 2
    found = game(win32.WindowReader().read(RULES))
    assert found.pid == GAME
    assert not found.foreground and not found.minimized


def test_store_game_is_remembered_once_minimised(desktop):
    reader = win32.WindowReader()
    desktop.windows, desktop.child, desktop.front = {1: (HOST, 0)}, {1: 99}, 1
    assert game(reader.read(RULES))
    desktop.child, desktop.minimized = {}, {1}
    assert game(reader.read(RULES)).minimized


@pytest.mark.parametrize("cloaked, still_open", [(2, True), (1, False)])
def test_game_on_another_virtual_desktop_is_open_but_not_visible(
    desktop, cloaked, still_open
):
    desktop.windows, desktop.front = {1: (GAME, cloaked), 2: (BROWSER, 0)}, 2
    found = game(win32.WindowReader().read(RULES))
    assert bool(found) is still_open
    assert not found or found.minimized
