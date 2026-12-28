/* LocalBench — Living Laboratory UI (vanilla JS, no build step, no network beyond 127.0.0.1).
   One state object, one execution API (/api/jobs) shared by Guided and Expert modes.
   Scientific numbers shown here come from EMBOSS jobs; client-side helpers (seqtools.js) only do
   counting, reverse complement and translation, and are labelled as such. */
"use strict";
const T = window.SeqTools;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, d = 2) => v === null || v === undefined || Number.isNaN(+v) ? "–" : Number(v).toFixed(d);
const uid = p => p + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/* ---------------------------------------------------------------- constants */
const TOOL_UI = {
  "emboss.pepstats": { short: "Fizikokimyasal profil", verb: "Profil çıkar" },
  "emboss.iep": { short: "İzoelektrik nokta", verb: "pI hesapla" },
  "emboss.pepinfo": { short: "Tarama · hidropati ve sınıflar", verb: "Tara" },
  "emboss.needle": { short: "Global hizalama", verb: "Global hizala" },
  "emboss.water": { short: "Yerel hizalama", verb: "Yerel hizala" },
};
const PROTEIN_TOOLS = ["emboss.pepstats", "emboss.iep", "emboss.pepinfo"];
const PAIR_TOOLS = ["emboss.needle", "emboss.water"];
const AA_NAME = { A: "Alanin", R: "Arjinin", N: "Asparajin", D: "Aspartat", C: "Sistein", Q: "Glutamin", E: "Glutamat", G: "Glisin",
  H: "Histidin", I: "İzolösin", L: "Lösin", K: "Lizin", M: "Metiyonin", F: "Fenilalanin", P: "Prolin", S: "Serin", T: "Treonin",
  W: "Triptofan", Y: "Tirozin", V: "Valin", B: "Asx (N/D)", Z: "Glx (Q/E)", X: "Bilinmeyen", U: "Selenosistein", O: "Pirolizin", J: "Lösin/İzolösin", "*": "Durdurma" };
const NT_NAME = { A: "Adenin", C: "Sitozin", G: "Guanin", T: "Timin", U: "Urasil", N: "Herhangi", R: "A/G", Y: "C/T", S: "G/C", W: "A/T", K: "G/T", M: "A/C", B: "C/G/T", D: "A/G/T", H: "A/C/T", V: "A/C/G" };
const CLS = {}; // client-side display classes for colouring only (legend explains)
"AVLIM".split("").forEach(c => CLS[c] = "h"); "FWY".split("").forEach(c => CLS[c] = "a"); "KRH".split("").forEach(c => CLS[c] = "+");
"DE".split("").forEach(c => CLS[c] = "-"); "STNQC".split("").forEach(c => CLS[c] = "p"); "GP".split("").forEach(c => CLS[c] = "o");
const DEMO_DNA = ">DEMO_DNA yapay test dizisi - biyolojik veri DEGIL\n" +
  "ATGGCTAGCAAAGGAGAAGAACTGTTTACCGGTGTTGTGCCGATTCTGGTGGAACTGGATGGCGATGTGAACGGTCATAAATTTAGCGTGCGT" +
  "GGCGAAGGTGAAGGCGATGCGACCAACGGTAAACTGACCCTGAAATTTATCTGCACCACCGGTAAACTGCCGGTGCCGTGGCCGACCCTGGTGACC" +
  "ACCCTGACCTATGGCGTGCAGTGCTTTAGCCGTTATCCGGATCATATGAAACGCCATGATTTCTTTAAAAGCGCGATGCCGGAAGGCTATGTGTAA\n";

const ic = d => `<svg class="ic" viewBox="0 0 16 16" aria-hidden="true">${d}</svg>`;
const ICON = {
  file: ic('<path d="M4 1.5h5l3 3v10H4z M9 1.5v3h3" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/>'),
  arrow: ic('<path d="M3 8h9M8.5 4.5 12 8l-3.5 3.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>'),
  prof: ic('<path d="M3 13V8M6.3 13V4M9.7 13V9.5M13 13V6" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'),
  pi: ic('<path d="M2 4c4 0 4 8 6 8s2-8 6-8" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M2 8h12" stroke="currentColor" stroke-width=".8" stroke-dasharray="1.5 1.5"/>'),
  scan: ic('<path d="M2 4.5h12M2 8h12M2 11.5h12" stroke="currentColor" stroke-width="1" opacity=".45"/><path d="M9.5 2v12" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'),
  align: ic('<path d="M2 5h5M9 5h5M2 11h3M7 11h7" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><path d="M4 7v2M10.5 7v2M12.5 7v2" stroke="currentColor" stroke-width="1" opacity=".6"/>'),
  trim: ic('<circle cx="4" cy="4.5" r="2" fill="none" stroke="currentColor" stroke-width="1.3"/><circle cx="4" cy="11.5" r="2" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M5.6 5.6 14 12M5.6 10.4 14 4" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/>'),
  tf: ic('<path d="M3 5h9.5M10 2.5 12.5 5 10 7.5M13 11H3.5M6 8.5 3.5 11 6 13.5" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/>'),
  pin: ic('<rect x="2" y="2.5" width="5" height="4.5" rx="1" fill="none" stroke="currentColor" stroke-width="1.3"/><rect x="9" y="9" width="5" height="4.5" rx="1" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M7 4.7c3 0 4.5 1.2 4.5 4.3" fill="none" stroke="currentColor" stroke-width="1.2"/>'),
  map: ic('<circle cx="8" cy="8" r="5.6" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M8 2.4v1.8M13.6 8h-1.8M8 13.6v-1.8M2.4 8h1.8" stroke="currentColor" stroke-width="1.2" stroke-linecap="round"/>'),
  pcr: ic('<path d="M2.5 5h11M11 2.8 13.5 5 11 7.2" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/><path d="M13.5 11h-11M5 8.8 2.5 11 5 13.2" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/>'),
  mut: ic('<path d="M2.6 13.4l.5-2.2 7.6-7.6 1.7 1.7-7.6 7.6z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/><path d="M10.7 3.6 12.2 2.1l1.7 1.7-1.5 1.5" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/>'),
  pqc: ic('<path d="M2 11.5h12" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/><path d="M4 11.5V8.5M7 11.5V5.5M10 11.5V8.5M13 11.5V6.5" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/>'),
  codon: ic('<rect x="1.8" y="5.6" width="3.6" height="4.8" rx=".8" fill="none" stroke="currentColor" stroke-width="1.25"/><rect x="6.2" y="5.6" width="3.6" height="4.8" rx=".8" fill="none" stroke="currentColor" stroke-width="1.25"/><rect x="10.6" y="5.6" width="3.6" height="4.8" rx=".8" fill="none" stroke="currentColor" stroke-width="1.25"/>'),
  blast: ic('<circle cx="7" cy="7" r="4.4" fill="none" stroke="currentColor" stroke-width="1.35"/><path d="M10.3 10.3 14 14" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>'),
  sanger: ic('<path d="M2 12.4 4.4 6.6 6.4 10 8.8 3.6l2 5.4L12.6 6.4 14 8.8" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/>'),
};

/* ---------------------------------------------------------------- state */
const KEY = "localbench-v2";
function defaults() {
  return { v: 2, mode: "guided", view: "launcher", docs: {}, order: [], active: null, sel: null, caret: 0, anchor: null,
    density: "m", colors: "class", showTracks: true, jobs: [], params: {}, tool: "emboss.pepstats", inspTab: "sel",
    canvas: { open: false, ratio: 0.56, items: [], links: [], pan: { x: 30, y: 64 } }, pane: "wb", resultsAll: false };
}
/* Privacy rule (README "Gizlilik kuralı"): lasting storage holds view preferences and nothing else.
   Everything that carries somebody's data stays in memory for this visit only — the documents and their
   edit history (both hold `seq`), the tool parameters (`native.mutagenesis` takes DNA in `new_bases`),
   the job list and the canvas items (they name documents). An earlier build wrote the whole state here;
   those fields are dropped and the record is written back at once, so a sequence left by that build
   cannot survive this load. tests/test_app_storage.py enforces every line of this. */
const PREF_KEYS = ["v", "mode", "density", "colors", "showTracks", "tool", "inspTab", "pane", "resultsAll"];
const PREF_CANVAS = ["open", "ratio", "pan"];
function prefsOf(st) {
  const out = {};
  for (const k of PREF_KEYS) out[k] = st[k];
  out.canvas = {};
  for (const k of PREF_CANVAS) out.canvas[k] = st.canvas[k];
  return out;
}
const S = defaults();
(() => {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY)); } catch (e) { /* unreadable: defaults */ }
  if (!saved || typeof saved !== "object" || Array.isArray(saved)) return;
  let foreign = false;
  for (const [k, v] of Object.entries(saved)) {
    if (k === "canvas") {
      if (!v || typeof v !== "object") { foreign = true; continue; }
      for (const [ck, cv] of Object.entries(v)) {
        if (PREF_CANVAS.includes(ck)) S.canvas[ck] = cv; else foreign = true;
      }
    } else if (PREF_KEYS.includes(k)) S[k] = v;
    else foreign = true;                // a document, a parameter or a job from an older build
  }
  if (!S.canvas.pan || typeof S.canvas.pan !== "object") S.canvas.pan = defaults().canvas.pan;
  if (foreign) { try { localStorage.setItem(KEY, JSON.stringify(prefsOf(S))); } catch (e) { /* storage full */ } }
})();
let saveT = null, saveWarned = false;
function save() {
  clearTimeout(saveT);
  saveT = setTimeout(() => {
    try { localStorage.setItem(KEY, JSON.stringify(prefsOf(S))); }
    catch (e) { if (!saveWarned) { saveWarned = true; toast("Tarayıcı depolaması dolu: görünüm tercihleri kaydedilemedi."); } }
  }, 120);
}
let TOOLS = [], EXAMPLES = {}, JD = {}, TRACKS = {}, RTAB = {};
const F = { op: null };          // adaptive-focus operation (not persisted)
let HOVER = null, CTXMENU = null, LINKFROM = null, LINKMODE = false, REVEAL_UNTIL = 0, JOIN_AT = null, ALN_ANIM = null;
const doc = () => S.docs[S.active] || null;
const tool = id => TOOLS.find(t => t.id === id);
const P = id => (S.params[id] ||= {});
const isNarrow = () => innerWidth < 1100;

async function api(path, opts) {
  const r = await fetch(path, opts);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(trMsg(d.error || r.statusText));
  return d;
}
// Every state-changing call carries a JSON body and content type: the server refuses any other type, so a plain
// cross-site form (which can only send the three "simple" types) cannot start a job here.
const POST_JSON = { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" };
// Engine messages stay English (tests, exports); the interface shows them in Turkish. Unknown text passes through.
const MSG_TR = [
  [/^sequence '(.+)' contains invalid characters: (.+)$/, (m, n, c) => `'${n}' dizisinde geçersiz karakter var: ${c}`],
  [/^sequence '(.+)' is empty$/, (m, n) => `'${n}' dizisi boş.`],
  [/^empty sequence input$/, () => "Dizi girilmedi."],
  [/^input '(.+)' is required$/, (m, n) => `'${n}' girdisi gerekli.`],
  [/^too many sequences \(> (\d+)\)$/, (m, k) => `Çok fazla dizi var (en fazla ${k}).`],
  [/^input too large \(> (\d+) residues\)$/, (m, k) => `Girdi çok büyük (en fazla ${k} kalıntı).`],
  [/^sequence '(.+)' looks like DNA\/RNA but a protein is expected$/, (m, n) => `'${n}' DNA/RNA dizisine benziyor; bu araç protein bekliyor. Sonuç amino asit harfleri olarak hesaplandı.`],
  [/^sequence '(.+)' contains an internal stop '\*'; EMBOSS counts it as a residue$/, (m, n) => `'${n}' içinde dizinin sonunda olmayan bir stop (*) var; EMBOSS bunu bir kalıntı olarak sayar.`],
  [/^sequence '(.+)' contains (\d+) ambiguous residue\(s\) \(B\/Z\/J\/X\); values that depend on them are approximate$/, (m, n, k) => `'${n}' ${k} belirsiz kalıntı (B/Z/J/X) içeriyor; bunlara bağlı değerler yaklaşıktır.`],
  [/^hydropathy window \((\d+)\) is longer than sequence '(.+)' \((\d+) residues\).*$/, (m, w, n, l) => `Hidropati penceresi (${w}), '${n}' dizisinden (${l} kalıntı) uzun. Pencere dizi uzunluğunu aşamaz; daha küçük bir pencere seçin ya da daha uzun bir bölge seçin.`],
  [/^hydropathy tables cover only the 20 standard amino acids; sequence '(.+)' contains (.+)$/, (m, n, c) => `Hidropati tabloları yalnızca 20 standart amino asidi içerir; '${n}' dizisinde ${c} var. Bu kalıntıları çıkarın ya da onları içermeyen bir bölge seçin.`],
  [/^EMBOSS Error: (.+)$/, (m, e) => `EMBOSS hata verdi, sonuç eksik olduğu için kullanılmadı: ${e}`],
  [/^cannot align a nucleotide sequence with a protein sequence.*$/, () => "DNA dizisi protein dizisiyle hizalanamaz. Önce DNA'yı çevirin ya da aynı türden iki dizi kullanın."],
  [/^nucleotide alignment: EMBOSS uses the EDNAFULL matrix.*$/, () => "Nükleotit hizalaması: EMBOSS EDNAFULL matrisini kullanır (protein matrisi EBLOSUM62 uygulanmaz)."],
  [/^nucleotide alignment with the explicitly chosen matrix (\S+);.*$/, (m, x) => `Nükleotit hizalaması elle seçilen ${x} matrisiyle yapılıyor; bunun bir nükleotit matrisi olduğundan emin olun (DNA için EMBOSS varsayılanı EDNAFULL).`],
  [/^alignment too large for this machine.*$/, () => "Hizalama bu bilgisayar için çok büyük (bellek sınırı aşılıyor). Daha kısa diziler ya da bölgeler kullanın."],
  [/^([\d,]+) dynamic-programming cells$/, (m, k) => `Büyük iş: ${k} dinamik programlama hücresi; biraz sürebilir.`],
  [/^timeout after (\d+) s$/, (m, k) => `${k} saniyede tamamlanamadı (zaman aşımı).`],
  [/^unknown parameter\(s\): (.+)$/, (m, k) => `Bilinmeyen parametre: ${k}`],
  [/^Sanger trace: these are the instrument's raw base calls.*$/, () => "Sanger iz dosyası: burada görünen baz çağrıları cihazın yazdığı haliyle; kalite kırpması yapılmadı, beklenen diziyle karşılaştırılmadı. Kalite raporu, kırpılmış okuma ve farklar için Sanger panelini kullanın."],
  [/^ABIF \(\.ab1\) file could not be read: (.+)$/, (m, e) => `ABIF (.ab1) dosyası okunamadı: ${e}`],
];
function trMsg(s) {
  s = String(s ?? "");
  for (const [re, f] of MSG_TR) { const m = s.match(re); if (m) return f(...m); }
  return s;
}

/* ---------------------------------------------------------------- documents */
function addDoc({ name, desc = "", seq, type, source, parent = null, demo = false }) {
  const id = uid("d");
  S.docs[id] = { id, name: (name || "dizi").slice(0, 60), desc, seq, type: type || T.detectType(seq), source, parent, demo,
    ver: 1, maxVer: 1, history: [], created: new Date().toISOString(), trackJob: null };
  S.order.unshift(id); S.active = id; S.sel = null; S.caret = 0; S.anchor = null;
  return id;
}
function openFasta(text, source, demo = false) {
  const recs = T.parseFasta(text).filter(r => r.seq);
  if (!recs.length) throw new Error("Dizi bulunamadı. FASTA (>başlık + dizi) ya da düz dizi yapıştırın.");
  const ids = [];
  for (const r of recs) {
    const type = T.detectType(r.seq);
    const bad = T.invalidChars(r.seq, type);
    if (bad.length) throw new Error(`${r.name}: geçersiz karakter(ler) ${bad.join("")}`);
    ids.push(addDoc({ name: r.name, desc: r.description, seq: r.seq, type, source, demo }));
  }
  S.active = ids[0]; S.view = "workbench"; save();
  return ids;
}
function fastaOf(d, region) {
  const nm = d.name.replace(/[^\w.-]/g, "_").slice(0, 40) || "dizi";
  const [a, b] = region || [0, d.seq.length];
  return `>${nm}${region ? `_${a + 1}-${b}` : ""}\n${d.seq.slice(a, b)}\n`;
}
function setSeq(d, seq, note) {
  d.history.push({ ver: d.ver, seq: d.seq, note });
  d.maxVer += 1; d.ver = d.maxVer; d.seq = seq; save();
}
function undo() {
  const d = doc();
  if (!d || !d.history.length) return toast("Geri alınacak düzenleme yok.");
  const h = d.history.pop();
  d.seq = h.seq; d.ver = h.ver; S.sel = null; save();
  toast(`Geri alındı: ${h.note} (sürüm ${h.ver})`);
  renderWB();
}

/* ---------------------------------------------------------------- jobs (truthful lifecycle) */
async function submit(toolId, { region = null, partner = null } = {}) {
  const d = doc(), t = tool(toolId);
  const inputs = {};
  if (PAIR_TOOLS.includes(toolId)) {
    inputs.asequence = fastaOf(d, region);
    const pd = S.docs[partner.docId];
    inputs.bsequence = fastaOf(pd, partner.region);
  } else inputs.sequence = fastaOf(d, region);
  const job = await api("/api/jobs", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tool: t.id, params: P(t.id), inputs, mode: S.mode }) });
  const ref = { id: job.id, tool: t.id, docId: d.id, ver: d.ver, region, status: job.status, created: Date.now(),
    partner: partner ? { docId: partner.docId, ver: S.docs[partner.docId].ver, region: partner.region } : null };
  S.jobs.unshift(ref); JD[job.id] = job; save();
  poll();
  return ref;
}
let pollT = null;
function poll() {
  clearTimeout(pollT);
  const live = S.jobs.filter(j => j.status === "queued" || j.status === "running");
  document.body.dataset.busy = live.length ? "1" : "0";
  renderJobsInd();
  if (!live.length) return;
  pollT = setTimeout(async () => {
    for (const ref of live) {
      try {
        const j = await api("/api/jobs/" + ref.id);
        JD[ref.id] = j;
        if (j.status !== ref.status) { ref.status = j.status; save(); if (!["queued", "running"].includes(j.status)) onJobEnd(ref); }
      } catch (e) { ref.status = "failed"; JD[ref.id] = { status: "failed", error: e.message }; onJobEnd(ref); }
    }
    if (F.op && F.jobId) renderOpbar();
    renderResultsLive();
    poll();
  }, 350);
}
function onJobEnd(ref) {
  const j = JD[ref.id];
  if (ref.tool === "emboss.pepinfo" && j.status === "done") {
    const d = S.docs[ref.docId];
    if (d) { d.trackJob = { jobId: ref.id, ver: ref.ver, offset: ref.region ? ref.region[0] : 0 }; buildTracks(ref); save(); }
  }
  if (F.op && F.jobId === ref.id) {
    if (j.status === "done") {
      if (F.op === "scan") REVEAL_UNTIL = performance.now() + 900;
      if (F.op === "align") {
        ALN_ANIM = ref.id; F.phase = "inspect"; F.inspect = ref.id;
        $("#ed").classList.add("aln-mode"); camera(null);
        renderOpbar(); renderTfx(); renderResults(); renderInsp();
        return;
      }
      exitFocus();
    } else renderOpbar();
  } else if (j.status === "done") toast(`${TOOL_UI[ref.tool].short} tamamlandı.`);
  else if (j.status === "failed") toast(`${TOOL_UI[ref.tool].short} başarısız: ${trMsg(j.error) || "bilinmeyen hata"}`);
  if (S.view === "workbench") { renderResults(); renderInsp(); paintRows(); }
}
function buildTracks(ref) {
  const j = JD[ref.id]; if (!j || !j.results) return;
  const off = ref.region ? ref.region[0] : 0;
  const kdG = Object.values(j.graphs || {}).find(g => /Kyte/i.test(g.title));
  const sec = name => j.results.sections.find(s => s.title.toLowerCase().startsWith(name));
  const tr = { off, kd: {}, pos: {}, neg: {}, aro: {}, sections: j.results.sections.map(s => s.title), raw: {} };
  if (kdG) for (const [x, y] of kdG.points) tr.kd[off + x - 1] = y;
  for (const [key, nm] of [["pos", "positive"], ["neg", "negative"], ["aro", "aromatic"]]) {
    const s = sec(nm); if (s) for (const [p, , v] of s.values) if (v === 1) tr[key][off + p - 1] = 1;
  }
  for (const s of j.results.sections) { const m = {}; for (const [p, , v] of s.values) m[off + p - 1] = v; tr.raw[s.title] = m; }
  tr.window = (JD[ref.id].config?.params || {}).hwindow ?? JD[ref.id].params?.hwindow ?? "varsayılan";
  TRACKS[ref.id] = tr;
}
function tracksFor(d) {
  if (!d || !d.trackJob || d.trackJob.ver !== d.ver) return null;
  return TRACKS[d.trackJob.jobId] || null;
}

