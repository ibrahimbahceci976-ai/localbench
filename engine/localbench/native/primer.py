"""Primer melting temperature (nearest-neighbour) and primer-pair Tm match, standard library only.

Method
------
Each primer is treated as a perfect DNA/DNA duplex with its exact complement in solution (no mismatches, no
dangling ends). The melting temperature is computed with the unified nearest-neighbour parameters of Allawi &
SantaLucia (1997) and SantaLucia (1998), i.e. the same table Biopython calls ``DNA_NN3``:

* two-state van 't Hoff model: ``Tm = 1000 * dH / (dS + R * ln k) - 273.15`` with ``R = 1.987 cal/(mol K)``;
* ``dH`` (kcal/mol) and ``dS`` (cal/(mol K)) are the sums of the ten unique dinucleotide stacks, the initiation
  terms for the terminal base pairs (A/T or G/C), and - only when ``selfcomp`` is set - the symmetry correction
  ``dS += -1.4``;
* concentration: ``k = (dnac1 - dnac2 / 2) * 1e-9 M``; with ``selfcomp`` ``k = dnac1 * 1e-9 M``. The default
  ``dnac1 = dnac2 = 25 nM`` equals 50 nM total oligo, the Primer3 convention (dnac1 = dnac2 = total / 2);
* salt: monovalent Na+ only, SantaLucia (1998) entropy correction ``dS += 0.368 * (N - 1) * ln[Na+]`` (Na+ in M).
  K+, Tris, Mg2+ and dNTPs are NOT modelled; a Mg2+-containing buffer gives a higher Tm than this result.

The primer-pair part only compares the two Tm values (and reports GC and length differences); it does not
evaluate hairpins, self-dimers, cross-dimers, 3'-end complementarity, amplicon size or specificity. A pair that
passes the Tm-difference limit is therefore only a Tm-matched pair, not a validated PCR assay. Advisory warnings
(length, GC band, homopolymer run, pair Tm difference) are guidelines, not hard design rules.

Validation: every Tm is checked against Biopython 1.85 ``Bio.SeqUtils.MeltingTemp.Tm_NN`` (DNA_NN3, saltcorr=5)
within ``TM_TOL_C = 0.05`` in tests/test_native_primer.py and in the runtime cross-check; the same conditions
also agree with primer3-py 2.4.0 ``calc_tm`` (50 mM Na+, no Mg, no dNTP, 50 nM oligo). Biopython and primer3 are
test-time / runtime oracles only and are never imported here.
"""
from __future__ import annotations

import math
import re

from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError

# Unified nearest-neighbour parameters (Allawi & SantaLucia 1997; SantaLucia 1998). Keys are
# 5'-XY-3' / 3'-X'Y'-5' on the top strand and its 3'->5' complement; values are (dH kcal/mol, dS cal/(mol K)).
NN_TABLE: dict[str, tuple[float, float]] = {
    "AA/TT": (-7.9, -22.2), "AT/TA": (-7.2, -20.4), "TA/AT": (-7.2, -21.3), "CA/GT": (-8.5, -22.7),
    "GT/CA": (-8.4, -22.4), "CT/GA": (-7.8, -21.0), "GA/CT": (-8.2, -22.2), "CG/GC": (-10.6, -27.2),
    "GC/CG": (-9.8, -24.4), "GG/CC": (-8.0, -19.9),
}
INIT: tuple[float, float] = (0.0, 0.0)              # general initiation
INIT_A_T: tuple[float, float] = (2.3, 4.1)          # per terminal A/T base pair
INIT_G_C: tuple[float, float] = (0.1, -2.8)         # per terminal G/C base pair
INIT_SYM: tuple[float, float] = (0.0, -1.4)         # self-complementary symmetry correction (dS)
R_GAS = 1.987                                       # cal/(mol K)
SALT_COEFF = 0.368                                  # SantaLucia 1998, nM^-1 entropy coefficient
TM_TOL_C = 0.05                                     # agreement tolerance against Biopython Tm_NN
MIN_LEN = 2
MAX_LEN = 200
BASES = frozenset("ACGT")
_COMPLEMENT = str.maketrans("ACGT", "TGCA")
_RUN = re.compile(r"A{5,}|C{5,}|G{5,}|T{5,}")
GC_BAND = (40.0, 60.0)
LEN_BAND = (15, 35)


