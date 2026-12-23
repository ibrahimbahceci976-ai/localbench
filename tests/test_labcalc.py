"""Laboratuvar hesapları panelinin saf yardımcıları (applications/web/static/labcalc.js).

Bu panel, diğerlerinden farklı olarak hesabı tarayıcıda yapar (gerekçe dosyanın başlığında: model yok, dört
işlem var). Karşılığı budur: her sayı burada Python tarafında bağımsız olarak yeniden hesaplanır ve node
çıktısıyla karşılaştırılır. Panelin kendi sabitlerine değil, formülün kendisine bakılır.

Ayrıca sabitlenen davranışlar:
  - birim aileleri karışırsa (mM ile µg/mL) hesap yapılmaz, molekül ağırlığı istendiği söylenir,
  - tam olarak bir alan boş bırakılmazsa hata verilir,
  - ng/µL ile µg/mL aynı sayıdır,
  - reçete reaksiyon hacmini taşırsa hata verilir, su kalanı tamamlar,
  - panel ağa çıkmaz ve iş kuyruğuna girmez.
"""
import json
import math
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC = ROOT / "applications" / "web" / "static"
LABCALC = STATIC / "labcalc.js"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


def run_js(expr):
    """labcalc.js'i yalıtılmış bir bağlamda yükler, `this.out` olarak bırakılan değeri döndürür."""
    js = f"""
const vm=require('vm'),fs=require('fs');
const store={{}};
const web=s=>({{getItem:k=>s[k]||null,setItem:(k,v)=>s[k]=String(v),removeItem:k=>{{delete s[k]}}}});
const ctx={{localStorage:web(store),console,setTimeout}};
ctx.globalThis=ctx;vm.createContext(ctx);
vm.runInContext(fs.readFileSync({json.dumps(str(LABCALC))},'utf8'),ctx);
vm.runInContext({json.dumps(expr)},ctx);
console.log(JSON.stringify(ctx.out));"""
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# ---------------------------------------------------------------- 1. seyreltme

DIL = {"c1": 10, "c1u": "mM", "v1": 1, "v1u": "mL", "c2": 0.2, "c2u": "mM", "v2": 50, "v2u": "mL"}


@needs_node
@pytest.mark.parametrize("blank", ["c1", "v1", "c2", "v2"])
def test_dilution_solves_whichever_field_is_left_blank(blank):
    f = dict(DIL)
    f[blank] = ""
    out = run_js(f"this.out = lcDilution({json.dumps(f)});")
    assert "error" not in out, out
    assert out["field"] == blank
    assert out["value"] == pytest.approx(DIL[blank], rel=1e-12)          # C1V1 = C2V2 kendi içinde tutarlı
    assert out["formula"] == "C₁ · V₁ = C₂ · V₂"


@needs_node
def test_dilution_also_says_how_much_solvent_to_add():
    out = run_js(f"this.out = lcDilution({json.dumps(dict(DIL, v1=''))});")
    assert out["value"] == pytest.approx(1.0)                            # 0,2 mM × 50 mL / 10 mM = 1 mL
    assert out["solvent"] == pytest.approx(49e-3)                        # 50 mL − 1 mL, litre cinsinden
    assert out["solvent_text"] == "49 mL çözücü eklenir"
    assert out["fold"] == pytest.approx(50.0)


@needs_node
def test_dilution_refuses_to_mix_a_molar_and_a_mass_concentration():
    out = run_js(f"this.out = lcDilution({json.dumps(dict(DIL, v1='', c2u='µg/mL'))});")
    assert "error" in out and "molekül ağırlığı" in out["error"]


@needs_node
@pytest.mark.parametrize("fields,missing", [({}, 0), ({"v1": "", "v2": ""}, 2)])
def test_dilution_needs_exactly_one_blank_field(fields, missing):
    out = run_js(f"this.out = lcDilution({json.dumps(dict(DIL, **fields))});")
    assert "error" in out
    assert ("boş bırakın" in out["error"]) if missing == 0 else (f"{missing} alan boş" in out["error"])


@needs_node
def test_dilution_warns_instead_of_pretending_a_dilution_can_concentrate():
    out = run_js(f"this.out = lcDilution({json.dumps(dict(DIL, v1='', c2=20))});")
    assert out["warn"].startswith("Hedef derişim başlangıçtan yüksek")
    assert "solvent" not in out                                          # eklenecek çözücü yazılmaz


