"""Smoke tests."""
from __future__ import annotations

import tempfile
from pathlib import Path

from PIL import Image

from cleanmypics.grouping import (
    _hamming_hex,
    find_screenshots,
    group_bursts,
    group_exact_duplicates,
    group_similar,
)


def _row(**kw):
    defaults = dict(
        path="", size=100000, mtime_ns=0, sha256="", phash=None, dhash=None,
        width=None, height=None, taken_ts=0, taken_src="mtime", camera="", is_image=1,
        embedding=None, embed_model=None,
    )
    defaults.update(kw)
    return defaults


def test_hamming():
    assert _hamming_hex("ff", "ff") == 0
    assert _hamming_hex("ff", "fe") == 1
    assert _hamming_hex("00", "ff") == 8


def test_exact_duplicates():
    rows = [
        _row(path="a.jpg", sha256="x", size=10),
        _row(path="b.jpg", sha256="x", size=10),
        _row(path="c.jpg", sha256="y", size=10),
    ]
    groups = group_exact_duplicates(rows)
    assert len(groups) == 1 and len(groups[0]) == 2


def test_similar_groups():
    rows = [
        _row(path="a.jpg", phash="ffff000000000000"),
        _row(path="b.jpg", phash="ffff000000000001"),
        _row(path="c.jpg", phash="0000ffffffffffff"),
    ]
    groups = group_similar(rows, threshold=6)
    assert any({r["path"] for r in g} == {"a.jpg", "b.jpg"} for g in groups)


def test_bursts():
    rows = [
        _row(path=r"C:\pics\a.jpg", taken_ts=1000),
        _row(path=r"C:\pics\b.jpg", taken_ts=1005),
        _row(path=r"C:\pics\c.jpg", taken_ts=1100),
        _row(path=r"C:\pics\d.jpg", taken_ts=1102),
    ]
    groups = group_bursts(rows, window_seconds=10)
    assert len(groups) == 2


def test_screenshots():
    rows = [
        _row(path=r"C:\pics\Screenshot_2024_01_01.png", width=1920, height=1080, camera=""),
        _row(path=r"C:\pics\vacation.jpg", width=4032, height=3024, camera="Apple iPhone"),
    ]
    shots = find_screenshots(rows)
    assert len(shots) == 1 and "Screenshot" in shots[0]["path"]


def test_semantic_grouping():
    import numpy as np
    from cleanmypics.embeddings import group_by_embedding, vector_to_blob

    def unit(v):
        v = np.array(v, dtype=np.float32)
        return v / np.linalg.norm(v)

    v1 = unit([1.0, 0.0, 0.0, 0.0])
    v2 = unit([0.99, 0.05, 0.02, 0.0])  # very close to v1
    v3 = unit([0.0, 1.0, 0.0, 0.0])     # orthogonal

    rows = [
        _row(path="a.jpg", embedding=vector_to_blob(v1)),
        _row(path="b.jpg", embedding=vector_to_blob(v2)),
        _row(path="c.jpg", embedding=vector_to_blob(v3)),
    ]
    groups = group_by_embedding(rows, similarity_threshold=0.95)
    assert len(groups) == 1
    assert {r["path"] for r in groups[0]} == {"a.jpg", "b.jpg"}


def test_end_to_end_fingerprint():
    from cleanmypics.hashing import fingerprint
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "test.png"
        Image.new("RGB", (32, 32), (255, 0, 0)).save(p)
        st = p.stat()
        fp = fingerprint(p, True, st.st_mtime_ns)
        assert fp.is_image
        assert fp.phash and len(fp.phash) == 16
        assert fp.width == 32 and fp.height == 32


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
