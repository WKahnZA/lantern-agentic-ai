"""maquette_agent.py - Maquette's definition in Azure AI Foundry Agent Service (v1.0, 21 Oct 2026, unit 57 - the production design,
ADR-005, amendment). Workbench v5.42.4 (24b part K takes v5.42.3).

What this is. Maquette's model step (maquette_model.py, unit 53) proposes up to 4 groups of works for a theme from the candidates the
research index gives; the rules then keep, cut and judge feasibility. In production that step runs as a Foundry agent in the STAFF
project, the same pattern as Folio's and Trace's: one standing text (maquette_model.INSTRUCTIONS, verbatim), no tools (the candidates
travel in the message), the model registered as '<connection>/<deployment>' so Agent Service routes its calls through API Management.
The embeddings, the index and every rule stay in the Workbench, exactly as unit 53 built them.

Settings (Workbench) - all unset in the demo, where the step calls the model through the gateway (unit 53's route), exactly as before:
  MAQUETTE_AGENT_NAME         the registered agent's NAME - when set (and MAQUETTE_MODEL on), the groups come from the agent first, then
                              the model through the gateway, then direct; the page's runtime says foundry-agent:<name>
  FOUNDRY_PROJECT_ENDPOINT    the project (production: the staff project - main.bicep sets it)
  AGENT_DELETE_CONVERSATIONS  on (production): each run's response and conversation are deleted after the answer, in the background,
                              so the curator's click never waits for it
At registration (the dev box; infra\\register-agents.ps1 -Assistant Maquette -Register):
  FOUNDRY_MODEL_CONNECTION    the staff project's ApiManagement connection (production: models-gateway, agentservice.bicep)

The run path, with the standard library only (the Workbench image carries no azure-ai-projects; no new package): the project's
OpenAI-compatible surface - the one azure-ai-projects' get_openai_client() targets, {project}/openai/v1 with an Entra token for
https://ai.azure.com - POST conversations, then POST responses with agent_reference {name, type: agent_reference}, as folio_agent.py's
HostedRun sends it. [to confirm] The REST shape on the first run (STEPS): the SDK path is the documented one, this is its wire form.
Time budget: the click's own (15 s, MAQUETTE_BUDGET_S): the call never waits past it. Tested offline (tests/test_maquette_agent.py):
`request` and `bearer` are module functions a test replaces; nothing here opens a socket at import.

Dev box (one time per version; registration needs azure-ai-projects, as Folio's):
  python src\\workbench\\app\\maquette_agent.py --dry-run     the definition that would be registered - no network
  python src\\workbench\\app\\maquette_agent.py --register    creates a version of the agent "Maquette"; writes data/curated/maquette-agent.json
  python src\\workbench\\app\\maquette_agent.py --status      the registered agent and its versions
  python src\\workbench\\app\\maquette_agent.py --remove      deletes it and the json
"""
from __future__ import annotations
import argparse, datetime, json, os, socket, sys, threading, urllib.error, urllib.request

AGENT_VERSION = "maquette-agent-v1.0-2026-10-21"
AGENT_NAME = "Maquette"
ON_WORDS = ("1", "true", "yes", "on")
SCOPE = "https://ai.azure.com/.default"
HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
RECORD_FILE = os.path.join(REPO_ROOT, "data", "curated", "maquette-agent.json")


def _MM():
    """maquette_model.py - as a package module in the container (uvicorn app.main:app), by path in the offline tests."""
    try:
        from . import maquette_model as MM
    except ImportError:
        import maquette_model as MM
    return MM


def agent_name() -> str:
    """MAQUETTE_AGENT_NAME, read at each click (one setting, reversible)."""
    return os.environ.get("MAQUETTE_AGENT_NAME", "").strip()


def project_endpoint() -> str:
    return os.environ.get("FOUNDRY_PROJECT_ENDPOINT",
                          "https://aif-museum-demo.services.ai.azure.com/api/projects/proj-museum-demo").strip().rstrip("/")


def model_name() -> str:
    """The agent's model: '<connection>/<deployment>' with FOUNDRY_MODEL_CONNECTION (production), else the deployment's own name."""
    conn = os.environ.get("FOUNDRY_MODEL_CONNECTION", "").strip().strip("/")
    dep = _MM().deployment()
    return f"{conn}/{dep}" if conn else dep


def delete_conversations() -> bool:
    return os.environ.get("AGENT_DELETE_CONVERSATIONS", "").strip().lower() in ON_WORDS


def definition() -> dict:
    """What gets registered: Maquette's instructions verbatim, no tools, the model, the versions as metadata."""
    MM = _MM()
    return {
        "name": AGENT_NAME,
        "model": model_name(),
        "description": ("MNAR exhibition-planning assistant (level 1): proposes groups of works for a theme from the candidates given; "
                        "the Workbench's rules keep, cut and judge feasibility; a curator decides."),
        "instructions": MM.INSTRUCTIONS,
        "tools": [],
        "metadata": {"prompt_version": MM.PROMPT_VERSION, "agent_version": AGENT_VERSION, "owner": "MNAR Workbench (id-workbench)",
                     "writes": "nothing - the Workbench shows the groups the rules keep; a curator decides"},
    }


# ----------------------------------------------------------------------------- the wire (replaced in the offline tests)
_cred = None
_cred_lock = threading.Lock()


def bearer() -> str:
    """An Entra token for the Foundry project, by the Workbench's identity (AZURE_CLIENT_ID)."""
    global _cred
    with _cred_lock:
        if _cred is None:
            from azure.identity import DefaultAzureCredential
            _cred = DefaultAzureCredential(process_timeout=90)
    return _cred.get_token(SCOPE).token


