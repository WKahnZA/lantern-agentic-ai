"""Offline tests for Folio in Foundry Agent Service (src/agents/folio_agent.py + folio_v0 v0.6.0) - no Azure, no model, no network.
Run: python src/agents/tests/test_folio_agent.py

Pins what option B promises:
  1. the DEFINITION registered in the project is the code's own - the standing instructions verbatim, the four tools by name,
     the versions in the metadata - so what the portal shows is what runs;
  2. the hosted route is OFF until FOLIO_AGENT_ID is set: nothing changes on the host until Friday's step;
  3. with the id set, the hosted agent is built by id from the framework's Foundry client (whichever spelling this build has);
  4. a hosted agent that cannot be built - or fails at run time - never stops a proposal: the direct route answers and the
     proposal says `runtime: direct`; when the hosted route answers, the proposal says `runtime: foundry-agent:<id>`;
  5. the registration dry run prints the definition and touches nothing;
  6. (13 Oct 2026 night) the LIVE host can take the agent route: its image installs azure-ai-projects, pinned inside the range
     the Agent Framework accepts, and infra/register-agents.ps1 puts on the host the names folio_agent.py reads
     (FOLIO_AGENT_NAME - 2.x agents by name - and FOUNDRY_PROJECT_ENDPOINT). An image without the library still answers (direct).
Fake modules stand in for agent_framework and azure.identity (sys.modules), as test_echo does for the search SDK.
"""
import asyncio, io, json, os, sys, types, contextlib

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.dirname(HERE)
sys.path.insert(0, AGENTS)
os.environ.pop("FOLIO_AGENT_ID", None)
os.environ.pop("APIM_GATEWAY_URL", None)
# G-36: the checks set what they measure - the machine's own settings never reach them. The dev box carries
# FOLIO_AGENT_NAME=Folio (register-agents.ps1): 8 checks went red, and with the SDK installed those runs reached the real clients.
for _k in ("FOLIO_AGENT_NAME", "FOUNDRY_PROJECT_ENDPOINT", "APIM_SUBSCRIPTION_KEY", "FOLIO_READ_IMAGES", "FOLIO_WITHHOLD",
           "SEARCH_RESEARCH_ENDPOINT", "SEARCH_RESEARCH_INDEX", "AUTHORITIES_FILE"):
    os.environ.pop(_k, None)
for _m in ("azure.ai.projects", "azure.ai.projects.models", "azure.search.documents"):
    sys.modules[_m] = None      # never the real client, installed or not - a check that needs one installs its own fake

FAILS = 0
def check(name, cond):
    global FAILS
    if not cond: FAILS += 1
    print(("ok   " if cond else "FAIL ") + name)


# ---------------------------------------------------------------- fakes
class FakeResult:
    def __init__(self, text): self.text = text

class FakeAgent:
    def __init__(self, label, answer=None, fail=False, **kw):
        self.label, self.answer, self.fail, self.kw = label, answer, fail, kw
    async def run(self, message):
        if self.fail: raise RuntimeError(f"{self.label} refused")
        return FakeResult(self.answer)

ANSWER = json.dumps({"proposal": {"title_display": {"value": "Le Radeau", "confidence": 0.9, "rationale": "titre", "source_fields": ["title"]}},
                     "data_quality_flags": [], "needs_human": True})

