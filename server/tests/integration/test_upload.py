import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

client = TestClient(app, raise_server_exceptions=False)


def _make_jpeg(w: int = 200, h: int = 200) -> bytes:
    img = Image.new("RGB", (w, h), color="red")
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _make_png(w: int = 200, h: int = 200) -> bytes:
    img = Image.new("RGB", (w, h), color="blue")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestUpload:
    def test_upload_jpeg(self):
        data = _make_jpeg()
        resp = client.post(
            "/api/upload",
            files={"file": ("test.jpg", data, "image/jpeg")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "imageId" in body
        assert body["url"].startswith("/generated/")

    def test_upload_png(self):
        data = _make_png()
        resp = client.post(
            "/api/upload",
            files={"file": ("test.png", data, "image/png")},
        )
        assert resp.status_code == 200

    def test_duplicate_returns_same_id(self):
        data = _make_jpeg()
        r1 = client.post("/api/upload", files={"file": ("a.jpg", data, "image/jpeg")})
        r2 = client.post("/api/upload", files={"file": ("b.jpg", data, "image/jpeg")})
        assert r1.json()["imageId"] == r2.json()["imageId"]

    def test_unsupported_type_rejected(self):
        resp = client.post(
            "/api/upload",
            files={"file": ("test.gif", b"GIF89a", "image/gif")},
        )
        assert resp.status_code == 400

    def test_corrupt_image_rejected(self):
        resp = client.post(
            "/api/upload",
            files={"file": ("bad.jpg", b"not an image", "image/jpeg")},
        )
        assert resp.status_code == 400

    def test_oversize_rejected(self):
        huge = _make_jpeg(4000, 4000)
        if len(huge) <= 5 * 1024 * 1024:
            # make it bigger
            huge = b"\xff" * (5 * 1024 * 1024 + 1)
        resp = client.post(
            "/api/upload",
            files={"file": ("big.jpg", huge, "image/jpeg")},
        )
        assert resp.status_code == 400
