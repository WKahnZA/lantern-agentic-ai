"""Offline tests for the publishing sequence's rules (src/functions/publishing.py) - no Azure, no Durable runtime.
Run: python src/functions/tests/test_publishing.py

Pins the museum's rule (ADR-013): nothing public without a curator's signature, a clearing rights decision, no open provenance
flag, no open content flag, the object in the collection; the sequence re-publishes after a correction and withdraws when the
rule stops holding; the public copy carries only the validated record.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); FUNCS = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(FUNCS))
os.environ.pop("REPO_ROOT", None)   # G-36 (16 Oct 2026): this file's own repo, never a machine setting (another tree stopped it after 26 checks)
REPO = os.environ.get("REPO_ROOT", REPO)
sys.path.insert(0, FUNCS); sys.path.insert(0, os.path.join(REPO, "data"))
import publishing as P  # noqa: E402

failures = []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond: failures.append(name)

PERSON = {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay"}
AGENT = {"type": "agent", "id": "cachet", "display": "Cachet"}
def ev(seq, etype, payload=None, actor=None):
    return {"objectId": "X1", "seq": seq, "type": etype, "ts": f"2026-10-03T10:{seq:02d}:00Z", "actor": actor or PERSON, "payload": payload or {}}

base = [ev(1, "ObjectRegistered", {"inventory": "RF 1", "museum": "MNAR", "source_museum": "musée Condé"}),
        ev(2, "MetadataImported", {"record": {"title": "Lion au serpent", "author": "BARYE Antoine-Louis (1795-1875)", "date": "1835", "domain": "sculpture", "group": "sculpture", "pop_url": "https://pop/x"}, "scope": "public", "provenance_watch": [], "source_museum": "musée Condé", "source_record": "https://pop/x"}),
        ev(3, "RightsSeeded", {"rights_hint": "PUBLIC_DOMAIN"})]
rights_ok = ev(5, "RightsDetermined", {"rights_status": "PUBLIC_DOMAIN", "rule": "R4", "metadata_licence_code": "TEXT_PUBLISHABLE", "media_licence_code": "MEDIA_SEPARATE"}, AGENT)
rights_blocked = ev(5, "RightsDetermined", {"rights_status": "BLOCKED_DEPOT", "rule": "R1", "metadata_licence_code": "TEXT_BLOCKED", "media_licence_code": "MEDIA_BLOCKED"}, AGENT)
validated = ev(6, "RecordValidated", {"decision": "accepted_as_is", "record_after": {"title": "Lion au serpent", "author": "BARYE Antoine-Louis (1795-1875)", "date": "1835", "domain": "sculpture", "description": "Bronze."}})

# 1 the gate
g = P.gate(base)
check("gate: nothing validated → blocked (no signature, no rights)", not g["ready"] and "no_curator_signature" in g["blocked_by"] and "no_rights_decision" in g["blocked_by"])
check("gate: validated + public domain → ready", P.gate(base + [rights_ok, validated])["ready"])
check("gate: validated + deposit (text blocked) → blocked", "rights_BLOCKED_DEPOT" in P.gate(base + [rights_blocked, validated])["blocked_by"])
g = P.gate(base + [rights_ok])
check("gate: rights clear but no curator's signature → blocked", not g["ready"] and g["blocked_by"] == ["no_curator_signature"])
watch_base = [base[0], {**base[1], "payload": {**base[1]["payload"], "provenance_watch": ["saisie"]}}, base[2]]
check("gate: a watch term unread blocks; read with no objection clears; a person's flag blocks",
      "provenance_unread" in P.gate(watch_base + [rights_ok, validated])["blocked_by"]
      and P.gate(watch_base + [rights_ok, validated, ev(7, "ProvenanceReviewed", {"outcome": "no_objection"})])["ready"]
      and "provenance_flagged" in P.gate(watch_base + [rights_ok, validated, ev(7, "ProvenanceReviewed", {"outcome": "flagged", "note": "x"})])["blocked_by"])
trace_watch = ev(8, "ProvenanceAssessed", {"chain": [{"text": "saisie 1941", "watch": ["saisie"]}], "gaps": [], "watch": ["saisie"], "grade": "incomplet"})
trace_gap = ev(8, "ProvenanceAssessed", {"chain": [], "gaps": [{"from": 1930, "to": 1960, "years": 30, "touches_1933_1945": True}], "watch": [], "grade": "incomplet"})
trace_clean = ev(8, "ProvenanceAssessed", {"chain": [{"text": "achat 1952", "watch": []}], "gaps": [], "watch": [], "grade": "assuré"})
check("gate v0.1.3: Trace's watch term blocks until read; a gap touching 1933-1945 blocks the same way; a clean chain blocks nothing",
      "provenance_unread" in P.gate(base + [rights_ok, validated, trace_watch])["blocked_by"]
      and "provenance_unread" in P.gate(base + [rights_ok, validated, trace_gap])["blocked_by"]
      and P.gate(base + [rights_ok, validated, trace_clean])["ready"])
check("gate v0.1.3: a reading OLDER than the assessment that raised the watch does not count; a reading after it clears",
      "provenance_unread" in P.gate(base + [rights_ok, validated, ev(7, "ProvenanceReviewed", {"outcome": "no_objection"}), trace_watch])["blocked_by"]
      and P.gate(base + [rights_ok, validated, trace_watch, ev(9, "ProvenanceReviewed", {"outcome": "no_objection"})])["ready"])
check("decide v0.1.3: Trace raises a watch on a PUBLISHED object -> withdraw until a person has read it; read -> publish again",
      P.decide(base + [rights_ok, validated, ev(7, "Published", {"public_doc_id": "x"}), trace_watch])["action"] == "withdraw"
      and P.decide(base + [rights_ok, validated, ev(7, "Published", {"public_doc_id": "x"}), trace_watch, ev(9, "Unpublished", {}), ev(10, "ProvenanceReviewed", {"outcome": "no_objection"})])["action"] == "publish")
check("gate: content flagged blocks until cleared", "content_flagged" in P.gate(base + [rights_ok, validated, ev(7, "ContentFlagged", {"categories": ["hate"]})])["blocked_by"]
      and P.gate(base + [rights_ok, validated, ev(7, "ContentFlagged", {}), ev(8, "ContentCleared", {})])["ready"])
check("gate: object left the collection blocks; stolen + keep public does not", "left_collection_DESTROYED" in P.gate(base + [rights_ok, validated, ev(7, "ObjectStatusChanged", {"collection_status": "DESTROYED", "reason": "x"})])["blocked_by"]
      and P.gate(base + [rights_ok, validated, ev(7, "ObjectStatusChanged", {"collection_status": "STOLEN", "keep_public": True, "reason": "x"})])["ready"])
check("gate: v0 rights event without licence codes → by status", P.text_publishable({"payload": {"rights_status": "PUBLIC_DOMAIN"}}) and not P.text_publishable({"payload": {"rights_status": "UNDETERMINED"}}))
check("gate: a person's Withdrawn after publication blocks", "withdrawn_by_person" in P.gate(base + [rights_ok, validated, ev(7, "Published", {}), ev(8, "Withdrawn", {"reason": "x"})])["blocked_by"])

# 2 the decisions
check("decide: ready and not public → publish", P.decide(base + [rights_ok, validated])["action"] == "publish")
pub = ev(7, "Published", {"public_doc_id": "X1", "doc_schema": P.DOC_SCHEMA}, P.SAGA_ACTOR)      # a copy written under the current schema (v0.1.9: one without doc_schema is schema 1 and is republished)
check("decide: public and unchanged → nothing", P.decide(base + [rights_ok, validated, pub])["action"] == "nothing")
corr = ev(8, "RecordValidated", {"decision": "correction", "reason": "date", "record_after": {"title": "Lion au serpent", "author": "BARYE Antoine-Louis (1795-1875)", "date": "vers 1835", "domain": "sculpture"}})
check("decide: a correction after publication → republish", P.decide(base + [rights_ok, validated, pub, corr])["action"] == "republish")
check("decide: rights revoked after publication → withdraw", P.decide(base + [rights_ok, validated, pub, ev(8, "RightsRevoked", {"reason": "depositor"})])["action"] == "withdraw")
check("decide: officer overrides to deposit after publication → withdraw", P.decide(base + [rights_ok, validated, pub, {**rights_blocked, "seq": 8, "actor": PERSON}])["action"] == "withdraw")
check("decide: object destroyed after publication → withdraw; stolen+keep public → republish (v0.1.7: the public copy follows a status that keeps it public)",
      P.decide(base + [rights_ok, validated, pub, ev(8, "ObjectStatusChanged", {"collection_status": "DESTROYED", "reason": "x"})])["action"] == "withdraw"
      and P.decide(base + [rights_ok, validated, pub, ev(8, "ObjectStatusChanged", {"collection_status": "STOLEN", "keep_public": True, "reason": "x"})])["action"] == "republish")
# v0.1.7 (7 Oct) - a loan is a status, not a disappearance: the record stays public, the copy is republished, and it says where the work is
loan = ev(8, "ObjectStatusChanged", {"collection_status": "ON_LOAN", "keep_public": True, "reason": "loan", "borrower": "Rijksmuseum", "venue": "Rijksmuseum", "city": "Amsterdam", "country": "Pays-Bas", "loan_from": "2026-11-02", "until": "2027-02-14", "agreement": "PRT-2026-014"})
d_loan = P.decide(base + [rights_ok, validated, pub, loan])
check("loan v0.1.7: on loan with keep_public → republish, the gate still ready", d_loan["action"] == "republish" and d_loan["ready"] and d_loan["status_seq"] == 8)
rec_loan = P.current_record(base + [rights_ok, validated, pub, loan])
check("loan v0.1.7: the public record's location says on loan, where and until when; the home location is kept beside it",
      "en prêt" in rec_loan["location"] and "Amsterdam" in rec_loan["location"] and "2027-02-14" in rec_loan["location"] and rec_loan.get("on_loan", {}).get("borrower") == "Rijksmuseum" and "location_home" in rec_loan)
pub2 = ev(9, "Published", {"public_doc_id": "X1", "doc_schema": P.DOC_SCHEMA}, P.SAGA_ACTOR)
check("loan v0.1.7: once republished, nothing more until the next change", P.decide(base + [rights_ok, validated, pub, loan, pub2])["action"] == "nothing")
back = ev(10, "ObjectStatusChanged", {"collection_status": "IN_COLLECTION", "keep_public": True, "reason": "returned", "previous_status": "ON_LOAN"})
d_back = P.decide(base + [rights_ok, validated, pub, loan, pub2, back])
rec_back = P.current_record(base + [rights_ok, validated, pub, loan, pub2, back])
check("loan v0.1.7: the return republishes again and the location is the home one, no loan note", d_back["action"] == "republish" and "en prêt" not in str(rec_back.get("location")) and "on_loan" not in rec_back)
check("loan v0.1.7: a status change on an UNPUBLISHED object changes nothing for the sequence (not public → blocked or publish as before)",
      P.decide(base + [rights_ok, loan])["action"] == "nothing")
check("decide: withdrawn then nothing more → nothing (not public, blocked)", P.decide(base + [rights_ok, validated, pub, ev(8, "RightsRevoked", {}), ev(9, "Unpublished", {}, P.SAGA_ACTOR)])["action"] == "nothing")
check("decide: blocked and never public → nothing, with the reason", P.decide(base + [rights_blocked, validated])["why"].startswith("blocked: rights_BLOCKED_DEPOT"))
check("decide: the dog (two-line record, UNDETERMINED R6, validated by Margaux) → blocked, not published",
      P.decide(base + [ev(5, "RightsDetermined", {"rights_status": "UNDETERMINED", "rule": "R6", "metadata_licence_code": "TEXT_BLOCKED"}, AGENT), validated])["action"] == "nothing")

# 3 the public copy
sys.path.insert(0, os.path.join(REPO, "data"))
from public_doc import record_to_doc  # noqa: E402  - the builder the sequence SHIPS (6 Oct 2026; it used to test the data/ one while the function carried a stale copy)
from create_indexes import record_to_doc as canonical_record_to_doc  # noqa: E402
doc = P.public_document("X1", base + [rights_ok, validated, ev(4, "MetadataProposed", {"proposal": {"description": {"value": "INVENTED STORY"}}}, {"type": "agent", "id": "folio"})], record_to_doc, "pub-test")
check("public copy: the validated record, the clearing status, scope PUBLIC, corpus version", doc["title"] == "Lion au serpent" and doc["rights_status"] == "PUBLIC_DOMAIN" and doc["scope"] == "PUBLIC" and doc["corpus_version"] == "pub-test" and doc["objectId"] == "X1" and doc["id"] == "X1")
check("public copy: NEVER a proposal's text, only validated content", "INVENTED STORY" not in doc["content"] and "Bronze." in doc["content"])
check("public copy: the real holder travels in source_museum, the body names MNAR", doc["source_museum"] == "musée Condé" and "Musée National des Arts Réunis" in doc["content"] and "Condé" not in doc["content"])
check("public copy: the photograph is not public without its own clearing", doc["has_image"] is False)
corr_doc = P.public_document("X1", base + [rights_ok, validated, pub, corr], record_to_doc, "pub-test")
check("public copy after a correction: the corrected record", corr_doc["date"] == "vers 1835")
check("payloads: Published / Unpublished carry the saga version, the instance and the reasons",
      P.published_payload("X1", {"validated_seq": 6, "rights_seq": 5, "action": "publish"}, doc, "iid", "t")["saga"] == P.SAGA_VERSION
      and P.unpublished_payload("X1", {"why": "rights_revoked", "blocked_by": ["rights_revoked"]}, "X1", "iid", "t")["blocked_by"] == ["rights_revoked"])
check("the sequence's actor is a system, never a person or an assistant", P.SAGA_ACTOR["type"] == "system")

check("public copy: an intake inventory number with dots gets a key-safe id, objectId keeps the real reference",
      P.safe_key("MNAR-2026.10.2") == "MNAR-2026_10_2" and P.safe_key("M1111160005414") == "M1111160005414" and P.safe_key("RF 1234/5") == "RF_1234_5"
      and P.public_document("MNAR-2026.10.2", base + [rights_ok, validated], record_to_doc, "pub-test")["id"] == "MNAR-2026_10_2"
      and P.public_document("MNAR-2026.10.2", base + [rights_ok, validated], record_to_doc, "pub-test")["objectId"] == "MNAR-2026.10.2")

# ---- v0.1.4 (5 Oct night): practical information through the same gate
info_evs = [ev(1, "ObjectRegistered", {"inventory": "INFO-0001", "museum": "MNAR", "record_type": "info", "category": "hours", "isSynthetic": True}),
            ev(2, "MetadataImported", {"record": {"inventory": "INFO-0001", "ref": "INFO-0001", "record_type": "info", "category": "hours", "title": "Horaires d'ouverture", "author": "MNAR — Service des publics (fictional)", "date": "2026-09-29", "description": "Le musée est ouvert tous les jours sauf le mardi, de 10 h à 18 h.", "description_en": "The museum is open every day except Tuesday, 10:00 to 18:00.", "valid_to": "2026-11-12", "domain": "information pratique", "group": "info"}, "scope": "PUBLIC-CANDIDATE", "record_type": "info", "isSynthetic": True}),
            ev(3, "RightsDetermined", {"rights_status": "LICENSED_PUBLIC", "rule": "R0", "metadata_licence_code": "TEXT_PUBLISHABLE", "media_licence_code": "MEDIA_NONE", "needs_human": False}, actor={"type": "agent", "id": "cachet"}),
            ev(4, "RecordValidated", {"proposal_seq": None, "decision": "validated_as_imported", "record_after": {"inventory": "INFO-0001", "ref": "INFO-0001", "record_type": "info", "category": "hours", "title": "Horaires d'ouverture", "author": "MNAR — Service des publics (fictional)", "date": "2026-09-29", "description": "Le musée est ouvert tous les jours sauf le mardi, de 10 h à 18 h.", "description_en": "The museum is open every day except Tuesday, 10:00 to 18:00.", "valid_to": "2026-11-12", "domain": "information pratique", "group": "info"}}, actor={"type": "person", "id": "margaux@demo"})]
check("v0.1.4 gate: practical information validated as written + LICENSED_PUBLIC (R0) -> ready; without the validation -> blocked", P.gate(info_evs)["ready"] and "no_curator_signature" in P.gate(info_evs[:3])["blocked_by"])
check("v0.1.4 decide: publish", P.decide(info_evs)["action"] == "publish")
doc_info = P.public_document("INFO-0001", info_evs, record_to_doc, "test")
check("v0.1.4 public copy of an information entry: record_type info, its category, the expiry as a date-time, both texts in the content, scope PUBLIC, LICENSED_PUBLIC",
      doc_info["record_type"] == "info" and doc_info["category"] == "hours" and doc_info["valid_to"] == "2026-11-12T23:59:59Z" and "ouvert tous les jours" in doc_info["content"] and "open every day" in doc_info["content"] and doc_info["scope"] == "PUBLIC" and doc_info["rights_status"] == "LICENSED_PUBLIC")
check("v0.1.4 an object's public copy carries record_type object and no expiry", doc["record_type"] == "object" and doc["valid_to"] is None)

# 6 Oct 2026 - the two builders must never drift again: same output, field by field, for an object and for an information entry
_obj = {"ref": "RF 1", "title": "Lion au serpent", "author": "BARYE Antoine-Louis (1795-1875)", "date": "1835", "domain": "sculpture", "group": "sculpture",
        "technique": "bronze", "description": "Bronze.", "museum_name": "musée Condé", "pop_url": "https://www.pop.culture.gouv.fr/notice/joconde/RF1", "has_image": True}
_inf = {"ref": "INFO-0001", "record_type": "info", "category": "hours", "title": "Horaires d'ouverture", "description": "Le musée est ouvert tous les jours sauf le mardi.",
        "description_en": "The museum is open every day except Tuesday.", "valid_to": "2026-11-12", "domain": "information pratique", "group": "info"}
_a, _b = record_to_doc(_obj, "PUBLIC", False, "test"), canonical_record_to_doc(_obj, "PUBLIC", False, "test")
_c, _d = record_to_doc(_inf, "PUBLIC", False, "test"), canonical_record_to_doc(_inf, "PUBLIC", False, "test")
_diff = sorted(k for k in set(_a) | set(_b) if _a.get(k) != _b.get(k)) + sorted(k for k in set(_c) | set(_d) if _c.get(k) != _d.get(k))
check(f"one schema: the sequence's builder (src/functions/public_doc.py) and data/create_indexes.record_to_doc agree field by field for an object and an information entry{' - DRIFT: ' + ', '.join(_diff) if _diff else ''}",
      not _diff and set(_a) == set(_b) and "record_type" in _a and "valid_to" in _a)
check("one schema: the sequence's public copy of an information entry carries record_type · category · valid_to and the English text (the 6 Oct fault)",
      _c["record_type"] == "info" and _c["category"] == "hours" and _c["valid_to"] == "2026-11-12T23:59:59Z" and "open every day" in _c["content"])

# v0.1.6 - the timer's candidates (INFO-0024 starved for two hours on 6 Oct 2026 behind 25 blocked entries)
def row(o, t, seq, ts): return {"objectId": o, "type": t, "seq": seq, "ts": ts}
rows = [row(f"INFO-{i:04d}", "RightsDetermined", 3, "2026-10-06T10:00:00Z") for i in range(1, 26)]            # 25 entries, rights decided, never validated
rows += [row("INFO-0024", "RecordValidated", 6, "2026-10-06T14:23:00Z"), row("INFO-0001", "RecordValidated", 6, "2026-10-06T12:10:00Z"), {**row("INFO-0001", "Published", 7, "2026-10-06T12:11:00Z"), "doc_schema": P.DOC_SCHEMA}]
rows += [row("X1", "RecordValidated", 6, "2026-10-03T10:06:00Z"), {**row("X1", "Published", 7, "2026-10-03T10:07:00Z"), "doc_schema": P.DOC_SCHEMA}, row("X1", "ProvenanceReviewed", 8, "2026-10-04T09:00:00Z")]
rows += [row("B1", "RightsDetermined", 3, "2026-10-01T09:00:00Z"), row("B1", "PublicationBlocked", 4, "2026-10-01T09:01:00Z")]
c = P.fold_candidates(rows)
check("candidates v0.1.6: the newest decision comes FIRST (INFO-0024 at 14:23 before 24 older blocked entries); an object the sequence has answered (Published / PublicationBlocked) is not a candidate",
      c[0]["ref"] == "INFO-0024" and c[0]["seq"] == 6 and "INFO-0001" not in [x["ref"] for x in c] and "B1" not in [x["ref"] for x in c] and len(c) == 25)
check("candidates v0.1.6: a decision newer than the public copy (a provenance reading after publication) is a candidate again", {"ref": "X1", "seq": 8} in c)
bp = P.blocked_payload("INFO-0005", {"action": "nothing", "why": "blocked: no_curator_signature", "blocked_by": ["no_curator_signature"], "validated_seq": 0, "rights_seq": 3, "is_public": False}, "pub-INFO-0005-3", "2026-10-06T14:40:00Z")
check("PublicationBlocked v0.1.6: carries what blocks, the decision's sequence numbers, the saga version and a note in both languages; the gate ignores it (is_public unchanged)",
      bp["blocked_by"] == ["no_curator_signature"] and bp["saga"] == P.SAGA_VERSION and bp["note"]["en"] and bp["note"]["fr"]
      and not P.gate(base + [rights_blocked, validated, ev(7, "PublicationBlocked", bp, {"type": "system", "id": "saga"})])["is_public"])

check("loan v0.1.7: the public document built from a work on loan carries the loan location (what the guide reads)",
      "Amsterdam" in str(P.public_document("RF1", base + [rights_ok, validated, pub, loan], record_to_doc).get("location") or "") or "Amsterdam" in str(P.public_document("RF1", base + [rights_ok, validated, pub, loan], record_to_doc).get("content") or ""))

# v0.1.8 (8 Oct 2026) - the public copy says whether the visitor may download the photograph free of charge (image_open)
media_open = ev(9, "MediaAttached", {"licence": "CC0", "credit": None, "source": "images_open_licence.json", "existing_image": True}, {"type": "system", "id": "loader"})
media_plain = ev(9, "MediaAttached", {"existing_image": True}, PERSON)
rights_cleared = ev(5, "RightsDetermined", {"rights_status": "PUBLIC_DOMAIN", "rule": "R4", "metadata_licence_code": "TEXT_PUBLISHABLE", "media_licence_code": "MEDIA_SEPARATE", "media_cleared": True}, AGENT)
rights_copyright = ev(5, "RightsDetermined", {"rights_status": "IN_COPYRIGHT", "rule": "R3", "metadata_licence_code": "TEXT_PUBLISHABLE", "media_licence_code": "MEDIA_SEPARATE"}, AGENT)
d_open = P.public_document("X1", base + [rights_ok, validated, pub, media_open], record_to_doc, "pub-test")
d_none = P.public_document("X1", base + [rights_ok, validated, pub], record_to_doc, "pub-test")
d_plain = P.public_document("X1", base + [rights_ok, validated, pub, media_plain], record_to_doc, "pub-test")
d_cleared = P.public_document("X1", base + [rights_cleared, validated, pub, media_plain], record_to_doc, "pub-test")
d_copyright = P.public_document("X1", base + [rights_copyright, validated, pub, media_open], record_to_doc, "pub-test")
check("image_open v0.1.8: a public-domain work with a photograph under an open licence -> the public copy says the image is free (and has_image)",
      d_open["image_open"] is True and d_open["has_image"] is True)
check("image_open v0.1.8: no photograph, or a photograph without a licence, or an in-copyright work with an open photograph -> not free; the museum's own cleared photograph -> free",
      d_none["image_open"] is False and d_plain["image_open"] is False and d_plain["has_image"] is False and d_copyright["image_open"] is False and d_cleared["image_open"] is True and d_cleared["has_image"] is True)
check("image_open v0.1.8: both builders carry the field (one schema)", "image_open" in record_to_doc(_obj, "PUBLIC", False, "test") and "image_open" in canonical_record_to_doc(_obj, "PUBLIC", False, "test"))
check("republish v0.1.8: a photograph licence attached AFTER the public copy republishes it; one attached before it does not",
      P.decide(base + [rights_ok, validated, pub, media_open])["action"] == "republish"
      and P.decide(base + [rights_ok, validated, {**media_open, "seq": 4}, pub])["action"] == "nothing"
      and P.decide(base + [rights_ok, validated, pub, media_plain])["action"] == "nothing")
check("candidates v0.1.8: a MediaAttached newer than the sequence's last word makes the object a candidate again",
      {"ref": "X1", "seq": 9} in P.fold_candidates([row("X1", "RecordValidated", 6, "2026-10-03T10:06:00Z"), {**row("X1", "Published", 7, "2026-10-03T10:07:00Z"), "doc_schema": P.DOC_SCHEMA}, row("X1", "MediaAttached", 9, "2026-10-08T09:00:00Z")]))
# the sequence's photograph rule and the licence rules' must never disagree (src/agents/licensing.py)
sys.path.insert(0, os.path.join(REPO, "src", "agents"))
try:
    import licensing as L
    _agree = True
    for rp in (None, {}, {"rights_status": "PUBLIC_DOMAIN", "media_licence_code": "MEDIA_SEPARATE"}, {"rights_status": "PUBLIC_DOMAIN", "media_licence_code": "MEDIA_SEPARATE", "media_cleared": True},
               {"rights_status": "IN_COPYRIGHT", "media_licence_code": "MEDIA_BLOCKED", "media_cleared": True}):
        for open_ in (False, True):
            evs_ = base + ([media_open] if open_ else [])
            rd_ = {"payload": rp} if rp is not None else None
            _agree = _agree and (P.photograph_open(evs_, rd_) == L.photograph_open(rp or {}, open_))
    check("one rule: publishing.photograph_open and licensing.photograph_open agree on every case (open licence x rights decision)", _agree)
except ImportError:
    print("skip licensing agreement check (src/agents/licensing.py not on this machine)")


# v0.1.9 (8 Oct 2026) - the inventory number on the public copy; a copy written under an older schema is republished by itself
d_inv = P.public_document("X1", base + [rights_ok, validated], record_to_doc, "pub-test")
check("inventory v0.1.9: the public copy carries the registration's inventory number, in its own field and inside the searchable text in both languages",
      d_inv["inventory"] == "RF 1" and "N° d'inventaire : RF 1" in d_inv["content"] and "Inventory number: RF 1" in d_inv["content"])
pub_old = ev(7, "Published", {"public_doc_id": "X1", "saga": "publish-saga-v0.1.7-2026-10-07"}, P.SAGA_ACTOR)                      # no doc_schema = schema 1
pub_new = ev(7, "Published", {"public_doc_id": "X1", "doc_schema": P.DOC_SCHEMA}, P.SAGA_ACTOR)
check("schema v0.1.9: a public copy written before the schema change is republished; one written under the current schema is left alone",
      P.decide(base + [rights_ok, validated, pub_old])["action"] == "republish" and "schema 1" in P.decide(base + [rights_ok, validated, pub_old])["why"]
      and P.decide(base + [rights_ok, validated, pub_new])["action"] == "nothing")
check("schema v0.1.9: the Published payload records the schema it wrote", P.published_payload("X1", {"action": "publish"}, {"id": "X1"}, "i", "t")["doc_schema"] == P.DOC_SCHEMA)
rows_s = [row("X1", "RecordValidated", 6, "2026-10-03T10:06:00Z"), {**row("X1", "Published", 7, "2026-10-03T10:07:00Z")},                      # old schema (no doc_schema)
          row("Y1", "RecordValidated", 6, "2026-10-03T10:06:00Z"), {**row("Y1", "Published", 7, "2026-10-03T10:07:00Z"), "doc_schema": P.DOC_SCHEMA},   # current
          row("Z1", "RecordValidated", 9, "2026-10-08T10:06:00Z"), row("Z1", "Published", 7, "2026-10-03T10:07:00Z")]                         # a fresh decision
c_s = P.fold_candidates(rows_s)
check("candidates v0.1.9: a fresh decision comes first, then the copies written under an older schema; a current copy is not a candidate "
      "[v0.1.17: rewritten on purpose - an older-schema copy is offered as a rewrite even when a fresh decision waits (Z1 both ways): a decision "
      "answered with nothing writes no event, which kept such copies old for ever (MNAR-2026.10.2, 19-20 Oct)]",
      [(c["ref"], bool(c.get("rewrite"))) for c in c_s] == [("Z1", False), ("X1", True), ("Z1", True)])


# v0.1.10 (12 Oct night, found writing ADR-004): a decision that lands while a run is in flight is older than the run's own event, so the
# timer never offers the object again. The run therefore reads the decision once more after acting - these checks pin what that re-read sees.
SAGA = {"type": "system", "id": "publish-saga", "display": "Publishing sequence"}
def at(e, seq, actor=None): return {**e, "seq": seq, "ts": f"2026-10-03T10:{seq:02d}:00Z", **({"actor": actor} if actor else {})}
d_pub = P.decide(base + [rights_ok, validated])
published = {"objectId": "X1", "seq": 9, "type": "Published", "ts": "2026-10-03T10:09:00Z", "actor": SAGA,
             "payload": P.published_payload("X1", d_pub, {"id": "X1", "corpus_version": "c", "rights_status": "PUBLIC_DOMAIN"}, "pub-X1-6", "t")}
race = base + [rights_ok, validated, at(rights_blocked, 8, PERSON), published]
rows = [{"objectId": e["objectId"], "type": e["type"], "seq": e["seq"], "ts": e["ts"], "doc_schema": (e.get("payload") or {}).get("doc_schema")} for e in race]
check("v0.1.10 the race: a rights block lands while a publication is in flight - the re-read after Published says WITHDRAW, though the timer no longer offers the object",
      d_pub["action"] == "publish" and P.decide(race)["action"] == "withdraw" and "X1" not in [c["ref"] for c in P.fold_candidates(rows)])
unpublished = {"objectId": "X1", "seq": 11, "type": "Unpublished", "ts": "2026-10-03T10:11:00Z", "actor": SAGA,
               "payload": P.unpublished_payload("X1", P.decide(base + [rights_ok, validated, at(published, 7), at(rights_blocked, 8, PERSON)]), "X1", "pub-X1-8", "t")}
back = base + [rights_ok, validated, at(published, 7), at(rights_blocked, 8, PERSON), at(rights_ok, 10, PERSON), unpublished]
check("v0.1.10 the reverse race: the block is lifted while a withdrawal is in flight - the re-read after Unpublished says PUBLISH again",
      P.decide(back)["action"] == "publish")
check("v0.1.10 a plain publication: the re-read after Published says nothing - no second round",
      P.decide(base + [rights_ok, validated, at(published, 7)])["action"] == "nothing")
_fa = open(os.path.join(FUNCS, "function_app.py"), encoding="utf-8").read()
check("v0.1.10 the orchestration re-reads after acting and continues as new (at most two more rounds); one run per object at a time; a compensation says so",
      _fa.count('call_activity_with_retry("decide_activity"') == 2 and "context.continue_as_new(" in _fa and "rounds < 2" in _fa
      and "_inflight[" in _fa and "PublishCompensated" in _fa and "ContinuedAsNew" in _fa)


# v0.1.11 (13 Oct 2026, Alex's decision A): a person's withdrawal holds until a person validates the record again - it can be
# republished (ADR-013: "the ladder can be climbed again"), and a withdrawal made before the first publication holds too.
def withdrawn_p(seq): return {**ev(seq, "Withdrawn", {"reason": "curator"}), "actor": PERSON}
pub7 = {**published, "seq": 7, "ts": "2026-10-03T10:07:00Z"}
pre = base + [rights_ok, validated, withdrawn_p(7)]
check("v0.1.11 withdrawn before the first publication: held - nothing is published",
      P.decide(pre)["action"] == "nothing" and "withdrawn_by_person" in P.gate(pre)["blocked_by"])
up = base + [rights_ok, validated, pub7, withdrawn_p(8)]
d_w = P.decide(up)
check("v0.1.11 published, then withdrawn by a person: the public copy is withdrawn", d_w["action"] == "withdraw")
unpub9 = {"objectId": "X1", "seq": 9, "type": "Unpublished", "ts": "2026-10-03T10:09:00Z", "actor": SAGA,
          "payload": P.unpublished_payload("X1", d_w, "X1", "pub-X1-8", "t")}
again = up + [unpub9, at(validated, 10)]
check("v0.1.11 withdrawn, taken down, then signed again by a person: published again (the ladder climbed again)",
      P.decide(again)["action"] == "publish")
still = up + [unpub9, at(rights_ok, 10)]
check("v0.1.11 withdrawn and taken down; a new rights decision without a new signature: still held",
      P.decide(still)["action"] == "nothing" and "withdrawn_by_person" in P.gate(still)["blocked_by"])


# v0.1.12 (13 Oct 2026, Alex: deposits behave as in a live museum) - a deposited work's public text names the deposit in the record's
# words (Code du patrimoine L. 451-9 ff.: the deposit contract fixes the mentions in the documentation); DOC_SCHEMA 3 republishes the rest.
MENTION = "Dépôt / On deposit : Dépôt du musée du Louvre 1937"
dep_rec = {**base[1]["payload"]["record"], "legal_status": "propriété de l'Etat ;  dépôt du   musée du Louvre 1937 "}
dep_evs = [base[0], {**base[1], "payload": {**base[1]["payload"], "record": dep_rec}}, base[2], rights_ok,
           ev(6, "RecordValidated", {"decision": "accepted_as_is", "record_after": {**dep_rec, "description": "Bronze."}})]   # the Workbench's record_after keeps every imported field
d_dep = P.public_document("X1", dep_evs, record_to_doc, "pub-test")
check("deposit v0.1.12: the sequence's public copy of a deposited work names the deposit once, in the clause's words (trimmed, spaces collapsed, capital first)",
      d_dep["content"].count("On deposit") == 1 and MENTION in d_dep["content"] and "propriété" not in d_dep["content"])
check("deposit v0.1.12: the mention sits where a label puts the credit line - before the description, inside the 1,200 characters the guide reads",
      d_dep["content"].index(MENTION) < d_dep["content"].index("Bronze.")
      and MENTION in record_to_doc({**dep_rec, "ref": "X1", "description": "Bronze. " * 400}, "PUBLIC", False, "t")["content"][:1200])
check("deposit v0.1.12: a work that is not deposited carries no mention (the lion; a commune's property; practical information)",
      "On deposit" not in doc["content"] and "On deposit" not in doc_info["content"]
      and "On deposit" not in record_to_doc({**_obj, "legal_status": "propriété de la commune ; achat 1952"}, "PUBLIC", False, "t")["content"])
_deps = [({**_obj, "legal_status": "propriété de l'Etat ; dépôt du musée du Louvre 1937"}, MENTION),
         ({**_obj, "museum_name": "musée des Augustins", "legal_status": "propriété de l'Etat ; achat", "deposit": "dépôt ; Toulouse ; musée des Augustins"},
          "Dépôt / On deposit : Dépôt de l'Etat"),          # v0.1.14 (rule v0.5.2): the deposit field counts through its PLACE - 00000083429, the State's work deposited here
         ({**_obj, "legal_status": "propriete de l'Etat ; depot de l'Etat (FNAC) 1952"}, "Dépôt / On deposit : Depot de l'Etat (FNAC) 1952"),
         ({**_obj, "legal_status": "dépôt", "deposit": "dépôt du Musée départemental des Deux-Rives (fictional), 1998"},
          "Dépôt / On deposit : Dépôt du Musée départemental des Deux-Rives (fictional), 1998")]                   # fixture SYN-0004's shape
_wrong = [r.get("legal_status") or r.get("deposit") for r, m in _deps if record_to_doc(r, "PUBLIC", False, "t")["content"].count(m) != 1]
check(f"deposit v0.1.12 (v0.1.14: a deposit received - its legal status, or a Lieu de dépôt that is the museum itself on another owner's work), accented or not{' - WRONG: ' + ' | '.join(_wrong) if _wrong else ''}", not _wrong)
_drift = sorted({k for r, _ in _deps + [({**dep_rec, "ref": "X1"}, None)] for k in set(record_to_doc(r, "PUBLIC", False, "t")) | set(canonical_record_to_doc(r, "PUBLIC", False, "t"))
                 if record_to_doc(r, "PUBLIC", False, "t").get(k) != canonical_record_to_doc(r, "PUBLIC", False, "t").get(k)})
check(f"one schema v0.1.12: both builders write the same deposited documents, field by field{' - DRIFT: ' + ', '.join(_drift) if _drift else ''}", not _drift)
pub_s2 = ev(7, "Published", {"public_doc_id": "X1", "doc_schema": 2}, P.SAGA_ACTOR)
check("schema v0.1.12: DOC_SCHEMA is 3 or later - a copy written under schema 2 (before the mention) is republished by the timer; a copy under the current schema is left alone",
      P.DOC_SCHEMA >= 3 and P.decide(base + [rights_ok, validated, pub_s2])["action"] == "republish" and "schema 2" in P.decide(base + [rights_ok, validated, pub_s2])["why"]
      and P.decide(base + [rights_ok, validated, {**pub_s2, "payload": {"public_doc_id": "X1", "doc_schema": P.DOC_SCHEMA}}])["action"] == "nothing"
      and [c["ref"] for c in P.fold_candidates([row("X1", "RecordValidated", 6, "2026-10-03T10:06:00Z"), {**row("X1", "Published", 7, "2026-10-03T10:07:00Z"), "doc_schema": 2}])] == ["X1"])

# v0.1.13 - one deposit test: a clause states a deposit when it begins with "dépôt"/"depot" or says
# "en dépôt", never when it states a prohibition. The musée Condé's real statuses (pop.culture.gouv.fr, verified 13 Oct) carry the
# duc d'Aumale's « interdiction de prêt et de dépôt »: no deposit, so no « Dépôt / On deposit : Interdiction de prêt et de dépôt ».
_conde = ["propriété privée personne morale ; interdiction de prêt et de dépôt ; donation sous réserve d'usufruit ; Chantilly ; musée Condé",     # 000PE018875
          "propriété privée personne morale ; donation sous réserve d'usufruit ; Chantilly ; musée Condé ; interdiction de prêt et de dépôt",     # 00000105273
          "propriété privée personne morale ; donation sous réserve d'usufruit ; Chantilly ; musée Condé ; interdiction de prêt ou de dépôt",     # M5052000118
          "propriété privée personne morale, donation sous réserve d'usufruit, Chantilly, musée Condé"]                                         # 50520006901
_toulouse = "propriété de la commune ; don manuel ; Toulouse ; musée des Augustins"
_none = [x for x in _conde + [_toulouse] for b in (record_to_doc, canonical_record_to_doc)
         if "On deposit" in b({**_obj, "legal_status": x}, "PUBLIC", False, "t")["content"] or "Interdiction" in b({**_obj, "legal_status": x}, "PUBLIC", False, "t")["content"]]
check(f"deposit v0.1.13: the musée Condé's loan ban and a commune's gift print no deposit credit, in either builder{' - WRONG: ' + ' | '.join(_none) if _none else ''}", not _none)
_cd = [(x, m) for x, m in ((_conde[0], None), (_toulouse, None), ("propriété de l'Etat ; dépôt du musée du Louvre 1937", MENTION),
                           ("dépôt de l'Etat", "Dépôt / On deposit : Dépôt de l'Etat"), ("dépôt du Centre national des arts plastiques", "Dépôt / On deposit : Dépôt du Centre national des arts plastiques"))]
_bad = [x for x, m in _cd if (m is None and "On deposit" in record_to_doc({**_obj, "legal_status": x}, "PUBLIC", False, "t")["content"])
        or (m is not None and record_to_doc({**_obj, "legal_status": x}, "PUBLIC", False, "t")["content"].count(m) != 1)]
check(f"deposit v0.1.13: a real deposit keeps its credit in its own words (the Louvre, the State, the CNAP){' - WRONG: ' + ' | '.join(_bad) if _bad else ''}", not _bad)
_drift13 = sorted({k for x in _conde + [_toulouse] for r in [{**_obj, "legal_status": x}, {**_obj, "deposit": "interdiction de prêt et de dépôt"}]
                   for k in set(record_to_doc(r, "PUBLIC", False, "t")) | set(canonical_record_to_doc(r, "PUBLIC", False, "t"))
                   if record_to_doc(r, "PUBLIC", False, "t").get(k) != canonical_record_to_doc(r, "PUBLIC", False, "t").get(k)})
check(f"one schema v0.1.13: both builders write the same documents for the Condé statuses and the deposit field{' - DRIFT: ' + ', '.join(_drift13) if _drift13 else ''}", not _drift13)
_cd_rec = {**base[1]["payload"]["record"], "legal_status": _conde[0]}
_cd_evs = [base[0], {**base[1], "payload": {**base[1]["payload"], "record": _cd_rec}}, base[2], rights_ok,
           ev(6, "RecordValidated", {"decision": "accepted_as_is", "record_after": {**_cd_rec, "description": "Bronze."}})]
check("deposit v0.1.13: a Condé work decided by copyright publishes, and its public copy carries no deposit credit",
      P.decide(_cd_evs)["action"] == "publish" and "On deposit" not in P.public_document("X1", _cd_evs, record_to_doc, "pub-test")["content"])

# v0.1.14 (13 Oct 2026, rule v0.5.2) - the deposit field is Joconde's « Lieu de dépôt »: a PLACE. The eight Augustins "deposits", read on
# pop.culture.gouv.fr: seven are the museum's own works placed elsewhere (no credit; the public record says where the work is, never a
# gallery room); one, 00000083429 (Brayer), is the State's work deposited at the museum (the owner's credit « Dépôt de l'Etat »).
_AUG = {"museum_name": "Musée National des Arts Réunis", "museum_key": "Musée National des Arts Réunis — Paris",
        "source_museum": "musée des Augustins", "source_museum_key": "musée des Augustins — Toulouse"}    # the stand-in record (load_events.stand_in)
_OWN = "propriété de la commune ; {} ; Toulouse ; musée des Augustins"
_PLACED = {"00000071827": ("achat", "chambre de commerce"), "00000085049": ("achat", "chambre de commerce"), "00000072056": ("achat", "théâtre du Capitole"),
           "00000085020": ("legs", "hôtel de ville"), "000SC015316": ("achat", "agence des bâtiments de France"),
           "000SC015878": ("achat", "église des Récollets"), "000SC016347": ("achat", "centre culturel municipal")}
_placed_recs = {ref: {**_obj, **_AUG, "ref": ref, "group": "peinture", "legal_status": _OWN.format(acq), "deposit": f"dépôt ; Toulouse ; {place}"}
                for ref, (acq, place) in _PLACED.items()}
_brayer = {**_obj, **_AUG, "ref": "00000083429", "group": "peinture", "author": "Brayer Yves (1907-1990)",
           "legal_status": "propriété de l'Etat ; achat", "deposit": "dépôt ; Toulouse ; musée des Augustins"}
_gallery = lambda s: any(w in str(s) for w in ("salle", "Aile des", "Palais des Arts Réunis", "Réserves"))
_bad14 = []
for ref, r in _placed_recs.items():
    line = f"Déposé à / Placed at : {_PLACED[ref][1]}, Toulouse"
    for b in (record_to_doc, canonical_record_to_doc):
        d = b(r, "PUBLIC", False, "t")
        if not (d["location"] == line and d["content"].count(line) == 1 and "On deposit" not in d["content"] and not _gallery(d["location"])
                and not _gallery(d["content"]) and "Augustins" not in d["content"]):
            _bad14.append(f"{ref} ({b.__module__})")
check(f"placed v0.1.14: the seven Augustins works placed elsewhere - no deposit credit, the location line « Déposé à / Placed at : <place>, Toulouse » once, "
      f"no gallery room in the location or the text, the real museum unnamed - in both builders{' - WRONG: ' + ', '.join(_bad14) if _bad14 else ''}", not _bad14)
_db, _dc = record_to_doc(_brayer, "PUBLIC", False, "t"), canonical_record_to_doc(_brayer, "PUBLIC", False, "t")
check("received v0.1.14: 00000083429 (the State's work, Lieu de dépôt the museum itself) - the owner's credit « Dépôt / On deposit : Dépôt de l'Etat », "
      "no location line, its room in the museum",
      all(d["content"].count("Dépôt / On deposit : Dépôt de l'Etat") == 1 and "Placed at" not in d["content"] and "salle" in d["location"]
          and "Augustins" not in d["content"] for d in (_db, _dc)))
_long = {**_placed_recs["00000071827"], "description": "Huile sur toile. " * 200}
check("placed v0.1.14: the location line sits where a label puts the credit - before the description, inside the 1,200 characters the guide reads",
      record_to_doc(_long, "PUBLIC", False, "t")["content"].index("Placed at") < record_to_doc(_long, "PUBLIC", False, "t")["content"].index("Huile")
      and "Placed at : chambre de commerce, Toulouse" in record_to_doc(_long, "PUBLIC", False, "t")["content"][:1200])
_own_here = {**_obj, **_AUG, "legal_status": _OWN.format("achat"), "deposit": "dépôt ; Toulouse ; Musée des Augustins"}
check("v0.1.14: a Lieu de dépôt naming the museum itself on the museum's own work (accents and case aside) prints neither line; SYN-0004's shape keeps its credit",
      all("On deposit" not in b(_own_here, "PUBLIC", False, "t")["content"] and "Placed at" not in b(_own_here, "PUBLIC", False, "t")["content"]
          for b in (record_to_doc, canonical_record_to_doc))
      and "Placed at" not in record_to_doc({**_obj, "legal_status": "dépôt", "deposit": "dépôt du Musée départemental des Deux-Rives (fictional), 1998"}, "PUBLIC", False, "t")["content"])
_on_loan = {**_placed_recs["00000071827"], "on_loan": {"borrower": "Rijksmuseum"}, "location": "Actuellement en prêt : Rijksmuseum, Amsterdam — hors les murs"}
check("v0.1.14: a loan note still wins the location (the work was recalled and lent); the record's Lieu de dépôt stays in the text",
      record_to_doc(_on_loan, "PUBLIC", False, "t")["location"].startswith("Actuellement en prêt") and "Placed at" in record_to_doc(_on_loan, "PUBLIC", False, "t")["content"])
_drift14 = sorted({k for r in [*_placed_recs.values(), _brayer, _own_here, _on_loan, {**_placed_recs["00000072056"], "isSynthetic": True}]
                   for s in (False, True) for k in set(record_to_doc(r, "PUBLIC", s, "t")) | set(canonical_record_to_doc(r, "PUBLIC", s, "t"))
                   if record_to_doc(r, "PUBLIC", s, "t").get(k) != canonical_record_to_doc(r, "PUBLIC", s, "t").get(k)})
check(f"one schema v0.1.14: both builders write the same documents for the eight Augustins records, real or synthetic{' - DRIFT: ' + ', '.join(_drift14) if _drift14 else ''}", not _drift14)
_pl_rec = {k: v for k, v in _placed_recs["00000072056"].items() if k != "ref"}
_pl_evs = [base[0], {**base[1], "payload": {**base[1]["payload"], "record": _pl_rec, "source_museum": "musée des Augustins"}}, base[2], rights_ok,
           ev(6, "RecordValidated", {"decision": "accepted_as_is", "record_after": {**_pl_rec, "description": "Bronze."}})]
_pl_doc = P.public_document("X1", _pl_evs, record_to_doc, "pub-test")
check("placed v0.1.14: the sequence's public copy of a work placed elsewhere (validated) says where it is and claims no room",
      P.decide(_pl_evs)["action"] == "publish" and _pl_doc["location"] == "Déposé à / Placed at : théâtre du Capitole, Toulouse" and not _gallery(_pl_doc["content"]))
pub_s3 = ev(7, "Published", {"public_doc_id": "X1", "doc_schema": 3}, P.SAGA_ACTOR)
check("schema v0.1.14: a schema-3 copy (« Dépôt / On deposit : Dépôt » on a work placed elsewhere) is republished and is a timer candidate; a copy under the current schema is left alone (v0.1.16: rewritten on purpose - the current schema is 5, read from P.DOC_SCHEMA)",
      P.DOC_SCHEMA >= 4 and P.decide(base + [rights_ok, validated, pub_s3])["action"] == "republish" and "schema 3" in P.decide(base + [rights_ok, validated, pub_s3])["why"]
      and P.decide(base + [rights_ok, validated, {**pub_s3, "payload": {"public_doc_id": "X1", "doc_schema": P.DOC_SCHEMA}}])["action"] == "nothing"
      and [c["ref"] for c in P.fold_candidates([row("X1", "RecordValidated", 6, "2026-10-03T10:06:00Z"), {**row("X1", "Published", 7, "2026-10-03T10:07:00Z"), "doc_schema": 3}])] == ["X1"])
check("version v0.1.16: the saga says v0.1.16 and DOC_SCHEMA is 5 (unit 15b: « En réserve »; rewritten on purpose - v0.1.15 kept 4, its refill wrote the same document) "
      "[v0.1.17: rewritten on purpose - the saga is v0.1.16 or later, by its numbers]",
      P.version_number(P.SAGA_VERSION) >= (0, 1, 16) and P.DOC_SCHEMA == 5)


# v0.1.15 (decisions page 9l; built 15 Oct night, rebuilt 16 Oct) - the public index refills itself. Once per pass the timer reads the
# PUBLIC index's ids (pages of 1,000); a work the ledger holds public whose copy is missing is republished by the normal path - one new
# Published event, marked as a refill, with a reason; practical information first; withdrawn or blocked works are never re-added; a
# failed id read changes nothing. The rules first; then function_app.py's wiring, read (this test never imports the Azure Functions
# packages); then lost-index drills on a simulated clock - function_app's timer and orchestration condensed, as
# eval/tests/test_publish_scale.py does, over the sequence's real rules (plan_pass, start_spec, decide, public_document, the payloads).
import ast as _ast, json as _json, socket as _socket
import datetime as _dt
_UTC = _dt.timezone.utc

_net = []                                    # every socket these checks try to open is refused and counted (the count must stay 0)
def _refuse(*a, **k):
    _net.append(repr(a)[:120]); raise OSError("network blocked by test_publishing.py (v0.1.15 checks)")
_sock_saved = (_socket.socket.connect, _socket.socket.connect_ex, _socket.create_connection, _socket.getaddrinfo)
_socket.socket.connect = _socket.socket.connect_ex = lambda self, *a, **k: _refuse(*a)
_socket.create_connection = _socket.getaddrinfo = _refuse

pub_cur = ev(7, "Published", {"public_doc_id": "X1", "doc_schema": P.DOC_SCHEMA}, P.SAGA_ACTOR)
cur = base + [rights_ok, validated, pub_cur]
d_ref = P.decide(cur, copy_missing=True)
check("refill v0.1.15: the ledger holds the work public and its copy is missing -> republish marked refill, why 'refill — missing from the public index'; "
      "the same events without copy_missing -> nothing, as in v0.1.14",
      d_ref["action"] == "republish" and d_ref.get("refill") is True and d_ref["why"] == P.REFILL_REASON == "refill — missing from the public index"
      and P.decide(cur)["action"] == "nothing" and "refill" not in P.decide(cur))
_unpub = lambda seq: ev(seq, "Unpublished", {"reason": "x"}, P.SAGA_ACTOR)
_gone = {"rights revoked, taken down": base + [rights_ok, validated, pub_cur, ev(8, "RightsRevoked", {"reason": "depositor"}), _unpub(9)],
         "withdrawn by a person, taken down": base + [rights_ok, validated, pub_cur, withdrawn_p(8), _unpub(9)],
         "blocked, never published": base + [rights_blocked, validated, ev(7, "PublicationBlocked", {"blocked_by": ["rights_BLOCKED_DEPOT"]}, P.SAGA_ACTOR)],
         "left the collection, taken down": base + [rights_ok, validated, pub_cur, ev(8, "ObjectStatusChanged", {"collection_status": "DESTROYED", "reason": "x"}), _unpub(9)]}
_bad_gone = [k for k, e in _gone.items() if P.decide(e, copy_missing=True) != P.decide(e) or P.decide(e, copy_missing=True)["action"] in ("publish", "republish")]
check(f"refill v0.1.15: never re-added - a withdrawn work, a person's withdrawal, a blocked work never published, a work that left the collection: "
      f"copy_missing changes nothing{' - WRONG: ' + ', '.join(_bad_gone) if _bad_gone else ''}", not _bad_gone)
check("refill v0.1.15: a work the ledger still holds public but the gate no longer clears (rights revoked, not yet answered) -> withdraw, never a refill",
      P.decide(base + [rights_ok, validated, pub_cur, ev(8, "RightsRevoked", {"reason": "depositor"})], copy_missing=True)["action"] == "withdraw")
def _pp(d): return P.published_payload("X1", d, {"id": "X1", "corpus_version": "c", "rights_status": "PUBLIC_DOMAIN"}, "iid", "t")
_others = {"first publication": base + [rights_ok, validated], "correction": base + [rights_ok, validated, pub_cur, corr],
           "loan": base + [rights_ok, validated, pub_cur, loan], "photograph licence": base + [rights_ok, validated, pub_cur, media_open],
           "schema refresh": base + [rights_ok, validated, pub_s3]}
_od = {k: P.decide(e, copy_missing=True) for k, e in _others.items()}
_wrong_why = [k for k, d in _od.items() if d["action"] not in ("publish", "republish") or d.get("refill") or d["why"] != P.decide(_others[k])["why"]]
check(f"refill v0.1.15: a first publication, a correction, a loan, a photograph licence and a schema refresh keep their own why, unmarked, "
      f"even with the copy missing{' - WRONG: ' + ', '.join(_wrong_why) if _wrong_why else ''}", not _wrong_why)
pp_refill = _pp(d_ref)
_with_reason = [k for k, d in _od.items() if k != "schema refresh" and ("reason" in _pp(d) or "refill" in _pp(d))]   # v0.1.17: a schema refresh is a rewrite
check(f"refill v0.1.15: only a refill's Published carries a reason - refill: true, reason 'refill — missing from the public index', republish: true; "
      f"first publications, corrections, loans and photograph licences carry none [v0.1.17: rewritten on purpose - a schema refresh is a rewrite: rewrite: true, "
      f"its reason naming the schema, the rules it now meets]{' - WRONG: ' + ', '.join(_with_reason) if _with_reason else ''}",
      pp_refill.get("reason") == P.REFILL_REASON and pp_refill.get("refill") is True and pp_refill["republish"] is True and not _with_reason
      and _pp(_od["schema refresh"]).get("rewrite") is True and "schema" in _pp(_od["schema refresh"]).get("reason", "") and "refill" not in _pp(_od["schema refresh"]))
_pp_corr = _pp(_od["correction"])
check("refill v0.1.15: a refill's Published payload is a republish payload plus exactly two keys (refill, reason), the rest identical - no reader meets a changed key",
      set(pp_refill) - set(_pp_corr) == {"refill", "reason"} and set(_pp_corr) <= set(pp_refill)
      and all(pp_refill[k] == _pp_corr[k] for k in _pp_corr if k not in ("validated_seq", "rights_seq")))

def prow(o, t, seq, ts="2026-10-16T08:00:00Z", **kw): return {"objectId": o, "type": t, "seq": seq, "ts": ts, **kw}
_led = [prow("A1", "RecordValidated", 6), prow("A1", "Published", 7, doc_schema=P.DOC_SCHEMA),                                     # public, copy present
        prow("B1", "RecordValidated", 6), prow("B1", "Published", 7, doc_schema=P.DOC_SCHEMA),                                     # public, copy missing
        prow("C1", "RecordValidated", 6), prow("C1", "Published", 7, doc_schema=P.DOC_SCHEMA), prow("C1", "RightsRevoked", 8), prow("C1", "Unpublished", 9),
        prow("D1", "RightsDetermined", 3), prow("D1", "PublicationBlocked", 4),                                        # blocked, never public
        prow("E1", "Published", 7, doc_schema=P.DOC_SCHEMA), prow("E1", "Unpublished", 9), prow("E1", "RecordValidated", 10), prow("E1", "Published", 11, doc_schema=P.DOC_SCHEMA),
        prow("hours-2026", "RecordValidated", 4), prow("hours-2026", "Published", 5, doc_schema=P.DOC_SCHEMA)]                   # practical information, by its registration
_reg = [prow("hours-2026", "ObjectRegistered", 1, record_type="info"), prow("hours-2026", "MetadataImported", 2, record_type="info"),
        prow("INFO-ART-1", "ObjectRegistered", 1, record_type="object"), prow("A1", "MetadataImported", 2, record_type="object"),
        prow("tickets-old", "MetadataImported", 2, record_type="info"), prow("tickets-old", "MetadataImported", 5, record_type="object")]
check("refill v0.1.15: practical information is what the registration says (record_type 'info' on the latest registration row), never a reference's spelling",
      P.info_refs_from(_reg) == {"hours-2026"})
check("refill v0.1.15: the ledger holds public the works whose latest Published is newer than any Unpublished - a withdrawn work and a never-published one are not in it",
      sorted(P.ledger_public(_led)) == ["A1", "B1", "E1", "hours-2026"] and P.ledger_public(_led)["E1"]["seq"] == 11)
_rc = P.refill_candidates(_led, {"A1"}, P.info_refs_from(_reg))
check("refill v0.1.15: the refills - every public work whose copy is missing, practical information first, then the works in reference order, each answering the Published whose copy is gone",
      [(c["ref"], c["seq"], c["refill"], c["info"]) for c in _rc] == [("hours-2026", 5, True, True), ("B1", 7, True, False), ("E1", 11, True, False)])
check("refill v0.1.15: an EMPTY index refills every public work and nothing else - the withdrawn work and the blocked one stay out; a failed id read (None) refills nothing",
      sorted(c["ref"] for c in P.refill_candidates(_led, set())) == ["A1", "B1", "E1", "hours-2026"] and P.refill_candidates(_led, None) == [])
_dots = [prow("MNAR-2026.10.2", "RecordValidated", 6), prow("MNAR-2026.10.2", "Published", 7, doc_schema=P.DOC_SCHEMA)]
check("refill v0.1.15: the copy is looked up under its document key (safe_key) - an inventory number with dots whose copy is there is not refilled",
      P.refill_candidates(_dots, {"MNAR-2026_10_2"}) == [] and [c["ref"] for c in P.refill_candidates(_dots, set())] == ["MNAR-2026.10.2"])
_now = _dt.datetime(2026, 10, 16, 9, 0, 0, tzinfo=_UTC)
_young = [prow("Y1", "RecordValidated", 6, "2026-10-16T08:59:00Z"), prow("Y1", "Published", 7, "2026-10-16T08:59:30Z", doc_schema=P.DOC_SCHEMA)]
_older = [prow("Y1", "RecordValidated", 6, "2026-10-16T08:57:00Z"), prow("Y1", "Published", 7, "2026-10-16T08:58:00+00:00", doc_schema=P.DOC_SCHEMA)]
check("refill v0.1.15: a copy written in the last minute is never judged missing (the index shows a new document after a short delay); older than a minute, it is",
      P.REFILL_GRACE_S == 60 and P.refill_candidates(_young, set(), now=_now) == [] and [c["ref"] for c in P.refill_candidates(_older, set(), now=_now)] == ["Y1"])
_mix = [prow("F1", "RecordValidated", 6, "2026-10-16T08:58:00Z"),                                                    # a fresh validation, never answered
        prow("S1", "RecordValidated", 6), prow("S1", "Published", 7, doc_schema=3),                                   # an older-schema copy, present
        prow("M1", "RecordValidated", 6), prow("M1", "Published", 7, doc_schema=3),                                   # an older-schema copy, missing
        prow("W1", "RecordValidated", 6), prow("W1", "Published", 7, doc_schema=P.DOC_SCHEMA),                                   # a work, missing
        prow("hours-2026", "RecordValidated", 4), prow("hours-2026", "Published", 5, doc_schema=P.DOC_SCHEMA),                   # practical information, missing
        prow("R1", "RecordValidated", 6), prow("R1", "Published", 7, doc_schema=P.DOC_SCHEMA), prow("R1", "ProvenanceReviewed", 8, "2026-10-16T08:30:00Z")]
_fc = P.fold_candidates(_mix, public_ids={"S1"}, info_refs={"hours-2026"}, now=_now)
check("refill v0.1.15: the timer's order - fresh decisions first (a new validation is served on the next tick whatever is waiting), then the refills, practical "
      "information first, then the schema refreshes; a missing older-schema copy comes once, as a refill",
      [(c["ref"], bool(c.get("refill"))) for c in _fc] == [("F1", False), ("R1", False), ("hours-2026", True), ("M1", True), ("R1", True), ("W1", True), ("S1", False)])
check("refill v0.1.15: a fresh decision the sequence answers with nothing (a provenance reading on a public work) does not hide the refill - the object is offered both ways",
      {"ref": "R1", "seq": 8} in _fc and any(c["ref"] == "R1" and c.get("refill") and c["seq"] == 7 for c in _fc))
check("refill v0.1.15: without the index's ids (not read, or the read failed) the fold is exactly v0.1.14's - fresh decisions, then older-schema copies",
      [(c["ref"], c["seq"]) for c in P.fold_candidates(_mix)] == [("F1", 6), ("R1", 8), ("M1", 7), ("S1", 7)]
      and P.fold_candidates(_mix) == P.fold_candidates(_mix, public_ids=None, info_refs={"hours-2026"}, now=_now))


class _Index:
    """The PUBLIC index as the sequence uses it: one page of ids (what function_app.public_ids asks the search service for), upsert,
    delete. A page can fail or come back short of the index's own count."""
    def __init__(self): self.docs, self.pages, self.fail_skip, self.short_by = {}, [], None, 0
    def page(self, skip, top):
        self.pages.append((skip, top))
        if self.fail_skip is not None and skip == self.fail_skip:
            raise RuntimeError("(ServiceUnavailable) the search service is busy")
        ids = sorted(self.docs)[skip: skip + top]
        return ids[: max(0, len(ids) - self.short_by)], len(self.docs)


