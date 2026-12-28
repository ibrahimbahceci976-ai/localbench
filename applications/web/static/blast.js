/* LocalBench — offline local BLAST view ("BLAST").

   Who computes what:
     - Every hit, identity percentage, coverage, E-value, bit score, strand and coordinate comes from NCBI
       BLAST+ running on this machine, launched by the engine (native.blast) through the normal /api/jobs
       endpoint. The database is built for each run from the "subject" FASTA the user supplies, inside the
       job's own temporary directory, and deleted afterwards. This module searches nothing in the browser:
       it parses pasted text into FASTA records, checks the limits the engine also enforces, and formats
       strings the engine already produced.
     - Every reported HSP was re-counted by the engine from BLAST's own alignment strings and checked
       against the input residues at the reported coordinates (reverse complement for a minus-strand hit);
       the panel only shows that verdict, it does not re-derive it.
     - BLAST+ is public domain but is NOT shipped with LocalBench. The panel asks /api/native/blast/status
       first, so it can say "not installed, here is where to put it" before anybody types a sequence.
     - Privacy: only search preferences (program, task, thresholds, strand, masking, block width) are stored
       in localStorage. Pasted or loaded sequences stay in memory for this visit only. No network mode of
       BLAST+ is permitted and usage reporting is off: nothing is sent to NCBI.

   Pure helpers (blNum, blStrictNum, blFasta, blCount, blValidateParams, blReady, blSummary, blAlignBlocks,
   blQueryRows, blLoadSequence, blastCommands) are tested in node: tests/test_blast_panel.py. */

const BL_KEY = "localbench-blast-v1";
const BL_SETTING_KEYS = ["program", "task", "evalue", "max_targets", "min_identity", "min_coverage",
                         "word_size", "strand", "filter_low_complexity", "block"];
// These mirror localbench.native.blast (MAX_QUERIES, MAX_SUBJECTS, MAX_QUERY_LENGTH, MAX_SUBJECT_LENGTH,
// MAX_QUERY_TOTAL, MAX_SUBJECT_TOTAL, SHORT_QUERY); tests/test_blast_panel.py asserts they stay in step.
const BL_MAX_QUERIES = 50;
const BL_MAX_SUBJECTS = 200;
const BL_MAX_QUERY_LEN = 50000;
const BL_MAX_SUBJECT_LEN = 1000000;
const BL_MAX_QUERY_TOTAL = 200000;
const BL_MAX_SUBJECT_TOTAL = 5000000;
const BL_SHORT_QUERY = 30;
const BL_PROGRAMS = ["auto", "blastn", "blastp"];
const BL_TASKS = ["auto", "megablast", "dc-megablast", "blastn", "blastn-short"];
const BL_STRANDS = ["both", "plus", "minus"];
// localbench.native.blast WORD_LIMITS: BLAST+ itself rejects anything outside these
const BL_WORD_LIMITS = { blastn: [4, 64], blastp: [2, 7] };

const BL_RISK_LABELS = {
  no_hit: "İsabet yok",
  low_coverage: "Düşük kapsama",
  ambiguous_best_hit: "Belirsiz en iyi isabet",
  short_query_task: "Kısa sorgu / görev uyumsuz",
  recount_disagreement: "Yeniden sayım tutmadı",
  truncated_target_list: "Liste kesilmiş olabilir",
};

const BL_LIMITS = [
  "BLAST <b>sezgisel (heuristic)</b> bir aramadır, tüketici (exhaustive) değil. Hizalamayı yalnız birebir " +
    "eşleşen kelime tohumlarından başlatıp uzatır; tohum üretmeyen gerçek ama zayıf bir benzerlik hiç " +
    "raporlanmaz. <b>Boş sonuç, benzerlik olmadığının kanıtı değildir</b>; bu görev ve kelime boyutuyla " +
    "benzerlik bulunamadığının kanıtıdır.",
  "E-değeri aranan veri tabanının büyüklüğüne bağlıdır. Buradaki veri tabanı her koşu için <b>sizin " +
    "verdiğiniz hedef dizilerden</b> kurulur; bu yüzden bu E-değerleri NCBI nr/nt üzerinde hesaplanmış " +
    "değerlerle karşılaştırılamaz ve hedef ekledikçe büyür. Bit skoru koşular arasında karşılaştırılabilir, " +
    "E-değeri karşılaştırılamaz.",
  "NCBI BLAST+ kamu malıdır ama LocalBench ile <b>dağıtılmaz</b>: blastn/blastp ve makeblastdb yoksa araç " +
    "'unavailable' döndürür, bulunduğunda ise makinedeki sürüm her sonuçla birlikte kaydedilir. Farklı bir " +
    "BLAST+ sürümü farklı isabetler üretebilir.",
  "Hiçbir ağ modu kullanılmaz. <code>-remote</code>, <code>-entrez_query</code> ve *_url liste seçenekleri " +
    "süreç başlamadan reddedilir, kullanım raporlaması kapatılır (<code>BLAST_USAGE_REPORT=false</code>) ve " +
    "geçici veri tabanı koşudan sonra silinir. NCBI'ye hiçbir şey gönderilmez, hiçbir dizi bu makineden " +
    "çıkmaz.",
  "Kapsam bilerek sınırlıdır: en çok " + BL_MAX_QUERIES + " sorgu (her biri " +
    BL_MAX_QUERY_LEN.toLocaleString("tr-TR") + " kalıntı), " + BL_MAX_SUBJECTS + " hedef (her biri " +
    BL_MAX_SUBJECT_LEN.toLocaleString("tr-TR") + " kalıntı) ve arama için 300 saniye. Yalnız blastn ve " +
    "blastp sunulur; blastx, tblastn, tblastx, psiblast ve taksonomi süzgeçli aramalar bağlı değildir.",
  "Raporlanan her HSP koşu sırasında doğrulanır: hizalama dizgelerinden kimlik, uzunluk ve yanlış eşleşme " +
    "yeniden sayılıp BLAST'ın yazdığı sayılarla karşılaştırılır; boşlukları silinmiş dizgeler, bildirilen " +
    "koordinatlardaki girdi kalıntılarına birebir eşit olmalıdır (eksi iplikte ters tümleyen alınır). " +
    "Tutmayan isabet 'yeniden sayım tutmadı' işaretiyle gelir. Bu doğrulama <b>BLAST'ın raporladığını</b> " +
    "kapsar, <b>kaçırmış olabileceğini</b> değil.",
];

