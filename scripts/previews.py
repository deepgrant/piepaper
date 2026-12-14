"""Rebuild the README face previews without network or display hardware."""

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from clock_face import render, render_health
from pi_health import Health
from astronomy import sky_at
from sun_moon import render_sun_moon


def main():
    output = ROOT / "docs" / "images"
    output.mkdir(parents=True, exist_ok=True)
    when = datetime(2026, 12, 13, 16, 5)
    hostname, address = "zero-hat", "192.0.2.42"
    health = Health(cpu_c=43.2, free_gib=18.6, wifi_dbm=-58)
    for face in ("day-dial", "clock", "calendar", "health", "sun-moon"):
        if face == "sun-moon":
            daytime = datetime(2026, 12, 13, 14, 5, tzinfo=ZoneInfo("America/New_York"))
            black, red = render_sun_moon(daytime, address, sky_at(daytime, 42.36, -71.06))
        elif face == "health":
            black, red = render_health(health, hostname, address)
        else:
            black, red = render(when, hostname, address, face)
        image = Image.new("RGB", black.size, "red")
        image.paste(black.convert("RGB"), mask=red)
        image = image.resize((image.width * 2, image.height * 2), Image.Resampling.NEAREST)
        ImageOps.expand(image, border=2, fill="#30343b").save(output / f"{face}.png")


if __name__ == "__main__":
    main()
