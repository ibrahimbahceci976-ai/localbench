/* LocalBench "Neden?" drawer: a local language model points at the lines of one evidence card.

   What this panel is allowed to show:
     - Only lines of the card itself. The model answers with claim ids; the server renders each selected id as
       that card line, verbatim, and this module prints those lines beside the id they came from. No sentence
       here is written by the model, so none of them can carry an invented number, unit or verdict.
     - Refused entries carry no text at all, because there is none: the only thing the model can get wrong is an
       id the card does not have, and that id plus the reason is what gets shown.
     - Every citation chip is a real claim id of that card ([R1], [W2], [V1]...). Hovering a chip shows the
       claim line itself, so a reader can check the answer against the card without leaving the panel.
     - When no local model answers, the panel says which reason the connector reported and how to start one.
       It is a drawer with an explanation, never a blank box and never a silent failure.

   The model is never a source of facts here: it selects rows of a card the engine already computed. No Tm, no
   GC value and no verdict in this file comes from the model; they come from the job.

   One answer belongs to one request. WHYX.seq is bumped for every request and for every whyOpen/whyClose, and a
   reply whose sequence or job no longer matches is dropped: the review reproduced an answer for job A being
   printed into job B's drawer, which on a 20-180 s wait is ordinary use, not an edge case.

   Pure helpers (whyReasonText, whyProblemText, whySegments, whyCiteTitle, whyAccepts) are tested in node:
   tests/test_why_panel.py. */
const WHYX = { open: false, busy: false, job: null, tool: null, q: "neden", out: null, err: null, status: null,
               seq: 0, pending: null, ctrl: null };

/* ---------------------------------------------------------------- pure helpers */
/* Why the assistant is unavailable, in the user's words plus the one action that fixes it. The reasons are
   engine/localbench/ai/connector.py AIError.reason; an unknown reason is shown as itself, never swallowed. */
function whyReasonText(reason) {
  const map = {
    not_configured: "Yerel model yapılandırılmamış (config/ai.json).",
    disabled: "Yerel yapay zekâ katmanı config/ai.json içinde kapalı.",
    not_running: "Bu makinede çalışan bir yerel model sunucusu yok. Bir terminalde “ollama serve” çalıştırın.",
    model_missing: "Sunucu çalışıyor ama istenen model kurulu değil. “ollama pull <model>” ile indirin.",
    remote_model: "Yapılandırılan model adı bu makinede değil, barındırılan bir modeli gösteriyor; reddedildi.",
    timeout: "Model süre sınırı içinde yanıt vermedi. Daha küçük bir profil seçin ya da süreyi artırın.",
    bad_response: "Sunucu beklenen biçimde yanıt vermedi.",
    refused: "Yapılandırılan adres bu makinede değil. Bağlayıcı yalnız 127.0.0.1 ile konuşur ve yönlendirme izlemez.",
    tool_not_allowed: "“Neden?” şimdilik yalnız primer araçlarının kanıt kartlarını açıklar."
  };
  return map[reason] || ("Yerel model kullanılamıyor (" + String(reason || "bilinmeyen sebep") + ").");
}
/* Why an entry was refused. These codes are produced by why.segment_problems on the server, not guessed here. */
function whyProblemText(code) {
  const c = String(code || ""), head = c.split(":")[0], rest = c.slice(head.length + 1);
  if (head === "no_citation") return "kanıt kimliği yok";
  if (head === "unknown_citation") return "model kartta olmayan bir satır gösterdi: " + rest;
  if (head === "too_many_citations") return "model " + rest + " satır seçti, ilk " + WHY_MAX_SELECTED + " tanesi alındı";
  if (head === "empty_claim") return "kanıt satırı boş";
  if (head === "number_not_in_evidence") return "kanıtta geçmeyen sayı: " + rest;
  if (head === "number_word_not_in_evidence") return "yazıyla yazılmış, kanıtta geçmeyen sayı: " + rest;
  if (head === "number_without_citation") return "atıfsız sayı";
  if (head === "verdict_not_in_evidence") return "kanıtta olmayan yargı: " + rest;
  if (head === "verification_not_in_evidence") return "kartın doğrulama satırıyla çelişiyor: " + rest;
  return c;
}
const WHY_MAX_SELECTED = 4;   /* why.MAX_SELECTED; only used to word the message above */
/* The claim line a chip stands for, for its tooltip. An id the card does not have is said so, not hidden. */
function whyCiteTitle(id, claims) {
  const c = (claims || []).find(x => x.id === id);
  if (!c) return id + ": bu kimlik kartta yok";
  return c.text + (c.subject ? " — " + c.subject : "");
}
/* Kept lines first, then the refused ones: a reader sees the answer, then what was taken out of it. */
function whySegments(out) {
  const segs = (out && out.segments) || [];
  return { kept: segs.filter(s => s.kept), dropped: segs.filter(s => !s.kept) };
}
/* Does this reply still belong on screen? A reply is accepted only while the drawer is open on the same job and
   no newer request has been started. Without this an answer to job A landed in job B's drawer. */