def revcomp(seq: str) -> str:
    return seq.translate(_COMPLEMENT)[::-1]


def _validated(record: dict) -> tuple[str, str]:
    """Return (name, uppercase ACGT sequence) or raise ToolError naming the primers input."""
    name = str(record.get("name") or "").strip() or "primer"
    seq = "".join(str(record.get("sequence") or "").split()).upper()
    if not seq:
        raise ToolError("invalid_input", f"primer '{name}' is empty", "primers")
    if any(c not in BASES for c in seq):
        bad = sorted(set(seq) - BASES)
        raise ToolError("invalid_input", f"primer '{name}' contains non-ACGT character(s): {''.join(bad)}; "
                                        "ambiguous bases have no defined nearest-neighbour Tm", "primers")
    if len(seq) < MIN_LEN:
        raise ToolError("invalid_input", f"primer '{name}' is too short ({len(seq)} nt); at least {MIN_LEN} nt "
                                        "are needed for a dinucleotide stack", "primers")
    if len(seq) > MAX_LEN:
        raise ToolError("invalid_input", f"primer '{name}' is too long ({len(seq)} nt); the limit is {MAX_LEN} nt",
                        "primers")
    return name, seq


def parse_primers(text: str) -> list[dict]:
    """Parse one or two primers from FASTA or plain sequence text.

    * FASTA records start with '>'; header text becomes the primer name.
    * Text without a '>' header is one plain primer (all whitespace is ignored).
    * More than two records or a blank input is a typed invalid_input error.
    """
    if not isinstance(text, str) or not text.strip():
        raise ToolError("invalid_input", "input 'primers' (one or two DNA primers) is required", "primers")
    raw = text.replace("\r\n", "\n").replace("\r", "\n")
    records: list[dict] = []
    if raw.lstrip().startswith(">"):
        current: dict | None = None
        for line in raw.split("\n"):
            line = line.strip()
            if not line:
                continue
            if line.startswith(">"):
                current = {"name": line[1:].strip(), "parts": []}
                records.append(current)
            elif current is None:
                raise ToolError("invalid_input", "text before the first '>' header cannot be parsed as FASTA", "primers")
            else:
                current["parts"].append("".join(line.split()))
        records = [{"name": r["name"], "sequence": "".join(r["parts"])} for r in records]
    else:
        records = [{"name": "primer1", "sequence": "".join(raw.split())}]
    if not records:
        raise ToolError("invalid_input", "input 'primers' contains no primer record", "primers")
    if len(records) > 2:
        raise ToolError("invalid_input", f"{len(records)} primer records given; at most two (forward and reverse) "
                                        "are accepted per job", "primers")
    out: list[dict] = []
    for i, r in enumerate(records, 1):
        name, seq = _validated(r)
        if not r["name"]:
            name = f"primer{i}"
        out.append({"id": f"primer{i}", "name": name, "role": "forward" if i == 1 else "reverse", "sequence": seq})
    return out


def gc_percent(seq: str) -> float:
    return round(100.0 * sum(1 for c in seq if c in "GC") / len(seq), 1)


def _float_param(params: dict, name: str, default: float, lo: float, hi: float) -> float:
    raw = params.get(name, default)
    if isinstance(raw, bool) or raw is None or raw == "":
        raise ToolError("invalid_parameter", f"{name} must be a number", name)
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise ToolError("invalid_parameter", f"{name} must be a number", name) from None
    if not math.isfinite(v):
        raise ToolError("invalid_parameter", f"{name} must be finite", name)
    if v < lo or v > hi:
        raise ToolError("invalid_parameter", f"{name} must be between {lo:g} and {hi:g}", name)
    return v


