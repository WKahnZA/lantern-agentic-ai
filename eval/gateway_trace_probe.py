"""gateway_trace_probe.py - unit 24c (22 Oct 2026): does the gateway continue a trace it is given? Tracker F-01, live.

On 22 Oct (11:28 and 11:34 UTC) eval\\trace_check.py --question found the visitor page, the guide and the event in the question's
trace, and the gateway and the model "logged in the same seconds in 2 other trace(s): not linked". Either the page's calls carried
no traceparent header, or the gateway did not continue the trace the header named. This probe tells which, as a fact:

  python eval\\gateway_trace_probe.py            one call through the gateway with a traceparent the probe chose (the visitor-guide
                                                key, read the way infra\\deploy-visitor.ps1 reads it - listSecrets; never printed),
                                                then the log workspace is read until the gateway's record of that call arrives
                                                (--wait, default 420 s). It prints
                                                  the gateway continues a trace it is given: yes   (its record has the probe's trace id)
                                                  the gateway continues a trace it is given: no    (its record of the call is in another trace)
                                                with the ids it found.
  python eval\\gateway_trace_probe.py --hook     read-only: the header hook's state on the visitor page and the agent host - their
                                                newest start-up lines in the log workspace (app telemetry v1.2.1 prints "trace header
                                                on (traceparent to <host>)"), the page's /health (VISITOR_PAGE), and the settings the
                                                hook reads on both apps (APIM_GATEWAY_URL, APIM_MODELS_URL - their hosts only - and
                                                whether the telemetry connection string is set, never its value).
  python eval\\gateway_trace_probe.py --local    the page's half on this machine, with the real libraries and no Azure: the guide's
                                                own model client (echo_v0.default_ask: agent_framework, openai, httpx, on its model
                                                loop) and the answer cache's embeddings call (urllib), each from a page worker
                                                thread inside a question's span, against a stand-in gateway on 127.0.0.1 - prints
                                                whether each call carried the traceparent header. No key, no model, no network.
                                                guide v0.1.28's way, the class hook alone) and with the fix (v0.1.29: the span
                                                carried into the call, the header hook on the client's own HTTP client and the
                                                header per request); for each, what the hooks did - whether httpx's hooked send
                                                ran and on which client class, whether a span was current, the thread and the
                                                task - and whether the request's body carries a header field (it must not). The
                                                verdict reads the run with the fix.
  python eval\\gateway_trace_probe.py --dry-run  what it would send and read; nothing sent, nothing read.

Run on the dev box, in the REPO folder, signed in (az login). Read-only apart from the one small model call (a few tokens; its words
are the probe's own - never a visitor's - and nothing is logged with them: the gateway logs no headers and no bodies). It writes
one file only, its query (eval\\gateway_trace_probe.kql, read by az). Names come from
docs\\environment.md (eval\\telemetry_names.py); az and the workspace's answer from eval\\disclosure_count.py. Exit 0 when measured
(yes or no), 1 when it could not be measured (said why).
"""
from __future__ import annotations
import argparse, datetime, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import disclosure_count as dc                      # noqa: E402  az, the workspace's answer, NotMeasured
import telemetry_names as tn                       # noqa: E402  every name from the repository

VERSION = "gateway-trace-probe-v1.1-2026-10-22"   # v1.1 (22 Oct 2026, unit 24d): --local says why - the guide's model client as before (the class hook alone) and with the fix, each with what the hooks did (app telemetry v1.2.2's watch: the hooked send, its client class, a span current, the thread and the task) and the request body checked for a header field
# v1.0 line kept: VERSION = "gateway-trace-probe-v1.0-2026-10-22"   # v1.0 (22 Oct 2026, unit 24c): the gateway's half of F-01 as a fact; --hook, the page's half
MGMT_API = "2022-08-01"                            # the subscription keys' listSecrets, as infra\deploy-visitor.ps1 calls it
DEPLOYMENT = "gpt-5.4"                             # the guide's (AZURE_OPENAI_CHAT_DEPLOYMENT_NAME on the visitor app)
API_VERSION = "2024-10-21"                         # the guide's cache calls' (echo_v0.AOAI_API_VERSION)
PROMPT = "Reply with the word ok."                 # the probe's own words - never a visitor's
WAIT_S, POLL_S, MARGIN_S = 420, 30, 10.0
LOG_TABLE = "ContainerAppConsoleLogs_CL"
UA = "gateway-trace-probe/1.0 (Lantern)"
HOOK_ENV = ("APIM_GATEWAY_URL", "APIM_MODELS_URL", "APPLICATIONINSIGHTS_CONNECTION_STRING")


