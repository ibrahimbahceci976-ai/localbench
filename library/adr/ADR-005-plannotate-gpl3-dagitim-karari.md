# ADR-005: pLannotate (GPL-3.0) — The Distribution Decision and Why It Is Not Wired Into the Interface

- **Status:** **Accepted — Option 1 (28 Dec 2026, İbrahim Bahçeci).** pLannotate, DIAMOND and two
  openly licensed databases are distributed in the full portable package; `tools/plannotate_win.py` is a
  combined work and therefore goes out under GPL-3.0. The "Decision (proposal)" section below was
  proposing Option 2 and stands as it was written, as a historical record: its reasoning held on the day
  it was written and was later invalidated (see "Why the proposal became invalid").
- **State in the implementation (26 Dec 2026 release audit, a record of fact):** This ADR proposes
  Option 2 (no pLannotate in the package), but `tools/build_full_portable.py` in fact **implements
  Option 1**: the full portable package contains pLannotate, DIAMOND and two openly licensed databases
  (Swiss-Prot CC BY 4.0, Rfam CC0); the SnapGene/FPbase compilations of unclear licence are removed from
  both the package and the source archive, and the package is audited after it has been written. The
  licence text and the corresponding source archive that GPL-3 requires are placed in the package
  (`toolchains/plannotate/licenses`, `.../source`). The **basic** package (`tools/build_portable.py`)
  does not contain pLannotate. So the implementation had moved past this ADR's proposal; the decision
  taken on 28 December 2026 confirmed the code's actual behaviour, closing the contradiction between the
  two.
- **Date:** 2026-12-25
- **Package:** P1-5 "pLannotate automatic plasmid annotation" — **no code was written in this package, deliberately.**
- **Related records:** `THIRD_PARTY_NOTICES.md` ("Awaiting a product decision"), `library/adr/ADR-002`
  (the item about the 22 Dec 2026 audit), `tests/test_license_boundary.py`, `tools/plannotate_win.py`,
  `tools/setup_plannotate.py`

## Context: what we have

pLannotate 1.2.5 is installed and running on this machine. The installation lives under
`toolchains/plannotate/`, git-ignored; `tools/setup_plannotate.py` installs every download at a pinned
version and digest. It is run with pLannotate's **own interpreter**:

```
toolchains\plannotate\venv\Scripts\python.exe tools\plannotate_win.py plazmit.fa cikti_klasoru
```

Validation (10 December 2026, supervisor summary v3): pLannotate's own 10 example plasmids match the
expected annotations the developers recorded on Linux **10/10 exactly** — coordinate, identity
percentage, sequence, name. All four search engines were covered as well (SnapGene/blastn, Swiss-Prot
and FPbase/DIAMOND, Rfam/Infernal). Network connection attempts: 0. On Windows, four incompatibilities
were fixed in our own wrapper without touching pLannotate's code (locked temporary files, `shlex`
backslashes, tool paths, the Swiss-Prot name search that exceeds the 8191-character command-line limit).

So **the technical work is finished.** The only remaining obstacle is legal, and there are two separate
obstacles; they are frequently confused with one another.

## Three questions that get confused

**A. Using it on our own machine.** GPL-3 leaves this free: where there is no distribution, there is no
obligation either. That is today's situation and nothing stands in the way. If annotation is to be shown
at the final-project defence, running it on this machine and showing its output is **possible today** and
depends on no decision.

**B. Putting it in the portable package and distributing it.** This is where the GPL-3 obligations arise:
the complete corresponding source of the distributed version, the licence text and — the real issue —
**`tools/plannotate_win.py` itself.** That file `import`s GPL-3 modules in the same process and patches
their internals; it is a combined work. That was exactly the incorrect statement the 22 December audit
corrected ("separate process, nothing embedded" — true for the engine, not for that file). If the package
is distributed together with that file, the file is expected to go out under GPL-3. LocalBench's
**engine and web application** are outside this problem: there is not a single `import plannotate` under
`engine/` or `applications/`, and `tests/test_license_boundary.py` audits that on every run. The
boundary is real, written down and tested.

**C. Distributing the databases.** This question is **independent** of the GPL and remains in front of us
whether B is answered yes or no. Swiss-Prot CC BY 4.0, Rfam CC0 — both are open. But in pLannotate's
default databases **the licence of the SnapGene common-features compilation and of the FPbase
compilation is not stated.** Redistributing a compilation of unclear licence is not done, whatever the
GPL says. Without the databases pLannotate annotates nothing; so until C is resolved, B has no practical
meaning.

**Size, the fourth and silent obstacle:** `toolchains/plannotate/` is 2.5 GB on disk (venv 1.4 GB,
downloads 752 MB, build 195 MB, Infernal 28 MB). The unpacked portable package is already ~1.8 GB and
includes pLannotate. For a final-project delivery that is a cost which has to be reviewed on its own
(see P0-4).

## Why the proposal became invalid (28 Dec 2026)

The proposal below eliminated Option 1 on two grounds: the database problem (C) cannot be solved, and the
tool annotates nothing without databases. Neither is true any more:

