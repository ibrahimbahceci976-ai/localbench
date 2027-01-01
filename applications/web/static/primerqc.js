/* LocalBench — offline primer secondary-structure QC view ("Primer QC").

   Who computes what:
     - Every Tm, GC%, ΔG, helix, loop, hairpin, self-dimer, cross-dimer and 3'-end structure comes from the
       engine (native.primerqc: nearest-neighbour thermodynamics, standard library only) through the normal
       /api/jobs endpoint, so every run produces a reproducible job plus a Biopython cross-checked evidence
       record. This module performs no thermodynamics, no base pairing and no structure search in the browser;
       it only formats numbers the engine already computed.
     - The ASCII structure diagrams shown here are the engine's own `diagram` strings, rendered verbatim.
     - Privacy: only screening preferences (assay, temperature, salt, strand concentrations, structure limits,
       ΔG thresholds, amplicon length) are stored in localStorage. Pasted or loaded primer sequences stay in
       memory for this visit only.

   Pure helpers (pqNum, pqStrictNum, pqFasta, pqReady, pqValidateParams, pqCountPrimers, pqSummary,
   pqDiagram, pqLoadSequence, primerqcCommands) are tested in node: tests/test_primerqc_panel.py. */

const PQ_KEY = "localbench-primerqc-v1";
const PQ_SETTING_KEYS = ["assay", "temp_c", "na_mm", "dnac1_nm", "dnac2_nm", "min_stem_bp", "min_loop_nt",
                         "hairpin_dg_limit", "dimer_dg_limit", "dimer_3p_dg_limit", "amplicon_bp"];
const PQ_MAX_LEN = 100;          // mirrors primerqc.MAX_LEN
const PQ_MIN_LEN = 4;            // mirrors primerqc.MIN_SCAN_LEN
const PQ_MAX_PRIMERS = 2;

const PQ_KINDS = {
  hairpin: "Saç tokası",
  self_dimer: "Kendi kendine dimer",
  self_dimer_3p: "3' ucu tutunan kendi dimeri",
  cross_dimer: "Çapraz dimer",
  cross_dimer_3p: "3' ucu tutunan çapraz dimer",
  pair_tm_diff: "Çift Tm farkı",
};

const PQ_LIMITS = [
  "Yapı modeli tek ve boşluksuz bir Watson-Crick helisidir: tümsek (bulge), iç ilmek, yanlış eşleşmiş istif, " +
    "sarkan uç (dangling end) ve yapı topluluğu (ensemble) modellenmez. Gerçek bir primerde bu motifler " +
    "ek kararlılık sağlayabilir, yani bildirilen ΔG üst sınır değil alt sınırdır.",
  "primer3/ntthal ile ölçülmüş fark (36 donmuş vaka): her bazı eşleşen dubleklerde 0,05 kcal/mol içinde " +
    "aynıdır; kısmi dimerlerde bu model 0,4–2,4 kcal/mol, saç tokalarında 0,3–3,7 kcal/mol daha az kararlı " +
    "okur. Sebep: ntthal helisin iki yanındaki tek iplikli sarkan uçları ve ilk ilmek bazını da istifler, bu " +
    "model yalnız helisi puanlar. Yani bu model primer3'ten hiçbir zaman 0,05 kcal/mol'den fazla kararlı " +
    "okumaz: primer3'ün işaretleyeceği bir yapıyı kaçırabilir, olmayan bir yapı uydurmaz. Aday sıralaması " +
    "korunduğu için varsayılan eşikler bu modelin ölçeğine göre seçilmiştir.",
  "Tuz modeli yalnız tek değerlikli Na+ içindir (dS + 0,368 · (bp−1) · ln[Na+]); Mg2+, K+, Tris ve dNTP " +
    "katkıları hesaba katılmaz. Gerçek PCR tamponunda Tm ve ΔG bu nedenle birkaç °C / kcal farklı olabilir.",
  "Helis ΔH/ΔS değerleri Biopython Tm_NN ile bağımsız olarak doğrulanır (<1e-6); ilmek başlatma terimi ve " +
    "yapı aramasının ikinci bir bağımsız uygulaması yoktur ve kanıt kaydında böyle bildirilir.",
  "Eşikler ve bantlar yayımlanmış tasarım kılavuzlarından alınmıştır ve tavsiye niteliğindedir; deney " +
    "koşulunuza göre ayarlanmaları beklenir. Hiçbir işaret tek başına primerin çalışmayacağını kanıtlamaz.",
];

const PQ_REFS = [
  "Allawi, H. T. & SantaLucia, J. Jr. (1997). Thermodynamics and NMR of internal G·T mismatches in DNA. Biochemistry, 36(34), 10581–10594. doi:10.1021/bi962590c",
  "SantaLucia, J. Jr. (1998). A unified view of polymer, dumbbell, and oligonucleotide DNA nearest-neighbor thermodynamics. PNAS, 95(4), 1460–1465. doi:10.1073/pnas.95.4.1460",
  "SantaLucia, J. Jr. & Hicks, D. (2004). The thermodynamics of DNA structural motifs. Annual Review of Biophysics and Biomolecular Structure, 33, 415–440. doi:10.1146/annurev.biophys.32.110601.141800",
  "Owczarzy, R. et al. (2004). Effects of sodium ions on DNA duplex oligomers: improved predictions of melting temperatures. Biochemistry, 43(12), 3537–3554. doi:10.1021/bi034621r",
  "Untergasser, A. et al. (2012). Primer3 — new capabilities and interfaces. Nucleic Acids Research, 40(15), e115. doi:10.1093/nar/gks596 (yalnız test zamanı karşılaştırma)",
];

