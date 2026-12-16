"""Shared droid console theme: weathered gunmetal, warm insignia orange,
cream typography, and restrained cyan telemetry. Panel chrome is painted
locally; backdrop texture is cached so live views stay inexpensive.
"""

from __future__ import annotations

import random
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QTransform,
)
from PySide6.QtWidgets import (
    QFrame,
    QPushButton,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

# ── Palette ──────────────────────────────────────────────────────────────────
SPACE_BLACK = "#070f18"     # window / page background
PANEL_TOP = "#152736"       # panel gradient top
PANEL_BOTTOM = "#0b141e"    # panel gradient bottom
BORDER = "#48667b"          # panel border
BORDER_DIM = "#293c4d"
ORANGE = "#ffaa51"          # R3X orange — titles/accents
ORANGE_DIM = "#c96537"
AMBER = "#ffb21e"           # jeopardy gold / highlight
BLUE = "#76e2ff"            # holo blue — data
BLUE_DIM = "#35576d"
TEXT = "#f0eadb"
TEXT_DIM = "#abc3d4"
GOOD = "#45d85e"
WARN = "#f0c45a"
BAD = "#ff6b5e"

_CUT = 14.0  # corner cut size for panels


def panel_path(rect: QRectF, cut: float = _CUT) -> QPainterPath:
    """Angular SW-console outline: cut top-left + bottom-right corners."""
    c = min(cut, rect.width() * 0.25, rect.height() * 0.25)
    p = QPainterPath()
    p.moveTo(rect.left() + c, rect.top())
    p.lineTo(rect.right(), rect.top())
    p.lineTo(rect.right(), rect.bottom() - c)
    p.lineTo(rect.right() - c, rect.bottom())
    p.lineTo(rect.left(), rect.bottom())
    p.lineTo(rect.left(), rect.top() + c)
    p.closeSubpath()
    return p


def paint_panel_chrome(painter: QPainter, rect: QRectF, *, header_h: float = 0.0) -> None:
    """Fill + border + texture for one holo panel (used by HoloPanel and the
    jeopardy painter so both match exactly)."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    path = panel_path(rect)

    grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    grad.setColorAt(0.0, QColor(PANEL_TOP))
    grad.setColorAt(1.0, QColor(PANEL_BOTTOM))
    painter.setPen(QPen(QColor(BORDER), 1.6))
    painter.setBrush(grad)
    painter.drawPath(path)

    painter.save()
    painter.setClipPath(path)
    # header band
    if header_h > 0:
        band = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.top() + header_h))
        band.setColorAt(0.0, QColor(124, 181, 212, 58))
        band.setColorAt(1.0, QColor(54, 90, 109, 28))
        painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), header_h), band)
        painter.setPen(QPen(QColor(BLUE_DIM), 1))
        painter.drawLine(
            QPointF(rect.left() + 6, rect.top() + header_h),
            QPointF(rect.right() - 6, rect.top() + header_h),
        )
    painter.restore()

    # orange corner brackets (top-left along the cut, bottom-right)
    painter.setPen(QPen(QColor(ORANGE), 2))
    c = _CUT
    painter.drawLine(QPointF(rect.left() + c + 1, rect.top() + 1), QPointF(rect.left() + c + 22, rect.top() + 1))
    painter.drawLine(QPointF(rect.left() + 1, rect.top() + c + 1), QPointF(rect.left() + 1, rect.top() + c + 22))
    painter.drawLine(QPointF(rect.right() - c - 22, rect.bottom() - 1), QPointF(rect.right() - c - 1, rect.bottom() - 1))
    painter.drawLine(QPointF(rect.right() - 1, rect.bottom() - c - 22), QPointF(rect.right() - 1, rect.bottom() - c - 1))
    if header_h:
        # A single slotted fastener instead of another row of indicator lights.
        center = QPointF(rect.right() - 18, rect.top() + header_h / 2)
        painter.setPen(QPen(QColor("#0b141c"), 2))
        painter.setBrush(QColor("#465763"))
        painter.drawEllipse(center, 4.5, 4.5)
        painter.drawLine(center - QPointF(2, -2), center + QPointF(2, -2))


def title_font(size: int = 13, spacing: float = 2.4) -> QFont:
    font = QFont()
    font.setPointSize(size)
    font.setWeight(QFont.Weight.Black)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


_ASSETS = Path(__file__).resolve().parent / "assets/rex"
SCREEN_TEXTURE = _ASSETS / "screen.png"


@lru_cache(maxsize=1)
def _patina() -> QPixmap:
    return QPixmap(str(_ASSETS / "patina.png"))


def _grain(p: QPainter, rect: QRectF, strength: float) -> None:
    p.save()
    p.setOpacity(strength)
    p.drawTiledPixmap(rect, _patina())
    p.restore()


def _gouge(p: QPainter, x: float, y: float, length: int, angle: float, seed: int) -> None:
    """A tapered cut through paint with a dark bed, exposed lip and scattered chips."""
    rng = random.Random(seed)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(x, y)
    p.rotate(angle)
    p.setPen(Qt.PenStyle.NoPen)
    for offset, scale in ((0, 1), (rng.uniform(3, 6), .38)):
        p.translate(0, offset)
        cut = QPainterPath()
        end = int(length * scale)
        for i in range(2, end, 2):
            width = min(i, end-i) / end * rng.uniform(2, 8) * scale
            cut.lineTo(i, -width)
            if rng.random() < .22:
                p.setBrush(QColor(196, 184, 154, rng.randint(55, 148)))
                p.drawEllipse(QPointF(i, -width-rng.uniform(1, 5)), rng.uniform(.4, 2), .65)
        cut.lineTo(end, 0)
        cut.closeSubpath()
        p.fillPath(cut.translated(0, 1), QColor(191, 176, 147, 154))
        p.fillPath(cut, QColor(4, 9, 12, 216))
    p.restore()


class ConsoleButton(QPushButton):
    """Paint the cap only. Qt still handles keyboard, focus, toggles and clicks."""

    def __init__(self, text: str, *, stop=False, power=False, large=False):
        super().__init__(text.upper())
        self._stop, self._power = stop, power
        font = title_font(spacing=2 if large else .8)
        font.setPixelSize(23 if large else 12)
        self.setFont(font)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFixedHeight(66 if large else 36)
        self.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect, True)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        label = self.text().replace("&&", "&")
        return QSize(self.fontMetrics().horizontalAdvance(label) + 48, self.height())

    def paintEvent(self, event):
        hot = self.underMouse() or self.hasFocus()
        if not self.isEnabled():
            cap, edge, ink = "#25313a", "#56616b", "#9aa5ae"
        elif self._stop:
            cap, edge, ink = "#ab3021", "#ff8970", "#fff6e3"
        elif self._power:
            cap, edge, ink = "#45382f", "#977356", "#ffd1a3"
        elif self.isChecked():
            cap, edge, ink = "#ffad51", "#ffce83", "#15120e"
        else:
            cap, edge, ink = "#355265", "#80b6c9", "#edf8ff"
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            p.setPen(QPen(QColor("#ffedbc" if self.hasFocus() else "#070b10"), 2))
            p.setBrush(QColor("#0b1117"))
            p.drawPath(panel_path(rect, 7))
            rect.adjust(2, 3 if self.isDown() else 2, -2, -2)
            path = panel_path(rect, 5)
            tone = QColor(cap)
            if self.isDown():
                tone = tone.darker(139)
            elif hot and self.isEnabled():
                tone = tone.lighter(120)
            gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            gradient.setColorAt(0, tone.lighter(129))
            gradient.setColorAt(.12, tone)
            gradient.setColorAt(1, tone.darker(135))
            p.setBrush(gradient)
            p.setPen(QPen(QColor(edge), 1))
            p.drawPath(path)
            p.setClipPath(path)
            _grain(p, rect, .32)
            p.setFont(self.font())
            label = self.text().replace("&&", "&")
            x = rect.center().x() - (p.fontMetrics().horizontalAdvance(label) + 18) / 2
            y = rect.center().y()
            p.setPen(QPen(QColor(ink), 1.8))
            if self._power:
                p.drawArc(QRectF(x, y-5, 11, 11), 135*16, 270*16)
                p.drawLine(QPointF(x+5.5, y-7), QPointF(x+5.5, y))
            elif self._stop:
                p.fillRect(QRectF(x, y-5, 10, 10), QColor(ink))
            else:
                p.fillRect(QRectF(x, y-6, 8, 12), QColor("#0d161d"))
                lamp = "#ffad41" if self.isChecked() else edge
                p.fillRect(QRectF(x+2, y-4, 4, 8), QColor(lamp))
            p.drawText(rect.adjusted(18, 0, 0, 0), Qt.AlignmentFlag.AlignCenter, label)


class HoloPanel(QFrame):
    """Numbered instrument panel with a cached, weathered surround."""

    HEADER_H = 44

    def __init__(self, index: str, title: str, content: QWidget, parent=None, *, action: QWidget | None = None) -> None:
        super().__init__(parent)

        self.setObjectName("holoPanel")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 10)
        layout.setSpacing(0)

        header = QHBoxLayout()
        header.setContentsMargins(6, 2, 22, 2)
        header.setSpacing(10)
        label = QLabel(title.upper())
        label.setObjectName("panelTitle")
        label.setFont(title_font(12, 1.2))

        glyphs = QLabel(index or _aurebesh_tag(title))
        glyphs.setObjectName("panelGlyphs")
        header.addWidget(glyphs)
        header.addWidget(label)
        header.addStretch(1)
        if action is not None:
            header.addWidget(action)
        head_box = QWidget()
        head_box.setLayout(header)
        head_box.setFixedHeight(self.HEADER_H - 6)
        layout.addWidget(head_box)
        layout.addSpacing(4)
        layout.addWidget(content, 1)
        self._index = index
        self._chrome = None

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        key = (self.size(), self.devicePixelRatioF())
        if self._chrome is None or key != self._chrome_key:
            self._chrome_key = key
            self._chrome = QPixmap(self.size() * key[1])
            self._chrome.setDevicePixelRatio(key[1])
            self._chrome.fill(Qt.GlobalColor.transparent)
            with QPainter(self._chrome) as panel:
                rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
                paint_panel_chrome(panel, rect, header_h=float(self.HEADER_H))
                panel.setClipPath(panel_path(rect))
                _grain(panel, rect, .14)
                # Individual impact sites stay put on resize. Leave intact panels too.
                if self._index == "01":
                    _gouge(panel, rect.right()-104, 14, 56, -19, 41)
                elif self._index == "02":
                    _gouge(panel, 1, 36, 23, -62, 19)
                elif self._index == "04":
                    _gouge(panel, rect.right()-86, rect.bottom()+2, 68, -14, 72)
        with QPainter(self) as painter:
            painter.drawPixmap(0, 0, self._chrome)


def _aurebesh_tag(title: str) -> str:
    """Deterministic little glyph strip per panel — reads as in-universe signage."""
    glyphs = "⌐¬⌈⌉⌊⌋⊦⊪≡∆"
    rng = random.Random(hash(title) & 0xFFFF)
    return "".join(rng.choice(glyphs) for _ in range(4))


class ServoGauge(QSlider):
    """Custom-painted servo slider: dark track, orange fill to the current
    position, amber handle. QSS sub-page/add-page rendering is glitchy across
    Qt styles, so this paints the gauge directly — enabled = manual override
    (draggable, bright), disabled = live readout (dimmed fill)."""

    _TRACK_H = 5.0
    _HANDLE_W = 9.0
    _HANDLE_H = 15.0

    def __init__(self, parent=None) -> None:
        super().__init__(Qt.Orientation.Horizontal, parent)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        cy = self.height() / 2.0
        span = max(1, self.maximum() - self.minimum())
        frac = (self.value() - self.minimum()) / span
        pad = self._HANDLE_W / 2.0 + 1
        x = pad + frac * (w - pad * 2)

        track = QRectF(pad, cy - self._TRACK_H / 2.0, w - pad * 2, self._TRACK_H)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#07111b"))
        painter.drawRoundedRect(track, 2, 2)
        fill = QRectF(track.left(), track.top(), max(0.0, x - track.left()), track.height())
        painter.setBrush(QColor(ORANGE) if self.isEnabled() else QColor("#3786a6"))
        painter.drawRoundedRect(fill, 2, 2)
        painter.setPen(QPen(QColor(8, 20, 28, 130), 1))
        for i in range(1, 20):
            tick = pad + track.width() * i / 20
            painter.drawLine(QPointF(tick, cy-2), QPointF(tick, cy+2))
        painter.setPen(Qt.PenStyle.NoPen)
        handle = QRectF(x - self._HANDLE_W / 2.0, cy - self._HANDLE_H / 2.0,
                        self._HANDLE_W, self._HANDLE_H)
        painter.setBrush(QColor(AMBER) if self.isEnabled() else QColor("#80e7ff"))
        painter.drawRoundedRect(handle, 2, 2)
        painter.fillRect(QRectF(x-1, cy-4, 2, 8), QColor("#172637"))
        painter.end()

    # Direct click-to-position (the default QStyle hit test doesn't know our
    # custom handle geometry).
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self.isEnabled():
            self._set_from_x(event.position().x())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self.isEnabled() and event.buttons() & Qt.MouseButton.LeftButton:
            self._set_from_x(event.position().x())
        super().mouseMoveEvent(event)

    def wheelEvent(self, event) -> None:
        # Scrolling through the joints must never issue a movement command.
        event.ignore()

    def _set_from_x(self, x: float) -> None:
        pad = self._HANDLE_W / 2.0 + 1
        w = max(1.0, self.width() - pad * 2)
        frac = min(1.0, max(0.0, (x - pad) / w))
        self.setValue(round(self.minimum() + frac * (self.maximum() - self.minimum())))


class StarfieldBackdrop(QWidget):
    """Page background: deep space gradient + deterministic starfield + faint grid.
    Cheap: rendered to a cached pixmap per size."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._cache: QPixmap | None = None
        self._cache_size = (0, 0)

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        size = (self.width(), self.height())
        if self._cache is None or self._cache_size != size:
            self._cache = self._render(size)
            self._cache_size = size
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._cache)
        painter.end()

    def _render(self, size: tuple[int, int]) -> QPixmap:
        w, h = max(1, size[0]), max(1, size[1])
        pix = QPixmap(w, h)
        painter = QPainter(pix)
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0.0, QColor("#071019"))
        grad.setColorAt(0.5, QColor(SPACE_BLACK))
        grad.setColorAt(1.0, QColor("#03070c"))
        painter.fillRect(0, 0, w, h, grad)
        # faint nebula glow top-left
        neb = QRadialGradient(QPointF(w * 0.18, h * 0.06), max(w, h) * 0.55)
        neb.setColorAt(0.0, QColor(46, 95, 157, 26))
        neb.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(0, 0, w, h, neb)
        # deterministic starfield
        rng = random.Random(3263827)
        for _ in range(int(w * h / 6200)):
            x, y = rng.uniform(0, w), rng.uniform(0, h)
            b = rng.randint(60, 170)
            r = rng.choice((1, 1, 1, 2))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(b, b + 10, min(255, b + 30), rng.randint(90, 170)))
            painter.drawEllipse(QPointF(x, y), r * 0.6, r * 0.6)
        painter.end()
        return pix


