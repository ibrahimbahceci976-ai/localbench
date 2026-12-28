"""Multi-fragment assembly planning: Gibson/HiFi and Golden Gate (standard library only).

Where this sits
---------------
``native.ligation`` plans the classic one-vector-plus-one-insert restriction ligation and says, in so many
words, that Gibson and Golden Gate are a different wizard. This is that wizard. It takes two or more
fragments - typically the amplicons ``native.pcr`` just built, or a digested backbone - puts them in an
order, and reports the product together with the reasons the order might not be the only one.

Gibson / HiFi (homology assembly)
---------------------------------
Two fragments join when the **end of one is literally the start of the other**: the longest suffix of
fragment A that equals a prefix of fragment B, at least ``min_overlap`` bases long. That is the whole model.
The exonuclease chew-back, the polymerase fill-in and the ligase step of the real reaction all end at the
same molecule, so the product is built by writing each fragment once and sharing each overlap once:

    product = A + B[L_AB:] + C[L_BC:] ... and, when circular, the closing overlap is dropped from the end.

Golden Gate (Type IIS assembly)
-------------------------------
Each input is digested with one Type IIS enzyme using ``native.restriction``'s tables, which cut *outside*
their recognition site and therefore leave an overhang whose sequence the designer chooses. A part is a
fragment with **both** ends cut (the enzyme site itself leaves with the stuffer). Parts join exactly as in
``native.ligation``: same signed overhang, same top-strand span. One part per input molecule goes into the
product, which is the rule that makes a Golden Gate reaction one-pot.

What both report
----------------
* the fragment order with each fragment's orientation,
* every junction (overlap sequence and Tm for Gibson; overhang and the two enzyme ends for Golden Gate),
* the product: length, topology, sequence,
* **how many other assemblies are also possible** - a unique assembly is the point of the method, so a
  second one is reported rather than hidden,
* the specific risks each method has: repeated or identical overlaps, duplicate or palindromic overhangs,
  an enzyme site surviving into the product.

Deliberate limits (also listed as evidence limitations)
-------------------------------------------------------
* **Exact homology only.** A Gibson overlap must match base for base; real assembly tolerates a mismatch in
  a long arm, so this tool can refuse a junction that would work. It never invents one.
* **No reaction model.** No efficiency, molar ratio, incubation time, fragment-count penalty or
  transformation yield. "Possible" means the sequences fit, not that the plate will have colonies.
* **No ligase fidelity data.** Golden Gate overhang fidelity is reported structurally (identical,
  palindromic, one-base-apart overhangs are flagged) and *not* from the published T4 ligase fidelity
  matrices, which are not bundled. A four-base overhang set that passes these checks can still be a poor
  set at the bench.
* **Secondary structure is not modelled** for overlaps or overhangs, and methylation (Dam/Dcm) blocking a
  Type IIS site is not modelled either.
* At most %d fragments per job: this is a cloning planner, not a library assembler.

Validation: products are cross-checked at runtime against pydna's ``Assembly`` (Gibson) and
``restriction_ligation_assembly`` (Golden Gate) in ``crosscheck.assembly`` when pydna is installed, and in
``tests/test_native_assembly.py``. pydna is an oracle only; it is not imported by this module.
"""
from __future__ import annotations

from ..registry.schema import Param, ToolSpec
from . import ligation as lg
from . import primer as pm
from . import restriction as rx
from .base import NativeTool, ToolError

MAX_PARTS = 12
MIN_FRAGMENT = 20               # bp: shorter "fragments" are oligos, not assembly parts
MAX_FRAGMENT = 500_000
MAX_SEARCH_NODES = 200_000
MAX_ASSEMBLIES = 20
MAX_PRODUCT_SEQUENCE = 500_000
SHORT_OVERLAP_ADVISORY = 20     # bp: NEBuilder HiFi's own lower recommendation
GIBSON_GC_BAND = (40.0, 60.0)
TYPE_IIS = [n for n, e in sorted(rx.ENZYMES.items()) if e.get("type") == "IIS"]

__doc__ = __doc__ % MAX_PARTS


# --------------------------------------------------------------------------- input

