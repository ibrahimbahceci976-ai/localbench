"""Harness self-test 'implementation': calls the EMBOSS reference itself.
Used only to prove that validation/compare_impl.py classifies a correct implementation as exact.
It is NOT an independent implementation."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench.jobs import JobManager  # noqa: E402

_JM = JobManager(workers=1)
TOOL = None


def run(inputs, params):
    tool = TOOL or ("emboss.needle" if "asequence" in inputs else "emboss.pepstats")
    job = _JM.wait(_JM.submit(tool, params, inputs, mode="selftest")["id"])
    d = ROOT / job["out_dir"]
    return {"outfile": next((d / f).read_text(encoding="latin-1") for f in job["outputs"] if f.startswith("outfile"))}
