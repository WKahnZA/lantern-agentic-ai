"""main.py - the visitor page (E-08): one screen, one question, one answer. FastAPI + Jinja, form posts that work without JavaScript (RGAA);
v0.6.7: /static/visitor.js, when it runs, sends the same forms by fetch and puts the answer in place (progressive enhancement).
Routes: GET / (the page) · POST /ask (the question) · GET /ask?ref=<inventory> (a label's QR code pre-fills the object) ·
POST /useful (M14b, one click, no identity) · GET /health. The agent (src/agents/echo_v0.py) runs in this same process so the
identity retrieving from the PUBLIC index is the identity serving the visitor (id-visitor; design note visitor-page.md §1).
Session: a random cookie that dies with the browser; it holds nothing but the rate limit (10 questions a minute).
v0.6.6: the guide's answer cache (Echo v0.1.19, ADR-014) is off until ECHO_CACHE_ENDPOINT is set; a request carrying the header
X-Echo-Cache: bypass skips it; /health reports its state and hit counts.
v0.6.7: POST /ask with the header X-Visitor-Fragment: answer (sent by visitor.js) returns only the answer's fragment - the same route,
so the origin lock, the rate limit and the guide's shield apply exactly as before; no-store, and no cookie is set or cleared. POST
/useful with the same header answers 204. The question is never written to a URL, a log or the server's memory.
v0.6.8: the page in the twelve languages (every entry of the language menu switches it; Arabic right to left); a random work lights the
door on every view (_hero_pool: public, the photograph cleared, never in quarantine, large - measured in the background); the titles'
unofficial translations are asked of the guide in the background and read back by visitor.js from GET /titles (titles this process
showed, only from the guide's memory - never a model call, never a visitor's words); POST /useful without script returns to the same
work with the thanks (/ask?ref=<work>&thanks=1), never the home page.
v0.6.11: request traces (decision 9i, option b; src/agents/app_telemetry.py, shared with the agent host) - OFF unless
APPLICATIONINSIGHTS_CONNECTION_STRING is set (infra/app-telemetry.ps1). Per request: the route template, the status, the duration and
the page's version; per question: the time to answer, the language, the cache state and the outcome. Never the question's words, the
answer, a cookie, the address, a work's reference or an error message - the module sends only its closed list. /health says its state.
v0.6.16 (21 Oct 2026, unit 24b; tracker F-01): one question in one trace - the request's span ids are chosen as it arrives (app telemetry
v1.2.0), the question span is nested under it, the guide's gateway calls carry the W3C traceparent header while it answers, and a guide
event written to the event store (only with COSMOS_ENDPOINT set) is an event-store span. Nothing on the screen changes.
v0.6.17: the guide's events go to the app's log, not to Cosmos DB, by design (ADR-003). Each event's log line now carries the request's
trace id and span id (traceId, spanId), written while the
request is being served, so eval/trace_check.py v1.0.2 counts the line as the question's last hop. The stored event (COSMOS_ENDPOINT
set) is unchanged; nothing is added while telemetry is off. Nothing on the screen changes.
v0.7.0 (.
obviously in the 12 languages"): the guide's voice (voice.py), behind one switch, VOICE=on|off (off when unset). POST /voice/text - the
visitor's recording (16 kHz mono WAV, at most 15 s, base64 in the form; visitor.js records it) to words in the language chosen beside
the microphone; the words go into the question box, the visitor may correct them, and the question takes the same POST /ask as a
typed one. POST /voice/speak - an answer the page showed (its words and their ticket, signed when it was shown) read aloud by the
language's neural voice; never other text. Both: the origin lock and a rate limit of their own; 404 while VOICE is off. The audio is
never written to disk or a log; the events record each voice step's outcome (its type only) and its seconds. /health: "voice". v0.7.1 (.
clicks"): one tap to ask by voice. visitor.js ends the listening by itself and sends the words heard at once, by the same POST /ask with
via=voice: the guide gets exactly the arguments of a typed question; the page draws the words as "You asked" with "Ask again" beside
them and puts them in the box (one edit and Ask to correct). POST /voice/speak reads a part - the first sentence, then the rest - and
never the AI disclosure (it is written on every answer); its own rate limit (VOICE_SPEAK_PER_MINUTE: two parts an answer, Listen again).
A voice route's 429 says when to try again (Retry-After: the seconds until the visit's oldest call of the minute leaves it).
v0.7.2 (26 Oct 2026, unit 73; Alex 18:19: "can the ask by voice have a language detection instead of asking me to pick a language?
also the ask button seems intrusive"): POST /voice/text takes the page's language as the fallback only - Speech detects the language
(voice.py v1.2, fast transcription with the twelve candidate locales) and the reply gives the question's language, which visitor.js
sends with the words (lang); the event records the locale detected and whether it differed from the page's language. The answer to a
voice question shows the words quietly, with the language detected ("You asked (English)"); a tap puts them in the box. The box is
empty again after it, so the next question is one tap; "Ask again" is gone.
v0.7.3 (26 Oct 2026, unit 75; Alex's dev box, 20:26, and phone, 20:44: fast transcription took longer than its 10 s limit and those
visitors got no words): a slow moment never leaves a visitor without an answer. POST /voice/text passes the visitor's most likely
language from the browser (the first of Accept-Language's languages that is one of the twelve) to voice.recognise, which starts fast
transcription and the real-time recognition together and goes on with the real-time words when the detection is late (at most 8 s
in all). The event says which recognition was used and why, the language and each recognition's seconds; the reply says which in
X-Voice-Stt (the voice check reads it), its body unchanged. POST /voice/speak with X-Voice-Cache: bypass reads a fresh clip (the voice
check). The question box shows both ways to ask at once (unit 75, item 3b: the send arrow always, the microphone just before it).
v0.7.6: every answer the guide gives carries a machine-readable mark that it is AI-generated - core.AI_MARK on the answer card
(schema.org microdata, the IPTC digital source type
"trainedAlgorithmicMedia") and the response header AI-Disclosure: mode=machine-generated (the page and its fragment alike) - and
every clip /voice/speak sends the same header, the clip itself marked in its own metadata (voice.py v1.6). The page's own fallbacks
(the guide unreachable, the stub) are not AI's words: they carry no mark. Nothing a visitor sees changes.
v0.7.4 (27 Oct 2026, unit 76; Alex's dev box, 27 Oct: the detection was late 5 times in 24 and those questions went on misheard
words): a slow language detection is asked again (voice.py v1.4: a second fast transcription request after 1.5 s, the first to answer
used; the window's default 3.1 s). The event says whether the detection was asked twice, which request answered and the second's
seconds; the reply says so in X-Voice-Asked (0, 1 or 2) and X-Voice-Detect (first, second, neither) for the voice check, its body
unchanged. The page and its static files are unchanged (?v=0.7.3).
v0.7.5 (27 Oct 2026, unit 77; the voice check of 27 Oct 13:24 with the settings set live at 13:20): voice.py v1.5 - its defaults are
those settings (the detection 8 s, the window 8 s, the second request off); VOICE_FAST_TRANSCRIPTION=off uses the real-time recognition
alone, in the page's language. When the guide's events go to the event store (COSMOS_ENDPOINT, production), each voice step's types
also go to the log as one line (voice.log_line: no id, no words), so the production alert can count failures and fallbacks.
Settings: see echo_v0.py; VISITOR_STUB=1 renders the page with a stub answer (step 1 of the build order) when no index is reachable.
"""
import contextlib, os, re, secrets, sys, threading, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
for cand in (os.path.join(HERE, "agents"), os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(HERE))), "agents"), os.path.join(os.path.dirname(os.path.dirname(HERE)), "agents")):
    if os.path.isdir(cand): sys.path.insert(0, cand)
