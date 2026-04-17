"""Optional CLIP image embeddings for semantic near-duplicate detection.

This catches cases that perceptual hashing misses: "same subject/scene from a slightly
different angle" — e.g., bursts of kids doing the same activity where camera moved a bit,
or crops and re-edits that changed enough pixels to defeat pHash.

Requires optional dependencies: `pip install cleanmypics[ml]` (installs open_clip_torch).

Embeddings are L2-normalized float32 vectors stored as raw bytes in SQLite.
"""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Optional

import numpy as np

DEFAULT_MODEL = "ViT-B-32"
DEFAULT_PRETRAINED = "openai"
EMBED_DIM = 512  # for ViT-B-32


def available() -> bool:
    try:
        import open_clip  # noqa: F401
        import torch      # noqa: F401
        from PIL import Image  # noqa: F401
        return True
    except Exception:
        return False


class CLIPEmbedder:
    """Lazy-loaded CLIP encoder. Single-process; keep the model resident."""

    def __init__(self, model_name: str = DEFAULT_MODEL, pretrained: str = DEFAULT_PRETRAINED):
        import torch
        import open_clip

        self.model_name = model_name
        self.pretrained = pretrained
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(
            model_name, pretrained=pretrained, device=self.device
        )
        self.model.eval()
        self._torch = torch

    @property
    def model_tag(self) -> str:
        return f"open_clip/{self.model_name}/{self.pretrained}"

    def embed(self, path: Path) -> Optional[np.ndarray]:
        from PIL import Image
        try:
            with Image.open(path) as im:
                im = im.convert("RGB")
                tensor = self.preprocess(im).unsqueeze(0).to(self.device)
        except Exception:
            return None

        with self._torch.no_grad():
            feats = self.model.encode_image(tensor)
            feats = feats / feats.norm(dim=-1, keepdim=True)
        return feats.squeeze(0).cpu().numpy().astype(np.float32)


def vector_to_blob(v: np.ndarray) -> bytes:
    return v.astype(np.float32).tobytes()


def blob_to_vector(b: bytes) -> np.ndarray:
    return np.frombuffer(b, dtype=np.float32)


def group_by_embedding(rows, similarity_threshold: float = 0.92) -> list[list[dict]]:
    """Union-find grouping by cosine similarity of stored embeddings.

    rows is an iterable of mapping-like objects with 'path', 'is_image', 'embedding'.
    Vectors must already be L2-normalized (CLIPEmbedder does this).
    """
    items: list[dict] = []
    vectors: list[np.ndarray] = []
    for r in rows:
        if not r["is_image"] or not r["embedding"]:
            continue
        v = blob_to_vector(r["embedding"])
        if v.size == 0:
            continue
        items.append(dict(r))
        vectors.append(v)

    n = len(items)
    if n < 2:
        return []

    M = np.stack(vectors, axis=0)  # n x d, unit-norm

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    # Block cosine-similarity matmul to bound memory on large libraries.
    block = 1024
    for i0 in range(0, n, block):
        A = M[i0:i0 + block]                    # b x d
        sims = A @ M.T                          # b x n
        for li in range(sims.shape[0]):
            gi = i0 + li
            row = sims[li]
            # Only consider upper triangle to avoid double work.
            idxs = np.where(row[gi + 1:] >= similarity_threshold)[0]
            for j in idxs:
                union(gi, gi + 1 + int(j))

    groups: dict[int, list[dict]] = defaultdict(list)
    for i, r in enumerate(items):
        groups[find(i)].append(r)
    return [g for g in groups.values() if len(g) > 1]
