"""Restriction-ligation cloning planner (independent implementation, standard library only).

What it answers
---------------
"I cut this vector and this insert with these enzymes - what can ligate, in which orientation, how long is
the product, and what can go wrong?" The planner works on the fragments produced by
:mod:`localbench.native.restriction`, so site finding and cut positions are the same code (and the same
Biopython-validated table) the digest panel uses.

End model
---------
A digest fragment is the interval between two consecutive top-strand cuts, so every base of the molecule
belongs to exactly one fragment and the top strands of consecutive fragments can simply be concatenated.
Each end carries the *top-strand span between the two cuts of that site* (``overhang_seq``) and the signed
overhang (``rcut - fcut``: positive = 5' overhang, negative = 3' overhang, zero = blunt).

Two ends anneal when the signed overhangs are equal **and** the spans are identical. This is the standard
compatible-end rule written in top-strand coordinates: it accepts the classic compatible pairs
(BamHI/BglII/BclI ``GATC``, SalI/XhoI ``TCGA``, EcoRI/MfeI ``AATT``, NheI/XbaI/AvrII/SpeI ``CTAG``), and it
never pairs a 5' overhang with a 3' overhang of the same letters, which would not anneal.

Reverse-complementing a fragment keeps the overhang *type* and reverses its span, so an insert is tested in
both orientations. When both orientations give a product the cloning is **not** directional (the classic
single-enzyme case, roughly 50/50 in the tube); when only one works it is directional.

What the result reports
-----------------------
* every vector and insert fragment with its two ends,
* every circular vector+insert product (backbone, insert, orientation, length, both junctions),
* for each junction: the two enzymes, the overhang, and whether the junction **regenerates** a site of one
  of the enzymes used (checked by searching the rebuilt junction window),
* side reactions: vector re-circularisation (religation), insert self-circularisation and insert tandem
  (multimer) risk, with the effect of phosphatase treatment stated.

Deliberate limits (also listed as evidence limitations)
-------------------------------------------------------
* Exactly one vector fragment plus one insert fragment per product: three-fragment and partial digests,
  Gibson/Golden Gate multi-part assemblies and PCR products are other wizards (plan items 2.5b/2.5c).
* No efficiency, molar ratio, incubation or transformation model: "possible" here means "the ends match",
  not "it will work at the bench". Blunt ligation is off by default because it is non-directional and much
  less efficient; switching it on only changes what is *reported*.
* Methylation (Dam/Dcm/CpG), star activity, enzyme buffer compatibility and heat-inactivation behaviour are
  not modelled. A site blocked by methylation in a real host will still be cut here.
* Phosphatase treatment is taken as fully effective: a dephosphorylated vector is reported as unable to
  self-ligate, which in a real reaction is a strong reduction, not a guarantee.

Validation: products are cross-checked at runtime against pydna's ``restriction_ligation_assembly``
(``crosscheck.ligation``) when pydna is installed, and in ``tests/test_native_ligation.py`` against pydna
and ``Bio.Restriction``. pydna and Biopython are oracles only; neither is imported by this module.
"""
from __future__ import annotations

from ..registry.schema import Param, ToolSpec
from . import restriction as rx
from .base import NativeTool, ToolError

MAX_FRAGMENTS = 200          # per molecule; a planner is not a whole-genome tool
MAX_PRODUCTS = 50            # hard cap on reported products
JUNCTION_WINDOW = 12         # bases kept either side of a junction when looking for a regenerated site
MAX_PRODUCT_SEQUENCE = 50_000  # bp: longer products are reported without their sequence (result.json stays small)


def fragment_sequence(seq: str, frag: dict) -> str:
    """Top strand of one digest fragment, wrapping across the origin when needed."""
    a, b = frag["start"] - 1, frag["end"]
    out = seq[a:b] if a < b else seq[a:] + seq[:b]
    if len(out) != frag["length"]:                      # pragma: no cover - guards a digest contract change
        raise ToolError("internal", f"fragment length {frag['length']} does not match the extracted sequence")
    return out


