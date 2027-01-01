"""Find the monitor and dump everything it exposes over BLE.

  python probe.py                 # scan 15 s, list nearby BLE devices
  python probe.py --address XX:XX:XX:XX:XX:XX   # connect and dump GATT table

Take a measurement (or press the cuff's Bluetooth/memory button) right before
running, since most cuffs only advertise for a short time afterwards.
"""

import argparse
import asyncio
from datetime import datetime

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakBluetoothNotAvailableError

from bp_parse import BPS_SERVICE


async def scan(seconds: float) -> None:
    print(f"Scanning {seconds:.0f} s ...")
    found = await BleakScanner.discover(timeout=seconds, return_adv=True)
    rows = sorted(found.values(), key=lambda da: da[1].rssi, reverse=True)
    for dev, adv in rows:
        mark = "  <-- Blood Pressure Service" if BPS_SERVICE in adv.service_uuids else ""
        print(f"{dev.address}  rssi={adv.rssi:4d}  name={adv.local_name or dev.name!r}{mark}")
        for u in adv.service_uuids:
            print(f"      service {u}")
        for cid, payload in adv.manufacturer_data.items():
            print(f"      mfr 0x{cid:04x}: {payload.hex()}")


async def dump(address: str, listen: float) -> None:
    log = open("probe_log.txt", "a", encoding="utf-8")

    def out(line: str) -> None:
        print(line)
        log.write(line + "\n")

    out(f"\n=== {datetime.now().isoformat(timespec='seconds')}  {address} ===")
    async with BleakClient(address, timeout=20) as client:
        notifiable = []
        for svc in client.services:
            out(f"[service] {svc.uuid}  {svc.description}")
            for ch in svc.characteristics:
                out(f"   [char] {ch.uuid}  {ch.description}  props={','.join(ch.properties)}")
                if "read" in ch.properties:
                    try:
                        val = await client.read_gatt_char(ch)
                        out(f"          value: {val.hex()}  {val!r}")
                    except Exception as e:  # noqa: BLE001 - report and continue
                        out(f"          read failed: {e}")
                if {"notify", "indicate"} & set(ch.properties):
                    notifiable.append(ch)

        def handler(ch):
            return lambda _s, data: out(f"   <notify {ch.uuid}> {data.hex()}")

        for ch in notifiable:
            try:
                await client.start_notify(ch, handler(ch))
                out(f"subscribed {ch.uuid}")
            except Exception as e:  # noqa: BLE001
                out(f"subscribe {ch.uuid} failed: {e}")
        out(f"Listening {listen:.0f} s for notifications ...")
        await asyncio.sleep(listen)
    log.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--address", help="device address to connect to")
    ap.add_argument("--seconds", type=float, default=15, help="scan / listen time")
    a = ap.parse_args()
    try:
        asyncio.run(dump(a.address, a.seconds) if a.address else scan(a.seconds))
    except BleakBluetoothNotAvailableError as e:
        raise SystemExit(f"Bluetooth unavailable: {e.args[0]}. Turn Bluetooth on or plug in an adapter.")


if __name__ == "__main__":
    main()
