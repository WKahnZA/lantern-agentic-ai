"""publishing.py - Lantern (sample museum: MNAR) - the publishing sequence's rules (tracker E-06, ADR-004, ADR-013)

Pure functions, no Azure imports: what the orchestration in function_app.py decides is decided HERE, so it can be unit-tested
offline (tests/test_publishing.py) and read by a judge in one file.

The rule the museum set (ADR-013): nothing reaches the public without
    (1) a curator's signature            - the latest RecordValidated,
    (2) a clearing rights decision       - the latest RightsDetermined whose text licence is publishable,
    (3) no open provenance flag          - a watch term read by a person with no objection; a person's "flag" blocks,
    (4) no open content flag             - ContentFlagged without a later ContentCleared blocks (E-20),
    (5) the object still in the collection - ObjectStatusChanged to anything but IN_COLLECTION withdraws (v5.11),
and the sequence is the ONLY writer of Published / Unpublished. A correction after publication (a RecordValidated newer than
the last Published) re-publishes; a revocation (RightsRevoked, Withdrawn, a blocking rights decision, a provenance flag, the
object leaving) withdraws. Everything is derived from the object's events - nothing is stored but events.
v0.1.15: the public index refills itself - a work the ledger holds public whose copy is missing from the PUBLIC index (a lost or
emptied index) is written again by the same path (refill_candidates, decide(copy_missing=True)), practical information first.
"""
from __future__ import annotations
import datetime, re

RIGHTS_TEXT_OK = ("PUBLIC_DOMAIN", "IN_COPYRIGHT", "QUARANTINE_IMAGE_RIGHTS", "LICENSED_PUBLIC")   # LICENSED_PUBLIC (5 Oct): the museum's own practical information, rule R0   # mirrors the Workbench (text may publish; media is separate)
SAGA_ACTOR = {"type": "system", "id": "publishing-sequence", "display": "Publishing sequence"}


def safe_key(ref) -> str:
    """The public copy's document key. Azure AI Search keys allow letters, digits, '_', '-' and '=' only - an intake inventory
    number such as 'MNAR-2026.10.2' carries dots, which the index refused on the first live run (5 Oct 2026: Saint Thomas,
    M1111160005414, published; the lion did not). objectId keeps the real reference; only the key is made safe."""
    return re.sub(r"[^A-Za-z0-9_\-=]", "_", str(ref))
