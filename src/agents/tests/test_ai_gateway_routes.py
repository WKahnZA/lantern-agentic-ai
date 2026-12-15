"""Offline checks for: every model call through Foundry's AI Gateway in production, behind settings that are unset in the demo.
  A  off (the demo): every route exactly as before - {APIM_GATEWAY_URL}/models for the judge, the guide, Folio and Trace; the agents'
     definitions name the deployment; nothing is deleted
  B  APIM_MODELS_URL (the code switch the URL shape needs): the project's AI Gateway URL taken whole, with the project's key, for Loupe's
     judge (model_route v1.1), the guide (echo v0.1.28: answers and the cache's embeddings), Folio's and Trace's gateway routes
  C  FOUNDRY_MODEL_CONNECTION at registration: Folio's model '<connection>/<deployment>' (folio_agent v0.6)
  D  AGENT_DELETE_CONVERSATIONS: Folio's agent run deletes its responses and conversation when the proposal ends (folio_v0.propose),
     at once when the run fails; off, nothing is deleted
  E  the agent host v0.8.3; register-agents.ps1 v4 (-Assistant Folio|Trace|Maquette, -Register in the staff project; PowerShell 5.1 rules)
No network: every client is a fake. Run: python src\\agents\\tests\\test_ai_gateway_routes.py"""
import asyncio, contextlib, io, json, os, re, socket, sys, threading, types, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS); sys.path.insert(0, os.path.join(REPO, "data"))

ok = fail = 0


def check(name, cond, detail=""):
    global ok, fail
    ok += bool(cond); fail += (not cond)
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or not detail else f"  <- {detail}"))


_real_connect = socket.socket.connect


def _no_connect(self, addr, *a, **k):
    raise OSError("network blocked in this test")


socket.socket.connect = _no_connect
_real_socketpair = socket.socketpair


def _socketpair(*a, **k):   # asyncio's loopback pair on Windows is not the network
    socket.socket.connect = _real_connect
    try:
        return _real_socketpair(*a, **k)
    finally:
        socket.socket.connect = _no_connect


socket.socketpair = _socketpair
SETTINGS = ("APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY", "APIM_MODELS_URL", "FOUNDRY_MODEL_CONNECTION", "AGENT_DELETE_CONVERSATIONS", "TRACE_AGENT_NAME",
            "FOLIO_AGENT_ID", "FOLIO_AGENT_PHOTOGRAPH", "FOLIO_WITHHOLD", "FOLIO_REASONING_EFFORT", "FOLIO_MODEL_TOOLS", "ECHO_CACHE_EMBED_DIRECT",
            "FOUNDRY_PROJECT_ENDPOINT", "TRACE_REASONING_EFFORT")
for k in SETTINGS:
    os.environ.pop(k, None)

# ---------------------------------------------------------------- fakes: Azure identity, the Agent Framework, the project's client
BUILT = []
for name in ("azure", "azure.identity", "azure.search", "azure.search.documents", "azure.ai"):
    sys.modules.setdefault(name, types.ModuleType(name))
sys.modules["azure.identity"].DefaultAzureCredential = lambda **kw: "an-identity"
_af = types.ModuleType("agent_framework"); _afo = types.ModuleType("agent_framework.openai")


class _Agent:
    def __init__(self, client=None, name=None, instructions=None, tools=None):
        self.client, self.name = client, name


class _Client:
    def __init__(self, **kw):
        BUILT.append(kw)


_af.Agent = _Agent; _afo.OpenAIChatCompletionClient = _Client
sys.modules["agent_framework"] = _af; sys.modules["agent_framework.openai"] = _afo


class _Obj:
    def __init__(self, **kw): self.__dict__.update(kw)


class FakeOpenAI:
    """The project's OpenAI-compatible client: conversations and responses, each with delete; `hold` keeps the deletes waiting."""
    def __init__(self, replies, hold=None):
        self.replies, self.created, self.deleted, self.hold = list(replies), [], [], hold
        outer = self

        class Conv:
            def create(self): return _Obj(id="conv_1")
            def delete(self, cid): outer.deleted.append(("conversation", cid))

        class Resp:
            def create(self, **kw):
                outer.created.append(kw)
                r = outer.replies.pop(0)
                if isinstance(r, BaseException):
                    raise r
                return r
            def delete(self, rid):
                if outer.hold is not None:
                    outer.hold.wait(5)
                outer.deleted.append(("response", rid))
        self.conversations, self.responses = Conv(), Resp()


