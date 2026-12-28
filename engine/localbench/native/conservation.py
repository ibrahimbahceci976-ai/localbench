"""AMAS physico-chemical conservation per alignment column (independent implementation).

Method (Livingstone & Barton 1993, CABIOS 9:745; property sets after Taylor 1986, J. Theor. Biol. 119:205)
---------------------------------------------------------------------------------------------------------
For each column, every residue type occurring in more than ``threshold`` % of the sequences (integer
arithmetic: count > 3 * n // 100), plus the gap symbol if gaps exceed the same count, votes on ten
properties (hydrophobic, polar, small, positive, negative, charged, aromatic, aliphatic, tiny, proline).
A property is conserved when all voters agree on it. The column score is the number of conserved
properties (0-10). Score 10 is shown as ``*`` when all non-gap characters are identical and ``+``
otherwise. Columns whose gap percentage is not below ``max_gap_pct`` are not scored (``-``).

Residue handling (established by executing Jalview 2.11.5.3, not from its source):
letters are upper-cased; the 20 amino acids vote with their own properties; Z, J, O, U, X and ``*`` vote
as the gap symbol; ``-`` and ``.`` are gaps. B keeps its identity but has no row in the property table:
B votes after the standard residues, so when another residue type also votes, B makes every property
non-conserved (score 0); when B is the first voter it takes the gap row ("has every property"). The gap percentage and the "identical" test use the raw characters
(so X counts as a residue there). Sequences shorter than the alignment count as gaps past their end.
Validated against Jalview 2.11.5.3 (``references/golden/native/conservation_jalview.json``). No Jalview
code is included; the property table is factual data (``data/amas_properties.json``).
"""
from __future__ import annotations

import json
import pathlib
import re

from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError

DATA = pathlib.Path(__file__).with_name("data") / "amas_properties.json"
PROPERTIES: dict[str, dict[str, int]] = json.loads(DATA.read_text(encoding="utf-8"))["properties"]
PROPERTY_NAMES = list(PROPERTIES)
GAPS = set("-.")
VOTING = set("ACDEFGHIKLMNPQRSTVWY") | {"B"}      # residues that keep their identity (Jalview aaIndex <= 20)
ALPHABET = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ*") | GAPS
THRESHOLD_PCT = 3
MAX_SEQUENCES = 5000
MAX_CELLS = 5_000_000


def _canon(c: str) -> str:
    return c if c in VOTING else "-"


def column_scores(seqs: list[str], max_gap_pct: float = 25.0, threshold_pct: int = THRESHOLD_PCT) -> list[dict]:
    """Per-column AMAS result: symbol, score (None if not scored), conserved properties, counts."""
    if not seqs:
        raise ToolError("invalid_input", "alignment is empty", "alignment")
    seqs = [s.upper() for s in seqs]
    n = len(seqs)
    width = max(len(s) for s in seqs)
    thresh = threshold_pct * n // 100
    out = []
    for col in range(width):
        raw = [s[col] if col < len(s) else "-" for s in seqs]
        counts: dict[str, int] = {}
        gaps_canon = 0
        for c in raw:
            k = "-" if c in GAPS else _canon(c)
            if k == "-":
                gaps_canon += 1
            else:
                counts[k] = counts.get(k, 0) + 1
        # voting order: standard residues, then B, then the gap symbol (order only matters for B, see below)
        voters = [r for r, k in sorted(counts.items(), key=lambda x: (x[0] == "B", x[0])) if k > thresh]
        voters += ["-"] if gaps_canon > thresh else []
        state: dict[str, int] = {}
        for res in voters:
            for p, table in PROPERTIES.items():
                v = table.get(res)              # None for B: it has no row in the property table
                if p not in state:
                    state[p] = table["-"] if v is None else v
                elif state[p] != -1 and state[p] != v:
                    state[p] = -1               # a None voter after another voter disagrees with everything
        gap_raw = sum(1 for c in raw if c in GAPS)
        gap_pct = gap_raw * 100.0 / n
        residues = [c for c in raw if c not in GAPS]
        identical = len(set(residues)) <= 1
        if max_gap_pct > gap_pct:
            conserved = {p: v for p, v in state.items() if v != -1}
            score = len(conserved)
            symbol = str(score) if score < 10 else ("*" if identical else "+")
        else:
            conserved, score, symbol = {}, None, "-"
        out.append({"column": col + 1, "symbol": symbol, "score": score, "identical": identical and bool(residues),
                    "gap_pct": round(gap_pct, 4), "residues": len(residues),
                    "conserved_properties": {p: conserved[p] for p in PROPERTY_NAMES if p in conserved}})
    return out


def consensus_symbols(seqs: list[str], max_gap_pct: float = 25.0) -> str:
    return "".join(c["symbol"] for c in column_scores(seqs, max_gap_pct))


