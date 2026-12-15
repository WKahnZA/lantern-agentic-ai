"""host.py - Lantern (sample museum: MNAR) - the agent host (tracker E-02)

The piece that makes "Save" automatic. It watches the event store for objects whose assistants have been REQUESTED but have not
yet answered, and runs the assistants on each: Folio (cataloguing proposal) → Loupe (the check, reads Folio's proposal against
the record) → Cachet (rights decision). Every result is one event with the assistant as actor; the host itself never writes a
decision - the allow-list below is the agent-side half of the rule "assistants propose, people decide".

    python src\\agents\\host.py --once <ref>          # run the assistants on one object now (the manual trigger, until the listener runs as a service)
    python src\\agents\\host.py --listen              # poll every 10 s; process every object with an open AssistantsRequested, people's own requests first (Ctrl+C to stop)
    python src\\agents\\host.py --listen --interval 5
    python src\\agents\\host.py --pending             # list what is waiting, write nothing

What counts as "waiting": the object's latest AssistantsRequested event is newer than its latest MetadataProposed (or there is
none). The host processes each object once per request; re-requesting (a new AssistantsRequested) runs the assistants again.

The order (v0.8.5, unit 46b): people's own requests first, then the bulk queue's (payload.via "bulk-queue", written by the
Workbench's bulk intake), each oldest request first. Before each bulk object the host looks again, reading only the requests
written since its last look, and serves any person's request first: a curator waits at most for the object in progress.

Allow-list (agent side): the host may write MetadataProposed, ProposalChecked, RightsDetermined (actor type "agent") and
AssistantsCompleted. It refuses to write RecordValidated, Published, ProvenanceReviewed or any person-only event - by code,
and the unit test in tests/test_host.py pins it. The Workbench's writer is the mirror image (never Published either).

Runs on the dev box (inside the VNet) or as the container app ca-agents-museum-demo-frc (infra/deploy-host.ps1, identity id-agents,
min replicas 1): Cosmos DB via DefaultAzureCredential; the model through the same client as folio_v0.py - through the gateway
when APIM_GATEWAY_URL is set, direct by identity otherwise (and as the fallback when the gateway call fails).
Never run two listeners at once (dev box + container): both would answer the same object.
"""
import argparse, asyncio, contextlib, datetime, json, os, sys, time, traceback   # contextlib: unit 24b

HERE = os.path.dirname(os.path.abspath(__file__))              # <repo>/src/agents
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO_ROOT, "data"))
from load_events import get_container, now_iso, latest_request   # noqa: E402
import folio_tools as tools                                        # noqa: E402  (E-03: shared date/author reading for Loupe)
try:                                                               # v0.7.4: request traces - off unless the connection string is set
    import app_telemetry as telemetry                              # noqa: E402
except ImportError:                                                # an image without the module runs exactly as v0.7.3
    telemetry = None

