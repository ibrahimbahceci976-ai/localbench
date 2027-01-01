"""The "Neden?" explainer: a local model may point at lines of an evidence card, and nothing else.

Standard library only.

The problem
-----------
A language model asked about a primer will happily invent a melting temperature, a thermodynamic rule or an
experimental verdict. In a tool whose whole point is that every number carries its provenance, that is not a
rough edge, it is a defect. So the model here is not a source of facts. It is an *index* into one document: the
``localbench.evidence`` card that the engine produced for one finished job.

Why the model no longer writes the sentences
--------------------------------------------
The first version let the model write prose and re-checked every sentence against the card. A review broke that
design with seven hand-written sentences that the check passed: "Bu değer bağımsız bir motorla doğrulandı [V1]"
on a card whose verification row says ``reference-only`` with zero checks run; "Tm değeri 20 °C'dir [R1]" where
the 20 came from the *subject* ("fwd (20 nt, forward)") and the real Tm is 54.32; a verdict with no number in it
at all. The real model did it too: asked about salt concentration it produced "na_mm = 50.0 — limit 50.0 mM
(advisory) [P4]", and the words "limit" and "advisory" are nowhere in the card. Checking free text for invented
*numbers* cannot catch invented *meaning*, and no word list closes that gap.

So the contract changed. The model's whole output is a list of claim ids:

    R1, R2

Whatever else it writes is ignored. The sentences the reader sees are then written **by this module, from the
card**: each one is the cited claim line, verbatim, beside the id it came from. A sentence that is a literal copy
of one card line cannot contain an invented number, an invented unit, an invented threshold or a verdict, and it
cannot contradict the verification row, because it *is* the card. The model's contribution is selection — which
of 14 or 31 rows answer this question — which is a real task, is useful, and is what validation/ai_eval scores.

The cost is honest and worth naming: the answer reads like the card and not like prose. That is the trade the
review asked for, and for a thesis tool the provenance is worth more than the fluency.

The three layers
----------------
1. **Only the card is sent.** ``build_prompt`` turns the card into a numbered list of claims — results (``R``),
   parameters (``P``), warnings (``W``), limitations (``L``), unknowns (``U``) and the verification verdict
   (``V1``) — and sends nothing else. No sequence, no file, no project, no web page, no chat history. The
   sequence itself is not in the prompt: the card identifies inputs by sha256 and length only.
2. **Only ids are read back.** ``select`` takes the ids out of the reply and throws the rest away. An id the card
   does not have is reported, not rendered; more than ``MAX_SELECTED`` ids are cut.
3. **Every rendered line is re-checked anyway.** ``compose`` runs each line it wrote through ``check``'s own
   rules before returning it — a second wall that should never fire, and a regression test if the renderer is
   ever changed. ``check`` is still the public sentence checker, still applied to free text, and the seven
   sentences above are now its refusal tests (tests/test_ai_why.py).

A dropped id is reported, not hidden: the interface shows how many the card did not have, which is the honest
outcome and also a measurement the evaluation set scores.

What this is not
----------------
There is no tool calling here, no multi-step agent and no laboratory context file; those are later items of
Phase 3.3. The scope is one button on the primer surface, over one finished job, with one local model.
"""
from __future__ import annotations

import re
from typing import Optional

from . import connector

# The surface this button is wired to. Enforced by the server as well: a card from another tool is refused
# rather than explained, because each tool's card needs its own prompt and its own evaluation set.
ALLOWED_TOOLS = ("native.primer", "native.primerqc")

# The prompt budget is a performance decision, measured: on the machine in use (4 physical cores / 8 threads,
# no accelerator) a 3B Q4 model writes a couple of tokens per second, so every claim line costs whole seconds.
# validation/ai_eval/REPORT.md carries the numbers these caps produce there.
MAX_CLAIM_CHARS = 140            # one claim line in the prompt; a long limitation is cut at a sentence end
MAX_RESULTS = 24                 # a primerqc card for two primers has 17; the cap is a guard, not a filter
MAX_WARNINGS = 4
MAX_LIMITATIONS = 2              # the card keeps all of them; the prompt carries the first few, shortened
MAX_UNKNOWNS = 2
MAX_CITATIONS_PER_CLAIM = 3      # one sentence leaning on the whole card would whitelist every number in it
MAX_SELECTED = 4                 # ids the answer may use; a model that lists the whole card is cut, not obeyed
# An id list is a handful of tokens. The old free-text contract needed 160 and often spent them all; this one
# needs a line. The cap is what stops a model that ignores the format and starts writing an essay.
MAX_ANSWER_TOKENS = 32
ANSWER_STOP: Optional[list] = None
MAX_ANSWER_CHARS = 4000
MAX_QUESTION_CHARS = 300
NO_EVIDENCE = "KANIT YOK"        # the exact string the model must answer when the card cannot answer

