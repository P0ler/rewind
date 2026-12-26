"""Made-up moments, so the app can be shown without recording your screen.

Everything here (people, places, projects, numbers) is fictional.
"""
import math
import random
import time

from PIL import Image, ImageDraw, ImageFont

from . import capture, ocr, visual

W, H = 1280, 720
INK, MUTED, WHITE, LINE = "#111827", "#6b7280", "#ffffff", "#d1d5db"
BLUE, GREEN, RED, AMBER, PURPLE = "#2563eb", "#16a34a", "#dc2626", "#f59e0b", "#7c3aed"
PALETTE = [BLUE, GREEN, AMBER, PURPLE, RED]
_fonts = {}


def font(size, mono=False):
    if (size, mono) not in _fonts:
        names = (("consola.ttf", "DejaVuSansMono.ttf") if mono
                 else ("segoeui.ttf", "DejaVuSans.ttf"))
        for name in names:
            try:
                _fonts[size, mono] = ImageFont.truetype(name, size)
                break
            except OSError:
                pass
        else:
            _fonts[size, mono] = ImageFont.load_default(size)
    return _fonts[size, mono]


def write(pen, x, y, text, size=24, fill=INK, mono=False, step=None):
    """Draw one or more lines of text."""
    for i, line in enumerate(text.split("\n")):
        pen.text((x, y + i * (step or int(size * 1.6))), line, fill=fill, font=font(size, mono))


def box(pen, xy, fill=WHITE, outline=None, radius=10):
    pen.rounded_rectangle(xy, radius, fill=fill, outline=outline)


# ---------- windows ----------
def browser(title, url, bg=WHITE):
    image = Image.new("RGB", (W, H), bg)
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, W, 92), fill="#e5e7eb")
    box(pen, (12, 8, 340, 50))
    write(pen, 26, 15, title[:30], 18)
    for i, color in enumerate((RED, AMBER, GREEN)):
        pen.ellipse((1180 + i * 28, 18, 1196 + i * 28, 34), fill=color)
    write(pen, 24, 56, "<   >   C", 20, MUTED)
    box(pen, (150, 54, 1260, 86), radius=16)
    write(pen, 170, 58, url.replace("https://", ""), 18)
    return image, pen


def editor(filename, code, output=""):
    image = Image.new("RGB", (W, H), "#1e1e2e")
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, 240, H), fill="#181825")
    write(pen, 20, 20, "EXPLORER", 16, "#a6adc8")
    write(pen, 20, 56, "moonbase/\n  planner.py\n  rover.py\n  telemetry.py\n  tests/\n"
          "  README.md", 18, "#cdd6f4", True)
    pen.rectangle((240, 0, W, 48), fill="#11111b")
    write(pen, 264, 10, filename, 20, "#cdd6f4")
    for n, line in enumerate(code.split("\n")):
        stripped = line.strip()
        color = ("#cba6f7" if stripped.startswith(("def ", "class ", "return", "import", "from"))
                 else "#a6e3a1" if stripped.startswith(("#", '"')) else "#cdd6f4")
        write(pen, 260, 66 + n * 34, f"{n + 1:>3}", 20, "#585b70", True)
        write(pen, 320, 66 + n * 34, line, 22, color, True)
    if output:
        pen.rectangle((240, 530, W, H), fill="#11111b")
        write(pen, 264, 544, "PROBLEMS  OUTPUT  DEBUG CONSOLE", 16, "#a6adc8")
        write(pen, 264, 580, output, 20, "#f9e2af", True)
    return image


def terminal(lines):
    image = Image.new("RGB", (W, H), "#0b0f14")
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, W, 44), fill="#1f2937")
    write(pen, 20, 8, "Terminal - sam@moonbase: ~/moonbase", 18, "#e5e7eb")
    for n, line in enumerate(lines.split("\n")):
        color = ("#4ade80" if line.startswith("$") else "#f87171" if "FAIL" in line
                 or "Error" in line else "#d1d5db")
        write(pen, 24, 66 + n * 36, line, 22, color, True)
    return image