_ix = _Index(); _ix.docs = {f"D{i:05d}": {"id": f"D{i:05d}"} for i in range(2350)}
check("ids v0.1.15: the PUBLIC index's ids are read in pages of 1,000 - 2,350 documents: three pages (skip 0, 1,000, 2,000), every id",
      P.ID_PAGE == 1000 and len(P.ids_from_pages(_ix.page)) == 2350 and _ix.pages == [(0, 1000), (1000, 1000), (2000, 1000)])
_ix.pages.clear(); _ix.docs = {f"D{i:05d}": {"id": f"D{i:05d}"} for i in range(1000)}
check("ids v0.1.15: exactly 1,000 documents - a second page is asked for and comes back empty; an empty index reads as no id at all",
      len(P.ids_from_pages(_ix.page)) == 1000 and _ix.pages == [(0, 1000), (1000, 1000)] and P.ids_from_pages(_Index().page) == set())
def _raises(f):
    try:
        f()
    except Exception:
        return True
    return False
_ix.docs = {f"D{i:05d}": {"id": f"D{i:05d}"} for i in range(2350)}; _ix.fail_skip = 1000
_r1 = _raises(lambda: P.ids_from_pages(_ix.page))
_ix.fail_skip, _ix.short_by = None, 1
_r2 = _raises(lambda: P.ids_from_pages(_ix.page))
_ix.short_by = 0
check("ids v0.1.15: a failed page, or a page that comes back short of the index's own count, is a failed read - never a shorter list", _r1 and _r2)

