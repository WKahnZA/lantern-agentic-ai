"""stage_collection.py - Lantern (sample museum: MNAR) - the collection's starting position

The museum does not start from zero: its catalogue already exists, validated and published in the previous system (for the
demonstration collection, the national base Joconde, where every one of the 500 records is a published record of its holding
museum). A migration carries that status over - it does not ask a curator to sign five hundred records again. This script does
that carrying-over in one run, on the dev box, so that the Workbench, the public index and the visitor guide show a museum in
motion - the bulk already public, the undetermined waiting for the rights officer, the sensitive provenances waiting for a reader, a reserve of
fresh objects for the live scenes - instead of two published objects and five hundred untouched ones.

What it writes, per chosen object (never a fixture, never a pool object, never an open-licence photograph kept for the stage,
never an object a person has already touched, never anything already validated):

    RecordValidated   decision "carried_over" - actor type "system", id "migration", display "Reprise de l'existant": the record
                      was validated and published in the previous catalogue; it is NOT re-read at migration, and the event says so
                      (basis: previous_catalogue, source_record, source_updated). record_after = the record as it stands.
    RightsDetermined  the Rights agent's own rule (cachet_v0.decide + licences, Cachet's actor and rule version) - only where no
                      rights decision exists yet. Unknown authors come out UNDETERMINED and wait for the rights officer, exactly
                      as the rule says (13 Oct 2026: a deposit is decided by copyright like any work). (--rights publishable writes only the clearing decisions;
                      --rights none writes none.)

Nothing else. The publishing sequence (src/functions) then does what it always does, gate unchanged: validated + text clear + no
open flag -> PUBLIC within a minute (twenty objects per tick, one tick every 30 s); everything else gets its PublicationBlocked line
and waits in its lane. The measures are not distorted: the Workbench counts proposals accepted / edited / returned by decision
value ("carried_over" is none of them) and times only validations that follow a proposal; the actor type is "system", so nothing
here counts as a person's decision (M1, M3a, M12).

    python data\\stage_collection.py --status                 # the split today: how many objects at each stage (no write)
    python data\\stage_collection.py --plan                   # what one run would change, and what the sequence would then publish (no write)
    python data\\stage_collection.py --plan --limit 150       # carry over at most 150 objects (deterministic: by reference)
    python data\\stage_collection.py --apply                  # write the events (idempotent: a second run finds nothing left to carry)
    python data\\stage_collection.py --apply --info           # also the practical-information entries not yet validated (carried over
                                                             # from the museum's website) - default off: Claire's form and validation
                                                             # are a live scene
Options: --reserve N (default 30) keeps the next N pool-eligible fresh objects untouched for demo_set.py; --skip-watch leaves the
provenance-watch records at "imported" instead of letting them wait in the provenance lane; --rights all|publishable|none.

Runs on the dev box (Cosmos DB is reachable only through the private endpoint), from the repo root, after load_events.py and
seed_rights.py. Evidence of each run: data/demo/staging-<date>.json.
"""
from __future__ import annotations
import argparse, collections, datetime, json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))                 # <repo>/data
REPO = os.path.dirname(HERE)
for p in (HERE, os.path.join(REPO, "src", "agents"), os.path.join(REPO, "src", "functions")):
    if p not in sys.path:
        sys.path.insert(0, p)
from load_events import get_container, now_iso, current_record      # noqa: E402
import publishing as P                                               # noqa: E402  - the sequence's gate, the same file the function ships
import cachet_v0 as cachet                                           # noqa: E402  - the Rights agent's rule table

VERSION = "stage-collection-v0.1.2-2026-10-07"   # v0.1.2: an object with a pending proposal is never carried over (the first --plan would have signed one pool object) · v0.1.1: console output without the middle dot (Windows code page)
ACTOR_RECORDS = {"type": "system", "id": "migration", "display": "Reprise de l'existant — catalogue publié (Joconde)"}
ACTOR_INFO = {"type": "system", "id": "migration", "display": "Reprise de l'existant — site web du musée"}
# 12 Oct 2026: the offline test once wrote its fixtures over the real pool and open-licence files on the dev box - the test now
# points these three at a temporary folder through the environment; normal runs are unchanged
POOL_FILE = os.environ.get("STAGE_POOL_FILE") or os.path.join(REPO, "data", "demo", "demo-set.json")
OPEN_LICENCE_FILE = os.environ.get("STAGE_OPEN_LICENCE_FILE") or os.path.join(REPO, "data", "curated", "images_open_licence.json")
EVIDENCE_DIR = os.environ.get("STAGE_EVIDENCE_DIR") or os.path.join(REPO, "data", "demo")
PER_TICK, TICK_SECONDS = 20, 30                                       # the sequence's window (publishing v0.1.6)