import core  # noqa: E402
import voice  # noqa: E402 - v0.7.0: the guide's voice, off unless VOICE=on
try:
    import echo_v0 as echo  # noqa: E402
except ImportError:          # the page alone (step 1 of the build order)
    echo = None
try:                         # v0.6.11: request traces - off unless APPLICATIONINSIGHTS_CONNECTION_STRING is set
    import app_telemetry as telemetry  # noqa: E402
except ImportError:          # an image without the module: the page runs exactly as v0.6.10
    telemetry = None

app = FastAPI(title="MNAR visitor guide", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(HERE, "templates"))
STUB = os.environ.get("VISITOR_STUB", "").strip().lower() in ("1", "true", "yes")


@app.on_event("startup")
def _warm():
    """v0.3.6 (8 Oct 2026): the first-time costs - the identity's first token, the search client, the model client, the hours record -
    are paid when the container starts, in the background, not by the first visitor of the day."""
    if telemetry is not None:                                    # v0.6.11: one line - "on", or "off (why)"
        print(f"visitor: telemetry {telemetry.start('visitor-page', core.VERSION)}", flush=True)
    if STUB or echo is None:
        return
    import threading
    def go():
        try:
            t = echo.warm_up()
            if t.get("hours") and not str(t.get("hours")).startswith("failed"):
                _hours["value"] = echo.hours_today(); _hours["at"] = time.time()
            _explore_hits()
            print(f"visitor: warm-up {t}", flush=True)
        except Exception as ex:
            print(f"visitor: warm-up failed ({type(ex).__name__}: {str(ex)[:120]})", flush=True)
    threading.Thread(target=go, daemon=True).start()


FRONTDOOR_ID = os.environ.get("FRONTDOOR_ID", "").strip()   # v0.5 (8 Oct 2026): set by infra/front-door.ps1 - when present, only requests that came through the edge are served


@app.middleware("http")
async def _edge_and_cache(request: Request, call_next):
    """The origin lock: with FRONTDOOR_ID set, a request must carry Front Door's X-Azure-FDID header with that id - anything else
    (a direct call to the container's own address) gets 403; /health stays open for the platform's probe. Static files (logo,
    stylesheet, favicon) may be kept by the browser for a day; pages are never cached (they carry answers).
    v0.6.11: every request is timed for the request traces (_trace_request) - its route template, status and duration only.
    v0.6.16: its span's ids are chosen now (app_telemetry.begin) and are current while it is served (the question nests under it)."""
    t0 = time.perf_counter()
    ids = telemetry.begin() if telemetry is not None else None
    if FRONTDOOR_ID and request.url.path != "/health" and request.headers.get("x-azure-fdid", "") != FRONTDOOR_ID:
        _trace_request(request, 403, t0, ids)
        return Response("The museum's guide is served through its public address only.", status_code=403, media_type="text/plain")
    try:
        with _within(ids):
            resp = await call_next(request)
    except Exception:
        _trace_request(request, 500, t0, ids)
        raise
    if request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "public, max-age=86400"
    _trace_request(request, resp.status_code, t0, ids)
    return resp


def _within(ids):
    """v0.6.16: the span the calls made inside belong to (the guide's gateway calls, the event store) - nothing while telemetry is off."""
    return telemetry.within(ids) if telemetry is not None else contextlib.nullcontext()


def _trace_request(request: Request, status: int, t0: float, ids=None) -> None:
    """v0.6.11: one request for the traces. app_telemetry keeps the route TEMPLATE of the path (/ask, /images/{ref}/thumb, ...) -
    never the path, never its query string (GET /ask?q= can carry a question); nothing at all while telemetry is off.
    v0.6.16: with the ids chosen when it arrived."""
    if telemetry is not None:
        telemetry.request(request.method, request.url.path, status, time.perf_counter() - t0, ids=ids)


