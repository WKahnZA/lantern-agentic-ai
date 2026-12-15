"""func-saga-museum-demo-frc - the publishing sequence (tracker E-06, ADR-004) + the D-07 health endpoint.

The ONLY writer of `Published` and `Unpublished`. A Durable Functions orchestration per object, started by a timer that scans the
event store for objects whose state asks for something (publishing.decide): publish · republish · withdraw. Each step is an
activity with retries; if the public copy is written but the event cannot be, the copy is removed again (compensation) - there is
never a public document without a Published event, and never a Published event without a document.

    timer  (every PUBLISH_POLL_SECONDS, default 30)  -> scan -> start one orchestration per object with work to do
           v0.1.15: the scan also reads the PUBLIC index's ids (pages of 1,000) and adds a refill for every work the ledger holds
           public whose copy is missing - practical information first; a failed read changes nothing (publishing.plan_pass)
           v0.1.17 (unit 44): and a REWRITE for every public copy written under older rules (publishing.PUBLIC_TEXT_RULES, or an older
           DOC_SCHEMA) - oldest first, at most PUBLISH_REWRITES_PER_SCAN a pass (default 10), after the fresh decisions and the refills
    orchestration publish_orchestrator(ref | {ref, refill}):
        decide            (activity: read the object's events, publishing.decide; a refill asks decide(copy_missing=True))
        publish/republish : project_public (embed + upsert into the PUBLIC index, identity id-saga)
                            -> write_event Published   [on failure: remove_public, then raise]
        withdraw          : remove_public -> write_event Unpublished
        notify            (log line; Teams/email in the target state)
    GET /api/health      (anonymous)        GET /api/publish/status?ref=…  (function key) -> publishing.decide for one object
    POST /api/publish/run?ref=…  (function key)   -> start the orchestration for one object now (the demo's "publish now")

Settings (app settings on the Function App; infra/deploy-saga.ps1 sets them):
    AZURE_CLIENT_ID                 id-saga's client id (user-assigned identity attached to the app)
    COSMOS_ENDPOINT                 https://cosmos-museum-demo-frc.documents.azure.com:443/
    SEARCH_PUBLIC_ENDPOINT          https://srch-museum-public-frc.search.windows.net
    AZURE_OPENAI_ENDPOINT           https://aif-museum-demo.openai.azure.com/
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT text-embedding-3-large
    PUBLISH_POLL_SECONDS            30
    PUBLISH_REWRITES_PER_SCAN       10   (v0.1.17: old copies rewritten a pass; 0 pauses; at most 20; absent = 10)

Unit 43 (20 Oct 2026) - the event archive (event_archive.py; docs/bcdr.md). Two more functions, archive_events (the Cosmos DB change
feed of `events`) and archive_check (daily), register ONLY when EVENT_ARCHIVE_ENABLED=1. The production templates set it with the rest
(infra/bicep/main.bicep, eventArchive); the demo's Function app has none of these settings, so it never runs them:
    EVENT_ARCHIVE_ENABLED           1
    ARCHIVE_COSMOS__accountEndpoint the event store's endpoint (the trigger's identity-based connection)
    ARCHIVE_COSMOS__credential      managedidentity
    ARCHIVE_COSMOS__clientId        id-archiver's client id (also ARCHIVER_CLIENT_ID: the blob writes and the daily check)
    ARCHIVE_BLOB_ENDPOINT           the backup account's blob endpoint (recovery region)
    ARCHIVE_CONTAINER               event-archive
    ARCHIVE_CHECK_SCHEDULE          0 30 2 * * *   (02:30 UTC; the check reads the previous UTC day)
"""
import datetime, json, logging, os, socket, time

import azure.functions as func
import azure.durable_functions as df

import event_archive
import publishing
from publishing import SAGA_ACTOR, SAGA_VERSION

app = df.DFApp(http_auth_level=func.AuthLevel.FUNCTION)

