"""test_licence_decline.py: the rights officer can decline any waiting request.
Alex, 26 Oct 10:16, on E-05b's third walk: the tile "waiting for the rights officer" showed 5 - five requests the assistant assessed
"not licensable as it stands" - and their object pages offered nothing to do: the decide form showed only for a waiting RATE_CARD
request, so a waiting request of any other tier could never leave the count. The route (licence_decide) already declines any assessed,
undecided request with a reason; this is the page. Offline, with the code as written (main.py's fold, licence_requests, boards, can,
_check and the licence_decide route; object.html; i18n.py), in French and in English:
  1. a NOT_LICENSABLE, a NEEDS_DEPOSITOR and a NEEDS_CONSENT waiting request each show the reason field and Decline - no Sign - to the
     three roles that decide licences (RightsOfficer, HeadOfCollections, Admin), and the "not yours" line to everyone else;
  2. the reason's placeholder says what to write: why, and whom the requester should ask;
  3. a decline with a reason writes LicenceDeclined (its tier and reason) and the board's waiting count drops by one, declined +1;
     an empty reason is refused (err.reason) and nothing is written; Sign on such a request is still refused (lic.err.tier);
  4. the rate-card form is unchanged (Sign, and Decline with its own placeholder).
The route is driven without an event loop (what it awaits never suspends), so the suite needs no socket - on Windows either.
Run from the repository root:  python src/workbench/tests/test_licence_decline.py   (needs jinja2 only; no Azure package, no network)
"""
import datetime, json, os, re, sys, types
HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.dirname(HERE)
sys.path.insert(0, WB)
from jinja2 import Environment, FileSystemLoader
from app import i18n

ok = 0; fails = []
def check(name, cond):
    global ok
    if cond: ok += 1
    else: fails.append(name)

# main.py's read model and helpers, without FastAPI (as render_test.py loads them)
src = open(os.path.join(WB, "app", "main.py"), encoding="utf-8").read()
part = src[src.index("def fold("):src.index("# ----------------------------------------------------------------------------- pages")]
part += "\n" + src[src.index("def intray_lane("):src.index("def _safe_next(")]
part += "\n" + src[src.index("WORKBENCH_EVENTS = ("):src.index("def csrf_token(")] + "\n" + src[src.index("def merged_record("):src.index("def _proposal(")]
part += "\n" + src[src.index("WATCH_TERMS = ("):src.index("def _thumb(")]
part += "\n" + src[src.index("INFO_CATEGORIES = ("):src.index('@app.get("/information/new"')]
part += "\n" + src[src.index("# ----------------------------------------------------------------------------- v5.26 (12 Oct 2026 night): the visitor box"):src.index('@app.post("/objects/{ref}/rights")')]
ns = {"__builtins__": __builtins__, "os": os, "time": __import__("time"), "datetime": datetime, "_cache": {}, "_lock": None, "json": json, "Any": object,
      "CACHE_SECONDS": 30, "_events": lambda: [], "i18n": i18n, "re": re, "unicodedata": __import__("unicodedata"), "HTTPException": Exception}
exec(part.replace("def read_model", "def _unused_read_model"), ns)
fold, title_of = ns["fold"], ns["title_of"]

env = Environment(loader=FileSystemLoader(os.path.join(WB, "app", "templates")), autoescape=True)
env.globals.update({"label": i18n.label, "initials": i18n.initials, "conf_class": i18n.conf_class, "as_text": i18n.as_text, "RECORD_FIELDS": i18n.RECORD_FIELDS})
env.filters["ts"] = i18n.fmt_ts; env.filters["sep"] = i18n.sep; env.filters["actor"] = i18n.actor_name; env.filters["actor_kind"] = i18n.actor_kind
class U: path = "/objects"; query = ""
class R: url = U(); session = {}
def ctx(lang, user, **kw):
    base = {"request": R(), "app": "MNAR Workbench", "lang": lang, "t": lambda k, **a: i18n.t(lang, k, **a), "L": lambda kind, code: i18n.label(kind, code, lang),
            "user": user, "auth_mode": "persona", "here": "/objects", "theme": "light", "view": "table", "asset_v": "test", "nav_counts": {"proposals": 0},
            "today": "2026-10-26", "auto_refresh": False}
    base.update(kw); return base

