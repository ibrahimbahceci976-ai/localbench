"""The GPL boundary the licence notes claim must be the boundary the code actually has.

The audit of 22 December 2026 found a claim that no new GPL dependency had been taken on, while pLannotate 1.2.5
and DIAMOND 2.2.9 (both GPL-3.0) had in fact been added, and found that tools/plannotate_win.py imports the GPL-3
modules in the same process although the notes said "separate process, nothing embedded".

So two things are checked here:
  * the code boundary: LocalBench's own engine and web application must not import a GPL tool at all,
  * the written record: the notes must name the GPL-3 toolchains and the one file that is a combined work.
A documentation test is worth having precisely because the previous claim drifted away from the code unnoticed.
"""
from __future__ import annotations

import ast
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOTICES = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
WRAPPER = ROOT / "tools" / "plannotate_win.py"

# Python packages of GPL tools that LocalBench's own process must never load.
GPL_MODULES = ("plannotate", "primer3")
IMPORT_RE = re.compile(r"^\s*(?:import|from)\s+(%s)\b" % "|".join(GPL_MODULES), re.M)


def _py_files(*dirs: str) -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for d in dirs:
        out += [p for p in (ROOT / d).rglob("*.py") if "__pycache__" not in p.parts]
    return out


def test_the_application_process_never_imports_a_gpl_tool():
    """engine/ and applications/ are what LocalBench ships and runs; GPL tools are reached by subprocess only."""
    offenders = []
    for p in _py_files("engine", "applications"):
        for m in IMPORT_RE.finditer(p.read_text(encoding="utf-8")):
            offenders.append(f"{p.relative_to(ROOT).as_posix()}: {m.group(0).strip()}")
    assert not offenders, "GPL module imported inside the application process: " + "; ".join(offenders)


ALLOWED_IMPORTERS = ("tools/plannotate_win.py", "tools/make_primer_golden.py", "tools/make_primerqc_golden.py",
                     "tools/portable_check.py")


def _gpl_importers() -> set[str]:
    found = {p.relative_to(ROOT).as_posix() for p in _py_files("tools", "validation", "tests")
             if IMPORT_RE.search(p.read_text(encoding="utf-8"))}
    found.discard("tests/test_license_boundary.py")       # this file only names the modules in a regex
    return found


def test_files_that_do_import_a_gpl_tool_are_known_and_marked():
    """Only helper scripts may do it, and each one has to say so in its own docstring."""
    found = _gpl_importers()
    assert found <= set(ALLOWED_IMPORTERS), \
        f"new GPL importer, decide and record it first: {sorted(found - set(ALLOWED_IMPORTERS))}"
    assert found == set(ALLOWED_IMPORTERS), \
        f"the list is stale, an importer disappeared: {sorted(set(ALLOWED_IMPORTERS) - found)}"


# Small #7 of the 23 December 2026 audit: only the pLannotate wrapper was checked, although two more files take a
# GPL module into their own process. Each of the three must state it where the next reader looks: its docstring.
@pytest.mark.parametrize("name", ALLOWED_IMPORTERS)
def test_every_file_that_imports_a_gpl_tool_states_that_it_is_a_combined_work(name):
    doc = ast.get_docstring(ast.parse((ROOT / name).read_text(encoding="utf-8"))) or ""
    assert "GPL-2" in doc or "GPL-3" in doc, f"{name}: the docstring does not name the licence"
    assert "combined" in doc.lower() or "birleşik yapıt" in doc, f"{name}: 'combined work' is not stated"
    assert "engine/" in doc, f"{name}: the docstring does not say where such code may not go"


def test_the_notices_name_every_one_of_those_files_not_just_the_wrapper():
    pending = NOTICES.split("## Awaiting a product decision")[1]
    for name in ALLOWED_IMPORTERS:
        assert f"`{name}`" in pending, f"{name} is a combined work and is not recorded in the notices"


def test_notices_record_the_new_gpl3_toolchains_as_an_open_decision():
    pending = NOTICES.split("## Awaiting a product decision")[1]
    assert "pLannotate" in pending and "DIAMOND" in pending
    assert "GPL-3" in pending
    assert "plannotate_win.py" in pending                  # the combined-work file is named, not just the licence


def test_notices_do_not_claim_the_wrapper_embeds_nothing():
    """The old wording ("it was not embedded into LocalBench's code", full stop) was the inaccurate part; it must stay corrected."""
    assert "combined work" in NOTICES
    i = NOTICES.index("it was not embedded into LocalBench's code")
    assert "true for the engine" in NOTICES[i:i + 200]
