"""照片墙：上传校验、元数据剥离、压缩、访问控制。"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image

from conftest import invite, joined_client, post, register


def make_jpeg(size=(900, 700), with_exif: bool = False) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, (200, 40, 60))
    if with_exif:
        exif = Image.Exif()
        exif[0x010E] = "不该出现的作者信息"
        img.save(buf, "JPEG", exif=exif)
    else:
        img.save(buf, "JPEG")
    return buf.getvalue()


def upload(client, data: bytes, caption: str = "", filename: str = "photo.jpg", content_type="image/jpeg"):
    return client.post(
        "/api/photos",
        data={"file": (io.BytesIO(data), filename), "caption": caption},
        headers={"X-Tree": "1"},
        content_type="multipart/form-data",
    )


def test_upload_photo(app):
    client = joined_client(app, "小明")
    response = upload(client, make_jpeg(), caption="雪地里拍的")
    assert response.status_code == 200
    state = response.get_json()
    assert len(state["photos"]) == 1
    assert state["photos"][0]["name"] == "小明"
    assert state["photos"][0]["caption"] == "雪地里拍的"
    assert isinstance(state["photos"][0]["id"], int)


def test_original_and_thumb_are_generated(app):
    client = joined_client(app, "小明")
    photo_id = upload(client, make_jpeg((2000, 1500))).get_json()["photos"][0]["id"]

    photos_dir = Path(app.config["TREE_DATA"]) / "photos"
    files = sorted(p.name for p in photos_dir.iterdir())
    assert len(files) == 2
    assert any(name.endswith("_thumb.jpg") for name in files)

    original = client.get(f"/api/photos/{photo_id}")
    thumb = client.get(f"/api/photos/{photo_id}?thumb=1")
    assert original.status_code == 200
    assert thumb.status_code == 200
    assert original.headers["Content-Type"] == "image/jpeg"

    with Image.open(io.BytesIO(original.get_data())) as img:
        assert max(img.size) <= 1600
    with Image.open(io.BytesIO(thumb.get_data())) as img:
        assert max(img.size) <= 400
    assert len(thumb.get_data()) < len(original.get_data())


def test_metadata_is_stripped(app):
    client = joined_client(app, "小明")
    photo_id = upload(client, make_jpeg(with_exif=True)).get_json()["photos"][0]["id"]
    data = client.get(f"/api/photos/{photo_id}").get_data()
    with Image.open(io.BytesIO(data)) as img:
        assert not img.getexif()
        assert "exif" not in img.info


def test_photos_are_newest_first(app):
    client = joined_client(app, "小明")
    upload(client, make_jpeg(), caption="第一张")
    upload(client, make_jpeg(), caption="第二张")
    state = upload(client, make_jpeg(), caption="第三张").get_json()
    assert [p["caption"] for p in state["photos"]] == ["第三张", "第二张", "第一张"]


def test_upload_requires_identity(app):
    client = app.test_client()
    invite(client)
    response = upload(client, make_jpeg())
    assert response.status_code == 401


def test_non_image_upload_rejected(app):
    client = joined_client(app, "小明")
    response = upload(client, b"not an image at all", filename="note.txt", content_type="text/plain")
    assert response.status_code == 400
    assert "图片" in response.get_json()["error"]
    assert client.get("/api/state").get_json()["photos"] == []


def test_upload_requires_file(app):
    client = joined_client(app, "小明")
    response = client.post(
        "/api/photos",
        data={"caption": "没有文件"},
        headers={"X-Tree": "1"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400


def test_caption_length_boundary(app):
    client = joined_client(app, "小明")
    assert upload(client, make_jpeg(), caption="字" * 80).status_code == 200
    response = upload(client, make_jpeg(), caption="字" * 81)
    assert response.status_code == 400
    assert "80" in response.get_json()["error"]


def test_photo_access_requires_invite(app):
    owner = joined_client(app, "小明")
    photo_id = upload(owner, make_jpeg()).get_json()["photos"][0]["id"]

    stranger = app.test_client()
    assert stranger.get(f"/api/photos/{photo_id}").status_code == 403
    assert stranger.get(f"/api/photos/{photo_id}?thumb=1").status_code == 403


def test_unknown_photo_is_404(app):
    client = joined_client(app, "小明")
    assert client.get("/api/photos/999").status_code == 404
    assert client.get("/api/photos/999?thumb=1").status_code == 404


def test_delete_only_own_photo(app):
    owner = joined_client(app, "小明")
    photo_id = upload(owner, make_jpeg()).get_json()["photos"][0]["id"]

    intruder = joined_client(app, "小红")
    response = post(intruder, f"/api/photos/{photo_id}/delete")
    assert response.status_code == 403
    assert "自己" in response.get_json()["error"]

    state = post(owner, f"/api/photos/{photo_id}/delete").get_json()
    assert state["photos"] == []
    assert owner.get(f"/api/photos/{photo_id}").status_code == 404


def test_upload_size_limit(app):
    client = joined_client(app, "小明")
    oversized = b"\xff\xd8\xff\xe0" + b"0" * (9 * 1024 * 1024)
    response = upload(client, oversized, filename="big.jpg")
    assert response.status_code == 413
    assert "error" in response.get_json()


def test_transparent_png_is_flattened(app):
    client = joined_client(app, "小明")
    buf = io.BytesIO()
    Image.new("RGBA", (400, 300), (255, 0, 0, 0)).save(buf, "PNG")
    response = upload(client, buf.getvalue(), filename="alpha.png", content_type="image/png")
    assert response.status_code == 200
    photo_id = response.get_json()["photos"][0]["id"]
    with Image.open(io.BytesIO(client.get(f"/api/photos/{photo_id}").get_data())) as img:
        assert img.mode == "RGB"
