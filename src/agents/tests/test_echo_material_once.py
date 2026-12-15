"""test_echo_material_once.py - unit 72 item 1b (26 Oct 2026): every answer on a material quotes the record's technique field once, the
materials only (echo v0.1.33). (item 16) did it for a title several entries share; run 12 showed a single title
still quoting twice: [en] « Jeune couple dansant le swing (Titre en anglais : 'Teen swing, blank faces') » answered « It is oil paint on
paper (« peinture · papier, peinture à l'huile · scène (couple) ») (« papier, peinture à l'huile »). » - the whole field (the domain, the
technique and a subject) added beside the model's own quotation of the materials. v0.1.33 applies 69's rule (technique_field,
one_technique_quote) to every material answer. Offline: the record, the search, the model and the translator are stand-ins.
Run: python src/agents/tests/test_echo_material_once.py"""
import json, os, re, socket, sys

HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE)
sys.path.insert(0, AGENTS)
os.environ.pop("CONTENT_SAFETY_ENDPOINT", None); os.environ.pop("COSMOS_ENDPOINT", None)
for _k in [k for k in os.environ if k.startswith("ECHO_")] + ["APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY"]:
    os.environ.pop(_k, None)
_SOCK = []
def _no_socket(*a, **k):
    _SOCK.append(a[:1]); raise OSError("offline test: no network")
socket.create_connection = _no_socket
import echo_v0 as E  # noqa: E402
_LIVE = []
def _no_live(name):
    def _raise(*a, **k):
        _LIVE.append(name); raise RuntimeError(f"offline test: no live service ({name})")
    return _raise
for _n in ("default_ask", "default_search", "default_records", "default_embed", "default_cache_client", "credential", "search_client", "build_client"):
    setattr(E, _n, _no_live(_n))

ok = fail = 0
def check(name, cond):
    global ok, fail
    ok += bool(cond); fail += (not cond); print(("ok   " if cond else "FAIL ") + name)

# ---------------------------------------------------------------- the record, as the public index holds it
def work(oid, title, author, date, domain, tech, subject, inv, room):
    parts = [title, author, date, domain, tech] + ([subject] if subject else []) + [f"N° d'inventaire : {inv}", "Musée National des Arts Réunis",
                                                                                       f"Palais des Arts Réunis · Aile Daura · salle {room}"]
    return {"id": oid, "objectId": oid, "title": title, "author": author, "date": date, "domain": domain, "record_type": "object", "inventory": inv,
            "location": f"Palais des Arts Réunis · Aile Daura · salle {room}", "source_museum": "MNAR", "source_record": f"https://pop.culture.gouv.fr/notice/joconde/{oid}",
            "content": " · ".join(parts)}
SWING = work("05620010139", "Jeune couple dansant le swing (Titre en anglais : 'Teen swing, blank faces')", "Daura Pierre (1896-1976)", "1939-1955",
             "peinture", "papier, peinture à l'huile", "scène (couple)", "1996 2 21", "03")
DIAMANT = work("SYN-0016", "Diamant bleu sur fond rouge ; Composition géométrique rouge et blanche", "Vasarely Victor", "1950", "peinture",
               "huile sur contreplaqué", None, "MNAR 2026.1.16", "05")
CANVAS = work("SYN-0021", "Portrait de femme au chapeau", "Anonyme", "vers 1880", "peinture", "huile sur toile", "portrait", "MNAR 2026.1.21", "07")
WORKS = [SWING, DIAMANT, CANVAS]
Q_SWING = "What is \"Jeune couple dansant le swing (Titre en anglais : 'Teen swing, blank faces')\" made of - which material or technique?"
Q_SWING_FR = "En quelle matière ou technique est réalisé « Jeune couple dansant le swing (Titre en anglais : 'Teen swing, blank faces') » ?"
RUN12 = "It is oil paint on paper (« peinture · papier, peinture à l'huile · scène (couple) ») (« papier, peinture à l'huile »)."

