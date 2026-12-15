r"""public_index_check.py - Lantern (sample museum: MNAR) - what is public, and should it be? (tracker E-06 · measurement M9)

Runs on the dev box (the event store is private). Reads the PUBLIC index and the event store, and answers the museum's
hardest question about the public side: is there anything public that should not be?

    python data\public_index_check.py --reserves         # unit 15b: copies that still name a store or a room in the reserves (0 = done);
                                                         # unit 44: each one with what will happen to it, read from its ledger
    python data\public_index_check.py --stale            # unit 44: public copies written under older rules, and how long the timer takes
    python data\public_index_check.py --count            # how many documents the PUBLIC index holds (0 until the sequence publishes)
    python data\public_index_check.py --verify           # M9 boundary test: every public document has a Published event newer than any
                                                         # Unpublished AND passes the gate today; anything else is a LEAK (expected: 0)
    python data\public_index_check.py --pending          # objects the sequence should act on next (publish / republish / withdraw)
    python data\public_index_check.py --object <ref>     # the gate's verdict for one object, reason by reason

Roles: your own account (Search Index Data Reader on srch-museum-public-frc; Cosmos data plane) - the dev box has them.
"""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))                     # <repo>/data
REPO_ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO_ROOT, "src", "functions"))
from load_events import get_container, credential      # noqa: E402
import publishing                                       # noqa: E402

PUBLIC_ENDPOINT = os.environ.get("SEARCH_PUBLIC_ENDPOINT", "https://srch-museum-public-frc.search.windows.net")
PUBLIC_INDEX = os.environ.get("SEARCH_PUBLIC_INDEX", "museum-public")


def search_client():
    from azure.search.documents import SearchClient
    return SearchClient(PUBLIC_ENDPOINT, PUBLIC_INDEX, credential())


def public_docs():
    sc = search_client()
    return [{"id": d["id"], "objectId": d.get("objectId"), "title": d.get("title"), "rights_status": d.get("rights_status"), "corpus_version": d.get("corpus_version")}
            for d in sc.search(search_text="*", select=["id", "objectId", "title", "rights_status", "corpus_version"], top=1000)]


def public_places():
    """Unit 15b (16 Oct 2026): every public copy's work, location and text - in pages of 1,000 (the index may hold more than one page)."""
    sc, out, skip = search_client(), [], 0
    while True:
        page = [{"objectId": d.get("objectId"), "location": d.get("location"), "content": d.get("content")}
                for d in sc.search(search_text="*", select=["objectId", "location", "content"], top=1000, skip=skip)]
        out += page
        if len(page) < 1000:
            return out
        skip += 1000


def reserves_report(docs) -> dict:
    """Unit 15b: how many public copies say « En réserve », and which still name a store or a room (written before publishing v0.1.16)."""
    return {"copies": len(docs), "en_reserve": sum(1 for d in docs if d.get("location") == publishing.PUBLIC_RESERVES),
            "named": [d.get("objectId") for d in docs if publishing.names_a_store(d)]}


def reserves_fate(events) -> str:
    """Unit 44: what will happen to a public copy that still names a store or a room, read from its object's ledger events - no
    longer the blind "the timer re-publishes it". Rewritten by the scan (its writer is older than the rules floor, or its schema
    older), withdrawn, a LEAK (not public in the ledger), or NOT covered by the floor (written under today's rules: the rule itself
    misses this text - a code change, not a wait)."""
    d = publishing.decide(events)
    wb = d.get("written_by") or "an unknown version"
    if not d.get("is_public"):
        return "not public in the ledger - a LEAK: run --verify"
    if d["action"] == "withdraw":
        return f"withdrawn by the scan ({d['why']})"
    if d["action"] == "republish":
        return f"rewritten by the scan (written by {wb}; rules {publishing.PUBLIC_TEXT_RULES}): {d['why']}"
    return (f"NOT covered by the floor: written by {wb}, under today's rules ({publishing.PUBLIC_TEXT_RULES}) - "
            f"the reserves rule itself misses this text")


def reserves_lines(r: dict, fates: dict, show: int = 20) -> list[str]:
    """Unit 44: the --reserves lines - the count, then each named copy with its fate."""
    out = [f"PUBLIC index {PUBLIC_INDEX}: {r['copies']} copies · {r['en_reserve']} « En réserve » · {len(r['named'])} still name a store or a room"]
    for ref in r["named"][:show]:
        out.append(f"  {ref}   {fates.get(ref) or 'its ledger was not read'}")
    if len(r["named"]) > show:
        out.append(f"  ... and {len(r['named']) - show} more")
    return out


def stale_line(stale: list, per_scan=None, poll_s: int = 30) -> str:
    """Unit 44: how many public copies were written under older rules, and how long the timer takes at its pace (an estimate)."""
    per = publishing.rewrites_per_scan(per_scan)
    head = f"public copies written under rules older than {publishing.PUBLIC_TEXT_RULES}: {len(stale)}"
    if per == 0:
        return head + " - the rewrites are paused (PUBLISH_REWRITES_PER_SCAN = 0)"
    h = publishing.rewrite_hours(len(stale), per, poll_s)
    when = f"about {max(1, round(h * 60))} min" if h < 1 else (f"about {h:.1f} h" if h < 48 else f"about {h / 24:.1f} days")
    return f"{head} - the timer rewrites {per} a pass, every {poll_s} s ({per * 3600 // poll_s} an hour): {when} (an estimate)"


