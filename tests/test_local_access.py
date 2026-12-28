"""Local-only access rules of the web server (independent audit, 22 Dec 2026, Important #1).

Binding to 127.0.0.1 keeps other machines out, but not other web sites: a page open in the same browser can make
the browser send requests here. These tests pin the four guards that close that door, one test per guard:

  Host          a request that addresses this server under a foreign name is refused   -> 403  (DNS rebinding)
  Origin        a state-changing request started by another site is refused            -> 403  (CSRF)
  Content-Type  a state-changing request must be application/json                      -> 415  (no simple form POST)
  CSP           the interface may not be framed by another page                        -> frame-ancestors 'none'

plus the body-shape and error-text findings reported with them (Small #2 and #3).
"""
import json
import re
import threading
import urllib.error
import urllib.request

import pytest


@pytest.fixture(scope="module")
def srv():
    import server
    s = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()


@pytest.fixture(scope="module")
def base(srv):
    return f"http://127.0.0.1:{srv.server_address[1]}"


NO_BODY = object()          # distinct from a body that is literally JSON null


def call(url, method="GET", body=NO_BODY, headers=None, ctype="application/json"):
    """One request with exactly the headers given: returns (status, parsed body or raw text)."""
    data = None if body is NO_BODY else json.dumps(body).encode()
    h = {} if data is None else {"Content-Type": ctype}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if r.headers.get_content_type() == "application/json" else raw.decode())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw.decode("utf-8", "replace")


