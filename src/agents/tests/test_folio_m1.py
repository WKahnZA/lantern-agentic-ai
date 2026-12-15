"""Offline tests for Folio in the M1 test (16 Oct 2026; design note m1-no-record-test-2026-10-15.md): the hold-back (folio_tools.py v0.1.1,
FOLIO_WITHHOLD) and the archive entry read as the notice (folio_core.notice_from - inputs b). The national catalogue, the research index,
the authority list and identity are stubbed: no network, no Azure, nothing read from the machine.
Run: python src/agents/tests/test_folio_m1.py
"""
import contextlib, importlib, io, os, sys, types

HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE)
sys.path.insert(0, AGENTS)

failures = []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond: failures.append(name)


# ---------------------------------------------------------------- stubs: the national catalogue (trace_sources) and the research index
class FakeSource:
    name = "joconde"; timeout_s = 30; notice_url = "notice/{ref}"
    fetched: list = []
    RECORDS = {"REF-OWN": {"title": "Portrait de fillette", "author": "BOILLY Louis Léopold (1761-1845)", "date": "1807", "holder": "musée A"},
               "REF-OTHER": {"title": "Portrait de fillette", "author": "BOILLY Louis Léopold (1761-1845)", "date": "1810", "holder": "musée B"}}
    def fetch(self, ref):
        FakeSource.fetched.append(ref)
        return self.RECORDS.get(ref)
    def cite(self, rec):
        return {"source": "joconde", "ref": "x", "url": None, "licence": "Licence Ouverte 2.0"}

CANDIDATES = [{"ref": "REF-OWN", "title": "Portrait de fillette", "author": "BOILLY Louis Léopold (1761-1845)", "holder": "musée A", "source": "joconde", "score": 1.0},
              {"ref": "REF-OTHER", "title": "Portrait de fillette", "author": "BOILLY Louis Léopold (1761-1845)", "holder": "musée B", "source": "joconde", "score": 1.0},
              {"ref": "REF-NEAR", "title": "Portrait de garçon", "author": "BOILLY Louis Léopold (1761-1845)", "holder": "musée C", "source": "joconde", "score": 0.4}]
ts = types.ModuleType("trace_sources")
ts.JocondeSource = FakeSource
ts.SOURCES = {"joconde": FakeSource}
ts.consult = lambda q, retries=(2,), title=None, limit=25: {"consulted": [{"source": "joconde", "status": "ok"}], "candidates": [dict(c) for c in CANDIDATES]}
ts.matches = lambda title, author, cands: [c for c in cands if c["title"] == title]
ts.discriminate = lambda own, found: [c for c in found if not own.get("date") or c["ref"] != "REF-OTHER"] if len(found) > 1 else found
sys.modules["trace_sources"] = ts

ROWS = [{"objectId": "OBJ-OWN", "title": "Portrait de fillette", "author": "BOILLY", "date": "1807", "domain": "peinture", "group": "peinture", "content": "x", "@search.score": 3.0},
        {"objectId": "OBJ-OTHER", "title": "Portrait d'homme", "author": "BOILLY", "date": "1800", "domain": "peinture", "group": "peinture", "content": "y", "@search.score": 2.0}]
class FakeSearchClient:
    def __init__(self, endpoint=None, index_name=None, credential=None): pass
    def search(self, search_text=None, top=5, query_type=None, select=None): return [dict(r) for r in ROWS]
for name in ("azure", "azure.identity", "azure.search", "azure.search.documents"):
    sys.modules[name] = types.ModuleType(name)
sys.modules["azure.identity"].DefaultAzureCredential = lambda **kw: object()
sys.modules["azure.search.documents"].SearchClient = FakeSearchClient


def load(withhold: str):
    """folio_tools as a run with this FOLIO_WITHHOLD would import it (the setting is read once, at import)."""
    os.environ.pop("FOLIO_WITHHOLD", None)
    if withhold:
        os.environ["FOLIO_WITHHOLD"] = withhold
    sys.modules.pop("folio_tools", None)
    mod = importlib.import_module("folio_tools")
    os.environ.pop("FOLIO_WITHHOLD", None)
    return mod