CLIENT = {"now": None}
_proj = types.ModuleType("azure.ai.projects")


class _AIProjectClient:
    def __init__(self, endpoint=None, credential=None): self.endpoint = endpoint
    def get_openai_client(self): return CLIENT["now"]


_proj.AIProjectClient = _AIProjectClient
sys.modules["azure.ai.projects"] = _proj
_ts = types.ModuleType("trace_sources"); _ts.SOURCES = {}; sys.modules["trace_sources"] = _ts
os.environ["AUTHORITIES_FILE"] = os.path.join(HERE, "no-such-authorities-file.json")
os.environ["FOLIO_AGENT_NAME"] = "Folio"                      # Folio's agent route (read at import), as on the agent host
for _m in ("folio_tools", "folio_v0", "folio_agent"):
    sys.modules.pop(_m, None)
import model_route as MR   # noqa: E402
import echo_v0 as E        # noqa: E402
import folio_v0 as fv      # noqa: E402
import folio_agent as fa   # noqa: E402
import trace_model as TM   # noqa: E402
fv.tools._load_authorities = lambda path=None: []
fv.tools.find_similar_objects = lambda q, top=5: {"query": q, "results": []}
fv.tools.search_national_catalogue = lambda *a, **k: {"title": a[0] if a else "", "consulted": [], "match": None}

URLS = []


class _UResp:
    def __init__(self, body): self.body = body
    def read(self): return self.body
    def __enter__(self): return self
    def __exit__(self, *a): return False


def _urlopen(req, timeout=None):
    URLS.append((req.full_url, {k.lower(): v for k, v in req.header_items()}))
    return _UResp(json.dumps({"data": [{"embedding": [0.1, 0.2]}]}).encode("utf-8"))


urllib.request.urlopen = _urlopen
POSTS = []
MR.post = lambda url, headers, body, timeout: (POSTS.append((url, dict(headers))) or
                                                {"choices": [{"message": {"content": '{"verdicts": []}'}, "finish_reason": "stop"}], "usage": {}})
GW, KEY = "https://apim.example.invalid", "k-staff"
AIGW = "https://apim.example.invalid/aif-museum-prod-x/projects/staff"     # a stand-in for the project's AI Gateway URL from the portal


def endpoints_built(fn):
    BUILT.clear()
    try:
        fn()
    except Exception as ex:                                     # a build that fails here is a failed check, never a crash
        BUILT.append({"error": f"{type(ex).__name__}: {ex}"})
    return [b.get("azure_endpoint", b.get("error")) for b in BUILT]


def keys_built():
    return [b.get("api_key") for b in BUILT]


# ---------------------------------------------------------------- A  off (the demo): exactly as before
os.environ["APIM_GATEWAY_URL"] = GW; os.environ["APIM_SUBSCRIPTION_KEY"] = KEY
MR.chat_json("s", "u", 100, 10)
E.default_embed("une question")
eps_off = {"folio": endpoints_built(lambda: fv.build_agent()), "trace": endpoints_built(lambda: TM.build_agent()), "guide": endpoints_built(lambda: E.build_client())}
check("A1 off: Loupe's judge calls {gateway}/models/openai/deployments/<name>/chat/completions with the staff key, as built it",
      POSTS[-1][0].startswith(GW + "/models/openai/deployments/gpt-5.4/chat/completions?api-version=") and POSTS[-1][1] == {"api-key": KEY})
check("A2 off: the guide's cache embedding goes to {gateway}/models/openai/deployments/text-embedding-3-large/embeddings with its key",
      URLS[-1][0].startswith(GW + "/models/openai/deployments/text-embedding-3-large/embeddings") and URLS[-1][1].get("api-key") == KEY)
check("A3 off: Folio's, Trace's and the guide's model clients are built on {gateway}/models with the key (no identity token on that hop)",
      eps_off == {"folio": [GW + "/models"], "trace": [GW + "/models"], "guide": [GW + "/models"]} and keys_built() == [KEY], str(eps_off))
check("A4 off: the agents' definitions name the deployment itself (no FOUNDRY_MODEL_CONNECTION)",
      fa.model_for("gpt-5.4") == "gpt-5.4" and fa.definition()["model"] == fv.DEPLOYMENT and fa.delete_conversations() is False)