def chat(channel, messages):
    image = Image.new("RGB", (W, H), WHITE)
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, 280, H), fill="#3f0e40")
    write(pen, 24, 20, "Orbit Labs", 28, WHITE)
    write(pen, 24, 90, "# general\n# launch-team\n# snacks\n# design\n\nMira Okafor\nTheo Lindqvist\n"
          "Priya Raman", 20, "#e9d5ff", step=40)
    write(pen, 312, 20, channel, 28)
    pen.line((280, 70, W, 70), fill=LINE, width=2)
    for n, (name, text) in enumerate(messages):
        y = 96 + n * 100
        box(pen, (312, y, 368, y + 56), PALETTE[sum(map(ord, name)) % 5])
        write(pen, 330, y + 10, name[0], 26, WHITE)
        write(pen, 388, y - 4, name, 20, MUTED)
        write(pen, 388, y + 28, text, 24)
    box(pen, (312, 644, 1250, 696), outline=LINE)
    write(pen, 332, 654, f"Message {channel}", 20, MUTED)
    return image


# ---------- pictures, for description search ----------
def bars(pen):
    write(pen, 60, 120, "Quarterly revenue - Lemonade Division", 38)
    for i, (label, v) in enumerate((("Q1", 140), ("Q2", 230), ("Q3", 390), ("Q4", 310))):
        x = 140 + i * 260
        pen.rectangle((x, 620 - v, x + 150, 620), fill=PALETTE[i])
        write(pen, x + 50, 632, label, 28)
        write(pen, x + 30, 575 - v, f"${v // 10}.{i + 2}k", 28)


def line_chart(pen):
    write(pen, 60, 120, "Rover battery level over 24 hours", 38)
    points = [(100 + i * 46, 420 - 160 * math.sin(i / 4) - i * 3) for i in range(24)]
    for y in range(240, 650, 100):
        pen.line((100, y, 1180, y), fill=LINE, width=2)
    pen.line(points, fill=GREEN, width=8, joint="curve")
    write(pen, 880, 180, "Lowest: 18% at 04:00", 26, RED)


def pie(pen):
    write(pen, 60, 120, "Where the snack budget went", 38)
    start = -90
    for i, (label, share) in enumerate((("Coffee", 42), ("Biscuits", 28), ("Fruit", 17),
                                        ("Mystery jar", 13))):
        end = start + share * 3.6
        pen.pieslice((120, 200, 580, 660), start, end, fill=PALETTE[i])
        box(pen, (700, 260 + i * 80, 740, 300 + i * 80), PALETTE[i])
        write(pen, 764, 258 + i * 80, f"{label}  {share}%", 32)
        start = end


def route_map(pen):
    pen.rectangle((0, 92, W, H), fill="#d9f0d3")
    pen.polygon([(820, 92), (1280, 92), (1280, 720), (980, 720), (900, 430)], fill="#93c5fd")
    for y in (220, 380, 540):
        pen.line((0, y, 880, y + 40), fill=WHITE, width=14)
    for x in (220, 480, 700):
        pen.line((x, 92, x - 60, 720), fill=WHITE, width=14)
    pen.line([(160, 620), (360, 520), (430, 320), (660, 260), (760, 170)], fill=RED, width=10)
    for x, y in ((160, 620), (760, 170)):
        pen.ellipse((x - 20, y - 20, x + 20, y + 20), fill=RED, outline=WHITE, width=5)
    box(pen, (40, 120, 470, 250))
    write(pen, 60, 132, "Harbour Walk to Glass Museum\n2.4 km - 31 min on foot", 26)


