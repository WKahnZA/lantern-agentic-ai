"""rights_counts.py - Lantern (sample museum: MNAR) - the split of the works' rights, as recorded (13 Oct 2026)

The rights of every work as the record view holds them - READ-ONLY, no Azure call, no write. A work's decision in force is its
latest RightsDetermined event (the view's rights_status and rights); NOT_CLEARED means no decision is recorded (a RightsSeeded
hint is no decision). The report, over the WORKS: the rights statuses; who decided (the rule; the rule could not decide -
UNDETERMINED, R6; a person); the rule version in force; a table by museum; the deposits and the donors' loan bans in the record's
own words - cachet_v0's own tests (deposit_clause, loan_ban_clause - imported, not copied) - with two CHECKs that each decision
carries them; what is public. The museum's practical information (INFO-..., record_type "info", decided LICENSED_PUBLIC by R0)
is counted apart - an entry, not a work. needs_human is not "the rule could not decide": every public-domain decision carries it
until a person's first confirmation (CONFIRM_FIRST_PD); the rule cannot decide only when it says UNDETERMINED (R6).

13 Oct 2026: replaces  cachet_v0.py --all --dry-run  in the step list, which skips every work that already has a decision (now
all of them) and so gives no split at all; this script reads the recorded state instead.

13 Oct 2026 (v1.1): the deposits split by WHERE the record states them - cachet_v0.states_deposit on each ';' clause, field by field.
The legal status states a deposit the museum HOLDS (another owner's work); the deposit field is Joconde's "Lieu de dépôt" (DEPO):
where the museum's OWN work has been deposited elsewhere (notice 00000071827: « dépôt ; Toulouse ; chambre de commerce »). The
rule v0.5.1 (deposit_clause) counts both; every deposit record is listed.

13 Oct 2026 (v1.2, rule v0.5.2): the split is by PLACE, as the rule now reads it - a deposit RECEIVED (cachet_v0.deposit_clause: the
legal status states it, or the Lieu de dépôt is the museum itself on another owner's work - 00000083429) against the museum's own
work PLACED ELSEWHERE (cachet_v0.placed_at - the seven other Augustins records). The CHECKs follow v0.5.2: a deposit received carries
the rule's credit (basis.deposit, « Dépôt de l'Etat »); a work placed elsewhere carries its place (basis.placed_at) and no deposit; a
decision by the rule carries its status's statement (In Copyright, not the EU orphan-work label, for image rights and out of commerce).

Dev box, repo root (load_events.py --replay writes records_view.json):
    python data\\load_events.py --replay
    python data\\rights_counts.py
    python data\\rights_counts.py --view records_view.json
    python data\\rights_counts.py --selftest            (offline: a small in-memory view, no file needed)
"""
from __future__ import annotations
import argparse, collections, json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "agents"))
from cachet_v0 import RS, RULE_VERSION, deposit_clause, loan_ban_clause, placed_at, states_deposit   # noqa: E402  - the rule's own reading (v0.5.2); standard library only, no Azure

VERSION = "rights-counts v1.2 (13 Oct 2026)"
ABBR = {"PUBLIC_DOMAIN": "PD", "IN_COPYRIGHT": "InC", "UNDETERMINED": "UND", "QUARANTINE_IMAGE_RIGHTS": "IMG",
        "PENDING_OOC_6_MONTHS": "OOC", "BLOCKED_DEPOT": "DEPOT", "LICENSED_PUBLIC": "LIC", "NOT_CLEARED": "NC"}


def _d(x) -> dict:
    return x if isinstance(x, dict) else {}


def _yes(v) -> bool:
    return v is True or str(v).strip().lower() in ("true", "1", "yes")


def _flat(x) -> str:
    return " ".join(str(x or "").split())


def states_in(rec: dict, field: str) -> bool:
    """cachet_v0's deposit test on ONE field of the record: one of its ';' clauses, spaces collapsed, states a deposit."""
    return any(states_deposit(_flat(x)) for x in str(rec.get(field) or "").split(";"))


