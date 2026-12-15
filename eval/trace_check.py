r"""trace_check.py - F-01 and F-14: one visitor question, and one assistant run, followed through Application Insights - v1.0, 20 Oct 2026
(unit 51, staged). Read-only: nothing in Azure changes (with --question, one question is asked on the public page, as a visitor would).

    Dev box, in <repo>\eval:
    python trace_check.py                              the newest visitor question and the newest Folio run, each traced
    python trace_check.py --question "<text>"          ask one new question on the public page first, then trace that one
    python trace_check.py --chain question             one chain only (question or assistant)
    python trace_check.py --agent trace                the assistant chain on the newest Trace run instead of Folio's - F-14 on a
                                                       chain through the gateway (once unit 52's switch is on: TRACE_AGENT_NAME not set)
    python trace_check.py --dry-run                    print the queries and the az commands; ask nothing, write nothing

WHAT IT SHOWS: the newest question (the visitor page's "question" span) and the newest Folio run (the agent host's "Folio" span), and
every request, dependency and span with the same operation id - one trace. Each is put on its hop:
    question chain    visitor page (the page's request) · guide (the question span) · gateway (a request to the gateway) ·
                      model (a call to the Foundry resource) · event (the guide's event line in the app's log with the question's
                      trace id - or a call to Cosmos DB, where a page stores the events)
    assistant chain   agent host (the Folio span) · gateway · model · event store (a call to Cosmos DB)
THE GUIDE'S EVENT IS LOGGED, NOT STORED, BY DESIGN (ADR-003): the visitor page writes the guide's events to the app's log
(ContainerAppConsoleLogs_CL), not to Cosmos DB. Since visitor page v0.6.17 each line carries the request's trace id and span id,
so the line with the question's trace id is the chain's last hop (v1.0.2, 21 Oct 2026, unit 24b part F; Alex 13:23: "Count the
log line"). Only the line's type, ids and writer are read - never its payload.
with its duration and result. A hop with nothing in the trace is said plainly - MISSING - with what the same seconds hold in OTHER
traces (logged but not linked) or that nothing was logged then. That is a finding, reported as measured.
WHY A HOP MAY BE MISSING (read from the code, printed apart from what was measured): src\agents\app_telemetry.py starts each span
on its own (a new trace per span) and sends no trace header with the guide's calls; the event store's calls are not traced.
(Until app telemetry v1.2.0, unit 24b, 21 Oct 2026: it nests the spans, sends traceparent to the gateway and writes event-store spans.)
WHERE: the log workspace and every name come from docs\environment.md; the role names from the code that starts the telemetry
(eval\telemetry_names.py). The query goes through az monitor log-analytics query (the "log-analytics" az extension), as
eval\disclosure_count.py does on this machine - the query written to a .kql file and passed as @file.
--question posts the text to <page>/ask (form fields q, lang=auto, ref) like eval\run_echo_questions.py, with the cache bypassed so the
guide reaches the model; the address is VISITOR_PAGE, else the runners' own default. The question's words are never written - the
telemetry never holds them either: the question's span is found by its time and its duration.
Writes eval\trace_check-<date>.json. Exit 0: measured (whatever the verdict) · 1: not measured. A log that cannot be read leaves
the event hop missing, said why - the rest is still measured.
"""
from __future__ import annotations
import argparse, datetime, json, os, re, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import disclosure_count as dc                      # noqa: E402  az, the workspace's answer, NotMeasured (the checker already run live)
import telemetry_names as tn                       # noqa: E402  every name from the repository

VERSION = "trace-check-v1.0.2-2026-10-21"   # v1.0.2 (21 Oct 2026, unit 24b parts F and I): the question's last hop is the guide's event line in the app's log with the question's trace id (logged, not stored, by design - ADR-003); the code check also reads whether the page's line carries the ids; --agent trace traces the newest Trace run (F-14 through the gateway)
# v1.0.1 line kept: VERSION = "trace-check-v1.0.1-2026-10-21"   # v1.0.1 (21 Oct 2026, unit 24b): the code check also reads whether the module writes an event-store span
REPO = os.path.dirname(HERE)
TELEMETRY = os.path.join(REPO, "src", "agents", "app_telemetry.py")
PAGE = os.path.join(REPO, "src", "visitor", "app", "main.py")
CHAINS = {"question": ("visitor page", "guide", "gateway", "model", "event"),
          "assistant": ("agent host", "gateway", "model", "event store")}
