"""test_one_trace.py - unit 24b (21 Oct 2026), part B: one visitor question in one trace, one assistant run in one trace (tracker
F-01, F-14) - src/agents/app_telemetry.py v1.2.0 and the agent host's _run. Offline and hermetic: no Azure, no network, no library.
Run: python src/agents/tests/test_one_trace.py

Part 1 (every machine, standard library only): the ids chosen at the start of a request or a run (begin, child, within), the W3C
traceparent header on httpx calls to the gateway's host only (a stand-in httpx), the event-store span (store, traced_store) and the
host's _run - read through capture(), the module's own output before any library.
Part 2 (only where the package is installed - the dev box): the same through the REAL OpenTelemetry SDK into its in-memory exporter:
the spans carry the ids chosen at the start, the question's parent is the request, the event store is a CLIENT span, and the
module's last check lets them through. Where the package is missing, part 2 prints "NOT RUN HERE" with its count.
Unit 24c (22 Oct 2026, app telemetry v1.2.1 - F-01 live: the gateway and the model were in other traces): the header on urllib calls
too (the answer cache's embeddings call through echo_v0.default_embed), to APIM_MODELS_URL's host as well, the guide's model loop
reached from a page worker thread (echo_v0.run_on_model_loop), and the hook's state in the start-up line and in status().
"""
import asyncio, concurrent.futures, importlib.util, json, os, re, sys, threading, types

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.dirname(HERE)
sys.path.insert(0, AGENTS)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(AGENTS)), "data"))
ENV_KEYS = ("APPLICATIONINSIGHTS_CONNECTION_STRING", "APPLICATIONINSIGHTS_STATSBEAT_DISABLED_ALL",
            "APPLICATIONINSIGHTS_OPENTELEMETRY_RESOURCE_METRIC_DISABLED", "APIM_GATEWAY_URL",
            "APIM_MODELS_URL", "APIM_SUBSCRIPTION_KEY", "ECHO_CACHE_EMBED_DIRECT")   # 24c: the AI Gateway URL and the guide's key too
_saved_env = {k: os.environ.pop(k, None) for k in ENV_KEYS}          # hermetic: a machine's own settings never switch these tests on
import app_telemetry as T  # noqa: E402

failures, passed = [], []
GW = "apim2-museum-demo-frc.azure-api.net"


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    (passed if cond else failures).append(name)


def fresh():
    T.shutdown(); T.capture(None)
    T._state["value"] = "off (not started)"
    for k in T._stats:
        T._stats[k] = 0
    T._hook["state"] = "off (not installed)"
    T._hook["hosts"] = ()                                         # 24c: the hosts the installed hooks read


# ----------------------------------------------------------------------------- stand-ins: an httpx, a container
SENT = []


class Url:
    def __init__(self, host): self.host = host


class Req:
    def __init__(self, host, headers=None): self.url, self.headers = Url(host), dict(headers or {})


class Client:
    def send(self, request, *a, **k): SENT.append((request.url.host, dict(request.headers or {}))); return "sent"


class AsyncClient:
    async def send(self, request, *a, **k): SENT.append((request.url.host, dict(request.headers or {}))); return "sent"


HTTPX = types.SimpleNamespace(Client=Client, AsyncClient=AsyncClient)
ORIG = (Client.send, AsyncClient.send)


class Store:
    def __init__(self): self.items, self.id = [], "events"
    def create_item(self, ev): self.items.append(ev); return ev
    def upsert_item(self, ev): self.items.append(ev); return ev
    def read_item(self, item, partition_key): return {"id": item}
    def delete_item(self, item, partition_key): raise KeyError("not found: T9:0003")
    def query_items(self, q, **kw): return iter([{"id": "a"}, {"id": "b"}])


HEX32, HEX16 = re.compile(r"[0-9a-f]{32}"), re.compile(r"[0-9a-f]{16}")

# ----------------------------------------------------------------------------- 1 off: nothing at all
fresh()
s0 = Store()
check("off: no ids (begin, child), no current span, no header, the container itself, no event-store record",
      T.begin() is None and T.child() is None and T.current() is None and T.traceparent() is None and T.traced_store(s0) is s0
      and T.store("create", 0.01) is False and T.status() == {"state": "off (not started)", "sent": 0, "dropped": 0, "failed": 0})
with T.within(None) as w:
    check("off: within(None) does nothing", w is None and T.current() is None)
check("the header hook needs the gateway's address: without APIM_GATEWAY_URL it is off and says why",
      T.install_trace_header(HTTPX) == "off (no APIM_GATEWAY_URL)" and Client.send is ORIG[0] and T.trace_header() == "off (no APIM_GATEWAY_URL)")

# ----------------------------------------------------------------------------- 2 the ids (capture on)
sink = []; T.capture(sink)
a = T.begin(); b = T.begin(); c = T.child(a)
check("begin(): a new trace - 32 and 16 lower-case hex, never zero, no parent; two begins are two traces",
      HEX32.fullmatch(a.trace_id) and HEX16.fullmatch(a.span_id) and int(a.trace_id, 16) and int(a.span_id, 16) and a.parent_id is None
      and a.trace_id != b.trace_id and a.span_id != b.span_id)
check("child(a): the same trace, a new span, its parent a's span", c.trace_id == a.trace_id and c.span_id not in (a.span_id, b.span_id) and c.parent_id == a.span_id)
with T.within(a):
    d = T.child()
    with T.within(d):
        inner = (T.current(), T.traceparent())
    after_inner = T.current()
check("within(): child() nests under the current span; within blocks nest and give the outer span back; outside, nothing is current",
      d.trace_id == a.trace_id and d.parent_id == a.span_id and inner == (d, f"00-{a.trace_id}-{d.span_id}-01") and after_inner == a
      and T.current() is None and T.child().parent_id is None)
check("traceparent(): W3C version 00, the trace, the calling span, sampled", re.fullmatch(r"00-[0-9a-f]{32}-[0-9a-f]{16}-01", T.traceparent(a)) is not None)