def parse_conditions(params: dict) -> dict:
    """Validate the thermodynamic conditions. Fields in errors name the parameter."""
    na = _float_param(params, "na_mm", 50.0, 1.0, 1000.0)
    d1 = _float_param(params, "dnac1_nm", 25.0, 0.01, 1_000_000.0)
    d2 = _float_param(params, "dnac2_nm", 25.0, 0.0, 1_000_000.0)
    max_diff = _float_param(params, "max_tm_diff_c", 5.0, 0.0, 50.0)
    selfcomp_raw = params.get("selfcomp", False)
    if isinstance(selfcomp_raw, str):
        selfcomp = selfcomp_raw.strip().lower() in ("1", "true", "yes", "on")
    else:
        selfcomp = bool(selfcomp_raw)
    if not selfcomp and d1 - d2 / 2.0 <= 0:
        raise ToolError("invalid_parameter", "dnac1_nm must be greater than dnac2_nm / 2 so the strand "
                                            "concentration k is positive", "dnac2_nm")
    return {"na_mm": na, "dnac1_nm": d1, "dnac2_nm": d2, "max_tm_diff_c": max_diff, "selfcomp": selfcomp}


def _nn_key(dinuc: str) -> str:
    key = f"{dinuc}/{dinuc.translate(_COMPLEMENT)}"
    if key in NN_TABLE:
        return key
    flipped = key[::-1]
    if flipped in NN_TABLE:
        return flipped
    raise KeyError(dinuc)


def tm_nn(seq: str, na_mm: float = 50.0, dnac1_nm: float = 25.0, dnac2_nm: float = 25.0,
          selfcomp: bool = False, max_tm_diff_c: float = 5.0) -> dict:
    """Nearest-neighbour Tm of one primer under the stated conditions (see module docstring)."""
    conditions = parse_conditions({"na_mm": na_mm, "dnac1_nm": dnac1_nm, "dnac2_nm": dnac2_nm,
                                   "selfcomp": selfcomp, "max_tm_diff_c": max_tm_diff_c})
    name, seq = _validated({"name": "primer", "sequence": seq})
    dh = INIT[0]
    ds = INIT[1]
    ends = seq[0] + seq[-1]
    at = ends.count("A") + ends.count("T")
    gc = ends.count("G") + ends.count("C")
    dh += INIT_A_T[0] * at + INIT_G_C[0] * gc
    ds += INIT_A_T[1] * at + INIT_G_C[1] * gc
    for i in range(len(seq) - 1):
        h, s = NN_TABLE[_nn_key(seq[i:i + 2])]
        dh += h
        ds += s
    salt_corr = SALT_COEFF * (len(seq) - 1) * math.log(conditions["na_mm"] * 1e-3)
    ds += salt_corr
    if conditions["selfcomp"]:
        dh += INIT_SYM[0]
        ds += INIT_SYM[1]
        k = conditions["dnac1_nm"] * 1e-9
    else:
        k = (conditions["dnac1_nm"] - conditions["dnac2_nm"] / 2.0) * 1e-9
    denom = ds + R_GAS * math.log(k)
    if abs(denom) < 1e-12:
        raise ToolError("numerical", "Tm is undefined for these conditions (zero denominator)", "primers")
    tm = 1000.0 * dh / denom - 273.15
    if not math.isfinite(tm):
        raise ToolError("numerical", "Tm is not finite for these conditions", "primers")
    if tm < -100.0 or tm > 200.0:
        raise ToolError("numerical", f"Tm {tm:.1f} °C is outside the physical range; check primer length and "
                                     "concentrations", "primers")
    return {"sequence": seq, "length_nt": len(seq), "gc_percent": gc_percent(seq),
            "tm_c": round(tm, 2), "tm_raw_c": tm, "delta_h_kcal": round(dh, 2),
            "delta_s_cal": round(ds, 2), "salt_correction_cal": round(salt_corr, 2)}


def advisory(name: str, seq: str, gc: float) -> list[str]:
    out: list[str] = []
    if not (LEN_BAND[0] <= len(seq) <= LEN_BAND[1]):
        out.append(f"{name}: length {len(seq)} nt is outside the usual {LEN_BAND[0]}-{LEN_BAND[1]} nt primer range "
                   "(advisory)")
    if not (GC_BAND[0] <= gc <= GC_BAND[1]):
        out.append(f"{name}: GC content {gc:.1f}% is outside the advisory {GC_BAND[0]:.0f}-{GC_BAND[1]:.0f}% band")
    m = _RUN.search(seq)
    if m:
        out.append(f"{name}: contains a homopolymer run of {len(m.group(0))} '{m.group(0)[0]}' bases (advisory)")
    return out


