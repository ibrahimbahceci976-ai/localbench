# ADR-001: Canonical Entity Graph (`localbench.project` 2.0)

- **Status:** Proposal (approval before implementation / Phase 1.1)
- **Date:** 2026-12-22
- **Affected modules:** `engine/localbench/project.py`, `engine/localbench/schemas/project-1.0.schema.json` → `project-2.0.schema.json`, `engine/localbench/adapters/opencloning.py`, `applications/web/server.py`

## Context
The current `localbench.project` 1.0 (`engine/localbench/project.py`) supports the `dna`, `rna`, `protein` and `structure` entities, the `evidence` list and 5 relation types (`derived_from`, `translated_from`, `chain_of`, `analysed_by`, `aligned_with`). With the installed DNA/cloning engines (SeqViz, OVE, OpenCloning 3.0, pydna, primer3-py, `.ab1` Sanger, pLannotate) and the local AI layer added, primer pairs, chromatogram traces, multiple alignments, cloning steps and model predictions all need to be carried losslessly in the same project graph.

## Decision (Proposal)
1. **A backward-compatible schema extension (`localbench.project` 2.0.0):**
   - New entity types (`KINDS`): `dna`, `rna`, `protein`, `structure`, **`primer`**, **`alignment`**, **`trace_ab1`**, **`cloning_step`**, **`model_prediction`**.
   - Every entity carries a fixed content digest (`content_sha256`); derived links (`links`) store the source `content_sha256`.
   - New relation types (`RELATIONS`): in addition to the existing 5, `amplifies`, `digests`, `ligates_into`, `annotates`, `validates_trace`, `predicts_for`, `maps_structure_to`.
2. **Staleness check:**
   - If the `content_sha256` of a parent entity changes, the child entities linked to it by `derived_from` or `translated_from` are not silently deleted; they are only marked with a `stale: true` flag.
3. **1.0 → 2.0 migration and loss report:**
   - `project.load()` upgrades 1.0 files to 2.0 in memory without loss (the `load(dump(p)) == p` rule is preserved).
   - On export, `adapters/opencloning.py` lists the new types that have no counterpart in the OpenCloning 2.0.1 schema (`structure`, `model_prediction`, `evidence`) in an explicit loss report.

## Small implementation slices
- **Slice 1A:** `project.py` schema 2.0 + automatic 1.0→2.0 migration + round-trip tests (the existing 1.0 tests do not break).
- **Slice 1B:** a one-click `DNA → ORF → Protein` derivation helper + a `staleness` test.