/* ---------------------------------------------------------------- rail */
function render() {
  renderRail();
  const sh = $("#shell");
  document.body.classList.toggle("cv-open", !!(S.canvas.open && S.view === "workbench"));
  if (S.view === "native" && typeof renderNative === "function") { sh.innerHTML = `<div class="view" id="native"></div>`; hideCtx(); renderNative(); return; }
  if (S.view === "protocol" && typeof renderProtocol === "function") { sh.innerHTML = `<div class="view" id="protocol"></div>`; hideCtx(); renderProtocol(); return; }
  if (S.view === "compare" && typeof renderCompare === "function") { sh.innerHTML = `<div class="view" id="compare"></div>`; hideCtx(); renderCompare(); return; }
  if (S.view === "map" && typeof renderPlasmid === "function") { sh.innerHTML = `<div class="view" id="plasmid"></div>`; hideCtx(); renderPlasmid(); return; }
  if (S.view === "cloning" && typeof renderCloning === "function") { sh.innerHTML = `<div class="view" id="cloning"></div>`; hideCtx(); renderCloning(); return; }
  if (S.view === "calc" && typeof renderLabCalc === "function") { sh.innerHTML = `<div class="view" id="labcalc"></div>`; hideCtx(); renderLabCalc(); return; }
  if (S.view === "inventory" && typeof renderInventory === "function") { sh.innerHTML = `<div class="view" id="inventory"></div>`; hideCtx(); renderInventory(); return; }
  if (S.view === "codon" && typeof renderCodon === "function") { sh.innerHTML = `<div class="view" id="codon"></div>`; hideCtx(); renderCodon(); return; }
  if (S.view === "primerqc" && typeof renderPrimerqc === "function") { sh.innerHTML = `<div class="view" id="primerqc"></div>`; hideCtx(); renderPrimerqc(); return; }
  if (S.view === "mutagenesis" && typeof renderMutagenesis === "function") { sh.innerHTML = `<div class="view" id="mutagenesis"></div>`; hideCtx(); renderMutagenesis(); return; }
  if (S.view === "sanger" && typeof renderSanger === "function") { sh.innerHTML = `<div class="view" id="sanger"></div>`; hideCtx(); renderSanger(); return; }
  if (S.view === "assembly" && typeof renderAssembly === "function") { sh.innerHTML = `<div class="view" id="assembly"></div>`; hideCtx(); renderAssembly(); return; }
  if (S.view === "msa" && typeof renderMsa === "function") { sh.innerHTML = `<div class="view" id="msa"></div>`; hideCtx(); renderMsa(); return; }
  if (S.view === "blast" && typeof renderBlast === "function") { sh.innerHTML = `<div class="view" id="blast"></div>`; hideCtx(); renderBlast(); return; }
  if (S.view === "accession" && typeof renderAccession === "function") { sh.innerHTML = `<div class="view" id="accession"></div>`; hideCtx(); renderAccession(); return; }
  if (S.view === "launcher" || !doc()) { S.view = "launcher"; sh.innerHTML = `<div class="view" id="launch">${launcher()}</div>`; bindLauncher(); hideCtx(); return; }
  sh.innerHTML = `<div class="split ${S.canvas.open ? "" : "no-canvas"} ${S.pane === "cv" ? "show-canvas" : ""}" id="split"
      style="--wb:${S.canvas.ratio}fr;--cv:${1 - S.canvas.ratio}fr">
    <div class="wb-pane" style="min-width:0;min-height:0"><div class="wb" id="wb"></div></div>
    <div class="divider" id="divider" role="separator" aria-orientation="vertical" aria-label="Tezgâh ve kanvas arasındaki ayırıcı" tabindex="0"></div>
    <div class="canvas-pane" id="cvpane"></div></div>`;
  renderWB(); renderCanvas(); bindDivider();
}
function renderRail() {
  const d = doc(), narrow = isNarrow(), cvOn = S.canvas.open && S.view === "workbench";
  const opts = S.order.filter(id => S.docs[id]).map(id => `<option value="${id}" ${id === S.active ? "selected" : ""}>${esc(S.docs[id].name)} · ${S.docs[id].type === "dna" ? "DNA" : "protein"}</option>`).join("");
  // wide screens: Kanvas is a show/hide toggle next to the bench (aria-pressed); narrow screens: a page of its own (aria-current)
  const cvBtn = narrow
    ? `<button data-nav="canvas" ${S.canvas.open && S.pane === "cv" && S.view === "workbench" ? 'aria-current="page"' : ""} ${d ? "" : "disabled"}>Kanvas</button>`
    : `<button data-nav="canvas" class="tg" aria-pressed="${cvOn}" title="${cvOn ? "Kanvası gizle" : "Kanvası göster"}" ${d ? "" : "disabled"}>Kanvas<span class="tg-st">${cvOn ? "açık" : "kapalı"}</span></button>`;
  const rail = $("#rail");
  rail.classList.remove("menu-open");
  rail.innerHTML = `
    <button class="brand" id="go-home" aria-label="LocalBench başlangıç"><svg viewBox="0 0 24 24" aria-hidden="true"><rect width="24" height="24" rx="6" fill="#233A40"/><path d="M7 5c0 5 10 9 10 14M17 5c0 5-10 9-10 14" stroke="#75A99F" stroke-width="2" fill="none" stroke-linecap="round"/><path d="M8.6 8.5h6.8M8.6 15.5h6.8" stroke="#8B9AC4" stroke-width="1.6" stroke-linecap="round"/></svg>
      <b>LocalBench</b><span>Herkes İçin Biyoinformatik</span></button>
    <div class="rail-menu" id="rail-menu">
    <!-- The rail carries places, never tools. A tool acts on the document that is open, so it belongs on the
         bench next to that document (see instruments()); a workspace that brings its own input is reached
         from the launcher. Keeping all three in one flat row is what made this bar eighteen items wide. -->
    <nav aria-label="Ana gezinme">
      <button data-nav="launcher" ${S.view === "launcher" ? 'aria-current="page"' : ""}>Başlangıç</button>
      <button data-nav="workbench" ${(S.view === "workbench" && (S.pane !== "cv" || !narrow)) || TOOL_VIEWS.has(S.view) ? 'aria-current="page"' : ""} ${d ? "" : "disabled"}>Tezgâh</button>
      ${cvBtn}
      ${typeof renderInventory === "function" ? `<button data-nav="inventory" ${S.view === "inventory" ? 'aria-current="page"' : ""}>Envanter</button>` : ""}
    </nav>
    ${opts ? `<select class="doc-switch hide-s" id="doc-switch" aria-label="Etkin belge">${opts}</select>` : ""}
    <span class="grow"></span>
    <span class="jobs-ind" id="jobs-ind" role="status"><i></i><span></span></span>
    <button class="btn ghost sm hide-s" id="open-pal" title="Komut arama (Ctrl+K)">Komutlar <kbd>Ctrl K</kbd></button>
    <div class="seg" role="group" aria-label="Arayüz modu">
      <button data-mode="guided" aria-pressed="${S.mode === "guided"}">Rehberli</button><button data-mode="expert" aria-pressed="${S.mode === "expert"}">Uzman</button></div>
    </div>
    ${S.view === "workbench" && doc() ? `<button class="btn ghost sm insp-toggle" id="insp-toggle" aria-label="Denetçiyi aç/kapat" aria-expanded="${!!$("#insp")?.classList.contains("open")}">Denetçi</button>` : ""}
    <button class="btn ghost sm rail-more" id="rail-more" aria-expanded="false" aria-controls="rail-menu" aria-label="Menü: gezinme, mod, komutlar"><span class="burger" aria-hidden="true"></span>Menü</button>`;
  $("#go-home").onclick = () => { S.view = "launcher"; save(); exitFocus(true); render(); };
  $$("[data-nav]").forEach(b => b.onclick = () => nav(b.dataset.nav));
  $$("[data-mode]").forEach(b => b.onclick = () => { S.mode = b.dataset.mode; save(); render(); toast(S.mode === "expert" ? "Uzman modu: aynı motor, daha yoğun görünüm." : "Rehberli mod: aynı motor, açıklamalı görünüm."); });
  $("#doc-switch") && ($("#doc-switch").onchange = e => { exitFocus(true); S.active = e.target.value; S.sel = null; S.view = "workbench"; save(); render(); });
  $("#open-pal").onclick = () => { rail.classList.remove("menu-open"); openPalette(); };
  $("#insp-toggle") && ($("#insp-toggle").onclick = e => { const open = $("#insp")?.classList.toggle("open"); e.currentTarget.setAttribute("aria-expanded", !!open); });
  $("#rail-more").onclick = () => { const o = rail.classList.toggle("menu-open"); $("#rail-more").setAttribute("aria-expanded", o); if (o) $("#rail-menu button")?.focus(); };
  renderJobsInd();
}
document.addEventListener("click", e => {          // narrow-screen menu closes on any click outside the rail
  const r = $("#rail"); if (r && r.classList.contains("menu-open") && !r.contains(e.target)) { r.classList.remove("menu-open"); $("#rail-more")?.setAttribute("aria-expanded", "false"); }
});
document.addEventListener("keydown", e => {
  const r = $("#rail"); if (e.key === "Escape" && r?.classList.contains("menu-open")) { r.classList.remove("menu-open"); $("#rail-more")?.focus(); }
});
/* keep the reading position when the bench re-lays out (canvas shown/hidden changes the line width):
   the selection start, or else the first visible residue, stays at the same height on screen */
function keepSeqAnchor(fn) {
  const sv = $("#sv"), wm = $("#wbmain"), d = doc();
  if (!sv || !d || S.view !== "workbench") return fn();
  const k = S.sel ? S.sel[0] : Math.floor(sv.scrollTop / L.rowH) * L.per;
  const off = Math.floor(k / L.per) * L.rowH - sv.scrollTop, page = wm ? wm.scrollTop : 0;
  fn();
  const sv2 = $("#sv"), wm2 = $("#wbmain"); if (!sv2) return;
  if (wm2) wm2.scrollTop = page;
  sv2.scrollTop = Math.max(0, Math.floor(k / L.per) * L.rowH - off);
  paintRows(); positionCtx();
}
function nav(where) {
  if (where === "launcher") { exitFocus(true); S.view = "launcher"; }
  else if (where === "workbench") { S.view = "workbench"; S.pane = "wb"; }
  else if (where === "native") { exitFocus(true); S.view = "native"; }
  else if (where === "protocol") { exitFocus(true); S.view = "protocol"; }
  else if (where === "compare") { exitFocus(true); S.view = "compare"; }
  else if (where === "map") { exitFocus(true); S.view = "map"; }
  else if (where === "cloning") { exitFocus(true); S.view = "cloning"; }
  else if (where === "calc") { exitFocus(true); S.view = "calc"; }
  else if (where === "inventory") { exitFocus(true); S.view = "inventory"; }
  else if (where === "codon") { exitFocus(true); S.view = "codon"; }
  else if (where === "primerqc") { exitFocus(true); S.view = "primerqc"; }
  else if (where === "mutagenesis") { exitFocus(true); S.view = "mutagenesis"; }
  else if (where === "sanger") { exitFocus(true); S.view = "sanger"; }
  else if (where === "assembly") { exitFocus(true); S.view = "assembly"; }
  else if (where === "msa") { exitFocus(true); S.view = "msa"; }
  else if (where === "blast") { exitFocus(true); S.view = "blast"; }
  else if (where === "accession") { exitFocus(true); S.view = "accession"; }
  else if (where === "canvas") {
    const from = S.view;
    S.view = "workbench";
    if (isNarrow()) { S.canvas.open = true; S.pane = S.pane === "cv" && from === "workbench" ? "wb" : "cv"; }
    else if (from !== "workbench") S.canvas.open = true;           // coming from another page: show it, never hide it
    else {
      S.canvas.open = !S.canvas.open;
      $$(".toast").forEach(t => t.remove());                   // an earlier "canvas opened" message must not outlive this
      if (!S.canvas.open) toast(`Kanvas gizlendi · ${S.canvas.items.length} nesne korunuyor.`);
    }
    save(); return keepSeqAnchor(render);
  }
  save(); render();
}function renderJobsInd() {
  const n = S.jobs.filter(j => j.status === "queued" || j.status === "running").length;
  const el = $("#jobs-ind"); if (!el) return;
  el.classList.toggle("on", n > 0); el.querySelector("span").textContent = `${n} iş çalışıyor`;
}

/* ---------------------------------------------------------------- hero entrance */
const LOGO = `<svg viewBox="0 0 24 24" aria-hidden="true"><rect width="24" height="24" rx="6" fill="#233A40"/><path d="M7 5c0 5 10 9 10 14M17 5c0 5-10 9-10 14" stroke="#75A99F" stroke-width="2" fill="none" stroke-linecap="round"/><path d="M8.6 8.5h6.8M8.6 15.5h6.8" stroke="#8B9AC4" stroke-width="1.6" stroke-linecap="round"/></svg>`;
let PLACE = false;
function launcher() {
  const docs = S.order.filter(id => S.docs[id]);
  // starters come from examples/manifest.json (kind + measured counts included): adding an example is a
  // file plus one manifest record, with nothing to change here
  const ex = Object.entries(EXAMPLES).filter(([, e]) => e.starter).map(([k, e]) => [k, e.label, exSub(e)]);
  return `<div class="hero" id="hero">
    <div class="hero-in">
      <div class="hero-mark">${LOGO}<span>LocalBench</span></div>
      <h1>Bugün neyi keşfetmek istersin?</h1>
      <p class="hero-sub"><b>Herkes İçin Biyoinformatik.</b> Bir protein ya da DNA dizisi bırak — dizin tezgâhın ortasına yerleşir, araçlar doğrudan onun üzerinde çalışır.</p>
      <div class="composer" id="composer">
        <label class="sr" for="paste">Dizi ya da FASTA metni</label>
        <textarea id="paste" rows="3" spellcheck="false" placeholder="Bir dizi yapıştır ya da bir dosyayı buraya sürükle…&#10;>ornek_protein&#10;MQIFVKTLTGKTITLEVEPSDTIENVKAKIQ…"></textarea>
        <div class="drop-hint" aria-hidden="true"><span>Dosyayı bırak</span></div>
        <div class="comp-bar">
          <label class="btn ghost sm comp-file" title="Dosya seç">${ICON.file}<span>Dosya</span><input type="file" id="file" accept=".fa,.fasta,.faa,.fna,.txt,.gb,.gbk,.genbank,.dna,.pdb,.cif,.mmcif,.json" multiple hidden></label>
          <span class="fmt">FASTA · GenBank · SnapGene · PDB/mmCIF <span class="muted">önizlemeli</span> · düz dizi</span>
          <span class="sp"></span>
          <span class="det" id="paste-val" aria-live="polite"></span>
          <button class="go" id="open-paste" disabled aria-label="Tezgâhta aç" title="Tezgâhta aç (Ctrl+Enter)">${ICON.arrow}</button>
        </div>
      </div>
      <div class="starters"><span class="muted">ya da bir örnekle başla</span>
        ${ex.map(([k, l, s]) => `<button class="pill" data-ex="${k}">${esc(l)} <span>${esc(s)}</span></button>`).join("")}
        <button class="pill demo" data-ex="demo_dna" title="Yapay dizi — arayüzü denemek için, biyolojik veri değil">Demo DNA <span>DEMO · yapay</span></button></div>
      ${typeof openNative === "function" ? `<div class="starters"><span class="muted">yapı ve hizalama araçları</span>
        <button class="pill" data-native="native.superpose">Yapı süperpozisyonu <span>iki PDB/mmCIF · RMSD</span></button>
        <button class="pill" data-native="native.conservation">Protein korunumu <span>hizalı FASTA · AMAS</span></button></div>` : ""}
      ${(() => {
        /* Workspaces, not instruments: each one takes the input it is given on its own screen rather than
           acting on the document that happens to be open, so none of them belongs on the bench. Written out
           one by one, in the file's own idiom, so the markup stays greppable. */
        const ws = [
          typeof renderCloning === "function" ? `<button class="pill" data-nav="cloning">Kes-yapıştır klonlama <span>vektör + insert · enzim seçimi</span></button>` : "",
          typeof renderCompare === "function" ? `<button class="pill" data-nav="compare">Karşılaştır <span>iki sonucu yan yana koy</span></button>` : "",
          typeof renderAccession === "function" ? `<button class="pill" data-nav="accession">Accession denetimi <span>kayıt kimliklerini doğrula</span></button>` : "",
          typeof renderLabCalc === "function" ? `<button class="pill" data-nav="calc">Laboratuvar hesapları <span>molarite · seyreltme · karışım</span></button>` : "",
        ].join("");
        return ws ? `<div class="starters"><span class="muted">kendi girdisiyle çalışan alanlar</span>${ws}</div>` : "";
      })()}
      ${typeof openProtocol === "function" ? `<div class="starters"><span class="muted">adım adım protokol</span>
        <button class="pill" data-protocol="pack">Uygulamayı sına <span>kayıtlı değerlerle karşılaştırmalı koşu</span></button>
        <button class="pill" data-protocol="text">Aynı adımları kendi dizimde koştur <span>aynı motor · karşılaştırma yok</span></button></div>` : ""}
      ${docs.length ? `<div class="recent"><span class="label">Son çalışmalar</span>${docs.slice(0, S.showAllRecent ? 50 : 4).map(id => { const d = S.docs[id];
        return `<button class="rec" data-open="${id}"><b>${esc(d.name)}</b><span>${d.type === "dna" ? "DNA" : "protein"} · ${d.seq.length} · v${d.ver}${d.demo ? " · DEMO" : ""}</span></button>`; }).join("")}
        ${docs.length > 4 && !S.showAllRecent ? `<button class="rec more" id="rec-more">+${docs.length - 4}</button>` : ""}</div>` : ""}
    </div>
    <footer class="hero-foot"><span>Yerel çalışır · veriler bu bilgisayardan çıkmaz</span><span>EMBOSS 6.6.0 · 5 doğrulanmış araç · 2 yerel araç (PyMOL / Jalview ile doğrulandı)</span><a href="/classic">Klasik arayüz</a></footer>
  </div>`;
}
function readRecs(text) {
  const recs = T.parseFasta(text).filter(r => r.seq);
  return recs.map(r => { const t = T.detectType(r.seq); return { ...r, t, bad: T.invalidChars(r.seq, t) }; });
}
function bindLauncher() {
  const ta = $("#paste"), go = $("#open-paste"), comp = $("#composer"), hero = $("#hero");
  const grow = () => { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, innerHeight * 0.4) + "px"; };
  const check = () => {
    const recs = readRecs(ta.value), bad = recs.find(r => r.bad.length);
    const el = $("#paste-val");
    if (!recs.length) { el.textContent = ""; el.className = "det"; go.disabled = true; return; }
    if (bad) { el.textContent = `${bad.name}: geçersiz karakter ${bad.bad.join("")}`; el.className = "det err"; go.disabled = true; return; }
    el.className = "det ok";
    el.textContent = recs.length === 1 ? `${recs[0].t === "dna" ? "DNA" : "Protein"} · ${recs[0].seq.length} ${recs[0].t === "dna" ? "nt" : "aa"}` : `${recs.length} dizi`;
    go.disabled = false;
  };
  ta.oninput = () => { grow(); check(); };
  ta.onkeydown = e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && !go.disabled) { e.preventDefault(); go.click(); } };
  go.onclick = () => enterBench(() => openFasta(ta.value, "yapıştırıldı"));
  const readFiles = files => {
    const fs = [...files]; if (!fs.length) return;
    // 2026-12-06: every file goes through the server-side read-only preview (labkit.js) before it is opened
    if (typeof previewFiles === "function") return previewFiles(fs);
    Promise.all(fs.map(f => f.text().then(t => ({ f, t })))).then(all => enterBench(() => {
      for (const { f, t } of all) openFasta(t, "dosya: " + f.name);
    })).catch(e => toast("Dosya okunamadı: " + e.message));
  };
  $("#file").onchange = e => readFiles(e.target.files);
  $$("[data-native]").forEach(b => b.onclick = () => openNative(b.dataset.native));
  $$("[data-protocol]").forEach(b => b.onclick = () => { prUseSource(b.dataset.protocol); openProtocol(); });
  let depth = 0;
  hero.ondragenter = e => { e.preventDefault(); depth++; comp.classList.add("drag"); };
  hero.ondragover = e => e.preventDefault();
  hero.ondragleave = () => { if (--depth <= 0) { depth = 0; comp.classList.remove("drag"); } };
  hero.ondrop = e => { e.preventDefault(); depth = 0; comp.classList.remove("drag"); readFiles(e.dataTransfer.files); };
  $$("[data-ex]").forEach(b => b.onclick = () => enterBench(() => openExample(b.dataset.ex)));
  $$("[data-open]").forEach(b => b.onclick = () => enterBench(() => { S.active = b.dataset.open; S.view = "workbench"; S.sel = null; save(); }));
  $("#rec-more") && ($("#rec-more").onclick = () => { S.showAllRecent = true; render(); });
  if (!("ontouchstart" in window)) ta.focus({ preventScroll: true });
}
function enterBench(fn) {
  // hero recedes, then the sequence is "placed" on the bench (transform/opacity only)
  try { fn(); } catch (e) { toast(e.message); return; }
  const hero = $("#hero");
  PLACE = !reduced();
  if (hero && !reduced()) { hero.classList.add("leaving"); setTimeout(render, 170); } else render();
}
// sub-label of an example pill: kind + the counts the server measured in the file (never typed here)
function exSub(e) {
  const st = Object.values(e.stats || {})[0] || {}, kind = e.kind === "dna" ? "DNA" : "protein";
  if (st.records > 1) return `${kind} · ${st.records} dizi`;
  return st.residues ? `${kind} · ${st.residues} ${e.kind === "dna" ? "nt" : "aa"}` : kind;
}
function openExample(k) {
  if (k === "demo_dna") return openFasta(DEMO_DNA, "DEMO (yapay)", true);
  const e = EXAMPLES[k];
  if (!e) throw new Error("Örnek bulunamadı: " + k);
  const text = e.inputs.sequence || e.inputs.asequence || Object.values(e.inputs)[0];
  return openFasta(text, "örnek: " + e.label, !!e.synthetic);
}

/* ---------------------------------------------------------------- workbench */
function renderWB() {
  const d = doc(); if (!d) return render();
  const wb = $("#wb"); if (!wb) return;
  const keepOpen = $("#insp")?.classList.contains("open");
  wb.className = "wb" + (F.op ? " is-focus" : "");
  wb.innerHTML = `<div class="wb-main" id="wbmain">
      <div class="doc-head dimmable" id="dochead"></div>
      <div class="stage" id="stage"><div class="editor ${edClasses()}" id="ed">
        <div class="well"></div>
        <div class="ed-bar" id="edbar"></div>
        <div class="seqview" id="sv" tabindex="0" role="application" aria-roledescription="dizi düzenleyici"
             aria-label="${esc(d.name)} dizisi. Ok tuşlarıyla gezin, Shift ile seçin, Enter ile eylemler."><div class="seq-spacer" id="sp"><div class="seq-rows" id="rows"></div></div></div>
        <div class="scanline" id="scanline"></div>
        <div id="tfx" style="position:relative"></div>
        <div class="opbar" id="opbar" role="region" aria-label="Etkin işlem"></div>
      </div></div>
      <div class="results dimmable" id="results"></div>
    </div>
    <aside class="insp dimmable ${keepOpen ? "open" : ""}" id="insp" aria-label="Denetçi"></aside>`;
  renderHead(); renderEdBar(); renderOpbar(); renderResults(); renderInsp();
  bindEditor(); layoutEditor(); paintRows(); positionCtx();
  if (PLACE) { PLACE = false; const ed = $("#ed"); ed.classList.add("placing"); setTimeout(() => ed.classList.remove("placing"), 700); }
}
function edClasses() {
  const d = doc();
  return [F.op ? "focus" : "", S.colors === "class" ? (d.type === "dna" ? "colors-dna" : "colors-class") : "",
    F.op === "slice" ? "slicing" + (F.keep ? " keep" : "") : ""].filter(Boolean).join(" ");
}
function renderHead() {
  const d = doc(), el = $("#dochead"); if (!el) return;
  el.innerHTML = `<div><div class="label">${d.type === "dna" ? "DNA" : "Protein"} dizisi ${d.demo ? '· <span class="chip st-preview plain">DEMO — yapay veri</span>' : ""}</div>
      <h1>${esc(d.name)} <span class="muted" style="font-weight:400;font-size:13px">${esc(d.desc)}</span></h1>
      <div class="meta"><span class="mono">${d.seq.length} ${d.type === "dna" ? "nt" : "aa"}</span><span>sürüm ${d.ver}${d.history.length ? ` · ${d.history.length} düzenleme` : ""}</span><span>${esc(d.source || "")}</span>${d.parent ? `<span>türetildi: ${esc(d.parent)}</span>` : ""}</div></div>
    <div class="actions">
      ${d.history.length ? `<button class="btn sm" id="undo" title="Ctrl+Z">Geri al</button>` : ""}
      <button class="btn sm" id="pin-doc">Kanvasa sabitle</button>
      <button class="btn sm" id="dl-fasta">FASTA indir</button></div>`;
  $("#undo") && ($("#undo").onclick = undo);
  $("#pin-doc").onclick = e => pinSeq(null, e.currentTarget);
  $("#dl-fasta").onclick = () => download(`${d.name}_v${d.ver}.fasta`, fastaOf(d, null), "text/plain");
}
/* Views a bench tool opens. They are not places of their own: you are still working on the document that is
   open, with one instrument in focus, so the rail keeps "Tezgâh" marked while you are in one and clicking it
   brings the sequence back. Kept beside instruments() because the two must name the same views;
   tests/test_bench_layout.py fails if they drift apart. */
const TOOL_VIEWS = new Set(["map", "assembly", "mutagenesis", "primerqc", "codon", "sanger", "msa", "blast"]);

/* The bench carries every tool that acts on the document that is open, and only those: a tool whose `off`
   is set never reaches the toolbar (see renderEdBar), so a protein document shows no plasmid map and a DNA
   document shows no pepstats. Tools that bring their own input instead — restriction-ligation cloning, the
   structure/conservation pair, the accession audit, the lab calculators — are not instruments; they are
   workspaces and live on the launcher. `has()` keeps a tool out of the toolbar when its panel was not
   loaded, which is how the app already guards every optional view. */
function instruments(d) {
  const prot = d.type === "protein", dna = d.type === "dna";
  const noProt = "Protein aracı — DNA için desteklenmiyor", noDna = "DNA aracı — protein için desteklenmiyor";
  // A panel that was not loaded is not a tool: say so instead of offering a button that does nothing.
  const panel = (fn, why) => (typeof window[fn] === "function" ? null : why);
  return [
    { id: "prof", icon: ICON.prof, label: "Profil", k: "", off: prot ? null : noProt, tip: "Fizikokimyasal profil (pepstats)", run: () => runAnalysis("emboss.pepstats", S.sel) },
    { id: "pi", icon: ICON.pi, label: "pI", k: "", off: prot ? null : noProt, tip: "İzoelektrik nokta (iep)", run: () => runAnalysis("emboss.iep", S.sel) },
    { id: "scan", icon: ICON.scan, label: "Tara", k: "S", off: prot ? null : noProt, tip: "Hidropati ve kalıntı sınıfları (pepinfo)", run: () => startOp("scan", !S.sel) },
    { id: "map", icon: ICON.map, label: "Harita", k: "", off: panel("renderPlasmid", "Harita paneli yüklenmedi") || (dna ? null : noDna), tip: "Plazmit haritası, restriksiyon bölgeleri ve sanal jel", run: () => nav("map") },
    { id: "pcr", icon: ICON.pcr, label: "PCR / Kurgu", k: "", off: panel("renderAssembly", "Kurgu paneli yüklenmedi") || (dna ? null : noDna), tip: "In-siliko PCR, Gibson ve Golden Gate", run: () => nav("assembly") },
    { id: "mut", icon: ICON.mut, label: "Mutagenez", k: "", off: panel("renderMutagenesis", "Mutagenez paneli yüklenmedi") || (dna ? null : noDna), tip: "Bölgeye yönelik mutagenez ve primer tasarımı", run: () => nav("mutagenesis") },
    { id: "pqc", icon: ICON.pqc, label: "Primer QC", k: "", off: panel("renderPrimerqc", "Primer QC paneli yüklenmedi") || (dna ? null : noDna), tip: "Saç tokası, dimer ve Tm denetimi", run: () => nav("primerqc") },
    { id: "codon", icon: ICON.codon, label: "Kodon", k: "", off: panel("renderCodon", "Kodon paneli yüklenmedi") || (dna ? null : noDna), tip: "Konağa göre kodon optimizasyonu", run: () => nav("codon") },
    { id: "sanger", icon: ICON.sanger, label: "Sanger", k: "", off: panel("renderSanger", "Sanger paneli yüklenmedi") || (dna ? null : noDna), tip: ".ab1 izini oku ve bu diziyle karşılaştır", run: () => nav("sanger") },
    { id: "align", icon: ICON.align, label: "İkili hizala", k: "A", tip: "Başka bir diziyle hizala (needle / water)", run: () => startOp("align", !S.sel) },
    { id: "msa", icon: ICON.align, label: "Çoklu hizala", k: "", off: panel("renderMsa", "Hizalama paneli yüklenmedi"), tip: "Çoklu dizi hizalaması ve korunum", run: () => nav("msa") },
    { id: "blast", icon: ICON.blast, label: "BLAST", k: "", off: panel("renderBlast", "BLAST paneli yüklenmedi"), tip: "Yerel BLAST araması", run: () => nav("blast") },
    { id: "tf", icon: ICON.tf, label: "Dönüştür", k: "X", off: prot ? "Ters tamamlayıcı / çeviri yalnızca DNA içindir" : null, tip: "Ters tamamlayıcı / çeviri", run: () => startOp("transform", !S.sel) },
    { id: "trim", icon: ICON.trim, label: "Kırp", k: "T", tip: "Uçlardan ya da seçimden kırp — canlı önizleme", run: () => startOp("slice") },
    { id: "pin", icon: ICON.pin, label: "Kanvas", k: "P", tip: "Hedefi Araştırma Kanvası'na ekle", run: () => pinSeq(S.sel) },
  ];
}
function renderEdBar() {
  const d = doc(), el = $("#edbar"); if (!el) return;
  const X = S.mode === "expert";
  const trOk = !!tracksFor(d);
  const ins = instruments(d).filter(i => !i.off);   // the bench shows what applies now, in both modes
  el.innerHTML = `
    <div class="instr" role="toolbar" aria-label="Araçlar">${ins.map(i => `<button class="ins" data-ins="${i.id}" ${i.off ? `aria-disabled="true"` : ""} title="${esc(i.off ? "Desteklenmiyor: " + i.off : i.tip + (i.k ? ` (${i.k})` : ""))}">${i.icon}<span>${esc(i.label)}</span>${X && i.k ? `<kbd>${i.k}</kbd>` : ""}</button>`).join("")}</div>
    <span class="target" id="target"></span>
    <span class="sp"></span>
    <div class="viewctl">
      <div class="seg" role="group" aria-label="Yoğunluk">${[["s", "S"], ["m", "M"], ["l", "L"]].map(([k, l]) => `<button data-den="${k}" aria-pressed="${S.density === k}" title="Yakınlık ${l}">${l}</button>`).join("")}</div>
      <div class="seg" role="group" aria-label="Renk">${[["none", "Düz"], ["class", d.type === "dna" ? "Baz" : "Sınıf"]].map(([k, l]) => `<button data-col="${k}" aria-pressed="${S.colors === k}" title="${k === "none" ? "Renk yok" : "Görsel gruplama rengi"}">${l}</button>`).join("")}</div>
      ${trOk ? `<button class="btn sm ghost" id="tog-tr" aria-pressed="${S.showTracks}">${S.showTracks ? "İzler ✓" : "İzler"}</button>` : ""}
    </div>
    <span class="readout" id="readout" aria-live="polite"></span>`;
  $$("[data-den]", el).forEach(b => b.onclick = () => { S.density = b.dataset.den; save(); renderEdBar(); layoutEditor(); paintRows(); positionCtx(); });
  $$("[data-col]", el).forEach(b => b.onclick = () => { S.colors = b.dataset.col; save(); $("#ed").className = "editor " + edClasses(); renderEdBar(); renderInsp(); });
  $$("[data-ins]", el).forEach(b => b.onclick = () => { const i = instruments(d).find(x => x.id === b.dataset.ins); if (i.off) return toast("Desteklenmiyor: " + i.off); i.run(); });
  $("#tog-tr") && ($("#tog-tr").onclick = () => { S.showTracks = !S.showTracks; save(); renderEdBar(); layoutEditor(); paintRows(); });
  updateReadout();
}
function updateReadout() {
  const el = $("#readout"), d = doc(); if (!el || !d) return;
  const tg = $("#target");
  if (tg) tg.innerHTML = F.op === "slice" ? "" : S.sel ? `<i></i>hedef: seçim ${S.sel[0] + 1}–${S.sel[1]}` : `<i class="all"></i>hedef: tüm dizi`;
  const s = S.sel;
  el.textContent = s ? `seçim ${s[0] + 1}–${s[1]} · ${s[1] - s[0]} ${d.type === "dna" ? "nt" : "aa"}` : HOVER !== null ? `konum ${HOVER + 1} · ${d.seq[HOVER] || ""}` : `${d.seq.length} ${d.type === "dna" ? "nt" : "aa"}`;
}

/* ---------------------------------------------------------------- editor: layout + virtualised rows */
const L = { cw: 9, fs: 14, lh: 24, gap: 6, per: 60, rowH: 30, rows: 0, nT: 0, first: -1 };
const cwCache = {};
function charW(fs) {
  if (cwCache[fs]) return cwCache[fs];
  const c = document.createElement("canvas").getContext("2d");
  c.font = `${fs}px ${getComputedStyle(document.body).getPropertyValue("--mono")}`;
  return (cwCache[fs] = Math.ceil(c.measureText("MMMMMMMMMM").width / 10 * 100) / 100 + 1.6);
}
function layoutEditor() {
  const sv = $("#sv"), d = doc(); if (!sv || !d) return;
  L.fs = { s: 13, m: 16, l: 20 }[S.density] || 16;
  L.cw = charW(L.fs); L.lh = Math.round(L.fs * 1.7); L.gap = Math.round(L.cw * 0.75);
  const gutter = innerWidth <= 700 ? 46 + 12 : 68 + 24;
  const avail = sv.clientWidth - gutter - 6;
  L.per = Math.max(10, Math.floor(avail / (10 * L.cw + L.gap)) * 10);
  L.nT = S.showTracks && tracksFor(d) ? 3 : 0;
  L.rowH = L.lh + (L.nT ? L.nT * 7 + 2 : 0) + 8;
  L.rows = Math.ceil(d.seq.length / L.per) || 1;
  const ed = $("#ed");
  ed.style.setProperty("--fs", L.fs + "px"); ed.style.setProperty("--lh", L.lh + "px");
  ed.style.setProperty("--cw", L.cw + "px"); ed.style.setProperty("--gap", L.gap + "px");
  $("#sp").style.height = L.rows * L.rowH + "px";
  L.first = -1;
}
function xOf(k) { return k * L.cw + Math.floor(k / 10) * L.gap; }
function kdColor(v) {
  if (v === undefined) return "transparent";
  const t = clamp(v / 3, -1, 1);   // saturates at |3| (windowed averages rarely exceed it); legend says so
  const mix = (a, b, f) => a.map((x, i) => Math.round(x + (b[i] - x) * f));
  const c = t < 0 ? mix([214, 218, 212], [43, 98, 196], -t) : mix([214, 218, 212], [176, 86, 30], t);
  return `rgb(${c})`;
}
function trackBg(start, n, colorAt) {
  const stops = [];
  for (let k = 0; k < n; k++) {
    const x0 = xOf(k), x1 = x0 + L.cw, c = colorAt(start + k);
    stops.push(`${c} ${x0}px ${x1}px`);
    if (k < n - 1) stops.push(`transparent ${x1}px ${xOf(k + 1)}px`);
  }
  return `linear-gradient(90deg,${stops.join(",")})`;
}
function paintRows(force = true) {
  const sv = $("#sv"), d = doc(); if (!sv || !d) return;
  const first = Math.max(0, Math.floor(sv.scrollTop / L.rowH) - 3);
  const last = Math.min(L.rows, Math.ceil((sv.scrollTop + sv.clientHeight) / L.rowH) + 3);
  if (!force && first === L.first) return;
  L.first = first;
  const seq = d.seq, s = S.sel, tr = L.nT ? tracksFor(d) : null, isDna = d.type === "dna";
  const rv = performance.now() < REVEAL_UNTIL && !reduced();
  const rm = F.op === "slice" ? trimRanges() : null, inRm = i => rm && rm.some(r => i >= r[0] && i < r[1]);
  const focusReg = (F.op === "scan" || F.op === "align" || F.op === "transform") && F.region ? F.region : null;
  let h = "";
  for (let r = first; r < last; r++) {
    const a = r * L.per, b = Math.min(seq.length, a + L.per);
    let res = "";
    for (let i = a; i < b; i++) {
      const ch = seq[i];
      let cls = (i - a) % 10 === 0 && i > a ? "g" : "";
      if (s && i >= s[0] && i < s[1]) cls += " s";
      if (rm) { if (inRm(i)) { cls += " rm"; if (i > 0 && !inRm(i - 1)) cls += " cut-l"; if (i < seq.length - 1 && !inRm(i + 1)) cls += " cut-r"; } }
      else if (focusReg && (i < focusReg[0] || i >= focusReg[1])) cls += " dimx";
      if (i === S.caret && !s) cls += " caret";
      if (i === HOVER) cls += " hv";
      if (JOIN_AT === i) cls += " join";
      res += `<i data-i="${i}" data-c="${isDna ? ch : (CLS[ch] || "o")}"${cls ? ` class="${cls.trim()}"` : ""}>${ch}</i>`;
    }
    let tracks = "";
    if (tr) {
      const w = xOf(b - a - 1) + L.cw, st = rv ? ` rv" style="animation-delay:${Math.min(r - first, 12) * 22}ms;` : `" style="`;
      tracks = `<div class="trk${st}width:${w}px;background:${trackBg(a, b - a, i => kdColor(tr.kd[i]))}" title="Kyte-Doolittle hidropati"></div>` +
        `<div class="trk${st}width:${w}px;background:${trackBg(a, b - a, i => tr.pos[i] ? "var(--d-pos)" : tr.neg[i] ? "var(--d-neg)" : "transparent")}" title="Yüklü kalıntılar (+ mavi, − kırmızı)"></div>` +
        `<div class="trk${st}width:${w}px;background:${trackBg(a, b - a, i => tr.aro[i] ? "var(--d-aro)" : "transparent")}" title="Aromatik kalıntılar"></div>`;
    }
    h += `<div class="srow" style="height:${L.rowH}px"><div class="pos">${a + 1}</div><div class="body"><div class="res">${res}</div>${tracks}</div></div>`;
  }
  const rows = $("#rows");
  rows.innerHTML = h;
  rows.style.transform = `translateY(${first * L.rowH}px)`;
}
function repaintSelection() {
  const s = S.sel;
  for (const el of $$("#rows i")) {
    const i = +el.dataset.i;
    el.classList.toggle("s", !!s && i >= s[0] && i < s[1]);
    el.classList.toggle("caret", !s && i === S.caret);
  }
  updateReadout();
}
/* camera: scale the row layer around a residue range (2D transform only, text stays upright) */
let camRaf = 0;
function camera(range) {
  cancelAnimationFrame(camRaf);
  camRaf = requestAnimationFrame(() => {
    const sp = $("#sp"), sv = $("#sv"); if (!sp || !sv) return;
    if (!range || reduced() || innerWidth <= 700) { sp.style.transform = ""; return; }
    const mid = Math.floor((range[0] + range[1] - 1) / 2);
    const row = Math.floor(mid / L.per), col = mid % L.per;
    const gutter = innerWidth <= 700 ? 52 : 80;
    sp.style.transformOrigin = `${gutter + xOf(col)}px ${row * L.rowH + L.rowH / 2}px`;
    sp.style.transform = "scale(1.045)";
  });
}
function scrollToIndex(i) {
  const sv = $("#sv"); if (!sv) return;
  const r = Math.floor(i / L.per), top = r * L.rowH;
  if (top < sv.scrollTop || top + L.rowH > sv.scrollTop + sv.clientHeight) sv.scrollTop = Math.max(0, top - sv.clientHeight / 3);
}

/* ---------------------------------------------------------------- editor: interaction */
let dragA = null, ro = null;
function idxFromEvent(e) { const t = e.target.closest && e.target.closest("#rows i"); return t ? +t.dataset.i : null; }
function bindEditor() {
  const sv = $("#sv");
  sv.onscroll = () => { requestAnimationFrame(() => paintRows(false)); positionCtx(); };
  sv.onpointerdown = e => {
    if (F.op && F.op !== "slice") return;
    const i = idxFromEvent(e); if (i === null) return;
    sv.focus({ preventScroll: true });
    if (e.pointerType === "touch") {   // tap: first tap anchors, second tap extends
      if (S.anchor !== null && !S.sel) { const a = Math.min(S.anchor, i), b = Math.max(S.anchor, i) + 1; S.sel = [a, b]; S.anchor = null; }
      else { S.anchor = i; S.sel = null; S.caret = i; }
      repaintSelection(); onSelChange(); return;
    }
    if (e.shiftKey && (S.sel || S.caret !== null)) { const a0 = S.sel ? S.sel[0] : S.caret; S.sel = [Math.min(a0, i), Math.max(a0, i) + 1]; repaintSelection(); onSelChange(); return; }
    dragA = i; S.sel = [i, i + 1]; S.caret = i; hideCtx(); repaintSelection();
    sv.setPointerCapture(e.pointerId);
  };
  sv.onpointermove = e => {
    if (dragA !== null) {
      const el = document.elementFromPoint(e.clientX, e.clientY);
      const i = el && el.closest("#rows i") ? +el.closest("#rows i").dataset.i : null;
      if (i !== null) { S.sel = [Math.min(dragA, i), Math.max(dragA, i) + 1]; repaintSelection(); }
      return;
    }
    const i = idxFromEvent(e);
    if (i !== HOVER) {
      $("#rows i.hv")?.classList.remove("hv");
      HOVER = i;
      if (i !== null) $(`#rows i[data-i="${i}"]`)?.classList.add("hv");
      updateReadout(); renderPosPanel();
    }
  };
  sv.onpointerleave = () => { if (dragA === null) { $("#rows i.hv")?.classList.remove("hv"); HOVER = null; updateReadout(); renderPosPanel(); } };
  sv.onpointerup = () => { if (dragA !== null) { dragA = null; onSelChange(); } };
  sv.onkeydown = editorKey;
  if (ro) ro.disconnect();
  ro = new ResizeObserver(() => { layoutEditor(); paintRows(); positionCtx(); });
  ro.observe(sv);
}
function onSelChange() {
  save(); updateReadout(); renderInsp(); positionCtx(); syncCanvasSelection();
  if (F.op === "slice") { renderOpbar(); trimChanged(false); }
}
function editorKey(e) {
  const d = doc(); if (!d) return;
  const n = d.seq.length;
  const mv = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -L.per, ArrowDown: L.per }[e.key];
  if (mv !== undefined && !F.op) {
    e.preventDefault();
    if (e.shiftKey) {
      if (!S.sel) S.sel = [S.caret, S.caret + 1];
      const anchorLeft = S.anchor === null ? (S.anchor = S.sel[0]) : S.anchor;
      S.caret = clamp(S.caret + mv, 0, n - 1);
      S.sel = [Math.min(anchorLeft, S.caret), Math.max(anchorLeft, S.caret) + 1];
    } else { S.anchor = null; S.sel = null; S.caret = clamp(S.caret + mv, 0, n - 1); }
    scrollToIndex(S.caret); paintRows(); onSelChange(); return;
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") { e.preventDefault(); S.sel = [0, n]; repaintSelection(); onSelChange(); return; }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "c" && S.sel) { e.preventDefault(); copySel(); return; }
  if (e.key === "Escape") { if (F.op) exitFocus(); else { S.sel = null; S.anchor = null; repaintSelection(); onSelChange(); } return; }
  if (F.op === "slice" && ["end", "start"].includes(F.trim.mode) && (e.key === "+" || e.key === "-")) {
    e.preventDefault(); F.trim.n = clamp(F.trim.n + (e.key === "+" ? 1 : -1), 1, d.seq.length - 1); renderOpbar(); trimChanged(false); return;
  }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (e.key === "Enter" && S.sel && !F.op) { e.preventDefault(); const b = $("#ctx button:not([aria-disabled=true])"); b && b.focus(); return; }
  if (F.op) return;
  const k = e.key.toLowerCase();
  const map = { t: "slice", s: "scan", a: "align", x: "transform" };
  if (map[k]) { e.preventDefault(); startOp(map[k], !S.sel); }
  else if (k === "p" && S.sel) { e.preventDefault(); pinSeq(S.sel); }
  else if (k === "i" && S.sel) { e.preventDefault(); inspect(); }
}
function copySel() {
  const d = doc(); if (!S.sel) return;
  navigator.clipboard?.writeText(d.seq.slice(S.sel[0], S.sel[1])).then(() => toast(`${S.sel[1] - S.sel[0]} karakter panoya kopyalandı.`), () => toast("Pano erişimi reddedildi."));
}
function inspect() { S.inspTab = "sel"; renderInsp(); $("#insp")?.classList.add("open"); $("#insp")?.focus?.(); }

