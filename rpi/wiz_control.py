#!/usr/bin/env python3
"""Small HTTP-to-WiZ bridge for local control from the dashboard."""
import json
import os
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.getenv("WIZ_HTTP_PORT", "8766"))
WIZ_PORT = 38899
LIGHTS = json.loads(os.getenv("WIZ_LIGHTS", "{}"))


def send(light, method, params=None):
    address = LIGHTS[light]
    message = {"id": 1, "method": method, "params": params or {}}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(2)
        sock.sendto(json.dumps(message).encode(), (address, WIZ_PORT))
        response, _ = sock.recvfrom(4096)
    return json.loads(response.decode())


class Handler(BaseHTTPRequestHandler):
    def send_json(self, status, value):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/lights":
            result = {}
            for name in LIGHTS:
                try:
                    result[name] = send(name, "getPilot")
                except Exception as exc:
                    result[name] = {"error": str(exc)}
            self.send_json(200, result)
        else:
            self.send_json(404, {"error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/api/lights/"):
            self.send_json(404, {"error": "not found"})
            return
        name, _, action = self.path.removeprefix("/api/lights/").partition("/")
        if name not in LIGHTS:
            self.send_json(404, {"error": "unknown light"})
            return
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        if action == "on":
            params = {"state": True}
        elif action == "off":
            params = {"state": False}
        elif action == "pilot":
            params = {k: payload[k] for k in ("dimming", "r", "g", "b", "temp") if k in payload}
        else:
            self.send_json(404, {"error": "unknown action"})
            return
        try:
            self.send_json(200, send(name, "setPilot", params))
        except Exception as exc:
            self.send_json(502, {"error": str(exc)})

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
