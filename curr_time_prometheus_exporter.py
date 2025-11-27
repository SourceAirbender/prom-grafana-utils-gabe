from prometheus_client import start_http_server, Gauge
from datetime import datetime 
import time
import os

current_time_gauge = Gauge('script_current_unix_time', 'Current UNIX time in seconds')

PORT = int(os.environ.get("TIME_EXPORTER_PORT", "8250"))
INTERVAL = float(os.environ.get("TIME_EXPORTER_INTERVAL", "10"))

def update_time():
    current_time_gauge.set(time.time())

if __name__ == '__main__':
    start_http_server(PORT)
    while True:
        update_time()
        time.sleep(INTERVAL)