def sunset(pen):
    for y in range(92, 520, 4):
        t = (y - 92) / 430
        pen.rectangle((0, y, W, y + 4), fill=(int(70 + 180 * t), int(40 + 110 * t),
                                              int(130 - 50 * t)))
    pen.ellipse((560, 300, 720, 460), fill="#fde047")
    pen.polygon([(0, 540), (300, 260), (560, 540)], fill="#312e81")
    pen.polygon([(380, 540), (850, 220), (1280, 540)], fill="#1e1b4b")
    pen.rectangle((0, 520, W, H), fill="#0f3460")
    for i in range(8):
        pen.line((600 - i * 18, 540 + i * 22, 690 + i * 18, 540 + i * 22), fill=AMBER, width=5)
    write(pen, 50, 650, "Lake Verrin at sunset - cabin weekend, two nights from $180", 30, WHITE)


def cat(pen):
    pen.rectangle((0, 92, W, H), fill="#fef3c7")
    orange = "#f97316"
    pen.polygon([(420, 300), (440, 150), (540, 250)], fill=orange)
    pen.polygon([(860, 300), (840, 150), (740, 250)], fill=orange)
    pen.ellipse((400, 210, 880, 610), fill=orange)
    for x in (520, 700):
        pen.ellipse((x, 340, x + 70, 420), fill=WHITE)
        pen.ellipse((x + 25, 350, x + 45, 410), fill=INK)
    pen.polygon([(615, 460), (665, 460), (640, 490)], fill="#be185d")
    for dy in (-25, 0, 25):
        pen.line((580, 500, 380, 490 + dy * 2), fill=INK, width=3)
        pen.line((700, 500, 900, 490 + dy * 2), fill=INK, width=3)
    write(pen, 300, 640, "Biscuit, office cat, refuses to attend stand-up", 34)


def pasta(pen):
    write(pen, 60, 120, "Weeknight tomato basil spaghetti", 38)
    write(pen, 60, 210, "Ingredients\n- 200 g spaghetti\n- 6 ripe tomatoes\n- 2 garlic cloves\n"
          "- fresh basil\n\nBoil for nine minutes,\nthen save a cup of water.", 28)
    pen.ellipse((660, 180, 1180, 700), fill="#e5e7eb")
    pen.ellipse((710, 230, 1130, 650), fill=WHITE)
    rng = random.Random(4)
    for _ in range(90):
        x, y = rng.randint(780, 990), rng.randint(300, 510)
        pen.arc((x, y, x + 90, y + 70), rng.randint(0, 180), rng.randint(200, 360), "#facc15", 6)
    for x, y in ((850, 370), (960, 440), (870, 500), (990, 350)):
        pen.ellipse((x, y, x + 56, y + 56), fill=RED)
        pen.ellipse((x + 30, y - 12, x + 74, y + 12), fill=GREEN)


def weather(pen):
    pen.rectangle((0, 92, W, H), fill="#bae6fd")
    write(pen, 60, 120, "Port Ellery forecast", 40)
    pen.ellipse((120, 210, 340, 430), fill="#facc15")
    for x, y in ((240, 340), (300, 300), (370, 340)):
        pen.ellipse((x, y, x + 130, y + 110), fill=WHITE)
    write(pen, 580, 230, "21 C  Partly cloudy\nRain after 6 pm\nWind 14 km/h northwest", 36)
    for i, day in enumerate(("Mon 19", "Tue 22", "Wed 17", "Thu 18", "Fri 24")):
        box(pen, (60 + i * 236, 510, 270 + i * 236, 660))
        write(pen, 110 + i * 236, 555, day + " C", 30)


def flight(pen):
    write(pen, 60, 120, "Your boarding pass (sample)", 38)
    box(pen, (120, 210, 1160, 620), "#eff6ff", BLUE, 30)
    pen.rectangle((120, 250, 1160, 330), fill=BLUE)
    write(pen, 160, 265, "PAPERPLANE AIR  -  FLIGHT PP 204", 34, WHITE)
    write(pen, 160, 370, "Port Ellery  >  Northwick\nPassenger: Sam Sample\n"
          "Gate B7   Seat 14C   Boarding 07:45", 32)
    for i in range(46):
        pen.rectangle((900 + i * 5, 380, 901 + i * 5 + (i * 7) % 3, 560), fill=INK)