HOST_ID = "agent-host"
HOST_VERSION = "host-v0.8.8-2026-10-22"     # v0.8.8 (22 Oct 2026, unit 52e - after 24d's v0.8.7): the image carries Trace v1.2.2 - a deposit and a restitution say which side the holder is on (received_on_deposit or deposited, returned or received_back), from the quote's own words; the prompt v1.2.2. The host's lines are unchanged; TRACE_MODEL stays off until Alex's re-measure.
# v0.8.7 line kept: HOST_VERSION = "host-v0.8.7-2026-10-22"     # v0.8.7 (22 Oct 2026, unit 24d - F-01 after 24c: the guide's model calls went without the trace header; the same for the host's model clients built the same way): the image carries app telemetry v1.2.2 and Trace's model step with the run's span handed to its model call (read on the worker's thread, set inside the coroutine that calls the model) and the header hook on its model client's own HTTP client - per request where it has none - so Trace's calls through the gateway join the run's trace once TRACE_MODEL is on (F-14). Nothing else changes; TRACE_MODEL stays off.
# v0.8.6 line kept: HOST_VERSION = "host-v0.8.6-2026-10-22"     # v0.8.6 (22 Oct 2026, unit 52d - after 46b's v0.8.5): the image carries Trace v1.2.1 - rule 1 keeps a holder written with a leading article as the quote writes it (« le musée du Louvre » against « au musée du Louvre »: 8 of the 9 holder drops of 52c's re-measure), counted in the reading (holder_article_dropped); the prompt v1.2.1. Nothing else changes; TRACE_MODEL stays off until Alex's re-measure.
# v0.8.5 line kept: HOST_VERSION = "host-v0.8.5-2026-10-22"     # v0.8.5 (22 Oct 2026, unit 46b - Alex 14:04, on whether a curator's own "ask the assistants" goes ahead of the queued bulk proposals: "it probably should"): the listener serves people first. Each poll orders the waiting objects in two lanes, people's own requests (every AssistantsRequested not marked via "bulk-queue") then the bulk queue's, each oldest request first (no longer by reference); before each bulk object a light look reads only the requests written since (the store's _ts) and serves any person's request first, so a curator waits at most for the object in progress. The waiting line names the lanes when the bulk queue has objects (pending=N stays first: the alert reads it). The demonstration, which has no bulk queue, runs exactly as before.
# v0.8.4 line kept: HOST_VERSION = "host-v0.8.4-2026-10-22"     # v0.8.4 (22 Oct 2026, unit 52c - Trace v1.2; the judge of 22 Oct: 4 of the 26 links Trace kept had the wrong role, all in the MNR chains - "a seller given as the buyer, a deposit given as an ownership"): every link's role comes from a closed list and is checked against its quote's own words after the model (trace_model.check_link_role) - the quote's role, or none: « role not stated in the quote »; a ROLES line follows Trace's reading line (links checked, roles corrected, roles not stated). TRACE_MODEL stays off until Alex's re-measure.
# v0.8.3 line kept: HOST_VERSION = "host-v0.8.3-2026-10-21"     # v0.8.3 (21 Oct 2026, unit 57 - the production design, Alex 18:55: "C: production only"; the demo's behaviour is unchanged, every new setting unset there): Trace's Foundry agent route is back behind TRACE_AGENT_NAME (trace_agent.py v1.1: the agent first, then the gateway, then direct - unset, 52b's routes exactly; the image carries trace_agent.py again); with AGENT_DELETE_CONVERSATIONS on, Folio's and Trace's agent runs delete their conversation when the run ends; APIM_MODELS_URL, when set, is the gateway's models URL taken whole (the staff project's AI Gateway) for every model call the host makes - Loupe's judge, Trace and Folio on the gateway route.
# v0.8.2 line kept: HOST_VERSION = "host-v0.8.2-2026-10-21"     # v0.8.2 (21 Oct 2026; units 53b and 52b both took v0.8.2 and were merged as one): 48-16:51: the judge's lines read 9.62 s, 31.72 s and 62.08 s because its marks waited for Trace): the judge's marks are written as soon as the judge answers - the host waits for the judge (within its 45 s) right after Cachet and before Trace, then writes; Trace runs after. The judge's own time (its model call, model_s) is recorded apart from the time until its marks were written (seconds); the Judge line shows both. · and Trace begins with the origin (or an explicit first gap, "origin not documented") and also writes the chain in the standard written form, French and English; through the gateway only - no Foundry agent for Trace (Alex 13:23); Trace's worker thread keeps the run's request trace (F-14: one Trace run, one trace).
# v0.8.1 line kept: HOST_VERSION = "host-v0.8.1-2026-10-21"     # v0.8.1 (21 Oct 2026, unit 53 - Alex 11:54: "ok lets do it then it's a proper solution"; 13:23: Cachet's part dropped, every model call through the gateway): Loupe asks the F-15 judge about each field of a proposal after it is written - one switch, LOUPE_JUDGE, default off; 45 s; a judge "no" adds a flag, never removes one; an inscription read on the photograph is "cannot tell" (the judge cannot see it). Through the gateway's staff key, direct by identity as the fallback (model_route.py). Unit 52 takes v0.8.0.
# v0.8.0 line kept: HOST_VERSION = "host-v0.8.0-2026-10-21"     # v0.8.0 (21 Oct 2026, unit 52 - Trace v1.0): with TRACE_MODEL on, Trace reads the provenance texts with a model (trace_v0.research -> trace_model.py: links with their quotes, names to confirm, leads followed, where to look next; the code keeps only what a text holds; the rules decide; 90 s an object, else the rules' result as it is), through the Foundry agent when TRACE_AGENT_NAME is set, else the gateway; TRACE_MODEL off = v0.7.6 exactly. Deploy only on Alex's word.
# v0.7.6 line kept: HOST_VERSION = "host-v0.7.6-2026-10-16"     # v0.7.6 (16 Oct 2026 night, unit 24 - second builder): v0.7.5 (unit 14) + the request traces (U9, held as v0.7.4) re-merged - per assistant run its name, outcome, duration and Loupe's verdict, through src/agents/app_telemetry.py; off unless APPLICATIONINSIGHTS_CONNECTION_STRING is set. Deploy only on Alex's word.
# v0.7.5 line kept: HOST_VERSION = "host-v0.7.5-2026-10-16"     # v0.7.5 (unit 14; v0.7.4 is the held request traces, U9): Trace also consults the research sources added on the Workbench's Sources page - the host hands trace_sources the event store's `sources` container (SOURCES_CONTAINER, default "sources"); a register that cannot be read leaves the built-ins (Joconde) as before
# v0.7.4 line kept (the held U9 build): HOST_VERSION = "host-v0.7.4-2026-10-16"     # v0.7.4: request traces (decision 9i, option b; src/agents/app_telemetry.py) - per assistant run its name, outcome (ok, error, skipped), duration and Loupe's verdict, nothing else; OFF unless APPLICATIONINSIGHTS_CONNECTION_STRING is set (infra/app-telemetry.ps1), and the start-up line ends with the telemetry state · v0.7.3: Folio's route in the host's own lines - the start-up line asks folio_agent (FOLIO_AGENT_NAME, the 2.x agent by name, or the older FOLIO_AGENT_ID; it read only FOLIO_AGENT_ID and said 'direct call' while the agent ran), and each proposal's Folio line ends with the runtime its event carries (the live check reads it in the log - register-agents.ps1 -Runtime) · v0.7.2: AssistantsRequested {for: cachet} re-runs the rights rule alone (the depositor's consent recorded - E-23; Cachet v0.4 reads it from the record) · v0.7.1: Folio v0.6.0 - the registered Foundry agent when FOLIO_AGENT_ID is set (option B); the proposal event carries `runtime`; the start-up line says the route · v0.7.0: Cachet v1 licences - LicenceRequested answered by rule each tick (LicenceAssessed; open access issued), open licences revoked after a revocation · v0.6.3: a pending=N line per tick while something waits, pending=0 in the heartbeat (alerts.ps1 reads them) · v0.1.1: listener survives a store error, heartbeat, start-up line · v0.2: Folio v0.3 tools + a person's feedback; Loupe reads dates with folio_tools; Cachet re-decides unless a person has · v0.3: the photograph (Folio v0.4, off until FOLIO_READ_IMAGES=1); Loupe carries Folio's image flags as needs_attention · v0.3.1: any refusal of the picture message -> text only · v0.3.2: Folio v0.4.2, the picture message in the build's unified types (Message + Content) · v0.4: Folio v0.5 (every field from a source, the national catalogue, gap rows); Loupe passes declared gaps · v0.5: Trace after Cachet (OFF until TRACE_ENABLED=1) with the deferral schedule · v0.5.2: Folio v0.5.2 · v0.6: an AssistantsRequested {for: trace} (the curator's *Try the research again*) runs Trace alone; Trace searches the title alone · v0.6.1: Trace failing never takes the pass down (6 Oct: trace_v0.py missing from the image) · v0.6.2: the request's national_ref (a person's 'Use this record') reaches Folio
# v0.7.3 line kept: HOST_VERSION = "host-v0.7.3-2026-10-13"     # v0.7.3: Folio's route in the host's own lines - the start-up line asks folio_agent (FOLIO_AGENT_NAME, the 2.x agent by name, or the older FOLIO_AGENT_ID; it read only FOLIO_AGENT_ID and said 'direct call' while the agent ran), and each proposal's Folio line ends with the runtime its event carries (the live check reads it in the log - register-agents.ps1 -Runtime) · v0.7.2: AssistantsRequested {for: cachet} re-runs the rights rule alone (the depositor's consent recorded - E-23; Cachet v0.4 reads it from the record) · v0.7.1: Folio v0.6.0 - the registered Foundry agent when FOLIO_AGENT_ID is set (option B); the proposal event carries `runtime`; the start-up line says the route · v0.7.0: Cachet v1 licences - LicenceRequested answered by rule each tick (LicenceAssessed; open access issued), open licences revoked after a revocation · v0.6.3: a pending=N line per tick while something waits, pending=0 in the heartbeat (alerts.ps1 reads them) · v0.1.1: listener survives a store error, heartbeat, start-up line · v0.2: Folio v0.3 tools + a person's feedback; Loupe reads dates with folio_tools; Cachet re-decides unless a person has · v0.3: the photograph (Folio v0.4, off until FOLIO_READ_IMAGES=1); Loupe carries Folio's image flags as needs_attention · v0.3.1: any refusal of the picture message -> text only · v0.3.2: Folio v0.4.2, the picture message in the build's unified types (Message + Content) · v0.4: Folio v0.5 (every field from a source, the national catalogue, gap rows); Loupe passes declared gaps · v0.5: Trace after Cachet (OFF until TRACE_ENABLED=1) with the deferral schedule · v0.5.2: Folio v0.5.2 · v0.6: an AssistantsRequested {for: trace} (the curator's *Try the research again*) runs Trace alone; Trace searches the title alone · v0.6.1: Trace failing never takes the pass down (6 Oct: trace_v0.py missing from the image) · v0.6.2: the request's national_ref (a person's 'Use this record') reaches Folio
AGENT_MAY_WRITE = ("MetadataProposed", "ProposalChecked", "RightsDetermined", "AssistantsCompleted",
                   "ProvenanceAssessed", "ProvenanceDeferred",     # v0.5: Trace's two events (never ProvenanceReviewed - a person's)
                   "LicenceAssessed", "LicenceIssued", "LicenceRevoked")   # v0.7: Cachet v1 - assesses every request, ISSUES open access only, revokes open licences after a revocation
SOURCES_CONTAINER = os.environ.get("SOURCES_CONTAINER", "sources")   # v0.7.5 (unit 14): the sources added on the Workbench's Sources page
_sources_client = None


def source_events() -> list[dict]:
    """v0.7.5 (unit 14): the research sources' events (SourceTested/Added/Trusted/Disabled), from the event store's own `sources`
    container - same account, same identity and role as the ledger (MNAR Ledger Append-Only, account scope: read and query)."""
    global _sources_client
    from load_events import credential, ENDPOINT, DATABASE
    if _sources_client is None:
        from azure.cosmos import CosmosClient
        _sources_client = CosmosClient(ENDPOINT, credential=credential()).get_database_client(DATABASE).get_container_client(SOURCES_CONTAINER)
    return list(_sources_client.query_items("SELECT * FROM c", enable_cross_partition_query=True))


LICENSING_ENABLED = os.environ.get("LICENSING_ENABLED", "1").strip().lower() in ("1", "true", "yes")   # v0.7: on by default - rules only, no model call
OPEN_LICENCE_FILE = os.path.join(REPO_ROOT, "data", "curated", "images_open_licence.json")
TRACE_ENABLED = os.environ.get("TRACE_ENABLED", "").strip().lower() in ("1", "true", "yes")   # v0.5: OFF until switched on (like the photograph)
TRACE_MAX_ATTEMPTS = 4                                     # quick retries inside the run, then 1 h, 24 h, 24 h (trace_v0.deferral) - the fourth is final
PERSON_ONLY = ("RecordValidated", "RecordEdited", "ProvenanceReviewed", "Withdrawn", "Published", "ObjectRegistered", "MetadataImported")


