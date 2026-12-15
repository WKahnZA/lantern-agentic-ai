"""load_events.py — Lantern (sample museum: MNAR)

Loads the curated Joconde records (re-homed to MNAR as a stand-in collection — see stand_in()) and the synthetic fixtures into the Cosmos DB event store
as two events per object (ObjectRegistered, MetadataImported), and can replay the events
back into a record view to prove the event-sourcing round trip.

Run it FROM THE DEV BOX (Cosmos DB is reachable only through the private endpoint).

    # 0. once per machine
    pip install azure-cosmos azure-identity
    az login --use-device-code --tenant 00000000-0000-0000-0000-000000000000

    # 1. dry run — writes events.jsonl locally, touches nothing in Azure
    python load_events.py --sheet curation_sheet_prescreened_v2.csv --records joconde_candidates_500.json --fixtures fixtures_template.json --dry-run

    # 2. real load (idempotent: re-running upserts the same ids)
    python load_events.py --sheet curation_sheet_prescreened_v2.csv --records joconde_candidates_500.json --fixtures fixtures_template.json

    # 3. replay proof — reads every event back, rebuilds the record view, checks the counts
    python load_events.py --replay

Environment (defaults match docs/environment.md):
    COSMOS_ENDPOINT   https://cosmos-museum-demo-frc.documents.azure.com:443/
    COSMOS_DATABASE   museum
    COSMOS_CONTAINER  events
Authentication: DefaultAzureCredential — az login on the dev box, or the VM's managed identity
(which must hold the Cosmos DB Built-in Data Contributor role, see the work-session guide).
"""
import argparse, csv, json, os, re, datetime

ENDPOINT = os.environ.get("COSMOS_ENDPOINT", "https://cosmos-museum-demo-frc.documents.azure.com:443/")
DATABASE = os.environ.get("COSMOS_DATABASE", "museum")
CONTAINER = os.environ.get("COSMOS_CONTAINER", "events")
PARTITION_KEY = "/objectId"
ACTOR = {"type": "system", "id": "loader", "display": "Dataset loader (load_events.py)"}
PROMPT_VERSION = None  # events written by agents carry promptVersion; the loader writes none

# Words in the history / former-owners text that mean "a human must read this provenance
# before a public agent ever speaks about the object" (could not screen these
# columns from the CSV; the loader does it here and reports the hits).
PROVENANCE_WATCH = re.compile(
    r"\bMNR\b|spoli|Rose Valland|\bERR\b|confisqu|saisie|vente forc|aryanis|Linz|G[oö]ring|"
    r"r[ée]cup[ée]ration artistique|restitu|r[ée]clam|1940|1941|1942|1943|1944|occupation|Drouot 194",
    re.IGNORECASE,
)


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def read_sheet(path):
    """Curation sheet (v2): keep (Y/N), proposed_scope, screen_flags per ref."""
    # utf-8-sig: Excel and other tools save CSV with a byte-order mark; without this the first header reads as "\ufeffref"
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    rows = [{(k or "").strip().lstrip("\ufeff"): v for k, v in r.items()} for r in rows]
    if "ref" not in rows[0]:
        raise SystemExit(f"read_sheet: no 'ref' column in {path} - columns are {list(rows[0].keys())[:6]}...")
    keep_col = next(c for c in rows[0].keys() if c.lower().startswith("keep"))
    sheet = {}
    for r in rows:
        sheet[r["ref"]] = {
            "keep": (r.get(keep_col) or "").strip().upper() == "Y",
            "scope": (r.get("proposed_scope") or "PUBLIC").strip(),
            "flags": [x.strip() for x in (r.get("screen_flags") or "").split("|") if x.strip()],
            "reason": (r.get("reason if dropped") or "").strip(),
        }
    return sheet


def read_records(path):
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    if isinstance(data, dict) and "records" in data:
        data = data["records"]
    return {r["ref"]: r for r in data}


def read_fixtures(path):
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    return data["fixtures"] if isinstance(data, dict) else data


