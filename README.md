# prom-grafana-utils-gabe

small collection of useful prometheus exporters I use in my homelab: Tuya boiler plug energy, network interface counters, MiniDLNA, PiVPN/WireGuard peers, current time, and internet speedtest.

basically a bunch of python scripts, each with a simple http endpoint exposing /metrics for prometheus scraping.

![Example Grafana dashboard for tun0 metrics](img/tun0_example_grafana.png)
![Example Grafana dashboard for speedtest metrics](img/speedtest_example_grafana.png)
![Example Grafana dashboard for speedtest metrics 2](img/speedtest_example_grafana_2.png)
![Example Grafana dashboard for PiVPN metrics](img/pivpn_example_grafana.png)
![Example Grafana dashboard for miniDLNA metrics](img/minidlna_example_grafana.png)
![Example Grafana dashboard for my boiler electric usage metrics](img/boiler_monitor_example_grafana.png)

# ---

- Boiler energy (w/ Tuya smart plug)
  - uses tinytuya to read power/current/voltage and cumulative kWh from a Tuya-compatible plug & tacks daily/weekly/monthly energy usage & creates Prometheus metrics

- Network interface counters
  - Reads `/sys/class/net/<iface>/statistics/rx_bytes` + `tx_bytes` and exposes metrics plus an `up` flag.

- Current time
  - `script_current_unix_time` gauge with the current UNIX time

- MiniDLNA exporter
  - Scrapes the MiniDLNA status page for stats

- PiVPN / WireGuard exporter
  - Runs `wg show all dump` and exports RX/TX bytes per user/client, time(s) since last handshake & a connected flag

- Internet Speedtest
  - runs `speedtest-cli` at x interval and exports download, upload, and ping latency 
