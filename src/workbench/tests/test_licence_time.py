"""test_licence_time.py: the licence time tile tells the two paths apart.
E-05b walked live (26 Oct 12:57): the Dashboards' Licensing section read "0.0 h from request to licence (median)" over two licences - the
open-access one the assistant issued at once (0.0 h) and the rate-card one a person signed (requested 21 Oct 15:24, signed 23 Oct, about
46.5 h). boards()' pct(xs, 0.5) takes the value at rank int(round(0.5 x (n - 1))), and with two values that is the lower one, so the tile
read as if every licence were immediate. Offline, with the code as written (main.py's fold, boards, BOARD_SETS and board_list; boards.html
and board_list.html; i18n.py; eval/licensing_report.py's median), in French and in English:
  1. two licences (0.0 h by the assistant, 46.5 h by a person) give 0.0 h for the assistant and 46.5 h for a person, each with its count,
     and no figure over both paths;
  2. each tile's list shows its own licences, and its value is that list's median;
  3. three licences on one path give their middle value; four give the mean of the middle two; none gives no figure;
  4. the labels exist in both languages; the counts, fees and revenue are unchanged; the report states the same figures by the same rule;
     the board's other medians (pct(.., 0.5)) are not touched here.
No event loop and no socket. Run from the repository root:  python src/workbench/tests/test_licence_time.py   (needs jinja2 only)
"""
import datetime, html as _html, importlib.util, json, os, re, statistics, sys
HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(WB))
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
fold, BS = ns["fold"], ns["BOARD_SETS"]

env = Environment(loader=FileSystemLoader(os.path.join(WB, "app", "templates")), autoescape=True)
env.globals.update({"label": i18n.label, "initials": i18n.initials, "conf_class": i18n.conf_class, "as_text": i18n.as_text, "RECORD_FIELDS": i18n.RECORD_FIELDS})
env.filters["ts"] = i18n.fmt_ts; env.filters["sep"] = i18n.sep; env.filters["actor"] = i18n.actor_name; env.filters["actor_kind"] = i18n.actor_kind
class U: path = "/boards"; query = ""
class R: url = U(); session = {}
def ctx(lang, user, **kw):
    base = {"request": R(), "app": "MNAR Workbench", "lang": lang, "t": lambda k, **a: i18n.t(lang, k, **a), "L": lambda kind, code: i18n.label(kind, code, lang),
            "user": user, "auth_mode": "persona", "here": "/boards", "theme": "light", "view": "table", "asset_v": "test", "nav_counts": {"proposals": 0},
            "today": "2026-10-26", "auto_refresh": False}
    base.update(kw); return base
JULIEN = {"type": "person", "id": "julien@demo", "display": "Julien Costa", "roles": ["RightsOfficer"]}
CACHET = {"type": "agent", "id": "cachet", "display": "Cachet - assistant des droits (niveau 3)"}
RIGHTS = {"name": "Julien Costa", "roles": ["RightsOfficer"], "upn": "julien@demo"}
T0 = datetime.datetime(2026, 10, 21, 15, 24, tzinfo=datetime.timezone.utc)
def iso(dt): return dt.isoformat().replace("+00:00", "Z")

