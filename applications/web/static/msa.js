/* LocalBench — offline multiple sequence alignment view ("Hizalama").

   Who computes what:
     - Every alignment column, guide-tree branch, identity percentage, consensus letter, column mark and
       sum-of-pairs score comes from the engine (native.msa: k-tuple / alignment distances, UPGMA guide tree,
       affine-gap profile-profile dynamic programming, standard library only) through the normal /api/jobs
       endpoint, so every run produces a reproducible job plus an evidence record whose pairwise kernel was
       cross-checked against Biopython in the same process. This module aligns nothing in the browser: it
       parses pasted text into FASTA records, validates the limits the engine also enforces, and formats
       strings the engine already produced.
     - The alignment blocks shown here are the engine's own `aligned` rows and `symbols` line, cut into
       60-column blocks for reading; no residue is reordered, recoloured by score or re-scored here.
     - Privacy: only alignment preferences (sequence type, matrix, match/mismatch, gap costs, distance mode,
       block width) are stored in localStorage. Pasted or loaded sequences stay in memory for this visit only.

   Pure helpers (msNum, msStrictNum, msFasta, msCountSeqs, msValidateParams, msReady, msSummary, msBlocks,
   msLoadSequence, msTreeLines, msaCommands) are tested in node: tests/test_msa_panel.py. */

const MS_KEY = "localbench-msa-v1";
const MS_SETTING_KEYS = ["seq_type", "matrix", "match", "mismatch", "gap_open", "gap_extend", "distance",
                         "block"];
// These five mirror localbench.native.msa (MIN_SEQUENCES, MAX_SEQUENCES, MAX_LENGTH, MAX_CELLS, MAX_TOTAL_CELLS);
// tests/test_msa_panel.py asserts they stay in step with the engine.
const MS_MIN_SEQ = 2;
const MS_MAX_SEQ = 50;
const MS_MAX_LEN = 2000;
const MS_MAX_CELLS = 4000000;
const MS_MAX_TOTAL_CELLS = 60000000;
const MS_MATRICES = ["BLOSUM45", "BLOSUM62", "BLOSUM80"];

const MS_RISK_LABELS = {
  twilight_zone: "Alacakaranlık bölgesi",
  gap_inflation: "Boşluk şişmesi",
  mostly_gaps: "Çoğunlukla boşluk",
  length_spread: "Uzunluk farkı",
};

const MS_LIMITS = [
  "Hizalama ilerlemeli (progressive) yöntemle kurulur: önce kılavuz ağaç, sonra profil-profil birleştirmeler. " +
    "Sonuç iyi bir hizalamadır, kanıtlanmış en iyi hizalama değildir: yinelemeli iyileştirme (refinement), " +
    "tutarlılık (T-Coffee/ProbCons) ve HMM aşaması yoktur, yani erken verilen bir birleştirme kararı sonradan " +
    "düzeltilmez.",
  "Boşluk cezası büyüyen hizalamanın her sütunu için bir kez işlenir, sütundaki her dizi için ayrı ayrı değil; " +
    "konuma özgü ya da dizi ağırlıklı (Clustal tarzı) boşluk modeli kullanılmaz. Bu yüzden birbirine çok yakın " +
    "diziler sonucu Clustal Omega veya MAFFT'taki kadar dengelenmeden çeker.",
  "MAFFT, MUSCLE, Clustal Omega ve T-Coffee bu pakette <b>yoktur</b> ve çağrılmaz. Hizalama koşu sırasında " +
    "bunların hiçbiriyle karşılaştırılmaz; BAliBASE/Prefab türü karşılaştırma puanı iddia edilmez.",
  "Kılavuz ağaç, k-tuple (varsayılan) ya da ikili hizalama mesafeleri üzerinden UPGMA ile kurulur. Bu bir " +
    "<b>birleştirme sırasıdır, filogeni değildir</b>: ikame modeli, bootstrap ve dal desteği yoktur. " +
    "tree.nwk dosyasını evrimsel ağaç olarak okumayın.",
  "Kapsam bilerek sınırlıdır: " + MS_MIN_SEQ + "–" + MS_MAX_SEQ + " dizi, dizi başına " + MS_MAX_LEN + " kalıntı, " +
    "birleştirme başına " + MS_MAX_CELLS.toLocaleString("tr-TR") + ", koşu başına " +
    MS_MAX_TOTAL_CELLS.toLocaleString("tr-TR") + " dinamik programlama hücresi. Belirsiz nükleotidler kendisi " +
    "dahil her şeye 0 puan alır; matriste karşılığı olmayan protein harfleri 'X' gibi puanlanır.",
  "Her koşuda iki nokta çapraz kontrol edilir: boşlukları silindiğinde her girdi dizisi aynen geri gelmelidir " +
    "(tam eşitlik, ikinci bir uygulama gerektirmez) ve ikili dinamik programlama çekirdeği aynı matris ve " +
    "boşluk modeliyle Bio.Align.PairwiseAligner'a karşı en çok 10 yaprak çiftinde puanlanır. İlerlemeli " +
    "sonucun kendisinin bu pakette ikinci bir uygulaması yoktur.",
];

