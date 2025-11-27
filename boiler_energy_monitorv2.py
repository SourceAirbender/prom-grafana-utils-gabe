#!/usr/bin/env python3
import tinytuya
import json
import os
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

PLUG_ID = os.environ.get("BOILER_PLUG_ID")
PLUG_IP = os.environ.get("BOILER_PLUG_IP")
PLUG_KEY = os.environ.get("BOILER_PLUG_KEY")

if not (PLUG_ID and PLUG_IP and PLUG_KEY):
    raise RuntimeError(
        "BOILER_PLUG_ID, BOILER_PLUG_IP and BOILER_PLUG_KEY must be set in the environment "
        "(see .env.example)."
    )

PLUG_VERSION = float(os.environ.get("BOILER_PLUG_VERSION", "3.4"))
POLL_PORT = int(os.environ.get("BOILER_POLL_PORT", "9142"))
JSON_FILE = os.environ.get("BOILER_JSON_FILE", "energy_usage.json")

plug_metrics = {
    'cur_power_watts': 0.0,
    'cur_current_ma': 0,
    'cur_voltage_v': 0.0,
    'reported_energy_kwh': 0.0,
    'tracked_monthly_kwh': 0.0,
    'tracked_daily_kwh': 0.0
}

plug = tinytuya.OutletDevice(PLUG_ID, PLUG_IP, PLUG_KEY)
plug.set_version(PLUG_VERSION)

# persistent storage
if os.path.exists(JSON_FILE):
    with open(JSON_FILE, "r") as f:
        energy_data = json.load(f)
        last_kwh_seen = energy_data.get("_last_kwh", 0.0)
else:
    energy_data = {}
    last_kwh_seen = 0.0

def save_energy_data():
    with open(JSON_FILE, "w") as f:
        json.dump(energy_data, f, indent=2)

def get_sunday_start_week_key(date):
    # key (like 'YYYY-WW')
    days_since_sunday = (date.weekday() + 1) % 7
    sunday = date - timedelta(days=days_since_sunday)
    year, week_num, _ = sunday.isocalendar()
    return f"{year}-W{week_num:02d}"

def get_last_n_sunday_weeks(now, n=3):
    weeks = []
    days_since_sunday = (now.weekday() + 1) % 7
    current_sunday = now - timedelta(days=days_since_sunday)
    for i in range(n):
        sunday_of_week = current_sunday - timedelta(weeks=i)
        year, week_num, _ = sunday_of_week.isocalendar()
        weeks.append(f"{year}-W{week_num:02d}")
    return weeks

def get_last_n_months(now, n=3):
    months = []
    for i in range(n):
        year = now.year
        month = now.month - i
        while month <= 0:
            month += 12
            year -= 1
        months.append(f"{year}-{month:02d}")
    return months

def update_metrics():
    global last_kwh_seen
    try:
        status = plug.status()
        dps = status.get("dps", {})
        now = datetime.now()

        # input DPS values
        plug_metrics['cur_power_watts'] = dps.get('19', 0) / 10.0
        plug_metrics['cur_current_ma'] = dps.get('18', 0)
        plug_metrics['cur_voltage_v'] = dps.get('20', 0) / 10.0
        current_kwh = dps.get('17', 0) / 1000.0
        plug_metrics['reported_energy_kwh'] = current_kwh

        # keys
        month_key = now.strftime("%Y-%m")
        day_key = now.strftime("%Y-%m-%d")
        week_key = get_sunday_start_week_key(now)

        # calc usage delta
        if current_kwh < last_kwh_seen:
            delta = current_kwh  # Reset detected
        else:
            delta = current_kwh - last_kwh_seen

        # update daily, weekly, monthly totals
        energy_data[day_key] = energy_data.get(day_key, 0.0) + delta
        energy_data[week_key] = energy_data.get(week_key, 0.0) + delta
        energy_data[month_key] = energy_data.get(month_key, 0.0) + delta
        energy_data["_last_kwh"] = current_kwh

        last_kwh_seen = current_kwh

        # store for prom
        plug_metrics['tracked_monthly_kwh'] = energy_data[month_key]
        plug_metrics['tracked_daily_kwh'] = energy_data[day_key]

        save_energy_data()

        print(
            f"[INFO] {day_key} +{delta:.3f} kWh → Week {week_key}: "
            f"{energy_data[week_key]:.3f} | {month_key}: {energy_data[month_key]:.3f} | "
            f"{day_key}: {energy_data[day_key]:.3f}"
        )
    except Exception as e:
        print(f"[ERROR] Failed to fetch metrics: {e}")

class MetricsHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/metrics":
            update_metrics()
            now = datetime.now()

            # last 3 days (today + 2 previous)
            last_3_days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(3)]
            daily_usages = [energy_data.get(day, 0.0) for day in last_3_days]

            # last 3 Sunday-start weeks
            last_3_weeks = get_last_n_sunday_weeks(now, 3)
            weekly_usages = [energy_data.get(week, 0.0) for week in last_3_weeks]

            # last 3 months
            last_3_months = get_last_n_months(now, 3)
            monthly_usages = [energy_data.get(month, 0.0) for month in last_3_months]

            # Current week and month usages (first in lists)
            usage_current_week = weekly_usages[0]
            usage_current_month = monthly_usages[0]

            response = (
                f"# TYPE plug4_power_watts gauge\n"
                f"plug4_power_watts {plug_metrics['cur_power_watts']}\n"
                f"# TYPE plug4_current_ma gauge\n"
                f"plug4_current_ma {plug_metrics['cur_current_ma']}\n"
                f"# TYPE plug4_voltage_v gauge\n"
                f"plug4_voltage_v {plug_metrics['cur_voltage_v']}\n"
                f"# TYPE plug4_reported_energy_kwh gauge\n"
                f"plug4_reported_energy_kwh {plug_metrics['reported_energy_kwh']}\n"
                f"# TYPE plug4_energy_monthly_kwh gauge\n"
                f'plug4_energy_monthly_kwh{{month="{last_3_months[0]}"}} '
                f'{plug_metrics["tracked_monthly_kwh"]}\n'
                f"# TYPE plug4_energy_daily_kwh gauge\n"
                f'plug4_energy_daily_kwh{{day="{last_3_days[0]}"}} '
                f'{plug_metrics["tracked_daily_kwh"]}\n'
                "# TYPE plug4_usage_day gauge\n"
                f'plug4_usage_day_1{{day="{last_3_days[0]}"}} {daily_usages[0]}\n'
                f'plug4_usage_day_2{{day="{last_3_days[1]}"}} {daily_usages[1]}\n'
                f'plug4_usage_day_3{{day="{last_3_days[2]}"}} {daily_usages[2]}\n'
                "# TYPE plug4_usage_week gauge\n"
                f'plug4_usage_week_1{{week="{last_3_weeks[0]}"}} {weekly_usages[0]}\n'
                f'plug4_usage_week_2{{week="{last_3_weeks[1]}"}} {weekly_usages[1]}\n'
                f'plug4_usage_week_3{{week="{last_3_weeks[2]}"}} {weekly_usages[2]}\n'
                "# TYPE plug4_usage_month gauge\n"
                f'plug4_usage_month_1{{month="{last_3_months[0]}"}} {monthly_usages[0]}\n'
                f'plug4_usage_month_2{{month="{last_3_months[1]}"}} {monthly_usages[1]}\n'
                f'plug4_usage_month_3{{month="{last_3_months[2]}"}} {monthly_usages[2]}\n'
                "# TYPE plug4_usage_current_week gauge\n"
                f"plug4_usage_current_week {usage_current_week}\n"
                "# TYPE plug4_usage_current_month gauge\n"
                f"plug4_usage_current_month {usage_current_month}\n"
            )

            self.send_response(200)
            self.send_header("Content-type", "text/plain; version=0.0.4")
            self.end_headers()
            self.wfile.write(response.encode())
        else:
            self.send_response(404)
            self.end_headers()

def run_http_server():
    print(f"[INFO] Prometheus exporter running at http://0.0.0.0:{POLL_PORT}/metrics")
    server = HTTPServer(("0.0.0.0", POLL_PORT), MetricsHandler)
    server.serve_forever()

if __name__ == "__main__":
    run_http_server()
