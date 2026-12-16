"""Move display overlays between face readings. No estimates go back to the camera."""
from collections import deque

from PySide6.QtGui import QImage

from ..vision import Frame


class FaceMotion:
    def __init__(self):
        # Short grayscale history to catch up from capture time when analysis finishes.
        self.frames = deque(maxlen=24)
        self.tracked_at = 0.
        self.session = None
        self.reading = None
        self.boxes = []

    def update(self, frame: Frame, image: QImage, faces: list[dict]) -> list[dict]:
        session = (frame.session_id, frame.width, frame.height)
        if session != self.session or (self.frames and frame.at < self.frames[-1][0]):
            self.frames.clear()
            self.session = session
            self.reading = None
        if not self.frames or self.frames[-1][0] != frame.at:
            thumb = image.scaledToWidth(320).convertToFormat(QImage.Format.Format_Grayscale8)
            self.frames.append((frame.at, thumb))
        if not faces or faces[0].get('at') is None or any(f.get('box') is None for f in faces):
            self.reading = None
            self.boxes = []
            return faces

        # All rows in a camera reading share one capture time. Keep names and
        # expressions fresh even when the same image is repainted.
        at = faces[0]['at']
        reading = (at, tuple(face.get('track_id') for face in faces))
        if reading != self.reading:
            self.reading = reading
            self.boxes = [face['box'] for face in faces]
            self.tracked_at = min(self.frames, key=lambda pair: abs(pair[0] - at))[0]
        if self.tracked_at < frame.at:
            try:
                import cv2
                import numpy as np
            except ImportError:  # GUI-only installs can still show the detector's boxes.
                return faces
            images = [im for t, im in self.frames if t >= self.tracked_at]
            # Bound catch-up cost on slow machines.
            if len(images) > 7:
                images = [images[round(i * (len(images)-1) / 6)] for i in range(7)]
            boxes = np.asarray(self.boxes, dtype=np.float32)
            for previous, current in zip(images, images[1:]):
                _advance(cv2, np, previous, current, boxes)
            self.boxes = boxes.tolist()
            self.tracked_at = frame.at
        return [dict(face, box=box) for face, box in zip(faces, self.boxes)]


def _advance(cv2, np, previous, current, boxes):
    """Follow the central facial features together, rejecting inconsistent motion."""
    size = np.array([current.width(), current.height()], dtype=np.float32)
    grid = np.mgrid[.2:.8:5j, .2:.8:5j].reshape(2, -1).T.astype(np.float32)
    points = (boxes[:, None, :2] + grid * boxes[:, None, 2:]) * size
    points = np.ascontiguousarray(points.reshape(-1, 2))

    def pixels(image):
        return np.frombuffer(image.constBits(), np.uint8).reshape(image.height(), image.width())

    moved, status, error = cv2.calcOpticalFlowPyrLK(
        pixels(previous), pixels(current), points, None, winSize=(15, 15), maxLevel=3)
    valid = (status.ravel() == 1) & (error.ravel() < 25)
    delta = (moved - points).reshape(len(boxes), -1, 2)
    for box, shifts, keep in zip(boxes, delta, valid.reshape(len(boxes), -1)):
        if keep.sum() < 6:
            continue
        shifts = shifts[keep]
        median = np.median(shifts, axis=0)
        if (np.abs(median) > size * .25).any():
            continue
        agreeing = (np.max(np.abs(shifts - median), axis=1) < 3).sum()
        if agreeing >= 6 and agreeing > len(shifts) / 2:
            box[:2] = np.clip(box[:2] + median / size, -box[2:] / 2, 1 - box[2:] / 2)