def ledger(licences, declined=0):
    """One real object per licence: requested at T0, assessed, then issued after `hours` - by the assistant (open access, by rule) or signed by a
    person (rate card, 60 EUR). `declined` more objects with a rate-card request a person declined (no time: no licence)."""
    evs = []
    def obj(ref, k):
        evs.append({"objectId": ref, "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-01T09:00:00Z", "actor": "loader", "payload": {"ref": ref, "inventory": f"LT {k}", "museum": "MNAR", "isSynthetic": False}})
        evs.append({"objectId": ref, "seq": 2, "type": "MetadataImported", "ts": "2026-10-01T09:00:01Z", "actor": "loader", "payload": {"record": {"inventory": f"LT {k}", "title": f"Oeuvre {k}", "has_image": False}}})
    for k, (path, hours) in enumerate(licences, 1):
        ref = f"LT-{k:03d}"; obj(ref, k)
        rule = path == "assistant"
        evs.append({"objectId": ref, "seq": 3, "type": "LicenceRequested", "ts": iso(T0), "actor": JULIEN, "payload": {"requester": f"Demandeur {k}", "use": "education" if rule else "editorial", "format": "web", "territory": "france", "duration_months": 36}})
        evs.append({"objectId": ref, "seq": 4, "type": "LicenceAssessed", "ts": iso(T0 + datetime.timedelta(seconds=8)), "actor": CACHET,
                    "payload": {"tier": "OPEN_ACCESS" if rule else "RATE_CARD", "fee_eur": 0.0 if rule else 60.0, "needs_human": not rule, "issued_by_rule": rule, "request_seq": 3}})
        evs.append({"objectId": ref, "seq": 5, "type": "LicenceIssued", "ts": iso(T0 + datetime.timedelta(hours=hours)), "actor": CACHET if rule else JULIEN,
                    "payload": {"licence_id": f"LIC-{ref}-0005", "tier": "OPEN_ACCESS" if rule else "RATE_CARD", "fee_eur": 0.0 if rule else 60.0, "request_seq": 3, "issued_by_rule": rule}})
    for j in range(declined):
        ref = f"LD-{j:03d}"; obj(ref, 900 + j)
        evs.append({"objectId": ref, "seq": 3, "type": "LicenceRequested", "ts": iso(T0), "actor": JULIEN, "payload": {"requester": "Agence", "use": "advertising", "format": "web", "territory": "eu", "duration_months": 12}})
        evs.append({"objectId": ref, "seq": 4, "type": "LicenceAssessed", "ts": iso(T0), "actor": CACHET, "payload": {"tier": "RATE_CARD", "fee_eur": 400.0, "needs_human": True, "issued_by_rule": False, "request_seq": 3}})
        evs.append({"objectId": ref, "seq": 5, "type": "LicenceDeclined", "ts": iso(T0 + datetime.timedelta(hours=2)), "actor": JULIEN, "payload": {"request_seq": 3, "reason": "Refusé."}})
    return evs
def board_of(evs):
    view, per_obj, counts = fold([dict(e) for e in evs])
    return (view, per_obj, counts), ns["boards"](view, per_obj, counts)
def lst(model, key, lang="en"):
    return ns["board_list"]("museum", key, *model, lang, page=1)
def page(b, lang):
    return _html.unescape(env.get_template("boards.html").render(ctx(lang, RIGHTS, board=b, which="museum", museum=b["museum"], operator=b["operator"],
                                                                      active_tab="boards", insights_url="", version="t")))
def list_page(l, lang):
    return _html.unescape(env.get_template("board_list.html").render(ctx(lang, RIGHTS, active_tab="boards", version="t", asof="2026-10-26T11:00:00+00:00", **l)))
def tile(html, key):
    m = re.search(r'id="tile-' + re.escape(key) + r'">(.*?)</a>', html, re.S)
    return re.sub(r"<[^>]+>", " ", m.group(1)) if m else ""

# ------------------------------------------------------------------ 1. the live case: 0.0 h by the assistant, 46.5 h by a person
model, b = board_of(ledger([("assistant", 8 / 3600), ("person", 46.5)]))
lic = b["museum"]["licensing"]
check("two licences, one per path: the assistant 0.0 h (n 1), a person 46.5 h (n 1)",
      (lic["hours_by_assistant"], lic["n_by_assistant"], lic["hours_by_person"], lic["n_by_person"]) == (0.0, 1, 46.5, 1))
check("no figure over both paths: the board has no overall median (the old 'median_hours', which read 0.0 h here)",
      "median_hours" not in lic and not any(k for k in lic if "median" in k))