def _end(e: dict | None) -> dict:
    if not e:
        return {"enzyme": None, "overhang": 0, "overhang_seq": "", "end": "molecule end"}
    return {"enzyme": e.get("enzyme"), "overhang": int(e.get("overhang", 0)),
            "overhang_seq": e.get("overhang_seq", ""), "end": e.get("end", "molecule end")}


def fragment_records(molecule: str, seq: str, enzymes: list[str], circular: bool) -> tuple[list[dict], dict]:
    """Digest one molecule and return (fragment records, digest summary)."""
    res = rx.digest(seq, enzymes, circular)
    if res["n_fragments"] > MAX_FRAGMENTS:
        raise ToolError("resource", f"{molecule}: {res['n_fragments']} fragments; at most {MAX_FRAGMENTS} "
                                    "are planned (use fewer enzymes)", "enzymes")
    records = []
    for i, f in enumerate(res["fragments"], start=1):
        left, right = _end(f.get("left_end")), _end(f.get("right_end"))
        records.append({"id": f"{molecule[:1].upper()}{i}", "molecule": molecule, "index": i,
                        "start": f["start"], "end": f["end"], "length": f["length"],
                        "form": f["form"], "orientation": "+", "sequence": fragment_sequence(seq, f),
                        "left": left, "right": right,
                        "cut_ends": int(left["enzyme"] is not None) + int(right["enzyme"] is not None)})
    summary = {"molecule": molecule, "length": res["length"], "circular": res["circular"],
               "n_cuts": res["n_cuts"], "n_fragments": res["n_fragments"],
               "cuts": res["cuts"], "per_enzyme": res["per_enzyme"],
               "fragment_sizes": sorted((f["length"] for f in res["fragments"]), reverse=True)}
    return records, summary


def _flip_end(e: dict) -> dict:
    return {"enzyme": e["enzyme"], "overhang": e["overhang"],
            "overhang_seq": rx.revcomp(e["overhang_seq"]) if e["overhang_seq"] else "", "end": e["end"]}


_DEFINITE_DNA = frozenset("ACGT")


def _overhang_span(rec: dict) -> tuple[int, int]:
    """Top-strand overhang base counts (left 5' overhang k, right 3' overhang m) carried inside rec['sequence']."""
    left, right = rec["left"], rec["right"]
    k = len(left["overhang_seq"]) if left["overhang"] > 0 else 0
    m = len(right["overhang_seq"]) if right["overhang"] < 0 else 0
    return k, m


def has_overlapping_cuts(rec: dict) -> bool:
    """True when two cuts overlap inside a fragment (e.g. neoschizomers AatII+ZraI or SmaI+XmaI on one site).

    When len(sequence) < k + m, the fragment's top-strand overhang intervals collide: flipping it would slice
    with a negative bound and fabricate a 0 bp sequence / impossible circular product.
    """
    k, m = _overhang_span(rec)
    return len(rec["sequence"]) < k + m


def flip(rec: dict) -> dict:
    """The same fragment read from the other strand, kept in the same top-strand convention.

    A top-strand interval carries an overhang only where the top strand is the protruding strand: a 5'
    overhang at the left end (the bases lie between the two cuts and belong to the fragment on the right)
    and a 3' overhang at the right end. Reading the molecule from the other strand swaps which strand
    protrudes, so flipping is **not** a plain reverse complement: the 5' overhang of the old right end moves
    to the front, the old left 5' overhang leaves the top strand (the bottom strand now carries it), and 3'
    overhangs move the other way. Concatenating top strands therefore keeps working after a flip."""
    s, left, right = rec["sequence"], rec["left"], rec["right"]
    k, m = _overhang_span(rec)
    if len(s) < k + m:
        raise ValueError(
            f"overlapping cuts on fragment {rec.get('id', '?')}: length {len(s)} bp < overhang span {k + m} bp "
            f"({left.get('enzyme')}/{right.get('enzyme')})"
        )
    core = s[k: len(s) - m] if m else s[k:]
    head = rx.revcomp(right["overhang_seq"]) if right["overhang"] > 0 else ""
    tail = rx.revcomp(left["overhang_seq"]) if left["overhang"] < 0 else ""
    out = dict(rec)
    out["sequence"] = head + rx.revcomp(core) + tail
    out["length"] = len(out["sequence"])
    out["left"], out["right"] = _flip_end(right), _flip_end(left)
    out["orientation"] = "-" if rec["orientation"] == "+" else "+"
    return out


