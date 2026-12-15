"""attach_open_licences.py - Lantern (sample museum: MNAR) - the open-licence photographs become a fact of the ledger (E-05b, 7 Oct)

data/curated/images_open_licence.json says which objects' photographs carry an open licence (CC0 / CC BY / Licence Ouverte - the
photographs the museum may give away). Until now three programs read that FILE (the demo pool, the agent host, the Workbench). This
script writes it ONCE into the event store as a MediaAttached event per object {licence, credit, source} - the same event the intake
form writes when a documentation officer attaches a photograph - so every layer learns it from the ledger and the file becomes a
fallback. Idempotent: an object that already has a MediaAttached event with a licence is skipped.

Dev box, repo root:
    python data\\attach_open_licences.py --dry-run     # what would be written
    python data\\attach_open_licences.py               # write
"""
from __future__ import annotations
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from load_events import get_container, now_iso   # noqa: E402

OPEN_FILE = os.path.join(REPO, "data", "curated", "images_open_licence.json")
ACTOR = {"type": "system", "id": "loader", "display": "Open-licence photograph list (attach_open_licences.py)"}
VERSION = "attach-open-licences-v0.1-2026-10-07"


def open_items() -> list[dict]:
    with open(OPEN_FILE, encoding="utf-8") as f:
        data = json.load(f)
    items = (data.get("objects") or data.get("refs") or []) if isinstance(data, dict) else data
    out = []
    for it in items:
        if isinstance(it, str):
            out.append({"ref": it, "licence": "open licence", "credit": None})
        else:
            r = it.get("ref") or it.get("objectId") or it.get("id")
            if r:
                out.append({"ref": str(r), "licence": it.get("licence") or it.get("license") or "open licence", "credit": it.get("credit") or it.get("author") or it.get("photographer"),
                            "source": it.get("source") or it.get("url")})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    items = open_items()
    print(f"{len(items)} objects on the open-licence list")
    c = get_container(create=False)
    existing: dict[str, dict] = {}
    for r in c.query_items("SELECT c.objectId, c.seq, c.type, c.payload FROM c", enable_cross_partition_query=True):
        e = existing.setdefault(r["objectId"], {"max": 0, "licensed": False})
        e["max"] = max(e["max"], int(r.get("seq") or 0))
        if r.get("type") == "MediaAttached" and (r.get("payload") or {}).get("licence"):
            e["licensed"] = True
    written = skipped = missing = 0
    for it in items:
        st = existing.get(it["ref"])
        if not st:
            missing += 1; continue
        if st["licensed"]:
            skipped += 1; continue
        seq = st["max"] + 1
        ev = {"id": f"{it['ref']}:{seq:04d}", "objectId": it["ref"], "seq": seq, "type": "MediaAttached", "ts": now_iso(), "actor": ACTOR,
              "payload": {"licence": it["licence"], "credit": it.get("credit"), "source": it.get("source") or "images_open_licence.json", "existing_image": True},
              "writtenBy": VERSION}
        if a.dry_run:
            print(f"  would write {ev['id']}  {it['licence']}")
        else:
            c.upsert_item(ev)
        written += 1
    print(f"{'would write' if a.dry_run else 'written'} {written} · already carried a licence {skipped} · not in the store {missing}")
    if not a.dry_run:
        print("next: the Workbench reads them within 30 s (POST /admin/refresh to hurry); the board's 'licensable images' count follows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
