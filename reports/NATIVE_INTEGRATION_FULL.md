# LocalBench native-tools integration: full output bundle
Generated for independent cross-review. Contents, in order: report; test runs; diff of every modified existing file; every new source, test, generator and data file verbatim; PyMOL golden summary table. `superpose_pymol.json` is summarised (sha256 `b42b1700d0e10c4f48b069da8f26fb4a09a031529d3bba1edb5d86daebf43a95`).
Note: `research/state.db` (tracked SQLite file) was modified by the test runs (pre-existing server tests write to it); it is not part of this change.


---

## TEST RUN: full suite

```text
........................................................................ [ 92%]
.............................                                            [100%]
388 passed, 1 skipped in 30.26s
```

---

## TEST RUN: native tests only

```text
........................................................................ [ 79%]
.........................................................                [100%]
273 passed in 4.35s
```

---

## FILE: reports/NATIVE_TOOLS.md

### Native tools: superposition/RMSD and AMAS conservation

Date: 2026-12-06 · Branch: `gece/2026-12-06-rea-next` · Source: reports and validation evidence under `REA-Research/`.
The new tools use only the Python standard library. No decompiled code and no third-party source code was added
to the product. PyMOL and Jalview were run only as **oracles**, that is during validation, outside the product.

#### 1. Features added

| Tool | Id | Method | Validation oracle |
|---|---|---|---|
| Structure superposition + RMSD | `native.superpose` | Horn unit-quaternion least squares, Jacobi eigenvalue solver; PyMOL's `align`/`fit` outlier-rejection loop (distance/RMSD > cutoff) | PyMOL open-source 3.1.0 `_cmd.pyd`, run headless |
| AMAS conservation | `native.conservation` | Livingstone & Barton (1993), 10 physicochemical properties (Taylor 1986) | Jalview 2.11.5.3 `Conservation` class, jar executed |

**Superposition:**
- PDB and mmCIF input is read, only model 1 is used.
- Atom selection: CA, backbone, heavy atoms or all atoms. The chain can be selected.
- Atom matching: residue number + insertion code + atom name, or file order.
- altloc and HETATM are handled (the Ca²⁺ ion is excluded by default). A mutation warning is issued.
- Outputs: rotation and translation, per-pair distance, rejection log, `mobile_superposed.pdb`.
- Degenerate geometry (point, collinear, planar, 2 points, 180°) needs no special fallback path. The quaternion method produces no reflection and takes no matrix inverse. The degenerate case is also reported (`fitted_shape`) and a warning is shown to the user.

**Conservation:**
- Per column: symbol (`0-9`, `+`, `*`, `-`), score (0-10), conserved properties, gap percentage and identity.
- Gaps may be `-` or `.`. With sequences of different lengths, positions past the end of the shorter sequence count as gaps.
- Ambiguous residues are handled as in Jalview. The method note for B, Z, J, O, U, X and `*` is inside the module.

**Infrastructure (parts inspired by UGENE):**
- `localbench.native.registry`: the single place where tools are registered.
- The `NativeTool` contract: `prepare`, `run`, `files`, `evidence_results`, `table`, `estimate_mem_mb`.
- Typed error: `ToolError{code, message, field}`. Codes: `invalid_input`, `invalid_parameter`, `numerical`, `resource`, `internal`.
- Result envelope: `localbench.native-result 1.0.0`.
- `localbench.scheduler.ResourceGate`: CPU slot and memory budget enforcement. A job that could never fit fails immediately with a "resource" error instead of waiting.
- `JobManager` uses the same job path. The configuration hash is identical in Guided and Expert mode and also covers parameter defaults.
- Export (json/csv/html/zip) and the evidence record (`localbench.evidence`) support the native tools as well.

#### 2. Test results
- Total: **388 passed, 1 skipped.** Before the change there were 115 passing and 1 skipped test; all EMBOSS golden tests are preserved.
- `tests/test_native_superpose.py`, 145 tests:
  - 111 coordinate cases against PyMOL `fit`.
  - 19 cases against PyMOL `align` for a fractional cutoff.
  - 4 PDB structure cases.
  - Analytic properties: proper rotation, symmetry, minimality.
  - Error types, altloc/HETATM/mutation handling, mmCIF and PDB equivalence.