/* ---------------------------------------------------------------- contextual toolbar */
function actions() {
  const d = doc(), s = S.sel, prot = d.type === "protein";
  const others = S.order.filter(id => id !== d.id && S.docs[id] && S.docs[id].type === d.type);
  return [
    { id: "inspect", label: "İncele", k: "I", run: inspect },
    { id: "analyze", label: "Analiz", k: "↵", off: prot ? null : "Protein araçları DNA için desteklenmiyor", run: () => { CTXMENU = "analyze"; positionCtx(true); } },
    { id: "scan", label: "Tara", k: "S", off: prot ? null : "pepinfo yalnızca protein dizileri içindir", run: () => startOp("scan") },
    { id: "align", label: "Karşılaştır", k: "A", run: () => startOp("align"), note: others.length ? null : "ikinci dizi seçilecek" },
    { id: "transform", label: "Dönüştür", k: "X", off: prot ? "Dönüşümler (ters tamamlayıcı, çeviri) yalnızca DNA içindir" : null, run: () => startOp("transform") },
    { id: "slice", label: "Kırp", k: "T", run: () => startOp("slice") },
    { id: "copy", label: "Kopyala", k: "Ctrl C", run: copySel },
    { id: "pin", label: "Kanvasa ekle", k: "P", run: () => pinSeq(S.sel) },
  ];
}
function hideCtx() { const c = $("#ctx"); c.hidden = true; CTXMENU = null; }
function positionCtx(rebuild = true) {
  const c = $("#ctx"), d = doc(), sv = $("#sv");
  if (!d || !S.sel || F.op || S.view !== "workbench" || !sv || (isNarrow() && S.pane === "cv")) return hideCtx();
  if (rebuild) {
    const X = S.mode === "expert";
    if (CTXMENU === "analyze") {
      c.innerHTML = `<button data-back>‹</button><span class="sep"></span>` + PROTEIN_TOOLS.map(t => `<button data-run="${t}">${esc(TOOL_UI[t].short)}</button>`).join("");
    } else {
      c.innerHTML = actions().map((a, i) => (i === 7 || i === 5 ? '<span class="sep"></span>' : "") +
        `<button data-act="${a.id}" ${a.off ? `aria-disabled="true" title="${esc(a.off)}"` : `title="${esc(a.label)} (${a.k})"`}>${esc(a.label)}${X ? ` <span class="k">${a.k}</span>` : ""}</button>`).join("") + `<div class="why" hidden></div>`;
    }
    $$("button", c).forEach(b => {
      b.onclick = () => {
        if (b.dataset.back !== undefined) { CTXMENU = null; return positionCtx(); }
        if (b.dataset.run) { CTXMENU = null; hideCtx(); return runAnalysis(b.dataset.run, S.sel); }
        const a = actions().find(x => x.id === b.dataset.act);
        if (a.off) { const w = $(".why", c); w.hidden = false; w.textContent = "Desteklenmiyor: " + a.off; return; }
        a.run();
      };
      b.onfocus = b.onmouseenter = () => { const a = actions().find(x => x.id === b.dataset.act), w = $(".why", c); if (w) { w.hidden = !(a && a.off); if (a && a.off) w.textContent = "Desteklenmiyor: " + a.off; } };
    });
    c.onkeydown = e => {
      const bs = $$("button", c), i = bs.indexOf(document.activeElement);
      if (e.key === "ArrowRight") { e.preventDefault(); bs[(i + 1) % bs.length].focus(); }
      if (e.key === "ArrowLeft") { e.preventDefault(); bs[(i - 1 + bs.length) % bs.length].focus(); }
      if (e.key === "Escape") { e.preventDefault(); CTXMENU = null; positionCtx(); $("#sv").focus(); }
    };
  }
  c.hidden = false;
  if (innerWidth <= 700) { c.style.left = ""; c.style.top = ""; return; }
  const svr = sv.getBoundingClientRect();
  const first = $(`#rows i[data-i="${S.sel[0]}"]`) || $(`#rows i[data-i="${Math.max(S.sel[0], (L.first) * L.per)}"]`);
  let x = svr.left + 12, y = svr.top + 8;
  if (first) {
    const r = first.getBoundingClientRect(), row = first.closest(".srow").getBoundingClientRect();
    x = r.left - 8; y = r.top - c.offsetHeight - 8;           // prefer above the selected residues
    if (y < svr.top - 2) {                                    // never cover the instrument bar: drop below the LAST selected row
      const lastEl = $(`#rows i[data-i="${S.sel[1] - 1}"]`) || $$("#rows i.s").pop() || first;
      y = Math.min(lastEl.closest(".srow").getBoundingClientRect().bottom, svr.bottom) + 6;
    }
  }
  x = clamp(x, 8, innerWidth - c.offsetWidth - 8); y = clamp(y, 56, innerHeight - c.offsetHeight - 8);
  // keep it off the selected row when clamped onto it
  c.style.left = x + "px"; c.style.top = y + "px";
}

