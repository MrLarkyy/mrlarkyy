#!/usr/bin/env python3
"""Builds the Readmint designs, the render manifest and README.md of this profile.

Edit source/content.json, then run:  python3 readmint/designs/stavebnice/build.py
and commit what changed; the workflow renders the pictures. Standard library only.

Every section is drawn twice: 840 px wide, and 320 px wide for phones (<name>-m).
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
load = lambda n: json.load(open(os.path.join(HERE, "source", n), encoding="utf-8"))
C, ICONS, LOGOS = load("content.json"), load("icons.json"), load("logos.json")

SCHEMA = "https://raw.githubusercontent.com/MrLarkyy/Readmint/main/packages/format/schema/"
W, WM = 840, 320          # section widths: desktop, phone
PHONE = "(max-width: 500px)"
PICTURES = {"MrBeast Gaming": "mrbeast-gaming", "Diamondxr": "diamondxr", "SpeedSilver": "speedsilver"}
WORDMARKS = {"we.builders", "Partners"}   # the logo already spells the name
LANGUAGES = {"Kotlin": "kotlin", "Java": "openjdk", "TypeScript": "typescript", "JavaScript": "javascript",
             "Python": "python", "HTML": "html5", "CSS": "css3", "Shell": "gnubash"}
PALETTE = {"light": {"fg": "#1f2328", "mut": "#59636e", "line": "#e1e5ea"},
           "dark": {"fg": "#f0f6fc", "mut": "#9198a1", "line": "#2a313c"}}
FG, MUT, LINE = "{{ palette.fg }}", "{{ palette.mut }}", "{{ palette.line }}"
STAR = ("M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.75.75 0 0 1-1.088.791L8 "
        "12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z")

# ---------------------------------------------------------------- vectors

ARGS = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4, "q": 4, "t": 2, "a": 7, "z": 0}
NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def scaled(d, s, dx=0.0, dy=0.0):
    """Path data moved by (dx, dy), then scaled by s."""
    out, i, n, first = [], 0, len(d), True
    f = lambda v: ("%.3f" % v).rstrip("0").rstrip(".") or "0"

    def skip():
        nonlocal i
        while i < n and d[i] in " ,\t\n\r":
            i += 1

    def number():
        nonlocal i
        skip()
        m = NUM.match(d, i)
        i = m.end()
        return float(m.group())

    def flag():      # arc flags may be written without separators
        nonlocal i
        skip()
        i += 1
        return d[i - 1]

    cmd = None
    while True:
        skip()
        if i >= n:
            break
        if d[i].isalpha():
            cmd = d[i]
            i += 1
            if cmd in "zZ":
                out.append("Z")
                continue
        k, ab = cmd.lower(), cmd.isupper()
        if k == "a":
            rx, ry, rot, l, sw, x, y = number(), number(), number(), flag(), flag(), number(), number()
            ox, oy = (dx, dy) if ab else (0, 0)
            out.append(f"{cmd}{f(rx * s)} {f(ry * s)} {f(rot)} {l} {sw} {f((x + ox) * s)} {f((y + oy) * s)}")
        else:
            v = [number() for _ in range(ARGS[k])]
            if ab or first:
                v = [(x + (dy if (k == "v" or (k != "h" and j % 2)) else dx)) * s for j, x in enumerate(v)]
            else:
                v = [x * s for x in v]
            out.append(cmd + " ".join(map(f, v)))
        if k == "m":
            cmd = "L" if ab else "l"   # further pairs after a moveto are linetos
        first = False
    r = "".join(out)
    return r if r[:1] == "M" else "M" + r[1:]


# ---------------------------------------------------------------- layers


def rect(x, y, w, h, fill):
    return {"type": "rect", "x": x, "y": y, "width": w, "height": h, "fill": fill}


def text(x, y, s, size, line, fill=FG, font="regular", width=None, track=0, **kw):
    """Text whose first line box starts at y; line is the line height in px."""
    t = {"type": "text", "x": x, "y": y, "content": s, "font": font, "fontSize": size, "lineHeight": round(line / size, 5), "fill": fill}
    if width:
        t["width"] = width
    if track:
        t["letterSpacing"] = round(track * size, 4)
    t.update(kw)
    return t


def icon(slug, x, y, size, fill=FG):
    if slug in ICONS:
        return {"type": "path", "x": x, "y": y, "d": scaled(ICONS[slug], size / 24), "fill": fill}
    b = round(size * 0.39)      # no mark of its own: one block of the model
    o = (size - b) / 2
    return rect(x + o, y + o, b, b, MUT)


def picture(asset, x, y, size):
    return {"type": "image", "asset": asset, "x": x, "y": y, "width": size, "height": size, "alt": ""}


def logo(name, x, y, h):
    """A client's logo centred in a line of height h; returns its layers and width."""
    if name in PICTURES:
        return [picture(PICTURES[name], x, y + (h - 22) / 2, 22)], 22
    l = LOGOS[name]
    k, top = l["scale"], y + (h - l["height"]) / 2
    return [{"type": "path", "x": x, "y": round(top, 3), "d": scaled(p["d"], k, p["dx"], p["dy"]),
             "fill": '{{ props.theme == "dark" ? "%s" : "%s" }}' % (p["dark"], p["light"])} for p in l["paths"]], l["width"]


