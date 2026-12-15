"""test_trace_check.py - unit 51 (20 Oct 2026): eval/trace_check.py (F-01, F-14) and eval/telemetry_names.py, offline.
No network, no az: az is a stand-in that answers in the shapes the log-analytics extension returns (row objects, values as text, as
eval/disclosure_count.py reads them on the dev box); the public page is a stand-in opener; every socket is refused and counted.
24b part F (21 Oct 2026, trace check v1.0.2): the question's last hop is the guide's event line in the app's log with the question's
trace id - logged, not stored, by design (ADR-003); the hop is named "event" (it was "event store": rewritten on purpose, marked).
24c (22 Oct 2026): eval/gateway_trace_probe.py v1.0 - does the gateway continue a trace it is given (one call with a known
traceparent, the gateway's record read back), and --hook, the header hook's state on the page and the host - offline, the same
stand-in az, a stand-in opener for the call and /health.
Run: python eval/tests/test_trace_check.py"""
import io, json, os, re, socket, sys, tempfile, types

HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE); REPO = os.path.dirname(EVAL)
sys.path.insert(0, EVAL)
_SOCK = []
def _no_socket(*a, **k):
    _SOCK.append(a[:1]); raise OSError("offline test: no network")
socket.create_connection = _no_socket; socket.getaddrinfo = _no_socket
import telemetry_names as tn                         # noqa: E402
import trace_check as tc                             # noqa: E402

PASSED, FAILED = [], []
def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("ok   " if cond else "FAIL ") + name)

# ---------------------------------------------------------------- 1 names from the repository, never made up
ENV = """| Item | Value |
|---|---|
| Subscription | ME-Test · `11111111-2222-3333-4444-555555555555` |
| Resource group | `rg-museum-demo` (kept) |
Compute foundation (`log-museum-demo-frc`, `appi-museum-demo-frc`) ... workspace ID `00000000-0000-0000-0000-000000000017`
`aif-museum-demo` (Foundry resource; not a CAF name) ... https://apim2-museum-demo-frc.azure-api.net ... `cosmos-museum-demo-frc`
the visitor app `ca-visitor-museum-demo-frc` · the host `ca-agents-museum-demo-frc` · keys `workbench-agents` (`apim-subscription-key`, read by
the host) and `visitor-guide` (`apim-visitor-key`, also the app's secret)
**Subscription** Old-Subscription · `99999999-9999-9999-9999-999999999999` · resource group `rg-old-demo` · France Central."""
N = tn.names_from_environment(ENV)
check("names: the subscription and the resource group from the header table (not the old subscription or group mentioned later)",
      N["subscription"] == "11111111-2222-3333-4444-555555555555" and N["resource_group"] == "rg-museum-demo")
check("names: the workspace and its ID, Application Insights, the gateway, the Foundry resource, the event store, both apps, both gateway keys",
      (N["workspace"], N["workspace_id"], N["app_insights"], N["gateway"], N["foundry"], N["event_store"], N["visitor_app"], N["agents_app"], N["guide_key"], N["agents_key"])
      == ("log-museum-demo-frc", "00000000-0000-0000-0000-000000000017", "appi-museum-demo-frc", "apim2-museum-demo-frc", "aif-museum-demo",
          "cosmos-museum-demo-frc", "ca-visitor-museum-demo-frc", "ca-agents-museum-demo-frc", "visitor-guide", "workbench-agents"))
try:
    tn.names_from_environment(ENV.replace("apim2-museum-demo-frc.azure-api.net", "x"))
    stopped = ""
except tn.NamesMissing as ex:
    stopped = str(ex)
check("names: one the page does not give stops the check, naming it - never a guess", stopped == "not found in docs/environment.md: gateway")
real = os.path.join(REPO, "docs", "environment.md")
if os.path.exists(real):
    R = tn.names_from_environment()
    check("names: the real docs/environment.md gives every one (subscription 00000000-…, rg-museum-demo, log-museum-demo-frc, apim2-museum-demo-frc)",
          R["subscription"].startswith("00000000") and R["resource_group"] == "rg-museum-demo" and R["gateway"] == "apim2-museum-demo-frc"
          and R["workspace"] == "log-museum-demo-frc" and R["guide_key"] == "visitor-guide")
else:
    check("names: (docs/environment.md not in this checkout - the fixture above stands for it)", True)
RO = tn.roles()
check("roles: read from the code that starts the telemetry - visitor-page and agent-host", RO == {"page": "visitor-page", "host": "agent-host"})
check("the public page: VISITOR_PAGE first, else the runners' own default", tn.visitor_page({"VISITOR_PAGE": "https://x.example/"}) == "https://x.example"
      and tn.visitor_page({}).startswith("https://ca-visitor-museum-demo-frc."))
check("times as KQL writes them (seven decimals, Z) are read to the microsecond", tc.iso(tc.parse_ts("2026-10-21T06:01:02.1234567Z")) == "2026-10-21T06:01:02.123456Z")

# ---------------------------------------------------------------- 2 a stand-in az
class P:
    def __init__(self, out, code=0, err=""): self.stdout, self.returncode, self.stderr = out, code, err
