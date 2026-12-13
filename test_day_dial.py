"""Run with python3 -m unittest. No display driver or GPIO access required."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from PIL import ImageChops

import status
from clock_face import render


class RefreshTests(unittest.TestCase):
    def test_scheduled_1600_and_1605_digits_with_upside_down_mounting(self):
        # Sample the middle of each segment, independently of label fonts.
        segments = {"a": (14, 2), "b": (24, 13), "c": (22, 39),
                    "d": (12, 50), "e": (3, 39), "f": (5, 13),
                    "g": (14, 26)}
        expected = {"1": "bc", "6": "acdefg", "0": "abcdef", "5": "acdfg"}
        for minute, digits in ((0, "1600"), (5, "1605")):
            target = datetime(2026, 12, 13, 16, minute).timestamp()
            with self.subTest(digits=digits), \
                    patch("sys.argv", ["status.py", "--scheduled"]), \
                    patch.object(status, "selected_face", return_value="day-dial"), \
                    patch.object(status, "selected_orientation", return_value=180), \
                    patch.object(status.time, "time", return_value=target - 30), \
                    patch.object(status.socket, "gethostname", return_value="pi"), \
                    patch.object(status, "lan_ipv4", return_value="192.0.2.42"), \
                    patch.object(status, "LAST_CALENDAR"), \
                    patch("clock_face._dial_label"), patch("clock_face._text"), \
                    patch.object(status, "display") as display, patch("builtins.print"):
                status.main()
                black, red, scheduled_target = display.call_args.args
                self.assertEqual(scheduled_target, target)
                self.assertEqual(red.getpixel((194, 64)), 0)  # Rotated red hand hub.
                self.assertEqual(black.getpixel((194, 64)), 255)
                for digit, left in zip(digits, (115, 144, 183, 212)):
                    for segment, (dx, dy) in segments.items():
                        # Both planes must reach the driver in the selected orientation.
                        point = (249 - left - dx, 121 - 24 - dy)
                        self.assertEqual(black.getpixel(point),
                                         0 if segment in expected[digit] else 255,
                                         (digits, digit, segment))
                        self.assertEqual(red.getpixel(point), 255)

    def test_every_five_minutes_including_hour_and_date_rollover(self):
        start = datetime(2026, 12, 13).timestamp()
        for slot in range(289):
            target = start + slot * 300
            for elapsed in (0, 2.5, 18, 30, 31):
                self.assertEqual(status.display_time(target - 30 + elapsed, "day-dial",
                                                     scheduled=True), target)
            self.assertEqual(status.display_time(target - .1, "day-dial", preview=True),
                             target - 300)
            self.assertEqual(status.display_time(target, "day-dial", preview=True), target)

    def test_dst_transitions(self):
        zone = ZoneInfo("America/New_York")
        for day, expected in [("2026-03-08", "03:00 -0400"), ("2026-11-01", "01:00 -0500")]:
            before = datetime.fromisoformat(day + "T01:59:30").replace(tzinfo=zone)
            target = status.display_time(before.timestamp(), "day-dial", scheduled=True)
            self.assertEqual(datetime.fromtimestamp(target, zone).strftime("%H:%M %z"), expected)

    def test_wait_for_panel_start_and_skip_wait_if_late(self):
        driver = Mock()
        epd = driver.epd2in13b_V4.EPD.return_value
        epd.init.return_value = 0
        with patch.dict("sys.modules", waveshare_epd=driver), patch.object(status, "signal"), \
                patch.object(status, "time") as clock, patch("builtins.print"):
            for now in (272.5, 296):
                clock.time.side_effect = [now, 300]
                status.display("black", "red", target=300)
                clock.sleep.assert_called_with(max(0, 300 - status.REFRESH_SECONDS - now))
            self.assertEqual(epd.display.call_count, 2)
            self.assertEqual(epd.sleep.call_count, 2)


class DialTests(unittest.TestCase):
    def test_all_images_are_distinct_and_ink_never_overlaps(self):
        start = datetime(2026, 12, 13)
        readouts = set()
        for minute in range(0, 1440, 5):
            when = start + timedelta(minutes=minute)
            black, red = render(when, "pi", "198.51.100.254", "day-dial")
            for plane in (black, red):
                self.assertEqual((plane.mode, plane.size), ("1", (250, 122)))
                self.assertEqual(plane.getextrema(), (0, 255))
            self.assertEqual(ImageChops.logical_or(black, red).getextrema(), (255, 255))
            readouts.add(black.crop((115, 24, 242, 77)).tobytes())
        self.assertEqual(len(readouts), 288)

    def test_hands_turn_independently(self):
        for hour, tip in [(0, (55, 73)), (6, (36, 54)), (12, (55, 35)), (18, (74, 54))]:
            when = datetime(2026, 12, 13, hour)
            _, red = render(when, "pi", "192.0.2.42", "day-dial")
            self.assertEqual(red.getpixel(tip), 0)
        for minute, tip in [(0, (55, 24)), (5, (70, 28)), (15, (85, 54)), (30, (55, 84)),
                            (45, (25, 54))]:
            when = datetime(2026, 12, 13, 16, minute)
            black, _ = render(when, "pi", "192.0.2.42", "day-dial")
            self.assertEqual(black.getpixel(tip), 0)

    def test_date_and_ip_are_independent(self):
        when = datetime(2026, 12, 13, 16, 5)
        first, _ = render(when, "pi", "192.0.2.42", "day-dial")
        tomorrow, _ = render(when + timedelta(days=1), "pi", "192.0.2.42", "day-dial")
        offline, _ = render(when, "pi", "No IPv4 address", "day-dial")
        date_box = ImageChops.difference(first, tomorrow).getbbox()
        ip_box = ImageChops.difference(first, offline).getbbox()
        self.assertGreaterEqual(min(date_box[1], ip_box[1]), 110)
        self.assertLess(date_box[2], ip_box[0])
