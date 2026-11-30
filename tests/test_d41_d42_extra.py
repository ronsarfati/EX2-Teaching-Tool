"""Extra tests for D41 (one-off annotated class photo preview) and D42 (tighter missing-side tolerance).

Covers FR-1.15-FR-1.17, D7, D21, D22, D25, D41, D42. Only synthetic images are used (no class photo, D21/D25).
"""
import base64
import io
import os
import re

import cv2
import numpy as np
import pytest
from PIL import Image, ImageOps

from app import create_app
from app.adapters.head_counter import PREVIEW_MAX_SIDE, FaceDetection, YuNetHeadCounter, annotate_faces
from tests.fakes import FakeHeadCounter

MODEL = os.environ.get("YUNET_MODEL_PATH", "models/face_detection_yunet_2023mar.onnx")
needs_model = pytest.mark.skipif(not os.path.isfile(MODEL), reason="YuNet model file not present")
DATA_URI = re.compile(r'<img src="data:image/jpeg;base64,([A-Za-z0-9+/=]+)"')
CSS = os.path.join(os.path.dirname(__file__), "..", "app", "static", "app.css")


# ---------- helpers ----------

def green_mask(picture: np.ndarray) -> np.ndarray:
    return (picture[:, :, 1] > 150) & (picture[:, :, 0] < 90) & (picture[:, :, 2] < 90)


def red_mask(picture: np.ndarray) -> np.ndarray:
    return (picture[:, :, 2] > 150) & (picture[:, :, 0] < 90) & (picture[:, :, 1] < 90)


def bbox(mask: np.ndarray):
    ys, xs = np.nonzero(mask)
    return xs.min(), ys.min(), xs.max(), ys.max()


def preview_of(html: str) -> np.ndarray:
    found = DATA_URI.findall(html)
    assert len(found) == 1, "exactly one inline preview expected"
    picture = cv2.imdecode(np.frombuffer(base64.b64decode(found[0]), np.uint8), cv2.IMREAD_COLOR)
    assert picture is not None
    return picture


def jpeg_with_orientation(orientation: int, width: int = 600, height: int = 300) -> bytes:
    """Stored (raw) pixels: grey landscape with a red square near the top-left; EXIF Orientation tag set."""
    raw = Image.new("RGB", (width, height), (128, 128, 128))
    raw.paste((230, 20, 20), (40, 30, 120, 110))  # red marker: x 40..119, y 30..109 in raw pixels
    exif = Image.Exif()
    exif[0x0112] = orientation
    buffer = io.BytesIO()
    raw.save(buffer, "JPEG", quality=95, exif=exif.tobytes())
    return buffer.getvalue()


class MarkerDetector:
    """Fake detector that 'finds a face' where the red marker is, in the frame the real adapter decodes.

    It uses the same decoding path as YuNetHeadCounter (EXIF handling + MAX_SIDE resize), so the box is in the
    detector's frame, exactly as a real detection would be (D41).
    """

    def __init__(self):
        self.frames = []

    def detect_faces(self, image: bytes) -> FaceDetection:
        frame = YuNetHeadCounter._decode(image)
        self.frames.append(frame.shape[:2])
        x0, y0, x1, y1 = bbox(red_mask(frame))
        box = (int(x0), int(y0), int(x1 - x0 + 1), int(y1 - y0 + 1))
        return FaceDetection(boxes=(box,), frame_size=(frame.shape[1], frame.shape[0]))

    def count_faces(self, image: bytes) -> int:
        return self.detect_faces(image).count


def make_client(config, clock, counter, login=True, open_session=True):
    app = create_app(config, clock=clock, head_counter=counter)
    client = app.test_client()
    if login:
        client.post("/lecturer/login", data={"pin": "1234"})
    if open_session:
        app.extensions["services"]["session_service"].open_session()
    return client, app


def upload(client, data: bytes, name: str = "p.jpg", session_id: int = 1):
    return client.post(f"/lecturer/sessions/{session_id}/photo",
                       data={"photo": (io.BytesIO(data), name)}, content_type="multipart/form-data")


def check_in_many(app, count: int):
    """`count` distinct phones check in through the real HTTP flow (QR then code, D30/D33)."""
    service = app.extensions["services"]["session_service"]
    for i in range(count):
        phone = app.test_client()
        state = service.projector_state()
        phone.get(state.check_in_url.split("test.example")[1])
        response = phone.post("/checkin", data={"nickname": f"Student{i}", "code": state.code})
        assert response.status_code in (200, 302, 303)


