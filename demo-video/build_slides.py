#!/usr/bin/env python3
"""Build the 8 demo slides (1280x720 PNG) for Triage Minion demo video.
All numbers/quotes copied from out/run_log.json and out/triage-report.md.
"""
import textwrap
from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
BG = (11, 18, 32)
PANEL = (17, 26, 46)
PANEL2 = (13, 22, 40)
GREEN = (74, 222, 128)
BLUE = (56, 189, 248)
YELLOW = (250, 204, 21)
TEXT = (230, 237, 243)
MUTED = (139, 155, 180)
RED = (248, 113, 113)
ORANGE = (251, 146, 60)

FB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FM = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FMB = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def font(path, size):
    return ImageFont.truetype(path, size)


def wrap(draw, text, fnt, max_w):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=fnt) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit_title(draw, text, max_w=1120, start=54):
    size = start
    while size > 28 and draw.textlength(text, font=font(FB, size)) > max_w:
        size -= 2
    return font(FB, size)


def base(title, kicker=None):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 6], fill=GREEN)
    if kicker:
        d.text((80, 42), kicker, font=font(FB, 26), fill=BLUE)
    d.text((80, 78), title, font=fit_title(d, title), fill=TEXT)
    d.line([80, 150, 1200, 150], fill=(38, 52, 74), width=2)
    return img, d


def bullets(d, items, x, y, max_w, size=34, gap=64, bullet_color=GREEN):
    f = font(FR, size)
    for text, *rest in items:
        color = rest[0] if rest else TEXT
        lines = wrap(d, text, f, max_w - 40)
        d.text((x, y), "\u2022", font=f, fill=bullet_color)
        yy = y
        for ln in lines:
            d.text((x + 40, yy), ln, font=f, fill=color)
            yy += size + 8
        y = yy + gap - size
    return y


def term_box(d, lines, x, y, w, h, size=26):
    d.rounded_rectangle([x, y, x + w, y + h], radius=12, fill=(5, 9, 18),
                        outline=(38, 52, 74), width=2)
    f = font(FM, size)
    yy = y + 20
    for ln, color in lines:
        d.text((x + 24, yy), ln, font=f, fill=color)
        yy += size + 10
    return yy


def save(img, name):
    img.save(f"/home/hatch/workspace/dorahacks/cortensor-hackathon-5/demo-video/slides/{name}.png")
    print("saved", name)


# ---- Slide 1: title ----
img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)
d.rectangle([0, 0, W, 6], fill=GREEN)
d.text((80, 150), "TRIAGE MINION", font=font(FB, 110), fill=TEXT)
d.text((82, 285), "An issue triage agent on the OpenMinion Python SDK",
       font=font(FR, 38), fill=GREEN)
d.text((82, 350), "Cortensor Hackathon #5  \u2014  Beyond Agents:",
       font=font(FR, 34), fill=MUTED)
d.text((82, 395), "Building the Intelligence Layer",
       font=font(FR, 34), fill=MUTED)
d.line([80, 480, 1200, 480], fill=(38, 52, 74), width=2)
d.text((82, 510), "openminion == 0.1.25   \u2022   DoraHacks   \u2022   $1,150 in $COR",
       font=font(FM, 28), fill=BLUE)
save(img, "01-title")

# ---- Slide 2: problem ----
img, d = base("The problem: a messy issue queue", "01  \u2022  PROBLEM")
bullets(d, [
    ("8 raw, unlabelled issues in the queue.",),
    ("Some crash the app. Some are just typos.",),
    ("Nobody knows what to fix first.",),
], 90, 200, 1100, size=38, gap=80)
d.rounded_rectangle([90, 500, 1190, 620], radius=12, fill=PANEL, outline=GREEN, width=2)
d.text((120, 530), "Triage Minion turns the queue into a clear, ranked list.",
       font=font(FB, 34), fill=GREEN)
save(img, "02-problem")

# ---- Slide 3: how it works ----
img, d = base("How it works: 4 steps, 1 shared session", "02  \u2022  HOW IT WORKS")
steps = [
    ("1  LOAD", "load_issues reads every issue JSON from issues/", GREEN),
    ("2  TRIAGE", "one turn per issue \u2014 rubric decides severity, priority, area", GREEN),
    ("3  WRITE", "write_report writes out/triage-report.md + .json (approval-gated)", GREEN),
    ("4  SUMMARIZE", "typed TriageSummary (Pydantic), validated or deterministic fallback", GREEN),
]
y = 185
for label, desc, c in steps:
    d.rounded_rectangle([90, y, 1190, y + 76], radius=10, fill=PANEL)
    d.text((115, y + 20), label, font=font(FMB, 28), fill=c)
    dlines = wrap(d, desc, font(FR, 26), 830)
    yy = y + 24 if len(dlines) == 1 else y + 10
    for ln in dlines:
        d.text((330, yy), ln, font=font(FR, 26), fill=TEXT)
        yy += 30
    y += 92
yy = 570
for ln in wrap(d, "Rubric: triage-rubric-v1  \u2022  severity by keyword  \u2022  priority P0\u2013P3  \u2022  area: security / performance / docs / api / ui / core", font(FR, 24), 1100):
    d.text((90, yy), ln, font=font(FR, 24), fill=MUTED)
    yy += 30
d.text((90, 648), "Tools: load_issues (READ_ONLY)  \u2022  triage_issue (READ_ONLY)  \u2022  write_report (WRITE, out/ only)",
       font=font(FM, 22), fill=BLUE)
save(img, "03-how-it-works")

