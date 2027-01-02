# Backlog — what is left from the 2026-12-06 round

Priority: P0 > P1 > P2 > P3. The "Decision" label means the product owner's (İbrahim's) decision is required.

## P0 — files
- [ ] Large files: the preview currently sends the whole file in a single POST (20 MB limit, base64). Streaming/chunked reading is needed above 20 MB.
- [ ] An EMBL and GFF3 reader (OpenCloning accepts EMBL as well).
- [ ] cp1254 (Windows Turkish) headers are read as Latin-1 and a warning is raised; an encoding choice could be offered in the interface.
- [ ] The SnapGene package type names come from community documentation; they were not verified against real (permitted, openly licensed) example files.
- [ ] A type choice in the preview for ambiguous records (<20 letters, ACGT only) — at the moment none is selected by default.

## P1 — evidence / project
- [ ] There is no second reference for `iep` and `pepinfo` (pI is deliberately absent). An independent Kyte-Doolittle calculation could be added for pepinfo hydropathy.
- [ ] Project file: for structure entities, embedding the coordinate file in the project / keeping it by reference.
- [ ] When a project is opened the evidence records are not attached to the cards (they are preserved in the file, but there is no separate list in the interface).
- [ ] OpenCloning: the TextFileSequence + ManuallyTypedSource combination passes the official pydantic model; **opening it in the OpenCloning application itself was not tested**. Carrying the source file information with UploadedFileSource should be considered.
- [ ] A test of the evidence schema with a JSON Schema validator (the jsonschema package) — at the moment there is a Python reflection + field equality test.

## P2 — protein-first expansion
- [ ] Structure ↔ sequence mapping (Mol* selection events ↔ workbench selection).
- [ ] Multiple alignment visualisation (see `library/PROTEIN_COVERAGE.md`).
- [ ] Domain/motif annotation (`fuzzpro` first; PROSITE data is not added without a licence review).
- [ ] An evaluation of SeqViz: the existing DNA view is kept; the licence and the bundle size have not been checked.
- [ ] Mol*: theming (light/dark) and harmony with the LocalBench colours; the first load takes ~6.4 s (this machine) — a cache/pre-warm option.
- [ ] A licence inventory of the sub-dependencies bundled inside Mol* (Decision: before it enters distribution).

## P3 — verification and modularity
- [ ] A second reference for the cloning functions via pydna / the OpenCloning backend (after a licence + dependency tree check).
- [ ] CI (branch `gece/2026-12-02-ci-pytest`, PR #1) does not include the new tests on this branch or Biopython; it must be updated when they are merged.
- [ ] There is no conflict with `gece/2026-12-04-protparam-xcheck` (PR #2), but the two separate MW cross-checks should be merged.
- [ ] Linux/macOS, Python 3.12+ and other browsers (only the Claude desktop browser panel was tried) were not tested.
- [x] `research/state.db` was tracked in git and changed on every test run — resolved: the tests write to a separate file through `REA_STATE_DB` (23 Dec 2026) and the database moved to `var/state.db`, a path git never tracks.

## Road map — the MCP interface (NOT installed in this round)
A local MCP server that opens the LocalBench engine to agents: `list_tools`, `preview_file`, `run_analysis` (returns
a job + an evidence record), `get_evidence`, `export_project`, `export_opencloning`. Rules: 127.0.0.1/stdio only,
file access limited to the folder the user chose, no paid calls, every result with a `localbench.evidence` record.
The MCP design of REA (morluto/rea) (reference by evidence id, pagination) can be taken as a model; see
`tools/rea/README.md`.

## Awaiting a decision (product strategy — not settled)
- **Decision:** Pricing: the "the whole workflow is free" principle stands; whether there will be a paid tier is undecided.
- **Decision:** Scope: protein first (the 2026-11-30 decision) + cloning second; OpenCloning compatibility is an exchange format only.
- **Decision:** Including the EMBOSS (GPL-2) binaries in the package.
