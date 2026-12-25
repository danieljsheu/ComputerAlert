"""The tray icon and its menu."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .config import format_duration
from .engine import Engine, Mode, Phase

GREEN = (76, 175, 92)
ORANGE = (240, 140, 40)
STEPS = 20  # shades between green and orange


def icon_color(orange: float) -> QColor:
    return QColor(*(round(g + (o - g) * orange) for g, o in zip(GREEN, ORANGE)))


def make_icon(color: QColor) -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(4, 4, 56, 56)
    painter.end()
    return QIcon(pixmap)


def status_text(engine: Engine) -> str:
    mode = "On iPad" if engine.on_ipad else engine.mode.capitalize()
    if engine.phase is Phase.DUE:
        return f"{mode}: break due, waiting for a good moment"
    if engine.phase is Phase.WORKING:
        if engine.waiting_for_match:
            return f"{mode}: break after this match"
        return f"{mode}: break in {format_duration(engine.time_left)}"
    return f"{mode}: break time"


def switching_text(engine: Engine) -> str:
    pending = engine.pending_mode
    return f"Switching to {pending.capitalize()} soon" if pending else ""


class Tray(QSystemTrayIcon):
    def __init__(
        self, engine: Engine, *, on_correct, on_ipad, on_settings, on_quit
    ) -> None:
        super().__init__()
        self._engine = engine
        self._shade = -1
        self.menu = QMenu()

        self.status = self.menu.addAction("")
        self.status.setEnabled(False)
        self.switching = self.menu.addAction("")
        self.switching.setEnabled(False)
        self.problem = self.menu.addAction("")
        self.problem.setVisible(False)
        self.problem.triggered.connect(on_settings)
        self.menu.addSeparator()

        self.app_name = self.menu.addAction("")
        self.app_name.setEnabled(False)
        group = QActionGroup(self.menu)
        self.modes: dict[Mode, QAction] = {}
        for mode in (Mode.NORMAL, Mode.STUDYING, Mode.GAMING):
            action = self.menu.addAction(mode.capitalize())
            action.setCheckable(True)
            action.triggered.connect(lambda _=False, m=mode: on_correct(m))
            group.addAction(action)
            self.modes[mode] = action
        self.forget = self.menu.addAction("Forget my correction")
        self.forget.triggered.connect(lambda: on_correct(None))
        self.menu.addSeparator()

        self.ipad = self.menu.addAction("On iPad")
        self.ipad.setCheckable(True)
        self.ipad.triggered.connect(on_ipad)
        self.menu.addSeparator()
        self.menu.addAction("Open settings").triggered.connect(on_settings)
        self.menu.addAction("Quit").triggered.connect(on_quit)
        self.setContextMenu(self.menu)

    def refresh(self, app: str, app_mode: Mode, corrected: bool, error: str) -> None:
        """app_mode is what the named app counts as, which engine.mode can lag."""
        engine = self._engine
        shade = round(engine.orange * STEPS)
        if shade != self._shade:
            self._shade = shade
            self.setIcon(make_icon(icon_color(shade / STEPS)))

        status = status_text(engine)
        if self.status.text() != status:
            self.status.setText(status)
        tip = f"{status}\nSettings file has a mistake" if error else status
        if self.toolTip() != tip:
            self.setToolTip(tip)

        switching = switching_text(engine)
        self.switching.setText(switching)
        self.switching.setVisible(bool(switching))
        self.problem.setVisible(bool(error))
        self.problem.setText(f"Settings mistake: {error[:80]}")
        self.app_name.setText(f"Mode for {app}:" if app else "Mode:")
        self.modes[app_mode].setChecked(True)
        for action in self.modes.values():
            action.setEnabled(bool(app) and not engine.on_ipad)
        self.forget.setVisible(corrected and not engine.on_ipad)
        self.ipad.setChecked(engine.on_ipad)