LOG_TABLE = "ContainerAppConsoleLogs_CL"           # v1.0.2: the app's log, where the visitor page writes the guide's events (ADR-003)
LOGGED = "logged, not stored (ADR-003)"
EVENT_NOTE = ("the guide's event is logged, not stored, by design (ADR-003): the visitor page writes the guide's events to the app's log "
              f"({LOG_TABLE}), not to Cosmos DB; the line with the question's trace id is the chain's last hop")
FLAG = {"question": "F-01", "assistant": "F-14"}
ASSISTANT = "Folio"
AGENTS = {"folio": "Folio", "trace": "Trace"}          # v1.0.2 (part I): --agent - whose newest run the assistant chain follows
LOOKBACK_DAYS = 7
MARGIN_S = 5.0
POLL_S = 20
UA = "trace-check/1.0 (Lantern)"


# ----------------------------------------------------------------------------- time
def parse_ts(v) -> datetime.datetime | None:
    """KQL's datetime as az returns it ('2026-10-20T14:01:02.1234567Z') -> an aware datetime (UTC)."""
    s = str(v or "").strip()
    m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.(\d+))?", s)
    if not m:
        return None
    frac = (m.group(3) or "0")[:6].ljust(6, "0")
    return datetime.datetime.strptime(f"{m.group(1)}T{m.group(2)}.{frac}", "%Y-%m-%dT%H:%M:%S.%f").replace(tzinfo=datetime.timezone.utc)


def iso(d: datetime.datetime) -> str:
    return d.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def props(v) -> dict:
    if isinstance(v, dict):
        return v
    try:
        p = json.loads(v) if v else {}
        return p if isinstance(p, dict) else {}
    except (TypeError, ValueError):
        return {}


# ----------------------------------------------------------------------------- the queries
def anchor_query(roles: dict, chains: tuple, since: datetime.datetime | None = None, days: int = LOOKBACK_DAYS, assistant: str = ASSISTANT) -> str:
    """The newest question span and the newest Folio span (or, after --question, the question spans since it was sent). v1.0.2:
    `assistant` - the run the assistant chain follows (Folio, or Trace with --agent trace)."""
    parts, names = [], []
    if "question" in chains:
        when = f"TimeGenerated >= datetime({iso(since)})" if since else f"TimeGenerated > ago({days}d)"
        order = "top 10 by TimeGenerated asc" if since else "top 1 by TimeGenerated desc"
        parts.append(f"let q = AppDependencies\n| where {when}\n| where AppRoleName == '{roles['page']}' and Name == 'question'\n"
                     f"| {order}\n| extend Chain = 'question';")
        names.append("q")
    if "assistant" in chains:
        parts.append(f"let a = AppDependencies\n| where TimeGenerated > ago({days}d)\n| where AppRoleName == '{roles['host']}' and Name == '{assistant}'\n"
                     "| top 1 by TimeGenerated desc\n| extend Chain = 'assistant';")
        names.append("a")
    return "\n".join(parts) + f"\nunion {', '.join(names)}\n| project Chain, TimeGenerated, OperationId, Id, DurationMs, Success, Properties"


def trace_query(anchors: list) -> str:
    """Everything with an anchor's operation id, and everything logged in an anchor's seconds (for 'logged but not linked')."""
    lo = min(a["start"] for a in anchors) - datetime.timedelta(hours=1)
    hi = max(a["end"] for a in anchors) + datetime.timedelta(hours=1)
    ops = ", ".join("'" + a["op"].replace("'", "") + "'" for a in anchors)
    wins = " or ".join(f"(TimeGenerated between (datetime({iso(a['start'] - datetime.timedelta(seconds=MARGIN_S))}) .. "
                       f"datetime({iso(a['end'] + datetime.timedelta(seconds=MARGIN_S))})))" for a in anchors)
    return ("union withsource=SourceTable AppRequests, AppDependencies\n"
            f"| where TimeGenerated between (datetime({iso(lo)}) .. datetime({iso(hi)}))\n"
            f"| where OperationId in ({ops}) or {wins}\n"
            "| project SourceTable, TimeGenerated, OperationId, Id, ParentId, Name, AppRoleName, DurationMs, Success, ResultCode, Url, Target,"
            " DependencyType, Properties\n| take 1000")


