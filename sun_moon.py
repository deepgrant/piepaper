"""A 24-hour solar dial and lunar phase for the 250 × 122 three-ink panel.

The sun makes one clockwise turn per day: noon above, midnight below. Red
marks local daylight. Moon shading shows the illuminated side, with waxing
light on the right and waning light on the left (north-up convention).
"""

from math import cos, isfinite, pi, sin, sqrt

from PIL import Image, ImageChops, ImageDraw

from clock_face import SIZE, _dial_label, _digit, _text


_PHASE_NAMES = (
    "NEW MOON", "WAXING CRESCENT", "FIRST QUARTER", "WAXING GIBBOUS",
    "FULL MOON", "WANING GIBBOUS", "LAST QUARTER", "WANING CRESCENT",
)


def _phase_name(phase):
    return _PHASE_NAMES[int((phase % 1 + 1 / 16) * 8) % 8]


def _hour(when):
    return when.hour + when.minute / 60 + when.second / 3600


def _daylight_hours(sky):
    """Return the visible local day's daylight interval, including polar cases."""
    if sky.polar_day:
        return 0, 24
    rise, setting = sky.sunrise, sky.sunset
    if rise is None and setting is None:
        return None
    start = _hour(rise) if rise is not None else 0
    end = _hour(setting) if setting is not None else 24
    if end < start:
        end += 24
    return start, end


def _moon(draw, phase, center=(54, 51), radius=17):
    """Orthographic moon: the terminator is curved except at quarter phase."""
    cx, cy = center
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=255)
    sx, sz = sin(2 * pi * phase), -cos(2 * pi * phase)
    for y in range(-radius + 1, radius):
        for x in range(-radius + 1, radius):
            depth2 = radius * radius - x * x - y * y
            if depth2 > 0 and x * sx + sqrt(depth2) * sz > 0:
                draw.point((cx + x, cy + y), fill=0)
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                 outline=255, width=1)


def render_sun_moon(when, address, sky):
    """Return nonoverlapping black/red mode '1' planes; zero pixels mean ink.

    sky supplies local sunrise/sunset datetimes (or None), a lunar cycle
    fraction, and polar_day. None means no configured location; no solar
    times or lunar phase are invented in that case.
    """
    black_ink = Image.new("1", SIZE)
    red_ink = Image.new("1", SIZE)
    black, red = ImageDraw.Draw(black_ink), ImageDraw.Draw(red_ink)
    cx, cy = 54, 51

    def point(hour, radius):
        angle = (hour - 12) * pi / 12
        return round(cx + radius * sin(angle)), round(cy - radius * cos(angle))

    # A fine black night track stays visible even around a long winter night.
    black.ellipse((cx - 34, cy - 34, cx + 34, cy + 34), outline=255, width=2)
    daylight = _daylight_hours(sky) if sky is not None else None
    if daylight:
        start, end = daylight
        steps = max(1, round((end - start) * 24))
        arc = [point(start + (end - start) * i / steps, 34)
               for i in range(steps + 1)]
        black.line(arc, fill=0, width=5)
        red.line(arc, fill=255, width=3)

    for hour in range(24):
        black.line((point(hour, 38), point(hour, 40 if hour % 6 == 0 else 39)),
                   fill=255, width=1)
    _dial_label(black, "12", cx, 2, 9, 13)
    _dial_label(black, "00", cx, 92, 8, 12)
    _dial_label(black, "06", 6, 47, 8, 11)
    _dial_label(black, "18", 103, 47, 8, 11)

    phase = getattr(sky, "phase", None)
    if phase is not None and isfinite(phase):
        phase %= 1
        _moon(black, phase)
        _dial_label(black, _phase_name(phase), cx, 103, 7)
    else:
        black.ellipse((37, 34, 71, 68), outline=255, width=1)
        _dial_label(black, "?", cx, 42, 16, 10)
        _dial_label(black, "LOCATION REQUIRED", cx, 103, 7, 103)

    # The short radial pointer keeps the lunar illustration unobstructed.
    hour = _hour(when)
    is_day = bool(daylight and (daylight[0] <= hour <= daylight[1]
                               or daylight[0] <= hour + 24 <= daylight[1]))
    px, py = point(hour, 34)
    # A white halo separates the moving marker from both ink tracks.
    for draw in (black, red):
        draw.ellipse((px - 6, py - 6, px + 6, py + 6), fill=0)
        draw.line((point(hour, 24), point(hour, 31)), fill=0, width=5)
    marker = red if is_day else black
    marker.line((point(hour, 24), point(hour, 31)), fill=255, width=2)
    marker.ellipse((px - 3, py - 3, px + 3, py + 3), fill=255)
    if is_day:
        for angle in range(0, 360, 90):
            a = angle * pi / 180
            marker.line((px + round(5 * cos(a)), py + round(5 * sin(a)),
                         px + round(6 * cos(a)), py + round(6 * sin(a))),
                        fill=255, width=1)
    else:
        marker.ellipse((px - 1, py - 1, px + 1, py + 1), fill=0)

    heading = ("POLAR DAY" if sky.polar_day else "POLAR NIGHT") if (
        sky is not None and sky.sunrise is None and sky.sunset is None) else "SUN & MOON"
    _dial_label(red, heading, 180, 2, 9, 85)
    for digit, x in zip(when.strftime("%H%M"), (116, 144, 183, 211)):
        _digit(black, digit, x, 18, 23, 40, 4, 3)
    for y in (30, 46):
        black.ellipse((174, y, 178, y + 4), fill=255)
    black.line((116, 65, 242, 65), fill=255, width=1)
    if sky is None:
        _dial_label(black, "SET LOCATION", 180, 76, 11, 113)
        _dial_label(black, "FOR SUN TIMES", 180, 95, 8, 83)
    else:
        for label, event, top in (("SUNRISE", sky.sunrise, 73),
                                  ("SUNSET", sky.sunset, 93)):
            _text(red, label, (116, top + 2, 61), 9)
            value = event.strftime("%H:%M") if event else "--:--"
            _text(black, value, (181, top, 62), 14, "right")

    _text(black, when.strftime("%a %d %b %Y").upper(), (6, 112, 115), 10)
    _text(black, address, (126, 112, 118), 10, "right")
    black_ink.paste(0, mask=red_ink)
    return ImageChops.invert(black_ink), ImageChops.invert(red_ink)
