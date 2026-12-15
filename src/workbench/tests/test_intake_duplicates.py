"""test_intake_duplicates.py - unit 61 (Workbench v5.42.7, 23 Oct 2026): New object refuses an inventory number already in the collection.
Alex, 23 Oct 10:10: "what happens if a duplicate object is uploaded either manually or via the bulk upload?" The import already refused
one (app/bulk_intake.py: `already_in`, `duplicate_in_file`); "New object" (POST /objects/new) registered it again, silently, as a separate
record with -2 added to its id. Offline, with the code as written (main.py's read model, intake_submit and intake_form, the import's map
bulk_registered and its comparison inv_key; intake.html's notice and fields):
  1. the same number is refused, and so is the same number in another letter case or with repeated spaces; nothing is written, no
     photograph is stored; the form comes back with its values and the link to the record that holds the number;
  2. a new number still registers as before, and two numbers that make the same id (A/1 and A 1) still both register (A-1, A-1-2);
  3. the two ways in agree: a number the import loaded is refused by hand, and a number typed by hand is in the import's map;
  4. the page: the notice links the record, points to its correction form (a curator) or says who corrects it, in French and in English.
No event loop is used (the route is driven without asyncio), so the suite needs no socket at all - on Windows either.
Run from the repository root:  python src/workbench/tests/test_intake_duplicates.py      (needs jinja2; no Azure package, no network)
"""
import datetime, json, os, re, sys, types
HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.dirname(HERE)
sys.path.insert(0, WB)
for k in ("CONTENT_SAFETY_ENDPOINT", "INTAKE_SCREEN_THRESHOLDS", "INTAKE_SCREEN_TIMEOUT_S", "MUSEUM_STUDIO_CREDIT", "MUSEUM_PHOTO_POLICY"):
    os.environ.pop(k, None)                          # the suite sets what it measures (a workstation may carry these)

ok = 0; fails = []
def check(name, cond):
    global ok
    if cond: ok += 1
    else: fails.append(name)

from app import i18n
from app import content_check as CC
from app import bulk_intake as BULK

src = open(os.path.join(WB, "app", "main.py"), encoding="utf-8").read()
part = src[src.index("def fold("):src.index("# ----------------------------------------------------------------------------- pages")]
part += "\n" + src[src.index("def intray_lane("):src.index("def _safe_next(")]
part += "\n" + src[src.index("WORKBENCH_EVENTS = ("):src.index("def csrf_token(")]
part += "\n" + src[src.index("PHOTO_HOLDERS = ("):src.index("def photo_rights(")]
part += "\n" + src[src.index("WATCH_TERMS = ("):src.index("def _thumb(")]
part += "\n" + src[src.index("def bulk_registered("):src.index("class _WorkbenchStore(")]
ns = {"__builtins__": __builtins__, "os": os, "time": __import__("time"), "datetime": datetime, "_cache": {}, "_lock": None, "json": json, "Any": object,
      "CACHE_SECONDS": 30, "_events": lambda: [], "i18n": i18n, "re": re, "unicodedata": __import__("unicodedata"), "HTTPException": Exception,
      "CC": CC, "BULK": BULK}
exec(part.replace("def read_model", "def _unused_read_model"), ns)
fold = ns["fold"]

# ------------------------------------------------------------------ the ledger, the route as written, its stand-ins
SAMIR = {"name": "Samir Benhamou", "upn": "samir@demo", "roles": ["DocumentationOfficer"], "mode": "simulated"}
MARGAUX = {"name": "Margaux Delaunay", "upn": "margaux@demo", "roles": ["Curator"], "mode": "simulated"}
JULIEN = {"name": "Julien Costa", "upn": "julien@demo", "roles": ["RightsOfficer"], "mode": "simulated"}
LEDGER, WRITES, UPLOADS, READS = [], [], [], []
def ev(ref, t, payload, actor=None):
    seq = max([e["seq"] for e in LEDGER if e["objectId"] == ref] + [0]) + 1
    e = {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": t, "ts": f"2026-10-23T08:{seq:02d}:00+00:00",
         "actor": actor or {"type": "person", "id": "samir@demo", "display": "Samir Benhamou", "roles": ["DocumentationOfficer"]}, "payload": payload}
    LEDGER.append(e); return e
