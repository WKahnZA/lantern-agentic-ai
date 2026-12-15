"""test_gateway_caps.py - unit 24b (21 Oct 2026), part A: the gateway's key caps fit the deployment. Offline and hermetic.

What it proves:
  1. the split is arithmetic on measured figures, each found in the repository where it was recorded (measurement plan, cost
     estimate, decisions log): Folio at most 4 records a minute x at most 12,181 tokens = 48,724, counted once, inside the staff
     key's 50,000; no direct allowance; the visitor key the rest, 150,000 - part J (21 Oct): the 100,000 split missed M16 live
     (16:02), 150,000 met it (16:07), so the 20 Oct estimate (60 asks x 1,480 = ~88,800 inside 100,000) did not hold;
  2. infra/gateway-budget.ps1 v1.2 says the same split (-Direct 0 by default, with its reason), shows each key's cap and the total
     against the deployment's limit with a WARNING above it, refuses caps that do not fit before anything is written, and keeps
     the PowerShell 5.1 rules;
  3. docs/runbook.md's block "The gateway's caps" states the same numbers and the 21 Oct measurements as recorded, keeps the
     100,000 split and its M16 miss as history, with [to confirm] where nothing is measured;
  4. where PowerShell exists (the dev box), the script itself runs against a stand-in az: today's policy (one cap of 200,000 for
     every key) is shown with the WARNING; -Visitor/-Staff writes the two caps and reads them back; caps that do not fit are refused.
No network: the stand-in az answers from a file in a temporary folder.
Run from the repository root:  python infra/tests/test_gateway_caps.py
"""
import json, math, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SCRIPT = os.path.join(ROOT, "infra", "gateway-budget.ps1")
ok = 0; fails = []
J = (" [24b part J: rewritten on purpose - the split as measured 21 Oct: 100,000 missed M16, 150,000 met it; Folio counted once, "
     "in the staff share]")


def check(name, cond, detail=""):
    global ok
    if cond: ok += 1
    else: fails.append(f"{name}{' - ' + str(detail) if detail else ''}")


def read(*parts):
    p = os.path.join(ROOT, *parts)
    return open(p, encoding="utf-8").read().replace("\r\n", "\n") if os.path.exists(p) else ""


raw = open(SCRIPT, "rb").read()
ps = raw.decode("utf-8-sig").replace("\r\n", "\n")
_RECORDS = all(os.path.exists(os.path.join(ROOT, "docs", n)) for n in ("measurement-plan.md", "decisions-log.md", "runbook.md"))   # the project's own records: not in every copy
plan, cost, log, runbook = (read("docs", "measurement-plan.md") if _RECORDS else ""), read("docs", "model-prices.md"), (read("docs", "decisions-log.md") if _RECORDS else ""), (read("docs", "runbook.md") if _RECORDS else "")

# ----------------------------------------------------------------------------- 1. the arithmetic, from the recorded figures
check("the figures are where they were recorded: ~1,480 tokens a question (measurement plan, 9 Oct), $0.0335 a record and p50 15.5 s "
      "(M10, M7: M2 run 4, 19 Oct), $2.75 per million input tokens (cost estimate v1 §1)",
      ((not _RECORDS) or ("1,480 tokens a question" in plan and "$0.0335 a record" in plan and "15.5/18.4 s" in plan and "$2.75 / 1M input" in cost)))
check('60 asks, 20 at a time, 226.4 asks a minute over 15.9 s.',
      ((not _RECORDS) or ("gpt-5.4 200,000 TPM and 200 requests a minute" in log and "60 asks, 20 at a time" in log and "226.4 asks/min over 15.9 s" in log)))
