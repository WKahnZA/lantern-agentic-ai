"""trace_agent.py - Trace's definition in Azure AI Foundry Agent Service (v1.1, 21 Oct 2026, unit 57; ADR-005, amendment of 21 Oct 2026,
the gateway"); unit 57 restores it for the production design, behind TRACE_AGENT_NAME - unset in the demo, where Trace reads through the
gateway only, exactly as 52b left it.

What this is. Trace v1.1's reader has one standing text (trace_model.INSTRUCTIONS: the links, the names, where to look next, the origin)
and two tools, the source searches search_sources and read_record (their descriptions are trace_model.TOOL_DOCS). This module registers
THAT definition as an agent in the Foundry project - in production the STAFF project - the way Folio is registered (folio_agent.py): the
portal shows the instructions, the tools, the model and every run with its tool calls. The tools RUN IN THE HOST
(trace_model.Research.tools): the agent asks, the host searches the museum's sources under Trace's own limits (at most 5 names an object)
and logs every query. Nothing else moves: rule 1 in code, the origin and the standard written form, the rules that grade, the 90-second
budget, the worker's copy of the caller's context (one Trace run, one trace) and the ledger stay in the host.

Settings (agent host) - all unset in the demo:
  TRACE_MODEL                 on: Trace reads with a model (off by default - then nothing here runs)
  TRACE_AGENT_NAME            the registered agent's NAME - when set, the reading goes to the agent first, then the model through the
                              gateway, then direct (the event's `runtime` says foundry-agent:<name>); unset = exactly 52b's routes
  FOUNDRY_PROJECT_ENDPOINT    the project (Folio's setting; in production the staff project - main.bicep sets it)
  AGENT_DELETE_CONVERSATIONS  on (production): each reading's responses and conversation are deleted when the reading ends, so the
                              agent state in the museum's Cosmos DB lasts only while a reading runs
At registration (the dev box; infra\\register-agents.ps1 -Assistant Trace -Register):
  FOUNDRY_MODEL_CONNECTION    the staff project's ApiManagement connection (production: models-gateway, agentservice.bicep): the agent's
                              model is then '<connection>/<deployment>' and Agent Service routes its model calls through API Management.
                              Unset: the deployment's own name, and the agent's model calls reach the deployment directly, outside the
                              gateway's count - as Folio's do in the demo.

Dev box (one time per version; registration needs azure-ai-projects, already on the host and the dev box for Folio):
  python src\\agents\\trace_agent.py --dry-run     the definition that would be registered - no network
  python src\\agents\\trace_agent.py --register    creates a version of the agent "Trace"; writes data/curated/trace-agent.json
  python src\\agents\\trace_agent.py --status      the registered agent and its versions
  python src\\agents\\trace_agent.py --remove      deletes it and the json
Versioning rule (as Folio's): the instructions and the tools are versioned with the code (PROMPT_VERSION, TOOLS_VERSION in the agent's
metadata); a change is a new version registered on purpose; every event carries the model version that produced it.
"""
import argparse, datetime, json, os, sys, threading

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import trace_model as TM   # noqa: E402

AGENT_VERSION = "trace-agent-v1.2.2-2026-10-22"   # v1.2.2 (unit 52e): Trace v1.2.2's instructions (a deposit and a restitution say which side: received_on_deposit or deposited, returned or received_back); the route stays behind TRACE_AGENT_NAME, unset in the demo
# v1.2.1 line kept: AGENT_VERSION = "trace-agent-v1.2.1-2026-10-22"   # v1.2.1 (unit 52d): Trace v1.2.1's instructions (the holder as the quote writes it, no leading article); the route stays behind TRACE_AGENT_NAME, unset in the demo
# v1.2 line kept: AGENT_VERSION = "trace-agent-v1.2-2026-10-22"   # v1.2 (unit 52c): Trace v1.2's instructions (the closed list of roles, one line each); the tools unchanged; the role check runs here as for every route
# v1.1 line kept: AGENT_VERSION = "trace-agent-v1.1-2026-10-21"   # v1.1 (unit 57): Trace v1.1's instructions (the origin); the tools' descriptions from trace_model.TOOL_DOCS; the model through the staff project's gateway connection (FOUNDRY_MODEL_CONNECTION); each reading's conversation deleted at its end (AGENT_DELETE_CONVERSATIONS)
# v1.0 line kept: AGENT_VERSION = "trace-agent-v1.0-2026-10-21"
TOOLS_VERSION = "trace-tools-v1.0-2026-10-21"   # the two tools and their descriptions are unchanged since v1.0
AGENT_NAME = "Trace"
MAX_TOOL_ROUNDS = 6
RECORD_FILE = os.path.join(REPO_ROOT, "data", "curated", "trace-agent.json")
ON_WORDS = ("1", "true", "yes", "on")