# ── Shared stylesheet ────────────────────────────────────────────────────────
STYLE = f"""
QWidget#root {{
    background: transparent;
    color: {TEXT};
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}}
QMainWindow {{ background: {SPACE_BLACK}; }}
QLabel#windowTitle {{
    color: {ORANGE};
    font-size: 16px;
    font-weight: 900;
    letter-spacing: 3px;
}}
QLabel#windowSubtitle {{
    color: {TEXT_DIM};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 2px;
}}
QLabel#connectionLabel {{ color: {GOOD}; font-size: 13px; }}
QLabel#deviceStatus {{ color: #9fb6cc; font-size: 12px; font-weight: 700; }}
QLabel#stateBadge {{
    color: #5b6b7d;
    border: 1px solid {BLUE_DIM};
    border-radius: 2px;
    padding: 3px 13px;
    font-size: 14px;
    font-weight: 900;
}}
QLabel#panelTitle {{ color: {ORANGE}; font-size: 13px; font-weight: 900; }}
QLabel#panelGlyphs {{ color: {BLUE_DIM}; font-size: 12px; font-weight: 900; letter-spacing: 2px; }}
QTextBrowser#conversationLog, QTextBrowser#visionDescription {{
    background: transparent url("{SCREEN_TEXTURE.as_posix()}");
    color: {TEXT};
    border: none;
}}
QPlainTextEdit#systemLog {{
    background: transparent;
    color: #9fb6cc;
    border: none;
    selection-background-color: #244f89;
}}
QLineEdit#messageEntry {{
    min-height: 36px;
    padding: 0 14px;
    background: #0d1926;
    color: #e0e9f2;
    border: 1px solid {BLUE_DIM};
    border-radius: 2px;
    font-size: 13px;
}}
QLineEdit#messageEntry:focus {{ border: 1px solid {BLUE}; }}
QLabel#servoName {{ color: #cfd9e4; font-size: 11px; font-weight: 800; }}
QLabel#servoValue {{ color: {BLUE}; font-size: 11px; font-weight: 700; }}
QLabel#servoState {{ color: {TEXT_DIM}; font-size: 11px; }}
/* Servo gauges are custom-painted (theme.ServoGauge) — no QSS needed. */
QScrollBar:vertical {{ background: transparent; width: 9px; }}
QScrollBar::handle:vertical {{ background: #33506b; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {BLUE_DIM}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
"""