/* ---------------------------------------------------------------- adaptive focus + operations */
function startOp(op, wholeDoc = false) {
  const d = doc(); if (!d) return;
  if (op === "scan" && d.type !== "protein") return toast("Desteklenmiyor: tarama (pepinfo) yalnızca protein dizileri içindir.");
  if (op === "transform" && d.type !== "dna") return toast("Desteklenmiyor: dönüşümler yalnızca DNA dizileri içindir.");
  if (op === "slice" && d.seq.length < 2) return toast("Dizi kırpılamayacak kadar kısa.");
  hideCtx();
  Object.keys(F).forEach(k => delete F[k]);
  F.op = op; F.region = wholeDoc || !S.sel ? null : [...S.sel]; F.keep = false; F.mode = op === "transform" ? "rc" : null;
  F.algo = "emboss.needle"; F.partner = S.order.find(id => id !== d.id && S.docs[id] && S.docs[id].type === d.type) || "";
  if (op === "slice") {
    const whole = S.sel && S.sel[1] - S.sel[0] >= d.seq.length;
    F.trim = { mode: S.sel && !whole ? "sel" : "end", n: Math.min(5, d.seq.length - 1) };
  }
  $("#ed").className = "editor " + edClasses();
  $("#wb").classList.add("is-focus");
  renderOpbar(); renderTfx(); paintRows(); renderEdBar();
  camera(op === "slice" ? trimFocus() : F.region);
  if (op === "slice") scrollToIndex(trimFocus()[0]);
  if (op === "scan") runScan();
  setTimeout(() => $("#opbar button.primary, #opbar button.warn, #opbar select")?.focus(), 30);
}
function exitFocus(silent = false) {
  if (!F.op) return;
  Object.keys(F).forEach(k => delete F[k]); F.op = null;
  $("#ed")?.classList.remove("aln-mode");
  if (silent || !$("#ed")) return;
  camera(null);
  $("#ed").className = "editor " + edClasses();
  $("#wb").classList.remove("is-focus");
  renderOpbar(); renderTfx(); layoutEditor(); paintRows(); renderEdBar(); renderResults(); positionCtx();
  $("#sv")?.focus({ preventScroll: true });
}
function regionLabel(r, d) { return r ? `${r[0] + 1}–${r[1]} (${r[1] - r[0]} ${d.type === "dna" ? "nt" : "aa"})` : `tüm dizi (${d.seq.length})`; }
function renderOpbar() {
  const el = $("#opbar"); if (!el) return;
  const d = doc(), G = S.mode === "guided";
  if (!F.op) { el.innerHTML = ""; return; }
  const job = F.jobId ? JD[F.jobId] : null;
  const jobStatus = () => {
    if (!job) return "";
    if (job.status === "queued") return `<span class="chip st-running">Kuyrukta</span><span class="status">EMBOSS işi bekliyor…</span>`;
    if (job.status === "running") return `<span class="chip st-running">Çalışıyor</span><span class="status">${esc(F.toolName)} · ${((Date.now() - F.started) / 1000).toFixed(1)} s geçti</span><button class="btn sm" id="op-cancel">İptal</button>`;
    if (job.status === "failed") return `<span class="chip st-failed">Başarısız</span><span class="status">${esc(trMsg(job.error) || "bilinmeyen hata")}</span>`;
    if (job.status === "cancelled") return `<span class="chip st-failed">İptal edildi</span>`;
    return `<span class="chip st-done">Tamamlandı</span>`;
  };
  let h = "";
  if (F.op === "slice") {
    const n = d.seq.length, tr = F.trim, hasSel = S.sel && S.sel[1] - S.sel[0] < n;
    const modes = [["end", "Sondan"], ["start", "Baştan"], ["sel", "Seçimi çıkar"], ["keep", "Yalnızca seçimi tut"]];
    h = `<span class="chip st-preview">Önizleme</span><span class="title">Kırp</span>
      <div class="seg" role="group" aria-label="Kırpma türü">${modes.map(([k, l]) => `<button data-tm="${k}" aria-pressed="${tr.mode === k}" ${["sel", "keep"].includes(k) && !hasSel ? `disabled title="Önce dizide bir bölge seçin"` : ""}>${l}</button>`).join("")}</div>
      ${["end", "start"].includes(tr.mode) ? `<label class="tn"><input type="range" id="trim-r" min="1" max="${n - 1}" value="${tr.n}" aria-label="Kaldırılacak kalıntı sayısı"><input type="number" id="trim-n" min="1" max="${n - 1}" value="${tr.n}" aria-label="Kaldırılacak kalıntı sayısı (sayı)"><span>${d.type === "dna" ? "nt" : "aa"}</span></label>` : ""}
      <span class="status" id="trim-read"></span>
      <span class="sp"></span><button class="btn sm" id="op-extract" title="Kaynak dizi değişmez">Yeni belge olarak aç</button>
      <button class="btn sm" id="op-cancel">Vazgeç</button><button class="btn sm warn" id="op-apply">Uygula</button>
      ${G ? `<div class="desc">Kesik çizgiler arasında kalan ve yukarı kalkan kısım kaldırılacak. Uygula yeni bir sürüm oluşturur; eski sürüm saklanır (Geri al · Ctrl+Z). Kalite skoru olan veri (FASTQ) desteklenmediği için kaliteye göre kırpma sunulmuyor.</div>` : ""}`;
  } else if (F.op === "scan") {
    h = `<span class="title">Tara · pepinfo</span><span class="status">${esc(regionLabel(F.region, d))}</span><span class="sp"></span>${jobStatus()}
      ${job && ["failed", "cancelled"].includes(job.status) ? `<button class="btn sm" id="op-close">Kapat</button>` : ""}
      ${G ? `<div class="desc">EMBOSS pepinfo her kalıntı için hidropati (Kyte-Doolittle) ve kimyasal sınıf üyeliğini hesaplar. Sonuçlar hazır olduğunda dizinin altında iz olarak belirir; tarama çizgisi yalnızca başlangıç göstergesidir, ilerleme yüzdesi değildir.</div>` : ""}`;
  } else if (F.op === "align" && F.phase === "inspect") {
    const ref = S.jobs.find(j => j.id === F.inspect), r = JD[F.inspect].results[0];
    h = `<span class="chip st-done">Tamamlandı</span><span class="title">${F.algo.endsWith("needle") ? "Global" : "Yerel"} hizalama</span>
      <span class="status">kimlik %${fmt(r.identity_pct, 1)} · benzerlik %${fmt(r.similarity_pct, 1)} · boşluk %${fmt(r.gaps_pct, 1)} · skor ${fmt(r.score, 1)}</span>
      <span class="sp"></span><button class="btn sm" id="op-pinres">Kanvasa sabitle</button><button class="btn sm primary" id="op-close">Diziye dön</button>
      ${G ? `<div class="desc">Üst satır ${esc(S.docs[ref.docId]?.name || "A")}, alt satır ${esc(S.docs[ref.partner.docId]?.name || "B")}. Dolu çubuk özdeş, ince çubuk benzer kalıntı; kırmızı uyuşmazlık, taralı hücre boşluk. Bir sütuna gelince iki dizideki konum görünür.</div>` : ""}`;
  } else if (F.op === "align") {
    const opts = S.order.filter(id => id !== d.id && S.docs[id] && S.docs[id].type === d.type);
    const running = job && ["queued", "running"].includes(job.status);
    h = `<span class="title">Karşılaştır</span>
      <div class="seg" role="group" aria-label="Algoritma">${PAIR_TOOLS.map(t => `<button data-algo="${t}" aria-pressed="${F.algo === t}" ${running ? "disabled" : ""}>${t.endsWith("needle") ? "Global · needle" : "Yerel · water"}</button>`).join("")}</div>
      <span class="status">A: ${esc(d.name)} ${esc(regionLabel(F.region, d))}</span>
      <label class="status" for="op-partner">B:</label><select id="op-partner" ${running ? "disabled" : ""}>${opts.map(id => `<option value="${id}" ${id === F.partner ? "selected" : ""}>${esc(S.docs[id].name)} (${S.docs[id].seq.length})</option>`).join("")}
        ${d.type === "protein" ? `<option value="__ex_chicken">+ örnek: tavuk lizozim</option><option value="__ex_human">+ örnek: insan lizozim</option><option value="__ex_ubq">+ örnek: ubikuitin</option>` : ""}</select>
      <span class="sp"></span>${jobStatus()}
      ${job ? "" : `<button class="btn sm" id="op-cancel">Vazgeç</button><button class="btn sm primary" id="op-run">Hizala</button>`}
      ${job && ["failed", "cancelled"].includes(job.status) ? `<button class="btn sm" id="op-close">Kapat</button>` : ""}
      ${G ? `<div class="desc">${F.algo.endsWith("needle") ? "Needleman-Wunsch: iki diziyi baştan sona hizalar; benzer uzunlukta homologlar için." : "Smith-Waterman: en benzer ortak bölgeyi bulur; ortak domain/motif aramak için."} Sonuç EMBOSS çıktısından okunur; hizalama animasyonu yalnızca hesaplanmış konumları gösterir.</div>` : ""}`;
  } else if (F.op === "transform") {
    h = `<span class="chip st-preview">Önizleme</span><span class="title">Dönüştür</span>
      <div class="seg" role="group" aria-label="Dönüşüm">${[["rc", "Ters tamamlayıcı"], ["tr", "Çeviri · çerçeve 1"]].map(([k, l]) => `<button data-tmode="${k}" aria-pressed="${F.mode === k}">${l}</button>`).join("")}</div>
      <span class="status">${esc(regionLabel(F.region, d))}</span><span class="sp"></span>
      <button class="btn sm" id="op-cancel">Vazgeç</button><button class="btn sm primary" id="op-newdoc">Yeni belge olarak aç</button>
      <div class="desc">${G ? "Kaynak dizi değişmez; sonuç yeni bir belge olarak açılır ve kaynağına bağlanır. " : ""}İstemci tarafında hesaplanır (standart genetik kod, NCBI tablo 1); EMBOSS revseq/transeq ile çapraz doğrulandı. Birden çok amino asit kodlayabilen belirsiz kodonlar X olur.</div>`;
  }
  el.innerHTML = h;
  $$("[data-tm]", el).forEach(b => b.onclick = () => { F.trim.mode = b.dataset.tm; renderOpbar(); trimChanged(true); });
  const tsync = v => { F.trim.n = clamp(Math.round(+v || 1), 1, d.seq.length - 1); if ($("#trim-r")) $("#trim-r").value = F.trim.n; if ($("#trim-n") && document.activeElement !== $("#trim-n")) $("#trim-n").value = F.trim.n; trimChanged(false); };
  $("#trim-r") && ($("#trim-r").oninput = e => tsync(e.target.value));
  $("#trim-n") && ($("#trim-n").oninput = e => { if (e.target.value !== "") tsync(e.target.value); });
  $("#op-pinres") && ($("#op-pinres").onclick = e => pinResult(F.inspect, $("#tfx")));
  if (F.op === "slice") updateTrimRead();
  $$("[data-algo]", el).forEach(b => b.onclick = () => { F.algo = b.dataset.algo; renderOpbar(); });
  $$("[data-tmode]", el).forEach(b => b.onclick = () => { F.mode = b.dataset.tmode; renderOpbar(); renderTfx(); });
  $("#op-partner") && ($("#op-partner").onchange = e => { F.partner = e.target.value; });
  $("#op-cancel") && ($("#op-cancel").onclick = () => { if (F.jobId && JD[F.jobId] && ["queued", "running"].includes(JD[F.jobId].status)) api(`/api/jobs/${F.jobId}/cancel`, POST_JSON).catch(() => {}); else exitFocus(); });
  $("#op-close") && ($("#op-close").onclick = () => exitFocus());
  $("#op-apply") && ($("#op-apply").onclick = applySlice);
  $("#op-extract") && ($("#op-extract").onclick = extractSlice);
  $("#op-run") && ($("#op-run").onclick = runAlign);
  $("#op-newdoc") && ($("#op-newdoc").onclick = applyTransform);
}
function trimRanges() {
  const d = doc(), n = d.seq.length, t = F.trim; if (!t) return [];
  const k = clamp(t.n, 1, n - 1), s = S.sel;
  if (t.mode === "end") return [[n - k, n]];
  if (t.mode === "start") return [[0, k]];
  if (!s) return [];
  if (t.mode === "sel") return [[s[0], s[1]]];
  return [[0, s[0]], [s[1], n]].filter(r => r[1] > r[0]);
}
function trimFocus() {
  const r = trimRanges(); if (!r.length) return [0, 1];
  return F.trim.mode === "keep" ? [...S.sel] : r[0];
}
function trimmedSeq() {
  const d = doc(), r = trimRanges();
  let out = "", at = 0;
  for (const [a, b] of r) { out += d.seq.slice(at, a); at = b; }
  return out + d.seq.slice(at);
}
function trimNote() {
  const t = F.trim, r = trimRanges(), u = doc().type === "dna" ? "nt" : "aa";
  if (t.mode === "end") return `son ${t.n} ${u} kaldırıldı`;
  if (t.mode === "start") return `ilk ${t.n} ${u} kaldırıldı`;
  if (t.mode === "sel") return `${r[0][0] + 1}–${r[0][1]} kaldırıldı`;
  return `yalnızca ${S.sel[0] + 1}–${S.sel[1]} tutuldu`;
}
function updateTrimRead() {
  const el = $("#trim-read"), d = doc(); if (!el) return;
  const r = trimRanges(), u = d.type === "dna" ? "nt" : "aa";
  const removed = r.reduce((a, [x, y]) => a + y - x, 0);
  el.innerHTML = r.length ? `<b>${d.seq.length} → ${d.seq.length - removed} ${u}</b> · kaldırılacak ${r.map(([a, b]) => `${a + 1}–${b}`).join(", ")}` : "bir seçim yapın";
  $("#op-apply") && ($("#op-apply").disabled = !r.length);
  $("#op-extract") && ($("#op-extract").disabled = !r.length);
}
function trimChanged(scroll) {
  // local preview only (no scientific computation): repaint visible rows, move the camera, update readout
  paintRows(); updateTrimRead();
  const f = trimFocus();
  if (scroll) scrollToIndex(f[0]);
  camera(f);
}
function applySlice() {
  const d = doc(), r = trimRanges(); if (!r.length) return;
  const seq = trimmedSeq(), note = trimNote(), mode = F.trim.mode;
  setSeq(d, seq, note);
  JOIN_AT = mode === "sel" ? Math.min(r[0][0], seq.length - 1) : mode === "start" ? 0 : mode === "end" ? seq.length - 1 : null;
  S.sel = null; S.caret = JOIN_AT ?? 0;
  exitFocus(); renderHead(); renderEdBar(); renderResults(); renderInsp();
  if (JOIN_AT !== null) { scrollToIndex(JOIN_AT); paintRows(); setTimeout(() => { JOIN_AT = null; }, 800); }
  toast(`Sürüm ${d.ver}: ${note}.`, "Geri al", undo);
}
function extractSlice() {
  const d = doc(), seq = trimmedSeq(), note = trimNote();
  exitFocus(true);
  addDoc({ name: `${d.name}_kirpilmis`, desc: note, seq, type: d.type, source: `${d.name} v${d.ver} · ${note}`, parent: `${d.name} v${d.ver}`, demo: d.demo });
  save(); PLACE = !reduced(); render(); toast("Kırpılmış dizi yeni belge olarak açıldı; kaynak değişmedi.");
}
async function runScan() {
  const d = doc();
  const sl = $("#scanline"), sv = $("#sv");
  if (sl && sv && !reduced()) { sl.style.setProperty("--scanw", (sv.clientWidth - 30) + "px"); sl.classList.remove("go"); void sl.offsetWidth; sl.classList.add("go"); }
  try {
    const ref = await submit("emboss.pepinfo", { region: F.region });
    F.jobId = ref.id; F.started = Date.now(); F.toolName = "EMBOSS pepinfo"; renderOpbar();
    tick();
  } catch (e) { F.jobId = null; toast("Tarama başlatılamadı: " + e.message); exitFocus(); }
}
function tick() { if (F.op && F.jobId && JD[F.jobId] && ["queued", "running"].includes(JD[F.jobId].status)) { renderOpbar(); setTimeout(tick, 250); } }
async function runAlign() {
  let pid = F.partner;
  const d = doc();
  if (!pid) return toast("Karşılaştırmak için bir B dizisi seçin.");
  if (pid.startsWith("__ex_")) {
    const k = { __ex_chicken: EXAMPLES.lysozyme_pair.inputs.bsequence, __ex_human: EXAMPLES.lysozyme_human.inputs.sequence, __ex_ubq: EXAMPLES.ubiquitin.inputs.sequence }[pid];
    const r = T.parseFasta(k)[0];
    const cur = S.active;
    pid = addDoc({ name: r.name, desc: r.description, seq: r.seq, type: "protein", source: "örnek" });
    S.active = cur; S.order.splice(S.order.indexOf(pid), 1); S.order.splice(1, 0, pid); renderRail();
  }
  try {
    const ref = await submit(F.algo, { region: F.region, partner: { docId: pid, region: null } });
    F.jobId = ref.id; F.started = Date.now(); F.toolName = "EMBOSS " + F.algo.split(".")[1]; renderOpbar(); tick();
  } catch (e) { toast("Hizalama başlatılamadı: " + e.message); }
  void d;
}
function renderTfx() {
  const el = $("#tfx"); if (!el) return;
  if (F.op === "align" && F.phase === "inspect") {
    const ref = S.jobs.find(j => j.id === F.inspect), r = JD[F.inspect].results[0];
    el.innerHTML = `<div class="well-aln">${alignmentView(ref, r, "w")}</div>`;
    bindAln($(".aln", el));
    setTimeout(() => { ALN_ANIM = null; }, 700);
    return;
  }
  if (F.op !== "transform") { el.innerHTML = ""; return; }
  const d = doc(), [a, b] = F.region || [0, d.seq.length];
  const src = d.seq.slice(a, b), N = 60;
  const out = F.mode === "rc" ? T.reverseComplement(src) : T.translate(src);
  let lines;
  if (F.mode === "rc") {
    const s1 = src.slice(0, N), r1 = out.slice(0, N);
    lines = `<div class="ln"><span class="lab">5′ kaynak</span>${esc(s1)}${src.length > N ? "…" : ""}</div>
      <div class="ln"><span class="lab">3′ tamamlayıcı</span><span class="cod">${esc([...s1].map(c => ({ A: "T", T: "A", G: "C", C: "G", U: "A" }[c] || "·")).join(""))}</span></div>
      <div class="ln out"><span class="lab">5′ ters tamam.</span>${[...r1].map((c, k) => `<span style="--k:${k}">${esc(c)}</span>`).join("")}${out.length > N ? "…" : ""}</div>`;
  } else {
    const nc = Math.min(20, Math.ceil(src.length / 3));
    const cods = Array.from({ length: nc }, (_, k) => src.slice(k * 3, k * 3 + 3));
    lines = `<div class="ln"><span class="lab">kodonlar</span>${cods.map(c => esc(c.padEnd(3, "·"))).join(" ")}${src.length > nc * 3 ? " …" : ""}</div>
      <div class="ln out"><span class="lab">protein</span>${[...out.slice(0, nc)].map((c, k) => `<span style="--k:${k * 2}">&nbsp;${esc(c)}&nbsp;</span>`).join(" ")}${out.length > nc ? " …" : ""}</div>`;
  }
  el.innerHTML = `<div class="tfx" style="padding:8px 12px">${lines}<div class="ln" style="color:var(--well-ink-2);font-family:var(--ui);font-size:12px">${F.mode === "rc" ? `${out.length} nt` : `${out.length} aa · ${(out.match(/\*/g) || []).length} durdurma kodonu`}</div></div>`;
}
function applyTransform() {
  const d = doc(), [a, b] = F.region || [0, d.seq.length];
  const src = d.seq.slice(a, b);
  const rc = F.mode === "rc";
  const out = rc ? T.reverseComplement(src) : T.translate(src);
  const regionTxt = F.region ? `_${a + 1}-${b}` : "";
  const src0 = `${d.name} v${d.ver}${F.region ? ` · ${a + 1}–${b}` : ""}`;
  exitFocus(true);
  addDoc({ name: `${d.name}${regionTxt}_${rc ? "revcomp" : "trans1"}`, desc: rc ? "ters tamamlayıcı" : "çeviri (çerçeve 1, standart kod)", seq: out,
    type: rc ? "dna" : "protein", source: `istemci dönüşümü (${rc ? "revseq eşdeğeri" : "transeq -frame 1 -table 0 eşdeğeri"})`, parent: src0, demo: d.demo });
  save(); render(); toast(rc ? "Ters tamamlayıcı yeni belge olarak açıldı." : "Çeviri yeni protein belgesi olarak açıldı; protein araçları artık kullanılabilir.");
}
async function runAnalysis(toolId, region) {
  try {
    await submit(toolId, { region });
    renderResults(); toast(`${TOOL_UI[toolId].short} çalışıyor — sonuç aşağıda belirecek.`);
  } catch (e) { toast("Başlatılamadı: " + e.message); }
}

