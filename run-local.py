"""run-local.py - try Lantern on your laptop, without Azure.

    python run-local.py            installs what the apps need (first time only), loads the sample museum and starts both apps
    python run-local.py --reset    starts again from the sample events (your changes are discarded)
    python run-local.py --check    starts both apps on a fresh copy of the sample, opens every page, stops (what CI runs)
    python run-local.py --install  only installs what the apps need (GitHub Codespaces runs this when it builds the codespace)

Then open:
    http://localhost:8001   the Workbench, where staff review and sign (choose a person: the sign-in is simulated)
    http://localhost:8002   the visitor guide (answers are placeholders: the real guide needs the AI services on Azure)

What runs: the Workbench and the visitor page, with the events in .local/ instead of Azure Cosmos DB and Azure Storage.
What does not: the assistants themselves. The sample already holds their drafts, so you can review, edit and sign them;
"Ask the assistants again" records the request, and nothing answers it until the assistants run on Azure.
Each app gets its own virtual environment in .venv-local/, with the versions it pins. Stop with Ctrl+C."""
import hashlib, http.cookiejar, json, os, re, secrets, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request, venv, webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
LOCAL = os.path.join(ROOT, ".local")
SAMPLE = os.path.join(ROOT, "data", "sample", "events.json")
PORTS = {"workbench": 8001, "visitor": 8002}
# The visitor page runs without its guide here, so it needs only its web packages, at the versions its requirements pin.
WEB_ONLY = {"fastapi", "uvicorn", "jinja2", "python-multipart", "itsdangerous", "pillow"}


def requirements(app):
    lines = []
    for raw in open(os.path.join(ROOT, "src", app, "requirements.txt"), encoding="utf-8"):
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        name = re.split(r"[\[<>=!~ ;]", line, maxsplit=1)[0].lower()
        if app == "visitor" and name not in WEB_ONLY:
            continue
        lines.append(line)
    return lines


def python_of(app):
    d = os.path.join(ROOT, ".venv-local", app)
    return os.path.join(d, "Scripts", "python.exe") if os.name == "nt" else os.path.join(d, "bin", "python")


def ensure_venv(app):
    """A virtual environment per app, created and filled the first time, and again when its requirements change."""
    reqs = requirements(app)
    stamp = hashlib.sha256("\n".join(reqs).encode()).hexdigest()
    d = os.path.join(ROOT, ".venv-local", app)
    mark = os.path.join(d, ".installed")
    if os.path.exists(mark) and open(mark, encoding="utf-8").read() == stamp:
        return
    print(f"Installing the {app}'s packages into .venv-local/{app} (the first time takes a few minutes)...")
    if not os.path.exists(python_of(app)):
        venv.create(d, with_pip=True)
    if subprocess.call([python_of(app), "-m", "pip", "install", "--disable-pip-version-check", "-q"] + reqs) != 0:
        shutil.rmtree(d, ignore_errors=True)
        sys.exit(f"Could not install the {app}'s packages (see above). Check your internet connection and run again.")
    open(mark, "w", encoding="utf-8").write(stamp)


def seed(reset, local=LOCAL):
    events = os.path.join(local, "events.jsonl")
    if reset and os.path.isdir(local):
        shutil.rmtree(local)
    if os.path.exists(events):
        return
    os.makedirs(local, exist_ok=True)
    with open(SAMPLE, encoding="utf-8") as f:
        sample = json.load(f)["events"]
    with open(events, "w", encoding="utf-8") as f:
        for e in sample:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"Loaded the sample museum: {len(sample)} events for {len({e['objectId'] for e in sample})} objects.")


def app_env(local, ports):
    return dict(os.environ, EVENT_STORE="local", LOCAL_DATA_DIR=local, AUTH_MODE="persona", SESSION_SECRET=secrets.token_hex(32),
                VISITOR_STUB="1", PREFETCH_THUMBS="0", VISITOR_PAGE_URL=f"http://localhost:{ports['visitor']}",
                COSMOS_ENDPOINT="", IMAGES_ACCOUNT_URL="", APPLICATIONINSIGHTS_CONNECTION_STRING="", PYTHONUNBUFFERED="1")