def events_query(anchors: list, app: str) -> str:
    """v1.0.2: the guide's event lines in the app's log - those with an anchor's trace id, and those written in an anchor's seconds
    (for 'logged but not linked'). Only the line's type, trace and span ids and writer are read, never its payload."""
    if not re.fullmatch(r"[a-z0-9-]+", app or ""):
        raise ValueError(f"not a container app name: {app!r}")
    lo = min(a["start"] for a in anchors) - datetime.timedelta(hours=1)
    hi = max(a["end"] for a in anchors) + datetime.timedelta(hours=1)
    ops = ", ".join("'" + a["op"].replace("'", "") + "'" for a in anchors)
    wins = " or ".join(f"(TimeGenerated between (datetime({iso(a['start'] - datetime.timedelta(seconds=MARGIN_S))}) .. "
                       f"datetime({iso(a['end'] + datetime.timedelta(seconds=MARGIN_S))})))" for a in anchors)
    return (f"{LOG_TABLE}\n"
            f"| where TimeGenerated between (datetime({iso(lo)}) .. datetime({iso(hi)}))\n"
            f"| where ContainerAppName_s == '{app}'\n"
            "| where Log_s has 'answerId'\n"
            "| extend j = parse_json(substring(Log_s, indexof(Log_s, '{')))\n"
            "| extend OperationId = tostring(j.traceId), Id = tostring(j.spanId), Name = tostring(j.type)\n"
            f"| where OperationId in ({ops}) or {wins}\n"
            f"| project SourceTable = '{LOG_TABLE}', TimeGenerated, OperationId, Id, Name, AppRoleName = ContainerAppName_s, WrittenBy = tostring(j.writtenBy)\n"
            "| take 1000")


def to_anchor(row: dict) -> dict | None:
    start = parse_ts(row.get("TimeGenerated"))
    ms = num(row.get("DurationMs")) or 0.0
    if start is None or not row.get("OperationId"):
        return None
    return {"chain": row.get("Chain"), "op": str(row["OperationId"]), "id": row.get("Id"), "start": start,
            "end": start + datetime.timedelta(milliseconds=ms), "ms": ms, "success": row.get("Success"), "props": props(row.get("Properties"))}


# ----------------------------------------------------------------------------- the hops
def hop_of(row: dict, names: dict, roles: dict, chain: str) -> str | None:
    table = str(row.get("SourceTable") or "")
    role = str(row.get("AppRoleName") or "")
    name = str(row.get("Name") or "")
    url = str(row.get("Url") or "").lower()
    target = (str(row.get("Target") or "") + " " + str(row.get("DependencyType") or "")).lower()
    if table == LOG_TABLE:                                      # v1.0.2: the guide's event line in the app's log
        return "event" if chain == "question" else None
    if role == roles["page"] and name == "question":
        return "guide" if chain == "question" else None
    if role == roles["page"] and table == "AppRequests":
        return "visitor page" if chain == "question" else None
    if role == roles["host"] and name in ("Folio", "Loupe", "Cachet", "Trace"):
        return "agent host" if chain == "assistant" else None
    if table == "AppRequests" and f"{names['gateway']}.azure-api.net" in url:
        return "gateway"
    if table == "AppDependencies" and (names["foundry"].lower() in target or any(h in target for h in (".openai.azure.com", ".services.ai.azure.com", ".cognitiveservices.azure.com"))):
        return "model"
    if table == "AppDependencies" and (names["event_store"].lower() in target or "documents.azure.com" in target or "documentdb" in target or "cosmos" in target):
        return "event" if chain == "question" else "event store"   # v1.0.2: a page that stores the guide's events
    return None


def result_of(row: dict) -> str:
    if row.get("SourceTable") == LOG_TABLE:
        return LOGGED
    rc, ok = str(row.get("ResultCode") or "").strip(), str(row.get("Success")).lower()
    p = props(row.get("Properties"))
    bits = [x for x in (p.get("echo.outcome"), p.get("echo.cache") and f"cache {p['echo.cache']}",
                        p.get("assistant.outcome") and f"outcome {p['assistant.outcome']}", p.get("loupe.verdict")) if x]
    head = rc or ("ok" if ok in ("true", "1") else ("failed" if ok in ("false", "0") else "-"))
    return head + (f" ({', '.join(bits)})" if bits else "")


