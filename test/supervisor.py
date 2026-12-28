"""Stand in for the Supervisor: write down what the app sends."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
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
