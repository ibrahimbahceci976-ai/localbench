"""Checkpoint Manager: resumable per-tool research pipeline.

Every stage transition is written twice: to the SQLite checkpoints table and to an atomic
JSON file checkpoints/<tool>.json, so a crash, an interrupted session or API exhaustion
never loses more than the stage in progress. `resume(tool)` returns the next stage to run.
"""
from __future__ import annotations

from typing import Optional

from .fsutil import ROOT, atomic_write_json, now_iso, read_json
from .state import State

STAGES = [
    "source_prepared",        # source snapshot + checksums preserved
    "reference_built",        # original executable built and smoke-tested
    "golden_outputs",         # reference outputs saved (write-once)
    "registry_entry",         # tool spec generated (ACD / Galaxy)
    "research_requested",     # Abliteration prompt prepared (dry-run) / approved / sent
    "baseline_generated",     # Abliteration code saved unchanged
    "validated",              # comparison against golden outputs
    "fixed",                  # targeted fixes applied as patches
    "integrated",             # available in the application engine / UI
    "reported",               # final scientific validation report
]
STATUSES = ("pending", "running", "done", "blocked", "paused", "skipped")


class Checkpoints:
    def __init__(self, state: Optional[State] = None):
        self.state = state or State()
        self.dir = ROOT / "checkpoints"

    def _path(self, tool: str):
        return self.dir / f"{tool}.json"

    def load(self, tool: str) -> dict:
        data = read_json(self._path(tool)) or self.state.checkpoint(f"pipeline:{tool}")
        if not data:
            data = {"tool": tool, "stages": {s: {"status": "pending"} for s in STAGES}, "created": now_iso()}
        return data

    def mark(self, tool: str, stage: str, status: str, **info) -> dict:
        if stage not in STAGES or status not in STATUSES:
            raise ValueError(f"bad stage/status {stage}/{status}")
        data = self.load(tool)
        data["stages"][stage] = {"status": status, "ts": now_iso(), **info}
        data["updated"] = now_iso()
        atomic_write_json(self._path(tool), data)
        self.state.checkpoint(f"pipeline:{tool}", data)
        self.state.log("checkpoint", f"{stage} -> {status}", tool=tool, **info)
        return data

    def resume(self, tool: str) -> Optional[str]:
        """First stage that is not done/skipped (blocked/paused stages are returned so they are seen)."""
        data = self.load(tool)
        for s in STAGES:
            if data["stages"].get(s, {}).get("status") not in ("done", "skipped"):
                return s
        return None

    def summary(self, tool: str) -> dict:
        d = self.load(tool)
        return {s: d["stages"].get(s, {}).get("status", "pending") for s in STAGES}
