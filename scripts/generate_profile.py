#!/usr/bin/env python3
"""Generate the animated SVG cards and the automatic README blocks from live GitHub data.

Standard library only. Only PUBLIC repositories are used, whatever the token can see.
Everything is fetched before anything is written, so a failed request leaves the profile untouched.

    GITHUB_TOKEN=... python3 scripts/generate_profile.py [login]
"""
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import sys
import urllib.request
from html import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
BG, EDGE, TRACK = "#0B1020", "#22304D", "#1A2540"
INK, MUTED, CYAN, VIOLET = "#E6EDF7", "#9FB0CB", "#22D3EE", "#8B5CF6"
SANS = "-apple-system,'Segoe UI',Ubuntu,Helvetica,Arial,sans-serif"
MONO = "ui-monospace,'Cascadia Code','Ubuntu Mono',Menlo,Consolas,monospace"
TYPED = [
    "Full-Stack Developer",
    "Software Development | AI | Automation",
    "Linux | Cyber Security",
    "Building systems. Automating ideas.",
]
INTRO = "Full-stack developer building digital systems under the NEXUS name."
FOCUS = [      # title, detail, 24x24 line icon
    ("Software development", "Desktop, web and server applications", "M8 6L2 12L8 18M16 6L22 12L16 18"),
    ("Artificial intelligence", "AI-assisted development", "M7 7H17V17H7ZM10 7V3M14 7V3M10 21V17M14 21V17M7 10H3M7 14H3M21 10H17M21 14H17"),
    ("Automation", "Scripts and services that run themselves", "M20 12A8 8 0 1 1 17 5.8M17 2V6H13M12 8V12L15 14"),
    ("Operating systems", "Ubuntu and Windows", "M3 4H21V16H3ZM8 20H16M12 16V20"),
    ("Cyber security", "Defensive monitoring and auditing", "M12 2L20 5V11C20 16 17 20 12 22C7 20 4 16 4 11V5ZM8.5 12L11 14.5L15.5 9.5"),
]

QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    contributionsCollection { contributionCalendar { totalContributions
      weeks { contributionDays { date contributionCount } } } }
    repositories(first: 100, after: $after, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false) {
      pageInfo { hasNextPage endCursor }
      nodes { name description url visibility isFork stargazerCount pushedAt
        languages(first: 100, orderBy: {field: SIZE, direction: DESC}) { edges { size node { name } } } }
    }
  }
}"""


# ---------------------------------------------------------------- data
def request(login: str, after: str | None, token: str) -> dict:
    body = json.dumps({"query": QUERY, "variables": {"login": login, "after": after}}).encode()
    req = urllib.request.Request("https://api.github.com/graphql", body, {
        "Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "profile-generator"})
    with urllib.request.urlopen(req, timeout=30) as response:
        reply = json.load(response)
    if reply.get("errors") or not reply.get("data", {}).get("user"):
        raise RuntimeError(f"GitHub API error: {reply.get('errors') or 'user not found'}")
    return reply["data"]["user"]


def fetch(login: str, token: str) -> dict:
    user = request(login, None, token)
    nodes, page = user["repositories"]["nodes"], user["repositories"]["pageInfo"]
    while page["hasNextPage"]:
        more = request(login, page["endCursor"], token)["repositories"]
        nodes, page = nodes + more["nodes"], more["pageInfo"]
    return summarise(login, nodes, user["contributionsCollection"]["contributionCalendar"])


def summarise(login: str, nodes: list[dict], calendar: dict) -> dict:
    repos, totals = [], {}
    for node in nodes:
        if node["visibility"] != "PUBLIC" or node["isFork"] or node["name"].lower() == login.lower():
            continue
        langs = [(e["node"]["name"], e["size"]) for e in node["languages"]["edges"]]
        for name, size in langs:
            totals[name] = totals.get(name, 0) + size
        repos.append({"name": node["name"], "url": node["url"], "description": node["description"] or "",
                      "stars": node["stargazerCount"], "pushed": node["pushedAt"][:10], "languages": [n for n, _ in langs]})
    repos.sort(key=lambda r: r["name"].lower())
    repos.sort(key=lambda r: r["pushed"], reverse=True)
    days = [d for week in calendar["weeks"] for d in week["contributionDays"]]
    weeks = [(w["contributionDays"][0]["date"], sum(d["contributionCount"] for d in w["contributionDays"]))
             for w in calendar["weeks"]]
    return {"login": login, "repos": repos, "languages": sorted(totals.items(), key=lambda x: (-x[1], x[0])),
            "contributions": calendar["totalContributions"], "weeks": weeks[-13:],
            "active_days": sum(d["contributionCount"] > 0 for d in days)}


# ---------------------------------------------------------------- text helpers
def text_width(text: str, size: float) -> float:
    """Estimated width; slightly generous so that text never leaves its card."""
    def unit(c: str) -> float:
        if c in "MW@%": return 0.92
        if c in " .,:;|!'ilIjtf()[]/-": return 0.36
        return 0.72 if c.isupper() else 0.58 if ord(c) < 0x2000 else 1.1
    return sum(map(unit, text)) * size


def fit(text: str, size: float, width: float) -> str:
    if text_width(text, size) <= width:
        return text
    while text and text_width(text + "…", size) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def wrap(text: str, size: float, width: float, limit: int) -> list[str]:
    words, lines = text.split(), []
    while words and len(lines) < limit:
        line = words.pop(0)
        while words and text_width(f"{line} {words[0]}", size) <= width:
            line += " " + words.pop(0)
        if words and len(lines) == limit - 1:
            line = f"{line} {' '.join(words)}"
        lines.append(fit(line, size, width))
    return lines


def nice_date(iso: str) -> str:
    day = dt.date.fromisoformat(iso)
    return f"{day:%b} {day.day}, {day.year}"


def share(size: int, total: int) -> str:
    pct = 100 * size / total
    return "<0.1%" if pct < 0.1 else f"{pct:.1f}%"


# ---------------------------------------------------------------- svg helpers
def svg(width: int, height: int, title: str, body: str, css: str = "") -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
            f'role="img" aria-label="{escape(title)}"><title>{escape(title)}</title>'
            f"<style>text{{font-family:{SANS};fill:{INK}}}.m{{fill:{MUTED}}}.mono{{font-family:{MONO}}}.still{{display:none}}"
            f"{css}@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}.motion{{display:none}}.still{{display:inline}}}}"
            f"</style>{body}</svg>\n")


def card(width: int, height: int, delay: float = 0) -> tuple[str, str]:
    """Card background with a light running along its top edge."""
    css = "@keyframes run{from{transform:translateX(-160px)}to{transform:translateX(%dpx)}}.run{animation:run 5s linear infinite}" % (width + 20)
    body = (f'<defs><linearGradient id="g"><stop stop-color="{CYAN}" stop-opacity="0"/><stop offset=".6" stop-color="{CYAN}"/>'
            f'<stop offset="1" stop-color="{VIOLET}" stop-opacity="0"/></linearGradient>'
            f'<clipPath id="c"><rect width="{width}" height="{height}" rx="14"/></clipPath></defs>'
            f'<rect x=".5" y=".5" width="{width - 1}" height="{height - 1}" rx="14" fill="{BG}" stroke="{EDGE}"/>'
            f'<g clip-path="url(#c)"><rect class="run motion" style="animation-delay:-{delay:g}s" width="160" height="3" fill="url(#g)"/></g>')
    return body, css


# ---------------------------------------------------------------- cards
def header(data: dict) -> str:
    width, height, size = 840, 270, 23
    lines = TYPED + [f"{len(data['repos'])} public repositories | {len(data['languages'])} languages"]
    nodes = [(60, 60), (170, 34), (120, 150), (52, 222), (214, 236), (640, 38), (776, 70), (706, 150), (792, 214), (628, 236)]
    links = [(0, 1), (0, 2), (1, 2), (2, 3), (2, 4), (3, 4), (5, 6), (5, 7), (6, 7), (7, 8), (7, 9), (8, 9)]
    out = [f'<defs><linearGradient id="bg" x2="1" y2="1"><stop stop-color="#070B16"/><stop offset=".6" stop-color="#111A33"/>'
           f'<stop offset="1" stop-color="#25124A"/></linearGradient><linearGradient id="n"><stop stop-color="{CYAN}"/>'
           f'<stop offset="1" stop-color="#B79CFF"/></linearGradient></defs><rect width="{width}" height="{height}" rx="16" fill="url(#bg)"/>']
    for i, (a, b) in enumerate(links):
        (x1, y1), (x2, y2) = nodes[a], nodes[b]
        out.append(f'<path d="M{x1} {y1}L{x2} {y2}" stroke="#33456E"/><circle class="motion" r="2.6" fill="{CYAN}">'
                   f'<animateMotion dur="{3 + i % 4}s" begin="-{i * 0.7:.1f}s" repeatCount="indefinite" path="M{x1} {y1}L{x2} {y2}"/></circle>')
    for i, (x, y) in enumerate(nodes):
        out.append(f'<circle class="pulse" style="animation-delay:-{i * 0.4:.1f}s" cx="{x}" cy="{y}" r="5" fill="{VIOLET if i % 2 else CYAN}"/>')
    out.append(f'<text x="420" y="126" text-anchor="middle" font-size="64" font-weight="800" letter-spacing="2" '
               f'style="fill:url(#n)">{escape(data["login"].upper())}</text>')
    slot, total = 4, 4 * len(lines)
    for i, line in enumerate(lines):
        w = len(line) * size * 0.6
        x = 420 - w / 2
        start, typed, hold, end = (i * slot / total, (i * slot + 1.4) / total, (i * slot + 3.4) / total, (i * slot + 3.9) / total)
        times = f"0;{start:.4f};{typed:.4f};{hold:.4f};{end:.4f};1"
        out.append(f'<g class="motion"><clipPath id="t{i}"><rect x="{x:.1f}" y="154" height="36" width="0"><animate attributeName="width" '
                   f'dur="{total}s" repeatCount="indefinite" keyTimes="{times}" values="0;0;{w:.1f};{w:.1f};0;0"/></rect></clipPath>'
                   f'<text class="mono" clip-path="url(#t{i})" x="{x:.1f}" y="180" font-size="{size}" textLength="{w:.1f}">{escape(line)}</text>'
                   f'<rect y="160" width="3" height="26" fill="{CYAN}" opacity="0"><animate attributeName="x" dur="{total}s" repeatCount="indefinite" '
                   f'keyTimes="{times}" values="{x:.1f};{x:.1f};{x + w + 4:.1f};{x + w + 4:.1f};{x:.1f};{x:.1f}"/><animate attributeName="opacity" '
                   f'calcMode="discrete" dur="{total}s" repeatCount="indefinite" keyTimes="0;{max(start, 0.0001):.4f};{end:.4f}" values="0;1;0"/></rect></g>')
    out.append(f'<text class="still mono" x="420" y="180" text-anchor="middle" font-size="{size}">{escape(TYPED[0])}</text>')
    out.append('<text class="m mono" x="420" y="226" text-anchor="middle" font-size="18" letter-spacing="3">BUILD • AUTOMATE • SECURE</text>')
    return svg(width, height, f"{data['login']}: {TYPED[0]}", "".join(out),
               "@keyframes pulse{50%{opacity:.35}}.pulse{animation:pulse 3s ease-in-out infinite}")


def ticker(data: dict) -> str:
    """Endless running strip with every language and repository."""
    items = [(n, CYAN) for n, _ in data["languages"]] + [(r["name"], VIOLET) for r in data["repos"]]
    size, gap, x, parts = 21, 54, 0.0, []
    for name, colour in items:
        w = len(name) * size * 0.6
        parts.append((x, w, name, colour))
        x += w + gap
    loop = max(x, 1)
    copies = int(840 // loop) + 2
    body = "".join(f'<circle cx="{c * loop + px + 5:.1f}" cy="28" r="5" fill="{colour}"/><text class="mono" x="{c * loop + px + 18:.1f}" y="35" '
                   f'font-size="{size}" textLength="{w:.1f}">{escape(name)}</text>'
                   for c in range(copies) for px, w, name, colour in parts)
    css = f"@keyframes move{{to{{transform:translateX(-{loop:.1f}px)}}}}.move{{animation:move {loop / 55:.0f}s linear infinite}}"
    return svg(840, 56, "Languages and repositories: " + ", ".join(n for n, _ in items),
               f'<defs><clipPath id="c"><rect width="840" height="56" rx="12"/></clipPath></defs><g clip-path="url(#c)">'
               f'<rect width="840" height="56" fill="{BG}"/><g class="move">{body}</g></g>', css)


def panel_height(data: dict) -> int:
    return max(400, 84 + 33 * len(data["languages"]))


def languages(data: dict) -> str:
    height, total = panel_height(data), sum(s for _, s in data["languages"]) or 1
    top = max((s for _, s in data["languages"]), default=1)
    body, css = card(400, height)
    out = [body, '<text x="24" y="40" font-size="19" font-weight="700">Languages</text>',
           '<text class="m" x="376" y="40" text-anchor="end" font-size="14">share of public code</text>']
    for i, (name, size) in enumerate(data["languages"]):
        y, w = 74 + i * 33, max(4, 352 * size / top)
        out.append(f'<text x="24" y="{y}" font-size="15">{escape(fit(name, 15, 260))}</text><text class="m" x="376" y="{y}" text-anchor="end" '
                   f'font-size="15">{escape(share(size, total))}</text><rect x="24" y="{y + 7}" width="352" height="6" rx="3" fill="{TRACK}"/>'
                   f'<rect class="grow" style="animation-delay:{i * 0.12:.2f}s" x="24" y="{y + 7}" width="{w:.1f}" height="6" rx="3" fill="{CYAN}"/>')
        if w > 60:
            out.append(f'<circle class="motion" cy="{y + 10}" r="2.2" fill="#fff"><animate attributeName="cx" values="27;{21 + w:.1f}" dur="3.2s" '
                       f'begin="{1.4 + i * 0.2:.1f}s" repeatCount="indefinite"/><animate attributeName="opacity" values="0;1;0" dur="3.2s" '
                       f'begin="{1.4 + i * 0.2:.1f}s" repeatCount="indefinite"/></circle>')
    if not data["languages"]:
        out.append('<text class="m" x="24" y="80" font-size="15">No code published yet</text>')
    css += "@keyframes grow{from{transform:scaleX(0)}}.grow{transform-box:fill-box;transform-origin:left;animation:grow 1.2s ease-out backwards}"
    return svg(400, height, "Languages: " + ", ".join(f"{n} {share(s, total)}" for n, s in data["languages"]), "".join(out), css)


def activity(data: dict) -> str:
    height = panel_height(data)
    body, css = card(400, height, 2.5)
    out = [body, '<text x="24" y="40" font-size="19" font-weight="700">Activity</text>']
    tiles = [(len(data["repos"]), "public repositories"), (len(data["languages"]), "languages"),
             (data["contributions"], "contributions, last year"), (data["active_days"], "active days, last year")]
    for i, (value, label) in enumerate(tiles):
        x, y = 24 + (i % 2) * 180, 90 + (i // 2) * 72
        out.append(f'<text x="{x}" y="{y}" font-size="32" font-weight="700">{value:,}</text>'
                   f'<text class="m" x="{x}" y="{y + 21}" font-size="14">{label}</text>')
    weeks = data["weeks"]
    peak = max((n for _, n in weeks), default=0) or 1
    top, base = 248, height - 44
    step = 352 / max(len(weeks), 1)
    out.append(f'<text class="m" x="24" y="216" font-size="14">Contributions per week</text>'
               f'<text class="m" x="376" y="216" text-anchor="end" font-size="14">peak {peak if any(n for _, n in weeks) else 0}</text>'
               f'<path d="M24 {base + .5}H376" stroke="{EDGE}"/>')
    for i, (_, n) in enumerate(weeks):
        if n:
            h, w, x = max(4, (base - top) * n / peak), step - 4, 26 + i * step
            r = min(4, h, w / 2)
            out.append(f'<path class="rise" style="animation-delay:{i * 0.05:.2f}s" fill="{CYAN}" d="M{x:.1f} {base}V{base - h + r:.1f}q0 -{r:.1f} {r:.1f} -{r:.1f}'
                       f'h{w - 2 * r:.1f}q{r:.1f} 0 {r:.1f} {r:.1f}V{base}Z"/>')
    if weeks:
        out.append(f'<text class="m" x="24" y="{base + 22}" font-size="14">{nice_date(weeks[0][0])}</text>'
                   f'<text class="m" x="376" y="{base + 22}" text-anchor="end" font-size="14">this week</text>')
    out.append(f'<rect class="scan motion" x="24" y="{top - 6}" width="2" height="{base - top + 6}" fill="{VIOLET}"/>')
    css += ("@keyframes rise{from{transform:scaleY(0)}}.rise{transform-box:fill-box;transform-origin:bottom;animation:rise .9s ease-out backwards}"
            "@keyframes scan{0%{transform:translateX(0);opacity:0}10%,90%{opacity:.8}100%{transform:translateX(350px);opacity:0}}.scan{animation:scan 6s linear infinite}")
    return svg(400, height, "Activity: " + ", ".join(f"{v} {label}" for v, label in tiles), "".join(out), css)


def repository(repo: dict, index: int) -> str:
    body, css = card(400, 176, index * 0.9)
    size = min(20, 20 * 326 / max(text_width(repo["name"], 20), 1))
    size = max(size, 13)
    out = [body, f'<circle class="pulse" cx="29" cy="37" r="5" fill="{CYAN}"/>',
           f'<text x="44" y="43" font-size="{size:.1f}" font-weight="700">{escape(fit(repo["name"], size, 332))}</text>']
    for i, line in enumerate(wrap(repo["description"] or "No description yet", 15, 352, 3)):
        out.append(f'<text class="m" x="24" y="{72 + i * 21}" font-size="15">{escape(line)}</text>')
    updated = f"Updated {nice_date(repo['pushed'])}" + (f"  ★ {repo['stars']}" if repo["stars"] else "")
    out.append(f'<text x="24" y="136" font-size="14">{escape(fit(" · ".join(repo["languages"]) or "No code yet", 14, 352))}</text>'
               f'<text class="m" x="24" y="158" font-size="14">{updated}</text>')
    css += "@keyframes pulse{50%{opacity:.3}}.pulse{animation:pulse 2.4s ease-in-out infinite}"
    return svg(400, 176, f"{repo['name']}: {repo['description']}", "".join(out), css)


def about() -> str:
    """The NEXUS hub: data travels between the centre and its nodes, above the introduction."""
    body, css = card(400, 340, 1.2)
    cx, cy = 200, 118
    out = [body, f'<defs><linearGradient id="n"><stop stop-color="{CYAN}"/><stop offset="1" stop-color="#B79CFF"/></linearGradient></defs>',
           f'<circle class="ring" cx="{cx}" cy="{cy}" r="74" fill="none" stroke="{EDGE}" stroke-width="1.5" stroke-dasharray="3 9"/>',
           f'<circle class="ring back" cx="{cx}" cy="{cy}" r="56" fill="none" stroke="{VIOLET}" stroke-opacity=".6" stroke-width="1.5" stroke-dasharray="60 28"/>']
    for i, (dx, dy) in enumerate([(-140, -52), (140, -52), (-152, 40), (152, 40), (-84, -84), (84, -84)]):
        x, y = cx + dx, cy + dy
        path = f"M{x} {y}L{cx} {cy}" if i % 2 else f"M{cx} {cy}L{x} {y}"
        out.append(f'<path d="{path}" stroke="#33456E"/><circle class="motion" r="3" fill="{CYAN}"><animateMotion dur="{2.4 + i * 0.3:.1f}s" '
                   f'begin="-{i * 0.6:.1f}s" repeatCount="indefinite" path="{path}"/></circle>'
                   f'<circle class="pulse" style="animation-delay:-{i * 0.5:.1f}s" cx="{x}" cy="{y}" r="6" fill="{VIOLET if i % 2 else CYAN}"/>')
    out.append(f'<circle class="wave motion" cx="{cx}" cy="{cy}" r="44" fill="none" stroke="{CYAN}" stroke-width="2"/>'
               f'<circle cx="{cx}" cy="{cy}" r="44" fill="{BG}" stroke="{CYAN}" stroke-width="2"/>'
               f'<text x="{cx}" y="{cy + 7}" text-anchor="middle" font-size="20" font-weight="800" letter-spacing="1" style="fill:url(#n)">NEXUS</text>')
    for i, line in enumerate(["Full-stack developer", "building digital systems", f'under the <tspan font-weight="800" fill="{CYAN}">NEXUS</tspan> name.']):
        out.append(f'<text class="line" style="animation-delay:{0.3 + i * 0.5:.1f}s" x="{cx}" y="{250 + i * 31}" text-anchor="middle" font-size="22">{line}</text>')
    css += ("@keyframes ring{to{transform:rotate(360deg)}}.ring{transform-box:fill-box;transform-origin:center;animation:ring 24s linear infinite}"
            ".back{animation-duration:12s;animation-direction:reverse}@keyframes pulse{50%{opacity:.35}}.pulse{animation:pulse 3s ease-in-out infinite}"
            "@keyframes wave{from{transform:scale(1);opacity:.8}to{transform:scale(1.9);opacity:0}}.wave{transform-box:fill-box;transform-origin:center;animation:wave 3s ease-out infinite}"
            "@keyframes line{from{opacity:0;transform:translateY(12px)}}.line{animation:line .8s ease-out backwards}")
    return svg(400, 340, INTRO, "".join(out), css)


def focus() -> str:
    """Focus areas, highlighted one after another."""
    body, css = card(400, 340, 3.4)
    out = [body, '<text x="24" y="40" font-size="19" font-weight="700">Focus</text>']
    for i, (title, detail, icon) in enumerate(FOCUS):
        y, delay = 56 + i * 54, i * 2
        out.append(f'<g class="lit motion" style="animation-delay:{delay}s"><rect x="14" y="{y}" width="372" height="50" rx="10" fill="{TRACK}"/>'
                   f'<rect x="14" y="{y + 11}" width="3" height="28" rx="1.5" fill="{CYAN}"/></g>'
                   f'<g transform="translate(28 {y + 13})" fill="none" stroke="{CYAN}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="{icon}"/></g>'
                   f'<text x="68" y="{y + 22}" font-size="16" font-weight="600">{escape(title)}</text>'
                   f'<text class="m" x="68" y="{y + 41}" font-size="14">{escape(detail)}</text>')
    css += f"@keyframes lit{{0%,20%,100%{{opacity:0}}3%,17%{{opacity:1}}}}.lit{{opacity:0;animation:lit {2 * len(FOCUS)}s linear infinite}}"
    return svg(400, 340, "Focus: " + "; ".join(f"{t}: {d}" for t, d, _ in FOCUS), "".join(out), css)


def footer() -> str:
    def wave(y: int, amp: int) -> str:
        return f"M0 {y}" + "".join(f"q105 {-amp if i % 2 == 0 else amp} 210 0" for i in range(8)) + "V110H0Z"
    return svg(840, 110, "Build, automate, secure", (
        f'<defs><linearGradient id="g"><stop stop-color="{CYAN}"/><stop offset=".5" stop-color="{VIOLET}"/><stop offset="1" stop-color="{CYAN}"/></linearGradient>'
        '<clipPath id="c"><rect width="840" height="110" rx="16"/></clipPath></defs><g clip-path="url(#c)">'
        f'<path class="w" style="animation-duration:14s" d="{wave(48, 34)}" fill="url(#g)" opacity=".35"/>'
        f'<path class="w" style="animation-duration:9s" d="{wave(66, 26)}" fill="url(#g)" opacity=".45"/>'
        f'<path class="w" style="animation-duration:6s" d="{wave(84, 18)}" fill="url(#g)" opacity=".8"/></g>'),
        "@keyframes w{to{transform:translateX(-420px)}}.w{animation:w 9s linear infinite}")


# ---------------------------------------------------------------- output
def replace_block(readme: str, name: str, content: str) -> str:
    start, end = f"<!-- {name}:START -->", f"<!-- {name}:END -->"
    if readme.count(start) != 1 or readme.count(end) != 1 or readme.index(start) > readme.index(end):
        raise RuntimeError(f"README.md needs exactly one {start} ... {end} pair")
    return readme[:readme.index(start) + len(start)] + "\n" + content + "\n" + readme[readme.index(end):]


def build(data: dict, readme: str) -> tuple[dict[str, str], str]:
    files = {"assets/header.svg": header(data), "assets/ticker.svg": ticker(data), "assets/languages.svg": languages(data),
             "assets/activity.svg": activity(data), "assets/about.svg": about(), "assets/focus.svg": focus(), "assets/footer.svg": footer()}
    cards = []
    for i, repo in enumerate(data["repos"]):
        path = f"assets/repos/{repo['name']}.svg"
        files[path] = repository(repo, i)
        cards.append(f'<a href="{escape(repo["url"])}"><img src="{path}" width="400" alt="{escape(repo["name"])}"></a>')
    langs = escape(", ".join(n for n, _ in data["languages"]))
    readme = replace_block(readme, "STATS", f'<img src="assets/languages.svg" width="400" alt="Languages: {langs}"> '
                                            f'<img src="assets/activity.svg" width="400" alt="Activity">')
    return files, replace_block(readme, "PROJECTS", " ".join(cards))


def write(files: dict[str, str], readme: str, root: pathlib.Path = ROOT) -> None:
    for path, content in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    for old in (root / "assets/repos").glob("*.svg"):      # repositories deleted, renamed or made private
        if f"assets/repos/{old.name}" not in files:
            old.unlink()
    (root / "README.md").write_text(readme, encoding="utf-8")


def main() -> None:
    login = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("GITHUB_REPOSITORY_OWNER", "januarplus62")
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN is not set")
    data = fetch(login, token)
    files, readme = build(data, (ROOT / "README.md").read_text(encoding="utf-8"))
    write(files, readme)
    print(f"{len(data['repos'])} repositories, {len(data['languages'])} languages, {len(files)} images")


if __name__ == "__main__":
    main()