class HostedAgentUnavailable(RuntimeError):
    """The hosted route cannot be built in this process - the reader goes on to the gateway."""


def agent_name() -> str:
    """TRACE_AGENT_NAME, read at each call (a new revision or a test's setting takes effect at once)."""
    return os.environ.get("TRACE_AGENT_NAME", "").strip()


def hosted() -> bool:
    return bool(agent_name())


def project_endpoint() -> str:
    return os.environ.get("FOUNDRY_PROJECT_ENDPOINT",
                          "https://aif-museum-demo.services.ai.azure.com/api/projects/proj-museum-demo").rstrip("/")


def model_name() -> str:
    """Unit 57: the agent's model - '<connection>/<deployment>' with FOUNDRY_MODEL_CONNECTION (production: models-gateway, so Agent
    Service sends the agent's model calls through API Management), else the deployment's own name (today's)."""
    conn = os.environ.get("FOUNDRY_MODEL_CONNECTION", "").strip().strip("/")
    return f"{conn}/{TM.DEPLOYMENT}" if conn else TM.DEPLOYMENT


def delete_conversations() -> bool:
    """Unit 57: AGENT_DELETE_CONVERSATIONS (on in production only): each reading's state is deleted when the reading ends."""
    return os.environ.get("AGENT_DELETE_CONVERSATIONS", "").strip().lower() in ON_WORDS


# ---------------------------------------------------------------- the tools, as registered (they run in trace_model.Research.tools)
def _search_sources(name: str, title_or_maker: str = "") -> dict:
    raise RuntimeError("search_sources runs only inside a Trace run (trace_model.Research.tools)")


def _read_record(source: str, ref: str) -> dict:
    raise RuntimeError("read_record runs only inside a Trace run (trace_model.Research.tools)")


_search_sources.__name__, _search_sources.__doc__ = "search_sources", TM.TOOL_DOCS["search_sources"]
_read_record.__name__, _read_record.__doc__ = "read_record", TM.TOOL_DOCS["read_record"]
TOOL_SIGNATURES = (_search_sources, _read_record)


def tool_definitions() -> list[dict]:
    """The two tools in the OpenAI function shape, from the same signatures and descriptions as the per-run tools (Folio's helper)."""
    import folio_agent
    return folio_agent.tool_definitions(list(TOOL_SIGNATURES))


def definition() -> dict:
    """What gets registered: the instructions verbatim, the two tools, the model, the versions as metadata."""
    return {
        "name": AGENT_NAME,
        "model": model_name(),
        "description": ("MNAR provenance research assistant (level 2): reads the provenance texts and proposes links with their verbatim "
                        "quotes, the origin, name variants and where to look next; the host keeps only what a text holds, rules grade, "
                        "a person reads."),
        "instructions": TM.INSTRUCTIONS,
        "tools": tool_definitions(),
        "metadata": {"prompt_version": TM.PROMPT_VERSION, "tools_version": TOOLS_VERSION, "agent_version": AGENT_VERSION,
                     "owner": "MNAR agent host (id-agents)", "writes": "nothing - the host writes ProvenanceAssessed; a person reads and flags"},
    }


def _openai_client():
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential
    return AIProjectClient(endpoint=project_endpoint(), credential=DefaultAzureCredential(process_timeout=90)).get_openai_client()


