"""run-local.py - try Lantern on your laptop, without Azure.

    python run-local.py            installs what the apps need (first time only), loads the sample museum and starts both apps
    python run-local.py --reset    starts again from the sample events (your changes are discarded)

Then open:
    http://localhost:8001   the Workbench, where staff review and sign (choose a person: the sign-in is simulated)
    http://localhost:8002   the visitor guide (answers are placeholders: the real guide needs the AI services on Azure)

What runs: the Workbench and the visitor page, with the events in .local/ instead of Azure Cosmos DB and Azure Storage.
What does not: the assistants themselves. The sample already holds their drafts, so you can review, edit and sign them;
"Ask the assistants again" records the request, and nothing answers it until the assistants run on Azure.
Each app gets its own virtual environment in .venv-local/, with the versions it pins. Stop with Ctrl+C."""
import hashlib, json, os, re, secrets, shutil, subprocess, sys, time, venv, webbrowser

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


def seed(reset):
    events = os.path.join(LOCAL, "events.jsonl")
    if reset and os.path.isdir(LOCAL):
        shutil.rmtree(LOCAL)
    if os.path.exists(events):
        return
    os.makedirs(LOCAL, exist_ok=True)
    with open(SAMPLE, encoding="utf-8") as f:
        sample = json.load(f)["events"]
    with open(events, "w", encoding="utf-8") as f:
        for e in sample:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"Loaded the sample museum: {len(sample)} events for {len({e['objectId'] for e in sample})} objects.")


def main():
    if sys.version_info < (3, 11):
        sys.exit("Lantern needs Python 3.11 or later.")
    for app in PORTS:
        ensure_venv(app)
    seed("--reset" in sys.argv)
    env = dict(os.environ, EVENT_STORE="local", LOCAL_DATA_DIR=LOCAL, AUTH_MODE="persona", SESSION_SECRET=secrets.token_hex(32),
               VISITOR_STUB="1", PREFETCH_THUMBS="0", VISITOR_PAGE_URL=f"http://localhost:{PORTS['visitor']}",
               COSMOS_ENDPOINT="", IMAGES_ACCOUNT_URL="", APPLICATIONINSIGHTS_CONNECTION_STRING="", PYTHONUNBUFFERED="1")
    procs = []
    for app, port in PORTS.items():
        procs.append(subprocess.Popen([python_of(app), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
                                      cwd=os.path.join(ROOT, "src", app), env=env))
    time.sleep(4)
    print(f"\nWorkbench:     http://localhost:{PORTS['workbench']}\nVisitor guide: http://localhost:{PORTS['visitor']}\nStop with Ctrl+C.\n")
    webbrowser.open(f"http://localhost:{PORTS['workbench']}")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
    failed = [app for app, p in zip(PORTS, procs) if p.returncode not in (None, 0, 1, -2, -15, 3221225786)]
    if failed:
        sys.exit(f"Stopped with an error: {', '.join(failed)} (see above).")


if __name__ == "__main__":
    main()
