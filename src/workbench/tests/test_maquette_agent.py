"""Offline checks for unit 57 (Workbench v5.42.4, 21 Oct 2026; Alex 18:55, "C: production only"): Maquette's model step as a Foundry
agent in the staff project, behind MAQUETTE_AGENT_NAME - unset in the demo, where nothing changes.
Run from the repo root:  python src\\workbench\\tests\\test_maquette_agent.py
No Azure, no network (sockets blocked, loopback aside; every attempt counted). The embeddings, the research index and the model are
unit 53's stand-ins (tests/recorded/maquette_groups.json); the agent's wire (maquette_agent.request) and its token (bearer) are fakes.

What is pinned: off = unit 53's route (no agent call, nothing deleted); the definition (the instructions verbatim, no tools, the model
'<connection>/<deployment>' with FOUNDRY_MODEL_CONNECTION); on = the agent first ({project}/openai/v1: a conversation, then a response
with agent_reference), the same rules' cut after, the page's runtime foundry-agent:<name>; a time-out or a refusal ends the step as
before; any other failure, an empty or malformed answer -> the gateway, the page says what was tried; AGENT_DELETE_CONVERSATIONS: the
run's response and conversation deleted, off the click's time; APIM_MODELS_URL: the gateway's models URL taken whole.
"""
from __future__ import annotations
import socket

ATTEMPTS: list[str] = []
_real_connect = socket.socket.connect
_real_socketpair = socket.socketpair


def _guard(self, address, *a, **k):
    host = address[0] if isinstance(address, tuple) else str(address)
    if host in ("127.0.0.1", "::1", "localhost"):
        return _real_connect(self, address, *a, **k)
    ATTEMPTS.append(str(host)[:60])
    raise OSError("network blocked in test_maquette_agent.py")


def _blocked(*a, **k):
    ATTEMPTS.append(repr(a[:1])[:60])
    raise OSError("network blocked in test_maquette_agent.py")


def _socketpair(*a, **k):
    socket.socket.connect = _real_connect
    try:
        return _real_socketpair(*a, **k)
    finally:
        socket.socket.connect = _guard


socket.socket.connect = _guard
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
socket.socketpair = _socketpair

import importlib.util, io, json, os, re, sys, threading, time, urllib.error   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.join(os.path.dirname(HERE), "app"); REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, APP)
for _k in ("MAQUETTE_MODEL", "MAQUETTE_BUDGET_S", "MAQUETTE_DEPLOYMENT", "MAQUETTE_EMBED_DEPLOYMENT", "APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY",
           "APIM_MODELS_URL", "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "FOUNDRY_PROJECT_ENDPOINT",
           "SEARCH_RESEARCH_ENDPOINT", "SEARCH_RESEARCH_INDEX", "MAQUETTE_AGENT_NAME", "AGENT_DELETE_CONVERSATIONS", "FOUNDRY_MODEL_CONNECTION"):
    os.environ.pop(_k, None)
import maquette as M            # noqa: E402
import maquette_model as MM     # noqa: E402
import maquette_agent as A      # noqa: E402
M.TARIFF_FILE = os.path.join(HERE, "no-such-dir", "loan-tariff.json")
_spec = importlib.util.spec_from_file_location("_fixture_maquette", os.path.join(HERE, "test_maquette.py"))
FX = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(FX)
RECS, TODAY = FX.RECS, FX.TODAY
REC = json.load(open(os.path.join(HERE, "recorded", "maquette_groups.json"), encoding="utf-8"))
THEME = REC["theme"]

passed = 0; failures: list[str] = []


def check(name, cond, detail=""):
    global passed
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if cond:
        passed += 1
    else:
        failures.append(name)


# ----------------------------------------------------------------------------- the stand-ins: unit 53's services, the agent's wire
CALLS: list[dict] = []; TOKENS: list[str] = []; MODEL_SCRIPT: list = []
AGENT_CALLS: list[dict] = []; AGENT_SCRIPT: list = []; AGENT_TOKENS: list[str] = []
HOLD = {"event": None}