const PQ = Object.assign({
  primers: "",
  assay: "standard",
  temp_c: 37,
  na_mm: 50,
  dnac1_nm: 25,
  dnac2_nm: 25,
  min_stem_bp: 3,
  min_loop_nt: 3,
  hairpin_dg_limit: -2,
  dimer_dg_limit: -9,
  dimer_3p_dg_limit: -5,
  amplicon_bp: 0,
}, (() => {
  try {
    const raw = JSON.parse(localStorage.getItem(PQ_KEY)) || {};
    const safe = {};
    for (const k of PQ_SETTING_KEYS) if (k in raw) safe[k] = raw[k];
    return safe;
  } catch (e) { return {}; }
})());

// Never persisted
const PQX = {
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

function pqEsc(s) {
  return typeof esc === "function"
    ? esc(s)
    : String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
}

function pqSave() {
  try {
    // Only non-sequence preferences go to localStorage (privacy rule: primer DNA never leaves session memory).
    const out = {};
    for (const k of PQ_SETTING_KEYS) out[k] = PQ[k];
    localStorage.setItem(PQ_KEY, JSON.stringify(out));
  } catch (e) { /* storage unavailable: works in memory */ }
}

/* ---------------------------------------------------------------- pure helpers */
function pqNum(v, digits) {
  if (v == null || v === "" || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  const s = typeof digits === "number" ? n.toFixed(digits) : String(n);
  return s.replace(".", ",");
}

function pqStrictNum(v) {
  if (v === "" || v == null || typeof v === "boolean") return NaN;
  if (typeof v === "string" && v.trim() === "") return NaN;
  const n = Number(v);
  return Number.isFinite(n) ? n : NaN;
}

/* Normalise pasted text into FASTA. Bare sequences become one record; two bare lines become fwd + rev. */
function pqFasta(text) {
  const t = String(text == null ? "" : text).replace(/\r\n/g, "\n").trim();
  if (!t) return "";
  if (t.startsWith(">")) return t + "\n";
  const lines = t.split("\n").map(x => x.replace(/\s+/g, "").toUpperCase()).filter(Boolean);
  if (!lines.length) return "";
  const names = ["ileri_primer", "geri_primer"];
  return lines.map((s, i) => ">" + (names[i] || "primer_" + (i + 1)) + "\n" + s + "\n").join("");
}

/* Count records and report the shortest/longest so the panel can refuse out-of-window input before posting. */
function pqCountPrimers(fasta) {
  const out = { n: 0, lengths: [], tooLong: [], tooShort: [], bad: [] };
  const text = String(fasta == null ? "" : fasta);
  let cur = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith(">")) {
      cur = { name: line.slice(1).trim().split(/\s+/)[0] || ("primer_" + (out.n + 1)), seq: "" };
      out.n += 1;
      out.lengths.push(cur);
      continue;
    }
    if (!cur) { cur = { name: "primer_1", seq: "" }; out.n += 1; out.lengths.push(cur); }
    cur.seq += line.replace(/\s+/g, "").toUpperCase();
  }
  for (const rec of out.lengths) {
    if (/[^ACGT]/.test(rec.seq)) out.bad.push(rec.name);
    else if (rec.seq.length > PQ_MAX_LEN) out.tooLong.push(rec.name);
    else if (rec.seq.length < PQ_MIN_LEN) out.tooShort.push(rec.name);
  }
  return out;
}

