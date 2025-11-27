from http.server import BaseHTTPRequestHandler, HTTPServer
from prometheus_client import Gauge, generate_latest, REGISTRY
from bs4 import BeautifulSoup
import urllib.request
import os

MINIDLNA_URL = os.environ.get("MINIDLNA_URL", "http://127.0.0.1:8200/")
EXPORTER_PORT = int(os.environ.get("MINIDLNA_EXPORTER_PORT", "9312"))

file_count_gauge = Gauge("minidlna_files", "MiniDLNA file count", ["type"])
connected_clients_gauge = Gauge("minidlna_connected_clients_total", "Total active clients")
client_info_gauge = Gauge(
    "minidlna_client_info",
    "All MiniDLNA clients with connection status",
    ["ip", "mac", "type", "active"]
)

def scrape_minidlna_status():
    try:
        response = urllib.request.urlopen(MINIDLNA_URL)
        html = response.read()
        soup = BeautifulSoup(html, 'html.parser')
        tables = soup.find_all('table')

        rows = tables[0].find_all('tr')
        for row in rows:
            cells = row.find_all('td')
            if len(cells) == 2:
                file_type = cells[0].text.strip().lower().replace(' files', '')
                count = int(cells[1].text.strip())
                file_count_gauge.labels(type=file_type).set(count)

        # info
        client_rows = tables[1].find_all('tr')[1:]
        active_count = 0

        # clear old info
        client_info_gauge._metrics.clear()

        for row in client_rows:
            cells = row.find_all('td')
            if len(cells) >= 5:
                client_type = cells[1].text.strip()
                ip = cells[2].text.strip()
                mac = cells[3].text.strip()
                try:
                    connections = int(cells[4].text.strip())
                    is_active = "1" if connections > 0 else "0"
                    if is_active == "1":
                        active_count += 1
                    client_info_gauge.labels(
                        ip=ip, mac=mac, type=client_type, active=is_active
                    ).set(1)
                except ValueError:
                    pass

        connected_clients_gauge.set(active_count)

    except Exception as e:
        print(f"[ERROR] Failed to scrape MiniDLNA status: {e}")

class MetricsHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/metrics":
            scrape_minidlna_status()
            metrics = generate_latest(REGISTRY)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(metrics)))
            self.end_headers()
            self.wfile.write(metrics)
        else:
            self.send_response(404)
            self.end_headers()

def run_exporter():
    print(f"Starting MiniDLNA exporter on port {EXPORTER_PORT}")
    server = HTTPServer(("", EXPORTER_PORT), MetricsHandler)
    server.serve_forever()

if __name__ == "__main__":
    run_exporter()