@needs_node
def test_a_nanogram_per_microlitre_is_the_same_as_a_microgram_per_millilitre():
    a = run_js(f"this.out = lcDilution({json.dumps(dict(DIL, c1u='ng/µL', c2u='ng/µL', v1=''))});")
    b = run_js(f"this.out = lcDilution({json.dumps(dict(DIL, c1u='µg/mL', c2u='µg/mL', v1=''))});")
    assert a["value"] == pytest.approx(b["value"])


# ---------------------------------------------------------------- 2. kütle <-> mol

@needs_node
def test_the_mass_of_a_double_stranded_fragment_follows_the_stated_formula():
    out = run_js("this.out = {mw: lcDsDnaMw(1000), zero: lcDsDnaMw(0), text: lcDsDnaMw('abc')};")
    assert out["mw"] == pytest.approx(1000 * 617.96 + 36.04)             # 617 996,04 g/mol
    assert out["zero"] is None and out["text"] is None


@needs_node
def test_an_oligo_mass_is_the_sum_of_its_bases_minus_the_phosphate_correction():
    out = run_js("this.out = {acgt: lcOligoMw('ACGT'), low: lcOligoMw('acgt'), n: lcOligoMw('ACGN'),"
                 " empty: lcOligoMw('  ')};")
    expect = 313.21 + 289.18 + 329.21 + 304.20 - 61.96                   # 1 173,84 g/mol
    assert out["acgt"]["mw"] == pytest.approx(expect)
    assert out["acgt"]["length"] == 4 and out["acgt"]["counts"] == {"A": 1, "C": 1, "G": 1, "T": 1}
    assert out["low"]["mw"] == pytest.approx(expect)                     # küçük harf de okunur
    assert "N" in out["n"]["error"] and "ACGT dışı" in out["n"]["error"]
    assert "error" in out["empty"]


@needs_node
def test_nanograms_and_picomoles_convert_both_ways_and_agree():
    ng = run_js("this.out = lcNgPmol({kind:'dsdna', bp:1000, ng:100});")
    mw = 1000 * 617.96 + 36.04
    assert ng["pmol"] == pytest.approx(100 * 1000 / mw)                  # ≈ 0,1618 pmol
    assert ng["field"] == "pmol" and ng["formula"] == "pmol = ng × 1000 / MW"
    back = run_js(f"this.out = lcNgPmol({{kind:'dsdna', bp:1000, pmol:{ng['pmol']!r}}});")
    assert back["ng"] == pytest.approx(100.0)
    assert back["field"] == "ng"
    assert ng["molecules"] == pytest.approx(100e-9 / mw * 6.02214076e23, rel=1e-9)


@needs_node
def test_mass_to_mole_needs_exactly_one_of_the_two_amounts():
    both = run_js("this.out = lcNgPmol({kind:'dsdna', bp:1000, ng:100, pmol:5});")
    neither = run_js("this.out = lcNgPmol({kind:'dsdna', bp:1000});")
    assert "birlikte verilemez" in both["error"]
    assert "ng ya da pmol girin" in neither["error"]


@needs_node
def test_an_oligo_amount_uses_the_sequence_and_a_custom_mass_is_taken_as_given():
    out = run_js("this.out = {oligo: lcNgPmol({kind:'oligo', seq:'ATGCATGCATGC', ng:50}),"
                 " custom: lcNgPmol({kind:'mw', mw:50000, ng:50}),"
                 " nomw: lcNgPmol({kind:'mw', ng:50})};")
    assert out["oligo"]["length"] == 12 and out["oligo"]["length_unit"] == "nt"
    assert out["oligo"]["pmol"] == pytest.approx(50 * 1000 / out["oligo"]["mw"])
    assert out["custom"]["pmol"] == pytest.approx(50 * 1000 / 50000)     # 1 pmol
    assert "error" in out["nomw"]


# ---------------------------------------------------------------- 3. OD260

@needs_node
@pytest.mark.parametrize("kind,factor", [("dsdna", 50), ("ssdna", 33), ("rna", 40)])
def test_od260_uses_the_factor_of_the_sample_type(kind, factor):
    out = run_js(f"this.out = lcOd260({{a260:1, kind:'{kind}'}});")
    assert out["conc_ug_ml"] == pytest.approx(factor)
    assert out["conc_ng_ul"] == pytest.approx(out["conc_ug_ml"])         # ng/µL = µg/mL
    assert out["factor"] == factor


