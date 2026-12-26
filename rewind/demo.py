"""Made-up moments, so the app can be shown without recording your screen."""
import time

from PIL import Image, ImageDraw, ImageFont

from . import capture, ocr, visual

SCENES = [
    ("#1d4ed8", "Sales dashboard", "Quarterly revenue graph", "firefox",
     "https://example.com/dashboard"),
    ("#14532d", "main.py - Editor", "def rank_causes(events): return sorted(events)", "code", None),
    ("#7c2d12", "Pasta recipe", "Boil the spaghetti for nine minutes", "firefox",
     "https://example.com/pasta"),
    ("#111827", "Terminal", "sudo systemctl restart NetworkManager", "kitty", None),
    ("#581c87", "Lecture notes", "Dijkstra shortest path algorithm", "firefox",
     "https://example.com/dijkstra"),
]


def draw(color: str, title: str, body: str) -> Image.Image:
    image = Image.new("RGB", (1280, 720), color)
    pen = ImageDraw.Draw(image)
    pen.text((60, 50), title, fill="white", font=ImageFont.load_default(56))
    pen.text((60, 160), body, fill="white", font=ImageFont.load_default(36))
    for i, height in enumerate((120, 200, 160, 300, 260)):
        pen.rectangle((80 + i * 150, 620 - height, 180 + i * 150, 620), fill="#93c5fd")
    return image


def fill(store, visual_on=True):
    now = time.time()
    for n, (color, title, body, app, url) in enumerate(SCENES):
        image = draw(color, title, body)
        meta = {"title": title, "app": app, "text": ocr.read_text(image), "files": [],
                "folders": [],
                "tabs": [{"url": url, "title": title, "active": True}] if url else []}
        vec = visual.embed_image(image, store.dir / "models") if visual_on else None
        store.add(capture.to_jpeg(image), meta, vec, ts=now - (len(SCENES) - n) * 600)