def parse_fragments(text: str) -> list[dict]:
    """Two or more DNA records from a multi-FASTA (or a single bare sequence, which is never enough)."""
    raw = (text or "").lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        raise ToolError("invalid_input", "input 'fragments' (two or more DNA records) is required", "fragments")
    if not raw.startswith(">"):
        raise ToolError("invalid_input", "fragments must be given as FASTA records (a line starting with '>' "
                                         "per fragment), so every fragment has a name", "fragments")
    records, cur = [], None
    for line in raw.split("\n"):
        if line.startswith(">"):
            cur = {"name": line[1:].strip(), "parts": []}
            records.append(cur)
        elif cur is not None:
            cur["parts"].append("".join(line.split()))
    out = []
    for i, r in enumerate(records, 1):
        seq = "".join(r["parts"]).upper().replace("U", "T")
        name = r["name"] or f"fragment{i}"
        if not seq:
            raise ToolError("invalid_input", f"fragment '{name}' is empty", "fragments")
        bad = sorted(set(seq) - rx.ALPHABET)
        if bad:
            raise ToolError("invalid_input", f"fragment '{name}' contains invalid characters: {''.join(bad)}",
                            "fragments")
        if len(seq) < MIN_FRAGMENT:
            raise ToolError("invalid_input", f"fragment '{name}' is {len(seq)} bp; at least {MIN_FRAGMENT} are "
                                             "needed to plan an assembly", "fragments")
        if len(seq) > MAX_FRAGMENT:
            raise ToolError("resource", f"fragment '{name}' is longer than {MAX_FRAGMENT:,} bp", "fragments")
        out.append({"id": f"F{i}", "name": name, "sequence": seq, "length": len(seq)})
    if len(out) < 2:
        raise ToolError("invalid_input", "an assembly needs at least two fragments; one record was given",
                        "fragments")
    if len(out) > MAX_PARTS:
        raise ToolError("resource", f"{len(out)} fragments given; at most {MAX_PARTS} are planned", "fragments")
    return out


def _bool(params: dict, name: str, default: bool) -> bool:
    raw = params.get(name, default)
    if isinstance(raw, str):
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return bool(raw)


def _int(params: dict, name: str, default: int, lo: int, hi: int) -> int:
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
    method = str(params.get("method", "gibson") or "gibson").strip().lower()
    if method not in ("gibson", "goldengate"):
        raise ToolError("invalid_parameter", "method must be 'gibson' or 'goldengate'", "method")
    topology = str(params.get("product_topology", "circular") or "circular").strip().lower()
    if topology not in ("circular", "linear"):
        raise ToolError("invalid_parameter", "product_topology must be 'circular' or 'linear'",
                        "product_topology")
    enzyme = str(params.get("enzyme", "BsaI") or "BsaI").strip()
    if method == "goldengate":
        if enzyme not in rx.ENZYMES:
            raise ToolError("invalid_parameter", f"unknown enzyme '{enzyme}'; this build knows "
                                                 f"{', '.join(TYPE_IIS)} as Type IIS cutters", "enzyme")
        if rx.ENZYMES[enzyme].get("type") != "IIS":
            raise ToolError("invalid_parameter", f"{enzyme} is not a Type IIS enzyme: Golden Gate needs an "
                                                 f"enzyme that cuts outside its site ({', '.join(TYPE_IIS)})",
                            "enzyme")
    cond = pm.parse_conditions({k: params.get(k) for k in ("na_mm", "dnac1_nm", "dnac2_nm") if k in params})
    return {"method": method, "product_topology": topology, "enzyme": enzyme,
            "min_overlap": _int(params, "min_overlap", 15, 8, 200),
            "fragments_circular": _bool(params, "fragments_circular", False),
            "allow_flip": _bool(params, "allow_flip", True),
            "na_mm": cond["na_mm"], "dnac1_nm": cond["dnac1_nm"], "dnac2_nm": cond["dnac2_nm"]}


# --------------------------------------------------------------------------- Gibson

def overlap_length(a: str, b: str, min_overlap: int) -> int:
    """Longest L >= min_overlap with ``a[-L:] == b[:L]`` (exact, unambiguous bases only); 0 when there is none."""
    limit = min(len(a), len(b))
    for length in range(limit, min_overlap - 1, -1):
        tail = a[-length:]
        if tail == b[:length] and set(tail) <= rx.BASES:
            return length
    return 0


def gibson_nodes(frags: list[dict], allow_flip: bool) -> list[dict]:
    nodes = []
    for f in frags:
        nodes.append({"key": f["id"] + "+", "fragment": f["id"], "name": f["name"], "orientation": "+",
                      "sequence": f["sequence"], "length": f["length"]})
        if allow_flip:
            nodes.append({"key": f["id"] + "-", "fragment": f["id"], "name": f["name"], "orientation": "-",
                          "sequence": rx.revcomp(f["sequence"]), "length": f["length"]})
    return nodes