def _trace_question(seconds: float, lang, cache, outcome: str, ids=None) -> None:
    """v0.6.11: one question for the traces - the time to answer, the language, the cache state, the outcome; never its words.
    v0.6.16: `ids` - the question's span, nested under the request's."""
    if telemetry is not None:
        telemetry.question(seconds, lang, cache, outcome, ids=ids)


def _event_line(event: dict) -> dict:
    """v0.6.17 (F-01): the guide's event as its log line carries it - with the request's trace id and span id, read while the request
    is served (the question's span is current then, nested under the request's: its parent is the request's span). The event itself
    when telemetry is off or no request is being served."""
    cur = telemetry.current() if telemetry is not None else None
    if cur is None:
        return event
    return {**event, "traceId": cur.trace_id, "spanId": cur.parent_id or cur.span_id}


def _emit_event(event: dict) -> None:
    """v0.6.16: the guide's event, written as echo.default_emit writes it. When it goes to the event store (COSMOS_ENDPOINT set) and
    telemetry is on, the guide's container is traced: each later write is an event-store span under the question. To the log (the
    demo, ADR-003) there is no store call and no span.
    v0.6.17: to the log, the line carries the request's trace id and span id (_event_line) - the question's last hop for the trace
    check; the event store's document is unchanged."""
    if telemetry is not None and getattr(echo, "_events_container", None) is not None:
        echo._events_container = telemetry.traced_store(echo._events_container)
    echo.default_emit(event if os.environ.get("COSMOS_ENDPOINT", "") else _event_line(event))
    if telemetry is not None and getattr(echo, "_events_container", None) is not None:
        echo._events_container = telemetry.traced_store(echo._events_container)
_rate: dict[str, list[float]] = {}
_hours = {"at": 0.0, "value": None}
_explore = {"at": 0.0, "value": []}
CACHE_TTL_S = 30   # v0.6.4: the front-door tiles and the photograph permissions are re-read every 30 s (were 10 min) - a withdrawn work leaves the page about as fast as it leaves the public copy


def _explore_hits():
    """v0.4: six published works for the front door - one search every thirty seconds (v0.6.4; was ten minutes) over the public copy (objects only), rotated by
    the day so the door changes; nothing is invented, every tile is a record the curators published."""
    if STUB or echo is None: return []
    if time.time() - _explore["at"] > CACHE_TTL_S:
        try:
            # v0.5.1: works whose photograph is open first (a second, filtered search), then the rest; rotated by the day (core.pick_explore)
            pictured = echo.default_search("*", echo.visitor_filter() + " and record_type eq 'object' and has_image eq true", 24) or []
            others = echo.default_search("*", echo.visitor_filter() + " and record_type eq 'object'", 24) or []
            hits = core.pick_explore(pictured, others, 6)
            for h in hits:                                   # v0.4.3: a tile shows a photograph only when this process already holds it - never a broken image
                h["thumb_ready"] = bool(h.get("has_image")) and _thumb_bytes(str(h.get("objectId") or "")) is not None
            _explore["value"] = hits
        except Exception as ex:
            print(f"visitor: explore failed ({type(ex).__name__}: {str(ex)[:120]})", flush=True)
        _explore["at"] = time.time()
    return _explore["value"]


def _session(request: Request):
    return request.cookies.get("vs") or secrets.token_urlsafe(12)


def _allowed(sid: str, per_minute: int | None = None) -> bool:
    now = time.time(); hist = [t for t in _rate.get(sid, []) if now - t < 60]
    _rate[sid] = hist
    if len(hist) >= (per_minute or core.RATE_PER_MINUTE): return False
    hist.append(now); return True


def _retry_after(sid: str) -> str:
    """v0.7.1: a 429's Retry-After - the whole seconds until the oldest call of the minute leaves it (at least 1)."""
    hist = _rate.get(sid) or []
    return str(max(1, int(60 - (time.time() - hist[0])) + 1)) if hist else "1"


def _hours_record():
    if STUB or echo is None: return None
    if time.time() - _hours["at"] > 300:
        try: _hours["value"] = echo.hours_today()
        except Exception: _hours["value"] = None
        _hours["at"] = time.time()
    return _hours["value"]


def _ref_work(ref: str | None):
    """v0.6.15: the public record a label's ref names (the same search as its title), or None."""
    if not ref or STUB or echo is None: return None
    try:
        hits = echo.default_search("*", echo.visitor_filter(ref=ref), 1)
        return dict(hits[0]) if hits else None
    except Exception:
        return None


def _ref_title(ref: str | None):
    return (_ref_work(ref) or {}).get("title")


FRAGMENT_HEADER = "x-visitor-fragment"                         # v0.6.7: visitor.js asks for the answer's fragment, not the page


def _wants_fragment(request: Request) -> bool:
    return (request.headers.get(FRAGMENT_HEADER) or "").strip().lower() == "answer"


def _fragment(request: Request, ctx: dict):
    """v0.6.7: the in-place answer for visitor.js - the answer, the follow-ups and the question card (templates/fragment.html), never
    stored by a cache (it carries an answer) and with NO cookie: the session cookie, the chrome and the language were set by the page."""
    resp = templates.TemplateResponse(request, "fragment.html", ctx)
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _clean_ref(ref: str | None) -> str | None:
    """v0.6.7: a work's reference as the images route accepts it (letters, digits, . _ -); anything else is dropped, never echoed into links."""
    ref = (ref or "").strip()
    return ref if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", ref) else None


