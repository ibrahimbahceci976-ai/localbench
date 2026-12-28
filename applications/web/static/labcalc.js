/* LocalBench laboratuvar hesapları ("Hesaplar" görünümü).

   Niçin bu panel hesabı kendisi yapıyor:
     Diğer panellerin kuralı "motor hesaplar, panel gösterir"dir; çünkü orada bir biyolojik model vardır
     (ORF bulma, kesim, Tm). Bu sayfadaki altı hesabın hiçbirinde model yok: hepsi birim çevirme ve dört
     işlem. Tezgâh başında her tuş vuruşunda iş kuyruğuna gidip dönmek bu hesapları yavaşlatır ve bir şey
     kazandırmaz. Bu yüzden hesap burada, tarayıcıda yapılır; karşılığında:
       - her sonucun yanında kullanılan formül ve sabitin kaynağı yazılır,
       - kullanılan sabitler tek yerde (LC_CONST) ve testte adıyla kontrol edilir,
       - saf yardımcılar node altında bağımsız hesaplanmış değerlerle sınanır (tests/test_labcalc.py).

   Bu sayfa laboratuvar protokolünün yerine geçmez: antibiyotik çalışma derişimleri ve saflık oranları
   yaygın değerlerdir, kullanıcının kendi protokolü esastır. Panel bunu ekranda da yazar.

   Ağ kullanmaz, iş kuyruğuna girmez, çevrimdışı çalışır. */

const LC_KEY = "localbench-calc-v1";

/* ---------------------------------------------------------------- sabitler ve kaynakları */
const LC_CONST = {
  bp_mw: 617.96,              // bir DNA baz çiftinin ortalama kütlesi (serbest asit / anhidr, NEBioCalculator), g/mol
  bp_ends: 36.04,             // çift sarmalın 5'-OH uçları için düzeltme, g/mol
  dntp_mw: { A: 313.21, T: 304.20, C: 289.18, G: 329.21 },   // anhidr nükleozid-5'-monofosfat, g/mol
  oligo_corr: 61.96,          // oligo zincirinde fazladan sayılan HPO2 çıkarımı, g/mol
  avogadro: 6.02214076e23,    // mol⁻¹, SI tanımı gereği tam sayı
  od_factor: { dsdna: 50, ssdna: 33, rna: 40 },              // A260 = 1 (1 cm) karşılığı µg/mL
  rcf_k: 1.118e-5             // RCF = k · yarıçap(cm) · devir²
};
const LC_SRC = {
  bp: "MW = bç × 617,96 + 36,04 g/mol (baz çifti ortalama kütlesi, serbest asit / anhidr — NEBioCalculator; uç düzeltmesi dâhil)",
  oligo: "MW = Σ(baz kütleleri) − 61,96 g/mol (A 313,21 · T 304,20 · C 289,18 · G 329,21)",
  od: "A260 = 1 (1 cm yol): çift sarmal DNA 50, tek sarmal DNA 33, RNA 40 µg/mL",
  rcf: "RCF = 1,118 × 10⁻⁵ × yarıçap(cm) × devir(dk⁻¹)²",
  ab: "Çalışma derişimleri yaygın kullanılan değerlerdir; laboratuvarınızın protokolü esastır",
  avogadro: "Avogadro sabiti = 6,02214076 × 10²³ mol⁻¹ (SI tam tanımı)"
};

/* Yaygın antibiyotik çalışma derişimleri (µg/mL). Varsayılan, öneri değil: kullanıcı değiştirebilir. */
const LC_AB = {
  "Ampisilin": 100, "Karbenisilin": 100, "Kanamisin": 50, "Spektinomisin": 50,
  "Kloramfenikol": 25, "Tetrasiklin": 10, "Gentamisin": 10, "Zeosin": 25
};

/* ---------------------------------------------------------------- birimler */
const LC_VOL = { "L": 1, "mL": 1e-3, "µL": 1e-6 };                      // litre cinsinden
const LC_MOLAR = { "M": 1, "mM": 1e-3, "µM": 1e-6, "nM": 1e-9 };        // mol/L cinsinden
const LC_MASSC = { "mg/mL": 1, "µg/µL": 1, "µg/mL": 1e-3, "ng/µL": 1e-3, "ng/mL": 1e-6 };   // mg/mL cinsinden

/* Bir derişim biriminin ailesi ve taban çarpanı. Bilinmeyen birim null döner (çağıran hata verir). */
function lcConcUnit(u) {
  const k = String(u == null ? "" : u);
  if (Object.prototype.hasOwnProperty.call(LC_MOLAR, k)) return { family: "molar", factor: LC_MOLAR[k], unit: k };
  if (Object.prototype.hasOwnProperty.call(LC_MASSC, k)) return { family: "mass", factor: LC_MASSC[k], unit: k };
  return null;
}
function lcVolUnit(u) {
  const k = String(u == null ? "" : u);
  return Object.prototype.hasOwnProperty.call(LC_VOL, k) ? { factor: LC_VOL[k], unit: k } : null;
}
/* Gerçekten boş bırakılmış alan: null, undefined ya da yalnız boşluk. */
function lcIsEmpty(v) {
  return v == null || String(v).trim() === "";
}
/* Sayısal girdi ayrıştırıcı: boşsa null, geçersiz metinse NaN, geçerliyse sonlu Number döner.
   Birim ekli veya hatalı metinler ("10x", "10%", "2 uL", "abc") sessizce boş sayılmaz. */
function lcParseNum(v) {
  if (lcIsEmpty(v)) return null;
  if (typeof v === "number") return isFinite(v) ? v : NaN;
  const raw = String(v).trim();
  if (raw.includes(",") && raw.includes(".")) return NaN;
  const normalized = raw.replace(",", ".");
  if (!/^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$/.test(normalized)) return NaN;
  const n = Number(normalized);
  return isFinite(n) ? n : NaN;
}
/* Pozitif tam sayı ayrıştırıcı (ör. DNA uzunluğu bç): nokta/virgül ("3.000", "3,5") ve birim ekini reddeder. */
function lcParsePosInt(v) {
  if (lcIsEmpty(v)) return null;
  if (typeof v === "number") return Number.isSafeInteger(v) && v > 0 ? v : NaN;
  const s = String(v).trim();
  if (!/^\d+$/.test(s)) return NaN;
  const n = Number(s);
  return Number.isSafeInteger(n) && n > 0 ? n : NaN;
}

