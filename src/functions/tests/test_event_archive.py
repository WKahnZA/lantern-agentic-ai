"""Offline tests for the event archive (unit 43, 20 Oct 2026): src/functions/event_archive.py and its registration in function_app.py.
No Azure, no Functions runtime, no network: the store, the query and the blob reads are fakes; azure.functions and
azure.durable_functions are stand-ins that record what function_app.py registers.
Run: python src/functions/tests/test_event_archive.py

Pins: the archiver writes one JSON line per event into the blob of the event's own UTC day, without the Cosmos system fields, and
never splits a line; it stays inert unless EVENT_ARCHIVE_ENABLED=1; a failure raises so the trigger retries the whole batch, and a
retry may duplicate an event but never loses one; the daily check counts unique ids, so a duplicate never hides a missing event.
"""
import collections, datetime, importlib, json, os, socket, sys, types
HERE = os.path.dirname(os.path.abspath(__file__)); FUNCS = os.path.dirname(HERE)
sys.path.insert(0, FUNCS)
for k in [k for k in os.environ if k.startswith(("EVENT_ARCHIVE", "ARCHIVE_", "ARCHIVER_"))]:
    os.environ.pop(k)                                        # this test's own switches, never a machine setting
import event_archive as A  # noqa: E402

failures = []; n = [0]
def check(name, cond):
    n[0] += 1
    print(("ok   " if cond else "FAIL ") + name)
    if not cond: failures.append(name)

_net = []
_real_connect = socket.socket.connect
def _no_net(self, *a, **k):
    _net.append(repr(a)[:80]); raise OSError("network blocked in test_event_archive")
socket.socket.connect = _no_net

UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 10, 20, 2, 30, tzinfo=UTC)
E = lambda iso: int(datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())   # Cosmos DB's _ts for a UTC time
def ev(i, ts, _ts=None, **extra):
    d = {"id": f"OBJ-{i}:0001", "objectId": f"OBJ-{i}", "seq": 1, "type": "RecordValidated", "ts": ts, "payload": {"note": "é"}, **extra}
    if _ts is not None:
        d.update({"_ts": _ts, "_rid": "r", "_self": "s", "_etag": "e", "_attachments": "a", "_lsn": 7})
    return d

class Store:
    """The archive container: append blobs by name; fail_on = (name, call number) makes that append fail once."""
    def __init__(self, fail_on=None):
        self.blobs = {}; self.calls = []; self.fail_on = fail_on; self.appends = 0; self.created = []
    def ensure(self, name):
        if name not in self.blobs:
            self.blobs[name] = b""; self.created.append(name)
    def append(self, name, data):
        self.appends += 1
        if self.fail_on and self.appends == self.fail_on:
            self.fail_on = None; raise IOError("append failed (simulated)")
        assert name in self.blobs, "append before ensure"
        self.blobs[name] += data; self.calls.append((name, len(data)))
    def read(self, name):
        b = self.blobs.get(name); return None if b is None else b.decode("utf-8")

# ---------------------------------------------------------------- the switch
check("inert by default: EVENT_ARCHIVE_ENABLED unset", A.enabled({}) is False)
check("only '1' switches it on ('0', 'true', 'yes', ' ' do not)", A.enabled({"EVENT_ARCHIVE_ENABLED": "1"}) and A.enabled({"EVENT_ARCHIVE_ENABLED": " 1 "})
      and not any(A.enabled({"EVENT_ARCHIVE_ENABLED": v}) for v in ("0", "true", "yes", " ", "")))

# ---------------------------------------------------------------- the day and the blob
check("the event's own UTC day: Z, +00:00, and an offset converted to UTC (01:30+02:00 is the day before)",
      [A.day_of({"ts": t}) for t in ("2026-10-19T23:59:59Z", "2026-10-19T10:00:00+00:00", "2026-10-20T01:30:00+02:00")]
      == [datetime.date(2026, 10, 19)] * 3)