def request(method: str, url: str, headers: dict, body: dict | None, timeout: float) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, headers={**headers, "Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8")
    return json.loads(raw) if raw.strip() else {}


def output_text(r: dict) -> str:
    """The answer's text from a Responses API result (its output_text, or its message parts)."""
    if isinstance(r.get("output_text"), str) and r["output_text"].strip():
        return r["output_text"]
    parts = []
    for it in r.get("output") or []:
        if isinstance(it, dict) and it.get("type") == "message":
            parts += [c.get("text") or "" for c in it.get("content") or [] if isinstance(c, dict) and c.get("type") == "output_text"]
    return "".join(parts)


def _refused(r: dict) -> bool:
    return any(isinstance(c, dict) and c.get("type") == "refusal" for it in r.get("output") or [] if isinstance(it, dict)
               for c in it.get("content") or [])


def delete_state(base: str, headers: dict, conversation_id, response_ids) -> dict:
    """The run's response(s), then its conversation, deleted - each failure one log line, never a failed click."""
    out = {"responses": 0, "conversation": False, "errors": []}
    for rid in [r for r in response_ids if r]:
        try:
            request("DELETE", f"{base}/responses/{rid}", headers, None, 10.0); out["responses"] += 1
        except Exception as ex:                                  # the groups stand; the line says what was left
            out["errors"].append(f"response: {type(ex).__name__}")
    if conversation_id:
        try:
            request("DELETE", f"{base}/conversations/{conversation_id}", headers, None, 10.0); out["conversation"] = True
        except Exception as ex:
            out["errors"].append(f"conversation: {type(ex).__name__}")
    if out["errors"]:
        print(f"  Maquette: the agent run's state was not all deleted ({'; '.join(out['errors'])})", flush=True)
    return out


LAST_DELETE: dict = {}       # the last background deletion's result (the offline tests read it)


def run(message: str, deadline: float, background: bool = True) -> tuple[str, dict]:
    """One run of the registered agent within the click's deadline -> (the answer's text, its tokens). Raises the model step's
    StepFailed: timeout · refused · error · empty. The state is deleted afterwards (AGENT_DELETE_CONVERSATIONS), off the click's time."""
    MM = _MM()
    name = agent_name() or AGENT_NAME
    base = project_endpoint() + "/openai/v1"
    conv_id, ids = None, []
    try:
        headers = {"Authorization": "Bearer " + bearer()}
        conv = request("POST", f"{base}/conversations", headers, {}, MM._left(deadline))
        conv_id = conv.get("id")
        if not conv_id:
            raise MM.StepFailed("error", "the agent's conversation was not created")
        r = request("POST", f"{base}/responses", headers, {"input": message, "conversation": conv_id,
                                                           "agent_reference": {"name": name, "type": "agent_reference"}}, MM._left(deadline))
        ids.append(r.get("id"))
        if _refused(r):
            raise MM.StepFailed("refused", "the agent refused the request")
        text = output_text(r)
        if not text.strip():
            raise MM.StepFailed("empty", "the agent gave an empty answer")
        u = r.get("usage") or {}
        return text, {"in": u.get("input_tokens"), "out": u.get("output_tokens")}
    except MM.StepFailed:
        raise
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            detail = ""                                          # an unreadable error body: judged by its status alone
        if "content_filter" in detail or "ResponsibleAIPolicyViolation" in detail:
            raise MM.StepFailed("refused", "the agent refused the request (content filter)")
        raise MM.StepFailed("error", f"the agent answered HTTP {e.code}")
    except (socket.timeout, TimeoutError):
        raise MM.StepFailed("timeout", "the agent did not answer in time")
    except Exception as e:
        raise MM.StepFailed("error", f"the agent route failed ({type(e).__name__})")
    finally:
        if delete_conversations() and conv_id:
            def _gone(h=None):
                try:
                    h = h or {"Authorization": "Bearer " + bearer()}
                    LAST_DELETE.clear(); LAST_DELETE.update(delete_state(base, h, conv_id, ids))
                except Exception as ex:                          # a token or a network failure: one line, the click has its answer
                    print(f"  Maquette: the agent run's state was not deleted ({type(ex).__name__})", flush=True)
            if background:
                threading.Thread(target=_gone, name="maquette-agent-delete", daemon=False).start()   # not a daemon: a shutdown lets it finish
            else:
                _gone()


# ----------------------------------------------------------------------------- registration (dev box, one time) - Folio's helpers
def _folio_agent():
    sys.path.insert(0, os.path.join(REPO_ROOT, "src", "agents"))
    import folio_agent as FA
    return FA


def register(dry_run: bool = False) -> dict:
    FA = _folio_agent()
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
           "model": d["model"], "definition_class": cls_name, "prompt_version": d["metadata"]["prompt_version"], "project_endpoint": project_endpoint(),
           "registered_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "action": "version created"}
    os.makedirs(os.path.dirname(RECORD_FILE), exist_ok=True)
    with open(RECORD_FILE, "w", encoding="utf-8") as f:
        json.dump(rec, f, ensure_ascii=False, indent=1)
    print(f"agent version created: {AGENT_NAME}  version={version}  model={d['model']}  prompt={d['metadata']['prompt_version']}  ({cls_name})")
    print(f"recorded: {os.path.relpath(RECORD_FILE, REPO_ROOT)}")
    print("next: infra\\register-agents.ps1 -Assistant Maquette puts MAQUETTE_AGENT_NAME on the Workbench (the groups need MAQUETTE_MODEL on too)")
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
    return {"name": AGENT_NAME, "id": getattr(a, "id", None)}


def remove() -> bool:
    FA = _folio_agent()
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
    return True


def main():
    ap = argparse.ArgumentParser(description="Maquette in Foundry Agent Service - register, inspect, remove")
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
    sys.path.insert(0, HERE)
    main()
