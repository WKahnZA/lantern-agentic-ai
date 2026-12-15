"""test_drill_compare.py - unit 24 (16 Oct 2026): the restore drill's comparison, offline (no store, no network)."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import drill_compare as D

ok = 0; fails = []
def check(name, cond):
    global ok
    if cond: ok += 1
    else: fails.append(name)

def ev(o, s, t, ts):
    return {"objectId": o, "seq": s, "type": t, "ts": ts}
LIVE = [ev("A", 1, "ObjectRegistered", "2026-10-20T10:00:00Z"), ev("A", 2, "MetadataImported", "2026-10-20T10:00:01Z"),
        ev("A", 3, "RecordValidated", "2026-10-20T11:00:00Z"), ev("A", 4, "Published", "2026-10-20T11:00:40Z"),
        ev("B", 1, "ObjectRegistered", "2026-10-20T10:05:00Z"), ev("B", 2, "MetadataImported", "2026-10-20T10:05:01Z"),
        ev("B", 3, "MetadataProposed", "2026-10-20T13:10:00Z")]          # after the restore point
AT = D.parse_ts("2026-10-20T13:05:00Z")
RESTORED = [e for e in LIVE if e["ts"] <= "2026-10-20T13:05:00Z"]

r = D.compare(LIVE, RESTORED, AT)
check("a faithful restore matches: counts by type, sequences, statuses", r["match"] and r["differences"] == [] and r["restored_events"] == 6 and r["live_events_at_point"] == 6)
check("RPO = the restore point minus the newest restored event (11:00:40 -> 13:05:00 = 7460 s)", r["rpo_seconds"] == 7460.0)
check("the replay's statuses come from the restored store", r["statuses"] == {"PUBLISHED": 1, "IMPORTED": 1})
r2 = D.compare(LIVE, RESTORED[:-1], AT)
check("a lost event is named: the type count and the object short of events", not r2["match"] and any("type MetadataImported" in d for d in r2["differences"])
      and any("short of events in the restored store: B" in d for d in r2["differences"]))
r3 = D.compare(LIVE, RESTORED + [ev("B", 3, "MetadataProposed", "2026-10-20T13:10:00Z")], AT)
check("an event after the restore point in the restored store is a difference", not r3["match"] and any("after the restore point: B" in d for d in r3["differences"]))
r4 = D.compare(LIVE, [e for e in RESTORED if e["type"] != "Published"], AT)
check("a different status after the replay is named", not r4["match"] and any("different status after the replay: A" in d for d in r4["differences"]))
check("timestamps without a zone are read as UTC", D.parse_ts("2026-10-20T13:05:00") == AT)
check("an empty restored store: no RPO, no match", D.compare(LIVE, [], AT)["rpo_seconds"] is None and not D.compare(LIVE, [], AT)["match"])

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
