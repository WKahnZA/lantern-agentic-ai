"""Offline tests for Folio v0.8.2 (unit 29, 19 Oct 2026; M7: Folio p95 <= 20 s - measured 30.4 s, of which the lookups 15.1 s at p95):
each lookup that leaves the machine has its own limit (FOLIO_LOOKUP_TIMEOUT_S, default 4 s) and all of them a total (FOLIO_LOOKUPS_BUDGET_S,
default 6 s); no request or retry runs past it; a lookup that runs out of time says "not answered in time" and the fields it would have
fed follow Folio's gap rules.
The national catalogue is the REAL source layer (trace_sources) with a stand-in transport: fast, slow (it honours each request's timeout,
as urllib does), hung (it ignores it) or down (HTTP 503). The research index and the model are stand-ins. No network, no Azure, no agent
framework; sockets are blocked except asyncio's loopback pair (Windows). Run: python src/agents/tests/test_folio_lookups.py
"""
import asyncio, contextlib, io, json, os, socket, sys, threading, time, types

HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS); sys.path.insert(0, os.path.join(REPO, "data"))

failures, passed = [], []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    (passed if cond else failures).append(name)

_SOCK = []
_real_connect = socket.socket.connect
def _no_connect(self, addr, *a, **k):
    _SOCK.append(addr); raise OSError("network blocked in this test")
socket.socket.connect = _no_connect
_real_socketpair = socket.socketpair
def _socketpair(*a, **k):   # on Windows, asyncio's event loop makes a loopback socket pair (127.0.0.1) - not the network; let it through
    socket.socket.connect = _real_connect
    try:
        return _real_socketpair(*a, **k)
    finally:
        socket.socket.connect = _no_connect
socket.socketpair = _socketpair

# ---------------------------------------------------------------- stand-ins: the research index (Azure SDK), the model
SEARCH_KW = []
class FakeSearchClient:
    def __init__(self, endpoint=None, index_name=None, credential=None): pass
    def search(self, search_text=None, top=5, query_type=None, select=None, **kw):
        SEARCH_KW.append(kw)
        return [{"objectId": "MNAR-1", "title": "Portrait", "author": "BOILLY", "date": "1800", "domain": "peinture", "group": "peinture", "content": "x", "@search.score": 2.0}]
for name in ("azure", "azure.identity", "azure.search", "azure.search.documents"):
    sys.modules[name] = types.ModuleType(name)
sys.modules["azure.identity"].DefaultAzureCredential = lambda **kw: object()
sys.modules["azure.search.documents"].SearchClient = FakeSearchClient
os.environ["AUTHORITIES_FILE"] = os.path.join(HERE, "no-such-authorities-file.json")   # never the machine's authority list
for k in ("FOLIO_WITHHOLD", "FOLIO_REASONING_EFFORT", "FOLIO_MODEL_TOOLS", "FOLIO_AGENT_NAME", "FOLIO_AGENT_ID", "APIM_GATEWAY_URL",
          "SOURCES_VIA_GATEWAY", "TRACE_SOURCES", "FOLIO_LOOKUP_TIMEOUT_S", "FOLIO_LOOKUPS_BUDGET_S"):
    os.environ.pop(k, None)
for mod in ("trace_sources", "folio_tools", "folio_v0", "folio_agent"):
    sys.modules.pop(mod, None)
import trace_sources as ts                    # the real source layer
import folio_v0 as fv
import folio_agent
folio_agent.AGENT_ID = None                   # the direct route
fv.tools._load_authorities = lambda path=None: [{"id": "MNAR-AUTH-0001", "preferred": "BOILLY Louis Léopold", "born": 1761, "died": 1845, "object_count": 3, "identifiers": {}}]

# ---------------------------------------------------------------- the national catalogue's transport
ROW = {"Reference": "000PE000001", "Titre": "Portrait de jeune femme", "Auteur": "BOILLY Louis Léopold", "MILL": "1807",
       "Nom_officiel_musee": "musée A", "Ville": "Lille", "Mesures": "H. 81 ; l. 65 cm", "Materiaux_techniques": "huile sur toile", "Domaine": "peinture"}
