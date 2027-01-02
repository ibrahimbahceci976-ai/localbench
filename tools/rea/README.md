# Relationship with REA (Reverse Engineer Anything)

Source: `D:\rea-main.zip` = github.com/morluto/rea, `rea-agents` 7.0.0, commit `dc9d6d3fe95c…`,
zip sha256 `402afc783b279209dfd3a8c523d581dbaa7187ccba88d8046210383f7460c03f`. Licence: MIT (`LICENSE` inside the zip).

## What it is
REA is a **reverse engineering** tool that attaches to coding agents (Claude Code, Codex, Cursor…) as an MCP server
plus a CLI: it inspects binaries, Electron/JavaScript applications, .NET assemblies and web sites, and returns every
result with an evidence record (Evidence: authority, limitations, coverage, unknowns). It is not a bioinformatics tool.

## How it was integrated into LocalBench (2026-12-06)
1. **Evidence layer design (P1).** `engine/rea/evidence.py` adapts REA's evidence discipline to bioinformatics:
   every analysis records the tool and version, the input hash, the parameters, results with units, warnings,
   limitations, unknowns, and a verification status that rests **only on independent checks that were actually
   executed**. The field names and the rules are specific to LocalBench; **no code was copied** from REA.
2. **Field accounting (P0).** The principle from REA's `rea-artifact-format` guide — "separate observed / inferred /
   unknown fields, read within bounds, do not name opaque bytes" — was applied to the preserved/unsupported/unknown/
   lost report in `engine/rea/formats.py` and to the bounds checks of the SnapGene package walker.
3. **Not added to the product.** The REA runtime does not go into the LocalBench package: LocalBench's job is
   biological sequence analysis, while REA is for software inspection.

## Why the REA CLI/MCP was not installed in this round
- The zip contains no built `dist/`; building it needs hundreds of npm dependencies and a native add-on (MinGW,
  GPL-3 runtime exception).
- `package.json` → `engines.node`: `^22.23.4 || ^24.22.1 || >=26.12.1`; this machine has Node **24.13.0** (not eligible).
- The task order: "put the MCP interface on the road map, do not install it this round" and "do not use the closed
  code of commercial competitors". Using REA to inspect closed products such as SnapGene/Benchling would violate that
  rule; it **must not be done**.

## If you want it (as a developer tool, at your own discretion)
You can upgrade Node to ≥ 24.22.1 and install REA from a folder **outside the LocalBench repository**:

```powershell
npx rea-agents@7.0.0 setup
```

Appropriate uses: inspecting LocalBench's own built EMBOSS binaries (`references/emboss-6.6.0/bin/*.exe`) or the
Mol* bundle (`applications/web/static/vendor/molstar/molstar.js`) — that is, only open source and software you built
yourself. The setup modifies your agent configuration; it takes a backup first.
