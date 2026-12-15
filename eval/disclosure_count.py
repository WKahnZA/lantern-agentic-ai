r"""disclosure_count.py - the AI-disclosure count from the guide's own log (tracker L-12; measure M6) - v1.0, 14 Oct 2026 (night, staged).

    python eval\disclosure_count.py                                   the last 24 hours (--since 24h; also 90m, 7d)
    python eval\disclosure_count.py --from 2026-10-26 --to 2026-10-30   whole days in UTC, both days included
    python eval\disclosure_count.py --dry-run                         print the query and the az command; ask nothing, write nothing

M6: every answer carries the AI disclosure in the answer's language (EU AI Act art. 50 transparency duty; target 100 %).
Where the answers are: the guide writes its journal - one JSON line per step of each question (VisitorQuery, AnswerServed,
AnswerRefused: language, reason, sources, cache state, version; a salted hash of the question, never its words) - to the visitor
app's console; Container Apps sends the console to the Log Analytics workspace log-museum-demo-frc, table
ContainerAppConsoleLogs_CL (the operator workbook's section 6, the Workbench's visitor box and alert-guide-failing read the same
lines). When the guide fails, the page prints "visitor: echo failed" and shows its own hand-off.
What the log does NOT hold: the disclosure. No line says it was shown. So the count is BY CONSTRUCTION - unless a line carries
payload.disclosure (the language of the disclosure the answer carried; proposed for a later version, read here already). Before
counting, the script re-reads this clone's code and checks the construction: the guide puts DISCLOSURE[lang] into every result of
ask(), in the language its log lines name; the answer card prints result.disclosure outside every condition; the page and its
in-place fragment show the card for every result; the page's own fall-back carries the disclosure in its hand-off's language.
An answer the check cannot cover is "not proven" - never counted as disclosed. The evaluation runner's page check (the disclosure
seen on real pages, eval\echo_score.json) is printed beside it when this machine has a run.
How: az monitor log-analytics query (checked on Microsoft Learn, 14 Oct 2026: --workspace/-w the workspace GUID, --analytics-query,
--timespan ISO 8601; the command comes from the az extension "log-analytics"). The query is written to disclosure_count.kql next
to the results and passed as @file - never on the command line.
The workspace: --workspace, else VISITOR_LOG_WORKSPACE_ID, else resolved by name (az monitor log-analytics workspace show -g
rg-museum-demo -n log-museum-demo-frc --query customerId). Read-only: nothing in Azure changes.
Writes eval\disclosure_count.json - languages, reasons, versions and counts only, no visitor data. A failed run writes no results
(the last good file stays). Exit 0: measured (whatever the verdict) · 1: not measured (az, the answer's shape, the arguments).
"""
import argparse, ast, datetime, json, os, re, shutil, subprocess, sys

VERSION = "disclosure-count-v1.0-2026-10-14"
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
APP = "ca-visitor-museum-demo-frc"
RESOURCE_GROUP = "rg-museum-demo"
WORKSPACE_NAME = "log-museum-demo-frc"
WORKSPACE_ENV = "VISITOR_LOG_WORKSPACE_ID"
EXTENSION = "log-analytics"
TARGET_PCT = 100.0
NOT_LOGGED = "not-logged"
AZ_TIMEOUT_S = 300
ANSWER_EVENTS = ("AnswerServed", "AnswerRefused")
GUIDE = os.path.join("src", "agents", "echo_core.py")
PAGE_MAIN = os.path.join("src", "visitor", "app", "main.py")
PAGE_CORE = os.path.join("src", "visitor", "app", "core.py")
TEMPLATES = os.path.join("src", "visitor", "app", "templates")
_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,89}")


class NotMeasured(Exception):
    """The count could not be taken; the message says why, the hints say what to do."""
    def __init__(self, message, hints=None, detail=None):
        super().__init__(message)
        self.hints = list(hints or [])
        self.detail = list(detail or [])


# ----------------------------------------------------------------------------- the window
def _utc(text: str, end_of_day: bool) -> datetime.datetime:
    """'2026-10-26' -> that day 00:00 UTC (with end_of_day, the next day 00:00); '2026-10-26T09:30[:00][Z]' -> that instant, UTC.
    Never the machine's own time zone."""
    t = (text or "").strip().rstrip("Zz")
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            d = datetime.datetime.strptime(t, fmt).replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            continue
        return d + datetime.timedelta(days=1) if (fmt == "%Y-%m-%d" and end_of_day) else d
    raise ValueError(f"not a date: {text!r} (write 2026-10-26, or 2026-10-26T09:30 for a time in UTC)")