def _render(request: Request, ctx: dict, sid: str, ui: str, lang: str | None):
    resp = templates.TemplateResponse(request, "page.html", ctx)
    resp.set_cookie("vs", sid, httponly=True, samesite="lax"); resp.set_cookie("ui", ui, samesite="lax")
    if lang:                                                     # an explicit choice is remembered; "auto" (None) forgets it
        resp.set_cookie("lang", lang, samesite="lax")
    else:
        resp.delete_cookie("lang")
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _langs(request: Request, lang: str | None, use_cookie: bool = True):
    """(explicit choice or None, the browser's default). `lang=auto` clears a remembered choice."""
    cookie = request.cookies.get("lang") if use_cookie else None
    if lang == "auto":
        lang, cookie = None, None
    return core.pick_lang(lang, cookie, None), core.browser_lang(request.headers.get("accept-language"))


@app.get("/health")
def health(ask: int = 0):
    """ask=1 (v0.5): also run one real search through the guide's own path - the deploy's health step uses it, so a guide that
    answers /health but freezes on its first search (8 Oct 2026, 12:55) can never again pass as healthy."""
    out = {"ok": True, "version": core.VERSION, "agent": getattr(echo, "VERSION", None), "stub": STUB, "edge_locked": bool(FRONTDOOR_ID)}
    if echo is not None and hasattr(echo, "cache_status"):          # v0.6.6: the answer cache - "not configured" until ECHO_CACHE_ENDPOINT is set
        try: out["cache"] = echo.cache_status()
        except Exception as ex: out["cache"] = {"state": f"error: {type(ex).__name__}"}
    out["telemetry"] = telemetry.status() if telemetry is not None else {"state": "off (app_telemetry.py not in the image)"}   # v0.6.11: the request traces
    out["voice"] = voice.status(_speech() if voice.is_on() else None)   # v0.7.0: the switch, the endpoint's kind, the token's form, the last failure (type)
    if ask and not STUB and echo is not None:
        t0 = time.perf_counter()
        try:
            hits = echo.default_search("horaires", echo.visitor_filter(), 1) or []
            out["search"] = {"ok": True, "hits": len(hits), "ms": int((time.perf_counter() - t0) * 1000)}
        except Exception as ex:
            out["ok"] = False; out["search"] = {"ok": False, "error": f"{type(ex).__name__}: {str(ex)[:120]}", "ms": int((time.perf_counter() - t0) * 1000)}
    return out


@app.get("/", response_class=HTMLResponse)
@app.get("/ask", response_class=HTMLResponse)
def page(request: Request, ref: str | None = None, ui: str | None = None, lang: str | None = None, thanks: str | None = None, q: str | None = None):
    sid = _session(request)
    ref = _clean_ref(ref)                                        # v0.6.7: the language menu keeps the work - a clean one
    lang_, browser = _langs(request, lang)
    ui_ = core.pick_ui(ui, request.cookies.get("ui"), lang if lang and lang != "auto" else None)   # v0.6.8: every language of the menu switches the page
    notice = core.t(ui_, "not_ready") if (STUB or echo is None) else None
    work = _ref_work(ref)
    if work is not None:                                         # v0.6.15: the label's work is featured - its picture only when the page may show it
        work["thumb_ready"] = (bool(work.get("has_image")) and str(work.get("rights_status") or "") != "QUARANTINE_IMAGE_RIGHTS"
                               and _thumb_bytes(str(work.get("objectId") or ref)) is not None)
    ctx = core.build_context(ui_, lang_, None, (q or "")[: core.MAX_CHARS], ref, (work or {}).get("title"), _hours_record(), notice, feedback_done=bool(thanks), browser=browser,
                             explore=_explore_hits(), hero_pool=_hero_pool(), thanks_page=bool(thanks), ref_work=work)
    _voice_ctx(ctx, ui_, lang_, browser, None)                   # v0.7.0: the microphone beside the box (VOICE=on)
    hero = ctx.get("hero")
    if hero and hero.get("ref") and hero.get("pic", True):                                 # v0.6.3: the hero shows the picture full-width only when the picture is big enough
        w, h = (hero["large_w"], hero["large_h"]) if hero.get("large_w") else _large_dims(hero["ref"])   # v0.6.8: a work from the pool was measured already
        hero["large_w"] = w; hero["large_h"] = h; hero["full"] = w >= HERO_MIN_W   # v0.6.7: the real proportions on the img (a phone shows the work at its own ratio)
    _translations_for(ctx)
    return _render(request, ctx, sid, ui_, lang_)