def parse_alignment(text: str) -> tuple[list[tuple[str, str]], list[str]]:
    """Aligned FASTA (gaps '-' or '.'); returns (records, warnings). Whitespace and digits inside sequences
    are ignored, as in the sequence tools."""
    text = (text or "").lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ToolError("invalid_input", "alignment is empty", "alignment")
    if not text.lstrip().startswith(">"):
        raise ToolError("invalid_input", "alignment must be aligned FASTA (records starting with '>')", "alignment")
    recs, name, buf = [], None, []
    for line in text.split("\n"):
        if line.startswith(">"):
            if name is not None:
                recs.append((name, "".join(buf)))
            name, buf = line[1:].strip() or f"seq{len(recs) + 1}", []
        else:
            buf.append(re.sub(r"[\s\d]", "", line))
    if name is not None:
        recs.append((name, "".join(buf)))
    warnings = []
    if len(recs) > MAX_SEQUENCES:
        raise ToolError("resource", f"too many sequences (> {MAX_SEQUENCES})", "alignment")
    for nm, s in recs:
        if not s:
            raise ToolError("invalid_input", f"sequence '{nm}' is empty", "alignment")
        bad = sorted(set(s.upper()) - ALPHABET)
        if bad:
            raise ToolError("invalid_input", f"sequence '{nm}' contains invalid characters: {''.join(bad)}",
                            "alignment")
    widths = {len(s) for _, s in recs}
    if len(widths) > 1:
        warnings.append(f"sequences have different lengths ({min(widths)}-{max(widths)}); positions past the end "
                        "of a shorter sequence count as gaps")
    if max(widths) * len(recs) > MAX_CELLS:
        raise ToolError("resource", f"alignment larger than {MAX_CELLS:,} cells", "alignment")
    if all(not (set(s.upper()) & GAPS) for _, s in recs) and len(widths) > 1:
        warnings.append("no gap characters found: is this really an alignment?")
    amb = sum(sum(s.upper().count(c) for c in "BZJXOU*") for _, s in recs)
    if amb:
        warnings.append(f"{amb} ambiguous/non-standard symbol(s) (B Z J X O U *): B votes with gap-like "
                        "properties, the others are treated as gaps when voting")
    if len(recs) < 2:
        warnings.append("a single sequence: every scored column is trivially conserved")
    return recs, warnings


class ConservationTool(NativeTool):
    method = "AMAS physico-chemical property conservation (Livingstone & Barton 1993), Jalview-compatible"
    references = ["Livingstone CD, Barton GJ (1993) Protein sequence alignments: a strategy for the hierarchical "
                  "analysis of residue conservation. CABIOS 9(6):745-756.",
                  "Taylor WR (1986) The classification of amino acid conservation. J. Theor. Biol. 119:205-218.",
                  "Jalview 2.11.5.3 (GPLv3): behaviour reference, executed as oracle; no code included."]
    validation = {"oracle": "Jalview 2.11.5.3 jalview.analysis.Conservation executed",
                  "golden": "references/golden/native/conservation_jalview.json",
                  "test": "tests/test_native_conservation.py"}
    spec = ToolSpec(
        id="native.conservation", name="conservation", version="1.0.0", suite="LocalBench native",
        purpose="Score physico-chemical conservation of each column of a protein alignment (AMAS)",
        backend="python:localbench.native.conservation",
        params=[
            Param("alignment", "alignment", label="Protein alignment (aligned FASTA)", required=True,
                  level="parameter", seq_type="protein", multiple=True, formats=["fasta"]),
            Param("max_gap_pct", "integer", label="Maximum gaps per column (%)", default=25, minimum=0, maximum=100,
                  level="standard", help="Columns with this many gaps or more are not scored (Jalview default 25)"),
        ],
        outputs=[{"name": "result.json", "format": "json", "description": "per-column symbol, score, properties"}],
        resources={"timeout_s": 120, "max_input_mb": 20, "cpu": "low"},
        groups=["alignment"],
        status={"column_scores": "validated against Jalview 2.11.5.3"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        text = inputs.get("alignment")
        if not isinstance(text, str) or not text.strip():
            raise ToolError("invalid_input", "input 'alignment' (aligned FASTA) is required", "alignment")
        recs, warnings = parse_alignment(text)
        norm = "".join(f">{n}\n{s}\n" for n, s in recs)
        return {"alignment": norm}, warnings

    def run(self, params: dict, inputs: dict) -> dict:
        recs, warnings = parse_alignment(inputs["alignment"])
        mg = params.get("max_gap_pct", 25)
        cols = column_scores([s for _, s in recs], float(mg))
        scored = [c["score"] for c in cols if c["score"] is not None]
        return {"symbols": "".join(c["symbol"] for c in cols), "columns": cols,
                "n_sequences": len(recs), "n_columns": len(cols), "n_scored": len(scored),
                "mean_score": round(sum(scored) / len(scored), 4) if scored else None,
                "fully_conserved_columns": sum(1 for c in cols if c["symbol"] == "*"),
                "property_names": PROPERTY_NAMES, "max_gap_pct": mg, "threshold_pct": THRESHOLD_PCT,
                "score_scale": "0-10 = number of conserved properties; 10 shown as '*' (identical residues) or '+'",
                "warnings": warnings}

    def evidence_results(self, result: dict) -> list:
        s = f"{result['n_sequences']} sequences x {result['n_columns']} columns"
        return [{"name": "consensus_symbols", "value": result["symbols"], "unit": None, "subject": s},
                {"name": "mean_score", "value": result["mean_score"], "unit": "properties", "subject": s},
                {"name": "scored_columns", "value": result["n_scored"], "unit": "columns", "subject": s},
                {"name": "fully_conserved_columns", "value": result["fully_conserved_columns"], "unit": "columns",
                 "subject": s}]

    def table(self, result: dict) -> tuple[list, list]:
        head = ["column", "symbol", "score", "identical", "gap_pct", "residues"] + PROPERTY_NAMES
        rows = [[c["column"], c["symbol"], "" if c["score"] is None else c["score"], c["identical"], c["gap_pct"],
                 c["residues"]] + [c["conserved_properties"].get(p, "") for p in PROPERTY_NAMES]
                for c in result["columns"]]
        return head, rows


TOOL = ConservationTool()