def _iso(d: datetime.datetime) -> str:
    return d.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def window(since: str | None = None, start: str | None = None, end: str | None = None, now: datetime.datetime | None = None) -> dict:
    """The window as the query filters it (kql), as az's --timespan (ISO 8601 duration, or None when the query alone bounds it)
    and as words."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if start or end:
        if since:
            raise ValueError("give --since or --from/--to, not both")
        if not start:
            raise ValueError("--to needs --from")
        s = _utc(start, end_of_day=False)
        e = _utc(end, end_of_day=True) if end else None
        if e is not None and e <= s:
            raise ValueError("--to is before --from")
        kql = f"TimeGenerated >= datetime({_iso(s)})" + (f" and TimeGenerated < datetime({_iso(e)})" if e else "")
        words = f"{_iso(s)} to {_iso(e) if e else 'now'} (UTC)"
        return {"kql": kql, "timespan": None, "start": _iso(s), "end": _iso(e) if e else None, "words": words}
    m = re.fullmatch(r"(\d{1,4})([mhd])", (since or "24h").strip().lower())
    if not m or int(m.group(1)) == 0:
        raise ValueError(f"--since takes minutes, hours or days: 90m, 24h, 7d (not {since!r})")
    n, unit = int(m.group(1)), m.group(2)
    span = datetime.timedelta(**{"m": {"minutes": n}, "h": {"hours": n}, "d": {"days": n}}[unit])
    timespan = f"P{n}D" if unit == "d" else f"PT{n}{unit.upper()}"
    return {"kql": f"TimeGenerated > ago({n}{unit})", "timespan": timespan, "start": _iso(now - span), "end": _iso(now),
            "words": f"the last {n}{unit}: {_iso(now - span)} to {_iso(now)} (UTC)"}


# ----------------------------------------------------------------------------- the query
def build_query(window_kql: str, app: str = APP) -> str:
    """The guide's journal lines (the workbook's own parsing, live since 12 Oct), the page's fall-back lines (the alert's predicate)
    and the page's tracebacks; one row per kind of answer. A line written twice is counted once (distinct on the event id).
    Returns no text of any line - only codes, languages, versions and counts."""
    if not _NAME.fullmatch(app or ""):
        raise ValueError(f"not a container app name: {app!r}")
    return "\n".join([
        "ContainerAppConsoleLogs_CL",
        f"| where {window_kql}",
        f"| where ContainerAppName_s == '{app}'",
        "| where Log_s has 'answerId' or Log_s has 'echo failed' or Log_s has 'Traceback'",
        "| extend j = parse_json(iff(Log_s has 'answerId', substring(Log_s, indexof(Log_s, '{')), '{}'))",
        "| extend EventName = case(isnotempty(tostring(j.type)), tostring(j.type), Log_s has 'echo failed', 'PageFallback', Log_s has 'Traceback', 'Traceback', '')",
        "| where EventName in ('VisitorQuery', 'AnswerServed', 'AnswerRefused', 'PageFallback', 'Traceback')",
        "| extend EventId = iff(isnotempty(tostring(j.id)), tostring(j.id), strcat(EventName, '|', tostring(TimeGenerated), '|', Log_s))",
        "| extend Lang = tostring(j.payload.lang), Reason = tostring(j.payload.reason), Kinds = tostring(j.payload.kinds), Cache = tostring(j.payload.cache), Version = tostring(j.writtenBy)",
        f"| extend Disclosure = iff(isnull(j.payload.disclosure), '{NOT_LOGGED}', tostring(j.payload.disclosure))",
        "| distinct EventId, EventName, Lang, Reason, Kinds, Cache, Version, Disclosure",
        "| summarize N = count() by EventName, Lang, Reason, Kinds, Cache, Version, Disclosure",
        "| order by EventName asc, Lang asc, N desc",
    ]) + "\n"


def query_args(workspace: str, kql_path: str, timespan: str | None) -> list:
    args = ["monitor", "log-analytics", "query", "--workspace", workspace, "--analytics-query", "@" + os.path.abspath(kql_path)]
    if timespan:
        args += ["--timespan", timespan]
    return args + ["--output", "json", "--only-show-errors"]


def workspace_args(resource_group: str, name: str) -> list:
    return ["monitor", "log-analytics", "workspace", "show", "--resource-group", resource_group, "--workspace-name", name,
            "--query", "customerId", "--output", "tsv", "--only-show-errors"]


# ----------------------------------------------------------------------------- az
def az_hints(text: str) -> list:
    low = (text or "").lower()
    hints = []
    if "az login" in low:
        hints.append("sign in first:  az login")
    if "extension" in low and EXTENSION in low:
        hints.append(f"the query command is an az extension - add it once:  az extension add --name {EXTENSION}")
    if any(w in low for w in ("authorizationfailed", "forbidden", "insufficientaccess", "does not have authorization")):
        hints.append(f"the signed-in account needs read access to the workspace {WORKSPACE_NAME}")
    if any(w in low for w in ("resourcenotfound", "workspacenotfound", "pathnotfound", "could not be found", "was not found")):
        hints.append(f"check the names: resource group {RESOURCE_GROUP}, workspace {WORKSPACE_NAME} (or pass --workspace)")
    if any(w in low for w in ("badargumenterror", "syntax error", "semanticerror", "semantic error")):
        hints.append("the service refused the query - run --dry-run and paste the query into the workspace's Logs page to see where")
    return hints


def az(args: list, run=None, which=None, timeout: int = AZ_TIMEOUT_S) -> str:
    """One az call, stdout back. No console input (stdin closed: az can never sit at a hidden prompt), a time limit, the
    exit code read."""
    run = run or subprocess.run
    which = which or shutil.which
    exe = which("az")
    if not exe:
        raise NotMeasured("az (the Azure CLI) was not found on this machine's PATH",
                          ["run this on the dev box, where az is installed and signed in"])
    try:
        p = run([exe] + list(args), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise NotMeasured(f"az did not answer within {timeout} s", ["try again; a smaller window (--since 24h) answers faster"])
    except OSError as ex:
        raise NotMeasured(f"az could not start ({type(ex).__name__}: {str(ex)[:120]})")
    if p.returncode != 0:
        said = [ln.rstrip() for ln in (p.stderr or p.stdout or "").splitlines() if ln.strip()][-6:]
        raise NotMeasured(f"az stopped with exit code {p.returncode}", az_hints((p.stderr or "") + (p.stdout or "")), said)
    return p.stdout or ""


def resolve_workspace(given: str | None, env: dict, run=None, which=None, resource_group: str = RESOURCE_GROUP,
                      name: str = WORKSPACE_NAME) -> tuple:
    if given:
        ws, source = given.strip(), "--workspace"
    elif (env.get(WORKSPACE_ENV) or "").strip():
        ws, source = env[WORKSPACE_ENV].strip(), WORKSPACE_ENV
    else:
        ws = az(workspace_args(resource_group, name), run, which).strip()
        source = f"resolved by name ({resource_group}/{name})"
    if not _GUID.fullmatch(ws):
        raise NotMeasured(f"the workspace ID from {source} is not a GUID: {ws[:60]!r}",
                          ["--workspace takes the workspace ID (customerId), e.g. from:  "
                           f"az monitor log-analytics workspace show -g {resource_group} -n {name} --query customerId -o tsv"])
    return ws, source


# ----------------------------------------------------------------------------- the answer's shape
def rows_from(data) -> list:
    """az's JSON: a list of row objects (the extension's shape - values may come back as text, with a TableName key), or the
    query API's {"tables": [{"columns", "rows"}]}. Anything else is refused, never guessed."""
    if isinstance(data, dict) and isinstance(data.get("tables"), list):
        tables = data["tables"]
    elif isinstance(data, dict) and isinstance(data.get("columns"), list) and isinstance(data.get("rows"), list):
        tables = [data]
    elif isinstance(data, list) and all(isinstance(r, dict) for r in data):
        return [{k: v for k, v in r.items() if k != "TableName"} for r in data]
    else:
        raise ValueError(f"unexpected shape: {type(data).__name__}")
    rows = []
    for t in tables:
        cols = [c.get("name") if isinstance(c, dict) else str(c) for c in (t.get("columns") or [])]
        for r in t.get("rows") or []:
            if not isinstance(r, list) or len(r) != len(cols):
                raise ValueError("a row does not match its columns")
            rows.append(dict(zip(cols, r)))
    return rows