/* ---------------------------------------------------------------- biçimlendirme */
/* Türkçe ondalık ayırıcı ile, anlamlı basamağı koruyarak. 0,0001234 -> "0,0001234", 12345,6 -> "12.345,6" */
function lcNum(x, digits) {
  if (x == null || !isFinite(x)) return "—";
  const n = Number(x);
  if (n === 0) return "0";
  const a = Math.abs(n);
  const d = digits != null ? digits
    : a >= 1e5 ? 0 : a >= 1000 ? 1 : a >= 1 ? 2 : Math.min(8, 3 - Math.floor(Math.log10(a)));
  const s = n.toFixed(Math.max(0, Math.min(12, d)));
  const trimmed = s.indexOf(".") >= 0 ? s.replace(/0+$/, "").replace(/\.$/, "") : s;
  const [int, frac] = trimmed.split(".");
  const grouped = int.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return frac ? `${grouped},${frac}` : grouped;
}
/* Litre cinsinden hacmi okunur birime çevirir: 2e-6 L -> {value:2, unit:"µL"} */
function lcVolAuto(litres) {
  const v = Number(litres);
  if (!isFinite(v)) return { value: NaN, unit: "µL" };
  const a = Math.abs(v);
  if (a >= 1) return { value: v, unit: "L" };
  if (a >= 1e-3) return { value: v / 1e-3, unit: "mL" };
  return { value: v / 1e-6, unit: "µL" };
}

/* ---------------------------------------------------------------- 1. seyreltme: C1·V1 = C2·V2 */
/* Alanlardan tam olarak biri boş olmalı; boş olan hesaplanır. c1 ile c2 aynı birim ailesinden olmalı. */
function lcDilution(f) {
  const keys = ["c1", "v1", "c2", "v2"];
  const labels = {
    c1: "Başlangıç derişimi (C₁)",
    v1: "Alınacak hacim (V₁)",
    c2: "Hedef derişimi (C₂)",
    v2: "Son hacim (V₂)"
  };
  const blanks = [];
  const val = {};
  for (const k of keys) {
    if (lcIsEmpty(f[k])) { blanks.push(k); continue; }
    const n = lcParseNum(f[k]);
    if (!isFinite(n)) return { error: `${labels[k]} geçerli bir sayı değil: "${String(f[k]).trim()}"` };
    val[k] = n;
  }
  if (blanks.length === 0) return { error: "Hesaplanacak alanı boş bırakın: dördü birden verilemez." };
  if (blanks.length > 1) return { error: `Tam olarak bir alan boş kalmalı; şu an ${blanks.length} alan boş.` };
  const cu1 = lcConcUnit(f.c1u), cu2 = lcConcUnit(f.c2u);
  const vu1 = lcVolUnit(f.v1u), vu2 = lcVolUnit(f.v2u);
  if (!cu1 || !cu2) return { error: "Derişim birimi tanınmadı." };
  if (!vu1 || !vu2) return { error: "Hacim birimi tanınmadı." };
  if (cu1.family !== cu2.family)
    return { error: `Başlangıç ${cu1.unit} (${cu1.family === "molar" ? "molar" : "kütle"}), hedef ${cu2.unit} ` +
      `(${cu2.family === "molar" ? "molar" : "kütle"}): çevirmek için molekül ağırlığı gerekir, bu hesap yapmaz.` };
  for (const k of Object.keys(val)) if (val[k] <= 0) return { error: "Değerler sıfırdan büyük olmalı." };
  const c1 = val.c1 == null ? null : val.c1 * cu1.factor, c2 = val.c2 == null ? null : val.c2 * cu2.factor;
  const v1 = val.v1 == null ? null : val.v1 * vu1.factor, v2 = val.v2 == null ? null : val.v2 * vu2.factor;
  const want = blanks[0];
  let base;
  if (want === "c1") base = (c2 * v2) / v1;
  else if (want === "v1") base = (c2 * v2) / c1;
  else if (want === "c2") base = (c1 * v1) / v2;
  else base = (c1 * v1) / c2;
  const unit = want === "c1" ? cu1 : want === "v1" ? vu1 : want === "c2" ? cu2 : vu2;
  const out = { field: want, value: base / unit.factor, unit: unit.unit, base,
    formula: "C₁ · V₁ = C₂ · V₂" };
  const fc1 = want === "c1" ? base : c1, fc2 = want === "c2" ? base : c2;
  const fv1 = want === "v1" ? base : v1, fv2 = want === "v2" ? base : v2;
  if (fc2 > fc1) out.warn = "Hedef derişim başlangıçtan yüksek: seyreltmeyle derişim artırılamaz.";
  else if (fv1 > fv2) out.warn = "Alınacak hacim son hacimden büyük çıktı; girdileri gözden geçirin.";
  else {
    const add = fv2 - fv1;
    const a = lcVolAuto(add);
    out.solvent = add;
    out.solvent_text = `${lcNum(a.value)} ${a.unit} çözücü eklenir`;
  }
  out.fold = fc1 / fc2;
  return out;
}