def arrow(x, y):
    return {"type": "path", "x": x, "y": y, "d": "M2 9L9 2M3.5 2H9V7.5", "fill": "none", "stroke": FG, "strokeWidth": 1.4}


def heading(s, w, y):
    """Section rule and title; returns the layers and the y below them (the title's own 57 px)."""
    return [rect(0, y, w, 1, FG), text(0, y + 15, s, 22, 28, font="medium", track=-0.02)], y + 43


# ---------------------------------------------------------------- designs

designs = {}
FONTS = {"regular": ("InstrumentSans-Regular.ttf", 400), "medium": ("InstrumentSans-Medium.ttf", 500), "semibold": ("InstrumentSans-SemiBold.ttf", 600)}
IMAGES = {"hero-light": "webp", "hero-dark": "webp", "hero-mobile-light": "webp", "hero-mobile-dark": "webp",
          "revivenode": "png", "mrbeast-gaming": "png", "diamondxr": "png", "speedsilver": "png"}


def design(name, title, w, h, layers, description=None, props=None):
    s = json.dumps(layers)
    d = {"$schema": SCHEMA + "design-v0.schema.json", "version": 0, "title": title}
    if description:
        d["description"] = description
    d["canvas"] = {"width": w, "height": round(h)}
    d["assets"] = {"fonts": {k: {"family": "Instrument Sans", "src": "fonts/" + f, "weight": wt, "licence": {"embedding": "allowed", "name": "OFL-1.1"}}
                             for k, (f, wt) in FONTS.items() if f'"{k}"' in s}}
    im = {k: {"src": f"images/{k}.{e}"} for k, e in IMAGES.items() if f'"asset": "{k}"' in s}
    if im:
        d["assets"]["images"] = im
    d["palette"] = PALETTE
    p = {"theme": {"type": "enum", "values": ["light", "dark"], "default": "light"}}
    p.update(props or {})
    d["components"] = {"section": {"props": p, "layers": layers}}
    d["layers"] = [{"type": "component", "ref": "section"}]
    designs[name] = d