def _text(v) -> str:
    s = "" if v is None else str(v).strip()
    return "" if s in ("None", "null") else s


def _kinds(v) -> list:
    s = _text(v)
    if not s:
        return []
    try:
        k = json.loads(s)
    except ValueError:
        return [s]
    return [str(x) for x in k] if isinstance(k, list) else [str(k)]


def normalise(row: dict) -> dict:
    try:
        n = int(float(_text(row.get("N")) or "nan"))
    except ValueError:
        raise ValueError(f"a count is not a number: {row.get('N')!r}")
    if n < 0:
        raise ValueError(f"a negative count: {n}")
    disclosure = row.get("Disclosure")                    # the extension writes every cell as str(value): a null cell is "None"
    unknown = disclosure is None or str(disclosure).strip() in ("None", "null")
    event = row.get("EventName") if "EventName" in row else row.get("Event")
    return {"event": _text(event), "lang": _text(row.get("Lang")).lower(), "reason": _text(row.get("Reason")),
            "kinds": _kinds(row.get("Kinds")), "cache": _text(row.get("Cache")), "version": _text(row.get("Version")),
            "disclosure": NOT_LOGGED if unknown else str(disclosure).strip().lower(), "n": n}


# ----------------------------------------------------------------------------- the construction, re-read from this clone's code
def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _const(tree: ast.Module, name: str):
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name:
            try:
                return ast.literal_eval(node.value)
            except ValueError:
                return None
    return None


def _own_nodes(fn, keep=("refused",)):
    """The nodes of `fn` and of its nested helpers named in `keep` - not of other nested functions or lambdas."""
    out, todo = [], list(ast.iter_child_nodes(fn))
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and getattr(n, "name", None) not in keep:
            continue
        out.append(n)
        todo.extend(ast.iter_child_nodes(n))
    return out


