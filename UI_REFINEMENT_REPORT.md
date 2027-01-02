# LocalBench — UI Refinement Report (2026-11-20)

This pass refines the "Living Laboratory" UI; it does not rebuild it.

**Unchanged:** backend, scientific engines, tool catalogue, Research Canvas, golden data and earlier reports.

**Preserved before editing:**
* the previous version, in `applications/web/static/snapshots/living-lab-v1/`;
* `classic.html` (still served at `/classic`).

**Launch:** start `LocalBench.bat`, then open http://127.0.0.1:8770. It runs locally only, makes no external or paid API calls and is not deployed publicly.

## What changed

### 1. Hero entrance
* The welcome screen is mostly empty space: the headline **"Bugün neyi keşfetmek istersin?"** (What do you want to explore today?), the motto, and one central input box.
* **Input methods:** paste, drag and drop onto the page, file picker (several files at once), and Ctrl+Enter to start.
* **Live check:** shows "Protein · 148 aa" or the invalid characters, and keeps the start button disabled until the input is valid.
* **Formats listed:** only what really works — FASTA (.fa .fasta .faa .fna .txt) and plain sequence.
* **Starting points:**
  * example data in small pills;
  * the synthetic DNA marked "DEMO · yapay" (DEMO · synthetic);
  * recent work as a low-contrast row below the input.
* **Removed:** the tool catalogue and other dashboard elements.
* **Depth:** a soft light falloff and a layered shadow under the input; no illustrations.
* **Transition:** the hero recedes in 170 ms, then the sequence is "placed" on the bench in 520 ms (translate and scale only).

### 2. The sequence as the central object (spatial bench)
* **Larger residues:** S/M/L = 13/16/20 px, previously 12.5/14.5/18.
* **Instrument bar** above the sequence:
  * Profil (Profile), pI, Tara (Scan), Hizala (Align), Kırp (Trim), Dönüştür (Convert), Kanvas (Canvas), each with an icon;
  * a **"hedef" (target) indicator** that always shows what is affected: "seçim 37–52" (selection 37–52) or "tüm dizi" (the whole sequence);
  * unsupported tools are disabled with a reason in Guided mode and hidden in Expert mode.
* **2.5D depth** using 2D transforms only, so residues stay upright, sharp and correctly positioned:
  * light falling from above, and a perspective contact shadow under the editor;
  * selected residues lift by 1 px;
  * in focus the editor comes 5 px closer while the header and results recede (opacity plus a slight scale).
* **Camera:** when a tool activates, the row layer scales 1.045× around the affected residue range and returns to rest when the operation ends. This is off on phones and with reduced motion.
* **Contextual toolbar:** no longer covers the instrument bar or the selected residues. If there is no room above, it drops below the last selected row.

### 3. Live operation previews
* **Kırp (Trim)** works with or without a selection. It has four modes:
  * **Sondan N** (from the end);
  * **Baştan N** (from the start);
  * **Seçimi çıkar** (remove the selection);
  * **Yalnızca seçimi tut** (keep only the selection).
* **N controls:** a slider, a number field, or +/− keys. Each change only:
  * repaints the visible rows: removed residues lift, turn amber, are struck through and sit between dashed cut lines;
  * moves the camera to that end;
  * updates the readout, e.g. "148 → 136 aa · kaldırılacak 137–148" (to be removed: 137–148).

  No scientific computation runs during the preview.
* **Uygula (Apply)** creates a real new version with the existing version-history logic; Undo and Ctrl+Z keep working. **"Yeni belge olarak aç"** (Open as a new document) leaves the source untouched.
* **Quality-based trimming is not offered:** FASTQ input is not supported, and the panel says so.
* **Hizala (Align):** the sequence stays in focus while EMBOSS runs (queued/running status is truthful). When it finishes, the computed alignment opens **inside the focus well**: matches as bars, mismatches in red, gaps hatched, and the exact residue number for each column on hover. "Kanvasa sabitle" (Pin to the canvas) and "Diziye dön" (Back to the sequence) follow.
* **Tara (Scan):** residues outside the analysed region are dimmed during the run, and only pepinfo's real results appear as tracks.

The six motion families (Slice, Scan, Align, Reveal, Transform, Connect) are unchanged and now run inside the bench and camera.

## Verified in the running app (1440×900, then 375 px)

1. **Paste → bench:** pasted human lysozyme into the hero; it was detected as "Protein · 148 aa" and opened on the bench.
2. **Trim live preview:** Kırp → slider to 12 → 12 residues previewed as removed, "148 → 136 aa · kaldırılacak 137–148", camera scale(1.045).
3. **Apply → Undo:**
   * Apply gave v2, 136 aa, with the note "son 12 aa kaldırıldı" (the last 12 aa were removed);
   * Undo returned v1, 148 aa, ending …QYVQGCGV.
4. **All four trim modes** with selection 20–40 gave the expected results:
   * remove the selection → 127 aa;
   * keep only the selection → 21 aa;
   * remove from the start → 143 aa.
5. **Align vs. chicken lysozyme:**
   * focus showed "Kuyrukta" (queued), then the in-well alignment;
   * identity 56.8 %, similarity 75.0 %, gaps 0.7 %, score 476.0 — the same as the earlier needle result;
   * pinning from focus, then canvas: sequence card → alignment card with a data-flow link.
6. **Scan of a selected region (51–110):** a real pepinfo job ran and its tracks appeared only on that region.
7. **Guided → Expert switch during a trim:** the preview (7 residues) and focus state were kept, and Expert showed its shortcut keys.
8. **Exports:** an iep run in Guided mode and the same run in Expert mode have the same config hash, and their **CSV/JSON/HTML/ZIP exports are byte-identical**.
9. **Phone (375 px):**
   * hero and trim have no horizontal scroll;
   * the instruments show icons only.

   The phone test found a bug that is now fixed: during focus, the hidden inspector drawer was being pulled into view.
10. **`pytest`:** 43 passed.

## Screenshots (`reports/ui/refinement/`)
* `1_hero_entrance.jpg`
* `2_spatial_workbench.jpg`
* `3_trim_live_preview.jpg`
* `4_adaptive_focus_running.jpg` (alignment queued in focus)
* `4b_alignment_inspect_in_focus.jpg`
* `5_completed_analysis_with_canvas.jpg`
* `6_mobile_hero.jpg`
* `7_mobile_trim.jpg`

## Limitations

**Not tested:**
* Reduced motion could not be emulated in the in-app browser. The code paths disable the camera, the placing animation and the other motions.
* Real touch devices and screen readers.
* The hero's drag and drop: only the file input path was exercised, not a real OS drag.

**Known gaps:**
* The scan job finished in under 0.35 s on these inputs, so the "scan running" state was captured with the alignment instead.
* The camera is a 2D scale. On very long rows it can push the outermost residues of *other* rows a few pixels past the edge while focused; the affected region itself stays fully visible.
* The canvas was not redesigned. Old canvas cards keep their positions; after the earlier test session they had to be moved back into view by hand.

**Scope:** no new scientific tools or engines, no backend changes, and no LLM.

## Files

**Changed:**
* `applications/web/static/app.js`
* `applications/web/static/app.css`

**Added:**
* `applications/web/static/snapshots/living-lab-v1/` (the previous UI)
* `reports/ui/refinement/*.jpg`
* this report

**Not touched:** server, engine, validation, references, checkpoints, `PROJECT_STATUS.md`, `FINAL_REPORT.md`, `UI_DESIGN_REPORT.md`.
