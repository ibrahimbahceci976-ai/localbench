/* LocalBench — offline codon optimisation & CAI analysis view ("Kodon").

   Who computes what:
     - Every CAI value, GC% window, codon usage count, restriction-site hit and optimised DNA sequence
       comes from the engine (native.codon: DNA Chisel MIT + python_codon_tables CC0-1.0) through the
       normal /api/jobs endpoint, so every run produces a reproducible job + Biopython cross-checked
       evidence record. This module performs no translation, no CAI math and no site search in the browser.
     - Host tables come from /api/native/codon/hosts; restriction enzyme validation reuses /api/native/enzymes
       and digest.js's dgParseEnzymes so both panels share the exact same 78-enzyme catalogue and 20-enzyme cap.
     - Privacy: only optimisation preferences (host, method, GC bounds, enzyme list, homopolymer limit, seed)
       are stored in localStorage. Pasted or loaded DNA sequences stay in memory for this visit only.

   Pure helpers (cdNum, cdFasta, cdReady, cdValidateParams, cdEnzymeCheck, cdSummary, cdLoadSequence,
   codonCommands) are tested in node: tests/test_codon_panel.py. */

const CD_KEY = "localbench-codon-v1";
const CD_SETTING_KEYS = ["host", "method", "gc_min", "gc_max", "gc_window", "avoid_enzymes", "max_homopolymer", "seed"];
const CD_MAX_ENZYMES = 20;

const CD_FALLBACK_HOSTS = [
  { id: "e_coli_316407", name: "Escherichia coli (K-12)", short: "E. coli", taxid: "316407", group: "Bakteri" },
  { id: "s_cerevisiae_4932", name: "Saccharomyces cerevisiae", short: "S. cerevisiae (maya)", taxid: "4932", group: "Maya" },
  { id: "h_sapiens_9606", name: "Homo sapiens", short: "H. sapiens (insan)", taxid: "9606", group: "Memeli" },
  { id: "m_musculus_10090", name: "Mus musculus", short: "M. musculus (fare)", taxid: "10090", group: "Memeli" },
  { id: "m_musculus_domesticus_10092", name: "Mus musculus domesticus", short: "M. m. domesticus", taxid: "10092", group: "Memeli" },
  { id: "b_subtilis_1423", name: "Bacillus subtilis", short: "B. subtilis", taxid: "1423", group: "Bakteri" },
  { id: "d_melanogaster_7227", name: "Drosophila melanogaster", short: "D. melanogaster", taxid: "7227", group: "Böcek" },
  { id: "c_elegans_6239", name: "Caenorhabditis elegans", short: "C. elegans", taxid: "6239", group: "Nematod" },
  { id: "g_gallus_9031", name: "Gallus gallus", short: "G. gallus (tavuk)", taxid: "9031", group: "Omurgalı" },
];

const CD_PRESETS = [
  { label: "Varsayılan (EcoRI, BamHI, HindIII, BsaI)", value: "EcoRI,BamHI,HindIII,BsaI" },
  { label: "Golden Gate (BsaI, BbsI, BsmBI)", value: "BsaI,BbsI,BsmBI" },
  { label: "Klasik MCS (EcoRI, BamHI, HindIII, XhoI, SalI, NcoI)", value: "EcoRI,BamHI,HindIII,XhoI,SalI,NcoI" },
  { label: "Temizle", value: "" },
];

const CD_LIMITS = [
  "Yüksek CAI tek başına yüksek protein ekspresyonunu garanti etmez: RBS çevresindeki mRNA ikincil yapısı, " +
    "promotör gücü, kriptik Shine-Dalgarno/ekleme bölgeleri ve eş-translasyonel katlanma modellenmez.",
  "Optimizasyon yalnızca python_codon_tables (CC0-1.0) içinde yerelde paketli 9 kodon tablosunu kullanır; " +
    "internetten TaxID veya tablo indirilmez.",
  "Protein dizisinin korunduğu hem DNA Chisel (MIT) kısıtı hem de bağımsız NCBI Standart Genetik Kod (Tablo 1) " +
    "ve Biopython çapraz kontrolüyle doğrulanır; mitokondriyal veya alternatif genetik kodlar desteklenmez.",
  "Terminal durdurma kodonu (TAA/TAG/TGA) hedef konakta tercih edilen eşanlamlı durdurma kodonuna dönüştürülebilir " +
    "(protein çevirisi '*' korunur); amber/opal sonlanma kritikse 3' ucunu doğrulayın.",
];

