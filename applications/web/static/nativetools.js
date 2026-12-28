/* LocalBench — native tools view: native.superpose (structure superposition / RMSD) and native.conservation (AMAS).
   Self-contained module over the SAME job API as the EMBOSS tools:
     GET  /api/tools/native, /api/native/examples      tool specs + synthetic examples
     POST /api/jobs                                    {tool, mode, params, inputs}; 400 -> {error, code, field}
     GET  /api/jobs/<id>, /file/<name>, /export/<fmt>, /evidence
   Every number shown is read from the job record the server returns; nothing is recomputed here.
   Uses app.js helpers: $, $$, esc, S, save, render, api, toast, download, trMsg; labkit.js: loadMolstar, evidenceBlock.
   Kept in one file with small render functions so the upcoming redesign can replace the markup without touching logic. */

const NT_KEY = "localbench-native-v1";
const NT_INPUT_TYPES = ["structure", "alignment"];
const NT_TEXTAREA_MAX = 200_000;       // larger inputs are summarised instead of shown in a text box
const NT_PAGE = { pairs: 100, cols: 100, table: 200, rows: { guided: 30, expert: 200 } };
/* An alignment or a structure is somebody's data, so only the chosen tool and its numeric parameters reach
   lasting storage. The input text, the readable input names and the job list stay in memory for this visit
   only. An earlier build wrote the input text here (up to 1.5 M characters); those fields are dropped and
   the record is written back at once, so an input left by that build cannot survive this load.
   tests/test_msa_panel.py enforces this. */
const NT_PREF_KEYS = ["tool", "params"];
const NT = { tool: "native.superpose", params: {}, inputs: {}, names: {}, jobs: [], current: {} };
(() => {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(NT_KEY)); } catch (e) { /* unreadable: defaults */ }
  if (!saved || typeof saved !== "object" || Array.isArray(saved)) return;
  if (typeof saved.tool === "string") NT.tool = saved.tool;
  if (saved.params && typeof saved.params === "object" && !Array.isArray(saved.params)) NT.params = saved.params;
  if (Object.keys(saved).some(k => !NT_PREF_KEYS.includes(k))) {
    try { localStorage.setItem(NT_KEY, JSON.stringify({ tool: NT.tool, params: NT.params })); }
    catch (e) { /* storage full */ }
  }
})();
// not persisted
const NTX = { specs: null, examples: null, loading: null, loadErr: null, err: null, busy: false, jd: {}, files: {},
  tab: {}, col: {}, page: {}, sort: {}, only: {}, pollT: null, res: null };

/* ---------------------------------------------------------------- texts (UI language; engine messages stay English) */
const NT_TXT = {
  "native.superpose": { title: "Yapı süperpozisyonu (RMSD)", task: "İki yapıyı karşılaştır", short: "İki protein yapısını üst üste getirir, RMSD ve atom uzaklıklarını raporlar.",
    guided: "Hareketli yapı, hedef yapının üzerine en küçük kareler yöntemiyle taşınır (katı cisim: yalnızca döndürme + öteleme). " +
      "Ardından uzaklığı “eşik × RMSD” değerini aşan atom çiftleri elenir ve fit tekrarlanır; bu döngü PyMOL'ün align/fit davranışıyla aynıdır.",
    empty: "İki yapı verin (PDB veya mmCIF) ya da bir örnekle başlayın. Sonuçta RMSD, elenen atomlar ve her atom çiftinin uzaklığı gösterilir." },
  "native.conservation": { title: "Protein korunumu (AMAS)", task: "Hizalamadaki korunumu puanla", short: "Hizalanmış protein dizilerinde her sütunun fizikokimyasal korunumunu puanlar.",
    guided: "Her sütunda, 10 fizikokimyasal özellikten (hidrofobik, polar, küçük…) kaçının sütundaki tüm kalıntılarda aynı kaldığı sayılır. " +
      "Sonuç Jalview'in korunum satırıyla birebir aynıdır.",
    empty: "Hizalanmış protein dizilerini (hizalı FASTA) yapıştırın, bir dosya seçin ya da örnekle başlayın. Sonuçta her sütunun skoru hizalamanın altında gösterilir." },
};
/* This view renders structure and alignment tools only (see NT_INPUT_TYPES and the ntSuperpose / ntConservation
   bodies). The DNA tools have panels of their own - digest.js, orf.js, primer.js, cloning.js - so they are kept
   out of the tab bar here instead of being listed with a body that cannot describe them. */
const NT_VIEW_TOOLS = Object.keys(NT_TXT);
const NT_INPUT = {
  mobile: { l: "Hareketli yapı", h: "Döndürülüp hedefin üzerine taşınan yapı. PDB veya mmCIF; yalnızca model 1 kullanılır.", accept: ".pdb,.ent,.cif,.mmcif,.txt" },
  target: { l: "Hedef yapı (sabit)", h: "Yerinde kalan referans yapı. PDB veya mmCIF; yalnızca model 1 kullanılır.", accept: ".pdb,.ent,.cif,.mmcif,.txt" },
  alignment: { l: "Hizalanmış protein dizileri", h: "Hizalı FASTA: her kayıt “>” ile başlar, boşluklar “-” veya “.” ile gösterilir; diziler aynı uzunlukta olmalı.", accept: ".fa,.fasta,.faa,.aln,.afa,.txt" },
};
const NT_PARAM = {
  atoms: { l: "Hangi atomlar eşleştirilsin?", h: "Omurga karşılaştırması için Cα standarttır.",
    ch: { CA: "Yalnız Cα (önerilen)", backbone: "Omurga: N, Cα, C, O", heavy: "Tüm ağır atomlar (H hariç)", all: "Tüm atomlar" } },
  mobile_chain: { l: "Hareketli yapının zinciri", h: "Boş = tüm zincirler." },
  target_chain: { l: "Hedef yapının zinciri", h: "Boş = tüm zincirler." },
  match: { l: "Atom eşleştirme", h: "Yapılar farklı numaralanmışsa “dosya sırası” gerekebilir.",
    ch: { residue_number: "Aynı kalıntı no + ekleme kodu + atom adı", order: "Dosya sırası (atom sayıları eşit olmalı)" } },
  cutoff: { l: "Aykırı çift eşiği (RMSD katı)", h: "Uzaklığı eşik × RMSD'yi aşan çiftler elenir ve fit tekrarlanır. PyMOL varsayılanı 2.0; 0 = eleme yok." },
  cycles: { l: "Eleme döngüsü", h: "0 = eleme yapılmaz, tüm çiftlerle tek fit. PyMOL align varsayılanı 5." },
  include_hetatm: { l: "HETATM kayıtlarını dahil et", h: "Ligand, iyon ve su atomları; varsayılan olarak dahil edilmez." },
  max_gap_pct: { l: "Sütun başına en fazla boşluk (%)", h: "Boşluk oranı bu değere eşit ya da büyük olan sütunlar puanlanmaz (“-”). Jalview varsayılanı 25." },
};
const NT_LEVEL = { parameter: "Temel", standard: "Standart", additional: "Ek", advanced: "İleri" };
const NT_PROP = { hydrophobic: "hidrofobik", polar: "polar", small: "küçük", positive: "pozitif yüklü", negative: "negatif yüklü",
  charged: "yüklü", aromatic: "aromatik", aliphatic: "alifatik", tiny: "çok küçük", proline: "prolin" };
