"""redecide_rights.py - Lantern (sample museum: MNAR) - a rights-rule change, applied to the decisions already taken

Cachet v0.5 (Alex, 13 Oct: deposits as a live museum handles them) decides a deposit by copyright like any other work, and
v0.5.1 (13 Oct) reads a deposit right: most of the works below were never deposits. The old R1 fired on any legal status containing
"dépôt", so it caught the musée Condé's « interdiction de prêt et de dépôt » - the condition of the duc d'Aumale's gift: the works
may never be lent or deposited. Of the 362 "deposits" it counted, about 8 may be real (musée des Augustins); the Condé works
are the bulk. Decided again, a real deposit gets its deposit clause and a Condé work its loan ban (basis.loan_prohibited,
EXHIBIT_PROHIBITED); copyright decides both, as for any work.
The decisions the rule took before stay in the ledger until it decides again. This script asks it to, the way the host already
supports: one AssistantsRequested {for: cachet} per work, and the host re-runs the rights rule alone (host.process_rights ->
a new RightsDetermined under the rule version it runs). A person's decision always stands: a work with any rights decision by
a person is never asked for (the host would refuse it too).

The works: the latest RightsDetermined is the assistant's (actor type "agent") and is
  - BLOCKED_DEPOT - rule R1 before v0.5 (the invented publication gate, fired by the word "dépôt" - a loan ban included), or
  - lifted by a "depositor's" consent letter (v0.4: basis.deposit_consent) - decided by copyright, but with neither a deposit nor
    a loan ban on the decision, so the loan reads free (a Condé work's must read forbidden).
Every work whose status carries the ban (« … de prêt et de dépôt » / « … de prêt ou de dépôt ») contains "dépôt", so the old R1
decided it BLOCKED_DEPOT: it is in one of these two groups unless a person decided it (counted, it stands).
Skipped and counted: a person decided (it stands) - a request already waiting for the host (run this again once it has
answered). Nothing else is touched; create only, never upsert (the ledger is append-only).

v1.2 (rule v0.5.2, 13 Oct 2026): the deposit field is Joconde's « Lieu de dépôt » - a PLACE. Two more groups, read from the work's
latest decision by the assistant against what v0.5.2 writes for the work's current record (load_events.current_record, as the host
reads it):
  - deposit_reading: basis.deposit or basis.placed_at differs from the rule's reading (cachet_v0.deposit_clause, placed_at) - the
    seven Augustins works the museum placed elsewhere (v0.5.1 wrote a bare « Dépôt » and EXHIBIT_NEEDS_DEPOSITOR) and 00000083429,
    the State's work deposited at the museum (« Dépôt » becomes the owner's credit « Dépôt de l'Etat »);
  - statement: the decision carries a rights statement the rule no longer writes for its status (cachet_v0.RS) - InC-OW-EU on an
    image-rights or out-of-commerce decision, now In Copyright (InC).
A person's decision is never asked for (counted), nor a work with a request already waiting.

v1.3 (rule v0.5.3, 16 Oct 2026): a work the assistant sent to a person (UNDETERMINED, R6) under an earlier rule version is read
again by this repo's rule on the work's current record - the death year in « Précisions sur l'auteur », the date fields in full
(« av JC », part of a century). Two more groups:
  - read_again: v0.5.3 decides it (R3, R4, R5, R5a) - the line shows R6 -> the new rule and status;
  - why: it stays with a person, and v0.5.3 now says why (basis.reason) - the recorded decision does not.
A person's decision always stands (counted); a decision already taken by v0.5.3 is not concerned. The dry run also prints:
  - the M3 line: the real works whose decision in force sends them to a person (UNDETERMINED), now and with v0.5.3 on the same
    records - measured, read-only (synthetic fixtures and the museum's practical information apart). It replaces the 14 Oct
    projection (decisions page 3a), and M3's target is set after it (3c);
  - the field check: how many real records hold « Précisions sur l'auteur » - none means STOP: the loaded records lack the field
    v0.5.3 reads (3a).

Dev box, repo root (git pull first):
    python data\\redecide_rights.py             dry run, read-only, any time: the list, with what changes, the M3 line
    python data\\redecide_rights.py --apply     one request per work - only AFTER deploy-host (the host must run rule v0.5.3)
    python data\\redecide_rights.py --selftest  offline, no Azure
"""
from __future__ import annotations
import argparse, collections, datetime, os, sys

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
for _p in (HERE, os.path.join(REPO, "src", "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from load_events import now_iso, current_record                         # noqa: E402  - the shared store helpers (no Azure at import)
import cachet_v0                                                        # noqa: E402  - the rule's own reading (standard library only)

VERSION = "redecide-rights-v1.3-2026-10-16"   # v1.3: rule v0.5.3 - the works sent to a person, read again (read_again, why) and the M3 line · v1.2: rule v0.5.2 - the Lieu de dépôt is a place (deposit_reading) and the InC statement (statement) · v1.1: rule v0.5.1 - the request's reason and actor no longer call every work a deposit
ACTOR = {"type": "system", "id": "rule-change", "display": "Changement de règle — droits v0.5.3 (16 oct. 2026)"}
REASON = ("Règle des droits v0.5.3 (16 oct. 2026) : une œuvre confiée à une personne est relue - année de décès dans « Précisions sur "
          "l'auteur », dates complètes (av JC, parties de siècle) ; v0.5.2 : le lieu de dépôt est un lieu - dépôt reçu (mention du "
          "propriétaire) ou œuvre du musée placée hors les murs ; mention « In Copyright » - nouvelle décision.")
REDECIDE = ("blocked_deposit", "consent_lifted", "deposit_reading", "statement", "read_again", "why")


def _seq(e: dict | None) -> int:
    return int((e or {}).get("seq") or 0)


def _actor_type(e: dict | None) -> str | None:
    a = (e or {}).get("actor")
    return a.get("type") if isinstance(a, dict) else None


def by_object(events: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = collections.defaultdict(list)
    for e in events:
        out[str(e.get("objectId"))].append(e)
    return out


def changes(evs: list[dict], p: dict) -> dict:
    """v1.2: what rule v0.5.2 writes differently from the decision payload p, for the work's current record - {field: (recorded, rule)}
    for basis.deposit / basis.placed_at (only when the record was read: a MetadataImported is among the events) and the statement."""
    out = {}
    rec, imported = current_record(evs)
    basis = p.get("basis") if isinstance(p.get("basis"), dict) else {}
    if imported is not None:
        for key, want in (("deposit", cachet_v0.deposit_clause(rec)), ("placed_at", cachet_v0.placed_at(rec))):
            if (basis.get(key) or None) != want:
                out[key] = (basis.get(key) or None, want)
    uri, status = p.get("rightsstatements_uri"), p.get("rights_status")
    if uri and status in cachet_v0.RS and uri != cachet_v0.RS[status]:
        out["statement"] = (uri, cachet_v0.RS[status])
    return out


def reread(evs: list[dict], p: dict, today: datetime.date | None = None) -> tuple[str | None, "cachet_v0.Decision | None"]:
    """v1.3: a decision that sent the work to a person (UNDETERMINED, R6) under an earlier rule version, read again by this repo's rule
    (v0.5.3) on the work's current record - ('read_again', d) when it now decides, ('why', d) when it stays with a person and now says
    why, (None, d or None) otherwise. Only a record that was read (a MetadataImported among the events) is read again."""
    if p.get("rights_status") != "UNDETERMINED" or p.get("rule") != "R6" or p.get("rule_version") == cachet_v0.RULE_VERSION:
        return None, None
    rec, imported = current_record(evs)
    if imported is None:
        return None, None
    d = cachet_v0.decide(rec, today)
    if d.rule != "R6":
        return "read_again", d
    basis = p.get("basis") if isinstance(p.get("basis"), dict) else {}
    return ("why" if d.basis.get("reason") and not basis.get("reason") else None), d


def classify(evs: list[dict], today: datetime.date | None = None) -> str | None:
    """blocked_deposit / consent_lifted / deposit_reading / statement / read_again / why (re-decide), person / waiting (skipped, counted),
    None (not concerned)."""
    rds = [e for e in evs if e.get("type") == "RightsDetermined"]
    if not rds:
        return None
    rd = max(rds, key=_seq); p = rd.get("payload") or {}
    diff = {} if p.get("rights_status") == "BLOCKED_DEPOT" or (p.get("basis") or {}).get("deposit_consent") else changes(evs, p)
    kind = "blocked_deposit" if p.get("rights_status") == "BLOCKED_DEPOT" else \
           "consent_lifted" if (p.get("basis") or {}).get("deposit_consent") else \
           "deposit_reading" if ("deposit" in diff or "placed_at" in diff) else "statement" if "statement" in diff else reread(evs, p, today)[0]
    if kind is None:
        return None
    if any(_actor_type(e) == "person" for e in rds):
        return "person"                                                 # a person's decision always stands
    if _actor_type(rd) != "agent":
        return None
    req = max([_seq(e) for e in evs if e.get("type") == "AssistantsRequested"] + [0])
    done = max([_seq(e) for e in evs if e.get("type") in ("AssistantsCompleted", "MetadataProposed")] + [0])
    return "waiting" if req > done else kind                           # the host's own test for "pending"


def select(by_obj: dict[str, list[dict]], today: datetime.date | None = None) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {k: [] for k in REDECIDE + ("person", "waiting")}
    for ref, evs in sorted(by_obj.items()):
        k = classify(evs, today)
        if k:
            out[k].append(ref)
    return out


def _real(evs: list[dict]) -> bool:
    """A real work: its imported record is not a synthetic fixture, and not the museum's practical information (an entry, not a work)."""
    imp = next((e for e in evs if e.get("type") == "MetadataImported"), None)
    if imp is None:
        return False
    p = imp.get("payload") or {}
    rec = p.get("record") or {}
    return not p.get("isSynthetic") and str(rec.get("record_type") or "").strip().lower() != "info" and not str(imp.get("objectId") or "").startswith(("INFO-", "SYN-"))


def m3(by_obj: dict[str, list[dict]], today: datetime.date | None = None) -> dict:
    """v1.3: M3 measured - of the real works, how many the decision in force sends to a person (UNDETERMINED), now and once this repo's
    rule (v0.5.3) has read again what the assistant sent to a person (a person's decision stands); and how many real records hold
    « Précisions sur l'auteur » (author_note), the field v0.5.3 reads."""
    out = {"real": 0, "now": 0, "after": 0, "precisions": 0}
    for ref, evs in by_obj.items():
        if not _real(evs):
            continue
        out["real"] += 1
        out["precisions"] += bool(str(current_record(evs)[0].get("author_note") or "").strip())
        rds = [e for e in evs if e.get("type") == "RightsDetermined"]
        if not rds:
            continue
        rd = max(rds, key=_seq); p = rd.get("payload") or {}
        status = p.get("rights_status")
        out["now"] += status == "UNDETERMINED"
        if status == "UNDETERMINED" and _actor_type(rd) == "agent" and not any(_actor_type(e) == "person" for e in rds):
            kind, d = reread(evs, p, today)
            status = d.rights_status if kind == "read_again" else status
        out["after"] += status == "UNDETERMINED"
    return out


def m3_lines(m: dict) -> list[str]:
    n = m["real"]
    pct = (lambda k: f"{k} of {n} ({100.0 * k / n:.1f} %)") if n else (lambda k: f"{k} of 0")
    lines = [f"M3 (real works the rule sends to a person, UNDETERMINED): now {pct(m['now'])} -> with rule v0.5.3 on the same records "
             f"{pct(m['after'])} - measured, read-only",
             f"field check: real records holding « Précisions sur l'auteur » (author_note): {m['precisions']} of {n}"]
    if n and not m["precisions"]:
        lines.append("STOP: the loaded records lack « Précisions sur l'auteur » - v0.5.3 cannot read the death years there (decisions page 3a)")
    return lines


def request_event(ref: str, seq: int) -> dict:
    """The AssistantsRequested the Workbench's consent action writes ({for, reason, after, role}), under the rule-change actor."""
    return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "AssistantsRequested", "ts": now_iso(), "actor": ACTOR,
            "payload": {"for": "cachet", "reason": REASON, "after": "rule_change", "role": None}, "writtenBy": VERSION}


def write_request(container, ref: str) -> dict:
    """The Workbench's writer rule: the object's next number read from the store, create (never upsert), a collision retried once."""
    rows = container.query_items("SELECT c.seq FROM c WHERE c.objectId = @o", parameters=[{"name": "@o", "value": ref}],
                                 enable_cross_partition_query=True)
    seq = max([_seq(r) for r in rows] + [0]) + 1
    for attempt in (0, 1):
        ev = request_event(ref, seq + attempt)
        try:
            container.create_item(ev)
            return ev
        except Exception as ex:                                         # a concurrent writer took the number: the next one, once
            if attempt == 1 or "Conflict" not in type(ex).__name__ + str(ex):
                raise


def report(sel: dict[str, list[str]], by_obj: dict[str, list[dict]], limit: int = 30, today: datetime.date | None = None) -> int:
    n = sum(len(sel[k]) for k in REDECIDE)
    print(f"works to re-decide: {n}")
    print(f"  BLOCKED_DEPOT by the assistant (R1 before v0.5): {len(sel['blocked_deposit'])}")
    print(f"  lifted by a consent letter (v0.4): {len(sel['consent_lifted'])}")
    print(f"  the deposit reading changes (v0.5.2: a deposit received, or the museum's own work placed elsewhere): {len(sel['deposit_reading'])}")
    print(f"  the rights statement changes (v0.5.2: In Copyright, not the EU orphan-work label): {len(sel['statement'])}")
    new = collections.Counter()
    for ref in sel["read_again"]:
        rd = max([e for e in by_obj[ref] if e.get("type") == "RightsDetermined"], key=_seq).get("payload") or {}
        d = reread(by_obj[ref], rd, today)[1]
        new[f"{d.rights_status} {d.rule}"] += 1
    print(f"  read again, now decided (v0.5.3: a death year in « Précisions sur l'auteur », a full date): {len(sel['read_again'])}"
          + (f" - {', '.join(f'{k} {v}' for k, v in sorted(new.items()))}" if new else ""))
    print(f"  read again, still with a person, now saying why (v0.5.3): {len(sel['why'])}")
    print(f"skipped: a person decided (stands): {len(sel['person'])}{' - ' + ', '.join(sel['person'][:10]) if sel['person'] else ''}"
          f" - a request already waiting: {len(sel['waiting'])}")
    shown = [ref for k in REDECIDE for ref in sel[k]][:limit]
    for ref in shown:
        rd = max([e for e in by_obj[ref] if e.get("type") == "RightsDetermined"], key=_seq).get("payload") or {}
        what = "; ".join(f"{k} {old!r} -> {new!r}" for k, (old, new) in changes(by_obj[ref], rd).items())
        kind, d = reread(by_obj[ref], rd, today)
        if kind:
            what = "; ".join(x for x in (what, f"rule R6 -> {d.rule} {d.rights_status}" + (f" ({d.basis['reason']})" if d.basis.get("reason") else "")) if x)
        print(f"  {ref:>16}  {rd.get('rights_status')}  {rd.get('rule')}  {rd.get('rule_version')}" + (f"  {what}" if what else ""))
    if n > len(shown):
        print(f"  ... {n - len(shown)} more")
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description="ask the rights rule to decide again where a rule change concerns it")
    ap.add_argument("--apply", action="store_true", help="write one AssistantsRequested {for: cachet} per work")
    ap.add_argument("--selftest", action="store_true", help="the selection on made-up events, no Azure")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if a.selftest:
        return selftest()
    from load_events import get_container
    container = get_container(create=False)
    rows = list(container.query_items("SELECT c.objectId, c.seq, c.type, c.actor, c.payload FROM c WHERE c.type = 'RightsDetermined'",
                                      enable_cross_partition_query=True))
    rows += list(container.query_items("SELECT c.objectId, c.type, c.seq FROM c WHERE c.type IN ('AssistantsRequested', 'MetadataProposed', 'AssistantsCompleted')",
                                       enable_cross_partition_query=True))
    rows += list(container.query_items("SELECT c.objectId, c.seq, c.type, c.payload FROM c WHERE c.type IN ('MetadataImported', 'RecordValidated')",
                                       enable_cross_partition_query=True))    # v1.2: the current record, as the host reads it (load_events.current_record)
    by_obj = by_object(rows)
    print(f"{VERSION} - this repo's rule {cachet_v0.RULE_VERSION} - {len(by_obj)} objects read{'' if a.apply else ' - DRY RUN'}")
    sel = select(by_obj)
    n = report(sel, by_obj)
    print("\n".join(m3_lines(m3(by_obj))))                             # v1.3: M3 measured on the loaded records, and the field check
    if not a.apply:
        print(f"dry run: nothing written - --apply writes {n} request(s)")
        return 0
    written = 0
    for ref in [r for k in REDECIDE for r in sel[k]]:
        write_request(container, ref); written += 1
        if written % 50 == 0:
            print(f"  {written}/{n} requests written", flush=True)
    print(f"written: {written} AssistantsRequested {{for: cachet}} - the host decides each again within a few ticks")
    print("check: run this again without --apply - expect 0 to re-decide")
    return 0


# ----------------------------------------------------------------------------- offline check
def selftest() -> int:
    from load_events import latest_request
    agent = {"type": "agent", "id": "cachet"}; person = {"type": "person", "id": "julien@demo"}
    def rd(ref, seq, status, actor=agent, **basis):
        return {"objectId": ref, "seq": seq, "type": "RightsDetermined", "actor": actor, "payload": {"rights_status": status, "rule": "R1", "basis": basis}}
    def ev(ref, seq, etype):
        return {"objectId": ref, "seq": seq, "type": etype}
    events = [rd("W1", 3, "BLOCKED_DEPOT", deposit="dépôt de l'État"),
              rd("W2", 3, "BLOCKED_DEPOT"), rd("W2", 6, "PUBLIC_DOMAIN", deposit_consent={"reference": "MNAR-DEP-2026-001"}),
              rd("W3", 3, "BLOCKED_DEPOT"), rd("W3", 4, "BLOCKED_DEPOT", actor=person),
              rd("W4", 3, "PUBLIC_DOMAIN", actor=person), rd("W4", 5, "BLOCKED_DEPOT"),
              rd("W5", 3, "BLOCKED_DEPOT"), ev("W5", 4, "AssistantsRequested"),
              rd("W6", 3, "PUBLIC_DOMAIN", deposit="dépôt"),
              rd("W7", 3, "BLOCKED_DEPOT"), rd("W7", 5, "IN_COPYRIGHT", deposit="dépôt"),
              ev("W8", 1, "ObjectRegistered"),
              rd("W9", 3, "BLOCKED_DEPOT"), ev("W9", 4, "AssistantsRequested"), ev("W9", 5, "AssistantsCompleted"),
              rd("W10", 3, "BLOCKED_DEPOT", actor={"type": "system", "id": "migration"})]
    sel = select(by_object(events))
    checks = []
    def check(name, ok, detail=""):
        checks.append(ok); print(("ok   " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))
    check("the assistant's BLOCKED_DEPOT is re-decided (an old request already answered does not hold it)", sel["blocked_deposit"] == ["W1", "W9"], sel)
    check("the assistant's v0.4 decision lifted by a consent letter is re-decided", sel["consent_lifted"] == ["W2"], sel)
    check("a person's decision stands - the latest, or an earlier one (the host refuses those too)", sel["person"] == ["W3", "W4"], sel)
    check("a work with a request already waiting is left for the host", sel["waiting"] == ["W5"], sel)
    check("not concerned: a v0.5 decision, a later decision by copyright, no decision, a non-agent writer",
          not any(r in sum(sel.values(), []) for r in ("W6", "W7", "W8", "W10")), sel)

    # v1.2 (rule v0.5.2): the Lieu de dépôt is a place - the eight Augustins records (as the stand-in holds them) and the statement
    aug = {"museum_name": "Musée National des Arts Réunis", "source_museum": "musée des Augustins"}
    own, state = "propriété de la commune ; achat ; Toulouse ; musée des Augustins", "propriété de l'Etat ; achat"
    commerce, here = "dépôt ; Toulouse ; chambre de commerce", "dépôt ; Toulouse ; musée des Augustins"
    def imp(ref, legal, depo, **more):
        return {"objectId": ref, "seq": 2, "type": "MetadataImported", "payload": {"record": {**aug, "legal_status": legal, "deposit": depo, **more}}}
    def rd2(ref, seq, status, actor=agent, uri=None, **basis):
        return {**rd(ref, seq, status, actor, **basis), "payload": {"rights_status": status, "rule": "R3", "basis": basis,
                                                                    **({"rightsstatements_uri": uri} if uri else {})}}
    orphan, inc = "http://rightsstatements.org/vocab/InC-OW-EU/1.0/", cachet_v0.RS["IN_COPYRIGHT"]
    syn4 = "dépôt du Musée départemental des Deux-Rives (fictional), 1998"
    events12 = [imp("A1", own, commerce), rd2("A1", 3, "IN_COPYRIGHT", deposit="Dépôt"),                       # v0.5.1 on a work placed elsewhere
                imp("A2", own, commerce), rd2("A2", 3, "IN_COPYRIGHT", placed_at="chambre de commerce, Toulouse"),   # v0.5.2's own decision
                imp("A3", own, commerce), rd2("A3", 3, "IN_COPYRIGHT", deposit="Dépôt"), ev("A3", 4, "AssistantsRequested"),
                imp("B1", state, here), rd2("B1", 3, "IN_COPYRIGHT", deposit="Dépôt"),                          # 00000083429 under v0.5.1
                imp("B2", state, here), rd2("B2", 3, "IN_COPYRIGHT", deposit="Dépôt de l'Etat"),
                imp("P1", own, commerce), rd2("P1", 3, "IN_COPYRIGHT", deposit="Dépôt"), rd2("P1", 5, "IN_COPYRIGHT", person, deposit="Dépôt"),
                imp("Q1", "propriété de l'Etat", ""), rd2("Q1", 3, "QUARANTINE_IMAGE_RIGHTS", uri=orphan),
                imp("Q2", "propriété de l'Etat", ""), rd2("Q2", 3, "QUARANTINE_IMAGE_RIGHTS", uri=inc),
                imp("S4", "dépôt", syn4), rd2("S4", 3, "PUBLIC_DOMAIN", deposit="Dépôt du Musée départemental des Deux-Rives (fictional), 1998"),
                imp("C1", "propriété privée personne morale ; interdiction de prêt et de dépôt ; Chantilly ; musée Condé", ""),
                rd2("C1", 3, "PUBLIC_DOMAIN", loan_prohibited="Interdiction de prêt et de dépôt"),
                imp("R1", own, commerce), {"objectId": "R1", "seq": 3, "type": "RecordValidated", "payload": {"record_after": {**aug, "legal_status": own}}},
                rd2("R1", 4, "IN_COPYRIGHT")]                                                                 # the curator's record has no Lieu de dépôt
    by12 = by_object(events12); sel12 = select(by12)
    check("v1.2: the museum's own work placed elsewhere under v0.5.1 (bare « Dépôt ») and 00000083429 (« Dépôt » -> « Dépôt de l'Etat ») are re-decided",
          sel12["deposit_reading"] == ["A1", "B1"] and changes(by12["A1"], events12[1]["payload"]) == {"deposit": ("Dépôt", None), "placed_at": (None, "chambre de commerce, Toulouse")}
          and changes(by12["B1"], events12[8]["payload"]) == {"deposit": ("Dépôt", "Dépôt de l'Etat")}, (sel12, changes(by12["A1"], events12[1]["payload"])))
    check("v1.2: an image-rights decision with the EU orphan-work statement is re-decided; one with In Copyright is not", sel12["statement"] == ["Q1"], sel12)
    check("v1.2: not concerned - v0.5.2's own decisions, SYN-0004's credit, a Condé loan ban, a curator's record without a Lieu de dépôt; a person's stands, a waiting one waits",
          not any(r in sum((sel12[k] for k in REDECIDE), []) for r in ("A2", "B2", "Q2", "S4", "C1", "R1")) and sel12["person"] == ["P1"] and sel12["waiting"] == ["A3"], sel12)
    check("v1.2: --apply asks for every group, the request names the rule it is for (v0.5.3 since 16 Oct, v0.5.2's reading kept in its reason)",
          [r for k in REDECIDE for r in sel12[k]] == ["A1", "B1", "Q1"] and "v0.5.3" in REASON and "v0.5.2" in REASON and "v0.5.3" in ACTOR["display"])

    # v1.3 (rule v0.5.3): a work the assistant sent to a person is read again - « Précisions sur l'auteur », the date fields in full
    today = datetime.date(2026, 10, 16)
    old = "cachet-policy-v0.5.2-2026-10-13"
    def imp3(ref, synthetic=False, **record):
        return {"objectId": ref, "seq": 2, "type": "MetadataImported", "payload": {"record": record, "isSynthetic": synthetic}}
    def r6(ref, seq, actor=agent, version=old, **basis):
        return {"objectId": ref, "seq": seq, "type": "RightsDetermined", "actor": actor,
                "payload": {"rights_status": "UNDETERMINED", "rule": "R6", "rule_version": version, "needs_human": True, "basis": basis}}
    def pd(ref, seq, rule="R4"):
        return {"objectId": ref, "seq": seq, "type": "RightsDetermined", "actor": agent,
                "payload": {"rights_status": "PUBLIC_DOMAIN", "rule": rule, "rule_version": old, "basis": {}}}
    baudry = {"author": "BAUDRY Paul", "author_note": "La Roche-sur-Yon,1828 ; Paris,1886", "date": "1858", "period": "3e quart 19e siècle"}
    events13 = [imp3("V1", **baudry), r6("V1", 3),                                                           # the death year in « Précisions »
                imp3("V2", author="BAVOUX Charles", period="2e moitié 19e siècle"), r6("V2", 3),                  # stays: no life dates - says why
                imp3("V3", author="BAVOUX Charles"), r6("V3", 3, version=cachet_v0.RULE_VERSION, reason="no_life_dates"),   # v0.5.3's own
                imp3("V4", date="712 av JC-332 av JC", domain="archéologie;égyptien"), r6("V4", 3),             # an « av JC » date
                imp3("V5", author="CAMPRIANI Alceste", author_note="Terni, 1848 ; Lucques, 1933", date="1880"), r6("V5", 3),   # held (3b)
                imp3("P2", **baudry), r6("P2", 3), r6("P2", 4, actor=person),                                   # a person's decision stands
                imp3("W2", **baudry), r6("W2", 3), ev("W2", 4, "AssistantsRequested"),                         # a request already waiting
                r6("N1", 3),                                                                                      # a record never read
                imp3("X1", author="DECAMPS Alexandre Gabriel (1803-1860)"), pd("X1", 3),                         # decided already
                imp3("S1", synthetic=True, **baudry), r6("S1", 3),                                               # a fixture: re-decided, not in M3
                {"objectId": "INFO-0001", "seq": 1, "type": "MetadataImported", "payload": {"record": {"record_type": "info"}, "isSynthetic": False}}]
    by13 = by_object(events13); sel13 = select(by13, today)
    check("v1.3: an assistant's R6 that v0.5.3 decides - a death year in « Précisions », an « av JC » date - is re-decided (R6 -> R4, R6 -> R5)",
          sel13["read_again"] == ["S1", "V1", "V4"] and [reread(by13[r], events13[i]["payload"], today)[1].rule for r, i in (("V1", 1), ("V4", 7))] == ["R4", "R5"], sel13)
    check("v1.3: an R6 that stays with a person is re-decided to say why (no life dates; a 1926-1955 death held, decisions page 3b); v0.5.3's own R6 is not",
          sel13["why"] == ["V2", "V5"] and reread(by13["V5"], events13[9]["payload"], today)[1].basis.get("reason") == "check_mort_pour_la_france"
          and "V3" not in sum(sel13.values(), []), sel13)
    check("v1.3: a person's R6 stands (counted), a waiting request waits, a record never read is not read again, a decided work is not concerned",
          "P2" in sel13["person"] and "W2" in sel13["waiting"] and not any(r in sum((sel13[k] for k in REDECIDE), []) for r in ("P2", "W2", "N1", "X1")), sel13)
    m = m3(by13, today)
    check("v1.3: M3 measured on the real works only (fixtures and practical information apart): sent to a person now and with v0.5.3; a person's R6 stays",
          (m["real"], m["now"], m["after"], m["precisions"]) == (8, 7, 4, 4)                              # V1, V4 and W2 (its request waits) decided
          and m3_lines(m)[0].startswith("M3 (real works the rule sends to a person, UNDETERMINED): now 7 of 8 (87.5 %) -> with rule v0.5.3 on the same records 4 of 8 (50.0 %)"), m)
    m0 = m3(by_object([imp3("Z1", author="BAVOUX Charles"), r6("Z1", 3)]), today)
    check("v1.3: the field check - no real record holding « Précisions sur l'auteur » is a STOP (decisions page 3a)",
          m0["precisions"] == 0 and any(x.startswith("STOP") for x in m3_lines(m0)) and not any(x.startswith("STOP") for x in m3_lines(m)), m3_lines(m0))
    check("v1.3: --apply asks for the read-again groups too, under the rule-change actor naming v0.5.3",
          [r for k in REDECIDE for r in sel13[k]] == ["S1", "V1", "V4", "V2", "V5"] and REDECIDE[-2:] == ("read_again", "why")
          and "Précisions sur l'auteur" in REASON and request_event("V1", 5)["actor"]["display"].startswith("Changement de règle — droits v0.5.3"))

    class FakeContainer:
        def __init__(self, seqs, conflicts=0):
            self.seqs, self.conflicts, self.created = seqs, conflicts, []
        def query_items(self, query, parameters=None, enable_cross_partition_query=False):
            return [{"seq": s} for s in self.seqs]
        def create_item(self, body):
            if self.conflicts:
                self.conflicts -= 1; raise RuntimeError("(Conflict) Entity with the specified id already exists")
            self.created.append(body)
    fc = FakeContainer([1, 2, 3, 5])
    e = write_request(fc, "W1")
    check("one AssistantsRequested {for: cachet} at the object's next number, the rule-change actor, create only",
          fc.created == [e] and e["type"] == "AssistantsRequested" and e["seq"] == 6 and e["id"] == "W1:0006" and e["actor"]["type"] == "system"
          and e["payload"]["for"] == "cachet" and e["payload"]["after"] == "rule_change" and set(e["payload"]) == {"for", "reason", "after", "role"}, e)
    check("the host routes it to the rights rule alone (latest_request -> for: cachet)", latest_request([x for x in events if x["objectId"] == "W1"] + [e]).get("for") == "cachet")
    fc2 = FakeContainer([1, 2, 3], conflicts=1)
    e2 = write_request(fc2, "W1")
    check("a number taken by a concurrent writer: the next one, once", e2["seq"] == 5 and len(fc2.created) == 1, e2.get("seq"))
    try:
        write_request(FakeContainer([1], conflicts=2), "W1"); twice = False
    except RuntimeError:
        twice = True
    check("a second collision is raised, never written over", twice)
    print(f"\nselftest: {sum(checks)}/{len(checks)} checks ok")
    return 0 if all(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
