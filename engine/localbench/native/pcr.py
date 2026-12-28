"""In-silico PCR: where the primers really bind on a template and what comes out (standard library only).

Why a separate tool
-------------------
``native.primer`` answers *what is the Tm of this primer?* and ``native.primerqc`` answers *will this pair
fight itself?*. Neither looks at a template. This tool answers the third question, the one a cloning plan
actually depends on: **given this template, where does each primer anneal, and what is the amplicon?** The
amplicon it returns is the fragment the Gibson and Golden Gate wizards (``native.assembly``) assemble, so the
tail a primer adds is part of the product here rather than something the user has to splice by hand.

Binding model
-------------
A primer is read as an optional 5' **tail** plus a 3' **footprint**. The footprint is the longest suffix of
the primer that matches the template exactly; only the footprint anneals, the tail hangs off and is copied
into the product. A site counts as priming when the footprint is at least ``min_anneal`` bases long, which is
the same "limit" idea pydna's ``Anneal`` uses (its default is 13; ours is 15 and is a parameter).

Coordinates are top-strand and 1-based in the result:

* a **forward** site is a footprint matching ``template[a-1:a-1+L]``; the primer's 3' end sits at ``a+L-1``
  and extension runs to the right, so the amplicon's top strand starts with the whole forward primer;
* a **reverse** site is a footprint whose reverse complement matches ``template[b-1:b-1+M]``; the primer's
  3' end sits at top-strand position ``b`` and extension runs to the left, so the amplicon's top strand ends
  with the reverse complement of the whole reverse primer.

A pair makes a product when the two footprints do not overlap (``b >= a + L``); on a circular template the
pair is also tried across the origin. The amplicon is therefore
``forward_primer + template[a+L-1 : b-1] + revcomp(reverse_primer)`` - built from the primers as typed, which
is why a tail (restriction site, Gibson homology arm, tag) ends up inside the product.

Deliberate limits (also listed as evidence limitations)
-------------------------------------------------------
* **Exact footprints only.** A primer with an internal mismatch inside its 3' footprint is not reported as
  binding there, and a 3'-terminal mismatch kills the site entirely. Real polymerases do extend some
  mismatched 3' ends, so this tool can miss a mispriming event; it never invents one.
* **No efficiency, no cycle model.** "Product" means the two binding sites exist and face each other, not
  that the band will be clean. Nothing here models polymerase processivity, GC-rich stalling, cycle number,
  template amount or how two products compete.
* **No annealing-temperature prediction.** The footprint Tm values are reported with the same
  nearest-neighbour model as ``native.primer`` (Allawi & SantaLucia 1997 unified parameters), and a *starting
  range* is suggested from the lower footprint Tm. A real Ta comes from a gradient PCR, not from a formula.
* **Primer-primer problems are not checked here** - hairpins and dimers are ``native.primerqc``'s job, and
  this tool says so instead of implying the pair is fine.
* Degenerate primers are not expanded: an ambiguous base in a primer only matches the same IUPAC code in the
  template (the conservative reading ``native.restriction`` uses), so a degenerate primer will usually report
  no site rather than a cloud of sites.

Validation: amplicons are cross-checked at runtime against pydna's ``pcr`` (``crosscheck.pcr``) when pydna is
installed, and in ``tests/test_native_pcr.py`` against pydna's ``Anneal`` (binding sites and amplicon
sequence). pydna is an oracle only; it is not imported by this module.
"""
from __future__ import annotations

from ..registry.schema import Param, ToolSpec
from . import primer as pm
from . import restriction as rx
from .base import NativeTool, ToolError

MAX_TEMPLATE = 1_000_000        # bp
MAX_PRIMER = 200                # nt: longer "primers" are gene fragments, not primers
MIN_PRIMER = 8
MAX_SITES = 200                 # binding sites per primer before the input is refused as unspecific
MAX_PRODUCTS = 50
MAX_PRODUCT_SEQUENCE = 100_000  # bp written into result.json
DEFAULT_MIN_ANNEAL = 15         # nt: the shortest exact 3' footprint that counts as priming
BASES = frozenset("ACGT")