STAGES = ("fresh (imported)", "proposed — waiting for the curator", "validated — rights to decide", "validated — rights blocked (officer)",
          "validated — provenance to read", "validated — content flagged", "ready — the sequence publishes next", "public", "withdrawn / left")


# ----------------------------------------------------------------------------- reading the store
def by_object(events) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for e in events:
        out.setdefault(str(e["objectId"]), []).append(e)
    for evs in out.values():
        evs.sort(key=lambda e: int(e.get("seq") or 0))
    return out


def kind_of(evs: list[dict]) -> str:
    """fixture (synthetic object) · info (practical information) · object (a real record)."""
    reg = next((e for e in evs if e.get("type") == "ObjectRegistered"), {})
    imp = next((e for e in evs if e.get("type") == "MetadataImported"), {})
    rec = (imp.get("payload") or {}).get("record") or {}
    if str((imp.get("payload") or {}).get("record_type") or rec.get("record_type") or "").lower() == "info" or str(evs[0]["objectId"]).startswith("INFO-"):
        return "info"
    if (reg.get("payload") or {}).get("isSynthetic") or (imp.get("payload") or {}).get("isSynthetic"):
        return "fixture"
    return "object"


def touched_by_person(evs: list[dict]) -> bool:
    return any(isinstance(e.get("actor"), dict) and e["actor"].get("type") == "person" for e in evs)


def has(evs: list[dict], etype: str) -> bool:
    return any(e.get("type") == etype for e in evs)


def stage_of(evs: list[dict]) -> str:
    """One stage per object, read with the sequence's own gate so the table agrees with what the sequence will do."""
    g = P.gate(evs)
    if g["is_public"] and g["ready"]:
        return "public"
    if has(evs, "Withdrawn") or has(evs, "Unpublished") or any(b.startswith("left_collection") or b == "withdrawn_by_person" for b in g["blocked_by"]):
        return "withdrawn / left"
    if g["is_public"]:
        return "public"                        # public but no longer ready: the sequence withdraws it on its next tick
    if not has(evs, "RecordValidated"):
        return "proposed — waiting for the curator" if has(evs, "MetadataProposed") else "fresh (imported)"
    b = g["blocked_by"]
    if "no_rights_decision" in b:
        return "validated — rights to decide"
    if any(x.startswith("rights_") for x in b):
        return "validated — rights blocked (officer)"
    if any(x.startswith("provenance_") for x in b):
        return "validated — provenance to read"
    if "content_flagged" in b:
        return "validated — content flagged"
    return "ready — the sequence publishes next" if g["ready"] else "validated — rights blocked (officer)"


def split(by_obj: dict[str, list[dict]]) -> dict[str, collections.Counter]:
    out = {"object": collections.Counter(), "fixture": collections.Counter(), "info": collections.Counter()}
    for ref, evs in by_obj.items():
        out[kind_of(evs)][stage_of(evs)] += 1
    return out


def print_split(title: str, sp: dict[str, collections.Counter]) -> None:
    print(f"\n== {title} ==")
    print(f"  {'stage':<40} {'objects':>8} {'fixtures':>9} {'info':>6}")
    for s in STAGES:
        o, f, i = sp["object"][s], sp["fixture"][s], sp["info"][s]
        if o or f or i:
            print(f"  {s:<40} {o:>8} {f:>9} {i:>6}")
    print(f"  {'total':<40} {sum(sp['object'].values()):>8} {sum(sp['fixture'].values()):>9} {sum(sp['info'].values()):>6}")


# ----------------------------------------------------------------------------- what stays untouched
def _refs_from(path: str, keys=("ref", "objectId", "id")) -> set[str]:
    if not os.path.exists(path):
        return set()
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("objects") or data.get("refs") or list(data.keys())
    refs = set()
    for item in data:
        if isinstance(item, str):
            refs.add(item)
        elif isinstance(item, dict):
            r = next((item[k] for k in keys if item.get(k)), None)
            if r:
                refs.add(str(r))
    return refs


