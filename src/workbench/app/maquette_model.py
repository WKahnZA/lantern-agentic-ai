"""maquette_model.py - Maquette v0.4.0's model step: groups by meaning (unit 53, 21 Oct 2026; switch MAQUETTE_MODEL, default off).

The design rule (Alex, 21 Oct 2026): a model reads and proposes; rules decide and guard; a person signs. Here:
  1. CANDIDATES BY MEANING - what exists: the research index's vector field (contentVector, text-embedding-3-large, 3,072 numbers,
     filled by data/project_research.py) is asked for the works nearest to the theme's embedding; if the index cannot answer, the
     embeddings deployment embeds the eligible works themselves (kept in memory per replica). Only works maquette.eligible() allows
     (PUBLISHED, in the collection, inside the year and domain boxes) are candidates - at most 24.
  2. THE MODEL PROPOSES up to 4 groups - a title, a one-line reason naming the fields it read, the works.
  3. CODE KEEPS (maquette.keep_groups): works among the candidates and published, fields the works hold, quotes their records hold.
     Feasibility stays v0.3.0's rules, work by work. The page shows the runtime (model:<deployment>).
Time budget 15 s for the curator's click (MAQUETTE_BUDGET_S); on a time-out, an error or a refusal the page shows v0.3.0's word
grouping with a plain note - never an empty page.

Route (Alex, 21 Oct 13:23: "Through the gateway"): the embeddings and the model go through the gateway's staff key, as the agent
host's model client does - APIM_GATEWAY_URL and APIM_SUBSCRIPTION_KEY on the Workbench (STEPS: a Key Vault reference, as on the
host); direct by the Workbench's identity only as the fallback, or while the gateway is not set. The research index is read by the
same identity (Search Index Data Reader). No registered agent, no new package: the standard library's HTTP and azure-identity,
already in the image. Tested offline with recorded answers: tests/test_maquette_model.py (post and bearer are module functions a
test replaces).

Unit 57 (21 Oct 2026, Workbench v5.42.4 - the production design, Alex 18:55: "C: production only"): with MAQUETTE_AGENT_NAME set, the
groups come from Maquette's registered agent in the staff project first (maquette_agent.py), then the model through the gateway, then
direct; APIM_MODELS_URL, when set, is the gateway's models URL taken whole (the staff project's AI Gateway). Both unset in the demo:
exactly's route.
"""
from __future__ import annotations
import hashlib, json, math, os, re, socket, threading, time, urllib.error, urllib.request

PROMPT_VERSION = "maquette-groups-v1.0-2026-10-21"
API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21")
SEARCH_API_VERSION = "2024-07-01"
AOAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://aif-museum-demo.openai.azure.com/")
SEARCH_ENDPOINT = os.environ.get("SEARCH_RESEARCH_ENDPOINT", "https://srch-museum-researcher-frc.search.windows.net").rstrip("/")
SEARCH_INDEX = os.environ.get("SEARCH_RESEARCH_INDEX", "museum-research")
EMBED_DIMS = 3072                       # the research index's contentVector (data/create_indexes.py VECTOR_DIMS)
MAX_CANDIDATES = 24
INDEX_K = 60                            # nearest works asked of the index, before the eligibility rules
EMBED_BATCH = 128
MAX_WORKS_EMBEDDED = 800                # the fallback's ceiling per replica
OUT_TOKENS = 2500                       # the groups' JSON plus the model's reasoning
ON_WORDS = ("1", "true", "yes", "on")
SCOPES = {"model": "https://cognitiveservices.azure.com/.default", "search": "https://search.azure.com/.default"}

INSTRUCTIONS = (
    "You are Maquette, the exhibition-planning assistant of the Musée National des Arts Réunis (level 1: you suggest; you never decide, "
    "book, value or write anything). A curator typed a THEME. You receive CANDIDATES: works of the collection, each with its ref and its "
    "catalogue fields (title, author, date, period, domain, technique, school, subject, keywords, description, denomination). Propose at "
    "most 4 groups of works that belong together for the theme, by meaning - a subject, a period, a technique, a school or an idea they "
    "share - using only the candidates. For each group give: title (at most 8 words, in the LANGUAGE given); reason (one sentence of at "
    "most 25 words, in the LANGUAGE given, saying what the works share); fields (the names of the fields you read for that reason, from "
    "the list above); works (2 to 8 refs, each from CANDIDATES, each work in one group only). Use only what the candidates' fields say; "
    "if you quote their words, put the quote in « » exactly as written. Never invent a work, a ref, a date or a fact. Leave out a "
    "candidate that fits no group; return fewer groups, or none, rather than a weak one. Never judge whether a work can travel: the "
    "museum's rules do that.\n"
    "Answer with JSON only: {\"groups\": [{\"title\": ..., \"reason\": ..., \"fields\": [...], \"works\": [...]}]}")