def now_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def iso(d: datetime.datetime) -> str:
    return d.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def new_ids(rand=os.urandom) -> tuple:
    """A W3C trace id and span id the probe chooses: random, lower-case hex, never all zeros."""
    def h(n):
        while True:
            x = rand(n).hex()
            if int(x, 16):
                return x
    return h(16), h(8)


def traceparent(trace: str, span: str) -> str:
    return f"00-{trace}-{span}-01"


def key_args(names: dict) -> list:
    """The visitor-guide key, read as infra\\deploy-visitor.ps1 reads it (listSecrets, primaryKey)."""
    url = (f"https://management.azure.com/subscriptions/{names['subscription']}/resourceGroups/{names['resource_group']}"
           f"/providers/Microsoft.ApiManagement/service/{names['gateway']}/subscriptions/{names.get('guide_key') or 'visitor-guide'}"
           f"/listSecrets?api-version={MGMT_API}")
    return ["rest", "--method", "post", "--url", url, "--query", "primaryKey", "--output", "tsv", "--only-show-errors"]


def call_url(names: dict, deployment: str = DEPLOYMENT, api_version: str = API_VERSION) -> str:
    """The guide's route: {APIM_GATEWAY_URL}/models/openai/deployments/<deployment>/... (echo_v0.models_base)."""
    return f"https://{names['gateway']}.azure-api.net/models/openai/deployments/{deployment}/chat/completions?api-version={api_version}"


def send(url: str, key: str, tp: str, opener=None, timeout: int = 60) -> dict:
    """The one model call. An HTTP error is still an answer from the gateway (it logs the call either way); no answer at all is
    NOT MEASURED."""
    body = json.dumps({"messages": [{"role": "user", "content": PROMPT}], "max_completion_tokens": 32}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"api-key": key, "traceparent": tp, "Content-Type": "application/json", "User-Agent": UA})
    opener = opener or urllib.request.build_opener()
    sent, t0 = now_utc(), time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as r:
            status = getattr(r, "status", None) or r.getcode()
            r.read()
    except urllib.error.HTTPError as ex:
        status = ex.code
    except Exception as ex:
        raise dc.NotMeasured(f"the gateway did not answer the probe's call ({type(ex).__name__}: {str(ex)[:120]})",
                             ["is the gateway up? infra\\gateway-logging.ps1 (read-only) shows it"])
    return {"sent": sent, "seconds": time.perf_counter() - t0, "status": int(status)}


def probe_query(trace: str, gateway: str, sent: datetime.datetime, seconds: float) -> str:
    """Everything with the probe's trace id, and the gateway's requests in the call's own seconds (for 'in another trace')."""
    lo, hi = sent - datetime.timedelta(minutes=2), sent + datetime.timedelta(seconds=seconds) + datetime.timedelta(minutes=15)
    a, b = sent - datetime.timedelta(seconds=MARGIN_S), sent + datetime.timedelta(seconds=seconds + MARGIN_S)
    return ("union withsource=SourceTable AppRequests, AppDependencies\n"
            f"| where TimeGenerated between (datetime({iso(lo)}) .. datetime({iso(hi)}))\n"
            f"| where OperationId == '{trace}' or (SourceTable == 'AppRequests' and Url contains '{gateway}.azure-api.net' "
            f"and TimeGenerated between (datetime({iso(a)}) .. datetime({iso(b)})))\n"
            "| project SourceTable, TimeGenerated, OperationId, Id, ParentId, Name, AppRoleName, ResultCode, Url, Target\n| take 50")