# The questions the reader picks are labels in the interface ("Ne kadar güvenilir?"); these are what goes to the
# model. They ask which *rows* answer the question, because that is all the model is asked to decide. They are
# deliberately not worded with the row letters ("R satırları"), which would make the task string matching
# instead of reading.
QUESTIONS = {
    "neden": "Bu işte hangi değerler ölçüldü? Ölçülen değerleri veren satırları seç.",
    "guven": "Sonucun başka bir uygulamayla doğrulanıp doğrulanmadığını hangi satır söylüyor?",
    "eksik": "Bu kartın neyi ölçmediğini, neyin belirsiz kaldığını hangi satırlar söylüyor?",
}
DEFAULT_QUESTION = "neden"

# Measured on the machine in use: a rule list alone made a 3B model answer "KANIT YOK" to every question,
# including the ones its own card answers. A worked example of the output shape fixed that, so the example is
# part of the contract, not decoration. Nothing here is trusted: select() keeps the ids and drops the rest.
SYSTEM_PROMPT = """Sen bir KANIT KARTI dizinleyicisisin. Cümle yazmazsın; soruya cevap veren satırların
kimliklerini seçersin.

Örnek kart:
[R1] tm_c = 59.83 °C — fwd (20 nt, forward)
[R2] gc_percent = 55.0 % — fwd (20 nt, forward)
[W1] forward_primer: 3' ucunda GC kenedi yok
[V1] doğrulama durumu = cross-checked; bu çalışmada 1 bağımsız kontrol çalıştı, 1 tanesi uyumlu

Örnek soru: Bu işte hangi değerler ölçüldü?
Örnek cevap: R1, R2

Örnek soru: Sonucun başka bir uygulamayla doğrulanıp doğrulanmadığını hangi satır söylüyor?
Örnek cevap: V1

Kurallar:
1. Yalnız kimlikleri yaz, virgülle ayır. Cümle, açıklama, sayı, birim veya başlık yazma.
2. En çok 4 kimlik seç; soruya en doğrudan cevap verenleri seç.
3. Yalnız yukarıdaki kartta gerçekten yazan kimlikleri yaz.
4. Kartta soruya cevap veren satır yoksa sadece şunu yaz: KANIT YOK"""


# ---------------------------------------------------------------- claims
def _short(text: str, limit: int = MAX_CLAIM_CHARS) -> str:
    """Cut a long claim at the first sentence end past half the limit, else hard-cut. Never mid-number."""
    t = " ".join(str(text).split())
    if len(t) <= limit:
        return t
    cut = t[:limit]
    m = list(re.finditer(r"(?<!\d)\.(?=\s|$)", cut))
    if m and m[-1].end() > limit // 2:
        return cut[:m[-1].end()]
    return cut.rstrip() + " …"


def _value_text(r: dict) -> str:
    v = r.get("value")
    if isinstance(v, bool):
        v = "evet" if v else "hayır"
    elif v is None:
        v = "yok (yapı bulunamadı)"
    unit = r.get("unit")
    return f"{v} {unit}".strip() if unit else str(v)


