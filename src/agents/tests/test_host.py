"""Offline tests for the agent host (src/agents/host.py) - no Azure, no model.
Run: python src/agents/tests/test_host.py

Pins the three things the architecture promises about the host:
  1. the agent-side allow-list - an assistant can write proposals, checks, rights decisions and the completion marker,
     and can NEVER write a person's event (RecordValidated, Published, ProvenanceReviewed, RecordEdited, Withdrawn, ...);
  2. Loupe v0 - the deterministic checker flags what a second pair of eyes would, and stays quiet when there is nothing;
  3. the queue - an object is "waiting" only while its latest AssistantsRequested is newer than the last proposal / completion.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.dirname(HERE)
sys.path.insert(0, AGENTS)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(AGENTS)), "data"))
# G-36 (16 Oct 2026): the checks set what they measure - the machine's own settings never reach them (each of TRACE_ENABLED,
# FOLIO_READ_IMAGES and TRACE_SOURCES turned one check red), and the research index is never called: with the SDK installed and
# the dev box signed in, the comparable-objects lookup made one live search call per run.
for _k in ("TRACE_ENABLED", "TRACE_SOURCES", "TRACE_RETRY_SCHEDULE", "SOURCES_VIA_GATEWAY", "APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY",
           "FOLIO_READ_IMAGES", "FOLIO_WITHHOLD", "FOLIO_AGENT_NAME", "FOLIO_AGENT_ID", "FOUNDRY_PROJECT_ENDPOINT", "LICENSING_ENABLED",
           "CACHET_CONFIRM_FIRST_PD", "AUTHORITIES_FILE", "SEARCH_RESEARCH_ENDPOINT", "SEARCH_RESEARCH_INDEX",
           "LOUPE_JUDGE", "TRACE_MODEL", "TRACE_AGENT_NAME"):   # units 52 and 53 (21 Oct 2026): the model steps' switches and Trace's agent - never the machine's
    os.environ.pop(_k, None)
for _m in ("azure.search.documents", "azure.ai.projects"):
    sys.modules[_m] = None      # never the real client, installed or not: the code's own "not installed" answer stands in

# the host imports load_events for the store client; the tests never touch the store, so a stub is enough when the real one
# cannot be imported (e.g. azure packages absent on the test machine)
try:
    import load_events  # noqa: F401
except Exception:
    import types
    stub = types.ModuleType("load_events")
    stub.get_container = lambda create=False: (_ for _ in ()).throw(RuntimeError("offline"))
    stub.now_iso = lambda: "2026-10-02T00:00:00+00:00"
    sys.modules["load_events"] = stub

import host  # noqa: E402

failures = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        failures.append(name)


class FakeContainer:
    def __init__(self, rows=None):
        self.items = []; self.rows = rows or []
    def create_item(self, ev):
        self.items.append(ev)
    def query_items(self, q, **kw):
        return list(self.rows)


# 1 - the allow-list
c = FakeContainer()
events = [{"seq": 2, "type": "MetadataImported", "payload": {"record": {"title": "La Vache", "author": "Berchem (1620-1683)"}}}]
ev = host.write_agent_event(c, "X", events, "MetadataProposed", {"type": "agent", "id": "folio"}, {"proposal": {}})
check("agent may write MetadataProposed, next seq, id = ref:seq", ev["type"] == "MetadataProposed" and ev["seq"] == 3 and ev["id"] == "X:0003" and ev["writtenBy"] == host.HOST_VERSION)
for etype in ("ProposalChecked", "RightsDetermined", "AssistantsCompleted"):
    try:
        host.write_agent_event(c, "X", events, etype, {"type": "agent", "id": "t"}, {}); ok = True
    except PermissionError:
        ok = False
    check(f"agent may write {etype}", ok)
for etype in host.PERSON_ONLY + ("Published", "SomethingNew"):
    try:
        host.write_agent_event(c, "X", events, etype, {"type": "agent", "id": "folio"}, {}); refused = False
    except PermissionError:
        refused = True
    check(f"agent may NOT write {etype}", refused)
check("Published is not on the allow-list", "Published" not in host.AGENT_MAY_WRITE)
check("no person-only event is on the allow-list", not set(host.PERSON_ONLY) & set(host.AGENT_MAY_WRITE))

# 2 - Loupe v0
record_events = [{"seq": 2, "type": "MetadataImported", "payload": {"record": {"title": "La Vache qui s'abreuve", "author": "Berchem Nicolaes Pietersz (1620-1683)", "date": "En 1600"}}}]
good = {"seq": 3, "payload": {"proposal": {
    "title_display": {"value": "La Vache qui s'abreuve", "confidence": 0.95, "source_fields": ["title"]},
    "date_normalised": {"value": "1650", "confidence": 0.8, "source_fields": ["date"]},
    "keywords": {"value": ["vache", "paysage"], "confidence": 0.7, "source_fields": ["description"]}}}}
c = FakeContainer(); chk = host.run_loupe(c, "X", list(record_events), good)
check("Loupe: clean proposal → verdict clear, no flags", chk["type"] == "ProposalChecked" and chk["payload"]["verdict"] == "clear" and chk["payload"]["flags"] == [] and chk["payload"]["checked_seq"] == 3)
bad = {"seq": 3, "payload": {"proposal": {
    "title_display": {"value": "Paysage avec bétail", "confidence": 0.9, "source_fields": ["title"]},     # words changed
    "date_normalised": {"value": "1600", "confidence": 0.9, "source_fields": ["date"]},                   # before the author's birth
    "keywords": {"value": ["x"], "confidence": 0.5, "source_fields": []}}}}                                 # no source, low confidence
c = FakeContainer(); chk = host.run_loupe(c, "X", list(record_events), bad)
codes = sorted(f["code"] for f in chk["payload"]["flags"])
check("Loupe: flags date outside the author's life, no source, low confidence, title words changed",
      codes == ["date_outside_author_life", "low_confidence", "no_source", "title_changed_words"])
check("Loupe: verdict needs_attention when a serious flag is present", chk["payload"]["verdict"] == "needs_attention")
check("Loupe: every flag bilingual", all(f.get("fr") and f.get("en") for f in chk["payload"]["flags"]))
minor = {"seq": 3, "payload": {"proposal": {"keywords": {"value": ["x"], "confidence": 0.5, "source_fields": ["description"]}}}}
c = FakeContainer(); chk = host.run_loupe(c, "X", list(record_events), minor)
check("Loupe: only low confidence → verdict minor", chk["payload"]["verdict"] == "minor")

# 3 - the queue
rows = [{"objectId": "A", "type": "AssistantsRequested", "seq": 4}, {"objectId": "A", "type": "MetadataProposed", "seq": 3},
        {"objectId": "B", "type": "AssistantsRequested", "seq": 3}, {"objectId": "B", "type": "AssistantsCompleted", "seq": 7},
        {"objectId": "C", "type": "AssistantsRequested", "seq": 2},
        {"objectId": "D", "type": "AssistantsRequested", "seq": 9}, {"objectId": "D", "type": "AssistantsCompleted", "seq": 8}]
check("pending: request newer than the last answer → waiting; answered → not; re-requested → waiting again", host.pending(FakeContainer(rows)) == ["A", "C", "D"])
check("pending: nothing requested → nothing waiting", host.pending(FakeContainer([])) == [])


# ---- v0.2 (2 Oct, E-03): the corrected record, a person's feedback, the rights rule, Loupe's authority flag
from load_events import current_record, latest_request  # noqa: E402
evs = [{"type": "ObjectRegistered", "seq": 1}, {"type": "MetadataImported", "seq": 2, "payload": {"record": {"title": "A", "author": "X (1800-1870)", "date": "1850"}}},
       {"type": "RecordValidated", "seq": 5, "payload": {"decision": "correction", "record_after": {"title": "A corrected", "author": "X (1800-1870)", "date": "vers 1850"}}},
       {"type": "AssistantsRequested", "seq": 6, "payload": {"reason": "Le titre a changé ; relire.", "after": "correction"}}]
rec, imp = current_record(evs)
check("current_record: the corrected record wins over the imported one", rec["title"] == "A corrected" and rec["date"] == "vers 1850" and imp["seq"] == 2)
check("current_record: no correction -> the imported record", current_record(evs[:2])[0]["title"] == "A")
check("latest_request: a person's reason is carried to Folio", latest_request(evs).get("reason") == "Le titre a changé ; relire." and latest_request(evs[:2]) == {})
person = {"type": "person", "id": "julien@demo"}; agent = {"type": "agent", "id": "cachet"}
check("Cachet rule: a person's rights decision stands; an assistant's is re-made",
      any(e.get("type") == "RightsDetermined" and isinstance(e.get("actor"), dict) and e["actor"].get("type") == "person" for e in [{"type": "RightsDetermined", "actor": person}]) is True
      and any(e.get("type") == "RightsDetermined" and isinstance(e.get("actor"), dict) and e["actor"].get("type") == "person" for e in [{"type": "RightsDetermined", "actor": agent}]) is False)
fc = FakeContainer()
prop = {"seq": 3, "payload": {"proposal": {"author_display": {"value": "Antoine Barye", "confidence": 0.9, "source_fields": ["author"], "authority": {"preferred": "BARYE Antoine-Louis", "born": 1795, "died": 1875}},
                                           "date_normalised": {"value": "1835", "confidence": 0.9, "source_fields": ["date"]}}}}
events2 = [{"type": "MetadataImported", "seq": 2, "payload": {"record": {"title": "Lion", "author": "BARYE Antoine-Louis (1795-1875)", "date": "1835"}}}]
chk = host.run_loupe(fc, "T1", events2, prop)
check("Loupe v0.1: author in the authority form -> no mismatch flag; date inside life -> clear", chk["payload"]["verdict"] == "clear")
prop2 = {"seq": 3, "payload": {"proposal": {"author_display": {"value": "Rodin Auguste", "confidence": 0.9, "source_fields": ["author"], "authority": {"preferred": "BARYE Antoine-Louis", "born": 1795, "died": 1875}},
                                            "date_normalised": {"value": "1700", "confidence": 0.9, "source_fields": ["date"]}}}}
chk2 = host.run_loupe(fc, "T1", events2, prop2)
codes = {f["code"] for f in chk2["payload"]["flags"]}
check("Loupe v0.1: wrong author form and impossible date -> authority_mismatch + date_outside_author_life, needs attention",
      codes == {"authority_mismatch", "date_outside_author_life"} and chk2["payload"]["verdict"] == "needs_attention")


# ---- v0.3 host / Folio v0.4 (4 Oct, E-03b): the photograph is OFF by default; Loupe carries Folio's image flags
import folio_v0 as folio  # noqa: E402
check("photograph: off by default (FOLIO_READ_IMAGES unset) -> image_for returns None without touching storage", folio.READ_IMAGES is False and folio.image_for("ANY") is None)
msg = folio._image_message("hello", b"\xff\xd8\xff")
_native = hasattr(msg, "contents")
check("photograph: the message carries text + the JPEG inline when a picture is given, plain text otherwise", ((_native and len(msg.contents) == 2) or (isinstance(msg, list) and msg[0]["type"] == "text" and msg[1]["type"] == "image_url" and msg[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))) and folio._image_message("hello", None) == "hello")
check("photograph: the instructions confine it to description and keywords, never author/date/title", "jamais pour" in folio.INSTRUCTIONS and "image_mismatch" in folio.INSTRUCTIONS and "image_out_of_place" in folio.INSTRUCTIONS and "photograph" in folio.INSTRUCTIONS)
prop3 = {"seq": 3, "payload": {"proposal": {"title_display": {"value": "Lion", "confidence": 0.9, "source_fields": ["title"]}},
                                "data_quality_flags": [{"code": "image_mismatch", "fr": "la photographie montre un bronze, la notice une peinture", "en": "the photograph shows a bronze, the record a painting"}]}}
chk3 = host.run_loupe(FakeContainer(), "T1", [{"type": "MetadataImported", "seq": 2, "payload": {"record": {"title": "Lion"}}}], prop3)
check("Loupe v0.3: Folio's image_mismatch becomes a checker flag -> needs attention", any(f["code"] == "image_mismatch" and f["field"] == "photograph" for f in chk3["payload"]["flags"]) and chk3["payload"]["verdict"] == "needs_attention")


# ---- v0.5: every field from a source; the national catalogue; gaps; the English rendering
import json as _json, trace_sources as _ts, folio_tools as tools
_PORTAL = {"results": [{"reference": "M0500", "titre": "Lion au serpent", "auteur": "BARYE Antoine-Louis", "millesime_de_creation": "1835", "nom_officiel_musee": "musée X", "ville": "Lyon", "domaine": "sculpture"}]}
_NOTICE = {"REF": "M0500", "TICO": "Lion au serpent", "AUTR": "BARYE Antoine-Louis (1795-1875)", "MILL": "1835", "TECH": "bronze", "DIMS": "H. 138 ; L. 178 cm", "HIST": "Commande de l'Etat ; dépôt 1902.", "NOMOFF": "musée X"}
def _transport_ok(url, headers, timeout): return (200, _json.dumps(_NOTICE)) if "/notices/" in url else ((200, '{"data": []}') if "Reference__exact" in url else (200, _json.dumps(_PORTAL)))   # the extract has no row -> POP's notice API answers
def _transport_down(url, headers, timeout): return 503, "down"
_ts.JocondeSource.transport = staticmethod(_transport_ok)
nat = tools.search_national_catalogue("Lion au serpent", "Antoine-Louis Barye")
check("v0.5 national catalogue: same title + maker -> a match with the record's date, technique, dimensions and a citation", (nat.get("match") or {}).get("ref") == "M0500" and nat["match"]["record"]["dimensions"] == "H. 138 ; L. 178 cm" and nat["match"]["citation"]["url"].endswith("/notice/joconde/M0500") and "Licence Ouverte" in nat["match"]["citation"]["licence"])
nat2 = tools.search_national_catalogue("Lion au serpent", "Rodin")
check("v0.5 national catalogue: another maker's record of the same title is NOT a match (a near miss is a gap, never a guess)", nat2.get("match") is None and nat2.get("candidates") == 1)
nat3 = tools.search_national_catalogue("The Fighting Temeraire", "Turner")
check("v0.5 national catalogue: a foreign work -> no match, consulted ok", nat3.get("match") is None and nat3["consulted"][0]["status"] == "ok")
_ts.JocondeSource.transport = staticmethod(_transport_down)
nat4 = tools.search_national_catalogue("Lion au serpent", "")
check("v0.5 national catalogue unavailable -> consulted says so, nothing proposed; the summary line is plain words", nat4["consulted"][0]["status"] == "unavailable" and nat4.get("match") is None and "not consulted this time" in folio._summary("search_national_catalogue", "Lion au serpent", nat4)["en"])
_ts.JocondeSource.transport = None
_TWO = {"data": [{"Reference": "M0700", "Titre": "Le Radeau de la Méduse", "Auteur": "Géricault Théodore (1791-1824)", "Millesime_de_creation": "1819", "Mesures": "H. 491 ; L. 716", "Nom_officiel_musee": "musée du Louvre", "Denomination": "tableau"},
                 {"Reference": "M0701", "Titre": "Le Radeau de la Méduse", "Auteur": "Géricault Théodore (1791-1824)", "Millesime_de_creation": "1818", "Mesures": "H. 65, l. 83", "Nom_officiel_musee": "musée du Louvre", "Denomination": "esquisse"}]}
def _transport_two(url, headers, timeout): return (200, '{"profile": {"header": ["Reference", "Titre"]}}') if "/profile/" in url else ((200, _json.dumps(_TWO)) if "/data/" in url else (404, ""))
_ts.JocondeSource._title_column = None; _ts.JocondeSource.transport = staticmethod(_transport_two)
nat_two = tools.search_national_catalogue("Le Radeau de la Méduse", "Géricault")
nat_one = tools.search_national_catalogue("Le Radeau de la Méduse", "Géricault", dimensions="H. 65, l. 83")
check("v0.5.4 (6 Oct): the painting and its sketch -> ambiguous, no match, both listed with their figures; the museum's own dimensions single out the sketch",
      nat_two.get("match") is None and [c["ref"] for c in nat_two["ambiguous"]] == ["M0700", "M0701"] and nat_two["ambiguous"][1]["dimensions"] == "H. 65, l. 83" and (nat_one.get("match") or {}).get("ref") == "M0701")
check("v0.5.4 the lookup line says so in plain words, with each record's figures", "2 records carry this title and this maker" in folio._summary("search_national_catalogue", "Le Radeau de la Méduse", nat_two)["en"] and "musée du Louvre M0701 (1818 · H. 65, l. 83 · esquisse)" in folio._summary("search_national_catalogue", "Le Radeau de la Méduse", nat_two)["en"] and "a person must say which one" in folio._summary("search_national_catalogue", "Le Radeau de la Méduse", nat_two)["en"])
check("v0.5.4 the instructions tell the model: 'ambiguous' -> nothing from the national catalogue", '"ambiguous"' in folio.INSTRUCTIONS and "une personne doit dire laquelle" in folio.INSTRUCTIONS)
_ts.JocondeSource._title_column = None
def _transport_chosen(url, headers, timeout): return (200, _json.dumps({"data": [_TWO["data"][0]]})) if "Reference__exact=M0700" in url else ((200, '{"profile": {"header": ["Reference", "Titre"]}}') if "/profile/" in url else (404, ""))
_ts.JocondeSource.transport = staticmethod(_transport_chosen)
chosen = tools.national_record("M0700", "Margaux Delaunay")
check("v0.5.5 'Use this record': the chosen national record is read by its reference and returned as the match, with the person's name; the lookup line says who chose",
      (chosen.get("match") or {}).get("ref") == "M0700" and chosen["match"]["record"]["dimensions"] == "H. 491 ; L. 716" and chosen["match"]["chosen_by"] == "Margaux Delaunay"
      and "record M0700 chosen by Margaux Delaunay (musée du Louvre)" in folio._summary("national_record", "M0700", chosen)["en"] and "choisie par Margaux Delaunay" in folio._summary("national_record", "M0700", chosen)["fr"])
res_c, used_c = folio.lookups_for({"title": "Le Radeau de la Méduse", "author": "Géricault"}, national_ref="M0700", chosen_by="Margaux Delaunay")
check("v0.5.5 the pre-call takes the chosen record instead of searching; the tool record says by: person", (res_c.get("catalogue_national") or {}).get("match", {}).get("ref") == "M0700" and any(u.get("tool") == "national_record" and u.get("by") == "person" for u in used_c))
_ts.JocondeSource._title_column = None; _ts.JocondeSource.transport = staticmethod(_transport_ok)
check("v0.5 summary lines: found / not found in plain words with the holder and the reference", "found: « Lion au serpent », musée X (M0500)" in folio._summary("search_national_catalogue", "Lion au serpent", nat)["en"] and "no record found under this title (1 near names looked at" in folio._summary("search_national_catalogue", "Lion au serpent", nat2)["en"] and "Lion au serpent — " in folio._summary("search_national_catalogue", "Lion au serpent", nat2)["en"] and "no record found under this title" in folio._summary("search_national_catalogue", "Lion au serpent", nat3)["en"] and "no record of this object" not in folio._summary("search_national_catalogue", "Lion au serpent", nat3)["en"])
check("v0.5 the instructions: every record field, dimensions never from a picture, the national catalogue only on a match, the English rendering", all(k in folio.FIELDS_OUT for k in ("technique", "dimensions", "period", "school", "subject", "inscription")) and "DIMENSIONS ne viennent JAMAIS" in folio.INSTRUCTIONS and "search_national_catalogue" in folio.INSTRUCTIONS and '"value_en"' in folio.INSTRUCTIONS and '"gap": true' in folio.INSTRUCTIONS)
# Loupe passes a declared gap, flags an unsourced value
prop5 = {"seq": 3, "payload": {"proposal": {"title_display": {"value": "Lion", "confidence": 0.9, "source_fields": ["title"]},
                                            "dimensions": {"value": None, "gap": True, "gap_en": "not found", "confidence": 0.0, "source_fields": []},
                                            "technique": {"value": "bronze", "confidence": 0.8, "source_fields": ["national_catalogue"]},
                                            "school": {"value": "France", "confidence": 0.7, "source_fields": []}}, "data_quality_flags": []}}
chk5 = host.run_loupe(FakeContainer(), "T5", [{"type": "MetadataImported", "seq": 2, "payload": {"record": {"title": "Lion"}}}], prop5)
codes5 = [(f["code"], f["field"]) for f in chk5["payload"]["flags"]]
check("v0.5 Loupe: a declared gap is not a fault; a value without a source still is", ("no_source", "dimensions") not in codes5 and ("no_source", "school") in codes5 and ("no_source", "technique") not in codes5)


# ---- v0.5: Trace in the host - off by default; on: ProvenanceAssessed always, ProvenanceDeferred when the source was unavailable
import trace_v0 as _tr
_ts.QUICK_RETRIES_S = ()          # 12 Oct night: the source-down checks below slept the real 2 + 10 + 30 s twice (89 s a run); the retry schedule itself is unchanged
check("Trace: off by default (TRACE_ENABLED unset) -> run_trace returns None and pending_trace is empty", host.TRACE_ENABLED is False and host.run_trace(FakeContainer(), "T9", [], None) is None and host.pending_trace(FakeContainer()) == [])
check("allow-list: the assistants may write ProvenanceAssessed and ProvenanceDeferred - never ProvenanceReviewed (a person's)", "ProvenanceAssessed" in host.AGENT_MAY_WRITE and "ProvenanceDeferred" in host.AGENT_MAY_WRITE and "ProvenanceReviewed" not in host.AGENT_MAY_WRITE)
host.TRACE_ENABLED = True
_rows = [{"objectId": "T9", "seq": 1, "type": "ObjectRegistered", "payload": {"inventory": "X"}},
         {"objectId": "T9", "seq": 2, "type": "MetadataImported", "payload": {"record": {"inventory": "X", "title": "Portrait de femme au châle bleu", "author": "VALCOURT Étienne de (1665-1741)", "date": "vers 1710",
                                                                              "history": "Collection Rosenval, Paris, jusqu'en 1938 ; [aucune trace 1938–1946] ; galerie Dumont, Paris, 1947 ; achat par l'État, 1952"}}}]
_ts.JocondeSource.transport = staticmethod(_transport_down)
fc = FakeContainer(rows=_rows); evs = list(_rows)
ev = host.run_trace(fc, "T9", evs, {"payload": {"image_seen": {"en": "a woman in a blue shawl"}}})
types = [e["type"] for e in fc.items]
check("Trace on, source down: ProvenanceAssessed written with the museum's chain (unverified externally) AND a ProvenanceDeferred attempt 1 with a retry time", types == ["ProvenanceAssessed", "ProvenanceDeferred"] and ev["payload"]["unverified_externally"] is True and len(ev["payload"]["chain"]) == 4 and fc.items[1]["payload"]["attempt"] == 1 and fc.items[1]["payload"]["retry_after"] and fc.items[1]["payload"]["final"] is False and ev["payload"]["image_used"] is True)
# three deferrals already (unverified assessments between) -> the fourth is final
evs4 = list(_rows)
for i in range(3):
    evs4 += [{"objectId": "T9", "seq": 10 + 2 * i, "type": "ProvenanceAssessed", "payload": {"unverified_externally": True}}, {"objectId": "T9", "seq": 11 + 2 * i, "type": "ProvenanceDeferred", "payload": {"attempt": i + 1}}]
fc4 = FakeContainer(rows=evs4)
host.run_trace(fc4, "T9", list(evs4), None)
check("the fourth failed attempt is final: no retry time, the curator's button takes over", fc4.items[-1]["type"] == "ProvenanceDeferred" and fc4.items[-1]["payload"]["attempt"] == 4 and fc4.items[-1]["payload"]["final"] is True and fc4.items[-1]["payload"]["retry_after"] is None)
_ts.JocondeSource.transport = staticmethod(_transport_ok)
fc2 = FakeContainer(rows=_rows)
ev2 = host.run_trace(fc2, "T9", list(_rows), None)
check("Trace on, source ok: ProvenanceAssessed only, external ok, no deferral", [e["type"] for e in fc2.items] == ["ProvenanceAssessed"] and ev2["payload"]["external_status"] == "ok" and ev2["payload"]["unverified_externally"] is False)
_ts.JocondeSource.transport = None
due_rows = [{"objectId": "D1", "type": "ProvenanceDeferred", "seq": 5, "payload": {"attempt": 1, "final": False, "retry_after": "2026-10-05T10:00:00Z"}},
            {"objectId": "D2", "type": "ProvenanceDeferred", "seq": 5, "payload": {"attempt": 1, "final": False, "retry_after": "2099-01-01T00:00:00Z"}},
            {"objectId": "D3", "type": "ProvenanceDeferred", "seq": 5, "payload": {"attempt": 4, "final": True, "retry_after": None}},
            {"objectId": "D4", "type": "ProvenanceDeferred", "seq": 5, "payload": {"attempt": 1, "final": False, "retry_after": "2026-10-05T10:00:00Z"}}, {"objectId": "D4", "type": "ProvenanceAssessed", "seq": 6, "payload": {}}]
check("pending_trace: due and not final and not since assessed -> retried; future, final or already re-assessed -> not", host.pending_trace(FakeContainer(rows=due_rows), now="2026-10-05T12:00:00Z") == ["D1"])
# ---- v0.6: the curator's "Try the research again" -> Trace alone
_req_rows = list(_rows) + [{"objectId": "T9", "seq": 3, "type": "MetadataProposed", "payload": {"image_seen": {"en": "a woman in a blue shawl"}}},
                           {"objectId": "T9", "seq": 4, "type": "AssistantsRequested", "actor": {"type": "person", "id": "margaux@demo"}, "payload": {"for": "trace", "reason": "la source a répondu ?"}}]
_ts.JocondeSource.transport = staticmethod(_transport_ok)
fc6 = FakeContainer(rows=_req_rows)
done6 = host.process(fc6, "T9", quiet=True)
check("v0.6 research asked again: a request {for: trace} runs Trace alone - ProvenanceAssessed then AssistantsCompleted {ran: [trace], for: trace}, no proposal, no rights decision",
      [e["type"] for e in fc6.items] == ["ProvenanceAssessed", "AssistantsCompleted"] and done6["payload"]["ran"] == ["trace"] and done6["payload"]["for"] == "trace" and fc6.items[0]["payload"]["image_used"] is True)
host.TRACE_ENABLED = False
fc7 = FakeContainer(rows=_req_rows)
done7 = host.process(fc7, "T9", quiet=True)
check("v0.6 research asked again while Trace is off: the request is closed (AssistantsCompleted, nothing ran, a note) so it never waits for ever", [e["type"] for e in fc7.items] == ["AssistantsCompleted"] and done7["payload"]["ran"] == [] and "switched off" in done7["payload"]["note"])
host.TRACE_ENABLED = True
_orig = (host.run_trace, host.run_folio, host.run_loupe, host.run_cachet)
def _boom(*a, **k): raise ModuleNotFoundError("No module named 'trace_v0'")
host.run_trace = _boom                                                                        # the three others stand in for the real assistants (no model here)
host.run_folio = lambda c, ref, ev: {"id": f"{ref}:0003", "payload": {"proposal": {}, "data_quality_flags": []}}
host.run_loupe = lambda c, ref, ev, prop: {"type": "ProposalChecked", "id": f"{ref}:0004", "payload": {"verdict": "clear", "flags": [], "checked_seq": 3}}
host.run_cachet = lambda c, ref, ev: None
fc8 = FakeContainer(rows=list(_rows) + [{"objectId": "T9", "seq": 3, "type": "AssistantsRequested", "payload": {}}])
try:
    done8 = host.process(fc8, "T9", quiet=True); ok8 = done8["payload"].get("trace_error", "").startswith("ModuleNotFoundError") and "trace" not in done8["payload"]["ran"] and done8["type"] == "AssistantsCompleted"
except Exception as ex:
    ok8 = False; print("   ", type(ex).__name__, ex)
host.run_trace, host.run_folio, host.run_loupe, host.run_cachet = _orig; host.TRACE_ENABLED = False
check("v0.6.1 Trace failing (6 Oct: module missing from the image) does not take the pass down: AssistantsCompleted written with trace_error, Folio's answer stands", ok8)
_seen_q = {}
def _consult_spy(q, title=None): _seen_q.update(q=q, title=title); return {"candidates": [], "consulted": [{"source": "joconde", "status": "ok"}]}
_tr.assess({"title": "Le Radeau de la Méduse", "author": "Géricault Théodore"}, "a raft at sea", consult=_consult_spy, best_match=lambda t, a, c: None)
check("Trace v0.1: the national catalogue is searched on the title alone (the maker and the picture stay in the query, not in the title search)", _seen_q.get("title") == "Le Radeau de la Méduse" and "Géricault" in _seen_q.get("q", ""))
_ts.JocondeSource.transport = None

# ---------------------------------------------------------------- Z2 (8 Oct 2026 night): the ledger is append-only - every writer CREATES, none replaces
# The assistant identities move to a Cosmos custom role (create + read + query + change feed + metadata; no replace, upsert, delete) -
# infra/cosmos-append-only.ps1. This check pins the code side: no assistant or sequence module may call upsert_item, replace_item,
# delete_item or patch_item. (load_events.load() may upsert: it is Alex's own loading under his own role, not an assistant's.)
import re as _re
_writers = ["host.py", "folio_v0.py", "cachet_v0.py", "trace_v0.py", "licensing.py", os.path.join("..", "..", "functions", "function_app.py"),
            os.path.join("..", "..", "functions", "publishing.py")]
_bad = {}
for _w in _writers:
    _path = os.path.join(AGENTS, _w) if not os.path.isabs(_w) else _w
    if not os.path.exists(_path):
        continue
    _hits = _re.findall(r"\b(upsert_item|replace_item|delete_item|patch_item)\s*\(", open(_path, encoding="utf-8").read())
    if _hits:
        _bad[os.path.basename(_w)] = sorted(set(_hits))
check("Z2: no assistant or sequence writer replaces, upserts, patches or deletes a ledger document (create only)" + (f" - found {_bad}" if _bad else ""), not _bad)
_role = os.path.join(AGENTS, "..", "..", "infra", "cosmos-append-only-role.json")
if os.path.exists(_role):
    import json as _j2
    _acts = _j2.load(open(_role, encoding="utf-8"))["Permissions"][0]["DataActions"]
    check("Z2: the custom role grants create, read, query, change feed and metadata - and nothing that alters a document",
          any(a.endswith("/items/create") for a in _acts) and any(a.endswith("/items/read") for a in _acts) and any(a.endswith("/executeQuery") for a in _acts)
          and not any(a.endswith(("/items/replace", "/items/upsert", "/items/delete", "/items/*", "/containers/*")) for a in _acts))

# ---------------------------------------------------------------- v0.7.3: Folio's route in the host's own lines
# The live check reads the host log (the Workbench does not show a proposal's runtime): the start-up line names the route as
# folio_agent decides it, and each proposal's Folio line ends with the runtime its MetadataProposed event carries.
import importlib, io as _io, contextlib as _cl
import folio_agent as _fa
_saved_env = {k: os.environ.pop(k, None) for k in ("FOLIO_AGENT_NAME", "FOLIO_AGENT_ID")}
importlib.reload(_fa)
check("v0.7.3 start-up line: no agent setting on the host -> 'direct call'", host.cataloguing_route() == "direct call")
os.environ["FOLIO_AGENT_NAME"] = "Folio"; importlib.reload(_fa)
check("v0.7.3 start-up line: FOLIO_AGENT_NAME=Folio (register-agents.ps1 v2) -> 'hosted in the Foundry project (Folio)' - v0.7.2 read only FOLIO_AGENT_ID and said 'direct call'",
      host.cataloguing_route() == "hosted in the Foundry project (Folio)")
for _k, _v in _saved_env.items():
    os.environ.pop(_k, None)
    if _v is not None:
        os.environ[_k] = _v
importlib.reload(_fa)
_orig = (host.run_folio, host.run_loupe, host.run_cachet, host.TRACE_ENABLED)
host.run_loupe = lambda c, ref, ev, prop: {"type": "ProposalChecked", "id": f"{ref}:0004", "payload": {"verdict": "clear", "flags": [], "checked_seq": 3}}
host.run_cachet = lambda c, ref, ev: None
host.TRACE_ENABLED = False
def _folio_line(runtime):
    payload = {"proposal": {}, "data_quality_flags": []}
    if runtime:
        payload["runtime"] = runtime
    host.run_folio = lambda c, ref, ev: {"id": f"{ref}:0003", "payload": payload}
    buf = _io.StringIO()
    with _cl.redirect_stdout(buf):
        host.process(FakeContainer(rows=list(_rows) + [{"objectId": "T9", "seq": 3, "type": "AssistantsRequested", "payload": {}}]), "T9")
    return next((l for l in buf.getvalue().splitlines() if l.lstrip().startswith("Folio ")), "")
check("v0.7.3 a proposal by the agent: its Folio log line ends 'runtime foundry-agent:Folio' (register-agents.ps1 -Runtime reads it)",
      _folio_line("foundry-agent:Folio").rstrip().endswith("· runtime foundry-agent:Folio"))
check("v0.7.3 a proposal with no runtime recorded: the line says 'runtime direct' (the event writer's own default)",
      _folio_line(None).rstrip().endswith("· runtime direct"))
host.run_folio, host.run_loupe, host.run_cachet, host.TRACE_ENABLED = _orig


# ---------------------------------------------------------------- v0.7.4 (16 Oct 2026): request traces (decision 9i, option b; app_telemetry.py)
# Per assistant run: its name, its outcome (ok, error, skipped), its duration and Loupe's verdict - nothing else; OFF unless the connection
# string is set. What the host WOULD hand to OpenTelemetry is read through app_telemetry.capture() (the module's own output; no library here).
import app_telemetry as _tel
_tel_env = os.environ.pop("APPLICATIONINSIGHTS_CONNECTION_STRING", None)
check('v0.7.6 HOST_VERSION is host-v0.7.6 - or a later host that keeps its line',
      host.HOST_VERSION.startswith("host-v0.7.6-") or (host.HOST_VERSION.startswith("host-v0.8.") and '# v0.7.6 line kept: HOST_VERSION = "host-v0.7.6-2026-10-16"' in open(host.__file__, encoding="utf-8").read()))
check("v0.7.4 the host uses the shared module, and with no connection string it is off ('off (no connection string)')",
      host.telemetry is _tel and _tel.enabled() is False and _tel.start("agent-host", host.HOST_VERSION) == "off (no connection string)")
_orig = (host.run_trace, host.run_folio, host.run_loupe, host.run_cachet, host.TRACE_ENABLED)
host.run_folio = lambda c, ref, ev: {"id": f"{ref}:0003", "payload": {"proposal": {}, "data_quality_flags": []}}
host.run_loupe = lambda c, ref, ev, prop: {"type": "ProposalChecked", "id": f"{ref}:0004", "payload": {"verdict": "needs_attention", "flags": [{"code": "no_source", "field": "title_display", "fr": "« La Vache » proposé sans champ source"}], "checked_seq": 3}}
host.run_cachet = lambda c, ref, ev: None                                          # a person's rights decision stands -> nothing re-decided
def _boom(*a, **k): raise ModuleNotFoundError("No module named 'trace_v0' (La Vache qui s'abreuve, T9)")
host.run_trace = _boom
host.TRACE_ENABLED = True
_rows9 = list(_rows) + [{"objectId": "T9", "seq": 3, "type": "AssistantsRequested", "payload": {}}]
_sink = []; _tel.capture(_sink)
_stats0 = dict(_tel.status())
try:
    _done9 = host.process(FakeContainer(rows=_rows9), "T9", quiet=True)
finally:
    _tel.capture(None)
check("v0.7.4 one pass -> four runs traced in order: Folio ok, Loupe ok with its verdict, Cachet skipped (a person's decision stands), Trace error - and the pass completes as in v0.6.1",
      [(r["name"], r["attributes"]) for r in _sink] == [("Folio", {"assistant.name": "Folio", "assistant.outcome": "ok"}),
                                                        ("Loupe", {"assistant.name": "Loupe", "assistant.outcome": "ok", "loupe.verdict": "needs_attention"}),
                                                        ("Cachet", {"assistant.name": "Cachet", "assistant.outcome": "skipped"}),
                                                        ("Trace", {"assistant.name": "Trace", "assistant.outcome": "error"})]
      and _done9["type"] == "AssistantsCompleted" and _done9["payload"].get("trace_error", "").startswith("ModuleNotFoundError"))
check("v0.7.4 each run's duration is its own (>= 0, under a second with the stand-ins); a Trace error is marked an error, the others are not",
      all(0 <= r["duration_ns"] < 1_000_000_000 for r in _sink) and [r["error"] for r in _sink] == [False, False, False, True])
_blob = repr(_sink)
check("v0.7.4 nothing traced carries the object's reference, its title, Loupe's flag text or the error's message",
      not [w for w in ("T9", "Vache", "abreuve", "trace_v0", "ModuleNotFoundError", "proposé", "no_source") if w in _blob])
host.run_folio = lambda c, ref, ev: (_ for _ in ()).throw(RuntimeError("model unavailable for T9"))
_sink = []; _tel.capture(_sink)
try:
    host.process(FakeContainer(rows=_rows9), "T9", quiet=True); _raised = None
except RuntimeError as ex:
    _raised = str(ex)
finally:
    _tel.capture(None)
check("v0.7.4 Folio failing: traced as 'error', the exception goes on exactly as before (the listener prints it) and nothing else runs",
      _raised == "model unavailable for T9" and [(r["name"], r["attributes"]["assistant.outcome"]) for r in _sink] == [("Folio", "error")])
host.run_cachet = lambda c, ref, ev: {"id": f"{ref}:0005", "type": "RightsDetermined", "payload": {"rights_status": "PUBLIC_DOMAIN", "rule": "R1"}}
_sink = []; _tel.capture(_sink)
try:
    host.process(FakeContainer(rows=list(_rows) + [{"objectId": "T9", "seq": 3, "type": "AssistantsRequested", "payload": {"for": "cachet"}}]), "T9", quiet=True)
finally:
    _tel.capture(None)
check("v0.7.4 a consent recorded ({for: cachet}): the rights rule alone -> one run traced, Cachet ok",
      [(r["name"], r["attributes"]) for r in _sink] == [("Cachet", {"assistant.name": "Cachet", "assistant.outcome": "ok"})])
host.run_folio = lambda c, ref, ev: {"id": f"{ref}:0003", "payload": {"proposal": {}, "data_quality_flags": []}}
host.run_trace = lambda c, ref, ev, prop=None: None
host.TRACE_ENABLED = False
_buf = _io.StringIO()
with _cl.redirect_stdout(_buf):
    _done_off = host.process(FakeContainer(rows=_rows9), "T9")
check("v0.7.4 telemetry off (no connection string, nothing capturing): the pass is v0.7.3's - same events, same lines - and the module counts nothing",
      _done_off["payload"]["ran"] == ["folio", "loupe", "cachet"] and "Folio " in _buf.getvalue() and dict(_tel.status()) == _stats0)
_mod = host.telemetry; host.telemetry = None
try:
    _done_none = host.process(FakeContainer(rows=_rows9), "T9", quiet=True); _ok_none = _done_none["type"] == "AssistantsCompleted"
except Exception as ex:
    _ok_none = False; print("   ", type(ex).__name__, ex)
host.telemetry = _mod
check("v0.7.4 an image without app_telemetry.py: the host runs exactly as v0.7.3 (the import is optional)", _ok_none)
_src = open(host.__file__, encoding="utf-8").read()
check("v0.7.4 the start-up line ends with the telemetry state, from app_telemetry.start('agent-host', HOST_VERSION) - register-agents.ps1 still finds 'cataloguing agent' in it",
      'traces = telemetry.start("agent-host", HOST_VERSION)' in _src and 'cataloguing agent {cataloguing_route()} · telemetry {traces}"' in _src)
_df = os.path.join(AGENTS, "Dockerfile")
check("v0.7.4 the host image carries app_telemetry.py (src/agents/Dockerfile copies it beside host.py - the 6 Oct lesson: a module left out crashed the host)",
      not os.path.exists(_df) or "src/agents/app_telemetry.py" in open(_df, encoding="utf-8").read())
host.run_trace, host.run_folio, host.run_loupe, host.run_cachet, host.TRACE_ENABLED = _orig
if _tel_env is not None:
    os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"] = _tel_env

print(f"\n{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
