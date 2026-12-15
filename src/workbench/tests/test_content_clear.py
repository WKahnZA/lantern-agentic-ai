"""test_content_clear.py - unit 28 (Workbench v5.39.1, 19 Oct 2026): after a held intake is cleared, the assistants run.
Found live on 19 Oct (unit 24's acceptance check, step 3): a test object with a planted instruction in its archive note was flagged and
its assistants held; the curator cleared the flag, and the page then offered only "Catalogue by hand". Offline, with the code as written
(main.py's read model, the clear route and its permission check; object.html's notice and ask form; publishing.py's gate):
  1. a held intake plus a clear gives exactly one AssistantsRequested (after: content_cleared), right after the ContentCleared,
     in the curator's name, with one refresh of the shared model;
  2. a record that already has a request gets none;
  3. clearing publishes nothing;
  4. the page: the notice says the assistants were asked, and the ask form shows once the flag is cleared and nothing is running.
No event loop is used (the route is driven without asyncio), so the suite needs no socket at all - on Windows either.
Run from the repository root:  python src/workbench/tests/test_content_clear.py      (needs jinja2; no Azure package, no network)
"""
import datetime, json, os, re, sys, types
HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(WB)); FN = os.path.join(ROOT, "src", "functions")
sys.path.insert(0, WB); sys.path.insert(0, FN)
for k in ("CONTENT_SAFETY_ENDPOINT", "INTAKE_SCREEN_THRESHOLDS", "INTAKE_SCREEN_TIMEOUT_S"):
    os.environ.pop(k, None)                          # the suite sets what it measures (a dev box may carry these)

ok = 0; fails = []
def check(name, cond):
    global ok
    if cond: ok += 1
    else: fails.append(name)

from app import i18n
from app import content_check as CC
import publishing

src = open(os.path.join(WB, "app", "main.py"), encoding="utf-8").read()
part = src[src.index("def fold("):src.index("# ----------------------------------------------------------------------------- pages")]
part += "\n" + src[src.index("def intray_lane("):src.index("def _safe_next(")]
part += "\n" + src[src.index("WORKBENCH_EVENTS = ("):src.index("def csrf_token(")] + "\n" + src[src.index("def merged_record("):src.index("def _proposal(")]
part += "\n" + src[src.index("WATCH_TERMS = ("):src.index("def _thumb(")]
part += "\n" + src[src.index("INFO_CATEGORIES = ("):src.index('@app.get("/information/new"')]
ns = {"__builtins__": __builtins__, "os": os, "time": __import__("time"), "datetime": datetime, "_cache": {}, "_lock": None, "json": json, "Any": object,
      "CACHE_SECONDS": 30, "_events": lambda: [], "i18n": i18n, "re": re, "unicodedata": __import__("unicodedata"), "HTTPException": Exception}
exec(part.replace("def read_model", "def _unused_read_model"), ns)
fold = ns["fold"]
run_done = re.search(r"^RUN_DONE = (\([^)]*\))", src, re.M)
RUN_DONE = eval(run_done.group(1)) if run_done else ()

# ------------------------------------------------------------------ the ledger, the route as written, its stand-ins
CURATOR = {"name": "Margaux Delaunay", "upn": "margaux@demo", "roles": ["Curator"], "mode": "simulated"}
RIGHTS = {"name": "Julien Costa", "upn": "julien@demo", "roles": ["RightsOfficer"], "mode": "simulated"}
SVC = {"type": "service", "id": "content-check", "display": "Content check (Azure AI Content Safety)", "on_behalf_of": "samir@demo"}
LEDGER, WRITES = [], []
def ev(ref, t, payload, actor=None):
    seq = max([e["seq"] for e in LEDGER if e["objectId"] == ref] + [0]) + 1
    e = {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": t, "ts": f"2026-10-19T09:{seq:02d}:00+00:00",
         "actor": actor or {"type": "person", "id": "samir@demo", "display": "Samir Benhamou", "roles": ["DocumentationOfficer"]}, "payload": payload}
    LEDGER.append(e); return e