COSMOS_ENDPOINT = os.environ.get("COSMOS_ENDPOINT", "https://cosmos-museum-demo-frc.documents.azure.com:443/")
COSMOS_DATABASE = os.environ.get("COSMOS_DATABASE", "museum")
COSMOS_CONTAINER = os.environ.get("COSMOS_CONTAINER", "events")
SEARCH_PUBLIC_ENDPOINT = os.environ.get("SEARCH_PUBLIC_ENDPOINT", "https://srch-museum-public-frc.search.windows.net")
PUBLIC_INDEX = os.environ.get("SEARCH_PUBLIC_INDEX", "museum-public")
AOAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://aif-museum-demo.openai.azure.com/")
EMBED_DEPLOYMENT = os.environ.get("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-large")
API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21")
VECTOR_DIMS = 3072
POLL = int(os.environ.get("PUBLISH_POLL_SECONDS", "30"))
REWRITES = publishing.rewrites_per_scan(os.environ.get("PUBLISH_REWRITES_PER_SCAN"))   # v0.1.17: the rewrites' pace (publishing.REWRITES_PER_SCAN)
CLIENT_ID = os.environ.get("AZURE_CLIENT_ID")

_cred = _cosmos = _search = _aoai = None


def credential():
    global _cred
    if _cred is None:
        from azure.identity import DefaultAzureCredential
        _cred = DefaultAzureCredential(managed_identity_client_id=CLIENT_ID) if CLIENT_ID else DefaultAzureCredential()
    return _cred


def container():
    global _cosmos
    if _cosmos is None:
        from azure.cosmos import CosmosClient
        _cosmos = CosmosClient(COSMOS_ENDPOINT, credential=credential())
    return _cosmos.get_database_client(COSMOS_DATABASE).get_container_client(COSMOS_CONTAINER)


def search_client():
    global _search
    if _search is None:
        from azure.search.documents import SearchClient
        _search = SearchClient(SEARCH_PUBLIC_ENDPOINT, PUBLIC_INDEX, credential())
    return _search


def embed(text: str) -> list[float]:
    global _aoai
    if _aoai is None:
        from openai import AzureOpenAI
        from azure.identity import get_bearer_token_provider
        token = get_bearer_token_provider(credential(), "https://cognitiveservices.azure.com/.default")
        _aoai = AzureOpenAI(azure_endpoint=AOAI_ENDPOINT, azure_ad_token_provider=token, api_version=API_VERSION)
    resp = _aoai.embeddings.create(model=EMBED_DEPLOYMENT, input=[text[:8000]], dimensions=VECTOR_DIMS)
    return resp.data[0].embedding


from public_doc import record_to_doc   # the ONE schema (6 Oct 2026: the sequence's own copy had drifted - see public_doc.py)


