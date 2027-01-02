# LocalBench — Project Overview

_Final-year project · last updated 2026-12-25 · this document is the summary; the detailed technical
records are in `FINAL_REPORT.md`, `PROJECT_STATUS.md` and under `reports/`. The current figures measured
from the repository: `reports/poster/dogruluk-tablosu.md`._

## 1. Purpose

LocalBench is a **locally running, verifiable bioinformatics working environment** for protein and
nucleotide sequences. The core question is this: can we present the results of established scientific
software (EMBOSS, Primer3) through a plain interface, in a form the user can trust and reproduce?

The project's goals:

1. To **build the accepted reference software from source** and run it without modification.
2. To compare every result automatically against **golden reference outputs**.
3. To catch input errors (the wrong alphabet, an empty sequence, DNA/protein confusion) **before** the
   computation.
4. To ensure that the same configuration always gives the same output (byte for byte).
5. To do all of this without an internet connection, a cloud service or a paid API.

## 2. The development process (chronological)

| Stage | What was done | Evidence |
|---|---|---|
| 1. SequenceLab | The Python primer-design code derived from Primer3 by an AI (the Abliteration API) was run independently and compared against Primer3 2.6.1 built from source; 15 code defects and 7 test defects were documented and fixed | `../sequencelab-validation/reports/DEFECTS.md`, `COMPARISON_REPORT.md` — **a separate, unpublished repository; it cannot be verified from this repository** |
| 2. The LocalBench infrastructure | EMBOSS 6.6.0 was built from the official source archive (sha256 pinned) with an in-project MSYS2; 1 platform patch was written for Windows x64 | `library/FINDINGS.md`, `references/emboss-patches/` |
| 3. The tool framework | A parser for ACD (the EMBOSS parameter definition), the tool registry, the job manager, the output parsers, deterministic export | `engine/localbench/` |
| 4. Validation | 23 golden reference cases, a cross-check against the Galaxy tools-iuc test values, resource-consumption measurement | `reports/EMBOSS_VALIDATION.md`, `reports/BENCHMARK.md` |
| 5. The interface | The "Living Laboratory" interface (Guided/Expert mode, the focus editor, the research canvas), followed by a visual refinement | `UI_DESIGN_REPORT.md`, `UI_REFINEMENT_REPORT.md` |
| 6. The technical audit | Edge-case inputs were tried systematically; 6 scientific inconsistencies were fixed; deployment preparation for a private demo | `VALIDATION_REPORT.md` §5, `tests/test_input_audit.py` |
| 7. Molecular tools (December 2026) | 15 tools of our own, independent of EMBOSS, were written (`engine/localbench/native`): plasmid map, restriction, ligation, ORF, primer design, primer QC, mutagenesis, codon optimisation, PCR/Gibson/Golden Gate, Sanger trace, multiple alignment, conservation, structure superposition, local BLAST, the accession registration desk | `engine/localbench/native/`, `tests/test_native_*.py` |
| 8. The evidence chain and distribution (this release) | An evidence card for every job (`cross-checked` / `reference-only`), an independent open-source reference for every tool, a portable package that needs no installation, and a poster pack measured from the repository | `engine/localbench/evidence.py`, `engine/localbench/crosscheck.py`, `reports/poster/` |

The research request prepared for independent (EMBOSS-independent) implementations was **not sent**: the
paid-API spending was not approved, spending $0.00.

## 3. Architecture

```
Browser (applications/web/static)           Python server (applications/web/server.py, stdlib only)
  index.html + app.js + app.css  ──HTTP/JSON──▶  /api/jobs  /api/tools  /api/jobs/<id>/evidence
  18 panels (plasmid.js, primer.js, …)           /api/jobs/<id>/export/<fmt>
  seqtools.js  (DNA transformations, in the browser)    │
                                                        ▼
                                      engine/localbench  (the application engine)
                                       ├─ registry/acd.py      ACD → ToolSpec (parameters, limits, defaults)
                                       ├─ seqio.py             FASTA parsing, alphabet and type checking
                                       ├─ jobs.py              validation, resource limits, the job queue
                                       ├─ native/              our own 15 tools (a common contract: base.py)
                                       ├─ crosscheck.py        comparison with an independent engine on every job
                                       ├─ evidence.py          the evidence card (cross-checked / reference-only)
                                       ├─ backends/emboss.py   the EMBOSS command line, an isolated environment
                                       └─ parsers.py           EMBOSS text output → structured data
                                                        │
                                     ┌──────────────────┴──────────────────┐
                                     ▼                                     ▼
            The EMBOSS 6.6.0 programs                 Independent references (local installation only):
            (pepstats, iep, pepinfo, needle, water)   Biopython, pydna, primer3, BLAST+, PyMOL, Jalview
```

