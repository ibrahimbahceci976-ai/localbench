"""Open reading frames and translation (independent implementation, standard library only).

Method
------
The input DNA is scanned in all six reading frames: three on the forward strand and three on the reverse
complement. A frame is read in non-overlapping triplets starting at offset 0, 1 or 2 (labelled +1/+2/+3 and
-1/-2/-3). Every start codon opens an open reading frame that runs to the first in-frame stop codon; when a
frame carries several starts before the same stop, each start-to-stop span is reported, so a shorter ORF
nested inside a longer one in the same frame is not lost. Spans that run to the end of the molecule without a
stop codon are not reported (a partial ORF has no defined 3' end).

* Coordinates are 1-based and inclusive on the input sequence; on the reverse strand ``start <= end`` still
  holds and the frame label carries the minus sign.
* The first codon is always translated as M (initiator methionine), including the alternative bacterial
  starts GTG and TTG (table 11). Internal codons use the standard genetic code; table 11 differs from table 1
  only in the allowed start codons, never in an internal codon.
* Start sets are a documented subset of the NCBI tables: table 1 -> ATG; table 11 -> ATG, GTG, TTG.
* A codon containing an ambiguous base (anything outside A/C/G/T) has no defined amino acid and is translated
  as X; it can never be read as a start or a stop. The result carries a warning with the count of such codons.
* The molecule is treated as linear. An ORF that would cross the origin of a circular plasmid is NOT found;
  the result and the interface say so.

The genetic code is textbook catalogue data (NCBI Translation Table 1 and 11; Crick et al. 1961 and later
assignments). Validation: every reported protein is re-translated from its nucleotide span by Biopython
1.85 (Bio.Seq.Seq.translate) in tests/test_native_orf.py; Biopython is a test-time oracle and the runtime
cross-check, never imported here.
"""
from __future__ import annotations

from ..registry.schema import Param, ToolSpec
from .base import NativeTool, ToolError
from .restriction import parse_sequence, revcomp

# Standard genetic code (NCBI table 1). Stops are TAA, TAG, TGA.
CODON_TABLE = {
    "TTT": "F", "TTC": "F", "TTA": "L", "TTG": "L", "TCT": "S", "TCC": "S", "TCA": "S", "TCG": "S",
    "TAT": "Y", "TAC": "Y", "TAA": "*", "TAG": "*", "TGT": "C", "TGC": "C", "TGA": "*", "TGG": "W",
    "CTT": "L", "CTC": "L", "CTA": "L", "CTG": "L", "CCT": "P", "CCC": "P", "CCA": "P", "CCG": "P",
    "CAT": "H", "CAC": "H", "CAA": "Q", "CAG": "Q", "CGT": "R", "CGC": "R", "CGA": "R", "CGG": "R",
    "ATT": "I", "ATC": "I", "ATA": "I", "ATG": "M", "ACT": "T", "ACC": "T", "ACA": "T", "ACG": "T",
    "AAT": "N", "AAC": "N", "AAA": "K", "AAG": "K", "AGT": "S", "AGC": "S", "AGA": "R", "AGG": "R",
    "GTT": "V", "GTC": "V", "GTA": "V", "GTG": "V", "GCT": "A", "GCC": "A", "GCA": "A", "GCG": "A",
    "GAT": "D", "GAC": "D", "GAA": "E", "GAG": "E", "GGT": "G", "GGC": "G", "GGA": "G", "GGG": "G",
}
STOPS = frozenset(k for k, v in CODON_TABLE.items() if v == "*")
GENETIC_CODES = {
    "1": {"label": "Standard (start ATG)", "starts": frozenset(["ATG"]), "table": 1},
    "11": {"label": "Bacterial (starts ATG, GTG, TTG)", "starts": frozenset(["ATG", "GTG", "TTG"]), "table": 11},
}
MAX_SEQUENCE = 2_000_000
MIN_AA_LIMIT = 1
MAX_AA_LIMIT = 200_000


def translate(seq: str) -> str:
    """Translate a DNA string in triplets; incomplete trailing bases are ignored; ambiguous codons -> X."""
    out = []
    for i in range(0, len(seq) - 2, 3):
        out.append(CODON_TABLE.get(seq[i:i + 3], "X"))
    return "".join(out)


