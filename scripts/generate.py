#!/usr/bin/env python3
"""Render the profile card (dark_mode.svg, light_mode.svg).

The card is an editor window: the avatar as coloured ASCII art on the left and
a small QML file about me on the right, with live GitHub numbers filled in.

Live numbers come from the GitHub GraphQL API. Set GITHUB_TOKEN (or GH_TOKEN);
locally `GITHUB_TOKEN=$(gh auth token) python3 scripts/generate.py` works.
Standard library only, so the daily workflow needs no extra packages.
"""
import json
import os
import re
import urllib.request
from datetime import date, datetime, timezone
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGIN = "cucu0628"

# ── Edit the card here ───────────────────────────────────────────────────────
# Plain QML-ish text; {placeholders} are filled in with live data.
SOURCE = """\
// {login}.qml · last build {today}
import Fedora.Hyprland

Developer {{
    id: asked
    os: "Fedora Linux"
    wm: "Hyprland"
    shell: VellumShell {{ author: asked }}
    editor: "VS Code"
    onGitHubFor: "{uptime}"

    languages {{
        code: ["QML", "C++", "TypeScript", "Python", "Dart"]
        spoken: ["Hungarian", "English"]
    }}
    hobbies: ["desktop shells", "ricing", "roguelites"]

    projects: [
        Project {{ name: "Vellum Shell"; is: "desktop shell" }},
        Project {{ name: "Hibiki"; is: "Qt 6 music player" }},
        Project {{ name: "Slopfall"; is: "browser roguelite" }}
    ]

    stats {{
        repos: {repos}; stars: {stars}; followers: {followers}
        commits: {commits}; contributions{year}: {contrib}
    }}
}}"""

THEMES = {
    "dark": {
        "bg": "#14121b", "bar": "#1b1824", "border": "#2e2a3d", "accent": "#c2c1ff",
        "text": "#d6d3e4", "gutter": "#4a4560", "comment": "#6c6787", "keyword": "#cba6f7",
        "type": "#89b4fa", "prop": "#f5c2e7", "string": "#a6e3a1", "number": "#fab387",
    },
    "light": {
        "bg": "#fbfaff", "bar": "#f1eff8", "border": "#dcd8ea", "accent": "#5b55d6",
        "text": "#2b2838", "gutter": "#b7b2cc", "comment": "#8a85a3", "keyword": "#8839ef",
        "type": "#1e66f5", "prop": "#b4237d", "string": "#357a1f", "number": "#c4500b",
    },
}

# ── Data ────────────────────────────────────────────────────────────────────