def _M():
    """maquette.py - as a package module in the container (uvicorn app.main:app), by path in the offline tests."""
    try:
        from . import maquette as M
    except ImportError:
        import maquette as M
    return M


class StepFailed(RuntimeError):
    def __init__(self, kind: str, reason: str):
        super().__init__(reason)
        self.kind, self.reason = kind, reason


def on() -> bool:
    """MAQUETTE_MODEL - read at each click, so the switch is one setting, reversible."""
    return os.environ.get("MAQUETTE_MODEL", "").strip().lower() in ON_WORDS


def budget_s() -> float:
    try:
        return max(3.0, min(60.0, float(os.environ.get("MAQUETTE_BUDGET_S", "15"))))
    except ValueError:
        return 15.0


def deployment() -> str:
    return os.environ.get("MAQUETTE_DEPLOYMENT", "").strip() or os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "gpt-5.4")


def embed_deployment() -> str:
    return os.environ.get("MAQUETTE_EMBED_DEPLOYMENT", "").strip() or os.environ.get("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-large")


# ----------------------------------------------------------------------------- the wire (replaced in the offline tests)
_cred = None
_cred_lock = threading.Lock()


def bearer(scope: str) -> str:
    """An Entra token by the Workbench's identity (id-agents in the demo; AZURE_CLIENT_ID), for one of SCOPES."""
    global _cred
    with _cred_lock:
        if _cred is None:
            from azure.identity import DefaultAzureCredential
            _cred = DefaultAzureCredential(process_timeout=90)
    return _cred.get_token(SCOPES[scope]).token