const NT_SHAPE = { general: "genel (3B)", planar: "düzlemsel", collinear: "doğrusal", point: "tek nokta" };
const NT_EX = { helix: "Sentetik heliks çifti", dimer: "Sentetik dimer (B → A)", alignment: "Sentetik hizalama (5 × 16)" };
const NT_LIMITS = {
  "native.superpose": [
    "Katı cisim süperpozisyonu: esnek hizalama ve dizi tabanlı eşleştirme (PyMOL align'ın hizalama adımı) yok; atomlar kalıntı numarası + atom adına ya da dosya sırasına göre eşleştirilir.",
    "Eleme eşiği göreli: uzaklık / RMSD > eşik (PyMOL align ile aynı). PyMOL'ün fit komutu eşiği tam sayıya kırpar; LocalBench kırpmaz.",
    "Yalnızca model 1 ve her atomun ilk alternatif konumu (altloc) kullanılır. Ağırlıklı fit yok.",
    "Taşınmış yapı yalnızca PDB girdisi için yazılır (mmCIF çıktısı yok).",
    "RMSD seçilen atomlara, zincirlere ve eleme ayarlarına bağlıdır; farklı ayarlarla elde edilen değerler karşılaştırılamaz.",
    "Çalışmaya başlamış bir iş durdurulamaz; iptal yalnızca kuyruktaki işler için geçerlidir.",
  ],
  "native.conservation": [
    "Yalnızca AMAS özellik korunumu: entropi ya da yer değiştirme matrisine dayalı skorlar yok.",
    "Hizalama yapılmaz: girdi zaten hizalanmış olmalıdır. Skor, hizalamanın kalitesi kadar anlamlıdır.",
    "Belirsiz kalıntılar Jalview 2.11.5.3 gibi işlenir (B kendi kimliğini korur; Z, J, O, U, X ve * boşluk gibi oy verir); B/Z/X ağırlıklı sütunlar biyolojik olarak anlamlı değildir.",
    "Jalview'in “yalnız pozitif” seçeneği ve konsensüs satırının sayısal değerleri doğrulanmadığı için eklenmedi.",
  ],
};
const NT_MSG = [
  [/^alignment is empty$/, () => "Hizalama boş."],
  [/^alignment must be aligned FASTA.*$/, () => "Hizalama, “>” ile başlayan kayıtlardan oluşan hizalı FASTA olmalı."],
  [/^input 'alignment' \(aligned FASTA\) is required$/, () => "Hizalanmış diziler gerekli (hizalı FASTA)."],
  [/^sequences have different lengths \((\d+)-(\d+)\).*$/, (m, a, b) => `Diziler farklı uzunlukta (${a}–${b}); kısa dizilerin bitişinden sonraki konumlar boşluk sayıldı.`],
  [/^alignment larger than ([\d,]+) cells$/, (m, k) => `Hizalama bu araç için çok büyük (en fazla ${k} hücre).`],
  [/^no gap characters found.*$/, () => "Hiç boşluk karakteri yok: bu gerçekten bir hizalama mı?"],
  [/^(\d+) ambiguous\/non-standard symbol\(s\).*$/, (m, k) => `${k} belirsiz/standart dışı sembol (B Z J X O U *) var: B oylamaya boşluk benzeri özelliklerle katılır, diğerleri boşluk sayılır (Jalview davranışı).`],
  [/^a single sequence.*$/, () => "Tek dizi var: puanlanan her sütun kendiliğinden korunmuş görünür."],
  [/^input '(\w+)' \(PDB or mmCIF text\) is required$/, (m, n) => `${ntInLabel(n)} gerekli (PDB veya mmCIF metni).`],
  [/^input '(\w+)' is larger than (\d+) MB$/, (m, n, k) => `${ntInLabel(n)} çok büyük (en fazla ${k} MB).`],
  [/^input '(\w+)' has no ATOM\/HETATM coordinates$/, (m, n) => `${ntInLabel(n)} koordinat içermiyor (ATOM/HETATM satırı yok). PDB ya da mmCIF dosyası mı?`],
  [/^no (\S+) atoms selected in (\w+)(?: chain (.+))?$/, (m, a, n, c) => `${ntInLabel(n)}${c ? ` (zincir ${c})` : ""} içinde seçilen türde atom (${a}) yok. Zincir adını ya da atom seçimini kontrol edin.`],
  [/^no atoms could be paired.*$/, () => "Hareketli ve hedef yapı arasında eşleşen atom yok: zincirleri ve atom seçimini kontrol edin ya da eşleştirmeyi “dosya sırası” yapın (Uzman modu)."],
  [/^pairing by order needs equal atom counts \(mobile (\d+), target (\d+)\).*$/, (m, a, b) => `Dosya sırasıyla eşleştirme için atom sayıları eşit olmalı (hareketli ${a}, hedef ${b}).`],
  [/^cutoff must be.*$/, () => "Eşik 0 ya da daha büyük bir sayı olmalı."],
  [/^cycles must be.*$/, () => "Döngü sayısı 0 ya da daha büyük olmalı."],
  [/^no atom pairs left after outlier rejection.*$/, () => "Aykırı çift elemesinden sonra hiç atom çifti kalmadı; eşiği büyütün ya da döngü sayısını azaltın."],
  [/^more than (\d+) atoms in model 1$/, (m, k) => `Model 1'de ${k}'den fazla atom var (yerel araç sınırı).`],
  [/^structure contains non-finite coordinates$/, () => "Yapıda sayı olmayan (sonsuz/NaN) koordinat var."],
  [/^PDB line (\d+): unreadable coordinates$/, (m, k) => `PDB satırı ${k}: koordinatlar okunamadı.`],
  [/^atom_site row (\d+): unreadable coordinates$/, (m, k) => `mmCIF atom_site satırı ${k}: koordinatlar okunamadı.`],
  [/^(\d+) alternate-location atom\(s\) ignored.*$/, (m, k) => `${k} alternatif konum (altloc) atomu yok sayıldı; her atomun ilk konumu kullanıldı.`],
  [/^(\d+) paired atom\(s\) belong to residues with different names.*$/, (m, k) => `${k} eşleşen atom farklı adlı kalıntılara ait (mutasyon olabilir).`],
  [/^unpaired atoms: (\d+) in mobile, (\d+) in target$/, (m, a, b) => `Eşleşmeyen atomlar: hareketlide ${a}, hedefte ${b}. Bunlar fit'e katılmadı.`],
  [/^fitted atoms are (\w+): .*$/, (m, c) => `Fit edilen atomlar ${NT_SHAPE[c] || c}: dejenere eksen etrafındaki dönme verilerle belirlenmez. RMSD yine de en küçük kareler optimumudur.`],
  [/^only (\d+) atom pair\(s\).*$/, (m, k) => `Yalnızca ${k} atom çifti var: RMSD anlamlı bir benzerlik ölçüsü değil.`],
  [/^unknown parameter\(s\): (.+)$/, (m, k) => `Bilinmeyen parametre: ${k}`],
  [/^(\w+): must be >= (.+)$/, (m, k, v) => `${ntParamLabel(k)} en az ${v} olmalı.`],
  [/^(\w+): must be <= (.+)$/, (m, k, v) => `${ntParamLabel(k)} en fazla ${v} olabilir.`],
  [/^(\w+): expected an? (\w+)$/, (m, k, t) => `${ntParamLabel(k)}: ${{ integer: "tam sayı", float: "sayı", int: "tam sayı" }[t] || t} bekleniyor.`],
  [/^(\w+): expected yes\/no$/, (m, k) => `${ntParamLabel(k)}: evet/hayır bekleniyor.`],
  [/^(\w+): must be one of (.+)$/, (m, k, v) => `${ntParamLabel(k)} şunlardan biri olmalı: ${v}.`],
  [/^job needs ~(\d+) MB but at most (\d+) MB can be used.*$/, (m, a, b) => `İş yaklaşık ${a} MB bellek istiyor; bu bilgisayarda en fazla ${b} MB kullanılabilir. Girdiyi küçültün.`],
  [/^waited (\d+) s for (\d+) MB \/ a CPU slot$/, (m, s, k) => `${s} saniye beklendi ama ${k} MB bellek ya da boş CPU yuvası açılmadı.`],
  [/^cancelled while waiting for resources$/, () => "Kaynak beklerken iptal edildi."],
  [/^too many sequences \(> (\d+)\)$/, (m, k) => `Çok fazla dizi var (en fazla ${k}).`],
  [/^request too large$/, () => "İstek çok büyük: sunucu en fazla ~30 MB kabul eder."],
];
function ntInLabel(n) { return NT_INPUT[n]?.l || n; }
function ntParamLabel(n) { return NT_PARAM[n]?.l || NT_INPUT[n]?.l || n; }
function ntMsg(s) {
  s = String(s ?? "");
  const pre = s.match(/^(mobile|target): ([\s\S]*)$/);
  if (pre) return `${ntInLabel(pre[1])}: ${ntMsg(pre[2])}`;
  for (const [re, f] of NT_MSG) { const m = s.match(re); if (m) return f(...m); }
  return typeof trMsg === "function" ? trMsg(s) : s;
}

/* ---------------------------------------------------------------- state */
function ntSave() {
  try { localStorage.setItem(NT_KEY, JSON.stringify({ tool: NT.tool, params: NT.params })); }
  catch (e) { /* storage full: keep working */ }
}
const ntSpec = () => NTX.specs.find(t => t.id === NT.tool) || NTX.specs[0];
const ntIns = (id = NT.tool) => (NT.inputs[id] ||= {});
const ntPar = (id = NT.tool) => (NT.params[id] ||= {});
function ntVal(spec, p) { const v = ntPar(spec.id)[p.name]; return v === undefined ? p.default : v; }

/* which run does a result belong to? Each job ref keeps the readable input name and a fingerprint of the form
   (inputs + effective parameters) at submit time; when the form no longer matches, the result is shown as
   "Önceki sonuç · <name>" instead of silently looking current. */
const NT_HC = {};
function ntHash(s) { let h = 5381; for (let i = 0; i < s.length; i++) h = (Math.imul(h, 33) ^ s.charCodeAt(i)) >>> 0; return h.toString(36) + ":" + s.length; }
function ntHashCached(key, s) { const c = NT_HC[key]; if (c && c.s === s) return c.h; return (NT_HC[key] = { s, h: ntHash(s) }).h; }
function ntFp(spec) {
  const ins = {}, ps = {};
  for (const p of spec.params) {
    if (NT_INPUT_TYPES.includes(p.type)) ins[p.name] = ntHashCached(`${spec.id}:${p.name}`, ntIns(spec.id)[p.name] || "");
    else ps[p.name] = ntVal(spec, p);
  }
  return ntHash(JSON.stringify([ins, ps]));
}
function ntInputLabel(spec) {
  const nm = NT.names[spec.id] || {};
  const parts = spec.params.filter(p => NT_INPUT_TYPES.includes(p.type) && (ntIns(spec.id)[p.name] || "").trim())
    .map(p => nm[p.name] || "yapıştırılmış metin");
  const uniq = [...new Set(parts)];
  return uniq.length === 1 ? uniq[0] : parts.join(" → ");
}
const ntRef = id => NT.jobs.find(r => r.id === id);
function ntIsStale(spec, ref) { return !!(ref && ref.fp && ref.fp !== ntFp(spec)); }
function ntStaleCheck(spec) {         // re-render the result only when the stale state actually flips
  const s = ntIsStale(spec, ntRef(NT.current[spec.id]));
  if (s !== NTX.lastStale) { NTX.lastStale = s; ntRefreshOut(); } else ntRunStatus(spec);
}

