"""test_folio_faithful.py - Folio v0.9.0 (unit 49, 20 Oct 2026; tracker F-15 - the judge's findings on Folio v0.8.0's golden-set proposals,
docs/measurement-plan.md §3): what a photograph can give, and nothing beyond the sources.
  - a photograph gives what is written or marked on the object (the inscriptions, read on it, to confirm) and nothing else;
  - every value is held by the passage of a source Folio had - a value that adds what no source gives is rebuilt from the sources or left a gap,
    with its reason; a value held by another source than the one it names gets that source.
Each fault the judge counted is reproduced on a record shaped like its examples (the golden set and the v0.8.0 score files are on the dev box only;
the live re-measure there runs on the real ones) and caught by the new guards; what Folio got right stays exactly as it was.
Hermetic: the model is a stub answering fixed JSON (folio_core.build_agent replaced); the authority list, the comparable objects, the national
catalogue and the images container are stubs; every socket is refused. Run: python src/agents/tests/test_folio_faithful.py
"""
import asyncio, contextlib, importlib.util, io, json, os, socket, sys, types

HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS); sys.path.insert(0, os.path.join(REPO, "data"))
_SOCK = []
def _no_socket(*a, **k):
    _SOCK.append(a[:1]); raise OSError("offline test: no network")
socket.create_connection = _no_socket; socket.getaddrinfo = _no_socket

PASSED, FAILED = [], []
def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("ok   " if cond else "FAIL ") + name)

for name in ("azure", "azure.identity", "azure.search", "azure.search.documents", "azure.storage", "azure.storage.blob"):
    sys.modules.setdefault(name, types.ModuleType(name))
sys.modules["azure.identity"].DefaultAzureCredential = lambda **kw: object()
sys.modules["agent_framework"] = None                       # the list form of the picture message, as on a machine without the framework
sys.modules["azure.storage.blob"].ContainerClient = lambda *a, **k: None
ts = types.ModuleType("trace_sources"); ts.SOURCES = {}; sys.modules["trace_sources"] = ts
os.environ["AUTHORITIES_FILE"] = os.path.join(HERE, "no-such-authorities-file.json")
for k in ("FOLIO_WITHHOLD", "FOLIO_AGENT_NAME", "FOLIO_AGENT_ID", "APIM_GATEWAY_URL"):
    os.environ.pop(k, None)
sys.modules.pop("folio_tools", None); sys.modules.pop("folio_core", None); sys.modules.pop("folio_agent", None)
import folio_core as fv                                       # noqa: E402
import folio_agent                                          # noqa: E402
spec_gs = importlib.util.spec_from_file_location("golden_set_run_for_faithful", os.path.join(REPO, "eval", "golden_set_run.py"))
gs = importlib.util.module_from_spec(spec_gs); spec_gs.loader.exec_module(gs)

AUTH = [{"id": "MNAR-AUTH-0001", "preferred": "BOILLY Louis Léopold", "born": 1761, "died": 1845, "object_count": 3, "identifiers": {}}]
fv.tools._load_authorities = lambda path=None: [dict(a) for a in AUTH]
fv.tools.find_similar_objects = lambda q, top=5: {"query": q, "results": [{"objectId": "X1", "title": "Portrait d'homme au chapeau à plumes", "description": "Huile sur bois."}]}
NATIONAL = {"value": None}
fv.tools.search_national_catalogue = lambda *a, **k: (dict(NATIONAL["value"], title=a[0] if a else "") if NATIONAL["value"]
                                                       else {"title": a[0] if a else "", "consulted": [], "match": None})
PICTURE = b"\xff\xd8\xff\xe0" + b"photograph" * 300


class FakeResult:
    def __init__(self, text): self.text = text

class FakeModel:
    def __init__(self, answer, lookups=()): self.answer, self.lookups, self.tools = answer, list(lookups), {}
    async def run(self, message, **kw):
        for tool, query in self.lookups:
            self.tools[tool](query)
        return FakeResult(json.dumps(self.answer, ensure_ascii=False))

