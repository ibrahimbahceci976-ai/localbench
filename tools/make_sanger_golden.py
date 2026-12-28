"""Regenerate references/golden/native/sanger_biopython.json: frozen Sanger cases + Biopython oracles.

Usage: .venv\\Scripts\\python.exe tools\\make_sanger_golden.py

Three oracles per case, all from Biopython (BSD-like; no GPL is imported here):

  * ``Bio.SeqIO`` ``abi`` — an independent ABIF parser. Its base calls and per-base Phred values must equal
    what ``localbench.abif`` reads from the same bytes, exactly.
  * ``Bio.SeqIO`` ``abi-trim`` — Biopython's own Mott trim. It is expected to return *this* engine's window
    minus its final base (``Bio/SeqIO/AbiIO.py`` starts its cumulative score at zero and then slices up to,
    not including, the argmax), so the frozen file records both lengths and the expected 1-base difference.
    If that relationship ever changes, the suite says so instead of quietly following the other side.
  * ``Bio.Align.PairwiseAligner`` — the same affine gap model with free query end gaps (the glocal case the
    tool uses, because a short read sits inside a longer reference). Scores are integers and must match
    exactly.

The reference sequences are synthetic (seeded RNG) or built here by editing the read itself, so a planted
substitution / insertion / deletion has a known answer. Two real instrument traces are used as *input bytes*
only: tests/data/abi/3730.ab1 and 310.ab1 come from the Biopython test suite (Biopython licence, see
tests/data/abi/SOURCE.txt). They are not redistributed in this file - only their SHA-256 and the numbers
derived from them are frozen - and the demo trace the UI ships is written by localbench.native.examples_data, so a
machine without the test data can still check the synthetic cases.

What this file is not: it is not a claim that the instrument's base calls are correct. Both sides read the
same calls. The comparison pins the *reader*, the *trim* and the *alignment*, which is what this tool
computes.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from Bio import SeqIO                                # noqa: E402
from Bio import __version__ as BIO_VERSION           # noqa: E402
from Bio.Align import PairwiseAligner                # noqa: E402
from Bio.Seq import Seq                              # noqa: E402

from localbench import abif                                 # noqa: E402
from localbench.native import examples_data, sanger         # noqa: E402

REAL = ROOT / "tests" / "data" / "abi"
COMPLEMENT = {"A": "T", "T": "A", "C": "G", "G": "C"}


def bio_read(data: bytes):
    rec = SeqIO.read(io.BytesIO(data), "abi")
    trimmed = SeqIO.read(io.BytesIO(data), "abi-trim")
    return (str(rec.seq).upper(), list(rec.letter_annotations["phred_quality"]), str(trimmed.seq).upper())


def bio_score(reference: str, read: str, cond: dict) -> float:
    a = PairwiseAligner()
    a.mode = "global"
    a.match_score = float(cond["match"])
    a.mismatch_score = float(cond["mismatch"])
    a.open_gap_score = float(cond["gap_open"])
    a.extend_gap_score = float(cond["gap_extend"])
    a.query_end_gap_score = 0.0          # the short read is anchored end to end; the reference ends are free
    return float(a.score(reference, read))


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def case(name: str, note: str, data: bytes, reference_fasta: str, params: dict) -> dict:
    """Run the tool, run the oracles on the same bytes, and freeze both sides."""
    trace_b64 = "data:chemical/seq-na-abi;base64," + base64.b64encode(data).decode("ascii")
    inputs = {"trace": trace_b64}
    if reference_fasta:
        inputs["reference"] = reference_fasta
    result = sanger.TOOL.run(params, inputs)

    calls, quals, bio_trim = bio_read(data)
    own = abif.read_trace(data)
    trim, read, aln = result["trim"], result["read"], result["alignment"]
    start, end = trim["start"], trim["end"]
    window = calls[max(0, start - 1):end]
    expect_read = str(Seq(window).reverse_complement()).upper() if read["reverse_complemented"] else window
    qwin = quals[max(0, start - 1):end]
    same_trim_rule = abs(trim["cutoff"] - 0.05) < 1e-12 and trim["min_length_nt"] == 20

    item = {
        "name": name,
        "note": note,
        "trace_sha256": hashlib.sha256(data).hexdigest(),
        "trace_bytes": len(data),
        "params": params,
        "reference_fasta": reference_fasta or None,
        "oracle": {
            "biopython_calls_sha256": digest(calls),
            "biopython_calls_nt": len(calls),
            "biopython_quality_sum": sum(quals),
            "biopython_quality_nt": len(quals),
            "biopython_abi_trim_nt": len(bio_trim),
            "biopython_abi_trim_sha256": digest(bio_trim),
            "biopython_window_mean_qv": round(sum(qwin) / len(qwin), 2) if qwin else None,
        },
        "engine": {
            "calls_sha256": digest(own["sequence"]),
            "calls_nt": len(own["sequence"]),
            "quality_sum": sum(own["qualities"]),
            "points": own["points"],
            "trim_start": start, "trim_end": end, "trim_nt": trim["length_nt"],
            "trim_mean_qv": trim["mean_qv"],
            "read_sha256": digest(read["sequence"]) if read["sequence"] else None,
            "read_nt": read["length_nt"],
            "orientation": read["orientation"],
            "reverse_complemented": read["reverse_complemented"],
            "mean_qv": result["quality"]["mean_qv"],
            "q20_percent": result["quality"]["q20_percent"],
            "mixed_bases": [[m["read_position"], m["base"], round(m["secondary_ratio"], 4)]
                            for m in result["mixed_bases"]],
            "file_warnings": result["file_warnings"],
            "verification": result["verification"],
        },
        "agreement": {
            "calls_equal": own["sequence"] == calls,
            "qualities_equal": own["qualities"] == quals,
            "read_equals_biopython_window": read["sequence"] == expect_read,
            # Biopython's abi-trim hard-codes cutoff 0.05 / 20 nt, so the comparison only means something when
            # this case uses the same rule; otherwise the two windows differ by definition.
            "abi_trim_is_our_window_minus_last_base":
                ((bio_trim == window[:-1]) if window else bio_trim == "") if same_trim_rule else None,
            "abi_trim_length_difference": (len(window) - len(bio_trim)) if window and same_trim_rule else None,
        },
    }
    if aln:
        ref_seq = "".join(ln.strip() for ln in reference_fasta.splitlines() if not ln.startswith(">"))
        ref_score = bio_score(ref_seq.upper(), read["sequence"], result["conditions"])
        item["engine"].update(alignment_score=aln["score"], identity_percent=aln["identity_percent"],
                              cigar=aln["cigar"], ties=aln["ties"], columns=aln["columns"],
                              matches=aln["matches"], mismatches=aln["mismatches"], gaps=aln["gaps"],
                              reference_start=result["reference"]["aligned_start"],
                              reference_end=result["reference"]["aligned_end"],
                              variants=[[v["label"], v["type"], v["quality"], v["confident"]]
                                        for v in result["variants"]])
        item["oracle"]["biopython_alignment_score"] = ref_score
        item["agreement"]["alignment_score_equal"] = abs(ref_score - aln["score"]) <= 1e-9
    else:
        item["engine"]["alignment_score"] = None
        item["engine"]["variants"] = []
    return item


def real_trace(name: str) -> bytes | None:
    p = REAL / name
    return p.read_bytes() if p.exists() else None


def main() -> None:
    cases = []
    defaults = {"orientation": "auto", "trim_cutoff": 0.05, "trim_min_len": 20, "min_variant_qv": 20,
                "secondary_peak_ratio": 0.25}

    demo = examples_data.sanger_demo_trace()
    cases.append(case("demo_reference",
                      "the trace and reference the UI ships as its example: 462 synthetic calls, one planted "
                      "substitution inside the trimmed window, decayed ends the Mott trim must remove",
                      demo, examples_data.sanger_reference_fasta(), dict(defaults)))
    cases.append(case("demo_no_reference",
                      "the same synthetic trace with no reference: quality and trim report only, no "
                      "difference search",
                      demo, "", dict(defaults)))
    cases.append(case("demo_strict_trim",
                      "the same trace at a stricter Mott cutoff (0.01): a shorter, cleaner window",
                      demo, examples_data.sanger_reference_fasta(), dict(defaults, trim_cutoff=0.01)))

    raw = real_trace("3730.ab1")
    if raw is None:
        print("note: tests/data/abi/3730.ab1 missing, real-instrument cases skipped")
    else:
        calls, _q, _t = bio_read(raw)
        core = calls[14:1090]                       # the quality window of this trace, as both sides find it
        flank5, flank3 = "ACGT" * 15, "TTGACC" * 10
        snv = core[:260] + COMPLEMENT[core[260]] + core[261:]
        cases.append(case("real_3730_substitution",
                          "real ABI 3730xl trace against a synthetic reference built from its own window with "
                          "one base swapped: exactly one high-quality substitution must be reported",
                          raw, f">ref_snv\n{flank5 + snv + flank3}\n", dict(defaults)))
        cases.append(case("real_3730_reverse",
                          "the same reference, reverse complemented: the tool must detect the orientation and "
                          "turn the read around, reporting the same single difference",
                          raw, f">ref_snv_rc\n{str(Seq(flank5 + snv + flank3).reverse_complement())}\n",
                          dict(defaults)))
        cases.append(case("real_3730_insertion_in_read",
                          "reference is missing three bases the read has: one 3 nt insertion",
                          raw, f">ref_del3\n{flank5 + core[:300] + core[303:] + flank3}\n", dict(defaults)))
        cases.append(case("real_3730_deletion_in_read",
                          "reference carries four bases the read does not: one 4 nt deletion",
                          raw, f">ref_ins4\n{flank5 + core[:300] + 'GGGG' + core[300:] + flank3}\n",
                          dict(defaults)))
        cases.append(case("real_3730_no_reference",
                          "the real trace with no reference: the quality report alone",
                          raw, "", dict(defaults)))

    bad = real_trace("310.ab1")
    if bad is None:
        print("note: tests/data/abi/310.ab1 missing, unusable-trace case skipped")
    else:
        cases.append(case("real_310_unusable",
                          "real ABI 310 trace whose qualities are all zero: both sides must reject the whole "
                          "read, and the tool must say the run has to be repeated, not return an empty answer",
                          bad, "", dict(defaults)))

    disagreements = [f"{c['name']}.{k}" for c in cases for k, v in c["agreement"].items()
                     if isinstance(v, bool) and not v]
    unverified = [f"{c['name']}.{k}" for c in cases for k, v in c["engine"]["verification"].items() if not v]
    doc = {
        "schema": "localbench.sanger-golden", "schema_version": "1.0.0",
        "oracle": (f"Biopython {BIO_VERSION}: Bio.SeqIO 'abi' (base calls and Phred values), Bio.SeqIO "
                   "'abi-trim' (Mott trim) and Bio.Align.PairwiseAligner (same affine gap model, free query "
                   "end gaps)"),
        "tolerances": {"base_calls": "exact", "qualities": "exact", "alignment_score": "exact (integers)",
                       "window_mean_qv": "0.01 Q",
                       "abi_trim": "Biopython returns our window minus its last base (difference exactly 1)"},
        "note": "Real instrument files are inputs only and are not copied into this file; see "
                "tests/data/abi/SOURCE.txt for their provenance. The synthetic cases are reproducible without "
                "them. Neither side re-calls bases: the instrument's calls and qualities are read as given, "
                "which is the stated limit of this comparison.",
        "generated_by": "tools/make_sanger_golden.py",
        "summary": {
            "cases": len(cases),
            "with_reference": sum(1 for c in cases if c["reference_fasta"]),
            "variants_total": sum(len(c["engine"]["variants"]) for c in cases),
            "disagreements": disagreements,
            "unverified_invariants": unverified,
        },
        "cases": cases,
    }
    out = ROOT / "references" / "golden" / "native" / "sanger_biopython.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out} ({len(cases)} cases, {doc['summary']['variants_total']} differences; "
          f"disagreements: {disagreements or 'none'}; unverified: {unverified or 'none'})")


if __name__ == "__main__":
    main()