# ------------------------------------------------------------------ the ledger: one object, four waiting requests (three that cannot be signed)
CACHET = {"type": "agent", "id": "cachet", "display": "Cachet - assistant des droits (niveau 3)"}
JULIEN_ACTOR = {"type": "person", "id": "julien@demo", "display": "Julien Costa", "roles": ["RightsOfficer"]}
REF = "LIC-068"
LEDGER = []
def ev(t, payload, actor=JULIEN_ACTOR):
    seq = max([e["seq"] for e in LEDGER] + [0]) + 1
    e = {"objectId": REF, "seq": seq, "type": t, "ts": f"2026-10-26T08:{seq:02d}:00Z", "actor": actor, "payload": payload}
    LEDGER.append(e); return e
def request(who, use, tier, fee=0.0):
    r = ev("LicenceRequested", {"requester": who, "use": use, "format": "web", "territory": "eu", "duration_months": 12})
    ev("LicenceAssessed", {"tier": tier, "fee_eur": fee, "needs_human": True, "issued_by_rule": False, "request_seq": r["seq"],
                           "reason": "Avis de l'assistant.", "reason_en": "The assistant's view.", "terms": "", "terms_en": ""}, actor=CACHET)
    return r["seq"]
ev("ObjectRegistered", {"ref": REF, "inventory": "OA 1070 (test)", "museum": "MNAR", "isSynthetic": True}, actor="loader")
ev("MetadataImported", {"record": {"inventory": "OA 1070 (test)", "title": "Ocelot couché (test)", "author": "anonyme", "date": "1900", "has_image": False}}, actor="loader")
S_NL = request("Agence Nord", "advertising", "NOT_LICENSABLE")
S_ND = request("Éditions du Nord", "editorial", "NEEDS_DEPOSITOR")
S_NC = request("Studio Ouest", "commercial", "NEEDS_CONSENT")
S_RC = request("Revue des Arts", "editorial", "RATE_CARD", 60.0)
def model():
    view, per_obj, counts = fold([dict(e) for e in LEDGER])
    return view, per_obj, counts

# ------------------------------------------------------------------ the route as written, with stand-ins (as test_intake_duplicates.py drives intake_submit)
class HTTPError(Exception):
    def __init__(self, status, detail=""): super().__init__(status, detail); self.status = status
class Redirect:
    def __init__(self, url, status_code=307): self.url = url; self.status_code = status_code
class Req:
    def __init__(self, user, lang="en"): self.user = user; self.session = {"csrf": "tok", "lang": lang}
WRITES = []
def write_event(ref, etype, payload, user, refresh=True, actor=None):
    WRITES.append({"ref": ref, "type": etype, "payload": payload})
    return ev(etype, payload, {"type": "person", "id": user["upn"], "display": user["name"], "roles": user["roles"]})
def read_model(force=False):
    view, per_obj, counts = model()
    return {"view": view, "events": per_obj}
rns = {"__builtins__": __builtins__, "app": types.SimpleNamespace(post=lambda *a, **k: (lambda fn: fn), get=lambda *a, **k: (lambda fn: fn)),
       "Request": object, "Form": lambda *a, **k: None, "HTTPException": HTTPError, "RedirectResponse": Redirect, "i18n": i18n,
       "lang_of": lambda r: r.session.get("lang", "fr"), "require_user": lambda r: r.user, "read_model": read_model, "write_event": write_event,
       "licence_requests": ns["licence_requests"], "money": ns.get("money") or (lambda v: float(v or 0)), "LANE_ROLES": ns["LANE_ROLES"],
       "_sign_paid": None, "_fail": lambda request, ref, ex: ("fail", repr(ex))}
exec(src[src.index("def can("):src.index("def csrf_token(")], rns)
exec(src[src.index("def _check("):src.index("def _container(")], rns)
start = src.index('@app.post("/objects/{ref}/licence/{req_seq}")')
exec(src[start:src.index("\n# -----", start)], rns)
decide, can = rns["licence_decide"], rns["can"]
def post(user, seq, action, reason, lang="en"):
    req = Req(user, lang)
    co = decide(req, REF, seq, action=action, reason=reason, csrf="tok")
    try:
        co.send(None)
    except StopIteration as stop:
        return req, stop.value
    except HTTPError as e:
        return req, ("http", e.status)
    return req, ("suspended", None)

# ------------------------------------------------------------------ 1-2. the page, for each role
PEOPLE = {"RightsOfficer": "Julien Costa", "HeadOfCollections": "Hélène Marchand", "Admin": "Admin", "Curator": "Margaux Delaunay",
          "DocumentationOfficer": "Samir Benhamou", "VisitorServices": "Claire Moreau"}