const BL_REFS = [
  "Altschul, S. F., Gish, W., Miller, W., Myers, E. W. & Lipman, D. J. (1990). Basic local alignment search tool. Journal of Molecular Biology, 215(3), 403–410. doi:10.1016/S0022-2836(05)80360-2",
  "Altschul, S. F., Madden, T. L., Schäffer, A. A., Zhang, J., Zhang, Z., Miller, W. & Lipman, D. J. (1997). Gapped BLAST and PSI-BLAST: a new generation of protein database search programs. Nucleic Acids Research, 25(17), 3389–3402. doi:10.1093/nar/25.17.3389",
  "Camacho, C., Coulouris, G., Avagyan, V., Ma, N., Papadopoulos, J., Bealer, K. & Madden, T. L. (2009). BLAST+: architecture and applications. BMC Bioinformatics, 10, 421. doi:10.1186/1471-2105-10-421",
  "Zhang, Z., Schwartz, S., Wagner, L. & Miller, W. (2000). A greedy algorithm for aligning DNA sequences. Journal of Computational Biology, 7(1-2), 203–214. doi:10.1089/10665270050081478 (megablast)",
  "Karlin, S. & Altschul, S. F. (1990). Methods for assessing the statistical significance of molecular sequence features by using general scoring schemes. PNAS, 87(6), 2264–2268. doi:10.1073/pnas.87.6.2264 (E-değeri)",
  "NCBI (2023). BLAST+ usage reporting and how to opt out. NCBI Book NBK569851. (Bu arayüzün BLAST_USAGE_REPORT=false ayarlamasının gerekçesi)",
];

const BL = Object.assign({
  query: "",
  subject: "",
  program: "auto",
  task: "auto",
  evalue: 1e-5,
  max_targets: 50,
  min_identity: 0,
  min_coverage: 0,
  word_size: 0,
  strand: "both",
  filter_low_complexity: true,
  block: 60,
}, (() => {
  try {
    const raw = JSON.parse(localStorage.getItem(BL_KEY)) || {};
    const safe = {};
    for (const k of BL_SETTING_KEYS) if (k in raw) safe[k] = raw[k];
    return safe;
  } catch (e) { return {}; }
})());

// Never persisted
const BLX = {
  busy: false,
  runSeq: 0,
  err: null,
  res: null,
  job: null,
  key: "",
  ex: null,
  status: null,
  fetchingStatus: false,
  invList: null,
  fetchingInv: false,
  open: null,
};

function blEsc(s) {
  return typeof esc === "function"
    ? esc(s)
    : String(s == null ? "" : s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c]));
}

function blSave() {
  try {
    // Only non-sequence preferences go to localStorage (privacy rule: sequences never leave session memory).
    const out = {};
    for (const k of BL_SETTING_KEYS) out[k] = BL[k];
    localStorage.setItem(BL_KEY, JSON.stringify(out));
  } catch (e) { /* storage unavailable: works in memory */ }
}

/* ---------------------------------------------------------------- pure helpers */
function blNum(v, digits) {
  if (v == null || v === "" || Number.isNaN(Number(v))) return "—";
  const n = Number(v);
  const s = typeof digits === "number" ? n.toFixed(digits) : String(n);
  return s.replace(".", ",");
}

function blStrictNum(v) {
  if (v === "" || v == null || typeof v === "boolean") return NaN;
  if (typeof v === "string" && v.trim() === "") return NaN;
  const n = Number(v);
  return Number.isFinite(n) ? n : NaN;
}

/* E-values span many orders of magnitude: show the small ones in exponent form, the rest plainly. */
function blEvalue(v) {
  const n = Number(v);
  if (!Number.isFinite(n)) return "—";
  if (n === 0) return "0";
  if (n < 1e-3 || n >= 1e4) return n.toExponential(2).replace(".", ",");
  return n.toPrecision(3).replace(".", ",");
}

/* Normalise pasted text into FASTA. Bare sequence lines become dizi_1, dizi_2 … (one record per line). */
function blFasta(text) {
  const t = String(text == null ? "" : text).replace(/\r\n/g, "\n").trim();
  if (!t) return "";
  if (t.startsWith(">")) return t + "\n";
  const lines = t.split("\n").map(x => x.replace(/\s+/g, "").toUpperCase()).filter(Boolean);
  if (!lines.length) return "";
  return lines.map((s, i) => ">dizi_" + (i + 1) + "\n" + s + "\n").join("");
}

/* Count records and measure them, so the panel can refuse out-of-range input before posting a job.
   This is record bookkeeping, not biology: nothing is searched, scored or aligned here. */
function blCount(fasta, maxLen) {
  const limit = Number.isFinite(maxLen) ? maxLen : BL_MAX_QUERY_LEN;
  const out = { n: 0, records: [], tooLong: [], empty: [], duplicates: [], residues: 0, shortest: 0, longest: 0 };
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
    const bare = rec.seq.replace(/[-.\s]/g, "");
    rec.residues = bare.length;
    out.residues += bare.length;
    if (!bare.length) out.empty.push(rec.name);
    else if (bare.length > limit) out.tooLong.push(rec.name);
  }
  const lens = out.records.map(r => r.residues || 0).filter(x => x > 0).sort((a, b) => a - b);
  out.shortest = lens.length ? lens[0] : 0;
  out.longest = lens.length ? lens[lens.length - 1] : 0;
  return out;
}

/* Nucleotide or protein, by the same rule the engine uses (localbench.native.blast.detect_type): a record is
   nucleotide when almost every letter is ACGTU or an IUPAC ambiguity code. Used only to warn early. */
function blAlphabet(records) {
  const letters = (records || []).map(r => String(r.seq || "").replace(/[-.\s]/g, "")).join("");
  if (!letters.length) return "unknown";
  let nt = 0;
  for (const c of letters) if ("ACGTURYSWKMBDHVN".includes(c)) nt += 1;
  return nt / letters.length >= 0.9 ? "nucl" : "prot";
}

