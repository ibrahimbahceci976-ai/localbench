"""Codon optimisation and codon usage (CAI) analysis using DNA Chisel (MIT) and python_codon_tables (CC0-1.0).

Everything runs offline using only the local codon tables bundled in ``python_codon_tables``. No network
request or TaxID download is ever performed.

Method
------
* **CAI (Sharp & Li, 1987):** for each synonymous codon ``i`` of an amino acid, relative adaptiveness is
  ``w_i = f_i / max_j(f_j)`` from the selected host organism's codon usage table. Following Sharp & Li (1987),
  CAI is the geometric mean of ``w_k`` across all codons encoding multi-codon amino acids (excluding single-codon
  Met ``ATG``, Trp ``TGG``, and stop codons ``TAA/TAG/TGA``).
* **Optimisation (DNA Chisel, Zulkower & Rosser, 2020):** solves hard constraints first
  (``EnforceTranslation``, global/windowed ``EnforceGCContent``, ``AvoidPattern`` on both strands for forbidden
  restriction sites and homopolymer runs) and then optimises ``CodonOptimize`` with either
  ``use_best_codon`` (maximises CAI) or ``match_codon_usage`` (matches target host distribution).
* **Independent verification:** after optimisation, the resulting DNA is translated with this module's own
  NCBI Standard Genetic Code (Table 1) translator and verified to match the input translation character-for-character.
* **Determinism:** ``numpy.random`` and Python ``random`` states are seeded under a module lock and restored
  after every run so identical ``(sequence, params, seed)`` always produce the exact same sequence.
"""
from __future__ import annotations

import copy
import math
import random
import re
import threading
from typing import Any

# Optional dependencies (dnachisel, numpy, python_codon_tables) are imported lazily via _load_deps()
# so the standard-library core server, portable zip, and Docker image always start cleanly without them.

from ..registry.schema import Param, ToolSpec
from . import restriction
from .base import NativeTool, ToolError

BASES = frozenset("ACGT")
_COMPLEMENT = str.maketrans("ACGT", "TGCA")
_IUPAC_COMP = str.maketrans("ACGTRYSWKMBDHVN", "TGCAYRSWMKVHDBN")
_IUPAC_RE = {
    "A": "A", "C": "C", "G": "G", "T": "T",
    "R": "[AG]", "Y": "[CT]", "S": "[GC]", "W": "[AT]",
    "K": "[GT]", "M": "[AC]", "B": "[CGT]", "D": "[AGT]",
    "H": "[ACT]", "V": "[ACG]", "N": "[ACGT]",
}
STOP_CODONS = frozenset({"TAA", "TAG", "TGA"})
MIN_CDS_NT = 9
MAX_CDS_NT = 30_000
MAX_ENZYMES = 20
RARE_FREQ_THRESHOLD = 0.10

# NCBI Standard Genetic Code (Translation Table 1) for independent verification.
GENETIC_CODE_1: dict[str, str] = {
    "TTT": "F", "TTC": "F", "TTA": "L", "TTG": "L",
    "TCT": "S", "TCC": "S", "TCA": "S", "TCG": "S",
    "TAT": "Y", "TAC": "Y", "TAA": "*", "TAG": "*",
    "TGT": "C", "TGC": "C", "TGA": "*", "TGG": "W",
    "CTT": "L", "CTC": "L", "CTA": "L", "CTG": "L",
    "CCT": "P", "CCC": "P", "CCA": "P", "CCG": "P",
    "CAT": "H", "CAC": "H", "CAA": "Q", "CAG": "Q",
    "CGT": "R", "CGC": "R", "CGA": "R", "CGG": "R",
    "ATT": "I", "ATC": "I", "ATA": "I", "ATG": "M",
    "ACT": "T", "ACC": "T", "ACA": "T", "ACG": "T",
    "AAT": "N", "AAC": "N", "AAA": "K", "AAG": "K",
    "AGT": "S", "AGC": "S", "AGA": "R", "AGG": "R",
    "GTT": "V", "GTC": "V", "GTA": "V", "GTG": "V",
    "GCT": "A", "GCC": "A", "GCA": "A", "GCG": "A",
    "GAT": "D", "GAC": "D", "GAA": "E", "GAG": "E",
    "GGT": "G", "GGC": "G", "GGA": "G", "GGG": "G",
}

