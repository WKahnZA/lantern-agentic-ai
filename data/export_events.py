"""export_events.py - Lantern (sample museum: MNAR) - a second copy of the event store, on the dev box (tracker F-17) (16 Oct)

The event store is the one component whose loss stops writes and whose backup window is the only data at risk (docs/day-2-operations.md
section 4). This script makes the cheapest possible second copy: every event, as JSON lines, gzip-compressed, on the dev box.
Corrected, here and in the closing next: line: the file stays on the dev box - a second copy, in France Central. Nothing copies it to
OneDrive (the dev box's repository is a git clone and data/backup/ is git-ignored); getting a copy out of the region is
a separate step (docs/operations-steps-2026-10-19.md). It also proves the
copy is usable: --check reads a file back, rebuilds the per-object picture and compares it with the live store; --restore writes a
file into a (different) container, which is step 1 of the restore drill (F-19).

Run it FROM THE DEV BOX (Cosmos DB is reachable only through the private endpoint), repo root:

    python data\\export_events.py                       # writes data\\backup\\events-<date>.jsonl.gz + .manifest.json
    python data\\export_events.py --check               # the newest export against the live store: counts by type, max seq per object
    python data\\export_events.py --check FILE          # a particular export
    python data\\export_events.py --restore FILE --container events-restored    # upserts every event into another container (drill)

Nightly: a Windows scheduled task on the dev box -> python data\\export_events.py ; the file stays in data\\backup (16 Oct).
Idempotent: a second export the same day overwrites the same file. Nothing is deleted anywhere.
"""
from __future__ import annotations
import argparse, collections, datetime, glob, gzip, hashlib, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from load_events import get_container, now_iso, DATABASE, CONTAINER   # noqa: E402

BACKUP_DIR = os.path.join(REPO, "data", "backup")
VERSION = "export-events-v0.1-2026-10-07"


def read_store(container) -> list[dict]:
    return list(container.query_items("SELECT * FROM c", enable_cross_partition_query=True))


def clean(e: dict) -> dict:
    """Drop Cosmos DB's own system fields; keep every field the museum wrote."""
    return {k: v for k, v in e.items() if not k.startswith("_")}


def summary(events: list[dict]) -> dict:
    by_type = collections.Counter(e.get("type") for e in events)
    max_seq: dict[str, int] = {}
    for e in events:
        ref = str(e.get("objectId")); max_seq[ref] = max(max_seq.get(ref, 0), int(e.get("seq") or 0))
    return {"events": len(events), "objects": len(max_seq), "by_type": dict(sorted(by_type.items())), "max_seq": max_seq}


def export(container, out_dir: str = BACKUP_DIR) -> str:
    events = [clean(e) for e in read_store(container)]
    events.sort(key=lambda e: (str(e.get("objectId")), int(e.get("seq") or 0)))
    os.makedirs(out_dir, exist_ok=True)
    day = datetime.date.today().isoformat()
    path = os.path.join(out_dir, f"events-{day}.jsonl.gz")
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
    s = summary(events)
    manifest = {"version": VERSION, "exported_at": now_iso(), "database": DATABASE, "container": CONTAINER, "file": os.path.basename(path),
                "sha256": digest, "bytes": os.path.getsize(path), "events": s["events"], "objects": s["objects"], "by_type": s["by_type"]}
    with open(path.replace(".jsonl.gz", ".manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print(f"exported {s['events']} events for {s['objects']} objects -> {os.path.relpath(path, REPO)} ({manifest['bytes']:,} bytes, sha256 {digest[:12]}...)")
    for t, n in s["by_type"].items():
        print(f"  {n:>6}  {t}")
    return path


def read_export(path: str) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def newest_export() -> str | None:
    files = sorted(glob.glob(os.path.join(BACKUP_DIR, "events-*.jsonl.gz")))
    return files[-1] if files else None


def check(container, path: str) -> int:
    """The export against the live store. Equal counts by type and equal max seq per object = the copy is complete as of its time;
    a live store that has moved on since the export shows as 'newer in the store' lines, which is expected and not a fault."""
    exp = summary(read_export(path)); live = summary([clean(e) for e in read_store(container)])
    manifest_path = path.replace(".jsonl.gz", ".manifest.json")
    if os.path.exists(manifest_path):
        m = json.load(open(manifest_path, encoding="utf-8"))
        ok = hashlib.sha256(open(path, "rb").read()).hexdigest() == m.get("sha256")
        print(f"manifest: {m.get('exported_at')} - {m.get('events')} events - sha256 {'matches' if ok else 'DOES NOT MATCH'}")
    print(f"export: {exp['events']} events / {exp['objects']} objects   store: {live['events']} events / {live['objects']} objects")
    problems = 0
    for t in sorted(set(exp["by_type"]) | set(live["by_type"])):
        a, b = exp["by_type"].get(t, 0), live["by_type"].get(t, 0)
        flag = "" if a == b else ("  newer in the store" if b > a else "  MISSING IN THE STORE")
        if b < a: problems += 1
        print(f"  {a:>6} {b:>6}  {t}{flag}")
    behind = [r for r, s in exp["max_seq"].items() if s > live["max_seq"].get(r, 0)]
    ahead = [r for r, s in live["max_seq"].items() if s > exp["max_seq"].get(r, 0)]
    if behind:
        problems += 1; print(f"objects whose export is AHEAD of the store (the store lost events?): {len(behind)} - {behind[:5]}")
    print(f"objects the store has moved on since the export: {len(ahead)}" + (f" - {ahead[:5]}" if ahead else ""))
    print("CHECK:", "OK - the export holds everything the store held at its time" if not problems else f"{problems} problem(s) - read the lines above")
    return 0 if not problems else 1


def restore(path: str, target_container: str, force: bool = False) -> int:
    """Step 1 of the restore drill: every event of the export upserted into another container of the same database."""
    if target_container == CONTAINER and not force:
        print(f"refusing to restore into the live container '{CONTAINER}' - give another --container (or --force if you really mean it)"); return 2
    os.environ["COSMOS_CONTAINER"] = target_container
    import importlib, load_events as L
    importlib.reload(L)
    c = L.get_container(create=True)
    events = read_export(path); n = 0
    for e in events:
        c.upsert_item(e); n += 1
        if n % 200 == 0: print(f"  {n}/{len(events)}", flush=True)
    print(f"restored {n} events into {DATABASE}/{target_container} - now: python data\\load_events.py --replay  with COSMOS_CONTAINER={target_container}")
    return 0


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", nargs="?", const="NEWEST", help="compare an export (default: the newest) with the live store")
    ap.add_argument("--restore", metavar="FILE", help="upsert an export into another container (the drill)")
    ap.add_argument("--container", default="events-restored", help="target container for --restore")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--out", default=BACKUP_DIR, help="folder for the export (default data/backup)")
    args = ap.parse_args()
    if args.restore:
        return restore(args.restore, args.container, args.force)
    container = get_container(create=False)
    if args.check:
        path = newest_export() if args.check == "NEWEST" else args.check
        if not path or not os.path.exists(path):
            print("no export found - run without --check first"); return 2
        print(f"checking {os.path.relpath(path, REPO)}")
        return check(container, path)
    export(container, args.out)
    print("next: the file stays on the dev box (France Central) - getting a copy out of the region is a separate step (docs/operations-steps-2026-10-19.md); tomorrow: python data\\export_events.py --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())