# ----------------------------------------------------------------------------- the one event writer (agent side)
def write_agent_event(container, ref: str, events: list[dict], etype: str, actor: dict, payload: dict, agent: dict | None = None) -> dict:
    """Append one event as an assistant. Refuses anything not on the allow-list - a permission that does not exist, not an
    instruction the model is asked to follow."""
    if etype not in AGENT_MAY_WRITE:
        raise PermissionError(f"an assistant may not write {etype}")
    def build(evs):
        seq = max([int(e.get("seq") or 0) for e in evs] + [0]) + 1
        ev = {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": etype, "ts": now_iso(), "actor": actor, "payload": payload,
              "writtenBy": HOST_VERSION}
        if agent:
            ev["agent"] = agent
        return ev
    return create_event(container, ref, events, build)


# BEGIN: another writer took the number - read the object again and take the next one
# Seen live on 21 Oct (14:14-14:16 UTC, three new objects): Trace's event asked for a number another writer had just taken -
# Conflict (409) - and the pass's AssistantsCompleted after it too, so the page showed no time. The ledger stays append-only:
# nothing is overwritten; the event is built again on the next free number.
def is_conflict(ex: Exception) -> bool:
    return getattr(ex, "status_code", None) == 409 or type(ex).__name__ == "CosmosResourceExistsError"


def create_event(container, ref: str, events: list[dict], build, tries: int = 4) -> dict:
    """Write the event build(events) returns. On a conflict, the object's events are read again (the caller's list follows the
    store) and the event is built again on the next free number - unless the store already holds this very event."""
    for attempt in range(tries):
        ev = build(events)
        try:
            container.create_item(ev)
        except Exception as ex:
            if not is_conflict(ex) or attempt == tries - 1:
                raise
            events[:] = events_for(container, ref)
            mine = next((e for e in events if e.get("type") == ev.get("type") and e.get("ts") == ev.get("ts")
                         and e.get("writtenBy") == ev.get("writtenBy") and e.get("payload") == ev.get("payload")), None)
            if mine is not None:
                return mine
            continue
        events.append(ev)
        return ev
# END


# ----------------------------------------------------------------------------- what is waiting
def events_for(container, ref: str) -> list[dict]:
    evs = list(container.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": ref}],
                                     enable_cross_partition_query=True))
    evs.sort(key=lambda e: int(e.get("seq") or 0))
    return evs


# ---- BEGIN unit 46b (22 Oct 2026): people first, then the bulk queue
BULK_VIA = "bulk-queue"     # bulk_intake.queue_proposals() marks its requests payload.via = "bulk-queue"; every other request is a person's
LOOK_BACK_S = 300           # the first look reads this far back on the host's clock, only when the store gave no _ts
WAITING_QUERY = ("SELECT c.objectId, c.type, c.seq, c.ts, c._ts, c.payload.via FROM c "
                 "WHERE c.type IN ('AssistantsRequested', 'MetadataProposed', 'AssistantsCompleted')")
NEWEST_QUERY = ("SELECT c.objectId, c.seq, c.ts, c._ts, c.payload.via FROM c "
                "WHERE c.type = 'AssistantsRequested' AND c._ts >= @since")


def request_time(row: dict) -> float:
    """When a request was written: its own ts (ISO 8601), else the store's _ts; unknown sorts last in its lane."""
    ts = str(row.get("ts") or "").strip()
    if ts:
        try:
            d = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if d.tzinfo is None:
                d = d.replace(tzinfo=datetime.timezone.utc)
            return d.timestamp()
        except ValueError:
            pass
    try:
        return float(row["_ts"])
    except (KeyError, TypeError, ValueError):
        return float("inf")


def _lanes(container) -> tuple[list[dict], set, int | None]:
    """The waiting objects in serving order, every request seen as (ref, seq), and the newest request's _ts (or None)."""
    rows = list(container.query_items(WAITING_QUERY, enable_cross_partition_query=True))
    last_req: dict[str, dict] = {}; last_done: dict[str, int] = {}; seen: set = set(); newest = None
    for r in rows:
        ref = r.get("objectId"); seq = int(r.get("seq") or 0)
        if not ref:
            continue
        if r.get("type") == "AssistantsRequested":
            seen.add((ref, seq))
            try:
                newest = max(newest if newest is not None else 0, int(r["_ts"]))
            except (KeyError, TypeError, ValueError):
                pass
            if ref not in last_req or seq >= int(last_req[ref].get("seq") or 0):
                last_req[ref] = r
        else:
            last_done[ref] = max(last_done.get(ref, 0), seq)
    out = [{"ref": ref, "seq": int(r.get("seq") or 0), "when": request_time(r), "bulk": r.get("via") == BULK_VIA}
           for ref, r in last_req.items() if int(r.get("seq") or 0) > last_done.get(ref, 0)]
    out.sort(key=lambda w: (w["bulk"], w["when"], w["ref"]))
    return out, seen, newest


def waiting_requests(container) -> list[dict]:
    """v0.8.5 (unit 46b): the waiting objects in the order the host serves them - people's own requests first, then the bulk
    queue's (payload.via "bulk-queue"), each oldest request first. One dict each: ref, seq, when (epoch seconds), bulk."""
    return _lanes(container)[0]


def pending(container) -> list[str]:
    """Objects whose latest AssistantsRequested is newer than their latest MetadataProposed (or AssistantsCompleted).
    v0.8.5 (unit 46b): in the order the host serves them (waiting_requests), no longer by reference."""
    return [w["ref"] for w in waiting_requests(container)]


def is_open(events: list[dict]) -> bool:
    """The object's latest AssistantsRequested is newer than its latest MetadataProposed or AssistantsCompleted."""
    asked = max((int(e.get("seq") or 0) for e in events if e.get("type") == "AssistantsRequested"), default=0)
    done = max((int(e.get("seq") or 0) for e in events if e.get("type") in ("MetadataProposed", "AssistantsCompleted")), default=0)
    return asked > done


def newest_people(container, since: int, seen: set) -> tuple[list[dict], int]:
    """The light look between two bulk objects: only the requests written since `since` (the store's own _ts, seconds,
    inclusive - a request in the same second is read again and skipped by `seen`), people's only, one per object (its latest),
    oldest first. Returns them and the newest _ts read. It reads a handful of rows however large the collection; the full list
    is read once a poll. The bulk queue's newest requests wait for the next poll, in their own lane."""
    rows = list(container.query_items(NEWEST_QUERY, parameters=[{"name": "@since", "value": int(since)}],
                                      enable_cross_partition_query=True))
    newest = int(since); mine: dict[str, dict] = {}
    for r in rows:
        ref = r.get("objectId"); seq = int(r.get("seq") or 0)
        try:
            newest = max(newest, int(r["_ts"]))
        except (KeyError, TypeError, ValueError):
            pass
        if not ref or (ref, seq) in seen:
            continue
        seen.add((ref, seq))
        if r.get("via") == BULK_VIA:
            continue
        if ref not in mine or seq >= int(mine[ref].get("seq") or 0):
            mine[ref] = r
    out = [{"ref": ref, "seq": int(r.get("seq") or 0), "when": request_time(r), "bulk": False} for ref, r in mine.items()]
    out.sort(key=lambda w: (w["when"], w["ref"]))
    return out, newest


