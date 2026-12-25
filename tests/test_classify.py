import pytest

from comp_alert.classify import Detector, Rules, Window
from comp_alert.config import DEFAULT_TOML, parse
from comp_alert.engine import Mode

STEAM = r"C:\Program Files (x86)\Steam\steamapps\common"
JAVA = r"C:\Program Files\Java\bin\javaw.exe"


@pytest.fixture
def detector() -> Detector:
    s = parse(DEFAULT_TOML)
    return Detector(Rules(s.games, (STEAM,), s.study_apps, s.study_keywords), {})


def front(exe, title="", path="", **kwargs) -> Window:
    return Window(1, exe, title, path, foreground=True, **kwargs)


OTHER = Window(2, "msedge.exe", "News", foreground=True)


@pytest.mark.parametrize(
    "window, mode",
    [
        (front("RainbowSix.exe"), Mode.GAMING),
        (front("rainbowsix_be.exe"), Mode.GAMING),
        (front("Minecraft.Windows.exe"), Mode.GAMING),
        (front("javaw.exe", "Minecraft 1.21.4", JAVA), Mode.GAMING),
        (
            front(
                "javaw.exe",
                "My Modpack",
                r"C:\x\Microsoft.4297127D64EC6_8wekyb3d8bbwe\bin\javaw.exe",
            ),
            Mode.GAMING,
        ),
        (front("javaw.exe", "Tax Tool", JAVA), Mode.NORMAL),
        (front("Minecraft.exe", "Minecraft Launcher"), Mode.NORMAL),
        (front("g.exe", path=STEAM + r"\G\g.exe", fullscreen=True), Mode.GAMING),
        (front("g.exe", path=STEAM + r"\G\g.exe"), Mode.NORMAL),
        (front("vlc.exe", path=r"C:\VLC\vlc.exe", fullscreen=True), Mode.NORMAL),
        (front("Anki.exe"), Mode.STUDYING),
        (front("msedge.exe", "Lecture 4 - Edge"), Mode.STUDYING),
        (front("msedge.exe", "News"), Mode.NORMAL),
    ],
)
def test_mode(detector, window, mode):
    assert detector.observe([window]).mode is mode


def test_folder_match_ignores_case_and_similar_names(detector):
    same = front("g.exe", path=STEAM.upper() + r"\G\g.exe", fullscreen=True)
    similar = front("g.exe", path=STEAM + r"-tools\g.exe", fullscreen=True)
    assert detector.observe([same]).mode is Mode.GAMING
    detector.observe([])
    assert detector.observe([similar]).mode is Mode.NORMAL


def test_game_behind_another_window_is_still_visible(detector):
    seen = detector.observe([OTHER, Window(1, "RainbowSix.exe")])
    assert (seen.mode, seen.game_running, seen.game_visible) == (
        Mode.NORMAL,
        True,
        True,
    )


def test_minimised_game_is_running_but_not_visible(detector):
    seen = detector.observe([OTHER, Window(1, "RainbowSix.exe", minimized=True)])
    assert (seen.game_running, seen.game_visible) == (True, False)


def test_full_screen_game_is_remembered_after_minimising(detector):
    detector.observe([front("g.exe", path=STEAM + r"\G\g.exe", fullscreen=True)])
    seen = detector.observe([OTHER, Window(1, "g.exe", minimized=True)])
    assert seen.game_running
    assert not detector.observe([OTHER]).game_running


def test_taskbar_does_not_change_the_mode_or_app(detector):
    detector.observe([OTHER])
    seen = detector.observe([Window(3, "explorer.exe", foreground=True, shell=True)])
    assert seen.mode is None
    assert detector.app.exe == "msedge.exe"


def test_correction_is_remembered_by_program_name_only(detector):
    detector.observe([front("msedge.exe", "Private title")])
    assert detector.correct(Mode.STUDYING) is Mode.STUDYING
    assert detector.corrections == {"msedge.exe": Mode.STUDYING}
    assert detector.observe([OTHER]).mode is Mode.STUDYING


def test_forgetting_a_correction(detector):
    detector.observe([OTHER])
    detector.correct(Mode.GAMING)
    assert detector.observe([OTHER]).game_visible
    assert detector.correct(None) is Mode.NORMAL
    assert detector.corrections == {}
    assert not detector.observe([OTHER]).game_running


def test_a_game_can_be_corrected_to_normal(detector):
    game = front("g.exe", path=STEAM + r"\G\g.exe", fullscreen=True)
    detector.observe([game])
    detector.correct(Mode.NORMAL)
    seen = detector.observe([game])
    assert (seen.mode, seen.game_visible) == (Mode.NORMAL, False)


def test_correcting_before_any_app_is_seen_does_nothing(detector):
    assert detector.correct(Mode.GAMING) is None
    assert detector.corrections == {}


def test_choosing_the_mode_it_already_has_saves_nothing(detector):
    detector.observe([OTHER])
    assert detector.correct(Mode.NORMAL) is Mode.NORMAL
    assert detector.corrections == {}
