"""Sun & Moon CLI/workflow regressions; no network, GPIO or display driver."""

from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

import status


class SunIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        directory = self.stack.enter_context(TemporaryDirectory())
        self.directory = Path(directory)
        for name, filename in (("FACE_FILE", ".face"), ("LOCATION_FILE", ".location"),
                               ("ORIENTATION_FILE", ".orientation"),
                               ("LAST_CALENDAR", ".last-calendar")):
            self.stack.enter_context(patch.object(status, name, self.directory / filename))
        self.address = self.stack.enter_context(patch.object(status, "lan_ipv4", return_value="192.0.2.42"))
        self.stack.enter_context(patch.object(status.socket, "gethostname", return_value="zero-hat"))
        self.display = self.stack.enter_context(patch.object(status, "display"))
        self.stack.enter_context(patch("builtins.print"))

    def main(self, *arguments):
        with patch("sys.argv", ["status.py", *arguments]):
            status.main()

    def test_face_and_location_save_together_without_hardware(self):
        self.main("--set-face", "sun-moon", "--location=42.36,-71.06")
        self.assertEqual(status.selected_face(), "sun-moon")
        self.assertEqual(status.selected_location(), (42.36, -71.06))
        self.address.assert_not_called()
        self.display.assert_not_called()

    def test_location_alone_and_existing_location_reuse(self):
        self.main("--location=-33.86,151.21")
        self.assertEqual(status.selected_location(), (-33.86, 151.21))
        self.assertEqual(status.selected_face(), "day-dial")
        self.main("--set-face", "sun-moon")
        self.assertEqual(status.selected_location(), (-33.86, 151.21))
        self.assertEqual(status.ROTATION, ("clock", "calendar", "health"))
        self.address.assert_not_called()
        self.display.assert_not_called()

    def test_invalid_location_changes_no_setting(self):
        self.main("--set-face", "clock", "--location=42.36,-71.06", "--set-orientation", "180")
        before = {path.name: path.read_bytes() for path in self.directory.iterdir()}
        invalid = ("", "42", "42,-71,0", "nan,0", "0,inf", "1e309,0", "90.01,0",
                   "0,-180.01", "42;echo,0", "42,$(id)", "42, 0", "42,0\n")
        for value in invalid:
            with self.subTest(value=value), patch("sys.stderr"):
                with self.assertRaises(SystemExit) as error:
                    self.main("--set-face", "sun-moon", "--set-orientation", "0", "--location=" + value)
                self.assertEqual(error.exception.code, 2)
            self.assertEqual({path.name: path.read_bytes() for path in self.directory.iterdir()}, before)

    def test_coordinate_boundaries_and_scientific_notation(self):
        for value, expected in (("-90,180", (-90, 180)), ("90,-180", (90, -180)),
                                ("-3.386e1,1.5121e2", (-33.86, 151.21))):
            self.assertEqual(status.parse_location(value), expected)

    def test_scheduled_face_uses_same_slot_sky_and_saved_rotation(self):
        self.main("--set-face", "sun-moon", "--location=42.36,-71.06", "--set-orientation", "180")
        black, red = Image.new("1", (250, 122), 255), Image.new("1", (250, 122), 255)
        black.putpixel((1, 2), 0)
        red.putpixel((3, 4), 0)
        target = datetime(2026, 12, 13, 14, 5).timestamp()
        sky = object()
        with patch.object(status.time, "time", return_value=target - 30), \
                patch.object(status, "sky_at", return_value=sky) as calculate, \
                patch.object(status, "render_sun_moon", return_value=(black, red)) as render:
            self.main("--scheduled")
        when = datetime.fromtimestamp(target)
        calculate.assert_called_once_with(when, 42.36, -71.06)
        render.assert_called_once_with(when, "192.0.2.42", sky)
        output_black, output_red, scheduled_target = self.display.call_args.args
        self.assertEqual(scheduled_target, target)
        self.assertEqual(output_black.getpixel((248, 119)), 0)
        self.assertEqual(output_red.getpixel((246, 117)), 0)

    def test_preview_location_override_is_not_saved(self):
        self.main("--set-face", "sun-moon", "--location=42.36,-71.06")
        before = status.LOCATION_FILE.read_bytes()
        planes = Image.new("1", (250, 122), 255), Image.new("1", (250, 122), 255)
        with patch.object(status, "sky_at") as calculate, \
                patch.object(status, "render_sun_moon", return_value=planes):
            self.main("--location=-33.86,151.21", "--preview", str(self.directory / "preview.png"))
        self.assertEqual(calculate.call_args.args[1:], (-33.86, 151.21))
        self.assertEqual(status.LOCATION_FILE.read_bytes(), before)
        self.assertTrue((self.directory / "preview.png").exists())
        self.display.assert_not_called()

    def test_unconfigured_preview_uses_no_fictitious_location(self):
        self.main("--set-face", "sun-moon")
        planes = Image.new("1", (250, 122), 255), Image.new("1", (250, 122), 255)
        with patch.object(status, "sky_at") as calculate, \
                patch.object(status, "render_sun_moon", return_value=planes) as render:
            self.main("--preview", str(self.directory / "preview.png"))
        calculate.assert_not_called()
        self.assertIsNone(render.call_args.args[2])
        self.assertFalse(status.LOCATION_FILE.exists())

    def test_preview_override_does_not_create_location(self):
        self.main("--set-face", "sun-moon")
        planes = Image.new("1", (250, 122), 255), Image.new("1", (250, 122), 255)
        with patch.object(status, "sky_at"), \
                patch.object(status, "render_sun_moon", return_value=planes):
            self.main("--location=42.36,-71.06", "--preview", str(self.directory / "preview.png"))
        self.assertFalse(status.LOCATION_FILE.exists())

    def test_five_minute_slot_does_not_round_preview_early(self):
        target = datetime(2026, 12, 13, 14, 5).timestamp()
        self.assertEqual(status.display_time(target - .1, "sun-moon", preview=True), target - 300)
        self.assertEqual(status.display_time(target, "sun-moon", preview=True), target)
        self.assertEqual(status.display_time(target - 30, "sun-moon", scheduled=True), target)


if __name__ == "__main__":
    unittest.main()