def serve_waiting(container, run=None, say=None, clock=time.time) -> dict:
    """One listen tick's objects, people first (Alex, 22 Oct 14:04). People's own requests, oldest first; then the bulk
    queue's, oldest first - and before each bulk object a light look (newest_people) for any person's request written since,
    each confirmed still open on its own object and served first. A curator asking again for a bulk object that still waits
    moves it to the first lane. A store that does not answer is logged and never stops the listener: the poll then gives
    nothing, a failed look is skipped, a failed object is logged and the next one runs. Counts what it served."""
    run = run or process
    say = say or (lambda s: print(f"{datetime.datetime.now().strftime('%H:%M:%S')}  {s}", flush=True))
    res = {"people": 0, "bulk": 0, "ahead": 0, "failed": 0, "looks": 0}
    try:
        todo, seen, newest = _lanes(container)
    except Exception:                      # a store hiccup must not stop the service - log it, poll again
        traceback.print_exc(); return res
    if not todo:
        return res
    people = [w for w in todo if not w["bulk"]]; bulk = [w for w in todo if w["bulk"]]
    say(f"pending={len(todo)}" + (f" ({len(people)} from people, {len(bulk)} from the bulk queue)" if bulk else ""))
    since = newest if newest is not None else int(clock()) - LOOK_BACK_S
    served: set = set()

    def serve(w, note=""):
        say(f"{w['ref']}:{note}")
        try:
            run(container, w["ref"]); res["bulk" if w["bulk"] else "people"] += 1
        except Exception:
            traceback.print_exc(); res["failed"] += 1
        served.add(w["ref"])

    for w in people:
        serve(w)
    for w in bulk:
        while True:                        # before each bulk object: any person's request written since goes first
            try:
                found, since = newest_people(container, since, seen); res["looks"] += 1
            except Exception:
                traceback.print_exc(); break
            fresh = []
            for p in found:
                try:
                    if is_open(events_for(container, p["ref"])):
                        fresh.append(p)
                except Exception:
                    traceback.print_exc()
            if not fresh:
                break
            for p in fresh:
                serve(p, " a person's request, ahead of the bulk queue"); res["ahead"] += 1
        if w["ref"] in served:
            continue                       # a curator asked again for this bulk object: served in the first lane already
        serve(w, " bulk queue")
    return res
# END


# ----------------------------------------------------------------------------- licences (Cachet v1, E-05b - rules only, no model)
_open_refs: set[str] | None = None


def open_licence_refs() -> set[str]:
    """Objects whose photograph the museum may give away (data/curated/images_open_licence.json, shipped in the image)."""
    global _open_refs
    if _open_refs is None:
        _open_refs = set()
        try:
            with open(OPEN_LICENCE_FILE, encoding="utf-8") as f:
                data = json.load(f)
            items = data.get("objects") or data.get("refs") or list(data.keys()) if isinstance(data, dict) else data
            for it in items:
                r = it if isinstance(it, str) else (it.get("ref") or it.get("objectId") or it.get("id"))
                if r: _open_refs.add(str(r))
        except FileNotFoundError:
            pass
    return _open_refs


def photograph_is_open(ref: str, events: list[dict]) -> bool:
    """The open-licence list, or a photograph attached at intake under an open licence (MediaAttached.payload.licence)."""
    if ref in open_licence_refs():
        return True
    for e in events:
        if e.get("type") == "MediaAttached":
            lic = str((e.get("payload") or {}).get("licence") or "").lower()
            if any(k in lic for k in ("cc0", "cc by", "cc-by", "licence ouverte", "open licence", "domaine public", "public domain")):
                return True
    return False


def pending_licences(container) -> list[tuple[str, dict]]:
    """Licence requests the assistant has not answered yet (a LicenceRequested with no LicenceAssessed for its seq)."""
    if not LICENSING_ENABLED:
        return []
    import licensing
    rows = list(container.query_items("SELECT * FROM c WHERE c.type IN ('LicenceRequested', 'LicenceAssessed')", enable_cross_partition_query=True))
    by_obj: dict[str, list[dict]] = {}
    for r in rows:
        by_obj.setdefault(r["objectId"], []).append(r)
    return licensing.pending_requests(by_obj)


def process_licence(container, ref: str, request: dict, quiet: bool = False) -> list[dict]:
    """One request: the tier by rule -> LicenceAssessed; open access -> LicenceIssued by the assistant; everything else waits for the
    rights officer in the Workbench. No model call anywhere."""
    import licensing
    events = events_for(container, ref)
    rights = licensing.latest_rights(events)
    a = licensing.assess(request.get("payload") or {}, rights, photograph_is_open(ref, events))
    from dataclasses import asdict
    assessed = write_agent_event(container, ref, events, "LicenceAssessed", licensing.ACTOR, {**asdict(a), "request_seq": int(request.get("seq") or 0), "decidedBy": licensing.AGENT_ID})
    out = [assessed]
    if a.issued_by_rule:
        def build(evs):  # the next free number, again after a conflict
            ev = licensing.issued_event(ref, max([int(e.get("seq") or 0) for e in evs] + [0]) + 1, int(request.get("seq") or 0), a, now_iso())
            ev["writtenBy"] = HOST_VERSION
            return ev
        out.append(create_event(container, ref, events, build))
    if not quiet:
        print(f"  Cachet  licence  {ref}  {a.tier}" + (f"  {a.fee_eur:.2f} EUR draft - the rights officer signs" if a.tier == "RATE_CARD" else "  issued by rule" if a.issued_by_rule else "  waits / referred"), flush=True)
    return out


def pending_revocations(container) -> list[str]:
    """Objects with an open licence standing after a RightsRevoked or a blocking rights decision."""
    if not LICENSING_ENABLED:
        return []
    import licensing
    refs = {r["objectId"] for r in container.query_items("SELECT c.objectId FROM c WHERE c.type = 'LicenceIssued'", enable_cross_partition_query=True)}
    due = []
    for ref in sorted(refs):
        if licensing.revocations(events_for(container, ref), now_iso()):
            due.append(ref)
    return due


def process_revocation(container, ref: str, quiet: bool = False) -> list[dict]:
    import licensing
    events = events_for(container, ref)
    out = []
    for ev in licensing.revocations(events, now_iso()):
        ev["writtenBy"] = HOST_VERSION
        container.create_item(ev); out.append(ev)
        if not quiet: print(f"  Cachet  licence  {ref}  revoked {ev['payload'].get('licence_id')} ({ev['payload'].get('reason')})", flush=True)
    return out


def pending_trace(container, now: str | None = None) -> list[str]:
    """v0.5 - objects whose latest ProvenanceDeferred is newer than their latest ProvenanceAssessed, not final, and whose
    retry_after has passed (design note §2b: the schedule needs no timer service - the listener's poll picks them up)."""
    if not TRACE_ENABLED:
        return []
    now = now or now_iso()
    rows = list(container.query_items(
        "SELECT c.objectId, c.type, c.seq, c.payload FROM c WHERE c.type IN ('ProvenanceDeferred', 'ProvenanceAssessed')",
        enable_cross_partition_query=True))
    last_def: dict[str, dict] = {}; last_ok: dict[str, int] = {}
    for r in rows:
        seq = int(r.get("seq") or 0)
        if r["type"] == "ProvenanceDeferred":
            if seq > int((last_def.get(r["objectId"]) or {}).get("seq") or 0):
                last_def[r["objectId"]] = {"seq": seq, **(r.get("payload") or {})}
        else:
            last_ok[r["objectId"]] = max(last_ok.get(r["objectId"], 0), seq)
    due = []
    for ref, d in last_def.items():
        if d["seq"] > last_ok.get(ref, 0) and not d.get("final") and d.get("retry_after") and d["retry_after"] <= now:
            due.append(ref)
    return sorted(due)


# ----------------------------------------------------------------------------- v0.7.4: one assistant run, timed for the request traces
# ---- BEGIN unit 24b (21 Oct 2026, builder conversation): one run, one trace - tracker F-14 (app telemetry v1.2.0) ----
# The host's version line is left to the merge with and 53, which edit this file too: this block is the whole change here.
def _trace(name: str, outcome: str, seconds: float, verdict: str | None = None, ids=None) -> None:
    """Hands one run to app_telemetry (its name, outcome, duration and Loupe's verdict - never a reference, a title or a message);
    nothing at all while telemetry is off. Unit 24b: `ids` - the run's span as begun in _run."""
    if telemetry is not None:
        telemetry.assistant(name, outcome, seconds, verdict, ids=ids)


def _run(name: str, fn, *args):
    """Runs one assistant as before and traces it: ok, skipped (it returned nothing - a person's rights decision stands), or error
    runs - each item write to the event store through the container it is given is an event-store span under it, and its model
    calls through the gateway carry the traceparent header. Nothing changes while telemetry is off."""
    ids = telemetry.begin() if telemetry is not None else None
    if ids is not None and args:
        args = (telemetry.traced_store(args[0]),) + tuple(args[1:])   # the container: its item calls traced (queries pass through)
    t = time.perf_counter()
    with (telemetry.within(ids) if ids is not None else contextlib.nullcontext()):
        try:
            out = fn(*args)
        except Exception:
            _trace(name, "error", time.perf_counter() - t, ids=ids)
            raise
    verdict = ((out or {}).get("payload") or {}).get("verdict") if name == "Loupe" and isinstance(out, dict) else None
    _trace(name, "ok" if out is not None else "skipped", time.perf_counter() - t, verdict, ids=ids)
    return out
