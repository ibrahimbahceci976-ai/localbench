"""Independent cross-check of EMBOSS pepstats/iep golden outputs.

Two references, neither of which runs EMBOSS:

1. ``model``: a stdlib re-implementation of the EMBOSS 6.6.0 net-charge model
   (Henderson-Hasselbalch with the default ``Epk.dat`` pK table) and of the pepstats
   integer "Charge" field. It must reproduce the golden pI to within ``PI_TOL``.
   This checks that we understand *how* the reference numbers arise.
2. ``biopython`` (optional, only if Biopython is installed): ``Bio.SeqUtils.ProtParam``
   (ExPASy ProtParam-style). Molecular weight and A280 molar extinction coefficients
   should agree closely; pI is *expected* to differ because Biopython uses different
   pK values (Bjellqvist-style). Those differences are reported, not hidden.

Golden files are only read, never regenerated. Usage::

    PYTHONPATH=engine python validation/protparam_crosscheck.py [--json out.json] [--md out.md]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "references" / "golden" / "emboss"
sys.path.insert(0, str(ROOT / "engine"))

from rea import parsers  # noqa: E402

# EMBOSS 6.6.0 emboss/data/Epk.dat, "Original EMBOSS values" (the active, uncommented block).
EPK = {"Amino": 7.5, "Carboxyl": 3.6, "C": 8.5, "D": 3.9, "E": 4.1,
       "H": 6.5, "K": 10.8, "R": 12.5, "Y": 10.1}
# Epk.dat *comments* say B -> 5.5/9.8 D and Z -> 6.0/9.9 E (Dayhoff frequencies), but the golden
# odd_residues pI (5.5081) is only reproduced when B titrates fully as D and Z fully as E
# (fractional weights give 6.31). U and X do not titrate. Empirical finding, see Dogrulama notes.
B_AS_D = 1.0
Z_AS_E = 1.0

PI_TOL = 0.001          # golden prints 4 decimals; EMBOSS bisection resolution
MW_REL_TOL = 1e-4       # avg/mono mass tables differ only in the last digits
CASES = [  # (tool, case, termini) - only default-model cases; modified/disulphide runs are out of scope
    ("pepstats", "ubiquitin_default", True),
    ("pepstats", "lysozyme_default", True),
    ("pepstats", "lysozyme_chicken_mono", True),
    ("pepstats", "dipeptide", True),
    ("pepstats", "multi_notermini", False),
    ("pepstats", "odd_residues", True),
    ("iep", "lysozyme_default", True),
    ("iep", "ubiquitin_step01", True),
    ("iep", "multi", True),
]
SKIPPED = {
    "iep/modified": "amino/lysinemodified parameters change the charge model",
    "iep/lysozyme_ss4_step005": "disulphides=4 removes Cys from the titration",
}


def read_fasta(path: pathlib.Path) -> list[tuple[str, str]]:
    recs: list[tuple[str, list[str]]] = []
    for line in path.read_text().splitlines():
        if line.startswith(">"):
            recs.append((line[1:].split()[0], []))
        elif line.strip() and recs:
            recs[-1][1].append(line.strip())
    return [(name, "".join(parts).upper()) for name, parts in recs]


def _counts(seq: str) -> dict[str, float]:
    c = {a: float(seq.count(a)) for a in "CDEHKRY"}
    c["D"] += B_AS_D * seq.count("B")
    c["E"] += Z_AS_E * seq.count("Z")
    return c


def net_charge(seq: str, ph: float, termini: bool = True) -> float:
    c = _counts(seq)
    pos = sum(c[a] / (1 + 10 ** (ph - EPK[a])) for a in "HKR")
    neg = sum(c[a] / (1 + 10 ** (EPK[a] - ph)) for a in "CDEY")
    if termini:
        pos += 1 / (1 + 10 ** (ph - EPK["Amino"]))
        neg += 1 / (1 + 10 ** (EPK["Carboxyl"] - ph))
    return pos - neg


def isoelectric_point(seq: str, termini: bool = True) -> float:
    lo, hi = 0.0, 14.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if net_charge(seq, mid, termini) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def pepstats_charge(seq: str) -> float:
    """pepstats 'Charge' field: K + R + 0.5*H - D - E - B - Z (B, Z counted acidic as in its property table)."""
    n = seq.count
    return n("K") + n("R") + 0.5 * n("H") - n("D") - n("E") - n("B") - n("Z")


def _biopython(seq: str, mono: bool):
    try:
        from Bio.SeqUtils.ProtParam import ProteinAnalysis
    except ImportError:
        return None
    try:
        pa = ProteinAnalysis(seq, monoisotopic=mono)
        red, cys = pa.molar_extinction_coefficient()
        return {"molecular_weight": pa.molecular_weight(), "isoelectric_point": pa.isoelectric_point(),
                "a280_reduced": red, "a280_cystine": cys}
    except (ValueError, KeyError) as e:  # ambiguous residues (B, Z, X, U) are rejected by ProtParam
        return {"error": str(e)}


def run() -> dict:
    rows = []
    for tool, case, termini in CASES:
        d = GOLDEN / tool / case
        manifest = json.loads((d / "manifest.json").read_text())
        mono = bool(manifest.get("params", {}).get("mono"))
        golden = getattr(parsers, tool)((d / f"outfile.{tool}").read_text())
        for (name, seq), g in zip(read_fasta(d / "sequence.fasta"), golden):
            row = {"tool": tool, "case": case, "sequence": g["sequence"], "length": len(seq),
                   "termini": termini, "mono": mono, "golden": {k: g.get(k) for k in (
                       "isoelectric_point", "charge", "molecular_weight", "a280_reduced", "a280_cystine")}}
            m_pi = isoelectric_point(seq, termini)
            row["model"] = {"isoelectric_point": round(m_pi, 4),
                            "pi_ok": g["isoelectric_point"] is not None and abs(m_pi - g["isoelectric_point"]) <= PI_TOL}
            if tool == "pepstats":
                row["model"]["charge"] = pepstats_charge(seq)
                row["model"]["charge_ok"] = row["model"]["charge"] == g["charge"]
            bp = _biopython(seq, mono)
            if bp is not None and "error" not in bp:
                if tool == "pepstats":
                    gm = g["molecular_weight"]
                    bp["mw_rel_diff"] = abs(bp["molecular_weight"] - gm) / gm
                    bp["mw_ok"] = bp["mw_rel_diff"] <= MW_REL_TOL
                    bp["a280_ok"] = (bp["a280_reduced"], bp["a280_cystine"]) == (g["a280_reduced"], g["a280_cystine"])
                bp["pi_diff"] = (bp["isoelectric_point"] - g["isoelectric_point"]
                                 if termini else None)  # ProtParam always titrates termini
            row["biopython"] = bp
            rows.append(row)
    try:
        import Bio
        bio_version = Bio.__version__
    except ImportError:
        bio_version = None
    return {"biopython_version": bio_version, "epk": EPK, "pi_tol": PI_TOL,
            "mw_rel_tol": MW_REL_TOL, "skipped": SKIPPED, "rows": rows}


def to_markdown(res: dict) -> str:
    out = ["# pepstats/iep bağımsız çapraz kontrol", "",
           f"Biopython: {res['biopython_version'] or 'kurulu değil'} · pI toleransı (model): ±{res['pi_tol']} · "
           f"MW bağıl tolerans (Biopython): {res['mw_rel_tol']}", "",
           "| Araç/vaka | Dizi | Golden pI | Model pI | Golden Charge | Model Charge | Golden MW | ProtParam MW | "
           "Golden A280 (red/cys) | ProtParam A280 | ProtParam pI (Δ) |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in res["rows"]:
        g, m, b = r["golden"], r["model"], r["biopython"] or {}
        ok = lambda v: "✓" if v else "✗"  # noqa: E731
        bp_mw = f"{b['molecular_weight']:.2f}{' ' + ok(b.get('mw_ok')) if 'mw_ok' in b else ''}" if "molecular_weight" in b else "—"
        bp_ec = f"{b['a280_reduced']}/{b['a280_cystine']}{' ' + ok(b.get('a280_ok')) if 'a280_ok' in b else ''}" if "a280_reduced" in b else "—"
        bp_pi = "—"
        if "isoelectric_point" in b:
            bp_pi = f"{b['isoelectric_point']:.4f}" + (f" ({b['pi_diff']:+.3f})" if b.get("pi_diff") is not None else " (termini yok, kıyaslanmaz)")
        if "error" in b:
            bp_mw = bp_ec = bp_pi = "ProtParam belirsiz kalıntıyı reddetti"
        gc = g["charge"] if g["charge"] is not None else "—"
        mc = f"{m['charge']} {ok(m['charge_ok'])}" if "charge" in m else "—"
        gmw = g["molecular_weight"] if g["molecular_weight"] is not None else "—"
        gec = f"{g['a280_reduced']:.0f}/{g['a280_cystine']:.0f}" if g["a280_reduced"] is not None else "—"
        out.append(f"| {r['tool']}/{r['case']} | {r['sequence']} | {g['isoelectric_point']} | "
                   f"{m['isoelectric_point']} {ok(m['pi_ok'])} | {gc} | {mc} | {gmw} | {bp_mw} | {gec} | {bp_ec} | {bp_pi} |")
    out += ["", "Kapsam dışı (model parametreleri değiştiriyor):"]
    out += [f"- `{k}`: {v}" for k, v in res["skipped"].items()]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", type=pathlib.Path)
    ap.add_argument("--md", type=pathlib.Path)
    a = ap.parse_args(argv)
    res = run()
    if a.json:
        a.json.write_text(json.dumps(res, indent=2, ensure_ascii=False))
    md = to_markdown(res)
    if a.md:
        a.md.write_text(md, encoding="utf-8")
    sys.stdout.write(md)
    bad = [r for r in res["rows"] if not r["model"]["pi_ok"] or r["model"].get("charge_ok") is False
           or (r["biopython"] and (r["biopython"].get("mw_ok") is False or r["biopython"].get("a280_ok") is False))]
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