/* ---------------------------------------------------------------- results (scientific views) */
function jobsForDoc() {
  const d = doc();
  return S.jobs.filter(j => S.resultsAll || j.docId === d.id || (j.partner && j.partner.docId === d.id));
}
function statusChip(ref) {
  const j = JD[ref.id] || {}, st = j.status || ref.status;
  const m = { queued: ["st-running", "Kuyrukta"], running: ["st-running", "Çalışıyor"], done: ["st-done", "Tamamlandı"], failed: ["st-failed", "Başarısız"], cancelled: ["st-failed", "İptal edildi"] }[st] || ["", st];
  return `<span class="chip ${m[0]}">${m[1]}</span>`;
}
function srcLabel(ref) {
  const d = S.docs[ref.docId];
  const a = `${d ? d.name : "silinmiş belge"} v${ref.ver}${ref.region ? ` · ${ref.region[0] + 1}–${ref.region[1]}` : ""}`;
  if (!ref.partner) return a;
  const p = S.docs[ref.partner.docId];
  return `${a} × ${p ? p.name : "silinmiş belge"} v${ref.partner.ver}`;
}
function isStale(ref) { const d = S.docs[ref.docId]; return d && d.ver !== ref.ver; }
function renderResults() {
  const el = $("#results"); if (!el) return;
  const list = jobsForDoc();
  el.innerHTML = `<div class="results-head"><h2>Analizler</h2><span class="muted" style="font-size:12px">${list.length} sonuç</span>
      <span style="flex:1"></span><label style="font-size:12px;color:var(--ink-3)"><input type="checkbox" id="res-all" ${S.resultsAll ? "checked" : ""}> tüm belgeler</label></div>
    ${list.length ? `<div class="rgrid ${list.length === 1 ? "single" : ""}">${list.map(resultCard).join("")}</div>` :
      `<div class="empty">${S.mode === "guided" ? "Henüz analiz yok. Dizide bir bölge seçin (sürükleyin) ve açılan araç çubuğundan <b>Analiz</b>, <b>Tara</b> ya da <b>Karşılaştır</b>'ı seçin — ya da yukarıdaki düğmelerle tüm diziyi kullanın." : "Analiz yok. Seç → Enter, ya da S / A / X / T kısayolları; Ctrl+K komutlar."}</div>`}`;
  $("#res-all").onchange = e => { S.resultsAll = e.target.checked; save(); renderResults(); };
  bindResults(el);
  if (ALN_ANIM) setTimeout(() => { ALN_ANIM = null; }, 600);
}
function renderResultsLive() {
  // cheap refresh of running cards only (status + elapsed); full re-render on state change happens in onJobEnd
  for (const ref of S.jobs) {
    if (!["queued", "running"].includes(ref.status)) continue;
    const c = $(`#rc-${ref.id}`); if (!c) continue;
    const j = JD[ref.id] || {};
    const el = $(".live", c); if (el) el.textContent = j.status === "running" ? `EMBOSS ${ref.tool.split(".")[1]} çalışıyor · ${((Date.now() - ref.created) / 1000).toFixed(1)} s` : "kuyrukta";
  }
}
function warnList(j) {
  const w = (j.warnings || []).map(trMsg);
  const kd = Object.values(j.graphs || {}).find(g => /Kyte/i.test(g.title || ""));
  if (kd && kd.placeholders_removed)
    w.push(`Hidropati: pencere (${kd.window}) dizinin ilk ve son ${Math.floor(kd.window / 2)} kalıntısına sığmadığı için bu uçlarda değer yoktur. EMBOSS buraya 0,00 yazar; bu bir ölçüm olmadığından gösterilmez.`);
  return w.length ? `<ul class="warns" role="note">${w.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
}
function resultCard(ref) {
  const j = JD[ref.id] || { status: ref.status }, t = tool(ref.tool), X = S.mode === "expert";
  const name = ref.tool.split(".")[1];
  const wide = PAIR_TOOLS.includes(ref.tool) && j.status === "done";
  const tab = RTAB[ref.id] || "res";
  let body = "";
  if (j.status === "queued" || j.status === "running") body = `<div class="muted live" style="font-size:12.5px">${j.status === "running" ? "çalışıyor" : "kuyrukta"}</div><div class="exp"><button class="btn sm" data-cancel="${ref.id}">İptal</button></div>`;
  else if (j.status === "failed") body = `<div class="err">${esc(trMsg(j.error) || "bilinmeyen hata")}</div>`;
  else if (j.status === "cancelled") body = `<div class="muted">İptal edildi; sonuç üretilmedi.</div>`;
  else if (!j.results && j.status === "done") body = `<div class="muted">Sonuç yükleniyor…</div>`;
  else if (j.status === "done") {
    body += warnList(j);
    if (X) body += `<div class="tabs" role="tablist">${[["res", "Sonuç"], ["raw", "Ham çıktı"], ["diag", "Tanılama"]].map(([k, l]) => `<button role="tab" data-rtab="${ref.id}:${k}" aria-selected="${tab === k}">${l}</button>`).join("")}</div>`;
    if (!X || tab === "res") body += resultBody(ref, j);
    else if (tab === "raw") body += Object.entries(j.raw_outputs || {}).map(([k, v]) => `<div class="label" style="margin-top:6px">${esc(k)}</div><pre>${esc(v)}</pre>`).join("");
    else body += `<pre>${esc(JSON.stringify({ argv: j.argv, exit_code: j.exit_code, runtime_s: j.runtime_s, peak_mem_mb: j.peak_mem_mb, input_bytes: j.input_bytes, warnings: j.warnings, config: j.config, stderr: j.stderr }, null, 1))}</pre>`;
    if (!X && t.guided?.interpret?.length) body += `<ul class="interp">${t.guided.interpret.map(x => `<li>${esc(x)}</li>`).join("")}</ul>`;
    body += `<div class="exp"><a class="btn sm primary" href="/api/jobs/${ref.id}/report" target="_blank" rel="noopener" title="Tek tıkla açılan, kanıt ve iki motor tolerans tablosu dahil HTML koşu raporu">Koşu raporu</a><span class="label" style="margin-left:6px;margin-right:4px">Dışa aktar</span>${["csv", "json", "html", "zip"].map(f => `<a class="btn sm" href="/api/jobs/${ref.id}/export/${f}" download>${f.toUpperCase()}</a>`).join("")}
      <span class="muted mono" style="font-size:11px;margin-left:auto" title="Aynı yapılandırma her iki modda aynı dışa aktarımı üretir">config ${esc(j.config?.config_hash || "")}</span></div>`;
  }
  // evidence layer (labkit.js) is rendered after, and visually apart from, the scientific result
  if (typeof evidenceBlock === "function" && (j.status === "done" || j.status === "failed")) body += evidenceBlock(ref, j);
  return `<article class="rcard ${wide ? "wide" : ""} ${ALN_ANIM === ref.id ? "flash" : ""}" id="rc-${ref.id}" data-job="${ref.id}">
    <header><b>${esc(TOOL_UI[ref.tool]?.short || name)}</b><span class="muted mono" style="font-size:11.5px">${esc(name)}</span>${statusChip(ref)}${isStale(ref) ? `<span class="chip st-stale" title="Belge bu analizden sonra düzenlendi">önceki sürüm (v${ref.ver})</span>` : ""}
      <span class="sp"></span>${j.status === "done" ? `<button class="btn sm ghost" data-pin="${ref.id}">Kanvasa sabitle</button>` : ""}</header>
    <div class="src">${esc(srcLabel(ref))}</div>${body}</article>`;
}
function resultBody(ref, j) {
  const name = ref.tool.split(".")[1], R = j.results, X = S.mode === "expert";
  if (name === "pepstats") return R.map(r => `<div class="kpis">
      <div class="kpi"><b>${fmt(r.molecular_weight, 2)}</b><span>molekül ağırlığı (Da)</span></div>
      <div class="kpi"><b>${fmt(r.isoelectric_point, 2)}</b><span>izoelektrik nokta</span></div>
      <div class="kpi"><b>${fmt(r.charge, 1)}</b><span>net yük</span></div>
      <div class="kpi"><b>${r.a280_reduced ?? "–"}</b><span>ε280 indirgenmiş</span></div>
      <div class="kpi"><b>${fmt(r.residues, 0)}</b><span>kalıntı</span></div></div>
      ${barChart(r.composition.filter(c => c.number > 0).map(c => ({ k: c.code, v: c.mole_pct })))}
      <div class="bar-read" aria-live="polite"></div>
      <div class="muted" style="font-size:11.5px">Amino asit bileşimi, mol % (EMBOSS pepstats)</div>
      ${X ? `<pre>${esc(r.properties.map(p => `${p.property.padEnd(12)} ${String(p.number).padStart(4)}  ${fmt(p.mole_pct, 3)}%`).join("\n"))}</pre>` : ""}`).join("");
  if (name === "iep") return R.map(r => `<div class="kpis"><div class="kpi"><b>${fmt(r.isoelectric_point, 3)}</b><span>izoelektrik nokta</span></div></div>
      ${lineChart(r.curve.map(c => [c.ph, c.charge]), { xt: "pH", yt: "net yük", zero: true, mark: r.isoelectric_point })}`).join("");
  if (name === "pepinfo") {
    const kd = Object.values(j.graphs || {}).find(g => /Kyte/i.test(g.title));
    const d = S.docs[ref.docId];
    const shown = d && d.trackJob && d.trackJob.jobId === ref.id && d.ver === ref.ver;
    return `${kd ? lineChart(kd.points.map(([x, y]) => [x + (ref.region ? ref.region[0] : 0), y]), { xt: "konum", yt: "hidropati", zero: true }) : ""}
      <div class="muted" style="font-size:11.5px">Kyte-Doolittle hidropati profili · ${shown ? "izler editörde gösteriliyor" : isStale(ref) ? "bu tarama önceki sürüme ait; izler gizlendi" : "editörde başka bir tarama gösteriliyor"}</div>`;
  }
  if (PAIR_TOOLS.includes(ref.tool)) return R.map(r => `<div class="kpis">
      <div class="kpi"><b>%${fmt(r.identity_pct, 1)}</b><span>kimlik (${r.identity}/${r.length})</span></div>
      <div class="kpi"><b>%${fmt(r.similarity_pct, 1)}</b><span>benzerlik</span></div>
      <div class="kpi"><b>%${fmt(r.gaps_pct, 1)}</b><span>boşluk (${r.gaps})</span></div>
      <div class="kpi"><b>${fmt(r.score, 1)}</b><span>skor · ${esc(r.matrix)}</span></div></div>
      ${alignmentView(ref, r)}`).join("");
  return `<pre>${esc(JSON.stringify(R, null, 1))}</pre>`;
}
function alignmentView(ref, r, pfx = "") {
  const A = T.parseAlignment(r.alignment_text);
  if (!A.a) return `<pre>${esc(r.alignment_text)}</pre>`;
  const W = 50, MAX = 3000, cols = A.cols.slice(0, MAX);
  let h = "";
  for (let s = 0; s < cols.length; s += W) {
    const blk = cols.slice(s, s + W);
    const fa = blk.find(c => c.ia !== null), fb = blk.find(c => c.ib !== null);
    const la = [...blk].reverse().find(c => c.ia !== null), lb = [...blk].reverse().find(c => c.ib !== null);
    const cell = (c, k, side) => { const ch = side === "a" ? c.a : c.b; const cls = [k % 10 === 0 && k ? "g10" : "", ch === "-" ? "gap" : "", c.m === " " && c.a !== "-" && c.b !== "-" ? "mis" : ""].filter(Boolean).join(" "); return `<b data-c="${s + k}"${cls ? ` class="${cls}"` : ""}>${esc(ch)}</b>`; };
    h += `<div class="blk">
      <div class="ln sa"><span class="nm">${esc(A.a.name)}</span><span class="no">${fa ? fa.ia : ""}</span><span class="cols">${blk.map((c, k) => cell(c, k, "a")).join("")}</span><span class="no" style="text-align:left;padding-left:8px">${la ? la.ia : ""}</span></div>
      <div class="ln ma"><span class="nm"></span><span class="no"></span><span class="cols">${blk.map((c, k) => `<b data-c="${s + k}" class="${[k % 10 === 0 && k ? "g10" : "", { "|": "m-id", ":": "m-sim", ".": "m-weak" }[c.m] || ""].join(" ")}">${esc(c.m)}</b>`).join("")}</span></div>
      <div class="ln sb"><span class="nm">${esc(A.b.name)}</span><span class="no">${fb ? fb.ib : ""}</span><span class="cols">${blk.map((c, k) => cell(c, k, "b")).join("")}</span><span class="no" style="text-align:left;padding-left:8px">${lb ? lb.ib : ""}</span></div></div>`;
  }
  return `<div class="legend" style="margin:4px 0 6px"><span><i style="background:var(--d-ident)"></i>özdeş (|)</span><span><i style="background:var(--d-sim)"></i>benzer (:)</span><span><i style="background:var(--line-2);border-radius:50%"></i>zayıf benzer (.)</span><span><i style="background:var(--d-mis)"></i>uyuşmazlık</span><span><i style="background:repeating-linear-gradient(135deg,transparent 0 3px,rgba(124,140,143,.5) 3px 4px)"></i>boşluk</span></div>
    <div class="aln ${ALN_ANIM === ref.id && !reduced() ? "anim" : ""}" data-aln="${ref.id}">${h}</div>
    ${A.cols.length > MAX ? `<div class="muted" style="font-size:12px">İlk ${MAX} sütun gösteriliyor; tamamı Ham çıktı ve dışa aktarımlarda.</div>` : ""}
    <div class="aln-read" id="alr-${pfx}${ref.id}">Bir sütunun üzerine gelin: her iki dizideki konum. Tıklayınca A dizisinde seçilir.</div>`;
}
function bindResults(el) {
  $$("[data-pin]", el).forEach(b => b.onclick = () => pinResult(b.dataset.pin, b.closest(".rcard")));
  $$("[data-cancel]", el).forEach(b => b.onclick = () => api(`/api/jobs/${b.dataset.cancel}/cancel`, POST_JSON).catch(e => toast(e.message)));
  $$("[data-rtab]", el).forEach(b => b.onclick = () => { const [id, k] = b.dataset.rtab.split(":"); RTAB[id] = k; renderResults(); });
  $$("[data-aln]", el).forEach(bindAln);
}
function bindAln(box) {
  if (!box) return;
  const ref = S.jobs.find(j => j.id === box.dataset.aln), r = JD[ref.id].results[0], A = T.parseAlignment(r.alignment_text);
  const read = box.parentElement.querySelector(".aln-read");
  let last = null;
  box.onmouseover = e => {
    const b = e.target.closest("b[data-c]"); if (!b) return;
    const c = +b.dataset.c; if (c === last) return;
    $$("b.hl", box).forEach(x => x.classList.remove("hl")); $$(`b[data-c="${c}"]`, box).forEach(x => x.classList.add("hl")); last = c;
    const col = A.cols[c], kind = { "|": "özdeş", ":": "benzer", ".": "zayıf benzer" }[col.m] || (col.a === "-" || col.b === "-" ? "boşluk" : "uyuşmazlık");
    read.textContent = `sütun ${c + 1} · A ${col.ia ? col.a + col.ia : "—"} · B ${col.ib ? col.b + col.ib : "—"} · ${kind}`;
  };
  box.onclick = e => {
    const b = e.target.closest("b[data-c]"); if (!b) return;
    const col = A.cols[+b.dataset.c]; if (!col.ia) return;
    const d = S.docs[ref.docId]; if (!d) return;
    if (d.ver !== ref.ver) return toast("Bu hizalama belgenin önceki sürümüne ait; konum eşlenemez.");
    const off = ref.region ? ref.region[0] : 0, i = off + col.ia - 1;
    if (F.op) exitFocus();
    if (S.active !== d.id) { S.active = d.id; save(); render(); }
    S.sel = [i, i + 1]; S.caret = i; scrollToIndex(i); paintRows(); onSelChange();
  };
}

/* ---------------------------------------------------------------- charts (data colours, labelled axes) */
function lineChart(pts, o = {}) {
  if (!pts.length) return "";
  const W = 640, H = 200, Lm = 42, R = 10, Tm = 10, B = 30;
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]).concat(o.zero ? [0] : []);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const X = x => Lm + (x - x0) / ((x1 - x0) || 1) * (W - Lm - R), Y = y => Tm + (1 - (y - y0) / ((y1 - y0) || 1)) * (H - Tm - B);
  let g = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(o.yt)} / ${esc(o.xt)}">`;
  for (let i = 0; i <= 4; i++) { const v = y0 + (y1 - y0) * i / 4; g += `<line x1="${Lm}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#E2E6E0"/><text x="${Lm - 6}" y="${Y(v) + 3}" font-size="10" text-anchor="end" fill="#7C8C8F">${fmt(v, 1)}</text>`; }
  for (let i = 0; i <= 5; i++) { const v = x0 + (x1 - x0) * i / 5; g += `<text x="${X(v)}" y="${H - B + 14}" font-size="10" text-anchor="middle" fill="#7C8C8F">${fmt(v, x1 - x0 > 20 ? 0 : 1)}</text>`; }
  if (o.zero && y0 < 0 && y1 > 0) g += `<line x1="${Lm}" x2="${W - R}" y1="${Y(0)}" y2="${Y(0)}" stroke="#7C8C8F" stroke-dasharray="3 3"/>`;
  if (o.mark != null) g += `<line x1="${X(o.mark)}" x2="${X(o.mark)}" y1="${Tm}" y2="${H - B}" stroke="#233A40" stroke-dasharray="4 3"/><text x="${X(o.mark) + 5}" y="${Tm + 10}" font-size="11" fill="#233A40">pI ${fmt(o.mark, 2)}</text>`;
  g += `<polyline fill="none" stroke="#233A40" stroke-width="1.6" points="${pts.map(p => X(p[0]).toFixed(1) + "," + Y(p[1]).toFixed(1)).join(" ")}"/>`;
  g += `<text x="${(Lm + W - R) / 2}" y="${H - 3}" font-size="10.5" text-anchor="middle" fill="#7C8C8F">${esc(o.xt)}</text><text x="10" y="${(Tm + H - B) / 2}" font-size="10.5" text-anchor="middle" fill="#7C8C8F" transform="rotate(-90 10 ${(Tm + H - B) / 2})">${esc(o.yt)}</text></svg>`;
  return g;
}
function barChart(items) {
  const W = 640, H = 150, Lm = 30, B = 22, Tm = 8, bw = (W - Lm - 6) / Math.max(items.length, 1), ym = Math.max(...items.map(i => i.v), 1);
  let g = `<svg viewBox="0 0 ${W} ${H}" role="group" aria-label="mol yüzde bileşim; her çubuk Tab ile seçilip adı ve değeriyle okunur">`;
  items.forEach((it, i) => { const h = (H - Tm - B) * it.v / ym; g += `<rect class="bar-k" tabindex="0" role="img" aria-label="${esc(it.k)}: ${fmt(it.v, 2)} %" x="${(Lm + i * bw + 2).toFixed(1)}" y="${(H - B - h).toFixed(1)}" width="${(bw - 4).toFixed(1)}" height="${h.toFixed(1)}" fill="#4E6267" rx="1.5"><title>${esc(it.k)}: ${fmt(it.v, 2)} %</title></rect><text x="${(Lm + i * bw + bw / 2).toFixed(1)}" y="${H - B + 13}" font-size="10" text-anchor="middle" fill="#7C8C8F" font-family="Consolas,monospace">${esc(it.k)}</text>`; });
  return g + `<text x="${Lm - 4}" y="${Tm + 8}" font-size="10" text-anchor="end" fill="#7C8C8F">${fmt(ym, 1)}</text></svg>`;
}

