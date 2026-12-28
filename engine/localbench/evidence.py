"""Versioned evidence record for every analysis (P1). Standard library only.

Design notes
------------
The record separates *what was computed* (``results``) from *how much it can be trusted* (``verification``),
borrowing the evidence discipline of REA (Reverse Engineer Anything, MIT, github.com/morluto/rea):
every conclusion carries its authority, limitations and unknowns, and an independent check only counts when it
was actually executed. No REA code is copied; only the idea of these fields.

Verification states (never upgraded without an executed check):

* ``cross-checked``   – an independent second implementation ran on the same input *in this process* and agreed
                        within the stated tolerance;
* ``disagreement``    – the second implementation ran and did not agree;
* ``reference-only``  – the reference engine ran; no independent check ran for this result;
* ``not-run``         – nothing was executed (e.g. a failed job).

Release-time golden tests are recorded as context (``verification.release_validation``) and never change the
status of an individual run.
"""
from __future__ import annotations

import hashlib
import json
from typing import Optional

SCHEMA = "localbench.evidence"
SCHEMA_VERSION = "1.0.0"
STATUSES = ("cross-checked", "disagreement", "reference-only", "not-run")
REQUIRED = ("schema", "schema_version", "evidence_id", "tool", "input", "parameters", "results", "warnings",
            "limitations", "verification", "provenance")


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def make(tool: dict, inputs: dict, parameters: dict, results: list, *, warnings=(), limitations=(),
         verification: Optional[dict] = None, provenance: Optional[dict] = None, unknowns=()) -> dict:
    """Build a record; ``evidence_id`` is the sha256 of the scientific content (not of timestamps)."""
    ver = verification or {"status": "not-run", "checks": []}
    if ver["status"] not in STATUSES:
        raise ValueError(f"unknown verification status {ver['status']!r}")
    rec = {"schema": SCHEMA, "schema_version": SCHEMA_VERSION, "tool": tool, "input": inputs,
           "parameters": parameters, "results": results, "warnings": list(warnings),
           "limitations": list(limitations), "unknowns": list(unknowns), "verification": ver,
           "provenance": provenance or {}}
    core = {k: rec[k] for k in ("tool", "input", "parameters", "results", "verification")}
    rec["evidence_id"] = "ev-" + hashlib.sha256(canonical(core)).hexdigest()[:20]
    validate(rec)
    return rec


def validate(rec: dict) -> None:
    """Structural validation (mirrors schemas/evidence-1.0.schema.json). Raises ValueError."""
    missing = [k for k in REQUIRED if k not in rec]
    if missing:
        raise ValueError(f"evidence record missing: {', '.join(missing)}")
    if rec["schema"] != SCHEMA or not str(rec["schema_version"]).startswith("1."):
        raise ValueError("not a localbench.evidence 1.x record")
    for k in ("id", "version", "engine"):
        if k not in rec["tool"]:
            raise ValueError(f"tool.{k} required")
    for r in rec["results"]:
        if not {"name", "value", "unit"} <= set(r):
            raise ValueError("each result needs name, value and unit (unit may be null for dimensionless)")
    v = rec["verification"]
    if v.get("status") not in STATUSES:
        raise ValueError("verification.status invalid")
    # "A check counts only when executed" (schemas/evidence-1.0.schema.json). A check that did not run
    # carries executed=False, agree=None and a reason; it is a truthful part of the record, not a defect.
    # from_job/from_native_job derive the status from the executed subset, so validation reads that same
    # subset: a record mixing executed and not-run checks is valid, and refusing it would throw away a
    # card whose results and honest reasons are both correct.
    executed = [c for c in (v.get("checks") or []) if c.get("executed") is True]
    if v["status"] in ("cross-checked", "disagreement") and not executed:
        raise ValueError("cross-checked/disagreement requires at least one executed check")
    if v["status"] == "cross-checked" and not all(c.get("agree") for c in executed):
        raise ValueError("cross-checked requires every executed check to agree")