@app.post("/ask", response_class=HTMLResponse)
def ask(request: Request, q: str = Form(""), lang: str = Form("auto"), ref: str = Form(""), via: str = Form("")):
    sid = _session(request)
    ui_ = core.pick_ui(None, request.cookies.get("ui")); lang_, browser = _langs(request, lang, use_cookie=False)
    ref_ = _clean_ref(ref)
    q = (q or "").strip()[: core.MAX_CHARS]
    qids = telemetry.child() if telemetry is not None else None   # v0.6.16: the question's span, nested under the request's
    if not _allowed(sid):
        _trace_question(0.0, lang_ or browser, None, "rate_limited", qids)   # v0.6.11
        ctx = core.build_context(ui_, lang_, None, q, ref_, _ref_title(ref_), _hours_record(), core.t(ui_, "too_many"), browser=browser)
        _voice_ctx(ctx, ui_, lang_, browser, None)
        return _fragment(request, ctx) if _wants_fragment(request) else _render(request, ctx, sid, ui_, lang_)
    # the language of the ANSWER: the explicit choice if any, else the question's own script or words, else the browser's language
    shown = lang_ or (echo.detect_language(q, None, browser) if echo is not None else browser)
    t_q = time.perf_counter()                                    # v0.6.11: the time to answer, for the traces
    if STUB or echo is None:
        result = {"outcome": "refused", "reason": "stub", "answer": core.t(ui_, "not_ready"), "disclosure": core.t(ui_, "ai_notice"), "sources": [], "answer_id": "stub", "lang": shown,
                  "ai": False}                                   # v0.7.6: the page's own words - no AI mark
        outcome = "stub"
    else:
        try:
            with _within(qids):                                  # v0.6.16: the guide's gateway calls carry the question's trace
                result = echo.ask(q, lang_, ref_, session=sid, default_lang=browser,
                                  use_cache=not core.cache_bypass(request.headers.get("x-echo-cache")), emit_fn=_emit_event)   # v0.6.6: the evaluation runner bypasses the cache
            outcome = result.get("outcome")
        except Exception as ex:                                  # the guide is down: the visitor still gets a sentence and a person
            print(f"visitor: echo failed ({type(ex).__name__})", flush=True)   # v0.6.10 (decision 8): the type only - a message can quote the visitor's words
            result = {"outcome": "refused", "reason": "error", "answer": echo.HANDOFF.get(shown, echo.HANDOFF["en"]), "disclosure": echo.DISCLOSURE.get(shown, echo.DISCLOSURE["en"]), "sources": [], "answer_id": "error", "ai": False, "lang": shown}
            outcome = "error"
    _trace_question(time.perf_counter() - t_q, result.get("lang") or shown, result.get("cache"), outcome, qids)
    if result.get("outcome") == "answered":                       # v0.5: the work's picture beside its answer, when its rights are clear and the page holds it
        for s0 in result.get("sources") or []:
            if (s0.get("kind") or "object") == "object" and s0.get("objectId") and _thumb_bytes(str(s0["objectId"])) is not None:
                result["picture"] = {"ref": s0["objectId"], "title": s0.get("title"), "author": s0.get("author"), "date": s0.get("date") or ""}; break
    ctx = core.build_context(ui_, lang_, result, q, ref_, _ref_title(ref_), _hours_record(), None, browser=browser, explore=_explore_hits())
    _voice_ctx(ctx, ui_, lang_, browser, result, via == "voice")   # v0.7.0: the answer's Listen button and its ticket (VOICE=on); v0.7.1: a voice question's words
    _translations_for(ctx)
    resp = _fragment(request, ctx) if _wants_fragment(request) else _render(request, ctx, sid, ui_, lang_)
    if ctx.get("ai_mark"):                                       # v0.7.6 (unit 81): the AI Act's machine-readable mark, in the response too
        resp.headers[core.AI_MARK["header"]] = core.AI_MARK["header_value"]
    return resp


# ----------------------------------------------------------------------------- v0.7.0: the guide's voice
_speech_obj: dict = {}


def _speech():
    """One Speech client for the process, with the guide's own credential (the visitor app's identity)."""
    if "v" not in _speech_obj:
        _speech_obj["v"] = voice.Speech.from_env(credential=(echo.credential if echo is not None else None))
    return _speech_obj["v"]


def _voice_ctx(ctx: dict, ui: str, lang: str | None, browser: str | None, result: dict | None, by_voice: bool = False) -> None:
    """The microphone inside the question box, the Listen button and its ticket (the answer card) - nothing while VOICE is off or the
    guide is not connected. v0.7.1: an answer to a question asked by voice (via=voice, sent by visitor.js) is read aloud when it
    arrives. v0.7.2: it shows the words quietly with the language they were heard in (voice_heard: the question's language, which
    visitor.js sends - the detected one), a tap putting them in the box; the box itself is empty again."""
    on = voice.is_on() and not STUB and echo is not None
    ctx["voice"] = voice.page_context(ui, lang, browser, lambda k: core.t(ui, k), on=on)
    ctx["voice_answer"] = voice.answer_context(result, on=on) if result else None
    ctx["asked_by_voice"] = bool(on and by_voice and result)
    heard = lang if ctx["asked_by_voice"] and lang in voice.LANGS else None
    ctx["voice_heard"] = {"lang": heard, "name": core.LANG_NAMES[heard]} if heard else None


def _voice_event(kind: str, ref: str, payload: dict) -> None:
    """A voice step's event, written as the guide's are (the log in the demo, the event store with COSMOS_ENDPOINT) - its outcome's type
    and its seconds, never audio or words."""
    if echo is None:
        return
    try:
        ev = voice.event(kind, ref, payload, getattr(echo, "ACTOR", None), core.VERSION, echo.now_iso)
        _emit_event(ev)
        if os.environ.get("COSMOS_ENDPOINT", ""):                # v0.7.5 (unit 77): the event went to the event store - its types on the
            print(voice.log_line(ev), flush=True)                # log as well, for the production alert (the demo's log has the event)
    except Exception as ex:
        print(f"visitor: voice event not written ({type(ex).__name__})", flush=True)


_ANSWER_ID = re.compile(r"^[0-9a-f]{6,32}$")


