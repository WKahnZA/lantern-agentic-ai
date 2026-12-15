"""app_telemetry.py - Lantern (sample museum: MNAR) - request traces (decision 9i, option b; 16 Oct 2026)

One shared module for the visitor page (src/visitor/app/main.py, v0.6.11), the agent host (src/agents/host.py, v0.7.4) and, since
v1.1.0 (21 Oct 2026), the Workbench (src/workbench/app/main.py, v5.41.4; infra/deploy-workbench.ps1 copies this file into its image):
timings to Application Insights, and nothing else.

OFF unless APPLICATIONINSIGHTS_CONNECTION_STRING is set (infra/app-telemetry.ps1 sets it on both container apps as a Key Vault
reference). Off, this module uses the standard library only: nothing is imported, no thread starts, no connection opens, and
every call returns at once.

What may leave - the whole list (ALLOWED below; nothing else is ever put on a span):
  page, per request   "GET /ask" ...  the route TEMPLATE (never the path, never the query string), the method, the status code
                                      and the duration; the page's version travels once, as the service version
  Workbench, per request  "GET /objects/{ref}" ...  the same four, the template being the route FastAPI matched, and only a
                                      template the Workbench registered at start-up (register_routes) - never the path, never a
                                      person: the signed-in member of staff is not on the list
  page, per question  "question"      the time to answer, the answer's language (one of the page's twelve), the answer cache's
                                      state and the outcome
  host, per run       "Folio" ...     the assistant's name, its outcome, its duration and Loupe's verdict
  page and host, per event-store call  "cosmosdb create" ...  (v1.2.0) the operation (create, upsert, read ...), its outcome and its
                                      duration - never the container, the item, its id or its contents
Every value is a closed list or a bounded number - no field can hold free text - so a visitor's words, an answer, a cookie, an
address, an object's reference or an error message has nowhere to go. A field that is not on the list is never put on a span;
a record whose listed field holds anything else is not cut down and sent: it is dropped whole and counted.

When on: a PRIVATE tracer provider - the process-wide one is never set, so no other library's spans (the Agent Framework's,
the Azure SDK's, a web framework's) can reach this exporter; no instrumentation, no logs, no metrics, no live metrics, no
statsbeat, no offline storage. The exporter is wrapped by a last check that drops any span that is not exactly one of ours (an
unknown name, a key or value off the list, events, links or a status message) - "a span it can't clean is dropped".
Package (when on): azure-monitor-opentelemetry==1.8.11 - it brings the Azure Monitor exporter and the OpenTelemetry SDK; only
those two are used (configure_azure_monitor is NOT called: it would set the process-wide provider and instrument libraries).
If the package is missing, start() says so in one line and the app runs as before, telemetry off.

v1.2.0 (21 Oct 2026, unit 24b - tracker F-01, F-14): one visitor question in one trace. v1.1.0 started every span as a trace of its
own. Now the ids are chosen when a request or a run BEGINS (begin, child: random W3C ids, nothing else in them) and the span is
written with them when it ends, so the question span is nested under the page's request span and an assistant's event-store calls
under its run. While a span is current (within), calls to the gateway carry the W3C traceparent header - only to the gateway's own
host (APIM_GATEWAY_URL), only through httpx (the model clients'), never overwriting a header - so the gateway continues the trace
instead of starting its own; the hook is installed by start() when telemetry is on (trace_header() says its state). An event-store
call is a client span of its own (store; traced_store wraps a container's item calls): db.system "cosmosdb", the operation and its
outcome. Off, all of it does nothing: no ids, no header, the container returned as it is.

v1.2.1:
the header also goes on urllib calls to the gateway (urllib.request.urlopen: the answer cache's embeddings, the judge's and
Maquette's model calls), and to APIM_MODELS_URL's host when it is set (unit 57's AI Gateway URL) as well as APIM_GATEWAY_URL's;
the hook's state is said where it can be read: in the start-up line start() returns ("on · trace header on (traceparent to
<host>)") and in status() (the page's /health) while telemetry is on.

v1.2.2 (- F-01 live after 24c's deploy: still 3 of 5 hops; the probe's --local on the dev box: the guide's
model client "traceparent NOT sent: None", while the answer cache's urllib call carried the question span's): the class hook on
httpx's send is no longer the only way. A model call made inside a span is handed the span explicitly - its ids read on the
caller's thread (current()) and set again inside the coroutine that calls the model (within) - and the header is attached at the
model client's own HTTP client: attach_trace_header(client) finds the httpx client(s) held inside a model client (an agent, the
framework's client, the openai client - attributes only, never a property) and gives each a request event hook that reads the
current span; and span_headers() gives the header for the call to carry per request as well (the framework's run options,
openai's extra_headers), so a request sent from a task the framework owns carries it too. prepare_model_call() does both for a
call site. The same rules every time: only while a span
is current, only to the gateway's hosts, never over a header already there, never an error in the caller's path. watch(sink)
records each decision of the hooks - the route, the client's class, whether a span was current, the outcome, the thread and the
task; never a header, an address or a body - for the probe's --local and the tests; None stops it, and nothing is kept otherwise.

    import app_telemetry as telemetry
    telemetry.start("visitor-page", core.VERSION)              # once, at start-up -> "on · trace header on (...)" or "off (...)" for the log line
    telemetry.request("GET", request.url.path, 200, 0.042)     # the module keeps only the route template
    telemetry.question(1.8, "fr", "miss", "answered")
    telemetry.assistant("Loupe", "ok", 0.01, verdict="clear")
    telemetry.status()                                         # {"state": "on", "sent": n, "dropped": n, "failed": n, "trace_header": "on (...)"}
    ids = telemetry.begin()                                    # v1.2.0: a request or a run - its span's ids, chosen at the start
    with telemetry.within(telemetry.child(ids)) as q:          # the question, nested; the gateway calls inside carry traceparent
        ...; telemetry.question(1.8, "fr", "miss", "answered", ids=q)
    telemetry.request("POST", "/ask", 200, 2.1, ids=ids)
    container = telemetry.traced_store(container)              # each item call an event-store span under the current one
    ids = telemetry.current()                                  # v1.2.2: a model call - the span read on the caller's thread, then
    with telemetry.within(ids):                                # set inside the coroutine that calls the model
        state, headers = telemetry.prepare_model_call(client, url, ids)   # the event hook on its HTTP client; the header per request

Offline tests (src/agents/tests/test_app_telemetry.py) read what WOULD be handed to OpenTelemetry through capture(), the
module's own output before the library; the library side runs only where the package is installed (the dev box).
"""
import contextvars, math, os, re, threading, time, urllib.parse
from collections import namedtuple

