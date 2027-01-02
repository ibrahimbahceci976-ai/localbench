# ADR-002: A unified tool & model registry and an isolated `JobManager`

- **Status:** Proposal (approval before implementation / Phase 1.2)
- **Date:** 2026-12-22
- **Affected modules:** `engine/localbench/registry/catalog.py`, `engine/localbench/registry/schema.py`, `engine/localbench/native/registry.py`, `engine/localbench/jobs.py`, `engine/localbench/scheduler.py`

## Context
At the moment the EMBOSS tools (`Catalog`), the native tools (`localbench.native.registry`) and the optionally installed engines (`pydna`, `OpenCloning 3.0/.venv-oc`, `primer3-py`, `DNA Chisel`, `pLannotate/toolchains`) are called along different paths. A local LLM and lightweight bio models are to be added as well. Target hardware: **Intel i7-4702HQ (4C/8T), 15.9 GB RAM, no GPU assumed**. Since the legal decisions (H1–H8) are still with İbrahim, the licence and the network policy must be declared explicitly for every tool.

## Decision (Proposal)
1. **A single manifest contract (an extension of `ToolSpec`):**
   Every tool/model registry entry carries these mandatory metadata fields:
   - `id`, `category` (`dna`, `cloning`, `primer`, `protein`, `structure`, `alignment`, `annotation`, `bio_model`, `llm`)
   - `runner`: `in_process` | `venv_subprocess` | `binary_subprocess` | `http_local`
   - `isolation_env`: e.g. `.venv`, `.venv-oc`, `toolchains/plannotate/venv`, `references/emboss-6.6.0/bin`
   - `license_tag`: e.g. `MIT`, `BSD-3-Clause`, `Biopython`, `GPL-2.0-external`, `GPL-3.0-external`, `US-Gov-Public-Domain` (a mandatory filter label for the H1–H8 decisions)
   - `network_policy`: `offline_only` by default (endpoints that reach the outside network are locked at registration time with `explicit_opt_in`)
   - `hardware_tier`: `cpu_light` (<256 MB) | `cpu_medium` (256 MB–2 GB) | `cpu_heavy` (2–6 GB, e.g. pLannotate or a 3B–7B Q4 LLM)
   - `cross_check_with`: the id of an independent open-source verifier (where one exists)
2. **The isolated adapter rule:**
   - GPL / separate-venv tools are never `import`ed directly into the core Python process; they are called through a `subprocess` or a `127.0.0.1` subprocess adapter, and the application does not crash when they are absent (`status: "unavailable"`).
   - **Let us write the boundary down plainly (the 22 Dec 2026 audit):** this rule covers LocalBench's *own* process (the engine + the web application); there is not one single pLannotate `import` inside `engine/` or `applications/`. The wrapper script itself, however, is a different matter: `tools/plannotate_win.py` runs under pLannotate's own interpreter, `import`s the `plannotate.annotate`/`plannotate.resources` modules **in the same process** and patches their internals (`NamedTemporaryFile`, `shlex`, `subprocess`). So the statement "it is not embedded in LocalBench code" is true of the *engine*, not of *that file*: `tools/plannotate_win.py` must be regarded as a work combined with GPL-3 code and must be treated that way in the distribution decision (item H). The newly added GPL-3 toolchains (pLannotate 1.2.5, DIAMOND 2.2.9) were written into the "Awaiting a product decision" list in `THIRD_PARTY_NOTICES.md`.
   - When the registry is implemented, `license_tag` will carry this distinction: `GPL-3.0-external` on the engine side, `GPL-3.0-combined` for the wrapper file (the field is not in the code yet; Slice 2A).
3. **`JobManager` + `ResourceGate` extension:**
   - For the 16 GB RAM ceiling, the policy is at most **1 concurrent `cpu_heavy` job** + at most **2 `cpu_light`/`cpu_medium` jobs**.
   - `state.py` supports the `REA_STATE_DB` environment variable; the tests do not pollute `var/state.db`. (23 Dec 2026: the database moved from `research/state.db` to `var/state.db`; the old path was tracked on other branches, so switching branches silently overwrote it.)

## Small implementation slices
- **Slice 2A:** backward-compatible `license_tag`, `network_policy`, `hardware_tier` and `runner` fields inside `ToolSpec` + the `GET /api/tools/all` endpoint.
- **Slice 2B:** isolated DNA adapters (Biopython Restriction/MeltingTemp, pydna, OpenCloning `.venv-oc`, optionally primer3/pLannotate) and `localbench.evidence` production for each of them.
- **Slice 2C:** a `ResourceGate` single-`cpu_heavy`-lock test + the local OpenAI-compatible LLM adapter (Phase 3.2).