function blValidateParams(state) {
  const s = state || BL;
  const qf = blFasta(s.query);
  const sf = blFasta(s.subject);
  if (!qf) return { ok: false, field: "query", message: "Aranacak sorgu dizisi gerekli (FASTA)." };
  if (!sf) return { ok: false, field: "subject", message: "Veri tabanı için hedef dizi gerekli (FASTA)." };
  const q = blCount(qf, BL_MAX_QUERY_LEN);
  const t = blCount(sf, BL_MAX_SUBJECT_LEN);
  const side = [
    ["query", q, BL_MAX_QUERIES, BL_MAX_QUERY_LEN, BL_MAX_QUERY_TOTAL, "sorgu"],
    ["subject", t, BL_MAX_SUBJECTS, BL_MAX_SUBJECT_LEN, BL_MAX_SUBJECT_TOTAL, "hedef"],
  ];
  for (const [field, cnt, maxN, maxLen, maxTotal, word] of side) {
    if (!cnt.n) return { ok: false, field, message: `En az bir ${word} dizisi gerekir.` };
    if (cnt.n > maxN) {
      return { ok: false, field, message: `En fazla ${maxN} ${word} dizisi; ${cnt.n} kayıt verildi.` };
    }
    if (cnt.empty.length) return { ok: false, field, message: `Boş kayıt: ${cnt.empty.join(", ")}` };
    if (cnt.duplicates.length) {
      return { ok: false, field, message: `Dizi adları benzersiz olmalı; yinelenen: ${cnt.duplicates.join(", ")}` };
    }
    if (cnt.tooLong.length) {
      return {
        ok: false, field,
        message: `${word[0].toUpperCase()}${word.slice(1)} başına sınır ${maxLen.toLocaleString("tr-TR")} kalıntı; çok uzun: ${cnt.tooLong.join(", ")}`,
      };
    }
    if (cnt.residues > maxTotal) {
      return {
        ok: false, field,
        message: `Toplam ${word} uzunluğu ${cnt.residues.toLocaleString("tr-TR")} kalıntı; sınır ${maxTotal.toLocaleString("tr-TR")}.`,
      };
    }
  }
  if (!BL_PROGRAMS.includes(s.program)) {
    return { ok: false, field: "program", message: "Program: otomatik, blastn ya da blastp olmalı." };
  }
  if (!BL_TASKS.includes(s.task)) {
    return { ok: false, field: "task", message: `Görev ${BL_TASKS.join(", ")} arasından seçilmeli.` };
  }
  if (!BL_STRANDS.includes(s.strand)) {
    return { ok: false, field: "strand", message: "İplik: her ikisi, artı ya da eksi olmalı." };
  }
  // The engine refuses a mixed alphabet; say so here instead of spending a job on it.
  const qa = blAlphabet(q.records);
  const ta = blAlphabet(t.records);
  if (qa !== "unknown" && ta !== "unknown" && qa !== ta) {
    return {
      ok: false, field: "subject",
      message: `Sorgu ${qa === "nucl" ? "nükleotid" : "protein"}, hedef ${ta === "nucl" ? "nükleotid" : "protein"} görünüyor; blastn ve blastp aynı alfabeyi ister.`,
    };
  }
  const program = s.program === "auto" ? (qa === "prot" ? "blastp" : "blastn") : s.program;
  if (program === "blastn" && qa === "prot") {
    return { ok: false, field: "program", message: "blastn nükleotid sorgu ister; sorgu protein görünüyor." };
  }
  if (program === "blastp" && qa === "nucl") {
    return { ok: false, field: "program", message: "blastp protein sorgu ister; sorgu nükleotid görünüyor." };
  }

  const ev = blStrictNum(s.evalue);
  if (!Number.isFinite(ev) || ev < 1e-200 || ev > 1e6) {
    return { ok: false, field: "evalue", message: "E-değeri eşiği 1e-200 ile 1e6 arasında olmalı." };
  }
  const int = (key, lo, hi, label) => {
    const v = blStrictNum(s[key]);
    if (!Number.isFinite(v) || v < lo || v > hi || !Number.isInteger(v)) {
      return { field: key, message: `${label} ${lo} ile ${hi} arasında tam sayı olmalı.` };
    }
    return null;
  };
  const pct = (key, label) => {
    const v = blStrictNum(s[key]);
    if (!Number.isFinite(v) || v < 0 || v > 100) {
      return { field: key, message: `${label} %0 ile %100 arasında olmalı.` };
    }
    return null;
  };
  const checks = [
    int("max_targets", 1, 500, "En çok hedef"),
    pct("min_identity", "En az kimlik"),
    pct("min_coverage", "En az kapsama"),
    int("word_size", 0, 64, "Kelime boyutu"),
  ];
  for (const c of checks) if (c) return { ok: false, field: c.field, message: c.message };

  const ws = blStrictNum(s.word_size);
  if (ws) {
    const [lo, hi] = BL_WORD_LIMITS[program] || BL_WORD_LIMITS.blastn;
    if (ws < lo || ws > hi) {
      return { ok: false, field: "word_size", message: `Kelime boyutu ${program} için ${lo}–${hi} arasında olmalı.` };
    }
    if (ws > q.shortest) {
      return {
        ok: false, field: "word_size",
        message: `Kelime boyutu ${ws}, en kısa sorgudan (${q.shortest} kalıntı) uzun: hiçbir tohum eşleşemez.`,
      };
    }
  }
  return {
    ok: true,
    query: qf,
    subject: sf,
    program,
    alphabet: qa,
    counts: { query: q, subject: t },
    params: {
      program: s.program,
      task: s.task,
      evalue: ev,
      max_targets: blStrictNum(s.max_targets),
      min_identity: blStrictNum(s.min_identity),
      min_coverage: blStrictNum(s.min_coverage),
      word_size: ws || 0,
      strand: s.strand,
      filter_low_complexity: !!s.filter_low_complexity,
    },
  };
}

function blReady(state) {
  return blValidateParams(state || BL).ok;
}

function blSummary(res) {
  if (!res || !Array.isArray(res.hits)) return "";
  const parts = [
    `${res.program} ${res.task}`,
    `${res.n_queries} sorgu → ${res.n_subjects} hedef`,
    `${res.n_hits} isabet`,
    `doğrulanan ${res.n_verified_hits}/${res.n_hits}`,
  ];
  if ((res.queries_without_hit || []).length) parts.push(`isabetsiz ${res.queries_without_hit.length} sorgu`);
  parts.push(res.clean ? "işaret yok" : `${res.n_risks} işaret`);
  if (res.blast_version) parts.push("BLAST+ " + res.blast_version);
  return parts.join(" · ");
}

/* Per-query rows for the overview table: everything is read from the engine's own `queries` list. */
function blQueryRows(res) {
  if (!res || !Array.isArray(res.queries)) return [];
  return res.queries.map(q => ({
    id: q.id,
    length: q.length,
    hits: q.n_hits,
    subjects: q.n_subjects,
    best: q.best_subject,
    identity: q.best_identity,
    coverage: q.best_coverage,
    evalue: q.best_evalue,
    bitscore: q.best_bitscore,
    strand: q.best_strand,
    second: q.second_subject,
    margin: q.bitscore_margin,
  }));
}

/* Cut one HSP's aligned pair into readable blocks with a midline, exactly like BLAST's own report.
   The midline is drawn from the two strings as they came back; no residue is recomputed or recoloured. */