/* ---------------------------------------------------------------- 2. kütle ↔ mol (ng ↔ pmol) */
function lcDsDnaMw(bp) {
  const n = lcParsePosInt(bp);
  if (n == null || !isFinite(n)) return null;
  return n * LC_CONST.bp_mw + LC_CONST.bp_ends;
}
/* Oligo molekül ağırlığı, diziden. ACGT dışı harf hatadır (N'nin kütlesi yoktur). */
function lcOligoMw(seq) {
  const s = String(seq == null ? "" : seq).toUpperCase().replace(/[\s\d]/g, "");
  if (!s) return { error: "Dizi boş." };
  const bad = s.replace(/[ACGT]/g, "");
  if (bad) return { error: `Dizide ACGT dışı harf var: ${Array.from(new Set(bad)).join(", ")}` };
  let mw = -LC_CONST.oligo_corr;
  const counts = { A: 0, C: 0, G: 0, T: 0 };
  for (const ch of s) { counts[ch] += 1; mw += LC_CONST.dntp_mw[ch]; }
  return { mw, length: s.length, counts };
}
/* kind: "dsdna" (bp gerekir) · "oligo" (seq gerekir) · "mw" (mw doğrudan verilir) */
function lcMolMass(f) {
  const kind = f.kind || "dsdna";
  if (kind === "dsdna") {
    if (lcIsEmpty(f.bp)) return { error: "Uzunluğu baz çifti olarak girin." };
    const bp = lcParsePosInt(f.bp);
    if (!isFinite(bp)) return { error: `Uzunluk (bç) nokta veya virgül olmadan pozitif tam sayı olmalı (ör. 3000): "${String(f.bp).trim()}"` };
    return { mw: lcDsDnaMw(bp), note: LC_SRC.bp, length: bp, unit: "bç" };
  }
  if (kind === "oligo") {
    const r = lcOligoMw(f.seq);
    if (r.error) return r;
    return { mw: r.mw, note: LC_SRC.oligo, length: r.length, unit: "nt", counts: r.counts };
  }
  if (lcIsEmpty(f.mw)) return { error: "Molekül ağırlığını g/mol olarak girin." };
  const mw = lcParseNum(f.mw);
  if (!isFinite(mw)) return { error: `Molekül ağırlığı geçerli bir sayı değil: "${String(f.mw).trim()}"` };
  if (mw <= 0) return { error: "Molekül ağırlığını g/mol olarak girin." };
  return { mw, note: "Molekül ağırlığı elle girildi", length: null, unit: "" };
}
/* ng -> pmol veya pmol -> ng; hangisi boşsa o hesaplanır. */
function lcNgPmol(f) {
  const m = lcMolMass(f);
  if (m.error) return m;
  const haveNg = !lcIsEmpty(f.ng), havePmol = !lcIsEmpty(f.pmol);
  let ng = null, pmol = null;
  if (haveNg) {
    ng = lcParseNum(f.ng);
    if (!isFinite(ng)) return { error: `Kütle (ng) geçerli bir sayı değil: "${String(f.ng).trim()}"` };
  }
  if (havePmol) {
    pmol = lcParseNum(f.pmol);
    if (!isFinite(pmol)) return { error: `Miktar (pmol) geçerli bir sayı değil: "${String(f.pmol).trim()}"` };
  }
  if (haveNg === havePmol)
    return { error: haveNg ? "ng ve pmol birlikte verilemez: biri boş kalmalı." : "ng ya da pmol girin." };
  const out = { mw: m.mw, note: m.note, length: m.length, length_unit: m.unit };
  if (haveNg) {
    if (ng <= 0) return { error: "Kütle sıfırdan büyük olmalı." };
    out.ng = ng; out.pmol = (ng * 1000) / m.mw; out.field = "pmol";
    out.formula = "pmol = ng × 1000 / MW";
  } else {
    if (pmol <= 0) return { error: "Mol miktarı sıfırdan büyük olmalı." };
    out.pmol = pmol; out.ng = (pmol * m.mw) / 1000; out.field = "ng";
    out.formula = "ng = pmol × MW / 1000";
  }
  out.molecules = (out.ng * 1e-9 / m.mw) * LC_CONST.avogadro;
  return out;
}

/* ---------------------------------------------------------------- 3. OD260 → derişim */
function lcOd260(f) {
  if (lcIsEmpty(f.a260)) return { error: "A260 değerini girin." };
  const a260 = lcParseNum(f.a260);
  if (!isFinite(a260)) return { error: `A260 geçerli bir sayı değil: "${String(f.a260).trim()}"` };
  if (a260 <= 0) return { error: "A260 sıfırdan büyük olmalı." };
  const kind = f.kind || "dsdna";
  const factor = LC_CONST.od_factor[kind];
  if (factor == null) return { error: "Örnek türü tanınmadı." };
  let dil = 1;
  if (!lcIsEmpty(f.dilution)) {
    dil = lcParseNum(f.dilution);
    if (!isFinite(dil)) return { error: `Seyreltme katsayısı geçerli bir sayı değil: "${String(f.dilution).trim()}"` };
  }
  let path = 1;
  if (!lcIsEmpty(f.path)) {
    path = lcParseNum(f.path);
    if (!isFinite(path)) return { error: `Küvet yolu (cm) geçerli bir sayı değil: "${String(f.path).trim()}"` };
  }
  if (dil <= 0 || path <= 0) return { error: "Seyreltme katsayısı ve yol uzunluğu sıfırdan büyük olmalı." };
  let r280 = null;
  if (!lcIsEmpty(f.a280)) {
    const a280 = lcParseNum(f.a280);
    if (!isFinite(a280)) return { error: `A280 geçerli bir sayı değil: "${String(f.a280).trim()}"` };
    if (a280 <= 0) return { error: "A280 sıfırdan büyük olmalı (ölçülmediyse boş bırakın)." };
    r280 = a260 / a280;
  }
  let r230 = null;
  if (!lcIsEmpty(f.a230)) {
    const a230 = lcParseNum(f.a230);
    if (!isFinite(a230)) return { error: `A230 geçerli bir sayı değil: "${String(f.a230).trim()}"` };
    if (a230 <= 0) return { error: "A230 sıfırdan büyük olmalı (ölçülmediyse boş bırakın)." };
    r230 = a260 / a230;
  }
  const conc = a260 * factor * dil / path;           // µg/mL = ng/µL
  const out = { conc_ug_ml: conc, conc_ng_ul: conc, factor, dilution: dil, path,
    formula: "derişim (µg/mL) = A260 × katsayı × seyreltme / yol(cm)", note: LC_SRC.od };
  if (r280 != null) out.r280 = r280;
  if (r230 != null) out.r230 = r230;
  if (a260 > 1.5) out.warn = "A260 > 1,5: doğrusal aralığın dışında olabilir, örneği seyreltip ölçün.";
  return out;
}
/* Saflık yorumu — yaygın eşikler, mutlak ölçüt değil. */
function lcPurity(r280, kind) {
  if (r280 == null || !isFinite(r280)) return null;
  const target = kind === "rna" ? 2.0 : 1.8;
  const d = r280 - target;
  if (Math.abs(d) <= 0.1) return { ok: true, text: `A260/A280 ≈ ${lcNum(r280, 2)} · beklenen ${lcNum(target, 1)} civarı` };
  if (d < 0) {
    return { ok: false, text: `A260/A280 ${lcNum(r280, 2)} · ${lcNum(target, 1)} altı: protein ya da fenol bulaşması olabilir` };
  }
  if (kind === "rna") {
    return { ok: false, text: `A260/A280 ${lcNum(r280, 2)} · ${lcNum(target, 1)} üstü: düşük iyonik güç / pH veya spektrofotometre ölçüm sapması olabilir` };
  }
  return { ok: false, text: `A260/A280 ${lcNum(r280, 2)} · ${lcNum(target, 1)} üstü: RNA bulaşması olabilir` };
}