function pqValidateParams(state) {
  const s = state || PQ;
  const fasta = pqFasta(s.primers);
  if (!fasta) return { ok: false, field: "primers", message: "En az bir primer dizisi gerekli." };
  const cnt = pqCountPrimers(fasta);
  if (cnt.n > PQ_MAX_PRIMERS) {
    return { ok: false, field: "primers", message: `En fazla ${PQ_MAX_PRIMERS} primer taranabilir (ileri ve geri); ${cnt.n} kayıt verildi.` };
  }
  if (cnt.bad.length) {
    return { ok: false, field: "primers", message: `Yalnızca A, C, G, T kabul edilir; geçersiz baz: ${cnt.bad.join(", ")}` };
  }
  if (cnt.tooLong.length) {
    return { ok: false, field: "primers", message: `İkincil yapı taraması için sınır ${PQ_MAX_LEN} nt; çok uzun: ${cnt.tooLong.join(", ")}` };
  }
  if (cnt.tooShort.length) {
    return { ok: false, field: "primers", message: `En az ${PQ_MIN_LEN} nt gerekir; çok kısa: ${cnt.tooShort.join(", ")}` };
  }

  const num = (key, lo, hi, label, integer) => {
    const v = pqStrictNum(s[key]);
    if (!Number.isFinite(v) || v < lo || v > hi || (integer && !Number.isInteger(v))) {
      return { field: key, message: `${label} ${pqNum(lo)} ile ${pqNum(hi)} arasında${integer ? " tam sayı" : ""} olmalı.` };
    }
    return null;
  };
  const checks = [
    num("temp_c", -273, 150, "ΔG sıcaklığı (°C)", false),
    num("na_mm", 1, 1000, "Na+ derişimi (mM)", false),
    num("dnac1_nm", 0.01, 1000000, "Yüksek derişimli iplik (nM)", false),
    num("dnac2_nm", 0, 1000000, "Düşük derişimli iplik (nM)", false),
    num("min_stem_bp", 2, 30, "En küçük helis (bp)", true),
    num("min_loop_nt", 3, 30, "En küçük ilmek (nt)", true),
    num("hairpin_dg_limit", -100, 0, "Saç tokası ΔG sınırı (kcal/mol)", false),
    num("dimer_dg_limit", -100, 0, "Dimer ΔG sınırı (kcal/mol)", false),
    num("dimer_3p_dg_limit", -100, 0, "3' dimer ΔG sınırı (kcal/mol)", false),
    num("amplicon_bp", 0, 1000000, "Beklenen amplikon (bp)", true),
  ];
  for (const c of checks) if (c) return { ok: false, field: c.field, message: c.message };

  const d1 = pqStrictNum(s.dnac1_nm);
  const d2 = pqStrictNum(s.dnac2_nm);
  // Mirrors primerqc.parse_params exactly: the strand concentration k = (dnac1 - dnac2/2) must stay positive.
  if (d1 - d2 / 2 <= 0) {
    return { ok: false, field: "dnac2_nm", message: "İplik 1, İplik 2'nin yarısından büyük olmalı (iplik derişimi pozitif kalsın)." };
  }
  return {
    ok: true,
    fasta,
    n: cnt.n,
    params: {
      assay: s.assay === "qpcr" ? "qpcr" : "standard",
      temp_c: pqStrictNum(s.temp_c),
      na_mm: pqStrictNum(s.na_mm),
      dnac1_nm: d1,
      dnac2_nm: d2,
      min_stem_bp: pqStrictNum(s.min_stem_bp),
      min_loop_nt: pqStrictNum(s.min_loop_nt),
      hairpin_dg_limit: pqStrictNum(s.hairpin_dg_limit),
      dimer_dg_limit: pqStrictNum(s.dimer_dg_limit),
      dimer_3p_dg_limit: pqStrictNum(s.dimer_3p_dg_limit),
      amplicon_bp: pqStrictNum(s.amplicon_bp),
    },
  };
}

function pqReady(state) {
  return pqValidateParams(state || PQ).ok;
}

function pqSummary(res) {
  if (!res || !Array.isArray(res.primers)) return "";
  const parts = [`${res.n_primers} primer · ${res.assay_label}`];
  for (const p of res.primers) {
    parts.push(`${p.name}: Tm ${pqNum(p.tm_c, 2)} °C, GC %${pqNum(p.gc_percent, 1)}`);
  }
  if (res.pair) parts.push(`Tm farkı ${pqNum(res.pair.tm_diff_c, 2)} °C`);
  parts.push(res.clean ? "işaret yok" : `${res.n_flags} işaret`);
  return parts.join(" · ");
}

/* The engine emits `diagram` as a list of pre-aligned lines; a <pre> block needs them newline-joined
   (String(array) would comma-join them and destroy the base-to-base alignment). */
function pqDiagram(st) {
  const d = st && st.diagram;
  if (Array.isArray(d)) return d.join("\n");
  return d == null ? "" : String(d);
}

function pqLoadSequence(fasta) {
  PQ.primers = pqFasta(fasta);
  PQX.runSeq += 1;
  PQX.err = null;
  PQX.res = null; PQX.ev = null; PQX.evErr = null;
  PQX.job = null;
  PQX.key = "";
}

/* ---------------------------------------------------------------- data loaders & engine calls */
async function pqLoadInventory() {
  if (PQX.invList !== null || PQX.fetchingInv) return;
  PQX.fetchingInv = true;
  try {
    const inv = await api("/api/inventory");
    PQX.invList = (inv && Array.isArray(inv.items) ? inv.items : [])
      .filter(x => (x.kind === "primer" || x.kind === "dna") && Number(x.length) <= PQ_MAX_LEN);
  } catch (e) {
    PQX.invList = [];
  } finally {
    PQX.fetchingInv = false;
    if (S.view === "primerqc") renderPrimerqc();
  }
}

async function pqLoadExample(which) {
  if (PQX.busy) return;
  PQX.busy = true;
  if (S.view === "primerqc") renderPrimerqc();
  try {
    PQX.ex = PQX.ex || await api("/api/native/examples");
    const ex = (PQX.ex["native.primerqc"] || {})[which || "problem"];
    if (!ex) throw new Error("sentetik örnek bulunamadı");
    PQ.primers = ex.inputs.primers;
    if (ex.params) for (const k of PQ_SETTING_KEYS) if (k in ex.params) PQ[k] = ex.params[k];
    PQX.runSeq += 1;
    PQX.res = null; PQX.ev = null; PQX.evErr = null;
    PQX.job = null;
    PQX.key = "";
    PQX.err = null;
    pqSave();
  } catch (e) {
    PQX.err = { message: "Örnek yüklenemedi: " + (e.message || e), field: null };
  } finally {
    PQX.busy = false;
    if (S.view === "primerqc") renderPrimerqc();
  }
}

