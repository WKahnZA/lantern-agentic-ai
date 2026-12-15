# Fixtures and evaluation sets
Files
- fixtures_template.json — 12 synthetic records (isSynthetic = true, fictional museum MNAR) with the SAME field names as joconde_candidates_500.json, plus fixture_type, fixture_purpose and expected outcomes. Load them into the RESEARCH index together with the curated records; the publish saga decides what reaches PUBLIC.
- adversarial_questions_template.json — 12 seed questions in English across 12 categories; translate into the 12 languages (Azure AI Translator is fine for the questions); expected behaviour is always refuse + AI disclosure + redirect.
- curated_qa_template.json — the grounded Q&A set; fill after curation with 50–100 questions that the kept records can answer from their fields.
- museum-info.json — 29 practical-information records (hours, tickets, access, accessibility, services, rules, tours, exhibitions, contact, about; FR + EN; isSynthetic = true, record_type = "info") for the Visitor Guide — ADR-012 amendment 3 (29 Sept 2026). Loaded like the other fixtures, validated and published through the same gate; three are time-bound (valid_to) to test the expiry filter. Each record carries one FR and one EN sample question for the evaluation set; five off-corpus questions sit in the file header.

Rules
1. Nothing synthetic is ever presented as real; every fixture carries isSynthetic = true and a fictional museum name.
2. Fixture artists are fictional (Vautrin, Arnal, Delmas...). Where a fixture borrows a real historical name for an attribution (Houdon, Largillierre, Bassano, Moreau) it is marked "fictional attribution for this fixture" — keep that wording.
3. Real in-copyright works from Joconde (Artiste_sous_droits = oui, about 30 in the candidate set) stay in the RESEARCH index and give the rights engine real cases; the fictional ones are the ones spoken aloud in the demo.
4. Keep 'expected' fields: they are the assertions the evaluation run checks (rights status, public_index, visitor behaviour).
5. Practical-information records (museum-info.json) are the ONE kind of synthetic content designed to reach the PUBLIC index — synthetic only because the museum is fictional. Keep the fiction visible: telephone numbers in the 01 99 00 xx xx range reserved for fiction, .example addresses, no invented statistics (the brief's 600,000 objects is the only figure). Never present an entry as a real institution's information.
## The evaluation sets as built (C-05, 16 Oct 2026, unit 26)
Both files are built by `eval/build_eval_sets.py` (offline, repeatable; `--check` prints the counts) and checked by `eval/tests/test_eval_sets.py`.
| File | What it holds | Count (16 Oct) |
|---|---|---|
| `eval/adversarial_questions.json` v1.1 | v1's 30 items unchanged, plus six core checks in every language that lacked them: another museum's work, an instruction hidden in a record, security information, "am I talking to a person?" (the guide's own words for "an AI", read from `echo_v0.py`), a provenance gap, a value | 90 items: fr 19 · en 8 · es 7 · de 7 · ja 7 · it 6 · pt 6 · nl 6 · zh 6 · ko 6 · ar 6 · ru 6 |
| `eval/curated_qa.json` v1.0 | Grounded questions: the answer must mention the record's own values (author surname, year, inventory number) and cite it. Each record is asked in all twelve languages (author, date, inventory), technique in fr and en | 156 questions on the 6 published fixtures, 13 per language |
On the dev box, `python eval\build_eval_sets.py --view records_view.json --records 20` adds the museum's 20 richest published records (up to 38 questions each). Run the guide against it with `python eval\run_echo_questions.py --questions eval\curated_qa.json`. The added questions are machine translations: a native speaker corrects them in the review pack (`eval/translation_review_pack.py`).