def hero(m):
    def model(base, w, h, y=0):
        return [{"type": "image", "asset": f"{base}-{t}", "y": y, "width": w, "height": h, "alt": "", "if": '{{ props.theme == "%s" }}' % t}
                for t in ("light", "dark")]
    if m:
        ih, crop = round(WM * 480 / 840), 46    # the empty band above the model is for the desktop title
        y = 44 + 8 + 48 + 10
        L = [text(0, 0, C["name"], 39, 44, font="medium", track=-0.045),
             text(0, 52, C["role"], 16, 24, MUT, width=WM),
             {"type": "group", "y": y, "width": WM, "height": ih - crop, "clip": True, "children": model("hero-mobile", WM, ih, -crop)}]
        y += ih - crop + 10
        L.append(text(0, y, C["caption"], 13, 19, MUT, width=WM))
        y += 38 + 30
        L.append(text(0, y, " ".join(C["statement"]), 25, 32, font="medium", track=-0.03, width=WM))
        return L, y + 32 * 3 + 4
    L = model("hero", W, 480)
    L += [text(0, 4, C["name"], 68, 68, font="medium", track=-0.045),
          text(0, 86, C["role"], 19, 28, MUT, width=430),
          text(0, 440, C["caption"], 14, 20, MUT, width=290),
          text(0, 524, "\n".join(C["statement"]), 34, 42, font="medium", track=-0.03)]
    return L, 524 + 84


def work(m):
    w = WM if m else W
    L, y = heading("Worked with", w, 48)
    y += 16 if m else 22
    for i, (label, names) in enumerate(C["workedWith"]):
        if i:
            L.append(rect(0, y, w, 1, LINE))
            y += 1
        y += 12
        L.append(text(0, y, label, 14, 20, MUT))
        y += 26
        x, col = 0, 0
        for n in names:
            if m:
                x = 168 * (col % 2)
                if col and col % 2 == 0:
                    y += 36
            else:
                x = 216 * col
            ls, lw = logo(n, x, y, 28)
            L += ls
            if n not in WORDMARKS:
                L.append(text(x + lw + (8 if m else 10), y + 2, n, 14.5 if m else 16, 24, font="medium"))
            col += 1
        y += 28 + (16 if i < len(C["workedWith"]) - 1 else 10)
    return L, y


def partner(m):
    p, w = C["partner"], WM if m else W
    s = 32 if m else 36
    L = [rect(0, 0, w, 1, LINE), rect(0, 80, w, 1, LINE), picture(p["image"], 0, (81 - s) / 2, s),
         text(s + (12 if m else 16), 18, p["title"], 17 if m else 18, 24, font="medium", track=-0.01),
         text(s + (12 if m else 16), 42, p["text"], 14, 20, MUT)]
    if not m:
        L += [text(W - 19 - 200, 30, p["site"], 15, 22, font="medium", width=200, align="end"), arrow(W - 11, 35)]
    return L, 81