def start(env, ports):
    return [subprocess.Popen([python_of(app), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                             cwd=os.path.join(ROOT, "src", app), env=env) for app, port in ports.items()]


def stop(procs):
    for p in procs:
        if p.poll() is None:
            p.terminate()
    for p in procs:
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fetch(opener, url, data=None):
    """GET (or POST a form) and return (status, text); an HTTP error is a status, not an exception."""
    try:
        with opener.open(url, data=urllib.parse.urlencode(data).encode() if data else None, timeout=60) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as ex:
        return ex.code, ex.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as ex:
        return 0, str(ex)


def check():
    """Start both apps on a fresh copy of the sample museum, open every page as three members of staff and ask the guide a
    question; exit 1 if any page fails. CI runs this on every push (.github/workflows/ci.yml, job apps)."""
    for app in PORTS:
        ensure_venv(app)
    local = tempfile.mkdtemp(prefix="lantern-check-")
    seed(False, local)
    ports = {app: free_port() for app in PORTS}
    procs = start(app_env(local, ports), ports)
    base = {app: f"http://127.0.0.1:{port}" for app, port in ports.items()}
    results = []
    def ok(name, cond, detail=""):
        results.append(bool(cond))
        print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"  ({detail[:200]})"), flush=True)
    try:
        plain = urllib.request.build_opener()
        for app in PORTS:
            deadline, status = time.time() + 120, 0
            while time.time() < deadline and status != 200:
                if any(p.poll() is not None for p in procs):
                    break
                status, _ = fetch(plain, base[app] + "/health")
                time.sleep(0.5 if status != 200 else 0)
            ok(f"{app}: starts and answers /health", status == 200, f"status {status}")
        if not all(results):
            return 1
        refs = sorted({e["objectId"] for e in json.load(open(SAMPLE, encoding="utf-8"))["events"]})
        for persona in ("margaux", "samir", "julien"):
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            status, page = fetch(opener, base["workbench"] + f"/login?persona={persona}")
            ok(f"workbench: {persona} signs in (simulated)", status == 200, f"status {status}")
            bad = []
            for path in ["/objects"] + [f"/objects/{urllib.parse.quote(r)}" for r in refs]:
                status, page = fetch(opener, base["workbench"] + path)
                if status != 200 or "</html>" not in page:
                    bad.append(f"{path} {status}")
            ok(f"workbench: {persona} opens the queue and all {len(refs)} object pages", not bad, ", ".join(bad))
        status, page = fetch(plain, base["visitor"] + "/")
        ok("visitor: the guide's page opens", status == 200 and "</html>" in page, f"status {status}")
        status, page = fetch(plain, base["visitor"] + "/ask", {"q": "When is the museum open?", "lang": "en"})
        ok("visitor: a question gets a page back (a placeholder answer without Azure)", status == 200 and "</html>" in page, f"status {status}")
    finally:
        stop(procs)
        shutil.rmtree(local, ignore_errors=True)
    failed = results.count(False)
    print(f"{len(results) - failed} ok, {failed} failed")
    return 1 if failed else 0


def main():
    if sys.version_info < (3, 11):
        sys.exit("Lantern needs Python 3.11 or later.")
    if "--check" in sys.argv:
        sys.exit(check())
    if "--install" in sys.argv:
        for app in PORTS:
            ensure_venv(app)
        return
    for app in PORTS:
        ensure_venv(app)
    seed("--reset" in sys.argv)
    procs = start(app_env(LOCAL, PORTS), PORTS)
    time.sleep(4)
    print(f"\nWorkbench:     http://localhost:{PORTS['workbench']}\nVisitor guide: http://localhost:{PORTS['visitor']}\nStop with Ctrl+C.\n")
    if "--no-browser" not in sys.argv:
        webbrowser.open(f"http://localhost:{PORTS['workbench']}")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        stop(procs)
    failed = [app for app, p in zip(PORTS, procs) if p.returncode not in (None, 0, 1, -2, -15, 3221225786)]
    if failed:
        sys.exit(f"Stopped with an error: {', '.join(failed)} (see above).")


if __name__ == "__main__":
    main()