# Dialog add-on: shared by shutdown confirm, motivator, and any modal.
DIALOG_STYLE = STYLE + f"""
QDialog {{
    background: {SPACE_BLACK} url("{SCREEN_TEXTURE.as_posix()}");
    color: {TEXT};
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    border: 1px solid {BORDER};
}}
QLabel#confirmText {{ color: #dbe7f3; font-size: 15px; font-weight: 700; }}
QFrame#chromePanel, QWidget#chromePanel {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {PANEL_TOP}, stop:1 {PANEL_BOTTOM});
    background-image: url("{SCREEN_TEXTURE.as_posix()}");
    border: 1px solid {BORDER};
    border-radius: 2px;
}}
QLabel#dialogTitle {{ color: {ORANGE}; font-size: 14px; font-weight: 900; letter-spacing: 2px; }}
QLabel#motivatorConn {{ color: #8aa0b6; font-size: 12px; font-weight: 700; padding: 2px; }}
QLabel#motivatorConn[ok="true"] {{ color: {GOOD}; }}
QLabel#motivatorConn[ok="false"] {{ color: {WARN}; }}
"""


class RebelMark(QWidget):
    """Symmetric starbird stencil on a worn enamel medallion."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(54, 54)
        self.setToolTip("Rebel Alliance")

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setWindow(0, 0, 100, 100)
            rim = QLinearGradient(0, 0, 20, 100)
            rim.setColorAt(0, QColor("#f4dfbb"))
            rim.setColorAt(.5, QColor("#897969"))
            rim.setColorAt(1, QColor("#3f4b4e"))
            p.setBrush(rim)
            p.setPen(QPen(QColor("#060d13"), 3))
            p.drawEllipse(QRectF(2, 2, 96, 96))
            p.setBrush(QColor("#131d24"))
            p.drawEllipse(QRectF(7, 7, 86, 86))
            # Each wing sweeps in to the neck, then out again under the crest.
            wing = QPainterPath(QPointF(50, 88))
            wing.cubicTo(8, 88, -3, 36, 35, 17)
            wing.cubicTo(13, 37, 26, 65, 39, 61)
            wing.cubicTo(47, 58, 43, 38, 33, 31)
            wing.lineTo(41, 24)
            wing.lineTo(47, 39)
            wing.lineTo(45, 24)
            wing.lineTo(50, 12)
            p.setPen(Qt.PenStyle.NoPen)
            bird = QPainterPath(wing)
            bird.connectPath(QTransform(-1, 0, 0, 1, 100, 0).map(wing).toReversed())
            bird.closeSubpath()
            p.fillPath(bird, QColor("#ff572e"))
            disc = QPainterPath()
            disc.addEllipse(QRectF(3, 3, 94, 94))
            p.setClipPath(disc)
            _grain(p, QRectF(0, 0, 100, 100), .85)


def _paint_stripes(p: QPainter, x: int, y: int, height: int, seed: int) -> None:
    """Worn ochre and ivory paint, with local clusters of missing flakes."""
    p.save()
    p.translate(x, y)
    p.shear(-.42, 0)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rng = random.Random(seed)
    for left, width, pigment in ((0, 34, "#d38a29"), (40, 8, "#d9c69e"), (54, 14, "#bc7522")):
        band = QRectF(left, 0, width, height)
        paint = QPainterPath()
        paint.addRect(band)
        chips = QPainterPath()
        chips.setFillRule(Qt.FillRule.WindingFill)
        for _ in range(rng.randint(3, 7)):
            cx = rng.choice((left, left + width, rng.uniform(left, left + width)))
            cy = rng.uniform(0, height)
            for _ in range(rng.randint(9, 25)):
                pos = QPointF(rng.gauss(cx, 3), rng.gauss(cy, 5))
                chips.addEllipse(pos, rng.uniform(.4, 2.6), rng.uniform(.3, 1.6))
        p.save()
        p.setClipPath(paint.subtracted(chips))
        p.fillRect(band, QColor(pigment))
        _grain(p, band, .95)
        p.restore()
    p.restore()


class RebelBackdrop(StarfieldBackdrop):
    """Cached, weathered console housing with recessed seams and worn paint."""

    def _render(self, size):
        w, h = max(1, size[0]), max(1, size[1])
        pix = QPixmap(w, h)
        p = QPainter(pix)
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0, QColor("#364756"))
        grad.setColorAt(.4, QColor("#132333"))
        grad.setColorAt(1, QColor("#091521"))
        p.fillRect(0, 0, w, h, grad)
        # Paint runs across the casing, underneath the recessed vents.
        _paint_stripes(p, 512, 0, 72, 37)
        _paint_stripes(p, w-424, h-30, 30, 181)
        _grain(p, QRectF(pix.rect()), .26)
        # Stamped ventilation grille between the station plate and controls.
        for slot, x in enumerate(range(475, w-445, 10)):
            if slot % 16 in (14, 15):
                continue
            p.setPen(QPen(QColor("#516372"), 4))
            p.drawLine(x+1, 50, x+9, 28)
            p.setPen(QPen(QColor("#09131c"), 4))
            p.drawLine(x, 49, x+8, 27)
        # Stencilled inventory stripes between the clock and the splitter hint.
        p.fillRect(210, h-20, 50, 8, QColor("#9e6b33"))
        p.fillRect(263, h-20, 13, 8, QColor("#d5c8a5"))
        x = 285
        for width in (2, 1, 4, 3, 1, 2, 6, 1, 2, 1, 4, 3, 1, 5, 1, 3, 2, 1):
            p.fillRect(x, h-20, width, 8, QColor("#8d9aa0"))
            x += width + 2
        _grain(p, QRectF(210, h-20, x-210, 8), .42)
        for y in (103, h-32):
            p.setPen(QPen(QColor("#050b10"), 2))
            p.drawLine(12, y, w-12, y)
            p.setPen(QColor("#496072"))
            p.drawLine(12, y+2, w-12, y+2)
        for x in (7, w-7):
            for y in (8, h-9):
                p.setPen(QPen(QColor("#7496ab"), 1))
                p.setBrush(QColor("#0b151e"))
                p.drawEllipse(QPointF(x, y), 3, 3)
                p.drawLine(x-1, y+1, x+1, y-1)
        _gouge(p, 493, 78, 42, -21, 15)
        _gouge(p, w-460, 71, 73, -35, 23)
        _gouge(p, w-397, 32, 17, -46, 31)
        _gouge(p, w*.42, h-4, 38, -11, 86)
        p.end()
        return pix


REBEL_STYLE = """
QLabel#windowTitle { color: #fff1d6; font-size: 20px; letter-spacing: 2px; }
QLabel#windowSubtitle { color: #96dff5; font-size: 10px; letter-spacing: 1.5px; }
QLabel#deviceStatus { color: #c6deeb; font-size: 12px; }
QLabel#panelTitle { color: #e2f6ff; font-size: 13px; letter-spacing: 1.8px; }
QLabel#panelGlyphs {
    color: #96b5c4; font: bold 13px Menlo; padding-right: 9px; border-right: 1px solid #536d79;
}
QLabel#consoleFootnote { color: #a1bfce; font-size: 10px; letter-spacing: 1px; }
QLabel#servoValue { font: bold 11px Menlo; }
QTabWidget#sensorTabs::pane { border: 0; background: transparent; }
QTabBar::tab {
    background-image: url("@grain");
    color: #adc5d5; background-color: #0b1825; border-bottom: 2px solid #304957;
    padding: 8px; font-size: 11px; font-weight: 700;
}
QTabBar::tab:selected { color: #a7eeff; background-color: #1a4055; border-bottom-color: #69deff; }
QTabBar::tab:hover { color: #ffffff; background-color: #254858; }
QSplitter#dashboardColumns::handle { background: transparent; }
QSplitter#dashboardColumns::handle:hover { background: #416b83; }
""".replace("@grain", SCREEN_TEXTURE.as_posix())