# END ----


# ----------------------------------------------------------------------------- the assistants
def run_folio(container, ref: str, events: list[dict]) -> dict:
    import folio_v0 as folio
    notice, _ = folio.notice_for(container, ref)                       # v0.3: the corrected record when a curator corrected it
    req = latest_request(events)
    feedback = req.get("reason")                                        # a person's reason when a proposal was sent back or asked again
    image = folio.image_for(ref) if notice.get("has_image") else None      # v0.3 host: the photograph, when the switch is on (E-03b)
    chosen = req.get("national_ref")                                    # v0.6.2 (6 Oct): 'Use this record' - a person chose the national record
    who = ""
    if chosen:
        actor = max([e for e in events if e.get("type") == "AssistantsRequested"], key=lambda e: int(e.get("seq") or 0)).get("actor") or {}
        who = actor.get("display") or actor.get("id") or "" if isinstance(actor, dict) else str(actor)
    data, raw, prompt = asyncio.run(folio.propose(notice, feedback, image, chosen, who))
    os.makedirs(os.path.join(HERE, "transcripts"), exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    tpath = os.path.join(HERE, "transcripts", f"folio-{ref}-{stamp}.md")
    with open(tpath, "w", encoding="utf-8") as f:
        f.write(f"# Folio transcript - {ref} - {stamp} (agent host)\n\nmodel: {folio.DEPLOYMENT} · prompt: {folio.PROMPT_VERSION}\n\n## Prompt\n\n```\n{prompt}\n```\n\n## Raw answer\n\n```\n{raw}\n```\n")
    payload = {"proposal": data["proposal"], "data_quality_flags": data["data_quality_flags"], "needs_human": True,
               "tools_used": data.get("tools_used") or [], "feedback": data.get("feedback"), "image_seen": data.get("image_seen"),
               "proposedBy": folio.AGENT_ID, "promptVersion": folio.PROMPT_VERSION, "model": folio.DEPLOYMENT, "runtime": data.get("runtime") or "direct",
               "source_record_id": ref, "transcript_file": os.path.relpath(tpath, REPO_ROOT), "via": HOST_ID}
    return write_agent_event(container, ref, events, "MetadataProposed", folio.ACTOR, payload, agent={"name": "Folio", "model": folio.DEPLOYMENT, "runtime": data.get("runtime") or "direct"})


def run_loupe(container, ref: str, events: list[dict], proposal_event: dict) -> dict:
    """Loupe v0 - the checker. Deterministic in v0 (no model call): reads the proposal against the record and flags what a
    second pair of eyes would - a proposed value that contradicts a source field, a field proposed from nothing, a confidence
    below 0.6, a date outside the author's lifetime. v1 adds a model-based faithfulness read (LLM-as-judge, F-15)."""
    import re
    imported = next((e for e in events if e["type"] == "MetadataImported"), None)
    record = (imported or {}).get("payload", {}).get("record") or {}
    proposal = proposal_event["payload"].get("proposal") or {}
    flags = []
    for field, spec in proposal.items():
        if not isinstance(spec, dict):
            continue
        val, conf, srcs = spec.get("value"), spec.get("confidence"), spec.get("source_fields") or []
        if spec.get("gap") and val in (None, "", []):        # v0.5: a declared gap is honest, not a fault - nothing to flag
            continue
        if val not in (None, "", []) and not srcs:
            flags.append({"code": "no_source", "field": field, "fr": f"« {field} » proposé sans champ source", "en": f"'{field}' proposed without a source field"})
        if conf is not None and float(conf) < 0.6 and val not in (None, "", []):
            flags.append({"code": "low_confidence", "field": field, "fr": f"« {field} » : confiance {float(conf):.2f}", "en": f"'{field}': confidence {float(conf):.2f}"})
        if field == "date_normalised" and val:
            c = tools.date_consistent_with_author(str(val), record.get("author"))     # v0.2: the same reading of dates and authors as Folio's tools
            if c.get("consistent") is False:
                a = c.get("author") or {}
                flags.append({"code": "date_outside_author_life", "field": field, "fr": f"date proposée {val} hors de la vie de l'auteur ({a.get('born')}–{a.get('died')})", "en": f"proposed date {val} outside the author's lifetime ({a.get('born')}–{a.get('died')})"})
        if field == "author_display" and isinstance(spec, dict) and spec.get("authority") and val:
            pref = tools.fold(spec["authority"].get("preferred") or "")
            if pref and pref.split()[0] not in tools.fold(str(val)):
                flags.append({"code": "authority_mismatch", "field": field, "fr": f"l'auteur proposé ne reprend pas la forme d'autorité « {spec['authority'].get('preferred')} »", "en": f"the proposed author does not use the authority form '{spec['authority'].get('preferred')}'"})
        if field == "title_display" and val and record.get("title") and str(val).strip().lower() not in str(record.get("title")).strip().lower() and str(record.get("title")).strip().lower() not in str(val).strip().lower():
            flags.append({"code": "title_changed_words", "field": field, "fr": "le titre proposé ne reprend pas les mots du titre source", "en": "the proposed title does not keep the source title's words"})
    # v0.3: Folio's own image flags (mismatch / out of place) are a checker matter too - a person must look before anything else happens
    for fl in proposal_event["payload"].get("data_quality_flags") or []:
        if isinstance(fl, dict) and fl.get("code") in ("image_mismatch", "image_out_of_place"):
            flags.append({"code": fl["code"], "field": "photograph", "fr": fl.get("fr") or "photographie à vérifier", "en": fl.get("en") or "photograph to check"})
    verdict = "clear" if not flags else ("needs_attention" if any(f["code"] in ("date_outside_author_life", "no_source", "title_changed_words", "authority_mismatch", "image_mismatch", "image_out_of_place") for f in flags) else "minor")
    actor = {"type": "agent", "id": "loupe", "display": "Loupe - assistant de contrôle"}
    payload = {"checked_seq": proposal_event["seq"], "verdict": verdict, "flags": flags, "checker": "loupe-v0.1-deterministic", "via": HOST_ID,
               "note": {"fr": "Relecture de la proposition contre la notice source.", "en": "The proposal read against the source record."}}
    if loupe_judge_on():                                   # unit 53 (v0.8.1): the judge reads next - the page says "being checked" beside each field
        payload["judge"] = judge_pending()
    return write_agent_event(container, ref, events, "ProposalChecked", actor, payload, agent={"name": "Loupe", "model": "rules"})


def run_cachet(container, ref: str, events: list[dict]) -> dict | None:
    import cachet_v0 as cachet
    # v0.2: a PERSON's rights decision stands - an assistant never overrides it. An earlier decision by the assistant is
    # re-made (the record may have been corrected since); the Workbench shows the latest, the register keeps both.
    if any(e.get("type") == "RightsDetermined" and isinstance(e.get("actor"), dict) and e["actor"].get("type") == "person" for e in events):
        return None
    rec, meta = cachet.latest_record(events)
    d = cachet.licences(cachet.decide(rec), rec, meta["isSynthetic"], meta.get("source_museum"))
    def build(evs):  # built again on the next number after a conflict
        ev = cachet.make_event(ref, evs, d, meta)
        ev["writtenBy"] = HOST_VERSION; ev["payload"]["via"] = HOST_ID
        if ev["type"] not in AGENT_MAY_WRITE:
            raise PermissionError(ev["type"])
        return ev
    return create_event(container, ref, events, build)


def run_trace(container, ref: str, events: list[dict], folio_event: dict | None = None) -> dict | None:
    """v0.5 - Trace after Cachet, when switched on. Writes ProvenanceAssessed (always, even when the external source failed - the
    chain from the museum's own text is delivered, marked 'unverified externally') and, when the external source was unavailable,
    a ProvenanceDeferred that schedules the retry (1 h, 24 h, 24 h; the fourth attempt is final -> the curator's button)."""
    if not TRACE_ENABLED:
        return None
    import trace_v0 as trace
    import folio_v0 as folio
    notice, _ = folio.notice_for(container, ref)
    seen = ((folio_event or {}).get("payload") or {}).get("image_seen") or {}
    # ---- host v0.8.0 BEGIN (21 Oct 2026, unit 52): Trace v1.0 - the model step when TRACE_MODEL is on; off = v0.4's assess() as before
    if trace.model_on():
        payload = trace.research(notice, seen.get("en") if isinstance(seen, dict) else None)
        agent = ({"name": "Trace", "model": f"rules + {payload.get('model_version') or ''}".strip(), "runtime": payload.get("runtime")}
                 if payload.get("model_status") == "read" else {"name": "Trace", "model": "rules", "runtime": "rules"})
        u = payload.get("model_usage") or {}
        print(f"  Trace   reading {ref}  runtime {payload.get('runtime')}" + (
              f" · {len(payload.get('model_links') or [])} links kept · {payload.get('dropped', 0)} dropped · {len(payload.get('leads') or [])} leads · "
              f"{len(payload.get('suggestions') or [])} suggestions · {u.get('calls', 0)} calls · tokens {u.get('input_tokens')}/{u.get('output_tokens')}"
              if payload.get("model_status") == "read" else f" ({payload.get('model_reason') or 'nothing to read'})") + f" · {payload.get('model_seconds')} s", flush=True)
        if payload.get("model_status") == "read":              # ---- host v0.8.4 (52c): each link's role, checked against its quote
            rs = payload.get("roles") or {}
            print(f"  Trace   ROLES   {ref}  links checked {rs.get('checked', 0)} · roles corrected {rs.get('corrected', 0)} · "
                  f"roles not stated {rs.get('not_stated', 0)}", flush=True)
    else:
        payload = trace.assess(notice, seen.get("en") if isinstance(seen, dict) else None)
        agent = {"name": "Trace", "model": "rules"}
    # ---- host v0.8.0 END
    attempts_before = sum(1 for e in events if e["type"] == "ProvenanceDeferred" and
                          int(e.get("seq") or 0) > max([int(x.get("seq") or 0) for x in events if x["type"] == "ProvenanceAssessed" and
                                                        not (x.get("payload") or {}).get("unverified_externally")] + [0]))
    ev = write_agent_event(container, ref, events, "ProvenanceAssessed", trace.ACTOR, {**payload, "via": HOST_ID}, agent=agent)   # v0.8.0: the agent's model and route
    if payload.get("external_status") == "unavailable":
        attempt = attempts_before + 1
        src = ", ".join(sorted({c.get("source", "source") for c in payload.get("sources_consulted") or [] if c.get("status") == "unavailable"})) or "national catalogue"
        reason = "; ".join(sorted({str(c.get("error") or "no answer") for c in payload.get("sources_consulted") or [] if c.get("status") == "unavailable"})) or "no answer"
        d = trace.deferral(attempt, src, reason)
        if attempt >= TRACE_MAX_ATTEMPTS:
            d["final"] = True; d["retry_after"] = None
        write_agent_event(container, ref, events, "ProvenanceDeferred", trace.ACTOR, {**d, "assessed_seq": ev["seq"], "via": HOST_ID}, agent={"name": "Trace", "model": "rules"})
    return ev


def process_trace_retry(container, ref: str, quiet: bool = False) -> dict | None:
    """A deferred object whose retry time has come: Trace alone, no Folio/Loupe/Cachet."""
    events = events_for(container, ref)
    folio_ev = max([e for e in events if e["type"] == "MetadataProposed"], key=lambda e: int(e.get("seq") or 0), default=None)
    ev = _run("Trace", run_trace, container, ref, events, folio_ev)
    if not quiet and ev: print(f"  Trace   retry   {ev['id']}  external {ev['payload'].get('external_status')} · grade {ev['payload'].get('grade')}")
    return ev


def process_research(container, ref: str, events: list[dict], quiet: bool = False) -> dict:
    """v0.6 - the curator pressed *Try the research again* (AssistantsRequested {for: trace}): Trace alone, no new proposal,
    no new rights decision. When Trace is switched off the request is closed with nothing run, so it does not wait for ever."""
    t0 = time.time(); timings = {}
    folio_ev = max([e for e in events if e["type"] == "MetadataProposed"], key=lambda e: int(e.get("seq") or 0), default=None)
    tr = None
    if TRACE_ENABLED:
        t = time.time(); tr = _run("Trace", run_trace, container, ref, events, folio_ev); timings["trace_s"] = round(time.time() - t, 2)
        if not quiet and tr: print(f"  Trace   {timings['trace_s']:5.2f} s  {tr['id']}  {len(tr['payload'].get('chain') or [])} links · grade {tr['payload'].get('grade')} · external {tr['payload'].get('external_status')}  (research asked again)" + _trace_sources_line(tr))   # 52b: each source's time
    elif not quiet:
        print("  Trace   provenance research is switched off on this host (TRACE_ENABLED) - the request is closed with nothing run")
    done = write_agent_event(container, ref, events, "AssistantsCompleted", {"type": "agent", "id": HOST_ID, "display": "Agent host"},
                             {"ran": ["trace"] if tr else [], "for": "trace", "timings_s": timings, "total_s": round(time.time() - t0, 1), "host": HOST_VERSION,
                              **({} if TRACE_ENABLED else {"note": "provenance research switched off on this host"})})
    return done


def process_rights(container, ref: str, events: list[dict], quiet: bool = False) -> dict:
    """v0.7.2 - the rights officer recorded a depositor's consent (AssistantsRequested {for: cachet}): the rights rule alone, no new
    proposal. Cachet v0.4 reads the consent from the record (load_events.current_record) and decides by the copyright rules."""
    t0 = time.time(); timings = {}
    t = time.time(); rd = _run("Cachet", run_cachet, container, ref, events); timings["cachet_s"] = round(time.time() - t, 2)
    if not quiet:
        print(f"  Cachet  {timings['cachet_s']:5.2f} s  " + (f"{rd['id']}  {rd['payload']['rights_status']} ({rd['payload']['rule']})" if rd else "a person's decision stands - nothing re-decided"))
    return write_agent_event(container, ref, events, "AssistantsCompleted", {"type": "agent", "id": HOST_ID, "display": "Agent host"},
                             {"ran": ["cachet"] if rd else [], "for": "cachet", "timings_s": timings, "total_s": round(time.time() - t0, 1), "host": HOST_VERSION})


# ----------------------------------------------------------------------------- BEGIN: Loupe's judge
# Alex, 21 Oct 2026 11:54: "a model reads and proposes; rules decide and guard; a person signs". One model step behind ONE switch,
# default off (off = v0.7.6 exactly: same events, same lines). It calls the model through the gateway's staff key when APIM_GATEWAY_URL
# is set, direct by identity only as the fallback (model_route.py; 13:23: "Through the gateway"). On any error, refusal or time-out the
# rules' check is written as before, and the event says which route produced it (runtime: rules · model:<deployment>) and why the
# model step did not count.
ON_WORDS = ("1", "true", "yes", "on")
LOUPE_JUDGE_BUDGET_S = 45.0          # a proposal's judge, after the proposal is written (Folio's M7 time does not move)
_pool = None


def _steps_pool():
    """The judge's threads: it reads while Cachet and Trace run."""
    global _pool
    if _pool is None:
        import concurrent.futures
        _pool = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="loupe-judge")
    return _pool