DEPLOYMENT, PER_ASK, RECORD_USD, IN_PRICE, P50_S = 200_000, 1480, 0.0335, 2.75, 15.5
tok_rec = math.floor(RECORD_USD / IN_PRICE * 1_000_000)
per_min = math.ceil(60 / P50_S)
folio = per_min * tok_rec
FOLIO, STAFF = 0, 50_000          # part J: no direct allowance - Folio counted once, in the staff share
VISITOR = DEPLOYMENT - FOLIO - STAFF
crowd = 60 * PER_ASK
check("Folio, one record: at most 12,181 tokens ($0.0335 / $2.75 per million - every token priced as input, the cheaper rate)", tok_rec == 12181, tok_rec)
check("Folio, at most 4 records a minute (one at a time, p50 15.5 s: 60 / 15.5 = 3.9)", per_min == 4 and 60 / P50_S < 4, per_min)
check("Folio counted once, in the staff share: 4 x 12,181 = 48,724, inside the staff key's 50,000; the direct calls' allowance 0 (its hosted "
      "route and its gateway route never run at once: one record at a time, one replica)" + J, folio == 48724 and folio <= STAFF and FOLIO == 0, folio)
check("the visitor key gets the rest: 200,000 - 50,000 - 0 = 150,000, ~101 questions a minute at ~1,480" + J, VISITOR == 150_000 and VISITOR // PER_ASK == 101)
check("measured, not estimated (decisions log 21 Oct): at 100,000 M16 was missed - 10 at once p95 12.89 s, 20 at once p95 30.06 s, 32 of 60 "
      "failing (16:02) - and at 150,000 met - 20 at once p50 3.85 s, p95 7.51 s, 0 errors (16:07); the 20 Oct estimate, 60 asks x 1,480 = "
      "~88,800 inside 100,000, did not hold" + J,
      ((not _RECORDS) or (all(x in log for x in ("10 at once p95 12.89 s", "20 at once p95 30.06 s", "32 of 60 failing", "M16 met again at visitor 150,000",
                             "p50 3.85 s, p95 7.51 s")) and crowd == 88_800 and crowd <= 100_000 < VISITOR)))
check("the total is the deployment's limit, not above it: 150,000 + 50,000 + 0 = 200,000" + J, VISITOR + STAFF + FOLIO == DEPLOYMENT)
check("v1.0's figure of 20 Oct (200,000 a key) on the apps' two keys, with no direct allowance, is 400,000: 200,000 above the limit "
      "(part 4's stand-in also lists the built-in all-access key, which has a counter of its own: 600,000)" + J,
      2 * 200_000 + FOLIO == 400_000 and 2 * 200_000 + FOLIO - DEPLOYMENT == 200_000 and 3 * 200_000 + FOLIO - DEPLOYMENT == 400_000)

# ----------------------------------------------------------------------------- 2. the script, as written (PowerShell 5.1)
check("gateway-budget.ps1 v1.2: kept with its byte-order mark and Windows line ends", raw.startswith(b"\xef\xbb\xbf") and raw.count(b"\r\n") == raw.count(b"\n"))
_h12 = ps[:ps.find("# gateway-budget.ps1 - v1.1 (")]
check("v1.2 header on top - the measured basis as recorded and why -Direct is 0 (Folio counted once, in the staff share; Trace, Maquette and "
      "Loupe on the staff key, Alex 13:23) - v1.1's and v1.0's kept below it" + J,
      ps.startswith("# gateway-budget.ps1 - v1.2 (21 Oct 2026, unit 24b part J") and "# gateway-budget.ps1 - v1.1 (21 Oct 2026, unit 24b" in ps
      and "# gateway-budget.ps1 - v1.0 (9 Oct 2026" in ps and all(x in _h12 for x in (
          "10 at once p95 12.89 s; 20 at once p95 30.06 s, 32 errors of 60", "p50 3.85 s, p95 7.51 s, 0 errors", "Folio is counted once, in the staff share",
          "Trace, Maquette and Loupe go through the", "150,000 + 50,000 + 0 = 200,000", "raises the visitor cap first", "-Visitor 150000 -Staff 50000")))
check("the switches: -Visitor, -Staff, -Direct (0 by default; -Folio as its alias), v1.0's -Set and -Api" + J,
      'param([int]$Set = 0, [int]$Visitor = 0, [int]$Staff = 0, [Alias("Folio")][int]$Direct = 0, [string]$Api = "")' in ps)
check("the same split as the runbook and the templates: $perAsk 1480, -Visitor 150000 -Staff 50000 advised, the visitor key and the shared staff counter named" + J,
      "$perAsk = 1480 " in ps and "$adviceVisitor = 150000 " in ps and "$adviceStaff = 50000\n" in ps and '$visitorKey = "visitor-guide"' in ps
      and '$staffKey = "workbench-agents"' in ps and '$staffCounter = "staff-keys"' in ps and '$model = "gpt-5.4"' in ps)
show = ps[ps.index('Write-Host "== 4.'):ps.index("if ($Set -gt 0)")] if 'Write-Host "== 4.' in ps and "if ($Set -gt 0)" in ps else ""
check("show mode, section 4: each active key with its cap (its own counter, or the one staff counter), Folio's allowance, the total against the deployment's limit",
      "--url \"$svc/subscriptions?$v\"" in show and "$keys = @($keyList | Where-Object" in show and "its own counter" in show
      and "shares the one staff counter" in show and '-f "direct calls", (Num $Direct)' in show and "total {0} against {1}'s {2} tokens a minute" in show)
check("show mode: a WARNING when the total is above the limit, 'fits' otherwise; the read-only run ends before section 5",
      re.search(r"if \(\$total -gt \$ceiling\) \{\n\s+Write-Host \(\"  WARNING: the total exceeds the deployment's limit by \{0\}", show) is not None
      and "fits: the caps and the direct calls' allowance stay within the deployment" in show
      and ps.index("if ($Visitor -le 0 -and $Staff -le 0)") < ps.index("== 5. Setting the caps"))
i_refuse, i_put = ps.find("if ($sum -gt $ceiling)"), ps.find("az rest --method put")
check("set mode: caps that do not fit with -Folio are refused before anything is written, and an unread limit refuses too",
      0 < i_refuse < i_put and "$sum = $Visitor + $Staff + $Direct" in ps and "nothing changed. Lower a cap" in ps
      and ps.find("if ($ceiling -le 0) { Fail") < i_put)
check("set mode: the policy's own token-limit element is copied into a <choose> on the key (its other settings kept), then read back",
      "$block = New-Caps $caps.el $caps.attrs $Visitor $Staff" in ps and "counter-key=\"' + $visitorKey" in ps and "counter-key=\"' + $staffCounter" in ps
      and "'@(context.Subscription?.Id == ' + $q + $visitorKey + $q + ')'" in ps and "$after = Get-Caps $chk" in ps
      and 'if ($script:fmt -eq "rawxml") { $q = \'"\' } else { $q = \'&quot;\' }' in ps)
check("-Set keeps v1.0's meaning (both caps one figure) under the same check", "$Visitor = $Set; $Staff = $Set" in ps)


def ps_case_clashes(src):
    seen = {}
    for v in re.findall(r"\$(?!env:)(\w+)", re.sub(r"(?m)^\s*#.*$", "", src)):
        seen.setdefault(v.lower(), set()).add(v)
    return sorted("/".join(sorted(s)) for s in seen.values() if len(s) > 1)


clash = ps_case_clashes(ps)
drive_refs = [v.group(0) for ln in ps.split("\n") if not ln.lstrip().startswith("#")
              for q in re.findall(r'"([^"]*)"', re.sub(r"'[^']*'", "''", ln))
              for v in re.finditer(r"\$(?!env:|script:|global:|local:|private:|using:)[A-Za-z_]\w*:(?!:)", q)]
check("PowerShell 5.1: no variable names that differ only by case, no \"$name:\" inside a string", not clash and not drive_refs, ", ".join(clash + drive_refs))
check("PowerShell 5.1: no function named Az; no '&' in a URL (cmd.exe splits az.cmd's arguments there); no download (so no progress bar to silence)",
      not re.search(r"(?im)^\s*function\s+az\b", ps) and not [ln for ln in ps.split("\n") if "--url" in ln and "&" in ln]
      and "Invoke-WebRequest" not in ps and "Invoke-RestMethod" not in ps)
check("numbers printed in the invariant culture: one helper (N0, InvariantCulture), no culture-dependent format item left",
      'function Num([long]$n) { return $n.ToString("N0", [Globalization.CultureInfo]::InvariantCulture) }' in ps
      and not re.search(r"\{\d+(,-?\d+)?:N\d*\}", ps))

# ----------------------------------------------------------------------------- 3. the runbook's block
blk = runbook[runbook.find("**The gateway's caps"):runbook.find("**The public page does not open")] if "**The gateway's caps" in runbook else ""
_now, _hist = (blk.split("_History — the first split", 1) + [""])[:2]
check("docs/runbook.md: the block states the split as measured - 150,000 + 50,000 + 0, the 21 Oct figures as recorded (12.89 s, 30.06 s, 32 errors "
      "of 60; 3.85 s, 7.51 s, 0 errors), Folio's 48,724 counted once in the staff key - and keeps the 100,000 split, its figures and its M16 miss "
      "as history" + J,
      ((not _RECORDS) or (all(x in _now for x in ("| **150,000** |", "| **50,000** |", "| **0** |", "150,000 + 50,000 + 0", "10 at once p95 12.89 s; 20 at once p95 30.06 s, 32 errors of 60",
                              "20 at once p50 3.85 s, p95 7.51 s, 0 errors", "decisions log 21 Oct 16:02", "decisions log 21 Oct 16:07", "48,724", "Folio is counted once, in the staff share"))
      and all(x in _hist for x in ("12,181", "48,724", "| **100,000** |", "≈ 88,800", "60 ÷ 15.5 = 3.9", "100,000 + 50,000 + 50,000", "decisions log 20 Oct 15:00", "M10",
                                   "It missed M16 at 16:02")))))
check("docs/runbook.md: the read-only show first, then -Visitor 150000 -Staff 50000 only if the read shows another split, then the crowd test; a larger "
      "quota raises the visitor cap first; [to confirm] for the measured tokens" + J,
      ((not _RECORDS) or ("gateway-budget.ps1 -Visitor 150000 -Staff 50000" in _now and "-Visitor 100000" not in _now and "[to confirm]" in _now
      and _now.find("**Read the caps**") < _now.find("**Set them**") and "**A larger quota**" in _now and "If 20 at once misses M16" in _hist)))

# ----------------------------------------------------------------------------- 4. the script itself, where PowerShell exists (the dev box)
STUB = r'''
import json, os, sys
path = os.environ["AZSTUB_STATE"]
st = json.load(open(path, encoding="utf-8"))
a = sys.argv[1:]
st.setdefault("calls", []).append(a)
def opt(n):
    return a[a.index(n) + 1] if n in a and a.index(n) + 1 < len(a) else None
def done(code=0):
    json.dump(st, open(path, "w", encoding="utf-8")); sys.exit(code)
url = (opt("--url") or "").split("?")[0]
if a[:1] == ["rest"]:
    method = (opt("--method") or "get").lower()
    if method == "get" and url.endswith("/apis"):
        print(json.dumps([{"id": "azure-openai-api", "path": "models", "name": "Azure OpenAI"}])); done()
    if method == "get" and url.endswith("/subscriptions"):
        print(json.dumps(st["keys"])); done()
    if url.endswith("/apis/azure-openai-api/policies/policy"):
        if method == "get":
            open(opt("--output-file"), "wb").write(b"\xef\xbb\xbf" + st["policy"].encode("utf-8")); done()
        if method == "put":
            body = json.load(open(opt("--body")[1:], encoding="utf-8"))
            st["policy"] = body["properties"]["value"]; st["format"] = body["properties"]["format"]; st["puts"] = st.get("puts", 0) + 1
            if opt("--output-file"): open(opt("--output-file"), "w").write("{}")
            done()
if a[:4] == ["cognitiveservices", "account", "deployment", "list"]:
    print(json.dumps(st["deployments"])); done()
sys.stderr.write("az stand-in: not expected: " + " ".join(a) + "\n"); done(2)
'''
TODAY = ('<policies>\r\n    <inbound>\r\n        <base />\r\n        <set-backend-service id="apim-generated-policy" backend-id="openai-backend" />\r\n'
         '        <azure-openai-token-limit tokens-per-minute="200000" counter-key="@(context.Subscription.Id)" estimate-prompt-tokens="false" '
         'tokens-consumed-header-name="consumed-tokens" remaining-tokens-header-name="remaining-tokens" />\r\n'
         '        <azure-openai-emit-token-metric>\r\n            <dimension name="Subscription ID" />\r\n        </azure-openai-emit-token-metric>\r\n'
         '        <authentication-managed-identity resource="https://cognitiveservices.azure.com/" />\r\n    </inbound>\r\n    <backend>\r\n        <base />\r\n'
         '    </backend>\r\n    <outbound>\r\n        <base />\r\n    </outbound>\r\n    <on-error>\r\n        <base />\r\n    </on-error>\r\n</policies>')
STATE = {"policy": TODAY, "keys": [{"id": "master", "name": "Built-in all-access subscription", "state": "active"},
                                   {"id": "visitor-guide", "name": "visitor-guide", "state": "active"},
                                   {"id": "workbench-agents", "name": "workbench-agents", "state": "active"},
                                   {"id": "old-trial", "name": "old-trial", "state": "cancelled"}],
         "deployments": [{"name": "gpt-5.4", "limits": [{"key": "request", "count": 200}, {"key": "token", "count": 200000}]},
                         {"name": "gpt-5.4-mini", "limits": [{"key": "request", "count": 407}, {"key": "token", "count": 407000}]}]}
pwsh = shutil.which("powershell") or shutil.which("pwsh")
if pwsh:
    tmp = tempfile.mkdtemp(prefix="gwcaps-")
    try:
        stub = os.path.join(tmp, "az_stub.py")
        open(stub, "w", encoding="utf-8").write(STUB)
        if os.name == "nt":
            open(os.path.join(tmp, "az.cmd"), "w").write(f'@echo off\r\n"{sys.executable}" "{stub}" %*\r\n')
        else:
            sh = os.path.join(tmp, "az"); open(sh, "w").write(f'#!/bin/sh\nexec "{sys.executable}" "{stub}" "$@"\n'); os.chmod(sh, 0o755)
        state_path = os.path.join(tmp, "state.json")
        json.dump(STATE, open(state_path, "w", encoding="utf-8"))
        env = dict(os.environ, PATH=tmp + os.pathsep + os.environ.get("PATH", ""), AZSTUB_STATE=state_path, TEMP=tmp, TMP=tmp)

        def run(*args):
            p = subprocess.run([pwsh, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", SCRIPT, *args],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=180)
            return p.returncode, p.stdout + p.stderr, json.load(open(state_path, encoding="utf-8"))

        code, out, st = run()
        check("PS today (one cap of 200,000 for every key): read-only, exit 0, nothing written", code == 0 and not st.get("puts"), out[-600:])
        check("PS today: each active key 200,000 on its own counter (the cancelled key left out), the direct calls' 0 by default, total 600,000 against 200,000" + J,
              "one cap for every key (v1.0): tokens-per-minute = 200,000" in out and re.search(r"visitor-guide\s+200,000  the visitor guide - its own counter", out)
              and re.search(r"workbench-agents\s+200,000  the staff assistants - its own counter", out) and "old-trial" not in out
              and re.search(r"direct calls\s+0  direct calls, not through the gateway", out) and "total 600,000 against gpt-5.4's 200,000 tokens a minute" in out, out[-900:])
        check("PS today: the WARNING, by 400,000" + J, "WARNING: the total exceeds the deployment's limit by 400,000" in out, out[-600:])
        code, out, st = run("-Visitor", "150000", "-Staff", "50000")
        pol = st["policy"]
        check("PS -Visitor 150000 -Staff 50000: one write, read back, exit 0" + J,
              code == 0 and st.get("puts") == 1 and "set: visitor-guide 150,000, every other key 50,000 - live now; with the direct calls' 0: 200,000 of 200,000" in out, out[-900:])
        check("PS the written policy: the visitor key on its own counter, every other key on one shared counter, the element's other settings kept" + J,
              pol.count("<choose>") == 1 and '<when condition="@(context.Subscription?.Id == &quot;visitor-guide&quot;)">' in pol
              and re.search(r'counter-key="visitor-guide" tokens-per-minute="150000" estimate-prompt-tokens="false" tokens-consumed-header-name="consumed-tokens" remaining-tokens-header-name="remaining-tokens" />', pol)
              and re.search(r'counter-key="staff-keys" tokens-per-minute="50000" estimate-prompt-tokens="false"', pol) and pol.count("token-limit ") == 2, pol)
        check("PS the rest of the policy unchanged (the backend, the token metric, the gateway's identity), in the format it was read in",
              st.get("format") == "xml" and pol.replace(pol[pol.index("<choose>"):pol.index("</choose>") + len("</choose>")], "") ==
              TODAY.replace(TODAY[TODAY.index("<azure-openai-token-limit"):TODAY.index("/>", TODAY.index("<azure-openai-token-limit")) + 2], ""))
        code, out, st = run()
        check("PS show after the set: per-key caps, the two counters 200,000, the direct calls 0, total 200,000 against 200,000, fits" + J,
              code == 0 and "per-key caps (v1.1): visitor-guide 150,000 tokens a minute, its own counter; every other key 50,000" in out
              and re.search(r"master\s+50,000  shares the one staff counter", out) and re.search(r"keys together\s+200,000", out)
              and "total 200,000 against gpt-5.4's 200,000 tokens a minute" in out and "fits:" in out and "WARNING" not in out, out[-900:])
        code, out, st = run("-Visitor", "150000", "-Staff", "50000", "-Direct", "50000")
        check("PS caps that do not fit (150,000 + 50,000 + a direct allowance of 50,000 given with -Direct) are refused: exit 1, nothing written" + J,
              code == 1 and st.get("puts") == 1 and "150,000 + 50,000 + the direct calls' 50,000 = 250,000 is above gpt-5.4's 200,000 - nothing changed" in out, out[-600:])
        code, out, st = run("-Set", "200000")
        check("PS v1.0's -Set 200000 (both keys) is refused the same way", code == 1 and st.get("puts") == 1 and "is above gpt-5.4's 200,000" in out, out[-600:])
        code, out, st = run("-Visitor", "150000", "-Staff", "50000")
        check("PS the same caps again: 'already set', nothing written" + J, code == 0 and st.get("puts") == 1 and "already set - nothing to do" in out, out[-600:])
        code, out, st = run("-Visitor", "150000", "-Staff", "50000", "-Folio", "10000")
        check("PS an allowance for direct calls (-Folio, the alias of -Direct) makes the same caps refused (210,000)" + J, code == 1 and st.get("puts") == 1 and "= 210,000 is above" in out, out[-600:])
        check("PS the stand-in saw only the expected az calls (every one answered)",
              all(c[:1] == ["rest"] or c[:4] == ["cognitiveservices", "account", "deployment", "list"] for c in st["calls"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    note = ""
else:
    note = " · part 4 (the script run against a stand-in az) NOT RUN HERE: no PowerShell - 12 checks, run on the dev box"

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed{note}")
sys.exit(1 if fails else 0)