VERSION = "app-telemetry-v1.2.2-2026-10-22"   # v1.2.2 (22 Oct 2026, unit 24d - F-01 live after 24c: the guide's model calls went without the header; the probe's --local: "traceparent NOT sent: None"): the header at the model client's own HTTP client (attach_trace_header: an httpx request event hook) and per request (span_headers; prepare_model_call does both), and the hooks' decisions watched for the probe (watch)
# v1.2.1 line kept: VERSION = "app-telemetry-v1.2.1-2026-10-22"   # v1.2.1 (22 Oct 2026, unit 24c): the traceparent header on urllib calls to the gateway too, and to APIM_MODELS_URL's host; the hook's state in the start-up line and in status()
# v1.2.0 line kept: VERSION = "app-telemetry-v1.2.0-2026-10-21"   # v1.2.0 (21 Oct 2026, unit 24b): one question in one trace - ids chosen at the start (begin, child, within), the traceparent header to the gateway, the event-store span (store, traced_store)
# v1.1.0 line kept: VERSION = "app-telemetry-v1.1.0-2026-10-21"   # v1.1.0 (21 Oct 2026, unit 48): the Workbench's route templates (register_routes, request_route)
# v1.0.1 line kept: VERSION = "app-telemetry-v1.0.1-2026-10-20"   # (20 Oct 2026): the exporter's resource metric switched off - see RESOURCE_METRIC_ENV
CONNECTION_ENV = "APPLICATIONINSIGHTS_CONNECTION_STRING"
GATEWAY_ENV = "APIM_GATEWAY_URL"                                # v1.2.0: the one host the traceparent header is sent to
MODELS_ENV = "APIM_MODELS_URL"                                  # v1.2.1: unit 57's AI Gateway URL, taken whole when set - its host gets the header too
STATSBEAT_ENV = "APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL"   # the exporter's own usage reports to Microsoft: off, so only our list leaves
RESOURCE_METRIC_ENV = "APPLICATIONINSIGHTS_OPENTELEMETRY_RESOURCE_METRIC_DISABLED"   # v1.0.1: the exporter's resource metric (_OTELRESOURCE_):
# off. It is not on our list, and it reads the PROCESS-WIDE provider, which this module deliberately leaves alone: the exporter then
# logged "Failed to derive Resource from Tracer Provider" with an AttributeError traceback at every export (: 33 in the
# visitor page's log in three hours; the spans were still sent). With the switch on, the exporter skips that step.
PACKAGE = "azure-monitor-opentelemetry==1.8.11"
MAX_SECONDS = 3600.0                                            # a duration outside 0..1 h is not a duration we measured: dropped

# ----------------------------------------------------------------------------- the list - everything that may leave
LANGS = ("fr", "en", "es", "de", "it", "pt", "nl", "zh", "ja", "ko", "ar", "ru")   # the page's twelve (core.LANGS, echo_v0.LANGS)
METHODS = ("GET", "POST", "HEAD")
PAGE_ROUTES = ("/", "/ask", "/useful", "/titles", "/health", "/images/{ref}/thumb", "/images/{ref}/large", "/static/{path}", "(other)")
CACHE_STATES = ("hit", "miss", "stale", "off", "bypass", "skipped", "slow", "none")   # echo_v0's cache states; "none" = no cache configured
QUESTION_OUTCOMES = ("answered", "refused", "error", "rate_limited", "stub")
ASSISTANTS = ("Folio", "Loupe", "Cachet", "Trace")
RUN_OUTCOMES = ("ok", "error", "skipped")
VERDICTS = ("clear", "minor", "needs_attention")                # Loupe's three (host.run_loupe)
STORE_SYSTEMS = ("cosmosdb",)                                   # v1.2.0: the event store (Azure Cosmos DB)
STORE_OPS = ("create", "upsert", "replace", "patch", "delete", "read")
STORE_OUTCOMES = ("ok", "error")

