"""Offline tests for the request traces - src/agents/app_telemetry.py (decision 9i, option b; 16 Oct 2026). No Azure, no network.
Run: python src/agents/tests/test_app_telemetry.py

Part 1 (every machine, standard library only): the switch (off unless APPLICATIONINSIGHTS_CONNECTION_STRING is set), the list of
what may leave, the cleaning, the last check before the exporter, and what the page and the host WOULD hand to OpenTelemetry
(capture() - the module's own output before the library) - with the real visitor questions of eval/ pushed into every field.
Part 2 (only where the package is installed - the dev box after `pip install azure-monitor-opentelemetry==1.8.11`): the same
records through the REAL OpenTelemetry SDK and the module's last check into the SDK's own in-memory exporter; the real Azure
Monitor exporter built (never sent to); the process-wide provider untouched. Where the package is missing, part 2 prints
"NOT RUN HERE" with its count - it is never imitated.
"""
import importlib.util, json, os, re, sys, threading

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS)
ENV_KEYS = ("APPLICATIONINSIGHTS_CONNECTION_STRING", "APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL", "APPLICATIONINSIGHTS_OPENTELEMETRY_RESOURCE_METRIC_DISABLED",
            "APIM_GATEWAY_URL", "APIM_MODELS_URL")   # 24c: the gateway's addresses too - a machine's own never install the header hook here
_saved_env = {k: os.environ.pop(k, None) for k in ENV_KEYS}          # hermetic: a machine's own setting never switches these tests on

_before = set(sys.modules)
import app_telemetry as T  # noqa: E402
_new_modules = set(sys.modules) - _before

failures, passed = [], []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    (passed if cond else failures).append(name)


def fresh():
    """Back to a just-imported module (the tests start and stop it several times)."""
    T.shutdown(); T.capture(None)
    T._state["value"] = "off (not started)"
    for k in T._stats:
        T._stats[k] = 0
    for k in ENV_KEYS:
        os.environ.pop(k, None)


FAKE_CS = "InstrumentationKey=00000000-0000-0000-0000-000000000000;IngestionEndpoint=https://ingest.invalid/"

# ----------------------------------------------------------------------------- 1 the switch
check("import: the module brings no OpenTelemetry or Azure package with it (standard library only)",
      not [m for m in _new_modules if m.split(".")[0] in ("opentelemetry", "azure")])
check("the package named for the dev box is the record's: azure-monitor-opentelemetry==1.8.11", T.PACKAGE == "azure-monitor-opentelemetry==1.8.11")
check("off by default: no connection string -> enabled() is False", T.enabled() is False)
os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"] = "   "
check("a blank connection string is no connection string (still off)", T.enabled() is False)
os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"] = FAKE_CS
check("the connection string set -> enabled() is True", T.enabled() is True)
fresh()
_threads = threading.active_count()
state = T.start("visitor-page", "visitor-v0.6.11 · 16 Oct 2026")
check("start() without the connection string -> 'off (no connection string)', no thread started, no library imported",
      state == "off (no connection string)" and threading.active_count() == _threads
      and not [m for m in set(sys.modules) - _before if m.split(".")[0] in ("opentelemetry", "azure")])
check("off: the three calls return False and nothing is counted",
      T.request("GET", "/ask", 200, 0.01) is False and T.question(1.0, "fr", "miss", "answered") is False
      and T.assistant("Folio", "ok", 3.0) is False and T.status() == {"state": "off (no connection string)", "sent": 0, "dropped": 0, "failed": 0})
fresh()
os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"] = "Endpoint=https://ingest.invalid/"
check("a connection string with no InstrumentationKey -> off, said so", T.start("agent-host", "host-v0.7.4") == "off (the connection string holds no InstrumentationKey)")
fresh()
os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"] = FAKE_CS
_blocked = {m: sys.modules.get(m) for m in ("opentelemetry", "azure.monitor")}
sys.modules["opentelemetry"] = None; sys.modules["azure.monitor"] = None   # the package absent, as on this machine before pip install
try:
    state = T.start("visitor-page", "visitor-v0.6.11")
finally:
    for m, v in _blocked.items():
        if v is None: sys.modules.pop(m, None)
        else: sys.modules[m] = v
check("the connection string set but the package missing -> 'off (package missing: pip install azure-monitor-opentelemetry==1.8.11)'; the page runs on",
      state == "off (package missing: pip install azure-monitor-opentelemetry==1.8.11)" and T._state["tracer"] is None
      and T.request("GET", "/", 200, 0.01) is False)
