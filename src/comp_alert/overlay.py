"""The dark screen, its message and choices, and the small firm reminder.

The look: a round cartoon panda asleep in the dark, with soft round lettering
centred under it. Its Zs drift while the timer runs and stop when it's paused.

The fade moves one shade at a time. A timer checks often enough to look smooth,
but the screen is only redrawn when the shade has really changed.
"""

import time
from importlib.resources import files

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QPainter,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .config import format_duration
from .engine import Engine, Phase

FLOATING = (
    Qt.WindowType.Tool
    | Qt.WindowType.FramelessWindowHint
    | Qt.WindowType.WindowStaysOnTopHint
    | Qt.WindowType.WindowDoesNotAcceptFocus
    | Qt.WindowType.NoDropShadowWindowHint
)
CLICK_THROUGH = Qt.WindowType.WindowTransparentForInput

SHADES = 255  # opacity levels Windows can show
FRAME_MS = 16
# The message is fully visible this far into the fade.
PANEL_VISIBLE_AT = 0.3
# When a break ends or you close it, light comes back over this many seconds.
LIFT_SECONDS = 0.7
# After you choose something, the reply stays this long on the cleared screen.
REPLY_SECONDS = 2.2
# Wide enough for every message, so nothing shifts when the words change.
CONTENT_WIDTH = 720
# How far the shadow around the message spreads before it disappears.
SHADOW = 150

ASSETS = files("comp_alert") / "assets"
MILK = "#e0dadb"  # the panda's white
QUIET = "#949099"
SLEEPY = "#7fb6da"  # the Zs
SLEEPY_BRIGHT = "#a9d3ee"

STYLE = f"""
* {{ font-family: "Fredoka", "Segoe UI"; }}
QLabel {{ color: {QUIET}; font-size: 17px; }}
QLabel#sentence {{ color: {MILK}; font-size: 31px; }}
QPushButton {{
    color: {SLEEPY_BRIGHT}; background: #1b2932; border: none;
    border-radius: 21px; padding: 9px 22px; min-height: 26px; font-size: 18px;
}}
QPushButton:hover {{ color: #0c1a24; background: {SLEEPY}; }}
QPushButton:pressed {{ color: #0c1a24; background: {MILK}; }}
QPushButton#skip {{ color: {MILK}; background: #26242c; }}
QPushButton#skip:hover {{ background: #45424f; }}
QPushButton#skip:pressed {{ color: #0c1a24; background: {MILK}; }}
QPushButton#start {{ color: #0c1a24; background: {SLEEPY}; padding: 9px 30px; }}
QPushButton#start:hover {{ background: {SLEEPY_BRIGHT}; }}
QPushButton#start:pressed {{ background: {MILK}; }}
"""


def ease(t: float) -> float:
    """Start and finish gently instead of at full speed."""
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def countdown_text(seconds: float) -> str:
    whole = max(0, round(seconds))
    return f"{whole // 60}:{whole % 60:02}"


def in_words(seconds: float, more: str = "") -> str:
    """ "15 minutes", or "15 more minutes". Uneven times become "1 h 30 min"."""
    if seconds < 60:
        count, unit = round(seconds), "second"
    elif seconds < 3600:
        count, unit = round(seconds / 60), "minute"
    else:
        return " ".join(filter(None, (format_duration(seconds), more)))
    return " ".join(filter(None, (str(count), more, unit + "s" * (count != 1))))


class Panda(QWidget):
    # Which Zs show, second by second.
    BREATHS = (("z1",), ("z1", "z2"), ("z2",), ())

    def __init__(self, width: int) -> None:
        super().__init__()
        self._svg = QSvgRenderer((ASSETS / "panda.svg").read_bytes())
        self._zs: tuple[str, ...] = ("z1", "z2")
        box = self._svg.viewBoxF()
        self._box, self._scale = box, width / box.width()
        self.setFixedSize(QSize(width, round(box.height() * self._scale)))

    def show_zs(self, zs: tuple[str, ...]) -> None:
        if zs != self._zs:
            self._zs = zs
            self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for part in ("panda", *self._zs):
            bounds = self._svg.boundsOnElement(part)
            where = QRectF(
                (bounds.x() - self._box.x()) * self._scale,
                (bounds.y() - self._box.y()) * self._scale,
                bounds.width() * self._scale,
                bounds.height() * self._scale,
            )
            self._svg.render(painter, part, where)