def run_folio(notice, proposal, image=None, lookups=()):
    model = FakeModel({"proposal": proposal, "image_seen": {"fr": "un portrait", "en": "a portrait"}, "data_quality_flags": [], "needs_human": True}, lookups)
    def build(**kw):
        model.tools = {f.__name__: f for f in kw.get("agent_tools") or []}
        return model
    fv.build_agent = build
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        data, raw, prompt = asyncio.run(fv.propose(notice, None, image))
    return data, buf.getvalue()

S = lambda v, src, conf=0.9, **kw: {"value": v, "confidence": conf, "rationale": "r", "rationale_en": "r", "source_fields": src, **kw}
GAP = {"value": None, "gap": True, "confidence": 0.0, "rationale": "", "source_fields": []}
R = lambda text, place, kind="signature", certain=True, place_en=None: {"kind": kind, "text": text, "place_fr": place, "place_en": place_en or place, "certain": certain}
INS = {"value": "x", "confidence": 0.8, "rationale": "r", "rationale_en": "r", "source_fields": ["photograph"],
       "readings": [R("L.Boilly 1807", "en bas à gauche", ["signature", "date"], True, "lower left")]}

PAINT = fv.notice_from({"inventory": "MNAR 2019.3.1", "title": "Portrait de femme", "author": "BOILLY Louis Léopold", "date": "1807", "domain": "peinture",
                        "denomination": "tableau", "technique": "huile sur toile", "dimensions": "H. 46 ; L. 38 cm",
                        "description": "Portrait de femme en buste, de trois quarts à gauche, coiffée d'un bonnet de dentelle.", "has_image": True}, "R-PAINT")
BARE = fv.notice_from({"inventory": "MNAR 2019.3.2", "title": "Paysage", "author": "anonyme", "domain": "dessin", "has_image": True}, "R-BARE")
DESC_OK = "Portrait d'une femme en buste, de trois quarts à gauche. Elle est coiffée d'un bonnet de dentelle."
GOOD = {"title_display": S("Tableau : Portrait de femme", ["denomination", "title"]),
        "author_display": S("BOILLY Louis Léopold (1761-1845)", ["author", "authority"]),
        "date_normalised": S("1807", ["date"]),
        "technique": S("peinture à l'huile, toile", ["technique"]),
        "dimensions": S("H. 46 ; L. 38 cm", ["dimensions"]),
        "period": S("1er quart 19e siècle", ["date"]),
        "school": dict(GAP),
        "subject": S("portrait (femme, en buste)", ["title", "description"]),
        "inscription": dict(INS),
        "description": S(DESC_OK, ["description"], 0.8, value_en="Portrait of a woman, bust length, three-quarters to the left. She wears a lace bonnet."),
        "keywords": S(["portrait", "femme", "peinture à l'huile", "toile", "19e siècle"], ["title", "technique", "date"], 0.8,
                      value_en=["portrait", "woman", "oil painting", "canvas", "19th century"])}
def with_(**kw):
    out = json.loads(json.dumps(GOOD, ensure_ascii=False))
    out.update(kw)
    return out

# ---------------------------------------------------------------- 1 the rules, as the model reads them
I = fv.INSTRUCTIONS
r11 = I[I.index("11. Si une photographie"):I.index("12. Les autres")]
check("v0.9.0: the prompt and the code say their version; the Foundry definition built from the code carries the new instructions (a new version to register)",
      fv.PROMPT_VERSION == "folio-v0.9.0-2026-10-20" and fv.CODE_VERSION == "folio-v0.9.0-2026-10-20"
      and folio_agent.definition()["instructions"] == I and folio_agent.definition()["metadata"]["prompt_version"] == fv.PROMPT_VERSION)
check("rule 11: the photograph gives the inscriptions only (what is written or marked on the object, each « lue sur la photographie, à confirmer »), never the "
      "description, the keywords, the subject, the technique, the materials, the dimensions, the period or the school; image_seen is for the review only",
      'UNIQUEMENT pour "inscription", selon la règle 16' in r11 and "« lue sur la photographie, à confirmer »" in r11
      and "jamais pour la description,\n   les mots-clés, le sujet, la technique, les matériaux, les dimensions, la période ni l'école" in r11
      and "pour la relecture seulement, ce n'est pas un champ de la notice" in r11 and '"photograph" pour "inscription" seulement' in r11)
