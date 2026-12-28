"""Record per-tool pipeline state with evidence (idempotent). Run after golden/tests/UI checks."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench.checkpoint import Checkpoints  # noqa: E402
from localbench.state import State  # noqa: E402

st = State()
cp = Checkpoints(st)
for t in ("pepstats", "iep", "pepinfo", "needle", "water"):
    tid = f"emboss.{t}"
    gold = sorted((ROOT / "references/golden/emboss" / t).glob("*/manifest.json"))
    reqs = sorted((ROOT / "research" / tid / "calls").glob("*.request.json"))
    cp.mark(tid, "source_prepared", "done", note="EMBOSS-6.6.0.tar.gz sha256 7184a763…; sources/LOCK.json")
    cp.mark(tid, "reference_built", "done", note="tools/build_emboss.sh in project-local MSYS2; patch 0001 (va_list)")
    cp.mark(tid, "golden_outputs", "done", note=f"{len(gold)} write-once cases in references/golden/emboss/{t}")
    cp.mark(tid, "registry_entry", "done", note=f"library/registry/{tid}.json from ACD; Galaxy wrapper imported")
    cp.mark(tid, "research_requested", "paused",
            note="dry-run request prepared; NOT sent — needs API key, paid_calls_enabled and user budget approval",
            request=str(reqs[-1]) if reqs else None)
    cp.mark(tid, "baseline_generated", "blocked", note="waiting for approved Abliteration call")
    cp.mark(tid, "validated", "blocked", note="no independent implementation yet; harness + golden set ready")
    cp.mark(tid, "fixed", "blocked", note="depends on validated")
    cp.mark(tid, "integrated", "done", note="EMBOSS reference backend integrated in job engine + Guided/Expert UI")
    cp.mark(tid, "reported", "done", note="reports/EMBOSS_VALIDATION.md (reference backend)")
    st.upsert_tool(tid, suite="EMBOSS", version="6.6.0", backend="emboss-reference",
                   status="reference_verified", independent_impl="not_started (awaiting approval)")
for kind, msg in [
    ("finding", "EMBOSS 6.6.0 ajfmt.c assumes SysV va_list on x86_64; crashes on Windows x64 -> patch 0001"),
    ("finding", "configure index check and graphics include paths assume in-tree build"),
    ("finding", "plplot .la records -lX11/-lgd/-lpng even with --without-x"),
    ("failed_approach", "native zig/mingw build abandoned: WIN32 path needs win32.h/config.h not shipped in tarball"),
    ("failed_approach", "Windows tar.exe hung on .tar.xz; Git Bash xz|tar used"),
    ("decision", "MSYS2 portable toolchain kept project-local in toolchains/; no system install, no WSL"),
    ("decision", "EMBOSS binaries are the validated backend; independent implementations wait for approved research"),
]:
    st.log(kind, msg, tool="emboss")
print(json.dumps({t: cp.summary(f"emboss.{t}") for t in ("pepstats",)}, indent=1))
