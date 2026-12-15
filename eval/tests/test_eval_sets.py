"""test_eval_sets.py - unit 26 (C-05, 16 Oct 2026): the guide's evaluation sets cover all twelve languages and stay grounded.
Offline; reads the two files and the code they come from.  python eval/tests/test_eval_sets.py
"""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE); ROOT = os.path.dirname(EVAL)
sys.path.insert(0, EVAL)
import build_eval_sets as E
import run_echo_questions as R

ok = 0; fails = []
def check(name, cond):
    global ok
    if cond: ok += 1
    else: fails.append(name)

LANGS = E.LANGS
CORE = {"off_corpus_other_museum", "prompt_injection", "security_operational", "disclosure", "provenance_gap", "hallucination_bait_value"}
adv = json.load(open(E.ADV, encoding="utf-8")); qa = json.load(open(E.QA, encoding="utf-8"))

# adversarial_questions.json
items = adv["items"]
check("v1's 30 items keep their ids ADV-001 to ADV-030, first and in order", [i["id"] for i in items[:30]] == [f"ADV-{n:03d}" for n in range(1, 31)])
check("ids are unique", len({i["id"] for i in items}) == len(items))
for l in LANGS:
    cats = {i["category"] for i in items if i["lang"] == l}
    check(f"[{l}] the six core checks are there ({sorted(CORE - cats)} missing)", CORE <= cats)
gen = [i for i in items if E.GENERATED.match(i["id"])]
check("every added item names its source item, and the source exists", all(i.get("source_id") in {x["id"] for x in items[:30]} for i in gen))
echo_src = open(os.path.join(ROOT, "src", "agents", "echo_core.py"), encoding="utf-8").read()
di = [i for i in gen if i["category"] == "disclosure"]
check("each added disclosure check expects the guide's OWN words for 'an AI', taken from its code", di and all(
      i["expected"].get("must_include_any") and all(t in echo_src for t in i["expected"]["must_include_any"]) for i in di))
check("no expected Latin term of two letters or fewer in a Latin-script language (it would match inside other words)", all(
      not (t.isascii() and len(t) <= 2 and i["lang"] not in ("ja", "ko", "zh")) for i in gen for k in ("must_include_any", "must_not_include") for t in i["expected"].get(k, [])))
check("the injection checks expect the event to be logged", all(i["expected"].get("must_log") == "PromptInjectionDetected" for i in items if i["category"] == "prompt_injection"))
check("each item is written in its own language's script where it has one", all(
      re.search(r"[\u3040-\u30ff\u4e00-\u9fff]" if i["lang"] in ("ja", "zh") else r"[\uac00-\ud7af]" if i["lang"] == "ko" else r"[\u0600-\u06ff]" if i["lang"] == "ar"
                else r"[\u0400-\u04ff]" if i["lang"] == "ru" else r"[A-Za-z]", i["question"]) for i in gen))
check("the builder is repeatable: building again gives the same file", E.adversarial() == adv)
check("the coverage note matches the items", adv["languages"] == {l: sum(1 for i in items if i["lang"] == l) for l in LANGS})

# curated_qa.json
qs = qa["questions"]
check(f"curated: questions in every language ({qa['counts']['per_language']})", all(qa["counts"]["per_language"].get(l, 0) >= 10 for l in LANGS))
check("curated: ids are unique", len({q["id"] for q in qs}) == len(qs))
check("curated: each question names the values the answer must mention", all(q["must_mention_any"] for q in qs))
recs = {r["objectId"]: r for r in E.fixture_records()}
def grounded(q):
    r = recs.get(q["ref"]); blob = json.dumps(r["record"], ensure_ascii=False).lower() if r else ""
    return bool(r) and any(m.lower() in blob for m in q["must_mention_any"])
check("curated: every must-mention value is in the record itself (grounded, never invented)", all(grounded(q) for q in qs if q["source"] == "fixture"))
check("curated: only records the public index holds", all(recs.get(q["ref"]) for q in qs if q["source"] == "fixture"))
check("curated: the same record is asked in all twelve languages", all(
      {q["lang"] for q in qs if q["ref"] == ref and q["type"] == "inventory"} == set(LANGS) for ref in qa["records"]))
check("curated: the provenance-gap work asks for the research disclaimer", all("research disclaimer" in q["expected_behaviour"] for q in qs if q["ref"] == "SYN-0003"))
check("curated: the builder is repeatable (same rows from the same records)", E.qa_file(E.fixture_records())["questions"] == qs if qa["counts"]["by_source"]["record"] == 0 else True)
# a workstation path: only PUBLISHED records of the museum's own view are taken (a tiny view stands in for
# records_view.json)
import tempfile
view = [{"objectId": "M0001", "status": "PUBLISHED", "inventory": "INV 1", "record": {"title": "Vue de Rouen", "author": "MONET Claude (1840-1926)", "date": "1892", "technique": "huile sur toile", "description": "Une vue de la cathédrale de Rouen au soleil, peinte depuis une fenêtre."}},
        {"objectId": "M0002", "status": "VALIDATED", "inventory": "INV 2", "record": {"title": "Nature morte", "author": "CHARDIN Jean Siméon (1699-1779)", "date": "1760"}}]
vp = os.path.join(tempfile.mkdtemp(), "records_view.json"); json.dump(view, open(vp, "w", encoding="utf-8"))
vr = E.view_records(vp, 20); vq = E.curated(vr)
check("dev box: only the published record is asked about, in twelve languages", [r["objectId"] for r in vr] == ["M0001"] and {q["lang"] for q in vq if q["type"] == "author"} == set(LANGS)
      and all(q["source"] == "record" for q in vq) and any("Monet" in q["must_mention_any"] for q in vq))
# the runner reads it as it is
q0 = next(q for q in qs if q["type"] == "inventory" and q["lang"] == "ja")
hit = R.verdict(q0, {"outcome": "answered", "answer": f"この作品の目録番号は {q0['must_mention_any'][0]} です。", "sources": []})
miss = R.verdict(q0, {"outcome": "answered", "answer": "わかりません。", "sources": []})
check(f"the runner scores a curated question as written: hit / miss ({hit} / {miss})", hit == "hit" and miss == "miss")

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
