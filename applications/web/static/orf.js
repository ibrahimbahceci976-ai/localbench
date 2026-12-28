/* LocalBench ORF panel + "DNA -> Protein bench" bridge (lives inside the map view).

   Who computes what:
     - Every ORF (frame, coordinates, codons, protein) comes from the engine (native.orf) through the normal
       job API. This module only shows the job result and turns one chosen ORF into a new protein document
       on the bench. It never translates, scans or trims a sequence itself.
     - The new document keeps the DNA document id as `parent`, so the bench shows where the protein came
       from. No sequence is edited in place: the source DNA document stays untouched.

   Pure helpers (orfSummary, orfDoc, orfFasta, orfWrap, orfVisible) are tested in node:
   tests/test_orf_panel.py. */
const OR_KEY = "localbench-orf-v1";
const OR = Object.assign({ minAa: 30, code: "1" },
  (() => { try { return JSON.parse(localStorage.getItem(OR_KEY)) || {}; } catch (e) { return {}; } })());
const ORX = { busy: false, err: null, res: null, job: null, key: "", showAll: false, file: {} };
const OR_MAX_ROWS = 25;
const OR_LABEL = { 1: "Standart (ATG başlangıç)", 11: "Bakteri (ATG, GTG, TTG başlangıç)" };

function orfSave() {
  try { localStorage.setItem(OR_KEY, JSON.stringify({ minAa: OR.minAa, code: OR.code })); }
  catch (e) { /* storage full: the panel still works for this visit */ }
}
function orfDocKey(d) { return [d && d.id, d && d.ver, OR.minAa, OR.code].join("|"); }
const orfFresh = d => !!(ORX.res && ORX.key === orfDocKey(d));

/* ---------------------------------------------------------------- pure helpers */
function orfSummary(res) {
  if (!res) return "";
  const lg = res.longest;
  if (!lg) return `0 ORF · ${res.length} nt · en az ${res.min_aa} aa · genetik kod ${res.genetic_code}`;
  return `${res.n_orfs} ORF · ${res.length} nt · en uzun ${lg.length_aa} aa ` +
    `(${lg.frame} çerçevesi, ${lg.start}–${lg.end} nt) · en az ${res.min_aa} aa · genetik kod ${res.genetic_code}`;
}
function orfVisible(res, showAll) {
  const list = (res && res.orfs) || [];
  return showAll ? list.slice() : list.slice(0, OR_MAX_ROWS);
}
function orfWrap(seq, width) {
  const w = width || 60, s = String(seq == null ? "" : seq), out = [];
  for (let i = 0; i < s.length; i += w) out.push(s.slice(i, i + w));
  return out.join("\n");
}
/* The exact record handed to addDoc() when the user sends an ORF to the bench. */
function orfDoc(d, o) {
  const tag = String(o.frame).replace("+", "p").replace("-", "m");
  const base = String((d && d.name) || "dna").replace(/[^\w.-]+/g, "_");
  return {
    name: `${base}-${o.id}-${tag}-${o.start}-${o.end}`,
    desc: `${d && d.name ? d.name : "DNA"} · ${o.frame} çerçevesi ${o.start}–${o.end} nt · ` +
      `${o.length_aa} aa · ${o.start_codon}→${o.stop_codon} · LocalBench native.orf`,
    seq: o.protein, type: "protein",
    source: `orf:${d && d.id}:${o.id}:${o.frame}:${o.start}-${o.end}`, parent: d && d.id ? d.id : null, demo: false
  };
}
function orfFasta(d, o) {
  const spec = orfDoc(d, o);
  const head = `>${spec.name} ${o.frame}:${o.start}-${o.end} ${o.start_codon}->${o.stop_codon} ${o.length_aa} aa`;
  return head + "\n" + orfWrap(o.protein, 60) + "\n";
}

