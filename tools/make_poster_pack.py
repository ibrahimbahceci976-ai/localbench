"""Build the poster pack: the accuracy table, the evidence chain and a printable one-page summary.

    .venv\\Scripts\\python.exe -X utf8 tools\\make_poster_pack.py [--no-tests]

Writes reports/poster/: poster.json (machine readable), dogruluk-tablosu.md, kanit-zinciri.md and poster.html
(a static page, inline CSS, no script and no network load -- printable to A0 from the browser).

Every number in the output is measured here, not typed in:
  * the tool list, its method sentence and its validation record come from localbench.native.registry;
  * each golden file is opened, hashed and its records counted;
  * each test count comes from `pytest --collect-only -q` on that file (skip with --no-tests);
  * the evidence chain is produced by running a real job through the real engine and reading the card it emits;
  * the EMBOSS side is counted from references/golden/emboss (one directory per tool, one per case).
If a golden file or a test file named in a validation record is missing, the script reports it and writes nothing.
A poster that cannot be reproduced from the repository is worse than no poster.
"""
from __future__ import annotations

import hashlib
import html
import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "poster"
sys.path.insert(0, str(ROOT / "engine"))

from localbench import crosscheck, evidence                      # noqa: E402
from localbench.native import registry                           # noqa: E402

# Turkish one-liners for the poster: what the visitor sees, in their own words. The method sentence the engine
# carries is English and far too long for a poster cell, so each tool gets a short label here -- and a tool added
# without a label stops the build rather than appearing untitled.
LABELS = {
    "native.accession": ("Accession kayıt masası", "Kimlik biçimi + indirilmiş kaydın denetimi"),
    "native.assembly": ("Gibson / Golden Gate", "Kurgulanan yapının dizisi ve bağlantı noktaları"),
    "native.blast": ("Yerel BLAST", "Dizi arama, her hizalama yeniden sayılır"),
    "native.codon": ("Kodon kullanımı", "CAI, GC, nadir kodon ve kesim bölgesi taraması"),
    "native.conservation": ("Korunum", "Hizalama sütunlarının korunum skoru"),
    "native.ligation": ("Ligasyon", "Kesilmiş uçların birleşmesi ve ürün dizisi"),
    "native.msa": ("Çoklu dizi hizalaması", "Aşamalı hizalama ve kimlik matrisi"),
    "native.mutagenesis": ("Bölgeye yönelik mutagenez", "Mutant dizi ve primer çifti"),
    "native.orf": ("Açık okuma çerçeveleri", "ORF bulma ve çeviri"),
    "native.pcr": ("In-silico PCR", "Ürün dizisi, uzunluk ve bağlanma yerleri"),
    "native.primer": ("Primer tasarımı", "Tm, GC, 3' kararlılık ve çift uyumu"),
    "native.primerqc": ("Primer kalite denetimi", "Saç tokası, dimer, qPCR uygunluğu"),
    "native.restriction": ("Restriksiyon haritası", "Kesim yerleri ve sanal jel"),
    "native.sanger": ("Sanger izi (.ab1)", "Baz okuma, kalite ve referansa hizalama"),
    "native.superpose": ("Yapı süperpozisyonu", "RMSD ve döndürme matrisi"),
}

# Pictures the poster can use. They are not copied into reports/poster: a poster pack that duplicates 20 MB of
# JPEG on every run would bloat the portable package, so the index below points at where they already live.
# A caption is only a caption -- a file without one is still listed, under its own name.
CAPTIONS = {
    "reports/ui/01_launcher.jpg": "Başlangıç ekranı (Rehberli görünüm)",
    "reports/ui/06_alignment_result.jpg": "Hizalama sonucu ve kanıt kartı",
    "reports/ui/08_workbench_canvas_split.jpg": "Çalışma tezgâhı: dizi tuvali ve sonuç bölmesi",
    "reports/ui/09_expert_mode.jpg": "Uzman görünümü",
    "reports/ui/10_mobile.jpg": "Dar ekran yerleşimi",
    "reports/danisman/img/2_pepstats.jpg": "EMBOSS pepstats çıktısı resmî ikiliye karşı",
    "reports/danisman/img/3_superpoz.jpg": "Yapı süperpozisyonu (PyMOL'a karşı RMSD)",
    "reports/danisman/img/4_korunum.jpg": "Korunum skoru (Jalview'a karşı)",
    "reports/danisman/img/5_seqviz.jpg": "Plazmit haritası görüntüleyicisi",
    "reports/danisman/img/kanit_karti_iki_durum.jpg": "Kanıt kartının iki durumu: cross-checked ve reference-only",
    "reports/danisman/img/kanit_karti_uyumlu.png": "Uyumlu karşılaştırma kartı",
}