SAGA_VERSION = "publish-saga-v0.1.17-2026-10-20"   # v0.1.17 (unit 44; Alex, 20 Oct 2026 11:08: "Fix it properly (44)"): old public copies are rewritten after a rule change, by the timer itself - PUBLIC_TEXT_RULES names the oldest saga version whose public text is still valid; every public copy written by an older version (its Published event's writtenBy), or under an older DOC_SCHEMA, is offered as a REWRITE even when a decision the sequence answered with nothing is newer than the copy (that is what kept MNAR-2026.10.2's copy naming its store after v0.1.16); paced (PUBLISH_REWRITES_PER_SCAN, default 10 a pass), oldest copies first, one instance per copy and floor (pub-<ref>-<seq>-rewrite-v<floor>)
# v0.1.16 line kept: SAGA_VERSION = "publish-saga-v0.1.16-2026-10-16"   # v0.1.16 (unit 15b; Alex, 16 Oct 2026 17:12): the public copy never names a store or a room in the reserves - a work in the reserves is « En réserve » in its location and its text (the visitor guide's own rule, echo_v0.in_reserves); DOC_SCHEMA 5 re-publishes every copy written before. The research index and the ledger keep the full location.
# v0.1.15 line kept: SAGA_VERSION = "publish-saga-v0.1.15-2026-10-16"   # v0.1.15 (decisions page 9l; built 15 Oct night, rebuilt 16 Oct): the public index refills itself - once per pass the timer reads the PUBLIC index's ids (pages of 1,000); a work the ledger holds public (its latest Published newer than any Unpublished) whose copy is missing is republished by the normal path - one new Published event, the ledger stays append-only - and decide() runs on the object's events as for any decision, so a withdrawn or blocked work is never re-added; a failed id read changes nothing; practical information (record_type info) is refilled first, and only a refill's Published event carries "refill" and a "reason" (REFILL_REASON) · v0.1.14 (13 Oct, rule v0.5.2): the deposit field is a PLACE (Joconde's Lieu de dépôt) - the credit « Dépôt / On deposit » only for a deposit received (« Dépôt de l'Etat »), and a work the museum placed elsewhere says where it is (« Déposé à / Placed at : chambre de commerce, Toulouse ») as its location, never a gallery room; DOC_SCHEMA 4 so the timer refreshes the public copies · v0.1.13 (13 Oct): the deposit mention reads a deposit as the rights rule v0.5.1 does - a clause that begins with "dépôt"/"depot" or says "en dépôt", never one that states a prohibition: the musée Condé's « interdiction de prêt et de dépôt » (the condition of the duc d'Aumale's gift) no longer prints « Dépôt / On deposit : Interdiction de prêt et de dépôt »; DOC_SCHEMA stays 3 - v0.1.12 never went live, so the one refresh carries the corrected text · v0.1.12 (13 Oct, Alex: deposits behave as in a live museum): a deposited work's public copy names the deposit in its text, in the record's words ("Dépôt / On deposit : Dépôt du musée du Louvre 1937" - Code du patrimoine L. 451-9 ff.: the deposit contract fixes the mentions in the documentation); DOC_SCHEMA 3, so the timer republishes every public copy written before it · v0.1.11 (13 Oct, Alex's decision A): a person's withdrawal holds until a person validates the record again - it can then be republished; a withdrawal made before the first publication now holds too (it was ignored) · v0.1.10: after acting, a run reads the decision once more and runs again if a decision landed while it was in flight (a rights block during a publication could leave the copy public against the rule - found writing ADR-004); one run per object at a time; a compensation logs PublishCompensated, so the alert can tell it from a planned withdrawal · v0.1.9: v0.1.9: the public copy carries the inventory number (the label's number - 8 of 9 false refusals on the first live run asked for it) and a DOC_SCHEMA: a copy written under an older schema is republished by the timer, so a new field reaches the whole public set by itself · v0.1.8: the public copy says whether the visitor may download the photograph free of charge (image_open: public-domain work + an open photograph - the open-access tier of the licence rules); a photograph licence attached after publication republishes the copy · v0.1.7: a status change that keeps the record public (a loan, a theft kept public) republishes the copy, and the public record says where the work is ·  v0.1.6: the timer's window counts starts, newest decision first (INFO-0024 starved 2 h) · v0.1.5: the public document built by public_doc.record_to_doc (one schema; the function's own copy had dropped record_type · category · valid_to · the English text) · v0.1.3: Trace's watch counts · v0.1.4: practical information (record_type info, LICENSED_PUBLIC) publishes like a record, with record_type/category/valid_to
CORPUS_VERSION_PREFIX = "pub"
REFILL_REASON = "refill — missing from the public index"   # v0.1.15: the "reason" on a refill's Published event - the only Published event that carries one
REFILL_GRACE_S = 60       # v0.1.15: a copy whose Published event is younger than this is never judged missing (the index shows a new document after a short delay)
INFO_RECORD_TYPE = "info"                                  # v0.1.15: practical information, as its registration and its public copy say (record_type)
REGISTRATION_TYPES = ("ObjectRegistered", "MetadataImported")   # v0.1.15: the events that carry record_type (data/load_info.py writes it on both)
ID_PAGE = 1000            # v0.1.15: the PUBLIC index's ids are read in pages of 1,000 - the service's largest page ($skip stops at 100,000)
PUBLIC_TEXT_RULES = "v0.1.16"  # v0.1.17: the oldest saga version whose PUBLIC TEXT is still valid. Bump it with any release that changes
                                 # what a public copy says or holds (privacy, wording, languages, fields); the timer then rewrites every older copy by
                                 # itself. v0.1.16 is the reserves rule (« En réserve », unit 15b). Compared by numbers, never as strings (v0.1.9 < v0.1.16).
REWRITES_PER_SCAN = 10           # v0.1.17: rewrites started per pass of the timer (every 30 s) - PUBLISH_REWRITES_PER_SCAN overrides; 0 pauses them; at
                                 # most 20 (the pass's window). Fresh decisions and refills come first and are never held back by rewrites.
DOC_SCHEMA = 5            # v0.1.16 (16 Oct 2026, unit 15b): 5 = a work in the reserves is « En réserve » - no store, no room (the timer re-publishes every copy written under 4 or older)
# v0.1.14 line kept: DOC_SCHEMA = 4            # v0.1.14 (13 Oct 2026): 4 = the credit only for a deposit received; a work placed elsewhere says where it is (location line, no gallery room) · v0.1.12: 3 = a deposited work's text names the deposit (v0.1.13 keeps 3: schema 3 was never written live) · v0.1.9: bump when the public document gains a field or its text changes; the timer republishes every public copy written under an older schema (1 = before image_open and inventory; 2 = before the deposit mention)


def _seq(e) -> int:
    return int(e.get("seq") or 0)


def _latest(events, etype):
    xs = [e for e in events if e.get("type") == etype]
    return max(xs, key=_seq) if xs else None


def text_publishable(rd) -> bool:
    """A rights decision clears the TEXT when its licence code says so (Cachet v0.1+ / a person), else by status (v0 events)."""
    if not rd:
        return False
    p = rd.get("payload") or {}
    code = p.get("metadata_licence_code")
    if code:
        return code == "TEXT_PUBLISHABLE"
    return (p.get("rights_status") or "") in RIGHTS_TEXT_OK


def media_publishable(rd) -> bool:
    p = (rd or {}).get("payload") or {}
    return p.get("media_licence_code") == "MEDIA_SEPARATE" and bool(p.get("media_cleared"))   # a photograph needs its own clearing (not in v0.1)