def delete_state(client, conversation_id, response_ids) -> dict:
    """Unit 57: a run's stored responses, then its conversation, deleted - each failure one log line, never a failed reading.
    [to confirm] On the first run (STEPS): that the project's client takes responses.delete and conversations.delete."""
    out = {"responses": 0, "conversation": False, "errors": []}
    for rid in [r for r in response_ids if r]:
        try:
            client.responses.delete(rid); out["responses"] += 1
        except Exception as ex:                                  # the reading stands; the line says what was left
            out["errors"].append(f"response: {type(ex).__name__}")
    if conversation_id:
        try:
            client.conversations.delete(conversation_id); out["conversation"] = True
        except Exception as ex:
            out["errors"].append(f"conversation: {type(ex).__name__}")
    if out["errors"]:
        print(f"  Trace: the agent run's state was not all deleted ({'; '.join(out['errors'])})", flush=True)
    return out


class HostedRun:
    """One reading by the registered agent (Responses API + agent_reference by name - Folio's documented path, folio_agent.HostedRun):
    the message goes to a new conversation; every function_call is run HERE with this object's tools and returned as
    function_call_output on the same conversation; the answer's text and its tokens come back. With AGENT_DELETE_CONVERSATIONS on, the
    reading's responses and conversation are deleted when it ends (unit 57), in a background thread (`deleter`), so the deletes never
    count against the reading's 90 s; not a daemon, so a shutdown lets a delete in flight finish."""

    def __init__(self, tools: dict | None = None, client_factory=None):
        try:
            import azure.ai.projects  # noqa: F401
        except ImportError as ex:
            if client_factory is None:
                raise HostedAgentUnavailable(f"azure-ai-projects is not installed here ({ex}) - the hosted route needs it")
        self.tools = dict(tools or {})
        self.client_factory = client_factory or _openai_client
        self.ref = {"agent_reference": {"name": agent_name() or AGENT_NAME, "type": "agent_reference"}}
        self.usage = {"input_tokens": None, "output_tokens": None}
        self.rounds = 0
        self.deleted = None
        self.deleter = None

    def _count(self, r) -> None:
        u = getattr(r, "usage", None)
        for k in ("input_tokens", "output_tokens"):
            v = getattr(u, k, None) if u is not None and not isinstance(u, dict) else (u or {}).get(k)
            if isinstance(v, int):
                self.usage[k] = (self.usage[k] or 0) + v

    def run_sync(self, message: str) -> str:
        client = self.client_factory()
        conversation = client.conversations.create()
        ids = []
        try:
            r = client.responses.create(input=message, conversation=conversation.id, extra_body=self.ref)
            ids.append(getattr(r, "id", None)); self._count(r)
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
                    except TM.Cancelled:
                        raise
                    except Exception as ex:                          # a tool's failure is the model's to read, not a dead run
                        result = {"error": f"{type(ex).__name__}: {str(ex)[:200]}"}
                    outs.append({"type": "function_call_output", "call_id": getattr(it, "call_id", ""),
                                 "output": json.dumps(result, ensure_ascii=False, default=str)[:20000]})
                r = client.responses.create(input=outs, conversation=conversation.id, extra_body=self.ref)
                ids.append(getattr(r, "id", None)); self._count(r)
            return getattr(r, "output_text", "") or ""
        finally:
            if delete_conversations():
                def _delete(cid=getattr(conversation, "id", None), rids=list(ids)):
                    self.deleted = delete_state(client, cid, rids)
                self.deleter = threading.Thread(target=_delete, name="trace-agent-delete", daemon=False)
                self.deleter.start()


