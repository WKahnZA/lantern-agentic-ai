"""folio_agent.py - Folio's definition in Azure AI Foundry Agent Service (v0.1, 8 October 2026; ADR-005 amendment, option B).

What this is. The cataloguing assistant has one standing text (folio_v0.INSTRUCTIONS) and four tools (folio_tools.TOOLS).
Until tonight that definition lived only in the host's code: every proposal built an Agent Framework agent inside the
process and called the model deployment directly (or through the gateway). This module registers THE SAME definition as
an agent in the Foundry project (`proj-museum-demo`) - so the portal shows it: instructions, tools, model, every run with
its tool calls and traces - and the host calls it by id. Nothing else moves: the loop around the model, the four rule-based
assistants, the ledger and the permission boundary (the assistant identity cannot write Published) stay in the host
(ADR-002, ADR-005, ADR-007). The guide (Echo) stays a direct call: a visitor is waiting on it.

Three settings, all absent until Friday's steps - nothing changes until then:
  FOUNDRY_PROJECT_ENDPOINT   the project (default: the sample project)
  FOLIO_AGENT_ID             the registered agent's id - when set, folio_v0.propose() tries the hosted agent FIRST and falls
                             back to today's direct call if the hosted path is unavailable or fails (never a dead demo);
                             the proposal event says which runtime produced it (`runtime`)
  AZURE_CLIENT_ID            already on the host (id-agents) - needs "Azure AI User" on the Foundry resource (role script v8)

Dev box (Friday, one time; registration needs: python -m pip install azure-ai-projects):
  python src\\agents\\folio_agent.py --dry-run     prints the definition that would be registered - no network
  python src\\agents\\folio_agent.py --probe       says which Foundry agent classes THIS build of the framework exposes - no network
  python src\\agents\\folio_agent.py --register    creates (or updates) the agent "Folio"; writes data/curated/folio-agent.json
  python src\\agents\\folio_agent.py --status      shows the registered agent (name, model, versions)
  python src\\agents\\folio_agent.py --remove      deletes it and the json
  then  .\\infra\\register-agents.ps1               puts FOLIO_AGENT_ID (and the project endpoint) on the host; -Status / -Remove

v0.3 (12 Oct 2026 night) - THE RUN PATH, as Microsoft Learn documents it for azure-ai-projects 2.x ("Use function calling with
Microsoft Foundry agents", checked 12 Oct; the library's changelog: the agent reference travels as extra_body "agent_reference"
since 2.0.0): project.get_openai_client() -> conversations.create() -> responses.create(input, conversation,
extra_body={"agent_reference": {"name": "Folio", "type": "agent_reference"}}) -> each function_call is run HERE with the code's own
tools and returned as function_call_output on the same conversation -> output_text. One more setting turns it on:
  FOLIO_AGENT_NAME           the registered agent's NAME (2.x agents are named and versioned) - when set, the hosted route uses
                             this path; folio_v0 needs no change (the run object answers .run(message) -> .text like the
                             framework's agent). A picture message is refused here (text only), so folio_v0 retries the same
                             route with text, as it already does for a framework build that refuses pictures.
The host image does not carry azure-ai-projects yet (a package added to the host is a probe build first - its openai pin
moved to 3.x in 2.5.0); without it the hosted route says so in one line and the direct route answers. The dev box has it:
  $env:FOLIO_AGENT_NAME = "Folio"   then   python src\agents\folio_v0.py --ref <ref> --dry-run   (the proposal says
  runtime foundry-agent:Folio, and the portal shows the run with its tool calls).

nothing changes while these are unset, as in.
the demo): the agent per project - its registration and runs use FOUNDRY_PROJECT_ENDPOINT, in production the STAFF project
(main.bicep sets it), and two settings join:
  FOUNDRY_MODEL_CONNECTION   at registration (infra\\register-agents.ps1 -Register): the staff project's ApiManagement connection
                             (production: models-gateway) - the agent's model is then '<connection>/<deployment>', and Agent Service
                             routes its model calls through API Management. Unset: the deployment's own name, as registered on 13 Oct.
  AGENT_DELETE_CONVERSATIONS on (production only): when a proposal's run ends - written, or abandoned for the next route - its stored
                             responses and its conversation are deleted, in a background thread the proposal never waits for, so the
                             agent state in the museum's Cosmos DB lasts only while a run lasts (the GDPR data map). Off (the demo): the
                             conversation is kept, as the evidence for appendix A20.

Versioning rule (defence register 35): the instructions and the tool list are versioned with the code (PROMPT_VERSION,
TOOLS_VERSION, both in the agent's metadata); a change is a new version registered on purpose - `--register` updates the
agent in place and records the version it carries; every proposal event carries the version that produced it.
"""
import argparse, base64, datetime, inspect, json, os, sys, threading