def quiet(fn, *a):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        out = fn(*a)
    return out, buf.getvalue()


# ---------------------------------------------------------------- without a hold-back: nothing changes
t0 = load("")
check("an empty hold-back by default (every run but the timed test's); the agent definition's tool version unchanged (the tools the model sees are the same)",
      t0.TOOLS_VERSION == "folio-tools-v0.1-2026-10-02" and t0.WITHHELD == set() and not t0.withheld("REF-OWN"))
plain, log0 = quiet(t0.search_national_catalogue, "Portrait de fillette", "BOILLY Louis Léopold (1761-1845)", "1807", "")
check("no hold-back: the object's own notice is found as before (the search itself is unchanged)", (plain.get("match") or {}).get("ref") == "REF-OWN" and plain["candidates"] == 3 and log0 == "")
sim0, _ = quiet(t0.find_similar_objects, "Boilly portrait")
check("no hold-back: comparable objects as before", [r["objectId"] for r in sim0["results"]] == ["OBJ-OWN", "OBJ-OTHER"])

# ---------------------------------------------------------------- with the M1 hold-back
t1 = load(" REF-OWN , OBJ-OWN,,")
check("FOLIO_WITHHOLD read once at import: references trimmed, empty items ignored", t1.WITHHELD == {"REF-OWN", "OBJ-OWN"})
res, log = quiet(t1.search_national_catalogue, "Portrait de fillette", "BOILLY Louis Léopold (1761-1845)", "1807", "")
check("national catalogue: the held-back notice leaves before matching - never the match, never a near name",
      (res.get("match") or {}).get("ref") != "REF-OWN" and all(n["ref"] != "REF-OWN" for n in res["near"]) and res["candidates"] == 2
      and all(c.get("ref") != "REF-OWN" for c in res.get("ambiguous") or []))
check("national catalogue: another work of the same title may still be found (Folio keeps the national catalogue for other works)",
      (res.get("match") or {}).get("ref") == "REF-OTHER")
check("national catalogue: the removal is printed for the run's log, once", log.count("held-back record(s) left out of the national-catalogue search") == 1)
FakeSource.fetched.clear()
rec, log2 = quiet(t1.national_record, "REF-OWN", "Alex")
check("'use this record' on a held-back reference: refused before any read (nothing fetched), plain 'not available'",
      rec["match"] is None and rec["note"] == "not available" and FakeSource.fetched == [] and "left out of the chosen national record" in log2)
rec2, _ = quiet(t1.national_record, "REF-OTHER", "Alex")
check("'use this record' on another work still reads it", (rec2.get("match") or {}).get("ref") == "REF-OTHER" and FakeSource.fetched == ["REF-OTHER"])
sim, log3 = quiet(t1.find_similar_objects, "Boilly portrait")
check("comparable objects: the held-back museum copy is left out; the others stay", [r["objectId"] for r in sim["results"]] == ["OBJ-OTHER"] and "left out of the comparable objects" in log3)
summary = __import__("json").dumps(res, ensure_ascii=False) + __import__("json").dumps(sim, ensure_ascii=False)
check("nothing a person could see names what was held back (no reference, no 'held back' wording in the results)",
      "REF-OWN" not in summary and "OBJ-OWN" not in summary and "held" not in summary.lower() and "withh" not in summary.lower())
check("the tools Folio registers are unchanged (names, order, docstrings)",
      [f.__name__ for f in t1.TOOLS] == ["lookup_authority", "normalise_date", "find_similar_objects", "search_national_catalogue"] and all(f.__doc__ and len(f.__doc__) > 60 for f in t1.TOOLS))


# ---------------------------------------------------------------- the archive entry read as the notice (folio_core, inputs b)
os.environ["AUTHORITIES_FILE"] = os.path.join(HERE, "no-such-authorities-file.json")   # never the machine's authority list
REPO_T = os.path.dirname(os.path.dirname(AGENTS)); sys.path.insert(0, os.path.join(REPO_T, "data"))
for k in ("FOLIO_AGENT_ID", "FOLIO_AGENT_NAME", "FOLIO_READ_IMAGES"):
    os.environ.pop(k, None)
