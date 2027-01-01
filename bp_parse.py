"""Decode the standard Bluetooth Blood Pressure Measurement characteristic (0x2A35).

Reference: Bluetooth SIG Blood Pressure Service 1.1 / GATT Specification Supplement.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from datetime import datetime

BPS_SERVICE = "00001810-0000-1000-8000-00805f9b34fb"
BP_MEASUREMENT = "00002a35-0000-1000-8000-00805f9b34fb"
BP_FEATURE = "00002a49-0000-1000-8000-00805f9b34fb"
DEVICE_TIME = "00002a08-0000-1000-8000-00805f9b34fb"  # Date Time, often writable on cuffs

# SFLOAT reserved mantissa values
_SFLOAT_SPECIAL = {0x07FF: None, 0x0800: None, 0x07FE: float("inf"),
                   0x0802: float("-inf"), 0x0801: None}


def sfloat(raw: int) -> float | None:
    """IEEE-11073 16-bit SFLOAT: 4-bit signed exponent, 12-bit signed mantissa."""
    mantissa = raw & 0x0FFF
    if mantissa in _SFLOAT_SPECIAL:
        return _SFLOAT_SPECIAL[mantissa]
    exponent = raw >> 12
    if exponent >= 8:
        exponent -= 16
    if mantissa >= 0x800:
        mantissa -= 0x1000
    value = mantissa * (10.0 ** exponent)
    return round(value, max(0, -exponent))


@dataclass
class Reading:
    systolic: float | None
    diastolic: float | None
    mean_arterial: float | None
    unit: str
    measured_at: datetime | None = None
    pulse: float | None = None
    user_id: int | None = None
    status: dict[str, object] = field(default_factory=dict)
    raw_hex: str = ""


def parse_measurement(data: bytes) -> Reading:
    if len(data) < 7:
        raise ValueError(f"packet too short ({len(data)} bytes): {data.hex()}")
    flags = data[0]
    pos = 1
    sys_, dia, mean = struct.unpack_from("<HHH", data, pos)
    pos += 6
    r = Reading(sfloat(sys_), sfloat(dia), sfloat(mean),
                unit="kPa" if flags & 0x01 else "mmHg", raw_hex=data.hex())

    if flags & 0x02:  # timestamp
        year, month, day, hour, minute, second = struct.unpack_from("<HBBBBB", data, pos)
        pos += 7
        try:
            r.measured_at = datetime(year, month, day, hour, minute, second)
        except ValueError:
            r.measured_at = None  # device clock not set (zeros)
    if flags & 0x04:  # pulse rate
        (p,) = struct.unpack_from("<H", data, pos)
        pos += 2
        r.pulse = sfloat(p)
    if flags & 0x08:  # user id (0xFF = unknown)
        uid = data[pos]
        pos += 1
        r.user_id = None if uid == 0xFF else uid
    if flags & 0x10:  # measurement status
        (st,) = struct.unpack_from("<H", data, pos)
        pos += 2
        r.status = {
            "body_movement": bool(st & 0x0001),
            "cuff_loose": bool(st & 0x0002),
            "irregular_pulse": bool(st & 0x0004),
            "pulse_range": {0: "ok", 1: "high", 2: "low", 3: "reserved"}[(st >> 3) & 0x3],
            "improper_position": bool(st & 0x0020),
        }
    return r