CALLS = []
def fake_az(script):
    """script(kql) -> rows (list of dicts) or an exception text."""
    def run(args, **kw):
        CALLS.append(args)
        if "--analytics-query" in args:
            kql = open(args[args.index("--analytics-query") + 1][1:], encoding="utf-8").read()
            rows = script(kql)
            if isinstance(rows, str):
                return P("", 1, rows)
            return P(json.dumps([dict({k: (v if v is None else str(v)) for k, v in r.items()}, TableName="PrimaryResult") for r in rows]))
        return P("", 1, "unexpected az call")
    return run
which = lambda name: "/usr/bin/az"
T0 = "2026-10-21T06:00:10.0000000Z"
def row(table, op, name, role, ms, at="2026-10-21T06:00:11.0000000Z", **kw):
    return {"SourceTable": table, "TimeGenerated": at, "OperationId": op, "Id": op + name[:3], "ParentId": op, "Name": name, "AppRoleName": role,
            "DurationMs": ms, "Success": "True", "ResultCode": kw.pop("rc", ""), "Url": kw.pop("url", None), "Target": kw.pop("target", None),
            "DependencyType": kw.pop("dtype", None), "Properties": json.dumps(kw.pop("props", {}))}
QUESTION = {"Chain": "question", "TimeGenerated": T0, "OperationId": "q1", "Id": "a", "DurationMs": 3120, "Success": "True",
            "Properties": json.dumps({"echo.outcome": "answered", "echo.cache": "miss", "visitor.lang": "fr"})}
FOLIO = {"Chain": "assistant", "TimeGenerated": "2026-10-21T05:40:00.0000000Z", "OperationId": "f1", "Id": "b", "DurationMs": 16800, "Success": "True",
         "Properties": json.dumps({"assistant.name": "Folio", "assistant.outcome": "ok"})}
GW = "https://apim2-museum-demo-frc.azure-api.net/models/openai/deployments/gpt-5.4/chat/completions?api-version=2024-10-21"
TODAY = [  # what the code makes likely today: every span its own trace, the gateway's call in a trace of its own, no event-store span
    row("AppDependencies", "q1", "question", "visitor-page", 3120, at=T0, props={"echo.outcome": "answered", "echo.cache": "miss"}),
    row("AppRequests", "p1", "POST /ask", "visitor-page", 3150, at="2026-10-21T06:00:09.9000000Z", rc="200"),
    row("AppRequests", "g1", "POST /models/openai/deployments/gpt-5.4/chat/completions", "apim2-museum-demo-frc francecentral", 2100, rc="200", url=GW),
    row("AppDependencies", "g1", "chat/completions", "apim2-museum-demo-frc francecentral", 2050, target="aif-museum-demo.openai.azure.com", dtype="HTTP"),
    row("AppDependencies", "f1", "Folio", "agent-host", 16800, at="2026-10-21T05:40:00.0000000Z", props={"assistant.outcome": "ok"})]
def script_for(trace_rows, anchors=(QUESTION, FOLIO)):
    def s(kql):
        if "withsource=SourceTable" in kql:
            return trace_rows
        if "top 10 by TimeGenerated asc" in kql:
            return [a for a in anchors if a["Chain"] == "question"]
        return [a for a in anchors if (a["Chain"] == "question" and "Name == 'question'" in kql) or (a["Chain"] == "assistant" and "Name == 'Folio'" in kql)]
    return s
TMP = tempfile.mkdtemp(prefix="trace-check-")
def run_main(args, script, **kw):
    out = io.StringIO(); old = sys.stdout; sys.stdout = out
    try:
        code = tc.main(args, run=fake_az(script), which=which, env={}, **kw)
    finally:
        sys.stdout = old
    return code, out.getvalue()

# ---------------------------------------------------------------- 3 today's likely chain: reported as measured
path = os.path.join(TMP, "t1.json")
code, said = run_main(["--out", path], script_for(TODAY))
doc = json.load(open(path, encoding="utf-8"))
qres = [r for r in doc["results"] if r["chain"] == "question"][0]; fres = [r for r in doc["results"] if r["chain"] == "assistant"][0]
check("measured, exit 0: the newest question and the newest Folio run, each with its operation id", code == 0 and qres["operation_id"] == "q1" and fres["operation_id"] == "f1")
check("the question's trace holds the guide only; the page's request, the gateway and the model are logged in the same seconds in other traces; the event, nowhere",
      qres["found"] == ["guide"] and qres["missing"] == ["visitor page", "gateway", "model", "event"]
      and qres["hops"]["visitor page"]["other_traces"] == 1 and qres["hops"]["gateway"]["other_traces"] == 1 and qres["hops"]["model"]["other_traces"] == 1
      and qres["hops"]["event"]["other_traces"] == 0)
check('F-01 NOT SHOWN, said plainly with the hops found and missing',
      qres["verdict"] == "F-01 NOT SHOWN - 1 of 5 hops in one trace (guide); missing: visitor page, gateway, model, event"
      and qres["verdict"] in said)