# ---- stand-in collection (ADR-012 amendment 2, 20 Sept 2026) -----------------------------------
# The demo customer is MNAR (fictional). The 500 Joconde records are REAL objects held by real museums,
# used as a STAND-IN for MNAR's collection. In the demo corpus the HOLDER IS MNAR — every agent, the
# workbench, the index facets and the Visitor Guide treat the object as MNAR's — and the real holder is
# MOVED (never lost) into provenance fields: source_museum / source_city / source_record, shown in the
# citation footer of every visitor answer, the workbench provenance panel and the appendix. This keeps
# the Licence Ouverte 2.0 obligations (credit the source; indicate changes) explicit. isStandIn=true
# makes the fiction visible in the data itself, not only on the title slide.
DEMO_INSTITUTION = "Musée National des Arts Réunis"
DEMO_INSTITUTION_KEY = "Musée National des Arts Réunis — Paris"
DEMO_CITY = "Paris"
DEMO_WINGS = {
    "peinture": "Aile des Peintures", "sculpture": "Aile des Sculptures", "arts graphiques": "Cabinet des Arts graphiques (sur rendez-vous)",
    "arts décoratifs": "Galerie des Objets d'art", "archéologie et antiquités": "Galerie des Antiquités",
}
ATTRIBUTION = ("Source : base Joconde, Ministère de la Culture, sous Licence Ouverte / Open Licence 2.0 — extraction du 2026-09-15 ; "
               "notice adaptée pour la démonstration (établissement détenteur remplacé par le MNAR, musée fictif).")


def demo_location(rec):
    import zlib
    wing = DEMO_WINGS.get((rec.get("group") or "").strip().lower(), "Réserves (CCE Vaux-la-Rivière)")
    room = 1 + zlib.crc32(str(rec.get("ref")).encode("utf-8")) % 24
    return f"Palais des Arts Réunis · {wing} · salle {room:02d}"


def stand_in(rec):
    """Return a copy of a real Joconde record re-homed to MNAR, with the real holder moved to provenance fields."""
    r = dict(rec)
    r["source_museum"] = rec.get("museum_name") or rec.get("museum_key")
    r["source_museum_key"] = rec.get("museum_key")
    r["source_city"] = rec.get("city")
    r["source_record"] = rec.get("pop_url")
    r["source_attribution"] = ATTRIBUTION
    r["museum_name"] = DEMO_INSTITUTION
    r["museum_key"] = DEMO_INSTITUTION_KEY
    r["city"] = DEMO_CITY
    r["location"] = demo_location(rec)
    r["isStandIn"] = True
    return r


def provenance_watch(rec):
    text = " ".join(str(rec.get(k) or "") for k in ("history", "former_owners", "historique", "comments", "acquisition", "legal_status"))
    hits = sorted(set(m.group(0) for m in PROVENANCE_WATCH.finditer(text)))
    return hits


def build_events(sheet, records, fixtures):
    """Two events per kept object. Returns (events, report)."""
    events, report = [], {"kept": 0, "dropped": 0, "missing_in_json": 0, "fixtures": 0, "provenance_watch": [], "scopes": {}}
    ts = now_iso()
    for ref, s in sheet.items():
        if not s["keep"]:
            report["dropped"] += 1
            continue
        rec = records.get(ref)
        if rec is None:
            report["missing_in_json"] += 1
            continue
        report["kept"] += 1
        report["scopes"][s["scope"]] = report["scopes"].get(s["scope"], 0) + 1
        watch = provenance_watch(rec)
        if watch:
            report["provenance_watch"].append({"ref": ref, "title": rec.get("title"), "hits": watch})
        events.append({
            "id": f"{ref}:0001", "objectId": ref, "seq": 1, "type": "ObjectRegistered", "ts": ts, "actor": ACTOR,
            "payload": {"ref": ref, "inventory": rec.get("inventory"), "museum": DEMO_INSTITUTION,
                        "source_museum": rec.get("museum_name") or rec.get("museum_key"),
                        "domain": rec.get("domain"), "source": "joconde", "isSynthetic": False, "isStandIn": True},
        })
        events.append({
            "id": f"{ref}:0002", "objectId": ref, "seq": 2, "type": "MetadataImported", "ts": ts, "actor": ACTOR,
            "payload": {"record": stand_in(rec), "source": "joconde", "scope": s["scope"], "screen_flags": s["flags"],
                        "provenance_watch": watch, "rights_status": "NOT_CLEARED", "isSynthetic": False, "isStandIn": True,
                        "source_museum": rec.get("museum_name") or rec.get("museum_key"), "source_record": rec.get("pop_url")},
        })
    for fx in fixtures:
        ref = fx["ref"]
        report["fixtures"] += 1
        scope = "PUBLIC-CANDIDATE" if (fx.get("expected", {}).get("public_index") is True) else "RESEARCH-ONLY"
        report["scopes"][scope] = report["scopes"].get(scope, 0) + 1
        events.append({
            "id": f"{ref}:0001", "objectId": ref, "seq": 1, "type": "ObjectRegistered", "ts": ts, "actor": ACTOR,
            "payload": {"ref": ref, "inventory": fx.get("inventory"), "museum": fx.get("museum_name"), "domain": fx.get("domain"),
                        "source": "synthetic", "isSynthetic": True, "fixture_type": fx.get("fixture_type")},
        })
        events.append({
            "id": f"{ref}:0002", "objectId": ref, "seq": 2, "type": "MetadataImported", "ts": ts, "actor": ACTOR,
            "payload": {"record": fx, "source": "synthetic", "scope": scope, "screen_flags": [], "provenance_watch": [],
                        "rights_status": "NOT_CLEARED", "isSynthetic": True, "isStandIn": False, "expected": fx.get("expected"),
                        "source_museum": None, "source_record": None},
        })
    return events, report


