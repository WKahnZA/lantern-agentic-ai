"""Offline tests for Folio v0.8.1 (unit 17, 16 Oct 2026; tracker F-29, M7: Folio p95 <= 20 s, measured 32.1 s): the levers on Folio's time.
- shorter answers: each reason one short sentence (fifteen words at most); the gap texts no longer written twice - the code takes them from
  the reason; no tool call for what the lookups already gave;
- the two lookups that leave the machine (the comparable objects, the national catalogue) side by side - same results, same order;
- the parts of the time recorded in data["timings"] (M2's runner v1.3 sums them up per model);
- two settings to try in M2, both off by default: FOLIO_REASONING_EFFORT and FOLIO_MODEL_TOOLS.
The model is a stub (folio_core.build_agent replaced); the lookups are stubs; nothing is read from the machine, no network, no Azure, no
agent framework. Run: python src/agents/tests/test_folio_speed.py
"""
import asyncio, contextlib, io, json, os, socket, sys, time, types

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
def _socketpair(*a, **k):  # on Windows, asyncio's event loop makes a loopback socket pair (127.0.0.1) - not the network; let it through
    socket.socket.connect = _real_connect
    try:
        return _real_socketpair(*a, **k)
    finally:
        socket.socket.connect = _no_connect
socket.socketpair = _socketpair

for name in ("azure", "azure.identity", "azure.search", "azure.search.documents"):
    sys.modules.setdefault(name, types.ModuleType(name))
sys.modules["azure.identity"].DefaultAzureCredential = lambda **kw: object()
ts = types.ModuleType("trace_sources"); ts.SOURCES = {}; sys.modules["trace_sources"] = ts
os.environ["AUTHORITIES_FILE"] = os.path.join(HERE, "no-such-authorities-file.json")   # never the machine's authority list
for k in ("FOLIO_WITHHOLD", "FOLIO_REASONING_EFFORT", "FOLIO_MODEL_TOOLS", "FOLIO_AGENT_NAME", "FOLIO_AGENT_ID", "APIM_GATEWAY_URL"):
    os.environ.pop(k, None)
sys.modules.pop("folio_tools", None); sys.modules.pop("folio_core", None); sys.modules.pop("folio_agent", None)
import folio_core as fv
import folio_agent
folio_agent.AGENT_ID = None                                   # the direct route in these checks, unless a check says otherwise

AUTH = [{"id": "MNAR-AUTH-0001", "preferred": "BOILLY Louis Léopold", "born": 1761, "died": 1845, "object_count": 3, "identifiers": {}}]
fv.tools._load_authorities = lambda path=None: [dict(a) for a in AUTH]
SLOW = {"similar": 0.0, "national": 0.0, "fail_similar": False}
def _similar(q, top=5):
    time.sleep(SLOW["similar"])
    if SLOW["fail_similar"]:
        raise RuntimeError("index down")
    return {"query": q, "results": [{"objectId": "MNAR-1", "title": "Portrait"}, {"objectId": "MNAR-2", "title": "Étude"}]}
def _national(*a, **k):
    time.sleep(SLOW["national"])
    return {"title": a[0] if a else "", "consulted": [{"source": "joconde", "status": "ok"}], "match": None}
fv.tools.find_similar_objects = _similar
fv.tools.search_national_catalogue = _national

NOTICE = {"ref": "MNAR-2026.17.1", "title": "Portrait de jeune femme", "author": "BOILLY Louis Léopold", "date": "1807", "domain": "peinture"}

ANSWER = {"proposal": {"title_display": {"value": "Portrait de jeune femme", "confidence": 0.9, "rationale": "Titre de la notice.", "rationale_en": "The record's title.", "source_fields": ["title"]},
                       "dimensions": {"value": None, "gap": True, "confidence": 0.0, "rationale": "Ni la notice ni le catalogue national ne donnent les dimensions.",
                                      "rationale_en": "Neither the record nor the national catalogue gives the dimensions.", "source_fields": []}},
          "data_quality_flags": []}

class FakeResult:
    def __init__(self, text): self.text = text

class FakeModel:
    """The model: answers the fixed JSON; records what it was sent and the keyword arguments of each run; may call one tool."""
    def __init__(self, answer, call_tool=None): self.answer, self.seen, self.kw, self.call_tool, self.tools = answer, [], [], call_tool, None
    async def run(self, message, **kw):
        self.seen.append(message); self.kw.append(kw)
        if self.call_tool and self.tools:
            fn = next(t for t in self.tools if t.__name__ == self.call_tool)
            fn("BOILLY")
        return FakeResult(json.dumps(self.answer, ensure_ascii=False))