- `tests/test_native_conservation.py`: **104/104** Jalview cases match exactly. These include the 10 cases from the research (10/10 preserved), threshold boundaries, gap boundaries, B/Z/J/O/U/X/* and 40 random alignments.
- `tests/test_native_integration.py`, 13 tests:
  - The registry contract.
  - Job engine: defaults, byte-identical output for the same configuration, typed errors.
  - Resource gate: waiting, rejection, low memory.
  - HTTP endpoints, reproducible JSON/ZIP export.
  - `cross-checked` evidence record via the Biopython SVD cross-check.

#### 3. Numerical accuracy

**Superposition**, LocalBench against PyMOL 3.1.0, 129 runs in total:
- |ΔRMSD| at most **8.0e-5 Å**, median 4.0e-8 Å.
- Largest deviation in the transformed coordinates: 9.1e-5 Å.
- The largest differences appear in the case 1000 Å away from the origin. Since PyMOL stores coordinates as float32, this is expected.
- The rejection log, that is the number of atoms rejected in each cycle, is identical to PyMOL in every case.

**Conservation:** the symbol strings match exactly (104/104).

**Performance** (Python, single thread):

| Job | Time |
|---|---|
| Superposition, 1 000 atoms | 0.03 s |
| Superposition, 10 000 atoms, 5 cycles | 0.45 s |
| Conservation, 1 000 sequences × 1 000 columns | 0.67 s |

#### 4. Deviations found and documented
- **PyMOL 3.1.0 truncates the `fit`/`rms` cutoff to an integer.** In the source it is declared as `ExecutiveFit(..., int cutoff, ...)`, while `align` keeps the fractional value. This was also confirmed by running it: `fit(cutoff=1.5)` and `fit(cutoff=1.0)` give the same result. LocalBench uses the fractional value (`align` semantics). The tests compare the `fit` oracle at PyMOL's effective cutoff and the `align` oracle with the fractional cutoff.
- **Jalview's B residue:** the property table has no row for B, and B comes after the standard residues in the voting order. As a result, if another residue type sits next to B in a column, all properties count as "not conserved" and the score becomes 0. The bytecode (`recordConservation`, `ResidueCount.AAS`) and a 44-probe experiment confirmed this. The blind model in the research had missed this case (it showed a difference in 2/79 random cases). LocalBench behaves compatibly with Jalview and documents it.

#### 5. Remaining limitations
- The superposition is a rigid-body superposition. Sequence-based matching (the alignment step of PyMOL's `align`) and flexible alignment **were not added**: PyMOL's alignment scoring was not validated.
- Weighted fit was not added, because PyMOL's weighted path was not validated against an oracle.
- The native tools run inside a thread. A running job cannot be killed; cancellation is only effective before it starts. Runtime is kept under control by input limits: at most 500 000 atoms, at most 5 000 000 alignment cells.
- `mobile_superposed.pdb` is produced only for PDB input; mmCIF is not written.
- Jalview's "positive only" (posOrNeg) option and the numeric values of the consensus annotation (11/10) were not included because they were not validated.
- The independent cross-check for superposition covers only the final fit (Biopython SVD). The rejection loop is covered not by that check but by the release validation (PyMOL golden).
- Only the registry and the resource-semaphore idea were taken from UGENE. The plugin architecture and the thread-per-job model were deliberately not adopted (they would have been an unnecessary rewrite).

#### 6. Interfaces ready for UI development

The current UI was not changed. The `/api/tools` list keeps returning the EMBOSS tools as before.

| Endpoint | Description |
|---|---|
| `GET /api/tools/native` | ToolSpec + `method`, `references`, `validation`, `interface`. The parameters use the same schema as the EMBOSS tools (`label`, `level`, `default`, `minimum`/`maximum`, `choices`, `help`). |
| `GET /api/native/examples` | Ready-made synthetic inputs: helix, dimer, alignment. |
| `POST /api/jobs` | `{tool:"native.superpose", params:{...}, inputs:{mobile:"<PDB/mmCIF text>", target:"..."}}` or `{tool:"native.conservation", inputs:{alignment:"<aligned FASTA>"}}`. On error it returns 400: `{error, code, field}`. `field` is the name of the field the UI should flag. |
| `GET /api/jobs/<id>` | `results` is the `result` part of the result envelope. For superposition: `rmsd`, `n_atoms`, `n_pairs`, `rejections[]`, `rotation`, `translation`, `pairs[]{mobile,target,distance,kept}`, `fitted_shape`. For conservation: `symbols`, `columns[]{column,symbol,score,conserved_properties,gap_pct,identical}`. Plus `evidence` (the evidence record). |
| `GET /api/jobs/<id>/export/{json,csv,html,zip}` | Byte-identical files for the same configuration. |
| `GET /api/resources` | The state of the resource gate. |

For the Mol* viewer: `mobile_superposed.pdb` is a job output and the `pairs[].distance` field can be used to colour atoms.

#### 7. Reproduction
- The golden files are produced outside the product; PyMOL and Jalview are not LocalBench dependencies. Commands:

```
python -I validation/native/make_golden_superpose.py <REA-Research/validation/pymol>
python -I validation/native/make_golden_conservation.py <jalview-all-2.11.5.3-j1.8.jar> <jdk/bin>
```

- The SHA-256 values of the oracle binaries are stored inside the golden JSON files.
- Sample data is in the `examples/native/` folder. All of it is synthetic and can be regenerated with `python -m localbench.native.examples_data <directory>`.


---

## FILE: engine/localbench/native/__init__.py

```python
"""Native (in-process, standard-library) analysis tools. See base.py for the common contract."""
```

---

## FILE: engine/localbench/native/base.py

```python
"""Common contract for native (in-process, standard-library) analysis tools.

Every native tool exposes the same surface, so the job engine, exports, evidence records and a future
UI can treat them uniformly:

* ``spec``                       ToolSpec (same schema as EMBOSS tools; backend ``python:<module>``)
* ``prepare(params, inputs)``    validate + normalise inputs -> (inputs_text, warnings); raises ToolError
* ``run(params, inputs)``        -> result dict (JSON-serialisable, deterministic for identical inputs)
* ``evidence_results(result)``   -> [{"name","value","unit","subject"}] for localbench.evidence
* ``table(result)``              -> (header, rows) for CSV export
* ``estimate_mem_mb(inputs)``    rough working-set estimate used by the resource gate

Errors are ``ToolError(code, message, field)`` with a closed set of codes, so callers can map them to
HTTP status codes or UI messages without parsing text.
"""
from __future__ import annotations

from typing import Optional

from ..registry.schema import ToolSpec

ERROR_CODES = ("invalid_input", "invalid_parameter", "numerical", "resource", "internal")
RESULT_SCHEMA = "localbench.native-result"
RESULT_SCHEMA_VERSION = "1.0.0"


class ToolError(ValueError):
    """A user-facing, typed failure. Subclass of ValueError so existing 400-mapping keeps working."""

    def __init__(self, code: str, message: str, field: Optional[str] = None):
        if code not in ERROR_CODES:
            raise ValueError(f"unknown error code {code!r}")
        super().__init__(message)
        self.code, self.message, self.field = code, message, field

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "field": self.field}


class NativeTool:
    spec: ToolSpec
    method: str = ""
    references: list = []
    validation: dict = {}

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        raise NotImplementedError

    def run(self, params: dict, inputs: dict) -> dict:
        raise NotImplementedError

    def evidence_results(self, result: dict) -> list:
        return []

    def table(self, result: dict) -> tuple[list, list]:
        return [], []

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 32.0 + sum(len(v) for v in inputs.values()) * 20 / 2**20

    def envelope(self, params: dict, result: dict, warnings: list) -> dict:
        """The JSON written to result.json: identical for identical (params, inputs)."""
        return {"schema": RESULT_SCHEMA, "schema_version": RESULT_SCHEMA_VERSION, "tool": self.spec.id,
                "version": self.spec.version, "method": self.method, "references": list(self.references),
                "validation": dict(self.validation), "params": params, "warnings": list(warnings),
                "result": result}
```

---

## FILE: engine/localbench/native/conservation.py

```python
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
                  "golden": "references/golden/native/conservation_jalview.json"}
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
```

---

## FILE: engine/localbench/native/data/amas_properties.json

```json
{
 "description": "AMAS physico-chemical property table (Taylor 1986 Venn classification, as used by Livingstone & Barton 1993). 1 = residue has the property. '-' and '*' rows: gap / stop, treated as having every property. 'X' is listed for polar and hydrophobic only.",
 "provenance": "values read at runtime from jalview.schemes.ResidueProperties.propHash (Jalview 2.11.5.3) and checked against the 10-property scheme of Livingstone & Barton (1993); factual data, no code copied",
 "properties": {
  "hydrophobic": {
   "*": 1,
   "-": 1,
   "A": 1,
   "C": 1,
   "D": 0,
   "E": 0,
   "F": 1,
   "G": 1,
   "H": 1,
   "I": 1,
   "K": 1,
   "L": 1,
   "M": 1,
   "N": 0,
   "P": 0,
   "Q": 0,
   "R": 0,
   "S": 0,
   "T": 1,
   "V": 1,
   "W": 1,
   "X": 1,
   "Y": 1
  },
  "polar": {
   "*": 1,
   "-": 1,
   "A": 0,
   "C": 0,
   "D": 1,
   "E": 1,
   "F": 0,
   "G": 0,
   "H": 1,
   "I": 0,
   "K": 1,
   "L": 0,
   "M": 0,
   "N": 1,
   "P": 0,
   "Q": 1,
   "R": 1,
   "S": 1,
   "T": 1,
   "V": 0,
   "W": 1,
   "X": 1,
   "Y": 1
  },
  "small": {
   "*": 1,
   "-": 1,
   "A": 1,
   "C": 1,
   "D": 1,
   "E": 0,
   "F": 0,
   "G": 1,
   "H": 0,
   "I": 0,
   "K": 0,
   "L": 0,
   "M": 0,
   "N": 1,
   "P": 1,
   "Q": 0,
   "R": 0,
   "S": 1,
   "T": 1,
   "V": 1,
   "W": 0,
   "Y": 0
  },
  "positive": {
   "*": 1,
   "-": 1,
   "A": 0,
   "C": 0,
   "D": 0,
   "E": 0,
   "F": 0,
   "G": 0,
   "H": 1,
   "I": 0,
   "K": 1,
   "L": 0,
   "M": 0,
   "N": 0,
   "P": 0,
   "Q": 0,
   "R": 1,
   "S": 0,
   "T": 0,
   "V": 0,
   "W": 0,
   "Y": 0
  },
  "negative": {
   "*": 1,
   "-": 1,
   "A": 0,
   "C": 0,
   "D": 1,
   "E": 1,
   "F": 0,
   "G": 0,
   "H": 0,
   "I": 0,
   "K": 0,
   "L": 0,
   "M": 0,
   "N": 0,
   "P": 0,
   "Q": 0,
   "R": 0,
   "S": 0,
   "T": 0,
   "V": 0,
   "W": 0,
   "Y": 0
  },
  "charged": {
   "*": 1,
   "-": 1,
   "A": 0,
   "C": 0,
   "D": 1,
   "E": 1,
   "F": 0,
   "G": 0,
   "H": 1,
   "I": 0,
   "K": 1,
   "L": 0,
   "M": 0,
   "N": 0,
   "P": 0,
   "Q": 0,
   "R": 1,
   "S": 0,
   "T": 0,
   "V": 0,
   "W": 0,
   "Y": 0
  },
  "aromatic": {
   "*": 1,
   "-": 1,
   "A": 0,
   "C": 0,
   "D": 0,
   "E": 0,
   "F": 1,
   "G": 0,
   "H": 1,
   "I": 0,
   "K": 0,
   "L": 0,
   "M": 0,
   "N": 0,
   "P": 0,
   "Q": 0,
   "R": 0,
   "S": 0,
   "T": 0,
   "V": 0,
   "W": 1,
   "Y": 1
  },
  "aliphatic": {
   "*": 1,
   "-": 1,
   "A": 0,
   "C": 0,
   "D": 0,
   "E": 0,
   "F": 0,
   "G": 0,
   "H": 0,
   "I": 1,
   "K": 0,
   "L": 1,
   "M": 0,
   "N": 0,
   "P": 0,
   "Q": 0,
   "R": 0,
   "S": 0,
   "T": 0,
   "V": 1,
   "W": 0,
   "Y": 0
  },
  "tiny": {
   "*": 1,
   "-": 1,
   "A": 1,
   "C": 0,
   "D": 0,
   "E": 0,
   "F": 0,
   "G": 1,
   "H": 0,
   "I": 0,
   "K": 0,
   "L": 0,
   "M": 0,
   "N": 0,
   "P": 0,
   "Q": 0,
   "R": 0,
   "S": 1,
   "T": 0,
   "V": 0,
   "W": 0,
   "Y": 0
  },
  "proline": {
   "*": 1,
   "-": 1,
   "A": 0,
   "C": 0,
   "D": 0,
   "E": 0,
   "F": 0,
   "G": 0,
   "H": 0,
   "I": 0,
   "K": 0,
   "L": 0,
   "M": 0,
   "N": 0,
   "P": 1,
   "Q": 0,
   "R": 0,
   "S": 0,
   "T": 0,
   "V": 0,
   "W": 0,
   "Y": 0
  }
 }
}
```

---

## FILE: engine/localbench/native/examples_data.py

```python
"""Deterministic, synthetic example datasets for the native tools (no database content).

* ``helix_a``  idealised 30-residue alpha-helix backbone (N, CA, C, O), chain A
* ``helix_b``  the same helix moved by a rigid transform, 0.15 A Gaussian noise, and the last six residues
               displaced 3-6 A (a "flexible terminus": outliers for the rejection loop)
* ``dimer``    two-chain file: chain B is a rigid, noisy copy of chain A (superpose B onto A)
* ``alignment`` a small protein alignment with conserved, property-conserved, variable and gapped columns

The helix uses textbook cylindrical parameters (3.6 residues/turn, 1.5 A rise) only to look protein-like;
it is not a refined structure. Regenerate with ``python -m localbench.native.examples_data <dir>``.
"""
from __future__ import annotations

import math
import pathlib
import random
import sys

SEQ = "AEELLKKAEELLKRAEELLKKAEELAKRLG"   # 30 residues
THREE = {"A": "ALA", "E": "GLU", "L": "LEU", "K": "LYS", "R": "ARG", "G": "GLY"}
# (radius A, phase deg, z offset A) per backbone atom, relative to the CA of the same residue
HELIX = {"N": (1.55, -28.0, -0.84), "CA": (2.30, 0.0, 0.0), "C": (1.61, 28.0, 0.73), "O": (1.76, 41.0, 2.00)}


def _rot(axis, ang):
    n = math.sqrt(sum(x * x for x in axis))
    x, y, z = (a / n for a in axis)
    c, s = math.cos(ang), math.sin(ang)
    C = 1 - c
    return [[c+x*x*C, x*y*C-z*s, x*z*C+y*s], [y*x*C+z*s, c+y*y*C, y*z*C-x*s], [z*x*C-y*s, z*y*C+x*s, c+z*z*C]]


def _move(R, t, p):
    return tuple(sum(R[a][b] * p[b] for b in range(3)) + t[a] for a in range(3))


def helix_atoms(seq=SEQ):
    atoms = []
    for i, aa in enumerate(seq):
        for name, (r, ph, dz) in HELIX.items():
            a = math.radians(100.0 * i + ph)
            atoms.append((i + 1, THREE[aa], name, (r * math.cos(a), r * math.sin(a), 1.5 * i + dz)))
    return atoms


def pdb_text(chains: dict, title: str) -> str:
    lines = ["HEADER    DE NOVO PROTEIN                         06-DEC-26   XSYN",
             f"TITLE     {title}", "EXPDTA    THEORETICAL MODEL"]
    serial = 1
    for ch, atoms in chains.items():
        for resi, resn, name, (x, y, z) in atoms:
            lines.append(f"ATOM  {serial:5d}  {name:<3s} {resn} {ch}{resi:4d}    {x:8.3f}{y:8.3f}{z:8.3f}"
                         f"  1.00 20.00           {name[0]}")
            serial += 1
        lines.append(f"TER   {serial:5d}      {atoms[-1][1]} {ch}{atoms[-1][0]:4d}")
        serial += 1
    lines.append("END")
    return "\n".join(lines) + "\n"


def structure_examples() -> dict:
    rnd = random.Random(1206)
    base = helix_atoms()
    R, t = _rot((0.3, -0.5, 0.8), 0.9), (12.0, -4.0, 7.5)
    moved = []
    for resi, resn, name, p in base:
        q = [x + rnd.gauss(0, 0.15) for x in _move(R, t, p)]
        if resi > 24:                                   # flexible terminus
            shift = 0.5 * (resi - 24) + 3.0
            q = [q[0] + shift, q[1] - 0.5 * shift, q[2]]
        moved.append((resi, resn, name, tuple(q)))
    R2, t2 = _rot((1.0, 0.2, -0.4), 2.4), (-15.0, 6.0, 3.0)
    chain_b = [(resi, resn, name, tuple(x + rnd.gauss(0, 0.25) for x in _move(R2, t2, p)))
               for resi, resn, name, p in base[:80]]
    return {"helix_a": pdb_text({"A": base}, "SYNTHETIC IDEAL ALPHA-HELIX (NOT A REAL STRUCTURE)"),
            "helix_b": pdb_text({"A": moved}, "SYNTHETIC HELIX, MOVED, NOISY, DISPLACED TERMINUS (NOT REAL)"),
            "dimer": pdb_text({"A": base[:80], "B": chain_b}, "SYNTHETIC TWO-CHAIN MODEL (NOT A REAL STRUCTURE)")}


ALIGNMENT = """>seq1 synthetic
MKVLAAGIDEHW-LPS
>seq2 synthetic
MKILASGLDERW-LPT
>seq3 synthetic
MRVIAAGVEEKWALPS
>seq4 synthetic
MKVLGAGIDEHF--PA
>seq5 synthetic
MKLLAAGIDQHW-LPS
"""


def write_examples(dst: pathlib.Path) -> list:
    dst.mkdir(parents=True, exist_ok=True)
    written = []
    for name, text in structure_examples().items():
        p = dst / f"{name}_synthetic.pdb"
        p.write_text(text, encoding="utf-8", newline="\n")
        written.append(p)
    p = dst / "alignment_synthetic.fasta"
    p.write_text(ALIGNMENT, encoding="utf-8", newline="\n")
    written.append(p)
    return written


if __name__ == "__main__":
    for p in write_examples(pathlib.Path(sys.argv[1])):
        print(p)
```

---

## FILE: engine/localbench/native/linalg.py

```python
"""Small dense linear algebra for the native tools (standard library only, deterministic).

Only what the superposition code needs: a cyclic Jacobi eigen-solver for small symmetric matrices.
Jacobi is chosen over power iteration because it returns the full spectrum (needed to detect
degenerate point sets and tied eigenvalues) and is unconditionally stable for symmetric input.
"""
from __future__ import annotations

import math


def jacobi_eigh(a: list[list[float]], tol: float = 1e-15, max_sweeps: int = 100) -> tuple[list[float], list[list[float]]]:
    """Eigen-decomposition of a real symmetric n x n matrix.

    Returns (values, vectors) with values sorted descending and vectors[k] the unit eigenvector
    of values[k]. The input is not modified. Ties keep a deterministic order (stable sort).
    """
    n = len(a)
    m = [list(map(float, row)) for row in a]
    for i in range(n):
        for j in range(n):
            if not math.isfinite(m[i][j]):
                raise ValueError("matrix contains a non-finite value")
    v = [[1.0 if i == j else 0.0 for j in range(n)] for i in range(n)]
    scale = max((abs(x) for row in m for x in row), default=0.0) or 1.0
    for _ in range(max_sweeps):
        off = math.sqrt(sum(m[i][j] ** 2 for i in range(n) for j in range(n) if i != j))
        if off <= tol * scale:
            break
        for p in range(n - 1):
            for q in range(p + 1, n):
                apq = m[p][q]
                if abs(apq) <= tol * scale * 1e-3:
                    continue
                theta = (m[q][q] - m[p][p]) / (2.0 * apq)
                t = math.copysign(1.0, theta) / (abs(theta) + math.sqrt(theta * theta + 1.0))
                c = 1.0 / math.sqrt(t * t + 1.0)
                s = t * c
                for k in range(n):            # rotate columns p, q
                    mkp, mkq = m[k][p], m[k][q]
                    m[k][p] = c * mkp - s * mkq
                    m[k][q] = s * mkp + c * mkq
                for k in range(n):            # rotate rows p, q
                    mpk, mqk = m[p][k], m[q][k]
                    m[p][k] = c * mpk - s * mqk
                    m[q][k] = s * mpk + c * mqk
                for k in range(n):
                    vkp, vkq = v[k][p], v[k][q]
                    v[k][p] = c * vkp - s * vkq
                    v[k][q] = s * vkp + c * vkq
    order = sorted(range(n), key=lambda k: -m[k][k])
    values = [m[k][k] for k in order]
    vectors = [[v[i][k] for i in range(n)] for k in order]
    return values, vectors
```

---

## FILE: engine/localbench/native/registry.py

```python
"""Registry of native tools: one place where a tool is declared (UGENE-style registry, without plugins).

Adding a tool = write a module with a ``TOOL`` object that follows ``base.NativeTool`` and list it here.
Everything else (catalogue, job engine, exports, evidence, HTTP API) discovers it from this registry.
"""
from __future__ import annotations

from . import conservation, superpose
from .base import NativeTool

_TOOLS: dict[str, NativeTool] = {t.spec.id: t for t in (superpose.TOOL, conservation.TOOL)}


def ids() -> list[str]:
    return sorted(_TOOLS)


def get(tool_id: str) -> NativeTool:
    try:
        return _TOOLS[tool_id]
    except KeyError:
        raise KeyError(f"unknown tool {tool_id}") from None


def is_native(tool_id: str) -> bool:
    return tool_id in _TOOLS


def describe(tool_id: str) -> dict:
    """Spec + method + references + validation, for UI and documentation."""
    t = get(tool_id)
    d = t.spec.to_dict()
    d.update(method=t.method, references=list(t.references), validation=dict(t.validation),
             interface={"inputs": [p.name for p in t.spec.params if p.type in ("structure", "alignment", "sequence")],
                        "result_schema": "localbench.native-result 1.x (result.json)",
                        "errors": "ToolError {code, message, field}; code in invalid_input, invalid_parameter, "
                                  "numerical, resource, internal"})
    return d
```

---

## FILE: engine/localbench/native/superpose.py

```python
"""Rigid-body superposition with iterative outlier rejection (independent implementation).

Method
------
* Optimal rotation: Horn's closed-form unit-quaternion solution (Horn 1987, J. Opt. Soc. Am. A 4:629),
  equivalent to Kabsch (1976/1978) but it can never return a reflection and has no matrix inversion,
  so collinear, planar, two-point and 180-degree cases need no special fallback. The 4x4 eigenproblem
  is solved with cyclic Jacobi (``linalg.jacobi_eigh``). RMSD is computed from the transformed
  coordinates, not from the eigenvalue identity, to avoid cancellation for near-perfect fits.
* Outlier rejection: the refinement used by PyMOL's ``fit``/``align`` (``ExecutiveRMS``, PyMOL
  open-source 3.1.0, BSD-style licence): after each fit, pairs with distance/RMSD > cutoff are
  dropped and the remainder refitted, up to ``cycles`` times; the loop stops early when nothing is
  rejected or when cutoff or RMSD falls to 1e-4 or below. Behaviour was established by reverse
  engineering the shipped binary, confirmed against the PyMOL source, and validated by executing
  PyMOL 3.1.0 (``references/golden/native/superpose_pymol.json``). No PyMOL code is included.

Coordinates are read from PDB or mmCIF text (model 1). Calculations use float64; PyMOL stores float32,
so agreement with PyMOL is at the 1e-5 Angstrom level.
"""
from __future__ import annotations

import math
import re

from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError
from .linalg import jacobi_eigh

R_SMALL4 = 1e-4            # PyMOL R_SMALL4: refinement stops when cutoff or rmsd <= this
MAX_ATOMS = 500_000
ATOM_SETS = {"CA": {"CA"}, "backbone": {"N", "CA", "C", "O"}}


# ---------------------------------------------------------------- numerical core
def _centroid(pts):
    n = len(pts)
    return [sum(p[k] for p in pts) / n for k in range(3)]


def _check_coords(P, Q):
    if len(P) != len(Q):
        raise ToolError("invalid_input", f"coordinate sets differ in size ({len(P)} vs {len(Q)})")
    if not P:
        raise ToolError("invalid_input", "no atom pairs to superpose")
    for pts in (P, Q):
        for p in pts:
            if len(p) != 3 or not all(math.isfinite(x) for x in p):
                raise ToolError("numerical", "coordinates must be finite 3-vectors")


def quaternion_matrix(q) -> list:
    q0, q1, q2, q3 = q
    return [[q0*q0 + q1*q1 - q2*q2 - q3*q3, 2*(q1*q2 - q0*q3), 2*(q1*q3 + q0*q2)],
            [2*(q1*q2 + q0*q3), q0*q0 - q1*q1 + q2*q2 - q3*q3, 2*(q2*q3 - q0*q1)],
            [2*(q1*q3 - q0*q2), 2*(q2*q3 + q0*q1), q0*q0 - q1*q1 - q2*q2 + q3*q3]]


def apply(R, t, p):
    return [R[a][0] * p[0] + R[a][1] * p[1] + R[a][2] * p[2] + t[a] for a in range(3)]


def fit(P, Q) -> dict:
    """Least-squares rigid superposition of mobile P onto target Q (equal weights).

    Returns {"rotation": R, "translation": t, "rmsd": float, "distances": [...]} with x' = R x + t.
    """
    _check_coords(P, Q)
    n = len(P)
    cp, cq = _centroid(P), _centroid(Q)
    if n == 1:
        R = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    else:
        S = [[0.0] * 3 for _ in range(3)]
        for p, q in zip(P, Q):
            dp = (p[0] - cp[0], p[1] - cp[1], p[2] - cp[2])
            dq = (q[0] - cq[0], q[1] - cq[1], q[2] - cq[2])
            for a in range(3):
                for b in range(3):
                    S[a][b] += dp[a] * dq[b]
        (sxx, sxy, sxz), (syx, syy, syz), (szx, szy, szz) = S
        N = [[sxx + syy + szz, syz - szy, szx - sxz, sxy - syx],
             [syz - szy, sxx - syy - szz, sxy + syx, szx + sxz],
             [szx - sxz, sxy + syx, -sxx + syy - szz, syz + szy],
             [sxy - syx, szx + sxz, syz + szy, -sxx - syy + szz]]
        _, vecs = jacobi_eigh(N)
        q = vecs[0]
        norm = math.sqrt(sum(x * x for x in q))
        R = quaternion_matrix([x / norm for x in q])
    t = [cq[a] - sum(R[a][b] * cp[b] for b in range(3)) for a in range(3)]
    d = [math.dist(apply(R, t, p), q) for p, q in zip(P, Q)]
    rmsd = math.sqrt(sum(x * x for x in d) / n)
    return {"rotation": R, "translation": t, "rmsd": rmsd, "distances": d}


def rmsd_no_fit(P, Q) -> float:
    _check_coords(P, Q)
    return math.sqrt(sum(math.dist(p, q) ** 2 for p, q in zip(P, Q)) / len(P))


def shape(P) -> dict:
    """Dimensionality of a point set from the spectrum of its covariance (diagnostic only)."""
    n = len(P)
    if n < 2:
        return {"class": "point", "spread": [0.0, 0.0, 0.0]}
    c = _centroid(P)
    C = [[sum((p[a] - c[a]) * (p[b] - c[b]) for p in P) / n for b in range(3)] for a in range(3)]
    ev, _ = jacobi_eigh(C)
    ev = [max(x, 0.0) for x in ev]
    sd = [math.sqrt(x) for x in ev]                  # spread (Angstrom) along principal axes
    rel = 1e-6 * (sd[0] or 1.0)
    rank = sum(1 for x in sd if x > rel)
    return {"class": {0: "point", 1: "collinear", 2: "planar"}.get(rank, "general"),
            "spread": [round(x, 6) for x in sd]}


def superpose(P, Q, cutoff: float = 2.0, cycles: int = 5) -> dict:
    """Fit with PyMOL-compatible iterative outlier rejection.

    cutoff: reject pairs with distance > cutoff * current RMSD (relative, as in PyMOL); cycles: max cycles.
    """
    _check_coords(P, Q)
    if not math.isfinite(cutoff) or cutoff < 0:
        raise ToolError("invalid_parameter", "cutoff must be a finite number >= 0", "cutoff")
    if cycles < 0:
        raise ToolError("invalid_parameter", "cycles must be >= 0", "cycles")
    keep = list(range(len(P)))
    f = fit(P, Q)
    initial = f["rmsd"]
    log, cycles_run = [], 0
    for b in range(1, cycles + 1):
        if not (cutoff > R_SMALL4 and f["rmsd"] > R_SMALL4):
            break
        rms = f["rmsd"]
        nxt = [i for i, d in zip(keep, f["distances"]) if d / rms <= cutoff]
        rejected = sorted(set(keep) - set(nxt))
        if rejected:
            log.append({"cycle": b, "rejected": len(rejected), "rmsd_before": rms, "indices": rejected})
        keep = nxt
        if not keep:
            raise ToolError("numerical", "no atom pairs left after outlier rejection; increase the cutoff", "cutoff")
        f = fit([P[i] for i in keep], [Q[i] for i in keep])
        cycles_run = b
        if not rejected:
            break
    R, t = f["rotation"], f["translation"]
    all_d = [math.dist(apply(R, t, p), q) for p, q in zip(P, Q)]
    kept = set(keep)
    return {"rmsd": f["rmsd"], "rmsd_initial": initial, "rmsd_all_pairs_final_transform":
            math.sqrt(sum(x * x for x in all_d) / len(P)), "n_initial": len(P), "n_final": len(keep),
            "cycles_run": cycles_run, "rejections": log, "rotation": R, "translation": t,
            "kept": [i in kept for i in range(len(P))], "distances": all_d,
            "shape_mobile": shape([P[i] for i in keep]), "rmsd_no_fit": rmsd_no_fit(P, Q)}


# ---------------------------------------------------------------- structure input
def detect_format(text: str) -> str:
    return "mmcif" if re.search(r"^_atom_site\.", text, re.M) else "pdb"


def parse_atoms(text: str) -> list[dict]:
    """ATOM/HETATM records of the first model as dicts (chain, resseq, icode, resn, name, altloc, element, xyz)."""
    text = (text or "").lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    atoms: list[dict] = []
    if detect_format(text) == "mmcif":
        from ..structure import parse_cif
        a = parse_cif(text).get("atom_site", {})
        n = len(a.get("id", []))
        col = lambda *names: next((a[k] for k in names if k in a), ["?"] * n)  # noqa: E731
        model, grp = col("pdbx_PDB_model_num"), col("group_PDB")
        chain, seq = col("auth_asym_id", "label_asym_id"), col("auth_seq_id", "label_seq_id")
        ins, resn = col("pdbx_PDB_ins_code"), col("auth_comp_id", "label_comp_id")
        name, alt = col("auth_atom_id", "label_atom_id"), col("label_alt_id")
        elem, xs, ys, zs = col("type_symbol"), col("Cartn_x"), col("Cartn_y"), col("Cartn_z")
        first = model[0] if n else "1"
        for k in range(n):
            if model[k] != first:
                continue
            try:
                xyz = (float(xs[k]), float(ys[k]), float(zs[k]))
            except ValueError:
                raise ToolError("invalid_input", f"atom_site row {k + 1}: unreadable coordinates") from None
            atoms.append({"record": grp[k], "chain": chain[k], "resseq": seq[k],
                          "icode": "" if ins[k] in "?." else ins[k], "resn": resn[k], "name": name[k].strip('"'),
                          "altloc": "" if alt[k] in "?." else alt[k], "element": elem[k], "xyz": xyz})
    else:
        models = 0
        for ln, line in enumerate(text.split("\n"), 1):
            rec = line[:6]
            if rec == "MODEL ":
                models += 1
                if models > 1:
                    break
            elif rec == "ENDMDL" and models:
                break
            elif rec in ("ATOM  ", "HETATM"):
                try:
                    xyz = (float(line[30:38]), float(line[38:46]), float(line[46:54]))
                except ValueError:
                    raise ToolError("invalid_input", f"PDB line {ln}: unreadable coordinates") from None
                atoms.append({"record": rec.strip(), "chain": line[21:22].strip(), "resseq": line[22:26].strip(),
                              "icode": line[26:27].strip(), "resn": line[17:20].strip(), "name": line[12:16].strip(),
                              "altloc": line[16:17].strip(), "element": line[76:78].strip(), "xyz": xyz})
    if len(atoms) > MAX_ATOMS:
        raise ToolError("resource", f"more than {MAX_ATOMS} atoms in model 1")
    for a in atoms:
        if not all(math.isfinite(x) for x in a["xyz"]):
            raise ToolError("numerical", "structure contains non-finite coordinates")
    return atoms


def select(atoms: list[dict], atom_set: str, chain: str = "", include_hetatm: bool = False) -> tuple[list, list]:
    """Filter atoms; keep the first alternate location of each atom. Returns (selected, warnings)."""
    warnings, out, seen = [], [], set()
    dropped_alt = 0
    for a in atoms:
        if chain and a["chain"] != chain:
            continue
        if a["record"] != "ATOM" and not include_hetatm:
            continue
        el = (a["element"] or a["name"][:1]).upper()
        if atom_set in ATOM_SETS:
            if a["name"] not in ATOM_SETS[atom_set]:
                continue
        elif atom_set == "heavy":
            if el in ("H", "D"):
                continue
        key = (a["chain"], a["resseq"], a["icode"], a["name"])
        if key in seen:
            dropped_alt += 1
            continue
        seen.add(key)
        out.append(a)
    if dropped_alt:
        warnings.append(f"{dropped_alt} alternate-location atom(s) ignored; the first location of each atom is used")
    return out, warnings


def label(a: dict) -> str:
    return f"{a['chain'] or '_'}/{a['resn']}{a['resseq']}{a['icode']}/{a['name']}"


def pair(mob: list, tgt: list, match: str, chains_fixed: bool) -> tuple[list, list, list]:
    """Pair atoms by residue number + atom name (chain too unless both chains were chosen) or by order."""
    warnings = []
    if match == "order":
        if len(mob) != len(tgt):
            raise ToolError("invalid_input", f"pairing by order needs equal atom counts (mobile {len(mob)}, "
                            f"target {len(tgt)})", "match")
        return mob, tgt, warnings
    key = (lambda a: (a["resseq"], a["icode"], a["name"])) if chains_fixed else \
          (lambda a: (a["chain"], a["resseq"], a["icode"], a["name"]))
    tmap = {key(a): a for a in tgt}
    pm, pt, resn_diff = [], [], 0
    for a in mob:
        b = tmap.get(key(a))
        if b is not None:
            pm.append(a)
            pt.append(b)
            resn_diff += a["resn"] != b["resn"]
    if resn_diff:
        warnings.append(f"{resn_diff} paired atom(s) belong to residues with different names (mutations?)")
    unpaired = len(mob) - len(pm), len(tgt) - len(pt)
    if any(unpaired):
        warnings.append(f"unpaired atoms: {unpaired[0]} in mobile, {unpaired[1]} in target")
    return pm, pt, warnings


def transform_pdb(text: str, R, t) -> str:
    """Rewrite the coordinates of every ATOM/HETATM line (all models) with x' = R x + t."""
    out = []
    for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:6] in ("ATOM  ", "HETATM") and len(line) >= 54:
            x = apply(R, t, (float(line[30:38]), float(line[38:46]), float(line[46:54])))
            line = line[:30] + "".join(f"{v:8.3f}" for v in x) + line[54:]
        out.append(line)
    return "\n".join(out)


# ---------------------------------------------------------------- tool
class SuperposeTool(NativeTool):
    method = ("Horn unit-quaternion least-squares superposition (Jacobi eigensolver) with PyMOL-compatible "
              "iterative outlier rejection (distance/RMSD > cutoff)")
    references = ["Horn BKP (1987) Closed-form solution of absolute orientation using unit quaternions. "
                  "J. Opt. Soc. Am. A 4(4):629-642.",
                  "Kabsch W (1976) Acta Cryst. A32:922-923; (1978) Acta Cryst. A34:827-828.",
                  "PyMOL open-source 3.1.0 (Schrodinger; BSD-style licence): behaviour reference for the "
                  "outlier-rejection loop of fit/align; no code included."]
    validation = {"oracle": "PyMOL open-source 3.1.0 _cmd.pyd executed headless",
                  "golden": "references/golden/native/superpose_pymol.json"}

    spec = ToolSpec(
        id="native.superpose", name="superpose", version="1.0.0", suite="LocalBench native",
        purpose="Superpose two protein structures (rigid body) and report RMSD with optional outlier rejection",
        backend="python:localbench.native.superpose",
        params=[
            Param("mobile", "structure", label="Mobile structure (moved)", required=True, level="parameter",
                  formats=["pdb", "mmcif"]),
            Param("target", "structure", label="Target structure (fixed)", required=True, level="parameter",
                  formats=["pdb", "mmcif"]),
            Param("atoms", "choice", label="Atoms used for the fit", default="CA", level="standard",
                  choices=[["CA", "C-alpha atoms"], ["backbone", "Backbone N, CA, C, O"],
                           ["heavy", "All non-hydrogen atoms"], ["all", "All atoms"]]),
            Param("mobile_chain", "string", label="Mobile chain (empty = all)", default="", level="standard"),
            Param("target_chain", "string", label="Target chain (empty = all)", default="", level="standard"),
            Param("match", "choice", label="Atom pairing", default="residue_number", level="advanced",
                  choices=[["residue_number", "Same residue number, insertion code and atom name"],
                           ["order", "In file order (equal counts required)"]]),
            Param("cutoff", "float", label="Outlier cutoff (multiples of RMSD)", default=2.0, minimum=0.0,
                  maximum=100.0, level="standard",
                  help="Pairs farther apart than cutoff x RMSD are rejected and the fit repeated (PyMOL default 2.0)"),
            Param("cycles", "integer", label="Outlier rejection cycles", default=5, minimum=0, maximum=100,
                  level="standard", help="0 = plain least-squares fit over all pairs (PyMOL align default 5)"),
            Param("include_hetatm", "boolean", label="Include HETATM records", default=False, level="advanced"),
        ],
        outputs=[{"name": "result.json", "format": "json", "description": "RMSD, transform, per-pair distances"},
                 {"name": "mobile_superposed.pdb", "format": "pdb",
                  "description": "mobile structure moved onto the target (PDB input only)"}],
        resources={"timeout_s": 120, "max_input_mb": 50, "cpu": "low"},
        groups=["structure"],
        status={"superposition": "validated against PyMOL 3.1.0", "outlier_rejection": "validated against PyMOL 3.1.0"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        out, warnings = {}, []
        for name in ("mobile", "target"):
            text = inputs.get(name)
            if not isinstance(text, str) or not text.strip():
                raise ToolError("invalid_input", f"input '{name}' (PDB or mmCIF text) is required", name)
            if len(text.encode("utf-8", "replace")) > self.spec.resources["max_input_mb"] * 2**20:
                raise ToolError("resource", f"input '{name}' is larger than {self.spec.resources['max_input_mb']} MB", name)
            atoms = parse_atoms(text)
            if not atoms:
                raise ToolError("invalid_input", f"input '{name}' has no ATOM/HETATM coordinates", name)
            out[name] = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
        return out, warnings

    def _pairs(self, params, inputs):
        warnings = []
        sel = {}
        for name in ("mobile", "target"):
            atoms = parse_atoms(inputs[name])
            chain = params.get(f"{name}_chain") or ""
            s, w = select(atoms, params.get("atoms", "CA"), chain, bool(params.get("include_hetatm", False)))
            warnings += [f"{name}: {x}" for x in w]
            if not s:
                raise ToolError("invalid_input", f"no {params.get('atoms', 'CA')} atoms selected in {name}"
                                + (f" chain {chain}" if chain else ""), f"{name}_chain" if chain else "atoms")
            sel[name] = s
        fixed = bool(params.get("mobile_chain")) and bool(params.get("target_chain"))
        pm, pt, w = pair(sel["mobile"], sel["target"], params.get("match", "residue_number"), fixed)
        warnings += w
        if not pm:
            raise ToolError("invalid_input", "no atoms could be paired between mobile and target; "
                            "check chains, atom selection or use pairing by order", "match")
        return pm, pt, warnings

    def run(self, params: dict, inputs: dict) -> dict:
        pm, pt, warnings = self._pairs(params, inputs)
        r = superpose([a["xyz"] for a in pm], [a["xyz"] for a in pt],
                      float(params.get("cutoff", 2.0)), int(params.get("cycles", 5)))
        if r["shape_mobile"]["class"] != "general":
            warnings.append(f"fitted atoms are {r['shape_mobile']['class']}: the rotation about the degenerate "
                            "axis is not determined by the data; RMSD is still the least-squares optimum")
        if len(pm) < 3:
            warnings.append(f"only {len(pm)} atom pair(s): RMSD is not a meaningful similarity measure")
        rnd = lambda v: round(v, 6)  # noqa: E731
        pairs = [{"mobile": label(a), "target": label(b), "distance": rnd(d), "kept": k}
                 for a, b, d, k in zip(pm, pt, r["distances"], r["kept"])]
        return {
            "rmsd": rnd(r["rmsd"]), "n_atoms": r["n_final"], "n_pairs": r["n_initial"],
            "rmsd_initial_fit": rnd(r["rmsd_initial"]), "rmsd_no_fit": rnd(r["rmsd_no_fit"]),
            "rmsd_all_pairs_final_transform": rnd(r["rmsd_all_pairs_final_transform"]),
            "cycles_run": r["cycles_run"],
            "rejections": [{"cycle": x["cycle"], "rejected": x["rejected"], "rmsd_before": rnd(x["rmsd_before"])}
                           for x in r["rejections"]],
            "rotation": [[rnd(v) for v in row] for row in r["rotation"]],
            "translation": [rnd(v) for v in r["translation"]],
            "transform_convention": "x_superposed = rotation @ x_mobile + translation (Angstrom)",
            "fitted_shape": r["shape_mobile"], "pairs": pairs, "warnings": warnings,
        }

    def files(self, params: dict, inputs: dict, result: dict) -> dict:
        if detect_format(inputs["mobile"]) != "pdb":
            return {}
        return {"mobile_superposed.pdb": transform_pdb(inputs["mobile"], result["rotation"], result["translation"])}

    def evidence_results(self, result: dict) -> list:
        s = "mobile onto target"
        return [{"name": "rmsd", "value": result["rmsd"], "unit": "Angstrom", "subject": s},
                {"name": "n_atoms", "value": result["n_atoms"], "unit": "atoms", "subject": s},
                {"name": "n_pairs", "value": result["n_pairs"], "unit": "atoms", "subject": s},
                {"name": "rmsd_initial_fit", "value": result["rmsd_initial_fit"], "unit": "Angstrom", "subject": s},
                {"name": "cycles_run", "value": result["cycles_run"], "unit": "cycles", "subject": s}]

    def table(self, result: dict) -> tuple[list, list]:
        return (["mobile_atom", "target_atom", "distance_A", "kept"],
                [[p["mobile"], p["target"], p["distance"], p["kept"]] for p in result["pairs"]])

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 32.0 + sum(len(v) for v in inputs.values()) * 12 / 2**20


TOOL = SuperposeTool()


def superpose_structures(mobile: str, target: str, **params) -> dict:
    """Convenience API: superpose two PDB/mmCIF texts with tool defaults."""
    p = {x.name: x.default for x in TOOL.spec.params if x.type not in ("structure",)}
    p.update(params)
    TOOL.prepare(p, {"mobile": mobile, "target": target})
    return TOOL.run(p, {"mobile": mobile, "target": target})


__all__ = ["fit", "superpose", "shape", "parse_atoms", "select", "pair", "transform_pdb", "superpose_structures",
           "TOOL", "R_SMALL4"]
```

---

## FILE: engine/localbench/scheduler.py

```python
"""Lightweight CPU/RAM-aware admission control for jobs (idea borrowed from UGENE's resource semaphores).

The job pool already bounds concurrency (workers). The gate adds a memory budget: a job declares an estimated
working set; it starts only when the sum of running estimates plus this one fits into the memory that was
available at gate creation minus a reserve, and the machine currently reports enough free memory. A job that can
never fit fails immediately with a clear message instead of waiting forever. Standard library only.
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from typing import Optional


def available_memory_mb() -> Optional[float]:
    """Currently available physical memory in MB, or None when it cannot be determined."""
    try:
        if sys.platform == "win32":
            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return m.ullAvailPhys / 2**20
            return None
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**20
    except (OSError, ValueError, AttributeError):
        return None


class ResourceExhausted(RuntimeError):
    pass


class ResourceGate:
    def __init__(self, cpu_slots: int = 2, reserve_mb: float = 512.0, budget_mb: Optional[float] = None,
                 probe=available_memory_mb):
        self.cpu_slots = max(1, int(cpu_slots))
        self.reserve_mb = reserve_mb
        self.probe = probe
        avail = probe()
        self.budget_mb = budget_mb if budget_mb is not None else (max(avail - reserve_mb, 256.0) if avail else 2048.0)
        self.used_mb = 0.0
        self.running = 0
        self.cond = threading.Condition()

    def status(self) -> dict:
        with self.cond:
            return {"cpu_slots": self.cpu_slots, "running": self.running, "budget_mb": round(self.budget_mb, 1),
                    "reserved_mb": round(self.used_mb, 1), "available_mb": self.probe()}

    def _fits(self, mem_mb: float) -> bool:
        if self.running >= self.cpu_slots or self.used_mb + mem_mb > self.budget_mb:
            return False
        avail = self.probe()
        return avail is None or avail - mem_mb >= self.reserve_mb or self.running == 0

    def acquire(self, mem_mb: float, timeout: float = 600.0, cancelled=lambda: False) -> None:
        mem_mb = max(float(mem_mb), 1.0)
        if mem_mb > self.budget_mb:
            raise ResourceExhausted(f"job needs ~{mem_mb:.0f} MB but at most {self.budget_mb:.0f} MB can be used "
                                    "on this machine; reduce the input size")
        deadline = time.monotonic() + timeout
        with self.cond:
            while not self._fits(mem_mb):
                if cancelled():
                    raise ResourceExhausted("cancelled while waiting for resources")
                left = deadline - time.monotonic()
                if left <= 0:
                    raise ResourceExhausted(f"waited {timeout:.0f} s for {mem_mb:.0f} MB / a CPU slot")
                self.cond.wait(min(left, 0.5))
            self.running += 1
            self.used_mb += mem_mb

    def release(self, mem_mb: float) -> None:
        with self.cond:
            self.running = max(0, self.running - 1)
            self.used_mb = max(0.0, self.used_mb - max(float(mem_mb), 1.0))
            self.cond.notify_all()
```

---

## FILE: tests/test_native_superpose.py

```python
"""native.superpose against PyMOL 3.1.0 (executed oracle, references/golden/native/superpose_pymol.json)
plus analytic properties that need no oracle."""
import json
import math
import random

import pytest

from localbench.fsutil import ROOT
from localbench.native import examples_data, superpose as sp
from localbench.native.base import ToolError
from localbench.native.linalg import jacobi_eigh

GOLDEN = json.loads((ROOT / "references" / "golden" / "native" / "superpose_pymol.json").read_text(encoding="utf-8"))
CASES = GOLDEN["coordinate_cases"]


def test_golden_comes_from_pymol_with_default_iterative_fit():
    assert GOLDEN["oracle"] == "PyMOL open-source 3.1.0"
    assert len(GOLDEN["oracle_binary_sha256"]) == 64
    assert GOLDEN["settings"]["fit_kabsch"] == "0"
    assert len(CASES) >= 100


ALIGN = [c for c in CASES if "pymol_align" in c]


def _check(case, py, cutoff):
    P, Q = case["mobile"], case["target"]
    if py["no_atoms_left"] or py["rmsd"] is None:
        with pytest.raises(ToolError) as e:
            sp.superpose(P, Q, cutoff, case["cycles"])
        assert e.value.code == "numerical"
        return
    r = sp.superpose(P, Q, cutoff, case["cycles"])
    tol = case["tol_A"]
    assert r["rmsd"] == pytest.approx(py["rmsd"], abs=tol)
    assert r["n_final"] == py["n_final"]
    got = [(x["rejected"], x["cycle"], round(x["rmsd_before"], 2)) for x in r["rejections"]]
    want = [(x["rejected"], x["cycle"], x["rmsd_before_2dp"]) for x in py["rejections"]]
    assert [g[:2] for g in got] == [w[:2] for w in want]
    for g, w in zip(got, want):
        assert g[2] == pytest.approx(w[2], abs=0.0051)
    # the transform itself: our moved mobile vs PyMOL's moved mobile, every atom
    if r["shape_mobile"]["class"] in ("point", "collinear"):
        return             # rotation about the degenerate axis is arbitrary: only the RMSD is defined
    moved = [sp.apply(r["rotation"], r["translation"], p) for p in P]
    assert max(math.dist(a, b) for a, b in zip(moved, py["mobile_after"])) <= 10 * tol


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_matches_pymol_fit(case):
    # PyMOL 3.1.0 cmd.fit truncates the cutoff to an integer (ExecutiveFit(..., int cutoff, ...)); LocalBench keeps the
    # float like cmd.align, so the fit oracle is compared at PyMOL's effective cutoff.
    _check(case, case["pymol"], case["pymol"]["effective_cutoff"])


@pytest.mark.parametrize("case", ALIGN, ids=[c["name"] for c in ALIGN])
def test_matches_pymol_align_with_fractional_cutoff(case):
    a = case["pymol_align"]
    assert a["effective_cutoff"] == case["cutoff"] != int(case["cutoff"])
    if a["rmsd"] is not None:
        assert a["n_initial"] == len(case["mobile"])       # the sequence alignment paired every atom
    _check(case, a, case["cutoff"])


@pytest.mark.parametrize("case", GOLDEN["structure_cases"], ids=[c["name"] for c in GOLDEN["structure_cases"]])
def test_structure_files_match_pymol(case):
    ex = examples_data.structure_examples()
    params = dict(case["params"])
    if "effective_cutoff" in case["pymol"]:
        params["cutoff"] = case["pymol"]["effective_cutoff"]
    r = sp.superpose_structures(ex[case["mobile"]], ex[case["target"]], **params)
    assert r["rmsd"] == pytest.approx(case["pymol"]["rmsd"], abs=case["tol_A"])
    assert r["n_atoms"] == case["pymol"]["n_final"]


# ---------------------------------------------------------------- analytic properties (no oracle needed)
def _cloud(rnd, n):
    return [tuple(rnd.uniform(-10, 10) for _ in range(3)) for _ in range(n)]


def test_rotation_is_proper_and_orthonormal_even_for_reflections():
    rnd = random.Random(1)
    P = _cloud(rnd, 40)
    Q = [(-x, y, z) for x, y, z in P]                  # mirror image: no proper rotation superposes it
    R = sp.fit(P, Q)["rotation"]
    det = (R[0][0] * (R[1][1] * R[2][2] - R[1][2] * R[2][1]) - R[0][1] * (R[1][0] * R[2][2] - R[1][2] * R[2][0])
           + R[0][2] * (R[1][0] * R[2][1] - R[1][1] * R[2][0]))
    assert det == pytest.approx(1.0, abs=1e-12)
    for a in range(3):
        for b in range(3):
            assert sum(R[a][k] * R[b][k] for k in range(3)) == pytest.approx(float(a == b), abs=1e-12)


def test_exact_recovery_and_symmetry():
    rnd = random.Random(2)
    P = _cloud(rnd, 25)
    Q = [tuple(x + rnd.gauss(0, 0.4) for x in p) for p in P]
    assert sp.fit(P, Q)["rmsd"] == pytest.approx(sp.fit(Q, P)["rmsd"], abs=1e-12)
    assert sp.fit(P, P)["rmsd"] == pytest.approx(0.0, abs=1e-12)
    assert sp.fit(P, Q)["rmsd"] <= sp.rmsd_no_fit(P, Q) + 1e-12


def test_rmsd_is_minimal_against_perturbed_rotations():
    rnd = random.Random(3)
    P = _cloud(rnd, 30)
    Q = [tuple(x + rnd.gauss(0, 0.5) for x in p) for p in P]
    f = sp.fit(P, Q)
    for _ in range(20):
        eps = [rnd.gauss(0, 1e-3) for _ in range(3)]
        dR = [[1, -eps[2], eps[1]], [eps[2], 1, -eps[0]], [-eps[1], eps[0], 1]]
        R = [[sum(dR[a][k] * f["rotation"][k][b] for k in range(3)) for b in range(3)] for a in range(3)]
        moved = [sp.apply(R, f["translation"], p) for p in P]
        assert math.sqrt(sum(math.dist(a, b) ** 2 for a, b in zip(moved, Q)) / len(P)) >= f["rmsd"] - 1e-9


def test_shape_classification():
    assert sp.shape([(1, 2, 3)])["class"] == "point"
    assert sp.shape([(i, 0, 0) for i in range(5)])["class"] == "collinear"
    assert sp.shape([(i, j, 0) for i in range(3) for j in range(3)])["class"] == "planar"
    assert sp.shape(_cloud(random.Random(4), 10))["class"] == "general"


def test_errors_are_typed():
    with pytest.raises(ToolError) as e:
        sp.superpose([], [])
    assert e.value.code == "invalid_input"
    with pytest.raises(ToolError) as e:
        sp.superpose([(0, 0, 0)], [(0, 0, 0), (1, 1, 1)])
    assert e.value.code == "invalid_input"
    with pytest.raises(ToolError) as e:
        sp.superpose([(0, 0, float("nan"))], [(0, 0, 0)])
    assert e.value.code == "numerical"
    with pytest.raises(ToolError) as e:
        sp.superpose([(0, 0, 0)], [(0, 0, 0)], cutoff=-1)
    assert e.value.field == "cutoff"


def test_jacobi_matches_known_spectrum():
    vals, vecs = jacobi_eigh([[2, 1, 0], [1, 2, 0], [0, 0, 5]])
    assert vals == pytest.approx([5, 3, 1], abs=1e-13)
    with pytest.raises(ValueError):
        jacobi_eigh([[float("inf")]])


# ---------------------------------------------------------------- structure handling
def test_pdb_mmcif_equivalence_and_selection():
    ex = examples_data.structure_examples()
    atoms = sp.parse_atoms(ex["helix_a"])
    assert len(atoms) == 120 and {a["name"] for a in atoms} == {"N", "CA", "C", "O"}
    # minimal mmCIF with the same CA coordinates
    ca = [a for a in atoms if a["name"] == "CA"]
    rows = "\n".join(f"ATOM {i} C CA {a['resn']} A {a['resseq']} {x:.3f} {y:.3f} {z:.3f} 1"
                     for i, a in enumerate(ca, 1) for x, y, z in [a["xyz"]])
    cif = ("data_x\nloop_\n_atom_site.group_PDB\n_atom_site.id\n_atom_site.type_symbol\n_atom_site.label_atom_id\n"
           "_atom_site.label_comp_id\n_atom_site.auth_asym_id\n_atom_site.auth_seq_id\n_atom_site.Cartn_x\n"
           "_atom_site.Cartn_y\n_atom_site.Cartn_z\n_atom_site.pdbx_PDB_model_num\n" + rows + "\n")
    r_pdb = sp.superpose_structures(ex["helix_b"], ex["helix_a"])
    r_cif = sp.superpose_structures(ex["helix_b"], cif)
    assert r_cif["rmsd"] == pytest.approx(r_pdb["rmsd"], abs=1e-9)


def test_altloc_and_hetatm_and_mutation_handling():
    base = examples_data.structure_examples()["helix_a"].splitlines()
    ca = next(l for l in base if " CA " in l)
    alt = ca[:16] + "B" + ca[17:30] + f"{99.0:8.3f}" + ca[38:]       # second location, far away
    het = "HETATM 9999 CA    CA A 900       0.000   0.000   0.000  1.00 20.00          CA"
    text = "\n".join(base[:3] + [ca[:16] + "A" + ca[17:], alt] + base[3:] + [het])
    atoms, warn = sp.select(sp.parse_atoms(text), "CA")
    assert len(atoms) == 30 and any("alternate" in w for w in warn)   # calcium ion and altloc B excluded
    mut = "\n".join(l.replace("LEU A   4", "ALA A   4") for l in base)
    r = sp.superpose_structures(mut, "\n".join(base))
    assert r["rmsd"] == pytest.approx(0, abs=1e-9)
    assert any("different names" in w for w in r["warnings"])


def test_superposed_pdb_output_reproduces_rmsd():
    ex = examples_data.structure_examples()
    tool = sp.TOOL
    params = {"atoms": "CA", "cutoff": 2.0, "cycles": 0, "match": "residue_number", "mobile_chain": "",
              "target_chain": "", "include_hetatm": False}
    inputs, _ = tool.prepare(params, {"mobile": ex["helix_b"], "target": ex["helix_a"]})
    res = tool.run(params, inputs)
    moved = tool.files(params, inputs, res)["mobile_superposed.pdb"]
    again = sp.superpose_structures(moved, ex["helix_a"], cycles=0)
    assert again["rmsd_no_fit"] == pytest.approx(res["rmsd"], abs=2e-3)    # PDB keeps 3 decimals


def test_bad_structure_inputs():
    tool = sp.TOOL
    with pytest.raises(ToolError) as e:
        tool.prepare({}, {"mobile": "", "target": "x"})
    assert e.value.field == "mobile"
    with pytest.raises(ToolError):
        tool.prepare({}, {"mobile": "HELLO\n", "target": "HELLO\n"})
    bad = "ATOM      1  CA  ALA A   1      xx.xxx   0.000   0.000  1.00 20.00           C\n"
    with pytest.raises(ToolError) as e:
        sp.parse_atoms(bad)
    assert "line 1" in e.value.message
```

---

## FILE: tests/test_native_conservation.py

```python
"""native.conservation against Jalview 2.11.5.3 (executed oracle, references/golden/native/conservation_jalview.json)."""
import json

import pytest

from localbench.fsutil import ROOT
from localbench.native import conservation as cv
from localbench.native.base import ToolError
from localbench.native.examples_data import ALIGNMENT

GOLDEN = json.loads((ROOT / "references" / "golden" / "native" / "conservation_jalview.json").read_text(encoding="utf-8"))
RESEARCH_TEN = ["identical", "hydrophobic-mix", "charged-mix", "gaps-below-cut", "gaps-above-cut", "lowercase",
                "ragged-lengths", "nonstandard-X-B", "many-seqs-thresh", "dot-gaps"]


def test_golden_provenance():
    assert GOLDEN["oracle"] == "Jalview 2.11.5.3" and len(GOLDEN["oracle_jar_sha256"]) == 64
    assert len(GOLDEN["cases"]) >= 100


def test_the_ten_research_cases_are_preserved():
    names = [c["name"] for c in GOLDEN["cases"]]
    assert all(n in names for n in RESEARCH_TEN)


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=[c["name"] for c in GOLDEN["cases"]])
def test_matches_jalview(case):
    assert cv.consensus_symbols(case["sequences"], case["max_gap_pct"]) == case["jalview"]


def test_property_table_is_the_ten_amas_properties():
    assert cv.PROPERTY_NAMES == ["hydrophobic", "polar", "small", "positive", "negative", "charged", "aromatic",
                                 "aliphatic", "tiny", "proline"]
    for table in cv.PROPERTIES.values():
        assert table["-"] == 1 and set(table) >= set("ACDEFGHIKLMNPQRSTVWY")
    # spot checks from Taylor (1986) / Livingstone & Barton (1993)
    assert cv.PROPERTIES["aromatic"]["W"] == 1 and cv.PROPERTIES["aliphatic"]["I"] == 1
    assert cv.PROPERTIES["positive"]["K"] == 1 and cv.PROPERTIES["negative"]["K"] == 0
    assert cv.PROPERTIES["proline"]["P"] == 1 and sum(cv.PROPERTIES["proline"][a] for a in "ACDEFGHIKLMNQRSTVWY") == 0


def test_column_details_are_consistent_with_symbols():
    cols = cv.column_scores([l for l in ALIGNMENT.splitlines() if not l.startswith(">")])
    for c in cols:
        if c["symbol"] == "-":
            assert c["score"] is None and c["conserved_properties"] == {}
        else:
            assert c["score"] == len(c["conserved_properties"])
            assert c["symbol"] == (str(c["score"]) if c["score"] < 10 else ("*" if c["identical"] else "+"))
    assert cols[0]["symbol"] == "*" and cols[0]["identical"]           # M in every sequence


def test_gap_threshold_is_strict():
    # 1 gap of 4 = 25 %: scored only when max_gap_pct > 25
    assert cv.consensus_symbols(["A-", "AK", "AK", "AK"], 25)[1] == "-"
    assert cv.consensus_symbols(["A-", "AK", "AK", "AK"], 26)[1] != "-"


def test_tool_prepare_run_and_table():
    t = cv.TOOL
    inputs, warn = t.prepare({}, {"alignment": ALIGNMENT})
    res = t.run({"max_gap_pct": 25}, inputs)
    assert res["n_sequences"] == 5 and res["n_columns"] == 16 and len(res["symbols"]) == 16
    head, rows = t.table(res)
    assert len(rows) == 16 and head[:3] == ["column", "symbol", "score"]
    assert {r["name"] for r in t.evidence_results(res)} >= {"consensus_symbols", "mean_score"}


@pytest.mark.parametrize("text,code", [
    ("", "invalid_input"),
    ("MKV\n", "invalid_input"),                       # not FASTA
    (">a\nMK1V\n>b\n\n", "invalid_input"),             # empty record
    (">a\nMK#V\n", "invalid_input"),                  # invalid character
])
def test_bad_alignments(text, code):
    with pytest.raises(ToolError) as e:
        cv.TOOL.prepare({}, {"alignment": text})
    assert e.value.code == code and e.value.field == "alignment"


def test_warnings_for_ragged_and_ambiguous():
    _, w = cv.parse_alignment(">a\nMKB\n>b\nMK\n")
    assert any("different lengths" in x for x in w) and any("ambiguous" in x for x in w)
```

---

## FILE: tests/test_native_integration.py

```python
"""Native tools through the shared infrastructure: registry, catalogue, job engine, resource gate, exports,
evidence, HTTP API. EMBOSS behaviour must stay unchanged."""
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from localbench import evidence
from localbench.jobs import JobManager
from localbench.native import examples_data, registry
from localbench.native.base import RESULT_SCHEMA, ToolError
from localbench.registry.catalog import Catalog
from localbench.scheduler import ResourceExhausted, ResourceGate
from localbench.state import State

EX = examples_data.structure_examples()


@pytest.fixture
def jm(tmp_path):
    m = JobManager(workers=2, state=State(tmp_path / "state.db"))
    yield m
    m.pool.shutdown(wait=True)


# ---------------------------------------------------------------- registry / catalogue
def test_registry_and_catalogue():
    assert registry.ids() == ["native.conservation", "native.superpose"]
    c = Catalog()
    assert [s.id for s in c.all()] == ["emboss.pepstats", "emboss.iep", "emboss.pepinfo", "emboss.needle",
                                       "emboss.water"]           # EMBOSS list (current UI) unchanged
    assert [s.id for s in c.native()] == registry.ids()
    assert c.get("native.superpose").backend == "python:localbench.native.superpose"
    d = registry.describe("native.conservation")
    assert d["validation"]["oracle"].startswith("Jalview") and d["references"] and d["interface"]["inputs"] == ["alignment"]
    with pytest.raises(KeyError):
        registry.get("native.nope")


def test_every_native_tool_follows_the_contract():
    for tid in registry.ids():
        t = registry.get(tid)
        s = t.spec
        assert s.id == tid and s.backend.startswith("python:") and s.version and s.purpose
        assert t.method and t.references and t.validation.get("golden")
        assert any(p.type in ("structure", "alignment") for p in s.params)
        for p in s.params:
            assert p.label, f"{tid}.{p.name} needs a label for the UI"
            if p.type == "choice":
                assert p.default in [c[0] for c in p.choices]


# ---------------------------------------------------------------- job engine
def _wait(jm, job):
    return jm.wait(job["id"], timeout=60)


def test_superpose_job_end_to_end(jm):
    job = jm.submit("native.superpose", {"cycles": 5}, {"mobile": EX["helix_b"], "target": EX["helix_a"]})
    assert job["input_files"] == {"mobile": "mobile.pdb", "target": "target.pdb"}
    done = _wait(jm, job)
    assert done["status"] == "done", done.get("error")
    assert done["outputs"] == ["result.json", "mobile_superposed.pdb"]
    env = json.loads(jm.output_path(done["id"], "result.json").read_text(encoding="utf-8"))
    assert env["schema"] == RESULT_SCHEMA and env["tool"] == "native.superpose"
    assert env["params"]["atoms"] == "CA" and env["params"]["cutoff"] == 2.0   # defaults filled -> in config hash
    assert env["result"]["n_pairs"] == 30 and env["result"]["rmsd"] > 0


def test_identical_configuration_gives_identical_result_and_hash(jm):
    a = jm.submit("native.conservation", {}, {"alignment": examples_data.ALIGNMENT})
    b = jm.submit("native.conservation", {"max_gap_pct": 25}, {"alignment": examples_data.ALIGNMENT}, mode="guided")
    a, b = _wait(jm, a), _wait(jm, b)
    assert a["config"]["config_hash"] == b["config"]["config_hash"]
    ra = jm.output_path(a["id"], "result.json").read_bytes()
    assert ra == jm.output_path(b["id"], "result.json").read_bytes()


def test_typed_errors_at_submit_and_at_run(jm):
    with pytest.raises(ToolError) as e:
        jm.submit("native.conservation", {}, {"alignment": ">a\nMK#\n"})
    assert e.value.code == "invalid_input" and e.value.field == "alignment"
    with pytest.raises(ValueError):
        jm.submit("native.superpose", {"cutoff": -1}, {"mobile": EX["helix_a"], "target": EX["helix_a"]})
    with pytest.raises(ToolError):
        jm.submit("native.superpose", {}, {"mobile": EX["helix_a"], "target": EX["helix_a"], "extra": "x"})
    # valid files but nothing to pair -> fails at run time with a typed error in the job record
    job = jm.submit("native.superpose", {"mobile_chain": "Z"}, {"mobile": EX["helix_a"], "target": EX["helix_a"]})
    done = _wait(jm, job)
    assert done["status"] == "failed" and done["error_detail"]["code"] == "invalid_input"
    assert done["error_detail"]["field"] == "mobile_chain"


def test_emboss_spec_still_rejects_native_param_types(jm):
    with pytest.raises(ValueError):
        jm.configure("emboss.pepstats", {"bogus": 1}, {"sequence": "MKV"})


# ---------------------------------------------------------------- resource gate
def test_gate_rejects_impossible_jobs_and_limits_concurrency():
    g = ResourceGate(cpu_slots=1, budget_mb=100, probe=lambda: 10_000)
    with pytest.raises(ResourceExhausted):
        g.acquire(500)
    g.acquire(60)
    with pytest.raises(ResourceExhausted):
        g.acquire(10, timeout=0.2)                 # CPU slot taken
    g.release(60)
    g.acquire(10, timeout=0.2)
    g.release(10)
    assert g.status()["running"] == 0 and g.status()["reserved_mb"] == 0


def test_gate_waits_for_memory_then_proceeds():
    g = ResourceGate(cpu_slots=4, budget_mb=100, probe=lambda: None)
    g.acquire(80)
    started = []
    t = threading.Thread(target=lambda: (g.acquire(50, timeout=5), started.append(time.monotonic())))
    t0 = time.monotonic()
    t.start()
    time.sleep(0.3)
    assert not started
    g.release(80)
    t.join(5)
    assert started and started[0] - t0 >= 0.25
    g.release(50)


def test_gate_respects_low_free_memory_unless_idle():
    g = ResourceGate(cpu_slots=4, reserve_mb=500, budget_mb=10_000, probe=lambda: 600)
    g.acquire(200)                                 # idle machine: first job always admitted
    with pytest.raises(ResourceExhausted):
        g.acquire(200, timeout=0.2)                # 600 - 200 < reserve while another job runs
    g.release(200)


def test_failed_admission_is_reported_in_job(tmp_path):
    m = JobManager(workers=1, state=State(tmp_path / "s.db"), gate=ResourceGate(cpu_slots=1, budget_mb=1))
    job = m.submit("native.conservation", {}, {"alignment": examples_data.ALIGNMENT})
    done = m.wait(job["id"], 30)
    m.pool.shutdown(wait=True)
    assert done["status"] == "failed" and done["error_detail"]["code"] == "resource"


# ---------------------------------------------------------------- exports + evidence + HTTP
@pytest.fixture(scope="module")
def base():
    import server
    srv = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _post(base, path, body):
    req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _get(base, path, raw=False):
    with urllib.request.urlopen(base + path) as r:
        data = r.read()
        return data if raw else json.loads(data)


def test_http_native_tools_examples_and_resources(base):
    tools = _get(base, "/api/tools/native")
    assert [t["id"] for t in tools] == ["native.conservation", "native.superpose"]
    assert all({"params", "method", "references", "validation", "interface"} <= set(t) for t in tools)
    ex = _get(base, "/api/native/examples")
    assert set(ex) == {"native.superpose", "native.conservation"}
    assert {"cpu_slots", "budget_mb"} <= set(_get(base, "/api/resources"))
    assert [t["id"] for t in _get(base, "/api/tools")][0] == "emboss.pepstats"    # EMBOSS listing unchanged


def test_http_superpose_job_exports_and_crosschecked_evidence(base):
    import server
    ex = _get(base, "/api/native/examples")["native.superpose"]["dimer"]
    code, job = _post(base, "/api/jobs", {"tool": "native.superpose", "inputs": ex["inputs"], "params": ex["params"]})
    assert code == 201
    server.JOBS.wait(job["id"])
    p = _get(base, f"/api/jobs/{job['id']}")
    assert p["status"] == "done" and p["results"]["n_pairs"] == 20
    ev = p["evidence"]
    evidence.validate(ev)
    assert ev["verification"]["status"] == "cross-checked"                   # Biopython SVD agrees
    assert ev["verification"]["checks"][0]["reference"].startswith("Biopython")
    j1 = _get(base, f"/api/jobs/{job['id']}/export/json", raw=True)
    csv = _get(base, f"/api/jobs/{job['id']}/export/csv", raw=True).decode()
    assert csv.splitlines()[1] == "mobile_atom,target_atom,distance_A,kept"
    z = _get(base, f"/api/jobs/{job['id']}/export/zip", raw=True)
    code, job2 = _post(base, "/api/jobs", {"tool": "native.superpose", "inputs": ex["inputs"], "params": ex["params"],
                                           "mode": "guided"})
    server.JOBS.wait(job2["id"])
    assert _get(base, f"/api/jobs/{job2['id']}/export/json", raw=True) == j1
    assert _get(base, f"/api/jobs/{job2['id']}/export/zip", raw=True) == z


def test_http_conservation_job_and_typed_error(base):
    import server
    code, job = _post(base, "/api/jobs", {"tool": "native.conservation",
                                          "inputs": {"alignment": examples_data.ALIGNMENT}})
    assert code == 201
    server.JOBS.wait(job["id"])
    p = _get(base, f"/api/jobs/{job['id']}")
    assert p["results"]["symbols"] and p["evidence"]["verification"]["status"] == "reference-only"
    code, err = _post(base, "/api/jobs", {"tool": "native.conservation", "inputs": {"alignment": "not fasta"}})
    assert code == 400 and err["code"] == "invalid_input" and err["field"] == "alignment"
```

---

## FILE: validation/native/make_golden_superpose.py

```python
"""Generate references/golden/native/superpose_pymol.json by EXECUTING PyMOL open-source 3.1.0.

Run once, outside the product (PyMOL is not a LocalBench dependency):
    python -I validation/native/make_golden_superpose.py <pymol_rt_dir>
<pymol_rt_dir> holds pymol_rt.py (REA-Research/validation/pymol), which loads the unmodified _cmd.pyd headless
from an isolated runtime. Cases are deterministic (seeded); coordinates are rounded to 4 decimals before they
are given to PyMOL, and the golden stores exactly those numbers, so LocalBench reads identical input.

Recorded per case: RMSD returned by cmd.fit, final/initial atom counts and rejection log parsed from PyMOL's
own feedback, and the mobile coordinates after PyMOL moved them (validates the transform, not only the RMSD).
"""
import hashlib
import json
import math
import os
import pathlib
import random
import re
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, sys.argv[1])
from pymol_rt import cmd, pymol                     # noqa: E402  (real PyMOL)
from chempy import models, Atom                     # noqa: E402

sys.path.insert(0, str(ROOT / "engine"))
from localbench.native import examples_data                # noqa: E402

r4 = lambda v: round(v, 4)  # noqa: E731


AA = ["ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS", "ILE", "LEU", "LYS", "MET", "PHE", "PRO",
      "SER", "THR", "TRP", "TYR", "VAL"]


def load(name, coords):
    m = models.Indexed()
    for i, c in enumerate(coords, 1):
        a = Atom(); a.name = "CA"; a.resn = AA[(i * 7) % 20]; a.resi = str(i); a.resi_number = i
        a.chain = "A"; a.symbol = "C"; a.coord = list(c); m.add_atom(a)
    cmd.delete(name); cmd.load_model(m, name)


class Capture:
    """FD-level capture: PyMOL feedback is written by C code, not via sys.stdout."""
    def __enter__(self):
        sys.stdout.flush()
        self.f = tempfile.TemporaryFile(mode="w+b")
        self.saved = os.dup(1)
        os.dup2(self.f.fileno(), 1)
        return self

    def __exit__(self, *a):
        sys.stdout.flush()
        os.dup2(self.saved, 1)
        os.close(self.saved)
        self.f.seek(0)
        self.text = self.f.read().decode("utf-8", "replace")
        self.f.close()


def pymol_fit(mob_sel, tgt_sel, cutoff, cycles):
    with Capture() as c:
        try:
            rms = cmd.fit(mob_sel, tgt_sel, cutoff=cutoff, cycles=cycles, quiet=0)
            err = None
        except Exception as e:  # noqa: BLE001
            rms, err = None, str(e)
    t = c.text
    m = re.findall(r"RMSD =\s+([\d.]+) \((\d+) to (\d+) atoms\)", t)
    rej = [{"rejected": int(a), "cycle": int(b), "rmsd_before_2dp": float(r)}
           for a, b, r in re.findall(r"(\d+) atoms rejected during cycle (\d+) \(RMSD=([\d.]+)\)", t)]
    return {"command": "fit", "effective_cutoff": float(int(cutoff)),
            "rmsd": rms, "n_final": int(m[-1][1]) if m else None, "rejections": rej,
            "kabsch_fallback_warning": "falling back on iteration" in t,
            "no_atoms_left": "no atoms left" in t, "error": err}


def pymol_align(mob_sel, tgt_sel, cutoff, cycles):
    """cmd.align passes cutoff as float to ExecutiveRMS (cmd.fit truncates it to int: ExecutiveFit(int cutoff))."""
    err = None
    with Capture() as c:
        try:
            r = cmd.align(mob_sel, tgt_sel, cutoff=cutoff, cycles=cycles, quiet=0, transform=1)
        except Exception as e:  # noqa: BLE001
            r, err = (None,) * 5, str(e) or type(e).__name__
    rej = [{"rejected": int(a), "cycle": int(b), "rmsd_before_2dp": float(x)}
           for a, b, x in re.findall(r"(\d+) atoms rejected during cycle (\d+) \(RMSD=([\d.]+)\)", c.text)]
    return {"command": "align", "effective_cutoff": float(cutoff), "rmsd": r[0], "n_final": r[1], "cycles": r[2],
            "rmsd_initial": r[3], "n_initial": r[4], "rejections": rej, "no_atoms_left": "no atoms left" in c.text,
            "error": err, "feedback_tail": c.text[-300:] if err else None}


def rot(axis, ang):
    n = math.sqrt(sum(x * x for x in axis)); x, y, z = (a / n for a in axis)
    c, s = math.cos(ang), math.sin(ang); C = 1 - c
    return [[c+x*x*C, x*y*C-z*s, x*z*C+y*s], [y*x*C+z*s, c+y*y*C, y*z*C-x*s], [z*x*C-y*s, z*y*C+x*s, c+z*z*C]]


def move(R, t, p):
    return tuple(sum(R[a][b] * p[b] for b in range(3)) + t[a] for a in range(3))


def coord_cases():
    rnd = random.Random(20261206)
    cases = []

    def add(name, P, Q, cutoff=2.0, cycles=5, tol=1e-4):
        cases.append({"name": name, "mobile": [[r4(x) for x in p] for p in P],
                      "target": [[r4(x) for x in q] for q in Q], "cutoff": cutoff, "cycles": cycles, "tol_A": tol})

    def cloud(n, span=10.0):
        return [(rnd.uniform(-span, span), rnd.uniform(-span, span), rnd.uniform(-span, span)) for _ in range(n)]

    def rigid(P, noise=0.0):
        R = rot((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1)), rnd.uniform(0, math.pi))
        t = (rnd.uniform(-20, 20), rnd.uniform(-20, 20), rnd.uniform(-20, 20))
        return [tuple(x + rnd.gauss(0, noise) for x in move(R, t, p)) for p in P]

    # 1. the four research cases (same RNG as REA-Research rms_refine_blind.py)
    r42 = random.Random(42)
    P = [(r42.uniform(-10, 10), r42.uniform(-10, 10), r42.uniform(-10, 10)) for _ in range(50)]
    R = rot((0.0, 0.6, 0.8), 1.1); t = (3.0, -2.0, 5.0)
    Q = [move(R, t, p) for p in P]
    Qn = [tuple(x + r42.gauss(0, 0.3) for x in q) for q in Q]
    Qo = list(Qn)
    for i in range(5):
        Qo[i] = tuple(x + 8.0 for x in Qo[i])
    add("research: exact rigid copy", P, Q)
    add("research: gaussian noise 0.3A", P, Qn)
    add("research: noise + 5 outliers (+8A)", P, Qo)
    add("research: cycles=0", P, Qo, cycles=0)
    # 2. sizes x noise
    for n in (3, 10, 50, 200, 1000):
        for noise in (0.0, 0.1, 1.0):
            P = cloud(n)
            add(f"rigid n={n} noise={noise}", P, rigid(P, noise))
    # 3. outlier counts x cutoffs x cycles
    for k in (1, 5, 20, 40):
        P = cloud(100)
        Q = rigid(P, 0.2)
        for i in rnd.sample(range(100), k):
            Q[i] = tuple(x + rnd.uniform(4, 12) * rnd.choice((-1, 1)) for x in Q[i])
        for cutoff in (1.0, 1.5, 2.0, 3.0):
            for cycles in (1, 2, 5, 10):
                add(f"outliers k={k} cutoff={cutoff} cycles={cycles}", P, Q, cutoff, cycles)
    # 4. graded outliers -> rejections spread over several cycles
    P = cloud(120)
    Q = rigid(P, 0.15)
    for i in range(30):
        Q[i] = tuple(x + 0.25 * (i + 1) for x in Q[i])
    for cutoff in (1.2, 1.5, 2.0):
        add(f"graded outliers cutoff={cutoff} cycles=20", P, Q, cutoff, 20)
    # 5. degenerate geometry
    line = [(1.5 * i, 0.0, 0.0) for i in range(20)]
    plane = [(rnd.uniform(-8, 8), rnd.uniform(-8, 8), 0.0) for _ in range(30)]
    for name, S in (("collinear 20", line), ("planar 30", plane), ("triangle", [(0, 0, 0), (3, 0, 0), (0, 4, 0)]),
                    ("two points", [(0, 0, 0), (5, 0, 0)]), ("single point", [(1.0, 2.0, 3.0)])):
        for rname, RR in (("rot 1.1", rot((0, 0.6, 0.8), 1.1)), ("rot pi", rot((1, 0, 0), math.pi))):
            Q = [tuple(x + rnd.gauss(0, 0.05) for x in move(RR, (3.0, -2.0, 5.0), p)) for p in S]
            add(f"degenerate {name} {rname}", S, Q, cycles=0)
            add(f"degenerate {name} {rname} cycles=5", S, Q, cycles=5)
    # 6. numerically awkward: far from origin, tiny structure, exact copy (rmsd 0 stops refinement)
    P = cloud(60)
    add("far from origin (+1000A)", P, [tuple(x + 1000.0 for x in q) for q in rigid(P, 0.3)], tol=5e-3)
    P = cloud(40, span=0.05)
    add("tiny structure (0.1A span)", P, rigid(P, 0.001))
    P = cloud(30)
    add("identical coordinates", P, P)
    add("cutoff 0 (no refinement)", P, rigid(P, 0.5), cutoff=0.0)
    # 7. aggressive cutoff: PyMOL ends with no atoms left
    P = cloud(25)
    add("cutoff 0.01 (all rejected)", P, rigid(P, 0.5), cutoff=0.01, cycles=5)
    return cases


def main():
    out = {"generator": "validation/native/make_golden_superpose.py", "oracle": "PyMOL open-source 3.1.0",
           "oracle_binary_sha256": hashlib.sha256(pathlib.Path(pymol._cmd.__file__).read_bytes()).hexdigest(),
           "settings": {"fit_kabsch": cmd.get("fit_kabsch"), "fit_iterations": cmd.get("fit_iterations")},
           "coordinate_cases": [], "structure_cases": []}
    for c in coord_cases():
        load("mob", c["mobile"]); load("tgt", c["target"])
        res = pymol_fit("mob", "tgt", c["cutoff"], c["cycles"])
        ok = res["rmsd"] is not None and not res["no_atoms_left"]
        res["mobile_after"] = [[r4(x) for x in p] for p in cmd.get_coords("mob").tolist()] if ok else None
        c["pymol"] = res
        if c["cutoff"] != int(c["cutoff"]) and len(c["mobile"]) >= 3:
            # non-integer cutoff: also run cmd.align, which keeps the float cutoff
            load("mob", c["mobile"]); load("tgt", c["target"])
            a = pymol_align("mob", "tgt", c["cutoff"], c["cycles"])
            a["mobile_after"] = [[r4(x) for x in p] for p in cmd.get_coords("mob").tolist()] if a["rmsd"] is not None else None
            c["pymol_align"] = a
        out["coordinate_cases"].append(c)
    # structure files: pairing by chain / residue number / atom name through PDB text
    ex = examples_data.structure_examples()
    for name, (mob_key, tgt_key, sel, kw) in {
            "helix CA": ("helix_a", "helix_b", "name CA", {"atoms": "CA"}),
            "helix backbone": ("helix_a", "helix_b", "name N+CA+C+O", {"atoms": "backbone"}),
            "helix CA cutoff 1.5 cycles 10": ("helix_a", "helix_b", "name CA", {"atoms": "CA", "cutoff": 1.5, "cycles": 10}),
            "two-chain CA, chain B onto chain A": ("dimer", "dimer", None, {"atoms": "CA", "mobile_chain": "B",
                                                                            "target_chain": "A"}),
    }.items():
        cmd.delete("all")
        cmd.read_pdbstr(ex[mob_key], "mob")
        cmd.read_pdbstr(ex[tgt_key], "tgt")
        if sel is None:      # chain B onto chain A of the same file: PyMOL pairs by identifiers, so use pair_fit
            msel, tsel = "mob and chain B and name CA", "tgt and chain A and name CA"
            with Capture() as c:
                rms = cmd.pair_fit(msel, tsel, quiet=0)
            res = {"rmsd": rms, "n_final": cmd.count_atoms(msel), "rejections": [], "error": None,
                   "note": "pair_fit (atom order) because chain identifiers differ"}
            kw["match"] = "order"
        else:
            res = pymol_fit(f"mob and {sel}", f"tgt and {sel}", kw.get("cutoff", 2.0), kw.get("cycles", 5))
        out["structure_cases"].append({"name": name, "mobile": mob_key, "target": tgt_key, "params": kw,
                                       "pymol": res, "tol_A": 1e-4})
    dst = ROOT / "references" / "golden" / "native" / "superpose_pymol.json"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(dst, len(out["coordinate_cases"]), "coordinate cases,", len(out["structure_cases"]), "structure cases")


if __name__ == "__main__":
    main()
```

---

## FILE: validation/native/make_golden_conservation.py

```python
"""Generate references/golden/native/conservation_jalview.json by EXECUTING Jalview 2.11.5.3.

    python -I validation/native/make_golden_conservation.py <jalview-all.jar> <java_bin_dir>

Compiles BatchCons.java into a temporary directory, runs all cases in one JVM, and stores input + Jalview output.
"""
import hashlib
import json
import pathlib
import random
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
JAR, JBIN = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
sys.path.insert(0, str(ROOT / "engine"))
from localbench.native.examples_data import ALIGNMENT  # noqa: E402

AA = "ACDEFGHIKLMNPQRSTVWY"


def cases():
    out = []

    def add(name, seqs, max_gap=25):
        out.append({"name": name, "max_gap_pct": max_gap, "sequences": list(seqs)})

    # the ten research cases (REA-Research/validation/jalview, 10/10 there)
    add("identical", ["ACDEFG"] * 3)
    add("hydrophobic-mix", ["ILVF", "LIVF", "VLIF", "ILVW"])
    add("charged-mix", ["DEKR", "EDRK", "KRDE"])
    add("gaps-below-cut", ["A-C", "A-C", "AGC", "ATC"], 50)
    add("gaps-above-cut", ["A-C", "A-C", "AGC", "ATC"])
    add("lowercase", ["acde", "ACDE", "aCdE"])
    add("ragged-lengths", ["ACDEF", "ACD", "ACDEFGH"], 60)
    add("nonstandard-X-B", ["AXB", "AXB", "AYB"])
    add("many-seqs-thresh", ["AL"] * 33 + ["KL"])
    add("dot-gaps", ["A.C", "A.C", "ADC", "AEC", "AFC"], 40)
    # edge cases
    add("single sequence", ["MKVLAAGIDEHW"])
    add("all-gap column", ["A-C", "A-C", "A-C"], 100)
    add("ambiguity codes Z J O U", ["AZJOU", "AZJOU", "AZJOU"])
    add("Z vs E", ["Z", "E", "E"])
    add("B vs D/N", ["B", "D", "N"])
    add("B with gaps", ["B", "-", "-"], 100)
    add("B only", ["B", "B", "B"])
    add("B with X (gap-like)", ["B", "X", "X"], 100)
    add("B below threshold among 34", ["L"] * 33 + ["B"])
    add("B against every residue", [f"B{r}" for r in AA])
    for r in AA:
        add(f"B and {r}", ["B", r], 100)
    add("X vs residues", ["X", "A", "A", "A"])
    add("stop symbol", ["A*", "A*", "AK"])
    add("dash and dot mixed", ["A-.C", "A.-C", "AKRC", "AKRC"], 75)
    add("gap pct equal to cut", ["A-", "AK", "AK", "AK"], 25)
    add("max gap 0", ["AC", "AC", "A-"], 0)
    add("max gap 100", ["A-", "--", "--"], 100)
    add("property-identical (I/L/V)", ["I", "L", "V"])
    add("only aromatic shared (F/W/Y/H)", ["F", "W", "Y", "H"])
    for n in (33, 34, 66, 67, 100):          # threshold = 3 * n // 100 boundaries
        add(f"threshold n={n}, one odd residue", ["L"] * (n - 1) + ["D"])
        add(f"threshold n={n}, two odd residues", ["L"] * (n - 2) + ["D", "D"])
        add(f"threshold n={n}, one gap", ["L"] * (n - 1) + ["-"])
    add("example alignment", [l for l in ALIGNMENT.splitlines() if not l.startswith(">")])
    rnd = random.Random(20261206)
    for k in range(40):
        n, w = rnd.randint(2, 40), rnd.randint(5, 40)
        pool = rnd.choice([AA, "ILVFMWYC", "DEKRHNQ", AA + "--", AA + "-.BZX"])
        base = [rnd.choice(AA) for _ in range(w)]
        seqs = ["".join(b if rnd.random() < 0.6 else rnd.choice(pool) for b in base) for _ in range(n)]
        add(f"random #{k} n={n} w={w}", seqs, rnd.choice([0, 10, 25, 50, 100]))
    return out


def main():
    cs = cases()
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([str(JBIN / "javac"), "-cp", str(JAR), "-d", tmp,
                        str(pathlib.Path(__file__).with_name("BatchCons.java"))], check=True)
        stdin = "".join(f"{c['max_gap_pct']}\t{','.join(c['sequences'])}\n" for c in cs)
        p = subprocess.run([str(JBIN / "java"), "-cp", f"{JAR};{tmp}", "BatchCons"], input=stdin,
                           capture_output=True, text=True, encoding="utf-8", check=True)
    lines = p.stdout.splitlines()
    assert len(lines) == len(cs), (len(lines), len(cs), p.stderr[-2000:])
    for c, l in zip(cs, lines):
        c["jalview"] = l
    out = {"generator": "validation/native/make_golden_conservation.py", "oracle": "Jalview 2.11.5.3",
           "oracle_jar_sha256": hashlib.sha256(JAR.read_bytes()).hexdigest(),
           "call": "Conservation.calculateConservation(name, seqs, 0, width-1, posOrNeg=false, maxGapPct, calcNow=false)"
                   ".getConsSequence()", "cases": cs}
    dst = ROOT / "references" / "golden" / "native" / "conservation_jalview.json"
    dst.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print(dst, len(cs), "cases")


if __name__ == "__main__":
    main()
```

---

## FILE: validation/native/BatchCons.java

```java
import java.io.*;
import java.util.*;
import jalview.analysis.Conservation;
import jalview.datamodel.Sequence;
import jalview.datamodel.SequenceI;

/**
 * Oracle harness (LocalBench validation only; Jalview is not a LocalBench dependency).
 * Runs the shipped Jalview 2.11.5.3 Conservation class on many alignments in one JVM.
 * stdin: one case per line, "maxGapPct<TAB>seq1,seq2,..."; stdout: the consensus symbol string per line.
 * Usage: java -cp jalview-all.jar;<dir> BatchCons < cases.tsv
 */