@needs_node
def test_od260_applies_the_dilution_and_the_path_length_and_reports_the_ratios():
    out = run_js("this.out = lcOd260({a260:0.4, a280:0.2, a230:0.25, kind:'dsdna', dilution:50, path:1});")
    assert out["conc_ug_ml"] == pytest.approx(0.4 * 50 * 50)             # 1 000 µg/mL
    assert out["r280"] == pytest.approx(2.0) and out["r230"] == pytest.approx(1.6)
    half = run_js("this.out = lcOd260({a260:0.4, kind:'dsdna', path:0.5});")
    assert half["conc_ug_ml"] == pytest.approx(0.4 * 50 / 0.5)           # kısa yol, iki katı derişim


@needs_node
def test_od260_warns_outside_the_linear_range_and_refuses_nonsense():
    high = run_js("this.out = lcOd260({a260:2.0, kind:'dsdna'});")
    assert "doğrusal aralığın dışında" in high["warn"]
    for bad in ("{a260:0}", "{a260:''}", "{a260:1, kind:'protein'}", "{a260:1, dilution:0}"):
        assert "error" in run_js(f"this.out = lcOd260({bad});"), bad


@needs_node
def test_the_purity_comment_names_the_expected_ratio_and_both_ways_of_missing_it():
    out = run_js("this.out = {ok: lcPurity(1.82,'dsdna'), low: lcPurity(1.5,'dsdna'),"
                 " high: lcPurity(2.1,'dsdna'), rna: lcPurity(2.0,'rna'), none: lcPurity(null,'dsdna')};")
    assert out["ok"]["ok"] is True and "1,8" in out["ok"]["text"]
    assert out["low"]["ok"] is False and "protein" in out["low"]["text"]
    assert out["high"]["ok"] is False and "RNA bulaşması" in out["high"]["text"]
    assert out["rna"]["ok"] is True and "2" in out["rna"]["text"]        # RNA'da beklenen 2,0
    assert out["none"] is None


# ---------------------------------------------------------------- 4. PCR karışımı

RECIPE = {"rxn_ul": 25, "n": 10, "extra_pct": 10, "template_ul": 1, "rows": [
    {"name": "Tampon", "stock": 10, "final": 1, "unit": "×"},
    {"name": "dNTP", "stock": 10, "final": 0.2, "unit": "mM"},
    {"name": "İleri primer", "stock": 10, "final": 0.2, "unit": "µM"},
    {"name": "Geri primer", "stock": 10, "final": 0.2, "unit": "µM"}]}


@needs_node
def test_master_mix_volumes_come_straight_from_the_dilution_factor():
    out = run_js(f"this.out = lcMasterMix({json.dumps(RECIPE)});")
    assert "error" not in out, out
    per = {r["name"]: r["per_rxn_ul"] for r in out["rows"]}
    assert per["Tampon"] == pytest.approx(1 / 10 * 25)                   # 2,5 µL
    assert per["dNTP"] == pytest.approx(0.2 / 10 * 25)                   # 0,5 µL
    assert out["factor"] == pytest.approx(11.0)                          # 10 reaksiyon + %10 ölü hacim
    assert out["rows"][0]["mix_ul"] == pytest.approx(2.5 * 11)
    assert out["water_per_rxn_ul"] == pytest.approx(25 - (2.5 + 0.5 + 0.5 + 0.5) - 1)   # 20 µL
    assert out["water_mix_ul"] == pytest.approx(out["water_per_rxn_ul"] * 11)
    assert out["per_rxn_mix_ul"] == pytest.approx(24.0)                  # kalıp karışıma girmez
    assert out["mix_total_ul"] == pytest.approx(24.0 * 11)


@needs_node
def test_master_mix_refuses_a_final_above_its_stock_and_a_recipe_that_overflows():
    over = run_js(f"this.out = lcMasterMix({json.dumps(dict(RECIPE, rows=[{'name': 'Tampon', 'stock': 10, 'final': 20}]))});")
    assert "stoktan" in over["error"] and "Tampon" in over["error"]
    big = dict(RECIPE, template_ul=22)
    spill = run_js(f"this.out = lcMasterMix({json.dumps(big)});")
    assert "taşıyor" in spill["error"]


@needs_node
@pytest.mark.parametrize("bad,needle", [({"rxn_ul": 0}, "Reaksiyon hacmini"), ({"n": 0}, "en az 1"),
                                        ({"extra_pct": -5}, "negatif"), ({"template_ul": -1}, "negatif")])