class MessageOnly(FakeModel):
    async def run(self, message):                            # an older build: no run options at all
        self.seen.append(message); self.kw.append({})
        return FakeResult(json.dumps(self.answer, ensure_ascii=False))

class RefusesEffort(FakeModel):
    async def run(self, message, **kw):                      # the service refuses the option (a model without reasoning)
        self.seen.append(message); self.kw.append(kw)
        if kw:
            raise ValueError("Unsupported parameter: 'reasoning_effort' is not supported with this model.")
        return FakeResult(json.dumps(self.answer, ensure_ascii=False))

BUILT = []
def run_folio(model, notice=NOTICE):
    def build(**kw):
        BUILT.append(kw); model.tools = kw.get("agent_tools")
        return model
    fv.build_agent = build
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        data, raw, prompt = asyncio.run(fv.propose(dict(notice)))
    return data, prompt, buf.getvalue()


# ---------------------------------------------------------------- 1 the version and the shorter answers the instructions ask for
I = fv.INSTRUCTIONS
check("v0.8.1's shorter answers, now in v0.9.0: the prompt version is folio-v0.9.0-2026-10-20 and the Foundry definition built from the code carries it (a new version to register)",
      fv.PROMPT_VERSION == "folio-v0.9.0-2026-10-20" and folio_agent.definition()["metadata"]["prompt_version"] == fv.PROMPT_VERSION
      and folio_agent.definition()["instructions"] == I)
check("shorter answers: each reason is one short sentence, fifteen words at most (FR and EN)", "en une phrase courte - quinze mots au plus -, en français" in I and '"rationale_en" (la même phrase en anglais)' in I)
check("shorter answers: the gap texts are no longer asked for - the reason says it once, the code takes gap_fr / gap_en from it",
      'n\'écris ni "gap_fr" ni "gap_en" : le système les reprend' in I and '"gap_fr": "...", "gap_en": "..."' not in I and I.count("gap_fr") == 1)
check("fewer round trips: the model is told never to call a tool for what the lookups already gave", "jamais pour ce que cette section donne déjà" in I)

# ---------------------------------------------------------------- 2 the two network lookups side by side - same results, same order, timed
SLOW.update(similar=0.4, national=0.4)
t = time.perf_counter(); results, used = fv.lookups_for(dict(NOTICE)); took = time.perf_counter() - t
check(f"the comparable objects and the national catalogue are looked up side by side: 0.4 s + 0.4 s took {took:.2f} s (under 0.7 s)", took < 0.7)
check("same results as before, written in the same order: authority, date, comparable objects, national catalogue",
      [u["tool"] for u in used] == ["lookup_authority", "normalise_date", "find_similar_objects", "search_national_catalogue"]
      and list(results) == ["autorite", "datation", "objets_comparables", "catalogue_national"]
      and [r["objectId"] for r in results["objets_comparables"]["results"]] == ["MNAR-1", "MNAR-2"] and results["catalogue_national"]["consulted"][0]["source"] == "joconde")
check("each lookup is timed (the parts go into data['timings'])", {"authority_and_date", "similar", "national"} <= set(fv.LOOKUP_TIMES) and fv.LOOKUP_TIMES["similar"] >= 0.39)
SLOW.update(similar=0.0, national=0.0, fail_similar=True)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    r2, u2 = fv.lookups_for(dict(NOTICE))
check("a lookup that fails is said and carried on, as before - the other one still answers",
      r2["objets_comparables"]["results"] == [] and r2["objets_comparables"]["note"] == "RuntimeError" and "comparable-objects search failed" in buf.getvalue()
      and r2["catalogue_national"]["consulted"][0]["status"] == "ok")
SLOW["fail_similar"] = False
full = dict(NOTICE, technique="huile sur toile", dimensions="40 x 32 cm")
r3, u3 = fv.lookups_for(full)
check("a record that already has its date, technique and dimensions still skips the national catalogue", "catalogue_national" not in r3 and "national" not in fv.LOOKUP_TIMES)