# ---------------------------------------------------------------- EMBOSS jobs → evidence
UNITS = {"molecular_weight": "Da", "residues": "residues", "average_residue_weight": "Da", "charge": "e",
         "isoelectric_point": "pH", "a280_reduced": "M^-1 cm^-1", "a280_cystine": "M^-1 cm^-1",
         "a280_1mgml_reduced": "(mg/ml)^-1 cm^-1", "a280_1mgml_cystine": "(mg/ml)^-1 cm^-1",
         "inclusion_body_improbability": None, "score": "score units", "length": "columns",
         "identity_pct": "%", "similarity_pct": "%", "gaps_pct": "%", "identity": "columns", "gaps": "columns"}
RELEASE_VALIDATION = {"suite": "references/golden/emboss", "description": "23 golden cases reproduced byte-for-byte "
                      "when EMBOSS 6.6.0 was built for this installation", "applies_to": "engine build, not this run"}
LIMITATIONS = {
    "pepstats": ["Molecular weight uses average isotopic masses from EMBOSS Eamino.dat; no post-translational "
                 "modifications, no disulfide water loss unless stated.",
                 "Charge and pI use EMBOSS pK values (Epk.dat); other tools (ExPASy, Biopython) use other pK sets "
                 "and give different pI values."],
    "iep": ["pI from EMBOSS pK set (Epk.dat); not comparable digit-for-digit with ExPASy/Bjellqvist values."],
    "needle": ["Global alignment score depends on matrix and gap parameters; end gaps are not penalised "
               "(EMBOSS default endweight=N)."],
    "water": ["Local alignment reports only the best-scoring region."],
    "pepinfo": ["Hydropathy profile values depend on the window; edge positions are undefined and removed."],
}


def _results_of(tool: str, parsed) -> list:
    out = []
    if tool in ("pepstats",):
        for r in parsed or []:
            for k in ("molecular_weight", "residues", "average_residue_weight", "charge", "isoelectric_point",
                      "a280_reduced", "a280_cystine", "inclusion_body_improbability"):
                out.append({"name": k, "value": r.get(k), "unit": UNITS.get(k), "subject": r["sequence"]})
    elif tool == "iep":
        for r in parsed or []:
            out.append({"name": "isoelectric_point", "value": r["isoelectric_point"], "unit": "pH", "subject": r["sequence"]})
    elif tool in ("needle", "water"):
        for r in parsed or []:
            subj = f"{r['seq_a']} vs {r['seq_b']}"
            for k in ("score", "length", "identity", "identity_pct", "similarity_pct", "gaps", "gaps_pct"):
                out.append({"name": k, "value": r.get(k), "unit": UNITS.get(k), "subject": subj})
            out.append({"name": "matrix", "value": r.get("matrix"), "unit": None, "subject": subj})
    elif tool == "pepinfo":
        n = len((parsed or {}).get("sections", []))
        out.append({"name": "profile_sections", "value": n, "unit": "sections", "subject": "query"})
    return out


