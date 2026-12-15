"""Offline checks for Trace's Foundry agent (unit 52, 21 Oct 2026; removed by 52b; restored by unit 57 for the production design -
Alex 18:55, "C: production only"): trace_agent.py v1.1 (the definition with Trace v1.1's instructions, the hosted run with its tools
executed here, the state deleted with AGENT_DELETE_CONVERSATIONS, the dry run) and trace_model's routes behind TRACE_AGENT_NAME (the agent,
then the gateway, then direct; unset = 52b's routes exactly). No network: the project's client is a fake.
Run: python src\\agents\\tests\\test_trace_agent.py"""
import io, json, os, sys
from contextlib import redirect_stdout
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS)
sys.path.insert(0, os.path.join(REPO, "data"))
for _k in ("TRACE_MODEL", "TRACE_AGENT_NAME", "FOUNDRY_PROJECT_ENDPOINT", "FOUNDRY_MODEL_CONNECTION", "AGENT_DELETE_CONVERSATIONS", "APIM_GATEWAY_URL",
           "APIM_SUBSCRIPTION_KEY", "APIM_MODELS_URL", "FOLIO_AGENT_NAME", "FOLIO_AGENT_ID", "TRACE_ENABLED"):
    os.environ.pop(_k, None)
for _m in ("azure.search.documents", "azure.ai.projects"):
    sys.modules[_m] = None
import trace_v0 as T          # noqa: E402
import trace_model as TM      # noqa: E402
import trace_agent as TA      # noqa: E402

ok = fail = 0


def check(name, cond):
    global ok, fail
    ok += bool(cond); fail += (not cond)
    print(("ok   " if cond else "FAIL ") + name)


# ---------------------------------------------------------------- the definition (v1.1)
d = TA.definition()
tools = {t["function"]["name"]: t["function"] for t in d["tools"]}
check("1 the definition: the agent 'Trace', Trace v1.1's instructions VERBATIM (the origin among them), the deployment as its model, the versions in its metadata",
      d["name"] == "Trace" and d["instructions"] == TM.INSTRUCTIONS and "ORIGIN" in d["instructions"] and d["model"] == TM.DEPLOYMENT
      and d["metadata"]["prompt_version"] == TM.PROMPT_VERSION == "trace-prompt-v1.2.2-2026-10-22" and d["metadata"]["agent_version"] == TA.AGENT_VERSION   # [52c: rewritten on purpose - v1.2, the roles] [52d: rewritten on purpose - v1.2.1, the holder as the quote writes it] [52e: rewritten on purpose - v1.2.2, which side]
      and TA.AGENT_VERSION.startswith("trace-agent-v1.2.2-") and '# v1.2.1 line kept: AGENT_VERSION = "trace-agent-v1.2.1-2026-10-22"' in open(TA.__file__, encoding="utf-8").read() and '# v1.2 line kept: AGENT_VERSION = "trace-agent-v1.2-2026-10-22"' in open(TA.__file__, encoding="utf-8").read()
      and '# v1.1 line kept: AGENT_VERSION = "trace-agent-v1.1-2026-10-21"' in open(TA.__file__, encoding="utf-8").read()
      and '# v1.0 line kept: AGENT_VERSION = "trace-agent-v1.0-2026-10-21"' in open(TA.__file__, encoding="utf-8").read())
check("2 its tools are the source searches: search_sources(name, title_or_maker) and read_record(source, ref), described as trace_model.TOOL_DOCS",
      sorted(tools) == ["read_record", "search_sources"] and tools["search_sources"]["parameters"]["required"] == ["name"]
      and sorted(tools["search_sources"]["parameters"]["properties"]) == ["name", "title_or_maker"] and tools["read_record"]["parameters"]["required"] == ["source", "ref"]
      and tools["search_sources"]["description"] == TM.TOOL_DOCS["search_sources"].split("\n")[0][:300]
      and tools["read_record"]["description"] == TM.TOOL_DOCS["read_record"].split("\n")[0][:300])
_run_tools = TM.Research({"title": "t"}, {}, set(), None, None, None, 1e9, lambda: 0, {"on": False}).tools()
check('3 the per-run tools carry the registered names and descriptions (what the agent asks for is what runs here)',
      {k: v.__doc__ for k, v in _run_tools.items()} == TM.TOOL_DOCS and sorted(_run_tools) == sorted(tools)
      and not hasattr(TM, "search_sources") and not hasattr(TM, "read_record"))
