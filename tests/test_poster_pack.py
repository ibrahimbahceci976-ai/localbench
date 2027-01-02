"""The poster pack must stay reproducible from the repository.

A poster is the one artefact nobody re-reads before printing it, so the numbers on it have to come from
the engine rather than from somebody's memory. These tests guard the three ways that can silently break:

  * a tool is added to the registry and the poster omits it, or prints it untitled;
  * a validation record names a golden or test file that no longer exists, so the table shows a count for
    a document that is not there;
  * the printable page grows a script tag or an external load, which would make an offline-only project
    fetch something at print time.

The generator itself is not run here (it collects the whole suite with pytest, which cannot run inside the
suite), only the pure parts of it and the files it last wrote.
"""
from __future__ import annotations

import html
import importlib.util
import json
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from localbench import crosscheck, evidence  # noqa: E402
from localbench.native import registry  # noqa: E402

POSTER = ROOT / "reports" / "poster"


def _load_generator():
    """Import tools/make_poster_pack.py by path: tools/ is a script directory, not a package."""
    spec = importlib.util.spec_from_file_location("make_poster_pack", ROOT / "tools" / "make_poster_pack.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mpp = _load_generator()


# ---------------------------------------------------------------- the generator agrees with the registry

def test_every_registered_tool_has_a_poster_label():
    missing = sorted(set(registry.ids()) - set(mpp.LABELS))
    assert not missing, f"poster etiketi olmayan araç: {missing} (tools/make_poster_pack.py LABELS)"


def test_no_label_is_left_over_from_a_removed_tool():
    extra = sorted(set(mpp.LABELS) - set(registry.ids()))
    assert not extra, f"kayıtta olmayan araç için etiket: {extra}"


def test_labels_are_turkish_short_and_unique():
    names = [name for name, _ in mpp.LABELS.values()]
    assert len(set(names)) == len(names), "iki araç aynı poster adını taşıyor"
    for tool_id, (name, does) in mpp.LABELS.items():
        assert 3 <= len(name) <= 32, f"{tool_id}: poster adı bir hücreye sığmıyor ({len(name)} karakter)"
        assert 10 <= len(does) <= 70, f"{tool_id}: açıklama bir hücreye sığmıyor ({len(does)} karakter)"


@pytest.mark.parametrize("tool_id", sorted(registry.ids()))
def test_validation_record_points_at_files_that_exist(tool_id):
    """The poster hashes these files. A path with a comment in it, or a stale path, must fail here."""
    validation = dict(getattr(registry.get(tool_id), "validation", {}) or {})
    for field in ("golden", "test"):
        rel = validation.get(field, "")
        assert rel, f"{tool_id}: validation['{field}'] boş"
        assert (ROOT / rel).is_file(), f"{tool_id}: validation['{field}'] var olmayan dosya: {rel}"


def test_generator_rows_match_the_registry_without_problems():
    rows, problems = mpp.native_rows(with_tests=False)
    assert problems == []
    assert [r["id"] for r in rows] == sorted(registry.ids())
    for r in rows:
        assert r["oracle"], f"{r['id']}: bağımsız referans cümlesi yok"
        assert r["test_sha256"] and r["golden_sha256"]


def test_crosscheck_column_is_measured_not_assumed():
    """The column says whether the independent engine runs on every job, and two tools honestly say no."""
    rows, _ = mpp.native_rows(with_tests=False)
    live = {r["id"] for r in rows if r["crosscheck"]}
    quiet = {r["id"] for r in rows if not r["crosscheck"]}
    assert quiet == {"native.restriction", "native.conservation"}, (
        "runtime çapraz denetimi olan/olmayan araç kümesi değişti; posterdeki açıklama paragrafı da güncellenmeli")
    for tool_id in live:
        assert hasattr(crosscheck, tool_id.split(".", 1)[1])


def test_frozen_record_counts_are_deduplicated_by_file():
    """ligation and restriction share one golden document; its 468 cases are one number, not two."""
    rows, _ = mpp.native_rows(with_tests=False)
    by_id = {r["id"]: r for r in rows}
    assert by_id["native.ligation"]["golden"] == by_id["native.restriction"]["golden"]
    per_tool = sum(r.get("golden_records", 0) for r in rows)
    per_file = sum(n for _, n in {(r["golden"], r.get("golden_records", 0)) for r in rows})
    assert per_file < per_tool, "paylaşılan altın dosya iki kez sayılıyor"
    assert per_file == sum(n for _, n in {(r["golden"], r.get("golden_records", 0)) for r in rows})


def test_record_counting_uses_a_closed_key_list():
    """A golden file whose expectations sit under a new key must stop the build, not be counted wrongly."""
    assert mpp.count_records({"cases": [1, 2, 3]}) == ("cases", 3)
    assert mpp.count_records({"coordinate_cases": [1], "structure_cases": [1, 2]})[1] == 3
    # A long list that is not an expectation list (one structure's coordinates) is never counted.
    assert mpp.count_records({"cases": [1], "coordinates": list(range(1000))}) == ("cases", 1)
    assert mpp.count_records({"beklenmeyen_anahtar": [1, 2]}) == ("", 0)


def test_short_oracle_never_leaves_an_open_bracket():
    assert mpp.short_oracle("pydna Anneal/pcr (runtime when installed; tests at release time)") == \
        "pydna Anneal/pcr (runtime when installed)"
    assert mpp.short_oracle("Bio.Restriction (Biopython 1.85) executed") == "Bio.Restriction (Biopython 1.85) executed"
    assert mpp.short_oracle("a, ; b") == "a"


# ---------------------------------------------------------------- the written pack

@pytest.fixture(scope="module")
def pack():
    path = POSTER / "poster.json"
    if not path.is_file():
        pytest.skip("reports/poster/poster.json yok (tools/make_poster_pack.py çalıştırılmamış)")
    return json.loads(path.read_text(encoding="utf-8"))


def test_pack_covers_every_tool_and_counts_its_own_totals(pack):
    assert pack["schema"] == "localbench.poster-pack"
    assert [r["id"] for r in pack["native"]] == sorted(registry.ids())
    t = pack["totals"]
    assert t["tools"] == len(pack["native"]) == len(registry.ids())
    assert t["live_crosscheck"] == sum(1 for r in pack["native"] if r["crosscheck"])
    # Golden *documents*, not distinct values of the field: native.codon records its expectations inside its
    # own test, so its "golden" names tests/test_codon.py. Counting every value gave 14 where 13 JSON files
    # exist, and the poster printed that 14 (26 Dec 2026 audit). Both sides now count the same thing.
    assert t["golden_files"] == len({r["golden"] for r in pack["native"] if r["golden"].endswith(".json")})
    assert t["golden_files"] == len(list((ROOT / "references" / "golden" / "native").glob("*.json")))
    assert t["emboss_cases"] == sum(r["cases"] for r in pack["emboss"])
    assert t["suite"] >= t["tests"] > 0


def test_pack_records_a_real_evidence_card(pack):
    chain = pack["chain"]
    assert chain["card_status"] in ("cross-checked", "reference-only")
    assert len(chain["stages"]) == 5
    assert evidence.SCHEMA in " ".join(s["shows"] for s in chain["stages"])
    for check in chain["card_checks"]:
        # A check that did not run may not claim agreement -- that is the whole point of the card.
        assert check["executed"] or not check["agree"]


def test_limitation_and_reference_counts_match_the_engine(pack):
    for r in pack["native"]:
        tool = registry.get(r["id"])
        assert r["references"] == len(getattr(tool, "references", ()) or ())
        assert r["limitations"] == len(evidence.NATIVE_LIMITATIONS.get(r["id"], ()) or ())


@pytest.mark.parametrize("name", ["dogruluk-tablosu.md", "kanit-zinciri.md", "poster.html"])
def test_written_documents_exist_and_name_every_tool(name):
    path = POSTER / name
    if not path.is_file():
        pytest.skip(f"reports/poster/{name} yok")
    text = path.read_text(encoding="utf-8")
    if name == "kanit-zinciri.md":
        return
    for label, _ in mpp.LABELS.values():
        assert label in text or html.escape(label) in text, f"{name}: '{label}' geçmiyor"


def test_material_index_points_at_pictures_that_are_really_there(pack):
    """The index is what somebody reaches for the night before printing; a renamed file must show up here."""
    assert pack["material"], "poster malzeme listesi boş"
    for m in pack["material"]:
        assert (ROOT / m["path"]).is_file(), f"malzeme listesinde var olmayan dosya: {m['path']}"
        assert m["caption"].strip(), f"{m['path']}: açıklama boş"
        assert m["bytes"] > 1024, f"{m['path']}: dosya boş görünüyor"


def test_readme_repeats_the_measured_totals(pack):
    path = POSTER / "OKUBENI.md"
    if not path.is_file():
        pytest.skip("reports/poster/OKUBENI.md yok")
    text = path.read_text(encoding="utf-8")
    t = pack["totals"]
    for number in (t["tools"], t["golden_records"], t["suite"], t["emboss_cases"], t["live_crosscheck"]):
        assert f"{number}" in text, f"OKUBENI.md ölçülen sayıyı tekrar etmiyor: {number}"
    assert "elle düzenlenmez" in text


def test_readme_headline_numbers_are_the_measured_ones(pack):
    """The front page of a public repository is where a stale number does the most damage.

    README carried "65 test" and a five-tool feature list for weeks after the engine had fifteen tools.
    The numbers it prints now are the ones tools/make_poster_pack.py measured, and this test keeps them tied.
    """
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    t = pack["totals"]
    for number in (t["tools"], t["golden_records"], t["suite"], t["emboss_cases"]):
        assert f"**{number}**" in text, f"README.md ölçülen sayıyı taşımıyor: {number}"
    assert f"**{t['live_crosscheck']} / {t['tools']}**" in text
    assert f"across {t['golden_files']} files" in text


def test_printable_page_loads_nothing_from_the_network():
    path = POSTER / "poster.html"
    if not path.is_file():
        pytest.skip("reports/poster/poster.html yok")
    text = path.read_text(encoding="utf-8")
    assert "<script" not in text.lower()
    assert "@import" not in text.lower()
    for pattern in (r"src\s*=", r"https?://", r"//cdn", r"url\s*\("):
        assert not re.search(pattern, text, re.I), f"poster.html dış yükleme içeriyor: {pattern}"
    assert text.lstrip().startswith("<!doctype html")
    assert 'lang="tr"' in text