HERE = os.path.dirname(os.path.abspath(__file__))                       # <repo>\src\agents
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))                        # <repo>
sys.path.insert(0, HERE)
import folio_tools as tools

AGENT_VERSION = "folio-agent-v0.6-2026-10-21"   # v0.6 (unit 57): the model through the staff project's gateway connection at registration (FOUNDRY_MODEL_CONNECTION); each run's responses and conversation deleted when the run ends (AGENT_DELETE_CONVERSATIONS) - both unset in the demo
# v0.5 line kept: AGENT_VERSION = "folio-agent-v0.5-2026-10-16"   # v0.5 (unit 18): the hosted run can send the photograph with the first message (an input_image part, behind FOLIO_AGENT_PHOTOGRAPH), so a live proposal reads the inscriptions; a refusal falls back to text only on the same conversation
# v0.4 line kept: AGENT_VERSION = "folio-agent-v0.4-2026-10-13"   # v0.4: the definition built with azure-ai-projects 2.x's own shapes - FunctionTool(name, description, parameters, strict) and PromptAgentDefinition(model, instructions, tools); v0.3 took AzureFunctionDefinition for the tools (dev box dry run, 13 Oct 16:48: "unexpected keyword argument 'name'") · v0.3: the run path (Responses + agent reference, tools run here) behind FOLIO_AGENT_NAME ·  v0.2: registration against azure.ai.projects 2.x as the dev box really has it (name + versions: agents.create_version / get / list_versions / delete), read from the probe of 12 Oct, never from memory
AGENT_NAME = "Folio"
PROJECT_ENDPOINT = os.environ.get("FOUNDRY_PROJECT_ENDPOINT",
                                  "https://aif-museum-demo.services.ai.azure.com/api/projects/proj-museum-demo").rstrip("/")
AGENT_REF_NAME = os.environ.get("FOLIO_AGENT_NAME", "").strip()           # v0.3: the 2.x way - by name
AGENT_ID = os.environ.get("FOLIO_AGENT_ID", "").strip() or AGENT_REF_NAME   # what the proposal's runtime names (foundry-agent:<it>)
def photograph_on() -> bool:
    """v0.5 (unit 18): FOLIO_AGENT_PHOTOGRAPH - send the object's photograph to the Foundry agent with the first message (an input_image
    part on the Responses call). Off by default: then the hosted run takes text only, as before, and the inscriptions stay a gap."""
    return os.environ.get("FOLIO_AGENT_PHOTOGRAPH", "").strip().lower() in ("1", "true", "yes", "on")


MAX_TOOL_ROUNDS = 6                                                         # a run asks for tools at most this many times
RECORD_FILE = os.path.join(REPO_ROOT, "data", "curated", "folio-agent.json")
LAST_PATH = ""            # which spelling of the framework built the hosted agent last (the log says it once)


class HostedAgentUnavailable(RuntimeError):
    """The hosted path could not be built in this process - the caller uses the direct call and says so once."""


def hosted() -> bool:
    return bool(AGENT_ID)


def model_for(deployment: str) -> str:
    """v0.6 (unit 57): an agent's registered model - '<connection>/<deployment>' with FOUNDRY_MODEL_CONNECTION (production: the staff
    project's models-gateway connection, so its model calls go through API Management), else the deployment's own name."""
    conn = os.environ.get("FOUNDRY_MODEL_CONNECTION", "").strip().strip("/")
    return f"{conn}/{deployment}" if conn else deployment