function blAlignBlocks(hit, width) {
  if (!hit || !hit.query_aligned || !hit.subject_aligned) return [];
  const q = String(hit.query_aligned);
  const s = String(hit.subject_aligned);
  if (q.length !== s.length) return [];
  const w = Number.isInteger(width) && width >= 20 && width <= 200 ? width : 60;
  const qStep = 1;
  const sStep = hit.strand === "minus" ? -1 : 1;
  const out = [];
  let qPos = Number(hit.q_start);
  let sPos = Number(hit.s_start);
  for (let i = 0; i < q.length; i += w) {
    const qa = q.slice(i, i + w);
    const sa = s.slice(i, i + w);
    let mid = "";
    for (let k = 0; k < qa.length; k++) {
      mid += (qa[k] === "-" || sa[k] === "-") ? " " : (qa[k] === sa[k] ? "|" : " ");
    }
    const qUsed = qa.replace(/-/g, "").length;
    const sUsed = sa.replace(/-/g, "").length;
    const qFrom = qPos;
    const sFrom = sPos;
    const qTo = qUsed ? qPos + qStep * (qUsed - 1) : qPos;
    const sTo = sUsed ? sPos + sStep * (sUsed - 1) : sPos;
    qPos = qUsed ? qTo + qStep : qPos;
    sPos = sUsed ? sTo + sStep : sPos;
    out.push({ qFrom, qTo, sFrom, sTo, query: qa, subject: sa, midline: mid });
  }
  return out;
}

function blLoadSequence(fasta, field, append) {
  const key = field === "subject" ? "subject" : "query";
  const text = blFasta(fasta);
  BL[key] = append && String(BL[key]).trim() ? (String(BL[key]).replace(/\s*$/, "") + "\n" + text) : text;
  BLX.runSeq += 1;
  BLX.err = null;
  BLX.res = null; BLX.ev = null; BLX.evErr = null;
  BLX.job = null;
  BLX.key = "";
  BLX.open = null;
}

/* ---------------------------------------------------------------- data loaders & engine calls */
async function blLoadStatus() {
  if (BLX.status !== null || BLX.fetchingStatus) return;
  BLX.fetchingStatus = true;
  try {
    BLX.status = await api("/api/native/blast/status");
  } catch (e) {
    BLX.status = { available: false, error: e.message || String(e) };
  } finally {
    BLX.fetchingStatus = false;
    if (S.view === "blast") renderBlast();
  }
}

async function blLoadInventory() {
  if (BLX.invList !== null || BLX.fetchingInv) return;
  BLX.fetchingInv = true;
  try {
    const inv = await api("/api/inventory");
    BLX.invList = (inv && Array.isArray(inv.items) ? inv.items : [])
      .filter(x => Number(x.length) >= 10 && Number(x.length) <= BL_MAX_SUBJECT_LEN);
  } catch (e) {
    BLX.invList = [];
  } finally {
    BLX.fetchingInv = false;
    if (S.view === "blast") renderBlast();
  }
}

async function blLoadExample(which) {
  if (BLX.busy) return;
  BLX.busy = true;
  if (S.view === "blast") renderBlast();
  try {
    BLX.ex = BLX.ex || await api("/api/native/examples");
    const ex = (BLX.ex["native.blast"] || {})[which || "nucleotide"];
    if (!ex) throw new Error("sentetik örnek bulunamadı");
    BL.query = ex.inputs.query;
    BL.subject = ex.inputs.subject;
    if (ex.params) for (const k of BL_SETTING_KEYS) if (k in ex.params) BL[k] = ex.params[k];
    BLX.runSeq += 1;
    BLX.res = null; BLX.ev = null; BLX.evErr = null;
    BLX.job = null;
    BLX.key = "";
    BLX.err = null;
    BLX.open = null;
    blSave();
  } catch (e) {
    BLX.err = { message: "Örnek yüklenemedi: " + (e.message || e), field: null };
  } finally {
    BLX.busy = false;
    if (S.view === "blast") renderBlast();
  }
}

function blPullWorkbench(field) {
  if (BLX.busy) { toast("Arama sürerken yeni dizi eklenemez."); return; }
  const d = typeof doc === "function" ? doc() : null;
  if (!d) { toast("Tezgâhta açık belge yok."); return; }
  const bare = String(d.seq || "").replace(/-/g, "");
  if (!bare.length) { toast("Tezgâhtaki belge boş."); return; }
  const limit = field === "subject" ? BL_MAX_SUBJECT_LEN : BL_MAX_QUERY_LEN;
  if (bare.length > limit) {
    toast(`Tezgâhtaki dizi ${bare.length} kalıntı; sınır ${limit.toLocaleString("tr-TR")}.`);
    return;
  }
  blLoadSequence(`>${d.name || "tezgah_dizi"}\n${d.seq}\n`, field, true);
  toast(`${d.name} tezgâhtan ${field === "subject" ? "hedeflere" : "sorgulara"} eklendi.`);
  if (S.view === "blast") renderBlast();
}

async function blPullInventory(id, field) {
  if (!id || BLX.busy) return;
  BLX.busy = true;
  if (S.view === "blast") renderBlast();
  try {
    const rec = await api(`/api/inventory/${encodeURIComponent(id)}`);
    blLoadSequence(rec.fasta || `>${rec.name}\n${rec.sequence}\n`, field, true);
    toast(`${rec.name} envanterden eklendi.`);
  } catch (e) {
    BLX.err = { message: "Envanter kaydı alınamadı: " + (e.message || e), field: null };
  } finally {
    BLX.busy = false;
    if (S.view === "blast") renderBlast();
  }
}

function blOpenHit(id) {
  BLX.open = BLX.open === id ? null : id;
  if (S.view === "blast") renderBlast();
}

/* Hand the subject region of one hit to the workbench, with the coordinates in the name so nothing is
   silently renamed. The letters are BLAST's own aligned string with its gaps removed. */
function blOpenHitSequence(id) {
  const hit = ((BLX.res || {}).hits || []).find(h => h.id === id);
  if (!hit) return;
  const seq = String(hit.subject_aligned || "").replace(/-/g, "");
  if (!seq) { toast("Bu isabetin hizalama dizgesi boş."); return; }
  if (typeof openFasta === "function") {
    openFasta(`>${hit.subject}_${hit.s_start}-${hit.s_end}${hit.strand === "minus" ? "_ters" : ""}\n${seq}\n`, "blast_isabet");
    toast("İsabet bölgesi tezgâha açıldı.");
  }
}

function blCurrentKey() {
  const v = blValidateParams(BL);
  return v.ok ? (v.query + "\u0000" + v.subject + "\u0000" + JSON.stringify(v.params)) : "";
}

