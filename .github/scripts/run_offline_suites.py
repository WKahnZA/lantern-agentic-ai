"""run_offline_suites.py - unit 25 (G-14, 16 Oct 2026). The CI twin of run-tests.ps1: discovers the same suites (src/*/tests,
data/tests, eval/tests, infra/tests) and the evaluation tools' self-tests, runs each in its own process with a network guard
(every outbound connection is refused and counted), and fails on any red suite or any network attempt. Two passes: plain, and
with the dev box's settings set (endpoints and names that must change no result - the 14 Oct lesson).
    python .github/scripts/run_offline_suites.py            both passes
    python .github/scripts/run_offline_suites.py --plain    one pass
"""
import glob, os, subprocess, sys, tempfile, time
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
GUARD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "netguard")
DEVBOX = {"FOLIO_AGENT_NAME": "Folio", "FOLIO_AGENT_ID": "asst_ci_sim", "TRACE_ENABLED": "1", "LICENSING_ENABLED": "1", "FOLIO_READ_IMAGES": "1",
          "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME": "gpt-5.4", "COSMOS_DATABASE": "museum",
          "COSMOS_ENDPOINT": "https://cosmos-ci.invalid:443/", "AZURE_OPENAI_ENDPOINT": "https://aoai-ci.invalid/",
          "SEARCH_PUBLIC_ENDPOINT": "https://srch-public-ci.invalid", "SEARCH_RESEARCH_ENDPOINT": "https://srch-research-ci.invalid",
          "IMAGES_ACCOUNT_URL": "https://stci.invalid", "IMAGES_CONTAINER": "images", "APIM_GATEWAY_URL": "https://apim-ci.invalid",
          "CONTENT_SAFETY_ENDPOINT": "https://cs-ci.invalid/", "VISION_ENDPOINT": "https://vision-ci.invalid/",
          "LOUPE_JUDGE": "1", "MAQUETTE_MODEL": "1"}   # unit 53: the model steps switched on change no result
SELFTESTS = [("eval", ["timed_sessions.py", "selftest"]), ("eval", ["m1_intake.py", "selftest"]), ("eval", ["m1_review_list.py", "--selftest"]),
             ("eval", ["licensing_report.py", "selftest"])]   # unit 42 (19 Oct 2026): the licensing report v1.2

def suites():
    files = []
    for pat in ("src/*/tests/*.py", "data/tests/*.py", "eval/tests/*.py", "infra/tests/*.py"):
        files += [f for f in glob.glob(os.path.join(ROOT, pat)) if not os.path.basename(f).startswith(("_", "__init__"))]
    return sorted(files)

def run(mode):
    log = tempfile.NamedTemporaryFile(delete=False, suffix=".log").name
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1", NETGUARD_LOG=log,
               PYTHONPATH=GUARD + os.pathsep + os.environ.get("PYTHONPATH", ""))
    if mode == "devbox":
        env.update(DEVBOX); env["REPO_ROOT"] = ROOT
    jobs = [(ROOT, [f], os.path.relpath(f, ROOT)) for f in suites()] + [(os.path.join(ROOT, d), a, f"{d}/{' '.join(a)}") for d, a in SELFTESTS]
    failed = 0
    for cwd, args, name in jobs:
        t0 = time.time()
        p = subprocess.run([sys.executable] + args, cwd=cwd, env=dict(env, NETGUARD_SUITE=name), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        last = ([l for l in (p.stdout + p.stderr).splitlines() if l.strip()] or ["(no output)"])[-1][:110]
        ok = p.returncode == 0; failed += 0 if ok else 1
        print(f"  {'ok  ' if ok else 'FAIL'} {name:52} {time.time() - t0:6.1f}s  {last}")
        if not ok:
            print("\n".join("  | " + l for l in (p.stdout + p.stderr).splitlines()[-25:]))
    attempts = open(log, encoding="utf-8").read().splitlines() if os.path.exists(log) else []
    print(f"== {mode}: {len(jobs)} suite(s), {failed} failed, {len(attempts)} network attempt(s)")
    for a in attempts[:10]: print("  network attempt:", a)
    return failed == 0 and not attempts

if __name__ == "__main__":
    modes = ["plain"] if "--plain" in sys.argv else ["plain", "devbox"]
    results = [run(m) for m in modes]
    print("ALL GREEN" if all(results) else "RED")
    sys.exit(0 if all(results) else 1)