def revcomp(seq: str) -> str:
    return rx.revcomp(seq)


def parse_template(text: str) -> tuple[str, str, list[str]]:
    name, seq, warnings = rx.parse_sequence(text or "")
    if len(seq) > MAX_TEMPLATE:
        raise ToolError("resource", f"template longer than {MAX_TEMPLATE:,} bp", "template")
    return name, seq, [f"template: {w}" for w in warnings]


def parse_primers(text: str) -> list[dict]:
    """Exactly two primers (forward, reverse) as FASTA records or two bare lines."""
    raw = (text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        raise ToolError("invalid_input", "input 'primers' (forward and reverse) is required", "primers")
    records: list[dict] = []
    if raw.startswith(">"):
        cur = None
        for line in raw.split("\n"):
            if line.startswith(">"):
                cur = {"name": line[1:].strip(), "parts": []}
                records.append(cur)
            elif cur is not None:
                cur["parts"].append("".join(line.split()))
        records = [{"name": r["name"], "sequence": "".join(r["parts"])} for r in records]
    else:
        records = [{"name": "", "sequence": "".join(line.split())} for line in raw.split("\n") if line.strip()]
    if len(records) != 2:
        raise ToolError("invalid_input", f"{len(records)} primer record(s) given; this tool needs exactly two "
                                        "(forward first, reverse second)", "primers")
    out = []
    for i, r in enumerate(records, 1):
        role = "forward" if i == 1 else "reverse"
        seq = r["sequence"].upper().replace("U", "T")
        name = r["name"] or f"{role}_primer"
        if not seq:
            raise ToolError("invalid_input", f"primer '{name}' is empty", "primers")
        bad = sorted(set(seq) - rx.ALPHABET)
        if bad:
            raise ToolError("invalid_input", f"primer '{name}' contains invalid characters: {''.join(bad)}",
                            "primers")
        if len(seq) < MIN_PRIMER:
            raise ToolError("invalid_input", f"primer '{name}' is {len(seq)} nt; at least {MIN_PRIMER} are "
                                             "needed to look for a binding site", "primers")
        if len(seq) > MAX_PRIMER:
            raise ToolError("invalid_input", f"primer '{name}' is {len(seq)} nt; at most {MAX_PRIMER} are "
                                             "accepted (longer oligos are gene fragments, not primers)", "primers")
        out.append({"id": role, "role": role, "name": name, "sequence": seq, "length": len(seq)})
    return out


def _int_param(params: dict, name: str, default: int, lo: int, hi: int) -> int:
    raw = params.get(name, default)
    if raw is None or raw == "":
        return default
    if isinstance(raw, bool):
        raise ToolError("invalid_parameter", f"{name} must be a whole number", name)
    try:
        v = int(raw)
    except (TypeError, ValueError):
        raise ToolError("invalid_parameter", f"{name} must be a whole number", name) from None
    if v < lo or v > hi:
        raise ToolError("invalid_parameter", f"{name} must be between {lo} and {hi}", name)
    return v


def parse_params(params: dict) -> dict:
    min_anneal = _int_param(params, "min_anneal", DEFAULT_MIN_ANNEAL, 8, 60)
    max_product = _int_param(params, "max_product", 20_000, 50, MAX_TEMPLATE)
    circular = params.get("template_circular", False)
    if isinstance(circular, str):
        circular = circular.strip().lower() in ("1", "true", "yes", "on")
    cond = pm.parse_conditions(params)
    return {"min_anneal": min_anneal, "max_product": max_product, "template_circular": bool(circular),
            "na_mm": cond["na_mm"], "dnac1_nm": cond["dnac1_nm"], "dnac2_nm": cond["dnac2_nm"]}


def footprint_sites(template: str, primer: str, min_anneal: int, circular: bool) -> list[dict]:
    """All 3'-anchored matches of ``primer`` on the strand it is given against, longest footprint per site.

    The returned ``start`` is the 1-based position of the *first* (5'-most) footprint base and the primer's
    3' end lies ``footprint - 1`` bases further along. A circular template is indexed modulo its length, so a
    site that straddles the origin is found once and is flagged with ``wraps``.

    Matching is conservative in exactly the way ``native.restriction`` is: a template base matches only when
    everything it could stand for is allowed by the primer base, so an ambiguous template position can never
    create a binding site that may not be there.
    """
    n = len(template)
    if n == 0 or len(primer) < min_anneal or min_anneal > n:
        return []

    def match(pos: int, probe: str) -> bool:
        for k, code in enumerate(probe):
            i = pos + k
            if circular:
                i %= n
            elif not 0 <= i < n:
                return False
            if not rx.IUPAC[template[i]] <= rx.IUPAC[code]:
                return False
        return True

    anchor = primer[-min_anneal:]
    sites: list[dict] = []
    for p in range(n if circular else n - min_anneal + 1):
        if not match(p, anchor):
            continue
        start, length = p, min_anneal
        while length < len(primer) and match(start - 1, primer[-length - 1]):
            start -= 1
            length += 1
        sites.append({"start": start % n + 1, "footprint": length,
                      "end": (start + length - 1) % n + 1,
                      "wraps": start < 0 or start + length > n,
                      "tail": len(primer) - length,
                      "footprint_seq": primer[-length:]})
        if len(sites) > MAX_SITES:
            break
    return sites


def binding_sites(template: str, primers: list[dict], min_anneal: int, circular: bool) -> list[dict]:
    """Every site of both primers, on both strands, in top-strand coordinates."""
    rc = revcomp(template)
    n = len(template)
    out: list[dict] = []
    for p in primers:
        for s in footprint_sites(template, p["sequence"], min_anneal, circular):
            out.append({"primer": p["id"], "primer_name": p["name"], "strand": "+",
                        "start": s["start"], "three_prime": s["end"], "footprint": s["footprint"],
                        "tail": s["tail"], "footprint_seq": s["footprint_seq"], "wraps": s["wraps"]})
        for s in footprint_sites(rc, p["sequence"], min_anneal, circular):
            # a footprint at rc[i:i+L] covers template[n-i-L : n-i]; the primer's 3' end is that span's
            # leftmost top-strand base, because a reverse primer is extended leftwards in top coordinates
            a = (n - (s["start"] - 1) - s["footprint"]) % n
            out.append({"primer": p["id"], "primer_name": p["name"], "strand": "-",
                        "start": a + 1, "three_prime": a + 1,
                        "footprint": s["footprint"], "tail": s["tail"],
                        "footprint_seq": s["footprint_seq"], "wraps": s["wraps"]})
    out.sort(key=lambda s: (s["start"], s["strand"], s["primer"]))
    for i, s in enumerate(out, 1):
        s["id"] = f"S{i}"
    return out


def _tm(seq: str, cfg: dict) -> float | None:
    if len(seq) < 2 or set(seq) - BASES:
        return None
    try:
        return pm.tm_nn(seq, na_mm=cfg["na_mm"], dnac1_nm=cfg["dnac1_nm"], dnac2_nm=cfg["dnac2_nm"])["tm_c"]
    except ToolError:                                       # pragma: no cover - guarded by parse_conditions
        return None


def products(template: str, primers: list[dict], sites: list[dict], cfg: dict) -> list[dict]:
    """Every amplicon a forward site and a reverse site facing each other can give."""
    n = len(template)
    fwd = [s for s in sites if s["strand"] == "+"]
    rev = [s for s in sites if s["strand"] == "-"]
    by_id = {p["id"]: p for p in primers}
    out: list[dict] = []
    for f in fwd:
        f_end = f["start"] - 1 + f["footprint"]             # 0-based index just after the forward footprint
        # a footprint that straddles the origin ends *before* its own start in top-strand coordinates; without
        # this fold the first bases of the template would be copied twice (once inside the primer, once as the
        # start of the middle piece) and the amplicon would come out too long
        f_wraps = f_end > n
        if f_wraps:
            f_end -= n
        for r in rev:
            r_start = r["start"] - 1                        # 0-based index of the reverse 3' end
            inner = r_start - f_end
            wrapped = f_wraps or bool(r["wraps"])           # the product crosses the origin either way
            if inner < 0:
                if not cfg["template_circular"]:
                    continue
                inner += n
                wrapped = True
                if inner < 0:
                    continue
            middle = template[f_end:r_start] if r_start >= f_end else template[f_end:] + template[:r_start]
            fp = by_id[f["primer"]]["sequence"]
            rp = by_id[r["primer"]]["sequence"]
            seq = fp + middle + revcomp(rp)
            if len(seq) > cfg["max_product"]:
                continue
            tm_f, tm_r = _tm(f["footprint_seq"], cfg), _tm(r["footprint_seq"], cfg)
            low = min([t for t in (tm_f, tm_r) if t is not None], default=None)
            gc = round(100.0 * sum(1 for c in seq if c in "GC") / len(seq), 1) if seq else 0.0
            out.append({
                "forward_site": f["id"], "reverse_site": r["id"],
                "forward_primer": f["primer_name"], "reverse_primer": r["primer_name"],
                "forward_3prime": f["three_prime"], "reverse_3prime": r["three_prime"],
                "forward_footprint": f["footprint"], "reverse_footprint": r["footprint"],
                "forward_tail": f["tail"], "reverse_tail": r["tail"],
                "template_span": inner + f["footprint"] + r["footprint"],
                "wraps_origin": wrapped, "length": len(seq), "gc_percent": gc,
                "tm_forward_footprint": None if tm_f is None else round(tm_f, 1),
                "tm_reverse_footprint": None if tm_r is None else round(tm_r, 1),
                "tm_difference": None if (tm_f is None or tm_r is None) else round(abs(tm_f - tm_r), 1),
                "suggested_annealing_from_c": None if low is None else round(low - 5.0, 1),
                "suggested_annealing_to_c": None if low is None else round(low, 1),
                "sequence": seq if len(seq) <= MAX_PRODUCT_SEQUENCE else "",
                "sequence_omitted": len(seq) > MAX_PRODUCT_SEQUENCE,
            })
    out.sort(key=lambda p: (p["length"], p["forward_3prime"]))
    for i, p in enumerate(out[:MAX_PRODUCTS], 1):
        p["id"] = f"P{i}"
    return out[:MAX_PRODUCTS]


def _why_no_product(primers: list[dict], sites: list[dict], cfg: dict, n: int) -> list[str]:
    out = []
    for p in primers:
        mine = [s for s in sites if s["primer"] == p["id"]]
        if not mine:
            out.append(f"{p['name']}: no exact 3' footprint of at least {cfg['min_anneal']} nt on either strand "
                       "(check the strand, the template and whether the primer belongs to this template)")
    if len(sites) >= 2 and not any(s["strand"] == "+" for s in sites):
        out.append("both primers bind the bottom strand only: a pair must face each other, so one of them has "
                   "to be given as the reverse complement")
    if len(sites) >= 2 and not any(s["strand"] == "-" for s in sites):
        out.append("both primers bind the top strand only: a pair must face each other, so one of them has to "
                   "be given as the reverse complement")
    if any(s["strand"] == "+" for s in sites) and any(s["strand"] == "-" for s in sites):
        out.append("the sites exist but do not face each other (the reverse site lies upstream of the forward "
                   "site)" + ("" if cfg["template_circular"] else "; if this template is a plasmid, switch "
                              "'template is circular' on so the pair can be tried across the origin"))
    return out


def analyse(template: str, primers: list[dict], cfg: dict) -> dict:
    sites = binding_sites(template, primers, cfg["min_anneal"], cfg["template_circular"])
    for p in primers:
        count = sum(1 for s in sites if s["primer"] == p["id"])
        if count > MAX_SITES:
            raise ToolError("resource", f"primer '{p['name']}' has more than {MAX_SITES} binding sites on this "
                                        "template: it is not specific enough to plan a PCR with", "primers")
    prods = products(template, primers, sites, cfg)
    per_primer = []
    for p in primers:
        mine = [s for s in sites if s["primer"] == p["id"]]
        best = max((s["footprint"] for s in mine), default=0)
        full_tm = _tm(p["sequence"], cfg)
        per_primer.append({"id": p["id"], "name": p["name"], "role": p["role"], "sequence": p["sequence"],
                           "length": p["length"], "sites": len(mine),
                           "longest_footprint": best, "tail": p["length"] - best if mine else p["length"],
                           "tail_seq": p["sequence"][:p["length"] - best] if mine and best else "",
                           "gc_percent": round(100.0 * sum(1 for c in p["sequence"] if c in "GC")
                                               / p["length"], 1),
                           "tm_full_c": None if full_tm is None else round(full_tm, 1)})
    # "intended" is only named when it is not a guess: the one product that uses the forward primer as the
    # forward side and the reverse primer as the reverse side. With several such products the pair is not
    # specific and naming one of them would be an invention, so the field stays null.
    designed = [p for p in prods if p["forward_site"] in {s["id"] for s in sites if s["primer"] == "forward"}
                and p["reverse_site"] in {s["id"] for s in sites if s["primer"] == "reverse"}]
    return {"template": {"length": len(template), "circular": cfg["template_circular"]},
            "primers": per_primer, "sites": sites, "n_sites": len(sites),
            "products": prods, "n_products": len(prods),
            "intended": designed[0]["id"] if len(designed) == 1 else None,
            "n_designed_products": len(designed),
            "conditions": {"min_anneal": cfg["min_anneal"], "max_product": cfg["max_product"],
                           "na_mm": cfg["na_mm"], "dnac1_nm": cfg["dnac1_nm"], "dnac2_nm": cfg["dnac2_nm"]},
            "clean": len(prods) == 1 and len(designed) == 1}


def advise(result: dict, cfg: dict) -> list[str]:
    """Plain-language advisories; every one of them is derived from a number in the result."""
    out = []
    prods = result["products"]
    if len(prods) > 1:
        lengths = ", ".join(f"{p['length']} bp" for p in prods)
        out.append(f"{len(prods)} amplicon mümkün ({lengths}): bu primer çifti bu şablonda tek bir bant "
                   "vermez, 3' ayak izlerini uzatın ya da başka bir bölge seçin")
    for p in result["primers"]:
        if p["sites"] > 1:
            out.append(f"{p['name']} {p['sites']} ayrı yere bağlanıyor: yanlış ürün riski var")
        if p["tail"] and p["sites"]:
            out.append(f"{p['name']} primerinin 5' ucundaki {p['tail']} nt kuyruk şablona oturmuyor ve ürünün "
                       "içine kopyalanıyor (kesim bölgesi / homoloji kolu ise beklenen budur)")
    for p in prods:
        if p["tm_difference"] is not None and p["tm_difference"] > 5.0:
            out.append(f"{p['id']}: iki ayak izinin Tm farkı {p['tm_difference']} °C (> 5 °C): düşük Tm'li "
                       "primer baskın olur, eşitlemek için uzunlukları ayarlayın")
        if p["wraps_origin"]:
            out.append(f"{p['id']} ürünü dairesel şablonun başlangıç noktasının üzerinden geçiyor: doğrusal bir "
                       "dizide bu ürün çıkmaz")
    if prods and result["intended"] is None:
        out.append("hangi ürünün amaçlanan ürün olduğu belirlenemedi: ileri primer ileri yönde, geri primer "
                   "geri yönde olacak şekilde tek bir ürün çıkmıyor (bir primer kendi kendine ürün veriyor "
                   "ya da birden çok eşleşme var)")
    if not prods:
        out.extend(_why_no_product([{"id": p["id"], "name": p["name"]} for p in result["primers"]],
                                   result["sites"], cfg, result["template"]["length"]))
    return out


class PcrTool(NativeTool):
    method = ("In-silico PCR: 3'-anchored exact footprint search on both strands (5' tails allowed), amplicon "
              "assembly from the primers as typed, nearest-neighbour footprint Tm (Allawi & SantaLucia 1997) "
              "- independent implementation, standard library only")
    references = [
        "Saiki RK et al. (1988) Primer-directed enzymatic amplification of DNA with a thermostable DNA "
        "polymerase. Science 239(4839):487-491.",
        "Allawi HT, SantaLucia J Jr (1997) Thermodynamics and NMR of internal G.T mismatches in DNA. "
        "Biochemistry 36(34):10581-10594. (Unified nearest-neighbour parameters used for the footprint Tm.)",
        "Pereira F et al. (2025) pydna: a free, open-source Python package for planning and simulating "
        "bioinformatics-aided molecular cloning. (Runtime and test-time oracle for Anneal/pcr; no code "
        "included.)",
    ]
    validation = {"oracle": "pydna Anneal/pcr (runtime when installed; tests/test_native_pcr.py at release time)",
                  "golden": "references/golden/native/pcr_pydna.json",
                  "test": "tests/test_native_pcr.py"}
    spec = ToolSpec(
        id="native.pcr", name="pcr", version="1.0.0", suite="LocalBench native",
        purpose="Find where a primer pair really binds a template and build the amplicon, tails included",
        backend="python:localbench.native.pcr",
        params=[
            Param("template", "sequence", label="Template (FASTA or plain DNA)", required=True, level="parameter",
                  seq_type="nucleotide", formats=["fasta"]),
            Param("primers", "sequence", label="Primers (two FASTA records: forward, reverse)", required=True,
                  level="parameter", seq_type="nucleotide", formats=["fasta"],
                  help="5' tails (restriction site, homology arm, tag) are allowed and end up in the product"),
            Param("template_circular", "boolean", label="Template is circular (plasmid)", default=False,
                  level="standard", help="Also tries pairs across the origin"),
            Param("min_anneal", "integer", label="Shortest 3' footprint (nt)", default=DEFAULT_MIN_ANNEAL,
                  minimum=8, maximum=60,
                  level="standard", help="A site counts as priming from this many exactly matching 3' bases"),
            Param("max_product", "integer", label="Longest reported amplicon (bp)", default=20000, minimum=50,
                  maximum=MAX_TEMPLATE, level="additional"),
            Param("na_mm", "float", label="Na+ (mM)", default=50.0, minimum=1.0, maximum=1000.0,
                  level="additional", help="Footprint Tm conditions, as in native.primer"),
            Param("dnac1_nm", "float", label="Primer concentration (nM)", default=25.0, minimum=0.01,
                  maximum=1000000.0, level="advanced"),
            Param("dnac2_nm", "float", label="Template concentration (nM)", default=25.0, minimum=0.0,
                  maximum=1000000.0, level="advanced"),
        ],
        outputs=[{"name": "result.json", "format": "json",
                  "description": "binding sites, amplicons, footprint Tm values, advisories"},
                 {"name": "products.fasta", "format": "fasta", "description": "amplicon sequences"}],
        resources={"timeout_s": 120, "max_input_mb": 10, "cpu": "low"},
        groups=["nucleotide"],
        status={"binding": "exact 3' footprint only; mismatched priming is not predicted",
                "annealing_temperature": "not predicted: a starting range is suggested from the footprint Tm"},
    )

    def _parse(self, params: dict, inputs: dict) -> tuple[str, str, list[dict], dict, list[str]]:
        text = inputs.get("template")
        if not isinstance(text, str) or not text.strip():
            raise ToolError("invalid_input", "input 'template' (DNA) is required", "template")
        name, seq, warnings = parse_template(text)
        primers = parse_primers(inputs.get("primers"))
        cfg = parse_params(params)
        if cfg["min_anneal"] > min(p["length"] for p in primers):
            short = min(primers, key=lambda p: p["length"])
            raise ToolError("invalid_parameter", f"the shortest 3' footprint ({cfg['min_anneal']} nt) is longer "
                                                 f"than primer '{short['name']}' ({short['length']} nt)",
                            "min_anneal")
        return name, seq, primers, cfg, warnings

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        name, seq, primers, cfg, warnings = self._parse(params, inputs)
        if cfg["max_product"] > len(seq) and not cfg["template_circular"]:
            warnings.append(f"the amplicon limit ({cfg['max_product']:,} bp) is larger than the template "
                            f"({len(seq):,} bp); the template itself is the upper bound")
        return ({"template": f">{name}\n{seq}\n",
                 "primers": "".join(f">{p['name']}\n{p['sequence']}\n" for p in primers)}, warnings)

    def run(self, params: dict, inputs: dict) -> dict:
        name, seq, primers, cfg, warnings = self._parse(params, inputs)
        res = analyse(seq, primers, cfg)
        res["template"]["name"] = name
        res["advisories"] = advise(res, cfg)
        res["n_advisories"] = len(res["advisories"])
        if any(p["sequence_omitted"] for p in res["products"]):
            warnings.append(f"amplicon longer than {MAX_PRODUCT_SEQUENCE:,} bp: the sequence is not written into "
                            "result.json (lengths and sites are)")
        if res["n_products"] >= MAX_PRODUCTS:
            warnings.append(f"amplicon list truncated at {MAX_PRODUCTS}")
        warnings.append("primer-primer problems (hairpin, self-dimer, cross-dimer) are not checked here: "
                        "run native.primerqc on the same pair")
        res["warnings"] = warnings
        return res

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        lines = []
        for p in result.get("products", []):
            if not p.get("sequence"):
                continue
            body = "\n".join(p["sequence"][i: i + 70] for i in range(0, len(p["sequence"]), 70))
            lines.append(f">{p['id']} {result['template'].get('name', 'template')} {p['length']} bp "
                         f"{p['forward_primer']}+{p['reverse_primer']} "
                         f"({p['forward_3prime']}..{p['reverse_3prime']})\n{body}\n")
        return {"products.fasta": "".join(lines)} if lines else {}

    def evidence_results(self, result: dict) -> list:
        t = result["template"]
        subject = f"{t.get('name', 'template')} ({t['length']} bp, {'circular' if t['circular'] else 'linear'})"
        out = [{"name": "amplicons", "value": result["n_products"], "unit": "products", "subject": subject},
               {"name": "binding_sites", "value": result["n_sites"], "unit": "sites",
                "subject": " + ".join(p["name"] for p in result["primers"])}]
        best = next((p for p in result["products"] if p["id"] == result["intended"]), None)
        if best:
            out += [{"name": "amplicon_length", "value": best["length"], "unit": "bp",
                     "subject": f"{best['id']} ({best['forward_3prime']}..{best['reverse_3prime']})"},
                    {"name": "footprint_tm", "value": f"{best['tm_forward_footprint']}/"
                                                      f"{best['tm_reverse_footprint']}", "unit": "C",
                     "subject": f"{best['id']} forward/reverse footprint"}]
        return out

    def table(self, result: dict) -> tuple[list, list]:
        head = ["product", "length_bp", "forward_primer", "forward_3prime", "forward_footprint", "forward_tail",
                "reverse_primer", "reverse_3prime", "reverse_footprint", "reverse_tail", "tm_forward_c",
                "tm_reverse_c", "gc_percent", "wraps_origin"]
        rows = [[p["id"], p["length"], p["forward_primer"], p["forward_3prime"], p["forward_footprint"],
                 p["forward_tail"], p["reverse_primer"], p["reverse_3prime"], p["reverse_footprint"],
                 p["reverse_tail"], p["tm_forward_footprint"], p["tm_reverse_footprint"], p["gc_percent"],
                 "yes" if p["wraps_origin"] else "no"] for p in result["products"]]
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 48.0 + sum(len(v) for v in inputs.values()) * 6 / 2**20


TOOL = PcrTool()
