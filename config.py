"""Per-device settings (address, serial, password) in bp_config.json.

This file identifies your cuff and holds its password: it is gitignored.
Create it with `python setup_device.py`.
"""

import json
from pathlib import Path

DEFAULT_PATH = Path("bp_config.json")


def load(path: Path = DEFAULT_PATH) -> dict:
    if not path.exists():
        raise SystemExit(f"{path} not found. Run `python setup_device.py` first to find your cuff.")
    cfg = json.loads(path.read_text(encoding="utf-8"))
    missing = {"address", "password"} - cfg.keys()
    if missing:
        raise SystemExit(f"{path} is missing {', '.join(sorted(missing))}; rerun setup_device.py.")
    return cfg


def save(cfg: dict, path: Path = DEFAULT_PATH) -> None:
    path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
