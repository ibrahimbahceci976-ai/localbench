"""REA-Lab local web application (standard library only, binds 127.0.0.1).

Guided and Expert modes are two views over ONE execution API:
  GET  /api/tools                  tool specs (+ guided overlay, status labels)
  GET  /api/examples               example inputs
  POST /api/jobs                   {tool, params, inputs, mode} -> job
  GET  /api/jobs                   recent jobs
  GET  /api/jobs/<id>              job + parsed results + raw outputs + graphs
  POST /api/jobs/<id>/cancel
  GET  /api/jobs/<id>/export/<fmt> json | csv | html | zip  (identical for identical configurations)
  GET  /api/status                 platform / research status
Sequence data never leaves this machine.
"""
from __future__ import annotations

import argparse
import base64
import hmac
import json
import os
import pathlib
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(HERE))

from rea import parsers  # noqa: E402
from rea.backends import emboss as emboss_backend  # noqa: E402
from rea.checkpoint import Checkpoints  # noqa: E402
from rea.jobs import JobManager  # noqa: E402
from rea.registry.catalog import Catalog  # noqa: E402
from rea.research.abliteration import AbliterationClient  # noqa: E402
import exports  # noqa: E402

CATALOG = Catalog()
JOBS = JobManager(workers=2, catalog=CATALOG)
MAX_BODY = 5_000_000
INPUTS = ROOT / "validation" / "emboss" / "inputs"
# fixed whitelist of UI assets (no path is ever built from the request)
STATIC = {"/static/app.css": ("app.css", "text/css"), "/static/app.js": ("app.js", "text/javascript"),
          "/static/seqtools.js": ("seqtools.js", "text/javascript")}


def examples() -> dict:
    h = (INPUTS / "lysozyme_human.fasta").read_text()
    c = (INPUTS / "lysozyme_chicken.fasta").read_text()
    u = ">UBIQ_HUMAN Ubiquitin (Homo sapiens)\nMQIFVKTLTGKTITLEVEPSDTIENVKAKIQDKEGIPPDQQRLIFAGKQLEDGRTLSDYNIQKESTLHLVLRLRGG\n"
    return {"lysozyme_human": {"label": "İnsan lizozim C (P61626)", "inputs": {"sequence": h}},
            "ubiquitin": {"label": "İnsan ubikuitin", "inputs": {"sequence": u}},
            "lysozyme_pair": {"label": "İnsan ve tavuk lizozim", "inputs": {"asequence": h, "bsequence": c}}}


def tool_status(spec) -> dict:
    return {"reference": "verified" if emboss_backend.available(spec.name) else "unavailable",
            "reference_note": "EMBOSS 6.6.0 built from official source; 23 golden cases reproduce byte-for-byte",
            "independent_impl": "not started — awaiting approval of Abliteration research budget",
            "acd_unsupported": [f"{p.name}: {u}" for p in spec.params for u in p.unsupported]}


def tools_payload():
    out = []
    for s in CATALOG.all():
        d = s.to_dict()
        d["status"] = tool_status(s)
        out.append(d)
    return out


def job_payload(job_id: str) -> dict:
    job = JOBS.get(job_id)
    if job["status"] == "done":
        p = exports.scientific_payload(job)
        job["results"], job["graphs"], job["raw_outputs"] = p["results"], p["graphs"], p["raw_outputs"]
        d = ROOT / job["out_dir"]
        job["stderr"] = (d / "stderr.txt").read_text(encoding="latin-1") if (d / "stderr.txt").exists() else ""
    return job


# Private academic demo: when REA_DEMO_PASSWORD is set (never stored in files), every request needs HTTP Basic
# auth with that password (any user name). Unset = local use only (the server then refuses non-loopback binds).
DEMO_PASSWORD = os.environ.get("REA_DEMO_PASSWORD", "")