def loupe_judge_on() -> bool:
    """LOUPE_JUDGE (read at each pass, so the switch is one setting, reversible): Loupe asks the F-15 judge about each field."""
    return os.environ.get("LOUPE_JUDGE", "").strip().lower() in ON_WORDS


def model_route_label() -> str:
    import model_route
    return " then ".join(model_route.routes())


def judge_pending() -> dict:
    return {"status": "running", "budget_s": LOUPE_JUDGE_BUDGET_S, "switch": "LOUPE_JUDGE"}


def _judge_call(fields: list[dict], evidence: dict, deployment: str, clock: dict | None = None) -> dict:
    """Runs in the judge's thread: the model call only - no store, no events list (the main thread writes). v0.8.2 (53b): `clock` gets
    the call's own start and end, so the judge's own time is recorded apart from the time until its marks were written."""
    import judge_core as jc, model_route
    if clock is not None:
        clock["start"] = time.monotonic()
    try:
        msgs = jc.messages(evidence, fields)
        return model_route.chat_json(msgs[0]["content"], msgs[1]["content"], jc.max_tokens(len(fields)), LOUPE_JUDGE_BUDGET_S, deployment)
    finally:
        if clock is not None:
            clock["end"] = time.monotonic()


def judge_start(events: list[dict], ref: str, prop: dict) -> dict:
    """Builds what the judge reads (in this thread, from a snapshot of the events) and starts the judge in the background, while Cachet
    runs (v0.8.2: judge_finish waits for it right after Cachet, before Trace). The notice
    is the one Folio read (the corrected record when a curator corrected it); the lookups and sources are the proposal's own."""
    t0 = time.monotonic()
    try:
        import judge_core as jc, folio_v0 as folio
        from load_events import current_record
        rec, _ = current_record(sorted([dict(e) for e in events], key=lambda e: int(e.get("seq") or 0)))
        notice = folio.notice_from(rec or {}, ref)
        p = prop.get("payload") or {}
        fields = jc.live_fields(p.get("proposal") or {}, folio.source_key)
        evidence = jc.live_evidence(notice, p.get("tools_used") or [], bool(p.get("image_seen")), p.get("promptVersion"))
        deployment = os.environ.get("LOUPE_JUDGE_DEPLOYMENT", "").strip() or None
        if not fields:
            return {"t0": t0, "error": ("empty", "the proposal has no field to judge")}
        clock: dict = {}                                          # v0.8.2 (53b): the model call's own start and end
        return {"t0": t0, "fields": fields, "proposal": p.get("proposal") or {}, "clock": clock,
                "future": _steps_pool().submit(_judge_call, fields, evidence, deployment, clock)}
    except Exception as ex:                                       # the judge could not even start: the rules' check stands
        return {"t0": t0, "error": ("error", f"{type(ex).__name__}: {str(ex)[:160]}")}


