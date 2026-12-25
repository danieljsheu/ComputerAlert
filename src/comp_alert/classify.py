"""Decides the mode from a list of open windows. No Windows calls here."""

from dataclasses import dataclass

from .engine import Mode


@dataclass(frozen=True)
class Window:
    """Basic facts about one open window. The title is never stored on disk."""

    pid: int
    exe: str
    title: str = ""
    path: str = ""
    foreground: bool = False
    minimized: bool = False  # or on another virtual desktop
    fullscreen: bool = False
    shell: bool = False  # taskbar, tray or alt-tab switcher


@dataclass(frozen=True)
class Detection:
    mode: Mode | None  # None: nothing useful is in front
    game_running: bool
    game_visible: bool


class Rules:
    """The lists from the settings file, ready to match against."""

    def __init__(
        self,
        games: tuple[str, ...],
        folders: tuple[str, ...],
        study_apps: tuple[str, ...],
        study_keywords: tuple[str, ...],
    ) -> None:
        self._games: set[str] = set()
        self._games_with_hint: dict[str, list[str]] = {}
        for entry in games:
            exe, _, hint = entry.lower().partition(":")
            if hint:
                self._games_with_hint.setdefault(exe, []).append(hint)
            else:
                self._games.add(exe)
        self._folders = tuple(_normal_path(f).rstrip("\\") + "\\" for f in folders)
        self._study_apps = {a.lower() for a in study_apps}
        self._study_keywords = [k.lower() for k in study_keywords]

    def is_listed_game(self, exe: str) -> bool:
        """The name alone is enough, so its process never needs opening."""
        return exe.lower() in self._games

    def needs_details(self, exe: str) -> bool:
        """The name isn't enough (javaw.exe): title and path are needed too."""
        return exe.lower() in self._games_with_hint

    def is_game(self, w: Window) -> bool:
        exe = w.exe.lower()
        if exe in self._games:
            return True
        where = f"{w.title}\n{w.path}".lower()
        if any(hint in where for hint in self._games_with_hint.get(exe, ())):
            return True
        return (
            w.foreground
            and w.fullscreen
            and _normal_path(w.path).startswith(self._folders)
        )

    def is_study(self, w: Window) -> bool:
        title = w.title.lower()
        return w.exe.lower() in self._study_apps or any(
            keyword in title for keyword in self._study_keywords
        )


class Detector:
    def __init__(self, rules: Rules, corrections: dict[str, Mode]) -> None:
        self.rules = rules
        self.corrections = corrections  # program name in lower case -> mode
        self.app: Window | None = None  # the last real app in front
        self._game_pids: set[int] = set()

    def observe(self, windows: list[Window]) -> Detection:
        # Once seen as a game, a program stays one until its windows are gone,
        # so minimising a full-screen game doesn't look like quitting.
        found = {w.pid for w in windows if not w.shell and self._is_game(w)}
        self._game_pids = found
        games = [w for w in windows if w.pid in found]

        front = next((w for w in windows if w.foreground and not w.shell), None)
        if front:
            self.app = front
        return Detection(
            mode=self.classify(front) if front else None,
            game_running=bool(games),
            game_visible=any(not w.minimized for w in games),
        )

    def classify(self, w: Window) -> Mode:
        if self._is_game(w):
            return Mode.GAMING
        correction = self.corrections.get(w.exe.lower())
        if correction:
            return correction
        return Mode.STUDYING if self.rules.is_study(w) else Mode.NORMAL

    def correct(self, mode: Mode | None) -> Mode | None:
        """Remember a mode for the current app, or forget it with None.

        Returns the mode to use now, or None if no app has been seen yet.
        """
        if not self.app:
            return None
        exe = self.app.exe.lower()
        if exe not in self.corrections and mode is self.classify(self.app):
            return mode  # Already right, so there's nothing to remember.
        self._game_pids.discard(self.app.pid)
        if mode is None:
            self.corrections.pop(exe, None)
        else:
            self.corrections[exe] = mode
        return self.classify(self.app)

    def _is_game(self, w: Window) -> bool:
        correction = self.corrections.get(w.exe.lower())
        if correction:
            return correction is Mode.GAMING
        return w.pid in self._game_pids or self.rules.is_game(w)


def _normal_path(path: str) -> str:
    return path.replace("/", "\\").lower()