check("A5 off: the versions - folio-agent v0.6 (v0.5 kept), model-route v1.1 (v1.0 kept), echo-v0.1.28 (v0.1.26 kept); Folio's prompt and code versions unchanged (its proposals are unchanged)",
      fa.AGENT_VERSION.startswith("folio-agent-v0.6-") and MR.VERSION.startswith("model-route-v1.1-") and (E.VERSION.startswith("echo-v0.1.28-") or (E.VERSION.startswith(("echo-v0.1.29-", "echo-v0.1.30-", "echo-v0.1.31-", "echo-v0.1.32-", "echo-v0.1.33-")) and '# v0.1.28 line kept: VERSION = "echo-v0.1.28-2026-10-21"' in open(E.__file__, encoding="utf-8").read()
                                                                                                                          and (E.VERSION.startswith("echo-v0.1.29-") or '# v0.1.29 line kept: VERSION = "echo-v0.1.29-2026-10-22"' in open(E.__file__, encoding="utf-8").read())
                                                                                                                          and (not E.VERSION.startswith(("echo-v0.1.31-", "echo-v0.1.32-", "echo-v0.1.33-")) or '# v0.1.30 line kept: VERSION = "echo-v0.1.30-2026-10-23"' in open(E.__file__, encoding="utf-8").read())
                                                                                                                          and (not E.VERSION.startswith(("echo-v0.1.32-", "echo-v0.1.33-")) or '# v0.1.31 line kept: VERSION = "echo-v0.1.31-2026-10-23"' in open(E.__file__, encoding="utf-8").read())
                                                                                                                          and (not E.VERSION.startswith("echo-v0.1.33-") or '# v0.1.32 line kept: VERSION = "echo-v0.1.32-2026-10-26"' in open(E.__file__, encoding="utf-8").read())))
      and '# v1.0 line kept: VERSION = "model-route-v1.0-2026-10-21"' in open(MR.__file__, encoding="utf-8").read()
      and fv.PROMPT_VERSION == "folio-v0.9.0-2026-10-20" and fv.CODE_VERSION == "folio-v0.9.0-2026-10-20")

# ---------------------------------------------------------------- B  APIM_MODELS_URL: the project's AI Gateway URL, taken whole
os.environ["APIM_MODELS_URL"] = AIGW + "/"
os.environ["APIM_SUBSCRIPTION_KEY"] = "k-project"
MR.chat_json("s", "u", 100, 10)
E.default_embed("une question")
eps_on = {"folio": endpoints_built(lambda: fv.build_agent()), "trace": endpoints_built(lambda: TM.build_agent()), "guide": endpoints_built(lambda: E.build_client())}
check("B1 Loupe's judge: the project's gateway URL taken whole + /openai/deployments/<name>/chat/completions, with the project's key - a direct call, not an agent",
      POSTS[-1][0].startswith(AIGW + "/openai/deployments/gpt-5.4/chat/completions?api-version=") and POSTS[-1][1] == {"api-key": "k-project"}
      and "not a hosted agent" in MR.__doc__)
check("B2 the guide's cache embedding through the project's gateway URL too, with the project's key",
      URLS[-1][0].startswith(AIGW + "/openai/deployments/text-embedding-3-large/embeddings") and URLS[-1][1].get("api-key") == "k-project")
check("B3 Folio's, Trace's and the guide's model clients on the project's gateway URL (its trailing slash dropped), with the project's key",
      eps_on == {"folio": [AIGW], "trace": [AIGW], "guide": [AIGW]} and keys_built() == ["k-project"], str(eps_on))
eps_direct = {"folio": endpoints_built(lambda: fv.build_agent(use_gateway=False)), "trace": endpoints_built(lambda: TM.build_agent(use_gateway=False))}
os.environ.pop("APIM_GATEWAY_URL")
eps_nogw = dict(eps_direct, guide=endpoints_built(lambda: E.build_client()))
check("B4 APIM_MODELS_URL changes only the gateway route: Folio's and Trace's direct fallback, and the guide with no gateway set (the dev box), go direct as before",
      all(v == [fv.AOAI_ENDPOINT] or v == [TM.AOAI_ENDPOINT] or v == [E.AOAI_ENDPOINT] for v in eps_nogw.values()), str(eps_nogw))
check("B5 the route lists are unchanged by it: the gateway then direct with a gateway; direct alone without",
      MR.routes() == ["direct"] and (os.environ.__setitem__("APIM_GATEWAY_URL", GW) or MR.routes()) == ["gateway", "direct"])
os.environ.pop("APIM_MODELS_URL"); os.environ["APIM_SUBSCRIPTION_KEY"] = KEY