def install_fakes(hosted_ok=True, hosted_run_fails=False, azure_classes=("AzureAIAgentClient",)):
    """A fake agent_framework: Agent(client=...) builds on any client; agent_framework.azure exposes the Foundry client by the
    given names; agent_framework.openai exposes the direct client. Records every construction."""
    log = {"clients": [], "agents": []}
    af = types.ModuleType("agent_framework")
    class Agent:
        def __init__(self, client=None, name=None, instructions=None, tools=None):
            label = getattr(client, "label", "?")
            log["agents"].append({"client": label, "name": name, "instructions": instructions, "tools": tools})
            self._a = FakeAgent(label, ANSWER, fail=(label == "foundry" and hosted_run_fails))
        async def run(self, message): return await self._a.run(message)
    af.Agent = Agent
    af_azure = types.ModuleType("agent_framework.azure")
    def make_client(label):
        class Client:
            def __init__(self, **kw):
                if label == "foundry" and not hosted_ok:
                    raise TypeError("unexpected keyword 'project_endpoint'")
                self.label = label; self.kw = kw; log["clients"].append((label, kw))
        return Client
    for n in azure_classes:
        setattr(af_azure, n, make_client("foundry"))
    af_openai = types.ModuleType("agent_framework.openai")
    af_openai.OpenAIChatCompletionClient = make_client("direct")
    af.azure = af_azure; af.openai = af_openai
    sys.modules["agent_framework"] = af; sys.modules["agent_framework.azure"] = af_azure; sys.modules["agent_framework.openai"] = af_openai
    ident = types.ModuleType("azure.identity"); ident_aio = types.ModuleType("azure.identity.aio")
    class Cred:
        def __init__(self, **kw): pass
    ident.DefaultAzureCredential = Cred; ident_aio.DefaultAzureCredential = Cred
    azure = sys.modules.get("azure") or types.ModuleType("azure"); sys.modules["azure"] = azure
    sys.modules["azure.identity"] = ident; sys.modules["azure.identity.aio"] = ident_aio
    return log

def fresh_modules():
    for m in ("folio_v0", "folio_agent"):
        sys.modules.pop(m, None)
    import folio_agent, folio_v0
    return folio_agent, folio_v0

NOTICE = {"ref": "T-0001", "title": "Le Radeau de la Méduse", "author": "GÉRICAULT Théodore", "date": "1818", "domain": "peinture",
          "technique": "huile sur toile", "dimensions": "H. 491 ; L. 716", "description": "", "has_image": False}


# ---------------------------------------------------------------- 1. the definition
install_fakes()
fa, fv = fresh_modules()
d = fa.definition()
check("definition: the standing instructions travel verbatim", d["instructions"] == fv.INSTRUCTIONS and len(d["instructions"]) > 1000)
names = [t["function"]["name"] for t in d["tools"]]
check("definition: the four tools by name, in the code's order", names == [f.__name__ for f in fa.tools.TOOLS] and len(names) == 4)
check("definition: the versions ride in the metadata", d["metadata"]["prompt_version"] == fv.PROMPT_VERSION and d["metadata"]["tools_version"] == fa.tools.TOOLS_VERSION)
check("definition: the model is the configured deployment", d["model"] == fv.DEPLOYMENT)
la = next(t for t in d["tools"] if t["function"]["name"] == "lookup_authority")["function"]["parameters"]
check("tools: a simple parameter is offered, a required one is required", la["properties"].get("name", {}).get("type") == "string" and la["required"] == ["name"])
check("tools: the pre-loaded authority list is internal - never offered to the model", "authorities" not in la["properties"] and la["properties"].get("limit", {}).get("type") == "integer")
sn = next(t for t in d["tools"] if t["function"]["name"] == "search_national_catalogue")["function"]["parameters"]
check("tools: optional strings are properties, not required", set(sn["properties"]) == {"title", "author", "date", "dimensions"} and sn["required"] == ["title"])
check("definition: it says what the agent may write", "MetadataProposed" in d["metadata"]["writes"] and "never a publication" in d["description"])

# ---------------------------------------------------------------- 2. off until the id is set
check("hosted(): off when FOLIO_AGENT_ID is unset", fa.hosted() is False)
log = install_fakes(); fa, fv = fresh_modules()
data, text, prompt = asyncio.run(fv.propose(dict(NOTICE)))
check("unset: the proposal is produced by the direct route", data["runtime"] == "direct" and data["proposal"]["title_display"]["value"] == "Le Radeau")
check("unset: no Foundry client was ever constructed", all(lbl != "foundry" for lbl, _ in log["clients"]))