def _loupe_verdict(flags: list[dict]) -> str:
    """The rules' verdict (run_loupe), with a judge's "no" counted as needs attention."""
    hard = ("date_outside_author_life", "no_source", "title_changed_words", "authority_mismatch", "image_mismatch", "image_out_of_place")
    if not flags:
        return "clear"
    return "needs_attention" if any(f.get("code") in hard or str(f.get("code") or "").startswith("judge_") for f in flags) else "minor"


def judge_finish(container, ref: str, events: list[dict], chk: dict, judge: dict) -> dict:
    """Waits for the judge within what is left of its budget, then writes Loupe's check again: the rules' flags plus one flag per
    judge "no", the judge's mark beside each field - or, when it did not count, the rules' check unchanged with the reason.
    v0.8.2 (53b): called right after Cachet, before Trace; records the judge's own time (model_s, its model call) apart from the
    time until the marks were written (seconds)."""
    import concurrent.futures, judge_core as jc
    from model_route import ModelStepError
    res, why, kind = None, None, None
    if judge.get("error"):
        kind, why = judge["error"]
    else:
        left = LOUPE_JUDGE_BUDGET_S - (time.monotonic() - judge["t0"])
        try:
            res = judge["future"].result(timeout=max(0.0, left))
        except concurrent.futures.TimeoutError:
            kind, why = "timeout", f"no answer within {LOUPE_JUDGE_BUDGET_S:g} s"
        except ModelStepError as ex:
            kind, why = ex.kind, ex.reason
        except Exception as ex:
            kind, why = "error", f"{type(ex).__name__}: {str(ex)[:160]}"
    clock = judge.get("clock") or {}
    model_s = round(clock["end"] - clock["start"], 2) if ("start" in clock and "end" in clock) else None   # v0.8.2: None = still answering at the time-out
    base = {k: v for k, v in (chk.get("payload") or {}).items() if k != "judge"}
    flags = list(base.get("flags") or [])
    info = {"switch": "LOUPE_JUDGE", "budget_s": LOUPE_JUDGE_BUDGET_S, "model_s": model_s, "core": jc.VERSION}
    if res is not None:
        fields = judge["fields"]
        verdicts = jc.inscription_rule(judge.get("proposal") or {}, jc.parse_verdicts(res["text"], [f["field"] for f in fields]), keep_said=True)
        marks, jflags = jc.marks_and_flags(fields, verdicts)
        counts = {m: sum(1 for x in marks.values() if x["mark"] == m) for m in jc.MARKS}
        if counts["no_verdict"] == len(marks):
            kind, why = "no_verdict", "the judge gave no verdict for any field"
        else:
            flags += jflags
            info.update({"status": "done", "runtime": res["runtime"], "route": res["route"], "tokens": res.get("usage"), "marks": marks, "counts": counts})
    if info.get("status") != "done":
        info.update({"status": "did_not_run", "runtime": "rules", "why_not": why, "kind": kind})
    info["seconds"] = round(time.monotonic() - judge["t0"], 2)   # v0.8.2 (53b): from the judge's start until its marks are written (the page's figure)
    payload = {**base, "flags": flags, "verdict": _loupe_verdict(flags), "rules_verdict": base.get("verdict"), "revises_seq": chk.get("seq"),
               "checker": "loupe-v0.2-rules+judge" if info["status"] == "done" else base.get("checker"), "judge": info}
    agent = {"name": "Loupe", "model": "rules+judge" if info["status"] == "done" else "rules", "runtime": info["runtime"]}
    return write_agent_event(container, ref, events, "ProposalChecked", chk.get("actor") or {"type": "agent", "id": "loupe"}, payload, agent=agent)


# ----------------------------------------------------------------------------- END


