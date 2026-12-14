"""Solar dial rendering checks; no hardware, network or astronomy dependency."""

from datetime import datetime
from types import SimpleNamespace
import unittest

from PIL import Image, ImageChops, ImageDraw

from sun_moon import _daylight_hours, _moon, _phase_name, render_sun_moon


class SunMoonTests(unittest.TestCase):
    def setUp(self):
        self.when = datetime(2026, 12, 13, 9, 30)
        self.sky = SimpleNamespace(sunrise=self.when.replace(hour=7, minute=7),
                                   sunset=self.when.replace(hour=16, minute=13),
                                   phase=.14, polar_day=False)

    def test_planes_are_panel_sized_and_never_request_both_inks(self):
        scenarios = [None, self.sky,
                     SimpleNamespace(sunrise=None, sunset=None, phase=.5, polar_day=True),
                     SimpleNamespace(sunrise=None, sunset=None, phase=0, polar_day=False),
                     SimpleNamespace(sunrise=None, sunset=self.sky.sunset, phase=.75, polar_day=False),
                     SimpleNamespace(sunrise=self.sky.sunrise, sunset=None, phase=.25, polar_day=False)]
        for sky in scenarios:
            for hour in (0, 6, 12, 18, 23):
                with self.subTest(sky=sky, hour=hour):
                    black, red = render_sun_moon(self.when.replace(hour=hour), '192.0.2.42', sky)
                    self.assertEqual((black.mode, red.mode), ('1', '1'))
                    self.assertEqual((black.size, red.size), ((250, 122), (250, 122)))
                    self.assertEqual(ImageChops.lighter(black, red).getextrema(), (255, 255))

    def test_solar_pointer_makes_one_turn_per_day_and_keeps_moon_clear(self):
        faces = [render_sun_moon(self.when.replace(hour=hour, minute=0), '192.0.2.42', self.sky)
                 for hour in (0, 6, 12, 18)]
        # Unlike a conventional clock, noon and midnight point in opposite directions.
        self.assertNotEqual(faces[0][0].crop((15, 12, 94, 91)).tobytes(),
                            faces[2][0].crop((15, 12, 94, 91)).tobytes())
        for black, red in faces[1:]:
            self.assertEqual(black.crop((36, 33, 73, 70)).tobytes(),
                             faces[0][0].crop((36, 33, 73, 70)).tobytes())
        # At noon the sun is red above; at midnight a hollow black marker is below.
        self.assertEqual(faces[2][1].getpixel((54, 16)), 0)
        self.assertEqual(faces[0][0].getpixel((54, 83)), 0)
        self.assertEqual(faces[0][0].getpixel((54, 85)), 255)

    def test_moon_illumination_has_correct_waxing_and_waning_sides(self):
        for phase, left, right in ((0, 255, 255), (.25, 255, 0),
                                   (.5, 0, 0), (.75, 0, 255)):
            ink = Image.new('1', (110, 100))
            _moon(ImageDraw.Draw(ink), phase)
            with self.subTest(phase=phase):
                self.assertEqual(ink.getpixel((46, 51)), left)
                self.assertEqual(ink.getpixel((62, 51)), right)
        self.assertEqual(_phase_name(.14), 'WAXING CRESCENT')
        self.assertEqual(_phase_name(.86), 'WANING CRESCENT')
        self.assertEqual(_phase_name(1), 'NEW MOON')

    def test_partial_and_polar_days_have_explicit_intervals(self):
        self.assertAlmostEqual(_daylight_hours(self.sky)[0], 7 + 7 / 60)
        self.assertAlmostEqual(_daylight_hours(self.sky)[1], 16 + 13 / 60)
        self.sky.sunrise = self.sky.sunset = None
        self.assertIsNone(_daylight_hours(self.sky))
        self.sky.polar_day = True
        self.assertEqual(_daylight_hours(self.sky), (0, 24))
        self.sky.polar_day = False
        self.sky.sunrise = self.when.replace(hour=18, minute=0)
        self.sky.sunset = self.when.replace(hour=6, minute=0)
        self.assertEqual(_daylight_hours(self.sky), (18, 30))

    def test_footer_keeps_date_and_address_independent(self):
        first = render_sun_moon(self.when, '192.0.2.42', self.sky)[0]
        other_ip = render_sun_moon(self.when, '198.51.100.200', self.sky)[0]
        other_day = render_sun_moon(self.when.replace(day=14), '192.0.2.42', self.sky)[0]
        self.assertEqual(first.crop((0, 111, 122, 122)).tobytes(),
                         other_ip.crop((0, 111, 122, 122)).tobytes())
        self.assertEqual(first.crop((125, 111, 250, 122)).tobytes(),
                         other_day.crop((125, 111, 250, 122)).tobytes())
        self.assertNotEqual(first.crop((0, 111, 122, 122)).tobytes(),
                            other_day.crop((0, 111, 122, 122)).tobytes())


if __name__ == '__main__':
    unittest.main()
