# ADR-003: A clean five-surface interface shell and a command palette

- **Status:** Proposal (approval before implementation / Phase 1.3)
- **Date:** 2026-12-22
- **Affected modules:** `applications/web/static/index.html`, `app.css`, `app.js`, `labkit.js`, `nativetools.js`, `protocol.js`

## Context
The current interface is built on the protein workbench + the Protocol tab. Once the SeqViz/OVE plasmid map, restriction/gel, primer design, the cloning wizards, the comparison tab and the local AI layer are added, a single page full of buttons ruins usability. The static file allow-list (`STATIC`) in `applications/web/server.py` and the strict CSP must be preserved. (The 22 Dec 2026 audit: this ADR referred to the CSP as `default-src 'self'`; the real value is stricter — `default-src 'none'`, with every resource type opened one by one; `frame-ancestors 'none'` was added on 23 December.)

## Decision (Proposal)
1. **5 ordered work surfaces (top navigation)** — the interface labels stay Turkish:
   - `Proje & Aç` (Project & Open: file tree, safe multi-preview, examples)
   - `DNA & Plazmit` (DNA & Plasmid: SeqViz/OVE map, restriction & virtual gel, the ORF → Protein bridge, primers, cloning)
   - `Protein & Yapı` (Protein & Structure: EMBOSS analyses, Mol\* 3D, superposition/conservation)
   - `Denetle & Karşılaştır` (Audit & Compare: Protocol 15/15, evidence cards, the two-engine cross-comparison table)
   - `Belgele` (Document: a one-click HTML run report, OpenCloning JSON, GenBank/FASTA, the loss report)
2. **Discovery without clutter (a `Ctrl+K` command palette + a contextual right drawer):**
   - Every registered tool (`GET /api/tools/all`) is searchable with `Ctrl+K`; tools that do not match the active entity type (DNA/Protein/Structure) drop to the bottom.
   - The right drawer is narrow by default and holds 3 tabs: `Araçlar` (Tools: the 5–6 most relevant operations), `Kanıt` (Evidence: the `localbench.evidence` card of the selected job), `Yerel AI` (Local AI: connected in Phase 3).
3. **Progressive disclosure and zero external traffic:**
   - In forms, only `level == "basic"` fields are visible by default; the rest are collapsed under "Gelişmiş Ayarlar" (Advanced settings).
   - Every visual component (Mol\*, SeqViz, OVE) is loaded only from the local `/static/vendor/...` path, with `disableExternalFonts: true` and the existing CSP lock.
   - The existing `/classic` page and the existing API endpoints remain backward compatible.

## Small implementation slices
- **Slice 3A:** the top five-surface tab shell + the `Ctrl+K` command palette (the existing protein and protocol flows are moved across without breaking).
- **Slice 3B:** attaching the SeqViz/OVE map + restriction/gel + ORF→Protein + primer/Tm panels to the `DNA & Plazmit` surface (Phases 2.1–2.4).
- **Slice 3C:** the `Denetle & Karşılaştır` + `Belgele` HTML run report screen (Phase 2.8).