const MS_REFS = [
  "Needleman, S. B. & Wunsch, C. D. (1970). A general method applicable to the search for similarities in the amino acid sequence of two proteins. Journal of Molecular Biology, 48(3), 443–453. doi:10.1016/0022-2836(70)90057-4",
  "Gotoh, O. (1982). An improved algorithm for matching biological sequences. Journal of Molecular Biology, 162(3), 705–708. doi:10.1016/0022-2836(82)90398-9",
  "Feng, D. F. & Doolittle, R. F. (1987). Progressive sequence alignment as a prerequisite to correct phylogenetic trees. Journal of Molecular Evolution, 25(4), 351–360. doi:10.1007/BF02603120",
  "Higgins, D. G. & Sharp, P. M. (1988). CLUSTAL: a package for performing multiple sequence alignment on a microcomputer. Gene, 73(1), 237–244. doi:10.1016/0378-1119(88)90330-7",
  "Wilbur, W. J. & Lipman, D. J. (1983). Rapid similarity searches of nucleic acid and protein data banks. PNAS, 80(3), 726–730. doi:10.1073/pnas.80.3.726",
  "Sokal, R. R. & Michener, C. D. (1958). A statistical method for evaluating systematic relationships. University of Kansas Science Bulletin, 38, 1409–1438. (UPGMA)",
  "Henikoff, S. & Henikoff, J. G. (1992). Amino acid substitution matrices from protein blocks. PNAS, 89(22), 10915–10919. doi:10.1073/pnas.89.22.10915 (BLOSUM tabloları)",
  "Rost, B. (1999). Twilight zone of protein sequence alignments. Protein Engineering, 12(2), 85–94. doi:10.1093/protein/12.2.85",
];

const MS = Object.assign({
  sequences: "",
  seq_type: "auto",
  matrix: "BLOSUM62",
  match: 5,
  mismatch: -4,
  gap_open: -11,
  gap_extend: -1,
  distance: "kmer",
  block: 60,
}, (() => {
  try {
    const raw = JSON.parse(localStorage.getItem(MS_KEY)) || {};
    const safe = {};
    for (const k of MS_SETTING_KEYS) if (k in raw) safe[k] = raw[k];
    return safe;
  } catch (e) { return {}; }
})());

// Never persisted
const MSX = {
  busy: false,
  runSeq: 0,
  err: null,
  res: null,
  job: null,
  key: "",
  ex: null,
  invList: null,
  fetchingInv: false,
  marks: true,
};

function msEsc(s) {
  return typeof esc === "function"
    ? esc(s)
    : String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
}

function msSave() {
  try {
    // Only non-sequence preferences go to localStorage (privacy rule: sequences never leave session memory).
    const out = {};
    for (const k of MS_SETTING_KEYS) out[k] = MS[k];
    localStorage.setItem(MS_KEY, JSON.stringify(out));
  } catch (e) { /* storage unavailable: works in memory */ }
}

/* ---------------------------------------------------------------- pure helpers */
function msNum(v, digits) {
  if (v == null || v === "" || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  const s = typeof digits === "number" ? n.toFixed(digits) : String(n);
  return s.replace(".", ",");
}

function msStrictNum(v) {
  if (v === "" || v == null || typeof v === "boolean") return NaN;
  if (typeof v === "string" && v.trim() === "") return NaN;
  const n = Number(v);
  return Number.isFinite(n) ? n : NaN;
}

/* Normalise pasted text into FASTA. Bare sequence lines become dizi_1, dizi_2 … (one record per line). */
function msFasta(text) {
  const t = String(text == null ? "" : text).replace(/\r\n/g, "\n").trim();
  if (!t) return "";
  if (t.startsWith(">")) return t + "\n";
  const lines = t.split("\n").map(x => x.replace(/\s+/g, "").toUpperCase()).filter(Boolean);
  if (!lines.length) return "";
  return lines.map((s, i) => ">dizi_" + (i + 1) + "\n" + s + "\n").join("");
}

/* Count records and measure them, so the panel can refuse out-of-range input before posting a job.
   This is record bookkeeping, not biology: no residue is scored and nothing is aligned here. */
function msCountSeqs(fasta) {
  const out = { n: 0, records: [], tooLong: [], empty: [], duplicates: [] };
  const text = String(fasta == null ? "" : fasta);
  const seen = Object.create(null);
  let cur = null;
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    if (line.startsWith(">")) {
      cur = { name: line.slice(1).trim().split(/\s+/)[0] || ("dizi_" + (out.n + 1)), seq: "" };
      out.n += 1;
      out.records.push(cur);
      if (seen[cur.name]) out.duplicates.push(cur.name); else seen[cur.name] = true;
      continue;
    }
    if (!cur) {
      cur = { name: "dizi_1", seq: "" };
      out.n += 1;
      out.records.push(cur);
      seen[cur.name] = true;
    }
    cur.seq += line.replace(/\s+/g, "").toUpperCase();
  }
  for (const rec of out.records) {
    const bare = rec.seq.replace(/-/g, "");
    rec.residues = bare.length;
    if (!bare.length) out.empty.push(rec.name);
    else if (bare.length > MS_MAX_LEN) out.tooLong.push(rec.name);
  }
  const lens = out.records.map(r => r.residues || 0).sort((a, b) => a - b);
  out.longest = lens.length ? lens[lens.length - 1] : 0;
  // the engine's own cell budget: longest x each of the others, one merge per added sequence
  let total = 0;
  for (let i = 1; i < lens.length; i++) total += out.longest * lens[i];
  out.cells = total;
  out.mergeCells = out.longest * out.longest;
  return out;
}

