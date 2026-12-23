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
        raise RuntimeError(r"C:\Claude\bitirme\REA-Lab\engine\rea\secret.py line 7: 'JobManager' object broke")

    monkeypatch.setattr(server.JOBS, "submit", boom)
    code, body = call(base + "/api/jobs", "POST", {"tool": "native.orf", "params": {}, "inputs": {}})
    assert code == 500 and body == {"error": "internal error"}
    assert "secret.py" not in json.dumps(body) and "JobManager" not in json.dumps(body)
