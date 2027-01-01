"""Protocol tests. All packets, serials and passwords here are made up, built
in the format verified against a real Greater Goods 0604."""

import unittest
from datetime import datetime

import transtek as T


class TranstekTests(unittest.TestCase):
    def test_record(self):
        r = T.parse_record(bytes.fromhex("1e780050005d00087df21e4000020400"))
        self.assertEqual((r.systolic, r.diastolic, r.mean_arterial), (120, 80, 93))
        self.assertEqual((r.pulse, r.user_byte), (64, 2))
        self.assertEqual(r.measured_at, datetime(2026, 6, 15, 8, 30))
        self.assertTrue(r.irregular_pulse)
        self.assertFalse(r.movement)

    def test_record_movement_flag(self):
        r = T.parse_record(bytes.fromhex("1e8700580068005c63f41e4700010100"))
        self.assertEqual((r.systolic, r.diastolic, r.pulse), (135, 88, 71))
        self.assertEqual(r.measured_at, datetime(2026, 6, 16, 19, 5))
        self.assertTrue(r.movement)
        self.assertFalse(r.irregular_pulse)

    def test_short_record(self):
        with self.assertRaises(ValueError):
            T.parse_record(bytes.fromhex("1e7800"))

    def test_password_candidates(self):
        c = T.password_candidates("A1B2C3D4E5F6")
        self.assertEqual([(l, p.hex()) for l, p in c],
                         [("LE first4", "f6e5d4c3"), ("LE last4", "d4c3b2a1"),
                          ("BE first4", "a1b2c3d4"), ("BE last4", "c3d4e5f6")])

    def test_response(self):
        self.assertEqual(T.response(bytes.fromhex("f6e5d4c3"), bytes.fromhex("12340000")).hex(),
                         "20e4d1d4c3")

    def test_set_time(self):
        self.assertEqual(T.set_time(datetime(2010, 1, 1, 0, 1, 0)).hex(), "023c000000")


if __name__ == "__main__":
    unittest.main()
