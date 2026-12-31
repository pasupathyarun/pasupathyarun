"""Publish a calendar image and an offline-capable explorer from the public GitHub profile."""
import json
import re
import sys
import time
from collections import defaultdict
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
SOURCE = "https://github.com/users/pasupathyarun/contributions"
COLORS = ["#213150", "#3d9c9d", "#62e0c8", "#b9a2ff", "#ffc183"]


class Contributions(HTMLParser):
    """Join each calendar cell to its accessible label and cross-check the displayed total."""

    def __init__(self):
        super().__init__()
        self.cells, self.labels = {}, {}
        self.tip = None
        self.heading = False
        self.total_text = ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "td" and "data-date" in a and "data-level" in a:
            self.cells[a["id"]] = (date.fromisoformat(a["data-date"]), int(a["data-level"]))
        if tag == "tool-tip" and a.get("for") in self.cells:
            self.tip = a["for"]
            self.labels[self.tip] = ""
        if a.get("id") == "js-contribution-activity-description":
            self.heading = True

    def handle_data(self, data):
        if self.heading:
            self.total_text += data
        if self.tip:
            self.labels[self.tip] += data

    def handle_endtag(self, tag):
        if tag == "tool-tip":
            self.tip = None
        if tag == "h2":
            self.heading = False

    def calendar(self):
        days = []
        for key, (dt, level) in self.cells.items():
            match = re.search(r"(No|[\d,]+)\s+contributions?\b", self.labels.get(key, ""))
            if not match:
                raise ValueError("Missing public daily count")
            count = int(match[1].replace(",", "").replace("No", "0"))
            if not (0 <= level <= 4 and bool(level) == bool(count)):
                raise ValueError("Unexpected activity level")
            days.append((dt, count, level))
        days.sort()
        if not 364 <= len(days) <= 373 or any(
            a[0] + timedelta(days=1) != b[0] for a, b in zip(days, days[1:])
        ):
            raise ValueError("Calendar is incomplete")
        shown = re.search(r"([\d,]+)\s+contributions?\b", self.total_text)
        if not shown or int(shown[1].replace(",", "")) != sum(n for _, n, _ in days):
            raise ValueError("Daily counts do not match GitHub's public total")
        return days


def load_calendar():
    for attempt in range(3):
        try:
            if len(sys.argv) > 1:
                raw = Path(sys.argv[1]).read_text(encoding="utf-8")
            else:
                request = Request(SOURCE, headers={"User-Agent": "pasupathyarun-profile-calendar", "Accept-Language": "en"})
                with urlopen(request, timeout=20) as response:
                    raw = response.read().decode("utf-8")
            parser = Contributions()
            parser.feed(raw)
            return parser.calendar()
        except (ValueError, OSError, KeyError):
            if attempt == 2 or len(sys.argv) > 1:
                raise
            time.sleep(8 * (attempt + 1))


