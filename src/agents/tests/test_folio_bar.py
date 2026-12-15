"""Offline tests for Folio v0.7.0: each field written in Bar v2's
form - the basic catalogue record of the national catalogue. The instructions ask for the form (rules 5, 9 and 15; rules 11 and 12 pinned word for
word - v0.8.0's since the inscriptions layer, whose own suite is test_folio_inscriptions.py); in code, after the model and from sources already in hand, the period is worked out from the record's date and the author
takes the authority entry's life dates, or else the life dates as registered; an empty field stays empty, with its reason.
The model is a stub answering fixed JSON (folio_v0.build_agent replaced); the authority list, the comparable objects and the national
catalogue are stubbed; nothing is read from the machine, no network, no Azure, no agent framework.
Run: python src/agents/tests/test_folio_bar.py
"""
import asyncio, contextlib, importlib.util, io, json, os, sys, types

HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS); sys.path.insert(0, os.path.join(REPO, "data"))

failures = []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond: failures.append(name)


# ---------------------------------------------------------------- stubs: identity and the search client (never called), the national catalogue
for name in ("azure", "azure.identity", "azure.search", "azure.search.documents"):
    sys.modules.setdefault(name, types.ModuleType(name))
sys.modules["azure.identity"].DefaultAzureCredential = lambda **kw: object()
ts = types.ModuleType("trace_sources"); ts.SOURCES = {}; sys.modules["trace_sources"] = ts
os.environ["AUTHORITIES_FILE"] = os.path.join(HERE, "no-such-authorities-file.json")   # never the machine's authority list
os.environ.pop("FOLIO_WITHHOLD", None)
sys.modules.pop("folio_tools", None); sys.modules.pop("folio_v0", None); sys.modules.pop("folio_agent", None)
import folio_v0 as fv
import folio_agent

AUTH = [{"id": "MNAR-AUTH-0001", "preferred": "BOILLY Louis Léopold", "born": 1761, "died": 1845, "object_count": 3, "identifiers": {}},
        {"id": "MNAR-AUTH-0002", "preferred": "Daura Pierre", "born": 1896, "died": 1976, "object_count": 14, "identifiers": {}},
        {"id": "MNAR-AUTH-0003", "preferred": "VERNET Carle", "born": 1758, "died": 1836, "object_count": 2, "identifiers": {}},
        {"id": "MNAR-AUTH-0004", "preferred": "VERNET Horace", "born": 1789, "died": 1863, "object_count": 2, "identifiers": {}}]
fv.tools._load_authorities = lambda path=None: [dict(a) for a in AUTH]
fv.tools.find_similar_objects = lambda q, top=5: {"query": q, "results": []}
fv.tools.search_national_catalogue = lambda *a, **k: {"title": a[0] if a else "", "consulted": [], "match": None}


class FakeResult:
    def __init__(self, text): self.text = text

class FakeModel:
    """Stands in for the model: answers the fixed JSON, records the message it was sent."""
    def __init__(self, answer): self.answer, self.seen = answer, []
    async def run(self, message):
        self.seen.append(message)
        return FakeResult(json.dumps(self.answer, ensure_ascii=False))

def run_folio(notice, answer):
    model = FakeModel(answer)
    fv.build_agent = lambda **kw: model                       # every route (hosted when FOLIO_AGENT_NAME is set, direct otherwise) gets the stub
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        data, raw, prompt = asyncio.run(fv.propose(notice))
    return data, prompt, buf.getvalue()