def analyse(anchor: dict, rows: list, names: dict, roles: dict) -> dict:
    """One chain: the hops in the anchor's trace, and what the same seconds hold in other traces."""
    chain = anchor["chain"]
    lo = anchor["start"] - datetime.timedelta(seconds=MARGIN_S)
    hi = anchor["end"] + datetime.timedelta(seconds=MARGIN_S)
    hops = {h: {"in_trace": [], "other_traces": set(), "other_rows": 0, "untraced": 0} for h in CHAINS[chain]}
    for r in rows:
        h = hop_of(r, names, roles, chain)
        if h not in hops:
            continue
        if str(r.get("OperationId")) == anchor["op"]:
            hops[h]["in_trace"].append({"table": r.get("SourceTable"), "name": r.get("Name"), "role": r.get("AppRoleName"),
                                        "target": r.get("Target") or None, "ms": num(r.get("DurationMs")), "result": result_of(r),
                                        "at": iso(parse_ts(r.get("TimeGenerated"))) if parse_ts(r.get("TimeGenerated")) else None,
                                        **({"span": r.get("Id") or None} if r.get("SourceTable") == LOG_TABLE else {})})
        else:
            t = parse_ts(r.get("TimeGenerated"))
            if t is not None and lo <= t <= hi and not str(r.get("OperationId") or "").strip():
                hops[h]["untraced"] += 1                          # v1.0.2: a line without a trace id (a page before v0.6.17)
            elif t is not None and lo <= t <= hi:
                hops[h]["other_rows"] += 1
                hops[h]["other_traces"].add(str(r.get("OperationId")))
    found = [h for h in CHAINS[chain] if hops[h]["in_trace"]]
    missing = [h for h in CHAINS[chain] if not hops[h]["in_trace"]]
    out = {"chain": chain, "tracker": FLAG[chain], "operation_id": anchor["op"], "start": iso(anchor["start"]), "ms": anchor["ms"],
           "anchor": {k: anchor["props"].get(k) for k in ("echo.outcome", "echo.cache", "visitor.lang", "assistant.outcome") if anchor["props"].get(k)},
           "hops": {h: {"in_trace": v["in_trace"], "other_traces": len(v["other_traces"]), "other_rows": v["other_rows"], "untraced": v["untraced"]}
                    for h, v in hops.items()},
           "found": found, "missing": missing, "whole": not missing}
    out["verdict"] = (f"{FLAG[chain]} SHOWN - the whole chain in one trace ({len(found)} of {len(CHAINS[chain])} hops)" if not missing else
                      f"{FLAG[chain]} NOT SHOWN - {len(found)} of {len(CHAINS[chain])} hops in one trace ({', '.join(found) or 'none'}); "
                      f"missing: {', '.join(missing)}")
    if chain == "question":                                       # v1.0.2: said plainly, whatever the verdict
        ev = hops["event"]["in_trace"]
        out["event"] = ("logged" if any(x["table"] == LOG_TABLE for x in ev) else "stored" if ev else "not found")
    return out


# ----------------------------------------------------------------------------- why, from the code (printed apart from the measurement)
def construction(path: str = TELEMETRY, page: str = PAGE) -> dict:
    """What src/agents/app_telemetry.py does with traces: a new trace per span, a trace header sent or not. v1.0.2: and whether the
    visitor page's event line carries the request's trace id (src/visitor/app/main.py, v0.6.17)."""
    try:
        src = open(path, encoding="utf-8").read()
    except OSError:
        return {"read": False, "notes": ["src/agents/app_telemetry.py could not be read"]}
    new_trace = bool(re.search(r"start_span\([^)]*context=Context\(\)", src, re.S))
    header = bool(re.search(r"traceparent|propagate\.inject|TraceContextTextMapPropagator", src))
    store_span = bool(re.search(r'"db\.system"', src))           # v1.0.1: an event-store span on the module's list (app telemetry v1.2.0)
    try:
        line_ids = '"traceId"' in open(page, encoding="utf-8").read()   # v1.0.2: the page's event line carries the ids (v0.6.17)
    except OSError:
        line_ids = None
    notes = []
    if new_trace:
        notes.append("app_telemetry.py starts every span as a new trace (start_span(..., context=Context())): the page's request and its question "
                     "span cannot share a trace")
    if not header:
        notes.append("app_telemetry.py sends no trace header (traceparent) with the guide's or Folio's calls: the gateway starts a trace of its own")
    if not store_span:
        notes.append("no span is written for an event-store call (the module's list has none): the event store cannot appear in a trace")
    if line_ids is False:
        notes.append("the visitor page writes the guide's events to the log without the request's trace id (before v0.6.17): the event "
                     "line cannot be placed in a trace")
    return {"read": True, "new_trace_per_span": new_trace, "trace_header_sent": header, "store_span": store_span, "event_line_ids": line_ids,
            "notes": notes}


