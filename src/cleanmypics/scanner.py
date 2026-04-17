"""Filesystem walker."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, Iterator

from .hashing import IMAGE_EXTS, VIDEO_EXTS


def iter_files(
    roots: Iterable[Path],
    include_videos: bool,
    min_size: int,
    follow_symlinks: bool,
) -> Iterator[tuple[Path, int, int, bool]]:
    """Yield (path, size, mtime_ns, is_image) for candidate files."""
    seen: set[str] = set()
    for root in roots:
        if not root.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=follow_symlinks):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                ext = os.path.splitext(name)[1].lower()
                is_image = ext in IMAGE_EXTS
                is_video = ext in VIDEO_EXTS
                if not is_image and not (include_videos and is_video):
                    continue
                p = Path(dirpath) / name
                try:
                    st = p.stat()
                except OSError:
                    continue
                if st.st_size < min_size:
                    continue
                key = str(p.resolve()).lower()
                if key in seen:
                    continue
                seen.add(key)
                yield p, st.st_size, st.st_mtime_ns, is_image