/* ---------------------------------------------------------------- inspector */
function renderInsp() {
  const el = $("#insp"), d = doc(); if (!el || !d) return;
  const tabs = [["sel", "Seçim"], ["tool", "Araç"], ["doc", "Belge"]];
  el.innerHTML = `<div class="insp-tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" data-it="${k}" aria-selected="${S.inspTab === k}">${l}</button>`).join("")}</div><div id="insp-body"></div>`;
  $$("[data-it]", el).forEach(b => b.onclick = () => { S.inspTab = b.dataset.it; save(); renderInsp(); });
  const body = $("#insp-body");
  if (S.inspTab === "sel") body.innerHTML = inspSel(d);
  else if (S.inspTab === "tool") body.innerHTML = inspTool(d);
  else body.innerHTML = inspDoc(d);
  bindInsp(body, d);
  renderPosPanel();
}
function inspSel(d) {
  const s = S.sel, G = S.mode === "guided", dna = d.type === "dna";
  let h = `<section id="pos-panel"></section>`;
  if (s) {
    const sub = d.seq.slice(s[0], s[1]), comp = T.composition(sub);
    const top = Object.entries(comp).sort((a, b) => b[1] - a[1]);
    const gc = dna ? ((comp.G || 0) + (comp.C || 0)) / sub.length * 100 : null;
    h += `<section><h3>Seçim</h3><dl class="kv"><dt>aralık</dt><dd>${s[0] + 1}–${s[1]}</dd><dt>uzunluk</dt><dd>${sub.length} ${dna ? "nt" : "aa"}</dd>${dna ? `<dt>GC</dt><dd>${fmt(gc, 1)} %</dd>` : ""}</dl>
      <div class="mono" style="font-size:11.5px;margin-top:8px;color:var(--ink-2);line-height:1.6">${top.slice(0, dna ? 8 : 20).map(([k, v]) => `${esc(k)}<span class="muted">${v}</span>`).join(" ")}</div>
      <div class="muted" style="font-size:11px;margin-top:4px">Sayım istemci tarafında yapılır; fizikokimyasal değerler için Analiz'i çalıştırın.</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:10px">${dna ? `<button class="btn sm" data-sop="transform">Dönüştür</button>` : PROTEIN_TOOLS.map(t => `<button class="btn sm" data-srun="${t}">${esc(TOOL_UI[t].verb)}</button>`).join("")}
        <button class="btn sm" data-sop="align">Karşılaştır</button><button class="btn sm" data-sop="slice">Kırp</button><button class="btn sm" data-spin>Kanvas</button></div></section>`;
  } else h += `<section><h3>Seçim yok</h3><div class="${G ? "hint" : "muted"}" style="font-size:12px">${G ? "Harflerin üzerinde sürükleyerek bir bölge seçin. Klavye: ok tuşları gezinir, Shift+ok seçer, Ctrl+A tümünü seçer, Enter eylem çubuğunu açar." : "Sürükle · Shift+ok · Ctrl+A · Enter"}</div></section>`;
  const tr = tracksFor(d);
  h += `<section><h3>Lejant</h3>${S.colors === "class" ? (dna ? `<div class="legend"><span><i style="background:#2F7D4F"></i>A</span><span><i style="background:#B4412F"></i>T</span><span><i style="background:#8C5A14"></i>G</span><span><i style="background:#2B62C4"></i>C</span></div>` :
    `<div class="legend"><span><i style="background:#8C5A14"></i>hidrofobik AVLIM</span><span><i style="background:var(--d-aro)"></i>aromatik FWY</span><span><i style="background:var(--d-pos)"></i>pozitif KRH</span><span><i style="background:var(--d-neg)"></i>negatif DE</span><span><i style="background:#3C7A4A"></i>polar STNQC</span><span><i style="background:#7C8C8F"></i>GP / diğer</span></div>
     <div class="muted" style="font-size:11px;margin-top:4px">Harf renkleri yalnızca görsel gruplamadır (sabit tablo), hesaplanmış sonuç değildir.</div>`) : `<div class="muted" style="font-size:12px">Harf renklendirmesi kapalı.</div>`}
    ${tr ? `<div class="label" style="margin-top:10px">İzler · EMBOSS pepinfo</div>
      <div class="legend" style="margin-top:4px"><span><i style="background:linear-gradient(90deg,var(--d-hphil),var(--d-mid),var(--d-hphob))"></i>hidropati −3 … +3, uçlarda doygun (Kyte-Doolittle, pencere ${esc(tr.window)})</span>
      <span><i style="background:var(--d-pos)"></i>+ yüklü</span><span><i style="background:var(--d-neg)"></i>− yüklü</span><span><i style="background:var(--d-aro)"></i>aromatik</span></div>
      <div class="muted" style="font-size:11px;margin-top:4px">Pencerenin sığmadığı uç konumlar EMBOSS çıktısında 0 olarak yazılır ve nötr görünür.</div>` :
      d.trackJob ? `<div class="muted" style="font-size:12px;margin-top:8px">Önceki sürüme ait tarama izleri gizlendi (v${d.trackJob.ver}). Yeniden taramak için Tara.</div>` : ""}</section>`;
  return h;
}
function renderPosPanel() {
  const el = $("#pos-panel"), d = doc(); if (!el || !d) return;
  const i = HOVER !== null ? HOVER : S.sel ? S.sel[0] : S.caret;
  if (i === null || i === undefined || i >= d.seq.length) { el.innerHTML = ""; return; }
  const c = d.seq[i], tr = tracksFor(d);
  el.innerHTML = `<h3>${HOVER !== null ? "Üzerindeki konum" : "Konum"}</h3><dl class="kv"><dt>konum</dt><dd>${i + 1}</dd><dt>${d.type === "dna" ? "baz" : "kalıntı"}</dt><dd>${esc(c)} · ${esc((d.type === "dna" ? NT_NAME : AA_NAME)[c] || "?")}</dd>
    ${tr && tr.kd[i] !== undefined ? `<dt>hidropati</dt><dd>${fmt(tr.kd[i], 3)}</dd>` : ""}
    ${tr ? Object.entries(tr.raw).filter(([, m]) => m[i] === 1).map(([k]) => `<dt>sınıf</dt><dd style="font-family:var(--ui)">${esc(k.replace(" residues", ""))}</dd>`).join("") : ""}</dl>`;
}
function paramField(t, p, G, q) {
  const v = P(t.id)[p.name] ?? p.default;
  const id = `pp-${p.name}`;
  const lab = q ? esc(q.ask) : G ? esc(t.guided?.params?.[p.name]?.text || p.label) : `${esc(p.label)} <span class="mono muted">-${esc(p.name)}</span>`;
  let ctl;
  if (p.type === "boolean") ctl = `<select id="${id}" data-pp="${p.name}"><option value="true" ${v ? "selected" : ""}>Evet</option><option value="false" ${!v ? "selected" : ""}>Hayır</option></select>`;
  else if (p.type === "choice") ctl = `<select id="${id}" data-pp="${p.name}">${p.choices.map(c => `<option value="${esc(c[0])}" ${String(v) === String(c[0]) ? "selected" : ""}>${esc(c[1])}</option>`).join("")}</select>`;
  else ctl = `<input id="${id}" data-pp="${p.name}" value="${esc(v ?? "")}" ${["integer", "float"].includes(p.type) ? 'inputmode="decimal"' : ""}>`;
  const range = [p.minimum != null ? `≥ ${p.minimum}` : "", p.maximum != null ? `≤ ${p.maximum}` : ""].filter(Boolean).join(", ");
  return `<div class="field"><label for="${id}">${lab}</label>${ctl}<div class="note">${q ? esc(q.why) : G ? "" : `varsayılan ${esc(p.default ?? "–")}${range ? " · " + range : ""}${p.unsupported.length ? ` · ACD notu: ${esc(p.unsupported.join("; "))}` : ""}`}</div></div>`;
}
function inspTool(d) {
  const G = S.mode === "guided", dna = d.type === "dna";
  const avail = TOOLS.filter(t => !dna || PAIR_TOOLS.includes(t.id));
  if (!avail.find(t => t.id === S.tool)) S.tool = avail[0].id;
  const t = tool(S.tool);
  let h = `<section><div class="field"><label for="tool-pick">Araç</label><select id="tool-pick">${TOOLS.map(x => `<option value="${x.id}" ${x.id === t.id ? "selected" : ""} ${dna && !PAIR_TOOLS.includes(x.id) ? "disabled" : ""}>${esc(TOOL_UI[x.id].short)} · ${esc(x.name)}${dna && !PAIR_TOOLS.includes(x.id) ? " (DNA: desteklenmiyor)" : ""}</option>`).join("")}</select></div>
    <div style="font-size:12.5px">${esc(G ? (t.guided?.summary || t.purpose) : t.purpose)}</div>
    <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:8px"><span class="chip st-done" title="${esc(t.status.reference_note)}">EMBOSS ${esc(t.version)} referans</span><span class="chip st-unsupported" title="${esc(t.status.independent_impl)}">bağımsız uygulama yok</span></div></section><section>`;
  const params = t.params.filter(p => !["sequence", "output", "graph"].includes(p.type));
  if (G) {
    const qs = t.guided?.questions || [];
    h += qs.length ? qs.map(q => { const p = t.params.find(x => x.name === q.param); return p ? paramField(t, p, true, q) : ""; }).join("") : `<div class="muted" style="font-size:12px">Bu analiz için varsayılan değerler uygundur.</div>`;
    h += `<div class="muted" style="font-size:11.5px;margin-top:4px">Tüm parametreler Uzman modunda; aynı değerler iki modda da geçerlidir.</div>`;
  } else {
    const names = { parameter: "zorunlu", standard: "standart", additional: "ek", advanced: "gelişmiş" };
    for (const lv of ["parameter", "standard", "additional", "advanced"]) {
      const ps = params.filter(p => p.level === lv);
      if (ps.length) h += `<div class="label lvl">${names[lv]}</div>` + ps.map(p => paramField(t, p, false)).join("");
    }
    h += `<button class="btn sm ghost" id="pp-reset">Varsayılanlara dön</button>`;
  }
  const pair = PAIR_TOOLS.includes(t.id);
  h += `</section><section><div class="label" style="margin-bottom:6px">Çalıştır</div><div style="display:flex;gap:6px;flex-wrap:wrap">
    ${pair ? `<button class="btn sm primary" data-sop="align">Karşılaştırma aç…</button>` : `<button class="btn sm primary" data-trun="all">Tüm dizi</button><button class="btn sm" data-trun="sel" ${S.sel ? "" : "disabled"}>Seçim${S.sel ? ` ${S.sel[0] + 1}–${S.sel[1]}` : ""}</button>`}</div></section>`;
  return h;
}
function inspDoc(d) {
  const kids = S.order.filter(id => S.docs[id] && S.docs[id].parent && S.docs[id].parent.startsWith(d.name + " v"));
  return `<section><div class="field"><label for="doc-name">Ad</label><input id="doc-name" value="${esc(d.name)}"></div>
    <div class="field"><label for="doc-type">Tür</label><select id="doc-type"><option value="protein" ${d.type === "protein" ? "selected" : ""}>Protein</option><option value="dna" ${d.type === "dna" ? "selected" : ""}>DNA</option></select>
    <div class="note">Otomatik algılandı; yalnızca yanlışsa değiştirin.</div></div>
    <dl class="kv"><dt>uzunluk</dt><dd>${d.seq.length}</dd><dt>sürüm</dt><dd>${d.ver}</dd><dt>kaynak</dt><dd style="font-family:var(--ui);white-space:normal">${esc(d.source || "–")}</dd>${d.parent ? `<dt>türetildi</dt><dd style="font-family:var(--ui)">${esc(d.parent)}</dd>` : ""}</dl></section>
    <section><h3>Sürüm geçmişi</h3>${d.history.length ? `<ol style="margin:0;padding-left:18px;font-size:12.5px">${d.history.map(h => `<li>v${h.ver} → ${esc(h.note)} <span class="muted">(${h.seq.length})</span></li>`).join("")}<li><b>v${d.ver}</b> (geçerli, ${d.seq.length})</li></ol>` : `<div class="muted" style="font-size:12px">Düzenleme yok; özgün dizi.</div>`}
    ${kids.length ? `<div class="label" style="margin-top:10px">Türetilen belgeler</div>${kids.map(id => `<div style="font-size:12.5px">${esc(S.docs[id].name)}</div>`).join("")}` : ""}</section>
    <section><button class="btn sm" id="doc-close">Belgeyi kapat</button> <span class="muted" style="font-size:11.5px">Analiz kayıtları sunucuda kalır.</span></section>`;
}
function bindInsp(body, d) {
  $$("[data-srun]", body).forEach(b => b.onclick = () => runAnalysis(b.dataset.srun, S.sel));
  $$("[data-sop]", body).forEach(b => b.onclick = () => startOp(b.dataset.sop, !S.sel));
  $$("[data-spin]", body).forEach(b => b.onclick = () => pinSeq(S.sel, b));
  $$("[data-trun]", body).forEach(b => b.onclick = () => runAnalysis(S.tool, b.dataset.trun === "sel" ? S.sel : null));
  $("#tool-pick", body) && ($("#tool-pick", body).onchange = e => { S.tool = e.target.value; save(); renderInsp(); });
  $$("[data-pp]", body).forEach(el => el.onchange = () => {
    const t = tool(S.tool), p = t.params.find(x => x.name === el.dataset.pp);
    let v = el.value; if (p.type === "boolean") v = v === "true";
    if (String(v) === String(p.default)) delete P(t.id)[p.name]; else P(t.id)[p.name] = v;
    save();
  });
  $("#pp-reset", body) && ($("#pp-reset", body).onclick = () => { S.params[S.tool] = {}; save(); renderInsp(); });
  $("#doc-name", body) && ($("#doc-name", body).onchange = e => { d.name = e.target.value.trim().slice(0, 60) || d.name; save(); renderRail(); renderHead(); });
  $("#doc-type", body) && ($("#doc-type", body).onchange = e => { const bad = T.invalidChars(d.seq, e.target.value); if (bad.length) { toast(`${e.target.value === "dna" ? "DNA" : "Protein"} alfabesinde olmayan karakterler: ${bad.join("")}`); e.target.value = d.type; return; } d.type = e.target.value; save(); renderWB(); renderRail(); });
  $("#doc-close", body) && ($("#doc-close", body).onclick = () => { exitFocus(true); delete S.docs[d.id]; S.order = S.order.filter(x => x !== d.id); S.active = S.order[0] || null; S.sel = null; if (!S.active) S.view = "launcher"; save(); render(); });
}

