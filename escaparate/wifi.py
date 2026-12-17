#!/usr/bin/env python3
"""Aplica el WiFi guardado en el panel. En Windows no cambia la red del ordenador."""

import json
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "data" / "config.json"


def main() -> int:
    if not CONFIG.is_file():
        print("Todavía no hay ajustes. Ábrelos en el panel.")
        return 0
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    ssid = str(cfg.get("wifi_ssid") or "").strip()
    password = str(cfg.get("wifi_password") or "")
    if not ssid:
        print("En el panel falta el nombre del WiFi de la tienda.")
        return 0
    if platform.system() != "Linux":
        print("El WiFi está guardado para la Raspberry. Este ordenador no cambia de red.")
        return 0
    print("Conectando la Raspberry a", ssid)
    result = subprocess.run(
        ["nmcli", "device", "wifi", "connect", ssid, "password", password]
    )
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