for lang, rule_words, person_words in (("en", "from request to licence issued by the assistant (median of 1)", "from request to licence signed by a person (median of 1)"),
                                       ("fr", "de la demande à la licence délivrée par l'assistant (médiane de 1)", "de la demande à la licence signée par une personne (médiane de 1)")):
    h = page(b, lang)
    ta, tp = tile(h, "licence-hours-assistant"), tile(h, "licence-hours-person")
    check(f"[{lang}] the Dashboards show two time tiles: '0.0 h' for the assistant, '46.5 h' for a person, each with its words and count",
          "0.0 h" in ta and rule_words in ta and "46.5 h" in tp and person_words in tp)
    check(f"[{lang}] the old single tile and its words are gone", 'id="tile-licence-hours"' not in h and "h from request to licence (median)" not in h
          and "h de la demande à la licence (médiane)" not in h)
    check(f"[{lang}] each tile opens its own list", 'href="/boards/museum/licence-hours-assistant"' in h and 'href="/boards/museum/licence-hours-person"' in h)

# ------------------------------------------------------------------ 2. each list: its own licences, its value the list's median
la, lp = lst(model, "licence-hours-assistant"), lst(model, "licence-hours-person")
check("the assistant's list holds only the licence the assistant issued, and reads 0.0 h",
      la["count"] == 1 and all(x["d"].get("issued_by_rule") for x in la["all_rows"]) and la["value"] == "0.0 h")
check("a person's list holds only the licence a person signed, and reads 46.5 h",
      lp["count"] == 1 and not any(x["d"].get("issued_by_rule") for x in lp["all_rows"]) and lp["value"] == "46.5 h")
for lang in ("en", "fr"):
    hp = list_page(lst(model, "licence-hours-person", lang), lang)
    check(f"[{lang}] the list page shows its value, its title with the count, its own sentence, and the one row with its hours",
          "46.5 h" in hp and i18n.t(lang, "board.licensing.hours.person", n=1) in hp and i18n.t(lang, "bl.what.licence-hours-person") in hp
          and hp.count("<tr data-ref=") == 1 and "Demandeur 2" in hp and "Demandeur 1" not in hp)

# ------------------------------------------------------------------ 3. three, four and none on one path
model3, b3 = board_of(ledger([("person", 2.0), ("person", 10.0), ("person", 50.0)]))
check("three licences signed by a person (2, 10 and 50 h): their middle value, 10.0 h (n 3); nothing for the assistant",
      (b3["museum"]["licensing"]["hours_by_person"], b3["museum"]["licensing"]["n_by_person"]) == (10.0, 3)
      and b3["museum"]["licensing"]["hours_by_assistant"] is None and lst(model3, "licence-hours-person")["value"] == "10.0 h")
model4, b4 = board_of(ledger([("person", 1.0), ("person", 3.0), ("person", 7.0), ("person", 40.0)]))
check("four licences signed by a person (1, 3, 7 and 40 h): the mean of the middle two, 5.0 h (n 4) - never the lower one, 3.0 h",
      (b4["museum"]["licensing"]["hours_by_person"], b4["museum"]["licensing"]["n_by_person"]) == (5.0, 4) and lst(model4, "licence-hours-person")["value"] == "5.0 h")
model5, b5 = board_of(ledger([("assistant", 0.01), ("assistant", 0.02), ("assistant", 30.0), ("assistant", 0.03)]))
check("four on the assistant's path (0.01, 0.02, 0.03 and 30 h): 0.0 h, the mean of the middle two rounded to 0.1", b5["museum"]["licensing"]["hours_by_assistant"] == 0.0)
model0, b0 = board_of(ledger([], declined=2))
l0 = b0["museum"]["licensing"]
check("no licence issued (two declined): no figure on either path, counts 0", (l0["hours_by_assistant"], l0["n_by_assistant"], l0["hours_by_person"], l0["n_by_person"]) == (None, 0, None, 0))
for lang in ("en", "fr"):
    h0 = page(b0, lang)
    check(f"[{lang}] with no licence, each tile shows '—' and says there is none yet; each list reads '—'",
          "—" in tile(h0, "licence-hours-assistant") and i18n.t(lang, "board.licensing.hours.assistant.none") in tile(h0, "licence-hours-assistant")
          and "—" in tile(h0, "licence-hours-person") and i18n.t(lang, "board.licensing.hours.person.none") in tile(h0, "licence-hours-person")
          and lst(model0, "licence-hours-assistant", lang)["value"] == "—" and lst(model0, "licence-hours-person", lang)["value"] == "—")

