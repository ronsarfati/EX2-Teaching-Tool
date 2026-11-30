"""D41 (annotated one-off preview of the class photo) and D42 (tighter missing margin, photo hint).

Covers FR-1.15-FR-1.17, D7, D21, D41, D42. Only synthetic images: no class photo is used (D25).
"""
import base64
import builtins
import io
import logging
import os
import re
import sqlite3
import tempfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from app import create_app
from app.adapters.head_counter import FaceDetection, YuNetHeadCounter, annotate_faces
from app.errors import UnreadablePhotoError
from app.services import consistency
from app.services.consistency import ConsistencyResult
from tests.fakes import FakeHeadCounter

HINT = "Before taking the photo, ask everyone to look up at the camera: hidden or lowered faces are not counted."
CAPTION = "Shown once, not saved. Green boxes = detected faces."
MODEL = os.environ.get("YUNET_MODEL_PATH", "models/face_detection_yunet_2023mar.onnx")
needs_model = pytest.mark.skipif(not os.path.isfile(MODEL), reason="YuNet model file not present")
DATA_URI = re.compile(r'<img src="data:image/jpeg;base64,([A-Za-z0-9+/=]+)" alt="([^"]*)"')


def synthetic_photo(width: int = 800, height: int = 600, ext: str = ".png") -> bytes:
    """Plain grey picture: stands in for a class photo without any person on it."""
    ok, encoded = cv2.imencode(ext, np.full((height, width, 3), 128, np.uint8))
    assert ok
    return encoded.tobytes()


def green_mask(picture: np.ndarray) -> np.ndarray:
    return (picture[:, :, 1] > 150) & (picture[:, :, 0] < 90) & (picture[:, :, 2] < 90)


def lecturer_client(config, clock, counter):
    app = create_app(config, clock=clock, head_counter=counter)
    client = app.test_client()
    client.post("/lecturer/login", data={"pin": "1234"})
    client.post("/lecturer/sessions")
    return client, app


def upload(client, data: bytes, session_id: int = 1):
    return client.post(f"/lecturer/sessions/{session_id}/photo",
                       data={"photo": (io.BytesIO(data), "p.png")}, content_type="multipart/form-data")


BOXES = ((100, 100, 80, 80), (400, 200, 90, 90))


@pytest.fixture
def counter() -> FakeHeadCounter:
    return FakeHeadCounter(boxes=BOXES, frame_size=(800, 600))


# ---- port and fakes ----

def test_fake_returns_boxes_and_count_matches():
    """Covers D41: detect_faces gives the boxes; count_faces stays len(boxes) for older callers."""
    fake = FakeHeadCounter(boxes=BOXES, frame_size=(800, 600))
    detection = fake.detect_faces(b"x")
    assert detection.boxes == BOXES and detection.frame_size == (800, 600)
    assert detection.count == 2 and fake.count_faces(b"x") == 2


def test_fake_without_boxes_still_follows_count():
    fake = FakeHeadCounter(count=5)
    assert fake.count_faces(b"x") == 5 and len(fake.detect_faces(b"x").boxes) == 5


@needs_model
def test_real_detector_returns_frame_of_resized_image():
    """Covers D41: boxes are in the decoded image after the MAX_SIDE resize (4000x3000 -> 2000x1500)."""
    detection = YuNetHeadCounter(MODEL).detect_faces(synthetic_photo(4000, 3000))
    assert detection.boxes == () and detection.frame_size == (2000, 1500) and detection.count == 0


# ---- drawing ----

def test_annotation_draws_green_box_and_downscales():
    """Covers D41: green box at the rescaled place, long side <= 1280, JPEG output."""
    photo = synthetic_photo(4000, 3000)
    detection = FaceDetection(boxes=((500, 500, 400, 400),), frame_size=(2000, 1500))  # detector frame
    jpeg = annotate_faces(photo, detection)
    assert jpeg[:3] == b"\xff\xd8\xff"
    picture = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert picture.shape[:2] == (960, 1280)
    mask = green_mask(picture)
    assert mask.sum() > 0
    ys, xs = np.nonzero(mask)
    # 500..900 on a 2000-wide frame -> 320..576 on a 1280-wide preview (tolerance for line thickness)
    assert abs(xs.min() - 320) <= 4 and abs(xs.max() - 576) <= 4
    assert abs(ys.min() - 320) <= 4 and abs(ys.max() - 576) <= 4