def is_info(o: dict) -> bool:
    """The museum's practical information (hours, tickets, access; Cachet's R0, LICENSED_PUBLIC): an entry, not a work."""
    return str(_d(o.get("record")).get("record_type") or "").strip().lower() == "info" or str(o.get("objectId") or "").startswith("INFO-")


def is_person(p: dict) -> bool:
    """A person's decision: basis.decided_by_person, or the Workbench's rule "confirm" / "override"."""
    return _yes(_d(p.get("basis")).get("decided_by_person")) or str(p.get("rule") or "").strip().lower() in ("confirm", "override")


def count(view) -> dict:
    """Every count of the report, from the view's objects - a pure function, no file and no print (the report and --selftest use it)."""
    items = list(view) if isinstance(view, (list, tuple)) else []
    C = collections.Counter
    c = {"objects": len(items), "real": 0, "fixtures": 0, "info": 0, "museums": C(), "status": C(), "by_museum": collections.defaultdict(C),
         "decided": 0, "by_rule": 0, "rule_pd": 0, "awaiting": 0, "undetermined": 0, "by_person": 0, "versions": C(),
         "received": C(), "elsewhere": C(), "fixture_deposits": C(), "deposit_records": [], "bans": C(),
         "deposit_missing": [], "placed_missing": [], "ban_missing": [], "statement_old": [], "leftovers": [], "depo_unread": [],
         "public": C(), "public_fixtures": C(), "public_info": C()}
    for o in items:
        if not isinstance(o, dict):
            continue
        status, synthetic, info = str(o.get("rights_status") or "NOT_CLEARED"), bool(o.get("isSynthetic")), is_info(o)
        if o.get("status") == "PUBLISHED":
            c["public_info" if info else "public_fixtures" if synthetic else "public"][status] += 1
        if info:                                           # practical information: no works section counts it
            c["info"] += 1
            continue
        oid, museum = str(o.get("objectId") or "?"), str(o.get("source_museum") or "").strip() or "(none)"
        rec, p = _d(o.get("record")), _d(o.get("rights"))
        credit, place = deposit_clause(rec), placed_at(rec)   # v1.2: the rule's own reading (v0.5.2) of the record's words, not the decision
        where = [f for f in ("legal_status", "deposit") if states_in(rec, f)]           # which field states a deposit (the list shows it)
        kind = "received" if credit else "elsewhere" if place else None
        if credit or place or where:
            inv = str(o.get("inventory") or rec.get("inventory") or "").split(";")[0].strip() or "-"
            reading = "received" if credit else "placed elsewhere" if place else "neither"
            c["deposit_records"].append((oid, inv, synthetic, reading, _flat(rec.get("legal_status")), _flat(rec.get("deposit")), credit or place or ""))
        if _flat(rec.get("deposit")) and "deposit" not in where:                        # v1.2: a Lieu de depot the rule does not read (no « dépôt » clause)
            c["depo_unread"].append(oid)
        if synthetic:
            c["fixtures"] += 1
            c["fixture_deposits"].update([kind] if kind else [])
            continue
        c["real"] += 1; c["museums"][museum] += 1; c["status"][status] += 1; c["by_museum"][museum][status] += 1
        ban = loan_ban_clause(rec) is not None
        if kind:
            c[kind][museum] += 1
        if ban:
            c["bans"][museum] += 1
        if status == "NOT_CLEARED":                     # no decision (rights may hold a RightsSeeded hint - not a decision)
            continue
        c["decided"] += 1
        person, version = is_person(p), p.get("rule_version")
        c["by_person" if person else "undetermined" if status == "UNDETERMINED" else "by_rule"] += 1
        if not person and status == "PUBLIC_DOMAIN":       # confirm-first: the assistant's PD decision waits for a person's first confirmation
            c["rule_pd"] += 1
            c["awaiting"] += _yes(p.get("needs_human"))
        c["versions"][f"(a person: {version or 'none'})" if person else str(version or "(none)")] += 1
        basis = _d(p.get("basis"))
        if credit and basis.get("deposit") != credit:     # v1.2: the rule's credit, in its words (v0.5.1 wrote a bare « Dépôt » on 00000083429)
            c["deposit_missing"].append((oid, person))
        if place and (basis.get("placed_at") != place or basis.get("deposit")):          # v1.2: the place, and no deposit
            c["placed_missing"].append((oid, person))
        if ban and (not basis.get("loan_prohibited") or p.get("exhibition_code") not in ("EXHIBIT_PROHIBITED", "EXHIBIT_NA")):
            c["ban_missing"].append((oid, person))
        if basis.get("deposit") and not credit:
            c["leftovers"].append(oid)
        uri, want = p.get("rightsstatements_uri"), RS.get(status)
        if uri and want and uri != want:                  # v1.2: a statement the rule no longer writes for that status (InC-OW-EU before v0.5.2)
            c["statement_old"].append((oid, person))
    return c


