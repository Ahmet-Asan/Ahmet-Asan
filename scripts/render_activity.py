"""Render README cards from the public GitHub profile and its contribution calendar."""

import json
import re
from argparse import ArgumentParser
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont

SIZE = (480, 177)
BG = "#101622"
PANEL = "#182336"
BORDER = "#315467"
TEXT = "#effaff"
MUTED = "#a1b9c9"
CYAN = "#6ce5e7"
YELLOW = "#f6e94f"
PINK = "#ed7bbd"
LEVELS = ("#233349", "#245765", "#2b8691", "#37b6bc", "#7ef5e5")
FONT = Path("/usr/share/fonts/truetype/dejavu")
PIXEL = Image.Resampling.NEAREST

LOCALES = {
    "en": {
        "title": "GitHub activity", "chart": "Contribution calendar",
        "metrics": ("Contributions · 1 year", "Active days", "Public repos", "Followers"),
        "months": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(),
        "days": ("Mon", "Wed", "Fri"), "range": ("Less", "More"), "separator": ",",
    },
    "tr": {
        "title": "GitHub etkinliği", "chart": "Katkı takvimi",
        "metrics": ("Katkı · son 1 yıl", "Aktif gün", "Açık depo", "Takipçi"),
        "months": "Oca Şub Mar Nis May Haz Tem Ağu Eyl Eki Kas Ara".split(),
        "days": ("Pzt", "Çar", "Cum"), "range": ("Az", "Çok"), "separator": ".",
    },
}


class CalendarParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.days = {}
        self.heading = []
        self.in_heading = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "h2" and attributes.get("id") == "js-contribution-activity-description":
            self.in_heading = True
        if tag == "td" and {"data-date", "data-level"} <= attributes.keys():
            day = date.fromisoformat(attributes["data-date"])
            level = int(attributes["data-level"])
            if level not in range(len(LEVELS)) or day in self.days:
                raise ValueError("Invalid contribution calendar cell")
            self.days[day] = level

    def handle_endtag(self, tag):
        if tag == "h2":
            self.in_heading = False

    def handle_data(self, data):
        if self.in_heading:
            self.heading.append(data)


def read_url(url):
    request = Request(url, headers={"User-Agent": "README-profile-activity", "Accept-Language": "en-US"})
    with urlopen(request, timeout=20) as response:
        return response.read().decode("utf-8")


def get_activity(login):
    user = quote(login, safe="")
    account = json.loads(read_url(f"https://api.github.com/users/{user}"))
    calendar = CalendarParser()
    calendar.feed(read_url(f"https://github.com/users/{user}/contributions"))

    headline = re.search(r"([\d,]+)\s+contributions?\s+in\s+the\s+last\s+year",
                         " ".join(calendar.heading), flags=re.IGNORECASE)
    days = sorted(calendar.days)
    if (not headline or not 365 <= len(days) <= 371
            or (days[-1] - days[0]).days != len(days) - 1):
        raise ValueError("Unexpected GitHub contribution calendar format")

    contributions = int(headline[1].replace(",", ""))
    metric_values = (
        contributions, sum(level > 0 for level in calendar.days.values()),
        account["public_repos"], account["followers"],
    )
    return calendar.days, metric_values


def get_font(size, *, mono=False, bold=False):
    family = "DejaVuSansMono" if mono else "DejaVuSans"
    style = "-Bold" if bold else ""
    return ImageFont.truetype(str(FONT / f"{family}{style}.ttf"), size)


def label(canvas, position, value, size, color=TEXT, *, mono=False, bold=False):
    mask = Image.new("L", SIZE)
    ImageDraw.Draw(mask).text(position, value, font=get_font(size, mono=mono, bold=bold),
                              fill=255, anchor="lm")
    if size >= 11:
        mask = mask.point(lambda alpha: 255 if alpha >= 117 else 0)
    canvas.paste(color, (0, 0, *SIZE), mask)