# ----------------------------------------------------------------------------- one question on the public page
def ask(page: str, question: str, opener=None, timeout: int = 120) -> dict:
    data = urllib.parse.urlencode({"q": question, "lang": "auto", "ref": ""}).encode("utf-8")
    req = urllib.request.Request(page.rstrip("/") + "/ask", data=data, headers={"User-Agent": UA, "X-Echo-Cache": "bypass"})
    opener = opener or urllib.request.build_opener()
    sent = datetime.datetime.now(datetime.timezone.utc)
    t0 = time.perf_counter()
    with opener.open(req, timeout=timeout) as r:
        body = r.read().decode("utf-8", "replace")
    secs = time.perf_counter() - t0
    m = re.search(r'<section id="answer" class="answer-card (answered|refused)"', body)
    return {"sent": sent, "seconds": secs, "outcome": m.group(1) if m else "error", "chars": len(question)}


def pick_question(rows: list, sent: datetime.datetime, seconds: float) -> dict | None:
    """The question span the page wrote for our question: started after we sent it, the duration closest to what we timed."""
    best = None
    for r in rows:
        a = to_anchor(dict(r, Chain="question"))
        if a is None or a["start"] < sent - datetime.timedelta(seconds=MARGIN_S) or a["ms"] / 1000.0 > seconds + MARGIN_S:
            continue
        if best is None or abs(a["ms"] / 1000.0 - seconds) < abs(best["ms"] / 1000.0 - seconds):
            best = a
    return best


# ----------------------------------------------------------------------------- the table
def table(results: list, names: dict) -> list:
    lines = [f"{'chain':<10} {'hop':<13} {'in trace':<9} {'what':<36} {'ms':>8}  result"]
    for res in results:
        for h in CHAINS[res["chain"]]:
            v = res["hops"][h]
            if v["in_trace"]:
                for i, x in enumerate(v["in_trace"]):
                    what = f"{x['name']} ({x['role'] or x['table']})"[:36]
                    ms = "-" if x["ms"] is None else f"{x['ms']:.0f}"
                    lines.append(f"{res['chain'] if i == 0 else '':<10} {h if i == 0 else '':<13} {'yes' if i == 0 else '':<9} {what:<36} {ms:>8}  {x['result']}")
            else:
                said = (f"MISSING - logged in the same seconds in {v['other_traces']} other trace(s): not linked" if v["other_traces"]
                        else f"MISSING - logged in those seconds without a trace id ({v['untraced']} line(s), a page before v0.6.17): not linked"
                        if v.get("untraced") else "MISSING - nothing logged in those seconds")
                lines.append(f"{res['chain']:<10} {h:<13} {'no':<9} {said}")
    return lines


def report(results: list, names: dict, built: dict, asked: dict | None) -> list:
    out = [f"== Trace check - {VERSION} - workspace {names['workspace']} ({names['workspace_id'] or 'id resolved by name'}) =="]
    if asked:
        out.append(f"asked one question on the page at {iso(asked['sent'])}: {asked['outcome']} in {asked['seconds']:.1f} s (the cache bypassed)")
    for res in results:
        a = res["anchor"]
        who = f" ({res['agent']})" if res.get("agent") else ""   # v1.0.2: whose run the assistant chain follows
        out.append(f"{res['chain']}{who}: operation {res['operation_id']} at {res['start']}, {res['ms']:.0f} ms" + (f" - {a}" if a else ""))
    out += table(results, names)
    out += [res["verdict"] for res in results]
    for res in results:                                           # v1.0.2: the event, said plainly
        if res["chain"] == "question":
            out.append(EVENT_NOTE + {"logged": " - found in this trace", "stored": " - this page stores them (COSMOS_ENDPOINT set): "
                                     "a Cosmos DB call in this trace", "not found": " - none in this trace"}[res["event"]])
            if res.get("event_note"):
                out.append("  " + res["event_note"])
    if built.get("notes"):
        out.append("why (read from the code, not measured):")
        out += ["  - " + n for n in built["notes"]]
    return out


