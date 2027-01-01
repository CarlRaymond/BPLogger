"""Wait for your cuff, pull its new readings, append them to a CSV.

  python bplog.py                 # keep running; sync after every measurement
  python bplog.py --once          # exit after one sync

Needs bp_config.json: run `python setup_device.py` once first.

The cuff sends only readings it hasn't uploaded yet, oldest first, then hangs
up. Each user's rows are appended to their own file, readings_user1.csv,
readings_user2.csv, ... (duplicates skipped); raw packets go to bplog_raw.txt.

If a CSV can't be written (e.g. it's open in Excel), its rows are kept in
pending_readings.json and retried until they're saved. Messages also go to
bplog.log, so it can run without a console (pythonw.exe).
"""

import argparse
import asyncio
import csv
import json
import logging
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

FIELDS = ["measured_at", "user", "systolic", "diastolic", "mean_arterial", "pulse",
          "irregular_pulse", "body_movement", "received_at", "raw_hex"]
PENDING = Path("pending_readings.json")
LOG_FILE = Path("bplog.log")
RETRY_SECONDS = 30

log = logging.getLogger("bplog")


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


def load_pending() -> list[dict]:
    return json.loads(PENDING.read_text(encoding="utf-8")) if PENDING.exists() else []


def write_pending(rows: list[dict]) -> None:
    if not rows:
        PENDING.unlink(missing_ok=True)
        return
    tmp = PENDING.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    tmp.replace(PENDING)


def save_or_hold(rows: list[dict], pattern: str) -> tuple[dict[Path, int], dict[Path, OSError]]:
    """Append each user's rows, plus any held rows, to their own CSV.

    The cuff never resends a reading, so rows go to PENDING before the CSVs are
    touched and leave it only once saved. Returns new-row counts and errors per file.
    """
    todo = load_pending() + rows
    if not todo:
        return {}, {}
    write_pending(todo)
    by_file: dict[Path, list[dict]] = {}
    for r in todo:
        by_file.setdefault(csv_for_user(pattern, r["user"]), []).append(r)
    written, errors, held = {}, {}, []
    for path, rs in by_file.items():
        try:
            written[path] = save(rs, path)
        except OSError as e:
            errors[path] = e
            held += rs
    write_pending(held)
    return written, errors


async def retry_pending(pattern: str) -> None:
    while True:
        await asyncio.sleep(RETRY_SECONDS)
        try:
            written, _ = save_or_hold([], pattern)
            for p, n in written.items():
                log.info(f"Saved held readings: {n} new to {p}")
        except Exception:  # noqa: BLE001 - keep retrying
            log.exception("Retrying held readings failed")


def setup_logging() -> None:
    handler = RotatingFileHandler(LOG_FILE, maxBytes=500_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(handler)
    if sys.stdout is not None:  # None under pythonw.exe
        log.addHandler(logging.StreamHandler(sys.stdout))
    log.setLevel(logging.INFO)


async def main_async(a, cfg: dict) -> None:
    from bleak import BleakScanner

    import transtek as T
    from cuff import session_with_retries

    password = bytes.fromhex(cfg["password"])
    retry = asyncio.create_task(retry_pending(a.csv))  # noqa: F841 - keep a reference
    while True:
        log.info("Waiting for the cuff (take a measurement) ...")
        dev = await BleakScanner.find_device_by_address(cfg["address"], timeout=None)
        log.info(f"Found {dev.name or dev.address}, syncing ...")
        try:
            res = await session_with_retries(dev, lambda _serial: password, quiet=a.quiet)
            rows = []
            for raw in res.records:
                try:
                    r = T.parse_record(raw)
                except ValueError as e:
                    log.warning(f"  ! {e}")
                    continue
                rows.append(to_row(r))
                log.info(f"  {r.measured_at}  {r.systolic}/{r.diastolic}  pulse {r.pulse}  user {r.user_byte}")
            written, errors = save_or_hold(rows, a.csv)
            log.info(f"Received {len(rows)}" + "".join(f"; {n} new to {p}" for p, n in written.items()))
            for p, e in errors.items():
                log.warning(f"Can't write {p} ({e}). Is it open in Excel? Readings held; will retry.")
        except Exception as e:  # noqa: BLE001 - keep the logger alive
            log.error(f"Sync failed: {e.__class__.__name__}: {e}")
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
    setup_logging()
    try:
        asyncio.run(main_async(a, config.load(Path(a.config))))
    except KeyboardInterrupt:
        pass
    except BleakBluetoothNotAvailableError as e:
        log.error(f"Bluetooth unavailable: {e.args[0]}")
        raise SystemExit(1)
    except SystemExit as e:  # config problems
        log.error(e.code)
        raise SystemExit(1)
    except Exception:
        log.exception("Logger stopped")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