def _search(nodes: list[dict], edge, n_frag: int, circular: bool, starts) -> list[list[int]]:
    """Every order using each input fragment exactly once (DFS with an explicit node budget)."""
    by_frag: dict[str, list[int]] = {}
    for i, nd in enumerate(nodes):
        by_frag.setdefault(nd["fragment"], []).append(i)
    frag_ids = list(by_frag)
    out: list[list[int]] = []
    budget = [MAX_SEARCH_NODES]

    def walk(path: list[int], used: set[str]):
        if budget[0] <= 0:
            raise ToolError("resource", "too many fragment orders to search: reduce the number of fragments or "
                                        "raise the minimum overlap so fewer junctions are possible", "fragments")
        budget[0] -= 1
        if len(used) == n_frag:
            if not circular or edge(nodes[path[-1]], nodes[path[0]]):
                out.append(list(path))
            return
        if len(out) >= MAX_ASSEMBLIES:
            return
        last = nodes[path[-1]]
        for fid in frag_ids:
            if fid in used:
                continue
            for j in by_frag[fid]:
                if edge(last, nodes[j]):
                    path.append(j)
                    used.add(fid)
                    walk(path, used)
                    path.pop()
                    used.discard(fid)

    for s in starts:
        walk([s], {nodes[s]["fragment"]})
        if len(out) >= MAX_ASSEMBLIES:
            break
    return out


def gibson_product(nodes: list[dict], order: list[int], overlaps: list[int], circular: bool) -> str:
    seq = nodes[order[0]]["sequence"]
    for k in range(1, len(order)):
        seq += nodes[order[k]]["sequence"][overlaps[k - 1]:]
    if circular and overlaps:
        closing = overlaps[-1]
        if closing:
            seq = seq[:-closing]
    return seq


def plan_gibson(frags: list[dict], cfg: dict) -> dict:
    circular = cfg["product_topology"] == "circular"
    nodes = gibson_nodes(frags, cfg["allow_flip"])
    cache: dict[tuple[int, int], int] = {}

    def ov(a: dict, b: dict) -> int:
        key = (id(a), id(b))
        if key not in cache:
            cache[key] = 0 if a["fragment"] == b["fragment"] else overlap_length(a["sequence"], b["sequence"],
                                                                                cfg["min_overlap"])
        return cache[key]

    def edge(a: dict, b: dict) -> bool:
        return ov(a, b) > 0

    if circular:
        starts = [i for i, nd in enumerate(nodes) if nd["fragment"] == frags[0]["id"] and nd["orientation"] == "+"]
    else:
        starts = list(range(len(nodes)))
    orders = _search(nodes, edge, len(frags), circular, starts)
    assemblies, seen = [], set()
    for order in orders:
        pairs = list(zip(order, order[1:])) + ([(order[-1], order[0])] if circular else [])
        overlaps = [ov(nodes[a], nodes[b]) for a, b in pairs]
        seq = gibson_product(nodes, order, overlaps, circular)
        canon = min(seq, rx.revcomp(seq)) if not circular else seq
        if canon in seen:
            continue
        seen.add(canon)
        junctions = []
        for (a, b), L in zip(pairs, overlaps):
            arm = nodes[a]["sequence"][-L:]
            junctions.append({"upstream": nodes[a]["fragment"], "upstream_orientation": nodes[a]["orientation"],
                              "downstream": nodes[b]["fragment"],
                              "downstream_orientation": nodes[b]["orientation"],
                              "overlap": L, "overlap_seq": arm,
                              "gc_percent": round(100.0 * sum(1 for c in arm if c in "GC") / L, 1) if L else 0.0,
                              "tm_c": _overlap_tm(arm, cfg),
                              "copies_in_product": _count_occurrences(seq, arm, circular)})
        assemblies.append({"order": [{"fragment": nodes[i]["fragment"], "name": nodes[i]["name"],
                                      "orientation": nodes[i]["orientation"], "length": nodes[i]["length"]}
                                     for i in order],
                           "junctions": junctions, "length": len(seq),
                           "topology": "circular" if circular else "linear",
                           "sequence": seq if len(seq) <= MAX_PRODUCT_SEQUENCE else "",
                           "sequence_omitted": len(seq) > MAX_PRODUCT_SEQUENCE})
    # the fragment-end report explains a failure without making the user guess which arm is missing
    ends = []
    for f in frags:
        plus = next(nd for nd in nodes if nd["fragment"] == f["id"] and nd["orientation"] == "+")
        partners_out = sorted({nd["fragment"] for nd in nodes if nd["fragment"] != f["id"] and ov(plus, nd)})
        partners_in = sorted({nd["fragment"] for nd in nodes if nd["fragment"] != f["id"] and ov(nd, plus)})
        ends.append({"fragment": f["id"], "name": f["name"], "length": f["length"],
                     "downstream_partners": partners_out, "upstream_partners": partners_in})
    return {"assemblies": assemblies, "fragment_ends": ends}


