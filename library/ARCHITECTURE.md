# LocalBench architecture

```
sources/ (archives, pinned)          references/ (built EMBOSS, patches, golden outputs)
      │ Source Manager (localbench.sources)            │ Validation Engine (validation/, tests/)
      ▼                                         ▼
 ACD / Galaxy XML ──► Tool Registry (localbench.registry: schema, acd, galaxy, catalog) ──► library/registry/*.json
                                   │
                                   ▼
             Application Engine (localbench.jobs: validate → configure → run → record)
                 backends: emboss (reference)  ·  python:<module> (native tools: localbench.native.registry —
                           superpose, conservation; contract in rea/native/base.py; see reports/NATIVE_TOOLS.md)
                 admission: localbench.scheduler.ResourceGate (CPU slots + memory budget) for every job
                                   │ one HTTP API (applications/web/server.py)
                     ┌─────────────┴──────────────┐
                Guided mode                  Expert mode        (same request, same config_hash, same exports)
Research Engine (localbench.research): bundle → dry-run → approval → send → baselines/<tool>/abliteration (write-once)
Checkpoint Manager (localbench.checkpoint) + state DB (var/state.db) + PROJECT_STATUS.md
```

No services beyond one local HTTP server; no database server (SQLite); no containers; no LLM in the
execution path.

## Tool description formats compared

| Aspect | EMBOSS ACD | Galaxy tool XML | LocalBench ToolSpec |
|---|---|---|---|
| Scope | one program, its full CLI | one wrapper around a command | one tool on any backend |
| Parameter types | rich datatypes (seqall, matrixf, align, xygraph, range, …) | generic (data, integer, float, select, boolean, text) + conditional/repeat/section | sequence, file, boolean, integer, float, choice, string, output, graph |
| Defaults / limits | literal or expression (`@($(acdprotein)?…)`, `$(sequence.length)`) | literal | literal; expressions kept verbatim in `condition` + `unsupported` |
| Conditional logic | ACD expressions on any attribute | `<conditional>`/`<when>` | `condition`, `depends_on` (evaluation limited, explicit gaps) |
| Prompting levels | parameter / standard / additional / advanced | none (all shown) | same four levels → Guided shows parameter+standard (+ curated questions), Expert shows all |
| Command line | implicit (qualifiers derived from ACD) | explicit Cheetah template | backend-specific builder (EMBOSS: qualifiers from the spec) |
| Tests | none in ACD (QA files separate) | `<tests>` with data | golden cases in `references/golden` + parity harness |
| Provenance | ACD file | requirements + citations | source file sha256, ACD/XML path, version |

Galaxy coverage of the same five tools (`library/galaxy_acd_coverage.json`): pepstats exposes 2 of 7 ACD
parameters, iep 4 of 12, needle 6 of 10, water 6 of 7, pepinfo 3 of 8; wrappers target EMBOSS 5.0.0.
Generating specs from ACD therefore gives Expert mode complete control, while Galaxy XML is the better
source for curated, test-backed defaults.

### What we reuse from Galaxy (architecturally)

* **Declarative tool wrappers + tests next to the tool** → ToolSpec JSON + golden cases per tool.
* **Dataset/job provenance** → every job directory holds inputs, argv, config hash, stdout/stderr, runtime,
  peak memory; the scientific config is hashed separately from UI context.
* **Requirement pinning** → `sources/LOCK.json` + recorded toolchain archive checksum.
* **stdio/exit-code error policy** → non-zero exit = failed job with stderr shown in Expert diagnostics.
* Not reused: Cheetah execution, Galaxy's dependency resolvers, histories as a database, workflow editor
  (a linear "next step" suggestion is enough for the guided flows now).

### Adding a tool

1. Put the source under `sources/` and register it (`localbench.sources`).
2. Build/locate the reference binary; add golden cases (`validation/make_golden_emboss.py` pattern).
3. Generate the spec (`parse_acd` or `parse_galaxy`); add guided texts in `config/guided.json`.
4. Add a parser in `rea/parsers.py` and a renderer in the UI if the default raw view is not enough.
5. Run the checkpoint pipeline; research only after budget approval.

## Future local assistant (not implemented, interface only)

A small local model may later *select workflows and explain concepts*. Contract:
`suggest(goal_text, history) -> [{tool_id, params, rationale}]` and `explain(job_id) -> text`.
It may only fill parameters that pass `normalise_params`; it never writes numbers into results — every
value shown comes from a backend run. Suggestions are displayed for the user to accept, never auto-run.
