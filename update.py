"""Genera dark_mode.svg y light_mode.svg con config.json, el ASCII y tus stats.

Solo usa la libreria estandar. Variables de entorno:
  ACCESS_TOKEN  (opcional) token personal: incluye tambien repos privados
  GITHUB_TOKEN  token normal de Actions: solo repos publicos
"""
import json
import os
import urllib.request
from datetime import date
from html import escape
from pathlib import Path

ROOT = Path(__file__).parent
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
PRIVATE = bool(os.environ.get("ACCESS_TOKEN"))
TOKEN = os.environ.get("ACCESS_TOKEN") or os.environ["GITHUB_TOKEN"]
PRIVACY = "" if PRIVATE else ", privacy: PUBLIC"

COLS = 61          # ancho en caracteres de la columna derecha
CHAR = 8.8         # ancho de cada caracter en px
ART_CHAR = 4.0     # ancho y alto de cada caracter del retrato: juntos conservan
ART_LINE = 7.5     # la proporcion de la foto original
THEMES = {
    "dark": dict(bg="#161b22", text="#c9d1d9", key="#ffa657", value="#a5d6ff",
                 dots="#616e7f", add="#3fb950", rem="#f85149"),
    "light": dict(bg="#f6f8fa", text="#24292f", key="#953800", value="#0a3069",
                  dots="#8c959f", add="#1a7f37", rem="#cf222e"),
}


def gql(query, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": query, "variables": variables}).encode(),
        {"Authorization": f"Bearer {TOKEN}"})
    with urllib.request.urlopen(req, timeout=60) as res:
        body = json.load(res)
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]


def get_stats():
    user = gql("""query($u: String!) { user(login: $u) {
        id createdAt followers { totalCount }
        repositoriesContributedTo(contributionTypes: [COMMIT]%s) { totalCount }
    } }""" % PRIVACY, u=CFG["username"])["user"]

    repos, cursor = [], None
    while True:
        page = gql("""query($u: String!, $c: String) { user(login: $u) {
            repositories(first: 100, after: $c, ownerAffiliations: OWNER%s) {
                nodes { name isFork stargazerCount }
                pageInfo { hasNextPage endCursor }
        } } }""" % PRIVACY, u=CFG["username"], c=cursor)["user"]["repositories"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]

    commits = added = removed = 0
    for repo in repos:
        cursor = None
        while not repo["isFork"]:
            ref = gql("""query($o: String!, $n: String!, $id: ID!, $c: String) {
                repository(owner: $o, name: $n) { defaultBranchRef { target { ... on Commit {
                    history(first: 100, after: $c, author: {id: $id}) {
                        nodes { additions deletions }
                        pageInfo { hasNextPage endCursor }
                } } } } } }""", o=CFG["username"], n=repo["name"], id=user["id"],
                c=cursor)["repository"]["defaultBranchRef"]
            if not ref:  # repo vacio
                break
            history = ref["target"]["history"]
            commits += len(history["nodes"])
            added += sum(c["additions"] for c in history["nodes"])
            removed += sum(c["deletions"] for c in history["nodes"])
            if not history["pageInfo"]["hasNextPage"]:
                break
            cursor = history["pageInfo"]["endCursor"]

    return dict(created=user["createdAt"][:10], repos=len(repos),
                contributed=user["repositoriesContributedTo"]["totalCount"],
                stars=sum(r["stargazerCount"] for r in repos),
                followers=user["followers"]["totalCount"],
                commits=commits, added=added, removed=removed)


def uptime(since, today=None):
    today = today or date.today()
    months = (today.year - since.year) * 12 + today.month - since.month
    if today.day < since.day:
        months -= 1
    year, month = divmod(since.year * 12 + since.month - 1 + months, 12)
    first = date(year, month + 1, 1)
    next_first = date(year + (month == 11), (month + 1) % 12 + 1, 1)
    anchor = first.replace(day=min(since.day, (next_first - first).days))
    parts = (months // 12, "year"), (months % 12, "month"), ((today - anchor).days, "day")
    return ", ".join(f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in parts)


# Una fila es una lista de (texto, color)
def field(key, value, width=COLS, bullet=True):
    parts = [(". ", "dots")] if bullet else []
    used = (2 if bullet else 0) + len(key) + 1 + len(value)
    gap = width - used
    if gap < 2:
        raise ValueError(f"'{key}: {value}' es muy largo: caracteres de mas: {2 - gap}")
    return parts + [(key, "key"), (":", "text"), (" " + "." * (gap - 2) + " ", "dots"), (value, "value")]


def heading(text):
    return [(f"{text} " + "-" * (COLS - len(text) - 1), "text")]


def build_rows(s):
    since = date.fromisoformat(CFG["uptime_since"] or s["created"])
    rows = [heading(CFG["title"])]
    for item in CFG["info"]:
        if not item:
            rows.append([])
        elif item[0] == "#":
            rows.append(heading("- " + item[1]))
        else:
            rows.append(field(item[0], item[1].replace("{uptime}", uptime(since))))

    def pair(left, right):
        return field(*left, width=35) + [(" | ", "text")] + field(*right, width=COLS - 38, bullet=False)

    rows += [[], heading("- GitHub Stats"),
             pair(("Repos", f"{s['repos']:,} {{Contributed: {s['contributed']:,}}}"), ("Stars", f"{s['stars']:,}")),
             pair(("Commits", f"{s['commits']:,}"), ("Followers", f"{s['followers']:,}"))]
    add, rem = f"{s['added']:,}++", f"{s['removed']:,}--"
    tail = f" ( {add}, {rem} )"
    rows.append(field("Lines of Code", f"{s['added'] - s['removed']:,}", width=COLS - len(tail))
                + [(" ( ", "text"), (add, "add"), (", ", "text"), (rem, "rem"), (" )", "text")])
    return rows


def render(mode, rows):
    art = (ROOT / f"ascii_{mode}.txt").read_text(encoding="utf-8").splitlines()
    colors = THEMES[mode]
    height = 540
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="985" height="{height}" viewBox="0 0 985 {height}">',
           "<style>text{font-family:Consolas,Menlo,'DejaVu Sans Mono',monospace;white-space:pre}"
           + "".join(f".{k}{{fill:{v}}}" for k, v in colors.items() if k != "bg") + "</style>",
           f'<rect width="985" height="{height}" rx="15" fill="{colors["bg"]}"/>']
    # textLength fija el ancho: se ve igual aunque el visitante no tenga Consolas
    art_top = (height - len(art) * ART_LINE) / 2 + 6
    for i, line in enumerate(art):
        body = line.rstrip()
        lead = len(body) - len(body.lstrip())
        body = body.strip()
        if body:
            out.append(f'<text class="text" font-size="7.3" x="{15 + lead * ART_CHAR:.1f}" y="{art_top + i * ART_LINE:.1f}" '
                       f'textLength="{len(body) * ART_CHAR:.1f}">{escape(body)}</text>')
    top = (height - (len(rows) - 1) * 21.5) / 2 + 5
    for i, row in enumerate(rows):
        if row:
            length = sum(len(t) for t, _ in row) * CHAR
            spans = "".join(f'<tspan class="{c}">{escape(t)}</tspan>' for t, c in row)
            out.append(f'<text xml:space="preserve" font-size="16" x="430" y="{top + i * 21.5:.1f}" '
                       f'textLength="{length:.1f}">{spans}</text>')
    (ROOT / f"{mode}_mode.svg").write_text("\n".join(out + ["</svg>"]) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    stats = get_stats()
    print(stats)
    layout = build_rows(stats)
    for theme in THEMES:
        render(theme, layout)