/* ---------------------------------------------------------------- 4. PCR karışımı (master mix) */
/* rows: [{name, stock, final, unit, inMix}] — stock ve final aynı birim ailesinden, oran birimsizdir.
   Kalıp (template) karışıma girmez, reaksiyon başına ayrı eklenir; su kalan hacmi tamamlar. */
function lcMasterMix(f) {
  if (lcIsEmpty(f.rxn_ul)) return { error: "Reaksiyon hacmini µL olarak girin." };
  const rxn = lcParseNum(f.rxn_ul);
  if (!isFinite(rxn)) return { error: `Reaksiyon hacmi (µL) geçerli bir sayı değil: "${String(f.rxn_ul).trim()}"` };
  if (rxn <= 0) return { error: "Reaksiyon hacmini µL olarak girin." };
  if (lcIsEmpty(f.n)) return { error: "Reaksiyon sayısı en az 1 olmalı." };
  const nRaw = lcParseNum(f.n);
  if (!isFinite(nRaw)) return { error: `Reaksiyon sayısı (n) geçerli bir sayı değil: "${String(f.n).trim()}"` };
  if (!Number.isSafeInteger(nRaw) || (typeof f.n === "string" && /[.,]/.test(f.n))) {
    return { error: `Reaksiyon sayısı (n) tam sayı olmalı (ör. 10): "${String(f.n).trim()}"` };
  }
  const n = nRaw;
  if (n <= 0) return { error: "Reaksiyon sayısı en az 1 olmalı." };
  let extra = 0;
  if (!lcIsEmpty(f.extra_pct)) {
    extra = lcParseNum(f.extra_pct);
    if (!isFinite(extra)) return { error: `Ölü hacim payı (%) geçerli bir sayı değil: "${String(f.extra_pct).trim()}"` };
  }
  if (extra < 0) return { error: "Ölü hacim payı negatif olamaz." };
  let tpl = 0;
  if (!lcIsEmpty(f.template_ul)) {
    tpl = lcParseNum(f.template_ul);
    if (!isFinite(tpl)) return { error: `Kalıp DNA hacmi (µL) geçerli bir sayı değil: "${String(f.template_ul).trim()}"` };
  }
  if (tpl < 0) return { error: "Kalıp hacmi negatif olamaz." };
  const factor = n * (1 + extra / 100);
  const rows = [];
  for (const r of (f.rows || [])) {
    const rName = r.name || "Bileşen";
    const sEmpty = lcIsEmpty(r.stock), fEmpty = lcIsEmpty(r.final);
    if (sEmpty && fEmpty) continue;
    const s = sEmpty ? null : lcParseNum(r.stock);
    if (!sEmpty && !isFinite(s)) return { error: `${rName}: stok derişimi geçerli bir sayı değil: "${String(r.stock).trim()}"` };
    const fin = fEmpty ? null : lcParseNum(r.final);
    if (!fEmpty && !isFinite(fin)) return { error: `${rName}: son derişim geçerli bir sayı değil: "${String(r.final).trim()}"` };
    if (sEmpty) return { error: `${rName}: stok derişimi eksik (kullanılmayacaksa her iki alanı boş bırakın).` };
    if (fEmpty) return { error: `${rName}: son derişim eksik (kullanılmayacaksa her iki alanı boş bırakın).` };
    if (s <= 0) return { error: `${rName}: stok derişimi sıfırdan büyük olmalı.` };
    if (fin <= 0) return { error: `${rName}: son derişim sıfırdan büyük olmalı.` };
    if (fin > s) return { error: `${rName}: son derişim (${lcNum(fin)}) stoktan (${lcNum(s)}) büyük olamaz.` };
    const per = fin / s * rxn;
    rows.push({ name: rName, stock: s, final: fin, unit: r.unit || "", fold: s / fin,
      per_rxn_ul: per, mix_ul: per * factor });
  }
  const used = rows.reduce((a, r) => a + r.per_rxn_ul, 0) + tpl;
  if (used > rxn + 1e-9)
    return { error: `Bileşenler ${lcNum(used)} µL tutuyor, reaksiyon hacmi ${lcNum(rxn)} µL: taşıyor.` };
  const water = rxn - used;
  return { rows, water_per_rxn_ul: water, water_mix_ul: water * factor, template_ul: tpl,
    factor, reactions: n, extra_pct: extra, rxn_ul: rxn,
    mix_total_ul: (rxn - tpl) * factor, per_rxn_mix_ul: rxn - tpl,
    formula: "bileşen hacmi = (son derişim / stok derişimi) × reaksiyon hacmi · karışım = × (n + ölü hacim)" };
}

/* ---------------------------------------------------------------- 5. stok çözeltiden çalışma derişimi */
function lcStock(f) {
  if (lcIsEmpty(f.stock) || lcIsEmpty(f.work) || lcIsEmpty(f.vol))
    return { error: "Stok derişimi, çalışma derişimi ve kültür hacmini girin." };
  const sRaw = lcParseNum(f.stock);
  if (!isFinite(sRaw)) return { error: `Stok derişimi geçerli bir sayı değil: "${String(f.stock).trim()}"` };
  const wRaw = lcParseNum(f.work);
  if (!isFinite(wRaw)) return { error: `Çalışma derişimi geçerli bir sayı değil: "${String(f.work).trim()}"` };
  const vRaw = lcParseNum(f.vol);
  if (!isFinite(vRaw)) return { error: `Kültür / çözelti hacmi geçerli bir sayı değil: "${String(f.vol).trim()}"` };
  const su = lcConcUnit(f.stock_u), wu = lcConcUnit(f.work_u), vu = lcVolUnit(f.vol_u);
  if (!su || !wu) return { error: "Derişim birimi tanınmadı." };
  if (!vu) return { error: "Hacim birimi tanınmadı." };
  if (su.family !== wu.family) return { error: "Stok ve çalışma derişimi aynı birim ailesinden olmalı." };
  const s = sRaw * su.factor, w = wRaw * wu.factor, v = vRaw * vu.factor;
  if (s <= 0 || w <= 0 || v <= 0) return { error: "Değerler sıfırdan büyük olmalı." };
  if (w > s) return { error: "Çalışma derişimi stoktan yüksek olamaz." };
  const add = w / s * v;
  const a = lcVolAuto(add);
  return { add_l: add, value: a.value, unit: a.unit, fold: s / w,
    formula: "eklenecek hacim = (çalışma derişimi / stok derişimi) × kültür hacmi", note: LC_SRC.ab };
}