def user(role): return {"name": PEOPLE[role], "roles": [role], "upn": role.lower() + "@demo", "mode": "simulated"}
def page(u, lang):
    view, per_obj, counts = model(); rec = view[REF]
    return env.get_template("object.html").render(ctx(lang, u, rec=rec, record=rec.get("record") or {}, rec_status=rec.get("status"), proposals=[], source_museum=None,
                                                      events=per_obj.get(REF, []), title=title_of(rec, lang), lanes=rec["lanes"], rx=i18n.rights_texts(rec.get("rights_decision"), lang),
                                                      can_cat=False, can_validate=False, can_rights=False, can_prov=False, can_collection=False, can_lic=can(u, "lic"),
                                                      can_lic_request=True, licence_rows=ns["licence_requests"](rec), licensable=rec.get("licensable"), csrf="tok", done=None,
                                                      flash_error=None, rights_statuses=list(ns["DECISION_STATUSES"]), collection_statuses=ns["COLLECTION_STATUSES"]))
def items(html):
    """The licence register's items, in the order of the requests."""
    return [c.split("</li>")[0] for c in html.split('<li class="lic')[1:]]
WHY = {lang: i18n.t(lang, "act.lic.decline_why").replace("'", "&#39;") for lang in ("en", "fr")}
REASON = {lang: i18n.t(lang, "act.reason") for lang in ("en", "fr")}
def decline_only(it, seq, lang):
    return (f'action="/objects/{REF}/licence/{seq}"' in it and 'value="decline"' in it and f'placeholder="{WHY[lang]}"' in it
            and 'value="issue"' not in it and "/sign" not in it and i18n.t(lang, "act.lic.issue") not in it)
def notyours(it, lang):
    line = i18n.t(lang, "act.notyours", role=i18n.label("role", "RightsOfficer", lang)).replace("'", "&#39;")
    return line in it and "<form" not in it
DECIDERS, OTHERS = ("RightsOfficer", "HeadOfCollections", "Admin"), ("Curator", "DocumentationOfficer", "VisitorServices")
check("the roles that decide licences are unchanged: RightsOfficer, HeadOfCollections, Admin", ns["LANE_ROLES"]["lic"] == {"RightsOfficer", "HeadOfCollections", "Admin"})
view0, _, _ = model(); rows0 = ns["licence_requests"](view0[REF])
check("the register: four waiting requests, three that cannot be signed (NOT_LICENSABLE, NEEDS_DEPOSITOR, NEEDS_CONSENT) and one rate-card",
      [r["assessment"]["tier"] for r in rows0] == ["NOT_LICENSABLE", "NEEDS_DEPOSITOR", "NEEDS_CONSENT", "RATE_CARD"] and all(r["waits"] for r in rows0))
for lang in ("en", "fr"):
    for role in DECIDERS:
        it = items(page(user(role), lang))
        check(f"[{lang}] {role}: the NOT_LICENSABLE request shows the reason field and Decline, no Sign", decline_only(it[0], S_NL, lang))
        check(f"[{lang}] {role}: the NEEDS_DEPOSITOR request shows the reason field and Decline, no Sign", decline_only(it[1], S_ND, lang))
        check(f"[{lang}] {role}: the NEEDS_CONSENT request shows the same", decline_only(it[2], S_NC, lang))
    for role in OTHERS:
        it = items(page(user(role), lang))
        check(f"[{lang}] {role}: the three show the 'not yours' line, as a rate-card request does, and no form",
              notyours(it[0], lang) and notyours(it[1], lang) and notyours(it[2], lang) and notyours(it[3], lang))
rc_en, rc_fr = items(page(user("RightsOfficer"), "en"))[3], items(page(user("RightsOfficer"), "fr"))[3]
check("the rate-card form is unchanged: Sign (the paid licence's signing page) and Decline with its own placeholder, not the new one",
      f'href="/objects/{REF}/licence/{S_RC}/sign"' in rc_en and 'value="decline"' in rc_en and f'placeholder="{REASON["en"]}"' in rc_en and WHY["en"] not in rc_en
      and f'href="/objects/{REF}/licence/{S_RC}/sign"' in rc_fr and f'placeholder="{REASON["fr"]}"' in rc_fr and WHY["fr"] not in rc_fr)
