"""Offline checks for, part 2: the Workbench's request traces. The middleware and the start-up step as written in main.py, driven
without an event loop against the shared module's capture; the
image carries the module (deploy-workbench.ps1); the switch reaches the Workbench (app-telemetry.ps1); the response-time alert reads
the role name the Workbench sends (alerts-platform.ps1). Standard library only; every socket the process tries to open is counted.
Run: python src\\workbench\\tests\\test_workbench_traces.py"""
import io, json, contextlib, os, re, socket, sys, time, types
HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(WB))
_SOCK = []
def _no_socket(*a, **k):
    _SOCK.append(a[:1]); raise OSError("offline test: no network")
socket.create_connection = _no_socket; socket.getaddrinfo = _no_socket
sys.path.insert(0, os.path.join(REPO, "src", "agents"))
import app_telemetry as T  # noqa: E402

ok = fail = 0
def check(name, cond):
    global ok, fail
    ok += bool(cond); fail += (not cond); print(("ok   " if cond else "FAIL ") + name)
read = lambda *p: open(os.path.join(REPO, *p), encoding="utf-8-sig").read()
src = read("src", "workbench", "app", "main.py")

# ---------------------------------------------------------------- 1 main.py as written
check("the module is imported with a fallback: the image's copy, then src/agents on the path, else telemetry off",
      "    from . import app_telemetry as telemetry\n" in src and "        import app_telemetry as telemetry" in src and "        telemetry = None" in src)
block = src[src.index("# ----------------------------------------------------------------------------- v5.41.4 BEGIN"):
            src.index("# ----------------------------------------------------------------------------- v5.41.4 END")]
check('the version line names v5.41.4, in French with its no-break space; v5.41.3 follows',
      re.search(r'^VERSION = "[^"\n]*?\bv5\.41\.4 · 21 Oct 2026 · les traces des requêtes vers Application Insights\u00a0: ', src, re.M) is not None
      and " · v5.41.3 · 20 Oct 2026 · " in src)


class FakeApp:
    def __init__(self):
        self.starts, self.mw, self.routes = [], [], []

    def on_event(self, kind):
        def deco(fn):
            self.starts.append((kind, fn)); return fn
        return deco

    def middleware(self, kind):
        def deco(fn):
            self.mw.append((kind, fn)); return fn
        return deco


app = FakeApp()
app.routes = [types.SimpleNamespace(path=p) for p in ("/", "/health", "/objects/{ref}", "/objects/{ref}/loan/{req_seq}/agreement", "/login")] + [types.SimpleNamespace()]
ns = {"app": app, "Request": object, "telemetry": T, "time": time, "VERSION": "v5.41.4 · 21 Oct 2026 · x · v5.41.3 · y", "__builtins__": __builtins__}
exec(block, ns)
check("one start-up step and one http middleware are declared", [k for k, _ in app.starts] == ["startup"] and [k for k, _ in app.mw] == ["http"])

# ---------------------------------------------------------------- 2 the start-up step
T.register_routes(()); T.shutdown(); T.capture(None)
os.environ.pop(T.CONNECTION_ENV, None)
out = io.StringIO()
with contextlib.redirect_stdout(out):
    ns["_traces_start"]()
check("start-up registers the app's route templates and starts the module (off without the connection string, said in one line)",
      set(T._EXTRA_ROUTES) == {"/", "/health", "/objects/{ref}", "/objects/{ref}/loan/{req_seq}/agreement", "/login"}
      and out.getvalue().strip() == "workbench: telemetry off (no connection string) (5 route templates)")
check("the service name is 'workbench' and the version the version line's first part", "telemetry.start('workbench', VERSION.split(' · ')[0])" in block)
ns_off = dict(ns, telemetry=None)
exec(block, ns_off)
out2 = io.StringIO()
with contextlib.redirect_stdout(out2):
    ns_off["_traces_start"]()
check("an image without the module says so and runs on", out2.getvalue().strip() == "workbench: telemetry off (app_telemetry.py not in the image)")


# ---------------------------------------------------------------- 3 the middleware, driven without an event loop
class Req:
    def __init__(self, method, path, route=None):
        self.method, self.url, self.scope, self._route = method, types.SimpleNamespace(path=path), {"type": "http", "path": path}, route


class Resp:
    def __init__(self, code):
        self.status_code = code


