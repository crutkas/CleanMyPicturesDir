# CleanMyPicturesDir

A safe, read-only CLI to help you find clutter in a large photo library:

- **Exact duplicates** — identical files by SHA-256 (size-prefiltered for speed).
- **Near-duplicates** — visually similar images via perceptual hashing (pHash + dHash).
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

### What each group means

- **duplicates** — delete all but one; they are byte-identical.
- **similar** — visually near-identical. Review before deleting (e.g., edits, crops).
- **bursts** — shots from the same moment; often you only want the best one.
- **screenshots** — likely disposable (app screenshots, receipts, memes).

## Safety

- Read-only. The only writes are to the output directory and the hash cache.
- `suggested-cleanup.ps1` is commented-out by default. You must edit it to activate deletions.
- Recommended: run with OneDrive "Always keep on this device" enabled on the scanned folders so files are materialized locally.

## License

MIT
