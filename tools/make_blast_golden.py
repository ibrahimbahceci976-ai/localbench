"""Regenerate references/golden/native/blast_recount.json: frozen BLAST+ hits + independent recounts.

Usage: .venv\\Scripts\\python.exe tools\\make_blast_golden.py

What can and cannot be pinned here
----------------------------------
BLAST+ *is* the reference implementation of its own search, so there is no second program in this package
that could be asked "did you find the right hits?" - a seed-based heuristic has no ground truth to compare
against. What a golden suite can pin is everything BLAST prints *about* a hit it reported, and that is what
this file freezes:

  * Frozen: each HSP as BLAST+ 2.x reported it on this machine (coordinates, strand, identity, length,
    mismatches, gap opens, E-value, bit score) together with its aligned strings. A later change in the
    engine's shaping or filtering becomes visible in the diff.
  * Oracle (Biopython, BSD-3-Clause-like licence; no GPL is imported here): ``Bio.Seq.reverse_complement``
    and plain slicing re-derive the subject region of every hit, and the identity / length / mismatch counts
    are recounted column by column by a counter written here, independently of the engine's ``recount``.
  * Not a claim: that BLAST found every real similarity, or that these E-values mean anything outside this
    three-sequence database. E-values scale with database size; bit scores do not.

Running this needs a local NCBI BLAST+ (public domain, not shipped with LocalBench). Every sequence is
synthetic (seeded RNG inside localbench.native.examples_data), so no third-party sequence is redistributed.
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

import Bio                                              # noqa: E402
from Bio.Seq import Seq                                 # noqa: E402

from localbench.backends import blast as backend               # noqa: E402
from localbench.native import blast, examples_data             # noqa: E402

OUT = ROOT / "references" / "golden" / "native" / "blast_recount.json"

CASES = [
    {
        "name": "nucleotide_mixed_queries",
        "note": "exact slice (plus), reverse complement of a slice (minus), 22 nt primer-length query and "
                "an unrelated query whose correct answer is 'no hit'",
        "inputs": lambda: {"query": examples_data.blast_query_fasta(),
                           "subject": examples_data.blast_subject_fasta()},
        "params": {},
    },
    {
        "name": "nucleotide_short_task",
        "note": "the same set forced onto blastn-short: a short query needs the retuned word size",
        "inputs": lambda: {"query": examples_data.blast_query_fasta(),
                           "subject": examples_data.blast_subject_fasta()},
        "params": {"task": "blastn-short"},
    },
    {
        "name": "nucleotide_megablast_misses_short",
        "note": "megablast's 28 nt word cannot seed the 22 nt query: the short query drops out, which is a "
                "property of the method, not a defect",
        "inputs": lambda: {"query": examples_data.blast_query_fasta(),
                           "subject": examples_data.blast_subject_fasta()},
        "params": {"task": "megablast"},
    },
    {
        "name": "nucleotide_plus_strand_only",
        "note": "strand=plus: the reverse-complement query must lose its minus-strand hit",
        "inputs": lambda: {"query": examples_data.blast_query_fasta(),
                           "subject": examples_data.blast_subject_fasta()},
        "params": {"strand": "plus"},
    },
    {
        "name": "nucleotide_coverage_filter",
        "note": "min_coverage=50: the 40 nt partial HSP is filtered out after the search, not during it",
        "inputs": lambda: {"query": examples_data.blast_query_fasta(),
                           "subject": examples_data.blast_subject_fasta()},
        "params": {"min_coverage": 50.0},
    },
    {
        "name": "protein_family_slice",
        "note": "a 70-residue slice of the most mutated family member against the whole family (blastp)",
        "inputs": lambda: {"query": examples_data.blast_protein_query_fasta(),
                           "subject": examples_data.blast_protein_subject_fasta()},
        "params": {"program": "blastp"},
    },
    {
        "name": "protein_strict_identity",
        "note": "min_identity=90: only the query's own source sequence survives the filter",
        "inputs": lambda: {"query": examples_data.blast_protein_query_fasta(),
                           "subject": examples_data.blast_protein_subject_fasta()},
        "params": {"program": "blastp", "min_identity": 90.0},
    },
    {
        "name": "protein_one_target",
        "note": "max_targets=1: the target list is truncated and the run says so",
        "inputs": lambda: {"query": examples_data.blast_protein_query_fasta(),
                           "subject": examples_data.blast_protein_subject_fasta()},
        "params": {"program": "blastp", "max_targets": 1},
    },
]


def _records(fasta: str, field: str) -> dict:
    limits = {"query": (blast.MAX_QUERIES, blast.MAX_QUERY_LENGTH, blast.MAX_QUERY_TOTAL),
              "subject": (blast.MAX_SUBJECTS, blast.MAX_SUBJECT_LENGTH, blast.MAX_SUBJECT_TOTAL)}[field]
    return {r["label"]: r["sequence"] for r in blast.parse_fasta(fasta, field, *limits)}


def _oracle_hit(hit: dict, query: dict, subject: dict) -> dict:
    """Re-derive one HSP with Biopython and a counter written here, not with the engine's helpers."""
    q_aln, s_aln = str(hit["query_aligned"]), str(hit["subject_aligned"])
    matches = mismatches = gaps = 0
    for a, b in zip(q_aln, s_aln):
        if a == "-" or b == "-":
            gaps += 1
        elif a == b:
            matches += 1
        else:
            mismatches += 1
    columns = len(q_aln)
    q_seq, s_seq = query.get(hit["query"], ""), subject.get(hit["subject"], "")
    lo, hi = sorted((hit["s_start"], hit["s_end"]))
    want_s = s_seq[lo - 1:hi]
    if hit["strand"] == "minus":
        want_s = str(Seq(want_s).reverse_complement())
    return {
        "columns": columns,
        "matches": matches,
        "mismatches": mismatches,
        "gap_columns": gaps,
        "identity_percent": round(matches * 100.0 / columns, 3) if columns else 0.0,
        "query_letters_match_input": q_aln.replace("-", "") == q_seq[hit["q_start"] - 1:hit["q_end"]],
        "subject_letters_match_input": s_aln.replace("-", "") == want_s,
    }


