/* LocalBench — sequence map view (plasmid / linear map of the active document).

   Who computes what:
     - LocalBench computes every annotation that reaches the screen. The viewer is handed enzymes: [] and
       translations: [], so SeqViz never computes cut sites or reading frames of its own; those come from the
       engine (restriction digest, ORF finder) with a job record behind them.
     - Features come from the document itself (GenBank / SnapGene import, engine/localbench/formats.py). A feature
       whose location cannot be drawn honestly - a join of several segments, a fuzzy end - is NOT drawn as a
       block: it is listed under the map with its raw location and the reason.
     - No sequence leaves this computer: the map is drawn by the locally vendored bundle, through
       labkit.js drawSeqMap / drawSeqEditor (which strip `accession` and force disableExternalFonts).

   Index conventions, read from the vendored bundles rather than from memory:
     - SeqViz annotation (vendor/seqviz 3.10.26): `start` is 0-based inclusive, `end` is the 1-based end
       (its own GenBank reader does start = n - 1, end = m). start > end means the annotation crosses the
       origin of a circular sequence.
     - Open Vector Editor range (vendor/ove 18.3.6): 0-based and inclusive at both ends (its range length is
       end - start + 1), so the OVE end is one less than the SeqViz end.

   digest.js, when it is loaded, adds the "Kesim ve sanal jel" panel under the map and hands the engine's cut
   sites back as extra annotations (dgMapAnnotations). orf.js adds the ORF panel and the DNA -> protein
   bridge; primer.js adds the primer Tm panel. Without those modules the map view works exactly as before.

   Uses app.js helpers ($, $$, esc, S, doc, save, render, toast, download, addDoc, T) and labkit.js
   (drawSeqMap, drawSeqEditor). All logic sits in pure helpers (pmParseLoc, pmSpan, pmLabel, pmAnnotations,
   pmSeqVizProps, pmOveData, pmStats, pmDemo) which are tested in node: tests/test_plasmid_map.py. */

const PM_KEY = "localbench-map-v1";
const PM = Object.assign({ shape: "circular" },
  (() => { try { return JSON.parse(localStorage.getItem(PM_KEY)) || {}; } catch (e) { return {}; } })());
// not persisted
const PMX = { err: null, drawn: "", busy: false, viewer: null, editor: null };

const PM_SHAPES = { circular: "Dairesel", linear: "Doğrusal", editor: "Dizi düzenleyici" };
const PM_LIMITS = [
  "Harita yalnızca belgedeki özellikleri çizer. Kesim yerleri, ORF'ler ve çeviriler buraya motorun hesapladığı " +
    "iş kaydıyla gelir; görüntüleyicinin kendi hesabı kapalıdır (enzymes: [], translations: []).",
  "Birleşik konumlu (join/order) ve belirsiz uçlu (< veya >) özellikler blok olarak çizilmez; haritanın altında " +
    "ham konumlarıyla listelenir. Yalnızca dairesel bir dizide başlangıcı aşan iki parçalı join çizilir.",
  "FASTA'da özellik alanı yoktur: FASTA'dan açılan bir belgenin haritasında yalnız dizi ve uzunluk görünür.",
  "Özellik adı sırasıyla /label, /gene, /product, /locus_tag, /standard_name, /note niteliğinden alınır; " +
    "hiçbiri yoksa özellik anahtarı (CDS, promoter…) yazılır. Renkler yalnız görseldir, veriden gelmez.",
  "GC oranı yalnız A/C/G/T(U) harfleri üzerinden hesaplanır; belirsiz harfler (N, R, Y…) paydaya katılmaz ve " +
    "sayısı ayrıca yazılır.",
  "Dizi düzenleyici (Open Vector Editor) yalnız görüntüleme için açılır: buradaki düzenlemeler belgeye geri " +
    "yazılmaz.",
];
/* Feature colours are presentation only; nothing in the data decides them. */
const PM_COLORS = {
  CDS: "#8B9AC4", gene: "#75A99F", mRNA: "#8B9AC4", promoter: "#D9A441", regulatory: "#D9A441",
  terminator: "#C4756B", LTR: "#C4756B", rep_origin: "#7FA8D9", oriT: "#7FA8D9", primer_bind: "#B07FBF",
  protein_bind: "#B07FBF", sig_peptide: "#B07FBF", RBS: "#9FBF7F", tRNA: "#9FBF7F", rRNA: "#9FBF7F",
  ncRNA: "#9FBF7F", misc_feature: "#A9A9B8", misc_RNA: "#A9A9B8", repeat_region: "#A9A9B8",
  "5'UTR": "#CFCFD6", "3'UTR": "#CFCFD6", intron: "#CFCFD6", exon: "#8B9AC4", STS: "#CFCFD6",
};
const PM_LABEL_KEYS = ["label", "gene", "product", "locus_tag", "standard_name", "note"];

