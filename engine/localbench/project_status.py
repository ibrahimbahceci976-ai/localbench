"""Regenerate PROJECT_STATUS.md from the state DB so any future session can recover context quickly."""
from __future__ import annotations

from .checkpoint import STAGES, Checkpoints
from .fsutil import ROOT, atomic_write_text, now_iso, read_json, rel
from .state import State

TOOLS = ["pepstats", "iep", "pepinfo", "needle", "water"]


def write_project_status() -> str:
    st = State()
    cp = Checkpoints(st)
    lock = read_json(ROOT / "sources" / "LOCK.json", {})
    cfg = read_json(ROOT / "config" / "abliteration.json", {})
    lines = [
        "# LocalBench — PROJECT STATUS", "",
        f"_Generated {now_iso()} by `python -m localbench.cli project-status` (PYTHONPATH=engine). Read this first._", "",
        "## Where things are",
        "* Engine: `engine/localbench` · Web app: `applications/web` · Tests: `tests` · Reports: `reports` · Library: `library`",
        "* EMBOSS reference: `references/emboss-6.6.0/bin` (rebuild: `powershell -File tools\\msys.ps1 \"bash tools/build_emboss.sh\"`)",
        # the database actually in use, not the default: a session may point REA_STATE_DB elsewhere
        f"* State DB: `{rel(st.path)}` · checkpoints: `checkpoints/*.json` · golden: `references/golden/emboss`",
        "* Existing SequenceLab project (read-only, registered): `../sequencelab-validation`", "",
        "## Tool pipeline", "", "| Tool | " + " | ".join(STAGES) + " |", "|---|" + "---|" * len(STAGES)]
    for t in TOOLS:
        s = cp.summary(f"emboss.{t}")
        lines.append(f"| {t} | " + " | ".join(s[x] for x in STAGES) + " |")
    lines += ["", "## Research (Abliteration)",
              f"* paid calls enabled: **{cfg.get('paid_calls_enabled', False)}** · model: `{cfg.get('model')}` · "
              f"prices known: {bool(cfg.get('prices'))}",
              "* API key env var: `ABLITERATION_API_KEY` (never stored).", ""]
    lines.append("| Tool | budget USD | approved | spent USD | calls |")
    lines.append("|---|---|---|---|---|")
    for t in TOOLS:
        tid = f"emboss.{t}"
        b = st.budget(tid) or {}
        lines.append(f"| {tid} | {b.get('limit_usd', '-')} | {bool(b.get('approved'))} | {st.spent(tid):.4f} | "
                     f"{len([c for c in st.api_calls(tid) if c['status'] != 'not_sent'])} sent / "
                     f"{len(st.api_calls(tid))} prepared |")
    lines += ["", "## Locked sources"] + [f"* {k}: {v.get('version')} ({v.get('url')})" for k, v in lock.items()]
    lines += ["", "## Next actions (need the user)",
              "1. Approve research spend per tool: set `ABLITERATION_API_KEY`, set `paid_calls_enabled: true` in "
              "`config/abliteration.json`, run `localbench.cli research approve <tool> --by <name>`.",
              "2. Then: `localbench.cli research send <tool> research/emboss.<tool>/calls/001.request.json`, validate with "
              "`validation/compare_impl.py`.", "",
              "## Recent events"] + [f"* {e['ts']} [{e['kind']}] {e['tool'] or ''} {e['message']}" for e in st.events(12)]
    text = "\n".join(lines) + "\n"
    atomic_write_text(ROOT / "PROJECT_STATUS.md", text)
    return text
