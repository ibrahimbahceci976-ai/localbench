"""Measured (not estimated) timings for the 2026-12-06 additions. Synthetic inputs only.

    .venv\\Scripts\\python.exe validation/bench_next.py

Writes validation/results/bench_next.json. Numbers are for the machine it runs on; nothing is extrapolated.
"""
from __future__ import annotations

import json
import os
import pathlib
import platform
import random
import sys
import time
import tracemalloc

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench import crosscheck, evidence, formats, project  # noqa: E402
from localbench.adapters import opencloning  # noqa: E402


def timed(fn, reps=3):
    best, peak, out = 1e9, 0, None
    for _ in range(reps):
        tracemalloc.start()
        t = time.perf_counter()
        out = fn()
        best = min(best, time.perf_counter() - t)
        peak = max(peak, tracemalloc.get_traced_memory()[1])
        tracemalloc.stop()
    return out, round(best * 1000, 1), round(peak / 2**20, 1)


def main():
    rnd = random.Random(42)
    fasta = "".join(f">rec{i} synthetic\n" + "".join(rnd.choice("ACGT") for _ in range(10_000)) + "\n"
                    for i in range(1000)).encode()            # ~10 MB, 1000 records
    prot = "".join(f">p{i}\n" + "".join(rnd.choice("ACDEFGHIKLMNPQRSTVWY") for _ in range(400)) + "\n"
                   for i in range(2000)).encode()
    gb_rec = formats.read_file("p.gb", (ROOT / "tests" / "fixtures" / "ptest_synthetic.gb").read_bytes())["records"][0]
    big = dict(gb_rec, sequence="".join(rnd.choice("ACGT") for _ in range(200_000)), circular=True,
               features=[{"key": "misc_feature", "location": {"raw": f"{i * 100 + 1}..{i * 100 + 50}", "strand": 1,
                                                              "start": i * 100 + 1, "end": i * 100 + 50, "simple": True},
                          "qualifiers": [["label", f"f{i}"]]} for i in range(1000)])
    gb_text, _ = formats.write_genbank([big])
    res = {}
    r, ms, mb = timed(lambda: formats.read_file("big.fa", fasta))
    res["preview_fasta_10MB_1000rec"] = {"ms": ms, "peak_MiB": mb, "records": len(r["records"])}
    r, ms, mb = timed(lambda: formats.read_file("prot.fa", prot))
    res["preview_protein_fasta_2000x400aa"] = {"ms": ms, "peak_MiB": mb}
    r, ms, mb = timed(lambda: formats.read_file("big.gb", gb_text.encode()))
    res["preview_genbank_200kb_1000features"] = {"ms": ms, "peak_MiB": mb, "features": len(r["records"][0]["features"])}
    p = project.new("bench")
    for rec in r["records"]:
        project.add_entity(p, project.entity_from_record(rec))
    _, ms, mb = timed(lambda: project.loads(project.dumps(p)))
    res["project_roundtrip_200kb"] = {"ms": ms, "peak_MiB": mb}
    _, ms, mb = timed(lambda: opencloning.import_(opencloning.export(p)[0]))
    res["opencloning_roundtrip_200kb"] = {"ms": ms, "peak_MiB": mb}
    try:
        lys = (ROOT / "validation" / "emboss" / "inputs" / "lysozyme_human.fasta").read_text()
        chk = (ROOT / "validation" / "emboss" / "inputs" / "lysozyme_chicken.fasta").read_text()
        fake = [{"seq_a": "a", "seq_b": "b", "score": 476.0}]
        _, ms, mb = timed(lambda: crosscheck.alignment("needle", fake, {}, lys, chk))
        res["crosscheck_needle_lysozyme_biopython"] = {"ms": ms, "peak_MiB": mb}
    except Exception as e:  # noqa: BLE001
        res["crosscheck_needle_lysozyme_biopython"] = {"skipped": str(e)}
    _, ms, mb = timed(lambda: evidence.make({"id": "t", "version": "1", "engine": "x"}, {}, {},
                                            [{"name": "mw", "value": 1.0, "unit": "Da"}] * 50))
    res["evidence_record_50_results"] = {"ms": ms, "peak_MiB": mb}
    res["_machine"] = {"platform": platform.platform(), "python": platform.python_version(),
                       "cpu": platform.processor(), "logical_cpus": os.cpu_count()}
    res["_not_measured_here"] = ["Mol* load/render time and GPU behaviour on the 'old GPU' target: measured once in "
                                 "the Claude desktop browser pane only (see REA_NEXT_STATUS.md)",
                                 "browser memory use"]
    out = ROOT / "validation" / "results" / "bench_next.json"
    out.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
