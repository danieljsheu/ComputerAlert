"""Generates src/comp_alert/assets/icon.ico: the panda's face on a blue disc."""

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
ASSETS = Path(__file__).parent.parent / "src/comp_alert/assets"


def draw(size: int) -> bytes:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#7fb6da"))
    painter.drawEllipse(QRectF(0, 0, size, size))
    bounds = panda.boundsOnElement("head")
    width = size * 0.84
    height = width * bounds.height() / bounds.width()
    spot = QRectF((size - width) / 2, (size - height) / 2, width, height)
    panda.render(painter, "head", spot)
    painter.end()
    png = QBuffer()
    png.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(png, "PNG")
    return bytes(png.data())


app = QGuiApplication([])
panda = QSvgRenderer(str(ASSETS / "panda.svg"))
pictures = [draw(size) for size in SIZES]
header = struct.pack("<HHH", 0, 1, len(SIZES))
offset = len(header) + 16 * len(SIZES)
for size, png in zip(SIZES, pictures):
    side = size % 256  # 0 means 256 in this format
    header += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset)
    offset += len(png)
(ASSETS / "icon.ico").write_bytes(header + b"".join(pictures))