def graphql(query, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "profile-card"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.load(resp)
    if "errors" in body:
        raise RuntimeError(body["errors"])
    return body["data"]


def fetch_stats(token):
    base = graphql(f"""{{ user(login: "{LOGIN}") {{
        createdAt
        followers {{ totalCount }}
        repositories(ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false, first: 100) {{
          totalCount nodes {{ stargazerCount }} }}
    }} }}""", token)["user"]

    created = datetime.fromisoformat(base["createdAt"].replace("Z", "+00:00"))
    now = datetime.now(timezone.utc)
    parts = []
    for y in range(created.year, now.year + 1):
        start = max(created, datetime(y, 1, 1, tzinfo=timezone.utc))
        end = min(now, datetime(y, 12, 31, 23, 59, 59, tzinfo=timezone.utc))
        parts.append(
            f'y{y}: contributionsCollection(from: "{start.isoformat()}", to: "{end.isoformat()}") '
            "{ totalCommitContributions contributionCalendar { totalContributions } }"
        )
    contrib = graphql(f'{{ user(login: "{LOGIN}") {{ {" ".join(parts)} }} }}', token)["user"]

    return {
        "created": created.date(),
        "repos": base["repositories"]["totalCount"],
        "stars": sum(n["stargazerCount"] for n in base["repositories"]["nodes"]),
        "followers": base["followers"]["totalCount"],
        "commits": sum(c["totalCommitContributions"] for c in contrib.values()),
        "contrib": contrib[f"y{now.year}"]["contributionCalendar"]["totalContributions"],
        "year": now.year,
    }


def uptime(start, today):
    y, m, d = today.year - start.year, today.month - start.month, today.day - start.day
    if d < 0:
        m -= 1
        d += date.fromordinal(date(today.year, today.month, 1).toordinal() - 1).day
    if m < 0:
        y -= 1
        m += 12
    return f"{y}y {m}m {d}d"

# ── Rendering ───────────────────────────────────────────────────────────────

NBSP = "\u00a0"  # spaces that no SVG renderer collapses or trims

TOKEN = re.compile(r"""
    (?P<comment>//.*)
  | (?P<string>"[^"]*")
  | (?P<keyword>\b(?:import|id)\b)
  | (?P<type>\b[A-Z][\w.]*\b)
  | (?P<prop>\b[a-z]\w*(?=\s*[:{]))
  | (?P<number>\b\d[\d,]*\b)
""", re.X)


def esc(s):
    return escape(s).replace(" ", NBSP)


def highlight(line):
    out, pos = [], 0
    for m in TOKEN.finditer(line):
        out.append(esc(line[pos:m.start()]))
        out.append(f'<tspan class="{m.lastgroup}">{esc(m.group())}</tspan>')
        pos = m.end()
    out.append(esc(line[pos:]))
    return "".join(out)


def art_lines(art, mode):
    idx = 1 if mode == "dark" else 2
    out = []
    for row in art["cells"]:
        while row and row[-1][0] == " ":
            row = row[:-1]
        runs, cur_color, buf = [], None, ""
        for cell in row:
            ch, color = cell[0], cell[idx]
            if ch == " ":
                color = cur_color  # spaces join whatever run they sit in
            if color != cur_color and buf:
                runs.append((cur_color, buf))
                buf = ""
            cur_color = color
            buf += ch
        if buf:
            runs.append((cur_color, buf))
        out.append("".join(
            esc(text) if color is None else f'<tspan fill="{color}">{esc(text)}</tspan>'
            for color, text in runs
        ))
    return out


def quantize(art):
    def q(hexcol):
        if hexcol is None:
            return None
        r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
        return "#%02x%02x%02x" % tuple(min(255, round(c / 24) * 24) for c in (r, g, b))
    for row in art["cells"]:
        for cell in row:
            cell[1], cell[2] = q(cell[1]), q(cell[2])
    return art


def render(mode, code, art):
    c = THEMES[mode]
    art_rows = art_lines(art, mode)

    code_size, code_step, cw = 14, 19, 14 * 0.6
    art_size, art_step = 6.4, 7.68
    bar_h, pad = 40, 26
    art_w = art["cols"] * art_size * 0.6
    split = pad + art_w + pad
    gutter_x = split + 14
    code_x = gutter_x + 5 * cw
    longest = max(len(line) for line in code)
    width = round(code_x + longest * cw + pad)
    body_h = max(len(code) * code_step, len(art_rows) * art_step) + 2 * pad
    height = round(bar_h + body_h)
    code_y = bar_h + (body_h - len(code) * code_step) / 2 + code_size * 0.8
    art_y = bar_h + (body_h - len(art_rows) * art_step) / 2 + art_size * 0.8

    art_svg = "\n".join(
        f'<tspan x="{pad}" y="{art_y + i * art_step:.1f}">{row}</tspan>' for i, row in enumerate(art_rows)
    )
    gutter_svg = "".join(  # no whitespace between chunks: it would shift end-anchored numbers
        f'<tspan x="{gutter_x + 3 * cw:.1f}" y="{code_y + i * code_step:.1f}">{i + 1}</tspan>'
        for i in range(len(code))
    )
    code_svg = "\n".join(
        f'<tspan x="{code_x:.1f}" y="{code_y + i * code_step:.1f}">{highlight(line)}</tspan>'
        for i, line in enumerate(code)
    )
    tab_label = f"{LOGIN}.qml"
    tab_text_x = split + 36
    tab_w = 36 + len(tab_label) * 13 * 0.62 + 20  # roomy for any monospace font
    mid = bar_h / 2
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" font-family="ConsolasFallback,Consolas,'DejaVu Sans Mono','Noto Sans Mono',Menlo,monospace" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<title>{LOGIN}.qml — profile card</title>
<style>
text {{ fill: {c['text']}; }}
.comment {{ fill: {c['comment']}; font-style: italic; }}
.keyword {{ fill: {c['keyword']}; }}
.type {{ fill: {c['type']}; }}
.prop {{ fill: {c['prop']}; }}
.string {{ fill: {c['string']}; }}
.number {{ fill: {c['number']}; }}
</style>
<clipPath id="card"><rect width="{width}" height="{height}" rx="14"/></clipPath>
<g clip-path="url(#card)">
<rect width="{width}" height="{height}" fill="{c['bg']}"/>
<rect width="{width}" height="{bar_h}" fill="{c['bar']}"/>
<rect x="{split:.1f}" y="0" width="{tab_w:.0f}" height="{bar_h}" fill="{c['bg']}"/>
<rect x="{split:.1f}" y="0" width="{tab_w:.0f}" height="2" fill="{c['accent']}"/>
<line x1="{split:.1f}" y1="0" x2="{split:.1f}" y2="{bar_h}" stroke="{c['border']}"/>
<line x1="{split + tab_w:.1f}" y1="0" x2="{split + tab_w:.1f}" y2="{bar_h}" stroke="{c['border']}"/>
<line x1="0" y1="{bar_h - .5}" x2="{split:.1f}" y2="{bar_h - .5}" stroke="{c['border']}"/>
<line x1="{split + tab_w:.1f}" y1="{bar_h - .5}" x2="{width}" y2="{bar_h - .5}" stroke="{c['border']}"/>
<line x1="{split:.1f}" y1="{bar_h}" x2="{split:.1f}" y2="{height}" stroke="{c['border']}"/>
</g>
<rect x=".5" y=".5" width="{width - 1}" height="{height - 1}" rx="14" fill="none" stroke="{c['border']}"/>
<rect x="{split + 18:.1f}" y="{mid - 3.5:.1f}" width="7" height="7" rx="1" fill="{c['accent']}" transform="rotate(45 {split + 21.5:.1f} {mid:.1f})"/>
<text font-size="12px" x="{pad}" y="{mid + 4:.1f}" fill="{c['comment']}">avatar.png</text>
<text font-size="13px" x="{tab_text_x:.1f}" y="{mid + 4.5:.1f}">{tab_label}</text>
<text font-size="12px" x="{width - pad}" y="{mid + 4:.1f}" text-anchor="end" fill="{c['comment']}">QML · UTF-8</text>
<text font-size="{art_size}px" xml:space="preserve">
{art_svg}
</text>
<text font-size="{code_size}px" text-anchor="end" fill="{c['gutter']}">{gutter_svg}</text>
<text font-size="{code_size}px" xml:space="preserve">
{code_svg}
</text>
</svg>
'''


def main():
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise SystemExit("Set GITHUB_TOKEN (e.g. GITHUB_TOKEN=$(gh auth token)).")
    s = fetch_stats(token)
    code = SOURCE.format(
        login=LOGIN, today=date.today().isoformat(), uptime=uptime(s["created"], date.today()),
        repos=s["repos"], stars=s["stars"], followers=s["followers"],
        commits=s["commits"], contrib=s["contrib"], year=s["year"],
    ).splitlines()
    art = quantize(json.loads((ROOT / "assets" / "ascii-art.json").read_text()))
    for mode in THEMES:
        (ROOT / f"{mode}_mode.svg").write_text(render(mode, code, art))
    print(json.dumps(s, default=str))


if __name__ == "__main__":
    main()