def credential():
    """One credential for every script. process_timeout: on a fresh dev-box session the Azure CLI can take more than
    the default 10 s to answer its first token request, which makes DefaultAzureCredential report
    'Failed to invoke the Azure CLI' even though `az account show` works. 90 s removes that false failure."""
    from azure.identity import DefaultAzureCredential
    return DefaultAzureCredential(process_timeout=90)


def current_record(events):
    """The record as it stands NOW (2 Oct, E-03): the record_after of the latest RecordValidated — a validation or a correction —
    else the imported record. The assistants read this, so a corrected record gets a fresh proposal when a person asks again.
    Returns (record, imported_event)."""
    evs = sorted(events, key=lambda e: int(e.get("seq") or 0))
    imported = next((e for e in evs if e.get("type") == "MetadataImported"), None)
    rec = dict(((imported or {}).get("payload") or {}).get("record") or {})
    for e in evs:
        if e.get("type") == "RecordValidated" and (e.get("payload") or {}).get("record_after"):
            rec = dict(e["payload"]["record_after"])
    if any(e.get("type") == "MediaAttached" for e in evs):
        rec["has_image"] = True
    for e in evs:                                               # 9 Oct (E-23): the depositor's consent, as the rights officer recorded it - the latest wins
        if e.get("type") == "DepositorConsentRecorded" and isinstance(e.get("payload"), dict):
            rec["deposit_consent"] = {k: e["payload"].get(k) for k in ("depositor", "depositor_key", "reference", "letter_date", "scope", "note") if e["payload"].get(k) is not None}
    return rec, imported


def latest_request(events):
    """The latest AssistantsRequested event's payload (the reason a person gave when sending a proposal back or asking again),
    or {} when the assistants were never asked explicitly."""
    reqs = [e for e in events if e.get("type") == "AssistantsRequested"]
    if not reqs:
        return {}
    last = max(reqs, key=lambda e: int(e.get("seq") or 0))
    return dict(last.get("payload") or {})


def get_container(create=True):
    from azure.cosmos import CosmosClient, PartitionKey
    client = CosmosClient(ENDPOINT, credential=credential())
    if create:
        db = client.create_database_if_not_exists(DATABASE)
        container = db.create_container_if_not_exists(id=CONTAINER, partition_key=PartitionKey(path=PARTITION_KEY))
    else:
        container = client.get_database_client(DATABASE).get_container_client(CONTAINER)
    return container


def load(events):
    container = get_container(create=True)
    n = 0
    for e in events:
        container.upsert_item(e)
        n += 1
        if n % 100 == 0:
            print(f"  {n}/{len(events)} events written", flush=True)
    return n


