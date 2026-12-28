"""Site-directed mutagenesis primer design (QuikChange-style), standard library only.

What this tool does
-------------------
Given a double-stranded plasmid or insert template and one edit - a substitution, an insertion or a deletion -
it builds the mutant sequence and designs the complementary primer pair that whole-plasmid PCR needs to make
it, then reports every number a reviewer would ask for: flank lengths, GC content, nearest-neighbour melting
temperature, the vendor melting temperature the published >=78 degC rule is actually defined on, the exact
mismatch positions, and the protein consequence when a reading frame is given.

Two published primer layouts are supported:

* ``complementary`` - the classic QuikChange layout (Papworth, Bauer & Braman 1996; Agilent QuikChange manual):
  both primers are the exact reverse complement of each other and carry the mutation in the middle, with
  >=10-15 correct bases on each side. Simple and well documented, but the two primers are perfectly
  complementary, so they also anneal to each other (primer dimer) instead of to the template.
* ``partial_overlap`` - the overlapping-extension layout of Liu & Naismith (2008) and Zheng, Baumann & Reymond
  (2004): the two primers share the mutated region but each carries a unique 3' extension, which removes the
  fully complementary dimer and raises the yield of long or GC-rich products. Chosen by default for inserted
  or deleted stretches, where the complementary layout performs worst.

Melting temperature: two scales, reported side by side
------------------------------------------------------
This is the one place where a single "Tm" number would be misleading, so both are reported:

* ``tm_nn_c`` - the nearest-neighbour Tm of the *annealed* primer (its mismatched bases excluded from the
  stack sum, see below). Same model, table and salt correction as ``native.primer``; cross-checked against
  Biopython ``MeltingTemp.Tm_NN`` on every run.
* ``tm_vendor_c`` - the QuikChange manual formula ``81.5 + 0.41*(%GC) - 675/N - %mismatch``. This is a 1979-era
  empirical fit (Howley et al.), not a thermodynamic calculation; it is reported *only* because the widely
  quoted ">= 78 degC mutagenic primer" rule is defined on it. On a 40-mer it typically reads 5-10 degC above
  the nearest-neighbour value, so a primer that passes the vendor rule usually has an NN Tm near 68-72 degC.
  ``min_tm_vendor_c`` therefore gates on the vendor scale; thermodynamic reasoning should use ``tm_nn_c``.

For a substitution the mismatched bases cannot stack with the template, so ``tm_nn_c`` is computed from the
two correctly paired flanks only (the longer flank's stack sum plus both initiation terms is a conservative
reading of the annealed primer); the mismatch itself is reported separately as ``mismatch_count``. For
insertions and deletions the primer has no mismatch at all - the new bases simply loop out of the template
duplex - so ``tm_nn_c`` is the flanks' Tm and the vendor formula drops the mismatch term, exactly as the
manual prescribes.

What is NOT modelled
--------------------
No hairpin, self-dimer or cross-dimer screening (feed the designed primers to ``native.primerqc`` for that),
no amplification simulation, no methylation/DpnI modelling, no secondary site search on the template, no
codon-usage optimisation of the inserted bases, no mismatch nearest-neighbour parameters (Allawi & SantaLucia's
mismatch tables are not implemented; the mismatch is excluded, not scored). Every threshold is a published
guideline, not a guarantee; the only hard failures are geometric (the edit must fit inside the template with
the requested flanks).

Validation: the mutant sequence is verified by applying the inverse edit and requiring the template back
byte-for-byte; the designed primers are required to occur exactly once in the mutant and the reverse primer to
be the exact reverse complement of its window. At runtime every reported Tm is checked against Biopython
``MeltingTemp.Tm_NN`` and every reported amino acid against ``Bio.Seq.translate``; see
``engine/localbench/crosscheck.py`` and ``tests/test_native_mutagenesis.py``. Biopython is an oracle only and is
never imported here.
"""
from __future__ import annotations

from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError
from .orf import CODON_TABLE
from .primer import gc_percent, revcomp, tm_nn
from .restriction import parse_sequence

BASES = frozenset("ACGT")
MIN_TEMPLATE = 30                 # a template shorter than this cannot carry two flanks around an edit
MAX_TEMPLATE = 200_000
MAX_EDIT_NT = 60                  # longer insertions/deletions need a two-stage protocol, not one primer pair
PRIMER_MIN_LEN = 20
PRIMER_MAX_LEN = 80
MIN_FLANK_FLOOR = 6               # absolute floor; the published guideline is 10-15 nt
MIN_EXT_NT = 6                    # shortest unique 3' extension in the partial-overlap layout
CONTEXT_NT = 30                   # template/mutant context reported around the edit
ALT_COUNT = 3                     # alternative designs reported next to the chosen one

EDIT_TYPES = ("substitution", "insertion", "deletion")
METHODS = {
    "auto": "edite göre seç (nokta mutasyonunda complementary, ekleme/silmede partial_overlap)",
    "complementary": "klasik QuikChange: iki primer birbirinin tam tümleyeni",
    "partial_overlap": "Liu & Naismith 2008: ortak bölge + her primerde özgün 3' uzantısı",
}
GC_BAND = (40.0, 60.0)
FLANK_GUIDELINE = 10              # Agilent: at least 10-15 correct bases on each side of the mutation
LONG_EDIT_FLANK = 15              # and at least 15 for insertions/deletions


# --------------------------------------------------------------------------- parameters
def _int_param(params: dict, name: str, default, lo: int, hi: int) -> int:
    raw = params.get(name, default)
    if isinstance(raw, bool) or raw is None or (isinstance(raw, str) and not raw.strip()):
        raise ToolError("invalid_parameter", f"{name} bir tam sayı olmalı", name)
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise ToolError("invalid_parameter", f"{name} bir tam sayı olmalı", name) from None
    if abs(v - round(v)) > 1e-9:
        raise ToolError("invalid_parameter", f"{name} tam sayı olmalı", name)
    v = int(round(v))
    if v < lo or v > hi:
        raise ToolError("invalid_parameter", f"{name} {lo} ile {hi} arasında olmalı", name)
    return v


def _float_param(params: dict, name: str, default: float, lo: float, hi: float) -> float:
    raw = params.get(name, default)
    if isinstance(raw, bool) or raw is None or (isinstance(raw, str) and not raw.strip()):
        raise ToolError("invalid_parameter", f"{name} bir sayı olmalı", name)
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise ToolError("invalid_parameter", f"{name} bir sayı olmalı", name) from None
    if not (v == v) or v in (float("inf"), float("-inf")):
        raise ToolError("invalid_parameter", f"{name} sonlu bir sayı olmalı", name)
    if v < lo or v > hi:
        raise ToolError("invalid_parameter", f"{name} {lo:g} ile {hi:g} arasında olmalı", name)
    return v