def _scan_frame(text: str, offset: int, starts: frozenset, min_aa: int) -> list[dict]:
    """All start-to-next-stop spans in one frame of `text` (as codon indices on `text`)."""
    open_starts: list[int] = []
    found: list[dict] = []
    n_codons = (len(text) - offset) // 3
    for j in range(n_codons):
        i = offset + 3 * j
        codon = text[i:i + 3]
        if codon in STOPS:
            for a in open_starts:
                if j - a >= min_aa:                      # includes the initiator M, excludes the stop
                    nt = i + 3 - (offset + 3 * a)
                    found.append({"a": a, "b": j, "offset": offset, "start_codon": text[offset + 3 * a: offset + 3 * a + 3],
                                  "stop_codon": codon, "length_nt": nt, "length_aa": j - a})
            open_starts = []
        elif codon in starts:
            open_starts.append(j)
    return found


def find_orfs(seq: str, min_aa: int = 30, genetic_code: str = "1") -> dict:
    """Find ORFs on both strands. Returns the result dict (without input name)."""
    if genetic_code not in GENETIC_CODES:
        raise ToolError("invalid_parameter", f"unknown genetic code '{genetic_code}'; use 1 or 11", "genetic_code")
    if not isinstance(min_aa, int) or isinstance(min_aa, bool):
        raise ToolError("invalid_parameter", "min_aa must be an integer", "min_aa")
    if not (MIN_AA_LIMIT <= min_aa <= MAX_AA_LIMIT):
        raise ToolError("invalid_parameter", f"min_aa must be between {MIN_AA_LIMIT} and {MAX_AA_LIMIT}", "min_aa")
    code = GENETIC_CODES[genetic_code]
    n = len(seq)
    rc = revcomp(seq)
    orfs: list[dict] = []
    for offset in (0, 1, 2):
        for hit in _scan_frame(seq, offset, code["starts"], min_aa):
            nt_start = offset + 3 * hit["a"] + 1                       # 1-based inclusive
            nt_end = offset + 3 * hit["b"] + 3
            span = seq[offset + 3 * hit["a"]: offset + 3 * hit["b"]]
            protein = "M" + translate(span[3:])
            orfs.append({"frame": f"+{offset + 1}", "strand": 1, "start": nt_start, "end": nt_end,
                         "length_nt": hit["length_nt"], "length_aa": hit["length_aa"],
                         "start_codon": hit["start_codon"], "stop_codon": hit["stop_codon"], "protein": protein})
        for hit in _scan_frame(rc, offset, code["starts"], min_aa):
            # codon j on the reverse complement covers genomic bases n-(offset+3j+3)+1 .. n-(offset+3j)
            nt_start = n - (hit["offset"] + 3 * hit["b"] + 3) + 1
            nt_end = n - (hit["offset"] + 3 * hit["a"])
            span = rc[hit["offset"] + 3 * hit["a"]: hit["offset"] + 3 * hit["b"]]
            protein = "M" + translate(span[3:])
            orfs.append({"frame": f"-{offset + 1}", "strand": -1, "start": nt_start, "end": nt_end,
                         "length_nt": hit["length_nt"], "length_aa": hit["length_aa"],
                         "start_codon": hit["start_codon"], "stop_codon": hit["stop_codon"], "protein": protein})
    # longest first, then genomic position: deterministic and immediately useful in a table
    orfs.sort(key=lambda o: (-o["length_aa"], o["start"], o["strand"]))
    for i, o in enumerate(orfs, 1):
        o["id"] = f"orf{i}"
    ambiguous = sum(1 for c in seq if c not in "ACGT")
    partial = 0
    for offset in (0, 1, 2):
        for text in (seq, rc):
            # count frames that have an open start but never reach a stop (partial ORFs, not reported)
            j = 0
            opened = False
            while offset + 3 * j + 3 <= len(text):
                codon = text[offset + 3 * j: offset + 3 * j + 3]
                if codon in STOPS:
                    opened = False
                elif codon in code["starts"]:
                    opened = True
                j += 1
            if opened:
                partial += 1
    warnings: list[str] = []
    if ambiguous:
        warnings.append(f"{ambiguous} ambiguous base(s) in the input read as X; an ambiguous codon can hide a "
                        "start or a stop, so ORFs touching one are uncertain")
    if partial:
        warnings.append(f"{partial} reading frame(s) end with an open start and no stop codon; those partial "
                        "ORFs are not listed")
    if not orfs:
        warnings.append(f"no complete ORF of at least {min_aa} aa was found with genetic code {genetic_code}; "
                        f"try a lower minimum (e.g. {max(MIN_AA_LIMIT, min_aa // 3)})")
    longest = None
    if orfs:
        o = orfs[0]
        longest = {k: o[k] for k in ("id", "frame", "start", "end", "length_nt", "length_aa", "start_codon",
                                     "stop_codon")}
    return {"length": n, "genetic_code": genetic_code, "code_table": code["table"],
            "start_codons": sorted(code["starts"]), "min_aa": min_aa, "circular": False,
            "search": "all six reading frames (three forward, three reverse complement)",
            "n_orfs": len(orfs), "orfs": orfs, "longest": longest, "partial_frames": partial,
            "warnings": warnings}


