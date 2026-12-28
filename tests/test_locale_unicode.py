"""P3 — Turkish and English locales (numbers/decimals), Unicode file names, format behaviour independent of locale.

The engine must never format or parse numbers through the C locale: EMBOSS writes '.' decimals and JSON needs '.'.
Locales that are not installed on the test machine are skipped (reported in REA_NEXT_STATUS.md).
"""
import json
import locale
import pathlib

import pytest

from localbench import evidence as ev, formats as F, parsers, project as P

FIX = pathlib.Path(__file__).parent / "fixtures"
CANDIDATES = {"tr": ["tr_TR.UTF-8", "tr_TR.utf8", "Turkish_Turkey.1254", "tr-TR", "Turkish"],
              "en": ["en_US.UTF-8", "en_US.utf8", "English_United States.1252", "en-US", "C"]}


@pytest.fixture(params=["tr", "en"])
def with_locale(request):
    old = locale.setlocale(locale.LC_ALL)
    for name in CANDIDATES[request.param]:
        try:
            locale.setlocale(locale.LC_ALL, name)
            break
        except locale.Error:
            continue
    else:
        pytest.skip(f"{request.param} locale not installed")
    yield request.param, locale.localeconv()["decimal_point"]
    locale.setlocale(locale.LC_ALL, old)


PEPSTATS = """PEPSTATS of P1 from 1 to 3

Molecular weight = 16537.02  \t\tResidues = 148
Average Residue Weight  = 111.737 \tCharge   = 8.0
Isoelectric Point = 9.2840
"""


def test_numbers_are_locale_independent(with_locale):
    lang, dp = with_locale
    if lang == "tr":
        assert dp == ",", "Turkish locale should use a decimal comma (sanity check of the test itself)"
    r = parsers.pepstats(PEPSTATS)[0]
    assert r["molecular_weight"] == 16537.02 and r["isoelectric_point"] == 9.284
    e = ev.make(tool={"id": "t", "version": "1", "engine": "x"}, inputs={}, parameters={"gapextend": 0.5},
                results=[{"name": "mw", "value": 16537.02, "unit": "Da"}])
    s = json.dumps(e)
    assert '"value": 16537.02' in s and '"gapextend": 0.5' in s and "16537,02" not in s
    gb = F.read_file("p.gb", (FIX / "ptest_synthetic.gb").read_bytes())["records"]
    text, _ = F.write_genbank(gb)
    assert "       60 bp" in text


def test_locale_aware_formatting_is_only_for_display(with_locale):
    lang, _ = with_locale
    shown = locale.format_string("%.2f", 9.28)
    assert shown == ("9,28" if lang == "tr" else "9.28")
    assert float("9.28") == 9.28                  # parsing stays '.'-based in every locale


@pytest.mark.parametrize("name", ["örnek_İğüşçö_ı.fasta", "抗体 序列.fa", "dosya adı (1).gb", "ÇĞİÖŞÜ.pdb"])
def test_unicode_file_names_roundtrip_on_disk(tmp_path, name):
    src = FIX / ("ptest_synthetic.gb" if name.endswith(".gb") else "synthetic_peptide.pdb" if name.endswith(".pdb")
                 else "multi_edge.fasta")
    f = tmp_path / name
    f.write_bytes(src.read_bytes())
    r = F.read_file(f.name, f.read_bytes())
    assert r["file"]["name"] == name and r["records"]
    p = P.new(f"proje {name}")
    for rec in r["records"]:
        if rec["sequence"]:
            P.add_entity(p, P.entity_from_record(rec, {"file_name": name}))
    out = tmp_path / (name + ".rea.json")
    out.write_text(P.dumps(p), encoding="utf-8")
    assert P.loads(out.read_text(encoding="utf-8")) == p


def test_turkish_letters_in_headers_are_preserved():
    r = F.read_file("x.fa", ">İnsan_lizozim ığüşöç ÇĞİÖŞÜ\nMKVLAAGI\n".encode("utf-8"))
    assert r["records"][0]["name"] == "İnsan_lizozim" and r["records"][0]["description"] == "ığüşöç ÇĞİÖŞÜ"
    r = F.read_file("x.fa", ">İnsan ığ\nMKVLAAGI\n".encode("cp1254"))   # legacy Windows-1254 file
    assert r["records"][0]["sequence"] == "MKVLAAGI" and any("Latin-1" in w for w in r["warnings"])