Design decisions:

* **A single source of truth:** every scientific number comes from an EMBOSS program; the interface only
  displays it.
* **Parameters are read from EMBOSS's own definition:** the ACD files are parsed, the defaults and the
  limits are not copied by hand.
* **Determinism:** the configuration digest (`config_hash`) does not include the interface mode. The same
  settings give a byte-for-byte identical export in Guided and in Expert mode.
* **Isolation:** every job runs in its own folder; `HOME` is set to the job folder; file-name parameters
  are restricted to names inside the EMBOSS data folder only.
* **Resource protection:** an alignment is limited to 40 million dynamic-programming cells (~600 MB
  measured); every job has a timeout.

## 4. Current capabilities

| Area | Capability | Computed by | Status |
|---|---|---|---|
| Protein | Molecular weight, charge, pI, the A280 extinction coefficient, composition, inclusion-body probability | EMBOSS pepstats | Validated (6 golden cases) |
| Protein | The charge-versus-pH curve and the isoelectric point | EMBOSS iep | Validated (5 cases) |
| Protein | Residue classes, windowed hydropathy (Kyte-Doolittle, OHM, Consensus) | EMBOSS pepinfo | Validated (3 cases) |
| Protein / DNA | Global alignment (Needleman-Wunsch) | EMBOSS needle | Validated (5 cases) |
| Protein / DNA | Local alignment (Smith-Waterman) | EMBOSS water | Validated (4 cases) |
| DNA / RNA | Type recognition, reverse complement, translation (the standard code), composition | LocalBench `seqtools.js` (our own code) | 131/131 cases against EMBOSS revseq/transeq; 8 deliberate differences documented |
| DNA | The restriction map and the virtual gel | LocalBench `native.restriction` | 468 frozen cases against `Bio.Restriction` (Biopython 1.85) |
| DNA | Cut-ligation cloning, Gibson, Golden Gate, in-silico PCR | LocalBench `native.ligation`, `native.assembly`, `native.pcr` | Compared against pydna 5.5.7 on every run |
| DNA | Primer design, primer quality control (hairpin, dimer, qPCR), site-directed mutagenesis | LocalBench `native.primer`, `native.primerqc`, `native.mutagenesis` | Within 0.05 °C of Biopython `MeltingTemp.Tm_NN`; the primer3 2.4.0 golden set |
| DNA | ORF finding, codon optimisation and CAI | LocalBench `native.orf`, `native.codon` | Biopython `translate`; the Sharp & Li (1987) CAI; DNA Chisel |
| DNA | Reading a Sanger trace (`.ab1`), quality trimming, comparison against a reference | LocalBench `native.sanger` | Exact on two real instrument traces against Biopython `SeqIO` `abi` |
| DNA / protein | Multiple sequence alignment, conservation score, local BLAST, accession record checking | LocalBench `native.msa`, `native.conservation`, `native.blast`, `native.accession` | `PairwiseAligner`, Jalview 2.11.5.3, BLAST+, Biopython `SeqIO` |
| Protein structure | Superposition, RMSD, the rotation matrix | LocalBench `native.superpose` | 115 cases against PyMOL open-source 3.1.0 |
| General | Input checking, warnings, the evidence card, deterministic CSV/JSON/HTML/ZIP export, version history, the canvas, the inventory, the protocol library, the lab calculators | LocalBench | Tested (1378 automated tests) |

## 5. The original contribution — what we developed and what we integrated

This distinction is deliberately kept explicit.

**Integrated (not our algorithm):**

* All the scientific algorithms in the five EMBOSS 6.6.0 programs: molecular weight, pI, hydropathy,
  Needleman-Wunsch, Smith-Waterman. These belong to the EMBOSS package of Rice, Longden and Bleasby
  (2000). We only **built, patched (the Windows x64 `va_list` defect) and validated** them.
* Primer3's algorithms. SequenceLab is their port to Python. The first version was produced with an AI
  service; its defects were found and fixed by us against the Primer3 source code.

**What we developed:**

1. **The application engine:** the ACD parser (which turns the EMBOSS parameter definitions into a
   machine-readable tool definition), parameter validation, the job manager, the resource limits.
2. **The input validation rules:** alphabet checking; the DNA/protein distinction (the 90 % rule); the
   internal-stop-codon and ambiguous-residue warnings; rejecting a window > the sequence length;
   rejecting a DNA–protein alignment.
3. **The output parsers and the deterministic export** (the `# Rundate:` normalisation, a mode-independent
   digest).
4. **The pepinfo placeholder correction:** the `0.00` values EMBOSS writes at the ends where the window
   does not fit are no longer displayed as if they were real measurements (`VALIDATION_REPORT.md` §5.1).
