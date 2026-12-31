"""Hand a single confirmed crop to the user's browser for visual search."""

import base64
import secrets
import subprocess
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import desktop

LENS_ORIGIN = "https://lens.google.com"
PASTE_PAGES = {
    "google": "https://www.google.com/imghp",
    "yandex": "https://yandex.com/images/",
}


def _open(url: str):
    try:
        return subprocess.Popen(["xdg-open", url], start_new_session=True)
    except OSError as exc:
        raise RuntimeError("Could not start the default browser") from exc


def copy_and_open(crop_png: bytes, provider: str):
    """The provider gets the image only when the user pastes it in the browser."""
    url = PASTE_PAGES[provider]
    desktop.copy(crop_png, "image/png")
    browser = _open(url)
    try:
        if browser.wait(timeout=0.5):
            raise RuntimeError("Image copied, but the browser did not open")
    except subprocess.TimeoutExpired:
        # Some launchers live as long as the browser.
        pass


def _lens_form(png: bytes, nonce: str) -> bytes:
    # Browser navigation keeps both the POST and its result in the same profile.
    # A direct Python POST followed by xdg-open of the redirect splits them.
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Waycircle · Google Lens</title>
<body>
<p id="status">Opening Google Lens…</p>
<noscript>Enable JavaScript or use Copy &amp; open in Waycircle.</noscript>
<form hidden method="post" enctype="multipart/form-data"
      action="{LENS_ORIGIN}/v3/upload">
  <input type="file" name="encoded_image">
</form>
<script nonce="{nonce}">
const form = document.forms[0];
try {{
  const raw = atob("{base64.b64encode(png).decode("ascii")}");
  const bytes = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; ++i) bytes[i] = raw.charCodeAt(i);
  const transfer = new DataTransfer();
  transfer.items.add(new File([bytes], "waycircle.png", {{type: "image/png"}}));
  form.elements.encoded_image.files = transfer.files;
  if (!form.elements.encoded_image.files.length) throw new Error();
  form.action += "?stcs=" + Date.now();
  form.submit();
}} catch {{
  document.getElementById("status").textContent =
    "Could not send the image. Use Copy & open in Waycircle, then paste into Google Images.";
}}
</script></body></html>""".encode()


class _CropPage(BaseHTTPRequestHandler):
    timeout = 2

    def log_message(self, *args):
        # Keep the one-use URL out of logs.
        pass

    def do_GET(self):
        server = self.server
        if self.path != server.path or self.headers.get("Host") != server.host:
            self.send_error(404)
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(server.page)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'none'; script-src 'nonce-{server.nonce}'; "
            f"form-action {LENS_ORIGIN} https://*.google.com; frame-ancestors 'none'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(server.page)
        server.delivered = True


def open_lens(crop_png: bytes, *, timeout: float = 15):
    """Serve one in-memory form over loopback. No account access or temporary files."""
    with HTTPServer(("127.0.0.1", 0), _CropPage) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        server.path = "/" + secrets.token_urlsafe(32)
        server.nonce = secrets.token_urlsafe(18)
        server.page = _lens_form(crop_png, server.nonce)
        server.delivered = False
        server.timeout = 0.2
        browser = _open(f"http://{server.host}{server.path}")
        deadline = time.monotonic() + timeout
        while not server.delivered:
            if browser.poll() not in (None, 0):
                raise RuntimeError("Could not open the default browser")
            if time.monotonic() >= deadline:
                raise RuntimeError("Browser did not load the crop. Try Copy & open.")
            server.handle_request()
