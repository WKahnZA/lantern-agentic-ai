"""seed_museum_history.py - Lantern (sample museum: MNAR) - the museum in motion (9 October 2026)

Today the demonstration collection reads as a system that has barely run: 126 public, 369 stuck at the rights officer (362 deposits
+ 7 undetermined), no cataloguing history beyond the pool, no licences. This script writes the EVENTS a working museum would have
written - in the personas' names, dated now (the letters carry their own earlier dates), through the same rules and the same
sequence as the live scenes - so the Workbench, the Boards and the visitor page show a museum three weeks after go-live.

v1.1 (13 Oct 2026 - rule v0.5, Alex: deposits as a live museum handles them, nothing invented): the consent letters are
withdrawn - a deposit is decided by copyright like any work, so --apply writes no letter; the withdrawal in --decide is a real-world
one - a rights claim on one published work (an heir disputes the author's date of death), the rights officer re-decides it as
undetermined with that reason, and the sequence withdraws it. The codes come from cachet_v0.licences(), as the Workbench's do.

What is real and what is scripted (said plainly, recorded in docs/decisions-log.md 9 Oct):
  consents     WITHDRAWN 13 Oct (rule v0.5) - was: one letter per depositor (fictional reference and date, labelled) -> DepositorConsentRecorded per work + a request to
               the rights rule alone; Cachet v0.4 RE-DECIDES FOR REAL (public domain -> published; in copyright -> text only);
               the two smallest depositors covering >= --hold-works works are HELD BACK so the in-tray is not empty
  enrichment   AssistantsRequested on N objects (the 30 reserve first-catalogued + already-public records re-read):
               Folio and Loupe RUN FOR REAL on the host (~15 s each, ~3 cents each) - transcripts and all
  decisions    (--decide, later) the curator persona FOLLOWS THE CHECKER: Loupe clear -> accepted as is; low confidence /
               title changed -> edited (the flagged fields keep the record's own value); a date or authority mismatch -> returned
               with Loupe's wording, once (the second proposal is accepted). Scripted - the Boards' acceptance rate is a SEEDED
               number and is never spoken as measured
  licences     --licences N requests on public works (educational web -> issued by the rule; commercial print -> rate-card draft;
               an in-copyright work -> referred): the host answers FOR REAL
  withdrawal   (--decide, later) one published public-domain work the rule decided (not a deposit, not the pool or the evaluation set):
               a rights claim - Julien re-decides it as UNDETERMINED with the claim as the reason -> the sequence withdraws it FOR
               REAL within the minute (demo beat 7's evidence; M8). v1 (9 Oct) had a depositor withdraw a consent letter - withdrawn
Never touched: the demo pool (data/demo/demo-set.json), the fixtures, the 20 evaluation records (data/eval/echo_questions.json),
the practical-information entries, anything a person has already decided.

Dev box, repo root, AFTER deploy-workbench and deploy-host (13 Oct: Workbench v5.29, host with rule v0.5):
    python data\\seed_museum_history.py --plan                        what would be written (no write)
    python data\\seed_museum_history.py --apply                       enrichment requests + licences (no letters since 13 Oct)
    python data\\seed_museum_history.py --apply --enrich 200          (default 200: the 30 reserve + 170 public records)
    ... wait for the host (~50 min for 200; watch:  az containerapp logs show -n ca-agents-museum-demo-frc -g rg-museum-demo --tail 20) ...
    python data\\seed_museum_history.py --decide --plan               what the curator persona would decide
    python data\\seed_museum_history.py --decide                      write the decisions (a second run picks up the returned ones)
Options: --hold-works 20 · --enrich 200 · --licences 6 · --no-revocation · --events-file (offline plan from an export)
Evidence of each run: data/demo/seed-<date>-<phase>.json. Idempotent: a consent already recorded, a request already made, a
proposal already decided is skipped.
"""
from __future__ import annotations
import argparse, collections, datetime, json, os, random, re, sys, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(REPO, "src", "agents"))
from load_events import get_container, now_iso, current_record
import cachet_v0 as cachet