def delete_conversations() -> bool:
    """v0.6 (unit 57): AGENT_DELETE_CONVERSATIONS - on in production only."""
    return os.environ.get("AGENT_DELETE_CONVERSATIONS", "").strip().lower() in ("1", "true", "yes", "on")


def delete_state(client, conversation_id, response_ids, who: str = "Folio") -> dict:
    """v0.6 (unit 57): a run's stored responses, then its conversation, deleted - each failure one log line, never a failed proposal.
    [to confirm] On the first run (STEPS): that the project's client takes responses.delete and conversations.delete."""
    out = {"responses": 0, "conversation": False, "errors": []}
    for rid in [r for r in response_ids if r]:
        try:
            client.responses.delete(rid); out["responses"] += 1
        except Exception as ex:                                   # the proposal stands; the line says what was left
            out["errors"].append(f"response: {type(ex).__name__}")
    if conversation_id:
        try:
            client.conversations.delete(conversation_id); out["conversation"] = True
        except Exception as ex:
            out["errors"].append(f"conversation: {type(ex).__name__}")
    if out["errors"]:
        print(f"  {who}: the agent run's state was not all deleted ({'; '.join(out['errors'])})", flush=True)
    return out


# ---------------------------------------------------------------- the definition (one source of truth)
_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean",
               "str": "string", "int": "integer", "float": "number", "bool": "boolean"}   # a module with `from __future__ import annotations` gives the names as strings


def tool_definitions(fns=None) -> list[dict]:
    """OpenAI-style function definitions from the Python signatures: the name, the first line of the docstring, one property
    per parameter of a simple type (str / int / float / bool). A parameter of any other type (the pre-loaded authority list)
    is internal and never offered to the model."""
    out = []
    for fn in (fns if fns is not None else tools.TOOLS):
        sig = inspect.signature(fn)
        props, required = {}, []
        for pname, p in sig.parameters.items():
            ann = p.annotation
            jt = _JSON_TYPES.get(ann if isinstance(ann, (type, str)) else None)
            if jt is None:
                continue
            props[pname] = {"type": jt, "description": pname.replace("_", " ")}
            if p.default is inspect.Parameter.empty:
                required.append(pname)
        doc = (inspect.getdoc(fn) or "").strip().split("\n")[0][:300] or fn.__name__
        out.append({"type": "function", "function": {"name": fn.__name__, "description": doc,
                    "parameters": {"type": "object", "properties": props, "required": required}}})
    return out


def definition() -> dict:
    """What gets registered: the standing instructions verbatim, the four tools, the model, the versions as metadata."""
    import folio_v0 as folio                                              # lazily: folio_v0 imports this module at load
    return {
        "name": AGENT_NAME,
        "model": model_for(folio.DEPLOYMENT),                              # v0.6 (unit 57): '<connection>/<deployment>' in production
        "description": ("MNAR cataloguing assistant (level 2): proposes an improved record from the museum's own sources - "
                        "every field cited or declared a gap; a curator decides. Writes a proposal event, never a publication."),
        "instructions": folio.INSTRUCTIONS,
        "tools": tool_definitions(),
        "metadata": {"prompt_version": folio.PROMPT_VERSION, "tools_version": tools.TOOLS_VERSION, "agent_version": AGENT_VERSION,
                     "owner": "MNAR agent host (id-agents)", "writes": "MetadataProposed only - a person validates and publishes"},
    }


# ---------------------------------------------------------------- the hosted agent, per run
def _first(attempts: list, label_fns) -> tuple:
    """Try the spellings in order; the first that builds wins. Every failure is kept in plain words for the log."""
    for label, fn in label_fns:
        try:
            return label, fn()
        except Exception as ex:                                           # TypeError (an unknown keyword), ImportError, anything
            attempts.append(f"{label}: {type(ex).__name__}: {str(ex)[:110]}")
    return "", None


def _async_credential():
    try:
        from azure.identity.aio import DefaultAzureCredential as AsyncCredential
        return AsyncCredential(process_timeout=90)
    except ImportError:
        return None