# ----------------------------------------------------------------------------- main
def parse_args(argv):
    ap = argparse.ArgumentParser(description="F-01/F-14: one question and one assistant run followed through Application Insights (read-only)")
    ap.add_argument("--question", help="ask this question on the public page first, then trace it (the cache bypassed)")
    ap.add_argument("--chain", choices=("both", "question", "assistant"), default="both")
    ap.add_argument("--agent", choices=tuple(AGENTS), default="folio",
                    help="the assistant chain's run: Folio's (default) or Trace's - through the gateway once unit 52's switch is on (F-14)")
    ap.add_argument("--wait", type=int, default=300, help="with --question: seconds to wait for its span to reach the workspace (default 300)")
    ap.add_argument("--workspace", help="the workspace ID (default: docs/environment.md's, else VISITOR_LOG_WORKSPACE_ID, else resolved by name)")
    ap.add_argument("--out", default=None, help="the results file (default eval/trace_check-<date>.json)")
    ap.add_argument("--dry-run", action="store_true", help="print the queries and the az commands; ask nothing, write nothing")
    return ap.parse_args(argv)


def run_query(kql: str, ws: str, path: str, run=None, which=None) -> list:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(kql)
    raw = dc.az(dc.query_args(ws, path, None), run, which)
    try:
        return dc.rows_from(json.loads(raw or "[]"))
    except ValueError as ex:
        raise dc.NotMeasured(f"az's answer could not be read ({ex})", [], [raw[:300]])


def read_events(anchors: list, app: str, ws: str, path: str, run=None, which=None, wait_for: str | None = None, budget: int = 0,
                sleep=time.sleep) -> tuple:
    """v1.0.2: the guide's event lines for the question anchors. With wait_for (the asked question's operation id) it asks again
    every POLL_S seconds, within `budget`, until that line is there. Never fatal: a log that cannot be read is said, and the event
    hop is reported missing."""
    waited = 0
    while True:
        try:
            rows = run_query(events_query(anchors, app), ws, path, run, which)
        except dc.NotMeasured as ex:
            return [], f"the app's log ({LOG_TABLE}) could not be read: {ex}"
        if not wait_for or any(str(r.get("OperationId")) == wait_for for r in rows) or waited >= budget:
            return rows, None
        sleep(POLL_S); waited += POLL_S


