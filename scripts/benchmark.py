"""Time and size of one moment, and how long search takes. Synthetic data only.

    .venv\\Scripts\\python.exe scripts\\benchmark.py [--size 2560x1440] [--json out.json]

The screen is never grabbed, the OS keyring is never used (each temporary store
gets its own key file) and nothing is downloaded: the CLIP models are used only
if Rewind has already cached them.
"""
import argparse
import base64
import io
import json
import os
import platform
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"  # never download a model from here
sys.modules["keyring"] = None  # any use of the real keyring fails loudly

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402

from rewind import capture, config, demo, ocr, visual  # noqa: E402
from rewind.store import Store  # noqa: E402

HOURS = 8  # assumed hours of active use a day
INTERVAL = config.DEFAULTS["interval"]
RETENTION = config.DEFAULTS["retention_days"]
CHANGE_RATES = (0.25, 0.5, 1.0)  # share of ticks where the screen changed
CLUSTER = 4096  # disk allocation unit
SETTLE = 0.3


def temp_store(folder: Path) -> Store:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "key").write_text(base64.b64encode(os.urandom(32)).decode())
    return Store(folder)


def timed(fn):
    """(result, wall ms, CPU ms of the whole process)."""
    cpu, wall = time.process_time(), time.perf_counter()
    result = fn()
    return result, (time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000


def repeat(fn, times=5):
    """Median wall ms."""
    return statistics.median(timed(fn)[1] for _ in range(times))


# ---------- synthetic screens ----------
def screens(size, count):
    """Four tiled made-up windows per screen, so text keeps a desktop-like size."""
    scenes = [s[0] for s in demo.scenes()]
    rng = random.Random(1)
    out = []
    for _ in range(count):
        screen = Image.new("RGB", (demo.W * 2, demo.H * 2))
        for i, scene in enumerate(rng.sample(scenes, 4)):
            screen.paste(scene, (i % 2 * demo.W, i // 2 * demo.H))
        out.append(screen if screen.size == size else screen.resize(size, Image.LANCZOS))
    return out


def words(text):
    return {w for w in text.casefold().split() if len(w) > 2}


# ---------- one moment ----------
def moments(images, store, use_visual):
    stages = ["change detection", "OCR", "embedding", "JPEG", "encryption", "store.add"]
    wall = {s: [] for s in stages}
    cpu = {s: [] for s in stages}
    sizes = {"jpeg": [], "meta": [], "vec": []}
    texts = []

    def run(stage, fn):
        time.sleep(SETTLE)  # let ONNX threads stop spinning, or their CPU lands here
        result, w, c = timed(fn)
        wall[stage].append(w)
        cpu[stage].append(c)
        return result

    previous = Image.new("RGB", images[0].size)
    for image in images:
        run("change detection", lambda: capture.changed(previous, image))
        previous = image
        text = run("OCR", lambda: ocr.read_text(image))
        vec = (run("embedding", lambda: visual.embed_image(image, store.dir / "models"))
               if use_visual else None)
        jpeg = run("JPEG", lambda: capture.to_jpeg(image))
        meta = {"title": "moonbase - Editor", "app": "code", "files": [], "folders": [],
                "tabs": [{"url": "https://example.com/board", "title": "Sprint board",
                          "active": True}], "text": text}
        plain = json.dumps(meta).encode()
        sealed = run("encryption", lambda: [store.box.seal(d) for d in (jpeg, plain, vec) if d])
        sizes["jpeg"].append(len(sealed[0]))
        sizes["meta"].append(len(sealed[1]))
        sizes["vec"].append(len(sealed[2]) if vec else 0)
        run("store.add", lambda: store.add(jpeg, meta, vec))
        texts.append(text)
    return wall, cpu, sizes, texts


# ---------- search ----------
def fill(store, count, texts):
    """Rows as store.add writes them, in one transaction and without frames."""
    vocabulary = sorted({w for t in texts for w in t.split()})
    rng = random.Random(2)
    noise = np.random.default_rng(2)
    now = time.time()

    def rows():
        for n in range(count):
            lines = texts[n % len(texts)].split("\n")
            rng.shuffle(lines)  # same length as real OCR output, not identical
            meta = {"title": f"window {n} - {rng.choice(vocabulary)}", "app": "code",
                    "files": [], "folders": [], "tabs": [], "text": "\n".join(lines)}
            vec = noise.standard_normal(512).astype(np.float32)
            yield (now - (count - n) * INTERVAL, store.box.seal(json.dumps(meta).encode()),
                   store.box.seal((vec / np.linalg.norm(vec)).tobytes()))

    with store.db:
        store.db.executemany("INSERT INTO moments (ts, meta, vec) VALUES (?, ?, ?)", rows())


def search_times(folder, count, texts, use_visual):
    store = temp_store(folder)
    fill(store, count, texts)
    miss = "zzqxnotthere"  # no match, so every moment is read
    hit = max(words(texts[0]), key=len)
    out = {}
    store._cache.clear()
    out["text, first search (decrypts all)"] = timed(lambda: store.search(miss))[1]
    out["text, cached, no match"] = repeat(lambda: store.search(miss))
    out["text, cached, common word"] = repeat(lambda: store.search(hit))
    out["timeline query"] = repeat(store.timeline)
    out["vectors() (decrypt, every description search)"] = repeat(store.vectors, 3)
    if use_visual:
        visual.search(store, "warm up", store.dir / "models")
        out["description search, total"] = repeat(
            lambda: visual.search(store, "a chart of revenue", store.dir / "models"), 3)
    out["database bytes per row"] = (folder / "rewind.db").stat().st_size / count
    store.db.close()
    return out


# ---------- probes for possible optimisations ----------
def changed_numpy(previous_small, current):
    """capture.changed without the Python loop or redoing the previous frame."""
    small = current.convert("L").resize((160, 90))
    diff = np.asarray(ImageChops.difference(previous_small, small))
    return np.count_nonzero(diff > 24) / diff.size > 0.004, small


def encode(image, fmt, width, **options):
    if image.width > width:
        image = image.resize((width, image.height * width // image.width))
    out = io.BytesIO()
    image.save(out, fmt, **options)
    return out.getvalue()


def probes(images, texts):
    out = {}
    a, b = images[0], images[1]
    small = a.convert("L").resize((160, 90))
    out["change detection, current"] = {"ms": repeat(lambda: capture.changed(a, b), 20)}
    out["change detection, numpy + cached previous"] = {
        "ms": repeat(lambda: changed_numpy(small, b), 20)}
    for name, fmt, width, options in (
            ("JPEG 1600 q70 (current)", "JPEG", 1600, {"quality": 70}),
            ("JPEG 1600 q55", "JPEG", 1600, {"quality": 55}),
            ("JPEG 1280 q70", "JPEG", 1280, {"quality": 70}),
            ("WebP 1600 q70 method 4", "WEBP", 1600, {"quality": 70, "method": 4}),
            ("WebP 1600 q70 method 0", "WEBP", 1600, {"quality": 70, "method": 0})):
        results = [timed(lambda: encode(i, fmt, width, **options)) for i in images]
        out[name] = {"ms": statistics.median(r[1] for r in results),
                     "bytes": statistics.mean(len(r[0]) for r in results)}
    for width in (1920, 1600, 1280):
        scaled = [i.resize((width, i.height * width // i.width)) for i in images]
        results = [timed(lambda: ocr.read_text(i)) for i in scaled]
        kept = [len(words(r[0]) & words(t)) / max(1, len(words(t)))
                for r, t in zip(results, texts)]
        out[f"OCR at width {width}"] = {"ms": statistics.median(r[1] for r in results),
                                        "cpu ms": statistics.median(r[2] for r in results),
                                        "words kept": statistics.mean(kept)}
    # A small change (a cursor line of typing): what re-reading only that strip costs.
    edited = a.copy()
    ImageDraw.Draw(edited).text((400, 600), "def new_line(): return 42", fill="#2563eb",
                                font=demo.font(28))
    box = ImageChops.difference(a, edited).getbbox()
    strip = edited.crop((0, max(0, box[1] - 40), edited.width, min(edited.height, box[3] + 40)))
    out["OCR of only the changed strip"] = {"ms": repeat(lambda: ocr.read_text(strip), 3)}
    # ONNX thread count, and skipping the upside-down-text classifier.
    from rapidocr_onnxruntime import RapidOCR
    arrays = [np.array(i)[:, :, ::-1] for i in images[:4]]
    for threads, cls in ((8, True), (8, False), (4, True), (2, True), (1, True)):
        engine = RapidOCR(intra_op_num_threads=threads)
        engine(arrays[0])
        results = []
        for array in arrays:
            time.sleep(SETTLE)
            results.append(timed(lambda: engine(array, use_cls=cls)))
        out[f"OCR {threads} threads" + ("" if cls else ", no angle classifier")] = {
            "ms": statistics.median(r[1] for r in results),
            "cpu ms": statistics.median(r[2] for r in results)}
    time.sleep(SETTLE)
    text, ms, cpu = timed(lambda: ocr.read_text(dense(a.size)))
    out["OCR of a text-filled screen"] = {"ms": ms, "cpu ms": cpu, "characters": len(text)}
    return out


def dense(size):
    """A screen full of small text, the slow end for OCR."""
    image = Image.new("RGB", size, "white")
    pen = ImageDraw.Draw(image)
    vocabulary = ("the rover battery telemetry packet returns a value for every sensor "
                  "while the planner checks each route and saves the result").split()
    rng = random.Random(3)
    for x in range(20, size[0] - 600, size[0] // 2):
        for y in range(10, size[1] - 30, 26):
            demo.write(pen, x, y, " ".join(rng.choices(vocabulary, k=14))[:90], 20)
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--size", default="2560x1440", help="synthetic screen size")
    parser.add_argument("--moments", type=int, default=20)
    parser.add_argument("--counts", type=int, nargs="+", default=[1000, 10000])
    parser.add_argument("--json", type=Path, help="also write the numbers here")
    args = parser.parse_args()
    size = tuple(int(v) for v in args.size.lower().split("x"))

    images = screens(size, max(2, args.moments))
    report = {"size": args.size, "moments": len(images), "cpus": os.cpu_count(),
              "python": platform.python_version(), "interval": INTERVAL}

    with tempfile.TemporaryDirectory(prefix="rewind-bench-", ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        _, report["OCR load ms"], _ = timed(lambda: ocr.read_text(images[0]))
        use_visual = True
        try:
            _, report["CLIP vision load ms"], _ = timed(
                lambda: visual.embed_image(images[0], tmp))
            visual._model("text")
        except Exception as exc:
            use_visual = False
            report["embedding skipped"] = str(exc)

        store = temp_store(tmp / "one")
        wall, cpu, sizes, texts = moments(images, store, use_visual)
        store.db.close()
        report["stages"] = {
            s: {"median ms": statistics.median(v), "p95 ms": float(np.percentile(v, 95)),
                "cpu ms": statistics.mean(cpu[s])} for s, v in wall.items() if v}
        report["bytes"] = {k: statistics.mean(v) for k, v in sizes.items()}
        report["characters of text"] = statistics.mean(len(t) for t in texts)

        report["search"] = {n: search_times(tmp / f"search{n}", n, texts, use_visual)
                            for n in args.counts}
        report["probes"] = probes(images[:8], texts[:8])

    # store.add already seals, so "encryption" is not counted twice.
    saved = ["change detection", "OCR", "embedding", "JPEG", "store.add"]
    report["per saved moment"] = {
        kind: sum(report["stages"].get(s, {}).get(f"{field}", 0) for s in saved)
        for kind, field in (("wall ms", "median ms"), ("cpu ms", "cpu ms"))}

    row = report["search"][max(report["search"])]["database bytes per row"]
    frame = report["bytes"]["jpeg"]
    on_disk = (frame // CLUSTER + 1) * CLUSTER + row
    report["bytes"]["database row (measured)"] = row
    report["bytes"]["on disk per moment"] = on_disk
    report["projection"] = {}
    for rate in CHANGE_RATES:
        per_day = HOURS * 3600 / INTERVAL * rate
        report["projection"][f"{rate:.0%} of ticks change"] = {
            "moments/day": per_day, "MB/day": per_day * on_disk / 1e6,
            f"GB kept ({RETENTION} days)": per_day * on_disk * RETENTION / 1e9,
            "CPU core-minutes/day": per_day * report["per saved moment"]["cpu ms"] / 60000}

    def show(value, indent=0):
        for key, item in value.items():
            if isinstance(item, dict):
                print(" " * indent + str(key))
                show(item, indent + 2)
            else:
                text = f"{item:,.2f}" if isinstance(item, float) else str(item)
                print(f"{' ' * indent}{key}: {text}")

    show(report)
    if args.json:
        args.json.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