_plog = []
def _plogger(event, **kw): _plog.append((event, kw))
def _boom(): raise RuntimeError("(ServiceUnavailable) the search service is busy")
_info_reads = []
def _read_info(): _info_reads.append(1); return {"hours-2026"}
_base14 = P.fold_candidates(_mix)
check("plan v0.1.15: a failed id read changes nothing - exactly v0.1.14's candidates, the practical-information lookup not even read, and the failure logged",
      P.plan_pass(_mix, _boom, _read_info, _now, _plogger) == _base14 and not _info_reads and [e for e, _k in _plog] == ["PublicIdsReadFailed"])
_plog.clear()
check("plan v0.1.15: a failed practical-information read changes nothing either - no refill this pass, the decisions as before",
      P.plan_pass(_mix, lambda: {"S1"}, _boom, _now, _plogger) == _base14 and [e for e, _k in _plog] == ["PublicIdsReadFailed"])
_plog.clear()
check("plan v0.1.15: with the ids read, the pass is the fold with the refills; the practical-information lookup is read once, only because copies are missing, and the pass says how many",
      P.plan_pass(_mix, lambda: {"S1"}, _read_info, _now, _plogger) == _fc and len(_info_reads) == 1
      and _plog == [("PublicCopiesMissing", {"missing": 4, "info": 1, "index_ids": 1})])