async function blRun() {
  if (BLX.busy) return;
  const v = blValidateParams(BL);
  if (!v.ok) {
    BLX.err = { message: v.message, field: v.field };
    if (S.view === "blast") renderBlast();
    return;
  }
  const seq = ++BLX.runSeq;
  BLX.busy = true;
  BLX.err = null;
  if (S.view === "blast") renderBlast();
  const body = {
    tool: "native.blast",
    mode: S.mode,
    params: v.params,
    inputs: { query: v.query, subject: v.subject },
  };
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
      if (seq !== BLX.runSeq) return;
      await new Promise(res => setTimeout(res, 150));
      j = await api("/api/jobs/" + encodeURIComponent(posted.id));
    }
    if (seq !== BLX.runSeq) return;
    if (j.status !== "done") {
      throw Object.assign(
        new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null }
      );
    }
    BLX.res = j.results;
    BLX.ev = j.evidence || null;
    BLX.evErr = j.evidence_error || null;
    BLX.job = j.id;
    BLX.key = v.query + "\u0000" + v.subject + "\u0000" + JSON.stringify(v.params);
    BLX.err = null;
    BLX.open = (j.results.hits || []).length ? j.results.hits[0].id : null;
  } catch (e) {
    if (seq !== BLX.runSeq) return;
    BLX.res = null; BLX.ev = null; BLX.evErr = null;
    BLX.job = null;
    BLX.key = "";
    BLX.err = { message: e.message || String(e), field: e.field || null };
  } finally {
    if (seq === BLX.runSeq) {
      BLX.busy = false;
      if (S.view === "blast") renderBlast();
    }
  }
}

/* ---------------------------------------------------------------- view */
function blSyncRunBtn() {
  const b = $("#bl-run");
  if (b) b.disabled = BLX.busy || !blReady();
}

function blHitTable(res) {
  const rows = (res.hits || []).map(h => `<tr class="${BLX.open === h.id ? "bl-sel" : ""}">
    <td><button type="button" class="btn ghost xs bl-hit" data-hit="${blEsc(h.id)}">${blEsc(h.id)}</button></td>
    <td class="mono">${blEsc(h.query)}</td>
    <td class="mono">${blEsc(h.subject)}</td>
    <td class="mono">%${blNum(h.identity, 1)}</td>
    <td class="mono">%${blNum(h.query_coverage, 1)}</td>
    <td class="mono">${blEsc(h.length)}</td>
    <td class="mono">${blEsc(h.mismatches)}/${blEsc(h.gap_opens)}</td>
    <td class="mono">${blEsc(h.q_start)}–${blEsc(h.q_end)}</td>
    <td class="mono">${blEsc(h.s_start)}–${blEsc(h.s_end)}${h.strand === "minus" ? " <span class=\"badge info\">eksi</span>" : ""}</td>
    <td class="mono">${blEvalue(h.evalue)}</td>
    <td class="mono">${blNum(h.bitscore, 1)}</td>
    <td>${h.verified ? "<span class=\"badge ok\">✓</span>" : "<span class=\"badge warn\">!</span>"}</td>
  </tr>`).join("");
  return `<div class="pr-wl-tblwrap"><table class="lc-tbl bl-hits">
    <thead><tr><th>İsabet</th><th>Sorgu</th><th>Hedef</th><th>Kimlik</th><th>Kapsama</th><th>Uzunluk</th>
      <th>Yanlış/boşluk</th><th>Sorgu yeri</th><th>Hedef yeri</th><th>E-değeri</th><th>Bit</th><th>Doğrulandı</th></tr></thead>
    <tbody>${rows}</tbody>
  </table></div>`;
}

function blQueryTable(res) {
  const rows = blQueryRows(res).map(q => `<tr>
    <td class="mono">${blEsc(q.id)}</td>
    <td class="mono">${blEsc(q.length)}</td>
    <td class="mono">${blEsc(q.hits)}</td>
    <td class="mono">${q.best ? blEsc(q.best) : "<span class=\"muted\">isabet yok</span>"}</td>
    <td class="mono">${q.identity == null ? "—" : "%" + blNum(q.identity, 1)}</td>
    <td class="mono">${q.coverage == null ? "—" : "%" + blNum(q.coverage, 1)}</td>
    <td class="mono">${q.evalue == null ? "—" : blEvalue(q.evalue)}</td>
    <td class="mono">${q.strand ? blEsc(q.strand === "minus" ? "eksi" : "artı") : "—"}</td>
    <td class="mono">${q.margin == null ? "—" : "%" + blNum(q.margin, 1)}</td>
  </tr>`).join("");
  return `<div class="pr-wl-tblwrap"><table class="lc-tbl">
    <thead><tr><th>Sorgu</th><th>Uzunluk</th><th>İsabet</th><th>En iyi hedef</th><th>Kimlik</th>
      <th>Kapsama</th><th>E-değeri</th><th>İplik</th><th>2. hedef / en iyi (bit)</th></tr></thead>
    <tbody>${rows}</tbody>
  </table></div>`;
}

function blAlignmentView(res) {
  const hit = (res.hits || []).find(h => h.id === BLX.open);
  if (!hit) return "";
  const blocks = blAlignBlocks(hit, BL.block).map(b => {
    const pad = Math.max(String(b.qFrom).length, String(b.sFrom).length, String(b.qTo).length, String(b.sTo).length, 4);
    const lines = [
      `Sorgu ${String(b.qFrom).padStart(pad)} ${b.query} ${b.qTo}`,
      `      ${"".padStart(pad)} ${b.midline}`,
      `Hedef ${String(b.sFrom).padStart(pad)} ${b.subject} ${b.sTo}`,
    ].join("\n");
    return `<pre class="bl-aln mono">${blEsc(lines)}</pre>`;
  }).join("");
  const v = hit.verification || {};
  const vrows = Object.keys(v).map(k => `<li>${blEsc(k)}: ${v[k] ? "<b>✓</b>" : "<b class=\"bl-bad\">tutmadı</b>"}</li>`).join("");
  return `<div class="pq-sec">
    <div class="ms-alnbar">
      <h4>${blEsc(hit.id)}: ${blEsc(hit.query)} → ${blEsc(hit.subject)}</h4>
      <span class="muted">%${blNum(hit.identity, 2)} kimlik · ${blEsc(hit.length)} sütun · E ${blEvalue(hit.evalue)} · ${blNum(hit.bitscore, 1)} bit · ${blEsc(hit.strand === "minus" ? "eksi iplik" : "artı iplik")}</span>
    </div>
    ${blocks}
    <details class="pq-adv-box"><summary>Bu isabetin doğrulaması</summary>
      <ul class="pm-lims">${vrows}</ul>
      <p class="muted">Hizalama dizgelerinden yeniden sayım: ${blEsc(hit.recount ? hit.recount.matches : "—")} eşleşme, ${blEsc(hit.recount ? hit.recount.mismatches : "—")} yanlış eşleşme, ${blEsc(hit.recount ? hit.recount.gap_columns : "—")} boşluk sütunu, kimlik %${blNum(hit.recount ? hit.recount.identity_percent : null, 3)}.</p>
    </details>
    <div class="row cd-actions">
      <button type="button" class="btn ghost sm" id="bl-hit-seq">İsabet bölgesini tezgâha aç</button>
    </div>
  </div>`;
}