# ----------------------------------------------------------------------------- 3 the header, to the gateway only
os.environ["APIM_GATEWAY_URL"] = f"https://{GW.upper()}/"
st = T.install_trace_header(HTTPX)
st2 = T.install_trace_header(HTTPX)
check("install_trace_header(): on for the gateway's host (from APIM_GATEWAY_URL, any case), once - a second install wraps nothing again",
      st == st2 == f"on (traceparent to {GW})" and Client.send.__wrapped__ is ORIG[0] and AsyncClient.send.__wrapped__ is ORIG[1])
SENT.clear()
Client().send(Req(GW))
with T.within(a):
    Client().send(Req(GW))
    Client().send(Req(GW.upper()))
    Client().send(Req("srch-museum-public-frc.search.windows.net"))
    Client().send(Req("aif-museum-demo.services.ai.azure.com"))
    Client().send(Req(GW, {"traceparent": "00-" + "1" * 32 + "-" + "2" * 16 + "-01"}))
tp = T.traceparent(a)
check("the header: only while a span is current, only to the gateway's host (any case), never to the search service or the Foundry project, "
      "never over a header already there",
      SENT == [(GW, {}), (GW, {"traceparent": tp}), (GW.upper(), {"traceparent": tp}), ("srch-museum-public-frc.search.windows.net", {}),
               ("aif-museum-demo.services.ai.azure.com", {}), (GW, {"traceparent": "00-" + "1" * 32 + "-" + "2" * 16 + "-01"})])
SENT.clear()
loop = asyncio.new_event_loop(); threading.Thread(target=loop.run_forever, daemon=True).start()
with T.within(a):
    asyncio.run_coroutine_threadsafe(AsyncClient().send(Req(GW)), loop).result(5)      # echo_v0.run_on_model_loop: the model's own loop thread
    asyncio.run(AsyncClient().send(Req(GW)))                                           # host.run_folio: asyncio.run(folio.propose(...))
    with concurrent.futures.ThreadPoolExecutor(1) as ex:
        ex.submit(Client().send, Req(GW)).result(5)                                    # a plain pool thread: no context travels there
loop.call_soon_threadsafe(loop.stop)
check("the context travels where the model calls run: the guide's model loop (run_coroutine_threadsafe) and the host's asyncio.run - "
      "not into a plain thread pool (the guide's searches run there; they are not gateway calls)",
      SENT == [(GW, {"traceparent": tp}), (GW, {"traceparent": tp}), (GW, {})])
bad = Req(GW); bad.headers = None
with T.within(a):
    r = Client().send(bad)
check("a request the hook cannot read goes on unchanged (never an error in the visitor's path)", r == "sent")
os.environ.pop("APIM_GATEWAY_URL", None)

# ----------------------------------------------------------------------------- 4 the event-store span
sink.clear()
q = T.child(a)
with T.within(q):
    T.store("upsert", 0.012)
    T.store("create", 0.5, ok=False)
T.store("read", 0.001)
T.store("drop table", 0.01)
recs = [(r["name"], r["kind"], r["attributes"], r["error"], r["trace_id"] == a.trace_id, r["parent_id"]) for r in sink]
check("store(): 'cosmosdb <operation>', CLIENT, the system, the operation and the outcome only - nested under the current span; an error outcome is an error",
      recs[:2] == [("cosmosdb upsert", "CLIENT", {"db.system": "cosmosdb", "db.operation": "upsert", "store.outcome": "ok"}, False, True, q.span_id),
                   ("cosmosdb create", "CLIENT", {"db.system": "cosmosdb", "db.operation": "create", "store.outcome": "error"}, True, True, q.span_id)])
check("store(): with no current span, a trace of its own; an operation off the list drops the record (counted)",
      len(sink) == 3 and sink[2]["parent_id"] is None and sink[2]["trace_id"] != a.trace_id and T.status()["dropped"] >= 1)
check("the last check before the exporter knows the store span: exactly its shape passes; another key, another kind, a name that disagrees do not",
      T.span_is_clean("cosmosdb upsert", "CLIENT", {"db.system": "cosmosdb", "db.operation": "upsert", "store.outcome": "ok"})
      and not T.span_is_clean("cosmosdb upsert", "CLIENT", {"db.system": "cosmosdb", "db.operation": "upsert", "store.outcome": "ok", "db.statement": "SELECT * FROM c"})
      and not T.span_is_clean("cosmosdb upsert", "INTERNAL", {"db.system": "cosmosdb", "db.operation": "upsert", "store.outcome": "ok"})
      and not T.span_is_clean("cosmosdb read", "CLIENT", {"db.system": "cosmosdb", "db.operation": "upsert", "store.outcome": "ok"}))
sink.clear()
st_ = Store(); ts = T.traced_store(st_)
with T.within(q):
    ts.create_item({"id": "T9:0003", "objectId": "T9", "payload": {"title": "La Vache qui s'abreuve"}})
    ts.upsert_item({"id": "x"}); ts.read_item("T9:0001", partition_key="T9")
    try:
        ts.delete_item("T9:0003", partition_key="T9"); raised = None
    except KeyError as ex:
        raised = str(ex)
    rows = list(ts.query_items("SELECT * FROM c"))
check("traced_store(): each item call an event-store span (create, upsert, read; a failing delete an error) under the current span; the "
      "exception goes on unchanged; a query passes through untimed; other attributes pass through; wrapping twice wraps once",
      [(r["name"], r["attributes"]["store.outcome"], r["parent_id"]) for r in sink] == [("cosmosdb create", "ok", q.span_id), ("cosmosdb upsert", "ok", q.span_id),
                                                                                      ("cosmosdb read", "ok", q.span_id), ("cosmosdb delete", "error", q.span_id)]
      and raised == "'not found: T9:0003'" and rows == [{"id": "a"}, {"id": "b"}] and ts.id == "events" and len(st_.items) == 2 and T.traced_store(ts) is ts)
check("nothing of the item leaves: no id, no reference, no title, no container name in the records",
      not [w for w in ("T9", "Vache", "abreuve", "events", "SELECT") if w in json.dumps(sink, ensure_ascii=False)])

# ----------------------------------------------------------------------------- 5 the page's request and question, and the host's run
sink.clear()
r_ids = T.begin()
with T.within(r_ids):
    q_ids = T.child()
    with T.within(q_ids):
        T.store("upsert", 0.01)
    T.question(1.2, "fr", "bypass", "answered", ids=q_ids)
