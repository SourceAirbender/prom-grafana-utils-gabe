import time
import threading
from prometheus_client import start_http_server, Gauge
import speedtest
import logging
import os

# log
logging.basicConfig(level=logging.INFO)

EXPORTER_PORT = int(os.environ.get("SPEEDTEST_EXPORTER_PORT", "8000"))
SPEEDTEST_INTERVAL = int(os.environ.get("SPEEDTEST_INTERVAL_SEC", "900"))

# prom metrics
download_speed = Gauge('download', 'Download speed in bits per second')
upload_speed = Gauge('upload', 'Upload speed in bits per second')
ping_latency = Gauge('ping', 'Ping latency in milliseconds')

def run_speedtest():
    while True:
        try:
            logging.info("Running speedtest...")
            s = speedtest.Speedtest()
            s.get_best_server()
            s.download()
            s.upload()
            results = s.results.dict()

            # update prom metrics
            download_speed.set(results['download'])  # bps
            upload_speed.set(results['upload'])      # bps
            ping_latency.set(results['ping'])        # ms

            logging.info(
                f"Download: {results['download']} bps, "
                f"Upload: {results['upload']} bps, "
                f"Ping: {results['ping']} ms"
            )

        except Exception as e:
            logging.error(f"Error during speedtest: {e}")

        time.sleep(SPEEDTEST_INTERVAL)

if __name__ == "__main__":
    # start server
    start_http_server(EXPORTER_PORT)
    logging.info(f"Prometheus metrics server started on port {EXPORTER_PORT}")

    # run speedtest in the background
    thread = threading.Thread(target=run_speedtest)
    thread.start()

    while True:
        time.sleep(3600)
