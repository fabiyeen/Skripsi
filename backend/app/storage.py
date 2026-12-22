"""Where uploaded pictures (posters, hero, logo) are kept.

Default "local": files go to UPLOAD_DIR (backend/uploads) and the backend serves them
at /uploads/<name>. "database": the picture itself is kept in the uploaded_files table,
for hosts without a permanent disk (Vercel); the URL looks the same. A theatre has a
handful of posters of a few hundred KB, so this stays small. Other tables store only the
URL the storage returns, so another cloud storage means one more class with the same two
methods, chosen with STORAGE_BACKEND.
"""

import io
import secrets
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageOps

from .config import Settings, get_settings
from .db import SessionLocal
from .models import UploadedFile

MAX_SIDE = 2000  # pixels; bigger pictures are scaled down (phones send 4000+ px photos)


class ImageError(ValueError):
    pass


class Storage(Protocol):
    def save(self, data: bytes, ext: str) -> str:
        """Store the bytes, return the public URL (absolute or starting with /)."""

    def delete(self, url: str) -> None: ...


class LocalStorage:
    url_prefix = "/uploads/"

    def __init__(self, folder: str):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def save(self, data: bytes, ext: str) -> str:
        name = f"{secrets.token_hex(8)}.{ext}"
        (self.folder / name).write_bytes(data)
        return self.url_prefix + name

    def delete(self, url: str) -> None:
        if url.startswith(self.url_prefix):
            name = Path(url[len(self.url_prefix):]).name  # no path tricks
            (self.folder / name).unlink(missing_ok=True)


class DatabaseStorage:
    url_prefix = "/uploads/"

    def save(self, data: bytes, ext: str) -> str:
        name = f"{secrets.token_hex(8)}.{ext}"
        with SessionLocal() as db:
            db.add(UploadedFile(name=name, content_type="image/png" if ext == "png" else "image/jpeg", data=data))
            db.commit()
        return self.url_prefix + name

    def delete(self, url: str) -> None:
        if url.startswith(self.url_prefix):
            with SessionLocal() as db:
                f = db.get(UploadedFile, url[len(self.url_prefix):])
                if f is not None:
                    db.delete(f)
                    db.commit()


def get_storage(s: Settings | None = None) -> Storage:
    s = s or get_settings()
    if s.storage_backend == "local":
        return LocalStorage(s.upload_dir)
    if s.storage_backend == "database":
        return DatabaseStorage()
    raise RuntimeError(f"Unknown STORAGE_BACKEND {s.storage_backend!r}")


def clean_image(data: bytes, max_mb: int) -> tuple[bytes, str]:
    """Check that the upload really is a picture, then re-encode it: fixes phone
    rotation, scales it down, strips metadata (e.g. GPS). PNG stays PNG (logos with
    transparency); everything else becomes JPEG."""
    if len(data) > max_mb * 1024 * 1024:
        raise ImageError(f"Ukuran file maksimal {max_mb} MB")
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()
        img = Image.open(io.BytesIO(data))
        fmt = img.format
        img.load()
    except Exception as e:
        raise ImageError("File bukan gambar yang valid") from e
    if fmt not in ("JPEG", "PNG", "WEBP"):
        raise ImageError("Format gambar harus JPG, PNG atau WEBP")
    img = ImageOps.exif_transpose(img)
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    if fmt == "PNG":
        img.save(out, "PNG", optimize=True)
        return out.getvalue(), "png"
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img.save(out, "JPEG", quality=85, optimize=True, progressive=True)
    return out.getvalue(), "jpg"