def main() -> None:
    if not backend.available("blastn") or not backend.available("makeblastdb"):
        print("NCBI BLAST+ not found: install it and set REA_BLAST_PREFIX, or put it in "
              "references/ncbi-blast/bin. Nothing was written.")
        raise SystemExit(2)

    built, disagreements = [], []
    for case in CASES:
        inputs = case["inputs"]()
        res = blast.TOOL.run(case["params"], inputs)
        query = _records(inputs["query"], "query")
        subject = _records(inputs["subject"], "subject")
        hits, bad = [], []
        for h in res["hits"]:
            orc = _oracle_hit(h, query, subject)
            agree = (abs(float(h["identity"]) - orc["identity_percent"]) <= 0.1
                     and int(h["length"]) == orc["columns"]
                     and int(h["mismatches"]) == orc["mismatches"]
                     and orc["query_letters_match_input"] and orc["subject_letters_match_input"])
            if not agree:
                bad.append(h["id"])
            hits.append({
                "id": h["id"], "query": h["query"], "subject": h["subject"],
                "identity": h["identity"], "length": h["length"], "mismatches": h["mismatches"],
                "gap_opens": h["gap_opens"], "q_start": h["q_start"], "q_end": h["q_end"],
                "s_start": h["s_start"], "s_end": h["s_end"], "strand": h["strand"],
                "query_coverage": h["query_coverage"], "subject_coverage": h["subject_coverage"],
                "bitscore": h["bitscore"], "verified": h["verified"],
                "query_aligned": h["query_aligned"], "subject_aligned": h["subject_aligned"],
                "engine_recount": h["recount"], "oracle": orc, "agree": agree,
                # E-values depend on the BLAST+ version's statistics: kept for the record, not compared
                "evalue": h["evalue"],
            })
        if bad:
            disagreements.append({"case": case["name"], "hits": bad})
        built.append({
            "name": case["name"], "note": case["note"], "params": case["params"],
            "program": res["program"], "task": res["task"], "db_type": res["db_type"],
            "n_queries": res["n_queries"], "n_subjects": res["n_subjects"],
            "n_hits": res["n_hits"], "n_verified_hits": res["n_verified_hits"],
            "dropped_by_filter": res["dropped_by_filter"],
            "queries_without_hit": res["queries_without_hit"],
            "risks": [r["type"] for r in res["risks"]],
            "command": res["command"], "makeblastdb_command": res["makeblastdb_command"],
            "queries": res["queries"], "hits": hits,
        })

    doc = {
        "schema": "localbench.blast-golden",
        "schema_version": 1,
        "blast_version": backend.version("blastn"),
        "oracle": {"name": "Biopython", "version": Bio.__version__,
                   "call": "Bio.Seq.reverse_complement + slicing of the input records, plus an independent "
                           "column counter written in tools/make_blast_golden.py",
                   "licence": "Biopython License Agreement (BSD-3-Clause compatible)"},
        "tolerances": {"identity_percent": "0.1 percentage points",
                       "alignment_length_and_mismatches": "exact",
                       "hit_letters": "exact (residue by residue, reverse complement for minus strand)",
                       "evalue_and_bitscore": "not compared: BLAST+ statistics, frozen for the record",
                       "which_hits_are_found": "not compared: BLAST+ is its own reference implementation"},
        "note": ("Every sequence here is synthetic. The oracle pins what BLAST reported about each hit, "
                 "never which hits it found: BLAST is a heuristic search and an empty result is not "
                 "evidence that no similarity exists. E-values hold only for this small local database."),
        "generated_by": "tools/make_blast_golden.py",
        "summary": {"cases": len(built), "disagreements": disagreements,
                    "engine_version": blast.TOOL.spec.version,
                    "hits": sum(len(c["hits"]) for c in built)},
        "cases": built,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(built)} cases, {doc['summary']['hits']} hits, "
          f"{len(disagreements)} disagreement(s)")
    for d in disagreements:
        print("  DISAGREEMENT", d)


if __name__ == "__main__":
    main()