ALLOWED = {
    "request": {"http.request.method": METHODS, "http.route": PAGE_ROUTES, "http.response.status_code": (100, 599)},
    "question": {"visitor.lang": LANGS, "echo.cache": CACHE_STATES, "echo.outcome": QUESTION_OUTCOMES},
    "assistant": {"assistant.name": ASSISTANTS, "assistant.outcome": RUN_OUTCOMES, "loupe.verdict": VERDICTS},
    "store": {"db.system": STORE_SYSTEMS, "db.operation": STORE_OPS, "store.outcome": STORE_OUTCOMES},   # v1.2.0
}
OPTIONAL = {"loupe.verdict"}                                     # every other listed field must be there, or the record is dropped
SPAN_KIND = {"request": "SERVER", "question": "INTERNAL", "assistant": "INTERNAL", "store": "CLIENT"}

_ROUTES = [(re.compile(r"/"), "/"), (re.compile(r"/ask"), "/ask"), (re.compile(r"/useful"), "/useful"), (re.compile(r"/titles"), "/titles"),
           (re.compile(r"/health"), "/health"), (re.compile(r"/images/[A-Za-z0-9._-]{1,64}/thumb"), "/images/{ref}/thumb"),
           (re.compile(r"/images/[A-Za-z0-9._-]{1,64}/large"), "/images/{ref}/large"), (re.compile(r"/static/[A-Za-z0-9._/-]{1,200}"), "/static/{path}")]


# v1.1.0 (21 Oct 2026): an app's own route templates, registered once at start-up (the Workbench: FastAPI's app.routes). Only these
# may travel as http.route besides PAGE_ROUTES; a template is code, never a request's data, and its shape is checked.
_EXTRA_ROUTES: tuple = ()
_TEMPLATE = re.compile(r"/[A-Za-z0-9_./{}-]{0,200}")


def register_routes(templates) -> int:
    """v1.1.0: the route TEMPLATES an app declares - "/objects/{ref}", never a path - kept as a closed list beside PAGE_ROUTES. A
    value that is not template-shaped (a query string, a space, not a string) is left out. Returns how many are registered."""
    global _EXTRA_ROUTES
    _EXTRA_ROUTES = tuple(sorted({t for t in (templates or []) if isinstance(t, str) and _TEMPLATE.fullmatch(t)}))
    return len(_EXTRA_ROUTES)


def route_template(path) -> str:
    """The visitor page's route template for a request path - never the path itself; anything that is not one of the page's
    routes (a scanner's guess, a trailing slash, a work reference the images route would refuse) is "(other)"."""
    p = str(path or "").split("?", 1)[0].split("#", 1)[0]
    for rx, template in _ROUTES:
        if rx.fullmatch(p):
            return template
    return "(other)"


def clean(kind: str, fields: dict) -> dict | None:
    """The listed fields of one record, each value checked against its list; None when the record cannot be made clean (a listed
    field holding anything else, a required field missing, Loupe's verdict on another assistant). Unlisted keys are left behind."""
    spec = ALLOWED.get(kind)
    if spec is None or not isinstance(fields, dict):
        return None
    out = {}
    for key, allowed in spec.items():
        if key == "http.route":
            allowed = allowed + _EXTRA_ROUTES                     # v1.1.0: the registered templates, a closed list too
        if key not in fields or fields[key] is None:
            if key in OPTIONAL:
                continue
            return None
        value = fields[key]
        if isinstance(allowed, tuple) and len(allowed) == 2 and all(isinstance(a, int) for a in allowed):
            if isinstance(value, bool) or not isinstance(value, int) or not allowed[0] <= value <= allowed[1]:
                return None
        elif not (isinstance(value, str) and value in allowed):
            return None
        out[key] = value
    if "loupe.verdict" in out and out.get("assistant.name") != "Loupe":
        return None
    return out


def span_name(kind: str, attrs: dict) -> str:
    if kind == "request":
        return f"{attrs['http.request.method']} {attrs['http.route']}"
    if kind == "question":
        return "question"
    if kind == "store":
        return f"{attrs['db.system']} {attrs['db.operation']}"
    return attrs["assistant.name"]


def record(kind: str, fields: dict, seconds) -> dict | None:
    """What one call hands to OpenTelemetry: {name, kind, attributes, duration_ns, error} - or None (dropped)."""
    attrs = clean(kind, fields)
    if attrs is None:
        return None
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(s) and 0.0 <= s <= MAX_SECONDS):
        return None
    error = ((kind == "request" and attrs["http.response.status_code"] >= 500) or attrs.get("echo.outcome") == "error"
             or attrs.get("assistant.outcome") == "error" or attrs.get("store.outcome") == "error")
    return {"name": span_name(kind, attrs), "kind": SPAN_KIND[kind], "attributes": attrs, "duration_ns": int(round(s * 1e9)), "error": error}