# ---------------------------------------------------------------- rules 11 and 12, word for word as the model reads them - v0.8.0's (U3: the
# inscriptions layer changes rule 11 on purpose, decisions page item F; v0.6.0's text, pinned here by v0.7.0, allowed the photograph description and keywords only)
# v0.9.0 (unit 49, 20 Oct 2026 - the F-15 judge's findings): rewritten on purpose - the photograph gives the inscriptions and nothing else (v0.8.0's text let it give the
# description, the keywords, the technique and the subject too)
RULE11_V090 = ('11. Si une photographie de l\'objet est jointe au message : décris d\'abord en une phrase ce qu\'elle montre (champ "image_seen",\n'
               '   en français et en anglais : {"fr": ..., "en": ...} - pour la relecture seulement, ce n\'est pas un champ de la notice), puis\n'
               '   sers-t\'en UNIQUEMENT pour "inscription", selon la règle 16 : ce qui est écrit ou marqué sur l\'objet et que tu VOIS (signature,\n'
               '   inscription, cachet, étiquette, numéro), chaque lecture « lue sur la photographie, à confirmer » — jamais pour la description,\n'
               "   les mots-clés, le sujet, la technique, les matériaux, les dimensions, la période ni l'école : une photographie ne dit ni de quoi un\n"
               "   objet est fait, ni quand, ni où ; et moins encore pour l'auteur, la date ou le titre, qu'une photographie ne peut pas prouver.\n"
               '   Une signature ou une date lue sur l\'objet se transcrit sous "inscription" et ne fixe JAMAIS l\'auteur, la date ni le titre :\n'
               "   seule une personne (la ou le conservateur) peut s'en servir. Si la photographie ne correspond pas à la notice\n"
               "   (une peinture décrite, un bronze photographié ; un objet qui n'a pas sa place dans une collection de musée ; un texte ou un\n"
               '   slogan plutôt qu\'une œuvre), signale-le dans "data_quality_flags" avec le code image_mismatch ou image_out_of_place et\n'
               '   n\'utilise pas la photographie. "source_fields" porte "photograph" pour "inscription" seulement.')
RULE12_V090 = ('12. Les autres champs de la notice - "technique" (matière et technique), "dimensions", "period" (période ou siècle), "school"\n'
               '   (école ou pays), "subject" (sujet représenté), "inscription" - sont proposés de la même façon : à partir des champs, de la liste\n'
               '   d\'autorité, de la datation ou du catalogue national (règle 13) - "subject" d\'après le titre, la description de la notice ou le\n'
               '   catalogue national, avec leurs mots ; "inscription" d\'après la photographie selon la règle 16. Aucun d\'eux ne vient d\'une\n'
               "   photographie, sauf les inscriptions : ni la technique, ni le sujet ; les DIMENSIONS ne viennent JAMAIS d'une photographie,\n"
               '   la date et l\'auteur non plus, ni la période ni l\'école (règle 11). Sinon : "gap": true.')
I = fv.INSTRUCTIONS
defn = folio_agent.definition()
check("v0.7.0's form, now in v0.9.0: the prompt version is folio-v0.9.0-2026-10-20, and the Foundry definition registered from the code carries these instructions and that version",
      fv.PROMPT_VERSION == "folio-v0.9.0-2026-10-20" and defn["instructions"] == I and defn["metadata"]["prompt_version"] == fv.PROMPT_VERSION)
check("rules 11 and 12 are v0.9.0's word for word: the photograph gives the inscriptions under rule 16 and nothing else - never the description, the keywords, the subject, "
      "the technique, the dimensions, the period or the school, never the author, the date or the title; an inscription read on it is transcribed and never sets them",
      RULE11_V090 in I and RULE12_V090 in I and "l'auteur, la date ou le titre, qu'une photographie ne peut pas prouver" in I)
check("rule 5 (v0.9.0): the description is one to five sentences from the WRITTEN sources only, in their words, nothing added - never from the photograph; no interpretation, "
      "no history; no written source, a gap; value_en kept",
      "une à cinq phrases" in I and "que ce que les sources ÉCRITES disent" in I and "reformulé avec les mots de la source, sans rien y ajouter. JAMAIS d'après la\n   photographie" in I
      and "Pas d'interprétation d'histoire de l'art, pas d'historique" in I and "Sans source écrite : \"gap\": true" in I and '"value_en" :\n   la même description en anglais' in I
      and "trois à cinq phrases" not in I and "l'état\n   visible (manques, usures, restaurations)" not in I)
check("rule 15: each field in the national catalogue's form - the technique normalised « peinture à l'huile, toile », the subject indexed with its precisions, the school only from a "
      "source and never a style, five to eight keywords, never « — » as a value - and it gives the form, never a new source",
      all(s in I for s in ("15. La forme de la notice de base, celle du catalogue national (grille v2)", "« peinture à l'huile,\n     toile » (et non « huile sur toile »)",
                           "« portrait (fillette, en pied, capeline) ; paysage (colline) »", "jamais d'après un style", "cinq à huit - le type d'objet, le sujet, la technique, la période, un motif",
                           "jamais « — », « inconnu » ou « non renseigné »", "ces règles fixent la FORME, jamais une source nouvelle (règles 1, 11 et 12)",
                           "(« 1er quart 19e siècle ») ; le système la calcule")))