def hook_query(apps: list) -> str:
    """The newest start-up line of each app: the page's 'visitor: telemetry ...', the host's '... · telemetry ...'."""
    names = ", ".join("'" + a.replace("'", "") + "'" for a in apps)
    return (f"{LOG_TABLE}\n| where TimeGenerated > ago(14d)\n| where ContainerAppName_s in ({names})\n"
            "| where Log_s has 'telemetry' and (Log_s contains 'visitor: telemetry' or Log_s contains 'cataloguing agent')\n"
            "| summarize arg_max(TimeGenerated, Log_s, RevisionName_s) by ContainerAppName_s\n"
            "| project ContainerAppName_s, TimeGenerated, RevisionName_s, Log_s")


def settings_args(app: str, rg: str) -> list:
    return ["containerapp", "show", "--name", app, "--resource-group", rg, "--query", "properties.template.containers[0].env",
            "--output", "json", "--only-show-errors"]


def host_of(url: str) -> str:
    try:
        return (urllib.parse.urlsplit((url or "").strip()).hostname or "").lower()
    except ValueError:
        return ""


def judge(rows: list, trace: str, span: str, gateway: str, call: dict) -> dict | None:
    """yes: the gateway's request record carries the probe's trace id. no: the gateway's record of this call - same route, same
    result, in its seconds - is in another trace. None: not in the log yet."""
    gw = f"{gateway}.azure-api.net"
    mine = [r for r in rows if str(r.get("OperationId") or "") == trace]
    req = [r for r in mine if r.get("SourceTable") == "AppRequests" and gw in str(r.get("Url") or "").lower()]
    if req:
        dep = [r for r in mine if r.get("SourceTable") == "AppDependencies"]
        return {"continues": True, "request": req[0].get("Id"), "parent": req[0].get("ParentId"),
                "parent_is_probe": str(req[0].get("ParentId") or "") == span, "backend": [d.get("Target") or d.get("Name") for d in dep],
                "result": req[0].get("ResultCode")}
    others = [r for r in rows if str(r.get("OperationId") or "") != trace and r.get("SourceTable") == "AppRequests"
              and gw in str(r.get("Url") or "").lower() and "/chat/completions" in str(r.get("Url") or "")
              and str(r.get("ResultCode") or "") == str(call["status"])]
    if others:
        return {"continues": False, "traces": sorted({str(r.get("OperationId")) for r in others}),
                "parents": sorted({str(r.get("ParentId") or "-") for r in others}), "result": others[0].get("ResultCode")}
    return None


def run_query(kql: str, ws: str, path: str, run=None, which=None) -> list:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(kql)
    raw = dc.az(dc.query_args(ws, path, None), run, which)
    try:
        return dc.rows_from(json.loads(raw or "[]"))
    except ValueError as ex:
        raise dc.NotMeasured(f"az's answer could not be read ({ex})", [], [raw[:300]])


def hook_part(line: str) -> tuple:
    """(the telemetry part of a start-up line, the hook's state or None when this version does not print it)."""
    m = re.search(r"telemetry (.+)$", line or "")
    part = m.group(1).strip() if m else ""
    h = re.search(r"trace header ((?:on|off) \([^)]*\))", part)
    return part, (h.group(1) if h else None)


def read_settings(app: str, rg: str, run=None, which=None) -> dict:
    """The hook's inputs on one app: the gateway's hosts (never a key) and whether the telemetry connection string is set."""
    env = json.loads(dc.az(settings_args(app, rg), run, which) or "[]")
    by = {str(e.get("name")): e for e in env if isinstance(e, dict)}
    out = {}
    for k in HOOK_ENV:
        e = by.get(k)
        if k == "APPLICATIONINSIGHTS_CONNECTION_STRING":
            out[k] = "set" if e and (e.get("value") or e.get("secretRef")) else "not set"
        else:
            out[k] = (host_of(e.get("value")) or "set (not an address)") if e and e.get("value") else "not set"
    return out


