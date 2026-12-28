"""Register the existing SequenceLab project in LocalBench WITHOUT modifying it.

* records SHA256 of its baseline (Abliteration original) and validated files,
* writes library/registry/python.sequencelab.json (integration descriptor for the tool registry),
* copies nothing into SequenceLab and never writes inside it.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench.fsutil import atomic_write_json, now_iso, sha256_file  # noqa: E402
from localbench.state import State  # noqa: E402

SL = ROOT.parent / "sequencelab-validation"
files = ["baseline/sequencelab.py", "baseline/test_sequencelab.py", "baseline/MANIFEST.json",
         "sequencelab/sequencelab.py", "sequencelab/webapp.py", "tools/apply_fixes.py",
         "reports/COMPARISON_REPORT.md", "reports/DEFECTS.md"]
manifest = {"project": str(SL), "registered": now_iso(), "files": {}}
for f in files:
    p = SL / f
    if p.exists():
        manifest["files"][f] = sha256_file(p)
atomic_write_json(ROOT / "baselines" / "sequencelab" / "EXTERNAL_MANIFEST.json", manifest)
desc = {
    "id": "python.sequencelab", "name": "SequenceLab primer design", "suite": "SequenceLab", "version": "1.0",
    "backend": "python:sequencelab", "status": "validated externally against Primer3 2.6.1 (see project reports)",
    "location": str(SL / "sequencelab"), "entry_point": "sequencelab.design_primers",
    "integration": "planned — expose through the LocalBench registry/job engine; the SequenceLab project and its "
                   "Abliteration baseline stay untouched and authoritative",
    "abliteration_baseline_sha256": manifest["files"].get("baseline/sequencelab.py"),
}
atomic_write_json(ROOT / "library" / "registry" / "python.sequencelab.json", desc)
st = State()
st.upsert_tool("python.sequencelab", suite="SequenceLab", version="1.0", status="validated_external",
               backend="python:sequencelab", independent_impl="abliteration+claude fixes",
               notes="registered read-only; integration planned")
print(json.dumps(manifest, indent=1))
