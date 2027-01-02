# Handover prompt — independent audit of LocalBench and release readiness

The **"Prompt"** section at the bottom of this file is meant to be copied verbatim and pasted into another Claude
Code session (preferably the highest model). The session is assumed to have no history at all; the prompt stands
on its own.

This part above it is **for you** (notes, why it was written this way).

---

## What you need to know before the handover

* Branch: `gece/2026-12-25-primer-qc`. The `main` branch was **not touched** tonight; the branch is 221 files /
  ~60,000 lines ahead of `main`. The merge decision is yours.
* Package status: P0-1 … P0-5 and P1-1 … P1-8 are closed. The only package with no code written is P1-5
  (pLannotate), and that is deliberate: the decision sits in
  `library/adr/ADR-005-plannotate-gpl3-dagitim-karari.md` and **waits for your legal approval**.
* The only real gap before release: there is **no LICENSE file** in the repository. Which licence it is released
  under is your decision; I did not pick one. The prompt gives this to the auditor as an "ask first" item.
* The portable package is under `exports/` and does not enter the repository because of `.gitignore`; if it is
  to be uploaded to GitHub it goes as a Release asset (538 MB, below GitHub's 2 GB release-asset limit).

## Prompt

```
You are going to independently audit a final-year project called LocalBench. The goal: before the project goes
public (public GitHub), verify with your own hands that everything it claims is actually true, and find any
lies or exaggerations. What matters to me is not that you say "passed", but that you try it.

## What the project is

LocalBench is a fully offline molecular biology workbench: plasmid maps, restriction maps and virtual gels,
cut-and-ligate cloning, Gibson and Golden Gate assembly, in-silico PCR, primer design and primer quality
control, site-directed mutagenesis, codon optimisation, ORF finding, Sanger (.ab1) trace reading, multiple
sequence alignment, conservation scoring, structure superposition, a local BLAST interface, accession record
checking and five EMBOSS protein tools. The interface is a single page of vanilla JavaScript, the server is
written using only the Python standard library and listens on 127.0.0.1 only.

The project's claim is this: every scientific result is measured against an independent open-source reference
(Biopython, pydna, primer3, BLAST+, EMBOSS, PyMOL, Jalview), and alongside every job result a machine-readable
"evidence card" carrying the outcome of that comparison is returned. That claim is the real thing you need to
audit.

## Location and environment (Windows)

* Repository: D:\Claude\claude-code\bitirme\LocalBench
* Branch: gece/2026-12-25-primer-qc  (DO NOT touch, merge or push to the main branch)
* Virtual environment: .venv (Python 3.11; Biopython 1.85, pydna 5.5.7, primer3-py 2.4.0, DNA Chisel 3.2.16)
* Second environment: .venv-oc (Python 3.13; OpenCloning 3.0.0)
* Server: .venv\Scripts\python.exe applications/web/server.py  →  http://127.0.0.1:8770
* Call python with -X utf8 for Turkish output. If you use Bash, cd into the repository in every command.
* The panel tests require node; without node they are skipped (report it if they were skipped).

## Hard rules

1. DO NOT push or merge to the main branch. If new work is needed, open a new branch.
2. Do not write "passed" for any test you did not run. Give every claim together with command output.
3. DO NOT add a new GPL dependency. primer3 (GPL-2.0-or-later) may only be imported in scripts under tools/;
   never inside engine/ or applications/. tests/test_license_boundary.py enforces this.
4. DO NOT add an external network call. The project is deliberately offline.
5. Do not set up comparisons against commercial software (SnapGene, Geneious) and do not decompile closed
   binaries.
6. DNA/primer sequences are not written to localStorage; the panel tests verify this, do not relax the rule.
7. Do not implement a large architectural change yourself; propose it and ask me.

## The audit I want you to do

### A. Set up the base and run everything

* `.venv\Scripts\python.exe -m pytest -q` (expected: 1378 passed, 4–7 minutes). If the number does not match,
  explain the difference.
* List which tests were skipped and why.
* Run every .js file under applications/web/static through a syntax check with `node --check`.

### B. Test the claims one by one (this is the real work)

For each item below, do your own independent verification; look at what the code does, not at what it says.

1. **Is the evidence card honest?** Run the server, submit at least 6 jobs from different tools
   (POST /api/jobs, response 201), and when they finish fetch the card with GET /api/jobs/<id>/evidence. Verify
   that the cross-checked / reference-only value of the verification.status field really reflects whether the
   independent engine ran for that job. Expected: reference-only for native.restriction and
   native.conservation jobs, cross-checked for the others. If you find a case where the card says "agrees"
   while no comparison was made, that is a CRITICAL finding.
2. **Are the numbers correct?** Run `.venv\Scripts\python.exe -X utf8 tools/make_poster_pack.py` and compare
   the table under reports/poster/ against the numbers in README.md and against your own counts
   (15 tools, 844 frozen expectations, 13 golden files, 1378 tests, 23 EMBOSS cases, 13/15 live cross-checks).
   If a number is inflated, find it.
3. **Do the independent references really run?** For at least three tools (for example native.primer,
   native.pcr, native.sanger) call the reference yourself (Biopython MeltingTemp.Tm_NN, pydna Anneal/pcr,
   Bio.SeqIO 'abi') and compare against the result LocalBench gives. Check whether the tolerances (such as
   0.05 °C) actually hold.
4. **Are the golden files real?** Pick two of the files under references/golden/native and verify that the
   expectations inside them can still be produced with today's library versions (the scripts that produce the
   files are named tools/make_*_golden.py).
5. **Is the offline claim real?** Scan the repository for network calls (socket, urllib, requests, http.client,
   fetch, XMLHttpRequest, http(s):// literals) and show that inside engine/ and applications/ there is not a
   single path that could send user data out. If there is, give its exact location.
   (Expected: no path other than the server's own listener and the tests' localhost calls.)
6. **Is the privacy claim real?** Check by running what the interface writes to localStorage (the panel tests do
   this, but look yourself, in a browser or with node). If sequence data leaks, that is a CRITICAL finding.
7. **Is input validation solid?** Deliberately send malformed input: an empty sequence, a 5 MB sequence, a
   protein instead of DNA, IUPAC ambiguity letters, very large parameters, a double click at the same time, a
   wrong Origin header, a missing Content-Type, a path traversal attempt. Expected: an understandable error
   (400/422/503), no crash, the server stays up. If it crashes or returns 500, that is a finding.
8. **Is the licence boundary solid?** Verify that tests/test_license_boundary.py really does its job by
   deliberately adding a primer3 import inside engine/, seeing the test go red, and then reverting it.

### C. Pre-release gate check

1. **There is no LICENSE file.** If the repository is going to be released publicly, a licence is mandatory.
   ASK me (the project owner) which licence I want; do not choose on your own. Briefly explain the options and
   their consequences (e.g. MIT: most permissive, attribution is enough; Apache-2.0: has a patent clause;
   GPL-3: derivative works stay open; options like CC-BY-NC are not suitable for code).
2. **Leak check.** Go through the git ls-files output and look for personal data, email addresses, API keys,
   passwords, local machine paths, databases with unclear licensing or data derived from commercial software
   that may have entered the repository. List what you find. (My email address and my personal information
   must not be written anywhere, to any external service.)
3. **Is the licence record complete?** Sample-check whether each component in THIRD_PARTY_NOTICES.md is
   actually used and whether its licence is stated correctly. Say so if a component is missing.
4. **Are the documents honest?** Audit the claims in README.md, PROJECT_OVERVIEW.md, VALIDATION_REPORT.md and
   reports/poster/dogruluk-tablosu.md against the code. Look in particular at whether the "limitations"
   sections really state the gaps. If you find exaggeration, propose a correction.
5. **Portable package.** `.venv\Scripts\python.exe -X utf8 tools/build_full_portable.py` (about 10 minutes,
   produces a ~538 MB zip). During generation an audit step looks for personal data and databases with unclear
   licensing; if it finds anything the package is not produced. Then unzip the package into a separate folder,
   run `python\python.exe -s tools\portable_check.py` (expected: 8/8 components), start the server from inside
   the package on a different port and run at least one job.

### D. Report

At the end, give me the following:

* Findings: classified as Critical / Important / Minor, each with file:line and reproduction steps.
* Verified claims: which claim you tested how, with a summary of the command and output.
* Is it ready for release: yes/no, and if no, the items that must be closed.
* The release steps you recommend (after LICENSE is added): merging the branch into main, a GitHub Release with
  the portable package uploaded as an asset, the repository description and topic labels.

Do not carry out the merge and release steps without MY approval. Audit first, report, then ask.
```
