"""python infra/tests/test_code_quality.py
1. Every Python file in the repository parses.
2. No secret-like literal anywhere in the code (account keys, SAS signatures, private keys, long api-key values).
3. No bare `except:` in the applications (src/).
4. The files tidied on 16 Oct keep no unused import - and no other module imported the removed names from them, which is what made
   each removal safe (the suites that load these files ran green before and after: docs/code-quality-report-2026-10-16.md).
    """
import importlib.util, os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
spec = importlib.util.spec_from_file_location("cq", os.path.join(ROOT, ".github", "scripts", "code_quality_scan.py"))
cq = importlib.util.module_from_spec(spec); spec.loader.exec_module(cq)

# (file, the names removed from its imports on 16 Oct)
TIDIED = [
    ("data/build_authorities.py", ["re", "unicodedata"]), ("data/create_indexes.py", ["sys"]), ("data/joconde_curate.py", ["os"]),
    ("data/load_events.py", ["sys", "uuid"]), ("data/tests/test_drill_compare.py", ["datetime"]), ("data/tests/test_stage_collection.py", ["collections"]),
    ("eval/m13_intake.py", ["strip_jpeg_metadata"]), ("src/agents/folio_tools.py", ["sys"]), ("src/agents/tests/test_app_telemetry.py", ["time"]),
    ("src/agents/tests/test_licensing.py", ["json"]),
]

ok = fail = 0
def check(cond, msg):
    global ok, fail
    if cond: ok += 1
    else: fail += 1; print("FAIL:", msg)

counts, findings = cq.scan(ROOT)
check(counts["python_files"] > 50, f"the scan found the repository's Python files ({counts['python_files']})")
check(not [f for f in findings if f[1] == "syntax"], "every Python file parses: " + "; ".join(f"{f[0]}:{f[2]}" for f in findings if f[1] == "syntax"))
check(not [f for f in findings if f[1] == "secret"], "no secret-like literal: " + "; ".join(f"{f[0]}:{f[2]}" for f in findings if f[1] == "secret"))
check(not [f for f in findings if f[1] == "bare-except" and f[0].startswith("src/")], "no bare except in src/")

# the scanner itself finds what it should (a self-test on small samples)
sample = "import os, sys\nimport json\ntry:\n    import yaml\nexcept ImportError:\n    yaml = None\ndef f(a=[]):\n    try:\n        return json.dumps(a)\n    except:\n        pass\n"
kinds = sorted(k for k, _, _ in cq.scan_python("sample.py", sample))
check(kinds == ["bare-except", "mutable-default", "unused-import", "unused-import"], f"scanner self-test on a sample: {kinds}")
check(cq.scan_python("bad.py", "def x(:\n")[0][0] == "syntax", "scanner reports a file that does not parse")
check(any(rx.search("DefaultEndpointsProtocol=https;AccountName=x;AccountKey=" + "A" * 86 + "==") for _, rx in cq.SECRET_PATTERNS), "scanner sees a storage key")
check(not any(rx.search('api_key = os.environ["AZURE_OPENAI_API_KEY"]') for _, rx in cq.SECRET_PATTERNS), "an environment-variable lookup is not a secret")
check(cq.scan_powershell("$ErrorActionPreference = 'Stop'\nWrite-Host hi\n") == [] and cq.scan_powershell("Write-Host hi\n"), "PowerShell stop rule")
# unit 24b (21 Oct 2026): an az argument that reaches cmd.exe unquoted with a parenthesis breaks az.cmd ("-o was unexpected at this
# time": alerts-platform.ps1 -Probe on the dev box, 21 Oct 11:34) - the lint finds it, in a literal, a variable or a continued line
_bad24 = ['$n = az monitor metrics list --resource $id --metric Requests --query "sum(value[0].timeseries[].data[].total)" -o tsv\n',
          '$q = "max(value[0].timeseries[].data[].maximum)"\n$r = az monitor metrics list --resource $id --query $q -o tsv\n',
          'az monitor metrics list --resource $id `\n    --query "length(value)" -o tsv\n']
_good24 = ('$vals = @(az monitor metrics list --resource $id --query "value[0].timeseries[].data[].total" -o tsv)\n'
           '$has = az role assignment list --query "[?roleDefinitionName==\'X\'] | length(@)" -o tsv\n'
           'Write-Host "  dev box:  az monitor metrics list --query sum(x) -o tsv"\n'
           'az containerapp update -n ("ca-" + $x) --output none 2>&1\n# az monitor metrics list --query "sum(x)"\n')
check([[k for k, *_ in cq.scan_az_args(s)] for s in _bad24] == [["ps-cmd-paren"]] * 3 and cq.scan_az_args(_good24) == [],
      "PowerShell lint (unit 24b): an az argument with a parenthesis and no space is found (a literal, a variable, a continued line); "
      "a quoted argument with a space, a printed command, an expression argument and a comment are not")
_paren24 = [f for f in findings if f[1] == "ps-cmd-paren"]
check(not _paren24, "no PowerShell file hands az a parenthesis cmd.exe would see unquoted: " + "; ".join(f"{f[0]}:{f[2]}" for f in _paren24))

for rel, names in TIDIED:
    path = os.path.join(ROOT, rel)
    if not os.path.exists(path):
        print(f"skip: {rel} is not in this tree"); continue
    text = open(path, encoding="utf-8").read()
    own = [f for f in cq.scan_python(path, text) if f[0] in ("unused-import", "syntax")]
    check(not own, f"{rel}: still clean ({own})")
    mod = os.path.splitext(os.path.basename(rel))[0]
    for n in names:
        users = []
        for d, dirs, files in os.walk(ROOT):
            dirs[:] = [x for x in dirs if x not in cq.SKIP_DIRS]
            for fn in files:
                if fn.endswith(".py"):
                    t = open(os.path.join(d, fn), encoding="utf-8", errors="replace").read()
                    if re.search(rf"\bfrom\s+[\w.]*\b{mod}\s+import\s+[^\n]*\b{n}\b", t) or re.search(rf"\b{mod}\.{n}\b", t):
                        users.append(fn)
        check(not users, f"{rel}: no module takes `{n}` from {mod} ({users})")

print(f"{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)