def main(argv=None, run=None, which=None, env=None, now=None, opener=None, sleep=time.sleep) -> int:
    a = parse_args(argv)
    env = os.environ if env is None else env
    now = now or datetime.datetime.now(datetime.timezone.utc)
    out_path = a.out or os.path.join(HERE, f"trace_check-{now.strftime('%Y-%m-%d')}.json")
    kql_path = os.path.splitext(os.path.abspath(out_path))[0] + ".kql"
    chains = ("question", "assistant") if a.chain == "both" else (a.chain,)
    assistant = AGENTS[a.agent]
    try:
        names, roles = tn.names_from_environment(), tn.roles()
    except tn.NamesMissing as ex:
        print(f"NOT MEASURED: {ex}")
        return 1
    ws = a.workspace or names.get("workspace_id") or (env.get(dc.WORKSPACE_ENV) or "").strip()
    if a.dry_run:
        print(f"== dry run - {VERSION}: nothing asked, nothing written ==")
        print("names (docs/environment.md):", json.dumps(names))
        print("roles (the code):", json.dumps(roles))
        print(f"\n-- the newest question and {assistant} run:\n" + anchor_query(roles, chains, assistant=assistant))
        print("\n-- then everything in their traces and their seconds (operation ids filled in on a real run):")
        fake = [{"op": "<operation id>", "start": now, "end": now}]
        print(trace_query(fake))
        if "question" in chains:
            print("\n-- and the guide's event lines in the app's log (the question's last hop - logged, not stored, by design):")
            print(events_query(fake, names["visitor_app"]))
        print("\nthe az command:  az " + " ".join(dc.query_args(ws or "<workspace id>", kql_path, None)))
        if a.question:
            print(f"with --question: POST {tn.visitor_page(env)}/ask (q, lang=auto, ref; X-Echo-Cache: bypass)")
        return 0
    asked, waited, ev_note = None, 0, None
    try:
        if not ws:
            ws, _ = dc.resolve_workspace(None, env, run, which, names["resource_group"], names["workspace"])
        os.makedirs(os.path.dirname(kql_path), exist_ok=True)
        anchors = []
        if a.question:
            page = tn.visitor_page(env)
            try:
                asked = ask(page, a.question, opener)
            except Exception as ex:
                raise dc.NotMeasured(f"the page did not answer the question ({type(ex).__name__}: {str(ex)[:120]})", [f"is {page} up? the visitor page's /health"])
            waited = 0
            while True:
                rows = run_query(anchor_query(roles, ("question",), since=asked["sent"] - datetime.timedelta(seconds=MARGIN_S)), ws, kql_path, run, which)
                hit = pick_question(rows, asked["sent"], asked["seconds"])
                if hit or waited >= a.wait:
                    break
                sleep(POLL_S); waited += POLL_S
            if not hit:
                raise dc.NotMeasured(f"the question was {asked['outcome']}, but its span had not reached the workspace after {a.wait} s",
                                     ["run again in a few minutes without --question: it traces the newest question"])
            anchors.append(hit)
            if "assistant" in chains:
                anchors += [x for x in (to_anchor(r) for r in run_query(anchor_query(roles, ("assistant",), assistant=assistant), ws, kql_path, run, which)) if x]
        else:
            anchors = [x for x in (to_anchor(r) for r in run_query(anchor_query(roles, chains, assistant=assistant), ws, kql_path, run, which)) if x]
        if not anchors:
            raise dc.NotMeasured(f"no question and no {assistant} run in the last {LOOKBACK_DAYS} days in {names['workspace']}",
                                 ["are request traces on? the visitor page's log says 'visitor: telemetry on' at start-up"])
        rows = run_query(trace_query(anchors), ws, kql_path, run, which)
        qa = [x for x in anchors if x["chain"] == "question"]
        if qa:                                                    # v1.0.2: the guide's event lines (the log can trail the traces)
            ev_rows, ev_note = read_events(qa, names["visitor_app"], ws, kql_path, run, which,
                                           wait_for=qa[0]["op"] if a.question else None, budget=max(0, a.wait - waited), sleep=sleep)
            rows = rows + ev_rows
    except dc.NotMeasured as ex:
        print(f"NOT MEASURED: {ex}")
        for d in ex.detail:
            print(f"  az: {d}")
        for h in ex.hints:
            print(f"  -> {h}")
        print("  nothing written (the last results file, if any, is unchanged)")
        return 1
    results = [analyse(x, rows, names, roles) for x in anchors]
    for r in results:
        if r["chain"] == "assistant":
            r["agent"] = assistant
    for r in results:
        if r["chain"] == "question" and ev_note:
            r["event_note"] = ev_note
    missing_chain = [c for c in chains if c not in [r["chain"] for r in results]]
    built = construction()
    lines = report(results, names, built, asked)
    for c in missing_chain:
        lines.append(f"{FLAG[c]} NOT MEASURED - no {'question' if c == 'question' else assistant + ' run'} in the last {LOOKBACK_DAYS} days")
    doc = {"tool": VERSION, "run_at": iso(now), "names": names, "roles": roles, "workspace": ws, "agent": assistant, "results": results, "construction": built,
           "asked": ({"at": iso(asked["sent"]), "seconds": round(asked["seconds"], 2), "outcome": asked["outcome"], "chars": asked["chars"]} if asked else None),
           "not_measured": missing_chain, "table": lines}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, default=str)
    for ln in lines:
        print(ln)
    print(f"written {out_path} - keep the verdict lines")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    sys.exit(main())
