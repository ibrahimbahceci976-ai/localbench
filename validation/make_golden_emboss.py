"""Generate EMBOSS 6.6.0 golden reference outputs (write-once) for the five protein tools.

    python -I validation/make_golden_emboss.py

Each case is executed through the application engine (the same path the UI uses) against the
reference binaries, and stored in references/golden/emboss/<tool>/<case>/ with input, argv, output
and a manifest. Existing golden cases are never overwritten (re-running only adds missing cases and
verifies that the reference still reproduces the stored output).
"""
import json
import pathlib
import random
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench.fsutil import atomic_write_json, sha256_file, write_baseline  # noqa: E402
from localbench.jobs import JobManager  # noqa: E402
from localbench.parsers import normalise  # noqa: E402
from localbench.state import State  # noqa: E402

INP = ROOT / "validation" / "emboss" / "inputs"
GOLD = ROOT / "references" / "golden" / "emboss"

rng = random.Random(6600)
AA = "ACDEFGHIKLMNPQRSTVWY"


def rand_prot(n):
    return "".join(rng.choice(AA) for _ in range(n))


def fasta(*recs):
    return "".join(f">{n}\n{s}\n" for n, s in recs)


HUMAN = (INP / "lysozyme_human.fasta").read_text()
CHICK = (INP / "lysozyme_chicken.fasta").read_text()
UBIQ = fasta(("UBIQ_HUMAN", "MQIFVKTLTGKTITLEVEPSDTIENVKAKIQDKEGIPPDQQRLIFAGKQLEDGRTLSDYNIQKESTLHLVLRLRGG"))
ODD = fasta(("ODD_RESIDUES", "ACDEFGHIKLMNPQRSTVWYBZXUACDEFGHIKLMNPQRSTVWY"))
SHORT = fasta(("DIPEPTIDE", "GG"))
MULTI = fasta(("RAND1", rand_prot(120)), ("RAND2", rand_prot(300)), ("RAND3", rand_prot(57)))
RAND_A = fasta(("RANDA", rand_prot(250)))
RAND_B = fasta(("RANDB", rand_prot(230)))

CASES = {
    "pepstats": [("lysozyme_default", {}, {"sequence": HUMAN}),
                 ("ubiquitin_default", {}, {"sequence": UBIQ}),
                 ("lysozyme_chicken_mono", {"mono": True}, {"sequence": CHICK}),
                 ("odd_residues", {}, {"sequence": ODD}),
                 ("dipeptide", {}, {"sequence": SHORT}),
                 ("multi_notermini", {"termini": False}, {"sequence": MULTI})],
    "iep": [("lysozyme_default", {}, {"sequence": HUMAN}),
            ("ubiquitin_step01", {"step": 0.1}, {"sequence": UBIQ}),
            ("lysozyme_ss4_step005", {"disulphides": 4, "step": 0.05}, {"sequence": HUMAN}),
            ("modified", {"amino": 2, "carboxyl": 0, "lysinemodified": 1, "termini": True}, {"sequence": UBIQ}),
            ("multi", {}, {"sequence": MULTI})],
    "pepinfo": [("lysozyme_default", {}, {"sequence": HUMAN}),
                ("ubiquitin_hw19", {"hwindow": 19}, {"sequence": UBIQ}),
                ("lysozyme_nogeneral", {"generalplot": False}, {"sequence": HUMAN})],
    "needle": [("lysozymes_default", {}, {"asequence": HUMAN, "bsequence": CHICK}),
               ("lysozymes_go5_ge1", {"gapopen": 5, "gapextend": 1}, {"asequence": HUMAN, "bsequence": CHICK}),
               ("random_endweight", {"endweight": True, "endopen": 5, "endextend": 0.2},
                {"asequence": RAND_A, "bsequence": RAND_B}),
               ("one_vs_many", {}, {"asequence": UBIQ, "bsequence": MULTI}),
               ("blosum45", {"datafile": "EBLOSUM45"}, {"asequence": HUMAN, "bsequence": CHICK})],
    "water": [("lysozymes_default", {}, {"asequence": HUMAN, "bsequence": CHICK}),
              ("random_go20", {"gapopen": 20}, {"asequence": RAND_A, "bsequence": RAND_B}),
              ("one_vs_many", {}, {"asequence": UBIQ, "bsequence": MULTI}),
              ("pam250", {"datafile": "EPAM250", "gapopen": 14, "gapextend": 2}, {"asequence": HUMAN, "bsequence": CHICK})],
}


def main():
    state = State()
    jm = JobManager(workers=2, state=state)
    summary = []
    for tool, cases in CASES.items():
        for name, params, inputs in cases:
            d = GOLD / tool / name
            job = jm.wait(jm.submit(f"emboss.{tool}", params, inputs, mode="golden")["id"])
            if job["status"] != "done":
                summary.append((tool, name, "FAILED", job.get("error")))
                continue
            jd = ROOT / job["out_dir"]
            if (d / "manifest.json").exists():
                old = json.loads((d / "manifest.json").read_text())
                same = all(normalise((jd / f).read_text(encoding="latin-1")) ==
                           normalise((d / f).read_text(encoding="latin-1")) for f in old["outputs"])
                summary.append((tool, name, "reproduced" if same else "DIFFERS", None))
                continue
            d.mkdir(parents=True, exist_ok=True)
            files = {}
            for f in job["outputs"] + [p.name for p in jd.glob("*.fasta")]:
                write_baseline(d / f, (jd / f).read_bytes())
                files[f] = sha256_file(d / f)
                state.add_artifact(f"emboss.{tool}", "golden_output", d / f, immutable=True, note=name)
            atomic_write_json(d / "manifest.json", {
                "tool": f"emboss.{tool}", "case": name, "emboss_version": "6.6.0", "params": job["params"],
                "argv": job["argv"], "config": job["config"], "outputs": job["outputs"], "sha256": files,
                "runtime_s": job["runtime_s"], "peak_mem_mb": job["peak_mem_mb"], "created": job["finished"],
                "note": "Rundate line in alignment headers is run-dependent; compare after localbench.parsers.normalise()"})
            summary.append((tool, name, "created", None))
    for row in summary:
        print(*row)
    bad = [r for r in summary if r[2] in ("FAILED", "DIFFERS")]
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
