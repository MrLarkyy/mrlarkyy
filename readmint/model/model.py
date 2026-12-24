#!/usr/bin/env python3
"""The contribution year as an animated block model, drawn from the live calendar.

usage: model.py <out dir>            draws everything (about 100 CPU minutes), or stops early when nothing changed
       model.py <out dir> --plan     only prints the scale and the caption values

Reads the calendar of $LOGIN with $GH_TOKEN, or from the JSON file $CALENDAR. Needs a built ./render (see
.github/workflows/model.yml) and Pillow. Writes model.webp, model.dark.webp, their phone sizes (model-m...) and
model.json, whose values the caption shows.
"""
import datetime
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
WEEKS_SHOWN = 53
SCALES = {1: "one", 2: "two", 3: "three", 5: "five", 8: "eight", 10: "ten", 15: "fifteen", 20: "twenty", 25: "twenty-five",
          30: "thirty", 40: "forty", 50: "fifty", 60: "sixty", 80: "eighty", 100: "one hundred", 150: "one hundred and fifty",
          200: "two hundred", 300: "three hundred", 500: "five hundred", 1000: "one thousand"}
W, H = 1260, 720                # the drawn picture, 1.5 px per README px
TOP, BOTTOM = 146, 438          # the band of it (README px) the profile shows, between the title and the caption
PHONE_W = 716

BH, SEAM, PLATE = 0.5, 0.022, 0.16      # block height, gap between stacked blocks, base plate height
SWEEP, GROW, HOLD, SINK, DT = 4.2, 0.9, 10.0, 1.3, 0.08    # animation, seconds
T_BUILT = SWEEP + GROW
T_TOTAL = T_BUILT + HOLD + SINK

ACCENT = (0.98, 0.29, 0.04)     # the longest run of days without a gap
THEMES = {
    "light": dict(page=(1, 1, 1), ground=(0.86, 0.86, 0.86), plate=(0.78, 0.78, 0.77), block=(0.93, 0.925, 0.91),
                  sun=(0.40, 0.52, -0.56), sunr=0.045, sune=(4.1, 3.95, 3.7), skyz=(0.50, 0.54, 0.64), skyh=(0.62, 0.64, 0.69),
                  refl=(0, 0.04, 10), exp=(1.0, 3.0)),
    "dark": dict(page=(13 / 255, 17 / 255, 23 / 255), ground=(0.03, 0.035, 0.045), plate=(0.105, 0.115, 0.135), block=(0.82, 0.82, 0.81),
                 sun=(-0.34, 0.62, 0.70), sunr=0.03, sune=(4.6, 4.4, 4.1), skyz=(0.05, 0.07, 0.12), skyh=(0.03, 0.04, 0.07),
                 refl=(0.13, 0.012, 11), exp=(1.0, 3.0)),
}
CAM = dict(pos=(74.5, 17.4, 62.6), tgt=(30.2, 4.3, 3.5), fov=20.6, ap=0.15, focus=(46, 3, 3.5))


# ---------------------------------------------------------------- data