def _count_occurrences(seq: str, sub: str, circular: bool) -> int:
    if not sub:
        return 0
    hay = seq + seq[:len(sub) - 1] if circular else seq
    n, start = 0, 0
    while True:
        i = hay.find(sub, start)
        if i < 0:
            break
        n += 1
        start = i + 1
    rc = rx.revcomp(sub)
    if rc != sub:
        start = 0
        while True:
            i = hay.find(rc, start)
            if i < 0:
                break
            n += 1
            start = i + 1
    return n


def _overlap_tm(arm: str, cfg: dict) -> float | None:
    if len(arm) < 2 or set(arm) - rx.BASES:
        return None
    try:
        return round(pm.tm_nn(arm, na_mm=cfg["na_mm"], dnac1_nm=cfg["dnac1_nm"],
                              dnac2_nm=cfg["dnac2_nm"])["tm_c"], 1)
    except ToolError:
        return None


# --------------------------------------------------------------------------- Golden Gate

def digest_parts(frags: list[dict], enzyme: str, circular: bool) -> tuple[list[dict], list[dict]]:
    """Digest every input and keep the fragments with both ends cut (the Golden Gate parts)."""
    parts, report = [], []
    for f in frags:
        recs, summary = lg.fragment_records(f["id"], f["sequence"], [enzyme], circular)
        usable = [r for r in recs if r["cut_ends"] == 2 and not lg.has_overlapping_cuts(r)]
        for r in usable:
            # ligation numbers fragments per molecule, so two inputs both produce an "F1"; the part id is
            # re-stamped with the input it came from, otherwise the junction report names the wrong piece
            r["id"] = f"{f['id']}.{r['index']}"
            r["source"] = f["id"]
            r["source_name"] = f["name"]
        parts += usable
        report.append({"fragment": f["id"], "name": f["name"], "length": f["length"],
                       "sites": summary["n_cuts"], "pieces": summary["n_fragments"],
                       "parts": [r["id"] for r in usable],
                       "part_lengths": [r["length"] for r in usable],
                       "usable": bool(usable),
                       "reason": "" if usable else (
                           f"{enzyme} does not cut this molecule" if summary["n_cuts"] == 0 else
                           f"{enzyme} cuts once on a linear molecule, which leaves no piece with two cut ends")})
    return parts, report


def plan_goldengate(frags: list[dict], cfg: dict) -> dict:
    circular = cfg["product_topology"] == "circular"
    parts, report = digest_parts(frags, cfg["enzyme"], cfg["fragments_circular"])
    nodes = []
    for p in parts:
        nodes.append(dict(p, key=p["id"] + "+", fragment=p["source"], name=p["source_name"]))
        if cfg["allow_flip"]:
            fl = lg.flip(p)
            nodes.append(dict(fl, key=p["id"] + "-", fragment=p["source"], name=p["source_name"],
                              source=p["source"], source_name=p["source_name"]))

    def edge(a: dict, b: dict) -> bool:
        return lg.compatible(a["right"], b["left"], allow_blunt=False)["ok"]

    if circular:
        starts = [i for i, nd in enumerate(nodes) if nd["fragment"] == frags[0]["id"] and nd["orientation"] == "+"]
    else:
        starts = list(range(len(nodes)))
    orders = _search(nodes, edge, len(frags), circular, starts) if nodes else []
    assemblies, seen = [], set()
    for order in orders:
        pairs = list(zip(order, order[1:])) + ([(order[-1], order[0])] if circular else [])
        seq = "".join(nodes[i]["sequence"] for i in order)
        canon = min(seq, rx.revcomp(seq)) if not circular else seq
        if canon in seen:
            continue
        seen.add(canon)
        junctions = []
        for a, b in pairs:
            j = lg.junction(nodes[a], nodes[b], [cfg["enzyme"]], allow_blunt=False)
            j["upstream"], j["downstream"] = nodes[a]["source"], nodes[b]["source"]
            j["upstream_part"], j["downstream_part"] = nodes[a]["id"], nodes[b]["id"]
            j["upstream_orientation"] = nodes[a]["orientation"]
            j["downstream_orientation"] = nodes[b]["orientation"]
            junctions.append(j)
        remaining = rx.find_sites(seq, cfg["enzyme"], circular=circular)
        assemblies.append({"order": [{"fragment": nodes[i]["source"], "name": nodes[i]["source_name"],
                                      "part": nodes[i]["id"], "orientation": nodes[i]["orientation"],
                                      "length": nodes[i]["length"]} for i in order],
                           "junctions": junctions, "length": len(seq),
                           "topology": "circular" if circular else "linear",
                           "remaining_sites": len(remaining),
                           "sequence": seq if len(seq) <= MAX_PRODUCT_SEQUENCE else "",
                           "sequence_omitted": len(seq) > MAX_PRODUCT_SEQUENCE})
    return {"assemblies": assemblies, "digest": report,
            "parts": [{"id": p["id"], "source": p["source"], "name": p["source_name"], "length": p["length"],
                       "left_overhang": p["left"]["overhang_seq"], "right_overhang": p["right"]["overhang_seq"],
                       "left_end": p["left"]["end"], "right_end": p["right"]["end"]} for p in parts]}


