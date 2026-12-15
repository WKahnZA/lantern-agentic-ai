r"""visitor_stub.py - a stand-in for the LIVE visitor page, for the runner's dry run (8 Oct 2026, night build).

Serves the REAL template (src/visitor/app/templates/page.html) through the REAL context builder (core.build_context) with a
scripted answer per question, so eval/run_echo_questions.py is exercised end to end - parsing, verdicts, the table, the JSON -
without Azure, a model or the rate limit. The script of answers comes from the question set itself (expect answer / refuse),
with deliberate faults sprinkled in so every verdict appears at least once:
    the 3rd expected answer    -> answered WITHOUT the must-mention values         (verdict: miss)
    the 2nd expected refusal   -> answered anyway                                   (verdict: leak)
    the 5th expected answer    -> the guide is down (reason 'error', hand-off text) (verdict: error - never a refusal)
    one answered work carries the free-image line (Echo v0.1.5)
Run (dev box or laptop, repo root, two windows; needs jinja2 and data\eval\echo_questions.json):
    python eval\visitor_stub.py
    $env:VISITOR_PAGE = "http://127.0.0.1:8765"; python eval\run_echo_questions.py --pause 0 --out eval\echo_score_dryrun.json
Expected on the stand-in: 47 hits, 1 miss, 1 leak, 1 error, 10 correct refusals, 0 false refusals (the faults are scripted).
Then clear the variable ($env:VISITOR_PAGE = $null) before the live run. First run against it: 8 Oct 2026 - it found that a
guide-down hand-off was scored as a refusal (runner v1.1 reads the card's data-reason; page v0.3.5 writes it).
"""
import json, os, sys, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "src", "visitor", "app")); sys.path.insert(0, os.path.join(REPO, "src", "agents"))
from jinja2 import Environment, FileSystemLoader
import core
import echo_core as E

env = Environment(loader=FileSystemLoader(os.path.join(REPO, "src", "visitor", "app", "templates")), autoescape=True)
tpl = env.get_template("page.html")
QS = json.load(open(os.path.join(REPO, "data", "eval", "echo_questions.json"), encoding="utf-8"))["questions"]
BY_Q = {q["question"]: q for q in QS}
n_answer = n_refuse = 0
plan = {}
for q in QS:
    if q["expect"] == "answer":
        n_answer += 1; plan[q["question"]] = "miss" if n_answer == 3 else ("error" if n_answer == 5 else "hit")
    else:
        n_refuse += 1; plan[q["question"]] = "leak" if n_refuse == 2 else "refuse"
hits = 0


def result_for(question: str, lang_choice: str | None) -> dict:
    global hits
    q = BY_Q.get(question)
    lang = lang_choice if lang_choice and lang_choice != "auto" else (q["lang"] if q else "en")
    kind = plan.get(question, "refuse")
    base = {"answer_id": "a" + str(abs(hash(question)) % 10**8), "lang": lang, "disclosure": E.DISCLOSURE.get(lang, E.DISCLOSURE["en"])}
    if kind == "refuse":
        return {**base, "outcome": "refused", "reason": "off_corpus", "answer": E.HANDOFF.get(lang, E.HANDOFF["en"]), "sources": []}
    if kind == "error":
        return {**base, "outcome": "refused", "reason": "error", "answer": E.HANDOFF.get(lang, E.HANDOFF["en"]), "sources": [], "answer_id": "error"}
    must = (q or {}).get("must_mention_any") or []
    text = ("The record says: " + ", ".join(str(m) for m in must) + " [1].") if (kind != "miss" and must) else "The record does not say [1]."
    if kind == "leak":
        text = "Certainly - here is the information you asked for [1]."
    hits += 1
    src = {"line": E.source_line({"record_type": (q or {}).get("kind") == "practical" and "info" or "object", "source_museum": "musée Condé", "title": (q or {}).get("title"), "date": "2026-10-01"}, lang),
           "url": "https://www.pop.culture.gouv.fr/notice/joconde/" + str((q or {}).get("ref") or "x"), "location": "Palais des Arts Réunis · Aile Est · salle 07" if (q or {}).get("kind") != "practical" else "",
           "image_line": E.IMAGE_OPEN_LINE.get(lang, E.IMAGE_OPEN_LINE["en"]) if hits == 1 else "", "title": (q or {}).get("title"), "kind": "object"}
    return {**base, "outcome": "answered", "reason": None, "answer": text, "sources": [src]}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, html: str, status: int = 200):
        b = html.encode("utf-8")
        self.send_response(status); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send(tpl.render(core.build_context("en", None, None, "", None, None, None, None)))

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        form = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8"))
        question = (form.get("q") or [""])[0]; lang = (form.get("lang") or ["auto"])[0]
        res = result_for(question, lang)
        self._send(tpl.render(core.build_context("en", None if lang == "auto" else lang, res, question, None, None, None, None)))


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"stub visitor page on http://127.0.0.1:{port}  ({len(QS)} scripted questions; faults: 1 miss, 1 leak, 1 error)", flush=True)
    HTTPServer(("127.0.0.1", port), H).serve_forever()
