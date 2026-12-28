/* LocalBench — restriction digest + virtual gel panel (lives inside the map view).

   Who computes what:
     - Every cut position, fragment and band comes from the engine (native.restriction), through the normal
       job API, so each picture on screen has a job record and an evidence record behind it. Nothing here
       searches for a site, cuts a sequence or guesses a migration distance; this module only draws what the
       job returned and converts its coordinates for the viewer.
     - The cut sites drawn on the plasmid map are the engine's hits, handed to SeqViz as ordinary
       annotations. The viewer still gets enzymes: [], so its own site search stays off.

   Coordinate conventions, taken from engine/localbench/native/restriction.py:
     - hit.start / hit.end are 1-based inclusive over the recognition site; on a circular molecule
       hit.end may run past the sequence length (the site crosses the origin).
     - hit.cut_top is 0-based "between bases"; result.cuts reports it 1-based, i.e. the cut lies before
       base result.cuts[i]. A SeqViz annotation needs a 0-based start and a 1-based end, so the site maps to
       start = hit.start - 1 and end = ((hit.end - 1) % length) + 1.

   The gel is the engine's log-linear Rf model, not a calibrated agarose simulation; this module turns an Rf
   into a y coordinate and nothing else.

   Pure helpers (dgParseEnzymes, dgCutAnnotations, dgEnzymeColor, dgGelGeometry, dgGelSvg, dgFragmentRows,
   dgSummary) are tested in node: tests/test_digest_panel.py. */

const DG_KEY = "localbench-digest-v1";
const DG = Object.assign({ enzymes: "EcoRI,HindIII,BamHI", ladder: "1kb", minVisible: 20, open: true, map: true },
  (() => { try { return JSON.parse(localStorage.getItem(DG_KEY)) || {}; } catch (e) { return {}; } })());
// not persisted
const DGX = { busy: false, err: null, res: null, job: null, key: "", enzymes: null, fetching: false };

const DG_MAX_ENZYMES = 20;                    // mirrors restriction.MAX_ENZYMES (pinned by the test suite)
const DG_LADDERS = { "1kb": "1 kb işaretçi", "100bp": "100 bp işaretçi", none: "işaretçi yok" };
/* Lane geometry in SVG user units. Rf 0 sits at the well, Rf 1 at the bottom of the run. */
const DG_GEL = { width: 0, height: 430, top: 38, bottom: 28, laneW: 132, gap: 26, pad: 12, wellH: 8 };
const DG_PALETTE = ["#D9534F", "#4F8FD9", "#5FA85F", "#C27BD9", "#D99B3F", "#3FB8B0", "#B0893F", "#9B6BD9"];

