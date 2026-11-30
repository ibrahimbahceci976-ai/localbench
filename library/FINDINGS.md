# Research Library — findings, decisions, failed approaches

Machine-readable copy: `research/state.db` (tables `events`, `artifacts`, `checkpoints`). This file is the
human summary; every entry below has evidence in the repository.

## Source facts (EMBOSS 6.6.0, official tarball sha256 `7184a763…10c6e`)

| Tool | Entry point | Core library functions (nucleus) | Data files | Algorithm notes (from source) |
|---|---|---|---|---|
| pepstats | `emboss/pepstats.c` | `embPropCalcMolwt`, `embPropCalcMolextcoeff`, `embIepIepC`, `embIepCompC`, `embPropEaminoRead`, `embPropEmolwtRead` | Eamino.dat, Emolwt.dat, Epk.dat | MW from residue weights (+ termini, mono/average); charge and pI via `embIep*`; ε280 reduced vs cystine; inclusion-body improbability uses the CV statistic with `LAM1`/`CVDISC` constants (`pepstats.c:175-182`) |
| iep | `emboss/iep.c` | `embIepPkRead`, `embIepCompC`, `embIepIepC`, `embIepGetCharge`, `embIepCalcK` | Epk.dat | Henderson-Hasselbalch charge per pH step; pI by search on the charge curve; options remove modified Lys and disulphide Cys |
| pepinfo | `emboss/pepinfo.c` | `embDataListRead` | Eaa_properties.dat, Eaa_hydropathy.dat | residue class membership tables; Kyte & Doolittle hydropathy averaged over `hwindow` (`pepinfo.c:291-302`) |
| needle | `emboss/needle.c` | `embAlignPathCalcWithEndGapPenalties`, `embAlignWalkNWMatrixUsingCompass`, `embAlignCalcSimilarity`, `embAlignReportGlobal` | EBLOSUM62 (default) | Needleman-Wunsch with affine gaps and optional end-gap penalties |
| water | `emboss/water.c` | `embAlignPathCalcSW`, `embAlignWalkSWMatrix`, `embAlignReportLocal` | EBLOSUM62 (default) | Smith-Waterman with affine gaps |

* EMBOSS 6.6.0 ChangeLog: the isoelectric-point calculation was changed to ExPASy pKa values in 6.6.0
  (explains the pI difference vs Galaxy's EMBOSS 5.0 test expectations; see `reports/galaxy_crosscheck.json`).
* Inventory: 41 EMBOSS applications are in `Protein:*` groups (`library/emboss_protein_inventory.md`).

## Reference build findings (Windows 10, project-local MSYS2, gcc 16.2)

1. **va_list ABI bug** — `ajax/core/ajfmt.c` treats every x86_64 target as System V (va_list = array).
   On Windows x64 va_list is a pointer copied by value; every program segfaulted in `ajFmtPuts` during
   `embInit` (gdb backtrace). Fixed by patch `references/emboss-patches/0001-ajfmt-va_list-windows-x64.patch`
   (selects the existing `va_list*` branch on `__CYGWIN__`/`_WIN32`). Only file with this assumption.
2. `configure` checks `./emboss/index/edam.xac` relative to the *build* directory → out-of-tree builds fail;
   the real file was copied into the build dir (no fake file).
3. Out-of-tree builds miss `ajax/core` headers for the graphics library (DEFAULT_INCLUDES points at the build
   dir) → explicit `CPPFLAGS`.
4. plplot's libtool archives record `-lX11 -lgd -lpng -lz` even with `--without-x --without-pngdriver`;
   removed from the generated `.la` files (drivers are not built).
5. gcc 16 turns pre-C99 idioms into errors → built with `-std=gnu11`; a scan for implicit declarations /
   pointer-int conversions found none (`logs/emboss-implicit-scan.log`), so the downgrade is cosmetic.
6. Run-time: binaries need `msys-2.0.dll` next to them; paths passed as `D:/...` (no mount table);
   `EMBOSS_DATA`, `EMBOSS_ACDROOT`, `EPLPLOT_LIB` set per job; `HOME` isolated per job.
7. Alignment headers contain `# Rundate:` — the only run-dependent line; normalised for comparisons/exports.

## Failed approaches (kept so they are not retried)

* Native Windows build with zig/mingw (`WIN32` code path): needs `win32.h` and a Windows `config.h` that
  only shipped with the separate mEMBOSS distribution → abandoned.
* WSL: not installed; installing it is a system change → not attempted (needs user approval).
* Windows `tar.exe` hung on `.tar.xz` → Git Bash `xz -dc | tar -x`.
* PowerShell → bash inline quoting broke `make CFLAGS=...` → moved to `tools/build_emboss.sh`.
* Generating `ajfmt.c` patch with shell heredoc/sed mangled backslashes → `tools/make_emboss_patches.py`.

## Decisions

* EMBOSS executables are the **validated backend** for all five tools; independent implementations will be
  produced only through approved Abliteration research and validated with `validation/compare_impl.py`.
* Galaxy XML is imported **descriptively**; Cheetah templates are never executed.
* Scientific job configuration excludes interface mode → Guided/Expert produce identical exports.
* Alignment jobs are capped at 40 M DP cells (~600 MB measured) to protect the 16 GB machine.

## Abliteration API facts (verified 2026-11-18 from https://api.abliteration.ai/openapi.json)

* OpenAI-compatible `POST /v1/chat/completions`; usage returns prompt/completion tokens, **no cost field**.
* Prices per token from `GET /v1/models` (needs an API key); balance from `GET /v1/credits`.
* Spend limits exist only as **monthly organisation/project** limits set with an **admin** key; the docs do
  not state they are hard caps → per-tool $2 budget enforced locally (worst case × 1.25, failed calls counted).
* Pricing pages are inconsistent (≈$5 / 1M tokens in one place, plan-based elsewhere) → prices must be read
  from `/v1/models` before the first approved call.
