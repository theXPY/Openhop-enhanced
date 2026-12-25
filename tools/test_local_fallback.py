"""Offline: openhop_urlopen retries through openhop's local proxy when direct egress fails.

Never touches the real config/state: everything is fake openers; local_proxy_open is stubbed.
usage: python tools\\test_local_fallback.py
"""
from __future__ import annotations

import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
SRC = Path(__file__).resolve().parent.parent / "src"
sys.path.insert(0, str(SRC))

import ouc_common as oc  # noqa: E402

passed = failed = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS {name}")
    else:
        failed += 1
        print(f"FAIL {name} {detail}")


class FakeResp:
    def __init__(self, body: bytes = b"ok"):
        self.body = body

    def read(self, n: int = -1):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeOpener:
    def __init__(self, fail: Exception | None = None, body: bytes = b"ok"):
        self.fail = fail
        self.seen: list[tuple] = []
        self.body = body

    def open(self, req, timeout=None):
        self.seen.append((req.full_url, req.get_method(), req.data, dict(req.header_items()), timeout))
        if self.fail:
            raise self.fail
        return FakeResp(self.body)


orig_build = urllib.request.build_opener
orig_local = oc.local_proxy_open
orig_port = oc.SERVICE_PROXY_PORT
direct = FakeOpener()
proxied = FakeOpener()


def fake_build(handler):
    # ProxyHandler({"http": ..., "https": ...}) -> proxied; ProxyHandler({}) -> direct
    handlers = getattr(handler, "proxies", {})
    return proxied if handlers else direct


urllib.request.build_opener = fake_build
oc.local_proxy_open = lambda timeout=0.3, wait=0.0: True

try:
    # 1. direct works -> proxy is never used
    oc.SERVICE_PROXY_PORT = 41987
    direct.fail = None
    direct.seen.clear()
    proxied.seen.clear()
    req = urllib.request.Request("https://openhop.cfd/api/x", data=b"{}", headers={"User-Agent": "t"}, method="POST")
    with oc.openhop_urlopen(req, timeout=5) as r:
        check("direct success returns body", r.read() == b"ok")
    check("direct success never touches the proxy", proxied.seen == [] and len(direct.seen) == 1, str(proxied.seen))
    check("direct request keeps method/data/headers", direct.seen[0][:4] == ("https://openhop.cfd/api/x", "POST", b"{}", {"User-agent": "t"}), str(direct.seen))

    # 2. direct fails (TLS reset) with local proxy open -> retried through proxy
    direct.fail = urllib.error.URLError("ssl reset")
    direct.seen.clear()
    proxied.seen.clear()
    proxied.fail = None
    with oc.openhop_urlopen(req, timeout=7) as r:
        check("proxy retry returns body", r.read() == b"ok")
    check("proxy retry used once", len(direct.seen) == 1 and len(proxied.seen) == 1)
    check("retry rebuilds the request", proxied.seen[0][:4] == ("https://openhop.cfd/api/x", "POST", b"{}", {"User-agent": "t"}), str(proxied.seen))
    check("retry keeps timeout", proxied.seen[0][4] == 7, str(proxied.seen))

    # 3. direct fails and local proxy is closed -> original direct error, no proxy attempt
    direct.seen.clear()
    proxied.seen.clear()
    oc.local_proxy_open = lambda timeout=0.3, wait=0.0: False
    try:
        oc.openhop_urlopen(req, timeout=5)
        check("no proxy -> raises", False)
    except urllib.error.URLError as exc:
        check("no proxy -> original direct error", "ssl reset" in str(exc.reason), repr(exc))
    check("no proxy -> proxy opener never used", proxied.seen == [])

    # 4. direct HTTP error (real server answer) is never retried
    oc.local_proxy_open = lambda timeout=0.3, wait=0.0: True
    direct.seen.clear()
    proxied.seen.clear()
    direct.fail = urllib.error.HTTPError("https://openhop.cfd/api/x", 404, "Not Found", {}, None)
    try:
        oc.openhop_urlopen(req, timeout=5)
        check("HTTPError propagates", False)
    except urllib.error.HTTPError as exc:
        check("HTTPError propagates", exc.code == 404)
    check("HTTPError is not retried via proxy", proxied.seen == [], str(proxied.seen))

    # 5. localhost request is never sent via proxy
    direct.seen.clear()
    proxied.seen.clear()
    direct.fail = urllib.error.URLError("refused")
    lreq = urllib.request.Request("http://127.0.0.1:4096/app", method="GET")
    try:
        oc.openhop_urlopen(lreq, timeout=3)
        check("localhost failure raises", False)
    except urllib.error.URLError:
        check("localhost failure raises", True)
    check("localhost is not retried via proxy", proxied.seen == [], str(proxied.seen))

    # 6. proxy also fails -> the proxy error is raised (chained from the direct one)
    direct.fail = urllib.error.URLError("direct down")
    proxied.fail = urllib.error.URLError("proxy down")
    try:
        oc.openhop_urlopen(req, timeout=4)
        check("both fail raises", False)
    except urllib.error.URLError as exc:
        check("both fail raises proxy error", "proxy down" in str(exc.reason), repr(exc))
        check("proxy error is chained from direct error", isinstance(exc.__cause__, urllib.error.URLError), repr(exc.__cause__))
finally:
    urllib.request.build_opener = orig_build
    oc.local_proxy_open = orig_local
    oc.SERVICE_PROXY_PORT = orig_port

print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