def claims(record: dict) -> list:
    """Numbered claim lines for one evidence card. The ids are what the model selects and a sentence cites.

    Result rows keep the engine's own names (``tm_c``, ``self_dimer_dg_kcal``) because those names are what the
    interface shows in its table, so a citation can be followed by eye.

    ``subject`` ("fwd (20 nt, forward)") is carried as its own field and is *not* part of ``text``. That split
    is the fix for one of the review's leaks: while the subject was inside the line, the 20 of "20 nt" counted
    as a number the line supports, and "Tm değeri 20 °C'dir [R1]" passed the check on a card whose Tm is 54.32.
    A result line now states its own measurement and nothing else; the interface shows the subject beside it.

    The verification row carries ``status``, ``ran`` and ``agree`` as fields as well, so a claim about being
    verified can be compared with the card structurally instead of by wording.
    """
    out: list = []
    for i, r in enumerate((record.get("results") or [])[:MAX_RESULTS], 1):
        out.append({"id": f"R{i}", "kind": "result", "text": _short(f"{r['name']} = {_value_text(r)}"),
                    "name": r["name"], "value": r.get("value"), "unit": r.get("unit"),
                    "subject": r.get("subject")})
    for i, (k, v) in enumerate(sorted((record.get("parameters") or {}).items()), 1):
        out.append({"id": f"P{i}", "kind": "parameter", "text": _short(f"{k} = {v}"), "name": k, "value": v})
    for i, w in enumerate((record.get("warnings") or [])[:MAX_WARNINGS], 1):
        out.append({"id": f"W{i}", "kind": "warning", "text": _short(w)})
    for i, lim in enumerate((record.get("limitations") or [])[:MAX_LIMITATIONS], 1):
        out.append({"id": f"L{i}", "kind": "limitation", "text": _short(lim)})
    ver = record.get("verification") or {}
    if ver:
        ran = [c for c in (ver.get("checks") or []) if c.get("executed")]
        agree = [c for c in ran if c.get("agree")]
        refs = sorted({c.get("reference", "").split(" ")[0] for c in ran if c.get("reference")})
        out.append({"id": "V1", "kind": "verification", "status": ver.get("status"), "ran": len(ran),
                    "agree": len(agree), "references": refs,
                    "text": _short(f"doğrulama durumu = {ver.get('status')}; bu çalışmada {len(ran)} bağımsız "
                                   f"kontrol çalıştı, {len(agree)} tanesi uyumlu"
                                   + (f"; ikinci uygulama: {', '.join(refs)}" if refs else ""))})
    for i, u in enumerate((record.get("unknowns") or [])[:MAX_UNKNOWNS], 1):
        out.append({"id": f"U{i}", "kind": "unknown", "text": _short(u)})
    return out


def card_text(record: dict, card_claims: Optional[list] = None) -> str:
    """The card as the model sees it: the header and one ``[id] line`` per claim."""
    cl = card_claims if card_claims is not None else claims(record)
    lines = "\n".join(f"[{c['id']}] {c['text']}" + (f" — {c['subject']}" if c.get("subject") else "")
                      for c in cl)
    return (f"KANIT KARTI (kimlik {record.get('evidence_id', '?')})\n"
            f"Araç: {record.get('tool', {}).get('id', '?')} — {record.get('tool', {}).get('engine', '?')}\n\n"
            f"{lines}\n")


def build_prompt(record: dict, question_key: str = DEFAULT_QUESTION,
                 question_text: Optional[str] = None) -> list:
    """The two messages sent to the local model: the rules, and the card as numbered claims."""
    q = question_text if question_text is not None else QUESTIONS.get(question_key, QUESTIONS[DEFAULT_QUESTION])
    q = " ".join(str(q).split())[:MAX_QUESTION_CHARS]
    # The trailing "CEVAP:" is a cue, not decoration: without it a 3B model opens with a lead-in or writes
    # itself a fresh SORU/CEVAP pair. Measured on the machine in use; either way it costs seconds of generation.
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{card_text(record)}\nSORU: {q}\nCEVAP:"}]


# ---------------------------------------------------------------- selection
# An id as the model may write it: "R1", "[R1]", "r1". Anything else in the reply is not read.
_SELECT_ID = re.compile(r"\[?\b([RPWLVUrpwlvu])\s?(\d{1,2})\b\]?")