def test_annotation_without_faces_has_no_green():
    jpeg = annotate_faces(synthetic_photo(), FaceDetection(boxes=(), frame_size=(800, 600)))
    picture = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert picture.shape[:2] == (600, 800) and green_mask(picture).sum() == 0  # small photo: not upscaled


@pytest.mark.parametrize("data", [b"not an image", b""])
def test_annotation_of_unreadable_bytes_raises_project_error(data):
    with pytest.raises(UnreadablePhotoError):
        annotate_faces(data, FaceDetection(boxes=(), frame_size=(800, 600)))


@needs_model
def test_real_detection_then_annotation_round_trip():
    photo = synthetic_photo(1600, 1200, ".jpg")
    detection = YuNetHeadCounter(MODEL).detect_faces(photo)
    assert annotate_faces(photo, detection)[:3] == b"\xff\xd8\xff"


# ---- route ----

def test_result_page_inlines_annotated_preview(config, clock, counter):
    """Covers D41: one data: URI <img>, decodable JPEG, alt text with N faces, caption."""
    client, _ = lecturer_client(config, clock, counter)
    html = upload(client, synthetic_photo()).get_data(as_text=True)
    found = DATA_URI.findall(html)
    assert len(found) == 1
    encoded, alt = found[0]
    picture = cv2.imdecode(np.frombuffer(base64.b64decode(encoded), np.uint8), cv2.IMREAD_COLOR)
    assert picture is not None and green_mask(picture).sum() > 0
    assert alt == "Class photo with 2 detected faces outlined (not stored)"
    assert CAPTION in html
    # the figures come first, the picture under them
    assert html.index("detected <strong>2</strong>") < html.index("data:image/jpeg")


def test_photo_responses_are_no_store(config, clock, counter):
    client, _ = lecturer_client(config, clock, counter)
    assert upload(client, synthetic_photo()).headers["Cache-Control"] == "no-store"
    assert client.get("/lecturer/sessions/1/photo").headers["Cache-Control"] == "no-store"


def test_preview_gone_on_reload(config, clock, counter):
    """Covers D41: a later GET shows no picture; the image is reachable by no URL."""
    client, _ = lecturer_client(config, clock, counter)
    upload(client, synthetic_photo())
    html = client.get("/lecturer/sessions/1/photo").get_data(as_text=True)
    assert "data:image" not in html and "<img" not in html
    assert client.get("/api/sessions/1/attendance").get_json()["head_count"] == 2  # only D is kept


def test_no_image_bytes_in_database(config, clock, counter):
    """Covers D41, FR-1.17: no blob and no long text in any table after an upload."""
    client, _ = lecturer_client(config, clock, counter)
    html = upload(client, synthetic_photo()).get_data(as_text=True)
    preview_b64 = DATA_URI.findall(html)[0][0]
    with sqlite3.connect(config.database_path) as db:
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            for row in db.execute(f'SELECT * FROM "{table}"'):
                for value in row:
                    assert not isinstance(value, (bytes, memoryview)), table
                    assert not (isinstance(value, str) and len(value) > 500), table
    raw = b"".join(p.read_bytes() for p in Path(config.database_path).parent.glob(Path(config.database_path).name + "*"))
    assert preview_b64[:64].encode() not in raw and b"\xff\xd8\xff" not in raw