public class BatchCons {
  public static void main(String[] a) throws IOException {
    BufferedReader in = new BufferedReader(new InputStreamReader(System.in, "UTF-8"));
    String line;
    while ((line = in.readLine()) != null) {
      if (line.isEmpty()) continue;
      String[] f = line.split("\t", 2);
      int maxGap = Integer.parseInt(f[0]);
      List<SequenceI> seqs = new ArrayList<>();
      int i = 0, width = 0;
      for (String s : f[1].split(",")) {
        seqs.add(new Sequence("s" + (i++), s));
        width = Math.max(width, s.length());
      }
      Conservation c = Conservation.calculateConservation("cons", seqs, 0, width - 1, false, maxGap, false);
      System.out.println(c.getConsSequence().getSequenceAsString());
    }
  }
}
```

---

## FILE: references/golden/native/conservation_jalview.json

```json
{
 "generator": "validation/native/make_golden_conservation.py",
 "oracle": "Jalview 2.11.5.3",
 "oracle_jar_sha256": "5691657031ec9019f1ee75208be52aa0315581cc7574b4c7a906fa10d589c90e",
 "call": "Conservation.calculateConservation(name, seqs, 0, width-1, posOrNeg=false, maxGapPct, calcNow=false).getConsSequence()",
 "cases": [
  {
   "name": "identical",
   "max_gap_pct": 25,
   "sequences": [
    "ACDEFG",
    "ACDEFG",
    "ACDEFG"
   ],
   "jalview": "******"
  },
  {
   "name": "hydrophobic-mix",
   "max_gap_pct": 25,
   "sequences": [
    "ILVF",
    "LIVF",
    "VLIF",
    "ILVW"
   ],
   "jalview": "9+99"
  },
  {
   "name": "charged-mix",
   "max_gap_pct": 25,
   "sequences": [
    "DEKR",
    "EDRK",
    "KRDE"
   ],
   "jalview": "6767"
  },
  {
   "name": "gaps-below-cut",
   "max_gap_pct": 50,
   "sequences": [
    "A-C",
    "A-C",
    "AGC",
    "ATC"
   ],
   "jalview": "*-*"
  },
  {
   "name": "gaps-above-cut",
   "max_gap_pct": 25,
   "sequences": [
    "A-C",
    "A-C",
    "AGC",
    "ATC"
   ],
   "jalview": "*-*"
  },
  {
   "name": "lowercase",
   "max_gap_pct": 25,
   "sequences": [
    "acde",
    "ACDE",
    "aCdE"
   ],
   "jalview": "****"
  },
  {
   "name": "ragged-lengths",
   "max_gap_pct": 60,
   "sequences": [
    "ACDEF",
    "ACD",
    "ACDEFGH"
   ],
   "jalview": "***32--"
  },
  {
   "name": "nonstandard-X-B",
   "max_gap_pct": 25,
   "sequences": [
    "AXB",
    "AXB",
    "AYB"
   ],
   "jalview": "*3*"
  },
  {
   "name": "many-seqs-thresh",
   "max_gap_pct": 25,
   "sequences": [
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "AL",
    "KL"
   ],
   "jalview": "+*"
  },
  {
   "name": "dot-gaps",
   "max_gap_pct": 40,
   "sequences": [
    "A.C",
    "A.C",
    "ADC",
    "AEC",
    "AFC"
   ],
   "jalview": "*-*"
  },
  {
   "name": "single sequence",
   "max_gap_pct": 25,
   "sequences": [
    "MKVLAAGIDEHW"
   ],
   "jalview": "************"
  },
  {
   "name": "all-gap column",
   "max_gap_pct": 100,
   "sequences": [
    "A-C",
    "A-C",
    "A-C"
   ],
   "jalview": "*-*"
  },
  {
   "name": "ambiguity codes Z J O U",
   "max_gap_pct": 25,
   "sequences": [
    "AZJOU",
    "AZJOU",
    "AZJOU"
   ],
   "jalview": "*****"
  },
  {
   "name": "Z vs E",
   "max_gap_pct": 25,
   "sequences": [
    "Z",
    "E",
    "E"
   ],
   "jalview": "3"
  },
  {
   "name": "B vs D/N",
   "max_gap_pct": 25,
   "sequences": [
    "B",
    "D",
    "N"
   ],
   "jalview": "0"
  },
  {
   "name": "B with gaps",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "-",
    "-"
   ],
   "jalview": "*"
  },
  {
   "name": "B only",
   "max_gap_pct": 25,
   "sequences": [
    "B",
    "B",
    "B"
   ],
   "jalview": "*"
  },
  {
   "name": "B with X (gap-like)",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "X",
    "X"
   ],
   "jalview": "+"
  },
  {
   "name": "B below threshold among 34",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "B"
   ],
   "jalview": "+"
  },
  {
   "name": "B against every residue",
   "max_gap_pct": 25,
   "sequences": [
    "BA",
    "BC",
    "BD",
    "BE",
    "BF",
    "BG",
    "BH",
    "BI",
    "BK",
    "BL",
    "BM",
    "BN",
    "BP",
    "BQ",
    "BR",
    "BS",
    "BT",
    "BV",
    "BW",
    "BY"
   ],
   "jalview": "*0"
  },
  {
   "name": "B and A",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "A"
   ],
   "jalview": "0"
  },
  {
   "name": "B and C",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "C"
   ],
   "jalview": "0"
  },
  {
   "name": "B and D",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "D"
   ],
   "jalview": "0"
  },
  {
   "name": "B and E",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "E"
   ],
   "jalview": "0"
  },
  {
   "name": "B and F",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "F"
   ],
   "jalview": "0"
  },
  {
   "name": "B and G",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "G"
   ],
   "jalview": "0"
  },
  {
   "name": "B and H",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "H"
   ],
   "jalview": "0"
  },
  {
   "name": "B and I",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "I"
   ],
   "jalview": "0"
  },
  {
   "name": "B and K",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "K"
   ],
   "jalview": "0"
  },
  {
   "name": "B and L",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "L"
   ],
   "jalview": "0"
  },
  {
   "name": "B and M",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "M"
   ],
   "jalview": "0"
  },
  {
   "name": "B and N",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "N"
   ],
   "jalview": "0"
  },
  {
   "name": "B and P",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "P"
   ],
   "jalview": "0"
  },
  {
   "name": "B and Q",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "Q"
   ],
   "jalview": "0"
  },
  {
   "name": "B and R",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "R"
   ],
   "jalview": "0"
  },
  {
   "name": "B and S",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "S"
   ],
   "jalview": "0"
  },
  {
   "name": "B and T",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "T"
   ],
   "jalview": "0"
  },
  {
   "name": "B and V",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "V"
   ],
   "jalview": "0"
  },
  {
   "name": "B and W",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "W"
   ],
   "jalview": "0"
  },
  {
   "name": "B and Y",
   "max_gap_pct": 100,
   "sequences": [
    "B",
    "Y"
   ],
   "jalview": "0"
  },
  {
   "name": "X vs residues",
   "max_gap_pct": 25,
   "sequences": [
    "X",
    "A",
    "A",
    "A"
   ],
   "jalview": "3"
  },
  {
   "name": "stop symbol",
   "max_gap_pct": 25,
   "sequences": [
    "A*",
    "A*",
    "AK"
   ],
   "jalview": "*4"
  },
  {
   "name": "dash and dot mixed",
   "max_gap_pct": 75,
   "sequences": [
    "A-.C",
    "A.-C",
    "AKRC",
    "AKRC"
   ],
   "jalview": "*43*"
  },
  {
   "name": "gap pct equal to cut",
   "max_gap_pct": 25,
   "sequences": [
    "A-",
    "AK",
    "AK",
    "AK"
   ],
   "jalview": "*-"
  },
  {
   "name": "max gap 0",
   "max_gap_pct": 0,
   "sequences": [
    "AC",
    "AC",
    "A-"
   ],
   "jalview": "--"
  },
  {
   "name": "max gap 100",
   "max_gap_pct": 100,
   "sequences": [
    "A-",
    "--",
    "--"
   ],
   "jalview": "3-"
  },
  {
   "name": "property-identical (I/L/V)",
   "max_gap_pct": 25,
   "sequences": [
    "I",
    "L",
    "V"
   ],
   "jalview": "9"
  },
  {
   "name": "only aromatic shared (F/W/Y/H)",
   "max_gap_pct": 25,
   "sequences": [
    "F",
    "W",
    "Y",
    "H"
   ],
   "jalview": "7"
  },
  {
   "name": "threshold n=33, one odd residue",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "D"
   ],
   "jalview": "4"
  },
  {
   "name": "threshold n=33, two odd residues",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "D",
    "D"
   ],
   "jalview": "4"
  },
  {
   "name": "threshold n=33, one gap",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "-"
   ],
   "jalview": "2"
  },
  {
   "name": "threshold n=34, one odd residue",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "D"
   ],
   "jalview": "+"
  },
  {
   "name": "threshold n=34, two odd residues",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "D",
    "D"
   ],
   "jalview": "4"
  },
  {
   "name": "threshold n=34, one gap",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "-"
   ],
   "jalview": "*"
  },
  {
   "name": "threshold n=66, one odd residue",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "D"
   ],
   "jalview": "+"
  },
  {
   "name": "threshold n=66, two odd residues",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "D",
    "D"
   ],
   "jalview": "4"
  },
  {
   "name": "threshold n=66, one gap",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "-"
   ],
   "jalview": "*"
  },
  {
   "name": "threshold n=67, one odd residue",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "D"
   ],
   "jalview": "+"
  },
  {
   "name": "threshold n=67, two odd residues",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "D",
    "D"
   ],
   "jalview": "+"
  },
  {
   "name": "threshold n=67, one gap",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "-"
   ],
   "jalview": "*"
  },
  {
   "name": "threshold n=100, one odd residue",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "D"
   ],
   "jalview": "+"
  },
  {
   "name": "threshold n=100, two odd residues",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "D",
    "D"
   ],
   "jalview": "+"
  },
  {
   "name": "threshold n=100, one gap",
   "max_gap_pct": 25,
   "sequences": [
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "L",
    "-"
   ],
   "jalview": "*"
  },
  {
   "name": "example alignment",
   "max_gap_pct": 25,
   "sequences": [
    "MKVLAAGIDEHW-LPS",
    "MKILASGLDERW-LPT",
    "MRVIAAGVEEKWALPS",
    "MKVLGAGIDEHF--PA",
    "MKLLAAGIDQHW-LPS"
   ],
   "jalview": "*99++8*99889-2*7"
  },
  {
   "name": "random #0 n=40 w=9",
   "max_gap_pct": 100,
   "sequences": [
    "MQENQKRLD",
    "EVHPNEHLC",
    "QVNNIERLN",
    "DVNPIAELC",
    "EVNPIQRLH",
    "MVEPIARLC",
    "MVNPQHRQN",
    "MHNPIRRLC",
    "MVNPKARHC",
    "MDNHRANRQ",
    "DVNPDARLH",
    "MVQPIRRLC",
    "MVNRENKLC",
    "HQQPIKRLC",
    "MNDPQARHR",
    "DNNPNARHC",
    "MENPEARQC",
    "MNHPIARLC",
    "KVNPEADEC",
    "EVNEKAEQD",
    "RENPKADLR",
    "HNHREAQRC",
    "MVDKQENLC",
    "MVNPDANLC",
    "MDNPIAHKC",
    "MQNQNAQNE",
    "MENQRARLC",
    "HNNPRARDC",
    "RVNERARHK",
    "NVNKIQNLC",
    "MVNQNRRRC",
    "MKNPRANRK",
    "HVQKDRRLN",
    "EVNPNAQLC",
    "QDRPINRLE",
    "MQKPIADLC",
    "MQNNIARLC",
    "QENQKRREK",
    "KVNPIAQLC",
    "QVNHIDRLC"
   ],
   "jalview": "344233433"
  },
  {
   "name": "random #1 n=20 w=7",
   "max_gap_pct": 10,
   "sequences": [
    "MVTMDAK",
    "NMIWVAK",
    "NVIWDAK",
    "NALTDAK",
    "NATTLAI",
    "NATTDAV",
    "NAWTIVK",
    "VATTDAM",
    "NMIFDAM",
    "NALYDAK",
    "NALTDAK",
    "MYLIDAL",
    "LATTDAL",
    "NATMFVC",
    "LCITDCK",
    "NFTFDAK",
    "NATYDAL",
    "NATTDAW",
    "NICFDAM",
    "NITTDAK"
   ],
   "jalview": "6566384"
  },
  {
   "name": "random #2 n=30 w=5",
   "max_gap_pct": 10,
   "sequences": [
    "HMPMV",
    "HMKKI",
    "HMKIG",
    "TMKKM",
    "HRTKW",
    "IAEKI",
    "HMHKA",
    "HVKWI",
    "HMKKI",
    "HRKDI",
    "SCKFI",
    "HMKKI",
    "HMKNI",
    "HYKPE",
    "EMTKS",
    "HTSKI",
    "HMNMI",
    "VLKKW",
    "HPKKE",
    "HGKKI",
    "HMYKA",
    "HMGEI",
    "FMKKK",
    "HMNKQ",
    "HYIQI",
    "HNFAI",
    "HMKKI",
    "HMKKK",
    "HYKKI",
    "HMKGW"
   ],
   "jalview": "11001"
  },
  {
   "name": "random #3 n=32 w=8",
   "max_gap_pct": 50,
   "sequences": [
    "GPDDKLNV",
    "GLQDKPNV",
    "SLNDKLNV",
    "SCTHKMMH",
    "SPDMRHED",
    "SNEDKLNP",
    "SPIDKLNV",
    "SPWFKLLV",
    "GGNHKLNV",
    "SPGDYLKV",
    "VPYDKLNV",
    "SPDDKLNV",
    "SAYDVLSW",
    "VPDRKLNV",
    "SPVDALAY",
    "SKDDKLNV",
    "GHQMKPNQ",
    "SADDKFNV",
    "CPQDKDNV",
    "HPDDKLLV",
    "SLDPKLNP",
    "SWKDELNV",
    "SPSLKLSV",
    "SPMHVLCE",
    "SPTISLNT",
    "SPYDFLNW",
    "WPDPKLNV",
    "SRDDKLNV",
    "MCDDKHEV",
    "SPQDICNV",
    "SPDDHSKV",
    "SPDDKLLV"
   ],
   "jalview": "21111021"
  },
  {
   "name": "random #4 n=21 w=19",
   "max_gap_pct": 50,
   "sequences": [
    "FDEQGYWVRALELTDLKMG",
    "VAQFRDWVPTLVETDIKTI",
    "KADAMGKFHTAYTTGGKTR",
    "ITWYRDWYPLLRSGDCQTG",
    "YADFVGVVMNIFLYDNCTG",
    "NMDFRGWPPTVYLTIDKTG",
    "FQDHDFWMPWLNLTFGRGH",
    "PADFECVVPTHDITDGKPG",
    "FADPRGWVPTLDCSDMPTG",
    "FWDFRCWVYTLMLTHGKKL",
    "QADFYHWIPKLEGTDGKSG",
    "VADCRGWGRTRDLTYGKTN",
    "FADFRGGVPIRDLHDEKGT",
    "CAPFRGPVPTLQLIDMSTG",
    "FYDVRGWRPMLDLLDCMTG",
    "FADARGWVPILDLLTGQTG",
    "KANTRGWVPWLTLFTGYTQ",
    "FADFRGWVPTLKLTDGKEM",
    "FDDQRTMRPTLDLTDRKTG",
    "VVPPQGWVPTLMLVDGKTK",
    "FADMRGMVHTLDLRISKTG"
   ],
   "jalview": "2231121132223212222"
  },
  {
   "name": "random #5 n=29 w=8",
   "max_gap_pct": 10,
   "sequences": [
    "DFDFKRDD",
    "NFQFNEED",
    "KHQQNRDD",
    "DFQDNDDD",
    "DFQFHEDH",
    "DFRFNRED",
    "DFRFHRDQ",
    "DFQENRED",
    "DHKRNQDD",
    "QFQFNRED",
    "DFQQNHDD",
    "DFQFHDDQ",
    "DFDFNRDD",
    "DEQNNEDD",
    "DFQFNRDH",
    "DFQFNKHD",
    "DFQKNRDQ",
    "NEQFNRDH",
    "DKQRNNQK",
    "DRQFNRHN",
    "EHQFNRDD",
    "HFEFERDD",
    "DFQFERDQ",
    "HFQENRDD",
    "DFQFNRDD",
    "DQQHKRDK",
    "QRQRERDD",
    "DFQFQRDQ",
    "DFQNERRN"
   ],
   "jalview": "44534444"
  },
  {
   "name": "random #6 n=35 w=18",
   "max_gap_pct": 10,
   "sequences": [
    "DEMGEFQDFMLHKMGWIM",
    "DELGMQQMFYEMKWGMCH",
    "DELFYQQVFMEIKEMHIH",
    "LMVGLQQVLMEVLEGWCF",
    "DLIGEQVDYMYHKWYFCH",
    "LELFEQQVRLLLFEVHCH",
    "DFVIEQLDWMWMKEGHFH",
    "DELGCQQDMMMHCEGHCY",
    "MELGLQYVLCVHKEGFCH",
    "DELIEWQDRYEHKMGHCH",
    "CLCGIMIDRMYHKMVHCH",
    "DELGLFQLRFLYKELHCY",
    "DYCYCFFYRMWWWEGFCH",
    "CELGLQQFRMEHWEGHCH",
    "DEVGMQIDMWEHKEVHCL",
    "YELGEQLDRMEYKEIYCH",
    "DELGVLQVRMVHYEGHVH",
    "IYLGEQQDLVEHKEGLFW",
    "DVLGEQIMYMEHKEGHCH",
    "MILCMLQVCMEHKEGFCH",
    "DELGEQVWRMVLVIGHVH",
    "DLVGEQQDIFCHKVGHCH",
    "DELGEQVWRMCVCLGLMH",
    "DELYMCQCIMEHKEVHCH",
    "DEWGEQQVCCEHKEGYCF",
    "MELGEMQWYMEHKLMMIF",
    "FMLGCQWFRIEHKEGVIH",
    "DELGWQQDVMLLKLGYCF",
    "DEMMMQYYVMEHLEFHCH",
    "DELGEFVDRLWYKEGHIW",
    "DWMYEQFDRMYHLEGLCH",
    "YEMFEQQDMMYCKLGHMH",
    "DIFILQLDRMIHKMVWCH",
    "DELGEQIDCMEHKEMHCH",
    "DELGMQQDWMFHKWVCCI"
   ],
   "jalview": "348546533634447577"
  },
  {
   "name": "random #7 n=27 w=30",
   "max_gap_pct": 10,
   "sequences": [
    "CMFMISNIHCFKFHDFRFWIAHIVFMVFHF",
    "AVYMISNMHFIMFHDFRCEFIMYIFMYFHW",
    "AWFMISNTMFFKFVFFRLENMITGYDYFCT",
    "VMCMIVYLMCCKFMDVRVENCHTGILWFHL",
    "AMFMVWNTHCFCYYVFRFFYAYWGFDVMHT",
    "YMFYISITYFFIFHIVMYENAHTYFYAFHL",
    "FMFLIMMTFFFKFHDFRYWWAHTGVDMFHC",
    "AMVMISNWYFFKLHMFFIVNAVTGFIAFHW",
    "AMFMIVWTFVMWFIYVFFELCWTGFDAFWT",
    "AMFMLFNTMWIKFHDFRWENFHTGFDMFHL",
    "FMFMVSYYYFFKFHIVFMENAMTGLDCYHT",
    "FMFMISNCHFFKYMCMRMMNIHTIFYAMHT",
    "AMFMISLIHWFVFHLFVMENVLTFFDAFHT",
    "IWFMMSITLLLKLHLFCMENAHTGFDAFHV",
    "FMIMCLCYHFFVFHDLWMVNWHYGFVFWHC",
    "WMFVISITHVLYFHDFRLENAHTGFDWFHI",
    "AMFCILNTHLYYFVDVRMENALTLWDAFHT",
    "MMFMISNTVFFKFHDFLFELMHTMFFWWVT",
    "CMMMVSYYWLMKFHMFLMENAHFGFCVFHT",
    "VFLMYSIFIIFKWMDFLMELFHVGFDAFHT",
    "AFLYISNTHYFKFHMFRMMNAIIGMVIFIF",
    "AWFLISNTCFFMFYDFYMWNAHTGFMAFMC",
    "AMWMISCTHYFKLHMCVMELVCLGFDAFHT",
    "YMMMISNTHFFKFHDLRCIYAYFMCDAVHT",
    "AYICCSNYCIFVFCDFRMENAITWWFYWHT",
    "AMFYISFTCFFCFHDLFFEIAYTGFFAFCV",
    "AMCMIVLTWFFKFHMMVMENAFTGMDIIHW"
   ],
   "jalview": "566664564664743736355465635646"
  },
  {
   "name": "random #8 n=36 w=22",
   "max_gap_pct": 0,
   "sequences": [
    "CGFLNNCGINMDANQRNYKQEY",
    "CTWIFKCGINEDGNQIMYKEWR",
    "CQFLNRHDMNWDIRLTCYKESS",
    "CQRCNWCGINEDSNKRNYYFSL",
    "CQFLNCCGSNEDVNGRNYKDTY",
    "HQCNNKCGINDDDNQLNYKETY",
    "CQFLNCTGSVEDGNIIIYKHTY",
    "WCFVTKCGINMDVNQRNYAETY",
    "CQFLNKAGINCGGNQKRYYETY",
    "CAFPNNCGMNIDNNQARYKECW",
    "EQFLNISGIYSDLGQRNFKETL",
    "CQSLNKLKICSDGDQRNYTETY",
    "CGFWMKCGINEDVCFRNPKETY",
    "CQHLNACGYVWDVNVRPYKFTY",
    "CKPIHQCGINEDGNQRNAPKVP",
    "TQFGNKCEINDDGNQFNYSTLN",
    "CQWLNNCFINNHGSSYEEKIHL",
    "AQFLNKCGINEDGMKADWKNMY",
    "PCFLNTCGINEDDLQRNKVERY",
    "CQLLNICGINRHCIQRNTKESY",
    "CQFPNKMGYCYDGWMRHYKRTY",
    "CQNWNKCGINEDGNQKKYKEEY",
    "CQFLNKCGIISTGNQRRAKETV",
    "NVFAYKCGINEDGCQNNTWETY",
    "CQHPNKLGINETGKYLNYEETA",
    "CQFLHKCGMAEDPCHRFYKEFY",
    "CMCLNNCAICEDGNQRGYKEAL",
    "GSTLNKCHISEDGWQINYIEDS",
    "CEPLNKCGINMDPNPCNYGETI",
    "CQFVDKIGINEDYNQLNYIHKY",
    "CQQNMFYSINEPGNQRNYKETY",
    "FQFLEKCNIFNDGNQRNYLETY",
    "PQSLNKCGDNEDYNQAGYKEFY",
    "CQFNNKCYIPEDGMQRCMKMTY",
    "DQNLNKTGIWEPDNQYKYKETY",
    "RQILEKCYANEDGNQRCRWESY"
   ],
   "jalview": "----------------------"
  },
  {
   "name": "random #9 n=5 w=8",
   "max_gap_pct": 0,
   "sequences": [
    "FIARRPIW",
    "MIARKPWC",
    "MIERRPIC",
    "YCA-GPYS",
    "PIAKRLLC"
   ],
   "jalview": "--------"
  },
  {
   "name": "random #10 n=16 w=26",
   "max_gap_pct": 0,
   "sequences": [
    "ENDHTQNDTQQRYKRDEILHRHMTAQ",
    "KNRDTNCPNSQIYQHGNNLHHTHKKK",
    "KNIDTCCHDSKIYNSGNKLHHRMTDN",
    "KNINTCEPKSQKYDSGEINHETMHQD",
    "DDIRTCNPTQKIYKSGNILHHTMTAE",
    "EHRDTQKPKSQIYKSGEIHHDHMTNQ",
    "QQIRTEEREHQIRKRRNILHHNMTNQ",
    "RHRDHEQPDKQKYKSGNILHHTKRAQ",
    "KNIDHCCKTSQERRSGNNLHHHKQAQ",
    "KNIKTNCRKSQIYKSGNRLHDQMTDN",
    "KNQDTCCPTRDIHHSENILNHEQTAQ",
    "RNQDTNCHDSEIYKHRKIDQHEMTAR",
    "KHIDTCQPTQQDYKDGNILNHTDTDN",
    "HNHDHCCPTSRIYHSGNKQHHHMHNQ",
    "EQQDHCCHQSQINKSGNNLKHDMTAE",
    "EDDQTQCPRSQNYESGNKLDHQMRAN"
   ],
   "jalview": "--------------------------"
  },
  {
   "name": "random #11 n=11 w=16",
   "max_gap_pct": 0,
   "sequences": [
    "TDDHFCRQFGIHHERQ",
    "THNAFCDGFQRNEKQD",
    "TDTAQCSRFGQCQMNK",
    "TDTKFRNGNQICQNNK",
    "TDRANDDNRGECQMKN",
    "TDDDFRSNFRIKQMMK",
    "TDTDFCRGFGRCQHMR",
    "TNTRFCEGFGICHMHK",
    "NKTANCSGFGICQMKK",
    "TRQEFCHGFGICQMMK",
    "TDTRFCSQKGQCDRMK"
   ],
   "jalview": "----------------"
  },
  {
   "name": "random #12 n=30 w=5",
   "max_gap_pct": 10,
   "sequences": [
    "PCINH",
    "QQFNH",
    "QCLNM",
    "QCWNS",
    "QSINK",
    "PCVQH",
    "QCINH",
    "GPIFH",
    "QCGNH",
    "QCIN-",
    "QEIVW",
    "QCINK",
    "QCGNH",
    "YCINH",
    "QCTN-",
    "QCINH",
    "QSINH",
    "-PINH",
    "CCINI",
    "QHICH",
    "QCINQ",
    "SCKCH",
    "RCKNG",
    "GCVNK",
    "QTINH",
    "WCIHH",
    "SRINH",
    "Q-IHH",
    "QCINF",
    "QCINH"
   ],
   "jalview": "00330"
  },
  {
   "name": "random #13 n=40 w=18",
   "max_gap_pct": 10,
   "sequences": [
    "LWIPIIQNILMQPNPDRI",
    "LKIVIFQNFNMCCNPDWV",
    "LLYPMDLNIYFWPNPDCI",
    "CYIPWDLNICWQPNPDRY",
    "YKMYIDYNCNYVPIPDCI",
    "LKYPIDQNFYMFPNPDRI",
    "LFWLILCNIFMQPNPDRI",
    "YMIPLMQNINMWFNLDYI",
    "CKMIIDQNLLMMCNVVRI",
    "LCLPIYQLINMVYNMDII",
    "YVIPIDLNINMWPMPCMI",
    "VKWFWIQNINMQPIWCFI",
    "LKIFIDQNINMQPNPDMF",
    "LKCICDQNIIMWCMLFRI",
    "LKIPIDWNMVIQLNIVRI",
    "LKWPIDCNINYQPLPFRI",
    "LKIIIDQNINYMPNMDVC",
    "LLLPIMQNFCMWPNVDCM",
    "LWILIDQNVNMQVILDYI",
    "CYMVIDMNINMQPNPDRI",
    "LFCVIFQFINLQLNFLRL",
    "LKIPIVQFFYMQPWPDRY",
    "LKICIWVNWNWQYNCVVY",
    "LVMFFYQNIYFQPLPCII",
    "LLIIYYVNCWYWPNPDRY",
    "LKICIDWNIFMVPYPDRI",
    "LKLLFDWVIVMQWNFDMY",
    "CKIPIVQLINMQMCPDRI",
    "LKVCIDQCCNWLLIIDCI",
    "LMIPIVIYIWMIPWPVRI",
    "VLIYWDMNILMQINPDRI",
    "LMIFIDCNWNLQPNPDFI",
    "LKMPVMQNINMQPIPCCM",
    "LLIIIDQNFNMQPNCDRI",
    "IKIPIDQNINIQPNVDRI",
    "LIIPIDWNIFLYPNPFRI",
    "WKIVIDQNINMVPFFDRV",
    "LKYCIFINIVMQINIDRI",
    "LKIPIDQVLNIQPNVYCI",
    "LYIPIDIIINMQPNYYLI"
   ],
   "jalview": "646473556575455336"
  },
  {
   "name": "random #14 n=22 w=13",
   "max_gap_pct": 25,
   "sequences": [
    "-GLKIQQVKWMFK",
    "AHLKSYVCQ-AKR",
    "WHLKQTQVLWM-W",
    "CFVRIYQ-LFMFQ",
    "WVIATHQNL-VFW",
    "CHLLITQVLFMFW",
    "MHMCIYQVLWMFW",
    "CHLKQIQVLWMFE",
    "YHLKIYQVLHGEM",
    "CHLRIYQVLTMTW",
    "NHLMYGYVLWMSW",
    "EPLFIYQWLDMFW",
    "LHLPI-QVLW-KW",
    "CHLKIYQFWWMFY",
    "CHIQIYQHCWMFW",
    "CHLKIWGALWMFW",
    "WHLKIYQVPWMFW",
    "CHLKIYAVLAYFW",
    "CFLFIYVVLSDLY",
    "GHLKI-VVLWMFI",
    "C-LPINQVPWYQW",
    "CHLKIYQVLDGQW"
   ],
   "jalview": "0081404020003"
  },
  {
   "name": "random #15 n=8 w=15",
   "max_gap_pct": 10,
   "sequences": [
    "IESKDRHEFHCFYHP",
    "QTTKDSHIIHCFHHP",
    "QVNKDLHNFGCWERP",
    "KPNKDRHNFHCQEYV",
    "QENKDRHNSECFRHL",
    "FEDKTRHNNHCICHP",
    "IENKFRHWFHMGEFP",
    "QVHKDRHNAYCFEHP"
   ],
   "jalview": "433*43*34294356"
  },
  {
   "name": "random #16 n=31 w=23",
   "max_gap_pct": 50,
   "sequences": [
    "SWERGVCFNAFYNVSIWVCNNAS",
    "-EEEGCCRNAFHSRSINMVNLAV",
    "SPERGRCQNAFGNR-IDVVNTAM",
    "-DMR-VCRNAFHN-EDESVNVAM",
    "SEEIGVCYRAFHHLSINVHNTKM",
    "SMERGVCRNANPHR-IWVMNFNY",
    "SEY-GV-RFARHNNYIVVVQTAM",
    "SAELQRSRNDCHNRSINYVNNAM",
    "SL-SGACFNMFQN-RINV-NTAK",
    "AMERGVCRNAFSNRSVNVWNNSM",
    "RAERLVCRSAFHVISICVVNDAQ",
    "SAPR-VCYNAWHNRSGNVVPHHM",
    "SIDMNVRENARHNMAIWNVNTAM",
    "IAE--QFRNPAHLSSIKEFNTAM",
    "SAQRGGQRNAFSNRS-NVVNRAL",
    "SAELFVCRNLFGNTSINTAREFA",
    "PAEKGPIADNFHNT-WVVVCTDM",
    "-AERGVPRNARHNRSINVVCKVM",
    "SPERGVC-NAFHNSSYNVFNTAM",
    "SA-MGACRNAFHNRQ-NRVNTMM",
    "SSFSFVCRNVF-NRSF-VVRTAM",
    "WA-RGVWRNA-HCRSIIQVNTDN",
    "SASRGVCRNRFHNLQMIQV-LAG",
    "SA-YQVCRN-DRNRSVNEVITAM",
    "SAHPAFCRNACHNG-DNVVLTQY",
    "VFERGVCRMAAHFRSINK-NTAM",
    "SARRGVCNNIFHNREKNVENGAS",
    "SA-RGVCRWAFQNQPVNEENRAM",
    "SADRGWVRNAFHNRARNRVSTVR",
    "SAERLFCRHMFHNRCKNVVNTAM",
    "CVERGVCENAQHNRAQNVV-TLM"
   ],
   "jalview": "01000100200020000100112"
  },
  {
   "name": "random #17 n=14 w=32",
   "max_gap_pct": 10,
   "sequences": [
    "ALYRIPEAKNRMLSMGMFVLQIYRALIIMEIC",
    "ALNRLMYMKNYWLMMGLGWIQILRALGIMEWF",
    "AMNRKPLCKNIILSMGLGYMQFLRALGLYEFF",
    "WLMRLPWLVVRYLMMWFGKYMYIRAYLIMIFI",
    "AVNRKPCAFNRFVSYFVFKPQILRACYIMEFY",
    "ALFRKPEAKNRVIWIFLCKPQILRMLGWLEWM",
    "MWICKWEAMYRILIMFLYIIFIYVACGLMEFI",
    "VLNRVPELKLYFLSIMFGFFQILLYLGIMEFF",
    "ALNRKPEAKNMILSVGLGWCQIWIAIGIIYFF",
    "ILNMKYELKIRIMFLGIGKFQFLYALIIMLLF",
    "MLNRKMWAKVVYLSMMVLKLFILRMFGIVFFF",
    "AWNRWPEAKIWVISMGYGKCQILCALYIMEMF",
    "AVFVKPEAKNRIFIMGMIKPQYLFALGMIEIV",
    "ACVRKPEWKILIWSMCLGKPFYYRFWGILEFF"
   ],
   "jalview": "56544535453664666544777366576476"
  },
  {
   "name": "random #18 n=30 w=17",
   "max_gap_pct": 25,
   "sequences": [
    "FEAPYESVFIWRSQSNA",
    "QSAHTTMNFIGRSLSEA",
    "QYAHTNDMFMSRNWSLA",
    "PYAQTEKNFFSKSKSTA",
    "QYKMTEMNDITGSLQNA",
    "QYAHWEMNFIMRSLSNA",
    "QYAALEMNFECRYVPNA",
    "QYAHTWYDQKSISCDNH",
    "FGAHTPSNFISRSCTNN",
    "CYAITEMNFIFRSLPNA",
    "EHYHREENFSSRSHNNK",
    "TDICLEMNFYSYSLSIC",
    "AYAHTMMNFCSRLMDGA",
    "QTAITEMSFGSPSWHYA",
    "YFMHYEMNYIFRSCSNL",
    "KYAGTEMNFIVGPLSDA",
    "QYAHAKMNFISRALSNA",
    "TYAHWEYNFISRSLSNL",
    "QAASTEMVWISRQVSNA",
    "EYAHMEMNLIKRSQKNA",
    "QYAYTEANFIMVSLSHH",
    "VYAHTEINGIKRSLSNA",
    "QCSHPSMNRISMSGSNA",
    "QYHVTIRNNIDRTLSVI",
    "QYQHTEWRDGSRSLSHR",
    "PFAHQEMNFISRSLSSA",
    "NYAHNPPSFIIRRQRER",
    "AYHATEILFGGRSLDFA",
    "QYAIKHENFYCKTLSNA",
    "QLAHTEMLRCYRSLTNF"
   ],
   "jalview": "01211002111112112"
  },
  {
   "name": "random #19 n=18 w=38",
   "max_gap_pct": 10,
   "sequences": [
    "HEKPLTVVSVYXKF-SDCCHP-CQCHGDYVZKADFYYL",
    "GEKWLTVVSRYHXDWSIRWHMGFCZYGKYVQIADTEYZ",
    "DMKPWTPASVK.KGWPKRC-PKFSGHGKYVFVVDTYYT",
    ".EVVLTVVAVAGKGWSEXIMSGRQCYVMYVVIEDTYYT",
    "GEZQLTVVSLWZKGGFHHCCPGCCCVCMYQFEADTYYT",
    "AEKPDTVF.VYCKGWSYRCWPGCQCHGKYVIH-DTTHP",
    "NEDPLTVVSISGKRWSHRCHB.LQCHZIMVNYAD.YZT",
    "DEKKLXVDSVMGFZWSSRDHPBIQAHSKSXFIADE.ZS",
    "DBKPTTVVTVKBKGWSHRCPPGNQCHCKBV.IADTKGT",
    ".ENPPTVVVVYGKHASHRCHPMTQPCGKYVFSWBTLYL",
    "GGKPHTVE.V-XKGWSHRCHPQCQRHGARVLIHDTYZT",
    "GEKBTXVVSVYGKZWSERCHQGCW-HGKYVLIAYTYST",
    "GEKPLVVVAVYGKGWSHRCHPLRRWHCKFBFIADLY-D",
    "GEKPLKRVS-YGKGXXHRCHGBCPQHNKYVGSLDTNYT",
    "GEKPLSVVSVYGQGMSHRCHLGCQC.GKZVFIAC-YET",
    "GEKPLZVVSVYQCGWRCRCEIGCCZHSBYVF.ADGYXX",
    "GELMLMWASXYQKGWSVKMHPLCZKNWNY.FWQHTHPN",
    "NEKBLIWVSKYGKVRSKCCHPVHQCHGBVVFMLDTYYZ"
   ],
   "jalview": "-0001022-000000010300-300000000000-000"
  },
  {
   "name": "random #20 n=37 w=25",
   "max_gap_pct": 25,
   "sequences": [
    "HGHNKDDSKHHRWMHKLRENPYKSH",
    "HGWHHHDSDLHRENQRKRGNPKQHN",
    "HGWQRTDNDDRRWRHRLRGNPRDNN",
    "EGWQRTDSRNHRQMHREHENKYRSN",
    "RGWQRTNSDLHRWHHRLNQNPYTSQ",
    "QGWQRRDDDLHRHMQRLKGHKRRSQ",
    "RGHDHNDSDRHERMHRLRGNPYTSN",
    "HGWENTQSDLHRWMHRLRGRPETEN",
    "HGWKQTDSENRRWMHQDHGNHYNSN",
    "EGNHHHHSDENRNMHNERNQHYNSR",
    "EEEQNTDQDLHRWEQRQKQNPYTSH",
    "KGWQRTDSDRHQWMHRRNHNQYHSN",
    "EGEHRTDQDLDNWMHRLRKNPYTHR",
    "NDWNQDDSDLHRWKHRRDGNPYQSK",
    "HGWQRTQQDLHRWMHNLRHNPYTSN",
    "HGWQRTDSDQHHNMHKLRENNYTSD",
    "KHWKRRDDDLHRWMHRKRENDDTSH",
    "HGHQRRNSDHHRWRHRKRGNPEQSN",
    "HGWQQEESNLHRWMRNERGNDQDSN",
    "QHWRETKSQLHRWMRRLRQNQYDDN",
    "HGWQETDDKDEEEMHRLKGHHNTSN",
    "HHEQRTNSKLHRWMHNNRGNPYTSN",
    "HEWERQDDHLHEKMHRLRGQPYNSN",
    "EGWQKTDDHLHRHKHRLEGKKYTSH",
    "HQWQRTDSHEHRHMHRLRGNPYTNN",
    "HDWQREHSDLHRHMHRLRRDKYTNN",
    "HGWHDDNEDLHRWEHNLNQHPQKKN",
    "HEWQRTDSDLHRWEHQLRGNHYTQR",
    "HNWQRHDSDLDRWMHRRRGNPHKSN",
    "HGRQQTDQDRKNWMERLRENPHHQR",
    "HGDKRKKQKLHNHNRRLRHNPYQSD",
    "HGNQHTDSDLDRWMNRLHGEPYTSN",
    "HGWQNTDSDLHRWHHNKNRNPYTQN",
    "EGWQDDDSDRHRRMNRLRQNHYRQN",
    "NGNKRTDEDEHHKMHRLRGRPYDNH",
    "HGWQNEDKDLHRRMHNLNGNNYTSN",
    "HGNQKTDENLHRWMKRLRGNPYTSN"
   ],
   "jalview": "4244444642544356452525444"
  },
  {
   "name": "random #21 n=9 w=27",
   "max_gap_pct": 100,
   "sequences": [
    "YGFMIYMILSHVPLVKTYIWLCYAVMI",
    "YGMMMRFFYSYPFWLWTNIHLAGLRMQ",
    "YGGSIMIVLSHLPLVKTCIYFACARCW",
    "YLWSIRWILSHWPLVKMNIVLMIVRMQ",
    "YIGSFRVMLSHYPLVYTNFHLMGCRMQ",
    "YGGVIWFILSHPPLVKTCIHIIYIRMQ",
    "YGGYICVIMIHPPMVMTNFMVAGARYQ",
    "YFGSIWIIYSYWPLVWMNIVLIGARMQ",
    "MGGWCYFVLCFLPLYVTIVHLAYMWFL"
   ],
   "jalview": "866474677574676485747757376"
  },
  {
   "name": "random #22 n=9 w=21",
   "max_gap_pct": 100,
   "sequences": [
    "LKKHVNCSQNPLNWYNKEHQN",
    "RYKQVLESIEQLYWYKKERYW",
    "EQKKVQDHIHQQYKHNTEDYW",
    "LYKKVNCSIHDLYWYETEDHW",
    "LYKHVEHSIHDLDHYKDNKQH",
    "KHKNVLCNIDPLYKYKTEDYW",
    "LYKKNLCSQKPLYWNKTEDNW",
    "KYKKVECDRHPDEHYKTEDQW",
    "LYKHKLCSIKPKYWHKKEEND"
   ],
   "jalview": "46*544335453575557554"
  },
  {
   "name": "random #23 n=37 w=33",
   "max_gap_pct": 25,
   "sequences": [
    "QKLCDAKHRRREFDVDCKRRKERQDCPNTNALA",
    "QHKEEAKHAFDGFGRQCDETGCEYSHQETKALR",
    "QGLKEAQHDFNGFGQQCDETGCEYSRPITQALA",
    "QGHCEHKHKFHGNGVRCDETRCEYSREINQALA",
    "NDRCEAKHQFRHFGVHCHEDHDEEDCPITQALA",
    "QGLQEKNEAFRHFREQCDETEDEYRCPRTHRLA",
    "QKLCEAKHARRGFEHYRQETGCNYSCDQRQAQD",
    "QGQCQKKHQFRDFHDNRDRDDCQHQCPHTQALR",
    "QGNQEAKNHFHKKEVYCDEHGCKYSCPIDHNLD",
    "HGLCEAKHHDRRFGVDCDKKRDEYSRPHNQAKA",
    "QNLHNAKHAFRHNRVEDDEEGCDHSHRITQQLA",
    "QGLCEDKHEFRGFGVHCDETGCEYSDDEEEAHN",
    "QHLKEANHAQRGDGNNCDETQENYHCPITNALD",
    "QNLCEADHARRGFGVYKDRRGCEYQCRITHELA",
    "QQLCEARHAHRGFGVYHRQERCHQHNPITKALD",
    "QGNCEKKNAFRGKGDECHHTGCEYDCPDDDDLQ",
    "QQLKEAKHKFRNFGREKDEKGCEYSCPITQADA",
    "QGLCEQKHAFHGEKQRCDEQGCEHHCHIEEAEK",
    "HQHCENHHDDRGKKRYCKEDGDEENCPETDALA",
    "QGLCEAQHRFRGFGHYCDHTGREKSCKITEALA",
    "QGLCEAKKADRKFKQYCEETQHHYSDKITQALA",
    "KGLCDQKHAHKGFGHYCDENECEYSCHITKALA",
    "QNLRKAKHKKRGFGVECHEQGCKQQCPITQDLA",
    "KKNCEHKHAFQGFGVYCDETRCEKSERITQARA",
    "QELCEAKKRFRDFEDRKREEGQERDCPETRNLK",
    "EDKCRADHARRQFGQYCHHNGDKKSCPITQQLA",
    "QGNDQDQQADRKFREKHNETQCHKDCPITQALK",
    "RGNDEAKHADRDDGVYEQETGNEYSKPITQALD",
    "QNLREAKHAHRGFGRYCDHTGCEYSCQIHQELH",
    "QGLEEKKHAQEGFDVNCDETNEEHEDPIDQALN",
    "RKDCERKKAFRGEGVYCDKTGCDYDCHITHALR",
    "RGHCEEQHDDRGFRVNCRRTGCEYSEPIRQAQA",
    "QNHKNHKKHFRQQKVYCHETGENHSCPITRELA",
    "QGLCEDKEHFQQFGVYKDRTGCEDSKPITQALK",
    "QGNEHAKNAFRGFDVYCDEHGHEYKCEIQEALN",
    "QRQDHKKHKRRGFGVYCDEHKCEYNCPIQQAHA",
    "QGQCEHKHHFDGKGNYCDETRCEYSKEITQALA"
   ],
   "jalview": "623442542342332444643345332354443"
  },
  {
   "name": "random #24 n=38 w=21",
   "max_gap_pct": 25,
   "sequences": [
    "EWVLAWMICFKMCCMMWCNYD",
    "YCMLWTDWTFIEWPMMFFNYD",
    "LYVMATDWTFKERCICFFIYD",
    "ELAMACDWTYKVRPYIFCIYI",
    "LLAMATDWTFYERPIIVVNYD",
    "CYAMYTDWTFKFRPIIFNNFD",
    "ELAYAFCWLFLVRPWIFNFVD",
    "ELIIATDWTFKEWVIIINWID",
    "ECAFAFDWYFKIRPYICNNYV",
    "EFAMYTDWTFKEIPWLFNWYD",
    "CLAYAVDWTFKFRYIILYNYD",
    "ELAMATDWWFCFMPIYFLNYD",
    "ELAMCTDWTFYMIPIIFNNYF",
    "YFAMMMVYCFMFCPIICMFYD",
    "EIAIAVDWTYVEIPIIFLNYI",
    "EMCMATDWTYKEYPIIFLMFD",
    "ELVMACDWTVKERPIIYNNMW",
    "ELYMAFDYTMLMLPIFFNNYD",
    "ELCMAMFYTCKECIILFNIIW",
    "VLACIWVWVLVLRPIIFNVCD",
    "ELAMATDWTFWERPIIFNVMD",
    "ELAFAYDYFFKERILVLMNYF",
    "FLAMFTDWLFKIRLWIFNNYF",
    "CLAMFWDWTFIYCFIWWNNYY",
    "FMAMATCITFIWRFMIFNNYL",
    "EFAIACDCTIKLVPIYCCNYD",
    "ELVWCTDMTCKLRPIMFNFYD",
    "ELVMVTDWTVKERMLIFNYYD",
    "ECAMATDWTFKEVPFYINNYF",
    "EYACVFDICIICRWLIFMNVD",
    "ELYMCYDWTMKERPVILWYYD",
    "CLAMMTDVTFKEMCIWFMNYD",
    "ELAWAMDLTFKELPMIINLLY",
    "ELMMATDLIFYVLPIYCYFYW",
    "YLALIVDWTYWLRPIIFNIFL",
    "YLFMATDWCVMEFIIIFICYM",
    "LLLMCFDCTVKECPIICNNCD",
    "ELAMLTDMTFVLRPIIFNYYD"
   ],
   "jalview": "365656567643357765563"
  },
  {
   "name": "random #25 n=15 w=6",
   "max_gap_pct": 0,
   "sequences": [
    "GWRVSW",
    "LIRCAD",
    "GIPCAD",
    "GIMCDD",
    "GIRCPM",
    "GIWPAC",
    "INICTD",
    "GIYCAD",
    "GIRVAM",
    "GMTCAD",
    "GIRCAD",
    "EMRHAD",
    "LFRSYD",
    "GISCMF",
    "GICCAA"
   ],
   "jalview": "------"
  },
  {
   "name": "random #26 n=3 w=8",
   "max_gap_pct": 25,
   "sequences": [
    "DVIQETIS",
    "EPHVENHS",
    "FPIQENIP"
   ],
   "jalview": "4756*957"
  },
  {
   "name": "random #27 n=40 w=21",
   "max_gap_pct": 100,
   "sequences": [
    "HTVSETEHREEHSENHMHNES",
    "DTQQNTPVSNENSDFNMNNKS",
    "DQVSNDPVNEELSKFRMNETS",
    "QRVSNTQHSEELSLFNMNNTN",
    "DTVSNTPVHRELKLFMMNQNN",
    "DTDQETPNSEEKSREMRRQTQ",
    "QTVSNTDHSEELKLFHMNNNS",
    "DTNRRKPKSENLSKFMKENTS",
    "DTKHETRVRQELSLFDEKNTE",
    "RTVSNTNVRNERRLDMDNQTK",
    "DTVSNTPQSEHNSLKHMKDES",
    "DHVSNTPVSNEHSNFQNRNTS",
    "DTRSNKNKSEEHSHFMKNRTS",
    "DTVSNDERSQHLQLRKMNNTE",
    "DKRSNTRVQERLSNFMQNHNS",
    "ETVSNTDKSEELSLFMMKNTS",
    "QRVSNTPVSHELNLFKMRNTH",
    "QNQHKTPNERELSHFNMNKTS",
    "DQVSNTEVEERKSQFDMNNTS",
    "DKKRNTPVDERLSLQMMKNTS",
    "NKESETPNEQELSLRMQDNKE",
    "DEVNNTPVSDELNRFMMNNTD",
    "NTVHNTPVSENHSNFQMNNTS",
    "RTVSNDPVDEEHSLFMMQNNS",
    "DTVSNTEVDKELHLFMMNNTS",
    "DTNSDHPVSKELEKFMMNDEQ",
    "DTDSNTRVSENNSNFEEKHDS",
    "DTVNHTRVSEELSHQMMKNES",
    "KTVHNHNKDKKLDLRMMNNNQ",
    "ENVSKTPRSEDLSLFMNNDRE",
    "KNKSNHRRSREHEKEMMNNTD",
    "RTVSNTPHRENLDLFKMNNDN",
    "DTVSNTPKSEEEHKEQMNQTN",
    "QTDSNDKVSEELSLFDEKKTE",
    "DTNDDEDVHEEQSKRMEEHQS",
    "DTVSNTEEREELSLFMMNNTD",
    "DTVKQTNKSEEDSLEMMNNES",
    "DTVSHTQRSEERDLFRMNNTS",
    "DTVHKKHVSEDLSLHMENNKS",
    "DTKSKTPRSEEKELDMMDEKQ"
   ],
   "jalview": "563444433543333345456"
  },
  {
   "name": "random #28 n=6 w=24",
   "max_gap_pct": 100,
   "sequences": [
    "PPSQKKEMEDISDDKBNAHTDATR",
    "RPSIKBEQRCISKKKRKAXTDTTR",
    "RPSIXKDMNGIXKTWRMALVMPKR",
    "FISIEGEPNGISANPRGAETDTTP",
    "RPSZDKEARIISANKCNRDLDTHD",
    "RPSIEKEMRGIVNNKRNALPDTTR"
   ],
   "jalview": "36*0209563*1353044055664"
  },
  {
   "name": "random #29 n=14 w=21",
   "max_gap_pct": 100,
   "sequences": [
    "VYWMWKALCQTMAHFPFWWCW",
    "HMIGWKALWQTKAHFIFWVPW",
    "HFYGWKMLCQTKWHYWMMMPW",
    "HLGVWKALIITFAWKWFWCPW",
    "HIGMWKALCQTKVHKPVVVPW",
    "YIGVFKALCQWKAILPFWNPY",
    "YIGLIKALVQTYAIKLCWNFW",
    "WIGGWCFVCQCCAHKCFWWWC",
    "HIGVWIYICCTKAHKPFWFPW",
    "LWMGWMVVCQTYIHKPFWNFW",
    "FILCIKALYQTKAYMLFWYPW",
    "HLGGWVMLCQTLAIKPFCCPI",
    "HIMGWFILCQIKFHKPLWNPM",
    "HIYCWKLLCQTLALLPFWNFW"
   ],
   "jalview": "475774596664555476556"
  },
  {
   "name": "random #30 n=15 w=29",
   "max_gap_pct": 10,
   "sequences": [
    "FWCIWMECHLCRNAPEAHRFSHMDDTYYN",
    "FCYQMMYICQGCNESWVHWFETYLWWYYV",
    "FLCQNGEWQLGNGTREGHRFENYLDAVRC",
    "FGCANMEWQFGMNAPEHHRFWFYLDKYAV",
    "FGCRRMCPCYGGFASFVHRFDVYLNWIYV",
    "CGCQNMEWMKGCEADGVHLFETQWDWYYV",
    "FGCQYPEWDLSRLAKEVHRFETYEDWYYV",
    "FQTQLSEWCKRCNASEVWRFEHYLDWYVR",
    "FGCQNMTVTLGCNASTDEVFETYWDLVYG",
    "FDLQAMKWRLGCNASACHRSTTDLDWYEV",
    "FGCQNMEWCLGYTASYHHRCETHLEWIHV",
    "FGCANWNDCLGCNAFEVHIYETGQDPYYA",
    "IGCQLYYATYRPERSERSRQETYHDWYYV",
    "QGNQNMLWCRGIRASESHHPLGYLDVYYV",
    "FGAHNPRPHLGCNASTVHYTETYWDWPYV"
   ],
   "jalview": "52422421344113131334222251413"
  },
  {
   "name": "random #31 n=36 w=12",
   "max_gap_pct": 100,
   "sequences": [
    "TWDKFDEIMCEQ",
    "TWWRKDEINQHE",
    "TWWKNDNIMCHG",
    "TRWLFQEHQCKG",
    "KWWLFDEHDNDG",
    "TWWQFHEIMCNG",
    "NQDDFHDHMKKG",
    "ERELFRERMCEG",
    "TKNLFDRIHCNR",
    "TRWLRKEIMCLG",
    "DHWLFDEKMRLG",
    "KWWLDDENMCLQ",
    "KWWLKDENHCRK",
    "TNWLRDDDMCLN",
    "RDWQFDEIMHLQ",
    "DEWKFDHIKCQD",
    "EKWHFDRIMQKG",
    "TEKLDDEKNCLR",
    "NDRLDDEIKCLN",
    "TKWLFDKKMDQG",
    "TNELNDHIMELG",
    "TRQQFDKIMCKG",
    "TWWKHEEIMDLG",
    "TWWLFDEIMCEG",
    "TKWLQDNIKCQG",
    "RWWLHENKMCKH",
    "TRQRFDDQNDLQ",
    "KWNLFDERQCLG",
    "TWWLDDEIMCDH",
    "TDWLRDNRMDLQ",
    "QWWNEDEKEQLN",
    "TEREKDDNMCNG",
    "DWQLNDQIQCLD",
    "TWWLFDNIMCLG",
    "EEEQEDEIDRLQ",
    "DWWLFKEEMCLH"
   ],
   "jalview": "544535433422"
  },
  {
   "name": "random #32 n=38 w=8",
   "max_gap_pct": 100,
   "sequences": [
    "RDFAYSGE",
    "HDEAHTGS",
    "RDFAYVVE",
    "RQIAYVMI",
    "RACADLGE",
    "RDFIQPGE",
    "RDSATYMY",
    "RWSYYDGE",
    "MDFAYVRE",
    "RVGEEVGP",
    "RDFAYVQY",
    "RMCAYVGE",
    "RDFAYQGS",
    "RAFAAYGV",
    "RRASYVGE",
    "RWVAYVKK",
    "RDFASVCE",
    "RDRNYCGS",
    "RDFINTWE",
    "RDSMYVGE",
    "RDFHYYGE",
    "FEFAYLRK",
    "CDFCYAMF",
    "YDFAYSYE",
    "RDFAKIIE",
    "YDNAVVGE",
    "DKFPPVGF",
    "RDFAHVGE",
    "RDFSKVGE",
    "RDFAYWQE",
    "RDFPCDGE",
    "RDEAYFGE",
    "VIFMLVGE",
    "RDQAYVGC",
    "RDEAKFRE",
    "RNVAYVGM",
    "RDEAYVNK",
    "PDSAYAHE"
   ],
   "jalview": "63247242"
  },
  {
   "name": "random #33 n=32 w=15",
   "max_gap_pct": 10,
   "sequences": [
    "LCMKQVLWMCSLLIW",
    "IMPKQKEMMCSLVIW",
    "LVPKVKWFVCLLVID",
    "YCPLQKVLMCYLVCD",
    "FLPKQKLEMCSVIID",
    "FCPLMKEEMCLLIVD",
    "MVPKYKEEMWSLVID",
    "LCPKQKVEMCSLVID",
    "VCCKFKLEMCCLWID",
    "LCPMQLEEMCLFMID",
    "ICMKQKELMWILVMD",
    "LCPFQCYEMCMLYIM",
    "LCPKFLECMCVCLID",
    "LCCKVKEEMMSLLIW",
    "WCCKQKEIMVSFVIV",
    "LFPKQKWECCCLVVD",
    "LCPVQKICMFCLVID",
    "LMCFVVEEMCSMVWD",
    "LIIYQKELIVSLVID",
    "LCPWQKEEMCSFVML",
    "WCYKQKEYLILLVCD",
    "LLWLQKMYMCSLLIF",
    "WCPMQKEYICSLVIW",
    "LCFKQIEEMYVLWID",
    "LFIFVVEMWCSCVCD",
    "LCPKQCECMCSLVVD",
    "LCLKQMMELCSLVMD",
    "LCPIQKCECVSMVIW",
    "VVPKIKEEMCSVYYD",
    "WVMKQFEEMCVCVID",
    "LYPYQKWLVCSLLWD",
    "LCPCCKEEMCVLMWY"
   ],
   "jalview": "664454336647663"
  },
  {
   "name": "random #34 n=19 w=22",
   "max_gap_pct": 25,
   "sequences": [
    "DMQKW-DAEPSADSAWQZHKZF",
    "WCENWWCAATSAXEDRQKNK.X",
    "DMQNWTQPRTIAWSAVQLVKLG",
    "RSQXWWNARTHXKZAVNDWKDG",
    "DMQRELDFBZSAWSAAQLVLLG",
    "HMGNWWKVRTSYWSLVQLVKTG",
    "DMQNBWXARTDAWSZXDLGKKY",
    "DENNWWDAR-SAWSAGQLVKIA",
    "DPQNZWDALGSZCSDVQLVKLV",
    "DGQNWGDAPTRAWGAFWEVKLG",
    "DQHAWWDARQSAGSAVQL-KCB",
    "FMSNQWVQRZDAWSBVQ-VKSI",
    "KMXNWQDAK-SAAHAVYLLBLG",
    "DAQWWWDARTPAWSA-QFVKLG",
    "DMQNWWZAPTCAWSAMQLBZQG",
    "DMQND-MVRTC.-SABBBSKF.",
    "DMPNWWDARFSAYSAVQEVCVG",
    "GMNCXADAETS-NSAVZLVKAD",
    "VBQNWWDARCS-WQTVQLDKAG"
   ],
   "jalview": "1000000300010000000000"
  },
  {
   "name": "random #35 n=21 w=40",
   "max_gap_pct": 0,
   "sequences": [
    "HDQYKKPKEKHIKISTYQVDRHANPDKEEKVDEPTPVKWH",
    "HDQDKWPRERKIEISHDSVFFQHCQRREQDVVGPRPHKWL",
    "HRKRKWPDREEITKSTYSKFDADCPRQHHKVVGKTPVKWR",
    "QDQYKWPDHEKNTISTYSVQRAACHRKHEEVVGPRRRHDL",
    "HDQEKQDMNELITESTYQVFFNACKRKHHKVVGPQPEQWD",
    "DDQEKWPMEENHTNSTYSVKRAHCHRKHEKKHGPKPVKWQ",
    "HQQYKNHMNELEHKKNYDQFFKACNQKHNKVKRRTPVKWL",
    "HDQHREDMEELITISTDSEFQAEQDRKKEKEVKPKPVRWE",
    "QHDYEWNMEELIHISDYSVFFAANHRKHEQVVHRTPVKDL",
    "HDQYKWPDHRDEERSQYSVRFAACDEKHEKDVGPQPQNRL",
    "HDDYHKPMEENITISHYSDFEAACPDKHEQDVQPTKVKWL",
    "HDQDKWPEEHLNTKSTYSQDKAACDREHKKQVKQTEVKWL",
    "HDHYKWPMHDLKKIERYKRFFAHCPRKEEKRVGPTRDKWL",
    "HQQYNWPMEELITIRNKDREHAARQRKHEKVNNPTRHKWN",
    "HDQYKRPQEEHNKNSHYSVFFQAKPNKHEKVVERTPVNWL",
    "KREKKWPDEDNITKSEESEFFEAHPRKNEKNVGPDQDKHE",
    "NDRYKWPHEQLEDISKEDVFFAANPQKHEEVVGPTDVERQ",
    "NREYKWQMNNLITQEKYENFFAAHPRQEEHQVGPTDVKWN",
    "HDQYKWKMERLIHIEEYSVFFARCHRNRNKVVGPTEVKWL",
    "RDQEKDEMEKLIQNDTYQVFQARCQQKHEKVRGDTPQKKQ",
    "HDQKHRQMEHKITISNYSVHQAACKQRENKDNGPNRVKWQ"
   ],
   "jalview": "----------------------------------------"
  },
  {
   "name": "random #36 n=6 w=39",
   "max_gap_pct": 25,
   "sequences": [
    "NWNHAMYPEDFDDVNDKNEWVMMFNEKDRQPNDHVEEEQ",
    "VWDHHMYDNVFRDVNRKDMWVMMFEHIWQQEEDQVEEEK",
    "KWDHAMYPNVRNDNNRKQHKDMMFHKIWEDPKDEVDERD",
    "VDNRDMYPNVFTDVNRKDMWQMMENQKWQQHFDDKEDEK",
    "VENHQQERNKHEEHQRQNNWVQMFEEKNQQNQDEVEEEK",
    "VWNHNRYPKNHTDQQRKNNWDMMFRDIHQQNRDKVENEN"
   ],
   "jalview": "4588266453559397773748*544647723*459785"
  },
  {
   "name": "random #37 n=2 w=40",
   "max_gap_pct": 10,
   "sequences": [
    "CQEGKPEVYKWGYVRPDMSWWYACDCDDTETHLIEPPFKC",
    "MQEQCITVLKWGEAKCIGWWKIECTQDDDHTHLSTPQSSC"
   ],
   "jalview": "9**6666*7***6898486*774*77**76***56*755*"
  },
  {
   "name": "random #38 n=33 w=19",
   "max_gap_pct": 100,
   "sequences": [
    "EFWMVIMYMEFYIQLRPGH",
    "GFNDIHMWMECYNQQEKCH",
    "GNNDALPPMPFYTQQTPGH",
    "GFADALVWMEFFDQWEMCK",
    "GFMCRLMYMEFHDQQELGA",
    "GFNEALVYFLFYIQCMQGH",
    "GFATALMHMFYYIQCEPGH",
    "GFNDALMGQFFYRQQERQH",
    "HENDALMYENVYCQQESGH",
    "GKNDALFAGEKYQYQEPYH",
    "TFTRYWMCMEFYIQITPGH",
    "GFVAALHPLEEYIFQEPGH",
    "TPDDALGYMCFQIQVESGH",
    "GFNKELGYMEFYIQQHPKH",
    "YFQCELMYMCFYFQREPGH",
    "VWNDDLMYMQFYIQLEPGL",
    "GPNTANTKLQFYDQKELGH",
    "CANDHSMYDEFCIHQEYGP",
    "GFRWALMYMEFYIQQEIGA",
    "GWNDELMYMEFAIHQGPGH",
    "GMNDNARYMEFAIQQYPTH",
    "VFIDNLMYMKMYIQQEPVH",
    "GMNCCLMKMEFFIHQEPGQ",
    "FTNMALQLGYAYVQQEPGM",
    "GFNLAHMYMEFYMQQRPGY",
    "WLNDKLWKCEFYIQDKIGH",
    "GFNDALMYMEFPNKQYFGH",
    "GFWDALMESPFYIQDWPLH",
    "IYNDGLGYMSFYIQQEPSE",
    "NFNLALIFGQFYIQQQPGA",
    "HANSALMYMEFYIHQFPGH",
    "GFLLAKVYMGEDIQQWPGH",
    "GFSDALMSMLFYYWQEPGH"
   ],
   "jalview": "1011121020112522120"
  },
  {
   "name": "random #39 n=15 w=28",
   "max_gap_pct": 10,
   "sequences": [
    "DRWHYCIHNKECKPTTTNSKYQYQDQCR",
    "DRWWWCIHNKEFLKGIDKIKMDNKFVGR",
    "DEWWWCIHNKNCLRNCMHQKGDNHYVAV",
    "DRMWWYIHGKWCLQPMGLKKMDAHYVCT",
    "QETWWCVHQKECSKGIRDTDNIAVYVCR",
    "EHGWWCIRNDNCLIGIMNTVMKQHGVNR",
    "DRAHECIHNKECLKGIMNLKTDAHYRQR",
    "DRWFRYTHNWEPLKVIMNCKMFAHYGCR",
    "YWEPWCPQYKECLKGIMKTKMNAGYVCT",
    "DEWWVCIHNKECMKIQMNTSMSLHYVCA",
    "WRWAMCIHRKECVYGIMNHKMHAGYVCR",
    "DRWWWRMHNKECLKEFMNTKMDYHKVFR",
    "DRDWWCIEDKECLTGIFNTKIMAHGVCR",
    "DYWWWYIEFKECLKGIMNTKMDAKYVKR",
    "LREIWCTHNIRCPKVIPNCKMDAHHTCR"
   ],
   "jalview": "3531245522462225122241422333"
  }
 ]
}
```

---

## FILE: examples/native/helix_a_synthetic.pdb

```text
HEADER    DE NOVO PROTEIN                         06-DEC-26   XSYN
TITLE     SYNTHETIC IDEAL ALPHA-HELIX (NOT A REAL STRUCTURE)
EXPDTA    THEORETICAL MODEL
ATOM      1  N   ALA A   1       1.369  -0.728  -0.840  1.00 20.00           N
ATOM      2  CA  ALA A   1       2.300   0.000   0.000  1.00 20.00           C
ATOM      3  C   ALA A   1       1.422   0.756   0.730  1.00 20.00           C
ATOM      4  O   ALA A   1       1.328   1.155   2.000  1.00 20.00           O
ATOM      5  N   GLU A   2       0.479   1.474   0.660  1.00 20.00           N
ATOM      6  CA  GLU A   2      -0.399   2.265   1.500  1.00 20.00           C
ATOM      7  C   GLU A   2      -0.991   1.269   2.230  1.00 20.00           C
ATOM      8  O   GLU A   2      -1.368   1.108   3.500  1.00 20.00           O
ATOM      9  N   GLU A   3      -1.535   0.216   2.160  1.00 20.00           N
ATOM     10  CA  GLU A   3      -2.161  -0.787   3.000  1.00 20.00           C
ATOM     11  C   GLU A   3      -1.077  -1.196   3.730  1.00 20.00           C
ATOM     12  O   GLU A   3      -0.853  -1.539   5.000  1.00 20.00           O
ATOM     13  N   LEU A   4       0.054  -1.549   3.660  1.00 20.00           N
ATOM     14  CA  LEU A   4       1.150  -1.992   4.500  1.00 20.00           C
ATOM     15  C   LEU A   4       1.365  -0.853   5.230  1.00 20.00           C
ATOM     16  O   LEU A   4       1.664  -0.573   6.500  1.00 20.00           O
ATOM     17  N   LEU A   5       1.516   0.322   5.160  1.00 20.00           N
ATOM     18  CA  LEU A   5       1.762   1.478   6.000  1.00 20.00           C
ATOM     19  C   LEU A   5       0.603   1.493   6.730  1.00 20.00           C
ATOM     20  O   LEU A   5       0.275   1.738   8.000  1.00 20.00           O
ATOM     21  N   LYS A   6      -0.581   1.437   6.660  1.00 20.00           N
ATOM     22  CA  LYS A   6      -1.762   1.478   7.500  1.00 20.00           C
ATOM     23  C   LYS A   6      -1.575   0.335   8.230  1.00 20.00           C
ATOM     24  O   LYS A   6      -1.760  -0.031   9.500  1.00 20.00           O
ATOM     25  N   LYS A   7      -1.314  -0.821   8.160  1.00 20.00           N
ATOM     26  CA  LYS A   7      -1.150  -1.992   9.000  1.00 20.00           C
ATOM     27  C   LYS A   7      -0.056  -1.609   9.730  1.00 20.00           C
ATOM     28  O   LYS A   7       0.336  -1.728  11.000  1.00 20.00           O
ATOM     29  N   ALA A   8       1.037  -1.152   9.660  1.00 20.00           N
ATOM     30  CA  ALA A   8       2.161  -0.787  10.500  1.00 20.00           C
ATOM     31  C   ALA A   8       1.594   0.224  11.230  1.00 20.00           C
ATOM     32  O   ALA A   8       1.643   0.631  12.500  1.00 20.00           O
ATOM     33  N   GLU A   9       0.954   1.221  11.160  1.00 20.00           N
ATOM     34  CA  GLU A   9       0.399   2.265  12.000  1.00 20.00           C
ATOM     35  C   GLU A   9      -0.498   1.531  12.730  1.00 20.00           C
ATOM     36  O   GLU A   9      -0.906   1.509  14.000  1.00 20.00           O
ATOM     37  N   GLU A  10      -1.369   0.728  12.660  1.00 20.00           N
ATOM     38  CA  GLU A  10      -2.300   0.000  13.500  1.00 20.00           C
ATOM     39  C   GLU A  10      -1.422  -0.756  14.230  1.00 20.00           C
ATOM     40  O   GLU A  10      -1.328  -1.155  15.500  1.00 20.00           O
ATOM     41  N   LEU A  11      -0.479  -1.474  14.160  1.00 20.00           N
ATOM     42  CA  LEU A  11       0.399  -2.265  15.000  1.00 20.00           C
ATOM     43  C   LEU A  11       0.991  -1.269  15.730  1.00 20.00           C
ATOM     44  O   LEU A  11       1.368  -1.108  17.000  1.00 20.00           O
ATOM     45  N   LEU A  12       1.535  -0.216  15.660  1.00 20.00           N
ATOM     46  CA  LEU A  12       2.161   0.787  16.500  1.00 20.00           C
ATOM     47  C   LEU A  12       1.077   1.196  17.230  1.00 20.00           C
ATOM     48  O   LEU A  12       0.853   1.539  18.500  1.00 20.00           O
ATOM     49  N   LYS A  13      -0.054   1.549  17.160  1.00 20.00           N
ATOM     50  CA  LYS A  13      -1.150   1.992  18.000  1.00 20.00           C
ATOM     51  C   LYS A  13      -1.365   0.853  18.730  1.00 20.00           C
ATOM     52  O   LYS A  13      -1.664   0.573  20.000  1.00 20.00           O
ATOM     53  N   ARG A  14      -1.516  -0.322  18.660  1.00 20.00           N
ATOM     54  CA  ARG A  14      -1.762  -1.478  19.500  1.00 20.00           C
ATOM     55  C   ARG A  14      -0.603  -1.493  20.230  1.00 20.00           C
ATOM     56  O   ARG A  14      -0.275  -1.738  21.500  1.00 20.00           O
ATOM     57  N   ALA A  15       0.581  -1.437  20.160  1.00 20.00           N
ATOM     58  CA  ALA A  15       1.762  -1.478  21.000  1.00 20.00           C
ATOM     59  C   ALA A  15       1.575  -0.335  21.730  1.00 20.00           C
ATOM     60  O   ALA A  15       1.760   0.031  23.000  1.00 20.00           O
ATOM     61  N   GLU A  16       1.314   0.821  21.660  1.00 20.00           N
ATOM     62  CA  GLU A  16       1.150   1.992  22.500  1.00 20.00           C
ATOM     63  C   GLU A  16       0.056   1.609  23.230  1.00 20.00           C
ATOM     64  O   GLU A  16      -0.336   1.728  24.500  1.00 20.00           O
ATOM     65  N   GLU A  17      -1.037   1.152  23.160  1.00 20.00           N
ATOM     66  CA  GLU A  17      -2.161   0.787  24.000  1.00 20.00           C
ATOM     67  C   GLU A  17      -1.594  -0.224  24.730  1.00 20.00           C
ATOM     68  O   GLU A  17      -1.643  -0.631  26.000  1.00 20.00           O
ATOM     69  N   LEU A  18      -0.954  -1.221  24.660  1.00 20.00           N
ATOM     70  CA  LEU A  18      -0.399  -2.265  25.500  1.00 20.00           C
ATOM     71  C   LEU A  18       0.498  -1.531  26.230  1.00 20.00           C
ATOM     72  O   LEU A  18       0.906  -1.509  27.500  1.00 20.00           O
ATOM     73  N   LEU A  19       1.369  -0.728  26.160  1.00 20.00           N
ATOM     74  CA  LEU A  19       2.300  -0.000  27.000  1.00 20.00           C
ATOM     75  C   LEU A  19       1.422   0.756  27.730  1.00 20.00           C
ATOM     76  O   LEU A  19       1.328   1.155  29.000  1.00 20.00           O
ATOM     77  N   LYS A  20       0.479   1.474  27.660  1.00 20.00           N
ATOM     78  CA  LYS A  20      -0.399   2.265  28.500  1.00 20.00           C
ATOM     79  C   LYS A  20      -0.991   1.269  29.230  1.00 20.00           C
ATOM     80  O   LYS A  20      -1.368   1.108  30.500  1.00 20.00           O
ATOM     81  N   LYS A  21      -1.535   0.216  29.160  1.00 20.00           N
ATOM     82  CA  LYS A  21      -2.161  -0.787  30.000  1.00 20.00           C
ATOM     83  C   LYS A  21      -1.077  -1.196  30.730  1.00 20.00           C
ATOM     84  O   LYS A  21      -0.853  -1.539  32.000  1.00 20.00           O
ATOM     85  N   ALA A  22       0.054  -1.549  30.660  1.00 20.00           N
ATOM     86  CA  ALA A  22       1.150  -1.992  31.500  1.00 20.00           C
ATOM     87  C   ALA A  22       1.365  -0.853  32.230  1.00 20.00           C
ATOM     88  O   ALA A  22       1.664  -0.573  33.500  1.00 20.00           O
ATOM     89  N   GLU A  23       1.516   0.322  32.160  1.00 20.00           N
ATOM     90  CA  GLU A  23       1.762   1.478  33.000  1.00 20.00           C
ATOM     91  C   GLU A  23       0.603   1.493  33.730  1.00 20.00           C
ATOM     92  O   GLU A  23       0.275   1.738  35.000  1.00 20.00           O
ATOM     93  N   GLU A  24      -0.581   1.437  33.660  1.00 20.00           N
ATOM     94  CA  GLU A  24      -1.762   1.478  34.500  1.00 20.00           C
ATOM     95  C   GLU A  24      -1.575   0.335  35.230  1.00 20.00           C
ATOM     96  O   GLU A  24      -1.760  -0.031  36.500  1.00 20.00           O
ATOM     97  N   LEU A  25      -1.314  -0.821  35.160  1.00 20.00           N
ATOM     98  CA  LEU A  25      -1.150  -1.992  36.000  1.00 20.00           C
ATOM     99  C   LEU A  25      -0.056  -1.609  36.730  1.00 20.00           C
ATOM    100  O   LEU A  25       0.336  -1.728  38.000  1.00 20.00           O
ATOM    101  N   ALA A  26       1.037  -1.152  36.660  1.00 20.00           N
ATOM    102  CA  ALA A  26       2.161  -0.787  37.500  1.00 20.00           C
ATOM    103  C   ALA A  26       1.594   0.224  38.230  1.00 20.00           C
ATOM    104  O   ALA A  26       1.643   0.631  39.500  1.00 20.00           O
ATOM    105  N   LYS A  27       0.954   1.221  38.160  1.00 20.00           N
ATOM    106  CA  LYS A  27       0.399   2.265  39.000  1.00 20.00           C
ATOM    107  C   LYS A  27      -0.498   1.531  39.730  1.00 20.00           C
ATOM    108  O   LYS A  27      -0.906   1.509  41.000  1.00 20.00           O
ATOM    109  N   ARG A  28      -1.369   0.728  39.660  1.00 20.00           N
ATOM    110  CA  ARG A  28      -2.300  -0.000  40.500  1.00 20.00           C
ATOM    111  C   ARG A  28      -1.422  -0.756  41.230  1.00 20.00           C
ATOM    112  O   ARG A  28      -1.328  -1.155  42.500  1.00 20.00           O
ATOM    113  N   LEU A  29      -0.479  -1.474  41.160  1.00 20.00           N
ATOM    114  CA  LEU A  29       0.399  -2.265  42.000  1.00 20.00           C
ATOM    115  C   LEU A  29       0.991  -1.269  42.730  1.00 20.00           C
ATOM    116  O   LEU A  29       1.368  -1.108  44.000  1.00 20.00           O
ATOM    117  N   GLY A  30       1.535  -0.216  42.660  1.00 20.00           N
ATOM    118  CA  GLY A  30       2.161   0.787  43.500  1.00 20.00           C
ATOM    119  C   GLY A  30       1.077   1.196  44.230  1.00 20.00           C
ATOM    120  O   GLY A  30       0.853   1.539  45.500  1.00 20.00           O
TER     121      GLY A  30
END
```

---

## FILE: examples/native/helix_b_synthetic.pdb

```text
HEADER    DE NOVO PROTEIN                         06-DEC-26   XSYN
TITLE     SYNTHETIC HELIX, MOVED, NOISY, DISPLACED TERMINUS (NOT REAL)
EXPDTA    THEORETICAL MODEL
ATOM      1  N   ALA A   1      13.568  -3.257   7.324  1.00 20.00           N
ATOM      2  CA  ALA A   1      13.768  -2.771   8.620  1.00 20.00           C
ATOM      3  C   ALA A   1      12.195  -2.503   8.983  1.00 20.00           C
ATOM      4  O   ALA A   1      11.127  -3.058  10.003  1.00 20.00           O
ATOM      5  N   GLU A   2      11.184  -3.058   8.558  1.00 20.00           N
ATOM      6  CA  GLU A   2       9.756  -3.027   8.711  1.00 20.00           C
ATOM      7  C   GLU A   2       9.826  -4.656   8.883  1.00 20.00           C
ATOM      8  O   GLU A   2       9.036  -5.456   9.898  1.00 20.00           O
ATOM      9  N   GLU A   3      10.212  -5.698   8.398  1.00 20.00           N
ATOM     10  CA  GLU A   3      10.031  -7.027   8.903  1.00 20.00           C
ATOM     11  C   GLU A   3      10.955  -6.843  10.172  1.00 20.00           C
ATOM     12  O   GLU A   3      11.056  -7.370  11.377  1.00 20.00           O
ATOM     13  N   LEU A   4      11.990  -6.720  10.525  1.00 20.00           N
ATOM     14  CA  LEU A   4      12.896  -6.398  11.767  1.00 20.00           C
ATOM     15  C   LEU A   4      11.742  -6.110  12.883  1.00 20.00           C
ATOM     16  O   LEU A   4      11.558  -6.081  13.805  1.00 20.00           O
ATOM     17  N   LEU A   5      10.985  -4.903  12.593  1.00 20.00           N
ATOM     18  CA  LEU A   5      10.405  -4.137  13.695  1.00 20.00           C
ATOM     19  C   LEU A   5       9.187  -5.512  13.692  1.00 20.00           C
ATOM     20  O   LEU A   5       8.542  -5.709  14.983  1.00 20.00           O
ATOM     21  N   LYS A   6       8.625  -5.818  12.936  1.00 20.00           N
ATOM     22  CA  LYS A   6       7.462  -6.971  13.606  1.00 20.00           C
ATOM     23  C   LYS A   6       8.093  -7.641  13.926  1.00 20.00           C
ATOM     24  O   LYS A   6       7.861  -8.783  14.743  1.00 20.00           O
ATOM     25  N   LYS A   7       9.224  -8.632  13.838  1.00 20.00           N
ATOM     26  CA  LYS A   7       9.951  -9.400  14.517  1.00 20.00           C
ATOM     27  C   LYS A   7      10.135  -8.784  15.771  1.00 20.00           C
ATOM     28  O   LYS A   7      10.027  -9.434  16.964  1.00 20.00           O
ATOM     29  N   ALA A   8      10.569  -7.874  16.373  1.00 20.00           N
ATOM     30  CA  ALA A   8      10.598  -7.576  17.546  1.00 20.00           C
ATOM     31  C   ALA A   8       9.597  -7.159  17.778  1.00 20.00           C
ATOM     32  O   ALA A   8       8.829  -7.528  18.979  1.00 20.00           O
ATOM     33  N   GLU A   9       8.467  -6.865  17.838  1.00 20.00           N
ATOM     34  CA  GLU A   9       7.131  -7.070  18.312  1.00 20.00           C
ATOM     35  C   GLU A   9       6.780  -7.853  18.493  1.00 20.00           C
ATOM     36  O   GLU A   9       6.243  -8.969  19.146  1.00 20.00           O
ATOM     37  N   GLU A  10       6.684  -8.997  18.070  1.00 20.00           N
ATOM     38  CA  GLU A  10       6.403 -10.421  18.123  1.00 20.00           C
ATOM     39  C   GLU A  10       7.111 -10.850  19.064  1.00 20.00           C
ATOM     40  O   GLU A  10       7.194 -11.490  20.288  1.00 20.00           O
ATOM     41  N   LEU A  11       8.370 -11.100  19.473  1.00 20.00           N
ATOM     42  CA  LEU A  11       9.027 -11.239  20.591  1.00 20.00           C
ATOM     43  C   LEU A  11       8.605 -10.240  21.669  1.00 20.00           C
ATOM     44  O   LEU A  11       8.595 -10.607  22.880  1.00 20.00           O
ATOM     45  N   LEU A  12       8.293  -9.529  21.671  1.00 20.00           N
ATOM     46  CA  LEU A  12       7.779  -8.541  23.088  1.00 20.00           C
ATOM     47  C   LEU A  12       6.653  -9.204  23.042  1.00 20.00           C
ATOM     48  O   LEU A  12       5.840  -9.626  24.251  1.00 20.00           O
ATOM     49  N   LYS A  13       5.730  -9.649  22.643  1.00 20.00           N
ATOM     50  CA  LYS A  13       4.203 -10.533  22.846  1.00 20.00           C
ATOM     51  C   LYS A  13       4.923 -11.460  23.333  1.00 20.00           C
ATOM     52  O   LYS A  13       4.386 -12.412  24.053  1.00 20.00           O
ATOM     53  N   ARG A  14       5.684 -12.550  23.090  1.00 20.00           N
ATOM     54  CA  ARG A  14       5.996 -13.650  23.405  1.00 20.00           C
ATOM     55  C   ARG A  14       6.612 -13.446  24.567  1.00 20.00           C
ATOM     56  O   ARG A  14       6.649 -13.793  25.694  1.00 20.00           O
ATOM     57  N   ALA A  15       7.533 -12.844  25.035  1.00 20.00           N
ATOM     58  CA  ALA A  15       7.542 -12.056  26.555  1.00 20.00           C
ATOM     59  C   ALA A  15       6.658 -11.846  27.072  1.00 20.00           C
ATOM     60  O   ALA A  15       6.213 -11.756  28.357  1.00 20.00           O
ATOM     61  N   GLU A  16       5.615 -10.895  27.104  1.00 20.00           N
ATOM     62  CA  GLU A  16       4.489 -10.338  27.904  1.00 20.00           C
ATOM     63  C   GLU A  16       3.691 -12.264  27.801  1.00 20.00           C
ATOM     64  O   GLU A  16       3.016 -12.469  28.768  1.00 20.00           O
ATOM     65  N   GLU A  17       3.392 -12.946  26.920  1.00 20.00           N
ATOM     66  CA  GLU A  17       2.501 -13.902  27.322  1.00 20.00           C
ATOM     67  C   GLU A  17       3.619 -15.049  27.950  1.00 20.00           C
ATOM     68  O   GLU A  17       3.550 -15.678  29.180  1.00 20.00           O
ATOM     69  N   LEU A  18       4.910 -14.977  28.214  1.00 20.00           N
ATOM     70  CA  LEU A  18       5.809 -15.729  29.183  1.00 20.00           C
ATOM     71  C   LEU A  18       5.465 -15.211  30.277  1.00 20.00           C
ATOM     72  O   LEU A  18       5.312 -15.272  31.687  1.00 20.00           O
ATOM     73  N   LEU A  19       5.557 -13.852  31.044  1.00 20.00           N
ATOM     74  CA  LEU A  19       5.341 -13.147  32.206  1.00 20.00           C
ATOM     75  C   LEU A  19       4.100 -13.636  32.386  1.00 20.00           C
ATOM     76  O   LEU A  19       3.182 -13.934  33.256  1.00 20.00           O
ATOM     77  N   LYS A  20       2.867 -13.602  31.810  1.00 20.00           N
ATOM     78  CA  LYS A  20       1.744 -13.578  32.127  1.00 20.00           C
ATOM     79  C   LYS A  20       1.599 -15.476  32.330  1.00 20.00           C
ATOM     80  O   LYS A  20       0.842 -15.911  33.273  1.00 20.00           O
ATOM     81  N   LYS A  21       1.853 -16.155  32.064  1.00 20.00           N
ATOM     82  CA  LYS A  21       2.134 -17.831  32.623  1.00 20.00           C
ATOM     83  C   LYS A  21       2.851 -17.387  33.873  1.00 20.00           C
ATOM     84  O   LYS A  21       2.527 -18.300  34.715  1.00 20.00           O
ATOM     85  N   ALA A  22       3.531 -17.043  33.756  1.00 20.00           N
ATOM     86  CA  ALA A  22       4.387 -17.255  35.379  1.00 20.00           C
ATOM     87  C   ALA A  22       3.782 -16.495  36.003  1.00 20.00           C
ATOM     88  O   ALA A  22       3.318 -16.636  37.371  1.00 20.00           O
ATOM     89  N   GLU A  23       3.121 -15.577  36.191  1.00 20.00           N
ATOM     90  CA  GLU A  23       2.169 -14.855  36.900  1.00 20.00           C
ATOM     91  C   GLU A  23       1.243 -15.918  37.003  1.00 20.00           C
ATOM     92  O   GLU A  23       0.572 -16.400  38.039  1.00 20.00           O
ATOM     93  N   GLU A  24       0.332 -16.551  36.558  1.00 20.00           N
ATOM     94  CA  GLU A  24      -0.518 -17.304  36.751  1.00 20.00           C
ATOM     95  C   GLU A  24       0.125 -18.417  37.576  1.00 20.00           C
ATOM     96  O   GLU A  24      -0.420 -19.691  38.100  1.00 20.00           O
ATOM     97  N   LEU A  25       4.613 -20.742  37.172  1.00 20.00           N
ATOM     98  CA  LEU A  25       5.301 -22.175  37.881  1.00 20.00           C
ATOM     99  C   LEU A  25       5.488 -21.375  39.173  1.00 20.00           C
ATOM    100  O   LEU A  25       5.357 -21.640  40.588  1.00 20.00           O
ATOM    101  N   ALA A  26       6.321 -20.543  39.827  1.00 20.00           N
ATOM    102  CA  ALA A  26       6.652 -20.132  40.941  1.00 20.00           C
ATOM    103  C   ALA A  26       5.461 -19.917  41.465  1.00 20.00           C
ATOM    104  O   ALA A  26       4.560 -20.118  42.800  1.00 20.00           O
ATOM    105  N   LYS A  27       4.682 -19.580  41.297  1.00 20.00           N
ATOM    106  CA  LYS A  27       3.695 -19.603  41.654  1.00 20.00           C
ATOM    107  C   LYS A  27       3.278 -21.233  41.983  1.00 20.00           C
ATOM    108  O   LYS A  27       2.551 -21.882  43.058  1.00 20.00           O
ATOM    109  N   ARG A  28       3.763 -22.096  41.426  1.00 20.00           N
ATOM    110  CA  ARG A  28       3.436 -23.590  41.612  1.00 20.00           C
ATOM    111  C   ARG A  28       4.364 -23.925  42.288  1.00 20.00           C
ATOM    112  O   ARG A  28       3.796 -24.675  43.850  1.00 20.00           O
ATOM    113  N   LEU A  29       5.691 -24.116  42.888  1.00 20.00           N
ATOM    114  CA  LEU A  29       6.891 -24.722  43.842  1.00 20.00           C
ATOM    115  C   LEU A  29       5.960 -23.773  45.103  1.00 20.00           C
ATOM    116  O   LEU A  29       6.026 -23.915  46.025  1.00 20.00           O
ATOM    117  N   GLY A  30       6.489 -22.911  45.291  1.00 20.00           N
ATOM    118  CA  GLY A  30       5.767 -22.298  46.592  1.00 20.00           C
ATOM    119  C   GLY A  30       4.599 -22.817  46.757  1.00 20.00           C
ATOM    120  O   GLY A  30       3.717 -23.434  47.630  1.00 20.00           O
TER     121      GLY A  30
END
```

---

## FILE: examples/native/dimer_synthetic.pdb

```text
HEADER    DE NOVO PROTEIN                         06-DEC-26   XSYN
TITLE     SYNTHETIC TWO-CHAIN MODEL (NOT A REAL STRUCTURE)
EXPDTA    THEORETICAL MODEL
ATOM      1  N   ALA A   1       1.369  -0.728  -0.840  1.00 20.00           N
ATOM      2  CA  ALA A   1       2.300   0.000   0.000  1.00 20.00           C
ATOM      3  C   ALA A   1       1.422   0.756   0.730  1.00 20.00           C
ATOM      4  O   ALA A   1       1.328   1.155   2.000  1.00 20.00           O
ATOM      5  N   GLU A   2       0.479   1.474   0.660  1.00 20.00           N
ATOM      6  CA  GLU A   2      -0.399   2.265   1.500  1.00 20.00           C
ATOM      7  C   GLU A   2      -0.991   1.269   2.230  1.00 20.00           C
ATOM      8  O   GLU A   2      -1.368   1.108   3.500  1.00 20.00           O
ATOM      9  N   GLU A   3      -1.535   0.216   2.160  1.00 20.00           N
ATOM     10  CA  GLU A   3      -2.161  -0.787   3.000  1.00 20.00           C
ATOM     11  C   GLU A   3      -1.077  -1.196   3.730  1.00 20.00           C
ATOM     12  O   GLU A   3      -0.853  -1.539   5.000  1.00 20.00           O
ATOM     13  N   LEU A   4       0.054  -1.549   3.660  1.00 20.00           N
ATOM     14  CA  LEU A   4       1.150  -1.992   4.500  1.00 20.00           C
ATOM     15  C   LEU A   4       1.365  -0.853   5.230  1.00 20.00           C
ATOM     16  O   LEU A   4       1.664  -0.573   6.500  1.00 20.00           O
ATOM     17  N   LEU A   5       1.516   0.322   5.160  1.00 20.00           N
ATOM     18  CA  LEU A   5       1.762   1.478   6.000  1.00 20.00           C
ATOM     19  C   LEU A   5       0.603   1.493   6.730  1.00 20.00           C
ATOM     20  O   LEU A   5       0.275   1.738   8.000  1.00 20.00           O
ATOM     21  N   LYS A   6      -0.581   1.437   6.660  1.00 20.00           N
ATOM     22  CA  LYS A   6      -1.762   1.478   7.500  1.00 20.00           C
ATOM     23  C   LYS A   6      -1.575   0.335   8.230  1.00 20.00           C
ATOM     24  O   LYS A   6      -1.760  -0.031   9.500  1.00 20.00           O
ATOM     25  N   LYS A   7      -1.314  -0.821   8.160  1.00 20.00           N
ATOM     26  CA  LYS A   7      -1.150  -1.992   9.000  1.00 20.00           C
ATOM     27  C   LYS A   7      -0.056  -1.609   9.730  1.00 20.00           C
ATOM     28  O   LYS A   7       0.336  -1.728  11.000  1.00 20.00           O
ATOM     29  N   ALA A   8       1.037  -1.152   9.660  1.00 20.00           N
ATOM     30  CA  ALA A   8       2.161  -0.787  10.500  1.00 20.00           C
ATOM     31  C   ALA A   8       1.594   0.224  11.230  1.00 20.00           C
ATOM     32  O   ALA A   8       1.643   0.631  12.500  1.00 20.00           O
ATOM     33  N   GLU A   9       0.954   1.221  11.160  1.00 20.00           N
ATOM     34  CA  GLU A   9       0.399   2.265  12.000  1.00 20.00           C
ATOM     35  C   GLU A   9      -0.498   1.531  12.730  1.00 20.00           C
ATOM     36  O   GLU A   9      -0.906   1.509  14.000  1.00 20.00           O
ATOM     37  N   GLU A  10      -1.369   0.728  12.660  1.00 20.00           N
ATOM     38  CA  GLU A  10      -2.300   0.000  13.500  1.00 20.00           C
ATOM     39  C   GLU A  10      -1.422  -0.756  14.230  1.00 20.00           C
ATOM     40  O   GLU A  10      -1.328  -1.155  15.500  1.00 20.00           O
ATOM     41  N   LEU A  11      -0.479  -1.474  14.160  1.00 20.00           N
ATOM     42  CA  LEU A  11       0.399  -2.265  15.000  1.00 20.00           C
ATOM     43  C   LEU A  11       0.991  -1.269  15.730  1.00 20.00           C
ATOM     44  O   LEU A  11       1.368  -1.108  17.000  1.00 20.00           O
ATOM     45  N   LEU A  12       1.535  -0.216  15.660  1.00 20.00           N
ATOM     46  CA  LEU A  12       2.161   0.787  16.500  1.00 20.00           C
ATOM     47  C   LEU A  12       1.077   1.196  17.230  1.00 20.00           C
ATOM     48  O   LEU A  12       0.853   1.539  18.500  1.00 20.00           O
ATOM     49  N   LYS A  13      -0.054   1.549  17.160  1.00 20.00           N
ATOM     50  CA  LYS A  13      -1.150   1.992  18.000  1.00 20.00           C
ATOM     51  C   LYS A  13      -1.365   0.853  18.730  1.00 20.00           C
ATOM     52  O   LYS A  13      -1.664   0.573  20.000  1.00 20.00           O
ATOM     53  N   ARG A  14      -1.516  -0.322  18.660  1.00 20.00           N
ATOM     54  CA  ARG A  14      -1.762  -1.478  19.500  1.00 20.00           C
ATOM     55  C   ARG A  14      -0.603  -1.493  20.230  1.00 20.00           C
ATOM     56  O   ARG A  14      -0.275  -1.738  21.500  1.00 20.00           O
ATOM     57  N   ALA A  15       0.581  -1.437  20.160  1.00 20.00           N
ATOM     58  CA  ALA A  15       1.762  -1.478  21.000  1.00 20.00           C
ATOM     59  C   ALA A  15       1.575  -0.335  21.730  1.00 20.00           C
ATOM     60  O   ALA A  15       1.760   0.031  23.000  1.00 20.00           O
ATOM     61  N   GLU A  16       1.314   0.821  21.660  1.00 20.00           N
ATOM     62  CA  GLU A  16       1.150   1.992  22.500  1.00 20.00           C
ATOM     63  C   GLU A  16       0.056   1.609  23.230  1.00 20.00           C
ATOM     64  O   GLU A  16      -0.336   1.728  24.500  1.00 20.00           O
ATOM     65  N   GLU A  17      -1.037   1.152  23.160  1.00 20.00           N
ATOM     66  CA  GLU A  17      -2.161   0.787  24.000  1.00 20.00           C
ATOM     67  C   GLU A  17      -1.594  -0.224  24.730  1.00 20.00           C
ATOM     68  O   GLU A  17      -1.643  -0.631  26.000  1.00 20.00           O
ATOM     69  N   LEU A  18      -0.954  -1.221  24.660  1.00 20.00           N
ATOM     70  CA  LEU A  18      -0.399  -2.265  25.500  1.00 20.00           C
ATOM     71  C   LEU A  18       0.498  -1.531  26.230  1.00 20.00           C
ATOM     72  O   LEU A  18       0.906  -1.509  27.500  1.00 20.00           O
ATOM     73  N   LEU A  19       1.369  -0.728  26.160  1.00 20.00           N
ATOM     74  CA  LEU A  19       2.300  -0.000  27.000  1.00 20.00           C
ATOM     75  C   LEU A  19       1.422   0.756  27.730  1.00 20.00           C
ATOM     76  O   LEU A  19       1.328   1.155  29.000  1.00 20.00           O
ATOM     77  N   LYS A  20       0.479   1.474  27.660  1.00 20.00           N
ATOM     78  CA  LYS A  20      -0.399   2.265  28.500  1.00 20.00           C
ATOM     79  C   LYS A  20      -0.991   1.269  29.230  1.00 20.00           C
ATOM     80  O   LYS A  20      -1.368   1.108  30.500  1.00 20.00           O
TER      81      LYS A  20
ATOM     82  N   ALA B   1     -14.175   7.326   1.801  1.00 20.00           N
ATOM     83  CA  ALA B   1     -13.394   6.204   1.440  1.00 20.00           C
ATOM     84  C   ALA B   1     -14.222   4.434   1.643  1.00 20.00           C
ATOM     85  O   ALA B   1     -14.106   3.617   1.017  1.00 20.00           O
ATOM     86  N   GLU B   2     -14.538   4.492   2.952  1.00 20.00           N
ATOM     87  CA  GLU B   2     -15.043   3.264   3.266  1.00 20.00           C
ATOM     88  C   GLU B   2     -15.752   3.119   3.018  1.00 20.00           C
ATOM     89  O   GLU B   2     -16.753   2.703   2.780  1.00 20.00           O
ATOM     90  N   GLU B   3     -17.043   4.790   2.698  1.00 20.00           N
ATOM     91  CA  GLU B   3     -18.498   4.084   3.034  1.00 20.00           C
ATOM     92  C   GLU B   3     -18.247   4.019   1.478  1.00 20.00           C
ATOM     93  O   GLU B   3     -18.713   3.212   0.086  1.00 20.00           O
ATOM     94  N   LEU B   4     -17.446   4.430   0.460  1.00 20.00           N
ATOM     95  CA  LEU B   4     -17.114   4.123  -0.901  1.00 20.00           C
ATOM     96  C   LEU B   4     -16.433   3.070  -1.183  1.00 20.00           C
ATOM     97  O   LEU B   4     -16.872   1.759  -1.727  1.00 20.00           O
ATOM     98  N   LEU B   5     -16.330   1.912  -0.776  1.00 20.00           N
ATOM     99  CA  LEU B   5     -15.627   0.704  -0.647  1.00 20.00           C
ATOM    100  C   LEU B   5     -16.837   0.225  -0.087  1.00 20.00           C
ATOM    101  O   LEU B   5     -17.404  -1.142  -0.113  1.00 20.00           O
ATOM    102  N   LYS B   6     -17.901   0.095   0.992  1.00 20.00           N
ATOM    103  CA  LYS B   6     -19.040  -0.688   1.051  1.00 20.00           C
ATOM    104  C   LYS B   6     -20.027  -0.290   0.255  1.00 20.00           C
ATOM    105  O   LYS B   6     -20.426  -1.299  -0.605  1.00 20.00           O
ATOM    106  N   LYS B   7     -20.076   0.546  -0.775  1.00 20.00           N
ATOM    107  CA  LYS B   7     -21.432   0.720  -1.677  1.00 20.00           C
ATOM    108  C   LYS B   7     -20.734  -0.158  -2.937  1.00 20.00           C
ATOM    109  O   LYS B   7     -20.463  -1.093  -3.601  1.00 20.00           O
ATOM    110  N   ALA B   8     -19.105  -0.060  -3.028  1.00 20.00           N
ATOM    111  CA  ALA B   8     -18.434  -1.026  -4.692  1.00 20.00           C
ATOM    112  C   ALA B   8     -18.703  -2.188  -3.717  1.00 20.00           C
ATOM    113  O   ALA B   8     -18.999  -3.590  -4.415  1.00 20.00           O
ATOM    114  N   GLU B   9     -18.790  -3.133  -2.408  1.00 20.00           N
ATOM    115  CA  GLU B   9     -18.996  -4.174  -2.106  1.00 20.00           C
ATOM    116  C   GLU B   9     -20.503  -4.052  -2.191  1.00 20.00           C
ATOM    117  O   GLU B   9     -21.003  -5.207  -2.635  1.00 20.00           O
ATOM    118  N   GLU B  10     -21.400  -3.338  -2.285  1.00 20.00           N
ATOM    119  CA  GLU B  10     -22.949  -4.250  -1.973  1.00 20.00           C
ATOM    120  C   GLU B  10     -22.656  -3.873  -3.632  1.00 20.00           C
ATOM    121  O   GLU B  10     -23.786  -4.690  -4.739  1.00 20.00           O
ATOM    122  N   LEU B  11     -22.546  -3.008  -4.306  1.00 20.00           N
ATOM    123  CA  LEU B  11     -22.867  -3.718  -6.396  1.00 20.00           C
ATOM    124  C   LEU B  11     -21.964  -4.358  -6.402  1.00 20.00           C
ATOM    125  O   LEU B  11     -23.001  -6.118  -7.228  1.00 20.00           O
ATOM    126  N   LEU B  12     -20.606  -5.478  -6.010  1.00 20.00           N
ATOM    127  CA  LEU B  12     -21.102  -7.265  -6.494  1.00 20.00           C
ATOM    128  C   LEU B  12     -21.449  -7.258  -6.119  1.00 20.00           C
ATOM    129  O   LEU B  12     -21.730  -8.577  -5.925  1.00 20.00           O
ATOM    130  N   LYS B  13     -21.905  -8.029  -5.348  1.00 20.00           N
ATOM    131  CA  LYS B  13     -22.662  -8.698  -4.065  1.00 20.00           C
ATOM    132  C   LYS B  13     -23.693  -8.653  -5.236  1.00 20.00           C
ATOM    133  O   LYS B  13     -24.877  -9.313  -5.533  1.00 20.00           O
ATOM    134  N   ARG B  14     -24.291  -7.447  -5.426  1.00 20.00           N
ATOM    135  CA  ARG B  14     -25.954  -7.354  -6.072  1.00 20.00           C
ATOM    136  C   ARG B  14     -25.654  -7.921  -7.351  1.00 20.00           C
ATOM    137  O   ARG B  14     -25.707  -8.531  -8.213  1.00 20.00           O
ATOM    138  N   ALA B  15     -24.405  -7.436  -8.400  1.00 20.00           N
ATOM    139  CA  ALA B  15     -23.782  -8.332  -9.414  1.00 20.00           C
ATOM    140  C   ALA B  15     -24.304  -9.549  -9.028  1.00 20.00           C
ATOM    141  O   ALA B  15     -24.216 -11.157  -9.959  1.00 20.00           O
ATOM    142  N   GLU B  16     -23.050 -10.166  -8.719  1.00 20.00           N
ATOM    143  CA  GLU B  16     -23.483 -11.869  -8.124  1.00 20.00           C
ATOM    144  C   GLU B  16     -24.654 -12.392  -7.986  1.00 20.00           C
ATOM    145  O   GLU B  16     -25.549 -12.993  -8.290  1.00 20.00           O
ATOM    146  N   GLU B  17     -25.586 -12.171  -7.164  1.00 20.00           N
ATOM    147  CA  GLU B  17     -27.455 -11.970  -7.570  1.00 20.00           C
ATOM    148  C   GLU B  17     -27.488 -12.200  -8.228  1.00 20.00           C
ATOM    149  O   GLU B  17     -27.677 -12.548  -9.325  1.00 20.00           O
ATOM    150  N   LEU B  18     -27.930 -11.078  -8.886  1.00 20.00           N
ATOM    151  CA  LEU B  18     -28.056 -11.546 -10.950  1.00 20.00           C
ATOM    152  C   LEU B  18     -27.105 -12.497 -11.495  1.00 20.00           C
ATOM    153  O   LEU B  18     -27.514 -12.618 -12.317  1.00 20.00           O
ATOM    154  N   LEU B  19     -26.118 -12.691 -11.497  1.00 20.00           N
ATOM    155  CA  LEU B  19     -25.257 -13.752 -12.152  1.00 20.00           C
ATOM    156  C   LEU B  19     -26.545 -15.077 -12.096  1.00 20.00           C
ATOM    157  O   LEU B  19     -26.557 -16.198 -11.872  1.00 20.00           O
ATOM    158  N   LYS B  20     -26.536 -15.337 -10.320  1.00 20.00           N
ATOM    159  CA  LYS B  20     -27.286 -16.387  -9.973  1.00 20.00           C
ATOM    160  C   LYS B  20     -28.265 -16.315 -10.532  1.00 20.00           C
ATOM    161  O   LYS B  20     -29.231 -17.306 -10.682  1.00 20.00           O
TER     162      LYS B  20
END
```

---

## FILE: examples/native/alignment_synthetic.fasta

```text
>seq1 synthetic
MKVLAAGIDEHW-LPS
>seq2 synthetic
MKILASGLDERW-LPT
>seq3 synthetic
MRVIAAGVEEKWALPS
>seq4 synthetic
MKVLGAGIDEHF--PA
>seq5 synthetic
MKLLAAGIDQHW-LPS
```

---

## DIFF: modified existing files (git diff)

```diff
diff --git a/AGENTS.md b/AGENTS.md
index c69f934..6fa05ca 100644
--- a/AGENTS.md
+++ b/AGENTS.md
@@ -11,7 +11,8 @@ Yerel çalışan, CPU-only protein biyoinformatiği platformu (bitirme projesi).
 ## Komutlar
 - Kurulum: `python -m venv .venv` ; `.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` (pytest + isteğe bağlı Biopython 1.85)
 - Mol* (isteğe bağlı yapı görüntüleyici, git-ignore): `.venv\Scripts\python.exe tools/fetch_molstar.py`
