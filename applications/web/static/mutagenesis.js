/* LocalBench — offline site-directed mutagenesis primer design view ("Mutagenez").

   Who computes what:
     - The mutant sequence, the primer pair, both melting temperatures, GC%, flank lengths, mismatch positions,
       the protein consequence and every verification flag come from the engine (native.mutagenesis, standard
       library only) through the normal /api/jobs endpoint, so every run produces a reproducible job plus a
       Biopython cross-checked evidence record. This module applies no edit, designs no primer, translates no
       codon and computes no Tm in the browser: it formats numbers the engine already produced.
     - The primer/template alignment diagrams shown here are the engine's own `diagrams` lines, rendered verbatim.
     - The two melting temperatures are shown side by side on purpose. `tm_nn_c` is thermodynamic
       (nearest-neighbour, Biopython-verified); `tm_vendor_c` is the QuikChange manual's empirical formula and
       is the only scale the familiar ">= 78 °C" rule is defined on. The panel never mixes them.
     - Privacy: only design preferences (edit type, layout, flank, primer length, Tm threshold, salt, strand
       concentrations) are stored in localStorage. Template DNA, the designed primers and the mutant sequence
       stay in memory for this visit only.

   Pure helpers (mgNum, mgStrictNum, mgFasta, mgReady, mgValidateParams, mgTemplateLen, mgSummary, mgDiagram,
   mgEffectClass, mgLoadSequence, mutagenesisCommands) are tested in node: tests/test_mutagenesis_panel.py. */

const MG_KEY = "localbench-mutagenesis-v1";
const MG_SETTING_KEYS = ["edit_type", "position", "new_bases", "delete_len", "method", "min_flank_nt",
                         "max_primer_len", "min_tm_vendor_c", "cds_start", "na_mm", "dnac1_nm", "dnac2_nm"];
const MG_MIN_TEMPLATE = 30;         // mirrors mutagenesis.MIN_TEMPLATE
const MG_MAX_TEMPLATE = 200000;     // mirrors mutagenesis.MAX_TEMPLATE
const MG_MAX_EDIT = 60;             // mirrors mutagenesis.MAX_EDIT_NT

const MG_EDIT_TYPES = {
  substitution: "Baz değişimi (nokta mutasyonu / kodon değişimi)",
  insertion: "Ekleme (insertion)",
  deletion: "Silme (deletion)",
};

const MG_METHODS = {
  auto: "Otomatik (değişimde tam tümleyen, ekleme/silmede kısmi örtüşme)",
  complementary: "Tam tümleyen çift (klasik QuikChange)",
  partial_overlap: "Kısmi örtüşme (Liu & Naismith 2008)",
};

/* Effect strings come from the engine in Turkish; the panel only maps them to a badge colour. */
const MG_EFFECT_BAD = ["anlamsız", "çerçeve kayması"];
const MG_EFFECT_OK = ["sessiz"];

const MG_LIMITS = [
  "İki farklı Tm ölçeği yan yana bildirilir ve birbirini tutmaz. <b>Satıcı Tm'si</b> QuikChange kılavuzunun " +
    "kendi ampirik formülüdür (81,5 + 0,41·%GC − 675/N − %uyumsuzluk) ve yaygın \"≥ 78 °C\" kuralı yalnız bu " +
    "ölçekte tanımlıdır. <b>Yakın-komşu Tm'si</b> primerin gerçekten eşleşen kolunun termodinamik Tm'sidir ve " +
    "tipik olarak birkaç derece daha düşük okunur. Eşik satıcı ölçeğinde uygulanır; termodinamik akıl yürütme " +
    "için yakın-komşu değeri kullanılmalıdır.",
  "Uyumsuz baz termodinamiği modellenmez: Allawi & SantaLucia uyumsuzluk parametreleri ve ilmek/tümsek " +
    "cezaları uygulanmadığı için uyumsuz ya da eklenen bazlar yakın-komşu toplamına katılmaz, puanlanmaz. " +
    "Uzun ya da GC'si düşük bir değişiklik bu sonucun sayısallaştırmadığı kadar kararsızlaştırıcıdır.",
  "Tasarlanan primerlerin ikincil yapısı burada taranmaz. Bu aracın ürettiği uzun ve kendine tümleyen " +
    "primerlerde saç tokası ve dimer çok önemlidir: sipariş etmeden önce çifti <b>Primer QC</b> panelinde tarayın.",
  "Tek konumda tek bir değişiklik planlanır (değişim, ekleme ya da silme). Çok bölgeli mutagenez, doygunluk " +
    "ve dejenere kütüphaneler, kaset değişimi ve megaprimer yöntemleri kapsam dışıdır; tekrar bölgelerinde " +
    "yalnız primerin mutant dizideki geçiş sayısı bildirilir.",
  "Tasarım, yayımlanmış kılavuz ölçütlere (satıcı Tm, GC bandı, 3' GC ucu, yan dizi dengesi, uzunluk) göre " +
    "sıralanan belirlenimci bir aramadır; deneysel olarak doğrulanmış bir tahmin değildir. Uzun ya da GC'si " +
    "yüksek bir plazmitin çoğaltılması polimeraza, uzatma süresine ve DpnI kesimine bağlıdır; bunlar " +
    "modellenmez.",
  "Mutant dizi her koşuda ters edit uygulanarak doğrulanır (kalıbın bayt bayt geri gelmesi gerekir); kol " +
    "Tm'leri Biopython Tm_NN, amino asitler Bio.Seq.translate (NCBI Tablo 1) ile çapraz kontrol edilir.",
];

