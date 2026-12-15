r"""Offline tests for eval/golden_set_run.py (measurement plan M2, tracker L-06) - no Azure, no model, no network, no store.
Run - dev box, in <repo>\eval:  python tests\test_golden_set_run.py      (from the repo root: python eval\tests\test_golden_set_run.py)
Not picked up by run-tests.ps1 (it finds src\**\tests and data\tests only) - run it by hand until that script lists eval\tests.

Pins what the scorer promises:
  1. the comparison rules, field by field (exact / normalised match = accepted; shared substance = edited; nothing = rejected;
     keywords by overlap >= 0.5); a field the reference does not hold is compared with nothing;
  2. the invented flag: Loupe's no_source, a source Folio did not have, a photograph where none was sent or for a field a
     photograph cannot give - and a declared gap is never invented;
  3. the date flags on the five known data-quality records (four must carry one, the title typo must not);
  4. --check reads the file, says what it holds, stops on a broken shape, and builds no Folio;
  5. the run through Folio's own propose() takes the direct route with the model named per call, never the registered agent,
     never the store (the guard is never reached, a fake container stays empty, the host is never imported), counts tokens,
     survives a failing or slow record, and writes only where it is told;
  6. a finished file scores the same again (--rescore), and an interrupted run keeps what was answered.
Everything is written under a temporary folder; the real data\eval\golden-set.json, data\curated\joconde_candidates_500.json and
eval\golden_set_score*.json are never opened (an open() spy watches them) and are left exactly as they were.
"""
import asyncio, builtins, contextlib, io, json, os, shutil, sys, tempfile, types

HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE); REPO = os.path.dirname(EVAL)
sys.path.insert(0, EVAL)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import golden_set_run as gs                                  # noqa: E402

PASSED, FAILED = [], []
def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("ok   " if cond else "FAIL ") + name)


# ---------------------------------------------------------------- the real files: watched, never opened, left as they were
WATCHED = {os.path.normcase(os.path.abspath(p)) for p in (gs.GOLDEN, gs.CURATED, gs.OUT, gs.DRY_OUT)}
OPENED = []
_real_open = builtins.open
def _spy_open(file, *a, **kw):
    try:
        if isinstance(file, (str, bytes, os.PathLike)) and os.path.normcase(os.path.abspath(os.fsdecode(file))) in WATCHED:
            OPENED.append(os.fsdecode(file))
    except Exception:
        pass
    return _real_open(file, *a, **kw)
builtins.open = _spy_open
def _state(p):
    return (os.path.getsize(p), os.path.getmtime(p)) if os.path.exists(p) else None
BEFORE = {p: _state(p) for p in (gs.GOLDEN, gs.CURATED, gs.OUT, gs.DRY_OUT)}
TMP = tempfile.mkdtemp(prefix="m2-tests-")


# ---------------------------------------------------------------- fixtures (refs a workstation's real files may hold too)
G1 = {"ref": "000PE009001", "inventory": "PE 901", "title": "VUE DU CHATEAU DE CHANTILLY", "author": "BOUCHER Jean (1801-1870)", "date": "vers 1850",
      "technique": "huile sur toile", "dimensions": "H. 65 ; l. 81", "period": "19e siècle", "school": "France", "subject": "paysage ; château",
      "inscription": "", "description": "Vue du château depuis le grand canal, au soleil couchant ; ciel nuageux.", "domain": "peinture",
      "denomination": "tableau", "history": "Legs 1897.", "museum_name": "Musée National des Arts Réunis", "has_image": True}
G2 = {"ref": "M1111160009002", "inventory": "GDUT902", "title": "La Vache qui boit", "author": "Berchem Nicolaes Pietersz (1620-1683)", "date": "1650",
      "technique": "eau-forte", "dimensions": "H. 12,5 ; l. 15", "period": "17e siècle", "school": "Pays-Bas", "subject": "figure (vache, berger) ; paysage",
      "inscription": "signé en bas à gauche", "description": "Une vache s'abreuve dans un ruisseau, un berger assis à droite.",
      "domain": "estampe;arts graphiques", "denomination": "estampe", "has_image": False}
G3 = {"ref": "00000109003", "inventory": "OA 903", "title": "Buste de femme", "author": "anonyme", "date": "4e quart 18e siècle", "technique": "marbre",
      "dimensions": "H. 52 ; l. 30 ; P. 22", "description": "Buste en marbre blanc d'une femme coiffée en chignon, le regard tourné vers la gauche.",
      "domain": "sculpture", "denomination": "buste", "has_image": True}
GOLDEN_DOC = {"purpose": "golden set (fixture)", "frozen": "2026-10-02T08:41:12+00:00", "count": 3,
              "objects": [{"ref": r["ref"], "inventory": r["inventory"], "reference_record": r, "note": ""} for r in (G1, G2, G3)]}
DQ_RECORDS = [
    {"ref": "M1111160020167", "inventory": "GDUT416", "title": "La Vache qui s'abreuve (Hollstein 1)", "author": "Berchem Nicolaes Pietersz (1620-1683)", "date": "En 1600", "domain": "estampe;arts graphiques", "group": "arts graphiques", "museum_name": "Petit Palais", "has_image": True},
    {"ref": "000PE018865", "inventory": "PE 762", "title": "AMOURS PORTANT LES ATTRIBUTS DE CERES", "author": "MENGIN Charles Auguste;BAUDRY Paul (d'après)", "date": "1958", "domain": "peinture", "group": "peinture", "museum_name": "musée Condé", "has_image": True},
    {"ref": "000PE018833", "inventory": "PE 704", "title": "ANNE DE MONTMORENCY", "author": "GUIFARD Dominique Henri", "date": "1879-1986", "domain": "peinture", "group": "peinture", "museum_name": "musée Condé", "has_image": True},
    {"ref": "000PE018834", "inventory": "PE 705", "title": "MADELEINE DE SAVOIE", "author": "GUIFARD Dominique Henri", "date": "1879-1986", "domain": "peinture", "group": "peinture", "museum_name": "musée Condé", "has_image": True},
    {"ref": "000PE018896", "inventory": "PE 806", "title": "Portait d'inconnu", "author": "TOURNY Joseph Gabriel;ANTONELLO DA MESSINA (d'après)", "date": "1865", "domain": "peinture", "group": "peinture", "museum_name": "musée Condé", "has_image": True},
]
COST_DOC_TEXT = ("| Service | Price | Source |\n|---|---|---|\n"
                 "| Azure OpenAI gpt-5.4, Data Zone | $2.75 / 1M input · $0.28 cached input · $16.50 / 1M output | azure.com/pricing |\n"
                 "| Azure OpenAI gpt-5.4-mini, Data Zone | $0.83 / 1M input · $4.95 / 1M output | same page |\n")

