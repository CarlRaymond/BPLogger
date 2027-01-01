"""Transtek-style vendor protocol (LifeSense / Greater Goods 0604, service 0x8B09).

Written from the protocol description in casebeer/welch-allyn-bp100-python's
README and source (no code copied; that repo has no license), then adjusted
to what a real Greater Goods 0604 does (record layout, no per-record ack).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from datetime import datetime, timedelta


def uuid16(x: int) -> str:
    return f"0000{x:04x}-0000-1000-8000-00805f9b34fb"


SERVICE = uuid16(0x8B09)
C2S_COMMAND = uuid16(0x8A81)   # write
S2C_COMMAND = uuid16(0x8A82)   # indicate
DATA_READ = uuid16(0x8A90)     # read
DATA_INDICATE = uuid16(0x8A91) # indicate: BP records
DATA_NOTIFY = uuid16(0x8A92)   # notify
SERIAL_NUMBER = uuid16(0x2A25)
MODEL_NUMBER = uuid16(0x2A24)
MANUFACTURER = uuid16(0x2A29)

EPOCH = datetime(2010, 1, 1)   # local time

OP_PASSWORD = 0xA0    # s2c, pairing mode: a0 + password[4]
OP_CHALLENGE = 0xA1   # s2c: a1 + challenge[4]
OP_RESPONSE = 0x20    # c2s: 20 + (password xor challenge)
OP_SET_TIME = 0x02    # c2s: 02 + uint32le seconds since EPOCH
OP_ACK = 0x22         # c2s after each record; s2c 0x22 = about to disconnect


def password_candidates(serial: str) -> list[tuple[str, bytes]]:
    """Passwords derived from the serial number (= BD address, 12 hex digits).

    "LE first4" (serial byte-reversed, first 4 bytes) is what the Greater
    Goods 0604 uses, so it is tried first; the rest are the other rules the
    BP100 client knows.
    """
    be = bytes.fromhex(serial)
    le = be[::-1]
    return [("LE first4", le[:4]), ("LE last4", le[-4:]),
            ("BE first4", be[:4]), ("BE last4", be[-4:])]


def response(password: bytes, challenge: bytes) -> bytes:
    return bytes([OP_RESPONSE]) + bytes(p ^ c for p, c in zip(password, challenge))


def set_time(now: datetime | None = None) -> bytes:
    secs = int(((now or datetime.now()) - EPOCH).total_seconds())
    return bytes([OP_SET_TIME]) + struct.pack("<I", secs)


@dataclass
class Record:
    systolic: int
    diastolic: int
    mean_arterial: int
    measured_at: datetime | None
    pulse: int | None
    user_byte: int | None
    movement: bool
    irregular_pulse: bool
    flags: int
    device_flags: int
    raw_hex: str


def parse_record(data: bytes) -> Record:
    """Record from 0x8A91, as sent by the Greater Goods 0604 (verified against
    the cuff's display): the standard 0x2A35 layout, except the timestamp is a
    uint32le count of seconds since 2010-01-01 local time instead of 7 bytes.

    flags u8 | sys u16 | dia u16 | map u16 | [time u32] | [pulse u16] | [user u8] | [status u16]
    Optional fields follow the standard flag bits (0x02 time, 0x04 pulse,
    0x08 user, 0x10 status); the cuff sends 0x1E, so 16 bytes.
    """
    flags = data[0] if data else 0
    need = 7 + 4 * bool(flags & 0x02) + 2 * bool(flags & 0x04) + bool(flags & 0x08) + 2 * bool(flags & 0x10)
    if len(data) < need:
        raise ValueError(f"record too short ({len(data)} < {need}): {data.hex()}")
    sys_, dia, mean = struct.unpack_from("<HHH", data, 1)
    pos = 7
    when = pulse = user = None
    status = 0
    if flags & 0x02:
        (ts,) = struct.unpack_from("<I", data, pos)
        when = EPOCH + timedelta(seconds=ts)
        pos += 4
    if flags & 0x04:
        (pulse,) = struct.unpack_from("<H", data, pos)
        pos += 2
    if flags & 0x08:
        user = data[pos]
        pos += 1
    if flags & 0x10:
        (status,) = struct.unpack_from("<H", data, pos)
    return Record(sys_, dia, mean, when, pulse, user,
                  movement=bool(status & 0x01), irregular_pulse=bool(status & 0x04),
                  flags=flags, device_flags=status, raw_hex=data.hex())
