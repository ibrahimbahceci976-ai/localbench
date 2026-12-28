"""Generate references/golden/native/conservation_jalview.json by EXECUTING Jalview 2.11.5.3.

    python -I validation/native/make_golden_conservation.py <jalview-all.jar> <java_bin_dir>

Compiles BatchCons.java into a temporary directory, runs all cases in one JVM, and stores input + Jalview output.
"""
import hashlib
import json
import pathlib
import random
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
JAR, JBIN = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
sys.path.insert(0, str(ROOT / "engine"))
from localbench.native.examples_data import ALIGNMENT  # noqa: E402

AA = "ACDEFGHIKLMNPQRSTVWY"


def cases():
    out = []

    def add(name, seqs, max_gap=25):
        out.append({"name": name, "max_gap_pct": max_gap, "sequences": list(seqs)})

    # the ten research cases (REA-Research/validation/jalview, 10/10 there)
    add("identical", ["ACDEFG"] * 3)
    add("hydrophobic-mix", ["ILVF", "LIVF", "VLIF", "ILVW"])
    add("charged-mix", ["DEKR", "EDRK", "KRDE"])
    add("gaps-below-cut", ["A-C", "A-C", "AGC", "ATC"], 50)
    add("gaps-above-cut", ["A-C", "A-C", "AGC", "ATC"])
    add("lowercase", ["acde", "ACDE", "aCdE"])
    add("ragged-lengths", ["ACDEF", "ACD", "ACDEFGH"], 60)
    add("nonstandard-X-B", ["AXB", "AXB", "AYB"])
    add("many-seqs-thresh", ["AL"] * 33 + ["KL"])
    add("dot-gaps", ["A.C", "A.C", "ADC", "AEC", "AFC"], 40)
    # edge cases
    add("single sequence", ["MKVLAAGIDEHW"])
    add("all-gap column", ["A-C", "A-C", "A-C"], 100)
    add("ambiguity codes Z J O U", ["AZJOU", "AZJOU", "AZJOU"])
    add("Z vs E", ["Z", "E", "E"])
    add("B vs D/N", ["B", "D", "N"])
    add("B with gaps", ["B", "-", "-"], 100)
    add("B only", ["B", "B", "B"])
    add("B with X (gap-like)", ["B", "X", "X"], 100)
    add("B below threshold among 34", ["L"] * 33 + ["B"])
    add("B against every residue", [f"B{r}" for r in AA])
    for r in AA:
        add(f"B and {r}", ["B", r], 100)
    add("X vs residues", ["X", "A", "A", "A"])
    add("stop symbol", ["A*", "A*", "AK"])
    add("dash and dot mixed", ["A-.C", "A.-C", "AKRC", "AKRC"], 75)
    add("gap pct equal to cut", ["A-", "AK", "AK", "AK"], 25)
    add("max gap 0", ["AC", "AC", "A-"], 0)
    add("max gap 100", ["A-", "--", "--"], 100)
    add("property-identical (I/L/V)", ["I", "L", "V"])
    add("only aromatic shared (F/W/Y/H)", ["F", "W", "Y", "H"])
    for n in (33, 34, 66, 67, 100):          # threshold = 3 * n // 100 boundaries
        add(f"threshold n={n}, one odd residue", ["L"] * (n - 1) + ["D"])
        add(f"threshold n={n}, two odd residues", ["L"] * (n - 2) + ["D", "D"])
        add(f"threshold n={n}, one gap", ["L"] * (n - 1) + ["-"])
    add("example alignment", [l for l in ALIGNMENT.splitlines() if not l.startswith(">")])
    rnd = random.Random(20261206)
    for k in range(40):
        n, w = rnd.randint(2, 40), rnd.randint(5, 40)
        pool = rnd.choice([AA, "ILVFMWYC", "DEKRHNQ", AA + "--", AA + "-.BZX"])
        base = [rnd.choice(AA) for _ in range(w)]
        seqs = ["".join(b if rnd.random() < 0.6 else rnd.choice(pool) for b in base) for _ in range(n)]
        add(f"random #{k} n={n} w={w}", seqs, rnd.choice([0, 10, 25, 50, 100]))
    return out


def main():
    cs = cases()
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([str(JBIN / "javac"), "-cp", str(JAR), "-d", tmp,
                        str(pathlib.Path(__file__).with_name("BatchCons.java"))], check=True)
        stdin = "".join(f"{c['max_gap_pct']}\t{','.join(c['sequences'])}\n" for c in cs)
        p = subprocess.run([str(JBIN / "java"), "-cp", f"{JAR};{tmp}", "BatchCons"], input=stdin,
                           capture_output=True, text=True, encoding="utf-8", check=True)
    lines = p.stdout.splitlines()
    assert len(lines) == len(cs), (len(lines), len(cs), p.stderr[-2000:])
    for c, l in zip(cs, lines):
        c["jalview"] = l
    out = {"generator": "validation/native/make_golden_conservation.py", "oracle": "Jalview 2.11.5.3",
           "oracle_jar_sha256": hashlib.sha256(JAR.read_bytes()).hexdigest(),
           "call": "Conservation.calculateConservation(name, seqs, 0, width-1, posOrNeg=false, maxGapPct, calcNow=false)"
                   ".getConsSequence()", "cases": cs}
    dst = ROOT / "references" / "golden" / "native" / "conservation_jalview.json"
    dst.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(dst, len(cs), "cases")


if __name__ == "__main__":
    main()