check("4 TRACE_AGENT_NAME decides the route, read at each call", TA.hosted() is False and (os.environ.__setitem__("TRACE_AGENT_NAME", "Trace") or TA.hosted()) is True
      and TA.agent_name() == "Trace" and (os.environ.pop("TRACE_AGENT_NAME") and TA.hosted()) is False)
os.environ["FOUNDRY_MODEL_CONNECTION"] = "models-gateway"
d_gw = TA.definition()
os.environ.pop("FOUNDRY_MODEL_CONNECTION")
check("5 57: at registration with FOUNDRY_MODEL_CONNECTION (production: models-gateway) the agent's model is '<connection>/<deployment>', so Agent Service calls the model through API Management; unset, the deployment's own name",
      d_gw["model"] == f"models-gateway/{TM.DEPLOYMENT}" and TA.model_name() == TM.DEPLOYMENT)

# ---------------------------------------------------------------- the hosted run: the agent asks, the host searches
sent, deleted = [], []


class FakeResponses:
    def __init__(self, script):
        self.script = list(script)

    def create(self, **kw):
        sent.append(kw)
        r = self.script.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r

    def delete(self, rid):
        deleted.append(("response", rid))


def fake_client(script, refuse_delete=False):
    def conv_delete(cid):
        if refuse_delete:
            raise PermissionError("no")
        deleted.append(("conversation", cid))
    return lambda: SimpleNamespace(conversations=SimpleNamespace(create=lambda: SimpleNamespace(id="conv-1"), delete=conv_delete),
                                   responses=FakeResponses(script))


calls = []


def search_sources(name, title_or_maker=""):
    calls.append(name)
    return {"status": "nothing", "query": f"{name} x"}


def explode(source, ref):
    raise ValueError("no such record")


fc1 = SimpleNamespace(type="function_call", name="search_sources", arguments=json.dumps({"name": "Félix Fénéon"}), call_id="c1")
fc2 = SimpleNamespace(type="function_call", name="read_record", arguments=json.dumps({"source": "joconde", "ref": "M1"}), call_id="c2")
fc3 = SimpleNamespace(type="function_call", name="drop_table", arguments="{}", call_id="c3")
script = [SimpleNamespace(id="resp-1", output=[fc1, fc2, fc3], usage=SimpleNamespace(input_tokens=1000, output_tokens=50)),
          SimpleNamespace(id="resp-2", output=[], output_text='{"links": [], "names": [], "suggestions": [], "origin": null}', usage=SimpleNamespace(input_tokens=1200, output_tokens=80))]
run = TA.HostedRun({"search_sources": search_sources, "read_record": explode}, client_factory=fake_client(script))
text = run.run_sync("read these texts")
outs = sent[1]["input"]
check("6 the hosted run: one conversation, the agent by name (agent_reference 'Trace'), the message as sent",
      sent[0]["conversation"] == "conv-1" and sent[0]["extra_body"] == {"agent_reference": {"name": "Trace", "type": "agent_reference"}} and sent[0]["input"] == "read these texts")
check("7 each function call runs HERE and its output goes back on the same conversation; a tool's failure or an unknown tool is an error the model reads, never a dead run",
      calls == ["Félix Fénéon"] and [o["call_id"] for o in outs] == ["c1", "c2", "c3"] and json.loads(outs[0]["output"])["status"] == "nothing"
      and "ValueError" in json.loads(outs[1]["output"])["error"] and "unknown tool drop_table" in json.loads(outs[2]["output"])["error"])
check("8 the answer's text comes back, and the tokens of every response are added up (for the measurement)",
      text == '{"links": [], "names": [], "suggestions": [], "origin": null}' and run.usage == {"input_tokens": 2200, "output_tokens": 130} and run.rounds == 1)
check("9 57: AGENT_DELETE_CONVERSATIONS off (the demo): nothing is deleted - the conversation stays, as before", deleted == [] and run.deleted is None)
loop = [SimpleNamespace(output=[fc1], usage=None) for _ in range(TA.MAX_TOOL_ROUNDS + 1)] + [SimpleNamespace(output=[], output_text="{}", usage=None)]
sent.clear()
run2 = TA.HostedRun({"search_sources": search_sources}, client_factory=fake_client(loop))
run2.run_sync("x")
check("10 an agent that keeps asking for tools is stopped after MAX_TOOL_ROUNDS rounds", run2.rounds == TA.MAX_TOOL_ROUNDS and len(sent) == TA.MAX_TOOL_ROUNDS + 1)

