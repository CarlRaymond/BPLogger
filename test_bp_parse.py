import struct
import unittest
from datetime import datetime

from bp_parse import parse_measurement, sfloat


def sf(v: int) -> int:  # integer value, exponent 0
    return v & 0x0FFF


class ParseTests(unittest.TestCase):
    def test_sfloat(self):
        self.assertEqual(sfloat(0x0078), 120)
        self.assertEqual(sfloat(0xF4D2), 123.4)  # exponent -1, mantissa 1234
        self.assertIsNone(sfloat(0x07FF))

    def test_full_packet(self):
        flags = 0x1E  # timestamp, pulse, user, status; mmHg
        pkt = bytes([flags]) + struct.pack("<HHH", sf(128), sf(82), sf(97))
        pkt += struct.pack("<HBBBBB", 2026, 12, 27, 8, 15, 30)
        pkt += struct.pack("<H", sf(66)) + bytes([1]) + struct.pack("<H", 0x0004)
        r = parse_measurement(pkt)
        self.assertEqual((r.systolic, r.diastolic, r.mean_arterial), (128, 82, 97))
        self.assertEqual(r.measured_at, datetime(2026, 12, 27, 8, 15, 30))
        self.assertEqual((r.pulse, r.user_id, r.unit), (66, 1, "mmHg"))
        self.assertTrue(r.status["irregular_pulse"])
        self.assertFalse(r.status["cuff_loose"])

    def test_minimal_packet_zero_clock(self):
        pkt = bytes([0x02]) + struct.pack("<HHH", sf(110), sf(70), 0x07FF)
        pkt += bytes(7)  # unset clock
        r = parse_measurement(pkt)
        self.assertEqual((r.systolic, r.diastolic), (110, 70))
        self.assertIsNone(r.mean_arterial)
        self.assertIsNone(r.measured_at)


if __name__ == "__main__":
    unittest.main()