function renderBlast() {
  const el = $("#blast");
  if (!el) return;
  if (BLX.status === null) blLoadStatus();
  if (BLX.invList === null) blLoadInventory();

  const errField = f => (BLX.err && BLX.err.field === f) ? " err" : "";
  const stale = !!(BLX.res && BLX.key && BLX.key !== blCurrentKey());
  const d = typeof doc === "function" ? doc() : null;
  const wbReady = !!(d && String(d.seq || "").replace(/-/g, "").length);
  const st = BLX.status || {};
  const installed = st.available === true;
  const qc = blCount(blFasta(BL.query), BL_MAX_QUERY_LEN);
  const sc = blCount(blFasta(BL.subject), BL_MAX_SUBJECT_LEN);
  const program = BL.program === "auto" ? (blAlphabet(qc.records) === "prot" ? "blastp" : "blastn") : BL.program;

  let body = "";
  if (BLX.res) {
    const r = BLX.res;
    const c = r.conditions || {};
    const riskRows = (r.risks || []).map(x => `<tr>
      <td>${blEsc(BL_RISK_LABELS[x.type] || x.type)}</td>
      <td><span class="badge ${x.severity === "high" ? "warn" : "info"}">${blEsc(x.severity)}</span></td>
      <td>${blEsc(x.message)}</td>
    </tr>`).join("");

    body = `
      ${stale ? `<div class="warns" role="status">Girdiler veya parametreler son koşudan sonra değişti; güncel sonuç için yeniden arayın.</div>` : ""}
      <div class="pq-head">
        <div>
          <h3 class="pq-title">${blEsc(r.n_hits)} isabet — ${blEsc(r.n_queries)} sorgu, ${blEsc(r.n_subjects)} hedef</h3>
          <p class="muted pq-sub">${blEsc(r.program)} · görev ${blEsc(r.task)} · E ≤ ${blEvalue(c.evalue)} · en çok ${blEsc(c.max_targets)} hedef · ${blEsc(c.strand === "both" ? "her iki iplik" : c.strand)} · ${blEsc(c.filter_low_complexity ? "düşük karmaşıklık maskeli" : "maskesiz")}</p>
        </div>
        <div class="pq-badges">
          <span class="badge ${r.clean ? "ok" : "warn"}">${r.clean ? "✓ işaret yok" : `${blEsc(r.n_risks)} işaret`}</span>
          <span class="badge ${r.n_verified_hits === r.n_hits ? "ok" : "warn"}">doğrulanan ${blEsc(r.n_verified_hits)}/${blEsc(r.n_hits)}</span>
          <span class="badge info">BLAST+ ${blEsc(r.blast_version || "?")}</span>
          ${(r.queries_without_hit || []).length ? `<span class="badge warn">isabetsiz ${blEsc(r.queries_without_hit.length)} sorgu</span>` : ""}
          ${r.dropped_by_filter ? `<span class="badge info">eşik altı ${blEsc(r.dropped_by_filter)}</span>` : ""}
        </div>
      </div>
      ${verifStrip(BLX.job, BLX.ev, BLX.evErr)}


      ${riskRows ? `<div class="pq-sec">
        <h4>İşaretler (tavsiye niteliğinde)</h4>
        <div class="pr-wl-tblwrap"><table class="lc-tbl">
          <thead><tr><th>Tür</th><th>Düzey</th><th>Açıklama</th></tr></thead>
          <tbody>${riskRows}</tbody>
        </table></div>
      </div>` : `<p class="pq-ok-note">Bu aramada isabetsiz sorgu, düşük kapsama, belirsiz en iyi isabet veya yeniden sayım uyuşmazlığı işareti çıkmadı. Bu, isabetlerin biyolojik olarak doğru olduğunu değil, bilinen tuzaklara takılmadığını gösterir.</p>`}

      <div class="pq-sec">
        <h4>Sorgu özeti</h4>
        ${blQueryTable(r)}
      </div>

      ${(r.hits || []).length ? `<div class="pq-sec">
        <h4>İsabetler (HSP)</h4>
        <p class="muted">Satırdaki numaraya tıklayın: o isabetin hizalaması ve doğrulaması açılır.</p>
        ${blHitTable(r)}
      </div>` : `<p class="pq-ok-note">Eşiklerin üzerinde hiç isabet yok. BLAST sezgisel bir aramadır: tohum bulamadığı benzerliği raporlamaz, bu yüzden boş sonuç benzerliğin yokluğunu kanıtlamaz.</p>`}

      ${blAlignmentView(r)}

      <div class="pq-sec">
        <h4>Çalıştırılan komut</h4>
        <pre class="bl-cmd mono">${blEsc(r.makeblastdb_command || "")}\n${blEsc(r.command || "")}</pre>
        <p class="muted">Kullanım raporlaması: ${blEsc(r.usage_report || "kapalı")} · ağ: ${blEsc(r.network || "yok")}</p>
      </div>

      ${(r.advisories || []).length ? `<div class="pq-sec">
        <h4>Notlar</h4>
        <ul class="pm-lims">${(r.advisories || []).map(x => `<li>${blEsc(x)}</li>`).join("")}</ul>
      </div>` : ""}

      <div class="row cd-actions">
        <button type="button" class="btn ghost sm" id="bl-copy">Özeti kopyala</button>
      </div>

      <div class="row dg-exp">
        <a class="btn ghost sm" href="/api/jobs/${blEsc(encodeURIComponent(BLX.job || ""))}/file/hits.tsv" download>İsabetler (TSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${blEsc(encodeURIComponent(BLX.job || ""))}/file/alignments.txt" download>Hizalamalar (TXT)</a>
        <a class="btn ghost sm" href="/api/jobs/${blEsc(encodeURIComponent(BLX.job || ""))}/file/command.txt" download>Komut (TXT)</a>
        <a class="btn ghost sm" href="/api/jobs/${blEsc(encodeURIComponent(BLX.job || ""))}/export/json" download>Sonuç (JSON)</a>
        <a class="btn ghost sm" href="/api/jobs/${blEsc(encodeURIComponent(BLX.job || ""))}/report" target="_blank" rel="noopener">Koşu raporu</a>
        <span class="muted mono">iş ${blEsc(BLX.job)}</span>
      </div>`;
  } else if (!installed && BLX.status !== null) {
    body = `<div class="warns err" role="alert">
      <b>NCBI BLAST+ bu makinede bulunamadı.</b>
      <p>${blEsc(st.hint || "BLAST+ kamu malıdır ama LocalBench ile dağıtılmaz.")}</p>
      ${(st.searched || []).length ? `<p class="muted mono">Aranan yerler: ${blEsc((st.searched || []).join(" · "))}</p>` : ""}
    </div>`;
  } else {
    body = `<p class="muted">Sorgu ve hedef dizileri FASTA olarak yapıştırın. Motor, hedef dizilerden <b>yalnız bu koşu için</b> geçici bir BLAST veri tabanı kurar (makeblastdb), aramayı yerelde çalıştırır ve raporlanan her isabeti girdi kalıntılarına karşı yeniden sayarak doğrular. Ağ modu kapalıdır, geçici veri tabanı koşudan sonra silinir.</p>`;
  }

  const invOpts = (BLX.invList || []).map(it =>
    `<option value="${blEsc(it.id)}">${blEsc(it.name)} (${blEsc(it.length)})</option>`
  ).join("");

  el.innerHTML = `<div class="nt">
    <h2 class="nt-task">Yerel BLAST araması (kendi dizilerinizden kurulan veri tabanı)</h2>
    <p class="nt-lead"><b>Sorgu dizilerinizi, yine kendi verdiğiniz hedef dizilerden kurulan yerel bir BLAST veri tabanında arar; her isabeti kimlik, kapsama, E-değeri, iplik ve koordinatlarıyla verir.</b>
      Arama tümüyle bu makinede çalışır: ağ modları reddedilir, kullanım raporlaması kapatılır ve raporlanan her isabet girdi kalıntılarına karşı yeniden sayılarak doğrulanır. NCBI'ye hiçbir dizi gönderilmez.</p>
    ${installed ? `<p class="muted">Kurulu: <b>NCBI BLAST+ ${blEsc(st.version || "?")}</b> (${blEsc((st.programs || []).join(", "))}) · ${blEsc(st.usage_report || "")}</p>`
      : (BLX.status === null ? `<p class="muted">BLAST+ kurulumu denetleniyor…</p>`
        : `<p class="muted bl-bad">BLAST+ kurulu değil: arama çalıştırılamaz.</p>`)}
    <div class="nt-cols">
      <section class="rcard nt-form" aria-label="BLAST girdileri">
        <div class="cd-srcbar">
          <button type="button" class="btn ghost sm" id="bl-ex-nt" ${BLX.busy ? "disabled" : ""}>Nükleotid örneği</button>
          <button type="button" class="btn ghost sm" id="bl-ex-prot" ${BLX.busy ? "disabled" : ""}>Protein örneği</button>
          <button type="button" class="btn ghost sm" id="bl-clear" ${BLX.busy ? "disabled" : ""}>Temizle</button>
        </div>

        <label class="dg-f">Sorgu dizileri (FASTA; en çok ${BL_MAX_QUERIES} kayıt)
          <textarea id="bl-query" class="in mono cl-in${errField("query")}" rows="6" spellcheck="false"
            autocomplete="off" placeholder=">sorgu_1&#10;ATGGCTAGCAAAGGCGAAGAACTG">${blEsc(BL.query)}</textarea></label>
        <p class="muted ms-cnt">${qc.n} sorgu${qc.n ? ` · ${qc.residues.toLocaleString("tr-TR")} kalıntı · en kısa ${qc.shortest}` : ""}${qc.n && qc.shortest < BL_SHORT_QUERY ? ` · <b>kısa sorgu var</b>: 'blastn-short' görevi gerekebilir` : ""}</p>
        <div class="cd-srcbar">
          <button type="button" class="btn ghost xs" id="bl-wb-q" ${!wbReady || BLX.busy ? "disabled" : ""}>Tezgâhtan sorguya ekle</button>
          ${invOpts ? `<select class="in cd-invsel" id="bl-inv-q" aria-label="Envanterden sorguya ekle" ${BLX.busy ? "disabled" : ""}><option value="">Envanterden sorguya ekle…</option>${invOpts}</select>` : ""}
        </div>

        <label class="dg-f">Hedef (veri tabanı) dizileri (FASTA; en çok ${BL_MAX_SUBJECTS} kayıt)
          <textarea id="bl-subject" class="in mono cl-in${errField("subject")}" rows="6" spellcheck="false"
            autocomplete="off" placeholder=">hedef_1&#10;ATGGCTAGCAAAGGCGAAGAACTGTTTACC">${blEsc(BL.subject)}</textarea></label>
        <p class="muted ms-cnt">${sc.n} hedef${sc.n ? ` · ${sc.residues.toLocaleString("tr-TR")} kalıntı` : ""}</p>
        <div class="cd-srcbar">
          <button type="button" class="btn ghost xs" id="bl-wb-s" ${!wbReady || BLX.busy ? "disabled" : ""}>Tezgâhtan hedefe ekle</button>
          ${invOpts ? `<select class="in cd-invsel" id="bl-inv-s" aria-label="Envanterden hedefe ekle" ${BLX.busy ? "disabled" : ""}><option value="">Envanterden hedefe ekle…</option>${invOpts}</select>` : ""}
        </div>

        <div class="cd-grid">
          <label class="dg-f">Program
            <select id="bl-program" class="in${errField("program")}">
              <option value="auto" ${BL.program === "auto" ? "selected" : ""}>Otomatik (alfabeden)</option>
              <option value="blastn" ${BL.program === "blastn" ? "selected" : ""}>blastn (nükleotid)</option>
              <option value="blastp" ${BL.program === "blastp" ? "selected" : ""}>blastp (protein)</option>
            </select>
          </label>
          <label class="dg-f">E-değeri eşiği
            <input id="bl-evalue" type="number" min="1e-200" max="1e6" step="any" class="in mono${errField("evalue")}" value="${blEsc(BL.evalue)}">
          </label>
        </div>

        ${program === "blastn" ? `<div class="cd-grid">
          <label class="dg-f">blastn görevi
            <select id="bl-task" class="in${errField("task")}">
              <option value="auto" ${BL.task === "auto" ? "selected" : ""}>Otomatik (kısa sorguda blastn-short)</option>
              <option value="megablast" ${BL.task === "megablast" ? "selected" : ""}>megablast (neredeyse aynı diziler)</option>
              <option value="dc-megablast" ${BL.task === "dc-megablast" ? "selected" : ""}>dc-megablast (türler arası)</option>
              <option value="blastn" ${BL.task === "blastn" ? "selected" : ""}>blastn (genel)</option>
              <option value="blastn-short" ${BL.task === "blastn-short" ? "selected" : ""}>blastn-short (primer boyu)</option>
            </select>
          </label>
          <label class="dg-f">İplik
            <select id="bl-strand" class="in${errField("strand")}">
              <option value="both" ${BL.strand === "both" ? "selected" : ""}>Her iki iplik</option>
              <option value="plus" ${BL.strand === "plus" ? "selected" : ""}>Yalnız artı</option>
              <option value="minus" ${BL.strand === "minus" ? "selected" : ""}>Yalnız eksi</option>
            </select>
          </label>
        </div>` : ""}

        <details class="pq-adv-box">
          <summary>Eşikler ve ileri ayarlar</summary>
          <div class="cd-grid">
            <label class="dg-f">En çok hedef (sorgu başına)
              <input id="bl-max" type="number" min="1" max="500" step="1" class="in mono${errField("max_targets")}" value="${blEsc(BL.max_targets)}">
            </label>
            <label class="dg-f">Kelime boyutu (0 = varsayılan)
              <input id="bl-word" type="number" min="0" max="64" step="1" class="in mono${errField("word_size")}" value="${blEsc(BL.word_size)}">
            </label>
          </div>
          <div class="cd-grid">
            <label class="dg-f">En az kimlik (%)
              <input id="bl-ident" type="number" min="0" max="100" step="0.5" class="in mono${errField("min_identity")}" value="${blEsc(BL.min_identity)}">
            </label>
            <label class="dg-f">En az sorgu kapsaması (%)
              <input id="bl-cov" type="number" min="0" max="100" step="0.5" class="in mono${errField("min_coverage")}" value="${blEsc(BL.min_coverage)}">
            </label>
          </div>
          <label class="ms-marks"><input type="checkbox" id="bl-dust" ${BL.filter_low_complexity ? "checked" : ""}> Düşük karmaşıklıklı bölgeleri maskele (dust/seg)</label>
          <label class="dg-f">Hizalama blok genişliği (sütun)
            <input id="bl-block" type="number" min="20" max="200" step="10" class="in mono" value="${blEsc(BL.block)}">
          </label>
          <p class="muted">Kimlik ve kapsama eşikleri BLAST'ın bulduğu isabetleri <b>sonradan</b> süzer; aramanın kendisini değiştirmez. Süzülen isabet sayısı sonuçta ayrıca gösterilir.</p>
        </details>

        <div class="dg-form pr-bar">
          <button type="button" class="btn primary" id="bl-run" ${BLX.busy || !blReady() ? "disabled" : ""}>${BLX.busy ? "Aranıyor…" : "BLAST çalıştır"}</button>
        </div>
        ${BLX.err ? `<div class="warns err" role="alert">${blEsc(BLX.err.message)}</div>` : ""}
        <p class="muted lc-caveat">Gizlilik: Yalnızca arama tercihleri <code>localStorage</code>'da tutulur; diziler tarayıcı kalıcı belleğine yazılmaz. Veri tabanı iş klasöründe kurulur ve koşudan sonra silinir; hiçbir dizi bu makineden çıkmaz.</p>
      </section>

      <section class="nt-out" aria-live="polite">
        <div class="rcard">${body}</div>
        <details class="dg-lim"><summary>Sınırlar ve bilimsel kaynaklar</summary>
          <ul class="pm-lims">${BL_LIMITS.map(x => `<li>${x}</li>`).join("")}</ul>
          <h4 class="cd-refh">Kaynaklar</h4>
          <ul class="pm-lims">${BL_REFS.map(x => `<li>${blEsc(x)}</li>`).join("")}</ul>
        </details>
      </section>
    </div>
  </div>`;

  const on = (id, ev, fn) => { const node = $(id); if (node) node[ev] = fn; };
  const numIn = (id, key) => on(id, "oninput", e => {
    BL[key] = e.target.value === "" ? "" : Number(e.target.value);
    blSave();
    blSyncRunBtn();
  });
  on("#bl-query", "oninput", e => { BL.query = e.target.value; blSyncRunBtn(); });
  on("#bl-subject", "oninput", e => { BL.subject = e.target.value; blSyncRunBtn(); });
  on("#bl-program", "onchange", e => { BL.program = e.target.value; blSave(); renderBlast(); });
  on("#bl-task", "onchange", e => { BL.task = e.target.value; blSave(); blSyncRunBtn(); });
  on("#bl-strand", "onchange", e => { BL.strand = e.target.value; blSave(); blSyncRunBtn(); });
  numIn("#bl-evalue", "evalue");
  numIn("#bl-max", "max_targets");
  numIn("#bl-word", "word_size");
  numIn("#bl-ident", "min_identity");
  numIn("#bl-cov", "min_coverage");
  on("#bl-dust", "onchange", e => { BL.filter_low_complexity = !!e.target.checked; blSave(); blSyncRunBtn(); });
  on("#bl-block", "oninput", e => { BL.block = Number(e.target.value); blSave(); renderBlast(); });
  on("#bl-run", "onclick", () => blRun());
  on("#bl-ex-nt", "onclick", () => blLoadExample("nucleotide"));
  on("#bl-ex-prot", "onclick", () => blLoadExample("protein"));
  on("#bl-wb-q", "onclick", () => blPullWorkbench("query"));
  on("#bl-wb-s", "onclick", () => blPullWorkbench("subject"));
  on("#bl-inv-q", "onchange", e => { if (e.target.value) blPullInventory(e.target.value, "query"); });
  on("#bl-inv-s", "onchange", e => { if (e.target.value) blPullInventory(e.target.value, "subject"); });
  on("#bl-hit-seq", "onclick", () => blOpenHitSequence(BLX.open));
  on("#bl-clear", "onclick", () => {
    BL.query = "";
    BL.subject = "";
    BLX.runSeq += 1;
    BLX.res = null; BLX.ev = null; BLX.evErr = null;
    BLX.job = null;
    BLX.key = "";
    BLX.err = null;
    BLX.open = null;
    renderBlast();
  });
  for (const btn of $$(".bl-hit")) btn.onclick = () => blOpenHit(btn.getAttribute("data-hit"));
  on("#bl-copy", "onclick", () => {
    if (!BLX.res) return;
    const text = blSummary(BLX.res);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => toast("Özet panoya kopyalandı.")).catch(() => toast("Pano erişimi reddedildi."));
    } else {
      toast("Kopyalamak için isabet dosyasını indirin.");
    }
  });
}