const CD_REFS = [
  "Sharp, P. M. & Li, W.-H. (1987). The codon Adaptation Index — a measure of directional synonymous codon usage bias, and its potential applications. Nucleic Acids Research, 15(3), 1281–1295. doi:10.1093/nar/15.3.1281",
  "Zulkower, V. & Rosser, S. (2020). DNA Chisel, a versatile sequence optimizer. Bioinformatics, 36(16), 4508–4509. doi:10.1093/bioinformatics/btaa558",
  "Edinburgh Genome Foundry — python_codon_tables (CC0-1.0), yerel paketli konak kodon kullanım tabloları.",
];

const CD = Object.assign({
  sequence: "",
  host: "e_coli_316407",
  method: "use_best_codon",
  gc_min: 35,
  gc_max: 65,
  gc_window: 50,
  avoid_enzymes: "EcoRI,BamHI,HindIII,BsaI",
  max_homopolymer: 5,
  seed: 42,
}, (() => {
  try {
    const raw = JSON.parse(localStorage.getItem(CD_KEY)) || {};
    const safe = {};
    for (const k of CD_SETTING_KEYS) if (k in raw) safe[k] = raw[k];
    return safe;
  } catch (e) { return {}; }
})());

// Never persisted
const CDX = {
  busy: false,
  saving: false,
  runSeq: 0,
  unavailableReason: null,
  err: null,
  res: null,
  job: null,
  key: "",
  hosts: null,
  fetchingHosts: false,
  enzymes: null,
  fetchingEnz: false,
  ex: null,
  invList: null,
  fetchingInv: false,
};

function cdEsc(s) {
  return typeof esc === "function"
    ? esc(s)
    : String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
}

function cdSave() {
  try {
    // Only non-sequence preferences go to localStorage (privacy rule: DNA never leaves session memory).
    const out = {};
    for (const k of CD_SETTING_KEYS) out[k] = CD[k];
    localStorage.setItem(CD_KEY, JSON.stringify(out));
  } catch (e) { /* storage unavailable: works in memory */ }
}

