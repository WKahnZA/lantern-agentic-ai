"""test_withdrawal_path.py - unit 26 (E-11, 16 Oct 2026): when rights are withdrawn, the work leaves the public index, the record is
marked and the rights officer is told. One scenario end to end, offline, with the code as written:
  1. the publishing sequence (src/functions: publishing.decide and function_app's orchestration, its activities run for real against
     a stand-in event store and a stand-in PUBLIC index): RightsRevoked -> withdraw -> the copy is deleted -> Unpublished -> notify;
  2. the Workbench (main.py v5.39, the read model and the route): the record reads WITHDRAWN with its reason, and the work sits in the
     rights officer's in-tray until the officer notes it (WithdrawalAcknowledged); a later withdrawal asks again;
  3. the object page in both languages: the notice, the form for the rights officer only, then who noted it.
Run from the repository root:  python src/workbench/tests/test_withdrawal_path.py      (needs jinja2; no Azure package, no network)
"""
import asyncio, datetime, json, os, re, sys, types
HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(WB)); FN = os.path.join(ROOT, "src", "functions")
sys.path.insert(0, WB); sys.path.insert(0, FN)

ok = 0; fails = []
def check(name, cond):
    global ok
    if cond: ok += 1
    else: fails.append(name)

# ------------------------------------------------------------------ 1. the publishing sequence, with its Azure packages stood in
def _stand_in_azure():
    """function_app imports azure.functions and azure.durable_functions at the top. Stand-ins whose decorators return the function
    itself, so the orchestration and its activities can be called as written (set even where the real packages are installed)."""
    fmod = types.ModuleType("azure.functions")
    fmod.AuthLevel = types.SimpleNamespace(FUNCTION="function", ANONYMOUS="anonymous", ADMIN="admin")
    for n in ("TimerRequest", "HttpRequest", "HttpResponse"):
        setattr(fmod, n, type(n, (), {}))
    dmod = types.ModuleType("azure.durable_functions")
    class DFApp:
        def __init__(self, *a, **k): pass
        def __getattr__(self, name):
            return lambda *a, **k: (lambda fn: fn)
    dmod.DFApp = DFApp
    dmod.RetryOptions = lambda **k: k
    dmod.DurableOrchestrationContext = type("DurableOrchestrationContext", (), {})
    dmod.DurableOrchestrationClient = type("DurableOrchestrationClient", (), {})
    try:
        import azure as az
    except ImportError:
        az = types.ModuleType("azure"); az.__path__ = []; sys.modules["azure"] = az
    sys.modules["azure.functions"] = fmod; sys.modules["azure.durable_functions"] = dmod
    az.functions = fmod; az.durable_functions = dmod
_stand_in_azure()
import publishing
import function_app as FA

REF = "SYN-0006"
DOC = publishing.safe_key(REF)
LEDGER = []
def ev(t, payload=None, actor="julien@demo"):
    e = {"id": f"{REF}:{len(LEDGER) + 1:04d}", "objectId": REF, "seq": len(LEDGER) + 1, "type": t,
         "ts": f"2026-10-16T{8 + len(LEDGER):02d}:00:00+00:00", "actor": actor, "payload": payload or {}}
    LEDGER.append(e); return e

class Container:                      # the event store: the two queries function_app makes, both by objectId
    def query_items(self, q, parameters=None, partition_key=None):
        return [dict(e) for e in LEDGER if e["objectId"] == parameters[0]["value"]]
    def create_item(self, e):
        LEDGER.append(dict(e)); return e
class Index:                          # the PUBLIC index
    def __init__(self): self.docs = {DOC: {"id": DOC, "title": "Nature morte aux coings"}}; self.deleted = []
    def delete_documents(self, docs):
        out = []
        for d in docs:
            self.deleted.append(d["id"]); found = self.docs.pop(d["id"], None)
            out.append(types.SimpleNamespace(succeeded=found is not None))
        return out
INDEX = Index(); LOG = []
FA.container = lambda: Container()
FA.search_client = lambda: INDEX
FA.log = lambda event, ref, **kw: LOG.append((event, ref, kw))