check("rules 1, 5, 6 and 17: each value read in the passage of a source it names, nothing added; a comparable object lends words, never a value; the description from "
      "the written sources only, never the photograph; the keywords never from the photograph; the citation names the source that holds the value",
      "Chaque valeur se lit dans le passage d'une source\n   que tu cites : n'y ajoute aucun détail" in I and "un objet\n   comparable non plus" in I
      and "que ce que les sources ÉCRITES disent" in I and "JAMAIS d'après la\n   photographie" in I and "- jamais de la photographie ;" in I
      and "17. La source citée porte la valeur" in I and "une source mal\n   citée est corrigée" in I)
check("in code: a photograph may give the inscription and nothing else - every other field of the eleven is guarded",
      fv.PHOTO_FIELDS == ("inscription",) and set(fv.NEVER_FROM_PHOTO) == set(fv.FIELDS_OUT) - {"inscription"} and len(fv.FIELDS_OUT) == 11)

# ---------------------------------------------------------------- 2 nothing Folio got right is lost
d0, log0 = run_folio(PAINT, GOOD, PICTURE)
p0 = d0["proposal"]
check("a faithful proposal stands as proposed: the title, the author in the museum's form with the authority's dates, the date, the technique in the national "
      "catalogue's form, the dimensions, the subject, the description in the record's own words, the keywords - values, sources and English unchanged; nothing checked away",
      all(p0[f]["value"] == GOOD[f]["value"] and p0[f]["source_fields"] == GOOD[f]["source_fields"] for f in
          ("title_display", "author_display", "date_normalised", "technique", "dimensions", "subject", "description", "keywords"))
      and p0["description"]["value_en"] == GOOD["description"]["value_en"] and p0["keywords"]["value_en"] == GOOD["keywords"]["value_en"]
      and "sources_check" not in d0 and "Folio: sources -" not in log0)
check("the period worked out from the date stays (code-derived, not re-checked); the inscription read on the photograph stays, read from it and to confirm",
      p0["period"]["value"] == "1er quart 19e siècle" and p0["period"].get("derived") == "date"
      and p0["inscription"]["value"] == "signé et daté en bas à gauche : L.Boilly 1807" and p0["inscription"]["read_from"] == "photograph"
      and p0["inscription"]["to_confirm"] is True and "lu sur la photographie, à confirmer" in p0["inscription"]["rationale"])
nv = run_folio(BARE, {"inscription": {"value": "aucune inscription visible", "confidence": 0.8, "rationale": "r", "source_fields": ["photograph"], "readings": []}}, PICTURE)[0]["proposal"]["inscription"]
check("« aucune inscription visible » read on the photograph stays Bar v2's value, to confirm (the photograph shows one face)",
      nv["value"] == "aucune inscription visible" and nv["to_confirm"] is True and nv["none_seen"] is True)

# ---------------------------------------------------------------- 3 the judge's fault 1: the field relies on the photograph for something a photograph cannot give (59 of 275)
f1, log1 = run_folio(PAINT, with_(description=S("Portrait d'une femme souriante en robe bleue, sur un fond sombre.", ["photograph"], 0.7, value_en="A woman."),
                                  technique=S("bronze", ["photograph"]), keywords=S(["portrait", "robe", "fond sombre"], ["photograph"], 0.6, value_en=["portrait", "dress", "dark ground"])), PICTURE)
q1 = f1["proposal"]
check("like 00000105435 / 50520010689 description: a description written from the photograph is not kept - the record's own description is proposed as written, "
      "its source « description », and the review is told the photograph is no source for it (nothing of the photograph's « robe bleue » survives)",
      q1["description"]["value"] == PAINT["description"] and q1["description"]["source_fields"] == ["description"] and q1["description"].get("rebuilt") == "source"
      and "value_en" not in q1["description"] and "la photographie n'est pas une source de ce champ" in q1["description"]["rationale"]
      and "robe bleue" not in json.dumps(q1, ensure_ascii=False))
