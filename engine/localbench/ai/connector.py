"""OpenAI-compatible connector to a language model running on this machine. Standard library only.

What it is
----------
Ollama, ``llama-server`` (llama.cpp) and LM Studio all speak the same small subset of the OpenAI HTTP API:
``GET /v1/models`` lists what is loaded and ``POST /v1/chat/completions`` answers. This module speaks exactly
that subset and nothing else, so the model behind it can be swapped without touching any other code.

What it refuses
---------------
* **Any host that is not loopback.** The base URL must resolve, literally, to ``127.0.0.1``, ``localhost`` or
  ``::1``; a name that merely *points* at 127.0.0.1 is refused as well, because the name would be what a proxy
  routes on. A sequence or an evidence card therefore cannot leave this machine through this connector, and a
  paid or remote endpoint (OpenRouter, api.openai.com, a LAN server) cannot be reached by editing a config file.
* **The system proxy.** The opener is built with an empty ``ProxyHandler``, so ``HTTP_PROXY`` in the environment
  cannot divert a "local" request to somewhere else.
* **Authorization.** No API key is read from the environment and no ``Authorization`` header is ever sent. A
  local server needs none; needing one is evidence that the endpoint is not local.

These are structural guarantees, checked in tests/test_ai_connector.py, not promises in a prompt.

Determinism
-----------
``chat`` sends ``temperature=0`` and a fixed ``seed`` by default. Neither makes a local model bit-for-bit
reproducible (llama.cpp CPU threading reorders floating-point sums), so the evaluation in validation/ai_eval
measures behaviour over a question set and never asserts one exact string.
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from typing import Optional
from urllib.parse import urlsplit

from ..fsutil import ROOT, read_json

CONFIG = ROOT / "config" / "ai.json"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})
CONNECT_TIMEOUT_S = 2.0          # probing a server that is not running must fail fast, not hang the interface
DEFAULT_TIMEOUT_S = 180.0        # a 3B Q4 model on a 2014 quad-core needs minutes for a long answer, not seconds
MAX_ANSWER_BYTES = 200_000       # a local model that loops must not fill memory
SEED = 7


class AIError(RuntimeError):
    """Connector failure with a machine-readable reason, so the interface can degrade instead of guessing.

    ``reason`` is one of: ``not_configured``, ``not_running``, ``model_missing``, ``timeout``,
    ``bad_response``, ``refused``.
    """

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


class LoopbackOnly(AIError):
    """The configured endpoint is not on this machine. Never downgraded to a warning."""

    def __init__(self, message: str):
        super().__init__("refused", message)


# ---------------------------------------------------------------- configuration
def load_config(path=None) -> dict:
    """Read config/ai.json. A missing file is not an error: the layer is simply off."""
    cfg = read_json(path or CONFIG, default=None)
    if cfg is None:
        return {"endpoints": [], "profiles": [], "default_endpoint": None, "default_profile": None}
    if not isinstance(cfg, dict):
        raise ValueError("config/ai.json must be a JSON object")
    cfg.setdefault("endpoints", [])
    cfg.setdefault("profiles", [])
    return cfg


def endpoint_config(name: Optional[str] = None, cfg: Optional[dict] = None) -> dict:
    cfg = cfg if cfg is not None else load_config()
    name = name or cfg.get("default_endpoint")
    for e in cfg["endpoints"]:
        if e.get("id") == name:
            return e
    raise AIError("not_configured", f"no endpoint named {name!r} in config/ai.json")


def profile_config(name: Optional[str] = None, cfg: Optional[dict] = None) -> dict:
    cfg = cfg if cfg is not None else load_config()
    name = name or cfg.get("default_profile")
    for p in cfg["profiles"]:
        if p.get("id") == name:
            return p
    raise AIError("not_configured", f"no model profile named {name!r} in config/ai.json")


def check_loopback(base_url: str) -> str:
    """Return the host of a loopback base URL, or raise LoopbackOnly. The check is on the literal host."""
    parts = urlsplit(base_url)
    if parts.scheme != "http":
        raise LoopbackOnly(f"{base_url}: only plain http to a loopback address is allowed (got scheme "
                           f"{parts.scheme!r}); a local model server needs no TLS")
    host = (parts.hostname or "").lower()
    if host not in LOOPBACK_HOSTS:
        raise LoopbackOnly(f"{base_url}: the local AI connector talks to 127.0.0.1 / localhost / ::1 only, "
                           f"never to {host or 'an empty host'}. Sequence data and evidence cards do not "
                           f"leave this machine, and no paid or remote API may be configured here.")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise LoopbackOnly(f"{base_url}: credentials, query and fragment are not allowed in the base URL")
    return host


# ---------------------------------------------------------------- hardware
def hardware_profile() -> dict:
    """CPU count and total RAM of this machine, standard library only. Used to say which profiles fit."""
    import os
    import platform
    ram_gb = None
    try:
        if hasattr(os, "sysconf") and "SC_PAGE_SIZE" in os.sysconf_names and "SC_PHYS_PAGES" in os.sysconf_names:
            ram_gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
        elif platform.system() == "Windows":
            import ctypes

            class _MemStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            st = _MemStatus()
            st.dwLength = ctypes.sizeof(_MemStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                ram_gb = st.ullTotalPhys / 2 ** 30
    except (OSError, ValueError, AttributeError):       # no ctypes, no sysconf: the number stays unknown
        ram_gb = None
    return {"platform": platform.system(), "machine": platform.machine(), "processor": platform.processor(),
            "cpu_count": os.cpu_count(), "ram_gb": (round(ram_gb, 1) if ram_gb else None),
            "accelerator": None,    # GPU detection is Phase 5 (Model Hub); nothing here claims a GPU was found
            "note": "CPU-only profile; no GPU is detected or used by this layer"}


def profile_fits(profile: dict, hw: Optional[dict] = None) -> dict:
    """Does this machine have room for the profile? Reports the numbers, never a silent verdict."""
    hw = hw or hardware_profile()
    need = profile.get("ram_required_gb")
    if not need or not hw.get("ram_gb"):
        return {"fits": None, "reason": "total RAM or the profile's requirement is unknown",
                "ram_gb": hw.get("ram_gb"), "ram_required_gb": need}
    return {"fits": hw["ram_gb"] >= need, "ram_gb": hw["ram_gb"], "ram_required_gb": need,
            "reason": f"{hw['ram_gb']:.1f} GB installed, profile asks for {need} GB free for weights + context"}


# ---------------------------------------------------------------- client
class LocalModel:
    """One local, OpenAI-compatible endpoint plus the model name to ask for."""

    def __init__(self, base_url: str, model: str, *, timeout_s: float = DEFAULT_TIMEOUT_S,
                 engine: str = "unknown", num_ctx: Optional[int] = None):
        self.host = check_loopback(base_url)
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_s = float(timeout_s)
        self.engine = engine
        self.num_ctx = num_ctx
        # an empty ProxyHandler is the point: a "localhost" request must not be handed to HTTP_PROXY
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    @classmethod
    def from_config(cls, endpoint: Optional[str] = None, profile: Optional[str] = None,
                    cfg: Optional[dict] = None) -> "LocalModel":
        cfg = cfg if cfg is not None else load_config()
        if not cfg["endpoints"]:
            raise AIError("not_configured", "config/ai.json has no endpoints")
        ep = endpoint_config(endpoint, cfg)
        pr = profile_config(profile, cfg)
        return cls(ep["base_url"], pr["model"], engine=ep.get("engine", ep.get("id", "unknown")),
                   num_ctx=pr.get("num_ctx"), timeout_s=pr.get("timeout_s", DEFAULT_TIMEOUT_S))

    # -------------------------------------------------------------- transport
    def _port(self) -> int:
        return urlsplit(self.base_url).port or 80

    def _reachable(self) -> None:
        """Fail fast and truthfully when nothing listens.

        Without this probe a closed port is indistinguishable from a slow model: Windows drops the SYN to an
        unused loopback port instead of refusing it, so ``urlopen`` reports a timeout and the interface would
        tell the user to wait for a server that was never started. A TCP connect answers in microseconds when
        the server *is* up, so the probe costs nothing in the normal case.
        """
        try:
            with socket.create_connection((self.host.strip("[]"), self._port()), CONNECT_TIMEOUT_S):
                return
        except OSError as e:
            raise AIError("not_running", f"no local model server answered on {self.base_url} ({e}). Start one "
                                         f"(e.g. 'ollama serve') or turn the assistant off.") from None

    def _request(self, path: str, payload: Optional[dict], timeout: float) -> dict:
        url = f"{self.base_url}{path}"
        check_loopback(url)                      # re-checked per call: the URL is built here, never by a caller
        self._reachable()
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="GET" if data is None else "POST",
                                     headers={"Content-Type": "application/json", "Accept": "application/json",
                                              "User-Agent": "LocalBench/0.1 (local)"})
        try:
            with self._opener.open(req, timeout=timeout) as r:
                raw = r.read(MAX_ANSWER_BYTES + 1)
        except urllib.error.HTTPError as e:
            body = (e.read(4096) or b"").decode("utf-8", "replace")
            if e.code == 404:
                raise AIError("model_missing", f"{url} answered 404: model {self.model!r} is not installed on "
                                               f"this server ({body.strip()[:200]})") from None
            raise AIError("bad_response", f"{url} answered HTTP {e.code}: {body.strip()[:200]}") from None
        except socket.timeout:
            raise AIError("timeout", f"{url} did not answer within {timeout:g} s") from None
        except urllib.error.URLError as e:
            inner = getattr(e, "reason", e)
            if isinstance(inner, socket.timeout):
                raise AIError("timeout", f"{url} did not answer within {timeout:g} s") from None
            raise AIError("not_running", f"no local model server answered on {self.base_url} ({inner}). Start "
                                         f"one (e.g. 'ollama serve') or turn the assistant off.") from None
        if len(raw) > MAX_ANSWER_BYTES:
            raise AIError("bad_response", f"{url} sent more than {MAX_ANSWER_BYTES} bytes")
        try:
            out = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as e:
            raise AIError("bad_response", f"{url} did not answer with JSON: {e}") from None
        if not isinstance(out, dict):
            raise AIError("bad_response", f"{url} answered with {type(out).__name__}, not a JSON object")
        return out

    # -------------------------------------------------------------- API
    def models(self) -> list:
        """Model ids the server has available (GET /models). Raises AIError when nothing answers."""
        out = self._request("/models", None, CONNECT_TIMEOUT_S)
        return [m.get("id") for m in (out.get("data") or []) if isinstance(m, dict) and m.get("id")]

    def status(self) -> dict:
        """Never raises: a dict the interface can render whether or not a model is there."""
        try:
            available = self.models()
        except AIError as e:
            return {"available": False, "reason": e.reason, "message": e.message, "endpoint": self.base_url,
                    "model": self.model, "engine": self.engine, "models": []}
        # Ollama reports 'qwen2.5:3b-instruct-q4_K_M'; a llama-server reports the file or alias it was started
        # with. An exact match is required for Ollama-style names, a prefix match covers ':latest' omissions.
        ok = self.model in available or any(m.split(":")[0] == self.model.split(":")[0] for m in available)
        return {"available": ok, "reason": None if ok else "model_missing", "endpoint": self.base_url,
                "model": self.model, "engine": self.engine, "models": available,
                "message": None if ok else f"server is running but {self.model!r} is not among: "
                                           f"{', '.join(available) or 'no model'}"}

    def chat(self, messages: list, *, max_tokens: int = 700, temperature: float = 0.0,
             stop: Optional[list] = None, timeout_s: Optional[float] = None) -> dict:
        """One chat completion. Returns {text, latency_s, model, usage, finish_reason}."""
        if not messages or not all(isinstance(m, dict) and m.get("role") and "content" in m for m in messages):
            raise ValueError("messages must be a non-empty list of {role, content} objects")
        payload = {"model": self.model, "messages": messages, "temperature": temperature,
                   "max_tokens": max_tokens, "seed": SEED, "stream": False}
        if stop:
            payload["stop"] = stop
        # num_ctx is deliberately NOT sent: the OpenAI-compatible endpoints differ in whether they accept a
        # vendor key and a strict server answers 400. The profile's num_ctx is the budget this code keeps the
        # prompt inside (why.build_prompt caps the card), not a value pushed at the server.
        t0 = time.perf_counter()
        out = self._request("/chat/completions", payload, timeout_s or self.timeout_s)
        latency = time.perf_counter() - t0
        choices = out.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise AIError("bad_response", "chat completion had no choices")
        msg = choices[0].get("message") or {}
        text = msg.get("content")
        if not isinstance(text, str):
            raise AIError("bad_response", "chat completion had no text content")
        return {"text": text, "latency_s": round(latency, 2), "model": out.get("model", self.model),
                "finish_reason": choices[0].get("finish_reason"), "usage": out.get("usage") or {}}


def status(endpoint: Optional[str] = None, profile: Optional[str] = None, cfg: Optional[dict] = None) -> dict:
    """Assistant status for the interface: configuration, hardware fit and whether a model answers.

    Never raises. ``enabled`` false means the interface hides or disables the assistant; everything else in the
    dict is there to tell the user *why*, so the feature degrades with an explanation instead of a blank panel.
    """
    cfg = cfg if cfg is not None else load_config()
    hw = hardware_profile()
    try:
        ep, pr = endpoint_config(endpoint, cfg), profile_config(profile, cfg)
    except AIError as e:
        return {"enabled": False, "available": False, "reason": e.reason, "message": e.message,
                "hardware": hw, "profiles": cfg.get("profiles", [])}
    if not cfg.get("enabled", True):
        return {"enabled": False, "available": False, "reason": "disabled",
                "message": "the local AI layer is switched off in config/ai.json", "hardware": hw,
                "endpoint": ep, "profile": pr, "profiles": cfg.get("profiles", [])}
    try:
        m = LocalModel.from_config(endpoint, profile, cfg)
    except (AIError, ValueError) as e:
        reason = getattr(e, "reason", "not_configured")
        return {"enabled": True, "available": False, "reason": reason, "message": str(e), "hardware": hw,
                "endpoint": ep, "profile": pr, "profiles": cfg.get("profiles", [])}
    st = m.status()
    st.update({"enabled": True, "hardware": hw, "fit": profile_fits(pr, hw), "profile": pr, "endpoint": ep,
               "profiles": cfg.get("profiles", [])})
    return st