def kind_of(name: str) -> str | None:
    if name == "question":
        return "question"
    if name in ASSISTANTS:
        return "assistant"
    if name.split(" ", 1)[0] in STORE_SYSTEMS:
        return "store"
    if " " in name and name.split(" ", 1)[0] in METHODS:
        return "request"
    return None


def span_is_clean(name, span_kind, attributes, n_events=0, n_links=0, status_description=None) -> bool:
    """The exporter's last check, on plain values read from a finished span: exactly one of our records - its name, its kind, its
    listed fields and nothing else; no events, no links, no status message. Anything else is dropped before the exporter."""
    kind = kind_of(str(name or ""))
    if kind is None or n_events or n_links or status_description:
        return False
    attrs = dict(attributes or {})
    if clean(kind, attrs) != attrs:
        return False
    return span_name(kind, attrs) == name and SPAN_KIND[kind] == str(span_kind or "")


# ----------------------------------------------------------------------------- the switch and the state
_lock = threading.Lock()
_state = {"value": "off (not started)", "tracer": None, "provider": None, "capture": None}
_stats = {"sent": 0, "dropped": 0, "failed": 0}


def connection_string() -> str:
    return os.environ.get(CONNECTION_ENV, "").strip()


def enabled() -> bool:
    """The switch: on only when the connection string is set (and start() has run)."""
    return bool(connection_string())


def _count(key: str, n: int = 1) -> None:
    with _lock:
        _stats[key] += n


def status() -> dict:
    """The state and the counts; v1.2.1: with the header hook's state while telemetry is on (the page's /health shows it)."""
    with _lock:
        out = {"state": _state["value"], **_stats}
        if _state["tracer"] is not None:
            out["trace_header"] = _hook["state"]
        return out


def _line() -> str:
    """v1.2.1: the state for a start-up line - "on · trace header on (traceparent to <host>)" (or "... · trace header off (why)"),
    else "off (<why>)" as before. The header hook's state was said nowhere until v1.2.1 (F-01 live, 22 Oct)."""
    return _state["value"] + (f" · trace header {_hook['state']}" if _state["value"] == "on" else "")


def capture(sink: list | None) -> None:
    """Offline tests: every record that WOULD be handed to OpenTelemetry is appended to `sink` (None stops it). Nothing is sent
    by this; with the switch off it is the only place a record goes."""
    _state["capture"] = sink


def start(service: str, version: str, exporter=None) -> str:
    """Once per process, at start-up. Returns the state for the start-up line: "on", or "off (<why>)" - the connection string
    absent, unusable, the package missing, or the start failing (its type only, never a message). `exporter` (the dev box's
    real-library test) replaces the Azure Monitor exporter, still behind the last check. v1.2.1: "on" is followed by the header
    hook's state - "on · trace header on (traceparent to <host>)" - so the page's, the host's and the Workbench's start-up lines
    say it (status()["state"] stays "on")."""
    with _lock:
        if _state["tracer"] is not None:
            return _line()
        cs = connection_string()
        if not cs and exporter is None:
            _state["value"] = "off (no connection string)"
        elif exporter is None and "instrumentationkey=" not in cs.lower():
            _state["value"] = "off (the connection string holds no InstrumentationKey)"
        else:
            try:
                _state["tracer"], _state["provider"] = _pipeline(cs, service, version, exporter)
                _state["value"] = "on"
                install_trace_header()                            # v1.2.0: the traceparent header to the gateway (trace_header() says)
            except ImportError:
                _state["value"] = f"off (package missing: pip install {PACKAGE})"
            except Exception as ex:                               # never a message: it could carry the connection string
                _state["value"] = f"off (start failed: {type(ex).__name__})"
        return _line()


def shutdown() -> None:
    """Flush and stop (the provider also does this at exit)."""
    with _lock:
        provider, _state["provider"], _state["tracer"] = _state["provider"], None, None
        _state["value"] = "off (stopped)"
    if provider is not None:
        try:
            provider.shutdown()
        except Exception:
            pass


def _pipeline(cs: str, service: str, version: str, exporter=None):
    os.environ.setdefault(STATSBEAT_ENV, "true")
    os.environ.setdefault(RESOURCE_METRIC_ENV, "true")          # v1.0.1: no resource metric (not on our list; it logged a traceback per export)
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
    from opentelemetry.sdk.trace.sampling import ALWAYS_ON
    from opentelemetry.sdk.trace.id_generator import IdGenerator, RandomIdGenerator

    class PresetIds(IdGenerator):
        """v1.2.0: the ids chosen when the request or the run began (begin, child), so a span written at its end is the one the
        nested spans and the gateway's traceparent already name; random when none was chosen."""
        def __init__(self):
            self._random = RandomIdGenerator()

        def generate_span_id(self):
            return getattr(_preset, "span", None) or self._random.generate_span_id()

        def generate_trace_id(self):
            return getattr(_preset, "trace", None) or self._random.generate_trace_id()

    class CheckedExporter(SpanExporter):
        """The last check before the wire: only spans that are exactly one of our records pass."""
        def __init__(self, inner):
            self._inner = inner

        def export(self, spans):
            keep = [s for s in spans if span_is_clean(s.name, getattr(s.kind, "name", ""), s.attributes, len(s.events or ()),
                                                      len(s.links or ()), getattr(s.status, "description", None))]
            if len(keep) < len(spans):
                _count("dropped", len(spans) - len(keep))
            return self._inner.export(keep) if keep else SpanExportResult.SUCCESS

        def shutdown(self):
            return self._inner.shutdown()

        def force_flush(self, timeout_millis: int = 30000):
            flush = getattr(self._inner, "force_flush", None)
            return flush(timeout_millis) if flush else True

    if exporter is None:
        from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter
        exporter = AzureMonitorTraceExporter(connection_string=cs, disable_offline_storage=True)
    provider = TracerProvider(resource=Resource({"service.name": str(service), "service.version": str(version)}), sampler=ALWAYS_ON,
                              id_generator=PresetIds())
    provider.add_span_processor(BatchSpanProcessor(CheckedExporter(exporter)))
    return provider.get_tracer("app_telemetry", VERSION), provider