os.environ["AGENT_DELETE_CONVERSATIONS"] = "1"
sent.clear(); deleted.clear()
script3 = [SimpleNamespace(id="resp-a", output=[fc1], usage=None), SimpleNamespace(id="resp-b", output=[], output_text="{}", usage=None)]
run3 = TA.HostedRun({"search_sources": search_sources}, client_factory=fake_client(script3))
run3.run_sync("x")
_bg = run3.deleter is not None and run3.deleter.name == "trace-agent-delete" and not run3.deleter.daemon
run3.deleter.join(5)
check("11 57: AGENT_DELETE_CONVERSATIONS on (production): when the reading ends, its stored responses and then its conversation are deleted - in a background thread (not a daemon), outside the reading's 90 s",
      _bg and deleted == [("response", "resp-a"), ("response", "resp-b"), ("conversation", "conv-1")] and run3.deleted == {"responses": 2, "conversation": True, "errors": []})
deleted.clear()
run4 = TA.HostedRun({"search_sources": search_sources}, client_factory=fake_client([SimpleNamespace(id="resp-x", output=[fc1], usage=None), TimeoutError("read timed out")]))
try:
    run4.run_sync("x"); raised = False
except TimeoutError:
    raised = True
run4.deleter.join(5)
check("12 57: a reading that fails part-way still deletes what it stored (then the failure goes on to the next route)",
      raised and deleted == [("response", "resp-x"), ("conversation", "conv-1")])
deleted.clear()
buf = io.StringIO()
with redirect_stdout(buf):
    run5 = TA.HostedRun({}, client_factory=fake_client([SimpleNamespace(id="resp-y", output=[], output_text="{}", usage=None)], refuse_delete=True))
    t5 = run5.run_sync("x")
    run5.deleter.join(5)
check("13 57: a delete the service refuses is one log line, never a failed reading", t5 == "{}" and run5.deleted["conversation"] is False
      and "not all deleted" in buf.getvalue())
os.environ.pop("AGENT_DELETE_CONVERSATIONS")
try:
    TA.HostedRun({})
    unavailable = False
except TA.HostedAgentUnavailable as ex:
    unavailable = "azure-ai-projects is not installed" in str(ex)
check("14 a host without azure-ai-projects: the hosted route says so (HostedAgentUnavailable) and the reader goes on to the gateway", unavailable)
buf = io.StringIO()
with redirect_stdout(buf):
    dd = TA.register(dry_run=True)
check("15 --dry-run prints the definition and registers nothing (no network)", dd["name"] == "Trace" and "nothing registered" in buf.getvalue() and '"name": "Trace"' in buf.getvalue())
_src = open(os.path.join(AGENTS, "trace_agent.py"), encoding="utf-8").read()
check("16 registration writes data/curated/trace-agent.json and names the next step (register-agents.ps1 -Assistant Trace); never -Agent (PowerShell: $agent exists)",
      'RECORD_FILE = os.path.join(REPO_ROOT, "data", "curated", "trace-agent.json")' in _src and "register-agents.ps1 -Agent " not in _src
      and "infra\\\\register-agents.ps1 -Assistant Trace" in _src and "FOUNDRY_MODEL_CONNECTION" in _src)

# ---------------------------------------------------------------- the routes (trace_model.ModelReader) behind TRACE_AGENT_NAME
_orig_call = TM.call_route
log, fail_routes = [], set()


def fake_call(route, msg, tools_):
    log.append(route)
    if route in fail_routes:
        raise RuntimeError(f"{route} down")
    return json.dumps({"links": [], "names": [], "suggestions": []}), {"input_tokens": 10, "output_tokens": 5}


TM.call_route = fake_call
try:
    os.environ["TRACE_AGENT_NAME"] = "Trace"; os.environ["APIM_GATEWAY_URL"] = "https://apim.example.invalid"
    r1 = TM.ModelReader(); a1 = r1("m", {})
    fail_routes = {"foundry-agent"}; log.clear()
    r2 = TM.ModelReader(); a2 = r2("m", {}); a2b = r2("m", {}); log2 = list(log)
    os.environ.pop("APIM_GATEWAY_URL"); fail_routes = set()
    r3 = TM.ModelReader()
    os.environ.pop("TRACE_AGENT_NAME"); os.environ["APIM_GATEWAY_URL"] = "https://apim.example.invalid"
    r4 = TM.ModelReader()
    os.environ.pop("APIM_GATEWAY_URL")
    r5 = TM.ModelReader()
