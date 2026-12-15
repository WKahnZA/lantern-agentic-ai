"""test_licence_labels.py - unit 66 (Workbench v5.42.8, 23 Oct 2026): licence labels say what a person can do.
Alex's live walk for E-05b (23 Oct 15:50-15:53): the Dashboards' Licensing tile "awaiting signature" showed 6, but only one of its six
requests could be signed - the other five were assessed "not licensable as it stands" and wait for the rights officer to decline or refer
them. And once the rate-card licence was signed, its assessment still read "rate card - to sign" beside "Licence signed".
Offline, with the code as written (main.py's fold, licence_requests, boards, board_list and _cell; boards.html, board_list.html,
object.html and objects.html; i18n.py), in French and in English:
  1. a NOT_LICENSABLE request that waits for a person counts under the new label, "waiting for the rights officer"; the count's rule
     is unchanged (each waiting request needs a person) and the list's description says what each one waits for;
  2. the rate-card pill drops "to sign" once a person has decided - after LicenceIssued and after LicenceDeclined - on the object page
     and in the Dashboards' list of requests; while the request waits, it is unchanged;
  3. the labels exist in both languages, and the other tiers read as before.
No event loop and no socket. Run from the repository root:  python src/workbench/tests/test_licence_labels.py   (needs jinja2 only)
"""
import datetime, html as _html, json, os, re, sys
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
            "today": "2026-10-23", "auto_refresh": False}
    base.update(kw); return base

JULIEN = {"type": "person", "id": "julien@demo", "display": "Julien Costa", "roles": ["RightsOfficer"]}
CACHET = {"type": "agent", "id": "cachet", "display": "Cachet - assistant des droits (niveau 3)"}
REF = "LIC-066"
def ev(seq, t, payload, actor=JULIEN, minute=0):
    return {"objectId": REF, "seq": seq, "type": t, "ts": f"2026-10-23T13:{minute:02d}:00Z", "actor": actor, "payload": payload}
def requested(seq, who, use, m): return ev(seq, "LicenceRequested", {"requester": who, "use": use, "format": "print", "territory": "france", "duration_months": 36}, minute=m)
def assessed(seq, req, tier, m, fee=0.0): return ev(seq, "LicenceAssessed", {"tier": tier, "fee_eur": fee, "needs_human": True, "issued_by_rule": False, "request_seq": req,
                                                                             "reason": "Avis de l'assistant.", "reason_en": "The assistant's view.", "terms": "", "terms_en": ""}, actor=CACHET, minute=m)
LEDGER = [
    ev(1, "ObjectRegistered", {"ref": REF, "inventory": "MNAR 2026.66.1", "museum": "MNAR", "isSynthetic": True}, actor="loader"),
    ev(2, "MetadataImported", {"record": {"inventory": "MNAR 2026.66.1", "title": "Saint Thomas (test)", "author": "anonyme", "date": "1520", "has_image": False}}, actor="loader"),
    requested(3, "Éditions du Nord", "editorial", 1), assessed(4, 3, "RATE_CARD", 2, 60.0),                       # signed by a person
    ev(5, "LicenceIssued", {"licence_id": "LIC-LIC-066-0005", "tier": "RATE_CARD", "fee_eur": 60.0, "request_seq": 3, "issued_by_rule": False}, minute=3),
    requested(6, "Agence Nord", "advertising", 4), assessed(7, 6, "RATE_CARD", 5, 400.0),                         # declined by a person
    ev(8, "LicenceDeclined", {"request_seq": 6, "reason": "Usage publicitaire refusé."}, minute=6),
    requested(9, "Studio Ouest", "commercial", 7), assessed(10, 9, "NOT_LICENSABLE", 8),                          # waits: decline or refer
    requested(11, "Revue des Arts", "editorial", 9), assessed(12, 11, "RATE_CARD", 10, 60.0),                   # waits: to sign
]
view, per_obj, counts = fold([dict(e) for e in LEDGER])
rec = view[REF]
rows = ns["licence_requests"](rec)
by = {r["requester"]: r for r in rows}

# 1. what waits, and the label it counts under
check("the register: four requests - one signed, one declined, two waiting for a person (one NOT_LICENSABLE, one RATE_CARD)",
      len(rows) == 4 and not by["Éditions du Nord"]["waits"] and by["Éditions du Nord"]["decision"]["type"] == "LicenceIssued"
      and not by["Agence Nord"]["waits"] and by["Agence Nord"]["decision"]["type"] == "LicenceDeclined"
      and by["Studio Ouest"]["waits"] and by["Studio Ouest"]["assessment"]["tier"] == "NOT_LICENSABLE" and by["Revue des Arts"]["waits"])