def build_hosted(run_instructions: str, agent_tools: list | None):
    """An Agent Framework agent bound to the REGISTERED definition (by id).

    The standing text and the tool definitions are the agent's own, in the project. What travels per run is this notice's
    data (inside run_instructions) and the tool implementations - the framework executes a tool call locally and returns the
    result to the run, exactly as on the direct path. The full instructions go per run as well: whether this service build
    appends or replaces per-run instructions, the rules are present either way (the cost is some repeated tokens).

    The framework's class names have moved between previews (September 2026: one OpenAI family; the Foundry agent client
    kept its own name) - several spellings are tried, the first that builds wins and LAST_PATH says which. Raises
    HostedAgentUnavailable when none does: the caller falls back to the direct call."""
    global LAST_PATH
    if AGENT_REF_NAME:                                           # v0.3: the documented 2.x path
        try:
            import azure.ai.projects  # noqa: F401
        except ImportError as ex:
            raise HostedAgentUnavailable(f"azure-ai-projects is not installed here ({ex}) - the hosted route needs it")
        LAST_PATH = f"Responses + agent_reference '{AGENT_REF_NAME}' on {PROJECT_ENDPOINT}"
        return HostedRun(run_instructions, agent_tools)
    if not AGENT_ID:
        raise HostedAgentUnavailable("FOLIO_AGENT_ID is not set")
    attempts: list[str] = []
    try:
        from agent_framework import azure as af_azure
    except ImportError as ex:
        raise HostedAgentUnavailable(f"agent_framework.azure is not importable ({ex})")
    cred = _async_credential()
    client, used = None, ""
    for cls_name in ("AzureAIAgentClient", "AzureAIClient", "FoundryAgentClient"):
        cls = getattr(af_azure, cls_name, None)
        if cls is None:
            attempts.append(f"{cls_name}: not in this build"); continue
        spellings = [
            (f"{cls_name}(project_endpoint, agent_id, async_credential)",
             lambda c=cls: c(project_endpoint=PROJECT_ENDPOINT, agent_id=AGENT_ID, async_credential=cred)),
            (f"{cls_name}(project_endpoint, agent_id, credential)",
             lambda c=cls: c(project_endpoint=PROJECT_ENDPOINT, agent_id=AGENT_ID, credential=cred)),
            (f"{cls_name}(endpoint, agent_id, credential)",
             lambda c=cls: c(endpoint=PROJECT_ENDPOINT, agent_id=AGENT_ID, credential=cred)),
        ]
        used, client = _first(attempts, spellings)
        if client is not None:
            break
    if client is None:
        raise HostedAgentUnavailable("no Foundry agent client could be built - " + " | ".join(attempts))
    agent_spellings = []
    try:
        from agent_framework import Agent
        if agent_tools:
            agent_spellings.append(("Agent(client, instructions, tools)",
                                    lambda: Agent(client=client, name=AGENT_NAME, instructions=run_instructions, tools=agent_tools)))
        agent_spellings.append(("Agent(client, instructions)",
                                lambda: Agent(client=client, name=AGENT_NAME, instructions=run_instructions)))
    except ImportError:
        pass
    if hasattr(client, "create_agent"):
        if agent_tools:
            agent_spellings.append(("client.create_agent(instructions, tools)",
                                    lambda: client.create_agent(name=AGENT_NAME, instructions=run_instructions, tools=agent_tools)))
        agent_spellings.append(("client.create_agent(instructions)",
                                lambda: client.create_agent(name=AGENT_NAME, instructions=run_instructions)))
    label, agent = _first(attempts, agent_spellings)
    if agent is None:
        raise HostedAgentUnavailable("the client built but no agent object did - " + " | ".join(attempts))
    LAST_PATH = f"{used} -> {label}"
    return agent


