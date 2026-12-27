"""Describe-what-you-saw search using a small local CLIP model."""
import threading
from pathlib import Path

import numpy as np

from . import config

_models = {}
# One lock each, so loading the search model never stalls the recorder.
_locks = {"vision": threading.Lock(), "text": threading.Lock()}


def _model(kind: str):
    # One shared cache, not the caller's folder: demo runs use a throwaway one
    # and would download the model again every time.
    cache = config.data_dir() / "models"
    # Locked so the recorder and web requests never load the same model twice.
    with _locks[kind]:
        if kind not in _models:
            from fastembed import ImageEmbedding, TextEmbedding
            cls = ImageEmbedding if kind == "vision" else TextEmbedding
            _models[kind] = cls(f"Qdrant/clip-ViT-B-32-{kind}", cache_dir=str(cache))
        return _models[kind]


def _unit(vec) -> np.ndarray:
    vec = np.asarray(vec, dtype=np.float32)
    return vec / (np.linalg.norm(vec) or 1)


def embed_image(image, cache: Path) -> bytes:
    return _unit(next(iter(_model("vision").embed([image])))).tobytes()


def search(store, query: str, cache: Path, limit: int = 24):
    """The (id, ts) of the closest matches, best first."""
    if not query.strip() or limit <= 0:
        return []
    target = _unit(next(iter(_model("text").embed([query]))))
    # A vector of the wrong size is damaged: skip it rather than fail the search.
    rows = [r for r in store.vectors() if len(r[2]) == target.nbytes]
    if not rows:
        return []
    matrix = np.frombuffer(b"".join(r[2] for r in rows), dtype=np.float32)
    scores = np.nan_to_num(matrix.reshape(len(rows), -1) @ target, nan=-np.inf)
    ids = np.array([r[0] for r in rows])
    best = np.lexsort((ids, scores))[::-1][:limit]  # ties: newest first
    return [(rows[i][0], rows[i][1]) for i in best]