def _is_name(n, ident: str) -> bool:
    return isinstance(n, ast.Name) and n.id == ident


def _assigned_names(n) -> list:
    targets = []
    if isinstance(n, ast.Assign):
        targets = n.targets
    elif isinstance(n, (ast.AugAssign, ast.AnnAssign)):
        targets = [n.target]
    elif isinstance(n, ast.NamedExpr):
        targets = [n.target]
    elif isinstance(n, (ast.For, ast.AsyncFor)):            # a comprehension's variable stays in the comprehension (Python 3)
        targets = [n.target]
    elif isinstance(n, (ast.With, ast.AsyncWith)):
        targets = [i.optional_vars for i in n.items if i.optional_vars is not None]
    names = []
    for t in targets:
        names += [x.id for x in ast.walk(t) if isinstance(x, ast.Name)]
    return names


def check_guide(path: str) -> dict:
    """The guide: DISCLOSURE has a sentence for each of its languages; ask() builds `base` with DISCLOSURE[lang] and lang; every
    result it returns is {**base, ...} (never overriding lang or disclosure) or refused(...); lang is never changed after base is
    built; every log payload that names a language names that same lang."""
    out = {"ok": False, "table_ok": False, "ask_ok": False, "version": None, "languages": [], "problems": [], "notes": []}
    try:
        tree = ast.parse(_read(path))
    except (OSError, SyntaxError, ValueError) as ex:
        out["problems"].append(f"the guide could not be read ({type(ex).__name__}): {path}")
        return out
    out["version"] = _const(tree, "VERSION")
    langs, table = _const(tree, "LANGS"), _const(tree, "DISCLOSURE")
    if not isinstance(table, dict) or not isinstance(langs, list) or not langs:
        out["problems"].append("the guide's LANGS list or DISCLOSURE table was not found")
        return out
    empty = [L for L in langs if not str(table.get(L) or "").strip()]
    if empty:
        out["problems"].append("no disclosure sentence for: " + ", ".join(empty))
    out["languages"] = sorted(L for L in langs if str(table.get(L) or "").strip())
    out["table_ok"] = not empty
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "ask"), None)
    if fn is None:
        out["problems"].append("the guide has no ask() function")
        return out
    nodes = _own_nodes(fn)
    base = [n for n in nodes if isinstance(n, ast.Assign) and any(_is_name(t, "base") for t in n.targets)]
    if len(base) != 1 or not isinstance(base[0].value, ast.Dict):
        out["problems"].append("ask() does not build its result's `base` once, as a dict")
        return out
    before = len(out["problems"])
    b = base[0]
    keys = {k.value: v for k, v in zip(b.value.keys, b.value.values) if isinstance(k, ast.Constant)}
    d = keys.get("disclosure")
    if not (isinstance(d, ast.Subscript) and _is_name(d.value, "DISCLOSURE") and _is_name(d.slice, "lang")):
        out["problems"].append(f"base['disclosure'] is not DISCLOSURE[lang] (line {b.lineno})")
    if not _is_name(keys.get("lang"), "lang"):
        out["problems"].append(f"base['lang'] is not lang (line {b.lineno})")
    late = sorted({n.lineno for n in nodes if "lang" in _assigned_names(n) and n.lineno > b.lineno})
    if late:
        out["problems"].append(f"lang changes after the disclosure is chosen (line {late[0]})")
    returns = [n for n in nodes if isinstance(n, ast.Return)]
    for r in returns:
        v = r.value
        if isinstance(v, ast.Call) and _is_name(v.func, "refused"):
            continue
        if isinstance(v, ast.Dict):
            spread = any(k is None and _is_name(val, "base") for k, val in zip(v.keys, v.values))
            overrides = [k.value for k in v.keys if isinstance(k, ast.Constant) and k.value in ("lang", "disclosure")]
            if spread and not overrides:
                continue
        out["problems"].append(f"ask() returns a result that may not carry base's disclosure (line {r.lineno})")
    if not returns:
        out["problems"].append("ask() returns nothing")
    for n in nodes:
        if isinstance(n, ast.Dict) and n is not b.value:
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "lang" and not _is_name(v, "lang"):
                    out["problems"].append(f"a log line or result names a language other than lang (line {n.lineno})")
    out["notes"].append(f"{len(returns)} returns of ask() checked; base built on line {b.lineno}")
    out["ask_ok"] = len(out["problems"]) == before
    out["ok"] = out["table_ok"] and out["ask_ok"]
    return out


_JINJA_COMMENT = re.compile(r"\{#.*?#\}", re.S)
_JINJA_BLOCK = re.compile(r"\{%-?\s*(if|for|endif|endfor)\b")
_CARD_LINE = re.compile(r"<p\s[^>]*class=\"ai\"[^>]*>\s*\{\{\s*result\.disclosure\s*\}\}\s*</p>")
_INCLUDE_CARD = re.compile(r"\{%-?\s*if\s+result\s*-?%\}\s*\{%-?\s*include\s+[\"']answer\.html[\"']\s*-?%\}")


