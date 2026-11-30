"""Face counting on a class photo (FR-1.15, D7): the `HeadCounter` port, its OpenCV YuNet adapter and the
annotated preview of D41 (green box per detected face, built in memory only)."""
from __future__ import annotations

import io
import os
import threading
from dataclasses import dataclass
from typing import Optional, Protocol

import cv2
import numpy as np
from PIL import Image

from app.errors import DetectorUnavailableError, UnreadablePhotoError

MAX_PIXELS = 40_000_000  # a 12 MP phone photo is far below; a forged 16000x16000 PNG would need ~2 GB to decode
MAX_SIDE = 2000  # long side after resize: keeps one detection well under 1 s (NFR-3)
PREVIEW_MAX_SIDE = 1280  # D41: enough to see each box on a projector, small enough to inline in the page
PREVIEW_JPEG_QUALITY = 80  # D41: a few hundred kB for a phone photo
BOX_COLOR = (0, 200, 0)  # green, in OpenCV's BGR order

FaceBox = tuple[int, int, int, int]  # x, y, width, height in pixels of the frame the detector saw


@dataclass(frozen=True)
class FaceDetection:
    """Faces found on one photo (D41). `frame_size` is the (width, height) of the image the boxes refer to,
    i.e. the decoded photo after the MAX_SIDE resize, so a drawer can rescale them to any display size."""

    boxes: tuple[FaceBox, ...]
    frame_size: tuple[int, int]

    @property
    def count(self) -> int:
        """D is the number of boxes: one source of truth for the figure and the picture."""
        return len(self.boxes)


class HeadCounter(Protocol):
    def detect_faces(self, image: bytes) -> FaceDetection:
        """Face boxes on an encoded image; the bytes are only used in memory (FR-1.17)."""

    def count_faces(self, image: bytes) -> int:
        """Number of faces on an encoded image (= len of the boxes of `detect_faces`)."""


class YuNetHeadCounter:
    """YuNet on the whole image (approach of tools_tests/head_count.py)."""

    def __init__(self, model_path: str, score_threshold: float = 0.4) -> None:
        self._model_path = model_path
        self._score_threshold = score_threshold
        self._detector: Optional[cv2.FaceDetectorYN] = None
        self._lock = threading.Lock()  # OpenCV detector objects are not thread-safe

    def detect_faces(self, image: bytes) -> FaceDetection:
        decoded = self._decode(image)
        height, width = decoded.shape[:2]
        with self._lock:
            detector = self._load_detector()
            detector.setInputSize((width, height))
            _, faces = detector.detect(decoded)
        # Each YuNet row is x, y, w, h, then landmarks and score: only the rectangle is kept (no identification, D7).
        boxes = () if faces is None else tuple(tuple(int(round(v)) for v in face[:4]) for face in faces)
        return FaceDetection(boxes=boxes, frame_size=(width, height))

    def count_faces(self, image: bytes) -> int:
        return self.detect_faces(image).count

    @staticmethod
    def _decode(image: bytes) -> np.ndarray:
        """Decode in memory (no temp file) and shrink so the long side is at most MAX_SIDE."""
        YuNetHeadCounter._check_dimensions(image)
        try:
            decoded = cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_COLOR)
        except cv2.error as exc:
            raise UnreadablePhotoError() from exc
        if decoded is None:
            raise UnreadablePhotoError()
        scale = min(1.0, MAX_SIDE / max(decoded.shape[:2]))
        if scale < 1.0:
            decoded = cv2.resize(decoded, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        return decoded

    @staticmethod
    def _check_dimensions(image: bytes) -> None:
        """Refuse a huge image from its header alone, before any pixel is decoded (decompression bomb)."""
        try:
            with Image.open(io.BytesIO(image)) as header:  # lazy: reads the header, not the pixels
                width, height = header.size
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise UnreadablePhotoError() from exc
        if width * height > MAX_PIXELS:
            raise UnreadablePhotoError()

    def _load_detector(self) -> cv2.FaceDetectorYN:
        """Create the detector once (model load is the slow part); the caller holds the lock."""
        if self._detector is None:
            if not os.path.isfile(self._model_path):
                raise DetectorUnavailableError()
            try:
                self._detector = cv2.FaceDetectorYN.create(
                    self._model_path, "", (320, 320), self._score_threshold, 0.3, 5000
                )
            except cv2.error as exc:  # corrupt or wrong model file
                raise DetectorUnavailableError() from exc
        return self._detector


def annotate_faces(image: bytes, detection: FaceDetection) -> bytes:
    """JPEG bytes of the photo with a green rectangle per detected face (D41), built in memory only.

    The photo is decoded again (same checks as the detector) rather than kept inside `FaceDetection`, so the
    port stays free of pixel arrays and fakes stay trivial. Raises UnreadablePhotoError if anything fails;
    the caller then shows the figures without the picture.
    """
    try:
        picture = YuNetHeadCounter._decode(image)
        scale = min(1.0, PREVIEW_MAX_SIDE / max(picture.shape[:2]))
        if scale < 1.0:
            picture = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        height, width = picture.shape[:2]
        frame_width, frame_height = detection.frame_size
        fx, fy = width / frame_width, height / frame_height  # boxes were measured on the detector's frame
        thickness = max(2, round(max(width, height) / 400))  # ~3 px at 1280: visible, does not hide the face
        for x, y, w, h in detection.boxes:
            cv2.rectangle(picture, (round(x * fx), round(y * fy)), (round((x + w) * fx), round((y + h) * fy)),
                          BOX_COLOR, thickness)
        ok, encoded = cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, PREVIEW_JPEG_QUALITY])
    except (cv2.error, ZeroDivisionError, ValueError) as exc:
        raise UnreadablePhotoError() from exc
    if not ok:
        raise UnreadablePhotoError()
    return encoded.tobytes()