check("F-14 NOT SHOWN: the Folio run's trace holds the agent host only", fres["verdict"].startswith("F-14 NOT SHOWN - 1 of 4 hops in one trace (agent host)"))
check("one table on screen: each hop, in the trace or MISSING - 'logged in the same seconds in 1 other trace(s): not linked' or 'nothing logged in those seconds'",
      "MISSING - logged in the same seconds in 1 other trace(s): not linked" in said and "MISSING - nothing logged in those seconds" in said
      and "question (visitor-page)" in said and "answered, cache miss" in said)
_old_mod = os.path.join(tempfile.mkdtemp(prefix="tc-v110-"), "app_telemetry.py")   # [24b: rewritten on purpose] v1.1.0's construction, as a file
open(_old_mod, "w", encoding="utf-8").write('span = tracer.start_span(rec["name"], context=Context(), kind=k)\n')
_v110 = tc.construction(_old_mod)
os.remove(_old_mod); os.rmdir(os.path.dirname(_old_mod))
check("why, read from the code and printed apart: v1.1.0 started every span as a new trace, sent no trace header, wrote no event-store span; app telemetry v1.2.0 does all three, so the run prints no 'why'",
      _v110["new_trace_per_span"] is True and _v110["trace_header_sent"] is False and _v110["store_span"] is False and len(_v110["notes"]) == 3
      and doc["construction"]["new_trace_per_span"] is False and doc["construction"]["trace_header_sent"] is True and doc["construction"]["store_span"] is True
      and doc["construction"]["notes"] == [] and "why (read from the code, not measured):" not in said)
check("the file: trace_check JSON with the names it used (from docs/environment.md), the roles, the table", doc["tool"] == tc.VERSION and doc["names"]["gateway"] == "apim2-museum-demo-frc"
      and doc["roles"] == RO and doc["table"])
q = [a for a in CALLS if "--analytics-query" in a]
check("the queries go through az monitor log-analytics query, the KQL as @file, the workspace ID from docs/environment.md", q and q[0][1:4] == ["monitor", "log-analytics", "query"]
      and q[0][q[0].index("--analytics-query") + 1].startswith("@")
      and q[0][q[0].index("--workspace") + 1] == tn.names_from_environment()["workspace_id"])

# ---------------------------------------------------------------- 4 the whole chain, once the telemetry carries it
WHOLE = [row("AppRequests", "q1", "POST /ask", "visitor-page", 3150, at=T0, rc="200"),
         row("AppDependencies", "q1", "question", "visitor-page", 3120, at=T0, props={"echo.outcome": "answered", "echo.cache": "miss"}),
         row("AppRequests", "q1", "POST /models/...", "apim2-museum-demo-frc francecentral", 2100, rc="200", url=GW),
         row("AppDependencies", "q1", "chat/completions", "apim2-museum-demo-frc francecentral", 2050, target="aif-museum-demo.openai.azure.com"),
         row("AppDependencies", "q1", "visitor-events create", "visitor-page", 12, target="cosmos-museum-demo-frc.documents.azure.com", dtype="Azure DocumentDB")]
path2 = os.path.join(TMP, "t2.json")
code2, said2 = run_main(["--out", path2, "--chain", "question"], script_for(WHOLE))
d2 = json.load(open(path2, encoding="utf-8"))["results"][0]
check('the whole chain in one trace: F-01 SHOWN - 5 of 5 hops, each with its duration and result', code2 == 0 and d2["whole"] and d2["verdict"].startswith("F-01 SHOWN")
      and d2["hops"]["gateway"]["in_trace"][0]["result"].startswith("200") and d2["hops"]["event"]["in_trace"][0]["ms"] == 12.0 and d2["event"] == "stored")

# ---------------------------------------------------------------- 5 --question: one question asked, then traced; its words never written
class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False
class Opener:
    def __init__(self): self.sent = []
    def open(self, req, timeout=None):
        self.sent.append(req)
        return Resp(b'<section id="answer" class="answer-card answered" lang="fr">...</section>')
op = Opener(); polls = []
def delayed(kql):
    if "top 10 by TimeGenerated asc" in kql:
        polls.append(1)
        if len(polls) < 2:
            return []                                  # not in the workspace yet: the check waits and asks again
        return [dict(QUESTION, TimeGenerated=tc.iso(tc.datetime.datetime.now(tc.datetime.timezone.utc)), DurationMs=50)]
    return script_for(TODAY)(kql)
path3 = os.path.join(TMP, "t3.json")
code3, said3 = run_main(["--out", path3, "--question", "Qui a peint ce tableau ?", "--chain", "question"], delayed, opener=op, sleep=lambda s: None)
d3 = json.load(open(path3, encoding="utf-8"))
body = op.sent[0].data.decode() if op.sent else ""
check("--question: POST <page>/ask with q, lang=auto and ref, the cache bypassed, to VISITOR_PAGE or the runners' address", op.sent
      and op.sent[0].full_url.endswith("/ask") and "q=Qui+a+peint" in body and "lang=auto" in body and op.sent[0].headers.get("X-echo-cache") == "bypass")
check("--question: the span not there at first - the check waits and asks again, then traces it", code3 == 0 and len(polls) == 2 and d3["asked"]["outcome"] == "answered")
check("--question: the question's words are never written - its length only", "Qui a peint" not in json.dumps(d3, ensure_ascii=False) and d3["asked"]["chars"] == 24)

