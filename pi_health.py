"""Read local Raspberry Pi health sensors without invoking external commands."""

from dataclasses import dataclass
from pathlib import Path
import shutil
from typing import Optional


@dataclass
class Health:
    cpu_c: Optional[float]
    free_gib: Optional[float]
    wifi_dbm: Optional[int]


def _cpu_temperature():
    try:
        return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text().strip()) / 1000
    except (OSError, ValueError):
        return None


def _free_space():
    try:
        return shutil.disk_usage("/").free / (1024 ** 3)
    except (OSError, ValueError):
        return None


def _wifi_signal():
    try:
        for line in Path("/proc/net/wireless").read_text().splitlines():
            interface, separator, values = line.partition(":")
            if separator and interface.strip() == "wlan0":
                fields = values.split()
                link = float(fields[1])
                signal = int(fields[2].rstrip("."))
                # A disconnected interface may report zero or -256 as its level.
                return signal if link > 0 and -127 <= signal < 0 else None
    except (OSError, ValueError, IndexError):
        pass
    return None


def read_health() -> Health:
    """Return each available measurement; unavailable sensors remain None."""
    return Health(_cpu_temperature(), _free_space(), _wifi_signal())
