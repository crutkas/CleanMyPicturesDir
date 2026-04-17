"""CLI entrypoint."""
from __future__ import annotations

import argparse
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path

from tqdm import tqdm

from . import __version__
from .cache import Cache
from .grouping import (
    find_screenshots,
    group_bursts,
    group_exact_duplicates,
    group_similar,
)
from .hashing import fingerprint
from .report import write_cleanup_script, write_html, write_json
from .scanner import iter_files
from . import embeddings as emb_mod


def _fp_worker(args):
    path_str, is_image, mtime_ns = args
    fp = fingerprint(Path(path_str), is_image, mtime_ns)
    return path_str, asdict(fp)


def cmd_scan(args: argparse.Namespace) -> int:
    roots = [Path(r).resolve() for r in args.roots]
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = Path(args.db).resolve() if args.db else out_dir / "cache.sqlite"

    cache = Cache(db_path)

    print(f"Indexing: {', '.join(str(r) for r in roots)}")
    candidates = list(iter_files(
        roots,
        include_videos=args.include_videos,
        min_size=args.min_size,
        follow_symlinks=args.follow_symlinks,
    ))
    print(f"Found {len(candidates)} candidate files.")

    to_process: list[tuple[str, int, int, bool]] = []
    fresh = 0
    for p, size, mtime_ns, is_image in candidates:
        ps = str(p)
        existing = cache.get(ps)
        if existing and existing["size"] == size and existing["mtime_ns"] == mtime_ns and existing["sha256"]:
            fresh += 1
            continue
        to_process.append((ps, size, mtime_ns, is_image))
    print(f"{fresh} cached, {len(to_process)} to fingerprint.")

    workers = args.workers or max(1, (os.cpu_count() or 2) - 1)
    if to_process:
        work_args = [(ps, is_img, mt) for (ps, _sz, mt, is_img) in to_process]
        size_by_path = {ps: sz for (ps, sz, _mt, _ii) in to_process}
        mtime_by_path = {ps: mt for (ps, _sz, mt, _ii) in to_process}

        with ProcessPoolExecutor(max_workers=workers) as ex:
            futures = [ex.submit(_fp_worker, wa) for wa in work_args]
            with tqdm(total=len(futures), desc="hashing", unit="file") as bar:
                commit_every = 200
                done = 0
                for fut in as_completed(futures):
                    try:
                        path_str, fp_dict = fut.result()
                    except Exception as e:
                        bar.write(f"error: {e}")
                        bar.update(1)
                        continue
                    row = {
                        "path": path_str,
                        "size": size_by_path[path_str],
                        "mtime_ns": mtime_by_path[path_str],
                        "sha256": fp_dict["sha256"],
                        "phash": fp_dict["phash"],
                        "dhash": fp_dict["dhash"],
                        "width": fp_dict["width"],
                        "height": fp_dict["height"],
                        "taken_ts": fp_dict["taken_ts"],
                        "taken_src": fp_dict["taken_src"],
                        "camera": fp_dict["camera"],
                        "is_image": 1 if fp_dict["is_image"] else 0,
                    }
                    cache.upsert(row)
                    done += 1
                    if done % commit_every == 0:
                        cache.commit()
                    bar.update(1)
        cache.commit()

    current_paths = {str(p) for (p, _s, _m, _i) in candidates}
    rows = [r for r in cache.all_rows() if r["path"] in current_paths]

    # ---- optional: CLIP embeddings for semantic near-duplicates ----
    semantic_groups: list[list[dict]] = []
    if args.embeddings:
        if not emb_mod.available():
            print(
                "WARNING: --embeddings requested but optional deps not installed.\n"
                "         Run: pip install 'cleanmypics[ml]'   (installs open_clip_torch + torch)\n"
                "         Skipping semantic-similarity pass."
            )
        else:
            print("Loading CLIP model (first run downloads weights, ~150MB)...")
            embedder = emb_mod.CLIPEmbedder()
            model_tag = embedder.model_tag
            print(f"Using {model_tag} on {embedder.device}")

            needing = [
                r for r in rows
                if r["is_image"] and (
                    not r["embedding"] or r["embed_model"] != model_tag
                )
            ]
            if needing:
                with tqdm(total=len(needing), desc="embedding", unit="img") as bar:
                    for i, r in enumerate(needing):
                        vec = embedder.embed(Path(r["path"]))
                        if vec is not None:
                            cache.conn.execute(
                                "UPDATE files SET embedding = ?, embed_model = ? WHERE path = ?",
                                (emb_mod.vector_to_blob(vec), model_tag, r["path"]),
                            )
                        if (i + 1) % 200 == 0:
                            cache.commit()
                        bar.update(1)
                cache.commit()
                rows = [r for r in cache.all_rows() if r["path"] in current_paths]

            print(f"Grouping by semantic similarity (threshold={args.semantic_threshold})...")
            semantic_groups = emb_mod.group_by_embedding(
                rows, similarity_threshold=args.semantic_threshold
            )

    print("Grouping...")
    duplicates = group_exact_duplicates(rows)
    similar = group_similar(rows, threshold=args.similar_threshold)
    bursts = group_bursts(rows, window_seconds=args.burst_window)
    screenshots = find_screenshots(rows)

    dup_paths = {r["path"] for g in duplicates for r in g}
    similar = [
        [r for r in g if r["path"] not in dup_paths or len(g) > 2]
        for g in similar
    ]
    similar = [g for g in similar if len(g) > 1]

    # Remove semantic groups that are already fully covered by an exact/phash group.
    phash_group_sigs = {frozenset(r["path"] for r in g) for g in duplicates + similar}
    semantic_groups = [
        g for g in semantic_groups
        if frozenset(r["path"] for r in g) not in phash_group_sigs
    ]

    dup_bytes = sum(sum(r["size"] for r in g[1:]) for g in duplicates)
    stats = {
        "files scanned":    len(rows),
        "exact-dup groups": len(duplicates),
        "similar groups":   len(similar),
        "semantic groups":  len(semantic_groups),
        "burst groups":     len(bursts),
        "screenshots":      len(screenshots),
        "reclaimable (exact dups)": f"{dup_bytes/1024/1024:.1f} MB",
    }
    print("Summary:")
    for k, v in stats.items():
        print(f"  {k}: {v}")

    def _strip(r):
        d = dict(r)
        d.pop("embedding", None)  # blob not JSON-serializable
        return d

    payload = {
        "version": __version__,
        "roots": [str(r) for r in roots],
        "stats": stats,
        "duplicates": [[_strip(r) for r in g] for g in duplicates],
        "similar":    [[_strip(r) for r in g] for g in similar],
        "semantic":   [[_strip(r) for r in g] for g in semantic_groups],
        "bursts":     [[_strip(r) for r in g] for g in bursts],
        "screenshots": [_strip(r) for r in screenshots],
    }
    write_json(out_dir / "index.json", payload)
    write_html(
        out_dir / "index.html",
        roots=roots,
        duplicates=[[_strip(r) for r in g] for g in duplicates],
        similar=[[_strip(r) for r in g] for g in similar],
        semantic=[[_strip(r) for r in g] for g in semantic_groups],
        bursts=[[_strip(r) for r in g] for g in bursts],
        screenshots=[_strip(r) for r in screenshots],
        stats=stats,
    )
    write_cleanup_script(out_dir / "suggested-cleanup.ps1", [[_strip(r) for r in g] for g in duplicates])

    print(f"\nReport written to: {out_dir / 'index.html'}")
    cache.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="cleanmypics",
        description="Find exact duplicates, near-duplicates, burst clusters, and screenshots.",
    )
    p.add_argument("--version", action="version", version=f"cleanmypics {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="Scan one or more folders and write a report.")
    s.add_argument("roots", nargs="+", help="Folders to scan (recursive).")
    s.add_argument("--out", default="./report", help="Output directory.")
    s.add_argument("--db", default=None, help="SQLite cache path (defaults to <out>/cache.sqlite).")
    s.add_argument("--similar-threshold", type=int, default=6,
                   help="Max Hamming distance for near-duplicates (0-64). Lower = stricter.")
    s.add_argument("--burst-window", type=int, default=10,
                   help="Seconds between consecutive photos to group as a burst.")
    s.add_argument("--min-size", type=int, default=16 * 1024, help="Skip files smaller than this.")
    s.add_argument("--include-videos", action="store_true",
                   help="Also hash videos for exact-dup detection.")
    s.add_argument("--follow-symlinks", action="store_true", help="Follow symbolic links.")
    s.add_argument("--workers", type=int, default=None, help="Parallel hashing workers.")
    s.add_argument("--embeddings", action="store_true",
                   help="Also compute CLIP embeddings for semantic near-duplicate detection. "
                        "Requires optional deps: pip install 'cleanmypics[ml]'.")
    s.add_argument("--semantic-threshold", type=float, default=0.92,
                   help="Cosine similarity threshold (0-1) for semantic grouping. Higher = stricter.")
    s.set_defaults(func=cmd_scan)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