def pool_eligible(evs: list[dict], rec: dict, watch: bool) -> bool:
    """The objects demo_set.py would pick next: a photograph, a usable record, no watch term, rule PUBLIC_DOMAIN."""
    if not rec.get("has_image") or not rec.get("title") or watch:
        return False
    present = sum(1 for ok in (bool(rec.get("author")), bool(rec.get("date")), bool(rec.get("description") or rec.get("history"))) if ok)
    if present < 2:
        return False
    try:
        return cachet.decide(rec).rights_status == "PUBLIC_DOMAIN"
    except Exception:
        return False


def choose(by_obj: dict[str, list[dict]], args) -> tuple[list[str], collections.Counter]:
    pool, open_refs = _refs_from(POOL_FILE), _refs_from(OPEN_LICENCE_FILE)
    chosen, skipped, reserve_left = [], collections.Counter(), args.reserve
    for ref in sorted(by_obj):
        evs = by_obj[ref]
        kind = kind_of(evs)
        if kind == "fixture":
            skipped["fixture (the scripted stories)"] += 1; continue
        if kind == "info" and not args.info:
            skipped["practical information (use --info)"] += 1; continue
        if touched_by_person(evs):
            skipped["a person already touched it"] += 1; continue
        if has(evs, "MetadataProposed"):                       # v0.1.2: an assistant's proposal is waiting for the curator - the live workflow (the demo pool); a migration never signs it
            skipped["an assistant's proposal is waiting for the curator (the demo pool)"] += 1; continue
        if has(evs, "RecordValidated"):
            skipped["already validated"] += 1; continue
        if has(evs, "Withdrawn") or has(evs, "Unpublished"):
            skipped["withdrawn"] += 1; continue
        if not has(evs, "MetadataImported"):
            skipped["no record imported"] += 1; continue
        if ref in pool:
            skipped["in the demo pool"] += 1; continue
        if ref in open_refs:
            skipped["open-licence photograph (kept for the stage)"] += 1; continue
        rec, imported = current_record(evs)
        watch = bool((imported.get("payload") or {}).get("provenance_watch"))
        if kind == "object" and watch and args.skip_watch:
            skipped["provenance watch term (--skip-watch)"] += 1; continue
        if kind == "object" and reserve_left and pool_eligible(evs, rec, watch):
            reserve_left -= 1; skipped["reserved for the demo pool (--reserve)"] += 1; continue
        if args.limit and len(chosen) >= args.limit:
            skipped["beyond --limit"] += 1; continue
        chosen.append(ref)
    return chosen, skipped


# ----------------------------------------------------------------------------- the events
def staged_events(ref: str, evs: list[dict], rights_mode: str, ts: str | None = None) -> list[dict]:
    """The one or two events this run appends for an object. Pure: no store access."""
    ts = ts or now_iso()
    kind = kind_of(evs)
    rec, imported = current_record(evs)
    ip = imported.get("payload") or {}
    registered = next((e for e in evs if e.get("type") == "ObjectRegistered"), {})
    seq = max(int(e.get("seq") or 0) for e in evs) + 1
    if kind == "info":
        actor, basis = ACTOR_INFO, {"previous_catalogue": "Site web du musée — Informations pratiques", "source_updated": rec.get("last_updated") or rec.get("date")}
        note = "Information reprise du site web du musée, telle que publiée ; non relue à la migration."
        note_en = "Carried over from the museum's website as published; not re-read at migration."
    else:
        actor = ACTOR_RECORDS
        basis = {"previous_catalogue": "Base Joconde (Ministère de la Culture) — notice publiée par le musée détenteur",
                 "source_record": rec.get("source_record") or ip.get("source_record"), "source_museum": rec.get("source_museum") or ip.get("source_museum"),
                 "source_updated": rec.get("updated")}
        note = "Notice reprise de l'existant : validée et publiée dans le catalogue précédent ; non relue à la migration."
        note_en = "Record carried over: validated and published in the previous catalogue; not re-read at migration."
    out = [{"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "RecordValidated", "ts": ts, "actor": actor,
            "payload": {"proposal_seq": None, "decision": "carried_over", "record_after": rec, "basis": basis, "note": note, "note_en": note_en,
                        "role": ["Migration"], "carried_over": True, "writtenBy": VERSION}}]
    if rights_mode != "none" and not has(evs, "RightsDetermined"):
        meta = {"isSynthetic": bool((registered.get("payload") or {}).get("isSynthetic")) and kind == "fixture",
                "source_museum": rec.get("source_museum") or ip.get("source_museum"), "expected": None}
        d = cachet.licences(cachet.decide(rec), rec, meta["isSynthetic"], meta["source_museum"])
        if rights_mode == "all" or d.metadata_licence_code == "TEXT_PUBLISHABLE":
            ev = cachet.make_event(ref, evs + out, d, meta)
            ev["ts"] = ts
            out.append(ev)
    return out