def check_card(templates: str) -> dict:
    """The answer card prints result.disclosure outside every if/for block; page.html and fragment.html include the card for
    every result."""
    out = {"ok": False, "line": None, "problems": []}
    try:
        card = _read(os.path.join(templates, "answer.html"))
    except OSError:
        out["problems"].append(f"the answer card was not found: {os.path.join(templates, 'answer.html')}")
        return out
    text = _JINJA_COMMENT.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), card)
    hits = list(_CARD_LINE.finditer(text))
    if len(hits) != 1:
        out["problems"].append(f"answer.html has {len(hits)} disclosure lines (<p class=\"ai\">{{{{ result.disclosure }}}}</p>), expected 1")
    else:
        depth = 0
        for m in _JINJA_BLOCK.finditer(text, 0, hits[0].start()):
            depth += 1 if m.group(1) in ("if", "for") else -1
        out["line"] = text.count("\n", 0, hits[0].start()) + 1
        if depth != 0:
            out["problems"].append(f"the disclosure line sits inside a condition or loop (answer.html line {out['line']})")
    for page in ("page.html", "fragment.html"):
        try:
            if not _INCLUDE_CARD.search(_read(os.path.join(templates, page))):
                out["problems"].append(f"{page} does not show the answer card for every result ({{% if result %}}{{% include \"answer.html\" %}})")
        except OSError:
            out["problems"].append(f"{page} was not found")
    out["ok"] = not out["problems"]
    return out


def _get_on(call, attr: str):
    """echo.<attr>.get(X, ...) -> X's name, else None."""
    if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "get"
            and isinstance(call.func.value, ast.Attribute) and call.func.value.attr == attr and _is_name(call.func.value.value, "echo")
            and call.args and isinstance(call.args[0], ast.Name)):
        return call.args[0].id
    return None


def check_fallback(path: str) -> dict:
    """The page's own result when the guide fails (reason 'error'): its disclosure is echo.DISCLOSURE.get(X) for the same X as
    its hand-off echo.HANDOFF.get(X) - the disclosure in the hand-off's language."""
    out = {"ok": False, "line": None, "problems": []}
    try:
        tree = ast.parse(_read(path))
    except (OSError, SyntaxError, ValueError) as ex:
        out["problems"].append(f"the page could not be read ({type(ex).__name__}): {path}")
        return out
    found = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Dict):
            keys = {k.value: v for k, v in zip(n.keys, n.values) if isinstance(k, ast.Constant)}
            r = keys.get("reason")
            if isinstance(r, ast.Constant) and r.value == "error":
                found.append(n)
    if not found:
        out["problems"].append("the page's fall-back result (reason 'error') was not found in main.py")
    for n in found:
        keys = {k.value: v for k, v in zip(n.keys, n.values) if isinstance(k, ast.Constant)}
        said, shown = _get_on(keys.get("answer"), "HANDOFF"), _get_on(keys.get("disclosure"), "DISCLOSURE")
        out["line"] = n.lineno
        if not (said and shown and said == shown):
            out["problems"].append(f"the page's fall-back does not carry the disclosure in its hand-off's language (main.py line {n.lineno})")
    out["ok"] = not out["problems"]
    return out


def construction(root: str = REPO) -> dict:
    guide = check_guide(os.path.join(root, GUIDE))
    card = check_card(os.path.join(root, TEMPLATES))
    fallback = check_fallback(os.path.join(root, PAGE_MAIN))
    page_version = None
    try:
        v = _const(ast.parse(_read(os.path.join(root, PAGE_CORE))), "VERSION")
        page_version = str(v).split(" ")[0] if v else None
    except (OSError, SyntaxError, ValueError):
        pass
    return {"answers_ok": guide["ok"] and card["ok"], "fallback_ok": fallback["ok"] and card["ok"], "guide": guide, "card": card,
            "fallback": fallback, "guide_version": guide["version"], "page_version": page_version, "languages": guide["languages"],
            "problems": guide["problems"] + card["problems"] + fallback["problems"]}


# ----------------------------------------------------------------------------- the count
def _bump(d: dict, key, field: str, n: int):
    d.setdefault(key, {}).setdefault(field, 0)
    d[key][field] += n


