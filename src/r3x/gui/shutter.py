"""Two sliding steel leaves. Cache their paintwork so travel only moves pixmaps."""
from functools import lru_cache
from math import ceil

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap

from .theme import _gouge, _grain, _paint_stripes, panel_path, title_font


@lru_cache(maxsize=2)
def _doors(width: int, height: int, ratio: float) -> QPixmap:
    plate = QPixmap(ceil(width * ratio), ceil(height * ratio))
    plate.setDevicePixelRatio(ratio)
    plate.fill(QColor("#050b11"))
    mid, cy = width // 2, height / 2
    with QPainter(plate) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for side in (-1, 1):
            # Draw from the meeting edge outward. Keep the bevels and steel
            # ribs on the same leaf as the worn paint when the doors open.
            p.save()
            p.translate(mid, 0)
            p.scale(side, 1)
            w = mid if side < 0 else width - mid
            face = QRectF(2, 2, w - 4, height - 4)
            steel = QLinearGradient(0, 0, 0, height)
            for stop, color in ((0, "#101a24"), (.07, "#607684"), (.33, "#3a505e"),
                                (.84, "#233441"), (1, "#0b151d")):
                steel.setColorAt(stop, QColor(color))
            p.fillRect(face, steel)
            p.setPen(QPen(QColor("#09151e"), 4))
            p.setBrush(QColor("#243947"))
            recess = panel_path(face.adjusted(24, 15, -13, -15), 16)
            p.drawPath(recess)
            p.setPen(QPen(QColor("#637985"), 1))
            p.drawPath(recess.translated(0, 2))
            p.save()
            p.setClipPath(recess)
            p.translate(w * .54, 0)
            p.scale(.54, 1)
            _paint_stripes(p, 0, 0, height, 152 + side)
            p.restore()
            for x in (7, 17, w - 9):
                p.fillRect(QRectF(x, 3, 2, height - 6), QColor("#08131b"))
                p.fillRect(QRectF(x+2, 3, 1, height - 6), QColor("#778891"))
            for y in (10, height - 10):
                for x in (13, w - 16):
                    p.setPen(QPen(QColor("#748893"), 1))
                    p.setBrush(QColor("#101922"))
                    p.drawEllipse(QPointF(x, y), 2.5, 2.5)
            for i in range(5):
                slot = QRectF(w - 53, cy - 16 + i*7, 29, 3)
                p.fillRect(slot.translated(0, 1), QColor("#506272"))
                p.fillRect(slot, QColor("#071019"))
            _grain(p, face, .49)
            _gouge(p, w*.44, height*(.77 if side < 0 else .23), int(w*.31), -21, 91 + side)
            # Split lock with two inset amber indicators.
            p.setPen(QPen(QColor("#070d13"), 3))
            p.setBrush(QColor("#182732"))
            p.drawPath(panel_path(QRectF(2, cy - 26, 34, 52), 7))
            p.fillRect(QRectF(10, cy-16, 7, 32), QColor("#060c12"))
            p.fillRect(QRectF(12, cy-13, 3, 26), QColor("#ffb653"))
            p.restore()
        font = title_font(12, 1)
        font.setPixelSize(min(32, height // 6))
        p.setFont(font)
        p.setPen(QColor("#c6c0a9"))
        p.drawText(QRectF(width-78, height-60, 54, 40), Qt.AlignmentFlag.AlignCenter, "01")
        _grain(p, QRectF(0, 0, width, height), .22)
    return plate


def draw_shutter(p: QPainter, rect: QRect, closure: float) -> None:
    width, height = rect.width(), rect.height()
    plate = _doors(width, height, p.device().devicePixelRatioF())
    mid = width // 2
    for side, x, w in ((-1, 0, mid), (1, mid, width-mid)):
        offset = side * round(w * (1 - closure))
        p.save()
        p.setClipRect(x + offset, 0, w, height)
        p.drawPixmap(offset, 0, plate)
        p.restore()
