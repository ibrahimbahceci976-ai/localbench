"""Primer secondary-structure screening: hairpin, self-dimer, cross-dimer and assay advisories.

Purpose
-------
``native.primer`` answers *what is the melting temperature of this primer?*. This tool answers the question
that comes next: *will the primer fold back on itself, or stick to the other primer, instead of binding the
template?* It reports, for one or two primers:

* the most stable **hairpin** (intramolecular stem-loop),
* the most stable **self-dimer** (two copies of the same primer),
* the most stable **cross-dimer** (forward against reverse),
* for each of those, the most stable structure that involves the primer's **3' terminal base** - the end a
  polymerase extends, which is why a weak 3' dimer can matter more than a strong internal one,
* length / GC / Tm / 3' GC-clamp / homopolymer advisories for a standard PCR or a qPCR assay.

Model (read this before quoting a number)
-----------------------------------------
A structure here is one **gapless Watson-Crick helix**: a contiguous run of A:T and G:C pairs with no bulge,
no internal loop and no mismatch inside it. For every alignment of the two strands (or of the sequence against
itself, for a hairpin) the longest such runs are enumerated and scored with the unified nearest-neighbour
parameters of Allawi & SantaLucia (1997) and SantaLucia (1998) - the same ``NN_TABLE`` the Tm tool uses:

* ``dH`` and ``dS`` are the sums of the dinucleotide stacks plus the initiation terms of the helix termini
  (a hairpin gets the initiation term of its open end only; the loop-closing end carries the loop term);
* monovalent salt: ``dS += 0.368 * (bp - 1) * ln[Na+]`` (SantaLucia 1998), Na+ only;
* ``dG(T) = dH - T * dS / 1000`` with T in kelvin, at the reporting temperature ``temp_c`` (default 37 °C);
* a hairpin adds a loop initiation term taken as purely entropic: ``dS_loop = -1000 * dG37_loop / 310.15``,
  ``dH_loop = 0``, so ``dG_loop(T) = T / 310.15 * dG37_loop``. ``LOOP_DG37`` holds the published DNA
  hairpin-loop initiation values; lengths between table entries are interpolated and lengths above 30 nt use
  the Jacobson-Stockmayer form ``dG(n) = dG(30) + 2.44 * R * T * ln(n / 30)``.

What this is **not**: it is not a full nucleic-acid folding engine. Bulges, internal loops, mismatched stacks,
dangling ends, terminal-mismatch stacking and special tri/tetra-loop bonuses are **not** modelled, and only the
single most stable helix is scored (no partition function, no competing-structure ensemble).

Measured against primer3-py 2.4.0 under matched conditions (50 mM Na+, no Mg2+, no dNTP, 50 nM oligo,
tests/test_native_primerqc.py, golden file ``references/golden/native/primerqc_primer3.json``):

* **fully paired duplexes agree within 0.05 kcal/mol** (measured 0.031) - when every base of both strands
  pairs there is nothing left to dangle or bridge, so this model and ``ntthal`` are the same calculation;
* **partial dimers read 0.4-2.4 kcal/mol less stable than ntthal** (14 cases, median ~1.2): a real dimer
  usually has single-stranded overhangs on both sides of the helix, and ntthal stacks those dangling ends and
  can bridge an isolated mismatch to join two helices. This model scores the helix only;
* **hairpins read 0.3-3.7 kcal/mol less stable than ntthal** (19 cases), because ntthal also stacks the first
  loop base on the closing pair. The gap shrinks as the stem grows.

In every comparison this model is the *conservative* side on stability but the *less* conservative side on
screening: it can miss a structure primer3 would flag, and it never invents one. The ordering of candidates is
preserved, so the default thresholds are set on **this** model's scale, not on ntthal's, and they must be
re-derived if the model ever gains dangling-end terms.

Use these numbers to **rank and flag** candidate primers, not as a thermodynamic measurement.

Validation
----------
The exactly verifiable quantity is the helix itself. For every reported structure the helix ``dH`` and ``dS``
are checked at runtime against values derived from Biopython 1.85 ``Bio.SeqUtils.MeltingTemp.Tm_NN`` (DNA_NN3,
saltcorr=5) by solving the two-state equation at two strand concentrations, which recovers ``dH`` and ``dS``
exactly (agreement better than 1e-6; see ``localbench.crosscheck.primerqc``). The loop term and the structure search
have no independent second implementation here and are reported as such in the evidence record. primer3-py
2.4.0 ``calc_hairpin`` / ``calc_heterodimer`` is a test-time comparison only; it is never imported here.

Thresholds (``hairpin_dg_limit``, ``dimer_dg_limit``, ``dimer_3p_dg_limit``) and the assay bands are published
design guidelines, not physical limits: a primer that crosses one of them is worth a second look, not a
rejection.
"""
from __future__ import annotations

import math

from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError
from .primer import NN_TABLE, R_GAS, SALT_COEFF, gc_percent, parse_primers, tm_nn, _nn_key

T0 = 273.15
T37 = 310.15                      # 37 °C in kelvin, the reference temperature of the loop table
MAX_LEN = 100                     # QC scan limit; real primers are 15-40 nt (the Tm tool allows 200)
MIN_SCAN_LEN = 4                  # below this no stem of >= 2 bp with a >= 3 nt loop can exist
ABS_ZERO_GUARD = -T0 + 0.01       # temp_c must stay above absolute zero