# ---------- 1. EXIF orientation ----------

@pytest.mark.parametrize("orientation", [3, 6])
def test_exif_orientation_boxes_and_preview_share_frame(config, clock, orientation):
    """Covers D41: detection and drawing decode the photo the same way, so the green box surrounds the marker
    even when the JPEG carries an EXIF Orientation tag (3 = 180 deg, 6 = 90 deg clockwise)."""
    photo = jpeg_with_orientation(orientation)
    detector = MarkerDetector()
    client, _ = make_client(config, clock, detector)
    html = upload(client, photo).get_data(as_text=True)
    assert "detected <strong>1</strong>" in html
    # EXIF really applied by the detector's decode: 180 deg moves the marker, 90 deg swaps width and height.
    expected = {3: ((300, 600), (480, 190, 80, 80)), 6: ((600, 300), (190, 40, 80, 80))}[orientation]
    assert detector.frames[0] == expected[0]
    assert all(abs(a - b) <= 2 for a, b in zip(detector.detect_faces(photo).boxes[0], expected[1]))
    picture = preview_of(html)
    # Same frame for detection and preview (no rescale here: 600x300 < 1280).
    assert picture.shape[:2] == detector.frames[0]
    gx0, gy0, gx1, gy1 = bbox(green_mask(picture))
    rx0, ry0, rx1, ry1 = bbox(red_mask(picture))
    # Green rectangle drawn on the outline of the detected red square (tolerance: line thickness + JPEG).
    for g, r in ((gx0, rx0), (gy0, ry0), (gx1, rx1), (gy1, ry1)):
        assert abs(int(g) - int(r)) <= 5, (orientation, (gx0, gy0, gx1, gy1), (rx0, ry0, rx1, ry1))


@pytest.mark.parametrize("orientation", [3, 6])
def test_exif_orientation_preview_is_upright(orientation):
    """Covers D41: the preview is shown the way the phone shows the photo (EXIF applied), so the boxes the lecturer
    sees match what the lecturer took."""
    photo = jpeg_with_orientation(orientation)
    upright = cv2.cvtColor(np.array(ImageOps.exif_transpose(Image.open(io.BytesIO(photo))).convert("RGB")),
                           cv2.COLOR_RGB2BGR)
    jpeg = annotate_faces(photo, FaceDetection(boxes=(), frame_size=(upright.shape[1], upright.shape[0])))
    picture = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert picture.shape[:2] == upright.shape[:2]
    assert bbox(red_mask(picture)) == pytest.approx(bbox(red_mask(upright)), abs=3)


# ---------- 2. size of the response for a 12 MP photo ----------

def realistic_12mp_jpeg() -> bytes:
    """4000x3000 smooth gradients + mild noise: compresses like a real photo (not like flat grey)."""
    rng = np.random.default_rng(0)
    y, x = np.mgrid[0:3000, 0:4000]
    base = np.stack([(x / 16) % 256, (y / 12) % 256, ((x + y) / 28) % 256], axis=-1)
    noisy = np.clip(base + rng.normal(0, 6, base.shape), 0, 255).astype(np.uint8)
    ok, encoded = cv2.imencode(".jpg", noisy, [cv2.IMWRITE_JPEG_QUALITY, 85])
    assert ok
    return encoded.tobytes()


def test_12mp_photo_preview_size(config, clock, capsys):
    """Covers D41 (PREVIEW_MAX_SIDE 1280) and NFR (page weight): long side <= 1280, page < 1 MB."""
    photo = realistic_12mp_jpeg()
    counter = FakeHeadCounter(boxes=((500, 400, 120, 120), (1500, 900, 110, 110)), frame_size=(2000, 1500))
    client, _ = make_client(config, clock, counter)
    response = upload(client, photo)
    assert response.status_code == 200
    body = response.get_data()
    picture = preview_of(body.decode())
    assert max(picture.shape[:2]) <= PREVIEW_MAX_SIDE and picture.shape[:2] == (960, 1280)
    jpeg_len = len(base64.b64decode(DATA_URI.findall(body.decode())[0]))
    with capsys.disabled():
        print(f"\n[D41 size] upload {len(photo)/1e6:.2f} MB -> preview JPEG {jpeg_len/1e3:.0f} kB, "
              f"HTML page {len(body)/1e3:.0f} kB")
    assert len(body) < 1_000_000


