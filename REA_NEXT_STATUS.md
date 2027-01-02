# REA_NEXT_STATUS — 2026-12-06

Branch: `gece/2026-12-06-rea-next` (base: `main` e7d5182). `main` and the 7 December demo release were
**not changed**. No push / PR / paid call was made. The other branches
(`gece/2026-12-02-ci-pytest`, `gece/2026-12-04-protparam-xcheck`) were not touched.

## 0. Starting point
- Repository: a single commit (`LocalBench ilk yükleme`), the working tree clean. Initial test run:
  **65 passed / 0 failed** (25 s).
- The difference between the task order and the repository: the **Primer3, "Molecular Workbench",
  "Research Canvas"** mentioned in the order are not in this repository. What exists: EMBOSS 6.6.0
  (pepstats, iep, pepinfo, needle, water), the "Living Laboratory" interface (bench + canvas, Adaptive
  Focus = `F.op`). Since there is no Primer3 work, it was not touched; the EMBOSS golden tests were
  preserved.
- `D:\rea-main.zip` = **REA: Reverse Engineer Anything** (morluto/rea, MIT, v7.0.0). Not bioinformatics
  but a reverse-engineering tool for agents. It was used for the evidence-record design, not embedded
  into the product; the CLI/MCP could not be installed (no dist, it needs Node ≥24.22.1, the machine has
  24.13.0). Details: `tools/rea/README.md`.

## P0 — A safe file experience ✅
Bugs found and fixed (Python + browser):
1. The Turkish dotless **'ı'** was becoming **'I'** under `upper()` → an invalid letter was silently
   turning into a valid residue. ASCII-only uppercasing.
2. Old Mac **CR** line endings were merging lines (`>x\rACGT` became a header). Normalised.
3. On the Python side a **UTF-8 BOM** was breaking the FASTA.
4. In multi-record FASTA the browser was **silently dropping empty records** → they are now shown as an
   error in the preview.
5. (Pre-existing) on Windows `os.replace` gave "Access is denied" while reading `job.json` → a finished
   job looked **"failed"** (with a frequency of roughly 1 in 3 over the full suite). A retry was added;
   5/5 full runs clean.

