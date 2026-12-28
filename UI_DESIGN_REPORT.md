# LocalBench — Living Laboratory · UI Design Report (2026-11-19)

The redesigned local application lives in `applications/web/static/` (`index.html`, `app.css`, `app.js`,
`seqtools.js`). The previous UI is kept unchanged as `classic.html` and served at `/classic`. The backend,
scientific engines, golden outputs and earlier reports were not modified. The only backend change is in
`server.py`: it now serves three UI assets from a fixed whitelist and the `/classic` route.

## Launch

```
LocalBench.bat
```
Or run `.venv\Scripts\python.exe applications\web\server.py` and open http://127.0.0.1:8770. The server
listens on this computer only and sends no network traffic beyond it. No paid API was called.

## Visual identity

* **Palette.**
  * Brand colours: Porcelain `#F6F7F4` (ground), Deep Ink `#233A40` (text and primary actions), Sage
    (confirmation and "done"), Iris (focus and selection), Amber (preview and "running" states, slice cut lines).
  * The focus "instrument well" is a darker ink, `#18292E`.
* **Data colours are a separate palette** (`--d-*`). Every one has an on-screen legend:
  * positive charge blue, negative red, aromatic purple;
  * Kyte-Doolittle as a blue → grey → brown diverging scale;
  * alignment identical / similar / weak / mismatch / gap.
  * Brand colours never encode values. Letter colouring by chemical class is labelled as a fixed display
    table, not a computed result.
* **Typography.**
  * UI text uses Segoe UI Variable / system UI. Sequences use Cascadia Mono / Consolas.
  * All fonts are local system fonts, so the app works offline.
  * Hierarchy comes from weight, size and small uppercase labels; there are no giant headings.

## What was built

| Area | Implementation |
|---|---|
| Research Launcher | Paste or open a FASTA file (several records become several documents). Examples: human ubiquitin, human and chicken lysozyme, and a clearly labelled **DEMO** synthetic DNA. Also lists open documents (resume) and the tool catalogue with validation status. |
| Molecular Workbench | Compact rail. The sequence editor is central, with the results below it and a contextual inspector (Selection / Tool / Document). |
| Adaptive Focus Editor | Rows are virtualised (only visible rows are in the DOM). Residues are grouped in tens with position gutters. S/M/L density, colour modes, hover inspection, mouse and keyboard selection, and feature tracks. In focus, the editor becomes a dark instrument surface: overlay opacity, a 2 px lift and a shadow, while the rest of the workbench dims to 38 %. Exiting returns smoothly and keeps the results. |
| Contextual toolbar | Floats above the selection, or below the whole row, clamped to the viewport. On phones it docks at the bottom. Actions: Inspect · Analyze (pepstats / iep / pepinfo) · Scan · Compare · Transform · Trim · Copy · Add to Canvas. Unsupported actions are visibly disabled and give the reason (e.g. "Transform: DNA only"). Keyboard: Enter opens it, ←/→ move, Esc returns. |
| Results | Cards with a truthful lifecycle: queued / running (elapsed seconds, cancel) / done / failed / cancelled, plus "previous version" when the document changed after the run. Guided mode adds interpretation notes; Expert mode adds Raw output and Diagnostics tabs. Each card exports CSV / JSON / HTML / ZIP from the existing API. |
| Research Canvas | Split view beside the Workbench with a draggable, keyboard-resizable divider. Objects: sequences or regions, pinned results (no re-run), observation notes. **Data-flow links** are drawn solid and derived from each job's real inputs (document, version, region). **Conceptual links** are dashed, user-made and labelled. Cards can be dragged and the canvas panned. Double-click (or Enter) focuses the region or result in the Workbench. Selecting a card selects its region; a Workbench selection highlights the overlapping cards. State persists. |
| Guided / Expert | One state and one engine. Guided mode adds descriptions, guided parameter questions and interpretations. Expert mode adds all ACD parameters by level, shortcut hints, raw and diagnostic output, and command search (Ctrl+K, in both modes). |

### Motion families (CSS transform/opacity only; 140 / 260 / 420 ms; no looping animations)