-- Test: `.venv\Scripts\python.exe -m pytest` (2026-12-06: 116 test; 115 geçer, 1 atlanır — resmi OpenCloning doğrulaması için `REA_OC_PYTHON`)
+- Test: `.venv\Scripts\python.exe -m pytest` (2026-12-06: 389 test; 388 geçer, 1 atlanır — resmi OpenCloning doğrulaması için `REA_OC_PYTHON`)
+- Yerel araçlar (`engine/localbench/native`, standart kütüphane): `native.superpose` (PyMOL 3.1.0 oracle), `native.conservation` (Jalview 2.11.5.3 oracle); golden: `references/golden/native`, rapor: `reports/NATIVE_TOOLS.md`. Golden dosyalar sessizce yeniden üretilmez.
 - Çalıştır: `.venv\Scripts\python.exe applications/web/server.py` → http://127.0.0.1:8770
 - CLI: `PYTHONPATH=engine`, sonra `python -m localbench.cli status`
 - EMBOSS ikilileri repoda yok; derleme: `tools/msys.ps1 "bash tools/build_emboss.sh"`
diff --git a/CLAUDE.md b/CLAUDE.md
index c69f934..6fa05ca 100644
--- a/CLAUDE.md
+++ b/CLAUDE.md
@@ -11,7 +11,8 @@ Yerel çalışan, CPU-only protein biyoinformatiği platformu (bitirme projesi).
 ## Komutlar
 - Kurulum: `python -m venv .venv` ; `.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` (pytest + isteğe bağlı Biopython 1.85)
 - Mol* (isteğe bağlı yapı görüntüleyici, git-ignore): `.venv\Scripts\python.exe tools/fetch_molstar.py`