def outline_panel(draw, box, fill, border):
    x, y, right, bottom = box
    cut = 4
    draw.polygon([(x + cut, y), (right - cut, y), (right, y + cut), (right, bottom - cut),
                  (right - cut, bottom), (x + cut, bottom), (x, bottom - cut), (x, y + cut)],
                 fill=fill, outline=border)


def make_card(days, metrics, language):
    copy = LOCALES[language]
    canvas = Image.new("RGB", SIZE, BG)
    draw = ImageDraw.Draw(canvas)
    outline_panel(draw, (0, 0, 479, 176), BG, BORDER)
    draw.line((7, 0, 117, 0), CYAN)
    label(canvas, (16, 17), copy["title"], 15, bold=True)
    label(canvas, (16, 80), copy["chart"], 10, CYAN, bold=True)

    boxes = []
    for index, (value, metric) in enumerate(zip(metrics, copy["metrics"])):
        x = 15 + index * 114
        bounds = (x, 31, x + 106, 67)
        outline_panel(draw, bounds, PANEL, BORDER)
        boxes.append(bounds)
        label(canvas, (x + 9, 44), f"{value:,}".replace(",", copy["separator"]), 15, YELLOW, mono=True, bold=True)
        label(canvas, (x + 9, 59), metric, 9, TEXT)

    first_day = min(days)
    sunday = first_day - timedelta(days=(first_day.weekday() + 1) % 7)
    chart_x, chart_y, step = 36, 105, 8
    weeks = []
    last_label = -8
    for day, level in sorted(days.items()):
        week, weekday = divmod((day - sunday).days, 7)
        x, y = chart_x + week * step, chart_y + weekday * step
        draw.rectangle((x, y, x + 5, y + 5), fill=LEVELS[level])
        if day.day <= 7 and week >= last_label + 3 and x < 445:
            label(canvas, (x, 95), copy["months"][day.month - 1], 9, MUTED)
            last_label = week
        if weekday == 0:
            weeks.append(x)

    for weekday, name in zip((1, 3, 5), copy["days"]):
        label(canvas, (13, chart_y + weekday * step + 3), name, 8, MUTED)

    scale_x = 397
    for i, color in enumerate(LEVELS):
        x = scale_x + 8 * i
        draw.rectangle((x, 165, x + 5, 170), fill=color)
    first_word, last_word = copy["range"]
    label(canvas, (scale_x - 25, 168), first_word, 9, MUTED)
    label(canvas, (scale_x + 43, 168), last_word, 9, MUTED)

    for index in range(40):
        frame = canvas.copy()
        overlay = ImageDraw.Draw(frame)
        x, top, right, _ = boxes[(index // 10) % len(boxes)]
        overlay.line((x + 4, top, right - 4, top), PINK, width=1)
        overlay.line((x + 1, top + 4, x + 1, top + 11), CYAN)
        sweep = weeks[round(index * (len(weeks) - 1) / 39)]
        overlay.point((sweep + 2, 102), YELLOW)
        overlay.point((sweep + 2, 160), YELLOW)
        yield frame.resize((SIZE[0] * 3, SIZE[1] * 3), PIXEL)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("login")
    parser.add_argument("--assets", type=Path, default=Path("assets"))
    args = parser.parse_args()

    days, metrics = get_activity(args.login)
    args.assets.mkdir(parents=True, exist_ok=True)
    for language in LOCALES:
        frames = list(make_card(days, metrics, language))
        destination = args.assets / f"github-activity-{language}.webp"
        temporary = destination.with_suffix(".tmp")
        frames[0].save(temporary, format="WEBP", save_all=True, append_images=frames[1:],
                       duration=128, loop=0, lossless=True, method=3)
        temporary.replace(destination)
    print(f"Rendered {len(days)} days from {min(days)} to {max(days)} for {args.login}.")


if __name__ == "__main__":
    main()
