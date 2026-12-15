"""event_archive.py - unit 43 (20 Oct 2026): layer 4 of the event store's protection, the EVENT ARCHIVE (docs/bcdr.md, ADR-001, ADR-007).

The event store (Cosmos DB, container `events`) is the record of every decision. Three layers protect it on the account itself: zone
redundancy, continuous backup (30 days in production) and a read copy in the partner region (a switch). This module is the fourth: a
second, write-once copy of every event, OUTSIDE the database and the primary region, that no person's machine has to keep running.

    archive_events (function_app.py)   the Cosmos DB change feed of `events` (trigger; its place kept in `leases`) -> archive_batch:
                                       each event, without the Cosmos system fields, as one JSON line appended to the append blob of
                                       its own UTC day, events/YYYY/MM/DD.jsonl, in the container `event-archive` of the backup account
                                       (recovery region; a time-based retention policy with protected append writes: blocks can be
                                       added, never changed or deleted). Log: EventArchived (count, blobs, days, lag_seconds).
    archive_check (function_app.py)    daily (ARCHIVE_CHECK_SCHEDULE, default 02:30 UTC): every event WRITTEN to the store on the previous
                                       UTC day (by its _ts) is looked up in the blob of its own day -> EventArchiveCheck (day, store,
                                       archive_unique, duplicates, missing, result ok|fail).

Retries: archive_batch raises on any failure; the trigger's retry policy runs the whole batch again (without limit), so a retry may
append an event twice but never loses one. The check counts UNIQUE ids, so a duplicate never hides a missing event.

Both functions register only when EVENT_ARCHIVE_ENABLED=1 (enabled()). Only the production templates set it (infra/bicep/main.bicep,
eventArchive), so the demo's Function app never runs them, even after a demo deploy. They use the archiver's own identity
(ARCHIVER_CLIENT_ID): it reads `events`, keeps its place in `leases` and writes `event-archive` - nothing else.

Pure logic here (no Azure SDK at import): the store, the query and the blob reads are passed in, so tests/test_event_archive.py runs it
offline. BlobArchive is the production store (azure-storage-blob, imported when it is first used).
"""
import collections, datetime, json, os

VERSION = "event-archive-v1.0-2026-10-20"
SYSTEM_FIELDS = ("_rid", "_self", "_etag", "_attachments", "_ts", "_lsn")   # Cosmos DB's own fields; the change feed adds _lsn
PREFIX = "events"
MAX_BLOCK = 4 * 1024 * 1024        # bytes per Append Block call (an event is at most 2 MB: Cosmos DB's item limit)
UTC = datetime.timezone.utc


def enabled(env=None) -> bool:
    """True only when EVENT_ARCHIVE_ENABLED is exactly '1' (the production templates' value); anything else leaves the archive inert."""
    env = os.environ if env is None else env
    return str(env.get("EVENT_ARCHIVE_ENABLED", "")).strip() == "1"


def _parse_ts(value):
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip()
    if s.endswith(("Z", "z")):
        s = s[:-1] + "+00:00"
    try:
        t = datetime.datetime.fromisoformat(s)
    except ValueError:
        return None
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)


def day_of(ev: dict, now: datetime.datetime | None = None) -> datetime.date:
    """The UTC day an event belongs to: its own `ts` (an offset is converted to UTC; no offset is read as UTC), else the day Cosmos DB
    stored it (`_ts`), else the day it is archived - an event is never dropped for want of a date."""
    t = _parse_ts(ev.get("ts"))
    if t is not None:
        return t.date()
    ts = ev.get("_ts")
    if isinstance(ts, (int, float)) and not isinstance(ts, bool):
        return datetime.datetime.fromtimestamp(ts, UTC).date()
    return (now or datetime.datetime.now(UTC)).astimezone(UTC).date()


def blob_name(day: datetime.date) -> str:
    return f"{PREFIX}/{day:%Y/%m/%d}.jsonl"


def clean(ev: dict) -> dict:
    """The event as the store holds it, without the Cosmos system fields."""
    return {k: v for k, v in ev.items() if k not in SYSTEM_FIELDS}


def line_of(ev: dict) -> bytes:
    return (json.dumps(clean(ev), ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str) + "\n").encode("utf-8")


def lines_by_blob(docs, now=None) -> dict:
    """{blob name: [line bytes, ...]} in the order the change feed delivered them."""
    out: dict = {}
    for ev in docs:
        out.setdefault(blob_name(day_of(ev, now)), []).append(line_of(ev))
    return out