MODE = {"kind": "fast", "hang_s": 2.5}
CALLS = []
def transport(url, headers, timeout, method="GET", data=None):
    CALLS.append((url, timeout, MODE["kind"]))
    if "/profile/" in url:
        return 200, json.dumps({"profile": {"header": ["Reference", "Titre", "Auteur"]}})
    if "api.pop.culture.gouv.fr/search" in url:                       # POP's own search: 404, as on the dev box since 5 Oct
        return 404, ""
    kind = MODE["kind"]
    if kind == "slow":                                                # waits its full timeout, then gives up - as urllib does
        time.sleep(timeout); raise TimeoutError("timed out")
    if kind == "hung":                                                # never answers in time, whatever the timeout
        time.sleep(MODE["hang_s"]); raise TimeoutError("timed out")
    if kind == "down":
        return 503, "down"
    return 200, json.dumps({"data": [dict(ROW)]})
ts.JocondeSource.transport = staticmethod(transport)
def searches():
    return sum(1 for c in CALLS if "tabular" in c[0] and "/profile/" not in c[0])

NOTICE = {"ref": "MNAR-2026.29.1", "title": "Portrait de jeune femme", "author": "BOILLY Louis Léopold", "date": "1807", "domain": "peinture"}
def limits(each, total):
    os.environ["FOLIO_LOOKUP_TIMEOUT_S"] = str(each); os.environ["FOLIO_LOOKUPS_BUDGET_S"] = str(total)
def defaults():
    os.environ.pop("FOLIO_LOOKUP_TIMEOUT_S", None); os.environ.pop("FOLIO_LOOKUPS_BUDGET_S", None)
def quiet(fn, *a, **k):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        out = fn(*a, **k)
    return out, buf.getvalue()
def line(used, tool):
    return next((u for u in used if u.get("tool") == tool), {})

# ---------------------------------------------------------------- 1 the settings
defaults()
check("the limits by default: 4 s for each lookup, 6 s for all of them", fv.tools.lookup_limits() == (4.0, 6.0))
limits("2.5", "abc")
check("the limits are settings: FOLIO_LOOKUP_TIMEOUT_S=2.5 is read; a value that is not a number leaves its default", fv.tools.lookup_limits() == (2.5, 6.0))
limits("-1", "0")
check("zero or a negative value leaves the defaults", fv.tools.lookup_limits() == (4.0, 6.0))
limits("500", "7")
check("at most 120 s", fv.tools.lookup_limits() == (120.0, 7.0))
defaults()

# ---------------------------------------------------------------- 2 fast lookups: unchanged
MODE["kind"] = "fast"; CALLS.clear(); ts.JocondeSource._seen.clear()
(res, used), log = quiet(fv.lookups_for, dict(NOTICE))
nat = res.get("catalogue_national") or {}
check("fast: the national catalogue finds its one record, with its citation", (nat.get("match") or {}).get("ref") == "000PE000001" and bool((nat["match"].get("citation") or {}).get("url")))
check("fast: the lines are v0.8.1's - found, with the holder; no time-limit wording, no status",
      line(used, "search_national_catalogue").get("en", "").startswith("national catalogue → found: « Portrait de jeune femme », musée A")
      and "status" not in line(used, "search_national_catalogue") and "not answered in time" not in json.dumps(used, ensure_ascii=False))
check("fast: the lines in v0.8.1's order - authority, dating, comparable objects, national catalogue",
      [u["tool"] for u in used] == ["lookup_authority", "normalise_date", "find_similar_objects", "search_national_catalogue"])
check("fast: nothing timed out; each lookup timed", fv.LOOKUPS_TIMED_OUT == [] and {"authority_and_date", "similar", "national"} <= set(fv.LOOKUP_TIMES))
check("fast: one search, no retry (the record is read from the search's own row)", searches() == 1)
check("fast: every request of the national catalogue is given at most 6 s (as since 5 Oct) and at most the time left",
      bool(CALLS) and all(0 < c[1] <= 4.0 for c in CALLS))
check("fast: the research index is asked within the time left (the whole call and each request)",
      bool(SEARCH_KW) and all(0 < SEARCH_KW[-1].get(k, 0) <= 4.0 for k in ("timeout", "connection_timeout", "read_timeout")))
check("the national search asks the national catalogue only, never the sources added on the Sources page (they are Trace's)",
      [c.get("source") for c in nat.get("consulted") or []] == ["joconde"])