class HostedRun:
    """v0.3: one proposal's run of the registered agent, through the project's OpenAI-compatible client (Microsoft Learn's
    documented path). Answers like the framework's agent: `await run(message)` -> an object with `.text`.
    - the standing instructions and the tool DEFINITIONS are the registered agent's; this notice's data goes in the FIRST
      message of the conversation (the section of run_instructions from "=== DONNÉES DE CETTE NOTICE");
    - every function_call is executed HERE with the code's own tools (the recorded wrappers folio_v0 passes, so the Workbench
      still lists the model's lookups) and returned as function_call_output on the same conversation;
    - a later run (folio_v0's "not valid JSON" retry) continues the same conversation, without repeating the data;
    - the conversation is kept (the portal shows it with its tool calls - the evidence for appendix A20);
    - the network calls run in a worker thread, so the host's loop is never blocked.
    v0.6 (unit 57): with AGENT_DELETE_CONVERSATIONS on (production), close() deletes the run's responses and conversation, and
    close_later() does it in a background thread - when the proposal is written, or at once when the run fails (the proposal goes on
    by the next route without waiting)."""

    def __init__(self, run_instructions: str, agent_tools: list | None, client_factory=None):
        i = (run_instructions or "").find("=== DONNÉES DE CETTE NOTICE")
        self.data = run_instructions[i:].strip() if i >= 0 else ""
        self.tools = {getattr(f, "__name__", str(f)): f for f in (agent_tools or [])}
        self.client_factory = client_factory or _openai_client
        self.ref = {"agent_reference": {"name": AGENT_REF_NAME or AGENT_NAME, "type": "agent_reference"}}
        self.client = None
        self.conversation = None
        self.rounds = 0
        self.picture = None              # v0.5 (unit 18): the photograph's bytes - folio_v0 sets it when FOLIO_AGENT_PHOTOGRAPH is on
        self.picture_refused = False     # the service refused the picture: the run went on text only (folio_v0 then drops the photograph's rights)
        self.data_sent = False           # this notice's data went with a first message that the service took
        self.response_ids = []           # v0.6 (unit 57): what close() deletes
        self.deleted = None
        self.closer = None               # v0.6 (unit 57): the background thread that deletes (close_later)

    async def run(self, message):
        if not isinstance(message, str):
            raise TypeError("the hosted run takes text only - the picture goes with the text-only retry")
        import asyncio
        from types import SimpleNamespace
        text = await asyncio.to_thread(self._run_sync, message)
        return SimpleNamespace(text=text)

    def _run_sync(self, message: str) -> str:
        try:
            return self._run_once(message)
        except BaseException:
            self.close_later()  # v0.6: a failed run leaves no state behind (when the switch is on)
            raise

    def close(self) -> dict | None:
        """v0.6 (unit 57): the run is over. With AGENT_DELETE_CONVERSATIONS on, its responses and its conversation are deleted, once;
        off (the demo), nothing happens - the conversation is kept, as before."""
        if self.deleted is not None or not delete_conversations() or self.client is None or self.conversation is None:
            return None
        self.deleted = delete_state(self.client, getattr(self.conversation, "id", None), self.response_ids)
        return self.deleted

    def close_later(self):
        """v0.6 (unit 57): close() in a background thread, once - the proposal (or the next route) never waits for the deletes. Not a
        daemon: a shutdown lets a delete in flight finish. Off (the demo): nothing starts."""
        if self.closer is not None or self.deleted is not None or not delete_conversations() or self.client is None or self.conversation is None:
            return self.closer
        self.closer = threading.Thread(target=self.close, name="folio-agent-delete", daemon=False)
        self.closer.start()
        return self.closer

    def _run_once(self, message: str) -> str:
        if self.client is None:
            self.client = self.client_factory()
        if self.conversation is None:
            self.conversation = self.client.conversations.create()
        first = ((self.data + "\n\n" + message) if self.data else message) if not self.data_sent else message
        if self.picture is not None and not self.data_sent:
            # v0.5 (unit 18): the photograph with the first message - the Responses API's input_image part (a base64 data URL),
            # detail high: the inscriptions are small writing (a signature, a label on the back)
            b64 = base64.b64encode(self.picture).decode("ascii")
            with_picture = [{"role": "user", "content": [{"type": "input_text", "text": first},
                                                         {"type": "input_image", "image_url": f"data:image/jpeg;base64,{b64}", "detail": "high"}]}]
            try:
                r = self.client.responses.create(input=with_picture, conversation=self.conversation.id, extra_body=self.ref)
            except Exception as ex:                              # the service or the model refused the picture: text only, same conversation
                print(f"  Folio: the Foundry agent did not accept the picture message ({type(ex).__name__}: {str(ex)[:120]}) - text only", flush=True)
                self.picture, self.picture_refused = None, True
                r = self.client.responses.create(input=first, conversation=self.conversation.id, extra_body=self.ref)
        else:
            r = self.client.responses.create(input=first, conversation=self.conversation.id, extra_body=self.ref)
        self.response_ids.append(getattr(r, "id", None))
        self.data_sent = True
        for _ in range(MAX_TOOL_ROUNDS):
            calls = [it for it in (getattr(r, "output", None) or []) if getattr(it, "type", "") == "function_call"]
            if not calls:
                break
            self.rounds += 1
            outs = []
            for it in calls:
                fn = self.tools.get(getattr(it, "name", ""))
                try:
                    args = json.loads(getattr(it, "arguments", "") or "{}")
                    result = fn(**args) if fn else {"error": f"unknown tool {getattr(it, 'name', '?')}"}
                except Exception as ex:                          # a tool's failure is the model's to read, not a dead run
                    result = {"error": f"{type(ex).__name__}: {str(ex)[:200]}"}
                outs.append({"type": "function_call_output", "call_id": getattr(it, "call_id", ""),
                             "output": json.dumps(result, ensure_ascii=False, default=str)[:20000]})
            r = self.client.responses.create(input=outs, conversation=self.conversation.id, extra_body=self.ref)
            self.response_ids.append(getattr(r, "id", None))
        return getattr(r, "output_text", "") or ""


