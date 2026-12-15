"""Offline checks for unit 53, part B (Maquette v0.4.0, Workbench v5.42.0, 21 Oct 2026): groups by meaning (switch MAQUETTE_MODEL).
Run from the repo root:  python src\\workbench\\tests\\test_maquette_model.py
No Azure, no network (sockets blocked, loopback aside; every attempt counted). The embeddings, the research index and the model are
stand-ins giving the recorded answers in tests/recorded/maquette_groups.json. The works are the design note's fixture shortlist
(test_maquette.py): Dutch landscape prints - one incomplete provenance, one deposit, one contested, one on loan, one in copyright.

What is pinned: off = v0.3.0 (the same shortlist, no call); on = candidates by meaning (the index's vectors; the embeddings when the
index cannot answer), only published works in the collection, the model's groups cut by the rules (a work not among the candidates,
a repeated work, a field the works do not hold, a quote their records do not hold), feasibility by v0.3.0's rules, the route (the
gateway's staff key, direct by identity as the fallback), the time budget, and every failure leaving the
word grouping with the reason.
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
    raise OSError("network blocked in test_maquette_model.py")


def _blocked(*a, **k):
    ATTEMPTS.append(repr(a[:1])[:60])
    raise OSError("network blocked in test_maquette_model.py")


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

import importlib.util, io, json, os, sys, time, urllib.error   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.join(os.path.dirname(HERE), "app"); REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, APP)
for _k in ("MAQUETTE_MODEL", "MAQUETTE_BUDGET_S", "MAQUETTE_DEPLOYMENT", "MAQUETTE_EMBED_DEPLOYMENT", "APIM_GATEWAY_URL",
           "APIM_SUBSCRIPTION_KEY", "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "AZURE_OPENAI_EMBEDDING_DEPLOYMENT",
           "FOUNDRY_PROJECT_ENDPOINT", "SEARCH_RESEARCH_ENDPOINT", "SEARCH_RESEARCH_INDEX"):
    os.environ.pop(_k, None)
import maquette as M          # noqa: E402
import maquette_model as MM   # noqa: E402
M.TARIFF_FILE = os.path.join(HERE, "no-such-dir", "loan-tariff.json")          # the fictional tariff, whatever the machine holds (G-36)
_spec = importlib.util.spec_from_file_location("_fixture_maquette", os.path.join(HERE, "test_maquette.py"))
FX = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(FX)           # the design note's fixture (its main() does not run)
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


# ----------------------------------------------------------------------------- the stand-in services
CALLS: list[dict] = []
TOKENS: list[str] = []
MODEL_SCRIPT: list = []       # the chat / agent answers in order; an Exception raises; ("sleep", s, answer) waits first
INDEX = {"fail": False}


def fake_post(url, headers, body, timeout):
    CALLS.append({"url": url, "headers": dict(headers), "body": body, "timeout": timeout})
    if "/embeddings" in url:
        texts = body["input"]
        if texts == [THEME]:
            return {"data": [{"index": 0, "embedding": REC["theme_vector"]}]}
        by_text = {MM.work_text(r): REC["work_vectors"].get(r["objectId"], [0, 0, 0, 1]) for r in RECS if "objectId" in r}
        return {"data": [{"index": i, "embedding": by_text.get(t, [0, 0, 0, 1])} for i, t in enumerate(texts)]}
    if "/docs/search" in url:
        if INDEX["fail"]:
            raise urllib.error.HTTPError(url, 403, "Forbidden", {}, io.BytesIO(b""))
        return {"value": REC["index_value"]}
    step = MODEL_SCRIPT.pop(0) if MODEL_SCRIPT else RuntimeError("no recorded answer")
    if isinstance(step, tuple) and step[0] == "sleep":
        time.sleep(step[1]); step = step[2]
    if isinstance(step, BaseException):
        raise step
    return step


def chat(text, finish="stop"):
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}], "usage": {"prompt_tokens": 3100, "completion_tokens": 900}}


MM.post = fake_post
MM.bearer = lambda scope: TOKENS.append(scope) or f"token-{scope}"


def click(answers=(), budget=15.0, env=None, theme=THEME, period=None, domain=None):
    CALLS.clear(); TOKENS.clear(); MODEL_SCRIPT[:] = list(answers)
    saved = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})
    try:
        return MM.groups_by_meaning(theme, RECS, period, domain, "fr", budget, "eu", TODAY)
    finally:
        for k, v in saved.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v


BY_REF = {r["objectId"]: r for r in RECS}

# ============================================================================= 1. off = v0.3.0
_base_spec = None
check("off: MAQUETTE_MODEL unset, '0' or 'off' reads as off", not MM.on() and all((os.environ.__setitem__("MAQUETTE_MODEL", w) or not MM.on()) for w in ("0", "off", "")))
os.environ.pop("MAQUETTE_MODEL", None)
check("v0.4.0's version line, v0.3.0's kept", M.VERSION.startswith("maquette-v0.4.0-2026-10-21") and "v0.3.0 line kept" in open(M.__file__, encoding="utf-8").read())
same = True
for theme in ("paysage vaches", "Berchem", "paysage hollandais", "portrait", "1650", "eau-forte bergers troupeau"):
    a = M.shortlist(theme, RECS, "eu", 12, today=TODAY)
    for row in a:
        if row["feasibility"] != M.feasibility(BY_REF[row["ref"]], "eu", TODAY):
            same = False
    if [r["ref"] for r in a] != [r["ref"] for r in M.group(theme, RECS, 12)]:
        same = False
check("off: the word shortlist is v0.3.0's - group() and feasibility() untouched (six themes)", same)

# ============================================================================= 2. who may be a candidate
el = sorted(r["objectId"] for r in RECS if M.eligible(r))
check("candidates: published works in the collection only - not the work on loan (P6), not the imported record (P8), not practical information",
      el == sorted(["P1", "P2", "P3", "P4", "P5", "P7", "P9", "P10"]), el)
check("candidates: the year and domain boxes apply as in v0.3.0", sorted(r["objectId"] for r in RECS if M.eligible(r, (1940, 1960))) == ["P7"]
      and "P9" in [r["objectId"] for r in RECS if M.eligible(r, None, "peinture")] and "P1" not in [r["objectId"] for r in RECS if M.eligible(r, None, "peinture")])
c = M.candidate(BY_REF["P1"], 0.91)
check("a candidate carries its ref, its catalogue fields and nothing of its rights or provenance", c["ref"] == "P1" and c["title"] == "Paysage avec vaches"
      and not {"rights_decision", "provenance", "status"} & set(c) and c["score"] == 0.91)

# ============================================================================= 3. on: the click
res = click([chat(REC["groups_ok"])])
check("on: groups by meaning - status ok, candidates from the research index's vectors, runtime model:gpt-5.4, direct by identity (no gateway set)",
      res["status"] == "ok" and res["candidates_from"] == "research index vectors" and res["runtime"] == "model:gpt-5.4" and res["route"] == "direct", res.get("why_not"))
check("on: the index's nearest works, cut to the candidates the rules allow (P6 on loan, P8 not published, an unknown ref - out)",
      res["candidates"] == 6)
g = res["groups"]
check("on: two groups kept of four - a work not among the candidates dropped, a group left with one work dropped, an invented group dropped",
      [x["works"] for x in g] == [["P1", "P5", "P2"], ["P3", "P4"]] and res["dropped"]["not_a_candidate"] == 3 and res["dropped"]["too_small"] == 2
      and res["dropped"]["repeated"] == 1)
check("on: the reason kept when its quote is in a work's record («\u00a0vaches au bord d'une rivière\u00a0» is P1's description); the fields named that the works hold",
      "vaches au bord d'une rivière" in g[0]["reason"] and g[0]["fields"] == ["description", "title"] and g[1]["fields"] == ["title", "school"])
check("on: every grouped work carries v0.3.0's feasibility, by the rules (P2 incomplete provenance -> CONDITIONAL; P4 a 1933-1945 gap -> NO; P3 a deposit)",
      all(r["feasibility"] == M.feasibility(BY_REF[r["ref"]], "eu", TODAY) for x in g for r in x["rows"])
      and {r["ref"]: r["feasibility"]["flag"] for x in g for r in x["rows"]}["P4"] == "NO"
      and "deposit" in [z["code"] for z in {r["ref"]: r for x in g for r in x["rows"]}["P3"]["feasibility"]["reasons"]])
calls = {("emb" if "/embeddings" in x["url"] else "idx" if "/docs/search" in x["url"] else "chat"): x for x in CALLS}
check("on: the theme embedded once with the index's dimensions (3,072), the index asked for its 60 nearest by contentVector, by identity",
      calls["emb"]["body"] == {"input": [THEME], "dimensions": 3072} and calls["idx"]["url"].startswith("https://srch-museum-researcher-frc.search.windows.net/indexes/museum-research/docs/search?api-version=2024-07-01")
      and calls["idx"]["body"]["vectorQueries"][0] == {"kind": "vector", "vector": REC["theme_vector"], "fields": "contentVector", "k": 60}
      and calls["idx"]["headers"] == {"Authorization": "Bearer token-search"})
msg = json.loads(calls["chat"]["body"]["messages"][1]["content"])
check("on: the model reads the theme, the language and the candidates - never their rights, provenance or a score - JSON out",
      msg["THEME"] == THEME and msg["LANGUAGE"] == "French" and [x["ref"] for x in msg["CANDIDATES"]] == ["P1", "P2", "P5", "P3", "P4", "P9"]
      and not any("score" in x or "status" in x for x in msg["CANDIDATES"]) and calls["chat"]["body"]["response_format"] == {"type": "json_object"}
      and calls["chat"]["body"]["messages"][0]["content"] == MM.INSTRUCTIONS)
check("on: the result says its time, its tokens and its prompt's version", res["seconds"] < 5 and res["tokens"] == {"in": 3100, "out": 900}
      and res["prompt_version"] == MM.PROMPT_VERSION)
res = click([chat(REC["groups_quote_not_held"])])
check("a quote the records do not hold (« moulin à vent »): the reason is withheld and counted; the group and its works stay",
      res["status"] == "ok" and res["groups"][0]["reason"] == "" and res["dropped"]["quote_not_found"] == 1 and res["groups"][0]["works"] == ["P1", "P2"])

# ============================================================================= 4. the routes
GW = {"APIM_GATEWAY_URL": "https://apim.example.invalid", "APIM_SUBSCRIPTION_KEY": "k-staff"}
res = click([chat(REC["groups_ok"])], env=GW)
emb = [x for x in CALLS if "/embeddings" in x["url"]][0]; ch = [x for x in CALLS if "/chat/completions" in x["url"]][0]
check("gateway set: the embedding and the model through {gateway}/models with the staff key; the index still by identity",
      emb["url"].startswith("https://apim.example.invalid/models/openai/deployments/text-embedding-3-large/embeddings") and emb["headers"] == {"api-key": "k-staff"}
      and ch["url"].startswith("https://apim.example.invalid/models/openai/deployments/gpt-5.4/chat/completions") and res["route"] == "gateway" and TOKENS == ["search"])
res = click([urllib.error.HTTPError("x", 503, "busy", {}, io.BytesIO(b"")), chat(REC["groups_ok"])], env=GW)
check("the gateway failing on the model call: direct by identity answers", res["status"] == "ok" and res["route"] == "direct")
check("no Foundry agent: every model call is a chat completion through the gateway or by identity (13:23, 'Through the gateway')",
      not any("/responses" in x["url"] or "ai.azure.com" in json.dumps(x["headers"]) for x in CALLS) and "foundry" not in MM.SCOPES)
INDEX["fail"] = True
res = click([chat(REC["groups_ok"])])
INDEX["fail"] = False
check("the index not answering (403): the eligible works embedded instead - candidates from the embeddings, the same rules after",
      res["status"] == "ok" and res["candidates_from"] == "embeddings" and res["candidates"] == 8
      and all(w in [c for c in BY_REF if M.eligible(BY_REF[c])] for x in res["groups"] for w in x["works"]))
n_before = len(MM._work_vectors)
res = click([chat(REC["groups_ok"])]); INDEX["fail"] = True; res2 = click([chat(REC["groups_ok"])]); INDEX["fail"] = False
check("the works' embeddings are kept per replica: a second click embeds the theme only", n_before == 8 and len([x for x in CALLS if "/embeddings" in x["url"]]) == 1)

# ============================================================================= 5. every failure: the word grouping, with the reason
res = click([urllib.error.HTTPError("x", 400, "filtered", {}, io.BytesIO(b'{"error": {"code": "content_filter"}}'))])
check("a refusal: fallback, kind 'refused', runtime 'rules'", res["status"] == "fallback" and res["kind"] == "refused" and res["runtime"] == "rules")
res = click([chat("Here are some ideas: landscapes and cows.")])
check("an answer that is not the JSON asked for: fallback, kind 'malformed'", res["status"] == "fallback" and res["kind"] == "malformed")
res = click([chat('{"groups": [{"title": "x", "works": ["Q1", "Q2"]}]}')])
check("no group left once the rules checked it: fallback, kind 'none_kept' (never an empty block)", res["status"] == "fallback" and res["kind"] == "none_kept")
res = click([], theme="zzz", domain="numismatique")
check("fewer than two works to group (a filter that leaves none): fallback, kind 'few', no model call",
      res["status"] == "fallback" and res["kind"] == "few" and not any("/chat/" in x["url"] for x in CALLS))
t = time.monotonic()
res = click([("sleep", 2.5, chat(REC["groups_ok"]))], budget=1.0)
check("the budget (15 s live; 1 s here): a slow model -> fallback, kind 'timeout'", res["status"] == "fallback" and res["kind"] == "timeout", res)
time.sleep(1.6)
os.environ["MAQUETTE_BUDGET_S"] = "3"
MODEL_SCRIPT[:] = [("sleep", 6.0, chat(REC["groups_ok"]))]; CALLS.clear()
t = time.monotonic(); res = MM.on_the_clock(THEME, RECS, None, None, "fr", "eu"); took = time.monotonic() - t
os.environ.pop("MAQUETTE_BUDGET_S", None)
check("the click as the page runs it: the clock holds the budget whatever the connection does (3 s + 0.5; never the model's 6 s)", res["status"] == "fallback" and res["kind"] == "timeout" and took < 5.0, round(took, 2))
check("MAQUETTE_BUDGET_S is read with bounds (3 to 60 s; 15 by default)", MM.budget_s() == 15.0 and (os.environ.__setitem__("MAQUETTE_BUDGET_S", "999") or MM.budget_s() == 60.0)
      and (os.environ.__setitem__("MAQUETTE_BUDGET_S", "x") or MM.budget_s() == 15.0))
os.environ.pop("MAQUETTE_BUDGET_S", None)

# ============================================================================= 6. a group taken to the dossier - the rules' rows
rows = M.rows_for_refs(["P1", "P5", "P2", "P6", "INFO-0001", "P1", "NOPE"], RECS, "eu", TODAY)
check("a group taken to the dossier: its works in order, each once; practical information, a work out on loan and an unknown ref left out (as v0.3.0's shortlist leaves them)",
      [r["ref"] for r in rows] == ["P1", "P5", "P2"] and all(r["why"] == [("group", "Maquette")] for r in rows))
check("... each row's feasibility is v0.3.0's, by the rules", all(r["feasibility"] == M.feasibility(BY_REF[r["ref"]], "eu", TODAY) for r in rows))
check("... and the dossier prices them as it prices the shortlist", M.dossier(rows, BY_REF, "eu", {})["travelling"] == sum(1 for r in rows if r["feasibility"]["flag"] != "NO"))
check("?works= is read as refs, at most 50", M.parse_refs(" P1, P5 ,,P2 ") == ["P1", "P5", "P2"] and len(M.parse_refs(",".join(f"X{i}" for i in range(80)))) == 50)

# ============================================================================= 7. the design note's fixture shortlist, switch off and on
off_rows = M.shortlist("paysage vaches bergers", RECS, "eu", 12, today=TODAY)
res = click([chat(REC["groups_ok"])])
on_flags = {r["ref"]: r["feasibility"]["flag"] for x in res["groups"] for r in x["rows"]}
off_flags = {r["ref"]: r["feasibility"]["flag"] for r in off_rows}
check("the fixture shortlist, off: P1-P5 found by words, condition unknown on every row", {"P1", "P2", "P3", "P4", "P5"} <= set(off_flags)
      and all("condition_unknown" in [z["code"] for z in r["feasibility"]["reasons"]] for r in off_rows))
check("the fixture shortlist, on: every work in both lists has the same flag - the rules decide, not the model",
      all(on_flags[k] == off_flags[k] for k in set(on_flags) & set(off_flags)) and len(set(on_flags) & set(off_flags)) >= 4)

print(f"network attempts: {len(ATTEMPTS)}")
check("no network attempt", ATTEMPTS == [])
print(f"{passed} ok, {len(failures)} failed")
sys.exit(1 if failures else 0)