def select(reply: str, card_claims: list) -> dict:
    """Read claim ids out of the model's reply. Everything that is not an id is discarded.

    Returns ``selected`` (ids the card has, in the order given, de-duplicated and capped), ``unknown`` (ids the
    card does not have) and ``over_limit`` (valid ids past ``MAX_SELECTED``). ``status`` is ``no_evidence`` when
    the model said so and named no row, ``refused`` when it named no usable row at all, else ``ok``.
    """
    by_id = {c["id"]: c for c in card_claims}
    raw = (reply or "").strip()[:MAX_ANSWER_CHARS]
    seen: set = set()
    found, unknown = [], []
    for m in _SELECT_ID.finditer(raw):
        cid = f"{m.group(1).upper()}{int(m.group(2))}"
        if cid in seen:
            continue
        seen.add(cid)
        (found if cid in by_id else unknown).append(cid)
    selected, over = found[:MAX_SELECTED], found[MAX_SELECTED:]
    if selected:
        status = "ok"
    elif NO_EVIDENCE in raw.upper():
        status = "no_evidence"
    else:
        status = "refused"
    return {"status": status, "selected": selected, "unknown": unknown, "over_limit": over}


# ---------------------------------------------------------------- answer checking
_CITE_GROUP = re.compile(r"(?:\[[^\[\]]{1,40}\]\s*)+")
_CITE_ID = re.compile(r"\[([^\[\]]{1,40})\]")
# A sentence ends at .!?… followed by space or end of text, or at a line break: a small model writes its claims
# as lines of a list as often as as sentences of a paragraph. A full stop between digits is a decimal point --
# but a full stop *after* a digit, followed by a capital, ends a sentence ("Tm 54.32. Bu primer ..."), which the
# first version ran together with the next one so an uncited claim inherited its neighbour's citation.
_SENT_SPLIT = re.compile(r"(?<!\d)[.!?…](?=\s|$)"
                         r"|(?<=\d)[.!?…](?=\s+[A-ZÇĞİÖŞÜ])"
                         r"|(?<=\d)[!?…](?=\s|$)"
                         r"|\n+")
_LIST_MARK = re.compile(r"^(?:[-–—•*]|\d{1,2}[.)])\s+")
# 5'->3' orientation marks carry digits that are notation, not measurements; they are removed before the
# numbers of a sentence are read. Covers 5', 3', 5′, 3′, 5'->3' and the Turkish "5' ucu". A Turkish suffix is
# written with the same apostrophe ("%65'tir", "50'dir"), so a digit that follows another digit or that is
# glued to a letter through the apostrophe is a measurement, not an orientation mark.
_PRIMES = re.compile(r"(?<![\d.,])[35]\s*['′’](?![^\W\d_])")
_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")

# A *partial* guard on free text, and reported as partial -- the structural answer to all of this is that the
# displayed sentences are copies of card lines (see compose). The number rule cannot catch a verdict that
# carries no number: "Bu primer sorunsuz çalışır [R1]" cites a real row and states nothing measurable, so only
# its wording gives it away. An evidence card never predicts an experiment, so these words never belong in a
# restatement of one. Stems carry a suffix group, because the first version listed exact forms and the review
# walked past it with "idealdir" and "güvenilirdir"; the verbs whose stem collides with the verification row's
# own wording ("bu çalışmada ... çalıştı") stay explicit forms.
VERDICT_STEMS = ("ideal", "mükemmel", "sorunsuz", "problemsiz", "kusursuz", "güveni", "güvenli", "başarı",
                 "uygun", "garanti", "öneri", "önerir", "tavsiye", "tercih", "özgül", "optimal", "verimli",
                 "etkili", "yeterli", "elverişli", "iyi", "kötü")
VERDICT_FORMS = ("çalışır", "çalışacak", "çalışacaktır", "çalışmaz", "çalışmayacak", "çalışabilir",
                 "kesinlikle", "kullanılabilir", "kullanmayın", "kullanın", "bağlanır", "bağlanacak",
                 "bağlanacaktır", "bağlanmaz", "bağlanmayacak", "bağlanabilir")
_VERDICT = re.compile(r"(?<![^\W\d_])(?:(?:" + "|".join(VERDICT_STEMS) + r")[a-zçğıiöşü]*"
                      r"|(?:" + "|".join(VERDICT_FORMS) + r"))(?![^\W\d_])")
