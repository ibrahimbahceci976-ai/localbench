# Native tools: superposition/RMSD and AMAS conservation

Date: 2026-12-06 · Branch: `gece/2026-12-06-rea-next` · Source: reports and validation evidence under `REA-Research/`.
The new tools use only the Python standard library. No decompiled code and no third-party source code was added
to the product. PyMOL and Jalview were run only as **oracles**, that is during validation, outside the product.

## 1. Features added

| Tool | Id | Method | Validation oracle |
|---|---|---|---|
| Structure superposition + RMSD | `native.superpose` | Horn unit-quaternion least squares, Jacobi eigenvalue solver; PyMOL's `align`/`fit` outlier-rejection loop (distance/RMSD > cutoff) | PyMOL open-source 3.1.0 `_cmd.pyd`, run headless |
| AMAS conservation | `native.conservation` | Livingstone & Barton (1993), 10 physicochemical properties (Taylor 1986) | Jalview 2.11.5.3 `Conservation` class, jar executed |

**Superposition:**
- PDB and mmCIF input is read, only model 1 is used.
- Atom selection: CA, backbone, heavy atoms or all atoms. The chain can be selected.
- Atom matching: residue number + insertion code + atom name, or file order.
- altloc and HETATM are handled (the Ca²⁺ ion is excluded by default). A mutation warning is issued.
- Outputs: rotation and translation, per-pair distance, rejection log, `mobile_superposed.pdb`.
- Degenerate geometry (point, collinear, planar, 2 points, 180°) needs no special fallback path. The quaternion
  method produces no reflection and takes no matrix inverse. The degenerate case is also reported
  (`fitted_shape`) and a warning is shown to the user.

**Conservation:**
- Per column: symbol (`0-9`, `+`, `*`, `-`), score (0-10), conserved properties, gap percentage and identity.
- Gaps may be `-` or `.`. With sequences of different lengths, positions past the end of the shorter sequence
  count as gaps.
- Ambiguous residues are handled as in Jalview. The method note for B, Z, J, O, U, X and `*` is inside the module.

**Infrastructure (parts inspired by UGENE):**
- `localbench.native.registry`: the single place where tools are registered.
- The `NativeTool` contract: `prepare`, `run`, `files`, `evidence_results`, `table`, `estimate_mem_mb`.
- Typed error: `ToolError{code, message, field}`. Codes: `invalid_input`, `invalid_parameter`, `numerical`, `resource`, `internal`.
- Result envelope: `localbench.native-result 1.0.0`.
- `localbench.scheduler.ResourceGate`: CPU slot and memory budget enforcement. A job that could never fit fails
  immediately with a "resource" error instead of waiting.
- `JobManager` uses the same job path. The configuration hash is identical in Guided and Expert mode and also
  covers parameter defaults.
- Export (json/csv/html/zip) and the evidence record (`localbench.evidence`) support the native tools as well.

## 2. Test results
- Total: **388 passed, 1 skipped.** Before the change there were 115 passing and 1 skipped test; all EMBOSS golden
  tests are preserved.
- `tests/test_native_superpose.py`, 145 tests:
  - 111 coordinate cases against PyMOL `fit`.
  - 19 cases against PyMOL `align` for a fractional cutoff.
  - 4 PDB structure cases.
  - Analytic properties: proper rotation, symmetry, minimality.
  - Error types, altloc/HETATM/mutation handling, mmCIF and PDB equivalence.