# ---------------------------------------------------------------- 3. the hosted route, by id
os.environ["FOLIO_AGENT_ID"] = "asst_test123"
log = install_fakes(); fa, fv = fresh_modules()
check("hosted(): on when FOLIO_AGENT_ID is set", fa.hosted() is True)
data, text, prompt = asyncio.run(fv.propose(dict(NOTICE)))
check("set: the hosted route answers and the proposal says so", data["runtime"] == "foundry-agent:asst_test123")
f_clients = [kw for lbl, kw in log["clients"] if lbl == "foundry"]
check("set: the Foundry client is built by agent id, on the project endpoint", f_clients and f_clients[0].get("agent_id") == "asst_test123" and "project_endpoint" in f_clients[0] and f_clients[0]["project_endpoint"].startswith("https://"))
check("set: this notice's data and the tools travel with the run", log["agents"] and "DONNÉES DE CETTE NOTICE" in (log["agents"][0]["instructions"] or "") and log["agents"][0]["tools"])
check("set: the direct client was not needed", all(lbl != "direct" for lbl, _ in log["clients"]))
check("set: the log names the spelling that built it", "AzureAIAgentClient" in fa.LAST_PATH)

# a build that spells the client differently
log = install_fakes(azure_classes=("AzureAIClient",)); fa, fv = fresh_modules()
data, _, _ = asyncio.run(fv.propose(dict(NOTICE)))
check("set: another spelling of the client is found", data["runtime"].startswith("foundry-agent:") and "AzureAIClient" in fa.LAST_PATH)

# ---------------------------------------------------------------- 4. never a dead demo
log = install_fakes(hosted_ok=False); fa, fv = fresh_modules()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    data, _, _ = asyncio.run(fv.propose(dict(NOTICE)))
check("hosted cannot be built: the direct route answers, the proposal says direct", data["runtime"] == "direct" and data["proposal"]["title_display"]["value"] == "Le Radeau")
check("hosted cannot be built: one plain line in the log says so", "hosted failed" in buf.getvalue() and "trying direct" in buf.getvalue())

log = install_fakes(hosted_run_fails=True); fa, fv = fresh_modules()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    data, _, _ = asyncio.run(fv.propose(dict(NOTICE)))
check("hosted fails at run time: the direct route still answers", data["runtime"] == "direct" and "foundry refused" in buf.getvalue())

# no framework client of any Foundry spelling in the build
log = install_fakes(azure_classes=()); fa, fv = fresh_modules()
try:
    fa.build_hosted("x", None); check("no Foundry client in the build: HostedAgentUnavailable", False)
except fa.HostedAgentUnavailable as ex:
    check("no Foundry client in the build: HostedAgentUnavailable, every spelling named", "AzureAIAgentClient: not in this build" in str(ex))

# the gateway still has its fallback behind the hosted route
os.environ["APIM_GATEWAY_URL"] = "https://apim.example"
log = install_fakes(hosted_ok=False); fa, fv = fresh_modules()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    data, _, _ = asyncio.run(fv.propose(dict(NOTICE)))
check("with a gateway: routes are hosted -> gateway -> direct", data["runtime"] == "gateway" and "trying gateway" in buf.getvalue())
os.environ.pop("APIM_GATEWAY_URL")

# ---------------------------------------------------------------- 5. the dry run
os.environ.pop("FOLIO_AGENT_ID")
install_fakes(); fa, fv = fresh_modules()
_pc_called = []
fa._project_client = lambda: _pc_called.append(1) or (_ for _ in ()).throw(AssertionError("no project client in a dry run"))
# 14 Oct 2026 (the dev box's run): where Folio is really registered (the dev box, 13 Oct) the record file exists already - the dry run
# must leave it exactly as it was (not written, not removed), so the check compares before and after instead of asking for no file.
_rec_state = lambda: open(fa.RECORD_FILE, "rb").read() if os.path.exists(fa.RECORD_FILE) else None
_rec_before = _rec_state()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    out = fa.register(dry_run=True)
check("dry run: prints the definition and registers nothing", "dry run - nothing registered" in buf.getvalue() and out["name"] == "Folio" and not _pc_called)
check("dry run: the record file is left as it was (not written, not removed)", _rec_state() == _rec_before)