class Ctx:
    def __init__(self, inp): self.inp = inp; self.instance_id = "test-withdrawal"; self.current_utc_datetime = datetime.datetime(2026, 10, 16, 21, 0, tzinfo=datetime.timezone.utc); self.continued = None
    def get_input(self): return self.inp
    def call_activity_with_retry(self, name, retry, payload): return (name, payload)
    def call_activity(self, name, payload): return (name, payload)
    def continue_as_new(self, inp): self.continued = inp

def run_orchestration(ref):
    """Drives the generator as Durable Functions would: each yielded activity is run for real and its result sent back."""
    ctx = Ctx(ref); gen = FA.publish_orchestrator(ctx); steps = []; result = None
    try:
        task = next(gen)
        while True:
            name, payload = task; steps.append(name)
            task = gen.send(getattr(FA, name)(payload))
    except StopIteration as stop:
        result = stop.value
    return steps, result, ctx

# the work as it stands: catalogued, signed, rights clear, public
ev("ObjectRegistered", {"inventory": "MNAR 2026.1.6", "museum": "MNAR"}, "loader")
ev("MetadataImported", {"record": {"inventory": "MNAR 2026.1.6", "title": "Nature morte aux coings", "author": "ANONYME (école française, 17e siècle)", "date": "vers 1650"}}, "loader")
ev("RecordValidated", {"reason": "notice relue"})
ev("RightsDetermined", {"rights_status": "PUBLIC_DOMAIN", "metadata_licence_code": "TEXT_PUBLISHABLE", "by_person": True}, "chloe@demo")
ev("Published", {"public_doc_id": DOC, "doc_schema": 9, "corpus_version": "test"}, publishing.SAGA_ACTOR)
check("before: the sequence has nothing to withdraw", publishing.decide(LEDGER)["action"] != "withdraw")

# the rights are withdrawn (the rights holder's letter, recorded in the rights officer's name)
ev("RightsRevoked", {"reason": "the rights holder withdrew permission (letter of 15 Oct)"}, "chloe@demo")
d = publishing.decide(LEDGER)
check("decide: a revocation on a public work -> withdraw, blocked by rights_revoked", d["action"] == "withdraw" and "rights_revoked" in d.get("blocked_by", []))
steps, result, ctx = run_orchestration(REF)
check("the orchestration's withdraw path, in order: decide, remove the public copy, write Unpublished, notify, decide again",
      steps == ["decide_activity", "remove_public_activity", "write_event_activity", "notify_activity", "decide_activity"])
check("the work LEFT the public index: its document was deleted by id", INDEX.deleted == [DOC] and DOC not in INDEX.docs)
unpub = [e for e in LEDGER if e["type"] == "Unpublished"]
check("the record is marked: one Unpublished event, written by the sequence, with the reason and the deleted document's id",
      len(unpub) == 1 and unpub[0]["actor"] == publishing.SAGA_ACTOR and unpub[0]["payload"]["public_doc_id"] == DOC
      and "rights_revoked" in json.dumps(unpub[0]["payload"]))
check("the sequence logged PublicCopyRemoved and PublishNotified (the operator's board and alert read them)",
      any(l[0] == "PublicCopyRemoved" and l[2].get("ok") for l in LOG) and any(l[0] == "PublishNotified" and l[2].get("action") == "withdraw" for l in LOG))
check("the run ends: nothing left to do, no second round", result and result.get("action") == "withdraw" and ctx.continued is None and publishing.decide(LEDGER)["action"] == "nothing")
try:
    FA.write_event(REF, "WithdrawalAcknowledged", {}); refused = False
except PermissionError:
    refused = True
check("the sequence may not write the officer's acknowledgement (it writes only Published, Unpublished, PublicationBlocked)", refused)