/* ---------------------------------------------------------------- 6. santrifüj: devir ↔ g */
function lcSpin(f) {
  if (lcIsEmpty(f.radius_mm)) return { error: "Rotor yarıçapını mm olarak girin (rotor etiketinde yazar)." };
  const rMm = lcParseNum(f.radius_mm);
  if (!isFinite(rMm)) return { error: `Rotor yarıçapı (mm) geçerli bir sayı değil: "${String(f.radius_mm).trim()}"` };
  if (rMm <= 0) return { error: "Rotor yarıçapını mm olarak girin (rotor etiketinde yazar)." };
  const rCm = rMm / 10;
  const haveRpm = !lcIsEmpty(f.rpm), haveG = !lcIsEmpty(f.g);
  let rpm = null, g = null;
  if (haveRpm) {
    rpm = lcParseNum(f.rpm);
    if (!isFinite(rpm)) return { error: `Devir (rpm) geçerli bir sayı değil: "${String(f.rpm).trim()}"` };
  }
  if (haveG) {
    g = lcParseNum(f.g);
    if (!isFinite(g)) return { error: `Kuvvet (×g) geçerli bir sayı değil: "${String(f.g).trim()}"` };
  }
  if (haveRpm === haveG) return { error: haveRpm ? "Devir ve g birlikte verilemez: biri boş kalmalı." : "Devir ya da g girin." };
  if (haveRpm) {
    if (rpm <= 0) return { error: "Devir sıfırdan büyük olmalı." };
    return { field: "g", rpm, g: LC_CONST.rcf_k * rCm * rpm * rpm, radius_cm: rCm, formula: LC_SRC.rcf };
  }
  if (g <= 0) return { error: "g değeri sıfırdan büyük olmalı." };
  return { field: "rpm", g, rpm: Math.sqrt(g / (LC_CONST.rcf_k * rCm)), radius_cm: rCm, formula: LC_SRC.rcf };
}


/* ================================================================ arayüz ("Hesaplar" görünümü) */
const LC_TABS = [
  { id: "dilution", label: "Seyreltme (C₁V₁=C₂V₂)" },
  { id: "ngpmol", label: "Kütle ↔ Mol" },
  { id: "od260", label: "OD₂₆₀ & saflık" },
  { id: "mastermix", label: "PCR master mix" },
  { id: "stock", label: "Antibiyotik / stok" },
  { id: "spin", label: "Santrifüj (rpm ↔ g)" }
];

const LC_STATE = {
  tab: (() => {
    try {
      const saved = JSON.parse(localStorage.getItem(LC_KEY) || "{}");
      return LC_TABS.some(t => t.id === saved.tab) ? saved.tab : "dilution";
    } catch (e) { return "dilution"; }
  })(),
  dilution: { c1: "10", c1u: "mM", v1: "", v1u: "mL", c2: "0.2", c2u: "mM", v2: "50", v2u: "mL" },
  ngpmol: { kind: "dsdna", bp: "3000", seq: "", mw: "10000", ng: "100", pmol: "" },
  od260: { kind: "dsdna", a260: "0.85", a280: "0.46", a230: "0.40", dilution: "1", path: "1" },
  mastermix: {
    rxn_ul: "25", n: "10", extra_pct: "10", template_ul: "1",
    rows: [
      { name: "Tampon", stock: "10", final: "1", unit: "×" },
      { name: "dNTP", stock: "10", final: "0.2", unit: "mM" },
      { name: "İleri primer", stock: "10", final: "0.5", unit: "µM" },
      { name: "Geri primer", stock: "10", final: "0.5", unit: "µM" },
      { name: "Polimeraz", stock: "5", final: "0.025", unit: "U/µL" }
    ]
  },
  stock: { ab: "Ampisilin", stock: "100", stock_u: "mg/mL", work: "100", work_u: "µg/mL", vol: "50", vol_u: "mL" },
  spin: { radius_mm: "85", rpm: "12000", g: "" }
};

function lcSaveTab() {
  try {
    // Yalnızca etkin sekme saklanır; oligo dizisi ve kullanıcı verileri localStorage'a yazılmaz.
    localStorage.setItem(LC_KEY, JSON.stringify({ tab: LC_STATE.tab }));
  } catch (e) { /* depolama kapalıysa oturum içi çalışır */ }
}

function lcEsc(s) {
  return typeof esc === "function"
    ? esc(s)
    : String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
}

function lcUnitOptions(units, selected) {
  return units.map(u => `<option value="${lcEsc(u)}" ${u === selected ? "selected" : ""}>${lcEsc(u)}</option>`).join("");
}

function lcSci(x) {
  if (x == null || !isFinite(x) || x === 0) return "0";
  const exp = Math.floor(Math.log10(Math.abs(x)));
  const mant = x / Math.pow(10, exp);
  return `${lcNum(mant, 3)} × 10^${exp}`;
}

