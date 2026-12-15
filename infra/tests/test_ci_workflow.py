"""test_ci_workflow.py - unit 25 (G-14, 16 Oct 2026). Offline checks of .github/workflows/ci.yml: the four jobs, the what-if job only
by hand and only with the OIDC identity configured, no secret and no deployment anywhere, the suites run with the network blocked.
Reads the YAML with PyYAML when it is installed, else checks the text.
Unit 60 (22 Oct 2026, GitHub's run green again): .gitattributes - the PowerShell scripts keep Windows line ends on every checkout,
Linux included, and every file's bytes on the dev box stay as they were; checked against git's documented conversion, every
PowerShell file and the suites' own line-end checks (6 checks, the same with or without PyYAML)."""
import os, re, sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
WF = os.path.join(ROOT, ".github", "workflows", "ci.yml")
RUNNER = os.path.join(ROOT, ".github", "scripts", "run_offline_suites.py")
ok = 0; fails = []
def check(name, cond):
    global ok
    if cond: ok += 1
    else: fails.append(name)

text = open(WF, encoding="utf-8").read().replace("\r\n", "\n")
try:
    import yaml
    doc = yaml.safe_load(text)
    on = doc.get(True) or doc.get("on")          # PyYAML reads the key 'on' as True
    jobs = doc["jobs"]
    check("five jobs: lint, tests, apps, bicep, whatif", set(jobs) == {"lint", "tests", "apps", "bicep", "whatif"})
    check("triggers: push to main, pull requests, by hand with a whatif input", "push" in on and "pull_request" in on and on["workflow_dispatch"]["inputs"]["whatif"]["type"] == "boolean")
    check("read-only token by default", doc["permissions"] == {"contents": "read"})
    w = jobs["whatif"]
    check("the what-if runs only by hand, only when asked, only with the OIDC identity configured",
          "workflow_dispatch" in w["if"] and "inputs.whatif" in w["if"] and "vars.AZURE_CLIENT_ID != ''" in w["if"])
    check("only the what-if job may request an OIDC token", w["permissions"].get("id-token") == "write"
          and all("permissions" not in jobs[j] for j in ("lint", "tests", "apps", "bicep")))
    check("the what-if waits for lint, tests and bicep, behind a protected environment", set(w["needs"]) == {"lint", "tests", "bicep"} and w["environment"] == "prod-whatif")
    bsteps = [s.get("run", "") for s in jobs["bicep"]["steps"]]
    check("bicep: the compile stub before the build, then build and build-params",
          bsteps.index("python infra/bicep/compile_stub.py") < [i for i, r in enumerate(bsteps) if "az bicep build --file" in r][0] and any("build-params" in r for r in bsteps))
    check("tests: the suites through the network-guarded runner", any("run_offline_suites.py" in s.get("run", "") for s in jobs["tests"]["steps"]))
    check("apps: both apps start on the sample museum and every page opens (run-local.py --check)",
          any(s.get("run", "").strip() == "python run-local.py --check" for s in jobs["apps"]["steps"]))
except ImportError:
    check("five jobs (text)", all(f"\n  {j}:\n" in text for j in ("lint", "tests", "apps", "bicep", "whatif")))
    check("what-if guarded (text)", "github.event_name == 'workflow_dispatch' && inputs.whatif && vars.AZURE_CLIENT_ID != ''" in text)