def _bases_param(params: dict, name: str, maximum: int) -> str:
    raw = params.get(name, "")
    if raw is None or isinstance(raw, bool):
        raise ToolError("invalid_parameter", f"{name} bir DNA dizisi olmalı", name)
    seq = "".join(str(raw).split()).upper()
    if not seq:
        return ""
    bad = sorted(set(seq) - BASES)
    if bad:
        raise ToolError("invalid_parameter",
                        f"{name} yalnız A, C, G, T içerebilir; geçersiz: {''.join(bad)}", name)
    if len(seq) > maximum:
        raise ToolError("invalid_parameter",
                        f"{name} en çok {maximum} nt olabilir; {len(seq)} nt verildi "
                        "(daha uzun ekleme/silme iki aşamalı protokol ister)", name)
    return seq


def parse_params(params: dict) -> dict:
    """Validate every design parameter. Errors name the offending parameter in ``field``."""
    params = params or {}
    edit_type = str(params.get("edit_type", "substitution") or "substitution").strip().lower()
    if edit_type not in EDIT_TYPES:
        raise ToolError("invalid_parameter",
                        f"edit_type '{edit_type}' tanınmıyor; seçenekler: {', '.join(EDIT_TYPES)}", "edit_type")
    method = str(params.get("method", "auto") or "auto").strip().lower()
    if method not in METHODS:
        raise ToolError("invalid_parameter",
                        f"method '{method}' tanınmıyor; seçenekler: {', '.join(sorted(METHODS))}", "method")

    cfg = {
        "edit_type": edit_type,
        "method": method,
        "position": _int_param(params, "position", 1, 0, MAX_TEMPLATE),
        "new_bases": _bases_param(params, "new_bases", MAX_EDIT_NT),
        "delete_len": _int_param(params, "delete_len", 1, 1, MAX_EDIT_NT),
        "min_flank_nt": _int_param(params, "min_flank_nt", 12, MIN_FLANK_FLOOR, 40),
        "max_primer_len": _int_param(params, "max_primer_len", 45, PRIMER_MIN_LEN, PRIMER_MAX_LEN),
        "min_tm_vendor_c": _float_param(params, "min_tm_vendor_c", 78.0, 40.0, 120.0),
        "cds_start": _int_param(params, "cds_start", 0, 0, MAX_TEMPLATE),
        "na_mm": _float_param(params, "na_mm", 50.0, 1.0, 1000.0),
        "dnac1_nm": _float_param(params, "dnac1_nm", 250.0, 0.01, 1_000_000.0),
        "dnac2_nm": _float_param(params, "dnac2_nm", 250.0, 0.0, 1_000_000.0),
    }
    if cfg["dnac1_nm"] - cfg["dnac2_nm"] / 2.0 <= 0:
        raise ToolError("invalid_parameter",
                        "dnac1_nm, dnac2_nm / 2 değerinden büyük olmalı (iplik derişimi pozitif olsun)",
                        "dnac2_nm")
    if edit_type in ("substitution", "insertion") and not cfg["new_bases"]:
        raise ToolError("invalid_parameter",
                        f"{edit_type} için new_bases gerekli (yerine konacak ya da eklenecek bazlar)", "new_bases")
    if edit_type == "deletion" and cfg["new_bases"]:
        raise ToolError("invalid_parameter", "deletion için new_bases verilmez; delete_len kullanın", "new_bases")
    if 2 * cfg["min_flank_nt"] + 1 > cfg["max_primer_len"]:
        raise ToolError("invalid_parameter",
                        f"min_flank_nt {cfg['min_flank_nt']} nt iki yanda max_primer_len "
                        f"{cfg['max_primer_len']} nt'ye sığmaz", "max_primer_len")
    return cfg


def parse_template(text: str) -> tuple[str, str]:
    """FASTA (first record) or bare DNA, strict ACGT. Ambiguous bases have no nearest-neighbour Tm."""
    if not isinstance(text, str) or not text.strip():
        raise ToolError("invalid_input", "'sequence' girdisi (kalıp DNA) gerekli", "sequence")
    name, seq, _ = parse_sequence(text)
    bad = sorted(set(seq) - BASES)
    if bad:
        raise ToolError("invalid_input",
                        f"kalıp '{name}' A, C, G, T dışında baz içeriyor: {''.join(bad)}; "
                        "belirsiz bazların yakın-komşu Tm'si tanımsızdır", "sequence")
    if len(seq) < MIN_TEMPLATE:
        raise ToolError("invalid_input",
                        f"kalıp {len(seq)} nt; mutagenez primeri için en az {MIN_TEMPLATE} nt gerekir", "sequence")
    if len(seq) > MAX_TEMPLATE:
        raise ToolError("resource", f"kalıp {len(seq):,} nt; sınır {MAX_TEMPLATE:,} nt", "sequence")
    return name, seq


def short_name(name: str, limit: int = 24) -> str:
    """A primer-name-sized tag from a FASTA header: first token, no whitespace, trimmed.

    ``parse_sequence`` keeps the whole description line, which is right for the record but unusable as part
    of an oligo name on an order form."""
    tag = (name or "").strip().split()[0] if (name or "").strip() else "sekans"
    tag = "".join(c if (c.isalnum() or c in "._-") else "_" for c in tag)
    return (tag[:limit] or "sekans")


