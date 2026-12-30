#!/usr/local/bin/python3 -IB
"""Answer "Open Web UI" in Home Assistant with Portal's Admin, and a link to its viewer.

The integration serves Admin at Home Assistant's own address, whatever that is.
This runs as Portal's user, and always sends the same page.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# The default for ingress_port in config.yaml.
PORT = 8099
PAGE = b"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<meta name="color-scheme" content="light dark">
<title>Open WebUI Portal</title>
<style>
  body { font: 16px/1.5 system-ui, sans-serif; margin: 0; height: 100vh; display: flex; flex-direction: column }
  nav { display: flex; flex-wrap: wrap; gap: 0 1.5em; padding: .5em 1em; border-bottom: 1px solid #8886 }
  p { max-width: 34em; margin: 3em auto; padding: 0 1em }
  iframe { flex: 1; border: 0 }
</style>
<nav>
  <a target="_blank" rel="noopener" href="/portal/admin">Open Admin in a new tab</a>
  <a target="_blank" rel="noopener" href="/portal">Open the viewer, to use this browser as a screen</a>
  <a target="_blank" rel="noopener" id="direct-portal" href="" hidden>Open Portal directly (port 8000)</a>
</nav>
<p id="text">Opening Portal's Admin page...</p>
<script>
(async () => {
  const admin = '/portal/admin', text = document.getElementById('text');
  let problem;
  try {
    const response = await fetch(admin, { cache: 'no-store' });
    if (response.ok) {
      const frame = document.createElement('iframe');
      frame.src = admin;
      frame.title = "Portal's Admin";
      return text.replaceWith(frame);
    }
    problem = response.status === 404
      ? 'Portal is not connected to Home Assistant yet. Add the Open WebUI Portal integration from Settings > Marketplace, and confirm the connection. If it is there already, update it, and restart Home Assistant if it asks.'
      : await response.text();
  } catch {
    problem = 'Home Assistant did not answer. Try again in a moment.';
  }
  text.textContent = problem;
})();

// Try to reach Portal directly on port 8000 using the LAN IP
(async () => {
  const link = document.getElementById('direct-portal');
  try {
    const response = await fetch('/portal/lan-ip', { cache: 'no-store' });
    if (response.ok) {
      const ip = await response.text();
      link.href = 'http://' + ip + ':8000/';
      link.hidden = false;
    }
  } catch {
    // Port not reachable or no LAN IP, keep link hidden
  }
})();
</script>
</html>
"""


LAN_IP_PATH = Path("/data/portal_lan_ip")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/portal/lan-ip":
            self._serve_lan_ip()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(PAGE)

    def _serve_lan_ip(self) -> None:
        try:
            ip = LAN_IP_PATH.read_text().strip()
            if ip:
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(ip.encode())
                return
        except OSError:
            pass
        self.send_response(404)
        self.end_headers()

    def log_message(self, *_: object) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