# ---------------------------------------------------------------- 6 not measured: said, nothing written
path4 = os.path.join(TMP, "t4.json")
code4, said4 = run_main(["--out", path4], lambda kql: "ERROR: Please run 'az login' to setup account.")
check("az refused: NOT MEASURED with the hint (sign in), exit 1, nothing written", code4 == 1 and "NOT MEASURED" in said4 and "az login" in said4 and not os.path.exists(path4))
code5, said5 = run_main(["--out", os.path.join(TMP, "t5.json")], script_for([], anchors=()))
check("no question and no Folio run in 7 days: NOT MEASURED, with what to check", code5 == 1 and "no question and no Folio run" in said5)
before = set(os.listdir(TMP))
code6, said6 = run_main(["--dry-run", "--out", os.path.join(TMP, "t6.json")], script_for(TODAY))
check("--dry-run: the queries and the az command printed; nothing asked, nothing written", code6 == 0 and "union withsource=SourceTable AppRequests, AppDependencies" in said6
      and "az monitor log-analytics query" in said6 and set(os.listdir(TMP)) == before)

# ---------------------------------------------------------------- 7 the hops, one by one
nm, rl = tn.names_from_environment(), RO
check("hops: the gateway is a request to <gateway>.azure-api.net; the model a call to the Foundry resource; a Cosmos DB call the question's event (stored) and the assistant's event store; the app's log line the question's event only",
      tc.hop_of(row("AppRequests", "x", "POST", "any", 1, url=GW), nm, rl, "question") == "gateway"
      and tc.hop_of(row("AppDependencies", "x", "c", "any", 1, target="aif-museum-demo.openai.azure.com"), nm, rl, "assistant") == "model"
      and tc.hop_of(row("AppDependencies", "x", "c", "any", 1, target="cosmos-museum-demo-frc.documents.azure.com"), nm, rl, "question") == "event"
      and tc.hop_of(row("AppDependencies", "x", "c", "any", 1, target="cosmos-museum-demo-frc.documents.azure.com"), nm, rl, "assistant") == "event store"
      and tc.hop_of({"SourceTable": "ContainerAppConsoleLogs_CL", "OperationId": "x", "Name": "AnswerServed"}, nm, rl, "question") == "event"
      and tc.hop_of({"SourceTable": "ContainerAppConsoleLogs_CL", "OperationId": "x", "Name": "AnswerServed"}, nm, rl, "assistant") is None
      and tc.hop_of(row("AppDependencies", "x", "Folio", "agent-host", 1), nm, rl, "question") is None)
src = "span = tracer.start_span(rec['name'], context=Context(), kind=1)\nfrom opentelemetry import propagate\npropagate.inject(headers)"
p = os.path.join(TMP, "tel.py"); open(p, "w").write(src)
check("the code check reads what it finds: a module that injects a trace header is said to send one", tc.construction(p)["trace_header_sent"] is True)
# ---------------------------------------------------------------- 8 v1.0.2 (24b part F): the guide's event line in the app's log is the last hop
def logline(op, typ="AnswerServed", at="2026-10-21T06:00:12.0000000Z", span="5f2c0e8a9b1d3e47"):
    return {"SourceTable": "ContainerAppConsoleLogs_CL", "TimeGenerated": at, "OperationId": op, "Id": span, "Name": typ,
            "AppRoleName": "ca-visitor-museum-demo-frc", "WrittenBy": "echo-v0.1.26"}
LOGQ = []
def script_logs(trace_rows, log_rows, anchors=(QUESTION, FOLIO)):
    base = script_for(trace_rows, anchors)
    def s(kql):
        if "ContainerAppConsoleLogs_CL" in kql:
            LOGQ.append(kql)
            return log_rows(len(LOGQ)) if callable(log_rows) else log_rows
        return base(kql)
    return s
LOGGED_FOUR = [x for x in WHOLE if "documents.azure.com" not in str(x.get("Target"))]   # the page, the guide, the gateway, the model - no store call
path7 = os.path.join(TMP, "t7.json")
code7, said7 = run_main(["--out", path7, "--chain", "question"], script_logs(LOGGED_FOUR, [logline("q1", "VisitorQuery"), logline("q1")]))
d7 = json.load(open(path7, encoding="utf-8"))["results"][0]
ev7 = d7["hops"]["event"]["in_trace"]
check("v1.0.2 the guide's event line in the app's log with the question's trace id is the event hop: F-01 SHOWN - the page, the guide, the "
      "gateway, the model and that line in one trace (5 of 5)", code7 == 0 and d7["whole"] and d7["verdict"] == "F-01 SHOWN - the whole chain in one trace (5 of 5 hops)"
      and [x["name"] for x in ev7] == ["VisitorQuery", "AnswerServed"] and ev7[0]["table"] == "ContainerAppConsoleLogs_CL" and ev7[0]["span"] == "5f2c0e8a9b1d3e47"
      and d7["event"] == "logged")
check("v1.0.2 the output says plainly that the event is logged, not stored, by design (ADR-003) - in its table and in one line of its own",
      "logged, not stored (ADR-003)" in said7 and "the guide's event is logged, not stored, by design (ADR-003)" in said7
      and "the app's log (ContainerAppConsoleLogs_CL), not to Cosmos DB" in said7 and "- found in this trace" in said7 and ev7[0]["result"] == "logged, not stored (ADR-003)")
