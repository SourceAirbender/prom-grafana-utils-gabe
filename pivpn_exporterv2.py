#!/usr/bin/env python3
import os
import subprocess
import time

from prometheus_client import start_http_server, Gauge
import paramiko

EXPORTER_PORT = int(os.environ.get("PIVPN_EXPORTER_PORT", "9200"))
CONNECTED_THRESHOLD_SECONDS = int(os.environ.get("PIVPN_CONNECTED_THRESHOLD_SEC", "180"))

# Local vs remote mode
PIVPN_REMOTE_HOST = os.environ.get("PIVPN_REMOTE_HOST", "").strip()
PIVPN_REMOTE_USER = os.environ.get("PIVPN_REMOTE_USER", "").strip()
PIVPN_REMOTE_PASSWORD = os.environ.get("PIVPN_REMOTE_PASSWORD", "").strip()
PIVPN_REMOTE_PORT = int(os.environ.get("PIVPN_REMOTE_PORT", "22"))

PIVPN_WG_CMD = os.environ.get("PIVPN_WG_CMD", "sudo wg show all dump")

# metrics
wg_bytes_received = Gauge(
    'wireguard_peer_received_bytes',
    'Bytes received by WireGuard peer',
    ['interface', 'public_key', 'allowed_ips']
)
wg_bytes_sent = Gauge(
    'wireguard_peer_sent_bytes',
    'Bytes sent by WireGuard peer',
    ['interface', 'public_key', 'allowed_ips']
)
wg_last_handshake_seconds = Gauge(
    'wireguard_peer_last_handshake_seconds',
    'Seconds since last handshake',
    ['interface', 'public_key', 'allowed_ips']
)
wg_connected = Gauge(
    'wireguard_peer_connected',
    'Whether peer is considered connected (1=connected, 0=disconnected)',
    ['interface', 'public_key', 'allowed_ips']
)

_ssh_client = None


def is_remote_mode() -> bool:
    return bool(PIVPN_REMOTE_HOST)


def ensure_ssh():
    """Ensure we have a live SSH connection in remote mode."""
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
        PIVPN_REMOTE_HOST,
        port=PIVPN_REMOTE_PORT,
        username=PIVPN_REMOTE_USER or None,
        password=PIVPN_REMOTE_PASSWORD or None,
        timeout=10,
    )


def get_wg_dump() -> str:
    """Return the output of the wg dump command (local or remote)."""
    if not is_remote_mode():
        # Local
        try:
            cmd = PIVPN_WG_CMD.split()
            output = subprocess.check_output(cmd).decode("utf-8")
            return output
        except Exception as e:
            print(f"[ERROR] Failed to run local wg dump command '{PIVPN_WG_CMD}': {e}")
            raise

    # Remote
    ensure_ssh()
    assert _ssh_client is not None
    print(f"[DEBUG] Running remote wg dump on {PIVPN_REMOTE_HOST}: {PIVPN_WG_CMD}")
    stdin, stdout, stderr = _ssh_client.exec_command(PIVPN_WG_CMD)

    # if sudo, send password
    if PIVPN_REMOTE_PASSWORD and "sudo" in PIVPN_WG_CMD:
        try:
            stdin.write(PIVPN_REMOTE_PASSWORD + "\n")
            stdin.flush()
        except Exception as e:
            print(f"[WARN] Failed to send sudo password to remote host: {e}")

    out = stdout.read()
    err = stderr.read()

    if isinstance(out, bytes):
        out = out.decode("utf-8", errors="replace")
    if isinstance(err, bytes):
        err = err.decode("utf-8", errors="replace")

    if err.strip():
        print(f"[WARN] Remote wg command stderr: {err.strip()}")

    if not out.strip():
        raise RuntimeError("Remote wg dump returned empty output")

    return out


def parse_wg_dump():
    try:
        output = get_wg_dump()
    except Exception as e:
        print(f"[ERROR] Unable to obtain wg dump: {e}")
        return

    lines = output.strip().split("\n")
    peers = [line.split("\t") for line in lines]

    now = int(time.time())

    for peer in peers:
        if len(peer) < 9:
            continue
        (
            interface,
            public_key,
            preshared_key,
            endpoint,
            allowed_ips,
            last_handshake,
            rx_bytes,
            tx_bytes,
            persistent_keepalive,
        ) = peer

        allowed_ips = allowed_ips if allowed_ips else "(none)"
        last_handshake = int(last_handshake)

        seconds_since_handshake = now - last_handshake if last_handshake > 0 else -1

        wg_bytes_received.labels(interface, public_key, allowed_ips).set(int(rx_bytes))
        wg_bytes_sent.labels(interface, public_key, allowed_ips).set(int(tx_bytes))

        if seconds_since_handshake >= 0:
            wg_last_handshake_seconds.labels(
                interface, public_key, allowed_ips
            ).set(seconds_since_handshake)
            wg_connected.labels(
                interface, public_key, allowed_ips
            ).set(1 if seconds_since_handshake < CONNECTED_THRESHOLD_SECONDS else 0)
        else:
            wg_last_handshake_seconds.labels(
                interface, public_key, allowed_ips
            ).set(-1)
            wg_connected.labels(
                interface, public_key, allowed_ips
            ).set(0)


if __name__ == "__main__":
    mode = "remote" if is_remote_mode() else "local"
    print(
        f"[INFO] PiVPN exporter starting on port {EXPORTER_PORT} "
        f"in {mode} mode (REMOTE_HOST={PIVPN_REMOTE_HOST or 'N/A'})"
    )
    start_http_server(EXPORTER_PORT)
    while True:
        parse_wg_dump()
        time.sleep(30)