def open_licence_attached(events: list[dict]) -> bool:
    """A photograph attached under an open licence: a MediaAttached event carrying a licence - written by the intake form, or once
    by data/attach_open_licences.py from the open-licence list (8 Oct 2026: every layer reads the ledger; the file is a fallback)."""
    return any(e.get("type") == "MediaAttached" and bool((e.get("payload") or {}).get("licence")) for e in events)


def photograph_open(events: list[dict], rd) -> bool:
    """May the museum give the photograph away? An open licence attached to it, or the museum's own photograph cleared on the rights
    decision. Mirrors src/agents/licensing.photograph_open - tests/test_publishing.py compares the two on every case."""
    return open_licence_attached(events) or media_publishable(rd)


def image_open(events: list[dict], rd) -> bool:
    """v0.1.8: the public copy says whether the visitor may download the photograph free of charge with the credit line - the
    open-access tier of the licence rules (a public-domain work + an open photograph), decided here from the same facts, so the
    guide's line and the rights officer's register never disagree."""
    return ((rd or {}).get("payload") or {}).get("rights_status") == "PUBLIC_DOMAIN" and photograph_open(events, rd)


def version_number(v) -> tuple[int, ...] | None:
    """v0.1.17: a saga version as numbers - (0, 1, 16) from "publish-saga-v0.1.16-2026-10-16", "v0.1.16" or "0.1.16"; None when there is
    none. Versions are compared by their numbers, never as strings: "v0.1.9" < "v0.1.16"."""
    m = re.search(r"v?(\d+)\.(\d+)(?:\.(\d+))?", str(v or ""))
    if not m:
        return None
    return tuple(int(x) for x in m.groups() if x is not None)


def below_floor(written_by, floor: str = PUBLIC_TEXT_RULES) -> bool:
    """v0.1.17: was this public copy written by a saga version older than the public-text rules? An unknown writer is not judged here
    (the schema check still applies: a copy with no doc_schema counts as schema 1)."""
    n, f = version_number(written_by), version_number(floor)
    return n is not None and f is not None and n < f


def rewrites_per_scan(value=None) -> int:
    """v0.1.17: the timer's pace for rewrites - the PUBLISH_REWRITES_PER_SCAN setting, REWRITES_PER_SCAN when absent or not a number,
    held to 0..20 (0 pauses the rewrites; 20 is the pass's whole window)."""
    try:
        n = REWRITES_PER_SCAN if value is None or str(value).strip() == "" else int(str(value).strip())
    except ValueError:
        n = REWRITES_PER_SCAN
    return max(0, min(20, n))


def floor_tag(floor: str = PUBLIC_TEXT_RULES) -> str:
    """v0.1.17: the floor as it appears in a rewrite's instance id - "v0.1.16"."""
    n = version_number(floor)
    return "v" + ".".join(str(x) for x in n) if n else "v0"


def gate(events: list[dict]) -> dict:
    """Evaluate the five conditions. Returns {ready, blocked_by: [...], validated_seq, rights_seq, state}."""
    evs = sorted(events, key=_seq)
    blocked = []
    validated = _latest(evs, "RecordValidated")
    if not validated:
        blocked.append("no_curator_signature")
    rd = _latest(evs, "RightsDetermined")
    if not rd:
        blocked.append("no_rights_decision")
    elif not text_publishable(rd):
        blocked.append(f"rights_{(rd.get('payload') or {}).get('rights_status', 'UNKNOWN')}")
    revoked = _latest(evs, "RightsRevoked")
    if revoked and (not rd or _seq(revoked) > _seq(rd)):
        blocked.append("rights_revoked")
    imported = _latest(evs, "MetadataImported")
    watch = list(((imported or {}).get("payload") or {}).get("provenance_watch") or [])
    # v0.1.3: Trace's research (ProvenanceAssessed) raises the same guard - a watch term in a chain link, or a gap that touches
    # 1933-1945 - and a reading older than the assessment that raised it does not count: the person must read the new chain.
    assessed = _latest(evs, "ProvenanceAssessed"); ap = (assessed or {}).get("payload") or {}
    raised_seq = 0
    touches = any(g.get("touches_1933_1945") for g in (ap.get("gaps") or []) if isinstance(g, dict))
    if assessed and (ap.get("watch") or touches):
        watch = sorted(set(watch) | set(ap.get("watch") or []) | ({"1933-1945"} if touches else set()))
        raised_seq = _seq(assessed)
    pr = _latest(evs, "ProvenanceReviewed")
    if pr and ((pr.get("payload") or {}).get("outcome") == "flagged"):
        blocked.append("provenance_flagged")
    elif watch and (not pr or _seq(pr) < raised_seq):
        blocked.append("provenance_unread")
    cf = _latest(evs, "ContentFlagged"); cc = _latest(evs, "ContentCleared")
    if cf and (not cc or _seq(cc) < _seq(cf)):
        blocked.append("content_flagged")
    osc = _latest(evs, "ObjectStatusChanged")
    coll = ((osc or {}).get("payload") or {}).get("collection_status") if osc else "IN_COLLECTION"
    keep_public = bool(((osc or {}).get("payload") or {}).get("keep_public")) if osc else False
    if coll and coll != "IN_COLLECTION" and not keep_public:
        blocked.append(f"left_collection_{coll}")
    withdrawn = _latest(evs, "Withdrawn")
    published = _latest(evs, "Published"); unpublished = _latest(evs, "Unpublished")
    is_public = bool(published) and (not unpublished or _seq(unpublished) < _seq(published))
    if withdrawn and (not validated or _seq(withdrawn) > _seq(validated)):   # v0.1.11 (Alex, 13 Oct: option A): a person's withdrawal holds until
        blocked.append("withdrawn_by_person")                              # a person validates the record again (ADR-013: the ladder can be climbed again); before the first publication too
    status_seq = _seq(osc) if osc else 0           # v0.1.7: the latest status change (a loan, a return, a theft kept public) - the public copy must say it
    doc_schema = int(((published or {}).get("payload") or {}).get("doc_schema") or 1) if published else 0   # v0.1.9: the schema the public copy was written under
    written_by = ((published or {}).get("writtenBy") or ((published or {}).get("payload") or {}).get("saga")) if published else None   # v0.1.17: the saga version that wrote it
    media = [e for e in evs if e.get("type") == "MediaAttached" and (e.get("payload") or {}).get("licence")]
    media_seq = _seq(max(media, key=_seq)) if media else 0   # v0.1.8: a photograph licence attached after publication - the copy must say the image is free
    return {"ready": not blocked, "blocked_by": blocked, "validated_seq": _seq(validated) if validated else 0,
            "rights_seq": _seq(rd) if rd else 0, "is_public": is_public, "published_seq": _seq(published) if published else 0,
            "status_seq": status_seq, "media_seq": media_seq, "doc_schema": doc_schema, "written_by": written_by, "last_seq": _seq(evs[-1]) if evs else 0}