def stack(m):
    w, cols = (WM, 2) if m else (W, 4)
    pitch, size, isz, gap = (164, 14.5, 16, 8) if m else (216, 16, 18, 10)
    L, y = heading("Stack", w, 48)
    y += 16 if m else 22
    for i, (label, items) in enumerate(C["stack"]):
        if i:
            L.append(rect(0, y, w, 1, LINE))
            y += 1
        y += 12
        L.append(text(0, y, label, 14, 20, MUT))
        y += 26
        for j, (n, slug) in enumerate(items):
            x, yy = pitch * (j % cols), y + 30 * (j // cols)
            L += [icon(slug, x, yy + (24 - isz) / 2, isz), text(x + isz + gap, yy, n, size, 24)]
        rows = -(-len(items) // cols)
        y += 30 * rows - 6 + 14
    return L, y


def repo(m):
    """One pinned repository, read live from GitHub; slot is its place among the pins, side its column."""
    w = WM if m else 400
    r = "r"
    own = '{{ %s.nameWithOwner == github.login + "/" + %s.name ? "" : (%s.nameWithOwner | truncate((%s.nameWithOwner | length) - (%s.name | length) - 1, "")) + " / " }}' % ((r,) * 5)
    lang = "(r.primaryLanguage.name || \"\")"
    ch = [rect(0, 0, w, 1, LINE),
          {"type": "group", "y": 17, "let": {"own": own, "nx": '{{ own | textWidth("regular", 18, -0.18) }}',
                                             "st": "{{ r.stars | compact }}", "sw": '{{ st | textWidth("regular", 13) }}'},
           "children": [text(0, 0, "{{ own }}", 18, 24, MUT, track=-0.01, **{"if": "{{ own }}"}),
                        text("{{ nx }}", 0, '{{ r.name | truncateWidth(%d - nx, "semibold", 18, -0.18) }}' % (w - 60), 18, 24, font="semibold", track=-0.01),
                        {"type": "group", "if": "{{ r.stars > 0 }}", "children": [
                            {"type": "path", "x": "{{ %d - sw - 17 }}" % w, "y": 6, "d": scaled(STAR, 0.75), "fill": MUT},
                            text("{{ %d - sw }}" % w, 3, "{{ st }}", 13, 18, MUT)]}]},
          text(0, 47, "{{ r.description }}", 15, 22, MUT, width=w, maxLines=2, **{"if": "{{ r.description }}"})]
    known = " || ".join(f'{lang} == "{k}"' for k in LANGUAGES)
    ic = [{**icon(s, 0, 3, 12, MUT), "if": '{{ %s == "%s" }}' % (lang, k)} for k, s in LANGUAGES.items()]
    ic.append({**icon(None, 0, 3, 12), "if": "{{ !(%s) }}" % known})
    ch.append({"type": "group", "y": 97, "if": "{{ r.primaryLanguage.name }}", "children": ic + [text(19, 0, "{{ r.primaryLanguage.name }}", 13, 18, MUT)]})
    L = [{"type": "group", "let": {"r": "{{ (github.pinned || github.repositories)[props.slot] }}"},
          "children": [{"type": "group", "x": 0 if m else "{{ props.side * 20 }}", "if": "{{ r }}", "children": ch}]}]
    return L, 133


def contact_row(m, i):
    """The contact section is cut into one picture per link, so every link can be clicked."""
    c = C["contact"]
    label, shown, _ = c["links"][i]
    if m:
        L, y = [], 0
        if i == 0:
            L = [rect(0, 48, WM, 1, FG), text(0, 66, "\n".join(c["title"]), 26, 33, font="medium", track=-0.03),
                 text(0, 142, " ".join(c["text"]), 15, 23, MUT, width=WM)]
            y = 142 + 46 + 14
        else:
            L.append(rect(0, 0, WM, 1, LINE))
            y = 1
        L += [text(0, y + 11, label, 14.5, 24, MUT), text(76, y + 11, shown, 14.5, 24, font="medium"), arrow(WM - 11, y + 18)]
        return L, y + 46
    x0, top = 456, 48                     # link column; space above the section
    tops = [0] + [top + 21 + 46 + 47 * k for k in range(len(c["links"]))]   # y of each cut
    a = tops[i]
    L = []
    if i == 0:
        L.append(rect(0, top, W, 1, FG))
    else:
        L.append(rect(x0, 0, W - x0, 1, LINE))
    left = [text(0, top + 22 + 42 * k, s, 34, 42, font="medium", track=-0.03) for k, s in enumerate(c["title"])]
    left += [text(0, top + 116 + 22 * k, s, 16, 22, MUT) for k, s in enumerate(c["text"])]
    for t in left:                       # each line belongs to the one cut that holds it whole
        mid = t["y"] + (21 if t["fontSize"] == 34 else 11)
        if a <= mid < tops[i + 1]:
            L.append({**t, "y": t["y"] - a})
    y = top + 21 if i == 0 else 1
    L += [text(x0, y + 11, label, 15, 24, MUT), text(x0 + 100, y + 11, shown, 16, 24, font="medium"), arrow(W - 11, y + 18)]
    return L, tops[i + 1] - a


ALT_MODEL = "The last twelve months of contributions as a model built from blocks: a stack for every day, one block for every thirty contributions."
renders = []


def add(name, title, fn, *a, description=None, props=None, set_props=None, file=None):
    """Both sizes of one section, and its two entries in the manifest."""
    for m in (False, True):
        f = (file or name) + ("-m" if m else "")
        if f not in designs:
            L, h = fn(m, *a)
            w = WM if m else (420 if fn is repo else W)
            design(f, title, w, h, L, description, props)
        e = {"name": name + ("-m" if m else ""), "design": f + ".json"}
        if set_props:
            e["props"] = set_props
        renders.append({**e, "variants": ["dark"]})


names = [n for _, ns in C["workedWith"] for n in ns]
techs = [n for _, it in C["stack"] for n, _ in it]
add("hero", C["name"], hero, description=C["role"] + " " + ALT_MODEL)
add("work", "Worked with", work, description=", ".join(names))
add("partner", C["partner"]["title"], partner, description=C["partner"]["text"])
add("stack", "Stack", stack, description=", ".join(techs))
add("oss", "Open source", lambda m: (lambda r: (r[0], r[1] + 2))(heading("Open source", WM if m else W, 48)))
for k in range(6):
    add(f"repo-{k + 1}", "A pinned repository", repo, file="repo", set_props={"slot": k, "side": k % 2},
        props={"slot": {"type": "number", "default": 0}, "side": {"type": "number", "default": 0}})
for k, (label, shown, _) in enumerate(C["contact"]["links"]):
    add(f"link-{k + 1}", label, contact_row, k, description=shown)

for f in os.listdir(HERE):
    if f.endswith(".json"):
        os.remove(os.path.join(HERE, f))
for n, d in designs.items():
    json.dump(d, open(os.path.join(HERE, n + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump({"$schema": SCHEMA + "renders-v0.schema.json", "renders": renders},
          open(os.path.join(HERE, "renders.json"), "w", encoding="utf-8"), indent=1)

# ---------------------------------------------------------------- README.md


def pic(name, alt, width=None):
    """One section for both themes and both sizes.

    The order matters. For a reader who picked the dark theme by hand GitHub rewrites the media of every dark source
    so that it always applies, width included, and the first one wins: that has to be the desktop picture."""
    alt = alt.replace("&", "&amp;").replace('"', "&quot;")
    w = f' width="{width}"' if width else ""
    p = "readmint/" + name
    return (f'<picture><source media="(min-width: 501px) and (prefers-color-scheme: dark)" srcset="{p}.dark.svg">'
            f'<source media="{PHONE} and (prefers-color-scheme: dark)" srcset="{p}-m.dark.svg" width="100%">'
            f'<source media="{PHONE}" srcset="{p}-m.svg" width="100%">'
            f'<img alt="{alt}" src="{p}.svg"{w} align="top"></picture>')


groups = lambda g: "; ".join(f"{a}: {', '.join(x if isinstance(x, str) else x[0] for x in b)}" for a, b in g)
R = ["<!-- Built by readmint/designs/stavebnice/build.py from source/content.json; edit that file, not this one. -->",
     pic("hero", f'{C["name"]}. {C["role"]} {" ".join(C["statement"])}'),
     pic("work", "Worked with. " + groups(C["workedWith"])),
     f'<a href="{C["partner"]["url"]}">{pic("partner", C["partner"]["title"] + ", " + C["partner"]["text"])}</a>',
     pic("stack", "Stack. " + groups(C["stack"])),
     pic("oss", "Open source"),
     "<p>" + "".join(f'<a href="https://github.com/{r}">{pic(f"repo-{k + 1}", r, "49.6%")}</a>' for k, r in enumerate(C["pinned"])) + "</p>",
     "<p>" + "".join(f'<a href="{u}">{pic(f"link-{k + 1}", (" ".join(C["contact"]["title"]) + " " if k == 0 else "") + l + ": " + s)}</a>'
                     for k, (l, s, u) in enumerate(C["contact"]["links"])) + "</p>"]
open(os.path.join(REPO, "README.md"), "w", encoding="utf-8").write("\n\n".join(R) + "\n")
print(len(designs), "designs,", len(renders), "renders")
