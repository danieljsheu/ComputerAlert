"""Settings: a commented TOML file, parsed into plain dataclasses."""

import re
import tomllib
import wave
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

DEFAULT_TOML = """\
# comp-alert settings. Save this file and the app picks up the changes within
# a few seconds. If there is a mistake, the tray menu says so and the app keeps
# using the last good settings. Delete the file to get the defaults back.
#
# Write times as "20 sec", "5 min" or "2 hours".

[timings]
# Screen time before a break is due, in each mode.
normal_due = "40 min"
studying_due = "50 min"
gaming_due = "60 min"

# In Normal mode, start darkening after this long even if you never pause.
normal_max_wait = "10 min"

# No mouse or keyboard for this long counts as a natural pause.
pause_length = "20 sec"

# No mouse or keyboard for this long counts as a break and resets the timer.
break_reset = "5 min"

# How long a different app must stay in front before the mode changes.
mode_switch_delay = "3 min"

# How long the screen takes to go from normal to black.
fade_duration = "3 sec"

# Break length, and the longer break you earn after a long stretch.
break_length = "2 min"
long_break_length = "10 min"
long_break_after = "2 hours"

# How long "Finish this problem" waits before looking for a pause,
# and the length of the "more minutes" button (Escape does the same).
finish_problem_delay = "5 min"
snooze_length = "15 min"

# Give a firmer reminder after this long without a real break.
firm_reminder = "2 hours"

# Turn "On iPad" off if the PC has been asleep this long. It was probably left on.
ipad_off_after_sleep = "1 hour"

# The tray icon starts turning orange this long before a break is due.
orange_before_due = "15 min"

[app]
start_with_windows = false

# Use your own WAV file for the chime, for example 'C:\\Sounds\\bell.wav'
# (keep the single quotes). Leave empty for the built-in one.
chime_file = ''

[games]
# Programs that are always games. The screen never darkens while one of their
# windows is open and not minimised. "name.exe:text" only counts when the window
# title or program folder contains that text, because javaw.exe runs every
# Java program and not just Minecraft.
processes = [
    "RainbowSix.exe",
    "RainbowSix_BE.exe",
    "RainbowSix_EAC.exe",
    "Minecraft.Windows.exe",
    "javaw.exe:minecraft",
    "javaw.exe:Microsoft.4297127D64EC6",
]
# Full-screen programs in Steam, Epic and Ubisoft game folders count as games
# too. Those folders are found automatically. Add others here, in single quotes.
extra_folders = []

[studying]
# Programs, and words in the window title, that mean you are studying.
apps = ["Anki.exe", "Obsidian.exe", "Acrobat.exe", "AcroRd32.exe", "SumatraPDF.exe"]
title_keywords = ["GoodNotes", "lecture", "problem set", "homework", "textbook"]
"""

UNITS = {"sec": 1, "second": 1, "min": 60, "minute": 60, "hour": 3600}
FAST_MINIMUM = 2.0


class ConfigError(ValueError):
    """The settings file has a mistake. The message is shown to the user."""


@dataclass(frozen=True)
class Timings:
    """Every timing, in seconds."""

    normal_due: float
    studying_due: float
    gaming_due: float
    normal_max_wait: float
    pause_length: float
    break_reset: float
    mode_switch_delay: float
    fade_duration: float
    break_length: float
    long_break_length: float
    long_break_after: float
    finish_problem_delay: float
    snooze_length: float
    firm_reminder: float
    ipad_off_after_sleep: float
    orange_before_due: float

    def fast(self) -> "Timings":
        """Minutes become seconds, but nothing gets too short to work."""
        return Timings(
            *(max(FAST_MINIMUM, getattr(self, f.name) / 60) for f in fields(self))
        )


@dataclass(frozen=True)
class Settings:
    timings: Timings
    start_with_windows: bool
    chime_file: str
    games: tuple[str, ...]
    extra_folders: tuple[str, ...]
    study_apps: tuple[str, ...]
    study_keywords: tuple[str, ...]


def parse_duration(name: str, value: object) -> float:
    match = isinstance(value, str) and re.fullmatch(
        r"\s*(\d+(?:\.\d+)?)\s*([a-z]+?)s?\s*", value.lower()
    )
    if not match or match[2] not in UNITS:
        raise ConfigError(f'{name} should look like "20 sec", "5 min" or "2 hours"')
    seconds = float(match[1]) * UNITS[match[2]]
    if seconds <= 0:
        raise ConfigError(f"{name} must be more than zero")
    return seconds


def is_playable_wav(path: Path) -> bool:
    """Windows plays nothing, without saying so, if the file isn't a real WAV."""
    try:
        with wave.open(str(path), "rb") as sound:
            return sound.getnframes() > 0
    except (OSError, EOFError, wave.Error):
        return False


def format_duration(seconds: float) -> str:
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} sec"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


def parse(text: str) -> Settings:
    """Parse settings. Missing keys use the defaults; unknown keys are errors."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(str(error)) from None

    merged = tomllib.loads(DEFAULT_TOML)
    for section, values in data.items():
        if section not in merged or not isinstance(values, dict):
            raise ConfigError(f"unknown section or setting: {section}")
        for key, value in values.items():
            if key not in merged[section]:
                raise ConfigError(f"unknown setting: {key} in [{section}]")
            default = merged[section][key]
            if type(value) is not type(default) and section != "timings":
                raise ConfigError(f"{key} should be written like the default")
            if isinstance(value, list) and not all(isinstance(v, str) for v in value):
                raise ConfigError(f"{key} should be a list of quoted names")
            merged[section][key] = value

    for entry in merged["games"]["processes"] + merged["studying"]["apps"]:
        name = entry.partition(":")[0].lower()
        if not name.endswith(".exe") or "\\" in name or "/" in name:
            raise ConfigError(f'"{entry}" should be a program name like "game.exe"')

    return Settings(
        timings=Timings(
            **{k: parse_duration(k, v) for k, v in merged["timings"].items()}
        ),
        start_with_windows=merged["app"]["start_with_windows"],
        chime_file=merged["app"]["chime_file"],
        games=tuple(merged["games"]["processes"]),
        extra_folders=tuple(merged["games"]["extra_folders"]),
        study_apps=tuple(merged["studying"]["apps"]),
        study_keywords=tuple(merged["studying"]["title_keywords"]),
    )


@dataclass
class ConfigFile:
    """The settings file on disk. Keeps the last good settings if it breaks."""

    path: Path
    fast: bool = False
    error: str = ""
    settings: Settings = field(init=False)
    _stamp: tuple[int, int] | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self.settings = self._prepare(parse(DEFAULT_TOML))
        self.reload_if_changed()

    @property
    def trusted(self) -> bool:
        """False while these are fallback settings and not what the file says."""
        return self._stamp is not None and not self.error

    def reload_if_changed(self) -> bool:
        """Re-read the file if it was saved. True if anything changed."""
        try:
            if not self.path.exists():
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(DEFAULT_TOML, encoding="utf-8")
            info = self.path.stat()
            stamp = (info.st_mtime_ns, info.st_size)
            if stamp == self._stamp:
                return False
            text = self.path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            self._stamp = stamp
            self.error = "the file is not saved as UTF-8"
            return True
        except OSError:
            return False  # The editor may be mid-save, so try again next time.
        self._stamp = stamp
        try:
            self.settings = self._prepare(parse(text))
            self.error = ""
        except ConfigError as error:
            self.error = str(error)
        return True

    def _prepare(self, settings: Settings) -> Settings:
        if self.fast:
            return replace(settings, timings=settings.timings.fast())
        return settings
