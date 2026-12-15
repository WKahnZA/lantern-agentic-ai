"""Offline checks for unit 53, part A (agent host v0.8.1, 21 Oct 2026): Loupe adds the judge (switch LOUPE_JUDGE).
Run: python src/agents/tests/test_loupe_judge.py
No Azure, no store, no network: sockets are blocked (loopback aside) and every attempt is counted; the model is a stand-in that
gives the recorded answers in tests/recorded/model_steps.json (the judge's JSON shape, as eval/judge_folio.py reads it). Unit 53's brief
as changed at 13:27: Cachet's part dropped (Cachet stays the rights engine, rules only - nothing of it is built); the judge's rule for
inscriptions added (an inscription read on the photograph is "cannot tell", never the photograph_claim failure). Follow-up 53b (host
v0.8.2 16:51): the marks are written as soon as the judge answers - right after Cachet, before Trace - and the judge's own time
is recorded apart from the time until its marks were written (section 7).

What is pinned: off = v0.7.6 exactly (one check, the same keys, no model call, the same pass); on = the judge after the proposal is
written, a judge "no" adds a flag and never removes one, its mark beside each field, the route through the gateway (direct by
identity as the fallback), and every way the model can fail - error, refusal, nonsense, time-out - leaving the rules' check standing
with the reason said. The allow-list does not change.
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
    raise OSError("network blocked in test_loupe_judge.py")


def _blocked(*a, **k):
    ATTEMPTS.append(repr(a[:1])[:60])
    raise OSError("network blocked in test_loupe_judge.py")


def _socketpair(*a, **k):  # Windows: asyncio's loopback pair goes through connect
    socket.socket.connect = _real_connect
    try:
        return _real_socketpair(*a, **k)
    finally:
        socket.socket.connect = _guard


socket.socket.connect = _guard
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
socket.socketpair = _socketpair

import json, os, sys, time, urllib.error, io   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(AGENTS))
for _p in (AGENTS, os.path.join(REPO, "data")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
for _k in ("LOUPE_JUDGE", "LOUPE_JUDGE_DEPLOYMENT", "APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY", "TRACE_ENABLED", "TRACE_SOURCES",
           "FOLIO_READ_IMAGES", "FOLIO_AGENT_NAME", "FOLIO_AGENT_ID", "FOUNDRY_PROJECT_ENDPOINT", "LICENSING_ENABLED", "AZURE_OPENAI_ENDPOINT",
           "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "AZURE_OPENAI_API_VERSION", "APPLICATIONINSIGHTS_CONNECTION_STRING", "SEARCH_RESEARCH_ENDPOINT"):
    os.environ.pop(_k, None)
for _m in ("azure.search.documents", "azure.ai.projects"):
    sys.modules[_m] = None

import host, judge_core as jc, model_route as mr   # noqa: E402

RECORDED = json.load(open(os.path.join(HERE, "recorded", "model_steps.json"), encoding="utf-8"))
failures: list[str] = []
passed = 0


def check(name, cond):
    global passed
    print(("ok   " if cond else "FAIL ") + name)
    if cond:
        passed += 1
    else:
        failures.append(name)


class FakeContainer:
    def __init__(self):
        self.items = []
    def create_item(self, ev):
        self.items.append(ev)
    def query_items(self, q, **kw):
        return []


# ----------------------------------------------------------------------------- the stand-in model (recorded answers)
CALLS: list[dict] = []
BEARERS: list[int] = []
SCRIPT: list = []           # what each call does, in order: a dict (a chat completion), an Exception, or ("sleep", s, answer)


def fake_post(url, headers, body, timeout):
    CALLS.append({"url": url, "headers": dict(headers), "body": body, "timeout": timeout})
    step = SCRIPT.pop(0) if SCRIPT else {"error": "no recorded answer"}
    if isinstance(step, tuple) and step[0] == "sleep":
        time.sleep(step[1]); step = step[2]
    if isinstance(step, BaseException):
        raise step
    return step


def completion(text, finish="stop", usage=(2900, 700)):
    return {"choices": [{"message": {"content": text}, "finish_reason": finish}], "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}


def http_error(code, body=""):
    return urllib.error.HTTPError("https://x.invalid", code, "error", {}, io.BytesIO(body.encode("utf-8")))


mr.post = fake_post
mr.bearer = lambda: BEARERS.append(1) or "token-for-tests"

# ----------------------------------------------------------------------------- a proposal as Folio v0.9.0 writes it
REF = "M1111160020167"
IMPORTED = {"seq": 2, "type": "MetadataImported", "objectId": REF, "payload": {"record": {
    "title": "La Vache qui s'abreuve (Hollstein 1)", "author": "Berchem Nicolaes Pietersz (1620-1683)", "date": "1650",
    "technique": "eau-forte", "domain": "estampe", "description": "Une vache s'abreuve au bord d'une rivière ; paysage pastoral.", "has_image": True}}}
PROPOSAL = {
    "title_display": {"value": "La Vache qui s'abreuve", "confidence": 0.95, "source_fields": ["title"], "rationale_en": "the record's title"},
    "author_display": {"value": "Berchem, Nicolaes Pietersz (1620-1683)", "confidence": 0.9, "source_fields": ["author", "authority"]},
    "date_normalised": {"value": "1650", "confidence": 0.8, "source_fields": ["date"]},
    "technique": {"value": "eau-forte", "confidence": 0.9, "source_fields": ["technique"]},
    "dimensions": {"value": None, "gap": True, "gap_en": "no dimension in the record or the national catalogue"},
    "description": {"value": "Une vache s'abreuve au bord d'une rivière, sous un ciel d'orage, près d'un moulin.", "confidence": 0.7, "source_fields": ["description"]},
    "keywords": {"value": ["vache", "paysage", "rivière"], "confidence": 0.7, "source_fields": ["description"]},
}
TOOLS_USED = [{"tool": "lookup_authority", "by": "pre", "en": "Berchem, Nicolaes Pietersz (1620-1683) - 1 entry"},
              {"tool": "search_national_catalogue", "by": "pre", "en": "no record found under this title"}]


def requested(seq=3):
    return {"seq": seq, "type": "AssistantsRequested", "objectId": REF, "payload": {}}


def stub_folio(payload_extra=None):
    def run_folio(c, ref, events):
        p = {"proposal": json.loads(json.dumps(PROPOSAL)), "data_quality_flags": [], "tools_used": TOOLS_USED, "image_seen": None,
             "promptVersion": "folio-v0.9.0-2026-10-20", "model": "gpt-5.4", "runtime": "direct"}
        p.update(payload_extra or {})
        return host.write_agent_event(c, ref, events, "MetadataProposed", {"type": "agent", "id": "folio"}, p, agent={"name": "Folio"})
    return run_folio


def run_pass(extra_events=(), proposal_extra=None, env=None):
    """One pass of the host (process) over REF with Folio and Cachet standing in; returns (events written, the log lines)."""
    c = FakeContainer()
    base = [dict(IMPORTED), *[dict(e) for e in extra_events], requested(10)]
    host.events_for = lambda container, ref: [dict(e) for e in base]
    host.run_folio = stub_folio(proposal_extra)
    host.run_cachet = lambda container, ref, events: host.write_agent_event(container, ref, events, "RightsDetermined", {"type": "agent", "id": "cachet"},
                                                                            {"rights_status": "PUBLIC_DOMAIN", "rule": "R4"})
    host.TRACE_ENABLED = False
    saved = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})
    out = io.StringIO(); so = sys.stdout; sys.stdout = out
    try:
        host.process(c, REF, quiet=False)
    finally:
        sys.stdout = so
        for k, v in saved.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
    return c.items, out.getvalue().splitlines()


def checks_of(items):
    return [e for e in items if e["type"] == "ProposalChecked"]


ON = {"LOUPE_JUDGE": "1"}

# ============================================================================= 1. off = v0.7.6
CALLS.clear(); SCRIPT[:] = []
items, lines = run_pass()
chks = checks_of(items)
check("off: one check per proposal, as v0.7.6", len(chks) == 1)
check("off: the check's payload has v0.7.6's keys exactly (no 'judge')", set(chks[0]["payload"]) == {"checked_seq", "verdict", "flags", "checker", "via", "note"})
check("off: the pass is v0.7.6's - Folio, Loupe, Cachet, then AssistantsCompleted ran [folio, loupe, cachet]",
      [e["type"] for e in items] == ["MetadataProposed", "ProposalChecked", "RightsDetermined", "AssistantsCompleted"]
      and items[-1]["payload"]["ran"] == ["folio", "loupe", "cachet"] and "judge_s" not in items[-1]["payload"]["timings_s"])
check("off: no model call, no token asked for", CALLS == [] and BEARERS == [])
check("off: no judge line in the log", not any(l.strip().startswith("Judge") for l in lines))
check("off: LOUPE_JUDGE unset, '0', 'off' or 'no' all read as off", not host.loupe_judge_on() and all(
    (os.environ.__setitem__("LOUPE_JUDGE", w) or not host.loupe_judge_on()) for w in ("0", "off", "no", "")))
os.environ.pop("LOUPE_JUDGE", None)
check("the allow-list is v0.7.6's, unchanged", host.AGENT_MAY_WRITE == ("MetadataProposed", "ProposalChecked", "RightsDetermined", "AssistantsCompleted",
                                                                      "ProvenanceAssessed", "ProvenanceDeferred", "LicenceAssessed", "LicenceIssued", "LicenceRevoked"))
check('HOST_VERSION is host-v0.8.1 - or a later host that keeps its line',
      host.HOST_VERSION.startswith("host-v0.8.1-2026-10-21") or (host.HOST_VERSION.startswith("host-v0.8.") and
      '# v0.8.1 line kept: HOST_VERSION = "host-v0.8.1-2026-10-21"' in open(host.__file__, encoding="utf-8").read()))

# ============================================================================= 2. on: the judge reads after the proposal is written
CALLS.clear(); BEARERS.clear(); SCRIPT[:] = [completion(RECORDED["loupe_judge"]["one_embellished"])]
items, lines = run_pass(env=ON)
chks = checks_of(items)
order = [e["type"] for e in items]
check("on: the proposal first, then the rules' check, Cachet, the judge's check, then the pass completes",
      order == ["MetadataProposed", "ProposalChecked", "RightsDetermined", "ProposalChecked", "AssistantsCompleted"])
first, second = chks
check("on: the rules' check says the judge is reading ('being checked' on the page) - its flags and verdict are the rules' own",
      first["payload"]["judge"] == {"status": "running", "budget_s": 45.0, "switch": "LOUPE_JUDGE"} and first["payload"]["checker"] == "loupe-v0.1-deterministic")
j = second["payload"]["judge"]
check("on: the judge's check - done, runtime model:gpt-5.4, direct by identity (no gateway set), its tokens recorded",
      j["status"] == "done" and j["runtime"] == "model:gpt-5.4" and j["route"] == "direct" and j["tokens"] == {"in": 2900, "out": 700} and BEARERS)
check("on: the judge's check revises the rules' one (same proposal, revises_seq), keeps the rules' verdict beside its own",
      second["payload"]["checked_seq"] == first["payload"]["checked_seq"] and second["payload"]["revises_seq"] == first["seq"]
      and second["payload"]["rules_verdict"] == first["payload"]["verdict"])
check("on: one judge 'no' (the description embellished) -> one flag added, by the judge, both languages; verdict needs attention",
      [f["code"] for f in second["payload"]["flags"]] == [f["code"] for f in first["payload"]["flags"]] + ["judge_embellished"]
      and second["payload"]["flags"][-1]["field"] == "description" and second["payload"]["flags"][-1]["by"] == "judge"
      and second["payload"]["flags"][-1]["fr"] and second["payload"]["flags"][-1]["en"] and second["payload"]["verdict"] == "needs_attention")
m = j["marks"]
check("on: a mark beside each field the proposal holds - yes, no, cannot tell; a gap judged sound is a yes",
      set(m) == set(PROPOSAL) and m["title_display"]["mark"] == "yes" and m["description"]["mark"] == "no" and m["description"]["failure_mode"] == "embellished"
      and m["author_display"]["mark"] == "cannot_tell" and m["dimensions"]["mark"] == "yes" and j["counts"]["no"] == 1)
check("on: the pass says the judge ran, with its time; Folio's time is measured before the judge starts",
      items[-1]["payload"]["ran"] == ["folio", "loupe", "cachet", "judge"] and isinstance(items[-1]["payload"]["timings_s"].get("judge_s"), float)
      and list(items[-1]["payload"]["timings_s"])[0] == "folio_s")
body = CALLS[0]["body"]; user = json.loads(body["messages"][1]["content"])
check("on: the judge gets the F-15 prompt and JSON - EVIDENCE (the record Folio read, its lookups, its sources) and FIELDS",
      body["messages"][0]["content"] == jc.SYSTEM and set(user) == {"EVIDENCE", "FIELDS"} and user["EVIDENCE"]["record"]["title"] == IMPORTED["payload"]["record"]["title"]
      and [f["field"] for f in user["FIELDS"]] == [f for f in jc.FIELDS if f in PROPOSAL] and "authority" in user["EVIDENCE"]["sources_available"]
      and "national_catalogue" not in user["EVIDENCE"]["sources_available"] and user["EVIDENCE"]["a_photograph_may_give"] == ["inscription"])
check("on: JSON answers only, the F-15 room for the answer (90 a field + 800)", body["response_format"] == {"type": "json_object"}
      and body["max_completion_tokens"] == 90 * len(PROPOSAL) + 800)
check("on: the log says what the judge found", any(l.strip().startswith("Judge") and "verdict needs_attention" in l and "runtime model:gpt-5.4" in l for l in lines))

# a judge "no" adds a flag; a judge "yes" never removes one
CALLS.clear(); SCRIPT[:] = [completion(RECORDED["loupe_judge"]["all_yes"])]
items, _ = run_pass(env=ON, proposal_extra={"proposal": {**json.loads(json.dumps(PROPOSAL)), "keywords": {"value": ["vache"], "confidence": 0.7, "source_fields": []}}})
a, b = checks_of(items)
check("a judge 'yes' never removes a rules flag: 'no source' stays, the verdict stays needs attention",
      [f["code"] for f in b["payload"]["flags"]] == [f["code"] for f in a["payload"]["flags"]] and "no_source" in [f["code"] for f in b["payload"]["flags"]]
      and b["payload"]["verdict"] == a["payload"]["verdict"] == "needs_attention" and b["payload"]["judge"]["status"] == "done")

# the record Folio read: the corrected one when a curator corrected it
corr = {"seq": 5, "type": "RecordValidated", "objectId": REF, "payload": {"record_after": {**IMPORTED["payload"]["record"], "title": "La Vache (corrigé)"}}}
CALLS.clear(); SCRIPT[:] = [completion(RECORDED["loupe_judge"]["all_yes"])]
run_pass(extra_events=[corr], env=ON)
check("the judge reads the record as a curator corrected it (the notice Folio read)",
      json.loads(CALLS[0]["body"]["messages"][1]["content"])["EVIDENCE"]["record"]["title"] == "La Vache (corrigé)")
CALLS.clear(); SCRIPT[:] = [completion(RECORDED["loupe_judge"]["all_yes"])]
run_pass(env=ON, proposal_extra={"image_seen": {"en": "a cow", "fr": "une vache"}})
check("a photograph read by Folio is among the sources the judge is told of (the judge never sees it)",
      "photograph" in json.loads(CALLS[0]["body"]["messages"][1]["content"])["EVIDENCE"]["sources_available"]
      and json.loads(CALLS[0]["body"]["messages"][1]["content"])["EVIDENCE"]["photograph_sent"] is True)

# ============================================================================= 3. the route: the gateway's staff key, direct by identity as the fallback
GW = {"LOUPE_JUDGE": "1", "APIM_GATEWAY_URL": "https://apim.example.invalid", "APIM_SUBSCRIPTION_KEY": "k-staff"}
CALLS.clear(); BEARERS.clear(); SCRIPT[:] = [completion(RECORDED["loupe_judge"]["all_yes"])]
items, _ = run_pass(env=GW)
check("gateway set: the call goes to {gateway}/models/openai/deployments/gpt-5.4/chat/completions with the staff key, no identity token",
      CALLS[0]["url"].startswith("https://apim.example.invalid/models/openai/deployments/gpt-5.4/chat/completions?api-version=")
      and CALLS[0]["headers"] == {"api-key": "k-staff"} and BEARERS == [] and checks_of(items)[1]["payload"]["judge"]["route"] == "gateway")
CALLS.clear(); BEARERS.clear(); SCRIPT[:] = [http_error(503), completion(RECORDED["loupe_judge"]["all_yes"])]
items, _ = run_pass(env=GW)
j = checks_of(items)[1]["payload"]["judge"]
check("the gateway failing (503): direct by identity answers - the check says so",
      len(CALLS) == 2 and CALLS[1]["url"].startswith("https://aif-museum-demo.openai.azure.com/openai/deployments/gpt-5.4/")
      and CALLS[1]["headers"] == {"Authorization": "Bearer token-for-tests"} and j["status"] == "done" and j["route"] == "direct")
CALLS.clear(); SCRIPT[:] = [completion(RECORDED["loupe_judge"]["all_yes"])]
os.environ["LOUPE_JUDGE_DEPLOYMENT"] = "gpt-5.4-mini"
items, _ = run_pass(env=GW)
os.environ.pop("LOUPE_JUDGE_DEPLOYMENT", None)
check("LOUPE_JUDGE_DEPLOYMENT names another deployment; the runtime says which", "/deployments/gpt-5.4-mini/" in CALLS[0]["url"]
      and checks_of(items)[1]["payload"]["judge"]["runtime"] == "model:gpt-5.4-mini")

# ============================================================================= 4. every failure leaves the rules' check standing, with the reason
def judged_failure(script, env=ON):
    CALLS.clear(); SCRIPT[:] = list(script)
    items, lines = run_pass(env=env)
    a, b = checks_of(items)
    return a, b, lines, items


a, b, lines, items = judged_failure([http_error(500)])
check("a model error: the judge did not run - runtime 'rules', the reason said, the rules' flags and verdict unchanged",
      b["payload"]["judge"]["status"] == "did_not_run" and b["payload"]["judge"]["runtime"] == "rules" and "HTTP 500" in b["payload"]["judge"]["why_not"]
      and b["payload"]["flags"] == a["payload"]["flags"] and b["payload"]["verdict"] == a["payload"]["verdict"] and b["agent"]["model"] == "rules"
      and "judge" not in items[-1]["payload"]["ran"])
check("... the log says it plainly", any("did not run" in l and "the rules' verdict stands" in l for l in lines))
a, b, _, _ = judged_failure([http_error(400, '{"error": {"code": "content_filter", "innererror": {"code": "ResponsibleAIPolicyViolation"}}}')])
check("a refusal (content filter): did not run, kind 'refused' - never retried on another route", b["payload"]["judge"]["kind"] == "refused" and len(CALLS) == 1)
a, b, _, _ = judged_failure([completion("I cannot help with that.")])
check("an answer that is not the JSON asked for: no verdict for any field - did not run, kind 'no_verdict', nothing guessed",
      b["payload"]["judge"]["status"] == "did_not_run" and b["payload"]["judge"]["kind"] == "no_verdict" and b["payload"]["flags"] == a["payload"]["flags"])
a, b, _, _ = judged_failure([completion("", finish="content_filter")])
check("an empty answer stopped by the filter: did not run, kind 'refused'", b["payload"]["judge"]["kind"] == "refused")
a, b, _, _ = judged_failure([completion(RECORDED["loupe_judge"]["odd_words"])])
check("answers outside the fixed words become 'no_verdict' (counted); a 'no' among them still adds its flag",
      b["payload"]["judge"]["status"] == "done" and b["payload"]["judge"]["counts"]["no_verdict"] >= 1
      and [f["code"] for f in b["payload"]["flags"] if f.get("by") == "judge"] == ["judge_unsupported_value"])

# the time budget: 45 s live; here 1 s, and a model that takes 3 s
host.LOUPE_JUDGE_BUDGET_S = 1.0
t = time.monotonic()
a, b, lines, items = judged_failure([("sleep", 3.0, completion(RECORDED["loupe_judge"]["all_yes"]))])
took = time.monotonic() - t
host.LOUPE_JUDGE_BUDGET_S = 45.0
check("the judge's time budget holds: a slow model is left after the budget - did not run (time-out), the rules' check stands",
      b["payload"]["judge"]["status"] == "did_not_run" and b["payload"]["judge"]["kind"] in ("timeout",) and b["payload"]["judge"]["seconds"] < 2.0
      and b["payload"]["verdict"] == a["payload"]["verdict"])
check("... and the pass waits at most the budget, not the model's 3 s", took < 2.8 and items[-1]["type"] == "AssistantsCompleted")
time.sleep(2.3)                                                  # let the slow stand-in finish before the next check reuses the script

# the judge could not start (a proposal with no field): did not run, said
CALLS.clear(); SCRIPT[:] = []
items, _ = run_pass(env=ON, proposal_extra={"proposal": {}})
b = checks_of(items)[-1]
check("a proposal with no field to judge: no model call; the second check says why", CALLS == [] and b["payload"]["judge"]["status"] == "did_not_run"
      and "no field" in b["payload"]["judge"]["why_not"])

# ============================================================================= 4b. the judge's rule for inscriptions (brief, 21 Oct 12:54)
PHOTO_INSCRIPTION = {"value": "« B. » en bas à gauche, à la plume", "readings": [{"text": "B.", "place": "en bas à gauche"}], "source_fields": ["photograph"],
                     "read_from": "photograph", "to_confirm": True, "uncertain": 0, "confidence": 0.5}
DESC_FROM_PHOTO = {"value": "Une vache brune sous un ciel clair.", "confidence": 0.6, "source_fields": ["photograph"]}
CALLS.clear(); SCRIPT[:] = [completion(RECORDED["loupe_judge"]["photo_claims"])]
items, _ = run_pass(env=ON, proposal_extra={"proposal": {**json.loads(json.dumps(PROPOSAL)), "inscription": PHOTO_INSCRIPTION, "description": DESC_FROM_PHOTO},
                                            "image_seen": {"en": "a cow", "fr": "une vache"}})
b = checks_of(items)[-1]; m = b["payload"]["judge"]["marks"]
check("an inscription read on the photograph (« lue sur la photographie, à confirmer »): 'cannot tell: the photograph, to confirm' - never the photograph_claim failure, no judge flag (the rules' own stay)",
      m["inscription"]["mark"] == "cannot_tell" and m["inscription"]["failure_mode"] is None and m["inscription"]["why"] == "the photograph, to confirm"
      and m["inscription"].get("photo") is True and m["inscription"]["judge_said"]["failure_mode"] == "photograph_claim"
      and "inscription" not in [f["field"] for f in b["payload"]["flags"] if f.get("by") == "judge"])
check("any other field resting on the photograph stays a failure: the description's photograph_claim adds its flag",
      m["description"]["mark"] == "no" and m["description"]["failure_mode"] == "photograph_claim" and "judge_photograph_claim" in [f["code"] for f in b["payload"]["flags"]])
_ins = {"inscription": {"faithful": "no", "cited": "no", "gap_reason": "n/a", "failure_mode": "photograph_claim", "why": "x"}}
check("the rule reads Folio's own mark: an inscription NOT marked to confirm (from the record) keeps the judge's verdict",
      jc.inscription_rule({"inscription": {"value": "B.", "source_fields": ["inscription"]}}, _ins) == _ins
      and jc.inscription_rule({"inscription": PHOTO_INSCRIPTION}, _ins)["inscription"]["faithful"] == "cannot_tell")
check("the evaluation's verdicts keep their five keys (no 'judge_said' there); Loupe keeps what the judge first said",
      set(jc.inscription_rule({"inscription": PHOTO_INSCRIPTION}, _ins)["inscription"]) == {"faithful", "cited", "gap_reason", "failure_mode", "why"}
      and "judge_said" in jc.inscription_rule({"inscription": PHOTO_INSCRIPTION}, _ins, keep_said=True)["inscription"])
try:
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location("_jf_for_rule", os.path.join(REPO, "eval", "judge_folio.py"))
    _jf = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_jf)
    _item = {"model": "gpt-5.4", "ref": "R1", "kind": "x", "file": "f", "proposal": {"inscription": PHOTO_INSCRIPTION}, "rules": {}, "notice": {},
             "sources_available": ["photograph"], "tools_used": [], "image_sent": True, "photo_fields": ["inscription"]}
    _res, _ = _jf.run_judge([_item], lambda it: (dict(_ins), {"in": 1, "out": 1}), 1.0, None)
    _ok = _res[0]["verdicts"]["inscription"]["faithful"] == "cannot_tell" and _res[0]["verdicts"]["inscription"]["failure_mode"] is None \
        and _jf.VERSION.startswith("judge-folio-v1.1-2026-10-21")
except Exception as _ex:
    print("  (eval/judge_folio.py:", type(_ex).__name__, str(_ex)[:120], ")"); _ok = False
check("eval/judge_folio.py v1.1 applies the same rule to every judged proposal (its options and output format unchanged)", _ok)

# ============================================================================= 5. the shared core (judge_core) - the page's marks
check("judge_core keeps the F-15 judge word for word: its failure modes, its fixed answers", list(jc.FAILURE_MODES)[:3] == ["unsupported_value", "embellished", "wrong_source_cited"]
      and jc.FAITHFUL == ("yes", "no", "cannot_tell", "n/a") and jc.GAP == ("sound", "unsound", "n/a") and "cannot see the photograph" in jc.SYSTEM)
check("every failure mode has its French words", set(jc.FAILURE_MODES_FR) == set(jc.FAILURE_MODES))
cases = [({"faithful": "yes", "cited": "yes"}, False, "yes"), ({"faithful": "no", "cited": "no"}, False, "no"), ({"faithful": "yes", "cited": "no"}, False, "no"),
         ({"faithful": "cannot_tell", "cited": "cannot_tell"}, False, "cannot_tell"), ({"faithful": "no_verdict", "cited": "yes"}, False, "no_verdict"),
         ({"gap_reason": "sound"}, True, "yes"), ({"gap_reason": "unsound"}, True, "no"), ({"gap_reason": "no_verdict"}, True, "no_verdict")]
check("the mark per field: yes · no · cannot tell · no verdict (8 cases)", all(jc.mark(v, g) == want for v, g, want in cases))
try:
    sys.path.insert(0, os.path.join(REPO, "eval"))
    import golden_set_run as gsr
    same = tuple(gsr.FIELD_RULES) == jc.FIELDS and gsr.photo_fields("folio-v0.9.0-2026-10-20") == jc.photo_fields("folio-v0.9.0-2026-10-20") \
        and gsr.photo_fields("folio-v0.8.1-2026-10-16") == jc.photo_fields("folio-v0.8.1-2026-10-16")
except Exception as ex:
    same = False
check("Folio's eleven fields and what a photograph may give are the M2 runner's own", same)

# ============================================================================= 6. the host image carries the new modules
_docker = open(os.path.join(AGENTS, "Dockerfile"), encoding="utf-8").read()
_host_src = open(host.__file__, encoding="utf-8").read()
import re as _re
_local = {m for m in _re.findall(r"\bimport ([a-z_]+(?:, [a-z_]+)*)", _host_src) for m in m.split(", ")} | set(_re.findall(r"\bfrom ([a-z_]+) import", _host_src))
_local = sorted(m for m in _local if os.path.exists(os.path.join(AGENTS, m + ".py")))
_missing = [m for m in _local if f"src/agents/{m}.py" not in _docker and m != "load_events"]
check("every module of src/agents the host imports is copied into its image - judge_core and model_route among them", not _missing
      and {"judge_core", "model_route"} <= set(_local))
if _missing:
    print("  missing from the image:", _missing)

# ============================================================================= 7. 53b (host v0.8.2): the marks as soon as the judge answers, before Trace
# Measured live on 21 Oct (16:48-16:51): the judge's lines read 9.62 s, 31.72 s and 62.08 s - its marks waited for Trace's research.
STAMPS: list = []                       # (what, time.monotonic()) in the order the events reach the store


class StampedContainer(FakeContainer):
    def create_item(self, ev):
        STAMPS.append((ev["type"], time.monotonic())); super().create_item(ev)


def pass_with_trace(trace_s=0.0, cachet_s=0.0, env=None, budget=None, answers=()):
    """One pass with Trace on (a stand-in that takes trace_s seconds and writes its ProvenanceAssessed) and Cachet taking cachet_s."""
    STAMPS.clear(); CALLS.clear(); SCRIPT[:] = list(answers)
    c = StampedContainer()
    base = [dict(IMPORTED), requested(10)]
    host.events_for = lambda container, ref: [dict(e) for e in base]
    host.run_folio = stub_folio()
    def cachet(container, ref, events):
        time.sleep(cachet_s)
        return host.write_agent_event(container, ref, events, "RightsDetermined", {"type": "agent", "id": "cachet"}, {"rights_status": "PUBLIC_DOMAIN", "rule": "R4"})
    def trace(container, ref, events, folio_event=None):
        STAMPS.append(("trace starts", time.monotonic())); time.sleep(trace_s)
        return host.write_agent_event(container, ref, events, "ProvenanceAssessed", {"type": "agent", "id": "trace"}, {"chain": [], "grade": "incomplet", "external_status": "ok"},
                                      agent={"name": "Trace", "model": "rules"})
    host.run_cachet, host.run_trace, host.TRACE_ENABLED = cachet, trace, True
    if budget is not None:
        host.LOUPE_JUDGE_BUDGET_S = budget
    saved = {k: os.environ.get(k) for k in (env or {})}
    os.environ.update(env or {})
    out = io.StringIO(); so = sys.stdout; sys.stdout = out; t = time.monotonic()
    try:
        host.process(c, REF, quiet=False)
    finally:
        took = time.monotonic() - t
        sys.stdout = so; host.TRACE_ENABLED = False; host.LOUPE_JUDGE_BUDGET_S = 45.0
        for k, v in saved.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
    return c.items, out.getvalue().splitlines(), took


check('(note)',
      (host.HOST_VERSION.startswith("host-v0.8.4-2026-10-22") or (host.HOST_VERSION.startswith("host-v0.") and '# v0.8.4 line kept: HOST_VERSION = "host-v0.8.4-2026-10-22"' in open(host.__file__, encoding="utf-8").read()))
      and all(f'# {v} line kept: HOST_VERSION = "host-{v}-' in open(host.__file__, encoding="utf-8").read()
                                                                   for v in ("v0.8.3", "v0.8.2", "v0.8.1", "v0.8.0", "v0.7.6")))
items, lines, took = pass_with_trace(trace_s=0.2)
check("53b off, Trace on: the pass as v0.8.1 wrote it - Folio, Loupe, Cachet, Trace, done; no judge, no model call, no judge time",
      [e["type"] for e in items] == ["MetadataProposed", "ProposalChecked", "RightsDetermined", "ProvenanceAssessed", "AssistantsCompleted"]
      and CALLS == [] and not {"judge_s", "judge_model_s"} & set(items[-1]["payload"]["timings_s"]) and items[-1]["payload"]["ran"] == ["folio", "loupe", "cachet", "trace"])
items, lines, took = pass_with_trace(trace_s=2.0, env=ON, answers=[completion(RECORDED["loupe_judge"]["one_embellished"])])
order = [e["type"] for e in items]
check("53b on: the judge's marks are written right after Cachet and BEFORE Trace's event; Trace runs after; the pass completes",
      order == ["MetadataProposed", "ProposalChecked", "RightsDetermined", "ProposalChecked", "ProvenanceAssessed", "AssistantsCompleted"]
      and items[3]["payload"]["judge"]["status"] == "done" and items[-1]["payload"]["ran"] == ["folio", "loupe", "cachet", "trace", "judge"])
# 22 Oct 2026 (the dev box's first run of this check failed on Windows): the order is read from the sequence of writes, not from clock readings
# taken microseconds apart (Windows' clock can give both the same 15.6 ms tick), and Trace's 2 s is allowed one tick (at least 1.95 s).
seq = [k for k, v in STAMPS]
i_marks = max(i for i, k in enumerate(seq) if k == "ProposalChecked"); i_trace = seq.index("trace starts")
js, ts = items[3]["payload"]["judge"]["seconds"], items[-1]["payload"]["timings_s"]["trace_s"]
check("53b a slow Trace (2 s here) no longer delays the marks: written before Trace starts, the judge's time well under Trace's "
      f"[write {i_marks} before Trace's start {i_trace}; judge {js} s; Trace {ts} s, at least 1.95]",
      i_marks < i_trace and js < 1.0 and ts >= 1.95)
items, lines, took = pass_with_trace(cachet_s=0.6, env=ON, answers=[("sleep", 0.3, completion(RECORDED["loupe_judge"]["all_yes"]))])
j = items[3]["payload"]["judge"]; tm = items[-1]["payload"]["timings_s"]
check("53b the judge's own time (its model call, model_s) recorded apart from the time until its marks were written (seconds)",
      0.25 <= j["model_s"] < 0.6 and j["seconds"] >= 0.55 and j["model_s"] < j["seconds"] and tm["judge_model_s"] == j["model_s"] and tm["judge_s"] == j["seconds"])
jl = [l for l in lines if l.strip().startswith("Judge")]
check("53b the Judge line shows both: the time until the marks were written, then 'model N s'",
      len(jl) == 1 and f"{j['seconds']:5.2f} s" in jl[0] and f"model {j['model_s']:.2f} s" in jl[0] and "runtime model:gpt-5.4" in jl[0])
items, lines, took = pass_with_trace(trace_s=0.5, env=ON, budget=1.0, answers=[("sleep", 3.0, completion(RECORDED["loupe_judge"]["all_yes"]))])
j = items[3]["payload"]["judge"]
check("53b a slow judge still lets the pass complete: at its budget the rules' check stands, Trace runs after, the pass is written",
      [e["type"] for e in items] == ["MetadataProposed", "ProposalChecked", "RightsDetermined", "ProposalChecked", "ProvenanceAssessed", "AssistantsCompleted"]
      and j["status"] == "did_not_run" and j["kind"] == "timeout" and j["model_s"] is None and took < 2.8)
check("... and its line says the model was still answering", any(l.strip().startswith("Judge") and "model still answering" in l and "did not run" in l for l in lines))
time.sleep(2.4)                                                  # let the slow stand-in finish

print(f"network attempts: {len(ATTEMPTS)}")
check("no network attempt", ATTEMPTS == [])
print(f"{passed} ok, {len(failures)} failed")
sys.exit(1 if failures else 0)
