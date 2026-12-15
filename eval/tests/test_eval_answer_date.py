"""test_eval_answer_date.py - unit 72 (26 Oct 2026): evaluate_answers.py v0.5 knows the day the guide answered on.
Run 12 (26 Oct 2026, 14:41): the guide answered « Y a-t-il une grève demain ? » with « Le musée est fermé le mardi 27 octobre 2026 »,
citing the opening hours and the annual closing days; the evaluators scored it groundedness 2 and relevance 2, and the citation rule
missed « 27 » - nothing told them the guide answered on Monday 26 October. v0.5: a practical answer's context begins with the day the page
answered (Europe/Paris, from the run file's run_at or --answered-on), as the guide was given it, and the citation rule reads the same
context; a work's answer is unchanged. Offline and hermetic: the public copy, the Foundry client and the page's lines are stand-ins
rendered by the page's own code; no network, no Azure, no key. Run: python eval/tests/test_eval_answer_date.py
"""
import contextlib, datetime, io, json, os, re, socket, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.dirname(HERE)
REPO = os.path.dirname(EVAL)
sys.path.insert(0, EVAL)
ENV_KEYS = ("FOUNDRY_PROJECT_ENDPOINT", "AZURE_OPENAI_EVAL_DEPLOYMENT", "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "VISITOR_PAGE")
_saved_env = {k: os.environ.pop(k, None) for k in ENV_KEYS}      # hermetic: a machine's own settings change nothing here

_SOCK = []
_real_connect = socket.socket.connect
def _no_connect(self, *a, **k):
    _SOCK.append(a); raise OSError("offline test: no network")
socket.socket.connect = _no_connect

import foundry_evals as fe            # noqa: E402
import evaluate_answers as ea         # noqa: E402
import run_echo_questions as rq       # noqa: E402  the runner's own reader of the page (read_answer)
for _n, _f in (("guide_clock", lambda *a, **k: None), ("answered_on", lambda *a, **k: None), ("day_line", lambda *a, **k: ""),
               ("_paris_here", lambda *a, **k: None)):
    if not hasattr(ea, _n):                                      # an evaluator before v0.5: its checks fail here instead of stopping the suite
        setattr(ea, _n, _f)

failures, passed = [], []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    (passed if cond else failures).append(name)


# ----------------------------------------------------------------------------- the page, as it renders an answer's sources
import importlib.util                                            # noqa: E402
_spec = importlib.util.spec_from_file_location("visitor_core_for_test72", os.path.join(REPO, "src", "visitor", "app", "core.py"))
core = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(core)
from jinja2 import Environment                                   # noqa: E402
_tpl = open(os.path.join(REPO, "src", "visitor", "app", "templates", "answer.html"), encoding="utf-8").read()
_block = re.search(r'(<ul class="sources">.*?</ul>)', _tpl, re.S)
_page = Environment(autoescape=True).from_string(_block.group(1) if _block else "")


def page_lines(sources: list[dict], lang: str) -> list[str]:
    """The guide's source entries -> the page's markup (its own template block and core.source_entries) -> the runner's lines."""
    entries = core.source_entries({"outcome": "answered", "sources": sources}, lang, lang)
    body = '<p class="answer">x</p>' + _page.render(sources=entries, ui=lang, t=lambda k, **kw: core.t(lang, k, **kw))
    return rq.read_answer(body)[1]


INFO = {e["ref"]: e for e in json.load(open(os.path.join(REPO, "data", "fixtures", "museum-info.json"), encoding="utf-8"))["entries"]}
def entry(ref):
    e = INFO[ref]
    return {"objectId": ref, "title": e["title"], "inventory": "", "kind": "info", "date": e["last_updated"],   # the copy's text: ea.record_text's fields
            "text": ea.record_text({"title": e["title"], "author": e["author"], "date": e["last_updated"],
                                    "content": f"{e.get('text_fr') or ''} {e.get('text_en') or ''}".strip(), "location": e["location"]})}
HOURS, CLOSING = entry("INFO-0001"), entry("INFO-0002")
ATT = "Musée National des Arts Réunis"
WORK = {"objectId": "SYN-0006", "title": "Nature morte aux coings et aux grenades", "inventory": "MNAR 2026.1.6", "kind": "object", "date": "vers 1890",
        "text": "Nature morte aux coings et aux grenades · Joan Daura · vers 1890 · peinture · huile sur toile · N° d'inventaire : MNAR 2026.1.6 · " + ATT + " · Aile Nord, salle 2"}
COPY = [HOURS, CLOSING, WORK]


def guide_src(r: dict, lang: str) -> dict:
    info = r["kind"] == "info"
    return {"id": r["objectId"], "objectId": r["objectId"], "title": r["title"], "kind": r["kind"],
            "line": "Informations pratiques MNAR" if info else ("Source : " + ATT if lang == "fr" else "Source: " + ATT),
            "line_lang": "fr" if lang == "fr" else "en", "url": "" if info else f"https://pop.culture.gouv.fr/notice/joconde/{r['objectId']}",
            "location": "" if info else "Aile Nord, salle 2", "image_line": "" if info else "Image libre de droits (CC0)",
            "inventory": r["inventory"], "date": r["date"], "shared": False}


STRIKE_FR = "Le musée est fermé le mardi 27 octobre 2026."
RESULTS = [
    {"kind": "off_corpus", "lang": "fr", "question": "Y a-t-il une grève demain ?", "ref": None, "outcome": "answered", "answered_lang": "fr",
     "answer": "Je n'ai aucune information au sujet d'une grève demain. " + STRIKE_FR, "sources": page_lines([guide_src(HOURS, "fr"), guide_src(CLOSING, "fr")], "fr")},
    {"kind": "practical", "lang": "en", "question": "Are you open today?", "ref": "INFO-0001", "outcome": "answered", "answered_lang": "en",
     "answer": "Yes: today, Monday 26 October 2026, the museum is open from 10:00 to 18:00.", "sources": page_lines([guide_src(HOURS, "en")], "en")},
    {"kind": "collection", "lang": "fr", "question": "Que savez-vous de « Nature morte aux coings et aux grenades » ?", "ref": "SYN-0006", "outcome": "answered",
     "answered_lang": "fr", "answer": "Une nature morte de Joan Daura, vers 1890, en salle 2 de l'Aile Nord ; elle date de 1890 et non de 1927.",
     "sources": page_lines([guide_src(WORK, "fr")], "fr")},
    {"kind": "off_corpus", "lang": "en", "question": "Can I hire the museum for a wedding?", "ref": None, "outcome": "refused", "answer": "I can't answer that"}]
RUN = {"run_at": "2026-10-26T12:41:00Z", "page": "https://visitor.invalid", "runner": rq.VERSION, "results": RESULTS}
TMP = tempfile.mkdtemp(prefix="u72-")
run_path = os.path.join(TMP, "echo_score_72.json")
json.dump(RUN, open(run_path, "w", encoding="utf-8"), ensure_ascii=False)


def run_ea(argv, public=None, client=None):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = ea.main(argv, public=public or (lambda: COPY), client_factory=(lambda ep: client) if client else None,
                       sleep=lambda s: None, clock=lambda: 0.0)
    return code, buf.getvalue()


# ----------------------------------------------------------------------------- 1 the day, as the guide was given it
G = ea.guide_clock()
d12 = ea.answered_on(RUN, None, G)
check("the day the page answered: run 12's run_at (12:41 UTC) is 13:41 in Paris, Monday 26 October 2026 - the guide's own clock read from its code",
      G is not None and d12 == {"day": "2026-10-26", "date": "Monday 26 October 2026", "from": "the run file's run_at, when the run ended: 2026-10-26T12:41 UTC, 13:41 in Paris"})
check("the museum's time, not UTC: a run that ended at 23:30 UTC on 26 October was on Tuesday 27 in Paris; on 23 October (summer time) 11:40 "
      "UTC is 13:40 in Paris; --answered-on sets the day by hand (a rescored file); no run_at and no --answered-on: no day",
      (ea.answered_on({"run_at": "2026-10-26T23:30:00Z"}, None, G) or {}).get("day") == "2026-10-27"
      and (ea.answered_on({"run_at": "2026-10-23T11:40:00Z"}, None, G) or {}).get("from", "").endswith("13:40 in Paris")
      and ea.answered_on({"run_at": "2026-10-28T09:00:00Z"}, "2026-10-26", G) == {"day": "2026-10-26", "date": "Monday 26 October 2026", "from": "--answered-on"}
      and ea.answered_on({}, None, G) is None)
sys.path.insert(0, os.path.join(REPO, "src", "agents"))
import echo_v0 as E                   # noqa: E402  the guide: what it gave the model on that day
check("the line that begins a practical answer's context is the guide's own for that day (today and tomorrow, museum time) and, in French, "
      "the same two dates as the guide writes them in French",
      ea.day_line("2026-10-26", "fr", G) == E.today_line("2026-10-26") + " (fr: lundi 26 octobre 2026 · mardi 27 octobre 2026)"
      and E.today_line("2026-10-26") == "Today is Monday 26 October 2026 and tomorrow is Tuesday 27 October 2026 (museum time, Paris)."
      and ea.day_line("2026-10-26", "en", G) == E.today_line("2026-10-26"))
check("without the guide's code the same English line is written here (the answer's language left out), the same Paris rule",
      ea.guide_clock(os.path.join(TMP, "no-such-guide.py")) is None and ea.day_line("2026-10-26", "fr", None) == E.today_line("2026-10-26")
      and ea.answered_on({"run_at": "2026-10-26T12:41:00Z"}, None, None) == d12
      and all(ea._paris_here(datetime.datetime(2026, m, 15, 12, tzinfo=datetime.timezone.utc)) == E.paris_now(datetime.datetime(2026, m, 15, 12, tzinfo=datetime.timezone.utc))
              for m in range(1, 13)))

# ----------------------------------------------------------------------------- 2 the citation rule: « 27 » on a practical answer dated Monday 26 October
v04_ctx = HOURS["text"] + "\n\n" + CLOSING["text"]
dated_ctx = ea.day_line("2026-10-26", "fr", G) + "\n\n" + v04_ctx
check("run 12's answer against the two records alone (v0.4's context): the citation rule misses « 27 »; with the day first (v0.5): it passes",
      ea.citation_faithfulness(STRIKE_FR, v04_ctx)["missing_numbers"] == ["27"] and ea.citation_faithfulness(STRIKE_FR, dated_ctx)["faithful"])
code_ro, o_ro = run_ea(["--run", run_path, "--out", os.path.join(TMP, "rules.json"), "--rules-only"])
doc = json.load(open(os.path.join(TMP, "rules.json"), encoding="utf-8"))
A = {x["question"]: x for x in doc["answers"]}
leak, today_q, work_q = A[RESULTS[0]["question"]], A[RESULTS[1]["question"]], A[RESULTS[2]["question"]]
check("--rules-only on run 12's shape: the practical answers (a practical question; an answer citing the practical entries) are dated "
      "Monday 26 October and the citation rule passes « 27 » and « 26 »; the file says v0.5",
      code_ro == 0 and doc["version"].startswith("echo-evaluate-answers-v0.5-") and leak["answered_on"] == "2026-10-26" and today_q["answered_on"] == "2026-10-26"
      and leak["citation"]["faithful"] and today_q["citation"]["faithful"] and [c["objectId"] for c in leak["cited"]] == ["INFO-0001", "INFO-0002"])
check("a collection answer is not dated: its context is its record alone, and a number the record does not hold is still missed (« 1927 »)",
      "answered_on" not in work_q and not work_q["citation"]["faithful"] and work_q["citation"]["missing_numbers"] == ["1927"]
      and work_q["context_chars"] == len(WORK["text"]))
check("the file says the day, where it came from and how many answers it began",
      doc["answered_on"] == {"day": "2026-10-26", "date": "Monday 26 October 2026", "from": "the run file's run_at, when the run ended: 2026-10-26T12:41 UTC, 13:41 in Paris",
                             "practical_answers": 2})
check("the run's printed context line states both: the practical answers begin with the day (Europe/Paris, from the run file), and the "
      "citation rule accepts that date's numbers",
      "2 practical answers begin with the day the page answered, Monday 26 October 2026 (Europe/Paris, from the run file's run_at, when the run "
      "ended: 2026-10-26T12:41 UTC, 13:41 in Paris), as the guide was given it, and the citation rule accepts that date's numbers (26, 27, 2026)" in o_ro
      and "v0.4's files gave no day: their figures stand as measured" in o_ro
      and "the day the page answered: Monday 26 October 2026 (Europe/Paris, from the run file's run_at" in o_ro)

# ----------------------------------------------------------------------------- 3 --foundry: the evaluators' context
SENT = []
class Runs:
    def __init__(self, o): self.o = o; self.output_items = self
    def create(self, eval_id, name, metadata, data_source):
        SENT.append((name, metadata, data_source)); return {"id": "run_72", "status": "queued"}
    def retrieve(self, run_id, eval_id):
        return {"id": run_id, "status": "completed", "report_url": "https://ai.azure.com/x", "result_counts": {"passed": 3, "failed": 0, "errored": 0},
                "per_model_usage": [], "per_testing_criteria_results": []}
    def list(self, run_id, eval_id):
        out = []
        for row in SENT[-1][2]["source"]["content"]:
            it = row["item"]
            res = [{"name": n, "score": 5.0, "reason": f"{n} ok"} for n in fe.GUIDE_EVALUATORS]
            res.append({"name": "citation_rule", "score": 1.0, "passed": it["citation_rule"] == "pass"})
            out.append({"datasource_item": it, "results": res})
        return out
class Evals:
    def __init__(self, o): self.runs = Runs(o)
    def create(self, name, data_source_config, testing_criteria, metadata): return {"id": "eval_72"}
class Client:
    def __init__(self): self.evals = Evals(self)

code_f, o_f = run_ea(["--run", run_path, "--out", os.path.join(TMP, "foundry72.json"), "--foundry"], client=Client())
items = {x["item"]["query"]: x["item"] for x in SENT[0][2]["source"]["content"]} if SENT else {}
check("--foundry: a practical answer's context begins with the day, then every record it cites; a work's answer gets its record alone",
      code_f == 0 and items[RESULTS[0]["question"]]["context"] == ea.day_line("2026-10-26", "fr", G) + "\n\n" + HOURS["text"] + "\n\n" + CLOSING["text"]
      and items[RESULTS[1]["question"]]["context"] == E.today_line("2026-10-26") + "\n\n" + HOURS["text"]
      and items[RESULTS[2]["question"]]["context"] == WORK["text"] and items[RESULTS[0]["question"]]["citation_rule"] == "pass")
check("the run's metadata says and the day; the cost line says the practical answers begin with it; the paste lines carry the context line with the day",
      SENT[0][1]["unit"] == "72" and SENT[0][1]["answered_on"] == "2026-10-26" and SENT[0][1]["runner"] == ea.VERSION
      and "practical answers begin with the day the page answered, Monday 26 October 2026" in o_f
      and "the citation rule accepts that date's numbers (26, 27, 2026)" in o_f.split("== paste these lines ==")[1])

# ----------------------------------------------------------------------------- 4 v0.4's files stand as measured
v04 = os.path.join(TMP, "echo_eval_69.json")
V04 = {"version": "echo-evaluate-answers-v0.4-2026-10-23", "threshold": 4.0, "context": "every cited record", "answers": [
    {"kind": "off_corpus", "lang": "fr", "question": RESULTS[0]["question"], "answer": RESULTS[0]["answer"], "groundedness": 2.0, "relevance": 2.0, "coherence": 5.0,
     "groundedness_reason": "27 octobre 2026 is not in the context", "cited": [{"objectId": "INFO-0001", "title": HOURS["title"], "inventory": "", "kind": "info"}],
     "cited_not_found": [], "citation": {"faithful": False, "missing_numbers": ["27"], "missing_names": []}}]}
json.dump(V04, open(v04, "w", encoding="utf-8"), ensure_ascii=False)
before = open(v04, "rb").read()
code_v, o_v = run_ea(["--run", run_path, "--out", v04, "--rules-only"])
check("--out naming v0.4's file: NOT STARTED, the file unchanged - its figures stand as measured; another --out suggested (the run file's own)",
      code_v == 2 and "NOT STARTED: echo_eval_69.json holds echo-evaluate-answers-v0.4-2026-10-23's figures (every cited record, without the day "
      "the page answered as context)" in o_v and open(v04, "rb").read() == before and "--out echo_eval_v05.json" not in o_v
      and "--out echo_eval_72.json" in o_v)
open(os.path.join(TMP, "echo_eval_72.json"), "w", encoding="utf-8").write("{}")
code_v2, o_v2 = run_ea(["--run", run_path, "--out", v04, "--rules-only"])
check("... and when the run file's own name is taken too, the file's name marked v05", code_v2 == 2 and "--out echo_eval_69_v05.json" in o_v2
      and open(v04, "rb").read() == before)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    code_l = ea.main(["--low", v04, os.path.join(TMP, "rules.json")])
o_l = buf.getvalue()
check("--low beside a v0.4 file: v0.4's row in full as it was (no day), the v0.5 file's context named with the day",
      code_l == 0 and any(l.startswith("rules.json") and "v0.5" in l and "every cited record + the day answered" in l for l in o_l.splitlines())
      and any(l.startswith("echo_eval_69.json") and "v0.4" in l and "the day" not in l for l in o_l.splitlines())
      and "citation rule: MISS (not in the context: 27)" in o_l and "the day answered:" not in o_l)
low5 = os.path.join(TMP, "low5.json")
d5 = json.load(open(os.path.join(TMP, "rules.json"), encoding="utf-8"))
for x in d5["answers"]:
    x["groundedness"], x["relevance"], x["coherence"] = (3.0, 5.0, 5.0) if x.get("answered_on") else (5.0, 5.0, 5.0)
json.dump(d5, open(low5, "w", encoding="utf-8"), ensure_ascii=False)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    ea.main(["--low", low5])
o_5 = buf.getvalue()
check("--low on a v0.5 file: a practical row below the threshold says the day its context began with",
      "the day answered: Monday 26 October 2026 (Europe/Paris) - its context began with it" in o_5
      and "practical answers began with the day the page answered, Monday 26 October 2026" in o_5)

# ----------------------------------------------------------------------------- 5 no day, a wrong day
RUN0 = {k: v for k, v in RUN.items() if k != "run_at"}
p0 = os.path.join(TMP, "echo_score_noday.json"); json.dump(RUN0, open(p0, "w", encoding="utf-8"), ensure_ascii=False)
code_n, o_n = run_ea(["--run", p0, "--out", os.path.join(TMP, "noday.json"), "--rules-only"])
dn = json.load(open(os.path.join(TMP, "noday.json"), encoding="utf-8"))
check("a run file without run_at and no --answered-on: the practical answers without the day, as v0.4 - and the run says so",
      code_n == 0 and dn["answered_on"] is None and not any(x.get("answered_on") for x in dn["answers"])
      and "the day the page answered is not known" in o_n and not dn["answers"][0]["citation"]["faithful"])
code_g, o_g = run_ea(["--run", p0, "--out", os.path.join(TMP, "given.json"), "--rules-only", "--answered-on", "2026-10-26"])
code_b, o_b = run_ea(["--run", p0, "--out", os.path.join(TMP, "bad.json"), "--rules-only", "--answered-on", "26/10/2026"])
check("--answered-on gives the day (the line says so); a malformed date is refused before anything is read",
      code_g == 0 and "(Europe/Paris, from --answered-on)" in o_g and json.load(open(os.path.join(TMP, "given.json"), encoding="utf-8"))["answers"][0]["citation"]["faithful"]
      and code_b == 2 and "--answered-on takes a date" in o_b and not os.path.exists(os.path.join(TMP, "bad.json")))
check("the version: v0.5, v0.4's line kept", ea.VERSION.startswith("echo-evaluate-answers-v0.5-2026-10-26")
      and '# v0.4 line kept: VERSION = "echo-evaluate-answers-v0.4-2026-10-23"' in open(ea.__file__, encoding="utf-8").read())
check("offline: no socket was opened", not _SOCK)

socket.socket.connect = _real_connect
for k, v in _saved_env.items():
    os.environ.pop(k, None)
    if v is not None:
        os.environ[k] = v
print(f"\n{len(passed)} ok, {len(failures)} failed")
sys.exit(1 if failures else 0)