def _ids(ids: list, limit: int = 10) -> str:
    return ", ".join(ids[:limit]) + (f" ... and {len(ids) - limit} more" if len(ids) > limit else "")


def _check(w, label: str, hits: list, person_note: str = "") -> None:
    w(f"CHECK {label}: " + (f"FOUND {len(hits)}" if hits else "OK"))
    by_rule, by_person = [i for i, pers in hits if not pers], [i for i, pers in hits if pers]
    if by_rule:
        w(f"    the rule's decision ({len(by_rule)}): {_ids(by_rule)}")
    if by_person:
        w(f"    a person's decision ({len(by_person)}){person_note}: {_ids(by_person)}")


def render(c: dict, path: str) -> list[str]:
    """The report as plain-text lines - the labels are ASCII; museum names and ids are printed as the view has them."""
    out, real = [], c["real"]
    w = out.append
    pct = (lambda n: f"{100.0 * n / real:5.1f} %") if real else (lambda n: "    - %")
    def per_museum(ctr, indent=""):
        for m, n in ctr.most_common():
            w(f"    {indent}{n:6}  {m}")
    w(VERSION)
    w(f"view: {path} - {c['objects']} objects in the view")
    w(f"  real works: {real}    synthetic fixtures: {c['fixtures']}    practical information entries: {c['info']}")
    w("  real works per source museum:")
    per_museum(c["museums"])

    w(""); w(f"Rights status, real works ({real})")
    for s, n in c["status"].most_common():
        w(f"    {n:6}  {pct(n)}  {s}" + ("  (no decision recorded)" if s == "NOT_CLEARED" else ""))

    w(""); w(f"Who decided, real works ({c['decided']} with a decision)")
    w(f"    {c['by_rule']:6}  {pct(c['by_rule'])}  decided by the rule (the assistant's decision, any status but UNDETERMINED)")
    share = f" ({100.0 * c['awaiting'] / c['rule_pd']:.1f} %)" if c["rule_pd"] else ""
    w(f"{'':23}its PUBLIC_DOMAIN decisions still awaiting a person's first confirmation (confirm-first policy): "
      f"{c['awaiting']} of {c['rule_pd']}{share}")
    for label, n in (("the rule could not decide - a person's judgement (UNDETERMINED, R6)", c["undetermined"]),
                     ("decided by a person (confirm or override)", c["by_person"]),
                     ("no decision recorded (NOT_CLEARED)", real - c["decided"])):
        w(f"    {n:6}  {pct(n)}  {label}")

    w(""); w("Rule version of the decision in force, real works")
    for v, n in c["versions"].most_common():
        w(f"    {n:6}  {v}" + ("  (the current rule)" if v == RULE_VERSION else ""))

    w(""); w("By museum, real works (rights status counts)")
    cols = [s for s, _ in c["status"].most_common()]
    heads = [ABBR.get(s, s) for s in cols]
    mw = min(44, max([len("source museum")] + [len(m) for m in c["museums"]]))
    cw = [max(len(h), len(str(c["status"][s]))) for h, s in zip(heads, cols)]
    tw = max(len("total"), len(str(real)))
    def row(name, vals, total):
        name = name if len(name) <= mw else name[:mw - 3] + "..."
        return "  " + name.ljust(mw) + "".join(f"  {v:>{x}}" for v, x in zip(vals, cw)) + f"  {total:>{tw}}"
    w(row("source museum", heads, "total"))
    for m, n in c["museums"].most_common():
        w(row(m, [c["by_museum"][m][s] for s in cols], n))
    if len(c["museums"]) > 1:
        w(row("all", [c["status"][s] for s in cols], real))
    if cols:
        w("  columns: " + ", ".join(f"{ABBR[s]} = {s}" for s in cols if s in ABBR))

    w(""); w(f"In the record's own words (legal status and Lieu de depot, not the decision) - the rule's reading, {RULE_VERSION}")
    fx = c["fixture_deposits"]
    plus = lambda n: f"  (+ {n} synthetic fixture{'' if n == 1 else 's'})" if n else ""
    w(f"  deposits received (cachet_v0.deposit_clause: another owner's work the museum holds), real works: {sum(c['received'].values())}{plus(fx['received'])}")
    w("    the legal status states it, or the Lieu de depot is the museum itself on a work the legal status does not make the museum's own")
    per_museum(c["received"])
    w(f"  the museum's own works placed elsewhere (cachet_v0.placed_at: the Lieu de depot names another place), real works: "
      f"{sum(c['elsewhere'].values())}{plus(fx['elsewhere'])}")
    w("    a loan is the museum's own decision once the work is recalled; licences follow copyright; the public record says where it is")
    per_museum(c["elsewhere"])
    recs = sorted(c["deposit_records"], key=lambda r: (r[2], ("received", "placed elsewhere", "neither").index(r[3]), r[0]))
    cut = lambda s, n: s if len(s) <= n else s[:n] + "..."
    w(f"  every record whose legal status or Lieu de depot states a deposit ({len(recs)}, real and synthetic, up to 30): objectId, inventory,"
      " real or synthetic, the rule's reading, legal_status, Lieu de depot, the credit or the place")
    wi, wv, wf = (max([len(r[i]) for r in recs] + [1]) for i in (0, 1, 3))
    for oid, inv, syn, reading, ls, dp, said in recs[:30]:
        w(f"    {oid:<{wi}}  {inv:<{wv}}  {'synthetic' if syn else 'real':<9}  {reading:<{wf}}  legal_status \"{cut(ls, 90)}\"  deposit \"{cut(dp, 60)}\""
          + (f"  -> \"{said}\"" if said else ""))
    if len(recs) > 30:
        w(f"    ... and {len(recs) - 30} more")
    w(f"  records whose Lieu de depot is filled but states no deposit (the rule does not read them), real and synthetic: {len(c['depo_unread'])}"
      + (f" - {_ids(c['depo_unread'])}" if c["depo_unread"] else ""))
    w(f"  donor's loan bans (cachet_v0.loan_ban_clause), real works: {sum(c['bans'].values())}")
    per_museum(c["bans"])

    w(""); w(f"Checks, real works with a decision ({c['decided']})")
    _check(w, "every deposit received the record states is on its decision, in the rule's words", c["deposit_missing"])
    _check(w, "every work placed elsewhere carries its place and no deposit on its decision", c["placed_missing"])
    _check(w, "every loan ban the record states is on its decision", c["ban_missing"],
           " - one made before Workbench v5.30 may not carry the ban")
    _check(w, "every decision by the rule carries its status's statement (In Copyright for image rights and out of commerce)",
           [h for h in c["statement_old"] if not h[1]])
    people = [i for i, pers in c["statement_old"] if pers]
    w(f"info: a person's decisions with a statement the rule no longer writes (they stand): {len(people)}" + (f" - {_ids(people)}" if people else ""))
    w(f"info: decisions naming a deposit the record does not state as received (the old misreadings' leftovers): {len(c['leftovers'])}")
    if c["leftovers"]:
        w(f"    {_ids(c['leftovers'])}")

    w(""); w("Public now (status PUBLISHED)")
    for label, ctr in (("real works", c["public"]), ("synthetic fixtures", c["public_fixtures"]),
                       ("practical information entries", c["public_info"])):
        split = ", ".join(f"{s} {n}" for s, n in ctr.most_common())
        w(f"  {label}: {sum(ctr.values())}" + (f"  ({split})" if split else ""))
    w(""); w("Read-only: nothing was changed.")
    return out