async function ntLoad() {
  if (NTX.specs) return;
  NTX.loading ||= Promise.all([api("/api/tools/native"), api("/api/native/examples")])
    .then(([s, e]) => { NTX.specs = s.filter(t => NT_VIEW_TOOLS.includes(t.id)); NTX.examples = e; NTX.loadErr = null; })
    .catch(e => { NTX.loadErr = e.message; NTX.loading = null; });
  await NTX.loading;
}
function openNative(id) {
  if (id) NT.tool = id;
  NTX.err = null; ntSave();
  S.view = "native"; save(); render();
}

/* ---------------------------------------------------------------- view */
function renderNative() {
  const el = $("#native"); if (!el) return;
  if (!NTX.specs) {
    el.innerHTML = `<div class="nt"><div class="${NTX.loadErr ? "warns err" : "empty"}" role="status">${NTX.loadErr
      ? `Yerel araçlar yüklenemedi: ${esc(NTX.loadErr)} <button class="btn sm" id="nt-retry">Yeniden dene</button>` : "Yerel araçlar yükleniyor…"}</div></div>`;
    $("#nt-retry") && ($("#nt-retry").onclick = () => { NTX.loadErr = null; renderNative(); });
    if (!NTX.loadErr) ntLoad().then(() => S.view === "native" && renderNative());
    return;
  }
  const spec = ntSpec(); NT.tool = spec.id;
  const t = NT_TXT[spec.id] || { title: spec.name, short: spec.purpose, guided: "", empty: "" }, guided = S.mode === "guided";
  NTX.lastStale = ntIsStale(spec, ntRef(NT.current[spec.id]));
  el.innerHTML = `<div class="nt">
    <div class="nt-head">
      <div class="seg nt-tools" role="tablist" aria-label="Yerel araçlar">${NTX.specs.map(s => `<button role="tab" data-nttool="${s.id}" aria-selected="${s.id === spec.id}" aria-pressed="${s.id === spec.id}">${esc(NT_TXT[s.id]?.title || s.name)}</button>`).join("")}</div>
      ${guided ? "" : `<span class="muted nt-ver">${esc(spec.id)} ${esc(spec.version)} · yerel, standart kütüphane</span>`}
    </div>
    ${guided ? `<h2 class="nt-task">${esc(t.task)}</h2>` : ""}
    <p class="nt-lead"><b>${esc(t.short)}</b>${guided && t.guided ? ` ${esc(t.guided)}` : ""}</p>
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="Girdiler ve parametreler">${ntForm(spec)}</section>
      <section class="nt-out" aria-live="polite"><div id="nt-res">${ntResult(spec)}</div><div id="nt-hist">${ntHistory(spec)}</div></section>
    </div>
    ${ntAbout(spec)}
  </div>`;
  ntBindForm(spec); ntBindResult(spec); ntRunStatus(spec);
  ntEnsureJob(spec);
}
function ntRefreshOut() {
  if (S.view !== "native" || !NTX.specs) return;
  const spec = ntSpec(), r = $("#nt-res"), h = $("#nt-hist");
  if (!r) return;
  const open = [...$$("#nt-res details[open]")].map(d => d.dataset.k).filter(Boolean);
  r.innerHTML = ntResult(spec); h.innerHTML = ntHistory(spec);
  open.forEach(k => { const d = $(`#nt-res details[data-k="${k}"]`); if (d) d.open = true; });
  ntBindResult(spec);
  const run = $("#nt-run"); if (run) run.disabled = !ntReady(spec) || NTX.busy;
  ntRunStatus(spec);
}
/* one line under the Run button (sticky): what the last run was, its state and its headline value */
function ntRunStatus(spec) {
  const el = $("#nt-runst"); if (!el) return;
  const id = NT.current[spec.id], ref = ntRef(id), j = id && NTX.jd[id];
  if (!id || !j) { el.innerHTML = ""; return; }
  const st = NT_ST[j.status] || ["", j.status], stale = ntIsStale(spec, ref);
  const head = j.status === "done" ? (spec.id === "native.superpose" ? `RMSD ${esc(j.results?.rmsd)} Å` : `ortalama skor ${esc(j.results?.mean_score ?? "–")}`) : "";
  el.innerHTML = `<span class="chip ${stale ? "st-stale" : st[0]}">${stale ? "önceki sonuç" : st[1]}</span>
    <span class="nt-runlbl" title="${esc(ref?.label || id)}">${esc(ref?.label || id)}</span>${head ? ` · <b class="mono">${head}</b>` : ""}
    <button class="btn sm ghost nt-goto" data-ntgoto>Sonuca git</button>`;
  el.querySelector("[data-ntgoto]").onclick = () => $("#nt-res")?.scrollIntoView({ block: "start" });
}