function whyAccepts(state, req) {
  return !!(state && req && state.open && req.seq === state.seq && req.job === state.job);
}

/* ---------------------------------------------------------------- data */
async function whyStatus() {
  try { WHYX.status = await api("/api/ai/status"); } catch (e) { WHYX.status = { available: false, reason: "not_running", message: e.message }; }
}
async function whyAsk() {
  if (!WHYX.job) return;
  if (WHYX.status && (WHYX.status.enabled === false || !WHYX.status.available)) return;  /* off means off */
  if (WHYX.ctrl) { try { WHYX.ctrl.abort(); } catch (e) { /* already gone */ } }
  const ctrl = (typeof AbortController === "function") ? new AbortController() : null;
  const req = { seq: ++WHYX.seq, job: WHYX.job, q: WHYX.q };
  WHYX.pending = req; WHYX.ctrl = ctrl;
  WHYX.busy = true; WHYX.err = null; WHYX.out = null;
  whyRender();
  let err = null, out = null;
  try {
    const r = await fetch("/api/why", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_id: req.job, question: req.q }), signal: ctrl ? ctrl.signal : undefined });
    const data = await r.json().catch(() => ({}));
    if (r.status === 503 || (data && data.status === "unavailable")) {
      err = { reason: data.reason || "not_running", message: data.message || "" };
    } else if (!r.ok) {
      err = { reason: data.reason || data.error || "bad_response", message: trMsg(data.error || r.statusText) };
    } else {
      out = data;
    }
  } catch (e) {
    if (e && e.name === "AbortError") return;                 /* superseded: the newer request renders */
    err = { reason: "not_running", message: e.message };
  }
  if (!whyAccepts(WHYX, req)) return;                         /* another job's drawer is open now: drop it */
  WHYX.err = err; WHYX.out = out; WHYX.busy = false; WHYX.pending = null; WHYX.ctrl = null;
  whyRender();
}
async function whyOpen(jobId, tool) {
  if (WHYX.ctrl) { try { WHYX.ctrl.abort(); } catch (e) { /* already gone */ } }
  WHYX.seq += 1; WHYX.pending = null; WHYX.ctrl = null; WHYX.busy = false;
  WHYX.open = true; WHYX.job = jobId; WHYX.tool = tool || null; WHYX.out = null; WHYX.err = null;
  whyRender();
  if (!WHYX.status) { await whyStatus(); whyRender(); }
  if (WHYX.status && WHYX.status.available) whyAsk();
}
function whyClose() {
  if (WHYX.ctrl) { try { WHYX.ctrl.abort(); } catch (e) { /* already gone */ } }
  WHYX.seq += 1; WHYX.pending = null; WHYX.ctrl = null; WHYX.busy = false; WHYX.open = false;
  whyRender();
}

/* ---------------------------------------------------------------- panel */
const WHY_QUESTIONS = [["neden", "Bu sonuç ne anlatıyor?"], ["guven", "Ne kadar güvenilir?"],
                       ["eksik", "Neyi ölçmüyor?"]];
