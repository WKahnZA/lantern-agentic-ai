r"""Offline checks for eval/disclosure_count.py (tracker L-12, measure M6) - no Azure, no az, no network.
Every az call is a recorded fake (fixtures/); the real subprocess.run and the PATH lookup are switched off for the whole run, so a
test that forgot its fake fails instead of asking the real workspace; nothing reads this machine's environment; every file goes
to a scratch folder beside this file (removed at the end) - the repo's own eval\disclosure_count.json and .kql are never touched.
Run (dev box, in <repo>\eval\tests):  python test_disclosure_count.py
run-tests.ps1 v1.2 runs src\**\tests and data\tests only - this file is run on its own."""
import contextlib, datetime, hashlib, io, json, os, re, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.dirname(HERE)
REPO = os.path.dirname(EVAL)
FIX = os.path.join(HERE, "fixtures")
sys.path.insert(0, EVAL)
import disclosure_count as D  # noqa: E402

ok = fail = 0


def check(name, cond):
    global ok, fail
    ok += bool(cond); fail += (not cond); print(("ok   " if cond else "FAIL ") + name)


def safe(fn):
    """A condition that may raise on a wrong result (a missing item, an empty output) - False instead of a crash."""
    try:
        return bool(fn())
    except Exception:
        return False


# never the real az, never this machine's PATH: a forgotten fake fails loudly
def _no_run(*a, **k): raise AssertionError("a test reached the real subprocess.run")
def _no_which(*a, **k): raise AssertionError("a test looked for a real program on PATH")
subprocess.run = _no_run
shutil.which = _no_which

SCRATCH = os.path.join(HERE, f"_scratch_{os.getpid()}")
os.makedirs(SCRATCH, exist_ok=True)
UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 10, 30, 21, 0, tzinfo=UTC)
WS = "11111111-2222-3333-4444-555555555555"