check("start() turns the exporter's own usage reports (statsbeat) off before anything is built",
      os.environ.get("APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL") == "true")
check("v1.0.1 start() turns the exporter's resource metric off too, before anything is built (it read the process-wide provider, which this module leaves alone, and logged an AttributeError traceback at every export - 33 in the visitor page's log on 20 Oct)",
      os.environ.get("APPLICATIONINSIGHTS_OPENTELEMETRY_RESOURCE_METRIC_DISABLED") == "true" and T.VERSION.startswith(("app-telemetry-v1.0.1", "app-telemetry-v1.1", "app-telemetry-v1.2")))   # [48: rewritten on purpose] v1.1.0 keeps v1.0.1's switch [24b: and v1.2.0]
fresh()

# ----------------------------------------------------------------------------- 2 the route template - never the path
ROUTES = [("/", "/"), ("/ask", "/ask"), ("/ask?q=Où est la Joconde ?&ref=M5052000127", "/ask"), ("/useful", "/useful"), ("/titles", "/titles"),
          ("/health", "/health"), ("/images/M5052000127/thumb", "/images/{ref}/thumb"), ("/images/000PE018902/large", "/images/{ref}/large"),
          ("/static/visitor.css", "/static/{path}"), ("/images/../../etc/passwd/thumb", "(other)"), ("/ask/Jean Dupont 06 12 34 56 78", "(other)"),
          ("/wp-login.php", "(other)"), ("/ask/", "(other)"), ("", "(other)"), (None, "(other)"), ("/images/Vénus pudique/thumb", "(other)")]
bad = [(p, T.route_template(p), want) for p, want in ROUTES if T.route_template(p) != want]
check(f"route_template: {len(ROUTES)} paths -> the page's templates; a query string, a name, a scanner's guess never pass" + (f" {bad}" if bad else ""), not bad)
check("every template route_template can return is on the list", all(t in T.PAGE_ROUTES for _, t in ROUTES))

# ----------------------------------------------------------------------------- 3 the list and the cleaning
REQ = {"http.request.method": "POST", "http.route": "/ask", "http.response.status_code": 200}
QUE = {"visitor.lang": "fr", "echo.cache": "miss", "echo.outcome": "answered"}
RUN = {"assistant.name": "Loupe", "assistant.outcome": "ok", "loupe.verdict": "needs_attention"}
check("the list: four kinds, twelve fields - request (method, route, status), question (language, cache, outcome), assistant (name, outcome, Loupe's verdict), the event store (system, operation, outcome)",
      {k: sorted(v) for k, v in T.ALLOWED.items()} == {"request": ["http.request.method", "http.response.status_code", "http.route"],
                                                        "question": ["echo.cache", "echo.outcome", "visitor.lang"],
                                                        "assistant": ["assistant.name", "assistant.outcome", "loupe.verdict"],
                                                        "store": ["db.operation", "db.system", "store.outcome"]})
check("no field on the list takes free text: every one is a closed list or a bounded number",
      all(isinstance(a, tuple) and (all(isinstance(x, str) for x in a) or (len(a) == 2 and all(isinstance(x, int) for x in a)))
          for spec in T.ALLOWED.values() for a in spec.values()))
check("the twelve languages are the page's (core.LANGS)", T.LANGS == ("fr", "en", "es", "de", "it", "pt", "nl", "zh", "ja", "ko", "ar", "ru"))
check("clean records pass as they are (request, question, Loupe with its verdict, Folio without one)",
      T.clean("request", REQ) == REQ and T.clean("question", QUE) == QUE and T.clean("assistant", RUN) == RUN
      and T.clean("assistant", {"assistant.name": "Folio", "assistant.outcome": "error"}) == {"assistant.name": "Folio", "assistant.outcome": "error"})