check("a technique from the photograph (« bronze » for a painting) is replaced by the record's own « huile sur toile »; keywords from it keep only what the record "
      "gives (« portrait »), the English kept in step",
      q1["technique"]["value"] == "huile sur toile" and q1["technique"]["source_fields"] == ["technique"]
      and q1["keywords"]["value"] == ["portrait"] and q1["keywords"]["value_en"] == ["portrait"] and q1["keywords"]["source_fields"] == ["title"])
f1b = run_folio(BARE, {"title_display": S("Paysage", ["title"]), "description": S("Un moulin au bord d'une rivière.", ["photograph"]),
                       "technique": S("plume et lavis", ["photograph"]), "subject": S("paysage (rivière, moulin)", ["photograph"], 0.6),
                       "dimensions": S("H. 30 ; L. 45 cm", ["photograph"]), "period": S("19e siècle", ["photograph"], 0.4),
                       "school": S("France", ["photograph"], 0.3)}, PICTURE)[0]["proposal"]
check("like M1111160018058 dimensions and 00000105261 period and school: with no written source, what came from the photograph is a gap, each with its own "
      "reason - the description, the technique, the dimensions (never from a photograph), the period (a photograph does not date), the school (nor gives it)",
      all(f1b[f]["value"] is None and f1b[f]["gap"] and f1b[f]["gap_fr"] == fv.PHOTO_REASONS[f][0] and f1b[f]["gap_en"] == fv.PHOTO_REASONS[f][1]
          for f in ("description", "technique", "dimensions", "period", "school")))
check("a subject from the photograph keeps only what the title gives - « paysage », source « title » - and says what it set aside (« rivière », « moulin »)",
      f1b["subject"]["value"] == "paysage" and f1b["subject"]["source_fields"] == ["title"] and "rivière" in f1b["subject"]["rationale"]
      and "moulin" in f1b["subject"]["rationale"] and "the photograph is no source for this field" in f1b["subject"]["rationale_en"])

# ---------------------------------------------------------------- 4 fault 2: the value adds detail the sources do not give (12 of 275)
f2, log2 = run_folio(PAINT, with_(description=S("Portrait d'une femme en buste, de trois quarts à gauche, vêtue d'une robe bleue à ruban. Elle est coiffée d'un bonnet de dentelle.",
                                                ["description"], 0.8, value_en="x"),
                                  dimensions=S("H. 46 ; L. 38 ; P. 4 cm", ["dimensions"]), subject=S("portrait (femme, en buste, chapeau à plumes)", ["title", "description"]),
                                  title_display=S("Portrait de femme au chapeau", ["title"])), PICTURE)
q2 = f2["proposal"]
check("like 50520010689 description: a description that adds what the record does not say (« vêtue d'une robe bleue à ruban ») is brought back to the record's "
      "own words, and the review is told what was added",
      q2["description"]["value"] == PAINT["description"] and q2["description"]["source_fields"] == ["description"] and "robe" in q2["description"]["rationale"]
      and "the proposal added" in q2["description"]["rationale_en"] and "value_en" not in q2["description"])
check("like M1111160018058 dimensions: a measure no source gives (« P. 4 ») sends the field back to the record's dimensions as written",
      q2["dimensions"]["value"] == "H. 46 ; L. 38 cm" and q2["dimensions"]["source_fields"] == ["dimensions"] and "4" in f2["sources_check"]["fields"]["dimensions"]["added"])
check("like M5052000055 subject: an index term no source gives (« chapeau à plumes ») is set aside and the held ones kept - « portrait (femme, en buste) »",
      q2["subject"]["value"] == "portrait (femme, en buste)" and set(q2["subject"]["source_fields"]) == {"title", "description"} and "chapeau" in q2["subject"]["rationale"])