# ----------------------------------------------------------------------------- v1.2.0: one question, one trace
SpanIds = namedtuple("SpanIds", "trace_id span_id parent_id")   # W3C ids as lower-case hex (32, 16, 16 or None) - random, nothing else
_current = contextvars.ContextVar("app_telemetry_current", default=None)
_preset = threading.local()                                     # the ids the next span is written with (read by the provider's id generator)
_hook = {"state": "off (not installed)", "hosts": ()}           # v1.2.1: the hosts read by the installed hooks at each call (the last install's)


def _on() -> bool:
    return _state["tracer"] is not None or _state["capture"] is not None


def _hex(n_bytes: int) -> str:
    while True:
        h = os.urandom(n_bytes).hex()
        if int(h, 16):                                            # W3C: an id of all zeros is invalid
            return h


def begin() -> SpanIds | None:
    """A span that starts a trace (the page's request, an assistant's run): its ids, chosen now; None while telemetry is off."""
    return SpanIds(_hex(16), _hex(8), None) if _on() else None


def child(parent: SpanIds | None = None) -> SpanIds | None:
    """A span nested under `parent` - else under the current span, else a new trace. None while telemetry is off."""
    if not _on():
        return None
    parent = parent or _current.get()
    return SpanIds(parent.trace_id, _hex(8), parent.span_id) if parent is not None else begin()


def current() -> SpanIds | None:
    return _current.get()


class within:
    """with within(ids): the calls made inside belong to that span - the gateway calls carry its traceparent, the event-store spans
    are nested under it. within(None) does nothing."""
    def __init__(self, ids: SpanIds | None):
        self.ids, self._token = ids, None

    def __enter__(self):
        if self.ids is not None:
            self._token = _current.set(self.ids)
        return self.ids

    def __exit__(self, *exc):
        if self._token is not None:
            _current.reset(self._token)
        return False


def traceparent(ids: SpanIds | None = None) -> str | None:
    """The W3C header for a call made inside `ids` (else the current span): version 00, the trace, the calling span, sampled."""
    ids = ids or _current.get()
    return f"00-{ids.trace_id}-{ids.span_id}-01" if ids is not None else None


def _host_of(url: str) -> str:
    try:
        return (urllib.parse.urlsplit((url or "").strip()).hostname or "").lower()
    except ValueError:
        return ""


def _gateway_host() -> str:
    return _host_of(os.environ.get(GATEWAY_ENV, ""))


def _gateway_hosts() -> tuple:
    """v1.2.1: the hosts the header goes to - APIM_GATEWAY_URL's, and APIM_MODELS_URL's when it is set and another (unit 57: the
    guide's, Folio's and the judge's model calls go to APIM_MODELS_URL taken whole). Lower case; none without APIM_GATEWAY_URL."""
    first = _gateway_host()
    if not first:
        return ()
    models = _host_of(os.environ.get(MODELS_ENV, ""))
    return (first,) + ((models,) if models and models != first else ())


def _as_hosts(hosts) -> tuple:
    return (hosts.lower(),) if isinstance(hosts, str) else tuple(hosts or ())


_watch = {"sink": None}                                         # v1.2.2: watch() - the hooks' decisions, for the probe and the tests


def watch(sink: list | None) -> None:
    """v1.2.2: each decision of the header hooks is appended to `sink` - {"route", "client", "span", "outcome", "thread", "task"}:
    the hook (httpx send, event hook, urllib), the client's class, whether a span was current, what it did (added, there already,
    no span, another host, unreadable), the thread's name and the asyncio task's (None outside one). Never a header, an address or
    a body. For eval/gateway_trace_probe.py --local and the tests; None stops it. Nothing is recorded otherwise."""
    _watch["sink"] = sink


def _label(obj) -> str:
    cls = obj if isinstance(obj, type) else type(obj)
    return f"{getattr(cls, '__module__', '?')}.{getattr(cls, '__qualname__', cls.__name__)}"


def _note(route: str, who, outcome: str) -> None:
    sink = _watch["sink"]
    if sink is None:
        return
    try:
        task = None
        try:
            import asyncio
            t = asyncio.current_task()
            task = t.get_name() if t is not None else None
        except RuntimeError:                                      # no running loop: a thread's own call
            task = None
        sink.append({"route": route, "client": who if isinstance(who, str) or who is None else _label(who),
                     "span": _current.get() is not None, "outcome": outcome,
                     "thread": threading.current_thread().name, "task": task})
    except Exception:
        pass