/* ---------------------------------------------------------------- research canvas */
function renderCanvas() {
  const el = $("#cvpane"); if (!el) return;
  const C = S.canvas;
  el.innerHTML = `<div class="cv-surface" id="cvs"><div class="cv-world" id="cvw" style="transform:translate(${C.pan.x}px,${C.pan.y}px)">
      <svg class="cv-links" id="cvl" width="1" height="1"></svg>${C.items.map(cardHtml).join("")}</div></div>
    ${C.items.length ? "" : `<div class="cv-empty"><div><b style="color:var(--ink-2)">Araştırma Kanvası</b><br>Tezgâhta bir bölge ya da sonuç için “Kanvasa ekle/sabitle”yi kullanın.<br>Nesneler hesaplamayı yeniden çalıştırmadan buraya taşınır; çift tıklayınca tezgâhta odaklanır.</div></div>`}
    <div class="cv-bar"><span class="title">Kanvas</span><button class="btn sm" id="cv-note">+ Gözlem</button>
      <button class="btn sm" id="cv-link" aria-pressed="${LINKMODE}">${LINKMODE ? (LINKFROM ? "Hedef kartı seçin…" : "Kaynak kartı seçin…") : "Kavramsal bağ"}</button>
      <button class="btn sm ghost" id="cv-center">Ortala</button><span style="flex:1"></span><button class="btn sm ghost" id="cv-close" aria-label="Kanvası kapat">Kapat</button></div>
    <div class="cv-legend"><span><svg viewBox="0 0 26 8"><path d="M1 4H25" stroke="#4E6267" stroke-width="1.6"/></svg> veri akışı (analizin girdisi)</span><span><svg viewBox="0 0 26 8"><path d="M1 4H25" stroke="#8B9AC4" stroke-width="1.6" stroke-dasharray="5 4"/></svg> kavramsal ilişki (sizin)</span></div>`;
  drawLinks(); bindCanvas(); syncCanvasSelection();
}
function cardHtml(it) {
  const d = S.docs[it.docId];
  let inner = "", kind = "", title = esc(it.title);
  if (it.kind === "seq") {
    kind = "Dizi";
    const stale = d && d.ver !== it.ver;
    inner = `<div class="seqp">${esc(it.preview)}${it.len > 60 ? "…" : ""}</div><dl class="kv"><dt>uzunluk</dt><dd>${it.len}</dd><dt>sürüm</dt><dd>v${it.ver}${stale ? " (eski)" : ""}</dd></dl>`;
  } else if (it.kind === "result") {
    kind = TOOL_UI[it.tool]?.short || it.tool;
    inner = `<dl class="kv">${it.summary.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl><div class="muted" style="font-size:11px;margin-top:4px">${esc(it.src)}</div>`;
  } else { kind = "Gözlem"; inner = `<textarea data-note="${it.id}" placeholder="Gözleminizi yazın…" aria-label="Gözlem metni">${esc(it.note || "")}</textarea>`; }
  return `<div class="cv-card ${LINKMODE ? "linking" : ""} ${it.enter ? "enter" : ""}" id="cv-${it.id}" data-cv="${it.id}" style="left:${it.x}px;top:${it.y}px" tabindex="0" aria-label="${esc(kind)}: ${title}">
    <div class="h"><span class="kind">${esc(kind)}</span><b>${title}</b><button class="x" data-del="${it.id}" aria-label="Kaldır">×</button></div>${inner}</div>`;
}
function dataLinks() {
  const C = S.canvas, out = [];
  for (const r of C.items.filter(i => i.kind === "result")) {
    for (const s of C.items.filter(i => i.kind === "seq")) {
      const fromA = s.docId === r.docId && s.ver === r.ver, fromB = r.partner && s.docId === r.partner.docId && s.ver === r.partner.ver;
      if (!(fromA || fromB)) continue;
      const reg = fromA ? r.region : r.partner.region;
      // a data link means: this sequence (or a superset of the analysed region) was the job's input
      const covers = !s.region || (reg && s.region[0] <= reg[0] && s.region[1] >= reg[1]);
      if (covers) out.push({ from: s.id, to: r.id, kind: "data" });
    }
  }
  return out;
}
function drawLinks() {
  const svg = $("#cvl"); if (!svg) return;
  const pos = id => { const e = $(`#cv-${id}`); return e ? { x: e.offsetLeft, y: e.offsetTop, w: e.offsetWidth, h: e.offsetHeight } : null; };
  let h = "";
  for (const l of [...dataLinks(), ...S.canvas.links.map(x => ({ ...x, kind: "concept" }))]) {
    const a = pos(l.from), b = pos(l.to); if (!a || !b) continue;
    const acx = a.x + a.w / 2, acy = a.y + a.h / 2, bcx = b.x + b.w / 2, bcy = b.y + b.h / 2;
    let sx, sy, ex, ey, d;
    if (Math.abs(bcx - acx) > Math.abs(bcy - acy) * 1.2) {        // side by side: edge to edge, horizontal curve
      const right = bcx > acx;
      sx = right ? a.x + a.w : a.x; ex = right ? b.x : b.x + b.w; sy = acy; ey = bcy;
      const k = Math.max(30, Math.abs(ex - sx) / 2) * (right ? 1 : -1);
      d = `M${sx},${sy} C${sx + k},${sy} ${ex - k},${ey} ${ex},${ey}`;
    } else {                                                       // stacked: bottom/top, vertical curve
      const down = bcy > acy;
      sx = acx; ex = bcx; sy = down ? a.y + a.h : a.y; ey = down ? b.y : b.y + b.h;
      const k = Math.max(24, Math.abs(ey - sy) / 2) * (down ? 1 : -1);
      d = `M${sx},${sy} C${sx},${sy + k} ${ex},${ey - k} ${ex},${ey}`;
    }
    h += `<path class="${l.kind}" d="${d}"/>`;
    const ax = sx, ay = sy, bx = ex, by = ey;
    if (l.kind === "concept") h += `<text x="${(ax + bx) / 2}" y="${(ay + by) / 2 - 5}" text-anchor="middle" style="pointer-events:auto;cursor:pointer" data-unlink="${l.id}">kavramsal ×</text>`;
  }
  svg.innerHTML = h;
  $$("[data-unlink]", svg).forEach(t => t.onclick = () => { S.canvas.links = S.canvas.links.filter(x => x.id !== t.dataset.unlink); save(); drawLinks(); });
}
function nextSpot() {
  const n = S.canvas.items.length, cv = $("#cvpane");
  const cols = Math.max(1, Math.floor(((cv?.clientWidth || 600) - 40) / 296));
  return { x: 20 + (n % cols) * 296 - S.canvas.pan.x + 30, y: 30 + Math.floor(n / cols) * 190 - S.canvas.pan.y + 64 };
}
function ensureCanvas() {
  if (!S.canvas.open || (isNarrow() && S.pane !== "cv")) {
    S.canvas.open = true;
    if (isNarrow()) { S.pane = "cv"; }
    save(); keepSeqAnchor(render); return true;
  }
  return false;
}
function addCanvasItem(it, fromEl) {
  const srcRect = fromEl ? fromEl.getBoundingClientRect() : null;
  const reopened = ensureCanvas();
  Object.assign(it, nextSpot(), { id: uid("c"), enter: true });
  S.canvas.items.push(it); save();
  renderCanvas();
  delete it.enter;
  const card = $(`#cv-${it.id}`);
  if (srcRect && card && !reduced() && !isNarrow()) connectFly(srcRect, card);
  card?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  toast(reopened ? "Kanvas açıldı ve nesne eklendi." : "Kanvasa eklendi.");
}
function connectFly(from, card) {
  // CONNECT: a ghost of the source travels to the new canvas object (transform + opacity only)
  const to = card.getBoundingClientRect();
  const g = document.createElement("div");
  g.className = "flyghost";
  Object.assign(g.style, { left: from.left + "px", top: from.top + "px", width: from.width + "px", height: Math.min(from.height, 220) + "px" });
  document.body.appendChild(g);
  card.style.opacity = "0";
  requestAnimationFrame(() => requestAnimationFrame(() => {
    g.style.transform = `translate(${to.left - from.left}px,${to.top - from.top}px) scale(${to.width / from.width},${to.height / Math.min(from.height, 220)})`;
    g.style.opacity = ".15";
  }));
  setTimeout(() => { g.remove(); card.style.opacity = ""; card.classList.add("enter"); }, 430);
}
function pinSeq(region, fromEl) {
  const d = doc(); if (!d) return;
  const [a, b] = region || [0, d.seq.length];
  const src = fromEl || (region && $(`#rows i[data-i="${a}"]`)?.closest(".srow")) || $("#ed");
  addCanvasItem({ kind: "seq", docId: d.id, ver: d.ver, region: region ? [a, b] : null, title: `${d.name}${region ? ` ${a + 1}–${b}` : ""}`,
    preview: d.seq.slice(a, Math.min(b, a + 60)), len: b - a }, src);
}
function summaryOf(ref) {
  const j = JD[ref.id], R = j.results, n = ref.tool.split(".")[1];
  if (n === "pepstats") return [["MW (Da)", fmt(R[0].molecular_weight, 2)], ["pI", fmt(R[0].isoelectric_point, 2)], ["yük", fmt(R[0].charge, 1)]];
  if (n === "iep") return [["pI", fmt(R[0].isoelectric_point, 3)]];
  if (n === "pepinfo") { const kd = Object.values(j.graphs).find(g => /Kyte/i.test(g.title)); const ys = kd ? kd.points.map(p => p[1]) : [0]; return [["KD maks", fmt(Math.max(...ys), 2)], ["KD min", fmt(Math.min(...ys), 2)]]; }
  return [["kimlik", `%${fmt(R[0].identity_pct, 1)}`], ["benzerlik", `%${fmt(R[0].similarity_pct, 1)}`], ["skor", fmt(R[0].score, 1)]];
}
function pinResult(jobId, fromEl) {
  const ref = S.jobs.find(j => j.id === jobId);
  if (!ref || JD[jobId]?.status !== "done") return toast("Yalnızca tamamlanmış sonuçlar sabitlenebilir.");
  if (S.canvas.items.some(i => i.jobId === jobId)) { ensureCanvas(); return toast("Bu sonuç zaten kanvasta."); }
  addCanvasItem({ kind: "result", jobId, tool: ref.tool, docId: ref.docId, ver: ref.ver, region: ref.region, partner: ref.partner,
    title: `${TOOL_UI[ref.tool].short}`, src: srcLabel(ref), summary: summaryOf(ref) }, fromEl);
}
function bindCanvas() {
  const surf = $("#cvs"), C = S.canvas; if (!surf) return;
  $("#cv-close").onclick = () => { C.open = false; S.pane = "wb"; save(); render(); };
  $("#cv-center").onclick = () => { C.pan = { x: 30, y: 64 }; save(); renderCanvas(); };
  $("#cv-note").onclick = e => addCanvasItem({ kind: "note", title: "Gözlem", note: "" }, null);
  $("#cv-link").onclick = () => { LINKMODE = !LINKMODE; LINKFROM = null; renderCanvas(); };
  $$("[data-note]").forEach(t => { t.oninput = () => { const it = C.items.find(i => i.id === t.dataset.note); it.note = t.value; save(); }; t.onpointerdown = e => e.stopPropagation(); });
  $$("[data-del]").forEach(b => b.onclick = e => { e.stopPropagation(); const id = b.dataset.del; C.items = C.items.filter(i => i.id !== id); C.links = C.links.filter(l => l.from !== id && l.to !== id); save(); renderCanvas(); });
  // pan (background) and drag (card header)
  let drag = null;
  surf.onpointerdown = e => {
    const card = e.target.closest(".cv-card");
    if (e.target.closest("button,textarea")) return;
    if (card) {
      const it = C.items.find(i => i.id === card.dataset.cv);
      if (LINKMODE) { linkPick(it.id); return; }
      selectCard(it);
      if (!e.target.closest(".h")) return;
      drag = { kind: "card", it, card, sx: e.clientX, sy: e.clientY, x0: it.x, y0: it.y };
    } else drag = { kind: "pan", sx: e.clientX, sy: e.clientY, x0: C.pan.x, y0: C.pan.y };
    surf.setPointerCapture(e.pointerId); surf.classList.toggle("panning", drag.kind === "pan");
  };
  surf.onpointermove = e => {
    if (!drag) return;
    const dx = e.clientX - drag.sx, dy = e.clientY - drag.sy;
    if (drag.kind === "pan") { C.pan = { x: drag.x0 + dx, y: drag.y0 + dy }; $("#cvw").style.transform = `translate(${C.pan.x}px,${C.pan.y}px)`; }
    else { drag.it.x = Math.round(drag.x0 + dx); drag.it.y = Math.round(drag.y0 + dy); drag.card.style.left = drag.it.x + "px"; drag.card.style.top = drag.it.y + "px"; drawLinks(); }
  };
  surf.onpointerup = () => { if (drag) { drag = null; surf.classList.remove("panning"); save(); } };
  surf.ondblclick = e => { const card = e.target.closest(".cv-card"); if (card && !e.target.closest("textarea")) focusFromCard(C.items.find(i => i.id === card.dataset.cv)); };
  $$(".cv-card").forEach(c => c.onkeydown = e => { if (e.key === "Enter") focusFromCard(C.items.find(i => i.id === c.dataset.cv)); });
}
function linkPick(id) {
  if (!LINKFROM) { LINKFROM = id; renderCanvas(); $(`#cv-${id}`)?.classList.add("sel"); return; }
  if (LINKFROM !== id && !S.canvas.links.some(l => (l.from === LINKFROM && l.to === id) || (l.from === id && l.to === LINKFROM)))
    S.canvas.links.push({ id: uid("l"), from: LINKFROM, to: id });
  LINKFROM = null; LINKMODE = false; save(); renderCanvas(); toast("Kavramsal bağ eklendi (hesaplama bağımlılığı değildir).");
}
function selectCard(it) {
  $$(".cv-card.sel").forEach(c => c.classList.remove("sel"));
  $(`#cv-${it.id}`)?.classList.add("sel");
  // selection sync: a card with a valid mapping selects its region in the workbench (same doc + same version)
  const d = S.docs[it.docId];
  if (!d || it.kind === "note") return;
  if (d.ver !== it.ver) return;
  if (S.active !== d.id) return;
  if (it.region) { S.sel = [...it.region]; S.caret = it.region[0]; scrollToIndex(it.region[0]); paintRows(); renderInsp(); updateReadout(); positionCtx(); }
}
function focusFromCard(it) {
  if (!it || it.kind === "note") return;
  const d = S.docs[it.docId];
  if (!d) return toast("Kaynak belge kapatılmış.");
  if (d.ver !== it.ver) toast(`Bu nesne v${it.ver} sürümüne ait; belge şu an v${d.ver}. Konumlar eşlenmedi.`);
  exitFocus(true);
  S.active = d.id; S.view = "workbench"; if (isNarrow()) S.pane = "wb";
  S.sel = d.ver === it.ver && it.region ? [...it.region] : null;
  save(); render();
  if (S.sel) { scrollToIndex(S.sel[0]); paintRows(); positionCtx(); }
  if (it.jobId) setTimeout(() => { const c = $(`#rc-${it.jobId}`); if (c) { c.scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "center" }); c.classList.remove("flash"); void c.offsetWidth; c.classList.add("flash"); } }, 60);
}
function syncCanvasSelection() {
  const d = doc(), s = S.sel;
  for (const it of S.canvas.items) {
    const el = $(`#cv-${it.id}`); if (!el) continue;
    const on = !!(d && s && it.docId === d.id && it.ver === d.ver && it.kind !== "note" &&
      (!it.region || (it.region[0] < s[1] && it.region[1] > s[0])));
    el.classList.toggle("sync", on);
  }
}
function bindDivider() {
  const dv = $("#divider"), sp = $("#split"); if (!dv) return;
  const set = r => { S.canvas.ratio = clamp(r, 0.3, 0.78); sp.style.setProperty("--wb", S.canvas.ratio + "fr"); sp.style.setProperty("--cv", (1 - S.canvas.ratio) + "fr"); };
  dv.onpointerdown = e => { dv.setPointerCapture(e.pointerId); dv.classList.add("drag"); };
  dv.onpointermove = e => { if (!dv.classList.contains("drag")) return; const r = sp.getBoundingClientRect(); set((e.clientX - r.left) / r.width); };
  dv.onpointerup = () => { dv.classList.remove("drag"); save(); drawLinks(); };
  dv.onkeydown = e => { if (e.key === "ArrowLeft") set(S.canvas.ratio - 0.03); if (e.key === "ArrowRight") set(S.canvas.ratio + 0.03); save(); };
}