T.request("POST", "/ask", 200, 1.3, ids=r_ids)
T.request("GET", "/health", 200, 0.001)
names = [(x["name"], x.get("parent_id")) for x in sink]
check("the page's question in one trace: the store span under the question, the question under the request, the request the root; "
      "a call without ids is a trace of its own, as in v1.1.0",
      names[:3] == [("cosmosdb upsert", q_ids.span_id), ("question", r_ids.span_id), ("POST /ask", None)]
      and {x["trace_id"] for x in sink[:3]} == {r_ids.trace_id} and sink[2]["span_id"] == r_ids.span_id and "trace_id" not in sink[3])
try:
    import load_events  # noqa: F401
except Exception:
    stub = types.ModuleType("load_events")
    stub.get_container = lambda create=False: (_ for _ in ()).throw(RuntimeError("offline"))
    stub.now_iso = lambda: "2026-10-21T00:00:00+00:00"
    stub.latest_request = lambda events: {}
    sys.modules["load_events"] = stub
import host  # noqa: E402
SENT.clear(); sink.clear()
seen = {}
def _folio(container, ref, events):
    seen["container"] = container
    Client().send(Req(GW))                                                  # Folio's model call on the gateway route
    return host.write_agent_event(container, ref, events, "MetadataProposed", {"type": "agent", "id": "folio"}, {"proposal": {}})
store_ = Store()
out = host._run("Folio", _folio, store_, "T9", [{"seq": 2, "type": "MetadataImported"}])
run = [x for x in sink if x["name"] == "Folio"]
wr = [x for x in sink if x["name"] == "cosmosdb create"]
check("the host's run in one trace (F-14): the run's span begun before it starts; its event-store write a span under it; its gateway call "
      "carries the run's traceparent; the run itself the root",
      len(run) == 1 and len(wr) == 1 and wr[0]["trace_id"] == run[0]["trace_id"] and wr[0]["parent_id"] == run[0]["span_id"] and run[0]["parent_id"] is None
      and SENT == [(GW, {"traceparent": f"00-{run[0]['trace_id']}-{run[0]['span_id']}-01"})] and out["type"] == "MetadataProposed" and len(store_.items) == 1)
check("the host's run: the assistant gets the container's own calls (a proxy that passes everything through), and after the run nothing is current",
      seen["container"].create_item is not None and seen["container"].id == "events" and T.current() is None)
sink.clear()
def _boom(container, ref, events): raise RuntimeError("model unavailable for T9")
try:
    host._run("Folio", _boom, Store(), "T9", []); raised = None
except RuntimeError as ex:
    raised = str(ex)
check("the host's run failing: traced as an error with its ids, the exception goes on exactly as before, nothing left current",
      raised == "model unavailable for T9" and [(x["name"], x["attributes"]["assistant.outcome"], bool(x["trace_id"])) for x in sink] == [("Folio", "error", True)]
      and T.current() is None)
T.capture(None)
store_off = Store(); seen.clear()
host._run("Folio", _folio, store_off, "T9", [{"seq": 2, "type": "MetadataImported"}])
check("telemetry off: the host passes the container itself, nothing is recorded and no header is sent", seen["container"] is store_off and SENT[-1] == (GW, {}))
check('host.py: the block holds the change',
      "# ---- BEGIN unit 24b (21 Oct 2026, builder conversation): one run, one trace" in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read())
_glraw = open(os.path.join(os.path.dirname(os.path.dirname(AGENTS)), "infra", "gateway-logging.ps1"), "rb").read()
_gl = _glraw.decode("utf-8-sig").replace("\r\n", "\n")
_vars = {}
for _v in re.findall(r"\$(?!env:)(\w+)", re.sub(r"(?m)^\s*#.*$", "", _gl)):
    _vars.setdefault(_v.lower(), set()).add(_v)
_drive = [v.group(0) for ln in _gl.split("\n") if not ln.lstrip().startswith("#") for qq in re.findall(r'"([^"]*)"', re.sub(r"'[^']*'", "''", ln))
          for v in re.finditer(r"\$(?!env:|script:|global:|local:|private:|using:)[A-Za-z_]\w*:(?!:)", qq)]
check("the gateway continues the trace only with W3C correlation: gateway-logging.ps1 v1.1's read-only check shows each diagnostic's trace "
      "headers and says when the setting in force is not W3C; -Apply writes W3C on the models API (BOM, CRLF and the PowerShell 5.1 rules kept)",
      "v1.1 (21 Oct 2026, unit 24b" in _gl and "trace headers {7}\" -f $where, $d.name, $lg, $pct, \"$($p.alwaysLog)\", \"$($p.metrics)\", $b, $corr)" in _gl
      and '$corrIn = "$($eff.properties.httpCorrelationProtocol)"' in _gl and "trace headers on that setting:  W3C - the gateway continues the caller's trace" in _gl
      and "the gateway starts a trace of its own; -Apply sets W3C" in _gl and '"httpCorrelationProtocol": "W3C",' in _gl
      and _glraw.startswith(b"\xef\xbb\xbf") and _glraw.count(b"\r\n") == _glraw.count(b"\n")
      and not [s for s in _vars.values() if len(s) > 1] and not _drive and not re.search(r"(?im)^\s*function\s+az\b", _gl))
Client.send, AsyncClient.send = ORIG
fresh()

# ----------------------------------------------------------------------------- 24c (22 Oct 2026): app telemetry v1.2.1
import contextvars, urllib.request                                                 # noqa: E402
_sink24 = []
T.capture(_sink24)                                                                # on, as the page is: begin() and child() give ids
MODELS = "aigw-museum-prod.azure-api.net"                                         # unit 57's AI Gateway URL - another host (production)
os.environ["APIM_GATEWAY_URL"] = f"https://{GW}"
os.environ["APIM_MODELS_URL"] = f"https://{MODELS.upper()}/visitor/models"
st3 = T.install_trace_header(HTTPX, types.SimpleNamespace(urlopen=lambda *a, **k: None, Request=urllib.request.Request))
SENT.clear()
a3 = T.begin()
with T.within(a3):
    Client().send(Req(GW)); Client().send(Req(MODELS)); Client().send(Req("aif-museum-demo.openai.azure.com"))