kq = LOGQ[-1] if LOGQ else ""
check("v1.0.2 the log query: the visitor app named in docs/environment.md, lines with the question's trace id or in its seconds; it reads the type, "
      "the ids and the writer only - never the line's payload", "ContainerAppName_s == 'ca-visitor-museum-demo-frc'" in kq and "OperationId in ('q1')" in kq
      and "tostring(j.traceId)" in kq and "tostring(j.spanId)" in kq and "payload" not in kq
      and not re.search(r"project[^\n]*Log_s", kq) and kq.startswith("ContainerAppConsoleLogs_CL\n"))
path8 = os.path.join(TMP, "t8.json")
code8, said8 = run_main(["--out", path8, "--chain", "question"], script_logs(LOGGED_FOUR, [logline("")]))
d8 = json.load(open(path8, encoding="utf-8"))["results"][0]
check("v1.0.2 a line without the trace id (a page before v0.6.17) is not counted: F-01 NOT SHOWN - 4 of 5, the event logged in those seconds "
      "without a trace id, not linked", code8 == 0 and d8["verdict"] == "F-01 NOT SHOWN - 4 of 5 hops in one trace (visitor page, guide, gateway, model); missing: event"
      and d8["hops"]["event"]["untraced"] == 1 and "logged in those seconds without a trace id (1 line(s), a page before v0.6.17): not linked" in said8
      and "- none in this trace" in said8)
path9 = os.path.join(TMP, "t9.json")
code9, said9 = run_main(["--out", path9, "--chain", "question"], script_logs(LOGGED_FOUR, lambda n: "ERROR: Failed to resolve table 'ContainerAppConsoleLogs_CL'"))
d9 = json.load(open(path9, encoding="utf-8"))["results"][0]
check("v1.0.2 the app's log not readable: the chain is still measured (exit 0) - the event hop missing, and why said", code9 == 0
      and d9["missing"] == ["event"] and "the app's log (ContainerAppConsoleLogs_CL) could not be read" in said9 and d9["event"] == "not found")
LOGQ.clear(); op2, polls2 = Opener(), []
def delayed2(kql):
    if "top 10 by TimeGenerated asc" in kql:
        polls2.append(1)
        return [dict(QUESTION, TimeGenerated=tc.iso(tc.datetime.datetime.now(tc.datetime.timezone.utc)), DurationMs=50)]
    return script_logs(LOGGED_FOUR, lambda n: [] if n < 2 else [logline("q1")])(kql)
path10 = os.path.join(TMP, "t10.json")
code10, said10 = run_main(["--out", path10, "--question", "Qui a peint ce tableau ?", "--chain", "question"], delayed2, opener=op2, sleep=lambda s: None)
d10 = json.load(open(path10, encoding="utf-8"))["results"][0]
check("v1.0.2 with --question: the log can trail the traces - the check asks again for the question's line, then counts it", code10 == 0
      and len(LOGQ) == 2 and d10["event"] == "logged" and d10["whole"])
_page = os.path.join(TMP, "page_v0616.py"); open(_page, "w", encoding="utf-8").write("echo.default_emit(event)\n")
_c = tc.construction(page=_page)
check("v1.0.2 the code check reads the page too: a page whose event line carries no trace id is said (and v0.6.17's does)",
      _c["event_line_ids"] is False and any("without the request's trace id" in n for n in _c["notes"])
      and tc.construction()["event_line_ids"] is True and doc["construction"]["event_line_ids"] is True)
check("v1.0.2 --dry-run shows the log query too", "ContainerAppConsoleLogs_CL" in said6 and "logged, not stored, by design" in said6)
# ---------------------------------------------------------------- 9 v1.0.2 (24b part I): --agent trace - F-14 on a Trace run, through the gateway
TRACE_RUN = {"Chain": "assistant", "TimeGenerated": "2026-10-21T13:40:00.0000000Z", "OperationId": "t1", "Id": "c", "DurationMs": 9400, "Success": "True",
             "Properties": json.dumps({"assistant.name": "Trace", "assistant.outcome": "ok"})}
TRACE_ROWS = [row("AppDependencies", "t1", "Trace", "agent-host", 9400, at="2026-10-21T13:40:00.0000000Z", props={"assistant.outcome": "ok"}),
              row("AppRequests", "t1", "POST /models/...", "apim2-museum-demo-frc francecentral", 3100, at="2026-10-21T13:40:02.0000000Z", rc="200", url=GW),
              row("AppDependencies", "t1", "chat/completions", "apim2-museum-demo-frc francecentral", 3000, at="2026-10-21T13:40:02.0000000Z", target="aif-museum-demo.openai.azure.com"),
              row("AppDependencies", "t1", "cosmosdb create", "agent-host", 15, at="2026-10-21T13:40:09.0000000Z", target="cosmos-museum-demo-frc.documents.azure.com", dtype="Azure DocumentDB")]