def _openai_client():
    """The project's OpenAI-compatible client (get_openai_client: base URL {project}/openai/v1, Entra token for ai.azure.com)."""
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential
    return AIProjectClient(endpoint=PROJECT_ENDPOINT, credential=DefaultAzureCredential(process_timeout=90)).get_openai_client()


# ---------------------------------------------------------------- registration (dev box, one time)
def _models():
    from azure.ai.projects import models as M
    return M


def _pick_class(M, suffix: str, prefer: tuple[str, ...]):
    """The class to use, read from the library that is installed: the preferred names first, else the first class with the suffix."""
    names = [n for n in dir(M) if n.endswith(suffix) and not n.startswith("_")]
    for want in prefer:
        if want in names:
            return getattr(M, want), want, names
    for n in names:
        if n != suffix:                         # not the abstract base itself
            return getattr(M, n), n, names
    return None, None, names


def _kwargs_for(cls, candidates: dict) -> dict:
    """Only the keyword arguments this class really accepts (its signature decides, not our memory)."""
    try:
        params = inspect.signature(cls).parameters
    except (TypeError, ValueError):
        return candidates
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return candidates
    return {k: v for k, v in candidates.items() if k in params}


def _sdk_tools(defs: list[dict]) -> tuple[list, str]:
    """The four tools in the installed library's function-tool shape. v0.4 (13 Oct 2026): azure-ai-projects 2.x's FunctionTool
    takes name, description, parameters and strict at the top level - no inner definition (Microsoft Learn,
    azure.ai.projects.models.FunctionTool). v0.3 looked for a '*FunctionDefinition' class and, finding no plain
    FunctionDefinition, took the first with that suffix - AzureFunctionDefinition, the Azure Functions tool - which refused
    'name' (the dev box's dry run, 13 Oct 16:48). strict=False: the parameters keep optional properties, which strict
    mode does not allow. The older FunctionToolDefinition(function=FunctionDefinition(...)) shape is used only when both
    classes exist under exactly those names; otherwise the plain OpenAI dicts."""
    M = _models()
    if getattr(M, "FunctionTool", None) is not None:
        cls = M.FunctionTool
        return [cls(name=d["function"]["name"], description=d["function"]["description"],
                    parameters=d["function"]["parameters"], strict=False) for d in defs], "FunctionTool"
    if getattr(M, "FunctionToolDefinition", None) is not None and getattr(M, "FunctionDefinition", None) is not None:
        out = []
        for d in defs:
            f = d["function"]
            inner = M.FunctionDefinition(name=f["name"], description=f["description"], parameters=f["parameters"])
            out.append(M.FunctionToolDefinition(function=inner))
        return out, "FunctionToolDefinition"
    return defs, "plain dicts"


