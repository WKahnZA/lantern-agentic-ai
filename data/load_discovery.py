"""load_discovery.py - registers the "a photograph and a name" pool (data/curated/discovery_pool.json, from make_discovery_pool.py)
in the event store as objects that have a title, an inventory number and a photograph - and nothing else. The assistants then do
what they would do for a real backlog object: Folio proposes every field it can source (the museum's lists, comparable objects,
the photograph, the national catalogue), Trace assembles the ownership chain, a curator decides. The sealed answers
(discovery_answers.json) are never loaded anywhere; eval/score_discovery.py reads them.

DRY RUN BY DEFAULT: prints what would be written and saves it to data/curated/discovery_events.jsonl. Nothing reaches the store
until --go is given (Alex's decision, 6 Nov gate at the latest). Run on the dev box from the repo root, after the photographs
were mirrored (data\\mirror_images.py --records data\\curated\\discovery_mirror.json):
    python data\\load_discovery.py                       # dry run: shows the events
    python data\\load_discovery.py --go                  # writes ObjectRegistered + MetadataImported (+ MediaAttached) per object
    python data\\load_discovery.py --go --ask            # ... and AssistantsRequested, so the host answers each object
    python data\\load_discovery.py --go --spares         # include the 10 spares
Every event carries isDiscovery: true, so the dashboards and the scorer can tell the pool from the collection. The objects use
inventory numbers MNAR-D-2026.n (the key-safe public id rule handles the dots).
"""
import argparse, json, os, sys, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import load_events as le                                    # the shared store client and event shapes (data/load_events.py)

ACTOR = {"type": "system", "id": "discovery-loader", "display": "Discovery pool loader"}
REQUESTER = {"type": "system", "id": "discovery-loader", "display": "Discovery pool loader (on behalf of the Head of Collections)"}


def events_for_object(obj: dict, ts: str, ask: bool, has_image: bool) -> list[dict]:
    ref, inv, title = obj["objectId"], obj["inventory"], obj["title"]
    record = {"inventory": inv, "title": title}                   # a photograph and a name - nothing else
    evs = [
        {"id": f"{ref}:0001", "objectId": ref, "seq": 1, "type": "ObjectRegistered", "ts": ts, "actor": ACTOR,
         "payload": {"ref": ref, "inventory": inv, "museum": le.DEMO_INSTITUTION, "domain": None, "source": "discovery",
                     "isSynthetic": False, "isStandIn": True, "isDiscovery": True,
                     "note": {"fr": "Objet du lot « une photographie et un nom » : notice réduite au titre, le reste est à retrouver.",
                              "en": "Object of the 'a photograph and a name' pool: the record is reduced to its title; the rest is to be found."}}},
        {"id": f"{ref}:0002", "objectId": ref, "seq": 2, "type": "MetadataImported", "ts": ts, "actor": ACTOR,
         "payload": {"record": record, "source": "discovery", "scope": "RESEARCH-ONLY", "screen_flags": [], "provenance_watch": [],
                     "rights_status": "NOT_CLEARED", "isSynthetic": False, "isStandIn": True, "isDiscovery": True,
                     "source_museum": None, "source_record": None}},
    ]
    seq = 3
    if has_image:
        evs.append({"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "MediaAttached", "ts": ts, "actor": ACTOR,
                    "payload": {"blob": f"{ref}/original.jpg", "thumb": True, "credit": "photograph mirrored from the national catalogue - staff consultation only",
                                "licence": "", "isDiscovery": True}})
        seq += 1
    if ask:
        evs.append({"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "AssistantsRequested", "ts": ts, "actor": REQUESTER,
                    "payload": {"reason": "discovery pool: a photograph and a name", "after": "registered", "isDiscovery": True}})
    return evs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pool", default=os.path.join(HERE, "curated", "discovery_pool.json"))
    ap.add_argument("--images", default=os.path.join(HERE, "curated", "images_manifest.json"), help="mirror_images.py manifest - says which objects have a photograph")
    ap.add_argument("--out", default=os.path.join(HERE, "curated", "discovery_events.jsonl"))
    ap.add_argument("--go", action="store_true", help="write to the store (default: dry run)")
    ap.add_argument("--ask", action="store_true", help="also write AssistantsRequested so the host answers each object")
    ap.add_argument("--spares", action="store_true", help="include the spare objects")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    with open(a.pool, encoding="utf-8-sig") as f:
        pool = json.load(f)
    objects = [o for o in pool["objects"] if a.spares or not o.get("spare")]
    if a.limit:
        objects = objects[:a.limit]
    mirrored = set()
    if os.path.exists(a.images):
        with open(a.images, encoding="utf-8-sig") as f:
            man = json.load(f)
        items = man.get("objects") or man.get("images") or man if isinstance(man, dict) else man
        for it in (items if isinstance(items, list) else []):
            if isinstance(it, dict) and (it.get("ref") or it.get("objectId")):
                mirrored.add(it.get("ref") or it.get("objectId"))
    ts = le.now_iso()
    events = []
    for o in objects:
        events += events_for_object(o, ts, a.ask, has_image=(o["objectId"] in mirrored) if mirrored else False)
    with open(a.out, "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    n_img = sum(1 for e in events if e["type"] == "MediaAttached"); n_ask = sum(1 for e in events if e["type"] == "AssistantsRequested")
    print(f"pool: {len(objects)} objects ({'with' if a.spares else 'without'} spares) -> {len(events)} events; photographs: {n_img}; assistants requested: {n_ask}")
    print(f"written {a.out}")
    if not mirrored:
        print("  note: no images manifest found - run data\\mirror_images.py --records data\\curated\\discovery_mirror.json first if the photographs should be attached")
    if not a.go:
        print("DRY RUN - nothing written to the store. Add --go to load (and --ask to have the assistants answer).")
        return
    n = le.load(events)
    print(f"{n} events written to the store. Next: python data\\load_events.py --replay   (the Workbench shows the objects within 30 s)")
    if a.ask:
        print(f"the host answers {len(objects)} objects at ~10-15 s each: about {len(objects) * 12 // 60 + 1} minutes")


if __name__ == "__main__":
    main()