-- Test: `.venv\Scripts\python.exe -m pytest` (2026-12-06: 116 test; 115 geçer, 1 atlanır — resmi OpenCloning doğrulaması için `REA_OC_PYTHON`)
+- Test: `.venv\Scripts\python.exe -m pytest` (2026-12-06: 389 test; 388 geçer, 1 atlanır — resmi OpenCloning doğrulaması için `REA_OC_PYTHON`)
+- Yerel araçlar (`engine/localbench/native`, standart kütüphane): `native.superpose` (PyMOL 3.1.0 oracle), `native.conservation` (Jalview 2.11.5.3 oracle); golden: `references/golden/native`, rapor: `reports/NATIVE_TOOLS.md`. Golden dosyalar sessizce yeniden üretilmez.
 - Çalıştır: `.venv\Scripts\python.exe applications/web/server.py` → http://127.0.0.1:8770
 - CLI: `PYTHONPATH=engine`, sonra `python -m localbench.cli status`
 - EMBOSS ikilileri repoda yok; derleme: `tools/msys.ps1 "bash tools/build_emboss.sh"`
diff --git a/THIRD_PARTY_NOTICES.md b/THIRD_PARTY_NOTICES.md
index 03bcffe..a3d18f5 100644
--- a/THIRD_PARTY_NOTICES.md
+++ b/THIRD_PARTY_NOTICES.md
@@ -13,6 +13,9 @@ açık iştir. Bu dosya hukuki görüş değildir.
 | OpenCloning_LinkML | 2.0.1 | Yalnız doğrulama: dışa aktarılan JSON'un resmi pydantic modele uyduğu ayrı bir sanal ortamda test edilir (`REA_OC_PYTHON`) | MIT, "Copyright (c) 2023 Manuel Lera-Ramirez" (repo LICENSE, alt ajan raporu ile okundu) | Kod kopyalanmadı; yalnızca açık şema izlendi. OpenCloning arka uç/ön ucu kullanılmadı |
 | REA — Reverse Engineer Anything (morluto/rea) | `rea-agents` 7.0.0, zip commit `dc9d6d3f` | Kanıt kaydı tasarımı için fikir kaynağı (authority / limitations / unknowns / yürütülmüş kontrol). Kod kopyalanmadı, ürüne eklenmedi | MIT, "Copyright (c) 2026 morluto" (zip içindeki `LICENSE`); kendi `THIRD_PARTY_NOTICES.md`'si GPL-3 MinGW çalışma zamanı ve LGPL Frida gibi isteğe bağlı bileşenler listeler | Ürünle dağıtılmıyor. Ayrıntı: `tools/rea/README.md` |
 | Python embeddable | 3.11.9 | Taşınabilir paket | PSF (`vendor/README.md`) | değişmedi |