_info_reads.clear(); _plog.clear()
_all_there = {P.safe_key(r) for r in ("S1", "M1", "W1", "hours-2026", "R1")}
check("plan v0.1.15: nothing missing - no practical-information read, nothing logged, the candidates of v0.1.14",
      P.plan_pass(_mix, lambda: _all_there, _read_info, _now, _plogger) == _base14 and not _info_reads and not _plog)
check("start v0.1.15: a decision starts as before - pub-<ref>-<seq> with the reference; a refill as pub-<ref>-<seq>-refill with {ref, refill: True}, never sharing that Published's instance",
      P.start_spec({"ref": "RF 1/2", "seq": 8}) == ("pub-RF 1_2-8", "RF 1/2")
      and P.start_spec({"ref": "INFO-0001", "seq": 5, "refill": True, "info": True}) == ("pub-INFO-0001-5-refill", {"ref": "INFO-0001", "refill": True}))

# function_app.py is read, not run: importing it needs the Azure Functions packages, which this test never fakes - its first run is the deploy
_fa_src = {n.name: _ast.get_source_segment(_fa, n) for n in _ast.walk(_ast.parse(_fa)) if isinstance(n, (_ast.FunctionDef, _ast.AsyncFunctionDef))}
_orch = _fa_src.get("publish_orchestrator") or ""
check("wiring v0.1.15 (function_app.py, read): the scan hands the ledger rows, the index's ids and the practical-information read to publishing.plan_pass; "
      "public_ids asks for the id alone, in pages, through publishing.ids_from_pages; info_refs reads record_type on the registrations",
      "publishing.plan_pass(rows, public_ids, info_refs," in (_fa_src.get("scan_candidates") or "")
      and 'select=["id"], top=top, skip=skip, include_total_count=True' in (_fa_src.get("public_ids") or "")
      and "publishing.ids_from_pages(page)" in (_fa_src.get("public_ids") or "")
      and "IS_DEFINED(c.payload.record_type)" in (_fa_src.get("info_refs") or "") and "publishing.info_refs_from(rows)" in (_fa_src.get("info_refs") or ""))