function dgSave() {
  try {
    localStorage.setItem(DG_KEY, JSON.stringify({ enzymes: DG.enzymes, ladder: DG.ladder,
      minVisible: DG.minVisible, open: DG.open, map: DG.map }));
  } catch (e) { /* storage full: the panel still works, it just forgets */ }
}
function dgEsc(s) {
  return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/* ---------------------------------------------------------------- enzyme list (pure) */
/* Splits the text field the same way the engine does (comma / space / semicolon), keeps the catalogue's
   spelling and reports what the engine would reject, so the user is told before the job is sent. When no
   catalogue has been loaded yet every name is passed through and the server stays the judge. */
function dgParseEnzymes(raw, known) {
  const items = String(raw == null ? "" : raw).split(/[,\s;]+/).filter(Boolean);
  const map = new Map((known || []).map(n => [String(n).toLowerCase(), String(n)]));
  const names = [], unknown = [], seen = new Set();
  for (const it of items) {
    const key = map.size ? map.get(it.toLowerCase()) : it;
    if (!key) { if (!unknown.includes(it)) unknown.push(it); continue; }
    if (!seen.has(key)) { seen.add(key); names.push(key); }
  }
  return { names, unknown, tooMany: names.length > DG_MAX_ENZYMES };
}

/* ---------------------------------------------------------------- engine result -> viewer (pure) */
function dgEnzymeColor(res, name) {
  const list = ((res && res.per_enzyme) || []).map(e => e.enzyme);
  const i = list.indexOf(name);
  return DG_PALETTE[(i < 0 ? 0 : i) % DG_PALETTE.length];
}
/* Recognition sites of the hits that really cut, as SeqViz annotations. Hits that were found but cannot cut
   (a Type IIS site too close to a linear end) are not drawn: they would claim a cut that does not happen. */
function dgCutAnnotations(res) {
  const len = (res && res.length) || 0;
  if (!len) return [];
  return ((res && res.hits) || []).filter(h => h && h.cuts).map(h => {
    const end = ((h.end - 1) % len) + 1;
    return { name: h.enzyme + " ↓" + ((h.cut_top % len) + 1), start: (h.start - 1) % len, end,
      direction: h.strand === -1 ? -1 : 1, color: dgEnzymeColor(res, h.enzyme), type: "rea_cut" };
  });
}

/* ---------------------------------------------------------------- virtual gel (pure) */
/* A lane is only as wide as the gel: a long record name is shortened for the lane header (the full name stays
   in the panel title and in the exported job record). */
const DG_LANE_CHARS = 16;
function dgLaneName(name) {
  const s = String(name == null ? "" : name).trim() || "örnek";
  return s.length > DG_LANE_CHARS ? s.slice(0, DG_LANE_CHARS - 1) + "…" : s;
}
function dgGelGeometry(res, opt) {
  const g = Object.assign({}, DG_GEL, opt || {});
  const gel = (res && res.gel) || { bands: [], ladder_bands: [] };
  const run = g.height - g.top - g.bottom;
  const y = rf => Math.round((g.top + Math.min(1, Math.max(0, rf)) * run) * 100) / 100;
  const band = (rf, label, intensity, co) => ({ rf, y: y(rf), label: String(label),
    intensity: Math.round(Math.min(1, Math.max(0.08, intensity)) * 1000) / 1000, co: !!co });
  const lanes = [];
  if ((gel.ladder_bands || []).length) {
    lanes.push({ kind: "ladder", name: DG_LADDERS[gel.ladder] || String(gel.ladder || "işaretçi"),
      bands: (gel.ladder_bands || []).map(b => band(b.rf, b.size, 0.5, false)) });
  }
  lanes.push({ kind: "sample", name: dgLaneName((res && res.name) || "örnek"),
    bands: (gel.bands || []).map(b => band(b.rf, b.label, b.intensity, b.co_migrating)) });
  /* Two bands can sit closer than their size labels: the band keeps its Rf, only the text is pushed down so
     the numbers stay readable. labelY is a drawing detail and never a position claim. */
  lanes.forEach((l, i) => {
    l.x = g.pad + i * g.laneW; l.width = g.laneW - g.gap;
    let last = -Infinity;
    l.bands.forEach(b => { b.labelY = Math.round(Math.max(b.y + 9, last + 11) * 100) / 100; last = b.labelY; });
  });
  return { width: g.pad * 2 + lanes.length * g.laneW - g.gap, height: g.height, top: g.top, wellH: g.wellH,
    bottom: g.height - g.bottom, lanes, hidden: (gel.hidden_fragments || []).slice(),
    model: gel.model || "", rangeBp: (gel.range_bp || []).slice() };
}
/* Self-contained SVG string (no page, no CSS): the same markup is drawn in the panel and written to disk. */
function dgGelSvg(res, opt) {
  const geo = dgGelGeometry(res, opt);
  const parts = [`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${geo.width} ${geo.height}" ` +
    `width="${geo.width}" height="${geo.height}" role="img" aria-label="Sanal jel">`,
    `<rect x="0" y="0" width="${geo.width}" height="${geo.height}" fill="#15161c"/>`];
  for (const lane of geo.lanes) {
    parts.push(`<rect x="${lane.x}" y="${geo.top - geo.wellH - 4}" width="${lane.width}" ` +
      `height="${geo.bottom - geo.top + geo.wellH + 4}" fill="#0d0e12" stroke="#2a2c36"/>`);
    parts.push(`<rect x="${lane.x + 4}" y="${geo.top - geo.wellH - 2}" width="${lane.width - 8}" ` +
      `height="${geo.wellH}" fill="#2a2c36"/>`);
    parts.push(`<text x="${lane.x + lane.width / 2}" y="${geo.top - geo.wellH - 10}" fill="#b9bcc8" ` +
      `font-family="monospace" font-size="11" text-anchor="middle">${dgEsc(lane.name)}</text>`);
    for (const b of lane.bands) {
      const fill = lane.kind === "ladder" ? "#7f8596" : "#e8e8ef";
      parts.push(`<rect x="${lane.x + 6}" y="${b.y - 2}" width="${lane.width - 12}" height="4" rx="1" ` +
        `fill="${fill}" fill-opacity="${b.intensity}"/>`);
      parts.push(`<text x="${lane.x + lane.width - 2}" y="${b.labelY}" fill="#9a9db0" font-family="monospace" ` +
        `font-size="10" text-anchor="end">${dgEsc(b.label)}${b.co ? " ●" : ""}</text>`);
    }
  }
  parts.push("</svg>");
  return parts.join("");
}

/* ---------------------------------------------------------------- tables / summary (pure) */
/* An uncut circular molecule has no ends at all - the engine records none and the table says so, rather than
   inventing a blunt end. A linear molecule end that no enzyme made keeps the engine's own wording. */
function dgFragmentRows(res) {
  const end = (e, f) => {
    if (e && e.enzyme) return e.enzyme + " · " + e.end + (e.overhang_seq ? " (" + e.overhang_seq + ")" : "");
    if (e && e.end) return e.end === "molecule end" ? "molekül ucu" : e.end;
    if (!f) return "–";
    // the engine records ends only once something cut; an intact molecule keeps its own ends
    return f.form === "circular" ? "kapalı halka (uç yok)" : "molekül ucu";
  };
  return ((res && res.fragments) || []).map((f, i) =>
    [i + 1, f.start, f.end, f.length, f.form === "circular" ? "dairesel" : "doğrusal", end(f.left_end, f),
      end(f.right_end, f), f.start > f.end ? "başlangıcı aşar" : ""]);
}
function dgSummary(res) {
  if (!res) return "";
  const sizes = (res.fragment_sizes || []).slice();
  const hidden = ((res.gel || {}).hidden_fragments || []).length;
  return `${res.n_cuts} kesim · ${res.n_fragments} parça · ${res.length} bp ` +
    `(${res.circular ? "dairesel" : "doğrusal"}) · en büyük ${sizes.length ? sizes[0] : 0} bp, ` +
    `en küçük ${sizes.length ? sizes[sizes.length - 1] : 0} bp` +
    (hidden ? ` · ${hidden} parça jelde çizilemeyecek kadar kısa` : "");
}

/* ---------------------------------------------------------------- what the map view asks for */
function dgDocKey(d) {
  return [d && d.id, d && d.ver, DG.enzymes, DG.ladder, DG.minVisible, !!(d && d.circular)].join("|");
}
const dgFresh = d => !!(DGX.res && DGX.key === dgDocKey(d));
/* Cut annotations for the map, but only while the result still belongs to what is on screen. */
function dgMapAnnotations(d) {
  return DG.map && dgFresh(d) ? dgCutAnnotations(DGX.res) : [];
}
function dgMapKey(d) {
  return DG.map && dgFresh(d) ? "dg:" + DGX.job : "dg:-";
}

/* ---------------------------------------------------------------- run (engine does the science) */
async function dgLoadEnzymes() {
  if (DGX.enzymes || DGX.fetching) return;
  DGX.fetching = true;
  try { DGX.enzymes = await api("/api/native/enzymes"); }
  catch (e) { DGX.enzymes = { enzymes: [], error: e.message }; }
  finally { DGX.fetching = false; if (S.view === "map") renderPlasmid(); }
}
async function dgRun(d) {
  if (DGX.busy || !d || !d.seq || d.type === "protein") return;
  const known = ((DGX.enzymes || {}).enzymes || []).map(e => e.name);
  const p = dgParseEnzymes(DG.enzymes, known);
  if (!p.names.length) { DGX.err = { message: "En az bir enzim yazın.", field: "enzymes" }; renderPlasmid(); return; }
  if (p.unknown.length) {
    DGX.err = { message: "Katalogda olmayan enzim: " + p.unknown.join(", "), field: "enzymes" };
    renderPlasmid(); return;
  }
  if (p.tooMany) {
    DGX.err = { message: `Bir kesimde en fazla ${DG_MAX_ENZYMES} enzim olabilir (${p.names.length} yazıldı).`,
      field: "enzymes" };
    renderPlasmid(); return;
  }
  DGX.busy = true; DGX.err = null;
  renderPlasmid();
  const body = { tool: "native.restriction", mode: S.mode,
    params: { enzymes: p.names.join(","), circular: !!d.circular, ladder: DG.ladder,
      min_visible: DG.minVisible },
    inputs: { sequence: ">" + (d.name || "dizi") + "\n" + d.seq } };
  try {
    const r = await fetch("/api/jobs", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body) });
    const posted = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(trMsg(posted.error || r.statusText)), { field: posted.field || null });
    let j = posted;
    for (let i = 0; i < 600 && (j.status === "queued" || j.status === "running"); i++) {
      await new Promise(res => setTimeout(res, 200));
      j = await api("/api/jobs/" + posted.id);
    }
    if (j.status !== "done") {
      throw Object.assign(new Error(trMsg((j.error_detail || {}).message || j.error || "iş tamamlanamadı")),
        { field: (j.error_detail || {}).field || null });
    }
    DGX.res = j.results;
    DGX.ev = j.evidence || null;
    DGX.evErr = j.evidence_error || null; DGX.job = j.id; DGX.key = dgDocKey(d); DGX.err = null;
  } catch (e) {
    DGX.res = null; DGX.ev = null; DGX.evErr = null; DGX.job = null; DGX.key = "";
    DGX.err = { message: e.message, field: e.field || null };
  } finally {
    DGX.busy = false; PMX.drawn = "";
    if (S.view === "map") renderPlasmid();
  }
}
function dgExportSvg(d) {
  if (!dgFresh(d)) return toast("Önce kesimi çalıştırın.");
  download(((d && d.name) || "kesim") + "-jel.svg",
    '<?xml version="1.0" encoding="UTF-8"?>\n' + dgGelSvg(DGX.res), "image/svg+xml");
}

