# LocalBench — Validation Report

_2026-11-29 · all figures come from tests re-run on that date and from the evidence files in the repository._

## 0. Summary

| Component | Type of validation | Result |
|---|---|---|
| The EMBOSS reference backend (5 tools) | A 23-golden-case regression + external source values + a Galaxy cross-check | 23/23 exact; the external values consistent; 2 documented version differences |
| LocalBench input checking | 26 edge-case scenarios (an audit) + automated tests | 6 scientific inconsistencies found and **fixed** |
| LocalBench DNA transformations (`seqtools.js`) | 131 cases against EMBOSS revseq/transeq | 131/131 in agreement, 8 deliberate differences documented |
| SequenceLab (primer design) | Component and end-to-end comparison against Primer3 2.6.1 | Exact except for the Python hairpin/dimer model |
| Automated tests | `pytest` | LocalBench **65/65**, SequenceLab **74/74** passed |
| The Linux container build | — | **Not validated** (no Docker; the validation step is ready) |

**What was not validated:** there are no protein implementations independent of EMBOSS. For that reason
no claim such as "LocalBench's own pI calculation is correct" is made; the correctness of the protein
results equals the correctness of EMBOSS.

## 1. Reference software

| Reference | Version and source | Use |
|---|---|---|
| EMBOSS | 6.6.0, the official archive (sha256 `7184a763…c6e`), built inside the project, 1 Windows patch | The calculator of the 5 tools, and the comparison for the DNA transformations (revseq/transeq) |
| Galaxy tools-iuc `emboss_5` | commit `d3654730` (the EMBOSS 5.0 test expectations) | An independent cross-check |
| UniProt / ExPASy ProtParam | P61626 (lysozyme), ubiquitin | External MW values |
| Primer3 | 2.6.1, built from the provided source (upstream tests: oligotm 76/76, primer3_core 74/74) | The SequenceLab reference |

## 2. Comparative tests — expected and actual

### 2.1 The golden-reference regression (the EMBOSS backend)

Every case is put through the LocalBench engine and its output is compared against the stored reference
(`tests/test_emboss.py::test_golden_regression`). Tolerance: **full text equality** after the only
variable line, `# Rundate:`, has been normalised.

| Tool | Cases | Expected | Actual |
|---|---|---|---|
| pepstats | dipeptide, lysozyme_chicken_mono, lysozyme_default, multi_notermini, odd_residues, ubiquitin_default | exact | 6/6 exact |
| iep | lysozyme_default, lysozyme_ss4_step005, modified, multi, ubiquitin_step01 | exact | 5/5 |
| pepinfo | lysozyme_default, lysozyme_nogeneral, ubiquitin_hw19 | exact | 3/3 |
| needle | blosum45, lysozymes_default, lysozymes_go5_ge1, one_vs_many, random_endweight | exact | 5/5 |
| water | lysozymes_default, one_vs_many, pam250, random_go20 | exact | 4/4 |

*Limit:* the golden outputs were produced with our own build. This test shows **reproducibility and
regression**; on its own it does not prove external correctness. For external correctness §2.2 and §2.3
are used.

### 2.2 External source values

| Quantity | Expected (the external source) | Actual | Result |
|---|---|---|---|
| Ubiquitin MW | 8564.84 Da (ExPASy ProtParam) | 8564.84 Da | exact |
| Human lysozyme C precursor MW | 16,537 Da (UniProt P61626) | 16537.02 Da | in agreement |
| Lysozyme ε280 | 5W×5500 + 6Y×1490 = 36440; + 4×125 = 36940 (the Pace 1995 coefficients) | 36440 / 36940 | exact |
| Lysozyme KD hydropathy, position 5 | (1.9−3.9+1.8+3.8+4.5+4.2+3.8−0.4+3.8)/9 = 2.1667 | 2.166667 | exact |

### 2.3 The Galaxy tools-iuc cross-check (the EMBOSS 5.0 expectations)

| Tool | Galaxy (EMBOSS 5.0) | LocalBench (EMBOSS 6.6.0) | Result |
|---|---|---|---|
| needle score | 604.5 | 604.5 | exact |
| water score | 610.5 | 610.5 | exact |
| pepstats charge / inclusion | 0.0 / 0.52 | 0.0 / 0.52 | exact |
| pepstats / iep pI | 5.0278 | 5.0095 | **a difference** (§3) |
| pepstats MW | 48582.66 | 48582.78 | **a difference** of 0.12 Da (§3) |