def count(rows: list, built: dict) -> dict:
    """Every answer the log shows - the guide's AnswerServed and AnswerRefused, the page's fall-backs - and whether it is shown
    to carry the disclosure in its own language: logged (payload.disclosure equals the answer's language), by construction (no
    disclosure in the line; this clone's code check passed and the language has a sentence), missing (logged, and absent or in
    another language), or not proven (the code check failed, or a language without a sentence in this clone)."""
    c = {"answers": 0, "answered": 0, "refused": 0, "fallbacks": 0, "with_disclosure": 0, "logged": 0, "by_construction": 0,
         "missing": 0, "not_proven": 0, "questions_logged": 0, "tracebacks": 0, "about": 0, "by_language": {}, "refusals": {},
         "cache": {}, "versions": {}, "not_proven_why": {}}
    langs = set(built.get("languages") or [])
    for r in rows:
        ev, n = r["event"], r["n"]
        reason = why = None
        if ev == "VisitorQuery":
            c["questions_logged"] += n
            continue
        if ev == "Traceback":
            c["tracebacks"] += n
            continue
        if ev not in ANSWER_EVENTS + ("PageFallback",):
            continue
        lang = r["lang"] if ev in ANSWER_EVENTS else ""
        key = lang or NOT_LOGGED
        c["answers"] += n
        _bump(c["by_language"], key, "answers", n)
        if ev == "AnswerServed":
            c["answered"] += n
            _bump(c["by_language"], key, "answered", n)
            if "about" in r["kinds"]:
                c["about"] += n
        else:
            c["refused" if ev == "AnswerRefused" else "fallbacks"] += n
            _bump(c["by_language"], key, "refused", n)
            reason = r["reason"] if ev == "AnswerRefused" else "page fall-back (the guide failed)"
            _bump(c["refusals"], reason or "?", "n", n)
        if r["cache"]:
            c["cache"][r["cache"]] = c["cache"].get(r["cache"], 0) + n
        if r["version"]:
            c["versions"][r["version"]] = c["versions"].get(r["version"], 0) + n
        # the disclosure
        if r["disclosure"] != NOT_LOGGED:
            state = "logged" if (lang and r["disclosure"] == lang) else "missing"
        elif ev == "PageFallback":
            state = "by_construction" if built.get("fallback_ok") else "not_proven"
            why = "the code check failed (the page's fall-back)"
        elif not built.get("answers_ok"):
            state, why = "not_proven", "the code check failed"
        elif lang not in langs:
            state, why = "not_proven", f"no disclosure sentence for language '{lang or '?'}' in this clone's guide"
        else:
            state = "by_construction"
        c[state] += n
        if state in ("logged", "by_construction"):
            c["with_disclosure"] += n
            _bump(c["by_language"], key, "with_disclosure", n)
            if ev != "AnswerServed":
                _bump(c["refusals"], reason or "?", "with_disclosure", n)
        elif state == "missing":
            _bump(c["by_language"], key, "missing", n)
        else:
            _bump(c["by_language"], key, "not_proven", n)
            c["not_proven_why"][why] = c["not_proven_why"].get(why, 0) + n
    c["outcomes_logged"] = c["answered"] + c["refused"]
    c["journal_whole"] = c["questions_logged"] == c["outcomes_logged"]
    c["pct"] = round(100.0 * c["with_disclosure"] / c["answers"], 1) if c["answers"] else None
    if not c["answers"]:
        c["method"] = "none"
        c["verdict"] = "not measured - no answers in the window"
    else:
        if c["logged"] + c["missing"] == c["answers"]:
            c["method"] = "logged"
        elif c["logged"] + c["missing"] == 0:
            c["method"] = "by construction"
        else:
            c["method"] = f"mixed - logged for {c['logged'] + c['missing']}, by construction for {c['answers'] - c['logged'] - c['missing']}"
        if c["missing"]:
            c["verdict"] = f"MISSED - {c['missing']} of {c['answers']} answers logged without the disclosure in their language"
        elif c["not_proven"]:
            c["verdict"] = f"NOT PROVEN for {c['not_proven']} of {c['answers']} answers - see the code check"
        elif c["pct"] >= TARGET_PCT:
            c["verdict"] = "met"
        else:
            c["verdict"] = "MISSED"
    return c


