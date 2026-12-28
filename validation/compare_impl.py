"""Validate an independent implementation against the EMBOSS golden outputs.

    python -I validation/compare_impl.py <tool> <path/to/module.py>

The module must expose  run(inputs: dict[str, str], params: dict) -> dict[str, str]  returning the
text of each EMBOSS output file (e.g. {"outfile": "..."}). For every golden case the result is
classified per field:
    exact   identical text after localbench.parsers.normalise()
    numeric all parsed numeric fields within tolerance (tolerances below; EMBOSS prints fixed decimals)
    wrong   otherwise
Results are written to validation/results/<tool>-<module>.json (never overwriting earlier runs).
"""
import importlib.util
import json
import math
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench import parsers  # noqa: E402
from localbench.fsutil import atomic_write_json  # noqa: E402

# absolute tolerances = half a unit in the last printed decimal of EMBOSS output
TOL = {"molecular_weight": 0.005, "average_residue_weight": 0.0005, "charge": 0.05, "isoelectric_point": 0.00005,
       "mole_pct": 0.0005, "dayhoff": 0.0005, "a280_1mgml_reduced": 0.0005, "a280_1mgml_cystine": 0.0005,
       "inclusion_body_improbability": 0.0005, "identity_pct": 0.05, "similarity_pct": 0.05, "gaps_pct": 0.05,
       "score": 0.05, "bound": 0.005, "ph": 0.005}


def flatten(x, prefix=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from flatten(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from flatten(v, f"{prefix}[{i}]")
    else:
        yield prefix, x


def compare_numbers(ref, got):
    bad = []
    rf, gf = dict(flatten(ref)), dict(flatten(got))
    for k, rv in rf.items():
        gv = gf.get(k)
        leaf = k.split(".")[-1].split("[")[0]
        if isinstance(rv, (int, float)) and rv is not None:
            if not isinstance(gv, (int, float)) or math.fabs(rv - gv) > TOL.get(leaf, 0.0) + 1e-12:
                bad.append({"field": k, "ref": rv, "got": gv})
        elif rv != gv and leaf not in ("alignment_text",):
            bad.append({"field": k, "ref": rv, "got": gv})
    return bad


def main(tool, module_path):
    spec = importlib.util.spec_from_file_location("impl_under_test", module_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rows = []
    for man in sorted((ROOT / "references/golden/emboss" / tool).glob("*/manifest.json")):
        m = json.loads(man.read_text())
        inputs = {f.stem: f.read_text() for f in man.parent.glob("*.fasta")}
        t0 = time.perf_counter()
        try:
            out = mod.run(inputs, m["params"])
            err = None
        except Exception as e:  # noqa: BLE001
            out, err = {}, repr(e)
        dt = time.perf_counter() - t0
        ref_text = (man.parent / next(o for o in m["outputs"] if o.startswith("outfile"))).read_text(encoding="latin-1")
        got_text = out.get("outfile", "")
        exact = parsers.normalise(ref_text) == parsers.normalise(got_text)
        diffs = [] if exact else compare_numbers(parsers.PARSERS[tool](ref_text), parsers.PARSERS[tool](got_text) if got_text else None)
        rows.append({"case": m["case"], "class": "exact" if exact else ("numeric" if not diffs and got_text else "wrong"),
                     "diffs": diffs[:20], "error": err, "runtime_s": round(dt, 4)})
    res = {"tool": tool, "module": str(module_path), "cases": len(rows),
           "exact": sum(r["class"] == "exact" for r in rows), "numeric": sum(r["class"] == "numeric" for r in rows),
           "wrong": sum(r["class"] == "wrong" for r in rows), "rows": rows, "tolerances": TOL}
    out_path = ROOT / "validation" / "results" / f"{tool}-{pathlib.Path(module_path).stem}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    atomic_write_json(out_path, res, overwrite=False)
    print(json.dumps({k: res[k] for k in ("tool", "cases", "exact", "numeric", "wrong")}), "->", out_path)
    return res


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
