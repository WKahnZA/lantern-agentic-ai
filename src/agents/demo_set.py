"""demo_set.py - Lantern (sample museum: MNAR) - the demonstration pool

Keeps AT LEAST TEN objects ready to walk the whole process on stage - proposal waiting for the curator, rights decision
waiting for the rights officer, nothing decided by a person yet - and tops the pool up in one command when a rehearsal has
used some. Events are immutable (that is the design), so an object is never "reset": once Margaux has validated it, it is
used; the pool simply moves on to the next fresh object.

    python src\\agents\\demo_set.py --status                # the pool: ready / in progress / used, with what each still needs
    python src\\agents\\demo_set.py --prepare 10            # top up to (at least) 10 ready objects: choose, run Folio + Cachet, write events
    python src\\agents\\demo_set.py --prepare 10 --dry-run  # choose and show the candidates, write nothing
    python src\\agents\\demo_set.py --add M1111160020167 SYN-0003   # prepare specific objects (fixtures allowed)
    python src\\agents\\demo_set.py --candidates 30         # list the next eligible objects without touching anything
    python src\\agents\\demo_set.py --restore                # rebuild the pool FILE from the register (file lost or overwritten)

How an object is chosen (automatic mode): a real Joconde record (not a fixture) · a photograph mirrored — open-licence ones
first (data/curated/images_open_licence.json: the object opened in front of the judges comes from these), rights-reserved staff
copies after · a title and at least two of author / date / description-or-history · no provenance watch term · Cachet's rule
comes out PUBLIC_DOMAIN (so it can run through to publication — a deposit would stop at the rights officer) · not yet proposed
by Folio. Deterministic order (by tier, then reference) so two people get the same list.

What "ready" means: MetadataProposed exists (Folio) · RightsDetermined exists (Cachet) · no RecordValidated, no
RightsDetermined by a person. The pool file data/demo/demo-set.json records what was prepared and when (evidence).

Runs on a workstation (inside the VNet): Cosmos DB via DefaultAzureCredential, Folio via the Agent Framework as folio_core.py
(pip install agent-framework --pre). Sequential, with a two-second pause between model calls - the gateway's cap is 20,000
tokens a minute and the demo pool is small.
"""
import argparse, asyncio, datetime, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))              # <repo>/src/agents
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))               # <repo>
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO_ROOT, "data"))
from load_events import get_container, now_iso                   # noqa: E402

POOL_FILE = os.path.join(REPO_ROOT, "data", "demo", "demo-set.json")
OPEN_LICENCE_FILE = os.path.join(REPO_ROOT, "data", "curated", "images_open_licence.json")
TARGET = 10


# ----------------------------------------------------------------------------- store
def all_events(container) -> dict[str, list[dict]]:
    by_obj: dict[str, list[dict]] = {}
    for e in container.query_items("SELECT * FROM c", enable_cross_partition_query=True):
        by_obj.setdefault(e["objectId"], []).append(e)
    for evs in by_obj.values():
        evs.sort(key=lambda e: int(e.get("seq") or 0))
    return by_obj


def state_of(events: list[dict]) -> dict:
    """What the object has and what it still needs, read from its events."""
    st = {"registered": False, "imported": False, "proposed": False, "rights_agent": False, "rights_person": False,
          "validated": False, "published": False, "withdrawn": False, "synthetic": False, "watch": False, "record": {}, "status": "REGISTERED"}
    for e in events:
        t, p = e.get("type"), e.get("payload") or {}
        actor = e.get("actor") or {}
        person = isinstance(actor, dict) and actor.get("type") == "person"
        if t == "ObjectRegistered":
            st["registered"] = True; st["synthetic"] = bool(p.get("isSynthetic"))
        elif t == "MetadataImported":
            st["imported"] = True; st["record"] = p.get("record") or {}; st["watch"] = bool(p.get("provenance_watch")); st["status"] = "IMPORTED"
        elif t == "MetadataProposed":
            st["proposed"] = True; st["status"] = "PROPOSED"
        elif t == "RightsDetermined":
            st["rights_person" if person else "rights_agent"] = True
        elif t == "RecordValidated":
            st["validated"] = True; st["status"] = "VALIDATED"
        elif t == "Published":
            st["published"] = True; st["status"] = "PUBLISHED"
        elif t in ("Withdrawn", "Unpublished", "RightsRevoked"):
            st["withdrawn"] = True; st["status"] = "WITHDRAWN"
    if st["withdrawn"] or st["published"]:
        st["stage"] = "used"
    elif st["validated"] or st["rights_person"]:
        st["stage"] = "in progress"
    elif st["proposed"] and st["rights_agent"]:
        st["stage"] = "ready"
    elif st["proposed"] or st["rights_agent"]:
        st["stage"] = "half"
    else:
        st["stage"] = "fresh"
    return st