def compatible(up: dict, down: dict, allow_blunt: bool = False) -> dict:
    """Can the right end ``up`` be ligated to the left end ``down``? Returns {ok, reason}."""
    if up["enzyme"] is None or down["enzyme"] is None:
        return {"ok": False, "reason": "uncut molecule end (no enzyme-generated end to ligate)"}
    if up["overhang"] != down["overhang"]:
        return {"ok": False, "reason": f"different end type ({up['end']} vs {down['end']})"}
    if up["overhang"] == 0:
        return {"ok": bool(allow_blunt), "reason": "blunt ends: possible but non-directional and inefficient"
                if allow_blunt else "blunt ligation is switched off"}
    if not (set(up["overhang_seq"]) <= _DEFINITE_DNA and set(down["overhang_seq"]) <= _DEFINITE_DNA):
        return {"ok": False, "reason": f"ambiguous base in overhang ({up['overhang_seq']} vs {down['overhang_seq']})"}
    if up["overhang_seq"] != down["overhang_seq"]:
        return {"ok": False, "reason": f"overhangs do not anneal ({up['overhang_seq']} vs {down['overhang_seq']})"}
    return {"ok": True, "reason": f"{up['end']} {up['overhang_seq']} anneals"}


def regenerated_sites(window: str, cut_at: int, enzymes: list[str]) -> list[str]:
    """Enzymes whose recognition site appears across the junction of a rebuilt window."""
    out = []
    for name in enzymes:
        for hit in rx.find_sites(window, name, circular=False):
            if hit["start"] - 1 < cut_at < hit["end"]:
                out.append(name)
                break
    return out


def junction(up: dict, down: dict, enzymes: list[str], allow_blunt: bool) -> dict:
    """One ligation point: which ends meet, whether they anneal and what the sequence becomes."""
    fit = compatible(up["right"], down["left"], allow_blunt)
    tail, head = up["sequence"][-JUNCTION_WINDOW:], down["sequence"][:JUNCTION_WINDOW]
    window = tail + head
    return {"upstream": up["id"], "downstream": down["id"],
            "upstream_enzyme": up["right"]["enzyme"], "downstream_enzyme": down["left"]["enzyme"],
            "end": up["right"]["end"], "overhang": up["right"]["overhang"],
            "overhang_seq": up["right"]["overhang_seq"], "ok": fit["ok"], "reason": fit["reason"],
            "window": f"{tail}|{head}", "regenerates": regenerated_sites(window, len(tail), enzymes)}


def self_circularisation(rec: dict, enzymes: list[str], allow_blunt: bool) -> dict:
    """Can one fragment close on itself (vector religation / insert self-circle)?"""
    j = junction(rec, rec, enzymes, allow_blunt)
    return {"fragment": rec["id"], "length": rec["length"], "possible": j["ok"], "reason": j["reason"],
            "overhang_seq": j["overhang_seq"], "regenerates": j["regenerates"]}