# ---------------------------------------------------------------- 3 the gap texts from the reason, and the timings
m = FakeModel(ANSWER)
data, prompt, log = run_folio(m)
dim = data["proposal"]["dimensions"]
check("a gap the model writes without gap_fr / gap_en gets both from its reason, in each language",
      dim["gap"] is True and dim["gap_fr"] == ANSWER["proposal"]["dimensions"]["rationale"] and dim["gap_en"] == ANSWER["proposal"]["dimensions"]["rationale_en"])
T = data.get("timings") or {}
check("the parts of the time travel with the proposal: total, lookups (each), the model, a retry, the work after the model, the tool calls, the route, the settings",
      {"total_s", "lookups_s", "lookup", "model_s", "json_retry_s", "json_retried", "after_model_s", "model_tool_calls", "route", "reasoning_effort", "model_tools"} <= set(T)
      and T["json_retried"] is False and T["model_tool_calls"] == 0 and T["route"] == "direct" and T["reasoning_effort"] is None and T["model_tools"] == "all"
      and T["total_s"] >= T["model_s"] >= 0 and {"similar", "national"} <= set(T["lookup"]))
m2 = FakeModel(ANSWER, call_tool="lookup_authority")
data2, _, _ = run_folio(m2)
check("a tool the model calls is counted in the timings and still shown in tools_used (by: model)",
      data2["timings"]["model_tool_calls"] == 1 and any(u.get("by") == "model" and u["tool"] == "lookup_authority" for u in data2["tools_used"]))

# ---------------------------------------------------------------- 4 FOLIO_REASONING_EFFORT - off by default; low travels as the run's options
check("no reasoning effort by default: the run gets the message alone, as before", m.kw == [{}])
os.environ["FOLIO_REASONING_EFFORT"] = "low"
m3 = FakeModel(ANSWER); d3, _, _ = run_folio(m3)
check("FOLIO_REASONING_EFFORT=low: the run gets options={'reasoning_effort': 'low'}, and the timings say which effort answered",
      m3.kw == [{"options": {"reasoning_effort": "low"}}] and d3["timings"]["reasoning_effort"] == "low")
m4 = MessageOnly(ANSWER); d4, _, log4 = run_folio(m4)
check("a build that takes no run options: the run goes ahead without the effort and the log says so in one line",
      len(m4.seen) == 1 and "the reasoning effort is not applied" in log4 and d4["proposal"]["title_display"]["value"] == "Portrait de jeune femme")
m5 = RefusesEffort(ANSWER); d5, _, log5 = run_folio(m5)
check("a model that refuses the effort: said in one line, run again once without it - the proposal still comes",
      m5.kw == [{"options": {"reasoning_effort": "low"}}, {}] and "refused the reasoning effort" in log5 and d5["proposal"]["title_display"]["value"] == "Portrait de jeune femme")
os.environ["FOLIO_REASONING_EFFORT"] = "turbo"
m6 = FakeModel(ANSWER); run_folio(m6)
check("a value that is not an effort (turbo) leaves the model's own default", m6.kw == [{}] and fv.reasoning_effort() is None)
os.environ.pop("FOLIO_REASONING_EFFORT", None)

# ---------------------------------------------------------------- 5 FOLIO_MODEL_TOOLS - all by default; none means no round trip
BUILT.clear(); run_folio(FakeModel(ANSWER))
check("by default the model is offered Folio's four tools, as before", len(BUILT[-1]["agent_tools"]) == 4)
os.environ["FOLIO_MODEL_TOOLS"] = "none"
BUILT.clear(); d7, _, _ = run_folio(FakeModel(ANSWER))
check("FOLIO_MODEL_TOOLS=none: no tools offered on the direct route (the lookups in the prompt only), and the timings say so",
      BUILT[-1]["agent_tools"] is None and d7["timings"]["model_tools"] == "none")
folio_agent.AGENT_ID = "Folio"
BUILT.clear(); run_folio(FakeModel(ANSWER))
check("the Foundry agent keeps its tools even with none - its registered definition carries them", BUILT[-1].get("hosted") is True and len(BUILT[-1]["agent_tools"]) == 4)
folio_agent.AGENT_ID = None
os.environ.pop("FOLIO_MODEL_TOOLS", None)

check(f"hermetic: no socket was opened by any check ({len(_SOCK)} attempt(s))", _SOCK == [])
socket.socket.connect = _real_connect
socket.socketpair = _real_socketpair
print(f"\n{len(passed)} ok, {len(failures)} failed")
sys.exit(1 if failures else 0)