check("no secret is read anywhere (OIDC and repository variables only)", "secrets." not in text)
check("no deployment exists in CI: what-if only", not re.search(r"deployment (sub|group) create|containerapp (update|up|create)|az acr build", text) and "what-if" in text)
check("lint: ruff, syntax errors and undefined names", "ruff check --select E9,F63,F7,F82" in text)
r = open(RUNNER, encoding="utf-8").read()
check("the runner blocks the network and fails on any attempt", "NETGUARD_LOG" in r and "not attempts" in r and os.path.exists(os.path.join(ROOT, ".github", "scripts", "netguard", "sitecustomize.py")))
check("the runner discovers the same folders as run-tests.ps1, plus the self-tests", all(p in r for p in ("src/*/tests/*.py", "data/tests/*.py", "eval/tests/*.py", "infra/tests/*.py", "m1_review_list.py")))
check("the runner's second pass sets the dev box's settings", '"devbox"' in r and "FOLIO_AGENT_NAME" in r)
# ----------------------------------------------------------------------------- Windows line ends on every checkout
# GitHub's run after the 22 Oct afternoon push: 2 suites red in both passes, 3 checks on script bytes (test_gateway_caps:
# gateway-budget.ps1; test_one_trace: gateway-logging.ps1, twice), green on the dev box. With no .gitattributes, a commit from
# Windows (core.autocrlf true, git's default there) stored the scripts with LF and GitHub's Linux checkout kept LF. stored and
# checkout() follow git's documented conversion (gitattributes "text" and "eol"; core.autocrlf), so these checks hold on any
# machine: the files here may hold LF (as written) or CRLF (a Windows checkout, and from now a Linux one).
import fnmatch, glob  # noqa: E402
GA = os.path.join(ROOT, ".gitattributes")
PS_EXT = (".ps1", ".psm1", ".psd1")
RULES = [ln.split() for ln in (open(GA, encoding="utf-8").read().splitlines() if os.path.exists(GA) else [])
         if ln.strip() and not ln.lstrip().startswith("#")]


def attrs_of(rel):
    """The attributes a path gets, git's way for the patterns .gitattributes uses: a pattern with no slash matches the file's name
    at any depth, a leading slash anchors it at the root; a later line overrides an earlier one; -x unsets x, x=v gives a value."""
    out = {}
    for pat, *atts in RULES:
        if fnmatch.fnmatchcase(rel if "/" in pat else rel.rsplit("/", 1)[-1], pat.lstrip("/")):
            for a in atts:
                if a.startswith("-"):
                    out[a[1:]] = False
                elif a.startswith("!"):
                    out.pop(a[1:], None)
                else:
                    k, _, v = a.partition("=")
                    out[k] = v if v else True
    return out


def stored(raw, a):
    """What a commit from Windows (core.autocrlf true) stores: -text, the bytes as they are; no rule, git's guess - as they are
    when the file holds a lone CR or a NUL; otherwise every CRLF made LF (a CR not before an LF stays)."""
    if a.get("text") is False:
        return raw
    if a.get("text") is not True and "eol" not in a and (raw.count(b"\r") != raw.count(b"\r\n") or b"\0" in raw):
        return raw
    return raw.replace(b"\r\n", b"\n")


def checkout(blob, a, windows):
    """What a checkout writes: text with eol=crlf (or no eol, on Windows), every LF not after a CR made CRLF; -text, the stored
    bytes; no rule - Linux (no core.autocrlf) the stored bytes, Windows (core.autocrlf true) CRLF unless the blob holds a CR or a NUL."""
    if a.get("text") is False:
        return blob
    if a.get("text") is True or "eol" in a:
        crlf = a.get("eol") == "crlf" or (a.get("eol") is None and windows)
    else:
        crlf = windows and b"\r" not in blob and b"\0" not in blob
    return re.sub(rb"(?<!\r)\n", b"\r\n", blob) if crlf else blob


def windows_ends(b):
    """At least one line end, and every LF in a CRLF."""
    return b"\n" in b and b"\n" not in b.replace(b"\r\n", b"")


PS = []
for d, ds, fs in os.walk(ROOT):
    ds[:] = sorted(x for x in ds if x not in (".git", "__pycache__", "node_modules", ".venv", ".pytest_cache", ".mypy_cache"))
    PS += [os.path.relpath(os.path.join(d, f), ROOT).replace(os.sep, "/") for f in sorted(fs) if f.lower().endswith(PS_EXT)]