function lcRenderResultBox(tab) {
  if (tab === "dilution") {
    const r = lcDilution(LC_STATE.dilution);
    if (r.error) return `<div class="warns err" role="alert">${lcEsc(r.error)}</div>`;
    const names = { c1: "Başlangıç derişimi (C₁)", v1: "Alınacak stok hacmi (V₁)", c2: "Hedef derişimi (C₂)", v2: "Son hacim (V₂)" };
    return `<div class="lc-res">
      <div class="lc-big"><span>${lcEsc(names[r.field])}</span><strong>${lcEsc(lcNum(r.value))} ${lcEsc(r.unit)}</strong></div>
      ${r.solvent_text ? `<p class="lc-sub">${lcEsc(r.solvent_text)} · seyreltme oranı: <b>${lcEsc(lcNum(r.fold, 2))}×</b></p>` : ""}
      ${r.warn ? `<div class="warns" role="status">${lcEsc(r.warn)}</div>` : ""}
      <p class="muted lc-src">Formül: ${lcEsc(r.formula)}</p>
    </div>`;
  }
  if (tab === "ngpmol") {
    const r = lcNgPmol(LC_STATE.ngpmol);
    if (r.error) return `<div class="warns err" role="alert">${lcEsc(r.error)}</div>`;
    const mainVal = r.field === "pmol" ? `${lcNum(r.pmol)} pmol` : `${lcNum(r.ng)} ng`;
    const mainLbl = r.field === "pmol" ? "Mol miktarı" : "Kütle";
    return `<div class="lc-res">
      <div class="lc-big"><span>${lcEsc(mainLbl)}</span><strong>${lcEsc(mainVal)}</strong></div>
      <p class="lc-sub">Molekül ağırlığı: <b>${lcEsc(lcNum(r.mw, 2))} g/mol</b> · Kopya sayısı: <b>${lcEsc(lcSci(r.molecules))} molekül</b></p>
      <p class="muted lc-src">Formül: ${lcEsc(r.formula)} · ${lcEsc(r.note)}</p>
    </div>`;
  }
  if (tab === "od260") {
    const r = lcOd260(LC_STATE.od260);
    if (r.error) return `<div class="warns err" role="alert">${lcEsc(r.error)}</div>`;
    const pur = lcPurity(r.r280, LC_STATE.od260.kind);
    return `<div class="lc-res">
      <div class="lc-big"><span>Derişim</span><strong>${lcEsc(lcNum(r.conc_ng_ul, 2))} ng/µL</strong></div>
      <p class="lc-sub">= ${lcEsc(lcNum(r.conc_ug_ml, 2))} µg/mL (katsayı ${lcEsc(r.factor)}, seyreltme ${lcEsc(lcNum(r.dilution))}×, yol ${lcEsc(lcNum(r.path))} cm)</p>
      ${pur ? `<p class="${pur.ok ? "lc-ok" : "lc-warn"}">${lcEsc(pur.text)}</p>` : ""}
      ${r.r230 != null ? `<p class="lc-sub">A260/A230: <b>${lcEsc(lcNum(r.r230, 2))}</b> (genellikle 2,0–2,2 aralığı temiz kabul edilir)</p>` : ""}
      ${r.warn ? `<div class="warns" role="status">${lcEsc(r.warn)}</div>` : ""}
      <p class="muted lc-src">Formül: ${lcEsc(r.formula)} · ${lcEsc(r.note)}</p>
    </div>`;
  }
  if (tab === "mastermix") {
    const r = lcMasterMix(LC_STATE.mastermix);
    if (r.error) return `<div class="warns err" role="alert">${lcEsc(r.error)}</div>`;
    const bodyRows = r.rows.map(row => `<tr>
      <td>${lcEsc(row.name)}</td>
      <td class="mono">${lcEsc(lcNum(row.stock))} → ${lcEsc(lcNum(row.final))} ${lcEsc(row.unit)}</td>
      <td class="mono">${lcEsc(lcNum(row.per_rxn_ul, 2))} µL</td>
      <td class="mono"><b>${lcEsc(lcNum(row.mix_ul, 2))} µL</b></td>
    </tr>`).join("");
    return `<div class="lc-res">
      <p class="lc-sub">Çarpan: <b>${lcEsc(lcNum(r.factor, 2))}×</b> (${lcEsc(r.reactions)} reaksiyon + %${lcEsc(lcNum(r.extra_pct))} ölü hacim) ·
        Karışım toplamı: <b>${lcEsc(lcNum(r.mix_total_ul, 2))} µL</b> · Tüp başına karışım: <b>${lcEsc(lcNum(r.per_rxn_mix_ul, 2))} µL</b> + ${lcEsc(lcNum(r.template_ul, 2))} µL kalıp</p>
      <table class="lc-tbl"><thead><tr><th>Bileşen</th><th>Stok → Son</th><th>1 reaksiyon</th><th>Master mix</th></tr></thead>
        <tbody>${bodyRows}
          <tr><td>Nükleazsız su</td><td class="muted">kalan hacim</td><td class="mono">${lcEsc(lcNum(r.water_per_rxn_ul, 2))} µL</td><td class="mono"><b>${lcEsc(lcNum(r.water_mix_ul, 2))} µL</b></td></tr>
          <tr class="lc-tpl"><td>Kalıp DNA (karışıma girmez)</td><td class="muted">ayrı eklenir</td><td class="mono">${lcEsc(lcNum(r.template_ul, 2))} µL</td><td class="muted">—</td></tr>
        </tbody></table>
      <p class="muted lc-src">${lcEsc(r.formula)}</p>
    </div>`;
  }
  if (tab === "stock") {
    const r = lcStock(LC_STATE.stock);
    if (r.error) return `<div class="warns err" role="alert">${lcEsc(r.error)}</div>`;
    return `<div class="lc-res">
      <div class="lc-big"><span>Stoktan eklenecek hacim</span><strong>${lcEsc(lcNum(r.value))} ${lcEsc(r.unit)}</strong></div>
      <p class="lc-sub">Seyreltme katı: <b>${lcEsc(lcNum(r.fold, 1))}×</b></p>
      <p class="muted lc-src">${lcEsc(r.formula)} · ${lcEsc(r.note)}</p>
    </div>`;
  }
  const r = lcSpin(LC_STATE.spin);
  if (r.error) return `<div class="warns err" role="alert">${lcEsc(r.error)}</div>`;
  const mainVal = r.field === "g" ? `${lcNum(r.g, 0)} ×g` : `${lcNum(r.rpm, 0)} devir/dk`;
  const mainLbl = r.field === "g" ? "Bağıl merkezkaç kuvveti (RCF)" : "Dönüş hızı (rpm)";
  return `<div class="lc-res">
    <div class="lc-big"><span>${lcEsc(mainLbl)}</span><strong>${lcEsc(mainVal)}</strong></div>
    <p class="lc-sub">Yarıçap: ${lcEsc(lcNum(r.radius_cm, 2))} cm · ${lcEsc(lcNum(r.rpm, 0))} rpm ↔ ${lcEsc(lcNum(r.g, 0))} ×g</p>
    <p class="muted lc-src">${lcEsc(r.formula)}</p>
  </div>`;
}

