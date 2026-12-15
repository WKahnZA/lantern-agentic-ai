"""Offline checks for unit 53 on the Workbench's pages (v5.42.0, 21 Oct 2026): the judge's mark beside each field of a proposal and
Maquette's groups by meaning - and, with every switch off, pages as v5.41.4 renders them. (Cachet's part was dropped, 21 Oct 13:23.)
Run from the repo root:  python src\\workbench\\tests\\test_model_steps_pages.py   (needs jinja2 only; no network; nothing written)
The read model is main.py's own fold(), loaded as render_test.py loads it (the source between its markers, without FastAPI).
"""
import os, re, sys, json, socket

ATTEMPTS = []
def _blocked(*a, **k):
    ATTEMPTS.append(repr(a[:1])[:60]); raise OSError("network blocked in test_model_steps_pages.py")
socket.create_connection = _blocked
socket.getaddrinfo = _blocked

HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.dirname(HERE)
sys.path.insert(0, WB); sys.path.insert(0, os.path.join(WB, "app"))
for _k in ("MAQUETTE_MODEL", "APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY"):
    os.environ.pop(_k, None)
from jinja2 import Environment, FileSystemLoader   # noqa: E402
from app import i18n                                # noqa: E402

src = open(os.path.join(WB, 'app', 'main.py'), encoding='utf-8').read()
part = src[src.index('def fold('):src.index('# ----------------------------------------------------------------------------- pages')]
part += '\n' + src[src.index('def intray_lane('):src.index('def _safe_next(')]
part += '\n' + src[src.index('WORKBENCH_EVENTS = ('):src.index('def csrf_token(')] + '\n' + src[src.index('def merged_record('):src.index('def _proposal(')]
part += '\n' + src[src.index('WATCH_TERMS = ('):src.index('def _thumb(')]
part += '\n' + src[src.index('INFO_CATEGORIES = ('):src.index('@app.get("/information/new"')]
part += '\n' + src[src.index('# ----------------------------------------------------------------------------- v5.26 (12 Oct 2026 night): the visitor box'):src.index('@app.post("/objects/{ref}/rights")')]
ns = {'__builtins__': __builtins__, 'os': os, 'time': __import__('time'), 'datetime': __import__('datetime'), '_cache': {}, '_lock': None, 'json': json, 'Any': object,
      'CACHE_SECONDS': 30, '_events': lambda: [], 'i18n': i18n, 're': re, 'unicodedata': __import__('unicodedata'), 'HTTPException': Exception}
exec(part.replace('def read_model', 'def _unused_read_model'), ns)
fold, title_of = ns["fold"], ns["title_of"]

env = Environment(loader=FileSystemLoader(os.path.join(WB, 'app', 'templates')), autoescape=True)
env.globals.update({"label": i18n.label, "initials": i18n.initials, "conf_class": i18n.conf_class, "as_text": i18n.as_text, "RECORD_FIELDS": i18n.RECORD_FIELDS})
env.filters["ts"] = i18n.fmt_ts; env.filters["sep"] = i18n.sep; env.filters["actor"] = i18n.actor_name; env.filters["actor_kind"] = i18n.actor_kind
class U: path = "/objects"; query = ""
class R: url = U(); session = {}
def ctx(lang, user, **kw):
    base = {"request": R(), "app": "MNAR Workbench", "lang": lang, "t": lambda k, **a: i18n.t(lang, k, **a), "L": lambda kind, code: i18n.label(kind, code, lang),
            "user": user, "auth_mode": "persona", "here": "/objects", "theme": "light", "view": "table", "asset_v": "test", "nav_counts": None, "today": "2026-10-21",
            "auto_refresh": False}
    base.update(kw); return base

passed = 0; failures = []
def check(name, cond, detail=""):
    global passed
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if cond: passed += 1
    else: failures.append(name)

CURATOR = {"name": "Margaux Delaunay", "roles": ["Curator"], "mode": "simulated"}
OFFICER = {"name": "Julien Costa", "roles": ["RightsOfficer"], "mode": "simulated"}
REF = "J-001"
A = {"type": "agent", "id": "loupe", "display": "Loupe - assistant de contrôle"}
def ev(seq, t, payload, actor=None, ts=None):
    return {"objectId": REF, "seq": seq, "type": t, "ts": ts or f"2026-10-21T10:0{seq % 10}:00Z", "actor": actor or {"type": "agent", "id": "folio"}, "payload": payload}