New: `engine/localbench/formats.py` — FASTA (multi-record, a duplicate header → `ad__2`,
empty/corrupt/leading text, the DNA/RNA/protein/**ambiguous** distinction), GenBank reading/writing
(stdlib), SnapGene `.dna` (Biopython read-only + a bounds-checked packet walker), binary-file detection.
Every import/export returns a **preserved / unsupported / unknown / lost** report and the SHA-256 of the
original file; the original file is never written to. Interface: dropping a file opens a preview window
(record selection, Turkish warnings, a field report).

## P1 — The evidence and project layer ✅
- `localbench.evidence` 1.0 (`engine/localbench/evidence.py`, `schemas/evidence-1.0.schema.json`):
  tool/version, input sha256, parameters, results with units, warnings, limitations, unknowns,
  verification state, source. A content-based `evidence_id`. States: `cross-checked` / `disagreement` /
  `reference-only` / `not-run`. Nothing can be called "verified" with a check that was not executed
  (the schema rejects it); build-time golden tests are written only as context.
- `localbench.project` 1.0 (`project.py`, `schemas/project-1.0.schema.json`): DNA/RNA/protein/structure
  entities, evidence, links, `extensions`. `loads(dumps(p)) == p` (lossless including proteins, tested).
- The OpenCloning adapter (`adapters/opencloning.py`, schema 2.0.1): DNA ⇄ TextFileSequence(GenBank);
  unknown source/primer/sequence types are stored as they are and written back; protein/evidence are
  reported as "lost". The export **passed the official opencloning-linkml 2.0.1 pydantic model** (in a
  separate virtual environment). Opening it in the OpenCloning application was not tested.
- End to end: `pepstats` (protein) and `needle`/`water` (DNA) → the evidence card in the interface, in a
  block separate from the scientific result; `GET /api/jobs/<id>/evidence`. Tried in the browser: both
  cards read "bağımsız kontrol: uyumlu" (independent check: in agreement).

## P2 — Protein-first expansion (a small prototype) ✅
- The coverage/gap ordering: `library/PROTEIN_COVERAGE.md`.
- Mol* 5.13.1: loaded only when a structure is opened, from local files and not from the network
  (`tools/fetch_molstar.py`, sha512 pinned, git-ignored). PDB/mmCIF metadata, opening chain sequences on
  the bench. A confidence measure **only** if there is a ModelCIF `_ma_qa_metric` declaration (together
  with its meaning); a PDB B-factor is never shown as confidence. No structure prediction. SeqViz:
  deferred, the existing view kept.

## P3 — Validation ✅ (limited in scope)
A second reference, Biopython 1.85: pepstats MW (relative tol. 1e-3; measured difference 1.0e-5) and
residue counts (exact), the needle/water score (absolute tol. 0.05; 5/5 exactly equal), GenBank reading.
pI was deliberately not compared (different pK sets). TR/EN locale, Unicode file name, cp1254 header and
Windows line-ending tests were added.

## Changed files
Changed: `.gitignore`, `AGENTS.md`, `CLAUDE.md`, `applications/web/server.py`, `static/app.css`,
`static/app.js` (4 hooks), `static/index.html`, `static/seqtools.js`, `engine/localbench/fsutil.py`,
`jobs.py`, `seqio.py`, `sources/LOCK.json`.
New: `engine/localbench/{formats,structure,evidence,crosscheck,project}.py`,
`engine/localbench/adapters/`, `engine/localbench/schemas/`, `applications/web/static/labkit.js`,
`tests/test_{files_p0,evidence_project,structure_server,locale_unicode}.py`, `tests/fixtures/`
(synthetic), `tools/fetch_molstar.py`, `tools/rea/README.md`, `validation/bench_next.py`,
`validation/results/bench_next.json`, `THIRD_PARTY_NOTICES.md`, `library/PROTEIN_COVERAGE.md`,
`library/BACKLOG_NEXT.md`, `requirements-dev.txt`.

## Test commands and results
| Command | Result |
|---|---|
| `.venv\Scripts\python.exe -m pytest` | **115 passed, 0 failed, 1 skipped** (23 s) |
| `$env:REA_OC_PYTHON="<a python with opencloning-linkml 2.0.1 installed>"; .venv\Scripts\python.exe -m pytest` | **116 passed** |
| A run with Biopython blocked (core independence) | 109 passed, 7 skipped |
| The starting point (`main`) | 65 passed |
| Stability: the full suite 5 times in a row | 5/5 clean |

Could not be tested: Linux/macOS, Python ≠ 3.11.9, Chrome/Edge/Firefox (only the Claude desktop browser
panel), the OpenCloning application itself, real SnapGene files (synthetic ones only), GitHub Actions CI.

## Performance (measured; this machine = the target: Win10 19045, 16 GB, i7-4702HQ, Quadro K1100M / HD 4600)
`validation/results/bench_next.json` (with tracemalloc on, the best of 3 repetitions): a 10 MB/1000-record
FASTA preview 725 ms (peak 20 MiB); a 200 kb GenBank with 1000 features 206 ms; a project round trip
236 ms; an OpenCloning round trip 722 ms; the Biopython needle cross-check 4.8 ms. The first Mol* opening
(a 5 MB script + a synthetic structure) **6.4 s** in the browser panel, a single measurement.
Not measured: browser memory use, Mol* drawing speed on large structures (>10⁵ atoms).

## Licence records
`THIRD_PARTY_NOTICES.md` and `sources/LOCK.json`: EMBOSS GPL-2 (a separate process ≠ a guarantee of
compliance), Biopython (the Biopython License/BSD-3), NumPy, Mol* MIT (the embedded sub-dependencies were
not audited), OpenCloning_LinkML MIT (validation only), REA MIT (a source of ideas, no code). pydna and
SeqViz were not used and their licences were not checked.

## Remaining backlog
`library/BACKLOG_NEXT.md` (including the MCP roadmap; MCP was not set up in this round).

## Product decisions that are not settled (marked separately)
- **Decision:** pricing / a paid tier — not determined; in this round the whole flow is free and local.
- **Decision:** including the EMBOSS binaries in the package (GPL-2).
- **Decision:** distributing the Mol* package before its sub-dependency inventory is complete.
- **Decision:** scope — protein first; cloning only at the level of the OpenCloning exchange format.
