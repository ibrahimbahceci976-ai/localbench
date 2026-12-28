"""The rail carries places; the bench carries tools.

This is the rule that keeps the top bar from growing back into a catalogue. Before it existed the rail held
eighteen peer buttons — places, tools and workspaces side by side, wider than a 1280 px window — and the only
way to tell what a sequence could be used for was to read all of them.

The three kinds, and where each is reached from:

  * a **place** is somewhere you go and stay (launcher, bench, canvas, inventory) -> the rail,
  * a **tool** acts on the document that is open, so it is useless without one -> `instruments()`, which hides
    every tool whose `off` is set, so a protein document never offers a plasmid map,
  * a **workspace** takes the input typed or dropped on its own screen and ignores the open document
    (restriction-ligation cloning, the compare report, the accession audit, the lab calculators, the
    structure/conservation pair, the protocol run) -> a launcher pill.

What is checked here is that the three stay apart, that nothing becomes unreachable, and that no tool points at
a route `nav()` does not know — a dead button looks exactly like a working one until it is pressed.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = (ROOT / "applications" / "web" / "static" / "app.js").read_text(encoding="utf-8")

PLACES = {"launcher", "workbench", "canvas", "inventory"}


def rail_block() -> str:
    """The markup of the main navigation, with ${cvBtn} resolved.

    The canvas button is built just above the bar (it is a toggle on a wide screen and a page of its own on a
    narrow one) and interpolated in, so its markup has to be pulled in or the bar looks one button short.
    """
    m = re.search(r'<nav aria-label="Ana gezinme">(.*?)</nav>', APP, re.S)
    assert m, "the main navigation must stay findable by its aria-label"
    block = m.group(1)
    if "${cvBtn}" in block:
        cv = re.search(r"const cvBtn = (.*?);\n", APP, re.S)
        assert cv, "cvBtn is interpolated into the bar but no longer defined"
        block += cv.group(1)
    return block


def nav_targets(text: str) -> set:
    return set(re.findall(r'data-nav="(\w+)"', text))


def routes() -> set:
    return set(re.findall(r'where === "(\w+)"', APP))


def instruments_body() -> str:
    """The body of instruments(), and nothing around it.

    Scoped on purpose: the command palette reaches the same views with the same `run: () => nav("x")` shape,
    so a search over the whole file would call "Tezgâh" an instrument.
    """
    start = APP.index("function instruments(d) {")
    end = APP.index("\n}", start)
    return APP[start:end]


def instrument_targets() -> set:
    return set(re.findall(r'run: \(\) => nav\("(\w+)"\)', instruments_body()))


def test_the_rail_carries_places_and_nothing_else():
    assert nav_targets(rail_block()) == PLACES


def test_no_tool_or_workspace_sits_in_the_rail():
    # Named one by one: a failure should say which view crept back up, not just that a set differs.
    for view in sorted(routes() - PLACES):
        assert f'data-nav="{view}"' not in rail_block(), f"{view} belongs on the bench or the launcher, not the rail"


def test_every_route_is_reachable_from_the_interface():
    rail = nav_targets(rail_block())
    launcher = nav_targets(APP) - rail                       # the pills under "kendi girdisiyle çalışan alanlar"
    opened = {v for v in ("native", "protocol") if f'data-{v}=' in APP}
    reachable = rail | launcher | instrument_targets() | opened
    assert not (routes() - reachable), f"no way in: {sorted(routes() - reachable)}"


def test_no_instrument_points_at_a_route_that_does_not_exist():
    # An ORF button once pointed at nav("orf"); there is no such view — the panel lives inside the map. The
    # button rendered, clicked and did nothing. Routes are the only valid targets.
    assert not (instrument_targets() - routes()), f"dead target: {sorted(instrument_targets() - routes())}"


def test_the_bench_only_shows_tools_that_apply_to_the_open_document():
    assert "instruments(d).filter(i => !i.off)" in APP, "a tool with a reason not to run must not be drawn"


def test_a_tool_states_why_it_cannot_run_on_this_document():
    # Both directions must be covered: a protein tool on DNA and a DNA tool on protein.
    assert "Protein aracı — DNA için desteklenmiyor" in APP
    assert "DNA aracı — protein için desteklenmiyor" in APP


def test_a_tool_whose_panel_is_absent_is_not_offered():
    assert 'const panel = (fn, why) => (typeof window[fn] === "function" ? null : why);' in APP
    for fn in ("renderPlasmid", "renderAssembly", "renderMutagenesis", "renderPrimerqc",
               "renderCodon", "renderSanger", "renderMsa", "renderBlast"):
        assert f'panel("{fn}"' in APP, f"{fn} must be checked before its tool is drawn"


def test_the_two_alignments_are_named_apart():
    # "Hizalama" used to name both the pairwise needle/water tool and the multiple alignment view.
    assert 'label: "İkili hizala"' in APP and 'label: "Çoklu hizala"' in APP
    assert 'label: "Hizala"' not in APP, "the ambiguous label must not come back"


def tool_views() -> set:
    m = re.search(r"const TOOL_VIEWS = new Set\(\[(.*?)\]\)", APP, re.S)
    assert m, "TOOL_VIEWS must stay findable"
    return set(re.findall(r'"(\w+)"', m.group(1)))


def test_tool_views_are_exactly_what_the_bench_opens():
    # Two lists of the same thing drift apart silently. A view a tool opens but TOOL_VIEWS does not name loses
    # the "you are here" mark in the rail; a name with no tool behind it marks the bench for a place you did
    # not reach from it.
    assert tool_views() == instrument_targets()


def test_the_rail_still_says_where_you_are_inside_a_tool():
    assert 'TOOL_VIEWS.has(S.view) ? \'aria-current="page"\'' in APP, \
        "a tool view is still the bench: the rail must keep Tezgâh marked"