tp3 = T.traceparent(a3)
check("24c the host match: APIM_MODELS_URL's host gets the header as well as APIM_GATEWAY_URL's - named in the hook's state; any other host does not",
      a3 is not None and st3 == f"on (traceparent to {GW}, {MODELS})"
      and SENT == [(GW, {"traceparent": tp3}), (MODELS, {"traceparent": tp3}), ("aif-museum-demo.openai.azure.com", {})])
Client.send, AsyncClient.send = ORIG
os.environ["APIM_MODELS_URL"] = f"https://{GW}/models"
st4 = T.install_trace_header(HTTPX, types.SimpleNamespace(urlopen=lambda *a, **k: None, Request=urllib.request.Request))
os.environ.pop("APIM_GATEWAY_URL", None)
st5 = T.install_trace_header(HTTPX, types.SimpleNamespace(urlopen=lambda *a, **k: None, Request=urllib.request.Request))
check("24c the host match: APIM_MODELS_URL on the gateway's own host is one host; without APIM_GATEWAY_URL the hook stays off "
      "(the guide reaches the gateway only through APIM_GATEWAY_URL - echo_v0.build_client)",
      st4 == f"on (traceparent to {GW})" and st5 == "off (no APIM_GATEWAY_URL)")
Client.send, AsyncClient.send = ORIG
os.environ.pop("APIM_MODELS_URL", None)
os.environ["APIM_GATEWAY_URL"] = f"https://{GW}"

# the urllib path: a stand-in urllib.request (its own urlopen, the standard Request)
OPENED = []


def _fake_urlopen(url, data=None, timeout=None, **kw):
    if isinstance(url, str):
        OPENED.append(("text", url, {}, data)); return "opened"
    if not hasattr(url, "full_url"):
        OPENED.append(("other", None, {}, data)); return "opened"
    OPENED.append(("request", url.full_url, dict(url.header_items()), url.data if data is None else data)); return "opened"


UL = types.SimpleNamespace(urlopen=_fake_urlopen, Request=urllib.request.Request)
st6 = T.install_trace_header(HTTPX, UL)
st7 = T.install_trace_header(HTTPX, UL)
wrapped6 = getattr(UL.urlopen, "__wrapped__", None) is _fake_urlopen
OPENED.clear()
emb = f"https://{GW}/models/openai/deployments/text-embedding-3-large/embeddings?api-version=2024-10-21"
UL.urlopen(urllib.request.Request(emb, data=b"{}", headers={"api-key": "k"}, method="POST"), timeout=5)
with T.within(a3):
    UL.urlopen(urllib.request.Request(emb, data=b"{}", headers={"api-key": "k"}, method="POST"), timeout=5)
    UL.urlopen(emb, b"{}", 5)
    UL.urlopen(urllib.request.Request("https://srch-museum-public-frc.search.windows.net/indexes", headers={"api-key": "k"}))
    UL.urlopen(urllib.request.Request(emb, headers={"traceparent": "00-" + "1" * 32 + "-" + "2" * 16 + "-01"}))
    r_bad = UL.urlopen(object())
check("24c urllib: the header on a call to the gateway made while a span is current - a Request or an address as text (its data "
      "still sent); never outside a span, never to another host, never over a header already there; a call the hook cannot read "
      "goes on unchanged; installed once",
      st6 == st7 == f"on (traceparent to {GW})" and wrapped6 and r_bad == "opened"
      and [(o[0], o[2].get("Traceparent"), o[3]) for o in OPENED[:5]]
      == [("request", None, b"{}"), ("request", tp3, b"{}"), ("request", tp3, b"{}"), ("request", None, None),
          ("request", "00-" + "1" * 32 + "-" + "2" * 16 + "-01", None)]
      and OPENED[2][1] == emb and OPENED[0][2].get("Api-key") == "k" and "Traceparent" not in OPENED[3][2])

# the answer cache's embeddings call itself (echo_v0.default_embed: urllib.request.urlopen), with the hook on the real urllib.request
import echo_v0 as E                                                               # noqa: E402
_real_urlopen = urllib.request.urlopen


class _Resp:
    def __init__(self): self.body = json.dumps({"data": [{"embedding": [0.25, 0.5]}]}).encode("utf-8")
    def read(self): return self.body
    def __enter__(self): return self
    def __exit__(self, *e): return False


EMB = []
def _rec_urlopen(req, data=None, timeout=None, **kw):
    EMB.append((req.full_url if not isinstance(req, str) else req, dict(req.header_items()) if not isinstance(req, str) else {})); return _Resp()


urllib.request.urlopen = _rec_urlopen
try:
    os.environ["APIM_SUBSCRIPTION_KEY"] = "test-key"
    st8 = T.install_trace_header(HTTPX)                                          # the default: the standard library's urllib.request
    q8 = T.child(a3)
    with T.within(q8):
        vec = E.default_embed("What are the opening hours today?")
    vec_out = E.default_embed("outside any span")
finally:
    urllib.request.urlopen = _real_urlopen
    os.environ.pop("APIM_SUBSCRIPTION_KEY", None)
check("24c the answer cache's embeddings call (echo_v0.default_embed, urllib): through the gateway it carries the question's "
      "traceparent - its gateway record joins the question's trace; outside a span, none",
      q8 is not None and q8.trace_id == a3.trace_id and st8 == f"on (traceparent to {GW})" and vec == [0.25, 0.5] and vec_out == [0.25, 0.5] and len(EMB) == 2
      and EMB[0][0].startswith(f"https://{GW}/models/openai/deployments/") and EMB[0][1].get("Traceparent") == T.traceparent(q8)
      and "Traceparent" not in EMB[1][1] and EMB[0][1].get("Api-key") == "test-key")

# the guide's model loop, reached as the page reaches it: a worker thread given the request's context (Starlette's threadpool copies it),
# then echo_v0.run_on_model_loop (asyncio.run_coroutine_threadsafe) - and a plain pool thread (the page's title translations: no context)
SENT.clear()
q9 = T.child(a3)
with T.within(q9):
    ctx9 = contextvars.copy_context()