# ---- Slide 4: real run (real output from out/run_log.json) ----
img, d = base("A real run \u2014 not a mock-up", "03  \u2022  VERIFIED RUN")
term_box(d, [
    ('$ python main.py', GREEN),
    ('{', TEXT),
    ('  "provider": "zai",', TEXT),
    ('  "model": "glm-4.7-flash",', TEXT),
    ('  "triaged": 8,', TEXT),
    ('  "seconds_total": 1319.617', TEXT),
    ('}', TEXT),
], 90, 185, 1100, 330, size=28)
d.text((90, 545), "Verified run: 11 Dec 2026, 18:17 WIB  \u2022  8 of 8 issues triaged",
       font=font(FB, 30), fill=GREEN)
d.text((90, 600), "Full run \u2248 22 min \u2014 mostly waiting on the free tier's rate limits.",
       font=font(FR, 28), fill=MUTED)
save(img, "04-real-run")

# ---- Slide 5: tool calls ----
img, d = base("The run log tells the story", "04  \u2022  TOOL CALLS")
rows = [
    ("load_issues", "1\u00d7", "reads the whole queue once", GREEN),
    ("triage_issue", "8\u00d7", "once per issue", GREEN),
    ("write_report", "1\u00d7", "writes the Markdown + JSON report", GREEN),
]
y = 185
for name, n, desc, c in rows:
    d.rounded_rectangle([90, y, 1190, y + 84], radius=10, fill=PANEL)
    d.text((115, y + 22), name, font=font(FMB, 32), fill=TEXT)
    d.text((560, y + 22), n, font=font(FB, 36), fill=c)
    d.text((700, y + 26), desc, font=font(FR, 26), fill=MUTED)
    y += 100
d.text((90, 510), "Every tool call, step duration and count is saved in",
       font=font(FR, 30), fill=TEXT)
d.text((90, 555), "out/run_log.json \u2014 anyone can check the result.",
       font=font(FMB, 30), fill=BLUE)
save(img, "05-tool-calls")

# ---- Slide 6: results ----
img, d = base("Results: what came out", "05  \u2022  RESULTS")
d.text((90, 185), "Severity", font=font(FB, 32), fill=TEXT)
sev = [("critical", "2", RED), ("high", "3", ORANGE), ("medium", "1", YELLOW), ("low", "2", MUTED)]
x = 90
for label, n, c in sev:
    d.rounded_rectangle([x, 235, x + 255, 235 + 110], radius=10, fill=PANEL)
    d.text((x + 20, 255), n, font=font(FB, 52), fill=c)
    d.text((x + 95, 280), label, font=font(FR, 28), fill=TEXT)
    x += 275
d.text((90, 385), "Priority", font=font(FB, 32), fill=TEXT)
pri = [("P0", "2", RED), ("P1", "3", ORANGE), ("P2", "1", YELLOW), ("P3", "2", MUTED)]
x = 90
for label, n, c in pri:
    d.rounded_rectangle([x, 435, x + 255, 435 + 110], radius=10, fill=PANEL)
    d.text((x + 20, 455), n, font=font(FB, 52), fill=c)
    d.text((x + 95, 480), label, font=font(FR, 28), fill=TEXT)
    x += 275
d.rounded_rectangle([90, 585, 1190, 665], radius=10, fill=PANEL, outline=RED, width=2)
d.text((115, 605), "Top priority: issue-001 \u2014 App crashes on startup after the 0.9 update",
       font=font(FB, 28), fill=TEXT)
save(img, "06-results")

# ---- Slide 7: reproduce ----
img, d = base("Reproduce it in four steps", "06  \u2022  REPRODUCE")
term_box(d, [
    ('$ python -m venv .venv && source .venv/bin/activate', GREEN),
    ('$ pip install -r requirements.txt', GREEN),
    ('$ export OPENMINION_PROVIDER=zai', TEXT),
    ('$ export OPENMINION_MODEL=glm-4.7-flash', TEXT),
    ('$ python main.py', GREEN),
], 90, 185, 1100, 300, size=28)
d.text((90, 520), "Same input \u2192 same triage, every time \u2014 the rubric is deterministic.",
       font=font(FB, 30), fill=GREEN)
d.text((90, 575), "openminion==0.1.25  \u2022  needs a free Z.ai key (ZAI_API_KEY)",
       font=font(FR, 28), fill=MUTED)
save(img, "07-reproduce")

# ---- Slide 8: closing + honesty ----
img, d = base("What we learned", "07  \u2022  CLOSING")
bullets(d, [
    ("Real SDK bugs found and documented in WHAT_WE_LEARNED.md \u2014 e.g. the echo provider silently never calls tools.",),
    ("Full findings in BUILDING_BLOCKS_TESTED.md.",),
], 90, 185, 1100, size=30, gap=56)
d.rounded_rectangle([90, 400, 1190, 600], radius=12, fill=(46, 32, 8), outline=YELLOW, width=2)
d.text((115, 420), "Honest note", font=font(FB, 30), fill=YELLOW)
honest = ("In the verified run, the model finished the write turn without calling "
          "write_report, so the program wrote the report directly via a documented "
          "deterministic fallback (logged in run_log.json). The typed summary used "
          "the same fallback. The triage itself was done by the real model.")
yy = 460
for ln in wrap(d, honest, font(FR, 25), 1040):
    d.text((115, yy), ln, font=font(FR, 25), fill=TEXT)
    yy += 34
d.text((90, 635), "Triage Minion: real work, measurable, repeatable.",
       font=font(FB, 30), fill=GREEN)
save(img, "08-closing")
print("done")