def analyse(text: str, params: dict | None = None) -> dict:
    params = params or {}
    conditions = parse_conditions(params)
    records = parse_primers(text)
    primers: list[dict] = []
    warnings: list[str] = []
    for r in records:
        t = tm_nn(r["sequence"], na_mm=conditions["na_mm"], dnac1_nm=conditions["dnac1_nm"],
                  dnac2_nm=conditions["dnac2_nm"], selfcomp=conditions["selfcomp"],
                  max_tm_diff_c=conditions["max_tm_diff_c"])
        primers.append({"id": r["id"], "name": r["name"], "role": r["role"], **t})
        warnings.extend(advisory(r["name"], r["sequence"], t["gc_percent"]))
    pair = None
    if len(primers) == 2:
        a, b = primers
        diff = abs(a["tm_raw_c"] - b["tm_raw_c"])
        within = diff <= conditions["max_tm_diff_c"] + 1e-9
        pair = {"tm_diff_c": round(diff, 2), "max_tm_diff_c": conditions["max_tm_diff_c"], "within_tm_diff": within,
                "gc_diff_percent": round(abs(a["gc_percent"] - b["gc_percent"]), 1),
                "length_diff_nt": abs(a["length_nt"] - b["length_nt"]),
                "note": "Tm match only; hairpins, homo/hetero-dimers, 3'-end complementarity and amplicon "
                        "specificity are not evaluated"}
        if not within:
            warnings.append(f"primer pair Tm difference {diff:.2f} °C exceeds the {conditions['max_tm_diff_c']:.2f} "
                            "°C limit (advisory; depends on the PCR design)")
    for p in primers:
        p.pop("tm_raw_c")
    return {"n_primers": len(primers), "primers": primers, "pair": pair,
            "conditions": {"na_mm": conditions["na_mm"], "dnac1_nm": conditions["dnac1_nm"],
                           "dnac2_nm": conditions["dnac2_nm"], "selfcomp": conditions["selfcomp"],
                           "max_tm_diff_c": conditions["max_tm_diff_c"],
                           "nn_table": "Allawi & SantaLucia 1997 / SantaLucia 1998 unified parameters (Biopython DNA_NN3)",
                           "salt_model": "SantaLucia 1998 entropy correction: dS + 0.368 * (N - 1) * ln[Na+]; "
                                         "monovalent Na+ only (K+, Tris, Mg2+, dNTPs not modelled)",
                           "concentration_model": "k = (dnac1 - dnac2 / 2) * 1e-9 M (or k = dnac1 * 1e-9 if selfcomp)",
                           "initiator": "dH/dS initiation for terminal A/T and G/C pairs; symmetry correction only "
                                        "if selfcomp is set"},
            "warnings": warnings}