def process(container, ref: str, quiet: bool = False) -> dict:
    """One object, all three assistants, then AssistantsCompleted with the timings - the numbers for measurement plan M7.
    v0.6: a request marked {for: trace} runs Trace alone (process_research)."""
    t0 = time.time(); events = events_for(container, ref)
    if not any(e["type"] == "MetadataImported" for e in events):
        raise RuntimeError(f"{ref}: no record yet")
    if latest_request(events).get("for") == "trace":
        return process_research(container, ref, events, quiet)
    if latest_request(events).get("for") == "cachet":            # v0.7.2: a consent recorded - the rights rule alone
        return process_rights(container, ref, events, quiet)
    title = ((next((e for e in events if e["type"] == "MetadataImported"), {}).get("payload") or {}).get("record") or {}).get("title") or ref
    timings = {}
    t = time.time(); prop = _run("Folio", run_folio, container, ref, events); timings["folio_s"] = round(time.time() - t, 1)
    if not quiet: print(f"  Folio   {timings['folio_s']:5.1f} s  {prop['id']}  {len([f for f in ['title_display','author_display','date_normalised','description','keywords'] if (prop['payload']['proposal'].get(f) or {}).get('value') is not None])}/5 fields · flags {len(prop['payload']['data_quality_flags'])} · runtime {prop['payload'].get('runtime') or 'direct'}")
    t = time.time(); chk = _run("Loupe", run_loupe, container, ref, events, prop); timings["loupe_s"] = round(time.time() - t, 2)
    if not quiet: print(f"  Loupe   {timings['loupe_s']:5.2f} s  {chk['id']}  verdict {chk['payload']['verdict']} · flags {len(chk['payload']['flags'])}")
    judge = judge_start(events, ref, prop) if loupe_judge_on() else None   # unit 53 (v0.8.1): the judge reads while Cachet runs
    t = time.time(); rd = _run("Cachet", run_cachet, container, ref, events); timings["cachet_s"] = round(time.time() - t, 2)
    if not quiet: print(f"  Cachet  {timings['cachet_s']:5.2f} s  " + (f"{rd['id']}  {rd['payload']['rights_status']} {rd['payload']['rule']}" if rd else "decided by a person - left as it is"))
    judged = False
    if judge is not None:                                        # v0.8.2 (53b): the judge's marks - or why it did not count - as soon as it answers, before Trace
        chk2 = judge_finish(container, ref, events, chk, judge)
        j = chk2["payload"]["judge"]; judged = j.get("status") == "done"
        timings["judge_s"] = j.get("seconds"); timings["judge_model_s"] = j.get("model_s")
        if not quiet:
            model = f"model {j['model_s']:.2f} s" if j.get("model_s") is not None else "model still answering"
            print(f"  Judge   {j.get('seconds') or 0:5.2f} s  {chk2['id']}  {model} · " + (f"verdict {chk2['payload']['verdict']} · {j['counts']['no']} no · runtime {j['runtime']}" if judged else f"did not run - {j.get('why_not')} (the rules' verdict stands)"))
    tr, trace_error = None, None
    if TRACE_ENABLED:
        t = time.time()
        try:
            tr = _run("Trace", run_trace, container, ref, events, prop)
        except Exception as ex:                                  # v0.6.1 (6 Oct): Trace failing must not take Folio's answer down - the pass completes, the gap is said
            trace_error = f"{type(ex).__name__}: {str(ex)[:160]}"
            if not quiet: print(f"  Trace   failed - {trace_error} (the proposal, the check and the rights decision stand)")
        timings["trace_s"] = round(time.time() - t, 2)
        if not quiet and tr: print(f"  Trace   {timings['trace_s']:5.2f} s  {tr['id']}  {len(tr['payload'].get('chain') or [])} links · grade {tr['payload'].get('grade')} · external {tr['payload'].get('external_status')}" + _trace_sources_line(tr))   # 52b: each source's time
    done = write_agent_event(container, ref, events, "AssistantsCompleted", {"type": "agent", "id": HOST_ID, "display": "Agent host"},
                             {"ran": ["folio", "loupe"] + (["cachet"] if rd else []) + (["trace"] if tr else []) + (["judge"] if judged else []), "timings_s": timings, "total_s": round(time.time() - t0, 1), "host": HOST_VERSION,
                              **({"trace_error": trace_error} if trace_error else {})})
    if not quiet: print(f"  done    {done['payload']['total_s']:5.1f} s  {title[:60]}")
    return done


# ----------------------------------------------------------------------------- main ---- host
# v0.8.0 BEGIN: the start-up line says how Trace reads
def _trace_sources_line(tr) -> str:
    """52b (Trace's brief item 6): each source's time on this work, appended to Trace's line ('' when no source carries a time)."""
    try:
        import trace_v0
        t = trace_v0.source_times((tr or {}).get("payload") or {})
    except Exception:
        return ""
    return f" · sources {t}" if t else ""


def provenance_reading() -> str:
    """v0.8.0: ' (rules)' while TRACE_MODEL is off; ' (read by the model via the gateway)' when it is on (' (read by the model direct by
    identity)' where no gateway is set - the dev box); nothing while Trace itself is off. 52b: no Foundry agent route (Alex, 21 Oct
    13:23). Each reading also prints its own line, 'Trace   reading <ref>  runtime ...', which the live check reads. v0.8.3 (unit 57):
    with TRACE_AGENT_NAME set (production), ' (read by foundry-agent:<name>, then the model)'."""
    if not TRACE_ENABLED:
        return ""
    import trace_v0
    if not trace_v0.model_on():
        return " (rules)"
    agent = os.environ.get("TRACE_AGENT_NAME", "").strip()               # v0.8.3 (unit 57): the agent route, when its name is set
    if agent:
        return f" (read by foundry-agent:{agent}, then the model)"
    return " (read by the model via the gateway)" if os.environ.get("APIM_GATEWAY_URL") else " (read by the model direct by identity)"
# ---- host v0.8.0 END


def cataloguing_route() -> str:
    """v0.7.3: the start-up line's words for Folio's route, as folio_agent decides it (one source of truth)."""
    import folio_agent
    return f"hosted in the Foundry project ({folio_agent.AGENT_ID})" if folio_agent.hosted() else "direct call"


def main():
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    ap = argparse.ArgumentParser(description="the agent host: runs the assistants on objects that asked for them")
    ap.add_argument("--once", metavar="REF", help="run the assistants on one object now")
    ap.add_argument("--listen", action="store_true", help="poll for open AssistantsRequested and process each (Ctrl+C to stop)")
    ap.add_argument("--interval", type=int, default=10, help="seconds between polls (default 10)")
    ap.add_argument("--pending", action="store_true", help="list the objects waiting, write nothing")
    args = ap.parse_args()
    if not (args.once or args.listen or args.pending):
        ap.error("give --once REF, --listen or --pending")
    container = get_container(create=False)
    if TRACE_ENABLED and (args.listen or args.once):                 # v0.7.5 (unit 14): the sources added on the Sources page, read through the host
        import trace_sources
        trace_sources.STORE = source_events
    if args.listen or args.once:
        gateway = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/")
        route = f"model via the gateway {gateway.split('//')[-1]}" if gateway else "model direct by identity"
        traces = telemetry.start("agent-host", HOST_VERSION) if telemetry is not None else "off (app_telemetry.py not in the image)"   # v0.7.4
        print(f"{HOST_VERSION} · {route} · deployment {os.environ.get('AZURE_OPENAI_CHAT_DEPLOYMENT_NAME', 'gpt-5.4')} · photograph {'on' if os.environ.get('FOLIO_READ_IMAGES') else 'off'} · provenance {'on' if TRACE_ENABLED else 'off'}{provenance_reading()} · cataloguing agent {cataloguing_route()} · telemetry {traces}", flush=True)
        if loupe_judge_on():                                      # unit 53 (v0.8.1)
            print(f"model steps · Loupe's judge on ({LOUPE_JUDGE_BUDGET_S:g} s) · route {model_route_label()}", flush=True)
    if args.pending:
        p = waiting_requests(container); print(f"waiting: {len(p)}"); [print(" ", w["ref"], "(bulk queue)" if w["bulk"] else "") for w in p]   # v0.8.5: people first
        lp = pending_licences(container); print(f"licence requests waiting: {len(lp)}"); [print(" ", r, e.get('seq')) for r, e in lp]
    if args.once:
        print(f"{args.once}:")
        try:
            process(container, args.once)
        except RuntimeError as ex:
            print(f"  {ex}"); sys.exit(1)
        print("next: python data\\load_events.py --replay  (the Workbench shows the proposals within 30 s)")
    if args.listen:
        print(f"listening every {args.interval} s - Ctrl+C to stop", flush=True)
        polls, handled = 0, 0
        try:
            while True:
                served = serve_waiting(container)   # v0.8.5 (unit 46b): people first, then the bulk queue; one pending=N line per tick while something waits (v0.6.3: the alert reads it); a store hiccup is logged inside
                handled += served["people"] + served["bulk"]
                try:                                      # v0.5: Trace's scheduled retries (design note §2b)
                    for ref in pending_trace(container):
                        print(f"{datetime.datetime.now().strftime('%H:%M:%S')}  {ref}: provenance retry", flush=True)
                        try:
                            process_trace_retry(container, ref)
                        except Exception:
                            traceback.print_exc()
                except Exception:
                    traceback.print_exc()
                try:                                      # v0.7: licence requests answered by rule; open licences revoked after a revocation
                    for ref, req in pending_licences(container):
                        print(f"{datetime.datetime.now().strftime('%H:%M:%S')}  {ref}: licence request", flush=True)
                        try:
                            process_licence(container, ref, req)
                        except Exception:
                            traceback.print_exc()
                    for ref in pending_revocations(container):
                        try:
                            process_revocation(container, ref)
                        except Exception:
                            traceback.print_exc()
                except Exception:
                    traceback.print_exc()
                polls += 1
                if polls % 30 == 0:                   # one line every ~5 minutes at the default interval: the host is alive
                    print(f"{datetime.datetime.now().strftime('%H:%M:%S')}  listening - {handled} object(s) handled since start - pending=0", flush=True)
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("stopped")


if __name__ == "__main__":
    main()
