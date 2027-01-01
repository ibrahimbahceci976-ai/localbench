"""The local AI connector: loopback is a structural guarantee, and a missing server is never an exception.

The two properties worth a test are the two the feature is trusted on:

* an evidence card cannot leave this machine through this connector -- not by editing config/ai.json, not by
  exporting HTTP_PROXY, and not by pointing a hostname at 127.0.0.1;
* the interface can always render a status, because ``status()`` reports a reason instead of raising.

The server-facing tests run against a throwaway ``http.server`` on 127.0.0.1, which is a real loopback endpoint
speaking the same small OpenAI subset; no model and no network are involved.
"""
import ast
import json
import os
import pathlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from localbench.ai import connector

ROOT = pathlib.Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- fake local server
class _Fake(BaseHTTPRequestHandler):
    models = ["qwen2.5:3b-instruct-q4_K_M"]
    reply = {"model": "qwen2.5:3b-instruct-q4_K_M", "choices": [{"message": {"role": "assistant",
             "content": "Tm 59,8 °C'dir [R1]."}, "finish_reason": "stop"}], "usage": {"total_tokens": 42}}
    seen: list = []
    status_code = 200
    body_override = None
    redirect_to = None                                           # (code, Location) -> answer every path with it

    def log_message(self, *a):                                   # keep pytest output clean
        pass

    def _send(self, obj, code=200):
        raw = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _redirect(self) -> bool:
        if type(self).redirect_to is None:
            return False
        code, location = type(self).redirect_to
        self.send_response(code)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()
        return True

    def do_GET(self):
        if self._redirect():
            return
        if self.path.endswith("/models"):
            self._send({"data": [{"id": m} for m in type(self).models]})
        else:
            self._send({"error": "no"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        type(self).seen.append({"path": self.path, "body": body, "headers": dict(self.headers)})
        if self._redirect():
            return
        if type(self).body_override is not None:
            self._send(type(self).body_override, type(self).status_code)
        else:
            self._send(type(self).reply, type(self).status_code)


@pytest.fixture
def fake_server():
    _Fake.seen = []
    _Fake.status_code = 200
    _Fake.body_override = None
    _Fake.redirect_to = None
    _Fake.models = ["qwen2.5:3b-instruct-q4_K_M"]
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{srv.server_address[1]}/v1"
    finally:
        srv.shutdown()
        srv.server_close()


def model(base_url, name="qwen2.5:3b-instruct-q4_K_M", **kw):
    return connector.LocalModel(base_url, name, timeout_s=10, **kw)


# ---------------------------------------------------------------- loopback lock
@pytest.mark.parametrize("url", [
    "https://api.openai.com/v1",                      # a paid endpoint, refused on the scheme alone
    "http://openrouter.ai/api/v1",
    "http://192.168.1.50:11434/v1",                   # another machine on the LAN is not this machine
    "http://127.0.0.1.nip.io:11434/v1",               # a name that resolves to 127.0.0.1 is still a name
    "http://localhost.evil.test:11434/v1",
    "http://[2001:db8::1]:8080/v1",
    "http://:11434/v1",
    "https://127.0.0.1:11434/v1",                     # TLS means a proxy or a tunnel, not a local server
])
def test_only_a_literal_loopback_address_is_accepted(url):
    with pytest.raises(connector.LoopbackOnly) as e:
        connector.check_loopback(url)
    assert e.value.reason == "refused"


@pytest.mark.parametrize("url,host", [
    ("http://127.0.0.1:11434/v1", "127.0.0.1"),
    ("http://localhost:8080/v1", "localhost"),
    ("http://LOCALHOST:1234/v1", "localhost"),
    ("http://[::1]:11434/v1", "::1"),
])
def test_loopback_urls_pass_and_report_their_host(url, host):
    assert connector.check_loopback(url) == host


def test_credentials_in_the_url_are_refused_even_on_loopback():
    with pytest.raises(connector.LoopbackOnly):
        connector.check_loopback("http://user:key@127.0.0.1:11434/v1")
    with pytest.raises(connector.LoopbackOnly):
        connector.check_loopback("http://127.0.0.1:11434/v1?api_key=secret")


def test_a_remote_endpoint_cannot_be_used_by_editing_the_config():
    cfg = {"enabled": True, "default_endpoint": "paid", "default_profile": "p",
           "endpoints": [{"id": "paid", "base_url": "https://openrouter.ai/api/v1"}],
           "profiles": [{"id": "p", "model": "gpt-4o"}]}
    with pytest.raises(connector.LoopbackOnly):
        connector.LocalModel.from_config(cfg=cfg)
    st = connector.status(cfg=cfg)                        # the interface still gets a renderable answer
    assert st["available"] is False and st["reason"] == "refused"


def test_no_authorization_header_and_no_api_key_is_ever_sent(fake_server):
    model(fake_server).chat([{"role": "user", "content": "x"}])
    headers = {k.lower() for k in _Fake.seen[0]["headers"]}
    assert "authorization" not in headers and "x-api-key" not in headers
    assert "api-key" not in headers


def test_no_api_key_environment_variable_is_read_by_this_module():
    """No secret can be sent because none is read: the check is on the code, not on one request."""
    src = (ROOT / "engine" / "localbench" / "ai" / "connector.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    reads = {f"{n.value.id}.{n.attr}" for n in ast.walk(tree)
             if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
    assert not reads & {"os.environ", "os.getenv", "os.environb"}, reads
    docs = {id(n.body[0].value) for n in ast.walk(tree)                     # docstrings explain the rule;
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body   # code must not break it
            and isinstance(n.body[0], ast.Expr) and isinstance(getattr(n.body[0], "value", None), ast.Constant)}
    live = [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
    assert not [s for s in live if any(k in s.lower() for k in ("authoriz", "api_key", "api-key", "bearer"))]


def test_the_system_proxy_cannot_divert_a_local_request(fake_server, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://10.0.0.1:3128")
    monkeypatch.setenv("ALL_PROXY", "http://10.0.0.1:3128")
    out = model(fake_server).chat([{"role": "user", "content": "x"}])     # reaches the fake server, not a proxy
    assert out["text"].startswith("Tm 59,8")
    assert _Fake.seen and _Fake.seen[0]["path"].endswith("/chat/completions")


# ---------------------------------------------------------------- redirects
@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_a_redirect_away_from_the_local_server_is_refused_not_followed(fake_server, code):
    """A process on 127.0.0.1 may answer with Location: check_loopback never sees that URL, so it is refused."""
    _Fake.redirect_to = (code, "https://api.openai.com/v1/chat/completions")
    with pytest.raises(connector.LoopbackOnly) as e:
        model(fake_server).chat([{"role": "user", "content": "secret card"}])
    assert e.value.reason == "refused" and str(code) in e.value.message
    assert "api.openai.com" in e.value.message                  # the target is named, not silently re-dialled


def test_a_redirect_is_refused_even_when_it_points_back_at_loopback(fake_server):
    """Not re-checked by anything: the second dial is not the URL the configuration was validated on."""
    _Fake.redirect_to = (307, "http://127.0.0.1:9/v1/chat/completions")
    with pytest.raises(connector.LoopbackOnly):
        model(fake_server).models()


def test_the_model_list_does_not_follow_a_redirect_either(fake_server):
    _Fake.redirect_to = (302, "http://10.0.0.1:11434/v1/models")
    st = model(fake_server).status()                            # status never raises; it reports the reason
    assert st["available"] is False and st["reason"] == "refused"


# ---------------------------------------------------------------- model names that mean "somewhere else"
@pytest.mark.parametrize("name", [
    "gpt-oss:120b-cloud",                                       # Ollama's hosted tags: local API, paid account
    "qwen3-coder:480b-cloud",
    "deepseek-v3.1:671b-cloud",
    "GPT-OSS:20B-CLOUD",
    "some-model:cloud",
    "https://api.openai.com/v1",                                # an address is not a model name
    "hf.co/bartowski/Qwen-GGUF:Q4_K_M",                         # a pull path, not an installed tag
])
def test_a_hosted_model_name_is_refused_before_any_request(name):
    with pytest.raises(connector.AIError) as e:
        connector.check_model_name(name)
    assert e.value.reason == "remote_model"


@pytest.mark.parametrize("name", ["qwen2.5:3b-instruct-q4_K_M", "qwen2.5", "llama3.2:3b",
                                  "library/qwen2.5:3b", "cloudy-local:3b"])
def test_a_local_model_name_passes_unchanged(name):
    """A namespaced tag is a normal local name; "cloud" inside a word is not the hosted marker."""
    assert connector.check_model_name(name) == name


def test_an_empty_model_name_is_a_configuration_gap_not_a_remote_model():
    with pytest.raises(connector.AIError) as e:
        connector.check_model_name("   ")
    assert e.value.reason == "not_configured"


def test_a_cloud_tag_cannot_reach_the_server_even_on_loopback(fake_server):
    with pytest.raises(connector.AIError) as e:
        model(fake_server, "gpt-oss:120b-cloud")
    assert e.value.reason == "remote_model"
    assert _Fake.seen == []                                     # refused in __init__, before any socket


def test_a_cloud_tag_in_the_config_is_refused_and_status_says_why(fake_server):
    cfg = {"enabled": True, "default_endpoint": "e", "default_profile": "p",
           "endpoints": [{"id": "e", "base_url": fake_server}],
           "profiles": [{"id": "p", "model": "gpt-oss:120b-cloud"}]}
    with pytest.raises(connector.AIError) as e:
        connector.LocalModel.from_config(cfg=cfg)
    assert e.value.reason == "remote_model"
    assert connector.status(cfg=cfg)["reason"] == "remote_model"


# ---------------------------------------------------------------- transport
def test_chat_sends_a_deterministic_non_streaming_request(fake_server):
    out = model(fake_server).chat([{"role": "system", "content": "s"}, {"role": "user", "content": "u"}])
    body = _Fake.seen[0]["body"]
    assert body["temperature"] == 0 and body["seed"] == connector.SEED and body["stream"] is False
    assert body["model"] == "qwen2.5:3b-instruct-q4_K_M" and len(body["messages"]) == 2
    assert "options" not in body and "num_ctx" not in body          # no vendor key a strict server would reject
    assert out["latency_s"] >= 0 and out["finish_reason"] == "stop"
    assert out["usage"] == {"total_tokens": 42}


def test_num_ctx_is_a_prompt_budget_not_a_server_argument(fake_server):
    model(fake_server, num_ctx=8192).chat([{"role": "user", "content": "u"}])
    assert "num_ctx" not in json.dumps(_Fake.seen[0]["body"])


def test_malformed_messages_are_rejected_before_any_request(fake_server):
    m = model(fake_server)
    for bad in ([], [{"role": "user"}], [{"content": "x"}], ["user: x"]):
        with pytest.raises(ValueError):
            m.chat(bad)
    assert _Fake.seen == []


def test_a_404_is_reported_as_a_missing_model_not_a_dead_server(fake_server):
    _Fake.status_code, _Fake.body_override = 404, {"error": {"message": "model not found"}}
    with pytest.raises(connector.AIError) as e:
        model(fake_server).chat([{"role": "user", "content": "x"}])
    assert e.value.reason == "model_missing"


def test_a_non_json_answer_is_a_bad_response(fake_server):
    _Fake.body_override = b"<html>proxy error</html>"
    with pytest.raises(connector.AIError) as e:
        model(fake_server).chat([{"role": "user", "content": "x"}])
    assert e.value.reason == "bad_response"


def test_an_answer_without_text_content_is_a_bad_response(fake_server):
    _Fake.body_override = {"choices": [{"message": {"role": "assistant"}}]}
    with pytest.raises(connector.AIError) as e:
        model(fake_server).chat([{"role": "user", "content": "x"}])
    assert e.value.reason == "bad_response"


def test_a_closed_port_is_reported_as_not_running_with_a_fix():
    with pytest.raises(connector.AIError) as e:
        model("http://127.0.0.1:1/v1").models()          # port 1: nothing listens on this machine
    assert e.value.reason == "not_running" and "ollama serve" in e.value.message


# ---------------------------------------------------------------- status
def test_status_of_a_running_server_lists_the_models_it_has(fake_server):
    st = model(fake_server).status()
    assert st["available"] is True and st["models"] == ["qwen2.5:3b-instruct-q4_K_M"]


def test_status_matches_a_profile_name_without_its_tag(fake_server):
    _Fake.models = ["qwen2.5:3b-instruct-q4_K_M"]
    assert model(fake_server, "qwen2.5").status()["available"] is True
    assert model(fake_server, "llama3.2:3b").status()["reason"] == "model_missing"


def test_a_different_tag_of_the_same_family_is_not_the_configured_model(fake_server):
    """qwen2.5:0.5b answers much worse than the q4 3B profile; calling it "available" would hide the swap."""
    _Fake.models = ["qwen2.5:0.5b"]
    st = model(fake_server, "qwen2.5:3b-instruct-q4_K_M").status()
    assert st["available"] is False and st["reason"] == "model_missing"
    assert model(fake_server, "qwen2.5:0.5b").status()["available"] is True


def test_status_never_raises_when_nothing_is_installed(tmp_path):
    empty = tmp_path / "ai.json"
    empty.write_text(json.dumps({"enabled": True, "endpoints": [], "profiles": []}), encoding="utf-8")
    st = connector.status(cfg=connector.load_config(empty))
    assert st["enabled"] is False and st["available"] is False and st["reason"] == "not_configured"
    assert st["hardware"]["cpu_count"] and "message" in st


def test_a_missing_config_file_turns_the_layer_off_quietly(tmp_path):
    cfg = connector.load_config(tmp_path / "absent.json")
    assert cfg == {"endpoints": [], "profiles": [], "default_endpoint": None, "default_profile": None}
    assert connector.status(cfg=cfg)["available"] is False


def test_an_explicitly_disabled_layer_says_so(fake_server):
    cfg = {"enabled": False, "default_endpoint": "e", "default_profile": "p",
           "endpoints": [{"id": "e", "base_url": fake_server}], "profiles": [{"id": "p", "model": "m"}]}
    st = connector.status(cfg=cfg)
    assert st["enabled"] is False and st["reason"] == "disabled"


def test_a_disabled_layer_cannot_be_used_by_asking_for_a_model_anyway(fake_server):
    """"enabled": false has to stop the request, not only grey out a button."""
    cfg = {"enabled": False, "default_endpoint": "e", "default_profile": "p",
           "endpoints": [{"id": "e", "base_url": fake_server}],
           "profiles": [{"id": "p", "model": "qwen2.5:3b-instruct-q4_K_M"}]}
    with pytest.raises(connector.AIError) as e:
        connector.LocalModel.from_config(cfg=cfg)
    assert e.value.reason == "disabled" and "enabled" in e.value.message
    assert _Fake.seen == []


def test_an_absent_enabled_key_keeps_the_layer_usable(fake_server):
    cfg = {"default_endpoint": "e", "default_profile": "p",
           "endpoints": [{"id": "e", "base_url": fake_server}],
           "profiles": [{"id": "p", "model": "qwen2.5:3b-instruct-q4_K_M"}]}
    assert connector.LocalModel.from_config(cfg=cfg).status()["available"] is True


def test_status_of_a_server_that_is_not_running_explains_rather_than_fails():
    cfg = {"enabled": True, "default_endpoint": "e", "default_profile": "p",
           "endpoints": [{"id": "e", "base_url": "http://127.0.0.1:1/v1"}],
           "profiles": [{"id": "p", "model": "m", "ram_required_gb": 6}]}
    st = connector.status(cfg=cfg)
    assert st["enabled"] is True and st["available"] is False and st["reason"] == "not_running"
    assert st["fit"]["ram_required_gb"] == 6


# ---------------------------------------------------------------- hardware and profiles
def test_hardware_profile_reports_this_machine_and_claims_no_gpu():
    hw = connector.hardware_profile()
    assert hw["cpu_count"] == os.cpu_count() and hw["accelerator"] is None
    assert hw["ram_gb"] is None or hw["ram_gb"] > 0.5


def test_profile_fit_reports_the_numbers_it_compared():
    fit = connector.profile_fits({"ram_required_gb": 6}, {"ram_gb": 15.9})
    assert fit["fits"] is True and "15.9 GB installed" in fit["reason"]
    assert connector.profile_fits({"ram_required_gb": 32}, {"ram_gb": 15.9})["fits"] is False
    unknown = connector.profile_fits({}, {"ram_gb": 15.9})
    assert unknown["fits"] is None                      # unknown is not "yes"


# ---------------------------------------------------------------- the shipped configuration
def test_the_shipped_config_is_loopback_only_and_free():
    cfg = connector.load_config()
    assert cfg["endpoints"] and cfg["profiles"]
    for ep in cfg["endpoints"]:
        assert connector.check_loopback(ep["base_url"]) in connector.LOOPBACK_HOSTS
    for pr in cfg["profiles"]:
        assert pr["model"] and pr.get("ram_required_gb", 0) > 0
        assert "q4" in pr["model"].lower() or "Q4" in pr.get("quantisation", "")
    raw = (ROOT / "config" / "ai.json").read_text(encoding="utf-8").lower()
    assert "openrouter" not in raw and "api_key" not in raw and "https://" not in raw
    names = [p["id"] for p in cfg["profiles"]]
    assert cfg["default_profile"] in names
    assert connector.endpoint_config(cfg=cfg)["id"] == cfg["default_endpoint"]


def test_the_default_profile_fits_this_machine_or_says_why_not():
    cfg = connector.load_config()
    fit = connector.profile_fits(connector.profile_config(cfg=cfg), connector.hardware_profile())
    assert fit["fits"] is not False, fit["reason"]      # a shipped default that cannot run here is a bug