@app.post("/voice/text")
def voice_text(request: Request, audio: str = Form(""), lang: str = Form("")):
    """The visitor's recording to words - JSON for visitor.js: {"ok": true, "text", "lang", "detected"} or {"ok": false, "reason",
    "message"} in the page's language. Off: 404. v0.7.2: `lang` is the page's language, the fallback only: Speech detects the language
    among the twelve; "lang" in the reply is the question's language (the detected one, else the page's) and "detected" the locale Speech
    named ("" when the page's language was used)."""
    if not voice.is_on() or STUB or echo is None:
        return Response(status_code=404)
    sid = _session(request)
    ui_ = core.pick_ui(None, request.cookies.get("ui"))
    lang_ = lang if lang in voice.LANGS else ui_
    if not _allowed("vt:" + sid):
        return JSONResponse({"ok": False, "reason": "rate", "message": core.t(ui_, "too_many")}, status_code=429,
                            headers={"Cache-Control": "no-store", "Retry-After": _retry_after("vt:" + sid)})
    r = voice.recognise(audio or "", lang_, _speech(), browser=voice.browser_first(request.headers.get("accept-language")))   # v0.7.3
    vid = secrets.token_hex(6)
    _voice_event("VoiceQuestion", vid, {"lang": r["lang"], "outcome": r["outcome"], "kind": r["kind"], "seconds": r["seconds"], "audio_s": r["audio_s"],
                                        "detected": r["detected"], "differed": bool(r["detected"]) and r["lang"] != lang_, "stt": r["stt"],   # v0.7.2
                                        "lang_from": r["lang_from"], "fast_s": r["fast_s"], "short_s": r["short_s"],   # v0.7.3
                                        "asked_twice": r["asked_twice"], "fast_by": r["fast_by"], "fast2_s": r["fast2_s"]})   # v0.7.4
    hdr = {"Cache-Control": "no-store", "X-Voice-Stt": r["stt"],    # v0.7.3: which recognition was used and why (the voice check)
           "X-Voice-Asked": str(r["fast_asked"]), "X-Voice-Detect": r["fast_by"]}   # v0.7.4: detection requests sent, which answered
    if r["outcome"] == "ok":
        return JSONResponse({"ok": True, "text": r["text"][: core.MAX_CHARS], "lang": r["lang"], "detected": r["detected"]}, headers=hdr)
    key = {"too_long": "voice_too_long", "no_speech": "voice_no_speech", "empty": "voice_no_speech"}.get(r["outcome"], "voice_rec_none")
    return JSONResponse({"ok": False, "reason": r["outcome"], "message": core.t(ui_, key)}, headers=hdr)


VOICE_SPEAK_PER_MINUTE = 3 * core.RATE_PER_MINUTE   # v0.7.1: an answer is read in two parts, and Listen may read it again


@app.post("/voice/speak")
def voice_speak(request: Request, text: str = Form(""), lang: str = Form(""), exp: str = Form(""), sig: str = Form(""), part: str = Form("all"),
                fmt: str = Form("mp3"), answer_id: str = Form("")):
    """An answer the page showed, read aloud: its words and their ticket come back from the answer card; anything else is refused
    (403) - the page is not a reading service. v0.7.1: `part` - "first" (the first sentence, asked for first so the first sound comes
    soon), "rest" (204 when the answer is one sentence) or "all"; the AI disclosure is never read (it is written on the answer; a
    `first` field from an older page is ignored). Speech failing: 503, and visitor.js shows the "voice not available" line under the
    text answer. Off: 404."""
    if not voice.is_on() or STUB or echo is None:
        return Response(status_code=404)
    sid = _session(request)
    ref = answer_id if _ANSWER_ID.match(answer_id or "") else "unknown"
    fmt_ = fmt if fmt in voice.FORMATS else "mp3"
    if not voice.ticket_ok(text, lang, exp, sig):
        _voice_event("VoiceAnswer", ref, {"lang": lang if lang in voice.LANGS else "", "outcome": "refused", "kind": "ticket", "seconds": 0.0})
        return Response(status_code=403)
    if not _allowed("vs:" + sid, VOICE_SPEAK_PER_MINUTE):
        return Response(status_code=429, headers={"Cache-Control": "no-store", "Retry-After": _retry_after("vs:" + sid)})
    part_ = part if part in voice.PARTS else "all"
    r = voice.speak(text, lang, _speech(), fmt_, part_, fresh=core.cache_bypass(request.headers.get("x-voice-cache")))   # v0.7.3: the voice check's fresh clip
    if r["outcome"] == "none":                                  # the rest of a one-sentence answer: nothing to read
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    _voice_event("VoiceAnswer", ref, {"lang": lang, "outcome": r["outcome"], "kind": r["kind"], "seconds": r["seconds"], "chars": r["chars"],
                                      "cached": r["cached"], "part": part_, "fmt": fmt_})
    if r["outcome"] != "ok":
        return Response(status_code=503, headers={"Cache-Control": "no-store"})
    return Response(r["audio"], media_type=r["mime"], headers={"Cache-Control": "no-store", "X-Voice-Chars": str(r["chars"]),
                                                              "X-Voice-Cached": "1" if r["cached"] else "0",
                                                              core.AI_MARK["header"]: core.AI_MARK["header_value"]})   # v0.7.6: AI speech


@app.post("/useful")
def useful(request: Request, answer_id: str = Form(...), useful: str = Form(...), lang: str = Form("en"), ref: str = Form("")):
    """M14b - one click, one event, no identity (pending Alex's yes/no; the page shows the two buttons so the measure exists).
    v0.6.8 (a colleague: "what is supposed to happen? It just takes me back to the home page"): with script the thanks replaces the
    buttons in place (204); without script the visitor goes back to the same work with the thanks (/ask?ref=<work>&thanks=1) - never
    the front door. The question is not in that address: it was never kept."""
    if echo is not None and answer_id not in ("stub", "error"):
        try:
            echo.default_emit({"id": f"{answer_id}:VisitorFeedback", "answerId": answer_id, "type": "VisitorFeedback", "ts": echo.now_iso(), "actor": echo.ACTOR,
                               "payload": {"useful": useful == "yes", "lang": lang}, "writtenBy": echo.VERSION})
        except Exception:
            pass
    if _wants_fragment(request):                                 # v0.6.7: visitor.js says "Thank you." in place - the visitor stays on the answer
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    ref_ = _clean_ref(ref)
    return RedirectResponse(url="/ask?" + urllib.parse.urlencode(([("ref", ref_)] if ref_ else []) + [("thanks", "1")]), status_code=303)


