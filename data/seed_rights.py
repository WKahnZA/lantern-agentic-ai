"""seed_rights.py - Lantern (sample museum: MNAR)

Seeds the RIGHTS MODEL for every object in the event store by appending ONE event per object:

    RightsSeeded (seq 3)  payload = {
        rights_status:   "NOT_CLEARED"            <- the official status. Only the Rights agent (Cachet, L3) or a
                                                     human ever changes it, through RightsDetermined events.
        rights_hint:     PUBLIC_DOMAIN | IN_COPYRIGHT | UNDETERMINED | DEPOT   <- what the DATA suggests; input
                                                     to the rights engine, never shown to visitors, never a decision.
        metadata_licence: what the NOTICE text may be published under
        media_licence:    what the IMAGE may be published under (a second, separate licence - two licences per object)
        rightsstatements_uri: the RightsStatements.org statement that matches the hint (UND until determined)
        attribution:      the credit line that must travel with the record
        basis:            the fields the hint was computed from, so a human can check the reasoning
    }

The rule of the design (ADR-003 / D-06): the data may SUGGEST, the engine DECIDES within policy, a person can always
override. That is why rights_status stays NOT_CLEARED here even when the hint is PUBLIC_DOMAIN.

Runs on the dev box (Cosmos DB is private). Safe to run twice (upsert on a deterministic id).

    python seed_rights.py --dry-run          # reads records_view.json, writes rights_seed.jsonl, prints the distribution
    python seed_rights.py                    # upserts the RightsSeeded events into museum/events
    python load_events.py --replay           # rebuilds records_view.json - every object now carries "rights"

Hint rules (deliberately simple, documented so they can be defended):
    DEPOT          a clause of legal_status or deposit states a deposit       -> depositor's consent needed before any publication (statement stays UND)
                   (13 Oct 2026: cachet_v0.deposit_clause's test - it begins with "dépôt"/"depot" or says "en dépôt"; the musée Condé's
                   « interdiction de prêt et de dépôt » is a donor's loan ban, not a deposit)
    IN_COPYRIGHT   Joconde rights flag true, or artist_under_rights == oui, or the author's death year > (this year - 71)
    PUBLIC_DOMAIN  public_domain_date in the past, or the author's death year <= (this year - 71), or a date before 1850
                   with no death year (a 175-year-old work whose maker is unknown is public domain in every plausible case)
    UNDETERMINED   everything else (anonymous 20th c., no dates, illegible signature ...)  -> escalate to a human
Wartime extensions and posthumous-work rules are NOT modelled here; counsel confirms edge cases (Evidence Sheet).
"""
import argparse, datetime, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "agents"))
from load_events import get_container, now_iso  # same connection settings as the loader
from cachet_v0 import deposit_clause            # 13 Oct 2026: the rights rule's one deposit test (v0.5.1)

ACTOR = {"type": "system", "id": "rights-seed", "display": "Rights model seed (seed_rights.py)"}
THIS_YEAR = datetime.date.today().year
PD_CUTOFF_YEAR = THIS_YEAR - 71          # died in or before this year -> 70 full years have elapsed -> public domain (base rule)

RS = {  # RightsStatements.org, version 1.0
    "PUBLIC_DOMAIN": "https://creativecommons.org/publicdomain/mark/1.0/",  # RightsStatements.org itself points public-domain works to the CC Public Domain Mark
    "IN_COPYRIGHT": "http://rightsstatements.org/vocab/InC/1.0/",
    "UNDETERMINED": "http://rightsstatements.org/vocab/UND/1.0/",
    "DEPOT": "http://rightsstatements.org/vocab/UND/1.0/",
}
ATTRIBUTION_REAL = ("Source : base Joconde, Ministère de la Culture, sous Licence Ouverte / Open Licence 2.0 - "
                    "notice adaptée pour la démonstration ; détenteur réel : {source_museum}")
ATTRIBUTION_SYN = "Objet fictif (fixture de démonstration) - Musée National des Arts Réunis, musée fictif"

DEATH = re.compile(r"\(\s*(?:[^()]*?[;,-]\s*)?(\d{4})\s*\)|(\d{4})\s*-\s*(\d{4})|†\s*(\d{4})|mort[e]? en (\d{4})|died (\d{4})")


def death_year(author):
    """Best-effort: the LAST 4-digit year inside the author string, if it looks like a life span or death date."""
    if not author:
        return None
    m = re.search(r"(\d{4})\s*[-–]\s*(\d{4})\s*\)", author)     # "(1896-1976)" or "(fictional, 1889–1954)"
    if m:
        return int(m.group(2))
    m = re.search(r"(\d{4})\s*[-–]\s*\)", author)                # "(1962-)" living
    if m:
        return 9999
    m = re.search(r"\b(?:mort|died|†)\D{0,10}(\d{4})", author, re.I)
    if m:
        return int(m.group(1))
    return None


