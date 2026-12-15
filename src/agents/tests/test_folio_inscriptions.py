"""Offline tests for Folio v0.8.0 (16 Oct 2026; decisions page item F - Alex, 10:46: "inscriptions yes, with the guards as recommended"; log 03:58;
design note m1-bar-v2-2026-10-16.md 1b.6, P1): Folio transcribes the inscriptions and marks it can SEE on the photograph, with the guards that keep
"say only what you can point to" - only what is visible, each with its place; unreadable characters [...], never guessed; a signature or an inscribed
date never sets the author, the date or the title (only the curator may use a signature); the uncertain readings shown to the review.
The model is a stub answering fixed JSON (folio_v0.build_agent replaced); the authority list, the comparable objects, the national catalogue and the
images container are stubbed; nothing is read from the machine, no network, no Azure, no agent framework.
Run: python src/agents/tests/test_folio_inscriptions.py
"""
import asyncio, contextlib, importlib.util, io, json, os, sys, types

HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS); sys.path.insert(0, os.path.join(REPO, "data"))

failures = []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond: failures.append(name)


# ---------------------------------------------------------------- stubs: identity, the search client and the images container (never reached)
for name in ("azure", "azure.identity", "azure.search", "azure.search.documents", "azure.storage", "azure.storage.blob"):
    sys.modules.setdefault(name, types.ModuleType(name))
sys.modules["azure.identity"].DefaultAzureCredential = lambda **kw: object()
sys.modules["agent_framework"] = None   # 16 Oct: as on a machine without the framework, so the picture message is always the list form (on the dev box the installed framework built its own Message and one check failed; probe_framework.py checks that form)
BLOBS = {}
class _Blob:
    def __init__(self, name): self.name = name
    def download_blob(self, **kw):
        if self.name not in BLOBS:
            raise LookupError(self.name)
        data = BLOBS[self.name]
        return types.SimpleNamespace(readall=lambda: data)
class _Container:
    def __init__(self, account, container, credential=None): pass
    def get_blob_client(self, name): return _Blob(name)
sys.modules["azure.storage.blob"].ContainerClient = _Container
ts = types.ModuleType("trace_sources"); ts.SOURCES = {}; sys.modules["trace_sources"] = ts
os.environ["AUTHORITIES_FILE"] = os.path.join(HERE, "no-such-authorities-file.json")   # never the machine's authority list
os.environ.pop("FOLIO_WITHHOLD", None)
sys.modules.pop("folio_tools", None); sys.modules.pop("folio_v0", None); sys.modules.pop("folio_agent", None)
import folio_v0 as fv
import folio_agent

AUTH = [{"id": "MNAR-AUTH-0001", "preferred": "BOILLY Louis Léopold", "born": 1761, "died": 1845, "object_count": 3, "identifiers": {}, "nationality": "France"},
        {"id": "MNAR-AUTH-0002", "preferred": "Daura Pierre", "born": 1896, "died": 1976, "object_count": 14, "identifiers": {}}]
fv.tools._load_authorities = lambda path=None: [dict(a) for a in AUTH]
fv.tools.find_similar_objects = lambda q, top=5: {"query": q, "results": []}
fv.tools.search_national_catalogue = lambda *a, **k: {"title": a[0] if a else "", "consulted": [], "match": None}
PICTURE = b"\xff\xd8\xff\xe0" + b"photograph" * 300


class FakeResult:
    def __init__(self, text): self.text = text

class FakeModel:
    """Stands in for the model: may call Folio's own tools first (as the model may), then answers the fixed JSON; records the message it was sent."""
    def __init__(self, answer, lookups=()): self.answer, self.lookups, self.seen, self.tools = answer, list(lookups), [], {}
    async def run(self, message):
        self.seen.append(message)
        for tool, query in self.lookups:
            self.tools[tool](query)
        return FakeResult(json.dumps(self.answer, ensure_ascii=False))

def run_folio(notice, answer, image=None, lookups=()):
    model = FakeModel(answer, lookups)
    def build(**kw):
        model.tools = {f.__name__: f for f in kw.get("agent_tools") or []}
        return model
    fv.build_agent = build                                   # every route (hosted when FOLIO_AGENT_NAME is set, direct otherwise) gets the stub
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        data, raw, prompt = asyncio.run(fv.propose(notice, None, image))
    return data, prompt, buf.getvalue(), model

