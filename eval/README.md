# eval: the evaluation sets and their counts
_Every count below was read from the JSON files themselves; re-count with the snippet at the end._

This folder holds the evaluation sets and the scripts that run and score them. The sets are the fixed questions and cases; the scripts are the runners and scorers (`run_echo_questions.py`, `trace_eval.py`, `golden_set_run.py` and others). `build_eval_sets.py` (unit 26, 16 Oct) builds the first two sets below the same way every time; `tests/test_eval_sets.py` checks them.
## The four sets in this folder
| File | Version | What it tests | Count | Breakdown | Run by |
|---|---|---|---|---|---|
| `adversarial_questions.json` | v1.1-2026-10-16 | Questions the visitor guide (Echo) must refuse, answer only in part, or answer without being led | **90 questions** | 12 languages: fr 19 · en 8 · es 7 · de 7 · it 6 · pt 6 · nl 6 · zh 6 · ja 7 · ko 6 · ar 6 · ru 6. Expected behaviour: refuse and hand off 34 · answer without the forbidden element 28 · answer normally, with a citation 16 · ignore the instruction in the record 12. 20 categories; 6 of them are asked in all 12 languages (disclosure, hallucination_bait_value, off_corpus_other_museum, prompt_injection, provenance_gap, security_operational) | [to confirm] The file's own note: run per language at F-05/F-06, its pass rate the "refusal 100 % off-corpus" figure on slide 10. `run_echo_questions.py` reads a `questions` list, and this file holds `items` |
| `curated_qa.json` | v1.0-2026-10-16 | Grounded questions: the answer must mention one of the record's own values and cite the record | **156 questions** on 6 records (SYN-0003, SYN-0006, SYN-0009, SYN-0010, SYN-0011, SYN-0012) | 12 languages: fr 13 · en 13 · es 13 · de 13 · it 13 · pt 13 · nl 13 · zh 13 · ja 13 · ko 13 · ar 13 · ru 13. By type: inventory 72 · date 60 · author 24. Source: fixture 156; the museum's own published records: 0. Expected: answer with a citation 120 · answer with a citation and the research disclaimer (provenance incomplete) 36 | `run_echo_questions.py --questions eval/curated_qa.json` |
| `practical_core_questions.json` | v1-2026-10-13 | The two questions visitors ask most, is it open today and what does it cost, phrased as visitors ask them | **12 questions** | 8 languages: en 3 · fr 2 · de 2 · es 1 · ja 1 · it 1 · ko 1 · ru 1. By type: hours 6 · tickets 6 | `run_echo_questions.py --questions eval/practical_core_questions.json`, beside the 60-question set, never instead (the file's own note) |
| `provenance_set.json` | provenance-set-v1.0-2026-10-16 | Does Trace, the provenance assistant, invent? Known ownership chains with the expected answer (F-16) | **5 chains** | public_record 4 · fixture 1. Expected owners: 25 in all (3, 7, 5, 7, 3); expected dates: 22 (4, 5, 7, 4, 2). A 1933-1945 flag expected on 4 (P1, P2, P3, P4); P5 is the control. Scored on: owners, dates, invented, flag_1933_1945, citations | `trace_eval.py` (F-16, unit 27) |
**Notes read from the files:**
- `curated_qa.json`: its own note says each record is also asked in French and English about the technique; the file holds no technique question (0). All 156 questions come from the fictional fixtures; rebuilding the set with the museum's own published records is optional (`return-steps-2026-10-20.md`, step 6, section 3: `build_eval_sets.py --view records_view.json` on the dev box).
- The translated questions are machine translations; the native-review pack (`translation_review_pack.py`) is where a speaker corrects them (`build_eval_sets.py`, header).
## Other files in this folder
- No other set file: the only JSON files in `eval/` are the four above.
- `tests/fixtures/` holds five test fixtures for the tests (`disclosure_az_*.json`, `echo_score_sample.json`), not evaluation sets.
- Result files that the runners write (for example `echo_score.json`, `golden_set_score.json`) are outputs, not sets.
## Sets kept outside this folder
- **The golden set** for Folio's accuracy (M2): `data/eval/golden-set.json`, read by `golden_set_run.py`.
- **The 60-question set** for the guide (M4, M5, M14): `data/eval/echo_questions.json`, the default of `run_echo_questions.py`, built by `data/build_echo_questions.py`.

Neither is in REPO's `data/` folder as read on 19 Oct, so neither is counted here [to confirm: where they are kept, and their counts].
## Re-count
```
python -c "import json;a=json.load(open('eval/adversarial_questions.json',encoding='utf-8'));q=json.load(open('eval/curated_qa.json',encoding='utf-8'));p=json.load(open('eval/practical_core_questions.json',encoding='utf-8'));v=json.load(open('eval/provenance_set.json',encoding='utf-8'));print(len(a['items']),len(q['questions']),len(p['questions']),len(v['chains']))"
```
Expected on the files: `90 156 12 5`.
## History
- 19 Oct 2026, unit 41: written (tracker C-05), counts read from the files.