# Whitelist of locally bundled python_codon_tables tables (offline only, never fetched over the network).
HOST_ORGANISMS: tuple[dict[str, str], ...] = (
    {"id": "e_coli_316407", "name": "Escherichia coli (K-12)", "short": "E. coli", "taxid": "316407",
     "group": "Bakteri"},
    {"id": "s_cerevisiae_4932", "name": "Saccharomyces cerevisiae", "short": "S. cerevisiae (maya)", "taxid": "4932",
     "group": "Maya"},
    {"id": "h_sapiens_9606", "name": "Homo sapiens", "short": "H. sapiens (insan)", "taxid": "9606",
     "group": "Memeli"},
    {"id": "m_musculus_10090", "name": "Mus musculus", "short": "M. musculus (fare)", "taxid": "10090",
     "group": "Memeli"},
    {"id": "m_musculus_domesticus_10092", "name": "Mus musculus domesticus", "short": "M. m. domesticus",
     "taxid": "10092", "group": "Memeli"},
    {"id": "b_subtilis_1423", "name": "Bacillus subtilis", "short": "B. subtilis", "taxid": "1423",
     "group": "Bakteri"},
    {"id": "d_melanogaster_7227", "name": "Drosophila melanogaster", "short": "D. melanogaster", "taxid": "7227",
     "group": "Böcek"},
    {"id": "c_elegans_6239", "name": "Caenorhabditis elegans", "short": "C. elegans", "taxid": "6239",
     "group": "Nematod"},
    {"id": "g_gallus_9031", "name": "Gallus gallus", "short": "G. gallus (tavuk)", "taxid": "9031",
     "group": "Omurgalı"},
)
HOST_BY_ID: dict[str, dict[str, str]] = {h["id"]: h for h in HOST_ORGANISMS}
METHODS: tuple[str, ...] = ("use_best_codon", "match_codon_usage")
_ENZYME_BY_LOWER: dict[str, str] = {name.lower(): name for name in restriction.ENZYMES}
_RNG_LOCK = threading.Lock()


def _load_deps():
    """Lazily import optional codon-optimisation packages (dnachisel, numpy, python_codon_tables)."""
    missing: list[str] = []
    try:
        import dnachisel as dc
        from dnachisel.DnaOptimizationProblem import NoSolutionError
    except ImportError:
        dc = NoSolutionError = None
        missing.append("dnachisel")
    try:
        import numpy as np
    except ImportError:
        np = None
        missing.append("numpy")
    try:
        import python_codon_tables as pct
    except ImportError:
        pct = None
        missing.append("python_codon_tables")
    if missing:
        raise ToolError(
            "unavailable",
            f"Kodon optimizasyonu için isteğe bağlı paket(ler) kurulu değil: {', '.join(missing)}. "
            "Kurulum: pip install -r requirements-lib.txt (yalnız MIT/CC0/BSD paketler).",
        )
    return dc, NoSolutionError, np, pct


def dependencies_status() -> tuple[bool, str | None]:
    """Check whether optional codon-optimisation packages are importable without raising."""
    try:
        _load_deps()
        return True, None
    except ToolError as exc:
        return False, exc.message


def available_hosts() -> list[dict[str, str]]:
    """Return metadata for locally bundled offline host codon tables (empty if optional deps are missing)."""
    try:
        _, _, _, pct = _load_deps()
    except ToolError:
        return []
    bundled = set(pct.available_codon_tables_names)
    return [dict(h) for h in HOST_ORGANISMS if h["id"] in bundled]


def revcomp(seq: str) -> str:
    return seq.translate(_COMPLEMENT)[::-1]


def translate_cds(seq: str) -> str:
    """Translate a DNA coding sequence (multiple of 3, ACGT) using NCBI Standard Code (Table 1)."""
    if len(seq) % 3 != 0:
        raise ValueError("CDS length must be a multiple of 3")
    return "".join(GENETIC_CODE_1[seq[i:i + 3]] for i in range(0, len(seq), 3))