def decide(events: list[dict], copy_missing: bool = False) -> dict:
    """What the sequence should do for this object now: publish · republish · withdraw · nothing (+ why).
    - publish:   gate ready and not public
    - republish: gate ready, public, and a RecordValidated or RightsDetermined newer than the last Published (a correction)
    - withdraw:  public and the gate no longer holds (rights blocked/revoked, provenance flagged, content flagged, left, withdrawn)
    - nothing:   otherwise (blocked and not public → the Workbench already shows why; or public and unchanged)
    v0.1.15: copy_missing=True (the timer found no copy in the PUBLIC index) turns "public copy is current" into a refill - a republish
    marked refill, why REFILL_REASON. It changes nothing else: a work the gate no longer clears is withdrawn, a work the ledger does not
    hold public is decided as before, and any other reason to republish keeps its own why.
    v0.1.17: a copy written by a saga version older than PUBLIC_TEXT_RULES (or under an older DOC_SCHEMA) is republished as a REWRITE
    (rewrite: True, its why naming the writer and the floor). A withdrawal still comes first: a work the gate no longer clears never
    gets a copy back."""
    g = gate(events)
    if g["ready"] and not g["is_public"]:
        return {"action": "publish", "why": "validated, rights clear, no open flag", **g}
    if g["ready"] and g["is_public"]:
        if max(g["validated_seq"], g["rights_seq"]) > g["published_seq"]:
            return {"action": "republish", "why": "a decision newer than the public copy (correction)", **g}
        if g["status_seq"] > g["published_seq"]:        # v0.1.7: on loan / back from loan / kept public - the copy says where the work is
            return {"action": "republish", "why": "the object's status changed and the record stays public (loan, return)", **g}
        if g["media_seq"] > g["published_seq"]:         # v0.1.8: the photograph's licence arrived after the copy - the visitor may now download it
            return {"action": "republish", "why": "a photograph licence attached after the public copy (the image is free to use)", **g}
        if g["doc_schema"] < DOC_SCHEMA:                # v0.1.9: the copy was written under an older schema - it lacks a field the guide now reads
            return {"action": "republish", "why": f"the public copy was written under schema {g['doc_schema']}; the current one is {DOC_SCHEMA}", "rewrite": True, **g}
        if below_floor(g["written_by"]):                # v0.1.17 (unit 44): written by a version older than the public-text rules - rewrite it under today's
            return {"action": "republish", "why": f"the public copy was written by {g['written_by']}, older than the public-text rules {PUBLIC_TEXT_RULES}", "rewrite": True, **g}
        if copy_missing:                                # v0.1.15: the ledger holds it public but the index has lost its copy - write it again
            return {"action": "republish", "why": REFILL_REASON, "refill": True, **g}
        return {"action": "nothing", "why": "public copy is current", **g}
    if g["is_public"] and not g["ready"]:
        return {"action": "withdraw", "why": ", ".join(g["blocked_by"]), **g}
    return {"action": "nothing", "why": "blocked: " + ", ".join(g["blocked_by"]), **g}