function lcRenderForm(tab) {
  const concUnits = Object.keys(LC_MOLAR).concat(Object.keys(LC_MASSC));
  const volUnits = Object.keys(LC_VOL);
  if (tab === "dilution") {
    const d = LC_STATE.dilution;
    return `<p class="muted">Hesaplanmasını istediğiniz <b>tek bir alanı boş bırakın</b>; diğer üçü doldurulunca sonuç anında hesaplanır.</p>
      <div class="lc-grid">
        <label class="dg-f">Başlangıç derişimi (C₁)<div class="lc-pair"><input class="in mono" data-lc="dilution.c1" value="${lcEsc(d.c1)}"><select class="in" data-lc="dilution.c1u">${lcUnitOptions(concUnits, d.c1u)}</select></div></label>
        <label class="dg-f">Alınacak hacim (V₁)<div class="lc-pair"><input class="in mono" data-lc="dilution.v1" value="${lcEsc(d.v1)}" placeholder="hesaplanacak"><select class="in" data-lc="dilution.v1u">${lcUnitOptions(volUnits, d.v1u)}</select></div></label>
        <label class="dg-f">Hedef derişimi (C₂)<div class="lc-pair"><input class="in mono" data-lc="dilution.c2" value="${lcEsc(d.c2)}"><select class="in" data-lc="dilution.c2u">${lcUnitOptions(concUnits, d.c2u)}</select></div></label>
        <label class="dg-f">Son hacim (V₂)<div class="lc-pair"><input class="in mono" data-lc="dilution.v2" value="${lcEsc(d.v2)}"><select class="in" data-lc="dilution.v2u">${lcUnitOptions(volUnits, d.v2u)}</select></div></label>
      </div>`;
  }
  if (tab === "ngpmol") {
    const m = LC_STATE.ngpmol;
    return `<div class="lc-grid">
        <label class="dg-f">Molekül türü<select class="in" data-lc="ngpmol.kind">
          <option value="dsdna" ${m.kind === "dsdna" ? "selected" : ""}>Çift sarmal DNA (bç)</option>
          <option value="oligo" ${m.kind === "oligo" ? "selected" : ""}>Oligo / primer (dizi)</option>
          <option value="mw" ${m.kind === "mw" ? "selected" : ""}>Bilinen MW (g/mol)</option>
        </select></label>
        ${m.kind === "dsdna" ? `<label class="dg-f">Uzunluk (bç)<input class="in mono" data-lc="ngpmol.bp" value="${lcEsc(m.bp)}"></label>` : ""}
        ${m.kind === "oligo" ? `<label class="dg-f">Oligo dizisi (ACGT)<input class="in mono" data-lc="ngpmol.seq" value="${lcEsc(m.seq)}" spellcheck="false" autocomplete="off" placeholder="GTAAAACGACGGCCAGT"></label>` : ""}
        ${m.kind === "mw" ? `<label class="dg-f">Molekül ağırlığı (g/mol)<input class="in mono" data-lc="ngpmol.mw" value="${lcEsc(m.mw)}"></label>` : ""}
        <label class="dg-f">Kütle (ng) — biri boş<input class="in mono" data-lc="ngpmol.ng" value="${lcEsc(m.ng)}"></label>
        <label class="dg-f">Miktar (pmol) — biri boş<input class="in mono" data-lc="ngpmol.pmol" value="${lcEsc(m.pmol)}"></label>
      </div>`;
  }
  if (tab === "od260") {
    const o = LC_STATE.od260;
    return `<div class="lc-grid">
        <label class="dg-f">Örnek türü<select class="in" data-lc="od260.kind">
          <option value="dsdna" ${o.kind === "dsdna" ? "selected" : ""}>dsDNA (50 µg/mL)</option>
          <option value="ssdna" ${o.kind === "ssdna" ? "selected" : ""}>ssDNA / oligo (33 µg/mL)</option>
          <option value="rna" ${o.kind === "rna" ? "selected" : ""}>RNA (40 µg/mL)</option>
        </select></label>
        <label class="dg-f">A₂₆₀<input class="in mono" data-lc="od260.a260" value="${lcEsc(o.a260)}"></label>
        <label class="dg-f">A₂₈₀ (isteğe bağlı)<input class="in mono" data-lc="od260.a280" value="${lcEsc(o.a280)}"></label>
        <label class="dg-f">A₂₃₀ (isteğe bağlı)<input class="in mono" data-lc="od260.a230" value="${lcEsc(o.a230)}"></label>
        <label class="dg-f">Seyreltme katsayısı<input class="in mono" data-lc="od260.dilution" value="${lcEsc(o.dilution)}"></label>
        <label class="dg-f">Küvet yolu (cm)<input class="in mono" data-lc="od260.path" value="${lcEsc(o.path)}"></label>
      </div>`;
  }
  if (tab === "mastermix") {
    const mm = LC_STATE.mastermix;
    const rows = mm.rows.map((row, idx) => `<div class="lc-mm-row">
      <input class="in" data-mm-row="${idx}.name" value="${lcEsc(row.name)}" aria-label="Bileşen adı">
      <input class="in mono" data-mm-row="${idx}.stock" value="${lcEsc(row.stock)}" aria-label="Stok">
      <input class="in mono" data-mm-row="${idx}.final" value="${lcEsc(row.final)}" aria-label="Son">
      <input class="in mono" data-mm-row="${idx}.unit" value="${lcEsc(row.unit)}" aria-label="Birim">
      <button class="btn ghost sm" type="button" data-mm-del="${idx}" title="Satırı sil">×</button>
    </div>`).join("");
    return `<div class="lc-grid">
        <label class="dg-f">Reaksiyon hacmi (µL)<input class="in mono" data-lc="mastermix.rxn_ul" value="${lcEsc(mm.rxn_ul)}"></label>
        <label class="dg-f">Reaksiyon sayısı (n)<input class="in mono" data-lc="mastermix.n" value="${lcEsc(mm.n)}"></label>
        <label class="dg-f">Ölü hacim payı (%)<input class="in mono" data-lc="mastermix.extra_pct" value="${lcEsc(mm.extra_pct)}"></label>
        <label class="dg-f">Kalıp DNA (µL / reaksiyon)<input class="in mono" data-lc="mastermix.template_ul" value="${lcEsc(mm.template_ul)}"></label>
      </div>
      <p class="muted">Stok ve son aynı birimde olmalı (ör. ikisi de mM veya ×); birim sütunu yalnız gösterim içindir.</p>
      <div class="lc-mm-head"><span>Bileşen</span><span>Stok</span><span>Son</span><span>Birim</span><span></span></div>
      ${rows}
      <button class="btn ghost sm" type="button" id="lc-mm-add">+ Bileşen ekle</button>`;
  }
  if (tab === "stock") {
    const s = LC_STATE.stock;
    const chips = Object.keys(LC_AB).map(name => `<button type="button" class="btn ghost sm" data-lc-ab="${lcEsc(name)}">${lcEsc(name)} (${lcEsc(LC_AB[name])} µg/mL)</button>`).join("");
    return `<div class="lc-chips" aria-label="Yaygın antibiyotik varsayılanları">${chips}</div>
      <div class="lc-grid">
        <label class="dg-f">Stok derişimi<div class="lc-pair"><input class="in mono" data-lc="stock.stock" value="${lcEsc(s.stock)}"><select class="in" data-lc="stock.stock_u">${lcUnitOptions(concUnits, s.stock_u)}</select></div></label>
        <label class="dg-f">Çalışma derişimi<div class="lc-pair"><input class="in mono" data-lc="stock.work" value="${lcEsc(s.work)}"><select class="in" data-lc="stock.work_u">${lcUnitOptions(concUnits, s.work_u)}</select></div></label>
        <label class="dg-f">Kültür / çözelti hacmi<div class="lc-pair"><input class="in mono" data-lc="stock.vol" value="${lcEsc(s.vol)}"><select class="in" data-lc="stock.vol_u">${lcUnitOptions(volUnits, s.vol_u)}</select></div></label>
      </div>`;
  }
  const sp = LC_STATE.spin;
  return `<p class="muted">Rotor yarıçapını girin; <b>devir</b> veya <b>×g</b> alanlarından birini boş bırakın.</p>
    <div class="lc-grid">
      <label class="dg-f">Rotor yarıçapı (mm)<input class="in mono" data-lc="spin.radius_mm" value="${lcEsc(sp.radius_mm)}"></label>
      <label class="dg-f">Devir (rpm)<input class="in mono" data-lc="spin.rpm" value="${lcEsc(sp.rpm)}"></label>
      <label class="dg-f">Kuvvet (×g / RCF)<input class="in mono" data-lc="spin.g" value="${lcEsc(sp.g)}" placeholder="hesaplanacak"></label>
    </div>`;
}