finally:
    TM.call_route = _orig_call
    for _k in ("TRACE_AGENT_NAME", "APIM_GATEWAY_URL"):
        os.environ.pop(_k, None)
check("17 57: TRACE_AGENT_NAME set - the agent first, then the gateway, then direct; its answer's runtime says foundry-agent:<name>",
      [r for r, _ in r1.routes] == ["foundry-agent", "gateway", "direct"] and a1[2:] == ("foundry-agent", "foundry-agent:Trace"))
check("18 57: the agent fails - the gateway answers (model:<deployment>); the failed route is not tried again for the same object",
      a2[2:] == ("gateway", f"model:{TM.DEPLOYMENT}") and log2 == ["foundry-agent", "gateway", "gateway"] and r2.failed[0][0] == "foundry-agent")
check("19 57: no gateway set (the dev box): the agent, then direct", [r for r, _ in r3.routes] == ["foundry-agent", "direct"])
check("20 57: TRACE_AGENT_NAME unset (the demo): exactly 52b's routes - the gateway, then direct; direct alone without a gateway",
      [r for r, _ in r4.routes] == ["gateway", "direct"] and [r for r, _ in r5.routes] == ["direct"])

sent_runs = []


class FakeHostedRun:
    def __init__(self, tools_):
        self.tools = tools_; self.usage = {"input_tokens": 7, "output_tokens": 3}

    def run_sync(self, message):
        sent_runs.append((message, sorted(self.tools)))
        return "{}"


_orig_hr = TA.HostedRun
TA.HostedRun = FakeHostedRun
try:
    got = TM.call_route("foundry-agent", "read", {"search_sources": search_sources, "read_record": explode})
finally:
    TA.HostedRun = _orig_hr
check("21 57: the agent route runs trace_agent.HostedRun with this object's two tools (they run here) and returns its text and tokens",
      got == ("{}", {"input_tokens": 7, "output_tokens": 3}) and sent_runs == [("read", ["read_record", "search_sources"])])

# ---------------------------------------------------------------- end to end: the reading by the agent, the rules still decide
FIX = {"ref": "SYN-0003", "title": "Portrait de femme au châle bleu", "author": "Attribué à VALCOURT Étienne de (fictional painter, 1665–1741)", "date": "vers 1710",
       "history": "Collection Rosenval (fictional), Paris, jusqu'en 1938 ; [aucune trace 1938–1946] ; galerie Dumont (fictional), Paris, 1947 ; achat par l'État, 1952"}
answer = {"links": [{"holder": "galerie Dumont (fictional)", "role": "dealer", "date": "1947", "source": "S1", "quote": "galerie Dumont (fictional), Paris, 1947"}],
          "names": [], "suggestions": [], "origin": None}
TM.call_route = lambda route, msg, tools_: (json.dumps(answer), {"input_tokens": 40, "output_tokens": 9}) if route == "foundry-agent" else (_ for _ in ()).throw(RuntimeError("not this route"))
os.environ["TRACE_AGENT_NAME"] = "Trace"
try:
    p = T.research(dict(FIX), None, consult=lambda q, title=None: {"candidates": [], "consulted": [{"source": "joconde", "status": "ok"}]},
                   best_match=lambda *a, **k: None, fetch=lambda c: None, budget_s=30)
finally:
    TM.call_route = _orig_call
    os.environ.pop("TRACE_AGENT_NAME", None)
check("22 57: end to end with the agent - the event's runtime says foundry-agent:Trace, the kept link carries its quote (rule 1 in code), the rules grade",
      p.get("runtime") == "foundry-agent:Trace" and p.get("model_links") and p["model_links"][0]["quote"] == "galerie Dumont (fictional), Paris, 1947"
      and p.get("grade") in ("assuré", "probable", "incomplet"))
_df = open(os.path.join(AGENTS, "Dockerfile"), encoding="utf-8").read()
check("23 57: the host image carries trace_agent.py again (the 6 Oct lesson: a module left out crashed the host)",
      "COPY src/agents/trace_model.py src/agents/trace_agent.py /app/src/agents/" in _df)

print(f"{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)