def products(backbones: list[dict], inserts: list[dict], enzymes: list[str], allow_blunt: bool,
             limit: int = MAX_PRODUCTS) -> list[dict]:
    """Every circular vector+insert product whose two junctions both anneal, longest backbone first."""
    out: list[dict] = []
    for b in sorted(backbones, key=lambda r: -r["length"]):
        if has_overlapping_cuts(b):
            continue
        for ins in sorted(inserts, key=lambda r: -r["length"]):
            if has_overlapping_cuts(ins):
                continue
            hits = []
            for cand in (ins, flip(ins)):
                j1 = junction(b, cand, enzymes, allow_blunt)
                j2 = junction(cand, b, enzymes, allow_blunt)
                if j1["ok"] and j2["ok"]:
                    hits.append((cand, j1, j2))
            for cand, j1, j2 in hits:
                length = b["length"] + cand["length"]
                seq = (b["sequence"] + cand["sequence"]) if length <= MAX_PRODUCT_SEQUENCE else ""
                out.append({"id": f"P{len(out) + 1}", "backbone": b["id"], "backbone_bp": b["length"],
                            "insert": ins["id"], "insert_bp": cand["length"],
                            "orientation": cand["orientation"], "length": length, "form": "circular",
                            "directional": len(hits) == 1, "blunt": j1["overhang"] == 0 or j2["overhang"] == 0,
                            "junctions": [dict(j1, side="vector -> insert"), dict(j2, side="insert -> vector")],
                            "sequence": seq, "sequence_omitted": not seq,
                            "backbone_ends": [b["left"]["enzyme"], b["right"]["enzyme"]],
                            "insert_ends": [cand["left"]["enzyme"], cand["right"]["enzyme"]]})
                if len(out) >= limit:
                    return out
    return out


def vector_reassembly(backbone: dict, others: list[dict], enzymes: list[str], allow_blunt: bool) -> list[dict]:
    """Other vector fragments that fit straight back into the backbone (the excised stuffer re-inserting).

    This is the competing reaction a double digest is meant to defeat, and the reason a backbone is
    gel-purified: the planner reports it, but does not model its efficiency."""
    out = []
    for f in others:
        if has_overlapping_cuts(f):
            continue
        for cand in (f, flip(f)):
            if (junction(backbone, cand, enzymes, allow_blunt)["ok"]
                    and junction(cand, backbone, enzymes, allow_blunt)["ok"]):
                out.append({"fragment": f["id"], "length": f["length"], "orientation": cand["orientation"]})
                break
    return out


def plan(vector_seq: str, insert_seq: str, enzymes: list[str], vector_circular: bool, insert_circular: bool,
         allow_blunt: bool = False, dephosphorylated: bool = True) -> dict:
    """Digest both molecules, enumerate the products and list the side reactions."""
    vfrags, vsum = fragment_records("vector", vector_seq, enzymes, vector_circular)
    ifrags, isum = fragment_records("insert", insert_seq, enzymes, insert_circular)
    prods = products(vfrags, ifrags, enzymes, allow_blunt)
    religation = [self_circularisation(f, enzymes, allow_blunt)
                  for f in vfrags if f["cut_ends"] == 2 and not has_overlapping_cuts(f)]
    insert_self = [self_circularisation(f, enzymes, allow_blunt)
                   for f in ifrags if f["cut_ends"] == 2 and not has_overlapping_cuts(f)]
    used = sorted({p["backbone"] for p in prods})
    by_id = {f["id"]: f for f in vfrags}
    reassembly = {b: vector_reassembly(by_id[b], [f for f in vfrags if f["id"] != b], enzymes, allow_blunt)
                  for b in used}
    risks = []
    closes = [r for r in religation if r["possible"]]
    if closes:
        listed = ", ".join("{0} {1} bp".format(r["fragment"], r["length"]) for r in closes)
        risks.append({"kind": "vector religation", "fragment": ",".join(r["fragment"] for r in closes),
                      "detail": f"{len(closes)} vector fragment(s) can close on themselves ({listed}): "
                                "empty-vector background",
                      "suppressed_by": "5' dephosphorylation (phosphatase)" if dephosphorylated else None,
                      "active": not dephosphorylated})
    for b, parts in reassembly.items():
        if parts:
            listed = ", ".join("{0} {1} bp".format(p["fragment"], p["length"]) for p in parts)
            risks.append({"kind": "vector reassembly", "fragment": b,
                          "detail": f"backbone {b} can take its own excised fragment(s) back ({listed}) instead of "
                                    "the insert; gel-purify the backbone and keep the insert in excess",
                          "suppressed_by": None, "active": True})
    for r in insert_self:
        if r["possible"]:
            risks.append({"kind": "insert self-circle / tandem", "fragment": r["fragment"],
                          "detail": f"insert fragment {r['fragment']} ({r['length']} bp) has mutually compatible "
                                    "ends: it can circularise alone or ligate head-to-tail into a tandem insert",
                          "suppressed_by": None, "active": True})
    non_directional = [p["id"] for p in prods if not p["directional"]]
    if non_directional:
        risks.append({"kind": "non-directional", "fragment": None,
                      "detail": f"both insert orientations give a product ({', '.join(non_directional)}): "
                                "colonies must be screened for orientation",
                      "suppressed_by": "cut with two different enzymes that leave different overhangs",
                      "active": True})
    plan_warnings = []
    for mol, frags in (("vector", vfrags), ("insert", ifrags)):
        bad = [f for f in frags if has_overlapping_cuts(f)]
        if bad:
            desc = ", ".join(
                f"{f['id']} ({f['length']} bp, {f['left']['enzyme']}/{f['right']['enzyme']})" for f in bad
            )
            plan_warnings.append(
                f"{mol}: overlapping cuts (e.g. neoschizomers on the same site) produced invalid fragment(s) "
                f"{desc}; excluded from ligation — select one enzyme per recognition site"
            )
    recommended = next((p["id"] for p in prods if p["directional"]), prods[0]["id"] if prods else None)
    return {"enzymes": enzymes, "vector": vsum, "insert": isum,
            "fragments": {"vector": vfrags, "insert": ifrags},
            "products": prods, "n_products": len(prods), "recommended": recommended,
            "religation": religation, "insert_self_ligation": insert_self, "reassembly": reassembly,
            "risks": risks, "dephosphorylated": bool(dephosphorylated), "allow_blunt": bool(allow_blunt),
            "backbones_used": used, "warnings": plan_warnings}