/* ---------------------------------------------------------------- panel */
const DG_LIMITS = [
  "Kesim yerleri, parçalar ve bantlar motorun native.restriction işinden gelir; her tablonun arkasında bir iş " +
    "kaydı ve kanıt kaydı vardır. Arayüz hiçbir kesimi kendisi hesaplamaz.",
  "Jel log-doğrusal bir göç modelidir, kalibre edilmiş agaroz benzetimi değildir: jel yüzdesi, tampon, voltaj " +
    "ve süre hesaba katılmaz. Süpersarmal ya da kesilmemiş halkasal DNA aynı uzunluktaki doğrusal parça gibi " +
    "göç etmez; bu durum ayrıca uyarı olarak yazılır.",
  "Belirsiz bazlı bir konum, ancak her harf IUPAC koduna kesin uyuyorsa site sayılır; bu yüzden belirsiz " +
    "harfler gerçek bir siteyi gizleyebilir.",
  "Çizilen bloklar tanıma dizisidir, kesim noktası etikette ok ile yazılır (↓ ilk baz). Kesemeyen siteler " +
    "(doğrusal uca çok yakın Tip IIS) çizilmez, yalnız enzim tablosunda sayılır.",
  "Doğrusal haritada 6 bp'lik bir tanıma bloğuna etiket sığmayabilir: blok renkli olarak çizilir ama adı " +
    "yazılmaz. Adların tamamı dairesel haritada ve aşağıdaki tablolarda görünür.",
  "Kesim yerleri yalnız dairesel ve doğrusal haritada çizilir; dizi düzenleyici kipinde gösterilmez.",
];
function renderDigest(d) {
  const el = $("#pm-digest"); if (!el) return;
  if (!d || d.type === "protein") { el.innerHTML = ""; return; }
  dgLoadEnzymes();
  const cat = DGX.enzymes || {}, res = DGX.res, fresh = dgFresh(d), rows = dgFragmentRows(res);
  const field = f => (DGX.err && DGX.err.field === f ? " bad" : "");
  el.innerHTML = `<section class="rcard dg" aria-label="Kesim ve sanal jel">
    <div class="dg-head">
      <h3>Kesim ve sanal jel</h3>
      <p class="muted">${esc(cat.enzymes ? cat.enzymes.length + " enzim yerel katalogda" : "Enzim kataloğu yükleniyor…")}
        ${cat.error ? `· <span class="err">${esc(cat.error)}</span>` : ""}
        · en fazla ${esc(DG_MAX_ENZYMES)} enzim</p>
    </div>
    <div class="dg-form">
      <label class="dg-f wide">Enzimler
        <input id="dg-enz" list="dg-enz-list" class="in${field("enzymes")}" value="${esc(DG.enzymes)}"
          placeholder="EcoRI,HindIII" autocomplete="off"></label>
      <datalist id="dg-enz-list">${(cat.enzymes || []).map(e =>
        `<option value="${esc(e.name)}">${esc(e.site)}</option>`).join("")}</datalist>
      <label class="dg-f">İşaretçi
        <select id="dg-ladder" class="in">${Object.entries(DG_LADDERS).map(([k, t]) =>
          `<option value="${k}"${DG.ladder === k ? " selected" : ""}>${esc(t)}</option>`).join("")}</select></label>
      <label class="dg-f">En küçük bant (bp)
        <input id="dg-min" type="number" min="1" max="10000" class="in${field("min_visible")}"
          value="${esc(DG.minVisible)}"></label>
      <button class="btn" id="dg-run" ${DGX.busy ? "disabled" : ""}>${DGX.busy ? "Kesiliyor…" : "Kes"}</button>
      <label class="dg-f chk"><input type="checkbox" id="dg-map" ${DG.map ? "checked" : ""}>
        Kesim yerlerini haritaya çiz</label>
    </div>
    ${DGX.err ? `<div class="warns err" role="alert">${esc(DGX.err.message)}</div>` : ""}
    ${res && !fresh ? `<div class="warns" role="status">Bu sonuç belgenin ya da ayarların önceki haline ait;
      güncellemek için yeniden kesin.</div>` : ""}
    ${!res ? `<p class="muted">${esc(d.circular ? "Dairesel" : "Doğrusal")} molekül olarak kesilecek
      (${esc((d.seq || "").length)} bp). Sonuçlar motordan gelir.</p>` : `
    <p class="dg-sum">${esc(dgSummary(res))}</p>
    ${(res.warnings || []).length ? `<div class="warns" role="status">
      <ul>${res.warnings.map(w => `<li>${esc(trMsg(w))}</li>`).join("")}</ul></div>` : ""}
    ${verifStrip(DGX.job, DGX.ev, DGX.evErr)}
    <div class="dg-wrap">
      <figure class="dg-gel">${dgGelSvg(res)}
        <figcaption class="muted">${esc(res.gel.model)}${(res.gel.range_bp || []).length
          ? ` · ${esc(res.gel.range_bp[0])}–${esc(res.gel.range_bp[1])} bp aralığı` : ""}
          ${(res.gel.hidden_fragments || []).length ? ` · çizilmeyen: ${esc(res.gel.hidden_fragments.join(", "))} bp`
            : ""}</figcaption></figure>
      <div class="dg-tabs">
        <h4>Enzimler</h4>
        <table class="pv-tab pm-tbl"><thead><tr><th>Enzim</th><th>Site</th><th>Uç</th><th>Site</th><th>Kesim</th>
          <th>Konumlar</th></tr></thead><tbody>
          ${(res.per_enzyme || []).map(e => `<tr>
            <td><i class="dg-dot" style="background:${esc(dgEnzymeColor(res, e.enzyme))}"></i>${esc(e.enzyme)}</td>
            <td class="mono">${esc(e.site)}</td><td class="muted">${esc(e.end)}</td>
            <td>${esc(e.sites)}</td><td>${esc(e.cuts)}</td>
            <td class="mono">${esc((e.positions || []).join(", ") || "–")}</td></tr>`).join("")}
        </tbody></table>
        <h4>Parçalar (${esc(rows.length)})</h4>
        <table class="pv-tab pm-tbl"><thead><tr><th>#</th><th>Başlangıç</th><th>Bitiş</th><th>bp</th><th>Biçim</th>
          <th>Sol uç</th><th>Sağ uç</th><th></th></tr></thead><tbody>
          ${rows.map(r => `<tr>${r.map((c, i) =>
            `<td class="${i >= 1 && i <= 3 ? "mono" : i >= 5 ? "muted" : ""}">${esc(c)}</td>`).join("")}</tr>`).join("")}
        </tbody></table>
      </div>
    </div>
    <div class="row dg-exp">
      <button class="btn ghost sm" id="dg-svg">Jel SVG indir</button>
      ${DGX.job ? `<a class="btn ghost sm" href="/api/jobs/${esc(DGX.job)}/export/csv" download>Parçalar (CSV)</a>
        <span class="muted mono">iş ${esc(DGX.job)}</span>` : ""}
    </div>`}
    <details class="dg-lim"><summary>Sınırlar</summary>
      <ul class="pm-lims">${DG_LIMITS.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>
  </section>`;
  const enz = $("#dg-enz"), min = $("#dg-min"), lad = $("#dg-ladder");
  if (enz) enz.onchange = () => { DG.enzymes = enz.value; dgSave(); };
  if (lad) lad.onchange = () => { DG.ladder = lad.value; dgSave(); };
  if (min) min.onchange = () => {
    DG.minVisible = Math.min(10000, Math.max(1, parseInt(min.value, 10) || 20)); min.value = DG.minVisible; dgSave();
  };
  if ($("#dg-run")) $("#dg-run").onclick = () => { if (enz) DG.enzymes = enz.value; dgSave(); dgRun(d); };
  if ($("#dg-map")) $("#dg-map").onchange = e => { DG.map = e.target.checked; dgSave(); PMX.drawn = ""; renderPlasmid(); };
  if ($("#dg-svg")) $("#dg-svg").onclick = () => dgExportSvg(d);
}