+| PyMOL open-source | 3.1.0 (conda-forge `pymol-open-source-3.1.0-py311hcdc2de3_9`, `_cmd.pyd` sha256 golden içinde) | **Yalnız doğrulama oracle'ı**: `native.superpose` golden çıktıları ürün dışında PyMOL çalıştırılarak üretildi (`validation/native/make_golden_superpose.py`). Kod kopyalanmadı; aykırı nokta eleme döngüsünün davranışı yeniden uygulandı | "Open-Source PyMOL Copyright Notice" (BSD tarzı, izin verici; paket içindeki `pymol_path/LICENSE` okundu) | Ürünle dağıtılmıyor, bağımlılık değil |
+| Jalview | 2.11.5.3 (`jalview-all-2.11.5.3-j1.8.jar`, sha256 golden içinde) | **Yalnız doğrulama oracle'ı**: `native.conservation` golden çıktıları jar çalıştırılarak üretildi (`validation/native/BatchCons.java` kendi yazdığımız sürücü). Kod kopyalanmadı. Özellik tablosu (`engine/localbench/native/data/amas_properties.json`) olgusal bilimsel veridir (Taylor 1986; Livingstone & Barton 1993) | GPL-3.0 (Jalview dağıtımı) | Ürünle dağıtılmıyor, bağımlılık değil. GPL kodu LocalBench'e girmedi |
+| Biopython `SVDSuperimposer` | 1.85 (yukarıdaki satır) | İsteğe bağlı ikinci referans: `native.superpose` son fit RMSD'si için bağımsız çapraz kontrol | (yukarıdaki satır) | Yoksa kontrol "çalışmadı" olarak raporlanır |
 
 ## Kullanılmayanlar (bu tur)
 - **pydna** ve **OpenCloning backend**: ikinci referans adayı; lisans ve bağımlılık ağacı bu turda kontrol edilmedi, kurulmadı.