function pmSave() { try { localStorage.setItem(PM_KEY, JSON.stringify({ shape: PM.shape })); } catch (e) { /* full */ } }
function pmColor(key) { return PM_COLORS[key] || "#A9A9B8"; }

/* ---------------------------------------------------------------- locations (pure) */
/* Same rules as engine/localbench/formats.py::_parse_location, so a location parsed here and one parsed by the
   server describe the same span. Whitespace is not removed, exactly as on the server side. */
function pmParseLoc(raw) {
  const loc = String(raw == null ? "" : raw);
  const strand = loc.startsWith("complement(") ? -1 : loc.includes("complement(") ? 0 : 1;
  const nums = (loc.match(/\d+/g) || []).map(Number);
  const out = { raw: loc, strand };
  if (nums.length) { out.start = Math.min.apply(null, nums); out.end = Math.max.apply(null, nums); }
  out.simple = /^(?:complement\()?\d+\.\.\d+\)?$|^\d+$/.test(loc);
  return out;
}
/* GenBank location -> SeqViz annotation span, or a reason why it is not drawable. */
function pmSpan(loc, len, circular) {
  const raw = String((loc && loc.raw) || "");
  const strand = loc && typeof loc.strand === "number" ? loc.strand : pmParseLoc(raw).strand;
  const direction = strand === -1 ? -1 : strand === 0 ? 0 : 1;
  const inside = (a, b) => a >= 1 && b >= a && b <= len;
  let m = /^(?:complement\()?(\d+)\.\.(\d+)\)?$/.exec(raw);
  if (m) {
    const a = +m[1], b = +m[2];
    return inside(a, b) ? { ok: true, start: a - 1, end: b, direction, wrapped: false }
                        : { ok: false, reason: "dizi sınırları dışında" };
  }
  m = /^(?:complement\()?(\d+)\)?$/.exec(raw);
  if (m) {
    const a = +m[1];
    return inside(a, a) ? { ok: true, start: a - 1, end: a, direction, wrapped: false }
                        : { ok: false, reason: "dizi sınırları dışında" };
  }
  m = /^(?:complement\()?(?:join|order)\((\d+)\.\.(\d+),(\d+)\.\.(\d+)\)\)?$/.exec(raw);
  if (m) {
    const a = +m[1], b = +m[2], c = +m[3], d = +m[4];
    if (b === len && c === 1 && d < a && inside(a, b) && inside(c, d)) {      // crosses the origin
      return circular ? { ok: true, start: a - 1, end: d, direction, wrapped: true }
                      : { ok: false, reason: "doğrusal dizide başlangıcı aşan konum" };
    }
    return { ok: false, reason: "birleşik konum (join/order)" };
  }
  if (/[<>]/.test(raw)) return { ok: false, reason: "belirsiz uç (< veya >)" };
  if (/join|order/.test(raw)) return { ok: false, reason: "birleşik konum (join/order)" };
  return { ok: false, reason: raw ? "çözümlenemeyen konum" : "konum yok" };
}
function pmLabel(f) {
  const q = (f && f.qualifiers) || [];
  for (const key of PM_LABEL_KEYS) {
    for (const pair of q) {
      if (pair && pair[0] === key && pair[1]) return String(pair[1]).split(/[\r\n]/)[0].slice(0, 48);
    }
  }
  return (f && f.key) || "özellik";
}

