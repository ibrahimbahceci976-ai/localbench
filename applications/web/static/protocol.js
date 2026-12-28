/* LocalBench — protocol view: an ordered list of real runs over the SAME job API as every other view.
     GET  /api/protocols                      pack catalogue
     GET  /api/protocols/<id>                 one pack (+ own_plan: which steps fit a user's sequence)
     POST /api/protocols/<id>/steps/<step>    {} | {example} | {text} -> one job (compared only for {})
   Two uses, one mechanism:
     * the pack's own examples  -> every recorded value is compared with the engine's answer (self-check);
     * a sequence the user brings -> the same steps, the same tools, no comparison, a plain report.
   Nothing is computed here: statuses, numbers and verdicts are read from what the server returns.
   Uses app.js helpers: $, $$, esc, fmt, S, save, render, api, toast, download, trMsg, doc, fastaOf,
   openFasta, TOOL_UI, EXAMPLES; T (seqtools) for sequence-kind detection. */

const PR_KEY = "localbench-protocol-v1";          // lasting: which pack, which source mode, which example
const PR_TEXT_KEY = "localbench-protocol-text";   // this browser session only: the sequence someone pasted
const PR_CHECK_KEY = "localbench-protocol-checks-v1"; // this browser session only: ticked wet-lab step IDs
const PR_TOOL_LABELS = { cloning: "Klonlama panelini aç", calc: "Hesaplar panelini aç",
  map: "Plazmit haritasını aç", workbench: "Tezgâhı aç", inventory: "Envanteri aç", protocol: "Protokolleri aç" };
const PR_MAX_ROWS = 60;                // comparison rows shown per step before the rest is summarised
/* A pasted sequence is somebody's data, so it stays out of lasting storage: only the choices are kept.
   An earlier build of this view wrote the sequence into PR_KEY; that field is dropped here and the
   record is written back at once, so a shared demo profile cannot show it to the next user. */
const PR = (() => {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(PR_KEY)) || {}; } catch (e) { /* unreadable: defaults */ }
  const st = Object.assign({ pack: "referans" }, saved);
  st.src = Object.assign({ mode: "pack", example: "" }, saved.src);
  delete st.src.text;
  return st;
})();
// not persisted: a run is always made again rather than remembered
const PRX = { list: null, pack: null, loadErr: null, runs: {}, busy: false, stop: false, open: {},
              ranAs: null, text: null, frozen: null };

/* ---------------------------------------------------------------- texts (UI language; engine messages stay English) */
const PR_LEAD = "Uygulamanın kendi kendini sınaması ve istediğiniz bir dizi üzerinde aynı adımları sırayla koşturması. " +
  "Adımlar tezgâhla aynı iş motorunu kullanır: burada çıkan sonuç, elle başlatılan bir koşunun sonucuyla aynıdır.";
const PR_SRC = {
  pack: { l: "Paketin kendi örnekleri", h: "Her adım kendi örneğiyle koşar ve kayıtlı değerlerle karşılaştırılır. Uygulamanın doğru çalıştığını gösteren koşu budur." },
  doc: { l: "Tezgâhtaki belge", h: "Etkin belgenin tamamı girdi olarak kullanılır." },
  example: { l: "Kitaplıktan bir örnek", h: "examples/manifest.json içindeki örnekler. Yeni örnek eklemek için dosyayı examples/ altına koyup manifest'e bir kayıt yazmak yeterlidir." },
  text: { l: "Kendi dizim (metin ya da dosya)", h: "FASTA ya da düz dizi. Hoca başka bir dizi verdiğinde burası kullanılır." },
};
const PR_SKIP = {
  scenario: "Bu adım bilerek bozuk bir girdiyi sınar; yalnızca kendi örneğiyle anlamlı.",
  "duplicate-tool": "Aynı araç bu koşuda bir kez çalışır (pakette farklı örneklerle yineleniyor).",
  "kind:dna": "Yalnızca DNA girdisi için.",
  "kind:protein": "Yalnızca protein girdisi için.",
  "kind:mixed": "Yalnızca paketin uyumsuz çifti için.",
  "no-input": "Önce bir dizi girin.",                       // nothing chosen yet: the plan is empty
  "kind:?": "Dizinin türü anlaşılamadı (protein mi DNA mı?).",
};
const PR_FIELD = {
  status: "Durum", error: "Geri çevirme mesajı", warnings: "Uyarılar", records: "Kayıt sayısı", sections: "Tarama bölümleri",
  sequence: "Dizi adı", residues: "Kalıntı sayısı", molecular_weight: "Molekül ağırlığı (Da)", isoelectric_point: "İzoelektrik nokta (pI)",
  charge: "Yük", a280_reduced: "A280 (indirgenmiş)", a280_cystine: "A280 (sistin)",
  length: "Hizalama uzunluğu", identity_pct: "Benzeşiklik (%)", similarity_pct: "Benzerlik (%)", gaps_pct: "Boşluk (%)",
  score: "Skor", matrix: "Matris",
  // fields the job record carries beyond the recorded ones (own-input runs show the whole result)
  seq_a: "Dizi A", seq_b: "Dizi B", identity: "Benzeşik kalıntı", similarity: "Benzer kalıntı", gaps: "Boşluk",
  gap_penalty: "Boşluk açma cezası", extend_penalty: "Boşluk uzatma cezası", alignment_text: "Hizalama",
};
const PR_LONG = 90;                    // a value longer than this gets its own block instead of a table cell
// input slots of a tool, for saying which half of a pair the user's sequence filled
const PR_INPUT = { sequence: "dizi", asequence: "birinci dizi", bsequence: "ikinci dizi" };
const PR_STATUS = { done: "tamam", rejected: "geri çevrildi", failed: "başarısız", cancelled: "iptal", running: "çalışıyor", queued: "sırada" };

function prSave() { try { localStorage.setItem(PR_KEY, JSON.stringify(PR)); } catch (e) { /* storage full: the run still works */ } }
prSave();                              // drop a sequence an older build left in lasting storage
/* The sequence itself lives in memory, mirrored into session storage so a reload does not lose it.
   Session storage is emptied when the browser session ends; nothing here outlives it. */