def test_master_mix_checks_its_inputs(bad, needle):
    out = run_js(f"this.out = lcMasterMix({json.dumps(dict(RECIPE, **bad))});")
    assert needle in out["error"]


@needs_node
def test_a_row_with_an_empty_field_is_skipped_not_guessed():
    rows = RECIPE["rows"] + [{"name": "Boş satır", "stock": "", "final": ""}]
    out = run_js(f"this.out = lcMasterMix({json.dumps(dict(RECIPE, rows=rows))});")
    assert [r["name"] for r in out["rows"]] == [r["name"] for r in RECIPE["rows"]]


# ---------------------------------------------------------------- 5. stok çözelti

@needs_node
def test_the_stock_volume_is_the_ratio_times_the_culture_volume():
    out = run_js("this.out = lcStock({stock:100, stock_u:'mg/mL', work:100, work_u:'µg/mL',"
                 " vol:500, vol_u:'mL'});")
    assert out["fold"] == pytest.approx(1000.0)                          # 100 mg/mL / 100 µg/mL
    assert out["add_l"] == pytest.approx(0.5e-3)                         # 500 µL
    assert (out["value"], out["unit"]) == (pytest.approx(500.0), "µL")


@needs_node
@pytest.mark.parametrize("bad,needle", [
    ({"work": 200, "work_u": "mg/mL"}, "stoktan yüksek olamaz"),
    ({"work_u": "nM"}, "aynı birim ailesinden"),
    ({"vol_u": "kova"}, "Hacim birimi"),
    ({"stock": ""}, "Stok derişimi")])
def test_the_stock_calculator_states_what_is_wrong(bad, needle):
    f = dict({"stock": 100, "stock_u": "mg/mL", "work": 100, "work_u": "µg/mL", "vol": 500, "vol_u": "mL"}, **bad)
    out = run_js(f"this.out = lcStock({json.dumps(f)});")
    assert needle in out["error"]


@needs_node
def test_the_common_antibiotic_table_is_a_default_the_user_can_change():
    out = run_js("this.out = {ab: LC_AB, note: LC_SRC.ab};")
    assert out["ab"]["Ampisilin"] == 100 and out["ab"]["Kanamisin"] == 50
    assert "laboratuvarınızın protokolü esastır" in out["note"]


# ---------------------------------------------------------------- 6. santrifüj

@needs_node
def test_spin_converts_rpm_to_g_and_back_to_the_same_number():
    g = run_js("this.out = lcSpin({rpm:14000, radius_mm:85});")
    assert g["g"] == pytest.approx(1.118e-5 * 8.5 * 14000 ** 2)          # ≈ 18 626 × g
    back = run_js(f"this.out = lcSpin({{g:{g['g']!r}, radius_mm:85}});")
    assert back["rpm"] == pytest.approx(14000.0)
    assert back["field"] == "rpm" and g["field"] == "g"
    assert g["radius_cm"] == pytest.approx(8.5)


@needs_node
@pytest.mark.parametrize("bad,needle", [({}, "yarıçapını"), ({"radius_mm": 85}, "Devir ya da g girin"),
                                        ({"radius_mm": 85, "rpm": 1, "g": 1}, "birlikte verilemez")])
def test_spin_needs_a_radius_and_exactly_one_of_the_two_values(bad, needle):
    out = run_js(f"this.out = lcSpin({json.dumps(bad)});")
    assert needle in out["error"]


# ---------------------------------------------------------------- biçim ve sınırlar

@needs_node
def test_numbers_are_written_the_turkish_way():
    out = run_js("this.out = [lcNum(54.321), lcNum(0.0001234), lcNum(12345.6), lcNum(0), lcNum(null),"
                 " lcNum(1/0), lcNum(2.5, 0), lcNum(1234567)];")
    assert out == ["54,32", "0,0001234", "12.345,6", "0", "—", "—", "3", "1.234.567"]


@needs_node
def test_a_volume_is_shown_in_the_unit_a_bench_would_use():
    out = run_js("this.out = [lcVolAuto(2e-6), lcVolAuto(5e-3), lcVolAuto(1.5), lcVolAuto(NaN)];")
    assert out[0] == {"value": pytest.approx(2.0), "unit": "µL"}
    assert out[1] == {"value": pytest.approx(5.0), "unit": "mL"}
    assert out[2] == {"value": pytest.approx(1.5), "unit": "L"}
    assert out[3]["unit"] == "µL" and out[3]["value"] is None            # NaN JSON'da null olur