def _project_client():
    from azure.identity import DefaultAzureCredential
    from azure.ai.projects import AIProjectClient
    return AIProjectClient(endpoint=PROJECT_ENDPOINT, credential=DefaultAzureCredential(process_timeout=90))


def _agent_definition(d: dict):
    """The 2.x definition object: a prompt agent - model, instructions, tools. v0.4 (13 Oct 2026): PromptAgentDefinition takes
    exactly those (its other fields are optional settings); the name and the description belong to the agent VERSION
    (create_version), not to the definition - v0.3 passed them here, which the strict models refuse."""
    M = _models()
    tools_obj, tools_kind = _sdk_tools(d["tools"])
    if getattr(M, "PromptAgentDefinition", None) is not None:
        kwargs = {"model": d["model"], "instructions": d["instructions"], "tools": tools_obj}
        return M.PromptAgentDefinition(**kwargs), "PromptAgentDefinition", tools_kind, sorted(kwargs)
    cls, name, names = _pick_class(M, "AgentDefinition", ())
    if cls is None:
        raise HostedAgentUnavailable(f"no *AgentDefinition class in azure.ai.projects.models (saw: {names})")
    kwargs = _kwargs_for(cls, {"model": d["model"], "instructions": d["instructions"], "tools": tools_obj})
    return cls(**kwargs), name, tools_kind, sorted(kwargs)


