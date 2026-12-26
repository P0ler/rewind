"""Describe-what-you-saw search using a small local CLIP model."""
from pathlib import Path

import numpy as np

from . import config

_models = {}


def _model(kind: str, cache: Path):
    # One shared cache, so demo runs do not download the model again.
    cache = config.data_dir() / "models"
    if kind not in _models:
        from fastembed import ImageEmbedding, TextEmbedding
        cls = ImageEmbedding if kind == "vision" else TextEmbedding
        _models[kind] = cls(f"Qdrant/clip-ViT-B-32-{kind}", cache_dir=str(cache))
    return _models[kind]


def _unit(vec) -> np.ndarray:
    vec = np.asarray(vec, dtype=np.float32)
    return vec / (np.linalg.norm(vec) or 1)


def embed_image(image, cache: Path) -> bytes:
    return _unit(next(iter(_model("vision", cache).embed([image])))).tobytes()


def search(store, query: str, cache: Path, limit: int = 24):
    target = _unit(next(iter(_model("text", cache).embed([query]))))
    scored = [(float(target @ np.frombuffer(v, dtype=np.float32)), i, ts)
              for i, ts, v in store.vectors()]
    return [(i, ts) for _, i, ts in sorted(scored, reverse=True)[:limit]]