def view():
    return fold([dict(e) for e in LEDGER])[0]
ATTACK = {"kind": "prompt_attack", "where": "archive_note", "category": "Prompt Shields", "severity": None, "threshold": None}
HARM = {"kind": "harm", "where": "image", "category": "Hate", "severity": 6, "threshold": 4}
def intake(ref, flags, held):
    """What the intake writes (main.py, after _intake_screen): the record, the flag, and the request only when the assistants are not held."""
    ev(ref, "ObjectRegistered", {"inventory": ref, "museum": "MNAR", "source": "intake", "isSynthetic": True})
    ev(ref, "MetadataImported", {"record": {"inventory": ref, "title": "Affiche de test", "has_image": False}, "source": "intake", "rights_status": "NOT_CLEARED"})
    ev(ref, "ContentFlagged", {"status": "flagged", "flags": flags, "checked": ["text", "archive_note"], "error": None}, SVC)
    if not held:
        ev(ref, "AssistantsRequested", {"assistants": ["folio", "cachet", "trace"], "reason": "intake", "via": "workbench"})

class HTTPError(Exception):
    def __init__(self, status, detail=""): super().__init__(status, detail); self.status = status
class Req:
    def __init__(self, user): self.user = user; self.session = {"csrf": "tok", "lang": "fr"}     # the token the session issued
def write_event(ref, etype, payload, user, refresh=True, actor=None):
    WRITES.append({"ref": ref, "type": etype, "payload": payload, "refresh": refresh, "user": user["upn"]})
    return ev(ref, etype, payload, {"type": "person", "id": user["upn"], "display": user["name"], "roles": user["roles"], "mode": user["mode"]})
start = src.index('@app.post("/objects/{ref}/content/clear")')
route = src[start:src.index("\n@app.", start + 10)]
rns = {"__builtins__": __builtins__, "app": types.SimpleNamespace(post=lambda *a, **k: (lambda fn: fn)), "Request": object, "Form": lambda d="": d,
       "HTTPException": HTTPError, "i18n": i18n, "lang_of": lambda r: "fr", "LANE_ROLES": ns.get("LANE_ROLES"),
       "require_user": lambda r: r.user, "read_model": lambda: {"view": view()}, "write_event": write_event,
       "_redirect_done": lambda ref, code: ("done", ref, code), "_fail": lambda r, ref, ex: ("fail", repr(ex))}
exec(src[src.index("def can("):src.index("def csrf_token(")], rns)
exec(src[src.index("def _check("):src.index("def _container(")], rns)
exec(route, rns)
clear = rns["clear_content_flag"]
def post(ref, user, reason="Affiche de 1936, document historique", csrf="tok"):
    """Drives the async route without an event loop (it awaits nothing): no asyncio, so no socketpair - the Windows rule cannot bite."""
    co = clear(Req(user), ref, reason=reason, csrf=csrf)
    try:
        co.send(None)
    except StopIteration as stop:
        return stop.value
    except HTTPError as e:
        return ("http", e.status)
    finally:
        co.close()
    raise AssertionError("the route awaited something")

# ------------------------------------------------------------------ 0. the premise: what holds the assistants at intake
check("the intake holds the assistants for a planted instruction, and only for that", CC.holds_assistants({"flags": [ATTACK]}) and not CC.holds_assistants({"flags": [HARM]}))
check("the intake still writes no request when it holds (main.py: `if not hold:` before AssistantsRequested)",
      re.search(r"if not hold:[^\n]*\n\s+write_event\(ref, \"AssistantsRequested\"", src) is not None)