def test_worst_case_noise_12mp_page_under_1mb(config, clock, capsys):
    """Worst case for JPEG (pure noise 4000x3000, ~10 MB upload): the page must still stay < 1 MB."""
    rng = np.random.default_rng(1)
    ok, encoded = cv2.imencode(".jpg", rng.integers(0, 256, (3000, 4000, 3), dtype=np.uint8),
                               [cv2.IMWRITE_JPEG_QUALITY, 90])
    client, _ = make_client(config, clock, FakeHeadCounter(count=0))
    body = upload(client, encoded.tobytes()).get_data()
    with capsys.disabled():
        print(f"\n[D41 size, worst case] upload {len(encoded)/1e6:.2f} MB -> HTML page {len(body)/1e3:.0f} kB")
    assert max(preview_of(body.decode()).shape[:2]) == 1280
    assert len(body) < 1_000_000


# ---------- 3. phone width ----------

def test_preview_css_fits_phone_width():
    """Covers D41 / NFR mobile-first: the inline image never overflows a phone screen."""
    css = open(CSS, encoding="utf-8").read()
    rule = re.search(r"\.cp-preview\s+img\s*\{([^}]*)\}", css)
    assert rule, ".cp-preview img rule missing"
    declarations = {k.strip(): v.strip() for k, v in
                    (d.split(":", 1) for d in rule.group(1).split(";") if ":" in d)}
    assert declarations.get("max-width") == "100%"
    assert declarations.get("height") == "auto"


def test_preview_markup_uses_css_class(config, clock):
    client, _ = make_client(config, clock, FakeHeadCounter(count=1))
    html = upload(client, jpeg_with_orientation(1)).get_data(as_text=True)
    assert '<figure class="cp-preview">' in html
    img_tag = re.search(r"<img [^>]*>", html).group(0)
    assert "width=" not in img_tag and "style=" not in img_tag  # no fixed size that would beat the CSS


# ---------- 4. D42 limits through the HTTP API ----------

@pytest.mark.parametrize("n, anomaly_d, consistent_d", [(30, 23, 24), (45, 38, 39)])
def test_d42_exact_limits_through_http(config, clock, n, anomaly_d, consistent_d):
    """Covers D42 (missing side max(6, ceil(10 % N))), FR-1.16, D31 (a new photo replaces D): real check-ins."""
    counter = FakeHeadCounter(count=anomaly_d)
    client, app = make_client(config, clock, counter)
    check_in_many(app, n)
    assert client.get("/api/sessions/1/attendance").get_json()["n"] == n

    html = upload(client, jpeg_with_orientation(1)).get_data(as_text=True)
    assert f"Checked in <strong>{n}</strong> / detected <strong>{anomaly_d}</strong> /\n  <strong>anomaly</strong>" in html
    data = client.get("/api/sessions/1/attendance").get_json()
    assert (data["head_count"], data["consistency"]) == (anomaly_d, "anomaly")

    counter.count = consistent_d
    html = upload(client, jpeg_with_orientation(1)).get_data(as_text=True)
    assert f"detected <strong>{consistent_d}</strong> /\n  <strong>consistent</strong>" in html
    data = client.get("/api/sessions/1/attendance").get_json()
    assert (data["head_count"], data["consistency"]) == (consistent_d, "consistent")


# ---------- 5. security ----------

def test_photo_post_without_pin_is_refused(config, clock):
    """Covers D22, D41: no login -> redirect to login, detector never called, no preview, D unchanged."""
    counter = FakeHeadCounter(count=3)
    client, app = make_client(config, clock, counter, login=False)
    response = upload(client, jpeg_with_orientation(1))
    assert response.status_code in (302, 303) and "/lecturer/login" in response.headers["Location"]
    assert b"data:image" not in response.get_data()
    assert counter.received == []
    assert app.extensions["services"]["sessions"].get(1).head_count is None


def test_photo_post_with_wrong_pin_then_upload_is_refused(config, clock):
    counter = FakeHeadCounter(count=3)
    client, _ = make_client(config, clock, counter, login=False)
    client.post("/lecturer/login", data={"pin": "0000"})
    response = upload(client, jpeg_with_orientation(1))
    assert response.status_code in (302, 303) and counter.received == []


def test_student_client_cannot_get_preview(config, clock):
    """A student phone (no lecturer flag) after the lecturer's upload sees nothing."""
    counter = FakeHeadCounter(count=1)
    lecturer, app = make_client(config, clock, counter)
    assert b"data:image" in upload(lecturer, jpeg_with_orientation(1)).get_data()
    student = app.test_client()
    for url in ("/lecturer/sessions/1/photo", "/api/sessions/1/attendance"):
        response = student.get(url)
        assert response.status_code in (302, 303, 401) and b"data:image" not in response.get_data()


