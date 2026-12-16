"""Camera preview (V2 gui/vision_panel.py, adapted to V3's frame mailbox and rows).

The newest frame is peeked from the camera's mailbox (no consumer slot). Face boxes are
the face tracker's latest rows, labelled with the recognized person's name and, when the
expression reader is on, what the face shows; a face name is visibility, never the speaker. Object boxes are the paced detector's tracked rows.
V2's pose skeleton, animal channel and occlusion-zone overlay have no V3 source.
"""

from __future__ import annotations

import random
from functools import lru_cache
from typing import Any

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPen, QRadialGradient, qRgb
from PySide6.QtWidgets import QWidget

from ..vision import Frame
from .face_motion import FaceMotion
from .shutter import draw_shutter

# Frames older than this read as a dropout: the chip shows "STALE Xs" and the held image
# is dimmed so a frozen frame isn't mistaken for a live one.
CAMERA_STALE_SECONDS = 2.0
FACE_COLOR, OBJECT_COLOR = "#b6ffcb", "#e8bb78"
LOOK_COLOR = "#e0a526"   # The chip under a face showing a look (smiling, surprised, frowning).


# Near-black shadows, saturated emerald midtones and pale mint highlights.
# Index by luminance so the same palette works for every camera and frame.
_PHOSPHOR = [qRgb(round(3 + 190*t**2.7), round(10 + 245*t**.71), round(9 + 126*t**.9 + 84*t**3))
             for t in (i / 255 for i in range(256))]


def hologram(frame: Frame) -> QImage:
    """Convert a bounded display copy. The shared BGR buffer stays untouched."""
    image = QImage(frame.pixels, frame.width, frame.height, frame.width * 3, QImage.Format.Format_BGR888)
    if image.width() > 960 or image.height() > 540:
        image = image.scaled(960, 540, Qt.AspectRatioMode.KeepAspectRatio)
    gray = image.convertToFormat(QImage.Format.Format_Grayscale8)
    gray.reinterpretAsFormat(QImage.Format.Format_Indexed8)
    gray.setColorTable(_PHOSPHOR)
    return gray.convertToFormat(QImage.Format.Format_RGB32)


def room_fade(width: int, height: int, faces: list[dict]) -> QImage:
    """Punch soft head and shoulder shapes out of one dark veil for all visible faces."""
    veil = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    veil.fill(QColor(2, 11, 10, 171))
    with QPainter(veil) as mask:
        mask.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
        light = QRadialGradient(0, 0, 1)
        light.setColorAt(0, QColor(0, 0, 0, 255))
        light.setColorAt(.72, QColor(0, 0, 0, 255))
        light.setColorAt(.86, QColor(0, 0, 0, 152))
        light.setColorAt(1, QColor(0, 0, 0, 0))
        for face in faces:
            try:
                x, y, w, h = map(float, face.get("box"))
            except (TypeError, ValueError):
                continue
            if w <= 0 or h <= 0:
                continue
            cx, cy = (x + w/2)*width, (y + h/2)*height
            w, h = w*width, h*height
            # Keep full brightness close to the forehead and cheeks. A narrower
            # lower oval tapers toward the chin, with much less spill below it.
            for offset, rx, ry, opacity in ((-.14, .60*w, .52*h, 1.),
                                            (.11, .54*w, .47*h, 1.),
                                            (.59, .36*w, .46*h, .38),
                                            (1.42, 1.47*w, .95*h, .26)):
                mask.save()
                mask.setOpacity(opacity)
                mask.translate(cx, cy + offset*h)
                mask.scale(rx, ry)
                mask.fillRect(QRectF(-1, -1, 2, 2), light)
                mask.restore()
    return veil


@lru_cache(maxsize=1)
def _grain() -> QBrush:
    """Tile one noise field at changing offsets instead of generating pixels every frame."""
    side = 384
    pixels = random.Random(73).randbytes(side * side)
    noise = QImage(pixels, side, side, side, QImage.Format.Format_Grayscale8)
    return QBrush(noise.convertToFormat(QImage.Format.Format_RGB32))


