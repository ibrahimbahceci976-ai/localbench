"""Regenerate references/golden/native/pcr_pydna.json: frozen in-silico PCR cases + pydna oracles.

Usage: .venv\\Scripts\\python.exe tools\\make_pcr_golden.py

The oracle is pydna (BSD-3-Clause; no GPL is imported here). ``pydna.amplify.Anneal`` runs the same question
from a different implementation: given a template and two primers, which amplicons exist when a primer needs
at least ``limit`` exactly matching 3' bases? The frozen file records, per case, the amplicon lengths and the
SHA-256 of every amplicon sequence from both sides, so a later build cannot quietly drift: a changed footprint
rule, a changed origin-crossing rule or a changed tail handling all show up as a different hash.

What the comparison pins and what it does not:

  * Pinned: which sites exist at a given footprint length, which site pairs give a product, the product
    sequence including the 5' tails as typed, and the behaviour across a circular origin.
  * Not pinned: the footprint Tm values and the suggested annealing range. pydna computes Tm with a different
    model, so comparing them would compare two formulas, not two answers. The Tm values are frozen here as
    this engine's own numbers (``engine`` block) and their nearest-neighbour model is tested against
    Biopython in tests/test_native_primer.py.
  * Not a claim: nothing here says a band will be clean on the bench. Both sides answer "do these sequences
    fit", not "does this reaction work".

Every template and primer in this file is synthetic (seeded RNG inside localbench.native.examples_data, or written
here), so no third-party sequence is redistributed.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

import pydna                                         # noqa: E402
from pydna.amplify import Anneal                     # noqa: E402
from pydna.dseqrecord import Dseqrecord              # noqa: E402
from pydna.primer import Primer                      # noqa: E402

from localbench.native import examples_data, pcr            # noqa: E402

OUT = ROOT / "references" / "golden" / "native" / "pcr_pydna.json"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _synthetic(n: int, seed: int) -> str:
    """A clean ACGT body with the same generator the shipped examples use."""
    return examples_data._clean_body(n, seed)


def _fasta(name: str, seq: str) -> str:
    body = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
    return f">{name}\n{body}\n"


def cases() -> list[dict]:
    out: list[dict] = []

    # 1. the simplest honest case: a linear template, two untailed 20-mers, one product
    body = _synthetic(600, 20261260)
    fwd, rev = body[100:120], pcr.revcomp(body[400:420])
    out.append({
        "name": "linear_exact_pair",
        "note": "linear 600 bp template, two untailed 20-mers, one 320 bp product",
        "template": _fasta("sentetik_duz", body),
        "primers": _fasta("ileri", fwd) + _fasta("geri", rev),
        "params": {"template_circular": False, "min_anneal": 15, "max_product": 10000},
    })

    # 2 & 3. exactly what the interface offers, so the shipped examples are frozen too
    out.append({
        "name": "example_plain",
        "note": "the plain example the UI loads: circular 2400 bp vector, matched 20-mers, 313 bp",
        "template": examples_data.pcr_template_fasta(),
        "primers": examples_data.pcr_primers_fasta(),
        "params": {"template_circular": True, "min_anneal": 15, "max_product": 10000},
    })
    out.append({
        "name": "example_tailed",
        "note": "the tailed example: same footprints plus EcoRI / HindIII 5' tails, 329 bp",
        "template": examples_data.pcr_template_fasta(),
        "primers": examples_data.pcr_tailed_primers_fasta(),
        "params": {"template_circular": True, "min_anneal": 15, "max_product": 10000},
    })

    # 4. a product that only exists because the template is circular: the reverse site lies upstream
    ring = _synthetic(800, 20261261)
    # forward near the end, reverse near the start: the amplicon has to run across the origin
    f4, r4 = ring[700:720], pcr.revcomp(ring[90:110])
    out.append({
        "name": "circular_across_origin",
        "note": "circular 800 bp template; the only pair that faces itself runs across the origin (210 bp)",
        "template": _fasta("sentetik_halka", ring),
        "primers": _fasta("ileri", f4) + _fasta("geri", r4),
        "params": {"template_circular": True, "min_anneal": 15, "max_product": 10000},
    })

    # 5. the same pair on the same sequence read as linear: no product at all
    out.append({
        "name": "same_pair_read_as_linear",
        "note": "same template and pair with 'circular' off: the sites exist but do not face each other",
        "template": _fasta("sentetik_halka", ring),
        "primers": _fasta("ileri", f4) + _fasta("geri", r4),
        "params": {"template_circular": False, "min_anneal": 15, "max_product": 10000},
    })

    # 6. a forward primer that binds twice: two products, and the engine must report both
    rep = _synthetic(500, 20261262)
    site = rep[200:225]
    dup = rep[:350] + site + rep[350:]          # the forward footprint now exists at two places
    f6, r6 = site[-20:], pcr.revcomp(dup[460:480])
    out.append({
        "name": "forward_primer_binds_twice",
        "note": "a repeated 25 bp block gives the forward primer two sites: two amplicons, not one",
        "template": _fasta("sentetik_tekrar", dup),
        "primers": _fasta("ileri", f6) + _fasta("geri", r6),
        "params": {"template_circular": False, "min_anneal": 15, "max_product": 10000},
    })

    # 7. the footprint rule itself: a 3' mismatch kills a site that a shorter footprint would accept
    mm = _synthetic(400, 20261263)
    f7 = mm[80:100][:-1] + ("A" if mm[99] != "A" else "C")      # last base deliberately wrong
    r7 = pcr.revcomp(mm[300:320])
    out.append({
        "name": "three_prime_mismatch_removes_the_site",
        "note": "the forward primer differs in its last 3' base only: neither side reports a product",
        "template": _fasta("sentetik_uyumsuz", mm),
        "primers": _fasta("ileri_3p_uyumsuz", f7) + _fasta("geri", r7),
        "params": {"template_circular": False, "min_anneal": 15, "max_product": 10000},
    })

    # 8. the forward *footprint itself* straddles the origin (not just the amplicon): the first bases of the
    # template belong to the primer and must not be copied a second time into the middle piece
    org = _synthetic(500, 20261264)
    f8, r8 = org[-10:] + org[:10], pcr.revcomp(org[200:220])
    out.append({
        "name": "forward_site_straddles_the_origin",
        "note": "circular 500 bp template; the forward footprint spans the origin, so the amplicon is 230 bp",
        "template": _fasta("sentetik_koken", org),
        "primers": _fasta("ileri_koken", f8) + _fasta("geri", r8),
        "params": {"template_circular": True, "min_anneal": 15, "max_product": 10000},
    })

    return out


def oracle(case: dict) -> dict:
    """pydna's answer to the same question, with the same minimum footprint."""
    _, tpl, _ = pcr.parse_template(case["template"])
    primers = pcr.parse_primers(case["primers"])
    rec = Dseqrecord(tpl, circular=case["params"]["template_circular"])
    anneal = Anneal([Primer(p["sequence"], id=p["name"]) for p in primers], rec,
                    limit=case["params"]["min_anneal"])
    prods = [str(p.seq).upper() for p in anneal.products]
    prods = [p for p in prods if len(p) <= case["params"]["max_product"]]
    return {"pydna_version": pydna.__version__,
            "n_products": len(prods),
            "lengths": sorted(len(p) for p in prods),
            "sequence_sha256": sorted(_sha(p) for p in prods)}