const MG_REFS = [
  "Papworth, C., Bauer, J. C., Braman, J. & Wright, D. A. (1996). Site-directed mutagenesis in one day with >80% efficiency. Strategies, 9(3), 3–4. (klasik QuikChange yerleşimi)",
  "Liu, H. & Naismith, J. H. (2008). An efficient one-step site-directed deletion, insertion, single and multiple-site plasmid mutagenesis protocol. BMC Biotechnology, 8, 91. doi:10.1186/1472-6750-8-91",
  "Zheng, L., Baumann, U. & Reymond, J.-L. (2004). An efficient one-step site-directed and site-saturation mutagenesis protocol. Nucleic Acids Research, 32(14), e115. doi:10.1093/nar/gnh110",
  "Allawi, H. T. & SantaLucia, J. Jr. (1997). Thermodynamics and NMR of internal G·T mismatches in DNA. Biochemistry, 36(34), 10581–10594. doi:10.1021/bi962590c",
  "SantaLucia, J. Jr. (1998). A unified view of polymer, dumbbell, and oligonucleotide DNA nearest-neighbor thermodynamics. PNAS, 95(4), 1460–1465. doi:10.1073/pnas.95.4.1460",
  "den Dunnen, J. T. et al. (2016). HGVS recommendations for the description of sequence variants. Human Mutation, 37(6), 564–569. doi:10.1002/humu.22981 (değişiklik etiketlerinin biçimi)",
];

const MG = Object.assign({
  sequence: "",
  edit_type: "substitution",
  position: 1,
  new_bases: "",
  delete_len: 1,
  method: "auto",
  min_flank_nt: 12,
  max_primer_len: 45,
  min_tm_vendor_c: 78,
  cds_start: 0,
  na_mm: 50,
  dnac1_nm: 250,
  dnac2_nm: 250,
}, (() => {
  try {
    const raw = JSON.parse(localStorage.getItem(MG_KEY)) || {};
    const safe = {};
    for (const k of MG_SETTING_KEYS) if (k in raw) safe[k] = raw[k];
    return safe;
  } catch (e) { return {}; }
})());

// Never persisted
const MGX = {
  busy: false,
  saving: false,
  runSeq: 0,
  err: null,
  res: null,
  job: null,
  key: "",
  ex: null,
  invList: null,
  fetchingInv: false,
};

function mgEsc(s) {
  return typeof esc === "function"
    ? esc(s)
    : String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
}

function mgSave() {
  try {
    // Only non-sequence preferences go to localStorage (privacy rule: template and primer DNA stay in memory).
    const out = {};
    for (const k of MG_SETTING_KEYS) out[k] = MG[k];
    localStorage.setItem(MG_KEY, JSON.stringify(out));
  } catch (e) { /* storage unavailable: works in memory */ }
}

/* ---------------------------------------------------------------- pure helpers */
function mgNum(v, digits) {
  if (v == null || v === "" || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  const s = typeof digits === "number" ? n.toFixed(digits) : String(n);
  return s.replace(".", ",");
}

function mgStrictNum(v) {
  if (v === "" || v == null || typeof v === "boolean") return NaN;
  if (typeof v === "string" && v.trim() === "") return NaN;
  const n = Number(v);
  return Number.isFinite(n) ? n : NaN;
}

/* Normalise pasted text into a single FASTA record (the engine reads the first record only). */
function mgFasta(text) {
  const t = String(text == null ? "" : text).replace(/\r\n/g, "\n").trim();
  if (!t) return "";
  if (t.startsWith(">")) return t + "\n";
  const seq = t.split("\n").map(x => x.replace(/\s+/g, "").toUpperCase()).filter(Boolean).join("");
  return seq ? ">kalip\n" + seq + "\n" : "";
}

/* Length and alphabet of the first FASTA record, so the panel can refuse bad input before posting. */
function mgTemplateLen(fasta) {
  const text = String(fasta == null ? "" : fasta);
  const out = { name: "", seq: "", len: 0, bad: "" };
  let started = false;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith(">")) {
      if (started) break;                       // second record: the engine ignores it, so we stop here too
      started = true;
      out.name = line.slice(1).trim().split(/\s+/)[0] || "kalip";
      continue;
    }
    out.seq += line.replace(/\s+/g, "").toUpperCase();
  }
  out.len = out.seq.length;
  const bad = out.seq.match(/[^ACGT]/g);
  out.bad = bad ? Array.from(new Set(bad)).sort().join("") : "";
  return out;
}