# ------------------------------------------------------------------ 1. a held intake, then the clear
intake("TEST-HELD", [ATTACK], held=True)
rec = view()["TEST-HELD"]
check("held: an open flag, no request, nothing running", rec["content_flag"]["cleared"] is None and not rec.get("assistants_requested") and not rec.get("assistants_working"))
check("a rights officer may not clear (403), and nothing is written", post("TEST-HELD", RIGHTS) == ("http", 403) and not WRITES)
check("a stale form is refused (400), and nothing is written", post("TEST-HELD", CURATOR, csrf="old") == ("http", 400) and not WRITES)
r = post("TEST-HELD", CURATOR)
types_written = [w["type"] for w in WRITES]
check(f"the clear writes ContentCleared then exactly one AssistantsRequested ({types_written})", types_written == ["ContentCleared", "AssistantsRequested"])
cc_ev = next(e for e in LEDGER if e["objectId"] == "TEST-HELD" and e["type"] == "ContentCleared")
ar = [e for e in LEDGER if e["objectId"] == "TEST-HELD" and e["type"] == "AssistantsRequested"]
check("exactly one request on the record, right after the clear (next sequence number)", len(ar) == 1 and ar[0]["seq"] == cc_ev["seq"] + 1)
p = ar[0]["payload"] if ar else {}
check("the request: folio, cachet and trace; after content_cleared; via the Workbench; the curator's reason",
      p.get("assistants") == ["folio", "cachet", "trace"] and p.get("after") == "content_cleared" and p.get("via") == "workbench"
      and p.get("reason") == "Affiche de 1936, document historique")
check("in the curator's name", ar and ar[0]["actor"]["id"] == "margaux@demo" and ar[0]["actor"]["type"] == "person")
check("one refresh of the shared model: after the request, not after the clear", [w["refresh"] for w in WRITES] == [False, True])
check("the page then watches the run (done=content_asked is a run banner)", r == ("done", "TEST-HELD", "content_asked") and "content_asked" in RUN_DONE)
rec = view()["TEST-HELD"]
check("the read model: flag cleared, the assistants asked and working", rec["content_flag"]["cleared"] and rec.get("assistants_working")
      and rec["assistants_requested"]["after"] == "content_cleared")
n = len(WRITES)
check("clearing twice is refused (409): nothing more is written, no second request", post("TEST-HELD", CURATOR) == ("http", 409) and len(WRITES) == n)