class OrfTool(NativeTool):
    method = ("Six-frame ORF finder and translation with explicit NCBI table 1 / table 11 codons "
              "(independent implementation, standard library only)")
    references = [
        "NCBI Genetic Codes: Translation Table 1 (Standard) and Table 11 (Bacterial, Archaeal and Plant "
        "Plastid). Start sets used here are a documented subset: ATG for table 1; ATG, GTG, TTG for table 11.",
        "Crick FHC, Barnett L, Brenner S, Watts-Tobin RJ (1961) General nature of the genetic code for "
        "proteins. Nature 192:1227-1232.",
        "Biopython 1.85 Bio.Seq.Seq.translate: test-time and runtime cross-check; no code included.",
    ]
    validation = {"oracle": "Biopython 1.85 Seq.translate on every reported ORF (tests/test_native_orf.py and "
                            "the runtime cross-check)",
                  "golden": "references/golden/native/orf_biopython.json", "test": "tests/test_native_orf.py"}
    spec = ToolSpec(
        id="native.orf", name="orf", version="1.0.0", suite="LocalBench native",
        purpose="Find open reading frames on both strands and translate them to protein",
        backend="python:localbench.native.orf",
        params=[
            Param("sequence", "sequence", label="DNA sequence (FASTA or plain)", required=True,
                  level="parameter", seq_type="nucleotide", formats=["fasta"]),
            Param("min_aa", "integer", label="Minimum protein length (aa)", default=30, minimum=MIN_AA_LIMIT,
                  maximum=MAX_AA_LIMIT, level="standard",
                  help="Only complete start-to-stop ORFs of at least this many amino acids are listed"),
            Param("genetic_code", "choice", label="Genetic code", default="1", level="standard",
                  choices=[["1", "Standard (start ATG)"], ["11", "Bacterial (starts ATG, GTG, TTG)"]]),
        ],
        outputs=[{"name": "result.json", "format": "json", "description": "ORFs with coordinates, frame and protein"}],
        resources={"timeout_s": 60, "max_input_mb": 10, "cpu": "low"},
        groups=["nucleotide"],
        status={"coordinates": "validated against Biopython 1.85 translate on every ORF",
                "scope": "linear molecule only; ORFs crossing the origin of a circular plasmid are not found"},
    )

    def prepare(self, params: dict, inputs: dict) -> tuple[dict, list]:
        text = inputs.get("sequence")
        if not isinstance(text, str) or not text.strip():
            raise ToolError("invalid_input", "input 'sequence' (DNA) is required", "sequence")
        name, seq, warnings = parse_sequence(text)
        return {"sequence": f">{name}\n{seq}\n"}, warnings

    def run(self, params: dict, inputs: dict) -> dict:
        name, seq, warnings = parse_sequence(inputs["sequence"])
        raw = params.get("min_aa", 30)
        if isinstance(raw, bool) or (isinstance(raw, float) and raw != int(raw)):
            raise ToolError("invalid_parameter", "min_aa must be an integer", "min_aa")
        try:
            min_aa = int(raw)
        except (TypeError, ValueError):
            raise ToolError("invalid_parameter", "min_aa must be an integer", "min_aa") from None
        code = str(params.get("genetic_code", "1"))
        res = find_orfs(seq, min_aa, code)
        res["name"] = name
        res["warnings"] = warnings + res["warnings"]
        return res

    def evidence_results(self, result: dict) -> list:
        subject = f"{result['name']} ({result['length']} bp, genetic code {result['genetic_code']})"
        lg = result.get("longest") or {}
        return [{"name": "orf_count", "value": result["n_orfs"], "unit": "ORFs", "subject": subject},
                {"name": "longest_aa", "value": lg.get("length_aa", 0), "unit": "aa", "subject": subject},
                {"name": "longest_location", "value": (f"{lg.get('frame')}:{lg.get('start')}-{lg.get('end')}"
                                                       if lg else "none"), "unit": None, "subject": subject}]

    def table(self, result: dict) -> tuple[list, list]:
        head = ["orf", "frame", "start", "end", "length_nt", "length_aa", "start_codon", "stop_codon", "protein"]
        rows = [[o["id"], o["frame"], o["start"], o["end"], o["length_nt"], o["length_aa"], o["start_codon"],
                 o["stop_codon"], o["protein"]] for o in result["orfs"]]
        return head, rows

    def estimate_mem_mb(self, inputs: dict) -> float:
        return 24.0 + len(inputs.get("sequence", "")) * 4 / 2**20


TOOL = OrfTool()
