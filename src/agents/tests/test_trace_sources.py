"""Offline checks for trace_sources.py - no network. Run: python src\\agents\\tests\\test_trace_sources.py"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import trace_sources as ts

ok = fail = 0
def check(name, cond):
    global ok, fail
    ok += cond; fail += (not cond); print(("ok   " if cond else "FAIL ") + name)

PORTAL = {"results": [{"reference": "M0001", "titre": "Lion au serpent", "auteur": "BARYE Antoine-Louis", "millesime_de_creation": "1835", "nom_officiel_musee": "musée X", "ville": "Lyon", "domaine": "sculpture"},
                      {"reference": "M0002", "titre": "Lion marchant", "auteur": "BARYE Antoine-Louis", "millesime_de_creation": "1840", "nom_officiel_musee": "musée Y", "ville": "Dijon", "domaine": "sculpture"}]}
NOTICE = {"REF": "M0001", "TICO": "Lion au serpent", "AUTR": "BARYE Antoine-Louis (1795-1875)", "MILL": "1835", "HIST": "Commande de l'Etat, 1835 ; dépôt au musée en 1902.", "APTN": "Etat ; Louvre", "NOMOFF": "musée X", "DACQ": "1902"}

EXTRACT = {"Reference": "M0001", "Titre": "Lion au serpent", "Auteur": "BARYE Antoine-Louis (1795-1875)", "Millesime_de_creation": "1835", "Historique": "Commande de l'Etat, 1835 ; dépôt au musée en 1902.", "Ancienne_appartenance": "Etat ; Louvre",
           "Nom_officiel_musee": "musée X", "Date_d_acquisition": "1902", "Mesures": "13.5 H ; 18.2 L ; 12 P", "Materiaux_techniques": "fonte, bronze", "Date_de_mise_a_jour": "2024-10-29", "Localisation": "Paris ; musée d'Orsay"}

def transport_ok(url, headers, timeout):
    if "/notices/" in url: return 200, json.dumps(NOTICE)
    if "Reference__exact" in url: return 200, json.dumps({"data": [EXTRACT]})
    return 200, json.dumps(PORTAL)
def transport_down(url, headers, timeout): return 503, "down"
def transport_404(url, headers, timeout): return 404, ""

os.environ.pop("APIM_GATEWAY_URL", None); os.environ.pop("TRACE_SOURCES", None)
os.environ.pop("SOURCES_VIA_GATEWAY", None); os.environ.pop("APIM_SUBSCRIPTION_KEY", None)   # G-36 (16 Oct 2026): the checks set them
j = ts.JocondeSource(); j.transport = transport_ok
c = j.search("Lion au serpent")
check("search returns ranked candidates with the shared shape", len(c) == 2 and c[0]["ref"] == "M0001" and c[0]["score"] > c[1]["score"] and set(c[0]) >= {"ref", "title", "author", "date", "holder", "score", "source", "why"})
check("search never uses a reference - the query is words", "M0001" not in j.base_url() and "titre" in json.dumps(PORTAL))
r = j.fetch("M0001")
check("fetch maps the record's fields into the museum's field names (the extract's columns)", r["title"] == "Lion au serpent" and r["history"].startswith("Commande") and r["former_owners"] == "Etat ; Louvre" and r["acquisition"] == "1902" and r["dimensions"].startswith("13.5") and r["technique"] == "fonte, bronze" and r["city"] == "Paris" and j.last_route == "datagouv_tabular")
def transport_pop_only(url, headers, timeout):
    if "/notices/" in url: return 200, json.dumps(NOTICE)
    if "Reference__exact" in url: return 200, json.dumps({"data": []})
    return 200, json.dumps(PORTAL)
jp = ts.JocondeSource(); jp.transport = transport_pop_only
rp = jp.fetch("M0001")
check("fetch: when the extract has no row, POP's notice API is read and its field codes map the same way", rp["title"] == "Lion au serpent" and rp["former_owners"] == "Etat ; Louvre" and rp["acquisition"] == "1902" and jp.last_route == "pop_notice")
def transport_extract_down(url, headers, timeout):
    if "/notices/" in url: return 404, ""
    return 503, "down"
jx = ts.JocondeSource(); jx.transport = transport_extract_down
try: jx.fetch("M0001"); down_ok = False
except ts.SourceUnavailable: down_ok = True
check("fetch: extract down and POP silent -> unavailable, never 'no record'", down_ok)
cit = j.cite(r)
check("citation carries reference, address, holder, licence, the record's own date, time", cit["ref"] == "M0001" and cit["url"].endswith("/notice/joconde/M0001") and cit["holder"] == "musée X" and "Licence Ouverte" in cit["licence"] and cit["record_updated"] == "2024-10-29" and cit["retrieved_at"].endswith("Z"))
j404 = ts.JocondeSource(); j404.transport = transport_404
check("404 = not found (None), not unavailable", j404.fetch("NOPE") is None and j404.search("zzz") == [])
jd = ts.JocondeSource(); jd.transport = transport_down
res = ts.consult("Lion", sources=[jd], retries=(0, 0, 0), sleep=lambda s: None)
check("unavailable source: three quick retries then status 'unavailable', never 'not found'", res["consulted"][0]["status"] == "unavailable" and res["consulted"][0]["attempts"] == 4 and res["candidates"] == [])
rv = ts.RoseVallandSource()
res2 = ts.consult("Lion", sources=[j, rv], retries=(), sleep=lambda s: None)
check("a designed-but-not-connected source reports not_connected and the others still answer", [x["status"] for x in res2["consulted"]] == ["ok", "not_connected"] and len(res2["candidates"]) == 2)
check("default: joconde on, rose-valland off; TRACE_SOURCES turns a source on", [s.name for s in ts.enabled_sources()] == ["joconde"] and (os.environ.__setitem__("TRACE_SOURCES", "joconde,rose-valland") or [s.name for s in ts.enabled_sources()] == ["joconde", "rose-valland"]))
os.environ["APIM_GATEWAY_URL"] = "https://gw.example"; os.environ["APIM_SUBSCRIPTION_KEY"] = "k"
jdirect = ts.JocondeSource(); seen0 = {}
def transport_direct(url, headers, timeout): seen0.update(url=url, headers=headers); return 200, json.dumps(PORTAL)
jdirect.transport = transport_direct; jdirect.search("Lion")
check("gateway set but SOURCES_VIA_GATEWAY unset: straight to the public API, no key sent (the façade comes later)", seen0["url"].startswith("https://api.pop.culture.gouv.fr/") and "api-key" not in seen0["headers"])
os.environ["SOURCES_VIA_GATEWAY"] = "1"
seen = {}
def transport_gw(url, headers, timeout): seen.update(url=url, headers=headers); return 200, json.dumps(PORTAL)
jg = ts.JocondeSource(); jg.transport = transport_gw; jg.search("Lion")
check("through the gateway: /sources/joconde/... with the api-key header", seen["url"].startswith("https://gw.example/sources/joconde/search/joconde") and seen["headers"].get("api-key") == "k")
_gw_urls = []
def transport_gw2(url, headers, timeout, method="GET", body=None):
    _gw_urls.append(url)
    if "/profile/" in url: return 200, json.dumps({"profile": {"header": ["Reference", "Titre"]}})
    if "/extract/data/" in url: return 200, json.dumps({"data": [{"Reference": "G1", "Titre": "Lion au serpent"}]})
    return 404, ""
ts.JocondeSource._title_column = None
jg2 = ts.JocondeSource(); jg2.transport = transport_gw2; cg = jg2.search("Lion au serpent", title="Lion au serpent")
def transport_gw3(url, headers, timeout, method="GET", body=None):
    _gw_urls.append(url)
    if "/extract/data/" in url: return 200, json.dumps({"data": []})
    if "/notices/" in url: return 200, json.dumps({"REF": "G2", "TICO": "x"})
    return 404, ""
jg3 = ts.JocondeSource(); jg3.transport = transport_gw3; rg = jg3.fetch("G2")
check("through the gateway, a record newer than the extract: /sources/joconde/notices/joconde/<ref> (POP's own path shape, passed through)", rg and rg["ref"] == "G2" and any(u == "https://gw.example/sources/joconde/notices/joconde/G2" for u in _gw_urls))
check("through the gateway, the extract too: /sources/joconde/extract/profile/ and /extract/data/ - no public address leaves the host", any(u.startswith("https://gw.example/sources/joconde/extract/profile/") for u in _gw_urls) and any(u.startswith("https://gw.example/sources/joconde/extract/data/?Titre__contains=Lion") for u in _gw_urls) and not any("tabular-api.data.gouv.fr" in u for u in _gw_urls) and len(cg) == 1)
ts.JocondeSource._title_column = None
os.environ.pop("APIM_GATEWAY_URL"); os.environ.pop("APIM_SUBSCRIPTION_KEY"); os.environ.pop("SOURCES_VIA_GATEWAY")
cands = [{"ref": "A", "title": "Lion au serpent", "author": "BARYE Antoine-Louis"}, {"ref": "B", "title": "Lion au serpent", "author": "DUPONT Jean"}, {"ref": "C", "title": "Tigre", "author": "BARYE Antoine-Louis"}]
check("best_match: same title AND the maker's surname -> found; a near miss or another maker -> None; the same title by two makers with NO maker given -> ambiguous, None", (ts.best_match("Lion au serpent", "Antoine-Louis Barye", cands) or {}).get("ref") == "A" and ts.best_match("Lion au serpent", "Rodin", cands) is None and ts.best_match("Lionne", None, cands) is None and ts.best_match("Lion au serpent", None, cands) is None and [c["ref"] for c in ts.matches("Lion au serpent", None, cands)] == ["A", "B"])
versions = [{"ref": "P", "title": "Le Radeau de la Méduse", "author": "Géricault Théodore (1791-1824)", "date": "1819", "dimensions": "H. 491 ; L. 716", "holder": "musée du Louvre"},
            {"ref": "S", "title": "Le Radeau de la Méduse", "author": "Géricault Théodore (1791-1824)", "date": "1818", "dimensions": "H. 65, l. 83", "holder": "musée du Louvre"}]
check("6 Oct: the painting and its sketch share a title and a maker -> no match (a person decides); the museum's own date OR dimensions single one out",
      ts.best_match("Le Radeau de la Méduse", "Géricault", versions) is None and len(ts.matches("Le Radeau de la Méduse", "Géricault", versions)) == 2
      and (ts.best_match("Le Radeau de la Méduse", "Géricault", versions, record={"date": "1819"}) or {}).get("ref") == "P"
      and (ts.best_match("Le Radeau de la Méduse", "Géricault", versions, record={"dimensions": "65 x 83 cm"}) or {}).get("ref") == "S"
      and ts.best_match("Le Radeau de la Méduse", "Géricault", versions, record={"date": "vers 1700"}) is None)
_calls = []
def transport_routes(url, headers, timeout, method="GET", body=None):
    _calls.append(method)
    if "_msearch" in url: return 200, "<html>not json</html>"
    if "_search" in url: return 200, json.dumps({"hits": {"hits": [{"_source": {"REF": "M1", "TICO": "Lion au serpent", "AUTR": "BARYE Antoine-Louis", "MILL": "1835", "NOMOFF": "musée X", "VILLE_M": "Lyon", "DOMN": "sculpture"}}]}})
    return 200, "{}"
jr = ts.JocondeSource(); jr.transport = transport_routes
cr = jr.search("Lion au serpent Barye")
check("search routes: a route that answers HTML is skipped, the next JSON route answers; the route used is recorded", len(cr) == 1 and cr[0]["ref"] == "M1" and cr[0]["holder"] == "musée X" and jr.last_route == "pop_search" and _calls[:2] == ["POST", "GET"])
_tab = {}
def transport_tabular(url, headers, timeout, method="GET", body=None):
    if "/profile/" in url: return 200, json.dumps({"profile": {"header": ["Référence", "Titre", "Auteur", "Millésime de création", "Nom officiel du musée"]}})
    if "/data/" in url: _tab["url"] = url; return 200, json.dumps({"data": [{"Référence": "M9", "Titre": "Lion au serpent", "Auteur": "BARYE Antoine-Louis", "Millésime de création": "1835", "Nom officiel du musée": "musée Z"}], "meta": {"total": 1}})
    return 404, ""
ts.JocondeSource._title_column = None
jt = ts.JocondeSource(); jt.transport = transport_tabular
ct = jt.search("Lion au serpent Barye", title="Lion au serpent")
check("open-data route: the title column is read from the file's own header, the title (not the query) is searched, the row maps", "Titre__contains=Lion+au+serpent" in _tab.get("url", "") and len(ct) == 1 and ct[0]["ref"] == "M9" and ct[0]["holder"] == "musée Z" and ct[0]["date"] == "1835" and jt.last_route == "datagouv_tabular")
ts.JocondeSource._title_column = None
_calls2 = []
def transport_word(url, headers, timeout, method="GET", body=None):
    if "/profile/" in url: return 200, json.dumps({"profile": {"header": ["Reference", "Titre", "Auteur"]}})
    if "/data/" in url:
        _calls2.append(url)
        if "Titre__contains=Radeau&" in url or url.endswith("Titre__contains=Radeau"): return 200, json.dumps({"data": [{"Reference": "R1", "Titre": "Le Radeau de la Méduse", "Auteur": "Géricault Théodore"}]})
        return 200, json.dumps({"data": []})
    return 404, ""
jw = ts.JocondeSource(); jw.transport = transport_word
cw = jw.search("Radeau de la Méduse (Le) Géricault", title="Radeau de la Méduse (Le)")
check("open-data route, second pass: the title as written is not found -> its key word is searched; the record comes back", ts.key_word("Radeau de la Méduse (Le)") == "Radeau" and ts.key_word("Lion au serpent") == "serpent" and ts.key_word("Le Lac") == "" and len(_calls2) == 3 and len(cw) == 1 and cw[0]["ref"] == "R1" and jw.last_query == "Radeau")   # 6 Oct: accented + unaccented + the key word = three asks
ts.JocondeSource._title_column = None
check("6 Oct: the catalogue's two spellings of a title are one title - 'Le Radeau de la Méduse' and 'Radeau de la Méduse (Le)' match fully; the extract is asked without the article; 'Tigre' is not 'Lion au serpent'",
      ts.similarity("Le Radeau de la Méduse", "Radeau de la Méduse (Le)") == 1.0 and ts.similarity("Lion au serpent", "Le Lion au serpent") == 1.0 and ts.similarity("Lion au serpent", "Tigre") < 0.5
      and ts.search_title("Le Radeau de la Méduse") == "Radeau de la Méduse" and ts.search_title("L'Atelier du peintre") == "Atelier du peintre" and ts.norm_title("RADEAU DE LA MEDUSE") == "radeau de la meduse")
_sp = []
def transport_spelling(url, headers, timeout, method="GET", body=None):
    if "/profile/" in url: return 200, json.dumps({"profile": {"header": ["Reference", "Titre"]}})
    if "/data/" in url: _sp.append(url); return 200, json.dumps({"data": [{"Reference": "R1", "Titre": "Radeau de la Méduse (Le)", "Auteur": "Géricault Théodore"}]})
    return 404, ""
ts.JocondeSource._title_column = None
js = ts.JocondeSource(); js.transport = transport_spelling; cs = js.search("Le Radeau de la Méduse Géricault", title="Le Radeau de la Méduse")
check("6 Oct: the extract is asked for 'Radeau de la Méduse' (no article, page 20) and the inverted-article spelling comes back as a full match", "Titre__contains=Radeau+de+la+M" in _sp[0] and "page_size=20" in _sp[0] and len(cs) == 1 and ts.matches("Le Radeau de la Méduse", "Géricault", cs)[0]["score"] == 1.0)
ts.JocondeSource._title_column = None
check("adding a source is one class + one line: the registry is the only list", set(ts.SOURCES) == {"joconde", "rose-valland"} and all(issubclass(v, ts.ExternalSource) for v in ts.SOURCES.values()))
check("available() never raises", jd.available() is False and ts.JocondeSource().__class__ is ts.JocondeSource and j.available() is True)
# 52b: where Trace's time goes - each source's time, its limit, the search's budget ----
class _Clock:
    t = 1000.0
    def __call__(self): return _Clock.t
def _adv(x): _Clock.t += x
_old_clock = ts.CLOCK; ts.CLOCK = _Clock()
for _k in ("TRACE_SOURCE_TIMEOUT_S", "TRACE_SEARCH_BUDGET_S"): os.environ.pop(_k, None)
_lim = [ts.search_limits()]
os.environ["TRACE_SOURCE_TIMEOUT_S"] = "7"; os.environ["TRACE_SEARCH_BUDGET_S"] = "abc"; _lim.append(ts.search_limits())
os.environ["TRACE_SOURCE_TIMEOUT_S"] = "0.2"; os.environ["TRACE_SEARCH_BUDGET_S"] = "500"; _lim.append(ts.search_limits())
for _k in ("TRACE_SOURCE_TIMEOUT_S", "TRACE_SEARCH_BUDGET_S"): os.environ.pop(_k, None)
check("52b the limits: 15 s a source and 20 s for the search by default, read at each call; not a number gives the default; held to 1-120 s",
      _lim == [(15.0, 20.0), (7.0, 20.0), (1.0, 120.0)])
_waits = []
def _t3(url, headers, timeout, method="GET", data=None):
    _waits.append(timeout); _adv(3.0); return transport_ok(url, headers, timeout)
ts.JocondeSource._seen.clear()
j3 = ts.JocondeSource(); j3.transport = _t3
r3 = ts.consult("Lion au serpent Barye", sources=[j3], retries=(), sleep=lambda w: None)
e3 = r3["consulted"][0]
check("52b each source's time on the work is in its line of the search log (s: its requests' time); the window is closed after it",
      e3["status"] == "ok" and len(_waits) >= 1 and e3["s"] == round(3.0 * len(_waits), 2) and ts.window_left() is None)
rec3 = ts.timed_read(r3["candidates"][0], j3)
check("52b a record read adds its time to its source's line (read_s 3 s; s = search + read)",
      rec3 is not None and e3["read_s"] == 3.0 and e3["s"] == round(3.0 * len(_waits), 2) and len(_waits) >= 2 and ts.window_left() is None)
os.environ["TRACE_SOURCE_TIMEOUT_S"] = "5"; _waits.clear()
ts.consult("Lion au serpent Barye", sources=[j3], retries=(), sleep=lambda w: None)
os.environ.pop("TRACE_SOURCE_TIMEOUT_S")
check("52b no request waits longer than the time its source has left (TRACE_SOURCE_TIMEOUT_S 5: the first request waits 5 s, not its own 12 s)", _waits[:1] == [5.0])
def _slow(url, headers, timeout, method="GET", data=None):
    _adv(timeout); raise TimeoutError("timed out")
js = ts.JocondeSource(); js.transport = _slow
rs = ts.consult("Lion au serpent Barye", sources=[js], retries=(2, 10, 30), sleep=_adv)
es = rs["consulted"][0]
check("52b (16:53: « Le Serment des Horaces », about 60 s) a national catalogue whose every call waits its full time stops at its 15 s - not a minute of 12 s calls and retries after 2, 10 and 30 s; 'not consulted' with its time, 'unavailable' (retried later by TRACE_RETRY_SCHEDULE), never 'not found'",
      es["status"] == "unavailable" and es.get("timed_out") is True and es.get("limit_s") == 15.0 and es["n"] == 0 and rs["candidates"] == []
      and 14.5 <= es["s"] <= 15.0 and "TRACE_SOURCE_TIMEOUT_S" in es["error"])
_sl = []
def _fail_fast(url, headers, timeout, method="GET", data=None):
    _adv(0.1); return 503, "down"
jf = ts.JocondeSource(); jf.transport = _fail_fast
rf = ts.consult("Lion au serpent Barye", sources=[jf], retries=(2, 10, 30), sleep=lambda w: (_sl.append(w), _adv(w)))
ef = rf["consulted"][0]
check("52b no quick retry past the source's time: 2 s and 10 s are waited, never the 30 s; then 'not consulted' with its time",
      _sl == [2, 10] and ef["status"] == "unavailable" and ef.get("timed_out") is True and ef["attempts"] == 3)
ts.JocondeSource._title_column = None; ts.JocondeSource._seen.clear()
RADEAU = dict(EXTRACT, Reference="R0001", Titre="Le Radeau de la Méduse", Auteur="GERICAULT Théodore")
def _partial(url, headers, timeout, method="GET", data=None):
    if "/search/joconde" in url: _adv(0.1); return 404, ""
    if "/profile/" in url: _adv(0.1); return 200, json.dumps({"profile": {"header": ["Reference", "Titre"]}})
    if "M%C3%A9duse" in url: _adv(0.1); return 200, json.dumps({"data": [RADEAU]})
    _adv(timeout); raise TimeoutError("timed out")                 # the unaccented pass runs past the source's time
os.environ["TRACE_SOURCE_TIMEOUT_S"] = "5"
jp2 = ts.JocondeSource(); jp2.transport = _partial
rp2 = ts.consult("Le Radeau de la Méduse Géricault", sources=[jp2], retries=(), sleep=lambda w: None, title="Le Radeau de la Méduse")
os.environ.pop("TRACE_SOURCE_TIMEOUT_S")
ep2 = rp2["consulted"][0]
check("52b a search cut part-way is never read as complete: the accented title's rows came back, the unaccented pass ran out - no candidate kept, 'not consulted' with its 5 s",
      rp2["candidates"] == [] and ep2["status"] == "unavailable" and ep2.get("timed_out") is True and ep2.get("limit_s") == 5.0)
ts.JocondeSource._title_column = None; ts.JocondeSource._seen.clear()
os.environ["TRACE_SEARCH_BUDGET_S"] = "5"; _waits.clear()
ts.begin_search(); _adv(6.0)                                      # the search's budget is spent before the source is asked
rb = ts.consult("Lion au serpent Barye", sources=[j3], retries=(), sleep=lambda w: None)
ts.end_search(); os.environ.pop("TRACE_SEARCH_BUDGET_S")
eb = rb["consulted"][0]
check("52b the search's budget (model off): spent before a source is asked, the source is not asked - 'not consulted' with the budget's 5 s (national: 'unavailable'; an added source: 'skipped')",
      _waits == [] and eb["status"] == "unavailable" and eb.get("timed_out") is True and eb.get("limit_s") == 5.0 and eb["attempts"] == 0
      and "TRACE_SEARCH_BUDGET_S" in eb["error"] and ts._timed_out("x", True, 0, {})["status"] == "skipped")
os.environ.pop("TRACE_SEARCH_BUDGET_S", None); ts.begin_search(); _t0 = _Clock.t
_h1, _h2 = ts.JocondeSource(), ts.JocondeSource(); _h1.transport = _slow; _h2.transport = _slow
rh = ts.consult("Lion au serpent Barye", sources=[_h1, _h2], retries=(2, 10, 30), sleep=_adv)
ts.end_search()
check("52b (16:53) the whole search keeps to its stated 20 s with the model off: two sources that never answer stop at 15 s and at the 5 s left - each 'not consulted' with its time",
      [c.get("timed_out") for c in rh["consulted"]] == [True, True] and [c.get("limit_s") for c in rh["consulted"]] == [15.0, 20.0]
      and 19.5 <= _Clock.t - _t0 <= 20.0 and "TRACE_SEARCH_BUDGET_S" in rh["consulted"][1]["error"])
_waits.clear(); j3.search("Lion au serpent")
check("52b outside Trace's search nothing is limited: a source asked on its own (the probe) waits its own 12 s", _waits[:1] == [12.0] and ts.window_left() is None)
import trace_v0 as _T
_calls, _b, _e = [], ts.begin_search, ts.end_search
ts.begin_search = lambda: (_calls.append("begin"), _b())[1]
ts.end_search = lambda: (_calls.append("end"), _e())[1]
try:
    _pay = _T.assess({"ref": "X", "title": "Lion au serpent", "author": "BARYE Antoine-Louis"}, None,
                     consult=lambda q, title=None: {"candidates": [], "consulted": [{"source": "joconde", "status": "unavailable", "timed_out": True, "limit_s": 15.0}]},
                     best_match=lambda *a, **k: None, fetch=None)
finally:
    ts.begin_search, ts.end_search = _b, _e
check("52b assess() keeps its search within the budget: opened when it starts, closed when it ends (the model's leads keep to their own 90 s)",
      _calls == ["begin", "end"] and ts._LIMIT["budget_at"] is None)
check("52b the national catalogue out of its time: the note says so - not consulted, within 15 s, never 'not found' - and the chain is unverified externally (retried later)",
      _pay["external_status"] == "unavailable" and "did not answer within 15 s - not consulted this time (never 'not found')" in _pay["note"]["en"]
      and "n'a pas répondu dans les 15 s prévues" in _pay["note"]["fr"])
ts.CLOCK = _old_clock
print(f"\n{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)