NATIVE_LIMITATIONS = {
    "native.superpose": ["Rigid-body fit only (no flexible or sequence-based alignment); atoms are paired by "
                         "residue number and atom name, or by file order.",
                         "Outlier rejection uses a relative cutoff (distance / RMSD), as PyMOL align; PyMOL's fit "
                         "command truncates the cutoff to an integer, LocalBench does not.",
                         "Model 1 only; the first alternate location of each atom is used."],
    "native.conservation": ["AMAS property conservation only (no entropy- or substitution-matrix-based scores).",
                            "Ambiguous residues follow Jalview 2.11.5.3 behaviour (see method notes); results for "
                            "columns dominated by B/Z/X are not biologically meaningful."],
    "native.restriction": ["Recognition sites and cut offsets are catalogue facts for 78 common enzymes, not the "
                           "full REBASE catalogue; a site is matched only when every base is allowed by the IUPAC "
                           "code, so an ambiguous base in the input can hide a true site.",
                           "The virtual gel is a log-linear migration model over the chosen ladder range, not a "
                           "calibrated agarose simulation: gel percentage, buffer, voltage, run time and DNA "
                           "conformation (supercoiled, nicked) are not modelled. Linear fragments only; an uncut "
                           "circular molecule is flagged as indicative.",
                           "Cut positions are validated against Bio.Restriction (Biopython 1.85) at release time "
                           "(tests/test_native_restriction.py, references/golden/native/restriction_biopython.json); "
                           "no second implementation runs for the gel."],
    "native.orf": ["The molecule is treated as linear; an ORF that crosses the origin of a circular plasmid "
                   "is not found. Only complete start-to-stop ORFs are reported (no 3' partial ORFs).",
                   "Start codons are a documented subset of the NCBI tables: ATG for table 1; ATG, GTG and "
                   "TTG for table 11. The first codon is translated as M; internal codons follow the standard "
                   "code (table 11 differs only in start codons).",
                   "An ambiguous base can hide a start or a stop; codons containing one are translated as X "
                   "and the result carries a warning. No Shine-Dalgarno / promoter context is evaluated, so "
                   "an ORF is a candidate reading frame, not proof of expression."],
    "native.primer": ["Tm is a two-state nearest-neighbour estimate for a perfect duplex in solution; mismatches, "
                      "dangling ends, and the buffer's Mg2+, dNTPs, K+ and Tris are not modelled (monovalent Na+ "
                      "only, SantaLucia 1998 entropy correction), so a Mg2+-containing PCR buffer gives a higher "
                      "Tm than this result.",
                      "Concentrations default to 50 mM Na+ and 25 + 25 nM strands (= 50 nM total oligo, the "
                      "Primer3 convention). Tm is only comparable when concentrations and salt are stated.",
                      "The pair check compares Tm values only (plus GC and length differences): hairpins, "
                      "self-dimers, cross-dimers, 3'-end complementarity, amplicon size and specificity are not "
                      "evaluated. Advisory length, GC and homopolymer warnings are guidelines, not pass/fail rules.",
                      "Tm is cross-checked at runtime against Biopython 1.85 MeltingTemp.Tm_NN (DNA_NN3, "
                      "saltcorr=5) when Biopython is installed; primer3-py agreement is a test-time check under "
                      "identical conditions."],
    "native.primerqc": ["A structure here is one gapless Watson-Crick helix. Bulges, internal loops, mismatched "
                        "stacks, dangling ends, terminal-mismatch stacking and tri/tetra-loop bonuses are not "
                        "modelled, and only the single most stable helix is scored - there is no partition "
                        "function and no ensemble of competing structures.",
                        "Measured against primer3-py 2.4.0 under matched conditions (36 frozen cases, "
                        "references/golden/native/primerqc_primer3.json): fully paired duplexes agree within "
                        "0.05 kcal/mol, but partial dimers read 0.4-2.4 kcal/mol and hairpins 0.3-3.7 kcal/mol "
                        "less stable than primer3's ntthal, which stacks the single-stranded dangling ends and "
                        "the first loop base that this model ignores. This model is therefore never more than "
                        "0.05 kcal/mol more stable than primer3: it can miss a structure primer3 would flag and "
                        "never invents one. The default thresholds are set on this model's scale, not ntthal's.",
                        "Salt is monovalent Na+ only (SantaLucia 1998 entropy correction). Mg2+, K+, Tris, dNTPs "
                        "and PCR additives are not modelled, so a real hot-start PCR buffer stabilises every "
                        "structure more than these numbers show.",
                        "The hairpin loop initiation term comes from the published DNA hairpin-loop table "
                        "(SantaLucia & Hicks 2004), is treated as purely entropic and is interpolated between "
                        "table entries. Neither the loop term nor the structure search (which helix is the most "
                        "stable one) has an independent second implementation in this installation; only the "
                        "helix dH/dS of each reported structure is cross-checked, against Biopython.",
                        "The ΔG thresholds and the length / GC / Tm / 3'-clamp / amplicon bands are published "
                        "design guidelines. A flag means 'look at this primer again', not 'this primer fails'; "
                        "an unflagged primer pair is not a validated assay."],
    "native.ligation": ["A product is exactly one vector fragment plus one insert fragment. Partial digests, "
                        "three-fragment ligations, Gibson/HiFi and Golden Gate assemblies and PCR-generated ends "
                        "are not planned here; pydna sees a wider assembly graph and the cross-check reports how "
                        "many of its assemblies this planner leaves out.",
                        "'Possible' means the two ends anneal, not that the ligation will work: molar ratio, "
                        "ligase, incubation, insert:vector balance and transformation efficiency are not modelled. "
                        "Blunt ligation is off by default because it is non-directional and much less efficient.",
                        "Methylation (Dam/Dcm/CpG), star activity, buffer compatibility and heat inactivation are "
                        "not modelled: a site blocked in a real host is still cut here. Phosphatase treatment is "
                        "taken as fully effective, which in a real reaction is a strong reduction, not a guarantee.",
                        "Products are cross-checked at runtime against pydna restriction_ligation_assembly when "
                        "pydna is installed; cut positions come from native.restriction (Biopython-validated)."],
    "native.codon": ["High CAI alone does not guarantee high protein expression: mRNA secondary structure near the "
                     "ribosome binding site (RBS), promoter strength, cryptic Shine-Dalgarno/splice sites and "
                     "co-translational folding kinetics are not modelled.",
                     "Optimisation uses only the 9 offline codon usage tables bundled in python_codon_tables "
                     "(CC0-1.0); no TaxID is ever fetched from the internet.",
                     "Translation preservation is enforced by DNA Chisel (MIT) and independently re-checked against "
                     "NCBI Standard Genetic Code (Table 1); non-standard mitochondrial or alternative genetic codes "
                     "are not supported.",
                     "A terminal stop codon (TAA/TAG/TGA) may be replaced by a synonymous stop codon preferred by "
                     "the target host (preserving '*' in translation); verify the 3' stop codon when specific "
                     "amber/opal termination behaviour matters."],
    "native.mutagenesis": ["Two different Tm scales are reported side by side and they do not agree. 'tm_vendor_c' "
                           "is the QuikChange-style guideline formula 81.5 + 0.41*GC% - 675/N - mismatch%, which is "
                           "the only scale on which the familiar '>= 78 C' rule is defined; 'tm_nn_c' is the "
                           "nearest-neighbour Tm of the perfectly matched arms alone. The same primer typically "
                           "reads several degrees lower on the nearest-neighbour scale. The threshold is applied on "
                           "the vendor scale only; the nearest-neighbour value is the thermodynamic measurement.",
                           "Mismatch thermodynamics are not modelled. Allawi & SantaLucia mismatch stacks and "
                           "loop/bulge penalties are not implemented, so the mismatched or inserted bases are "
                           "excluded from the nearest-neighbour sum rather than scored. A long or GC-poor edit is "
                           "therefore destabilising by an amount this result does not quantify.",
                           "Secondary structure of the designed primers is not screened here. Hairpins and dimers "
                           "matter a great deal for the long, self-complementary primers this tool produces: run "
                           "native.primerqc on the designed pair before ordering.",
                           "Only a single edit at a single position is planned (substitution, insertion or "
                           "deletion). Multi-site mutagenesis, saturation/degenerate libraries, cassette exchange, "
                           "megaprimer and Gibson-based editing are out of scope, as is any check that the edit is "
                           "unique in a repeated region beyond the reported occurrence count.",
                           "Design is a deterministic search over primer windows ranked by a published guideline "
                           "score (vendor Tm, GC band, 3' GC clamp, flank balance, length), not an experimentally "
                           "validated prediction: a top-ranked pair is a starting point, and amplification of a "
                           "long or GC-rich plasmid still depends on polymerase, extension time and DpnI digestion, "
                           "none of which are modelled.",
                           "Primer arm Tm is cross-checked at runtime against Biopython 1.85 MeltingTemp.Tm_NN "
                           "(DNA_NN3, saltcorr=5) and the protein consequence against Bio.Seq.translate (NCBI "
                           "Table 1) when Biopython is installed; the mutant sequence is re-derived by an "
                           "independent inverse edit inside the engine on every run."],
    "native.sanger": ["Bases are not re-called. The instrument's own calls (PBAS2) and per-base qualities (PCON2) "
                      "are read as given and never recomputed from the chromatogram, so a mis-called base stays "
                      "mis-called here. Phred values are the instrument's; this tool does not calibrate them.",
                      "The secondary-peak ratio is a flag, not an allele call. It is the second-tallest channel "
                      "divided by the tallest at the called base's own peak position, with no deconvolution of dye "
                      "spectra, no mobility correction and no mixture model, so it is raised both by a genuine "
                      "heterozygote or mixed colony and by ordinary pull-up and bleed-through. A flagged position "
                      "needs confirmation from the opposite strand; the tool never reports a genotype.",
                      "Quality trimming is the textbook Mott maximum-scoring-segment rule, with the final base of "
                      "the segment kept. Biopython's 'abi-trim' drops that base, so its read is exactly one base "
                      "shorter; the cross-check measures that difference rather than hiding it. No vendor trimming "
                      "(KB basecaller, trace score, contiguous read length) is reproduced.",
                      "Comparison with the reference is one pairwise affine-gap alignment of one read, not an "
                      "assembly. Forward and reverse reads are not combined into a consensus, no contig is built, "
                      "and in a homopolymer or short repeat the alignment has several equally scoring placements: "
                      "the reported one is chosen by a fixed tie-break rule and the number of ties is reported. "
                      "An insertion or deletion inside such a run may therefore be placed a base or two away from "
                      "where a human would put it, while its length and score are correct.",
                      "A difference is a difference between this read and the sequence given as reference. It is "
                      "not evidence of a mutation in the clone: the reference itself may be wrong, the trace may "
                      "cover a PCR error, and a single read at Q20 still means roughly one wrong base in a hundred. "
                      "Confirm with a second read, from the other strand.",
                      "Base calls, qualities, the trim window and the alignment score are cross-checked at runtime "
                      "against Biopython 1.85 (Bio.SeqIO 'abi' and 'abi-trim', Bio.Align.PairwiseAligner with the "
                      "same gap model) when Biopython is installed; the ABIF reader itself is validated against it "
                      "on two real instrument files in the test suite."],
    "native.pcr": ["Binding is an exact 3' footprint of at least the chosen length. A primer with a mismatch "
                   "inside that footprint is not reported as binding, and a 3'-terminal mismatch removes the site "
                   "entirely, so a real mispriming event can be missed. The tool never invents a site: every "
                   "reported amplicon rests on two exactly matching footprints.",
                   "There is no reaction model. 'Product' means two footprints exist and face each other, not that "
                   "the band will be clean: polymerase processivity, GC-rich stalling, cycle number, template "
                   "amount, product competition and primer depletion are not modelled.",
                   "No annealing temperature is predicted. The footprint Tm values use the same nearest-neighbour "
                   "model (and the same Na+-only limits) as native.primer, and the suggested range is simply the "
                   "lower footprint Tm minus 5 C. A real Ta comes from a gradient, not from this number.",
                   "Primer-primer structures are out of scope here: hairpins, self-dimers and cross-dimers are "
                   "native.primerqc's job, and a clean result from this tool says nothing about them.",
                   "Degenerate primers are not expanded. An ambiguous base matches only the same IUPAC code in the "
                   "template (native.restriction's conservative reading), so a degenerate primer usually reports no "
                   "site instead of a cloud of sites.",
                   "Amplicons are cross-checked at runtime against pydna's Anneal/pcr with the same footprint "
                   "limit when pydna is installed, and against frozen pydna output in the test suite "
                   "(references/golden/native/pcr_pydna.json)."],
    "native.assembly": ["Gibson/HiFi overlaps must match base for base. A real assembly tolerates a mismatch in a "
                        "long arm, so a junction that would work at the bench can be refused here; a junction is "
                        "never invented.",
                        "There is no reaction model for either method. No efficiency, molar ratio, incubation, "
                        "fragment-count penalty or transformation yield: 'possible' means the sequences fit.",
                        "Golden Gate overhang fidelity is checked structurally only - identical, palindromic and "
                        "one-base-apart overhangs are flagged. The published T4 ligase fidelity matrices (Potapov "
                        "et al. 2018) are not bundled and are not used, so an overhang set that passes these checks "
                        "can still be a poor set in practice.",
                        "Secondary structure of the overlaps and overhangs is not modelled, and methylation "
                        "(Dam/Dcm) blocking a Type IIS site is not modelled: a site blocked in a real host is still "
                        "cut here.",
                        "All input fragments share one topology setting, and at most 12 fragments are planned per "
                        "job. Partial digests and mixed linear/circular input sets are not planned; the number of "
                        "alternative assemblies is reported rather than hidden, and the list is capped at 20.",
                        "Products are cross-checked at runtime against pydna's gibson_assembly and "
                        "golden_gate_assembly when pydna is installed; Type IIS cut positions come from "
                        "native.restriction (Biopython-validated)."],
    "native.msa": ["The alignment is progressive (guide tree, then profile-profile merges). It is a good "
                   "alignment, not a provably optimal one: no iterative refinement, no consistency "
                   "(T-Coffee/ProbCons) and no HMM stage is implemented, so an early merge is never revised.",
                   "Gap penalties are charged per column of the growing alignment, not per sequence in it, and "
                   "no position-specific or sequence-weighted gap model (Clustal-style) is used. Closely "
                   "related sequences therefore pull the result more than they would in Clustal Omega or MAFFT.",
                   "MAFFT, MUSCLE, Clustal Omega and T-Coffee are not bundled and are not called. The "
                   "alignment is not compared with any of them at runtime, and BAliBASE/Prefab-style benchmark "
                   "scores are not claimed.",
                   "The guide tree is UPGMA on k-tuple (default) or pairwise-alignment distances. It is a "
                   "merge order, NOT a phylogeny: no substitution model, no bootstrap, no branch-support "
                   "value. Do not read tree.nwk as an evolutionary tree.",
                   # the numbers mirror localbench.native.msa MIN_SEQUENCES / MAX_SEQUENCES / MAX_LENGTH / MAX_CELLS;
                   # tests/test_native_msa.py asserts they stay in step (evidence.py stays standard-library
                   # only and must not import the native package)
                   "Scope is capped on purpose: 2-50 sequences, 2,000 residues each, 4,000,000 "
                   "dynamic-programming cells per merge and 60,000,000 per job. Ambiguous nucleotides score 0 "
                   "against everything (themselves included) and protein letters outside the matrix are scored "
                   "as 'X'.",
                   "Cross-checked at runtime on two points: every input sequence must come back unchanged once "
                   "its gaps are removed (exact, needs no oracle), and the pairwise dynamic-programming kernel "
                   "is scored against Bio.Align.PairwiseAligner with the same matrix and gap model on up to "
                   "10 leaf pairs. The progressive result itself has no oracle in this package."],
    "native.blast": ["BLAST is a heuristic search, not an exhaustive one. It extends alignments only from "
                     "exact word seeds, so a real but weak similarity that never produces a seed is simply "
                     "not reported. An empty result is NOT evidence that no similarity exists; it is evidence "
                     "that none was found under this task and word size.",
                     "The E-value depends on the size of the database searched. The database here is built "
                     "for the single run from the subject sequences you supply, so these E-values cannot be "
                     "compared with values computed against NCBI nr/nt, and they get larger as you add "
                     "subjects. Bit scores are comparable between runs, E-values are not.",
                     "NCBI BLAST+ is public domain but is NOT shipped with LocalBench: the tool reports "
                     "'unavailable' when blastn/blastp and makeblastdb are missing, and the exact version "
                     "found on this machine is recorded with every result. A different BLAST+ version can "
                     "produce different hits.",
                     "No network mode is permitted. -remote, -entrez_query and the *_url list options are "
                     "rejected before the process starts, usage reporting is disabled "
                     "(BLAST_USAGE_REPORT=false), and the temporary database is deleted after the run. "
                     "Nothing is sent to NCBI and no sequence leaves this machine.",
                     # the numbers mirror localbench.native.blast MAX_QUERIES / MAX_SUBJECTS / MAX_QUERY_LENGTH /
                     # MAX_SUBJECT_LENGTH / TIMEOUT_S; tests/test_native_blast.py asserts they stay in step
                     # (evidence.py stays standard-library only and must not import the native package)
                     "Scope is capped on purpose: 50 queries of 50,000 residues each, 200 subjects of "
                     "1,000,000 residues each and a 300 second limit for the whole search. Only blastn and "
                     "blastp are offered; blastx, tblastn, tblastx, psiblast and taxonomy-aware searches are "
                     "not wired up, and no masking database is used.",
                     "Every reported HSP is verified at runtime: its aligned strings are re-counted "
                     "(identity, length, mismatches) and compared with the numbers BLAST printed, and the "
                     "gap-free strings must equal the input residues at the reported coordinates, with the "
                     "reverse complement taken for a minus-strand hit. A hit that fails this is flagged "
                     "'recount_disagreement'. The verification covers what BLAST reported, never what it "
                     "may have missed."],
    "native.accession": ["Nothing is downloaded. This tool makes no network request in either "
                         "direction: it validates the identifier, names the database that owns it and "
                         "writes the official URL and curl command as text. You run the download "
                         "yourself and bring the file back. LocalBench's rule is that sequence data does "
                         "not leave the machine, and a fetch button would break it.",
                         "Format validity is not existence. A string can match the published accession "
                         "rules perfectly and still point at nothing, at a withdrawn record, or at an "
                         "older version than the one in use. Offline there is no way to tell: the only "
                         "evidence of existence is the record you download and supply here.",
                         "Accession formats are allocated by the databases and have been extended "
                         "before (2+6 to 2+8 letters and digits, WGS prefixes, the extended 'pdb_' "
                         "identifier). An identifier reported as 'unrecognised' may be valid in a "
                         "namespace newer than the rules recorded here.",
                         "Some identifiers are genuinely ambiguous. 'P04637' fits both the UniProtKB "
                         "accession pattern and the 1-letter + 5-digit INSDC nucleotide pattern. Such "
                         "a string is reported as ambiguous with a fetch plan for every candidate; it "
                         "is never silently assigned to one database.",
                         "NCBI asks automated clients of E-utilities to identify themselves with "
                         "'tool=' and 'email=' parameters and to stay under three requests per second. "
                         "The generated URL deliberately leaves both blank, because filling them in "
                         "would send the user's e-mail address to a third party. Add them yourself if "
                         "you choose to.",
                         # the numbers mirror localbench.native.accession MAX_ACCESSIONS / MAX_RECORDS /
                         # MAX_RECORD_CHARS; tests/test_native_accession.py asserts they stay in step
                         # (evidence.py stays standard-library only and must not import the native package)
                         "Scope is capped on purpose: 50 accessions per run, a record file of at most "
                         "8,000,000 characters and 200 records inside it. UniProt ID mapping, Entrez "
                         "links and PDB-to-UniProt cross-references all need the network and are not "
                         "offered. A PDB or mmCIF file is read only for its identifier and title; its "
                         "coordinates are native.superpose's work.",
                         "The provenance block describes the bytes you supplied, not the database. The "
                         "sha256 is the checksum of your file. The accession match and the record's "
                         "own integrity claims (the CRC64 a UniProt entry prints in its SQ line, the "
                         "length a GenBank LOCUS declares) are recomputed and reported; beyond those, "
                         "nothing offline can prove where a file came from."],
}