### 2.4 DNA transformations (LocalBench code vs EMBOSS)

`validation/ui_transforms_xcheck.py`: 11 fixed edge cases + 120 seeded random sequences (ACGT and the
full IUPAC alphabet, 0–400 nt, incomplete final codons included). Result: **131/131**. revseq is entirely
identical; transeq frame 1 is identical, with a documented difference only on ambiguous codons that have
more than one meaning (§3).

### 2.5 SequenceLab — Primer3 2.6.1

| Calculation | Result |
|---|---|
| Tm (9 methods × salt, 5 conditions) | 2262/2262 exact |
| Primer Tm, GC, 3′ ΔG | 111/111 exact |
| Self-/cross-complementarity (dpal) | 111/111, 60/60 exact; fuzz 450/450 |
| Full primer-pair selection | The top-5 list identical on 8/8 templates; 16/16 different setting scenarios exact |
| Hairpin / dimer Tm (the Python model) | **68/100 and 34/100 wrong** → labelled approximate, off by default; the exact path (`ntthal`) within 1e-6 of the golden |

Source: `../sequencelab-validation/reports/COMPARISON_REPORT.md` — **a separate, unpublished repository;
the SequenceLab rows in this table cannot be verified from this repository.**

## 3. Known differences

| Difference | Explanation | Status |
|---|---|---|
| pI 5.0278 (EMBOSS 5.0) → 5.0095 (6.6.0) | The EMBOSS 6.6.0 change log states that the pKa table changed | Explained |
| MW +0.12 Da (6.6.0) | A mass-table difference is likely; **the cause was not determined** | Open |
| The target sequence position in the Galaxy needle output, 20190 / 20196 | The score is the same; the position in the raw line differs | Documented, not investigated |
| transeq: ATS, MGN, TRR, YTN | EMBOSS writes a single amino acid; LocalBench writes `X`, because the codon can encode more than one amino acid | Deliberate (cautious) |
| transeq: ATW, MGA, MGR, YTA | EMBOSS writes `X`; LocalBench writes the amino acid, because all expansions give the same one | Deliberate |
| pepinfo end positions | EMBOSS writes `0.00`; LocalBench treats these as placeholders and neither displays nor exports them (the raw text stays the same) | Deliberate (§5.1) |

## 4. Error scenarios

The behaviours below can be reproduced with `tests/test_input_audit.py` and `examples/hatali/`.

| Input | Expected | Actual |
|---|---|---|
| `MKV-LA?GIW` (a space/question mark) | rejection | rejected: invalid characters `-?` |
| A sequence containing the Turkish `İ` | rejection | rejected |
| Empty input / a header only | rejection | rejected: "empty" / "is empty" |
| Lower case, digits, spaces, CRLF line endings | cleaned and accepted | accepted, the result identical to upper-case input |
| A protein containing B/Z/J/X | calculation + a warning | the MW is calculated; a "4 ambiguous residue(s)" warning |
| U (selenocysteine), O (pyrrolysine) | acceptance | accepted |
| A trailing `*` | accepted, without a warning | accepted |
| An internal `*` | calculation + a warning | an "internal stop" warning; EMBOSS counts `*` as a residue |
| DNA → pepstats/iep | calculation + a warning | a "looks like DNA/RNA" warning |
| IUPAC-coded DNA → pepstats | a warning | a warning (before the fix it was **silent**) |
| 12 nt DNA → iep | ambiguous (it could be a valid peptide) | calculated without a warning (the ≥ 20 rule, deliberate) |
| pepinfo, window 9 > 5 aa | rejection | rejected (before the fix, a **meaningless result**) |
| pepinfo, window 200 > 148 aa | rejection | rejected (before the fix EMBOSS was writing past the end of the sequence) |
| needle protein × DNA | rejection | rejected (before the fix it was aligning **silently** with a score of 10.0) |
| needle DNA × DNA | calculation with EDNAFULL | EDNAFULL; the incorrect "protein expected" warning was removed |
| needle DNA × DNA, the matrix set to EBLOSUM62 by hand | a warning | an "explicitly chosen matrix" warning |
| A sequence containing B/Z/X/U/O or an internal `*` → pepinfo | rejection | rejected: the hydropathy tables contain only the 20 standard amino acids (before the fix, a **silently incomplete result**) |
| EMBOSS printing `Error:` and exiting with code 0 | a failed job | failed; the error message is shown |
| A 1-residue sequence (pepstats, iep, needle) | calculation | calculated |
| An alignment of > 40 M cells | rejection | rejected (a memory guard) |
| An unknown parameter, a data file containing a path | rejection | rejected |