# ------------------------------------------------------------------ 2. a record that already has a request gets none
intake("TEST-ASKED", [HARM], held=False)
WRITES.clear()
r = post("TEST-ASKED", CURATOR, reason="Une affiche de propagande de 1936, conservée comme document")
check("not held (the intake asked): the clear writes ContentCleared only", [w["type"] for w in WRITES] == ["ContentCleared"] and r == ("done", "TEST-ASKED", "content_cleared"))
check("...with its usual refresh", WRITES and WRITES[0]["refresh"] is True)
check("still exactly one request on that record (the intake's)", sum(1 for e in LEDGER if e["objectId"] == "TEST-ASKED" and e["type"] == "AssistantsRequested") == 1)
intake("TEST-AGAIN", [ATTACK], held=True)
ev("TEST-AGAIN", "AssistantsRequested", {"reason": "doute", "after": "asked_again"}, {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay"})
WRITES.clear(); post("TEST-AGAIN", CURATOR)
check("held, but someone already asked again: no second request", [w["type"] for w in WRITES] == ["ContentCleared"])
intake("TEST-TRACE", [ATTACK], held=True)
ev("TEST-TRACE", "AssistantsRequested", {"for": "trace", "reason": "recherche", "after": "research_again"})
WRITES.clear(); post("TEST-TRACE", CURATOR)
check("a Trace-only research request does not count (Folio and Cachet have not run): the clear asks", [w["type"] for w in WRITES] == ["ContentCleared", "AssistantsRequested"])

# ------------------------------------------------------------------ 3. clearing publishes nothing
held_evs = [e for e in LEDGER if e["objectId"] == "TEST-HELD"]
check("no Published or Unpublished is ever written by the clear", not any(w["type"] in ("Published", "Unpublished") for w in WRITES)
      and not any(e["type"] in ("Published", "Unpublished") for e in LEDGER))
g = publishing.decide(held_evs)
check(f"the publishing gate does not publish: the record still needs a signature and its rights ({g['action']}, {g.get('blocked_by')})",
      g["action"] != "publish" and "no_curator_signature" in g.get("blocked_by", []) and "content_flagged" not in g.get("blocked_by", []))
check("the Workbench may write the request, never Published", "AssistantsRequested" in ns["WORKBENCH_EVENTS"] and "Published" not in ns["WORKBENCH_EVENTS"])

# ------------------------------------------------------------------ 4. the page: the notice and the ask form, both languages
from jinja2 import Environment
from markupsafe import escape
tpl_src = open(os.path.join(WB, "app", "templates", "object.html"), encoding="utf-8").read()
notice = re.search(r"(\{% set cf = rec\.content_flag %\}.*?\{% elif cf and cf\.cleared %\}.*?</section>\{% endif %\})", tpl_src, re.S)
ask = re.search(r"(\{% if can_cat and not gone and not rec\.assistants_working.*?</details>\{% endif %\})", tpl_src, re.S)
check("object.html has the content notice and the ask form", bool(notice) and bool(ask))
env = Environment(autoescape=True); env.filters["ts"] = lambda v, l=None: str(v)[:16]; env.filters["actor"] = lambda v, l=None: str(v)
page = env.from_string((notice.group(1) if notice else "") + "\n" + "{% set cf = rec.content_flag %}" + (ask.group(1) if ask else ""))
def render(rec, lang, proposals=()):
    return page.render(rec=rec, t=lambda k, **kw: i18n.t(lang, k, **kw) if kw else i18n.t(lang, k), lang=lang, csrf="tok", can_cat=True,
                       can_content=True, gone=False, proposals=list(proposals))
E = lambda lang, k: str(escape(i18n.t(lang, k)))
v = view()
done_rec = dict(v["TEST-HELD"], assistants_working=False, assistants_completed={"total_s": 21})     # the run finished without a proposal
before = dict(v["TEST-ASKED"]); before.pop("assistants_requested", None); before["assistants_working"] = False   # cleared under v5.39: no request
for lang in ("fr", "en"):
    check(f"[{lang}] the strings exist", all(i18n.t(lang, k) and i18n.t(lang, k) != k for k in ("content.cleared.asked", "done.content_asked")))
    h = render(v["TEST-HELD"], lang)
    check(f"[{lang}] after the clear: the notice says who cleared it, why, and that the assistants were asked", E(lang, "content.cleared") in h
          and "Margaux Delaunay" in h and E(lang, "content.cleared.asked") in h)
    check(f"[{lang}] while the assistants work, the ask form waits (no second request)", 'action="/objects/TEST-HELD/assistants"' not in h)
    h = render(done_rec, lang)
    check(f"[{lang}] the run over and no proposal: the ask form shows, so a person can ask again", 'action="/objects/TEST-HELD/assistants"' in h)
    h = render(before, lang)
    check(f"[{lang}] a flag cleared before v5.39.1 (no request, nothing running): the ask form shows", 'action="/objects/TEST-ASKED/assistants"' in h
          and E(lang, "content.cleared.asked") not in h)
    h = render(v["TEST-ASKED"], lang)
    check(f"[{lang}] not held: the notice does not claim the assistants were asked by the clear", E(lang, "content.cleared.asked") not in h and E(lang, "content.cleared") in h)
open_rec = dict(v["TEST-HELD"]); open_rec["content_flag"] = dict(open_rec["content_flag"], cleared=None); open_rec["assistants_working"] = False
open_rec.pop("assistants_completed", None)
check("an open flag (not cleared) and no proposal: no ask form - a curator clears first", 'action="/objects/TEST-HELD/assistants"' not in render(open_rec, "en"))

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