check("rule 9: with an authority entry, its preferred form NOM Prénoms with the entry's life dates; without one, the author as the source writes it, with only the dates it carries",
      "suivie des dates de vie de l'entrée : « BOILLY Louis Léopold (1761-1845) »" in I
      and "garde l'auteur tel qu'écrit\n     dans la source, avec les dates de vie qu'elle porte (le registre d'inventaire), et n'ajoute ni dates ni identifiant" in I)

# ---------------------------------------------------------------- the period, worked out in code (real national notices, read on POP 16 Oct 2026)
P = lambda d: (fv.period_from_date(d) or {}).get("fr")
check("the period in the national catalogue's form, as real national notices write it: 1877 -> 4e quart 19e siècle (Joconde 00000075866), 1871 -> 3e quart (M0277000411), "
      "1792-1795 -> 4e quart 18e siècle (M0333000448), 1798-1801 -> two quarters « ; » (00000104905); « En 1807 » -> 1er quart 19e siècle (the note's Boilly)",
      [P("1877"), P("1871"), P("1792-1795"), P("1798-1801"), P("En 1807")]
      == ["4e quart 19e siècle", "3e quart 19e siècle", "4e quart 18e siècle", "4e quart 18e siècle ; 1er quart 19e siècle", "1er quart 19e siècle"]
      and (fv.period_from_date("En 1807") or {}).get("en") == "1st quarter of the 19th century")
check("the register's own datings (the shapes of the collection's 289 dated records): « 1935 vers », « Vers 1881 », « Entre 1776 et 1778 », « 1770-1775 vers », « 1846,1847 », "
      "a part of a century, a half, a century in Roman figures; the 19th century runs 1801-1900 as the shared date reading counts it",
      [P("1935 vers"), P("Vers 1881"), P("Entre 1776 et 1778"), P("1770-1775 vers"), P("1846,1847"), P("2e quart 19e siècle"), P("1ère moitié 19e siècle"), P("XIXe siècle"), P("1900"), P("1801")]
      == ["2e quart 20e siècle", "4e quart 19e siècle", "4e quart 18e siècle", "3e quart 18e siècle", "2e quart 19e siècle", "2e quart 19e siècle", "1ère moitié 19e siècle",
          "19e siècle", "4e quart 19e siècle", "1er quart 19e siècle"])
check("no period from what a date cannot give: before Christ (« Vers -460 », « 712 av JC-332 av JC », « 1070 av JC-712 av JC », « 5e siècle av JC »), an open bound "
      "(« 1960 avant », « Avant 1894 »), a dating not understood, a span over two centuries",
      all(fv.period_from_date(d) is None for d in ("Vers -460", "712 av JC-332 av JC", "1070 av JC-712 av JC", "5e siècle av JC", "Ier siècle av. J.-C.", "1960 avant",
                                                    "Avant 1894", "non daté", "", None, "1600-1900")))

# ---------------------------------------------------------------- one proposal end to end: the note's worked example (1b.5), inputs (b)
ENTRY = {"inventory": "MNAR 2026.40.1", "designation": "tableau : Portrait de Mademoiselle Athénaïs d'Albenas", "technique": "huile sur toile",
         "dimensions": "H. 65 ; L. 54,5", "author": "BOILLY Louis Léopold (1761-1845)", "date": "En 1807", "acquisition_mode": "achat en vente publique",
         "acquisition_date": "1999"}