def blocks(lines, limit: int = MAX_BLOCK) -> list:
    """Whole lines packed into blocks of at most `limit` bytes; a line is never split."""
    out, cur = [], b""
    for ln in lines:
        if cur and len(cur) + len(ln) > limit:
            out.append(cur); cur = b""
        cur += ln
    if cur:
        out.append(cur)
    return out


def archive_batch(docs, store, now: datetime.datetime | None = None, limit: int = MAX_BLOCK) -> dict:
    """Append one change-feed batch to the archive. `store` has ensure(name) (create the day's append blob if it is missing, never
    overwrite) and append(name, data). Any failure raises: the trigger retries the WHOLE batch, so lines already appended may be
    appended again (a duplicate), but no event is lost."""
    now = (now or datetime.datetime.now(UTC)).astimezone(UTC)
    docs = list(docs)
    groups = lines_by_blob(docs, now)
    for name, lines in groups.items():
        store.ensure(name)
        for data in blocks(lines, limit):
            store.append(name, data)
    stamps = [d.get("_ts") for d in docs if isinstance(d.get("_ts"), (int, float)) and not isinstance(d.get("_ts"), bool)]
    lag = max(0, int(now.timestamp() - max(stamps))) if stamps else None
    return {"count": len(docs), "blobs": len(groups), "days": sorted(n[len(PREFIX) + 1:-len(".jsonl")].replace("/", "-") for n in groups),
            "lag_seconds": lag, "version": VERSION}


def ids_in(text: str) -> collections.Counter:
    """How many times each event id appears in one archive blob (a blank or unreadable line is skipped)."""
    c: collections.Counter = collections.Counter()
    for ln in (text or "").splitlines():
        if not ln.strip():
            continue
        try:
            i = json.loads(ln).get("id")
        except (ValueError, AttributeError):
            continue
        if i:
            c[str(i)] += 1
    return c


def compare(store_ids, archive_counts) -> dict:
    """Unique ids in the store against the archive: found, duplicated, missing. Missing decides: ok only when nothing is missing."""
    uniq = {str(i) for i in store_ids}
    found = {i for i in uniq if archive_counts.get(i, 0) > 0}
    missing = sorted(uniq - found)
    return {"store": len(uniq), "archive_unique": len(found), "duplicates": sum(archive_counts[i] - 1 for i in found),
            "missing": len(missing), "missing_ids": missing[:20], "result": "ok" if not missing else "fail"}


def previous_day(now: datetime.datetime | None = None) -> datetime.date:
    return ((now or datetime.datetime.now(UTC)).astimezone(UTC) - datetime.timedelta(days=1)).date()


def day_bounds(day: datetime.date) -> tuple:
    """[start, end) of a UTC day in epoch seconds (Cosmos DB's _ts)."""
    start = datetime.datetime(day.year, day.month, day.day, tzinfo=UTC)
    return int(start.timestamp()), int((start + datetime.timedelta(days=1)).timestamp())


QUERY = "SELECT c.id, c.ts, c._ts FROM c WHERE c._ts >= @start AND c._ts < @end"


def check_day(day: datetime.date, query_store, read_blob) -> dict:
    """Every event written to the store on `day` (by _ts; query_store(start, end) -> rows with id, ts, _ts) is looked up in the archive
    blob of its OWN day (read_blob(name) -> text, or None when the blob does not exist) - an event dated earlier but written that day
    is found in its own day's blob. Returns compare()'s figures with the day and the blobs read."""
    rows = list(query_store(*day_bounds(day)))
    names = sorted({blob_name(day_of(r)) for r in rows})
    counts: collections.Counter = collections.Counter()
    for n in names:
        counts.update(ids_in(read_blob(n) or ""))
    out = compare([r.get("id") for r in rows if r.get("id")], counts)
    out.update({"day": day.isoformat(), "blobs": len(names), "version": VERSION})
    return out


class BlobArchive:
    """The production store: the archive container, reached with the archiver's identity (azure-storage-blob)."""

    def __init__(self, container_client):
        self.c = container_client

    def ensure(self, name: str) -> None:
        from azure.core import MatchConditions
        from azure.core.exceptions import ResourceExistsError, ResourceModifiedError
        try:
            self.c.get_blob_client(name).create_append_blob(etag="*", match_condition=MatchConditions.IfMissing)
        except (ResourceExistsError, ResourceModifiedError):
            pass                                     # the day's blob exists: append to it (never re-create: that would overwrite)

    def append(self, name: str, data: bytes) -> None:
        self.c.get_blob_client(name).append_block(data)

    def read(self, name: str):
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return self.c.get_blob_client(name).download_blob().readall().decode("utf-8")
        except ResourceNotFoundError:
            return None
