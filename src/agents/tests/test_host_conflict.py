"""Offline checks for the host's write after another writer took the number.
Run: python src/agents/tests/test_host_conflict.py

Seen live on 21 Oct (14:14-14:16 UTC, three new objects): while Trace was still searching, another writer added an event to the
same object; Trace's event then asked for the same number (Conflict, 409) and the pass's AssistantsCompleted after it too, so
the Workbench showed no time for the pass. The host now reads the object again and writes on the next free number. The
ledger stays append-only: nothing is overwritten, nothing is written twice.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.dirname(HERE)
sys.path.insert(0, AGENTS)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(AGENTS)), "data"))
for _k in ("TRACE_ENABLED", "TRACE_SOURCES", "TRACE_RETRY_SCHEDULE", "SOURCES_VIA_GATEWAY", "APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY",
           "FOLIO_READ_IMAGES", "FOLIO_WITHHOLD", "FOLIO_AGENT_NAME", "FOLIO_AGENT_ID", "FOUNDRY_PROJECT_ENDPOINT", "LICENSING_ENABLED",
           "CACHET_CONFIRM_FIRST_PD", "AUTHORITIES_FILE", "SEARCH_RESEARCH_ENDPOINT", "SEARCH_RESEARCH_INDEX",
           "LOUPE_JUDGE", "TRACE_MODEL", "TRACE_AGENT_NAME"):
    os.environ.pop(_k, None)
for _m in ("azure.search.documents", "azure.ai.projects"):
    sys.modules[_m] = None
try:
    import load_events  # noqa: F401
except Exception:
    import types
    stub = types.ModuleType("load_events")
    stub.get_container = lambda create=False: (_ for _ in ()).throw(RuntimeError("offline"))
    stub.now_iso = lambda: "2026-10-21T14:14:17+00:00"
    sys.modules["load_events"] = stub

import host  # noqa: E402

failures = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        failures.append(name)


class CosmosResourceExistsError(Exception):          # the SDK's name and status, without the SDK
    status_code = 409


class Store:
    """An append-only store: an id that exists is refused with a 409, as Cosmos DB refuses it."""
    def __init__(self, rows):
        self.rows = [dict(r) for r in rows]; self.creates = 0; self.queries = 0
    def create_item(self, ev):
        self.creates += 1
        if any(r["id"] == ev["id"] for r in self.rows):
            raise CosmosResourceExistsError("Entity with the specified id already exists in the system.")
        self.rows.append(dict(ev))
    def query_items(self, q, **kw):
        self.queries += 1
        ref = (kw.get("parameters") or [{}])[0].get("value")
        return [dict(r) for r in self.rows if r.get("objectId") == ref]


def ev(ref, seq, typ, actor="system"):
    return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": typ, "ts": f"2026-10-21T14:13:{seq:02d}Z", "actor": {"type": actor}, "payload": {}}


REF = "MNAR-2026.21.1"
base = [ev(REF, 1, "MetadataImported"), ev(REF, 2, "AssistantsRequested", "person"), ev(REF, 3, "MetadataProposed", "agent")]

# 1 - no other writer: as before - the next number, one create, no extra read
s = Store(base); events = [dict(e) for e in base]
out = host.write_agent_event(s, REF, events, "ProposalChecked", {"type": "agent", "id": "loupe"}, {"verdict": "clear"})
check("no conflict: the next number (4), one create, no extra read, the caller's list gains it",
      out["seq"] == 4 and out["id"] == f"{REF}:0004" and s.creates == 1 and s.queries == 0 and events[-1]["seq"] == 4)

# 2 - the publishing sequence wrote 4 after the host read the object: the host reads again and writes 5
s = Store(base + [ev(REF, 4, "PublicationBlocked")]); events = [dict(e) for e in base]
out = host.write_agent_event(s, REF, events, "ProvenanceAssessed", {"type": "agent", "id": "trace"}, {"grade": "incomplet"})
check("a conflict: the object read again, the event written on the next free number (5), two creates",
      out["seq"] == 5 and out["id"] == f"{REF}:0005" and s.creates == 2 and s.queries == 1)
check("the other writer's event is untouched (append-only: nothing overwritten)",
      [r["type"] for r in s.rows if r["seq"] == 4] == ["PublicationBlocked"] and len([r for r in s.rows if r["seq"] == 5]) == 1)
check("the caller's list follows the store: it holds the other writer's 4 and the host's 5, in order",
      [e["seq"] for e in events] == [1, 2, 3, 4, 5] and events[3]["type"] == "PublicationBlocked")
done = host.write_agent_event(s, REF, events, "AssistantsCompleted", {"type": "agent", "id": "host"}, {"total_s": 31.9})
check("the pass's completion after it takes 6 at once - the page's time for the pass is written",
      done["seq"] == 6 and done["type"] == "AssistantsCompleted" and s.creates == 3)

# 3 - several numbers taken while the host waited: it reads again each time, within its tries
s = Store(base + [ev(REF, 4, "PublicationBlocked"), ev(REF, 5, "PublicationBlocked")]); events = [dict(e) for e in base]
out = host.write_agent_event(s, REF, events, "ProvenanceAssessed", {"type": "agent", "id": "trace"}, {"grade": "incomplet"})
check("two numbers taken: written on 6", out["seq"] == 6 and len(s.rows) == 6)

# 4 - not a conflict: the error goes on exactly as before (no read, no retry)
class Down(Store):
    def create_item(self, ev):
        self.creates += 1
        raise RuntimeError("the store is unreachable")
s = Down(base); events = [dict(e) for e in base]
try:
    host.write_agent_event(s, REF, events, "ProposalChecked", {"type": "agent", "id": "loupe"}, {}); raised = False
except RuntimeError:
    raised = True
check("another error is raised as before - no read again, no retry", raised and s.creates == 1 and s.queries == 0 and len(events) == 3)

# 5 - a store that keeps refusing: the host stops after its tries and raises (never loops)
class Busy(Store):
    def create_item(self, ev):
        self.creates += 1
        raise CosmosResourceExistsError("taken")
s = Busy(base); events = [dict(e) for e in base]
try:
    host.write_agent_event(s, REF, events, "ProposalChecked", {"type": "agent", "id": "loupe"}, {}); raised = False
except CosmosResourceExistsError:
    raised = True
check("a number refused every time: four tries, then the conflict is raised", raised and s.creates == 4)

# 6 - the allow-list still comes first
s = Store(base); events = [dict(e) for e in base]
try:
    host.write_agent_event(s, REF, events, "Published", {"type": "agent", "id": "x"}, {}); raised = False
except PermissionError:
    raised = True
check("the allow-list first: an assistant still may not write Published, and nothing is written", raised and s.creates == 0)

# 7 - the same event already in the store (a create that landed before its answer was lost): returned, not written twice
s = Store(base); events = [dict(e) for e in base]
first = host.write_agent_event(s, REF, [dict(e) for e in base], "ProposalChecked", {"type": "agent", "id": "loupe"}, {"verdict": "clear"})
class Echo(Store):
    pass
s2 = Echo(s.rows)
calls = {"n": 0}
def build(evs):
    calls["n"] += 1
    return dict(first) if calls["n"] == 1 else {**first, "id": f"{REF}:0099", "seq": 99}
out = host.create_event(s2, REF, events, build)
check("the store already holds this very event: it is returned, nothing written twice", out["seq"] == first["seq"] and len(s2.rows) == len(s.rows) and calls["n"] == 1)

# 8 - the code: every assistant write of the pass goes through create_event
src = open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()
check("host.py: write_agent_event, Cachet's rights decision and the licence issued by rule are written through create_event",
      "return create_event(container, ref, events, build)" in src and src.count("create_event(container, ref, events, build)") >= 3)

print(f"{11 - len(failures)} ok, {len(failures)} failed")
sys.exit(1 if failures else 0)