# ----------------------------------------------------------------------------- pool file
def load_pool() -> dict:
    if os.path.exists(POOL_FILE):
        with open(POOL_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {"purpose": "objects prepared to walk the whole process in the demonstration (see src/agents/demo_set.py)", "objects": []}


def save_pool(pool: dict) -> None:
    os.makedirs(os.path.dirname(POOL_FILE), exist_ok=True)
    with open(POOL_FILE, "w", encoding="utf-8") as f:
        json.dump(pool, f, ensure_ascii=False, indent=1)


def open_licence_refs() -> set[str]:
    if not os.path.exists(OPEN_LICENCE_FILE):
        return set()
    with open(OPEN_LICENCE_FILE, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("objects") or data.get("refs") or list(data.keys())
    refs = set()
    for item in data:
        if isinstance(item, str):
            refs.add(item)
        elif isinstance(item, dict):
            r = item.get("ref") or item.get("objectId") or item.get("id")
            if r:
                refs.add(str(r))
    return refs


# ----------------------------------------------------------------------------- choosing
def eligible(ref: str, st: dict, open_refs: set[str]) -> tuple[int, str]:
    """0 = not eligible (reason) · 1 = open-licence photograph (show it on stage) · 2 = photograph with reserved rights (staff
    consultation copy: fine for a rehearsal, not for the object opened in front of the judges or in the deck).
    Completeness is what Folio needs, not a full record: a title, and at least two of author / date / description-or-history
    — a missing description is a good demonstration (the assistant drafts one from the fields and says so)."""
    rec = st["record"]
    if st["synthetic"]:
        return 0, "fixture"
    if not st["imported"]:
        return 0, "no record"
    if st["proposed"]:
        return 0, "already proposed"
    if not rec.get("has_image"):
        return 0, "no photograph"
    if not rec.get("title"):
        return 0, "no title"
    present = sum(1 for ok in (bool(rec.get("author")), bool(rec.get("date")), bool(rec.get("description") or rec.get("history"))) if ok)
    if present < 2:
        return 0, "record too thin (needs two of author / date / description)"
    if st["watch"]:
        return 0, "provenance watch term"
    # the pool must be able to walk to publication: Cachet's rule for this record must come out PUBLIC_DOMAIN
    # (72 % of the re-homed records are deposits under R1 — real data; those are Julien's override story, not the pool's)
    try:
        import cachet_core as cachet
        d = cachet.decide(rec)
        if d.rights_status != "PUBLIC_DOMAIN":
            return 0, f"rights would be {d.rights_status} ({d.rule})"
    except Exception:
        pass                                                   # cachet unavailable: do not block the pool on it
    return (1 if (not open_refs or ref in open_refs) else 2), "ok"


def candidates(by_obj: dict, n: int) -> list[tuple[str, dict, int]]:
    """Open-licence photographs first, then reserved ones; deterministic within a tier (by reference)."""
    open_refs = open_licence_refs()
    tiers: dict[int, list] = {1: [], 2: []}
    for ref in sorted(by_obj):
        st = state_of(by_obj[ref])
        tier, _ = eligible(ref, st, open_refs)
        if tier:
            tiers[tier].append((ref, st, tier))
    return (tiers[1] + tiers[2])[:n]


# ----------------------------------------------------------------------------- preparing (Folio, then Cachet)
def run_folio(container, ref: str, dry_run: bool) -> dict | None:
    import folio_core as folio
    notice, events = folio.notice_for(container, ref)
    data, raw, prompt = asyncio.run(folio.propose(notice))
    os.makedirs(os.path.join(HERE, "transcripts"), exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    tpath = os.path.join(HERE, "transcripts", f"folio-v0-{ref}-{stamp}.md")
    with open(tpath, "w", encoding="utf-8") as f:
        f.write(f"# Folio v0 transcript - {ref} - {stamp} (demo pool)\n\nmodel: {folio.DEPLOYMENT} · prompt: {folio.PROMPT_VERSION}\n\n")
        f.write("## Prompt\n\n```\n" + prompt + "\n```\n\n## Raw answer\n\n```\n" + raw + "\n```\n")
    flags = data.get("data_quality_flags") or []
    print(f"    Folio: {len([f for f in folio.FIELDS_OUT if (data['proposal'].get(f) or {}).get('value') is not None])}/{len(folio.FIELDS_OUT)} fields proposed · flags: {flags if flags else 'none'}")
    if dry_run:
        return None
    seq = max(int(e.get("seq") or 0) for e in events) + 1
    event = {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "MetadataProposed", "ts": now_iso(), "actor": folio.ACTOR,
             "agent": {"name": "Folio", "model": folio.DEPLOYMENT},
             "payload": {"proposal": data["proposal"], "data_quality_flags": flags, "needs_human": True,
                         "proposedBy": folio.AGENT_ID, "promptVersion": folio.PROMPT_VERSION, "model": folio.DEPLOYMENT,
                         "source_record_id": ref, "transcript_file": os.path.relpath(tpath, REPO_ROOT), "demo_pool": True}}
    container.upsert_item(event)
    print(f"    event written: {event['id']}  MetadataProposed")
    return event


def run_cachet(container, ref: str, dry_run: bool) -> dict | None:
    import cachet_core as cachet
    events = list(container.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": ref}],
                                        enable_cross_partition_query=True))
    events.sort(key=lambda e: int(e.get("seq") or 0))
    if any(e.get("type") == "RightsDetermined" for e in events):
        print("    Cachet: already decided - skipped")
        return None
    rec, meta = cachet.latest_record(events)
    d = cachet.licences(cachet.decide(rec), rec, meta["isSynthetic"], meta.get("source_museum"))
    print(f"    Cachet: {d.rights_status:15} {d.rule:4} human={d.needs_human}")
    if dry_run:
        return None
    ev = cachet.make_event(ref, events, d, meta)
    container.upsert_item(ev)
    print(f"    event written: {ev['id']}  RightsDetermined")
    return ev


def prepare(container, refs: list[str], dry_run: bool) -> None:
    pool = load_pool()
    known = {o["ref"] for o in pool["objects"]}
    open_refs = open_licence_refs()
    for i, ref in enumerate(refs):
        st = state_of(list(container.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": ref}],
                                                  enable_cross_partition_query=True)))
        title = (st["record"].get("title") or ref)[:60]
        print(f"[{i + 1}/{len(refs)}] {ref}  {title}")
        if not st["proposed"]:
            run_folio(container, ref, dry_run)
            if not dry_run and i < len(refs) - 1:
                time.sleep(2)
        else:
            print("    Folio: already proposed - skipped")
        run_cachet(container, ref, dry_run)
        if not dry_run and ref not in known:
            pool["objects"].append({"ref": ref, "title": st["record"].get("title"), "added": now_iso(), "by": "demo_set.py",
                                    "photo": "open-licence" if (open_refs and ref in open_refs) else "rights reserved (staff copy)"})
            known.add(ref)
    if not dry_run:
        save_pool(pool)
        print(f"\npool file updated: {os.path.relpath(POOL_FILE, REPO_ROOT)} ({len(pool['objects'])} objects)")
        print("next: python data\\load_events.py --replay   (the Workbench shows the new proposals within 30 s)")
    else:
        print("\ndry run: nothing written")


# ----------------------------------------------------------------------------- restore
def restore(container, dry_run: bool) -> None:
    """Rebuild the pool FILE from the register - the register is the truth, the file is its evidence.
    Every object whose Folio proposal was written for the pool (MetadataProposed with payload.demo_pool) comes back, dated
    by that proposal. Entries of the current file that the register knows are kept (an --add of an object that was already
    proposed leaves no mark); entries the register does not know (test fixtures) are dropped. Writes nothing to the register.
    Added 12 Oct 2026: a test had written its fixture over data/demo/demo-set.json, so --prepare saw no ready object and
    looked for fresh ones - and every eligible object had already been proposed."""
    by_obj = all_events(container)
    open_refs = open_licence_refs()
    pool = load_pool()
    restored = []
    for ref in sorted(by_obj):
        marks = [e for e in by_obj[ref] if e.get("type") == "MetadataProposed" and (e.get("payload") or {}).get("demo_pool")]
        if not marks:
            continue
        st = state_of(by_obj[ref])
        restored.append({"ref": ref, "title": st["record"].get("title"), "added": marks[0].get("ts"), "by": "demo_set.py",
                         "photo": "open-licence" if (open_refs and ref in open_refs) else "rights reserved (staff copy)",
                         "restored": now_iso()})
    seen = {o["ref"] for o in restored}
    kept = [o for o in pool.get("objects", []) if o.get("ref") in by_obj and o.get("ref") not in seen]
    dropped = [str(o.get("ref")) for o in pool.get("objects", []) if o.get("ref") not in by_obj]
    objects = restored + kept
    counts: dict[str, int] = {}
    print(f"{'ref':16} {'stage':12} {'photo':9} title")
    for o in objects:
        st = state_of(by_obj[o["ref"]])
        counts[st["stage"]] = counts.get(st["stage"], 0) + 1
        photo = "open" if str(o.get("photo", "")).startswith("open") else "reserved"
        print(f"{o['ref']:16} {st['stage']:12} {photo:9} {(st['record'].get('title') or '')[:55]}")
    print(f"\nfrom the register: {len(restored)} · kept from the file: {len(kept)} · dropped (not in the register): {len(dropped)}"
          + (f" ({', '.join(dropped[:5])})" if dropped else ""))
    print("stages: " + (" · ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none"))
    if dry_run:
        print("\ndry run: the pool file is unchanged")
        return
    pool["objects"] = objects
    pool["restored"] = {"at": now_iso(), "from_register": len(restored), "kept": len(kept), "dropped": dropped}
    save_pool(pool)
    print(f"\npool file rewritten: {os.path.relpath(POOL_FILE, REPO_ROOT)} ({len(objects)} objects) - the register was not touched")
    print("next: python src\\agents\\demo_set.py --status")


# ----------------------------------------------------------------------------- status
def status(container) -> int:
    pool = load_pool()
    by_obj = all_events(container)
    counts = {"ready": 0, "in progress": 0, "used": 0, "half": 0, "fresh": 0}
    print(f"{'ref':16} {'stage':12} {'status':10} {'photo':14} {'needs':40} title")
    for o in pool["objects"]:
        st = state_of(by_obj.get(o["ref"], []))
        needs = []
        if not st["proposed"]: needs.append("Folio proposal")
        if not st["rights_agent"]: needs.append("Cachet decision")
        if st["stage"] == "ready": needs = ["curator to validate" + ("" if st["rights_person"] else " · rights officer to confirm")]
        counts[st["stage"]] = counts.get(st["stage"], 0) + 1
        print(f"{o['ref']:16} {st['stage']:12} {st['status']:10} {('open' if str(o.get('photo', '')).startswith('open') else 'reserved'):14} {', '.join(needs)[:40]:40} {(st['record'].get('title') or '')[:50]}")
    ready = counts["ready"]
    print(f"\nready: {ready} · in progress: {counts['in progress']} · used: {counts['used']} · incomplete: {counts['half'] + counts['fresh']} · target: {TARGET}")
    if ready < TARGET:
        print(f"top up: python src\\agents\\demo_set.py --prepare {TARGET - ready}")
    return ready


# ----------------------------------------------------------------------------- main
def main():
    if sys.platform == "win32":            # quiet "Event loop is closed" from the model client's connection close on Windows
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    ap = argparse.ArgumentParser(description="the demonstration pool: at least ten objects ready to walk the whole process")
    ap.add_argument("--status", action="store_true", help="show the pool and what each object still needs")
    ap.add_argument("--prepare", type=int, metavar="N", help="prepare N more objects (auto-chosen) so at least N are ready")
    ap.add_argument("--add", nargs="+", metavar="REF", help="prepare these specific objects")
    ap.add_argument("--candidates", type=int, metavar="N", help="list the next N eligible objects, touch nothing")
    ap.add_argument("--restore", action="store_true", help="rebuild the pool file from the register (after it was lost or overwritten)")
    ap.add_argument("--dry-run", action="store_true", help="choose and show; write nothing")
    args = ap.parse_args()
    if not (args.status or args.prepare or args.add or args.candidates or args.restore):
        ap.error("give --status, --prepare N, --add REF..., --candidates N or --restore")

    container = get_container(create=False)
    if args.restore:
        restore(container, args.dry_run)
        return
    if args.status:
        status(container)
    if args.candidates:
        by_obj = all_events(container)
        open_refs = open_licence_refs(); reasons: dict[str, int] = {}; tiers = {1: 0, 2: 0}
        for ref in sorted(by_obj):
            st = state_of(by_obj[ref]); tier, why = eligible(ref, st, open_refs)
            if tier:
                tiers[tier] += 1
            else:
                reasons[why.split(' (')[0]] = reasons.get(why.split(' (')[0], 0) + 1
        for ref, st, tier in candidates(by_obj, args.candidates):
            print(f"{ref:16} {'open' if tier == 1 else 'reserved':9} {(st['record'].get('title') or '')[:55]:55} {str(st['record'].get('author') or '')[:28]}")
        print(f"\neligible: {tiers[1]} with an open-licence photograph · {tiers[2]} with a rights-reserved photograph · skipped: "
              + " · ".join(f"{k} {v}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])))
    if args.add:
        prepare(container, args.add, args.dry_run)
    if args.prepare:
        by_obj = all_events(container)
        pool = load_pool()
        ready_now = sum(1 for o in pool["objects"] if state_of(by_obj.get(o["ref"], []))["stage"] == "ready")
        need = max(0, args.prepare - ready_now)
        if need == 0:
            print(f"already {ready_now} ready - nothing to prepare (use --add to force specific objects)")
            return
        picked = candidates(by_obj, need)
        chosen = [ref for ref, _, _ in picked]
        if len(chosen) < need:
            print(f"only {len(chosen)} eligible objects found (photograph, usable record, no watch term, public domain by rule)")
        if not chosen:
            print(f"the pool file lists {ready_now} ready object(s). Every object that qualifies has already been proposed -")
            print("if the pool file was lost or overwritten, rebuild it from the register (nothing is written to the register):")
            print("    python src\\agents\\demo_set.py --restore")
            print("nothing prepared - the pool file and the register are unchanged")
            return
        n_open = sum(1 for _, _, t in picked if t == 1)
        print(f"preparing {len(chosen)} objects ({n_open} with an open-licence photograph, {len(chosen) - n_open} rights-reserved staff copies) → ready would be {ready_now + len(chosen)}")
        prepare(container, chosen, args.dry_run)


if __name__ == "__main__":
    main()