# ------------------------------------------------------------------ 2. the Workbench: the read model, the in-tray, the route
from app import i18n
src = open(os.path.join(WB, "app", "main.py"), encoding="utf-8").read()
part = src[src.index("def fold("):src.index("# ----------------------------------------------------------------------------- pages")]
part += "\n" + src[src.index("def intray_lane("):src.index("def _safe_next(")]
part += "\n" + src[src.index("WORKBENCH_EVENTS = ("):src.index("def csrf_token(")] + "\n" + src[src.index("def merged_record("):src.index("def _proposal(")]
part += "\n" + src[src.index("WATCH_TERMS = ("):src.index("def _thumb(")]
part += "\n" + src[src.index("INFO_CATEGORIES = ("):src.index('@app.get("/information/new"')]
ns = {"__builtins__": __builtins__, "os": os, "time": __import__("time"), "datetime": datetime, "_cache": {}, "_lock": None, "json": json, "Any": object,
      "CACHE_SECONDS": 30, "_events": lambda: [], "i18n": i18n, "re": re, "unicodedata": __import__("unicodedata"), "HTTPException": Exception}
exec(part.replace("def read_model", "def _unused_read_model"), ns)
fold, lanes_of, intray_lane, lane_open = ns["fold"], ns["lanes_of"], ns["intray_lane"], ns["lane_open"]
RIGHTS_OFFICER = {"name": "chloe@demo", "roles": ["RightsOfficer"]}
CURATOR = {"name": "julien@demo", "roles": ["Curator"]}

def view():
    return fold([dict(e) for e in LEDGER])[0]          # fold() returns (view, per_obj, counts)
rec = view()[REF]
check("the record reads WITHDRAWN, with the reason the sequence wrote", rec.get("status") == "WITHDRAWN" and rec.get("withdrawal", {}).get("type") == "Unpublished"
      and "rights_revoked" in (rec.get("withdrawn_reason") or ""))
check("the rights officer is told: the work is in the officer's in-tray (the Droits lane)", lane_open(rec, intray_lane(RIGHTS_OFFICER)) and ("rights", "RightsOfficer") in rec["lanes"]["next"])
check("...and not in the curator's in-tray", not lane_open(rec, intray_lane(CURATOR)))
check("WithdrawalAcknowledged is one of the events the Workbench may write", "WithdrawalAcknowledged" in ns["WORKBENCH_EVENTS"])

# the route as written, with the session, the ledger and the response stood in
route = src[src.index('@app.post("/objects/{ref}/withdrawal/noted")'):src.index('@app.post("/objects/{ref}/assistants")')]
class HTTPError(Exception):
    def __init__(self, status, detail=""): super().__init__(status, detail); self.status = status
class Req:
    def __init__(self, user, csrf="tok"): self.user = user; self.session = {"csrf": csrf, "lang": "fr"}
WRITES = []
rns = {"__builtins__": __builtins__, "app": types.SimpleNamespace(post=lambda *a, **k: (lambda fn: fn)), "Request": object, "Form": lambda d="": d,
       "HTTPException": HTTPError, "i18n": i18n, "lang_of": lambda r: "fr", "LANE_ROLES": ns.get("LANE_ROLES"),
       "require_user": lambda r: r.user, "read_model": lambda: {"view": view()},
       "write_event": lambda ref, t, p, u: (WRITES.append((ref, t, p, u)), ev(t, p, u["name"]))[1],
       "_redirect_done": lambda ref, code: ("done", ref, code), "_fail": lambda r, ref, ex: ("fail", str(ex))}
exec(src[src.index("def can("):src.index("def csrf_token(")], rns)
exec(src[src.index("def _check("):src.index("def _container(")], rns)
exec(route, rns)
note = rns["note_withdrawal"]
def post(user, csrf="tok", n=""):
    try: return asyncio.run(note(Req(user), REF, note=n, csrf=csrf))
    except HTTPError as e: return ("http", e.status)
check("a curator may not note it (403)", post(CURATOR) == ("http", 403) and not WRITES)
check("a stale form is refused (400)", post(RIGHTS_OFFICER, csrf="old") == ("http", 400) and not WRITES)
r = post(RIGHTS_OFFICER, n="2 licences en cours : titulaires prévenus")
w = WRITES[-1] if WRITES else (None, None, {}, None)
check("the rights officer notes it: one WithdrawalAcknowledged in the officer's name, pointing at the withdrawal it answers",
      r == ("done", REF, "withdrawal_noted") and w[1] == "WithdrawalAcknowledged" and w[2]["withdrawal_seq"] == unpub[0]["seq"]
      and w[2]["note"].startswith("2 licences") and w[3]["name"] == "chloe@demo")