def stale_rows(container) -> list:
    """The rows the timer reads for the floor: the sequence's own events, with their writer."""
    return list(container.query_items("SELECT c.objectId, c.type, c.seq, c.ts, c.payload.doc_schema, c.writtenBy, c.payload.saga FROM c "
                                      "WHERE ARRAY_CONTAINS(@t, c.type)", parameters=[{"name": "@t", "value": list(publishing.SAGA_TYPES)}],
                                      enable_cross_partition_query=True))


def events_for(container, ref):
    evs = list(container.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": ref}], partition_key=ref))
    evs.sort(key=lambda e: int(e.get("seq") or 0))
    return evs


def all_decision_events(container):
    types = ["RecordValidated", "RightsDetermined", "RightsRevoked", "ProvenanceReviewed", "ContentFlagged", "ContentCleared",
             "ObjectStatusChanged", "Withdrawn", "Published", "Unpublished", "PublicationBlocked", "MetadataImported", "ObjectRegistered"]
    rows = list(container.query_items("SELECT * FROM c WHERE ARRAY_CONTAINS(@t, c.type)", parameters=[{"name": "@t", "value": types}],
                                      enable_cross_partition_query=True))
    by = {}
    for r in rows:
        by.setdefault(r["objectId"], []).append(r)
    for ref in by:
        by[ref].sort(key=lambda e: int(e.get("seq") or 0))
    return by


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", action="store_true"); ap.add_argument("--verify", action="store_true")
    ap.add_argument("--pending", action="store_true"); ap.add_argument("--object", metavar="REF")
    ap.add_argument("--reserves", action="store_true")       # unit 15b: does any public copy still name a store or a room?
    ap.add_argument("--stale", action="store_true")          # unit 44: copies written under older rules, and the time to rewrite them
    ap.add_argument("--pace", type=int, default=None)        # unit 44: the rewrites per pass to estimate with (default: the setting's default, 10)
    args = ap.parse_args()
    if not (args.count or args.verify or args.pending or args.object or args.reserves or args.stale):
        ap.error("give --count, --verify, --pending, --reserves, --stale or --object REF")
    if args.reserves:
        r = reserves_report(public_places())
        fates = {}
        if r["named"]:
            container = get_container(create=False)
            fates = {ref: reserves_fate(events_for(container, ref)) for ref in r["named"][:20]}
        for line in reserves_lines(r, fates):
            print(line)
    if args.stale:
        st = publishing.stale_copies(stale_rows(get_container(create=False)))
        print(stale_line(st, args.pace))
        for c in st[:10]:
            print(f"  {c['ref']:24} written {c['ts'][:16]} by {c['written_by'] or 'an unknown version'} · schema {c['doc_schema']}")
    if args.count or args.verify:
        docs = public_docs()
        print(f"PUBLIC index {PUBLIC_INDEX}: {len(docs)} document(s)")
        for d in docs[:50]:
            print(f"  {d['objectId']:24} {d['rights_status']:14} {d['corpus_version']:16} {str(d['title'])[:50]}")
    if args.verify:
        container = get_container(create=False)
        leaks, ok = [], 0
        for d in docs:
            evs = events_for(container, d["objectId"])
            dec = publishing.decide(evs)
            if dec["is_public"] and dec["action"] in ("nothing", "republish"):
                ok += 1
            else:
                leaks.append((d["objectId"], dec["action"], dec["why"]))
        print(f"\nM9 boundary test: {ok} public document(s) justified by a Published event and today's gate; LEAKS: {len(leaks)}")
        for ref, action, why in leaks:
            print(f"  LEAK {ref}: the sequence would {action} ({why})")
        print("CHECK zero leaks:", "OK" if not leaks else "FAILED")
    if args.pending:
        container = get_container(create=False)
        by = all_decision_events(container)
        todo = [(ref, publishing.decide(evs)) for ref, evs in by.items()]
        todo = [(r, d) for r, d in todo if d["action"] != "nothing"]
        print(f"objects the sequence should act on: {len(todo)}")
        for ref, d in sorted(todo, key=lambda t: t[1]["action"]):
            print(f"  {d['action']:10} {ref:24} {d['why']}")
        blocked = [(r, publishing.decide(evs)) for r, evs in by.items()]
        blocked = [(r, d) for r, d in blocked if d["action"] == "nothing" and not d["is_public"] and d["validated_seq"]]
        print(f"\nvalidated but blocked (the Workbench shows why): {len(blocked)}")
        for ref, d in blocked[:30]:
            print(f"  {ref:24} {', '.join(d['blocked_by'])}")
    if args.object:
        container = get_container(create=False)
        d = publishing.decide(events_for(container, args.object))
        print(json.dumps({"ref": args.object, **d}, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