def from_native_job(job: dict, payload: dict, inputs_text: dict, checks: Optional[list] = None) -> dict:
    """Evidence for a native (in-process) tool job."""
    from .native import registry as native
    tool = native.get(job["tool"])
    cfg = job.get("config", {})
    inputs = {name: {"sha256": cfg.get("inputs_sha256", {}).get(name), "bytes": len(text.encode("utf-8"))}
              for name, text in sorted(inputs_text.items())}
    release = {"suite": tool.validation.get("golden"), "description": f"oracle: {tool.validation.get('oracle')}",
               "applies_to": "implementation release, not this run"}
    if job.get("status") != "done":
        ver, results = {"status": "not-run", "checks": [], "release_validation": release}, []
    else:
        results = tool.evidence_results(payload.get("results") or {})
        executed = [c for c in (checks or []) if c.get("executed")]
        status = ("cross-checked" if all(c["agree"] for c in executed) else "disagreement") if executed else "reference-only"
        ver = {"status": status, "checks": checks or [], "release_validation": release}
    unknowns = [] if any(c.get("executed") for c in (checks or [])) else \
        [f"no independent second implementation ran for {job['tool']} in this process"]
    return make(
        tool={"id": job["tool"], "version": cfg.get("version", tool.spec.version),
              "engine": f"LocalBench native ({tool.method})"},
        inputs=inputs, parameters=cfg.get("params", {}), results=results, warnings=job.get("warnings", []),
        limitations=NATIVE_LIMITATIONS.get(job["tool"], []), verification=ver, unknowns=unknowns,
        provenance={"job_id": job["id"], "config_hash": cfg.get("config_hash"), "created": job.get("finished"),
                    "sources": list(tool.references) + [c["reference"] for c in (checks or []) if c.get("executed")]})