board = ns["boards"](view, per_obj, counts)
check("the count's rule is unchanged: the tile counts both waiting requests, the NOT_LICENSABLE one included (each needs a person)",
      board["museum"]["licensing"]["waiting"] == 2)
BS = ns["BOARD_SETS"]
check("the tile's list is the same set: 'licences-waiting' lists the two waiting requests, the NOT_LICENSABLE one among them",
      BS["licences-waiting"]["label"] == "board.licensing.waiting" and BS["licences-waiting"]["n"](board) == 2)
lw = {lang: ns["board_list"](BS["licences-waiting"]["view"], "licences-waiting", view, per_obj, counts, lang, page=1) for lang in ("en", "fr")}
check("the list holds 2 rows, the NOT_LICENSABLE request among them", lw["en"]["count"] == 2 and len(lw["en"]["all_rows"]) == 2)
RIGHTS = {"name": "Julien Costa", "roles": ["RightsOfficer"], "upn": "julien@demo"}
bh = {lang: _html.unescape(env.get_template("boards.html").render(ctx(lang, RIGHTS, board=board, which="museum", museum=board["museum"], operator=board["operator"],
                                                                         active_tab="boards", insights_url="", version="t"))) for lang in ("en", "fr")}
NEW_EN, NEW_FR = "waiting for the rights officer", "en attente du/de la chargé·e des droits"
check("the Dashboards' tile, in English: 'waiting for the rights officer', never 'awaiting signature'", NEW_EN in bh["en"] and "awaiting signature" not in bh["en"])
check("the Dashboards' tile, in French: 'en attente du/de la chargé·e des droits', never 'à signer'", NEW_FR in bh["fr"] and "à signer" not in bh["fr"])
lh = {lang: _html.unescape(env.get_template("board_list.html").render(ctx(lang, RIGHTS, active_tab="boards", version="t", asof="2026-10-23T13:50:00+00:00", **lw[lang])))
      for lang in ("en", "fr")}
DESC_EN = "The requests waiting for the rights officer: rate-card ones to sign, the others to decline or refer to the rights holder, the oldest first."
DESC_FR = ("Les demandes qui attendent le/la chargé·e des droits\u00a0: celles au barème à signer, les autres à refuser ou à renvoyer vers l'ayant droit, "
           "la plus ancienne d'abord.")
check("the list's page, in English: its title and its description say what waits - a person's action - with both requests listed",
      NEW_EN in lh["en"] and DESC_EN in lh["en"] and "Studio Ouest" in lh["en"] and "Revue des Arts" in lh["en"] and "waiting for a signature" not in lh["en"])
check("the list's page, in French: the same", NEW_FR in lh["fr"] and DESC_FR in lh["fr"] and "Studio Ouest" in lh["fr"] and "attendent une signature" not in lh["fr"])
check("the state column of the list of all requests says 'waiting for the rights officer' for each waiting request (bl.lic.waits)",
      i18n.t("en", "bl.lic.waits") == NEW_EN and i18n.t("fr", "bl.lic.waits") == NEW_FR
      and [ns["_cell"]("lic_state", x, "en")["text"] for x in sorted(ns["board_list"](BS["licences"]["view"], "licences", view, per_obj, counts, "en", page=1)["all_rows"],
                                                                     key=lambda x: x["q"]["seq"]) if x["q"]["waits"]] == [NEW_EN, NEW_EN])
check("the queue's lane filter says who the requests wait for, in both languages (lane.filter.lic)",
      i18n.t("en", "lane.filter.lic") == "Licences waiting for the rights officer" and i18n.t("fr", "lane.filter.lic") == "Licences en attente du/de la chargé·e des droits")

# 2. the assessment once a person has decided
la = ns["board_list"](BS["licences"]["view"], "licences", view, per_obj, counts, "en", page=1)
tiers = {x["q"]["requester"]: ns["_cell"]("tier", x, "en")["text"] for x in la["all_rows"]}
tiers_fr = {x["q"]["requester"]: ns["_cell"]("tier", x, "fr")["text"] for x in ns["board_list"](BS["licences"]["view"], "licences", view, per_obj, counts, "fr", page=1)["all_rows"]}
check("the Dashboards' assessment column: 'rate card' after LicenceIssued and after LicenceDeclined; 'rate card — to sign' while it waits",
      tiers["Éditions du Nord"] == "rate card" and tiers["Agence Nord"] == "rate card" and tiers["Revue des Arts"] == "rate card — to sign"
      and tiers["Studio Ouest"] == "not licensable as it stands")