function msValidateParams(state) {
  const s = state || MS;
  const fasta = msFasta(s.sequences);
  if (!fasta) return { ok: false, field: "sequences", message: "Hizalanacak diziler gerekli (çoklu FASTA)." };
  const cnt = msCountSeqs(fasta);
  if (cnt.n < MS_MIN_SEQ) {
    return { ok: false, field: "sequences", message: `En az ${MS_MIN_SEQ} dizi gerekir; ${cnt.n} kayıt verildi.` };
  }
  if (cnt.n > MS_MAX_SEQ) {
    return { ok: false, field: "sequences", message: `En fazla ${MS_MAX_SEQ} dizi hizalanır; ${cnt.n} kayıt verildi.` };
  }
  if (cnt.empty.length) {
    return { ok: false, field: "sequences", message: `Boş kayıt: ${cnt.empty.join(", ")}` };
  }
  if (cnt.duplicates.length) {
    return { ok: false, field: "sequences", message: `Dizi adları benzersiz olmalı; yinelenen: ${cnt.duplicates.join(", ")}` };
  }
  if (cnt.tooLong.length) {
    return { ok: false, field: "sequences", message: `Dizi başına sınır ${MS_MAX_LEN} kalıntı; çok uzun: ${cnt.tooLong.join(", ")}` };
  }
  if (cnt.mergeCells > MS_MAX_CELLS) {
    return {
      ok: false, field: "sequences",
      message: `En uzun dizi birleştirme başına ${cnt.mergeCells.toLocaleString("tr-TR")} hücre gerektirir; sınır ${MS_MAX_CELLS.toLocaleString("tr-TR")}.`,
    };
  }
  if (cnt.cells > MS_MAX_TOTAL_CELLS) {
    return {
      ok: false, field: "sequences",
      message: `Bu küme yaklaşık ${cnt.cells.toLocaleString("tr-TR")} hücre gerektirir; koşu sınırı ${MS_MAX_TOTAL_CELLS.toLocaleString("tr-TR")}. Daha az ya da daha kısa dizi hizalayın.`,
    };
  }
  if (!["auto", "dna", "protein"].includes(s.seq_type)) {
    return { ok: false, field: "seq_type", message: "Dizi türü: otomatik, nükleotid ya da protein olmalı." };
  }
  if (!MS_MATRICES.includes(s.matrix)) {
    return { ok: false, field: "matrix", message: `Matris ${MS_MATRICES.join(", ")} arasından seçilmeli.` };
  }
  if (!["kmer", "alignment"].includes(s.distance)) {
    return { ok: false, field: "distance", message: "Mesafe: k-tuple ya da ikili hizalama olmalı." };
  }

  const num = (key, lo, hi, label) => {
    const v = msStrictNum(s[key]);
    if (!Number.isFinite(v) || v < lo || v > hi || !Number.isInteger(v)) {
      return { field: key, message: `${label} ${msNum(lo)} ile ${msNum(hi)} arasında tam sayı olmalı.` };
    }
    return null;
  };
  const checks = [
    num("match", 1, 100, "Eşleşme puanı"),
    num("mismatch", -100, -1, "Yanlış eşleşme puanı"),
    num("gap_open", -200, -1, "Boşluk açma"),
    num("gap_extend", -50, -1, "Boşluk uzatma"),
  ];
  for (const c of checks) if (c) return { ok: false, field: c.field, message: c.message };

  // Mirrors msa.parse_conditions: a gap pair must not be cheaper than the worst aligned column, otherwise the
  // affine recursion's ban on adjacent insertion+deletion would change the optimum. The protein side depends
  // on the matrix minimum, which only the engine knows, so only the nucleotide guard is pre-checked here.
  const go = msStrictNum(s.gap_open);
  const ge = msStrictNum(s.gap_extend);
  if (s.seq_type === "dna" && go + ge > msStrictNum(s.mismatch)) {
    return {
      ok: false, field: "gap_open",
      message: `Boşluk açma + uzatma (${msNum(go + ge)}) yanlış eşleşmeden (${msNum(s.mismatch)}) daha hafif olamaz.`,
    };
  }
  return {
    ok: true,
    fasta,
    n: cnt.n,
    cells: cnt.cells,
    params: {
      seq_type: s.seq_type,
      matrix: s.matrix,
      match: msStrictNum(s.match),
      mismatch: msStrictNum(s.mismatch),
      gap_open: go,
      gap_extend: ge,
      distance: s.distance,
    },
  };
}

function msReady(state) {
  return msValidateParams(state || MS).ok;
}

function msSummary(res) {
  if (!res || !Array.isArray(res.sequences)) return "";
  const parts = [
    `${res.n_sequences} dizi × ${res.n_columns} sütun`,
    res.seq_type === "protein" ? `protein · ${res.matrix}` : "nükleotid",
    `ortalama benzerlik %${msNum(res.mean_identity, 2)}`,
    `korunmuş sütun ${res.fully_conserved_columns}`,
    `SP ${res.sum_of_pairs}`,
  ];
  parts.push(res.clean ? "işaret yok" : `${res.n_risks} işaret`);
  return parts.join(" · ");
}

/* Cut the engine's rows into readable blocks. Nothing is recomputed: the rows, the marks and their column
   order are exactly what the engine returned. */