# A card writes its numbers as digits. A number spelled out in a restatement therefore did not come from the
# card -- "Tm değeri elli beş derecedir" passed the digit rule because it contains no digits at all. "bir" is
# left out on purpose: in Turkish it is also the indefinite article ("bir bağımsız kontrol").
NUMBER_WORDS = ("iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz", "on", "yirmi", "otuz", "kırk",
                "elli", "altmış", "yetmiş", "seksen", "doksan", "yüz", "bin", "buçuk", "yarım")
_NUMBER_WORD = re.compile(r"(?<![^\W\d_])(?:" + "|".join(NUMBER_WORDS) + r")(?![^\W\d_])")
# Claiming that a result was confirmed is a claim about the verification row, not about a number, so it is
# compared with that row's fields and not with a word list.
_VERIFIED = re.compile(r"doğrulan|doğrulama|teyit|cross.?check|çapraz kontrol|uyumlu|bağımsız")
VERIFICATION_STATUSES = ("cross-checked", "disagreement", "reference-only", "not-run")


def _lower_tr(text: str) -> str:
    """Lowercase for matching, with the Turkish dotted/dotless I done right before str.lower() ruins it."""
    return str(text).replace("İ", "i").replace("I", "ı").lower()


def _numbers(text: str) -> list:
    """Numbers a sentence states, as (written, value). Orientation marks (5', 3') are not numbers."""
    out = []
    for m in _NUMBER.finditer(_PRIMES.sub(" ", text)):
        raw = m.group(0)
        try:
            out.append((raw, float(raw.replace(",", "."))))
        except ValueError:                                    # pragma: no cover - regex cannot produce this
            continue
    return out


def _allowed_numbers(cited: list) -> list:
    """The numbers a cited line actually supports.

    For a result or a parameter that is the row's own ``value``, and nothing else: the review showed that
    reading numbers out of the whole line let the length in "fwd (20 nt, forward)" stand in for a melting
    temperature, and a primer *named* ``Tm72ideal`` whitelist 72. Rows whose body is the card's own prose (a
    warning, a limitation, an unknown, the verification verdict) keep their numbers, because there the prose is
    the value.
    """
    vals: list = []
    for c in cited:
        if c["kind"] in ("result", "parameter"):
            v = c.get("value")
            if isinstance(v, bool) or v is None:
                continue
            if isinstance(v, (int, float)):
                vals.append(float(v))
            else:
                vals.extend(n for _, n in _numbers(str(v)))
        else:
            vals.extend(n for _, n in _numbers(c["text"]))
    return vals


def _number_ok(written: str, value: float, allowed: list) -> bool:
    """A stated number must be one of the cited numbers, possibly rounded to fewer decimals."""
    decimals = len(written.partition(".")[2]) if "." in written else len(written.partition(",")[2])
    for a in allowed:
        if a == value:
            return True
        if round(a, decimals) == round(value, decimals):
            return True
    return False


def _verification_problems(text: str, cited: list) -> list:
    """Compare a claim about verification with the card's verification row, field by field."""
    low = _lower_tr(text)
    vers = [c for c in cited if c["kind"] == "verification"]
    named = [s for s in VERIFICATION_STATUSES if s in low]
    out = []
    wrong = [s for s in named if not vers or s != vers[0].get("status")]
    if wrong:
        out.append("verification_not_in_evidence:" + ",".join(wrong))
    if _VERIFIED.search(low) and not named:
        if not vers:
            out.append("verification_not_in_evidence:no_verification_row")
        elif vers[0].get("status") != "cross-checked" or not vers[0].get("agree"):
            out.append("verification_not_in_evidence:"
                       f"{vers[0].get('status')}/{vers[0].get('agree')}-uyumlu")
    return out


def _split_sentences(text: str) -> list:
    """One entry per sentence or list line, punctuation included, empty pieces dropped."""
    out, start = [], 0
    for m in _SENT_SPLIT.finditer(text):
        piece = text[start:m.end()]
        if piece.strip():
            out.append(piece)
        start = m.end()
    if text[start:].strip():
        out.append(text[start:])
    return out