/* ---------------------------------------------------------------- what the viewers are given (pure) */
function pmAnnotations(d) {
  const len = ((d && d.seq) || "").length, annotations = [], skipped = [];
  ((d && d.features) || []).forEach(f => {
    const key = (f && f.key) || "", name = pmLabel(f);
    if (key === "source") return;                   // spans the whole record; drawn, it would hide the rest
    const s = pmSpan(f && f.location, len, !!(d && d.circular));
    if (!s.ok) { skipped.push({ name, key, raw: String(((f && f.location) || {}).raw || ""), reason: s.reason }); return; }
    annotations.push({ name, start: s.start, end: s.end, direction: s.direction, color: pmColor(key), type: key });
  });
  annotations.sort((a, b) => a.start - b.start || a.end - b.end);
  return { annotations, skipped };
}
/* `extra` carries annotations the engine computed (restriction cut sites from digest.js). They are appended
   as ordinary annotations; the viewer's own site search stays off either way (enzymes: []). */
function pmSeqVizProps(d, shape, extra) {
  const linear = shape === "linear";
  return {
    name: (d && d.name) || "dizi",
    seq: (d && d.seq) || "",
    seqType: d && d.type === "protein" ? "aa" : "dna",
    annotations: pmAnnotations(d).annotations.concat(Array.isArray(extra) ? extra : []),
    enzymes: [],                   // cut sites come from the engine, never from the viewer
    translations: [],              // reading frames come from the engine, never from the viewer
    viewer: linear ? "linear" : "circular",
    showComplement: linear,
    showIndex: true,
    rotateOnScroll: false,
    disableExternalFonts: true,    // labkit.js forces this too; kept here so the props alone are safe
    style: { height: "100%", width: "100%" },
  };
}
function pmOveData(d) {
  const len = ((d && d.seq) || "").length, features = [];
  ((d && d.features) || []).forEach((f, i) => {
    const key = (f && f.key) || "";
    if (key === "source") return;
    const s = pmSpan(f && f.location, len, !!(d && d.circular));
    if (!s.ok) return;
    features.push({ id: "lb-f" + i, name: pmLabel(f), type: key, color: pmColor(key),
      start: s.start, end: s.end - 1,                       // OVE ends are inclusive
      forward: s.direction !== -1, strand: s.direction === -1 ? -1 : 1 });
  });
  return { name: (d && d.name) || "dizi", circular: !!(d && d.circular), sequence: (d && d.seq) || "", features };
}
function pmStats(d) {
  const seq = (((d && d.seq) || "")).toUpperCase(), c = T.composition(seq);
  const gc = (c.G || 0) + (c.C || 0), at = (c.A || 0) + (c.T || 0) + (c.U || 0);
  const a = pmAnnotations(d);
  return { length: seq.length, circular: !!(d && d.circular), gc, acgt: gc + at,
    gcPct: gc + at ? Math.round(1000 * gc / (gc + at)) / 10 : null, ambiguous: seq.length - gc - at,
    drawn: a.annotations.length, skipped: a.skipped.length,
    keys: a.annotations.reduce((m, x) => (m[x.type] = (m[x.type] || 0) + 1, m), {}) };
}

/* ---------------------------------------------------------------- synthetic example (pure) */
/* LocalBench generates both the sequence and the coordinates here. The names are plain labels on coordinates,
   not biological claims: this is a drawing example, not a real plasmid. */