/* ---------------------------------------------------------------- pure helpers */
function cdNum(v, digits) {
  if (v == null || v === "" || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  const s = typeof digits === "number" ? n.toFixed(digits) : String(n);
  return s.replace(".", ",");
}

function cdSigned(v, digits, suffix) {
  if (v == null || v === "" || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  const prefix = n > 0 ? "+" : "";
  return prefix + cdNum(n, digits) + (suffix || "");
}

function cdFasta(text, fallback) {
  const t = String(text == null ? "" : text).trim();
  if (!t) return "";
  if (t.startsWith(">")) return t.replace(/\r\n/g, "\n").trim() + "\n";
  return ">" + (fallback || "cds") + "\n" + t.replace(/\s+/g, "").toUpperCase() + "\n";
}

function cdEnzymeCheck(raw, knownList) {
  const known = knownList !== undefined
    ? knownList
    : (CDX.enzymes ? (CDX.enzymes.enzymes || []).map(e => e.name) : null);
  const s = String(raw == null ? "" : raw).trim();
  if (!s) return { names: [], unknown: [], tooMany: false };
  if (typeof dgParseEnzymes === "function") return dgParseEnzymes(s, known);
  const names = [];
  const seen = new Set();
  for (const tok of s.split(/[,;\s]+/).filter(Boolean)) {
    const lo = tok.toLowerCase();
    if (!seen.has(lo)) { seen.add(lo); names.push(tok); }
  }
  return { names, unknown: [], tooMany: names.length > CD_MAX_ENZYMES };
}

function cdStrictNum(v) {
  if (v === "" || v == null || typeof v === "boolean") return NaN;
  if (typeof v === "string" && v.trim() === "") return NaN;
  const n = Number(v);
  return Number.isFinite(n) ? n : NaN;
}

function cdValidateParams(state, knownEnzymes) {
  const s = state || CD;
  const fasta = cdFasta(s.sequence, "cds");
  if (!fasta) return { ok: false, field: "sequence", message: "Kodlama dizisi (CDS) gerekli." };
  const gcMinPct = cdStrictNum(s.gc_min);
  const gcMaxPct = cdStrictNum(s.gc_max);
  if (!Number.isFinite(gcMinPct) || gcMinPct < 15 || gcMinPct > 85) {
    return { ok: false, field: "gc_min", message: "Minimum GC% 15 ile 85 arasında olmalı." };
  }
  if (!Number.isFinite(gcMaxPct) || gcMaxPct < 15 || gcMaxPct > 85) {
    return { ok: false, field: "gc_max", message: "Maksimum GC% 15 ile 85 arasında olmalı." };
  }
  if (gcMinPct >= gcMaxPct || Math.round((gcMaxPct - gcMinPct) * 1e6) / 1e6 < 5) {
    return { ok: false, field: "gc_min", message: "GC% aralığı geçersiz: minimum < maksimum ve fark en az %5 olmalı." };
  }
  const gcWin = cdStrictNum(s.gc_window);
  if (!Number.isInteger(gcWin) || gcWin < 0 || gcWin > 500 || (gcWin > 0 && gcWin < 15)) {
    return { ok: false, field: "gc_window", message: "GC penceresi 0 (kapalı) veya 15–500 nt tam sayı olmalı." };
  }
  const maxHp = cdStrictNum(s.max_homopolymer);
  if (!Number.isInteger(maxHp) || maxHp < 0 || maxHp > 12 || (maxHp > 0 && maxHp < 4)) {
    return { ok: false, field: "max_homopolymer", message: "Homopolimer sınırı 0 (kapalı) veya 4–12 tam sayı olmalı." };
  }
  const seed = cdStrictNum(s.seed);
  if (!Number.isInteger(seed) || seed < 0 || seed > 2147483647) {
    return { ok: false, field: "seed", message: "Tohum (seed) 0 ile 2147483647 arasında tam sayı olmalı." };
  }
  const enz = cdEnzymeCheck(s.avoid_enzymes, knownEnzymes);
  if (enz.tooMany) {
    return { ok: false, field: "avoid_enzymes", message: `En fazla ${CD_MAX_ENZYMES} yasaklı enzim seçilebilir.` };
  }
  if (enz.unknown.length) {
    return { ok: false, field: "avoid_enzymes", message: `Katalogda olmayan enzim: ${enz.unknown.join(", ")}` };
  }
  return {
    ok: true,
    fasta,
    params: {
      host: String(s.host || "e_coli_316407"),
      method: s.method === "match_codon_usage" ? "match_codon_usage" : "use_best_codon",
      gc_min: Math.round(gcMinPct * 100) / 10000,
      gc_max: Math.round(gcMaxPct * 100) / 10000,
      gc_window: gcWin,
      avoid_enzymes: enz.names.join(","),
      max_homopolymer: maxHp,
      seed,
    },
  };
}

function cdReady(state) {
  return cdValidateParams(state || CD).ok;
}

function cdSummary(res) {
  if (!res || !res.before || !res.after || !res.diff) return "";
  return `CAI ${cdNum(res.before.cai, 4)} → ${cdNum(res.after.cai, 4)} (${cdSigned(res.diff.cai_delta, 4)}) · ` +
    `GC %${cdNum(res.before.gc_pct, 2)} → %${cdNum(res.after.gc_pct, 2)} · ` +
    `${res.diff.changed_codons}/${res.n_codons} kodon değişti · ${res.diff.sites_removed} yasaklı site kaldırıldı`;
}

function cdLoadSequence(fasta, label) {
  CD.sequence = cdFasta(fasta, label || "cds");
  CDX.runSeq += 1;
  CDX.err = null;
  CDX.res = null; CDX.ev = null; CDX.evErr = null;
  CDX.job = null;
  CDX.key = "";
}

/* ---------------------------------------------------------------- data loaders & engine calls */
async function cdLoadCatalogues() {
  if (!CDX.hosts && !CDX.fetchingHosts) {
    CDX.fetchingHosts = true;
    try {
      const h = await api("/api/native/codon/hosts");
      CDX.unavailableReason = (h && h.available === false)
        ? (h.unavailable_reason || "Kodon optimizasyonu için isteğe bağlı paketler kurulu değil.")
        : null;
      CDX.hosts = (h && Array.isArray(h.hosts) && h.hosts.length) ? h.hosts : CD_FALLBACK_HOSTS;
    } catch (e) {
      CDX.hosts = CD_FALLBACK_HOSTS;
    } finally {
      CDX.fetchingHosts = false;
      if (S.view === "codon") renderCodon();
    }
  }
  if (!CDX.enzymes && !CDX.fetchingEnz) {
    CDX.fetchingEnz = true;
    try { CDX.enzymes = await api("/api/native/enzymes"); }
    catch (e) { CDX.enzymes = null; }
    finally {
      CDX.fetchingEnz = false;
      if (S.view === "codon") renderCodon();
    }
  }
  if (CDX.invList === null && !CDX.fetchingInv) {
    CDX.fetchingInv = true;
    try {
      const inv = await api("/api/inventory");
      CDX.invList = (inv && Array.isArray(inv.items) ? inv.items : []).filter(x => x.kind === "dna" || x.kind === "plasmid");
    } catch (e) {
      CDX.invList = [];
    } finally {
      CDX.fetchingInv = false;
      if (S.view === "codon") renderCodon();
    }
  }
}

async function cdLoadExample() {
  if (CDX.busy) return;
  CDX.busy = true;
  if (S.view === "codon") renderCodon();
  try {
    CDX.ex = CDX.ex || await api("/api/native/examples");
    const ex = (CDX.ex["native.codon"] || {}).cds;
    if (!ex) throw new Error("sentetik örnek bulunamadı");
    CD.sequence = ex.inputs.sequence;
    if (ex.params) {
      CD.host = ex.params.host || CD.host;
      CD.method = ex.params.method || CD.method;
      CD.gc_min = Math.round((ex.params.gc_min ?? 0.35) * 100);
      CD.gc_max = Math.round((ex.params.gc_max ?? 0.65) * 100);
      CD.gc_window = ex.params.gc_window ?? 50;
      CD.avoid_enzymes = ex.params.avoid_enzymes ?? "EcoRI,BamHI,HindIII,BsaI";
      CD.max_homopolymer = ex.params.max_homopolymer ?? 5;
      CD.seed = ex.params.seed ?? 42;
    }
    CDX.runSeq += 1;
    CDX.res = null; CDX.ev = null; CDX.evErr = null;
    CDX.job = null;
    CDX.key = "";
    CDX.err = null;
    cdSave();
  } catch (e) {
    CDX.err = { message: "Örnek yüklenemedi: " + (e.message || e), field: null };
  } finally {
    CDX.busy = false;
    if (S.view === "codon") renderCodon();
  }
}

function cdPullWorkbench() {
  if (CDX.busy) { toast("Kodon optimizasyonu sürerken yeni dizi yüklenemez."); return; }
  const d = typeof doc === "function" ? doc() : null;
  if (!d) { toast("Tezgâhta açık belge yok."); return; }
  if (d.type !== "dna") { toast("Tezgâhtaki etkin belge DNA değil (protein dizisi optimize edilemez)."); return; }
  cdLoadSequence(`>${d.name || "tezgah_cds"}\n${d.seq}\n`, d.name);
  toast(`${d.name} tezgâhtan alındı.`);
  if (S.view === "codon") renderCodon();
}

async function cdPullInventory(id) {
  if (!id || CDX.busy) return;
  CDX.busy = true;
  if (S.view === "codon") renderCodon();
  try {
    const rec = await api(`/api/inventory/${encodeURIComponent(id)}`);
    cdLoadSequence(rec.fasta || `>${rec.name}\n${rec.sequence}\n`, rec.name);
    toast(`${rec.name} envanterden yüklendi.`);
  } catch (e) {
    CDX.err = { message: "Envanter kaydı alınamadı: " + (e.message || e), field: null };
  } finally {
    CDX.busy = false;
    if (S.view === "codon") renderCodon();
  }
}

function cdCurrentKey() {
  const v = cdValidateParams(CD);
  return v.ok ? (v.fasta + "\u0000" + JSON.stringify(v.params)) : "";
}

async function cdRun() {
  if (CDX.busy) return;
  const v = cdValidateParams(CD);
  if (!v.ok) {
    CDX.err = { message: v.message, field: v.field };
    if (S.view === "codon") renderCodon();
    return;
  }
  const seq = ++CDX.runSeq;
  CDX.busy = true;
  CDX.err = null;
  if (S.view === "codon") renderCodon();
  const body = { tool: "native.codon", mode: S.mode, params: v.params, inputs: { sequence: v.fasta } };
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
      if (seq !== CDX.runSeq) return;
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + encodeURIComponent(posted.id));
    }
    if (seq !== CDX.runSeq) return;
    if (j.status !== "done") {
      throw Object.assign(
        new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null }
      );
    }
    CDX.res = j.results;
    CDX.ev = j.evidence || null;
    CDX.evErr = j.evidence_error || null;
    CDX.job = j.id;
    CDX.key = v.fasta + "\u0000" + JSON.stringify(v.params);
    CDX.err = null;
  } catch (e) {
    if (seq !== CDX.runSeq) return;
    CDX.res = null; CDX.ev = null; CDX.evErr = null;
    CDX.job = null;
    CDX.key = "";
    CDX.err = { message: e.message || String(e), field: e.field || null };
  } finally {
    if (seq === CDX.runSeq) {
      CDX.busy = false;
      if (S.view === "codon") renderCodon();
    }
  }
}