def register(dry_run: bool = False) -> dict:
    d = definition()
    if dry_run:
        shown = {**d, "instructions": d["instructions"][:600].rstrip() + " …"}
        print(json.dumps(shown, ensure_ascii=False, indent=1))
        try:
            _, cls_name, tools_kind, used = _agent_definition(d)
            print(f"\n(dry run - nothing registered) definition class {cls_name} with {used}; tools as {tools_kind}; "
                  f"instructions {len(d['instructions'])} characters · {len(d['tools'])} tools · model {d['model']} · project {PROJECT_ENDPOINT}")
        except Exception as e:
            print(f"\n(dry run - nothing registered) the definition could not be built from the installed library: {type(e).__name__}: {str(e)[:200]}")
        return d
    defn, cls_name, tools_kind, used = _agent_definition(d)
    project = _project_client()
    agents = project.agents
    kwargs = _kwargs_for(agents.create_version, {"definition": defn, "description": d["description"], "metadata": d["metadata"]})
    v = agents.create_version(AGENT_NAME, **kwargs)
    version = getattr(v, "version", None) or getattr(v, "id", None)
    agent_id = getattr(v, "id", None) or AGENT_NAME
    rec = {"id": str(agent_id), "name": AGENT_NAME, "version": str(version) if version is not None else None, "model": d["model"],
           "definition_class": cls_name, "tools_as": tools_kind, "prompt_version": d["metadata"]["prompt_version"],
           "tools_version": d["metadata"]["tools_version"], "project_endpoint": PROJECT_ENDPOINT,
           "registered_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "action": "version created"}
    os.makedirs(os.path.dirname(RECORD_FILE), exist_ok=True)
    with open(RECORD_FILE, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    print(f"agent version created: {AGENT_NAME}  version={version}  id={agent_id}  model={d['model']}  prompt={d['metadata']['prompt_version']}  ({cls_name}, tools as {tools_kind})")
    print(f"recorded: {os.path.relpath(RECORD_FILE, REPO_ROOT)}")
    print("next: in the Foundry portal, Agents -> Folio shows the version (screenshot -> appendix A20). One run through it, on this machine:")
    print("  $env:FOLIO_AGENT_NAME = \"Folio\"   then   python src\\agents\\folio_v0.py --ref <ref> --dry-run")
    return rec


def status() -> dict | None:
    agents = _project_client().agents
    try:
        a = agents.get(AGENT_NAME)
    except Exception as e:
        print(f"no agent named {AGENT_NAME} in the project ({type(e).__name__}: {str(e)[:120]})"); return None
    print(f"{getattr(a, 'name', AGENT_NAME)}  id={getattr(a, 'id', '?')}  description={str(getattr(a, 'description', '') or '')[:80]}")
    try:
        for v in agents.list_versions(AGENT_NAME):
            meta = getattr(v, "metadata", None) or {}
            print(f"  version {getattr(v, 'version', '?')}  created {getattr(v, 'created_at', '?')}  prompt={meta.get('prompt_version')}  tools={meta.get('tools_version')}")
    except Exception as e:
        print(f"  (versions not listed: {type(e).__name__}: {str(e)[:120]})")
    return {"name": AGENT_NAME, "id": getattr(a, "id", None)}


def remove() -> bool:
    agents = _project_client().agents
    try:
        agents.delete(AGENT_NAME, **_kwargs_for(agents.delete, {"force": True}))
    except Exception as e:
        print(f"nothing removed ({type(e).__name__}: {str(e)[:120]})"); return False
    if os.path.exists(RECORD_FILE):
        os.remove(RECORD_FILE)
    print(f"agent {AGENT_NAME} deleted; {os.path.relpath(RECORD_FILE, REPO_ROOT)} removed")
    print("next: .\\infra\\register-agents.ps1 -Remove   - takes FOLIO_AGENT_ID off the host (the direct call resumes)")
    return True


def _record() -> dict | None:
    try:
        with open(RECORD_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def probe() -> dict:
    """What THIS build exposes - paste the output. 12 Oct: also opens the project client read-only (a token, no writes) to list the real method names."""
    out = {"agent_framework": None, "azure_classes": [], "azure.ai.projects": None, "azure.ai.agents": None}
    try:
        import agent_framework as af
        out["agent_framework"] = getattr(af, "__version__", "?")
        from agent_framework import azure as af_azure
        out["azure_classes"] = [n for n in dir(af_azure) if n.endswith("Client") or n.endswith("Agent")]
    except Exception as ex:
        out["agent_framework"] = f"not importable: {type(ex).__name__}: {str(ex)[:80]}"
    for mod in ("azure.ai.projects", "azure.ai.agents"):
        try:
            m = __import__(mod, fromlist=["x"]); out[mod] = getattr(m, "__version__", "present")
        except Exception as ex:
            out[mod] = f"missing ({type(ex).__name__})"
    # 12 Oct 2026 (the dev box's probe: agent_framework 1.19.0 exposes only Durable* classes; azure.ai.projects 2.6.1; azure.ai.agents
    # missing): the registration path must use what THIS build of azure.ai.projects really offers - read it, never assume (the 9 Oct rule).
    try:
        project = _project_client()
        out["project_client"] = sorted(n for n in dir(project) if not n.startswith("_") and n not in ("close", "send_request"))
        agents = getattr(project, "agents", None)
        if agents is not None:
            names = sorted(n for n in dir(agents) if not n.startswith("_"))
            out["project.agents"] = names
            out["project.agents.create_agent"] = "create_agent" in names
            out["project.agents.list_agents"] = "list_agents" in names
            for probe_name in ("create_version", "create", "list", "list_versions", "get", "delete", "update_agent", "delete_agent"):
                if probe_name in names:
                    fn = getattr(agents, probe_name)
                    try:
                        import inspect
                        out[f"project.agents.{probe_name}"] = str(inspect.signature(fn))[:300]
                    except (TypeError, ValueError):
                        out[f"project.agents.{probe_name}"] = "present"
        else:
            out["project.agents"] = "no 'agents' attribute on the project client"
    except Exception as e:
        out["project_client"] = f"{type(e).__name__}: {str(e)[:200]}"
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return out


def main():
    ap = argparse.ArgumentParser(description="Folio in Foundry Agent Service - register, inspect, remove")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true", help="print the definition; register nothing")
    g.add_argument("--probe", action="store_true", help="which agent classes this framework build exposes")
    g.add_argument("--register", action="store_true", help="create or update the agent in the project")
    g.add_argument("--status", action="store_true")
    g.add_argument("--remove", action="store_true")
    args = ap.parse_args()
    if args.dry_run: register(dry_run=True)
    elif args.probe: probe()
    elif args.register: register()
    elif args.status: status()
    elif args.remove: remove()


if __name__ == "__main__":
    main()