| Family | Where | What is real |
|---|---|---|
| SLICE | Trim | Preview shows amber cut boundaries and the segment lifting. It switches between "remove region" and "keep only region" and shows the resulting join and length. **Apply** creates a new version: the old one is kept, Undo/Ctrl+Z works, the join point flashes once, and old tracks and results are marked stale. "Extract as new document" never touches the source. |
| SCAN | Scan → EMBOSS pepinfo | One 720 ms scan line runs as the start cue. After that, only the true job state is shown (queued / running + elapsed s). There are no progress percentages. |
| REVEAL | after Scan completes | Tracks grow in from the left (staggered, visible rows only). They show Kyte-Doolittle hydropathy, ± charge and aromatic class, all taken from pepinfo's output; hover shows every class value for the residue. |
| ALIGN | Compare → needle / water | Runs only after the job returns. The two sequence lines slide into register and the match marks fade in. Columns come from parsing EMBOSS's own alignment text. Hover shows the exact residue numbers in both sequences; click selects that residue in sequence A. |
| TRANSFORM | DNA → reverse complement / translation | Before/after preview: strand + complement + reverse complement, or codons → amino acids, with a staggered flip-in of at most 60 characters. The result opens as a **new** document with provenance; the source is unchanged. |
| CONNECT | Add to / pin to Canvas | A ghost of the source element travels to the new canvas card (430 ms). The card holds a reference to the same job, document and version. |

## Verified interactions (in the running app, this session)

The tested flows are listed below. Steps 1–10 used a 1440×900 viewport; step 11 used tablet and phone sizes.

1. Opened the human ubiquitin example. Drag-selected residues 6–25 and the contextual toolbar appeared.
2. Analyze → pepstats on the selection returned a real result: MW 2189.44, pI 4.15, net charge −2.0.
3. Scan entered Adaptive Focus with the queued/running status, ran a real pepinfo job, exited, and revealed
   the tracks.
4. Whole-sequence scan of human lysozyme showed tracks on all 148 residues.
5. Compare: human × chicken lysozyme with needle gave identity 56.8 % (84/148), similarity 75.0 %, gaps 0.7 %,
   score 476.0.
   * Column-hover mapping was checked by hand: column 66 is human G66 against a gap in chicken.
   * Click → selection sync works.
6. Trim preview (19–40 / 19–52), then Apply:
   * the document became v2 with 126 aa, two result cards were marked "previous version", and the tracks
     were hidden;
   * Undo returned it to v1 with 148 aa and restored the tracks.
7. Canvas opened beside the Workbench.
   * Pinned the sequence, the needle result and the pepinfo result: 2 data-flow links were derived.
   * Added an observation note and a conceptual link (dashed).
   * Double-clicking the alignment card refocused the Workbench and highlighted the result.
8. Switched Guided ↔ Expert repeatedly; documents, selection, canvas and results were kept.
   * A Guided and an Expert pepstats run of the same input had the same config hash `8fbc557165b1fa89`.
   * Their **CSV, JSON, HTML and ZIP exports are byte-identical.**
9. Reloaded the page and returned through the Launcher. Documents, versions, selection, tracks, canvas and
   jobs were all restored (job payloads are re-fetched from the server).
10. Demo DNA 1–30 → translation preview `ATG GCT AGC… → MASKGEELFT` → opened as a new protein document. The
    DEMO flag and provenance were kept.
11. Responsive checks:
    * Tablet (768 px): one view at a time, with Workbench ↔ Canvas switching and the inspector as a drawer.
    * Phone (375 px): the toolbar is docked at the bottom with 40 px targets.
    * There is no horizontal page scroll at either size.
12. Keyboard: Shift+→ ×6 selected 1–7, Enter focused the toolbar and → moved within it.
13. Errors: an invalid parameter (iep step −3) showed the server's message ("step: must be >= 0.01"); no
    result was faked.

Automated: `pytest` gives **43 passed** (the 40 earlier tests plus 3 new ones in `tests/test_ui.py`):
* asset routes and whitelist (no other path under `/static` is served);
* the classic UI is still served;
* the alignment parser on EMBOSS text;
* the EMBOSS cross-check below.

