"""project_research.py - Lantern (sample museum: MNAR) - tracker D-04

The PROJECTION from the event store (Cosmos DB, write side) into the RESEARCH search index (read side), with
embeddings - the CQRS read model kept in step with the log (ADR-003). Version 1 is a script with two modes:

    python project_research.py --all            # fold every object's events -> one document each -> embed -> upsert (513 docs)
    python project_research.py --watch          # poll the Cosmos change feed every 20 s; project whatever changed
    python project_research.py --ref 00000151   # one object (handy after an agent writes a MetadataProposed event)
    python project_research.py --dry-run --all  # build the documents, no embeddings, no upload; writes projection_preview.jsonl
    python project_research.py --show 00000151  # what the research index holds for one object + a vector-search proof

The change-feed *function* (Azure Functions / Container Apps job on a timer) is the M2 deliverable; it will import
project_object() from this file unchanged - the logic lives here once.

Only the RESEARCH index is written here. The PUBLIC index is written by the publish saga alone (M3) - never by this
script - which is what keeps "museum-public 0 documents" true until the museum decides.

Runs on the dev box (Cosmos DB is private). Needs:  pip install openai azure-search-documents azure-cosmos azure-identity
Roles: Search Index Data Contributor on srch-museum-researcher-frc; Cognitive Services OpenAI User on the Foundry resource.
Settings (environment variables, defaults in brackets):
    AZURE_OPENAI_ENDPOINT               [https://aif-museum-demo.openai.azure.com/]  <- verify in the Foundry portal
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT   [text-embedding-3-large]
    SEARCH_RESEARCH_ENDPOINT            [https://srch-museum-researcher-frc.search.windows.net]
"""
import argparse, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from load_events import get_container, credential
from create_indexes import record_to_doc, RESEARCH_ENDPOINT, RESEARCH_INDEX, VECTOR_DIMS

AOAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://aif-museum-demo.openai.azure.com/")
EMBED_DEPLOYMENT = os.environ.get("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-large")
API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21")
CORPUS_VERSION = "m1-2026-09"
EMBED_BATCH = 16
MAX_EMBED_CHARS = 8000


# ---------------------------------------------------------------- fold: events of ONE object -> current state
def fold(events):
    """Same fold as load_events.replay(), for one object. Returns the current-state dict or None."""
    events = sorted(events, key=lambda e: int(e.get("seq") or 0))
    state = None
    for e in events:
        p, t = e.get("payload", {}), e.get("type")
        if state is None:
            state = {"objectId": e["objectId"], "status": "REGISTERED", "rights_status": "NOT_CLEARED", "isSynthetic": p.get("isSynthetic")}
        if t == "ObjectRegistered":
            state.update({"isSynthetic": p.get("isSynthetic"), "source_museum": p.get("source_museum")})
        elif t == "MetadataImported":
            state.update({"record": p.get("record"), "scope": p.get("scope"), "status": "IMPORTED",
                          "source_museum": p.get("source_museum"), "source_record": p.get("source_record")})
        elif t == "MetadataProposed":
            state.setdefault("proposals", []).append(p); state["status"] = "PROPOSED"
        elif t == "RecordValidated":
            state.update({"status": "VALIDATED", "validated_record": p.get("record")})
        elif t == "RightsSeeded":
            state["rights_hint"] = p.get("rights_hint")
        elif t == "RightsDetermined":
            state["rights_status"] = p.get("rights_status") or state["rights_status"]
        elif t == "Published":
            state["status"] = "PUBLISHED"
        elif t in ("RightsRevoked", "Unpublished"):
            state["status"] = "WITHDRAWN"
    return state


def state_to_doc(state):
    rec = state.get("validated_record") or state.get("record")
    if not rec:
        return None
    synthetic = bool(state.get("isSynthetic"))
    doc = record_to_doc(rec, state.get("scope") or ("RESEARCH-ONLY" if synthetic else "PUBLIC"), synthetic, CORPUS_VERSION)
    doc["rights_status"] = state.get("rights_status") or "NOT_CLEARED"
    # the newest proposal's description enriches the searchable text - marked as a proposal, never as fact
    if state.get("proposals"):
        latest = state["proposals"][-1]
        desc = ((latest.get("proposal") or {}).get("description") or {}).get("value")
        if desc:
            doc["content"] += f" · [proposition {latest.get('proposedBy', 'agent')} - non validée] {desc}"
    return doc


# ---------------------------------------------------------------- embeddings
_client = None


def embed_client():
    global _client
    if _client is None:
        from openai import AzureOpenAI
        from azure.identity import get_bearer_token_provider
        token = get_bearer_token_provider(credential(), "https://cognitiveservices.azure.com/.default")
        _client = AzureOpenAI(azure_endpoint=AOAI_ENDPOINT, azure_ad_token_provider=token, api_version=API_VERSION)
    return _client


def embed(texts):
    out = []
    client = embed_client()
    for i in range(0, len(texts), EMBED_BATCH):
        batch = [t[:MAX_EMBED_CHARS] for t in texts[i:i + EMBED_BATCH]]
        resp = client.embeddings.create(model=EMBED_DEPLOYMENT, input=batch, dimensions=VECTOR_DIMS)
        out.extend([d.embedding for d in sorted(resp.data, key=lambda d: d.index)])
    return out


