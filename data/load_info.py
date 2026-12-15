"""load_info.py - registers the museum's PRACTICAL INFORMATION (data/fixtures/museum-info.json) as records of their own type,
through the same gate as every object (ADR-012 amendment 3, design note echo-visitor-guide-agent.md §6):

    ObjectRegistered + MetadataImported   (record_type 'info', scope PUBLIC-CANDIDATE, isSynthetic true - the loader's events)
    RightsDetermined by Cachet, rule R0    (the museum's own text -> LICENSED_PUBLIC, no judgement; written here with Cachet's
                                           own code and actor, exactly as the batch run of 1 Oct wrote the 501 records)
    -> the curator VALIDATES each entry in the Workbench ("Validate the information as written", v5.16)
    -> the publishing sequence writes it to the PUBLIC index like any record (record_type · category · valid_to travel with it)
    -> the Visitor Guide answers from it while valid_to has not passed; an expired entry drops out of the filter by itself.

DRY RUN BY DEFAULT: prints the events it would write. --go writes them (idempotent: an entry already registered is skipped
unless --refresh, which writes a new MetadataImported with the file's current text - the curator validates again).
Dev box:   python data\\load_info.py            (dry run)
           python data\\load_info.py --go       (write)      python data\\load_info.py --go --refresh   (re-import changed texts)
"""
import argparse, datetime, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(REPO, "src", "agents"))
ACTOR = {"type": "system", "id": "loader", "display": "Practical-information loader (load_info.py)"}
DEMO_INSTITUTION = "Musée National des Arts Réunis (MNAR)"


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_of(e: dict) -> dict:
    """The museum's record shape for one entry (what the Workbench shows and the index receives)."""
    return {"inventory": e["ref"], "ref": e["ref"], "record_type": "info", "category": e.get("category"), "title": e.get("title"), "title_en": e.get("title_en"),
            "author": e.get("author") or "MNAR — Service des publics (fictional)", "date": e.get("last_updated"), "last_updated": e.get("last_updated"),
            "description": e.get("text_fr"), "description_en": e.get("text_en"), "domain": "information pratique", "group": "info",
            "location": e.get("location") or "Palais des Arts Réunis", "valid_from": e.get("valid_from"), "valid_to": e.get("valid_to"),
            "museum_name": DEMO_INSTITUTION, "has_image": False, "sample_questions": e.get("sample_questions")}


def events_for(e: dict, seq_start: int = 1, ts: str | None = None) -> list[dict]:
    import cachet_v0 as cachet
    ref, ts = e["ref"], ts or now_iso()
    rec = record_of(e)
    evs = [{"id": f"{ref}:{seq_start:04d}", "objectId": ref, "seq": seq_start, "type": "ObjectRegistered", "ts": ts, "actor": ACTOR,
            "payload": {"ref": ref, "inventory": ref, "museum": DEMO_INSTITUTION, "source_museum": None, "domain": "information pratique", "source": "museum-info",
                        "record_type": "info", "category": e.get("category"), "isSynthetic": True, "isStandIn": False}},
           {"id": f"{ref}:{seq_start + 1:04d}", "objectId": ref, "seq": seq_start + 1, "type": "MetadataImported", "ts": ts, "actor": ACTOR,
            "payload": {"record": rec, "source": "museum-info", "scope": "PUBLIC-CANDIDATE", "screen_flags": [], "provenance_watch": [], "rights_status": "NOT_CLEARED",
                        "record_type": "info", "category": e.get("category"), "valid_to": e.get("valid_to"), "isSynthetic": True, "isStandIn": False, "source_museum": None, "source_record": None}}]
    d = cachet.licences(cachet.decide(rec), rec, True, None)
    evs.append(cachet.make_event(ref, evs, d, {"isSynthetic": True, "source_museum": None, "source": "load_info.py"}))
    return evs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--info", default=os.path.join(HERE, "fixtures", "museum-info.json"))
    ap.add_argument("--go", action="store_true", help="write the events (default: dry run)")
    ap.add_argument("--refresh", action="store_true", help="re-import entries already registered (new MetadataImported + a new rights decision)")
    a, _rest = ap.parse_known_args()
    # 6 Oct 2026: the flag did not reach the script on one console - any spelling of the word is accepted, with any kind of dash
    words = {w.strip("-\u2013\u2014\u2012").lower() for w in sys.argv[1:]}
    a.go = a.go or ("go" in words)
    a.refresh = a.refresh or ("refresh" in words)
    print(f"mode: {'WRITE' if a.go else 'DRY RUN'}{' + refresh' if a.refresh else ''} · arguments received: {sys.argv[1:] or ['(none)']}")
    with open(a.info, encoding="utf-8-sig") as f:
        info = json.load(f)
    entries = info["entries"]
    today = datetime.date.today().isoformat()
    expired = [e["ref"] for e in entries if e.get("valid_to") and e["valid_to"] < today]
    print(f"{len(entries)} practical-information entries in {os.path.relpath(a.info, REPO)} · categories: {', '.join(sorted({e['category'] for e in entries}))}")
    if expired: print(f"  already expired today ({today}): {', '.join(expired)} - loaded all the same; the guide's filter excludes them (that is the test)")
    if not a.go:
        evs = events_for(entries[0], ts="<now>")
        print("\nDRY RUN - the three events for the first entry (the others are the same shape):")
        for e in evs: print("  " + json.dumps({k: e[k] for k in ("id", "type", "actor")} | ({"rights": e["payload"].get("rights_status"), "rule": e["payload"].get("rule")} if e["type"] == "RightsDetermined" else {}), ensure_ascii=False))
        print(f"\n{len(entries) * 3} events would be written. Run again with the word go at the end:   python data\\load_info.py go")
        return 0
    from load_events import get_container
    container = get_container(create=False)
    existing: dict = {}                                                   # the highest seq per INFO entry already in the register
    for r in container.query_items("SELECT c.objectId, c.seq FROM c WHERE STARTSWITH(c.objectId, 'INFO-')", enable_cross_partition_query=True):
        existing[r["objectId"]] = max(existing.get(r["objectId"], 0), int(r.get("seq") or 0))   # (6 Oct: GROUP BY/MAX refused by the dev box's Cosmos library - done here instead)
    written = skipped = 0
    for e in entries:
        if e["ref"] in existing and not a.refresh:
            skipped += 1; continue
        start = existing.get(e["ref"], 0) + 1
        evs = events_for(e, start)
        if start > 1: evs = evs[1:]                       # a refresh: no second ObjectRegistered - the import and the decision only
        for ev in evs: container.upsert_item(ev)
        written += len(evs)
    print(f"written {written} event(s); skipped {skipped} entr(ies) already registered (use --refresh to re-import)")
    print("next: Margaux validates the entries in the Workbench (lane 1: 'Validate the information as written'); the sequence publishes them within a minute;")
    print("      python data\\create_indexes.py --create   (once, before the first publish: adds record_type · category · valid_to to both indexes)")
    print("day to day: the Service des publics writes new entries in the Workbench (+ New practical information) - this loader is the seed and the bulk import")
    return 0


if __name__ == "__main__":
    sys.exit(main())