5. **The client-side DNA transformations** (`seqtools.js`): reverse complement, translation with IUPAC
   ambiguity resolution, type recognition. Validated with an automated cross-test against EMBOSS.
6. **The validation apparatus:** the golden-reference generator, the comparison tolerances, the Galaxy
   cross-check, a ready comparison tool for independent implementations
   (`validation/compare_impl.py`).
7. **The interface:** the Guided/Expert modes, editing with a live preview, the research canvas.
8. **The SequenceLab defect analysis and its fixes:** 15 code defects, 7 test defects, the Primer3 parity
   tests.
9. **Our own 15 molecular tools** (`engine/localbench/native`): restriction digestion, the ligation
   product, ORF, primer design and quality control, mutagenesis, codon optimisation, the
   PCR/Gibson/Golden Gate construct, Sanger trace reading, progressive multiple alignment, the
   conservation score, structure superposition, the local BLAST interface and the accession registration
   desk. Each of them obeys a common tool contract (`native/base.py`): parameter validation, a resource
   estimate, a method sentence, a bibliography, limits and a mandatory validation record.
10. **The evidence card and cross-checking** (`evidence.py`, `crosscheck.py`): a machine-readable card
    next to every job result, saying whether the independent engine ran for that job and whether it
    agreed. If it did not run, the card writes that as `executed: false`; it does not present the result
    as being in agreement.
11. **The measurability of the validation infrastructure:** 844 frozen expectations, 1378 tests and the
    whole poster pack are produced by measuring the repository (`tools/make_poster_pack.py`); there is not
    a single hand-written number.
12. **A portable package that needs no installation** (`tools/build_full_portable.py`): embedded Python,
    all the scientific libraries, and a self-testing component check; during production a personal-data
    and unclear-licence-database audit is run, and if there is a finding the package is not produced.

**What is not claimed as an original contribution:** a new scientific algorithm, a new biological finding
or a calculation more accurate than EMBOSS's. The contribution is in the layer of **trustworthy
integration, validation and usability**.

## 6. Limitations

* **No independent implementation for the protein tools:** no separate implementation was written for the
  five EMBOSS protein tools (`pepstats`, `iep`, `pepinfo`, `needle`, `water`); those results belong to
  EMBOSS. The 15 tools on the DNA side are our own code and are measured against independent open-source
  engines.
* **The tool coverage is narrow:** 5 of EMBOSS's 41 protein applications were integrated.
* **Cross-checking on every job is 13/15:** for the restriction-map and conservation tools the
  independent engine does not re-run for every job; the comparison stops at the frozen expectation file,
  and the evidence card of those jobs says `reference-only`.
* **No comparison against commercial software:** an accuracy comparison against SnapGene and Geneious was
  deliberately not set up; the comparisons are made only with open-source tools.
* **pLannotate is not distributed:** automatic plasmid annotation was installed and validated 10/10
  exactly, but it was not put into the package because of the GPL-3 distribution obligations and the
  uncertainty over the database licence (`library/adr/ADR-005`).
* **The accession tools do not go to the network:** they do not download records; they do format
  checking, produce a download plan and check a record that has been downloaded
  (`library/adr/ADR-004`).
* **ACD expressions are evaluated only in part.** A known gap: the iep `-report` switch; the others are
  listed as `unsupported` in the spec files. The pepinfo window limit is enforced by the engine in this
  release.
* **EMBOSS version differences:** between EMBOSS 5.0 and 6.6.0 there is a pI difference (a documented pKa
  change) and an unexplained MW difference of 0.12 Da.
* **Platform:** the reference build was validated on Windows. The Linux container build was prepared but
  **has not been run yet** (there is no Docker on this machine).
* **SequenceLab is a separate application:** primer design was not wired into the LocalBench interface;
  the Python model for hairpin/dimer Tm is approximate and is off by default.
* **Plots:** they are drawn in the interface from the EMBOSS "data" output; EMBOSS's own PNG/PS drivers
  were not built.
* **Accessibility:** no screen-reader or real touch-device testing was done.

## 7. How to run it

* On this machine: `LocalBench.bat`, then the address http://127.0.0.1:8770.
* On another Windows computer: `exports/LocalBench_tasinabilir_tam.zip` (no installation needed: Python
  3.11 and all the scientific libraries are inside the package). After unpacking it, `LocalBench.bat`;
  for the component check, `python\python.exe -s tools\portable_check.py`.
* The private web demo: `deployment/DEPLOYMENT.md`.
* Tests: `.venv/Scripts/python.exe -m pytest` (1378 tests, 4–7 minutes).

Related documents: `SCIENTIFIC_GUIDE.md` (the scientific basis of the tools), `VALIDATION_REPORT.md`
(validation), `examples/README.md` (the data sets the lecturer can try).
