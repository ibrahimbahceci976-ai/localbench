# LocalBench — Agent Instructions

## Project summary
A locally running, CPU-only protein bioinformatics platform (final-year project). EMBOSS 6.6.0 is the reference
backend (pepstats, iep, pepinfo, needle, water). Python (standard library only; for development: pytest).
- `engine/localbench`: jobs (`jobs.py`), backend (`backends/emboss.py`), registry (`registry/`), research (`research/`), CLI (`cli.py`)
- `engine/localbench`: file reading + field report (`formats.py`), structure metadata (`structure.py`), evidence record (`evidence.py`, `schemas/`), second reference (`crosscheck.py`), project (`project.py`), OpenCloning (`adapters/opencloning.py`)
- `applications/web`: web server (Guided + Expert, one API), 127.0.0.1 only
- `references/golden`: golden outputs for verification; `validation/`: comparison/benchmark

## Commands
- Setup: `python -m venv .venv` ; `.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` (pytest + optional Biopython 1.85)
- Mol* (optional structure viewer, git-ignored): `.venv\Scripts\python.exe tools/fetch_molstar.py`
- Optional DNA/cloning libraries (pydna, primer3-py, DNA Chisel, DNA Features Viewer, bcbio-gff): `.venv\Scripts\python.exe -m pip install -r requirements-lib.txt`; map viewer SeqViz: `.venv\Scripts\python.exe tools/fetch_seqviz.py`. SeqViz can reach out to Google Fonts/NCBI on its own: it is opened only through `labkit.js` `drawSeqMap` (never call `Viewer` directly); the server CSP is the second wall. The full editor Open Vector Editor: `tools/fetch_ove.py` (only `drawSeqEditor`). The OpenCloning backend lives in a separate environment: `requirements-opencloning.txt` (`.venv-oc`, Python 3.13; on Windows `edlib` is built first with `tools/build_edlib_windows.py`; `PYTHONUTF8=1`). pLannotate (GPL-3.0) in a separate environment: `python tools/setup_plannotate.py` installs it (`toolchains/plannotate`, ~1.3 GB), `toolchains\plannotate\venv\Scripts\python.exe tools/plannotate_win.py INPUT.fa OUTPUT_FOLDER` runs it. Evidence that they work: `tests/test_third_party_libs.py`; licences: `THIRD_PARTY_NOTICES.md` (primer3-py GPL-2.0+: a decision is required before distribution)
- Tests: `.venv\Scripts\python.exe -m pytest` (2026-12-28: **1378 tests, all pass, 0 skipped**, 233–422 s (varies with load). On this machine `.venv-oc` and `toolchains/plannotate` are installed, so the OpenCloning/pLannotate tests run too; on a machine without them they skip themselves and the count drops)
- CI: `.github/workflows/testler.yml` — two jobs on every PR: without EMBOSS (fast, EMBOSS tests are skipped) and with EMBOSS 6.6.0 built from the official source (the golden comparisons run there). The OpenCloning/pLannotate tests are skipped in CI.
- Full portable package (every component included, no installation needed on the target machine): `.venv\Scripts\python.exe tools/build_full_portable.py` → `exports/LocalBench_tasinabilir_tam.zip`; `Bilesen-Kontrol.bat` in the package = `tools/portable_check.py` (runs every component and compares it against an independent expectation)
- Native tools (`engine/localbench/native`, standard library): `native.superpose` (PyMOL 3.1.0 oracle), `native.conservation` (Jalview 2.11.5.3 oracle); golden: `references/golden/native`, report: `reports/NATIVE_TOOLS.md`. Golden files are never silently regenerated. Interface: `applications/web/static/nativetools.js`; opened from the "structure and alignment tools" shortcuts on the Launcher (it does not look at the open document, it takes its own files).
- Run: `.venv\Scripts\python.exe applications/web/server.py` → http://127.0.0.1:8770
- CLI: `PYTHONPATH=engine`, then `python -m localbench.cli status`
- The EMBOSS binaries are not in the repository; to build them: `tools/msys.ps1 "bash tools/build_emboss.sh"`

## Rules
- Never write to `main` directly. Night work happens on a `gece/<date>-<topic>` branch.
- Small, reversible changes; the tests are run on every change.
- A secret key is never committed (`ABLITERATION_API_KEY` is an environment variable only). `.env*` is in the ignore list.
- A pull request is opened, not merged.
- `paid_calls_enabled` is not changed; no paid API call is made.
- `baselines/` is write-once/read-only; do not touch it.
- No file over 100 MB and no toolchain/build output is committed.

## Domain rules
If a biological calculation (Tm, GC, pI, restriction sites, alignment scores and so on) changes, a note comparing it
with the EMBOSS reference output (golden) is added to the pull request description; golden files are never silently
regenerated.