check("wiring v0.1.15 (function_app.py, read): the timer starts each candidate with publishing.start_spec's id and input; a refill input goes to decide_refill_activity "
      "(decide with copy_missing=True); the read-again is the plain decide_activity, and continue_as_new carries no refill flag",
      "iid, start_input = publishing.start_spec(c)" in (_fa_src.get("publish_scan") or "")
      and 'client.start_new("publish_orchestrator", iid, start_input)' in (_fa_src.get("publish_scan") or "")
      and 'refill = not isinstance(inp, str) and bool(inp.get("refill"))' in _orch
      and 'call_activity_with_retry("decide_refill_activity", retry, {"ref": ref})' in _orch
      and 'after = yield context.call_activity_with_retry("decide_activity", retry, ref)' in _orch
      and 'context.continue_as_new({"ref": ref, "round": rounds + 1})' in _orch
      and '@app.activity_trigger(input_name="payload")\ndef decide_refill_activity(payload: dict)' in _fa
      and "publishing.decide(events_for(ref), copy_missing=True)" in (_fa_src.get("decide_refill_activity") or ""))


class _Store:
    """The event store: the scan's rows (the timer's query), the registration rows (info_refs' query), an object's events; create only."""
    def __init__(self): self.by, self.info_reads = {}, 0
    def add(self, e): self.by.setdefault(e["objectId"], {})[e["id"]] = _json.loads(_json.dumps(e))
    def events(self, ref): return sorted((_json.loads(_json.dumps(e)) for e in self.by.get(ref, {}).values()), key=lambda e: e["seq"])
    def all(self): return [e for d in self.by.values() for e in d.values()]
    def scan_rows(self):
        return [{"objectId": e["objectId"], "type": e["type"], "seq": e["seq"], "ts": e["ts"],
                 **({"doc_schema": e["payload"]["doc_schema"]} if "doc_schema" in (e.get("payload") or {}) else {}),
                 **({"writtenBy": e["writtenBy"]} if e.get("writtenBy") else {}),                       # v0.1.17: the scan reads the writer too
                 **({"saga": e["payload"]["saga"]} if "saga" in (e.get("payload") or {}) else {})}
                for e in self.all() if e["type"] in P.DECISION_TYPES + P.SAGA_TYPES]
    def registration_rows(self):
        self.info_reads += 1
        return [{"objectId": e["objectId"], "type": e["type"], "seq": e["seq"], "record_type": e["payload"]["record_type"]}
                for e in self.all() if e["type"] in P.REGISTRATION_TYPES and "record_type" in (e.get("payload") or {})]


