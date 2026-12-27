"""OCR and description search, with stand-in models: nothing is downloaded."""
import sys
import threading
import time
import types

import numpy as np
import pytest
from PIL import Image

from rewind import ocr, visual


@pytest.fixture
def engine(monkeypatch):
    seen = types.SimpleNamespace(made=[], arrays=[], result=[])

    class FakeOCR:
        def __init__(self, **kwargs):
            seen.made.append(kwargs)

        def __call__(self, array):
            seen.arrays.append(array)
            return seen.result, None

    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime",
                        types.SimpleNamespace(RapidOCR=FakeOCR))
    monkeypatch.setattr(ocr, "_engine", None)
    return seen


@pytest.fixture
def models(monkeypatch):
    seen = types.SimpleNamespace(made=[], caches=[], vector=[3.0, 4.0])

    class FakeModel:
        def __init__(self, name, cache_dir):
            time.sleep(0.05)  # long enough for two threads to overlap
            seen.made.append(name)
            seen.caches.append(cache_dir)

        def embed(self, items):
            return iter([np.array(seen.vector) for _ in items])

    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(
        ImageEmbedding=FakeModel, TextEmbedding=FakeModel))
    monkeypatch.setattr(visual, "_models", {})
    return seen


def blob(*values):
    return np.array(values, dtype=np.float32).tobytes()


def store_of(*rows):
    return types.SimpleNamespace(vectors=lambda: list(rows))


def test_text_lines_are_joined_and_engine_is_made_once(engine):
    image = Image.new("RGB", (4, 2))
    engine.result = [[None, "first", 0.9], [None, "second", 0.8]]
    assert ocr.read_text(image) == "first\nsecond"
    engine.result = None
    assert ocr.read_text(image) == ""
    assert len(engine.made) == 1 and 1 <= engine.made[0]["intra_op_num_threads"] <= 8


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "P", "1"])
def test_every_image_mode_reaches_the_engine_as_bgr(engine, mode):
    image = Image.new("RGB", (4, 2), (255, 0, 0)).convert(mode)
    ocr.read_text(image)
    array = engine.arrays[0]
    assert array.shape == (2, 4, 3)
    assert list(array[0, 0]) == list(image.convert("RGB").getpixel((0, 0)))[::-1]


def test_image_vector_has_unit_length(models, tmp_path):
    raw = visual.embed_image(Image.new("RGB", (4, 4)), tmp_path)
    assert np.frombuffer(raw, dtype=np.float32) == pytest.approx([0.6, 0.8])


def test_search_ranks_best_first_newest_on_ties(models, tmp_path):
    models.vector = [1.0, 0.0]
    store = store_of((1, 10, blob(0, 1)), (2, 20, blob(1, 0)),
                     (3, 30, blob(1, 0)), (4, 40, blob(0.5, 0.5)))
    assert visual.search(store, "a red chart", tmp_path) == [(3, 30), (2, 20), (4, 40), (1, 10)]
    assert visual.search(store, "a red chart", tmp_path, limit=2) == [(3, 30), (2, 20)]


def test_damaged_vectors_do_not_break_search(models, tmp_path):
    models.vector = [1.0, 0.0]
    store = store_of((1, 10, b"abc"), (2, 20, blob(1, 0, 0)), (3, 30, blob(np.nan, 0)),
                     (4, 40, blob(0, 1)))
    assert visual.search(store, "x", tmp_path) == [(4, 40), (3, 30)]
    assert visual.search(store_of((1, 10, b"abc")), "x", tmp_path) == []


def test_blank_query_loads_no_model(models, tmp_path):
    assert visual.search(store_of((1, 10, blob(1, 0))), "  ", tmp_path) == []
    assert not models.made


def test_threads_share_one_model(models, tmp_path):
    threads = [threading.Thread(target=visual._model, args=("text",))
               for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert models.made == ["Qdrant/clip-ViT-B-32-text"]


def test_model_cache_is_shared_not_the_throwaway_folder(models, tmp_path, monkeypatch):
    monkeypatch.setenv("REWIND_HOME", str(tmp_path / "home"))
    visual.embed_image(Image.new("RGB", (4, 4)), tmp_path / "demo" / "models")
    assert models.caches == [str(tmp_path / "home" / "models")]