def fake_post(url, headers, body, timeout):
    CALLS.append({"url": url, "headers": dict(headers), "body": body})
    if "/embeddings" in url:
        texts = body["input"]
        if texts == [THEME]:
            return {"data": [{"index": 0, "embedding": REC["theme_vector"]}]}
        by_text = {MM.work_text(r): REC["work_vectors"].get(r["objectId"], [0, 0, 0, 1]) for r in RECS if "objectId" in r}
        return {"data": [{"index": i, "embedding": by_text.get(t, [0, 0, 0, 1])} for i, t in enumerate(texts)]}
    if "/docs/search" in url:
        return {"value": REC["index_value"]}
    step = MODEL_SCRIPT.pop(0) if MODEL_SCRIPT else RuntimeError("no recorded answer")
    if isinstance(step, BaseException):
        raise step
    return step


def fake_request(method, url, headers, body, timeout):
    AGENT_CALLS.append({"method": method, "url": url, "headers": dict(headers), "body": body, "timeout": timeout})
    if method == "DELETE":
        if HOLD["event"] is not None:
            HOLD["event"].wait(5)
        return {}
    if url.endswith("/conversations"):
        return {"id": "conv_57"}
    step = AGENT_SCRIPT.pop(0) if AGENT_SCRIPT else RuntimeError("no recorded agent answer")
    if isinstance(step, BaseException):
        raise step
    return step


MM.post = fake_post
MM.bearer = lambda scope: TOKENS.append(scope) or f"token-{scope}"
A.request = fake_request
A.bearer = lambda: AGENT_TOKENS.append("ai.azure.com") or "token-foundry"


def chat(text, finish="stop"):
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}], "usage": {"prompt_tokens": 3100, "completion_tokens": 900}}


def agent_answer(text, rid="resp_57"):
    return {"id": rid, "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}], "usage": {"input_tokens": 3200, "output_tokens": 950}}


ON = {"MAQUETTE_MODEL": "1", "MAQUETTE_AGENT_NAME": "Maquette", "FOUNDRY_PROJECT_ENDPOINT": "https://aif.example.invalid/api/projects/proj-staff/",
      "APIM_GATEWAY_URL": "https://apim.example.invalid", "APIM_SUBSCRIPTION_KEY": "k-staff"}


def click(answers=(), agent=(), env=None, budget=15.0):
    CALLS.clear(); TOKENS.clear(); AGENT_CALLS.clear(); AGENT_TOKENS.clear(); MODEL_SCRIPT[:] = list(answers); AGENT_SCRIPT[:] = list(agent)
    saved = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})
    try:
        return MM.groups_by_meaning(THEME, RECS, None, None, "fr", budget, "eu", TODAY)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def deleter_threads():
    return [t for t in threading.enumerate() if t.name == "maquette-agent-delete"]


# ============================================================================= 1. off's route, exactly
base = click([chat(REC["groups_ok"])], env={"MAQUETTE_MODEL": "1", "APIM_GATEWAY_URL": "https://apim.example.invalid", "APIM_SUBSCRIPTION_KEY": "k-staff"})
check("off (MAQUETTE_AGENT_NAME unset, the demo)'s route - the model through the gateway, no agent call, no Foundry token, nothing deleted",
      base["status"] == "ok" and base["runtime"] == "model:gpt-5.4" and base["route"] == "gateway" and base["tried"] == ["gateway: ok"]
      and AGENT_CALLS == [] and AGENT_TOKENS == [] and not deleter_threads(), base.get("why_not"))
check('off: the models URL is {gateway}/models, as built it', [x["url"] for x in CALLS if "/chat/completions" in x["url"]][0].startswith(
      "https://apim.example.invalid/models/openai/deployments/gpt-5.4/chat/completions"))