S = lambda v, src, conf=0.9, **kw: {"value": v, "confidence": conf, "rationale": "r", "rationale_en": "r", "source_fields": src, **kw}
GAP = {"value": None, "gap": True, "confidence": 0.0, "source_fields": []}
R = lambda text, place, kind="inscription", certain=True, place_en=None: {"kind": kind, "text": text, "place_fr": place, "place_en": place_en or place, "certain": certain}
def answer(**fields):
    return {"proposal": fields, "image_seen": {"fr": "un tableau", "en": "a painting"}, "data_quality_flags": fields.pop("_flags", []), "needs_human": True}
def ins(**kw):
    return dict(S(kw.pop("value", "x"), kw.pop("src", ["photograph"]), kw.pop("conf", 0.8)), **kw)

I = fv.INSTRUCTIONS
r11, r12, r16 = I[I.index("11. Si une photographie"):I.index("12. Les autres")], I[I.index("12. Les autres"):I.index("13. Catalogue")], I[I.index('16. "inscription"'):I.index("Réponds UNIQUEMENT")]
defn = folio_agent.definition()
check('v0.8.0, now v0.9.0: the prompt version is folio-v0.9.0-2026-10-20 and the Foundry definition registered from the code carries these instructions and that version; rule 11 lets the photograph give the inscription under rule 16 and nothing else - never the description, the keywords, the subject, the technique, the dimensions, the period or the school, and never the author, the date or the title; a signature or a date read is transcribed and only a person, the curator, may use it; rule 12: the inscription from the photograph under rule 16, nothing else from it',
      fv.PROMPT_VERSION == "folio-v0.9.0-2026-10-20" and defn["instructions"] == I and defn["metadata"]["prompt_version"] == fv.PROMPT_VERSION
      and 'UNIQUEMENT pour "inscription", selon la règle 16' in r11 and "jamais pour la description,\n   les mots-clés, le sujet, la technique, les matériaux, les dimensions, la période ni l'école" in r11
      and "l'auteur, la date ou le titre, qu'une photographie ne peut pas prouver" in r11
      and "ne fixe JAMAIS l'auteur, la date ni le titre :\n   seule une personne (la ou le conservateur) peut s'en servir" in r11
      and '"inscription" d\'après la photographie selon la règle 16. Aucun d\'eux ne vient d\'une\n   photographie, sauf les inscriptions' in r12
      and "la date et l'auteur non plus, ni la période ni l'école (règle 11)" in r12 and "les DIMENSIONS ne viennent JAMAIS d'une photographie" in r12)
check("rule 16 carries the guards: only what is seen ('ne dis que ce que tu peux montrer'), as it reads, each with its place (an unplaced one is not proposed); every unreadable "
      "character [...], never guessed nor restored; one reading per inscription with 'certain' false when in doubt - the review sees which; the national catalogue's form; "
      "a signature or a date read never fills the author, the date, the title, the period or the school and is never looked up; none visible is a value; no photograph, a gap",
      all(s in r16 for s in ("que tu VOIS sur la photographie - et rien d'autre : ne\n   dis que ce que tu peux montrer", "lettre pour lettre", "sans la compléter, la\n     corriger",
                             "une inscription que tu ne peux pas situer n'est pas proposée", "s'écrit [...] : jamais deviné ni restitué, même d'après la notice",
                             '"certain": false dès qu\'un caractère est douteux', "la relecture voit lesquelles", '"source_fields": ["photograph"]',
                             "« signé et daté en bas à gauche : L.Boilly 1807 ; étiquette au revers : 236 »",
                             'ne remplit JAMAIS "author_display", "date_normalised", "title_display", "period" ni "school"', "tu ne la cherches pas dans la liste d'autorité",
                             '"data_quality_flags" (code\n     other), sans rien corriger', "« aucune inscription visible »", 'Sans photographie, ou si tu ne t\'en sers pas : "gap": true'))
      and '"readings": [{"kind": "...", "text": "...", "place_fr": "...", "place_en": "...", "certain": true}]' in I)

# ---------------------------------------------------------------- the design note's Boilly (1b.5), inputs (b), with the photograph read
ENTRY = {"inventory": "MNAR 2026.40.1", "designation": "tableau : Portrait de Mademoiselle Athénaïs d'Albenas", "technique": "huile sur toile",
         "dimensions": "H. 65 ; L. 54,5", "author": "BOILLY Louis Léopold (1761-1845)", "date": "En 1807", "acquisition_mode": "achat en vente publique", "acquisition_date": "1999"}
