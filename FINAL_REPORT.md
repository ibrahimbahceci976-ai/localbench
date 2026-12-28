# LocalBench — Final Report (session 2026-11-18)

## 1. What was completed

| # | Deliverable | Status | Where |
|---|---|---|---|
| 1 | Working local application (Guided + Expert, one API) | **Done** | `applications/web`, `LocalBench.bat` |
| 2 | EMBOSS reference environment | **Done** — EMBOSS 6.6.0 from the official tarball, built in project-local MSYS2, 1 documented platform patch | `references/emboss-6.6.0`, `tools/build_emboss.sh`, `references/emboss-patches` |
| 3 | Five integrated protein tools | **Reference backend: done (5/5). Independent implementations: not started (blocked on spend approval)** | `reports/EMBOSS_VALIDATION.md` |
| 4 | Source-preserving research library | Done (sources pinned + sha256, write-once golden/baselines, findings, failed approaches) | `sources/LOCK.json`, `library/`, `research/state.db` |
| 5 | Abliteration API integration ready for approved use | Done (client, budget gates, dry-run requests for 5 tools); **no call sent** | `engine/localbench/research`, `research/emboss.*/calls` |
| 6 | Resume / checkpoints | Done (per-tool 10-stage pipeline in DB + atomic JSON, `PROJECT_STATUS.md`, state backups) | `engine/localbench/checkpoint.py`, `checkpoints/`, `tools/backup.py` |
| 7 | Guided and Expert interface | Done; switching modes keeps inputs/params | `applications/web/static/index.html` |
| 8 | Validation and benchmark reports | Done | `reports/EMBOSS_VALIDATION.md`, `reports/BENCHMARK.md`, `reports/galaxy_crosscheck.json` |
| 9 | Galaxy architecture investigation + XML importer prototype | Done | `library/ARCHITECTURE.md`, `engine/localbench/registry/galaxy.py` |
| 10 | Reusable tool integration framework | Done (ToolSpec, ACD parser, Galaxy importer, catalog, backend, parsers, harness) | `engine/localbench/registry`, `validation/compare_impl.py` |
| 11 | Installation and launch instructions | Done | `README.md` |
| 12 | Project status and limitations | Done | `PROJECT_STATUS.md`, this file |

Also: EMBOSS protein-application inventory (41 apps, dependencies) — `library/emboss_protein_inventory.md`;
SequenceLab registered read-only (baseline verified unchanged) — `baselines/sequencelab/EXTERNAL_MANIFEST.json`.

## 2. What was tested (all executed in this session)

* `pytest`: **40 passed** — 23 golden regression cases (re-run vs stored reference, identical), parsers on
  known values, Guided = Expert (same config hash, byte-identical CSV/JSON/HTML/ZIP, incl. alignments),
  input/parameter validation (bad residues, out-of-range, unknown params, path-like data files), timeout,
  alignment memory guard, HTTP API round trip, ACD parser, Galaxy importer, budget gates (send refused
  without switch / approval / remaining budget), conservative spend accounting, checkpoint resume,
  write-once baselines, validation-harness negative and positive cases.
* Golden generator re-run: 23/23 reproduced.
* Upstream cross-check against Galaxy tools-iuc expectations (EMBOSS 5.0): alignment scores identical.
* Browser checks: guided iep flow, expert iep/pepinfo/needle, mode switch, exports, narrow (375 px) layout,
  no console errors.

## 3. Which tools are verified

| Tool | Reference backend | Independent implementation |
|---|---|---|
| pepstats | verified (6 golden cases; ubiquitin MW = ExPASy 8564.84) | not started |
| iep | verified (5 cases) — `-report` toggle semantics not modelled | not started |
| pepinfo | verified (3 cases) — `hwindow` max = sequence length not enforced by LocalBench | not started |
| needle | verified (5 cases; score matches Galaxy test) | not started |
| water | verified (4 cases; score matches Galaxy test) | not started |

