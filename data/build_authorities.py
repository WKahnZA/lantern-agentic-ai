"""build_authorities.py - Lantern (sample museum: MNAR) - the museum's own authority list (tracker E-03)

Builds data/curated/authorities.json from the collection itself: every distinct author string in the current records
becomes one entry with the museum's preferred form, the life dates the museum already uses, the number of objects that carry
it and the forms seen. This is what a real museum has first - its own list; Getty ULAN / IdRef identifiers are added to the
same file by hand or by a one-time script, never fetched live during the demo (ADR-012: no external dependency).

Reads records_view.json (data/load_events.py --replay writes it on the dev box) so it needs no store access of its own.

    python data\\load_events.py --replay                 # dev box: refresh records_view.json first
    python data\\build_authorities.py                   # writes data/curated/authorities.json, prints a summary
    python data\\build_authorities.py --print 20        # also show the 20 most frequent entries

Then commit data/curated/authorities.json (dev box: git add, commit, push) - Folio's lookup_authority reads it.
"""
import argparse, json, os, sys, datetime

HERE = os.path.dirname(os.path.abspath(__file__))                  # <repo>/data
REPO_ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO_ROOT, "src", "agents"))
from folio_tools import parse_author, fold  # noqa: E402

# load_events.py --replay writes records_view.json into the folder you run it from (the repo root on the dev box); look there first
VIEW = next((p for p in (os.path.join(REPO_ROOT, "records_view.json"), os.path.join(HERE, "records_view.json")) if os.path.exists(p)),
            os.path.join(REPO_ROOT, "records_view.json"))
OUT = os.path.join(HERE, "curated", "authorities.json")


def records_from_view(path=VIEW):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    rows = data.values() if isinstance(data, dict) else data
    for r in rows:
        rec = r.get("record") if isinstance(r, dict) and isinstance(r.get("record"), dict) else r
        yield r.get("objectId") or r.get("ref") or rec.get("ref"), rec


def build(records):
    """records: iterable of (objectId, record dict). Returns the authorities list."""
    by_key = {}
    for oid, rec in records:
        raw = rec.get("author")
        if not raw:
            continue
        for part in [parse_author(raw)] + [parse_author(x) for x in parse_author(raw)["also"]]:
            if not part["name"] or part["anonymous"]:
                continue
            key = fold(part["name"])
            e = by_key.setdefault(key, {"id": None, "preferred": part["name"], "born": part["born"], "died": part["died"],
                                        "object_count": 0, "objects": [], "forms": set(), "qualified_uses": 0, "identifiers": {}})
            e["object_count"] += 1
            if oid and len(e["objects"]) < 50:
                e["objects"].append(oid)
            e["forms"].add(part["raw"].split(";")[0].strip())
            if part["qualifier"]:
                e["qualified_uses"] += 1
            e["born"] = e["born"] or part["born"]; e["died"] = e["died"] or part["died"]
    out = []
    for n, key in enumerate(sorted(by_key, key=lambda k: (-by_key[k]["object_count"], k)), start=1):
        e = by_key[key]; e["id"] = f"MNAR-AUTH-{n:04d}"; e["forms"] = sorted(e["forms"])
        out.append(e)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--view", default=VIEW); ap.add_argument("--out", default=OUT); ap.add_argument("--print", type=int, default=0)
    args = ap.parse_args()
    if not os.path.exists(args.view):
        sys.exit(f"{args.view} not found - run: python data\\load_events.py --replay")
    existing = {}
    if os.path.exists(args.out):                      # keep identifiers already entered by hand
        with open(args.out, encoding="utf-8") as f:
            for a in json.load(f).get("authorities", []):
                if a.get("identifiers"):
                    existing[fold(a["preferred"])] = a["identifiers"]
    auths = build(records_from_view(args.view))
    for a in auths:
        a["identifiers"] = existing.get(fold(a["preferred"]), a["identifiers"])
    doc = {"built": datetime.date.today().isoformat(), "source": "MNAR records (records_view.json)", "count": len(auths),
           "with_identifiers": sum(1 for a in auths if a["identifiers"]), "authorities": auths}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    with_dates = sum(1 for a in auths if a["born"] or a["died"])
    print(f"authorities: {len(auths)}  with life dates: {with_dates}  with identifiers: {doc['with_identifiers']}  -> {os.path.relpath(args.out, REPO_ROOT)}")
    for a in auths[:args.print]:
        print(f"  {a['id']}  {a['preferred']:40} {a['born'] or '':>4}-{a['died'] or '':<4} objects {a['object_count']:3}  forms {len(a['forms'])}")


if __name__ == "__main__":
    main()