def events_for(ref: str) -> list[dict]:
    c = container()
    evs = list(c.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": ref}], partition_key=ref))
    evs.sort(key=lambda e: int(e.get("seq") or 0))
    return evs


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def write_event(ref: str, etype: str, payload: dict) -> dict:
    """The sequence's own writer: Published / Unpublished / PublicationBlocked only - and the ONLY writer of the first two anywhere."""
    if etype not in ("Published", "Unpublished", "PublicationBlocked"):
        raise PermissionError(f"the publishing sequence may not write {etype}")
    c = container()
    rows = list(c.query_items("SELECT c.seq FROM c WHERE c.objectId = @o", parameters=[{"name": "@o", "value": ref}], partition_key=ref))
    seq = max([int(r.get("seq") or 0) for r in rows] + [0]) + 1
    ev = {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": etype, "ts": now_iso(), "actor": SAGA_ACTOR, "payload": payload,
          "writtenBy": SAGA_VERSION}
    c.create_item(ev)
    return ev


def log(event: str, ref: str | None, **kw):
    logging.info(json.dumps({"event": event, "component": "func-saga", "objectId": ref, **kw}, ensure_ascii=False, default=str))


# ----------------------------------------------------------------------------- the scan (what has work to do)
DECISION_TYPES = publishing.DECISION_TYPES
SAGA_TYPES = publishing.SAGA_TYPES         # the sequence's own words (defined once, in publishing.py, with the fold)


def public_ids() -> set[str]:
    """v0.1.15: the id of every document in the PUBLIC index - the id alone (no text, no vector), in pages of 1,000; a failed or short
    read raises (publishing.ids_from_pages)."""
    sc = search_client()

    def page(skip: int, top: int):
        res = sc.search(search_text="*", select=["id"], top=top, skip=skip, include_total_count=True)
        return [d["id"] for d in res], res.get_count()
    return publishing.ids_from_pages(page)


def info_refs() -> set[str]:
    """v0.1.15: the objects registered as practical information (record_type 'info') - read only in a pass that found a missing copy."""
    rows = list(container().query_items(
        "SELECT c.objectId, c.type, c.seq, c.payload.record_type FROM c WHERE ARRAY_CONTAINS(@t, c.type) AND IS_DEFINED(c.payload.record_type)",
        parameters=[{"name": "@t", "value": list(publishing.REGISTRATION_TYPES)}], enable_cross_partition_query=True))
    return publishing.info_refs_from(rows)


def scan_candidates() -> list[dict]:
    """Objects worth an orchestration - see publishing.fold_candidates (one query over the decision-bearing event types, folded in memory).
    v0.1.15: then the PUBLIC index's ids, once per pass - read AFTER the ledger, since a copy is written before its Published event."""
    c = container()
    rows = list(c.query_items("SELECT c.objectId, c.type, c.seq, c.ts, c.payload.doc_schema, c.writtenBy, c.payload.saga FROM c WHERE ARRAY_CONTAINS(@t, c.type)",   # v0.1.9: doc_schema on Published rows (absent = schema 1); v0.1.17: the writer (writtenBy, or the payload's saga)
                              parameters=[{"name": "@t", "value": list(DECISION_TYPES + SAGA_TYPES)}], enable_cross_partition_query=True))
    return publishing.plan_pass(rows, public_ids, info_refs, datetime.datetime.now(datetime.timezone.utc),   # a failed read changes nothing
                                lambda event, **kw: log(event, None, **kw))


_handled: set[str] = set()      # instance ids seen Completed - never asked again in this process (a restart costs one tick of status reads)
_inflight: dict[str, str] = {}  # v0.1.10: object -> the instance id last started for it in this process; a second run waits while the first runs


# ----------------------------------------------------------------------------- activities
@app.activity_trigger(input_name="ref")
def decide_activity(ref: str) -> dict:
    d = publishing.decide(events_for(ref))
    d["ref"] = ref
    log("PublishDecided", ref, action=d["action"], why=d["why"])
    return d


@app.activity_trigger(input_name="payload")
def decide_refill_activity(payload: dict) -> dict:
    # v0.1.15: the timer found no copy in the PUBLIC index - the same rule on the same events, told the copy is missing
    ref = payload["ref"]
    d = publishing.decide(events_for(ref), copy_missing=True)
    d["ref"] = ref
    log("PublishDecided", ref, action=d["action"], why=d["why"], refill=True)
    return d


@app.activity_trigger(input_name="payload")
def project_public_activity(payload: dict) -> dict:
    ref = payload["ref"]
    evs = events_for(ref)
    doc = publishing.public_document(ref, evs, record_to_doc)
    doc["contentVector"] = embed(doc["content"])
    res = search_client().merge_or_upload_documents([doc])
    if not all(r.succeeded for r in res):
        raise RuntimeError(f"PUBLIC upsert failed for {ref}: {[r.error_message for r in res if not r.succeeded]}")
    log("PublicCopyWritten", ref, doc_id=doc["id"], corpus_version=doc["corpus_version"])
    return {"doc_id": doc["id"], "corpus_version": doc["corpus_version"], "rights_status": doc["rights_status"]}


@app.activity_trigger(input_name="payload")
def remove_public_activity(payload: dict) -> dict:
    ref = payload["ref"]; doc_id = payload.get("doc_id") or publishing.safe_key(ref)
    try:
        res = search_client().delete_documents([{"id": doc_id}])
        ok = all(r.succeeded for r in res)
    except Exception as ex:                       # a document that is not there is already removed
        ok = "not found" in str(ex).lower()
        if not ok:
            raise
    log("PublicCopyRemoved", ref, doc_id=doc_id, ok=ok)
    return {"doc_id": doc_id, "removed": ok}


@app.activity_trigger(input_name="payload")
def write_event_activity(payload: dict) -> dict:
    ev = write_event(payload["ref"], payload["type"], payload["payload"])
    log("SagaEventWritten", payload["ref"], type=ev["type"], seq=ev["seq"], id=ev["id"])
    return {"id": ev["id"], "seq": ev["seq"], "ts": ev["ts"]}


@app.activity_trigger(input_name="payload")
def compensation_note_activity(payload: dict) -> str:
    # v0.1.10: the compensation path says so before it removes the copy - PublicCopyRemoved is logged by planned withdrawals too, so the
    # publication alert could not tell them apart (ADR-004, found 12 Oct night); infra/alerts.ps1 can match PublishCompensated instead
    log("PublishCompensated", payload.get("ref"), doc_id=payload.get("doc_id"), instance=payload.get("instance"))
    return "ok"


@app.activity_trigger(input_name="payload")
def notify_activity(payload: dict) -> str:
    # target state: a Teams message to the collections channel / an email to the rights officer; the demo logs the line the board reads
    log("PublishNotified", payload.get("ref"), action=payload.get("action"), seconds=payload.get("seconds"))
    return "ok"


# ----------------------------------------------------------------------------- the orchestration (the state machine, ADR-004)
@app.orchestration_trigger(context_name="context")
def publish_orchestrator(context: df.DurableOrchestrationContext):
    inp = context.get_input()
    ref = inp if isinstance(inp, str) else inp["ref"]                 # v0.1.10: {ref, round} after a re-decision; a plain ref from the timer and the route
    rounds = 0 if isinstance(inp, str) else int(inp.get("round") or 0)
    refill = not isinstance(inp, str) and bool(inp.get("refill"))      # v0.1.15: {ref, refill} from the timer - the copy is missing from the index
    t0 = context.current_utc_datetime.isoformat()
    retry = df.RetryOptions(first_retry_interval_in_milliseconds=5000, max_number_of_attempts=3)
    if refill:
        decision = yield context.call_activity_with_retry("decide_refill_activity", retry, {"ref": ref})
    else:
        decision = yield context.call_activity_with_retry("decide_activity", retry, ref)
    action = decision["action"]
    if action in ("publish", "republish"):
        copy = yield context.call_activity_with_retry("project_public_activity", retry, {"ref": ref})
        try:
            ev = yield context.call_activity_with_retry("write_event_activity", retry,
                    {"ref": ref, "type": "Published", "payload": publishing.published_payload(ref, decision, {"id": copy["doc_id"], "corpus_version": copy["corpus_version"], "rights_status": copy["rights_status"]}, context.instance_id, t0)})
        except Exception:
            # compensation: the public copy must not outlive a failed Published event
            yield context.call_activity("compensation_note_activity", {"ref": ref, "doc_id": copy["doc_id"], "instance": context.instance_id})
            yield context.call_activity_with_retry("remove_public_activity", retry, {"ref": ref, "doc_id": copy["doc_id"]})
            raise
    elif action == "withdraw":
        removed = yield context.call_activity_with_retry("remove_public_activity", retry, {"ref": ref})
        ev = yield context.call_activity_with_retry("write_event_activity", retry,
                {"ref": ref, "type": "Unpublished", "payload": publishing.unpublished_payload(ref, decision, removed["doc_id"], context.instance_id, t0)})
    else:
        # v0.1.6: the sequence answers a decision it will not act on, so the object leaves the candidate list until a newer decision
        if not decision.get("ready"):
            yield context.call_activity_with_retry("write_event_activity", retry,
                    {"ref": ref, "type": "PublicationBlocked", "payload": publishing.blocked_payload(ref, decision, context.instance_id, t0)})
        return {"ref": ref, "action": "nothing", "why": decision["why"]}
    seconds = (context.current_utc_datetime - datetime.datetime.fromisoformat(t0)).total_seconds()
    yield context.call_activity("notify_activity", {"ref": ref, "action": action, "seconds": seconds})
    # v0.1.10 (12 Oct night, found writing ADR-004): a decision that lands WHILE this run is in flight is older than the event this run
    # has just written, so the timer would never offer the object again - e.g. a rights block during a publication left the copy public
    # against the rule. So the run reads the decision once more after acting; if there is still something to do, it runs again under the
    # same instance id (at most two more rounds - a ledger that keeps changing waits for the next tick instead of looping).
    after = yield context.call_activity_with_retry("decide_activity", retry, ref)
    if after["action"] != "nothing" and rounds < 2:
        context.continue_as_new({"ref": ref, "round": rounds + 1})          # the documented form: schedule it, then end this generation
        return None
    return {"ref": ref, "action": action, "event": ev, "seconds": seconds}


# ----------------------------------------------------------------------------- triggers
@app.timer_trigger(schedule="*/30 * * * * *", arg_name="timer", run_on_startup=False, use_monitor=False)
@app.durable_client_input(client_name="client")
async def publish_scan(timer: func.TimerRequest, client: df.DurableOrchestrationClient):
    """Every 30 s (a literal in the schedule above - not a setting): one orchestration per object with a decision newer than the sequence's last word on it;
    v0.1.15: and one refill per public work whose copy the PUBLIC index has lost (after the fresh decisions, practical information first).
    The Cosmos change feed is the production trigger (ADR-003); the poll keeps the demo free of lease containers and
    bounds the withdrawal time at the poll interval (measurement M8: ≤ 60 s)."""
    try:
        cands = scan_candidates()
    except Exception as ex:
        log("PublishScanFailed", None, error=f"{type(ex).__name__}: {str(ex)[:200]}"); return
    started = 0; rewrites = 0
    for c in cands:                                    # v0.1.6: the window of 20 counts STARTS, not candidates; handled ones cost nothing
        if started >= 20: break
        if c.get("rewrite") and rewrites >= REWRITES:  # v0.1.17: rewrites are paced - at most REWRITES a pass, the rest wait for the next
            continue
        iid, start_input = publishing.start_spec(c)    # v0.1.15: pub-<ref>-<seq>, or pub-<ref>-<seq>-refill and {ref, refill} for a missing copy
        if iid in _handled: continue
        prev = _inflight.get(c["ref"])
        if prev and prev != iid:                       # v0.1.10: never two runs on one object - the newer decision waits a tick
            pst = await client.get_status(prev)
            if pst and pst.runtime_status in (df.OrchestrationRuntimeStatus.Running, df.OrchestrationRuntimeStatus.Pending, df.OrchestrationRuntimeStatus.ContinuedAsNew):
                continue
        status = await client.get_status(iid)
        if status and status.runtime_status == df.OrchestrationRuntimeStatus.Completed:
            _handled.add(iid); continue                # this decision has been answered
        if status and status.runtime_status in (df.OrchestrationRuntimeStatus.Running, df.OrchestrationRuntimeStatus.Pending, df.OrchestrationRuntimeStatus.ContinuedAsNew):
            continue                                   # in progress
        await client.start_new("publish_orchestrator", iid, start_input)
        _inflight[c["ref"]] = iid
        log("PublishStarted", c["ref"], instance=iid, **({"rewrite": True} if c.get("rewrite") else {})); started += 1
        if c.get("rewrite"):
            rewrites += 1


@app.route(route="publish/run", methods=["POST"])
@app.durable_client_input(client_name="client")
async def publish_run(req: func.HttpRequest, client: df.DurableOrchestrationClient) -> func.HttpResponse:
    ref = req.params.get("ref")
    if not ref:
        return func.HttpResponse("ref required", status_code=400)
    # v0.1.2 (5 Oct): the same deterministic instance id as the timer - pub-<ref>-<latest decision seq> - so a manual start can never run
    # beside the timer's and write a second Published for one decision; if that instance is already running or done, say so and do nothing.
    evs = events_for(ref)
    seq = max([int(e.get("seq") or 0) for e in evs if e.get("type") in DECISION_TYPES] or [0])
    iid = f"pub-{ref}-{seq}".replace("/", "_")
    status = await client.get_status(iid)
    if status and status.runtime_status in (df.OrchestrationRuntimeStatus.Running, df.OrchestrationRuntimeStatus.Pending):
        return func.HttpResponse(json.dumps({"ref": ref, "instance": iid, "status": "already running"}), mimetype="application/json", status_code=202)
    if status and status.runtime_status == df.OrchestrationRuntimeStatus.Completed:
        return func.HttpResponse(json.dumps({"ref": ref, "instance": iid, "status": "already done for this decision - make a new decision to run again"}), mimetype="application/json", status_code=200)
    await client.start_new("publish_orchestrator", iid, ref)
    log("PublishStarted", ref, instance=iid, by="http")
    return client.create_check_status_response(req, iid)


@app.route(route="publish/status", methods=["GET"])
def publish_status(req: func.HttpRequest) -> func.HttpResponse:
    ref = req.params.get("ref")
    if not ref:
        return func.HttpResponse("ref required", status_code=400)
    d = publishing.decide(events_for(ref))
    return func.HttpResponse(json.dumps({"ref": ref, **d}, ensure_ascii=False, default=str), mimetype="application/json")


@app.route(route="health", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def health(req: func.HttpRequest) -> func.HttpResponse:
    body = {"status": "ok", "component": "func-saga-museum-demo-frc", "version": SAGA_VERSION, "host": socket.gethostname(),
            "utc": now_iso(), "identity": f"user-assigned via AZURE_CLIENT_ID {CLIENT_ID[:8]}…" if CLIENT_ID else "AZURE_CLIENT_ID not set",
            "poll_seconds": POLL, "public_index": f"{SEARCH_PUBLIC_ENDPOINT}/{PUBLIC_INDEX}",
            "public_text_rules": publishing.PUBLIC_TEXT_RULES, "rewrites_per_scan": REWRITES}   # v0.1.17
    return func.HttpResponse(json.dumps(body), status_code=200, mimetype="application/json")


# ----------------------------------------------------------------------------- the event archive (production only)
ARCHIVE_LEASES = "leases"


def _archiver_credential():
    from azure.identity import DefaultAzureCredential
    cid = os.environ.get("ARCHIVER_CLIENT_ID")
    return DefaultAzureCredential(managed_identity_client_id=cid) if cid else DefaultAzureCredential()


def archive_store() -> "event_archive.BlobArchive":
    from azure.storage.blob import BlobServiceClient
    svc = BlobServiceClient(account_url=os.environ["ARCHIVE_BLOB_ENDPOINT"], credential=_archiver_credential())
    return event_archive.BlobArchive(svc.get_container_client(os.environ.get("ARCHIVE_CONTAINER", "event-archive")))


def archive_query(start: int, end: int) -> list[dict]:
    """The events written to the store in [start, end) by _ts - read with the archiver's identity (read-only on `events`)."""
    from azure.cosmos import CosmosClient
    c = CosmosClient(os.environ["ARCHIVE_COSMOS__accountEndpoint"], credential=_archiver_credential())
    cont = c.get_database_client(COSMOS_DATABASE).get_container_client(COSMOS_CONTAINER)
    return list(cont.query_items(event_archive.QUERY, parameters=[{"name": "@start", "value": start}, {"name": "@end", "value": end}],
                                 enable_cross_partition_query=True))


if event_archive.enabled():
    @app.cosmos_db_trigger(arg_name="docs", connection="ARCHIVE_COSMOS", database_name=COSMOS_DATABASE, container_name=COSMOS_CONTAINER,
                           lease_container_name=ARCHIVE_LEASES, create_lease_container_if_not_exists=False, start_from_beginning=True)
    @app.retry(strategy="fixed_delay", max_retry_count="-1", delay_interval="00:00:30")
    def archive_events(docs: func.DocumentList) -> None:
        """Every batch of the change feed into the write-once archive. A failure raises: the retry policy runs the batch again, without
        limit, so the lease never moves past an event that is not archived (a retry may duplicate lines; the check counts unique ids)."""
        batch = [d.to_dict() if hasattr(d, "to_dict") else dict(d) for d in docs]
        try:
            r = event_archive.archive_batch(batch, archive_store())
        except Exception as ex:
            log("EventArchiveFailed", None, count=len(batch), error=f"{type(ex).__name__}: {str(ex)[:200]}")
            raise
        log("EventArchived", None, **r)

    @app.timer_trigger(schedule=os.environ.get("ARCHIVE_CHECK_SCHEDULE") or "0 30 2 * * *", arg_name="timer", run_on_startup=False, use_monitor=True)
    def archive_check(timer: func.TimerRequest) -> None:
        """Daily: the previous UTC day's events, store against archive (unique ids). A check that cannot run reports result=fail."""
        day = event_archive.previous_day()
        try:
            r = event_archive.check_day(day, archive_query, archive_store().read)
        except Exception as ex:
            log("EventArchiveCheck", None, day=day.isoformat(), result="fail", error=f"{type(ex).__name__}: {str(ex)[:200]}")
            return
        log("EventArchiveCheck", None, **r)
