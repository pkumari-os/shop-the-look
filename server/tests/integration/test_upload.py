import io

import pytest
from PIL import Image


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


def _assert_error_shape(body: dict) -> None:
    assert "error" in body
    assert "message" in body
    assert "retryable" in body
    assert "requestId" in body


class TestUpload:
    def test_upload_jpeg(self, client):
        data = _make_jpeg()
        resp = client.post(
            "/api/upload",
            files={"file": ("test.jpg", data, "image/jpeg")},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "imageId" in body
        assert body["url"].startswith("/generated/")

    def test_upload_png(self, client):
        data = _make_png()
        resp = client.post(
            "/api/upload",
            files={"file": ("test.png", data, "image/png")},
        )
        assert resp.status_code == 200

    def test_fetch_via_generated(self, client):
        data = _make_jpeg()
        upload = client.post(
            "/api/upload",
            files={"file": ("test.jpg", data, "image/jpeg")},
        )
        assert upload.status_code == 200
        url = upload.json()["url"]
        fetch = client.get(url)
        assert fetch.status_code == 200
        assert fetch.content == data

    def test_duplicate_returns_same_id(self, client):
        data = _make_jpeg()
        r1 = client.post("/api/upload", files={"file": ("a.jpg", data, "image/jpeg")})
        r2 = client.post("/api/upload", files={"file": ("b.jpg", data, "image/jpeg")})
        assert r1.json()["imageId"] == r2.json()["imageId"]

    def test_same_bytes_different_mime_idempotent(self, client):
        data = _make_jpeg()
        r1 = client.post("/api/upload", files={"file": ("a.jpg", data, "image/jpeg")})
        r2 = client.post("/api/upload", files={"file": ("b.png", data, "image/png")})
        assert r1.json()["imageId"] == r2.json()["imageId"]
        assert r1.json()["url"] == r2.json()["url"]

    def test_unsupported_type_rejected(self, client):
        resp = client.post(
            "/api/upload",
            files={"file": ("test.gif", b"GIF89a", "image/gif")},
        )
        assert resp.status_code == 400
        _assert_error_shape(resp.json())

    def test_corrupt_image_rejected(self, client):
        resp = client.post(
            "/api/upload",
            files={"file": ("bad.jpg", b"not an image", "image/jpeg")},
        )
        assert resp.status_code == 400
        _assert_error_shape(resp.json())

    def test_oversize_rejected_with_413(self, client):
        huge = b"\xff" * (5 * 1024 * 1024 + 1)
        resp = client.post(
            "/api/upload",
            files={"file": ("big.jpg", huge, "image/jpeg")},
        )
        assert resp.status_code == 413
        body = resp.json()
        assert body["error"] == "upload_too_large"
        _assert_error_shape(body)

    def test_health_not_rate_limited(self, client):
        for _ in range(15):
            resp = client.get("/health")
            assert resp.status_code == 200