def current_record(events: list[dict]) -> dict:
    """The validated record: the latest RecordValidated.record_after, else the imported record (the sequence never publishes an
    unvalidated record - gate() guarantees a RecordValidated exists before this is used for a public copy)."""
    evs = sorted(events, key=_seq)
    imported = _latest(evs, "MetadataImported")
    rec = dict(((imported or {}).get("payload") or {}).get("record") or {})
    for e in evs:
        if e.get("type") == "RecordValidated" and (e.get("payload") or {}).get("record_after"):
            rec = dict(e["payload"]["record_after"])
    if any(e.get("type") == "MediaAttached" for e in evs):
        rec["has_image"] = True
    rec = with_loan_note(rec, evs)
    return rec


def loan_state(events: list[dict]) -> dict | None:
    """v0.1.7: the latest ObjectStatusChanged when it says ON_LOAN (the loan's borrower, venue, city/country, dates, agreement), else None."""
    osc = _latest(sorted(events, key=_seq), "ObjectStatusChanged")
    p = (osc or {}).get("payload") or {}
    if not osc or p.get("collection_status") != "ON_LOAN":
        return None
    return {k: p.get(k) for k in ("borrower", "venue", "city", "country", "loan_from", "until", "agreement")} | {"seq": _seq(osc), "ts": osc.get("ts")}


def with_loan_note(rec: dict, events: list[dict]) -> dict:
    """The public record of a work on loan says so in its location - in French (the records' language); the guide answers in the
    visitor's language from it. The original location is kept beside it and comes back when the work returns."""
    loan = loan_state(events)
    if not loan:
        return rec
    where = ", ".join(x for x in (loan.get("venue"), loan.get("city"), loan.get("country")) if x) or (loan.get("borrower") or "")
    until = f" jusqu'au {loan['until']}" if loan.get("until") else ""
    out = dict(rec)
    out["location_home"] = rec.get("location")
    out["location"] = f"Actuellement en prêt : {where}{until} — hors les murs ; de retour au Palais des Arts Réunis ensuite.".replace("  ", " ")
    out["on_loan"] = {k: v for k, v in loan.items() if k in ("borrower", "venue", "city", "country", "loan_from", "until")}
    return out


# ----------------------------------------------------------------------------- v0.1.16 (unit 15b): no store, no room in the reserves
# The visitor guide's rule, word for word (src/agents/echo_v0.py - test_publishing checks the three patterns agree). A store's name and
# its room are staff knowledge: the research index (data/create_indexes) and the ledger keep them; only the public copy changes.
_RESERVES_PART = re.compile(r"^(?:en\s+)?r[ée]serves?\b|^centre\s+de\s+conservation\b|^cce\b|^storage\b", re.I)
_LOAN_RE = re.compile(r"^Actuellement en prêt\s*:\s*(?P<where>.+?)(?:\s+jusqu'au\s+(?P<until>.+?))?\s*—\s*hors les murs\s*;\s*de retour au Palais des Arts Réunis ensuite\.?$")
_PLACED_RE = re.compile(r"^Déposé à\s*/\s*Placed at\s*:\s*(?P<place>.+)$")
PUBLIC_RESERVES = "En réserve"


def in_reserves(location) -> bool:
    """True when a location puts the work in the reserves (any part: « Réserves (…) », « Réserves », « En réserve », a conservation
    centre, CCE, Storage) - a loan or a work placed elsewhere never is. echo_v0.in_reserves, the same lines."""
    loc = " ".join(str(location or "").split())
    if not loc or _LOAN_RE.match(loc) or _PLACED_RE.match(loc):
        return False
    return any(_RESERVES_PART.match(p.strip()) for p in loc.split(" · "))


def public_place(doc: dict) -> dict:
    """The public copy of a work in the reserves says « En réserve » - no building, no store, no room - in its location and at the end
    of its text (record_to_doc ends the text with the location). A work on display keeps its building, gallery and room (visitors need
    them); a loan and a work placed elsewhere keep their public line."""
    loc = doc.get("location") or ""
    if not in_reserves(loc):
        return doc
    content = str(doc.get("content") or "")
    content = content[: -len(loc)] + PUBLIC_RESERVES if content.endswith(loc) else content.replace(loc, PUBLIC_RESERVES)
    return {**doc, "location": PUBLIC_RESERVES, "content": content}


def names_a_store(doc: dict) -> bool:
    """Does a public copy still name a store or a room in the reserves (one written before schema 5)? public_index_check --reserves."""
    parts = [p.strip() for p in (str(doc.get("location") or "") + " · " + str(doc.get("content") or "")).split(" · ")]
    return any(p and p != PUBLIC_RESERVES and _RESERVES_PART.match(p) for p in parts)