def _add_traceparent(request, hosts) -> str:
    """An httpx request: the header while a span is current, to the gateway's hosts only (any case), never over one already there.
    v1.2.2: says what it did - "added", "there already", "no span", "another host" or "unreadable" (watch() records it)."""
    try:
        if str(getattr(getattr(request, "url", None), "host", "") or "").lower() not in _as_hosts(hosts):
            return "another host"
        if "traceparent" in request.headers:                      # a header already there is never overwritten
            return "there already"
        ids = _current.get()
        if ids is None:
            return "no span"
        request.headers["traceparent"] = traceparent(ids)
        return "added"
    except Exception:                                             # the call goes on without the header
        return "unreadable"


def _add_traceparent_urllib(url, hosts, request_cls):
    """v1.2.1: a urllib call (a Request, or an address as text) - the same rule; an address becomes a Request with the header,
    its data still given to urlopen as before. Anything the hook cannot read goes on unchanged. v1.2.2: returns (what urlopen is
    given, what the hook did)."""
    try:
        ids = _current.get()
        if ids is None:
            return url, "no span"
        full = url if isinstance(url, str) else getattr(url, "full_url", "")
        if _host_of(full) not in _as_hosts(hosts):
            return url, "another host"
        req = request_cls(url) if isinstance(url, str) else url
        if req.has_header("Traceparent"):                         # urllib keeps header names capitalised: never over one already there
            return req, "there already"
        req.add_header("Traceparent", traceparent(ids))
        return req, "added"
    except Exception:                                             # the call goes on without the header
        return url, "unreadable"


def _wrap_send(orig, is_async: bool):
    if is_async:
        async def send(self, request, *args, **kwargs):
            _note("httpx send", self, _add_traceparent(request, _hook["hosts"]))
            return await orig(self, request, *args, **kwargs)
    else:
        def send(self, request, *args, **kwargs):
            _note("httpx send", self, _add_traceparent(request, _hook["hosts"]))
            return orig(self, request, *args, **kwargs)
    send._app_telemetry = True
    send.__wrapped__ = orig
    return send


def _wrap_urlopen(orig, request_cls):
    def urlopen(url, *args, **kwargs):
        url, outcome = _add_traceparent_urllib(url, _hook["hosts"], request_cls)
        _note("urllib", "urllib.request.urlopen", outcome)
        return orig(url, *args, **kwargs)
    urlopen._app_telemetry = True
    urlopen.__wrapped__ = orig
    return urlopen


def install_trace_header(httpx_module=None, urllib_module=None) -> str:
    """The traceparent header on every call to the gateway's hosts made while a span is current: through httpx (the guide's and the
    assistants' model clients) and, v1.2.1, through urllib.request.urlopen (the answer cache's embeddings, the judge's and
    Maquette's model calls). Installed once by start() when telemetry is on; returns its state. `urllib_module` defaults to the
    standard library's urllib.request (a stand-in in the tests)."""
    hosts = _gateway_hosts()
    _hook["hosts"] = hosts                                        # v1.2.1: every hook installed in this process reads these at each call
    if not hosts:
        _hook["state"] = f"off (no {GATEWAY_ENV})"
        return _hook["state"]
    if httpx_module is None:
        try:
            import httpx as httpx_module
        except ImportError:                                       # v1.2.1: urllib still carries it
            httpx_module = None
    for cls, is_async in ((getattr(httpx_module, "Client", None), False), (getattr(httpx_module, "AsyncClient", None), True)):
        orig = getattr(cls, "send", None)
        if orig is not None and not getattr(orig, "_app_telemetry", False):
            cls.send = _wrap_send(orig, is_async)
    if urllib_module is None:
        import urllib.request as urllib_module
    orig = getattr(urllib_module, "urlopen", None)
    if orig is not None and not getattr(orig, "_app_telemetry", False):
        urllib_module.urlopen = _wrap_urlopen(orig, getattr(urllib_module, "Request"))
    _hook["state"] = f"on (traceparent to {', '.join(hosts)})"
    return _hook["state"]


def trace_header() -> str:
    """The header hook's state, for a start-up line: 'on (traceparent to <host>)' or 'off (why)' - v1.2.1: start() and status() say it."""
    return _hook["state"]


# ----------------------------------------------------------------------------- v1.2.2: the model client's own HTTP client, and per request
_SCALARS = (str, bytes, bytearray, int, float, complex, bool, type(None))
WALK_DEPTH, WALK_LIMIT = 5, 1000                                  # attributes read at most 5 deep, 1,000 objects: a model client is shallow
_SKIP_MODULES = ("asyncio", "_asyncio", "threading", "_thread", "concurrent", "selectors", "socket", "ssl", "logging",
                 "weakref", "_weakref", "typing", "inspect", "ctypes")   # an event loop, a lock, a logger: never where a client is kept