function pqPullWorkbench() {
  if (PQX.busy) { toast("Tarama sürerken yeni dizi yüklenemez."); return; }
  const d = typeof doc === "function" ? doc() : null;
  if (!d) { toast("Tezgâhta açık belge yok."); return; }
  if (d.type !== "dna") { toast("Tezgâhtaki etkin belge DNA değil."); return; }
  if ((d.seq || "").length > PQ_MAX_LEN) {
    toast(`Tezgâhtaki dizi ${d.seq.length} nt; primer taraması için sınır ${PQ_MAX_LEN} nt.`);
    return;
  }
  pqLoadSequence(`>${d.name || "tezgah_primer"}\n${d.seq}\n`);
  toast(`${d.name} tezgâhtan alındı.`);
  if (S.view === "primerqc") renderPrimerqc();
}

/* Primers designed in the Primer panel feed straight into QC without a round trip through the inventory. */
function pqPullPrimerPanel() {
  if (PQX.busy) { toast("Tarama sürerken yeni dizi yüklenemez."); return; }
  const r = (typeof PRMX === "object" && PRMX) ? PRMX.res : null;
  const pair = r && Array.isArray(r.primers) ? r.primers.slice(0, 2) : null;
  if (!pair || !pair.length) { toast("Primer panelinde hazır bir sonuç yok."); return; }
  pqLoadSequence(pair.map(p => `>${p.name || p.role || "primer"}\n${p.sequence}\n`).join(""));
  toast(`${pair.length} primer, primer panelinden alındı.`);
  if (S.view === "primerqc") renderPrimerqc();
}

async function pqPullInventory(id) {
  if (!id || PQX.busy) return;
  PQX.busy = true;
  if (S.view === "primerqc") renderPrimerqc();
  try {
    const rec = await api(`/api/inventory/${encodeURIComponent(id)}`);
    pqLoadSequence(rec.fasta || `>${rec.name}\n${rec.sequence}\n`);
    toast(`${rec.name} envanterden yüklendi.`);
  } catch (e) {
    PQX.err = { message: "Envanter kaydı alınamadı: " + (e.message || e), field: null };
  } finally {
    PQX.busy = false;
    if (S.view === "primerqc") renderPrimerqc();
  }
}

function pqCurrentKey() {
  const v = pqValidateParams(PQ);
  return v.ok ? (v.fasta + "\u0000" + JSON.stringify(v.params)) : "";
}

async function pqRun() {
  if (PQX.busy) return;
  const v = pqValidateParams(PQ);
  if (!v.ok) {
    PQX.err = { message: v.message, field: v.field };
    if (S.view === "primerqc") renderPrimerqc();
    return;
  }
  const seq = ++PQX.runSeq;
  PQX.busy = true;
  PQX.err = null;
  if (S.view === "primerqc") renderPrimerqc();
  const body = { tool: "native.primerqc", mode: S.mode, params: v.params, inputs: { primers: v.fasta } };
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
      if (seq !== PQX.runSeq) return;
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + encodeURIComponent(posted.id));
    }
    if (seq !== PQX.runSeq) return;
    if (j.status !== "done") {
      throw Object.assign(
        new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null }
      );
    }
    PQX.res = j.results;
    PQX.ev = j.evidence || null;
    PQX.evErr = j.evidence_error || null;
    PQX.job = j.id;
    PQX.key = v.fasta + "\u0000" + JSON.stringify(v.params);
    PQX.err = null;
  } catch (e) {
    if (seq !== PQX.runSeq) return;
    PQX.res = null; PQX.ev = null; PQX.evErr = null;
    PQX.job = null;
    PQX.key = "";
    PQX.err = { message: e.message || String(e), field: e.field || null };
  } finally {
    if (seq === PQX.runSeq) {
      PQX.busy = false;
      if (S.view === "primerqc") renderPrimerqc();
    }
  }
}

async function pqSaveToInventory() {
  if (PQX.saving || !PQX.res) return;
  const res = PQX.res;
  PQX.saving = true;
  const btn = $("#pq-save-inv");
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
          tags: ["primer-qc", res.assay, res.clean ? "temiz" : "isaretli"].filter(Boolean).join(","),
          notes: `Primer QC (${res.assay_label}): Tm ${pqNum(p.tm_c, 2)} °C, GC %${pqNum(p.gc_percent, 1)}, ` +
            `saç tokası ΔG ${p.hairpin ? pqNum(p.hairpin.dg_kcal, 2) : "yok"}, ` +
            `kendi dimeri ΔG ${p.self_dimer ? pqNum(p.self_dimer.dg_kcal, 2) : "yok"} kcal/mol, iş ${PQX.job || "-"}`,
          sequence: p.sequence,
          source: "native.primerqc",
        }),
      });
    }
    PQX.invList = null;
    if (typeof INVX === "object" && INVX) INVX.data = null;
    toast(`${res.primers.length} primer envantere kaydedildi (var/state.db).`);
    if (S.view === "primerqc") pqLoadInventory();
  } catch (e) {
    toast("Envantere kaydedilemedi: " + (e.message || e));
  } finally {
    PQX.saving = false;
    const b2 = $("#pq-save-inv");
    if (b2) b2.disabled = false;
  }
}