# ----------------------------------------------------------------------------- v0.6.8 (14 Oct 2026): a new work at every visit, titles in the visitor's language
_hero = {"at": 0.0, "pool": []}
_hero_measured: dict[str, tuple[int, int, bool]] = {}           # ref -> (rendition width, height, thumbnail held)
_measuring = threading.Lock()


def _hero_pool() -> list[dict]:
    """v0.6.8 (a colleague: "Would be great to see the art in the header change whenever the page is refreshed"): the works that may light
    the front door - public, the photograph's rights clear (has_image), never a photograph in quarantine - re-read with the tiles every
    30 s; core.hero_pick draws one at random on each page view among those whose picture is large. A work enters the pool only once its
    pictures are measured, in the background (_measure) - a visitor never waits for a picture to be read."""
    if STUB or echo is None:
        return []
    if time.time() - _hero["at"] > CACHE_TTL_S:
        _hero["at"] = time.time()
        try:
            hits = echo.default_search("*", echo.visitor_filter() + " and record_type eq 'object' and has_image eq true and rights_status ne 'QUARANTINE_IMAGE_RIGHTS'", 24) or []
            _hero["pool"] = [h for h in hits if (h.get("record_type") or "object") == "object" and h.get("title") and h.get("has_image")
                             and str(h.get("rights_status") or "") != "QUARANTINE_IMAGE_RIGHTS" and _clean_ref(str(h.get("objectId") or ""))]
            todo = [str(h["objectId"]) for h in _hero["pool"] if str(h["objectId"]) not in _hero_measured]
            if todo:
                threading.Thread(target=_measure, args=(todo,), daemon=True).start()
        except Exception as ex:
            print(f"visitor: hero pool failed ({type(ex).__name__}: {str(ex)[:120]})", flush=True)
    out = []
    for h in _hero["pool"]:
        ref = str(h["objectId"])
        w, hh, thumb = _hero_measured.get(ref, (0, 0, False))
        if w > 0 and thumb:                                       # both pictures held: the blurred backdrop and the rendition
            out.append(dict(h, thumb_ready=True, large=w >= HERO_MIN_W, large_w=w, large_h=hh))
    return out


def _measure(refs: list[str]) -> None:
    """The hero candidates' pictures, read and sized once per process, one after another, off the visitor's path."""
    if not _measuring.acquire(blocking=False):
        return
    try:
        for ref in refs:
            if ref in _hero_measured:
                continue
            try:
                w, h = _large_dims(ref)
                thumb = _thumb_bytes(ref) is not None
            except Exception:
                w, h, thumb = 0, 0, False
            if len(_hero_measured) > 600:
                _hero_measured.pop(next(iter(_hero_measured)))
            _hero_measured[ref] = (w, h, thumb)
    finally:
        _measuring.release()


_titles_seen: dict[str, str] = {}                                 # ref -> the full title this process has shown (GET /titles answers only these)
_tr_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="titles")
_tr_asked: set = set()


def _translations_for(ctx: dict) -> None:
    """v0.6.8: the titles the page shows (the door, the tiles, the answer's picture) and the hours line, in a language other than the
    records', are asked of the guide's model in the background - once per title and language; the page has already been drawn with the
    originals and visitor.js fills the translations in when they are ready (GET /titles)."""
    if STUB or echo is None or not hasattr(echo, "translate_title"):
        return
    ui = ctx.get("ui")
    for w in [ctx.get("hero"), ctx.get("picture")] + list(ctx.get("explore") or []):
        if not w or not w.get("ref") or not w.get("full_title"):
            continue
        if len(_titles_seen) > 2000:
            _titles_seen.pop(next(iter(_titles_seen)))
        _titles_seen[str(w["ref"])] = w["full_title"]
        if w.get("tr_pending"):
            _ask_translation("title", w["full_title"], ui)
    if ctx.get("hours_pending") and ctx.get("hours_source"):
        _ask_translation("line", ctx["hours_source"], ui)


def _ask_translation(kind: str, text: str, ui: str) -> None:
    key = (kind, text, ui)
    if key in _tr_asked:
        return
    _tr_asked.add(key)

    def go():
        try:
            if kind == "title":
                echo.translate_title(text, ui)
            else:
                echo.translate_line(text, "en", ui)
        except Exception as ex:
            print(f"visitor: translation failed ({type(ex).__name__})", flush=True)
        finally:
            _tr_asked.discard(key)
    try:
        _tr_pool.submit(go)
    except RuntimeError:                                          # the process is stopping
        _tr_asked.discard(key)


@app.get("/titles")
def titles(lang: str = "", refs: str = "", hours: int = 0):
    """v0.6.8: what visitor.js fills in - the translations the guide already holds, for titles this page has shown. Reads the process's
    memory only: no model call, no search, nothing of the visitor's; no cookie, no-store."""
    out = {"titles": {}, "hours": None}
    if lang in core.LANGS and echo is not None and hasattr(echo, "cached_translation"):
        for r in [x for x in (refs or "").split(",") if x][:16]:
            ref = _clean_ref(r)
            title = _titles_seen.get(ref or "")
            tr = echo.cached_translation("title", title, lang) if title else None
            if tr and core._fold(tr) != core._fold(title):
                out["titles"][ref] = tr
        if hours:
            hi = core.hours_info(_hours_record(), lang)
            out["hours"] = hi["text"] if hi["ai"] else None
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


# ----------------------------------------------------------------------------- v0.4.1 (8 Oct 2026): the photograph on a tile
IMAGES_ACCOUNT_URL = os.environ.get("IMAGES_ACCOUNT_URL", "https://stmuseumdemo002.blob.core.windows.net")   # the museum's own container (the Workbench reads the same one)
IMAGES_CONTAINER = os.environ.get("IMAGES_CONTAINER", "images")
_img_cache: dict[str, bytes] = {}
_img_allowed: dict[str, tuple[float, bool]] = {}
_blob_cc = None


