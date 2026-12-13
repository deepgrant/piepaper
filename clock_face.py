"""250 x 122 red/black/white display faces for the B V4 HAT.

render(when, hostname, address) returns (black, red) Pillow mode '1' planes.
Pass a datetime in the desired local timezone. A zero bit means ink on each
plane; the renderer never requests black and red ink at the same pixel.
"""

from functools import lru_cache
from math import cos, isfinite, pi, sin

from PIL import Image, ImageChops, ImageDraw, ImageFont


SIZE = (250, 122)
FONT_DIR = "/usr/share/fonts/truetype/dejavu/"
SEGMENTS = {
    "0": "abcdef",
    "1": "bc",
    "2": "abdeg",
    "3": "abcdg",
    "4": "bcfg",
    "5": "acdfg",
    "6": "acdefg",
    "7": "abc",
    "8": "abcdefg",
    "9": "abcdfg",
}


@lru_cache(maxsize=32)
def _font(size):
    for path in (FONT_DIR + "DejaVuSans-Bold.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", size)


def _digit(draw, value, x, y, width, height, thickness, slant):
    """Draw individually beveled segments, with the top leaning right."""
    half = thickness / 2
    middle = height / 2
    gap = max(0.6, thickness / 6)
    bevel = half

    def horizontal(center):
        left, right = half + gap, width - half - gap
        return [(left + bevel, center - half),
                (right - bevel, center - half), (right, center),
                (right - bevel, center + half),
                (left + bevel, center + half), (left, center)]

    def vertical(left, top, bottom):
        return [(left, top + bevel), (left + half, top),
                (left + thickness, top + bevel),
                (left + thickness, bottom - bevel),
                (left + half, bottom), (left, bottom - bevel)]

    upper = (half + gap, middle - half - gap)
    lower = (middle + half + gap, height - half - gap)
    shapes = {
        "a": horizontal(half),
        "b": vertical(width - thickness, *upper),
        "c": vertical(width - thickness, *lower),
        "d": horizontal(height - half),
        "e": vertical(0, *lower),
        "f": vertical(0, *upper),
        "g": horizontal(middle),
    }
    for segment in SEGMENTS[value]:
        points = [(round(x + px + slant * (1 - py / height)),
                   round(y + py)) for px, py in shapes[segment]]
        draw.polygon(points, fill=255)


def _small_number(draw, value, x, y):
    # Use pixel-aligned strokes at this scale so the holes in 0, 6 and 8 stay open.
    strokes = {
        "a": (1, 0, 4, 1), "g": (1, 5, 4, 6), "d": (1, 10, 4, 11),
        "f": (0, 1, 1, 4), "b": (4, 1, 5, 4),
        "e": (0, 6, 1, 10), "c": (4, 6, 5, 10),
    }
    for digit in value:
        for segment in SEGMENTS[digit]:
            left, top, right, bottom = strokes[segment]
            draw.rectangle((x + left, y + top, x + right, y + bottom), fill=255)
        x += 8


def _text(draw, value, box, size, align="left"):
    """Fit single-line text; abbreviate exceptionally long hostnames cleanly."""
    x, y, width = box
    value = " ".join(str(value).split())
    for point_size in range(size, 6, -1):
        face = _font(point_size)
        if face.getlength(value) <= width:
            break
    if face.getlength(value) > width:
        while value and face.getlength(value + "…") > width:
            value = value[:-1]
        value += "…"
    if align == "right":
        x += width - face.getlength(value)
    bearing = face.getbbox(value)[1]
    draw.text((round(x), y - bearing), value, font=face, fill=255)


