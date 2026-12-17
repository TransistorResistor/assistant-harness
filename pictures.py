"""Prepare user-selected images locally for a vision-capable Chat Completions API."""
from base64 import b64encode
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps


def picture(filename):
    path = Path(filename)
    if not path.is_file() or path.stat().st_size > 12 * 1024**2:
        raise ValueError("Choose an image file up to 12 MiB")
    with Image.open(path, formats=["PNG", "JPEG", "WEBP"]) as src:
        if src.width * src.height > 24000000 or getattr(src, "is_animated", False):
            raise ValueError("Choose a still image up to 24 megapixels")
        img = ImageOps.exif_transpose(src).convert("RGBA")
    img.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
    clean = Image.new("RGB", img.size, "white")
    clean.paste(img, mask=img.getchannel("A"))
    buf = BytesIO()
    clean.save(buf, "PNG")
    mime = "image/png"
    if buf.tell() > 3 * 1024**2:
        buf = BytesIO()
        clean.save(buf, "JPEG", quality=90)
        mime = "image/jpeg"
    url = f"data:{mime};base64," + b64encode(buf.getvalue()).decode("ascii")
    clean.thumbnail((70, 48))
    return path.name, clean, {"type": "image_url", "image_url": {"url": url}}


def message(text, attachments):
    if not attachments:
        return text
    return [{"type": "text", "text": text}, *(item[2] for item in attachments)]