with concurrent.futures.ThreadPoolExecutor(1) as ex9:
    ex9.submit(ctx9.run, lambda: E.run_on_model_loop(AsyncClient().send(Req(GW)), 10)).result(15)
    ex9.submit(lambda: E.run_on_model_loop(AsyncClient().send(Req(GW)), 10)).result(15)
check("24c the guide's model loop: a page worker thread given the request's context, then echo_v0.run_on_model_loop - the call "
      "carries the question's traceparent; from a pool thread with no context (the page's title translations) none: those are "
      "traces of their own, by design",
      q9 is not None and SENT == [(GW, {"traceparent": T.traceparent(q9)}), (GW, {})])

# the hook's state where it can be read: the start-up line (start()) and status() - a stand-in pipeline (no library), a stand-in httpx
class _Prov:
    def shutdown(self): pass


_saved_pipe, _saved_httpx = T._pipeline, sys.modules.get("httpx")
urllib.request.urlopen = _real_urlopen
try:
    fresh()
    os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"] = "InstrumentationKey=00000000-0000-0000-0000-000000000000;IngestionEndpoint=https://ingest.invalid/"
    T._pipeline = lambda cs, service, version, exporter=None: ("tracer", _Prov())
    sys.modules["httpx"] = HTTPX
    line10 = T.start("visitor-page", "visitor-v0.6.18 · 22 Oct 2026")
    line10b = T.start("visitor-page", "visitor-v0.6.18 · 22 Oct 2026")
    st10 = T.status()
    T.shutdown()
    st10_off = T.status()
    os.environ.pop("APIM_GATEWAY_URL", None)
    fresh(); Client.send, AsyncClient.send = ORIG
    line11 = T.start("agent-host", "host-v0.8.4-2026-10-22")
    T.shutdown()
finally:
    T._pipeline = _saved_pipe
    if _saved_httpx is None: sys.modules.pop("httpx", None)
    else: sys.modules["httpx"] = _saved_httpx
    if getattr(urllib.request.urlopen, "_app_telemetry", False):
        urllib.request.urlopen = urllib.request.urlopen.__wrapped__
    urllib.request.urlopen = _real_urlopen
    os.environ.pop("APPLICATIONINSIGHTS_CONNECTION_STRING", None)
check("24c the start-up line says the hook's state: 'on · trace header on (traceparent to <host>)' (the page's, the host's and the "
      "Workbench's lines print what start() returns); without APIM_GATEWAY_URL '... · trace header off (no APIM_GATEWAY_URL)'; "
      "off is said as before",
      line10 == line10b == f"on · trace header on (traceparent to {GW})" and line11 == "on · trace header off (no APIM_GATEWAY_URL)")
check("24c status() - the page's /health - carries the hook's state while telemetry is on ('state' stays 'on'); stopped, the "
      "counts as before",
      st10 == {"state": "on", "sent": 0, "dropped": 0, "failed": 0, "trace_header": f"on (traceparent to {GW})"}
      and st10_off == {"state": "off (stopped)", "sent": 0, "dropped": 0, "failed": 0})
Client.send, AsyncClient.send = ORIG
os.environ.pop("APIM_GATEWAY_URL", None)
while getattr(urllib.request.urlopen, "_app_telemetry", False):                  # the real urllib as it was before this suite
    urllib.request.urlopen = urllib.request.urlopen.__wrapped__
