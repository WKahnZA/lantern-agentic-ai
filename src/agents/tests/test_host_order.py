"""Offline checks for the order the agent host serves waiting objects in (unit 46b, host v0.8.5, 22 Oct 2026).
Run: python src/agents/tests/test_host_order.py

Alex, 22 Oct 14:04, on whether a curator's own "ask the assistants" goes ahead of the queued bulk proposals: "it probably
should". Before v0.8.5 the listener served every waiting object in reference order and ran the whole list before it looked
again, so a curator's request could wait behind up to 20 bulk objects (PROPOSALS_MAX_BACKLOG). Now:
  1. people's own requests first, then the bulk queue's (payload.via "bulk-queue"), each oldest request first;
  2. before each bulk object a light look reads only the requests written since (the store's _ts) and serves any person's first;
  3. a store that does not answer never stops the listener.
No Azure, no model: the store is a stand-in that answers the host's three queries the way Cosmos DB does (rows in no
particular order, a projection that leaves out an absent payload.via), and the assistants are a stand-in that takes 18 s
of the store's clock per object (Folio's p95 at the bulk sizing, docs/bulk-intake.md) and writes the answer events.
"""
import datetime, io, os, sys, contextlib

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.dirname(HERE)
sys.path.insert(0, AGENTS)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(AGENTS)), "data"))
for _k in ("TRACE_ENABLED", "TRACE_SOURCES", "TRACE_RETRY_SCHEDULE", "SOURCES_VIA_GATEWAY", "APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY",
           "APIM_MODELS_URL", "FOLIO_READ_IMAGES", "FOLIO_WITHHOLD", "FOLIO_AGENT_NAME", "FOLIO_AGENT_ID", "FOUNDRY_PROJECT_ENDPOINT",
           "LICENSING_ENABLED", "CACHET_CONFIRM_FIRST_PD", "AUTHORITIES_FILE", "SEARCH_RESEARCH_ENDPOINT", "SEARCH_RESEARCH_INDEX",
           "LOUPE_JUDGE", "TRACE_MODEL", "TRACE_AGENT_NAME", "APPLICATIONINSIGHTS_CONNECTION_STRING"):
    os.environ.pop(_k, None)
for _m in ("azure.search.documents", "azure.ai.projects"):
    sys.modules[_m] = None      # never the real client, installed or not
try:
    import load_events  # noqa: F401
except Exception:
    import types
    stub = types.ModuleType("load_events")
    stub.get_container = lambda create=False: (_ for _ in ()).throw(RuntimeError("offline"))
    stub.now_iso = lambda: "2026-10-22T12:00:00+00:00"
    sys.modules["load_events"] = stub

import host  # noqa: E402

failures = []; total = [0]


def check(name, cond):
    total[0] += 1
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        failures.append(name)


T0 = 1792670400                       # 22 Oct 2026 12:00:00 UTC, the store's clock in seconds
ANSWER_TYPES = ("AssistantsRequested", "MetadataProposed", "AssistantsCompleted")


