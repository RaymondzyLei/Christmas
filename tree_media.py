"""照片处理：校验格式、剥离元数据、压缩出原图与小图。

输出统一为 JPEG（去掉 EXIF 等元数据），原图最长边 1600px，小图最长边 400px。
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PIXELS = 40_000_000
ORIGINAL_MAX_SIDE = 1600
THUMB_MAX_SIDE = 400
ORIGINAL_QUALITY = 82
THUMB_QUALITY = 78

ALLOWED_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}


class ImageError(Exception):
    """上传图片不合法时抛出，消息会直接展示给用户。"""


def _flatten_to_rgb(img: Image.Image) -> Image.Image:
    """转成 RGB 并丢弃所有附加信息（EXIF / 注释等）。"""
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas
    clean = img.convert("RGB")
    clean.info.clear()
    return clean


def process_upload(storage, dest_dir: Path, base_name: str) -> tuple[str, str]:
    """处理上传的图片文件，返回 ``(原图文件名, 小图文件名)``。"""
    try:
        with Image.open(storage.stream, formats=list(ALLOWED_FORMATS)) as img:
            if img.width * img.height > MAX_PIXELS:
                raise ImageError("照片尺寸太大了，换一张小一点的吧")
            # Downsample before making any full-color copies, especially on phones' large JPEGs.
            img.thumbnail((ORIGINAL_MAX_SIDE, ORIGINAL_MAX_SIDE), Image.Resampling.LANCZOS)
            ImageOps.exif_transpose(img, in_place=True)
            original = _flatten_to_rgb(img)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ImageError("这张图片读不出来，换一张 JPG / PNG / GIF / WEBP 试试") from exc

    dest_dir.mkdir(parents=True, exist_ok=True)
    original_name = f"{base_name}.jpg"
    thumb_name = f"{base_name}_thumb.jpg"
    original.save(dest_dir / original_name, "JPEG", quality=ORIGINAL_QUALITY, optimize=True, progressive=True)
    original.thumbnail((THUMB_MAX_SIDE, THUMB_MAX_SIDE), Image.Resampling.LANCZOS)
    original.save(dest_dir / thumb_name, "JPEG", quality=THUMB_QUALITY, optimize=True, progressive=True)
    return original_name, thumb_name
