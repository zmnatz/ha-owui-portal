"""Answer "Open Web UI" in Home Assistant with a page that goes on to Portal's Admin.

The integration serves Admin at Home Assistant's own address, whatever that is.
This runs as Portal's user, and always sends the same page.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# The default for ingress_port in config.yaml.
PORT = 8099
PAGE = b"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<meta name="color-scheme" content="light dark">
<title>Open WebUI Portal</title>
<style>body { font: 16px/1.5 system-ui, sans-serif; max-width: 34em; margin: 3em auto; padding: 0 1em }</style>
<p id="text">Opening Portal's Admin page...</p>
<p id="direct" hidden>On your home network you can also <a target="_blank" rel="noopener">open Admin at the app's own port</a>.</p>
<script>
(async () => {
  const admin = '/portal/admin';
  let problem;
  try {
    const response = await fetch(admin, { cache: 'no-store' });
    if (response.ok) return location.replace(admin);
    problem = response.status === 404
      ? 'Home Assistant does not have this page yet. Restart it if you just installed or updated the app. Otherwise the integration needs an update.'
      : await response.text();
  } catch {
    problem = 'Home Assistant did not answer. Try again in a moment.';
  }
  document.getElementById('text').textContent = problem;
  const direct = document.getElementById('direct');
  direct.querySelector('a').href = `http://${location.hostname}:8000/admin`;
  direct.hidden = false;
})();
</script>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *_: object) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