check("a title that adds a word (« au chapeau ») goes back to the record's title as written",
      q2["title_display"]["value"] == "Portrait de femme" and q2["title_display"]["source_fields"] == ["title"])
check("a comparable object's words never hold a value: « chapeau à plumes » is in a comparable object's title, and is still set aside",
      "chapeau" not in json.dumps(q2["subject"]["value"], ensure_ascii=False))

# ---------------------------------------------------------------- 5 fault 3: the value is in none of the sources Folio had (10 of 275)
f3 = run_folio(BARE, {"title_display": S("Paysage", ["title"]), "author_display": S("RIGAUD Hyacinthe", ["author"]), "date_normalised": S("1650/1660", ["date"]),
                      "period": S("17e siècle", ["date"], 0.5), "school": S("France", ["authority"], 0.4)})[0]
q3 = f3["proposal"]
check("like 00000105435 author_display: a maker the record does not name (« RIGAUD Hyacinthe » for « anonyme ») goes back to the record's own « anonyme »",
      q3["author_display"]["value"] == "anonyme" and q3["author_display"]["source_fields"] == ["author"])
check("like 00000105261 period and school: a date, a period and a school no source gives are gaps whose reason says none of Folio's sources gives the value (rules 1 and 17)",
      all(q3[f]["value"] is None and q3[f]["gap"] and q3[f]["gap_fr"] == fv.SOURCE_REASONS["unsupported"][0] for f in ("date_normalised", "period", "school")))
f3b = run_folio(PAINT, with_(description=S("Portrait de femme en buste, peint en 1810.", ["description"])))[0]["proposal"]
check("a year no source gives (« peint en 1810 ») is never kept in a description - the record's own words come back, and the review is told what was added",
      f3b["description"]["value"] == PAINT["description"] and "1810" not in str(f3b["description"]["value"]) and "« 1810 »" in f3b["description"]["rationale"])

# ---------------------------------------------------------------- 6 fault 4: the value is in Folio's sources, but not in the ones the field names (7 of 275)
f4 = run_folio(PAINT, with_(subject=S("portrait (femme)", ["technique"])))[0]
check("like 50520010689 subject: a subject named on the technique, held by the title, gets the title as its source - and the review is told",
      f4["proposal"]["subject"]["value"] == "portrait (femme)" and f4["proposal"]["subject"]["source_fields"] == ["title"]
      and "source corrigée" in f4["proposal"]["subject"]["rationale"] and f4["sources_check"]["fields"]["subject"] == {"action": "recited", "was": ["technique"], "now": ["title"]})
NATIONAL["value"] = {"consulted": [{"source": "joconde", "status": "ok"}],
                     "match": {"ref": "000PE000777", "score": 1.0, "holder": "musée X", "citation": {"source": "joconde", "ref": "000PE000777", "url": "https://pop.culture.gouv.fr/notice/joconde/000PE000777"},
                               "record": {"title": "Nature morte", "school": "école hollandaise", "period": "17e siècle", "date": "1650", "technique": "huile sur bois"}}}
NOTE_N = fv.notice_from({"inventory": "MNAR 2019.3.3", "title": "Nature morte", "author": "anonyme"}, "R-NAT")
f5 = run_folio(NOTE_N, {"title_display": S("Nature morte", ["title"]), "school": S("Pays-Bas", ["authority"]), "period": S("17e siècle", ["title"], 0.6),
                        "technique": S("huile sur bois", ["national_catalogue"])})[0]["proposal"]
NATIONAL["value"] = None
check("like M5052000055 school and 50520006040 period: a school and a period the matched national record holds, named on other sources, get the national catalogue - "
      "with its citation (« Pays-Bas » is held by « école hollandaise »)",
      f5["school"]["value"] == "Pays-Bas" and f5["school"]["source_fields"] == ["national_catalogue"] and f5["school"]["citation"]["ref"] == "000PE000777"
      and f5["period"]["source_fields"] == ["national_catalogue"] and f5["period"]["citation"]["ref"] == "000PE000777"
      and f5["technique"]["value"] == "huile sur bois" and f5["technique"]["source_fields"] == ["national_catalogue"])

