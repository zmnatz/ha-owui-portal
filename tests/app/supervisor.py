"""Stand in for the Supervisor: write down what the app sends."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer


# What the app asks for: its port, and the addresses of the machine.
ANSWERS = {
    "/addons/self/info": {"network": {"8000/tcp": 8001}},
    "/network/info": {
        "interfaces": [
            {"primary": False, "connected": False, "ipv4": None},
            {"primary": False, "connected": True, "ipv4": {"address": ["10.1.0.5/24"]}},
            {"primary": True, "connected": True, "ipv4": {"address": ["192.168.1.5/24"]}},
        ]
    },
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.headers["Authorization"] == "Bearer supervisor-token" and self.path in ANSWERS
        self.send_response(200 if ok else 403)
        self.end_headers()
        self.wfile.write(json.dumps({"result": "ok", "data": ANSWERS.get(self.path)}).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ok = self.headers["Authorization"] == "Bearer supervisor-token"
        print(json.dumps({"path": self.path, "ok": ok, "body": body}), flush=True)
        self.send_response(200 if ok else 401)
        self.end_headers()
        self.wfile.write(b'{"result": "ok", "data": {}}')

    def log_message(self, *_):
        pass


HTTPServer(("", 80), Handler).serve_forever()