function prText() {
  if (PRX.text === null) { try { PRX.text = sessionStorage.getItem(PR_TEXT_KEY) || ""; } catch (e) { PRX.text = ""; } }
  return PRX.text;
}
function prSetText(v) {
  PRX.text = v || "";
  try { PRX.text ? sessionStorage.setItem(PR_TEXT_KEY, PRX.text) : sessionStorage.removeItem(PR_TEXT_KEY); }
  catch (e) { /* no session storage: the run still works, a reload loses the text */ }
}
/* One report describes one input. While a run is going, and while its results are on the screen, the
   source cannot be changed: otherwise step 1 would answer for sequence A and step 2 for sequence B. */
function prChecksLoad() {
  try {
    const raw = JSON.parse(sessionStorage.getItem(PR_CHECK_KEY) || "{}");
    return raw && typeof raw === "object" ? raw : {};
  } catch (e) { return {}; }
}
function prChecksSave(map) {
  try { sessionStorage.setItem(PR_CHECK_KEY, JSON.stringify(map)); } catch (e) { /* session storage unavailable */ }
}
function prChecksFor(pid) {
  const all = prChecksLoad();
  return new Set(Array.isArray(all[pid]) ? all[pid] : []);
}
function prToggleCheck(pid, sid, forceVal) {
  const all = prChecksLoad();
  const cur = new Set(Array.isArray(all[pid]) ? all[pid] : []);
  const next = forceVal !== undefined ? !!forceVal : !cur.has(sid);
  if (next) cur.add(sid); else cur.delete(sid);
  all[pid] = Array.from(cur);
  prChecksSave(all);
  return next;
}
function prResetChecks(pid) {
  const all = prChecksLoad();
  delete all[pid];
  prChecksSave(all);
}
function prWetlabTally(pack) {
  const done = prChecksFor(pack.id);
  const total = (pack.steps || []).length;
  const completed = (pack.steps || []).filter(s => done.has(s.id)).length;
  return { total, completed, pct: total ? Math.round(100 * completed / total) : 0, done };
}
function prLocked() { return PRX.busy || Object.values(PRX.runs).some(Boolean); }
/* Why a step is not running, in Turkish. A code the interface has no sentence for still gets one:
   a machine code on the screen tells the person in front of it nothing. */
function prSkipText(reason) {
  if (!reason) return "";
  if (PR_SKIP[reason]) return PR_SKIP[reason];
  if (reason.indexOf("kind:") === 0) return "Bu adım bu girdi türüyle çalışmaz.";
  return "Bu adım bu girdi için koşmuyor.";
}
function prFieldLabel(f) { return PR_FIELD[f] || f; }
function prToolLabel(t) { return (typeof TOOL_UI === "object" && TOOL_UI[t] ? TOOL_UI[t].short : null) || t.replace(/^emboss\./, "EMBOSS "); }
function prExLabel(id) { return EXAMPLES[id] ? EXAMPLES[id].label : id; }
function prNum(v) {
  if (v === null || v === undefined) return "–";
  if (Array.isArray(v)) return v.length ? v.map(prNum).join(" · ") : "yok";
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : fmt(v, 3);
  return String(v);
}

/* Entry from outside the view (launcher card, command palette): choosing a source starts a new report,
   so whatever an earlier input produced is dropped instead of being mixed into it. */
function prUseSource(mode) {
  if (PRX.busy) {
    toast("Koşu sürüyor: girdi değiştirmeden önce “Durdur”.");
    return false;
  }
  PR.src.mode = mode; prSave();
  PRX.runs = {}; PRX.open = {}; PRX.ranAs = null; PRX.frozen = null;
  return true;
}
function openProtocol(pid) {
  if (PRX.busy) {
    if (pid && pid !== PR.pack) {
      toast("Koşu sürüyor: paket değiştirmeden önce “Durdur”.");
      return;
    }
    if (S.view !== "protocol") { S.view = "protocol"; save(); render(); }
    return;
  }
  if (pid && (pid !== PR.pack || !PRX.pack || PRX.pack.id !== pid)) {
    PR.pack = pid; PRX.pack = null; PRX.runs = {}; PRX.open = {}; PRX.ranAs = null; PRX.frozen = null;
  }
  prSave(); S.view = "protocol"; save(); render();
}

/* ---------------------------------------------------------------- loading */
async function prLoad() {
  try {
    PRX.list = PRX.list || await api("/api/protocols");
    if (!PRX.list.length) throw new Error("library/protocols altında paket yok");
    if (!PRX.list.some(p => p.id === PR.pack)) PR.pack = PRX.list[0].id;
    PRX.pack = await api("/api/protocols/" + PR.pack);
    PRX.loadErr = null;
  } catch (e) { PRX.loadErr = e.message; }
}

/* ---------------------------------------------------------------- input source */
function prKind() {
  const m = PR.src.mode;
  if (m === "pack") return null;
  if (m === "example") return EXAMPLES[PR.src.example] ? EXAMPLES[PR.src.example].kind : null;
  const text = m === "doc" ? (doc() ? doc().seq : "") : prText();
  if (!text.trim()) return null;
  const recs = T.parseFasta(text).filter(r => r.seq);
  const seq = recs.length ? recs[0].seq : text;
  return T.detectType(seq) === "dna" ? "dna" : "protein";
}
function prBody() {
  const m = PR.src.mode;
  if (m === "pack") return {};
  if (m === "example") return { example: PR.src.example };
  if (m === "doc") { const d = doc(); return { text: d ? fastaOf(d) : "" }; }
  return { text: prText() };
}
function prSourceText() {
  const m = PR.src.mode, d = doc();
  if (m === "pack") return "paketin kendi örnekleri · karşılaştırmalı";
  if (m === "example") return PR.src.example ? `örnek: ${prExLabel(PR.src.example)}` : "örnek seçilmedi";
  if (m === "doc") return d ? `belge: ${d.name} (${d.seq.length} ${d.type === "dna" ? "nt" : "aa"})` : "tezgâhta belge yok";
  const n = T.parseFasta(prText()).filter(r => r.seq).length;
  return prText().trim() ? `kendi dizim · ${n || 1} kayıt` : "dizi girilmedi";
}
function prReady() {
  const m = PR.src.mode;
  if (m === "pack") return true;
  if (m === "example") return !!EXAMPLES[PR.src.example];
  if (m === "doc") return !!doc();
  return !!prText().trim();
}
/* Which steps will run, and why the others will not. The server decides for its own input (own_plan);
   for the pack every step runs. */