def test_no_url_serves_the_image_afterwards(config, clock):
    """Covers D41: no route can return the picture after the POST response (no file, no endpoint)."""
    counter = FakeHeadCounter(count=1)
    client, app = make_client(config, clock, counter)
    upload(client, jpeg_with_orientation(1))
    suspicious = [r.rule for r in app.url_map.iter_rules()
                  if re.search(r"preview|image|img|annotat|picture|snapshot", r.rule, re.I)]
    assert suspicious == []
    photo_rules = [r for r in app.url_map.iter_rules() if "photo" in r.rule]
    assert [r.rule for r in photo_rules] == ["/lecturer/sessions/<int:session_id>/photo"]
    # Every GET-able, argument-free or session-scoped page of the lecturer: no inline JPEG and no JPEG body.
    for rule in app.url_map.iter_rules():
        if "GET" not in rule.methods or rule.endpoint == "static":
            continue
        args = set(rule.arguments)
        if args - {"session_id"}:
            continue
        url = rule.rule.replace("<int:session_id>", "1")
        response = client.get(url)
        assert b"data:image/jpeg" not in response.get_data(), url
        assert not response.get_data().startswith(b"\xff\xd8\xff"), url
    for guess in ("/lecturer/sessions/1/photo/preview", "/lecturer/sessions/1/preview.jpg",
                  "/lecturer/preview", "/static/preview.jpg"):
        assert client.get(guess).status_code == 404, guess


# ---------- 6. tiny photo and no face ----------

def tiny_jpeg(width=100, height=80) -> bytes:
    ok, encoded = cv2.imencode(".jpg", np.full((height, width, 3), 140, np.uint8))
    assert ok
    return encoded.tobytes()


def test_tiny_photo_no_face_with_fake(config, clock):
    """Covers D41 boundary: 100x80 photo, no box -> page OK, D = 0, preview kept at its own size, no green."""
    client, app = make_client(config, clock, FakeHeadCounter(boxes=(), frame_size=(100, 80)))
    response = upload(client, tiny_jpeg())
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "detected <strong>0</strong>" in html
    picture = preview_of(html)
    assert picture.shape[:2] == (80, 100) and green_mask(picture).sum() == 0
    assert app.extensions["services"]["sessions"].get(1).head_count == 0


@needs_model
def test_tiny_photo_no_face_with_real_yunet(config, clock):
    """Covers D7/D41 with the real detector: tiny blank photo -> 0 boxes, no crash."""
    client, _ = make_client(config, clock, YuNetHeadCounter(MODEL))
    response = upload(client, tiny_jpeg())
    html = response.get_data(as_text=True)
    assert response.status_code == 200 and "detected <strong>0</strong>" in html
    assert green_mask(preview_of(html)).sum() == 0


@needs_model
def test_blank_12mp_with_real_yunet_has_no_box(config, clock):
    client, _ = make_client(config, clock, YuNetHeadCounter(MODEL))
    ok, encoded = cv2.imencode(".jpg", np.full((3000, 4000, 3), 128, np.uint8))
    html = upload(client, encoded.tobytes()).get_data(as_text=True)
    assert "detected <strong>0</strong>" in html and max(preview_of(html).shape[:2]) == 1280


def test_zero_checkins_zero_faces_is_consistent(config, clock):
    """D42 boundary N = 0, D = 0 (range -6..4): consistent, no crash."""
    client, _ = make_client(config, clock, FakeHeadCounter(boxes=(), frame_size=(100, 80)))
    html = upload(client, tiny_jpeg()).get_data(as_text=True)
    assert "Checked in <strong>0</strong> / detected <strong>0</strong> /\n  <strong>consistent</strong>" in html


def test_box_outside_frame_does_not_crash(config, clock):
    """A box partly outside the frame (YuNet can return negative x/y at the edges) is clipped, not an error."""
    counter = FakeHeadCounter(boxes=((-10, -5, 40, 40), (90, 70, 30, 30)), frame_size=(100, 80))
    client, _ = make_client(config, clock, counter)
    response = upload(client, tiny_jpeg())
    assert response.status_code == 200 and green_mask(preview_of(response.get_data(as_text=True))).sum() > 0