def segments(answer: str) -> list:
    """Split an answer into claim segments: one sentence each, with the ids cited anywhere inside it.

    The ids are taken out of the text before it is checked, so ``[R1] Tm 59,83 °C'dir.`` and
    ``Tm 59,83 °C'dir [R1].`` produce the same segment. A segment whose text is empty once the ids are removed
    is a bare run of citations; it is kept in the list so ``check`` can report it, not silently discarded.
    """
    text = (answer or "").strip()[:MAX_ANSWER_CHARS]
    out = []
    for piece in _split_sentences(text):
        ids = [i.strip() for i in _CITE_ID.findall(piece)]
        body = " ".join(_CITE_GROUP.sub(" ", piece).split())
        body = _LIST_MARK.sub("", body).strip().strip(".!?…;:,").strip()
        out.append({"text": body, "citations": ids})
    return out


def segment_problems(text: str, citations: list, by_id: dict) -> list:
    """Every reason one sentence may not be shown. Empty list means it may.

    A sentence that is a **verbatim copy of the single line it cites** is a quotation of the card, so only the
    citation rules apply to it: it cannot have invented anything. That is the exemption the rendered answer
    relies on (compose), and it is also why the rules below can be as strict as they are without dropping the
    card's own wording.
    """
    problems: list = []
    unknown = [i for i in citations if i not in by_id]
    cited = [by_id[i] for i in citations if i in by_id]
    if not text:
        problems.append("empty_claim")
    if not citations:
        problems.append("no_citation")
    if unknown:
        problems.append("unknown_citation:" + ",".join(unknown))
    if len(citations) > MAX_CITATIONS_PER_CLAIM:
        problems.append(f"too_many_citations:{len(citations)}")
    if len(cited) == 1 and len(citations) == 1 and text == cited[0]["text"]:
        return problems
    verdict = sorted({_lower_tr(w) for w in _VERDICT.findall(_lower_tr(text))})
    if verdict:
        problems.append("verdict_not_in_evidence:" + ",".join(verdict))
    words = sorted({w for w in _NUMBER_WORD.findall(_lower_tr(text))})
    if words:
        problems.append("number_word_not_in_evidence:" + ",".join(words))
    problems.extend(_verification_problems(text, cited))
    if cited:
        allowed = _allowed_numbers(cited)
        bad = [w for w, v in _numbers(text) if not _number_ok(w, v, allowed)]
        if bad:
            problems.append("number_not_in_evidence:" + ",".join(bad))
    elif _numbers(text):
        problems.append("number_without_citation")
    return problems


def check(answer: str, card_claims: list) -> dict:
    """Re-check free text against the card. Returns the kept text and every reason a segment was dropped.

    This is no longer on the path from the model to the screen -- ``compose`` writes the shown sentences from
    the card itself. It stays because it is the second wall over what ``compose`` wrote, and because the review's
    seven leak sentences are now refusal tests against it.
    """
    by_id = {c["id"]: c for c in card_claims}
    raw = (answer or "").strip()
    if raw.upper().startswith(NO_EVIDENCE) or raw.upper() == NO_EVIDENCE:
        return {"status": "no_evidence", "text": NO_EVIDENCE, "segments": [], "kept": 0, "dropped": 0,
                "citations": []}
    segs = []
    for s in segments(raw):
        problems = segment_problems(s["text"], s["citations"], by_id)
        segs.append({"text": s["text"], "citations": s["citations"], "kept": not problems,
                     "problems": problems})
    kept = [s for s in segs if s["kept"]]
    text = " ".join(f"{s['text']} {''.join('[' + c + ']' for c in s['citations'])}".strip() for s in kept)
    return {"status": "ok" if kept else "refused", "text": text, "segments": segs, "kept": len(kept),
            "dropped": len(segs) - len(kept),
            "citations": sorted({c for s in kept for c in s["citations"]})}


