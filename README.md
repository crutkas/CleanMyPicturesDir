# CleanMyPicturesDir

A safe, read-only CLI to help you find clutter in a large photo library:

- **Exact duplicates** — identical files by SHA-256 (size-prefiltered for speed).
- **Near-duplicates** — visually similar images via perceptual hashing (pHash + dHash).
- **Semantic near-duplicates (optional, ML)** — CLIP embeddings group photos of the *same subject/scene* even when the camera moved or the shot was re-framed. Catches "kids doing the same thing" that pHash misses.
- **Burst / same-moment groups** — photos taken within a short time window (EXIF `DateTimeOriginal`, falls back to file mtime).
- **Screenshots** — detected by filename patterns, missing camera EXIF, and common screen dimensions.

Designed for large libraries spread across folders — including OneDrive locally-synced directories on Windows.

**The tool never deletes anything.** It produces a JSON index, an HTML review, and optionally a PowerShell script you can review and run yourself.

## Install

Requires Python 3.10+.

```powershell
git clone https://github.com/crutkas/CleanMyPicturesDir.git
cd CleanMyPicturesDir
pip install -e .

# Optional: enable semantic similarity (CLIP via open_clip_torch + PyTorch, ~2GB deps)
pip install -e ".[ml]"
```

## Usage

Scan one or more roots (OneDrive folders work fine — point at the local synced path):

```powershell
cleanmypics scan "C:\Users\<you>\OneDrive\Pictures" "C:\Users\<you>\OneDrive - Contoso\Pictures" --out .\report
```

Open `report\index.html` in a browser to review groups.

### Options

| Flag | Default | Description |
| --- | --- | --- |
| `--out PATH` | `./report` | Output directory for `index.json`, `index.html`, and `suggested-cleanup.ps1`. |
| `--db PATH` | `<out>/cache.sqlite` | Hash cache so rescans are fast. |
| `--similar-threshold N` | `6` | Max Hamming distance (0–64) for near-duplicates. Lower = stricter. |
| `--burst-window SECONDS` | `10` | Max gap between photos in a "same moment" cluster. |
| `--min-size BYTES` | `16384` | Skip tiny thumbnails. |
| `--include-videos` | off | Also hash video files for exact-dup detection (no perceptual hashing). |
| `--follow-symlinks` | off | Follow symbolic links. |
| `--workers N` | `cpu_count` | Parallel workers for hashing. |
| `--embeddings` | off | Compute CLIP embeddings for semantic near-dup detection. Needs `[ml]` extras. |
| `--semantic-threshold F` | `0.92` | Cosine similarity threshold (0–1) for semantic grouping. Higher = stricter. |

### What each group means

- **duplicates** — delete all but one; they are byte-identical.
- **similar** — visually near-identical. Review before deleting (e.g., edits, crops).
- **semantic** — same subject/scene by deep-learning features (CLIP). Catches burst-like shots where pHash misses due to camera motion.
- **bursts** — shots from the same moment; often you only want the best one.
- **screenshots** — likely disposable (app screenshots, receipts, memes).

## Safety

- Read-only. The only writes are to the output directory and the hash cache.
- `suggested-cleanup.ps1` is commented-out by default. You must edit it to activate deletions.
- Recommended: run with OneDrive "Always keep on this device" enabled on the scanned folders so files are materialized locally.

## License

MIT
