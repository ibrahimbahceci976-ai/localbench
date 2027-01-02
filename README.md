# LocalBench — Bioinformatics for Everyone

A fully **offline**, CPU-only molecular biology workbench: plasmid maps, restriction and cloning planning,
primer design and quality control, PCR / Gibson / Golden Gate assembly, Sanger trace reading, alignment,
local BLAST and protein analysis — all on your own computer.

The server listens on `127.0.0.1` only, no sequence ever leaves the machine, and no cloud service or paid API
is used. This is not a preference, it is **a rule of the architecture**: there is not a single code path that
makes a network call.

> Final-year project. All of the code is in this repository; the established software that produces the
> scientific results (EMBOSS, Biopython, pydna, Primer3, BLAST+) is run unmodified and its results are
> re-measured against an independent reference **on every run**.

![The LocalBench workbench: four places in the top row, above the open document only the tools that apply to that document, two analysis results below](docs/img/tezgah.jpg)

The row above the open document shows the tools that **apply to that document**: with a protein open there is
no plasmid map on screen, with DNA open there is no `pepstats`. The top row carries only four places —
Home, Bench, Canvas, Inventory. What belongs where is explained in the [Interface](#interface) section.

![Evidence cards of two results side by side: "independent check: agrees" on the left, "no second check · reference engine only" on the right](docs/img/kanit-karti.jpg)

Every result has an evidence card underneath it, and it **states exactly how much of it was verified**. Above,
the `pepstats` result on the left was compared against an independent engine and agreed; for `iep` on the
right there is no second engine to compare against, and the card says exactly that — "reference engine only".
An unverified number is never shown as if it were verified, anywhere.

## Measured status

| | |
|---|---|
| Our own tools | **15** (`native.*`) |
| EMBOSS transition tools | **5** (`pepstats`, `iep`, `pepinfo`, `needle`, `water`) |
| Frozen expectations (golden) | **844**, across 13 files |
| EMBOSS comparison cases | **23** |
| Automated tests | **1378** (`pytest -q`, all passing) |
| Tools compared against an independent engine on every job | **13 / 15** |
| External network calls | **0** |

These numbers are not written by hand: `tools/make_poster_pack.py` reads and measures the repository and
writes them under [`reports/poster/`](reports/poster/). Tool-by-tool accuracy table:
[`reports/poster/dogruluk-tablosu.md`](reports/poster/dogruluk-tablosu.md).

## The evidence card — the backbone of the project

Every job result comes back with an **evidence card** (`GET /api/jobs/<id>/evidence`). The card is not a seal of
approval; it carries the **outcome** of the comparison:

* `verification.status = cross-checked` → the independent engine really did run for this job and the results
  agreed.
* `verification.status = reference-only` → the independent engine did not run for this job; the comparison
  exists only in a frozen expectation file. The card writes this as `executed: false` and does not present it
  as agreement.

The five-stage chain, as actually executed: [`reports/poster/kanit-zinciri.md`](reports/poster/kanit-zinciri.md).

Which tool is measured against which independent reference (summary):

| Tool | Independent reference |
|---|---|
| Primer design, primer QC, mutagenesis | Biopython `MeltingTemp.Tm_NN` (within 0.05 °C), primer3 2.4.0 |
| PCR, Gibson, Golden Gate, ligation | pydna 5.5.7 (`Anneal`, `Assembly`, `restriction_ligation_assembly`) |
| Restriction map | `Bio.Restriction` (Biopython 1.85) |
| ORF, codon, accession, Sanger | Biopython 1.85 (`translate`, `SeqIO` `abi`/`genbank`/`swiss`) |
| Multiple alignment | `Bio.Align.PairwiseAligner` (every leaf pair) |
| Conservation | Jalview 2.11.5.3 (`jalview.analysis.Conservation`) |
| Structure superposition | PyMOL open-source 3.1.0 (headless) |
| Protein tools | EMBOSS 6.6.0 official binaries |
| Local BLAST | the BLAST+ reference implementation itself |

No comparison against commercial software (SnapGene, Geneious) **was set up**: comparisons are made only with
open-source tools. Rationale: [`library/adr/`](library/adr/).

## Interface

Single page, vanilla JavaScript, no build step. Every section works in both **Guided** and **Expert** mode, and
both use the same API.

The interface separates three things, because putting them all in a single row of buttons produced eighteen
identical-looking buttons:

**Places** — the four screens you navigate to and stay in, in the top row:

> Home · Bench · Canvas · Inventory

**Tools** — they operate on the open document, so they are meaningless without one; their place is the tool row
above the bench. The bench shows **only the tools that apply to that document**: with DNA open there is a
plasmid map and no `pepstats`, with a protein open the reverse holds. You do not go looking for which tool you
can use; the bench tells you.

> DNA: Map · PCR / Assembly · Mutagenesis · Primer QC · Codon · Sanger · Convert
> Protein: Profile · pI · Scan
> Both: Pairwise align (needle/water) · Multiple align · BLAST · Trim · Canvas

**Areas** — they take their input on their own screen and do not look at the open document; they are opened from
Home:

> Cut-and-paste cloning · Compare · Accession check · Lab calculations ·
> Structure superposition · Protein conservation · Protocol

[`tests/test_bench_layout.py`](tests/test_bench_layout.py) enforces this separation: the test fails if a tool is
added to the top row, if a tool points at a view that does not exist, or if a view cannot be reached from
anywhere.

Privacy rule: DNA and primer sequences stay in browser memory and are **never written** to `localStorage`; only
view preferences (active tool, density, colour scheme and the like) and tool parameters that carry no sequence
(threshold, cycle count, chain id and the like) are kept there. Every parameter that takes a sequence — structure,
alignment, template DNA, `new_bases` in mutagenesis — counts as input and never reaches persistent storage. The
consequence is plain: when you reload the page the open documents and the inputs you pasted are gone, while the
jobs remain on the server. The Protocol view is the single exception; the sequence there is held in
`sessionStorage`, which is cleared when the browser session ends, and the panel itself says so. The rule is
enforced by tests: [`tests/test_app_storage.py`](tests/test_app_storage.py) runs the real `app.js` against a fake
storage and reads back what was written, and the panels have their own tests doing the same; a sequence left
behind by an older version is deleted while the page is loading.

## Installation and running

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt   # pytest + Biopython
.venv\Scripts\python.exe -m pip install -r requirements-lib.txt   # cloning/primer tools (optional)
.venv\Scripts\python.exe applications/web/server.py
```

Then open http://127.0.0.1:8770 (or `LocalBench.bat`).

The server uses only the standard library. Scientific libraries (Biopython, pydna, primer3-py, DNA Chisel,
PyMOL …) are imported only when the relevant tool is called; if one is not installed, that tool reports
`unavailable` and returns HTTP 503, and the server keeps running.

The EMBOSS binaries are not in the repository because of their size; to rebuild them:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/msys.ps1 "bash tools/build_emboss.sh"
```

Source versions are pinned with sha256 in `sources/LOCK.json`.

### Portable package, no installation required

```powershell
.venv\Scripts\python.exe -X utf8 tools/build_full_portable.py
```

Produces `exports/LocalBench_tasinabilir_tam.zip`: embedded Python 3.11, all scientific libraries, the EMBOSS
binaries and sample data. On another Windows machine it is enough to unzip it and run `LocalBench.bat`.
The package tests itself: `python\python.exe -s tools\portable_check.py` → a component-by-component report.
Package generation checks that no personal data and no database with unclear licensing leaked into it, and
stops if it finds anything.

## Tests

```powershell
.venv\Scripts\python.exe -m pytest          # 1378 tests, 4–7 minutes (depending on machine load)
.venv\Scripts\python.exe -m pytest tests/test_native_primer.py -q
```

The tests cover three layers at once: the engine (against golden files), the HTTP API (against a real server)
and the panel JavaScript (loading the real panel source with Node; skipped if Node is missing).
`tests/test_license_boundary.py` prevents GPL-licensed modules from leaking into `engine/` and `applications/`.

## Folder layout

| Folder | Contents |
|---|---|
| `engine/localbench` | Engine: job manager, tool registry, evidence card, cross-check, CLI |
| `engine/localbench/native` | Our own 15 tools (`base.py` defines the tool contract) |
| `applications/web` | Server (stdlib only) and interface |
| `tests` | 1378 pytest tests |
| `references/golden` | Frozen expectations (golden outputs) |
| `reports/poster` | Accuracy table and evidence chain measured from the repository |
| `library/adr` | Architecture decision records (why it was built this way) |
| `tools` | Packaging, golden-set generation, poster pack, EMBOSS build |
| `examples` | Ready-made data sets for the supervisor to try |

Not included in the repository: `.venv`, `toolchains`, `sources/emboss`, `references/emboss-*`, `exports`,
`applications/jobs`.

## Limitations (stated plainly)

* Most of the scientific algorithms are not ours; they belong to EMBOSS, Biopython, pydna, Primer3 and BLAST+.
  Our contribution is the layer of **reliable integration, independent verification and usability**.
* For the restriction map and conservation tools the independent engine does not run on every job; their cards
  say so.
* pLannotate (automatic plasmid annotation) was installed and verified. It is **not** in the **basic** portable
  package; it **is** in the **full** portable package, where, as GPL-3 requires, it travels together with the
  licence text and the corresponding source archive. Of the four search databases only the two that are openly
  licensed (Swiss-Prot CC BY 4.0, Rfam CC0) are in the package; the SnapGene and FPbase compilations, whose
  licensing is not stated, were left out, so annotation finds fewer features than a full installation would.
  Rationale for the distribution decision: [`ADR-005`](library/adr/ADR-005-plannotate-gpl3-dagitim-karari.md).
* The accession tools **connect to no address at all**; they do format checking, download planning and checking
  of an already-downloaded record ([`ADR-004`](library/adr/ADR-004-accession-kayit-masasi-canli-getirme-yok.md)).
* Expert assessment of biological correctness is a separate job and is outside the scope of the tables in this
  repository.
* The reference build and the package were verified on Windows x64; a Linux container recipe is ready but has
  not been run.

## Licence and sources

LocalBench's **own** source code is released under the [MIT Licence](LICENSE).

This covers only the code written in this repository. Third-party components that are used alongside it or
packaged with it remain under their own licences, and some of those are copyleft (EMBOSS GPL-2.0, primer3-py
GPL-2.0-or-later, pLannotate and DIAMOND GPL-3.0). If a distribution package contains one of these components,
it must also carry that component's licence text and source obligations; MIT does not remove those
obligations. Details and per-component status:
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
Scientific basis and bibliography: [`SCIENTIFIC_GUIDE.md`](SCIENTIFIC_GUIDE.md).
Validation report: [`VALIDATION_REPORT.md`](VALIDATION_REPORT.md).
Architecture: [`library/ARCHITECTURE.md`](library/ARCHITECTURE.md).
