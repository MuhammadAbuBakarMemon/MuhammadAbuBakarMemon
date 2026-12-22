"""Build two theme variants from GitHub's API, using only Python's standard library."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import escape
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree

ASSETS = Path(__file__).resolve().parents[2] / "assets"
QUERY = """
query Activity($login:String!, $cursor:String, $from:DateTime!, $to:DateTime!) {
  user(login:$login) {
    contributionsCollection(from:$from, to:$to) {
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
    }
    repositories(first:50, after:$cursor, ownerAffiliations:[OWNER],
                 privacy:PUBLIC, isFork:false) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name
        languages(first:100, orderBy:{field:SIZE, direction:DESC}) {
          pageInfo { hasNextPage }
          edges { size node { name } }
        }
      }
    }
  }
}
"""


def fetch():
    now = datetime.now(timezone.utc).replace(microsecond=0)
    first = now.date() - timedelta(days=364)
    variables = {"login": os.environ["GITHUB_REPOSITORY_OWNER"], "cursor": None,
                 "from": f"{first}T00:00:00Z", "to": now.isoformat()}
    repos = {}
    while True:
        req = Request("https://api.github.com/graphql",
                      data=json.dumps({"query": QUERY, "variables": variables}).encode(),
                      headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"],
                               "Content-Type": "application/json"})
        with urlopen(req, timeout=40) as response:
            payload = json.load(response)
        if payload.get("errors"):
            raise RuntimeError(payload["errors"])
        user = payload["data"]["user"]
        page = user["repositories"]
        for repo in page["nodes"]:
            langs = repo["languages"]
            if langs["pageInfo"]["hasNextPage"]:
                raise ValueError("Incomplete language data for " + repo["name"])
            repos[repo["name"]] = {row["node"]["name"]: row["size"] for row in langs["edges"]}
        if not page["pageInfo"]["hasNextPage"]:
            break
        variables["cursor"] = page["pageInfo"]["endCursor"]
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    counts = {date.fromisoformat(day["date"]): day["contributionCount"]
              for week in weeks for day in week["contributionDays"]}
    return now.date(), counts, repos


def streaks(days):
    run = best = 0
    # An unfinished UTC day does not end yesterday's streak.
    for n in (days if days[-1] else days[:-1]):
        run = run + 1 if n else 0
        best = max(run, best)
    return run, best


def text(x, y, value, size, color, weight=500, align="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
            f'font-weight="{weight}" text-anchor="{align}">{escape(str(value))}</text>')


def rect(x, y, w, h, fill, r=3, extra=""):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" '
            f'fill="{fill}"{extra}/>')


def svg(title, h, elements):
    result = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 '
              f'{h}" width="1200" height="{h}" font-family="Segoe UI, Arial, sans-serif">'
              f'<title>{escape(title)}</title>\n' + "\n".join(elements) + "\n</svg>\n")
    ElementTree.fromstring(result)
    return result


def route(cells):
    # Sweep active dates by week, reversing direction to reduce backtracking.
    points = [(29, 61)]
    hits = {}
    for cell in sorted(cells, key=lambda p: (p[0], p[1] if p[0] % 2 else -p[1])):
        x, y = points[-1]
        tx, ty = cell
        while x != tx or y != ty:
            if x != tx:
                x += 21 if x < tx else -21
            else:
                y += 21 if y < ty else -21
            points.append((x, y))
            if (x, y) in cells:
                hits.setdefault((x, y), len(points)-1)
    points += [(1163, points[-1][1]), (1163, 211), (29, 211), (29, 61)]
    return points, hits


def snake(days, start, palette, ink, sub, hot, bg):
    parts = [text(40, 31, "Contribution calendar", 23, ink, 650),
             text(996, 30, "Less", 19, sub, 500, "end"),
             text(1166, 30, "More", 19, sub, 500, "end")]
    for i, color in enumerate(palette):
        parts.append(rect(1010 + i*21, 16, 16, 16, color))
    cells = {}
    peak = max(days)
    for i, count in enumerate(days):
        col, row = divmod(i + (start.weekday()+1) % 7, 7)
        point = (50 + 21*col, 61 + 21*row)
        level = 0 if count == 0 else 1 + min(3, int(3.99 * (count / peak)**0.5))
        parts.append(rect(point[0]-8, point[1]-8, 16, 16, palette[level]))
        if count:
            cells[point] = level
    if cells:
        points, hits = route(cells)
        # The return path runs under the grid. Its length controls the pause.
        distance = [0]
        for (x, y), (a, b) in zip(points, points[1:]):
            distance.append(distance[-1] + abs(x-a) + abs(y-b))
        times = [f"{d/distance[-1]:.6f}" for d in distance]
        seq = ";".join(f"{x} {y}" for x, y in points)
        duration = round(distance[-1] / 174, 2)
        for (x, y), index in hits.items():
            t = distance[index]/distance[-1]
            anim = (f'<animate attributeName="opacity" dur="{duration}s" repeatCount="indefinite" '
                    f'values="0;0;1;1;0;0" keyTimes="0;{t:.6f};{t+.003:.6f};.94;.985;1"/>')
            parts.append(f'<g opacity="0">{rect(x-8,y-8,16,16,palette[0])}{anim}</g>')
        for i in range(7, -1, -1):
            color = hot if i == 0 else ink
            size = 18-i
            body = rect(-size/2, -size/2, size, size, color, 5)
            if not i:
                body += rect(-5,-4,3,4,bg,1)+rect(2,-4,3,4,bg,1)
            parts.append(f'<g transform="translate(-30 -30)" opacity="{1-i*.092:.3f}">{body}'
                         f'<animateTransform attributeName="transform" type="translate" '
                         f'begin="{i*.116:.3f}s" dur="{duration}s" repeatCount="indefinite" '
                         f'values="{seq}" keyTimes="{";".join(times)}"/></g>')
    return svg("Contribution snake over the last 365 days", 224, parts)


def render(end, counts, repos):
    first = end - timedelta(days=364)
    days = [counts[first + timedelta(days=i)] for i in range(365)]
    langs = Counter()
    for data in repos.values():
        langs.update(data)
    if not repos or not sum(langs.values()) or any(type(n) is not int or n < 0 for n in days):
        raise ValueError("Missing or invalid GitHub data")
    current, best = streaks(days)
    values = [("Public repos", len(repos)), ("Contributions", sum(days)),
              ("Current streak", current), ("Best streak", best)]
    top = langs.most_common(5)
    rest = sum(langs.values()) - sum(n for _, n in top)
    if rest:
        top.append(("Other", rest))
    files = {}
    for mode in ("light", "dark"):
        if mode == "light":
            bg, ink, sub, accent = "#f6fafc", "#0b2236", "#344e65", "#006e70"
            palette = ["#dfeaf0","#a0dcd2","#50bdad","#148f87","#03625f"]
            colors = ["#087f7e","#4085bb","#cd8047","#8078b7","#60b3a8","#91a5ba"]
        else:
            bg, ink, sub, accent = "#101f31", "#f3f7ff", "#b2c5d9", "#75e8d4"
            palette = ["#1e3549","#235861","#248984","#41b6aa","#82f5d3"]
            colors = ["#72e4cf","#72aeed","#ffbc7f","#b1a8ed","#449e97","#839bb2"]
        stamp = f'{first:%d %b %Y} – {end:%d %b %Y}  ·  UTC'
        s = [rect(0, 0, 1200, 432, bg, 20),
             text(36, 46, "Past 365 days", 26, ink, 650),
             text(1164, 45, stamp, 21, sub, 500, "end")]
        for i, (label, n) in enumerate(values):
            x = 36 + 291*i
            s.append(text(x, 109, f"{n:,}", 48, ink, 700))
            if i >= 2:
                s.append(text(x+len(str(n))*28+6, 106, "day" if n==1 else "days", 23, sub))
            s.append(text(x, 142, label, 23, sub))
        weeks = [sum(days[i:i+7]) for i in range(1, 365, 7)]
        for i, week in enumerate(weeks):
            h = round(75*week/max(1, max(weeks))) if week else 3
            s.append(rect(36+i*21.8, 245-max(3,h), 16, max(3,h), accent if week else palette[0]))
        s.append(text(36, 274, "Weekly contributions   ·   last 52 weeks", 20, sub))
        s.append(text(36, 324, "Most-used languages", 24, ink, 650))
        s.append(text(1164, 323, "Share of bytes in public, non-fork repositories", 20, sub, 500, "end"))
        x = 36
        for i, (label, n) in enumerate(top):
            pct = n / sum(langs.values())
            width = 1128*pct
            s.append(rect(round(x,2), 343, round(width,2), 15, colors[i], 0))
            x += width
            col = 36+188*i
            label = {"Jupyter Notebook":"Notebooks"}.get(label, label)
            s += [rect(col, 382, 13, 13, colors[i]),
                  text(col+21, 395, label, 20, ink, 600),
                  text(col+21, 418, f"{pct:.1%}", 19, sub)]
        title = stamp + ". " + ", ".join(f"{k} {v}" for k, v in values)
        files[f"activity-{mode}.svg"] = svg(title, 432, s)
        small = [rect(0, 0, 1200, 840, bg, 36), text(64, 82, stamp, 42, sub)]
        for i, (label, n) in enumerate(values):
            x, y = 64 + (i % 2)*574, 192 + (i//2)*157
            suffix = "" if i < 2 else (" day" if n == 1 else " days")
            small += [text(x, y, f"{n:,}" + suffix, 74, ink, 700),
                      text(x, y+55, label, 44, sub)]
        small.append(text(64, 517, "Most-used languages by bytes", 48, ink, 650))
        for i, (label, n) in enumerate(top):
            x, y = 64 + 574*(i%2), 615+82*(i//2)
            label = "Notebooks" if label == "Jupyter Notebook" else label
            small += [rect(x, y-32, 30, 30, colors[i]), text(x+52, y, label, 40, ink),
                      text(x+492, y, f"{n/sum(langs.values()):.1%}", 40, sub, 500, "end")]
        files[f"activity-small-{mode}.svg"] = svg(title, 840, small)
        files[f"snake-{mode}.svg"] = snake(days, first, palette, ink, sub, colors[2], bg)
    return files


if __name__ == "__main__":
    for filename, contents in render(*fetch()).items():
        (ASSETS / filename).write_text(contents, encoding="utf-8", newline="\n")