# ---------------------------------------------------------------- 6. v0.3 the run path (Responses + agent reference, tools run here)
# Microsoft Learn's documented path for azure-ai-projects 2.x - a fake project module stands in (no network on either machine).
class _Obj:
    def __init__(self, **kw): self.__dict__.update(kw)
class FakeOpenAI:
    def __init__(self, replies):
        self.replies = list(replies); self.created = []; self.convs = []
        outer = self
        class Conv:
            def create(self): c = _Obj(id=f"conv_{len(outer.convs) + 1}"); outer.convs.append(c.id); return c
            def delete(self, conversation_id=None): outer.convs.remove(conversation_id)
        class Resp:
            def create(self, **kw): outer.created.append(kw); return outer.replies.pop(0)
        self.conversations = Conv(); self.responses = Resp()
def _replies():
    return [_Obj(output=[_Obj(type="function_call", name="normalise_date", arguments=json.dumps({"text": "vers 1650"}), call_id="call_1")], output_text=""),
            _Obj(output=[_Obj(type="message")], output_text=ANSWER)]
os.environ.pop("FOLIO_AGENT_ID", None); os.environ["FOLIO_AGENT_NAME"] = "Folio"
install_fakes(); fa, fv = fresh_modules()
_calls = []
_tools = [fv._recorded(fa.tools.normalise_date, _calls)]
_fo = FakeOpenAI(_replies())
_hr = fa.HostedRun(fv.INSTRUCTIONS + "\n\n=== DONNÉES DE CETTE NOTICE (fournies par le système) ===\nNotice brute (JSON) : {}", _tools, client_factory=lambda: _fo)
_res = asyncio.run(_hr.run("Propose la notice améliorée pour l'objet T-0001."))
_ref = {"agent_reference": {"name": "Folio", "type": "agent_reference"}}
check("v0.3 hosted() is on with FOLIO_AGENT_NAME and the runtime names the agent", fa.hosted() is True and fa.AGENT_ID == "Folio")
check("v0.3 the run: the agent is referenced by name on every call, on one conversation; the first message carries this notice's data and the request (not the standing text)",
      len(_fo.created) == 2 and all(c["extra_body"] == _ref and c["conversation"] == "conv_1" for c in _fo.created)
      and "DONNÉES DE CETTE NOTICE" in _fo.created[0]["input"] and "T-0001" in _fo.created[0]["input"] and fv.INSTRUCTIONS[:200] not in _fo.created[0]["input"])
_out = _fo.created[1]["input"]
check("v0.3 a function_call is run HERE with the code's own tool (recorded for the Workbench) and returned on the same conversation",
      isinstance(_out, list) and _out[0]["type"] == "function_call_output" and _out[0]["call_id"] == "call_1"
      and json.loads(_out[0]["output"]) == json.loads(json.dumps(fa.tools.normalise_date("vers 1650"), default=str)) and len(_calls) == 1 and _calls[0]["tool"] == "normalise_date")
check("v0.3 the answer comes back as .text; the conversation is kept (the portal's evidence)", _res.text == ANSWER and _fo.convs == ["conv_1"])
_fo.replies.append(_Obj(output=[], output_text=ANSWER))
_res2 = asyncio.run(_hr.run("Ta réponse n'était pas un JSON valide."))
check("v0.3 the JSON retry continues the same conversation without repeating the data", _res2.text == ANSWER and _fo.created[2]["conversation"] == "conv_1"
      and _fo.created[2]["input"] == "Ta réponse n'était pas un JSON valide.")
try:
    asyncio.run(_hr.run(object())); _pic = False
except TypeError:
    _pic = True
