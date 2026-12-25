"""Connects the break logic to Windows, the tray icon and the overlay."""

import json
import os
import subprocess
import sys
import time
from importlib.resources import files
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer
from PySide6.QtWidgets import QApplication

from . import win32
from .classify import Detection, Detector, Rules
from .config import ConfigFile, is_playable_wav
from .engine import Action, Engine, Mode, Snapshot
from .overlay import FirmReminder, Overlay
from .tray import Tray

TICK_MS = 1000
FADE_TICK_MS = 250
SETTINGS_CHECK_SECONDS = 2


def data_folder() -> Path:
    return Path(os.environ["APPDATA"], "comp-alert")


def load_corrections(path: Path) -> dict[str, Mode]:
    """Remembered modes. Entries that make no sense are skipped."""
    try:
        saved = json.loads(path.read_text("utf-8"))
    except OSError:
        return {}
    except ValueError:
        saved = None
    if not isinstance(saved, dict):
        path.replace(path.with_suffix(".broken.json"))  # Keep it to look at.
        return {}
    return {exe.lower(): Mode(mode) for exe, mode in saved.items() if mode in list(Mode)}


def save_corrections(path: Path, corrections: dict[str, Mode]) -> None:
    """Write a new file, then swap it in, so a crash can't leave half a file."""
    new = path.with_suffix(".new")
    new.write_text(json.dumps(corrections, indent=2), "utf-8")
    new.replace(path)


class EscapeFilter(QAbstractNativeEventFilter):
    def __init__(self, on_escape) -> None:
        super().__init__()
        self._on_escape = on_escape

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG" and win32.is_escape_message(
            int(message)
        ):
            self._on_escape()
            return True, 0
        return False, 0