def _images():
    global _blob_cc
    if _blob_cc is None:
        from azure.storage.blob import ContainerClient
        _blob_cc = ContainerClient(IMAGES_ACCOUNT_URL, IMAGES_CONTAINER, credential=echo.credential())
    return _blob_cc


def _image_allowed(ref: str) -> bool:
    """A photograph reaches the public ONLY when the public copy says has_image - the sequence sets it when the photograph's own
    rights are clear (the museum's cleared photograph, or an open licence). Asked of the PUBLIC index, under the visitor's identity;
    remembered for thirty seconds (v0.6.4; was ten minutes). No record, no copy, no image."""
    now = time.time(); hit = _img_allowed.get(ref)
    if hit and now - hit[0] < CACHE_TTL_S:
        return hit[1]
    ok = False
    try:
        hits = echo.default_search("*", echo.visitor_filter(ref=ref) + " and has_image eq true", 1) or []
        ok = bool(hits)
    except Exception:
        ok = False
    _img_allowed[ref] = (now, ok)
    return ok


def _thumb_bytes(ref: str):
    """The thumbnail bytes when the public copy allows the photograph AND the museum's container holds it; None otherwise.
    A miss is remembered too, so a missing photograph costs one attempt, not one per visitor."""
    if STUB or echo is None or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", ref) or not _image_allowed(ref):
        return None
    key = f"{ref}/thumb"
    if key in _img_cache:
        return _img_cache[key]
    try:
        data = _images().get_blob_client(f"{ref}/thumb.jpg").download_blob().readall()
    except Exception:
        data = None
    _img_cache[key] = data
    if len(_img_cache) > 600:
        _img_cache.pop(next(iter(_img_cache)))
    return data


LARGE_W = int(os.environ.get("VISITOR_HERO_WIDTH", "1600"))     # the hero rendition; the thumbnail (480 px) stays for the tiles
_ORIGINAL_EXT = (".jpg", ".png", ".webp", ".tif", ".jpeg")


def _large_bytes(ref: str):
    """v0.6.1 (12 Oct 2026; Alex: "the artwork image in the background looks low res"): the hero was the 480-px tile thumbnail
    stretched across the screen. This serves a 1,600-px JPEG made from the photograph's ORIGINAL in the museum's container, under
    the same rule as the thumbnail (public copy says has_image; the container holds it). Made once per process and kept; when the
    image library is missing or the original cannot be read, the thumbnail is returned - never worse than before."""
    if STUB or echo is None or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", ref) or not _image_allowed(ref):
        return None
    key = f"{ref}/large"
    if key in _img_cache:
        return _img_cache[key]
    data = None
    try:
        from PIL import Image, ImageOps
        import io
        raw = None
        for ext in _ORIGINAL_EXT:
            try:
                raw = _images().get_blob_client(f"{ref}/original{ext}").download_blob().readall(); break
            except Exception:
                raw = None
        if raw:
            im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
            if im.mode not in ("RGB", "L"): im = im.convert("RGB")
            w, h = im.size
            if w > LARGE_W: im = im.resize((LARGE_W, max(1, round(h * LARGE_W / w))), Image.LANCZOS)
            out = io.BytesIO(); im.save(out, "JPEG", quality=82, optimize=True, progressive=True); data = out.getvalue()
    except Exception:
        data = None
    if data is None:
        data = _thumb_bytes(ref)
    _img_cache[key] = data
    if len(_img_cache) > 600:
        _img_cache.pop(next(iter(_img_cache)))
    return data


HERO_MIN_W = int(os.environ.get("VISITOR_HERO_MIN_WIDTH", "900"))   # below this the hero keeps the blurred wash and puts the picture on the label
_img_dims: dict[str, tuple[int, int]] = {}


def _large_dims(ref: str) -> tuple[int, int]:
    """v0.6.3 (12 Oct 2026): the real pixel size of the hero rendition, read once per process. The national catalogue's copies can be
    tiny (M1111160014032: 300 x 290) - measured live 12 Oct after two deploys still looked soft - so the page decides from the
    pixels, not from hope: full-width only when the picture is at least HERO_MIN_W wide; otherwise the wash of its colours stays
    and the sharp picture goes on the label at its own size. (0, 0) when the picture cannot be read."""
    if ref in _img_dims:
        return _img_dims[ref]
    dims = (0, 0)
    try:
        data = _large_bytes(ref)
        if data:
            from PIL import Image
            import io
            dims = Image.open(io.BytesIO(data)).size
    except Exception:
        dims = (0, 0)
    _img_dims[ref] = dims
    if len(_img_dims) > 600:
        _img_dims.pop(next(iter(_img_dims)))
    return dims


@app.get("/images/{ref}/large")
def image_large(ref: str):
    """The 1,600-px rendition for the lit hero (v0.6.1) - same rights rule as the thumbnail; 404 when not allowed or absent."""
    data = _large_bytes(ref)
    if data is None:
        return Response(status_code=404)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/images/{ref}/thumb")
def image_thumb(ref: str):
    """The 480 px thumbnail of a published work whose photograph is clear - from the museum's container, never an outside site.
    Missing or not allowed -> 404 (the page never links to a thumbnail it has not already fetched)."""
    data = _thumb_bytes(ref)
    if data is None:
        return Response(status_code=404)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.exception_handler(404)
def not_found(request: Request, exc):
    if request.url.path.startswith(("/images/", "/voice/")):     # v0.7.0: a voice route is never a page
        return Response(status_code=404)
    return RedirectResponse(url="/", status_code=303)
