# comp-alert

Eyes hurt from staring at a screen all day?

Comp-Alert is a Windows tray app that gets you to rest your eyes without interrupting you
mid-task. Instead of a strict timer, it waits for a good stopping point, then
gently darkens the screen.

- The tray icon goes from green to orange as a break gets closer. Nothing pops
  up and nothing makes a sound.
- Once a break is due, it waits until you pause or leave your game. Then every
  monitor fades to black with a soft jingle, a sleeping panda and a countdown.
- The countdown only runs while you leave the mouse and keyboard alone. The
  panda's Zs stop when it's paused. The screen comes back when it's over, without
  a sound.
- Not a good time? Choose "Finish this match", "Finish this problem", "15 more
  minutes" or "Skip this break", and the app tells you when it will be back. Escape
  always closes the dark screen and gives you 15 more minutes.

This is still a work in progress. Testing is ongoing, and advice is always welcome to make it better!

## Install

You need Windows 10 or 11 and [Python 3.12 or newer](https://www.python.org/downloads/).
In PowerShell, from this folder:

```powershell
py -m venv .venv
.venv\Scripts\pip install .
.venv\Scripts\comp-alert
```

The icon may start in the hidden tray area (the ^ arrow). Drag it onto the
taskbar to keep it in view.

To see a full cycle in about a minute, quit the app from the tray and run
`.venv\Scripts\comp-alert --fast`. **Keep moving the mouse for about 40 seconds,
then let go.** Minutes become seconds, so if you leave the PC alone for 5 seconds
before then, it counts as a break and the timer starts over. Nothing goes below
2 seconds, so the break is very short.

To add a panda icon to your desktop and Start menu:

```powershell
powershell -ExecutionPolicy Bypass -File create-shortcut.ps1
```

Opening the icon while the app is already running does nothing, so look for the
green dot in the tray.

If you move this folder, delete `.venv`, repeat the install steps, run that script
again, and open the app once so starting with Windows points to the new place.

To start it with Windows, set `start_with_windows = true` in the settings. Set it
back to `false` and let the app pick that up before you delete this folder.

## Modes

| Mode | When | How it behaves |
|---|---|---|
| Gaming | A program on the games list, or a full-screen program in a Steam, Epic or Ubisoft folder | Never darkens the screen |
| Studying | An app or window title on your study list | Darkens only at a pause |
| Normal | Everything else | Darkens at a pause, or after `normal_max_wait` |

If the mode is wrong, click the right one in the tray menu. The app remembers it
for that program, so correcting a browser affects every site you open in it.

**On iPad:** turn this on in the tray menu when you study on a tablet. An idle PC
no longer counts as a break, and the PC won't go to sleep by itself. When a break
is due, the PC chimes and goes dark. Press "Start break" when you put the iPad
down, which also turns the toggle off. In case you forget it, the PC may sleep again
once you haven't touched it for `firm_reminder`.

## Settings

Choose "Open settings" in the tray menu, or edit
`%APPDATA%\comp-alert\settings.toml`. Changes apply a few seconds after you save.

| Setting | Default | What it does |
|---|---|---|
| `normal_due` | 40 min | Screen time before a break is due in Normal mode |
| `studying_due` | 50 min | The same, in Studying mode |
| `gaming_due` | 60 min | The same, in Gaming mode |
| `normal_max_wait` | 10 min | In Normal mode, darken after this long even without a pause |
| `pause_length` | 20 sec | No input for this long is a natural pause |
| `break_reset` | 5 min | No input for this long counts as a break |
| `mode_switch_delay` | 3 min | How long another app must be in front before the mode changes |
| `fade_duration` | 3 sec | How long the screen takes to go black |
| `break_length` | 2 min | Length of a break |
| `long_break_length` | 10 min | Length of a break after a long stretch |
| `long_break_after` | 2 hours | How long a stretch earns the longer break |
| `finish_problem_delay` | 5 min | How long "Finish this problem" waits before looking for a pause |
| `snooze_length` | 15 min | Length of the "more" button and Escape |
| `firm_reminder` | 2 hours | Give a firmer reminder after this long without a break |
| `ipad_off_after_sleep` | 1 hour | Turn "On iPad" off if the PC slept this long |
| `orange_before_due` | 15 min | When the icon starts turning orange |
| `start_with_windows` | false | Start when you sign in |
| `chime_file` | empty | Your own WAV file for the chime |
| `processes` | Siege, Minecraft | Programs that are always games |
| `extra_folders` | empty | More folders that hold games |
| `apps`, `title_keywords` | a few examples | What counts as studying |

## Good to know

- Skipping or finishing something first delays the next reminder but doesn't count
  as a break, so the firm reminder and the longer break still happen.
- Moving the mouse never cancels a break. During the short fade, clicks still reach
  your apps, so you can pause a video. After that it only pauses the countdown. To
  put a break off, use the choices on screen or press Escape.
- Typing reaches your apps even when the screen is black, because the app never takes
  keyboard focus away from what you were doing.
- The screen won't darken while a game window is open anywhere, even behind
  another window or on another monitor. Minimise or close the game to allow it.
- Windows doesn't count videos or controller input as activity, so 5 minutes of
  either looks like a break and resets the timer.

## Privacy and anti-cheat

Everything stays on your PC. There is no network code, no telemetry and no log
file. The app checks window titles against your study list, then forgets them. It
saves only your settings and the program names you've corrected.

The app asks Windows for the kind of basic facts Task Manager shows. It doesn't
inject code, read another program's memory, use input hooks or draw over a visible
game. Games listed by plain name, like Rainbow Six Siege, are recognised from
Windows' process list and never opened. For Java programs, and full-screen programs
that aren't on the list, it asks Windows for the program's folder, which briefly
opens a limited, query-only handle to them. No one can promise how an anti-cheat will react, but this avoids
the things they look for.

While the dark screen is up, the app reserves the Escape key through Windows'
normal shortcut system and releases it as soon as the screen clears. If another
program already owns that shortcut, the app checks whether Escape is pressed
instead, and only while the dark screen is up.

## Development

```powershell
.venv\Scripts\pip install -e .[dev]
.venv\Scripts\python -m pytest
```

`engine.py` (break logic) and `classify.py` (mode detection) are plain Python
with no Windows or UI code. `win32.py` is the only file that talks to Windows, and
`tools/` holds the scripts that generate the jingle and the icon.

A planned iPad link would tell the PC when GoodNotes opens or closes. It can call
`Engine.set_on_ipad()`, the same as the tray toggle does.

## License

[MIT](LICENSE). The bundled [Fredoka](https://github.com/hafontia/Fredoka-One) font
is under the [SIL Open Font License](src/comp_alert/assets/Fredoka-LICENSE.txt).