def iso(at):
    return datetime.datetime.fromtimestamp(at, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Store:
    """The event store, as the host's three queries see it. `fail` makes the next N queries of a kind raise."""
    def __init__(self):
        self.events = []; self.clock = T0
        self.fail = {"poll": 0, "look": 0, "object": 0}
        self.calls = {"poll": 0, "look": 0, "object": 0, "other": 0}; self.look_rows = []

    def add(self, ref, typ, payload=None):
        seq = 1 + max((e["seq"] for e in self.events if e["objectId"] == ref), default=0)
        ev = {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": typ, "ts": iso(self.clock), "_ts": int(self.clock),
              "payload": dict(payload or {})}
        self.events.append(ev); return ev

    def ask(self, ref, bulk=False):
        """A request: the bulk queue's (bulk_intake.queue_proposals) or a person's (the Workbench)."""
        if bulk:
            return self.add(ref, "AssistantsRequested", {"assistants": ["folio", "cachet", "trace"], "reason": "bulk intake", "via": "bulk-queue"})
        return self.add(ref, "AssistantsRequested", {"reason": None, "after": "asked_again", "role": ["curator"]})

    @staticmethod
    def _row(e, fields):
        row = {k: e[k] for k in fields}
        if "via" in (e.get("payload") or {}):                     # Cosmos DB leaves an absent property out of a projection
            row["via"] = e["payload"]["via"]
        return row

    def query_items(self, q, parameters=None, **kw):
        kind = "poll" if q == host.WAITING_QUERY else "look" if q == host.NEWEST_QUERY else "object" if "c.objectId = @id" in q else "other"
        self.calls[kind] += 1
        if self.fail.get(kind):
            self.fail[kind] -= 1
            raise ConnectionError(f"the store did not answer ({kind})")
        if kind == "poll":
            return [self._row(e, ("objectId", "type", "seq", "ts", "_ts")) for e in reversed(self.events) if e["type"] in ANSWER_TYPES]
        if kind == "look":
            since = parameters[0]["value"]
            rows = [self._row(e, ("objectId", "seq", "ts", "_ts")) for e in reversed(self.events)
                    if e["type"] == "AssistantsRequested" and e["_ts"] >= since]
            self.look_rows.append(len(rows)); return rows
        if kind == "object":
            ref = parameters[0]["value"]
            return [dict(e) for e in self.events if e["objectId"] == ref]
        return []


def assistants(store, served, during=None, fail_on=()):
    """The stand-in for host.process: 18 s of the store's clock per object, then the proposal and the completion. `during`
    maps a ref to what people do while that object is in progress; `fail_on` lists refs whose run raises."""
    def run(container, ref):
        served.append(ref)
        store.clock += 9
        if during and ref in during:
            during[ref]()
        store.clock += 9
        if ref in fail_on:
            raise RuntimeError(f"{ref}: the model did not answer")
        store.add(ref, "MetadataProposed"); store.add(ref, "AssistantsCompleted")
    return run


def tick(store, served, during=None, fail_on=()):
    lines = []; err = io.StringIO()
    with contextlib.redirect_stderr(err):
        res = host.serve_waiting(store, run=assistants(store, served, during, fail_on), say=lines.append, clock=lambda: store.clock)
    return res, lines, err.getvalue()


def bulk_store(n=20, at=0):
    s = Store(); s.clock = T0 + at
    for i in range(1, n + 1):
        s.ask(f"B{i:02d}", bulk=True); s.clock += 1
    return s


BULK20 = [f"B{i:02d}" for i in range(1, 21)]

# 1 - a curator's request behind 20 bulk objects is served next
s = bulk_store(); served = []
res, lines, _ = tick(s, served, during={"B01": lambda: s.ask("P-1")})
check("1a a curator asks while the first of 20 bulk objects is in progress: served right after it, then the 19 others in order",
      served == ["B01", "P-1"] + BULK20[1:] and res["ahead"] == 1 and res["people"] == 1 and res["bulk"] == 20)
check("1b the curator waited for the object in progress only: one object (18 s of the store's clock), not the 19 queued after it",
      served.index("P-1") == 1)
s = bulk_store(); s.ask("P-2"); served = []
res, lines, _ = tick(s, served)
check("1c a curator's request already waiting at the poll goes first, though it is the newest request in the store",
      served == ["P-2"] + BULK20 and res["people"] == 1 and res["ahead"] == 0)
check("1d the waiting line names the lanes when the bulk queue has objects; pending=N stays first (the alert reads it)",
      lines[0] == "pending=21 (1 from people, 20 from the bulk queue)")
check("1e host.pending lists the same order: people first, then the bulk queue", host.pending(s) == [] and
      host.pending(bulk_store(3)) == ["B01", "B02", "B03"])

# 2 - two curators, in the order they asked
s = bulk_store(3); s.clock += 10; s.ask("Q-late-ref-A"); s.clock -= 5; s.ask("R-early-ref-Z"); s.clock += 5
served = []; tick(s, served)
check("2a two curators waiting at the poll: the earlier request first (not by reference), both ahead of the bulk queue",
      served == ["R-early-ref-Z", "Q-late-ref-A", "B01", "B02", "B03"])


def two_curators():
    s2.ask("Z-first"); s2.clock += 1; s2.ask("A-second")


s2 = bulk_store(3); served = []
res, _, _ = tick(s2, served, during={"B01": two_curators})
check("2b two curators ask while a bulk object is in progress: both before the next bulk object, in the order they asked",
      served == ["B01", "Z-first", "A-second", "B02", "B03"] and res["ahead"] == 2)

# 3 - the bulk queue in request order, not by reference
s = Store()
for ref in ("M-3", "A-1", "Z-2"):
    s.ask(ref, bulk=True); s.clock += 1
served = []; tick(s, served)
check("3a bulk objects are served oldest request first, not by reference (M-3, A-1, Z-2 as asked; v0.8.4 gave A-1, M-3, Z-2)",
      served == ["M-3", "A-1", "Z-2"])
s = Store(); s.ask("K-1", bulk=True); s.clock += 1; s.ask("C-9"); s.clock += 1; s.ask("D-1", bulk=True)
check("3b host.pending: people first, then the bulk queue, each oldest first", host.pending(s) == ["C-9", "K-1", "D-1"])
check("3c the order rests on each request's own time; a request without ts falls back on the store's _ts, and one with neither comes last",
      host.request_time({"ts": "2026-10-22T12:00:05Z"}) == T0 + 5 and host.request_time({"ts": "2026-10-22T14:00:05+02:00"}) == T0 + 5
      and host.request_time({"ts": "not a time", "_ts": T0 + 7}) == T0 + 7 and host.request_time({}) == float("inf"))

# 4 - re-requested objects
s = bulk_store(6); served = []
res, _, _ = tick(s, served, during={"B01": lambda: s.ask("B05")})
check("4a a curator asks again for a bulk object that is still waiting: it moves ahead, and is served once, not twice",
      served == ["B01", "B05", "B02", "B03", "B04", "B06"] and served.count("B05") == 1 and res["ahead"] == 1 and res["bulk"] == 5)
s = Store(); s.ask("D-1"); s.add("D-1", "MetadataProposed"); s.add("D-1", "AssistantsCompleted"); s.clock += 60
s.ask("B-1", bulk=True); s.clock += 1; s.ask("D-1")
check("4b an object answered earlier and asked again by a curator waits again, in the first lane", host.pending(s) == ["D-1", "B-1"])
s = Store(); s.ask("E-1", bulk=True); s.add("E-1", "MetadataProposed"); s.add("E-1", "AssistantsCompleted"); s.clock += 5; s.ask("E-1")
w = host.waiting_requests(s)
check("4c a bulk object already answered and asked again by a curator is a person's request now", [(x["ref"], x["bulk"]) for x in w] == [("E-1", False)])
s = bulk_store(2); served = []
tick(s, served, during={"B01": lambda: s.ask("B01")})
check("4d asked again while it is the object in progress: that run answers it (the waiting rule since v0.1), nothing runs twice",
      served == ["B01", "B02"])

# 5 - a store that does not answer never stops the listener
s = bulk_store(2); s.fail["poll"] = 1; served = []
res, lines, err = tick(s, served)
check("5a the poll fails: nothing served, nothing raised, the failure logged", served == [] and res["people"] == res["bulk"] == 0 and "did not answer (poll)" in err)
res, _, _ = tick(s, served)
check("5b the next poll serves as usual", served == ["B01", "B02"] and res["bulk"] == 2)
s = bulk_store(3); s.fail["look"] = 1; served = []
res, _, err = tick(s, served, during={"B01": lambda: s.ask("P-3")})
check("5c the light look fails once: the bulk object still runs, and the next look finds the curator's request written meanwhile",
      served == ["B01", "P-3", "B02", "B03"] and "did not answer (look)" in err)
s = bulk_store(3); served = []
res, _, err = tick(s, served, fail_on=("B01",))
check("5d an object whose run fails is logged and the next one runs", served == ["B01", "B02", "B03"] and res["failed"] == 1 and res["bulk"] == 2)
s = bulk_store(3); s.fail["object"] = 1; served = []
res, _, err = tick(s, served, during={"B01": lambda: s.ask("P-4")})
check("5e reading the curator's object fails: the bulk queue goes on, and the next poll serves the curator first",
      served == ["B01", "B02", "B03"] and "did not answer (object)" in err)
served2 = []; s.ask("B04", bulk=True); tick(s, served2)
check("5f ...the next poll: the curator's request first", served2[:1] == ["P-4"])

# 6 - the listener itself: a failed poll, then the next tick, until Ctrl+C
s = bulk_store(2); s.fail["poll"] = 1; served = []
orig = (host.get_container, host.process, host.time.sleep, sys.argv)
sleeps = []


def fake_sleep(n):
    sleeps.append(n)
    if len(sleeps) >= 2:
        raise KeyboardInterrupt


out, err = io.StringIO(), io.StringIO()
try:
    host.get_container = lambda create=False: s
    host.process = assistants(s, served)
    host.time.sleep = fake_sleep
    sys.argv = ["host.py", "--listen", "--interval", "0"]
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        host.main()
    ran = True
except BaseException as ex:                                    # noqa: BLE001 - any escape is the failure this check is about
    ran = repr(ex)
finally:
    host.get_container, host.process, host.time.sleep, sys.argv = orig
check("6a --listen: the first poll fails (logged), the second serves the bulk queue, and only Ctrl+C stops it",
      ran is True and served == ["B01", "B02"] and len(sleeps) == 2 and "stopped" in out.getvalue() and "did not answer (poll)" in err.getvalue())
check('6b the start-up line leads with the new version',
      out.getvalue().startswith(host.HOST_VERSION + " · ") and (host.HOST_VERSION.startswith("host-v0.8.5-") or (host.HOST_VERSION.startswith(("host-v0.8.6-", "host-v0.8.7-", "host-v0.8.8-"))
      and '# v0.8.5 line kept: HOST_VERSION = "host-v0.8.5-2026-10-22"' in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()
      and (host.HOST_VERSION.startswith("host-v0.8.6-") or '# v0.8.6 line kept: HOST_VERSION = "host-v0.8.6-2026-10-22"' in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read())
      and (not host.HOST_VERSION.startswith("host-v0.8.8-") or '# v0.8.7 line kept: HOST_VERSION = "host-v0.8.7-2026-10-22"' in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()))))

# 7 - the demonstration (no bulk queue) runs as before
s = Store(); s.ask("X-2"); s.clock += 1; s.ask("X-1"); served = []
res, lines, _ = tick(s, served)
check("7a no bulk queue: people's requests oldest first, the waiting line exactly pending=N, and no extra query",
      served == ["X-2", "X-1"] and lines[0] == "pending=2" and s.calls["look"] == 0 and s.calls["poll"] == 1)
s = Store(); served = []
res, lines, _ = tick(s, served)
check("7b nothing waiting: no line, nothing run", served == [] and lines == [])

# 8 - the light look reads only the newest requests
s = bulk_store(20); served = []
res, _, _ = tick(s, served, during={"B07": lambda: s.ask("P-5")})
check("8a the look asks only for requests written since the last look (the store's _ts), people's only, none from the bulk queue",
      "c._ts >= @since" in host.NEWEST_QUERY and "c.type = 'AssistantsRequested'" in host.NEWEST_QUERY and served[7] == "P-5")
check("8b twenty bulk objects and one curator: one look before each bulk object, each reading at most the newest second's rows (2 here), "
      "while the poll reads every request and answer",
      len(s.look_rows) == res["looks"] >= 20 and max(s.look_rows) <= 2 and sum(s.look_rows) < 2 * res["looks"])
src = open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()
check("8c the listener serves through serve_waiting; the trace retries, licences and revocations run after it as before",
      "served = serve_waiting(container)" in src and src.index("served = serve_waiting(container)") < src.index("for ref in pending_trace(container):")
      < src.index("for ref, req in pending_licences(container):"))
check("8d the v0.8.4 line is kept under the new version", '# v0.8.4 line kept: HOST_VERSION = "host-v0.8.4-2026-10-22"' in src)

print(f"{total[0] - len(failures)} ok, {len(failures)} failed")
sys.exit(1 if failures else 0)