function mgValidateParams(state) {
  const s = state || MG;
  const fasta = mgFasta(s.sequence);
  if (!fasta) return { ok: false, field: "sequence", message: "Kalıp DNA dizisi gerekli." };
  const tpl = mgTemplateLen(fasta);
  if (tpl.bad) {
    return { ok: false, field: "sequence", message: `Yalnızca A, C, G, T kabul edilir; geçersiz baz: ${tpl.bad}` };
  }
  if (tpl.len < MG_MIN_TEMPLATE) {
    return { ok: false, field: "sequence", message: `Kalıp en az ${MG_MIN_TEMPLATE} nt olmalı; ${tpl.len} nt verildi.` };
  }
  if (tpl.len > MG_MAX_TEMPLATE) {
    return { ok: false, field: "sequence", message: `Kalıp sınırı ${MG_MAX_TEMPLATE} nt; ${tpl.len} nt verildi.` };
  }

  const kind = MG_EDIT_TYPES[s.edit_type] ? s.edit_type : null;
  if (!kind) return { ok: false, field: "edit_type", message: "Değişiklik türü seçilmeli." };
  const method = MG_METHODS[s.method] ? s.method : null;
  if (!method) return { ok: false, field: "method", message: "Primer yerleşimi seçilmeli." };

  const newBases = String(s.new_bases == null ? "" : s.new_bases).replace(/\s+/g, "").toUpperCase();
  if (kind !== "deletion") {
    if (!newBases) {
      return { ok: false, field: "new_bases", message: kind === "insertion" ? "Eklenecek bazlar gerekli." : "Yerine konacak bazlar gerekli." };
    }
    if (/[^ACGT]/.test(newBases)) {
      return { ok: false, field: "new_bases", message: "Yeni bazlar yalnız A, C, G, T olabilir." };
    }
    if (newBases.length > MG_MAX_EDIT) {
      return { ok: false, field: "new_bases", message: `Yeni bazlar en çok ${MG_MAX_EDIT} nt olabilir; ${newBases.length} nt verildi.` };
    }
  } else if (newBases) {
    return { ok: false, field: "new_bases", message: "Silmede yeni baz verilmez; silinecek baz sayısını kullanın." };
  }

  const num = (key, lo, hi, label, integer) => {
    const v = mgStrictNum(s[key]);
    if (!Number.isFinite(v) || v < lo || v > hi || (integer && !Number.isInteger(v))) {
      return { field: key, message: `${label} ${mgNum(lo)} ile ${mgNum(hi)} arasında${integer ? " tam sayı" : ""} olmalı.` };
    }
    return null;
  };
  const checks = [
    num("position", kind === "insertion" ? 0 : 1, MG_MAX_TEMPLATE, "Konum", true),
    num("delete_len", 1, MG_MAX_EDIT, "Silinecek baz sayısı", true),
    num("min_flank_nt", 6, 40, "Her yanda en az doğru baz", true),
    num("max_primer_len", 20, 80, "En uzun primer (nt)", true),
    num("min_tm_vendor_c", 40, 120, "En düşük Tm (satıcı ölçeği, °C)", false),
    num("cds_start", 0, MG_MAX_TEMPLATE, "Okuma çerçevesi başlangıcı", true),
    num("na_mm", 1, 1000, "Na+ derişimi (mM)", false),
    num("dnac1_nm", 0.01, 1000000, "Yüksek derişimli iplik (nM)", false),
    num("dnac2_nm", 0, 1000000, "Düşük derişimli iplik (nM)", false),
  ];
  for (const c of checks) if (c) return { ok: false, field: c.field, message: c.message };

  const pos = mgStrictNum(s.position);
  const dlen = mgStrictNum(s.delete_len);
  const cds = mgStrictNum(s.cds_start);
  const d1 = mgStrictNum(s.dnac1_nm);
  const d2 = mgStrictNum(s.dnac2_nm);
  // Mirrors mutagenesis.parse_params exactly: the strand concentration k = (dnac1 - dnac2/2) must stay positive.
  if (d1 - d2 / 2 <= 0) {
    return { ok: false, field: "dnac2_nm", message: "İplik 1, İplik 2'nin yarısından büyük olmalı (iplik derişimi pozitif kalsın)." };
  }
  // Mirrors mutagenesis.parse_params: the requested flanks must fit inside the primer length limit.
  const flank = mgStrictNum(s.min_flank_nt);
  const maxLen = mgStrictNum(s.max_primer_len);
  if (2 * flank + 1 > maxLen) {
    return { ok: false, field: "max_primer_len", message: `İki yanda ${mgNum(flank)} nt doğru baz, ${mgNum(maxLen)} nt primer sınırına sığmaz.` };
  }
  // Geometry the engine checks in apply_edit; catching it here keeps the run button honest.
  const span = kind === "substitution" ? newBases.length : (kind === "deletion" ? dlen : 0);
  if (kind === "insertion" ? pos > tpl.len : pos + span - 1 > tpl.len) {
    return { ok: false, field: "position", message: `Konum ${mgNum(pos)} bu ${tpl.len} nt kalıbın dışına taşıyor.` };
  }
  if (cds > tpl.len) {
    return { ok: false, field: "cds_start", message: `Okuma çerçevesi başlangıcı ${mgNum(cds)}, ${tpl.len} nt kalıbın dışında.` };
  }

  return {
    ok: true,
    fasta,
    template: tpl,
    params: {
      edit_type: kind,
      position: pos,
      new_bases: kind === "deletion" ? "" : newBases,
      delete_len: dlen,
      method: method,
      min_flank_nt: flank,
      max_primer_len: maxLen,
      min_tm_vendor_c: mgStrictNum(s.min_tm_vendor_c),
      cds_start: cds,
      na_mm: mgStrictNum(s.na_mm),
      dnac1_nm: d1,
      dnac2_nm: d2,
    },
  };
}

function mgReady(state) {
  return mgValidateParams(state || MG).ok;
}

function mgSummary(res) {
  if (!res || !Array.isArray(res.primers)) return "";
  const parts = [`${res.template_name}: ${res.edit ? res.edit.label : "?"} (${res.method_used})`];
  for (const p of res.primers) {
    parts.push(`${p.name}: ${p.length_nt} nt, GC %${mgNum(p.gc_percent, 1)}, satıcı Tm ${mgNum(p.tm_vendor_c, 2)} °C, NN Tm ${mgNum(p.tm_nn_c, 2)} °C`);
  }
  if (res.protein && res.protein.aa_after) {
    parts.push(`kodon ${res.protein.codon_number}: ${res.protein.aa_before}→${res.protein.aa_after} (${res.protein.effect})`);
  }
  parts.push(res.clean ? "uyarı yok" : `${res.n_advisories} uyarı`);
  return parts.join(" · ");
}

/* The engine emits each diagram as a list of pre-aligned lines; a <pre> block needs them newline-joined
   (String(array) would comma-join them and destroy the base-to-base alignment). */
function mgDiagram(lines) {
  if (Array.isArray(lines)) return lines.join("\n");
  return lines == null ? "" : String(lines);
}

/* Badge colour for the protein consequence. The engine owns the wording; this only picks ok / warn / bad. */
function mgEffectClass(effect) {
  const t = String(effect == null ? "" : effect).toLowerCase();
  if (!t) return "ok";
  if (MG_EFFECT_BAD.some(x => t.indexOf(x) >= 0)) return "bad";
  if (MG_EFFECT_OK.some(x => t.indexOf(x) >= 0)) return "ok";
  return "warn";
}