def expected_hook(settings: dict) -> str:
    """What app telemetry v1.2.1 installs from these settings (by the code - not a measurement)."""
    if settings.get("APPLICATIONINSIGHTS_CONNECTION_STRING") != "set":
        return "telemetry off (no connection string): no spans, so no header"
    gw = settings.get("APIM_GATEWAY_URL", "not set")
    if gw == "not set":
        return "off (no APIM_GATEWAY_URL)"
    models = settings.get("APIM_MODELS_URL", "not set")
    hosts = [gw] + ([models] if models not in ("not set", gw) else [])
    return f"on (traceparent to {', '.join(hosts)})"


def health(page: str, opener=None, timeout: int = 30) -> dict:
    opener = opener or urllib.request.build_opener()
    req = urllib.request.Request(page.rstrip("/") + "/health", headers={"User-Agent": UA})
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hook", action="store_true", help="read-only: the header hook's state on the visitor page and the agent host")
    ap.add_argument("--local", action="store_true", help="this machine only: the guide's real model client and the cache's call, against a stand-in gateway")
    ap.add_argument("--dry-run", action="store_true", help="what it would send and read; nothing sent, nothing read")
    ap.add_argument("--wait", type=int, default=WAIT_S, help=f"seconds to wait for the gateway's record (default {WAIT_S})")
    ap.add_argument("--workspace", default="", help="the log workspace's ID (default: docs\\environment.md)")
    ap.add_argument("--query-file", default=os.path.join(HERE, "gateway_trace_probe.kql"), help="where the query is written for az")
    return ap.parse_args(argv)


def main(argv=None, run=None, which=None, env=None, opener=None, sleep=time.sleep, rand=os.urandom) -> int:
    a = parse_args(argv)
    env = os.environ if env is None else env
    if a.local:
        print(f"== the page's half on this machine (no Azure) - {VERSION} ==")
        for ln in local_check():
            print(ln)
        return 0
    try:
        names = tn.names_from_environment()
    except tn.NamesMissing as ex:
        print(f"NOT MEASURED: {ex}")
        return 1
    ws = a.workspace or names.get("workspace_id") or (env.get(dc.WORKSPACE_ENV) or "").strip()
    kql_path = os.path.abspath(a.query_file)
    deployment = (env.get("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME") or DEPLOYMENT).strip()
    url = call_url(names, deployment)
    print(f"== {'the header hook (read-only)' if a.hook else 'does the gateway continue a trace it is given?'} - {VERSION} ==")
    if a.dry_run:
        trace, span = "<trace id>", "<span id>"
        print(f"the call:  POST {url}\n           headers api-key (the {names.get('guide_key') or 'visitor-guide'} key), "
              f"traceparent {traceparent(trace, span)}; body: one message, the probe's own words: {PROMPT!r}")
        print("the key:   az " + " ".join(key_args(names)[:4]) + " .../listSecrets (primaryKey - never printed)")
        print("then:      az " + " ".join(dc.query_args(ws or "<workspace id>", kql_path, None)))
        print(probe_query(trace, names["gateway"], now_utc(), 2.0))
        print("--hook:    az " + " ".join(settings_args(names["visitor_app"], names["resource_group"])))
        print(hook_query([names["visitor_app"], names["agents_app"]]))
        print("nothing sent, nothing read")
        return 0
    try:
        if not ws:
            ws, _ = dc.resolve_workspace(None, env, run, which, names["resource_group"], names["workspace"])
        if a.hook:
            return hook_report(names, ws, kql_path, env, run, which, opener)
        key = dc.az(key_args(names), run, which).strip()
        if not key:
            raise dc.NotMeasured(f"the {names.get('guide_key') or 'visitor-guide'} key came back empty",
                                 ["the signed-in account needs the gateway's key (Contributor on the gateway)"])
        trace, span = new_ids(rand)
        tp = traceparent(trace, span)
        call = send(url, key, tp, opener)
        key = None                                                # not kept
        print(f"the call:  POST {names['gateway']}.azure-api.net/models/... -> HTTP {call['status']} in {call['seconds']:.2f} s, "
              f"at {iso(call['sent'])}")
        print(f"           traceparent {tp}  (trace {trace}, the probe's span {span})")
        waited, verdict = 0, None
        while True:
            rows = run_query(probe_query(trace, names["gateway"], call["sent"], call["seconds"]), ws, kql_path, run, which)
            verdict = judge(rows, trace, span, names["gateway"], call)
            if verdict is not None or waited >= a.wait:
                break
            sleep(POLL_S); waited += POLL_S
        if verdict is None:
            raise dc.NotMeasured(f"the gateway's record of the call had not reached the workspace after {waited} s",
                                 ["run again with --wait 900, or in a few minutes: infra\\gateway-logging.ps1 (read-only) shows "
                                  "whether the gateway logs to Application Insights"])
    except dc.NotMeasured as ex:
        print(f"NOT MEASURED: {ex}")
        for d in ex.detail:
            print(f"  az: {d}")
        for h in ex.hints:
            print(f"  -> {h}")
        return 1
    if verdict["continues"]:
        parent = str(verdict["parent"]) + (" = the probe's span" if verdict["parent_is_probe"] else "")
        backend = ("yes - " + ", ".join(str(x) for x in verdict["backend"])) if verdict["backend"] else "no"
        print(f"the gateway continues a trace it is given: yes  (its request {verdict['request']} in trace {trace}, "
              f"parent {parent}; the call to the model in the same trace: {backend})")
        print("  -> the gateway's half of F-01 holds: if a question's trace still lacks the gateway, the page's calls carry no header - "
              "run: python eval\\gateway_trace_probe.py --hook")
    else:
        print(f"the gateway continues a trace it is given: no  (the probe's trace {trace}; the gateway's record of the call "
              f"(HTTP {verdict['result']}) is in {len(verdict['traces'])} other trace(s): {', '.join(verdict['traces'])}; "
              f"its parent: {', '.join(verdict['parents'])})")
        print("  -> the gateway starts a trace of its own: run infra\\gateway-logging.ps1 (read-only), then -Apply (W3C on All APIs "
              "too), wait five minutes and run this probe again")
    return 0