def _interference(p: QPainter, rect: QRectF, image: QImage, at: float) -> None:
    """One irregular burst per three seconds. Repaints of a held frame stay identical."""
    window, elapsed = divmod(at, 3.)
    rng = random.Random(int(window))
    age = elapsed - rng.uniform(.25, 2.55)
    if not 0 <= age < rng.uniform(.09, .18):
        return

    # Mostly shallow dips, occasionally a partial signal loss. Leave the
    # tracking overlays and actual stale-frame warning above this effect.
    dim = 145 if rng.randrange(14) == 0 else rng.randint(24, 54)
    p.fillRect(rect, QColor(0, 9, 6, dim if age < .08 else dim // 3))
    if rng.random() < .45:
        return
    y = rect.top() + rect.height() * rng.uniform(.2, .8)
    shift = rng.choice((-1, 1)) * rng.uniform(2., 5.)
    p.save()
    p.setClipRect(QRectF(rect.left(), y, rect.width(), rng.uniform(3., 9.)), Qt.ClipOperation.IntersectClip)
    p.drawImage(rect.translated(shift, 0), image)
    # Speckle the leading edge of the displaced rows.
    rng.seed(int(at * 30))
    for _ in range(38):
        x = rng.uniform(rect.left(), rect.right())
        p.fillRect(QRectF(x, y + rng.uniform(0, 2), rng.uniform(1, 8), 1),
                   QColor(170, 255, 206, rng.randint(40, 145)))
    p.restore()


def draw_transmission(p: QPainter, rect: QRectF, image: QImage, at: float, faces: list[dict]) -> None:
    """Occasionally slip a band of the complete signal sideways, below the tracking UI."""
    window, elapsed = divmod(at, 4.)
    rng = random.Random(int(window) ^ 0xFACE)
    phase = (elapsed - rng.uniform(.3, 3.4)) / rng.uniform(.18, .28)
    if not 0 <= phase < 1:
        _paint_signal(p, rect, image, at, faces)
        return

    # Only buffer during a tear. The glow and face mask travel with the pixels.
    ratio = p.device().devicePixelRatioF()
    width = max(1, round(rect.width() * ratio))
    height = max(1, round(rect.height() * ratio))
    signal = QImage(width, height, QImage.Format.Format_RGB32)
    signal.setDevicePixelRatio(ratio)
    with QPainter(signal) as layer:
        _paint_signal(layer, QRectF(0, 0, width / ratio, height / ratio), image, at, faces)

    # A hard break drifts vertically, with thinner counter-slips along its edges.
    y = rng.uniform(.23, .65) + rng.choice((-1, 1)) * phase * .12
    depth = rng.uniform(.05, .13)
    shift = rng.choice((-1, 1)) * rng.uniform(.06, .12) * (1 - phase**2)
    p.save()
    p.translate(rect.topLeft())
    p.scale(rect.width() / width, rect.height() / height)
    top = 0
    for end, offset in ((y, 0), (y + .012, -.4), (y + depth, 1),
                        (y + depth + .025, .42), (y + depth + .034, -.23), (1., 0)):
        bottom = round(end * height)
        dx = round(offset * shift * width) % width
        # Wrap the displaced edge around to the other side, leaving no black gap.
        band = QRectF(0, top, width - dx, bottom - top)
        p.drawImage(band.translated(dx, 0), signal, band)
        if dx:
            edge = QRectF(0, top, dx, bottom - top)
            p.drawImage(edge, signal, edge.translated(width - dx, 0))
        top = bottom
    p.restore()


def _paint_signal(p: QPainter, rect: QRectF, image: QImage, at: float, faces: list[dict]) -> None:
    """Soft phosphor spill, fine scanlines and a slow sweep tied to frame time."""
    p.save()
    p.setClipRect(rect)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.drawImage(rect, image)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
    p.setOpacity(.17)
    p.drawImage(rect, image.scaledToWidth(max(1, round(rect.width() / 6)), Qt.TransformationMode.SmoothTransformation))
    p.setOpacity(1)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    p.setPen(QPen(QColor(0, 19, 12, 85), .85))
    for row in range(1, int(rect.height()), 3):
        y = rect.top() + row
        p.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
    y = rect.top() - 24 + (rect.height() + 48) * (at % 5 / 5)
    sweep = QLinearGradient(0, y-24, 0, y+3)
    sweep.setColorAt(0, QColor(67, 255, 159, 0))
    sweep.setColorAt(.83, QColor(67, 255, 159, 24))
    sweep.setColorAt(.89, QColor(170, 255, 206, 64))
    sweep.setColorAt(1, QColor(67, 255, 159, 0))
    p.fillRect(rect, sweep)
    _interference(p, rect, image, at)
    p.drawImage(rect, room_fade(max(1, round(rect.width())), max(1, round(rect.height())), faces))
    # Overlay preserves the dark room and the mint highlights. Phase follows
    # capture time, so a paused feed doesn't look live.
    phase = int(at * 24)
    p.setBrushOrigin((phase * 137) % 384, (phase * 79) % 384)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Overlay)
    p.setOpacity(.21)
    p.fillRect(rect, _grain())
    p.restore()


class VisionPanel(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._camera: dict[str, Any] = {}
        self._objects: list[dict[str, Any]] = []
        self._image: QImage | None = None
        self._frame_id = None
        self.setMinimumSize(360, 260)
        self._motion = FaceMotion()
        self._boxes_visible = True
        self._covered = False
        self._shutter = QVariantAnimation(self)
        self._shutter.setStartValue(0.)
        self._shutter.setEndValue(1.)
        self._shutter.setDuration(680)
        self._shutter.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._shutter.valueChanged.connect(lambda _: self.update())
        self._shutter.finished.connect(self._settled)

    def set_boxes_visible(self, visible: bool) -> None:
        self._boxes_visible = visible
        self.update()

    def set_covered(self, covered: bool) -> None:
        """Only the operator's view changes. Reverse in place if clicked during travel."""
        if self._covered == covered:
            return
        self._covered = covered
        motion = self._shutter
        motion.setDirection(motion.Direction.Forward if covered else motion.Direction.Backward)
        if motion.state() == motion.State.Stopped:
            motion.start()

    def _settled(self) -> None:
        if self._covered:
            self._motion = FaceMotion()
            self._camera, self._objects = {}, []
            self._image, self._frame_id = None, None
        self.update()

    def set_snapshot(self, snapshot: dict[str, Any]) -> None:
        if self._covered:
            return  # Close over the last frame. Never touch the shared camera mailbox.
        camera = snapshot.get("camera") or {}
        objects = list(snapshot.get("objects") or [])
        frame = camera.get("frame")
        if frame is None and self._image is None and camera == self._camera and objects == self._objects:
            return
        self._camera, self._objects = camera, objects
        if frame is None:
            self._motion = FaceMotion()
            self._image, self._frame_id = None, None
        elif frame.frame_id != self._frame_id:
            self._frame_id = frame.frame_id
            self._image = hologram(frame)
        if frame is not None:
            faces = self._motion.update(frame, self._image, camera.get("faces") or [])
            self._camera = dict(camera, faces=faces)
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        closure = self._shutter.currentValue()
        if closure < 1:
            self._draw_preview(painter)
        if closure > 0:
            draw_shutter(painter, self.rect(), closure)
        painter.end()

    def _draw_preview(self, painter: QPainter) -> None:
        frame_rect = QRectF(self.rect().adjusted(12, 6, -12, -10))
        image_rect = QRectF()
        if self._image is None:
            self._draw_placeholder(painter, frame_rect)
        else:
            image_rect = scaled_rect(self._image.width(), self._image.height(), frame_rect)
            faces = self._camera.get("faces") or []
            draw_transmission(painter, image_rect, self._image, self._camera["frame"].at, faces)
            if self._boxes_visible:
                self._draw_detections(painter, image_rect, faces)
            age = self._camera.get("age")
            if age is not None and age > CAMERA_STALE_SECONDS:
                painter.fillRect(image_rect, QColor(7, 17, 26, 150))
        self._draw_camera_meta(painter, image_rect if not image_rect.isEmpty() else frame_rect)

    def _draw_detections(self, painter: QPainter, image_rect: QRectF, faces: list[dict]) -> None:
        painter.setOpacity(.5)
        for obj in self._objects:
            label = str(obj.get("label") or "object")
            score = obj.get("score")
            self._draw_box(painter, image_rect, obj.get("box"), label,
                           f"{float(score) * 100:.0f}%" if isinstance(score, (int, float)) else "", OBJECT_COLOR)
        painter.setOpacity(1)
        for face in faces:
            look = face.get("expression") or ""
            self._draw_box(painter, image_rect, face.get("box"), face.get("name") or "Unknown face", "",
                           FACE_COLOR, below=look,
                           below_color=LOOK_COLOR if look and not look.startswith("neutral") else FACE_COLOR)

    def _draw_placeholder(self, painter: QPainter, rect: QRectF) -> None:
        painter.setPen(QPen(QColor("#274564"), 1))
        painter.setBrush(QColor("#0b1622"))
        painter.drawRoundedRect(rect, 4, 4)
        painter.setPen(QColor("#9badbf"))
        font = QFont()
        font.setPointSize(14)
        font.setBold(True)
        painter.setFont(font)
        state = self._camera.get("state")
        text = {"disabled": "Camera off: camera_enabled is false in local/settings.toml.\n"
                            "Start with --camera to use it for one run.",
                "starting": "Camera starting…",
                "waiting": "Waiting for the first frame…",
                "failed": "Camera failed: " + str(self._camera.get("failure") or "see the Logs tab"),
                }.get(state, "Camera unavailable this run.")
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, text)

    def _draw_box(self, painter, image_rect, box, label, details, color_name, below="", below_color=None) -> None:
        try:
            x, y, w, h = (float(v) for v in box)
        except (TypeError, ValueError):
            return
        color = QColor(color_name)
        painter.setPen(QPen(color, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        rect = QRectF(image_rect.left() + x * image_rect.width(), image_rect.top() + y * image_rect.height(),
                      w * image_rect.width(), h * image_rect.height())
        painter.drawRect(rect)
        draw_label(painter, rect.topLeft() + QPointF(0, -30), label, details, color)
        if below:   # What the face shows, under the box so close faces' labels stay apart.
            draw_label(painter, rect.bottomLeft() + QPointF(0, 6), below, "", QColor(below_color or color_name))

    def _draw_camera_meta(self, painter: QPainter, frame_rect: QRectF) -> None:
        """Live FPS (measured from new frame ids), or an honest STALE / NO SIGNAL chip."""
        age = self._camera.get("age")
        if age is None:
            text, color = "● NO SIGNAL", "#f0c45a"
        elif age > CAMERA_STALE_SECONDS:
            text, color = f"● STALE {age:.1f}s", "#f0c45a"
        else:
            fps = self._camera.get("fps")
            text, color = (f"● {float(fps):.0f} FPS" if fps else "● LIVE"), "#75ef63"
            if not self._camera.get("expressions"):
                text += "  ·  expressions off"
        font = QFont()
        font.setPointSize(10)
        font.setBold(True)
        painter.setFont(font)
        width = painter.fontMetrics().horizontalAdvance(text) + 16
        chip = QRectF(frame_rect.left() + 6, frame_rect.bottom() - 26, width, 20)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(4, 10, 17, 200))
        painter.drawRoundedRect(chip, 2, 2)
        painter.setPen(QColor(color))
        painter.drawText(chip, Qt.AlignmentFlag.AlignCenter, text)


def scaled_rect(image_w: int, image_h: int, bounds: QRectF) -> QRectF:
    """Fit without cropping or stretching (V2)."""
    if image_w <= 0 or image_h <= 0:
        return QRectF(bounds)
    scale = min(bounds.width() / image_w, bounds.height() / image_h)
    w, h = image_w * scale, image_h * scale
    return QRectF(bounds.left() + (bounds.width() - w) / 2.0, bounds.top() + (bounds.height() - h) / 2.0, w, h)


def draw_label(painter: QPainter, anchor: QPointF, label: str, details: str, color: QColor) -> None:
    text = label if not details else f"{label}  {details}"
    font = QFont()
    font.setPointSize(10)
    font.setBold(True)
    painter.setFont(font)
    metrics = painter.fontMetrics()
    width = min(max(metrics.horizontalAdvance(text) + 18, 70), 360)   # +4: bold text was elided at its exact width
    x = max(8.0, min(anchor.x(), painter.device().width() - width - 8))
    rect = QRectF(x, max(8.0, anchor.y()), width, 24)
    painter.setPen(Qt.PenStyle.NoPen)
    brush = QColor(color)
    brush.setAlpha(235)
    painter.setBrush(brush)
    painter.drawRoundedRect(rect, 2, 2)
    painter.setPen(QColor("#06101a"))
    painter.drawText(rect.adjusted(7, 0, -7, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                     metrics.elidedText(text, Qt.TextElideMode.ElideRight, width - 14))