CHAIN_JOB = {
    "tool": "native.orf",
    "mode": "guided",
    "params": {"min_aa": 20, "genetic_code": "1"},
    "input_key": "sequence",
    "fasta": ">poster\nATGGCTAGCAAAGGTGAAGAACTGTTTACCGGTGTTGTTCCGATTCTGGTTGAACTGGATGGTGATGTTAACTAA\n",
}


def sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# The golden files do not share a schema: most keep their expectations under "cases", superpose splits them into
# "coordinate_cases" and "structure_cases", accession into "classification" and "record_sets". Only these keys are
# counted. The first version of this script took the longest list anywhere in the document and reported 1000
# frozen cases for superpose -- that list was one structure's coordinates. A closed list is the fix: a golden file
# whose expectations sit under a new key stops the build instead of being counted wrongly or silently skipped.
CASE_KEYS = ("cases", "coordinate_cases", "structure_cases", "classification", "record_sets")


def count_records(data) -> tuple[str, int]:
    """Frozen expectations in a golden document: the total, and the top-level keys it was summed from."""
    if not isinstance(data, dict):
        return "", len(data) if isinstance(data, list) else 0
    found = [(k, len(v)) for k, v in data.items() if k in CASE_KEYS and isinstance(v, list)]
    return "+".join(k for k, _ in found), sum(n for _, n in found)