/* ---------------------------------------------------------------- command palette */
function commands() {
  const d = doc(), wb = S.view === "workbench" && d, prot = d && d.type === "protein", dna = d && d.type === "dna";
  const need = c => c ? null : "önce bir belge açın";
  return [
    { l: "Başlangıç ekranı", run: () => nav("launcher") },
    { l: "Tezgâh", off: need(d), run: () => nav("workbench") },
    { l: S.canvas.open ? "Kanvası kapat" : "Kanvası aç", off: need(d), run: () => nav("canvas") },
    { l: "Uzman moduna geç", off: S.mode === "expert" ? "zaten Uzman" : null, run: () => { S.mode = "expert"; save(); render(); } },
    { l: "Rehberli moda geç", off: S.mode === "guided" ? "zaten Rehberli" : null, run: () => { S.mode = "guided"; save(); render(); } },
    ...PROTEIN_TOOLS.map(t => ({ l: `${TOOL_UI[t].short} · ${S.sel ? "seçim" : "tüm dizi"}`, k: t.split(".")[1], off: !wb ? "belge yok" : !prot ? "DNA için desteklenmiyor" : null, run: () => t === "emboss.pepinfo" ? startOp("scan", !S.sel) : runAnalysis(t, S.sel) })),
    { l: "Karşılaştır (needle / water)", k: "A", off: need(wb), run: () => startOp("align", !S.sel) },
    { l: "Ters tamamlayıcı / çeviri", k: "X", off: !wb ? "belge yok" : !dna ? "yalnızca DNA" : null, run: () => startOp("transform", !S.sel) },
    { l: "Kırp (canlı önizleme)", k: "T", off: !wb ? "belge yok" : null, run: () => startOp("slice") },
    { l: "Seçimi kanvasa ekle", k: "P", off: !wb ? "belge yok" : !S.sel ? "seçim yok" : null, run: () => pinSeq(S.sel) },
    { l: "Geri al", k: "Ctrl Z", off: !d || !d.history.length ? "düzenleme yok" : null, run: undo },
    { l: "Tümünü seç", k: "Ctrl A", off: need(wb), run: () => { S.sel = [0, d.seq.length]; paintRows(); onSelChange(); } },
    { l: "Klasik arayüzü aç", run: () => { location.href = "/classic"; } },
    ...(typeof nextCommands === "function" ? nextCommands() : []),
    ...(typeof nativeCommands === "function" ? nativeCommands() : []),
    ...(typeof protocolCommands === "function" ? protocolCommands() : []),
    ...(typeof inventoryCommands === "function" ? inventoryCommands() : []),
    ...(typeof codonCommands === "function" ? codonCommands() : []),
    ...(typeof primerqcCommands === "function" ? primerqcCommands() : []),
    ...(typeof mutagenesisCommands === "function" ? mutagenesisCommands() : []),
    ...(typeof sangerCommands === "function" ? sangerCommands() : []),
    ...(typeof assemblyCommands === "function" ? assemblyCommands() : []),
    ...(typeof msaCommands === "function" ? msaCommands() : []),
    ...(typeof blastCommands === "function" ? blastCommands() : []),
    ...(typeof accessionCommands === "function" ? accessionCommands() : []),
  ];
}
function openPalette() {
  if ($(".pal-back")) return;
  const back = document.createElement("div");
  back.className = "pal-back";
  back.innerHTML = `<div class="pal" role="dialog" aria-label="Komutlar"><input id="pal-q" placeholder="Komut ya da araç ara…" aria-label="Komut ara" autocomplete="off"><ul id="pal-l" role="listbox"></ul></div>`;
  document.body.appendChild(back);
  let idx = 0, list = [];
  const draw = () => {
    const q = $("#pal-q").value.toLowerCase();
    list = commands().filter(c => (c.l + " " + (c.k || "")).toLowerCase().includes(q));
    idx = clamp(idx, 0, list.length - 1);
    $("#pal-l").innerHTML = list.map((c, i) => `<li role="option" data-i="${i}" aria-selected="${i === idx}" class="${c.off ? "off" : ""}">${esc(c.l)}${c.k ? ` <kbd>${esc(c.k)}</kbd>` : ""}<span class="why">${c.off ? "desteklenmiyor: " + esc(c.off) : ""}</span></li>`).join("");
    $$("#pal-l li").forEach(li => li.onclick = () => pick(+li.dataset.i));
  };
  const close = () => back.remove();
  const pick = i => { const c = list[i]; if (!c || c.off) return; close(); c.run(); };
  back.onclick = e => { if (e.target === back) close(); };
  $("#pal-q").oninput = () => { idx = 0; draw(); };
  $("#pal-q").onkeydown = e => {
    if (e.key === "ArrowDown") { e.preventDefault(); idx++; draw(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); idx--; draw(); }
    else if (e.key === "Enter") { e.preventDefault(); pick(idx); }
    else if (e.key === "Escape") close();
  };
  draw(); $("#pal-q").focus();
}

/* ---------------------------------------------------------------- misc */
function toast(msg, actLabel, act) {
  $$(".toast").forEach(t => t.remove());
  const t = document.createElement("div");
  t.className = "toast"; t.setAttribute("role", "status");
  t.innerHTML = `<span>${esc(msg)}</span>${actLabel ? `<button>${esc(actLabel)}</button>` : ""}`;
  if (actLabel) t.querySelector("button").onclick = () => { t.remove(); act(); };
  document.body.appendChild(t);
  setTimeout(() => t.remove(), actLabel ? 6000 : 3200);
}
function download(name, text, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name.replace(/[^\w.-]/g, "_"); a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
document.addEventListener("keydown", e => {
  const typing = e.target.closest && e.target.closest("input,textarea,select");
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); return; }
  if (typing) return;
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && S.view === "workbench") { e.preventDefault(); undo(); return; }
  if (e.key === "Escape") { if (LINKMODE) { LINKMODE = false; LINKFROM = null; renderCanvas(); } else if (F.op) exitFocus(); }
});
// bar charts: the focused / hovered bar is read out under the chart (name + value), keyboard included
for (const ev of ["focusin", "mouseover"]) document.addEventListener(ev, e => {
  const b = e.target.closest && e.target.closest(".bar-k"); if (!b) return;
  const out = b.closest(".rcard")?.querySelector(".bar-read"); if (out) out.textContent = b.getAttribute("aria-label");
});
let rzT = null;
addEventListener("resize", () => { clearTimeout(rzT); rzT = setTimeout(() => { if (S.view === "workbench") { renderRail(); positionCtx(); drawLinks(); } }, 120); });

async function init() {
  [TOOLS, EXAMPLES] = await Promise.all([api("/api/tools"), api("/api/examples")]);
  // drop docs/jobs that no longer resolve; re-fetch job payloads (server keeps them on disk)
  S.order = S.order.filter(id => S.docs[id]);
  if (S.active && !S.docs[S.active]) S.active = S.order[0] || null;
  await Promise.all(S.jobs.slice(0, 60).map(async ref => {
    try { const j = await api("/api/jobs/" + ref.id); JD[ref.id] = j; ref.status = j.status; }
    catch (e) { JD[ref.id] = { status: "failed", error: "iş kaydı sunucuda bulunamadı" }; ref.status = "failed"; }
  }));
  for (const d of Object.values(S.docs)) if (d.trackJob) { const ref = S.jobs.find(j => j.id === d.trackJob.jobId); if (ref && JD[ref.id]?.status === "done") buildTracks(ref); }
  render(); poll();
}
init().catch(e => { $("#shell").innerHTML = `<div style="padding:30px" class="err">LocalBench sunucusuna ulaşılamadı: ${esc(e.message)}</div>`; });