def _why_no_product(result: dict, allow_blunt: bool) -> list[str]:
    """A plain explanation when nothing can be assembled (the most common support question)."""
    out = []
    v, i = result["vector"], result["insert"]
    if v["n_cuts"] == 0:
        out.append("the vector is not cut by any of the selected enzymes, so it has no end to ligate")
    if i["n_cuts"] == 0:
        out.append("the insert is not cut by any of the selected enzymes, so it has no end to ligate")
    if v["n_cuts"] and i["n_cuts"]:
        ve = sorted({f"{f[s]['end']} {f[s]['overhang_seq'] or '(blunt)'}"
                     for f in result["fragments"]["vector"] for s in ("left", "right") if f[s]["enzyme"]})
        ie = sorted({f"{f[s]['end']} {f[s]['overhang_seq'] or '(blunt)'}"
                     for f in result["fragments"]["insert"] for s in ("left", "right") if f[s]["enzyme"]})
        out.append(f"no pair of ends anneals: vector offers {', '.join(ve) or 'nothing'}; "
                   f"insert offers {', '.join(ie) or 'nothing'}")
        if not allow_blunt and any(f[s]["enzyme"] and f[s]["overhang"] == 0
                                   for f in result["fragments"]["vector"] + result["fragments"]["insert"]
                                   for s in ("left", "right")):
            out.append("blunt ends are present but blunt ligation is switched off")
    return out