TQ = []
def script_trace(trace_rows, runs=(TRACE_RUN,)):
    def s(kql):
        TQ.append(kql)
        if "withsource=SourceTable" in kql:
            return trace_rows
        return [r for r in runs if "Name == 'Trace'" in kql] + ([FOLIO] if "Name == 'Folio'" in kql else [])
    return s
path11 = os.path.join(TMP, "t11.json")
code11, said11 = run_main(["--out", path11, "--chain", "assistant", "--agent", "trace"], script_trace(TRACE_ROWS))
d11 = json.load(open(path11, encoding="utf-8"))
r11 = d11["results"][0]
check("v1.0.2 --agent trace: the assistant chain follows the newest Trace span (Name == 'Trace'), not Folio's: its agent host, gateway, model "
      "and event store in one trace - F-14 SHOWN (4 of 4)", code11 == 0 and any("Name == 'Trace'" in k for k in TQ) and not any("Name == 'Folio'" in k for k in TQ)
      and r11["operation_id"] == "t1" and r11["verdict"] == "F-14 SHOWN - the whole chain in one trace (4 of 4 hops)" and r11["hops"]["gateway"]["in_trace"]
      and r11["hops"]["agent host"]["in_trace"][0]["name"] == "Trace")
check("v1.0.2 --agent trace: the run is named on screen and in the file (assistant (Trace)); the default stays Folio's",
      "assistant (Trace): operation t1" in said11 and d11["agent"] == "Trace" and r11["agent"] == "Trace" and doc["agent"] == "Folio"
      and tc.parse_args([]).agent == "folio")
TQ.clear()
code12, said12 = run_main(["--out", os.path.join(TMP, "t12.json"), "--chain", "assistant", "--agent", "trace"], script_trace([], runs=()))
check("v1.0.2 --agent trace before's switch (no Trace run in 7 days): NOT MEASURED, saying 'no Trace run' - nothing written",
      code12 == 1 and "no question and no Trace run in the last 7 days" in said12 and not os.path.exists(os.path.join(TMP, "t12.json")))
code13, said13 = run_main(["--dry-run", "--agent", "trace", "--out", os.path.join(TMP, "t13.json")], script_trace(TRACE_ROWS))
check("v1.0.2 --agent trace --dry-run prints the Trace run's query", code13 == 0 and "the newest question and Trace run" in said13 and "Name == 'Trace'" in said13)
# ---------------------------------------------------------------- 24c the gateway trace probe (eval/gateway_trace_probe.py)
import gateway_trace_probe as gp                      # noqa: E402
TRACE24, SPAN24 = "1a" * 16, "2b" * 8
RAND24 = lambda n: bytes.fromhex(("1a" * 16) if n == 16 else ("2b" * 8))
SENT24, ASKED24 = [], []


class Resp24(io.BytesIO):
    status = 200
    def __enter__(self): return self
    def __exit__(self, *e): return False


class Opener24:
    def __init__(self, status=200, health=None): self.status, self.health_doc = status, health
    def open(self, req, timeout=None):
        if req.full_url.endswith("/health"):
            ASKED24.append(req.full_url)
            return Resp24(json.dumps(self.health_doc or {}).encode("utf-8"))
        SENT24.append({"url": req.full_url, "headers": {k.lower(): v for k, v in req.header_items()}, "body": json.loads(req.data.decode("utf-8"))})
        if self.status != 200:
            import urllib.error
            raise urllib.error.HTTPError(req.full_url, self.status, "Not Found", {}, None)
        return Resp24(b'{"choices": [{"message": {"content": "ok"}}]}')


def az24(polls, env=None, key="not-a-real-key-24c", hook_rows=None):
    """polls: the rows the workspace answers, one list per read; env: {app: [env entries]}."""
    state = {"n": 0}
    def run(args, **kw):
        CALLS.append(args)
        args = list(args[1:])                                     # after the az executable's path
        if args[:2] == ["rest", "--method"] and "listSecrets" in " ".join(args):
            return P(key + "\n") if key is not None else P("", 1, "ERROR: Please run 'az login' to setup account.")
        if args[:2] == ["containerapp", "show"]:
            app = args[args.index("--name") + 1]
            return P(json.dumps((env or {}).get(app, [])))
        if "--analytics-query" in args:
            kql = open(args[args.index("--analytics-query") + 1][1:], encoding="utf-8").read()
            if LOG24 in kql:
                rows = hook_rows or []
            else:
                rows = polls[min(state["n"], len(polls) - 1)]; state["n"] += 1
            return P(json.dumps([dict({k: (v if v is None else str(v)) for k, v in r.items()}, TableName="PrimaryResult") for r in rows]))
        return P("", 1, "unexpected az call")
    return run


LOG24 = "ContainerAppConsoleLogs_CL"
GWURL24 = "https://apim2-museum-demo-frc.azure-api.net/models/openai/deployments/gpt-5.4/chat/completions?api-version=2024-10-21"


def gwrow(op, parent, rc="200", url=GWURL24, at=None):
    return {"SourceTable": "AppRequests", "TimeGenerated": at or gp.iso(datetime_now24()), "OperationId": op, "Id": "r" + op[:6],
            "ParentId": parent, "Name": "POST /models/openai/deployments/gpt-5.4/chat/completions", "AppRoleName": "apim2-museum-demo-frc francecentral",
            "ResultCode": rc, "Url": url, "Target": None}