def simulate(by_obj: dict[str, list[dict]], chosen: list[str], rights_mode: str) -> tuple[dict, dict[str, collections.Counter], collections.Counter]:
    """The events, the split after them, and what the sequence will do with the chosen objects."""
    new_events: dict[str, list[dict]] = {}
    after = {ref: list(evs) for ref, evs in by_obj.items()}
    ts = now_iso()
    for ref in chosen:
        new_events[ref] = staged_events(ref, by_obj[ref], rights_mode, ts)
        after[ref] = by_obj[ref] + new_events[ref]
    actions = collections.Counter()
    for ref in chosen:
        d = P.decide(after[ref])
        actions[d["action"] if d["action"] != "nothing" else "blocked: " + ", ".join(d["blocked_by"])] += 1
    return new_events, split(after), actions


# ----------------------------------------------------------------------------- main
def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows console / redirects: never crash on an accent
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--status", action="store_true", help="the split today (default)")
    g.add_argument("--plan", action="store_true", help="choose and simulate; write nothing")
    g.add_argument("--apply", action="store_true", help="write the events")
    ap.add_argument("--limit", type=int, default=0, help="carry over at most N objects (by reference)")
    ap.add_argument("--reserve", type=int, default=30, help="leave the next N pool-eligible fresh objects untouched (default 30)")
    ap.add_argument("--info", action="store_true", help="also the practical-information entries not yet validated")
    ap.add_argument("--skip-watch", action="store_true", help="leave provenance-watch records at 'imported'")
    ap.add_argument("--rights", choices=("all", "publishable", "none"), default="all", help="which rule decisions to write (default all)")
    ap.add_argument("--events-file", help="read events from a JSONL file instead of Cosmos DB (tests, offline reviews)")
    args = ap.parse_args()

    if args.events_file:
        with open(args.events_file, encoding="utf-8") as f:
            events = [json.loads(line) for line in f if line.strip()]
        container = None
    else:
        container = get_container(create=False)
        events = list(container.query_items("SELECT * FROM c", enable_cross_partition_query=True))
    by_obj = by_object(events)
    print(f"{len(events)} events - {len(by_obj)} objects - {VERSION}")
    print_split("The collection today", split(by_obj))
    if not (args.plan or args.apply):
        return 0

    chosen, skipped = choose(by_obj, args)
    print("\n== Untouched, and why ==")
    for why, n in skipped.most_common():
        print(f"  {n:>5}  {why}")
    if not chosen:
        print("\nNothing left to carry over: every eligible object is already validated.")
        return 0
    new_events, after, actions = simulate(by_obj, chosen, args.rights)
    n_events = sum(len(v) for v in new_events.values())
    print(f"\n{len(chosen)} objects chosen - {n_events} events to write (RecordValidated carried over" + ("" if args.rights == "none" else " + the rule's RightsDetermined where missing") + ")")
    print_split("After this run", after)
    ticks = math.ceil(len(chosen) / PER_TICK)
    print(f"\n== What the publishing sequence will then do (about {ticks} ticks, ~{math.ceil(ticks * TICK_SECONDS / 60)} min) ==")
    for what, n in actions.most_common():
        print(f"  {n:>5}  {what}")
    if not args.apply:
        print("\nplan only: nothing written. Run again with --apply to write these events.")
        return 0
    if container is None:
        print("\n--apply needs the store (no --events-file)."); return 2
    n = 0
    for ref in chosen:
        for ev in new_events[ref]:
            container.upsert_item(ev); n += 1
            if n % 100 == 0:
                print(f"  {n}/{n_events} events written", flush=True)
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    evidence = os.path.join(EVIDENCE_DIR, f"staging-{datetime.date.today().isoformat()}.json")
    with open(evidence, "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "ts": now_iso(), "chosen": chosen, "events": n, "rights": args.rights, "info": args.info,
                   "reserve": args.reserve, "limit": args.limit, "sequence_will": dict(actions), "untouched": dict(skipped)}, f, ensure_ascii=False, indent=1)
    print(f"\ndone: {n} events written - evidence {os.path.relpath(evidence, REPO)}")
    print("next: watch the public index grow (the Workbench's public lane, or .\\infra\\publish-status.ps1); then python data\\load_events.py --replay")
    return 0


if __name__ == "__main__":
    sys.exit(main())