# Published DNA hairpin loop initiation, dG37 in kcal/mol (SantaLucia & Hicks 2004, Annu Rev Biophys
# Biomol Struct 33:415-440, Table 4 "hairpin loop initiation"; the same table UNAFold ships for DNA).
LOOP_DG37: dict[int, float] = {
    3: 3.5, 4: 3.5, 5: 3.3, 6: 4.0, 7: 4.2, 8: 4.3, 9: 4.5, 10: 4.6,
    12: 5.0, 14: 5.1, 16: 5.3, 18: 5.5, 20: 5.7, 25: 6.1, 30: 6.3,
}
_LOOP_KEYS = tuple(sorted(LOOP_DG37))
JS_COEFF = 2.44                   # Jacobson-Stockmayer prefactor for loops longer than the table

# Advisory bands. "standard" follows common end-point PCR practice; "qpcr" follows the tighter bands quoted
# for short-amplicon real-time assays (18-24 nt, Tm 58-62 °C, amplicon 70-150 bp, pair dTm <= 2 °C).
ASSAY_BANDS = {
    "standard": {"len": (18, 30), "gc": (40.0, 60.0), "tm": (55.0, 68.0), "pair_tm_diff": 5.0,
                 "max_run": 5, "clamp": (1, 3), "amplicon": (100, 3000),
                 "label": "standart PCR"},
    "qpcr": {"len": (18, 24), "gc": (40.0, 60.0), "tm": (58.0, 62.0), "pair_tm_diff": 2.0,
             "max_run": 4, "clamp": (1, 2), "amplicon": (70, 150),
             "label": "qPCR (kısa amplikon)"},
}
CLAMP_WINDOW = 5                  # 3'-end window used for the GC clamp count


# --------------------------------------------------------------------------- parameters
def _num(params: dict, name: str, default: float, lo: float, hi: float, integer: bool = False):
    raw = params.get(name, default)
    if isinstance(raw, bool) or raw is None or (isinstance(raw, str) and not raw.strip()):
        raise ToolError("invalid_parameter", f"{name} bir sayı olmalı", name)
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise ToolError("invalid_parameter", f"{name} bir sayı olmalı", name) from None
    if not math.isfinite(v):
        raise ToolError("invalid_parameter", f"{name} sonlu bir sayı olmalı", name)
    if integer:
        if abs(v - round(v)) > 1e-9:
            raise ToolError("invalid_parameter", f"{name} tam sayı olmalı", name)
        v = float(round(v))
    if v < lo or v > hi:
        raise ToolError("invalid_parameter", f"{name} {lo:g} ile {hi:g} arasında olmalı", name)
    return int(v) if integer else v


def parse_params(params: dict) -> dict:
    """Validate every QC parameter. Errors name the offending parameter in ``field``."""
    params = params or {}
    assay = str(params.get("assay", "standard") or "standard").strip().lower()
    if assay not in ASSAY_BANDS:
        raise ToolError("invalid_parameter",
                        f"assay '{assay}' tanınmıyor; seçenekler: {', '.join(sorted(ASSAY_BANDS))}", "assay")
    out = {
        "assay": assay,
        "na_mm": _num(params, "na_mm", 50.0, 1.0, 1000.0),
        "dnac1_nm": _num(params, "dnac1_nm", 25.0, 0.01, 1_000_000.0),
        "dnac2_nm": _num(params, "dnac2_nm", 25.0, 0.0, 1_000_000.0),
        "temp_c": _num(params, "temp_c", 37.0, ABS_ZERO_GUARD, 150.0),
        "min_stem_bp": _num(params, "min_stem_bp", 3, 2, 30, integer=True),
        "min_loop_nt": _num(params, "min_loop_nt", 3, 3, 30, integer=True),
        "hairpin_dg_limit": _num(params, "hairpin_dg_limit", -2.0, -100.0, 0.0),
        "dimer_dg_limit": _num(params, "dimer_dg_limit", -9.0, -100.0, 0.0),
        "dimer_3p_dg_limit": _num(params, "dimer_3p_dg_limit", -5.0, -100.0, 0.0),
        "amplicon_bp": _num(params, "amplicon_bp", 0, 0, 1_000_000, integer=True),
    }
    if out["dnac1_nm"] - out["dnac2_nm"] / 2.0 <= 0:
        raise ToolError("invalid_parameter",
                        "dnac1_nm, dnac2_nm / 2 değerinden büyük olmalı (iplik derişimi pozitif olsun)",
                        "dnac2_nm")
    return out


def _check_length(records: list[dict]) -> None:
    """The QC scan has its own length window, tighter than the Tm tool's 2-200 nt."""
    for r in records:
        n = len(r["sequence"])
        if n > MAX_LEN:
            raise ToolError("invalid_input",
                            f"'{r['name']}' {n} nt; ikincil yapı taraması için sınır {MAX_LEN} nt "
                            "(Tm aracı 200 nt'ye kadar kabul eder)", "primers")
        if n < MIN_SCAN_LEN:
            raise ToolError("invalid_input",
                            f"'{r['name']}' {n} nt; ikincil yapı taraması için en az {MIN_SCAN_LEN} nt gerekir",
                            "primers")


