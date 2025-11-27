#!/usr/bin/env python3
import os
import time
from pathlib import Path
from prometheus_client import start_http_server, Gauge

import paramiko

IFACE = os.environ.get("IFACE", "tun0")
PORT = int(os.environ.get("PORT", "9110"))
INTERVAL = float(os.environ.get("SCRAPE_INTERVAL", "1.0"))

# Remote
TUN_REMOTE_HOST = os.environ.get("TUN_REMOTE_HOST", "").strip()
TUN_REMOTE_USER = os.environ.get("TUN_REMOTE_USER", "").strip()
TUN_REMOTE_PASSWORD = os.environ.get("TUN_REMOTE_PASSWORD", "").strip()
TUN_REMOTE_PORT = int(os.environ.get("TUN_REMOTE_PORT", "22"))

RX_PATH = Path(f"/sys/class/net/{IFACE}/statistics/rx_bytes")
TX_PATH = Path(f"/sys/class/net/{IFACE}/statistics/tx_bytes")
OPERSTATE_PATH = Path(f"/sys/class/net/{IFACE}/operstate")

# Gauges
rx_g = Gauge("net_rx_bytes", "Interface received bytes (kernel counter)", ["interface"])
tx_g = Gauge("net_tx_bytes", "Interface transmitted bytes (kernel counter)", ["interface"])
up_g = Gauge("net_iface_up", "Interface operstate up=1, else 0", ["interface"])

_ssh_client = None


def is_remote_mode() -> bool:
    return bool(TUN_REMOTE_HOST)


def ensure_ssh():
    # ensure live SSH connection
    global _ssh_client
    if not is_remote_mode():
        return

    if (
        _ssh_client is not None
        and _ssh_client.get_transport() is not None
        and _ssh_client.get_transport().is_active()
    ):
        return

    _ssh_client = paramiko.SSHClient()
    _ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    _ssh_client.connect(
        TUN_REMOTE_HOST,
        port=TUN_REMOTE_PORT,
        username=TUN_REMOTE_USER or None,
        password=TUN_REMOTE_PASSWORD or None,
        timeout=10,
    )


def remote_read_file(path: str) -> str:
    # read file from remote host
    ensure_ssh()
    assert _ssh_client is not None
    sftp = _ssh_client.open_sftp()
    try:
        with sftp.open(path, "r") as f:
            data = f.read()
    finally:
        sftp.close()
    if isinstance(data, bytes):
        data = data.decode("utf-8", errors="replace")
    return data.strip()


def read_int(path: Path):
    try:
        if is_remote_mode():
            data = remote_read_file(str(path))
        else:
            data = path.read_text().strip()
        return int(data)
    except Exception:
        return None


def is_up():
    try:
        if is_remote_mode():
            state = remote_read_file(str(OPERSTATE_PATH))
        else:
            state = OPERSTATE_PATH.read_text().strip()
        return state == "up"
    except Exception:
        return False


def main():
    start_http_server(PORT)
    labels = {"interface": IFACE}

    mode = "remote" if is_remote_mode() else "local"
    print(
        f"[INFO] net exporter starting in {mode} mode "
        f"(IFACE={IFACE}, PORT={PORT}, REMOTE_HOST={TUN_REMOTE_HOST or 'N/A'})"
    )

    while True:
        up = is_up()
        up_g.labels(**labels).set(1 if up else 0)

        rx = read_int(RX_PATH)
        tx = read_int(TX_PATH)

        # If the iface is not there, set to 0 (prometheus will see this as a reset)
        rx_g.labels(**labels).set(rx if rx is not None else 0)
        tx_g.labels(**labels).set(tx if tx is not None else 0)

        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