# ---------------------------------------------------------------- registration (dev box, one time) - Folio's helpers, Trace's definition
def register(dry_run: bool = False) -> dict:
    import folio_agent as FA
    d = definition()
    if dry_run:
        shown = {**d, "instructions": d["instructions"][:600].rstrip() + " …"}
        print(json.dumps(shown, ensure_ascii=False, indent=1))
        try:
            _, cls_name, tools_kind, used = FA._agent_definition(d)
            print(f"\n(dry run - nothing registered) definition class {cls_name} with {used}; tools as {tools_kind}; "
                  f"instructions {len(d['instructions'])} characters · {len(d['tools'])} tools · model {d['model']} · project {project_endpoint()}")
        except Exception as e:
            print(f"\n(dry run - nothing registered) the definition could not be built from the installed library: {type(e).__name__}: {str(e)[:200]}")
        return d
    defn, cls_name, tools_kind, used = FA._agent_definition(d)
    from azure.identity import DefaultAzureCredential
    from azure.ai.projects import AIProjectClient
    agents = AIProjectClient(endpoint=project_endpoint(), credential=DefaultAzureCredential(process_timeout=90)).agents
    kwargs = FA._kwargs_for(agents.create_version, {"definition": defn, "description": d["description"], "metadata": d["metadata"]})
    v = agents.create_version(AGENT_NAME, **kwargs)
    version = getattr(v, "version", None) or getattr(v, "id", None)
    rec = {"id": str(getattr(v, "id", None) or AGENT_NAME), "name": AGENT_NAME, "version": str(version) if version is not None else None,
           "model": d["model"], "definition_class": cls_name, "tools_as": tools_kind, "prompt_version": d["metadata"]["prompt_version"],
           "tools_version": d["metadata"]["tools_version"], "project_endpoint": project_endpoint(),
           "registered_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "action": "version created"}
    os.makedirs(os.path.dirname(RECORD_FILE), exist_ok=True)
    with open(RECORD_FILE, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    print(f"agent version created: {AGENT_NAME}  version={version}  model={d['model']}  prompt={d['metadata']['prompt_version']}  ({cls_name}, tools as {tools_kind})")
    print(f"recorded: {os.path.relpath(RECORD_FILE, REPO_ROOT)}")
    print("next: infra\\register-agents.ps1 -Assistant Trace puts TRACE_AGENT_NAME on the agent host (the reading needs TRACE_MODEL on too)")
    return rec


def status() -> dict | None:
    from azure.identity import DefaultAzureCredential
    from azure.ai.projects import AIProjectClient
    agents = AIProjectClient(endpoint=project_endpoint(), credential=DefaultAzureCredential(process_timeout=90)).agents
    try:
        a = agents.get(AGENT_NAME)
    except Exception as e:
        print(f"no agent named {AGENT_NAME} in the project ({type(e).__name__}: {str(e)[:120]})"); return None
    print(f"{getattr(a, 'name', AGENT_NAME)}  id={getattr(a, 'id', '?')}")
    try:
        for v in agents.list_versions(AGENT_NAME):
            meta = getattr(v, "metadata", None) or {}
            print(f"  version {getattr(v, 'version', '?')}  created {getattr(v, 'created_at', '?')}  prompt={meta.get('prompt_version')}  tools={meta.get('tools_version')}")
    except Exception as e:
        print(f"  (versions not listed: {type(e).__name__}: {str(e)[:120]})")
    return {"name": AGENT_NAME, "id": getattr(a, "id", None)}


def remove() -> bool:
    import folio_agent as FA
    from azure.identity import DefaultAzureCredential
    from azure.ai.projects import AIProjectClient
    agents = AIProjectClient(endpoint=project_endpoint(), credential=DefaultAzureCredential(process_timeout=90)).agents
    try:
        agents.delete(AGENT_NAME, **FA._kwargs_for(agents.delete, {"force": True}))
    except Exception as e:
        print(f"nothing removed ({type(e).__name__}: {str(e)[:120]})"); return False
    if os.path.exists(RECORD_FILE):
        os.remove(RECORD_FILE)
    print(f"agent {AGENT_NAME} deleted; {os.path.relpath(RECORD_FILE, REPO_ROOT)} removed")
    print("next: infra\\register-agents.ps1 -Assistant Trace -Remove takes TRACE_AGENT_NAME off the host (the gateway route answers)")
    return True


def main():
    ap = argparse.ArgumentParser(description="Trace in Foundry Agent Service - register, inspect, remove")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--dry-run", action="store_true", help="print the definition; register nothing")
    g.add_argument("--register", action="store_true", help="create a version of the agent in the project")
    g.add_argument("--status", action="store_true")
    g.add_argument("--remove", action="store_true")
    a = ap.parse_args()
    if a.dry_run: register(dry_run=True)
    elif a.register: register()
    elif a.status: status()
    elif a.remove: remove()


if __name__ == "__main__":
    main()