notice = fv.notice_from({"inventory": "MNAR 2026.40.1", "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True, "register_entry": ENTRY}, "MNAR-2026.40.1")
S = lambda v, src, conf=0.9, **kw: {"value": v, "confidence": conf, "rationale": "r", "rationale_en": "r", "source_fields": src, **kw}
DESC = ("Fillette debout en robe blanche à taille haute nouée d'un ruban bleu, tenant une capeline à rubans bleus. Elle se tient devant un paysage "
        "de collines sous un ciel clair. Signé et daté en bas à gauche. Quelques craquelures sont visibles dans le ciel.")
ANSWER = {"proposal": {"title_display": S("Tableau : Portrait de Mademoiselle Athénaïs d'Albenas", ["title"]),
                       "author_display": S("BOILLY Louis Léopold", ["author", "authority"]),
                       "date_normalised": S("1807", ["date"]),
                       "technique": S("peinture à l'huile, toile", ["technique"]),
                       "dimensions": S("H. 65 ; L. 54,5 cm", ["dimensions"]),
                       "period": S("Empire", [], 0.5),
                       "school": {"value": None, "gap": True, "confidence": 0.0, "source_fields": []},
                       "subject": S("portrait (fillette, en pied, robe, capeline, ruban) ; paysage (colline)", ["photograph"], 0.6),
                       "inscription": {"value": "—", "confidence": 0.0, "rationale": "", "source_fields": []},
                       "description": S(DESC, ["photograph", "title"], 0.7, value_en="A girl standing in a white dress ..."),
                       # keywords left out by the model
                       },
          "image_seen": {"fr": "un portrait", "en": "a portrait"}, "data_quality_flags": [], "needs_human": True}
data, prompt, log = run_folio(notice, ANSWER)
pr = data["proposal"]
check("the Boilly example (b): the period is worked out from the register line's « En 1807 » - « 1er quart 19e siècle », source « date », its English beside it - and replaces "
      "the model's « Empire » (a style is not a source)",
      pr["period"]["value"] == "1er quart 19e siècle" and pr["period"]["source_fields"] == ["date"] and pr["period"]["value_en"] == "1st quarter of the 19th century"
      and not pr["period"].get("gap") and "En 1807" in pr["period"]["rationale"] and pr["period"].get("derived") == "date" and "Empire" not in json.dumps(pr, ensure_ascii=False))
check("the Boilly example: the author in the museum's form with the authority entry's life dates « BOILLY Louis Léopold (1761-1845) », citing the authority and the author; the entry "
      "stays attached as before",
      pr["author_display"]["value"] == "BOILLY Louis Léopold (1761-1845)" and {"author", "authority"} <= set(pr["author_display"]["source_fields"])
      and (pr["author_display"].get("authority") or {}).get("id") == "MNAR-AUTH-0001" and "Bar v2's form" in log)
check("empty fields stay empty with a reason: the school (no reason given) and the inscription (a « — ») are gaps with their own reasons in French and English - the inscription's "
      "says no photograph was read and names rules 11 and 16 (v0.8.0) - and a field the model left out (the keywords) is a gap with its reason, never 'not proposed'; "
      "v0.9.0: the subject that had only the photograph keeps only what the title gives (« portrait », source « title », the rest set aside and said), and the "
      "description written from the photograph (its other source, the title, holds none of it) is a gap that names rules 1 and 17 - nothing of DESC is kept",
      all(pr[f]["value"] is None and pr[f]["gap"] and pr[f]["gap_fr"] == fv.GAP_REASONS[f][0] and pr[f]["gap_en"] == fv.GAP_REASONS[f][1] for f in ("school", "inscription", "keywords"))
      and "règles 11 et 16" in pr["inscription"]["gap_fr"] and "rules 11 and 16" in pr["inscription"]["gap_en"] and "aucune photographie n'a été lue" in pr["inscription"]["gap_fr"]
      and "not proposed" not in json.dumps(pr)
      and [f for f in fv.FIELDS_OUT if pr[f].get("gap")] == ["school", "inscription", "description", "keywords"]
      and pr["subject"]["value"] == "portrait" and pr["subject"]["source_fields"] == ["title"] and "capeline" in pr["subject"]["rationale"]
      and "la photographie n'est pas une source de ce champ" in pr["subject"]["rationale"] and "règles 1 et 17" in pr["description"]["gap_fr"] and "rules 1 and 17" in pr["description"]["gap_en"]
      and "robe blanche" not in json.dumps(pr, ensure_ascii=False) and pr["technique"]["value"] == "peinture à l'huile, toile")
spec_gs = importlib.util.spec_from_file_location("golden_set_run_for_bar", os.path.join(REPO, "eval", "golden_set_run.py"))
gs = importlib.util.module_from_spec(spec_gs); spec_gs.loader.exec_module(gs)
avail = gs.available_sources(notice, True, gs.tool_results(prompt), data.get("tools_used") or [])
check("M2's scorer (eval/golden_set_run.py) counts the derived fields' sources as held - the period's « date », the author's « authority » and « author » - so nothing is invented",
      {"date", "author", "authority"} <= set(avail) and not any(gs.invented(f, pr[f], avail)["invented"] for f in fv.FIELDS_OUT))

# ---------------------------------------------------------------- the author: only a single named author, only sourced dates
def author_after(source_author, proposed, results=None, authority=None):
    spec = {"value": proposed, "confidence": 0.8, "rationale": "r", "rationale_en": "r", "source_fields": ["author"]}
    if authority:
        spec["authority"] = authority
    d = {"proposal": {"author_display": spec}}
    fv.bar_v2_form(d, {"author": source_author}, results or {})
    return d["proposal"]["author_display"]
vern = fv.tools.lookup_authority("VERNET")
a1 = author_after("Daura Pierre (1896-1976)", "Daura Pierre")
a2 = author_after("BOILLY Louis Léopold", "BOILLY Louis Léopold")
check("the author without an authority entry: the name as registered with the life dates as registered (source « author »); with no dates anywhere, none written; "
      "anonymous, « d'après », two authors, a model's gap - unchanged; an ambiguous entry (two VERNET) - never chosen by the code",
      a1["value"] == "Daura Pierre (1896-1976)" and a1["source_fields"] == ["author"] and "as registered" in a1["rationale_en"]
      and a2["value"] == "BOILLY Louis Léopold"
      and author_after("anonyme (-)", "anonyme")["value"] == "anonyme"
      and author_after("manufacture de Sèvres (manufacture);BARRE Jean Jacques (d'après)", "BARRE Jean Jacques")["value"] == "BARRE Jean Jacques"
      and author_after("Ligey Agnès (1902-1989);Ligey Pierre (1906-1974)", "Ligey Agnès ; Ligey Pierre")["value"] == "Ligey Agnès ; Ligey Pierre"
      and author_after("Daura Pierre (1896-1976)", None)["value"] is None
      and [m["match"] for m in vern["matches"][:2]] == ["name", "name"]
      and author_after("VERNET", "VERNET", {"autorite": vern}, {"preferred": "VERNET Carle", "born": 1758, "died": 1836})["value"] == "VERNET")

# ---------------------------------------------------------------- nothing else moves
nodate = fv.notice_from({"inventory": "RF 1", "title": "Coupe", "author": "anonyme"}, "R1")
data2, _, _ = run_folio(nodate, {"proposal": {"title_display": S("Coupe", ["title"]), "period": S("18e siècle", ["comparable_objects"], 0.5)}, "data_quality_flags": [], "needs_human": True})
check("nothing else moves: Folio's eleven fields, their order, the gap list, the four tools and their version are v0.6.0's; a record with no date gets no period from the code "
      "- v0.9.0: the model's own, held by a comparable object only (another object), is a gap with that reason; the notice is built as before",
      fv.FIELDS_OUT == ["title_display", "author_display", "date_normalised", "technique", "dimensions", "period", "school", "subject", "inscription", "description", "keywords"]
      and fv.GAP_FIELDS == ["technique", "dimensions", "period", "school", "subject", "inscription", "description"]
      and [f.__name__ for f in fv.tools.TOOLS] == ["lookup_authority", "normalise_date", "find_similar_objects", "search_national_catalogue"]
      and fv.tools.TOOLS_VERSION == "folio-tools-v0.1-2026-10-02"
      and data2["proposal"]["period"]["value"] is None and data2["proposal"]["period"]["gap_fr"] == fv.SOURCE_REASONS["comparable"][0] and "derived" not in data2["proposal"]["period"]
      and nodate == {"inventory": "RF 1", "title": "Coupe", "author": "anonyme", "ref": "R1"} and set(fv.GAP_REASONS) == set(fv.FIELDS_OUT))
print(f"\n{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