function mgLoadSequence(fasta) {
  MG.sequence = mgFasta(fasta);
  MGX.runSeq += 1;
  MGX.err = null;
  MGX.res = null; MGX.ev = null; MGX.evErr = null;
  MGX.job = null;
  MGX.key = "";
}

/* ---------------------------------------------------------------- data loaders & engine calls */
async function mgLoadInventory() {
  if (MGX.invList !== null || MGX.fetchingInv) return;
  MGX.fetchingInv = true;
  try {
    const inv = await api("/api/inventory");
    MGX.invList = (inv && Array.isArray(inv.items) ? inv.items : [])
      .filter(x => x.kind === "dna" && Number(x.length) >= MG_MIN_TEMPLATE && Number(x.length) <= MG_MAX_TEMPLATE);
  } catch (e) {
    MGX.invList = [];
  } finally {
    MGX.fetchingInv = false;
    if (S.view === "mutagenesis") renderMutagenesis();
  }
}

async function mgLoadExample(which) {
  if (MGX.busy) return;
  MGX.busy = true;
  if (S.view === "mutagenesis") renderMutagenesis();
  try {
    MGX.ex = MGX.ex || await api("/api/native/examples");
    const ex = (MGX.ex["native.mutagenesis"] || {})[which || "point"];
    if (!ex) throw new Error("sentetik örnek bulunamadı");
    MG.sequence = ex.inputs.sequence;
    MG.new_bases = "";
    MG.delete_len = 1;
    if (ex.params) for (const k of MG_SETTING_KEYS) if (k in ex.params) MG[k] = ex.params[k];
    MGX.runSeq += 1;
    MGX.res = null; MGX.ev = null; MGX.evErr = null;
    MGX.job = null;
    MGX.key = "";
    MGX.err = null;
    mgSave();
  } catch (e) {
    MGX.err = { message: "Örnek yüklenemedi: " + (e.message || e), field: null };
  } finally {
    MGX.busy = false;
    if (S.view === "mutagenesis") renderMutagenesis();
  }
}

function mgPullWorkbench() {
  if (MGX.busy) { toast("Tasarım sürerken yeni dizi yüklenemez."); return; }
  const d = typeof doc === "function" ? doc() : null;
  if (!d) { toast("Tezgâhta açık belge yok."); return; }
  if (d.type !== "dna") { toast("Tezgâhtaki etkin belge DNA değil."); return; }
  const n = (d.seq || "").length;
  if (n < MG_MIN_TEMPLATE || n > MG_MAX_TEMPLATE) {
    toast(`Tezgâhtaki dizi ${n} nt; kalıp ${MG_MIN_TEMPLATE}–${MG_MAX_TEMPLATE} nt olmalı.`);
    return;
  }
  mgLoadSequence(`>${d.name || "tezgah_kalip"}\n${d.seq}\n`);
  toast(`${d.name} tezgâhtan alındı.`);
  if (S.view === "mutagenesis") renderMutagenesis();
}

async function mgPullInventory(id) {
  if (!id || MGX.busy) return;
  MGX.busy = true;
  if (S.view === "mutagenesis") renderMutagenesis();
  try {
    const rec = await api(`/api/inventory/${encodeURIComponent(id)}`);
    mgLoadSequence(rec.fasta || `>${rec.name}\n${rec.sequence}\n`);
    toast(`${rec.name} envanterden yüklendi.`);
  } catch (e) {
    MGX.err = { message: "Envanter kaydı alınamadı: " + (e.message || e), field: null };
  } finally {
    MGX.busy = false;
    if (S.view === "mutagenesis") renderMutagenesis();
  }
}

/* Hand the designed pair straight to the Primer QC panel: the limitations list tells the user to do this. */
function mgSendToPrimerqc() {
  const res = MGX.res;
  if (!res || !Array.isArray(res.primers) || !res.primers.length) {
    toast("Önce bir primer çifti tasarlayın.");
    return;
  }
  if (typeof pqLoadSequence !== "function") { toast("Primer QC paneli yüklü değil."); return; }
  pqLoadSequence(res.primers.map(p => `>${p.name}\n${p.sequence}\n`).join(""));
  toast(`${res.primers.length} primer, ikincil yapı taramasına gönderildi.`);
  if (typeof nav === "function") nav("primerqc");
}

function mgCurrentKey() {
  const v = mgValidateParams(MG);
  return v.ok ? (v.fasta + "\u0000" + JSON.stringify(v.params)) : "";
}

async function mgRun() {
  if (MGX.busy) return;
  const v = mgValidateParams(MG);
  if (!v.ok) {
    MGX.err = { message: v.message, field: v.field };
    if (S.view === "mutagenesis") renderMutagenesis();
    return;
  }
  const seq = ++MGX.runSeq;
  MGX.busy = true;
  MGX.err = null;
  if (S.view === "mutagenesis") renderMutagenesis();
  const body = { tool: "native.mutagenesis", mode: S.mode, params: v.params, inputs: { sequence: v.fasta } };
  try {
    const r = await fetch("/api/jobs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const posted = await r.json().catch(() => ({}));
    if (!r.ok) {
      throw Object.assign(new Error(trMsg(posted.error || r.statusText)), { field: posted.field || null });
    }
    let j = posted;
    for (let i = 0; i < 400 && (j.status === "queued" || j.status === "running"); i++) {
      if (seq !== MGX.runSeq) return;
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + encodeURIComponent(posted.id));
    }
    if (seq !== MGX.runSeq) return;
    if (j.status !== "done") {
      throw Object.assign(
        new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null }
      );
    }
    MGX.res = j.results;
    MGX.ev = j.evidence || null;
    MGX.evErr = j.evidence_error || null;
    MGX.job = j.id;
    MGX.key = v.fasta + "\u0000" + JSON.stringify(v.params);
    MGX.err = null;
  } catch (e) {
    if (seq !== MGX.runSeq) return;
    MGX.res = null; MGX.ev = null; MGX.evErr = null;
    MGX.job = null;
    MGX.key = "";
    MGX.err = { message: e.message || String(e), field: e.field || null };
  } finally {
    if (seq === MGX.runSeq) {
      MGX.busy = false;
      if (S.view === "mutagenesis") renderMutagenesis();
    }
  }
}

