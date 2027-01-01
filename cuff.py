"""BLE session with a Transtek-protocol cuff: connect, log in, set the clock,
collect every reading the cuff hasn't uploaded yet."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from bleak import BleakClient, BleakScanner

import transtek as T

RAW_LOG = Path("bplog_raw.txt")
log = logging.getLogger("bplog.cuff")


def log_raw(msg: str) -> None:
    with RAW_LOG.open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat(timespec='milliseconds')} {msg}\n")


class PasswordRejected(Exception):
    """The cuff dropped the link after our challenge response."""


@dataclass
class SessionResult:
    info: dict[str, str]
    records: list[bytes] = field(default_factory=list)
    pairing_password: bytes | None = None  # set if the cuff was in pairing mode


async def _read_str(client: BleakClient, uuid: str) -> str:
    try:
        return (await client.read_gatt_char(uuid)).decode(errors="replace").strip()
    except Exception:  # noqa: BLE001 - optional field
        return ""


async def session(device, password_for: Callable[[str], bytes], quiet: float = 10) -> SessionResult:
    """One connection. `password_for(serial)` returns the 4-byte password.

    Raises PasswordRejected if the cuff refuses the response, or the usual
    bleak/OS errors if the connection itself fails.
    """
    loop = asyncio.get_running_loop()
    challenge: asyncio.Future = loop.create_future()
    gone = asyncio.Event()
    last_rx = loop.time()
    result = SessionResult(info={})

    def on_record(_s, data: bytearray):
        nonlocal last_rx
        last_rx = loop.time()
        log_raw(f"<8a91 {data.hex()}")
        result.records.append(bytes(data))

    def on_cmd(_s, data: bytearray):
        log_raw(f"<8a82 {data.hex()}")
        if not data:
            return
        if data[0] == T.OP_CHALLENGE and not challenge.done():
            challenge.set_result(bytes(data[1:5]))
        elif data[0] == T.OP_PASSWORD:
            result.pairing_password = bytes(data[1:5])

    async with BleakClient(device, timeout=20, disconnected_callback=lambda _c: gone.set()) as client:
        for key, uuid in (("serial", T.SERIAL_NUMBER), ("model", T.MODEL_NUMBER),
                          ("manufacturer", T.MANUFACTURER)):
            result.info[key] = await _read_str(client, uuid)
        password = password_for(result.info["serial"])
        await client.start_notify(T.DATA_INDICATE, on_record)
        await client.start_notify(T.S2C_COMMAND, on_cmd)
        ch = await asyncio.wait_for(challenge, 10)
        await asyncio.sleep(0.01)
        try:
            for cmd in (T.response(password, ch), T.set_time()):
                log_raw(f">8a81 {cmd.hex()}")
                await client.write_gatt_char(T.C2S_COMMAND, cmd, response=True)
        except Exception as e:  # noqa: BLE001 - the cuff hangs up on a wrong password
            raise PasswordRejected(str(e)) from e
        # No per-record ack: acking (0x22) makes the cuff stop after one record.
        last_rx = loop.time()
        while not gone.is_set() and loop.time() - last_rx < quiet:
            try:
                await asyncio.wait_for(gone.wait(), 1)
            except asyncio.TimeoutError:
                pass
    return result


async def session_with_retries(device, password_for, quiet: float = 10, tries: int = 4) -> SessionResult:
    """The first connect attempt often aborts on Windows; retry those (only)."""
    for i in range(1, tries + 1):
        try:
            return await session(device, password_for, quiet)
        except PasswordRejected:
            raise
        except Exception as e:  # noqa: BLE001
            log.warning(f"  connect attempt {i} failed: {e.__class__.__name__}: {e}")
            if i == tries:
                raise
            await asyncio.sleep(1)
            device = await BleakScanner.find_device_by_address(device.address, timeout=15) or device
    raise AssertionError("unreachable")
