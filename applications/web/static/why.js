/* LocalBench "Neden?" drawer: which lines of one evidence card answer a question.

   The three buttons here are answered by a rule over the card's own structure (why.RULE_KINDS) and never reach
   the model: measurement found the 3B model losing two of the three outright, and this panel then told the
   reader the card held no such information, which was false. So these answers are deterministic, instant and
   work whether or not a model server is running. The model arm stays for free-text questions, which this panel
   does not offer yet -- so as the interface stands today, nothing here calls a model at all.

   A rule answer shows every row it selected, and for "Bu sonuç ne anlatıyor?" the warning rows come first: the
   cap that keeps a model from handing back the whole card was cutting the rule answer to the first four result
   rows, which on the problematic example pair meant four forward-primer numbers and not one of its warnings.

   What this panel is allowed to show:
     - Only lines of the card itself. A selection (by rule, or by the model in the free-text arm) is rendered by
       the server as that card line, verbatim, and this module prints those lines beside the id they came from.
       No sentence here is written by a model, so none of them can carry an invented number, unit or verdict.
     - Refused entries carry no text at all, because there is none: the only thing a selection can get wrong is
       an id the card does not have, and that id plus the reason is what gets shown.
     - Never a message from the model server. Failures are mapped to the fixed Turkish sentences in
       whyReasonText; an HTTP body is not put on the screen.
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
    tool_not_allowed: "“Neden?” şimdilik yalnız primer araçlarının kanıt kartlarını açıklar.",
    job_not_found: "Bu iş artık bellekte değil; paneli kapatıp işi yeniden çalıştırın.",
    job_not_finished: "İş henüz bitmedi; bitince kanıt kartı okunabilir.",
    bad_question: "Bu soru anahtarı tanınmıyor; paneldeki üç sorudan birini seçin.",
    server_error: "Sunucu bu soruyu yanıtlayamadı. Ayrıntı sunucu günlüğünde."
  };
  return map[reason] || ("Yerel model kullanılamıyor (" + String(reason || "bilinmeyen sebep") + ").");
}
/* Why an entry was refused. These codes are produced by why.segment_problems on the server, not guessed here. */
function whyProblemText(code) {
  const c = String(code || ""), head = c.split(":")[0], rest = c.slice(head.length + 1);
  if (head === "no_citation") return "kanıt kimliği yok";
  if (head === "unknown_citation") return "model kartta olmayan bir satır gösterdi: " + rest;
  if (head === "too_many_citations") return "bir cümle " + rest + " satıra yaslanıyor";
  /* The card *has* these rows; the answer is capped at MAX_SELECTED of them. Reported as a cap, not as a
     missing row -- the second review found exactly this mislabelled in the measurement report. The cap only
     applies to the model arm: a rule answer shows every row it selected (why.select_by_rule). */
  if (head === "over_limit") return "kartta " + rest + " ilgili satır var, ilk " + WHY_MAX_SELECTED + " tanesi gösterildi";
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
/* An HTTP failure as one of whyReasonText's codes. The server's own wording is never passed through: its body
   may quote the model server, and that text has no business on this panel. */
function whyHttpReason(status, data) {
  const known = { job_not_found: 1, job_not_finished: 1, tool_not_allowed: 1, bad_question: 1 };
  if (data && known[data.reason]) return data.reason;
  if (status === 404) return "job_not_found";
  if (status === 409) return "job_not_finished";
  /* A 400 without a reason is no longer read as "unsupported tool": the other 400 this endpoint can answer is
     an unknown question key, and that sentence was then simply false. The server names the reason itself now
     (tool_not_allowed / bad_question) and the unnamed case falls through to the neutral one. */
  return "server_error";
}

/* ---------------------------------------------------------------- data */
/* probe=false asks the server for the configuration only, without a connection attempt to the model server.
   That is what the panel reads before its first question: a rule answer needs no model, and with no server
   listening the probe costs about two seconds, which is what the reader waited for an answer the card already
   held. The probed status follows in the background and only words the note at the bottom. */
async function whyStatus(probe) {
  const url = (probe === false) ? "/api/ai/status?probe=0" : "/api/ai/status";
  try { WHYX.status = await api(url); } catch (e) { WHYX.status = { available: false, reason: "not_running" }; }
}
async function whyAsk() {
  if (!WHYX.job) return;
  /* Off means off (config/ai.json enabled:false). Availability of a *model server* is deliberately not checked:
     the three questions are answered from the card by rule, so they work with no model running. The first fix
     for the A/B race gated this on a status snapshot, which made the drawer stay locked after the user started
     the server the panel itself had told them to start -- a regression the second review reproduced. */
  if (WHYX.status && WHYX.status.enabled === false) return;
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
    /* Only the reason code is kept. The message beside it comes from the model server or from an exception and
       is not shown: whyReasonText maps the code to a fixed Turkish sentence, and an unmapped code is shown as
       the code itself. A 500 body never reaches the screen. */
    if (r.status === 503 || (data && data.status === "unavailable")) {
      err = { reason: data.reason || "not_running" };
    } else if (!r.ok) {
      err = { reason: whyHttpReason(r.status, data) };
    } else {
      out = data;
    }
  } catch (e) {
    if (e && e.name === "AbortError") return;                 /* superseded: the newer request renders */
    err = { reason: "not_running" };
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
  /* Asked again on every open, not once per page: the machine state behind it changes while the drawer is
     closed (the user starts "ollama serve", edits config/ai.json), and a stale snapshot is what locked the
     drawer in 64c9778. It only words the status note now; the answer itself does not depend on it -- so the
     unprobed configuration is what the question waits for, and the probe runs after the question was asked. */
  const seq = WHYX.seq;
  await whyStatus(false);
  /* The drawer may have been closed, or reopened on another job, while even that was in flight: a late status
     must not start a request or overwrite what is on screen now. */
  if (!WHYX.open || WHYX.seq !== seq || WHYX.job !== jobId) return;
  whyRender();
  whyAsk();
  whyStatus(true).then(() => whyProbeDone(jobId));
}
/* What the late probe learns (`available`, `reason`) only words the note shown when there is *no* answer. A
   redraw replaces the whole drawer, so it would close an opened "Kartın bütün kanıt satırları" list and throw
   the keyboard focus out of the drawer -- about two seconds after the reader started reading, with no server
   listening. So a drawer that already shows an answer is left exactly as it is. */
function whyProbeDone(jobId) {
  if (!WHYX.open || WHYX.job !== jobId) return;
  if (WHYX.out) return;                                       /* an answer is on screen: nothing to re-word */
  whyRender();
}
/* "Yeniden dene": re-read the status and ask again. The panel tells the reader to start a model server, so it
   owes them a way to act on that without reloading the page. */
async function whyRetry() {
  WHYX.err = null;
  const job = WHYX.job;
  await whyStatus(false);                        /* fresh config (the user may have switched the layer on) */
  if (!WHYX.open || WHYX.job !== job) return;
  whyRender();
  whyAsk();
  whyStatus(true).then(() => whyProbeDone(job));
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
/* Only the config switch can turn this panel off. Whether a model server answers is shown, not required: the
   three questions are answered from the card by rule. */
function whyEnabled() {
  const st = WHYX.status;
  return !!(st && st.enabled !== false);
}
function whyBody() {
  const st = WHYX.status || {};
  if ((st.enabled === false || WHYX.err) && !WHYX.out && !WHYX.busy) {
    const reason = (WHYX.err && WHYX.err.reason) || st.reason || "not_configured";
    const hw = st.hardware || {};
    return `<div class="why-off" role="status">
      <p><strong>${esc(whyReasonText(reason))}</strong></p>
      ${hw.cpu_count ? `<p class="muted">Bu makine: ${esc(hw.cpu_count)} çekirdek${hw.ram_gb ? ` · ${esc(hw.ram_gb)} GB RAM` : ""} · yalnız CPU</p>` : ""}
      <p class="muted">Kanıt kartı bu panel olmadan da okunabilir: sağdaki “Kanıt” bağlantısı sayıların
        kendisini gösterir. Bu panel yalnız kartın hangi satırlarının soruyu cevapladığını işaretler, karta bir
        şey eklemez.</p>
      <p><button class="btn ghost sm" id="why-retry">Yeniden dene</button></p></div>`;
  }
  if (WHYX.busy) {
    return `<div class="why-wait" role="status"><p>Kanıt kartı okunuyor…</p>
      <p class="muted">Soruya cevap veren satırlar kartın yapısından seçilir; hiçbir veri bu makineden
        çıkmaz.</p></div>`;
  }
  const out = WHYX.out;
  if (!out) return `<div class="why-wait"><p class="muted">Soruyu seçin, açıklayıcı kanıt kartını okusun.</p></div>`;
  if (out.status === "unsupported") {
    return `<div class="why-off" role="status"><p><strong>${esc(whyReasonText(out.reason))}</strong></p>
      <p class="muted mono why-detail">${esc(out.message || "")}</p></div>`;
  }
  const { kept, dropped } = whySegments(out);
  const claims = out.claims || [];
  const byRule = out.source !== "model";
  let head = "";
  if (out.status === "no_evidence") {
    head = `<p class="why-none"><strong>KANIT YOK</strong></p>
      <p class="muted">${byRule
        ? "Bu kartta bu soruya cevap veren bir satır yok. Kartta olmayan bir şey burada uydurulmaz."
        : "Model, bu sorunun yanıtının kanıt kartında bulunmadığını bildirdi; kartın kendisi aşağıda duruyor, oraya bakın."}</p>`;
  } else if (out.status === "refused" || !kept.length) {
    head = `<p class="why-none"><strong>Hiçbir kanıt satırı gösterilmedi.</strong></p>
      <p class="muted">${byRule
        ? "Bu soru için seçilecek satır bulunamadı."
        : "Modelin gösterdiği kimlikler bu kartta yok."} Kartın kendisi aşağıda duruyor.</p>`;
  }
  return `${head}
    ${kept.length ? `<div class="why-answer">${kept.map(s =>
      `<p class="why-seg"><span class="why-cite" title="${esc(whyCiteTitle(s.citations[0], claims))}">${esc(s.citations[0])}</span>
        <span class="mono">${esc(s.text)}</span>${s.subject ? ` <span class="muted">— ${esc(s.subject)}</span>` : ""}</p>`).join("")}</div>` : ""}
    ${dropped.length ? `<details class="why-drop"><summary>${esc(dropped.length)} satır gösterilmedi</summary>
      <ul>${dropped.map(s =>
      `<li><span class="why-drop-why">${esc((s.problems || []).map(whyProblemText).join("; "))}</span></li>`).join("")}</ul></details>` : ""}
    <p class="muted why-meta">${byRule ? "kartın yapısından seçildi (model kullanılmadı)"
        : `${esc(out.model || "")}${out.latency_s != null ? ` · ${esc(out.latency_s)} s` : ""}`}
      · ${esc(out.kept || 0)} kanıt satırı gösterildi, ${esc(out.dropped || 0)} gösterilmedi
      · kanıt <span class="mono">${esc((out.evidence_id || "").slice(0, 12))}</span></p>
    <details class="why-claims"><summary>Kartın bütün kanıt satırları (${esc(claims.length)})</summary>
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
    <p class="muted why-sub">Bu panel yalnız bu işin kanıt kartını okur ve soruya cevap veren satırları
      gösterir. Gösterilen satırlar kartın kendi satırlarıdır; cümleleri kimse yazmaz, kopyalanır.</p>
    <div class="why-qs" role="group" aria-label="Soru">
      ${WHY_QUESTIONS.map(([k, label]) => `<button class="btn ghost sm${WHYX.q === k ? " on" : ""}"
        data-why-q="${esc(k)}" ${WHYX.busy || off ? "disabled" : ""}>${esc(label)}</button>`).join("")}
    </div>
    <div class="why-body">${whyBody()}</div>
  </aside>`;
  if ($("#why-x")) $("#why-x").onclick = () => whyClose();
  if ($("#why-retry")) $("#why-retry").onclick = () => whyRetry();
  host.querySelectorAll("[data-why-q]").forEach(b => {
    b.onclick = () => {
      if (b.disabled || !whyEnabled()) return;       /* a disabled button must not reach the model */
      WHYX.q = b.getAttribute("data-why-q");
      whyAsk();
    };
  });
}