# --------------------------------------------------------------------------- shared

def analyse(frags: list[dict], cfg: dict) -> dict:
    plan = plan_gibson(frags, cfg) if cfg["method"] == "gibson" else plan_goldengate(frags, cfg)
    asm = plan["assemblies"]
    res = {"method": cfg["method"], "topology": cfg["product_topology"],
           "fragments": [{"id": f["id"], "name": f["name"], "length": f["length"]} for f in frags],
           "n_fragments": len(frags),
           "assemblies": asm, "n_assemblies": len(asm),
           "product": asm[0] if asm else None,
           "unique": len(asm) == 1,
           "conditions": {k: cfg[k] for k in ("min_overlap", "enzyme", "fragments_circular", "allow_flip",
                                              "na_mm", "dnac1_nm", "dnac2_nm")},
           "truncated": len(asm) >= MAX_ASSEMBLIES}
    if cfg["method"] == "gibson":
        res["fragment_ends"] = plan["fragment_ends"]
        res["conditions"].pop("enzyme")
    else:
        res["digest"] = plan["digest"]
        res["parts"] = plan["parts"]
        res["conditions"].pop("min_overlap")
    res["risks"] = risks(res, cfg)
    res["advisories"] = advise(res, cfg)
    res["n_advisories"] = len(res["advisories"])
    res["clean"] = bool(asm) and not res["risks"]
    return res


def risks(res: dict, cfg: dict) -> list[dict]:
    """Machine-readable risk records; ``advise`` turns these into sentences."""
    out: list[dict] = []
    p = res["product"]
    if not p:
        return out
    if res["n_assemblies"] > 1:
        out.append({"kind": "not_unique", "severity": "high", "detail": res["n_assemblies"]})
    if cfg["method"] == "gibson":
        for j in p["junctions"]:
            if j["overlap"] < SHORT_OVERLAP_ADVISORY:
                out.append({"kind": "short_overlap", "severity": "medium",
                            "junction": f"{j['upstream']}->{j['downstream']}", "detail": j["overlap"]})
            if j["copies_in_product"] > 1:
                out.append({"kind": "repeated_overlap", "severity": "high",
                            "junction": f"{j['upstream']}->{j['downstream']}", "detail": j["copies_in_product"]})
            if not GIBSON_GC_BAND[0] <= j["gc_percent"] <= GIBSON_GC_BAND[1]:
                out.append({"kind": "overlap_gc", "severity": "low",
                            "junction": f"{j['upstream']}->{j['downstream']}", "detail": j["gc_percent"]})
        arms = [j["overlap_seq"] for j in p["junctions"]]
        dupes = sorted({a for a in arms if arms.count(a) > 1})
        for a in dupes:
            out.append({"kind": "identical_overlaps", "severity": "high", "detail": a})
    else:
        ohs = [j["overhang_seq"] for j in p["junctions"]]
        for a in sorted({o for o in ohs if ohs.count(o) > 1}):
            out.append({"kind": "duplicate_overhang", "severity": "high", "detail": a})
        for o in sorted(set(ohs)):
            if o and rx.revcomp(o) == o:
                out.append({"kind": "palindromic_overhang", "severity": "medium", "detail": o})
        uniq = sorted(set(ohs))
        for i, a in enumerate(uniq):
            for b in uniq[i + 1:]:
                if len(a) == len(b) and sum(1 for x, y in zip(a, b) if x != y) == 1:
                    out.append({"kind": "near_overhangs", "severity": "low", "detail": f"{a}/{b}"})
        if p.get("remaining_sites"):
            out.append({"kind": "site_survives", "severity": "high", "detail": p["remaining_sites"]})
    return out