async function mgSaveToInventory() {
  if (MGX.saving || !MGX.res) return;
  const res = MGX.res;
  MGX.saving = true;
  const btn = $("#mg-save-inv");
  if (btn) btn.disabled = true;
  try {
    for (const p of res.primers) {
      await api("/api/inventory", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: p.name,
          kind: "primer",
          circular: false,
          tags: ["mutagenez", res.method_used, res.clean ? "temiz" : "uyarili"].filter(Boolean).join(","),
          notes: `Mutagenez (${res.edit.label}, ${res.layout.method}): ${p.length_nt} nt, GC %${mgNum(p.gc_percent, 1)}, ` +
            `satıcı Tm ${mgNum(p.tm_vendor_c, 2)} °C, yakın-komşu Tm ${mgNum(p.tm_nn_c, 2)} °C, ` +
            `yan diziler ${p.flank5_nt}/${p.flank3_nt} nt, uyumsuz baz ${p.mismatch_count}, iş ${MGX.job || "-"}`,
          sequence: p.sequence,
          source: "native.mutagenesis",
        }),
      });
    }
    MGX.invList = null;
    if (typeof INVX === "object" && INVX) INVX.data = null;
    toast(`${res.primers.length} primer envantere kaydedildi (var/state.db).`);
    if (S.view === "mutagenesis") mgLoadInventory();
  } catch (e) {
    toast("Envantere kaydedilemedi: " + (e.message || e));
  } finally {
    MGX.saving = false;
    const b2 = $("#mg-save-inv");
    if (b2) b2.disabled = false;
  }
}

/* ---------------------------------------------------------------- view */
function mgSyncRunBtn() {
  const b = $("#mg-run");
  if (b) b.disabled = MGX.busy || !mgReady();
}

function mgPrimerCard(p) {
  const adv = (p.advisories || []).map(a => `<li>${mgEsc(a)}</li>`).join("");
  const arm = (p.annealed_arms || {}).anchor;
  return `<div class="mg-pcard">
    <div class="mg-phead">
      <h4 class="mg-pname">${mgEsc(p.name)} <span class="muted">(${mgEsc(p.role === "reverse" ? "geri" : "ileri")})</span></h4>
      <span class="mono mg-pseq">5'-${mgEsc(p.sequence)}-3'</span>
    </div>
    <div class="mg-pkpis">
      <div><span class="muted">Uzunluk</span><strong>${mgEsc(p.length_nt)} nt</strong></div>
      <div><span class="muted">GC</span><strong>%${mgNum(p.gc_percent, 1)}</strong></div>
      <div><span class="muted">Tm (satıcı ölçeği)</span><strong>${mgNum(p.tm_vendor_c, 2)} °C</strong></div>
      <div><span class="muted">Tm (yakın-komşu)</span><strong>${mgNum(p.tm_nn_c, 2)} °C</strong></div>
      <div><span class="muted">Yan diziler</span><strong>${mgEsc(p.flank5_nt)}/${mgEsc(p.flank3_nt)} nt</strong></div>
      <div><span class="muted">Uyumsuz baz</span><strong>${mgEsc(p.mismatch_count)}</strong></div>
      <div><span class="muted">G/C uçlar</span><strong>${mgEsc(p.ends_gc)}/2</strong></div>
      <div><span class="muted">En uzun tekrar</span><strong>${mgEsc(p.max_run_nt)} nt</strong></div>
    </div>
    ${arm ? `<p class="muted mg-arm">Eşleşen kol: <span class="mono">${mgEsc(arm.sequence)}</span> (${mgEsc(arm.length_nt)} nt) — yakın-komşu Tm bu kol üzerinden hesaplanır; uyumsuz ya da ilmek yapan bazlar istif toplamına katılmaz.</p>` : ""}
    ${adv ? `<ul class="mg-adv">${adv}</ul>` : `<p class="muted mg-noadv">Kılavuz ölçütlerin hepsini karşılıyor.</p>`}
  </div>`;
}