diff --git a/applications/web/exports.py b/applications/web/exports.py
index 1e12bb7..5e5b096 100644
--- a/applications/web/exports.py
+++ b/applications/web/exports.py
@@ -14,7 +14,20 @@ from localbench import parsers
 from localbench.fsutil import ROOT
 
 
+def native_payload(job: dict) -> dict:
+    """Native tools: result.json is already the deterministic scientific record; other outputs are raw text."""
+    d = ROOT / job["out_dir"]
+    env = json.loads((d / "result.json").read_text(encoding="utf-8"))
+    raw = {n: (d / n).read_text(encoding="utf-8") for n in job.get("outputs", []) if n != "result.json"}
+    return {"tool": job["tool"], "engine": f"LocalBench native {env['tool']} {env['version']} ({env['method']})",
+            "config": job["config"], "results": env["result"], "graphs": {}, "raw_outputs": raw,
+            "notes": [f"Validation: {env['validation'].get('oracle', '')} ({env['validation'].get('golden', '')})."],
+            "warnings": env.get("warnings", []), "references": env.get("references", [])}
+
+
 def scientific_payload(job: dict) -> dict:
+    if job.get("backend", "").startswith("python:"):
+        return native_payload(job)
     d = ROOT / job["out_dir"]
     tool = job["tool"].split(".", 1)[1]
     outputs, graphs = {}, {}
@@ -65,7 +78,12 @@ def to_csv(job) -> str:
     w = csv.writer(buf, lineterminator="\n")
     w.writerow(["# tool", p["tool"], "config_hash", p["config"]["config_hash"]])
     r = p["results"]
-    if tool == "pepstats":
+    if job.get("backend", "").startswith("python:"):
+        from localbench.native import registry as native
+        head, rows = native.get(job["tool"]).table(r)
+        w.writerow(head)
+        w.writerows(rows)
+    elif tool == "pepstats":
         w.writerow(["sequence", "molecular_weight", "residues", "charge", "isoelectric_point", "a280_reduced",
                     "a280_cystine", "inclusion_body_improbability"])
         for x in r:
diff --git a/applications/web/server.py b/applications/web/server.py
index b88a196..4beef8c 100644
--- a/applications/web/server.py
+++ b/applications/web/server.py
@@ -9,6 +9,9 @@ Guided and Expert modes are two views over ONE execution API:
   POST /api/jobs/<id>/cancel
   GET  /api/jobs/<id>/export/<fmt> json | csv | html | zip  (identical for identical configurations)
   GET  /api/status                 platform / research status
+  GET  /api/tools/native           native tool specs (+ method, references, validation, interface contract)
+  GET  /api/native/examples        synthetic example inputs for the native tools
+  GET  /api/resources              job admission gate (CPU slots, memory budget)
   GET  /api/jobs/<id>/evidence     localbench.evidence record (with independent cross-checks where available)
   POST /api/files/preview          {name, data_b64} -> read-only file preview + field report (file never stored)
   POST /api/projects/validate      {project} -> normalised localbench.project JSON
@@ -41,6 +44,8 @@ from localbench.adapters import opencloning  # noqa: E402
 from localbench.backends import emboss as emboss_backend  # noqa: E402
 from localbench.checkpoint import Checkpoints  # noqa: E402
 from localbench.jobs import JobManager  # noqa: E402
+from localbench.native import examples_data, registry as native  # noqa: E402
+from localbench.native.base import ToolError  # noqa: E402
 from localbench.registry.catalog import Catalog  # noqa: E402
 from localbench.research.abliteration import AbliterationClient  # noqa: E402
 import exports  # noqa: E402
@@ -66,6 +71,17 @@ def examples() -> dict:
             "lysozyme_pair": {"label": "İnsan ve tavuk lizozim", "inputs": {"asequence": h, "bsequence": c}}}
 
 
+def native_examples() -> dict:
+    s = examples_data.structure_examples()
+    return {"native.superpose": {"helix": {"label": "Sentetik heliks: hareketli kopya üzerine (yapay veri)",
+                                           "inputs": {"mobile": s["helix_b"], "target": s["helix_a"]}},
+                                 "dimer": {"label": "Sentetik dimer: B zinciri A üzerine (yapay veri)",
+                                           "inputs": {"mobile": s["dimer"], "target": s["dimer"]},
+                                           "params": {"mobile_chain": "B", "target_chain": "A"}}},
+            "native.conservation": {"alignment": {"label": "Sentetik protein hizalaması (yapay veri)",
+                                                  "inputs": {"alignment": examples_data.ALIGNMENT}}}}
+
+
 def tool_status(spec) -> dict:
     return {"reference": "verified" if emboss_backend.available(spec.name) else "unavailable",
             "reference_note": "EMBOSS 6.6.0 built from official source; 23 golden cases reproduce byte-for-byte",
@@ -88,7 +104,10 @@ def job_evidence(job: dict) -> dict:
     cache = d / "evidence.json"
     if cache.exists() and job["status"] in ("done", "failed", "cancelled"):
         return json.loads(cache.read_text(encoding="utf-8"))
-    texts = {p.stem: p.read_text(encoding="utf-8") for p in sorted(d.glob("*.fasta"))}
+    if job.get("input_files"):        # native tools: inputs of any type, named in the job record
+        texts = {n: (d / f).read_text(encoding="utf-8") for n, f in sorted(job["input_files"].items())}
+    else:
+        texts = {p.stem: p.read_text(encoding="utf-8") for p in sorted(d.glob("*.fasta"))}
     payload = exports.scientific_payload(job) if job["status"] == "done" else {}
     rec = evidence.from_job(job, payload, texts, crosscheck.for_job(job, payload, texts))
     if job["status"] in ("done", "failed", "cancelled"):
@@ -168,6 +187,12 @@ class Handler(BaseHTTPRequestHandler):
                 return self._send(200, f.read_bytes(), ctype, {"Cache-Control": "max-age=86400"})
             if path == "/api/tools":
                 return self._send(200, tools_payload())
+            if path == "/api/tools/native":
+                return self._send(200, [native.describe(t) for t in native.ids()])
+            if path == "/api/native/examples":
+                return self._send(200, native_examples())
+            if path == "/api/resources":
+                return self._send(200, JOBS.gate.status())
             if path == "/api/examples":
                 return self._send(200, examples())
             if path == "/api/jobs":
@@ -215,7 +240,10 @@ class Handler(BaseHTTPRequestHandler):
                 mode = body.get("mode", "expert")
                 if mode not in ("guided", "expert"):
                     raise ValueError("mode must be guided or expert")
-                job = JOBS.submit(body["tool"], body.get("params") or {}, body.get("inputs") or {}, mode)
+                try:
+                    job = JOBS.submit(body["tool"], body.get("params") or {}, body.get("inputs") or {}, mode)
+                except ToolError as e:           # typed error for native tools: {error, code, field}
+                    return self._send(400, {"error": e.message, "code": e.code, "field": e.field})
                 return self._send(201, job)
             m = re.fullmatch(r"/api/jobs/([\w-]+)/cancel", path)
             if m:
diff --git a/engine/localbench/crosscheck.py b/engine/localbench/crosscheck.py
index 8b74236..f47c0ef 100644
--- a/engine/localbench/crosscheck.py
+++ b/engine/localbench/crosscheck.py
@@ -94,10 +94,46 @@ def alignment(tool: str, results: list, params: dict, fa: str, fb: str) -> list:
              "difference": round(abs(score - eng), 4)}]
 
 
+SUPERPOSE_RMSD_TOL = 1e-6   # Angstrom; both are exact least-squares solutions on the same pairs
+
+
+def superpose(result: dict, params: dict, inputs_text: dict) -> list:
+    """Final fit of native.superpose vs Biopython SVDSuperimposer (SVD/Kabsch) on the same kept atom pairs.
+
+    Checks the least-squares fit only; the outlier-rejection loop has no second implementation here (it is
+    validated against PyMOL at release time)."""
+    ver = _bio()
+    if not ver:
+        return [_not_run("rmsd", "Biopython not installed")]
+    try:
+        import numpy as np
+        from Bio.SVDSuperimposer import SVDSuperimposer
+    except ImportError as e:
+        return [_not_run("rmsd", f"Biopython SVDSuperimposer unavailable: {e}")]
+    from .native import superpose as sp
+    pm, pt, _ = sp.TOOL._pairs(params, inputs_text)
+    keep = [k for k in (p["kept"] for p in result["pairs"])]
+    P = np.array([a["xyz"] for a, k in zip(pm, keep) if k], dtype=float)
+    Q = np.array([b["xyz"] for b, k in zip(pt, keep) if k], dtype=float)
+    if len(P) < 1:
+        return [_not_run("rmsd", "no kept pairs")]
+    s = SVDSuperimposer()
+    s.set(Q, P)          # (reference, moving)
+    s.run()
+    ref = float(s.get_rms())
+    return [{"name": "rmsd", "subject": "mobile onto target (kept pairs)", "executed": True,
+             "agree": abs(ref - result["rmsd"]) <= SUPERPOSE_RMSD_TOL + 1e-6,
+             "reference": f"Biopython {ver} SVDSuperimposer (Kabsch/SVD)", "reference_value": round(ref, 6),
+             "engine_value": result["rmsd"], "tolerance": f"absolute {SUPERPOSE_RMSD_TOL} A (+1e-6 rounding)",
+             "difference": round(abs(ref - result["rmsd"]), 9)}]
+
+
 def for_job(job: dict, payload: dict, inputs_text: dict) -> list:
-    tool = job["tool"].split(".", 1)[1]
     if job.get("status") != "done":
         return []
+    if job["tool"] == "native.superpose":
+        return superpose(payload.get("results") or {}, job.get("params", {}), inputs_text)
+    tool = job["tool"].split(".", 1)[1]
     if tool == "pepstats":
         return pepstats(payload.get("results"), inputs_text.get("sequence", ""))
     if tool in ("needle", "water"):
diff --git a/engine/localbench/evidence.py b/engine/localbench/evidence.py
index aaedf0f..5e2b98c 100644
--- a/engine/localbench/evidence.py
+++ b/engine/localbench/evidence.py
@@ -117,8 +117,49 @@ def _results_of(tool: str, parsed) -> list:
     return out
 
 
