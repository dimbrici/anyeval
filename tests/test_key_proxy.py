"""The key proxy: the trial holds a dummy key, the proxy swaps in the real one."""

import json
import shutil
import socket
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

PROXY = Path(__file__).resolve().parents[1] / "eval" / "proxy" / "proxy.mjs"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


class Upstream(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["content-length"]))
        type(self).seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        self.send_response(201)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok": true}')

    def log_message(self, *args):
        pass


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def proxy(tmp_path):
    Upstream.seen = []
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    processes = []

    def start(**env):
        key = tmp_path / "key"
        key.write_text("real-secret\n")
        port = free_port()
        process = subprocess.Popen(
            ["node", str(PROXY)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env={
                "PATH": str(Path(shutil.which("node")).parent),
                "PORT": str(port),
                "KEY_FILE": str(key),
                "UPSTREAM_BASE": f"http://127.0.0.1:{upstream.server_port}/provider",
                **env,
            },
        )
        processes.append(process)
        url = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(url + "/healthz", timeout=1)
                return url, process
            except OSError:
                time.sleep(0.05)
        raise AssertionError("the proxy did not start")

    yield start
    for process in processes:
        process.kill()
    upstream.shutdown()


def post(url):
    request = urllib.request.Request(
        url + "/v1/chat/completions",
        data=json.dumps({"model": "m"}).encode(),
        headers={"authorization": "Bearer dummy", "x-api-key": "dummy", "x-extra": "kept"},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.status, response.read()


def test_the_real_key_replaces_the_dummy_and_the_answer_comes_back(proxy):
    url, process = proxy()
    assert post(url) == (201, b'{"ok": true}')
    [(path, headers, body)] = Upstream.seen
    assert path == "/provider/v1/chat/completions" and json.loads(body) == {"model": "m"}
    assert headers["authorization"] == "Bearer real-secret" and "x-api-key" not in headers
    assert headers["x-extra"] == "kept"
    process.kill()
    assert "real-secret" not in process.communicate()[0]


def test_a_key_header_other_than_authorization_gets_the_bare_key(proxy):
    url, _ = proxy(KEY_HEADER="x-api-key")
    post(url)
    [(_, headers, _)] = Upstream.seen
    assert headers["x-api-key"] == "real-secret" and "authorization" not in headers