# ------------------------------------------------------------------ Host: DNS rebinding
def test_a_foreign_host_header_is_refused_but_loopback_names_are_served(base, srv):
    port = srv.server_address[1]
    for host in (f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost"):
        code, _ = call(base + "/api/jobs", headers={"Host": host})
        assert code == 200, f"{host} is this server and must be served"
    for host in ("rebind.kotu-site.example", f"rebind.kotu-site.example:{port}", "attacker.test"):
        code, body = call(base + "/api/jobs", headers={"Host": host})
        assert code == 403, f"{host} is not this server: a rebound name must not read the job list"
        assert body["error"] == "this server answers only on localhost"


def test_a_request_without_a_host_header_still_works_for_local_clients(base):
    # Browsers always send Host, so refusing an absent one would only break curl --http1.0 and socket tests.
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", int(base.rsplit(":", 1)[1]), timeout=30)
    c.putrequest("GET", "/api/jobs", skip_host=True, skip_accept_encoding=True)
    c.endheaders()
    assert c.getresponse().status == 200
    c.close()


def test_allowed_hosts_lists_every_loopback_name_with_and_without_the_port():
    import server
    a = server.allowed_hosts(8770)
    for name in ("127.0.0.1", "localhost", "::1", "[::1]"):
        assert name in a and f"{name}:8770" in a
    assert "kotu-site.example" not in a and "kotu-site.example:8770" not in a


def test_extra_demo_hosts_come_only_from_the_environment(monkeypatch):
    import server
    monkeypatch.setenv("REA_ALLOWED_HOSTS", "lab-pc.local, 192.168.1.9")
    a = server.allowed_hosts(8770)
    assert "lab-pc.local" in a and "192.168.1.9:8770" in a
    monkeypatch.delenv("REA_ALLOWED_HOSTS")
    assert "lab-pc.local" not in server.allowed_hosts(8770)


# ------------------------------------------------------------------ Origin: cross-site POST
def test_a_cross_site_origin_cannot_start_a_job(base):
    job = {"tool": "native.orf", "params": {}, "inputs": {"sequence": ">x\nATGAAATAA\n"}}
    for origin in ("https://kotu-site.example", "http://kotu-site.example:8770", "null"):
        code, body = call(base + "/api/jobs", "POST", job, {"Origin": origin})
        assert code == 403, f"{origin} is another site and must not run a job"
        assert body["error"] == "cross-site request refused"


def test_the_interfaces_own_origin_is_accepted(base, srv):
    origin = f"http://127.0.0.1:{srv.server_address[1]}"
    code, body = call(base + "/api/jobs", "POST", {"tool": "native.orf", "params": {}, "inputs": {}}, {"Origin": origin})
    assert code != 403 and body.get("error") != "cross-site request refused"   # refused on its empty input, not its origin


def test_cancel_is_guarded_too_because_it_changes_state(base):
    code, _ = call(base + "/api/jobs/does-not-exist/cancel", "POST", {}, {"Origin": "https://kotu-site.example"})
    assert code == 403


# ------------------------------------------------------------------ Content-Type: simple form POST
def test_a_state_changing_post_must_be_application_json(base):
    job = {"tool": "native.orf", "params": {}, "inputs": {"sequence": ">x\nATGAAATAA\n"}}
    for ctype in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data", ""):
        code, body = call(base + "/api/jobs", "POST", job, ctype=ctype)
        assert code == 415, f"{ctype!r} is a type a cross-site form can send and must be refused"
        assert body["error"] == "Content-Type must be application/json"
    code, _ = call(base + "/api/jobs", "POST", job, ctype="application/json; charset=utf-8")
    assert code == 201, "the interface's own content type, with a charset, must still work"


# ------------------------------------------------------------------ CSP: framing
def test_the_pages_may_not_be_framed(base):
    import server
    assert "frame-ancestors 'none'" in server.CSP and "frame-ancestors 'none'" in server.CSP_CLASSIC
    req = urllib.request.Request(base + "/")
    with urllib.request.urlopen(req, timeout=30) as r:
        assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    with urllib.request.urlopen(urllib.request.Request(base + "/classic"), timeout=30) as r:
        assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


# ------------------------------------------------------------------ Small #2: body shape
def test_a_body_that_is_not_a_json_object_is_refused(base):
    for payload in ([], ["native.orf"], "text", 7, None, True):
        code, body = call(base + "/api/jobs", "POST", payload)
        assert code == 400, f"{payload!r} is not a request object"
        assert body["error"] == "request body must be a JSON object"


# ------------------------------------------------------------------ Small #3: error text
def test_an_internal_error_does_not_describe_the_inside_of_the_server(base, monkeypatch):
    import server

    def boom(*a, **k):
        raise RuntimeError(r"C:\Claude\bitirme\LocalBench\engine\localbench\secret.py line 7: 'JobManager' object broke")

    monkeypatch.setattr(server.JOBS, "submit", boom)
    code, body = call(base + "/api/jobs", "POST", {"tool": "native.orf", "params": {}, "inputs": {}})
    assert code == 500 and body == {"error": "internal error"}
    assert "secret.py" not in json.dumps(body) and "JobManager" not in json.dumps(body)


# ==============================================================================================================
# Second audit, 23 December 2026: the gaps the first round left.
# ==============================================================================================================

# ------------------------------------------------------------------ Small #2: Content-Length the server cannot use
def _raw_post(base, length: str, body: bytes = b"{}", path="/api/jobs") -> tuple[int, str]:
    """POST with a Content-Length value of our own choosing -- urllib would not let us send a broken one."""
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", int(base.rsplit(":", 1)[1]), timeout=15)
    c.putrequest("POST", path, skip_accept_encoding=True)
    c.putheader("Content-Type", "application/json")
    c.putheader("Content-Length", length)
    c.endheaders()
    c.send(body)
    r = c.getresponse()
    out = (r.status, r.read().decode("utf-8", "replace"))
    c.close()
    return out


# (" 2" and an Arabic-Indic "٢" are not in the list: the first is stripped by the header parser before the handler
#  sees it, the second cannot be put on the wire at all -- header values are latin-1.)
@pytest.mark.parametrize("length", ["abc", "-1", "0x10", "1_0", "+5", "2x", "2.0", "9999999999999999999999"])
def test_a_content_length_the_server_cannot_use_is_a_bad_request_not_a_hang(base, length):
    """RFC 9110 allows decimal digits only. int() also reads '+5' and '1_0', and the server would then wait for
    bytes the client never sent -- read(-1) waits until the peer closes the connection."""
    code, text = _raw_post(base, length)
    assert code in (400, 413), f"Content-Length: {length!r} -> {code}"
    if code == 400:
        assert "invalid Content-Length" in text
    assert "int()" not in text and "base 10" not in text          # no Python message in the answer


def test_an_absent_or_empty_content_length_is_read_as_an_empty_body(base):
    code, text = _raw_post(base, "0", b"")
    assert code == 400 and "tool" in text        # an empty body reaches the handler and fails on its missing field
    assert "invalid Content-Length" not in text


def test_a_body_bigger_than_the_limit_is_still_refused_with_413(base):
    import server
    code, text = _raw_post(base, str(server.MAX_BODY + 1))
    assert code == 413 and "request too large" in text


# ------------------------------------------------------------------ Small #3: an Origin without a port
def test_an_origin_without_a_port_is_another_application_not_this_one(base, srv):
    """http://localhost is whatever listens on port 80 -- the port is part of an origin, so it must be sent."""
    for origin in ("http://localhost", "http://127.0.0.1", "https://localhost"):
        code, body = call(base + "/api/jobs", "POST", {"tool": "native.orf", "params": {}, "inputs": {}},
                          {"Origin": origin})
        assert code == 403 and body["error"] == "cross-site request refused", origin
    port = srv.server_address[1]
    assert f"localhost:{port}" in server_mod().allowed_origins(port)
    assert "localhost" not in server_mod().allowed_origins(port)


def server_mod():
    import server
    return server


@pytest.mark.parametrize("order", ["good-first", "bad-first"])
def test_two_host_headers_are_refused_because_either_one_could_be_the_one_that_counts(base, order):
    """A request may carry `Host: localhost` and `Host: evil.example` at once. headers.get() reads the first,
    a proxy in front of the server may route by the second: whichever is "the" host is then a guess, so RFC 9112
    calls the request malformed. Before 23 Dec 2026 the first value was taken and a good-first pair got 200."""
    import http.client
    port = int(base.rsplit(":", 1)[1])
    hosts = [f"localhost:{port}", "rebind.kotu-site.example"]
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    c.putrequest("GET", "/api/jobs", skip_host=True, skip_accept_encoding=True)
    for h in (hosts if order == "good-first" else hosts[::-1]):
        c.putheader("Host", h)
    c.endheaders()
    r = c.getresponse()
    assert r.status == 400 and b"more than one Host header" in r.read()
    c.close()


def test_a_portless_origin_is_accepted_only_where_the_browser_omits_the_port():
    s = server_mod()
    for port in (80, 443):
        assert "localhost" in s.allowed_origins(port) and f"localhost:{port}" in s.allowed_origins(port)
    for port in (8770, 8080, 9000):
        assert "localhost" not in s.allowed_origins(port)
    assert s.allowed_origins(8770) < s.allowed_hosts(8770), "every origin is a host, but not the other way round"


def test_the_host_allowlist_follows_the_address_the_server_was_bound_to(monkeypatch):
    s = server_mod()
    monkeypatch.setattr(s, "BIND_HOST", "192.168.1.9")
    assert "192.168.1.9:8770" in s.allowed_hosts(8770) and "192.168.1.9:8770" in s.allowed_origins(8770)
    monkeypatch.setattr(s, "BIND_HOST", "0.0.0.0")                # a wildcard bind is no name of its own
    assert "0.0.0.0:8770" not in s.allowed_hosts(8770)
    assert "localhost:8770" in s.allowed_hosts(8770)


# ------------------------------------------------------------------ Small #5: the 504 path has no test
def test_a_protocol_step_that_outruns_its_timeout_answers_504_and_cancels_the_job(base, monkeypatch):
    """TimeoutError carries the job id; the handler must cancel that job instead of leaving it running."""
    s = server_mod()
    cancelled = []
    real_cancel = s.JOBS.cancel
    monkeypatch.setattr(s.JOBS, "cancel", lambda jid: (cancelled.append(jid), real_cancel(jid))[1])
    monkeypatch.setattr(s, "PROTOCOL_STEP_TIMEOUT", 0)            # every step is "too slow" now
    code, body = call(base + "/api/protocols/referans/steps/lizozim_pepstats", "POST", {})
    assert code == 504, body
    assert body["error"] == "step did not finish in time; the job was cancelled"
    assert body["job_id"] and cancelled == [body["job_id"]]
    import time
    for _ in range(300):                                          # the worker notices the flag when it picks the job up
        status = s.JOBS.get(body["job_id"])["status"]
        if status in ("cancelled", "done", "failed"):
            break
        time.sleep(0.1)
    assert status in ("cancelled", "done", "failed"), "a cancelled step must not stay queued for ever"


# ------------------------------------------------------------------ the interface obeys its own Content-Type rule
def test_every_state_changing_request_in_the_interface_sends_json(base):
    """The /classic cancel button sent no Content-Type and got 415 from 22 to 23 Dec 2026 -- nobody noticed,
    because the guard has a test and the pages that must satisfy it did not. This is that test."""
    import pathlib
    import re
    static = pathlib.Path(server_mod().__file__).resolve().parent / "static"
    files = sorted(list(static.glob("*.js")) + list(static.glob("*.html")))
    assert len(files) > 10, static
    posts = 0
    for f in files:
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(r"""method\s*:\s*["'](POST|PUT|DELETE|PATCH)["']""", text):
            posts += 1
            call_text = text[max(0, m.start() - 400):m.start() + 400]
            assert re.search(r"""Content-Type["']?\s*:\s*["']application/json""", call_text), \
                f"{f.name}: a POST near offset {m.start()} does not declare application/json"
    assert posts >= 3, "the scan found almost no POST: the pattern stopped matching the code"


# ------------------------------------------------------------------ PR #7 audit Important #1 + Small #2
@pytest.mark.parametrize("env_hosts,host_hdr,origin_hdr", [
    ("abc-def.trycloudflare.com", "abc-def.trycloudflare.com", "https://abc-def.trycloudflare.com"),
    ("localhost:9000,127.0.0.1:9000", "localhost:9000", "http://localhost:9000"),
    ("ad-space.hf.space", "ad-space.hf.space", "https://ad-space.hf.space"),
    ("192.168.1.9", "192.168.1.9:8770", "http://192.168.1.9:8770"),
])
def test_documented_remote_demo_setups_allow_get_and_post_without_double_ports(
        base, srv, monkeypatch, env_hosts, host_hdr, origin_hdr):
    """Cloudflare tunnel, Docker -p 9000:8770, HF Space, and LAN demos must pass both Host and Origin checks."""
    s = server_mod()
    port = srv.server_address[1]
    monkeypatch.setenv("REA_ALLOWED_HOSTS", env_hosts)
    if ":8770" in host_hdr:
        host_hdr = host_hdr.replace(":8770", f":{port}")
        origin_hdr = origin_hdr.replace(":8770", f":{port}")

    # Small #2: an entry that already carries a port must never get `:{port}` appended a second time.
    if ":" in host_hdr:
        assert f"{host_hdr}:{port}" not in s.allowed_hosts(port)
        assert f"{host_hdr}:{port}" not in s.allowed_origins(port)

    code_get, _ = call(base + "/api/jobs", headers={"Host": host_hdr})
    assert code_get == 200, f"GET refused for {host_hdr}"

    code_post, body = call(
        base + "/api/jobs", "POST", {"tool": "nonexistent.tool", "params": {}, "inputs": {}},
        headers={"Host": host_hdr, "Origin": origin_hdr},
    )
    # 400 from handler proves the request cleared both Host and Origin guards (not 403).
    assert code_post == 400 and "cross-site" not in json.dumps(body), (code_post, body)

    # Bare http://localhost is STILL refused even when localhost:9000 is allowed.
    code_bare, body_bare = call(
        base + "/api/jobs", "POST", {"tool": "nonexistent.tool", "params": {}, "inputs": {}},
        headers={"Host": host_hdr, "Origin": "http://localhost"},
    )
    assert code_bare == 403 and body_bare["error"] == "cross-site request refused"