check("v0.3 a picture message is refused (text only) - folio_v0 retries the same route with text", _pic)
# the whole route through propose(): a fake azure.ai.projects whose client is the fake OpenAI client
_fo2 = FakeOpenAI(_replies())
_proj = types.ModuleType("azure.ai.projects")
class _AIProjectClient:
    def __init__(self, endpoint=None, credential=None): self.endpoint = endpoint
    def get_openai_client(self): return _fo2
_proj.AIProjectClient = _AIProjectClient
sys.modules["azure.ai"] = sys.modules.get("azure.ai") or types.ModuleType("azure.ai"); sys.modules["azure.ai.projects"] = _proj
log = install_fakes(); fa, fv = fresh_modules()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    data, _, _ = asyncio.run(fv.propose(dict(NOTICE)))
check("v0.3 through propose(): the hosted route answers by name and the proposal says runtime foundry-agent:Folio; no framework client was built",
      data["runtime"] == "foundry-agent:Folio" and len(_fo2.created) == 2 and all(lbl != "foundry" for lbl, _ in log["clients"])
      and "Responses + agent_reference 'Folio'" in buf.getvalue())
sys.modules["azure.ai.projects"] = None                       # an image built without the library (requirements-host.txt names it since 13 Oct)
log = install_fakes(); fa, fv = fresh_modules()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    data, _, _ = asyncio.run(fv.propose(dict(NOTICE)))
check("v0.3 without azure-ai-projects (an image built without it): one line says so and the direct route answers",
      data["runtime"] == "direct" and "azure-ai-projects is not installed here" in buf.getvalue())
sys.modules.pop("azure.ai.projects", None); os.environ.pop("FOLIO_AGENT_NAME", None)

# ---------------------------------------------------------------- v0.4 (13 Oct 2026): the definition with azure-ai-projects 2.x's strict models
# The dev box's dry run (13 Oct 16:48) failed: "AzureFunctionDefinition.__init__() got an unexpected keyword argument 'name'".
# These fakes refuse unknown keywords as the real models do, with the fields Microsoft Learn lists for each class.
class _Strict:
    _fields = ()
    def __init__(self, **kw):
        for k in kw:
            if k not in self._fields:
                raise TypeError(f"{type(self).__name__}.__init__() got an unexpected keyword argument '{k}'")
        self.__dict__.update(kw)
class FunctionTool(_Strict): _fields = ("name", "description", "parameters", "strict", "output_schema", "defer_loading", "allowed_callers")
class AzureFunctionDefinition(_Strict): _fields = ("function", "input_binding", "output_binding")
class AzureFunctionTool(_Strict): _fields = ("azure_function",)
class PromptAgentDefinition(_Strict): _fields = ("model", "instructions", "tools", "temperature", "top_p", "reasoning", "text", "structured_inputs", "rai_config", "tool_choice", "skills", "harness")
class HostedAgentDefinition(_Strict): _fields = ("image",)
_m = types.ModuleType("azure.ai.projects.models")
for _c in (FunctionTool, AzureFunctionDefinition, AzureFunctionTool, PromptAgentDefinition, HostedAgentDefinition):
    setattr(_m, _c.__name__, _c)
_p = types.ModuleType("azure.ai.projects"); _p.models = _m
sys.modules["azure.ai"] = sys.modules.get("azure.ai") or types.ModuleType("azure.ai")
sys.modules["azure.ai.projects"] = _p; sys.modules["azure.ai.projects.models"] = _m
install_fakes(); fa, fv = fresh_modules()
try:
    _defn, _cls, _kind, _used = fa._agent_definition(fa.definition()); _err = None
except Exception as e:
    _defn, _cls, _kind, _used, _err = None, None, None, None, e
check("v0.4 the definition builds with the 2.x models (the dev box's 13 Oct failure)", _err is None and _cls == "PromptAgentDefinition")
check("v0.4 tools are FunctionTool - name, description, parameters at the top level, strict off (optional fields stay optional)",
      _err is None and _kind == "FunctionTool" and len(_defn.tools) == 4 and all(isinstance(x, FunctionTool) and x.strict is False for x in _defn.tools)
      and [x.name for x in _defn.tools] == [f.__name__ for f in fa.tools.TOOLS])
