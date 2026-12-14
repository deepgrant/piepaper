#!/usr/bin/env python3
"""Show a clock, calendar or Pi health on a Waveshare 2.13-inch B V4 HAT.

Run: python3 status.py
Preview without importing the display driver: python3 status.py --preview status.png
Switch at the next timer tick: python3 status.py --set-face sun-moon (or day-dial, clock, calendar, health, rotate)
Configure Sun & Moon: python3 status.py --set-face sun-moon --location=42.36,-71.06
Turn the display upside down: python3 status.py --set-orientation 180 (or 0)
Requires Pillow and, for hardware output, Waveshare's waveshare_epd package.

Driver files: ./waveshare_epd/epdconfig.py and epd2in13b_V4.py, from
https://github.com/waveshareteam/e-Paper/tree/d28b3c4cfc78eef1c6cd6e6e3013654e449d2864/RaspberryPi_JetsonNano/python/lib/waveshare_epd
"""

import argparse
import math
import re
import signal
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image

from clock_face import render, render_health
from pi_health import read_health
from astronomy import sky_at
from sun_moon import render_sun_moon

# epaper-clock.timer wakes us 30 seconds early for imports, networking and rendering.
PREPARE_SECONDS = 30
# Measured on zero-hat from panel power-up to BUSY release, excluding deep sleep.
REFRESH_SECONDS = 16.4
SLOT_SECONDS = 5 * 60
ROTATION = ("clock", "calendar", "health")
FACE_FILE = Path(__file__).with_name(".face")
ORIENTATION_FILE = Path(__file__).with_name(".orientation")
LOCATION_FILE = Path(__file__).with_name(".location")
LAST_CALENDAR = Path(__file__).with_name(".last-calendar")


def write_setting(path, value):
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as setting:
        setting.write(str(value) + "\n")
    temporary = Path(setting.name)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def selected_face():
    if FACE_FILE.exists():
        return FACE_FILE.read_text().strip()
    # Earlier installations stored the calendar selection as an empty marker.
    return "calendar" if FACE_FILE.with_name(".calendar").exists() else "day-dial"


def display_time(now, face, *, scheduled=False, preview=False):
    """Use an absolute boundary for each timer run and the current slot for previews."""
    if scheduled:
        return int(now + PREPARE_SECONDS) // SLOT_SECONDS * SLOT_SECONDS
    stamp = now if preview else now + REFRESH_SECONDS
    if face in ("day-dial", "sun-moon"):
        return int(stamp) // SLOT_SECONDS * SLOT_SECONDS
    return stamp


def selected_orientation():
    orientation = int(ORIENTATION_FILE.read_text().strip()) if ORIENTATION_FILE.exists() else 0
    if orientation not in (0, 180):
        raise ValueError("Orientation must be 0 or 180 degrees")
    return orientation


def parse_location(value):
    """Accept only finite decimal coordinates, with latitude first."""
    values = value.split(",")
    number = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
    if len(values) != 2 or any(re.fullmatch(number, value) is None for value in values):
        raise ValueError("Location requires numeric latitude and longitude")
    latitude, longitude = map(float, values)
    if not (math.isfinite(latitude) and math.isfinite(longitude)
            and -90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Latitude must be -90..90 and longitude -180..180, both finite")
    return latitude, longitude


def selected_location():
    return parse_location(LOCATION_FILE.read_text().strip()) if LOCATION_FILE.exists() else None


def lan_ipv4():
    """Ask Linux for its selected source address; no packets are sent."""
    commands = [
        (["ip", "-4", "route", "get", "1.1.1.1"], r"\bsrc\s+(\d+(?:\.\d+){3})\b"),
        (["ip", "-o", "-4", "addr", "show", "dev", "wlan0", "scope", "global"],
         r"\binet\s+(\d+(?:\.\d+){3})/"),
        (["ip", "-o", "-4", "addr", "show", "scope", "global"],
         r"\binet\s+(\d+(?:\.\d+){3})/"),
    ]
    for command, pattern in commands:
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=3, check=False)
        except (OSError, subprocess.TimeoutExpired):
            continue
        match = re.search(pattern, result.stdout) if result.returncode == 0 else None
        if match:
            return match.group(1)
    return "No IPv4 address"