rec = view()[REF]
check("...and the work leaves the in-tray, still WITHDRAWN", rec["status"] == "WITHDRAWN" and not lane_open(rec, intray_lane(RIGHTS_OFFICER)) and rec.get("withdrawal_noted"))
check("noting twice is refused (409): nothing is waiting", post(RIGHTS_OFFICER) == ("http", 409) and len(WRITES) == 1)

# published again after a new signature and a fresh rights decision, then withdrawn again by a person: told again
ev("RecordValidated", {"reason": "nouvelle autorisation"}); ev("RightsDetermined", {"rights_status": "PUBLIC_DOMAIN", "metadata_licence_code": "TEXT_PUBLISHABLE", "by_person": True}, "chloe@demo")
check("after a new signature and a fresh rights decision the sequence would publish again", publishing.decide(LEDGER)["action"] == "publish")
ev("Published", {"public_doc_id": DOC, "doc_schema": 9}, publishing.SAGA_ACTOR); INDEX.docs[DOC] = {"id": DOC}
check("public again: not in the officer's in-tray", not lane_open(view()[REF], intray_lane(RIGHTS_OFFICER)))
ev("Withdrawn", {"reason": "retrait demandé par la conservation"}, "julien@demo")
rec = view()[REF]
check("a second withdrawal (by a person) is told again", rec["status"] == "WITHDRAWN" and lane_open(rec, intray_lane(RIGHTS_OFFICER)))

# ------------------------------------------------------------------ 3. the object page, both languages
from jinja2 import Environment, FileSystemLoader
tpl = Environment(loader=FileSystemLoader(os.path.join(WB, "app", "templates")), autoescape=True).from_string(
    re.search(r"(\{% if rec\.withdrawal and rec_status == 'WITHDRAWN' %\}.*?\{% endif %\}\{% endif %\}\{% endif %\})",
              open(os.path.join(WB, "app", "templates", "object.html"), encoding="utf-8").read(), re.S).group(1))
for lang in ("fr", "en"):
    t = lambda k, _l=lang: i18n.t(_l, k)
    kw = dict(t=t, lang=lang, csrf="tok", rec_status="WITHDRAWN")
    env_filters = tpl.environment.filters
    env_filters["ts"] = lambda v, l=None: str(v)[:16]; env_filters["actor"] = lambda v, l=None: (v.get("name") if isinstance(v, dict) else str(v))
    pending = tpl.render(rec=rec, can_rights=True, **kw)
    seen_by_curator = tpl.render(rec=rec, can_rights=False, **kw)
    E = lambda k, _t=t: str(__import__("markupsafe").escape(_t(k)))
    check(f"[{lang}] pending: the notice says the officer is told, and the officer sees the form", E("wd.told") in pending and "/withdrawal/noted" in pending and E("wd.note.button") in pending)
    check(f"[{lang}] a curator sees the notice but no form", E("wd.told") in seen_by_curator and "/withdrawal/noted" not in seen_by_curator)
    noted_rec = dict(rec, withdrawal_noted={"seq": rec["withdrawal"]["seq"] + 1, "ts": "2026-10-16T21:30", "actor": {"name": "chloe@demo"}, "note": "vu"})
    done = tpl.render(rec=noted_rec, can_rights=True, **kw)
    check(f"[{lang}] noted: who noted it and when, no form", E("wd.noted") in done and "chloe@demo" in done and "/withdrawal/noted" not in done)
    check(f"[{lang}] the strings exist in this language", all(i18n.t(lang, k) and i18n.t(lang, k) != k for k in ("wd.told", "wd.note.label", "wd.note.button", "wd.noted", "wd.err.nothing", "done.withdrawal_noted")))

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