def _is_http_client(obj) -> bool:
    """An httpx client, by what it has (any httpx build, the openai SDK's own subclass): a send() and event_hooks with 'request'."""
    try:
        return (isinstance(getattr(type(obj), "event_hooks", None), property) or "event_hooks" in getattr(obj, "__dict__", {})) \
            and callable(getattr(obj, "send", None)) and isinstance(obj.event_hooks, dict) and "request" in obj.event_hooks
    except Exception:
        return False


def _inside(obj) -> list:
    """The values an object holds - its instance attributes (vars(), never a property: nothing runs), its slots, a mapping's values,
    a list's or a tuple's items."""
    if isinstance(obj, dict):
        return list(obj.values())
    if isinstance(obj, (list, tuple, set, frozenset)):
        return list(obj)
    out = []
    try:
        out.extend(vars(obj).values())
    except TypeError:
        pass
    for cls in type(obj).__mro__:
        for name in getattr(cls, "__slots__", ()) if isinstance(getattr(cls, "__slots__", ()), (tuple, list)) else ():
            try:
                out.append(object.__getattribute__(obj, name))
            except Exception:
                pass
    return out


def _http_clients(root, depth: int = WALK_DEPTH, limit: int = WALK_LIMIT) -> list:
    """The httpx clients held inside a model client (an agent -> the framework's client -> the openai client -> its httpx client),
    found by reading what each object holds, breadth first; never an import or a call."""
    found, seen, level, n = [], {id(root)}, [root], 0
    for _ in range(depth + 1):
        nxt = []
        for obj in level:
            if _is_http_client(obj):
                found.append(obj)
                continue
            for v in _inside(obj):
                if isinstance(v, _SCALARS) or isinstance(v, type) or id(v) in seen \
                        or type(v).__name__ in ("module", "function", "method", "builtin_function_or_method", "coroutine", "generator") \
                        or str(getattr(type(v), "__module__", "") or "").split(".")[0] in _SKIP_MODULES:
                    continue
                seen.add(id(v)); n += 1
                if n > limit:
                    return found
                nxt.append(v)
        level = nxt
        if not level:
            break
    return found


def _event_hook(label: str, is_async: bool):
    """The request event hook given to one HTTP client: the header while a span is current - the same rule as the send hook."""
    if is_async:
        async def hook(request):
            _note("event hook", label, _add_traceparent(request, _hook["hosts"]))
    else:
        def hook(request):
            _note("event hook", label, _add_traceparent(request, _hook["hosts"]))
    hook._app_telemetry = True
    return hook


def attach_trace_header(client) -> str:
    """event hook (once) that adds the traceparent header while a span is current, to the gateway's hosts only, never over one already
    there. Returns its state for a line: "event hook on <class>", "no HTTP client found in <class>" (the header per request is
    then the only way), or "off (...)" while telemetry or the header hook is off (the client is not touched). Never an error."""
    try:
        if not _on():
            return "off (telemetry off)"
        if not _hook["hosts"]:
            return "off (the header hook is off)"
        found = _http_clients(client)
        if not found:
            return f"no HTTP client found in {_label(client)}"
        names = []
        for http in found:
            names.append(_label(http))
            hooks = http.event_hooks
            req = list(hooks.get("request") or [])
            if any(getattr(h, "_app_telemetry", False) for h in req):
                continue
            import inspect                                        # the standard library, only once a client is found
            send = getattr(type(http), "send", None)
            is_async = inspect.iscoroutinefunction(send) if send is not None else hasattr(http, "aclose")
            req.append(_event_hook(names[-1], is_async))
            http.event_hooks = {**hooks, "request": req}
        return "event hook on " + ", ".join(sorted(set(names)))
    except Exception as ex:                                       # never an error in the caller's path
        return f"not attached ({type(ex).__name__})"


def span_headers(url: str | None = None, ids: SpanIds | None = None) -> dict:
    """v1.2.2: {"traceparent": ...} for a call to `url` - one of the gateway's hosts - made inside `ids` (else the current span): the
    header carried per request (the framework's run options, openai's extra_headers), whichever task sends the request. {} while
    telemetry or the header hook is off, with no span, or for another host."""
    try:
        ids = ids or _current.get()
        if ids is None or not _on() or _host_of(url or "") not in _hook["hosts"]:
            return {}
        return {"traceparent": traceparent(ids)}
    except Exception:
        return {}


def prepare_model_call(client, url: str | None, ids: SpanIds | None = None) -> tuple:
    """v1.2.2: before a model call made inside `ids` (else the current span) to `url`: the event hook on the client's own HTTP client
    (attach_trace_header) and the header to carry per request (span_headers) - both, so the call carries the span whichever task
    sends it (a worker the framework owns sees no span; the per-request header goes with the request) and whatever its HTTP client
    is (a client whose send is not httpx's still runs its event hooks). Returns (state, headers): headers is {} or
    {"traceparent": ...}. Nothing at all while telemetry is off."""
    if not _on():
        return "off (telemetry off)", {}
    return attach_trace_header(client), span_headers(url, ids)


_STORE_METHODS = {"create_item": "create", "upsert_item": "upsert", "replace_item": "replace", "patch_item": "patch",
                  "delete_item": "delete", "read_item": "read"}