class App:
    def __init__(self, qt: QApplication, folder: Path, fast: bool) -> None:
        self._qt = qt
        self._fast = fast
        self._config = ConfigFile(folder / "settings.toml", fast)
        self._corrections_path = folder / "corrections.json"
        self._reader = win32.WindowReader()
        self._chime_problem = ""
        self._chime = self._choose_chime()
        self._folders_checked: set[str] = set()
        self._escape = EscapeFilter(self._escape_pressed)
        self._escape_grabbed = False
        self._poll_escape = False
        self._awake = False
        self._next_settings_check = 0.0

        self.engine = Engine(self._config.settings.timings, time.monotonic())
        self.detector = Detector(
            self._make_rules(), load_corrections(self._corrections_path)
        )
        self.overlay = Overlay(self.engine, self.refresh)
        self.reminder = FirmReminder()
        self.tray = Tray(
            self.engine,
            on_correct=self._correct_mode,
            on_ipad=self._set_on_ipad,
            on_settings=self._open_settings,
            on_quit=self.quit,
        )
        self._apply_startup_setting()
        self.timer = QTimer()
        self.timer.timeout.connect(self._tick)

    def start(self) -> None:
        self._tick()
        self.tray.show()
        self.timer.start(self.timer.interval() or TICK_MS)

    def quit(self) -> None:
        self.timer.stop()
        self.overlay.hide()
        self._grab_escape(False)
        self.tray.hide()
        self._qt.quit()

    def _tick(self) -> None:
        try:
            self._check_settings()
            if self._poll_escape and win32.escape_was_pressed():
                self._escape_pressed()
            detection = self._detect()
            snapshot = Snapshot(
                now=time.monotonic(),
                idle=win32.idle_seconds(),
                mode=detection.mode,
                game_running=detection.game_running,
                game_visible=detection.game_visible,
            )
            actions = self.engine.tick(snapshot)
            self.refresh()
            if detection.game_visible:
                self.overlay.hide()  # No gentle ending over a game.
                self.reminder.hide()
            if Action.CHIME in actions:
                win32.play_chime(self._chime)
            if Action.NOTIFY in actions:
                self.reminder.show_for(self.engine.stretch)
        except Exception:
            # Whatever went wrong, never leave the screen covered.
            self.overlay.hide()
            self._grab_escape(False)
            raise

    def refresh(self) -> None:
        """Make everything on screen match the engine."""
        engine = self.engine
        self.overlay.refresh()
        self._grab_escape(engine.overlay_up)
        app = self.detector.app
        name = app.exe if app else ""
        follow_app = app and not engine.on_ipad
        self.tray.refresh(
            app=name,
            app_mode=self.detector.classify(app) if follow_app else engine.mode,
            corrected=name.lower() in self.detector.corrections,
            error=self._config.error or self._chime_problem,
        )
        if engine.keep_awake != self._awake:
            self._awake = engine.keep_awake
            win32.keep_awake(self._awake)
        # Check often while anything is on screen, to clear it quickly for a game.
        quick = self._fast or self.overlay.visible
        interval = FADE_TICK_MS if quick else TICK_MS
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)

    def _grab_escape(self, on: bool) -> None:
        if on == self._escape_grabbed:
            return
        self._escape_grabbed = on
        if on:
            self._qt.installNativeEventFilter(self._escape)
            self._poll_escape = not win32.grab_escape()
            if self._poll_escape:
                win32.escape_was_pressed()  # Forget any earlier press.
        else:
            self._poll_escape = False
            win32.release_escape()
            self._qt.removeNativeEventFilter(self._escape)

    def _escape_pressed(self) -> None:
        # Not now: we're inside the event filter that the refresh removes.
        QTimer.singleShot(0, self.overlay.escape)

    def _correct_mode(self, mode: Mode | None) -> None:
        new_mode = self.detector.correct(mode)
        if new_mode is None:
            return
        self.engine.set_mode(new_mode)
        save_corrections(self._corrections_path, self.detector.corrections)
        self.refresh()

    def _set_on_ipad(self, on: bool) -> None:
        self.engine.set_on_ipad(on)
        self.refresh()

    def _open_settings(self) -> None:
        subprocess.Popen(["notepad.exe", str(self._config.path)])

    def _check_settings(self) -> None:
        if time.monotonic() < self._next_settings_check:
            return
        self._next_settings_check = time.monotonic() + SETTINGS_CHECK_SECONDS
        if self._config.reload_if_changed():
            self.engine.timings = self._config.settings.timings
            self.detector.rules = self._make_rules()
            self._chime = self._choose_chime()
            self._apply_startup_setting()

    def _detect(self) -> Detection:
        windows = self._reader.read(self.detector.rules)
        front = next((w for w in windows if w.foreground and w.fullscreen), None)
        if front and front.path and front.path not in self._folders_checked:
            # It may be a game installed since we last looked for game folders.
            self._folders_checked.add(front.path)
            self.detector.rules = self._make_rules()
        return self.detector.observe(windows)

    def _choose_chime(self) -> Path:
        custom = self._config.settings.chime_file
        self._chime_problem = ""
        if custom and is_playable_wav(Path(custom)):
            return Path(custom)
        if custom:
            self._chime_problem = "chime_file is not a WAV file that can be played"
        return Path(str(files("comp_alert") / "assets" / "chime.wav"))

    def _make_rules(self) -> Rules:
        settings = self._config.settings
        return Rules(
            settings.games,
            (*win32.find_game_folders(), *settings.extra_folders),
            settings.study_apps,
            settings.study_keywords,
        )

    def _apply_startup_setting(self) -> None:
        if self._fast or not self._config.trusted:
            # A trial run, or a settings file we couldn't read, shouldn't change
            # how Windows starts.
            return
        python = Path(sys.executable).with_name("pythonw.exe")
        on = self._config.settings.start_with_windows
        win32.set_start_with_windows(f'"{python}" -m comp_alert' if on else None)


def run(fast: bool) -> int:
    qt = QApplication([sys.argv[0]])
    qt.setApplicationName("comp-alert")
    qt.setQuitOnLastWindowClosed(False)

    folder = data_folder()
    folder.mkdir(parents=True, exist_ok=True)
    if not win32.claim_single_instance():
        return 0  # Already running.

    app = App(qt, folder, fast)
    app.start()
    return qt.exec()
