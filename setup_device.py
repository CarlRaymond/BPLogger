"""One-time setup: find your cuff, work out its password, write bp_config.json.

  python setup_device.py                    # find the cuff automatically
  python setup_device.py --address XX:...   # if more than one is found

Take a measurement when prompted: the cuff only advertises for a short while
afterwards. Each password guess needs the cuff awake, so you may be asked to
take another measurement. Setup doesn't save readings: any the cuff sends
while testing are discarded.
"""

import argparse
import asyncio
from datetime import datetime
from pathlib import Path

from bleak import BleakScanner
from bleak.exc import BleakBluetoothNotAvailableError

import config
import transtek as T
from cuff import PasswordRejected, session_with_retries


async def find_cuffs(seconds: float) -> dict:
    """Devices advertising the Transtek service, collected for `seconds`."""
    found = {}

    def cb(dev, adv):
        if T.SERVICE in adv.service_uuids and dev.address not in found:
            found[dev.address] = dev
            print(f"  found {dev.address}  {adv.local_name or dev.name}")

    async with BleakScanner(detection_callback=cb):
        await asyncio.sleep(seconds)
    return found


async def wait_for(address: str, seconds: float):
    return await BleakScanner.find_device_by_address(address, timeout=seconds)


async def run(a) -> None:
    if a.address:
        print("Take a measurement now. Waiting for the cuff ...")
        dev = await wait_for(a.address, a.wait)
        if dev is None:
            raise SystemExit(f"{a.address} not seen in {a.wait:.0f} s.")
    else:
        print(f"Take a measurement now. Scanning {a.scan:.0f} s for cuffs ...")
        cuffs = await find_cuffs(a.scan)
        if not cuffs:
            raise SystemExit("No cuff found. Take a measurement and run this again right away, "
                             "with the phone app closed.")
        if len(cuffs) > 1:
            raise SystemExit("More than one cuff found; rerun with --address <one of the above>.")
        dev = next(iter(cuffs.values()))

    info: dict = {}
    candidates: list[tuple[str, bytes]] = []
    i = 0
    while True:
        def password_for(serial: str) -> bytes:
            nonlocal candidates
            info["serial"] = serial
            if not candidates:
                candidates = T.password_candidates(serial)
            return candidates[i][1]

        label = candidates[i][0] if candidates else "LE first4"
        print(f"Trying password rule {i + 1}/4 ({label}) ...")
        try:
            res = await session_with_retries(dev, password_for, quiet=a.quiet)
        except PasswordRejected:
            print("  rejected.")
            i += 1
            if i >= 4:
                raise SystemExit(
                    "None of the serial-number passwords worked. This cuff may use a random\n"
                    "password handed out in pairing mode; see README.md, 'If setup fails'.")
            print("Take another measurement. Waiting for the cuff ...")
            dev = await wait_for(dev.address, a.wait) or dev
            continue
        except Exception as e:  # noqa: BLE001
            raise SystemExit(f"Could not talk to the cuff: {e}. Take a measurement and try again.")
        break

    if res.pairing_password:
        print(f"  note: cuff announced pairing-mode password {res.pairing_password.hex()}")
    info.update(res.info)
    cfg = {
        "address": dev.address,
        "name": dev.name or "",
        "serial": info.get("serial", ""),
        "model": info.get("model", ""),
        "manufacturer": info.get("manufacturer", ""),
        "password": candidates[i][1].hex(),
        "password_rule": candidates[i][0],
        "created": datetime.now().isoformat(timespec="seconds"),
    }
    config.save(cfg, Path(a.config))
    print(f"Password accepted. Wrote {a.config}:")
    for k, v in cfg.items():
        print(f"  {k}: {v}")

    if res.records:
        print(f"Note: the cuff sent {len(res.records)} stored reading(s) during setup. They are not\n"
              "saved, and the cuff won't send them again.")
    print("Next: run bplog.py and take a measurement to confirm everything works.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--address", help="cuff address, if more than one is found")
    ap.add_argument("--config", default=str(config.DEFAULT_PATH), help="config file to write")
    ap.add_argument("--scan", type=float, default=60, help="seconds to scan for cuffs")
    ap.add_argument("--wait", type=float, default=180, help="seconds to wait for the cuff between guesses")
    ap.add_argument("--quiet", type=float, default=10, help="seconds with no data before disconnecting")
    try:
        asyncio.run(run(ap.parse_args()))
    except KeyboardInterrupt:
        pass
    except BleakBluetoothNotAvailableError as e:
        raise SystemExit(f"Bluetooth unavailable: {e.args[0]}")


if __name__ == "__main__":
    main()