def engine(case: dict) -> dict:
    res = pcr.TOOL.run(case["params"], {"template": case["template"], "primers": case["primers"]})
    prods = [p["sequence"] for p in res["products"]]
    return {"n_sites": res["n_sites"],
            "n_products": res["n_products"],
            "n_designed_products": res["n_designed_products"],
            "intended": res["intended"],
            "clean": res["clean"],
            "lengths": sorted(p["length"] for p in res["products"]),
            "sequence_sha256": sorted(_sha(p) for p in prods),
            "footprints": sorted([p["forward_footprint"], p["reverse_footprint"]]
                                 for p in res["products"]),
            "tails": sorted([p["forward_tail"], p["reverse_tail"]] for p in res["products"]),
            "wraps_origin": sorted(p["wraps_origin"] for p in res["products"]),
            # this engine's own Tm numbers, frozen but NOT compared with pydna (different model)
            "footprint_tm_c": sorted([p["tm_forward_footprint"], p["tm_reverse_footprint"]]
                                     for p in res["products"]),
            "advisory_count": res["n_advisories"]}


def main() -> None:
    built, disagreements = [], []
    for case in cases():
        eng, orc = engine(case), oracle(case)
        agree = (eng["n_products"] == orc["n_products"]
                 and eng["lengths"] == orc["lengths"]
                 and eng["sequence_sha256"] == orc["sequence_sha256"])
        if not agree:
            disagreements.append({"case": case["name"], "engine": eng["lengths"],
                                  "pydna": orc["lengths"]})
        built.append({**case, "engine": eng, "oracle": orc,
                      "agreement": {"products_equal": agree,
                                    "compared": "amplicon count, lengths and sequence hashes"}})

    doc = {
        "schema": "localbench.pcr-golden",
        "schema_version": 1,
        "oracle": {"name": "pydna", "version": pydna.__version__,
                   "call": "pydna.amplify.Anneal(primers, Dseqrecord(template, circular), limit).products",
                   "licence": "BSD-3-Clause"},
        "tolerances": {"amplicon_sequence": "exact", "amplicon_count": "exact",
                       "footprint_tm_c": "not compared: pydna uses a different Tm model"},
        "note": ("Every template and primer here is synthetic. The comparison pins the footprint rule, the "
                 "site pairing, the tail handling and the circular origin behaviour - not reaction success "
                 "and not the annealing temperature."),
        "generated_by": "tools/make_pcr_golden.py",
        "summary": {"cases": len(built),
                    "disagreements": disagreements,
                    "engine_version": pcr.TOOL.spec.version},
        "cases": built,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(built)} cases, {len(disagreements)} disagreement(s)")
    for d in disagreements:
        print("  DISAGREEMENT", d)


if __name__ == "__main__":
    main()