# --------------------------------------------------------------------------- the edit itself
def apply_edit(seq: str, cfg: dict) -> dict:
    """Build the mutant sequence and locate the changed region in both coordinate systems.

    Returns template coordinates ``tpl_lo``/``tpl_len`` (0-based, half-open, the bases that disappear) and
    mutant coordinates ``mut_lo``/``mut_len`` (the bases that appear). A deletion has ``mut_len == 0``: the
    changed site is the zero-length junction between the two surviving flanks.
    """
    n = len(seq)
    pos, kind, new = cfg["position"], cfg["edit_type"], cfg["new_bases"]

    if kind == "substitution":
        if pos < 1 or pos + len(new) - 1 > n:
            raise ToolError("invalid_parameter",
                            f"position {pos} ile {len(new)} baz değiştirilemez; kalıp 1-{n} nt", "position")
        lo = pos - 1
        old = seq[lo:lo + len(new)]
        if old == new:
            raise ToolError("invalid_parameter",
                            f"position {pos} zaten '{new}'; bu edit kalıbı değiştirmiyor", "new_bases")
        mutant = seq[:lo] + new + seq[lo + len(new):]
        return {"mutant": mutant, "tpl_lo": lo, "tpl_len": len(new), "mut_lo": lo, "mut_len": len(new),
                "removed": old, "added": new,
                "mismatch_offsets": [i for i, (a, b) in enumerate(zip(old, new)) if a != b],
                "label": (f"c.{pos}{old}>{new}" if len(new) == 1
                          else f"c.{pos}_{pos + len(new) - 1}del{old}ins{new}")}

    if kind == "insertion":
        if pos < 0 or pos > n:
            raise ToolError("invalid_parameter",
                            f"position {pos} ekleme için geçersiz; 0 (en baş) ile {n} arasında olmalı", "position")
        mutant = seq[:pos] + new + seq[pos:]
        return {"mutant": mutant, "tpl_lo": pos, "tpl_len": 0, "mut_lo": pos, "mut_len": len(new),
                "removed": "", "added": new, "mismatch_offsets": [],
                "label": f"c.{pos}_{pos + 1}ins{new}"}

    dlen = cfg["delete_len"]
    if pos < 1 or pos + dlen - 1 > n:
        raise ToolError("invalid_parameter",
                        f"position {pos} ile {dlen} baz silinemez; kalıp 1-{n} nt", "position")
    lo = pos - 1
    removed = seq[lo:lo + dlen]
    mutant = seq[:lo] + seq[lo + dlen:]
    return {"mutant": mutant, "tpl_lo": lo, "tpl_len": dlen, "mut_lo": lo, "mut_len": 0,
            "removed": removed, "added": "", "mismatch_offsets": [],
            "label": (f"c.{pos}del{removed}" if dlen == 1 else f"c.{pos}_{pos + dlen - 1}del{removed}")}


def inverse_edit(mutant: str, edit: dict) -> str:
    """Undo ``edit`` on the mutant. Used as the round-trip check that the edit was applied as described."""
    lo, mlen = edit["mut_lo"], edit["mut_len"]
    return mutant[:lo] + edit["removed"] + mutant[lo + mlen:]


# --------------------------------------------------------------------------- melting temperatures
def vendor_tm(primer: str, mismatch_count: int, insert_len: int) -> float:
    """QuikChange manual formula ``81.5 + 0.41*(%GC) - 675/N - %mismatch``.

    ``N`` excludes inserted bases (the manual's rule for insertions) and ``%mismatch`` is zero for insertions
    and deletions, which anneal without a mismatch. Empirical fit, not thermodynamics: reported because the
    published ">= 78 degC" rule is stated on this scale and on no other.
    """
    n = len(primer) - insert_len
    if n <= 0:
        raise ToolError("numerical", "vendor Tm için etkin primer uzunluğu sıfır", "new_bases")
    pct_mismatch = 100.0 * mismatch_count / len(primer) if mismatch_count else 0.0
    # the GC term is counted at full precision here: primer.gc_percent rounds to one decimal for display, and
    # feeding that rounded value into the formula shifts the reported Tm by up to 0.02 degC for no reason
    pct_gc = 100.0 * sum(1 for c in primer if c in "GC") / len(primer)
    return 81.5 + 0.41 * pct_gc - 675.0 / n - pct_mismatch


def annealed_tm(flank5: str, flank3: str, cfg: dict) -> dict:
    """Nearest-neighbour Tm of the part of the primer that really pairs with the template.

    A mismatched or looped-out stretch cannot stack, so the annealed duplex is two separate helices. The arm
    with the higher Tm is the one that holds the primer on the template while the other end melts, so it is
    reported as the ``anchor``; the weaker arm comes with it, because a primer whose short arm melts first
    still primes badly. Ranking by Tm rather than by length also makes the pair self-consistent: the
    nearest-neighbour Tm of a duplex equals that of its reverse complement, so in the complementary layout the
    forward and reverse primers get the same ``tm_nn_c``, as they must.
    """
    scored = []
    for arm in (flank5, flank3):
        if len(arm) < 2:
            continue
        t = tm_nn(arm, na_mm=cfg["na_mm"], dnac1_nm=cfg["dnac1_nm"], dnac2_nm=cfg["dnac2_nm"])
        scored.append({"sequence": arm, "length_nt": len(arm), "tm_c": t["tm_c"], "tm_raw_c": t["tm_raw_c"],
                       "delta_h_kcal": t["delta_h_kcal"], "delta_s_cal": t["delta_s_cal"]})
    scored.sort(key=lambda a: (-a["tm_raw_c"], a["sequence"]))
    out: dict = {"anchor": None, "weak_arm": None}
    for label, arm in zip(("anchor", "weak_arm"), scored):
        out[label] = arm
    return out


# --------------------------------------------------------------------------- primer scoring
def _ends_gc(seq: str) -> int:
    """Number of the two primer ends that are G or C (QuikChange: both ends should be)."""
    return int(seq[0] in "GC") + int(seq[-1] in "GC")


def _max_run(seq: str) -> int:
    best = cur = 1
    for i in range(1, len(seq)):
        cur = cur + 1 if seq[i] == seq[i - 1] else 1
        best = max(best, cur)
    return best


def _score(primer: str, tm_v: float, cfg: dict, imbalance: int) -> tuple:
    """Lexicographic cost, lowest wins: vendor-Tm shortfall, GC band, non-GC ends, flank imbalance, length."""
    gc = gc_percent(primer)
    gc_pen = max(0.0, GC_BAND[0] - gc) + max(0.0, gc - GC_BAND[1])
    return (round(max(0.0, cfg["min_tm_vendor_c"] - tm_v), 3), round(gc_pen, 3),
            2 - _ends_gc(primer), imbalance, len(primer))


def _describe(primer: str, flank5: str, flank3: str, edit: dict, cfg: dict, role: str, name: str) -> dict:
    mism = len(edit["mismatch_offsets"])
    insert_len = edit["mut_len"] if edit["mut_len"] and not mism else 0
    tm_v = vendor_tm(primer, mism, insert_len)
    arms = annealed_tm(flank5, flank3, cfg)
    anchor = arms.get("anchor")
    return {
        "name": name, "role": role, "sequence": primer, "length_nt": len(primer),
        "gc_percent": gc_percent(primer),
        "flank5_nt": len(flank5), "flank3_nt": len(flank3),
        "changed_bases": edit["added"] if role == "forward" else revcomp(edit["added"]),
        "mismatch_count": mism,
        "tm_vendor_c": round(tm_v, 2), "tm_vendor_raw_c": tm_v,
        "tm_nn_c": (anchor["tm_c"] if anchor else None),
        "annealed_arms": arms,
        "ends_gc": _ends_gc(primer), "max_run_nt": _max_run(primer),
    }