# ============================================================================= 2. the definition
d = A.definition()
os.environ["FOUNDRY_MODEL_CONNECTION"] = "models-gateway"; d_gw = A.definition(); os.environ.pop("FOUNDRY_MODEL_CONNECTION")
check("the definition: name Maquette's instructions verbatim, no tools (the candidates travel in the message), the prompt's version",
      d["name"] == "Maquette" and d["instructions"] == MM.INSTRUCTIONS and d["tools"] == [] and d["metadata"]["prompt_version"] == MM.PROMPT_VERSION
      and d["metadata"]["agent_version"] == A.AGENT_VERSION == "maquette-agent-v1.0-2026-10-21")
check("the model: the deployment's own name; with FOUNDRY_MODEL_CONNECTION (production, the staff project's models-gateway) '<connection>/<deployment>'",
      d["model"] == "gpt-5.4" and d_gw["model"] == "models-gateway/gpt-5.4")
src = open(A.__file__, encoding="utf-8").read()
check("maquette_agent.py needs no new package: the standard library at import (azure.identity only for the token, azure-ai-projects only to register, on the dev box)",
      not re.search(r"^(import|from) (azure|openai|requests|httpx)", src, re.M) and "[to confirm]" in src and ATTEMPTS == [])

# ============================================================================= 3. on: the agent first
res = click(agent=[agent_answer(REC["groups_ok"])], env=ON)
conv, resp = AGENT_CALLS[0], AGENT_CALLS[1]
check("on: the groups come from Maquette's agent - runtime foundry-agent:Maquette, route foundry-agent, tried ['foundry-agent: ok'], its tokens",
      res["status"] == "ok" and res["runtime"] == "foundry-agent:Maquette" and res["route"] == "foundry-agent" and res["tried"] == ["foundry-agent: ok"]
      and res["tokens"] == {"in": 3200, "out": 950}, res.get("why_not"))
check("on's rules cut the agent's answer exactly as the model's (the same two groups kept, the same counts dropped)",
      [x["works"] for x in res["groups"]] == [x["works"] for x in base["groups"]] and res["dropped"] == base["dropped"])
check("on: the wire - POST {project}/openai/v1/conversations, then /responses with the conversation and agent_reference {name, type}, a Foundry token",
      conv["method"] == "POST" and conv["url"] == "https://aif.example.invalid/api/projects/proj-staff/openai/v1/conversations"
      and resp["url"] == "https://aif.example.invalid/api/projects/proj-staff/openai/v1/responses"
      and resp["body"]["agent_reference"] == {"name": "Maquette", "type": "agent_reference"} and resp["body"]["conversation"] == "conv_57"
      and conv["headers"] == {"Authorization": "Bearer token-foundry"} and AGENT_TOKENS == ["ai.azure.com"] and A.SCOPE == "https://ai.azure.com/.default")
msg = json.loads(resp["body"]["input"])
check("on: the agent reads what the model read - the theme, the language, the candidates; never their rights, provenance or a score",
      msg["THEME"] == THEME and msg["LANGUAGE"] == "French" and [x["ref"] for x in msg["CANDIDATES"]] == ["P1", "P2", "P5", "P3", "P4", "P9"]
      and not any("score" in x or "status" in x for x in msg["CANDIDATES"]))
check("on: no chat completion when the agent answers; the embeddings and the index as before", not any("/chat/completions" in x["url"] for x in CALLS)
      and any("/embeddings" in x["url"] for x in CALLS) and any("/docs/search" in x["url"] for x in CALLS))
check("on, AGENT_DELETE_CONVERSATIONS unset: nothing deleted", not any(x["method"] == "DELETE" for x in AGENT_CALLS) and not deleter_threads())
os.environ["MAQUETTE_AGENT_NAME"] = "Maquette"
_alone_off = not MM.on()
os.environ.pop("MAQUETTE_AGENT_NAME")
check("MAQUETTE_AGENT_NAME alone does not turn the step on: MAQUETTE_MODEL off, the page is v5.41's word grouping and the agent is never asked",
      _alone_off and "    if not maquette_model.on():" in open(os.path.join(APP, "main.py"), encoding="utf-8").read())