fresh()
# eval/gateway_trace_probe.py --local: the page's half on this machine, against a stand-in gateway on 127.0.0.1 (loopback only) - the
# guide's model client stood in by a urllib call to its route (the real one runs where agent_framework is installed: the dev box)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(AGENTS)), "eval"))
import gateway_trace_probe as GP                                                  # noqa: E402
_real_urlopen12 = urllib.request.urlopen
try:
    fresh()
    def _chat12():
        rq = urllib.request.Request(os.environ["APIM_GATEWAY_URL"] + "/models/openai/deployments/gpt-5.4/chat/completions?api-version=2024-10-21",
                                    data=b"{}", headers={"api-key": os.environ["APIM_SUBSCRIPTION_KEY"], "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(rq, timeout=20) as r:
            return r.read()
    def _chat12_bare():                                                           # 24d: as a client the hooks cannot reach
        rq = urllib.request.Request(os.environ["APIM_GATEWAY_URL"] + "/models/openai/deployments/gpt-5.4/chat/completions?api-version=2024-10-21",
                                    data=b"{}", headers={"api-key": os.environ["APIM_SUBSCRIPTION_KEY"], "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen.__wrapped__(rq, timeout=20) as r:
            return r.read()
    lines12 = GP.local_check(ask=_chat12, before=_chat12_bare)

    def _chat13_body():                                                           # 24d: the header put into the body, not the headers
        rq = urllib.request.Request(os.environ["APIM_GATEWAY_URL"] + "/models/openai/deployments/gpt-5.4/chat/completions?api-version=2024-10-21",
                                    data=json.dumps({"messages": [], "extra_headers": {"traceparent": "00-" + "1" * 32 + "-" + "2" * 16 + "-01"}}).encode("utf-8"),
                                    headers={"api-key": os.environ["APIM_SUBSCRIPTION_KEY"], "Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen.__wrapped__(rq, timeout=20) as r:
            return r.read()
    lines13 = GP.local_check(ask=_chat13_body)
finally:
    if getattr(urllib.request.urlopen, "_app_telemetry", False):
        urllib.request.urlopen = urllib.request.urlopen.__wrapped__
    urllib.request.urlopen = _real_urlopen12
    T.capture(None)
check("24c gateway_trace_probe.py --local: the page's half measured on this machine - the hook installed as start installs it, a question's span taken as the page takes it, the guide's calls against a stand-in gateway on 127.0.0.1: each carried the question span's traceparent (the real model client where it is installed - the dev box); its settings put back",
      any(l.startswith("app telemetry app-telemetry-v1.2.2-2026-10-22 · the header hook: on (traceparent to 127.0.0.1)") for l in lines12)
      and any(l.startswith("the answer cache's embeddings call (echo_v0.default_embed: urllib): 1 call(s) - traceparent sent") for l in lines12)
      and any(l.startswith("the guide's model client (echo_v0.default_ask: ") and ("the guide echo-v0.1.29" in l or "the guide echo-v0.1.30" in l or "the guide echo-v0.1.31" in l or "the guide echo-v0.1.32" in l or "the guide echo-v0.1.33" in l) for l in lines12)   # [67: v0.1.31 too] [69: v0.1.32 too] [72: v0.1.33 too]
      and any(l.startswith("  as before (the guide v0.1.28's way - the class hook alone): 1 call(s) - traceparent NOT sent: None") for l in lines12)
      and any(l.startswith("    why: no hook ran for it - httpx's hooked send never saw this request") for l in lines12)
      and any(l.startswith("  with the fix (") and "1 call(s) - traceparent sent, the question span's" in l for l in lines12)
      and any(l.startswith("    why: urllib ran on urllib.request.urlopen - a span current: yes, added (thread ") for l in lines12)
      and lines12.count("    the request's body: no header field in it") == 2
      and lines12[-1].startswith("the page's half holds")
      and any(l == "    the request's body: carries extra_headers - the header went into the body, not the headers: do not deploy" for l in lines13)
      and lines13[-1].startswith("the page's half is a cause: ") and "or put it in its body" in lines13[-1] and "APIM_GATEWAY_URL" not in os.environ and "APIM_SUBSCRIPTION_KEY" not in os.environ)
check("24c gateway-logging.ps1 v1.2: -Apply also sets W3C on the All APIs diagnostic when one exists and says otherwise - only its "
      "trace headers change, the rest written back as read (If-Match), then read back; the read-only check says the All APIs setting "
      "and names the probe (BOM, CRLF and the PowerShell 5.1 rules kept)",
      "v1.2 (22 Oct 2026, unit 24c" in _gl and '$sUrl = "$svc/diagnostics/$diagName" + "?" + $v' in _gl
      and 'az rest --method put --url $sUrl --headers "If-Match=*" --body "@$sFile" -o none' in _gl and '$sp.httpCorrelationProtocol = "W3C"' in _gl
      and "$sExit = $LASTEXITCODE" in _gl and "trace headers on All APIs:  $svcCorr" in _gl and "eval\\gateway_trace_probe.py" in _gl
      and _glraw.startswith(b"\xef\xbb\xbf") and _glraw.count(b"\r\n") == _glraw.count(b"\n")
      and not [x for x in _vars.values() if len(x) > 1] and not _drive)

# ----------------------------------------------------------------------------- 24d (22 Oct 2026): app telemetry v1.2.2, the guide v0.1.29
# The guide's model calls with stand-ins for the framework (the real one runs on the dev box: the probe's --local), one for each cause
# the dev box's --local left open (22 Oct 16:51: "traceparent NOT sent: None"): a client whose send is not httpx's (the class hook
# cannot reach it) and a framework that sends from a task of its own (no span there) - and the model loop's task given no context.
# Each first as before (TRACE_CARRY off: the guide v0.1.28's way, the class hook alone), then with the fix.
fresh()
Client.send, AsyncClient.send = ORIG
while getattr(urllib.request.urlopen, "_app_telemetry", False):
    urllib.request.urlopen = urllib.request.urlopen.__wrapped__
T.capture([])
os.environ["APIM_GATEWAY_URL"] = f"https://{GW}"
os.environ.pop("APIM_MODELS_URL", None)
_UL20 = types.SimpleNamespace(urlopen=lambda *a, **k: None, Request=urllib.request.Request)
st20 = T.install_trace_header(HTTPX, _UL20)
OBS = []
T.watch(OBS)


class OwnClient:
    """A client whose send is not httpx's: the class hook on httpx's AsyncClient.send never sees it; it runs its own event hooks."""
    def __init__(self): self.event_hooks = {"request": [], "response": []}

    async def send(self, request, **kw):
        for h in self.event_hooks["request"]:
            await h(request)
        SENT.append((request.url.host, dict(request.headers))); return "sent"


class OpenAIish:
    """openai's part: extra_headers go into the request's headers."""
    def __init__(self, http): self._client = http

    async def create(self, extra_headers=None):
        return await self._client.send(Req(GW, extra_headers))


class Framework:
    """The framework's chat client. worker=True: it sends from a task of its own, made once outside any span (an empty context).
    options=False: a build that takes no run options (TypeError). refuse=<text>: the header in the run options refused so."""
    def __init__(self, http, options=True, worker=False, refuse=None):
        self.client, self.options, self.worker, self.refuse, self._q = OpenAIish(http), options, worker, refuse, None
        self.kw, self.opts = [], []

    async def respond(self, kw):
        self.kw.append(sorted(kw)); self.opts.append(dict(kw.get("options") or {}))
        if "options" in kw and not self.options:
            raise TypeError("run() got an unexpected keyword argument 'options'")
        extra = (kw.get("options") or {}).get("extra_headers")
        if extra is not None and self.refuse:
            raise ValueError(self.refuse)
        if not self.worker:
            return await self.client.create(extra)
        loop = asyncio.get_running_loop()
        if self._q is None:
            self._q = asyncio.Queue()
            self._task = contextvars.Context().run(loop.create_task, self._work())
        fut = loop.create_future()
        await self._q.put((extra, fut))
        return await fut

    async def _work(self):
        while True:
            extra, fut = await self._q.get()
            try:
                fut.set_result(await self.client.create(extra))
            except Exception as ex:
                fut.set_exception(ex)


class FwAgent:
    def __init__(self, client=None, name=None, instructions=None, **kw): self.client = client

    async def run(self, message, **kw):
        await self.client.respond(kw); return types.SimpleNamespace(text="ok")


_saved_mods20 = {k: sys.modules.get(k) for k in ("agent_framework", "agent_framework.openai", "azure", "azure.identity")}
sys.modules["agent_framework"] = types.SimpleNamespace(Agent=FwAgent)
_saved_E20 = (E._client, E.TRACE_CARRY, E.run_on_model_loop)


def as_page(client, carry, loop_fn=None, clear=True):
    """One model turn as the page makes it: a worker thread given the request's context, inside the question's span."""
    E._client, E.TRACE_CARRY = client, carry
    if clear:
        E.TRACE_STATE.clear()
    if loop_fn is not None:
        E.run_on_model_loop = loop_fn
    q = T.child(a3)
    with T.within(q):
        ctx = contextvars.copy_context()
    n0, o0 = len(SENT), len(OBS)
    try:
        with concurrent.futures.ThreadPoolExecutor(1) as ex:
            ex.submit(ctx.run, lambda: E.default_ask("Reply with the word ok.", "ok?")).result(15)
    finally:
        E.run_on_model_loop = _saved_E20[2]
    return T.traceparent(q), SENT[n0:], OBS[o0:], dict(E.TRACE_STATE)


def _no_context_loop(coro, timeout=None):                       # the model loop reached with no context at all
    return contextvars.Context().run(asyncio.run_coroutine_threadsafe, coro, E.model_loop()).result(timeout or 15)


try:
    fw_a = Framework(OwnClient(), options=False)
    tpA0, sA0, oA0, _ = as_page(fw_a, False)
    tpA1, sA1, oA1, stA1 = as_page(fw_a, True)
    fw_b = Framework(AsyncClient(), worker=True)
    tpB0, sB0, oB0, _ = as_page(fw_b, False)
    tpB1, sB1, oB1, stB1 = as_page(fw_b, True)
    fw_c = Framework(AsyncClient(), options=False)
    tpC0, sC0, oC0, _ = as_page(fw_c, False, _no_context_loop)
    tpC1, sC1, oC1, _ = as_page(fw_c, True, _no_context_loop)
    fw_d = Framework(AsyncClient(), refuse="Unrecognized request argument supplied: extra_headers")
    tpD1, sD1, oD1, stD1 = as_page(fw_d, True)
    tpD2, sD2, oD2, stD2 = as_page(fw_d, True, clear=False)
    fw_e, err_e = Framework(AsyncClient(), refuse="model unavailable"), None
    try:
        as_page(fw_e, True)
    except ValueError as ex:
        err_e = str(ex)
    T.capture(None)                                               # telemetry off
    own_f = OwnClient(); fw_f = Framework(own_f)
    tpF, sF, oF, stF = as_page(fw_f, True)
    # Trace's model step (trace_model._run): from a thread with no span, the run's ids handed in explicitly
    T.capture([])
    import trace_model as TM                                      # noqa: E402
    own_t = OwnClient(); fw_t = Framework(own_t); agent_t = FwAgent(client=fw_t)
    r_ids = T.begin()
    n_t, o_t = len(SENT), len(OBS)
    with concurrent.futures.ThreadPoolExecutor(1) as ex_t:
        ex_t.submit(lambda: asyncio.run(TM._run(agent_t, "read this", "low", r_ids, TM._model_url(True)))).result(15)
    sT, oT = SENT[n_t:], OBS[o_t:]
    # trace_model._model_url(): the address build_agent gives the model client
    sys.modules["agent_framework.openai"] = types.SimpleNamespace(OpenAIChatCompletionClient=lambda **kw: types.SimpleNamespace(kw=kw))
    try:
        import azure.identity  # noqa: F401
    except ImportError:
        sys.modules["azure"] = types.SimpleNamespace(); sys.modules["azure.identity"] = types.SimpleNamespace(DefaultAzureCredential=lambda **kw: None)
    os.environ["APIM_SUBSCRIPTION_KEY"] = "test-key"
    ag_gw = TM.build_agent(use_gateway=True)
    url_gw = TM._model_url(True)
    os.environ["APIM_MODELS_URL"] = f"https://{MODELS}/visitor/models"
    ag_57, url_57 = TM.build_agent(use_gateway=True), TM._model_url(True)
finally:
    for _fw in [v for k, v in list(globals().items()) if k.startswith("fw_") and getattr(v, "_q", None) is not None]:
        E.model_loop().call_soon_threadsafe(_fw._task.cancel)     # the stand-in framework's worker stops with the suite
    E._client, E.TRACE_CARRY, E.run_on_model_loop = _saved_E20
    E.TRACE_STATE.clear()
    for k, v in _saved_mods20.items():
        if v is None: sys.modules.pop(k, None)
        else: sys.modules[k] = v
    for k in ("APIM_MODELS_URL", "APIM_SUBSCRIPTION_KEY"):
        os.environ.pop(k, None)
    T.watch(None)
check("24d cause 1, a client whose send is not httpx's: as before (the class hook alone) the call goes without the header and no hook "
      "sees it; with the fix the event hook on the model client's own HTTP client adds the question's, inside the span set in the "
      "coroutine; a build that takes no run options runs without them (said: the error's type only)",
      st20 == f"on (traceparent to {GW})" and sA0 == [(GW, {})] and oA0 == []
      and sA1 == [(GW, {"traceparent": tpA1})] and tpA1 is not None
      and [(o["route"], o["client"], o["span"], o["outcome"], o["thread"]) for o in oA1] == [("event hook", "__main__.OwnClient", True, "added", "echo-model-loop")]
      and stA1["client"] == "event hook on __main__.OwnClient" and stA1["per_request"].startswith("not taken (TypeError")
      and fw_a.kw == [[], ["options"], []])
check("24d cause 2, a framework that sends from a task of its own (made outside any span): as before the class hook runs there with no "
      "span and adds nothing; with the fix the header travels per request (the run options: openai's extra_headers) - the hook finds it "
      "there and leaves it; this client holds no HTTP client the hook could be given (said)",
      sB0 == [(GW, {})] and [(o["route"], o["client"], o["span"], o["outcome"]) for o in oB0] == [("httpx send", "__main__.AsyncClient", False, "no span")]
      and oB0[0]["thread"] == "echo-model-loop" and bool(oB0[0]["task"])
      and sB1 == [(GW, {"traceparent": tpB1})] and [(o["route"], o["span"], o["outcome"]) for o in oB1] == [("httpx send", False, "there already")]
      and stB1["client"] == "no HTTP client found in __main__.Framework" and stB1["per_request"] == "given as run options"
      and fw_b.opts == [{}, {"extra_headers": {"traceparent": tpB1}}])
check("24d the model loop's task given no context: as before no span is current there and nothing is added; with the fix the span is set "
      "inside the coroutine (within), so the class hook adds the question's header",
      sC0 == [(GW, {})] and [(o["span"], o["outcome"]) for o in oC0] == [(False, "no span")]
      and sC1 == [(GW, {"traceparent": tpC1})] and [(o["route"], o["span"], o["outcome"]) for o in oC1] == [("httpx send", True, "added")])
check("24d a refusal that names extra_headers (the framework's, or the service's 400): the call runs again without it - the class hook still "
      "adds the header inside the span - and the header is not given per request again in this process; the refusal said by its type only; "
      "any other error goes on exactly as before (no second try)",
      sD1 == [(GW, {"traceparent": tpD1})] and sD2 == [(GW, {"traceparent": tpD2})] and fw_d.kw == [["options"], [], []]
      and stD1["per_request"] == "refused (ValueError) - not given again" and stD2["per_request"].startswith("refused (ValueError)")
      and "Unrecognized" not in json.dumps(stD2) and err_e == "model unavailable" and fw_e.kw == [["options"]])
check("24d telemetry off: the guide's call exactly as before - no run options, its HTTP client untouched, no header, nothing watched",
      tpF is None and sF == [(GW, {})] and fw_f.kw == [[]] and own_f.event_hooks["request"] == [] and oF == []
      and stF["client"] == "off (telemetry off)")
check("24d Trace's model step (trace_model._run): the run's span handed in and set inside the coroutine; its model client's own HTTP client "
      "given the hook; the header per request in the same run options as the reasoning effort - so F-14 can show once TRACE_MODEL is on; "
      "_model_url() is the address build_agent gives the client (the gateway's models URL, or APIM_MODELS_URL taken whole)",
      sT == [(GW, {"traceparent": T.traceparent(r_ids)})] and fw_t.opts == [{"reasoning_effort": "low", "extra_headers": {"traceparent": T.traceparent(r_ids)}}]
      and len(own_t.event_hooks["request"]) == 1 and [(o["route"], o["outcome"]) for o in oT] == [("event hook", "there already")]
      and ag_gw.client.kw["azure_endpoint"] == url_gw == f"https://{GW}/models"
      and ag_57.client.kw["azure_endpoint"] == url_57 == f"https://{MODELS}/visitor/models" and TM._model_url(False) == TM.AOAI_ENDPOINT)
_esrc = open(E.__file__, encoding="utf-8").read()
check('(note)',
      (E.VERSION.startswith("echo-v0.1.29-2026-10-22") or ((E.VERSION.startswith("echo-v0.1.30-2026-10-23") or ((E.VERSION.startswith("echo-v0.1.31-2026-10-23") or ((E.VERSION.startswith("echo-v0.1.32-2026-10-26") or (E.VERSION.startswith("echo-v0.1.33-2026-10-26") and '# v0.1.32 line kept: VERSION = "echo-v0.1.32-2026-10-26"' in _esrc)) and ('# v0.1.31 line kept: VERSION = "echo-v0.1.31-2026-10-23"' in _esrc)))
       and '# v0.1.30 line kept: VERSION = "echo-v0.1.30-2026-10-23"' in _esrc)) and '# v0.1.29 line kept: VERSION = "echo-v0.1.29-2026-10-22"' in _esrc)) and '# v0.1.28 line kept: VERSION = "echo-v0.1.28-2026-10-21"' in _esrc
      and T.VERSION == "app-telemetry-v1.2.2-2026-10-22" and "    return run_on_model_loop(_run())\n" in _esrc and _esrc.count("\ndef model_busy(") == 1)
Client.send, AsyncClient.send = ORIG
os.environ.pop("APIM_GATEWAY_URL", None)
fresh()

# ----------------------------------------------------------------------------- part 2: the real library (the dev box)
REAL = []


def real(name):
    def deco(fn):
        REAL.append((name, fn)); return fn
    return deco


@real("R1 the preset ids reach the real spans: the request span has the ids chosen at its start, the question's parent is the request, the store span is CLIENT under the question")
def _r1(ctx):
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    mem = InMemorySpanExporter()
    if T.start("visitor-page", "visitor-v0.6.16 · 21 Oct 2026", exporter=mem) != "on · trace header off (no APIM_GATEWAY_URL)":   # [24c: rewritten on purpose - start() says the header hook's state after 'on']
        return False
    rq = T.begin()
    with T.within(rq):
        qq = T.child()
        with T.within(qq):
            T.store("upsert", 0.01)
        T.question(1.0, "fr", "miss", "answered", ids=qq)
    T.request("POST", "/ask", 200, 1.1, ids=rq)
    T._state["provider"].force_flush()
    sp = {s.name: s for s in mem.get_finished_spans()}
    r, qs, st_ = sp.get("POST /ask"), sp.get("question"), sp.get("cosmosdb upsert")
    ctx["mem"] = mem
    return (r is not None and qs is not None and st_ is not None and format(r.context.trace_id, "032x") == rq.trace_id
            and format(r.context.span_id, "016x") == rq.span_id and r.parent is None and qs.parent.span_id == r.context.span_id
            and qs.context.trace_id == r.context.trace_id and st_.parent.span_id == qs.context.span_id and st_.kind.name == "CLIENT"
            and format(qs.context.span_id, "016x") == qq.span_id)


@real("R2 a span written without ids is still a trace of its own (v1.1.0), with random ids, and nothing was dropped by the last check")
def _r2(ctx):
    T.request("GET", "/health", 200, 0.001)
    T._state["provider"].force_flush()
    h = [s for s in ctx["mem"].get_finished_spans() if s.name == "GET /health"]
    return len(h) == 1 and h[0].parent is None and T.status()["dropped"] == 0 and T.status()["sent"] >= 4


def _has(mod):
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


missing = [m for m in ("opentelemetry.sdk",) if not _has(m)]
if missing:
    note = f"part 2 (real library) NOT RUN HERE (no {', '.join(missing)}): {len(REAL)} checks - first run on the dev box after pip install {T.PACKAGE}"
    print("     " + note)
else:
    note = ""
    ctx = {}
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