check("the same in French: 'au barème' once decided, 'au barème — à signer' while it waits",
      tiers_fr["Éditions du Nord"] == "au barème" and tiers_fr["Agence Nord"] == "au barème" and tiers_fr["Revue des Arts"] == "au barème — à signer"
      and tiers_fr["Studio Ouest"] == "non concédable en l'état")
def page(lang):
    return env.get_template("object.html").render(ctx(lang, RIGHTS, rec=rec, record=rec.get("record") or {}, rec_status=rec.get("status"), proposals=[], source_museum=None,
                                                      events=per_obj.get(REF, []), title=title_of(rec, lang), lanes=rec["lanes"], rx=i18n.rights_texts(rec.get("rights_decision"), lang),
                                                      can_cat=False, can_validate=False, can_rights=True, can_prov=False, can_collection=False, can_lic=True, can_lic_request=True,
                                                      licence_rows=rows, licensable=rec.get("licensable"), csrf="x", done=None, flash_error=None,
                                                      rights_statuses=list(ns["DECISION_STATUSES"]), collection_statuses=ns["COLLECTION_STATUSES"]))
pe, pf = page("en"), page("fr")
pill = lambda h, text: len(re.findall(r'<span class="pill lt-rate_card">' + re.escape(text) + "</span>", h))
check("the object page, in English: the signed and the declined requests' pills read 'rate card'; only the waiting one says 'to sign'",
      pill(pe, "rate card") == 2 and pill(pe, "rate card — to sign") == 1)
check("the object page, in French: 'au barème' twice, 'au barème — à signer' once", pill(pf, "au barème") == 2 and pill(pf, "au barème — à signer") == 1)
check("the object page still shows the decisions themselves beside the pills (signed; declined) and the NOT_LICENSABLE assessment as before",
      "LIC-LIC-066-0005" in pe and "not licensable as it stands" in pe and "non concédable en l&#39;état" in pf)

# 3. the labels: both languages, the other tiers unchanged, the rules untouched
check("the new and changed strings exist in French and in English",
      all(i18n.S[k].get("fr") and i18n.S[k].get("en") for k in ("board.licensing.waiting", "bl.lic.waits", "bl.what.licences-waiting", "lane.filter.lic"))
      and i18n.LABELS.get("lictier.decided", {}).get("RATE_CARD") == {"fr": "au barème", "en": "rate card"})
check("the decided labels fall back to the assessment's own for every other tier (open access, referred, consent, not licensable)",
      all(i18n.label("lictier.decided", c, l) == i18n.label("lictier", c, l) for c in ("OPEN_ACCESS", "REFERRED", "NEEDS_DEPOSITOR", "NEEDS_CONSENT", "NOT_LICENSABLE") for l in ("fr", "en"))
      and i18n.label("lictier", "RATE_CARD", "en") == "rate card — to sign" and i18n.label("lictier.decided", "", "en") == "—")
check("a label kind without a dot reads as before (no fallback), and an unknown code is still humanised",
      i18n.label("lictier", "SOMETHING_NEW", "en") == i18n.humanize("SOMETHING_NEW") and i18n.label("lictier.decided", "SOMETHING_NEW", "en") == i18n.humanize("SOMETHING_NEW"))
waits_rule = src[src.index('"waits": bool(a) and not d'):src.index('return _with_invoices(rec, out)')]
check("wording only: who waits is the same rule (the four tiers that need a person), and the rate-card role check is untouched",
      '("RATE_CARD", "NEEDS_DEPOSITOR", "NEEDS_CONSENT", "NOT_LICENSABLE")' in waits_rule and '"lic": {"RightsOfficer", "HeadOfCollections", "Admin"}' in src)
ver = re.search(r'^VERSION = "([^"]+)"', src, re.M).group(1)
check('the version line: v5.42.8 leads, in French with its no-break spaces, then v5.42.7 unchanged',
      (ver.startswith("v5.42.8 · 23 Oct 2026 · les licences (unité 66)\u00a0: ") or ((ver.startswith("v5.42.9 · 26 Oct 2026 · ") or ver.startswith("v5.42.10 · 26 Oct 2026 · ") or ver.startswith("v5.42.11 · 26 Oct 2026 · ")) and " · v5.42.8 · 23 Oct 2026 · les licences (unité 66)\u00a0: " in ver)) and "«\u00a0à signer\u00a0»" in ver.split(" · v5.42.7 · ")[0]
      and ver.index(" · v5.42.7 · 23 Oct 2026 · Nouvel objet (unité 61)") < ver.index(" · v5.42.6 · "))

print(f"{ok} ok, {len(fails)} failed")
for f in fails: print("FAILED:", f)
sys.exit(1 if fails else 0)