class Handler(BaseHTTPRequestHandler):
    server_version = "REA-Lab/0.1"

    def log_message(self, *a):
        pass

    def _authorized(self) -> bool:
        if not DEMO_PASSWORD:
            return True
        h = self.headers.get("Authorization", "")
        if h.startswith("Basic "):
            try:
                pw = base64.b64decode(h[6:]).decode("utf-8").partition(":")[2]
            except (ValueError, UnicodeDecodeError):
                pw = ""
            if hmac.compare_digest(pw.encode(), DEMO_PASSWORD.encode()):
                return True
        self._send(401, {"error": "authentication required"}, extra={"WWW-Authenticate": 'Basic realm="REA-Lab demo"'})
        return False

    def _send(self, code, body, ctype="application/json", extra=None):
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body)).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if not ctype.endswith("zip") else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._authorized():
            return
        path = urlparse(self.path).path
        try:
            if path in ("/", "/index.html"):
                return self._send(200, (HERE / "static" / "index.html").read_text(encoding="utf-8"), "text/html")
            if path == "/classic":   # previous single-page UI, kept unchanged
                return self._send(200, (HERE / "static" / "classic.html").read_text(encoding="utf-8"), "text/html")
            if path in STATIC:
                name, ctype = STATIC[path]
                return self._send(200, (HERE / "static" / name).read_text(encoding="utf-8"), ctype)
            if path == "/api/tools":
                return self._send(200, tools_payload())
            if path == "/api/examples":
                return self._send(200, examples())
            if path == "/api/jobs":
                return self._send(200, [{k: j[k] for k in ("id", "tool", "mode", "status", "created", "runtime_s")}
                                        for j in JOBS.state.jobs(50)])
            if path == "/api/status":
                cp = Checkpoints(JOBS.state)
                return self._send(200, {"tools": {s.id: cp.summary(s.id) for s in CATALOG.all()},
                                        "research": AbliterationClient(JOBS.state).status(),
                                        "budgets": {s.id: JOBS.state.budget(s.id) for s in CATALOG.all()}})
            m = re.fullmatch(r"/api/jobs/([\w-]+)", path)
            if m:
                return self._send(200, job_payload(m.group(1)))
            m = re.fullmatch(r"/api/jobs/([\w-]+)/export/(json|csv|html|zip)", path)
            if m:
                job = JOBS.get(m.group(1))
                if job["status"] != "done":
                    return self._send(409, {"error": "job not finished"})
                ctype, fn = exports.EXPORTERS[m.group(2)]
                name = f"{job['tool'].split('.')[1]}_{job['config']['config_hash']}.{m.group(2)}"
                return self._send(200, fn(job), ctype, {"Content-Disposition": f'attachment; filename="{name}"'})
            self._send(404, {"error": "not found"})
        except KeyError:
            self._send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001
            self._send(500, {"error": f"internal error: {e}"})

    def do_POST(self):
        if not self._authorized():
            return
        path = urlparse(self.path).path
        try:
            n = int(self.headers.get("Content-Length", 0))
            if n > MAX_BODY:
                return self._send(413, {"error": "request too large"})
            body = json.loads(self.rfile.read(n) or b"{}")
            if path == "/api/jobs":
                mode = body.get("mode", "expert")
                if mode not in ("guided", "expert"):
                    raise ValueError("mode must be guided or expert")
                job = JOBS.submit(body["tool"], body.get("params") or {}, body.get("inputs") or {}, mode)
                return self._send(201, job)
            m = re.fullmatch(r"/api/jobs/([\w-]+)/cancel", path)
            if m:
                return self._send(200, {"cancelled": JOBS.cancel(m.group(1))})
            self._send(404, {"error": "not found"})
        except (ValueError, KeyError) as e:
            self._send(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            self._send(500, {"error": f"internal error: {e}"})


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=os.environ.get("REA_HOST", "127.0.0.1"),
                    help="bind address; anything other than loopback requires REA_DEMO_PASSWORD")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8770)))
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    if a.host not in ("127.0.0.1", "localhost", "::1") and not DEMO_PASSWORD:
        sys.exit("refusing to listen on a non-loopback address without REA_DEMO_PASSWORD (private demo only)")
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    url = f"http://{'127.0.0.1' if a.host in ('0.0.0.0', '::') else a.host}:{a.port}/"
    print(f"REA-Lab running at {url} (Ctrl+C to stop)")
    if not a.no_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
