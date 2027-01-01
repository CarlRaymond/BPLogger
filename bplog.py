"""Wait for your cuff, pull its new readings, append them to a CSV.

  python bplog.py                 # keep running; sync after every measurement
  python bplog.py --once          # exit after one sync

Needs bp_config.json: run `python setup_device.py` once first.

The cuff sends only readings it hasn't uploaded yet, oldest first, then hangs
up. Each user's rows are appended to their own file, readings_user1.csv,
readings_user2.csv, ... (duplicates skipped); raw packets go to bplog_raw.txt.
"""

import argparse
import asyncio
import csv
from datetime import datetime
from pathlib import Path

FIELDS = ["measured_at", "user", "systolic", "diastolic", "mean_arterial", "pulse",
          "irregular_pulse", "body_movement", "received_at", "raw_hex"]


def key(row: dict) -> tuple:
    return (str(row["measured_at"]), str(row["user"]), str(row["systolic"]),
            str(row["diastolic"]), str(row["pulse"]))


def to_row(r) -> dict:
    return {
        "measured_at": r.measured_at.isoformat(sep=" ") if r.measured_at else "",
        "user": "" if r.user_byte is None else r.user_byte,
        "systolic": r.systolic, "diastolic": r.diastolic, "mean_arterial": r.mean_arterial,
        "pulse": "" if r.pulse is None else r.pulse,
        "irregular_pulse": r.irregular_pulse, "body_movement": r.movement,
        "received_at": datetime.now().isoformat(sep=" ", timespec="seconds"),
        "raw_hex": r.raw_hex,
    }


def save(rows: list[dict], path: Path) -> int:
    seen = set()
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            seen = {key(r) for r in csv.DictReader(f)}
    new = []
    for r in rows:
        if key(r) not in seen:
            seen.add(key(r))
            new.append(r)
    header = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if header:
            w.writeheader()
        w.writerows(new)
    return len(new)


def csv_for_user(pattern: str, user) -> Path:
    """readings_user{user}.csv -> readings_user1.csv; no user id -> ..._userunknown.csv."""
    return Path(pattern.format(user="unknown" if user in (None, "") else user))


def save_by_user(rows: list[dict], pattern: str) -> dict[Path, int]:
    """Append each user's rows to their own CSV. Returns new-row count per file."""
    by_file: dict[Path, list[dict]] = {}
    for r in rows:
        by_file.setdefault(csv_for_user(pattern, r["user"]), []).append(r)
    return {path: save(rs, path) for path, rs in by_file.items()}


async def main_async(a, cfg: dict) -> None:
    from bleak import BleakScanner

    import transtek as T
    from cuff import session_with_retries

    password = bytes.fromhex(cfg["password"])
    while True:
        print("Waiting for the cuff (take a measurement) ...")
        dev = await BleakScanner.find_device_by_address(cfg["address"], timeout=None)
        print(f"Found {dev.name or dev.address}, syncing ...")
        try:
            res = await session_with_retries(dev, lambda _serial: password, quiet=a.quiet)
            rows = []
            for raw in res.records:
                try:
                    r = T.parse_record(raw)
                except ValueError as e:
                    print(f"  ! {e}")
                    continue
                rows.append(to_row(r))
                print(f"  {r.measured_at}  {r.systolic}/{r.diastolic}  pulse {r.pulse}  user {r.user_byte}")
            written = save_by_user(rows, a.csv)
            print(f"Received {len(rows)}" + "".join(f"; {n} new to {p}" for p, n in written.items()))
        except Exception as e:  # noqa: BLE001 - keep the logger alive
            print(f"Sync failed: {e.__class__.__name__}: {e}")
        if a.once:
            return
        await asyncio.sleep(10)  # let the cuff stop advertising


def main() -> None:
    import config
    from bleak.exc import BleakBluetoothNotAvailableError

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(config.DEFAULT_PATH), help="device config from setup_device.py")
    ap.add_argument("--csv", default="readings_user{user}.csv",
                    help="output file per user; {user} becomes the user number (default: %(default)s)")
    ap.add_argument("--quiet", type=float, default=10, help="seconds with no data before disconnecting")
    ap.add_argument("--once", action="store_true", help="exit after one sync")
    a = ap.parse_args()
    cfg = config.load(Path(a.config))
    try:
        asyncio.run(main_async(a, cfg))
    except KeyboardInterrupt:
        pass
    except BleakBluetoothNotAvailableError as e:
        raise SystemExit(f"Bluetooth unavailable: {e.args[0]}")


if __name__ == "__main__":
    main()