def parse_cds(text: str) -> tuple[str, str]:
    """Parse one DNA coding sequence (FASTA or plain ACGT) with strict frame and stop-codon validation."""
    if not isinstance(text, str) or not text.strip():
        raise ToolError("invalid_input", "Kodlama dizisi (CDS) boş olamaz.", "sequence")
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    name = "cds"
    parts: list[str] = []
    seen_header = False
    for ln in lines:
        if not ln:
            continue
        if ln.startswith(">"):
            if seen_header or parts:
                raise ToolError(
                    "invalid_input",
                    "Kodon optimizasyonu tek bir kodlama dizisi (CDS) alır; birden fazla FASTA kaydı verildi.",
                    "sequence",
                )
            hdr = ln[1:].strip()
            name = hdr.split()[0] if hdr else "cds"
            seen_header = True
            continue
        parts.append(re.sub(r"\s+", "", ln))
    seq = "".join(parts).upper()
    if not seq:
        raise ToolError("invalid_input", "FASTA başlığı altında geçerli DNA dizisi bulunamadı.", "sequence")
    bad = sorted(set(seq) - BASES)
    if bad:
        hint = " (RNA 'U' bazlarını 'T' olarak girin)" if "U" in bad else ""
        raise ToolError(
            "invalid_input",
            f"Kodlama dizisinde geçersiz karakter(ler) var: {''.join(bad[:12])}; yalnız A, C, G, T kabul edilir{hint}.",
            "sequence",
        )
    if len(seq) < MIN_CDS_NT:
        raise ToolError(
            "invalid_input",
            f"Kodlama dizisi çok kısa ({len(seq)} nt); en az {MIN_CDS_NT} nt (3 kodon) gerekir.",
            "sequence",
        )
    if len(seq) > MAX_CDS_NT:
        raise ToolError(
            "invalid_input",
            f"Kodlama dizisi çok uzun ({len(seq)} nt); üst sınır {MAX_CDS_NT} nt (10.000 kodon).",
            "sequence",
        )
    if len(seq) % 3 != 0:
        raise ToolError(
            "invalid_input",
            f"Kodlama dizisi (CDS) uzunluğu 3'ün tam katı olmalıdır (verilen: {len(seq)} nt, kalan: {len(seq) % 3}). "
            "Sessiz kesme yapılmaz.",
            "sequence",
        )
    n_codons = len(seq) // 3
    for idx in range(n_codons - 1):
        cod = seq[idx * 3: idx * 3 + 3]
        if cod in STOP_CODONS:
            raise ToolError(
                "invalid_input",
                f"Dizinin iç konumunda (kodon #{idx + 1}, baz {idx * 3 + 1}..{idx * 3 + 3}) erken durdurma "
                f"kodonu ({cod}) bulundu. Yalnız kesintisiz tek okuma çerçevesi (CDS) optimize edilir.",
                "sequence",
            )
    return name, seq


def parse_avoid_enzymes(raw: Any) -> list[str]:
    """Parse and validate comma/whitespace-separated enzyme names against native.restriction.ENZYMES."""
    if raw is None:
        return []
    if isinstance(raw, list):
        tokens = [str(x).strip() for x in raw]
    elif isinstance(raw, str):
        tokens = [x.strip() for x in re.split(r"[,;\s]+", raw) if x.strip()]
    else:
        raise ToolError("invalid_parameter", "'avoid_enzymes' virgülle ayrılmış enzim adları olmalı.", "avoid_enzymes")
    out: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        if not tok:
            continue
        canonical = _ENZYME_BY_LOWER.get(tok.lower())
        if not canonical:
            raise ToolError(
                "invalid_parameter",
                f"Bilinmeyen kısıtlama enzimi: '{tok}'. Katalogdaki 78 enzimden seçim yapın (ör. EcoRI, BamHI, BsaI).",
                "avoid_enzymes",
            )
        if canonical not in seen:
            seen.add(canonical)
            out.append(canonical)
    if len(out) > MAX_ENZYMES:
        raise ToolError(
            "invalid_parameter",
            f"En fazla {MAX_ENZYMES} yasaklı enzim seçilebilir (verilen: {len(out)}).",
            "avoid_enzymes",
        )
    return out


def _as_float(val: Any, field: str, lo: float, hi: float) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ToolError("invalid_parameter", f"'{field}' geçerli bir sayı olmalı.", field)
    v = float(val)
    if not math.isfinite(v) or v < lo or v > hi:
        raise ToolError("invalid_parameter", f"'{field}' {lo} ile {hi} arasında olmalı (verilen: {val}).", field)
    return v