function blastCommands() {
  const d = typeof doc === "function" ? doc() : null;
  const bare = d ? String(d.seq || "").replace(/-/g, "") : "";
  const wbReady = !!bare.length;
  const haveRes = !!BLX.res;
  return [
    { l: "Yerel BLAST araması (kendi dizilerinizden veri tabanı)", run: () => nav("blast") },
    { l: "BLAST — tezgâhtaki diziyi sorgu olarak ekle", off: wbReady ? null : "tezgâhta uygun belge yok",
      run: () => { blPullWorkbench("query"); nav("blast"); } },
    { l: "BLAST — tezgâhtaki diziyi hedef (veri tabanı) olarak ekle", off: wbReady ? null : "tezgâhta uygun belge yok",
      run: () => { blPullWorkbench("subject"); nav("blast"); } },
    { l: "BLAST — sentetik nükleotid örneğini yükle", run: () => { nav("blast"); blLoadExample("nucleotide"); } },
    { l: "BLAST — sentetik protein örneğini yükle", run: () => { nav("blast"); blLoadExample("protein"); } },
    { l: "BLAST — özeti panoya kopyala", off: haveRes ? null : "hazır sonuç yok",
      run: () => { nav("blast"); const b = $("#bl-copy"); if (b) b.click(); } },
  ];
}