RAW = {p: open(os.path.join(ROOT, p), "rb").read() for p in PS}
LONE_CR = [p for p in PS if RAW[p].count(b"\r") != RAW[p].count(b"\r\n")]
WANT = [["*.ps1", "text", "eol=crlf"], ["*.psm1", "text", "eol=crlf"], ["*.psd1", "text", "eol=crlf"], ["/run-tests.ps1", "-text"]]
check("60 .gitattributes: the PowerShell scripts text eol=crlf (.ps1, .psm1, .psd1), run-tests.ps1 byte for byte (-text, after "
      "them) - and no rule for any other file",
      all(w in RULES for w in WANT) and RULES.index(WANT[3]) > RULES.index(WANT[0]) and all(r[0].endswith(PS_EXT) for r in RULES))
check(f"60 every PowerShell file ({len(PS)}): a lower-case extension (Linux matches the rule case by case), and on GitHub's Linux "
      "checkout of what a commit from Windows stores, Windows line ends throughout",
      "run-tests.ps1" in PS and "infra/gateway-budget.ps1" in PS and all(p.endswith(PS_EXT) for p in PS)
      and all(windows_ends(checkout(stored(RAW[p], attrs_of(p)), attrs_of(p), windows=False)) for p in PS))
check("60 the dev box keeps its bytes: for every PowerShell file a Windows checkout under these rules writes exactly what it wrote "
      f"before them (git's default, core.autocrlf true); every file with a lone CR is -text ({', '.join(LONE_CR) or 'none'})",
      all(checkout(stored(RAW[p], attrs_of(p)), attrs_of(p), windows=True) == checkout(stored(RAW[p], {}), {}, windows=True) for p in PS)
      and all(attrs_of(p).get("text") is False for p in LONE_CR))
# The suites that test a script's own bytes for Windows line ends (raw.count(CRLF) == raw.count(LF)), with the script each tests.
LINE_END_CHECKS = {"infra/tests/test_gateway_caps.py": "infra/gateway-budget.ps1", "src/agents/tests/test_one_trace.py": "infra/gateway-logging.ps1"}
IDIOM = re.compile(r'\.count\(b"\\r\\n"\)\s*==\s*[\w.]+\.count\(b"\\n"\)')
_suites = sorted(set(sum((glob.glob(os.path.join(ROOT, *pat.split("/"))) for pat in ("src/*/tests/*.py", "data/tests/*.py", "eval/tests/*.py", "infra/tests/*.py")), [])))
_found = sorted(os.path.relpath(s, ROOT).replace(os.sep, "/") for s in _suites
                if os.path.basename(s) != "test_ci_workflow.py" and IDIOM.search(open(s, encoding="utf-8", errors="replace").read()))
check("60 the suites that test a script's bytes for Windows line ends are test_gateway_caps (gateway-budget.ps1) and test_one_trace "
      f"(gateway-logging.ps1), and no other - a new one is named here, so its script is checked below [found: {', '.join(_found)}]",
      _found == sorted(LINE_END_CHECKS) and all(os.path.basename(s) in open(os.path.join(ROOT, t), encoding="utf-8").read() for t, s in LINE_END_CHECKS.items()))
_linux = {s: checkout(stored(RAW[s], attrs_of(s)), attrs_of(s), windows=False) for s in LINE_END_CHECKS.values() if s in RAW}
_before = {s: checkout(stored(RAW[s], {}), {}, windows=False) for s in _linux}
check("60 those scripts on GitHub's Linux checkout pass their suite's own test (the byte-order mark kept, every LF in a CRLF); with "
      "no rule they come out with LF only - the 22 Oct red, as git's conversion gives it",
      len(_linux) == 2 and all(b.startswith(b"\xef\xbb\xbf") and windows_ends(b) for b in _linux.values()) and all(b"\r" not in b for b in _before.values()))
_steps = re.split(r"\n\s*- (?=name:|uses:|run:|shell:)", text)
_ps_steps = [s for s in _steps if any(".ps1" in ln for ln in s.split("\n") if not ln.strip().startswith(("name:", "#")))]
check("60 ci.yml runs its one PowerShell script (resolve-roles.ps1) under shell: pwsh, which reads Windows line ends; no script is "
      "run from bash, where a first line ending in CR would break it",
      len(_ps_steps) == 1 and "resolve-roles.ps1" in _ps_steps[0] and all("shell: pwsh" in s or "pwsh -File" in s for s in _ps_steps))

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