async function cdSaveToInventory() {
  if (CDX.saving || !CDX.res) return;
  const res = CDX.res;
  CDX.saving = true;
  const btn = $("#cd-save-inv");
  if (btn) btn.disabled = true;
  try {
    await api("/api/inventory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: res.optimized_name || (res.name + "_opt"),
        kind: "dna",
        circular: false,
        tags: ["kodon-opt", res.host, res.method].filter(Boolean).join(","),
        notes: `Kodon optimizasyonu (${res.host_label}): CAI ${cdNum(res.before.cai, 4)} → ${cdNum(res.after.cai, 4)}, ` +
          `GC %${cdNum(res.after.gc_pct, 2)}, tohum ${res.seed}, iş ${CDX.job || "-"}`,
        sequence: res.optimized_sequence,
        source: "native.codon",
      }),
    });
    CDX.invList = null;
    if (typeof INVX === "object" && INVX) INVX.data = null;
    toast(`${res.optimized_name} envantere kaydedildi (var/state.db).`);
    if (S.view === "codon") cdLoadCatalogues();
  } catch (e) {
    toast("Envantere kaydedilemedi: " + (e.message || e));
  } finally {
    CDX.saving = false;
    const b2 = $("#cd-save-inv");
    if (b2) b2.disabled = false;
  }
}