Nothing approximate is presented as reference-equivalent: every number in the UI comes from the EMBOSS
reference binaries.

## 4. Not completed

* **Phase 5 independent implementations** (Abliteration reverse engineering → baseline → validation → fixes)
  for all five tools: blocked. Requires (a) `ABLITERATION_API_KEY`, (b) your approval of the initial spend.
  Dry-run requests are prepared (9.2k–13.5k prompt tokens each, `max_tokens` 16k).
* WSL/Linux EMBOSS: WSL is not installed; installing it is a system change (not done). MSYS2 used instead.
* SequenceLab is registered but not yet exposed in the LocalBench UI (planned; project left untouched).
* Galaxy importer is a prototype: Cheetah templates not executed; `<conditional>`/`<repeat>` flattened.

## 5. Scientific limitations

* ACD expression evaluation is partial (only `@($(acdprotein)?a:b)`); other expressions are listed per
  parameter as unsupported (pepinfo `hwindow` max, iep `outfile` nullok/nulldefault, `failrange`, …).
* Graph output only as EMBOSS data files (no PNG/PS drivers in this build); the UI draws them.
* Defaults are curated for protein input; needle/water nucleotide use is possible but not curated.
* EMBOSS 6.6.0 vs 5.0 differences: pI (documented pKa change) and a 0.12 Da MW difference whose cause was
  not determined.
* The reference build uses a platform patch (va_list on Windows x64); upstream EMBOSS is unmaintained, so
  results are validated against our own golden set and external spot values, not an upstream test suite.

## 6. API spending

**$0.00.** No Abliteration request was sent. 5 requests prepared (status `not_sent`). Per-tool budget $2
(not approved). Provider facts: no per-request cost field; prices only via authenticated `/v1/models`;
spend limits are monthly org/project limits with admin key and are not documented as hard caps → local,
conservative per-tool enforcement (worst case × 1.25, failed calls counted).

## 7. Disk and RAM

* Disk: ~2.1 GB on D: (`toolchains` 1.13 GB, `sources` 0.65 GB, `references` 0.28 GB, venv 35 MB). C: was
  not used for project files (C: free 15.4 → 15.1 GB during the session; pip cache / system temp).
* RAM: web server ~28 MB; EMBOSS jobs 8–15 MB except alignments (needle 6000×6000 aa: 557 MB, capped at
  40 M cells). Details in `reports/BENCHMARK.md`.

## 8. Next development priorities

1. Approve and run Abliteration research for **pepstats** first (smallest, fully specified by data files),
   validate with `validation/compare_impl.py`, then iep → pepinfo → water → needle.
2. Expose SequenceLab through the registry/job engine (python backend).
3. Evaluate more ACD expressions (sequence-length bounds, toggles) and add the next protein tools from the
   inventory (charge, digest, antigenic).
4. Trim `toolchains/msys64` (gdb only needed for debugging) if disk becomes tight.

## 9. Exact commands to resume

```bash
cd D:/Claude/claude-code/bitirme/LocalBench
```

```bash
PYTHONPATH=engine .venv/Scripts/python.exe -m localbench.cli status
```

```bash
PYTHONPATH=engine .venv/Scripts/python.exe -m localbench.cli resume
```

```bash
.venv/Scripts/python.exe -m pytest
```

```bash
.venv/Scripts/python.exe applications/web/server.py
```

After you approve spending (example for pepstats):

```bash
PYTHONPATH=engine .venv/Scripts/python.exe -m localbench.cli research approve pepstats --by "<your name>"
```

```bash
PYTHONPATH=engine .venv/Scripts/python.exe -m localbench.cli research send pepstats research/emboss.pepstats/calls/001.request.json
```
(requires `ABLITERATION_API_KEY` in the environment and `"paid_calls_enabled": true` in `config/abliteration.json`.
First fetch prices — read-only, not an inference call — and re-run `research prepare <tool>` to get the cost
estimate: `PYTHONPATH=engine .venv/Scripts/python.exe -m localbench.cli research prices`.)