def _dial_label(draw, value, center, top, height, width=None):
    """Fit bold lettering into the dial's fixed pixel grid without dithering."""
    face = _font(height * 4)
    x, y, right, bottom = face.getbbox(value)
    mask = Image.new("L", (right - x, bottom - y))
    ImageDraw.Draw(mask).text((-x, -y), value, font=face, fill=255)
    mask = mask.crop(mask.getbbox())
    width = width or round(mask.width * height / mask.height)
    mask = mask.resize((width, height), Image.Resampling.LANCZOS)
    draw.bitmap((center - width // 2, top), mask.point(lambda p: 255 if p >= 117 else 0, "1"),
                fill=255)


def _day_dial(when, address):
    """One clockwise turn per day, with noon at the top and midnight below."""
    black_ink = Image.new("1", SIZE)
    red_ink = Image.new("1", SIZE)
    black = ImageDraw.Draw(black_ink)
    red = ImageDraw.Draw(red_ink)
    cx, cy = 55, 54

    def point(hour, radius):
        angle = (hour - 12) * pi / 12
        return round(cx + radius * sin(angle)), round(cy - radius * cos(angle))

    # Each five-minute mark also corresponds to two hours on the 24-hour ring.
    for tick in range(60):
        hour = (12 + tick * 24 / 60) % 24
        if tick % 5 == 0:
            x, y = point(hour, 46)
            _dial_label(black, f"{int(hour):02d}", x, y - 5, 10, 14)
            length, width = 5, 2
        else:
            length, width = 2, 1
        black.line((point(hour, 36), point(hour, 36 - length)), fill=255, width=width)

    # Minutes start at the top and take one hour to complete a revolution.
    minute = 12 + when.minute * 24 / 60
    black.line(((cx, cy), point(minute, 30)), fill=255, width=2)
    hour = when.hour + when.minute / 60
    red.polygon([point(hour, 21), point(hour + 6, 4),
                 point(hour, -9), point(hour - 6, 4)], fill=255)
    red.ellipse((cx - 5, cy - 5, cx + 5, cy + 5), fill=255)
    red.ellipse((cx - 1, cy - 1, cx + 1, cy + 1), fill=0)

    _dial_label(red, "AS OF", 178, 7, 10, 51)
    for digit, x in zip(when.strftime("%H%M"), (115, 144, 183, 212)):
        _digit(black, digit, x, 24, 24, 52, 5, 4)
    for y in (39, 59):
        black.ellipse((175, y, 180, y + 5), fill=255)
    period = ("NIGHT" if hour < 6 or hour >= 21 else "MORNING" if hour < 12
              else "AFTERNOON" if hour < 17 else "EVENING")
    _dial_label(black, period, 178, 86, 10)

    _text(black, when.strftime("%a %d %b %Y").upper(), (6, 111, 115), 10)
    _text(black, address, (126, 111, 118), 10, "right")
    black_ink.paste(0, mask=red_ink)
    return ImageChops.invert(black_ink), ImageChops.invert(red_ink)


def _clock(when, red, white):
    digits = f"{when.hour:02d}{when.minute:02d}"
    for value, x in zip(digits, (13, 63, 139, 189)):
        _digit(red, value, x, 7, 39, 66, 7, 6)
    red.ellipse((121, 25, 126, 30), fill=255)
    red.ellipse((121, 52, 126, 57), fill=255)

    # Echo the original's small red date readouts and white printed legends.
    _small_number(red, f"{when.day:02d}", 9, 85)
    _text(white, "DAY", (28, 89, 21), 8)
    _small_number(red, f"{when.month:02d}", 52, 85)
    _text(white, "MONTH", (70, 89, 34), 8)
    _small_number(red, f"{when.year:04d}", 109, 85)
    _text(white, "YEAR", (143, 89, 24), 8)
    _text(white, when.strftime("%A").upper(), (168, 86, 73), 11, "right")

def _calendar(when, red, white):
    for digit, x in zip(f"{when.day:02d}", (7, 62)):
        _digit(red, digit, x, 10, 46, 80, 8, 7)
    _text(white, when.strftime("%A").upper(), (127, 14, 113), 19, "right")
    _text(white, when.strftime("%B").upper(), (127, 40, 113), 18, "right")
    for digit, x in zip(f"{when.year:04d}", (154, 176, 198, 220)):
        _digit(red, digit, x, 62, 16, 28, 3, 3)


def render(when, hostname, address, face="clock"):
    """Render the selected face at the supplied local display time."""
    if face == "day-dial":
        return _day_dial(when, address)

    black = Image.new("1", SIZE, 0)
    red_ink = Image.new("1", SIZE, 0)
    white = ImageDraw.Draw(black)
    red = ImageDraw.Draw(red_ink)
    if face == "calendar":
        _calendar(when, red, white)
    else:
        _clock(when, red, white)

    _text(white, hostname, (9, 107, 113), 12)
    _text(white, address, (130, 107, 111), 12, "right")

    # Punch every red pixel out of the black plane; white needs neither ink.
    black.paste(255, mask=red_ink)
    red_plane = red_ink.point(lambda pixel: 0 if pixel else 255)
    return black, red_plane


def _health_value(draw, value, x, width):
    """Center a numeric readout, retaining one common height across columns."""
    advances = {".": 7, "-": 17}
    natural_width = sum(advances.get(character, 24) for character in value) - 3
    scale = min(1, width / natural_width)
    x += (width - natural_width * scale) / 2
    top, height = 33, 40
    for character in value:
        if character == ".":
            draw.ellipse((round(x), top + height - 3,
                          round(x + 3 * scale), top + height), fill=255)
        elif character == "-":
            middle = top + height / 2
            draw.polygon([(round(x + px * scale), round(middle + py))
                          for px, py in ((0, 0), (2, -2), (11, -2),
                                         (13, 0), (11, 2), (2, 2))], fill=255)
        else:
            _digit(draw, character, x, top, 18 * scale, height,
                   3.8 * scale, 3 * scale)
        x += advances.get(character, 24) * scale


def render_health(health, hostname, address):
    """Draw CPU °C, free GiB and Wi-Fi dBm; None readings become a dash."""
    black = Image.new("1", SIZE, 0)
    red_ink = Image.new("1", SIZE, 0)
    white = ImageDraw.Draw(black)
    red = ImageDraw.Draw(red_ink)
    readings = (
        ("CPU TEMP", health.cpu_c, "°C", True),
        ("DISK FREE", health.free_gib, "GiB", True),
        ("WI-FI", health.wifi_dbm, "dBm", False),
    )
    for left, (label, value, unit, fractional) in zip((8, 89, 170), readings):
        width = 72
        _text(white, label, (left + (width - _font(10).getlength(label)) / 2,
                             10, width), 10)
        if value is None or not isfinite(value):
            reading = "-"
        else:
            reading = f"{value:.1f}" if fractional and abs(value) < 1000 else f"{value:.0f}"
        _health_value(red, reading, left, width)
        _text(white, unit, (left + (width - _font(11).getlength(unit)) / 2,
                            84, width), 11)

    _text(white, hostname, (9, 107, 113), 12)
    _text(white, address, (130, 107, 111), 12, "right")
    black.paste(255, mask=red_ink)
    return black, red_ink.point(lambda pixel: 0 if pixel else 255)
