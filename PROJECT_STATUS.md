# LocalBench — PROJECT STATUS

_Generated 2026-12-23T13:09:26+00:00 by `python -m localbench.cli project-status` (PYTHONPATH=engine). Read this first._

## Where things are
* Engine: `engine/localbench` · Web app: `applications/web` · Tests: `tests` · Reports: `reports` · Library: `library`
* EMBOSS reference: `references/emboss-6.6.0/bin` (rebuild: `powershell -File tools\msys.ps1 "bash tools/build_emboss.sh"`)
* State DB: `research/state.db` · checkpoints: `checkpoints/*.json` · golden: `references/golden/emboss`
* Existing SequenceLab project (read-only, registered, **not published with this repository**): `../sequencelab-validation`

## Tool pipeline

| Tool | source_prepared | reference_built | golden_outputs | registry_entry | research_requested | baseline_generated | validated | fixed | integrated | reported |
|---|---|---|---|---|---|---|---|---|---|---|
| pepstats | done | done | done | done | paused | blocked | blocked | blocked | done | done |
| iep | done | done | done | done | paused | blocked | blocked | blocked | done | done |
| pepinfo | done | done | done | done | paused | blocked | blocked | blocked | done | done |
| needle | done | done | done | done | paused | blocked | blocked | blocked | done | done |
| water | done | done | done | done | paused | blocked | blocked | blocked | done | done |

## Research (Abliteration)
* paid calls enabled: **False** · model: `abliterated-model` · prices known: False
* API key env var: `ABLITERATION_API_KEY` (never stored).

| Tool | budget USD | approved | spent USD | calls |
|---|---|---|---|---|
| emboss.pepstats | 2.0 | False | 0.0000 | 0 sent / 1 prepared |
| emboss.iep | 2.0 | False | 0.0000 | 0 sent / 1 prepared |
| emboss.pepinfo | 2.0 | False | 0.0000 | 0 sent / 1 prepared |
| emboss.needle | 2.0 | False | 0.0000 | 0 sent / 1 prepared |
| emboss.water | 2.0 | False | 0.0000 | 0 sent / 1 prepared |

## Locked sources
* emboss: 6.6.0 (ftp://emboss.open-bio.org/pub/EMBOSS/EMBOSS-6.6.0.tar.gz)
* msys2: latest@2026-11-18 (https://repo.msys2.org/distrib/)
* galaxy-tools-iuc-emboss_5: d365473052e129a71b493465a51aa5edbb1e2c72 (https://github.com/galaxyproject/tools-iuc/tree/main/tools/emboss_5)
* molstar: 5.13.1 (https://registry.npmjs.org/molstar/-/molstar-5.13.1.tgz)
* biopython: 1.85 (https://pypi.org/project/biopython/1.85/)
* opencloning-linkml (validation only): 2.0.1 (https://pypi.org/project/opencloning-linkml/2.0.1/)
* rea-reverse-engineer-anything (design reference, not shipped): 7.0.0 (commit dc9d6d3fe95ccce255aafa2b38352e9607a1f962) (https://github.com/morluto/rea)

## Next actions (need the user)
1. Approve research spend per tool: set `ABLITERATION_API_KEY`, set `paid_calls_enabled: true` in `config/abliteration.json`, run `localbench.cli research approve <tool> --by <name>`.
2. Then: `localbench.cli research send <tool> research/emboss.<tool>/calls/001.request.json`, validate with `validation/compare_impl.py`.

## Recent events
* 2026-11-17T21:54:47+00:00 [decision] research User chose to wait: Abliteration research spend not approved (2026-11-18); paid calls stay disabled
* 2026-11-17T21:48:34+00:00 [decision] emboss EMBOSS binaries are the validated backend; independent implementations wait for approved research
* 2026-11-17T21:48:34+00:00 [decision] emboss MSYS2 portable toolchain kept project-local in toolchains/; no system install, no WSL
* 2026-11-17T21:48:34+00:00 [failed_approach] emboss Windows tar.exe hung on .tar.xz; Git Bash xz|tar used
* 2026-11-17T21:48:34+00:00 [failed_approach] emboss native zig/mingw build abandoned: WIN32 path needs win32.h/config.h not shipped in tarball
* 2026-11-17T21:48:34+00:00 [finding] emboss plplot .la records -lX11/-lgd/-lpng even with --without-x
* 2026-11-17T21:48:34+00:00 [finding] emboss configure index check and graphics include paths assume in-tree build
* 2026-11-17T21:48:34+00:00 [finding] emboss EMBOSS 6.6.0 ajfmt.c assumes SysV va_list on x86_64; crashes on Windows x64 -> patch 0001
* 2026-11-17T21:48:34+00:00 [checkpoint] emboss.water reported -> done
* 2026-11-17T21:48:34+00:00 [checkpoint] emboss.water integrated -> done
* 2026-11-17T21:48:34+00:00 [checkpoint] emboss.water fixed -> blocked
* 2026-11-17T21:48:34+00:00 [checkpoint] emboss.water validated -> blocked