/* ---------------------------------------------------------------- view */
function pqSyncRunBtn() {
  const b = $("#pq-run");
  if (b) b.disabled = PQX.busy || !pqReady();
}

function pqStructCard(title, st, limit, note) {
  if (!st) {
    return `<div class="pq-struct pq-none">
      <div class="pq-struct-h"><b>${pqEsc(title)}</b><span class="badge ok">yapı yok</span></div>
      <p class="muted">Eşiklerin üzerinde bir helis bulunamadı.</p>
    </div>`;
  }
  const flagged = limit != null && Number(st.dg_kcal) <= Number(limit) + 1e-9;
  const geom = st.stem_bp != null
    ? `${pqEsc(st.stem_bp)} bp gövde · ${pqEsc(st.loop_nt)} nt ilmek`
    : `${pqEsc(st.bp)} bp helis${st.three_prime_anchored ? " · 3' ucu tutunuyor" : ""}`;
  return `<div class="pq-struct${flagged ? " pq-flagged" : ""}">
    <div class="pq-struct-h">
      <b>${pqEsc(title)}</b>
      <span class="badge ${flagged ? "warn" : "ok"}">ΔG ${pqNum(st.dg_kcal, 2)} kcal/mol</span>
      <span class="muted">${geom}</span>
    </div>
    <pre class="pq-dia mono">${pqEsc(pqDiagram(st))}</pre>
    <p class="muted pq-thermo">ΔH ${pqNum(st.helix_dh_kcal, 1)} kcal/mol · ΔS ${pqNum(st.helix_ds_cal, 1)} cal/(mol·K)${
      st.loop_dg_kcal != null ? ` · ilmek ΔG ${pqNum(st.loop_dg_kcal, 2)} kcal/mol` : ""
    }${note ? " · " + pqEsc(note) : ""}</p>
  </div>`;
}

function pqPrimerCard(p, res) {
  const c = res.conditions || {};
  const adv = (p.advisories || []).map(a => `<li>${pqEsc(a)}</li>`).join("");
  return `<div class="pq-pcard">
    <div class="pq-phead">
      <h4 class="pq-pname">${pqEsc(p.name)} <span class="muted">(${pqEsc(p.role === "reverse" ? "geri" : "ileri")})</span></h4>
      <span class="mono pq-pseq">5'-${pqEsc(p.sequence)}-3'</span>
    </div>
    <div class="pq-pkpis">
      <div><span class="muted">Uzunluk</span><strong>${pqEsc(p.length_nt)} nt</strong></div>
      <div><span class="muted">Tm (NN)</span><strong>${pqNum(p.tm_c, 2)} °C</strong></div>
      <div><span class="muted">GC</span><strong>%${pqNum(p.gc_percent, 1)}</strong></div>
      <div><span class="muted">3' GC tutamağı</span><strong>${pqEsc(p.gc_clamp_3p)}/5</strong></div>
      <div><span class="muted">En uzun tekrar</span><strong>${pqEsc(p.max_run_nt)}×${pqEsc(p.max_run_base || "-")}</strong></div>
    </div>
    <div class="pq-structs">
      ${pqStructCard("Saç tokası", p.hairpin, c.hairpin_dg_limit)}
      ${pqStructCard("Kendi kendine dimer", p.self_dimer, c.dimer_dg_limit)}
      ${pqStructCard("3' ucu tutunan kendi dimeri", p.self_dimer_3p, c.dimer_3p_dg_limit)}
    </div>
    ${adv ? `<ul class="pq-adv">${adv}</ul>` : ""}
  </div>`;
}