/* ---------------------------------------------------------------- run (engine does the science) */
async function orfRun(d) {
  if (ORX.busy || !d || !d.seq || d.type === "protein") return;
  const minAa = parseInt(OR.minAa, 10);
  if (!(minAa >= 1 && minAa <= 200000)) {
    ORX.err = { message: "En küçük ORF uzunluğu 1 ile 200000 aa arasında bir tam sayı olmalı.", field: "min_aa" };
    renderPlasmid(); return;
  }
  if (!OR_LABEL[OR.code]) { ORX.err = { message: "Geçersiz genetik kod.", field: "genetic_code" }; renderPlasmid(); return; }
  ORX.busy = true; ORX.err = null;
  renderPlasmid();
  const body = { tool: "native.orf", mode: S.mode, params: { min_aa: minAa, genetic_code: String(OR.code) },
    inputs: { sequence: ">" + (d.name || "dizi") + "\n" + d.seq + "\n" } };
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
    ORX.res = j.results;
    ORX.ev = j.evidence || null;
    ORX.evErr = j.evidence_error || null; ORX.job = j.id; ORX.key = orfDocKey(d); ORX.err = null; ORX.showAll = false;
  } catch (e) {
    ORX.res = null; ORX.ev = null; ORX.evErr = null; ORX.job = null; ORX.key = "";
    ORX.err = { message: e.message, field: e.field || null };
  } finally {
    ORX.busy = false;
    if (S.view === "map") renderPlasmid();
  }
}

/* ---------------------------------------------------------------- DNA -> Protein bench bridge */
/* Sending is an ordinary new document: the source DNA stays untouched, and the new protein carries the
   source id as its parent so the origin is visible on the bench. */
function orfSend(d, o) {
  const spec = orfDoc(d, o);
  const pid = addDoc(spec);
  if (typeof exitFocus === "function") exitFocus(true);
  S.active = pid; S.view = "workbench"; S.pane = "wb"; S.sel = null; S.caret = 0;
  save(); render();
  toast(`${o.id} protein olarak tezgâha eklendi (${o.length_aa} aa, kaynak: ${d.name || "DNA"}).`);
  return pid;
}
function orfExport(d, o) {
  const name = orfDoc(d, o).name + ".fasta";
  download(name, orfFasta(d, o), "text/plain");
}