check("v0.4 the definition carries model, instructions and tools only - name and description go to the version",
      _err is None and _used == ["instructions", "model", "tools"] and _defn.model == fa.definition()["model"])
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    fa.register(dry_run=True)
check("v0.4 the dry run reports the definition class and touches nothing", "definition class PromptAgentDefinition" in buf.getvalue() and "could not be built" not in buf.getvalue())
for _k in ("azure.ai.projects", "azure.ai.projects.models"):
    sys.modules.pop(_k, None)

# ---------------------------------------------------------------- (night): the live host can take the agent route
# Static reads of the repo's own files - no pip, no az. The hosted route needs the library IN THE IMAGE and the names the code reads
# ON THE HOST; v1 of register-agents.ps1 set FOLIO_AGENT_ID while the code had moved to FOLIO_AGENT_NAME (12 Oct) - pinned here.
import re
REPO = os.path.dirname(os.path.dirname(AGENTS))
def _read(path):
    return open(path, encoding="utf-8-sig").read() if os.path.exists(path) else ""
_req = [l.strip() for l in _read(os.path.join(AGENTS, "requirements-host.txt")).splitlines()]
_pins = {l.split("==")[0].strip().lower(): l.split("==")[1].strip() for l in _req if l and not l.startswith(("#", "-")) and "==" in l}
check("host image: requirements-host.txt names azure-ai-projects, pinned with == (the hosted route's library travels with the image)",
      bool(re.fullmatch(r"\d+\.\d+\.\d+", _pins.get("azure-ai-projects", ""))))
check("host image: --pre stays on a line of its own and the Agent Framework stays pinned", "--pre" in _req and "agent-framework" in _pins)
if _pins.get("agent-framework") == "1.20.0" and _pins.get("azure-ai-projects"):
    _v = tuple(int(x) for x in _pins["azure-ai-projects"].split("."))
    check("host image: the pin sits inside the range Agent Framework 1.20.0 accepts (agent-framework-foundry 1.14.x: >=2.2.0,<2.8.0, PyPI) - 2.8.0 would stop the build",
          (2, 2, 0) <= _v < (2, 8, 0))
else:
    print("note: the Agent Framework pin moved - re-read agent-framework-foundry's azure-ai-projects range on PyPI before trusting the pin")
_df = _read(os.path.join(AGENTS, "Dockerfile"))
check("host image: the Dockerfile installs requirements-host.txt and copies folio_agent.py", "requirements-host.txt" in _df and "pip install" in _df and "folio_agent.py" in _df)
_fa_src = _read(os.path.join(AGENTS, "folio_agent.py"))
_ra = _read(os.path.join(REPO, "infra", "register-agents.ps1"))
if _ra:
    check("register-agents.ps1 sets the two names folio_agent.py reads (FOLIO_AGENT_NAME, FOUNDRY_PROJECT_ENDPOINT) and -Remove takes them off",
          'os.environ.get("FOLIO_AGENT_NAME"' in _fa_src and 'os.environ.get("FOUNDRY_PROJECT_ENDPOINT"' in _fa_src
          and "FOLIO_AGENT_NAME=" in _ra and "FOUNDRY_PROJECT_ENDPOINT=" in _ra and "--remove-env-vars" in _ra)
os.environ.pop("FOLIO_AGENT_ID", None); os.environ["FOLIO_AGENT_NAME"] = "Folio"
install_fakes(); fa, fv = fresh_modules()
check("FOLIO_AGENT_NAME=Folio alone (what register-agents.ps1 v2 leaves on the host): the route is on and a proposal's runtime reads foundry-agent:Folio",
      fa.hosted() is True and f"foundry-agent:{fa.AGENT_ID}" == "foundry-agent:Folio")
os.environ.pop("FOLIO_AGENT_NAME", None)

print(f"\n{'ALL OK' if not FAILS else str(FAILS) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