# --------------------------------------------------------------------------- thermodynamics
def helix_thermo(top: str, na_mm: float, open_ends: int = 2) -> tuple[float, float]:
    """``(dH kcal/mol, dS cal/(mol K))`` of a perfect duplex whose top strand is ``top``.

    ``open_ends`` is how many helix termini carry an initiation term: 2 for an intermolecular duplex, 1 for a
    hairpin stem (the loop-closing end carries the loop term instead)."""
    if len(top) < 2:
        raise ToolError("numerical", "en az 2 bp'lik bir helis gerekir", "primers")
    dh = ds = 0.0
    for i in range(len(top) - 1):
        h, s = NN_TABLE[_nn_key(top[i:i + 2])]
        dh += h
        ds += s
    ends = (top[0], top[-1]) if open_ends == 2 else (top[0],)
    for base in ends:
        if base in "AT":
            dh += 2.3
            ds += 4.1
        else:
            dh += 0.1
            ds += -2.8
    ds += SALT_COEFF * (len(top) - 1) * math.log(na_mm * 1e-3)
    return dh, ds


def free_energy(dh: float, ds: float, temp_c: float) -> float:
    return dh - (temp_c + T0) * ds / 1000.0


def loop_dg37(n: int) -> float:
    """Hairpin loop initiation dG37 (kcal/mol) for a loop of ``n`` nt, interpolated / extrapolated."""
    if n < _LOOP_KEYS[0]:
        raise ToolError("numerical", f"{n} nt'lik bir ilmek için tanımlı başlatma terimi yok", "min_loop_nt")
    if n in LOOP_DG37:
        return LOOP_DG37[n]
    if n > _LOOP_KEYS[-1]:
        return LOOP_DG37[_LOOP_KEYS[-1]] + JS_COEFF * R_GAS * 1e-3 * T37 * math.log(n / _LOOP_KEYS[-1])
    lo = max(k for k in _LOOP_KEYS if k < n)
    hi = min(k for k in _LOOP_KEYS if k > n)
    return LOOP_DG37[lo] + (LOOP_DG37[hi] - LOOP_DG37[lo]) * (n - lo) / (hi - lo)


def loop_terms(n: int, temp_c: float) -> tuple[float, float, float]:
    """``(dH, dS, dG)`` of the loop at ``temp_c``, treating the loop initiation as purely entropic."""
    g37 = loop_dg37(n)
    ds = -1000.0 * g37 / T37
    return 0.0, ds, free_energy(0.0, ds, temp_c)


# --------------------------------------------------------------------------- structure search
def _diagram_duplex(a: str, b: str, start: int, bp: int, offset: int) -> list[str]:
    """Two-line 5'->3' / 3'->5' picture of a duplex between ``a`` and ``b`` (both given 5'->3')."""
    br = b[::-1]
    lead_a = max(0, -offset)
    lead_b = max(0, offset)
    top = f"5'-{' ' * lead_a}{a}-3'"
    bot = f"3'-{' ' * lead_b}{br}-5'"
    bars = [" "] * max(len(top), len(bot))
    for k in range(bp):
        bars[3 + lead_a + start + k] = "|"
    return [top, "".join(bars).rstrip(), bot]


def _diagram_hairpin(seq: str, a: int, bp: int, loop: int) -> list[str]:
    arm5 = seq[a:a + bp]
    arm3 = seq[a + bp + loop: a + bp + loop + bp][::-1]       # written 3'->5' under the 5' arm
    loop_seq = seq[a + bp: a + bp + loop]
    return [f"5'-{arm5}-3'   (1. kol: {a + 1}-{a + bp})",
            "   " + "|" * bp,
            f"3'-{arm3}-5'   (2. kol: {a + bp + loop + bp}-{a + bp + loop + 1})",
            f"ilmek: {loop_seq} ({loop} nt, {a + bp + 1}-{a + bp + loop})"]


COMPLEMENT = {"A": "T", "T": "A", "G": "C", "C": "G"}