- **C was solved by splitting it.** The two compilations of unclear licence (SnapGene common features,
  FPbase) were removed from both the package and the pLannotate source archive; only the openly licensed
  Swiss-Prot (CC BY 4.0) and Rfam (CC0) were put in the package. `tools/build_full_portable.py` audits
  the package after writing it, the inside of the archives included, and does not produce the zip if
  either compilation is found; `tests/test_portable_package.py` tests the same rule.
- **The tool works with those two databases.** In the 27 December 2026 component check, the package's own
  copy annotated two example plasmids exactly. The full installation with four databases finds 30
  features, the two databases that go into the package find 16 — fewer, but it works, and the package
  says so to the user.

A single real question was left, and it is legal: `tools/plannotate_win.py` goes out under GPL-3.0
because it enters the package. LocalBench's engine and web application stay outside that — there is not a
single `import plannotate` under `engine/` or `applications/`, and `tests/test_license_boundary.py`
audits it on every run. **İbrahim Bahçeci chose Option 1 on 28 December 2026.** The decision itself is in
the status line above; the section below stands unchanged as the proposal that preceded it.

## Decision (proposal — 25 Dec 2026, superseded in favour of Option 1)

**Proposal: Option 2 — an optional external tool, not distributed with the package.** Reasoning: A is
already free and it is the only thing we need at the defence; no distribution can happen until B and C
are solved together; and the solution to C is not in our hands (the SnapGene/FPbase compilation
licences). The delivery schedule must not be tied to an obstacle whose solution is not ours.

| Option | What it means | Consequence |
| --- | --- | --- |
| **1. Put it in the package, comply with GPL-3 (CHOSEN, 28 Dec 2026)** | pLannotate + DIAMOND + `plannotate_win.py` are distributed, the corresponding source is provided, the wrapper goes out under GPL-3 | *The assessment on 25 December:* the database problem (C) is not solved, the tool does not work without databases, the package grows — "not implementable today". *Correction:* C was solved by splitting it, the tool works with two openly licensed databases; 76 % of the package (403 MB) is pLannotate |
| **2. Optional external tool (proposed)** | The package does not contain pLannotate; `tools/setup_plannotate.py` stays in the repository and whoever wants it installs it on their own machine; the LocalBench interface offers no annotation | No GPL-3 distribution obligation arises, no combined work is distributed, the database problem disappears, the package shrinks. At the defence the tool can be shown on this machine |
| 3. Remove it entirely | The wrapper and the setup script are deleted too | 10/10 verified working work is thrown away; no legal gain at all (code that is not distributed creates no obligation) |
| 4. Write our own annotation tool | An openly licensed feature compilation + `native.blast` | The real solution but out of the final-project scope; finding an openly licensed plasmid-feature compilation is a job of its own |

### This package's code decision

**No `native.plannotate` tool was written, no button was added to the interface, no record was entered
into `localbench.native.registry`.** Doing so would have meant taking the decision silently: a feature
visible in the interface is part of what LocalBench offers; past that point, saying "optional external
tool" is not credible. Moreover a `native.plannotate` wrapper would necessarily live inside `engine/` and
would either break the GPL boundary that is tested today or turn into a subprocess bridge that makes the
boundary meaningless.

### The decision was taken: what was done (28 Dec 2026)

Option 1 was chosen. In `THIRD_PARTY_NOTICES.md` the pLannotate, DIAMOND and database rows were moved
from "a distribution decision is required" to "enters the distributed package, the GPL-3 obligations are
met"; the pLannotate/DIAMOND item was removed from the open-questions list. No change was needed on the
packaging side: the licence texts (`toolchains/plannotate/licenses`, 47 files) and the corresponding
source archive (`toolchains/plannotate/source/pLannotate-fa77888-veri-cikarildi.tar.gz`, 27.2 MB, with
what was removed and why written in `KAYNAK-NOTU.txt` together with the commit hash) are already in the
package. The `native.plannotate` tool is still not written and has no button in the interface; that is a
separate product decision and this ADR does not cover it.

### What would have been done had the other options been chosen

- **Had 2 been chosen:** in `THIRD_PARTY_NOTICES.md` the pLannotate/DIAMOND rows would move from
  "awaiting a product decision" to "an installed but undistributed development tool"; `tools/package.py`
  would verify with a test that `toolchains/plannotate` is excluded (an item for P0-4); the README would
  describe the installation in an optional section. That is the whole code change.
- **Had 4 been chosen:** a new package, a new plan; this ADR would have been closed.

## Verification

This ADR changes no code; the boundary it rests on is protected by these tests (28 December 2026,
`pytest -q` → **1368 passed**):

- `tests/test_license_boundary.py::test_the_application_process_never_imports_a_gpl_tool` — there is no
  `plannotate` or `primer3` `import` under `engine/` or `applications/`.
- `...::test_files_that_do_import_a_gpl_tool_are_known_and_marked` — the files that take a GPL module
  into their own process are exactly four; if a new file is added to the list, the test fails.
- `...::test_every_file_that_imports_a_gpl_tool_states_that_it_is_a_combined_work` — each of those four
  files is required to say in its own docstring that it is a combined work.
- `...::test_notices_do_not_claim_the_wrapper_embeds_nothing` — the incorrect statement corrected on
  22 December cannot come back.