def test_no_file_written_during_upload(config, clock, counter, tmp_path, monkeypatch):
    """Covers D41, FR-1.17: no write outside the SQLite files, no cv2.imwrite, temp dir and cwd untouched."""
    client, _ = lecturer_client(config, clock, counter)
    private_tmp = tmp_path / "private-tmp"
    private_tmp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(private_tmp))
    db_prefix = os.path.abspath(config.database_path)
    violations = []
    real_open, real_os_open = builtins.open, os.open
    write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

    def allowed(path):
        try:
            return os.path.abspath(os.fsdecode(path)).startswith(db_prefix)
        except TypeError:
            return True  # file descriptor

    def guarded_open(file, mode="r", *args, **kwargs):
        if any(c in str(mode) for c in "wax+") and not allowed(file):
            violations.append(("open", str(file)))
        return real_open(file, mode, *args, **kwargs)

    def guarded_os_open(path, flags, *args, **kwargs):
        if flags & write_flags and not allowed(path):
            violations.append(("os.open", str(path)))
        return real_os_open(path, flags, *args, **kwargs)

    cwd_before = sorted(p.name for p in Path.cwd().iterdir())
    instance = Path.cwd() / "instance"
    instance_before = sorted(p.name for p in instance.iterdir()) if instance.is_dir() else None
    monkeypatch.setattr(builtins, "open", guarded_open)
    monkeypatch.setattr(os, "open", guarded_os_open)
    monkeypatch.setattr(cv2, "imwrite", lambda *a, **k: violations.append(("cv2.imwrite", a[0])))
    try:
        response = upload(client, synthetic_photo())
    finally:
        monkeypatch.undo()
    assert response.status_code == 200 and "data:image/jpeg" in response.get_data(as_text=True)
    assert violations == []
    assert list(private_tmp.rglob("*")) == []
    assert sorted(p.name for p in Path.cwd().iterdir()) == cwd_before
    assert (sorted(p.name for p in instance.iterdir()) if instance.is_dir() else None) == instance_before


def test_preview_never_logged(config, clock, counter, caplog):
    client, _ = lecturer_client(config, clock, counter)
    with caplog.at_level(logging.DEBUG):
        upload(client, synthetic_photo())
    assert "data:image" not in caplog.text and "base64" not in caplog.text


def test_undecodable_photo_still_shows_figures(config, clock):
    """Covers D41 graceful fallback: the counter answered but the bytes cannot be drawn."""
    client, _ = lecturer_client(config, clock, FakeHeadCounter(count=3))
    response = upload(client, b"fake-image-bytes")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "<strong>0</strong> / detected <strong>3</strong>" in html and "consistent" in html
    assert "<img" not in html and CAPTION not in html


def test_unexpected_drawing_failure_degrades_and_logs_type_only(config, clock, counter, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.web.lecturer_routes.annotate_faces", broken)
    client, _ = lecturer_client(config, clock, counter)
    with caplog.at_level(logging.WARNING):
        response = upload(client, synthetic_photo())
    html = response.get_data(as_text=True)
    assert response.status_code == 200 and "detected <strong>2</strong>" in html and "<img" not in html
    assert "Class photo preview skipped (RuntimeError)" in caplog.text
    assert client.get("/api/sessions/1/attendance").get_json()["head_count"] == 2


# ---- D42 ----

def test_d42_constants():
    assert (consistency.MIN_MISSING, consistency.MISSING_RATIO_PERCENT) == (6, 10)
    assert (consistency.MIN_EXTRA, consistency.EXTRA_RATIO_PERCENT) == (4, 10)  # extra side unchanged


@pytest.mark.parametrize("n, lower, upper", [(20, 14, 24), (30, 24, 34), (45, 39, 50), (10, 4, 14), (2, -4, 6)])
def test_d42_examples(n, lower, upper):
    result = ConsistencyResult.evaluate(n, n)
    assert (result.lower, result.upper) == (lower, upper)
    assert ConsistencyResult.evaluate(n, lower).consistent and ConsistencyResult.evaluate(n, upper).consistent
    assert not ConsistencyResult.evaluate(n, lower - 1).consistent
    assert not ConsistencyResult.evaluate(n, upper + 1).consistent


def test_d42_two_checkins_one_face_is_consistent():
    assert ConsistencyResult.evaluate(2, 1).label() == "consistent"


def test_d42_hint_on_upload_page(config, clock, counter):
    client, _ = lecturer_client(config, clock, counter)
    assert HINT in client.get("/lecturer/sessions/1/photo").get_data(as_text=True)
    assert HINT in upload(client, synthetic_photo()).get_data(as_text=True)