BASE = [ev(1, "ObjectRegistered", {"inventory": "J1", "museum": "MNAR"}, "loader"),
        ev(2, "MetadataImported", {"record": {"inventory": "J1", "title": "La Vache qui s'abreuve", "author": "Berchem (1620-1683)", "date": "1650", "description": "Une vache s'abreuve."}}, "loader"),
        ev(3, "AssistantsRequested", {}, {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay"}),
        ev(4, "MetadataProposed", {"proposal": {"title_display": {"value": "La Vache qui s'abreuve", "confidence": 0.95, "source_fields": ["title"]},
                                                "date_normalised": {"value": "1650", "confidence": 0.8, "source_fields": ["date"]},
                                                "description": {"value": "Une vache s'abreuve près d'un moulin.", "confidence": 0.7, "source_fields": ["description"]}},
                                   "data_quality_flags": [], "needs_human": True}, None)]
RULES = {"checked_seq": 4, "verdict": "clear", "flags": [], "checker": "loupe-v0.1-deterministic", "via": "agent-host",
         "note": {"fr": "Relecture de la proposition contre la notice source.", "en": "The proposal read against the source record."}}
RUNNING = {**RULES, "judge": {"status": "running", "budget_s": 45.0, "switch": "LOUPE_JUDGE"}}
JFLAG = {"code": "judge_embellished", "field": "description", "by": "judge", "fr": "« description » : le juge ne le trouve pas dans ses sources (la valeur ajoute un détail que les sources ne donnent pas)",
         "en": "'description': the judge does not find it in its sources (the value adds detail the sources do not give)"}
DONE = {**RULES, "verdict": "needs_attention", "flags": [JFLAG], "rules_verdict": "clear", "revises_seq": 5, "checker": "loupe-v0.2-rules+judge",
        "judge": {"status": "done", "runtime": "model:gpt-5.4", "route": "gateway", "seconds": 7.24, "budget_s": 45.0,
                  "marks": {"title_display": {"mark": "yes", "failure_mode": None, "why": "Copied from the title."},
                            "date_normalised": {"mark": "cannot_tell", "failure_mode": None, "why": ""},
                            "description": {"mark": "no", "failure_mode": "embellished", "why": "The mill is in no source."}},
                  "counts": {"yes": 1, "no": 1, "cannot_tell": 1, "no_verdict": 0}}}
NOTRUN = {**RULES, "rules_verdict": "clear", "revises_seq": 5, "judge": {"status": "did_not_run", "runtime": "rules", "kind": "timeout", "why_not": "no answer within 45 s", "seconds": 45.0}}


def object_page(events, lang, user=CURATOR):
    view, per_obj, _ = fold(events)
    rec = view[REF]; record = rec.get("record") or {}
    checks = rec.get("checks") or {}
    proposals = [{**p, "rows": i18n.proposal_rows(record, p.get("proposal") or {}, lang), "flags": [], "check": checks.get(int(p.get("seq") or 0)),
                  "tools": []} for p in rec.get("proposals", [])]
    return env.get_template("object.html").render(ctx(lang, user, rec=rec, record=record, rec_status=rec.get("status"), proposals=proposals, source_museum=None,
                                                      events=per_obj.get(REF, []), title=title_of(rec, lang), info_note=None, lanes=rec["lanes"],
                                                      rx=i18n.rights_texts(rec.get("rights_decision"), lang), can_cat=True, can_validate=True, can_rights=False,
                                                      can_prov=True, can_collection=True, csrf="t", done=None, flash_error=None,
                                                      rights_statuses=list(ns["DECISION_STATUSES"]) if "DECISION_STATUSES" in ns else [], collection_statuses=(),
                                                      licence_rows=ns["licence_requests"](rec), can_lic=user is OFFICER, can_lic_request=True))


def plain(html):
    """The page's text: tags out (nothing in their place), runs of ASCII white space as one space - a no-break space stays itself."""
    return re.sub(r"[ \t\r\n]+", " ", re.sub(r"<[^>]+>", "", html)).replace("&#39;", "'").replace("&amp;", "&").replace("&nbsp;", "\u00a0")

# ============================================================================= 1. the judge's mark beside each field
off = {l: object_page(BASE + [ev(5, "ProposalChecked", RULES, A)], l) for l in ("fr", "en")}
check("off (a check without 'judge', as v0.7.6 writes it): no judge mark and no judge note on the page, both languages",
      all('class="judge' not in h and "judge-note" not in h for h in off.values()))
run = {l: object_page(BASE + [ev(5, "ProposalChecked", RUNNING, A)], l) for l in ("fr", "en")}
check("the judge reading: 'being checked' beside every field of the proposal, and the check line says it reads (at most 45 s)",
      run["en"].count("being checked") == 3 and run["fr"].count("relecture en cours") == 3
      and "the judge is reading each field (at most 45 s)" in plain(run["en"]) and "le juge relit chaque champ (au plus 45\u00a0s)" in plain(run["fr"]))
done = {l: object_page(BASE + [ev(5, "ProposalChecked", RUNNING, A), ev(6, "ProposalChecked", DONE, A)], l) for l in ("fr", "en")}
pe, pf = plain(done["en"]), plain(done["fr"])
check("the judge done: its mark beside each field - in its sources · cannot tell · not in its sources, with the fault named",
      "Judge: in its sources" in pe and "Judge: the judge cannot tell" in pe and "Judge: not in its sources · a detail added" in pe
      and "being checked" not in pe)
check("... in French with the no-break space before the colon, and the decimal comma in the time",
      "Juge\u00a0: dans ses sources" in pf and "Juge\u00a0: pas dans ses sources · un détail ajouté" in pf and "relue aussi par le juge (model:gpt-5.4, 7,2\u00a0s)" in pf)
check("... the check line shows the judge's flag beside the rules' verdict, and its one line as the mark's tooltip",
      "look before you validate" in pe and "the judge does not find it in its sources" in pe and 'title="The mill is in no source."' in done["en"])
nr = {l: plain(object_page(BASE + [ev(5, "ProposalChecked", RUNNING, A), ev(6, "ProposalChecked", NOTRUN, A)], l)) for l in ("fr", "en")}
check("the judge did not run: one plain line, the rules' verdict stands - no mark beside the fields",
      "the judge did not read this proposal (no answer in time): the rules' verdict stands" in nr["en"] and "Judge:" not in nr["en"]
      and "le juge n'a pas relu cette proposition (pas de réponse dans le temps imparti)\u00a0: le verdict des règles s'applique" in nr["fr"])

# ============================================================================= 2. the inscription read on the photograph, and the licences untouched
PHOTO = {**DONE, "judge": {**DONE["judge"], "marks": {**DONE["judge"]["marks"], "title_display": {"mark": "cannot_tell", "failure_mode": None, "why": "the photograph, to confirm",
                                                                                                    "photo": True, "judge_said": {"faithful": "no", "cited": "no", "failure_mode": "photograph_claim"}}}}}
ph = {l: plain(object_page(BASE + [ev(5, "ProposalChecked", RUNNING, A), ev(6, "ProposalChecked", PHOTO, A)], l)) for l in ("fr", "en")}
check("a field read on the photograph: 'the judge cannot tell · read on the photograph, to confirm', in both languages",
      "Judge: the judge cannot tell · read on the photograph, to confirm" in ph["en"] and "Juge\u00a0: le juge ne peut pas dire · lue sur la photographie, à confirmer" in ph["fr"])
check("no trace of a purpose reading on the pages (Cachet stays the rights engine, rules only)",
      not any("purpose_read" in open(os.path.join(WB, "app", "templates", f), encoding="utf-8").read() for f in os.listdir(os.path.join(WB, "app", "templates")))
      and not os.path.exists(os.path.join(WB, "app", "templates", "_purpose_read.html")) and "lic.purpose" not in open(os.path.join(WB, "app", "i18n.py"), encoding="utf-8").read())

# ============================================================================= 3. Maquette's groups on the plan page
import maquette as M
M.TARIFF_FILE = os.path.join(HERE, "no-such-dir", "loan-tariff.json")
PD = {"rights_status": "PUBLIC_DOMAIN", "exhibition_code": "EXHIBIT_FREE", "metadata_licence_code": "TEXT_PUBLISHABLE"}
RECS = [{"objectId": r, "status": "PUBLISHED", "rights_decision": PD, "record": {"title": t, "author": "Berchem", "date": "1650", "domain": "arts graphiques", "technique": "eau-forte",
         "school": "Pays-Bas", "description": d}} for r, t, d in (("P1", "Paysage avec vaches", "vaches au bord d'une rivière"), ("P2", "Le berger", "troupeau"), ("P5", "Troupeau au gué", "gué"))]
G = [{"title": "Troupeaux au bord de l'eau", "reason": "Des bêtes près de l'eau.", "fields": ["description", "title"], "works": ["P1", "P5"],
      "rows": [{"ref": r["objectId"], "title": r["record"]["title"], "author": "Berchem", "date": "1650", "feasibility": M.feasibility(r, "eu")} for r in RECS if r["objectId"] in ("P1", "P5")]},
     {"title": "Le berger", "reason": "", "fields": [], "works": ["P2", "P1"], "rows": []}]
MEANING = {"status": "ok", "groups": G, "candidates": 3, "candidates_from": "research index vectors", "runtime": "model:gpt-5.4", "seconds": 6.4, "dropped": {"not_a_candidate": 1, "repeated": 0}}
loans = M.loans_overview(RECS, lambda r: [])
def plan(lang, **kw):
    base = dict(rows=[], summary=None, dossier=None, loans=loans, theme="vaches", destination="eu", k=10, domain="", year_from="", year_to="", theme_period=None,
                title_of=lambda r: r, active_tab="plan", maquette_version=M.VERSION, can_loan_request=True, can_loan=True, csrf="t", flash_ok=None, flash_error=None)
    base.update(kw)
    return env.get_template("plan.html").render(ctx(lang, CURATOR, **base))
p0 = plan("en")
check("off (meaning None, no works): the plan page has no groups block and no group note", 'id="meaning"' not in p0 and "meaning-fallback" not in p0 and "group-inuse" not in p0)
p1, p1f = plan("en", meaning=MEANING), plan("fr", meaning=MEANING)
check("on: 'Groups by meaning' - each group's title, its reason, the fields read, its works with the rules' feasibility",
      "Groups by meaning" in plain(p1) and "Troupeaux au bord de l'eau" in plain(p1) and "Des bêtes près de l'eau." in plain(p1)
      and "Fields read: " in plain(p1) and p1.count('class="pill pf pf-') >= 2 and "Maquette read 3 published works close to the theme" in plain(p1))
check("on: a reason withheld by the rules says so", "reason withheld, because it quoted words the records do not hold" in plain(p1))
check("on: the runtime, the time and what the rules set aside are shown under the groups",
      "candidates found by the research index · model:gpt-5.4 · 6.4 s · set aside by the rules: 1" in plain(p1) and "écartés par les règles\u00a0: 1" in plain(p1f))
check("on: each group can be taken to the dossier (its works in the address, back to the dossier)",
      'href="/plan?theme=vaches&destination=eu&k=10&domain=&year_from=&year_to=&works=P1%2CP5#dossier"' in p1 and "No work matches" not in plain(p1))
fb = plan("en", meaning={"status": "fallback", "kind": "timeout", "why_not": "no answer within 15 s", "runtime": "rules"})
check("on, the model late: one plain note - the list below groups by words, as before", "The groups by meaning did not come (no answer in time). The list below groups by words, as before." in plain(fb)
      and 'id="meaning"' not in fb)
rows = M.rows_for_refs(["P1", "P5"], RECS, "eu"); summ = M.summary(rows); doss = M.dossier(rows, {r["objectId"]: r for r in RECS}, "eu", {})
pw = plan("en", rows=rows, summary=summ, dossier=doss, works="P1,P5")
check("a group taken to the dossier: the note says so with a way back; the CSV links and both forms carry the group's works",
      "The dossier covers the 2 works of a group Maquette proposed." in plain(pw) and "Back to the whole list" in plain(pw)
      and pw.count('name="works" value="P1,P5"') == 2 and pw.count("works=P1%2CP5") >= 2)

# ============================================================================= 4. main.py: the routes as written
check('main.py v5.42.0 leads its version line, or follows a later version merged on top, in French with its no-break space; v5.41.4 follows',
      re.search(r'^VERSION = "(?:v5\.4[2-9]\.[1-9][^"]*? · )?v5\.42\.0 · 21 Oct 2026 · deux assistants lisent avec un modèle, chacun derrière son interrupteur \(éteint par défaut\)\u00a0: ', src, re.M) is not None
      and " · v5.41.4 · 21 Oct 2026 · " in src.split('VERSION = "')[1].split('"')[0])
blk = src[src.index("# ----------------------------------------------------------------------------- v5.42.0 BEGIN"):src.index("# ----------------------------------------------------------------------------- v5.42.0 END")]
nsb = {"__builtins__": __builtins__}
exec(compile(blk, "main.py v5.42.0 block", "exec"), nsb)
check("off: maquette_meaning() returns nothing and calls nothing when MAQUETTE_MODEL is not set", nsb["maquette_meaning"](M, "vaches", RECS, None, None, "en", "eu") is None and not ATTEMPTS)
check("plan_rows(): a group's works by the rules' rows, else the shortlist exactly as before",
      [r["ref"] for r in nsb["plan_rows"](M, "P5,P1", "x", RECS, "eu", 10, None, None)] == ["P5", "P1"]
      and nsb["plan_rows"](M, "", "vaches", RECS, "eu", 10, None, None) == M.shortlist("vaches", RECS, destination="eu", k=10, period=None, domain=None))
check("the page, the CSV and the loan request share the rows: plan_rows in the CSV and the loan request, ?works= on the page and the CSV",
      src.count("rows = plan_rows(maquette, ") == 2 and 'year_to: str = "", works: str = ""):' in src and src.count('works: str = ""') >= 2
      and '**({"works": g("works")} if g("works") else {})' in src)
check("the plan page asks for groups by meaning only with a theme and no group chosen",
      'if (theme.strip() and not refs) else None' in src and "meaning=meaning, works=\",\".join(refs)" in src)

print(f"network attempts: {len(ATTEMPTS)}")
check("no network attempt", ATTEMPTS == [])
print(f"{passed} ok, {len(failures)} failed")
sys.exit(1 if failures else 0)