# ---------------------------------------------------------------- C  FOUNDRY_MODEL_CONNECTION at registration
os.environ["FOUNDRY_MODEL_CONNECTION"] = "models-gateway"
d_gw = fa.definition()
os.environ.pop("FOUNDRY_MODEL_CONNECTION")
check("C1 Folio registered with FOUNDRY_MODEL_CONNECTION (production: the staff project's models-gateway): the model '<connection>/<deployment>', so Agent Service calls it through API Management; the instructions, tools and versions unchanged",
      d_gw["model"] == f"models-gateway/{fv.DEPLOYMENT}" and d_gw["instructions"] == fv.INSTRUCTIONS and len(d_gw["tools"]) == len(fa.definition()["tools"])
      and d_gw["metadata"]["agent_version"] == fa.AGENT_VERSION)

# ---------------------------------------------------------------- D  AGENT_DELETE_CONVERSATIONS: Folio's run state, deleted when the proposal ends
NOTICE = fv.notice_from({"inventory": "MNAR 2026.57.1", "title": "Nature morte au compotier", "author": "CHARDIN Jean Siméon", "date": "1750",
                         "technique": "peinture à l'huile, toile", "has_image": False}, "MNAR-2026.57.1")
S = lambda value, src: {"value": value, "confidence": 0.9, "rationale": "Source.", "rationale_en": "Source.", "source_fields": src}
ANSWER = json.dumps({"proposal": {"title_display": S("Nature morte au compotier", ["title"])}, "data_quality_flags": [],
                     "image_seen": {"fr": "", "en": ""}}, ensure_ascii=False)


def run_live(client):
    CLIENT["now"] = client
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        data, raw, prompt = asyncio.run(fv.propose(dict(NOTICE), None, None))
    return data, buf.getvalue()


os.environ.pop("APIM_GATEWAY_URL", None)
c_off = FakeOpenAI([_Obj(id="resp_1", output=[_Obj(type="message")], output_text=ANSWER)])
d_off, log_off = run_live(c_off)
check("D1 off (the demo): Folio's proposal through its agent, and the conversation is kept, as before (the portal's evidence for A20)",
      fv.RUNTIME.get("name") == "foundry-agent:Folio" and c_off.deleted == [] and d_off["proposal"]["title_display"]["value"] == "Nature morte au compotier")
os.environ["AGENT_DELETE_CONVERSATIONS"] = "1"
_hold = threading.Event()
c_on = FakeOpenAI([_Obj(id="resp_1", output=[_Obj(type="message")], output_text="not json"),
                   _Obj(id="resp_2", output=[_Obj(type="message")], output_text=ANSWER)], hold=_hold)
d_on, log_on = run_live(c_on)
_before = list(c_on.deleted)
_hold.set()
_closers = [t for t in threading.enumerate() if t.name == "folio-agent-delete"]
for _t in _closers:
    _t.join(5)
check("D2 on (production): the proposal is written before the deletes end (a background thread, not a daemon); then its run's responses - the JSON retry's too - and its conversation are deleted",
      _before == [] and len(_closers) == 1 and not _closers[0].daemon
      and c_on.deleted == [("response", "resp_1"), ("response", "resp_2"), ("conversation", "conv_1")] and len(c_on.created) == 2
      and d_on["proposal"]["title_display"]["value"] == "Nature morte au compotier")
c_fail = FakeOpenAI([_Obj(id="resp_9", output=[_Obj(type="function_call", name="lookup_authority", arguments="{}", call_id="c1")]), TimeoutError("read timed out")])
fa_run = fa.HostedRun("x", [], client_factory=lambda: c_fail)
try:
    fa_run._run_sync("hello"); raised = False
except TimeoutError:
    raised = True
if fa_run.closer is not None:
    fa_run.closer.join(5)
again = fa_run.close()
check("D3 on: an agent run that fails part-way deletes what it stored at once (the proposal then goes on by the next route); close() is idempotent",
      raised and c_fail.deleted == [("response", "resp_9"), ("conversation", "conv_1")] and again is None)
os.environ.pop("AGENT_DELETE_CONVERSATIONS")
_fvsrc = open(fv.__file__, encoding="utf-8").read()
check("D4 the proposal closes its agent run in a finally - whatever the JSON retry does - in the background (close_later)",
      "    finally:\n        if isinstance(agent, folio_agent.HostedRun):" in _fvsrc and "agent.close_later()" in _fvsrc and "await asyncio.to_thread(agent.close)" not in _fvsrc)