def _advise(p: dict, cfg: dict, edit: dict) -> list[str]:
    out = []
    name = p["name"]
    if p["tm_vendor_raw_c"] < cfg["min_tm_vendor_c"]:
        out.append(f"{name}: satıcı ölçeğinde Tm {p['tm_vendor_c']:.2f} °C, önerilen "
                   f"{cfg['min_tm_vendor_c']:.0f} °C eşiğinin altında (kalıbı uzatmak ya da max_primer_len'i "
                   "yükseltmek gerekebilir)")
    gc = p["gc_percent"]
    if gc < GC_BAND[0] or gc > GC_BAND[1]:
        out.append(f"{name}: GC %{gc:.1f}, önerilen %{GC_BAND[0]:.0f}-%{GC_BAND[1]:.0f} bandının dışında")
    if p["ends_gc"] < 2:
        out.append(f"{name}: primerin iki ucu da G/C değil; QuikChange kılavuzu her iki ucu G ya da C önerir")
    flank_min = LONG_EDIT_FLANK if edit["mut_len"] > 3 or edit["tpl_len"] > 3 else FLANK_GUIDELINE
    if min(p["flank5_nt"], p["flank3_nt"]) < flank_min:
        out.append(f"{name}: değişikliğin bir yanında yalnız {min(p['flank5_nt'], p['flank3_nt'])} doğru baz var; "
                   f"bu edit için önerilen en az {flank_min} nt")
    if p["max_run_nt"] >= 5:
        out.append(f"{name}: {p['max_run_nt']} bazlık tek-baz dizisi var; sentez ve eşleşme hatası riski")
    if p["length_nt"] > 45:
        out.append(f"{name}: {p['length_nt']} nt; 45 nt üzerindeki mutagenez primerleri sentezde daha hatalı olur")
    return out


# --------------------------------------------------------------------------- layouts
def _window(mutant: str, lo: int, hi: int, edit: dict) -> tuple[str, str, str]:
    """(primer, 5' correct flank, 3' correct flank) for the mutant window [lo, hi)."""
    mid_lo, mid_hi = edit["mut_lo"], edit["mut_lo"] + edit["mut_len"]
    return mutant[lo:hi], mutant[lo:mid_lo], mutant[mid_hi:hi]


def design_complementary(mutant: str, edit: dict, cfg: dict) -> list[dict]:
    """Classic QuikChange: forward = mutant window centred on the edit, reverse = its reverse complement.

    Every legal (left flank, right flank) pair is scored - a longer primer is not automatically better, because
    the cost ranks the vendor Tm first but prefers the shorter and more balanced design once the threshold is
    met. The search is O(max_primer_len^2) <= 6400 windows, so the exhaustive scan costs nothing.
    """
    mid_lo, mid_hi = edit["mut_lo"], edit["mut_lo"] + edit["mut_len"]
    mf, mx = cfg["min_flank_nt"], cfg["max_primer_len"]
    cands = []
    for left in range(mf, min(mid_lo, mx) + 1):
        for right in range(mf, min(len(mutant) - mid_hi, mx) + 1):
            total = left + edit["mut_len"] + right
            if total < PRIMER_MIN_LEN or total > mx:
                continue
            primer = mutant[mid_lo - left: mid_hi + right]
            tm_v = vendor_tm(primer, len(edit["mismatch_offsets"]),
                             edit["mut_len"] if edit["mut_len"] and not edit["mismatch_offsets"] else 0)
            cands.append((_score(primer, tm_v, cfg, abs(left - right)), mid_lo - left, mid_hi + right))
    if not cands:
        raise ToolError("invalid_parameter", _no_fit_message(mutant, edit, cfg), "min_flank_nt")
    cands.sort(key=lambda c: (c[0], c[1]))
    out = []
    for score, lo, hi in cands[:ALT_COUNT + 1]:
        primer, f5, f3 = _window(mutant, lo, hi, edit)
        out.append({"score": score, "lo": lo, "hi": hi, "primer": primer, "f5": f5, "f3": f3})
    return out


def design_partial_overlap(mutant: str, edit: dict, cfg: dict) -> dict:
    """Liu & Naismith 2008: a shared region around the edit plus a unique 3' extension on each primer.

    The forward primer runs ``[o_lo, o_hi + ext_f)`` and the reverse primer is the reverse complement of
    ``[o_lo - ext_r, o_hi)``. Both carry the mutation inside the shared region ``[o_lo, o_hi)``, but neither is
    the complement of the other, so the pair cannot form the fully complementary dimer the classic layout does.
    """
    mid_lo, mid_hi = edit["mut_lo"], edit["mut_lo"] + edit["mut_len"]
    mf, mx = cfg["min_flank_nt"], cfg["max_primer_len"]
    o_lo, o_hi = mid_lo - mf, mid_hi + mf
    if o_lo < 0 or o_hi > len(mutant):
        raise ToolError("invalid_parameter", _no_fit_message(mutant, edit, cfg), "min_flank_nt")
    overlap_len = o_hi - o_lo
    if overlap_len + MIN_EXT_NT > mx:
        raise ToolError("invalid_parameter",
                        f"ortak bölge {overlap_len} nt; {MIN_EXT_NT} nt'lik özgün uzantıyla birlikte "
                        f"max_primer_len {mx} nt'ye sığmaz (min_flank_nt'yi düşürün ya da sınırı yükseltin)",
                        "max_primer_len")

    def best_ext(side: str) -> tuple[int, tuple]:
        room = len(mutant) - o_hi if side == "forward" else o_lo
        best = None
        for ext in range(MIN_EXT_NT, min(room, mx - overlap_len) + 1):
            if side == "forward":
                lo, hi = o_lo, o_hi + ext
            else:
                lo, hi = o_lo - ext, o_hi
            primer, f5, f3 = _window(mutant, lo, hi, edit)
            if len(primer) < PRIMER_MIN_LEN:
                continue
            tm_v = vendor_tm(primer, len(edit["mismatch_offsets"]),
                             edit["mut_len"] if edit["mut_len"] and not edit["mismatch_offsets"] else 0)
            sc = _score(primer, tm_v, cfg, abs(len(f5) - len(f3)))
            if best is None or sc < best[1]:
                best = (ext, sc, lo, hi)
        if best is None:
            raise ToolError("invalid_parameter", _no_fit_message(mutant, edit, cfg), "min_flank_nt")
        return best

    f_ext, f_score, f_lo, f_hi = best_ext("forward")
    r_ext, r_score, r_lo, r_hi = best_ext("reverse")
    return {"overlap_lo": o_lo, "overlap_hi": o_hi, "overlap_nt": overlap_len,
            "forward": {"lo": f_lo, "hi": f_hi, "ext_nt": f_ext, "score": f_score},
            "reverse": {"lo": r_lo, "hi": r_hi, "ext_nt": r_ext, "score": r_score}}