def kanban(pen):
    columns = (("To do", ("Order solar panels", "Write rover docs", "Name the drone")),
               ("Doing", ("Fix dust sensor", "Plan crater route")),
               ("Done", ("Buy more coffee", "Calibrate antenna", "Demo slides")))
    write(pen, 40, 110, "Moonbase sprint 7", 34)
    for i, (name, cards) in enumerate(columns):
        x = 40 + i * 410
        box(pen, (x, 170, x + 380, 690), "#f3f4f6")
        write(pen, x + 20, 184, name, 30)
        for j, card in enumerate(cards):
            box(pen, (x + 16, 250 + j * 130, x + 364, 360 + j * 130), outline=LINE)
            pen.rectangle((x + 34, 268 + j * 130, x + 110, 280 + j * 130), fill=PALETTE[(i + j) % 5])
            write(pen, x + 34, 298 + j * 130, card, 26)


def calendar(pen):
    write(pen, 40, 108, "Team calendar - next week", 34)
    for i, day in enumerate(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")):
        x = 40 + i * 242
        write(pen, x + 8, 165, day, 26)
        for j in range(6):
            pen.rectangle((x, 210 + j * 80, x + 234, 286 + j * 80), outline=LINE)
    for col, row, text, color in ((0, 0, "Stand-up", BLUE), (1, 2, "Design review", PURPLE),
                                  (2, 1, "Dentist 10:30", RED), (3, 3, "Rover field test", GREEN),
                                  (4, 4, "Pizza Friday", AMBER), (2, 4, "1:1 with Mira", BLUE)):
        box(pen, (44 + col * 242, 214 + row * 80, 270 + col * 242, 282 + row * 80), color)
        write(pen, 56 + col * 242, 228 + row * 80, text, 24, WHITE)


def rocket(pen):
    pen.rectangle((0, 92, W, H), fill="#0f172a")
    rng = random.Random(7)
    for _ in range(150):
        x, y = rng.randint(0, W), rng.randint(100, H)
        pen.ellipse((x, y, x + 3, y + 3), fill=WHITE)
    pen.ellipse((940, 150, 1140, 350), fill="#cbd5e1")
    pen.polygon([(260, 470), (340, 190), (420, 470)], fill=WHITE)
    pen.rectangle((290, 350, 390, 540), fill=WHITE)
    pen.ellipse((315, 330, 365, 380), fill=BLUE)
    pen.polygon([(290, 460), (230, 570), (290, 540)], fill=RED)
    pen.polygon([(390, 460), (450, 570), (390, 540)], fill=RED)
    pen.polygon([(300, 540), (340, 690), (380, 540)], fill=AMBER)
    write(pen, 520, 420, "Model rocket club\nLaunch day: Saturday\nBring your own parachute",
          36, WHITE)


def graph(pen):
    write(pen, 40, 110, "Lecture 12: Dijkstra shortest path algorithm", 34)
    nodes = {"A": (140, 420), "B": (380, 240), "C": (420, 580), "D": (660, 400), "E": (860, 250)}
    for a, b, cost in (("A", "B", 4), ("A", "C", 2), ("C", "B", 1), ("B", "D", 5),
                       ("C", "D", 8), ("D", "E", 2)):
        (x, y), (u, v) = nodes[a], nodes[b]
        pen.line((x, y, u, v), fill=MUTED, width=5)
        write(pen, (x + u) // 2 + 8, (y + v) // 2 - 34, str(cost), 28, RED)
    for name, (x, y) in nodes.items():
        pen.ellipse((x - 42, y - 42, x + 42, y + 42), fill=BLUE)
        write(pen, x - 11, y - 24, name, 34, WHITE)
    write(pen, 940, 380, "Visit order\nA, C, B, D, E\n\nCost to E: 10\nUse a priority\nqueue", 28)


def sheet(pen):
    write(pen, 40, 108, "Cabin trip - shared expenses", 34)
    rows = (("Item", "Paid by", "Amount"), ("Cabin deposit", "Mira", "$120.00"),
            ("Groceries", "Theo", "$64.50"), ("Fuel", "Priya", "$48.20"),
            ("Board games", "Sam", "$22.00"), ("Firewood", "Mira", "$15.00"),
            ("Total", "", "$269.70"))
    for j, row in enumerate(rows):
        for i, cell in enumerate(row):
            x, y = 40 + i * 400, 180 + j * 72
            pen.rectangle((x, y, x + 400, y + 72), fill="#dcfce7" if j == 0 else WHITE,
                          outline=LINE)
            write(pen, x + 20, y + 16, cell, 28)


def video_call(pen):
    pen.rectangle((0, 92, W, H), fill="#202124")
    for i, name in enumerate(("Mira Okafor", "Theo Lindqvist", "Priya Raman", "Sam (you)")):
        x, y = 60 + i % 2 * 590, 110 + i // 2 * 260
        box(pen, (x, y, x + 570, y + 245), "#3c4043")
        pen.ellipse((x + 240, y + 40, x + 330, y + 130), fill=PALETTE[i])
        pen.pieslice((x + 195, y + 135, x + 375, y + 285), 180, 360, fill=PALETTE[i])
        write(pen, x + 16, y + 200, name, 24, WHITE)
    box(pen, (560, 640, 720, 700), RED, radius=28)
    write(pen, 610, 652, "Leave", 24, WHITE)


def page(painter, title, path):
    url = f"https://example.com/{path}"
    image, pen = browser(title, url)
    painter(pen)
    return image, title, "firefox", url


def code(filename, source, output=""):
    return editor(filename, source, output), f"{filename} - Editor", "code", None


def shell(title, lines):
    return terminal(lines), title, "kitty", None


def talk(channel, *messages):
    return chat(channel, messages), f"{channel} - Orbit chat", "teamchat", None


# The afternoon in order. BREAKS below splits it into stretches of work.
def scenes():
    return [
        talk("#general", ("Mira Okafor", "Good afternoon! Demo is at five today."),
                 ("Theo Lindqvist", "Rover telemetry is flaky again."),
                 ("Priya Raman", "I will take the dust sensor bug.")),
        page(kanban, "Sprint board", "board"),
        code("telemetry.py", '# Parse packets from the rover\ndef parse_packet(raw):\n'
                 '    battery, dust = raw.split(",")\n    return {"battery": int(battery),\n'
                 '            "dust": float(dust)}'),
        shell("Run tests - Terminal", "$ pytest -q\n..F..\nFAIL test_parse_empty_packet\n"
                   "ValueError: not enough values to unpack\n1 failed, 4 passed in 0.82s"),
        page(line_chart, "Battery monitor", "telemetry/battery"),
        code("telemetry.py", 'def parse_packet(raw):\n    if not raw:\n        return None\n'
                  '    battery, dust = raw.split(",")\n    return {"battery": int(battery),\n'
                  '            "dust": float(dust)}', "Saved. No problems found."),
        shell("Tests pass - Terminal", "$ pytest -q\n.....\n5 passed in 0.79s\n"
                   '$ git commit -m "Handle empty rover packets"\n 1 file changed, 2 insertions(+)'),
        talk("#launch-team", ("Priya Raman", "Empty packet bug is fixed and merged."),
                  ("Mira Okafor", "Nice. Can you check the snack budget too?"),
                  ("Theo Lindqvist", "The door code for the lab is taped to the toaster.")),
        page(pie, "Snack budget", "budget/snacks"),
        page(cat, "Office cat of the week", "news/biscuit"),
        # after a coffee break
        page(graph, "Lecture notes", "notes/dijkstra"),
        code("planner.py", 'import heapq\n\ndef shortest_path(graph, start):\n'
                  '    best, queue = {start: 0}, [(0, start)]\n    while queue:\n'
                  '        cost, node = heapq.heappop(queue)\n'
                  '        for near, step in graph[node]:\n'
                  '            if cost + step < best.get(near, 1e9):\n'
                  '                best[near] = cost + step\n'
                  '                heapq.heappush(queue, (best[near], near))\n    return best'),
        shell("Planner run - Terminal", "$ python planner.py --from base --to crater\n"
                   "Loading map: 214 waypoints\nRoute found: 12 hops, 3.8 km\n"
                   "Estimated battery use: 46%"),
        page(route_map, "Walking directions", "maps/glass-museum"),
        page(weather, "Weather", "weather/port-ellery"),
        talk("#snacks", ("Theo Lindqvist", "Ordering noodles, who wants in?"),
                  ("Priya Raman", "Sesame tofu for me please."),
                  ("Mira Okafor", "Surprise me, no mushrooms.")),
        page(pasta, "Pasta recipe", "recipes/spaghetti"),
        # after a long break
        page(bars, "Sales dashboard", "dashboard"),
        page(video_call, "Design review call", "meet/design-review"),
        talk("#design", ("Mira Okafor", "Make the rover icon rounder."),
                   ("Theo Lindqvist", "Teal accent or orange?"),
                   ("Priya Raman", "Orange. It matches Biscuit.")),
        page(calendar, "Calendar", "calendar"),
        page(flight, "Boarding pass", "trips/pp204"),
        page(sunset, "Cabin weekend", "stays/lake-verrin"),
        page(sheet, "Trip expenses", "sheets/cabin"),
        # after a short walk
        page(rocket, "Rocket club", "club/rockets"),
        code("rover.py", 'class Rover:\n    """A very small, very dusty robot."""\n\n'
                   '    def __init__(self, name="Pebble"):\n        self.name = name\n'
                   '        self.battery = 100\n\n    def drive(self, metres):\n'
                   '        self.battery -= metres * 0.01\n        return self.battery'),
        shell("Deploy - Terminal", "$ ./deploy.sh staging\nBuilding container image...\n"
                    "Uploading 48 MB\nHealth check: OK\nDeployed moonbase v0.7.1 to staging"),
        talk("#launch-team", ("Mira Okafor", "Staging looks great, ship the slides."),
                   ("Theo Lindqvist", "Rover named Pebble, by popular vote."),
                   ("Priya Raman", "See you all at five.")),
        page(lambda pen: write(pen, 100, 180, "Moonbase: a tiny rover with big plans\n\n"
                                     "1. Why dust matters\n2. Shortest paths on rough ground\n"
                                     "3. Live battery telemetry\n4. Meet Pebble", 40),
                   "Demo slides", "slides/moonbase"),
    ]


# Minutes away from the desk before the scene at that position.
BREAKS = {10: 38, 17: 67, 24: 41}
STEP = 4  # seconds, like real capture; the timeline shows anything over 90 as a break


def fill(store, visual_on=True):
    windows = scenes()
    length = len(windows) * STEP + sum(BREAKS.values()) * 60
    ts = time.time() - length  # the afternoon ends just now
    print(f"Preparing {len(windows)} made-up moments...", flush=True)
    for n, (image, title, app, url) in enumerate(windows):
        ts += STEP + BREAKS.get(n, 0) * 60
        meta = {"title": title, "app": app, "text": ocr.read_text(image), "files": [],
                "folders": [],
                "tabs": [{"url": url, "title": title, "active": True}] if url else []}
        vec = None
        if visual_on:
            try:
                vec = visual.embed_image(image, store.dir / "models")
            except Exception as exc:
                visual_on = False
                print(f"Description search is off: {exc}", flush=True)
        store.add(capture.to_jpeg(image), meta, vec, ts=ts)