function msBlocks(res, width, marks) {
  if (!res || !Array.isArray(res.sequences) || !res.n_columns) return [];
  const w = Number.isInteger(width) && width >= 20 && width <= 200 ? width : 60;
  const labels = res.sequences.map(s => String(s.label == null ? s.name : s.label));
  let pad = Math.max(...labels.map(x => x.length), 10);
  if (pad > 30) pad = 30;
  const out = [];
  for (let start = 0; start < res.n_columns; start += w) {
    const rows = res.sequences.map((s, i) => ({
      label: labels[i].slice(0, pad),
      text: String(s.aligned || "").slice(start, start + w),
    }));
    const block = { from: start + 1, to: Math.min(start + w, res.n_columns), rows, pad };
    if (marks) block.marks = String(res.symbols || "").slice(start, start + w);
    out.push(block);
  }
  return out;
}

/* The merge steps as human-readable lines: who joined whom, at which distance, into how many columns. */
function msTreeLines(res) {
  if (!res || !Array.isArray(res.merges)) return [];
  const label = Object.create(null);
  for (const s of (res.sequences || [])) label[s.id] = String(s.label == null ? s.name : s.label);
  const name = k => label[k] || String(k);
  return res.merges.map((m, i) => {
    label[m.node] = `grup ${i + 1}`;
    return {
      step: i + 1,
      left: name(m.left),
      right: name(m.right),
      distance: m.distance,
      columns: m.columns,
      node: m.node,
    };
  });
}

function msLoadSequence(fasta, append) {
  const text = msFasta(fasta);
  MS.sequences = append && MS.sequences.trim() ? (MS.sequences.replace(/\s*$/, "") + "\n" + text) : text;
  MSX.runSeq += 1;
  MSX.err = null;
  MSX.res = null; MSX.ev = null; MSX.evErr = null;
  MSX.job = null;
  MSX.key = "";
}

/* ---------------------------------------------------------------- data loaders & engine calls */
async function msLoadInventory() {
  if (MSX.invList !== null || MSX.fetchingInv) return;
  MSX.fetchingInv = true;
  try {
    const inv = await api("/api/inventory");
    MSX.invList = (inv && Array.isArray(inv.items) ? inv.items : [])
      .filter(x => Number(x.length) >= 10 && Number(x.length) <= MS_MAX_LEN);
  } catch (e) {
    MSX.invList = [];
  } finally {
    MSX.fetchingInv = false;
    if (S.view === "msa") renderMsa();
  }
}

async function msLoadExample(which) {
  if (MSX.busy) return;
  MSX.busy = true;
  if (S.view === "msa") renderMsa();
  try {
    MSX.ex = MSX.ex || await api("/api/native/examples");
    const ex = (MSX.ex["native.msa"] || {})[which || "protein"];
    if (!ex) throw new Error("sentetik örnek bulunamadı");
    MS.sequences = ex.inputs.sequences;
    if (ex.params) for (const k of MS_SETTING_KEYS) if (k in ex.params) MS[k] = ex.params[k];
    MSX.runSeq += 1;
    MSX.res = null; MSX.ev = null; MSX.evErr = null;
    MSX.job = null;
    MSX.key = "";
    MSX.err = null;
    msSave();
  } catch (e) {
    MSX.err = { message: "Örnek yüklenemedi: " + (e.message || e), field: null };
  } finally {
    MSX.busy = false;
    if (S.view === "msa") renderMsa();
  }
}

function msPullWorkbench() {
  if (MSX.busy) { toast("Hizalama sürerken yeni dizi eklenemez."); return; }
  const d = typeof doc === "function" ? doc() : null;
  if (!d) { toast("Tezgâhta açık belge yok."); return; }
  const bare = String(d.seq || "").replace(/-/g, "");
  if (!bare.length) { toast("Tezgâhtaki belge boş."); return; }
  if (bare.length > MS_MAX_LEN) {
    toast(`Tezgâhtaki dizi ${bare.length} kalıntı; hizalama sınırı ${MS_MAX_LEN}.`);
    return;
  }
  msLoadSequence(`>${d.name || "tezgah_dizi"}\n${d.seq}\n`, true);
  toast(`${d.name} tezgâhtan eklendi.`);
  if (S.view === "msa") renderMsa();
}

async function msPullInventory(id) {
  if (!id || MSX.busy) return;
  MSX.busy = true;
  if (S.view === "msa") renderMsa();
  try {
    const rec = await api(`/api/inventory/${encodeURIComponent(id)}`);
    msLoadSequence(rec.fasta || `>${rec.name}\n${rec.sequence}\n`, true);
    toast(`${rec.name} envanterden eklendi.`);
  } catch (e) {
    MSX.err = { message: "Envanter kaydı alınamadı: " + (e.message || e), field: null };
  } finally {
    MSX.busy = false;
    if (S.view === "msa") renderMsa();
  }
}

/* The conservation tool takes a ready alignment: hand it the engine's own aligned FASTA, unchanged. */
function msSendToConservation() {
  if (!MSX.res) { toast("Önce bir hizalama çalıştırın."); return; }
  const fasta = MSX.res.sequences.map(s => `>${s.name}\n${s.aligned}\n`).join("");
  if (typeof NT === "object" && NT && NT.inputs) {
    // in-memory handover only: ntSave() is deliberately not called, so the sequences are not persisted
    NT.tool = "native.conservation";
    NT.inputs["native.conservation"] = Object.assign({}, NT.inputs["native.conservation"], { alignment: fasta });
    toast("Hizalama, korunmuşluk aracına aktarıldı.");
    if (typeof nav === "function") nav("native");
    return;
  }
  if (typeof openFasta === "function") {
    openFasta(fasta, "hizalama");
    toast("Hizalama tezgâha açıldı (korunmuşluk paneli yüklü değil).");
  }
}

