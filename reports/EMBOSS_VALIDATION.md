# EMBOSS 6.6.0 reference backend — scientific validation report

Scope: the five protein tools run through LocalBench's application engine against EMBOSS 6.6.0 built from the
official source tarball (sha256 `7184a763d39ad96bb598bfd531628a34aa53e474db9e7cac4416c2a40ab10c6e`) in a
project-local MSYS2 with one platform patch (`0001-ajfmt-va_list-windows-x64`, required on Windows x64).
**This validates the reference backend, not an independent implementation.** No independent implementation
exists yet; it is blocked on approval of the Abliteration research budget.

## Evidence

| Check | Result | Evidence |
|---|---|---|
| Reference programs run on this machine | 5/5 | `references/emboss-6.6.0/bin`, `tests/test_emboss.py` |
| Golden reference cases | 23 (pepstats 6, iep 5, pepinfo 3, needle 5, water 4) | `references/golden/emboss/*/*/manifest.json` (write-once, sha256) |
| Reproducibility (re-run vs stored golden) | 23/23 identical after normalising `# Rundate:` | `validation/make_golden_emboss.py` (2nd run), `test_golden_regression` |
| Independent sanity values | ubiquitin MW 8564.84 Da (= ExPASy ProtParam); lysozyme C precursor MW 16537.02 (UniProt P61626 lists 16,537 Da) | `test_known_reference_values` |
| Cross-check vs Galaxy tools-iuc (EMBOSS 5.0.0) | needle score 604.5 and water score 610.5 identical; pepstats/iep pI 5.0278→5.0095 explained by the documented 6.6.0 pKa change; MW differs by 0.12 Da (cause not determined) | `reports/galaxy_crosscheck.json` |
| Parameter behaviour | defaults/limits from ACD enforced before execution; invalid values, unknown params, path-like data files rejected | `test_validation_rejects_bad_input`, `test_coerce_validation` |
| Guided = Expert | identical `config_hash`, byte-identical CSV/JSON/HTML/ZIP exports (also for alignments) | `test_guided_and_expert_are_identical`, `test_alignment_exports_identical_despite_rundate`, browser check |
| Resource limits | timeout enforced; alignment capped at 40 M DP cells | `test_timeout_is_enforced`, `test_alignment_memory_guard` |
| Performance | see `reports/BENCHMARK.md` | |

## Tolerances

* Reference regression: exact text equality after replacing the `# Rundate:` line.
* Independent implementations (future, `validation/compare_impl.py`): exact text, else every parsed number
  within half a unit of the last decimal EMBOSS prints (e.g. MW ±0.005, pI ±0.00005, score ±0.05), else wrong.

## Known limitations of the reference backend integration

* ACD expressions that are not evaluated (listed per parameter in the spec `unsupported` field):
  pepinfo `hwindow` maximum `$(sequence.length)`, iep `outfile` `nullok`/`nulldefault` tied to `-report`
  (LocalBench always writes the report file), `failrange`/`trueminimum`, xygraph `multiple`.
* Graphs are produced as EMBOSS "data" files and drawn by the UI; no PNG/PS devices in this build.
* Only protein-oriented defaults are curated; needle/water accept nucleotide input but the default matrix
  shown is EBLOSUM62 (EMBOSS itself switches to EDNAFULL for nucleotides).

## Quality-gate status (Phase 9)

| Gate | pepstats | iep | pepinfo | needle | water |
|---|---|---|---|---|---|
| Reference execution | ✓ | ✓ | ✓ | ✓ | ✓ |
| Reproducible inputs | ✓ | ✓ | ✓ | ✓ | ✓ |
| Automated regression tests | ✓ | ✓ | ✓ | ✓ | ✓ |
| Documented tolerances | ✓ | ✓ | ✓ | ✓ | ✓ |
| Outputs match within tolerance | ✓ (reference) | ✓ | ✓ | ✓ | ✓ |
| Correct parameter behaviour | ✓ | partial (report toggle) | partial (hwindow max) | ✓ | ✓ |
| No known critical defect | ✓ | ✓ | ✓ | ✓ | ✓ |
| UI integration | ✓ | ✓ | ✓ | ✓ | ✓ |
| Reproducible export | ✓ | ✓ | ✓ | ✓ | ✓ |
| Resource usage documented | ✓ | ✓ | ✓ | ✓ | ✓ |
| **Independent implementation** | ✗ not started | ✗ | ✗ | ✗ | ✗ |

Verdict: the **reference backend** of all five tools is verified and integrated. The **independent
implementations** are not started (blocked on approval); none is represented as reference-equivalent.