check("the placeholder says what to write - why, and whom the requester should ask - in both languages",
      all(w in i18n.t("en", "act.lic.decline_why") for w in ("why", "whom the requester should ask", "the rights holder", "the depositor", "the photographer"))
      and all(w in i18n.t("fr", "act.lic.decline_why") for w in ("pourquoi", "à qui le demandeur doit s'adresser", "l'ayant droit", "le déposant", "le photographe"))
      and "\u00a0:" in i18n.t("fr", "act.lic.decline_why"))
check("the new string exists in French and in English", bool(i18n.S.get("act.lic.decline_why", {}).get("fr")) and bool(i18n.S.get("act.lic.decline_why", {}).get("en")))

# ------------------------------------------------------------------ 3. the decline, through the route as written
b0 = ns["boards"](*model())["museum"]["licensing"]
req, out = post(user("RightsOfficer"), S_NL, "decline", "   ", "fr")
check("an empty reason is refused (err.reason, in the reader's language) and nothing is written",
      not WRITES and req.session.get("flash_error") == i18n.t("fr", "err.reason") and isinstance(out, Redirect) and out.url.endswith("#lane-lic"))
req, out = post(user("RightsOfficer"), S_NL, "issue", "", "en")
check("Sign on a request that is not rate-card is still refused (lic.err.tier), nothing written", not WRITES and req.session.get("flash_error") == i18n.t("en", "lic.err.tier"))
req, out = post(user("Curator"), S_NL, "decline", "Pas de licence.", "en")
check("someone without the role cannot decline (403), nothing written", out == ("http", 403) and not WRITES)
REASON_TEXT = "  Les droits du photographe ne sont pas cédés : adressez-vous à l'agence photographique.  "
req, out = post(user("RightsOfficer"), S_NL, "decline", REASON_TEXT, "fr")
w = WRITES[-1] if WRITES else {}
check("a decline with a reason writes LicenceDeclined: the request, its tier, the reason trimmed, the role",
      len(WRITES) == 1 and w["type"] == "LicenceDeclined" and w["payload"] == {"request_seq": S_NL, "tier": "NOT_LICENSABLE", "reason": REASON_TEXT.strip(), "role": ["RightsOfficer"]}
      and isinstance(out, Redirect) and out.url == f"/objects/{REF}?done=lic_declined#lane-lic")
b1 = ns["boards"](*model())["museum"]["licensing"]
check("the board: waiting -1, declined +1, requests unchanged", b1["waiting"] == b0["waiting"] - 1 == 3 and b1["declined"] == b0["declined"] + 1 == 1 and b1["requests"] == b0["requests"] == 4)
it = items(page(user("RightsOfficer"), "en"))
check("the page after the decline: the request shows 'Request declined' with its reason and no form; the other three keep theirs",
      i18n.t("en", "lic.declined") in it[0] and "agence photographique" in it[0] and "<form" not in it[0]
      and decline_only(it[1], S_ND, "en") and decline_only(it[2], S_NC, "en") and f'href="/objects/{REF}/licence/{S_RC}/sign"' in it[3])
req, out = post(user("HeadOfCollections"), S_ND, "decline", "Accord du déposant à demander au ministère.", "en")
check("the head of collections declines the NEEDS_DEPOSITOR request the same way", len(WRITES) == 2 and WRITES[-1]["payload"]["tier"] == "NEEDS_DEPOSITOR"
      and ns["boards"](*model())["museum"]["licensing"]["waiting"] == 2)
req, out = post(user("RightsOfficer"), S_ND, "decline", "Encore.", "en")
check("a decided request cannot be declined twice (lic.err.state), nothing written", len(WRITES) == 2 and req.session.get("flash_error") == i18n.t("en", "lic.err.state"))
ver = re.search(r'^VERSION = "([^"]+)"', src, re.M).group(1)
check('the version line: v5.42.9 leads, in French with its no-break spaces, then v5.42.8 unchanged',
      (ver.startswith("v5.42.9 · 26 Oct 2026 · les licences (unité 68)\u00a0: ") or ((ver.startswith("v5.42.10 · 26 Oct 2026 · ") or ver.startswith("v5.42.11 · 26 Oct 2026 · ")) and " · v5.42.9 · 26 Oct 2026 · les licences (unité 68)\u00a0: " in ver)) and ver.index(" · v5.42.8 · 23 Oct 2026 · les licences (unité 66)") < ver.index(" · v5.42.7 · "))

print(f"{ok} ok, {len(fails)} failed")
for f in fails: print("FAILED:", f)
sys.exit(1 if fails else 0)