# ---------------------------------------------------------------- E  the agent host v0.8.3 and register-agents.ps1 v4
import importlib.util   # noqa: E402
_hsrc = open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()
_hv = re.search(r'^HOST_VERSION = "([^"]+)"', _hsrc, re.M).group(1)
check('(note)',
      (_hv.startswith("host-v0.8.3-2026-10-21") or (_hv.startswith("host-v0.8.4-2026-10-22") and '# v0.8.3 line kept: HOST_VERSION = "host-v0.8.3-2026-10-21"' in _hsrc)
       or (_hv.startswith("host-v0.") and '# v0.8.4 line kept: HOST_VERSION = "host-v0.8.4-2026-10-22"' in _hsrc and '# v0.8.3 line kept: HOST_VERSION = "host-v0.8.3-2026-10-21"' in _hsrc))
      and all(f'# {v} line kept: HOST_VERSION = "host-{v}-' in _hsrc for v in ("v0.8.2", "v0.8.1", "v0.8.0", "v0.7.6")))
ra = open(os.path.join(REPO, "infra", "register-agents.ps1"), encoding="utf-8").read()


def ps_code(src):
    out = []
    for ln in src.replace("\r\n", "\n").split("\n"):
        s = re.sub(r"'[^']*'", "''", ln)
        i = s.find("#")
        out.append(s[:i] if i >= 0 else s)
    return "\n".join(out)


def case_clashes(src):
    names = {}
    for m in re.finditer(r"\$(?:script:|global:|env:)?([A-Za-z_]\w*)", ps_code(src)):
        names.setdefault(m.group(1).lower(), set()).add(m.group(1))
    return sorted("/".join(sorted(v)) for v in names.values() if len(v) > 1)


ra_code = ps_code(ra.split("#>", 1)[1])
check("E2 register-agents.ps1 v4: -Assistant Folio|Trace|Maquette, Folio by default; v2's Folio steps unchanged (FOLIO_AGENT_NAME=, FOUNDRY_PROJECT_ENDPOINT=, --remove-env-vars)",
      '[ValidateSet("Folio", "Trace", "Maquette")][string]$Assistant = "Folio"' in ra and '$vars = @("FOLIO_AGENT_NAME=$agent", "FOUNDRY_PROJECT_ENDPOINT=$project")' in ra
      and "--remove-env-vars" in ra and "register-agents.ps1 - v4 (21 October 2026, unit 57)" in ra)
check("E3 -Assistant Trace sets TRACE_AGENT_NAME on the host; -Assistant Maquette sets MAQUETTE_AGENT_NAME on the Workbench; -Remove takes the name off only",
      '$nameVar   = "TRACE_AGENT_NAME"' in ra and '$nameVar   = "MAQUETTE_AGENT_NAME"' in ra and '$app       = "ca-workbench-museum-demo-frc"' in ra
      and '--set-env-vars "$nameVar=$agent" "FOUNDRY_PROJECT_ENDPOINT=$project"' in ra and "--remove-env-vars $nameVar --output none" in ra)
check("E4 -Register: python <the assistant's module> --register in the project -ProjectEndpoint names (production: the staff project), with FOUNDRY_MODEL_CONNECTION from -ModelConnection; both settings put back after",
      "if ($Register) {" in ra and "$env:FOUNDRY_PROJECT_ENDPOINT = $project" in ra and "$env:FOUNDRY_MODEL_CONNECTION = $ModelConnection" in ra
      and "python $script --register" in ra and "$env:FOUNDRY_PROJECT_ENDPOINT = $oldProject" in ra and "$env:FOUNDRY_MODEL_CONNECTION = $oldConnection" in ra
      and all(os.path.exists(os.path.join(REPO, p)) for p in ("src/agents/folio_agent.py", "src/agents/trace_agent.py", "src/workbench/app/maquette_agent.py"))
      and '"src\\agents\\trace_agent.py"' in ra and '"src\\workbench\\app\\maquette_agent.py"' in ra)
check("E5 Windows PowerShell 5.1 rules: ASCII only, no names that differ only by case, no parameter named -Agent ($agent exists), no automatic variable assigned, braces balanced",
      all(ord(c) < 128 for c in ra) and case_clashes(ra) == [] and not re.search(r"(?i)\[string\]\$Agent\b", ra)
      and not re.search(r"(?<![\w.])\$(matches|args|input|host|error)\s*=", ra_code, re.I) and ra_code.count("{") == ra_code.count("}")
      and ra_code.count("(") == ra_code.count(")"))

print(f"{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)
