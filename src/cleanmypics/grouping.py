"""Grouping algorithms: exact duplicates, near-duplicates, bursts, screenshots."""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path, PurePath


SCREENSHOT_NAME_RE = re.compile(
    r"(?ix)"
    r"^("
    r"screenshot|screen\s*shot|screen\s*clip|snip|snipaste|"
    r"capture|shot|img_\d{8}_\d{6}_screen|"
    r"screenshot_\d+|scr_\d+"
    r")"
)
COMMON_SCREEN_SIZES = {
    (1920, 1080), (1080, 1920),
    (2560, 1440), (1440, 2560),
    (3840, 2160), (2160, 3840),
    (1366, 768), (768, 1366),
    (1280, 720), (720, 1280),
    (2880, 1800), (1800, 2880),
    (3024, 1964),
    (1170, 2532), (2532, 1170),
    (1179, 2556), (2556, 1179),
    (1080, 2400), (2400, 1080),
    (1440, 3200), (3200, 1440),
    (828, 1792), (1792, 828),
}


def _hamming_hex(a: str, b: str) -> int:
    x = int(a, 16) ^ int(b, 16)
    return bin(x).count("1")


def group_exact_duplicates(rows) -> list[list[dict]]:
    by_hash: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for r in rows:
        if not r["sha256"]:
            continue
        by_hash[(r["sha256"], r["size"])].append(dict(r))
    return [g for g in by_hash.values() if len(g) > 1]


def group_similar(rows, threshold: int) -> list[list[dict]]:
    images = [dict(r) for r in rows if r["is_image"] and r["phash"]]
    buckets: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(images):
        buckets[r["phash"][:2]].append(i)

    parent = list(range(len(images)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for idxs in buckets.values():
        for i in range(len(idxs)):
            a = idxs[i]
            pa = images[a]["phash"]
            for j in range(i + 1, len(idxs)):
                b = idxs[j]
                if _hamming_hex(pa, images[b]["phash"]) <= threshold:
                    union(a, b)

    buckets2: dict[str, list[int]] = defaultdict(list)
    for i, r in enumerate(images):
        buckets2[r["phash"][-2:]].append(i)
    for idxs in buckets2.values():
        for i in range(len(idxs)):
            a = idxs[i]
            pa = images[a]["phash"]
            for j in range(i + 1, len(idxs)):
                b = idxs[j]
                if find(a) == find(b):
                    continue
                if _hamming_hex(pa, images[b]["phash"]) <= threshold:
                    union(a, b)

    groups: dict[int, list[dict]] = defaultdict(list)
    for i, r in enumerate(images):
        groups[find(i)].append(r)
    return [g for g in groups.values() if len(g) > 1]


def group_bursts(rows, window_seconds: int) -> list[list[dict]]:
    images = [dict(r) for r in rows if r["is_image"] and r["taken_ts"]]
    by_folder: dict[str, list[dict]] = defaultdict(list)
    for r in images:
        by_folder[str(PurePath(r["path"]).parent)].append(r)

    clusters: list[list[dict]] = []
    for items in by_folder.values():
        items.sort(key=lambda r: r["taken_ts"])
        current: list[dict] = []
        last_ts: int | None = None
        for r in items:
            if last_ts is not None and r["taken_ts"] - last_ts <= window_seconds:
                current.append(r)
            else:
                if len(current) > 1:
                    clusters.append(current)
                current = [r]
            last_ts = r["taken_ts"]
        if len(current) > 1:
            clusters.append(current)
    return clusters


def find_screenshots(rows) -> list[dict]:
    out: list[dict] = []
    for r in rows:
        if not r["is_image"]:
            continue
        name = Path(r["path"]).name
        stem = Path(name).stem
        score = 0
        reasons: list[str] = []

        if SCREENSHOT_NAME_RE.match(stem):
            score += 2
            reasons.append("filename")

        if not (r["camera"] or "").strip():
            score += 1
            reasons.append("no-camera-exif")

        size = (r["width"] or 0, r["height"] or 0)
        if size in COMMON_SCREEN_SIZES:
            score += 2
            reasons.append("screen-dimension")

        ext = Path(name).suffix.lower()
        if ext == ".png" and not (r["camera"] or "").strip():
            score += 1
            reasons.append("png-no-camera")

        if score >= 3:
            d = dict(r)
            d["_screenshot_reasons"] = reasons
            out.append(d)
    return out
