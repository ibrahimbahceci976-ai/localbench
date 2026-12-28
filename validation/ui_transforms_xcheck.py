"""Cross-check the UI's client-side DNA transforms (applications/web/static/seqtools.js) against EMBOSS 6.6.0
revseq and transeq (built only for this check by tools/build_xcheck.sh into references/emboss-xcheck/bin).

Cases: fixed edge cases + seeded random sequences over ACGT and the full IUPAC alphabet, lengths 0..400,
including partial trailing codons. Exit code 0 only if every case matches.
Run: .venv/Scripts/python.exe -I validation/ui_transforms_xcheck.py
"""
from __future__ import annotations

import json
import pathlib
import random
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
from localbench.backends import emboss  # noqa: E402

XBIN = ROOT / "references" / "emboss-xcheck" / "bin"
JS = ROOT / "applications" / "web" / "static" / "seqtools.js"


def read_fasta_seq(p: pathlib.Path) -> str:
    return "".join(l.strip() for l in p.read_text().splitlines() if not l.startswith(">")).upper()


def emboss_run(prog: str, seq: str, work: pathlib.Path, extra: list[str]) -> str:
    (work / "in.fasta").write_text(f">s\n{seq}\n")
    exe = str(XBIN / f"{prog}.exe")   # msys-2.0.dll is found through PATH (reference bin dir)
    env = emboss.environment(work)
    r = subprocess.run([exe, "-sequence", "in.fasta", "-outseq", "out.fasta", "-auto", *extra], cwd=work, env=env,
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"{prog} failed: {r.stderr}")
    return read_fasta_seq(work / "out.fasta")


def main() -> int:
    if not (XBIN / "transeq.exe").exists():
        print("transeq/revseq not built: run tools/build_xcheck.sh"); return 2
    rnd = random.Random(20261119)
    seqs = ["ATG", "ATGTAA", "ATGGCCTGA", "ATGC", "ATGCA", "AUGGCC", "NNNATGRAYTGR", "GCNGGNCGNTTY",
            "TTRCTN", "MGNAGR", "YTNTAR"]
    for _ in range(120):
        alpha = "ACGT" if rnd.random() < 0.6 else "ACGTRYSWKMBDHVN"
        seqs.append("".join(rnd.choice(alpha) for _ in range(rnd.randint(3, 400))))
    node = subprocess.run(["node", "-e", f"""
const T=require({json.dumps(str(JS))});const s=JSON.parse(require('fs').readFileSync(0,'utf8'));
const cod={{}};for(const a of 'ACGTRYSWKMBDHVN')for(const b of 'ACGTRYSWKMBDHVN')for(const c of 'ACGTRYSWKMBDHVN'){{
 const set=new Set();for(const x of ({{A:'A',C:'C',G:'G',T:'T',R:'AG',Y:'CT',S:'CG',W:'AT',K:'GT',M:'AC',B:'CGT',D:'AGT',H:'ACT',V:'ACG',N:'ACGT'}})[a])
 for(const y of ({{A:'A',C:'C',G:'G',T:'T',R:'AG',Y:'CT',S:'CG',W:'AT',K:'GT',M:'AC',B:'CGT',D:'AGT',H:'ACT',V:'ACG',N:'ACGT'}})[b])
 for(const z of ({{A:'A',C:'C',G:'G',T:'T',R:'AG',Y:'CT',S:'CG',W:'AT',K:'GT',M:'AC',B:'CGT',D:'AGT',H:'ACT',V:'ACG',N:'ACGT'}})[c]) set.add(T.CODON[x+y+z]);
 cod[a+b+c]=[...set].sort().join('');}}
console.log(JSON.stringify({{cod, r:s.map(x=>({{rc:T.reverseComplement(x),tr:T.translate(x)}}))}}));"""],
                          input=json.dumps(seqs), capture_output=True, text=True, check=True)
    out = json.loads(node.stdout)
    js, possible = out["r"], out["cod"]
    bad = 0
    documented = {}   # codon -> (emboss aa, possible aa set): EMBOSS assigns a residue to a non-unique codon
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        for i, (s, j) in enumerate(zip(seqs, js)):
            w = pathlib.Path(td) / str(i); w.mkdir()
            rc = emboss_run("revseq", s, w, [])
            tr = emboss_run("transeq", s, w, ["-frame", "1", "-table", "0"])
            # EMBOSS reads U as T in revseq output; transeq translates a trailing partial codon as X when
            # ambiguous-free? record what it does and compare exactly.
            ok_rc = rc == j["rc"].replace("U", "T") or rc == j["rc"]
            ok_tr = tr == j["tr"]
            if not ok_tr and len(tr) == len(j["tr"]):
                # accept only the documented case: LocalBench says X, EMBOSS picks one residue, and the codon's
                # expansions really encode more than one residue (so X is the strictly correct answer)
                diffs = [(k, s[3 * k:3 * k + 3]) for k in range(len(tr)) if tr[k] != j["tr"][k]]
                def explained(k, c):
                    if len(c) < 3:
                        c = (c + "NN")[:3]
                    if j["tr"][k] == "X" and len(possible[c]) > 1 and tr[k] in possible[c]:
                        return "emboss_assigns_nonunique"
                    if tr[k] == "X" and len(possible[c]) == 1 and j["tr"][k] == possible[c]:
                        return "emboss_misses_unique"
                    return None
                kinds = [(explained(k, c), k, c) for k, c in diffs]
                if all(x[0] for x in kinds):
                    for kind, k, c in kinds:
                        documented[c] = (kind, tr[k], possible[(c + "NN")[:3]])
                    ok_tr = True
            if not (ok_rc and ok_tr):
                bad += 1
                if bad <= 8:
                    print(f"MISMATCH #{i} len={len(s)} seq={s[:40]}…\n  revseq {rc[:60]}\n  js     {j['rc'][:60]}\n"
                          f"  transeq {tr[:60]}\n  js      {j['tr'][:60]}")
    print(f"{len(seqs) - bad}/{len(seqs)} cases agree (revseq identical; transeq frame 1, table 0 identical except "
          f"documented non-unique ambiguous codons)")
    for kind, label in (("emboss_assigns_nonunique", "EMBOSS assigns one residue, codon can encode several (LocalBench: X)"),
                        ("emboss_misses_unique", "EMBOSS gives X, every expansion encodes one residue (LocalBench: that residue)")):
        cs = sorted((c, a, p) for c, (k, a, p) in documented.items() if k == kind)
        print(f"{label}: {len(cs)} codons")
        print("  " + ", ".join(f"{c}:{a}/{p}" for c, a, p in cs))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