def hook_report(names: dict, ws: str, kql_path: str, env, run=None, which=None, opener=None) -> int:
    apps = [("visitor page", names["visitor_app"]), ("agent host", names["agents_app"])]
    rows = run_query(hook_query([x[1] for x in apps]), ws, kql_path, run, which)
    by = {str(r.get("ContainerAppName_s")): r for r in rows}
    states = {}
    for label, app in apps:
        r = by.get(app)
        print(f"{label}  {app}")
        if r:
            part, state = hook_part(str(r.get("Log_s") or ""))
            print(f"  start-up line ({str(r.get('TimeGenerated'))[:16].replace('T', ' ')} UTC, {r.get('RevisionName_s')}):  telemetry {part}")
            print(f"  the hook:  {state if state else 'not in this line - a version before app telemetry v1.2.1 does not print it'}")
            states[app] = state
        else:
            print("  start-up line:  none in the last 14 days")
        try:
            st = read_settings(app, names["resource_group"], run, which)
            print("  settings:  APIM_GATEWAY_URL " + st["APIM_GATEWAY_URL"] + " · APIM_MODELS_URL " + st["APIM_MODELS_URL"]
                  + " · telemetry connection string " + st["APPLICATIONINSIGHTS_CONNECTION_STRING"])
            print(f"  by the code (app telemetry v1.2.1), from these settings:  {expected_hook(st)}")
        except (dc.NotMeasured, ValueError) as ex:
            print(f"  settings:  not read ({ex})")
    try:
        page = tn.visitor_page(env)
        h = health(page, opener)
        t = h.get("telemetry") or {}
        print(f"visitor page /health:  {h.get('version')} · telemetry {t.get('state')}"
              + (f" · trace header {t['trace_header']}" if t.get("trace_header") else " · trace header not reported (a page before v0.6.18)"))
    except Exception as ex:
        print(f"visitor page /health:  not read ({type(ex).__name__})")
    vis = states.get(names["visitor_app"])
    print(f"the hook on the visitor page: {vis if vis else 'not printed by the running version - deploy the page v0.6.18, then run --hook again'}")
    return 0