check("no offset is read as UTC; a fraction of a second is fine", A.day_of({"ts": "2026-10-19T08:00:00.123456"}) == datetime.date(2026, 10, 19))
check("no or unreadable ts: the day Cosmos DB stored it (_ts)", A.day_of({"_ts": 1760918400}) == datetime.date(2025, 10, 20)
      and A.day_of({"ts": "yesterday", "_ts": 1760918400}) == datetime.date(2025, 10, 20))
check("neither: the day it is archived (an event is never dropped for want of a date)", A.day_of({}, NOW) == datetime.date(2026, 10, 20))
check("one append blob per UTC day: events/YYYY/MM/DD.jsonl", A.blob_name(datetime.date(2026, 1, 5)) == "events/2026/01/05.jsonl")

# ---------------------------------------------------------------- the archiver writes
docs = [ev(1, "2026-10-19T10:00:00Z", E("2026-10-19T10:00:05Z")), ev(2, "2026-10-19T23:30:00Z", E("2026-10-19T23:30:01Z")), ev(3, "2026-10-20T00:10:00Z", E("2026-10-20T00:10:02Z"))]
st = Store()
r = A.archive_batch(docs, st, NOW)
lines19 = st.blobs["events/2026/10/19.jsonl"].decode("utf-8").splitlines()
check("the archiver writes: 3 events into the blobs of their 2 days, one JSON line each",
      r["count"] == 3 and r["blobs"] == 2 and r["days"] == ["2026-10-19", "2026-10-20"] and len(lines19) == 2
      and st.blobs["events/2026/10/20.jsonl"].decode("utf-8").count("\n") == 1)
check("each line is the event as stored, without the Cosmos system fields (_rid _self _etag _attachments _ts _lsn)",
      json.loads(lines19[0]) == {k: v for k, v in docs[0].items() if not k.startswith("_")} and all("_rid" not in l and "_lsn" not in l for l in lines19))
check("non-ASCII text stays as written (UTF-8)", "é" in lines19[0])
check("lag = now minus the newest _ts of the batch, in seconds (02:30:00 - 00:10:02 = 8,398 s)", r["lag_seconds"] == 8398)
check("a blob is created once and only if missing, then appended to (never re-created)", st.created == ["events/2026/10/19.jsonl", "events/2026/10/20.jsonl"])
st2 = Store(); st2.blobs["events/2026/10/19.jsonl"] = b'{"id":"OLD"}\n'
A.archive_batch(docs[:1], st2, NOW)
check("an existing day's blob is appended to: what it held stays", st2.blobs["events/2026/10/19.jsonl"].startswith(b'{"id":"OLD"}\n') and st2.created == [])
big = [ev(i, "2026-10-19T10:00:00Z", E("2026-10-19T10:00:00Z")) for i in range(10)]
st3 = Store(); A.archive_batch(big, st3, NOW, limit=len(A.line_of(big[0])) * 3 + 5)
check("blocks never split a line and stay within the limit (10 lines, 3 a block -> 4 appends)",
      len(st3.calls) == 4 and all(sz <= len(A.line_of(big[0])) * 3 + 5 for _, sz in st3.calls)
      and all(json.loads(l) for l in st3.blobs["events/2026/10/19.jsonl"].decode().splitlines()))
check("an empty batch writes nothing and reports no lag", A.archive_batch([], Store(), NOW) == {"count": 0, "blobs": 0, "days": [], "lag_seconds": None, "version": A.VERSION})

# ---------------------------------------------------------------- a retry loses nothing
st4 = Store(fail_on=2)
raised = False
try:
    A.archive_batch(docs, st4, NOW)
except IOError:
    raised = True
check("a failed append raises (the trigger's retry policy then runs the whole batch again)", raised)
A.archive_batch(docs, st4, NOW)                              # the retry
counts = collections.Counter()
for name in st4.blobs: counts.update(A.ids_in(st4.read(name)))
check("after the retry every event is in the archive at least once - none lost", all(counts[d["id"]] >= 1 for d in docs))
check("the retry may duplicate (the first day's lines were appended twice)", counts["OBJ-1:0001"] == 2 and counts["OBJ-3:0001"] == 1)
cmp = A.compare([d["id"] for d in docs], counts)
check("the check counts unique ids: 3 in the store, 3 found, 2 duplicates, nothing missing -> ok",
      (cmp["store"], cmp["archive_unique"], cmp["duplicates"], cmp["missing"], cmp["result"]) == (3, 3, 2, 0, "ok"))

