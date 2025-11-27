#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$REPO_DIR/venv"
ENV_FILE="$REPO_DIR/.env"
SYSTEMD_DIR="/etc/systemd/system"

require_root() {
    if [[ "$EUID" -ne 0 ]]; then
        echo "Please run this script as root (sudo ./install.sh)"
        exit 1
    fi
}

create_env_if_missing() {
    if [[ ! -f "$ENV_FILE" ]]; then
        if [[ -f "$REPO_DIR/.env.example" ]]; then
            cp "$REPO_DIR/.env.example" "$ENV_FILE"
            echo "Created .env from .env.example."
            echo "Please edit .env with your settings, then re-run ./install.sh."
        else
            echo "ERROR: .env does not exist and .env.example is missing."
        fi
        exit 0
    fi
}

load_env() {
    set -a
    source "$ENV_FILE"
    set +a
}

is_enabled() {
    local val="${1:-}"
    val="$(echo "$val" | tr '[:upper:]' '[:lower:]')"

    case "$val" in
        1|y|yes|true|on)  return 0 ;;
        *)                return 1 ;;
    esac
}

setup_venv() {
    if [[ ! -d "$VENV_DIR" ]]; then
        echo "Creating virtual environment in $VENV_DIR..."
        python3 -m venv "$VENV_DIR"
    fi

    echo "Using pip from venv: $VENV_DIR/bin/pip"

    echo "Attempting to upgrade pip (optional)..."
    if ! "$VENV_DIR/bin/pip" install --upgrade pip; then
        echo "WARNING: pip upgrade failed (likely network / pypi.org issue). Continuing with existing pip."
    fi

    echo "Installing Python dependencies from requirements.txt..."
    "$VENV_DIR/bin/pip" install -r "$REPO_DIR/requirements.txt"
}

get_default_user() {
    if [[ -n "${DEFAULT_EXPORTER_USER:-}" ]]; then
        echo "$DEFAULT_EXPORTER_USER"
    elif [[ -n "${SUDO_USER:-}" ]]; then
        echo "$SUDO_USER"
    else
        echo "$USER"
    fi
}

sanity_checks() {
    echo "Running basic sanity checks..."

    # ping tuya plug
    if is_enabled "${ENABLE_BOILER_EXPORTER:-true}" && [[ -n "${BOILER_PLUG_IP:-}" ]]; then
        if ! ping -c1 -W1 "$BOILER_PLUG_IP" >/dev/null 2>&1; then
            echo "WARNING: Could not ping BOILER_PLUG_IP=$BOILER_PLUG_IP (boiler exporter may fail)."
        fi
    fi

    # checks for existence of run (local)
    if is_enabled "${ENABLE_TUN_EXPORTER:-true}" && [[ -z "${TUN_REMOTE_HOST:-}" ]] && [[ -n "${IFACE:-}" ]]; then
        if [[ ! -d "/sys/class/net/$IFACE" ]]; then
            echo "WARNING: Network interface $IFACE not found (tun exporter may fail in local mode)."
        fi
    fi

    # miniDLNA URL
    if is_enabled "${ENABLE_MINIDLNA_EXPORTER:-false}" && [[ -n "${MINIDLNA_URL:-}" ]]; then
        if command -v curl >/dev/null 2>&1; then
            if ! curl -fsS "${MINIDLNA_URL}" >/dev/null 2>&1; then
                echo "WARNING: Could not reach MINIDLNA_URL=${MINIDLNA_URL}."
            fi
        else
            echo "NOTE: curl not found; skipping MiniDLNA connectivity check."
        fi
    fi

    # piVPN exporter local
    if is_enabled "${ENABLE_PIVPN_EXPORTER:-false}"; then
        if [[ -z "${PIVPN_REMOTE_HOST:-}" ]] && ! command -v wg >/dev/null 2>&1; then
            echo "WARNING: 'wg' command not found locally; PiVPN exporter will fail in local mode."
        fi
    fi
}

write_boiler_service() {
    if ! is_enabled "${ENABLE_BOILER_EXPORTER:-true}"; then
        echo "Skipping boiler_energy__exporter.service (ENABLE_BOILER_EXPORTER disabled)"
        return 0
    fi

    local user
    user="${BOILER_EXPORTER_USER:-$(get_default_user)}"

    cat >"${SYSTEMD_DIR}/boiler_energy__exporter.service" <<EOF
[Unit]
Description=Plug Boiler Energy Exporter (Prometheus)
After=network.target

[Service]
User=${user}
WorkingDirectory=${REPO_DIR}
EnvironmentFile=${ENV_FILE}
Environment=PYTHONUNBUFFERED=1
ExecStart=${VENV_DIR}/bin/python3 ${REPO_DIR}/boiler_energy_monitorv2.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
    echo "Wrote boiler_energy__exporter.service"
}

write_tun_service() {
    if ! is_enabled "${ENABLE_TUN_EXPORTER:-true}"; then
        echo "Skipping tun0-exporter.service (ENABLE_TUN_EXPORTER disabled)"
        return 0
    fi

    local user
    user="${TUN_EXPORTER_USER:-$(get_default_user)}"

    cat >"${SYSTEMD_DIR}/tun0-exporter.service" <<EOF
[Unit]
Description=Prometheus exporter for tun0 kernel counters
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${user}
WorkingDirectory=${REPO_DIR}
EnvironmentFile=${ENV_FILE}
ExecStart=${VENV_DIR}/bin/python3 ${REPO_DIR}/exporter.py
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF
    echo "Wrote tun0-exporter.service"
}