def post(url: str, headers: dict, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers={**headers, "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _left(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0.2:
        raise StepFailed("timeout", "the time budget ran out")
    return left


def _model_routes() -> list[str]:
    gw, key = os.environ.get("APIM_GATEWAY_URL", "").strip(), os.environ.get("APIM_SUBSCRIPTION_KEY", "").strip()
    return ["gateway", "direct"] if (gw and key) else ["direct"]


def models_base() -> str:
    """Unit 57: the gateway's models URL - APIM_MODELS_URL taken whole when set (the staff project's AI Gateway), else {gateway}/models."""
    return os.environ.get("APIM_MODELS_URL", "").strip().rstrip("/") or (os.environ["APIM_GATEWAY_URL"].strip().rstrip("/") + "/models")


def _model_call(path: str, body: dict, deadline: float) -> tuple[dict, str]:
    """POST {gateway}/models{path} with the staff key, else {AZURE_OPENAI_ENDPOINT}{path} by identity - the first route that answers."""
    tried = []
    for route in _model_routes():
        left = _left(deadline)
        try:
            if route == "gateway":
                url = models_base() + path
                headers = {"api-key": os.environ["APIM_SUBSCRIPTION_KEY"].strip()}
            else:
                url, headers = AOAI_ENDPOINT.rstrip("/") + path, {"Authorization": "Bearer " + bearer("model")}
            return post(url, headers, body, left), route
        except urllib.error.HTTPError as e:
            try:
                detail = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                detail = ""                                       # an unreadable error body: judged by its status alone
            if "content_filter" in detail or "ResponsibleAIPolicyViolation" in detail:
                raise StepFailed("refused", f"the model refused the request ({route}, content filter)")
            tried.append(f"{route}: HTTP {e.code}")
        except (socket.timeout, TimeoutError):
            tried.append(f"{route}: time-out")
        except StepFailed:
            raise
        except Exception as e:
            tried.append(f"{route}: {type(e).__name__}")
    raise StepFailed("timeout" if time.monotonic() >= deadline - 0.2 else "error", "no route answered - " + "; ".join(tried))


# ----------------------------------------------------------------------------- 1. candidates by meaning
def embed(texts: list[str], deadline: float) -> tuple[list[list[float]], str]:
    path = f"/openai/deployments/{embed_deployment()}/embeddings?api-version={API_VERSION}"
    out, route = _model_call(path, {"input": [t[:2000] for t in texts], "dimensions": EMBED_DIMS}, deadline)
    data = sorted((out or {}).get("data") or [], key=lambda d: d.get("index", 0))
    if len(data) != len(texts):
        raise StepFailed("error", f"the embeddings came back {len(data)} for {len(texts)}")
    return [d["embedding"] for d in data], route


def index_hits(vector: list[float], deadline: float, k: int = INDEX_K) -> list[tuple[str, float]]:
    """The research index's nearest works to the theme (its contentVector), by the Workbench's identity: [(objectId, score)]."""
    url = f"{SEARCH_ENDPOINT}/indexes/{SEARCH_INDEX}/docs/search?api-version={SEARCH_API_VERSION}"
    body = {"select": "objectId", "top": k, "vectorQueries": [{"kind": "vector", "vector": vector, "fields": "contentVector", "k": k}]}
    try:
        out = post(url, {"Authorization": "Bearer " + bearer("search")}, body, _left(deadline))
    except StepFailed:
        raise
    except Exception as e:
        raise StepFailed("error", f"the research index did not answer ({type(e).__name__})")
    return [(str(v.get("objectId")), float(v.get("@search.score") or 0)) for v in (out or {}).get("value") or [] if v.get("objectId")]


_work_vectors: dict = {}                  # objectId -> (text hash, vector): the fallback's memory, per replica
_work_lock = threading.Lock()


def work_text(rec: dict) -> str:
    r = rec.get("record") or {}
    parts = [r.get(k) for k in ("title", "author", "date", "period", "domain", "technique", "school", "subject", "keywords", "description")]
    return " · ".join(str(p if not isinstance(p, list) else ", ".join(map(str, p))) for p in parts if p not in (None, "", []))[:1200]


def _cosine(a: list[float], b: list[float]) -> float:
    num = sum(x * y for x, y in zip(a, b)); da = math.sqrt(sum(x * x for x in a)); db = math.sqrt(sum(y * y for y in b))
    return num / (da * db) if da and db else 0.0


def embedding_hits(vector: list[float], recs: list[dict], deadline: float) -> list[tuple[str, float]]:
    """The fallback: the eligible works embedded by the embeddings deployment (each once per replica), ranked by closeness."""
    todo = []
    for rec in recs[:MAX_WORKS_EMBEDDED]:
        text = work_text(rec); h = hashlib.sha1(text.encode("utf-8")).hexdigest()
        with _work_lock:
            known = _work_vectors.get(rec["objectId"])
        if not known or known[0] != h:
            todo.append((rec["objectId"], h, text))
    for i in range(0, len(todo), EMBED_BATCH):
        batch = todo[i:i + EMBED_BATCH]
        vecs, _ = embed([t for _, _, t in batch], deadline)
        with _work_lock:
            for (ref, h, _), v in zip(batch, vecs):
                _work_vectors[ref] = (h, v)
    with _work_lock:
        return sorted(((r["objectId"], _cosine(vector, _work_vectors[r["objectId"]][1])) for r in recs[:MAX_WORKS_EMBEDDED] if r["objectId"] in _work_vectors),
                      key=lambda x: -x[1])


def candidates(theme: str, recs: list[dict], period, domain, deadline: float) -> tuple[list[dict], str, str]:
    """(the candidates the model reads, where they came from, the route of the theme's embedding)."""
    M = _M()
    pool = [r for r in recs if M.eligible(r, period, domain)]
    if not pool:
        return [], "none", ""
    by_ref = {r["objectId"]: r for r in pool}
    (vector,), route = embed([theme], deadline)
    source = "research index vectors"
    try:
        hits = [(ref, s) for ref, s in index_hits(vector, deadline) if ref in by_ref]
    except StepFailed as e:
        if e.kind == "timeout":
            raise
        hits = []
    if len(hits) < 2:                                                       # the index could not answer, or holds too few of these works
        hits, source = embedding_hits(vector, pool, deadline), "embeddings"
    return [M.candidate(by_ref[ref], s) for ref, s in hits[:MAX_CANDIDATES]], source, route


# ----------------------------------------------------------------------------- 2. the model proposes
def user_message(theme: str, lang: str, cands: list[dict]) -> str:
    return json.dumps({"THEME": theme, "LANGUAGE": "French" if lang == "fr" else "English",
                       "CANDIDATES": [{k: v for k, v in c.items() if k != "score"} for c in cands]}, ensure_ascii=False)


def _json(text: str) -> dict:
    try:
        doc = json.loads(text)
    except (TypeError, ValueError):
        m = re.search(r"\{.*\}", str(text or ""), re.S)
        try:
            doc = json.loads(m.group(0)) if m else None
        except ValueError:
            doc = None
    if not isinstance(doc, dict) or not isinstance(doc.get("groups"), list):
        raise StepFailed("malformed", "the answer is not the JSON asked for")
    return doc


def ask_model(message: str, deadline: float) -> tuple[str, dict, str]:
    path = f"/openai/deployments/{deployment()}/chat/completions?api-version={API_VERSION}"
    body = {"messages": [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": message}],
            "response_format": {"type": "json_object"}, "max_completion_tokens": OUT_TOKENS}
    out, route = _model_call(path, body, deadline)
    choice = ((out or {}).get("choices") or [{}])[0]
    if choice.get("finish_reason") == "content_filter":
        raise StepFailed("refused", "the model refused the request (content filter)")
    u = (out or {}).get("usage") or {}
    return ((choice.get("message") or {}).get("content") or ""), {"in": u.get("prompt_tokens"), "out": u.get("completion_tokens")}, route


def _A():
    """maquette_agent.py (unit 57) - as a package module in the container, by path in the offline tests."""
    try:
        from . import maquette_agent as A
    except ImportError:
        import maquette_agent as A
    return A


def propose(message: str, deadline: float) -> tuple[dict, str, str, dict, list]:
    """(the groups' JSON, runtime, route, tokens, what was tried): the model through the gateway, direct by identity as the fallback.
    Unit 57 (production): with MAQUETTE_AGENT_NAME set, Maquette's agent in the staff project first - a time-out or a refusal ends the
    step as before; any other failure, or an answer that is not the JSON asked for, goes on to the gateway. Unset: exactly as before."""
    tried = []
    name = os.environ.get("MAQUETTE_AGENT_NAME", "").strip()
    if name:
        try:
            text, tokens = _A().run(message, deadline)
            return _json(text), f"foundry-agent:{name}", "foundry-agent", tokens, ["foundry-agent: ok"]
        except StepFailed as e:
            if e.kind in ("timeout", "refused"):
                raise
            tried.append(f"foundry-agent: {e.kind}")
        except Exception as e:                                             # anything else: the gateway answers, the page says so
            tried.append(f"foundry-agent: {type(e).__name__}")
    text, tokens, route = ask_model(message, deadline)
    return _json(text), f"model:{deployment()}", route, tokens, tried + [f"{route}: ok"]


# ----------------------------------------------------------------------------- the click
def groups_by_meaning(theme: str, recs: list[dict], period=None, domain=None, lang: str = "fr", budget: float | None = None,
                      destination: str = "eu", today=None) -> dict:
    """One click: candidates by meaning, the model's groups, the rules' cut - within the budget. Never raises: on any failure the
    result says why, and the page keeps v0.3.0's word grouping. Each grouped work carries v0.3.0's feasibility, by the rules."""
    M = _M()
    b = float(budget if budget is not None else budget_s())
    t0 = time.monotonic(); deadline = t0 + b
    out = {"switch": "MAQUETTE_MODEL", "budget_s": b, "version": M.VERSION, "prompt_version": PROMPT_VERSION}
    try:
        cands, source, embed_route = candidates(theme, recs, period, domain, deadline)
        out.update({"candidates": len(cands), "candidates_from": source, "embed_route": embed_route})
        if len(cands) < 2:
            return {**out, "status": "fallback", "kind": "few", "why_not": "fewer than two published works to group", "runtime": "rules",
                    "seconds": round(time.monotonic() - t0, 2)}
        answer, runtime, route, tokens, tried = propose(user_message(theme, lang, cands), deadline)
        if time.monotonic() > deadline:
            raise StepFailed("timeout", "the time budget ran out")
        by_ref = {r["objectId"]: r for r in recs}
        groups, dropped = M.keep_groups(answer, cands, by_ref)
        for g in groups:
            g["rows"] = [{"ref": ref, "title": (by_ref[ref].get("record") or {}).get("title"), "author": (by_ref[ref].get("record") or {}).get("author"),
                          "date": (by_ref[ref].get("record") or {}).get("date"), "feasibility": M.feasibility(by_ref[ref], destination, today)} for ref in g["works"]]
        status = "ok" if groups else "fallback"
        res = {**out, "status": status, "groups": groups, "dropped": dropped, "runtime": runtime, "route": route, "tokens": tokens, "tried": tried,
               "seconds": round(time.monotonic() - t0, 2)}
        if not groups:
            res.update({"kind": "none_kept", "why_not": "no group was left once the rules had checked it"})
        return res
    except StepFailed as e:
        return {**out, "status": "fallback", "kind": e.kind, "why_not": e.reason, "runtime": "rules", "seconds": round(time.monotonic() - t0, 2)}
    except Exception as e:                                                  # never a dead page
        return {**out, "status": "fallback", "kind": "error", "why_not": f"{type(e).__name__}", "runtime": "rules", "seconds": round(time.monotonic() - t0, 2)}


_clock_pool = None


def on_the_clock(theme: str, recs: list[dict], period=None, domain=None, lang: str = "fr", destination: str = "eu") -> dict:
    """The click as the page runs it: groups_by_meaning in a thread the clock holds to the budget (+0.5 s), whatever a connection does."""
    import concurrent.futures
    global _clock_pool
    b = budget_s()
    if _clock_pool is None:
        _clock_pool = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="maquette-model")
    fut = _clock_pool.submit(groups_by_meaning, theme, recs, period, domain, lang, b, destination)
    try:
        return fut.result(timeout=b + 0.5)
    except concurrent.futures.TimeoutError:
        return {"switch": "MAQUETTE_MODEL", "budget_s": b, "status": "fallback", "kind": "timeout", "why_not": f"no answer within {b:g} s",
                "runtime": "rules", "seconds": round(b + 0.5, 2), "prompt_version": PROMPT_VERSION}