def render(days):
    # One square per day, one column per week, with GitHub's own intensity levels.
    first = days[0][0] - timedelta(days=(days[0][0].weekday() + 1) % 7)
    weeks = (days[-1][0] - first).days // 7 + 1
    width = 104 + 17 * weeks
    total = sum(count for _, count, _ in days)
    active = [(dt, count) for dt, count, _ in days if count]
    months = defaultdict(list)
    for dt, count in active:
        months[dt.strftime("%Y-%m")].append((dt, count))
    # Keep motion legible even if every day of a future year becomes active.
    stops = sorted(set([max(group, key=lambda p: p[1]) for group in months.values()] + active[-5:]))
    length = len(stops) * 2.3

    def xy(dt):
        col, row = divmod((dt - first).days, 7)
        return 69 + 17 * col, 89 + 17 * row

    cells, labels = [], []
    for dt, _, level in days:
        x, y = xy(dt)
        if dt.day == 1 and x < width - 48:
            labels.append(f'<text x="{x}" y="74">{dt:%b}</text>')
        cells.append(f'<rect x="{x}" y="{y}" width="13" height="13" rx="3" fill="{COLORS[level]}"/>')
    for row, name in [(1, "Mon"), (3, "Wed"), (5, "Fri")]:
        labels.append(f'<text x="24" y="{99+row*17}">{name}</text>')

    frames, captions, motion, cursor = [], [], "", ""
    if stops:
        for i, (dt, n) in enumerate(stops):
            x, y = xy(dt)
            frames.append(f'{100*i/len(stops):.3f}%,{100*(i+.72)/len(stops):.3f}%'
                          f'{{transform:translate({x}px,{y}px)}}')
            desc = f'{dt:%d %b %Y}  ·  {n:,} contribution' + ('s' if n != 1 else '')
            captions.append(f'<text class="caption" x="48" y="249" style="animation-delay:{2.3*i:.2f}s">{desc}</text>')
        x, y = xy(stops[0][0])
        frames.append(f'100%{{transform:translate({x}px,{y}px)}}')
        motion = f"""
          .caption{{opacity:0}} .caption:first-child{{opacity:1}}
          .cursor{{transform:translate({x}px,{y}px)}}
          @media(prefers-reduced-motion:no-preference){{
            .cursor{{animation:tour {length:.2f}s ease-in-out infinite}}
            .caption,.caption:first-child{{opacity:0;animation:label {length:.2f}s linear infinite}}
            .spark{{animation:pulse 2.3s ease-in-out infinite}}
          }}
          @keyframes tour{{{''.join(frames)}}}
          @keyframes label{{0%,{72/len(stops):.3f}%{{opacity:1}} {90/len(stops):.3f}%,100%{{opacity:0}}}}
          @keyframes pulse{{0%,100%{{opacity:1}} 60%{{opacity:.35}}}}"""
        cursor = """<g class="cursor" stroke="#fff6d9" fill="none" stroke-width="2">
          <path d="M-3 3v-6h6 M10 -3h6v6 M16 10v6h-6 M3 16h-6v-6"/>
          <path class="spark" d="M6.5 -6v-7m-3.5 3.5h7" stroke="#76f4da"/>
        </g>"""
    else:
        captions = ['<text x="48" y="249">No contributions yet</text>']
    legend = ''.join(f'<rect x="{width-163+i*18}" y="237" width="13" height="13" rx="3" fill="{c}"/>' for i,c in enumerate(COLORS))
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="273" viewBox="0 0 {width} 273" role="img" aria-labelledby="chart-title chart-desc">
    <title id="chart-title">{total:,} contributions in the last year</title>
    <desc id="chart-desc">{len(active)} active days through {days[-1][0]:%d %B %Y}. Select the calendar to explore each day.</desc>
    <style>
    text{{fill:#f2f5ff;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;font-size:17px}}
    .small text,.small{{fill:#acbfde;font-size:14px}}
    {motion}
    </style>
    <rect width="100%" height="100%" rx="16" fill="#0d172d"/>
    <rect x="1" y="1" width="{width-2}" height="271" rx="15" fill="none" stroke="#2b3c5d"/>
    <text x="24" y="40" style="font-size:24px;font-weight:650">{total:,} contributions in the last year</text>
    <text x="{width-28}" y="39" text-anchor="end" style="fill:#78e8d4;font-weight:600">Explore by day ↗</text>
    <g class="small">{''.join(labels)}</g>
    {''.join(cells)}
    {cursor}
    <path d="M24 222H{width-24}" stroke="#293957"/>
    <path d="M30 236v14m-7-7h14" stroke="#67dfcb" stroke-width="3" class="spark"/>
    <g>{''.join(captions)}</g>
    <text x="{width-174}" y="249" text-anchor="end" class="small">Less</text>{legend}
    <text x="{width-64}" y="249" class="small">More</text>
    </svg>"""


if __name__ == "__main__":
    days = load_calendar()
    output = Path("_site")
    output.mkdir(exist_ok=True)
    data = json.dumps([[d.isoformat(), n, k] for d, n, k in days], separators=(",", ":"))
    page = (ROOT / "index.html").read_text(encoding="utf-8").replace("/*CALENDAR_DATA*/[]", data)
    (output / "index.html").write_text(page, encoding="utf-8")
    (output / "calendar.svg").write_text(render(days), encoding="utf-8")
    print(f"Built {len(days)} days through {days[-1][0]}, {sum(n for _,n,_ in days)} public calendar contributions.")