function cdOpenResult(where) {
  if (!CDX.res) return;
  const res = CDX.res;
  const fasta = res.optimized_fasta || `>${res.optimized_name}\n${res.optimized_sequence}\n`;
  openFasta(fasta, `kodon: ${res.optimized_name}`);
  S.view = where === "map" ? "map" : "workbench";
  save();
  render();
  toast(`${res.optimized_name} ${where === "map" ? "plazmit haritasında" : "tezgâhta"} açıldı.`);
}

/* ---------------------------------------------------------------- view */
function cdSyncRunBtn() {
  const b = $("#cd-run");
  if (b) b.disabled = CDX.busy || !cdReady();
}

function renderCodon() {
  const el = $("#codon");
  if (!el) return;
  if (!CDX.hosts || !CDX.enzymes || CDX.invList === null) cdLoadCatalogues();

  const hosts = CDX.hosts || CD_FALLBACK_HOSTS;
  const enz = cdEnzymeCheck(CD.avoid_enzymes);
  const errField = f => (CDX.err && CDX.err.field === f) ? " err" : "";
  const stale = !!(CDX.res && CDX.key && CDX.key !== cdCurrentKey());
  const d = typeof doc === "function" ? doc() : null;
  const wbDna = !!(d && d.type === "dna");

  let body = "";
  if (CDX.res) {
    const r = CDX.res;
    const b = r.before || {};
    const a = r.after || {};
    const df = r.diff || {};
    const enzRows = (r.avoided_enzymes || []).map(e => `<tr>
      <td class="mono"><b>${cdEsc(e.name)}</b></td>
      <td class="mono">${cdEsc(e.site)}</td>
      <td>${cdEsc(e.before_hits)}</td>
      <td class="${e.after_hits === 0 ? "cd-ok" : "cd-warn"}">${cdEsc(e.after_hits)}</td>
    </tr>`).join("");
    const usageRows = (r.codon_usage || []).map(u => `<tr>
      <td class="mono"><b>${cdEsc(u.aa)}</b></td>
      <td class="mono">${cdEsc(u.codon)}</td>
      <td class="mono">${cdNum(u.weight, 3)}</td>
      <td class="mono">${cdNum(u.host_freq, 3)}</td>
      <td>${cdEsc(u.before_count)}</td>
      <td>${cdEsc(u.after_count)}</td>
      <td class="${u.delta > 0 ? "cd-ok" : u.delta < 0 ? "muted" : ""}">${u.delta > 0 ? "+" : ""}${cdEsc(u.delta)}</td>
    </tr>`).join("");

    const winNote = r.gc_window > 0 && a.min_gc_window_pct != null
      ? `Pencere (${r.gc_window} nt): %${cdNum(a.min_gc_window_pct, 1)}–%${cdNum(a.max_gc_window_pct, 1)}`
      : "Pencere kısıtı kapalı";

    body = `
      ${stale ? `<div class="warns" role="status">Girdiler veya parametreler son koşudan sonra değişti; güncel sonuç için yeniden çalıştırın.</div>` : ""}
      ${r.stop_codon_changed ? `<div class="warns" role="status">Not: Terminal durdurma kodonu <code>${cdEsc(r.original_stop_codon)}</code> → <code>${cdEsc(r.optimized_stop_codon)}</code> olarak hedef konakta tercih edilen eşanlamlı durdurma kodonuna dönüştürüldü (protein çevirisi korunur).</div>` : ""}
      <div class="cd-head">
        <div>
          <h3 class="cd-title">${cdEsc(r.optimized_name)}</h3>
          <p class="muted cd-sub">${cdEsc(r.host_label)} · ${cdEsc(r.method === "match_codon_usage" ? "Konak dağılımı eşleme" : "En yüksek CAI")} · ${cdEsc(r.length_nt)} nt (${cdEsc(r.protein_length)} aa${r.has_terminal_stop ? " + stop" : ""}) · tohum ${cdEsc(r.seed)}</p>
        </div>
        <div class="cd-badges">
          <span class="badge ${r.translation_verified ? "ok" : "err"}">${r.translation_verified ? "✓ Çeviri %100 özdeş (Tablo 1)" : "Çeviri uyuşmadı"}</span>
          <span class="badge ${r.all_constraints_passed ? "ok" : "warn"}">${r.all_constraints_passed ? "✓ Tüm kısıtlar sağlandı" : "Kısmi kısıt"}</span>
        </div>
      </div>
      ${verifStrip(CDX.job, CDX.ev, CDX.evErr)}


      <div class="cd-kpis">
        <div class="cd-kpi">
          <span class="muted">CAI (Sharp &amp; Li 1987)</span>
          <strong>${cdNum(b.cai, 4)} → ${cdNum(a.cai, 4)}</strong>
          <span class="${df.cai_delta >= 0 ? "cd-ok" : "cd-warn"}">${cdSigned(df.cai_delta, 4)}</span>
        </div>
        <div class="cd-kpi">
          <span class="muted">GC içeriği</span>
          <strong>%${cdNum(b.gc_pct, 2)} → %${cdNum(a.gc_pct, 2)}</strong>
          <span class="muted">${cdEsc(winNote)}</span>
        </div>
        <div class="cd-kpi">
          <span class="muted">Değişen kodon</span>
          <strong>${cdEsc(df.changed_codons)} / ${cdEsc(r.n_codons)} (%${cdNum(df.changed_codons_pct, 1)})</strong>
          <span class="muted">${cdEsc(df.changed_nt)} nt (%${cdNum(df.changed_nt_pct, 1)})</span>
        </div>
        <div class="cd-kpi">
          <span class="muted">Yasaklı siteler / Nadir kodon</span>
          <strong>${cdEsc(b.forbidden_site_total)} → ${cdEsc(a.forbidden_site_total)} site</strong>
          <span class="muted">Nadir (&lt;%10): %${cdNum(b.rare_codon_pct, 1)} → %${cdNum(a.rare_codon_pct, 1)} · maxHP ${cdEsc(b.max_homopolymer_run)} → ${cdEsc(a.max_homopolymer_run)}</span>
        </div>
      </div>

      <label class="dg-f cd-seqout">Optimize edilmiş DNA dizisi (FASTA)
        <textarea id="cd-opt-out" class="in mono cl-in" rows="5" readonly spellcheck="false">${cdEsc(r.optimized_fasta)}</textarea>
      </label>

      <div class="row cd-actions">
        <button type="button" class="btn primary sm" id="cd-open-wb">Tezgâhta aç</button>
        <button type="button" class="btn ghost sm" id="cd-open-map">Haritada aç</button>
        <button type="button" class="btn ghost sm" id="cd-save-inv" ${CDX.saving ? "disabled" : ""}>Envantere kaydet</button>
        <button type="button" class="btn ghost sm" id="cd-copy">FASTA kopyala</button>
      </div>

      ${(r.avoided_enzymes || []).length ? `<div class="cd-sec">
        <h4>Yasaklı kısıtlama siteleri (${cdEsc(df.sites_removed)} kaldırıldı)</h4>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Enzim</th><th>Tanıma dizisi</th><th>Önce</th><th>Sonra</th></tr></thead>
          <tbody>${enzRows}</tbody>
        </table></div>
      </div>` : ""}

      <details class="cd-sec">
        <summary>Kodon kullanım tablosu (${cdEsc((r.codon_usage || []).length)} kodon)</summary>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>AA</th><th>Kodon</th><th>w<sub>i</sub></th><th>Konak f</th><th>Önce</th><th>Sonra</th><th>Δ</th></tr></thead>
          <tbody>${usageRows}</tbody>
        </table></div>
      </details>

      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${cdEsc(encodeURIComponent(CDX.job || ""))}/file/optimized.fasta" download>Optimize FASTA</a>
        <a class="btn ghost sm" href="/api/jobs/${cdEsc(encodeURIComponent(CDX.job || ""))}/export/csv" download>Kodon tablosu (CSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${cdEsc(encodeURIComponent(CDX.job || ""))}/export/json" download>Sonuç (JSON)</a>
        <a class="btn ghost sm" href="/api/jobs/${cdEsc(encodeURIComponent(CDX.job || ""))}/report" target="_blank" rel="noopener">Koşu raporu</a>
        <span class="muted mono">iş ${cdEsc(CDX.job)}</span>
      </div>`;
  } else {
    body = `<p class="muted">Tek okuma çerçeveli bir kodlama dizisi (CDS, uzunluğu 3'ün katı, iç durdurma kodonu olmadan) yapıştırın veya Envanter / Tezgâhtan seçin. Motor, hedef konak için kodonları optimize eder, protein çevirisinin %100 korunduğunu bağımsız doğrular ve önce/sonra CAI, GC% ve kaldırılan kısıtlama sitelerini raporlar.</p>`;
  }

  const invOpts = (CDX.invList || []).map(it =>
    `<option value="${cdEsc(it.id)}">${cdEsc(it.name)} (${cdEsc(it.length)} ${it.kind === "plasmid" ? "bç" : "nt"})</option>`
  ).join("");

  el.innerHTML = `<div class="nt">
    <h2 class="nt-task">Kodon optimizasyonu ve kodon kullanımı (CAI)</h2>
    <p class="nt-lead"><b>Protein dizisini kesin koruyarak hedef konak için eşanlamlı kodonları optimize eder, yasaklı kesim sitelerini ve homopolimerleri temizler.</b>
      Yalnız yerelde paketli 9 kodon tablosu kullanılır; dış ağ bağlantısı yoktur.</p>
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="Kodon optimizasyon girdileri">
        <div class="cd-srcbar">
          <button type="button" class="btn ghost sm" id="cd-ex" ${CDX.busy ? "disabled" : ""}>Sentetik örneği yükle</button>
          <button type="button" class="btn ghost sm" id="cd-wb" ${!wbDna || CDX.busy ? "disabled" : ""} title="${wbDna ? "Tezgâhtaki etkin DNA belgesini al" : "Tezgâhta açık DNA belgesi yok"}">Tezgâhtan al</button>
          ${invOpts ? `<select class="in cd-invsel" id="cd-inv-pick" aria-label="Envanterden DNA seç" ${CDX.busy ? "disabled" : ""}><option value="">Envanterden yükle…</option>${invOpts}</select>` : ""}
        </div>

        <label class="dg-f">Kodlama dizisi (CDS — FASTA veya düz ACGT, 3'ün katı)
          <textarea id="cd-seq" class="in mono cl-in${errField("sequence")}" rows="6" spellcheck="false"
            autocomplete="off" placeholder=">ornek_cds&#10;ATGAGACTA…">${cdEsc(CD.sequence)}</textarea></label>

        <div class="cd-grid">
          <label class="dg-f">Konak organizma (yerel tablo)
            <select id="cd-host" class="in${errField("host")}">
              ${hosts.map(h => `<option value="${cdEsc(h.id)}" ${CD.host === h.id ? "selected" : ""}>${cdEsc(h.name)} (${cdEsc(h.group)})</option>`).join("")}
            </select>
          </label>
          <label class="dg-f">Optimizasyon yöntemi
            <select id="cd-method" class="in${errField("method")}">
              <option value="use_best_codon" ${CD.method === "use_best_codon" ? "selected" : ""}>En yüksek CAI (use_best_codon)</option>
              <option value="match_codon_usage" ${CD.method === "match_codon_usage" ? "selected" : ""}>Konak dağılımını eşle (match_codon_usage)</option>
            </select>
          </label>
        </div>

        <div class="cd-grid3">
          <label class="dg-f">Min GC (%)
            <input id="cd-gcmin" type="number" min="15" max="85" step="1" class="in mono${errField("gc_min")}" value="${cdEsc(CD.gc_min)}">
          </label>
          <label class="dg-f">Maks GC (%)
            <input id="cd-gcmax" type="number" min="15" max="85" step="1" class="in mono${errField("gc_max")}" value="${cdEsc(CD.gc_max)}">
          </label>
          <label class="dg-f">GC penceresi (nt, 0=kapalı)
            <input id="cd-gcwin" type="number" min="0" max="500" step="5" class="in mono${errField("gc_window")}" value="${cdEsc(CD.gc_window)}">
          </label>
        </div>

        <label class="dg-f">Kaçınılacak kısıtlama enzimleri (virgülle, en fazla 20)
          <input id="cd-enz" class="in mono${errField("avoid_enzymes")}" value="${cdEsc(CD.avoid_enzymes)}" spellcheck="false" autocomplete="off" placeholder="EcoRI,BamHI,HindIII,BsaI">
        </label>
        <div class="lc-chips">
          ${CD_PRESETS.map((p, i) => `<button type="button" class="btn ghost sm" data-cdpreset="${i}" ${CDX.busy ? "disabled" : ""}>${cdEsc(p.label)}</button>`).join("")}
        </div>
        <p class="muted cl-enzinfo">${CDX.enzymes
          ? `${cdEsc(CDX.enzymes.enzymes.length)} enzim katalogda · seçili: ${cdEsc(enz.names.length)}/${CD_MAX_ENZYMES}`
          : "Enzim kataloğu yükleniyor…"}${enz.unknown.length ? ` · <span class="err-t">bilinmeyen: ${cdEsc(enz.unknown.join(", "))}</span>` : ""}</p>

        <div class="cd-grid">
          <label class="dg-f">Maks. homopolimer (0=kapalı, 4–12)
            <input id="cd-hp" type="number" min="0" max="12" step="1" class="in mono${errField("max_homopolymer")}" value="${cdEsc(CD.max_homopolymer)}">
          </label>
          <label class="dg-f">Rastgelelik tohumu (deterministik seed)
            <input id="cd-seed" type="number" min="0" max="2147483647" step="1" class="in mono${errField("seed")}" value="${cdEsc(CD.seed)}">
          </label>
        </div>

        <div class="dg-form pr-bar">
          <button type="button" class="btn primary" id="cd-run" ${CDX.busy || !cdReady() ? "disabled" : ""}>${CDX.busy ? "Optimize ediliyor…" : "Kodonları optimize et"}</button>
        </div>
        ${CDX.unavailableReason ? `<div class="warns" role="status">${cdEsc(CDX.unavailableReason)}</div>` : ""}
        ${CDX.err ? `<div class="warns err" role="alert">${cdEsc(CDX.err.message)}</div>` : ""}
        <p class="muted lc-caveat">Gizlilik: Yalnızca ayar tercihleri <code>localStorage</code>'da tutulur; DNA dizileri tarayıcı kalıcı belleğine yazılmaz ve dışarıya gönderilmez.</p>
      </section>

      <section class="nt-out" aria-live="polite">
        <div class="rcard">${body}</div>
        <details class="dg-lim"><summary>Sınırlar ve bilimsel kaynaklar</summary>
          <ul class="pm-lims">${CD_LIMITS.map(x => `<li>${cdEsc(x)}</li>`).join("")}</ul>
          <h4 class="cd-refh">Kaynaklar</h4>
          <ul class="pm-lims">${CD_REFS.map(x => `<li>${cdEsc(x)}</li>`).join("")}</ul>
        </details>
      </section>
    </div>
  </div>`;

  const on = (id, ev, fn) => { const node = $(id); if (node) node[ev] = fn; };
  on("#cd-seq", "oninput", e => { CD.sequence = e.target.value; cdSyncRunBtn(); });
  on("#cd-host", "onchange", e => { CD.host = e.target.value; cdSave(); cdSyncRunBtn(); });
  on("#cd-method", "onchange", e => { CD.method = e.target.value; cdSave(); cdSyncRunBtn(); });
  on("#cd-gcmin", "oninput", e => { CD.gc_min = e.target.value === "" ? "" : Number(e.target.value); cdSave(); cdSyncRunBtn(); });
  on("#cd-gcmax", "oninput", e => { CD.gc_max = e.target.value === "" ? "" : Number(e.target.value); cdSave(); cdSyncRunBtn(); });
  on("#cd-gcwin", "oninput", e => { CD.gc_window = e.target.value === "" ? "" : Number(e.target.value); cdSave(); cdSyncRunBtn(); });
  on("#cd-enz", "oninput", e => { CD.avoid_enzymes = e.target.value; cdSave(); cdSyncRunBtn(); });
  on("#cd-hp", "oninput", e => { CD.max_homopolymer = e.target.value === "" ? "" : Number(e.target.value); cdSave(); cdSyncRunBtn(); });
  on("#cd-seed", "oninput", e => { CD.seed = e.target.value === "" ? "" : Number(e.target.value); cdSave(); cdSyncRunBtn(); });
  on("#cd-run", "onclick", () => cdRun());
  on("#cd-ex", "onclick", () => cdLoadExample());
  on("#cd-wb", "onclick", () => cdPullWorkbench());
  on("#cd-inv-pick", "onchange", e => { if (e.target.value) cdPullInventory(e.target.value); });
  on("#cd-open-wb", "onclick", () => cdOpenResult("workbench"));
  on("#cd-open-map", "onclick", () => cdOpenResult("map"));
  on("#cd-save-inv", "onclick", () => cdSaveToInventory());
  on("#cd-copy", "onclick", () => {
    if (!CDX.res) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(CDX.res.optimized_fasta).then(() => toast("Optimize FASTA panoya kopyalandı.")).catch(() => toast("Pano erişimi reddedildi."));
    } else {
      toast("Kopyalamak için metin kutusundan seçin.");
    }
  });
  $$("[data-cdpreset]").forEach(b => b.onclick = () => {
    if (CDX.busy) return;
    const p = CD_PRESETS[Number(b.dataset.cdpreset)];
    if (!p) return;
    CD.avoid_enzymes = p.value;
    cdSave();
    renderCodon();
  });
}

function codonCommands() {
  const d = typeof doc === "function" ? doc() : null;
  const dna = !!(d && d.type === "dna");
  return [
    { l: "Kodon optimizasyonu ve CAI paneli", run: () => nav("codon") },
    { l: "Kodon — tezgâhtaki DNA dizisini optimize et", off: dna ? null : "tezgâhta açık DNA yok",
      run: () => { cdPullWorkbench(); nav("codon"); } },
    { l: "Kodon — sentetik CDS örneğini yükle", run: () => { nav("codon"); cdLoadExample(); } },
  ];
}
