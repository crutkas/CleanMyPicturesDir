"""File hashing and image fingerprinting."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from PIL import Image, ExifTags, UnidentifiedImageError
import imagehash


IMAGE_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif",
    ".webp", ".heic", ".heif",
}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".3gp", ".wmv"}

_EXIF_TAGS = {v: k for k, v in ExifTags.TAGS.items()}
_DATETIME_ORIGINAL = _EXIF_TAGS.get("DateTimeOriginal")
_MAKE = _EXIF_TAGS.get("Make")
_MODEL = _EXIF_TAGS.get("Model")


@dataclass
class Fingerprint:
    sha256: str
    phash: Optional[str]
    dhash: Optional[str]
    width: Optional[int]
    height: Optional[int]
    taken_ts: int
    taken_src: str
    camera: str
    is_image: bool


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def _parse_exif_datetime(s: str) -> Optional[int]:
    try:
        dt = datetime.strptime(s.strip(), "%Y:%m:%d %H:%M:%S")
        return int(dt.replace(tzinfo=timezone.utc).timestamp())
    except Exception:
        return None


def fingerprint(path: Path, is_image: bool, mtime_ns: int) -> Fingerprint:
    sha = sha256_file(path)
    mtime_ts = mtime_ns // 1_000_000_000

    if not is_image:
        return Fingerprint(
            sha256=sha, phash=None, dhash=None,
            width=None, height=None,
            taken_ts=mtime_ts, taken_src="mtime",
            camera="", is_image=False,
        )

    phash_hex: Optional[str] = None
    dhash_hex: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    taken_ts = mtime_ts
    taken_src = "mtime"
    camera = ""

    try:
        with Image.open(path) as im:
            im.load()
            width, height = im.size

            try:
                exif = im.getexif()
                if exif:
                    if _DATETIME_ORIGINAL and _DATETIME_ORIGINAL in exif:
                        parsed = _parse_exif_datetime(str(exif[_DATETIME_ORIGINAL]))
                        if parsed:
                            taken_ts = parsed
                            taken_src = "exif"
                    make = str(exif.get(_MAKE, "")).strip() if _MAKE else ""
                    model = str(exif.get(_MODEL, "")).strip() if _MODEL else ""
                    camera = (make + " " + model).strip()
            except Exception:
                pass

            try:
                rgb = im.convert("RGB")
                phash_hex = str(imagehash.phash(rgb))
                dhash_hex = str(imagehash.dhash(rgb))
            except Exception:
                pass
    except (UnidentifiedImageError, OSError):
        return Fingerprint(
            sha256=sha, phash=None, dhash=None,
            width=None, height=None,
            taken_ts=mtime_ts, taken_src="mtime",
            camera="", is_image=False,
        )

    return Fingerprint(
        sha256=sha, phash=phash_hex, dhash=dhash_hex,
        width=width, height=height,
        taken_ts=taken_ts, taken_src=taken_src,
        camera=camera, is_image=True,
    )