### Client-side transforms cross-checked against EMBOSS

`validation/ui_transforms_xcheck.py` compares `seqtools.js` with EMBOSS 6.6.0 `revseq` and `transeq`
(`-frame 1 -table 0`). These two programs were built only for this check by `tools/build_xcheck.sh` into
`references/emboss-xcheck/bin`; they are not registered as LocalBench tools.

The test set was 131 sequences: 11 fixed edge cases plus 120 seeded random ones, using ACGT and the full
IUPAC alphabet, with partial trailing codons.

* Reverse complement is identical in all cases.
* Translation is identical for all ACGT/N input.
* For multiply-ambiguous IUPAC codons there are 8 documented, intentional differences:
  * EMBOSS's table heuristic assigns a residue to 4 codons that can encode more than one residue
    (ATS I/M, MGN R/S, TRR */W, YTN F/L). LocalBench gives **X** for these.
  * EMBOSS gives X for 4 codons whose every expansion encodes one residue (ATW→I, MGA→R, MGR→R, YTA→L).
    LocalBench gives that residue.

## Performance (measured on this laptop, i7-4702HQ, in the in-app browser)

* **50,000-aa sequence:**
  * full workbench render took 83 ms;
  * about 920 residue nodes were in the DOM at once (≈1,200 elements on the page in total);
  * scroll repaint: median 0.2 ms, worst 37 ms over 40 jumps;
  * selecting 29,000 residues, including the inspector recount and save, took 86 ms.
* All animations use transform or opacity. The one exception is the focus well's colour transition on the
  editor container. There are no blurs, no WebGL and no infinite loops.
* While any job runs, `data-busy` shortens the motion tokens.
* `prefers-reduced-motion` reduces the durations to 1 ms and skips the scan, reveal, align and connect
  animations in JS.

## Incomplete, simulated or not verified

* **Not tested:** reduced-motion behaviour (the browser pane cannot emulate it; the code path exists), real
  touch devices (tap-to-anchor/tap-to-extend selection was only reasoned about), screen readers, and
  Firefox/Safari.
* **Dark colour scheme:** not implemented. The UI is light, and the focus well is the deliberate dark
  instrument surface.
* **Canvas:** no zoom, no undo for canvas edits, and objects can't be linked across sessions or users.
* **Alignment view:** shows the first 3,000 columns; longer alignments are complete in Raw output and the
  exports.
* **Feature annotations (REVEAL):** limited to what pepinfo computes. No motif or domain database is
  integrated, so none are shown.
* **DNA analysis:** the five EMBOSS tools are protein-oriented. For DNA, only Compare (needle/water with
  EDNAFULL, verified to be selected automatically) and the client-side transforms are offered. Everything
  else is shown as unsupported.
* **Example data:** the DEMO DNA example is synthetic and labelled DEMO everywhere it appears. The 50,000-aa
  performance sequence was generated, used and removed.
* **Independent (Abliteration) implementations:** still not started. The spend was not approved and this
  task called no paid API.

## Files

**New**
* `applications/web/static/{app.css, app.js, seqtools.js}` and a rewritten `index.html`.
* `tests/test_ui.py`
* `validation/ui_transforms_xcheck.py`
* `tools/build_xcheck.sh`
* `references/emboss-xcheck/bin/`
* screenshots in `reports/ui/`, listed below

**Kept**
* `applications/web/static/classic.html` (the previous UI, unchanged)

**Changed**
* `applications/web/server.py`: static whitelist and the `/classic` route

Screenshots in `reports/ui/`:
* `01_launcher.jpg`
* `02_selection_toolbar.jpg`
* `03_focus_scan_running.jpg`
* `04_scan_tracks_revealed.jpg`
* `05_focus_slice_preview.jpg`
* `06_alignment_result.jpg`
* `07_transform_translation.jpg`
* `08_workbench_canvas_split.jpg`
* `09_expert_mode.jpg`
* `10_mobile.jpg`