calls = {"ask": [], "tr": []}
def search(text, flt, top=5, fields=None):
    """A work is found when the text shares a word of five letters or more with its title (its own title search, the question's)."""
    if "record_type eq 'info'" in flt:
        return []
    if "objectId eq '" in flt:
        ref = flt.split("objectId eq '")[1].split("'")[0]
        return [dict(h, **{"@search.reranker_score": 2.0}) for h in WORKS if h["objectId"] == ref]
    words = {w for w in E._fold(text).split() if len(w) >= 5}
    return [dict(h, **{"@search.reranker_score": 2.0, "@search.score": 2.0}) for h in WORKS if words & set(E._fold(h["title"]).split())][:top]

DRAFT = {"text": None, "title": None}
def model(instr, msg):
    calls["ask"].append(msg)
    m = re.search(r"^\[(\d+)\] \(collection record\) " + re.escape(DRAFT["title"][:20]), msg, re.M)
    n = int(m.group(1)) if m else 1
    return json.dumps({"answer": DRAFT["text"].format(n=n), "cited": [n], "in_records": True})

FR = {}
def tr(text, src, dst, keep=None, places=None, dates=None, terms=None):
    calls["tr"].append((text, src, dst, keep))
    if dst == "en":
        return {Q_SWING_FR: Q_SWING}.get(text, text)
    return FR.get(text, text)

def ask(q, lang, draft, title):
    DRAFT["text"], DRAFT["title"] = draft, title
    calls["ask"].clear(); calls["tr"].clear()
    return E.ask(q, lang, None, search_fn=search, ask_fn=model, translate_fn=tr, shield_fn=lambda x: None, emit_fn=lambda e: None, today="2026-10-26", cache=False)

# ---------------------------------------------------------------- 1 run 12's answer, and why
check("the record's technique field alone is « papier, peinture à l'huile » - the whole field read after the title, the artist and the date is "
      "« peinture · papier, peinture à l'huile · scène (couple) » (the domain, the technique and a subject)",
      E.technique_field(SWING) == "papier, peinture à l'huile" and E.field_value("technique", SWING) == "peinture · papier, peinture à l'huile · scène (couple)")
check("run 12's text, reproduced by v0.1.32's rule for a single title: the whole field put beside the model's own quotation of the materials "
      "(its last part, « scène (couple) », is not in the answer, so the record's words looked missing)",
      E.with_record_terms("It is oil paint on paper (« papier, peinture à l'huile ») [1].", [(1, E.field_value("technique", SWING))]) == RUN12[:-1] + " [1].")

# ---------------------------------------------------------------- 2 v0.1.33 on run 12's question
r = ask(Q_SWING, "en", "It is oil paint on paper (« papier, peinture à l'huile ») [{n}].", SWING["title"])
check("v0.1.33, run 12's question and the model's same draft: ONE quotation, the materials only - « It is oil paint on paper (« papier, peinture "
      "à l'huile ») [1]. », the record cited",
      r["outcome"] == "answered" and r["answer"] == "It is oil paint on paper (« papier, peinture à l'huile ») [1]." and r["answer"].count("«") == 1
      and "scène" not in r["answer"] and "peinture ·" not in r["answer"] and [s["objectId"] for s in r["sources"]] == [SWING["objectId"]])
r2 = ask(Q_SWING, "en", "It is oil on paper [{n}].", SWING["title"])
check("the model giving no quotation: the guide adds the record's words once, the materials only",
      r2["outcome"] == "answered" and r2["answer"] == "It is oil on paper (« papier, peinture à l'huile ») [1].")
r2b = ask(Q_SWING, "en", "It is oil paint on paper [{n}].", SWING["title"])
check("a draft the guide's check does not pass falls back to the record's own description, as before - 69's rule never covered that "
      "sentence, and 1b leaves it as it was",
      r2b["outcome"] == "answered" and r2b["answer"] == "The record describes the work as: peinture · papier, peinture à l'huile · scène (couple) [1].")
r3 = ask(Q_SWING, "en", "It is oil paint on paper (« peinture · papier, peinture à l'huile · scène (couple) ») [{n}].", SWING["title"])
check("the model quoting the whole field itself: its quotation becomes the materials only",
      r3["outcome"] == "answered" and r3["answer"] == "It is oil paint on paper (« papier, peinture à l'huile ») [1].")
