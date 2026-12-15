"""code_quality_scan.py - unit 25 (G-24, 16 Oct 2026). A READ-ONLY code-quality scan of the repository: it changes nothing.
    python .github/scripts/code_quality_scan.py [--root .] [--json]
Python (by its syntax tree): files that do not parse, unused imports, bare `except:`, errors swallowed silently (`except ...: pass`),
the same function defined twice in one scope, mutable default arguments, f-strings with nothing to fill, very long functions and modules.
Every text file: secret-like literals (account keys, SAS signatures, private keys, long api-key values). PowerShell: scripts that do not
stop on the first error. The report (docs/code-quality-report-2026-10-16.md) quotes this scan; infra/tests/test_code_quality.py guards
the fixes made and the two repository-wide rules (everything parses; no secret in the code).
    """
import argparse, ast, json, os, re, sys

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".pytest_cache"}
TEXT_EXT = {".py", ".ps1", ".psm1", ".json", ".bicep", ".bicepparam", ".yml", ".yaml", ".md", ".xml", ".html", ".js", ".css", ".env", ".txt", ".toml", ".cfg", ".ini"}
SECRET_PATTERNS = [
    ("storage account key", re.compile(r"AccountKey=[A-Za-z0-9+/]{40,}={0,2}")),
    ("SAS signature", re.compile(r"[?&]sig=[A-Za-z0-9%+/]{30,}")),
    ("private key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("api key value", re.compile(r"(?i)\b(?:api[-_]?key|subscription[-_]?key|ocp-apim-subscription-key)\b[\"']?\s*[:=]\s*[\"'][A-Za-z0-9]{32,}[\"']")),
    ("connection string with a key", re.compile(r"(?i)(?:SharedAccessKey|AccessKey)=[A-Za-z0-9+/]{30,}={0,2}")),
]
LONG_FUNCTION = 120     # lines
BIG_MODULE = 2500       # lines

def walk(root):
    for d, dirs, files in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        for f in sorted(files):
            yield os.path.join(d, f)

def rel(root, p): return os.path.relpath(p, root).replace(os.sep, "/")

class Names(ast.NodeVisitor):
    """Every name a module uses (loads, attribute bases, names inside string annotations and __all__)."""
    def __init__(self): self.used = set()
    def visit_Name(self, n): self.used.add(n.id)
    def visit_Attribute(self, n):
        b = n
        while isinstance(b, ast.Attribute): b = b.value
        if isinstance(b, ast.Name): self.used.add(b.id)
        self.generic_visit(n)
    def visit_Constant(self, n):
        if isinstance(n.value, str) and len(n.value) < 200 and re.fullmatch(r"[A-Za-z_][\w\.\[\], ]*", n.value or "-"):
            self.used.update(re.findall(r"[A-Za-z_]\w*", n.value))      # string annotations and __all__ entries

def _guarded(node, parents):
    """An import inside `try: ... except ImportError` is an availability probe, not an unused import."""
    p = parents.get(node)
    while p is not None:
        if isinstance(p, ast.Try) and any(isinstance(h.type, ast.Name) and h.type.id in ("ImportError", "ModuleNotFoundError", "Exception")
                                          or isinstance(h.type, ast.Tuple) for h in p.handlers if h.type is not None):
            return True
        p = parents.get(p)
    return False