def _sha(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


REAL_OUT = {p: _sha(p) for p in (os.path.join(EVAL, "disclosure_count.json"), os.path.join(EVAL, "disclosure_count.kql"))}


def fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


class FakeAz:
    """Answers az calls from a list of (text the command line must contain, exit code, stdout, stderr); records each call and
    the query file's text at the moment az would have read it."""
    def __init__(self, *answers):
        self.answers, self.calls, self.kw, self.kql = list(answers), [], [], None

    def __call__(self, argv, **kw):
        self.calls.append(list(argv)); self.kw.append(kw)
        for a in argv:
            if isinstance(a, str) and a.startswith("@"):
                with open(a[1:], encoding="utf-8") as f:
                    self.kql = f.read()
        line = " ".join(argv)
        for needle, rc, out, err in self.answers:
            if needle in line:
                if isinstance(out, BaseException):
                    raise out
                return subprocess.CompletedProcess(argv, rc, out, err)
        raise AssertionError("unexpected az call: " + line)


def which_az(name):
    return os.path.join(SCRATCH, "bin", "az") if name == "az" else None


def run_main(args, fake=None, env=None, which=which_az, now=NOW):
    """The script's main() with a fake az; an exception becomes exit code 99 and its message (the check fails, the run goes on)."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = D.main(args, run=fake, which=which, env={} if env is None else env, now=now)
    except Exception as ex:
        return 99, buf.getvalue() + f"\nEXCEPTION {type(ex).__name__}: {ex}"
    return code, buf.getvalue()


def result(name):
    """A results file the run should have written; {} when it did not (the check that reads it then fails, the run goes on)."""
    try:
        with open(os.path.join(SCRATCH, name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def out_args(name):
    return ["--out", os.path.join(SCRATCH, name), "--runner-results", os.path.join(SCRATCH, "no_runner.json")]


LOOKUP = ("workspace show", 0, WS + "\n", "")
ROWS = ("log-analytics query", 0, fixture("disclosure_az_rows.json"), "")

# ----------------------------------------------------------------------------- the window
w = D.window(None, None, None, NOW)
w7, w90 = D.window("7d", now=NOW), D.window("90m", now=NOW)
check("--since: the default is the last 24 h - the query keeps ago(24h), az gets --timespan PT24H; 7d -> P7D, 90m -> PT90M",
      w["kql"] == "TimeGenerated > ago(24h)" and w["timespan"] == "PT24H" and w["start"] == "2026-10-29T21:00:00Z" and w["end"] == "2026-10-30T21:00:00Z"
      and w7["timespan"] == "P7D" and w7["kql"] == "TimeGenerated > ago(7d)" and w90["timespan"] == "PT90M")
bad = []
for args in (("24", None, None), ("0h", None, None), ("1w", None, None), ("24h", "2026-10-26", None), (None, None, "2026-10-30"),
             (None, "2026-10-30", "2026-10-26"), (None, "26/10/2026", None)):
    try:
        D.window(*args, now=NOW); bad.append(args)
    except ValueError:
        pass
check("refused: --since 24 / 0h / 1w, --since with --from, --to alone, --to before --from, a date written 26/10/2026", bad == [])
zones = ["Africa/Johannesburg", "Pacific/Kiritimati", "America/Los_Angeles", "Europe/Paris"]
seen = set()
old_tz = os.environ.get("TZ")
for z in zones:
    if hasattr(time, "tzset"):
        os.environ["TZ"] = z; time.tzset()
    seen.add(json.dumps(D.window(None, "2026-10-26", "2026-10-30", now=NOW), sort_keys=True))
if hasattr(time, "tzset"):
    if old_tz is None: os.environ.pop("TZ", None)
    else: os.environ["TZ"] = old_tz
    time.tzset()
wf = D.window(None, "2026-10-26", "2026-10-30", now=NOW)
check("--from 2026-10-26 --to 2026-10-30: 26 Oct 00:00 to 31 Oct 00:00 UTC (both days in), no --timespan, the same in four time zones",
      len(seen) == 1 and wf["kql"] == "TimeGenerated >= datetime(2026-10-26T00:00:00Z) and TimeGenerated < datetime(2026-10-31T00:00:00Z)"
      and wf["timespan"] is None and D.window(None, "2026-10-26T09:30", None, now=NOW)["start"] == "2026-10-26T09:30:00Z")

# ----------------------------------------------------------------------------- the query
q = D.build_query(w["kql"])
last = q.strip().splitlines()[-2]
check("the query reads the guide's journal as the live workbook does (ContainerAppConsoleLogs_CL, the visitor app, the 'answerId' lines parsed "
      "from their first '{'), adds the alert's 'echo failed' lines and the tracebacks, counts each event once - and returns no log text",
      q.startswith("ContainerAppConsoleLogs_CL\n") and "ContainerAppName_s == 'ca-visitor-museum-demo-frc'" in q
      and "parse_json(iff(Log_s has 'answerId', substring(Log_s, indexof(Log_s, '{')), '{}'))" in q and "Log_s has 'echo failed'" in q
      and "| distinct EventId," in q and last.startswith("| summarize N = count() by EventName, Lang, Reason, Kinds, Cache, Version, Disclosure")
      and "Log_s" not in last and "EventId" not in last and "project" not in q)
try:
    D.build_query(w["kql"], "x' or 1 == 1 //"); injected = True
except ValueError:
    injected = False
check("an --app that is not a container app name is refused (nothing can be slipped into the query)", not injected)

# ----------------------------------------------------------------------------- the dry run
before = sorted(os.listdir(SCRATCH))
nothing = FakeAz()
code, text = run_main(["--dry-run"] + out_args("dry.json"), nothing)
check("--dry-run prints the query and the az command (the query as @file, --timespan PT24H), asks az nothing, writes nothing",
      code == 0 and nothing.calls == [] and q in text and "--analytics-query @" in text and "dry.kql" in text and "--timespan PT24H" in text
      and sorted(os.listdir(SCRATCH)) == before)

# ----------------------------------------------------------------------------- a run on the recorded rows (by construction)
fake = FakeAz(LOOKUP, ROWS)
code, text = run_main(out_args("run.json"), fake)
res = result("run.json")
look, qry = (fake.calls + [[], []])[:2]
check("the workspace is looked up by name (workspace show -g rg-museum-demo -n log-museum-demo-frc --query customerId -o tsv), then ONE query",
      code == 0 and len(fake.calls) == 2 and look[1:] == D.workspace_args("rg-museum-demo", "log-museum-demo-frc")
      and look[1:5] == ["monitor", "log-analytics", "workspace", "show"] and "--query" in look and "customerId" in look)
kql_arg = next((a for a in qry if a.startswith("@")), "")
check("the query goes to az as a file (@...kql, never on the command line) holding exactly the query; --workspace is the GUID; "
      "--timespan PT24H; JSON out; az gets no console input and a time limit",
      safe(lambda: qry[1:4] == ["monitor", "log-analytics", "query"] and qry[qry.index("--workspace") + 1] == WS and kql_arg.endswith("run.kql")
           and fake.kql == q and qry[qry.index("--timespan") + 1] == "PT24H" and qry[qry.index("--output") + 1] == "json")
      and all(k.get("stdin") is subprocess.DEVNULL and k.get("timeout") for k in fake.kw) and "\n" not in " ".join(qry))
check("recorded rows (az's own shape: text values, a TableName key): 134 answers - 118 answered, 14 refused, 2 page fall-backs - "
      "all 134 disclosed by construction: 100.0 % - M6 met",
      res.get("answers") == 134 and res.get("answered") == 118 and res.get("refused") == 14 and res.get("fallbacks") == 2
      and res.get("with_disclosure") == 134 and res.get("by_construction") == 134 and res.get("logged") == 0 and res.get("missing") == 0
      and res.get("not_proven") == 0 and res.get("pct") == 100.0 and res.get("method") == "by construction" and res.get("verdict") == "met")
bl = res.get("by_language") or {}
check("by language (fr 45 = 40 answered + 5 refused, en 48 = 42 + 6, ... ko 1, ar 1) and the page's fall-backs on their own line (2, no language)",
      bl.get("fr") == {"answers": 45, "answered": 40, "refused": 5, "with_disclosure": 45} and bl.get("en", {}).get("answers") == 48
      and bl.get("en", {}).get("refused") == 6 and bl.get("ko", {}).get("answers") == 1 and bl.get(D.NOT_LOGGED, {}).get("answers") == 2
      and sum(v["answers"] for v in bl.values()) == 134 and len(bl) == 13)
rf = res.get("refusals") or {}
check("refusals and hand-offs apart, each counted with its disclosure (the card prints it for refusals too): off_corpus 6, not_in_records 3, "
      "judgement 2, shield 1, not_grounded 1, too_long 1, page fall-back 2",
      {k: v.get("n") for k, v in rf.items()} == {"off_corpus": 6, "not_in_records": 3, "judgement": 2, "shield": 1, "not_grounded": 1, "too_long": 1,
                                               "page fall-back (the guide failed)": 2}
      and all(v.get("with_disclosure") == v.get("n") for v in rf.values()))
check("the journal is whole (132 questions logged = 132 outcomes); cache hit 10, bypass 12 (the runner); the about text 3; "
      "versions v0.1.21 (125) and v0.1.20 (7); 1 traceback",
      res.get("questions_logged") == 132 and res.get("outcomes_logged") == 132 and res.get("journal_whole") is True
      and res.get("cache") == {"miss": 99, "hit": 10, "bypass": 12, "skipped": 1, "off": 3} and res.get("about") == 3
      and res.get("versions") == {"echo-v0.1.21-2026-10-14": 125, "echo-v0.1.20-2026-10-14": 7} and res.get("tracebacks") == 1)
check("the table: the method said plainly (BY CONSTRUCTION ... the log does not record the disclosure), the code check lines, the M6 line, "
      "and the last line 'written ... - keep the table'",
      "method   BY CONSTRUCTION - the log does not record the disclosure" in text and "ok   the answer card prints it outside every condition" in text
      and "M6: 134 of 134 answers carry the AI disclosure in the answer's language = 100.0 % (target 100 %) - met, by construction" in text
      and safe(lambda: text.strip().splitlines()[-1] == f"written {os.path.join(SCRATCH, 'run.json')} - keep the table"))
blob = json.dumps(res, ensure_ascii=False)
check('(note)',
      res.get("measure") == "M6" and res.get("tracker") == "L-12" and res.get("window", {}).get("timespan") == "PT24H"
      and res.get("workspace") == WS and res.get("workspace_source", "").startswith("resolved by name") and res.get("query") == q
      and res.get("construction", {}).get("answers_ok") is True and len(res.get("rows") or []) == len(json.loads(fixture("disclosure_az_rows.json")))
      and "question_hash" not in blob and "Log_s\":" not in blob and "TableName" not in blob)
plain = re.compile(r"[A-Za-z0-9@:\\/._ -]+")
check("every argument az receives is plain text - no quote, %, &, |, <, >, ^ or line break that cmd.exe could reinterpret (az.cmd runs "
      "through cmd.exe on Windows; the query itself travels in the file)", all(plain.fullmatch(x) for call in fake.calls for x in call))
none_row = D.normalise({"TableName": "PrimaryResult", "EventName": "AnswerRefused", "Lang": "None", "Reason": "None", "Kinds": "None", "Cache": "None",
                        "Version": "None", "Disclosure": "None", "N": "3"})
check("a cell the extension turned into the text 'None' (its str(value)) reads as empty - and a 'None' disclosure as not logged, never as missing",
      none_row == {"event": "AnswerRefused", "lang": "", "reason": "", "kinds": [], "cache": "", "version": "", "disclosure": D.NOT_LOGGED, "n": 3})
try:
    text.encode("ascii"); ascii_ok = True
except UnicodeEncodeError:
    ascii_ok = False
check("the console output is plain ASCII (a redirected Windows console in cp1252 prints it whole)", ascii_ok)
check("the guide versions in the window differ from this clone's: the table says the code check read this clone",
      "the code check read this clone" in text)

# ----------------------------------------------------------------------------- the query API's shape; answers az cannot have meant
code_t, _ = run_main(["--workspace", WS] + out_args("tables.json"), FakeAz(("log-analytics query", 0, fixture("disclosure_az_tables.json"), "")))
rt = result("tables.json")
check("the same rows in the query API's tables shape (numbers as numbers) give the same count",
      code_t == 0 and rt and all(rt.get(k) == res.get(k) for k in ("answers", "with_disclosure", "by_language", "refusals", "cache", "versions", "pct")))
odd = []
for payload in ('{"value": []}', '[{"EventName": "AnswerServed", "N": "many"}]', '{"tables": [{"columns": [{"name": "N"}], "rows": [[1, 2]]}]}',
                "Warning: this is not JSON", '[1, 2]'):
    c_, t_ = run_main(["--workspace", WS] + out_args("odd.json"), FakeAz(("log-analytics query", 0, payload, "")))
    odd.append(c_ == 1 and "NOT MEASURED" in t_ and not os.path.exists(os.path.join(SCRATCH, "odd.json")))
check("an answer az cannot have meant (no tables, a count that is not a number, a row longer than its columns, not JSON) -> NOT MEASURED, "
      "exit 1, no results file", all(odd))

# ----------------------------------------------------------------------------- no answers in the window
code_z, text_z = run_main(["--workspace", WS] + out_args("zero.json"), FakeAz(("log-analytics query", 0, fixture("disclosure_az_empty.json"), "")))
rz = result("zero.json")
check("no answers in the window: 'not measured - no answers in the window', no percentage (not 0 %, not 100 %), the file still written, exit 0",
      code_z == 0 and rz.get("answers") == 0 and "pct" in rz and rz["pct"] is None and rz.get("verdict") == "not measured - no answers in the window"
      and "M6: not measured - no answers in the window" in text_z and "COSMOS_ENDPOINT" in text_z and "%" not in text_z.split("M6:")[1].split("\n")[0])

# ----------------------------------------------------------------------------- a missing disclosure (a later guide that logs it)
code_m, text_m = run_main(["--workspace", WS] + out_args("logged.json"), FakeAz(("log-analytics query", 0, fixture("disclosure_az_logged.json"), "")))
rm = result("logged.json")
check("a later guide that logs the disclosure: 18 answers logged with their own language count as LOGGED; an empty disclosure (de) and an "
      "English one on a Spanish answer count as MISSING; 5 older lines by construction; a language this clone has no sentence for (sv) is NOT PROVEN",
      rm.get("logged") == 18 and rm.get("missing") == 2 and rm.get("by_construction") == 5 and rm.get("not_proven") == 1 and rm.get("answers") == 26
      and rm.get("by_language", {}).get("es", {}).get("missing") == 1 and rm.get("by_language", {}).get("de", {}).get("missing") == 1
      and rm.get("by_language", {}).get("sv", {}).get("not_proven") == 1)
check("... 23 of 26 = 88.5 % - 'MISSED - 2 of 26 answers logged without the disclosure in their language', method mixed - and still exit 0 "
      "(measured; the verdict carries the miss)",
      code_m == 0 and rm.get("with_disclosure") == 23 and rm.get("pct") == 88.5 and str(rm.get("verdict")).startswith("MISSED - 2 of 26")
      and rm.get("method") == "mixed - logged for 20, by construction for 6" and "= 88.5 % (target 100 %) - MISSED" in text_m
      and "no disclosure sentence for language 'sv'" in text_m)

# ----------------------------------------------------------------------------- the code check: this clone, then broken copies
real = D.construction(REPO)
check(f"the code check passes on this clone (guide {real['guide_version']}, page {real['page_version']}): 12 languages with a sentence, "
      "every result of ask() carries DISCLOSURE[lang], the card prints it outside every condition, the page's fall-back too",
      real["answers_ok"] and real["fallback_ok"] and len(real["languages"]) == 12 and real["problems"] == [] and real["card"]["line"]
      and real["fallback"]["line"])

GUIDE = '''VERSION = "echo-test"
LANGS = ["fr", "en"]
DISCLOSURE = {"fr": "Je suis un guide automatisé (une IA).", "en": "I am an automated guide (an AI)."}
def ask(question, lang_hint=None, emit_fn=None):
    lang = lang_hint or "en"
    base = {"lang": lang, "disclosure": DISCLOSURE[lang], "answer_id": "a1"}
    events = [{"type": "VisitorQuery", "payload": {"lang": lang}}]
    def refused(reason):
        events.append({"type": "AnswerRefused", "payload": {"reason": reason, "lang": lang}})
        return {**base, "outcome": "refused", "reason": reason}
    if not question: return refused("empty")
    out = [x for lang in ("a", "b") for x in lang]
    events.append({"type": "AnswerServed", "payload": {"lang": lang, "kinds": out}})
    return {**base, "outcome": "answered"}
'''
CARD = '''{# a comment with <p class="ai" role="note">{{ result.disclosure }}</p> inside is not the line #}
<section>{% if picture %}<img>{% endif %}
    {% if result.outcome == 'answered' and sources %}<ul>{% for s in sources %}<li>{{ s }}</li>{% endfor %}</ul>{% endif %}
    <p class="ai" role="note">{{ result.disclosure }}</p>
    {% if result.outcome == 'answered' %}<form></form>{% endif %}
</section>
'''
PAGE = '<div id="answer-slot">{% if result %}{% include "answer.html" %}{% endif %}</div>\n'
MAIN = '''def ask(q, shown):
    try:
        result = echo.ask(q)
    except Exception:
        result = {"outcome": "refused", "reason": "error", "answer": echo.HANDOFF.get(shown, echo.HANDOFF["en"]), "disclosure": echo.DISCLOSURE.get(shown, echo.DISCLOSURE["en"])}
    return result
'''


def mini(name, guide=GUIDE, card=CARD, page=PAGE, frag=PAGE, main=MAIN):
    root = os.path.join(SCRATCH, name)
    files = {D.GUIDE: guide, os.path.join(D.TEMPLATES, "answer.html"): card, os.path.join(D.TEMPLATES, "page.html"): page,
             os.path.join(D.TEMPLATES, "fragment.html"): frag, D.PAGE_MAIN: main, D.PAGE_CORE: 'VERSION = "visitor-test · 30 Oct 2026"\n'}
    for rel, body in files.items():
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        with open(os.path.join(root, rel), "w", encoding="utf-8") as f:
            f.write(body)
    return D.construction(root)


good = mini("good")
check("the checker is not a wall of failures: a small guide and card built the right way pass (a comprehension's own 'lang' is not a change, "
      "a commented-out line is not the card's line)", good["answers_ok"] and good["fallback_ok"] and good["guide_version"] == "echo-test"
      and good["page_version"] == "visitor-test" and good["card"]["line"] == 4)
moved = mini("moved", card=CARD.replace('    <p class="ai" role="note">{{ result.disclosure }}</p>\n', "").replace(
    "{% if result.outcome == 'answered' %}<form></form>{% endif %}", "{% if result.outcome == 'answered' %}<form></form><p class=\"ai\" role=\"note\">{{ result.disclosure }}</p>{% endif %}"))
rows_main = [D.normalise(r) for r in D.rows_from(json.loads(fixture("disclosure_az_rows.json")))]
cm = D.count(rows_main, moved)
check("the disclosure line moved inside {% if result.outcome == 'answered' %} (refusals would lose it): the check fails, and every answer the "
      "count could only prove by construction is NOT PROVEN - 0 of 134, never counted as disclosed",
      not moved["answers_ok"] and not moved["fallback_ok"] and any("inside a condition" in p for p in moved["problems"])
      and cm["with_disclosure"] == 0 and cm["not_proven"] == 134 and cm["verdict"].startswith("NOT PROVEN for 134") and cm["pct"] == 0.0)
nobase = mini("nobase", guide=GUIDE.replace('return {**base, "outcome": "refused", "reason": reason}', 'return {"lang": lang, "outcome": "refused", "reason": reason}'))
override = mini("override", guide=GUIDE.replace('return {**base, "outcome": "answered"}', 'return {**base, "outcome": "answered", "disclosure": ""}'))
check("a result of ask() built without **base, or overriding its disclosure: the check fails (line named)",
      not nobase["answers_ok"] and any("may not carry base's disclosure (line 10)" in p for p in nobase["problems"])
      and not override["answers_ok"] and any("(line 14)" in p for p in override["problems"]))
gap = mini("gap", guide=GUIDE.replace('"fr": "Je suis un guide automatisé (une IA).", ', '"fr": " ", '))
late = mini("late", guide=GUIDE.replace('    events = [', '    if question == "?": lang = "fr"\n    events = ['))
other = mini("other", guide=GUIDE.replace('"payload": {"reason": reason, "lang": lang}', '"payload": {"reason": reason, "lang": lang_hint}'))
check("a language without a disclosure sentence; lang changed after the disclosure is chosen; a log line naming another language: each fails "
      "the check", not gap["answers_ok"] and gap["languages"] == ["en"] and any("no disclosure sentence for: fr" in p for p in gap["problems"])
      and not late["answers_ok"] and any("lang changes after the disclosure is chosen (line 7)" in p for p in late["problems"])
      and not other["answers_ok"] and any("names a language other than lang" in p for p in other["problems"]))
eng = mini("eng", main=MAIN.replace('"disclosure": echo.DISCLOSURE.get(shown, echo.DISCLOSURE["en"])', '"disclosure": echo.DISCLOSURE["en"]'))
ce = D.count(rows_main, {**eng, "languages": real["languages"]})   # the small guide speaks two languages; the rows twelve
check("the page's fall-back with an English-only disclosure: the 2 fall-backs are NOT PROVEN, the guide's 132 answers stay by construction",
      eng["answers_ok"] and not eng["fallback_ok"] and ce["not_proven"] == 2 and ce["by_construction"] == 132 and ce["verdict"].startswith("NOT PROVEN for 2"))
nocard = mini("nocard", page='<div id="answer-slot">{% if result and result.outcome == "answered" %}{% include "answer.html" %}{% endif %}</div>\n')
check("page.html that shows the card only for answered results: the check fails", not nocard["answers_ok"]
      and any("page.html does not show the answer card" in p for p in nocard["problems"]))

# ----------------------------------------------------------------------------- the guide's real log lines carry what the query reads
for k in ("CONTENT_SAFETY_ENDPOINT", "COSMOS_ENDPOINT", "ECHO_CACHE_ENDPOINT"):
    os.environ.pop(k, None)
sys.path.insert(0, os.path.join(REPO, "src", "agents"))
results = []
try:
    import echo_v0 as E
except Exception as ex:                                       # the guide is part of the repo: its absence is a failure
    E = None
    check(f"the guide imports for the log contract ({type(ex).__name__})", False)
if E is not None:
    LION = {"id": "PUB-001", "objectId": "PUB-001", "title": "Lion au serpent", "author": "BARYE Antoine-Louis (1795-1875)", "date": "1835",
            "record_type": "object", "inventory": "LP 1186", "content": "Lion au serpent · BARYE Antoine-Louis (1795-1875) · 1835 · bronze · salle 07",
            "source_museum": "musée Condé", "location": "Palais des Arts Réunis · Aile des Sculptures · salle 07", "@search.reranker_score": 2.9}
    emitted = []
    common = dict(search_fn=lambda t, f, n: [LION], ask_fn=lambda i, m: json.dumps({"answer": "BARYE Antoine-Louis made it in 1835 [1].", "cited": [1], "in_records": True}),
                  translate_fn=lambda text, *a, **k: text, shield_fn=lambda q_: None,
                  grounded_fn=lambda *a: {"grounded": True, "score": None, "method": "local"}, emit_fn=emitted.append, today="2026-10-30", cache=False)
    try:
        results = [E.ask(qq, hint, **common) for qq, hint in (("Who made the Lion au serpent?", "en"), ("Qui a fait le Lion au serpent ?", "fr"),
                                                              ("Are you a real person?", "en"), ("", "de"), ("Is this painting authentic?", "en"))]
    except Exception as ex:                                   # a guide that no longer fits these fakes: one failed check, not a crash
        results = []
        check(f"the guide answers five questions offline with fakes ({type(ex).__name__}: {str(ex)[:100]})", False)
if E is not None and results:
    by_id = {r["answer_id"]: r for r in results}
    outcomes = [e for e in emitted if e["type"] in D.ANSWER_EVENTS]
    lines = [json.dumps(e, ensure_ascii=False) for e in emitted]
    parsed = [json.loads(ln[ln.index("{"):]) for ln in lines if "{" in ln]
    check(f"the guide's real log lines ({E.VERSION}) carry what the query reads: id '<answerId>:<type>', the word answerId, type, writtenBy, "
          "payload.lang - one VisitorQuery and one outcome per question; each line parses from its first '{'",
          len(emitted) == 2 * len(results) and all(e["id"] == f"{e['answerId']}:{e['type']}" and e["writtenBy"] == E.VERSION and "lang" in e["payload"]
                                                  for e in emitted)
          and all('"answerId"' in ln for ln in lines) and parsed == emitted and len(outcomes) == len(results))
    check("every outcome - answered, refused, the about text - carries DISCLOSURE[lang] in the language its log line names "
          f"(outcomes seen: {sorted({r['outcome'] for r in results})}, languages {sorted({r['lang'] for r in results})})",
          {r["outcome"] for r in results} == {"answered", "refused"} and len({r["lang"] for r in results}) >= 3
          and safe(lambda: all(by_id[e["answerId"]]["disclosure"] == E.DISCLOSURE[e["payload"]["lang"]] and by_id[e["answerId"]]["lang"] == e["payload"]["lang"]
                               for e in outcomes)))
    check("the log lines do not say the disclosure was shown today (so 'by construction' is the honest label); a later line that does must name "
          "the answer's language", all(("disclosure" not in e["payload"]) or e["payload"]["disclosure"] == e["payload"]["lang"] for e in outcomes))

# ----------------------------------------------------------------------------- az failing
code_a, text_a = run_main(["--workspace", WS] + out_args("noaz.json"), FakeAz(), which=lambda n: None)
check("az not on this machine's PATH: NOT MEASURED, exit 1, no results file", code_a == 1 and "az (the Azure CLI) was not found" in text_a
      and not os.path.exists(os.path.join(SCRATCH, "noaz.json")))
code_l, text_l = run_main(out_args("login.json"), FakeAz(("workspace show", 1, "", "ERROR: Please run 'az login' to setup account.")))
check("not signed in: exit 1, az's own words shown, the hint 'az login'", code_l == 1 and "az: ERROR: Please run 'az login'" in text_l
      and "-> sign in first:  az login" in text_l)
code_e, text_e = run_main(["--workspace", WS] + out_args("ext.json"), FakeAz(("log-analytics query", 1, "",
                          "ERROR: The command requires the extension log-analytics. Unable to prompt for extension install confirmation as no tty available.")))
check("the query command's extension not on this machine: exit 1 and the hint 'az extension add --name log-analytics'",
      code_e == 1 and "az extension add --name log-analytics" in text_e)
code_d, text_d = run_main(["--workspace", WS] + out_args("deny.json"), FakeAz(("log-analytics query", 1, "", "ERROR: (InsufficientAccessError) The provided credentials have insufficient access")))
check("no read access on the workspace: exit 1 and the hint naming log-museum-demo-frc", code_d == 1 and "read access to the workspace log-museum-demo-frc" in text_d)
code_t2, text_t2 = run_main(["--workspace", WS] + out_args("slow.json"), FakeAz(("log-analytics query", 0, subprocess.TimeoutExpired("az", 300), "")))
check("az does not answer in time: exit 1, said so", code_t2 == 1 and "did not answer within 300 s" in text_t2)
fg = FakeAz(("workspace show", 0, "log-museum-demo-frc\n", ""))
code_g, text_g = run_main(out_args("notguid.json"), fg)
check("the workspace lookup answers something that is not a GUID: exit 1, and no query is sent", code_g == 1 and "is not a GUID" in text_g
      and len(fg.calls) == 1)
prev = os.path.join(SCRATCH, "keep.json")
with open(prev, "w", encoding="utf-8") as f:
    f.write('{"answers": 7}')
code_k, _ = run_main(["--workspace", WS, "--out", prev], FakeAz(("log-analytics query", 1, "", "ERROR: boom")))
check("a failed run leaves the previous results file as it was", code_k == 1 and open(prev, encoding="utf-8").read() == '{"answers": 7}')

# ----------------------------------------------------------------------------- where the workspace comes from
f1 = FakeAz(ROWS); run_main(["--workspace", WS] + out_args("p1.json"), f1, env={D.WORKSPACE_ENV: "99999999-9999-9999-9999-999999999999"})
f2 = FakeAz(ROWS); run_main(out_args("p2.json"), f2, env={D.WORKSPACE_ENV: "99999999-9999-9999-9999-999999999999"})
p2 = result("p2.json")
check("--workspace wins over VISITOR_LOG_WORKSPACE_ID, which wins over the lookup by name (no lookup call when either is given)",
      len(f1.calls) == 1 and WS in f1.calls[0] and len(f2.calls) == 1 and "99999999-9999-9999-9999-999999999999" in f2.calls[0]
      and p2.get("workspace_source") == D.WORKSPACE_ENV)

# ----------------------------------------------------------------------------- the runner's page check beside it
shutil.copyfile(os.path.join(FIX, "echo_score_sample.json"), os.path.join(SCRATCH, "echo_score.json"))
code_r, text_r = run_main(["--workspace", WS, "--out", os.path.join(SCRATCH, "r.json"), "--runner-results", os.path.join(SCRATCH, "echo_score.json")],
                          FakeAz(ROWS))
rr = result("r.json")
check("the runner's page check is printed beside the count when its results file exists (60 of 60 pages), and said absent otherwise",
      code_r == 0 and "the page check: 60 of 60 pages showed the disclosure in the answer's language" in text_r
      and (rr.get("runner_page_check") or {}).get("pages") == 60 and "no eval\\echo_score.json on this machine" in text)

# ----------------------------------------------------------------------------- the repo's own files
for _ in range(10):  # G-36: a file just closed can be held a moment (a network drive, a virus scan) - try again
    shutil.rmtree(SCRATCH, ignore_errors=True)
    if not os.path.exists(SCRATCH):
        break
    time.sleep(0.5)
check("the repo's own eval\\disclosure_count.json and .kql are as they were before the tests; the scratch folder is gone",
      {p: _sha(p) for p in REAL_OUT} == REAL_OUT and not os.path.exists(SCRATCH))

print(f"\n{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)