def display(black, red, target=None):
    from waveshare_epd import epd2in13b_V4, epdconfig

    def timeout(signum, frame):
        raise TimeoutError("Display timed out. Check the HAT connection and BUSY pin.")

    epd = epd2in13b_V4.EPD()
    buffers = epd.getbuffer(black), epd.getbuffer(red)
    if target is not None:
        # Keep the panel powered down while waiting. A late start must never
        # roll the timestamp forward to a different five-minute slot.
        time.sleep(max(0, target - REFRESH_SECONDS - time.time()))
    # The vendor driver waits indefinitely if BUSY stays high.
    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(45)
    try:
        if epd.init() != 0:
            raise RuntimeError("Could not initialize the e-Paper HAT")
        epd.display(*buffers)
        finished = time.time()
        epd.sleep()
    except BaseException:
        epdconfig.module_exit()
        raise
    finally:
        signal.alarm(0)
    if target is not None:
        print(f"Panel ready {datetime.fromtimestamp(finished):%H:%M:%S.%f} "
              f"({finished - target:+.3f}s from target)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--preview", metavar="FILE", help="save a PNG without accessing the HAT")
    actions.add_argument("--scheduled", action="store_true",
                         help="prepare and time a refresh from epaper-clock.timer")
    actions.add_argument("--set-face", choices=("day-dial", "sun-moon", *ROTATION, "rotate"),
                         help="select the face for the next scheduled refresh")
    parser.add_argument("--set-orientation", type=int, choices=(0, 180),
                        help="save the orientation for previews and the next scheduled refresh")
    parser.add_argument("--location", metavar="LAT,LON",
                        help="save coordinates, or override them without saving for --preview; west is negative")
    args = parser.parse_args()
    if args.location is not None:
        try:
            location = parse_location(args.location)
        except ValueError as error:
            parser.error(str(error))
    if args.set_face:
        write_setting(FACE_FILE, args.set_face)
        print(f"Selected {args.set_face} for the next scheduled refresh")
    if args.set_orientation is not None:
        write_setting(ORIENTATION_FILE, args.set_orientation)
        print(f"Selected {args.set_orientation}° for the next scheduled refresh")
    if args.location is not None and not args.preview:
        write_setting(LOCATION_FILE, ",".join(map(str, location)))
        print("Saved location for the next Sun & Moon refresh")
    if (args.set_face or args.set_orientation is not None or args.location is not None) and not args.preview:
        return

    face = selected_face()
    orientation = selected_orientation()
    # Derive the local date, hands and digits from the same UTC slot, even at DST.
    timestamp = display_time(time.time(), face, scheduled=args.scheduled, preview=bool(args.preview))
    if face == "rotate":
        face = ROTATION[int(timestamp) // SLOT_SECONDS % len(ROTATION)]
    hostname = socket.gethostname()
    address = lan_ipv4()
    if face == "health":
        health = read_health()
        summary = f"{health} / {hostname} / {address}"
        black, red = render_health(health, hostname, address)
    else:
        when = datetime.fromtimestamp(timestamp)
        stamp = when.strftime("%Y-%m-%d" if face == "calendar" else "%Y-%m-%d %H:%M")
        summary = f"{stamp} / {hostname} / {address}"
        calendar_key = f"{summary} / orientation={orientation}"
        if face == "calendar" and not args.preview and LAST_CALENDAR.exists():
            if LAST_CALENDAR.read_text() == calendar_key:
                return
        if face == "sun-moon":
            location = location if args.location is not None else selected_location()
            sky = sky_at(when, *location) if location is not None else None
            black, red = render_sun_moon(when, address, sky)
        else:
            black, red = render(when, hostname, address, face)
    if orientation == 180:
        black = black.transpose(Image.Transpose.ROTATE_180)
        red = red.transpose(Image.Transpose.ROTATE_180)
    if args.preview:
        image = Image.new("RGB", black.size, "red")
        image.paste(black.convert("RGB"), mask=red)
        image.save(args.preview, format="PNG")
        print(f"Saved {args.preview}: {summary}")
        return

    # Only remember a calendar after a successful refresh. The clock changes every tick.
    LAST_CALENDAR.unlink(missing_ok=True)
    display(black, red, timestamp if args.scheduled else None)
    if face == "calendar":
        LAST_CALENDAR.write_text(calendar_key)
    print(f"Displayed {face} / {summary}")


if __name__ == "__main__":
    try:
        main()
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"status.py: {error}", file=sys.stderr)
        sys.exit(1)