def from_job(job: dict, payload: dict, inputs_text: dict, checks: Optional[list] = None) -> dict:
    """Evidence for a finished/failed EMBOSS job. ``checks`` are results of independent second references."""
    if job.get("backend", "").startswith("python:"):
        return from_native_job(job, payload, inputs_text, checks)
    tool = job["tool"].split(".", 1)[1]
    cfg = job.get("config", {})
    inputs = {name: {"sha256": cfg.get("inputs_sha256", {}).get(name),
                     "records": text.count(">"), "residues": sum(len(l.strip()) for l in text.splitlines()
                                                                   if not l.startswith(">"))}
              for name, text in sorted(inputs_text.items())}
    if job.get("status") != "done":
        ver = {"status": "not-run", "checks": [], "release_validation": RELEASE_VALIDATION}
        results = []
    else:
        results = _results_of(tool, payload.get("results"))
        executed = [c for c in (checks or []) if c.get("executed")]
        status = ("cross-checked" if all(c["agree"] for c in executed) else "disagreement") if executed else "reference-only"
        ver = {"status": status, "checks": checks or [], "release_validation": RELEASE_VALIDATION}
    unknowns = [] if checks else [f"no independent second reference available for {tool} in this installation"]
    return make(
        tool={"id": job["tool"], "version": cfg.get("version", "6.6.0"), "engine": "EMBOSS 6.6.0 (built from official source)",
              "argv": job.get("argv")},
        inputs=inputs, parameters=cfg.get("params", {}), results=results,
        warnings=job.get("warnings", []), limitations=LIMITATIONS.get(tool, []), verification=ver, unknowns=unknowns,
        provenance={"job_id": job["id"], "config_hash": cfg.get("config_hash"), "created": job.get("finished"),
                    "sources": ["EMBOSS 6.6.0 — sources/LOCK.json (sha256 7184a763…)"]
                    + [c["reference"] for c in (checks or []) if c.get("executed")]})