# ------------------------------------------------------------------ 4. the words, the rest of the section, the report, the scope
KEYS = ("board.licensing.hours.assistant", "board.licensing.hours.assistant.none", "board.licensing.hours.person", "board.licensing.hours.person.none",
        "bl.what.licence-hours-assistant", "bl.what.licence-hours-person")
check("the new strings exist in French and in English", all(i18n.S[k].get("fr") and i18n.S[k].get("en") for k in KEYS))
check("the list sentences say how the median is read for an even count, in both languages",
      "the mean of the middle two when their number is even" in i18n.t("en", "bl.what.licence-hours-person")
      and "la moyenne des deux du milieu quand leur nombre est pair" in i18n.t("fr", "bl.what.licence-hours-person"))
model6, b6 = board_of(ledger([("assistant", 0.0), ("person", 46.5)], declined=1))
l6 = b6["museum"]["licensing"]
check("the licence counts, fees and revenue are unchanged: 3 requests, 1 open-access issued, 1 rate-card signed, 1 declined, 0 waiting, 60 EUR in fees, no invoice",
      (l6["requests"], l6["issued_open"], l6["issued_card"], l6["declined"], l6["waiting"], l6["fees_eur"], l6["invoices"]) == (3, 1, 1, 1, 0, 60.0, 0))
check("the licence events the Workbench writes are unchanged: the person's three, the assistant's two not on its allow-list",
      all(t in ns["WORKBENCH_EVENTS"] for t in ("LicenceRequested", "LicenceIssued", "LicenceDeclined")) and not any(t in ns["WORKBENCH_EVENTS"] for t in ("LicenceAssessed", "LicenceRevoked")))
rep_path = os.path.join(REPO, "eval", "licensing_report.py")
spec = importlib.util.spec_from_file_location("_licence_time_report", rep_path); rep = importlib.util.module_from_spec(spec); spec.loader.exec_module(rep)
cases = [[0.0022], [46.5], [2.0, 10.0, 50.0], [1.0, 3.0, 7.0, 40.0], []]
check("the licensing report states the same figure by the same rule: its median_hours equals statistics.median to 0.1, None when empty",
      [rep.median_hours(xs) for xs in cases] == [(round(statistics.median(xs), 1) if xs else None) for xs in cases] == [0.0, 46.5, 10.0, 5.0, None]
      and not hasattr(rep, "board_pct") and rep.VERSION.startswith("licensing-report-v1.3-2026-10-26"))
check("only this figure changes here: the operator view's other medians keep pct(.., 0.5) (listed for review)",
      '"total_p50_s": pct(runs, 0.5)' in src and '"folio_p50_s": pct(folio_s, 0.5)' in src and "def pct(xs, q):" in src)
ver = re.search(r'^VERSION = "([^"]+)"', src, re.M).group(1)
check('the version line: v5.42.10 leads, in French with its no-break spaces, then v5.42.9 unchanged',
      (ver.startswith("v5.42.10 · 26 Oct 2026 · les licences (unité 70)\u00a0: ")
       or (ver.startswith("v5.42.11 · 26 Oct 2026 · ") and " · v5.42.10 · 26 Oct 2026 · les licences (unité 70)\u00a0: " in ver)) and "«\u00a00,0\u00a0h\u00a0»" in ver.split(" · v5.42.9 · ")[0]
      and ver.index(" · v5.42.9 · 26 Oct 2026 · les licences (unité 68)") < ver.index(" · v5.42.8 · "))

print(f"{ok} ok, {len(fails)} failed")
for f in fails: print("FAILED:", f)
sys.exit(1 if fails else 0)
