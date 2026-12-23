"""Everything the project downloads must be pinned to something that cannot move.

Audit of 22 December 2026, small items 8 and 9: the CI workflow used movable tags (`actions/checkout@v4`) and
tools/setup_plannotate.py carried one download with no sha256 while its docstring claimed every download was
pinned. Both are cheap to get wrong again, so they are checked here.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
SETUP = ROOT / "tools" / "setup_plannotate.py"

USES_RE = re.compile(r"uses:\s*([^\s#]+)")
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")


def test_there_is_a_workflow_to_check():
    assert WORKFLOWS, "no workflow found; this test would pass vacuously"


def test_every_action_is_pinned_to_a_commit_sha():
    loose = []
    for wf in WORKFLOWS:
        for ref in USES_RE.findall(wf.read_text(encoding="utf-8")):
            if ref.startswith("./") or ref.startswith("docker://"):
                continue                                  # local or image reference, not a movable tag
            _, _, version = ref.partition("@")
            if not SHA40_RE.match(version):
                loose.append(f"{wf.name}: {ref}")
    assert not loose, "tags can be moved; pin the commit sha: " + "; ".join(loose)


def test_pinned_actions_still_say_which_tag_they_came_from():
    """A bare sha is unreadable; every pinned line carries the tag it was resolved from."""
    for wf in WORKFLOWS:
        for line in wf.read_text(encoding="utf-8").splitlines():
            if "uses:" in line and re.search(r"@[0-9a-f]{40}", line):
                assert "#" in line.split("uses:")[1], f"{wf.name}: no tag comment -> {line.strip()}"


def test_every_plannotate_download_has_a_sha256():
    """FILES maps name -> (url, sha256); none of them may be None any more."""
    src = SETUP.read_text(encoding="utf-8")
    body = src.split("FILES = {", 1)[1].split("\n}", 1)[0]
    urls = re.findall(r'"(https?://[^"]+)"', body)
    shas = re.findall(r'"([0-9a-f]{64})"', body)
    assert urls, "no download found; the file layout changed and this test is no longer checking anything"
    assert len(shas) == len(urls), f"{len(urls)} downloads but {len(shas)} hashes"
    assert "None)" not in body and ", None" not in body


def test_the_docstring_does_not_overstate_what_is_pinned():
    doc = SETUP.read_text(encoding="utf-8")[:2500]
    assert "NOT pinned" in doc, "the unpinned transitive dependencies must stay written down"
    assert "requirements-plannotate.lock.txt" in doc


def test_the_recorded_dependency_set_exists_and_is_versioned():
    lock = (ROOT / "requirements-plannotate.lock.txt").read_text(encoding="utf-8")
    pins = [ln for ln in lock.splitlines() if ln.strip() and not ln.startswith("#")]
    assert len(pins) > 20
    assert all("==" in ln for ln in pins), "every line must name an exact version"
    assert any(ln.startswith("plannotate==") for ln in pins)