/* ---------------------------------------------------------------- form */
function ntForm(spec) {
  const ins = spec.params.filter(p => NT_INPUT_TYPES.includes(p.type));
  const ps = spec.params.filter(p => !NT_INPUT_TYPES.includes(p.type));
  const guided = S.mode === "guided";
  const shown = guided ? ps.filter(p => p.level === "parameter" || p.level === "standard") : ps;
  const hidden = ps.filter(p => !shown.includes(p));
  const exs = Object.entries(NTX.examples?.[spec.id] || {});
  const groups = guided ? [["", shown]] : ["parameter", "standard", "additional", "advanced"].map(l => [NT_LEVEL[l], shown.filter(p => p.level === l)]).filter(g => g[1].length);
  const err = NTX.err && NTX.err.tool === spec.id ? NTX.err : null;
  return `
    ${exs.length ? `<div class="nt-ex"><span class="label">Örnekler</span>${exs.map(([k, x]) => `<button class="pill demo" data-ntex="${esc(k)}" title="${esc(x.label)}">${esc(NT_EX[k] || x.label)} <span>DEMO · yapay</span></button>`).join("")}</div>` : ""}
    ${guided ? `<div class="nt-step">1 · Girdiler</div>` : ""}
    ${ins.map(p => ntInputField(spec, p, err)).join("")}
    ${groups.map(([h, list]) => `${h ? `<div class="label nt-lvl">${esc(h)}</div>` : `<div class="nt-step">2 · Ayarlar <span class="muted">isteğe bağlı · varsayılanlar ${spec.id === "native.superpose" ? "PyMOL" : "Jalview"} ile aynı</span></div>`}${list.map(p => ntParamField(spec, p, err)).join("")}`).join("")}
    ${guided && hidden.length ? `<p class="note nt-hidden">İleri ayarlar Uzman modunda: ${hidden.map(p => `${esc(ntParamLabel(p.name))} = <span class="mono">${esc(ntShowVal(p, ntVal(spec, p)))}</span>`).join(", ")}.</p>` : ""}
    ${err && !err.field ? `<div class="warns err" role="alert">${ntErrText(err)}</div>` : ""}
    <div class="nt-actions">
      <button class="btn primary" id="nt-run" ${ntReady(spec) && !NTX.busy ? "" : "disabled"}>${NTX.busy ? "Gönderiliyor…" : "Çalıştır"}</button>
      <button class="btn ghost sm" id="nt-reset" title="Parametreleri varsayılana döndür">Varsayılanlar</button>
      <span class="muted nt-ready">${esc(ntReadyText(spec))}</span>
      <div class="nt-runst" id="nt-runst" aria-live="polite"></div>
    </div>`;
}
function ntShowVal(p, v) {
  if (p.type === "boolean") return v ? "evet" : "hayır";
  if (p.type === "choice") return NT_PARAM[p.name]?.ch?.[v] || v;
  return v === "" || v == null ? "boş" : String(v);
}
function ntErrText(err) {
  const code = { invalid_input: "Girdi hatası", invalid_parameter: "Parametre hatası", numerical: "Sayısal hata", resource: "Kaynak sınırı", internal: "İç hata" }[err.code] || "Hata";
  return `<b>${esc(code)}:</b> ${esc(ntMsg(err.message))}${S.mode === "expert" ? ` <span class="muted mono">[${esc(err.code || "?")}${err.field ? " · " + esc(err.field) : ""}] ${esc(err.message)}</span>` : ""}`;
}
function ntFieldErr(err, name) {
  return err && err.field === name ? `<div class="err nt-ferr" role="alert">${ntErrText(err)}</div>` : "";
}
function ntInputField(spec, p, err) {
  const txt = ntIns(spec.id)[p.name] || "", info = NT_INPUT[p.name] || { l: p.label, h: "" };
  const big = txt.length > NT_TEXTAREA_MAX, nm = (NT.names[spec.id] || {})[p.name];
  const sum = txt ? (p.type === "structure" ? ntStructSummary(txt) : ntAlnSummary(txt)) : null;
  return `<div class="field nt-in ${err && err.field === p.name ? "bad" : ""}" id="nti-${p.name}">
    <label for="nt-ta-${p.name}">${esc(info.l)}${p.required ? "" : ' <span class="muted">(isteğe bağlı)</span>'}</label>
    <div class="nt-inbar"><button class="btn sm" data-ntfile="${p.name}" data-accept="${esc(info.accept || "")}">Dosya seç</button>
      ${txt ? `<button class="btn sm ghost" data-ntclear="${p.name}">Temizle</button>` : ""}
      <span class="nt-sum ${sum && sum.bad ? "err" : "muted"}">${sum ? `${nm ? `<b>${esc(nm)}</b> · ` : ""}${esc(sum.text)}` : "boş"}</span></div>
    ${big ? `<div class="empty">Büyük dosya (${(txt.length / 1e6).toFixed(1)} MB metin): metin kutusunda gösterilmiyor.</div>`
      : `<textarea id="nt-ta-${p.name}" data-ntin="${p.name}" rows="${p.type === "alignment" ? 6 : 3}" spellcheck="false" placeholder="${p.type === "alignment" ? ">dizi1&#10;MKV-LAAG…&#10;>dizi2&#10;MKILA-AG…" : "PDB ya da mmCIF metnini buraya yapıştırın…"}">${esc(txt)}</textarea>`}
    ${p.type === "structure" && sum && sum.chains.length ? `<datalist id="nt-ch-${p.name}">${sum.chains.map(c => `<option value="${esc(c)}">`).join("")}</datalist>` : ""}
    <div class="note">${esc(info.h)}</div>
    ${ntFieldErr(err, p.name)}
  </div>`;
}
function ntParamField(spec, p, err) {
  const v = ntVal(spec, p), info = NT_PARAM[p.name] || { l: p.label, h: p.help }, id = `ntp-${p.name}`;
  const guided = S.mode === "guided";
  const lab = guided ? info.l : `${info.l} <span class="muted mono">${esc(p.name)}</span>`;
  const range = p.minimum != null || p.maximum != null ? ` (${p.minimum ?? "…"}–${p.maximum ?? "…"})` : "";
  const def = p.default !== null && p.default !== undefined && !guided ? ` Varsayılan: ${ntShowVal(p, p.default)}.` : "";
  let ctl;
  if (p.type === "choice") ctl = `<select id="${id}" data-ntp="${p.name}">${p.choices.map(([k, l]) => `<option value="${esc(k)}" ${k === v ? "selected" : ""}>${esc(info.ch?.[k] || l)}</option>`).join("")}</select>`;
  else if (p.type === "boolean") ctl = `<label class="nt-check"><input type="checkbox" id="${id}" data-ntp="${p.name}" ${v ? "checked" : ""}> ${esc(info.l)}</label>`;
  else if (p.type === "integer" || p.type === "float") ctl = `<input id="${id}" data-ntp="${p.name}" type="number" inputmode="decimal" step="${p.type === "integer" ? 1 : "any"}" ${p.minimum != null ? `min="${p.minimum}"` : ""} ${p.maximum != null ? `max="${p.maximum}"` : ""} value="${esc(v ?? "")}">`;
  else {
    const dl = p.name.endsWith("_chain") ? `nt-ch-${p.name.replace("_chain", "")}` : "";
    ctl = `<input id="${id}" data-ntp="${p.name}" type="text" maxlength="4" ${dl ? `list="${dl}"` : ""} value="${esc(v ?? "")}" placeholder="tümü">`;
  }
  return `<div class="field ${err && err.field === p.name ? "bad" : ""}">
    ${p.type === "boolean" ? "" : `<label for="${id}">${lab}</label>`}${ctl}
    <div class="note">${esc(info.h || "")}${esc(range ? ` Aralık${range}.` : "")}${esc(def)}</div>${ntFieldErr(err, p.name)}</div>`;
}
function ntStructSummary(txt) {
  const cif = /^\s*_atom_site\./m.test(txt) || /^data_/m.test(txt.slice(0, 2000));
  let atoms = 0, het = 0; const chains = new Set();
  if (cif) { for (const l of txt.split("\n")) { if (l.startsWith("ATOM")) atoms++; else if (l.startsWith("HETATM")) het++; } }
  else {
    for (const l of txt.split("\n")) {
      if (l.startsWith("ENDMDL")) break;
      if (l.startsWith("ATOM  ")) { atoms++; chains.add(l.slice(21, 22).trim()); } else if (l.startsWith("HETATM")) het++;
    }
  }
  if (!atoms && !het) return { text: "koordinat satırı bulunamadı (ATOM/HETATM)", bad: true, chains: [] };
  const ch = [...chains].filter(Boolean);
  return { text: `${cif ? "mmCIF" : "PDB"} · ${atoms} ATOM${het ? ` + ${het} HETATM` : ""}${ch.length ? ` · zincir ${ch.join(", ")}` : ""} · istemci önizlemesi`, chains: ch };
}
function ntParseAln(txt) {
  const recs = []; let cur = null;
  for (const line of String(txt).replace(/^﻿/, "").replace(/\r\n?/g, "\n").split("\n")) {
    if (line.startsWith(">")) { cur = { name: line.slice(1).trim() || `seq${recs.length + 1}`, seq: "" }; recs.push(cur); }
    else if (cur) cur.seq += line.replace(/[\s\d]/g, "");
  }
  return recs;
}
function ntAlnSummary(txt) {
  if (!/^\s*>/.test(txt)) return { text: "hizalı FASTA değil: kayıtlar “>” ile başlamalı", bad: true };
  const r = ntParseAln(txt), w = r.map(x => x.seq.length), mn = Math.min(...w), mx = Math.max(...w);
  return { text: `${r.length} dizi · ${mn === mx ? `${mx} sütun` : `uzunluklar ${mn}–${mx}`} · istemci önizlemesi`, bad: mn === 0 };
}
function ntReady(spec) { return spec.params.filter(p => NT_INPUT_TYPES.includes(p.type) && p.required).every(p => (ntIns(spec.id)[p.name] || "").trim()); }
function ntReadyText(spec) {
  const miss = spec.params.filter(p => NT_INPUT_TYPES.includes(p.type) && p.required && !(ntIns(spec.id)[p.name] || "").trim());
  return miss.length ? `Eksik: ${miss.map(p => ntInLabel(p.name)).join(", ")}` : `Mod: ${S.mode === "expert" ? "Uzman" : "Rehberli"} · aynı motor, aynı yapılandırma hash'i`;
}
function ntSetInput(spec, name, text, fileName) {
  ntIns(spec.id)[name] = text;
  (NT.names[spec.id] ||= {})[name] = fileName || "";
  if (NTX.err && NTX.err.field === name) NTX.err = null;
  ntSave();
}
function ntBindForm(spec) {
  $$("[data-nttool]").forEach(b => b.onclick = () => { if (b.dataset.nttool !== NT.tool) { NT.tool = b.dataset.nttool; NTX.err = null; ntSave(); renderNative(); } });
  $$("[data-ntex]").forEach(b => b.onclick = () => {
    const x = NTX.examples[spec.id][b.dataset.ntex];
    NT.inputs[spec.id] = { ...x.inputs };
    NT.names[spec.id] = Object.fromEntries(Object.keys(x.inputs).map(k => [k, (NT_EX[b.dataset.ntex] || "örnek") + " (DEMO)"]));
    NT.params[spec.id] = { ...(x.params || {}) };
    NTX.err = null; ntSave(); renderNative(); toast(`Örnek yüklendi: ${NT_EX[b.dataset.ntex] || x.label}. Yapay veri; biyolojik sonuç değildir.`);
  });
  $$("[data-ntin]").forEach(ta => {
    ta.oninput = () => { ntSetInput(spec, ta.dataset.ntin, ta.value, ""); ntRefreshField(spec, ta.dataset.ntin);
      clearTimeout(NTX.staleT); NTX.staleT = setTimeout(() => ntStaleCheck(spec), 250); };
  });
  $$("[data-ntfile]").forEach(b => b.onclick = () => {
    const i = document.createElement("input"); i.type = "file"; i.accept = b.dataset.accept;
    i.onchange = async () => {
      const f = i.files[0]; if (!f) return;
      const lim = (spec.resources?.max_input_mb || 20) * 1024 * 1024;
      if (f.size > lim) { NTX.err = { tool: spec.id, code: "resource", field: b.dataset.ntfile, message: `input '${b.dataset.ntfile}' is larger than ${spec.resources.max_input_mb} MB` }; renderNative(); return; }
      try { ntSetInput(spec, b.dataset.ntfile, await f.text(), f.name); renderNative(); }
      catch (e) { toast("Dosya okunamadı: " + e.message); }
    };
    i.click();
  });
  $$("[data-ntclear]").forEach(b => b.onclick = () => { ntSetInput(spec, b.dataset.ntclear, "", ""); renderNative(); });
  $$("[data-ntp]").forEach(c => c.onchange = () => {
    const p = spec.params.find(x => x.name === c.dataset.ntp), P = ntPar(spec.id);
    if (p.type === "boolean") P[p.name] = c.checked;
    else if (p.type === "integer" || p.type === "float") { if (c.value.trim() === "") delete P[p.name]; else P[p.name] = Number(c.value); }
    else P[p.name] = c.value.trim();
    if (NTX.err && NTX.err.field === p.name) { NTX.err = null; c.closest(".field").classList.remove("bad"); c.closest(".field").querySelector(".nt-ferr")?.remove(); }
    ntSave(); ntStaleCheck(spec);
  });
  $("#nt-run").onclick = () => ntRun(spec);
  $("#nt-reset").onclick = () => { NT.params[spec.id] = {}; NTX.err = null; ntSave(); renderNative(); };
}
function ntRefreshField(spec, name) {     // update the summary line + run button without re-rendering the text box
  const p = spec.params.find(x => x.name === name), box = $(`#nti-${name}`); if (!box) return;
  const txt = ntIns(spec.id)[name] || "", sum = txt ? (p.type === "structure" ? ntStructSummary(txt) : ntAlnSummary(txt)) : null;
  const s = box.querySelector(".nt-sum"); s.className = `nt-sum ${sum && sum.bad ? "err" : "muted"}`; s.textContent = sum ? sum.text : "boş";
  box.classList.remove("bad"); box.querySelector(".nt-ferr")?.remove();
  if (p.type === "structure") {
    let dl = $(`#nt-ch-${name}`);
    if (sum && sum.chains.length) { if (!dl) { dl = document.createElement("datalist"); dl.id = `nt-ch-${name}`; box.appendChild(dl); } dl.innerHTML = sum.chains.map(c => `<option value="${esc(c)}">`).join(""); }
  }
  $("#nt-run").disabled = !ntReady(spec) || NTX.busy; $(".nt-ready").textContent = ntReadyText(spec);
}