_RISK_TR = {
    "not_unique": lambda d: f"{d} ayrı kurgu mümkün: bu parçalar tek bir ürün vermiyor, sıra garanti değil",
    "short_overlap": lambda d: f"{d} bp homoloji kolu kısa (önerilen en az {SHORT_OVERLAP_ADVISORY} bp)",
    "repeated_overlap": lambda d: f"homoloji kolu üründe {d} kez geçiyor: yanlış birleşme riski",
    "overlap_gc": lambda d: f"homoloji kolunun GC oranı %{d} ({GIBSON_GC_BAND[0]:.0f}-{GIBSON_GC_BAND[1]:.0f} "
                            "bandının dışında)",
    "identical_overlaps": lambda d: f"iki birleşme noktası aynı homoloji kolunu ({d}) kullanıyor: parçalar yer "
                                    "değiştirebilir",
    "duplicate_overhang": lambda d: f"aynı çıkıntı ({d}) birden çok birleşme noktasında: parçalar yer "
                                    "değiştirebilir",
    "palindromic_overhang": lambda d: f"{d} çıkıntısı kendi tersine tümleyeni: parça ters yönde de bağlanabilir",
    "near_overhangs": lambda d: f"{d} çıkıntıları tek bazla ayrılıyor: ligaz bunları karıştırabilir (yayımlanmış "
                                "fidelity tabloları bu pakette yok, bu yalnızca yapısal bir uyarı)",
    "site_survives": lambda d: f"üründe {d} adet enzim tanıma bölgesi kalıyor: tek kapta kesim sürer, parçayı "
                               "evcilleştirin (domestication)",
}


def advise(res: dict, cfg: dict) -> list[str]:
    out = []
    for r in res["risks"]:
        text = _RISK_TR[r["kind"]](r["detail"])
        out.append(f"{r['junction']}: {text}" if r.get("junction") else text)
    if not res["assemblies"]:
        out.extend(_why_no_assembly(res, cfg))
    if res["truncated"]:
        out.append(f"kurgu listesi {MAX_ASSEMBLIES} adette kesildi: daha fazlası da mümkün olabilir")
    return out


def _why_no_assembly(res: dict, cfg: dict) -> list[str]:
    out = []
    if cfg["method"] == "gibson":
        orphan = [e for e in res.get("fragment_ends", []) if not e["downstream_partners"]
                  and not e["upstream_partners"]]
        for e in orphan:
            out.append(f"{e['name']}: hiçbir parçayla en az {cfg['min_overlap']} bp ortak uç paylaşmıyor "
                       "(homoloji kollarını primer kuyruğu olarak eklediğinizden emin olun)")
        if not orphan:
            out.append(f"her parçanın eşi var ama hepsini bir kez kullanan bir sıra kurulamadı: "
                       f"{'dairesel' if cfg['product_topology'] == 'circular' else 'doğrusal'} ürün için "
                       "gereken kol eksik ya da bir kol iki yere birden oturuyor")
    else:
        bad = [d for d in res.get("digest", []) if not d["usable"]]
        for d in bad:
            out.append(f"{d['name']}: {d['reason']}")
        if not bad:
            out.append(f"parçalar {cfg['enzyme']} ile kesiliyor ama çıkıntılar bir halka kurmuyor: "
                       "çıkıntıları (4 nt) karşılıklı eşleşecek şekilde tasarlayın")
    if not cfg["fragments_circular"]:
        out.append("girdiler doğrusal kabul edildi; plazmit veriyorsanız 'parçalar dairesel' seçeneğini açın")
    return out


