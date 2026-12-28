"""The browser service's Unix socket can appear after the bridge has started (it is created
only once Chromium is up); requests must use it as soon as it exists."""

from __future__ import annotations

import json
import socketserver
import tempfile
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import pytest

from aichain.gateways.web import BrowserServiceProvider, WebError


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        out = json.dumps({"url": body.get("url"), "text": "ok"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def address_string(self) -> str:
        return "uds"

    def log_message(self, *args) -> None:
        pass


class _UnixHTTPServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def test_socket_created_after_provider_is_used():
    with tempfile.TemporaryDirectory(dir="/tmp") as d:  # short path: AF_UNIX limit
        sock = Path(d) / "b.sock"
        # Nothing listens on this TCP port, like on the server.
        provider = BrowserServiceProvider("http://127.0.0.1:9", timeout=2,
                                          socket_fallback=str(sock))
        with pytest.raises(WebError, match="unreachable"):
            provider.fetch("https://example.org", 1000)

        server = _UnixHTTPServer(str(sock), _Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            assert provider.fetch("https://example.org", 1000)["text"] == "ok"
        finally:
            server.shutdown()
            server.server_close()


def test_fixed_unix_address_still_works():
    with tempfile.TemporaryDirectory(dir="/tmp") as d:
        sock = Path(d) / "b.sock"
        server = _UnixHTTPServer(str(sock), _Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            provider = BrowserServiceProvider(f"unix:{sock}", timeout=2)
            assert provider.search("q", 3)["text"] == "ok"
        finally:
            server.shutdown()
            server.server_close()