function renderMutagenesis() {
  const el = $("#mutagenesis");
  if (!el) return;
  if (MGX.invList === null) mgLoadInventory();

  const errField = f => (MGX.err && MGX.err.field === f) ? " err" : "";
  const stale = !!(MGX.res && MGX.key && MGX.key !== mgCurrentKey());
  const d = typeof doc === "function" ? doc() : null;
  const wbLen = d && d.type === "dna" ? (d.seq || "").length : 0;
  const wbDna = wbLen >= MG_MIN_TEMPLATE && wbLen <= MG_MAX_TEMPLATE;
  const tpl = mgTemplateLen(mgFasta(MG.sequence));

  let body = "";
  if (MGX.res) {
    const r = MGX.res;
    const e = r.edit || {};
    const pr = r.protein;
    const ver = r.verification || {};
    const verRows = Object.keys(ver).map(k => `<tr>
      <td class="mono">${mgEsc(k)}</td>
      <td class="mono">${ver[k] === true ? "✓" : (ver[k] === false ? "✗" : mgEsc(ver[k]))}</td>
    </tr>`).join("");
    const altRows = (r.alternatives || []).map(a => `<tr>
      <td class="mono">${mgEsc(a.sequence)}</td>
      <td class="mono">${mgEsc(a.length_nt)}</td>
      <td class="mono">%${mgNum(a.gc_percent, 1)}</td>
      <td class="mono">${mgNum(a.tm_vendor_c, 2)}</td>
      <td class="mono muted">${mgEsc(a.flank5_nt)}/${mgEsc(a.flank3_nt)}</td>
    </tr>`).join("");

    body = `
      ${stale ? `<div class="warns" role="status">Girdiler veya parametreler son koşudan sonra değişti; güncel sonuç için yeniden çalıştırın.</div>` : ""}
      <div class="mg-head">
        <div>
          <h3 class="mg-title">${mgEsc(e.label)} — ${mgEsc(MG_METHODS[r.method_used] || r.method_used)}</h3>
          <p class="muted mg-sub">${mgEsc(r.template_name)} · kalıp ${mgEsc(r.template_length_nt)} nt → mutant ${mgEsc(r.mutant_length_nt)} nt (${e.net_nt > 0 ? "+" : ""}${mgEsc(e.net_nt)} nt) · uyumsuz baz ${mgEsc(e.mismatch_count)}${e.mismatch_positions && e.mismatch_positions.length ? " (konum " + mgEsc(e.mismatch_positions.join(", ")) + ")" : ""}</p>
        </div>
        <div class="mg-badges">
          <span class="badge ${r.clean ? "ok" : "warn"}">${r.clean ? "✓ Kılavuz uyarısı yok" : `${mgEsc(r.n_advisories)} uyarı`}</span>
          <span class="badge ${ver.edit_round_trip ? "ok" : "warn"}">Ters edit doğrulaması ${ver.edit_round_trip ? "geçti" : "geçmedi"}</span>
          ${pr && pr.effect ? `<span class="badge ${mgEffectClass(pr.effect) === "bad" ? "warn" : "ok"}">${mgEsc(pr.effect)}</span>` : ""}
        </div>
      </div>
      ${verifStrip(MGX.job, MGX.ev, MGX.evErr)}


      ${(r.primers || []).map(p => mgPrimerCard(p)).join("")}

      <div class="mg-sec">
        <h4>Primer–kalıp hizalaması</h4>
        ${Object.keys(r.diagrams || {}).map(k => `<pre class="mg-dia mono">${mgEsc(mgDiagram(r.diagrams[k]))}</pre>`).join("")}
        <p class="muted">Her iki satır da aynı ipliğin 5'→3' yönünde yazılmıştır; <code>x</code> uyumsuz bazı, <code>-</code> ilmek yapan bazı gösterir. İleri primer gerçekte kalıbın alt ipliğiyle eşleşir.</p>
      </div>

      ${pr ? `<div class="mg-sec">
        <h4>Protein sonucu (okuma çerçevesi ${mgEsc(pr.cds_start)}. bazdan)</h4>
        ${pr.codon_number == null ? `<p class="muted">${mgEsc(pr.effect)}</p>` : `
        <div class="mg-pkpis">
          <div><span class="muted">Kodon</span><strong>${mgEsc(pr.codon_number)}</strong></div>
          <div><span class="muted">Kodon değişimi</span><strong class="mono">${mgEsc(pr.codon_before)} → ${mgEsc(pr.codon_after)}</strong></div>
          <div><span class="muted">Amino asit</span><strong class="mono">${mgEsc(pr.aa_before)} → ${mgEsc(pr.aa_after)}</strong></div>
          <div><span class="muted">Etki</span><strong class="mg-eff-${mgEffectClass(pr.effect)}">${mgEsc(pr.effect)}</strong></div>
        </div>
        <pre class="mg-dia mono">önce : ${mgEsc(pr.protein_before)}\nsonra: ${mgEsc(pr.protein_after)}</pre>`}
      </div>` : `<p class="muted mg-sec">Okuma çerçevesi verilmedi; amino asit sonucu bildirilmez. Kodon etkisi için "Okuma çerçevesi başlangıcı" alanını doldurun.</p>`}

      ${altRows ? `<details class="mg-sec mg-alt"><summary>Alternatif tasarımlar (${mgEsc((r.alternatives || []).length)})</summary>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Dizi</th><th>nt</th><th>GC</th><th>Satıcı Tm</th><th>Yan diziler</th></tr></thead>
          <tbody>${altRows}</tbody>
        </table></div>
        <p class="muted">Seçilen tasarım, satıcı Tm açığı → GC bandı → G/C uçlar → yan dizi dengesi → uzunluk sırasına göre en iyi olandır.</p>
      </details>` : ""}

      <details class="mg-sec"><summary>Doğrulama kayıtları</summary>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Kontrol</th><th>Sonuç</th></tr></thead>
          <tbody>${verRows}</tbody>
        </table></div>
      </details>

      <div class="row cd-actions">
        <button type="button" class="btn ghost sm" id="mg-save-inv" ${MGX.saving ? "disabled" : ""}>Primerleri envantere kaydet</button>
        <button type="button" class="btn ghost sm" id="mg-to-qc">İkincil yapı taramasına gönder</button>
        <button type="button" class="btn ghost sm" id="mg-copy">Tasarım özetini kopyala</button>
      </div>

      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${mgEsc(encodeURIComponent(MGX.job || ""))}/file/mutant.fasta" download>Mutant dizi (FASTA)</a>
        <a class="btn ghost sm" href="/api/jobs/${mgEsc(encodeURIComponent(MGX.job || ""))}/file/primers.fasta" download>Primerler (FASTA)</a>
        <a class="btn ghost sm" href="/api/jobs/${mgEsc(encodeURIComponent(MGX.job || ""))}/file/mutagenesis.txt" download>Tasarım raporu (TXT)</a>
        <a class="btn ghost sm" href="/api/jobs/${mgEsc(encodeURIComponent(MGX.job || ""))}/export/csv" download>Primer tablosu (CSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${mgEsc(encodeURIComponent(MGX.job || ""))}/report" target="_blank" rel="noopener">Koşu raporu</a>
        <span class="muted mono">iş ${mgEsc(MGX.job)}</span>
      </div>`;
  } else {
    body = `<p class="muted">Bir plazmit ya da insert dizisi (FASTA ya da düz ACGT, ${MG_MIN_TEMPLATE}–${MG_MAX_TEMPLATE} nt) yapıştırın, değiştirmek istediğiniz konumu ve yeni bazları girin. Motor mutant diziyi kurar, ters edit ile doğrular, yayımlanmış iki yerleşimden birine göre primer çiftini tasarlar ve okuma çerçevesi verilirse kodon ile amino asit sonucunu bildirir.</p>`;
  }

  const invOpts = (MGX.invList || []).map(it =>
    `<option value="${mgEsc(it.id)}">${mgEsc(it.name)} (${mgEsc(it.length)} nt)</option>`
  ).join("");
  const kind = MG_EDIT_TYPES[MG.edit_type] ? MG.edit_type : "substitution";

  el.innerHTML = `<div class="nt">
    <h2 class="nt-task">Bölge-yönelimli mutagenez primeri (değişim, ekleme, silme)</h2>
    <p class="nt-lead"><b>Tek konumdaki bir değişikliği kalıba uygular, mutant diziyi ters edit ile doğrular ve QuikChange / kısmi örtüşme yerleşimine göre primer çiftini tasarlar.</b>
      İki Tm ölçeği (satıcı formülü ve yakın-komşu termodinamiği) ayrı ayrı bildirilir; kol Tm'leri ve amino asitler her koşuda Biopython ile çapraz kontrol edilir.</p>
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="Mutagenez girdileri">
        <div class="cd-srcbar">
          <button type="button" class="btn ghost sm" id="mg-ex" ${MGX.busy ? "disabled" : ""}>Nokta mutasyonu örneği</button>
          <button type="button" class="btn ghost sm" id="mg-ex-ins" ${MGX.busy ? "disabled" : ""}>Ekleme örneği</button>
          <button type="button" class="btn ghost sm" id="mg-ex-del" ${MGX.busy ? "disabled" : ""}>Silme örneği</button>
          <button type="button" class="btn ghost sm" id="mg-wb" ${!wbDna || MGX.busy ? "disabled" : ""} title="${wbDna ? "Tezgâhtaki etkin DNA belgesini al" : "Tezgâhta uygun DNA belgesi yok"}">Tezgâhtan al</button>
          ${invOpts ? `<select class="in cd-invsel" id="mg-inv-pick" aria-label="Envanterden kalıp seç" ${MGX.busy ? "disabled" : ""}><option value="">Envanterden yükle…</option>${invOpts}</select>` : ""}
        </div>

        <label class="dg-f">Kalıp DNA (FASTA ya da düz ACGT)${tpl.len ? ` <span class="muted">— ${tpl.len} nt</span>` : ""}
          <textarea id="mg-seq" class="in mono cl-in${errField("sequence")}" rows="5" spellcheck="false"
            autocomplete="off" placeholder=">plazmit&#10;ATGCACTCGGAGGAAAAGCAGATGTGGGAG…">${mgEsc(MG.sequence)}</textarea></label>

        <div class="cd-grid">
          <label class="dg-f">Değişiklik türü
            <select id="mg-kind" class="in${errField("edit_type")}">
              ${Object.keys(MG_EDIT_TYPES).map(k => `<option value="${k}" ${kind === k ? "selected" : ""}>${mgEsc(MG_EDIT_TYPES[k])}</option>`).join("")}
            </select>
          </label>
          <label class="dg-f">Konum (1 tabanlı${kind === "insertion" ? "; yeni bazlar bu bazdan sonra girer, 0 = en baş" : ""})
            <input id="mg-pos" type="number" min="${kind === "insertion" ? 0 : 1}" max="${MG_MAX_TEMPLATE}" step="1" class="in mono${errField("position")}" value="${mgEsc(MG.position)}">
          </label>
        </div>

        <div class="cd-grid">
          ${kind === "deletion" ? `<label class="dg-f">Silinecek baz sayısı
            <input id="mg-dlen" type="number" min="1" max="${MG_MAX_EDIT}" step="1" class="in mono${errField("delete_len")}" value="${mgEsc(MG.delete_len)}">
          </label>` : `<label class="dg-f">Yeni bazlar (A/C/G/T, en çok ${MG_MAX_EDIT} nt)
            <input id="mg-new" type="text" class="in mono${errField("new_bases")}" spellcheck="false" autocomplete="off" placeholder="GCA" value="${mgEsc(MG.new_bases)}">
          </label>`}
          <label class="dg-f">Okuma çerçevesi başlangıcı (0 = kapalı)
            <input id="mg-cds" type="number" min="0" max="${MG_MAX_TEMPLATE}" step="1" class="in mono${errField("cds_start")}" value="${mgEsc(MG.cds_start)}">
          </label>
        </div>

        <div class="cd-grid">
          <label class="dg-f">Primer yerleşimi
            <select id="mg-method" class="in${errField("method")}">
              ${Object.keys(MG_METHODS).map(k => `<option value="${k}" ${MG.method === k ? "selected" : ""}>${mgEsc(MG_METHODS[k])}</option>`).join("")}
            </select>
          </label>
          <label class="dg-f">En düşük Tm (satıcı ölçeği, °C)
            <input id="mg-tm" type="number" min="40" max="120" step="0.5" class="in mono${errField("min_tm_vendor_c")}" value="${mgEsc(MG.min_tm_vendor_c)}">
          </label>
        </div>

        <details class="mg-adv-box">
          <summary>Tasarım sınırları ve koşullar</summary>
          <div class="cd-grid3">
            <label class="dg-f">Her yanda en az doğru baz
              <input id="mg-flank" type="number" min="6" max="40" step="1" class="in mono${errField("min_flank_nt")}" value="${mgEsc(MG.min_flank_nt)}">
            </label>
            <label class="dg-f">En uzun primer (nt)
              <input id="mg-maxlen" type="number" min="20" max="80" step="1" class="in mono${errField("max_primer_len")}" value="${mgEsc(MG.max_primer_len)}">
            </label>
            <label class="dg-f">Na+ (mM)
              <input id="mg-na" type="number" min="1" max="1000" step="5" class="in mono${errField("na_mm")}" value="${mgEsc(MG.na_mm)}">
            </label>
          </div>
          <div class="cd-grid">
            <label class="dg-f">İplik 1 (nM)
              <input id="mg-d1" type="number" min="0.01" max="1000000" step="25" class="in mono${errField("dnac1_nm")}" value="${mgEsc(MG.dnac1_nm)}">
            </label>
            <label class="dg-f">İplik 2 (nM)
              <input id="mg-d2" type="number" min="0" max="1000000" step="25" class="in mono${errField("dnac2_nm")}" value="${mgEsc(MG.dnac2_nm)}">
            </label>
          </div>
          <p class="muted">Kılavuz değerler: her yanda 10–15 doğru baz (ekleme/silmede 15), primer 25–45 nt, GC ≥ %40, iki uç G ya da C, satıcı ölçeğinde Tm ≥ 78 °C.</p>
        </details>

        <div class="dg-form pr-bar">
          <button type="button" class="btn primary" id="mg-run" ${MGX.busy || !mgReady() ? "disabled" : ""}>${MGX.busy ? "Tasarlanıyor…" : "Primer çiftini tasarla"}</button>
        </div>
        ${MGX.err ? `<div class="warns err" role="alert">${mgEsc(MGX.err.message)}</div>` : ""}
        <p class="muted lc-caveat">Gizlilik: Yalnızca tasarım tercihleri <code>localStorage</code>'da tutulur; kalıp dizisi, mutant dizi ve primerler tarayıcı kalıcı belleğine yazılmaz ve dışarıya gönderilmez.</p>
      </section>

      <section class="nt-out" aria-live="polite">
        <div class="rcard">${body}</div>
        <details class="dg-lim"><summary>Sınırlar ve bilimsel kaynaklar</summary>
          <ul class="pm-lims">${MG_LIMITS.map(x => `<li>${x}</li>`).join("")}</ul>
          <h4 class="cd-refh">Kaynaklar</h4>
          <ul class="pm-lims">${MG_REFS.map(x => `<li>${mgEsc(x)}</li>`).join("")}</ul>
        </details>
      </section>
    </div>
  </div>`;

  const on = (id, ev, fn) => { const node = $(id); if (node) node[ev] = fn; };
  const numIn = (id, key) => on(id, "oninput", e => {
    MG[key] = e.target.value === "" ? "" : Number(e.target.value);
    mgSave();
    mgSyncRunBtn();
  });
  on("#mg-seq", "oninput", e => { MG.sequence = e.target.value; mgSyncRunBtn(); });
  on("#mg-kind", "onchange", e => { MG.edit_type = e.target.value; mgSave(); renderMutagenesis(); });
  on("#mg-method", "onchange", e => { MG.method = e.target.value; mgSave(); mgSyncRunBtn(); });
  on("#mg-new", "oninput", e => { MG.new_bases = e.target.value; mgSave(); mgSyncRunBtn(); });
  numIn("#mg-pos", "position");
  numIn("#mg-dlen", "delete_len");
  numIn("#mg-cds", "cds_start");
  numIn("#mg-tm", "min_tm_vendor_c");
  numIn("#mg-flank", "min_flank_nt");
  numIn("#mg-maxlen", "max_primer_len");
  numIn("#mg-na", "na_mm");
  numIn("#mg-d1", "dnac1_nm");
  numIn("#mg-d2", "dnac2_nm");
  on("#mg-run", "onclick", () => mgRun());
  on("#mg-ex", "onclick", () => mgLoadExample("point"));
  on("#mg-ex-ins", "onclick", () => mgLoadExample("insertion"));
  on("#mg-ex-del", "onclick", () => mgLoadExample("deletion"));
  on("#mg-wb", "onclick", () => mgPullWorkbench());
  on("#mg-inv-pick", "onchange", e => { if (e.target.value) mgPullInventory(e.target.value); });
  on("#mg-save-inv", "onclick", () => mgSaveToInventory());
  on("#mg-to-qc", "onclick", () => mgSendToPrimerqc());
  on("#mg-copy", "onclick", () => {
    if (!MGX.res) return;
    const text = mgSummary(MGX.res);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => toast("Özet panoya kopyalandı.")).catch(() => toast("Pano erişimi reddedildi."));
    } else {
      toast("Kopyalamak için tasarım raporunu indirin.");
    }
  });
}

function mutagenesisCommands() {
  const d = typeof doc === "function" ? doc() : null;
  const n = d && d.type === "dna" ? (d.seq || "").length : 0;
  const dna = n >= MG_MIN_TEMPLATE && n <= MG_MAX_TEMPLATE;
  const haveRes = !!(MGX.res && Array.isArray(MGX.res.primers) && MGX.res.primers.length);
  return [
    { l: "Bölge-yönelimli mutagenez primeri tasarla", run: () => nav("mutagenesis") },
    { l: "Mutagenez — tezgâhtaki diziyi kalıp al", off: dna ? null : "tezgâhta uygun DNA yok",
      run: () => { mgPullWorkbench(); nav("mutagenesis"); } },
    { l: "Mutagenez — tasarlanan çifti ikincil yapı taramasına gönder", off: haveRes ? null : "tasarlanmış primer yok",
      run: () => mgSendToPrimerqc() },
    { l: "Mutagenez — sentetik nokta mutasyonu örneğini yükle", run: () => { nav("mutagenesis"); mgLoadExample("point"); } },
  ];
}