def public_document(ref: str, events: list[dict], record_to_doc, corpus_version: str | None = None) -> dict:
    """The public copy: ONLY the validated record and the clearing rights decision - never a proposal, never a staff note.
    record_to_doc is data/create_indexes.record_to_doc (one schema for both indexes)."""
    evs = sorted(events, key=_seq)
    rec = current_record(evs); rec = {**rec, "ref": ref}
    registered = _latest(evs, "ObjectRegistered") or {}
    if not rec.get("inventory"):                                                  # v0.1.9: the inventory number lives on the registration (the intake form) or in the imported record
        rec["inventory"] = (registered.get("payload") or {}).get("inventory") or ""
    imported = _latest(evs, "MetadataImported") or {}
    synthetic = bool(((registered.get("payload") or {}).get("isSynthetic")))
    rd = _latest(evs, "RightsDetermined") or {}
    rp = rd.get("payload") or {}
    doc = record_to_doc(rec, "PUBLIC", synthetic, corpus_version or f"{CORPUS_VERSION_PREFIX}-{datetime.date.today():%Y-%m-%d}")
    doc = public_place(doc)                                                       # v0.1.16 (unit 15b): « En réserve » - no store, no room
    doc["rights_status"] = rp.get("rights_status") or "NOT_CLEARED"
    doc["source_museum"] = (imported.get("payload") or {}).get("source_museum") or (registered.get("payload") or {}).get("source_museum") or doc.get("source_museum") or ""
    doc["source_record"] = (imported.get("payload") or {}).get("source_record") or doc.get("source_record") or ""
    # the photograph is published only with its own clearing - the public copy says so (has_image False = the guide shows no picture);
    # v0.1.8: an open licence on the photograph of a public-domain work clears it too, and image_open tells the guide the visitor may download it
    doc["image_open"] = image_open(evs, rd)
    doc["has_image"] = bool(rec.get("has_image")) and (media_publishable(rd) or doc["image_open"])
    if rp.get("attribution"):
        doc["attribution"] = rp["attribution"]
    return doc


# ----------------------------------------------------------------------------- the timer's candidates (v0.1.6, 6 Oct 2026)
DECISION_TYPES = ("RecordValidated", "RightsDetermined", "RightsRevoked", "ProvenanceReviewed", "ContentFlagged", "ContentCleared",
                  "Withdrawn", "ObjectStatusChanged", "ProvenanceAssessed", "RecordEdited", "MediaAttached")   # MediaAttached (v0.1.8): a photograph licence after publication
SAGA_TYPES = ("Published", "Unpublished", "PublicationBlocked")         # the sequence's own words


def fold_candidates(rows: list[dict], public_ids=None, info_refs=(), now: datetime.datetime | None = None) -> list[dict]:
    """Objects with a decision the sequence has not yet answered: the latest decision-bearing event is newer than the sequence's
    latest word (Published · Unpublished · PublicationBlocked). Newest decision first, so a fresh validation is served on the next
    tick whatever else is waiting. v0.1.9: a public copy written under an older DOC_SCHEMA is a candidate too (after the fresh
    decisions), so a new field reaches the whole public set by itself, a few objects per tick. Pure: rows are {objectId, type, seq,
    ts[, doc_schema]} - doc_schema travels on Published rows; tested offline.
    v0.1.15: given the PUBLIC index's ids (public_ids), the refills come after the fresh decisions and before the schema refreshes -
    practical information first (info_refs) - and a missing copy written under an older schema is refilled once, as a refill.
    public_ids None (not read, or the read failed) gives exactly the candidates of v0.1.14.
    v0.1.17 (unit 44): the copies written under older rules - a version older than PUBLIC_TEXT_RULES (the Published row's writtenBy, or
    its payload's saga), or an older DOC_SCHEMA - come last, oldest copy first, as REWRITES ({ref, seq: that Published, rewrite: True}).
    Unlike v0.1.9's schema refreshes, a fresh decision does NOT hide a rewrite: a decision the sequence answers with nothing writes no
    event, so its object stayed "fresh" for ever and its old copy was never rewritten (MNAR-2026.10.2, 19-20 Oct 2026). A copy being
    refilled in the same pass is not also offered as a rewrite (the refill writes it under today's rules)."""
    last_decision, last_saga, when, stale, copy_ts = {}, {}, {}, {}, {}
    for r in rows:
        seq = int(r.get("seq") or 0); ref = r["objectId"]
        if r["type"] in SAGA_TYPES:
            if seq >= last_saga.get(ref, 0):
                last_saga[ref] = seq
                stale[ref] = (r["type"] == "Published" and (int(r.get("doc_schema") or 1) < DOC_SCHEMA or below_floor(r.get("writtenBy") or r.get("saga"))))
                copy_ts[ref] = str(r.get("ts") or "")
        elif r["type"] in DECISION_TYPES and seq >= last_decision.get(ref, 0):
            last_decision[ref] = seq; when[ref] = str(r.get("ts") or "")
    fresh = [{"ref": ref, "seq": s} for ref, s in sorted(last_decision.items(), key=lambda kv: (when.get(kv[0], ""), kv[0]), reverse=True)
             if s > last_saga.get(ref, 0)]
    seen = {c["ref"] for c in fresh}
    refills = refill_candidates(rows, public_ids, info_refs, now)          # v0.1.15 - not excluded by a fresh decision: one that ends in
    refilled = {c["ref"] for c in refills}                                # "nothing" writes no event, so its object would never be refilled
    rewrites = [{"ref": ref, "seq": last_saga[ref], "rewrite": True}                 # v0.1.17: oldest copy first; a fresh decision does not hide it
                for ref in sorted((r for r, is_stale in stale.items() if is_stale and r not in refilled), key=lambda r: (copy_ts.get(r, ""), r))]
    return fresh + refills + rewrites