## 5. Inconsistencies found and fixed in this audit

| # | Finding | Impact | Fix | Test |
|---|---|---|---|---|
| 5.1 | pepinfo writes `0.00` at the ends where the window does not fit (`pepinfo.c`). The interface and the export were showing these as if they were real values | Incorrect "neutral" values at the ends of the hydropathy plot; on short sequences almost the whole profile wrong | Only positions with a full window are kept; a note is written into the export | `test_pepinfo_window_placeholders_removed` |
| 5.2 | A window > the sequence length was not prevented (the ACD has a limit, but the expression was not being evaluated) | A meaningless result; EMBOSS writes outside the memory it allocated | The engine rejects it | `test_pepinfo_window_longer_than_sequence_is_rejected` |
| 5.3 | A protein × DNA alignment was performed silently | A scientifically meaningless score | It is rejected | `test_protein_vs_dna_alignment_rejected` |
| 5.4 | The DNA recognition rule differed between the server (ACGTUN only) and the browser (90 % IUPAC); IUPAC-coded DNA was entering a protein tool without a warning. A DNA × DNA alignment carried an incorrect "protein expected" warning | An incorrect or missing warning | A single rule (`looks_nucleotide`); the correct EDNAFULL information | `test_looks_nucleotide`, `test_dna_vs_dna_alignment_has_correct_note` |
| 5.5 | When EMBOSS pepinfo sees a letter that is not in the hydropathy table (`B`, `X`, `U`, an internal `*` …) it prints `Error: couldn't find key` and stops with **exit code 0**; LocalBench was counting the job as "completed" while no hydropathy profile was produced at all | The user took an incomplete result for an error-free one | pepinfo rejects non-standard letters up front | `test_pepinfo_rejects_residues_missing_from_hydropathy_tables` |
| 5.6 | The general case: EMBOSS's `Error:` line was ignored regardless of the exit code | A risk of silent failure in the other tools too | A job with an `Error:` line is now "failed" | `test_emboss_error_with_exit_code_zero_is_a_failure` |

Interface: the engine's messages are shown in Turkish in the interface; the warnings now appear on the
result card (previously they were only in the raw diagnostics JSON of Expert mode). Tried in the browser.

The fixes do not change EMBOSS's calculations: the 23 golden cases are byte-identical after the fixes too.

## 6. Test results (2026-11-29)

```
LocalBench:     .venv/Scripts/python.exe -m pytest      → 65 passed
SequenceLab: .venv/Scripts/python.exe -m pytest      → 74 passed
DNA cross:   validation/ui_transforms_xcheck.py      → 131/131 cases agree
Examples:    tools/make_examples.py                  → 15 scenarios, results in examples/EXPECTED.json
```

## 7. Scientific limitations

1. The correctness of the protein results depends on EMBOSS 6.6.0; there is no independent second
   implementation.
2. pI and charge depend on the pKa table used; a difference of 0.1–0.5 pH units between different tools
   is normal. It does not represent the experimental pI.
3. The MW is the average isotopic mass; it knows nothing about post-translational modifications or
   signal-peptide cleavage.
4. The ε280 calculation contains only the W, Y and cystine contributions; it does not include the effect
   of the structural environment (the Pace method).
5. The hydropathy profile is a measure of tendency, not a structure prediction.
6. Alignment scores depend on the matrix and the gap penalties; statistical significance (the E-value) is
   not calculated.
7. On short (< 20) sequences no DNA/protein distinction is made; the user has to know the type.
8. DNA translation is done only with the standard genetic code and in a single frame.
9. SequenceLab's Python hairpin/dimer model is approximate; `ntthal` is required for an exact result.
10. It has not yet been shown that the Linux (web) build passes the golden cases; the `verify` stage in
    `deployment/Dockerfile` was prepared for that purpose and has to be run before deployment.