def scan_python(path, text):
    out = []
    try:
        tree = ast.parse(text, filename=path)
    except SyntaxError as e:
        return [("syntax", e.lineno or 0, f"does not parse: {e.msg}")]
    parents = {}
    for p in ast.walk(tree):
        for c in ast.iter_child_nodes(p): parents[c] = p
    nv = Names(); nv.visit(tree)
    base = os.path.basename(path)
    specs = {id(n.format_spec) for n in ast.walk(tree) if isinstance(n, ast.FormattedValue) and n.format_spec is not None}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)) and base != "__init__.py":
            if isinstance(node, ast.ImportFrom) and node.module == "__future__": continue
            if _guarded(node, parents): continue
            for a in node.names:
                if a.name == "*": continue
                bound = (a.asname or a.name).split(".")[0]
                if bound not in nv.used:
                    out.append(("unused-import", node.lineno, f"`{a.name}` is imported but never used"))
        elif isinstance(node, ast.ExceptHandler):
            if node.type is None:
                out.append(("bare-except", node.lineno, "bare `except:` (also catches KeyboardInterrupt and SystemExit)"))
            elif all(isinstance(s, ast.Pass) for s in node.body):
                out.append(("silent-except", node.lineno, "an error is swallowed with `pass` and nothing is logged"))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            n = (node.end_lineno or node.lineno) - node.lineno + 1
            if n > LONG_FUNCTION: out.append(("long-function", node.lineno, f"`{node.name}` is {n} lines long"))
            for dflt in node.args.defaults + [d for d in node.args.kw_defaults if d is not None]:
                if isinstance(dflt, (ast.List, ast.Dict, ast.Set)):
                    out.append(("mutable-default", node.lineno, f"`{node.name}` has a mutable default argument"))
        elif isinstance(node, ast.JoinedStr) and id(node) not in specs and not any(isinstance(v, ast.FormattedValue) for v in node.values):
            out.append(("empty-fstring", node.lineno, "an f-string with nothing to fill"))
    for scope in [tree] + [n for n in ast.walk(tree) if isinstance(n, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))]:
        seen = {}
        for st in scope.body:
            if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                decos = [ast.unparse(d) for d in st.decorator_list]
                if any(d.endswith((".setter", ".deleter")) or d in ("overload", "typing.overload") or ".register" in d or d.startswith(("app.", "router.", "bp.")) for d in decos):
                    continue
                if st.name in seen:
                    out.append(("redefined", st.lineno, f"`{st.name}` is defined again (first at line {seen[st.name]}); the first is dead code"))
                seen[st.name] = st.lineno
    lines = text.count("\n") + 1
    if lines > BIG_MODULE: out.append(("big-module", 1, f"{lines} lines in one module"))
    return out

# unit 24b (21 Oct 2026): an az argument that reaches cmd.exe unquoted with a parenthesis. On Windows az is a batch file (az.cmd);
# PowerShell 5.1 passes an argument without a space unquoted, so a JMESPath function such as --query "sum(value[].total)" breaks
# az.cmd's own parenthesised blocks ("-o was unexpected at this time": alerts-platform.ps1 -Probe, dev box, 21 Oct 11:34).
def _ps_in_string(line, upto):
    dq = sq = False; i = 0
    while i < upto:
        ch = line[i]
        if ch == "`" and dq: i += 2; continue
        if ch == '"' and not sq: dq = not dq
        elif ch == "'" and not dq: sq = not sq
        i += 1
    return dq or sq

def _ps_args(s):
    toks, i, n = [], 0, len(s)
    while i < n:
        while i < n and s[i] in " \t": i += 1
        if i >= n or s[i] in "|;})": break
        j, cur, depth = i, "", 0
        while j < n:
            ch = s[j]
            if depth == 0 and (ch in " \t|;})"): break
            if ch in "\"'":
                k = j + 1
                while k < n and not (s[k] == ch and (ch == "'" or s[k - 1] != "`")): k += 1
                cur += s[j:k + 1]; j = k + 1; continue
            if ch == "$" and j + 1 < n and s[j + 1] == "(": depth += 1; cur += "$("; j += 2; continue
            if ch == "(" and depth: depth += 1
            if ch == ")" and depth: depth -= 1
            cur += ch; j += 1
        toks.append(cur); i = j
    return toks