class LigationTool(NativeTool):
    method = ("Restriction-ligation planning on the fragments of localbench.native.restriction: compatible-end matching "
              "in top-strand coordinates, both insert orientations, junction rebuild and site-regeneration check "
              "(independent implementation, standard library only)")
    references = [
        "Cohen SN, Chang ACY, Boyer HW, Helling RB (1973) Construction of biologically functional bacterial "
        "plasmids in vitro. PNAS 70(11):3240-3244.",
        "Sambrook J, Russell DW (2001) Molecular Cloning: A Laboratory Manual, 3rd ed., Cold Spring Harbor "
        "Laboratory Press - chapter on ligation, compatible ends and phosphatase treatment.",
        "Pereira F et al. (2025) pydna: a free, open-source Python package for planning and simulating "
        "bioinformatics-aided molecular cloning. (Runtime and test-time oracle; no code included.)",
    ]
    validation = {"oracle": "pydna 5.5.7 restriction_ligation_assembly (runtime, when installed) and "
                            "Bio.Restriction (Biopython 1.85) at release time",
                  # The golden file is shared with native.restriction: a ligation product is only as right as the
                  # cut that produced it, so the frozen cut positions are the frozen expectation here too. The
                  # field must stay a bare path -- tools/make_poster_pack.py opens and hashes it.
                  "golden": "references/golden/native/restriction_biopython.json",
                  "golden_covers": "cut positions",
                  "test": "tests/test_native_ligation.py"}
    spec = ToolSpec(
        id="native.ligation", name="ligation", version="1.0.0", suite="LocalBench native",
        purpose="Plan a restriction-ligation cloning: which fragments ligate, in which orientation, what the "
                "product looks like and what can go wrong",
        backend="python:localbench.native.ligation",
        params=[
            Param("vector", "sequence", label="Vector (FASTA or plain DNA)", required=True, level="parameter",
                  seq_type="nucleotide", formats=["fasta"]),
            Param("insert", "sequence", label="Insert (FASTA or plain DNA)", required=True, level="parameter",
                  seq_type="nucleotide", formats=["fasta"]),
            Param("enzymes", "string", label="Enzymes (comma separated)", required=True, level="parameter",
                  default="EcoRI,HindIII",
                  help=f"applied to both molecules; {len(rx.ENZYMES)} enzymes available, at most "
                       f"{rx.MAX_ENZYMES} per digest"),
            Param("vector_circular", "boolean", label="Vector is circular (plasmid)", default=True,
                  level="standard", help="Sites and fragments wrap across the origin"),
            Param("insert_circular", "boolean", label="Insert is circular", default=False, level="standard",
                  help="Switch on when the insert is cut out of another plasmid"),
            Param("dephosphorylated", "boolean", label="Vector dephosphorylated (phosphatase)", default=True,
                  level="standard", help="Reports vector religation as suppressed"),
            Param("allow_blunt", "boolean", label="Allow blunt ligation", default=False, level="additional",
                  help="Blunt ends are non-directional and much less efficient"),
        ],
        outputs=[{"name": "result.json", "format": "json", "description": "fragments, products, junctions, risks"},
                 {"name": "products.fasta", "format": "fasta", "description": "product sequences (circular, "
                                                                              "written from the vector junction)"}],
        resources={"timeout_s": 120, "max_input_mb": 10, "cpu": "low"},
        groups=["nucleotide"],
        status={"compatible_ends": "signed overhang + top-strand span, validated against pydna",
                "efficiency": "not modelled: 'possible' means the ends match, not that it will work at the bench"},
    )

    def _parse(self, inputs: dict) -> tuple[tuple[str, str], tuple[str, str], list[str]]:
        warnings: list[str] = []
        out = []
        for name in ("vector", "insert"):
            text = inputs.get(name)
            if not isinstance(text, str) or not text.strip():
                raise ToolError("invalid_input", f"input '{name}' (DNA) is required", name)
            try:
                label, seq, warn = rx.parse_sequence(text)
            except ToolError as e:
                raise ToolError(e.code, f"{name}: {e.message}", name) from None
            warnings.extend(f"{name}: {w}" for w in warn)
            out.append((label, seq))
        return out[0], out[1], warnings

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        (vname, vseq), (iname, iseq), warnings = self._parse(inputs)
        names = rx.parse_enzymes(params.get("enzymes"))
        if bool(params.get("insert_circular", False)) and bool(params.get("vector_circular", True)) is False:
            warnings.append("a linear vector with a circular insert is unusual; check the two switches")
        for label, seq in ((vname, vseq), (iname, iseq)):
            short = [n for n in names if len(rx.ENZYMES[n]["site"]) > len(seq)]
            if short:
                warnings.append(f"{label} is shorter than the recognition site of {', '.join(short)}")
        return {"vector": f">{vname}\n{vseq}\n", "insert": f">{iname}\n{iseq}\n"}, warnings

    def run(self, params: dict, inputs: dict) -> dict:
        (vname, vseq), (iname, iseq), warnings = self._parse(inputs)
        names = rx.parse_enzymes(params.get("enzymes"))
        allow_blunt = bool(params.get("allow_blunt", False))
        res = plan(vseq, iseq, names, bool(params.get("vector_circular", True)),
                   bool(params.get("insert_circular", False)), allow_blunt,
                   bool(params.get("dephosphorylated", True)))
        res["vector"]["name"], res["insert"]["name"] = vname, iname
        warnings.extend(res.get("warnings", ()))
        if not res["products"]:
            warnings.extend(_why_no_product(res, allow_blunt))
        if any(p["blunt"] for p in res["products"]):
            warnings.append("a blunt junction is involved: the product is reported, but blunt ligation is "
                            "non-directional and much less efficient than a sticky-end ligation")
        if any(p["sequence_omitted"] for p in res["products"]):
            warnings.append(f"product longer than {MAX_PRODUCT_SEQUENCE:,} bp: the sequence is not written into "
                            "result.json (lengths and junctions are)")
        if len(res["products"]) >= MAX_PRODUCTS:
            warnings.append(f"product list truncated at {MAX_PRODUCTS}")
        regenerated = sorted({e for p in res["products"] for j in p["junctions"] for e in j["regenerates"]})
        if regenerated:
            warnings.append(f"junction(s) regenerate a site of {', '.join(regenerated)}: the product can be cut "
                            "again with the same enzyme (useful for screening, and a risk for later steps)")
        res["warnings"] = warnings
        res["regenerated_enzymes"] = regenerated
        return res

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        """One FASTA with the product sequences, so the map view can open a product directly."""
        lines = []
        for p in result.get("products", []):
            if not p.get("sequence"):
                continue
            seq = p["sequence"]
            body = "\n".join(seq[i: i + 70] for i in range(0, len(seq), 70))
            lines.append(f">{p['id']} {result['vector'].get('name', 'vector')}+{result['insert'].get('name', 'insert')} "
                         f"{p['length']} bp circular insert_{p['orientation']} "
                         f"({'directional' if p['directional'] else 'both orientations possible'})\n{body}\n")
        return {"products.fasta": "".join(lines)} if lines else {}

    def evidence_results(self, result: dict) -> list:
        v, i = result["vector"], result["insert"]
        subject = (f"{v.get('name', 'vector')} ({v['length']} bp) + {i.get('name', 'insert')} ({i['length']} bp), "
                   f"{'+'.join(result['enzymes'])}")
        out = [{"name": "products", "value": result["n_products"], "unit": "circular products", "subject": subject}]
        best = next((p for p in result["products"] if p["id"] == result["recommended"]), None)
        if best:
            out += [{"name": "product_length", "value": best["length"], "unit": "bp",
                     "subject": f"{best['id']} = {best['backbone_bp']} bp backbone + {best['insert_bp']} bp insert"},
                    {"name": "insert_orientation", "value": best["orientation"], "unit": None,
                     "subject": f"{best['id']} ({'directional' if best['directional'] else 'both orientations'})"},
                    {"name": "junction_overhangs", "value": ",".join(j["overhang_seq"] or "blunt"
                                                                    for j in best["junctions"]),
                     "unit": None, "subject": f"{best['id']} junctions"}]
        return out

    def table(self, result: dict) -> tuple[list, list]:
        head = ["product", "length_bp", "backbone", "backbone_bp", "insert", "insert_bp", "orientation",
                "directional", "junction_1", "overhang_1", "junction_2", "overhang_2", "regenerates"]
        rows = []
        for p in result["products"]:
            j1, j2 = p["junctions"]
            rows.append([p["id"], p["length"], p["backbone"], p["backbone_bp"], p["insert"], p["insert_bp"],
                         p["orientation"], "yes" if p["directional"] else "no",
                         f"{j1['upstream_enzyme']}/{j1['downstream_enzyme']}", j1["overhang_seq"] or "blunt",
                         f"{j2['upstream_enzyme']}/{j2['downstream_enzyme']}", j2["overhang_seq"] or "blunt",
                         ",".join(sorted(set(j1["regenerates"] + j2["regenerates"]))) or ""])
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 48.0 + sum(len(v) for v in inputs.values()) * 8 / 2**20


TOOL = LigationTool()