# ---------------------------------------------------------------- 3 a slow national catalogue (it honours each request's timeout)
limits(1.0, 1.5); MODE["kind"] = "slow"; CALLS.clear(); ts.JocondeSource._seen.clear()
t = time.perf_counter(); (res, used), log = quiet(fv.lookups_for, dict(NOTICE)); took = time.perf_counter() - t
nat = res.get("catalogue_national") or {}
check(f"slow: the lookups end inside their limit (1.0 s each, 1.5 s in all): took {took:.2f} s", took < 1.15)
check("slow: no request was given more than the time left", all(c[1] <= 1.0 for c in CALLS))
check("slow: no retry - the time left could not hold it", searches() == 1)
nl = line(used, "search_national_catalogue")
check("slow: tools_used says 'not answered in time', with the limit, in both languages",
      nl.get("en") == "national catalogue → not answered in time (limit 1 s); nothing proposed from it"
      and nl.get("fr") == "catalogue national → pas de réponse à temps (limite 1 s) ; rien n'en est proposé" and nl.get("status") == "timeout")
check("slow: the prompt is given no record, and why", nat.get("match") is None and nat.get("note") == "not answered in time" and nat.get("timed_out") is True)
check("slow: the timings name it", fv.LOOKUPS_TIMED_OUT == ["national"] and fv.LOOKUP_TIMES["national"] <= 1.1)
check("slow: the comparable objects still answered", bool((res.get("objets_comparables") or {}).get("results")))

# ---------------------------------------------------------------- 4 a hung national catalogue (it ignores the timeout) - not waited for
limits(1.0, 1.5); MODE["kind"] = "hung"; MODE["hang_s"] = 2.5; ts.JocondeSource._seen.clear()
before = {th.ident for th in threading.enumerate()}
t = time.perf_counter(); (res, used), log = quiet(fv.lookups_for, dict(NOTICE)); took = time.perf_counter() - t
check(f"hung: the proposal does not wait for it - the lookups took {took:.2f} s (limit 1.0 s)", took < 1.15)
check("hung: 'not answered in time' in tools_used, nothing from it in the prompt",
      line(used, "search_national_catalogue").get("status") == "timeout" and (res.get("catalogue_national") or {}).get("match") is None)
check("hung: said once in the run's log", log.count("national catalogue not answered in time") == 1)
late = [th for th in threading.enumerate() if th.ident not in before and th.name.startswith("folio-lookup")]
MODE["kind"] = "fast"; defaults()
(res2, used2), _ = quiet(fv.lookups_for, dict(NOTICE))
times2 = dict(fv.LOOKUP_TIMES); timed2 = list(fv.LOOKUPS_TIMED_OUT)
for th in late:
    th.join(5)
check("hung: the late lookup finishes by itself and writes nothing into the next proposal's timings",
      bool(late) and all(not th.is_alive() for th in late) and fv.LOOKUP_TIMES == times2 and timed2 == [] and bool((res2.get("catalogue_national") or {}).get("match")))

# ---------------------------------------------------------------- 5 a source that is down: Folio's one retry, only when the time left holds it
import folio_tools as ft
saved = (ft.RETRY_AFTER_S, ft.MIN_ATTEMPT_S)
ft.RETRY_AFTER_S, ft.MIN_ATTEMPT_S = (0.3,), 0.2
try:
    limits(4.0, 6.0); MODE["kind"] = "down"; CALLS.clear(); ts.JocondeSource._seen.clear()
    (res, used), _ = quiet(fv.lookups_for, dict(NOTICE))
    check("down, time enough: the one retry is made", searches() == 2)
    check("down, time enough: said as v0.8.1 said it - not consulted this time, not 'not answered in time'",
          line(used, "search_national_catalogue").get("en") == "national catalogue → not consulted this time (the source did not answer); nothing proposed from it")
    ft.RETRY_AFTER_S, ft.MIN_ATTEMPT_S = (2.0,), 1.0
    limits(2.0, 3.0); CALLS.clear()
    t = time.perf_counter(); quiet(fv.lookups_for, dict(NOTICE)); took = time.perf_counter() - t
    check(f"down, 2 s left: no retry, since its 2-s wait would run past the limit - done in {took:.2f} s", searches() == 1 and took < 0.8)
finally:
    ft.RETRY_AFTER_S, ft.MIN_ATTEMPT_S = saved