/* ---------------------------------------------------------------- panel */
const OR_LIMITS = [
  "ORF'ler, koordinatlar ve protein dizisi motorun native.orf işinden gelir; panel yalnız gösterir ve seçilen " +
    "ORF'yi yeni bir protein belgesi olarak tezgâha ekler. Kaynak DNA belgesi değiştirilmez.",
  "Molekül doğrusal taranır (3 ileri + 3 geri çerçeve). Dairesel bir plazmitin orijinini aşan ORF'leri bulunmaz; " +
    "iş kuyruğuna giden başlangıç ve dur kodonu tam olan ORF'ler listelenir, 3' ucu açık kısmi ORF'ler listelenmez.",
  "Başlangıç kodonları NCBI tablolarının belgelenmiş bir alt kümesidir: tablo 1'de ATG; tablo 11'de ATG, GTG, TTG. " +
    "İlk kodon her zaman M olarak çevrilir; iç kodonlarda iki tablo da standart şifreyi kullanır.",
  "Belirsiz baz içeren kodon X olarak çevrilir ve başlangıç/dur kodonu sayılmaz. Promotör veya Shine-Dalgarno " +
    "bağlamı değerlendirilmez: bulunan ORF aday bir okuma çerçevesidir, ifade kanıtı değildir."
];
function renderOrf(d) {
  const el = $("#pm-orf"); if (!el) return;
  if (!d || d.type === "protein") { el.innerHTML = ""; return; }
  const res = ORX.res, fresh = orfFresh(d), field = f => (ORX.err && ORX.err.field === f ? " bad" : "");
  const rows = orfVisible(res, ORX.showAll), total = res ? (res.orfs || []).length : 0;
  el.innerHTML = `<section class="rcard orf" aria-label="ORF bul ve proteine aktar">
    <div class="dg-head">
      <h3>ORF bul ve proteine aktar</h3>
      <p class="muted">Altı okuma çerçevesi · her ORF ayrı bir motor işi ve kanıt kaydı taşır</p>
    </div>
    <div class="dg-form">
      <label class="dg-f">En küçük ORF (aa)
        <input id="orf-min" type="number" min="1" max="200000" class="in${field("min_aa")}" value="${esc(OR.minAa)}"></label>
      <label class="dg-f">Genetik kod
        <select id="orf-code" class="in${field("genetic_code")}">${Object.keys(OR_LABEL).map(k =>
          `<option value="${k}"${String(OR.code) === k ? " selected" : ""}>${esc(OR_LABEL[k])}</option>`).join("")}</select></label>
      <button class="btn" id="orf-run" ${ORX.busy ? "disabled" : ""}>${ORX.busy ? "Taranıyor…" : "ORF bul"}</button>
    </div>
    ${d.circular ? `<p class="muted orf-note">Bu belge dairesel işaretli. Tarama doğrusaldır: orijini aşan ORF'ler bulunmaz.</p>` : ""}
    ${ORX.err ? `<div class="warns err" role="alert">${esc(ORX.err.message)}</div>` : ""}
    ${res && !fresh ? `<div class="warns" role="status">Bu sonuç belgenin ya da ayarların önceki haline ait;
      güncellemek için yeniden tarayın.</div>` : ""}
    ${!res ? `<p class="muted">${esc((d.seq || "").length)} nt taranacak. Örnek veriyle denemek için üstteki
      belge menüsünden sentetik ORF dizisini yükleyin.</p>` : `
    <p class="dg-sum">${esc(orfSummary(res))}</p>
    ${(res.warnings || []).length ? `<div class="warns" role="status">
      <ul>${res.warnings.map(w => `<li>${esc(trMsg(w))}</li>`).join("")}</ul></div>` : ""}
    ${verifStrip(ORX.job, ORX.ev, ORX.evErr)}
    ${total ? `<details class="orf-top"><summary>En uzun ORF: ${esc(res.orfs[0].id)} · ${esc(res.orfs[0].frame)}
      · ${esc(res.orfs[0].length_aa)} aa</summary><pre class="orf-seq">${esc(orfWrap(res.orfs[0].protein, 60))}</pre></details>
    <div class="orf-tabwrap"><table class="pv-tab pm-tbl orf-tbl"><thead><tr><th>ORF</th><th>Çerçeve</th><th>Konum (nt)</th>
      <th>Uzunluk</th><th>Başlangıç → dur</th><th>Protein (ilk 24 aa)</th><th></th></tr></thead><tbody>
      ${rows.map(o => `<tr>
        <td class="mono">${esc(o.id)}</td><td class="mono">${esc(o.frame)}</td>
        <td class="mono">${esc(o.start)}–${esc(o.end)}</td><td class="mono">${esc(o.length_aa)} aa</td>
        <td class="mono">${esc(o.start_codon)}→${esc(o.stop_codon)}</td>
        <td class="mono">${esc(o.protein.slice(0, 24))}${o.protein.length > 24 ? "…" : ""}</td>
        <td><button class="btn ghost sm orf-send" data-orf="${esc(o.id)}">Tezgâha gönder →</button></td></tr>`).join("")}
    </tbody></table></div>
    ${total > OR_MAX_ROWS ? `<div class="row orf-more"><button class="btn ghost sm" id="orf-more">
      ${ORX.showAll ? "İlk " + OR_MAX_ROWS + " ORF'yi göster" : "Tümünü göster (" + total + ")"}</button></div>` : ""}` : ""}
    <div class="row dg-exp">
      ${ORX.job ? `<a class="btn ghost sm" href="/api/jobs/${esc(ORX.job)}/export/csv" download>ORF tablosu (CSV)</a>
        <a class="btn ghost sm" href="/api/jobs/${esc(ORX.job)}/export/json" download>Sonuç (JSON)</a>
        <span class="muted mono">iş ${esc(ORX.job)}</span>` : ""}
    </div>`}
    <details class="dg-lim"><summary>Sınırlar</summary>
      <ul class="pm-lims">${OR_LIMITS.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>
  </section>`;
  if ($("#orf-min")) $("#orf-min").onchange = e => {
    OR.minAa = Math.min(200000, Math.max(1, parseInt(e.target.value, 10) || 30)); e.target.value = OR.minAa; orfSave();
  };
  if ($("#orf-code")) $("#orf-code").onchange = e => { OR.code = e.target.value; orfSave(); };
  if ($("#orf-run")) $("#orf-run").onclick = () => orfRun(d);
  if ($("#orf-more")) $("#orf-more").onclick = () => { ORX.showAll = !ORX.showAll; renderPlasmid(); };
  if (fresh) $$(".orf-send", el).forEach(b => b.onclick = () => {
    const o = (ORX.res.orfs || []).find(x => x.id === b.dataset.orf); if (o) orfSend(d, o);
  });
}