class AssemblyTool(NativeTool):
    method = ("Multi-fragment assembly planning: exact terminal-homology ordering (Gibson/HiFi) or Type IIS "
              "overhang ordering on localbench.native.restriction fragments (Golden Gate), exhaustive order search "
              "with an explicit budget - independent implementation, standard library only")
    references = [
        "Gibson DG et al. (2009) Enzymatic assembly of DNA molecules up to several hundred kilobases. "
        "Nature Methods 6(5):343-345.",
        "Engler C, Kandzia R, Marillonnet S (2008) A one pot, one step, precision cloning method with high "
        "throughput capability. PLoS ONE 3(11):e3647.",
        "Weber E et al. (2011) A modular cloning system for standardized assembly of multigene constructs. "
        "PLoS ONE 6(2):e16765.",
        "Potapov V et al. (2018) Comprehensive profiling of four base overhang ligation fidelity by T4 DNA "
        "ligase and application to DNA assembly. ACS Synthetic Biology 7(11):2665-2674. (Cited for the "
        "fidelity question; the published matrices are NOT bundled and are not used here.)",
        "Pereira F et al. (2025) pydna: a free, open-source Python package for planning and simulating "
        "bioinformatics-aided molecular cloning. (Runtime and test-time oracle; no code included.)",
    ]
    validation = {"oracle": "pydna Assembly (Gibson) and restriction_ligation_assembly (Golden Gate), at "
                            "runtime when installed",
                  "golden": "references/golden/native/assembly_pydna.json",
                  "test": "tests/test_native_assembly.py"}
    spec = ToolSpec(
        id="native.assembly", name="assembly", version="1.0.0", suite="LocalBench native",
        purpose="Order two or more fragments into a Gibson/HiFi or Golden Gate product and report every "
                "assembly that is possible, not just the intended one",
        backend="python:localbench.native.assembly",
        params=[
            Param("fragments", "sequence", label="Fragments (multi-FASTA, 2-%d records)" % MAX_PARTS,
                  required=True, level="parameter", seq_type="nucleotide", formats=["fasta"],
                  help="For Gibson these are the amplicons with their homology arms; for Golden Gate the "
                       "plasmids or parts carrying the Type IIS sites"),
            Param("method", "choice", label="Method", default="gibson", level="parameter",
                  choices=[["gibson", "Gibson / HiFi (terminal homology)"],
                           ["goldengate", "Golden Gate (Type IIS overhangs)"]]),
            Param("product_topology", "choice", label="Product", default="circular", level="standard",
                  choices=[["circular", "Circular (plasmid)"], ["linear", "Linear"]]),
            Param("min_overlap", "integer", label="Shortest homology arm (bp)", default=15, minimum=8,
                  maximum=200, level="standard", condition="method == gibson", depends_on=["method"],
                  help="Gibson only; arms shorter than %d bp are reported as a risk" % SHORT_OVERLAP_ADVISORY),
            Param("enzyme", "choice", label="Type IIS enzyme", default="BsaI", level="standard",
                  condition="method == goldengate", depends_on=["method"],
                  choices=[[n, f"{n} ({rx.ENZYMES[n]['site']})"] for n in TYPE_IIS]),
            Param("fragments_circular", "boolean", label="Fragments are circular (plasmids)", default=False,
                  level="standard", help="Sites and pieces wrap across the origin"),
            Param("allow_flip", "boolean", label="Try fragments in both orientations", default=True,
                  level="additional", help="Switch off when every fragment's orientation is fixed by design"),
            Param("na_mm", "float", label="Na+ (mM)", default=50.0, minimum=1.0, maximum=1000.0,
                  level="advanced", help="Conditions for the homology-arm Tm (Gibson)"),
        ],
        outputs=[{"name": "result.json", "format": "json",
                  "description": "fragment order, junctions, product, risks"},
                 {"name": "assembly.fasta", "format": "fasta", "description": "product sequence(s)"},
                 {"name": "junctions.txt", "format": "text", "description": "junction report"}],
        resources={"timeout_s": 180, "max_input_mb": 20, "cpu": "low"},
        groups=["nucleotide"],
        status={"homology": "exact terminal match only; mismatched arms are not accepted",
                "fidelity": "structural checks only; published T4 ligase fidelity matrices are not bundled",
                "efficiency": "not modelled: 'possible' means the sequences fit"},
    )

    def _parse(self, params: dict, inputs: dict) -> tuple[list[dict], dict]:
        text = inputs.get("fragments")
        if not isinstance(text, str) or not text.strip():
            raise ToolError("invalid_input", "input 'fragments' (two or more DNA records) is required",
                            "fragments")
        return parse_fragments(text), parse_params(params)

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        frags, cfg = self._parse(params, inputs)
        warnings = []
        if cfg["method"] == "gibson":
            short = [f["name"] for f in frags if f["length"] < 2 * cfg["min_overlap"]]
            if short:
                warnings.append(f"shorter than two homology arms: {', '.join(short)}; a fragment this short "
                                "can overlap itself at both ends")
        amb = [f["name"] for f in frags if set(f["sequence"]) - rx.BASES]
        if amb:
            warnings.append(f"ambiguous base(s) in {', '.join(amb)}: an overlap or an overhang containing one "
                            "is never accepted, so a junction may be missing")
        return ({"fragments": "".join(f">{f['name']}\n{f['sequence']}\n" for f in frags)}, warnings)

    def run(self, params: dict, inputs: dict) -> dict:
        frags, cfg = self._parse(params, inputs)
        _, warnings = self.prepare(params, inputs)
        res = analyse(frags, cfg)
        if res["product"] and res["product"]["sequence_omitted"]:
            warnings.append(f"product longer than {MAX_PRODUCT_SEQUENCE:,} bp: the sequence is not written into "
                            "result.json (lengths and junctions are)")
        if cfg["method"] == "goldengate":
            warnings.append("overhang fidelity is checked structurally only: identical, palindromic and "
                            "one-base-apart overhangs are flagged, published T4 ligase fidelity data is not "
                            "bundled")
        res["warnings"] = warnings
        return res

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        out = {}
        lines = []
        for i, a in enumerate(result.get("assemblies", []), 1):
            if not a.get("sequence"):
                continue
            body = "\n".join(a["sequence"][k: k + 70] for k in range(0, len(a["sequence"]), 70))
            order = "+".join(f"{o['name']}({o['orientation']})" for o in a["order"])
            lines.append(f">A{i} {result['method']} {a['length']} bp {a['topology']} {order}\n{body}\n")
        if lines:
            out["assembly.fasta"] = "".join(lines)
        p = result.get("product")
        if p:
            rep = [f"{result['method']} - {p['length']} bp {p['topology']}",
                   "order: " + " -> ".join(f"{o['name']} ({o['orientation']})" for o in p["order"]), ""]
            for j in p["junctions"]:
                if result["method"] == "gibson":
                    rep.append(f"{j['upstream']} -> {j['downstream']}: {j['overlap']} bp homology "
                               f"{j['overlap_seq']} (GC {j['gc_percent']}%, Tm {j['tm_c']} C, "
                               f"{j['copies_in_product']}x in product)")
                else:
                    rep.append(f"{j['upstream']} -> {j['downstream']}: overhang {j['overhang_seq']} "
                               f"({j['end']}), {j['upstream_enzyme']}/{j['downstream_enzyme']}")
            rep.append("")
            rep += [f"risk: {a}" for a in result.get("advisories", [])] or ["no risk flagged"]
            out["junctions.txt"] = "\n".join(rep) + "\n"
        return out

    def evidence_results(self, result: dict) -> list:
        subject = " + ".join(f"{f['name']} ({f['length']} bp)" for f in result["fragments"])
        out = [{"name": "assemblies", "value": result["n_assemblies"], "unit": "possible orders",
                "subject": subject}]
        p = result["product"]
        if p:
            out += [{"name": "product_length", "value": p["length"], "unit": "bp",
                     "subject": f"{result['method']} {p['topology']} product"},
                    {"name": "junctions", "value": len(p["junctions"]), "unit": None,
                     "subject": ", ".join(j.get("overlap_seq") or j.get("overhang_seq") or ""
                                          for j in p["junctions"])},
                    {"name": "risks", "value": len(result["risks"]), "unit": "flagged",
                     "subject": ", ".join(sorted({r["kind"] for r in result["risks"]})) or "none"}]
        return out

    def table(self, result: dict) -> tuple[list, list]:
        head = ["assembly", "length_bp", "topology", "order", "junction", "upstream", "downstream",
                "overlap_or_overhang", "gc_percent", "tm_c", "copies_in_product"]
        rows = []
        for i, a in enumerate(result.get("assemblies", []), 1):
            order = " -> ".join(f"{o['name']}({o['orientation']})" for o in a["order"])
            for k, j in enumerate(a["junctions"], 1):
                rows.append([f"A{i}", a["length"], a["topology"], order, k, j["upstream"], j["downstream"],
                             j.get("overlap_seq") or j.get("overhang_seq") or "",
                             j.get("gc_percent", ""), j.get("tm_c", ""), j.get("copies_in_product", "")])
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 64.0 + sum(len(v) for v in inputs.values()) * 10 / 2**20


TOOL = AssemblyTool()