def view():
    return fold([dict(e) for e in LEDGER])[0]
def registered_by_hand(ref, inventory, title):
    ev(ref, "ObjectRegistered", {"ref": ref, "inventory": inventory, "museum": "MNAR", "source": "intake", "isSynthetic": True})
    ev(ref, "MetadataImported", {"record": {"inventory": inventory, "title": title, "has_image": False}, "source": "intake", "rights_status": "NOT_CLEARED"})
# the collection before the test: a validated record (the test records' kind), one the import loaded, one only registered
registered_by_hand("SYN-0003", "MNAR 2026.1.3", "Portrait de femme au chapeau")
ev("SYN-0003", "RecordValidated", {"decision": "accept", "record": {"inventory": "MNAR 2026.1.3", "title": "Portrait de femme au chapeau"}},
   {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay", "roles": ["Curator"]})
ev("JOC-000PE012345", "ObjectRegistered", {"ref": "JOC-000PE012345", "inventory": "D 2019.3.1", "museum": "MNAR", "source": "bulk-intake",
                                           "batch": "joconde-sample-20", "line": 7, "isSynthetic": False})
ev("JOC-000PE012345", "MetadataImported", {"record": {"inventory": "D 2019.3.1", "title": "Paysage au moulin", "has_image": False}, "source": "bulk-intake"})
registered_by_hand("MNAR-2026.2.9", "MNAR 2026.2.9", "Vase couvert")

class HTTPError(Exception):
    def __init__(self, status, detail=""): super().__init__(status, detail); self.status = status
class Redirect:
    def __init__(self, url, status_code=307): self.url = url; self.status_code = status_code
class Photo:
    def __init__(self, data, filename="photo.jpg", content_type="image/jpeg"): self.data, self.filename, self.content_type = data, filename, content_type
    async def read(self): return self.data
class Form(dict):
    def get(self, k, d=None): return super().get(k, d)
class Req:
    def __init__(self, user, form, lang="fr"):
        self.user = user; self._form = Form(form); self.session = {"csrf": "tok", "lang": lang}
    async def form(self): return self._form
class Blobs:
    def upload_blob(self, name, data, overwrite=False, content_settings=None): UPLOADS.append(name)
def write_event(ref, etype, payload, user, refresh=True, actor=None):
    WRITES.append({"ref": ref, "type": etype, "payload": payload})
    return ev(ref, etype, payload, {"type": "person", "id": user["upn"], "display": user["name"], "roles": user["roles"], "mode": user["mode"]})
FAIL_READ = []
def read_model(force=False):
    READS.append(force)
    if FAIL_READ:
        raise RuntimeError("the event store did not answer")
    return {"view": view()}
start = src.index('@app.post("/objects/new")')
route = src[start:src.index("\n# -----", start)]
gstart = src.index('@app.get("/objects/new"')
form_route = src[gstart:start]
RENDERED = []
rns = {"__builtins__": __builtins__, "app": types.SimpleNamespace(post=lambda *a, **k: (lambda fn: fn), get=lambda *a, **k: (lambda fn: fn)),
       "Request": object, "HTMLResponse": object, "HTTPException": HTTPError, "i18n": i18n, "lang_of": lambda r: r.session.get("lang", "fr"),
       "LANE_ROLES": ns.get("LANE_ROLES"), "require_user": lambda r: r.user, "read_model": read_model, "write_event": write_event,
       "RedirectResponse": Redirect, "INTAKE_FIELDS": ns["INTAKE_FIELDS"], "INTAKE_KEPT": ns.get("INTAKE_KEPT"), "_intake_kept": ns.get("_intake_kept"),
       "intake_duplicate": ns.get("intake_duplicate"), "_new_ref": ns["_new_ref"], "_watch": ns["_watch"], "_intake_screen": ns["_intake_screen"],
       "PHOTO_HOLDERS": ns["PHOTO_HOLDERS"], "PHOTO_OPEN_WORDS": ns["PHOTO_OPEN_WORDS"], "studio_credit": ns["studio_credit"], "photo_policy": ns["photo_policy"],
       "CC": CC, "_credential": lambda: None, "_images": lambda: Blobs(), "_thumb": lambda data: None, "_img_cache": {}, "_img_missing": {}, "os": os,
       "csrf_token": lambda r: "tok", "render": lambda request, name, **ctx: RENDERED.append((name, ctx)) or ctx}
exec(src[src.index("def can("):src.index("def csrf_token(")], rns)
exec(src[src.index("def _check("):src.index("def _container(")], rns)
exec(form_route, rns)
exec(route, rns)
submit, intake_form = rns["intake_submit"], rns["intake_form"]
AZ = ("azure", "azure.storage", "azure.storage.blob")
def post(user, lang="fr", **fields):
    """Drives the async route without an event loop (what it awaits never suspends): no asyncio, so no socketpair - the Windows rule
    cannot bite. The photograph's content settings come from a stand-in module, never from an Azure package on the dev box."""
    form = {"csrf": "tok", "title": "Objet de test", "synthetic": "1"}
    form.update(fields)
    req = Req(user, form, lang)
    saved = {k: sys.modules.get(k) for k in AZ}
    sys.modules["azure.storage.blob"] = types.SimpleNamespace(ContentSettings=lambda **k: k)
    co = submit(req)
    try:
        co.send(None)
    except StopIteration as stop:
        return req, stop.value
    except HTTPError as e:
        return req, ("http", e.status)
    except Exception as e:                          # an error the route let escape: a page error for the person - reported, never a crash here
        return req, ("error", repr(e)[:200])
    finally:
        co.close()
        for k, m in saved.items():
            if m is None: sys.modules.pop(k, None)
            else: sys.modules[k] = m
    raise AssertionError("the route awaited something that suspends")
def count():
    return len(view())

# ------------------------------------------------------------------ 0. the premise: the import's map, the import's comparison
check("the route as written is read from main.py (intake_submit and intake_form), with the duplicate check and its helpers",
      "intake_duplicate" in route and callable(ns.get("intake_duplicate")) and callable(ns.get("_intake_kept")) and "intake_dup" in form_route)
reg = ns["bulk_registered"](view())
check("the import's map holds the collection's three numbers, keyed by inv_key (letter case and repeated spaces ignored)",
      reg.get("mnar 2026.1.3", {}).get("objectId") == "SYN-0003" and reg.get("d 2019.3.1", {}).get("objectId") == "JOC-000PE012345" and len(reg) == 3
      and BULK.inv_key("  MNAR   2026.1.3 ") == BULK.inv_key("mnar 2026.1.3"))
check("the check uses the import's own map and comparison, nothing of its own (bulk_registered, BULK.inv_key)",
      re.search(r"def intake_duplicate\(.*?bulk_registered\(view\)\.get\(BULK\.inv_key\(inventory\)\)", src, re.S) is not None)

# ------------------------------------------------------------------ 1. the same number is refused, before anything is written
n0 = count()
req, r = post(SAMIR, inventory="MNAR 2026.1.3", title="Portrait de femme", author="Anonyme", archive_note="Registre 1952, f. 12",
              photo=Photo(b"\xff\xd8 test photograph"), photo_credit="MNAR / atelier", photo_licence="CC0", photo_rights_holder="open_licence")
dup = req.session.get("intake_dup") or {}
check("the same number: back to the form (303 to /objects/new), nothing written, no photograph stored, no new record",
      isinstance(r, Redirect) and r.url == "/objects/new" and r.status_code == 303 and WRITES == [] and UPLOADS == [] and count() == n0)
check("the notice names the record that holds the number: its id, its number as recorded, its title, its status",
      dup.get("ref") == "SYN-0003" and dup.get("inventory") == "MNAR 2026.1.3" and dup.get("title") == "Portrait de femme au chapeau"
      and dup.get("status") == "VALIDATED")
check("the form comes back with every value typed (the label fields, the archive note, the photograph's credit, licence and holder, "
      "the test box) - and says the photograph must be chosen again",
      req.session.get("intake_values", {}).get("title") == "Portrait de femme" and req.session["intake_values"].get("author") == "Anonyme"
      and req.session["intake_values"].get("archive_note") == "Registre 1952, f. 12" and req.session["intake_values"].get("photo_credit") == "MNAR / atelier"
      and req.session["intake_values"].get("photo_licence") == "CC0" and req.session["intake_values"].get("photo_rights_holder") == "open_licence"
      and req.session["intake_values"].get("synthetic") == "1" and dup.get("photo") is True and "flash_error" not in req.session)
check("the read behind the check is fresh (forced), as the import's load reads", READS and READS[-1] is True)
for label, typed in (("in another letter case", "mnar 2026.1.3"), ("with repeated spaces", "MNAR  2026.1.3"), ("with spaces around it", "  MNAR 2026.1.3   "),
                     ("all three at once", " Mnar   2026.1.3 ")):
    req, r = post(SAMIR, inventory=typed)
    check(f"the same number {label} ({typed!r}) is refused too, nothing written", isinstance(r, Redirect) and r.url == "/objects/new"
          and (req.session.get("intake_dup") or {}).get("ref") == "SYN-0003" and WRITES == [] and UPLOADS == [] and count() == n0)
req, r = post(MARGAUX, inventory="MNAR 2026.1.3")
check("a curator gets the link to the record's correction form (can_correct); a documentation officer does not, and no photograph was given",
      (req.session.get("intake_dup") or {}).get("can_correct") is True and dup.get("can_correct") is False
      and (req.session.get("intake_dup") or {}).get("photo") is False)
req, r = post(SAMIR, inventory="MNAR 2026.1.3", synthetic="")
check("a box left unticked comes back unticked", req.session.get("intake_values", {}).get("synthetic") == "" and WRITES == [])
check("the route never overrides: no form field, no setting skips the check", not re.search(r"override|force_dup|allow_dup", route, re.I))
between = route[route.index("intake_duplicate("):route.index('write_event(ref, "ObjectRegistered"')] if "intake_duplicate(" in route else "await"
check("nothing is awaited between the check and the first write (the photograph is read before the check), so on the Workbench's one "
      "replica no other request runs in between", "await" not in between and route.index("await photo.read()") < route.index("intake_duplicate("))

# ------------------------------------------------------------------ 2. what was there before still works
req, r = post(JULIEN, inventory="MNAR 2026.1.3")
check("a rights officer may not register (403), and nothing is read or written", r == ("http", 403) and WRITES == [])
req = Req(SAMIR, {"csrf": "old", "inventory": "MNAR 2026.7.7", "title": "x"})
co = submit(req)
try:
    co.send(None); stale = None
except HTTPError as e:
    stale = e.status
except StopIteration:
    stale = "done"
finally:
    co.close()
check("a stale form is refused (400), and nothing is written", stale == 400 and WRITES == [])
nreads = len(READS)
req, r = post(SAMIR, inventory="MNAR 2026.7.7", title="")
check("the title is still required (the message as before), checked before any read", req.session.get("flash_error") == i18n.t("fr", "intake.err.required")
      and len(READS) == nreads and WRITES == [] and "intake_dup" not in req.session)
FAIL_READ.append(1)
req, r = post(SAMIR, inventory="MNAR 2026.7.7", title="Esquisse", archive_note="note")
FAIL_READ.clear()
check("the collection cannot be read: nothing is written, the form comes back with its values and the reason (never a page error)",
      isinstance(r, Redirect) and r.url == "/objects/new" and WRITES == [] and "RuntimeError" in str(req.session.get("flash_error"))
      and req.session.get("intake_values", {}).get("archive_note") == "note")

# ------------------------------------------------------------------ 3. a new number still registers as before
req, r = post(SAMIR, inventory="MNAR 2026.12.1", title="Nature morte aux fruits", photo=Photo(b"\xff\xd8 a photograph"), photo_rights_holder="museum")
check("a new number registers as before: ObjectRegistered, MetadataImported, MediaAttached, AssistantsRequested, in the person's name",
      [w["type"] for w in WRITES] == ["ObjectRegistered", "MetadataImported", "MediaAttached", "AssistantsRequested"]
      and {w["ref"] for w in WRITES} == {"MNAR-2026.12.1"} and UPLOADS == ["MNAR-2026.12.1/original.jpg"]
      and isinstance(r, Redirect) and r.url == "/objects/MNAR-2026.12.1?done=registered" and "intake_dup" not in req.session)
check("its record carries the number as typed", view()["MNAR-2026.12.1"].get("inventory") == "MNAR 2026.12.1")
WRITES.clear(); UPLOADS.clear()
req, r = post(SAMIR, inventory="mnar 2026.12.1 ", title="Nature morte")
check("typed again a minute later, in lower case: refused, with the link to the record just made", (req.session.get("intake_dup") or {}).get("ref") == "MNAR-2026.12.1"
      and WRITES == [])
req, r = post(SAMIR, inventory="A/1", title="Plat")
first = list(WRITES); WRITES.clear()
req, r2 = post(SAMIR, inventory="A 1", title="Assiette")
second = list(WRITES); WRITES.clear()
check("two different numbers that make the same id (« A/1 » and « A 1 ») both register: ids A-1 and A-1-2, each with its own number",
      {w["ref"] for w in first} == {"A-1"} and {w["ref"] for w in second} == {"A-1-2"} and r.url == "/objects/A-1?done=registered"
      and r2.url == "/objects/A-1-2?done=registered" and view()["A-1"]["inventory"] == "A/1" and view()["A-1-2"]["inventory"] == "A 1")
req, r = post(SAMIR, inventory="a/1"); a1 = (req.session.get("intake_dup") or {}).get("ref")
req, r = post(SAMIR, inventory="A  1"); a12 = (req.session.get("intake_dup") or {}).get("ref")
check("then each is refused by its own number, and points to its own record (a/1 -> A-1, « A  1 » -> A-1-2)", a1 == "A-1" and a12 == "A-1-2" and WRITES == [])

# ------------------------------------------------------------------ 4. the two ways in agree
req, r = post(SAMIR, inventory="d 2019.3.1", title="Paysage")
check("a number the import loaded is refused by hand, with the link to the imported record (the reverse of what the import already caught)",
      (req.session.get("intake_dup") or {}).get("ref") == "JOC-000PE012345" and (req.session.get("intake_dup") or {}).get("title") == "Paysage au moulin" and WRITES == [])
reg = ns["bulk_registered"](view())
check("a number typed by hand is in the import's map, so the import's dry run refuses a row that repeats it (already_in, with the id)",
      reg.get(BULK.inv_key("MNAR  2026.12.1"), {}).get("objectId") == "MNAR-2026.12.1" and reg.get(BULK.inv_key("A/1"), {}).get("objectId") == "A-1")

# ------------------------------------------------------------------ 5. the form page shows the notice once
class GetReq:
    def __init__(self, user, session): self.user = user; self.session = dict(session, csrf="tok")
g = GetReq(SAMIR, {"intake_dup": {"ref": "SYN-0003", "inventory": "MNAR 2026.1.3", "title": "Portrait", "status": "VALIDATED", "can_correct": False, "photo": False},
                   "intake_values": {"inventory": "MNAR 2026.1.3"}})
ctx1 = intake_form(g); ctx2 = intake_form(g)
check("the form page passes the notice and the values once (a reload shows an empty form)", (ctx1.get("dup") or {}).get("ref") == "SYN-0003"
      and ctx1.get("values", {}).get("inventory") == "MNAR 2026.1.3" and ctx2.get("dup") is None and ctx2.get("values") == {})

# ------------------------------------------------------------------ 6. the page: the notice and the fields, both languages
from jinja2 import Environment
from markupsafe import escape
tpl_src = open(os.path.join(WB, "app", "templates", "intake.html"), encoding="utf-8").read()
notice = re.search(r"(\{% if dup %\}.*?</section>\{% endif %\})", tpl_src, re.S)
fields = re.search(r'(<dt><label for="photo_credit">.*?</select>)', tpl_src, re.S)
box = re.search(r'(<input type="checkbox" name="synthetic"[^>]*>)', tpl_src)
check("intake.html has the notice, the photograph's fields and the test box", bool(notice) and bool(fields) and bool(box))
env = Environment(autoescape=True)
page = env.from_string("\n".join(x.group(1) for x in (notice, fields, box) if x))
def render(lang, dup=None, values=None):
    return page.render(t=lambda k, **kw: i18n.t(lang, k, **kw) if kw else i18n.t(lang, k), dup=dup, values=values or {},
                       photo_holders=ns["PHOTO_HOLDERS"])
E = lambda lang, k, **kw: str(escape(i18n.t(lang, k, **kw)))
D = {"ref": "SYN-0003", "inventory": "MNAR 2026.1.3", "title": "Portrait de femme au chapeau", "status": "VALIDATED", "can_correct": True, "photo": True}
for lang in ("fr", "en"):
    keys = ("intake.dup", "intake.dup.rule", "intake.dup.change", "intake.dup.change.curator", "intake.dup.photo")
    check(f"[{lang}] the five strings exist, differ from the other language, and pass the wording guard's basics (no double space; French "
          "no-break spaces before : and inside « »)",
          all(i18n.t(lang, k) != k for k in keys) and all(i18n.t("fr", k) != i18n.t("en", k) for k in keys)
          and all("  " not in i18n.t(lang, k) for k in keys)
          and (lang == "en" or all(not re.search(r"[^\u00a0\u202f][:;!?]", i18n.t("fr", k).replace("{inv}", "x")) for k in keys)))
    h = render(lang, D)
    check(f"[{lang}] the notice: the number, the link to the record (its title and id), the rule, the curator's link to the correction form, "
          "and the photograph to choose again",
          E(lang, "intake.dup", inv="MNAR 2026.1.3") in h and '<a href="/objects/SYN-0003">Portrait de femme au chapeau (SYN-0003)</a>' in h
          and E(lang, "intake.dup.rule") in h and '<a href="/objects/SYN-0003/correct">' + E(lang, "act.correct") + "</a>" in h
          and E(lang, "intake.dup.photo") in h and E(lang, "intake.dup.change.curator") not in h)
    h = render(lang, dict(D, can_correct=False, photo=False))
    check(f"[{lang}] for a documentation officer: no correction link, the sentence that a curator corrects it from its page; no photograph line",
          "/correct" not in h and E(lang, "intake.dup.change.curator") in h and E(lang, "intake.dup.photo") not in h
          and '<a href="/objects/SYN-0003">' in h)
    check(f"[{lang}] no notice without a duplicate", 'id="intake-dup"' not in render(lang, None) and 'id="intake-dup"' in render(lang, D))
h = render("fr", dict(D, title="<b>x</b> & co"))
check("the record's title is escaped in the notice", "&lt;b&gt;x&lt;/b&gt; &amp; co" in h and "<b>x</b>" not in h)
h = render("en", None, {"photo_credit": "MNAR / atelier", "photo_licence": "CC0", "photo_rights_holder": "open_licence", "synthetic": ""})
check("the photograph's credit, licence and holder come back as typed; an unticked test box stays unticked",
      'value="MNAR / atelier"' in h and 'value="CC0"' in h and '<option value="open_licence" selected>' in h
      and '<option value="unknown" selected>' not in h and not re.search(r'name="synthetic" value="1" checked', h))
h = render("en", None, {})
check("an empty form as before: the holder 'unknown', the test box ticked, the credit and licence empty",
      '<option value="unknown" selected>' in h and re.search(r'name="synthetic" value="1" checked', h) is not None and 'value="MNAR' not in h)

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
