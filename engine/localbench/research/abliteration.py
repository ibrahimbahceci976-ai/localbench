"""Abliteration.ai research client with hard local budget controls.

Facts verified from https://api.abliteration.ai/openapi.json (saved in research/abliteration_openapi.json):
  * OpenAI-compatible POST /v1/chat/completions, Bearer auth (or x-api-key).
  * Responses carry usage.prompt_tokens / completion_tokens / total_tokens; no per-request cost field.
  * GET /v1/models returns per-model pricing (USD per prompt / completion token); requires an API key.
  * GET /v1/credits returns the organisation balance.
  * Server-side spend limits exist only as MONTHLY organisation/project limits set with an ADMIN key;
    the docs do not state they are hard caps. They cannot express a per-tool budget.
=> The per-tool budget (default $2) is enforced locally, conservatively:
     a call is sent only if  spent + worst_case_cost(prompt, max_tokens) * (1 + margin) <= limit,
   where worst case assumes the full max_tokens are generated. Failed calls are counted at their
   estimated cost. Nothing is sent unless (1) paid calls are enabled in config, (2) the tool's budget
   has been explicitly approved by the user, (3) prices were fetched for the model.
The API key is read from an environment variable only and never written anywhere.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import time
import urllib.error
import urllib.request
from typing import Optional

from ..fsutil import ROOT, atomic_write_json, now_iso, read_json, write_baseline
from ..state import State

CONFIG = ROOT / "config" / "abliteration.json"
DEFAULT_CONFIG = {
    "base_url": "https://api.abliteration.ai/v1",
    "model": "abliterated-model",          # verify against GET /v1/models before the first approved call
    "api_key_env": "ABLITERATION_API_KEY",
    "paid_calls_enabled": False,           # master switch; flipping it is the user's decision
    "default_budget_usd_per_tool": 2.0,
    "safety_margin": 0.25,                 # extra headroom for billing uncertainty
    "max_tokens": 16000,
    "temperature": 0.2,
    "timeout_s": 600,
    "max_prompt_chars": 160000,
    "prices": {},                          # filled by refresh_prices(): {model: {"prompt": usd_per_tok, "completion": ...}}
}


class BudgetError(RuntimeError):
    pass


class NotApproved(RuntimeError):
    pass


def load_config() -> dict:
    cfg = read_json(CONFIG)
    if cfg is None:
        atomic_write_json(CONFIG, DEFAULT_CONFIG)
        cfg = dict(DEFAULT_CONFIG)
    return {**DEFAULT_CONFIG, **cfg}


def estimate_tokens(text: str) -> int:
    """Conservative token estimate (over-estimates code/prose; ~3 chars per token)."""
    return int(len(text) / 3.0) + 50


def extract_code_blocks(text: str) -> list[tuple[str, str]]:
    return [(m.group(1) or "", m.group(2)) for m in re.finditer(r"```([\w+-]*)\n(.*?)```", text, re.S)]


class AbliterationClient:
    def __init__(self, state: Optional[State] = None):
        self.state = state or State()
        self.cfg = load_config()

    # ---------------------------------------------------------------- helpers
    def _key(self) -> Optional[str]:
        return os.environ.get(self.cfg["api_key_env"]) or None

    def _request(self, method: str, path: str, body: Optional[dict] = None, timeout: Optional[int] = None):
        key = self._key()
        if not key:
            raise RuntimeError(f"environment variable {self.cfg['api_key_env']} is not set")
        req = urllib.request.Request(self.cfg["base_url"].rstrip("/") + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout or self.cfg["timeout_s"]) as r:
            return r.status, json.loads(r.read().decode("utf-8")), dict(r.headers)

    def status(self) -> dict:
        return {"key_present": bool(self._key()), "paid_calls_enabled": self.cfg["paid_calls_enabled"],
                "model": self.cfg["model"], "prices_known": self.cfg["model"] in self.cfg.get("prices", {}),
                "base_url": self.cfg["base_url"]}

    # ---------------------------------------------------------------- free, read-only endpoints
    def refresh_prices(self) -> dict:
        """GET /v1/models (not an inference call). Stores USD/token prices in config."""
        _, data, _ = self._request("GET", "/models", timeout=60)
        prices = {}
        for m in data.get("data", []):
            p = m.get("pricing") or {}
            if p:
                prices[m["id"]] = {"prompt": float(p.get("prompt", 0)), "completion": float(p.get("completion", 0)),
                                   "request": float(p.get("request", 0) or 0)}
        cfg = read_json(CONFIG, dict(DEFAULT_CONFIG))
        cfg["prices"] = prices
        cfg["prices_fetched"] = now_iso()
        atomic_write_json(CONFIG, cfg)
        self.cfg = load_config()
        return prices

    def credits(self) -> dict:
        _, data, _ = self._request("GET", "/credits", timeout=60)
        return data

    # ---------------------------------------------------------------- budget
    def worst_case_cost(self, prompt_tokens: int, max_tokens: int) -> float:
        price = self.cfg.get("prices", {}).get(self.cfg["model"])
        if not price:
            raise BudgetError(f"no price known for model {self.cfg['model']}; run refresh_prices() first")
        return prompt_tokens * price["prompt"] + max_tokens * price["completion"] + price.get("request", 0.0)

    def budget_check(self, tool: str, prompt_tokens: int, max_tokens: int) -> dict:
        self.state.set_budget(tool, self.cfg["default_budget_usd_per_tool"])
        b = self.state.budget(tool)
        spent = self.state.spent(tool)
        worst = self.worst_case_cost(prompt_tokens, max_tokens) * (1 + self.cfg["safety_margin"])
        return {"limit": b["limit_usd"], "approved": bool(b["approved"]), "spent": round(spent, 6),
                "worst_case_next": round(worst, 6), "allowed": spent + worst <= b["limit_usd"]}

    # ---------------------------------------------------------------- research call
    def prepare(self, tool: str, system: str, user: str, max_tokens: Optional[int] = None) -> dict:
        """Dry run: build and store the exact request, estimate tokens and cost. Sends nothing."""
        max_tokens = max_tokens or self.cfg["max_tokens"]
        if len(system) + len(user) > self.cfg["max_prompt_chars"]:
            raise ValueError("prompt exceeds max_prompt_chars; select fewer source files")
        body = {"model": self.cfg["model"], "messages": [{"role": "system", "content": system},
                                                          {"role": "user", "content": user}],
                "max_tokens": max_tokens, "temperature": self.cfg["temperature"], "stream": False}
        d = ROOT / "research" / tool / "calls"
        n = len(list(d.glob("*.request.json"))) + 1 if d.exists() else 1
        req_path = d / f"{n:03d}.request.json"
        atomic_write_json(req_path, {"created": now_iso(), "body": body})
        est = estimate_tokens(system + user)
        out = {"request_path": str(req_path), "prompt_tokens_est": est, "max_tokens": max_tokens}
        try:
            out["budget"] = self.budget_check(tool, est, max_tokens)
        except BudgetError as e:
            out["budget"] = {"error": str(e)}
        self.state.record_call(tool=tool, model=body["model"], status="not_sent", prompt_tokens=est,
                               completion_tokens=0, est_cost_usd=None, request_path=str(req_path))
        return out

    def send(self, tool: str, request_path: str) -> dict:
        """Send a prepared request. Refuses unless every gate passes. No automatic retry of billable calls."""
        if not self.cfg["paid_calls_enabled"]:
            raise NotApproved("paid_calls_enabled is false in config/abliteration.json")
        b = self.state.budget(tool)
        if not b or not b["approved"]:
            raise NotApproved(f"budget for {tool} not approved (python -m localbench.cli research approve {tool})")
        body = read_json(request_path)["body"]
        est = estimate_tokens("".join(m["content"] for m in body["messages"]))
        chk = self.budget_check(tool, est, body["max_tokens"])
        if not chk["allowed"]:
            self.state.upsert_tool(tool, status="research_paused")
            raise BudgetError(f"budget would be exceeded: {chk}")
        resp_path = pathlib.Path(request_path).with_name(pathlib.Path(request_path).name.replace("request", "response"))
        call = dict(tool=tool, model=body["model"], prompt_tokens=est, completion_tokens=body["max_tokens"],
                    est_cost_usd=chk["worst_case_next"], request_path=request_path, response_path=str(resp_path))
        t0 = time.time()
        try:
            code, data, headers = self._request("POST", "/chat/completions", body)
        except urllib.error.HTTPError as e:
            err = e.read().decode("utf-8", "replace")[:2000]
            billable = e.code not in (400, 401, 403, 404, 429)
            self.state.record_call(status=f"http_{e.code}", error=err,
                                   **{**call, "est_cost_usd": call["est_cost_usd"] if billable else 0.0})
            if e.code == 402 or "credit" in err.lower() or "balance" in err.lower():
                self.state.upsert_tool(tool, status="research_paused")
                self.state.log("research", "credits exhausted - paused", tool=tool)
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            # unknown whether the provider billed it: count worst case
            self.state.record_call(status="transport_error", error=str(e), **call)
            raise
        usage = data.get("usage") or {}
        atomic_write_json(resp_path, {"received": now_iso(), "elapsed_s": round(time.time() - t0, 2),
                                      "http_status": code, "response": data})
        price = self.cfg["prices"][body["model"]]
        cost = usage.get("prompt_tokens", 0) * price["prompt"] + usage.get("completion_tokens", 0) * price["completion"]
        self.state.record_call(status="ok", **{**call, "prompt_tokens": usage.get("prompt_tokens"),
                                              "completion_tokens": usage.get("completion_tokens"),
                                              "est_cost_usd": chk["worst_case_next"], "reported_cost_usd": round(cost, 6)})
        self.save_generated(tool, data, resp_path)
        return {"usage": usage, "cost_usd": cost, "response_path": str(resp_path)}

    def save_generated(self, tool: str, data: dict, resp_path: pathlib.Path) -> list[str]:
        """Original generated code is stored write-once and never modified."""
        text = "".join(c.get("message", {}).get("content") or "" for c in data.get("choices", []))
        out_dir = ROOT / "baselines" / tool / "abliteration" / resp_path.stem.split(".")[0]
        saved = []
        for i, (lang, code) in enumerate(extract_code_blocks(text), 1):
            ext = {"python": "py", "py": "py", "c": "c", "json": "json"}.get(lang.lower(), "txt")
            p = out_dir / f"block_{i:02d}.{ext}"
            if not p.exists():
                write_baseline(p, code.encode("utf-8"))
                self.state.add_artifact(tool, "abliteration_generated", p, immutable=True)
                saved.append(str(p))
        if not (out_dir / "response.md").exists():
            write_baseline(out_dir / "response.md", text.encode("utf-8"))
        return saved