def best_hairpin(seq: str, cfg: dict) -> dict | None:
    """Most stable gapless stem-loop in ``seq`` (None when no stem of ``min_stem_bp`` bp with a legal loop).

    Every stem placement ``(a, b)`` - 5' arm starting at ``a``, 3' arm ending at ``b`` - is extended inwards
    base pair by base pair. A longer stem is not automatically better: each extra base pair shortens the loop
    by two, so the loop penalty rises; every legal stem length is therefore scored, not only the longest.
    Running stack sums keep the scan ``O(n^2)`` in the primer length."""
    n = len(seq)
    min_bp, min_loop = cfg["min_stem_bp"], cfg["min_loop_nt"]
    if n < 2 * min_bp + min_loop:
        return None
    log_na = math.log(cfg["na_mm"] * 1e-3)
    temp_k = cfg["temp_c"] + T0
    best: dict | None = None
    for a in range(n - (2 * min_bp + min_loop) + 1):
        init_dh, init_ds = (2.3, 4.1) if seq[a] in "AT" else (0.1, -2.8)   # open end only
        for b in range(a + 2 * min_bp + min_loop - 1, n):
            if seq[b] != COMPLEMENT[seq[a]]:
                continue
            dh_st = ds_st = 0.0                                            # stacks of the stem so far
            bp = 1
            while True:
                loop = b - a - 2 * bp + 1
                if bp >= min_bp and loop >= min_loop:
                    ds = ds_st + init_ds + SALT_COEFF * (bp - 1) * log_na
                    dh = dh_st + init_dh
                    helix_dg = dh - temp_k * ds / 1000.0
                    _, loop_ds, loop_dg = loop_terms(loop, cfg["temp_c"])
                    dg = helix_dg + loop_dg
                    if best is None or dg < best["dg_kcal_raw"]:
                        best = {"stem_bp": bp, "loop_nt": loop, "stem5_start": a + 1, "stem5_end": a + bp,
                                "stem3_start": b - bp + 2, "stem3_end": b + 1, "stem5_seq": seq[a:a + bp],
                                "helix_dh_kcal": dh, "helix_ds_cal": ds, "helix_dg_kcal": helix_dg,
                                "loop_dh_kcal": 0.0, "loop_ds_cal": loop_ds, "loop_dg_kcal": loop_dg,
                                "dg_kcal_raw": dg, "_a": a, "_b": b}
                i, j = a + bp, b - bp
                if i >= j or loop - 2 < min_loop or seq[j] != COMPLEMENT[seq[i]]:
                    break
                h, s = NN_TABLE[_nn_key(seq[i - 1:i + 1])]
                dh_st += h
                ds_st += s
                bp += 1
    if best is None:
        return None
    a, b, bp, loop = best.pop("_a"), best.pop("_b"), best["stem_bp"], best["loop_nt"]
    best["diagram"] = _diagram_hairpin(seq, a, bp, loop)
    best["three_prime_bp"] = bp if b == n - 1 else 0
    best["five_prime_bp"] = bp if a == 0 else 0
    return best


def _scan_dimer(a: str, b: str, cfg: dict, require_3p: bool) -> dict | None:
    """Most stable gapless duplex between ``a`` and ``b`` (both 5'->3'); optionally only 3'-anchored ones.

    Only *maximal* runs of Watson-Crick pairs are scored: extending a helix by one base pair always adds a
    negative stacking term and at most 0.06 kcal/mol of initiation difference, so a shorter sub-run can never
    be the more stable structure. ``require_3p`` keeps only structures in which the 3' terminal base of one of
    the two strands is paired - the end a polymerase can extend into a primer-dimer product."""
    comp = COMPLEMENT
    br = b[::-1]
    na, nb = len(a), len(br)
    min_bp = cfg["min_stem_bp"]
    best: dict | None = None
    for off in range(-(nb - 1), na):
        lo, hi = max(0, off), min(na - 1, off + nb - 1)
        if hi - lo + 1 < min_bp:
            continue
        run = 0
        for i in range(lo, hi + 2):
            paired = i <= hi and a[i] == comp[br[i - off]]
            if paired:
                run += 1
                continue
            if run >= min_bp:
                start = i - run
                tp_a = run if start + run == na else 0
                tp_b = run if start == off else 0
                if not require_3p or tp_a or tp_b:
                    dh, ds = helix_thermo(a[start:start + run], cfg["na_mm"], open_ends=2)
                    dg = free_energy(dh, ds, cfg["temp_c"])
                    if best is None or dg < best["dg_kcal_raw"]:
                        best = {"bp": run, "offset": off, "a_start": start + 1, "a_end": start + run,
                                "b_start": nb - (start - off), "b_end": nb - (start - off) - run + 1,
                                "duplex_seq": a[start:start + run],
                                "helix_dh_kcal": dh, "helix_ds_cal": ds, "dg_kcal_raw": dg,
                                "three_prime_bp_a": tp_a, "three_prime_bp_b": tp_b,
                                "_dia": (start, run, off)}
            run = 0
    if best is None:
        return None
    start, bp, off = best.pop("_dia")
    best["diagram"] = _diagram_duplex(a, b, start, bp, off)
    best["three_prime_anchored"] = bool(best["three_prime_bp_a"] or best["three_prime_bp_b"])
    return best


def _round_structure(s: dict | None) -> dict | None:
    if s is None:
        return None
    out = dict(s)
    raw = out.pop("dg_kcal_raw")
    out["dg_kcal"] = round(raw, 2)
    for k in list(out):
        if k.endswith("_kcal") or k.endswith("_cal"):
            out[k] = round(float(out[k]), 2)
    return out


# --------------------------------------------------------------------------- per-primer advisories
def gc_clamp(seq: str) -> int:
    return sum(1 for c in seq[-CLAMP_WINDOW:] if c in "GC")


def max_run(seq: str) -> tuple[int, str]:
    best, base, cur = 1, seq[0], 1
    for i in range(1, len(seq)):
        cur = cur + 1 if seq[i] == seq[i - 1] else 1
        if cur > best:
            best, base = cur, seq[i]
    return best, base