function renderLabCalc() {
  const el = typeof $ === "function" ? $("#labcalc") : null;
  if (!el) return;
  const tab = LC_STATE.tab;
  const tabsHtml = LC_TABS.map(t => `<button type="button" role="tab" data-lc-tab="${t.id}" aria-selected="${t.id === tab}">${lcEsc(t.label)}</button>`).join("");
  el.innerHTML = `<div class="nt">
    <h2 class="nt-task">Laboratuvar hesapları</h2>
    <p class="nt-lead"><b>Günlük tezgâh aritmetiği:</b> seyreltme, ng↔pmol, OD₂₆₀, PCR master mix, antibiyotik stok ve santrifüj.
      Tamamı çevrimdışı tarayıcıda hesaplanır; formül ve sabit kaynağı her sonucun yanında yazılır.</p>
    <div class="seg lc-tabs" role="tablist" aria-label="Hesap türleri">${tabsHtml}</div>
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="Girdiler">${lcRenderForm(tab)}</section>
      <section class="rcard nt-out" id="lc-out" aria-live="polite">${lcRenderResultBox(tab)}</section>
    </div>
    <p class="muted lc-caveat">Not: Bu sayfa laboratuvar protokolünün yerine geçmez; antibiyotik çalışma derişimleri ve saflık eşikleri yaygın değerlerdir.</p>
  </div>`;

  const updateOut = () => {
    const out = $("#lc-out");
    if (out) out.innerHTML = lcRenderResultBox(LC_STATE.tab);
  };
  el.querySelectorAll("[data-lc-tab]").forEach(btn => {
    btn.onclick = () => { LC_STATE.tab = btn.dataset.lcTab; lcSaveTab(); renderLabCalc(); };
  });
  el.querySelectorAll("[data-lc]").forEach(inp => {
    const [sec, key] = inp.dataset.lc.split(".");
    const ev = inp.tagName === "SELECT" ? "onchange" : "oninput";
    inp[ev] = e => {
      LC_STATE[sec][key] = e.target.value;
      if (sec === "ngpmol" && key === "kind") renderLabCalc();
      else updateOut();
    };
  });
  el.querySelectorAll("[data-mm-row]").forEach(inp => {
    const [idx, key] = inp.dataset.mmRow.split(".");
    inp.oninput = e => { LC_STATE.mastermix.rows[Number(idx)][key] = e.target.value; updateOut(); };
  });
  el.querySelectorAll("[data-mm-del]").forEach(btn => {
    btn.onclick = () => { LC_STATE.mastermix.rows.splice(Number(btn.dataset.mmDel), 1); renderLabCalc(); };
  });
  const addBtn = el.querySelector("#lc-mm-add");
  if (addBtn) addBtn.onclick = () => {
    LC_STATE.mastermix.rows.push({ name: "Yeni bileşen", stock: "10", final: "1", unit: "×" });
    renderLabCalc();
  };
  el.querySelectorAll("[data-lc-ab]").forEach(btn => {
    btn.onclick = () => {
      const name = btn.dataset.lcAb;
      LC_STATE.stock.ab = name;
      LC_STATE.stock.work = String(LC_AB[name]);
      LC_STATE.stock.work_u = "µg/mL";
      renderLabCalc();
    };
  });
}