function whyHost() {
  let el = document.getElementById("why-drawer");
  if (!el) { el = document.createElement("div"); el.id = "why-drawer"; document.body.appendChild(el); }
  return el;
}
function whyEnabled() {
  const st = WHYX.status;
  return !!(st && st.available && st.enabled !== false);
}
function whyBody() {
  const st = WHYX.status || {};
  if ((!st.available || WHYX.err) && !WHYX.out && !WHYX.busy) {
    const reason = (WHYX.err && WHYX.err.reason) || st.reason || "not_configured";
    const detail = (WHYX.err && WHYX.err.message) || st.message;   /* a live error outranks an older status */
    const pr = st.profile || {}, hw = st.hardware || {};
    return `<div class="why-off" role="status">
      <p><strong>${esc(whyReasonText(reason))}</strong></p>
      ${detail ? `<p class="muted mono why-detail">${esc(detail)}</p>` : ""}
      ${pr.model ? `<p class="muted">Beklenen profil: <span class="mono">${esc(pr.model)}</span>${pr.download_gb ? ` · ${esc(pr.download_gb)} GB indirme` : ""}${pr.ram_required_gb ? ` · ${esc(pr.ram_required_gb)} GB RAM ister` : ""}</p>` : ""}
      ${hw.cpu_count ? `<p class="muted">Bu makine: ${esc(hw.cpu_count)} çekirdek${hw.ram_gb ? ` · ${esc(hw.ram_gb)} GB RAM` : ""} · yalnız CPU</p>` : ""}
      <p class="muted">Kanıt kartı modelsiz de okunabilir: sağdaki “Kanıt” bağlantısı sayıların kendisini gösterir.
        Bu açıklayıcı yalnız kartın hangi satırlarının soruyu cevapladığını işaretler, karta bir şey eklemez.</p></div>`;
  }
  if (WHYX.busy) {
    return `<div class="why-wait" role="status"><p>Yerel model kanıt kartını okuyor…</p>
      <p class="muted">4 çekirdekli bir CPU'da bu onlarca saniye sürebilir; model bu makinede çalışıyor,
        hiçbir veri dışarı çıkmıyor.</p></div>`;
  }
  const out = WHYX.out;
  if (!out) return `<div class="why-wait"><p class="muted">Soruyu seçin, açıklayıcı kanıt kartını okusun.</p></div>`;
  if (out.status === "unsupported") {
    return `<div class="why-off" role="status"><p><strong>${esc(whyReasonText(out.reason))}</strong></p>
      <p class="muted mono why-detail">${esc(out.message || "")}</p></div>`;
  }
  const { kept, dropped } = whySegments(out);
  const claims = out.claims || [];
  let head = "";
  if (out.status === "no_evidence") {
    head = `<p class="why-none"><strong>KANIT YOK</strong></p>
      <p class="muted">Model, bu sorunun yanıtının kanıt kartında bulunmadığını bildirdi. Kartta olmayan bir
        şey burada uydurulmaz.</p>`;
  } else if (out.status === "refused" || !kept.length) {
    head = `<p class="why-none"><strong>Model hiçbir kanıt satırı göstermedi.</strong></p>
      <p class="muted">Gösterdiği kimlikler bu kartta yok, bu yüzden hiçbiri gösterilmiyor. Kartın kendisi
        aşağıda duruyor.</p>`;
  }
  return `${head}
    ${kept.length ? `<div class="why-answer">${kept.map(s =>
      `<p class="why-seg"><span class="why-cite" title="${esc(whyCiteTitle(s.citations[0], claims))}">${esc(s.citations[0])}</span>
        <span class="mono">${esc(s.text)}</span>${s.subject ? ` <span class="muted">— ${esc(s.subject)}</span>` : ""}</p>`).join("")}</div>` : ""}
    ${dropped.length ? `<details class="why-drop"><summary>${esc(dropped.length)} satır gösterilmedi</summary>
      <ul>${dropped.map(s =>
      `<li><span class="why-drop-why">${esc((s.problems || []).map(whyProblemText).join("; "))}</span></li>`).join("")}</ul></details>` : ""}
    <p class="muted why-meta">${esc(out.model || "")}${out.latency_s != null ? ` · ${esc(out.latency_s)} s` : ""}
      · ${esc(out.kept || 0)} kanıt satırı gösterildi, ${esc(out.dropped || 0)} gösterilmedi
      · kanıt <span class="mono">${esc((out.evidence_id || "").slice(0, 12))}</span></p>
    <details class="why-claims"><summary>Modelin gördüğü kanıt satırları (${esc(claims.length)})</summary>
      <ul class="mono">${claims.map(c => `<li><span class="why-cite">${esc(c.id)}</span> ${esc(c.text)}${c.subject ? esc(" — " + c.subject) : ""}</li>`).join("")}</ul>
    </details>`;
}
function whyRender() {
  const host = whyHost();
  if (!WHYX.open) { host.innerHTML = ""; return; }
  const off = !whyEnabled();
  host.innerHTML = `<aside class="why-drawer" role="complementary" aria-label="Neden? açıklayıcısı">
    <div class="why-head">
      <h3>Neden?</h3>
      <button class="btn ghost sm" id="why-x" aria-label="Kapat">✕</button>
    </div>
    <p class="muted why-sub">Yerel model yalnız bu işin kanıt kartını okur ve soruya cevap veren satırları
      seçer. Gösterilen satırlar kartın kendi satırlarıdır; cümleleri model yazmaz.</p>
    <div class="why-qs" role="group" aria-label="Soru">
      ${WHY_QUESTIONS.map(([k, label]) => `<button class="btn ghost sm${WHYX.q === k ? " on" : ""}"
        data-why-q="${esc(k)}" ${WHYX.busy || off ? "disabled" : ""}>${esc(label)}</button>`).join("")}
    </div>
    <div class="why-body">${whyBody()}</div>
  </aside>`;
  if ($("#why-x")) $("#why-x").onclick = () => whyClose();
  host.querySelectorAll("[data-why-q]").forEach(b => {
    b.onclick = () => {
      if (b.disabled || !whyEnabled()) return;       /* a disabled button must not reach the model */
      WHYX.q = b.getAttribute("data-why-q");
      whyAsk();
    };
  });
}