def _advise(primer: dict, bands: dict) -> list[str]:
    """Length / GC / Tm / 3'-clamp / homopolymer advisories for the selected assay band. Guidelines, not rules."""
    assay = bands["label"]
    out: list[str] = []
    name, seq = primer["name"], primer["sequence"]
    lo, hi = bands["len"]
    if not (lo <= primer["length_nt"] <= hi):
        out.append(f"{name}: uzunluk {primer['length_nt']} nt, {assay} için önerilen {lo}-{hi} nt bandının dışında")
    glo, ghi = bands["gc"]
    if not (glo <= primer["gc_percent"] <= ghi):
        out.append(f"{name}: GC %{primer['gc_percent']:.1f}, önerilen %{glo:.0f}-%{ghi:.0f} bandının dışında")
    tlo, thi = bands["tm"]
    if not (tlo <= primer["tm_c"] <= thi):
        out.append(f"{name}: Tm {primer['tm_c']:.2f} °C, {assay} için önerilen {tlo:.0f}-{thi:.0f} °C bandının dışında")
    clo, chi = bands["clamp"]
    if primer["gc_clamp_3p"] < clo:
        out.append(f"{name}: son {CLAMP_WINDOW} bazda {primer['gc_clamp_3p']} G/C var; zayıf 3' tutamağı "
                   f"(önerilen {clo}-{chi})")
    elif primer["gc_clamp_3p"] > chi:
        out.append(f"{name}: son {CLAMP_WINDOW} bazda {primer['gc_clamp_3p']} G/C var; aşırı GC'li 3' ucu "
                   f"yanlış hedefe de bağlanabilir (önerilen {clo}-{chi})")
    if primer["max_run_nt"] > bands["max_run"]:
        out.append(f"{name}: {primer['max_run_nt']} bazlık '{primer['max_run_base']}' dizisi var "
                   f"(sınır {bands['max_run']})")
    if "GGGG" in seq:
        out.append(f"{name}: GGGG dizisi G-dörtlüsü oluşturup PCR'ı bozabilir")
    return out


# --------------------------------------------------------------------------- main entry
def analyse(text: str, params: dict | None = None) -> dict:
    cfg = parse_params(params)
    records = parse_primers(text)
    _check_length(records)
    bands = ASSAY_BANDS[cfg["assay"]]
    primers: list[dict] = []
    flags: list[dict] = []
    warnings: list[str] = []

    for r in records:
        seq = r["sequence"]
        t = tm_nn(seq, na_mm=cfg["na_mm"], dnac1_nm=cfg["dnac1_nm"], dnac2_nm=cfg["dnac2_nm"])
        run_len, run_base = max_run(seq)
        p = {"id": r["id"], "name": r["name"], "role": r["role"], "sequence": seq,
             "length_nt": len(seq), "gc_percent": gc_percent(seq), "tm_c": t["tm_c"],
             "tm_raw_c": t["tm_raw_c"],          # unrounded, so the pair difference matches native.primer's
             "three_prime_base": seq[-1], "gc_clamp_3p": gc_clamp(seq),
             "max_run_nt": run_len, "max_run_base": run_base}
        hp = best_hairpin(seq, cfg)
        p["hairpin"] = _round_structure(hp)
        sd = _scan_dimer(seq, seq, cfg, require_3p=False)
        sd3 = _scan_dimer(seq, seq, cfg, require_3p=True)
        p["self_dimer"] = _round_structure(sd)
        p["self_dimer_3p"] = _round_structure(sd3)
        p["advisories"] = _advise(p, bands)
        primers.append(p)
        warnings.extend(p["advisories"])
        if hp and hp["dg_kcal_raw"] <= cfg["hairpin_dg_limit"]:
            flags.append({"primer": r["name"], "kind": "hairpin", "dg_kcal": round(hp["dg_kcal_raw"], 2),
                          "limit_kcal": cfg["hairpin_dg_limit"],
                          "message": f"{r['name']}: {hp['stem_bp']} bp gövdeli saç tokası, ΔG "
                                     f"{hp['dg_kcal_raw']:.2f} kcal/mol ({cfg['temp_c']:.0f} °C)"})
        if sd and sd["dg_kcal_raw"] <= cfg["dimer_dg_limit"]:
            flags.append({"primer": r["name"], "kind": "self_dimer", "dg_kcal": round(sd["dg_kcal_raw"], 2),
                          "limit_kcal": cfg["dimer_dg_limit"],
                          "message": f"{r['name']}: {sd['bp']} bp kendi kendine dimer, ΔG "
                                     f"{sd['dg_kcal_raw']:.2f} kcal/mol"})
        if sd3 and sd3["dg_kcal_raw"] <= cfg["dimer_3p_dg_limit"]:
            flags.append({"primer": r["name"], "kind": "self_dimer_3p", "dg_kcal": round(sd3["dg_kcal_raw"], 2),
                          "limit_kcal": cfg["dimer_3p_dg_limit"],
                          "message": f"{r['name']}: 3' ucu tutunan kendi kendine dimer ({sd3['bp']} bp), ΔG "
                                     f"{sd3['dg_kcal_raw']:.2f} kcal/mol; polimeraz bu ucu uzatabilir"})

    pair = None
    if len(primers) == 2:
        a, b = primers
        cd = _scan_dimer(a["sequence"], b["sequence"], cfg, require_3p=False)
        cd3 = _scan_dimer(a["sequence"], b["sequence"], cfg, require_3p=True)
        tm_diff = round(abs(a["tm_raw_c"] - b["tm_raw_c"]), 2)
        pair = {"cross_dimer": _round_structure(cd), "cross_dimer_3p": _round_structure(cd3),
                "tm_diff_c": tm_diff, "max_tm_diff_c": bands["pair_tm_diff"],
                "within_tm_diff": tm_diff <= bands["pair_tm_diff"] + 1e-9,
                "gc_diff_percent": round(abs(a["gc_percent"] - b["gc_percent"]), 1),
                "length_diff_nt": abs(a["length_nt"] - b["length_nt"])}
        if not pair["within_tm_diff"]:
            msg = (f"çift Tm farkı {tm_diff:.2f} °C, {bands['label']} için önerilen "
                   f"{bands['pair_tm_diff']:.1f} °C sınırının üzerinde")
            warnings.append(msg)
            flags.append({"primer": "çift", "kind": "pair_tm_diff", "dg_kcal": None,
                          "limit_kcal": None, "message": msg})
        if cd and cd["dg_kcal_raw"] <= cfg["dimer_dg_limit"]:
            flags.append({"primer": "çift", "kind": "cross_dimer", "dg_kcal": round(cd["dg_kcal_raw"], 2),
                          "limit_kcal": cfg["dimer_dg_limit"],
                          "message": f"ileri/geri primer arası {cd['bp']} bp dimer, ΔG "
                                     f"{cd['dg_kcal_raw']:.2f} kcal/mol"})
        if cd3 and cd3["dg_kcal_raw"] <= cfg["dimer_3p_dg_limit"]:
            flags.append({"primer": "çift", "kind": "cross_dimer_3p", "dg_kcal": round(cd3["dg_kcal_raw"], 2),
                          "limit_kcal": cfg["dimer_3p_dg_limit"],
                          "message": f"3' ucu tutunan primer-dimer ({cd3['bp']} bp), ΔG "
                                     f"{cd3['dg_kcal_raw']:.2f} kcal/mol; primer-dimer ürünü beklenir"})

    amplicon = None
    if cfg["amplicon_bp"]:
        alo, ahi = bands["amplicon"]
        ok = alo <= cfg["amplicon_bp"] <= ahi
        amplicon = {"length_bp": cfg["amplicon_bp"], "band_bp": [alo, ahi], "within_band": ok}
        if not ok:
            warnings.append(f"amplikon {cfg['amplicon_bp']} bp, {bands['label']} için önerilen "
                            f"{alo}-{ahi} bp bandının dışında")

    return {
        "n_primers": len(primers),
        "assay": cfg["assay"],
        "assay_label": bands["label"],
        "primers": primers,
        "pair": pair,
        "amplicon": amplicon,
        "flags": flags,
        "n_flags": len(flags),
        "clean": not flags,
        "conditions": {
            "temp_c": cfg["temp_c"], "na_mm": cfg["na_mm"], "dnac1_nm": cfg["dnac1_nm"],
            "dnac2_nm": cfg["dnac2_nm"], "min_stem_bp": cfg["min_stem_bp"], "min_loop_nt": cfg["min_loop_nt"],
            "hairpin_dg_limit": cfg["hairpin_dg_limit"], "dimer_dg_limit": cfg["dimer_dg_limit"],
            "dimer_3p_dg_limit": cfg["dimer_3p_dg_limit"],
            "nn_table": "Allawi & SantaLucia 1997 / SantaLucia 1998 unified parameters (Biopython DNA_NN3)",
            "loop_table": "SantaLucia & Hicks 2004 DNA hairpin loop initiation, dG37; purely entropic "
                          "(dH_loop = 0), interpolated between table entries, Jacobson-Stockmayer above 30 nt",
            "salt_model": "dS + 0.368 * (bp - 1) * ln[Na+]; monovalent Na+ only (Mg2+, K+, Tris, dNTPs not "
                          "modelled)",
            "structure_model": "single most stable gapless Watson-Crick helix; no bulges, internal loops, "
                               "mismatched stacks, dangling ends or structure ensemble",
        },
        "warnings": warnings,
    }