write_time_service() {
    if ! is_enabled "${ENABLE_TIME_EXPORTER:-true}"; then
        echo "Skipping curr_time_prometheus_exporter.service (ENABLE_TIME_EXPORTER disabled)"
        return 0
    fi

    local user
    user="${TIME_EXPORTER_USER:-$(get_default_user)}"

    cat >"${SYSTEMD_DIR}/curr_time_prometheus_exporter.service" <<EOF
[Unit]
Description=Prometheus Current Time Exporter
After=network.target

[Service]
User=${user}
WorkingDirectory=${REPO_DIR}
EnvironmentFile=${ENV_FILE}
Environment=PYTHONUNBUFFERED=1
ExecStart=${VENV_DIR}/bin/python3 ${REPO_DIR}/curr_time_prometheus_exporter.py
Restart=always

[Install]
WantedBy=multi-user.target
EOF
    echo "Wrote curr_time_prometheus_exporter.service"
}

write_minidlna_service() {
    if ! is_enabled "${ENABLE_MINIDLNA_EXPORTER:-false}"; then
        echo "Skipping minidlna_exporter.service (ENABLE_MINIDLNA_EXPORTER disabled)"
        return 0
    fi

    local user
    user="${MINIDLNA_EXPORTER_USER:-$(get_default_user)}"

    cat >"${SYSTEMD_DIR}/minidlna_exporter.service" <<EOF
[Unit]
Description=MiniDLNA Prometheus Exporter
After=network.target

[Service]
User=${user}
WorkingDirectory=${REPO_DIR}
EnvironmentFile=${ENV_FILE}
Environment=PYTHONUNBUFFERED=1
ExecStart=${VENV_DIR}/bin/python3 ${REPO_DIR}/miniDLNA_exporter.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
    echo "Wrote minidlna_exporter.service"
}

write_pivpn_service() {
    if ! is_enabled "${ENABLE_PIVPN_EXPORTER:-false}"; then
        echo "Skipping pivpn_exporter.service (ENABLE_PIVPN_EXPORTER disabled)"
        return 0
    fi

    local user
    user="${PIVPN_EXPORTER_USER:-$(get_default_user)}"

    cat >"${SYSTEMD_DIR}/pivpn_exporter.service" <<EOF
[Unit]
Description=PiVPN Prometheus Exporter
After=network.target

[Service]
User=${user}
WorkingDirectory=${REPO_DIR}
EnvironmentFile=${ENV_FILE}
ExecStart=${VENV_DIR}/bin/python3 ${REPO_DIR}/pivpn_exporterv2.py
Restart=always

[Install]
WantedBy=multi-user.target
EOF
    echo "Wrote pivpn_exporter.service"
}

write_speedtest_service() {
    if ! is_enabled "${ENABLE_SPEEDTEST_EXPORTER:-true}"; then
        echo "Skipping internet_speedtest_exporter.service (ENABLE_SPEEDTEST_EXPORTER disabled)"
        return 0
    fi

    local user
    user="${SPEEDTEST_EXPORTER_USER:-$(get_default_user)}"

    cat >"${SYSTEMD_DIR}/internet_speedtest_exporter.service" <<EOF
[Unit]
Description=SpeedTest Exporter
Wants=network-online.target
After=network-online.target

[Service]
User=${user}
WorkingDirectory=${REPO_DIR}
EnvironmentFile=${ENV_FILE}
ExecStart=${VENV_DIR}/bin/python3 ${REPO_DIR}/internet_speed_exporter.py
Restart=always

[Install]
WantedBy=multi-user.target
EOF
    echo "Wrote internet_speedtest_exporter.service"
}

enable_and_start_services() {
    systemctl daemon-reload

    local svc
    for svc in \
        boiler_energy__exporter.service \
        tun0-exporter.service \
        curr_time_prometheus_exporter.service \
        minidlna_exporter.service \
        pivpn_exporter.service \
        internet_speedtest_exporter.service
    do
        if [[ -f "${SYSTEMD_DIR}/${svc}" ]]; then
            echo "Enabling and starting ${svc}..."
            systemctl enable "$svc"
            systemctl restart "$svc" || systemctl start "$svc" || true
        fi
    done
}

main() {
    require_root
    create_env_if_missing
    load_env
    setup_venv
    sanity_checks

    write_boiler_service
    write_tun_service
    write_time_service
    write_minidlna_service
    write_pivpn_service
    write_speedtest_service

    enable_and_start_services

    echo
    echo "Install complete. Check service status with, for example:"
    echo "  sudo systemctl status boiler_energy__exporter.service"
    echo "  sudo systemctl status tun0-exporter.service"
    echo "  sudo systemctl status curr_time_prometheus_exporter.service"
    echo "  sudo systemctl status minidlna_exporter.service"
    echo "  sudo systemctl status pivpn_exporter.service"
    echo "  sudo systemctl status internet_speedtest_exporter.service"
}

main "$@"