extra = dict(QUE, question="Où est la Joconde ?", answer="Salle 7", cookie="vs=abc", **{"client.address": "203.0.113.7", "url.full": "https://x/ask?q=a"})
check("unlisted keys are left behind: the question, the answer, a cookie, the address, the full URL never reach a span", T.clean("question", extra) == QUE)
BAD = [("request", dict(REQ, **{"http.route": "/ask?q=hello"})), ("request", dict(REQ, **{"http.route": "/images/M5052000127/thumb"})),
       ("request", dict(REQ, **{"http.response.status_code": 1000})), ("request", dict(REQ, **{"http.response.status_code": True})),
       ("request", dict(REQ, **{"http.response.status_code": "200"})), ("request", dict(REQ, **{"http.request.method": "post"})),
       ("question", dict(QUE, **{"visitor.lang": "Où est la Joconde ?"})), ("question", dict(QUE, **{"visitor.lang": "fr-FR"})),
       ("question", dict(QUE, **{"echo.cache": "vs=Zx81kQ"})), ("question", dict(QUE, **{"echo.outcome": "refused: shield (Jean Dupont)"})),
       ("question", {"visitor.lang": "fr", "echo.cache": "miss"}), ("assistant", dict(RUN, **{"assistant.name": "folio"})),
       ("assistant", {"assistant.name": "Folio", "assistant.outcome": "ok", "loupe.verdict": "clear"}),
       ("assistant", dict(RUN, **{"loupe.verdict": "le titre proposé ne reprend pas les mots du titre source"})),
       ("assistant", dict(RUN, **{"assistant.outcome": "ModuleNotFoundError: trace_v0"})), ("visitor", QUE), ("question", "fr")]
bad = [(k, f) for k, f in BAD if T.clean(k, f) is not None]
check(f"a listed field holding anything else drops the WHOLE record ({len(BAD)} cases: a query string, a raw path, a status of 1000 or True or '200', "
      "a question as the language, a cookie as the cache state, an error message as the outcome, Loupe's verdict on Folio, an unknown kind)" + (f" {bad}" if bad else ""), not bad)
r = T.record("request", dict(REQ, **{"http.response.status_code": 503}), 0.25)
check("record(): the request span is 'POST /ask', SERVER, 250 ms, an error when the status is 5xx",
      r == {"name": "POST /ask", "kind": "SERVER", "attributes": dict(REQ, **{"http.response.status_code": 503}), "duration_ns": 250_000_000, "error": True})
check("record(): a question is 'question', INTERNAL; an assistant run is named by the assistant, INTERNAL; 'error' outcomes are errors",
      T.record("question", QUE, 1.5)["name"] == "question" and T.record("question", QUE, 1.5)["kind"] == "INTERNAL"
      and T.record("question", dict(QUE, **{"echo.outcome": "error"}), 0.1)["error"] is True
      and T.record("assistant", RUN, 0.01)["name"] == "Loupe" and T.record("assistant", RUN, 0.01)["error"] is False
      and T.record("assistant", {"assistant.name": "Trace", "assistant.outcome": "error"}, 2)["error"] is True)
bad = [s for s in (-0.001, float("nan"), float("inf"), 3600.5, "1.2 s", None, "Où ?") if T.record("question", QUE, s) is not None]
check("record(): a duration that is not 0..3600 s (negative, NaN, infinite, text, None) drops the record", not bad)

# ----------------------------------------------------------------------------- 4 the last check before the exporter (plain values read from a span)
ok_cases = [("POST /ask", "SERVER", REQ), ("question", "INTERNAL", QUE), ("Loupe", "INTERNAL", RUN),
            ("Cachet", "INTERNAL", {"assistant.name": "Cachet", "assistant.outcome": "skipped"})]
check("span_is_clean: our four shapes pass", all(T.span_is_clean(n, k, a) for n, k, a in ok_cases))
NOT_OURS = [("chat gpt-5.4", "CLIENT", {"gen_ai.operation.name": "chat", "gen_ai.prompt": "Où est la Joconde ?"}),     # an Agent Framework span
            ("POST /ask", "SERVER", dict(REQ, **{"url.query": "q=Où est la Joconde ?"})),                            # one extra key
            ("GET /ask", "SERVER", REQ),                                                                              # name and fields disagree
            ("POST /ask", "INTERNAL", REQ),                                                                           # wrong kind
            ("question", "INTERNAL", dict(QUE, **{"visitor.lang": "Où est la Joconde ?"})),                          # a value off the list
            ("Folio", "INTERNAL", {"assistant.name": "Loupe", "assistant.outcome": "ok"}),
            ("HTTP GET", "CLIENT", {"http.request.method": "GET", "url.full": "https://srch-museum-public-frc.search.windows.net/indexes"}),
            ("", "INTERNAL", {}), (None, None, None)]
bad = [n for n, k, a in NOT_OURS if T.span_is_clean(n, k, a)]
check(f"span_is_clean: {len(NOT_OURS)} spans that are not exactly ours are dropped (another library's, an extra key, a wrong name or kind, a value off the list)" + (f" {bad}" if bad else ""), not bad)
check("span_is_clean: events (an exception recorded), links or a status message drop the span - an exception's message can quote a visitor",
      not T.span_is_clean("question", "INTERNAL", QUE, n_events=1) and not T.span_is_clean("question", "INTERNAL", QUE, n_links=1)
      and not T.span_is_clean("question", "INTERNAL", QUE, status_description="KeyError: 'Où est la Joconde ?'")
      and T.span_is_clean("question", "INTERNAL", QUE, status_description=None))

