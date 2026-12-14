"""Small offline almanac for a clock, using a level, unobstructed sea horizon.

Solar position: Meeus / NOAA, including equation of time and -0.833° horizon:
https://gml.noaa.gov/grad/solcalc/calcdetails.html
https://gml.noaa.gov/grad/solcalc/solareqns.PDF
Moon: leading longitude terms of Meeus, Astronomical Algorithms, ch. 47.
Phase is longitude elongation, not illuminated fraction or mean lunar age:
https://aa.usno.navy.mil/faq/moon_phases
These are clock estimates, not navigation or terrain/weather predictions.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from math import asin, cos, degrees, floor, isfinite, radians, sin, tan
from typing import Optional


@dataclass(frozen=True)
class Sky:
    sunrise: Optional[datetime]
    sunset: Optional[datetime]
    phase: float
    polar_day: bool = False


def _centuries(stamp):
    return (stamp / 86400 + 2440587.5 - 2451545.0) / 36525


def _sun(stamp):
    """Apparent ecliptic longitude, declination, equation of time (minutes)."""
    t = _centuries(stamp)
    longitude = radians((280.46646 + t * (36000.76983 + .0003032 * t)) % 360)
    anomaly = radians(357.52911 + t * (35999.05029 - .0001537 * t))
    eccentricity = .016708634 - t * (.000042037 + .0000001267 * t)
    center = ((1.914602 - t * (.004817 + .000014 * t)) * sin(anomaly)
              + (.019993 - .000101 * t) * sin(2 * anomaly)
              + .000289 * sin(3 * anomaly))
    omega = radians(125.04 - 1934.136 * t)
    apparent = longitude + radians(center - .00569 - .00478 * sin(omega))
    obliquity = radians(23 + (26 + (21.448 - t * (46.815 + t * (.00059 - .001813 * t))) / 60) / 60
                         + .00256 * cos(omega))
    declination = asin(sin(obliquity) * sin(apparent))
    y = tan(obliquity / 2) ** 2
    equation = 4 * degrees(y * sin(2 * longitude) - 2 * eccentricity * sin(anomaly)
                           + 4 * eccentricity * y * sin(anomaly) * cos(2 * longitude)
                           - .5 * y * y * sin(4 * longitude)
                           - 1.25 * eccentricity ** 2 * sin(2 * anomaly))
    return apparent, declination, equation


# D, solar anomaly M, lunar anomaly M', latitude argument F, longitude µdegrees.
# The dominant 20 periodic terms retain evection, variation and annual effects.
_LUNAR_TERMS = (
    (0, 0, 1, 0, 6288774), (2, 0, -1, 0, 1274027),
    (2, 0, 0, 0, 658314), (0, 0, 2, 0, 213618),
    (0, 1, 0, 0, -185116), (0, 0, 0, 2, -114332),
    (2, 0, -2, 0, 58793), (2, -1, -1, 0, 57066),
    (2, 0, 1, 0, 53322), (2, -1, 0, 0, 45758),
    (0, 1, -1, 0, -40923), (1, 0, 0, 0, -34720),
    (0, 1, 1, 0, -30383), (2, 0, 0, -2, 15327),
    (0, 0, 1, 2, -12528), (0, 0, 1, -2, 10980),
    (4, 0, -1, 0, 10675), (0, 0, 3, 0, 10034),
    (4, 0, -2, 0, 8548), (2, 1, -1, 0, -7888),
)


def _phase(stamp):
    # UTC in place of TT is ample for the few-arcminute accuracy needed here.
    t = _centuries(stamp)
    mean = 218.3164477 + 481267.88123421 * t - .0015786 * t * t + t ** 3 / 538841 - t ** 4 / 65194000
    d = radians(297.8501921 + 445267.1114034 * t - .0018819 * t * t + t ** 3 / 545868 - t ** 4 / 113065000)
    m = radians(357.5291092 + 35999.0502909 * t - .0001536 * t * t + t ** 3 / 24490000)
    lunar = radians(134.9633964 + 477198.8675055 * t + .0087414 * t * t + t ** 3 / 69699 - t ** 4 / 14712000)
    f = radians(93.2720950 + 483202.0175233 * t - .0036539 * t * t - t ** 3 / 3526000 + t ** 4 / 863310000)
    e = 1 - .002516 * t - .0000074 * t * t
    correction = sum(coefficient * e ** abs(b) * sin(a * d + b * m + c * lunar + k * f)
                     for a, b, c, k, coefficient in _LUNAR_TERMS) / 1e6
    correction += (.003958 * sin(radians(119.75 + 131.849 * t))
                   + .001962 * sin(radians(mean) - f)
                   + .000318 * sin(radians(53.09 + 479264.29 * t)))
    moon = mean + correction - .00478 * sin(radians(125.04 - 1934.136 * t))
    return ((moon - degrees(_sun(stamp)[0])) % 360) / 360


def sky_at(when: datetime, latitude: float, longitude: float) -> Sky:
    """Events on when's local date; north/east positive, coordinates in degrees.

    Aware inputs retain their zone; naive inputs use the system's local zone,
    including its DST rules. Events are rounded to the nearest minute. None
    means that event does not occur that day; polar_day distinguishes all-day
    light from all-day darkness when both events are absent.
    """
    if not isfinite(latitude) or not -90 <= latitude <= 90:
        raise ValueError("Latitude must be between -90 and 90 degrees")
    if not isfinite(longitude) or not -180 <= longitude <= 180:
        raise ValueError("Longitude must be between -180 and 180 degrees")
    midnight = datetime.combine(when.date(), time.min, tzinfo=when.tzinfo)
    start, end = midnight.timestamp(), (midnight + timedelta(days=1)).timestamp()
    lat = radians(latitude)

    def altitude(stamp):
        _, declination, equation = _sun(stamp)
        hour_angle = radians((stamp % 86400 / 60 + equation + 4 * longitude) / 4 - 180)
        return (sin(lat) * sin(declination) + cos(lat) * cos(declination) * cos(hour_angle)
                - sin(radians(-.833)))

    # Include solar extrema as well as hourly points, so even a very short polar
    # day/night is bracketed. Each evaluation updates declination and equation of
    # time; bisection refines the crossings to substantially less than a minute.
    samples = [start - 3600 + i * 3600 for i in range(int((end - start) / 3600) + 3)]
    samples += [end, end + 3600]
    points = sorted(set(samples))
    values = [altitude(stamp) for stamp in points]
    for i in range(1, len(points) - 1):
        peak = values[i] > values[i - 1] and values[i] > values[i + 1]
        trough = values[i] < values[i - 1] and values[i] < values[i + 1]
        if peak or trough:
            low, high = points[i - 1], points[i + 1]
            for _ in range(24):
                a, b = (2 * low + high) / 3, (low + 2 * high) / 3
                if (altitude(a) < altitude(b)) == peak:
                    low = a
                else:
                    high = b
            samples.append((low + high) / 2)
    points = sorted(set([start, end] + [s for s in samples if start < s < end]))
    sunrise = sunset = None
    continuously_light = True
    previous = altitude(points[0])
    for low, high in zip(points, points[1:]):
        current = altitude(high)
        continuously_light &= previous > 0 and current > 0
        if (previous > 0) != (current > 0):
            rising = current > previous
            left, right = low, high
            while right - left > .1:
                middle = (left + right) / 2
                if (altitude(middle) > 0) == (previous > 0):
                    left = middle
                else:
                    right = middle
            event = (left + right) / 2
            if start <= event < end:
                local = datetime.fromtimestamp(floor((event + 30) / 60) * 60, when.tzinfo)
                if rising:
                    sunrise = local
                else:
                    sunset = local
        previous = current
    return Sky(sunrise, sunset, _phase(when.timestamp()), continuously_light)