# ----------------------------------------------------------------------------- --local: the page's half, the real libraries
CHAT_ANSWER = json.dumps({"id": "chatcmpl-probe", "object": "chat.completion", "created": 0, "model": DEPLOYMENT,
                          "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
                          "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}).encode("utf-8")
EMBED_ANSWER = json.dumps({"object": "list", "data": [{"object": "embedding", "index": 0, "embedding": [0.0, 1.0]}], "model": "probe",
                           "usage": {"prompt_tokens": 1, "total_tokens": 1}}).encode("utf-8")


def _version_of(*dists) -> str:
    from importlib import metadata
    for d in dists:
        try:
            return f"{d} {metadata.version(d)}"
        except Exception:
            continue
    return f"{dists[0]} (not installed)"


def stand_in_gateway():
    """A stand-in gateway on 127.0.0.1 (any free port): it records each POST's path and its traceparent header (nothing else) and
    answers as the model would. v1.1: and whether the body's top-level fields include a header field (extra_headers, headers or
    traceparent) - the names only, never a value."""
    import http.server, threading
    got = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            try:
                top = json.loads(raw.decode("utf-8")) if raw else {}
                in_body = sorted(k for k in (top if isinstance(top, dict) else {}) if str(k).lower() in ("extra_headers", "headers", "traceparent"))
            except Exception:
                in_body = []
            got.append((self.path.split("?")[0], self.headers.get("traceparent"), in_body))
            body = EMBED_ANSWER if "/embeddings" in self.path else CHAT_ANSWER
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, name="stand-in-gateway", daemon=True).start()
    return srv, got


def _why(obs: list) -> str:
    """v1.1: what the header hooks did for one call (app telemetry's watch), the gateway's calls only."""
    mine = [o for o in obs if o.get("outcome") != "another host"]
    if not mine:
        return ("no hook ran for it - httpx's hooked send never saw this request: the model client does not send through "
                "httpx's AsyncClient.send")
    return "; ".join(f"{o.get('route')} ran on {o.get('client')} - a span current: {'yes' if o.get('span') else 'no'}, "
                     f"{o.get('outcome')} (thread {o.get('thread')}, task {o.get('task')})" for o in mine[:4])


def local_check(ask=None, embed=None, before=None) -> list:
    """The page's half of F-01, measured on this machine: app_telemetry's hook installed as start() installs it, a question's span
    taken the way the page takes it (the request's context handed to a worker thread, then child()), and inside it the guide's own
    calls - echo_v0.default_ask (the real model client on the guide's model loop) and echo_v0.default_embed (urllib) - against a
    client first as before (`before`: the guide v0.1.28's way, TRACE_CARRY off - the class hook alone), then with the fix (`ask`);
    for each, what the hooks did (app telemetry's watch) and whether the body carries a header field. The verdict reads the fix."""
    import concurrent.futures, contextvars
    agents = os.path.join(os.path.dirname(HERE), "src", "agents")
    if agents not in sys.path:
        sys.path.insert(0, agents)
    keys = ("APIM_GATEWAY_URL", "APIM_MODELS_URL", "APIM_SUBSCRIPTION_KEY", "ECHO_CACHE_EMBED_DIRECT")
    saved = {k: os.environ.get(k) for k in keys}
    srv, got = stand_in_gateway()
    lines = []
    try:
        port = srv.server_address[1]
        os.environ["APIM_GATEWAY_URL"] = f"http://127.0.0.1:{port}"
        os.environ["APIM_SUBSCRIPTION_KEY"] = "probe-local"          # the stand-in's, not a key
        for k in ("APIM_MODELS_URL", "ECHO_CACHE_EMBED_DIRECT"):
            os.environ.pop(k, None)
        import app_telemetry as T
        T.capture([])                                              # spans on, nothing exported (the module's own test mode)
        state = T.install_trace_header()
        lines.append(f"app telemetry {T.VERSION} · the header hook: {state}")
        obs: list = []
        if hasattr(T, "watch"):
            T.watch(obs)                                           # v1.1: what the hooks did, call by call (never a header or a body)
        E, own_ask = None, ask is None
        if ask is None or embed is None:
            import echo_v0 as E
            if before is None and ask is None and hasattr(E, "TRACE_CARRY"):
                def before():                                      # v1.1: the guide v0.1.28's way - the class hook alone
                    E.TRACE_CARRY = False
                    try:
                        return E.default_ask("Reply with the word ok.", "ok?")
                    finally:
                        E.TRACE_CARRY = True
            ask = ask or (lambda: E.default_ask("Reply with the word ok.", "ok?"))
            embed = embed or (lambda: E.default_embed("probe"))
        req_ids = T.begin()
        with T.within(req_ids):
            ctx = contextvars.copy_context()                       # the page: the request's context handed to its worker thread

        def page_worker():
            q = T.child()
            out = {"tp": T.traceparent(q)}
            with T.within(q):
                for name, fn in (("before", before), ("ask", ask), ("embed", embed)):
                    if fn is None:
                        continue
                    n0, o0 = len(got), len(obs)
                    try:
                        fn(); out[name] = ("answered", got[n0:], obs[o0:])
                    except Exception as ex:
                        out[name] = (f"failed ({type(ex).__name__}: {str(ex)[:100]})", got[n0:], obs[o0:])
            return out

        with concurrent.futures.ThreadPoolExecutor(1) as ex:
            res = ex.submit(ctx.run, page_worker).result(180)
        verdicts = []
        lines.append("the guide's model client (echo_v0.default_ask: " + ", ".join(_version_of(*d) for d in (
            ("agent-framework-core", "agent-framework"), ("openai",), ("httpx",))) + "; its model loop)"
            + (f" - the guide {E.VERSION.split('-20')[0]}" if E is not None else ""))
        for name, label in (("before", "  as before (the guide v0.1.28's way - the class hook alone)"),
                            ("ask", "  with the fix (the span carried into the call; the hook on its own HTTP client; the header per request)"),
                            ("embed", "the answer cache's embeddings call (echo_v0.default_embed: urllib)")):
            if name not in res:
                continue
            how, calls, seen = res[name]
            if not calls:
                lines.append(f"{label}: no call reached the stand-in gateway - {how}")
                if name != "before":
                    verdicts.append(None)
                continue
            sent = [c[1] for c in calls]
            ok = all(tp == res["tp"] for tp in sent)
            in_body = sorted({k for c in calls for k in c[2]})
            lines.append(f"{label}: {len(calls)} call(s) - traceparent {'sent, the question span' + chr(39) + 's' if ok else 'NOT sent: ' + ', '.join(str(x) for x in sent)}"
                         + ("" if how == "answered" else f" (then {how})"))
            if name in ("before", "ask"):
                lines.append("    why: " + _why(seen))
            if name == "ask" and E is not None and own_ask:
                st = getattr(E, "TRACE_STATE", {}) or {}
                lines.append(f"    the model client's own HTTP client: {st.get('client', 'not said')} · per request: {st.get('per_request', 'not said')}")
            if name != "embed":
                lines.append("    the request's body: " + ("no header field in it" if not in_body else
                             f"carries {', '.join(in_body)} - the header went into the body, not the headers: do not deploy"))
            if name != "before":
                verdicts.append(ok and not in_body)
        if all(v is True for v in verdicts):
            lines.append("the page's half holds: every call the guide makes to the gateway inside the question's span carries the header")
        elif any(v is False for v in verdicts):
            lines.append("the page's half is a cause: a call to the gateway inside the question's span went without the header, or put it in its body (above)")
        else:
            lines.append("not measured: a call did not reach the stand-in gateway (above) - keep these lines")
    finally:
        srv.shutdown()
        try:
            T.watch(None)
        except Exception:
            pass
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return lines


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    sys.exit(main())