# ---------------------------------------------------------------- search upload
def search_client():
    from azure.search.documents import SearchClient
    return SearchClient(RESEARCH_ENDPOINT, RESEARCH_INDEX, credential())


def project_docs(docs, dry_run=False):
    if not docs:
        return 0
    if dry_run:
        with open("projection_preview.jsonl", "a", encoding="utf-8") as f:
            for d in docs:
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
        return len(docs)
    vectors = embed([d["content"] for d in docs])
    for d, v in zip(docs, vectors):
        d["contentVector"] = v
    sc = search_client()
    n = 0
    for i in range(0, len(docs), 100):
        results = sc.merge_or_upload_documents(docs[i:i + 100])
        n += sum(1 for r in results if r.succeeded)
        failed = [r.key for r in results if not r.succeeded]
        if failed:
            print("  FAILED:", failed[:10])
    return n


def events_for(container, object_id):
    return list(container.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": object_id}],
                                      partition_key=object_id))


def project_object(container, object_id, dry_run=False):
    state = fold(events_for(container, object_id))
    doc = state_to_doc(state) if state else None
    return project_docs([doc], dry_run) if doc else 0


# ---------------------------------------------------------------- modes
def run_all(container, dry_run):
    by_obj = {}
    for e in container.query_items("SELECT * FROM c", enable_cross_partition_query=True):
        by_obj.setdefault(e["objectId"], []).append(e)
    docs = [d for d in (state_to_doc(fold(evs)) for evs in by_obj.values()) if d]
    print(f"{len(by_obj)} objects folded -> {len(docs)} documents{' (dry run)' if dry_run else ' -> embedding + upload'}")
    t0 = time.time()
    n = project_docs(docs, dry_run)
    print(f"projected {n} documents into {RESEARCH_INDEX} in {time.time() - t0:.0f}s")
    return n


def run_watch(container, interval=20, dry_run=False):
    """Poll the log for anything written after start (server timestamp _ts) and project those objects.
    v1 polls; the M2 Azure Function uses the Cosmos DB change-feed trigger and calls project_object() unchanged."""
    since = int(time.time()) - 5
    print(f"watching {container.id} every {interval}s - write an event (e.g. run folio_core.py) and its object is re-projected into {RESEARCH_INDEX} within a minute. Ctrl+C to stop.")
    while True:
        rows = list(container.query_items("SELECT c.objectId, c._ts FROM c WHERE c._ts > @since",
                                          parameters=[{"name": "@since", "value": since}], enable_cross_partition_query=True))
        if rows:
            since = max(r["_ts"] for r in rows)
            changed = sorted({r["objectId"] for r in rows})
            t0 = time.time()
            n = sum(project_object(container, oid, dry_run) for oid in changed)
            print(f"{time.strftime('%H:%M:%S')}  {len(changed)} object(s) changed -> {n} document(s) projected in {time.time() - t0:.1f}s: {changed[:5]}")
        time.sleep(interval)


def show(object_id):
    """Print what the RESEARCH index holds for one object, then prove its vector is there and works:
    the vector field is deliberately not retrievable (it is searched, never returned), so the proof is a pure
    vector query with the object's own text - the object itself must come back as the nearest neighbour."""
    from azure.search.documents.models import VectorizedQuery
    sc = search_client()
    key = object_id.replace("/", "_")
    d = sc.get_document(key=key, selected_fields=["objectId", "title", "rights_status", "scope", "corpus_version", "content"])
    print(json.dumps({k: d.get(k) for k in ("objectId", "title", "rights_status", "scope", "corpus_version")}, ensure_ascii=False, indent=1))
    print("content (tail):", (d.get("content") or "")[-300:])
    vec = embed([d.get("content") or d.get("title") or object_id])[0]
    hits = list(sc.search(search_text=None, vector_queries=[VectorizedQuery(vector=vec, k_nearest_neighbors=3, fields="contentVector")],
                          select=["objectId", "title"], top=3))
    print("vector search, nearest 3:")
    for h in hits:
        print(f"  {h['@search.score']:.4f}  {h['objectId']}  {h['title'][:60]}")
    ok = bool(hits) and hits[0]["objectId"] == object_id
    print(f"CHECK vector present and searchable ({VECTOR_DIMS} dims): {'OK' if ok else 'NOT the top hit - run --ref ' + object_id}")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--all", action="store_true")
    g.add_argument("--watch", action="store_true")
    g.add_argument("--ref")
    g.add_argument("--show", help="print the RESEARCH index document for one objectId (no write)")
    ap.add_argument("--dry-run", action="store_true", help="build documents only; no embeddings, no upload")
    ap.add_argument("--interval", type=int, default=20)
    args = ap.parse_args()
    if args.show:
        show(args.show)
        return
    container = get_container(create=False)
    if args.all:
        run_all(container, args.dry_run)
    elif args.ref:
        n = project_object(container, args.ref, args.dry_run)
        print(f"{args.ref}: {n} document projected")
    else:
        try:
            run_watch(container, args.interval, args.dry_run)
        except KeyboardInterrupt:
            print("\nstopped.")


if __name__ == "__main__":
    main()