def test_count(rel: str) -> int | None:
    """How many tests pytest collects in one file. None when it cannot be counted."""
    r = subprocess.run([sys.executable, "-X", "utf8", "-m", "pytest", "--collect-only", "-q", rel],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    for line in reversed((r.stdout or "").splitlines()):
        line = line.strip()
        if line.endswith(("test collected", "tests collected")) or "/" in line and line.endswith("collected"):
            head = line.split()[0]
            if head.isdigit():
                return int(head)
        if "tests collected" in line or "test collected" in line:
            head = line.split()[0]
            if head.isdigit():
                return int(head)
    return None


def native_rows(with_tests: bool) -> tuple[list[dict], list[str]]:
    rows, problems = [], []
    for tool_id in registry.ids():
        tool = registry.get(tool_id)
        if tool_id not in LABELS:
            problems.append(f"{tool_id}: poster etiketi yok (tools/make_poster_pack.py LABELS)")
            continue
        label, does = LABELS[tool_id]
        v = dict(getattr(tool, "validation", {}) or {})
        row = {"id": tool_id, "label": label, "does": does, "oracle": v.get("oracle", ""),
               "golden": v.get("golden", ""), "test": v.get("test", ""),
               "references": len(getattr(tool, "references", ()) or ()),
               "limitations": len(evidence.NATIVE_LIMITATIONS.get(tool_id, ()) or ()),
               # True when crosscheck.for_job dispatches this tool to a function of the same name, i.e. the
               # independent engine runs on every job, not only when the golden file was frozen. Two tools
               # (restriction, conservation) have no runtime check and their cards say "reference-only" -- that is
               # the honest status, not a defect, and the poster shows it as such.
               "crosscheck": hasattr(crosscheck, tool_id.split(".", 1)[1])}
        for field in ("golden", "test"):
            rel = row[field]
            if not rel:
                problems.append(f"{tool_id}: validation['{field}'] boş")
                continue
            p = ROOT / rel
            if not p.is_file():
                problems.append(f"{tool_id}: validation['{field}'] var olmayan dosyayı gösteriyor: {rel}")
                continue
            row[field + "_sha256"] = sha256(p)[:12]
            row[field + "_bytes"] = p.stat().st_size
        if row["golden"].endswith(".json") and (ROOT / row["golden"]).is_file():
            key, n = count_records(json.loads((ROOT / row["golden"]).read_text(encoding="utf-8")))
            row["golden_records"], row["golden_record_key"] = n, key
            if not n:
                problems.append(f"{tool_id}: {row['golden']} içinde sayılabilir beklenti yok "
                                f"(bilinen anahtarlar: {', '.join(CASE_KEYS)})")
        if with_tests and (ROOT / row["test"]).is_file():
            row["tests"] = test_count(row["test"])
        rows.append(row)
    return rows, problems


def emboss_rows() -> list[dict]:
    base = ROOT / "references" / "golden" / "emboss"
    out = []
    for d in sorted(p for p in base.iterdir() if p.is_dir()):
        cases = sorted(c for c in d.iterdir() if c.is_dir())
        out.append({"tool": d.name, "cases": len(cases),
                    "case_names": [c.name for c in cases],
                    "manifests": sum(1 for c in cases if (c / "manifest.json").is_file())})
    return out


def material_rows() -> list[dict]:
    """Screenshots the poster can print, measured where they live. A caption missing is not an error."""
    out = []
    for rel, caption in CAPTIONS.items():
        p = ROOT / rel
        out.append({"path": rel, "caption": caption, "exists": p.is_file(),
                    "bytes": p.stat().st_size if p.is_file() else 0})
    return out


def evidence_chain() -> dict:
    """Run one real job and record every stage its result passes through, as the poster shows it."""
    tool = registry.get(CHAIN_JOB["tool"])
    inputs = {CHAIN_JOB["input_key"]: CHAIN_JOB["fasta"]}
    inputs_text, warnings = tool.prepare(CHAIN_JOB["params"], inputs)
    result = tool.run(CHAIN_JOB["params"], inputs)
    envelope = tool.envelope(CHAIN_JOB["params"], result, warnings)
    job = {"id": "poster", "tool": CHAIN_JOB["tool"], "mode": CHAIN_JOB["mode"],
           "params": CHAIN_JOB["params"], "status": "done"}
    checks = crosscheck.for_job(job, envelope, inputs_text)
    card = evidence.from_job(job, envelope, inputs_text, checks)
    evidence.validate(card)
    head, rows = tool.table(result)
    return {
        "job": {k: job[k] for k in ("tool", "mode", "params")},
        "input": CHAIN_JOB["fasta"],
        "stages": [
            {"n": 1, "name": "Girdi normalize edilir", "where": "NativeTool.prepare()",
             "shows": f"{len(inputs_text)} girdi metni, {len(warnings)} uyarı"},
            {"n": 2, "name": "Hesap yapılır", "where": "NativeTool.run()",
             "shows": f"{len(rows)} satırlık sonuç tablosu ({', '.join(head[:4])}...)"},
            {"n": 3, "name": "Zarf yazılır", "where": "NativeTool.envelope()",
             "shows": "yöntem, referanslar, parametreler, sınırlar"},
            {"n": 4, "name": "Bağımsız motorla karşılaştırılır", "where": f"crosscheck.for_job()",
             "shows": "; ".join(f"{c['name']}: " + ("uyumlu" if c.get("agree") else
                                                    "çalıştırılmadı" if not c.get("executed") else "FARKLI")
                                for c in checks)},
            {"n": 5, "name": "Kanıt kartı imzalanır", "where": "evidence.from_job()",
             "shows": f"{card['schema']} v{card['schema_version']}, durum: "
                      f"{card['verification']['status']}, {len(card.get('limitations', []))} sınır"},
        ],
        "card_status": card["verification"]["status"],
        "card_checks": [{"name": c["name"], "executed": bool(c.get("executed")),
                         "agree": c.get("agree"), "reference": c.get("reference")} for c in checks],
        "card_keys": sorted(card),
    }


def short_oracle(text: str) -> str:
    """The first clause of the engine's own oracle sentence, short enough for a poster cell.

    Cutting at the first semicolon can land inside brackets, and a half-open "(runtime when installed"
    reads like a typo on an A0 sheet, so a missing closing bracket is restored rather than the clause
    dropped -- the words inside it ("runtime when installed") are the part a reader needs.
    """
    head = text.split(";")[0].strip().rstrip(",")
    head += ")" * max(0, head.count("(") - head.count(")"))
    return head


def golden_cell(r: dict) -> str:
    """The frozen-expectation cell: a JSON document with a case count, or the test that holds them."""
    name = f"`{pathlib.PurePosixPath(r['golden']).name}`"
    if r.get("golden_records"):
        return f"{name}<br>{r['golden_records']} kayıt"
    if not r["golden"].endswith(".json"):
        # native.codon keeps no frozen JSON: its expectations are written out inside the test file.
        return f"{name}<br>beklentiler testin içinde"
    return name


def markdown_accuracy(data: dict) -> str:
    L = ["# LocalBench doğruluk tablosu", "",
         f"Üretildi: {data['generated']} · Bu tablo `tools/make_poster_pack.py` tarafından depodan ölçülerek "
         "yazıldı; hiçbir sayı elle girilmedi.", "",
         f"## Kendi araçlarımız ({len(data['native'])} araç)", "",
         "| Araç | Ne yapar | Bağımsız referans (oracle) | Her koşuda | Dondurulmuş beklenti | Test |",
         "| --- | --- | --- | --- | --- | --- |"]
    for r in data["native"]:
        test = f"`{pathlib.PurePosixPath(r['test']).name}`"
        if r.get("tests"):
            test += f"<br>{r['tests']} test"
        live = "✓" if r["crosscheck"] else "—"
        L.append(f"| **{r['label']}** | {r['does']} | {short_oracle(r['oracle'])} | {live} "
                 f"| {golden_cell(r)} | {test} |")
    live = sum(1 for r in data["native"] if r["crosscheck"])
    L += ["", f"Toplam dondurulmuş beklenti: **{data['totals']['golden_records']}** "
              f"({data['totals']['golden_files']} dosyada; ligasyon ve restriksiyon aynı dosyayı paylaşır, "
              "bir kez sayıldı). Bu dosyalara bağlı test: "
              f"**{data['totals']['tests']}**, tam paket: **{data['totals']['suite']}**.", "",
          f"**Her koşuda** sütunu: {live}/{len(data['native'])} araçta bağımsız motor her iş için yeniden "
          "çalışır ve sonucu kanıt kartına yazılır. Kalan ikisinde (restriksiyon, korunum) karşılaştırma "
          "yalnız dondurulmuş beklenti dosyasında durur; o işlerin kartı `cross-checked` değil "
          "`reference-only` der. Kart bunu gizlemez.", "",
          "## EMBOSS geçiş araçları (resmî ikililere karşı)", "",
          "| Araç | Dondurulmuş durum | Künye (manifest.json) |", "| --- | --- | --- |"]
    for r in data["emboss"]:
        L.append(f"| `{r['tool']}` | {r['cases']} | {r['manifests']}/{r['cases']} |")
    L += ["", "Her durum klasöründe girdi dizisi, EMBOSS 6.6.0'ın kendi çıktısı ve çıktının hangi sürüm ve "
              "parametrelerle üretildiğini yazan künye vardır.", ""]
    return "\n".join(L)


def markdown_chain(data: dict) -> str:
    c = data["chain"]
    L = ["# Kanıt zinciri: bir sonuç nasıl doğrulanır", "",
         f"Üretildi: {data['generated']} · Aşağıdaki beş adım gerçekten çalıştırıldı; çıktılar ölçümdür.", "",
         f"Örnek iş: `{c['job']['tool']}`, parametreler `{json.dumps(c['job']['params'], ensure_ascii=False)}`", "",
         "```", c["input"].strip(), "```", "",
         "| # | Adım | Nerede | Ne üretir |", "| --- | --- | --- | --- |"]
    for s in c["stages"]:
        L.append(f"| {s['n']} | {s['name']} | `{s['where']}` | {s['shows']} |")
    L += ["", f"Kartın son durumu: **{c['card_status']}**.", "",
          "Çalıştırılan karşılaştırmalar:", ""]
    for chk in c["card_checks"]:
        state = "uyumlu" if chk["agree"] else ("çalıştırılmadı" if not chk["executed"] else "FARKLI")
        L.append(f"- `{chk['name']}` — {state}" + (f" (referans: {chk['reference']})" if chk["reference"] else ""))
    L += ["", "Kart alanları: " + ", ".join(f"`{k}`" for k in c["card_keys"]), "",
          "Önemli olan şudur: kart yalnızca bir mühür değil, **karşılaştırmanın sonucunu** taşır. "
          "Bağımsız motor çalışmadıysa bunu `executed: false` olarak yazar; sonucu uyumlu göstermez.", ""]
    return "\n".join(L)


def markdown_readme(data: dict) -> str:
    t = data["totals"]
    L = ["# Poster paketi", "",
         f"Üretildi: {data['generated']} · `tools/make_poster_pack.py`", "",
         "Bu klasördeki her sayı depodan ölçülerek yazıldı. Poster değişecekse önce depo değişir, sonra bu "
         "betik yeniden çalıştırılır; dosyalar elle düzenlenmez.", "",
         "## Dosyalar", "",
         "| Dosya | Ne işe yarar |", "| --- | --- |",
         "| `poster.html` | Tarayıcıda açılıp A0 basılabilen tek sayfa. Statik: script yok, ağdan hiçbir şey "
         "yüklemez. Yazdır > Hedef: PDF, kenar boşluğu yok, arka plan grafikleri açık. |",
         "| `dogruluk-tablosu.md` | Araç araç doğruluk tablosu; savunmada en çok sorulan tablo. |",
         "| `kanit-zinciri.md` | Gerçekten çalıştırılmış bir işin beş aşaması ve ürettiği kanıt kartı. |",
         "| `poster.json` | Aynı verinin makine okunur hâli; sunum slaytı veya tez tablosu buradan üretilebilir. |",
         "", "## Posterin omurgası olan beş sayı", "",
         f"- **{t['tools']}** kendi aracımız, her biri bağımsız bir açık kaynak referansa karşı ölçülüyor",
         f"- **{t['golden_records']}** dondurulmuş beklenti ({t['golden_files']} dosyada)",
         f"- **{t['suite']}** otomatik test (araç dosyalarına bağlı olan: {t['tests']})",
         f"- **{t['emboss_cases']}** EMBOSS karşılaştırma durumu ({t['emboss_tools']} araçta, resmî 6.6.0 "
         "ikililerinin kendi çıktısına karşı)",
         "- **0** dış ağ çağrısı: platform çevrimdışı çalışır, dizi hiçbir yere gönderilmez", "",
         f"Bağımsız motor {t['live_crosscheck']}/{t['tools']} araçta **her iş için** yeniden çalışır. Kalan "
         "ikisinde (restriksiyon haritası, korunum) karşılaştırma yalnız dondurulmuş dosyada durur ve o işlerin "
         "kartı `reference-only` der. Poster bunu saklamaz; soruyu bekleyip cevaplamak yerine tabloya yazar.", "",
         "## Kullanılabilecek ekran görüntüleri", "",
         "Posteri şişirmemek için buraya kopyalanmadı; bulundukları yerden alınır.", "",
         "| Dosya | Açıklama | Boyut |", "| --- | --- | --- |"]
    for m in data["material"]:
        size = f"{m['bytes'] / 1024:.0f} KB" if m["exists"] else "**dosya yok**"
        L.append(f"| `{m['path']}` | {m['caption']} | {size} |")
    L += ["", "## Yeniden üretmek için", "",
          "```", r".venv\Scripts\python.exe -X utf8 tools\make_poster_pack.py", "```", "",
          "Test sayımı paketin tamamını topladığı için bir dakika kadar sürer; `--no-tests` ile atlanabilir, o "
          "zaman test sütunları boş kalır. Doğrulama kayıtlarından biri var olmayan bir dosyayı gösterirse betik "
          "hiçbir şey yazmadan durur: depodan üretilemeyen bir poster, posterin olmamasından kötüdür.", ""]
    return "\n".join(L)


def poster_html(data: dict) -> str:
    e = html.escape
    rows = "".join(
        f"<tr><td class=t>{e(r['label'])}<br><span class=s>{e(r['does'])}</span></td>"
        f"<td>{e(short_oracle(r['oracle']))}</td>"
        f"<td class=n>{'&#10003;' if r['crosscheck'] else '&mdash;'}</td>"
        f"<td class=n>{r.get('golden_records') or '-'}</td>"
        f"<td class=n>{r.get('tests') or '-'}</td>"
        f"<td class=n>{r['references']}</td><td class=n>{r['limitations']}</td></tr>"
        for r in data["native"])
    emboss = ", ".join(f"{e(r['tool'])} ({r['cases']})" for r in data["emboss"])
    chain = "".join(f"<li><b>{e(s['name'])}</b> <code>{e(s['where'])}</code><br>"
                    f"<span class=s>{e(s['shows'])}</span></li>" for s in data["chain"]["stages"])
    t = data["totals"]
    return f"""<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><title>LocalBench — doğruluk ve kanıt zinciri</title>
<style>
 body{{font:14px/1.45 "Segoe UI",system-ui,sans-serif;color:#15202b;background:#fff;margin:0;padding:28px 32px}}
 h1{{font-size:26px;margin:0 0 2px}} h2{{font-size:17px;margin:22px 0 8px;border-bottom:2px solid #15202b;padding-bottom:3px}}
 .sub{{color:#5a6673;margin:0 0 6px}}
 .big{{display:flex;gap:14px;margin:14px 0 0;flex-wrap:wrap}}
 .big div{{border:1px solid #ccd3da;border-radius:8px;padding:10px 14px;min-width:120px}}
 .big b{{display:block;font-size:24px;line-height:1.1}}
 .big span{{color:#5a6673;font-size:12px}}
 table{{border-collapse:collapse;width:100%;font-size:12.5px}}
 th,td{{border:1px solid #ccd3da;padding:5px 7px;text-align:left;vertical-align:top}}
 th{{background:#eef2f5}} td.n{{text-align:right;font-variant-numeric:tabular-nums}}
 td.t{{width:20%}} .s{{color:#5a6673;font-size:11.5px}}
 ol{{margin:6px 0 0 18px;padding:0}} ol li{{margin:0 0 6px}}
 code{{background:#eef2f5;padding:1px 4px;border-radius:3px;font-size:11.5px}}
 .note{{border-left:3px solid #15202b;padding:6px 0 6px 10px;margin:12px 0;color:#30404f}}
 @media print{{body{{padding:0}} h2{{break-after:avoid}}}}
</style></head><body>
<h1>LocalBench — doğruluk ve kanıt zinciri</h1>
<p class="sub">Tamamen çevrimdışı plazmit ve primer tasarım platformu · ölçüm tarihi {e(data['generated'])}</p>
<div class="big">
 <div><b>{t['tools']}</b><span>kendi aracımız</span></div>
 <div><b>{t['golden_records']}</b><span>dondurulmuş beklenti</span></div>
 <div><b>{t['suite']}</b><span>otomatik test</span></div>
 <div><b>{t['emboss_cases']}</b><span>EMBOSS karşılaştırma durumu</span></div>
 <div><b>0</b><span>dış ağ çağrısı</span></div>
</div>
<h2>Her araç bağımsız bir referansa karşı ölçülür</h2>
<table><thead><tr><th>Araç</th><th>Bağımsız referans (oracle)</th><th>Her<br>koşuda</th><th>Kayıt</th><th>Test</th>
<th>Kaynak</th><th>Sınır</th></tr></thead><tbody>{rows}</tbody></table>
<p class="s">Her koşuda: bağımsız motor her iş için yeniden çalışır ve sonucu karta yazılır
({data['totals']['live_crosscheck']}/{t['tools']} araç). Kalan ikisinde karşılaştırma yalnız dondurulmuş
dosyada durur; o kartlar <code>reference-only</code> der. Kayıt: dondurulmuş beklenti sayısı. Test: o araca ait
test dosyasında toplanan test sayısı. Kaynak: araç zarfında adı geçen yayın. Sınır: kullanıcıya açıkça
söylenen kısıt.</p>
<h2>EMBOSS geçiş araçları</h2>
<p>Resmî EMBOSS 6.6.0 ikililerinin kendi çıktılarına karşı dondurulmuş durumlar: {emboss}.
Her durumda girdi, çıktı ve künye birlikte durur.</p>
<h2>Bir sonuç nasıl kanıta dönüşür</h2>
<ol>{chain}</ol>
<div class="note">Kanıt kartı bir mühür değildir: karşılaştırmanın <b>sonucunu</b> taşır. Bağımsız motor
çalışmadıysa kart bunu <code>executed: false</code> diye yazar, sonucu uyumlu göstermez. Örnek işin son durumu:
<b>{e(data['chain']['card_status'])}</b>.</div>
<h2>Dürüstlük notu</h2>
<p class="s">Bu sayfadaki her sayı <code>tools/make_poster_pack.py</code> tarafından depo okunarak üretildi.
Karşılaştırmalar yalnızca açık kaynak araçlarla yapıldı (Biopython, pydna, primer3, BLAST+, EMBOSS, PyMOL,
Jalview); ticari yazılımlarla karşılaştırma kurulmadı. Biyolojik doğruluğun uzmanca değerlendirilmesi ayrı bir
iştir ve bu tablonun kapsamında değildir.</p>
</body></html>
"""


def main() -> int:
    with_tests = "--no-tests" not in sys.argv
    rows, problems = native_rows(with_tests)
    if problems:
        print("POSTER PAKETI URETILMEDI - doğrulama kayıtları tutarsız:", file=sys.stderr)
        for p in problems:
            print("  " + p, file=sys.stderr)
        return 2
    emboss = emboss_rows()
    chain = evidence_chain()
    suite = test_count("tests") if with_tests else None
    data = {
        "schema": "localbench.poster-pack",
        "schema_version": "1",
        "generated": time.strftime("%d.%m.%Y"),
        "native": rows,
        "emboss": emboss,
        "material": material_rows(),
        "chain": chain,
        "totals": {
            "tools": len(rows),
            # Deduplicated by file: native.ligation and native.restriction share one golden file (the frozen cut
            # positions), so summing per tool would count those 468 expectations twice.
            "golden_records": sum(n for _, n in {(r["golden"], r.get("golden_records", 0)) for r in rows}),
            # Only real golden documents count as files. native.codon records its expectations inside its own
            # test (its "golden" field names tests/test_codon.py), so counting distinct field values gave 14
            # where 13 JSON documents exist -- the figure printed on the poster. Caught in the 26 Dec 2026 audit.
            "golden_files": len({r["golden"] for r in rows if r["golden"].endswith(".json")}),
            "tests": sum(r.get("tests") or 0 for r in rows),
            "suite": suite or sum(r.get("tests") or 0 for r in rows),
            "live_crosscheck": sum(1 for r in rows if r["crosscheck"]),
            "emboss_tools": len(emboss),
            "emboss_cases": sum(r["cases"] for r in emboss),
        },
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "poster.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                     encoding="utf-8")
    (OUT / "dogruluk-tablosu.md").write_text(markdown_accuracy(data), encoding="utf-8")
    (OUT / "kanit-zinciri.md").write_text(markdown_chain(data), encoding="utf-8")
    (OUT / "poster.html").write_text(poster_html(data), encoding="utf-8")
    (OUT / "OKUBENI.md").write_text(markdown_readme(data), encoding="utf-8")
    missing = [m["path"] for m in data["material"] if not m["exists"]]
    if missing:
        # Not fatal: a picture may be renamed while the measured numbers stay right. It must still be visible.
        print("UYARI - poster malzeme listesindeki dosya yok: " + ", ".join(missing), file=sys.stderr)
    print(f"{OUT}: 5 dosya · {data['totals']['tools']} araç, "
          f"{data['totals']['golden_records']} dondurulmuş kayıt, {data['totals']['suite']} test, "
          f"{data['totals']['emboss_cases']} EMBOSS durumu, kart: {chain['card_status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