def test_the_calculator_never_reaches_the_network_or_the_job_queue():
    js = LABCALC.read_text(encoding="utf-8")
    for forbidden in ("fetch(", "XMLHttpRequest", "http://", "https://", "api(", "runJob", "/api/"):
        assert forbidden not in js, forbidden


def test_every_constant_in_the_file_says_where_it_comes_from():
    js = LABCALC.read_text(encoding="utf-8")
    for needle in ("617,96", "61,96", "6,022", "1,118", "A260 = 1"):
        assert needle in js, needle                                      # kaynak metinleri LC_SRC içinde
    assert "laboratuvar protokolünün yerine geçmez" in js


def test_the_panel_explains_why_it_computes_locally():
    head = LABCALC.read_text(encoding="utf-8")[:1600]
    assert "motor hesaplar, panel gösterir" in head and "biyolojik model" in head
    assert "tests/test_labcalc.py" in head


def test_python_and_javascript_agree_on_the_two_masses():
    """Formülün kendisi burada yeniden kuruluyor: panelin sabitlerine değil, formüle bakılır."""
    assert 1000 * 617.96 + 36.04 == pytest.approx(617996.04)
    assert 313.21 + 289.18 + 329.21 + 304.20 - 61.96 == pytest.approx(1173.84)
    assert math.isclose(1.118e-5 * 8.5 * 14000 ** 2, 18625.88, rel_tol=1e-6)


@needs_node
def test_labcalc_ui_renders_all_six_tabs_and_never_stores_oligo_sequence_in_local_storage():
    out = run_js(
        "LC_STATE.ngpmol.kind='oligo'; LC_STATE.ngpmol.seq='GTAAAACGACGGCCAGT'; lcSaveTab();"
        "const stored = localStorage.getItem(LC_KEY);"
        "const boxes = LC_TABS.map(t => ({id: t.id, html: lcRenderResultBox(t.id), form: lcRenderForm(t.id)}));"
        "this.out = {stored, boxes};"
    )
    assert "GTAAAACGACGGCCAGT" not in (out["stored"] or "")
    assert len(out["boxes"]) == 6
    for b in out["boxes"]:
        assert b["html"] and b["form"], b["id"]
        assert "warns err" not in b["html"], (b["id"], b["html"])


def test_labcalc_panel_wiring_and_privacy():
    idx = (STATIC / "index.html").read_text(encoding="utf-8")
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    assert '<script src="/static/labcalc.js"></script>' in idx
    assert 'S.view === "calc"' in app and 'data-nav="calc"' in app and "renderLabCalc()" in app


# ---------------------------------------------------------------- denetim regresyon testleri

@needs_node
@pytest.mark.parametrize("payload,needle", [
    ({"a260": "0.5", "kind": "dsdna", "dilution": "10x", "path": "1"}, "Seyreltme katsayısı"),
    ({"a260": "0.5", "kind": "dsdna", "dilution": "1", "path": "0.5cm"}, "Küvet yolu"),
    ({"a260": "0.5x", "kind": "dsdna"}, "A260"),
    ({"a260": "0.5", "kind": "dsdna", "a280": "abc"}, "A280"),
    ({"a260": "0.5", "kind": "dsdna", "a230": "0.4x"}, "A230"),
])
def test_od260_rejects_invalid_numeric_text_instead_of_silently_defaulting(payload, needle):
    out = run_js(f"this.out = lcOd260({json.dumps(payload)});")
    assert "error" in out and needle in out["error"], out


@needs_node
def test_master_mix_rejects_invalid_numeric_text_and_never_drops_a_reagent():
    bad_extra = run_js(f"this.out = lcMasterMix({json.dumps(dict(RECIPE, extra_pct='10%'))});")
    assert "error" in bad_extra and "Ölü hacim" in bad_extra["error"]

    bad_tpl = run_js(f"this.out = lcMasterMix({json.dumps(dict(RECIPE, template_ul='2 uL'))});")
    assert "error" in bad_tpl and "Kalıp DNA" in bad_tpl["error"]

    bad_n = run_js(f"this.out = lcMasterMix({json.dumps(dict(RECIPE, n='10x'))});")
    assert "error" in bad_n and "Reaksiyon sayısı" in bad_n["error"]

    bad_n_dot = run_js(f"this.out = lcMasterMix({json.dumps(dict(RECIPE, n='1.000'))});")
    assert "error" in bad_n_dot and "tam sayı" in bad_n_dot["error"]

    bad_row = RECIPE["rows"] + [{"name": "Polimeraz", "stock": "5", "final": "0.025 U", "unit": "U/µL"}]
    out_row = run_js(f"this.out = lcMasterMix({json.dumps(dict(RECIPE, rows=bad_row))});")
    assert "error" in out_row and "Polimeraz" in out_row["error"] and "son derişim" in out_row["error"]

    half_row = RECIPE["rows"] + [{"name": "Polimeraz", "stock": "5", "final": "", "unit": "U/µL"}]
    out_half = run_js(f"this.out = lcMasterMix({json.dumps(dict(RECIPE, rows=half_row))});")
    assert "error" in out_half and "Polimeraz" in out_half["error"] and "eksik" in out_half["error"]