def first_year(text):
    m = re.search(r"(1[0-9]{3}|20[0-9]{2})", text or "")
    return int(m.group(1)) if m else None


def hint_for(rec):
    basis = {}
    clause = deposit_clause(rec)                 # 13 Oct 2026: a clause that states a deposit, never a donor's « interdiction de prêt et de dépôt »
    if clause:
        basis["deposit"] = clause[:80]
        return "DEPOT", basis
    flag = str(rec.get("rights_flag") or rec.get("artist_under_rights") or "").strip().lower() in ("true", "oui", "1", "yes")
    dy = death_year(rec.get("author"))
    pdd = (rec.get("public_domain_date") or "").strip()
    if pdd:
        basis["public_domain_date"] = pdd
        y = first_year(pdd)
        if y and y <= THIS_YEAR:
            return "PUBLIC_DOMAIN", basis
    if dy:
        basis["author_death_year"] = dy
        if dy == 9999 or dy > PD_CUTOFF_YEAR:
            return "IN_COPYRIGHT", basis
        return "PUBLIC_DOMAIN", basis
    if flag:
        basis["joconde_rights_flag"] = True
        return "IN_COPYRIGHT", basis
    y = first_year(rec.get("date"))
    if y:
        basis["work_date_year"] = y
        if y < 1850:
            return "PUBLIC_DOMAIN", basis
    return "UNDETERMINED", basis


def seed_event(obj):
    rec = obj.get("record") or {}
    synthetic = bool(obj.get("isSynthetic"))
    hint, basis = hint_for(rec)
    payload = {
        "rights_status": "NOT_CLEARED",
        "rights_hint": hint,
        "metadata_licence": "Licence Ouverte 2.0 (notice) - publishable once validated" if not synthetic else "fictional - publishable once validated",
        "media_licence": "TO_DETERMINE - photograph rights are separate from the work's",
        "rightsstatements_uri": RS[hint],
        "attribution": (ATTRIBUTION_REAL.format(source_museum=obj.get("source_museum") or "?") if not synthetic else ATTRIBUTION_SYN),
        "basis": basis,
        "rule_version": "seed-v1-2026-09",
    }
    if synthetic and isinstance(rec.get("expected"), dict) and rec["expected"].get("rights_status"):
        payload["expected_by_fixture"] = rec["expected"]["rights_status"]   # what the engine SHOULD conclude - the test oracle
    return {"id": f"{obj['objectId']}:0003", "objectId": obj["objectId"], "seq": 3, "type": "RightsSeeded",
            "ts": now_iso(), "actor": ACTOR, "payload": payload}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--view", default="records_view.json", help="output of load_events.py --replay")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    with open(args.view, encoding="utf-8-sig") as f:
        objects = json.load(f)
    events = [seed_event(o) for o in objects]
    dist, syn = {}, {}
    for e in events:
        h = e["payload"]["rights_hint"]
        dist[h] = dist.get(h, 0) + 1
        if "expected_by_fixture" in e["payload"]:
            syn[e["objectId"]] = (h, e["payload"]["expected_by_fixture"])
    print(json.dumps({"objects": len(objects), "rights_hint_distribution": dist}, indent=1, ensure_ascii=False))
    print("fixtures - hint vs what the rights engine is expected to conclude:")
    for k, (h, exp) in sorted(syn.items()):
        print(f"  {k}  hint={h:13}  expected={exp}")
    covered = {h for h, _ in syn.values()}
    print("CHECK fixtures cover PUBLIC_DOMAIN, IN_COPYRIGHT, UNDETERMINED, DEPOT:",
          "OK" if {"PUBLIC_DOMAIN", "IN_COPYRIGHT", "UNDETERMINED", "DEPOT"} <= covered else f"MISSING {sorted({'PUBLIC_DOMAIN','IN_COPYRIGHT','UNDETERMINED','DEPOT'} - covered)}")
    if args.dry_run:
        with open("rights_seed.jsonl", "w", encoding="utf-8") as f:
            for e in events:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        print("dry run: rights_seed.jsonl written, nothing sent to Azure")
        return
    container = get_container(create=False)
    for i, e in enumerate(events, 1):
        container.upsert_item(e)
        if i % 100 == 0:
            print(f"  {i}/{len(events)} RightsSeeded events written", flush=True)
    print(f"done: {len(events)} RightsSeeded events upserted. next: python load_events.py --replay")


if __name__ == "__main__":
    main()