# ---------------------------------------------------------------- the daily check
cmp2 = A.compare(["A", "B", "B", "C"], collections.Counter({"A": 2, "Z": 1}))
check("a missing event fails the check, however many duplicates there are (A twice; B and C missing; Z is another day's)",
      (cmp2["store"], cmp2["archive_unique"], cmp2["duplicates"], cmp2["missing"], cmp2["missing_ids"], cmp2["result"]) == (3, 1, 1, 2, ["B", "C"], "fail"))
check("the previous UTC day and its bounds in _ts seconds", A.previous_day(NOW) == datetime.date(2026, 10, 19)
      and A.day_bounds(datetime.date(2026, 10, 19)) == (E("2026-10-19T00:00:00Z"), E("2026-10-20T00:00:00Z")) == (1792368000, 1792454400))
late = ev(9, "2026-09-01T09:00:00Z", E("2026-10-19T10:30:00Z"))            # dated 1 Sept, written on 19 Oct (an import with history)
st5 = Store(); A.archive_batch(docs[:2] + [late], st5, NOW)
asked = []
def query(start, end):
    asked.append((start, end))
    return [{"id": d["id"], "ts": d["ts"], "_ts": d["_ts"]} for d in docs[:2] + [late] if start <= d["_ts"] < end]
r5 = A.check_day(datetime.date(2026, 10, 19), query, st5.read)
check("the check reads what was WRITTEN that day (by _ts) and finds an event dated earlier in its own day's blob",
      asked == [(1792368000, 1792454400)] and r5["store"] == 3 and r5["missing"] == 0 and r5["result"] == "ok" and r5["blobs"] == 2 and r5["day"] == "2026-10-19")
del st5.blobs["events/2026/09/01.jsonl"]
r6 = A.check_day(datetime.date(2026, 10, 19), query, st5.read)
check("a missing blob means missing events: the check fails and names them", r6["result"] == "fail" and r6["missing_ids"] == ["OBJ-9:0001"])
check("the query the check runs reads id, ts and _ts in a _ts window", A.QUERY == "SELECT c.id, c.ts, c._ts FROM c WHERE c._ts >= @start AND c._ts < @end")

# ---------------------------------------------------------------- function_app.py registers the archive only when it is on
class Any:
    def __init__(self, *a, **k): pass
    def __getattr__(self, name): return Any()
    def __call__(self, *a, **k): return Any()
class StubApp:
    def __init__(self, *a, **k): self.registered = []
    def __getattr__(self, kind):
        def factory(*a, **kw):
            def deco(f):
                self.registered.append((kind, getattr(f, "__name__", "?"), kw)); return f
            return deco
        return factory
def load_app(env):
    saved = {k: sys.modules.get(k) for k in ("azure", "azure.functions", "azure.durable_functions", "function_app")}
    azure = types.ModuleType("azure"); fmod = types.ModuleType("azure.functions"); dmod = types.ModuleType("azure.durable_functions")
    fmod.__getattr__ = lambda name: Any(); dmod.__getattr__ = lambda name: Any(); dmod.DFApp = StubApp
    azure.functions = fmod; azure.durable_functions = dmod
    sys.modules.update({"azure": azure, "azure.functions": fmod, "azure.durable_functions": dmod}); sys.modules.pop("function_app", None)
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        mod = importlib.import_module("function_app")
        return mod.app.registered
    finally:
        for k, v in old.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        for k, v in saved.items():
            if v is None: sys.modules.pop(k, None)
            else: sys.modules[k] = v
off = load_app({})
on = load_app({"EVENT_ARCHIVE_ENABLED": "1"})
names_off = {f for _, f, _ in off}; names_on = {f for _, f, _ in on}
check("inert when disabled: function_app.py registers neither archive_events nor archive_check (the publishing sequence is unchanged)",
      "archive_events" not in names_off and "archive_check" not in names_off and "publish_scan" in names_off and names_on - names_off == {"archive_events", "archive_check"})