class PrimerTool(NativeTool):
    method = ("Nearest-neighbour DNA duplex Tm (Allawi & SantaLucia 1997 / SantaLucia 1998 unified parameters, "
              "SantaLucia 1998 Na+ entropy correction) and primer-pair Tm match; standard library only")
    references = [
        "Allawi HT, SantaLucia J Jr (1997) Thermodynamics and NMR of internal G.T mismatches in DNA. "
        "Biochemistry 36(34):10581-10594.",
        "SantaLucia J Jr (1998) A unified view of polymer, dumbbell, and oligonucleotide DNA nearest-neighbor "
        "thermodynamics. Proc Natl Acad Sci USA 95(4):1460-1465.",
        "Biopython 1.85 Bio.SeqUtils.MeltingTemp.Tm_NN (DNA_NN3, saltcorr=5): test-time and runtime oracle; "
        "no code included.",
        "primer3-py 2.4.0 calc_tm (tm_method='santalucia', salt_corrections_method='santalucia', 50 mM Na+, "
        "no Mg/dNTP, 50 nM oligo): test-only secondary oracle under the same conditions.",
    ]
    validation = {"oracle": "Biopython 1.85 MeltingTemp.Tm_NN (DNA_NN3, saltcorr=5, Na=50, dnac1=dnac2=25) "
                            "within 0.05 °C; primer3-py 2.4.0 calc_tm test-only under the same conditions",
                  "golden": "references/golden/native/primer_biopython.json", "test": "tests/test_native_primer.py"}
    spec = ToolSpec(
        id="native.primer", name="primer", version="1.0.0", suite="LocalBench native",
        purpose="Compute nearest-neighbour Tm of one or two primers and check the primer-pair Tm difference",
        backend="python:localbench.native.primer",
        params=[
            Param("primers", "sequence", label="Primer sequences (FASTA, one or two)", required=True,
                  level="parameter", seq_type="nucleotide", formats=["fasta"], multiple=True,
                  help="One or two DNA primers (forward, optionally reverse); plain ACGT or FASTA"),
            Param("na_mm", "float", label="Na+ concentration (mM)", default=50.0, minimum=1.0, maximum=1000.0,
                  level="advanced", help="Monovalent Na+ only; Mg2+, dNTPs, K+ and Tris are not modelled"),
            Param("dnac1_nm", "float", label="Higher-concentration strand (nM)", default=25.0, minimum=0.01,
                  maximum=1_000_000.0, level="advanced",
                  help="Default 25/25 nM equals 50 nM total oligo (Primer3 convention)"),
            Param("dnac2_nm", "float", label="Lower-concentration strand (nM)", default=25.0, minimum=0.0,
                  maximum=1_000_000.0, level="advanced"),
            Param("max_tm_diff_c", "float", label="Maximum pair Tm difference (°C)", default=5.0, minimum=0.0,
                  maximum=50.0, level="standard", help="Advisory limit for |Tm(forward) - Tm(reverse)|"),
            Param("selfcomp", "boolean", label="Self-complementary primer (symmetry correction)", default=False,
                  level="advanced", help="Applies the symmetry correction and k = dnac1; default matches "
                                          "Tm_NN(selfcomp=False)"),
        ],
        outputs=[{"name": "result.json", "format": "json", "description": "Tm, GC and pair Tm difference"}],
        resources={"timeout_s": 30, "max_input_mb": 1, "cpu": "low"},
        groups=["nucleotide"],
        status={"tm": "validated against Biopython MeltingTemp.Tm_NN within 0.05 °C",
                "pair": "Tm difference only; no dimer, hairpin or amplicon evaluation"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        text = inputs.get("primers")
        if not isinstance(text, str) or not text.strip():
            raise ToolError("invalid_input", "input 'primers' (one or two DNA primers) is required", "primers")
        parse_conditions(params)
        records = parse_primers(text)
        fasta = "".join(f">{r['name']}\n{r['sequence']}\n" for r in records)
        return {"primers": fasta}, []

    def run(self, params: dict, inputs: dict) -> dict:
        return analyse(inputs.get("primers", ""), params)

    def evidence_results(self, result: dict) -> list:
        out = []
        for p in result["primers"]:
            subject = f"{p['name']} ({p['length_nt']} nt, {p['role']})"
            out.append({"name": "tm_c", "value": p["tm_c"], "unit": "°C", "subject": subject})
            out.append({"name": "gc_percent", "value": p["gc_percent"], "unit": "percent", "subject": subject})
        pair = result.get("pair")
        if pair:
            out.append({"name": "pair_tm_diff_c", "value": pair["tm_diff_c"], "unit": "°C",
                        "subject": "forward vs reverse primer Tm difference"})
            out.append({"name": "pair_within_tm_diff", "value": pair["within_tm_diff"], "unit": None,
                        "subject": f"limit {pair['max_tm_diff_c']} °C (advisory)"})
        return out

    def table(self, result: dict) -> tuple[list, list]:
        head = ["primer", "role", "name", "sequence", "length_nt", "gc_percent", "tm_c", "delta_h_kcal",
                "delta_s_cal", "salt_correction_cal", "pair_within_tm_diff"]
        pair = result.get("pair")
        within = "" if not pair else str(pair["within_tm_diff"])
        rows = [[p["id"], p["role"], p["name"], p["sequence"], p["length_nt"], p["gc_percent"], p["tm_c"],
                 p["delta_h_kcal"], p["delta_s_cal"], p["salt_correction_cal"], within] for p in result["primers"]]
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 24.0 + len(inputs.get("primers", "")) * 4 / 2**20


TOOL = PrimerTool()