def calendar():
    if os.environ.get("CALENDAR"):
        d = json.load(open(os.environ["CALENDAR"]))
    else:
        q = ("query($l:String!){user(login:$l){contributionsCollection{contributionCalendar{totalContributions "
             "weeks{contributionDays{date contributionCount}}}}}}")
        r = urllib.request.Request("https://api.github.com/graphql",
                                   json.dumps({"query": q, "variables": {"l": os.environ["LOGIN"]}}).encode(),
                                   {"Authorization": "bearer " + os.environ["GH_TOKEN"], "User-Agent": "profile-model"})
        d = json.load(urllib.request.urlopen(r, timeout=60))
        if d.get("errors"):
            sys.exit("GitHub answered with an error: " + str(d["errors"][0].get("type")))
    c = d["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [[(x["date"], x["contributionCount"]) for x in w["contributionDays"]] for w in c["weeks"]][-WEEKS_SHOWN:]
    if len(weeks) < WEEKS_SHOWN - 1 or not c["totalContributions"]:
        sys.exit("the calendar is empty or incomplete; keeping the last model")
    return c["totalContributions"], weeks


def streak(weeks):
    best, run = [], []
    for d, n in (x for w in weeks for x in w):
        run = run + [d] if n else []
        if len(run) > len(best):
            best = run
    return set(best)


def weekday(date):
    return (datetime.date.fromisoformat(date).weekday() + 1) % 7


def blocks(n, per):
    """Blocks in a day's stack; 0 is a day too small for one, drawn as a thin tile."""
    return int(round(n / per)) if n >= per / 2 else 0


def project(x, y, z):
    """README px of a point of the model."""
    sub = lambda a, b: tuple(p - q for p, q in zip(a, b))
    dot = lambda a, b: sum(p * q for p, q in zip(a, b))
    cross = lambda a, b: (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    norm = lambda a: tuple(p / math.sqrt(dot(a, a)) for p in a)
    fw = norm(sub(CAM["tgt"], CAM["pos"]))
    rt = norm(cross(fw, (0, 1, 0)))
    up = cross(rt, fw)
    q = sub((x, y, z), CAM["pos"])
    d, t = dot(q, fw), math.tan(math.radians(CAM["fov"] / 2))
    return (dot(q, rt) / d / (t * W / H) * 0.5 + 0.5) * 840, (0.5 - dot(q, up) / d / t * 0.5) * 480


def scale(weeks):
    """Contributions per block: the smallest step at which every stack stays below the title."""
    for per in SCALES:
        tops = [project(i + cx, PLATE + BH * blocks(n, per), weekday(d) + cz)[1]
                for i, w in enumerate(weeks) for d, n in w if n for cx in (0, 1) for cz in (0, 1)]
        if min(tops) >= TOP + 6:
            return per
    return max(SCALES)


# ---------------------------------------------------------------- scene

ease_out = lambda p: 1 - (1 - max(0.0, min(1.0, p))) ** 3
ease_in = lambda p: max(0.0, min(1.0, p)) ** 3


def grown(wi, t):
    """Share of its height a stack of week wi shows at time t (None: finished model)."""
    if t is None:
        return 1.0
    if t <= T_BUILT + HOLD:
        return ease_out((t - wi * SWEEP / WEEKS_SHOWN) / GROW)
    return 1 - ease_in((t - T_BUILT - HOLD - (WEEKS_SHOWN - 1 - wi) * (SINK - 0.6) / WEEKS_SHOWN) / 0.6)


def scene(weeks, per, hot, theme, t):
    T, rnd, n = THEMES[theme], random.Random(7), len(weeks)
    g = lambda k, *v: k + " " + " ".join("%g" % x for x in v)
    out = [g("C", *CAM["pos"], *CAM["tgt"], CAM["fov"], CAM["ap"], *CAM["focus"]), g("S", *T["sun"], T["sunr"], *T["sune"]),
           g("K", *T["skyz"], *T["skyh"]), g("G", *T["ground"]), g("Q", *T["page"]), g("R", *T["refl"]), g("E", *T["exp"]), f"N {n} 7"]
    starts, seen = [], set()        # the plate has one segment per month
    for i, w in enumerate(weeks):
        if w[0][0][:7] not in seen:
            seen.add(w[0][0][:7])
            starts.append(i)
    for a, b in zip(starts, starts[1:] + [n]):
        out.append(g("B -1 -1", a + 0.05, 0, -0.4, b - 0.05, PLATE, 7.4, *T["plate"]) + " 0")
    for wi, w in enumerate(weeks):
        share = grown(wi, t)
        for d, v in w:
            if not v:
                continue
            k, di, base = blocks(v, per), weekday(d), ACCENT if d in hot else T["block"]
            pitch, h, count = (BH, BH - SEAM, k) if k else (0.11, 0.11, 1)
            sink = (1 - share) * pitch * count
            half = 0.435 + rnd.uniform(-0.004, 0.004)
            for j in range(count):
                ox, oz, tone = rnd.uniform(-0.007, 0.007), rnd.uniform(-0.007, 0.007), rnd.uniform(-0.02, 0.012)
                y0 = PLATE + j * pitch - sink
                y1 = y0 + h
                if y1 <= PLATE + 0.004:
                    continue
                x, z = wi + 0.5 + ox, di + 0.5 + oz
                out.append(f"B {wi} {di} " + " ".join("%g" % q for q in (x - half, max(y0, PLATE), z - half, x + half, y1, z + half)) +
                           " " + " ".join("%.4f" % max(0.0, min(1.0, c + tone)) for c in base) + (" 1" if d in hot else " 0"))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- pictures

def draw(text, name, tmp, spp):
    from PIL import Image
    s, p = os.path.join(tmp, name + ".txt"), os.path.join(tmp, name + ".ppm")
    open(s, "w").write(text)
    subprocess.run([os.path.join(HERE, "render"), s, p, str(W), str(H), str(spp), str(int(os.environ.get("THREADS", 0)) or os.cpu_count())],
                   check=True, stdout=subprocess.DEVNULL)
    im = Image.open(p).convert("RGB")
    os.remove(p)
    os.remove(s)
    return im


def finish(im, theme):
    """The shown band, with its hard edges on the dark page softened."""
    from PIL import Image, ImageChops
    im = im.crop((0, round(TOP * 1.5), W, round(BOTTOM * 1.5)))
    if theme == "light":
        return im
    page = Image.new("RGB", im.size, (13, 17, 23))
    right = Image.new("L", im.size, 0)      # the floor's shadow runs off the right edge: nothing there gets darker than the page
    for x in range(1212, W):
        right.paste(min(255, round((x - 1212) * 255 / 24)), (x, 0, x + 1, im.height))
    im = Image.composite(ImageChops.lighter(im, page), im, right)
    low, n = Image.new("L", im.size, 0), 66  # the reflections fade out at the bottom
    for y in range(n):
        low.paste(round(255 * ((y + 1) / n) ** 1.3), (0, im.height - n + y, W, im.height - n + y + 1))
    return Image.composite(page, im, low)


def animation(weeks, per, hot, theme, out, quick):
    """One loop from the finished model: hold, sink, empty plate, grow."""
    from PIL import Image
    tmp = os.path.join(out, "tmp")
    os.makedirs(tmp, exist_ok=True)
    dt = 0.4 if quick else DT
    count = lambda span: int(math.ceil(span / dt - 1e-6))
    sink = [T_BUILT + HOLD + dt * k for k in range(1, count(SINK))] + [T_TOTAL]
    grow = [dt * k for k in range(1, count(T_BUILT))]
    frames = [draw(scene(weeks, per, hot, theme, None), theme, tmp, 24 if quick else 160)]
    frames += [draw(scene(weeks, per, hot, theme, t), theme, tmp, 6 if quick else 20) for t in sink + grow]
    frames = [finish(f, theme) for f in frames]
    ms = round(dt * 1000)
    times = [round(HOLD * 1000)] + [ms] * (len(sink) - 1) + [900] + [ms] * len(grow)
    for name, w in (("model", W), ("model-m", PHONE_W)):
        fr = frames if w == W else [f.resize((w, round(f.height * w / W)), Image.LANCZOS) for f in frames]
        fr[0].save(os.path.join(out, name + (".dark" if theme == "dark" else "") + ".webp"), save_all=True, append_images=fr[1:],
                   duration=times, loop=0, quality=86, method=4, minimize_size=True)
    os.rmdir(tmp)


def main():
    out, flags = sys.argv[1], sys.argv[2:]
    os.makedirs(out, exist_ok=True)
    total, weeks = calendar()
    per, hot = scale(weeks), streak(weeks)
    month = lambda d: datetime.date.fromisoformat(d).strftime("%B %Y")
    code = b"".join(open(os.path.join(HERE, f), "rb").read() for f in ("model.py", "render.c"))
    key = hashlib.sha256(json.dumps([total, weeks]).encode() + code).hexdigest()[:16]
    values = {"total": f"{total:,}", "from": month(weeks[0][0][0]), "to": month(weeks[-1][-1][0]), "per": SCALES[per], "key": key}
    print(f"{total} contributions, one block is {per}")
    if "--plan" in flags:
        return print(values, "accent", min(hot, default=""), max(hot, default=""))
    old = os.environ.get("PREVIOUS")
    if old and os.path.exists(old) and json.load(open(old))["model"].get("key") == key:
        return print("nothing changed since the last model")
    for theme in ("light", "dark"):
        animation(weeks, per, hot, theme, out, "--quick" in flags)
        print(theme, "done", flush=True)
    json.dump({"model": values}, open(os.path.join(out, "model.json"), "w"), indent=1)


main()