_PENDING, _RUNNING, _CONTINUED, _COMPLETED = "Pending", "Running", "ContinuedAsNew", "Completed"
_embed = lambda text: [0.0] * 8                    # the embedding is the model's job; offline, a fixed vector


class _Seq:
    """function_app.py condensed (as eval/tests/test_publish_scale.py does): every 30 s the timer plans the pass with publishing.plan_pass
    (the index's ids read once, through ids_from_pages), starts at most 20 runs with start_spec's id and input - never two on one object,
    never an answered instance again; a run takes run_s seconds, then decides (a refill input: decide(copy_missing=True)), acts (the copy,
    then Published; the removal, then Unpublished; or PublicationBlocked), reads the decision again and continues as new (two more rounds at most)."""
    BASE = _dt.datetime(2026, 10, 19, 12, 0, 0, tzinfo=_UTC)

    def __init__(self, store, index, run_s=4.0, rewrites=None):
        self.store, self.index, self.run_s, self.t = store, index, run_s, 0.0
        self.status, self.handled, self.inflight, self.queue, self.starts, self.calls, self.log = {}, set(), {}, [], [], [], []
        self.rewrites, self.fail_once = P.rewrites_per_scan(rewrites), set()          # v0.1.17: the pace; runs that fail once (a drill)

    def iso(self, t=None): return (self.BASE + _dt.timedelta(seconds=self.t if t is None else t)).isoformat()

    def scan(self):
        cands = P.plan_pass(self.store.scan_rows(), lambda: P.ids_from_pages(self.index.page),
                            lambda: P.info_refs_from(self.store.registration_rows()), self.BASE + _dt.timedelta(seconds=self.t),
                            lambda event, **kw: self.log.append((self.t, event, kw)))
        started = 0; rewrites = 0
        for c in cands:
            if started >= 20:
                break
            if c.get("rewrite") and rewrites >= self.rewrites:          # v0.1.17: as publish_scan - the rest wait for the next pass
                continue
            iid, inp = P.start_spec(c)
            if iid in self.handled:
                continue
            prev = self.inflight.get(c["ref"])
            if prev and prev != iid and self.status.get(prev) in (_PENDING, _RUNNING, _CONTINUED):
                continue
            if self.status.get(iid) == _COMPLETED:
                self.handled.add(iid); continue
            if self.status.get(iid) in (_PENDING, _RUNNING, _CONTINUED):
                continue
            self.status[iid] = _PENDING; self.queue.append((self.t + self.run_s, iid, inp)); self.inflight[c["ref"]] = iid
            self.starts.append((self.t, iid, inp)); started += 1
            if c.get("rewrite"):
                rewrites += 1

    def write(self, ref, etype, payload):
        seq = max([e["seq"] for e in self.store.by.get(ref, {}).values()] + [0]) + 1
        self.store.add({"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": etype, "ts": self.iso(), "actor": P.SAGA_ACTOR,
                        "payload": payload, "writtenBy": P.SAGA_VERSION})

    def run(self, iid, inp):
        ref = inp if isinstance(inp, str) else inp["ref"]
        rounds = 0 if isinstance(inp, str) else int(inp.get("round") or 0)
        refill = not isinstance(inp, str) and bool(inp.get("refill"))
        t0 = self.iso()
        if refill:
            d = P.decide(self.store.events(ref), copy_missing=True); self.calls.append((iid, "decide_refill_activity", {"ref": ref}))
        else:
            d = P.decide(self.store.events(ref)); self.calls.append((iid, "decide_activity", ref))
        if d["action"] in ("publish", "republish"):
            doc = P.public_document(ref, self.store.events(ref), record_to_doc); doc["contentVector"] = _embed(doc["content"])
            self.index.docs[doc["id"]] = _json.loads(_json.dumps(doc))
            self.write(ref, "Published", P.published_payload(ref, d, {"id": doc["id"], "corpus_version": doc["corpus_version"], "rights_status": doc["rights_status"]}, iid, t0))
        elif d["action"] == "withdraw":
            self.index.docs.pop(P.safe_key(ref), None)
            self.write(ref, "Unpublished", P.unpublished_payload(ref, d, P.safe_key(ref), iid, t0))
        else:
            if not d.get("ready"):
                self.write(ref, "PublicationBlocked", P.blocked_payload(ref, d, iid, t0))
            return None
        after = P.decide(self.store.events(ref)); self.calls.append((iid, "decide_activity", ref))
        return {"ref": ref, "round": rounds + 1} if after["action"] != "nothing" and rounds < 2 else None

    def run_until(self, t_end):
        while True:
            due = sorted((q for q in self.queue if q[0] <= t_end), key=lambda q: (q[0], q[1]))
            if not due:
                break
            q = due[0]; self.queue.remove(q); self.t = q[0]
            if q[1] in self.fail_once:                                  # v0.1.17 drill: this run fails (an activity's retries exhausted)
                self.fail_once.discard(q[1]); self.status[q[1]] = "Failed"; continue
            nxt = self.run(q[1], q[2])
            if nxt is not None:
                self.status[q[1]] = _CONTINUED; self.queue.append((self.t + self.run_s, q[1], nxt))
            else:
                self.status[q[1]] = _COMPLETED
        self.t = t_end

    def tick(self, t):
        self.run_until(t); self.t = t; self.scan()


_LOADER = {"type": "system", "id": "loader", "display": "loader"}
_OLD = "2026-10-19T11:00:00+00:00"


def _evt(ref, seq, etype, payload, actor, ts=_OLD):
    return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": etype, "ts": ts, "actor": actor, "payload": payload}


def _work_events(ref, rights=None, ts=_OLD):
    rec = {"title": f"Lion au serpent ({ref})", "author": "BARYE Antoine-Louis (1795-1875)", "date": "1835", "domain": "sculpture", "group": "sculpture", "description": "Bronze."}
    rd = rights or {"rights_status": "PUBLIC_DOMAIN", "rule": "R4", "metadata_licence_code": "TEXT_PUBLISHABLE", "media_licence_code": "MEDIA_SEPARATE"}
    return [_evt(ref, 1, "ObjectRegistered", {"inventory": ref, "museum": "MNAR", "source_museum": "musée Condé", "record_type": "object"}, _LOADER, ts),
            _evt(ref, 2, "MetadataImported", {"record": rec, "scope": "public", "provenance_watch": [], "source_museum": "musée Condé"}, _LOADER, ts),
            _evt(ref, 3, "RightsDetermined", rd, AGENT, ts), _evt(ref, 4, "RecordValidated", {"decision": "accepted_as_is", "record_after": rec}, PERSON, ts)]


def _info_events(ref, ts=_OLD):                    # data/load_info.py's shape: record_type 'info' on the registration and the import
    rec = {"inventory": ref, "ref": ref, "record_type": "info", "category": "hours", "title": "Horaires d'ouverture", "author": "MNAR — Service des publics (fictional)",
           "date": "2026-09-29", "description": "Le musée est ouvert tous les jours sauf le mardi, de 10 h à 18 h.",
           "description_en": "The museum is open every day except Tuesday, 10:00 to 18:00.", "valid_to": "2026-11-12", "domain": "information pratique", "group": "info"}
    return [_evt(ref, 1, "ObjectRegistered", {"inventory": ref, "museum": "MNAR", "record_type": "info", "category": "hours", "isSynthetic": True}, _LOADER, ts),
            _evt(ref, 2, "MetadataImported", {"record": rec, "scope": "PUBLIC-CANDIDATE", "record_type": "info", "isSynthetic": True}, _LOADER, ts),
            _evt(ref, 3, "RightsDetermined", {"rights_status": "LICENSED_PUBLIC", "rule": "R0", "metadata_licence_code": "TEXT_PUBLISHABLE", "media_licence_code": "MEDIA_NONE"}, AGENT, ts),
            _evt(ref, 4, "RecordValidated", {"decision": "validated_as_imported", "record_after": rec}, PERSON, ts)]


def _published(store, index, evs):
    """The world before the loss: the object's events, then the copy and its Published event as the sequence wrote them."""
    ref = evs[0]["objectId"]
    for x in evs:
        store.add(x)
    doc = P.public_document(ref, evs, record_to_doc); doc["contentVector"] = _embed(doc["content"])
    index.docs[doc["id"]] = _json.loads(_json.dumps(doc))
    store.add(_evt(ref, len(evs) + 1, "Published", P.published_payload(ref, P.decide(evs), doc, f"pub-{ref}-{len(evs)}", _OLD), P.SAGA_ACTOR))


def _drill(n_info, n_works, passes=40, run_s=4.0):
    """The index loses n_info practical-information copies and n_works works at t = 0; the timer runs every 30 s from t = 30."""
    st, ix = _Store(), _Index()
    infos = [f"INFO-{i:04d}" for i in range(1, n_info + 1)]
    works = [f"{i:011d}" for i in range(1, n_works + 1)]          # Joconde-style references sort BEFORE 'INFO-': the order below is the type's
    for r in infos:
        _published(st, ix, _info_events(r))
    for r in works:
        _published(st, ix, _work_events(r))
    lost_docs = {P.safe_key(r): ix.docs.pop(P.safe_key(r)) for r in infos + works}
    before = {e["id"]: _json.dumps(e, sort_keys=True) for e in st.all()}
    seq, info_back, all_back = _Seq(st, ix, run_s), None, None
    for k in range(1, passes + 1):
        seq.tick(30.0 * k); seq.run_until(30.0 * k + run_s)
        if info_back is None and all(P.safe_key(r) in ix.docs for r in infos):
            info_back = (k, seq.t)
        if all(k_ in ix.docs for k_ in lost_docs):
            all_back = (k, seq.t); break
    return {"st": st, "ix": ix, "seq": seq, "infos": infos, "works": works, "lost_docs": lost_docs, "before": before, "info_back": info_back, "all_back": all_back}


_A = _drill(25, 40)
_newA = [e for e in _A["st"].all() if e["id"] not in _A["before"]]
_sA = _A["seq"].starts
check(f"drill v0.1.15 (25 information entries + 40 works lost, as last night's test): the information is back after pass {(_A['info_back'] or ('-',))[0]} "
      f"({(_A['info_back'] or (0, 0))[1]:.0f} s after the loss), everything after pass {(_A['all_back'] or ('-',))[0]} ({(_A['all_back'] or (0, 0))[1]:.0f} s)",
      _A["info_back"] is not None and _A["info_back"][0] == 2 and _A["all_back"] is not None and _A["all_back"][0] == 4)
check("drill v0.1.15: practical information first - the first pass starts 20 information entries though every work's reference sorts before theirs; no pass starts more than 20",
      [i for t, i, _x in _sA if t == 30.0] == [f"pub-{r}-5-refill" for r in _A["infos"][:20]]
      and max(sum(1 for t, _i, _x in _sA if t == tt) for tt in {t for t, _i, _x in _sA}) <= 20)
check("drill v0.1.15: the normal path, once - exactly one new event per lost copy, a Published marked refill with the reason 'refill — missing from the public index', republish true",
      len(_newA) == 65 and sorted(e["objectId"] for e in _newA) == sorted(_A["infos"] + _A["works"])
      and all(e["type"] == "Published" and e["payload"].get("refill") is True and e["payload"].get("reason") == P.REFILL_REASON and e["payload"]["republish"] is True
              and e["actor"] == P.SAGA_ACTOR for e in _newA))
check("drill v0.1.15: the ledger stays append-only - every event written before the loss is still there, unchanged",
      all(_A["before"][e["id"]] == _json.dumps(e, sort_keys=True) for e in _A["st"].all() if e["id"] in _A["before"]) and len(_A["st"].all()) == len(_A["before"]) + 65)
_diffA = [k for k, d in _A["lost_docs"].items() if {x: y for x, y in _A["ix"].docs[k].items() if x != "corpus_version"} != {x: y for x, y in d.items() if x != "corpus_version"}]
check(f"drill v0.1.15: each copy written again is the copy that was lost, field by field{' - DIFFERENT: ' + ', '.join(_diffA[:5]) if _diffA else ''}", not _diffA)
check("drill v0.1.15: a refill starts as {ref, refill} under pub-<ref>-<seq>-refill, decides with copy_missing, reads the decision again the plain way and stops - no second round",
      [(n, a) for i, n, a in _A["seq"].calls if i == "pub-INFO-0001-5-refill"] == [("decide_refill_activity", {"ref": "INFO-0001"}), ("decide_activity", "INFO-0001")]
      and all(inp == {"ref": i[len("pub-"):-len("-5-refill")], "refill": True} for _t, i, inp in _sA) and set(_A["seq"].status.values()) == {_COMPLETED})
_quiet = (_A["st"].info_reads, len(_sA), len(_A["st"].all()), len(_A["seq"].log))
for _k in (1, 2):
    _A["seq"].tick(_A["seq"].t + 30.0)
check("drill v0.1.15: once everything is back the timer is quiet - no start, no event, nothing logged, and the practical-information lookup is not even read",
      (_A["st"].info_reads, len(_A["seq"].starts), len(_A["st"].all()), len(_A["seq"].log)) == _quiet)

# a mixed drill: the first id read fails; withdrawn, blocked and revoked works beside the lost ones; a new validation arrives at 40 s
stB, ixB = _Store(), _Index()
_lostB = ["INFO-B1", "INFO-B2", "INFO-B3"] + [f"{i:011d}" for i in range(101, 107)]
for r in _lostB[:3]:
    _published(stB, ixB, _info_events(r))
for r in _lostB[3:] + ["KEEP-1", "KEEP-2", "WD-1", "WD-2", "REV-1"]:
    _published(stB, ixB, _work_events(r))
for r in ("WD-1", "WD-2"):                         # withdrawn earlier: the revocation, then the sequence took the copy down
    ixB.docs.pop(P.safe_key(r)); stB.add(_evt(r, 6, "RightsRevoked", {"reason": "depositor"}, PERSON)); stB.add(_evt(r, 7, "Unpublished", {"reason": "rights_revoked"}, P.SAGA_ACTOR))