class _TracedStore:
    """An event-store container whose item calls are each an event-store span (the operation, its outcome, its duration) under the
    current span; everything else passes through unchanged. Queries are not timed: their pages are read lazily, after the call."""
    _app_telemetry = True

    def __init__(self, inner):
        self.__dict__["_inner"] = inner

    def __getattr__(self, name):
        value = getattr(self.__dict__["_inner"], name)
        op = _STORE_METHODS.get(name)
        if op is None or not callable(value):
            return value

        def timed(*args, **kwargs):
            t0, ok = time.perf_counter(), False
            try:
                out = value(*args, **kwargs)
                ok = True
                return out
            finally:
                store(op, time.perf_counter() - t0, ok)
        return timed


def traced_store(container):
    """The container with its item calls traced - or the container itself while telemetry is off (nothing changes)."""
    if container is None or not _on() or getattr(container, "_app_telemetry", False):
        return container
    return _TracedStore(container)


# ----------------------------------------------------------------------------- the calls
def _emit(kind: str, fields: dict, seconds, ids: SpanIds | None = None) -> bool:
    tracer, sink = _state["tracer"], _state["capture"]
    if tracer is None and sink is None:
        return False                                              # off: nothing is cleaned, counted or sent
    rec = record(kind, fields, seconds)
    if rec is None:
        _count("dropped")
        return False
    if sink is not None:
        sink.append(dict(rec, trace_id=ids.trace_id, span_id=ids.span_id, parent_id=ids.parent_id) if ids is not None else rec)
    if tracer is None:
        return True
    try:
        from opentelemetry import trace as otel
        from opentelemetry.context import Context
        from opentelemetry.trace import SpanKind, Status, StatusCode
        end = time.time_ns()
        parent = Context()                                        # v1.1.0: every span a trace of its own - still so without ids
        if ids is not None:                                       # v1.2.0: the span with the ids chosen at its start, under its parent
            _preset.trace, _preset.span = int(ids.trace_id, 16), int(ids.span_id, 16)
            if ids.parent_id:
                up = otel.SpanContext(int(ids.trace_id, 16), int(ids.parent_id, 16), is_remote=False, trace_flags=otel.TraceFlags(otel.TraceFlags.SAMPLED))
                parent = otel.set_span_in_context(otel.NonRecordingSpan(up), Context())
        try:
            span = tracer.start_span(rec["name"], context=parent, kind=getattr(SpanKind, rec["kind"]), attributes=rec["attributes"],
                                     start_time=end - rec["duration_ns"], record_exception=False, set_status_on_exception=False)
        finally:
            _preset.trace = _preset.span = None
        if rec["error"]:
            span.set_status(Status(StatusCode.ERROR))
        span.end(end_time=end)
        _count("sent")
    except Exception:
        _count("failed")
    return True


def request(method, path, status_code, seconds, ids: SpanIds | None = None) -> bool:
    """The visitor page, per request: the route template of `path` (never the path), the method, the status and the duration.
    v1.2.0: `ids` - the request's span as begun (begin()); without them, a trace of its own as in v1.1.0."""
    if _state["tracer"] is None and _state["capture"] is None:
        return False
    return _emit("request", {"http.request.method": str(method or "").upper(), "http.route": route_template(path),
                             "http.response.status_code": status_code}, seconds, ids)


def request_route(method, template, status_code, seconds) -> bool:
    """v1.1.0 (the Workbench), per request: the route template the framework matched - kept only if registered, else "(other)" -
    the method, the status and the duration. The path is never passed, so it cannot leave."""
    if _state["tracer"] is None and _state["capture"] is None:
        return False
    route = template if isinstance(template, str) and template in _EXTRA_ROUTES else "(other)"
    return _emit("request", {"http.request.method": str(method or "").upper(), "http.route": route,
                             "http.response.status_code": status_code}, seconds)


def question(seconds, lang, cache, outcome, ids: SpanIds | None = None) -> bool:
    """The visitor page, per question: the time to answer, the language, the cache state ("none" without a cache), the outcome.
    v1.2.0: `ids` - the question's span (child() of the page's request), so the question is nested under its request."""
    return _emit("question", {"visitor.lang": lang, "echo.cache": cache or "none", "echo.outcome": outcome}, seconds, ids)


def assistant(name, outcome, seconds, verdict=None, ids: SpanIds | None = None) -> bool:
    """The agent host, per assistant run: its name, outcome (ok, error, skipped), duration and - for Loupe - the verdict.
    v1.2.0: `ids` - the run's span as begun, so its event-store calls and its gateway calls are in its trace."""
    fields = {"assistant.name": name, "assistant.outcome": outcome}
    if verdict is not None:
        fields["loupe.verdict"] = verdict
    return _emit("assistant", fields, seconds, ids)


def store(operation, seconds, ok: bool = True, ids: SpanIds | None = None) -> bool:
    """v1.2.0, per event-store call: the operation (create, upsert, replace, patch, delete, read), its outcome and its duration - a
    client span under the current span (child()) unless `ids` are given. Never the container, the item, its id or its contents."""
    if not _on():
        return False
    return _emit("store", {"db.system": "cosmosdb", "db.operation": operation, "store.outcome": "ok" if ok else "error"}, seconds,
                 ids or child())
