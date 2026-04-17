"""HTML + JSON report output."""
from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _fmt_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n} B"


def _fmt_ts(ts: int) -> str:
    if not ts:
        return ""
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


def _file_uri(p: str) -> str:
    return "file:///" + p.replace("\\", "/")


def _render_item(item: dict, extra: str = "") -> str:
    p = item["path"]
    uri = _file_uri(p)
    thumb = (
        f'<a href="{html.escape(uri)}" target="_blank">'
        f'<img loading="lazy" src="{html.escape(uri)}" alt=""></a>'
        if item.get("is_image") else ""
    )
    meta = [
        _fmt_size(item["size"]),
        f'{item.get("width") or "?"}x{item.get("height") or "?"}' if item.get("is_image") else "",
        _fmt_ts(item.get("taken_ts") or 0),
        html.escape(item.get("camera") or ""),
    ]
    meta_html = " &middot; ".join(m for m in meta if m)
    return (
        f'<div class="item">{thumb}'
        f'<div class="meta"><div class="path" title="{html.escape(p)}">{html.escape(p)}</div>'
        f'<div class="sub">{meta_html}</div>{extra}</div></div>'
    )


def write_html(path: Path, *, roots, duplicates, similar, semantic, bursts, screenshots, stats) -> None:
    def section(title: str, anchor: str, groups_or_items, kind: str) -> str:
        body_parts: list[str] = []
        if not groups_or_items:
            body_parts.append('<p class="empty">None found.</p>')
        elif kind == "flat":
            for item in groups_or_items:
                reasons = ", ".join(item.get("_screenshot_reasons", []))
                extra = f'<div class="tag">reasons: {html.escape(reasons)}</div>' if reasons else ""
                body_parts.append(_render_item(item, extra))
        else:
            for gi, group in enumerate(groups_or_items, 1):
                total = sum(x["size"] for x in group)
                body_parts.append(
                    f'<details open class="group"><summary>Group #{gi} &middot; {len(group)} files &middot; {_fmt_size(total)}</summary>'
                    f'<div class="grid">{"".join(_render_item(x) for x in group)}</div></details>'
                )
        return (
            f'<section id="{anchor}"><h2>{html.escape(title)} '
            f'<span class="count">({len(groups_or_items)})</span></h2>'
            f"{''.join(body_parts)}</section>"
        )

    css = """
    body { font-family: -apple-system, Segoe UI, Roboto, sans-serif; margin: 0; background:#0f1115; color:#e6e6e6; }
    header { padding: 16px 24px; background:#151822; border-bottom:1px solid #222; position:sticky; top:0; z-index:10; }
    header h1 { margin:0 0 6px; font-size:18px; }
    nav a { color:#8ab4ff; margin-right:16px; text-decoration:none; }
    main { padding: 16px 24px; }
    section { margin-bottom: 32px; }
    h2 { border-bottom:1px solid #222; padding-bottom:6px; }
    .count { color:#888; font-weight:normal; font-size:14px; }
    .empty { color:#888; font-style:italic; }
    details.group { background:#151822; border:1px solid #222; border-radius:6px; padding:8px 12px; margin-bottom:12px; }
    summary { cursor:pointer; font-weight:600; }
    .grid { display:grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap:12px; margin-top:10px; }
    .item { background:#0f1115; border:1px solid #1e222c; border-radius:6px; padding:8px; display:flex; flex-direction:column; gap:6px; }
    .item img { max-width:100%; max-height:220px; object-fit:contain; background:#000; border-radius:4px; }
    .path { font-size:12px; color:#cfd3dc; word-break:break-all; }
    .sub  { font-size:11px; color:#8a8f98; }
    .tag  { font-size:11px; color:#ffbb66; }
    .stats { display:flex; gap:24px; flex-wrap:wrap; margin-top:8px; }
    .stats div b { color:#8ab4ff; }
    """

    stats_html = " ".join(f"<div><b>{html.escape(str(v))}</b> {html.escape(k)}</div>" for k, v in stats.items())
    roots_html = "<br>".join(html.escape(str(r)) for r in roots)

    out = f"""<!doctype html><html><head><meta charset="utf-8">
<title>CleanMyPicturesDir report</title><style>{css}</style></head>
<body>
<header>
  <h1>CleanMyPicturesDir &mdash; review</h1>
  <div class="sub">Roots: {roots_html}</div>
  <nav>
    <a href="#duplicates">Duplicates</a>
    <a href="#similar">Similar</a>
    <a href="#semantic">Semantic</a>
    <a href="#bursts">Bursts</a>
    <a href="#screenshots">Screenshots</a>
  </nav>
  <div class="stats">{stats_html}</div>
</header>
<main>
  {section("Exact duplicates (safe to keep one)", "duplicates", duplicates, "groups")}
  {section("Near-duplicates (review before deleting)", "similar", similar, "groups")}
  {section("Semantic near-duplicates (CLIP — same subject/scene)", "semantic", semantic, "groups")}
  {section("Burst / same-moment groups", "bursts", bursts, "groups")}
  {section("Screenshots", "screenshots", screenshots, "flat")}
</main>
</body></html>"""
    path.write_text(out, encoding="utf-8")


def write_cleanup_script(path: Path, duplicates) -> None:
    lines = [
        "# CleanMyPicturesDir - suggested cleanup script",
        "# Review carefully, then uncomment lines you want to execute.",
        "# For each duplicate group we keep the shortest path and propose removing the rest.",
        "",
        "$ErrorActionPreference = 'Stop'",
        "",
    ]
    for gi, group in enumerate(duplicates, 1):
        group_sorted = sorted(group, key=lambda r: (len(r["path"]), r["path"]))
        keep = group_sorted[0]
        lines.append(f"# Group {gi} - keep: {keep['path']}")
        for r in group_sorted[1:]:
            safe = r["path"].replace("'", "''")
            lines.append(f"# Remove-Item -LiteralPath '{safe}' -Force")
        lines.append("")
    path.write_text("\r\n".join(lines), encoding="utf-8")