def replay(out_path="records_view.json"):
    """Fold every event into a current-state record view (the CQRS read model, rebuilt from scratch)."""
    container = get_container(create=False)
    view, counts = {}, {}
    # No ORDER BY in the query: a multi-property ORDER BY needs a composite index on the container. The event
    # store is small (two events per object at this stage), so read everything and sort client-side - the fold
    # below only needs events in (objectId, seq) order, which is exactly what sorted() gives.
    events = list(container.query_items("SELECT * FROM c", enable_cross_partition_query=True))
    events.sort(key=lambda e: (str(e.get("objectId")), int(e.get("seq") or 0)))
    for e in events:
        counts[e["type"]] = counts.get(e["type"], 0) + 1
        oid = e["objectId"]
        rec = view.setdefault(oid, {"objectId": oid, "status": "REGISTERED", "rights_status": "NOT_CLEARED", "events": 0})
        rec["events"] += 1
        t = e["type"]
        p = e.get("payload", {})
        if t == "ObjectRegistered":
            rec.update({"inventory": p.get("inventory"), "museum": p.get("museum"), "source_museum": p.get("source_museum"),
                        "source": p.get("source"), "isSynthetic": p.get("isSynthetic"), "isStandIn": p.get("isStandIn")})
        elif t == "MetadataImported":
            rec.update({"record": p.get("record"), "scope": p.get("scope"), "screen_flags": p.get("screen_flags"),
                        "provenance_watch": p.get("provenance_watch"), "status": "IMPORTED",
                        "source_museum": p.get("source_museum"), "source_record": p.get("source_record")})
        elif t == "MetadataProposed":
            rec.setdefault("proposals", []).append({"seq": e.get("seq"), "ts": e.get("ts"), **p}); rec["status"] = "PROPOSED"
        elif t == "RecordValidated":
            rec.update({"validated_by": e.get("actor"), "validated_at": e.get("ts"), "status": "VALIDATED"})
        elif t == "AssistantsCompleted":        # 5 Oct: what eval/score_discovery.py reads (timings, what ran)
            rec["assistants"] = {"ts": e.get("ts"), "seq": e.get("seq"), **p}
        elif t == "ProvenanceAssessed":         # 5 Oct: Trace's chain for the scorer and the summary
            rec["provenance_chain"] = p.get("chain") or []
            rec["provenance"] = {"seq": e.get("seq"), "ts": e.get("ts"), "grade": p.get("grade"), "gaps": p.get("gaps"), "watch": p.get("watch"),
                                 "external_status": p.get("external_status"), "national_match": p.get("national_match"), "unverified_externally": p.get("unverified_externally")}
            if not p.get("unverified_externally"):
                rec.pop("provenance_deferred", None)
        elif t == "ProvenanceDeferred":
            rec["provenance_deferred"] = {"seq": e.get("seq"), "ts": e.get("ts"), **p}
        elif t == "ProvenanceReviewed":
            rec["provenance_reviewed"] = {"seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor"), **p}
        elif t == "Withdrawn":
            rec.update({"status": "WITHDRAWN", "withdrawn_at": e.get("ts"), "withdrawn_reason": p.get("reason")})
        elif t == "RightsSeeded":
            rec.update({"rights": p, "rights_hint": p.get("rights_hint")})   # the DATA's suggestion; rights_status stays NOT_CLEARED
        elif t == "RightsDetermined":
            rec.update({"rights_status": p.get("rights_status"), "rights": p})
        elif t == "Published":
            rec.update({"status": "PUBLISHED", "published_at": e.get("ts")})
        elif t in ("RightsRevoked", "Unpublished"):
            rec.update({"status": "WITHDRAWN", "withdrawn_at": e.get("ts"), "withdrawn_reason": p.get("reason")})
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(list(view.values()), f, ensure_ascii=False, indent=1)
    total = sum(counts.values())
    print(f"events read: {total}  by type: {counts}")
    print(f"objects in the rebuilt view: {len(view)}  -> written to {out_path}")
    registered = counts.get("ObjectRegistered", 0)
    print("CHECK event count equals record count:", "OK" if registered == len(view) else "MISMATCH")
    return view


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sheet", default="curation_sheet_prescreened_v2.csv")
    ap.add_argument("--records", default="joconde_candidates_500.json")
    ap.add_argument("--fixtures", default="fixtures_template.json")
    ap.add_argument("--dry-run", action="store_true", help="write events.jsonl locally; do not touch Azure")
    ap.add_argument("--replay", action="store_true", help="rebuild the record view from the event store and check counts")
    args = ap.parse_args()

    if args.replay:
        replay()
        return

    sheet = read_sheet(args.sheet)
    records = read_records(args.records)
    fixtures = read_fixtures(args.fixtures) if os.path.exists(args.fixtures) else []
    events, report = build_events(sheet, records, fixtures)
    print(json.dumps({k: v for k, v in report.items() if k != "provenance_watch"}, indent=1, ensure_ascii=False))
    if report["provenance_watch"]:
        print(f"\nPROVENANCE WATCH — {len(report['provenance_watch'])} record(s) whose history text a human must read before publication:")
        for h in report["provenance_watch"]:
            print(f"  {h['ref']}  {str(h['title'])[:60]}  hits={h['hits']}")
        with open("provenance_watch.json", "w", encoding="utf-8") as f:
            json.dump(report["provenance_watch"], f, ensure_ascii=False, indent=1)
    if report["missing_in_json"]:
        print(f"\nWARNING: {report['missing_in_json']} kept ref(s) are not in {args.records} — check you are using the JSON from the same curation run as the sheet.")
    print(f"\n{len(events)} events for {report['kept'] + report['fixtures']} objects")
    if args.dry_run:
        with open("events.jsonl", "w", encoding="utf-8") as f:
            for e in events:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
        print("dry run: events.jsonl written, nothing sent to Azure")
        return
    n = load(events)
    print(f"done: {n} events upserted into {DATABASE}/{CONTAINER} at {ENDPOINT}")
    print("next: python load_events.py --replay")


if __name__ == "__main__":
    main()