def stale_copies(rows: list[dict]) -> list[dict]:
    """v0.1.17: the public copies written under older rules, oldest first - what the timer will rewrite ({ref, seq, ts, written_by,
    doc_schema}). rows as the timer reads them (Published rows with writtenBy / saga / doc_schema); a work withdrawn since is not in it."""
    out = []
    pub = ledger_public(rows)
    latest = {}
    for r in rows:
        if r.get("type") == "Published" and r.get("objectId") in pub and int(r.get("seq") or 0) == pub[r["objectId"]]["seq"]:
            latest[r["objectId"]] = r
    for ref, r in latest.items():
        wb = r.get("writtenBy") or r.get("saga")
        if int(r.get("doc_schema") or 1) < DOC_SCHEMA or below_floor(wb):
            out.append({"ref": ref, "seq": int(r.get("seq") or 0), "ts": str(r.get("ts") or ""), "written_by": wb, "doc_schema": int(r.get("doc_schema") or 1)})
    return sorted(out, key=lambda c: (c["ts"], c["ref"]))


def rewrite_hours(n_copies: int, per_scan: int | None = None, poll_s: int = 30) -> float:
    """v0.1.17: how long the timer takes to rewrite n_copies at its pace (per_scan every poll_s seconds) - an estimate: it assumes every
    pass has room for its full quota of rewrites (fresh decisions and refills come first)."""
    per = rewrites_per_scan(per_scan)
    return float("inf") if per == 0 else n_copies / per * poll_s / 3600.0


# ----------------------------------------------------------------------------- the refill (v0.1.15, decisions page 9l)
def _when(ts) -> datetime.datetime | None:
    try:
        d = datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def ledger_public(rows: list[dict]) -> dict[str, dict]:
    """The works the ledger holds public: the latest Published newer than the latest Unpublished (gate()'s is_public, read from the
    timer's rows). {ref: {seq, ts} of that Published}. A work withdrawn, or blocked and never published, is not in it."""
    pub, unpub = {}, {}
    for r in rows:
        seq = int(r.get("seq") or 0); ref = r.get("objectId")
        if r.get("type") == "Published" and seq >= pub.get(ref, {}).get("seq", 0):
            pub[ref] = {"seq": seq, "ts": str(r.get("ts") or "")}
        elif r.get("type") == "Unpublished" and seq >= unpub.get(ref, 0):
            unpub[ref] = seq
    return {ref: p for ref, p in pub.items() if p["seq"] > unpub.get(ref, 0)}


def info_refs_from(rows: list[dict]) -> set[str]:
    """Practical information: the objects whose latest registration row (ObjectRegistered / MetadataImported) carrying a record_type
    says 'info' - the field the public copy carries and the guide filters on, never a reference's spelling."""
    latest: dict[str, tuple[int, str]] = {}
    for r in rows:
        if r.get("type") in REGISTRATION_TYPES and r.get("record_type"):
            seq = int(r.get("seq") or 0)
            if seq >= latest.get(r["objectId"], (0, ""))[0]:
                latest[r["objectId"]] = (seq, str(r["record_type"]))
    return {ref for ref, (_, rt) in latest.items() if rt == INFO_RECORD_TYPE}


def refill_candidates(rows: list[dict], public_ids, info_refs=(), now: datetime.datetime | None = None,
                      grace_s: float = REFILL_GRACE_S) -> list[dict]:
    """The works to write again: the ledger holds them public, and the PUBLIC index has no document under their key (safe_key).
    public_ids None (the id read failed) -> none: a failed read changes nothing. A Published younger than grace_s is not judged (the
    index shows a new document after a short delay). Practical information first (visitors ask for hours and tickets before works),
    then the works; each group in reference order. Each is {ref, seq: the Published whose copy is missing, refill: True, info}."""
    if public_ids is None:
        return []
    if now is not None and now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)
    present, info = set(public_ids), set(info_refs or ())
    out = []
    for ref, p in ledger_public(rows).items():
        if safe_key(ref) in present:
            continue
        written = _when(p["ts"])
        if now is not None and written is not None and (now - written).total_seconds() < grace_s:
            continue
        out.append({"ref": ref, "seq": p["seq"], "refill": True, "info": ref in info})
    return sorted(out, key=lambda c: (not c["info"], c["ref"]))


def ids_from_pages(fetch_page, page: int = ID_PAGE) -> set[str]:
    """Every id in the PUBLIC index, page by page: fetch_page(skip, top) returns (the page's ids, the index's document count or None) -
    function_app.public_ids gives it the search call. A failed page raises, and so does a read that brings back fewer ids than the index
    counts: a partial list must never look like missing copies."""
    ids: set[str] = set(); total = None; skip = 0
    while True:
        got, count = fetch_page(skip, page)
        got = list(got)
        if total is None:
            total = count
        ids.update(got)
        if len(got) < page:
            break
        skip += page
    if total is not None and len(ids) < total:
        raise RuntimeError(f"PUBLIC index: {len(ids)} ids read but {total} documents counted")
    return ids


