"""Operator preview only. Exercise the real Qt controls with synthetic frames."""
import os
import unittest
from types import SimpleNamespace

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, 'PySide6 is not installed')
class VisionPanelTests(unittest.TestCase):
    def setUp(self):
        from r3x.gui.dashboard import LandscapeCameraPanel
        from r3x.gui.vision import VisionPanel
        self.app = QApplication.instance() or QApplication([])
        self.view = VisionPanel()
        self.view.setMinimumSize(260, 0)
        self.panel = LandscapeCameraPanel('01', 'Visual feed', self.view)
        self.panel.resize(351, 224)
        self.panel.show()
        self.addCleanup(self.panel.deleteLater)
        self.app.processEvents()
        self.button = self.panel.preview_button
        self.motion = self.view._shutter

    def test_covered_view_ignores_frames_while_the_camera_mailbox_keeps_updating(self):
        from r3x.gui.feed import DashboardFeed, LiveParts
        from r3x.vision import Frame
        latest = [None]
        camera = SimpleNamespace(hub=SimpleNamespace(peek=lambda: latest[0]), failure=None,
                                 latest=lambda now: [{'box': [.4, .35, .2, .3]}])
        feed = DashboardFeed(clock=lambda: 10.)
        feed.attach(LiveParts(camera=camera))

        def send(number, bgr):
            latest[0] = Frame(str(number), 'test', 'test', 10., 80, 45, bytes(bgr)*80*45)
            snap = feed.snapshot()
            self.view.set_snapshot(snap)
            self.assertIs(snap['camera']['frame'], latest[0])
            self.assertEqual(len(snap['camera']['faces']), 1)

        send(1, (0, 0, 255))
        self.button.click()
        self.motion.setCurrentTime(self.motion.duration())
        self.assertEqual(self.button.text(), 'SHOW')
        closed = self.view.grab().toImage()
        send(2, (255, 0, 0))
        self.assertIsNone(self.view._image)
        self.assertFalse(self.view._camera)
        self.assertEqual(self.view.grab().toImage(), closed)
        self.button.click()
        send(3, (0, 255, 0))
        self.motion.setCurrentTime(0)
        self.assertEqual(self.button.text(), 'HIDE')
        opened = self.view.grab().toImage()
        color = opened.pixelColor(opened.rect().center())
        self.assertGreater(color.green(), 110)
        self.assertGreater(color.green(), color.blue())
        self.assertEqual(self.view._frame_id, '3')

    def test_boxes_toggle_both_overlays_without_changing_the_face_glow(self):
        from PySide6.QtCore import QRectF
        from r3x.gui.vision import scaled_rect
        from r3x.vision import Frame
        frame = Frame('a', 'test', 'test', 1., 320, 180, bytes([150])*320*180*3)
        snapshot = {'camera': {'frame': frame, 'age': 0., 'expressions': True,
                               'faces': [{'box': [.2, .35, .16, .26], 'name': 'Rex'}]},
                    'objects': [{'box': [.68, .35, .16, .26], 'label': 'cup', 'score': .9}]}
        self.view.set_snapshot(snapshot)
        shown = self.view.grab().toImage()
        toggle = self.panel.boxes_button
        self.assertEqual(toggle.text(), 'OBJECTS')
        toggle.click()
        hidden = self.view.grab().toImage()
        w, h = shown.width(), shown.height()
        for x in (0, w // 2):
            self.assertNotEqual(shown.copy(x, 0, w//2, h), hidden.copy(x, 0, w//2, h))
        rect = scaled_rect(320, 180, QRectF(self.view.rect().adjusted(12, 6, -12, -10)))
        x = round((rect.left() + rect.width() * .28) * shown.devicePixelRatio())
        self.assertEqual(shown.pixelColor(x, h//2), hidden.pixelColor(x, h//2))
        self.button.click()
        self.motion.setCurrentTime(self.motion.duration())
        self.button.click()
        self.motion.setCurrentTime(0)
        self.view.set_snapshot(snapshot)
        self.assertEqual(self.view.grab().toImage(), hidden)
        toggle.click()
        self.assertEqual(self.view.grab().toImage(), shown)

    def test_hologram_follows_multiple_faces_and_fades_the_room(self):
        from r3x.vision import Frame
        pixels = bytes([170, 170, 170])*320*180
        frame = Frame('a', 'test', 'test', 1., 320, 180, pixels)
        faces = [{'box': [x, .37, .16, .26]} for x in (.17, .67)]
        def render(rows):
            self.view.set_snapshot({'camera': {'frame': frame, 'age': 0., 'faces': rows}})
            return self.view.grab().toImage()
        image = render(faces)
        from PySide6.QtCore import QRectF
        from r3x.gui.vision import scaled_rect
        rect = scaled_rect(320, 180, QRectF(self.view.rect().adjusted(12, 6, -12, -10)))
        def column(fraction):
            return round((rect.left() + fraction * rect.width()) * image.devicePixelRatio())
        x, y = column(.25), round(rect.center().y() * image.devicePixelRatio())
        for cx in (x, column(.75)):
            color = image.pixelColor(cx, y)
            self.assertGreater(color.green(), color.blue() + 40)
            self.assertGreater(color.green(), color.red() + 40)
        # Average across grain. The room remains visible, including with no
        # faces, but the halo should end just outside each tracked cheek.
        def green(img, cx):
            return sum(img.pixelColor(cx+i, y+j).green()
                       for i in range(-3, 4) for j in range(-3, 4)) / 49
        room = green(image, column(.5))
        self.assertGreater(room, 35)
        self.assertLess(room, green(image, x) * .55)
        self.assertAlmostEqual(green(image, column(.36)), room, delta=12)
        self.assertAlmostEqual(green(render([]), x), room, delta=12)
        self.assertEqual(frame.pixels, bytes([170, 170, 170])*320*180)

    def test_glow_follows_motion_between_delayed_face_readings_with_objects_hidden(self):
        try:
            import cv2  # noqa: F401
            import numpy as np
        except (ImportError, RuntimeError) as exc:
            self.skipTest(f'live camera dependencies unavailable: {exc}')
        from PySide6.QtCore import QRectF
        from r3x.gui.feed import DashboardFeed, LiveParts
        from r3x.gui.vision import scaled_rect
        from r3x.vision import Frame
        self.panel.boxes_button.click()
        feed = DashboardFeed(clock=lambda: frame.at)
        camera = SimpleNamespace(hub=SimpleNamespace(peek=lambda: frame), failure=None,
                                 latest=lambda now: rows)
        feed.attach(LiveParts(camera=camera))
        texture = np.random.default_rng(5).integers(70, 225, (64, 56, 3), dtype=np.uint8)
        rows = []
        for tick in range(15):
            x = 40 + 12 * min(tick, 20 - tick)
            pixels = np.full((180, 320, 3), 150, dtype=np.uint8)
            pixels[55:119, x:x+56] = texture
            frame = Frame(str(tick), 'test', 'test', tick/20, 320, 180, pixels.tobytes())
            # A reading arrives four frames late, including one just after a reversal.
            if tick in (4, 13):
                old_x = 40 + 12 * (tick - 4)
                rows = [{'at': (tick-4)/20, 'box': [old_x/320, 55/180, 56/320, 64/180]}]
            self.view.set_snapshot(feed.snapshot())
            if rows:
                box = self.view._camera['faces'][0]['box']
                self.assertAlmostEqual(box[0]*320, x, delta=2)
                self.assertEqual(rows[0]['box'][0], old_x/320)
            if tick == 10:
                image = self.view.grab().toImage()
                rect = scaled_rect(320, 180, QRectF(self.view.rect().adjusted(12, 6, -12, -10)))
                def green(cx):
                    col = round((rect.left() + cx/320 * rect.width()) * image.devicePixelRatio())
                    return sum(image.pixelColor(col+i, image.height()//2).green() for i in range(-4, 5))
                self.assertGreater(green(x+28), 1.6 * green(old_x+28))
        rows = []
        self.view.set_snapshot(feed.snapshot())
        self.assertEqual(self.view._camera['faces'], [])

    def test_flat_feed_has_grain_that_only_moves_with_frame_time(self):
        from r3x.vision import Frame
        def sample(at):
            frame = Frame(str(at), 'test', 'test', at, 320, 180, bytes([120])*320*180*3)
            self.view.set_snapshot({'camera': {'frame': frame, 'age': 0.}})
            image = self.view.grab().toImage()
            row = image.height() // 2
            return [image.pixelColor(image.width()//2+i, row).green() for i in range(-25, 25)]
        strip = sample(1.)
        self.assertGreater(max(strip) - min(strip), 15)
        self.assertEqual(strip, sample(1.))
        self.assertNotEqual(strip, sample(1.1))

    def test_interference_is_brief_and_reproducible_on_held_frames(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QImage, QPainter
        from r3x.gui.vision import _interference
        source = QImage(160, 90, QImage.Format.Format_RGB32)
        source.fill(QColor("#32bb70"))

        def render(at):
            result = source.copy()
            with QPainter(result) as painter:
                _interference(painter, QRectF(source.rect()), source, at)
            return result

        dips = bands = 0
        for tick in range(360):
            at = tick / 20
            frame = render(at)
            if frame == source:
                continue
            self.assertEqual(frame, render(at))
            dips += 1
            self.assertLess(frame.pixelColor(0, 0).green(), source.pixelColor(0, 0).green())
            bands += any(frame.pixelColor(80, y) != frame.pixelColor(0, 0) for y in range(90))
        self.assertGreater(bands, 0)
        self.assertLess(dips, 36)

    def test_tears_wrap_whole_rows_and_hold_until_the_next_frame(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QImage, QPainter
        from r3x.gui.vision import _paint_signal, draw_transmission
        source = QImage(160, 90, QImage.Format.Format_RGB32)
        source.fill(QColor("#32bb70"))

        def render(draw, at):
            result = source.copy()
            with QPainter(result) as painter:
                draw(painter, QRectF(source.rect()), source, at, [{'box': [.35, .2, .3, .6]}])
            return result

        torn = render(draw_transmission, 2.45)
        self.assertEqual(torn, render(draw_transmission, 2.45))
        clean = render(_paint_signal, 2.45)
        shifts = set()
        for y in range(source.height()):
            row = bytes(clean.constScanLine(y))
            shifted = bytes(torn.constScanLine(y))
            start = (row + row).find(shifted)
            self.assertGreaterEqual(start, 0)
            self.assertEqual(start % 4, 0)
            shifts.add(start // 4)
        self.assertIn(0, shifts)
        self.assertGreater(len(shifts), 2)
        self.assertEqual(render(draw_transmission, 2.8), render(_paint_signal, 2.8))

    def test_mid_slide_reversal_preserves_position_even_without_a_camera(self):
        self.button.click()
        self.motion.setCurrentTime(self.motion.duration() // 2)
        halfway = self.view.grab().toImage()
        self.button.click()
        self.assertEqual(self.view.grab().toImage(), halfway)
        self.assertEqual(self.motion.direction(), self.motion.Direction.Backward)
        self.motion.setCurrentTime(0)
        self.assertNotEqual(self.view.grab().toImage(), halfway)
