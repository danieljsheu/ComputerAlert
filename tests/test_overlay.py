"""The overlay on three pretend monitors of different sizes and scaling.

Runs in a separate process because Qt reads the monitor layout only at startup.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

SCREENS = [
    {"name": "main", "x": 0, "y": 0, "width": 2560, "height": 1440, "dpr": 1},
    {"name": "right", "x": 2560, "y": -61, "width": 1707, "height": 1067, "dpr": 1.5},
    {"name": "left", "x": -1080, "y": 0, "width": 1080, "height": 1920, "dpr": 1},
]

SCRIPT = """
from dataclasses import replace
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication
from comp_alert.config import DEFAULT_TOML, parse
from comp_alert.engine import Engine, Mode, Snapshot
from comp_alert.overlay import CLICK_THROUGH, Overlay

qt = QApplication([])
screens = QGuiApplication.screens()
assert len(screens) == 3, screens
# A slow fade, so single shades can be told apart.
timings = replace(parse(DEFAULT_TOML).timings, fade_duration=60)
engine = Engine(timings, 0)
clock = [0.0]
overlay = Overlay(engine, lambda: overlay.refresh(), clock=lambda: clock[0])
panel = overlay.panel

def see(now, idle, **kwargs):
    clock[0] = now
    engine.tick(Snapshot(now, idle, **kwargs))
    overlay.refresh()

def layers_match():
    return {l.geometry().getRect() for l in overlay.layers.values()} == {
        s.geometry().getRect() for s in QGuiApplication.screens()}

def click_through(widget):
    return bool(widget.windowHandle().flags() & CLICK_THROUGH)

for now in range(60, 2460, 60):
    see(now, 0)
assert not overlay.layers and not panel.isVisible()

see(2460, 20)
assert engine.phase == "fading" and layers_match()
see(2490, 50)
assert {round(l.windowOpacity(), 2) for l in overlay.layers.values()} == {0.5}

# Between ticks, the fade never jumps by more than one of Windows' 255 shades.
shades = []
for step in range(30 * 62):
    clock[0] = 2490 + step / 62
    overlay.frame()
    shades.append(round(overlay.panel.windowOpacity() and
        next(iter(overlay.layers.values())).windowOpacity() * 255))
assert max(b - a for a, b in zip(shades, shades[1:])) == 1, shades
assert shades == sorted(shades) and shades[-1] >= 254
see(2510, 70)
assert all(click_through(l) for l in overlay.layers.values())
assert not click_through(panel)
off = QGuiApplication.primaryScreen().geometry().center() - panel.geometry().center()
assert off.manhattanLength() <= 2
assert panel.match.isHidden() and panel.start.isHidden()

see(2520, 80)
assert engine.phase == "break" and layers_match()
assert all(l.windowOpacity() == 1 for l in overlay.layers.values())
assert not any(click_through(l) for l in overlay.layers.values())
see(2530, 90)
assert panel.countdown.text == "1:50" and panel.panda._zs
see(2531, 0)
assert panel.countdown.text == "1:50" and not panel.panda._zs

# One monitor goes away, then comes back.
gone = screens[2]
real = QGuiApplication.screens
QGuiApplication.screens = staticmethod(lambda: [s for s in real() if s != gone])
overlay._resync()
assert len(overlay.layers) == 2 and layers_match()
QGuiApplication.screens = real
overlay._resync()
assert len(overlay.layers) == 3 and layers_match()

panel.more.click()
assert all(click_through(w) for w in (panel, *overlay.layers.values()))
clock[0] += 0.35
overlay.frame()
assert {round(l.windowOpacity(), 1) for l in overlay.layers.values()} == {0.5}
assert panel.sentence.text() == "Okay, 15 more minutes." and panel.controls.isHidden()

# The monitors clear right away; the reply stays long enough to read.
clock[0] += 0.4
overlay.frame()
assert all(l.windowOpacity() == 0 for l in overlay.layers.values())
assert panel.windowOpacity() == 1
clock[0] += 2.2
overlay.frame()
assert not overlay.layers and not panel.isVisible()
assert engine.phase == "working" and engine.time_left == 900
print("ok")
"""


def test_overlay_covers_every_monitor(tmp_path):
    for screen in SCREENS:
        screen.update(logicalDpi=96, logicalBaseDpi=96)
    (tmp_path / "screens.json").write_text(json.dumps({"screens": SCREENS}))
    src = Path(__file__).parent.parent / "src"
    env = os.environ | {
        "QT_QPA_PLATFORM": "offscreen:configfile=screens.json",
        "PYTHONPATH": str(src),
    }
    result = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.stdout.strip() == "ok", result.stderr