def _no_fit_message(mutant: str, edit: dict, cfg: dict) -> str:
    left_room, right_room = edit["mut_lo"], len(mutant) - (edit["mut_lo"] + edit["mut_len"])
    return (f"istenen {cfg['min_flank_nt']} nt yan dizi, {cfg['max_primer_len']} nt sınırı ve "
            f"{edit['mut_len']} nt değişiklikle primer kurulamıyor (editin solunda {left_room} nt, "
            f"sağında {right_room} nt kalıp var)")


# --------------------------------------------------------------------------- protein consequence
def _aa(codon: str) -> str:
    return CODON_TABLE.get(codon, "X")


def protein_effect(template: str, mutant: str, edit: dict, cds_start: int) -> dict | None:
    """Codon-level consequence of the edit for a reading frame starting at ``cds_start`` (1-based)."""
    if not cds_start:
        return None
    off = cds_start - 1
    if off >= len(template):
        raise ToolError("invalid_parameter", f"cds_start {cds_start}, kalıp uzunluğunun dışında", "cds_start")
    delta = edit["mut_len"] - edit["tpl_len"]
    if edit["mut_lo"] < off:
        return {"cds_start": cds_start, "in_frame": None, "effect": "edit okuma çerçevesinin başından önce",
                "frameshift": False, "codon_number": None, "codon_before": None, "codon_after": None,
                "aa_before": None, "aa_after": None, "net_nt": delta}

    cds_t = template[off:]
    cds_m = mutant[off:]
    rel = edit["mut_lo"] - off
    codon_idx = rel // 3
    cb = cds_t[codon_idx * 3: codon_idx * 3 + 3]
    ca = cds_m[codon_idx * 3: codon_idx * 3 + 3]
    frameshift = bool(delta % 3)
    if frameshift:
        effect = "çerçeve kayması"
    elif delta:
        effect = "çerçeve içi ekleme" if delta > 0 else "çerçeve içi silme"
    elif len(cb) == 3 and len(ca) == 3:
        if _aa(cb) == _aa(ca):
            effect = "sessiz (silent)"
        elif _aa(ca) == "*":
            effect = "anlamsız (nonsense)"
        elif _aa(cb) == "*":
            effect = "durdurma kodonu okundu (stop-loss)"
        else:
            effect = "yanlış anlamlı (missense)"
    else:
        effect = "kodon tamamlanmıyor"
    return {
        "cds_start": cds_start,
        "codon_number": codon_idx + 1,
        "codon_before": cb or None,
        "codon_after": ca or None,
        "aa_before": (_aa(cb) if len(cb) == 3 else None),
        "aa_after": (_aa(ca) if len(ca) == 3 else None),
        "effect": effect,
        "frameshift": frameshift,
        "net_nt": delta,
        "in_frame": not frameshift,
        "protein_before": translate_window(cds_t, codon_idx),
        "protein_after": translate_window(cds_m, codon_idx),
    }


def translate_window(cds: str, codon_idx: int, flank: int = 4) -> str:
    """The codon in question with up to ``flank`` codons on each side, translated. Context, not a full ORF."""
    lo = max(0, codon_idx - flank)
    hi = codon_idx + flank + 1
    return "".join(_aa(cds[i * 3: i * 3 + 3]) for i in range(lo, hi) if len(cds[i * 3: i * 3 + 3]) == 3)


# --------------------------------------------------------------------------- diagrams
def _alignment_diagram(template: str, mutant: str, edit: dict, primer: dict) -> list[str]:
    """Primer over the template's top strand, '|' where they match, 'x' at a mismatch, '-' at a looped-out base.

    Both rows are written 5'->3' on the same strand so the columns line up. The forward primer of course
    anneals to the *bottom* strand; the row below it is the top strand it replaces, which is what makes the
    planted change readable. The caption says so, so the picture is not mistaken for a duplex.
    """
    mid_lo, mid_hi = edit["mut_lo"], edit["mut_lo"] + edit["mut_len"]
    lo5 = mid_lo - primer["flank5_nt"]
    tpl_lo = edit["tpl_lo"] - primer["flank5_nt"]
    tpl_hi = edit["tpl_lo"] + edit["tpl_len"] + primer["flank3_nt"]
    tpl = template[max(0, tpl_lo):tpl_hi]
    top = primer["sequence"]
    # Pad the shorter of the two so the flanks stay column-aligned around the edit.
    if edit["mut_len"] > edit["tpl_len"]:
        tpl = tpl[:primer["flank5_nt"] + edit["tpl_len"]] + "-" * (edit["mut_len"] - edit["tpl_len"]) \
              + tpl[primer["flank5_nt"] + edit["tpl_len"]:]
    elif edit["tpl_len"] > edit["mut_len"]:
        top = top[:primer["flank5_nt"] + edit["mut_len"]] + "-" * (edit["tpl_len"] - edit["mut_len"]) \
              + top[primer["flank5_nt"] + edit["mut_len"]:]
    bars = []
    for a, b in zip(top, tpl):
        bars.append("|" if a == b else ("-" if "-" in (a, b) else "x"))
    return [f"5'-{top}-3'   (primer: {primer['name']})",
            "   " + "".join(bars),
            f"5'-{tpl}-3'   (kalıp üst ipliği {max(1, tpl_lo + 1)}-{tpl_hi}; primer gerçekte alt iplikle eşleşir)",
            f"değişiklik: {edit['label']}"]