notice_b = fv.notice_from({"inventory": "MNAR 2026.40.1", "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True, "register_entry": ENTRY}, "MNAR-2026.40.1")
BASE = dict(title_display=S("Tableau : Portrait de Mademoiselle Athénaïs d'Albenas", ["title"]), author_display=S("BOILLY Louis Léopold", ["author", "authority"]),
            date_normalised=S("1807", ["date"]), technique=S("peinture à l'huile, toile", ["technique"]), dimensions=S("H. 65 ; L. 54,5 cm", ["dimensions"]),
            period=S("1er quart 19e siècle", ["date"]), school=GAP, subject=S("portrait (fillette, en pied) ; paysage (colline)", ["photograph"], 0.6),
            description=S("Fillette debout en robe blanche devant un paysage de collines. Signé et daté en bas à gauche.", ["photograph"], 0.7, value_en="A girl."),
            keywords=S(["portrait", "fillette", "paysage", "peinture à l'huile", "19e siècle"], ["photograph", "technique"], 0.7))
boilly = answer(**BASE, inscription=ins(value="signé et daté en bas à gauche : L.Boilly 1807", conf=0.85,
                                        readings=[R("L.Boilly 1807", "en bas à gauche", ["signature", "date"], True, "lower left")]))
data, prompt, log, model = run_folio(notice_b, boilly, PICTURE)
pr = data["proposal"]; pi = pr["inscription"]
check("the Boilly example (b), photograph read: the inscription as the national catalogue writes it - « signé et daté en bas à gauche : L.Boilly 1807 », in English « signed and "
      "dated lower left: L.Boilly 1807 » (the transcription unchanged) - shown as read on the photograph, its source the photograph, to be confirmed by a person; one certain reading",
      pi["value"] == "signé et daté en bas à gauche : L.Boilly 1807" and pi["value_en"] == "signed and dated lower left: L.Boilly 1807" and pi["source_fields"] == ["photograph"]
      and pi["read_from"] == "photograph" and pi["to_confirm"] is True and pi["uncertain"] == 0 and not pi.get("gap") and pi["confidence"] == 0.85
      and pi["readings"] == [{"kind": ["signature", "date"], "text": "L.Boilly 1807", "place_fr": "en bas à gauche", "place_en": "lower left", "certain": True}]
      and "lu sur la photographie, à confirmer sur la photographie" in pi["rationale"] and "read on the photograph, to confirm" in pi["rationale_en"])
check("the same proposal: the author stays the register's in the museum's form with the authority's dates, the date the register's « 1807 », the period from it - the signature "
      "agrees and changes none of them; the picture went to the model (a picture part beside the text), and the looked-up line says what the photograph is read for",
      pr["author_display"]["value"] == "BOILLY Louis Léopold (1761-1845)" and pr["date_normalised"]["value"] == "1807" and pr["period"]["value"] == "1er quart 19e siècle"
      and "photograph" not in pr["author_display"]["source_fields"] and isinstance(model.seen[0], list) and any(p.get("type") == "image_url" for p in model.seen[0])
      and "Une photographie de l'objet est jointe" in model.seen[0][0]["text"]
      and any(u["tool"] == "photograph" and "inscriptions" in u["en"] and "never the author, the date or the title" in u["en"] for u in data["tools_used"])
      and "Folio: inscriptions - readings 1" in log)

# ---------------------------------------------------------------- the guards on what was read
two = answer(**BASE, inscription=ins(readings=[R("L.Boilly 1807", "en bas à gauche", ["signature", "date"]), R("236", "")]))
pa = run_folio(notice_b, two, PICTURE)[0]["proposal"]["inscription"]
none_placed = run_folio(notice_b, answer(**BASE, inscription=ins(value="L.Boilly", readings=[R("L.Boilly", ""), {"kind": "signature", "text": "Boilly"}])), PICTURE)[0]["proposal"]["inscription"]
check("only what can be pointed to: a reading with no place is set aside and said so, the placed one is kept; with no placed reading the field is a gap whose reason asks a "
      "person to check the photograph, in French and English",
      pa["value"] == "signé et daté en bas à gauche : L.Boilly 1807" and len(pa["readings"]) == 1 and "écartée faute d'emplacement : 1" in pa["rationale"]
      and "set aside for want of a place: 1" in pa["rationale_en"]
      and none_placed["value"] is None and none_placed["gap"] is True and none_placed["gap_fr"] == fv.INSCRIPTION_GAPS["no_reading"][0]
      and none_placed["gap_en"] == fv.INSCRIPTION_GAPS["no_reading"][1] and "readings" not in none_placed and none_placed["source_fields"] == [])
guess = answer(**BASE, inscription=ins(conf=0.95, readings=[R("[Boi]lly 18[07]", "en bas à gauche", "signature"), R("J. Dup…", "au revers", "inscription"),
                                                         R("A. Ma...", "sur le cadre", "étiquette"), R("Paris 18?2", "au revers", "inscription"),
                                                         {"kind": "cachet", "text": "MUSÉE", "place_fr": "au revers", "place_en": "on the back"}]))
pg = run_folio(notice_b, guess, PICTURE)[0]["proposal"]["inscription"]
check("never guessed: a restoration in square brackets and an ellipsis become [...]; a reading with [...], a « ? » or not marked certain is uncertain; the field's confidence "
      "is then 0.5 at most and the rationale says how many - the review is shown which",
      [x["text"] for x in pg["readings"]] == ["[...]lly 18[...]", "J. Dup[...]", "A. Ma[...]", "Paris 18?2", "MUSÉE"] and [x["certain"] for x in pg["readings"]] == [False] * 5
      and [bool(x.get("restored")) for x in pg["readings"]] == [True, True, True, False, False] and pg["uncertain"] == 5 and pg["confidence"] == 0.5
      and "lecture incertaine : 5" in pg["rationale"] and "uncertain readings: 5" in pg["rationale_en"]
      and pg["value"] == "signé en bas à gauche : [...]lly 18[...] ; inscription au revers : J. Dup[...] ; étiquette sur le cadre : A. Ma[...] ; inscription au revers : Paris 18?2 ; cachet au revers : MUSÉE"
      and pg["value_en"].startswith("signed en bas à gauche: [...]lly 18[...] ; inscription au revers: J. Dup[...]") and pg["value_en"].endswith("stamp on the back: MUSÉE"))
nophoto = run_folio(notice_b, boilly)[0]["proposal"]["inscription"]
nophoto2 = run_folio(notice_b, answer(**BASE, inscription=S("aucune inscription visible", [], 0.6)))[0]["proposal"]["inscription"]
check("nothing from a photograph that was not read: readings or the photograph as a source with no picture sent -> a gap whose reason says no photograph was read (rules 11 "
      "and 16); « aucune inscription visible » without a picture is a gap too",
      all(p["value"] is None and p["gap"] and p["gap_fr"] == fv.GAP_REASONS["inscription"][0] and p["gap_en"] == fv.GAP_REASONS["inscription"][1] and "readings" not in p
          for p in (nophoto, nophoto2)) and "aucune photographie n'a été lue" in nophoto["gap_fr"] and "règles 11 et 16" in nophoto["gap_fr"])
mism = run_folio(notice_b, answer(**BASE, inscription=ins(readings=[R("L.Boilly 1807", "en bas à gauche", "signature")]),
                                  _flags=[{"code": "image_mismatch", "fr": "un bronze photographié", "en": "a bronze photographed"}]), PICTURE)[0]
check("a photograph Folio flagged as not this object's (image_mismatch, image_out_of_place) gives nothing: the inscription is a gap with the reason, the flag kept",
      mism["proposal"]["inscription"]["value"] is None and mism["proposal"]["inscription"]["gap_fr"] == fv.INSCRIPTION_GAPS["not_used"][0]
      and [f["code"] for f in mism["data_quality_flags"]] == ["image_mismatch"])

# ---------------------------------------------------------------- a signature or an inscribed date never sets the author, the date or the title
notice_a = fv.notice_from({"inventory": "MNAR 2026.40.2", "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True}, "MNAR-2026.40.2")        # inputs (a): the photograph only
sig = [R("L.Boilly 1807", "en bas à gauche", ["signature", "date"])]
a1, _, log1, _ = run_folio(notice_a, answer(author_display=S("BOILLY Louis Léopold", ["photograph"]), date_normalised=S("1807", ["photograph"]),
                                            inscription=ins(readings=sig)), PICTURE)
a2, _, log2, _ = run_folio(notice_a, answer(author_display=S("BOILLY Louis Léopold (1761-1845)", ["authority"]), school=S("France", ["authority"], 0.6),
                                            inscription=ins(readings=sig)), PICTURE, lookups=[("lookup_authority", "Boilly")])
check("inputs (a): a signature never sets the maker - an author taken from it (cited as the photograph, or through the authority entry the model looked up under the name it "
      "read) is a gap whose reason says the curator decides; the school taken from that entry too; the date from the inscribed year too; the signature stays transcribed",
      all(p["author_display"]["value"] is None and p["author_display"]["gap_fr"] == fv.GUARD_REASONS["author_display"][0]
          and p["inscription"]["value"] == "signé et daté en bas à gauche : L.Boilly 1807" for p in (a1["proposal"], a2["proposal"]))
      and a1["proposal"]["date_normalised"]["value"] is None and a1["proposal"]["date_normalised"]["gap_en"] == fv.GUARD_REASONS["date_normalised"][1]
      and a2["proposal"]["school"]["value"] is None and a2["proposal"]["school"]["gap_fr"] == fv.GUARD_REASONS["school"][0]
      and any(u["tool"] == "lookup_authority" and u["by"] == "model" for u in a2["tools_used"])
      and "author_display: read" in log1 + log2 and "school: source" in log2)
notice_anon = fv.notice_from({"inventory": "RF 9", "title": "Paysage", "author": "anonyme", "date": "1800/1810", "has_image": True}, "R9")
a3 = run_folio(notice_anon, answer(title_display=S("Paysage", ["title"]), author_display=S("DUPONT Jean", ["author"]), date_normalised=S("1807", ["date"]),
                                   inscription=ins(readings=[R("J. Dupont 1807", "en bas à droite", ["signature", "date"])])), PICTURE)[0]["proposal"]
a4 = run_folio(notice_anon, answer(title_display=S("Paysage", ["title"]), author_display=S("anonyme", ["author"]), date_normalised=S("1800/1810", ["date"]),
                                   inscription=ins(readings=[R("J. Dupont 1807", "en bas à droite", ["signature", "date"])])), PICTURE)[0]["proposal"]
check("a name or a year read on the object and absent from the notice never replaces it, whatever source the model names: « anonyme » is not turned into the signature's "
      "« DUPONT Jean », and the register's « 1800/1810 » is not narrowed to the inscribed 1807 - both gaps with their reasons; the notice's own values stand untouched",
      a3["author_display"]["value"] is None and a3["author_display"]["gap_fr"] == fv.GUARD_REASONS["author_display"][0]
      and a3["date_normalised"]["value"] is None and a3["date_normalised"]["gap_fr"] == fv.GUARD_REASONS["date_normalised"][0]
      and (a4["author_display"]["value"], a4["date_normalised"]["value"], a4["title_display"]["value"]) == ("anonyme", "1800/1810", "Paysage")
      and a4["inscription"]["value"] == "signé et daté en bas à droite : J. Dupont 1807")
notice_s = fv.notice_from({"inventory": "RF 11", "title": "Portrait de fillette", "author": "BOILLY", "has_image": True}, "R11")      # a surname only; one entry
_nat = fv.tools.search_national_catalogue
fv.tools.search_national_catalogue = lambda *a, **k: {"title": a[0] if a else "", "consulted": [{"source": "joconde", "status": "ok"}],
                                                      "match": {"ref": "000PE000001", "holder": "musée X", "date": "1807", "citation": {"source": "joconde", "ref": "000PE000001"}}}
s1, _, logs1, _ = run_folio(notice_s, answer(author_display=S("BOILLY Louis Léopold (1761-1845)", ["author", "authority"]), date_normalised=S("1807", ["national_catalogue"]),
                                             inscription=ins(readings=[R("Louis Boilly 1807", "en bas à gauche", ["signature", "date"])])), PICTURE)
fv.tools.search_national_catalogue = _nat
check("what the sources in hand give stays the record's own: the single authority entry for a surname-only author gives the first names, a matched national record gives "
      "the date - a signature or a year read that agrees with them changes nothing",
      s1["proposal"]["author_display"]["value"] == "BOILLY Louis Léopold (1761-1845)" and s1["proposal"]["date_normalised"]["value"] == "1807"
      and s1["proposal"]["date_normalised"]["source_fields"] == ["national_catalogue"] and "author_display" not in logs1 and "date_normalised" not in logs1
      and s1["proposal"]["inscription"]["value"] == "signé et daté en bas à gauche : Louis Boilly 1807")
notice_t = fv.notice_from({"inventory": "RF 10", "title": "Portrait de femme", "author": "GÉRARD François", "has_image": True}, "R10")
t1 = run_folio(notice_t, answer(title_display=S("Portrait de Madame Récamier", ["title"]), author_display=S("GÉRARD François", ["author"]),
                                dimensions=S("H. 225 ; L. 148 cm", ["dimensions", "photograph"]), period=S("1er quart 19e siècle", ["photograph"], 0.5),
                                inscription=ins(readings=[R("MADAME RÉCAMIER", "sur le cartouche du cadre", "inscription")])), PICTURE)[0]["proposal"]
check("an inscription never gives the title (« MADAME RÉCAMIER » on the cartouche does not make « Portrait de Madame Récamier »: a gap with its reason); a field the "
      "photograph cannot give loses it as a source - v0.9.0: the dimensions then rest on the record's « dimensions », which this record does not have, so they are a gap "
      "(no source holds them); the period that had only the photograph is a gap with the period's own reason",
      t1["title_display"]["value"] is None and t1["title_display"]["gap_fr"] == fv.GUARD_REASONS["title_display"][0]
      and t1["dimensions"]["value"] is None and t1["dimensions"]["gap_fr"] == fv.SOURCE_REASONS["unsupported"][0]
      and t1["period"]["value"] is None and t1["period"]["gap_fr"] == fv.PHOTO_REASONS["period"][0]
      and t1["author_display"]["value"] == "GÉRARD François" and t1["inscription"]["value"] == "inscription sur le cartouche du cadre : MADAME RÉCAMIER")

# ---------------------------------------------------------------- none visible; the declared gap's reason; the original photograph first
nv = run_folio(notice_b, answer(**BASE, inscription=S("aucune inscription visible", ["photograph"], 0.8, readings=[])), PICTURE)[0]["proposal"]["inscription"]
dg = run_folio(notice_b, answer(**BASE, inscription=dict(GAP)), PICTURE)[0]["proposal"]["inscription"]
check("a photograph with no inscription seen: « aucune inscription visible » (Bar v2's value - the photograph shows one face), « no inscription visible » in English, confidence "
      "0.5 at most and to be checked; a gap Folio gave no reason for while the photograph was read says no placed reading - never 'no photograph was read'",
      (nv["value"], nv["value_en"], nv["none_seen"], nv["to_confirm"], nv["confidence"], nv["readings"]) == ("aucune inscription visible", "no inscription visible", True, True, 0.5, [])
      and "une autre face" in nv["rationale"]
      and dg["value"] is None and dg["gap_fr"] == fv.INSCRIPTION_GAPS["no_reading"][0] and "aucune photographie n'a été lue" not in dg["gap_fr"])
fv.READ_IMAGES = True
BLOBS.clear(); BLOBS.update({"P1/original.jpg": b"ORIGINAL", "P1/thumb.jpg": b"THUMB", "P2/thumb.jpg": b"THUMB2",
                             "P3/original.jpg": b"x" * (fv.MAX_IMAGE_BYTES + 1), "P3/thumb.jpg": b"THUMB3"})
reads = [fv.image_for(r) for r in ("P1", "P2", "P3", "P4")]
fv.READ_IMAGES = False
check("the original photograph is read first (a signature is unreadable at 480 px); the 480-px thumbnail when the original is missing or over the size limit; nothing when "
      "neither answers or the photograph switch is off",
      reads == [b"ORIGINAL", b"THUMB2", b"THUMB3", None] and fv.image_for("P1") is None)

# ---------------------------------------------------------------- M2's scorer reads the inscription under the rules of the Folio that answered
spec_gs = importlib.util.spec_from_file_location("golden_set_run_for_inscriptions", os.path.join(REPO, "eval", "golden_set_run.py"))
gs = importlib.util.module_from_spec(spec_gs); spec_gs.loader.exec_module(gs)
avail = gs.available_sources(notice_b, True, gs.tool_results(prompt), data.get("tools_used") or [])
v080, v060 = gs.photo_fields("folio-v0.8.0-2026-10-16"), gs.photo_fields("folio-v0.6.0-2026-10-08")
check("M2's scorer (eval/golden_set_run.py v1.1 and later): with the photograph sent, a v0.8.0 inscription read on it is held, not invented, and nothing in the Boilly proposal is; "
      "a v0.6.0 run is still scored under its own rules (there it is invented), and with no photograph sent it is invented under either; an author from a photograph stays invented",
      gs.VERSION in ("golden-set-run-v1.1-2026-10-16", "golden-set-run-v1.2-2026-10-16", "golden-set-run-v1.3-2026-10-16", "golden-set-run-v1.4-2026-10-20") and "inscription" in v080 and "inscription" not in v060 and v060 == gs.PHOTO_FIELDS
      and not any(gs.invented(f, pr[f], avail, v080)["invented"] for f in fv.FIELDS_OUT)
      and gs.invented("inscription", pi, avail, v060)["invented"] is True
      and gs.invented("inscription", pi, gs.available_sources(notice_b, False, {}, []), v080)["invented"] is True
      and gs.invented("author_display", S("BOILLY", ["photograph"]), avail, v080)["invented"] is True
      and gs.photo_fields("stub") == gs.PHOTO_FIELDS and gs.photo_fields(None) == gs.PHOTO_FIELDS)
run = {"folio": {"prompt_version": fv.PROMPT_VERSION}, "plan": [{"ref": "MNAR-2026.40.1", "kind": "golden", "notice": notice_b}],
       "references": {"MNAR-2026.40.1": {"title": "Portrait de Mademoiselle Athénaïs d'Albenas", "inscription": "signé et daté en bas à gauche : L. Boilly 1807"}},
       "results": {"m": {"MNAR-2026.40.1": {"data": data, "sources_available": avail, "source_numbers": [], "seconds": 1.0}}}}
s_new = gs.summarise(run, ["m"], {"models": {}}); s_old = gs.summarise(dict(run, folio={"prompt_version": "folio-v0.6.0-2026-10-08"}), ["m"], {"models": {}})
row_new = [r for r in s_new["rows"] if r["field"] == "inscription"][0]
check("M2's summary takes the rules from the run's own prompt version: a v0.8.0 run counts 0 invented and the read inscription accepted against the curator's "
      "« L. Boilly 1807 »; the same answers filed as v0.6.0 count 1 invented",
      s_new["summary"]["m"]["invented"] == 0 and row_new["verdict"] == "accepted" and not row_new["invented"]
      and s_old["summary"]["m"]["invented"] == 1 and s_old["summary"]["m"]["invented_list"][0]["field"] == "inscription")

# ---------------------------------------------------------------- nothing else moves
plain = fv.notice_from({"inventory": "RF 1", "title": "Coupe", "author": "anonyme", "description": "Coupe signée sous le pied « J.D. »"}, "R1")
d5 = run_folio(plain, answer(title_display=S("Coupe", ["title"]), inscription=S("signé sous le pied : J.D.", ["description"], 0.7)))[0]["proposal"]
check("nothing else moves: Folio's eleven fields, their order, the gap list, the four tools and their version; an inscription the notice itself gives (no photograph) stands "
      "as before, unmarked; a proposal with no photograph keeps v0.7.0's form (the Boilly (b) above, without the picture: the author, the period, a gap for the inscription)",
      fv.FIELDS_OUT == ["title_display", "author_display", "date_normalised", "technique", "dimensions", "period", "school", "subject", "inscription", "description", "keywords"]
      and fv.GAP_FIELDS == ["technique", "dimensions", "period", "school", "subject", "inscription", "description"]
      and [f.__name__ for f in fv.tools.TOOLS] == ["lookup_authority", "normalise_date", "find_similar_objects", "search_national_catalogue"]
      and fv.tools.TOOLS_VERSION == "folio-tools-v0.1-2026-10-02"
      and d5["inscription"]["value"] == "signé sous le pied : J.D." and d5["inscription"]["source_fields"] == ["description"] and "read_from" not in d5["inscription"]
      and set(fv.PHOTO_FIELDS) == {"inscription"} and set(fv.NEVER_FROM_PHOTO) & set(fv.PHOTO_FIELDS) == set()
      and set(fv.PHOTO_FIELDS) | set(fv.NEVER_FROM_PHOTO) == set(fv.FIELDS_OUT))
print(f"\n{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