VERSION = "seed-museum-history-v1.1.1-2026-10-13"   # v1.1.1: the depositor key reads a deposit as rule v0.5.1 does (a donor's loan ban is no deposit) · v1.1: no consent letters; the withdrawal is a rights claim (rule v0.5)
POOL_FILE = os.path.join(REPO, "data", "demo", "demo-set.json")
EVAL_FILE = os.path.join(REPO, "data", "eval", "echo_questions.json")
EVIDENCE_DIR = os.path.join(REPO, "data", "demo")

# the personas as the Workbench signs them (AUTH_MODE=persona) - the same names in the Register
JULIEN  = {"type": "person", "id": "julien@demo",  "display": "Julien Costa",     "roles": ["RightsOfficer"], "mode": "simulated"}
MARGAUX = {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay", "roles": ["Curator"],       "mode": "simulated"}
CLAIRE  = {"type": "person", "id": "claire@demo",  "display": "Claire Moreau",    "roles": ["VisitorServices"], "mode": "simulated"}

# the Workbench's own field map (i18n.PROPOSAL_TO_RECORD) - kept here so the script needs no FastAPI import
PROPOSAL_TO_RECORD = {"title_display": "title", "author_display": "author", "date_normalised": "date", "technique": "technique", "dimensions": "dimensions",
                      "period": "period", "school": "school", "subject": "subject", "inscription": "inscription", "description": "description", "keywords": "keywords"}
RETURN_FLAGS = ("date_outside_author_life", "authority_mismatch")
EDIT_FLAGS = ("low_confidence", "title_changed_words")
LICENCE_REQUESTS = [   # requester · organisation · use · format · territory · months · purpose  (fictional, labelled by the organisation names)
    ("Mme Inès Rahmani", "Lycée Voltaire (Paris)", "education", "web", "france", 12, "Dossier pédagogique en ligne sur le portrait au XIXe siècle"),
    ("M. Tomás Herrera", "Universidad de Salamanca", "research", "web", "eu", 36, "Article de recherche (open access) sur la sculpture animalière"),
    ("Mme Aurélie Fabre", "Médiathèque de Montreuil", "education", "web", "france", 24, "Exposition virtuelle « Objets du quotidien »"),
    ("M. Lukas Brandt", "Éditions Hartmann (Munich)", "catalogue", "print", "eu", 60, "Catalogue raisonné, tirage 2 000 exemplaires"),
    ("Mme Sophie Lenoir", "Agence Lenoir & Partners", "advertising", "high_resolution", "world", 12, "Campagne d'affichage pour une marque de thé"),
    ("M. Paul Vigny", "Vigny Films", "film_tv", "high_resolution", "world", 36, "Documentaire télévisé sur la peinture romantique"),
]


def norm_depositor(raw: str) -> str:
    """The Workbench's depositor_key (main.py v5.24): the deposit clause of a compound status, lower-case, accents folded,
    'dépôt de/du/de la/des' and years removed, spaces squeezed. v1.1.1 (13 Oct 2026): the clause is the one the rule's test finds
    (cachet_v0.states_deposit, v0.5.1) - « interdiction de prêt et de dépôt » (musée Condé) names no depositor."""
    parts = [x.strip() for x in str(raw or "").split(";") if x.strip()]
    raw = next((x for x in parts if cachet.states_deposit(x)), raw or "")
    t = unicodedata.normalize("NFKD", raw or "").encode("ascii", "ignore").decode("ascii").lower()
    t = re.sub(r"\b(depot|dep[oô]t)\b\s*(de la|de l'|du|des|de|d')?\s*", " ", t)
    t = re.sub(r"\b(1[0-9]{3}|20[0-9]{2})\b", " ", t)
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip() or "(no depositor named in the record)"


def _refs_from(path: str) -> set[str]:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return set()
    if isinstance(data, dict):
        data = data.get("objects") or data.get("refs") or data.get("questions") or list(data.keys())
    refs = set()
    for item in data:
        if isinstance(item, str):
            refs.add(item)
        elif isinstance(item, dict):
            r = next((item[k] for k in ("ref", "objectId", "id") if item.get(k)), None)
            if r:
                refs.add(str(r))
    return refs


def by_object(events: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = collections.defaultdict(list)
    for e in events:
        out[str(e.get("objectId"))].append(e)
    for k in out:
        out[k].sort(key=lambda e: int(e.get("seq") or 0))
    return out


def latest(evs: list[dict], etype: str) -> dict | None:
    xs = [e for e in evs if e.get("type") == etype]
    return max(xs, key=lambda e: int(e.get("seq") or 0)) if xs else None


def is_person(e: dict | None) -> bool:
    return bool(e and isinstance(e.get("actor"), dict) and e["actor"].get("type") == "person")


def meta_of(evs: list[dict]) -> dict:
    reg = next((e for e in evs if e.get("type") == "ObjectRegistered"), {}) or {}
    imp = next((e for e in evs if e.get("type") == "MetadataImported"), {}) or {}
    rec, _ = current_record(evs)
    return {"synthetic": bool((reg.get("payload") or {}).get("isSynthetic")), "record_type": (rec.get("record_type") or (imp.get("payload") or {}).get("record", {}).get("record_type") or "object"),
            "record": rec}


class Writer:
    def __init__(self, container, dry: bool):
        self.container, self.dry, self.written, self.by_type = container, dry, [], collections.Counter()

    def write(self, evs: list[dict], ref: str, etype: str, actor: dict, payload: dict) -> dict:
        seq = max([int(e.get("seq") or 0) for e in evs] + [0]) + 1
        ev = {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": etype, "ts": now_iso(), "actor": actor,
              "payload": {**payload, "seeded": True}, "writtenBy": VERSION}
        if not self.dry:
            self.container.create_item(ev)                      # create, never upsert - the ledger is append-only (Z2)
        evs.append(ev); self.written.append({"ref": ref, "seq": seq, "type": etype}); self.by_type[etype] += 1
        return ev


# ---------------------------------------------------------------- phase 1: consents
def plan_consents(by_obj: dict, protected: set[str], hold_works: int) -> tuple[list[dict], list[dict]]:
    groups: dict[str, dict] = {}
    for ref, evs in by_obj.items():
        if ref in protected:
            continue
        rd = latest(evs, "RightsDetermined")
        if not rd or (rd.get("payload") or {}).get("rights_status") != "BLOCKED_DEPOT" or is_person(rd):
            continue
        m = meta_of(evs)
        if m["record_type"] != "object" or m["synthetic"] or m["record"].get("deposit_consent"):
            continue
        raw = str(m["record"].get("deposit") or (rd["payload"].get("basis") or {}).get("deposit") or m["record"].get("legal_status") or "").strip()
        key = norm_depositor(raw)
        g = groups.setdefault(key, {"key": key, "name": raw or key, "refs": []})
        g["refs"].append(ref)
    ordered = sorted(groups.values(), key=lambda g: (len(g["refs"]), g["name"]))   # smallest first
    # held back: ONE depositor of a size near --hold-works (so the in-tray shows a real depositor, not a dozen stragglers), then the
    # smallest ones until at least --hold-works works keep waiting - "two depositors have not answered yet"
    held, n_held = [], 0
    mid = [g for g in ordered if hold_works // 2 <= len(g["refs"]) <= hold_works * 2]
    if mid:
        g0 = min(mid, key=lambda g: abs(len(g["refs"]) - hold_works)); held.append(g0); n_held += len(g0["refs"])
    for g in ordered:
        if g in held:
            continue
        if n_held >= hold_works:
            break
        held.append(g); n_held += len(g["refs"])
    kept = [g for g in ordered if g not in held]
    kept.sort(key=lambda g: -len(g["refs"]))
    rnd = random.Random(20261009)
    for i, g in enumerate(kept, 1):
        day = datetime.date(2026, 9, 1) + datetime.timedelta(days=rnd.randint(0, 27))      # the letter's own date - fictional, labelled
        g["reference"] = f"MNAR-DEP-2026-{i:03d}"; g["letter_date"] = day.isoformat()
        g["scope"] = "texts" if (i % 7 == 0) else "texts_and_photographs"                      # one depositor in seven consents to the texts only
    return kept, held


def apply_consents(w: Writer, by_obj: dict, kept: list[dict]) -> None:
    for g in kept:
        payload = {"depositor": g["name"], "depositor_key": g["key"], "reference": g["reference"], "letter_date": g["letter_date"], "scope": g["scope"],
                   "note": "Courrier fictif de la démonstration (le déposant est réel dans la notice ; la lettre ne l'est pas).", "works": len(g["refs"]), "role": JULIEN["roles"]}
        for ref in g["refs"]:
            evs = by_obj[ref]
            w.write(evs, ref, "DepositorConsentRecorded", JULIEN, payload)
            w.write(evs, ref, "AssistantsRequested", JULIEN, {"for": "cachet", "reason": f"Consentement du déposant enregistré — lettre du {g['letter_date']}, réf. {g['reference']}", "after": "consent", "role": JULIEN["roles"]})


# ---------------------------------------------------------------- phase 2: enrichment requests
def plan_enrichment(by_obj: dict, protected: set[str], n: int) -> tuple[list[str], list[str]]:
    fresh, public = [], []
    for ref, evs in sorted(by_obj.items()):
        if ref in protected:
            continue
        m = meta_of(evs)
        if m["record_type"] != "object" or m["synthetic"] or not m["record"].get("title"):
            continue
        if latest(evs, "AssistantsRequested") or latest(evs, "MetadataProposed"):
            continue                                              # already asked or proposed (the pool, the live scenes)
        rv = latest(evs, "RecordValidated")
        if rv is None:
            fresh.append(ref)                                     # the reserve: never catalogued here
        elif (rv.get("payload") or {}).get("decision") == "carried_over" and latest(evs, "Published"):
            public.append(ref)                                    # carried over and public: a re-read enriches it
    take_fresh = fresh[:min(len(fresh), n)]
    take_public = public[:max(0, n - len(take_fresh))]
    return take_fresh, take_public


def apply_enrichment(w: Writer, by_obj: dict, fresh: list[str], public: list[str]) -> None:
    for ref in fresh:
        w.write(by_obj[ref], ref, "AssistantsRequested", MARGAUX, {"reason": "Premier catalogage par les assistants (réserve)", "after": "seed", "role": MARGAUX["roles"]})
    for ref in public:
        w.write(by_obj[ref], ref, "AssistantsRequested", MARGAUX, {"reason": "Enrichissement — relecture de la notice publiée par les assistants", "after": "seed", "role": MARGAUX["roles"]})


# ---------------------------------------------------------------- phase 3: the curator persona follows the checker
def merged(record: dict, proposal: dict, keep: set[str]) -> dict:
    after = dict(record or {})
    for f, spec in (proposal or {}).items():
        target = PROPOSAL_TO_RECORD.get(f, f) or f
        if f in keep and after.get(target) not in (None, ""):
            continue                                              # the flagged field keeps the record's own value
        val = spec.get("value") if isinstance(spec, dict) else spec
        if isinstance(val, list):
            val = " ; ".join(str(v) for v in val)
        if val not in (None, ""):
            after[target] = val
    return after


def plan_decisions(by_obj: dict) -> list[dict]:
    out = []
    for ref, evs in sorted(by_obj.items()):
        req = latest(evs, "AssistantsRequested")
        if not req or (req.get("payload") or {}).get("after") not in ("seed", "returned") or not (req.get("payload") or {}).get("seeded"):
            continue
        prop = latest(evs, "MetadataProposed")
        if not prop or int(prop.get("seq") or 0) < int(req.get("seq") or 0):
            continue                                              # the host has not answered this request yet
        decided = [e for e in evs if e.get("type") in ("RecordValidated", "RecordEdited") and int((e.get("payload") or {}).get("proposal_seq") or -1) == int(prop["seq"])]
        if decided:
            continue
        chk = next((e for e in evs if e.get("type") == "ProposalChecked" and int((e.get("payload") or {}).get("checked_seq") or 0) == int(prop["seq"])), None)
        flags = [f.get("code") if isinstance(f, dict) else str(f) for f in ((chk or {}).get("payload") or {}).get("flags") or []]
        returned_before = any(e.get("type") == "RecordEdited" and (e.get("payload") or {}).get("decision") == "returned" and (e.get("payload") or {}).get("seeded") for e in evs)
        if any(f in RETURN_FLAGS for f in flags) and not returned_before:
            kind = "returned"
        elif any(f in EDIT_FLAGS for f in flags):
            kind = "edited"
        else:
            kind = "accepted_as_is"
        out.append({"ref": ref, "proposal_seq": int(prop["seq"]), "kind": kind, "flags": flags, "proposal": prop["payload"].get("proposal") or {},
                    "flag_text": " ; ".join(str((f.get("en") or f.get("fr") or f.get("code"))) for f in ((chk or {}).get("payload") or {}).get("flags") or [] if isinstance(f, dict))})
    return out


def apply_decisions(w: Writer, by_obj: dict, plan: list[dict]) -> None:
    for d in plan:
        evs = by_obj[d["ref"]]; rec, _ = current_record(evs)
        if d["kind"] == "returned":
            reason = f"Vérifier : {d['flag_text'] or 'date ou autorité incohérente'}"
            w.write(evs, d["ref"], "RecordEdited", MARGAUX, {"proposal_seq": d["proposal_seq"], "decision": "returned", "reason": reason, "role": MARGAUX["roles"]})
            w.write(evs, d["ref"], "AssistantsRequested", MARGAUX, {"reason": reason, "after": "returned", "proposal_seq": d["proposal_seq"], "role": MARGAUX["roles"]})
        elif d["kind"] == "edited":
            keep = {f for f in d["proposal"] if any(code in d["flags"] for code in EDIT_FLAGS)} if "title_changed_words" in d["flags"] else set()
            low = {f for f, spec in d["proposal"].items() if isinstance(spec, dict) and float(spec.get("confidence") or 0) < 0.6}
            after = merged(rec, d["proposal"], keep | low)
            w.write(evs, d["ref"], "RecordValidated", MARGAUX, {"proposal_seq": d["proposal_seq"], "decision": "edited", "record_after": after, "kept_fields": sorted(keep | low), "role": MARGAUX["roles"]})
        else:
            after = merged(rec, d["proposal"], set())
            w.write(evs, d["ref"], "RecordValidated", MARGAUX, {"proposal_seq": d["proposal_seq"], "decision": "accepted_as_is", "record_after": after, "role": MARGAUX["roles"]})


# ---------------------------------------------------------------- phase 4: licences · phase 5: the revocation
def plan_licences(by_obj: dict, protected: set[str], n: int) -> list[tuple[str, tuple]]:
    pd, ic = [], []
    for ref, evs in sorted(by_obj.items()):
        if ref in protected or not latest(evs, "Published") or latest(evs, "LicenceRequested"):
            continue
        rd = latest(evs, "RightsDetermined"); st = ((rd or {}).get("payload") or {}).get("rights_status")
        if meta_of(evs)["record_type"] != "object":
            continue
        (pd if st == "PUBLIC_DOMAIN" else ic if st == "IN_COPYRIGHT" else []).append(ref)
    reqs = LICENCE_REQUESTS[:n]
    out, i_pd = [], 0
    for r in reqs:
        want_ic = r[2] in ("catalogue",) and ic                   # one request lands on an in-copyright work -> referred
        if want_ic:
            out.append((ic.pop(0), r))
        elif i_pd < len(pd):
            out.append((pd[i_pd], r)); i_pd += 1
    return out


def apply_licences(w: Writer, by_obj: dict, plan: list[tuple[str, tuple]]) -> None:
    for ref, (requester, org, use, fmt, terr, months, purpose) in plan:
        w.write(by_obj[ref], ref, "LicenceRequested", CLAIRE, {"requester": requester, "organisation": org, "use": use, "format": fmt, "territory": terr,
                                                                "duration_months": months, "purpose": purpose, "channel": "workbench", "role": CLAIRE["roles"]})


CLAIM_NOTE = ("Réclamation d'un ayant droit reçue par courrier : la date de décès de l'auteur est contestée - droits à rétablir ; "
              "publication retirée en attendant.")
CLAIM_NOTE_EN = ("A rights claim received by letter disputes the author's date of death - the rights are to be re-established; "
                 "publication withdrawn meanwhile.")


def plan_revocation(by_obj: dict, protected: set[str]) -> str | None:
    """v1.1 (13 Oct 2026, rule v0.5): one published public-domain work the rule decided - not a person's decision, not a deposit,
    not synthetic, not in the pool or the evaluation set, still public (no Unpublished after its Published) - preferably one with
    no licence request, so the withdrawal tells one story. Never twice (a seeded claim, or v1's seeded consent withdrawal, ends it)."""
    for evs in by_obj.values():
        for e in evs:
            p = e.get("payload") or {}
            if e.get("type") == "RightsDetermined" and p.get("seeded") and ((p.get("basis") or {}).get("rights_claim")
                                                                           or (p.get("basis") or {}).get("consent_withdrawn")):
                return None
    fallback = None
    for ref, evs in sorted(by_obj.items()):
        if ref in protected:
            continue
        pub = latest(evs, "Published"); unp = latest(evs, "Unpublished"); rd = latest(evs, "RightsDetermined")
        if not pub or not rd or is_person(rd) or (unp and int(unp["seq"]) > int(pub["seq"])):
            continue
        p = rd.get("payload") or {}
        if p.get("rights_status") != "PUBLIC_DOMAIN" or (p.get("basis") or {}).get("deposit"):
            continue
        m = meta_of(evs)
        if m["record_type"] != "object" or m["synthetic"]:
            continue
        if not latest(evs, "LicenceRequested"):
            return ref
        fallback = fallback or ref
    return fallback


def apply_revocation(w: Writer, by_obj: dict, ref: str) -> dict:
    """The rights officer's decision on the claim, as the Workbench's Decide again writes it (v5.29): UNDETERMINED with a reason,
    the codes from cachet_v0.licences() - text and photograph blocked, the undetermined statement, the travel permission."""
    evs = by_obj[ref]; prev = (latest(evs, "RightsDetermined") or {}).get("payload") or {}
    m = meta_of(evs)
    basis = {"decided_by_person": True, "previous_rule": prev.get("rule"), "rights_claim": True}
    d = cachet.licences(cachet.Decision("UNDETERMINED", "override", dict(basis), note=CLAIM_NOTE, note_en=CLAIM_NOTE_EN),
                        m["record"], m["synthetic"], None)
    payload = {"rights_status": "UNDETERMINED", "rule": "override", "rule_version": prev.get("rule_version"), "confirmed_from_seq": None,
               "previous_status": prev.get("rights_status"), "basis": basis, "needs_human": False, "escalate_to": None,
               "metadata_licence_code": d.metadata_licence_code, "media_licence_code": d.media_licence_code,
               "rightsstatements_uri": d.rightsstatements_uri, "exhibition_code": d.exhibition_code,
               "attribution": prev.get("attribution"), "note": CLAIM_NOTE, "note_en": CLAIM_NOTE_EN, "role": JULIEN["roles"]}
    return w.write(evs, ref, "RightsDetermined", JULIEN, payload)


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description="the museum in motion - the events a working museum would have written")
    ap.add_argument("--plan", action="store_true"); ap.add_argument("--apply", action="store_true"); ap.add_argument("--decide", action="store_true")
    ap.add_argument("--hold-works", type=int, default=20, help="unused since 13 Oct 2026 (rule v0.5: no consent letters) - kept so old command lines still run")
    ap.add_argument("--enrich", type=int, default=200, help="objects the assistants re-read (the reserve first, then public records)")
    ap.add_argument("--licences", type=int, default=6); ap.add_argument("--no-revocation", action="store_true")
    ap.add_argument("--events-file", help="offline: a JSON-lines export instead of Cosmos (plan only)")
    a = ap.parse_args()
    if not (a.plan or a.apply or a.decide):
        ap.error("give --plan, --apply or --decide")
    dry = a.plan and not a.apply
    if a.events_file:
        with open(a.events_file, encoding="utf-8") as f:
            events = [json.loads(line) for line in f if line.strip()]
        container = None; dry = True
    else:
        container = get_container(create=False)
        events = list(container.query_items("SELECT * FROM c", enable_cross_partition_query=True))
    by_obj = by_object(events)
    protected = _refs_from(POOL_FILE) | _refs_from(EVAL_FILE)
    print(f"{len(events)} events - {len(by_obj)} objects - {VERSION} - protected {len(protected)} (pool + evaluation set){' - DRY RUN' if dry else ''}")
    w = Writer(container, dry)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    evidence = {"version": VERSION, "when": now_iso(), "dry_run": dry}

    if a.decide:
        plan = plan_decisions(by_obj)
        kinds = collections.Counter(d["kind"] for d in plan)
        print(f"\n== the curator persona follows the checker: {len(plan)} proposal(s) to decide - {dict(kinds)}")
        for d in plan[:12]:
            print(f"  {d['ref']:>16}  {d['kind']:14}  flags {d['flags'] or '-'}")
        if len(plan) > 12: print(f"  ... {len(plan) - 12} more")
        rev = None if a.no_revocation else plan_revocation(by_obj, protected)
        print(f"\n== withdrawal: {rev or 'none'} (a published public-domain work - a rights claim: Julien re-decides it as undetermined; the sequence withdraws it within the minute)")
        if not dry:
            apply_decisions(w, by_obj, plan)
            if rev:
                apply_revocation(w, by_obj, rev)
        evidence.update({"phase": "decide", "decisions": plan and [{k: v for k, v in d.items() if k != 'proposal'} for d in plan], "revocation": rev, "written": w.by_type})
    else:
        kept, held = [], []                                    # v1.1 (13 Oct, rule v0.5): no consent letters - plan_consents is no longer called
        print("\n== consents: withdrawn 13 Oct 2026 (rule v0.5 - a deposit is decided by copyright like any work; no letter is written)")
        for g in kept[:15]:
            print(f"  {len(g['refs']):4}  {g['reference']}  {g['letter_date']}  {g['scope']:22}  {g['name'][:70]}")
        if len(kept) > 15: print(f"  ... {len(kept) - 15} more")
        for g in held:
            print(f"  HELD {len(g['refs']):3}  {g['name'][:70]}")
        fresh, public = plan_enrichment(by_obj, protected, a.enrich)
        print(f"\n== enrichment: {len(fresh)} fresh (first cataloguing) + {len(public)} public records re-read = {len(fresh) + len(public)} requests (~{(len(fresh) + len(public)) * 15 // 60} min on the host)")
        lic = plan_licences(by_obj, protected, a.licences)
        print(f"\n== licences: {len(lic)} request(s)")
        for ref, r in lic:
            print(f"  {ref:>16}  {r[2]:11} {r[3]:15} {r[4]:6}  {r[1]}")
        print("\n== withdrawal: in the --decide phase (a rights claim on one published work)")
        if not dry:
            apply_consents(w, by_obj, kept); apply_enrichment(w, by_obj, fresh, public); apply_licences(w, by_obj, lic)
        evidence.update({"phase": "apply", "consents": [{k: v for k, v in g.items()} for g in kept], "held": [{"name": g["name"], "works": len(g["refs"])} for g in held],
                         "enrichment": {"fresh": fresh, "public": public}, "licences": [{"ref": r, "request": q} for r, q in lic], "written": w.by_type})
    print(f"\nwritten: {dict(w.by_type) or 'nothing (dry run)'}")
    if not a.events_file:
        os.makedirs(EVIDENCE_DIR, exist_ok=True)
        path = os.path.join(EVIDENCE_DIR, f"seed-{stamp}-{'decide' if a.decide else 'apply'}{'-plan' if dry else ''}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(evidence, f, ensure_ascii=False, indent=1, default=str)
        print(f"evidence: {os.path.relpath(path, REPO)}")
    if not dry and not a.decide:
        print("\nnext: the host works through the enrichment requests (~15 s each);")
        print("      then  python data\\seed_museum_history.py --decide --plan   and   --decide  (twice: the returned ones get a second proposal)")
        print("      then the picture chain again (make_open_licence_list.py --also-public-domain-works -> attach_open_licences.py) for the newly public works")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