def _ps_values(tok, assigns):
    if re.fullmatch(r"\$\w+", tok): return assigns.get(tok[1:].lower(), [])
    if tok.startswith(("@", "$", "(")): return []          # a splat, an expression: computed, not read here
    if len(tok) >= 2 and tok[0] == tok[-1] and tok[0] in "\"'":
        v = tok[1:-1]
        if tok[0] == '"': v = re.sub(r"\$\{?\w+(:\w+)?\}?", "X", re.sub(r"\$\([^)]*\)", "X", v))
        return [v]
    return [tok]

def scan_az_args(text):
    lines = re.sub(r"(?s)<#.*?#>", lambda m: "\n" * m.group(0).count("\n"), text).replace("\r\n", "\n").split("\n")
    assigns = {}
    for ln in lines:
        m = re.match(r"\s*\$(\w+)\s*=\s*([\"'])(.*)\2\s*(#.*)?$", ln)
        if m: assigns.setdefault(m.group(1).lower(), []).extend(_ps_values(m.group(2) + m.group(3) + m.group(2), {}))
    out, i = [], 0
    while i < len(lines):
        start, ln = i, lines[i]
        while ln.rstrip().endswith("`") and i + 1 < len(lines):
            i += 1; ln = ln.rstrip()[:-1] + " " + lines[i].strip()
        i += 1
        if ln.lstrip().startswith("#"): continue
        for m in re.finditer(r"(?:^|(?<=[\s=(@{;|]))az\s+(?=[a-z])", ln):
            if _ps_in_string(ln, m.start()): continue
            for tok in _ps_args(ln[m.end():]):
                if any(("(" in v or ")" in v) and not re.search(r"\s", v) for v in _ps_values(tok, assigns)):
                    out.append(("ps-cmd-paren", start + 1, f"az argument {tok[:60]} reaches cmd.exe unquoted with a parenthesis (az.cmd breaks: '... was unexpected at this time') - read the values and compute in PowerShell"))
    return out

def scan_powershell(text):
    t = re.sub(r"(?s)<#.*?#>", "", text)
    out = scan_az_args(text)
    if not re.search(r"(?im)^\s*\$ErrorActionPreference\s*=\s*['\"]Stop['\"]", t) and not re.search(r"(?im)-ErrorAction\s+Stop", t):
        out.insert(0, ("ps-no-stop", 1, "does not stop on the first error ($ErrorActionPreference = 'Stop' not set)"))
    return out

def scan(root):
    findings, counts = [], {"python_files": 0, "python_lines": 0, "powershell_files": 0, "text_files": 0}
    for p in walk(root):
        ext = os.path.splitext(p)[1].lower()
        if ext not in TEXT_EXT: continue
        try: text = open(p, encoding="utf-8", errors="replace").read()
        except OSError: continue
        r = rel(root, p); counts["text_files"] += 1
        if ext == ".py":
            counts["python_files"] += 1; counts["python_lines"] += text.count("\n") + 1
            findings += [(r, *f) for f in scan_python(p, text)]
        elif ext in (".ps1", ".psm1"):
            counts["powershell_files"] += 1
            findings += [(r, *f) for f in scan_powershell(text)]
        if r.endswith("code_quality_scan.py") or r.startswith("docs/code-quality-report"): continue
        for name, rx in SECRET_PATTERNS:
            for m in rx.finditer(text):
                findings.append((r, "secret", text.count("\n", 0, m.start()) + 1, f"{name}-like literal"))
    return counts, findings

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--root", default="."); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    counts, f = scan(a.root)
    if a.json:
        print(json.dumps({"counts": counts, "findings": [dict(zip(("file", "kind", "line", "detail"), x)) for x in f]}, indent=1)); return 0
    kinds = {}
    for x in f: kinds[x[1]] = kinds.get(x[1], 0) + 1
    print(json.dumps(counts)); print(json.dumps(dict(sorted(kinds.items()))))
    for x in f: print(f"{x[0]}:{x[2]}  {x[1]}  {x[3]}")
    return 1 if any(x[1] in ("syntax", "secret", "ps-cmd-paren") for x in f) else 0   # ps-cmd-paren: unit 24b

if __name__ == "__main__":
    sys.exit(main())