/* ---------------------------------------------------------------- run + poll (same job API as EMBOSS tools) */
async function ntRun(spec) {
  if (NTX.busy || !ntReady(spec)) return;
  const inputs = {}; for (const p of spec.params) if (NT_INPUT_TYPES.includes(p.type) && (ntIns(spec.id)[p.name] || "").trim()) inputs[p.name] = ntIns(spec.id)[p.name];
  const body = { tool: spec.id, mode: S.mode, params: { ...ntPar(spec.id) }, inputs };
  NTX.busy = true; NTX.err = null; renderNative();
  try {
    const r = await fetch("/api/jobs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { NTX.err = { tool: spec.id, message: d.error || r.statusText, code: d.code || (r.status === 413 ? "resource" : "invalid_input"), field: d.field || null }; return; }
    NTX.jd[d.id] = d;
    NT.jobs = [{ id: d.id, tool: spec.id, created: d.created, label: ntInputLabel(spec), fp: ntFp(spec) },
      ...NT.jobs.filter(j => j.id !== d.id)].slice(0, 30);
    NTX.lastStale = false;
    NT.current[spec.id] = d.id; ntSave(); ntPoll();
  } catch (e) { NTX.err = { tool: spec.id, message: "Sunucuya ulaşılamadı: " + e.message, code: "internal", field: null }; }
  finally { NTX.busy = false; if (S.view === "native") renderNative(); }
}
const ntLive = j => j && (j.status === "queued" || j.status === "running");
function ntPoll() {
  clearTimeout(NTX.pollT);
  if (!NT.jobs.some(r => ntLive(NTX.jd[r.id]))) return;
  NTX.pollT = setTimeout(async () => {
    for (const ref of NT.jobs.filter(r => ntLive(NTX.jd[r.id]))) {
      try { NTX.jd[ref.id] = await api("/api/jobs/" + ref.id); }
      catch (e) { NTX.jd[ref.id] = { id: ref.id, status: "failed", error: e.message }; }
      const j = NTX.jd[ref.id], d = j.error_detail;
      if (j.status === "failed" && d?.code === "resource") ntResources();
      // a run-time error naming a field (e.g. a chain with no atoms) is also marked on that field of the form
      if (j.status === "failed" && d?.field && NT.current[ref.tool] === ref.id) NTX.err = { tool: ref.tool, ...d, fromJob: true };
    }
    if (NTX.err?.fromJob && S.view === "native") renderNative(); else ntRefreshOut();
    ntPoll();
  }, 300);
}
async function ntEnsureJob(spec) {
  const id = NT.current[spec.id];
  if (!id || NTX.jd[id]) return;
  NTX.jd[id] = { id, status: "loading" };
  try { NTX.jd[id] = await api("/api/jobs/" + id); }
  catch (e) { NTX.jd[id] = { id, status: "missing", error: e.message }; }
  ntRefreshOut(); ntPoll();
}
async function ntResources() {
  try { NTX.res = await api("/api/resources"); } catch (e) { NTX.res = { error: e.message }; }
  ntRefreshOut();
}
async function ntFile(j, name) {
  const k = `${j.id}/${name}`;
  if (NTX.files[k] !== undefined) return NTX.files[k];
  const r = await fetch(`/api/jobs/${j.id}/file/${encodeURIComponent(name)}`);
  if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
  return (NTX.files[k] = await r.text());
}

/* ---------------------------------------------------------------- results */
const NT_ST = { queued: ["st-running", "kuyrukta"], running: ["st-running", "çalışıyor"], done: ["st-done", "tamamlandı"],
  failed: ["st-failed", "başarısız"], cancelled: ["st-unsupported", "iptal edildi"], loading: ["st-preview", "yükleniyor"], missing: ["st-stale", "bulunamadı"] };
function ntResult(spec) {
  const id = NT.current[spec.id];
  if (!id) return `<div class="empty nt-empty">${esc(NT_TXT[spec.id]?.empty || "Henüz sonuç yok.")}</div>`;
  const j = NTX.jd[id] || { status: "loading" }, st = NT_ST[j.status] || ["", j.status], ref = ntRef(id);
  const label = ref?.label || "adı kaydedilmemiş girdi", stale = ntIsStale(spec, ref);
  const ev = () => typeof evidenceBlock === "function" ? evidenceBlock({ id }, j, label) : "";
  const head = `<header><b>${esc(NT_TXT[spec.id]?.title || spec.id)}</b><span class="chip ${st[0]}">${st[1]}</span>
    ${stale ? `<span class="chip st-stale">önceki sonuç</span>` : ""}
    ${j.runtime_s != null ? `<span class="src">${esc(j.runtime_s)} s</span>` : ""}
    ${S.mode === "expert" && j.config ? `<span class="src" title="yapılandırma hash'i">${esc(j.config.config_hash)}</span>` : ""}
    <span class="sp"></span><span class="src" title="iş kimliği (dışa aktarımlarda da bu kimlik/hash kullanılır)">${esc(id)}</span></header>
    <div class="nt-src">Girdi: <b>${esc(label)}</b>${j.config?.params ? ` <span class="muted">· ${esc(ntParamSummary(spec, j.config.params))}</span>` : ""}</div>
    ${stale ? `<div class="nt-stalebar" role="status"><b>Önceki sonuç · ${esc(label)}</b>
      <span>Formdaki girdi veya ayarlar bu çalışmadan sonra değişti; aşağıdaki değerler formdaki yeni girdiye ait değil.</span>
      <button class="btn sm primary" data-ntrerun ${ntReady(spec) ? "" : "disabled"}>Yeni girdiyle çalıştır</button></div>` : ""}`;
  const card = inner => `<div class="rcard ${stale ? "nt-stale" : ""}">${head}${inner}</div>`;
  if (j.status === "loading") return card(`<div class="muted">İş kaydı okunuyor…</div>`);
  if (j.status === "missing") return card(`<div class="empty">Bu iş sunucuda bulunamadı (${esc(ntMsg(j.error))}). Yeniden çalıştırabilirsiniz.</div>`);
  if (ntLive(j)) return `<div class="rcard" aria-busy="true">${head}<p class="muted">${j.status === "queued"
    ? "Kuyrukta: kaynak kapısı boş bir CPU yuvası ya da yeterli bellek bekliyor olabilir." : "Hesaplanıyor…"}</p>
    <button class="btn sm" data-ntcancel="${esc(id)}" ${j.status === "running" ? 'disabled title="Çalışmaya başlamış yerel iş durdurulamaz"' : ""}>İptal</button></div>`;
  if (j.status === "cancelled") return card(`<div class="empty">İş başlamadan iptal edildi.</div>`);
  if (j.status === "failed") return card(ntFailure(j) + ev());
  const body = spec.id === "native.superpose" ? ntSuperpose(j) : ntConservation(j);
  return card(`
    ${(j.warnings || []).length ? `<ul class="warns">${j.warnings.map(w => `<li title="${esc(w)}">${esc(ntMsg(w))}</li>`).join("")}</ul>` : ""}
    <div class="nt-body">${body}</div>
    <div class="exp"><span class="label">Dışa aktar</span>
      ${["csv", "json", "html", "zip"].map(f => `<a class="btn sm" href="/api/jobs/${esc(id)}/export/${f}" download>${f.toUpperCase()}</a>`).join("")}
      ${spec.id === "native.superpose" ? ntSupDownload(j) : ""}</div>
    ${ev()}`);
}
function ntParamSummary(spec, p) {
  if (spec.id === "native.superpose") {
    const at = NT_PARAM.atoms.ch[p.atoms] || p.atoms;
    return `${at.replace(" (önerilen)", "")} · zincir ${p.mobile_chain || "tümü"} → ${p.target_chain || "tümü"} · eşik ${p.cutoff} × RMSD · ${p.cycles} döngü`
      + (S.mode === "expert" ? ` · eşleştirme ${p.match} · HETATM ${p.include_hetatm ? "dahil" : "hariç"}` : "");
  }
  return `boşluk sınırı %${p.max_gap_pct}`;
}function ntFailure(j) {
  const d = j.error_detail || { code: /^\[Errno|Traceback/.test(j.error || "") ? "internal" : null, message: j.error, field: null };
  let extra = "";
  if (d.code === "resource") {
    const r = NTX.res;
    extra = `<p class="muted">İş, bu bilgisayarın kaynak sınırına takıldı: aynı anda çalışan iş sayısı ya da kullanılabilir bellek yetmiyor.
      Daha küçük bir girdi deneyin (ör. tek zincir, yalnız Cα) ya da diğer işlerin bitmesini bekleyin.</p>
      ${r && !r.error ? `<dl class="kv"><dt>Çalışan iş / CPU yuvası</dt><dd>${esc(r.running)} / ${esc(r.cpu_slots)}</dd>
        <dt>Ayrılmış / bütçe</dt><dd>${esc(r.reserved_mb)} / ${esc(r.budget_mb)} MB</dd>
        <dt>Sistemde boş bellek</dt><dd>${r.available_mb == null ? "ölçülemedi" : esc(Math.round(r.available_mb)) + " MB"}</dd></dl>` : ""}`;
  }
  const fieldHint = d.field ? ` <span class="muted">(alan: ${esc(ntParamLabel(d.field))})</span>` : "";
  return `<div class="warns err" role="alert">${ntErrText({ code: d.code || "internal", message: d.message || j.error, field: null })}${fieldHint}</div>${extra}`;
}
function ntKpis(list) { return `<div class="kpis">${list.map(([v, l, t]) => `<div class="kpi"${t ? ` title="${esc(t)}"` : ""}><b>${esc(v ?? "–")}</b><span>${esc(l)}</span></div>`).join("")}</div>`; }
function ntTabs(key, tabs) {
  const cur = tabs.some(t => t[0] === NTX.tab[key]) ? NTX.tab[key] : tabs[0][0];
  return `<div class="tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" data-nttab="${key}:${k}" aria-selected="${k === cur}">${esc(l)}</button>`).join("")}</div>` +
    `<div class="nt-tabbody">${tabs.find(t => t[0] === cur)[2]()}</div>`;
}

/* superpose */
function ntSuperpose(j) {
  const r = j.results || {}, rej = r.n_pairs - r.n_atoms, guided = S.mode === "guided";
  const kp = [[r.rmsd, `Son RMSD (Å) · ${r.n_atoms} çift`, "Eleme sonrası kalan çiftler üzerinden en küçük kareler RMSD"],
    [r.rmsd_initial_fit, "İlk fit RMSD (Å) · tüm çiftler", "Eleme öncesi, tüm eşleşen çiftlerle fit"],
    [`${r.n_atoms} / ${r.n_pairs}`, "Kullanılan / eşleşen çift"], [rej, "Elenen çift"], [r.cycles_run, "Çalışan döngü"]];
  if (!guided) kp.push([r.rmsd_no_fit, "Fit öncesi RMSD (Å)", "Hiç taşımadan, dosyadaki koordinatlarla"],
    [r.rmsd_all_pairs_final_transform, "Son dönüşümle tüm çiftler (Å)", "Son dönüşüm uygulandığında elenenler dahil tüm çiftlerin RMSD'si"]);
  const shape = r.fitted_shape && r.fitted_shape.class !== "general"
    ? `<div class="warns">Fit edilen atomlar <b>${esc(NT_SHAPE[r.fitted_shape.class] || r.fitted_shape.class)}</b> dağılımlı: bazı dönme yönleri verilerle belirlenmez.</div>` : "";
  const interp = guided ? `<div class="interp">${rej > 0
    ? `${esc(r.n_pairs)} eşleşen çiftten ${esc(rej)} tanesi aykırı bulunup elendi; kalan ${esc(r.n_atoms)} çiftle RMSD ${esc(r.rmsd)} Å. Elemeden önce tüm çiftlerle RMSD ${esc(r.rmsd_initial_fit)} Å idi.`
    : `${esc(r.n_pairs)} çiftin hiçbiri elenmedi; RMSD ${esc(r.rmsd)} Å.`}
    RMSD seçilen atomlara ve eleme ayarlarına bağlıdır: yalnızca aynı ayarlarla elde edilen değerleri karşılaştırın.</div>` : "";
  const tabs = [["rej", "Eleme geçmişi", () => ntRejTable(r)], ["pairs", `Atom çiftleri (${r.n_pairs})`, () => ntPairTable(j)]];
  tabs.push(["tf", "Dönüşüm", () => ntTransform(r)]);
  if (!guided) tabs.push(["json", "Ham sonuç", () => ntRawJson(r, "pairs")]);
  const view = `<div class="nt-primary"><button class="btn sm sage" data-ntview="${esc(j.id)}">3B karşılaştır</button>
    <span class="muted">hedef ve taşınmış hareketli yapı Mol* içinde üst üste</span></div>`;
  return ntKpis(kp) + view + shape + interp + ntTabs("sup", tabs);
}
function ntRejTable(r) {
  if (!(r.rejections || []).length) return `<div class="empty">Hiçbir çift elenmedi${r.cycles_run === 0 ? " (döngü sayısı 0 ya da eşik 0: eleme kapalı)" : ": tüm uzaklıklar eşik × RMSD sınırının altında"}.</div>`;
  return `<table class="pv-tab nt-num"><thead><tr><th>Döngü</th><th>RMSD (eleme öncesi, Å)</th><th>Elenen çift</th></tr></thead><tbody>
    ${r.rejections.map(x => `<tr><td>${esc(x.cycle)}</td><td>${esc(x.rmsd_before)}</td><td>${esc(x.rejected)}</td></tr>`).join("")}</tbody></table>
    <p class="note">Her döngüde, uzaklığı “eşik × o anki RMSD”yi aşan çiftler elenip fit tekrarlanır; hiçbir çift elenmeyince döngü durur.</p>`;
}
function ntPairTable(j) {
  const r = j.results, key = j.id, sort = NTX.sort[key] || "file", only = !!NTX.only[key];
  let rows = r.pairs.map((p, i) => ({ ...p, i: i + 1 }));
  if (only) rows = rows.filter(p => !p.kept);
  if (sort === "dist") rows = rows.slice().sort((a, b) => b.distance - a.distance);
  const max = Math.max(...r.pairs.map(p => p.distance), 1e-9), lim = NTX.page[key + ":pairs"] || NT_PAGE.pairs;
  return `<div class="nt-tools-row"><span class="muted">Sırala:</span>
      <button class="btn sm ${sort === "file" ? "" : "ghost"}" data-ntsort="${esc(key)}:file">dosya sırası</button>
      <button class="btn sm ${sort === "dist" ? "" : "ghost"}" data-ntsort="${esc(key)}:dist">uzaklık (büyükten)</button>
      <label class="nt-check"><input type="checkbox" data-ntonly="${esc(key)}" ${only ? "checked" : ""}> yalnız elenenler</label></div>
    ${rows.length ? `<table class="pv-tab nt-num"><thead><tr><th>#</th><th>Hareketli atom</th><th>Hedef atom</th><th>Uzaklık (Å)</th><th>Durum</th></tr></thead><tbody>
    ${rows.slice(0, lim).map(p => `<tr class="${p.kept ? "" : "bad"}"><td>${p.i}</td><td class="mono">${esc(p.mobile)}</td><td class="mono">${esc(p.target)}</td>
      <td><span class="nt-bar" style="--w:${(100 * p.distance / max).toFixed(1)}%"></span>${esc(p.distance)}</td><td>${p.kept ? "kullanıldı" : "elendi"}</td></tr>`).join("")}</tbody></table>
    ${rows.length > lim ? `<button class="btn sm ghost" data-ntmore="${esc(key)}:pairs">${rows.length - lim} satır daha göster</button>` : ""}`
    : `<div class="empty">Elenen çift yok.</div>`}
    <p class="note">Uzaklıklar son dönüşüm uygulandıktan sonra ölçülür. Etiket biçimi: zincir/kalıntı adı+numara/atom.</p>`;
}
function ntTransform(r) {
  const m = r.rotation || [], t = r.translation || [];
  return `<table class="pv-tab nt-num nt-mat"><thead><tr><th></th><th>x</th><th>y</th><th>z</th><th>öteleme</th></tr></thead><tbody>
    ${m.map((row, i) => `<tr><th>${"xyz"[i]}</th>${row.map(v => `<td>${esc(v)}</td>`).join("")}<td>${esc(t[i])}</td></tr>`).join("")}</tbody></table>
    <p class="note mono">${esc(r.transform_convention || "")}</p>
    <dl class="kv"><dt>Fit edilen atom dağılımı</dt><dd>${esc(NT_SHAPE[r.fitted_shape?.class] || r.fitted_shape?.class || "–")}</dd>
      <dt>Yayılım (Å, ana eksenler)</dt><dd>${esc((r.fitted_shape?.spread || []).join(" · "))}</dd></dl>`;
}
function ntRawJson(r, listKey) {
  const n = (r[listKey] || []).length, cut = n > 50 ? { ...r, [listKey]: r[listKey].slice(0, 50) } : r;
  return `<pre class="nt-pre">${esc(JSON.stringify(cut, null, 1))}</pre>${n > 50 ? `<p class="note">${listKey} listesinin ilk 50 öğesi gösteriliyor; tamamı JSON dışa aktarımında.</p>` : ""}`;
}
function ntSupDownload(j) {
  const has = (j.outputs || []).includes("mobile_superposed.pdb");
  return `<button class="btn sm" data-ntdl="${esc(j.id)}" ${has ? "" : 'disabled title="Taşınmış yapı yalnızca PDB girdisi için yazılır"'}>Taşınmış yapı (PDB)</button>`;
}

/* conservation */
function ntConservation(j) {
  const r = j.results || {}, guided = S.mode === "guided";
  const kp = [[r.n_sequences, "Dizi"], [r.n_columns, "Sütun"], [`${r.n_scored} / ${r.n_columns}`, "Puanlanan sütun", `Boşluk oranı %${r.max_gap_pct} altında olanlar`],
    [r.mean_score, "Ortalama skor (0–10)", "Puanlanan sütunların ortalaması"], [r.fully_conserved_columns, "Tümüyle özdeş sütun (*)"]];
  const tabs = [["grid", "Hizalama + skorlar", () => ntGrid(j)], ["cols", "Sütun tablosu", () => ntColTable(j)], ["legend", "Semboller ne demek?", () => ntLegend(r)]];
  if (!guided) tabs.push(["json", "Ham sonuç", () => ntRawJson(r, "columns")]);
  return ntKpis(kp) + (guided ? `<div class="interp">Her sütunun altındaki rakam, 10 özellikten kaçının sütunda korunduğunu gösterir; “*” tüm kalıntılar aynı, “+” tüm özellikler korunmuş ama kalıntılar farklı, “-” sütun çok boşluklu olduğu için puanlanmadı. Bir sütuna tıklayınca ayrıntısı açılır.</div>` : "")
    + ntTabs("cons", tabs);
}
function ntGrid(j) {
  const r = j.results, key = j.id, inName = j.input_files?.alignment || "alignment.fasta", fk = `${key}/${inName}`;
  if (NTX.files[fk] === undefined) {
    ntFile(j, inName).then(ntRefreshOut).catch(e => { NTX.files[fk] = null; NTX.fileErr = e.message; ntRefreshOut(); });
    return `<div class="muted">Hizalama okunuyor…</div>`;
  }
  const recs = NTX.files[fk] ? ntParseAln(NTX.files[fk]) : [];
  const start = NTX.page[key + ":c0"] || 0, end = Math.min(r.n_columns, start + NT_PAGE.cols);
  const maxRows = NT_PAGE.rows[S.mode] || 30, rows = recs.slice(0, maxRows), sel = NTX.col[key];
  const cols = r.columns.slice(start, end);
  const nav = r.n_columns > NT_PAGE.cols ? `<div class="nt-tools-row"><button class="btn sm ghost" data-ntcol0="${esc(key)}:${Math.max(0, start - NT_PAGE.cols)}" ${start ? "" : "disabled"}>‹ önceki</button>
    <span class="muted">sütun ${start + 1}–${end} / ${r.n_columns}</span>
    <button class="btn sm ghost" data-ntcol0="${esc(key)}:${start + NT_PAGE.cols}" ${end < r.n_columns ? "" : "disabled"}>sonraki ›</button></div>` : "";
  const cell = (c, inner, cls = "") => `<td class="${cls}${sel === c.column ? " on" : ""}${c.score == null ? " uns" : ""}" data-ntc="${esc(key)}:${c.column}">${inner}</td>`;
  const ruler = cols.map(c => `<th class="nt-rul">${c.column % 10 === 0 || c.column === start + 1 ? c.column : ""}</th>`).join("");
  return `${nav}<div class="nt-aln" role="region" aria-label="Hizalama ve sütun skorları" tabindex="0"><table class="nt-grid">
    <thead><tr><th class="nt-nm"></th>${ruler}</tr></thead><tbody>
    ${rows.map(x => `<tr><th class="nt-nm" title="${esc(x.name)}">${esc(x.name.slice(0, 18))}</th>${cols.map(c => { const ch = x.seq[c.column - 1] ?? "-";
      return cell(c, esc(ch), /[-.]/.test(ch) ? "gap" : ""); }).join("")}</tr>`).join("")}
    <tr class="nt-sym"><th class="nt-nm">Sembol</th>${cols.map(c => cell(c, `<span title="Sütun ${c.column}: ${c.score == null ? "puanlanmadı (boşluk %" + c.gap_pct + ")" : "skor " + c.score + "/10"}">${esc(c.symbol)}</span>`)).join("")}</tr>
    <tr class="nt-sc"><th class="nt-nm">Skor</th>${cols.map(c => cell(c, c.score == null ? "" : `<i style="--h:${c.score * 10}%"></i>`)).join("")}</tr>
    ${S.mode === "expert" ? `<tr class="nt-gp"><th class="nt-nm">Boşluk %</th>${cols.map(c => cell(c, esc(Math.round(c.gap_pct)))).join("")}</tr>` : ""}
    </tbody></table></div>
    ${recs.length > maxRows ? `<p class="note">${recs.length} dizinin ilk ${maxRows} tanesi gösteriliyor; skorlar tüm diziler üzerinden hesaplandı.</p>` : ""}
    ${!recs.length ? `<p class="note">Girdi hizalaması okunamadı${NTX.fileErr ? ` (${esc(NTX.fileErr)})` : ""}; yalnızca skorlar gösteriliyor.</p>` : ""}
    ${sel ? ntColDetail(r, sel) : `<p class="note">Ayrıntı için bir sütuna tıklayın.</p>`}`;
}
function ntColDetail(r, n) {
  const c = r.columns[n - 1]; if (!c) return "";
  const cp = c.conserved_properties || {}, has = [], hasnt = [], mixed = [];
  for (const p of r.property_names) (cp[p] === 1 ? has : cp[p] === 0 ? hasnt : mixed).push(NT_PROP[p] || p);
  return `<div class="nt-col" role="region" aria-label="Sütun ${n} ayrıntısı"><b>Sütun ${esc(n)}</b>
    <dl class="kv"><dt>Sembol</dt><dd>${esc(c.symbol)}</dd><dt>Skor</dt><dd>${c.score == null ? "puanlanmadı" : esc(c.score) + " / 10"}</dd>
      <dt>Özdeş</dt><dd>${c.identical ? "evet: boşluk dışındaki tüm kalıntılar aynı" : "hayır"}</dd><dt>Boşluk</dt><dd>%${esc(c.gap_pct)}</dd>
      <dt>Kalıntı (boşluk hariç)</dt><dd>${esc(c.residues)}</dd></dl>
    ${c.score == null ? `<p class="note">Boşluk oranı %${esc(c.gap_pct)} ≥ %${esc(r.max_gap_pct)}: sütun puanlanmadı.</p>` : `
    <div class="nt-props"><span class="label">Korunan: hepsinde var</span> ${has.map(p => `<span class="chip st-done">${esc(p)}</span>`).join(" ") || '<span class="muted">–</span>'}</div>
    <div class="nt-props"><span class="label">Korunan: hiçbirinde yok</span> ${hasnt.map(p => `<span class="chip plain">${esc(p)}</span>`).join(" ") || '<span class="muted">–</span>'}</div>
    <div class="nt-props"><span class="label">Korunmayan (karışık)</span> ${mixed.map(p => `<span class="chip st-unsupported">${esc(p)}</span>`).join(" ") || '<span class="muted">–</span>'}</div>`}
  </div>`;
}
function ntColTable(j) {
  const r = j.results, key = j.id, lim = NTX.page[key + ":cols"] || NT_PAGE.table;
  const fmtP = c => { const cp = c.conserved_properties || {};
    const y = r.property_names.filter(p => cp[p] === 1).map(p => NT_PROP[p] || p), n = r.property_names.filter(p => cp[p] === 0).map(p => NT_PROP[p] || p);
    return `${y.length ? `var: ${y.join(", ")}` : ""}${y.length && n.length ? " · " : ""}${n.length ? `yok: ${n.join(", ")}` : ""}`; };
  return `<table class="pv-tab nt-num"><thead><tr><th>Sütun</th><th>Sembol</th><th>Skor</th><th>Özdeş</th><th>Boşluk %</th><th>Kalıntı</th><th>Korunan özellikler</th></tr></thead><tbody>
    ${r.columns.slice(0, lim).map(c => `<tr><td>${c.column}</td><td class="mono">${esc(c.symbol)}</td><td>${c.score == null ? "–" : esc(c.score)}</td>
      <td>${c.identical ? "evet" : "–"}</td><td>${esc(c.gap_pct)}</td><td>${esc(c.residues)}</td><td>${esc(fmtP(c))}</td></tr>`).join("")}</tbody></table>
    ${r.columns.length > lim ? `<button class="btn sm ghost" data-ntmore="${esc(key)}:cols">${r.columns.length - lim} satır daha göster</button>` : ""}`;
}
function ntLegend(r) {
  return `<div class="nt-legend"><dl class="kv nt-kv-left">
    <dt class="mono">*</dt><dd>Sütundaki tüm kalıntılar aynı (skor 10).</dd>
    <dt class="mono">+</dt><dd>10 özelliğin hepsi korunmuş ama kalıntılar farklı (skor 10).</dd>
    <dt class="mono">0–9</dt><dd>Korunan özellik sayısı. Bir özellik, oy veren tüm kalıntılarda aynıysa korunmuş sayılır: hepsi sahip (“var”) ya da hiçbiri sahip değil (“yok”).</dd>
    <dt class="mono">-</dt><dd>Boşluk oranı %${esc(r.max_gap_pct)} ya da üzerinde: sütun puanlanmadı.</dd></dl>
    <p class="note">Özellikler (Taylor 1986): ${r.property_names.map(p => esc(NT_PROP[p] || p)).join(", ")}.</p>
    <p class="note">Oy kuralı (Jalview): bir kalıntı türü sütunda dizilerin %${esc(r.threshold_pct)}'ünden fazlasında görülüyorsa oy verir (34'ten az dizide her tür oy verir). Boşluklar da aynı kurala göre “tüm özelliklere sahip” bir oy olarak katılır; bu yüzden az boşluklu sütunlarda “yok” korunumu bozulabilir.
    Boşluk yüzdesi ve özdeşlik ham karakterlerle hesaplanır.</p>
    <p class="note">Kaynak: Livingstone & Barton (1993) AMAS; sonuçlar Jalview 2.11.5.3 ile 104/104 golden durumda birebir aynı.</p></div>`;
}

/* history + about */
function ntHistory(spec) {
  const list = NT.jobs.filter(j => j.tool === spec.id);
  if (!list.length) return "";
  return `<details class="nt-hist" data-k="hist"><summary><span class="label">Bu araçla önceki işler (${list.length})</span></summary><ul>
    ${list.map(ref => { const j = NTX.jd[ref.id], st = NT_ST[j?.status] || ["st-stale", "kayıtlı"];
      return `<li><button class="btn sm ${NT.current[spec.id] === ref.id ? "" : "ghost"}" data-ntopen="${esc(ref.id)}">${esc(ref.label || ref.id)}</button>
        <span class="chip ${st[0]}">${st[1]}</span><span class="src">${esc(ref.id)}</span></li>`; }).join("")}</ul></details>`;
}
const NT_ABOUT = {
  "native.superpose": "Yöntem: en küçük kareler katı cisim süperpozisyonu (Horn kuaterniyon yöntemi) ve PyMOL'ün aykırı çift eleme döngüsü. Doğrulama: aynı girdiler PyMOL 3.1.0 ile çalıştırıldı; 129 durumda RMSD farkı en fazla 0.00008 Å. Her çalışmada son fit ayrıca Biopython ile yeniden hesaplanır (kurulu ise).",
  "native.conservation": "Yöntem: AMAS fizikokimyasal korunum (Livingstone & Barton 1993; özellik tablosu Taylor 1986). Doğrulama: aynı girdiler Jalview 2.11.5.3 ile çalıştırıldı; 104 durumun hepsinde sütun sembolleri birebir aynı. Bu çalışma için ikinci bağımsız hesap yoktur.",
};
function ntAbout(spec) {
  const tech = `<dl class="kv nt-kv-left"><dt>Yöntem</dt><dd>${esc(spec.method)}</dd>
      <dt>Doğrulama</dt><dd>${esc(spec.validation?.oracle || "")} · golden: <span class="mono">${esc(spec.validation?.golden || "")}</span></dd>
      <dt>Durum</dt><dd>${Object.entries(spec.status || {}).map(([k, v]) => `${esc(k)}: ${esc(v)}`).join("<br>")}</dd>
      <dt>Kaynaklar</dt><dd>${(spec.references || []).map(esc).join("<br>")}</dd>
      <dt>Sürüm</dt><dd class="mono">${esc(spec.id)} ${esc(spec.version)}</dd></dl>`;
  const guided = S.mode === "guided";
  return `<details class="rcard nt-about" data-k="about" ${guided ? "open" : ""}><summary><span class="label">Yöntem, doğrulama ve sınırlamalar</span></summary>
    ${guided ? `<p class="nt-aboutp">${esc(NT_ABOUT[spec.id] || "")}</p>` : tech}
    <p class="note">Sınırlar: en fazla ${esc(spec.resources?.max_input_mb)} MB girdi · zaman aşımı ${esc(spec.resources?.timeout_s)} s.</p>
    <div class="label" style="margin-top:8px">Sınırlamalar</div><ul class="nt-lim">${(NT_LIMITS[spec.id] || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul>
    ${guided ? `<details class="nt-tech"><summary class="muted">Teknik ayrıntılar (İngilizce, kaynak dosyalar)</summary>${tech}</details>` : ""}</details>`;
}
/* ---------------------------------------------------------------- result interactions */
function ntBindResult(spec) {
  $$("[data-nttab]").forEach(b => b.onclick = () => { const [k, v] = b.dataset.nttab.split(":"); NTX.tab[k] = v; ntRefreshOut(); });
  $$("[data-ntsort]").forEach(b => b.onclick = () => { const [k, v] = b.dataset.ntsort.split(":"); NTX.sort[k] = v; ntRefreshOut(); });
  $$("[data-ntonly]").forEach(c => c.onchange = () => { NTX.only[c.dataset.ntonly] = c.checked; ntRefreshOut(); });
  $$("[data-ntmore]").forEach(b => b.onclick = () => { const k = b.dataset.ntmore; NTX.page[k] = (NTX.page[k] || (k.endsWith(":pairs") ? NT_PAGE.pairs : NT_PAGE.table)) * 4; ntRefreshOut(); });
  $$("[data-ntcol0]").forEach(b => b.onclick = () => { const [k, v] = b.dataset.ntcol0.split(":"); NTX.page[k + ":c0"] = +v; ntRefreshOut(); });
  $$(".nt-grid").forEach(g => {       // column cursor: hovering any cell lights the whole column
    let hov = null;
    const set = k => { if (k === hov) return; $$(".hov", g).forEach(x => x.classList.remove("hov")); hov = k;
      if (k) $$(`[data-ntc="${k}"]`, g).forEach(x => x.classList.add("hov")); };
    g.onmouseover = e => set(e.target.closest("[data-ntc]")?.dataset.ntc || null);
    g.onmouseleave = () => set(null);
  });
  $$("[data-ntc]").forEach(td => td.onclick = () => { const [k, v] = td.dataset.ntc.split(":"); NTX.col[k] = NTX.col[k] === +v ? null : +v; ntRefreshOut(); });
  $$("[data-ntopen]").forEach(b => b.onclick = () => { NT.current[spec.id] = b.dataset.ntopen; ntSave(); ntEnsureJob(spec); ntRefreshOut(); });
  $$("[data-ntcancel]").forEach(b => b.onclick = async () => {
    try { const r = await api(`/api/jobs/${b.dataset.ntcancel}/cancel`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
      toast(r.cancelled ? "İptal istendi." : "İş zaten çalışıyor ya da bitmiş; iptal edilemedi."); }
    catch (e) { toast("İptal edilemedi: " + e.message); }
  });
  $$("[data-ntdl]").forEach(b => b.onclick = async () => {
    const j = NTX.jd[b.dataset.ntdl];
    try { download(`superposed_${j.config?.config_hash || j.id}.pdb`, await ntFile(j, "mobile_superposed.pdb"), "chemical/x-pdb"); }
    catch (e) { toast("İndirilemedi: " + e.message); }
  });
  $$("[data-ntview]").forEach(b => b.onclick = () => ntOverlay(NTX.jd[b.dataset.ntview]));
  $$("[data-ntrerun]").forEach(b => b.onclick = () => ntRun(spec));
}
async function ntOverlay(j) {
  const r = j.results || {}, tName = j.input_files?.target, sup = (j.outputs || []).includes("mobile_superposed.pdb");
  const back = document.createElement("div");
  back.className = "pal-back pv-back";
  back.innerHTML = `<div class="pv sv-struct" role="dialog" aria-modal="true" aria-label="Süperpozisyon görüntüleyici">
    <header><b>Süperpozisyon</b><span class="muted">Mol* · yalnızca görüntüleme</span><span class="sp"></span><button class="btn sm ghost" data-x>Kapat</button></header>
    <div class="ms-wrap"><div id="ms-app" class="ms-app"><div class="muted" style="padding:20px">Mol* yükleniyor…</div></div>
      <aside class="ms-side"><dl class="kv"><dt>RMSD</dt><dd>${esc(r.rmsd)} Å</dd><dt>Çift</dt><dd>${esc(r.n_atoms)} / ${esc(r.n_pairs)}</dd></dl>
        <p class="note">1. yapı: hedef (${esc(tName || "?")}, sabit)<br>2. yapı: hareketli, dönüşüm uygulanmış (mobile_superposed.pdb)</p>
        <p class="note">Renkler Mol* varsayılanıdır; her yapı ayrı renkte çizilir. Elenen atomlar burada işaretlenmez: “Atom çiftleri” sekmesine bakın.</p>
        ${sup ? "" : `<div class="warns">Hareketli yapı mmCIF olduğu için taşınmış yapı yazılmadı; yalnızca hedef gösteriliyor.</div>`}</aside></div></div>`;
  document.body.appendChild(back);
  let viewer = null;
  const close = () => { try { viewer && viewer.dispose && viewer.dispose(); } catch (e) { /* ignore */ } back.remove(); };
  $$("[data-x]", back).forEach(b => b.onclick = close);
  back.onclick = e => { if (e.target === back) close(); };
  back.onkeydown = e => { if (e.key === "Escape") close(); };
  $("[data-x]", back).focus();
  try {
    const [tText, mText] = await Promise.all([ntFile(j, tName), sup ? ntFile(j, "mobile_superposed.pdb") : Promise.resolve(null)]);
    const molstar = await loadMolstar();
    const el = $("#ms-app", back); if (!el) return;
    el.innerHTML = "";
    viewer = await molstar.Viewer.create(el, { layoutIsExpanded: false, layoutShowControls: false, layoutShowRemoteState: false,
      layoutShowSequence: false, layoutShowLog: false, layoutShowLeftPanel: false, viewportShowExpand: false,
      viewportShowSelectionMode: false, viewportShowAnimation: false, collapseLeftPanel: true });
    await viewer.loadStructureFromData(tText, /\.(cif|mmcif)$/i.test(tName) ? "mmcif" : "pdb", false);
    if (mText) await viewer.loadStructureFromData(mText, "pdb", false);
  } catch (e) {
    const el = $("#ms-app", back);
    if (el) el.innerHTML = `<div class="warns err" style="padding:16px">${esc(e.message)}</div>`;
  }
}

/* palette entries (app.js commands() picks these up through nextCommands in labkit.js) */
function nativeCommands() {
  return [{ l: "Yapı süperpozisyonu (RMSD) — iki PDB/mmCIF", run: () => openNative("native.superpose") },
    { l: "Protein korunumu (AMAS) — hizalanmış FASTA", run: () => openNative("native.conservation") }];
}