class PrimerQcTool(NativeTool):
    method = ("Gapless Watson-Crick helix search for hairpins, self-dimers and cross-dimers, scored with the "
              "unified nearest-neighbour parameters (Allawi & SantaLucia 1997; SantaLucia 1998) plus a "
              "published DNA hairpin loop initiation term; standard library only")
    references = [
        "Allawi HT, SantaLucia J Jr (1997) Thermodynamics and NMR of internal G.T mismatches in DNA. "
        "Biochemistry 36(34):10581-10594.",
        "SantaLucia J Jr (1998) A unified view of polymer, dumbbell, and oligonucleotide DNA nearest-neighbor "
        "thermodynamics. Proc Natl Acad Sci USA 95(4):1460-1465.",
        "SantaLucia J Jr, Hicks D (2004) The thermodynamics of DNA structural motifs. Annu Rev Biophys Biomol "
        "Struct 33:415-440 (hairpin loop initiation table).",
        "Biopython 1.85 Bio.SeqUtils.MeltingTemp.Tm_NN (DNA_NN3, saltcorr=5): runtime oracle for the helix "
        "dH/dS of every reported structure; no code included.",
        "primer3-py 2.4.0 calc_hairpin / calc_heterodimer: test-time comparison only (different, fuller "
        "structure model); never imported at runtime.",
    ]
    validation = {"oracle": "helix dH/dS recovered from Biopython 1.85 MeltingTemp.Tm_NN at two strand "
                            "concentrations, agreement better than 1e-6; loop term and structure search have "
                            "no second implementation",
                  "golden": "references/golden/native/primerqc_primer3.json",
                  "test": "tests/test_native_primerqc.py"}
    spec = ToolSpec(
        id="native.primerqc", name="primerqc", version="1.0.0", suite="LocalBench native",
        purpose="Screen one or two primers for hairpins, self-dimers, cross-dimers and 3'-end dimers, with "
                "standard-PCR or qPCR design advisories",
        backend="python:localbench.native.primerqc",
        params=[
            Param("primers", "sequence", label="Primer dizileri (FASTA, bir veya iki)", required=True,
                  level="parameter", seq_type="nucleotide", formats=["fasta"], multiple=True,
                  help=f"Bir veya iki DNA primeri (ileri, isteğe bağlı geri); düz ACGT ya da FASTA, "
                       f"en çok {MAX_LEN} nt"),
            Param("assay", "choice", label="Deney türü", default="standard", level="parameter",
                  choices=[["standard", "Standart PCR (18-30 nt, Tm 55-68 °C)"],
                           ["qpcr", "qPCR / kısa amplikon (18-24 nt, Tm 58-62 °C)"]],
                  help="Yalnız tavsiye bantlarını değiştirir; termodinamik aynıdır"),
            Param("temp_c", "float", label="ΔG sıcaklığı (°C)", default=37.0, minimum=-273.0, maximum=150.0,
                  level="standard", help="Serbest enerjilerin bildirildiği sıcaklık; eşikler bu sıcaklıkta geçerli"),
            Param("na_mm", "float", label="Na+ derişimi (mM)", default=50.0, minimum=1.0, maximum=1000.0,
                  level="advanced", help="Yalnız tek değerlikli Na+; Mg2+, dNTP, K+ ve Tris modellenmez"),
            Param("dnac1_nm", "float", label="Yüksek derişimli iplik (nM)", default=25.0, minimum=0.01,
                  maximum=1_000_000.0, level="advanced", help="Primer Tm'si için; 25/25 nM = 50 nM toplam oligo"),
            Param("dnac2_nm", "float", label="Düşük derişimli iplik (nM)", default=25.0, minimum=0.0,
                  maximum=1_000_000.0, level="advanced"),
            Param("min_stem_bp", "integer", label="En küçük helis (bp)", default=3, minimum=2, maximum=30,
                  level="advanced", help="Bu uzunluğun altındaki eşleşmeler yapı sayılmaz"),
            Param("min_loop_nt", "integer", label="En küçük ilmek (nt)", default=3, minimum=3, maximum=30,
                  level="advanced", help="Saç tokası ilmeği için en az 3 nt gerekir"),
            Param("hairpin_dg_limit", "float", label="Saç tokası ΔG sınırı (kcal/mol)", default=-2.0,
                  minimum=-100.0, maximum=0.0, level="standard",
                  help="Bu değerden daha kararlı saç tokaları işaretlenir (tavsiye). Varsayılan bu modelin "
                       "ölçeğine göre seçildi: boşluksuz helis modeli saç tokalarını ntthal'a göre 0,3-3,7 "
                       "kcal/mol daha az kararlı okur"),
            Param("dimer_dg_limit", "float", label="Dimer ΔG sınırı (kcal/mol)", default=-9.0, minimum=-100.0,
                  maximum=0.0, level="standard", help="İç dimerler için tavsiye sınırı"),
            Param("dimer_3p_dg_limit", "float", label="3' dimer ΔG sınırı (kcal/mol)", default=-5.0,
                  minimum=-100.0, maximum=0.0, level="standard",
                  help="3' ucu tutunan dimerler için daha sıkı sınır; bu uç uzatılabilir"),
            Param("amplicon_bp", "integer", label="Beklenen amplikon (bp, 0 = bilinmiyor)", default=0,
                  minimum=0, maximum=1_000_000, level="standard",
                  help="Verilirse deney türünün amplikon bandına göre değerlendirilir"),
        ],
        outputs=[{"name": "result.json", "format": "json",
                  "description": "Hairpin, self-dimer, cross-dimer, 3'-end structures and advisories"},
                 {"name": "structures.txt", "format": "text",
                  "description": "ASCII diagrams of every reported structure"}],
        resources={"timeout_s": 60, "max_input_mb": 1, "cpu": "low"},
        groups=["nucleotide"],
        status={"helix_thermodynamics": "helix dH/dS cross-checked against Biopython Tm_NN (<1e-6)",
                "structure_search": "single most stable gapless helix; no bulges, internal loops or ensemble",
                "loop_term": "published DNA hairpin loop initiation table; no second implementation",
                "thresholds": "published design guidelines, advisory only"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        text = inputs.get("primers")
        if not isinstance(text, str) or not text.strip():
            raise ToolError("invalid_input", "'primers' girdisi (bir veya iki DNA primeri) gerekli", "primers")
        parse_params(params)
        records = parse_primers(text)
        _check_length(records)
        fasta = "".join(f">{r['name']}\n{r['sequence']}\n" for r in records)
        notes = []
        if len(records) == 1:
            notes.append("tek primer verildi: çapraz dimer ve çift Tm farkı değerlendirilemez")
        return {"primers": fasta}, notes

    def run(self, params: dict, inputs: dict) -> dict:
        return analyse(inputs.get("primers", ""), params)

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        lines = [f"LocalBench native.primerqc — {result['assay_label']} — ΔG @ {result['conditions']['temp_c']:g} °C, "
                 f"{result['conditions']['na_mm']:g} mM Na+", ""]
        for p in result["primers"]:
            lines.append(f"## {p['name']} ({p['role']}, {p['length_nt']} nt, GC %{p['gc_percent']:.1f}, "
                         f"Tm {p['tm_c']:.2f} °C)")
            for key, title in (("hairpin", "Saç tokası"), ("self_dimer", "Kendi kendine dimer"),
                               ("self_dimer_3p", "3' ucu tutunan kendi kendine dimer")):
                s = p.get(key)
                lines.append("")
                if not s:
                    lines.append(f"{title}: bulunamadı")
                    continue
                lines.append(f"{title}: ΔG {s['dg_kcal']:+.2f} kcal/mol")
                lines.extend("  " + ln for ln in s["diagram"])
            lines.append("")
        pair = result.get("pair")
        if pair:
            lines.append("## Primer çifti")
            lines.append(f"Tm farkı {pair['tm_diff_c']:.2f} °C (sınır {pair['max_tm_diff_c']:.1f} °C)")
            for key, title in (("cross_dimer", "Çapraz dimer"), ("cross_dimer_3p", "3' ucu tutunan çapraz dimer")):
                s = pair.get(key)
                lines.append("")
                if not s:
                    lines.append(f"{title}: bulunamadı")
                    continue
                lines.append(f"{title}: ΔG {s['dg_kcal']:+.2f} kcal/mol")
                lines.extend("  " + ln for ln in s["diagram"])
            lines.append("")
        lines.append("## İşaretler")
        if result["flags"]:
            lines.extend(f"- {f['message']}" for f in result["flags"])
        else:
            lines.append("- yok (verilen tavsiye sınırlarına göre)")
        lines.append("")
        lines.append("Model: tek, boşluksuz Watson-Crick helisi; tümsek, iç ilmek, hatalı eşleşme ve sarkan uç "
                     "modellenmez. Sayılar sıralama ve eleme içindir, termodinamik ölçüm değildir.")
        return {"structures.txt": "\n".join(lines) + "\n"}

    def evidence_results(self, result: dict) -> list:
        out = []
        for p in result["primers"]:
            subj = f"{p['name']} ({p['length_nt']} nt, {p['role']})"
            out.append({"name": "tm_c", "value": p["tm_c"], "unit": "°C", "subject": subj})
            out.append({"name": "gc_clamp_3p", "value": p["gc_clamp_3p"], "unit": "G/C in last 5 nt",
                        "subject": subj})
            for key, label in (("hairpin", "hairpin_dg_kcal"), ("self_dimer", "self_dimer_dg_kcal"),
                               ("self_dimer_3p", "self_dimer_3p_dg_kcal")):
                s = p.get(key)
                out.append({"name": label, "value": (s["dg_kcal"] if s else None), "unit": "kcal/mol",
                            "subject": subj if s else f"{subj}: no structure found"})
        pair = result.get("pair")
        if pair:
            for key, label in (("cross_dimer", "cross_dimer_dg_kcal"), ("cross_dimer_3p", "cross_dimer_3p_dg_kcal")):
                s = pair.get(key)
                out.append({"name": label, "value": (s["dg_kcal"] if s else None), "unit": "kcal/mol",
                            "subject": "forward vs reverse primer"})
            out.append({"name": "pair_tm_diff_c", "value": pair["tm_diff_c"], "unit": "°C",
                        "subject": f"limit {pair['max_tm_diff_c']} °C (advisory)"})
        out.append({"name": "n_flags", "value": result["n_flags"], "unit": None,
                    "subject": f"{result['assay_label']} advisory thresholds"})
        return out

    def table(self, result: dict) -> tuple[list, list]:
        head = ["primer", "role", "name", "sequence", "length_nt", "gc_percent", "tm_c", "gc_clamp_3p",
                "max_run_nt", "structure", "bp", "loop_nt", "dg_kcal", "three_prime_anchored", "diagram"]
        rows = []
        for p in result["primers"]:
            for key in ("hairpin", "self_dimer", "self_dimer_3p"):
                s = p.get(key)
                rows.append([p["id"], p["role"], p["name"], p["sequence"], p["length_nt"], p["gc_percent"],
                             p["tm_c"], p["gc_clamp_3p"], p["max_run_nt"], key,
                             (s.get("stem_bp") or s.get("bp")) if s else "",
                             (s.get("loop_nt", "") if s else ""), (s["dg_kcal"] if s else ""),
                             ("" if not s else str(bool(s.get("three_prime_anchored",
                                                             s.get("three_prime_bp", 0))))),
                             (" / ".join(s["diagram"]) if s else "")])
        pair = result.get("pair")
        if pair:
            for key in ("cross_dimer", "cross_dimer_3p"):
                s = pair.get(key)
                rows.append(["pair", "forward+reverse", "pair", "", "", "", "", "", "", key,
                             (s["bp"] if s else ""), "", (s["dg_kcal"] if s else ""),
                             ("" if not s else str(bool(s.get("three_prime_anchored")))),
                             (" / ".join(s["diagram"]) if s else "")])
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 28.0 + len(inputs.get("primers", "")) * 8 / 2**20


TOOL = PrimerQcTool()
