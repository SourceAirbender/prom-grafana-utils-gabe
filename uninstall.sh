#!/usr/bin/env bash
set -euo pipefail

SYSTEMD_DIR="/etc/systemd/system"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$REPO_DIR/venv"

require_root() {
    if [[ "$EUID" -ne 0 ]]; then
        echo "Please run this script as root (sudo ./uninstall.sh)"
        exit 1
    fi
}

stop_disable_remove() {
    local svc="$1"
    if systemctl list-unit-files | grep -q "^${svc}"; then
        echo "Stopping ${svc} (if running)..."
        systemctl stop "${svc}" || true
        echo "Disabling ${svc}..."
        systemctl disable "${svc}" || true
    fi

    if [[ -f "${SYSTEMD_DIR}/${svc}" ]]; then
        echo "Removing ${SYSTEMD_DIR}/${svc}..."
        rm -f "${SYSTEMD_DIR}/${svc}"
    fi
}

main() {
    require_root

    # remove services
    stop_disable_remove "boiler_energy__exporter.service"
    stop_disable_remove "tun0-exporter.service"
    stop_disable_remove "curr_time_prometheus_exporter.service"
    stop_disable_remove "minidlna_exporter.service"
    stop_disable_remove "pivpn_exporter.service"
    stop_disable_remove "internet_speedtest_exporter.service"

    systemctl daemon-reload

    echo "Systemd units removed."

    # uncomment to remove venv:
    # if [[ -d "$VENV_DIR" ]]; then
    #     echo "Removing virtualenv at $VENV_DIR..."
    #     rm -rf "$VENV_DIR"
    # fi

    echo "Uninstall complete."
}

main "$@"