def plan_pass(rows: list[dict], read_ids, read_info, now: datetime.datetime | None = None, log=None) -> list[dict]:
    """One pass of the timer: the decisions (fold_candidates) and the refills. read_ids() returns the PUBLIC index's ids - read once per
    pass, after the ledger rows, since a copy is written before its Published event; read_info() the practical-information references,
    read only when a copy is missing. Either read failing changes nothing: no refill this pass, the decisions run as in v0.1.14.
    log(event, **fields) is told when copies are missing and when a read fails."""
    try:
        ids = read_ids()
        missing = refill_candidates(rows, ids, now=now)
        info = set(read_info()) if missing else set()
        if missing and log:
            log("PublicCopiesMissing", missing=len(missing), info=len(info & {m["ref"] for m in missing}), index_ids=len(ids))
    except Exception as ex:
        if log:
            log("PublicIdsReadFailed", error=f"{type(ex).__name__}: {str(ex)[:200]}")
        ids, info = None, set()
    return fold_candidates(rows, public_ids=ids, info_refs=info, now=now)


def start_spec(c: dict) -> tuple[str, object]:
    """The timer's instance id and input for one candidate: pub-<ref>-<seq> and the reference, as since v0.1.2 (one instance per decision);
    a refill answers the Published whose copy is missing - pub-<ref>-<seq>-refill and {ref, refill: True}, so it never shares an instance
    with that Published's own run. v0.1.17: a rewrite answers the Published whose copy is older than the rules - pub-<ref>-<seq>-rewrite-
    v<floor> and {ref, rewrite: True}; the orchestration decides as for any run (decide() sees the old copy and says republish)."""
    if c.get("refill"):
        return f"pub-{c['ref']}-{c['seq']}-refill".replace("/", "_"), {"ref": c["ref"], "refill": True}
    if c.get("rewrite"):                # v0.1.17: one instance per copy and per floor - a later floor rewrites the same copy again
        return f"pub-{c['ref']}-{c['seq']}-rewrite-{floor_tag()}".replace("/", "_"), {"ref": c["ref"], "rewrite": True}
    return f"pub-{c['ref']}-{c['seq']}".replace("/", "_"), c["ref"]


def blocked_payload(ref: str, decision: dict, instance_id: str, t_started: str) -> dict:
    """PublicationBlocked - the sequence's answer to a decision that does not publish (v0.1.6). Before it, a blocked object stayed a
    candidate for ever and 25 of them filled the timer's window: INFO-0024, validated 14:23 on 6 Oct 2026, waited two hours."""
    return {"blocked_by": list(decision.get("blocked_by") or []), "why": decision.get("why"), "validated_seq": decision.get("validated_seq"),
            "rights_seq": decision.get("rights_seq"), "is_public": bool(decision.get("is_public")), "saga": SAGA_VERSION, "instance": instance_id, "started": t_started,
            "note": {"fr": "La séquence de publication a examiné la dernière décision ; rien à publier pour l'instant.",
                     "en": "The publishing sequence has read the latest decision; nothing to publish for now."}}


def published_payload(ref: str, decision: dict, doc: dict, instance_id: str, t_started: str) -> dict:
    out = {"public_doc_id": doc["id"], "corpus_version": doc.get("corpus_version"), "rights_status": doc.get("rights_status"), "doc_schema": DOC_SCHEMA,
           "validated_seq": decision.get("validated_seq"), "rights_seq": decision.get("rights_seq"), "republish": decision.get("action") == "republish",
           "gate": {"ready": True, "blocked_by": []}, "saga": SAGA_VERSION, "instance": instance_id, "started": t_started,
           "note": {"fr": "Copie publique écrite par la séquence de publication après la signature du conservateur et la décision de droits.",
                    "en": "Public copy written by the publishing sequence after the curator's signature and the rights decision."}}
    if decision.get("refill"):      # v0.1.15: only a refill says why it was written; every other Published keeps v0.1.14's keys
        out.update({"refill": True, "reason": REFILL_REASON})
    elif decision.get("rewrite"):   # v0.1.17: a rewrite says so, and why (the old writer or schema, and the rules it now meets)
        out.update({"rewrite": True, "reason": decision.get("why"), "rules": PUBLIC_TEXT_RULES})
    return out


def unpublished_payload(ref: str, decision: dict, doc_id: str, instance_id: str, t_started: str) -> dict:
    return {"public_doc_id": doc_id, "reason": decision.get("why"), "blocked_by": decision.get("blocked_by"), "saga": SAGA_VERSION,
            "instance": instance_id, "started": t_started,
            "note": {"fr": "Copie publique retirée par la séquence de publication (chemin de compensation).",
                     "en": "Public copy removed by the publishing sequence (compensation path)."}}