def deprow(op, parent):
    return {"SourceTable": "AppDependencies", "TimeGenerated": gp.iso(datetime_now24()), "OperationId": op, "Id": "d" + op[:6], "ParentId": parent,
            "Name": "chat/completions", "AppRoleName": "apim2-museum-demo-frc francecentral", "ResultCode": "200", "Url": None,
            "Target": "aif-museum-demo.openai.azure.com"}


def datetime_now24():
    import datetime as _d
    return _d.datetime.now(_d.timezone.utc)


def probe_main(args, run, opener=None, env=None):
    SLEPT24.clear()
    out = io.StringIO(); old = sys.stdout; sys.stdout = out
    try:
        code = gp.main(list(args) + ["--query-file", os.path.join(TMP, "probe.kql")], run=run, which=which, env=env if env is not None else {}, opener=opener or Opener24(),
                       sleep=lambda s: SLEPT24.append(s), rand=RAND24)
    finally:
        sys.stdout = old
    return code, out.getvalue()


SLEPT24 = []
CALLS.clear(); SENT24.clear()
c1, o1 = probe_main([], az24([[gwrow(TRACE24, SPAN24), deprow(TRACE24, "r" + TRACE24[:6])]]))
check("24c probe: one call through the gateway (the guide's route, the visitor-guide key read with listSecrets as deploy-visitor.ps1 "
      "reads it) with the traceparent the probe chose; the gateway's record has the probe's trace id - 'the gateway continues a trace "
      "it is given: yes', its parent the probe's span, the call to the model in the same trace; exit 0",
      c1 == 0 and len(SENT24) == 1 and SENT24[0]["url"] == GWURL24 and SENT24[0]["headers"]["traceparent"] == f"00-{TRACE24}-{SPAN24}-01"
      and SENT24[0]["headers"]["api-key"] == "not-a-real-key-24c"
      and any(a[1:3] == ["rest", "--method"] and a[a.index("--url") + 1].endswith(
          "/providers/Microsoft.ApiManagement/service/apim2-museum-demo-frc/subscriptions/visitor-guide/listSecrets?api-version=2022-08-01") for a in CALLS)
      and "the gateway continues a trace it is given: yes" in o1 and f"in trace {TRACE24}" in o1 and "= the probe's span" in o1
      and "the call to the model in the same trace: yes - aif-museum-demo.openai.azure.com" in o1)
check("24c probe: the key is never printed; the call's words are the probe's own (one message, never a visitor's), a few tokens",
      "not-a-real-key-24c" not in o1 and SENT24[0]["body"] == {"messages": [{"role": "user", "content": "Reply with the word ok."}], "max_completion_tokens": 32})
CALLS.clear(); SENT24.clear()
c2, o2 = probe_main([], az24([[gwrow("9c" * 16, "0" * 16)]]))
check("24c probe: the gateway's record of the call (same route, same result, in its seconds) is in another trace - 'no', with that "
      "trace and its parent, and what to do (gateway-logging.ps1, then -Apply); exit 0",
      c2 == 0 and "the gateway continues a trace it is given: no" in o2 and "9c" * 16 in o2 and "in 1 other trace(s)" in o2
      and "gateway-logging.ps1" in o2 and "-Apply" in o2)
CALLS.clear(); SENT24.clear()
c3, o3 = probe_main([], az24([[], [gwrow("77" * 16, "0" * 16, rc="429")], [gwrow(TRACE24, SPAN24)]]))
check("24c probe: the log trails - the probe reads again every 30 s until the gateway's record arrives; another caller's call in "
      "the same seconds with another result is not taken for the probe's",
      c3 == 0 and SLEPT24 == [30, 30] and "the gateway continues a trace it is given: yes" in o3)
CALLS.clear(); SENT24.clear()
c4, o4 = probe_main(["--wait", "60"], az24([[]]))
check("24c probe: nothing from the gateway within --wait - NOT MEASURED, said why and what to do; exit 1",
      c4 == 1 and "NOT MEASURED" in o4 and "after 60 s" in o4 and SLEPT24 == [30, 30])
CALLS.clear(); SENT24.clear()
c5, o5 = probe_main([], az24([[]], key=None))
check("24c probe: the key not readable (az not signed in) - NOT MEASURED with the hint, and nothing is sent",
      c5 == 1 and "NOT MEASURED" in o5 and "az login" in o5 and not SENT24)
CALLS.clear(); SENT24.clear()
c6, o6 = probe_main([], az24([[gwrow(TRACE24, SPAN24, rc="404")]]), opener=Opener24(status=404))
check("24c probe: a call the gateway refuses (HTTP 404) is still logged by it - the trace is read the same way, the result said",
      c6 == 0 and "HTTP 404" in o6 and "the gateway continues a trace it is given: yes" in o6)
CALLS.clear(); SENT24.clear()
c7, o7 = probe_main(["--dry-run"], az24([[]]))
check("24c probe --dry-run: the call (no key), the query and the az commands printed; nothing sent, nothing read",
      c7 == 0 and not SENT24 and not CALLS and "traceparent 00-<trace id>-<span id>-01" in o7 and "union withsource=SourceTable" in o7
      and "nothing sent, nothing read" in o7)