# --------------------------------------------------------------------------- main entry
def analyse(text: str, params: dict | None = None) -> dict:
    cfg = parse_params(params)
    name, template = parse_template(text)
    tag = short_name(name)                      # oligo names must fit on an order form, not carry a FASTA header
    edit = apply_edit(template, cfg)
    mutant = edit["mutant"]

    method = cfg["method"]
    if method == "auto":
        method = "complementary" if edit["mismatch_offsets"] else "partial_overlap"

    warnings: list[str] = []
    primers: list[dict] = []
    alternatives: list[dict] = []
    layout: dict = {}

    if method == "complementary":
        best = design_complementary(mutant, edit, cfg)
        chosen = best[0]
        fwd = _describe(chosen["primer"], chosen["f5"], chosen["f3"], edit, cfg, "forward", f"{tag}_mut_F")
        rev_seq = revcomp(chosen["primer"])
        rev = _describe(rev_seq, revcomp(chosen["f3"]), revcomp(chosen["f5"]), edit, cfg, "reverse",
                        f"{tag}_mut_R")
        rev["top_strand_window"] = chosen["primer"]
        primers = [fwd, rev]
        layout = {"method": "complementary", "window_start": chosen["lo"] + 1, "window_end": chosen["hi"],
                  "complementary_pair": True, "overlap_nt": len(chosen["primer"])}
        for alt in best[1:]:
            alternatives.append({"sequence": alt["primer"], "length_nt": len(alt["primer"]),
                                 "flank5_nt": len(alt["f5"]), "flank3_nt": len(alt["f3"]),
                                 "gc_percent": gc_percent(alt["primer"]),
                                 "tm_vendor_c": round(vendor_tm(
                                     alt["primer"], len(edit["mismatch_offsets"]),
                                     edit["mut_len"] if edit["mut_len"] and not edit["mismatch_offsets"] else 0), 2)})
    else:
        po = design_partial_overlap(mutant, edit, cfg)
        f = po["forward"]
        fp, ff5, ff3 = _window(mutant, f["lo"], f["hi"], edit)
        fwd = _describe(fp, ff5, ff3, edit, cfg, "forward", f"{tag}_mut_F")
        r = po["reverse"]
        rp, rf5, rf3 = _window(mutant, r["lo"], r["hi"], edit)
        rev = _describe(revcomp(rp), revcomp(rf3), revcomp(rf5), edit, cfg, "reverse", f"{tag}_mut_R")
        rev["top_strand_window"] = rp
        primers = [fwd, rev]
        layout = {"method": "partial_overlap", "overlap_nt": po["overlap_nt"],
                  "overlap_start": po["overlap_lo"] + 1, "overlap_end": po["overlap_hi"],
                  "forward_extension_nt": f["ext_nt"], "reverse_extension_nt": r["ext_nt"],
                  "complementary_pair": False}

    for p in primers:
        adv = _advise(p, cfg, edit)
        p["advisories"] = adv
        warnings.extend(adv)

    fwd_hits = mutant.count(primers[0]["sequence"])
    rev_window = primers[1].get("top_strand_window") or revcomp(primers[1]["sequence"])
    verification = {
        "edit_round_trip": inverse_edit(mutant, edit) == template,
        "mutant_length_nt": len(mutant),
        "expected_length_nt": len(template) + edit["mut_len"] - edit["tpl_len"],
        "forward_occurrences_in_mutant": fwd_hits,
        "forward_unique_in_mutant": fwd_hits == 1,
        "reverse_is_revcomp_of_window": revcomp(rev_window) == primers[1]["sequence"],
        "reverse_window_in_mutant": rev_window in mutant,
        "forward_absent_from_template": primers[0]["sequence"] not in template,
    }
    if not verification["edit_round_trip"] or verification["mutant_length_nt"] != verification["expected_length_nt"]:
        raise ToolError("internal", "mutant dizi doğrulaması başarısız (ters edit kalıbı geri vermedi)", None)
    if not verification["forward_unique_in_mutant"]:
        warnings.append(f"ileri primer mutant dizide {fwd_hits} kez geçiyor; tekrar bölgesinde yanlış "
                        "yere bağlanabilir")
    if not verification["forward_absent_from_template"]:
        warnings.append("ileri primer değiştirilmemiş kalıpta da bulunuyor; bu edit o bölgede ayırt edici değil")

    protein = protein_effect(template, mutant, edit, cfg["cds_start"])
    if protein and protein.get("frameshift"):
        warnings.append(f"edit okuma çerçevesini {protein['net_nt']:+d} nt kaydırıyor (çerçeve kayması)")

    ctx_lo = max(0, edit["mut_lo"] - CONTEXT_NT)
    return {
        "template_name": name,
        "template_length_nt": len(template),
        "mutant_name": f"{tag}_{edit['label'].replace('>', '_to_')}",
        "mutant_length_nt": len(mutant),
        "edit": {"type": cfg["edit_type"], "label": edit["label"], "position": cfg["position"],
                 "removed": edit["removed"], "added": edit["added"],
                 "removed_nt": edit["tpl_len"], "added_nt": edit["mut_len"],
                 "net_nt": edit["mut_len"] - edit["tpl_len"],
                 "mismatch_count": len(edit["mismatch_offsets"]),
                 "mismatch_positions": [edit["mut_lo"] + i + 1 for i in edit["mismatch_offsets"]]},
        "layout": layout,
        "method_used": method,
        "primers": primers,
        "alternatives": alternatives,
        "protein": protein,
        "verification": verification,
        "context": {"template": template[ctx_lo:edit["tpl_lo"] + edit["tpl_len"] + CONTEXT_NT],
                    "mutant": mutant[ctx_lo:edit["mut_lo"] + edit["mut_len"] + CONTEXT_NT],
                    "start": ctx_lo + 1},
        "diagrams": {p["name"]: _alignment_diagram(template, mutant, edit, p) for p in primers[:1]},
        "conditions": {"na_mm": cfg["na_mm"], "dnac1_nm": cfg["dnac1_nm"], "dnac2_nm": cfg["dnac2_nm"],
                       "min_flank_nt": cfg["min_flank_nt"], "max_primer_len": cfg["max_primer_len"],
                       "min_tm_vendor_c": cfg["min_tm_vendor_c"],
                       "tm_model": "nearest-neighbour (Allawi & SantaLucia 1997; SantaLucia 1998), Na+ only",
                       "vendor_tm_formula": "81.5 + 0.41*(%GC) - 675/N - %mismatch (QuikChange manual)"},
        "n_advisories": sum(len(p["advisories"]) for p in primers),
        "clean": not any(p["advisories"] for p in primers),
        "_mutant_sequence": mutant,
    }