class Countdown(QWidget):
    """The time left. Every digit gets equal room, so the numbers don't wobble."""

    def __init__(self) -> None:
        super().__init__()
        self.text = ""
        self._font = QFont("Fredoka")
        self._font.setPixelSize(58)
        metrics = QFontMetricsF(self._font)
        self._digit = max(metrics.horizontalAdvance(d) for d in "0123456789")
        self._colon = metrics.horizontalAdvance(":") * 1.4
        self.setFixedHeight(round(metrics.height()))

    def show_time(self, text: str) -> None:
        if text != self.text:
            self.text = text
            self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setFont(self._font)
        painter.setPen(QColor(MILK))
        widths = [self._colon if c == ":" else self._digit for c in self.text]
        x = (self.width() - sum(widths)) / 2
        for character, width in zip(self.text, widths):
            cell = QRectF(x, 0, width, self.height())
            painter.drawText(cell, Qt.AlignmentFlag.AlignCenter, character)
            x += width


def load_font() -> None:
    if "Fredoka" not in QFontDatabase.families():
        data = (ASSETS / "Fredoka.ttf").read_bytes()
        QFontDatabase.addApplicationFontFromData(data)


class Layer(QWidget):
    """A plain black window covering one monitor."""

    def __init__(self, screen) -> None:
        super().__init__(None, FLOATING | CLICK_THROUGH)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        palette = self.palette()
        palette.setColor(self.backgroundRole(), QColor("black"))
        self.setPalette(palette)
        self.setAutoFillBackground(True)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())


class Panel(QWidget):
    """The panda, the timer and the choices, on the main monitor."""

    def __init__(self, engine: Engine, on_choice) -> None:
        super().__init__(None, FLOATING | CLICK_THROUGH)
        load_font()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setStyleSheet(STYLE)
        self._engine = engine
        self._shadow = QPixmap()

        self.panda = Panda(500)
        self.sentence = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.sentence.setObjectName("sentence")
        self.countdown = Countdown()
        self.note = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)

        def button(text, choice, name=""):
            made = QPushButton(text)
            made.setObjectName(name)
            made.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            made.setCursor(Qt.CursorShape.PointingHandCursor)
            made.clicked.connect(lambda: on_choice(choice))
            return made

        self.start = button("Start break", self.choose_start, "start")
        self.match = button("Finish this match", self.choose_match)
        self.problem = button("Finish this problem", self.choose_problem)
        self.more = button("", self.choose_more)
        self.skip = button("Skip this break", self.choose_skip, "skip")

        choices = QHBoxLayout()
        choices.setSpacing(12)
        choices.addStretch()
        for each in (self.match, self.problem, self.more):
            choices.addWidget(each)
        choices.addStretch()

        # Everything below the sentence. A reply hides it but keeps its space, so
        # the panda doesn't jump.
        middle = Qt.AlignmentFlag.AlignHCenter
        self.controls = QWidget()
        policy = self.controls.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.controls.setSizePolicy(policy)
        controls = QVBoxLayout(self.controls)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(0)
        controls.addWidget(self.countdown)
        controls.addSpacing(4)
        controls.addWidget(self.note)
        controls.addSpacing(24)
        controls.addWidget(self.start, alignment=middle)
        controls.addSpacing(12)
        controls.addLayout(choices)
        controls.addSpacing(12)
        controls.addWidget(self.skip, alignment=middle)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(SHADOW, SHADOW, SHADOW, SHADOW)
        self.setMinimumWidth(CONTENT_WIDTH + 2 * SHADOW)
        layout.setSpacing(0)
        layout.addWidget(self.panda, alignment=middle)
        layout.addSpacing(26)
        layout.addWidget(self.sentence)
        layout.addSpacing(4)
        layout.addWidget(self.controls)
        layout.addStretch()

    # Each choice does what it says and returns a reply that says what's next.

    def choose_start(self) -> str:
        self._engine.start_break()
        return ""  # The countdown starting is the reply.

    def choose_match(self) -> str:
        self._engine.finish_match()
        return "Okay, finish your match.\nYour break starts when you leave the game."

    def choose_problem(self) -> str:
        self._engine.finish_problem()
        delay = in_words(self._engine.timings.finish_problem_delay)
        return f"Okay, finish your problem.\nI'll look for a pause in {delay}."

    def choose_more(self) -> str:
        self._engine.snooze()
        return f"Okay, {in_words(self._engine.timings.snooze_length, 'more')}."

    def choose_skip(self) -> str:
        self._engine.skip()
        return f"Break skipped.\nThe next one is in {in_words(self._engine.time_left)}."

    def show_reply(self, reply: str) -> None:
        self.sentence.setText(reply)
        self.controls.hide()
        self.panda.show_zs(("z1", "z2"))

    def refresh(self) -> None:
        engine = self._engine
        self.controls.show()
        dark = engine.phase is Phase.BREAK
        left = engine.remaining if dark else engine.break_seconds
        self.countdown.show_time(countdown_text(left))
        if not dark or engine.awaiting_start:
            self.panda.show_zs(("z1", "z2"))
        elif engine.countdown_paused:
            self.panda.show_zs(())
        else:
            breath = -round(left) % len(Panda.BREATHS)
            self.panda.show_zs(Panda.BREATHS[breath])

        if engine.firm:
            stretch = format_duration(engine.stretch)
            self.sentence.setText(
                f"You've been going for {stretch}.\nPlease step away from the screen."
            )
        else:
            self.sentence.setText("Look at something far away")

        if engine.on_ipad:
            note = "Put the iPad down, then start your break."
        elif dark and engine.countdown_paused:
            note = "Paused while you use the mouse or keyboard."
        else:
            note = "The timer runs while you leave the mouse and keyboard alone."
        self.note.setText(note)

        self.more.setText(f"{in_words(engine.timings.snooze_length, 'more')} (Esc)")
        self.start.setVisible(engine.on_ipad)
        self.match.setVisible(engine.game_running)

    def place(self) -> None:
        self.adjustSize()
        area = QGuiApplication.primaryScreen().geometry()
        self.move(area.center() - self.rect().center())

    def paintEvent(self, _event) -> None:
        if self._shadow.size() != self.size():
            self._shadow = soft_shadow(self.width(), self.height(), SHADOW)
        QPainter(self).drawPixmap(0, 0, self._shadow)


