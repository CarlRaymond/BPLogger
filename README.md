# BPLogger: Greater Goods 0604 blood pressure monitor to spreadsheet

Pulls readings from a Greater Goods 0604 Bluetooth blood pressure monitor and appends each user's readings to their own CSV file (`readings_user1.csv`, `readings_user2.csv`), which opens in Excel or Google Sheets. Tested on Windows 10 with Python 3.14.

Other cuffs built on the same LifeSense/Transtek platform may work too; `setup_device.py` will tell you.

## Getting started

### 1. Install

You need Python 3.10 or newer and Bluetooth LE on your computer (built in, or a USB adapter).

```powershell
git clone <this repo> BPLogger
cd BPLogger
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

On macOS or Linux, use `.venv/bin/python` instead of `.\.venv\Scripts\python`.

### 2. Set up your cuff (once)

Close the Balance Health app on your phone, or turn off the phone's Bluetooth. The cuff talks to one device at a time.

```powershell
.\.venv\Scripts\python setup_device.py
```

When it says so, take a measurement. The cuff only advertises over Bluetooth for a short while afterwards. The script:

1. Finds cuffs advertising the vendor service `0x8B09`. If it finds more than one, rerun it with `--address`.
2. Reads the cuff's serial number and works out its password from it. If the first guess is rejected, you'll be asked to take another measurement for the next one; there are up to 4.
3. Writes `bp_config.json` with the cuff's address, serial number and password.

Setup doesn't save readings. If the cuff has stored readings that were never uploaded, it sends them during setup and they're discarded; the cuff won't send them again. To keep them, sync with the phone app before running setup.

### 3. Log readings

```powershell
.\.venv\Scripts\python bplog.py          # leave running; syncs after each measurement
.\.venv\Scripts\python bplog.py --once   # one sync, then exit
```

The cuff sends only readings it hasn't uploaded before, oldest first. Readings taken while `bplog.py` isn't running are picked up at the next sync, as long as the phone app hasn't collected them first. Each user's readings go to their own file, `readings_user1.csv`, `readings_user2.csv`, and readings without a user number go to `readings_userunknown.csv`. Rows already in a file are skipped. To use different names, pass `--csv` with a pattern containing `{user}`, for example `--csv "C:\BP\mom_{user}.csv"`.

If a CSV is open in Excel, it can't be written to. Its new readings are held in `pending_readings.json` and saved within about 30 seconds of closing the file. Messages also go to `bplog.log`.

To run it in the background on Windows, register a scheduled task from the BPLogger folder:

```powershell
$dir = (Get-Location).Path
$action = New-ScheduledTaskAction -Execute "$dir\.venv\Scripts\pythonw.exe" -Argument "bplog.py" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit 0 -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "BPLogger" -Action $action -Trigger $trigger -Settings $settings
```

It runs while you're logged in, and is restarted within 5 minutes if it stops. Don't run a second copy in a terminal at the same time.

Columns: `measured_at`, `user`, `systolic`, `diastolic`, `mean_arterial`, `pulse`, `irregular_pulse`, `body_movement`, `received_at`, `raw_hex`.

## Private files

These are gitignored. Don't commit them:

| File | Contains |
|---|---|
| `bp_config.json` | your cuff's address, serial number and password |
| `readings_user*.csv` | your readings |
| `pending_readings.json` | readings waiting to be saved |
| `bplog.log*` | the logger's messages, including readings |
| `bplog_raw.txt` | raw packets, including the login exchange |
| `probe_log.txt` | your cuff's GATT dump, including its serial number |

## If setup fails

- **No cuff found:** take a measurement, then run setup straight away. Check that the phone app is closed, and that `probe.py` lists the cuff.
- **All 4 passwords rejected:** your cuff may hand out a random password in pairing mode, a message starting `a0` in `bplog_raw.txt`. Capturing it isn't automated yet. An Android "Bluetooth HCI snoop log" of the phone app pairing with the cuff would show the exchange.
- **`Operation aborted` on connect:** this is normal on Windows for the first attempt, and the scripts retry it.

## The protocol

The Greater Goods 0604 is made by LifeSense (model `1490BT1`). It uses a Transtek-style vendor service, `0x8B09`, not the standard Blood Pressure Service. See `transtek.py` and `cuff.py`.

1. Subscribe to `8a91` (readings) and `8a82` (commands). The cuff sends `a1` + a 4-byte challenge on `8a82`.
2. Write `20` + (password XOR challenge) to `8a81`. The password is the serial number (the BD address, 12 hex digits) byte-reversed, first 4 bytes.
3. Write `02` + uint32le seconds since 2010-01-01 local time to `8a81`. This sets the cuff's clock. If the password was wrong, the cuff drops the link here.
4. Readings arrive on `8a91`, 16 bytes each. This is the standard `0x2A35` layout (flags `1e`, then systolic, diastolic and MAP as u16), except the timestamp is a u32 of seconds since 2010. Pulse u16, user u8 and status u16 follow.
5. Don't acknowledge readings (`22`). Acknowledging makes the cuff stop after one.

This protocol was pieced together with help from [casebeer/welch-allyn-bp100-python](https://github.com/casebeer/welch-allyn-bp100-python) (Transtek BP100). No code was copied, since that repo has no license.

## Files

- `setup_device.py`: one-time device setup, writes `bp_config.json`.
- `bplog.py`: the logger.
- `cuff.py`: BLE session (connect, log in, set the clock, collect readings, retry).
- `transtek.py`: protocol constants, password rules, record parser.
- `config.py`: reads and writes `bp_config.json`.
- `probe.py`: scan for devices and dump a device's GATT table, for investigating other cuffs.
- `bp_parse.py`: parser for the standard Blood Pressure Measurement (`0x2A35`), used by cuffs that follow the standard.

## Tests

```powershell
.\.venv\Scripts\python -m unittest test_transtek test_bplog test_bp_parse
```

## License

MIT. See `LICENSE`.