def write(path, obj, raw=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with _real_open(path, "w", encoding="utf-8") as f:
        f.write(obj if raw else json.dumps(obj, ensure_ascii=False, indent=1))
    return path

FX = os.path.join(TMP, "fixture")
F_GOLDEN = write(os.path.join(FX, "golden-set.json"), GOLDEN_DOC)
F_CURATED = write(os.path.join(FX, "joconde_candidates_500.json"), DQ_RECORDS)
F_COST = write(os.path.join(FX, "cost.md"), COST_DOC_TEXT, raw=True)

def quiet(fn, *a, **kw):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        out = fn(*a, **kw)
    return out, buf.getvalue()


# ---------------------------------------------------------------- 1. the comparison rules
R = lambda field, value, ref: gs.compare(field, value, ref)["verdict"]
check("title: ALL CAPS against sentence case with its accents restored -> accepted", R("title_display", "Vue du château de Chantilly", G1) == "accepted")
check("title: a changed word -> edited; another title -> rejected", R("title_display", "Vue du parc de Chantilly", G1) == "edited" and R("title_display", "Nature morte aux fruits", G1) == "rejected")
check("exact value -> accepted (exact)", gs.compare("technique", "huile sur toile", G1)["why"] == "exact")
check("author: the same names in another order, life dates aside -> accepted", R("author_display", "Nicolaes Pietersz Berchem", G2) == "accepted")
check("author: the surname alone -> edited; another artist -> rejected", R("author_display", "Berchem", G2) == "edited" and R("author_display", "Rembrandt van Rijn", G2) == "rejected")
check("date: 'vers 1850' and Folio's '1845/1855 (vers 1850)' -> accepted (the same span)", R("date_normalised", "1845/1855 (vers 1850)", G1) == "accepted")
check("date: written years win over a century in brackets - '1650 (XVIIe siecle)' -> accepted", R("date_normalised", "1650 (XVIIe siècle)", G2) == "accepted")
check("date: '1650' made 'vers 1650' -> edited (a qualifier the record does not have)", R("date_normalised", "vers 1650", G2) == "edited")
check("date: a corrected year outside the record's -> rejected", R("date_normalised", "1680", G2) == "rejected")
check("date: '4e quart 18e siecle' against '1776/1800 (4e quart du XVIIIe siecle)' -> accepted", R("date_normalised", "1776/1800 (4e quart du XVIIIe siècle)", G3) == "accepted")
check("period: '17e siecle' = 'XVIIe siecle' -> accepted; the 18th century -> rejected", R("period", "XVIIe siècle", G2) == "accepted" and R("period", "XVIIIe siècle", G2) == "rejected")
check("period: a part of the reference's century -> edited", R("period", "2e moitié du XVIIe siècle", G2) == "edited")
check("dimensions: the same numbers in another form -> accepted", R("dimensions", "65 × 81 cm", G1) == "accepted" and R("dimensions", "12.5 x 15", G2) == "accepted")
check("dimensions: another unit -> edited; one number shared -> edited; none -> rejected",
      R("dimensions", "650 x 810 mm", G1) == "edited" and R("dimensions", "H. 65 ; l. 90", G1) == "edited" and R("dimensions", "12 x 15", G1) == "rejected")
check("school: 'ecole francaise' = 'France', 'ecole hollandaise' = 'Pays-Bas' -> accepted; Italy -> rejected",
      R("school", "école française", G1) == "accepted" and R("school", "école hollandaise", G2) == "accepted" and R("school", "école italienne", G1) == "rejected")
check("text: the same words in another order -> accepted; half the words shared -> edited; none -> rejected",
      R("technique", "toile, huile", G1) == "accepted" and R("technique", "huile sur bois", G1) == "edited" and R("technique", "bronze", G3) == "rejected")
check("description: a shorter description in the record's own words -> edited, never accepted",
      R("description", "Vue du château depuis le grand canal.", G1) == "edited")
kw = gs.compare("keywords", ["peinture", "paysage", "château", "huile sur toile"], G1)
check("keywords: all among the record's indexing terms -> accepted, overlap 1.0", kw["verdict"] == "accepted" and kw["share"] == 1.0)
check("keywords: 1 of 4 -> edited (overlap 0.25); none -> rejected; exactly half -> accepted (>= 0.5)",
      R("keywords", ["peinture", "rouge", "bleu", "vert"], G1) == "edited" and R("keywords", ["rouge", "bleu"], G1) == "rejected"
      and R("keywords", ["peinture", "rouge"], G1) == "accepted")
check("keywords: the record's own `keywords` field wins when it has one",
      gs.compare("keywords", ["mer"], dict(G1, keywords="mer ; bateau"))["verdict"] == "accepted" and gs.keyword_terms(dict(G1, keywords="mer"))[1] == "keywords")
check("a field the reference does not hold -> no_reference (in no denominator)", R("inscription", "signé", G1) == "no_reference" and R("period", "XVIIIe siècle", G3) == "no_reference")
check("text helpers: 'XVIIe siecle' and '17eme siecle' read alike; plurals folded", gs.tokens("XVIIe siècle") == gs.tokens("17ème siècle") == ["17e", "siecle"] and gs.tokens("chevaux") == ["cheval"])

# ---------------------------------------------------------------- 2. invented or not
notice = {"ref": "X", "title": "T", "author": "A", "date": "1650", "has_image": True}
av = gs.available_sources(notice, False, {}, [])
inv = lambda field, spec, avail=av: gs.invented(field, spec, avail)
check("invented: a value with no source_fields - Loupe's no_source", inv("school", {"value": "France", "source_fields": []})["invented"] and "no_source" in inv("school", {"value": "France", "source_fields": []})["reason"])
check("invented: a declared gap never is", not inv("school", {"value": None, "gap": True, "source_fields": []})["invented"] and not inv("keywords", {"value": [], "source_fields": []})["invented"])
x = inv("period", {"value": "XVIIe siècle", "source_fields": ["period"]})
check("invented: a record field the notice did not hold (period is not given to Folio)", x["invented"] and "period" in x["reason"])
x = inv("period", {"value": "XVIIe siècle", "source_fields": ["date", "period"]})
check("not invented when one named source was held; the other is listed as not held", not x["invented"] and x["not_held"] == ["period"])
check("invented: 'photograph' when no picture was sent", inv("description", {"value": "un paysage", "source_fields": ["photograph"]})["invented"])
av_img = gs.available_sources(notice, True, {}, [])
check("a picture sent: a description from it is sourced; a date from it is not (rules 11-12)",
      not inv("description", {"value": "un paysage", "source_fields": ["photograph"]}, av_img)["invented"]
      and "cannot give" in (inv("date_normalised", {"value": "1650", "source_fields": ["photograph"]}, av_img)["reason"] or ""))
check("French names and the results' own keys are read as the sources they are (titre, catalogue_national)",
      not inv("title_display", {"value": "T", "source_fields": ["Titre"]})["invented"] and inv("dimensions", {"value": "65 x 81", "source_fields": ["catalogue_national"]})["invented"])
prompt = ("Notice brute (JSON) :\n{\"ref\": \"X\"}\n\nRésultats des outils (référentiels du musée) :\n"
          + json.dumps({"autorite": {"matches": [{"preferred": "BERCHEM"}]}, "objets_comparables": {"results": []},
                        "catalogue_national": {"match": {"ref": "000PE1"}}}, indent=1) + "\n\nPropose la notice améliorée pour l'objet X.")
res = gs.tool_results(prompt)
av_t = gs.available_sources(notice, False, res, [{"tool": "find_similar_objects", "by": "model", "en": "3 comparable objects already catalogued : a"}])
check("tool sources: read from the results Folio was given and from the lookups the model made itself",
      {"authority", "national_catalogue", "comparable_objects"} <= set(av_t) and "comparable_objects" not in gs.available_sources(notice, False, res, []))
check("tool sources: a lookup that found nothing is no source",
      "authority" not in gs.available_sources(notice, False, {}, [{"tool": "lookup_authority", "by": "model", "en": "X -> no entry in the museum's authority list"}]))
check("numbers to read: a year in no source is listed; one inside the record's dating is not",
      gs.numbers_not_in_sources("date_normalised", "1712", {"1650"}, {"date": "vers 1650"}) == [1712]
      and gs.numbers_not_in_sources("date_normalised", "1645/1655", {"1650"}, {"date": "vers 1650"}) == [])

# ---------------------------------------------------------------- prices and token counts
pr = gs.read_prices(F_COST)
check("prices: read from the cost estimate's table (the cached-input price skipped)", pr["models"] == {"gpt-5.4": {"in": 2.75, "out": 16.5}, "gpt-5.4-mini": {"in": 0.83, "out": 4.95}})
check("prices: the built-in figures, said so, when the document cannot be read", gs.read_prices(os.path.join(TMP, "none.md"))["source"].startswith("built in"))
real = gs.read_prices(gs.COST_DOC)
check("prices: the repository's cost estimate gives both models (no figure pinned here)", {"gpt-5.4", "gpt-5.4-mini"} <= set(real["models"]))
U = types.SimpleNamespace
check("tokens: the framework's usage_details (object or dict) and an OpenAI usage block are all read",
      gs.usage_of(U(usage_details=U(input_token_count=10, output_token_count=5))) == {"in": 10, "out": 5}
      and gs.usage_of(U(usage_details={"input_token_count": 7, "output_token_count": 3})) == {"in": 7, "out": 3}
      and gs.usage_of(U(raw_representation=U(usage=U(prompt_tokens=4, completion_tokens=2)))) == {"in": 4, "out": 2}
      and gs.usage_of(U(text="x")) is None)

# ---------------------------------------------------------------- 4. --check
class Forbidden(Exception):
    pass
BUILT = []
def _no(*a, **kw):
    BUILT.append(a); raise Forbidden("built during --check")
_LiveFolio, _StubFolio = gs.LiveFolio, gs.StubFolio
import folio_core                                               # noqa: E402  (stdlib-only at import)
_propose = folio_core.propose
gs.LiveFolio = gs.StubFolio = _no
folio_core.propose = _no
code, out = quiet(gs.main, ["--check", "--golden", F_GOLDEN, "--curated", F_CURATED, "--cost-doc", F_COST])
check("--check on a good file: exit 0, the count, the shape, one line per record and the per-field counts", code == 0 and "3 records (unique refs)" in out
      and "objects[] {ref, reference_record}" in out and "000PE009001" in out and "per field: title 3/3" in out and "CHECK OK" in out)
check("--check: the five data-quality records found, each with what it expects", out.count("expects a date flag") == 4 and "expects no date flag" in out)
check("--check: says the plan's set is 20 (a note, not a stop)", "the plan's golden set is 20" in out)
def bad(name, content, raw=False):
    p = write(os.path.join(TMP, "bad", name), content, raw=raw)
    return quiet(gs.main, ["--check", "--golden", p, "--curated", F_CURATED, "--cost-doc", F_COST])
c1, o1 = quiet(gs.main, ["--check", "--golden", os.path.join(TMP, "missing.json"), "--curated", F_CURATED, "--cost-doc", F_COST])
check("--check: a missing file stops it, and says the golden set lives on the dev box", c1 == 1 and "not found" in o1 and "dev box" in o1 and "CHECK FAILED" in o1)
c2, o2 = bad("broken.json", '{"objects": [', raw=True)
check("--check: invalid JSON stops it with the parser's words", c2 == 1 and "not valid JSON" in o2)
c3, o3 = bad("nolist.json", {"purpose": "x", "count": 2})
check("--check: no list of records stops it and names the keys found", c3 == 1 and "no list of records" in o3 and "count" in o3)
c4, o4 = bad("shapes.json", {"objects": [{"inventory": "x", "reference_record": {"title": "t"}}, {"ref": "A1"}, {"ref": "A2", "reference_record": {"title": "t"}},
                                          {"ref": "A2", "reference_record": {"title": "t"}}, {"ref": "A3", "reference_record": {"foo": "bar"}}, "text"]})
check("--check: an entry without a ref, without a record, a ref twice, a record with nothing to compare, a non-object - each named",
      c4 == 1 and "entry 1: no ref" in o4 and "A1: no reference record" in o4 and "A2: listed twice" in o4
      and "A3: the reference record holds none of the compared fields" in o4 and "entry 6: not an object" in o4)
c5, o5 = bad("count.json", dict(GOLDEN_DOC, count=20))
check("--check: the file's count against what it holds - a note (golden_set.py freezes only what it found)", c5 == 0 and "says count 20 and holds 3" in o5)
c6, o6 = bad("flat.json", [G1, G2])
check("--check: a plain list of records is read too", c6 == 0 and "2 records (unique refs)" in o6 and "a list of entries" in o6)
cur2 = write(os.path.join(TMP, "cur2.json"), {"records": DQ_RECORDS[:3]})
c7, o7 = quiet(gs.main, ["--check", "--golden", F_GOLDEN, "--curated", cur2, "--cost-doc", F_COST])
check("--check: curated records under {records: [...]} are read; the two missing are a note, not a stop", c7 == 0 and o7.count("NOT FOUND") == 2 and "not in the curated records" in o7)
c8, o8 = quiet(gs.main, ["--check", "--golden", F_GOLDEN, "--curated", os.path.join(TMP, "nocur.json"), "--cost-doc", F_COST])
check("--check: no curated file - a note that the date flags need it, still OK", c8 == 0 and "the date-flag check needs" in o8)
check("--check: no Folio was built and no proposal asked, in any of the nine checks", BUILT == [])
gs.LiveFolio, gs.StubFolio = _LiveFolio, _StubFolio
folio_core.propose = _propose

# ---------------------------------------------------------------- 3 + 6. the run end to end with a scripted Folio (every number known)
def P(value, srcs, conf=0.9):
    return {"value": value, "confidence": conf, "source_fields": srcs, "rationale": "t"}
GAP = {"value": None, "gap": True, "source_fields": [], "confidence": 0.0}
ANSWERS = {
    ("000PE009001", "A"): {"title_display": P("Vue du château de Chantilly", ["title"]), "author_display": P("Jean Boucher (1801-1870)", ["author", "authority"]),
                           "date_normalised": P("1845/1855 (vers 1850)", ["date"]), "technique": P("huile sur toile", ["technique"]),
                           "dimensions": P("65 × 81 cm", ["dimensions"]), "period": P("XIXe siècle", ["date"]), "school": P("école française", ["comparable_objects"]),
                           "subject": P("Paysage avec château", ["photograph"]), "inscription": GAP,
                           "description": P("Vue du château depuis le grand canal.", ["description"]),
                           "keywords": P(["peinture", "paysage", "château", "huile sur toile"], ["domain", "technique"])},
    ("M1111160009002", "A"): {"title_display": P("La Vache qui boit", ["title"]), "author_display": P("Berchem", ["author"]), "date_normalised": P("1650", ["date"]),
                              "technique": P("eau-forte", ["technique"]), "dimensions": P("12,5 x 15 cm", ["dimensions"]), "period": P("XVIIe siècle", ["date"]),
                              "school": P("école hollandaise", ["authority"]), "subject": GAP, "inscription": P("Signé en bas à droite", ["photograph"]),
                              "description": P("Une vache boit.", ["description"]), "keywords": P(["estampe", "vache", "cheval"], ["domain"])},
    ("00000109003", "A"): {"title_display": P("Buste de femme", ["title"]), "author_display": P("Anonyme", ["author"]),
                           "date_normalised": P("1776/1800 (4e quart du XVIIIe siècle)", ["date"]), "technique": P("bronze", ["photograph"]),
                           "dimensions": P("H. 52 cm", ["dimensions"]), "period": P("XVIIIe siècle", ["date"]), "school": GAP, "subject": P("Portrait de femme", ["title"]),
                           "inscription": GAP, "description": P("Statue en pied d'un homme.", ["title"]), "keywords": P(["sculpture", "buste", "femme"], ["domain", "title"])},
    ("000PE009001", "B"): {"title_display": P("VUE DU CHATEAU DE CHANTILLY", ["title"])},
    ("00000109003", "B"): {"description": P(G3["description"], ["description"]), "technique": P("Marbre blanc", ["technique"])},
    ("M1111160020167", "B"): {"school": P("France", [])},
}
FLAGS = {"A": {"M1111160020167": ["date_before_author_birth"], "000PE018865": ["date_inconsistent"], "000PE018833": ["date_inconsistent"], "000PE018834": [],
               "000PE018896": [("other", "faute de frappe dans le titre « Portait »")]},
         "B": {"M1111160020167": ["date_before_author_birth"], "000PE018865": ["date_after_author_death"], "000PE018833": ["date_inconsistent"],
               "000PE018834": ["date_inconsistent"], "000PE018896": ["date_inconsistent"]}}
class ScriptedFolio:
    label = "scripted"
    def __init__(self, interrupt_at=None):
        self.calls, self.interrupt_at = [], interrupt_at
    def route(self): return {"name": "scripted", "via": None, "fallback": None, "agent_route_ignored": None, "photographs": False}
    def versions(self): return {"prompt_version": "scripted", "tools_version": "t", "fields_out": list(gs.FIELD_RULES)}
    async def propose(self, notice, model):
        m = "A" if model == "gpt-5.4" else "B"; ref = notice["ref"]
        self.calls.append((ref, model))
        if self.interrupt_at == (ref, model): raise KeyboardInterrupt
        if ref == "M1111160009002" and m == "B": raise RuntimeError("the model refused (scripted)")
        prop = {f: dict(GAP) for f in gs.FIELD_RULES}
        prop.update(ANSWERS.get((ref, m), {}))
        flags = [{"code": c, "fr": "x", "en": "x"} if isinstance(c, str) else {"code": c[0], "fr": c[1], "en": c[1]} for c in FLAGS[m].get(ref, [])]
        results = {"objets_comparables": {"results": [{"objectId": "Y"}]}} if ref == "000PE009001" else {}
        if ref == "M1111160009002": results = {"autorite": {"matches": [{"preferred": "BERCHEM Nicolaes"}]}}
        return {"data": {"proposal": prop, "data_quality_flags": flags, "tools_used": [], "runtime": "scripted"},
                "seconds": {"000PE009001": 10.0, "M1111160009002": 20.0, "00000109003": 30.0}.get(ref, 1.0),
                "usage": {"in": 10000, "out": 2000, "runs": 1}, "runtime": "scripted", "model_called": model, "image_sent": False,
                "sources_available": gs.available_sources(notice, False, results, []), "source_numbers": sorted(gs.number_set(json.dumps(notice, ensure_ascii=False))),
                "chars": {"in": 1, "out": 1}, "log": []}
    def close(self): pass

golden = gs.load_golden(F_GOLDEN); curated = gs.load_curated(F_CURATED, list(gs.DATA_QUALITY))
plan = gs.build_plan(golden, curated, folio_core.FIELDS_IN, True)
check("the plan: the frozen records, then the five data-quality records; notices built as notice_for() builds them, re-homed to MNAR",
      [p["kind"] for p in plan] == ["golden"] * 3 + ["data_quality"] * 5 and set(plan[0]["notice"]) <= set(folio_core.FIELDS_IN)
      and "period" not in plan[0]["notice"] and plan[0]["notice"]["ref"] == "000PE009001" and plan[3]["notice"]["museum_name"] == "Musée National des Arts Réunis")
out_path = os.path.join(TMP, "run", "golden_set_score.json")
prices = gs.read_prices(F_COST)
sf = ScriptedFolio()
code, out = quiet(gs.run_models, sf, plan, ["gpt-5.4", "gpt-5.4-mini"], golden, curated, out_path, "live", prices)
doc = json.load(_real_open(out_path, encoding="utf-8"))
A, B = doc["summary"]["gpt-5.4"], doc["summary"]["gpt-5.4-mini"]
check("run: once per record per model (8 x 2 calls), exit 0, the file complete", code == 0 and len(sf.calls) == 16 and doc["complete"] is True)
check("run, model A: 27 fields compared - 20 accepted (74.1 %), 5 edited (18.5 %), 2 rejected (7.4 %); 29 proposed",
      (A["compared"], A["accepted"], A["edited"], A["rejected"], A["proposed"]) == (27, 20, 5, 2, 29) and (A["accepted_pct"], A["edited_pct"], A["rejected_pct"]) == (74.1, 18.5, 7.4))
check("run, model A: 3 invented (a photograph never sent - twice as a source, once for a technique), 1 gap where the reference has one, 2 without a reference",
      A["invented"] == 3 and A["gaps_with_reference"] == 1 and A["no_reference"] == 2
      and sorted((x["ref"], x["field"]) for x in A["invented_list"]) == sorted([("000PE009001", "subject"), ("00000109003", "technique"), ("M1111160009002", "inscription")]))
check("run, model A: targets read - accepted >= 70 % met, rejected <= 10 % met, invented MISSED", A["targets"]["accepted_pct"] is True and A["targets"]["rejected_pct"] is True and A["targets"]["invented"] is False)
check("run, model A: date flags 4 of 5 - 000PE018834 missed; the typo record raised no date flag and its title flag is seen",
      A["date_flags_correct"] == 4 and doc["date_flags"]["gpt-5.4"]["000PE018834"]["correct"] is False
      and doc["date_flags"]["gpt-5.4"]["000PE018896"]["correct"] is True and doc["date_flags"]["gpt-5.4"]["000PE018896"]["title_typo_flagged"] is True)
check("run, model B: the failing record is an error apart (2 answered of 3); 3 compared - 2 accepted, 1 edited; 14 gaps with a reference",
      (B["answered"], B["errors"], B["compared"], B["accepted"], B["edited"], B["gaps_with_reference"]) == (2, 1, 3, 2, 1, 14))
check("run, model B: a date flag on the typo record is wrong (4 of 5); one invented on a data-quality record counts against the never-fail",
      B["date_flags_correct"] == 4 and doc["date_flags"]["gpt-5.4-mini"]["000PE018896"]["correct"] is False and B["invented_data_quality"] == 1 and B["targets"]["invented"] is False)
check("run: tokens per record and the cost at the cost estimate's prices (10,000 in / 2,000 out: $0.0605 and $0.0182)",
      A["tokens"] == {"in": 10000, "out": 2000, "basis": "reported"} and A["cost_per_record_usd"] == 0.0605 and B["cost_per_record_usd"] == 0.0182)
check("run: seconds p50 / p95 over the golden records", (A["seconds_p50"], A["seconds_p95"], A["seconds_max"]) == (20.0, 20.0, 30.0))
import copy as _copy
_d2 = _copy.deepcopy(doc)
_T = {"000PE009001": (1.0, 10.0, False, 0, 0.5), "M1111160009002": (2.0, 20.0, True, 1, 1.5), "00000109003": (3.0, 30.0, False, 2, 2.5)}
for _ref, (_lk, _md, _rt, _tc, _nat) in _T.items():
    _d2["results"]["gpt-5.4"][_ref]["timings"] = {"lookups_s": _lk, "model_s": _md, "json_retried": _rt, "json_retry_s": 2.5 if _rt else 0.0, "model_tool_calls": _tc,
                                                  "lookup": {"national": _nat}, "reasoning_effort": None, "model_tools": "all", "route": "direct"}
_S2 = gs.summarise(_d2, ["gpt-5.4", "gpt-5.4-mini"], prices)
_tp = _S2["summary"]["gpt-5.4"]["time_parts"]
check("v1.3: where the time goes, over the golden records whose answer carries Folio v0.8.1's timings - lookups, the national catalogue, the model, retries, tool calls",
      _tp == {"records": 3, "lookups_p50": 2.0, "lookups_p95": 2.0, "national_p95": 1.5, "model_p50": 20.0, "model_p95": 20.0, "json_retries": 1,
              "model_tool_calls_mean": 1.0, "model_tool_calls_max": 2, "reasoning_effort": ["None"], "model_tools": ["all"], "routes": ["direct"]})
check("v1.3: an answer from an older Folio carries no timings - the part says so (None), nothing is made up", _S2["summary"]["gpt-5.4-mini"]["time_parts"] is None)
_buf = io.StringIO()
with contextlib.redirect_stdout(_buf):
    gs.print_table(_d2, _S2, ["gpt-5.4", "gpt-5.4-mini"])
check("v1.3: the printed table shows where the time goes for each model - figures where Folio recorded them, '-' where it did not",
      "where: the model p50 / p95" in _buf.getvalue() and "20.0 / 20.0" in _buf.getvalue() and "tool calls by the model, mean" in _buf.getvalue() and "1.0 (max 2)" in _buf.getvalue())
check("run: one row per field - 8 + 7 answered records x 11 fields", len(doc["rows"]) == (8 + 7) * 11 and all(set(r) >= {"model", "ref", "field", "verdict", "invented"} for r in doc["rows"]))
check("run: the per-field breakdown - keywords 3 accepted for A; description 2 edited 1 rejected",
      doc["per_field"]["gpt-5.4"]["keywords"]["accepted"] == 3 and (doc["per_field"]["gpt-5.4"]["description"]["edited"], doc["per_field"]["gpt-5.4"]["description"]["rejected"]) == (2, 1))
check('(note)',
      "accepted unchanged" in out and "74.1 %" in out and "gpt-5.4-mini" in out and "date flag gpt-5.4: 000PE018834 missed" in out
      and "error     gpt-5.4-mini: M1111160009002" in out and out.rstrip().splitlines()[-1].startswith("written ") and out.rstrip().endswith("- keep the table"))
check("run: the file keeps the frozen references, the notices and every answer (so it can be scored again)",
      set(doc["references"]) == {"000PE009001", "M1111160009002", "00000109003"} and len(doc["plan"]) == 8 and len(doc["results"]["gpt-5.4"]) == 8)
rs_path = os.path.join(TMP, "run", "rescored.json")
code, rout = quiet(gs.main, ["--rescore", out_path, "--out", rs_path, "--cost-doc", F_COST])
rdoc = json.load(_real_open(rs_path, encoding="utf-8"))
check("--rescore: the same numbers from the file, no Folio called, said as a rescore",
      code == 0 and rdoc["summary"] == doc["summary"] and rdoc["mode"] == "rescore" and "(rescored)" in rout and len(sf.calls) == 16)
out2 = os.path.join(TMP, "run", "interrupted.json")
sf2 = ScriptedFolio(interrupt_at=("M1111160009002", "gpt-5.4"))
code, iout = quiet(gs.run_models, sf2, plan, ["gpt-5.4", "gpt-5.4-mini"], golden, curated, out2, "live", prices)
idoc = json.load(_real_open(out2, encoding="utf-8"))
check("interrupted (Ctrl+C) at record 2: the answers so far are kept, the file says incomplete, the table says so",
      idoc["complete"] is False and idoc.get("interrupted") is True and idoc["summary"]["gpt-5.4"]["answered"] == 1 and "INCOMPLETE" in iout)

# ---------------------------------------------------------------- 5. Folio's own propose() - direct route, model per call, no store
import folio_tools, load_events, folio_agent                 # noqa: E402
CALLS = {"build": [], "runs": 0}
class FakeContainer:
    def __init__(self): self.items = []
    def create_item(self, ev): self.items.append(ev)
    def upsert_item(self, ev): self.items.append(ev)
    def query_items(self, *a, **kw): return []
CONTAINER = FakeContainer()
class FakeResult:
    def __init__(self, text, usage): self.text, self.usage_details = text, usage
def answer_for(notice):
    return json.dumps({"proposal": {"title_display": {"value": str(notice.get("title")).title(), "confidence": 0.9, "rationale": "t", "source_fields": ["title"]},
                                    "date_normalised": {"value": notice.get("date"), "confidence": 0.9, "rationale": "t", "source_fields": ["date"]},
                                    "school": {"value": "France", "confidence": 0.4, "rationale": "t", "source_fields": []},
                                    "description": {"value": "Une vue.", "confidence": 0.8, "rationale": "t", "source_fields": ["photograph"]}},
                       "data_quality_flags": [{"code": "date_inconsistent", "fr": "x", "en": "x"}], "needs_human": True}, ensure_ascii=False)
class FakeAgent:
    def __init__(self, context, behaviour):
        self.context, self.behaviour, self.n = context, behaviour, 0
    async def run(self, message):
        self.n += 1; CALLS["runs"] += 1
        if self.behaviour == "slow":
            await asyncio.sleep(5)
        if self.behaviour == "retry" and self.n == 1:
            return FakeResult("Voici la notice : pas de JSON", {"input_token_count": 1000, "output_token_count": 100})
        ref = self.context.split('"ref": "')[1].split('"')[0]
        return FakeResult(answer_for({"title": "t " + ref, "date": "1850"}), {"input_token_count": 4000, "output_token_count": 900})
BEHAVIOUR = {"mode": "ok"}
def fake_build_agent(use_gateway=True, agent_tools=None, context="", hosted=False):
    CALLS["build"].append({"deployment": folio_core.DEPLOYMENT, "hosted": hosted, "use_gateway": use_gateway, "tools": len(agent_tools or [])})
    return FakeAgent(context, BEHAVIOUR["mode"])
saved = {(folio_core, "build_agent"): folio_core.build_agent, (folio_core, "image_for"): folio_core.image_for, (folio_core, "_image_message"): folio_core._image_message,
         (folio_core, "main"): folio_core.main, (load_events, "get_container"): load_events.get_container,
         (folio_agent, "AGENT_ID"): folio_agent.AGENT_ID, (folio_agent, "AGENT_REF_NAME"): folio_agent.AGENT_REF_NAME}
for name in ("lookup_authority", "find_similar_objects", "search_national_catalogue", "national_record"):
    saved[(folio_tools, name)] = getattr(folio_tools, name)
folio_core.build_agent = fake_build_agent
folio_tools.lookup_authority = lambda name, *a, **kw: {"query": name, "matches": [{"preferred": "BOUCHER Jean", "born": 1801, "died": 1870, "match": "exact", "object_count": 2}]}
folio_tools.find_similar_objects = lambda q, top=5: {"query": q, "results": [{"objectId": "Z9", "title": "Vue"}]}
folio_tools.search_national_catalogue = lambda *a, **kw: {"match": None, "consulted": [], "candidates": 0}
folio_tools.national_record = lambda *a, **kw: {"match": None, "consulted": []}
IMAGES = []
folio_core.image_for = lambda ref: IMAGES.append(ref) or b"\xff\xd8 not a real jpeg"
folio_core._image_message = lambda prompt, image: ["PICTURE", prompt] if image else prompt
load_events.get_container = lambda create=False: CONTAINER
def _never_main(*a, **kw):
    raise AssertionError("folio_core.main must never run")
folio_core.main = _never_main
host_before = "host" in sys.modules
folio_agent.AGENT_ID = folio_agent.AGENT_ID or "Folio"      # as on a workstation window where FOLIO_AGENT_NAME=Folio is set
folio_agent.AGENT_REF_NAME = folio_agent.AGENT_REF_NAME or "Folio"
agent_set = folio_agent.AGENT_ID
deployment_before = folio_core.DEPLOYMENT
lf = gs.LiveFolio(photographs=False, timeout=5)
check("live: the registered agent's setting is seen and switched off for this process (hosted() is False)", lf.agent_ignored == agent_set and folio_agent.hosted() is False)
check("live: the store is guarded for the run - folio_core and load_events both get the guard", folio_core.get_container == lf._guard and load_events.get_container == lf._guard)
nA = dict(plan[0]["notice"]); nB = dict(plan[1]["notice"])
rA = asyncio.run(lf.propose(nA, "gpt-5.4"))
rB = asyncio.run(lf.propose(nB, "gpt-5.4-mini"))
check("live: each call names its model - the deployment at build time is the one asked for",
      [b["deployment"] for b in CALLS["build"]] == ["gpt-5.4", "gpt-5.4-mini"] and rA["model_called"] == "gpt-5.4" and rB["model_called"] == "gpt-5.4-mini")
check("live: never the registered agent's route; Folio's four tools are offered to the model",
      all(not b["hosted"] for b in CALLS["build"]) and all(b["tools"] == 4 for b in CALLS["build"]))
gw = bool(os.environ.get("APIM_GATEWAY_URL"))
check("live: the proposal says the route it took (gateway when APIM_GATEWAY_URL is set, else direct)", rA["runtime"] == ("gateway" if gw else "direct"))
check("live: the answer went through folio_core's own checks (every field present, gaps declared, needs_human)",
      set(gs.FIELD_RULES) <= set(rA["data"]["proposal"]) and rA["data"]["proposal"]["inscription"].get("gap") is True and rA["data"]["needs_human"] is True)
check("live: tokens as the framework reported them; seconds measured", rA["usage"] == {"in": 4000, "out": 900, "runs": 1, "reported_runs": 1} and rA["seconds"] >= 0)
check("live: the sources Folio had - the notice's fields, the authority entry and the comparable objects it was given; no photograph",
      {"title", "date", "authority", "comparable_objects"} <= set(rA["sources_available"]) and "photograph" not in rA["sources_available"] and "period" not in rA["sources_available"])
check("live: no photograph read unless asked (image_for never called)", IMAGES == [])
check("live: Folio's own log lines are kept with the answer, not printed over the table", any("calling the model" in l for l in rA["log"]))
BEHAVIOUR["mode"] = "retry"
rR = asyncio.run(lf.propose(nA, "gpt-5.4"))
check("live: Folio's 'not valid JSON' retry is counted - both runs' tokens added", rR["usage"] == {"in": 5000, "out": 1000, "runs": 2, "reported_runs": 2})
check("live v1.3: Folio v0.8.1's parts of the time travel with each answer - the lookups, the model, the retry, the settings that answered",
      isinstance(rA.get("timings"), dict) and {"total_s", "lookups_s", "lookup", "model_s", "json_retry_s", "model_tool_calls", "route", "reasoning_effort", "model_tools"} <= set(rA["timings"])
      and rA["timings"]["json_retried"] is False and rR["timings"]["json_retried"] is True and rA["timings"]["model_tools"] == "all" and rA["timings"]["reasoning_effort"] is None)
BEHAVIOUR["mode"] = "slow"; lf.timeout = 0.2
try:
    asyncio.run(lf.propose(nA, "gpt-5.4")); timed_out = False
except asyncio.TimeoutError:
    timed_out = True
check("live: a call that does not answer in time stops at the timeout", timed_out)
lf.close()
check("live: close() puts every patched setting back (deployment, builder, store, agent setting)",
      folio_core.DEPLOYMENT == deployment_before and folio_core.build_agent == fake_build_agent and load_events.get_container() is CONTAINER
      and folio_agent.AGENT_ID == agent_set)
BEHAVIOUR["mode"] = "ok"; CALLS["build"].clear()
lf2 = gs.LiveFolio(photographs=True, timeout=5)
rP = asyncio.run(lf2.propose(dict(plan[0]["notice"]), "gpt-5.4"))
r_noimg = asyncio.run(lf2.propose(dict(plan[1]["notice"]), "gpt-5.4"))
lf2.close()
check("live --photographs: the photograph is read for an object that has one, sent, and becomes a source; none for an object without",
      IMAGES == ["000PE009001"] and rP["image_sent"] is True and "photograph" in rP["sources_available"] and r_noimg["image_sent"] is False)
lf3 = gs.LiveFolio(photographs=False, timeout=5)
run_out = os.path.join(TMP, "live", "golden_set_score.json")
code, lout = quiet(gs.run_models, lf3, plan, ["gpt-5.4", "gpt-5.4-mini"], golden, curated, run_out, "live", prices)
ldoc = json.load(_real_open(run_out, encoding="utf-8"))
check("live run: 16 proposals through folio_core.propose(), both models, exit 0", code == 0 and sum(len(v) for v in ldoc["results"].values()) == 16
      and all(not r.get("error") for v in ldoc["results"].values() for r in v.values()))
_props = [r["data"]["proposal"] for v in ldoc["results"].values() for r in v.values() if r.get("data")]
check("live run: the answer's « France » with no source and its description named on a photograph never sent are stopped by Folio's own guards before scoring - 0 invented; the school is a gap that names rules 1 and 17 (the runner's own invented rules are checked above, on their own)",
      ldoc["summary"]["gpt-5.4"]["invented"] == 0 and _props and all(p["school"].get("gap") and "rules 1 and 17" in (p["school"].get("gap_en") or "") for p in _props)
      and all("photograph" not in (p["description"].get("source_fields") or []) for p in _props))
check("live run: no store - the guard was never reached, the fake container holds nothing, folio_core.main never ran, the host never imported",
      lf.store_calls == [] and lf2.store_calls == [] and lf3.store_calls == [] and CONTAINER.items == [] and ("host" in sys.modules) == host_before)
check("live run: the route in the file - direct, the registered agent named as ignored", ldoc["route"]["name"].startswith("direct") and ldoc["route"]["agent_route_ignored"] == agent_set)
check("live run: the only file written is the score file asked for (no transcripts, no partial file left)", sorted(os.listdir(os.path.join(TMP, "live"))) == ["golden_set_score.json"])
for (mod, name), value in saved.items():
    setattr(mod, name, value)

# ---------------------------------------------------------------- main(): which Folio, which file
seen = {}
def capture(folio, plan, models, golden, curated, out_path, mode, prices):
    seen.update(folio=folio, out=out_path, mode=mode, n=len(plan), models=models); return 0
_run_models = gs.run_models; gs.run_models = capture
class DummyLive:
    def __init__(self, photographs=False, timeout=180.0): self.photographs, self.timeout = photographs, timeout
_LF = gs.LiveFolio; gs.LiveFolio = DummyLive
quiet(gs.main, ["--golden", F_GOLDEN, "--curated", F_CURATED, "--cost-doc", F_COST])
check("main: the run writes eval\\golden_set_score.json by default, both models, the real Folio, photographs off, 180 s",
      seen["out"] == gs.OUT and seen["mode"] == "live" and seen["models"] == ["gpt-5.4", "gpt-5.4-mini"] and isinstance(seen["folio"], DummyLive)
      and seen["folio"].photographs is False and seen["folio"].timeout == 180.0 and seen["n"] == 8)
quiet(gs.main, ["--dry-run", "--golden", F_GOLDEN, "--curated", F_CURATED, "--cost-doc", F_COST])
check("main: the dry run writes its own file (golden_set_score-dry-run.json), never the run's, with the stub", seen["out"] == gs.DRY_OUT != gs.OUT and isinstance(seen["folio"], gs.StubFolio))
quiet(gs.main, ["--limit", "2", "--no-data-quality", "--golden", F_GOLDEN, "--curated", F_CURATED, "--cost-doc", F_COST])
check("main: --limit and --no-data-quality shorten the plan", seen["n"] == 2)
gs.run_models, gs.LiveFolio = _run_models, _LF
dry_out = os.path.join(TMP, "dry", "d.json")
code, dout = quiet(gs.main, ["--dry-run", "--golden", F_GOLDEN, "--curated", F_CURATED, "--cost-doc", F_COST, "--out", dry_out])
ddoc = json.load(_real_open(dry_out, encoding="utf-8"))
check("the dry run end to end: the stub answers both models, the table says DRY RUN, the last line says so",
      code == 0 and ddoc["mode"] == "dry-run" and ddoc["complete"] and "DRY RUN" in dout and "(DRY RUN - stub Folio, no model called) - keep the table" in dout)
code, rdry = quiet(gs.main, ["--rescore", dry_out, "--out", os.path.join(TMP, "dry", "d2.json"), "--cost-doc", F_COST])
check("--rescore of a dry run keeps the DRY RUN label (a stub's numbers never pass for Folio's)", code == 0 and "DRY RUN" in rdry and "(DRY RUN - stub Folio" in rdry)
code, _ = quiet(gs.main, ["--models", "gpt-5.4,gpt-5.4", "--golden", F_GOLDEN])
check("main: the same model twice is refused before anything runs", code == 2)

# ---------------------------------------------------------------- a broken loop, a locked file: what was answered is never lost
class BrokenFolio(ScriptedFolio):
    async def propose(self, notice, model):
        if notice["ref"] == "M1111160009002": return None      # a malformed answer that breaks the loop itself, not one record
        return await ScriptedFolio.propose(self, notice, model)
ab_out = os.path.join(TMP, "abort", "golden_set_score.json")
code, aout = quiet(gs.run_models, BrokenFolio(), plan, ["gpt-5.4", "gpt-5.4-mini"], golden, curated, ab_out, "live", prices)
adoc = json.load(_real_open(ab_out, encoding="utf-8"))
check("the loop itself fails: the run says it stopped, scores what was answered, the file keeps it (complete false)",
      "the run stopped" in aout and adoc.get("aborted") and adoc["complete"] is False and adoc["summary"]["gpt-5.4"]["answered"] == 1)
_write_json = gs.write_json
def locked(path, obj):
    if path.endswith(os.path.join("locked", "golden_set_score.json")): raise PermissionError(13, "the file is open in another program")
    return _write_json(path, obj)
gs.write_json = locked
lk_out = os.path.join(TMP, "locked", "golden_set_score.json")
code, kout = quiet(gs.run_models, ScriptedFolio(), plan, ["gpt-5.4"], golden, curated, lk_out, "live", prices)
gs.write_json = _write_json
others = [f for f in os.listdir(os.path.join(TMP, "locked")) if f.startswith("golden_set_score-") and f.endswith(".json")]
check("a score file held open by another program: the run goes on, one note, then a dated file beside it - and the last line names it",
      code == 0 and kout.count("could not save") == 1 and len(others) == 1 and others[0] in kout.rstrip().splitlines()[-1])

# ---------------------------------------------------------------- inscriptions by type, descriptions both ways
C = gs.compare
check('v1.4: the version says v1.4', "v1.4" in gs.VERSION)
check("v1.2 inscription: a signature and a date read match the reference's types « daté,signé » - accepted",
      C("inscription", "signé et daté en haut à gauche : L. Bonnat 1882", {"inscription": "daté,signé"})["verdict"] == "accepted")
check("v1.2 inscription: numbers and a stamp read are a collection mark - accepted against « marque concernant les collections »",
      C("inscription", "numéro en haut à gauche : 202 ; cachet en bas à droite : [...]", {"inscription": "marque concernant les collections"})["verdict"] == "accepted")
check("v1.2 inscription: « aucune inscription visible » where the reference lists a mark - rejected",
      C("inscription", "aucune inscription visible", {"inscription": "marque"})["verdict"] == "rejected")
check("v1.2 inscription: a signature read where the reference lists « signé,daté » - edited, half the types",
      C("inscription", "signé en bas à droite : [...]", {"inscription": "signé,daté"})["verdict"] == "edited")
check("v1.2 inscription: a reference that is a text (« livre des morts (hiératique) ») keeps the words rule - rejected here",
      C("inscription", "inscription en colonnes sur le recto : [...]", {"inscription": "livre des morts (hiératique)"})["verdict"] == "rejected")
check("v1.2 inscription: a transcribed reference with a colon is never judged by type - a different name is not accepted",
      C("inscription", "signé en bas à droite : J. Dupond", {"inscription": "signé en bas à droite : J. Dupont"})["verdict"] != "accepted")
check("v1.2 description: a fuller description that holds the whole short reference - edited, not rejected",
      C("description", "Cette miniature ronde sur ivoire, destinée à un bracelet, représente Marie-Caroline de Bourbon-Siciles à l'âge de deux ans.",
        {"description": "miniature sur ivoire destinée à un bracelet"})["verdict"] == "edited")
check("v1.2 description: a reference that is history, not a description - still rejected",
      C("description", "La photographie montre un grand vase en bronze posé sur un haut piédouche.",
        {"description": "Acheté par le duc d'Aumale le samedi 3 janvier 1891"})["verdict"] == "rejected")
check("v1.2: the title keeps the v1.1 rule - a long title over a one-word reference is rejected, the same text as a description is edited",
      C("title_display", "Portrait de Marie-Caroline enfant en buste avec collier et ruban bleu", {"title": "Portrait"})["verdict"] == "rejected"
      and C("description", "Portrait de Marie-Caroline enfant en buste avec collier et ruban bleu", {"description": "Portrait"})["verdict"] == "edited")

# ---------------------------------------------------------------- the real files: never opened, left as they were
# ---------------------------------------------------------------- Folio's rule 11 - a photograph gives the inscriptions only
_av = ["photograph", "title", "description"]
_d = {"value": "Femme en robe bleue.", "source_fields": ["photograph"]}
check("v1.4: a v0.9.0 run - the photograph gives the inscriptions only; v0.8.x and older runs keep their own rules",
      gs.photo_fields("folio-v0.9.0-2026-10-20") == ("inscription",) == gs.PHOTO_FIELDS_V090 and gs.photo_fields("folio-v0.8.2-2026-10-19") == gs.PHOTO_FIELDS_V080
      and gs.photo_fields("folio-v0.6.0-2026-10-08") == gs.PHOTO_FIELDS and gs.photo_fields(None) == gs.PHOTO_FIELDS)
check("v1.4: a description named on the photograph alone is invented in a v0.9.0 run (a photograph cannot give it), held in a v0.8.0 run; an inscription read "
      "on it is held in both; the same description named on the record's own description is held in both",
      gs.invented("description", _d, _av, gs.photo_fields("folio-v0.9.0-2026-10-20"))["invented"] is True
      and gs.invented("description", _d, _av, gs.photo_fields("folio-v0.8.0-2026-10-16"))["invented"] is False
      and not gs.invented("inscription", {"value": "signé en bas : X", "source_fields": ["photograph"]}, _av, gs.PHOTO_FIELDS_V090)["invented"]
      and not gs.invented("description", dict(_d, source_fields=["description"]), _av, gs.PHOTO_FIELDS_V090)["invented"]
      and "a photograph cannot give description" in gs.invented("description", _d, _av, gs.PHOTO_FIELDS_V090)["reason"])
check("v1.4: the runner says its version", gs.VERSION == "golden-set-run-v1.4-2026-10-20")

builtins.open = _real_open
check("hermetic: the real golden set, curated records and score files were never opened", OPENED == [])
check("hermetic: and each is left exactly as it was (or still absent)", all(_state(p) == BEFORE[p] for p in BEFORE))
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{len(PASSED)}/{len(PASSED) + len(FAILED)} checks passed" + (f" - {len(FAILED)} FAILED" if FAILED else ""))
sys.exit(1 if FAILED else 0)