# ============================================================================= 4. the agent failing
res = click([chat(REC["groups_ok"])], agent=[urllib.error.HTTPError("x", 500, "boom", {}, io.BytesIO(b""))], env=ON)
check("the agent answering HTTP 500: the gateway answers; the page says what was tried", res["status"] == "ok" and res["route"] == "gateway"
      and res["runtime"] == "model:gpt-5.4" and res["tried"] == ["foundry-agent: error", "gateway: ok"], res.get("tried"))
res = click([chat(REC["groups_ok"])], agent=[agent_answer("Voici des groupes : aucun JSON.")], env=ON)
check("the agent's answer not the JSON asked for: the gateway answers", res["status"] == "ok" and res["tried"] == ["foundry-agent: malformed", "gateway: ok"], res.get("tried"))
res = click([chat(REC["groups_ok"])], agent=[agent_answer("")], env=ON)
check("an empty answer: the gateway answers", res["status"] == "ok" and res["tried"] == ["foundry-agent: empty", "gateway: ok"], res.get("tried"))
res = click([chat(REC["groups_ok"])], agent=[{"id": "resp_r", "output": [{"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}]}], env=ON)
check("a refusal ends the step as before (the word grouping, kind refused) - no second model is asked", res["status"] == "fallback" and res["kind"] == "refused"
      and not any("/chat/completions" in x["url"] for x in CALLS))
res = click([chat(REC["groups_ok"])], agent=[urllib.error.HTTPError("x", 400, "bad", {}, io.BytesIO(b'{"error":{"code":"content_filter"}}'))], env=ON)
check("a content filter (HTTP 400) is a refusal too", res["status"] == "fallback" and res["kind"] == "refused")
res = click([chat(REC["groups_ok"])], agent=[socket.timeout("timed out")], env=ON)
check("a time-out ends the step as before (kind timeout, the word grouping)", res["status"] == "fallback" and res["kind"] == "timeout"
      and not any("/chat/completions" in x["url"] for x in CALLS))
res = click([chat(REC["groups_ok"])], env={**ON, "MAQUETTE_AGENT_NAME": "Maquette"}, agent=[RuntimeError("no token")])
check("any other failure (a token, a library): the gateway answers", res["status"] == "ok" and res["tried"][0] == "foundry-agent: error")

# ============================================================================= 5. AGENT_DELETE_CONVERSATIONS: deleted, off the click's time
HOLD["event"] = threading.Event()
A.LAST_DELETE.clear()
res = click(agent=[agent_answer(REC["groups_ok"])], env={**ON, "AGENT_DELETE_CONVERSATIONS": "1"})
returned_while_held = not HOLD["event"].is_set() and res["status"] == "ok"
_deleters = deleter_threads()
HOLD["event"].set()
for t in _deleters:
    t.join(5)
HOLD["event"] = None
dels = [x["url"] for x in AGENT_CALLS if x["method"] == "DELETE"]
check("on, AGENT_DELETE_CONVERSATIONS=1: the click has its groups before the deletion ends (a background thread, not a daemon)", returned_while_held
      and _deleters and not any(t.daemon for t in _deleters))
check("then the run's response, then its conversation, deleted - LAST_DELETE says so",
      dels == ["https://aif.example.invalid/api/projects/proj-staff/openai/v1/responses/resp_57",
               "https://aif.example.invalid/api/projects/proj-staff/openai/v1/conversations/conv_57"]
      and A.LAST_DELETE == {"responses": 1, "conversation": True, "errors": []}, str(dels))
AGENT_CALLS.clear(); AGENT_SCRIPT[:] = [urllib.error.HTTPError("x", 503, "busy", {}, io.BytesIO(b""))]
os.environ.update({**ON, "AGENT_DELETE_CONVERSATIONS": "1"})
try:
    A.run("{}", time.monotonic() + 10, background=False); failed = None
except MM.StepFailed as e:
    failed = e.kind
check("a run that fails still deletes its conversation (the response was never written)", failed == "error"
      and [x["url"].rsplit("/", 2)[-2:] for x in AGENT_CALLS if x["method"] == "DELETE"] == [["conversations", "conv_57"]])
for _k in list(ON) + ["AGENT_DELETE_CONVERSATIONS"]:
    os.environ.pop(_k, None)

# ============================================================================= 6. APIM_MODELS_URL - the staff project's AI Gateway URL
res = click([chat(REC["groups_ok"])], env={"MAQUETTE_MODEL": "1", "APIM_GATEWAY_URL": "https://apim.example.invalid", "APIM_SUBSCRIPTION_KEY": "k-project",
                                           "APIM_MODELS_URL": "https://apim.example.invalid/aif-x/projects/staff/"})
urls = [x["url"] for x in CALLS if "/embeddings" in x["url"] or "/chat/completions" in x["url"]]
check("APIM_MODELS_URL: the embedding and the model on the project's gateway URL taken whole, with its key; the index by identity as before",
      res["status"] == "ok" and urls and all(u.startswith("https://apim.example.invalid/aif-x/projects/staff/openai/deployments/") for u in urls)
      and all(x["headers"] == {"api-key": "k-project"} for x in CALLS if "/docs/search" not in x["url"]) and TOKENS == ["search"])

# ============================================================================= 7. the version line
main_src = open(os.path.join(APP, "main.py"), encoding="utf-8").read()
ver = re.search(r'^VERSION = "([^"]+)"', main_src, re.M).group(1)
check('the Workbench v5.42.4 leads (en production seulement, in French with its no-break space), then v5.42.2 unchanged',
      (ver.startswith("v5.42.4 · 21 Oct 2026 · en production seulement") or ((ver.startswith("v5.42.5 · 22 Oct 2026 · ") or (ver.startswith("v5.42.6 · 22 Oct 2026 · ") and ver.index(" · v5.42.5 · ") < ver.index(" · v5.42.4 · "))
                                                                            or (ver.startswith("v5.42.7 · 23 Oct 2026 · ") and ver.index(" · v5.42.6 · ") < ver.index(" · v5.42.5 · ") < ver.index(" · v5.42.4 · "))
                                                                            or (ver.startswith("v5.42.8 · 23 Oct 2026 · les licences (unité 66)") and ver.index(" · v5.42.7 · ") < ver.index(" · v5.42.6 · ") < ver.index(" · v5.42.5 · ") < ver.index(" · v5.42.4 · "))
                                                                            or (ver.startswith("v5.42.9 · 26 Oct 2026 · les licences (unité 68)") and ver.index(" · v5.42.8 · ") < ver.index(" · v5.42.7 · ") < ver.index(" · v5.42.6 · ") < ver.index(" · v5.42.5 · ") < ver.index(" · v5.42.4 · "))
                                                                            or (ver.startswith("v5.42.10 · 26 Oct 2026 · les licences (unité 70)") and ver.index(" · v5.42.9 · ") < ver.index(" · v5.42.8 · ") < ver.index(" · v5.42.7 · ") < ver.index(" · v5.42.6 · ") < ver.index(" · v5.42.5 · ") < ver.index(" · v5.42.4 · "))
                                                                            or (ver.startswith("v5.42.11 · 26 Oct 2026 · le nom Lantern (unité 74)") and ver.index(" · v5.42.10 · ") < ver.index(" · v5.42.9 · ") < ver.index(" · v5.42.8 · ") < ver.index(" · v5.42.7 · ") < ver.index(" · v5.42.6 · ") < ver.index(" · v5.42.5 · ") < ver.index(" · v5.42.4 · ")))
                                                                            and " · v5.42.4 · 21 Oct 2026 · en production seulement" in ver
                                                                            and ver.index(" · v5.42.4 · ") < ver.index(" · v5.42.3 · ")))
      and "\u00a0;" in ver.split(" · v5.42.2 · ")[0] and " · v5.42.2 · 21 Oct 2026 · " in ver)

print(f"\nnetwork attempts: {len(ATTEMPTS)} {ATTEMPTS[:3]}")
print(f"{passed} ok, {len(failures)} failed")
sys.exit(1 if failures or ATTEMPTS else 0)
