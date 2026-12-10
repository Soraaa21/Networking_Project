
import json

from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from concurrent.futures import ThreadPoolExecutor
from netmiko import ConnectHandler

from netmiko.exceptions import (
    NetmikoTimeoutException,
    NetmikoAuthenticationException
)

BASE_DIR = Path(__file__).resolve().parent

DEVICES = [
    {"name": "MT4", "host": "192.168.56.14"},
    {"name": "MT5", "host": "192.168.56.15"},
    {"name": "MT6", "host": "192.168.56.16"}
]

PORT = 8080


def get_device_data(device, password):

    try:
        with ConnectHandler(
            device_type="mikrotik_routeros",
            host=device["host"],
            username="admin",
            password=password,
            ssh_strict=True,
            system_host_keys=True,
            conn_timeout=10
        ) as connection:

            vlans = connection.send_command(
                "/interface bridge vlan print detail without-paging",
                read_timeout=25,
                cmd_verify=False
            )

            ports = connection.send_command(
                "/interface bridge port print detail without-paging",
                read_timeout=25,
                cmd_verify=False
            )

            return {
                "name": device["name"],
                "host": device["host"],
                "success": True,
                "vlans": vlans,
                "ports": ports
            }

    except NetmikoTimeoutException:
        message = "Connection timed out."

    except NetmikoAuthenticationException:
        message = "Authentication failed."

    except Exception:
        message = "SSH connection or command failed. Check connectivity and SSH host keys."

    return {
        "name": device["name"],
        "host": device["host"],
        "success": False,
        "error": message
    }


class DashboardHandler(BaseHTTPRequestHandler):

    def send_json(self, data, status=200):

        body = json.dumps(data).encode("utf-8")

        self.send_response(status)
        self.send_header(
            "Content-Type",
            "application/json"
        )
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        self.wfile.write(body)

    def valid_host(self):

        return self.headers.get("Host") in [
            "127.0.0.1:8080",
            "localhost:8080"
        ]

    def do_GET(self):

        if not self.valid_host():
            self.send_error(403)
            return

        files = {
            "/": ("index.html", "text/html"),
            "/style.css": ("style.css", "text/css")
        }

        if self.path not in files:
            self.send_error(404)
            return

        filename, content_type = files[self.path]

        file_path = BASE_DIR / filename

        if not file_path.exists():
            self.send_error(404)
            return

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        self.wfile.write(file_path.read_bytes())

    def do_POST(self):

        if not self.valid_host():
            self.send_json({"error": "Forbidden"}, 403)
            return

        if self.headers.get("Origin") not in [
            "http://127.0.0.1:8080",
            "http://localhost:8080"
        ]:
            self.send_json({"error": "Forbidden"}, 403)
            return

        if self.path != "/api/devices":
            self.send_error(404)
            return

        try:
            length = int(
                self.headers.get("Content-Length", "0")
            )

            if not 0 < length <= 10000:
                raise ValueError()

            data = json.loads(
                self.rfile.read(length)
            )

            passwords = data["passwords"]

            for device in DEVICES:

                password = passwords[device["name"]]

                if not isinstance(password, str):
                    raise ValueError()

                if not password or len(password) > 512:
                    raise ValueError()

        except (ValueError, KeyError, TypeError):

            self.send_json(
                {"error": "Enter all router passwords."},
                400
            )

            return

        with ThreadPoolExecutor(max_workers=3) as executor:

            futures = [
                executor.submit(
                    get_device_data,
                    device,
                    passwords[device["name"]]
                )
                for device in DEVICES
            ]

            results = [
                future.result()
                for future in futures
            ]

        self.send_json(results)


if __name__ == "__main__":

    print("====================================")
    print("      VLANET WEB DASHBOARD")
    print("====================================")
    print("Server: http://127.0.0.1:8080")
    print("Press Ctrl+C to stop.")

    with ThreadingHTTPServer(
        ("127.0.0.1", PORT),
        DashboardHandler
    ) as server:

        try:
            server.serve_forever()

        except KeyboardInterrupt:
            print("\nServer stopped.")