for r in ("BLK-1", "BLK-2"):                       # blocked, never published
    for x in _work_events(r, {"rights_status": "BLOCKED_DEPOT", "rule": "R1", "metadata_licence_code": "TEXT_BLOCKED", "media_licence_code": "MEDIA_BLOCKED"}):
        stB.add(x)
    stB.add(_evt(r, 5, "PublicationBlocked", {"blocked_by": ["rights_BLOCKED_DEPOT"]}, P.SAGA_ACTOR))
stB.add(_evt("REV-1", 6, "RightsRevoked", {"reason": "depositor"}, PERSON))   # public in the ledger, revoked, not yet answered; its copy lost too
for r in _lostB + ["REV-1"]:
    ixB.docs.pop(P.safe_key(r))
_beforeB = {e["id"] for e in stB.all()}
seqB = _Seq(stB, ixB)
ixB.fail_skip = 0
seqB.tick(30.0); seqB.run_until(34.0)
ixB.fail_skip = None
check("drill v0.1.15: a failed id read changes nothing - the pass logs it, starts no refill and writes no Published; the decision waiting (a revocation) still runs and withdraws",
      [e for _t, e, _k in seqB.log] == ["PublicIdsReadFailed"] and [i for t, i, _x in seqB.starts if t == 30.0] == ["pub-REV-1-6"]
      and not [e for e in stB.all() if e["id"] not in _beforeB and e["type"] == "Published"]
      and [e["type"] for e in stB.all() if e["id"] not in _beforeB] == ["Unpublished"] and stB.info_reads == 0)
seqB.t = 40.0
for x in _work_events("NEW-1", ts=seqB.iso()):
    stB.add(x)
for k in range(2, 8):
    seqB.tick(30.0 * k); seqB.run_until(30.0 * k + 4.0)
_p2 = [i for t, i, _x in seqB.starts if t == 60.0]
check("drill v0.1.15: the validation that arrived at 40 s is the first start of the next pass, ahead of every refill",
      _p2[:1] == ["pub-NEW-1-4"] and all(i.endswith("-refill") for i in _p2[1:]) and len(_p2) == 1 + len(_lostB))
_newB = [e for e in stB.all() if e["id"] not in _beforeB]
_by = lambda r: [e["type"] for e in _newB if e["objectId"] == r]
check("drill v0.1.15: never re-added - the withdrawn and the blocked works stay out of the index with no new event; the revoked work is taken down (one Unpublished) "
      "and stays out; the copies that were there get no event",
      all(P.safe_key(r) not in ixB.docs and not _by(r) for r in ("WD-1", "WD-2", "BLK-1", "BLK-2")) and P.safe_key("REV-1") not in ixB.docs
      and _by("REV-1") == ["Unpublished"] and not _by("KEEP-1") and not _by("KEEP-2") and P.safe_key("KEEP-1") in ixB.docs)
check("drill v0.1.15: everything lost is back, each by one refill Published with the reason; the new work's first publication carries none",
      all(P.safe_key(r) in ixB.docs and _by(r) == ["Published"] for r in _lostB)
      and all(e["payload"].get("reason") == P.REFILL_REASON for e in _newB if e["type"] == "Published" and e["objectId"] in _lostB)
      and [e["payload"].get("reason", "none") for e in _newB if e["objectId"] == "NEW-1" and e["type"] == "Published"] == ["none"] and P.safe_key("NEW-1") in ixB.docs)