def soft_shadow(width: int, height: int, spread: int) -> QPixmap:
    """Black in the middle, melting to nothing at the edges."""
    step = 10  # worked out small, then smoothly enlarged
    small = QImage(width // step, height // step, QImage.Format.Format_ARGB32)
    for y in range(small.height()):
        for x in range(small.width()):
            px, py = (x + 0.5) * step, (y + 0.5) * step
            dx = max(spread - px, px - (width - spread), 0)
            dy = max(spread - py, py - (height - spread), 0)
            solid = ease(1 - (dx * dx + dy * dy) ** 0.5 / (spread - step))
            small.setPixelColor(x, y, QColor(0, 0, 0, round(255 * solid)))
    return QPixmap.fromImage(
        small.scaled(
            width,
            height,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    )


class Overlay:
    def __init__(self, engine: Engine, on_change, clock=time.monotonic) -> None:
        self._engine = engine
        self._clock = clock
        self.layers: dict = {}  # QScreen -> Layer
        self._on_change = on_change
        self._reply = ""
        self.panel = Panel(engine, self._choose)
        # Draw it once now, so the first fade doesn't stutter.
        self.panel.refresh()
        self.panel.adjustSize()
        self.panel.grab()
        self.visible = False
        self._shade = 0.0  # how dark the monitors are now, 0 to 1
        self._panel_shade = 0.0
        self._lift_started: float | None = None
        self._lift_from = (0.0, 0.0)
        self._frames = QTimer(interval=FRAME_MS)
        self._frames.setTimerType(Qt.TimerType.PreciseTimer)
        self._frames.timeout.connect(self.frame)
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._screens_changed)
        app.screenRemoved.connect(self._screens_changed)
        app.primaryScreenChanged.connect(self._screens_changed)

    def refresh(self) -> None:
        """Make the windows match the engine."""
        if not self._engine.overlay_up:
            self._lift()
            return
        self._lift_started = None
        self._reply = ""
        if not self.visible:
            self.visible = True
            self._sync_layers()
            self._show_shades(0.0, 0.0)
        self.panel.refresh()
        self.panel.place()
        for screen, layer in self.layers.items():
            if layer.geometry() != screen.geometry():
                layer.setGeometry(screen.geometry())
        self.frame()
        self._set_clickable()
        self.panel.show()
        self.panel.raise_()
        if self._engine.phase is Phase.FADING:
            self._frames.start()

    def escape(self) -> None:
        """Escape is the same as asking for more time."""
        if self._engine.overlay_up:
            self._choose(self.panel.choose_more)

    def _choose(self, choice) -> None:
        self._reply = choice()
        self._on_change()

    def frame(self) -> None:
        """One step of the fade, or of the light coming back."""
        if self._lift_started is not None:
            self._lift_frame(self._clock() - self._lift_started)
            return
        progress = self._engine.darkness_at(self._clock())
        self._show_shades(ease(progress), ease(progress / PANEL_VISIBLE_AT))
        if progress >= 1.0:
            self._frames.stop()

    def _lift_frame(self, elapsed: float) -> None:
        """The monitors clear at once. A reply stays a little longer."""
        shade, panel_shade = self._lift_from
        hold = 0.0
        if self._reply:
            hold = REPLY_SECONDS
            # If you chose before the message had fully appeared, finish showing it.
            panel_shade += (1.0 - panel_shade) * ease(elapsed / 0.2)
        if elapsed >= hold + LIFT_SECONDS:
            self.hide()
            return
        self._show_shades(
            shade * (1.0 - ease(elapsed / LIFT_SECONDS)),
            panel_shade * (1.0 - ease((elapsed - hold) / LIFT_SECONDS)),
        )

    def hide(self) -> None:
        """Clear the screen immediately."""
        self._frames.stop()
        self._lift_started = None
        self._shade = self._panel_shade = 0.0  # The next fade starts from clear.
        self.visible = False
        self.panel.hide()
        for layer in self.layers.values():
            layer.close()
            layer.deleteLater()
        self.layers.clear()

    def _lift(self) -> None:
        """Let the light back in gently. The PC is usable straight away."""
        if not self.visible or self._lift_started is not None:
            return
        self._lift_started = self._clock()
        self._lift_from = (self._shade, self._panel_shade)
        if self._reply:
            self.panel.show_reply(self._reply)
        for window in (self.panel, *self.layers.values()):
            _set_click_through(window, True)
        self._frames.start()

    def _show_shades(self, shade: float, panel_shade: float) -> None:
        shade = round(shade * SHADES) / SHADES
        panel_shade = round(panel_shade * SHADES) / SHADES
        if shade != self._shade or shade == 0:
            self._shade = shade
            for layer in self.layers.values():
                layer.setWindowOpacity(shade)
        if panel_shade != self._panel_shade or panel_shade == 0:
            self._panel_shade = panel_shade
            self.panel.setWindowOpacity(panel_shade)

    def _set_clickable(self) -> None:
        dark = self._engine.phase is Phase.BREAK
        for layer in self.layers.values():
            # Clicks reach your apps during the fade, but not once it's black.
            if _set_click_through(layer, not dark) and dark:
                layer.raise_()  # Back above the taskbar, if it was clicked.
        _set_click_through(self.panel, self._panel_shade < 1.0)

    def _screens_changed(self, _screen=None) -> None:
        if self.visible:
            # Let Qt finish updating its own list of monitors first.
            QTimer.singleShot(0, self._resync)

    def _resync(self) -> None:
        if self.visible:
            self._sync_layers()
            self.refresh()

    def _sync_layers(self) -> None:
        screens = QGuiApplication.screens()
        for screen in [s for s in self.layers if s not in screens]:
            layer = self.layers.pop(screen)
            layer.close()
            layer.deleteLater()
        for screen in screens:
            if screen not in self.layers:
                layer = self.layers[screen] = Layer(screen)
                layer.setWindowOpacity(self._shade)
                layer.show()


def _set_click_through(widget: QWidget, on: bool) -> bool:
    """True if this changed anything."""
    window = widget.windowHandle()
    if not window or bool(window.flags() & CLICK_THROUGH) == on:
        return False
    window.setFlag(CLICK_THROUGH, on)
    widget.update()  # Windows ignores the change until the window is redrawn.
    return True


class FirmReminder(QWidget):
    """A small silent message in the corner. Click it, or wait, to close it."""

    SECONDS = 12

    def __init__(self) -> None:
        super().__init__(None, FLOATING)
        load_font()
        self.setObjectName("reminder")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setStyleSheet(STYLE + "QWidget#reminder { background: black; }")
        self._title = QLabel()
        self._title.setStyleSheet(f"color: {MILK}; font-size: 20px;")
        layout = QGridLayout(self)
        layout.setContentsMargins(14, 14, 26, 14)
        layout.setHorizontalSpacing(18)
        layout.setVerticalSpacing(2)
        layout.addWidget(Panda(170), 0, 0, 2, 1)
        layout.addWidget(self._title, 0, 1, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(
            QLabel("Rest your eyes at the next good moment."),
            1,
            1,
            Qt.AlignmentFlag.AlignTop,
        )
        self._timer = QTimer(self, singleShot=True, interval=self.SECONDS * 1000)
        self._timer.timeout.connect(self.hide)

    def show_for(self, stretch: float) -> None:
        self._title.setText(f"{format_duration(stretch)} without a break")
        self.adjustSize()
        corner = QGuiApplication.primaryScreen().availableGeometry().bottomRight()
        self.move(corner - self.rect().bottomRight() - QPoint(16, 16))
        self.show()
        self._timer.start()

    def mousePressEvent(self, _event) -> None:
        self.hide()