function prPlan() {
  const pack = PRX.pack;
  if (PR.src.mode === "pack") return pack.steps.map(s => ({ step: s.id, run: true, reason: null }));
  if (!prReady()) return pack.steps.map(s => ({ step: s.id, run: false, reason: "no-input" }));
  const kind = prKind();
  if (!kind || !pack.own_plan[kind]) return pack.steps.map(s => ({ step: s.id, run: false, reason: `kind:${kind || "?"}` }));
  return pack.own_plan[kind];
}
function prStep(id) { return PRX.pack.steps.find(s => s.id === id); }
/* What actually fed one step. Before it runs this is a guess from the chosen source; afterwards it is
   the server's own record. A pair alignment keeps its second sequence from the pack even when the first
   one is yours, and that is worth saying on the row so no one reads the result as two own sequences. */
function prRowSrc(st, r) {
  const src = r && r.state === "done" && r.out && r.out.input;
  if (!src) return PR.src.mode === "pack" ? prExLabel(st.example) : prSourceText();
  if (src.mode === "pack") return prExLabel(src.example);
  const mine = src.mode === "example" ? `örnek: ${prExLabel(src.example)}` : "kendi dizim";
  const took = src.substituted || [];
  const names = Object.keys((EXAMPLES[st.example] || {}).inputs || {});
  if (names.length < 2) return mine;
  const kept = names.filter(n => !took.includes(n));
  if (!kept.length) return mine;
  return `${mine} → ${took.map(n => PR_INPUT[n] || n).join(", ")} · eşi paketten (${prExLabel(st.example)})`;
}