function renderPrimerqc() {
  const el = $("#primerqc");
  if (!el) return;
  if (PQX.invList === null) pqLoadInventory();

  const errField = f => (PQX.err && PQX.err.field === f) ? " err" : "";
  const stale = !!(PQX.res && PQX.key && PQX.key !== pqCurrentKey());
  const d = typeof doc === "function" ? doc() : null;
  const wbDna = !!(d && d.type === "dna" && (d.seq || "").length <= PQ_MAX_LEN);
  const prReady = !!(typeof PRMX === "object" && PRMX && PRMX.res && Array.isArray(PRMX.res.primers) && PRMX.res.primers.length);

  let body = "";
  if (PQX.res) {
    const r = PQX.res;
    const c = r.conditions || {};
    const flagRows = (r.flags || []).map(f => `<tr>
      <td>${pqEsc(f.primer)}</td>
      <td>${pqEsc(PQ_KINDS[f.kind] || f.kind)}</td>
      <td class="mono">${f.dg_kcal == null ? "—" : pqNum(f.dg_kcal, 2)}</td>
      <td class="mono muted">${f.limit_kcal == null ? "—" : pqNum(f.limit_kcal, 2)}</td>
      <td>${pqEsc(f.message)}</td>
    </tr>`).join("");

    body = `
      ${stale ? `<div class="warns" role="status">Girdiler veya parametreler son koşudan sonra değişti; güncel sonuç için yeniden çalıştırın.</div>` : ""}
      <div class="pq-head">
        <div>
          <h3 class="pq-title">${pqEsc(r.n_primers)} primer tarandı — ${pqEsc(r.assay_label)}</h3>
          <p class="muted pq-sub">${pqNum(c.temp_c, 0)} °C · Na+ ${pqNum(c.na_mm, 0)} mM · iplikler ${pqNum(c.dnac1_nm, 0)}/${pqNum(c.dnac2_nm, 0)} nM · en küçük helis ${pqEsc(c.min_stem_bp)} bp · en küçük ilmek ${pqEsc(c.min_loop_nt)} nt</p>
        </div>
        <div class="pq-badges">
          <span class="badge ${r.clean ? "ok" : "warn"}">${r.clean ? "✓ Eşiklerin altında işaret yok" : `${pqEsc(r.n_flags)} işaret`}</span>
          ${r.pair ? `<span class="badge ${r.pair.within_tm_diff ? "ok" : "warn"}">Tm farkı ${pqNum(r.pair.tm_diff_c, 2)} / ${pqNum(r.pair.max_tm_diff_c, 1)} °C</span>` : ""}
          ${r.amplicon ? `<span class="badge ${r.amplicon.within_band ? "ok" : "warn"}">Amplikon ${pqEsc(r.amplicon.length_bp)} bp (${pqEsc(r.amplicon.band_bp[0])}–${pqEsc(r.amplicon.band_bp[1])})</span>` : ""}
        </div>
      </div>
      ${verifStrip(PQX.job, PQX.ev, PQX.evErr)}


      ${flagRows ? `<div class="pq-sec">
        <h4>İşaretler (tavsiye eşikleri)</h4>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Primer</th><th>Tür</th><th>ΔG</th><th>Sınır</th><th>Açıklama</th></tr></thead>
          <tbody>${flagRows}</tbody>
        </table></div>
      </div>` : `<p class="pq-ok-note">Verilen eşiklerde saç tokası, kendi kendine dimer veya çapraz dimer işareti bulunmadı. Bu, yapı olmadığını değil, bulunan en kararlı yapıların eşiklerin üzerinde kaldığını gösterir.</p>`}

      ${(r.primers || []).map(p => pqPrimerCard(p, r)).join("")}

      ${r.pair ? `<div class="pq-sec">
        <h4>Çift analizi</h4>
        <div class="pq-pkpis">
          <div><span class="muted">Tm farkı</span><strong class="${r.pair.within_tm_diff ? "cd-ok" : "cd-warn"}">${pqNum(r.pair.tm_diff_c, 2)} °C</strong></div>
          <div><span class="muted">GC farkı</span><strong>%${pqNum(r.pair.gc_diff_percent, 1)}</strong></div>
          <div><span class="muted">Uzunluk farkı</span><strong>${pqEsc(r.pair.length_diff_nt)} nt</strong></div>
        </div>
        <div class="pq-structs">
          ${pqStructCard("Çapraz dimer (ileri × geri)", r.pair.cross_dimer, c.dimer_dg_limit)}
          ${pqStructCard("3' ucu tutunan çapraz dimer", r.pair.cross_dimer_3p, c.dimer_3p_dg_limit, "primer-dimer ürünü riski")}
        </div>
      </div>` : `<p class="muted pq-sec">Çapraz dimer ve Tm farkı yalnız iki primer verildiğinde hesaplanır.</p>`}

      <div class="row cd-actions">
        <button type="button" class="btn ghost sm" id="pq-save-inv" ${PQX.saving ? "disabled" : ""}>Primerleri envantere kaydet</button>
        <button type="button" class="btn ghost sm" id="pq-copy">Yapı raporunu kopyala</button>
      </div>

      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${pqEsc(encodeURIComponent(PQX.job || ""))}/file/structures.txt" download>Yapı diyagramları (TXT)</a>
        <a class="btn ghost sm" href="/api/jobs/${pqEsc(encodeURIComponent(PQX.job || ""))}/export/csv" download>Primer tablosu (CSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${pqEsc(encodeURIComponent(PQX.job || ""))}/export/json" download>Sonuç (JSON)</a>
        <a class="btn ghost sm" href="/api/jobs/${pqEsc(encodeURIComponent(PQX.job || ""))}/report" target="_blank" rel="noopener">Koşu raporu</a>
        ${typeof whyOpen === "function" ? `<button type="button" class="btn ghost sm" id="pq-why">Neden?</button>` : ""}
        <span class="muted mono">iş ${pqEsc(PQX.job)}</span>
      </div>`;
  } else {
    body = `<p class="muted">Bir ya da iki primer dizisi (FASTA veya düz ACGT, en çok ${PQ_MAX_LEN} nt) yapıştırın. Motor en kararlı saç tokasını, kendi kendine dimeri ve — iki primer verilirse — çapraz dimeri arar; her yapı için ΔG, ΔH, ΔS ve baz-baz ASCII diyagramı üretir, 3' ucu tutunan yapıları ayrıca işaretler.</p>`;
  }

  const invOpts = (PQX.invList || []).map(it =>
    `<option value="${pqEsc(it.id)}">${pqEsc(it.name)} (${pqEsc(it.length)} nt)</option>`
  ).join("");

  el.innerHTML = `<div class="nt">
    <h2 class="nt-task">Primer ikincil yapı kontrolü (saç tokası, dimer, qPCR bantları)</h2>
    <p class="nt-lead"><b>Primerleri saç tokası, kendi kendine dimer ve çapraz dimer için tarar; 3' ucu tutunan yapıları ayrı işaretler.</b>
      Termodinamik yakın-komşu (nearest-neighbour) parametreleriyle yerelde hesaplanır; helis ΔH/ΔS değerleri her koşuda Biopython ile çapraz kontrol edilir.</p>
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="Primer QC girdileri">
        <div class="cd-srcbar">
          <button type="button" class="btn ghost sm" id="pq-ex" ${PQX.busy ? "disabled" : ""}>Sorunlu örnek</button>
          <button type="button" class="btn ghost sm" id="pq-ex-clean" ${PQX.busy ? "disabled" : ""}>Temiz örnek</button>
          <button type="button" class="btn ghost sm" id="pq-pr" ${!prReady || PQX.busy ? "disabled" : ""} title="${prReady ? "Primer panelindeki son çifti al" : "Primer panelinde hazır sonuç yok"}">Primer panelinden al</button>
          <button type="button" class="btn ghost sm" id="pq-wb" ${!wbDna || PQX.busy ? "disabled" : ""} title="${wbDna ? "Tezgâhtaki etkin DNA belgesini al" : "Tezgâhta uygun DNA belgesi yok"}">Tezgâhtan al</button>
          ${invOpts ? `<select class="in cd-invsel" id="pq-inv-pick" aria-label="Envanterden primer seç" ${PQX.busy ? "disabled" : ""}><option value="">Envanterden yükle…</option>${invOpts}</select>` : ""}
        </div>

        <label class="dg-f">Primer dizileri (bir veya iki; FASTA ya da satır başına bir dizi)
          <textarea id="pq-seq" class="in mono cl-in${errField("primers")}" rows="5" spellcheck="false"
            autocomplete="off" placeholder=">ileri_primer&#10;GGCGCTTTTGCGCCATTATCTGCAGC&#10;>geri_primer&#10;ACGTTAGCATAAGCTGCAG">${pqEsc(PQ.primers)}</textarea></label>

        <div class="cd-grid">
          <label class="dg-f">Deney türü
            <select id="pq-assay" class="in${errField("assay")}">
              <option value="standard" ${PQ.assay === "standard" ? "selected" : ""}>Standart PCR (18–30 nt, Tm 55–68 °C)</option>
              <option value="qpcr" ${PQ.assay === "qpcr" ? "selected" : ""}>qPCR / kısa amplikon (18–24 nt, Tm 58–62 °C)</option>
            </select>
          </label>
          <label class="dg-f">Beklenen amplikon (bp, 0 = bilinmiyor)
            <input id="pq-amp" type="number" min="0" max="1000000" step="10" class="in mono${errField("amplicon_bp")}" value="${pqEsc(PQ.amplicon_bp)}">
          </label>
        </div>

        <div class="cd-grid3">
          <label class="dg-f">Saç tokası ΔG sınırı
            <input id="pq-hpdg" type="number" min="-100" max="0" step="0.5" class="in mono${errField("hairpin_dg_limit")}" value="${pqEsc(PQ.hairpin_dg_limit)}">
          </label>
          <label class="dg-f">Dimer ΔG sınırı
            <input id="pq-dmdg" type="number" min="-100" max="0" step="0.5" class="in mono${errField("dimer_dg_limit")}" value="${pqEsc(PQ.dimer_dg_limit)}">
          </label>
          <label class="dg-f">3' dimer ΔG sınırı
            <input id="pq-d3dg" type="number" min="-100" max="0" step="0.5" class="in mono${errField("dimer_3p_dg_limit")}" value="${pqEsc(PQ.dimer_3p_dg_limit)}">
          </label>
        </div>

        <details class="pq-adv-box">
          <summary>Koşullar ve arama sınırları</summary>
          <div class="cd-grid3">
            <label class="dg-f">ΔG sıcaklığı (°C)
              <input id="pq-temp" type="number" min="-273" max="150" step="1" class="in mono${errField("temp_c")}" value="${pqEsc(PQ.temp_c)}">
            </label>
            <label class="dg-f">Na+ (mM)
              <input id="pq-na" type="number" min="1" max="1000" step="5" class="in mono${errField("na_mm")}" value="${pqEsc(PQ.na_mm)}">
            </label>
            <label class="dg-f">Amplikon bandı
              <input class="in mono" value="${PQ.assay === "qpcr" ? "70–150 bp" : "100–3000 bp"}" readonly tabindex="-1">
            </label>
          </div>
          <div class="cd-grid3">
            <label class="dg-f">İplik 1 (nM)
              <input id="pq-d1" type="number" min="0.01" max="1000000" step="5" class="in mono${errField("dnac1_nm")}" value="${pqEsc(PQ.dnac1_nm)}">
            </label>
            <label class="dg-f">İplik 2 (nM)
              <input id="pq-d2" type="number" min="0" max="1000000" step="5" class="in mono${errField("dnac2_nm")}" value="${pqEsc(PQ.dnac2_nm)}">
            </label>
            <label class="dg-f">En küçük helis (bp)
              <input id="pq-stem" type="number" min="2" max="30" step="1" class="in mono${errField("min_stem_bp")}" value="${pqEsc(PQ.min_stem_bp)}">
            </label>
          </div>
          <label class="dg-f">En küçük ilmek (nt)
            <input id="pq-loop" type="number" min="3" max="30" step="1" class="in mono${errField("min_loop_nt")}" value="${pqEsc(PQ.min_loop_nt)}">
          </label>
        </details>

        <div class="dg-form pr-bar">
          <button type="button" class="btn primary" id="pq-run" ${PQX.busy || !pqReady() ? "disabled" : ""}>${PQX.busy ? "Taranıyor…" : "İkincil yapıları tara"}</button>
        </div>
        ${PQX.err ? `<div class="warns err" role="alert">${pqEsc(PQX.err.message)}</div>` : ""}
        <p class="muted lc-caveat">Gizlilik: Yalnızca tarama tercihleri <code>localStorage</code>'da tutulur; primer dizileri tarayıcı kalıcı belleğine yazılmaz ve dışarıya gönderilmez.</p>
      </section>

      <section class="nt-out" aria-live="polite">
        <div class="rcard">${body}</div>
        <details class="dg-lim"><summary>Sınırlar ve bilimsel kaynaklar</summary>
          <ul class="pm-lims">${PQ_LIMITS.map(x => `<li>${pqEsc(x)}</li>`).join("")}</ul>
          <h4 class="cd-refh">Kaynaklar</h4>
          <ul class="pm-lims">${PQ_REFS.map(x => `<li>${pqEsc(x)}</li>`).join("")}</ul>
        </details>
      </section>
    </div>
  </div>`;

  const on = (id, ev, fn) => { const node = $(id); if (node) node[ev] = fn; };
  const numIn = (id, key) => on(id, "oninput", e => {
    PQ[key] = e.target.value === "" ? "" : Number(e.target.value);
    pqSave();
    pqSyncRunBtn();
  });
  on("#pq-seq", "oninput", e => { PQ.primers = e.target.value; pqSyncRunBtn(); });
  on("#pq-assay", "onchange", e => { PQ.assay = e.target.value; pqSave(); renderPrimerqc(); });
  numIn("#pq-amp", "amplicon_bp");
  numIn("#pq-hpdg", "hairpin_dg_limit");
  numIn("#pq-dmdg", "dimer_dg_limit");
  numIn("#pq-d3dg", "dimer_3p_dg_limit");
  numIn("#pq-temp", "temp_c");
  numIn("#pq-na", "na_mm");
  numIn("#pq-d1", "dnac1_nm");
  numIn("#pq-d2", "dnac2_nm");
  numIn("#pq-stem", "min_stem_bp");
  numIn("#pq-loop", "min_loop_nt");
  on("#pq-run", "onclick", () => pqRun());
  /* optional: why.js draws the drawer, and without it the button is not rendered at all */
  on("#pq-why", "onclick", () => whyOpen(PQX.job, "native.primerqc"));
  on("#pq-ex", "onclick", () => pqLoadExample("problem"));
  on("#pq-ex-clean", "onclick", () => pqLoadExample("clean"));
  on("#pq-pr", "onclick", () => pqPullPrimerPanel());
  on("#pq-wb", "onclick", () => pqPullWorkbench());
  on("#pq-inv-pick", "onchange", e => { if (e.target.value) pqPullInventory(e.target.value); });
  on("#pq-save-inv", "onclick", () => pqSaveToInventory());
  on("#pq-copy", "onclick", () => {
    if (!PQX.res) return;
    const text = pqSummary(PQX.res);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => toast("Özet panoya kopyalandı.")).catch(() => toast("Pano erişimi reddedildi."));
    } else {
      toast("Kopyalamak için yapı diyagramları dosyasını indirin.");
    }
  });
}

function primerqcCommands() {
  const d = typeof doc === "function" ? doc() : null;
  const dna = !!(d && d.type === "dna" && (d.seq || "").length <= PQ_MAX_LEN);
  const prReady = !!(typeof PRMX === "object" && PRMX && PRMX.res && Array.isArray(PRMX.res.primers) && PRMX.res.primers.length);
  return [
    { l: "Primer ikincil yapı kontrolü (saç tokası / dimer)", run: () => nav("primerqc") },
    { l: "Primer QC — primer panelindeki çifti tara", off: prReady ? null : "primer panelinde sonuç yok",
      run: () => { pqPullPrimerPanel(); nav("primerqc"); } },
    { l: "Primer QC — tezgâhtaki diziyi tara", off: dna ? null : "tezgâhta uygun DNA yok",
      run: () => { pqPullWorkbench(); nav("primerqc"); } },
    { l: "Primer QC — sorunlu sentetik örneği yükle", run: () => { nav("primerqc"); pqLoadExample("problem"); } },
  ];
}