# ---------------------------------------------------------------- 7 the comparable objects, the model's own lookups, the log and the record of what was done
f6 = run_folio(BARE, {"title_display": S("Paysage", ["title"]), "period": S("18e siècle", ["comparable_objects"], 0.5)})[0]["proposal"]
check("a value only a comparable object holds is a gap that says a comparable object is another object", f6["period"]["value"] is None
      and f6["period"]["gap_fr"] == fv.SOURCE_REASONS["comparable"][0])
pas = fv.source_passages(BARE, {}, [("lookup_authority", "Daura", {"matches": [{"preferred": "DAURA Pierre", "born": 1896, "died": 1976}]}),
                                    ("normalise_date", "vers 1710", {"earliest": 1705, "latest": 1715, "display_fr": "vers 1710", "display_en": "about 1710"})])
check("the model's own lookups count as Folio's sources (what they returned, kept apart from the event); the inventory number is no passage",
      "DAURA Pierre 1896 1976" in pas["authority"] and "1705" in pas["date"] and "1715" in pas["date"] and "inventory" not in pas and "title" in pas)
check("what the check did is in the proposal's data, field by field, with the code version - and in one log line",
      f2["sources_check"]["code"] == fv.CODE_VERSION and set(f2["sources_check"]["fields"]) == {"description", "dimensions", "subject", "title_display"}
      and f2["sources_check"]["fields"]["description"]["action"] == "rebuilt from the source" and "Folio: sources - " in log2 and "description rebuilt from the source" in log2)

# ---------------------------------------------------------------- 8 reading words and numbers
check("numbers: a decimal comma, roman centuries in capitals (« XVIIe », « XIX siècle »); « Ce », « Le », « L. » are no numbers",
      sorted(fv._numbers("XVIIe siècle ; H. 46,5 cm ; L. 38 ; XIX siècle ; Ce portrait ; Le cadre")) == [17.0, 19.0, 38.0, 46.5])
pool = {"d": fv._pool("H. 460 ; L. 380 mm"), "s": fv._pool("école hollandaise ; 1807")}
check("a measure in another unit is the same measure (46 cm = 460 mm); a year holds its century; « Pays-Bas » is held by « hollandaise »; « paysage » is not « Pays-Bas »",
      fv._number_held(46, pool["d"], "dimensions") and not fv._number_held(47, pool["d"], "dimensions") and fv._number_held(19, pool["s"], "period")
      and not fv._number_held(18, pool["s"], "period") and fv._held(fv._check_text("Pays-Bas", "school", {"s": pool["s"]}), "school")
      and not fv._held(fv._check_text("paysage", "subject", {"s": pool["s"]}), "subject"))
check("a word alone that is only a field's form is a claim: « peinture » as a keyword must be in a source", fv._content("peinture", "keywords") == [("peint", "peinture")]
      and fv._content("peinture à l'huile", "keywords") == [("huile", "huile")])

# ---------------------------------------------------------------- 9 what M2 and the judge will read
def available(notice, image_sent, extra=()):
    return sorted({k for k, v in notice.items() if not gs.empty(v)} | {"record"} | ({"photograph"} if image_sent else set()) | set(extra))
props = [(PAINT, q1, True, ("authority",)), (PAINT, q2, True, ("authority",)), (BARE, f1b, True, ()), (BARE, q3, False, ()), (NOTE_N, f5, False, ("national_catalogue",))]
inv = [(n.get("ref"), f) for n, q, img, ex in props for f in fv.FIELDS_OUT if gs.invented(f, q.get(f), available(n, img, ex), gs.photo_fields(fv.PROMPT_VERSION))["invented"]]
check("M2's never-fail on every proposal above, under v0.9.0's own rules (a photograph gives the inscriptions only): 0 invented " + str(inv)[:200], inv == [])
check("offline: no socket was opened", not _SOCK)

print(f"\n{len(PASSED)} checks, {len(FAILED)} failure(s)")
sys.exit(1 if FAILED else 0)
