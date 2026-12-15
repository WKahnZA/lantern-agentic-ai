"""drill_compare.py - the restore drill's proof (tracker F-19; unit 24, 16 Oct 2026). Compares a RESTORED event store with the live
one, as of the restore point, and measures the recovery point:
  events     every event type counted in both, up to the restore time (the live side is filtered to ts <= the restore time)
  objects    each object's highest sequence number in both (an object short of events is named)
  replay     the read model rebuilt from the restored store (the same fold as data/load_events.py replay) - objects and statuses
  RPO        the restore time minus the newest event the restored store holds (the data a restore would lose, at most)
It writes nothing to either store. infra/restore-drill.ps1 runs it after the restore; it can also run alone.

Dev box, in <repo>\\data (both stores are private; the restored one has its own private endpoint):
    python drill_compare.py --restored https://<drill account>.documents.azure.com:443/ --at 2026-10-20T13:05:00Z
    python drill_compare.py --selftest          offline (tests/test_drill_compare.py)
Exit code 0 = the restored store matches the live one at the restore point; 1 = a difference (printed); 2 = could not read.
"""
from __future__ import annotations
import argparse, collections, datetime, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "drill-compare-v1.0-2026-10-16"


def parse_ts(s: str) -> datetime.datetime:
    s = (s or "").strip().replace("Z", "+00:00")
    d = datetime.datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def summarise(events: list, at: datetime.datetime | None = None) -> dict:
    """Counts by type, highest sequence per object, newest event time - for the events at or before `at` (all when None)."""
    by_type, max_seq, newest = collections.Counter(), {}, None
    for e in events:
        ts = e.get("ts")
        try:
            t = parse_ts(ts) if ts else None
        except ValueError:
            t = None
        if at is not None and t is not None and t > at:
            continue
        by_type[e.get("type")] += 1
        oid = e.get("objectId"); seq = int(e.get("seq") or 0)
        if seq > max_seq.get(oid, 0): max_seq[oid] = seq
        if t is not None and (newest is None or t > newest): newest = t
    return {"events": sum(by_type.values()), "by_type": dict(by_type), "max_seq": max_seq, "newest": newest}


def fold_statuses(events: list) -> dict:
    """The read model's status per object, by the same rules as load_events.replay(): the last status-bearing event wins."""
    order = sorted(events, key=lambda e: (str(e.get("objectId")), int(e.get("seq") or 0)))
    st = {}
    for e in order:
        t = e.get("type"); oid = e.get("objectId")
        st.setdefault(oid, "REGISTERED")
        if t == "MetadataImported": st[oid] = "IMPORTED"
        elif t == "MetadataProposed": st[oid] = "PROPOSED"
        elif t == "RecordValidated": st[oid] = "VALIDATED"
        elif t == "Published": st[oid] = "PUBLISHED"
        elif t in ("Withdrawn", "RightsRevoked", "Unpublished"): st[oid] = "WITHDRAWN"   # as load_events.replay(): a revocation withdraws
    return st


def compare(live: list, restored: list, at: datetime.datetime) -> dict:
    a, b = summarise(live, at), summarise(restored)
    diffs = []
    for t in sorted(set(a["by_type"]) | set(b["by_type"]), key=str):
        if a["by_type"].get(t, 0) != b["by_type"].get(t, 0):
            diffs.append(f"type {t}: live {a['by_type'].get(t, 0)} - restored {b['by_type'].get(t, 0)}")
    short = sorted(o for o in a["max_seq"] if b["max_seq"].get(o, 0) < a["max_seq"][o])
    extra = sorted(o for o in b["max_seq"] if b["max_seq"][o] > a["max_seq"].get(o, 0))
    if short: diffs.append(f"{len(short)} object(s) short of events in the restored store: {', '.join(map(str, short[:10]))}")
    if extra: diffs.append(f"{len(extra)} object(s) with events after the restore point: {', '.join(map(str, extra[:10]))}")
    sa, sb = fold_statuses([e for e in live if not e.get("ts") or parse_ts(e["ts"]) <= at]), fold_statuses(restored)
    status_diff = sorted(o for o in set(sa) | set(sb) if sa.get(o) != sb.get(o))
    if status_diff: diffs.append(f"{len(status_diff)} object(s) with a different status after the replay: {', '.join(map(str, status_diff[:10]))}")
    rpo = (at - b["newest"]).total_seconds() if b["newest"] else None
    return {"version": VERSION, "at": at.isoformat(), "match": not diffs, "differences": diffs,
            "live_events_at_point": a["events"], "restored_events": b["events"], "objects": len(b["max_seq"]),
            "statuses": dict(collections.Counter(sb.values())), "rpo_seconds": None if rpo is None else round(rpo, 1),
            "restored_newest": b["newest"].isoformat() if b["newest"] else None}


def read_all(endpoint: str, database: str = "museum", container: str = "events") -> list:
    sys.path.insert(0, HERE)
    from load_events import credential               # the same identity rules as every data script
    from azure.cosmos import CosmosClient
    c = CosmosClient(endpoint, credential=credential()).get_database_client(database).get_container_client(container)
    return list(c.query_items("SELECT * FROM c", enable_cross_partition_query=True))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--restored", help="the restored account's endpoint")
    ap.add_argument("--live", default=os.environ.get("COSMOS_ENDPOINT", "https://cosmos-museum-demo-frc.documents.azure.com:443/"))
    ap.add_argument("--at", help="the restore point (UTC, ISO 8601)")
    ap.add_argument("--out", default=os.path.join(HERE, "backup", "drill-compare.json"))
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        import subprocess
        return subprocess.call([sys.executable, os.path.join(HERE, "tests", "test_drill_compare.py")])
    if not (a.restored and a.at):
        ap.error("give --restored and --at (or --selftest)")
    try:
        at = parse_ts(a.at)
        live, restored = read_all(a.live), read_all(a.restored)
    except Exception as ex:
        print(f"could not read: {type(ex).__name__}: {str(ex)[:300]}"); return 2
    r = compare(live, restored, at)
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f: json.dump(r, f, ensure_ascii=False, indent=1)
    print(f"{VERSION}: restore point {r['at']} · live {r['live_events_at_point']} events · restored {r['restored_events']} events, {r['objects']} objects")
    print(f"RPO (measured): {r['rpo_seconds']} s - the newest restored event is {r['restored_newest']}")
    for d in r["differences"]: print("  DIFFERENCE:", d)
    print("MATCH" if r["match"] else "NO MATCH", "->", a.out)
    return 0 if r["match"] else 1


if __name__ == "__main__":
    sys.exit(main())
