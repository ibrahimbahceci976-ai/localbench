"""LocalBench command line (run from LocalBench/ with the project venv):

  .venv\\Scripts\\python.exe -m localbench.cli status
  .venv\\Scripts\\python.exe -m localbench.cli resume                      # what to do next, per tool
  .venv\\Scripts\\python.exe -m localbench.cli register-sources
  .venv\\Scripts\\python.exe -m localbench.cli verify-golden
  .venv\\Scripts\\python.exe -m localbench.cli research status
  .venv\\Scripts\\python.exe -m localbench.cli research prepare <tool>       # dry run, sends nothing
  .venv\\Scripts\\python.exe -m localbench.cli research approve <tool> --by "<name>"   # user decision
  .venv\\Scripts\\python.exe -m localbench.cli research send <tool> <request.json>
  .venv\\Scripts\\python.exe -m localbench.cli project-status                # regenerate PROJECT_STATUS.md
  .venv\\Scripts\\python.exe -m localbench.cli serve [--port 8770]
(set PYTHONPATH=engine)
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

from .checkpoint import STAGES, Checkpoints
from .fsutil import ROOT, atomic_write_text, now_iso, read_json
from .state import State

TOOLS = ["pepstats", "iep", "pepinfo", "needle", "water"]


def cmd_status(a):
    st = State()
    cp = Checkpoints(st)
    print(f"LocalBench @ {ROOT}")
    for t in TOOLS:
        s = cp.summary(f"emboss.{t}")
        done = sum(v == "done" for v in s.values())
        print(f"  emboss.{t:9s} {done}/{len(STAGES)} stages done; next: {cp.resume('emboss.' + t)}")
    from .research.abliteration import AbliterationClient
    print("  abliteration:", AbliterationClient(st).status())


def cmd_resume(a):
    cp = Checkpoints()
    for t in TOOLS:
        tool = f"emboss.{t}"
        nxt = cp.resume(tool)
        info = cp.load(tool)["stages"].get(nxt, {}) if nxt else {}
        print(f"{tool}: next stage = {nxt} ({info.get('status', 'pending')}) {info.get('note', '')}")


def cmd_register_sources(a):
    from .sources import Sources
    s = Sources()
    m = s.register_archive(
        "emboss", ROOT / "sources/emboss/EMBOSS-6.6.0.tar.gz", ROOT / "sources/emboss/EMBOSS-6.6.0",
        version="6.6.0", url="ftp://emboss.open-bio.org/pub/EMBOSS/EMBOSS-6.6.0.tar.gz", license="GPL-2.0 / LGPL-2.0 (ajax)",
        note="official release tarball; ftp fixes/ directory contains only 6.5.0 fixes (not applicable)")
    print("emboss", m["archive_sha256"], m["index"]["files"], "files")
    tb = ROOT / "toolchains" / "msys2-base.tar.xz"
    if tb.exists():
        s.state.add_artifact(None, "toolchain_archive", tb, immutable=True,
                             note="https://repo.msys2.org/distrib/msys2-x86_64-latest.tar.xz (project-local MSYS2)")
        s.lock("msys2", version="latest@2026-11-18", sha256=read_json(ROOT / "sources" / "LOCK.json", {}).get("msys2", {}).get("sha256")
               or __import__("localbench.fsutil", fromlist=["x"]).sha256_file(tb), url="https://repo.msys2.org/distrib/")
    g = ROOT / "sources/galaxy/tools-iuc-emboss_5-d365473052e1"
    if g.exists():
        s.lock("galaxy-tools-iuc-emboss_5", version=(g / "COMMIT").read_text().strip(), sha256=None,
               url="https://github.com/galaxyproject/tools-iuc/tree/main/tools/emboss_5")
    print(json.dumps(s.locked(), indent=1))


def cmd_verify_golden(a):
    r = subprocess.run([sys.executable, "-I", str(ROOT / "validation" / "make_golden_emboss.py")])
    sys.exit(r.returncode)


def cmd_research(a):
    from .research.abliteration import AbliterationClient
    from .research.bundle import SYSTEM_PROMPT, build_bundle, user_prompt
    st = State()
    cl = AbliterationClient(st)
    tool = f"emboss.{a.tool}" if a.tool and not a.tool.startswith("emboss.") else a.tool
    if a.action == "status":
        print(json.dumps(cl.status(), indent=1))
        for t in TOOLS:
            tid = f"emboss.{t}"
            st.set_budget(tid, cl.cfg["default_budget_usd_per_tool"])
            print(tid, st.budget(tid), "spent", round(st.spent(tid), 6))
    elif a.action == "prepare":
        b = build_bundle(tool.split(".", 1)[1])
        r = cl.prepare(tool, SYSTEM_PROMPT, user_prompt(b))
        Checkpoints(st).mark(tool, "research_requested", "paused",
                             note="dry-run prepared; awaiting user approval of paid call", request=r["request_path"])
        print(json.dumps({**r, "bundle_chars": b["chars"], "nucleus_functions": b["nucleus_functions"]}, indent=1))
    elif a.action == "approve":
        if not a.by:
            sys.exit("--by <your name> is required: approval must be an explicit user decision")
        st.set_budget(tool, cl.cfg["default_budget_usd_per_tool"])
        st.approve_budget(tool, a.by)
        st.log("research", f"budget approved by {a.by}", tool=tool)
        print(st.budget(tool))
    elif a.action == "prices":
        # GET /v1/models: read-only catalogue request (not an inference call); needs the API key
        print(json.dumps(cl.refresh_prices(), indent=1))
    elif a.action == "send":
        print(json.dumps(cl.send(tool, a.request), indent=1))


def cmd_project_status(a):
    from .project_status import write_project_status
    print(write_project_status())


def cmd_serve(a):
    sys.path.insert(0, str(ROOT / "applications" / "web"))
    import server  # noqa: E402
    server.main(["--port", str(a.port)] + (["--no-browser"] if a.no_browser else []))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="localbench")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("resume").set_defaults(fn=cmd_resume)
    sub.add_parser("register-sources").set_defaults(fn=cmd_register_sources)
    sub.add_parser("verify-golden").set_defaults(fn=cmd_verify_golden)
    r = sub.add_parser("research")
    r.add_argument("action", choices=["status", "prices", "prepare", "approve", "send"])
    r.add_argument("tool", nargs="?")
    r.add_argument("request", nargs="?")
    r.add_argument("--by")
    r.set_defaults(fn=cmd_research)
    sub.add_parser("project-status").set_defaults(fn=cmd_project_status)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8770)
    s.add_argument("--no-browser", action="store_true")
    s.set_defaults(fn=cmd_serve)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