_C = _drill(25, 312, passes=60)
_newC = [e for e in _C["st"].all() if e["id"] not in _C["before"]]
check(f"drill v0.1.15 (337 documents lost - the live index's size on 15 Oct): all back after pass {(_C['all_back'] or ('-',))[0]}, "
      f"{(_C['all_back'] or (0, 0))[1] / 60:.1f} min after the loss (20 starts per 30-s pass, 4-s runs), information first; one refill Published each",
      _C["all_back"] is not None and _C["all_back"][0] == -(-337 // 20) and _C["info_back"] is not None and _C["info_back"][0] == 2
      and len(_newC) == 337 and all(e["payload"].get("reason") == P.REFILL_REASON for e in _newC))

_socket.socket.connect, _socket.socket.connect_ex, _socket.create_connection, _socket.getaddrinfo = _sock_saved
# ---- v0.1.16 (unit 15b; Alex, 16 Oct 2026 17:12): no store, no room in the reserves on the public copy - the research index keeps them
import re as _re
def _imp(group, extra=None):
    return ev(2, "MetadataImported", {"record": {"title": "Commode", "author": "anonyme", "date": "1760", "domain": "mobilier", "group": group, "pop_url": "https://pop/y", **(extra or {})},
                                      "scope": "public", "provenance_watch": [], "source_museum": "musée Condé", "source_record": "https://pop/y"})
def _val(group, extra=None):   # the validated record replaces the imported one (current_record): it carries the group, as the Workbench's does
    return ev(6, "RecordValidated", {"decision": "accepted_as_is", "record_after": {"title": "Commode", "author": "anonyme", "date": "1760", "domain": "mobilier", "group": group, "description": "Bois.", **(extra or {})}})
_res = P.public_document("X1", [base[0], _imp("mobilier"), base[2], rights_ok, _val("mobilier")], record_to_doc, "pub-test")
_gal = P.public_document("X1", [base[0], _imp("sculpture"), base[2], rights_ok, _val("sculpture")], record_to_doc, "pub-test")
check("v0.1.16: a work in the reserves is published as « En réserve » - no building, no store, no room - in its location and at the end of its text",
      _res["location"] == "En réserve" and _res["content"].endswith(" · En réserve") and not _re.search(r"CCE|Vaux|salle|Réserves \(", _res["content"] + _res["location"])
      and not P.names_a_store(_res))
check("v0.1.16: a work on display keeps its building, gallery and room - visitors need them",
      _gal["location"].startswith("Palais des Arts Réunis · Aile des Sculptures · salle ") and _gal["content"].endswith(_gal["location"]) and not P.names_a_store(_gal))
_full = canonical_record_to_doc({"ref": "X1", "title": "Commode", "group": "mobilier"}, "PUBLIC", False, "t")
check("v0.1.16: the research index keeps the full location - its builder (data/create_indexes) is untouched and still names the store and the room",
      _full["location"].startswith("Palais des Arts Réunis · Réserves (CCE Vaux-la-Rivière) · salle ") and _full["content"].endswith(_full["location"]) and P.names_a_store(_full))
_syn = P.public_document("X1", [ev(1, "ObjectRegistered", {"inventory": "MNAR-F 3", "museum": "MNAR", "isSynthetic": True}),
                                _imp("mobilier"), rights_ok, _val("mobilier", {"location": "Centre de conservation de Vaux · magasin 3 · travée 12"})], record_to_doc, "pub-test")
check("v0.1.16: a record's own reserves location (a conservation centre, its store, its bay) is published as « En réserve » too",
      _syn["location"] == "En réserve" and "Vaux" not in _syn["content"] and "travée" not in _syn["content"])
_loan_loc = "Actuellement en prêt : Rijksmuseum, Amsterdam jusqu'au 2027-02-14 — hors les murs ; de retour au Palais des Arts Réunis ensuite."
_placed_loc = "Déposé à / Placed at : chambre de commerce, Toulouse"
check("v0.1.16: a loan and a work placed elsewhere keep their public line - never « En réserve »",
      P.public_place({"location": _loan_loc, "content": "x · " + _loan_loc}) == {"location": _loan_loc, "content": "x · " + _loan_loc}
      and P.public_place({"location": _placed_loc, "content": "y · " + _placed_loc})["location"] == _placed_loc and not P.in_reserves(_loan_loc))
_echo_src = open(os.path.join(REPO, "src", "agents", "echo_v0.py"), encoding="utf-8").read()
_pats = {}
for _node in _ast.walk(_ast.parse(_echo_src)):
    if isinstance(_node, _ast.Assign) and len(_node.targets) == 1 and isinstance(_node.targets[0], _ast.Name) and _node.targets[0].id in ("_RESERVES_PART", "_LOAN_RE", "_PLACED_RE"):
        _pats[_node.targets[0].id] = _node.value.args[0].value
check("v0.1.16: the reserves rule is the visitor guide's, word for word (its three patterns, read from echo_v0.py) - what the guide says and what is published agree",
      _pats == {"_RESERVES_PART": P._RESERVES_PART.pattern, "_LOAN_RE": P._LOAN_RE.pattern, "_PLACED_RE": P._PLACED_RE.pattern} and bool(P._RESERVES_PART.flags & _re.I))
_d4 = P.decide(base + [rights_ok, validated, ev(7, "Published", {"public_doc_id": "X1", "doc_schema": 4}, P.SAGA_ACTOR)])
check("v0.1.16: DOC_SCHEMA 5 - every public copy written before (schema 4) is re-published by the timer on its own, so the text naming the store goes",
      P.DOC_SCHEMA == 5 and _d4["action"] == "republish" and "schema 4" in _d4["why"] and P.version_number(P.SAGA_VERSION) >= (0, 1, 16))   # v0.1.17: rewritten on purpose - by its numbers
import public_index_check as _pic
_rep = _pic.reserves_report([_res, _gal, {**_full, "objectId": "OLD-1"}])
check("v0.1.16: public_index_check --reserves counts the copies, those « En réserve », and names each copy that still shows a store (here the old one)",
      _rep == {"copies": 3, "en_reserve": 1, "named": ["OLD-1"]})

# ============================================================================= v0.1.17
# Old public copies are rewritten after a rule change, by the timer itself. Evidence it was needed: 10:48 and 11:01 the
# PUBLIC index held 453 copies, 0 « En réserve », and MNAR-2026.10.2's copy still named its store - a decision answered with "nothing"
# (no event) kept the object "fresh" for ever, and v0.1.9's schema refresh skipped every fresh object.
check("v0.1.17 versions compare by their numbers, never as strings: v0.1.9 < v0.1.16 < v0.1.17 (as strings 'v0.1.9' > 'v0.1.16'); the floor reads the saga's own name",
      P.version_number("publish-saga-v0.1.9-2026-10-08") == (0, 1, 9) and P.version_number("v0.1.16") == (0, 1, 16) and P.version_number("0.1.17") == (0, 1, 17)
      and P.version_number("publish-saga-v0.1.9-2026-10-08") < P.version_number("v0.1.16") < P.version_number(P.SAGA_VERSION) and "v0.1.9" > "v0.1.16"
      and P.version_number(None) is None and P.version_number("no version") is None)
check("v0.1.17 the rules floor: PUBLIC_TEXT_RULES is v0.1.16 (the reserves rule); a copy written by v0.1.15 is below it, by v0.1.16 or v0.1.17 not; an unknown writer is not judged by the floor",
      P.PUBLIC_TEXT_RULES == "v0.1.16" and P.below_floor("publish-saga-v0.1.15-2026-10-16") and not P.below_floor("publish-saga-v0.1.16-2026-10-16")
      and not P.below_floor(P.SAGA_VERSION) and not P.below_floor(None) and P.below_floor("publish-saga-v0.1.16-2026-10-16", floor="v0.1.18"))
check("v0.1.17 the version is v0.1.17 (health publish-saga-v0.1.17-2026-10-20)", P.SAGA_VERSION == "publish-saga-v0.1.17-2026-10-20")
_v15 = {**ev(7, "Published", {"public_doc_id": "X1", "doc_schema": P.DOC_SCHEMA, "saga": "publish-saga-v0.1.15-2026-10-16"}, P.SAGA_ACTOR), "writtenBy": "publish-saga-v0.1.15-2026-10-16"}
_v16 = {**ev(7, "Published", {"public_doc_id": "X1", "doc_schema": P.DOC_SCHEMA, "saga": "publish-saga-v0.1.16-2026-10-16"}, P.SAGA_ACTOR), "writtenBy": "publish-saga-v0.1.16-2026-10-16"}
_d15 = P.decide(base + [rights_ok, validated, _v15])
check("v0.1.17 a present copy written under older rules is republished as a rewrite, its why naming the writer and the floor; a copy written by v0.1.16 is current",
      _d15["action"] == "republish" and _d15.get("rewrite") is True and "publish-saga-v0.1.15-2026-10-16" in _d15["why"] and "v0.1.16" in _d15["why"]
      and P.decide(base + [rights_ok, validated, _v16])["action"] == "nothing")
check("v0.1.17 the rewrite's Published says so: rewrite true, the reason, the rules it now meets - and no refill key",
      _pp(_d15).get("rewrite") is True and _pp(_d15).get("reason") == _d15["why"] and _pp(_d15).get("rules") == "v0.1.16" and "refill" not in _pp(_d15))
check("v0.1.17 decide still governs: a stale copy whose rights were revoked is WITHDRAWN, never rewritten; a work taken down is never offered again",
      P.decide(base + [rights_ok, validated, _v15, ev(8, "RightsRevoked", {"reason": "depositor"})])["action"] == "withdraw"
      and P.decide(base + [rights_ok, validated, _v15, ev(8, "RightsRevoked", {"reason": "depositor"}), _unpub(9)])["action"] == "nothing"
      and P.fold_candidates([row("X1", "RecordValidated", 6, "2026-10-03T10:06:00Z"), {**row("X1", "Published", 7, "2026-10-03T10:07:00Z"), "doc_schema": P.DOC_SCHEMA, "writtenBy": "publish-saga-v0.1.15-2026-10-16"},
                             row("X1", "RightsRevoked", 8, "2026-10-04T10:00:00Z"), row("X1", "Unpublished", 9, "2026-10-04T10:00:30Z")]) == [])
def _prow15(o, seq, ts, wb="publish-saga-v0.1.15-2026-10-16"): return {**row(o, "Published", seq, ts), "doc_schema": P.DOC_SCHEMA, "writtenBy": wb}
_rows17 = [row("F1", "RecordValidated", 6, "2026-10-19T09:00:00Z"),                                                              # a fresh validation
           row("A1", "RecordValidated", 6, "2026-10-01T10:00:00Z"), _prow15("A1", 7, "2026-10-01T10:01:00Z"),                          # old copy, oldest
           row("B1", "RecordValidated", 6, "2026-10-02T10:00:00Z"), _prow15("B1", 7, "2026-10-02T10:01:00Z"),                          # old copy
           row("L1", "RecordValidated", 6, "2026-09-30T10:00:00Z"), _prow15("L1", 7, "2026-09-30T10:01:00Z"),                          # old copy, oldest of all...
           row("L1", "ProvenanceAssessed", 8, "2026-10-16T10:00:00Z"),                                                                 # ...with a decision answered with nothing
           row("C1", "RecordValidated", 6, "2026-10-03T10:00:00Z"), _prow15("C1", 7, "2026-10-03T10:01:00Z", P.SAGA_VERSION)]         # current copy
_c17 = P.fold_candidates(_rows17)
check("v0.1.17 the timer's order: fresh decisions first (F1, and L1's unanswered reading), then the rewrites, OLDEST copy first (L1, A1, B1); a current copy (C1) is not offered",
      [(c["ref"], bool(c.get("rewrite"))) for c in _c17] == [("F1", False), ("L1", False), ("L1", True), ("A1", True), ("B1", True)])
check("v0.1.17 the bug v0.1.9 had: a decision answered with nothing (L1's provenance reading) no longer hides the old copy - v0.1.16's fold never offered L1's copy",
      any(c["ref"] == "L1" and c.get("rewrite") for c in _c17))
_sp = P.start_spec({"ref": "MNAR-2026.10.2", "seq": 57, "rewrite": True})
check("v0.1.17 idempotent ids: a rewrite is pub-<ref>-<seq>-rewrite-v<floor> with {ref, rewrite: true} - the same copy always gives the same id; a later floor gives a new one",
      _sp == ("pub-MNAR-2026.10.2-57-rewrite-v0.1.16", {"ref": "MNAR-2026.10.2", "rewrite": True}) and P.start_spec({"ref": "MNAR-2026.10.2", "seq": 57, "rewrite": True}) == _sp
      and P.floor_tag("v0.1.18") == "v0.1.18" and P.floor_tag() == "v0.1.16")
check("v0.1.17 the pace setting: absent or not a number -> 10; 0 pauses; held to 0..20 (the pass's window)",
      P.REWRITES_PER_SCAN == 10 and P.rewrites_per_scan(None) == 10 and P.rewrites_per_scan("") == 10 and P.rewrites_per_scan("abc") == 10
      and P.rewrites_per_scan("0") == 0 and P.rewrites_per_scan("7") == 7 and P.rewrites_per_scan("99") == 20 and P.rewrites_per_scan("-3") == 0)
check("v0.1.17 the estimate: 600,000 copies at 10 a pass every 30 s take 500 hours (about 21 days); paused, never",
      abs(P.rewrite_hours(600000) - 500.0) < 1e-9 and P.rewrite_hours(600000, 0) == float("inf") and abs(P.rewrite_hours(1200, 10) - 1.0) < 1e-9)
check("v0.1.17 stale_copies (what the check counts): the public copies under older rules, oldest first - a withdrawn work and a current copy are not in it",
      [c["ref"] for c in P.stale_copies(_rows17)] == ["L1", "A1", "B1"] and all(c["written_by"] == "publish-saga-v0.1.15-2026-10-16" for c in P.stale_copies(_rows17)))
# wiring (function_app.py, read): the scan reads the writer, paces the rewrites, and the health says the floor and the pace
_ps = _fa_src.get("publish_scan") or ""
check("wiring v0.1.17 (function_app.py, read): the timer's query reads writtenBy and the payload's saga; REWRITES comes from PUBLISH_REWRITES_PER_SCAN through publishing.rewrites_per_scan; "
      "publish_scan skips a rewrite once REWRITES have started this pass and counts only rewrites against it; the health shows public_text_rules and rewrites_per_scan",
      "c.writtenBy, c.payload.saga FROM c" in (_fa_src.get("scan_candidates") or "")
      and 'REWRITES = publishing.rewrites_per_scan(os.environ.get("PUBLISH_REWRITES_PER_SCAN"))' in _fa
      and 'if c.get("rewrite") and rewrites >= REWRITES:' in _ps and "rewrites += 1" in _ps and "iid, start_input = publishing.start_spec(c)" in _ps
      and '"public_text_rules": publishing.PUBLIC_TEXT_RULES' in (_fa_src.get("health") or "") and '"rewrites_per_scan": REWRITES' in (_fa_src.get("health") or ""))
_bicep = open(os.path.join(os.path.dirname(os.path.dirname(FUNCS)), "infra", "bicep", "main.bicep"), encoding="utf-8").read()
check("v0.1.17 the production templates set the pace with its default (main.bicep: PUBLISH_REWRITES_PER_SCAN: '10', beside PUBLISH_POLL_SECONDS)",
      f"PUBLISH_REWRITES_PER_SCAN: '{P.REWRITES_PER_SCAN}'" in _bicep and _bicep.index("PUBLISH_POLL_SECONDS: '30'") < _bicep.index("PUBLISH_REWRITES_PER_SCAN"))


_STORE_AT = "Palais des Arts Réunis · Réserves (CCE Vaux-la-Rivière) · salle 04"


def _old_copy(store, index, ref, written_by="publish-saga-v0.1.15-2026-10-16", schema=4, in_reserves=True, answered_with_nothing=True):
    """MNAR-2026.10.2 as the ledger held it: a copy written by v0.1.15 under schema 4, naming its store; then a decision the sequence
    answered with nothing (a provenance reading on a public work) - the object stays 'fresh' and its run is long completed."""
    evs = _work_events(ref)
    if in_reserves:                                    # a group with no gallery wing: the demo places the work in the reserves
        rec = {**evs[1]["payload"]["record"], "group": "non exposé"}
        evs[1] = {**evs[1], "payload": {**evs[1]["payload"], "record": rec}}; evs[3] = {**evs[3], "payload": {**evs[3]["payload"], "record_after": rec}}
    for x in evs:
        store.add(x)
    doc = P.public_document(ref, evs, record_to_doc)
    old = doc if doc.get("location") != P.PUBLIC_RESERVES else \
        {**doc, "location": _STORE_AT, "content": str(doc.get("content") or "").replace(P.PUBLIC_RESERVES, _STORE_AT)}   # written before the reserves rule
    index.docs[old["id"]] = _json.loads(_json.dumps(old))
    pay = {**P.published_payload(ref, P.decide(evs), doc, f"pub-{ref}-4", _OLD), "doc_schema": schema, "saga": written_by}
    store.add({**_evt(ref, 5, "Published", pay, P.SAGA_ACTOR), "writtenBy": written_by})
    if answered_with_nothing:
        store.add(_evt(ref, 6, "ProvenanceAssessed", {"grade": "incomplet", "chain": []}, AGENT))
    return old


_st17, _ix17 = _Store(), _Index()
_lion = _old_copy(_st17, _ix17, "MNAR-2026.10.2")
check("v0.1.17 drill: the evidence reproduced - the copy names its store (public_index_check --reserves would list it), and the object's latest decision is newer than the copy",
      P.names_a_store(_ix17.docs[P.safe_key("MNAR-2026.10.2")]) and P.fold_candidates(_st17.scan_rows())[0] == {"ref": "MNAR-2026.10.2", "seq": 6})
_seq17 = _Seq(_st17, _ix17)
_seq17.status["pub-MNAR-2026.10.2-6"] = _COMPLETED                 # the provenance reading's run: answered with nothing, long ago
_seq17.tick(30.0); _seq17.run_until(34.0)
_lion_doc = _ix17.docs[P.safe_key("MNAR-2026.10.2")]
_lion_new = [e for e in _st17.events("MNAR-2026.10.2") if e["seq"] > 6]
check("v0.1.17 drill: one pass of the timer rewrites it - the copy says « En réserve », names no store; one new Published (rewrite, v0.1.17), started as pub-MNAR-2026.10.2-5-rewrite-v0.1.16",
      _lion_doc.get("location") == P.PUBLIC_RESERVES and not P.names_a_store(_lion_doc) and len(_lion_new) == 1 and _lion_new[0]["type"] == "Published"
      and _lion_new[0]["payload"].get("rewrite") is True and _lion_new[0]["writtenBy"] == P.SAGA_VERSION
      and [i for _t, i, _x in _seq17.starts] == ["pub-MNAR-2026.10.2-5-rewrite-v0.1.16"])
_seq17.tick(60.0); _seq17.run_until(64.0); _seq17.tick(90.0)
check("v0.1.17 drill: rewritten once - the next passes start nothing more for it (the copy is current, and its Published answers the old reading too)",
      len(_seq17.starts) == 1 and P.fold_candidates(_st17.scan_rows()) == [])
# the pace: 25 old copies and 3 fresh validations; 10 rewrites a pass, the fresh ones never held back; a failed rewrite is started again by a later pass
_st25, _ix25 = _Store(), _Index()
for _i in range(25):
    _old_copy(_st25, _ix25, f"OLD-{_i:02d}", answered_with_nothing=False, in_reserves=False)
for _i in range(3):
    for _x in _work_events(f"NEW-{_i}"):
        _st25.add(_x)
_seq25 = _Seq(_st25, _ix25); _seq25.fail_once.add("pub-OLD-00-5-rewrite-v0.1.16")
_seq25.tick(30.0)
_p1 = [i for t, i, _x in _seq25.starts if t == 30.0]
check("v0.1.17 pace: the first pass starts the 3 fresh validations and exactly 10 rewrites, oldest first (OLD-00..OLD-09)",
      sum(1 for i in _p1 if i.startswith("pub-NEW-")) == 3 and [i for i in _p1 if "-rewrite-" in i] == [f"pub-OLD-{k:02d}-5-rewrite-v0.1.16" for k in range(10)])
for _k in range(2, 8):
    _seq25.run_until(30.0 * _k); _seq25.tick(30.0 * _k)
_seq25.run_until(30.0 * 8 + 5)
_per_pass = {}
for t, i, _x in _seq25.starts:
    if "-rewrite-" in i: _per_pass[t] = _per_pass.get(t, 0) + 1
_left = [c for c in P.fold_candidates(_st25.scan_rows()) if c.get("rewrite")]
check(f"v0.1.17 pace: no pass starts more than 10 rewrites ({sorted(_per_pass.values())}); the failed rewrite (OLD-00) is started again by a later pass and done; after 8 passes all 25 are rewritten",
      max(_per_pass.values()) == 10 and sum(1 for _t, i, _x in _seq25.starts if i == "pub-OLD-00-5-rewrite-v0.1.16") == 2 and _left == []
      and all(sum(1 for e in _st25.events(f"OLD-{k:02d}") if e["type"] == "Published" and e["payload"].get("rewrite")) == 1 for k in range(25)))
_seq0 = _Seq(_Store(), _Index(), rewrites=0)
_st0 = _seq0.store
for _i in range(3):
    _old_copy(_st0, _seq0.index, f"OLD-{_i:02d}", answered_with_nothing=False)
_seq0.tick(30.0)
check("v0.1.17 pace 0 pauses the rewrites: nothing is started", _seq0.starts == [])
# the check tells the truth (data/public_index_check.py --reserves): what happens to each copy that still names a store
_fate_old = _pic.reserves_fate(_st17.events("MNAR-2026.10.2")[:6])           # the ledger as it was before the drill's rewrite
_cur = _work_events("CUR-1"); _cur_rec = {**_cur[1]["payload"]["record"], "description": "Bronze. Conservé en Storage (CCE Vaux-la-Rivière) avant 2026."}
_cur[1] = {**_cur[1], "payload": {**_cur[1]["payload"], "record": _cur_rec}}; _cur[3] = {**_cur[3], "payload": {**_cur[3]["payload"], "record_after": _cur_rec}}
_cur_pub = {**_evt("CUR-1", 5, "Published", {**P.published_payload("CUR-1", P.decide(_cur), {"id": "CUR-1"}, "i", _OLD)}, P.SAGA_ACTOR), "writtenBy": P.SAGA_VERSION}
_fate_cur = _pic.reserves_fate(_cur + [_cur_pub])
_fate_gone = _pic.reserves_fate(_cur + [_cur_pub, _evt("CUR-1", 6, "RightsRevoked", {"reason": "x"}, AGENT), _evt("CUR-1", 7, "Unpublished", {"reason": "x"}, P.SAGA_ACTOR)])
check("v0.1.17 public_index_check --reserves says what will happen to each copy that names a store: an old copy is 'rewritten by the scan' (the writer and the floor named); "
      "a copy already written under today's rules is 'NOT covered by the floor' (the rule itself must change); a work the ledger no longer holds public is a leak",
      _fate_old.startswith("rewritten by the scan") and "publish-saga-v0.1.15-2026-10-16" in _fate_old
      and _fate_cur.startswith("NOT covered by the floor") and P.SAGA_VERSION in _fate_cur and _fate_gone.startswith("not public in the ledger"))
_lines = _pic.reserves_lines({"copies": 453, "en_reserve": 0, "named": ["MNAR-2026.10.2"]}, {"MNAR-2026.10.2": _fate_old})
check("v0.1.17 the check's lines: the count line as before, then each named copy with its fate - no more 'the timer re-publishes it' printed blindly",
      _lines[0] == f"PUBLIC index {_pic.PUBLIC_INDEX}: 453 copies · 0 « En réserve » · 1 still name a store or a room"
      and _lines[1].startswith("  MNAR-2026.10.2   rewritten by the scan") and not any("the timer re-publishes it" in x for x in _lines))
_stale_line = _pic.stale_line(P.stale_copies(_rows17), per_scan=10)
check("v0.1.17 --stale: the number of public copies under older rules and how long the timer takes at its pace",
      _stale_line.startswith("public copies written under rules older than v0.1.16: 3") and "10 a pass" in _stale_line)

check(f"network v0.1.15: the refill checks opened no socket ({len(_net)} attempt(s) refused){' - ' + '; '.join(_net[:3]) if _net else ''}", not _net)

print(f"\n{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