def selftest() -> int:
    """Offline: small in-memory views, each count asserted - the deposit, place and ban readings are cachet_v0's own."""
    V, OLD, V051 = RULE_VERSION, "cachet-policy-v0.5-2026-10-13", "cachet-policy-v0.5.1-2026-10-13"
    CONDE = "propriété privée personne morale ; interdiction de prêt et de dépôt ; donation sous réserve d'usufruit ; Chantilly ; musée Condé"
    AUG = "propriété de l'Etat ; dépôt du musée du Louvre ; Toulouse ; musée des Augustins"
    TOULOUSE = "propriété de la commune ; achat ; Toulouse ; musée des Augustins"
    STATE = "propriété de l'Etat ; achat"                                      # 00000083429 (Brayer): the State's work
    HERE, COMMERCE = "dépôt ; Toulouse ; musée des Augustins", "dépôt ; Toulouse ; chambre de commerce"
    INC, ORPHAN = RS["IN_COPYRIGHT"], "http://rightsstatements.org/vocab/InC-OW-EU/1.0/"

    def dec(status="PUBLIC_DOMAIN", rule="R4", human=False, exhibit="EXHIBIT_FREE", version=V, uri=None, **basis):
        return {"rights_status": status, "rule": rule, "rule_version": version, "needs_human": human, "decidedBy": "cachet",
                "basis": basis, "exhibition_code": exhibit, **({"rightsstatements_uri": uri} if uri else {})}

    def obj(oid, legal="propriété de l'Etat", d=None, museum="musée Condé", synthetic=False, status="VALIDATED", depo=None, rtype=None):
        return {"objectId": oid, "status": status, "isSynthetic": synthetic, "source_museum": None if synthetic else museum,
                "record": {"legal_status": legal, "deposit": depo, "record_type": rtype, "museum_name": "Musée National des Arts Réunis",
                           "source_museum": None if synthetic else museum},                   # the stand-in record (load_events.stand_in)
                "rights_status": d["rights_status"] if d else "NOT_CLEARED", "rights": d}

    conde_ok = obj("C-OK", CONDE, dec(exhibit="EXHIBIT_PROHIBITED", loan_prohibited="Interdiction de prêt et de dépôt"), status="PUBLISHED")
    conde_bad = obj("C-BAD", CONDE, dec())
    aug_ok = obj("A-OK", AUG, dec(exhibit="EXHIBIT_NEEDS_DEPOSITOR", deposit="Dépôt du musée du Louvre"), museum="musée des Augustins")
    aug_bad = obj("A-BAD", AUG, dec(exhibit="EXHIBIT_NEEDS_DEPOSITOR"), museum="musée des Augustins")
    person = obj("P-1", d=dec("IN_COPYRIGHT", "override", exhibit="EXHIBIT_NEEDS_RIGHTS_HOLDER", decided_by_person=True))
    undecided = obj("N-1")
    fixture = obj("SYN-0001", AUG, dec(), synthetic=True, status="PUBLISHED")
    leftover = obj("L-OLD", CONDE, dec("BLOCKED_DEPOT", "R1", True, "EXHIBIT_NEEDS_DEPOSITOR", OLD, deposit="Interdiction de prêt et de dépôt"))
    outgoing = obj("O-DEPO", TOULOUSE, dec(exhibit="EXHIBIT_NEEDS_DEPOSITOR", version=V051, deposit="Dépôt"), museum="musée des Augustins",
                   depo=COMMERCE)                                               # v0.5.1's decision on the museum's own work placed elsewhere
    awaiting = obj("W-PD", d=dec(human=True))                                   # the assistant's PD, confirm-first: a person confirms once
    undetermined = obj("U-R6", d=dec("UNDETERMINED", "R6", True, "EXHIBIT_UNDETERMINED"))
    info_rt = obj("X-77", d=dec("LICENSED_PUBLIC", "R0", exhibit="EXHIBIT_NA"), status="PUBLISHED", rtype=" Info ")   # by record_type
    info_id = obj("INFO-0002", CONDE, dec("LICENSED_PUBLIC", "R0", exhibit="EXHIBIT_NA"))   # by id - its Conde text must not reach the works
    odd = [None, "x", {"objectId": "R-NONE", "rights": None, "record": None},
           {"objectId": "B-STR", "rights_status": "IN_COPYRIGHT", "rights": {"basis": "not a dict"}, "record": None}]
    # v1.2 (rule v0.5.2): the eight Augustins records as the rule now reads them, with the decisions v0.5.1 and v0.5.2 write
    placed_new = obj("O-NEW", TOULOUSE, dec(exhibit="EXHIBIT_FREE", placed_at="chambre de commerce, Toulouse"), museum="musée des Augustins", depo=COMMERCE)
    brayer_old = obj("B-OLD", STATE, dec("IN_COPYRIGHT", "R3", exhibit="EXHIBIT_NEEDS_DEPOSITOR", version=V051, deposit="Dépôt"), museum="musée des Augustins", depo=HERE)
    brayer_new = obj("B-NEW", STATE, dec("IN_COPYRIGHT", "R3", exhibit="EXHIBIT_NEEDS_DEPOSITOR", deposit="Dépôt de l'Etat"), museum="musée des Augustins", depo=HERE)
    own_here = obj("H-OWN", TOULOUSE, dec(), museum="musée des Augustins", depo=HERE)   # the museum's own work, Lieu de depot the museum: neither
    img_old = obj("Q-OLD", d=dec("QUARANTINE_IMAGE_RIGHTS", "R1b", True, "EXHIBIT_NEEDS_CONSENT", V051, ORPHAN))
    img_new = obj("Q-NEW", d=dec("QUARANTINE_IMAGE_RIGHTS", "R1b", True, "EXHIBIT_NEEDS_CONSENT", V, INC))
    ooc_person = obj("Q-PER", d=dec("PENDING_OOC_6_MONTHS", "override", True, "EXHIBIT_NEEDS_RIGHTS_HOLDER", V051, ORPHAN, decided_by_person=True))
    everything = [conde_ok, conde_bad, aug_ok, aug_bad, person, undecided, fixture, leftover, outgoing, awaiting, undetermined, info_rt, info_id]
    data_aside = lambda x: x.split(' legal_status "')[0]                         # a deposit record's line ends with the record's own texts
    ids = lambda pairs: [i for i, _ in pairs]
    lines = lambda c: render(c, "selftest")
    cases = [   # (name, view, test on count(view))
        ("cachet_v0 on the two legal statuses: Conde a ban not a deposit, Augustins a deposit not a ban", [],
         lambda c: deposit_clause({"legal_status": CONDE}) is None and loan_ban_clause({"legal_status": CONDE}) == "Interdiction de prêt et de dépôt"
         and deposit_clause({"legal_status": AUG}) == "Dépôt du musée du Louvre" and loan_ban_clause({"legal_status": AUG}) is None),
        ("Conde loan ban carried by its decision: a ban, no deposit, the CHECKs OK", [conde_ok],
         lambda c: c["bans"] == {"musée Condé": 1} and not (c["received"] or c["elsewhere"] or c["deposit_missing"] or c["ban_missing"] or c["leftovers"])),
        ("Augustins 'depot du musee du Louvre' in the legal status: a deposit received, CHECK OK", [aug_ok],
         lambda c: c["received"] == {"musée des Augustins": 1} and not (c["elsewhere"] or c["bans"] or c["deposit_missing"])
         and [(r[3], r[6]) for r in c["deposit_records"]] == [("received", "Dépôt du musée du Louvre")]),
        ("v1.2 Lieu de depot 'depot ; Toulouse ; chambre de commerce' under v0.5.1's decision: placed elsewhere, NOT received - the place CHECK"
         " FOUND 1 and the bare deposit on the leftovers line", [outgoing],
         lambda c: c["elsewhere"] == {"musée des Augustins": 1} and not c["received"] and deposit_clause(outgoing["record"]) is None
         and [(r[3], r[6]) for r in c["deposit_records"]] == [("placed elsewhere", "chambre de commerce, Toulouse")]
         and c["placed_missing"] == [("O-DEPO", False)] and c["leftovers"] == ["O-DEPO"] and not c["deposit_missing"]),
        ("v1.2 the same work under v0.5.2's decision (basis.placed_at, the copyright travel code): every CHECK OK", [placed_new],
         lambda c: c["elsewhere"] == {"musée des Augustins": 1} and not (c["placed_missing"] or c["leftovers"] or c["deposit_missing"])
         and "CHECK every work placed elsewhere carries its place and no deposit on its decision: OK" in lines(c)),
        ("v1.2 00000083429 (the State's work, Lieu de depot the museum itself): a deposit received; v0.5.1's bare 'Depot' FOUND, v0.5.2's credit OK",
         [brayer_old, brayer_new],
         lambda c: c["received"] == {"musée des Augustins": 2} and not c["elsewhere"] and c["deposit_missing"] == [("B-OLD", False)]
         and deposit_clause(brayer_new["record"]) == "Dépôt de l'Etat" and not c["leftovers"]),
        ("v1.2 the museum's own work whose Lieu de depot is the museum itself: neither received nor placed, listed as neither", [own_here],
         lambda c: not (c["received"] or c["elsewhere"] or c["deposit_missing"] or c["placed_missing"]) and [r[3] for r in c["deposit_records"]] == ["neither"]),
        ("v1.2 the statement: the rule's InC-OW-EU on image rights FOUND 1, its InC OK; a person's stands (info line)", [img_old, img_new, ooc_person],
         lambda c: c["statement_old"] == [("Q-OLD", False), ("Q-PER", True)]
         and "CHECK every decision by the rule carries its status's statement (In Copyright for image rights and out of commerce): FOUND 1" in lines(c)
         and "info: a person's decisions with a statement the rule no longer writes (they stand): 1 - Q-PER" in lines(c)),
        ("v1.2 a Lieu de depot with no 'depot' clause ('Toulouse ; chambre de commerce'): not read by the rule, on its own info line",
         [obj("U-DEPO", TOULOUSE, dec(), museum="musée des Augustins", depo="Toulouse ; chambre de commerce"), placed_new],
         lambda c: c["depo_unread"] == ["U-DEPO"] and c["elsewhere"] == {"musée des Augustins": 1}
         and "  records whose Lieu de depot is filled but states no deposit (the rule does not read them), real and synthetic: 1 - U-DEPO" in lines(c)),
        ("deposit missing from its decision: deposit CHECK FOUND 1", [aug_ok, aug_bad], lambda c: c["deposit_missing"] == [("A-BAD", False)]),
        ("loan ban missing from its decision: ban CHECK FOUND 1", [conde_ok, conde_bad], lambda c: c["ban_missing"] == [("C-BAD", False)]),
        ("a person's override: decided by a person, not by the rule", [person],
         lambda c: (c["by_person"], c["by_rule"], c["undetermined"]) == (1, 0, 0) and c["versions"] == {f"(a person: {V})": 1}),
        ("the assistant's PUBLIC_DOMAIN with needs_human (confirm-first): decided by the rule AND awaiting confirmation", [awaiting],
         lambda c: (c["by_rule"], c["rule_pd"], c["awaiting"], c["undetermined"], c["by_person"]) == (1, 1, 1, 0, 0)),
        ("UNDETERMINED (R6): the rule could not decide, not decided by the rule", [undetermined],
         lambda c: (c["undetermined"], c["by_rule"], c["rule_pd"], c["awaiting"]) == (1, 0, 0, 0)),
        ("practical information (record_type info, or an INFO- id): no work counts it, its own Public now line", [conde_ok, info_rt, info_id],
         lambda c: (c["objects"], c["real"], c["info"], c["decided"]) == (3, 1, 2, 1) and c["status"] == {"PUBLIC_DOMAIN": 1}
         and c["museums"] == c["bans"] == {"musée Condé": 1} and not c["ban_missing"] and c["public_info"] == {"LICENSED_PUBLIC": 1}
         and "  practical information entries: 1  (LICENSED_PUBLIC 1)" in lines(c)),
        ("no decision: NOT_CLEARED, outside the decision counts", [undecided], lambda c: c["status"] == {"NOT_CLEARED": 1} and c["decided"] == 0),
        ("a synthetic fixture: outside the real-work counts, its deposit listed and flagged", [fixture],
         lambda c: (c["real"], c["fixtures"]) == (0, 1) and not (c["status"] or c["received"] or c["elsewhere"]) and c["public_fixtures"] == {"PUBLIC_DOMAIN": 1}
         and c["fixture_deposits"] == {"received": 1} and [(r[0], r[2]) for r in c["deposit_records"]] == [("SYN-0001", True)]),
        ("an old leftover (basis.deposit, no deposit in the record): on the info line", [leftover],
         lambda c: c["leftovers"] == ids(c["ban_missing"]) == ["L-OLD"] and not c["received"] and c["versions"] == {OLD: 1}),
        ("missing fields (rights None, record None, basis not a dict): counted, no crash", odd,
         lambda c: (c["objects"], c["real"], c["decided"], c["by_rule"]) == (4, 2, 1, 1) and c["museums"] == {"(none)": 2}),
        ("the whole view: the totals add up; received and placed elsewhere apart", everything,
         lambda c: (c["real"], c["fixtures"], c["info"], c["decided"], c["by_rule"], c["rule_pd"], c["awaiting"], c["undetermined"],
                    c["by_person"]) == (10, 1, 2, 9, 7, 6, 1, 1, 1) and c["by_rule"] + c["undetermined"] + c["by_person"] == c["decided"]
         and ids(c["deposit_missing"]) == ["A-BAD"] and ids(c["placed_missing"]) == ["O-DEPO"] and ids(c["ban_missing"]) == ["C-BAD", "L-OLD"]
         and c["public"] == {"PUBLIC_DOMAIN": 1} and sorted(c["leftovers"]) == ["L-OLD", "O-DEPO"]
         and (sum(c["received"].values()), sum(c["elsewhere"].values()), len(c["deposit_records"])) == (2, 1, 4)),
        ("the report renders: ASCII labels (record texts aside), the FOUND lines, read-only last",
         [dict(o, source_museum="Museum A") for o in everything + [brayer_old, img_old]],
         lambda c: lines(c)[-1] == "Read-only: nothing was changed." and all(data_aside(x).isascii() for x in lines(c))
         and "CHECK every loan ban the record states is on its decision: FOUND 2" in lines(c)
         and "CHECK every deposit received the record states is on its decision, in the rule's words: FOUND 2" in lines(c)
         and "CHECK every work placed elsewhere carries its place and no deposit on its decision: FOUND 1" in lines(c)),
        ("the deposit list stops at 30", [obj(f"D-{i:02d}", AUG, museum="musée des Augustins") for i in range(35)],
         lambda c: len(c["deposit_records"]) == 35 and sum(' legal_status "' in x for x in lines(c)) == 30 and "    ... and 5 more" in lines(c)),
        ("an empty view renders", [], lambda c: lines(c)[-1] == "Read-only: nothing was changed."),
    ]
    fails = 0
    for name, view, test in cases:
        try:
            ok = bool(test(count(view)))
        except Exception as e:                           # a crash is a failure, named
            ok, name = False, f"{name} ({type(e).__name__}: {e})"
        fails += not ok
        print(("ok   " if ok else "FAIL ") + name)
    print(f"{len(cases) - fails} ok, {fails} failure(s)")
    return 1 if fails else 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")       # before --help too: the docstring quotes French
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--view", default="records_view.json")
    ap.add_argument("--selftest", action="store_true", help="offline: check the counts on a small in-memory view")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    try:
        with open(a.view, encoding="utf-8-sig") as f:
            view = json.load(f)
    except FileNotFoundError:
        print(f"{a.view} not found - run  python data\\load_events.py --replay  first (dev box)"); return 1
    except ValueError as e:
        print(f"{a.view} is not valid JSON ({e}) - run  python data\\load_events.py --replay  again (dev box)"); return 1
    if isinstance(view, dict):
        view = view["objects"] if "objects" in view else list(view.values())
    print("\n".join(render(count(view), a.view)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