function pmDemo() {
  let x = 20261222, seq = "";
  const bases = "ACGT";
  while (seq.length < 3000) { x = (x * 48271) % 2147483647; seq += bases[x % 4]; }
  const feat = (key, raw, label) => ({ key, location: pmParseLoc(raw), qualifiers: [["label", label]] });
  return {
    name: "sentetik-ornek-plazmit",
    desc: "Sentetik çizim örneği: dizi ve koordinatlar LocalBench tarafından üretildi, biyolojik anlamı yoktur.",
    seq, type: "dna", circular: true,
    features: [
      feat("source", "1..3000", "sentetik kayıt"),
      feat("promoter", "101..160", "örnek promotör"),
      feat("CDS", "201..1100", "örnek CDS (900 bp)"),
      feat("misc_feature", "complement(1200..1260)", "ters iplikte örnek bölge"),
      feat("rep_origin", "1500..2100", "örnek başlangıç noktası"),
      feat("primer_bind", "complement(2200..2222)", "örnek primer bağlanma yeri"),
      feat("terminator", "join(2950..3000,1..40)", "başlangıcı aşan örnek bölge"),
      feat("CDS", "join(400..500,600..700)", "iki parçalı örnek (çizilmez)"),
      feat("misc_feature", "<1..60", "belirsiz uçlu örnek (çizilmez)"),
    ],
  };
}
function pmOpenDemo() {
  const x = pmDemo();
  const id = addDoc({ name: x.name, desc: x.desc, seq: x.seq, type: "dna", source: "sentetik örnek: harita", demo: true });
  Object.assign(S.docs[id], { circular: x.circular, features: x.features, annotations: {} });
  S.active = id; PMX.drawn = ""; save(); render();
}

/* ---------------------------------------------------------------- view */
function renderPlasmid() {
  const el = $("#plasmid"); if (!el) return;
  const d = doc();
  if (!d) {
    el.innerHTML = `<div class="pm"><div class="pm-head"><h2 class="pm-title">Harita</h2>
      <p class="pm-lead">${esc(PM_LEAD)}</p></div>
      <div class="empty" role="status">Haritası çizilecek bir belge yok. Bir GenBank/SnapGene dosyası açın
        (özellikler oradan gelir) ya da sentetik örnekle başlayın.
        <button class="btn sm" id="pm-demo">Sentetik örnek aç</button></div></div>`;
    $("#pm-demo").onclick = pmOpenDemo;
    return;
  }
  const st = pmStats(d), ann = pmAnnotations(d);
  const editor = PM.shape === "editor";
  el.innerHTML = `<div class="pm">
    <div class="pm-head">
      <h2 class="pm-title">${esc(d.name)}</h2>
      <p class="pm-lead">${esc(PM_LEAD)}</p>
      <p class="muted pm-meta">${esc(st.length)} ${d.type === "protein" ? "aa" : "bp"} ·
        ${st.circular ? "dairesel" : "doğrusal"} ·
        ${st.gcPct === null ? "GC hesaplanamadı" : `GC %${esc(st.gcPct)}`}
        ${st.ambiguous ? ` · ${esc(st.ambiguous)} belirsiz harf GC paydasına katılmadı` : ""} ·
        ${esc(st.drawn)} özellik çizildi${st.skipped ? `, ${esc(st.skipped)} tanesi çizilemedi` : ""}</p>
      <div class="seg" role="group" aria-label="Harita biçimi">${Object.entries(PM_SHAPES).map(([k, t]) =>
        `<button data-pmshape="${k}" aria-pressed="${PM.shape === k}">${esc(t)}</button>`).join("")}</div>
      ${editor ? "" : `<button class="btn ghost sm" id="pm-svg">SVG indir</button>`}
    </div>
    ${d.type === "protein" ? `<div class="warns" role="status">Bu belge protein dizisi: plazmit haritası yalnız
      DNA/RNA için çizilir.</div>` : `
    <div class="pm-wrap">
      <div class="pm-canvas" id="pm-canvas" role="img" aria-label="${esc(d.name)} dizi haritası">
        <div class="muted" style="padding:20px">Görüntüleyici yükleniyor…</div></div>
      <aside class="pm-side">
        <h3>Çizilen özellikler (${esc(ann.annotations.length)})</h3>
        ${ann.annotations.length ? `<ul class="pm-legend">${ann.annotations.map(a =>
          `<li><i style="background:${esc(a.color)}"></i><b>${esc(a.name)}</b>
            <span class="muted mono">${esc(a.start + 1)}–${esc(a.end)}${a.start >= a.end ? " (başlangıcı aşar)" : ""}
            ${a.direction === -1 ? "ters" : a.direction === 0 ? "karışık" : "düz"} iplik</span>
            <span class="chip plain">${esc(a.type || "–")}</span></li>`).join("")}</ul>`
          : `<p class="muted">Bu belgede çizilebilir özellik yok.</p>`}
      </aside>
    </div>`}
    ${ann.skipped.length ? `<section class="rcard pm-skip" aria-label="Çizilemeyen özellikler">
      <h3>Çizilemeyen özellikler (${esc(ann.skipped.length)})</h3>
      <p class="muted">Bu konumlar tek bir blok olarak doğru çizilemez; olduğu gibi listelenir.</p>
      <table class="pv-tab pm-tbl"><thead><tr><th>Ad</th><th>Anahtar</th><th>Ham konum</th><th>Neden</th></tr></thead><tbody>
        ${ann.skipped.map(s => `<tr><td>${esc(s.name)}</td><td class="mono">${esc(s.key)}</td>
          <td class="mono">${esc(s.raw)}</td><td class="muted">${esc(s.reason)}</td></tr>`).join("")}
      </tbody></table></section>` : ""}
    <div id="pm-digest"></div>
    <div id="pm-orf"></div>
    <div id="pm-primer"></div>
    <section class="rcard pm-lim" aria-label="Sınırlar"><h3>Sınırlar</h3>
      <ul class="pm-lims">${PM_LIMITS.map(x => `<li>${esc(x)}</li>`).join("")}</ul></section>
  </div>`;
  $$("[data-pmshape]").forEach(b => b.onclick = () => {
    if (PM.shape === b.dataset.pmshape) return;
    PM.shape = b.dataset.pmshape; PMX.err = null; PMX.drawn = ""; pmSave(); renderPlasmid();
  });
  $("#pm-svg") && ($("#pm-svg").onclick = pmExportSvg);
  if (typeof renderDigest === "function") renderDigest(d);      // digest.js, optional module
  if (typeof renderOrf === "function") renderOrf(d);            // orf.js, optional module
  if (typeof renderPrimer === "function") renderPrimer(d);      // primer.js, optional module
  if (d.type !== "protein") pmDraw(d);
}
const PM_LEAD = "Belgedeki özellikler yerel görüntüleyicide çizilir. Bilimi motor hesaplar: kesim yerleri ve " +
  "okuma çerçeveleri buraya yalnızca bir iş kaydıyla gelir.";