HOST_LINE = ("host-v0.8.4-2026-10-22 · model via the gateway apim2-museum-demo-frc.azure-api.net · deployment gpt-5.4 · photograph on · provenance on "
             "(rules) · cataloguing agent direct · telemetry on · trace header on (traceparent to apim2-museum-demo-frc.azure-api.net)")
HOOK_ROWS = [{"ContainerAppName_s": "ca-visitor-museum-demo-frc", "TimeGenerated": "2026-10-22T09:56:01Z", "RevisionName_s": "ca-visitor-museum-demo-frc--0000046",
              "Log_s": "visitor: telemetry on"},
             {"ContainerAppName_s": "ca-agents-museum-demo-frc", "TimeGenerated": "2026-10-22T09:57:01Z", "RevisionName_s": "ca-agents-museum-demo-frc--0000040",
              "Log_s": HOST_LINE}]
ENV24 = {"ca-visitor-museum-demo-frc": [{"name": "APIM_GATEWAY_URL", "value": "https://apim2-museum-demo-frc.azure-api.net"},
                                        {"name": "APIM_SUBSCRIPTION_KEY", "secretRef": "apim-visitor-key"},
                                        {"name": "APPLICATIONINSIGHTS_CONNECTION_STRING", "secretRef": "appi-connection"}],
         "ca-agents-museum-demo-frc": [{"name": "APIM_GATEWAY_URL", "value": "https://apim2-museum-demo-frc.azure-api.net"},
                                       {"name": "APIM_MODELS_URL", "value": "https://AIGW-museum.azure-api.net/staff/models"}]}
CALLS.clear(); SENT24.clear(); ASKED24.clear()
c8, o8 = probe_main(["--hook"], az24([[]], env=ENV24, hook_rows=HOOK_ROWS),
                    opener=Opener24(health={"version": "visitor-v0.6.17 · 21 Oct 2026", "telemetry": {"state": "on", "sent": 4, "dropped": 0, "failed": 0}}),
                    env={"VISITOR_PAGE": "https://fd.example/"})
check("24c probe --hook: read-only - each app's newest start-up line from the log workspace; the hook's state where the line says it "
      "(v1.2.1), 'not in this line' for a page before v0.6.18; the settings the hook reads, as hosts only (any case), the connection "
      "string as 'set' - never a value; what the code installs from them; /health; no model call",
      c8 == 0 and not SENT24 and ASKED24 == ["https://fd.example/health"]
      and "the hook:  not in this line - a version before app telemetry v1.2.1 does not print it" in o8
      and "the hook:  on (traceparent to apim2-museum-demo-frc.azure-api.net)" in o8
      and "APIM_GATEWAY_URL apim2-museum-demo-frc.azure-api.net · APIM_MODELS_URL not set · telemetry connection string set" in o8
      and "from these settings:  on (traceparent to apim2-museum-demo-frc.azure-api.net)" in o8
      and "APIM_MODELS_URL aigw-museum.azure-api.net" in o8 and "telemetry off (no connection string)" in o8
      and "apim-visitor-key" not in o8 and "appi-connection" not in o8
      and "trace header not reported (a page before v0.6.18)" in o8
      and "the hook on the visitor page: not printed by the running version - deploy the page v0.6.18" in o8)
HOOK_ROWS2 = [dict(HOOK_ROWS[0], Log_s="visitor: telemetry on · trace header on (traceparent to apim2-museum-demo-frc.azure-api.net)")]
c9, o9 = probe_main(["--hook"], az24([[]], env=ENV24, hook_rows=HOOK_ROWS2),
                    opener=Opener24(health={"version": "visitor-v0.6.18 · 22 Oct 2026", "telemetry": {"state": "on", "sent": 9, "dropped": 0, "failed": 0,
                                                                                                    "trace_header": "on (traceparent to apim2-museum-demo-frc.azure-api.net)"}}),
                    env={"VISITOR_PAGE": "https://fd.example/"})
check("24c probe --hook after v0.6.18: the page's line and /health say the hook's state; the host with no line in 14 days is said so",
      c9 == 0 and "the hook on the visitor page: on (traceparent to apim2-museum-demo-frc.azure-api.net)" in o9
      and "visitor-v0.6.18 · 22 Oct 2026 · telemetry on · trace header on (traceparent to apim2-museum-demo-frc.azure-api.net)" in o9
      and "start-up line:  none in the last 14 days" in o9)
_gp = open(os.path.join(EVAL, "gateway_trace_probe.py"), encoding="utf-8").read()
check('(note)',
      gp.VERSION == "gateway-trace-probe-v1.1-2026-10-22" and '# v1.0 line kept: VERSION = "gateway-trace-probe-v1.0-2026-10-22"' in _gp
      and "apim2-museum-demo-frc" not in _gp and "95dba476" not in _gp
      and "tn.names_from_environment()" in _gp and "dc.az(" in _gp)
check("offline: no socket was opened", not _SOCK)

print(f"\n{len(PASSED)} checks, {len(FAILED)} failure(s)")
sys.exit(1 if FAILED else 0)