def runner_check(path: str) -> dict | None:
    """The evaluation runner's page check (v1.4+): the disclosure seen on each page, in the language the guide answered in."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    d = data.get("disclosure") if isinstance(data, dict) else None
    if not isinstance(d, dict) or "pages" not in d:
        return None
    return {"file": path, "run_at": data.get("run_at"), "runner": data.get("runner"), "pages": d.get("pages"),
            "shown_in_answer_language": d.get("shown_in_answer_language"), "missing": d.get("missing"), "other_language": d.get("other_language")}


# ----------------------------------------------------------------------------- the table
def _a(s) -> str:
    return str(s).encode("ascii", "replace").decode("ascii")


def report(c: dict, built: dict, win: dict, ws: str, source: str, app: str, runner: dict | None) -> list:
    L = [f"== AI-disclosure count (M6) from the guide's log - {VERSION} ==",
         f"  window   {_a(win['words'])}",
         f"  log      ContainerAppConsoleLogs_CL, app {app}, workspace {ws} - {_a(source)}"]
    if c["method"] == "by construction":
        L.append("  method   BY CONSTRUCTION - the log does not record the disclosure; the code of this clone shows every answer")
        L.append("           carries it (checks below), so each answer in the log counts as disclosed. The runner's page check sees it.")
    elif c["method"] == "logged":
        L.append("  method   LOGGED - every answer's line names the language of the disclosure it carried")
    elif c["method"] != "none":
        L.append(f"  method   {c['method'].upper()} (lines without the disclosure field are counted by construction)")
    L.append(f"  code     this clone: guide {_a(built.get('guide_version') or '?')}, page {_a(built.get('page_version') or '?')}")
    g, k, f = built["guide"], built["card"], built["fallback"]
    L.append(f"    {'ok  ' if g['table_ok'] else 'FAIL'} the disclosure table: a sentence for each of {len(built['languages'])} languages")
    L.append(f"    {'ok  ' if g['ask_ok'] else 'FAIL'} every result of ask() carries DISCLOSURE[lang], the language its log lines name ({'; '.join(g['notes']) or '-'})")
    L.append(f"    {'ok  ' if k['ok'] else 'FAIL'} the answer card prints it outside every condition, for answers and refusals alike"
             + (f" (answer.html line {k['line']})" if k.get("line") else "") + "; page and fragment show the card")
    L.append(f"    {'ok  ' if f['ok'] else 'FAIL'} the page's own fall-back carries it in its hand-off's language" + (f" (main.py line {f['line']})" if f.get("line") else ""))
    for p in built["problems"]:
        L.append(f"         - {_a(p)}")
    L.append("")
    L.append(f"  {'lang':10} {'answers':>7} {'answered':>8} {'refused':>7} {'disclosed':>9} {'missing':>7} {'unproven':>8}")
    order = sorted(c["by_language"].items(), key=lambda kv: (kv[0] == NOT_LOGGED, -kv[1].get("answers", 0), kv[0]))
    for lang, v in order:
        name = "fall-back" if lang == NOT_LOGGED else lang
        L.append(f"  {_a(name):10} {v.get('answers', 0):7} {v.get('answered', 0):8} {v.get('refused', 0):7} {v.get('with_disclosure', 0):9} "
                 f"{v.get('missing', 0):7} {v.get('not_proven', 0):8}")
    L.append(f"  {'all':10} {c['answers']:7} {c['answered']:8} {c['refused'] + c['fallbacks']:7} {c['with_disclosure']:9} {c['missing']:7} {c['not_proven']:8}")
    if c["refusals"]:
        items = sorted(c["refusals"].items(), key=lambda kv: (-kv[1].get("n", 0), kv[0]))
        parts = [f"{_a(r.replace(' (the guide failed)', ''))} {v.get('n', 0)}" + ("" if v.get("with_disclosure", 0) == v.get("n", 0) else f" ({v.get('with_disclosure', 0)} disclosed)")
                 for r, v in items]
        whole = all(v.get("with_disclosure", 0) == v.get("n", 0) for _, v in items)
        L.append("  refused  " + ", ".join(parts) + (" - each with the disclosure" if whole else ""))
    extra = []
    if c["cache"]:
        extra.append(", ".join(f"{_a(k)} {v}" + (" (the runner and panel send it)" if k == "bypass" else "")
                               for k, v in sorted(c["cache"].items(), key=lambda kv: (-kv[1], kv[0]))))
    if c["about"]:
        extra.append(f"the guide's about text {c['about']}")
    if extra:
        L.append("  cache    " + "; ".join(extra))
    if c["answers"] or c["questions_logged"] or c["tracebacks"]:
        L.append(f"  journal  {c['questions_logged']} questions logged, {c['outcomes_logged']} outcomes logged - "
                 + ("whole" if c["journal_whole"] else "NOT whole: lines lost, or a window edge")
                 + (f"; {c['fallbacks']} page fall-backs (no guide line, no language)" if c["fallbacks"] else ""))
        if c["versions"]:
            L.append("  guide    " + ", ".join(f"{_a(v)} ({n})" for v, n in sorted(c["versions"].items(), key=lambda kv: (-kv[1], kv[0]))))
            others = sum(n for v, n in c["versions"].items() if v != built.get("guide_version"))
            if others:
                L.append(f"           ({others} answers came from another guide version than this clone's {_a(built.get('guide_version') or '?')}"
                         " - the code check read this clone)")
        L.append(f"  faults   {c['tracebacks']} traceback(s) in the page's log, any route" + (" - a page that failed showed no answer at all" if c["tracebacks"] else ""))
    if c["not_proven_why"]:
        for why, n in c["not_proven_why"].items():
            L.append(f"  unproven {n}: {_a(why)}")
    if runner:
        L.append(f"  runner   the page check: {runner.get('shown_in_answer_language')} of {runner.get('pages')} pages showed the disclosure in the "
                 f"answer's language (run {_a(runner.get('run_at') or '?')}, {_a(runner.get('runner') or '?')})")
    else:
        L.append("  runner   no eval\\echo_score.json on this machine - the runner's page check is not shown")
    L.append("")
    if not c["answers"]:
        L.append("  M6: not measured - no answers in the window. Widen it (--since 7d), or check the app name; the guide writes")
        L.append("      to the log only while COSMOS_ENDPOINT is unset on the visitor app.")
    else:
        L.append(f"  M6: {c['with_disclosure']} of {c['answers']} answers carry the AI disclosure in the answer's language = {c['pct']} % "
                 f"(target {TARGET_PCT:.0f} %) - {c['verdict']}, {c['method']}")
    return L


# ----------------------------------------------------------------------------- the run
def parse_args(argv):
    ap = argparse.ArgumentParser(description="M6 - the AI-disclosure count from the guide's log (read-only)")
    ap.add_argument("--since", help="the window up to now: 90m, 24h, 7d (default 24h)")
    ap.add_argument("--from", dest="start", help="first day, UTC (2026-10-26) - or an instant (2026-10-26T09:30)")
    ap.add_argument("--to", dest="end", help="last day, UTC, included (2026-10-30)")
    ap.add_argument("--workspace", "-w", help=f"the workspace ID (GUID); else {WORKSPACE_ENV}; else resolved by name")
    ap.add_argument("--resource-group", default=RESOURCE_GROUP)
    ap.add_argument("--workspace-name", default=WORKSPACE_NAME)
    ap.add_argument("--app", default=APP, help="the visitor container app")
    ap.add_argument("--out", default=os.path.join(HERE, "disclosure_count.json"), help="the results file (the query goes beside it, .kql)")
    ap.add_argument("--runner-results", default=os.path.join(HERE, "echo_score.json"), help="the evaluation runner's results file")
    ap.add_argument("--repo", default=REPO, help=argparse.SUPPRESS)
    ap.add_argument("--dry-run", action="store_true", help="print the query and the az command; ask nothing, write nothing")
    return ap.parse_args(argv)


def main(argv=None, run=None, which=None, env=None, now=None) -> int:
    a = parse_args(argv)
    env = os.environ if env is None else env
    try:
        win = window(a.since, a.start, a.end, now)
        kql = build_query(win["kql"], a.app)
    except ValueError as ex:
        print(f"NOT MEASURED: {ex}")
        return 1
    kql_path = os.path.splitext(os.path.abspath(a.out))[0] + ".kql"
    if a.dry_run:
        ws = a.workspace or (env.get(WORKSPACE_ENV) or "").strip() or f"<resolved: az monitor log-analytics workspace show -g {a.resource_group} -n {a.workspace_name}>"
        print(f"== dry run - {VERSION}: nothing asked, nothing written ==")
        print(f"window: {win['words']}")
        print("the query (written to " + kql_path + " on a real run; paste it into the workspace's Logs page to see the same rows):\n")
        print(kql)
        print("the az command:  az " + " ".join(query_args(ws, kql_path, win["timespan"])))
        return 0
    try:
        ws, source = resolve_workspace(a.workspace, env, run, which, a.resource_group, a.workspace_name)
        os.makedirs(os.path.dirname(kql_path), exist_ok=True)
        with open(kql_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(kql)
        raw = az(query_args(ws, kql_path, win["timespan"]), run, which)
        try:
            rows = [normalise(r) for r in rows_from(json.loads(raw or "[]"))]
        except ValueError as ex:
            raise NotMeasured(f"az's answer could not be read ({ex})", [], [raw[:300]])
    except NotMeasured as ex:
        print(f"NOT MEASURED: {ex}")
        for d in ex.detail:
            print(f"  az: {_a(d)}")
        for h in ex.hints:
            print(f"  -> {h}")
        print("  nothing written (the last results file, if any, is unchanged)")
        return 1
    built = construction(a.repo)
    c = count(rows, built)
    runner = runner_check(a.runner_results)
    lines = report(c, built, win, ws, source, a.app, runner)
    result = {"tool": VERSION, "measure": "M6", "tracker": "L-12", "run_at": _iso(now or datetime.datetime.now(datetime.timezone.utc)),
              "window": win, "workspace": ws, "workspace_source": source, "app": a.app, "target_pct": TARGET_PCT,
              **{k: c[k] for k in ("answers", "answered", "refused", "fallbacks", "with_disclosure", "logged", "by_construction", "missing",
                                   "not_proven", "pct", "method", "verdict", "by_language", "refusals", "cache", "about", "questions_logged",
                                   "outcomes_logged", "journal_whole", "tracebacks", "versions", "not_proven_why")},
              "construction": {"answers_ok": built["answers_ok"], "fallback_ok": built["fallback_ok"], "guide_version": built["guide_version"],
                               "page_version": built["page_version"], "languages": built["languages"], "problems": built["problems"],
                               "answer_card_line": built["card"].get("line"), "fallback_line": built["fallback"].get("line"),
                               "notes": built["guide"].get("notes")},
              "runner_page_check": runner, "query": kql, "query_file": kql_path, "rows": rows, "table": lines}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    for ln in lines:
        print(ln)
    print(f"written {a.out} - keep the table")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    sys.exit(main())