async function pmDraw(d) {
  const el = $("#pm-canvas"); if (!el) return;
  // cut sites, when a digest job has run, come from digest.js; they are part of the redraw key
  const extra = typeof dgMapAnnotations === "function" ? dgMapAnnotations(d) : [];
  const key = [d.id, d.ver, PM.shape, typeof dgMapKey === "function" ? dgMapKey(d) : "-"].join("|");
  if (PMX.drawn === key || PMX.busy) return;
  PMX.busy = true;
  try {
    el.innerHTML = "";
    if (PM.shape === "editor") PMX.editor = await drawSeqEditor(el, pmOveData(d));
    else PMX.viewer = await drawSeqMap(el, pmSeqVizProps(d, PM.shape, extra));
    PMX.drawn = key; PMX.err = null;
  } catch (e) {
    PMX.err = e && e.message ? e.message : String(e);
    el.innerHTML = `<div class="warns err" role="status">${esc(PMX.err)}</div>`;
  } finally { PMX.busy = false; }
}
function pmExportSvg() {
  const svg = $("#pm-canvas svg");
  if (!svg) return toast("Çizim henüz hazır değil.");
  const copy = svg.cloneNode(true);
  copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  const d = doc();
  download((d ? d.name : "harita") + "-" + PM.shape + ".svg",
    '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(copy), "image/svg+xml");
}
