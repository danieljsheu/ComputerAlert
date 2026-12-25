import os
from pathlib import Path

import pytest

import comp_alert
from comp_alert.config import (
    DEFAULT_TOML,
    ConfigError,
    ConfigFile,
    format_duration,
    is_playable_wav,
    parse,
    parse_duration,
)


def test_defaults_match_the_spec():
    t = parse(DEFAULT_TOML).timings
    assert (t.normal_due, t.studying_due, t.gaming_due) == (2400, 3000, 3600)
    assert (t.normal_max_wait, t.pause_length, t.break_reset) == (600, 20, 300)
    assert (t.mode_switch_delay, t.fade_duration) == (180, 3)
    assert (t.break_length, t.long_break_length) == (120, 600)
    assert (t.long_break_after, t.firm_reminder) == (7200, 7200)
    assert (t.finish_problem_delay, t.snooze_length) == (300, 900)
    assert parse(DEFAULT_TOML).start_with_windows is False


@pytest.mark.parametrize(
    "text, seconds",
    [("20 sec", 20), ("5min", 300), ("2 Hours", 7200), ("1.5 hours", 5400)],
)
def test_durations(text, seconds):
    assert parse_duration("x", text) == seconds


@pytest.mark.parametrize("bad", ["", "5", "5 days", "0 min", "-1 min", 5, True])
def test_bad_durations(bad):
    with pytest.raises(ConfigError, match="x "):
        parse_duration("x", bad)


@pytest.mark.parametrize(
    "seconds, text",
    [(20, "20 sec"), (120, "2 min"), (3599, "1 h"), (7800, "2 h 10 min")],
)
def test_format_duration(seconds, text):
    assert format_duration(seconds) == text


def test_missing_settings_use_defaults():
    settings = parse('[timings]\nnormal_due = "30 min"')
    assert settings.timings.normal_due == 1800
    assert settings.timings.studying_due == 3000


@pytest.mark.parametrize(
    "text",
    [
        "[timings",
        "[timings]\nnormal_deu = '4 min'",
        "[nope]\na = 1",
        "[app]\nstart_with_windows = 'yes'",
        "[games]\nprocesses = [1]",
    ],
)
def test_mistakes_are_reported(text):
    with pytest.raises(ConfigError):
        parse(text)


def test_fast_turns_minutes_into_seconds_with_a_floor():
    t = parse(DEFAULT_TOML).timings.fast()
    assert (t.normal_due, t.normal_max_wait, t.long_break_after) == (40, 10, 120)
    assert (t.pause_length, t.fade_duration) == (2, 2)


def save(path, text):
    before = path.stat().st_mtime_ns
    path.write_text(text, encoding="utf-8")
    os.utime(path, ns=(before + 10**9, before + 10**9))


def test_file_is_created_and_reloaded(tmp_path):
    path = tmp_path / "comp-alert" / "settings.toml"
    config = ConfigFile(path)
    assert path.read_text(encoding="utf-8") == DEFAULT_TOML
    assert not config.reload_if_changed()

    save(path, '[timings]\nnormal_due = "7 min"')
    assert config.reload_if_changed()
    assert config.settings.timings.normal_due == 420


def test_broken_file_keeps_the_last_good_settings(tmp_path):
    path = tmp_path / "settings.toml"
    config = ConfigFile(path)
    save(path, '[timings]\nnormal_due = "7 min"')
    config.reload_if_changed()
    save(path, "[timings")
    assert config.reload_if_changed()
    assert config.error
    assert config.settings.timings.normal_due == 420
    save(path, "")
    config.reload_if_changed()
    assert not config.error


def test_file_saved_by_notepad_with_a_bom(tmp_path):
    path = tmp_path / "settings.toml"
    path.write_text('[timings]\nnormal_due = "7 min"', encoding="utf-8-sig")
    assert ConfigFile(path).settings.timings.normal_due == 420


@pytest.mark.parametrize(
    "text",
    [
        "[games]\nprocesses = ['C:\\Games\\foo.exe']",
        "[games]\nprocesses = ['foo']",
        "[studying]\napps = ['C:/Apps/Anki.exe']",
    ],
)
def test_program_entries_must_be_names(text):
    with pytest.raises(ConfigError, match="program name"):
        parse(text)


def test_settings_are_not_trusted_while_the_file_is_broken(tmp_path):
    path = tmp_path / "settings.toml"
    path.write_text("[app]\nstart_with_windows = tru", encoding="utf-8")
    config = ConfigFile(path)
    assert not config.trusted
    save(path, "[app]\nstart_with_windows = true")
    config.reload_if_changed()
    assert config.trusted
    assert config.settings.start_with_windows


def test_only_real_wav_files_are_playable(tmp_path):
    fake = tmp_path / "song.wav"
    fake.write_bytes(b"ID3 this is really an mp3")
    assert not is_playable_wav(fake)
    assert not is_playable_wav(tmp_path / "missing.wav")
    assert is_playable_wav(Path(comp_alert.__file__).parent / "assets/chime.wav")