+NATIVE_LIMITATIONS = {
+    "native.superpose": ["Rigid-body fit only (no flexible or sequence-based alignment); atoms are paired by "
+                         "residue number and atom name, or by file order.",
+                         "Outlier rejection uses a relative cutoff (distance / RMSD), as PyMOL align; PyMOL's fit "
+                         "command truncates the cutoff to an integer, LocalBench does not.",
+                         "Model 1 only; the first alternate location of each atom is used."],
+    "native.conservation": ["AMAS property conservation only (no entropy- or substitution-matrix-based scores).",
+                            "Ambiguous residues follow Jalview 2.11.5.3 behaviour (see method notes); results for "
+                            "columns dominated by B/Z/X are not biologically meaningful."],
+}
+
+
+def from_native_job(job: dict, payload: dict, inputs_text: dict, checks: Optional[list] = None) -> dict:
+    """Evidence for a native (in-process) tool job."""
+    from .native import registry as native
+    tool = native.get(job["tool"])
+    cfg = job.get("config", {})
+    inputs = {name: {"sha256": cfg.get("inputs_sha256", {}).get(name), "bytes": len(text.encode("utf-8"))}
+              for name, text in sorted(inputs_text.items())}
+    release = {"suite": tool.validation.get("golden"), "description": f"oracle: {tool.validation.get('oracle')}",
+               "applies_to": "implementation release, not this run"}
+    if job.get("status") != "done":
+        ver, results = {"status": "not-run", "checks": [], "release_validation": release}, []
+    else:
+        results = tool.evidence_results(payload.get("results") or {})
+        executed = [c for c in (checks or []) if c.get("executed")]
+        status = ("cross-checked" if all(c["agree"] for c in executed) else "disagreement") if executed else "reference-only"
+        ver = {"status": status, "checks": checks or [], "release_validation": release}
+    unknowns = [] if any(c.get("executed") for c in (checks or [])) else \
+        [f"no independent second implementation ran for {job['tool']} in this process"]
+    return make(
+        tool={"id": job["tool"], "version": cfg.get("version", tool.spec.version),
+              "engine": f"LocalBench native ({tool.method})"},
+        inputs=inputs, parameters=cfg.get("params", {}), results=results, warnings=job.get("warnings", []),
+        limitations=NATIVE_LIMITATIONS.get(job["tool"], []), verification=ver, unknowns=unknowns,
+        provenance={"job_id": job["id"], "config_hash": cfg.get("config_hash"), "created": job.get("finished"),
+                    "sources": list(tool.references) + [c["reference"] for c in (checks or []) if c.get("executed")]})
+
+
 def from_job(job: dict, payload: dict, inputs_text: dict, checks: Optional[list] = None) -> dict:
     """Evidence for a finished/failed EMBOSS job. ``checks`` are results of independent second references."""
+    if job.get("backend", "").startswith("python:"):
+        return from_native_job(job, payload, inputs_text, checks)
     tool = job["tool"].split(".", 1)[1]
     cfg = job.get("config", {})
     inputs = {name: {"sha256": cfg.get("inputs_sha256", {}).get(name),
diff --git a/engine/localbench/jobs.py b/engine/localbench/jobs.py
index 5716f4b..1c76ce2 100644
--- a/engine/localbench/jobs.py
+++ b/engine/localbench/jobs.py
@@ -24,8 +24,11 @@ from typing import Optional
 from . import seqio
 from .backends import emboss as emboss_backend
 from .fsutil import ROOT, atomic_write_json, atomic_write_text, now_iso, rel, sha256_bytes
+from .native import registry as native
+from .native.base import ToolError
 from .registry.catalog import Catalog
-from .registry.schema import coerce
+from .registry.schema import INPUT_TYPES, coerce
+from .scheduler import ResourceExhausted, ResourceGate
 from .state import State
 
 JOBS_DIR = ROOT / "applications" / "jobs"
@@ -58,7 +61,7 @@ def normalise_params(spec, params: dict) -> dict:
         raise ValueError(f"unknown parameter(s): {', '.join(sorted(unknown))}")
     out = {}
     for name, p in known.items():
-        if p.type in ("sequence", "output", "graph"):
+        if p.type in INPUT_TYPES + ("output", "graph"):
             continue
         if name in params and params[name] not in (None, ""):
             v = coerce(p, params[name])
@@ -71,18 +74,45 @@ def normalise_params(spec, params: dict) -> dict:
     return dict(sorted(out.items()))
 
 
+INPUT_EXT = {"alignment": "fasta", "sequence": "fasta"}
+
+
+def _input_filename(param_type: str, name: str, text: str) -> str:
+    if param_type == "structure":
+        return f"{name}.cif" if "_atom_site." in text else f"{name}.pdb"
+    return f"{name}.{INPUT_EXT.get(param_type, 'txt')}"
+
+
 class JobManager:
-    def __init__(self, workers: int = 2, state: Optional[State] = None, catalog: Optional[Catalog] = None):
+    def __init__(self, workers: int = 2, state: Optional[State] = None, catalog: Optional[Catalog] = None,
+                 gate: Optional[ResourceGate] = None):
         self.state = state or State()
         self.catalog = catalog or Catalog()
         self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="rea-job")
+        self.gate = gate or ResourceGate(cpu_slots=workers)
         self.procs: dict[str, subprocess.Popen] = {}
         self.cancelled: set[str] = set()
         self.lock = threading.Lock()
 
     # ------------------------------------------------------------------ configuration
+    def _configure_native(self, spec, params: dict, inputs: dict[str, str]) -> dict:
+        tool = native.get(spec.id)
+        norm = {p.name: p.default for p in spec.params if p.type not in INPUT_TYPES + ("output", "graph")}
+        norm.update(normalise_params(spec, params))
+        unknown = set(inputs) - {p.name for p in spec.params if p.type in INPUT_TYPES}
+        if unknown:
+            raise ToolError("invalid_input", f"unknown input(s): {', '.join(sorted(unknown))}")
+        prepared, warnings = tool.prepare(norm, inputs)
+        config = {"tool": spec.id, "version": spec.version, "backend": spec.backend, "params": dict(sorted(norm.items())),
+                  "inputs_sha256": {k: sha256_bytes(v.encode()) for k, v in sorted(prepared.items())}}
+        config["config_hash"] = sha256_bytes(json.dumps(config, sort_keys=True).encode())[:16]
+        files = {p.name: _input_filename(p.type, p.name, prepared[p.name]) for p in spec.params if p.name in prepared}
+        return {"config": config, "inputs": prepared, "warnings": warnings, "input_files": files}
+
     def configure(self, tool_id: str, params: dict, inputs: dict[str, str]) -> dict:
         spec = self.catalog.get(tool_id)
+        if spec.backend.startswith("python:"):
+            return self._configure_native(spec, params, inputs)
         norm = normalise_params(spec, params)
         seq_inputs, warnings, parsed = {}, [], {}
         for p in spec.params:
@@ -143,12 +173,15 @@ class JobManager:
         job_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
         d = JOBS_DIR / job_id
         d.mkdir(parents=True)
-        for name, fasta in prep["inputs"].items():
-            atomic_write_text(d / f"{name}.fasta", fasta)
+        files = prep.get("input_files") or {name: f"{name}.fasta" for name in prep["inputs"]}
+        for name, text in prep["inputs"].items():
+            atomic_write_text(d / files[name], text)
         job = {"id": job_id, "tool": tool_id, "mode": mode, "backend": prep["config"]["backend"],
                "params": prep["config"]["params"], "status": "queued", "created": now_iso(),
                "input_bytes": sum(len(v) for v in prep["inputs"].values()), "out_dir": rel(d),
                "config": prep["config"], "warnings": prep["warnings"]}
+        if "input_files" in prep:
+            job["input_files"] = files
         atomic_write_json(d / "job.json", job)
         self.state.save_job(job)
         self.pool.submit(self._run, job)
@@ -159,6 +192,59 @@ class JobManager:
         spec = self.catalog.get(job["tool"])
         if job["id"] in self.cancelled:
             return self._finish(job, "cancelled")
+        if spec.backend.startswith("python:"):
+            return self._run_native(job, spec, d)
+        mem = float(spec.resources.get("mem_mb", 64))
+        try:
+            self.gate.acquire(mem, cancelled=lambda: job["id"] in self.cancelled)
+        except ResourceExhausted as e:
+            job["error"] = str(e)
+            return self._finish(job, "cancelled" if job["id"] in self.cancelled else "failed")
+        try:
+            self._run_emboss(job, spec, d)
+        finally:
+            self.gate.release(mem)
+
+    def _run_native(self, job: dict, spec, d: pathlib.Path) -> None:
+        """In-process tool run. Cancellation is honoured before start; tools are bounded by input limits."""
+        tool = native.get(spec.id)
+        t0 = time.perf_counter()
+        inputs = {name: (d / fn).read_text(encoding="utf-8") for name, fn in job["input_files"].items()}
+        mem = tool.estimate_mem_mb(inputs)
+        job["estimated_mem_mb"] = round(mem, 1)
+        try:
+            self.gate.acquire(mem, cancelled=lambda: job["id"] in self.cancelled)
+        except ResourceExhausted as e:
+            job["error"] = str(e)
+            job["error_detail"] = {"code": "resource", "message": str(e), "field": None}
+            return self._finish(job, "cancelled" if job["id"] in self.cancelled else "failed")
+        try:
+            if job["id"] in self.cancelled:
+                return self._finish(job, "cancelled")
+            job.update(status="running", started=now_iso())
+            self.state.save_job(job)
+            result = tool.run(job["params"], inputs)
+            extra = tool.files(job["params"], inputs, result) if hasattr(tool, "files") else {}
+            warnings = list(job.get("warnings", [])) + list(result.pop("warnings", []))
+            atomic_write_text(d / "result.json", json.dumps(tool.envelope(job["params"], result, warnings),
+                                                            indent=1, sort_keys=True, ensure_ascii=False) + "\n")
+            for name, text in extra.items():
+                atomic_write_text(d / name, text)
+            job["outputs"] = ["result.json"] + sorted(extra)
+            job["warnings"] = warnings
+            job["runtime_s"] = round(time.perf_counter() - t0, 3)
+            self._finish(job, "done")
+        except ToolError as e:
+            job.update(error=e.message, error_detail=e.to_dict(), runtime_s=round(time.perf_counter() - t0, 3))
+            self._finish(job, "failed")
+        except Exception as e:  # noqa: BLE001
+            job.update(error=f"internal error: {e}", error_detail={"code": "internal", "message": str(e), "field": None},
+                       runtime_s=round(time.perf_counter() - t0, 3))
+            self._finish(job, "failed")
+        finally:
+            self.gate.release(mem)
+
+    def _run_emboss(self, job: dict, spec, d: pathlib.Path) -> None:
         job.update(status="running", started=now_iso())
         self.state.save_job(job)
         t0 = time.perf_counter()
diff --git a/engine/localbench/registry/catalog.py b/engine/localbench/registry/catalog.py
index b4de88f..f31f30a 100644
--- a/engine/localbench/registry/catalog.py
+++ b/engine/localbench/registry/catalog.py
@@ -48,6 +48,9 @@ class Catalog:
         return spec
 
     def get(self, tool_id: str) -> ToolSpec:
+        if tool_id.startswith("native."):
+            from ..native import registry as native
+            return native.get(tool_id).spec
         name = tool_id.split(".", 1)[-1]
         if name not in self.tools:
             raise KeyError(f"unknown tool {tool_id}")
@@ -56,4 +59,10 @@ class Catalog:
         return self._specs[name]
 
     def all(self) -> list[ToolSpec]:
+        """EMBOSS tools (unchanged list used by the current UI and status pages)."""
         return [self.get(t) for t in self.tools]
+
+    def native(self) -> list[ToolSpec]:
+        """Native in-process tools (localbench.native.registry); same ToolSpec schema, backend python:<module>."""
+        from ..native import registry as native
+        return [native.get(t).spec for t in native.ids()]
diff --git a/engine/localbench/registry/schema.py b/engine/localbench/registry/schema.py
index 9794463..02a5926 100644
--- a/engine/localbench/registry/schema.py
+++ b/engine/localbench/registry/schema.py
@@ -8,7 +8,9 @@ from __future__ import annotations
 import dataclasses as dc
 from typing import Any, Optional
 
-PARAM_TYPES = ("sequence", "file", "boolean", "integer", "float", "choice", "string", "output", "graph")
+PARAM_TYPES = ("sequence", "file", "boolean", "integer", "float", "choice", "string", "output", "graph",
+               "structure", "alignment")       # structure/alignment: inputs of native tools (text, not parameters)
+INPUT_TYPES = ("sequence", "structure", "alignment")
 LEVELS = ("parameter", "standard", "additional", "advanced")  # ACD prompting levels; Guided shows the first two
 
 
diff --git a/library/ARCHITECTURE.md b/library/ARCHITECTURE.md
index 42d8afc..9839e84 100644
--- a/library/ARCHITECTURE.md
+++ b/library/ARCHITECTURE.md
@@ -8,7 +8,9 @@ sources/ (archives, pinned)          references/ (built EMBOSS, patches, golden
                                    │
                                    ▼
              Application Engine (localbench.jobs: validate → configure → run → record)
-                 backends: emboss (reference)  ·  python:<module> (future independent impls)
+                 backends: emboss (reference)  ·  python:<module> (native tools: localbench.native.registry —
+                           superpose, conservation; contract in rea/native/base.py; see reports/NATIVE_TOOLS.md)
+                 admission: localbench.scheduler.ResourceGate (CPU slots + memory budget) for every job
                                    │ one HTTP API (applications/web/server.py)
                      ┌─────────────┴──────────────┐
                 Guided mode                  Expert mode        (same request, same config_hash, same exports)
```

---

## GOLDEN SUMMARY: references/golden/native/superpose_pymol.json

Oracle: PyMOL open-source 3.1.0, `_cmd.pyd` sha256 `42ed993ff762f92bd1faa3f67b84bd779ea422ac891f1fa2af52a66cb8626fba`, settings {'fit_kabsch': '0', 'fit_iterations': '1000'}.
Full file (2.2 MB, with every coordinate and PyMOL's moved coordinates) is in the repository; this table lists each case's PyMOL outputs.

| Case | cutoff (PyMOL effective) | cycles | n | PyMOL fit RMSD | PyMOL n_final | rejections (n, cycle) | align RMSD |
|---|---|---|---|---|---|---|---|
| research: exact rigid copy | 2.0 (2.0) | 5 | 50 | 0.000000 | 50 | - |  |
| research: gaussian noise 0.3A | 2.0 (2.0) | 5 | 50 | 0.541137 | 50 | - |  |
| research: noise + 5 outliers (+8A) | 2.0 (2.0) | 5 | 50 | 0.548371 | 45 | (5,1) |  |
| research: cycles=0 | 2.0 (2.0) | 0 | 50 | 4.173775 | 50 | - |  |
| rigid n=3 noise=0.0 | 2.0 (2.0) | 5 | 3 | 0.000000 | 3 | - |  |
| rigid n=3 noise=0.1 | 2.0 (2.0) | 5 | 3 | 0.071177 | 3 | - |  |
| rigid n=3 noise=1.0 | 2.0 (2.0) | 5 | 3 | 0.790011 | 3 | - |  |
| rigid n=10 noise=0.0 | 2.0 (2.0) | 5 | 10 | 0.000000 | 10 | - |  |
| rigid n=10 noise=0.1 | 2.0 (2.0) | 5 | 10 | 0.146028 | 10 | - |  |
| rigid n=10 noise=1.0 | 2.0 (2.0) | 5 | 10 | 1.529736 | 10 | - |  |
| rigid n=50 noise=0.0 | 2.0 (2.0) | 5 | 50 | 0.000000 | 50 | - |  |
| rigid n=50 noise=0.1 | 2.0 (2.0) | 5 | 50 | 0.142884 | 48 | (2,1) |  |
| rigid n=50 noise=1.0 | 2.0 (2.0) | 5 | 50 | 1.463927 | 49 | (1,1) |  |
| rigid n=200 noise=0.0 | 2.0 (2.0) | 5 | 200 | 0.000000 | 200 | - |  |
| rigid n=200 noise=0.1 | 2.0 (2.0) | 5 | 200 | 0.174533 | 199 | (1,1) |  |
| rigid n=200 noise=1.0 | 2.0 (2.0) | 5 | 200 | 1.640724 | 199 | (1,1) |  |
| rigid n=1000 noise=0.0 | 2.0 (2.0) | 5 | 1000 | 0.000000 | 1000 | - |  |
| rigid n=1000 noise=0.1 | 2.0 (2.0) | 5 | 1000 | 0.171969 | 993 | (6,1) (1,2) |  |
| rigid n=1000 noise=1.0 | 2.0 (2.0) | 5 | 1000 | 1.682042 | 987 | (11,1) (2,2) |  |
| outliers k=1 cutoff=1.0 cycles=1 | 1.0 (1.0) | 1 | 100 | 0.341980 | 99 | (1,1) |  |
| outliers k=1 cutoff=1.0 cycles=2 | 1.0 (1.0) | 2 | 100 | 0.228529 | 58 | (1,1) (41,2) |  |
| outliers k=1 cutoff=1.0 cycles=5 | 1.0 (1.0) | 5 | 100 | 0.081776 | 9 | (1,1) (41,2) (27,3) (14,4) (8,5) |  |
| outliers k=1 cutoff=1.0 cycles=10 | 1.0 (1.0) | 10 | 100 | 0.000000 | 1 | (1,1) (41,2) (27,3) (14,4) (8,5) (5,6) (3,7) |  |
| outliers k=1 cutoff=1.5 cycles=1 | 1.5 (1.0) | 1 | 100 | 0.341980 | 99 | (1,1) | 0.341980 |
| outliers k=1 cutoff=1.5 cycles=2 | 1.5 (1.0) | 2 | 100 | 0.228529 | 58 | (1,1) (41,2) | 0.303905 |
| outliers k=1 cutoff=1.5 cycles=5 | 1.5 (1.0) | 5 | 100 | 0.081776 | 9 | (1,1) (41,2) (27,3) (14,4) (8,5) | 0.282753 |
| outliers k=1 cutoff=1.5 cycles=10 | 1.5 (1.0) | 10 | 100 | 0.000000 | 1 | (1,1) (41,2) (27,3) (14,4) (8,5) (5,6) (3,7) | 0.282753 |
| outliers k=1 cutoff=2.0 cycles=1 | 2.0 (2.0) | 1 | 100 | 0.341980 | 99 | (1,1) |  |
| outliers k=1 cutoff=2.0 cycles=2 | 2.0 (2.0) | 2 | 100 | 0.341980 | 99 | (1,1) |  |
| outliers k=1 cutoff=2.0 cycles=5 | 2.0 (2.0) | 5 | 100 | 0.341980 | 99 | (1,1) |  |
| outliers k=1 cutoff=2.0 cycles=10 | 2.0 (2.0) | 10 | 100 | 0.341980 | 99 | (1,1) |  |
| outliers k=1 cutoff=3.0 cycles=1 | 3.0 (3.0) | 1 | 100 | 0.341980 | 99 | (1,1) |  |
| outliers k=1 cutoff=3.0 cycles=2 | 3.0 (3.0) | 2 | 100 | 0.341980 | 99 | (1,1) |  |
| outliers k=1 cutoff=3.0 cycles=5 | 3.0 (3.0) | 5 | 100 | 0.341980 | 99 | (1,1) |  |
| outliers k=1 cutoff=3.0 cycles=10 | 3.0 (3.0) | 10 | 100 | 0.341980 | 99 | (1,1) |  |
| outliers k=5 cutoff=1.0 cycles=1 | 1.0 (1.0) | 1 | 100 | 0.342926 | 95 | (5,1) |  |
| outliers k=5 cutoff=1.0 cycles=2 | 1.0 (1.0) | 2 | 100 | 0.235407 | 54 | (5,1) (41,2) |  |
| outliers k=5 cutoff=1.0 cycles=5 | 1.0 (1.0) | 5 | 100 | 0.094901 | 6 | (5,1) (41,2) (28,3) (10,4) (10,5) |  |
| outliers k=5 cutoff=1.0 cycles=10 | 1.0 (1.0) | 10 | 100 | 0.000000 | 1 | (5,1) (41,2) (28,3) (10,4) (10,5) (1,6) (1,7) (2,8) (1,9) |  |
| outliers k=5 cutoff=1.5 cycles=1 | 1.5 (1.0) | 1 | 100 | 0.342926 | 95 | (5,1) | 0.342926 |
| outliers k=5 cutoff=1.5 cycles=2 | 1.5 (1.0) | 2 | 100 | 0.235407 | 54 | (5,1) (41,2) | 0.315528 |
| outliers k=5 cutoff=1.5 cycles=5 | 1.5 (1.0) | 5 | 100 | 0.094901 | 6 | (5,1) (41,2) (28,3) (10,4) (10,5) | 0.289435 |
| outliers k=5 cutoff=1.5 cycles=10 | 1.5 (1.0) | 10 | 100 | 0.000000 | 1 | (5,1) (41,2) (28,3) (10,4) (10,5) (1,6) (1,7) (2,8) (1,9) | 0.284306 |
| outliers k=5 cutoff=2.0 cycles=1 | 2.0 (2.0) | 1 | 100 | 0.342926 | 95 | (5,1) |  |
| outliers k=5 cutoff=2.0 cycles=2 | 2.0 (2.0) | 2 | 100 | 0.337030 | 94 | (5,1) (1,2) |  |
| outliers k=5 cutoff=2.0 cycles=5 | 2.0 (2.0) | 5 | 100 | 0.337030 | 94 | (5,1) (1,2) |  |
| outliers k=5 cutoff=2.0 cycles=10 | 2.0 (2.0) | 10 | 100 | 0.337030 | 94 | (5,1) (1,2) |  |
| outliers k=5 cutoff=3.0 cycles=1 | 3.0 (3.0) | 1 | 100 | 0.342926 | 95 | (5,1) |  |
| outliers k=5 cutoff=3.0 cycles=2 | 3.0 (3.0) | 2 | 100 | 0.342926 | 95 | (5,1) |  |
| outliers k=5 cutoff=3.0 cycles=5 | 3.0 (3.0) | 5 | 100 | 0.342926 | 95 | (5,1) |  |
| outliers k=5 cutoff=3.0 cycles=10 | 3.0 (3.0) | 10 | 100 | 0.342926 | 95 | (5,1) |  |
| outliers k=20 cutoff=1.0 cycles=1 | 1.0 (1.0) | 1 | 100 | 0.367647 | 80 | (20,1) |  |
| outliers k=20 cutoff=1.0 cycles=2 | 1.0 (1.0) | 2 | 100 | 0.251826 | 47 | (20,1) (33,2) |  |
| outliers k=20 cutoff=1.0 cycles=5 | 1.0 (1.0) | 5 | 100 | 0.104743 | 10 | (20,1) (33,2) (20,3) (10,4) (7,5) |  |
| outliers k=20 cutoff=1.0 cycles=10 | 1.0 (1.0) | 10 | 100 | 0.000000 | 1 | (20,1) (33,2) (20,3) (10,4) (7,5) (3,6) (4,7) (1,8) (1,9) |  |
| outliers k=20 cutoff=1.5 cycles=1 | 1.5 (1.0) | 1 | 100 | 0.367647 | 80 | (20,1) | 0.367647 |
| outliers k=20 cutoff=1.5 cycles=2 | 1.5 (1.0) | 2 | 100 | 0.251826 | 47 | (20,1) (33,2) | 0.344153 |
| outliers k=20 cutoff=1.5 cycles=5 | 1.5 (1.0) | 5 | 100 | 0.104743 | 10 | (20,1) (33,2) (20,3) (10,4) (7,5) | 0.319901 |
| outliers k=20 cutoff=1.5 cycles=10 | 1.5 (1.0) | 10 | 100 | 0.000000 | 1 | (20,1) (33,2) (20,3) (10,4) (7,5) (3,6) (4,7) (1,8) (1,9) | 0.313427 |
| outliers k=20 cutoff=2.0 cycles=1 | 2.0 (2.0) | 1 | 100 | 3.454004 | 87 | (13,1) |  |
| outliers k=20 cutoff=2.0 cycles=2 | 2.0 (2.0) | 2 | 100 | 0.367647 | 80 | (13,1) (7,2) |  |
| outliers k=20 cutoff=2.0 cycles=5 | 2.0 (2.0) | 5 | 100 | 0.367647 | 80 | (13,1) (7,2) |  |
| outliers k=20 cutoff=2.0 cycles=10 | 2.0 (2.0) | 10 | 100 | 0.367647 | 80 | (13,1) (7,2) |  |
| outliers k=20 cutoff=3.0 cycles=1 | 3.0 (3.0) | 1 | 100 | 6.471711 | 100 | - |  |
| outliers k=20 cutoff=3.0 cycles=2 | 3.0 (3.0) | 2 | 100 | 6.471711 | 100 | - |  |
| outliers k=20 cutoff=3.0 cycles=5 | 3.0 (3.0) | 5 | 100 | 6.471711 | 100 | - |  |
| outliers k=20 cutoff=3.0 cycles=10 | 3.0 (3.0) | 10 | 100 | 6.471711 | 100 | - |  |
| outliers k=40 cutoff=1.0 cycles=1 | 1.0 (1.0) | 1 | 100 | 0.338782 | 60 | (40,1) |  |
| outliers k=40 cutoff=1.0 cycles=2 | 1.0 (1.0) | 2 | 100 | 0.254034 | 36 | (40,1) (24,2) |  |
| outliers k=40 cutoff=1.0 cycles=5 | 1.0 (1.0) | 5 | 100 | 0.076409 | 6 | (40,1) (24,2) (18,3) (6,4) (6,5) |  |
| outliers k=40 cutoff=1.0 cycles=10 | 1.0 (1.0) | 10 | 100 | 0.000000 | 1 | (40,1) (24,2) (18,3) (6,4) (6,5) (2,6) (1,7) (1,8) (1,9) |  |
| outliers k=40 cutoff=1.5 cycles=1 | 1.5 (1.0) | 1 | 100 | 0.338782 | 60 | (40,1) | 4.892754 |
| outliers k=40 cutoff=1.5 cycles=2 | 1.5 (1.0) | 2 | 100 | 0.254034 | 36 | (40,1) (24,2) | 0.338782 |
| outliers k=40 cutoff=1.5 cycles=5 | 1.5 (1.0) | 5 | 100 | 0.076409 | 6 | (40,1) (24,2) (18,3) (6,4) (6,5) | 0.310038 |
| outliers k=40 cutoff=1.5 cycles=10 | 1.5 (1.0) | 10 | 100 | 0.000000 | 1 | (40,1) (24,2) (18,3) (6,4) (6,5) (2,6) (1,7) (1,8) (1,9) | 0.310038 |
| outliers k=40 cutoff=2.0 cycles=1 | 2.0 (2.0) | 1 | 100 | 9.124877 | 100 | - |  |
| outliers k=40 cutoff=2.0 cycles=2 | 2.0 (2.0) | 2 | 100 | 9.124877 | 100 | - |  |
| outliers k=40 cutoff=2.0 cycles=5 | 2.0 (2.0) | 5 | 100 | 9.124877 | 100 | - |  |
| outliers k=40 cutoff=2.0 cycles=10 | 2.0 (2.0) | 10 | 100 | 9.124877 | 100 | - |  |
| outliers k=40 cutoff=3.0 cycles=1 | 3.0 (3.0) | 1 | 100 | 9.124877 | 100 | - |  |
| outliers k=40 cutoff=3.0 cycles=2 | 3.0 (3.0) | 2 | 100 | 9.124877 | 100 | - |  |
| outliers k=40 cutoff=3.0 cycles=5 | 3.0 (3.0) | 5 | 100 | 9.124877 | 100 | - |  |
| outliers k=40 cutoff=3.0 cycles=10 | 3.0 (3.0) | 10 | 100 | 9.124877 | 100 | - |  |
| graded outliers cutoff=1.2 cycles=20 | 1.2 (1.0) | 20 | 120 | 0.000000 | 1 | (19,1) (9,2) (35,3) (27,4) (11,5) (9,6) (3,7) (2,8) (2,9) (2,10) | 0.033265 |
| graded outliers cutoff=1.5 cycles=20 | 1.5 (1.0) | 20 | 120 | 0.000000 | 1 | (19,1) (9,2) (35,3) (27,4) (11,5) (9,6) (3,7) (2,8) (2,9) (2,10) | 0.219818 |
| graded outliers cutoff=2.0 cycles=20 | 2.0 (2.0) | 20 | 120 | 0.261703 | 89 | (11,1) (9,2) (6,3) (3,4) (2,5) |  |
| degenerate collinear 20 rot 1.1 | 2.0 (2.0) | 0 | 20 | 0.079858 | 20 | - |  |
| degenerate collinear 20 rot 1.1 cycles=5 | 2.0 (2.0) | 5 | 20 | 0.079858 | 20 | - |  |
| degenerate collinear 20 rot pi | 2.0 (2.0) | 0 | 20 | 0.089248 | 20 | - |  |
| degenerate collinear 20 rot pi cycles=5 | 2.0 (2.0) | 5 | 20 | 0.089248 | 20 | - |  |
| degenerate planar 30 rot 1.1 | 2.0 (2.0) | 0 | 30 | 0.090997 | 30 | - |  |
| degenerate planar 30 rot 1.1 cycles=5 | 2.0 (2.0) | 5 | 30 | 0.090997 | 30 | - |  |
| degenerate planar 30 rot pi | 2.0 (2.0) | 0 | 30 | 0.087778 | 30 | - |  |
| degenerate planar 30 rot pi cycles=5 | 2.0 (2.0) | 5 | 30 | 0.087778 | 30 | - |  |
| degenerate triangle rot 1.1 | 2.0 (2.0) | 0 | 3 | 0.023170 | 3 | - |  |
| degenerate triangle rot 1.1 cycles=5 | 2.0 (2.0) | 5 | 3 | 0.023170 | 3 | - |  |
| degenerate triangle rot pi | 2.0 (2.0) | 0 | 3 | 0.067126 | 3 | - |  |
| degenerate triangle rot pi cycles=5 | 2.0 (2.0) | 5 | 3 | 0.067126 | 3 | - |  |
| degenerate two points rot 1.1 | 2.0 (2.0) | 0 | 2 | 0.050436 | 2 | - |  |
| degenerate two points rot 1.1 cycles=5 | 2.0 (2.0) | 5 | 2 | 0.050436 | 2 | - |  |
| degenerate two points rot pi | 2.0 (2.0) | 0 | 2 | 0.008120 | 2 | - |  |
| degenerate two points rot pi cycles=5 | 2.0 (2.0) | 5 | 2 | 0.008120 | 2 | - |  |
| degenerate single point rot 1.1 | 2.0 (2.0) | 0 | 1 | 0.000000 | 1 | - |  |
| degenerate single point rot 1.1 cycles=5 | 2.0 (2.0) | 5 | 1 | 0.000000 | 1 | - |  |
| degenerate single point rot pi | 2.0 (2.0) | 0 | 1 | 0.000000 | 1 | - |  |
| degenerate single point rot pi cycles=5 | 2.0 (2.0) | 5 | 1 | 0.000000 | 1 | - |  |
| far from origin (+1000A) | 2.0 (2.0) | 5 | 60 | 0.487147 | 60 | - |  |
| tiny structure (0.1A span) | 2.0 (2.0) | 5 | 40 | 0.001906 | 40 | - |  |
| identical coordinates | 2.0 (2.0) | 5 | 30 | 0.000000 | 30 | - |  |
| cutoff 0 (no refinement) | 0.0 (0.0) | 5 | 30 | 0.795413 | 30 | - |  |
| cutoff 0.01 (all rejected) | 0.01 (0.0) | 5 | 25 | 0.856254 | 25 | - | ERR: Error: |
| STRUCTURE helix CA | {'atoms': 'CA'} | | | 1.647294 | 30 | | |
| STRUCTURE helix backbone | {'atoms': 'backbone'} | | | 0.454547 | 97 | | |
| STRUCTURE helix CA cutoff 1.5 cycles 10 | {'atoms': 'CA', 'cutoff': 1.5, 'cycles': 10} | | | 0.000000 | 1 | | |
| STRUCTURE two-chain CA, chain B onto chain A | {'atoms': 'CA', 'mobile_chain': 'B', 'target_chain': 'A', 'match': 'order'} | | | 0.405049 | 20 | | |
