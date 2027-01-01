import csv
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bplog
import transtek as T

# Made-up records (user 2, then user 1).
U2 = "1e780050005d00087df21e4000020400"
U1 = "1e8700580068005c63f41e4700010100"


def row(hexstr: str) -> dict:
    return bplog.to_row(T.parse_record(bytes.fromhex(hexstr)))


class PerUserFiles(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmp = tempfile.TemporaryDirectory()
        os.chdir(self._tmp.name)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def test_split_by_user_and_dedupe(self):
        pattern = "readings_user{user}.csv"
        written, _ = bplog.save_or_hold([row(U2), row(U1), row(U2)], pattern)
        self.assertEqual(written, {Path("readings_user2.csv"): 1, Path("readings_user1.csv"): 1})
        # Same readings again: nothing new.
        again, _ = bplog.save_or_hold([row(U1), row(U2)], pattern)
        self.assertEqual(sum(again.values()), 0)
        with open("readings_user2.csv", newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([(r["systolic"], r["user"]) for r in rows], [("120", "2")])

    def test_locked_file_is_held_then_saved(self):
        pattern = "readings_user{user}.csv"
        real_save = bplog.save

        def locked(rows, path):
            if path == Path("readings_user2.csv"):
                raise PermissionError("locked")
            return real_save(rows, path)

        with mock.patch.object(bplog, "save", locked):
            written, errors = bplog.save_or_hold([row(U2), row(U1)], pattern)
        self.assertEqual(written, {Path("readings_user1.csv"): 1})
        self.assertEqual(list(errors), [Path("readings_user2.csv")])
        self.assertEqual(len(bplog.load_pending()), 1)

        written, errors = bplog.save_or_hold([], pattern)
        self.assertEqual((written, errors), ({Path("readings_user2.csv"): 1}, {}))
        self.assertFalse(bplog.PENDING.exists())

    def test_unknown_user(self):
        self.assertEqual(bplog.csv_for_user("readings_user{user}.csv", ""), Path("readings_userunknown.csv"))


if __name__ == "__main__":
    unittest.main()