# ---------------------------------------------------------------- 6 a lookup the model asks for keeps the same limit
limits(0.8, 6.0); MODE["kind"] = "slow"; ts.JocondeSource._seen.clear()
t = time.perf_counter(); out, _ = quiet(fv.tools.search_national_catalogue, "Portrait de jeune femme", "BOILLY Louis Léopold", "1807", ""); took = time.perf_counter() - t
check(f"a model's call of search_national_catalogue stops at its own limit (0.8 s): {took:.2f} s, timed out, nothing matched",
      took < 1.0 and out.get("timed_out") is True and out.get("match") is None)
check("the tools the model sees are unchanged (names, order; the tool version stays)",
      [f.__name__ for f in fv.tools.TOOLS] == ["lookup_authority", "normalise_date", "find_similar_objects", "search_national_catalogue"]
      and fv.tools.TOOLS_VERSION == "folio-tools-v0.1-2026-10-02")

# ---------------------------------------------------------------- 7 the whole proposal with a slow national catalogue
class FakeResult:
    def __init__(self, text): self.text = text
class FakeModel:
    def __init__(self, answer): self.answer, self.seen = answer, []
    async def run(self, message, **kw):
        self.seen.append(message)
        return FakeResult(json.dumps(self.answer, ensure_ascii=False))
ANSWER = {"proposal": {
    "title_display": {"value": "Portrait de jeune femme", "confidence": 0.9, "rationale": "Titre de la notice.", "rationale_en": "The record's title.", "source_fields": ["title"]},
    "dimensions": {"value": "H. 81 ; l. 65 cm", "confidence": 0.6, "rationale": "D'après la notice nationale.", "rationale_en": "From the national record.", "source_fields": ["national_catalogue"]},
    "technique": {"value": None, "gap": True, "confidence": 0.0, "source_fields": []}},
    "data_quality_flags": []}
BUILT = []
def run_folio(model, notice):
    def build(**kw):
        BUILT.append(kw); return model
    fv.build_agent = build
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        data, raw, prompt = asyncio.run(fv.propose(dict(notice)))
    return data, prompt, buf.getvalue()
limits(1.0, 1.5); MODE["kind"] = "slow"; ts.JocondeSource._seen.clear()
model = FakeModel(ANSWER)
t = time.perf_counter(); data, prompt, log = run_folio(model, NOTICE); took = time.perf_counter() - t
P = data["proposal"]
check(f"proposal: produced inside the budget with the model a stand-in - {took:.2f} s (lookups limited to 1.5 s)", took < 1.6)
check("proposal: tools_used carries the 'not answered in time' line",
      any(u.get("tool") == "search_national_catalogue" and "not answered in time" in u.get("en", "") for u in data["tools_used"]))
check("proposal: no field is invented - nothing keeps a value from the national catalogue that did not answer",
      not any(isinstance(s, dict) and s.get("value") not in (None, "", []) and "national_catalogue" in (s.get("source_fields") or []) for s in P.values()))
check("proposal: the field it would have fed is a gap, with the right reason in French and in English",
      P["dimensions"]["value"] is None and P["dimensions"].get("gap") is True
      and P["dimensions"]["gap_fr"] == "le catalogue national n'a pas répondu à temps : une personne fournit ce champ, ou demande une nouvelle proposition"
      and P["dimensions"]["gap_en"] == "the national catalogue did not answer in time: a person supplies this field, or asks for a new proposal")
check("proposal: a gap the model gave no reason for keeps its field's own reason (the existing rule)",
      P["technique"].get("gap") is True and (P["technique"]["gap_fr"], P["technique"]["gap_en"]) == fv.GAP_REASONS["technique"])
check("proposal: a field with its own source is untouched", P["title_display"]["value"] == "Portrait de jeune femme")
T = data.get("timings") or {}
check('proposal: the timings say which lookup ran out of time, and the limits; the code and the prompt are v0.9.0',
      T.get("lookups_timed_out") == ["national"] and T.get("lookup_limits") == {"each_s": 1.0, "total_s": 1.5} and T.get("code") == "folio-v0.9.0-2026-10-20"
      and fv.PROMPT_VERSION == "folio-v0.9.0-2026-10-20" and T.get("lookups_s", 9) <= 1.55)
check("proposal: the model is told the national catalogue did not answer in time (in the lookups' results it reads)",
      '"note": "not answered in time"' in json.dumps(BUILT[-1].get("context") or "", ensure_ascii=False).replace('\\"', '"'))

defaults()
print(f"{len(passed)} ok, {len(failures)} failed")
print(f"network attempts: {len(_SOCK)}")
sys.exit(1 if failures or _SOCK else 0)