def _as_int(val: Any, field: str, lo: int, hi: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ToolError("invalid_parameter", f"'{field}' tam sayı olmalı.", field)
    if val < lo or val > hi:
        raise ToolError("invalid_parameter", f"'{field}' {lo} ile {hi} arasında olmalı (verilen: {val}).", field)
    return val


def load_local_codon_table(host_id: str) -> dict[str, dict[str, float]]:
    """Load a bundled codon usage table strictly from local python_codon_tables (never touches the network)."""
    _, _, _, pct = _load_deps()
    if host_id not in HOST_BY_ID or host_id not in pct.available_codon_tables_names:
        raise ToolError("invalid_parameter", f"Desteklenmeyen yerel konak tablosu: '{host_id}'.", "host")
    return copy.deepcopy(pct.get_codons_table(host_id))


def codon_weights(table: dict[str, dict[str, float]]) -> dict[str, float]:
    """Sharp & Li (1987) relative adaptiveness w_i = f_i / max_j(f_j) per synonymous codon."""
    weights: dict[str, float] = {}
    for aa, codons in table.items():
        if not codons:
            continue
        max_f = max(codons.values()) or 1.0
        for cod, freq in codons.items():
            weights[cod] = max(freq / max_f, 1e-6)
    return weights


def compute_cai(seq: str, table: dict[str, dict[str, float]]) -> float:
    """Compute Codon Adaptation Index (Sharp & Li, 1987): geometric mean of w_i over multi-codon amino acids."""
    weights = codon_weights(table)
    log_sum = 0.0
    n = 0
    for i in range(0, len(seq), 3):
        cod = seq[i:i + 3]
        aa = GENETIC_CODE_1[cod]
        if aa in ("M", "W", "*"):
            continue
        log_sum += math.log(weights.get(cod, 1e-6))
        n += 1
    if n == 0:
        return 1.0
    return round(math.exp(log_sum / n), 4)


def gc_stats(seq: str, window: int) -> tuple[float, float | None, float | None]:
    """Return (global_gc_pct, min_window_gc_pct, max_window_gc_pct)."""
    if not seq:
        return 0.0, None, None
    global_gc = round(100.0 * sum(1 for c in seq if c in ("G", "C")) / len(seq), 2)
    if window <= 0 or len(seq) < window:
        return global_gc, None, None
    cur = sum(1 for c in seq[:window] if c in ("G", "C"))
    lo = hi = cur
    for i in range(window, len(seq)):
        cur += (1 if seq[i] in ("G", "C") else 0) - (1 if seq[i - window] in ("G", "C") else 0)
        if cur < lo:
            lo = cur
        if cur > hi:
            hi = cur
    return global_gc, round(100.0 * lo / window, 2), round(100.0 * hi / window, 2)


def max_homopolymer_run(seq: str) -> int:
    best = cur = 0
    prev = ""
    for ch in seq:
        if ch == prev:
            cur += 1
        else:
            prev, cur = ch, 1
        if cur > best:
            best = cur
    return best


def _iupac_revcomp(site: str) -> str:
    return site.translate(_IUPAC_COMP)[::-1]


def _count_overlapping(seq: str, motif: str) -> int:
    if set(motif) <= BASES:
        count = 0
        start = 0
        while True:
            idx = seq.find(motif, start)
            if idx < 0:
                break
            count += 1
            start = idx + 1
        return count
    pattern = "".join(_IUPAC_RE[ch] for ch in motif)
    return sum(1 for _ in re.finditer(f"(?={pattern})", seq))


def count_enzyme_sites(seq: str, enzymes: list[str]) -> dict[str, int]:
    """Count occurrences of each enzyme's recognition site (IUPAC-aware, both strands for non-palindromic sites)."""
    out: dict[str, int] = {}
    for name in enzymes:
        site = restriction.ENZYMES[name]["site"]
        rc = _iupac_revcomp(site)
        hits = _count_overlapping(seq, site)
        if rc != site:
            hits += _count_overlapping(seq, rc)
        out[name] = hits
    return out


def _rare_codons(seq: str, table: dict[str, dict[str, float]]) -> tuple[int, float]:
    n_coding = 0
    rare = 0
    for i in range(0, len(seq), 3):
        cod = seq[i:i + 3]
        aa = GENETIC_CODE_1[cod]
        if aa == "*":
            continue
        n_coding += 1
        if len(table.get(aa, {})) > 1 and table[aa].get(cod, 0.0) < RARE_FREQ_THRESHOLD:
            rare += 1
    pct_val = round(100.0 * rare / n_coding, 2) if n_coding else 0.0
    return rare, pct_val


def _seq_metrics(seq: str, table: dict[str, dict[str, float]], window: int, enzymes: list[str]) -> dict[str, Any]:
    gc_pct, wmin, wmax = gc_stats(seq, window)
    rare_n, rare_pct = _rare_codons(seq, table)
    sites = count_enzyme_sites(seq, enzymes)
    return {
        "cai": compute_cai(seq, table),
        "gc_pct": gc_pct,
        "min_gc_window_pct": wmin,
        "max_gc_window_pct": wmax,
        "rare_codon_count": rare_n,
        "rare_codon_pct": rare_pct,
        "max_homopolymer_run": max_homopolymer_run(seq),
        "forbidden_sites": sites,
        "forbidden_site_total": sum(sites.values()),
    }


def _codon_usage_rows(orig: str, opt: str, table: dict[str, dict[str, float]]) -> list[dict[str, Any]]:
    weights = codon_weights(table)
    before: dict[str, int] = {}
    after: dict[str, int] = {}
    for i in range(0, len(orig), 3):
        c1, c2 = orig[i:i + 3], opt[i:i + 3]
        before[c1] = before.get(c1, 0) + 1
        after[c2] = after.get(c2, 0) + 1
    used = sorted(set(before) | set(after), key=lambda c: (GENETIC_CODE_1[c], -table.get(GENETIC_CODE_1[c], {}).get(c, 0.0), c))
    rows: list[dict[str, Any]] = []
    for cod in used:
        aa = GENETIC_CODE_1[cod]
        b = before.get(cod, 0)
        a = after.get(cod, 0)
        rows.append({
            "aa": aa,
            "codon": cod,
            "weight": round(weights.get(cod, 0.0), 3),
            "host_freq": round(table.get(aa, {}).get(cod, 0.0), 3),
            "before_count": b,
            "after_count": a,
            "delta": a - b,
        })
    return rows


def to_fasta(name: str, seq: str, width: int = 70) -> str:
    safe_name = re.sub(r"[\r\n]+", " ", (name or "cds_opt").strip()) or "cds_opt"
    wrapped = "\n".join(seq[i:i + width] for i in range(0, len(seq), width))
    return f">{safe_name}\n{wrapped}\n"


SPEC = ToolSpec(
    id="native.codon",
    name="codon",
    version="1.0.0",
    suite="LocalBench native",
    purpose="Offline codon optimisation (DNA Chisel MIT) and Sharp & Li (1987) CAI analysis across bundled host tables",
    backend="python:localbench.native.codon",
    params=[
        Param("sequence", "sequence", label="Coding DNA sequence (CDS, FASTA or plain ACGT)", required=True,
              level="parameter", seq_type="nucleotide", formats=["fasta"],
              help="Single reading-frame CDS whose length is a multiple of 3 without internal stop codons"),
        Param("host", "choice", label="Target host organism", default="e_coli_316407", level="standard",
              choices=[[h["id"], h["name"]] for h in HOST_ORGANISMS],
              help="Locally bundled python_codon_tables (CC0-1.0) host table; offline only"),
        Param("method", "choice", label="Optimisation method", default="use_best_codon", level="standard",
              choices=[["use_best_codon", "En yüksek CAI (use_best_codon)"],
                       ["match_codon_usage", "Konak dağılımını eşle (match_codon_usage)"]],
              help="use_best_codon maximises CAI; match_codon_usage matches target host codon distribution"),
        Param("gc_min", "float", label="Minimum GC fraction", default=0.35, minimum=0.15, maximum=0.85,
              level="standard", help="Minimum GC fraction (0.15–0.85)"),
        Param("gc_max", "float", label="Maximum GC fraction", default=0.65, minimum=0.15, maximum=0.85,
              level="standard", help="Maximum GC fraction (0.15–0.85)"),
        Param("gc_window", "integer", label="GC sliding window (nt)", default=50, minimum=0, maximum=500,
              level="additional", help="Window size in nt for local GC bounds; 0 disables windowed GC check"),
        Param("avoid_enzymes", "string", label="Avoid restriction sites", default="EcoRI,BamHI,HindIII,BsaI",
              level="standard", help="Comma-separated restriction enzymes from native.restriction (max 20)"),
        Param("max_homopolymer", "integer", label="Max homopolymer run", default=5, minimum=0, maximum=12,
              level="additional", help="Maximum allowed consecutive identical bases (0 = off, or 4–12)"),
        Param("seed", "integer", label="Random seed", default=42, minimum=0, maximum=2_147_483_647,
              level="advanced", help="Deterministic seed for reproducible optimisation"),
    ],
    outputs=[
        {"name": "result.json", "format": "json", "description": "CAI, GC%, codon usage and optimised sequence"},
        {"name": "optimized.fasta", "format": "fasta", "description": "Optimised CDS in FASTA format"},
    ],
    resources={"timeout_s": 60, "max_input_mb": 5, "cpu": "low"},
    groups=["nucleotide"],
    status={"method": "DNA Chisel 3.2 (MIT) + python_codon_tables (CC0-1.0); translation verified against NCBI Table 1"},
)


class CodonTool(NativeTool):
    spec = SPEC
    method = (
        "Offline synonymous codon optimisation via DNA Chisel (MIT) over locally bundled python_codon_tables "
        "(CC0-1.0) with hard translation preservation (NCBI Table 1), global/windowed GC bounds, dual-strand "
        "restriction-site and homopolymer avoidance, and independent Sharp & Li (1987) CAI scoring."
    )
    references = [
        "Sharp, P. M. & Li, W.-H. (1987). The codon adaptation index—a measure of directional synonymous codon "
        "usage bias, and its potential applications. Nucleic Acids Research, 15(3), 1281–1295. "
        "doi:10.1093/nar/15.3.1281",
        "Zulkower, V. & Rosser, S. (2020). DNA Chisel, a versatile sequence optimizer. Bioinformatics, "
        "36(16), 4508–4509. doi:10.1093/bioinformatics/btaa558",
        "Edinburgh Genome Foundry — python_codon_tables (CC0-1.0), locally bundled host codon usage tables.",
    ]
    validation = {
        "oracle": "Independent NCBI Table 1 translation check + Sharp & Li (1987) CAI + restriction.ENZYMES scan",
        # No frozen JSON: the oracle is cheap to recompute, so the expectations live in the test itself.
        "golden": "tests/test_codon.py",
        "test": "tests/test_codon.py",
    }

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        _load_deps()
        warnings: list[str] = []
        raw_seq = (inputs or {}).get("sequence", "")
        name, seq = parse_cds(raw_seq)

        host = str(params.get("host", "e_coli_316407") or "e_coli_316407").strip()
        load_local_codon_table(host)  # validates strictly against local bundled tables

        method = str(params.get("method", "use_best_codon") or "use_best_codon").strip()
        if method not in METHODS:
            raise ToolError("invalid_parameter", f"Geçersiz optimizasyon yöntemi: '{method}'.", "method")

        gc_min = _as_float(params.get("gc_min", 0.35), "gc_min", 0.15, 0.85)
        gc_max = _as_float(params.get("gc_max", 0.65), "gc_max", 0.15, 0.85)
        if gc_min >= gc_max or round(gc_max - gc_min, 6) < 0.05:
            raise ToolError(
                "invalid_parameter",
                f"GC aralığı geçersiz: gc_min ({gc_min:.2f}) < gc_max ({gc_max:.2f}) ve aralık en az 0,05 olmalı.",
                "gc_min",
            )

        gc_window = _as_int(params.get("gc_window", 50), "gc_window", 0, 500)
        if gc_window > 0 and gc_window < 15:
            raise ToolError("invalid_parameter", "gc_window 0 (kapalı) veya en az 15 nt olmalı.", "gc_window")
        if gc_window > len(seq):
            warnings.append(
                f"Dizi uzunluğu ({len(seq)} nt) GC penceresinden ({gc_window} nt) kısa; yalnız global GC% kısıtı uygulanacak."
            )

        max_hp = _as_int(params.get("max_homopolymer", 5), "max_homopolymer", 0, 12)
        if 0 < max_hp < 4:
            raise ToolError(
                "invalid_parameter",
                "max_homopolymer 0 (kapalı) veya 4–12 arasında olmalı (1–3 arası pek çok amino asit dizisi için çözümsüzdür).",
                "max_homopolymer",
            )

        _as_int(params.get("seed", 42), "seed", 0, 2_147_483_647)
        parse_avoid_enzymes(params.get("avoid_enzymes", "EcoRI,BamHI,HindIII,BsaI"))

        if not seq.startswith("ATG"):
            warnings.append(
                f"Dizi standart ATG başlangıç kodonu yerine '{seq[:3]}' ile başlıyor; çeviri 1. çerçevede korunur."
            )
        if seq[-3:] not in STOP_CODONS:
            warnings.append("Dizi durdurma kodonu (TAA/TAG/TGA) ile bitmiyor; kısmi CDS olarak optimize edilecek.")

        return {"sequence": to_fasta(name, seq)}, warnings

    def run(self, params: dict, inputs: dict) -> dict:
        dc, NoSolutionError, np, _ = _load_deps()
        name, orig_seq = parse_cds(inputs["sequence"])
        host = str(params.get("host", "e_coli_316407") or "e_coli_316407").strip()
        method = str(params.get("method", "use_best_codon") or "use_best_codon").strip()
        gc_min = _as_float(params.get("gc_min", 0.35), "gc_min", 0.15, 0.85)
        gc_max = _as_float(params.get("gc_max", 0.65), "gc_max", 0.15, 0.85)
        gc_window = _as_int(params.get("gc_window", 50), "gc_window", 0, 500)
        max_hp = _as_int(params.get("max_homopolymer", 5), "max_homopolymer", 0, 12)
        seed = _as_int(params.get("seed", 42), "seed", 0, 2_147_483_647)
        enzymes = parse_avoid_enzymes(params.get("avoid_enzymes", "EcoRI,BamHI,HindIII,BsaI"))

        table = load_local_codon_table(host)
        orig_protein = translate_cds(orig_seq)
        has_terminal_stop = orig_seq[-3:] in STOP_CODONS
        effective_window = gc_window if (gc_window > 0 and len(orig_seq) >= gc_window) else 0

        constraints: list[Any] = [dc.EnforceTranslation(genetic_table="Standard")]
        constraints.append(dc.EnforceGCContent(mini=gc_min, maxi=gc_max))
        if effective_window > 0:
            constraints.append(dc.EnforceGCContent(mini=gc_min, maxi=gc_max, window=effective_window))
        for enz in enzymes:
            site = restriction.ENZYMES[enz]["site"]
            constraints.append(dc.AvoidPattern(site, strand="both"))
        if max_hp >= 4:
            for base in ("A", "C", "G", "T"):
                constraints.append(dc.AvoidPattern(base * (max_hp + 1), strand="from_location"))

        objectives = [dc.CodonOptimize(codon_usage_table=copy.deepcopy(table), method=method)]

        with _RNG_LOCK:
            py_state = random.getstate()
            np_state = np.random.get_state()
            try:
                random.seed(seed)
                np.random.seed(seed)
                prob = dc.DnaOptimizationProblem(
                    sequence=orig_seq,
                    constraints=constraints,
                    objectives=objectives,
                    logger=None,
                )
                try:
                    prob.resolve_constraints()
                except NoSolutionError as exc:
                    raise ToolError(
                        "invalid_parameter",
                        "Seçilen kısıtlar bu protein dizisi için birlikte sağlanamadı "
                        "(GC% aralığı, yasaklı enzim siteleri veya homopolimer sınırı çok dar olabilir). "
                        "GC% aralığını genişletip veya bazı kısıtları gevşetip yeniden deneyin.",
                        "gc_min",
                    ) from exc
                prob.optimize()
                opt_seq = str(prob.sequence).upper()
                all_passed = bool(prob.all_constraints_pass())
            finally:
                random.setstate(py_state)
                np.random.set_state(np_state)

        opt_protein = translate_cds(opt_seq)
        if opt_protein != orig_protein:
            raise ToolError(
                "internal",
                "Bağımsız çeviri doğrulaması başarısız: optimize edilen dizinin protein çevirisi girdiyle uyuşmadı.",
            )

        before = _seq_metrics(orig_seq, table, effective_window, enzymes)
        after = _seq_metrics(opt_seq, table, effective_window, enzymes)

        n_codons = len(orig_seq) // 3
        changed_codons = sum(
            1 for i in range(0, len(orig_seq), 3) if orig_seq[i:i + 3] != opt_seq[i:i + 3]
        )
        changed_nt = sum(1 for a, b in zip(orig_seq, opt_seq) if a != b)
        avoided_summary = [
            {
                "name": enz,
                "site": restriction.ENZYMES[enz]["site"],
                "before_hits": before["forbidden_sites"][enz],
                "after_hits": after["forbidden_sites"][enz],
            }
            for enz in enzymes
        ]

        parts = host.split("_")
        host_slug = "_".join(parts[:-1]) if len(parts) > 1 and parts[-1].isdigit() else host
        opt_name = f"{name}_opt_{host_slug}"
        orig_stop = orig_seq[-3:] if has_terminal_stop else None
        opt_stop = opt_seq[-3:] if has_terminal_stop else None
        stop_codon_changed = bool(has_terminal_stop and orig_stop != opt_stop)
        return {
            "name": name,
            "optimized_name": opt_name,
            "host": host,
            "host_label": HOST_BY_ID[host]["name"],
            "method": method,
            "seed": seed,
            "gc_min": gc_min,
            "gc_max": gc_max,
            "gc_window": effective_window,
            "max_homopolymer": max_hp,
            "length_nt": len(orig_seq),
            "n_codons": n_codons,
            "has_terminal_stop": has_terminal_stop,
            "original_stop_codon": orig_stop,
            "optimized_stop_codon": opt_stop,
            "stop_codon_changed": stop_codon_changed,
            "protein_length": len(orig_protein.rstrip("*")),
            "translation_verified": True,
            "all_constraints_passed": all_passed,
            "original_sequence": orig_seq,
            "optimized_sequence": opt_seq,
            "optimized_fasta": to_fasta(opt_name, opt_seq),
            "protein_sequence": orig_protein,
            "before": before,
            "after": after,
            "diff": {
                "changed_codons": changed_codons,
                "changed_codons_pct": round(100.0 * changed_codons / n_codons, 2),
                "changed_nt": changed_nt,
                "changed_nt_pct": round(100.0 * changed_nt / len(orig_seq), 2),
                "cai_delta": round(after["cai"] - before["cai"], 4),
                "gc_delta": round(after["gc_pct"] - before["gc_pct"], 2),
                "sites_removed": before["forbidden_site_total"] - after["forbidden_site_total"],
            },
            "avoided_enzymes": avoided_summary,
            "codon_usage": _codon_usage_rows(orig_seq, opt_seq, table),
        }

    def evidence_results(self, result: dict) -> list:
        b = result.get("before") or {}
        a = result.get("after") or {}
        d = result.get("diff") or {}
        subj = result.get("name") or "cds"
        return [
            {"name": "cai_before", "value": b.get("cai"), "unit": "ratio", "subject": subj},
            {"name": "cai_after", "value": a.get("cai"), "unit": "ratio", "subject": subj},
            {"name": "gc_before_pct", "value": b.get("gc_pct"), "unit": "%", "subject": subj},
            {"name": "gc_after_pct", "value": a.get("gc_pct"), "unit": "%", "subject": subj},
            {"name": "changed_codons_pct", "value": d.get("changed_codons_pct"), "unit": "%", "subject": subj},
            {"name": "forbidden_sites_removed", "value": d.get("sites_removed"), "unit": "count", "subject": subj},
            {"name": "translation_verified", "value": bool(result.get("translation_verified")), "unit": "bool",
             "subject": subj},
        ]

    def files(self, params: dict, inputs: dict, result: dict) -> dict[str, str]:
        return {"optimized.fasta": result.get("optimized_fasta", "")}

    def table(self, result: dict) -> tuple[list, list]:
        header = ["aa", "codon", "weight_w", "host_freq", "before_count", "after_count", "delta"]
        rows = [
            [r["aa"], r["codon"], r["weight"], r["host_freq"], r["before_count"], r["after_count"], r["delta"]]
            for r in (result.get("codon_usage") or [])
        ]
        return header, rows


TOOL = CodonTool()