def call_next_for(code=200, raise_=False):
    async def call_next(request):
        if request._route is not None:
            request.scope["route"] = types.SimpleNamespace(path=request._route)     # what FastAPI's router sets once it has matched
        if raise_:
            raise RuntimeError("the endpoint failed")
        return Resp(code)
    return call_next


def drive(co):
    try:
        co.send(None)
    except StopIteration as stop:
        return stop.value
    finally:
        co.close()
    raise AssertionError("the middleware awaited something real")


sink = []
T.capture(sink)
mw = ns["_traces"]
r1 = drive(mw(Req("GET", "/objects/M1111160020167", "/objects/{ref}"), call_next_for(200)))
r2 = drive(mw(Req("POST", "/objects/M1111160020167/loan/3/agreement", "/objects/{ref}/loan/{req_seq}/agreement"), call_next_for(403)))
r3 = drive(mw(Req("GET", "/wp-login.php", None), call_next_for(404)))
try:
    drive(mw(Req("GET", "/objects/M1", "/objects/{ref}"), call_next_for(raise_=True)))
    raised = False
except RuntimeError:
    raised = True
check("each request leaves as the route template FastAPI matched, the method and the status; a request no route matched is \"(other)\"; "
      "an endpoint that fails is a 500, and the failure goes on up",
      isinstance(r1, Resp) and r1.status_code == 200 and r2.status_code == 403 and r3.status_code == 404 and raised
      and [(r["name"], r["attributes"]["http.response.status_code"]) for r in sink]
      == [("GET /objects/{ref}", 200), ("POST /objects/{ref}/loan/{req_seq}/agreement", 403), ("GET (other)", 404), ("GET /objects/{ref}", 500)]
      and [r["error"] for r in sink] == [False, False, False, True])
check("nothing of the request itself leaves: no path, no object reference, no person",
      all(set(r["attributes"]) == {"http.request.method", "http.route", "http.response.status_code"} for r in sink)
      and "M1111160020167" not in json.dumps(sink) and "wp-login" not in json.dumps(sink))
check("each duration is measured and bounded", all(0 <= r["duration_ns"] < 5e9 for r in sink))
T.capture(None)
r4 = drive(ns_off["_traces"](Req("GET", "/objects/M1", "/objects/{ref}"), call_next_for(200)))
check("without the module the middleware only passes the request on", r4.status_code == 200 and T.status()["sent"] == 0)
T.register_routes(())

# ---------------------------------------------------------------- 4 the other ends: the image, the switch, the alert, the package
dep = read("infra", "deploy-workbench.ps1")
i_copy, i_build, i_rm = dep.find("Copy-Item $teleSrc $teleCopy -Force"), dep.find("az acr build"), dep.find("Remove-Item $teleCopy -Force")
check("deploy-workbench.ps1 copies src\\agents\\app_telemetry.py into the image before the build and removes it after, then checks the build's exit code",
      '"src\\agents\\app_telemetry.py"' in dep and '$teleCopy = Join-Path $src "app\\app_telemetry.py"' in dep and 0 < i_copy < i_build < i_rm
      and "$buildCode = $LASTEXITCODE" in dep and "if ($buildCode -ne 0)" in dep and "2>$null" not in dep)
tel = read("infra", "app-telemetry.ps1")
check("app-telemetry.ps1 puts the setting on the Workbench too, with its identity (id-agents, as the host's); -Apply leaves an app already on as it is",
      '@{ app = "ca-workbench-museum-demo-frc"; identity = "id-agents-museum-demo-frc"; what = "the Workbench (v5.41.4)" }' in tel
      and 'if ($a.on) { Write-Host "  $($a.what): already on - unchanged"; continue }' in tel and all(ord(c) < 128 for c in tel))
alr = read("infra", "alerts-platform.ps1")
check("alert-p95-workbench reads the role name the Workbench now sends: 'workbench' (the exporter's role name is the service name)",
      '@("workbench", $P95Workbench)' in alr and "AppRequests | where AppRoleName has '\" + $p[0] + \"'" in alr)
req = read("src", "workbench", "requirements.txt")
check("the Workbench installs the module's package at the module's own pin", any(ln.split("#")[0].strip() == T.PACKAGE for ln in req.splitlines()))
check("the production templates already give the Workbench the connection string (containerapps.bicep: every app's common settings)",
      "{ name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }" in read("infra", "bicep", "modules", "containerapps.bicep"))

check(f"hermetic: no socket was opened by any check ({len(_SOCK)} attempt(s))", _SOCK == [])
print(f"\n{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)
