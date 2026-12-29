"""Answer "Open Web UI" in Home Assistant with Portal's Admin, and a link to its viewer.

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
<style>
  body { font: 16px/1.5 system-ui, sans-serif; margin: 0; height: 100vh; display: flex; flex-direction: column }
  nav { display: flex; flex-wrap: wrap; gap: 0 1.5em; padding: .5em 1em; border-bottom: 1px solid #8886 }
  p { max-width: 34em; margin: 3em auto; padding: 0 1em }
  iframe { flex: 1; border: 0 }
</style>
<nav>
  <a target="_blank" rel="noopener" href="/portal/admin">Open Admin in a new tab</a>
  <a target="_blank" rel="noopener" href="/portal">Open the viewer, to use this browser as a screen</a>
</nav>
<p id="text">Opening Portal's Admin page...</p>
<p id="direct" hidden>On your home network you can also <a target="_blank" rel="noopener">open Admin at the app's own port</a>.</p>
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
      ? 'Home Assistant does not have this page yet. Restart it if you just installed or updated the app. Otherwise the integration needs an update.'
      : await response.text();
  } catch {
    problem = 'Home Assistant did not answer. Try again in a moment.';
  }
  text.textContent = problem;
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