class MutagenesisTool(NativeTool):
    method = ("Site-directed mutagenesis primer design: the edit is applied to the template, the mutant is "
              "verified by the inverse edit, and a primer pair is chosen by a lexicographic cost over the "
              "vendor melting temperature, GC band, G/C primer ends, flank balance and length. Two published "
              "layouts: complementary (QuikChange) and partial overlap (Liu & Naismith 2008). Melting "
              "temperatures are reported on both the nearest-neighbour scale (Biopython-verified) and the "
              "vendor scale the >= 78 degC rule is defined on. Standard library only.")
    references = [
        "Papworth C, Bauer JC, Braman J, Wright DA (1996) Site-directed mutagenesis in one day with >80% "
        "efficiency. Strategies 9(3):3-4 (the QuikChange complementary-primer layout).",
        "Agilent QuikChange site-directed mutagenesis manual: primer length 25-45 nt, mutation centred with "
        "10-15 correct bases on each side, GC >= 40%, G/C primer ends, Tm >= 78 degC on the manual's own "
        "formula 81.5 + 0.41(%GC) - 675/N - %mismatch.",
        "Liu H, Naismith JH (2008) An efficient one-step site-directed deletion, insertion, single and "
        "multiple-site plasmid mutagenesis protocol. BMC Biotechnology 8:91 (partial-overlap layout).",
        "Zheng L, Baumann U, Reymond J-L (2004) An efficient one-step site-directed and site-saturation "
        "mutagenesis protocol. Nucleic Acids Research 32(14):e115 (partially overlapping primers).",
        "Allawi HT, SantaLucia J Jr (1997) Thermodynamics and NMR of internal G-T mismatches in DNA. "
        "Biochemistry 36(34):10581-10594 (nearest-neighbour table).",
        "SantaLucia J Jr (1998) A unified view of polymer, dumbbell, and oligonucleotide DNA nearest-neighbor "
        "thermodynamics. Proc Natl Acad Sci USA 95(4):1460-1465.",
        "Biopython 1.85 Bio.SeqUtils.MeltingTemp.Tm_NN and Bio.Seq.translate: runtime oracles for the reported "
        "Tm values and amino acids; no code included.",
    ]
    validation = {"oracle": "annealed-arm Tm against Biopython 1.85 MeltingTemp.Tm_NN (<0.05 degC) and the "
                            "reported amino acids against Bio.Seq.translate; the mutant sequence is verified "
                            "by applying the inverse edit and requiring the template back byte-for-byte",
                  "golden": "references/golden/native/mutagenesis_biopython.json",
                  "test": "tests/test_native_mutagenesis.py"}
    spec = ToolSpec(
        id="native.mutagenesis", name="mutagenesis", version="1.0.0", suite="LocalBench native",
        purpose="Design a site-directed mutagenesis primer pair (substitution, insertion or deletion) and "
                "report the mutant sequence, the protein consequence and every design metric",
        backend="python:localbench.native.mutagenesis",
        params=[
            Param("sequence", "sequence", label="Kalıp DNA (FASTA ya da düz ACGT)", required=True,
                  level="parameter", seq_type="nucleotide", formats=["fasta"],
                  help=f"Plazmit ya da insert; {MIN_TEMPLATE}-{MAX_TEMPLATE:,} nt, yalnız A/C/G/T"),
            Param("edit_type", "choice", label="Değişiklik türü", default="substitution", level="parameter",
                  choices=[["substitution", "Baz değişimi (nokta mutasyonu ya da kodon değişimi)"],
                           ["insertion", "Ekleme (insertion)"],
                           ["deletion", "Silme (deletion)"]]),
            Param("position", "integer", label="Konum (1 tabanlı)", default=1, minimum=0,
                  maximum=MAX_TEMPLATE, required=True, level="parameter",
                  help="Değişimde/silmede ilk etkilenen baz; eklemede yeni bazlar bu bazdan SONRA girer "
                       "(0 = dizinin en başı)"),
            Param("new_bases", "string", label="Yeni bazlar", default="", level="parameter",
                  help=f"Değişim ve eklemede gerekli; en çok {MAX_EDIT_NT} nt A/C/G/T. Değişimde kalıptaki "
                       "aynı sayıda bazın yerine geçer"),
            Param("delete_len", "integer", label="Silinecek baz sayısı", default=1, minimum=1,
                  maximum=MAX_EDIT_NT, level="parameter", help="Yalnız silme için"),
            Param("method", "choice", label="Primer yerleşimi", default="auto", level="standard",
                  choices=[[k, v] for k, v in (("auto", METHODS["auto"]),
                                               ("complementary", METHODS["complementary"]),
                                               ("partial_overlap", METHODS["partial_overlap"]))],
                  help="Tam tümleyen çift kolay sipariş edilir ama birbirine de bağlanır; kısmi örtüşme bu "
                       "dimeri kaldırır ve uzun ekleme/silmede daha yüksek verim verir"),
            Param("min_flank_nt", "integer", label="Her yanda en az doğru baz", default=12,
                  minimum=MIN_FLANK_FLOOR, maximum=40, level="standard",
                  help="Kılavuz değer 10-15 nt; ekleme/silmede 15 nt önerilir"),
            Param("max_primer_len", "integer", label="En uzun primer (nt)", default=45,
                  minimum=PRIMER_MIN_LEN, maximum=PRIMER_MAX_LEN, level="standard",
                  help="45 nt üzerindeki oligolar sentezde daha hatalıdır"),
            Param("min_tm_vendor_c", "float", label="En düşük Tm (satıcı ölçeği, °C)", default=78.0,
                  minimum=40.0, maximum=120.0, level="standard",
                  help="QuikChange kılavuzunun kendi formülüne göre; yakın-komşu Tm'si tipik olarak 5-10 °C "
                       "daha düşük okunur ve ayrıca bildirilir"),
            Param("cds_start", "integer", label="Okuma çerçevesi başlangıcı (0 = kapalı)", default=0,
                  minimum=0, maximum=MAX_TEMPLATE, level="standard",
                  help="Verilirse kodon ve amino asit sonucu (sessiz / yanlış anlamlı / anlamsız / çerçeve "
                       "kayması) bildirilir"),
            Param("na_mm", "float", label="Na+ derişimi (mM)", default=50.0, minimum=1.0, maximum=1000.0,
                  level="advanced", help="Yalnız tek değerlikli Na+; Mg2+, dNTP, K+ ve Tris modellenmez"),
            Param("dnac1_nm", "float", label="Yüksek derişimli iplik (nM)", default=250.0, minimum=0.01,
                  maximum=1_000_000.0, level="advanced",
                  help="Mutagenez PCR'ı primeri kalıba göre çok fazla katar; varsayılan 250 nM"),
            Param("dnac2_nm", "float", label="Düşük derişimli iplik (nM)", default=250.0, minimum=0.0,
                  maximum=1_000_000.0, level="advanced"),
        ],
        outputs=[{"name": "result.json", "format": "json",
                  "description": "Primer pair, mutant metrics, protein consequence and verification"},
                 {"name": "mutant.fasta", "format": "fasta", "description": "The full mutant sequence"},
                 {"name": "primers.fasta", "format": "fasta", "description": "The designed primer pair"},
                 {"name": "mutagenesis.txt", "format": "text",
                  "description": "Design report with the primer/template alignment diagram"}],
        resources={"timeout_s": 60, "max_input_mb": 4, "cpu": "low"},
        groups=["nucleotide"],
        status={"edit_application": "verified by the inverse edit (template recovered byte-for-byte)",
                "nn_tm": "annealed-arm Tm cross-checked against Biopython Tm_NN (<0.05 degC)",
                "vendor_tm": "published empirical formula, reported for the >=78 degC rule only",
                "mismatch_thermodynamics": "not modelled; mismatched bases are excluded, not scored",
                "secondary_structure": "not screened here - run native.primerqc on the designed pair",
                "thresholds": "published design guidelines, advisory only"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        cfg = parse_params(params)
        name, template = parse_template(inputs.get("sequence"))
        apply_edit(template, cfg)                       # geometry is checked before the job is queued
        if cfg["cds_start"] > len(template):            # and so is the reading frame, for the same reason
            raise ToolError("invalid_parameter",
                            f"cds_start {cfg['cds_start']}, kalıp uzunluğunun ({len(template)} nt) dışında",
                            "cds_start")
        notes = []
        if cfg["method"] == "auto":
            notes.append("method 'auto': nokta mutasyonunda complementary, ekleme/silmede partial_overlap seçilir")
        if not cfg["cds_start"]:
            notes.append("cds_start verilmedi: amino asit sonucu bildirilmez")
        return {"sequence": f">{name}\n{template}\n"}, notes

    def run(self, params: dict, inputs: dict) -> dict:
        result = analyse(inputs.get("sequence", ""), params)
        result.pop("_mutant_sequence", None)
        return result

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        # The full mutant is kept out of result.json (a plasmid would bloat every record); rebuild it here.
        cfg = parse_params(params)
        _, template = parse_template(inputs.get("sequence", ""))
        mutant = apply_edit(template, cfg)["mutant"]
        lines = [f"LocalBench native.mutagenesis — {result['template_name']} — {result['edit']['label']}",
                 f"Yerleşim: {result['layout']['method']} · kalıp {result['template_length_nt']} nt → mutant "
                 f"{result['mutant_length_nt']} nt ({result['edit']['net_nt']:+d} nt)",
                 f"Koşullar: Na+ {result['conditions']['na_mm']:g} mM, iplikler "
                 f"{result['conditions']['dnac1_nm']:g}/{result['conditions']['dnac2_nm']:g} nM", ""]
        for p in result["primers"]:
            lines.append(f"## {p['name']} ({p['role']}, {p['length_nt']} nt)")
            lines.append(f"5'-{p['sequence']}-3'")
            lines.append(f"GC %{p['gc_percent']:.1f} · satıcı Tm {p['tm_vendor_c']:.2f} °C · "
                         f"yakın-komşu Tm {('%.2f °C' % p['tm_nn_c']) if p['tm_nn_c'] is not None else 'yok'} · "
                         f"yan diziler {p['flank5_nt']}/{p['flank3_nt']} nt · uyumsuz baz {p['mismatch_count']}")
            for a in p["advisories"]:
                lines.append(f"  ! {a}")
            lines.append("")
        for dia in result["diagrams"].values():
            lines.extend(dia)
            lines.append("")
        if result.get("protein"):
            pr = result["protein"]
            lines.append("## Protein sonucu")
            lines.append(f"kodon {pr['codon_number']}: {pr['codon_before']} → {pr['codon_after']} "
                         f"({pr['aa_before']} → {pr['aa_after']}), {pr['effect']}")
            lines.append(f"çevre (önce): {pr['protein_before']}")
            lines.append(f"çevre (sonra): {pr['protein_after']}")
            lines.append("")
        lines.append("## Doğrulama")
        for k, v in result["verification"].items():
            lines.append(f"- {k}: {v}")
        lines.append("")
        lines.append("Model: uyumsuz bazlar yakın-komşu toplamına katılmaz (uyumsuzluk parametreleri "
                     "uygulanmadı); satıcı Tm'si deneysel bir uyarlamadır, termodinamik ölçüm değildir. "
                     "İkincil yapı taraması için native.primerqc kullanın.")
        return {
            "mutant.fasta": f">{result['mutant_name']}\n" + "\n".join(
                mutant[i:i + 60] for i in range(0, len(mutant), 60)) + "\n",
            "primers.fasta": "".join(f">{p['name']}\n{p['sequence']}\n" for p in result["primers"]),
            "mutagenesis.txt": "\n".join(lines) + "\n",
        }

    def evidence_results(self, result: dict) -> list:
        out = []
        for p in result["primers"]:
            out.append({"name": f"{p['role']}_tm_nn_c", "value": p["tm_nn_c"], "unit": "°C",
                        "subject": f"{p['name']}: annealed arm {p['annealed_arms']['anchor']['sequence']}"
                                   if p["annealed_arms"].get("anchor") else f"{p['name']}: no annealed arm"})
            out.append({"name": f"{p['role']}_tm_vendor_c", "value": p["tm_vendor_c"], "unit": "°C",
                        "subject": f"{p['name']}: QuikChange manual formula (empirical, not thermodynamic)"})
            out.append({"name": f"{p['role']}_gc_percent", "value": p["gc_percent"], "unit": "%",
                        "subject": p["name"]})
        out.append({"name": "mutant_length_nt", "value": result["mutant_length_nt"], "unit": "nt",
                    "subject": f"{result['template_length_nt']} nt template {result['edit']['net_nt']:+d} nt"})
        pr = result.get("protein")
        if pr and pr.get("aa_after") is not None:
            out.append({"name": "amino_acid_change", "value": f"{pr['aa_before']}{pr['codon_number']}"
                                                              f"{pr['aa_after']}", "unit": None,
                        "subject": f"codon {pr['codon_before']} -> {pr['codon_after']} ({pr['effect']})"})
        out.append({"name": "n_advisories", "value": result["n_advisories"], "unit": None,
                    "subject": "published design guidelines (advisory)"})
        return out

    def table(self, result: dict) -> tuple[list, list]:
        head = ["name", "role", "sequence", "length_nt", "gc_percent", "tm_nn_c", "tm_vendor_c", "flank5_nt",
                "flank3_nt", "mismatch_count", "ends_gc", "max_run_nt", "advisories"]
        rows = [[p["name"], p["role"], p["sequence"], p["length_nt"], p["gc_percent"], p["tm_nn_c"],
                 p["tm_vendor_c"], p["flank5_nt"], p["flank3_nt"], p["mismatch_count"], p["ends_gc"],
                 p["max_run_nt"], " | ".join(p["advisories"])] for p in result["primers"]]
        for alt in result.get("alternatives", []):
            rows.append(["alternative", "forward", alt["sequence"], alt["length_nt"], alt["gc_percent"], "",
                         alt["tm_vendor_c"], alt["flank5_nt"], alt["flank3_nt"], "", "", "", ""])
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 32.0 + len(inputs.get("sequence", "")) * 8 / 2**20


TOOL = MutagenesisTool()