function msOpenConsensus() {
  if (!MSX.res) return;
  const seq = String(MSX.res.consensus || "").replace(/-/g, "");
  if (!seq) { toast("Uzlaşı dizisi boş."); return; }
  if (typeof openFasta === "function") {
    openFasta(`>uzlasi_${MSX.res.n_sequences}dizi\n${seq}\n`, "uzlasi");
    toast("Uzlaşı dizisi tezgâha açıldı.");
  }
}

function msCurrentKey() {
  const v = msValidateParams(MS);
  return v.ok ? (v.fasta + "\u0000" + JSON.stringify(v.params)) : "";
}

async function msRun() {
  if (MSX.busy) return;
  const v = msValidateParams(MS);
  if (!v.ok) {
    MSX.err = { message: v.message, field: v.field };
    if (S.view === "msa") renderMsa();
    return;
  }
  const seq = ++MSX.runSeq;
  MSX.busy = true;
  MSX.err = null;
  if (S.view === "msa") renderMsa();
  const body = { tool: "native.msa", mode: S.mode, params: v.params, inputs: { sequences: v.fasta } };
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
      if (seq !== MSX.runSeq) return;
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + encodeURIComponent(posted.id));
    }
    if (seq !== MSX.runSeq) return;
    if (j.status !== "done") {
      throw Object.assign(
        new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null }
      );
    }
    MSX.res = j.results;
    MSX.ev = j.evidence || null;
    MSX.evErr = j.evidence_error || null;
    MSX.job = j.id;
    MSX.key = v.fasta + "\u0000" + JSON.stringify(v.params);
    MSX.err = null;
  } catch (e) {
    if (seq !== MSX.runSeq) return;
    MSX.res = null; MSX.ev = null; MSX.evErr = null;
    MSX.job = null;
    MSX.key = "";
    MSX.err = { message: e.message || String(e), field: e.field || null };
  } finally {
    if (seq === MSX.runSeq) {
      MSX.busy = false;
      if (S.view === "msa") renderMsa();
    }
  }
}

/* ---------------------------------------------------------------- view */
function msSyncRunBtn() {
  const b = $("#ms-run");
  if (b) b.disabled = MSX.busy || !msReady();
}

function msIdentityTable(res) {
  const labels = res.sequences.map(s => String(s.label == null ? s.name : s.label));
  const head = labels.map(l => `<th class="mono">${msEsc(l)}</th>`).join("");
  const rows = res.identity_matrix.map((row, i) => {
    const cells = row.map((v, j) => {
      const cls = i === j ? "ms-self" : (v >= 70 ? "ms-hi" : (v >= 30 ? "ms-mid" : "ms-low"));
      return `<td class="mono ${cls}">${msNum(v, 1)}</td>`;
    }).join("");
    return `<tr><th scope="row" class="mono">${msEsc(labels[i])}</th>${cells}</tr>`;
  }).join("");
  return `<div class="pr-wl-tblwrap"><table class="lc-tbl ms-idtbl">
    <thead><tr><th></th>${head}</tr></thead>
    <tbody>${rows}</tbody>
  </table></div>`;
}

function msSeqTable(res) {
  const rows = res.sequences.map(s => `<tr>
    <td class="mono">${msEsc(s.label == null ? s.name : s.label)}</td>
    <td class="mono">${msEsc(s.length)}</td>
    <td class="mono">${msEsc(s.gaps)}</td>
    <td class="mono">%${msNum(s.gap_percent, 1)}</td>
    <td class="mono">%${msNum(s.identity_to_consensus, 1)}</td>
  </tr>`).join("");
  return `<div class="pr-wl-tblwrap"><table class="lc-tbl">
    <thead><tr><th>Dizi</th><th>Kalıntı</th><th>Boşluk</th><th>Boşluk oranı</th><th>Uzlaşıya benzerlik</th></tr></thead>
    <tbody>${rows}</tbody>
  </table></div>`;
}