/* ---------------------------------------------------------------- running */
async function prRunStep(id, packId) {
  const pid = packId || (PRX.frozen && PRX.frozen.pack) || PR.pack;
  const body = PRX.frozen ? PRX.frozen.body : prBody();   // one run, one input: never re-read the form
  PRX.runs[id] = { state: "running" };
  prPaintRow(id);
  try {
    const out = await api(`/api/protocols/${pid}/steps/${id}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (PR.pack !== pid) return;
    PRX.runs[id] = { state: "done", out };
  } catch (e) {
    if (PR.pack !== pid) return;
    // a refused input is reported by the server as a result, so an exception here is a request problem
    PRX.runs[id] = { state: "error", err: e.message };
  }
  prPaintRow(id); prPaintFoot();
}
function prPaintTabsLock() {
  if (typeof $$ !== "function") return;
  $$("[data-prpack]").forEach(b => { b.disabled = PRX.busy && b.dataset.prpack !== PR.pack; });
}
async function prRun(onlyNext) {
  if (PRX.busy || !prReady() || !PRX.pack || PRX.pack.pack_type === "wetlab") return;
  const plan = prPlan().filter(p => p.run);
  if (!plan.length) return toast("Bu girdi için koşturulacak adım yok.");
  // a step that has not finished is still pending: "queued" from an earlier call must not block it
  const pending = plan.filter(p => {
    const r = PRX.runs[p.step];
    return !r || r.state === "error" || r.state === "queued";
  });
  const queue = onlyNext ? pending.slice(0, 1) : pending;
  if (!queue.length) return toast("Tüm adımlar koştu. Yeniden koşmak için “Sıfırla”.");
  // the input and pack id are copied once and the form is locked, so every step of one report answers for one sequence
  if (!PRX.frozen) PRX.frozen = { pack: PR.pack, body: prBody(), label: prSourceText(), mode: PR.src.mode };
  const pid = PRX.frozen.pack;
  PRX.busy = true; PRX.stop = false; PRX.ranAs = PRX.frozen.label;
  try {
    for (const p of queue) if (!PRX.runs[p.step]) PRX.runs[p.step] = { state: "queued" };
    prPaintTabsLock(); prPaintSrc(); prPaintSteps(); prPaintBar();
    for (const p of queue) {
      if (PRX.stop || PR.pack !== pid) break;
      await prRunStep(p.step, pid);
      prPaintBar();
    }
  } finally {
    PRX.busy = false; PRX.stop = false;
    // a step that never started shows as "not run", not as waiting for ever
    for (const p of queue) if (PRX.runs[p.step] && PRX.runs[p.step].state === "queued") delete PRX.runs[p.step];
    prPaintTabsLock(); prPaintSrc(); prPaintSteps(); prPaintBar(); prPaintFoot();
  }
  if (!onlyNext) {
    const s = prTally();
    if (s.compared) toast(s.failed ? `${s.failed} adım kayıtlı değerlerden ayrıldı.` : `${s.passed}/${s.ran} adım kayıtlı değerleri yeniden üretti.`);
    else toast(`${s.ran} adım tamamlandı.`);
  }
}
function prReset() {
  if (PRX.busy) return toast("Koşu sürüyor: önce “Durdur”.");
  PRX.runs = {}; PRX.open = {}; PRX.ranAs = null; PRX.frozen = null;   // input unlocked again
  renderProtocol();
}
function prTally() {
  const rs = Object.values(PRX.runs).filter(Boolean);
  const done = rs.filter(r => r.state === "done");
  const checks = done.filter(r => r.out.check);
  return {
    ran: done.length, queued: rs.filter(r => r.state === "queued").length,
    errored: rs.filter(r => r.state === "error").length,
    compared: checks.length,
    passed: checks.filter(r => r.out.check.verdict === "pass").length,
    failed: checks.filter(r => r.out.check.verdict === "fail").length,
    warned: done.filter(r => (r.out.warnings || []).length).length,
    runtime: done.reduce((a, r) => a + (r.out.runtime_s || 0), 0),
  };
}

/* ---------------------------------------------------------------- view */
function renderProtocol() {
  const el = $("#protocol"); if (!el) return;
  if (!PRX.pack) {
    el.innerHTML = `<div class="pr"><div class="${PRX.loadErr ? "warns err" : "empty"}" role="status">${PRX.loadErr
      ? `Protokol paketleri yüklenemedi: ${esc(PRX.loadErr)} <button class="btn sm" id="pr-retry">Yeniden dene</button>`
      : "Protokol paketleri yükleniyor…"}</div></div>`;
    $("#pr-retry") && ($("#pr-retry").onclick = () => { PRX.loadErr = null; renderProtocol(); });
    if (!PRX.loadErr) prLoad().then(() => S.view === "protocol" && renderProtocol());
    return;
  }
  const p = PRX.pack, meta = (PRX.list || []).find(x => x.id === p.id) || {};
  const tabsHtml = (PRX.list || []).length > 1
    ? `<div class="seg pr-packtabs" role="tablist" aria-label="Protokol paketleri">${PRX.list.map(x =>
      `<button type="button" role="tab" data-prpack="${esc(x.id)}" aria-selected="${x.id === p.id}" ${PRX.busy && x.id !== p.id ? "disabled" : ""}>${esc(x.title)}</button>`).join("")}</div>`
    : "";
  if (p.pack_type === "wetlab") {
    el.innerHTML = prRenderWetlab(p, tabsHtml);
    prBindWetlab(p);
    return;
  }
  el.innerHTML = `<div class="pr">
    <div class="pr-head">
      ${tabsHtml}
      <h2 class="pr-title">${esc(p.title)}</h2>
      <p class="pr-lead">${esc(PR_LEAD)}</p>
      <p class="muted pr-meta">${esc(p.description || "")}<br>
        ${esc(p.steps.length)} adım · ${esc(meta.scenario_steps ?? p.steps.filter(s => s.scenario).length)} tanesi bilerek bozuk girdi ·
        beklenen değerler <code>${esc(p.source || "")}</code> (sha256 ${esc(String(p.source_sha256 || "").slice(0, 12))}…) ·
        ${esc(p.engine || "")}</p>
    </div>
    <section class="rcard pr-src" id="pr-src" aria-label="Girdi kaynağı">${prSourceForm()}</section>
    <div class="pr-bar" id="pr-bar">${prBar()}</div>
    <div class="pr-steps" id="pr-steps">${prSteps()}</div>
    <div class="pr-foot" id="pr-foot" role="status" aria-live="polite">${prFoot()}</div>
  </div>`;
  prBind();
}

function prRenderWetlab(p, tabsHtml) {
  const t = prWetlabTally(p);
  const reagents = (p.reagents || []).length
    ? `<section class="rcard pr-wl-card" aria-label="Malzeme ve reaktifler">
        <h3 class="pr-wl-h">Malzeme ve reaktifler</h3>
        <ul class="pr-wl-list">${p.reagents.map(r => `<li>${esc(r)}</li>`).join("")}</ul>
      </section>` : "";
  const tables = (p.tables || []).map(tbl => `<section class="rcard pr-wl-card" aria-label="${esc(tbl.title)}">
      <h3 class="pr-wl-h">${esc(tbl.title)}</h3>
      <div class="pr-wl-tblwrap"><table class="pv-tab pr-tbl">
        <thead><tr>${tbl.columns.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead>
        <tbody>${tbl.rows.map(row => `<tr>${row.map(cell => `<td>${esc(cell)}</td>`).join("")}</tr>`).join("")}</tbody>
      </table></div>
      ${tbl.note ? `<p class="muted pr-note">${esc(tbl.note)}</p>` : ""}
    </section>`).join("");
  const steps = p.steps.map((st, i) => {
    const checked = t.done.has(st.id);
    const metaChips = [
      st.temp_c ? `<span class="chip">${esc(st.temp_c)}</span>` : "",
      st.duration_min ? `<span class="chip">~${esc(String(st.duration_min))} dk</span>` : "",
    ].filter(Boolean).join("");
    const subList = (st.checklist || []).length
      ? `<ul class="pr-wl-sub">${st.checklist.map(c => `<li>${esc(c)}</li>`).join("")}</ul>` : "";
    const toolBtn = st.rea_tool && PR_TOOL_LABELS[st.rea_tool]
      ? `<div class="pr-links"><button type="button" class="btn ghost sm" data-prtool="${esc(st.rea_tool)}">${esc(PR_TOOL_LABELS[st.rea_tool])}</button></div>` : "";
    return `<article class="pr-step pr-wl-step ${checked ? "is-checked" : ""}" data-prstep="${esc(st.id)}">
      <div class="pr-rowhead">
        <label class="pr-chk-lbl"><input type="checkbox" data-prchk="${esc(st.id)}" ${checked ? "checked" : ""} aria-label="${esc(st.title)} tamamlandı">
          <span class="pr-no">${i + 1}</span></label>
        <div class="pr-what"><b>${esc(st.title)}</b></div>
        ${metaChips}
        <span class="chip ${checked ? "ok" : ""}">${checked ? "tamamlandı" : "bekliyor"}</span>
      </div>
      <div class="pr-wl-body">
        <p>${esc(st.instruction)}</p>
        ${st.tip ? `<p class="pr-wl-tip"><b>İpucu:</b> ${esc(st.tip)}</p>` : ""}
        ${st.safety ? `<p class="pr-wl-safety" role="note"><b>Güvenlik:</b> ${esc(st.safety)}</p>` : ""}
        ${subList}
        ${toolBtn}
      </div>
    </article>`;
  }).join("");
  const sources = (p.sources || []).length
    ? `<section class="rcard pr-wl-card" aria-label="Kaynaklar ve atıflar">
        <h3 class="pr-wl-h">Kaynaklar ve atıflar</h3>
        <ul class="pr-wl-list">${p.sources.map(s => `<li><b>${esc(s.title)}</b> — ${esc(s.citation)}</li>`).join("")}</ul>
      </section>` : "";
  return `<div class="pr">
    <div class="pr-head">
      ${tabsHtml}
      <h2 class="pr-title">${esc(p.title)}</h2>
      <p class="pr-lead">${esc(p.description || "")}</p>
      <p class="muted pr-meta">${esc(p.category || "Tezgâh")} · ${esc(p.steps.length)} adım${p.duration_min ? ` · tahmini ~${esc(String(p.duration_min))} dk` : ""} · ${(p.sources || []).length} kaynak · tamamen çevrimdışı</p>
      <div class="warns" role="note">${esc(p.disclaimer || "")}</div>
    </div>
    ${reagents}
    ${tables}
    <div class="pr-bar">
      <div class="pr-actions">
        <button type="button" class="btn" id="pr-wl-next" ${t.completed >= t.total ? "disabled" : ""}>Sıradaki adımı işaretle</button>
        <button type="button" class="btn ghost sm" id="pr-wl-reset" ${t.completed === 0 ? "disabled" : ""}>Takibi sıfırla</button>
        <button type="button" class="btn ghost sm" id="pr-wl-dl">Protokol kaydını indir (JSON)</button>
        <span class="grow"></span>
        <span class="muted">${t.completed}/${t.total} adım tamamlandı (%${t.pct})</span>
      </div>
      <div class="pr-prog" role="progressbar" aria-valuenow="${t.pct}" aria-valuemin="0" aria-valuemax="100" aria-label="Protokol ilerlemesi"><i style="width:${t.pct}%"></i></div>
    </div>
    <div class="pr-steps">${steps}</div>
    ${sources}
  </div>`;
}

function prBindWetlab(p) {
  $$("[data-prpack]").forEach(b => b.onclick = () => openProtocol(b.dataset.prpack));
  $$("[data-prchk]").forEach(cb => cb.onchange = () => {
    prToggleCheck(p.id, cb.dataset.prchk, cb.checked);
    renderProtocol();
  });
  $("#pr-wl-next") && ($("#pr-wl-next").onclick = () => {
    const done = prChecksFor(p.id);
    const next = (p.steps || []).find(s => !done.has(s.id));
    if (!next) return;
    prToggleCheck(p.id, next.id, true);
    renderProtocol();
  });
  $("#pr-wl-reset") && ($("#pr-wl-reset").onclick = () => {
    prResetChecks(p.id);
    renderProtocol();
  });
  $("#pr-wl-dl") && ($("#pr-wl-dl").onclick = () => prDownloadWetlab(p));
  $$("[data-prtool]").forEach(b => b.onclick = () => {
    if (typeof nav === "function") nav(b.dataset.prtool);
  });
}

function prDownloadWetlab(p) {
  const t = prWetlabTally(p);
  const out = {
    protocol: p.id, title: p.title, pack_type: "wetlab", category: p.category || "",
    exported_at: new Date().toISOString(),
    progress: { completed: t.completed, total: t.total, percent: t.pct },
    steps: p.steps.map(s => ({ id: s.id, title: s.title, done: t.done.has(s.id) })),
    sources: p.sources || [],
  };
  const day = new Date().toISOString().slice(0, 10);
  download(`localbench-protokol-${p.id}-${day}.json`, JSON.stringify(out, null, 1), "application/json");
}
function prSourceForm() {
  const m = PR.src.mode, d = doc();
  const kinds = { protein: "protein", dna: "DNA", mixed: "karışık" };
  const opts = Object.entries(EXAMPLES).filter(([, e]) => !e.scenario)
    .map(([k, e]) => `<option value="${esc(k)}" ${k === PR.src.example ? "selected" : ""}>${esc(e.label)} · ${esc(kinds[e.kind] || e.kind)}</option>`).join("");
  const scen = Object.entries(EXAMPLES).filter(([, e]) => e.scenario)
    .map(([k, e]) => `<option value="${esc(k)}" ${k === PR.src.example ? "selected" : ""}>${esc(e.label)}</option>`).join("");
  const lock = prLocked();
  const pair = m === "example" && EXAMPLES[PR.src.example] && Object.keys(EXAMPLES[PR.src.example].inputs).length > 1;
  return `<div class="pr-srchead"><b>Girdi kaynağı</b><span class="muted" id="pr-src-txt">${esc(prSourceText())}</span></div>
    <div class="pr-modes" role="radiogroup" aria-label="Girdi kaynağı">
      ${Object.entries(PR_SRC).map(([k, t]) => `<label class="pr-mode ${k === m ? "on" : ""} ${lock ? "off" : ""}" title="${esc(t.h)}">
        <input type="radio" name="pr-src" value="${k}" ${k === m ? "checked" : ""} ${(k === "doc" && !d) || lock ? "disabled" : ""}>
        <b>${esc(t.l)}</b><span>${esc(t.h)}</span></label>`).join("")}
    </div>
    ${m === "example" ? `<label class="pr-pick">Örnek
      <select id="pr-ex" ${lock ? "disabled" : ""}><option value="">— seçin —</option>${opts}
        <optgroup label="bilerek bozuk örnekler">${scen}</optgroup></select></label>
      ${pair ? `<p class="muted pr-note">Bu örnek iki dizili: hizalama adımlarında <b>her iki dizi de</b> bu örnekten gelir.
        Yalnız birinci diziyi değiştirmek için “Kendi dizim” kutusunu kullanın.</p>` : ""}` : ""}
    ${m === "text" ? `<label class="pr-pick">Dizi (FASTA ya da düz dizi)
      <textarea id="pr-text" rows="4" spellcheck="false" ${prLocked() ? "disabled" : ""}
        placeholder=">benim_dizim&#10;MKVLA…">${esc(prText())}</textarea></label>
      <label class="btn ghost sm pr-file ${prLocked() ? "off" : ""}">Dosya seç<input type="file" id="pr-fi"
        accept=".fa,.fasta,.faa,.fna,.txt" ${prLocked() ? "disabled" : ""} hidden></label>` : ""}
    ${m === "doc" && !d ? `<p class="muted">Tezgâhta açık belge yok: önce bir dizi açın.</p>` : ""}
    ${m !== "pack" ? `<p class="muted pr-note">Kendi girdinizde karşılaştırma yapılmaz: kayıtlı değerler yalnızca paketin örnekleri için geçerlidir.
      Araçlar, parametreler ve iş motoru aynıdır.</p>` : ""}
    ${lock ? `<p class="muted pr-note">Girdi bu koşu için kilitli: bir rapor tek bir girdiyi anlatır.
      Başka bir diziyle koşmak için <b>Sıfırla</b>.</p>` : ""}`;
}
function prBar() {
  const plan = prPlan(), will = plan.filter(p => p.run).length, t = prTally();
  const pct = will ? Math.round(100 * t.ran / will) : 0;
  return `<div class="pr-actions">
      <button class="btn" id="pr-all" ${PRX.busy || !prReady() || !will ? "disabled" : ""}>Tümünü koştur</button>
      <button class="btn ghost" id="pr-next" ${PRX.busy || !prReady() || !will ? "disabled" : ""}>Tek adım</button>
      <button class="btn ghost" id="pr-stop" ${PRX.busy ? "" : "disabled"}>Durdur</button>
      <button class="btn ghost sm" id="pr-reset" ${prLocked() && !PRX.busy ? "" : "disabled"}>Sıfırla</button>
      <span class="grow"></span>
      <span class="muted">${will} adım koşacak${plan.length - will ? ` · ${plan.length - will} adım bu girdiye uymuyor` : ""}</span>
    </div>
    <div class="pr-prog" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"
      aria-label="Koşu ilerlemesi"><i style="width:${pct}%"></i></div>`;
}
function prSteps() {
  const plan = {}; for (const p of prPlan()) plan[p.step] = p;
  return PRX.pack.steps.map((st, i) => prRow(st, plan[st.id], i)).join("");
}
function prRow(st, plan, i) {
  const r = PRX.runs[st.id], skip = plan && !plan.run;
  const open = !!PRX.open[st.id];
  return `<article class="pr-step ${skip ? "skip" : ""} ${r ? r.state : ""}" data-prstep="${esc(st.id)}" id="pr-row-${esc(st.id)}">
    <div class="pr-rowhead">
      <span class="pr-no">${i + 1}</span>
      <div class="pr-what"><b>${esc(prToolLabel(st.tool))}</b>
        <span class="muted">${esc(prRowSrc(st, r))}${
          Object.keys(st.params || {}).length ? " · " + esc(Object.entries(st.params).map(([k, v]) => `${k}=${v}`).join(", ")) : ""}</span></div>
      ${st.scenario ? `<span class="chip warn" title="Bilerek bozuk ya da uyumsuz girdi">senaryo</span>` : ""}
      ${prChip(st, r, skip)}
      <button class="btn ghost sm pr-more" data-prmore="${esc(st.id)}" aria-expanded="${open}">${open ? "Gizle" : "Ayrıntı"}</button>
    </div>
    ${skip ? `<p class="pr-skip muted">${esc(prSkipText(plan.reason))}</p>` : ""}
    ${open ? prDetail(st, r) : ""}
  </article>`;
}
function prChip(st, r, skip) {
  if (skip) return `<span class="chip">atlandı</span>`;
  if (!r) return `<span class="chip">koşmadı</span>`;
  if (r.state === "queued") return `<span class="chip">sırada</span>`;
  if (r.state === "running") return `<span class="chip run">çalışıyor…</span>`;
  if (r.state === "error") return `<span class="chip err" title="${esc(r.err)}">istek hatası</span>`;
  const o = r.out, st2 = PR_STATUS[o.status] || o.status;
  const w = (o.warnings || []).length ? `<span class="chip warn">${o.warnings.length} uyarı</span>` : "";
  const v = o.check ? `<span class="chip ${o.check.verdict === "pass" ? "ok" : "err"}">${o.check.verdict === "pass"
    ? `kayıtla aynı · ${o.check.checked} değer` : `ayrıldı: ${esc(o.check.failed.map(prFieldLabel).join(", "))}`}</span>` : "";
  return `<span class="chip ${o.status === "done" ? "ok" : "err"}">${esc(st2)}</span>${w}${v}
    ${o.runtime_s != null ? `<span class="muted pr-t">${fmt(o.runtime_s, 2)} s</span>` : ""}`;
}
function prDetail(st, r) {
  if (!r || r.state === "queued" || r.state === "running") {
    return `<div class="pr-detail"><p class="muted">Adım: <code>${esc(st.id)}</code> · araç <code>${esc(st.tool)}</code> ·
      örnek <code>${esc(st.example)}</code>. ${r ? "Koşuyor…" : "Henüz koşmadı."}</p></div>`;
  }
  if (r.state === "error") return `<div class="pr-detail"><p class="err">${esc(r.err)}</p></div>`;
  const o = r.out;
  return `<div class="pr-detail">
    <p class="muted">araç <code>${esc(o.tool)}</code> · girdi ${esc(o.input.mode === "pack" ? `paket örneği ${o.input.example}`
      : o.input.mode === "example" ? `örnek ${o.input.example}` : "kendi dizim")}${
      o.input.substituted && o.input.substituted.length ? ` (değiştirilen girdi: ${esc(o.input.substituted.map(n => PR_INPUT[n] || n).join(", "))})` : ""}
      ${o.job_id ? ` · iş <code>${esc(o.job_id)}</code> · yapılandırma <code>${esc(String(o.config_hash || "").slice(0, 12))}…</code>` : " · iş başlatılmadı: girdi önce geri çevrildi"}</p>
    ${o.error ? `<p class="${o.status === "rejected" && o.check && o.check.verdict === "pass" ? "muted" : "err"}">Mesaj: ${esc(trMsg(o.error))}</p>` : ""}
    ${(o.warnings || []).length ? `<ul class="pr-warns">${o.warnings.map(w => `<li>${esc(trMsg(w))}</li>`).join("")}</ul>` : ""}
    ${o.check ? prCheckTable(o.check) : prActualTable(o)}
    <div class="pr-links">
      <button class="btn ghost sm" data-propen="${esc(st.id)}">Girdiyi tezgâhta aç</button>
      ${o.job_id ? `<a class="btn ghost sm" href="/api/jobs/${esc(o.job_id)}/export/json" target="_blank" rel="noopener">İş kaydı (JSON)</a>
        <a class="btn ghost sm" href="/api/jobs/${esc(o.job_id)}/evidence" target="_blank" rel="noopener">Kanıt kaydı</a>` : ""}
    </div>
  </div>`;
}
function prCheckTable(c) {
  const rows = [...c.rows].sort((a, b) => (a.ok === b.ok ? 0 : a.ok ? 1 : -1));
  const shown = rows.slice(0, PR_MAX_ROWS);
  return `<table class="pv-tab pr-tbl"><caption>Beklenen ile gelen değerler (tolerans ${c.tolerance})</caption>
    <thead><tr><th>Alan</th><th>Kayıt</th><th>Beklenen</th><th>Gelen</th><th>Fark</th></tr></thead>
    <tbody>${shown.map(r => `<tr class="${r.ok ? "" : "bad"}"><td>${esc(prFieldLabel(r.field))}</td><td class="muted">${esc(r.record || "")}</td>
      <td>${esc(prNum(r.expected))}</td><td>${esc(prNum(r.actual))}</td>
      <td>${r.ok ? "–" : esc(r.delta !== undefined ? prNum(r.delta) : "farklı")}</td></tr>`).join("")}</tbody>
    ${rows.length > shown.length ? `<tfoot><tr><td colspan="5" class="muted">+${rows.length - shown.length} değer daha karşılaştırıldı (hepsi uyuştu).</td></tr></tfoot>` : ""}
  </table>`;
}
function prActualTable(o) {
  const res = o.results;
  if (!res) return `<p class="muted">Sonuç üretilmedi.</p>`;
  if (Array.isArray(res) && res.length && typeof res[0] === "object") {
    // an alignment carries its whole text in one field: those get a block of their own, not a table cell
    const keys = Object.keys(res[0]);
    const long = keys.filter(c => res.some(r => typeof r[c] === "string" && r[c].length > PR_LONG));
    const cols = keys.filter(c => !long.includes(c));
    return `<table class="pv-tab pr-tbl"><caption>Sonuç (karşılaştırma yok: kendi girdiniz)</caption>
      <thead><tr>${cols.map(c => `<th>${esc(prFieldLabel(c))}</th>`).join("")}</tr></thead>
      <tbody>${res.slice(0, PR_MAX_ROWS).map(r => `<tr>${cols.map(c => `<td>${esc(prNum(r[c]))}</td>`).join("")}</tr>`).join("")}</tbody></table>
      ${long.map(c => res.map(r => r[c] ? `<details class="pr-long"><summary>${esc(prFieldLabel(c))}</summary><pre class="pr-json">${esc(String(r[c]))}</pre></details>` : "").join("")).join("")}`;
  }
  if (res && typeof res === "object" && Array.isArray(res.sections)) {
    return `<p>Tarama bölümleri: ${res.sections.map(s => esc(typeof s === "string" ? s : s.title)).join(" · ")}</p>`;
  }
  return `<pre class="pr-json">${esc(JSON.stringify(res, null, 1).slice(0, 4000))}</pre>`;
}
function prFoot() {
  const t = prTally(), will = prPlan().filter(p => p.run).length;
  if (!t.ran && !t.errored) return `<p class="muted">Hazır: ${will} adım koşacak. “Tümünü koştur” hepsini sırayla çalıştırır; “Tek adım” sıradakini.</p>`;
  const bits = [`${t.ran}/${will} adım koştu`];
  if (t.compared) bits.push(t.failed ? `${t.failed} adım kayıtlı değerlerden ayrıldı` : `${t.passed} adım kayıtlı değerleri birebir yeniden üretti`);
  if (t.warned) bits.push(`${t.warned} adımda uyarı`);
  if (t.errored) bits.push(`${t.errored} istek hatası`);
  bits.push(`toplam ${fmt(t.runtime, 2)} s`);
  return `<p class="${t.failed || t.errored ? "err" : "ok"}">${esc(bits.join(" · "))}</p>
    <p class="muted">Girdi: ${esc(PRX.ranAs || prSourceText())}</p>
    <button class="btn ghost sm" id="pr-dl" ${t.ran ? "" : "disabled"}>Koşu özetini indir (JSON)</button>`;
}

/* ---------------------------------------------------------------- partial repaint (a long run must not flicker) */
function prPaintSteps() { const el = $("#pr-steps"); if (el && PRX.pack) { el.innerHTML = prSteps(); prBindSteps(); } }
function prPaintRow(id) {
  if (!PRX.pack) return;
  const el = $("#pr-row-" + id); if (!el) return prPaintSteps();
  const plan = prPlan().find(p => p.step === id), i = PRX.pack.steps.findIndex(s => s.id === id);
  el.outerHTML = prRow(prStep(id), plan, i);
  prBindSteps();
}
// repainted whenever the lock changes, so the form on the screen really is the one that is locked
function prPaintSrc() { const el = $("#pr-src"); if (el) { el.innerHTML = prSourceForm(); prBindSrc(); } }
function prPaintBar() { const el = $("#pr-bar"); if (el) { el.innerHTML = prBar(); prBindBar(); } }
function prPaintFoot() { const el = $("#pr-foot"); if (el) { el.innerHTML = prFoot(); prBindFoot(); } }

/* ---------------------------------------------------------------- binding */
function prBind() {
  $$("[data-prpack]").forEach(b => b.onclick = () => openProtocol(b.dataset.prpack));
  prBindSrc(); prBindBar(); prBindSteps(); prBindFoot();
}
function prBindSrc() {
  // every source change is refused while a report is on the screen (prLocked), so results and the
  // summary always describe the one input they were made with
  $$('input[name="pr-src"]').forEach(r => r.onchange = () => {
    if (prLocked()) return renderProtocol();
    PR.src.mode = r.value; prSave(); PRX.open = {}; renderProtocol();
  });
  $("#pr-ex") && ($("#pr-ex").onchange = e => {
    if (prLocked()) return renderProtocol();
    PR.src.example = e.target.value; prSave(); renderProtocol();
  });
  const ta = $("#pr-text");
  if (ta) ta.oninput = () => {
    if (prLocked()) { ta.value = prText(); return; }
    prSetText(ta.value);
    const stEl = $("#pr-src-txt");
    if (stEl) stEl.textContent = prSourceText();
    prPaintBar(); prPaintSteps(); prPaintFoot();
  };
  const fi = $("#pr-fi");
  if (fi) fi.onchange = e => {
    const f = e.target.files[0]; if (!f || prLocked()) return;
    f.text().then(t => { prSetText(t); renderProtocol(); toast(`${f.name} okundu.`); })
      .catch(err => toast("Dosya okunamadı: " + err.message));
  };
}
function prBindBar() {
  $("#pr-all") && ($("#pr-all").onclick = () => prRun(false));
  $("#pr-next") && ($("#pr-next").onclick = () => prRun(true));
  $("#pr-stop") && ($("#pr-stop").onclick = () => { PRX.stop = true; toast("Sıradaki adımlar koşturulmayacak; başlamış adım bitiyor."); });
  $("#pr-reset") && ($("#pr-reset").onclick = prReset);
}
function prBindSteps() {
  $$("[data-prmore]").forEach(b => b.onclick = () => {
    const id = b.dataset.prmore; PRX.open[id] = !PRX.open[id]; prPaintRow(id);
  });
  $$("[data-propen]").forEach(b => b.onclick = () => prOpenInBench(b.dataset.propen));
}
function prBindFoot() { $("#pr-dl") && ($("#pr-dl").onclick = prDownload); }

function prOpenInBench(id) {
  const st = prStep(id), r = PRX.runs[id];
  const mode = r && r.state === "done" ? r.out.input.mode : (PRX.frozen ? PRX.frozen.mode : PR.src.mode);
  if (mode === "doc" && (!r || r.state !== "done") && doc()) {
    S.view = "workbench"; save(); render(); return;
  }
  let text = "", label = "";
  if (mode === "text" || mode === "doc") {
    text = (PRX.frozen ? PRX.frozen.body : prBody()).text || "";
    label = mode === "doc" && doc() ? `belge: ${doc().name}` : "protokol girdisi";
  } else {
    const eid = (r && r.state === "done" ? r.out.input.example : null) || (mode === "example" ? PR.src.example : st.example);
    const e = EXAMPLES[eid]; if (!e) return toast("Örnek bulunamadı.");
    text = e.inputs.sequence || e.inputs.asequence || Object.values(e.inputs)[0];
    label = "örnek: " + e.label;
  }
  try { openFasta(text, label); S.view = "workbench"; save(); render(); }
  catch (e) { toast("Tezgâhta açılamadı: " + e.message + " (bu girdi bilerek bozuk olabilir)"); }
}
function prDownload() {
  const t = prTally();
  const out = {
    protocol: PRX.pack.id, title: PRX.pack.title, engine: PRX.pack.engine,
    source: PRX.pack.source, source_sha256: PRX.pack.source_sha256, tolerance: PRX.pack.tolerance,
    // the input the steps actually ran on, not whatever the form says now
    input: PRX.ranAs || prSourceText(),
    compared: PRX.frozen ? !Object.keys(PRX.frozen.body).length : PR.src.mode === "pack",
    run_at: new Date().toISOString(),
    summary: { planned: prPlan().filter(p => p.run).length, ran: t.ran, compared: t.compared, passed: t.passed,
               failed: t.failed, warned: t.warned, request_errors: t.errored, runtime_s: +t.runtime.toFixed(3) },
    steps: PRX.pack.steps.filter(s => PRX.runs[s.id]).map(s => {
      const r = PRX.runs[s.id];
      if (r.state !== "done") return { step: s.id, tool: s.tool, state: r.state, error: r.err || null };
      const o = r.out;
      return { step: s.id, tool: s.tool, params: s.params, scenario: s.scenario, input: o.input,
               status: o.status, error: o.error || null, warnings: o.warnings || [], job_id: o.job_id || null,
               config_hash: o.config_hash || null, runtime_s: o.runtime_s ?? null,
               verdict: o.check ? o.check.verdict : null, checked: o.check ? o.check.checked : null,
               failed_fields: o.check ? o.check.failed : null };
    }),
  };
  const day = new Date().toISOString().slice(0, 10);
  download(`localbench-protokol-${PRX.pack.id}-${day}.json`, JSON.stringify(out, null, 1), "application/json");
}

/* ---------------------------------------------------------------- command palette (app.js) */
function protocolCommands() {
  return [
    { l: "Protokol — uygulamayı sına (paketin kendi örnekleriyle)", run: () => { if (!prUseSource("pack")) return; openProtocol("referans"); } },
    { l: "Protokol — aynı adımları tezgâhtaki belgede koştur", off: doc() ? null : "belge yok",
      run: () => { if (!prUseSource("doc")) return; openProtocol("referans"); } },
    { l: "Protokol — Restriksiyon Klonlama (tezgâh)", run: () => openProtocol("klonlama_kesim_ligasyon") },
    { l: "Protokol — E. coli Transformasyon (tezgâh)", run: () => openProtocol("ecoli_transformasyon") },
    { l: "Protokol — Plazmit Miniprep (tezgâh)", run: () => openProtocol("plazmit_miniprep") },
    { l: "Protokol — Agaroz Jel & Yüzde Seçimi (tezgâh)", run: () => openProtocol("agaroz_jel") },
    { l: "Protokol — TAE / TBE Tampon Tarifleri (tezgâh)", run: () => openProtocol("tampon_tarifleri") },
  ];
}
