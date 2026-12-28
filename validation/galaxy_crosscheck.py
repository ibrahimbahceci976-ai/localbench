"""Cross-check our EMBOSS 6.6.0 build against Galaxy tools-iuc test expectations (EMBOSS 5.0.0).

The Galaxy files were produced by a different EMBOSS release, so output layout differs; only the
numeric fields both versions print are compared. Inputs are run directly through the EMBOSS backend
(Galaxy feeds DNA to pepstats/iep, which our application would reject as non-protein).
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench.backends import emboss as E  # noqa: E402
from localbench.fsutil import atomic_write_json  # noqa: E402
from localbench.registry.catalog import Catalog  # noqa: E402

G = ROOT / "sources" / "galaxy" / "tools-iuc-emboss_5-d365473052e1" / "test-data"
W = ROOT / "validation" / "galaxy_crosscheck"
shutil.rmtree(W, ignore_errors=True)
W.mkdir(parents=True)
for f in ("1.fasta", "2.fasta"):
    shutil.copy(G / f, W / f)
cat = Catalog()


def run(tool, params, inputs, extra=()):
    argv, outs = E.build_command(cat.get(f"emboss.{tool}"), params, inputs)
    argv = argv[:-1] + list(extra) + ["-auto"]
    r = subprocess.run(argv, cwd=W, env=E.environment(W), capture_output=True, text=True, timeout=300)
    return r.returncode, (W / outs["outfile"]).read_text() if (W / outs["outfile"]).exists() else "", r.stderr


def nums(text, pats):
    out = {}
    for k, p in pats.items():
        m = re.search(p, text)
        out[k] = float(m.group(1)) if m else None
    return out


rows = []
P = {"molecular_weight": r"Molecular weight = ([\d.]+)", "charge": r"Charge\s+= ([-\d.]+)",
     "isoelectric_point": r"Isoelectric Point = ([\d.]+)", "inclusion": r"inclusion bodies = ([\d.]+)"}
code, out, err = run("pepstats", {"termini": True}, {"sequence": "2.fasta"})
exp = (G / "emboss_pepstats_out.pepstats").read_text()
rows.append({"tool": "pepstats", "exit": code, "galaxy_emboss_5": nums(exp, P), "ours_6_6": nums(out, P)})
code, out, err = run("iep", {"step": 0.5, "amino": 1, "termini": True}, {"sequence": "2.fasta"})
exp = (G / "emboss_iep_out.iep").read_text()
rows.append({"tool": "iep", "exit": code, "galaxy_emboss_5": nums(exp, {"isoelectric_point": P["isoelectric_point"]}),
             "ours_6_6": nums(out, {"isoelectric_point": P["isoelectric_point"]})})
for tool, brief in (("needle", True), ("water", False)):
    code, out, err = run(tool, {"gapopen": 10, "gapextend": 0.5, "brief": brief},
                         {"asequence": "2.fasta", "bsequence": "1.fasta"}, extra=("-aformat3", "score"))
    exp = (G / f"emboss_{tool}_out.score").read_text()
    sc = lambda t: [float(x) for x in re.findall(r"\(([-\d.]+)\)\s*$", t, re.M)]  # noqa: E731
    rows.append({"tool": tool, "exit": code, "galaxy_emboss_5": {"scores": sc(exp)}, "ours_6_6": {"scores": sc(out)},
                 "galaxy_raw": exp.strip().splitlines()[0], "ours_raw": out.strip().splitlines()[0] if out else err[:200]})
for r in rows:
    a, b = r["galaxy_emboss_5"], r["ours_6_6"]
    r["match"] = {k: (a.get(k) == b.get(k)) for k in a}
atomic_write_json(ROOT / "reports" / "galaxy_crosscheck.json", rows)
print(json.dumps(rows, indent=1))