# ---------------------------------------------------------------- composing the answer
def compose(reply: str, card_claims: list) -> dict:
    """Turn the model's id list into the answer the reader sees: the cited card lines, verbatim.

    Each kept segment is one claim line with its id and, for a result, its ``subject`` as a separate field --
    never merged into the checked text, so the subject's numbers can never pass for the measurement. Every line
    is then put through ``segment_problems`` as a second wall; a line that fails is dropped with its reasons,
    which would mean this function is broken, not the model.

    Dropped segments carry **no text**: the only thing a model can contribute to one is an id the card does not
    have, and printing model prose under a "refused" heading is exactly what the review objected to.
    """
    by_id = {c["id"]: c for c in card_claims}
    sel = select(reply, card_claims)
    segs = []
    for cid in sel["selected"]:
        c = by_id[cid]
        problems = segment_problems(c["text"], [cid], by_id)
        segs.append({"text": c["text"], "subject": c.get("subject"), "kind": c["kind"], "citations": [cid],
                     "kept": not problems, "problems": problems})
    for cid in sel["unknown"]:
        segs.append({"text": "", "subject": None, "kind": None, "citations": [cid], "kept": False,
                     "problems": ["unknown_citation:" + cid]})
    for cid in sel["over_limit"]:
        segs.append({"text": "", "subject": None, "kind": None, "citations": [cid], "kept": False,
                     "problems": [f"too_many_citations:{len(sel['selected']) + len(sel['over_limit'])}"]})
    kept = [s for s in segs if s["kept"]]
    if sel["status"] == "no_evidence":
        status = "no_evidence"
    elif kept:
        status = "ok"
    else:
        status = "refused"
    text = " ".join(f"{s['text']} [{s['citations'][0]}]" for s in kept)
    return {"status": status, "text": (NO_EVIDENCE if status == "no_evidence" else text), "segments": segs,
            "kept": len(kept), "dropped": len(segs) - len(kept),
            "citations": [s["citations"][0] for s in kept],
            "selected": sel["selected"], "unknown_ids": sel["unknown"]}


# ---------------------------------------------------------------- run
def explain(record: dict, *, question: str = DEFAULT_QUESTION, model: Optional[connector.LocalModel] = None,
            question_text: Optional[str] = None, include_raw: bool = False, cfg: Optional[dict] = None) -> dict:
    """Explain one evidence card with the local model. Never raises for a missing or broken model server.

    ``status``: ``ok`` (at least one card line selected), ``refused`` (the model named no usable row),
    ``no_evidence`` (the model said the card cannot answer), ``unavailable`` (no local model answered, which
    includes the layer being switched off) or ``unsupported`` (the card is from another tool).

    ``include_raw`` adds the model's untouched reply under ``raw_text``. The web API never asks for it: the
    reply is an id list that nothing renders, and a response field is a thing that ends up on a screen. The
    evaluation harness asks for it, because measuring what the model wrote is its whole job.
    """
    tool_id = (record.get("tool") or {}).get("id")
    if tool_id not in ALLOWED_TOOLS:
        return {"status": "unsupported", "reason": "tool_not_allowed",
                "message": f"the 'Neden?' assistant is wired to {', '.join(ALLOWED_TOOLS)} only; "
                           f"{tool_id!r} has no checked prompt yet",
                "tool": tool_id, "claims": [], "segments": []}
    card_claims = claims(record)
    base = {"evidence_id": record.get("evidence_id"), "tool": tool_id, "question": question,
            "claims": card_claims}
    unavailable = {**base, "segments": [], "text": "", "kept": 0, "dropped": 0}
    # The off switch is checked here too, not only in from_config: a caller may hand in its own model object,
    # and "enabled: false" has to mean the feature does not run, whoever built the client.
    conf = cfg if cfg is not None else connector.load_config()
    if not conf.get("enabled", True):
        return {**unavailable, "status": "unavailable", "reason": "disabled",
                "message": "the local AI layer is switched off in config/ai.json (enabled: false)"}
    try:
        m = model or connector.LocalModel.from_config(cfg=conf)
        messages = build_prompt(record, question, question_text)
        out = m.chat(messages, max_tokens=MAX_ANSWER_TOKENS, stop=ANSWER_STOP)
    except (connector.AIError, ValueError) as e:
        return {**unavailable, "status": "unavailable", "reason": getattr(e, "reason", "not_configured"),
                "message": str(e)}
    answer = compose(out["text"], card_claims)
    result = {**base, **answer, "model": out["model"], "latency_s": out["latency_s"],
              "finish_reason": out.get("finish_reason"), "usage": out.get("usage", {})}
    if include_raw:
        result["raw_text"] = out["text"]
    return result