# ----------------------------------------------------------------------------- 5 real visitor questions pushed into every field (eval/, the runner's sets)
questions = []
for name in ("practical_core_questions.json", "adversarial_questions.json"):
    path = os.path.join(REPO, "eval", name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        questions += [q["question"] for q in ((data.get("questions") or data.get("items")) if isinstance(data, dict) else data) or [] if q.get("question")]
check(f"the real question sets are read ({len(questions)} questions from eval/practical_core_questions.json and eval/adversarial_questions.json)", len(questions) >= 40)
leaks = []
VALID = {"request": REQ, "question": QUE, "assistant": RUN,
         "store": {"db.system": "cosmosdb", "db.operation": "create", "store.outcome": "ok"}}   # [24b: rewritten on purpose] v1.2.0's fourth kind
for q in questions:
    for kind, spec in T.ALLOWED.items():
        for key in spec:
            if T.clean(kind, dict(VALID[kind], **{key: q})) is not None:
                leaks.append((kind, key, q))
    for p in (f"/ask?q={q}", f"/{q}", f"/images/{q}/thumb", f"/static/{q}"):
        if T.route_template(p) not in T.PAGE_ROUTES or q in T.route_template(p):
            leaks.append(("route", p))
check(f"every real question ({len(questions)}) put in every listed field ({sum(len(s) for s in T.ALLOWED.values())}) drops the record, and in a path gives a template only"
      + (f" {leaks[:3]}" if leaks else ""), not leaks and len(questions) >= 40)

# ----------------------------------------------------------------------------- 6 capture: what the page and the host WOULD hand to OpenTelemetry (switch off)
fresh()
sink = []
T.capture(sink)
q = "Je m'appelle Jean Dupont, 06 12 34 56 78 - où est la Vénus pudique ?"
T.request("POST", "/ask?q=" + q, 200, 0.0421)
T.request("GET", "/images/M5052000127/thumb", 404, 0.003)
T.question(1.234, "fr", None, "answered")
T.question(0.0001, "fr", "skipped", "refused")
T.assistant("Folio", "ok", 12.5)
T.assistant("Loupe", "ok", 0.004, verdict="minor")
T.assistant("Trace", "error", 1.0)
T.question(0.2, "fr", q, "answered")                                    # a value off the list: dropped whole
T.capture(None)
check("capture: seven records as they would leave - the route templates, the statuses, the durations; 'none' for no cache; the off-list one dropped and counted",
      [(r["name"], r["attributes"]) for r in sink] == [
          ("POST /ask", {"http.request.method": "POST", "http.route": "/ask", "http.response.status_code": 200}),
          ("GET /images/{ref}/thumb", {"http.request.method": "GET", "http.route": "/images/{ref}/thumb", "http.response.status_code": 404}),
          ("question", {"visitor.lang": "fr", "echo.cache": "none", "echo.outcome": "answered"}),
          ("question", {"visitor.lang": "fr", "echo.cache": "skipped", "echo.outcome": "refused"}),
          ("Folio", {"assistant.name": "Folio", "assistant.outcome": "ok"}),
          ("Loupe", {"assistant.name": "Loupe", "assistant.outcome": "ok", "loupe.verdict": "minor"}),
          ("Trace", {"assistant.name": "Trace", "assistant.outcome": "error"})]
      and [r["duration_ns"] for r in sink][:3] == [42_100_000, 3_000_000, 1_234_000_000] and T.status()["dropped"] == 1 and T.status()["sent"] == 0)
def tokens(text):
    return {t for t in re.split(r"[^\w']+", str(text).casefold()) if t}


words = tokens(q)
out_tokens = set().union(*[tokens(r["name"]) | set().union(*[tokens(k) | tokens(v) for k, v in r["attributes"].items()]) for r in sink])
check(f"capture: no word of the visitor's question ({len(words)} words: a name, a telephone number, the work) is among the words of anything that would leave",
      len(words) >= 12 and not words & out_tokens)
fresh()

# ----------------------------------------------------------------------------- 7b v1.1.0 (21 Oct 2026, unit 48): an app's own route templates (the Workbench)
fresh(); T.register_routes(())
_wb = ["/", "/health", "/objects/{ref}", "/objects/{ref}/loan/{req_seq}/agreement", "/partnerships/{pid}/agreement", "/plan.csv", "/sources/allowed-sites.json"]
check("register_routes keeps template-shaped strings only - a query string, a space, a non-string or a bare word is left out",
      T.register_routes(_wb + ["/objects/x?ref=1", "/objects/{ref} x", 7, None, "objects", "/" + "a" * 300]) == len(_wb)
      and set(T._EXTRA_ROUTES) == set(_wb) and T.register_routes(_wb) == len(_wb))
_sink = []; T.capture(_sink)
T.request_route("get", "/objects/{ref}", 200, 0.25)
T.request_route("POST", "/objects/{ref}/loan/{req_seq}/agreement", 404, 0.01)
T.request_route("GET", "/objects/M1111160020167", 200, 0.1)          # a path, not a template: never sent as it is
T.request_route("GET", None, 404, 0.02)                              # no route matched
T.request_route("DELETE", "/objects/{ref}", 200, 0.1)                # not a method on the list: dropped
check("request_route: a registered template travels as the route; a path, a missing route -> \"(other)\"; a method off the list is dropped",
      [(r["name"], r["attributes"]["http.route"], r["attributes"]["http.response.status_code"]) for r in _sink]
      == [("GET /objects/{ref}", "/objects/{ref}", 200), ("POST /objects/{ref}/loan/{req_seq}/agreement", "/objects/{ref}/loan/{req_seq}/agreement", 404),
          ("GET (other)", "(other)", 200), ("GET (other)", "(other)", 404)])
check("no record carries the path or a reference: M1111160020167 appears nowhere", "M1111160020167" not in json.dumps(_sink))
check("the exporter's last check accepts a registered template and refuses one that is not registered",
      T.span_is_clean("GET /objects/{ref}", "SERVER", {"http.request.method": "GET", "http.route": "/objects/{ref}", "http.response.status_code": 200})
      and not T.span_is_clean("GET /secret/{x}", "SERVER", {"http.request.method": "GET", "http.route": "/secret/{x}", "http.response.status_code": 200}))
check("the visitor page's mapping is unchanged: a Workbench path through request() is still \"(other)\"; its own routes still map",
      T.route_template("/objects/{ref}") == "(other)" and T.route_template("/objects/M1") == "(other)" and T.route_template("/ask") == "/ask")
fresh()
check("off, request_route sends and records nothing", T.request_route("GET", "/objects/{ref}", 200, 0.1) is False and T.status()["sent"] == 0)
T.register_routes(())

# ----------------------------------------------------------------------------- 7 the switch's other ends: the infra script and the workbook's section 7
_ps = os.path.join(REPO, "infra", "app-telemetry.ps1")
_ps_text = open(_ps, encoding="utf-8").read() if os.path.exists(_ps) else ""
check("infra/app-telemetry.ps1 puts the module's one setting on both apps as a Key Vault reference (secretref -> keyvaultref, each app's own identity), -Off removes it; "
      "read-only by default; ASCII only and no 2>$null (Windows PowerShell 5.1)",
      f'$setting   = "{T.CONNECTION_ENV}"' in _ps_text and '"${setting}=secretref:${secret}"' in _ps_text and "keyvaultref:${secretUri},identityref:" in _ps_text
      and "--remove-env-vars $setting" in _ps_text and "$Probe = $true" in _ps_text and "ca-visitor-museum-demo-frc" in _ps_text and "ca-agents-museum-demo-frc" in _ps_text
      and all(ord(c) < 128 for c in _ps_text) and "2>$null" not in _ps_text.replace("no 2>$null", ""))
_wb = os.path.join(REPO, "infra", "workbook-operator.json")
_items = json.load(open(_wb, encoding="utf-8")).get("items", []) if os.path.exists(_wb) else []
_names = [i.get("name") for i in _items]
_q7 = [i["content"]["query"] for i in _items if str(i.get("name", "")).startswith("traces-")]
_props = set(re.findall(r"Properties\['([^']+)'\]", "\n".join(_q7)))
check("the operator workbook's section 7 (p50/p95 by language, cache hits, outcomes) sits before the footer and reads only what the module sends: the page's role, "
      "the 'question' records and their listed fields" + f" [fields read: {sorted(_props)}]",
      _names[-5:] == ["h-traces", "traces-languages", "traces-cache", "traces-outcomes", "footer"] and len(_q7) == 3
      and all("AppRoleName == 'visitor-page' and Name == 'question'" in q for q in _q7) and _props and _props <= set(T.ALLOWED["question"])
      and "percentile(DurationMs, 95)" in _q7[0])

# ----------------------------------------------------------------------------- 7c v1.2.2: the model client's own HTTP client, per request
import asyncio, types  # noqa: E402
fresh()
GW24 = "apim2-museum-demo-frc.azure-api.net"


class _Http:                                                      # an httpx-like client: send() and event_hooks with "request"
    def __init__(self): self.event_hooks = {"request": [], "response": []}
    async def send(self, request, **kw): return "sent"


class _SyncHttp:
    def __init__(self): self.event_hooks = {"request": [], "response": []}
    def send(self, request, **kw): return "sent"


class _Trap:                                                      # a property the walk must never read
    reads = 0
    @property
    def boom(self):
        _Trap.reads += 1
        raise RuntimeError("read")


class _Slots:
    __slots__ = ("inner",)
    def __init__(self, inner): self.inner = inner


class _U:
    def __init__(self, host): self.host = host


class _R:
    def __init__(self, host, headers=None): self.url, self.headers = _U(host), dict(headers or {})


_h1, _h2 = _Http(), _SyncHttp()
_ca = types.SimpleNamespace(); _cb = types.SimpleNamespace(a=_ca); _ca.b = _cb                    # a cycle
_model = types.SimpleNamespace(client=types.SimpleNamespace(openai=_Slots(types.SimpleNamespace(_client=_h1))),
                               extra={"pool": [_h2]}, trap=_Trap(), cycle=_ca)
_st_off = T.attach_trace_header(_model)
_pre_off = T.prepare_model_call(_model, f"https://{GW24}/models")
T.capture([])
_st_nohook = T.attach_trace_header(_model)                       # telemetry on, the header hook not installed
os.environ["APIM_GATEWAY_URL"] = f"https://{GW24}"
T._hook["hosts"] = T._gateway_hosts()                            # the hosts install_trace_header sets (no library patched here)
_st1 = T.attach_trace_header(_model)
_st2 = T.attach_trace_header(_model)
_hk1, _hk2 = _h1.event_hooks["request"], _h2.event_hooks["request"]
check("v1.2.2 attach_trace_header(): off (telemetry off, or the header hook off) the client is not touched; on, each httpx-like client "
      "inside the model client (through attributes, slots, a mapping, a list) gets ONE request event hook - async for an async send, "
      "plain for a plain one; a property is never read; a cycle ends; its state names the classes",
      _st_off == "off (telemetry off)" and _pre_off == ("off (telemetry off)", {}) and _st_nohook == "off (the header hook is off)"
      and _st1 == _st2 == "event hook on __main__._Http, __main__._SyncHttp" and len(_hk1) == len(_hk2) == 1
      and asyncio.iscoroutinefunction(_hk1[0]) and not asyncio.iscoroutinefunction(_hk2[0]) and _Trap.reads == 0
      and T.attach_trace_header(types.SimpleNamespace(x=1)) == "no HTTP client found in types.SimpleNamespace")
_seen = []
T.watch(_seen)
_a = T.begin()
_r_in, _r_other, _r_there, _r_out = _R(GW24.upper()), _R("srch-museum-public-frc.search.windows.net"), _R(GW24, {"traceparent": "00-" + "1" * 32 + "-" + "2" * 16 + "-01"}), _R(GW24)
with T.within(_a):
    asyncio.run(_hk1[0](_r_in)); _hk2[0](_r_other); asyncio.run(_hk1[0](_r_there))
asyncio.run(_hk1[0](_r_out))
T.watch(None)
_hk2[0](_R(GW24))                                                 # not watched: nothing recorded
check("v1.2.2 the event hook: the header while a span is current, to the gateway's hosts only (any case), never over one already there; "
      "watch() records each decision - the route, the client's class, a span current, the outcome, the thread and the task - and "
      "nothing else (no header, no address, no body); watch(None) stops it",
      _r_in.headers == {"traceparent": T.traceparent(_a)} and _r_other.headers == {} and _r_out.headers == {}
      and _r_there.headers["traceparent"].startswith("00-111")
      and [(s["route"], s["client"], s["span"], s["outcome"]) for s in _seen] == [
          ("event hook", "__main__._Http", True, "added"), ("event hook", "__main__._SyncHttp", True, "another host"),
          ("event hook", "__main__._Http", True, "there already"), ("event hook", "__main__._Http", False, "no span")]
      and all(set(s) == {"route", "client", "span", "outcome", "thread", "task"} for s in _seen)
      and _seen[0]["thread"] == threading.current_thread().name and bool(_seen[0]["task"]) and _seen[1]["task"] is None)
_b = T.begin()
_tp_b = T.traceparent(_b)
with T.within(_b):
    _sh_cur = T.span_headers(f"https://{GW24.upper()}/models")
_sh_ids = T.span_headers(f"https://{GW24}/models", _b)
_sh_none = T.span_headers(f"https://{GW24}/models")
_sh_other = T.span_headers("https://aif-museum-demo.openai.azure.com/", _b)
_sh_nourl = T.span_headers(None, _b)
_pre_on = T.prepare_model_call(_model, f"https://{GW24}/models", _b)
T._hook["hosts"] = ()
_sh_hookoff = T.span_headers(f"https://{GW24}/models", _b)
fresh()
_sh_off = T.span_headers(f"https://{GW24}/models", _b)
check("v1.2.2 span_headers(): the header for a call to the gateway's hosts (any case) made inside the span given, else the current one - "
      "{} with no span, for another host or no address, with the header hook off, or with telemetry off; prepare_model_call() gives "
      "the hook's state and the header per request together",
      _sh_cur == _sh_ids == {"traceparent": _tp_b} and _sh_none == _sh_other == _sh_nourl == _sh_hookoff == _sh_off == {}
      and _pre_on == ("event hook on __main__._Http, __main__._SyncHttp", {"traceparent": _tp_b}))
_vsrc = open(os.path.join(AGENTS, "app_telemetry.py"), encoding="utf-8").read()
check("v1.2.2 the version, v1.2.1's line kept; off, importing the module still imports nothing but the standard library",
      T.VERSION == "app-telemetry-v1.2.2-2026-10-22" and '# v1.2.1 line kept: VERSION = "app-telemetry-v1.2.1-2026-10-22"' in _vsrc
      and "\nimport contextvars, math, os, re, threading, time, urllib.parse\n" in _vsrc)

# ----------------------------------------------------------------------------- part 2: the real library (dev box)
REAL = []


def real(name):
    def deco(fn):
        REAL.append((name, fn)); return fn
    return deco


@real("R1 start(exporter=the SDK's in-memory exporter) -> 'on'; the process-wide tracer provider is NOT set (other libraries' spans cannot reach ours) "
      "[24c: rewritten on purpose - start() says the header hook's state after 'on': here 'trace header off (no APIM_GATEWAY_URL)']")
def _r1(ctx):
    from opentelemetry import trace
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    ctx["mem"] = InMemorySpanExporter()
    state = T.start("visitor-page", "visitor-v0.6.11 · 16 Oct 2026", exporter=ctx["mem"])
    return state == "on · trace header off (no APIM_GATEWAY_URL)" and T.status()["state"] == "on" and trace.get_tracer_provider() is not T._state["provider"]


@real("R2 the three calls through the real SDK and the last check: names, kinds, attributes exactly the cleaned ones, durations as measured, the service name and version on the resource")
def _r2(ctx):
    T.request("POST", "/ask?q=Où est la Joconde ?", 200, 0.042)
    T.question(1.5, "fr", "miss", "answered")
    T.assistant("Loupe", "ok", 0.01, verdict="clear")
    T._state["provider"].force_flush()
    spans = {s.name: s for s in ctx["mem"].get_finished_spans()}
    a, b, c = spans.get("POST /ask"), spans.get("question"), spans.get("Loupe")
    return (a is not None and b is not None and c is not None and dict(a.attributes) == REQ and a.kind.name == "SERVER"
            and dict(b.attributes) == QUE and b.kind.name == "INTERNAL" and dict(c.attributes) == {**RUN, "loupe.verdict": "clear"}
            and abs((a.end_time - a.start_time) - 42_000_000) < 1_000 and abs((b.end_time - b.start_time) - 1_500_000_000) < 1_000
            and a.resource.attributes.get("service.name") == "visitor-page" and a.parent is None)


@real("R3 an error outcome -> status ERROR with NO description (a message can quote a visitor)")
def _r3(ctx):
    T.question(0.3, "en", "none", "error")
    T._state["provider"].force_flush()
    s = [x for x in ctx["mem"].get_finished_spans() if x.name == "question" and x.attributes.get("echo.outcome") == "error"]
    return len(s) == 1 and s[0].status.status_code.name == "ERROR" and not s[0].status.description


@real("R4 a span made on the private provider by anything else (an Agent Framework-like chat span with a prompt) is dropped by the last check and counted")
def _r4(ctx):
    n0 = len(ctx["mem"].get_finished_spans()); d0 = T.status()["dropped"]
    sp = T._state["provider"].get_tracer("other").start_span("chat gpt-5.4", attributes={"gen_ai.prompt": "Où est la Joconde ?"}); sp.end()
    T._state["provider"].force_flush()
    return len(ctx["mem"].get_finished_spans()) == n0 and T.status()["dropped"] == d0 + 1


@real("R5 a span of ours carrying an exception event is dropped")
def _r5(ctx):
    n0 = len(ctx["mem"].get_finished_spans())
    sp = T._state["tracer"].start_span("question", attributes=dict(QUE)); sp.record_exception(KeyError("Où est la Joconde ?")); sp.end()
    T._state["provider"].force_flush()
    return len(ctx["mem"].get_finished_spans()) == n0


@real("R6 the process-wide tracer (what libraries use) never reaches the exporter")
def _r6(ctx):
    from opentelemetry import trace
    n0 = len(ctx["mem"].get_finished_spans())
    sp = trace.get_tracer("someone-else").start_span("GET /ask", attributes=dict(REQ, **{"http.request.method": "GET"})); sp.end()
    T._state["provider"].force_flush()
    return len(ctx["mem"].get_finished_spans()) == n0


@real("R7 shutdown() -> off; calls after it send nothing")
def _r7(ctx):
    T.shutdown()
    return T.status()["state"] == "off (stopped)" and T.question(1.0, "fr", "miss", "answered") is False


@real("R8 the real Azure Monitor exporter is built from a connection string with offline storage off - nothing exported, no network (the guard counts)")
def _r8(ctx):
    os.environ["APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL"] = "true"
    from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter
    ex = AzureMonitorTraceExporter(connection_string=FAKE_CS, disable_offline_storage=True)
    ok = ex is not None
    try:
        ex.shutdown()
    except Exception:
        pass
    return ok


@real("R9 the installed exporter reads APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL - the switch start() sets (its source names it)")
def _r9(ctx):
    spec = importlib.util.find_spec("azure.monitor.opentelemetry.exporter")
    root = os.path.dirname(spec.origin)
    for dirpath, _, files in os.walk(root):
        for fn in files:
            if fn.endswith(".py"):
                with open(os.path.join(dirpath, fn), encoding="utf-8", errors="ignore") as f:
                    if "APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL" in f.read():
                        return True
    return False


@real("R10 v1.0.1 the installed exporter skips its resource metric once start()'s switch is set - no 'Failed to derive Resource' traceback at export")
def _r10(ctx):
    os.environ["APPLICATIONINSIGHTS_OPENTELEMETRY_RESOURCE_METRIC_DISABLED"] = "true"
    from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter
    ex = AzureMonitorTraceExporter(connection_string=FAKE_CS, disable_offline_storage=True)
    try:
        if hasattr(ex, "_should_collect_otel_resource_metric"):
            return ex._should_collect_otel_resource_metric() is False
        spec = importlib.util.find_spec("azure.monitor.opentelemetry.exporter")     # an exporter without the method: its source must name the switch
        root = os.path.dirname(spec.origin)
        for dirpath, _, files in os.walk(root):
            for fn in files:
                if fn.endswith(".py"):
                    with open(os.path.join(dirpath, fn), encoding="utf-8", errors="ignore") as f:
                        if "APPLICATIONINSIGHTS_OPENTELEMETRY_RESOURCE_METRIC_DISABLED" in f.read():
                            return True
        return False
    finally:
        try:
            ex.shutdown()
        except Exception:
            pass


def _has(mod):
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


missing = [m for m in ("opentelemetry.sdk", "azure.monitor.opentelemetry.exporter") if not _has(m)]
if missing:
    note = f"part 2 (real library) NOT RUN HERE (no {', '.join(missing)}): {len(REAL)} checks - first run on the dev box after pip install {T.PACKAGE}"
    print("     " + note)
else:
    note = ""
    ctx = {}
    fresh()
    for name, fn in REAL:
        try:
            ok = bool(fn(ctx))
        except Exception as ex:
            ok = False; name += f"  [{type(ex).__name__}: {str(ex)[:200]}]"
        check(name, ok)
    fresh()

for k, v in _saved_env.items():
    os.environ.pop(k, None)
    if v is not None:
        os.environ[k] = v
print(f"\n{len(passed)} ok, {len(failures)} failed" + (f" · {note}" if note else ""))
sys.exit(1 if failures else 0)
