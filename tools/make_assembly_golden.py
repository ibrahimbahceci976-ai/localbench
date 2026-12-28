"""Regenerate references/golden/native/assembly_pydna.json: frozen assembly cases + pydna oracles.

Usage: .venv\\Scripts\\python.exe tools\\make_assembly_golden.py

The oracle is pydna (BSD-3-Clause; no GPL is imported here):

  * Gibson/HiFi -> ``pydna.assembly2.gibson_assembly(frags, limit, circular_only)``
  * Golden Gate -> ``pydna.assembly2.golden_gate_assembly(frags, [enzyme], allow_blunt, circular_only)``
    (the enzyme must be a Biopython restriction object, not its name)

Both sides answer the same question from different code: given these fragments, which products can be built?
The frozen file records the product lengths and, for circular products, a rotation-independent canonical
hash, so "the same molecule written from a different starting base" counts as the same molecule and a real
difference still shows up.

What the comparison pins and what it does not:

  * Pinned: which fragment orders are possible, the product sequence, the product count (including the cases
    where more than one assembly exists), and the Type IIS cut positions by way of the product sequence.
  * Not pinned: the risk flags and the Turkish advisories. They are this engine's reading of the result, not
    a second tool's; they are frozen as engine output so a later change is visible, but pydna is not asked
    about them.
  * Not a claim: neither side models efficiency, molar ratio, ligase fidelity or transformation. "Possible"
    means the sequences fit. The published T4 fidelity matrices (Potapov et al. 2018) are NOT bundled.

Every fragment here is synthetic (seeded RNG inside localbench.native.examples_data, or written here), so no
third-party sequence is redistributed.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

import pydna                                         # noqa: E402
from Bio.Restriction import RestrictionBatch          # noqa: E402
from pydna.assembly2 import gibson_assembly, golden_gate_assembly   # noqa: E402
from pydna.dseqrecord import Dseqrecord              # noqa: E402

from localbench.native import assembly, examples_data       # noqa: E402
from localbench.native import restriction as rx             # noqa: E402

OUT = ROOT / "references" / "golden" / "native" / "assembly_pydna.json"


def _canon(seq: str, circular: bool) -> str:
    """A rotation- and strand-independent key, so two writings of one molecule hash the same."""
    seq = seq.upper()
    if not seq:
        return ""
    if circular:
        both = []
        for s in (seq, rx.revcomp(seq)):
            both += [s[i:] + s[:i] for i in range(len(s))]
        seq = min(both)
    else:
        seq = min(seq, rx.revcomp(seq))
    return hashlib.sha256(seq.encode("ascii")).hexdigest()


def _fasta(pairs) -> str:
    out = []
    for name, seq in pairs:
        body = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
        out.append(f">{name}\n{body}\n")
    return "".join(out)


def _ring(bodies, arm_nt, seed0):
    """Three fragments whose ends share `arm_nt` bases, so they close one circle in one order."""
    arms = [examples_data._clean_body(arm_nt, seed0 + i) for i in range(len(bodies))]
    out = []
    for i, body in enumerate(bodies):
        out.append((f"f{i + 1}", arms[i - 1] + body + arms[i]))
    return out


def cases() -> list[dict]:
    out: list[dict] = []

    # 1. the Gibson example the interface loads
    out.append({
        "name": "gibson_example_circular",
        "note": "the example the UI loads: three fragments, 25 bp arms, one 855 bp circle",
        "fragments": examples_data.gibson_fragments_fasta(),
        "params": {"method": "gibson", "product_topology": "circular", "min_overlap": 15,
                   "fragments_circular": False, "allow_flip": True},
    })

    # 2. two fragments, linear product: the arm exists at one end only, so the order is forced
    a = examples_data._clean_body(240, 20261270)
    b = examples_data._clean_body(200, 20261271)
    arm = examples_data._clean_body(25, 20261272)
    out.append({
        "name": "gibson_two_fragments_linear",
        "note": "two fragments sharing one 25 bp arm: a single linear product, no circle",
        "fragments": _fasta([("f1", a + arm), ("f2", arm + b)]),
        "params": {"method": "gibson", "product_topology": "linear", "min_overlap": 15,
                   "fragments_circular": False, "allow_flip": False},
    })

    # 3. an arm shorter than the engine's minimum: nothing assembles, and that is the honest answer
    short = examples_data._clean_body(10, 20261273)
    out.append({
        "name": "gibson_arm_below_minimum",
        "note": "a 10 bp shared end with min_overlap 15: no assembly is reported rather than a guess",
        "fragments": _fasta([("f1", a + short), ("f2", short + b)]),
        "params": {"method": "gibson", "product_topology": "linear", "min_overlap": 15,
                   "fragments_circular": False, "allow_flip": False},
    })

    # 4. three fragments whose arms are all distinct: exactly one circle
    out.append({
        "name": "gibson_three_distinct_arms",
        "note": "three synthetic fragments, 20 bp distinct arms, one circle",
        "fragments": _fasta(_ring([examples_data._clean_body(n, s) for n, s in
                                   ((260, 20261274), (240, 20261275), (200, 20261276))], 20, 20261280)),
        "params": {"method": "gibson", "product_topology": "circular", "min_overlap": 15,
                   "fragments_circular": False, "allow_flip": True},
    })

    # 5. the Golden Gate example the interface loads
    out.append({
        "name": "goldengate_example_circular",
        "note": "the example the UI loads: backbone + two parts, BsaI at both ends, 1992 bp circle",
        "fragments": examples_data.goldengate_fragments_fasta(),
        "params": {"method": "goldengate", "enzyme": "BsaI", "product_topology": "circular",
                   "fragments_circular": False, "allow_flip": True},
    })

    # 6. the same parts with a second enzyme's sites instead: BsaI does not cut, so nothing assembles
    swapped = [(n, s.replace("GGTCTCA", "GGTCTGA").replace("TGAGACC", "TCAGACC"))
               for n, s in examples_data.goldengate_fragments()]
    out.append({
        "name": "goldengate_enzyme_does_not_cut",
        "note": "the recognition sites are broken by one base: BsaI finds nothing and no part is usable",
        "fragments": _fasta(swapped),
        "params": {"method": "goldengate", "enzyme": "BsaI", "product_topology": "circular",
                   "fragments_circular": False, "allow_flip": True},
    })

    return out


def oracle(case: dict) -> dict:
    frags = assembly.parse_fragments(case["fragments"])
    cfg = assembly.parse_params(case["params"])
    circular = cfg["product_topology"] == "circular"
    recs = [Dseqrecord(f["sequence"], circular=cfg["fragments_circular"]) for f in frags]
    if cfg["method"] == "gibson":
        prods = gibson_assembly(recs, limit=cfg["min_overlap"], circular_only=circular)
    else:
        enzymes = list(RestrictionBatch([cfg["enzyme"]]))
        prods = golden_gate_assembly(recs, enzymes, allow_blunt=False, circular_only=circular)
    keep = [p for p in prods if bool(p.circular) == circular]
    return {"pydna_version": pydna.__version__,
            "n_products": len(keep),
            "lengths": sorted(len(p.seq) for p in keep),
            "canonical_sha256": sorted(_canon(str(p.seq), circular) for p in keep)}


def engine(case: dict) -> dict:
    res = assembly.TOOL.run(case["params"], {"fragments": case["fragments"]})
    circular = res["topology"] == "circular"
    asm = res["assemblies"]
    p = res["product"]
    return {"n_fragments": res["n_fragments"],
            "n_assemblies": res["n_assemblies"],
            "unique": res["unique"],
            "clean": res["clean"],
            "lengths": sorted(a["length"] for a in asm),
            "canonical_sha256": sorted(_canon(a["sequence"], circular) for a in asm),
            "order": [f"{o['name']}({o['orientation']})" for o in (p or {}).get("order", [])],
            "junctions": [{"upstream": j["upstream"], "downstream": j["downstream"],
                           "overlap_seq": j.get("overlap_seq"), "overhang_seq": j.get("overhang_seq")}
                          for j in (p or {}).get("junctions", [])],
            "remaining_sites": (p or {}).get("remaining_sites"),
            # engine-only reading of the result; frozen so a change is visible, not compared with pydna
            "risks": [[r["kind"], r["severity"]] for r in res["risks"]],
            "advisory_count": res["n_advisories"]}


def main() -> None:
    built, disagreements = [], []
    for case in cases():
        eng, orc = engine(case), oracle(case)
        agree = (eng["n_assemblies"] == orc["n_products"]
                 and eng["lengths"] == orc["lengths"]
                 and eng["canonical_sha256"] == orc["canonical_sha256"])
        if not agree:
            disagreements.append({"case": case["name"], "engine": eng["lengths"], "pydna": orc["lengths"]})
        built.append({**case, "engine": eng, "oracle": orc,
                      "agreement": {"products_equal": agree,
                                    "compared": "assembly count, lengths and rotation-independent hashes"}})

    doc = {
        "schema": "localbench.assembly-golden",
        "schema_version": 1,
        "oracle": {"name": "pydna", "version": pydna.__version__,
                   "call": ("pydna.assembly2.gibson_assembly / golden_gate_assembly "
                            "(Biopython restriction objects for the enzyme)"),
                   "licence": "BSD-3-Clause"},
        "tolerances": {"product_sequence": "exact up to rotation and strand for circular products",
                       "product_count": "exact",
                       "risks": "not compared: this engine's reading, frozen only"},
        "note": ("Every fragment here is synthetic. The comparison pins which orders are possible and what "
                 "the product is - not efficiency, not ligase fidelity (the published T4 matrices are not "
                 "bundled) and not transformation."),
        "generated_by": "tools/make_assembly_golden.py",
        "summary": {"cases": len(built),
                    "disagreements": disagreements,
                    "engine_version": assembly.TOOL.spec.version},
        "cases": built,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(built)} cases, {len(disagreements)} disagreement(s)")
    for d in disagreements:
        print("  DISAGREEMENT", d)


if __name__ == "__main__":
    main()