t2 = load("REF-OWN,OBJ-OWN")
sys.modules.pop("folio_core", None); sys.modules.pop("folio_agent", None)
import folio_core as fv
entry = {"inventory": "MNAR 2026.40.1", "designation": "tableau : Portrait de fillette", "technique": "huile sur toile", "dimensions": "H. 65 ; L. 54,5",
         "author": "BOILLY Louis Léopold (1761-1845)", "date": "En 1807", "acquisition_mode": "achat en vente publique", "acquisition_date": "1999"}
twin = {"inventory": "MNAR 2026.40.1", "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True, "museum_name": "Musée National des Arts Réunis", "register_entry": entry}
n = fv.notice_from(twin, "MNAR-2026.40.1")
check("archive entry: it travels whole in the notice under the arrêté's headings (« registre_inventaire »)",
      n["registre_inventaire"] == {"Numéro d'inventaire": "MNAR 2026.40.1", "Désignation": "tableau : Portrait de fillette", "Matières ou matériaux ; techniques": "huile sur toile",
                                   "Mesures": "H. 65 ; L. 54,5", "Auteur": "BOILLY Louis Léopold (1761-1845)", "Date ou époque": "En 1807",
                                   "Mode d'acquisition": "achat en vente publique", "Date de l'acte d'acquisition": "1999"})
check("archive entry: its designation, author, date and materials fill the notice's own fields; the record's own values win (the intake measurement)",
      (n["title"], n["author"], n["date"], n["technique"], n["dimensions"], n["inventory"], n["ref"]) ==
      ("tableau : Portrait de fillette", "BOILLY Louis Léopold (1761-1845)", "En 1807", "huile sur toile", "H. 65 ; L. 54,5 cm", "MNAR 2026.40.1", "MNAR-2026.40.1")
      and not ({"description", "keywords", "history", "subject", "inscription"} & set(n)))
plain = {"inventory": "RF 1", "title": "Lion", "author": "BARYE Antoine-Louis (1795-1875)", "date": "1835", "description": "Un lion.", "has_image": True, "keywords": "x"}
check("a record without an archive entry gets the notice it always had (FIELDS_IN only)",
      fv.notice_from(plain, "R1") == {"inventory": "RF 1", "title": "Lion", "author": "BARYE Antoine-Louis (1795-1875)", "date": "1835", "description": "Un lion.", "has_image": True, "ref": "R1"})
check('rule 11 on the photograph still never gives the author, the date or the title; the prompt version is v0.9.0',
      fv.PROMPT_VERSION == "folio-v0.9.0-2026-10-20" and "jamais pour" in fv.INSTRUCTIONS and "l'auteur, la date ou le titre, qu'une photographie ne peut pas prouver" in fv.INSTRUCTIONS)
calls = []
fv.tools.lookup_authority = lambda name, *a, **k: calls.append(("authority", name)) or {"query": name, "matches": [], "note": "x"}
fv.tools.find_similar_objects = lambda q, top=5: calls.append(("similar", q)) or {"query": q, "results": [{"objectId": "OBJ-OTHER", "title": "Portrait d'homme"}]}
fv.tools.search_national_catalogue = lambda *a, **k: calls.append(("national", a[0])) or {"title": a[0], "consulted": [], "match": None}
res, used = fv.lookups_for(n)
check("Folio links the registered author to the museum's authority list, dates the registered date, and looks for comparable objects by the designation",
      ("authority", "BOILLY Louis Léopold (1761-1845)") in calls and "datation" in res and any(c[0] == "similar" and "Portrait de fillette" in c[1] for c in calls))
check("with date, materials and measurements in the entry, the national catalogue is not searched (Folio's own rule); without the date it is - with the hold-back on",
      not any(c[0] == "national" for c in calls)
      and (calls.clear() or True) and fv.lookups_for(fv.notice_from(dict(twin, register_entry=dict(entry, date="")), "X")) is not None
      and any(c[0] == "national" for c in calls) and fv.tools.WITHHELD == {"REF-OWN", "OBJ-OWN"})
print(f"\n{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