function renderMsa() {
  const el = $("#msa");
  if (!el) return;
  if (MSX.invList === null) msLoadInventory();

  const errField = f => (MSX.err && MSX.err.field === f) ? " err" : "";
  const stale = !!(MSX.res && MSX.key && MSX.key !== msCurrentKey());
  const d = typeof doc === "function" ? doc() : null;
  const wbReady = !!(d && String(d.seq || "").replace(/-/g, "").length &&
                     String(d.seq || "").replace(/-/g, "").length <= MS_MAX_LEN);
  const cnt = msCountSeqs(msFasta(MS.sequences));
  const protein = MS.seq_type !== "dna";

  let body = "";
  if (MSX.res) {
    const r = MSX.res;
    const c = r.conditions || {};
    const blocks = msBlocks(r, MS.block, MSX.marks).map(b => {
      const lines = b.rows.map(row =>
        `${msEsc(row.label.padEnd(b.pad))} ${msEsc(row.text)}`).join("\n");
      const marks = b.marks != null ? `\n${msEsc("".padEnd(b.pad))} ${msEsc(b.marks)}` : "";
      return `<div class="ms-block"><div class="ms-blockh muted mono">${b.from}–${b.to}</div><pre class="ms-aln mono">${lines}${marks}</pre></div>`;
    }).join("");
    const riskRows = (r.risks || []).map(x => `<tr>
      <td>${msEsc(MS_RISK_LABELS[x.type] || x.type)}</td>
      <td><span class="badge ${x.severity === "high" ? "warn" : "info"}">${msEsc(x.severity)}</span></td>
      <td>${msEsc(x.message)}</td>
    </tr>`).join("");
    const steps = msTreeLines(r).map(s => `<li><span class="mono">${msEsc(s.left)}</span> + <span class="mono">${msEsc(s.right)}</span>
      → <b>${msEsc(s.node)}</b> <span class="muted">(mesafe ${msNum(s.distance, 4)}${s.columns != null ? `, ${msEsc(s.columns)} sütun` : ""})</span></li>`).join("");

    body = `
      ${stale ? `<div class="warns" role="status">Girdiler veya parametreler son koşudan sonra değişti; güncel sonuç için yeniden hizalayın.</div>` : ""}
      <div class="pq-head">
        <div>
          <h3 class="pq-title">${msEsc(r.n_sequences)} dizi hizalandı — ${msEsc(r.n_columns)} sütun</h3>
          <p class="muted pq-sub">${msEsc(r.seq_type === "protein" ? "protein · " + r.matrix : "nükleotid · eşleşme " + msNum(c.match) + " / yanlış eşleşme " + msNum(c.mismatch))} · boşluk ${msNum(c.gap_open)}/${msNum(c.gap_extend)} · mesafe ${msEsc(c.distance === "alignment" ? "ikili hizalama" : "k-tuple")}</p>
        </div>
        <div class="pq-badges">
          <span class="badge ${r.clean ? "ok" : "warn"}">${r.clean ? "✓ işaret yok" : `${msEsc(r.n_risks)} işaret`}</span>
          <span class="badge info">ortalama benzerlik %${msNum(r.mean_identity, 2)}</span>
          <span class="badge info">tam korunmuş ${msEsc(r.fully_conserved_columns)} sütun</span>
          <span class="badge info">SP ${msEsc(r.sum_of_pairs)}</span>
        </div>
      </div>
      ${verifStrip(MSX.job, MSX.ev, MSX.evErr)}


      ${riskRows ? `<div class="pq-sec">
        <h4>İşaretler (tavsiye niteliğinde)</h4>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Tür</th><th>Düzey</th><th>Açıklama</th></tr></thead>
          <tbody>${riskRows}</tbody>
        </table></div>
      </div>` : `<p class="pq-ok-note">Bu kümede alacakaranlık bölgesi, boşluk şişmesi veya uzunluk farkı işareti çıkmadı. Bu, hizalamanın doğru olduğunu değil, bilinen tuzaklara takılmadığını gösterir.</p>`}

      <div class="pq-sec">
        <div class="ms-alnbar">
          <h4>Hizalama</h4>
          <label class="ms-marks"><input type="checkbox" id="ms-marks" ${MSX.marks ? "checked" : ""}> Sütun işaretleri</label>
          <span class="muted">${msEsc(r.symbol_scale || "")}</span>
        </div>
        <div class="ms-blocks">${blocks}</div>
      </div>

      <div class="pq-sec">
        <h4>İkili benzerlik matrisi (%)</h4>
        ${msIdentityTable(r)}
        <p class="muted">En düşük %${msNum(r.min_identity, 2)} · en yüksek %${msNum(r.max_identity, 2)} · boşluksuz sütun ${msEsc(r.gap_free_columns)}</p>
      </div>

      <div class="pq-sec">
        <h4>Diziler</h4>
        ${msSeqTable(r)}
      </div>

      <div class="pq-sec">
        <h4>Kılavuz ağaç ve birleştirme sırası</h4>
        <p class="muted">Bu ağaç bir <b>birleştirme sırasıdır, filogeni değildir</b>: ikame modeli, bootstrap ve dal desteği hesaplanmaz.</p>
        <ol class="ms-steps">${steps}</ol>
        <pre class="ms-nwk mono">${msEsc(r.guide_tree_newick || "")}</pre>
      </div>

      ${(r.advisories || []).length ? `<div class="pq-sec">
        <h4>Notlar</h4>
        <ul class="pm-lims">${(r.advisories || []).map(x => `<li>${msEsc(x)}</li>`).join("")}</ul>
      </div>` : ""}

      <div class="row cd-actions">
        <button type="button" class="btn ghost sm" id="ms-to-cons">Korunmuşluk aracına gönder</button>
        <button type="button" class="btn ghost sm" id="ms-consensus">Uzlaşı dizisini tezgâha aç</button>
        <button type="button" class="btn ghost sm" id="ms-copy">Özeti kopyala</button>
      </div>

      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${msEsc(encodeURIComponent(MSX.job || ""))}/file/alignment.fasta" download>Hizalama (FASTA)</a>
        <a class="btn ghost sm" href="/api/jobs/${msEsc(encodeURIComponent(MSX.job || ""))}/file/alignment.txt" download>Hizalama (TXT)</a>
        <a class="btn ghost sm" href="/api/jobs/${msEsc(encodeURIComponent(MSX.job || ""))}/file/tree.nwk" download>Kılavuz ağaç (Newick)</a>
        <a class="btn ghost sm" href="/api/jobs/${msEsc(encodeURIComponent(MSX.job || ""))}/file/identity.csv" download>Benzerlik matrisi (CSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${msEsc(encodeURIComponent(MSX.job || ""))}/export/json" download>Sonuç (JSON)</a>
        <a class="btn ghost sm" href="/api/jobs/${msEsc(encodeURIComponent(MSX.job || ""))}/report" target="_blank" rel="noopener">Koşu raporu</a>
        <span class="muted mono">iş ${msEsc(MSX.job)}</span>
      </div>`;
  } else {
    body = `<p class="muted">${MS_MIN_SEQ}–${MS_MAX_SEQ} dizilik bir çoklu FASTA yapıştırın (dizi başına en çok ${MS_MAX_LEN} kalıntı). Motor önce ikili mesafelerden UPGMA kılavuz ağacı kurar, sonra profilleri afin boşluk cezasıyla birleştirir; sonuçta hizalama, uzlaşı dizisi, ikili benzerlik matrisi, korunmuş sütun sayısı ve toplam çift puanı (SP) üretilir.</p>`;
  }

  const invOpts = (MSX.invList || []).map(it =>
    `<option value="${msEsc(it.id)}">${msEsc(it.name)} (${msEsc(it.length)})</option>`
  ).join("");

  el.innerHTML = `<div class="nt">
    <h2 class="nt-task">Çoklu dizi hizalaması (kılavuz ağaç + profil hizalama)</h2>
    <p class="nt-lead"><b>2–${MS_MAX_SEQ} protein ya da nükleotid dizisini ilerlemeli yöntemle hizalar; korunmuş sütunları, ikili benzerlikleri ve kılavuz ağacı çıkarır.</b>
      Hizalama tümüyle yerelde hesaplanır; ikili dinamik programlama çekirdeği her koşuda Biopython ile çapraz kontrol edilir. MAFFT, MUSCLE ve Clustal bu pakette yoktur.</p>
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="Hizalama girdileri">
        <div class="cd-srcbar">
          <button type="button" class="btn ghost sm" id="ms-ex-prot" ${MSX.busy ? "disabled" : ""}>Protein örneği</button>
          <button type="button" class="btn ghost sm" id="ms-ex-dna" ${MSX.busy ? "disabled" : ""}>Nükleotid örneği</button>
          <button type="button" class="btn ghost sm" id="ms-wb" ${!wbReady || MSX.busy ? "disabled" : ""} title="${wbReady ? "Tezgâhtaki etkin belgeyi listeye ekle" : "Tezgâhta uygun belge yok"}">Tezgâhtan ekle</button>
          <button type="button" class="btn ghost sm" id="ms-clear" ${MSX.busy ? "disabled" : ""}>Listeyi temizle</button>
          ${invOpts ? `<select class="in cd-invsel" id="ms-inv-pick" aria-label="Envanterden dizi ekle" ${MSX.busy ? "disabled" : ""}><option value="">Envanterden ekle…</option>${invOpts}</select>` : ""}
        </div>

        <label class="dg-f">Diziler (çoklu FASTA; girdideki boşluk işaretleri silinir)
          <textarea id="ms-seq" class="in mono cl-in${errField("sequences")}" rows="8" spellcheck="false"
            autocomplete="off" placeholder=">dizi_1&#10;MKTAYIAKQRQISFVKSHFSRQ&#10;>dizi_2&#10;MKTAYIAKQRQISFVKSHFSRK">${msEsc(MS.sequences)}</textarea></label>
        <p class="muted ms-cnt">${cnt.n} kayıt${cnt.n ? ` · en uzun ${cnt.longest} kalıntı · yaklaşık ${cnt.cells.toLocaleString("tr-TR")} hücre` : ""}</p>

        <div class="cd-grid">
          <label class="dg-f">Dizi türü
            <select id="ms-type" class="in${errField("seq_type")}">
              <option value="auto" ${MS.seq_type === "auto" ? "selected" : ""}>Otomatik belirle</option>
              <option value="dna" ${MS.seq_type === "dna" ? "selected" : ""}>Nükleotid</option>
              <option value="protein" ${MS.seq_type === "protein" ? "selected" : ""}>Protein</option>
            </select>
          </label>
          <label class="dg-f">Kılavuz ağaç mesafesi
            <select id="ms-dist" class="in${errField("distance")}">
              <option value="kmer" ${MS.distance === "kmer" ? "selected" : ""}>k-tuple (hızlı)</option>
              <option value="alignment" ${MS.distance === "alignment" ? "selected" : ""}>İkili hizalama (yavaş)</option>
            </select>
          </label>
        </div>

        ${protein ? `<label class="dg-f">İkame matrisi (protein)
          <select id="ms-matrix" class="in${errField("matrix")}">
            ${MS_MATRICES.map(m => `<option value="${m}" ${MS.matrix === m ? "selected" : ""}>${m}</option>`).join("")}
          </select></label>` : `<div class="cd-grid">
          <label class="dg-f">Eşleşme puanı
            <input id="ms-match" type="number" min="1" max="100" step="1" class="in mono${errField("match")}" value="${msEsc(MS.match)}">
          </label>
          <label class="dg-f">Yanlış eşleşme puanı
            <input id="ms-mismatch" type="number" min="-100" max="-1" step="1" class="in mono${errField("mismatch")}" value="${msEsc(MS.mismatch)}">
          </label>
        </div>`}

        <div class="cd-grid">
          <label class="dg-f">Boşluk açma
            <input id="ms-go" type="number" min="-200" max="-1" step="1" class="in mono${errField("gap_open")}" value="${msEsc(MS.gap_open)}">
          </label>
          <label class="dg-f">Boşluk uzatma
            <input id="ms-ge" type="number" min="-50" max="-1" step="1" class="in mono${errField("gap_extend")}" value="${msEsc(MS.gap_extend)}">
          </label>
        </div>

        <details class="pq-adv-box">
          <summary>Görünüm</summary>
          <label class="dg-f">Blok genişliği (sütun)
            <input id="ms-block" type="number" min="20" max="200" step="10" class="in mono" value="${msEsc(MS.block)}">
          </label>
        </details>

        <div class="dg-form pr-bar">
          <button type="button" class="btn primary" id="ms-run" ${MSX.busy || !msReady() ? "disabled" : ""}>${MSX.busy ? "Hizalanıyor…" : "Dizileri hizala"}</button>
        </div>
        ${MSX.err ? `<div class="warns err" role="alert">${msEsc(MSX.err.message)}</div>` : ""}
        <p class="muted lc-caveat">Gizlilik: Yalnızca hizalama tercihleri <code>localStorage</code>'da tutulur; diziler tarayıcı kalıcı belleğine yazılmaz ve dışarıya gönderilmez.</p>
      </section>

      <section class="nt-out" aria-live="polite">
        <div class="rcard">${body}</div>
        <details class="dg-lim"><summary>Sınırlar ve bilimsel kaynaklar</summary>
          <ul class="pm-lims">${MS_LIMITS.map(x => `<li>${x}</li>`).join("")}</ul>
          <h4 class="cd-refh">Kaynaklar</h4>
          <ul class="pm-lims">${MS_REFS.map(x => `<li>${msEsc(x)}</li>`).join("")}</ul>
        </details>
      </section>
    </div>
  </div>`;

  const on = (id, ev, fn) => { const node = $(id); if (node) node[ev] = fn; };
  const numIn = (id, key) => on(id, "oninput", e => {
    MS[key] = e.target.value === "" ? "" : Number(e.target.value);
    msSave();
    msSyncRunBtn();
  });
  on("#ms-seq", "oninput", e => { MS.sequences = e.target.value; msSyncRunBtn(); });
  on("#ms-type", "onchange", e => {
    MS.seq_type = e.target.value;
    // the engine's own defaults differ by alphabet; keep the panel in step so the gap guard stays satisfiable
    MS.gap_open = e.target.value === "dna" ? -10 : -11;
    msSave();
    renderMsa();
  });
  on("#ms-dist", "onchange", e => { MS.distance = e.target.value; msSave(); msSyncRunBtn(); });
  on("#ms-matrix", "onchange", e => { MS.matrix = e.target.value; msSave(); msSyncRunBtn(); });
  numIn("#ms-match", "match");
  numIn("#ms-mismatch", "mismatch");
  numIn("#ms-go", "gap_open");
  numIn("#ms-ge", "gap_extend");
  on("#ms-block", "oninput", e => { MS.block = Number(e.target.value); msSave(); renderMsa(); });
  on("#ms-marks", "onchange", e => { MSX.marks = !!e.target.checked; renderMsa(); });
  on("#ms-run", "onclick", () => msRun());
  on("#ms-ex-prot", "onclick", () => msLoadExample("protein"));
  on("#ms-ex-dna", "onclick", () => msLoadExample("dna"));
  on("#ms-wb", "onclick", () => msPullWorkbench());
  on("#ms-clear", "onclick", () => {
    MS.sequences = "";
    MSX.runSeq += 1;
    MSX.res = null; MSX.ev = null; MSX.evErr = null;
    MSX.job = null;
    MSX.key = "";
    MSX.err = null;
    renderMsa();
  });
  on("#ms-inv-pick", "onchange", e => { if (e.target.value) msPullInventory(e.target.value); });
  on("#ms-to-cons", "onclick", () => msSendToConservation());
  on("#ms-consensus", "onclick", () => msOpenConsensus());
  on("#ms-copy", "onclick", () => {
    if (!MSX.res) return;
    const text = msSummary(MSX.res);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => toast("Özet panoya kopyalandı.")).catch(() => toast("Pano erişimi reddedildi."));
    } else {
      toast("Kopyalamak için hizalama dosyasını indirin.");
    }
  });
}

function msaCommands() {
  const d = typeof doc === "function" ? doc() : null;
  const bare = d ? String(d.seq || "").replace(/-/g, "") : "";
  const wbReady = !!(bare.length && bare.length <= MS_MAX_LEN);
  const haveRes = !!MSX.res;
  return [
    { l: "Çoklu dizi hizalaması (kılavuz ağaç + profil hizalama)", run: () => nav("msa") },
    { l: "Hizalama — tezgâhtaki diziyi listeye ekle", off: wbReady ? null : "tezgâhta uygun belge yok",
      run: () => { msPullWorkbench(); nav("msa"); } },
    { l: "Hizalama — sentetik protein ailesini yükle", run: () => { nav("msa"); msLoadExample("protein"); } },
    { l: "Hizalama — sentetik nükleotid ailesini yükle", run: () => { nav("msa"); msLoadExample("dna"); } },
    { l: "Hizalama — sonucu korunmuşluk aracına gönder", off: haveRes ? null : "hazır hizalama yok",
      run: () => msSendToConservation() },
  ];
}