trig = [kw for kind, f, kw in on if f == "archive_events" and kind == "cosmos_db_trigger"]
check("enabled: the change feed of 'events', identity connection ARCHIVE_COSMOS, lease container 'leases' (never created by the trigger), from the beginning",
      len(trig) == 1 and trig[0].get("connection") == "ARCHIVE_COSMOS" and trig[0].get("container_name") == "events" and trig[0].get("database_name") == "museum"
      and trig[0].get("lease_container_name") == "leases" and trig[0].get("create_lease_container_if_not_exists") is False and trig[0].get("start_from_beginning") is True)
retry = [kw for kind, f, kw in on if f == "archive_events" and kind == "retry"]
check("enabled: the trigger retries a failed batch without limit (fixed delay, max_retry_count -1)", retry == [{"strategy": "fixed_delay", "max_retry_count": "-1", "delay_interval": "00:00:30"}])
timer = [kw for kind, f, kw in on if f == "archive_check" and kind == "timer_trigger"]
check("enabled: the daily check at 02:30 UTC by default (ARCHIVE_CHECK_SCHEDULE)", len(timer) == 1 and timer[0].get("schedule") == "0 30 2 * * *")
on2 = load_app({"EVENT_ARCHIVE_ENABLED": "1", "ARCHIVE_CHECK_SCHEDULE": "0 0 4 * * *"})
check("the schedule is a setting", [kw.get("schedule") for kind, f, kw in on2 if f == "archive_check" and kind == "timer_trigger"] == ["0 0 4 * * *"])
src = open(os.path.join(FUNCS, "function_app.py"), encoding="utf-8").read()
check("a failed batch is logged (EventArchiveFailed) and raised again; a done batch is logged (EventArchived); the check logs EventArchiveCheck",
      'log("EventArchiveFailed", None' in src and "            raise\n" in src and 'log("EventArchived", None, **r)' in src and src.count('log("EventArchiveCheck", None') == 2)
check("the archive uses the archiver's identity (ARCHIVER_CLIENT_ID), not the sequence's", "managed_identity_client_id=cid" in src and 'os.environ.get("ARCHIVER_CLIENT_ID")' in src)
check("requirements: the blob client the archive writes with", "azure-storage-blob" in open(os.path.join(FUNCS, "requirements.txt"), encoding="utf-8").read())
check("event_archive.py imports no Azure SDK at load (the demo's app imports it inert)",
      not [l for l in open(os.path.join(FUNCS, "event_archive.py"), encoding="utf-8").read().splitlines() if l.startswith(("import azure", "from azure"))])

# ---------------------------------------------------------------- the dev-box export is a manual tool now (data/nightly_export.ps1)
_ps = open(os.path.join(os.path.dirname(os.path.dirname(FUNCS)), "data", "nightly_export.ps1"), encoding="utf-8").read()
_ps_code = "\n".join(l for l in _ps.splitlines() if not l.lstrip().startswith("#"))
check("the export tool schedules nothing: no -Register switch, no scheduled-task command", "$Register" not in _ps_code and "Register-ScheduledTask" not in _ps_code
      and "New-ScheduledTask" not in _ps_code and "[switch]$DryRun" in _ps_code)
check("its header says why: a backup must not depend on a person's machine", "A backup must not depend on a person's machine" in _ps)
check("its success line and log never say nightly (EXPORT OK, backup\\export.log)", 'EXPORT OK: {0} events' in _ps_code and "backup\\export.log" in _ps_code and "NIGHTLY" not in _ps_code)
check("dates and numbers in the invariant culture; the blob list always an array; a missing manifest stops it",
      "CultureInfo]::InvariantCulture" in _ps_code and "$remote = @(az storage blob list" in _ps_code and "no manifest among that day's files" in _ps_code)

socket.socket.connect = _real_connect
check(f"no network: {len(_net)} connection attempt(s)", not _net)
print(f"\n{n[0]} checks, {len(failures)} failure(s)")
sys.exit(1 if failures else 0)