- `tests/test_native_conservation.py`: **104/104** Jalview cases match exactly. These include the 10 cases from the
  research (10/10 preserved), threshold boundaries, gap boundaries, B/Z/J/O/U/X/* and 40 random alignments.
- `tests/test_native_integration.py`, 13 tests:
  - The registry contract.
  - Job engine: defaults, byte-identical output for the same configuration, typed errors.
  - Resource gate: waiting, rejection, low memory.
  - HTTP endpoints, reproducible JSON/ZIP export.
  - `cross-checked` evidence record via the Biopython SVD cross-check.

## 3. Numerical accuracy

**Superposition**, LocalBench against PyMOL 3.1.0, 129 runs in total:
- |ΔRMSD| at most **8.0e-5 Å**, median 4.0e-8 Å.
- Largest deviation in the transformed coordinates: 9.1e-5 Å.
- The largest differences appear in the case 1000 Å away from the origin. Since PyMOL stores coordinates as
  float32, this is expected.
- The rejection log, that is the number of atoms rejected in each cycle, is identical to PyMOL in every case.

**Conservation:** the symbol strings match exactly (104/104).

**Performance** (Python, single thread):

| Job | Time |
|---|---|
| Superposition, 1 000 atoms | 0.03 s |
| Superposition, 10 000 atoms, 5 cycles | 0.45 s |
| Conservation, 1 000 sequences × 1 000 columns | 0.67 s |

## 4. Deviations found and documented
- **PyMOL 3.1.0 truncates the `fit`/`rms` cutoff to an integer.** In the source it is declared as
  `ExecutiveFit(..., int cutoff, ...)`, while `align` keeps the fractional value. This was also confirmed by
  running it: `fit(cutoff=1.5)` and `fit(cutoff=1.0)` give the same result. LocalBench uses the fractional value
  (`align` semantics). The tests compare the `fit` oracle at PyMOL's effective cutoff and the `align` oracle with
  the fractional cutoff.
- **Jalview's B residue:** the property table has no row for B, and B comes after the standard residues in the
  voting order. As a result, if another residue type sits next to B in a column, all properties count as
  "not conserved" and the score becomes 0. The bytecode (`recordConservation`, `ResidueCount.AAS`) and a
  44-probe experiment confirmed this. The blind model in the research had missed this case (it showed a
  difference in 2/79 random cases). LocalBench behaves compatibly with Jalview and documents it.

## 5. Remaining limitations
- The superposition is a rigid-body superposition. Sequence-based matching (the alignment step of PyMOL's
  `align`) and flexible alignment **were not added**: PyMOL's alignment scoring was not validated.
- Weighted fit was not added, because PyMOL's weighted path was not validated against an oracle.
- The native tools run inside a thread. A running job cannot be killed; cancellation is only effective before it
  starts. Runtime is kept under control by input limits: at most 500 000 atoms, at most 5 000 000 alignment cells.
- `mobile_superposed.pdb` is produced only for PDB input; mmCIF is not written.
- Jalview's "positive only" (posOrNeg) option and the numeric values of the consensus annotation (11/10) were not
  included because they were not validated.
- The independent cross-check for superposition covers only the final fit (Biopython SVD). The rejection loop is
  covered not by that check but by the release validation (PyMOL golden).
- Only the registry and the resource-semaphore idea were taken from UGENE. The plugin architecture and the
  thread-per-job model were deliberately not adopted (they would have been an unnecessary rewrite).

## 6. API

The `/api/tools` list keeps returning the EMBOSS tools as before; the native tools come from a separate endpoint.

| Endpoint | Description |
|---|---|
| `GET /api/tools/native` | ToolSpec + `method`, `references`, `validation`, `interface`. The parameters use the same schema as the EMBOSS tools (`label`, `level`, `default`, `minimum`/`maximum`, `choices`, `help`). |
| `GET /api/native/examples` | Ready-made synthetic inputs: helix, dimer, alignment. |
| `POST /api/jobs` | `{tool:"native.superpose", params:{...}, inputs:{mobile:"<PDB/mmCIF text>", target:"..."}}` or `{tool:"native.conservation", inputs:{alignment:"<aligned FASTA>"}}`. On error it returns 400: `{error, code, field}`. `field` is the name of the field the UI should flag. |
| `GET /api/jobs/<id>` | `results` is the `result` part of the result envelope. For superposition: `rmsd`, `n_atoms`, `n_pairs`, `rejections[]`, `rotation`, `translation`, `pairs[]{mobile,target,distance,kept}`, `fitted_shape`. For conservation: `symbols`, `columns[]{column,symbol,score,conserved_properties,gap_pct,identical}`. Plus `evidence` (the evidence record). |
| `GET /api/jobs/<id>/export/{json,csv,html,zip}` | Byte-identical files for the same configuration. |
| `GET /api/resources` | The state of the resource gate. |
| `GET /api/jobs/<id>/file/<name>` | A single input/output file named in the job's record (e.g. `mobile_superposed.pdb`, `target.cif`, `alignment.fasta`). No other name is served (404). |

Parameter range/type errors are now typed as well: `{"error": "cutoff: must be <= 100.0", "code": "invalid_parameter", "field": "cutoff"}`.

For the Mol* viewer: `mobile_superposed.pdb` is a job output and the `pairs[].distance` field can be used to
colour atoms.

## 7. Reproduction
- The golden files are produced outside the product; PyMOL and Jalview are not LocalBench dependencies. Commands:

```
python -I validation/native/make_golden_superpose.py <REA-Research/validation/pymol>
python -I validation/native/make_golden_conservation.py <jalview-all-2.11.5.3-j1.8.jar> <jdk/bin>
```

- The SHA-256 values of the oracle binaries are stored inside the golden JSON files.
- Sample data is in the `examples/native/` folder. All of it is synthetic and can be regenerated with
  `python -m localbench.native.examples_data <directory>`.

## 8. Interface integration (2026-12-06, second round)

**Added** (`applications/web/static/nativetools.js`, a single module; only 7 small hooks were added to `app.js`,
the visual theme did not change):
- It has its own view: two shortcuts under "structure and alignment tools" on the home screen, two commands in
  the command palette (Ctrl+K). It has no button in the top navigation — because these tools look at the files
  they are given rather than at the open document, they are not bench tools but an area opened from Home (see
  `tests/test_bench_layout.py`).
- Tools are discovered via `GET /api/tools/native`; the forms are generated from the specification. Guided mode:
  basic + standard parameters, Turkish descriptions, the values of hidden advanced settings on a single line.
  Expert mode: all parameters grouped by level, extra KPIs, a raw-result tab, the configuration hash, the English
  error code/text.
- Inputs: file picker, paste, synthetic examples (labelled DEMO). The client-side preview (atom count, chains,
  sequence/column count) is informational only; validation happens on the server. The chain field offers the
  chains in the file as a suggestion list.
- Superposition result: final/initial fit RMSD, pairs used/matched/rejected, cycles; rejection history table;
  atom-pair table (distance bar, sorting, "rejected only"); transformation matrix; transformed PDB download;
  target + transformed structure overlaid in Mol* (the two structures in different colours).
- Conservation result: the alignment grid with the symbol and score bar underneath (Expert: gap %); clicking a
  column shows the conserved properties ("present in all" / "absent in all" / mixed), gap %, identity; a column
  table; a "What do the symbols mean?" explanation (*, +, 0–9, -, the 3 % voting rule, the gap vote). Wide
  alignments are shown in pages of 100 columns.
- Common: job status (queued/running/done/failed/cancelled), cancel while queued, flagging of the error field in
  the form (400 on submit and `error_detail.field` at runtime), resource-limit status (with the gate state),
  Turkish renderings of the warnings (the English text in the `title` attribute), CSV/JSON/HTML/ZIP export, the
  evidence card, a method/validation/limitations section, a list of previous jobs. State is kept in
  `localStorage` (`localbench-native-v1`); job results are re-read from the server.

**Bugs fixed in this round:**
- Native tool warnings were reported twice (`prepare` and `run` parse the same input) → `jobs.py` now
  de-duplicates them while preserving order.
- Parameter range errors (`cutoff=500`) returned a generic 400 without field information →
  `ToolError("invalid_parameter", …, field)`.
- The evidence card showed native jobs' input as "undefined records" → the byte count is shown now (`labkit.js`).
- When `nativetools.js` loaded after `app.js` it was missing from the first render (a race) → it is now loaded
  before `app.js`.
- Interface: the input summary was also cleared when a field error was cleared; the tool tabs overflowed on a
  narrow screen.

**Browser tests** (built-in browser, http://localhost:8771): the examples (helix, dimer, alignment); 5 rejection
cycles with `cutoff=1` (the table and all 30 pairs identical to the API); the dimer B→A chain; an mmCIF target
(RMSD identical to PDB, 1.647294) and an mmCIF mobile structure (PDB download disabled); a custom upload
(different length + B/X); invalid inputs (not FASTA, invalid character, text without coordinates, a non-existent
chain, `cutoff=500`, a 51 MB file); `max_gap_pct` 0 and 100; the four export formats (200, correct content type
and file name); the Mol* overlay (PDB and mmCIF target); Guided ↔ Expert; state coming back after a page reload
and a server restart; 375 px width; the EMBOSS flow (ubiquitin → pepstats, evidence "cross-checked"). The
resource-limit and queue views were rendered by injecting a real job-record shape (producing that state on the
server would require filling the memory budget; the backend behaviour is tested by
`test_failed_admission_is_reported_in_job`).

**Automated tests:** 394 tests (393 pass, 1 skipped). New: typed parameter error, warning de-duplication, the
`/file/` endpoint serving only recorded files, the module loading before `app.js`, the client helpers (node).

**Open items:**
- Rejected atoms are not marked in the Mol* view (colouring would require the Mol* plugin API); the table does
  carry that information.
- A native job that has started running cannot be stopped (backend limitation); the cancel button is disabled in
  that state.
- The end-to-end browser tests were done manually/by an agent; there is no browser automation (Playwright or
  similar) in the repository.
- `research/state.db` is modified by the server tests (pre-existing state); it was not committed.

## 9. Fixes following the independent usability review (2026-12-06, third round)

Source: an external review ("LocalBench | Independent product and usability review", 1366 × 768 and 390 × 740).
The visual theme did not change, no animation was added, no scientific calculation changed.

| # | Finding | Fix |
|---|---|---|
| 1 | When the input changes the old result still looks current | Every job record stores the input name and a form fingerprint (inputs + active parameters). When the form changes, the result fades behind a "Previous result · <name>" band and a "Run with the new input" button appears. The result heading carries "Input: <name> · settings summary". |
| 2 | The top bar overflows on a narrow screen | At ≤860 px the secondary actions move into a "Menu" dropdown (Esc / clicking outside closes it). At 360 and 390 px every action is reachable, with no horizontal overflow. |
| 3 | Run and job status are not visible | The run bar sticks to the bottom of the form; underneath it are the job status, the input name, the main value and, on a narrow screen, "Go to result". Visible without scrolling at 1366 × 768. |
| 4 | The Canvas button is ambiguous and reports the wrong thing when it closes | On a wide screen it is a show/hide toggle (`aria-pressed`, "open/closed"); hiding it reports "Canvas hidden · N objects preserved." |
| 5 | The evidence card does not say what was checked | A "What was checked in this run?" sentence: method, scope, input name; in the "reference only" case it states explicitly that there was no second check. |
| 6 | A single result sits in a narrow column, and the chart cannot be read with the keyboard | A single result is full width; the composition bars can be reached with Tab, and the name and value are read out below the chart (`aria-live`). |
| 7 | "Compare in 3D" is lost among the downloads | Moved directly below the RMSD values; only the PDB download remains in the export row. |
| 8 | The Guided form starts with the engine version | In Guided mode there is a task heading ("Compare two structures" / "Score conservation in an alignment") and "1 · Inputs / 2 · Settings" steps; the version and parameter keys moved to the technical details inside "Method". |
| 9 | In the file preview, opening in 3D and loading into the bench are confused | "Open in 3D (Mol*)" (no selection needed) was separated from "Load selected chains into the bench"; how the length column is counted is now noted. |
| 10 | Opening and closing the Canvas loses the reading position | The row position of the selection (or of the first visible residue) and the page scroll are preserved across re-renders. |
| – | The AMAS cells are small and an unscored column is ambiguous | Cells are 18 × 20 px (24 × 26 on touch); unscored columns are styled separately and explained; a column is highlighted on hover. |

**Tests:** 395 tests (394 pass, 1 skipped); new: binding the result to the input (fingerprint, label, old records).
Browser: 1366 × 768, 390 × 740, 360 × 740 (menu, Canvas toggle, position preservation, previous-result band, chart
focus, PDB preview, AMAS); no console errors.