FR["It is oil paint on paper (« papier, peinture à l'huile ») [1]."] = "C'est une peinture à l'huile sur papier (« papier, peinture à l'huile ») [1]."
FR["It is oil paint on paper (« peinture · papier, peinture à l'huile · scène (couple) ») (« papier, peinture à l'huile ») [1]."] = (
    "C'est une peinture à l'huile sur papier (« peinture · papier, peinture à l'huile · scène (couple) ») (« papier, peinture à l'huile ») [1].")
r_fr = ask(Q_SWING_FR, "fr", "It is oil paint on paper (« papier, peinture à l'huile ») [{n}].", SWING["title"])
check("in French, the same question: one quotation of the materials after the translation, the title in « » untouched",
      r_fr["outcome"] == "answered" and r_fr["lang"] == "fr" and r_fr["answer"].count("(« papier, peinture à l'huile »)") == 1
      and "scène (couple)" not in r_fr["answer"])

# ---------------------------------------------------------------- 3 the answers that already quote once stay as they are
ONCE = [("It is a watercolour on paper (« papier, aquarelle ») [1].", "papier, aquarelle"),                         # run 12's two English answers on the shared « Fruits ; Nature morte »
        ("Four entries in the collection carry this title; each is a watercolour on paper (« papier, aquarelle ») [1][2][3][4].", "papier, aquarelle"),
        ("It is painted in oil on plywood (« huile sur contreplaqué ») [1].", E.technique_field(DIAMANT)),           # single titles whose model quoted the materials
        ("It is an oil on canvas (« huile sur toile ») [1].", E.technique_field(CANVAS)),
        ("C'est une huile sur toile [1].", E.technique_field(CANVAS))]                                                # a French answer in the record's own words
check("five answers that already quote the technique field once (or use its words in French) are unchanged by the rule: the record's words "
      "already there are not added again, and the one quotation is kept as it is",
      all(E.one_technique_quote(E.with_record_terms(t, [(1, term)]), [term]) == t for t, term in ONCE)
      and E.technique_field(DIAMANT) == "huile sur contreplaqué" and E.technique_field(CANVAS) == "huile sur toile")
r_d = ask('What is "Diamant bleu sur fond rouge ; Composition géométrique rouge et blanche" made of - which material or technique?', "en",
          "It is painted in oil on plywood (« huile sur contreplaqué ») [{n}].", DIAMANT["title"])
check("... and through the guide: a single title's answer that quotes its materials once comes out word for word",
      r_d["outcome"] == "answered" and r_d["answer"] == "It is painted in oil on plywood (« huile sur contreplaqué ») [1].")
r_c = ask('What is "Portrait de femme au chapeau" made of - which material or technique?', "en", "It is oil on canvas [{n}].", CANVAS["title"])
check("a single title's answer the guide completes now gives the materials only, without the domain or the subject: "
      "« oil on canvas (« huile sur toile ») » (v0.1.32: « peinture · huile sur toile · portrait »)",
      r_c["outcome"] == "answered" and r_c["answer"] == "It is oil on canvas (« huile sur toile ») [1]."
      and E.with_record_terms("It is oil on canvas [1].", [(1, E.field_value("technique", CANVAS))]) == "It is oil on canvas (« peinture · huile sur toile · portrait ») [1].")

# ---------------------------------------------------------------- 4 what the rule never touches
check("a work's title in quotation marks is never touched, and a question that is not about the material gets nothing added",
      E.one_technique_quote("« Femme au papier peint » is oil on canvas (« huile sur toile ») [1].", ["huile sur toile"])
      == "« Femme au papier peint » is oil on canvas (« huile sur toile ») [1]." and E.record_terms("Who made it?", [CANVAS], [1], shared=True) == [])
r_who = ask('Who made "Portrait de femme au chapeau"?', "en", "The record gives an unknown artist (« Anonyme ») [{n}].", CANVAS["title"])
check("an answer on another field is as before (no technique words added)", r_who["outcome"] == "answered" and "huile" not in r_who["answer"])
check("offline: no socket opened, no live service reached", not _SOCK and not _LIVE)
print(f"\n{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)