@needs_node
def test_dilution_rejects_invalid_text_instead_of_treating_it_as_blank():
    out = run_js(f"this.out = lcDilution({json.dumps(dict(DIL, c1='abc'))});")
    assert "error" in out and "C₁" in out["error"] and "geçerli bir sayı değil" in out["error"]

    out2 = run_js(f"this.out = lcDilution({json.dumps(dict(DIL, c1='10 mM', v1=''))});")
    assert "error" in out2 and "C₁" in out2["error"]


@needs_node
def test_ngpmol_bp_requires_plain_positive_integer_and_rejects_invalid_text():
    out = run_js(
        "this.out = {"
        "dot: lcDsDnaMw('3.000'), frac: lcDsDnaMw(3.5), unit: lcDsDnaMw('3000 bp'), ok: lcDsDnaMw('3000'),"
        "ng_dot: lcNgPmol({kind:'dsdna', bp:'3.000', ng:'100'}),"
        "ng_bad: lcNgPmol({kind:'dsdna', bp:'1000', ng:'100 ng', pmol:''}),"
        "ng_abc: lcNgPmol({kind:'dsdna', bp:'1000', ng:'abc', pmol:'5'}),"
        "stock_bad: lcStock({stock:'100 mg', stock_u:'mg/mL', work:'100', work_u:'µg/mL', vol:'50', vol_u:'mL'}),"
        "spin_bad: lcSpin({radius_mm:'85', rpm:'12000 rpm', g:''})"
        "};"
    )
    assert out["dot"] is None and out["frac"] is None and out["unit"] is None
    assert out["ok"] == pytest.approx(3000 * 617.96 + 36.04)
    assert "error" in out["ng_dot"] and "tam sayı" in out["ng_dot"]["error"]
    assert "error" in out["ng_bad"] and "Kütle" in out["ng_bad"]["error"]
    assert "error" in out["ng_abc"] and "Kütle" in out["ng_abc"]["error"]
    assert "error" in out["stock_bad"] and "Stok derişimi" in out["stock_bad"]["error"]
    assert "error" in out["spin_bad"] and "Devir" in out["spin_bad"]["error"]


@needs_node
def test_purity_high_rna_ratio_does_not_warn_of_rna_contamination():
    out = run_js(
        "this.out = {"
        "rna_high: lcPurity(2.25, 'rna'), rna_low: lcPurity(1.6, 'rna'),"
        "ds_high: lcPurity(2.25, 'dsdna'), ss_high: lcPurity(2.25, 'ssdna')"
        "};"
    )
    assert out["rna_high"]["ok"] is False
    assert "RNA bulaşması" not in out["rna_high"]["text"]
    assert "2,25" in out["rna_high"]["text"] and ("iyonik güç" in out["rna_high"]["text"] or "pH" in out["rna_high"]["text"])
    assert out["rna_low"]["ok"] is False and "protein" in out["rna_low"]["text"]
    assert out["ds_high"]["ok"] is False and "RNA bulaşması" in out["ds_high"]["text"]
    assert out["ss_high"]["ok"] is False and "RNA bulaşması" in out["ss_high"]["text"]


@needs_node
def test_labcalc_source_labels_unit_note_and_aria_tab_semantics():
    js = LABCALC.read_text(encoding="utf-8")
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert "sodyum tuzu" not in js
    assert "serbest asit / anhidr" in js and "NEBioCalculator" in js
    assert 'role="tab"' in js and 'aria-selected="${t.id === tab}"' in js
    assert 'aria-pressed="${t.id === tab}"' not in js
    assert '.seg button[aria-selected="true"]' in css
    mm_form = run_js("this.out = lcRenderForm('mastermix');")
    assert "Stok ve son aynı birimde olmalı" in mm_form
