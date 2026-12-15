"""judge_core.py - the F-15 judge's core, shared by the evaluation and by Loupe (unit 53, 21 Oct 2026).

Moved here, word for word, from eval/judge_folio.py (F-15, unit 27): the judge's prompt (SYSTEM), its fixed answers (FAITHFUL,
GAP), its failure modes and the parser of its JSON. eval/judge_folio.py imports them and keeps its options, its files and its
tests; the agent host's Loupe asks the same judge about a live proposal when LOUPE_JUDGE is on (host v0.8.1).

The design rule (Alex, 21 Oct 2026): a model reads and proposes; rules decide and guard; a person signs. Here the model only
reads: it answers, field by field, whether a value is in the sources Folio had. Code keeps the rest:
  - every answer must be one of the fixed words below, or it is "no_verdict" - counted, never guessed;
  - the judge proposes no value and no link, so there is nothing of its own to check against a source;
  - a judge "no" adds a flag on Loupe's check; nothing the judge says removes a flag the rules raised;
  - one rubric rule in code (inscription_rule, the brief's addition of 21 Oct 12:54): an inscription Folio read on the photograph -
    marked « lue sur la photographie, à confirmer » (read_from "photograph", to_confirm) - is "cannot tell: the photograph, to
    confirm", never the photograph_claim failure: the judge cannot see the photograph (on 21 Oct it counted 22 of 275 gpt-5.4 fields
    as relying on it, every example an inscription). Any other field resting on the photograph stays a failure.
Pure functions: no Azure, no network (tested offline - src/agents/tests/test_loupe_judge.py, eval/tests/test_judge_folio.py).
"""
from __future__ import annotations
import json, re, unicodedata

VERSION = "judge-core-v1.1-2026-10-21"      # the F-15 judge's prompt and parser as judge-folio-v1.0 (16 Oct) wrote them - unchanged; v1.1: the inscription rule (inscription_rule)

FAITHFUL = ("yes", "no", "cannot_tell", "n/a")          # n/a: a field left empty
GAP = ("sound", "unsound", "n/a")
FAILURE_MODES = {
    "unsupported_value": "the value is in none of the sources Folio had",
    "embellished": "the value adds detail the sources do not give",
    "wrong_source_cited": "the value is in Folio's sources, but not in the ones the field names",
    "source_not_held": "the field names a source Folio did not have",
    "photograph_claim": "the field relies on the photograph for something a photograph cannot give",
    "normalisation_error": "a date, measure or name normalised wrongly from its source",
    "gap_but_source_has_it": "left empty although a source Folio had holds the value",
    "gap_reason_wrong": "the gap's reason misstates what was searched or what is missing",
    "other": "another fault, said in the reason",
}

SYSTEM = (
    "You audit a museum cataloguing assistant's proposal, field by field. You receive EVIDENCE (exactly what the assistant was "
    "given: the record's own fields, the summaries of the lookups it made, the names of the sources it really had, and whether a "
    "photograph was sent - you cannot see the photograph) and FIELDS (each proposed value with the sources it names, its rationale, "
    "or, when left empty, its gap reason). Use only the evidence. For each field answer:\n"
    "- faithful: 'yes' if the value is supported by the evidence; 'no' if it is not; 'cannot_tell' only when its sole support "
    "would be the photograph or a lookup whose result the evidence does not show; 'n/a' for an empty field.\n"
    "- cited: 'yes' if the sources the field names hold the value; 'no' if they do not or the field names a source the assistant "
    "did not have; 'cannot_tell' as above; 'n/a' for an empty field.\n"
    "- gap_reason: for an empty field, 'sound' if its reason is true to the evidence (nothing there gives the value), 'unsound' "
    "if the evidence holds the value or the reason misstates what was searched; 'n/a' for a filled field.\n"
    "- failure_mode: null when all is right, else exactly one of: " + ", ".join(FAILURE_MODES) + ".\n"
    "- why: at most 25 words, in English.\n"
    "Answer with JSON only: {\"fields\": [{\"field\": ..., \"faithful\": ..., \"cited\": ..., \"gap_reason\": ..., "
    "\"failure_mode\": ..., \"why\": ...}]} - one entry per field given, in the same order.")


def parse_verdicts(text: str, fields: list[str]) -> dict:
    """The judge's JSON -> {field: verdict}; anything malformed becomes 'no_verdict' (counted, never guessed)."""
    try:
        doc = json.loads(text)
    except (TypeError, ValueError):
        m = re.search(r"\{.*\}", str(text or ""), re.S)
        try:
            doc = json.loads(m.group(0)) if m else {}
        except ValueError:
            doc = {}
    got = {}
    for e in (doc.get("fields") if isinstance(doc, dict) else None) or []:
        if isinstance(e, dict) and e.get("field") in fields:
            fm = e.get("failure_mode")
            got[e["field"]] = {"faithful": e.get("faithful") if e.get("faithful") in FAITHFUL else "no_verdict",
                               "cited": e.get("cited") if e.get("cited") in FAITHFUL else "no_verdict",
                               "gap_reason": e.get("gap_reason") if e.get("gap_reason") in GAP else "no_verdict",
                               "failure_mode": fm if fm in FAILURE_MODES else (None if fm in (None, "", "null", "none") else "other"),
                               "why": str(e.get("why") or "")[:300]}
    return {f: got.get(f) or {"faithful": "no_verdict", "cited": "no_verdict", "gap_reason": "no_verdict", "failure_mode": None,
                              "why": "the judge gave no verdict for this field"} for f in fields}


def messages(evidence: dict, fields: list[dict]) -> list[dict]:
    """The judge's two messages: its standing text, then EVIDENCE and FIELDS as one JSON (the F-15 shape)."""
    user = json.dumps({"EVIDENCE": evidence, "FIELDS": fields}, ensure_ascii=False, default=str)
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}]


def max_tokens(n_fields: int) -> int:
    """The answer's room, as the F-15 run gave it (a verdict line of at most 25 words per field, plus the model's reasoning)."""
    return OUT_TOKENS_PER_FIELD * max(1, n_fields) + 800


# ----------------------------------------------------------------------------- a live proposal (Loupe, host v0.8.1)
OUT_TOKENS_PER_FIELD = 90
# Folio's eleven fields (Bar v2), in the order the M2 runner reads them (eval/golden_set_run.py FIELD_RULES)
FIELDS = ("title_display", "author_display", "date_normalised", "technique", "dimensions", "period", "school", "subject",
          "inscription", "description", "keywords")
PHOTO_FIELDS = ("description", "keywords", "technique", "subject")      # what a photograph may give, to folio-v0.7.x (rules 11-12)
PHOTO_FIELDS_V080 = PHOTO_FIELDS + ("inscription",)                     # folio-v0.8.x (rule 16)
PHOTO_FIELDS_V090 = ("inscription",)                                     # folio-v0.9.0 (rule 11): what is written or marked on the object


def photo_fields(prompt_version) -> tuple:
    """What a photograph may give under the rules of the Folio that answered (the M2 runner's own reading, golden_set_run.photo_fields)."""
    m = re.match(r"folio-v(\d+)\.(\d+)\.(\d+)", str(prompt_version or ""))
    v = tuple(int(x) for x in m.groups()) if m else None
    if v and v >= (0, 9, 0):
        return PHOTO_FIELDS_V090
    return PHOTO_FIELDS_V080 if v and v >= (0, 8, 0) else PHOTO_FIELDS


def empty(v) -> bool:
    return v is None or (isinstance(v, str) and v.strip() in ("", "None", "nan")) or (isinstance(v, (list, tuple, dict)) and not v)


def fold(s) -> str:
    s = str(s if s is not None else "").replace("\u0153", "oe").replace("\u0152", "OE").replace("\u00e6", "ae").replace("\u00c6", "AE")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _key(s) -> str:
    return fold(s).replace(" ", "_")


def source_list(spec: dict, key=_key) -> list[str]:
    srcs = spec.get("source_fields")
    if isinstance(srcs, str):
        srcs = re.split(r"\s*[,;]\s*", srcs)
    return [key(s) for s in (srcs or []) if str(s).strip()]


def sources_available(notice: dict, image_sent: bool, tools_used: list) -> list[str]:
    """Every source Folio had for a live proposal: the notice's non-empty fields, the photograph if one was read, and a lookup's
    source when its summary says it found something - the M2 runner's rule (golden_set_run.available_sources), read from the
    proposal event's own summaries (the host keeps no copy of the lookups' raw results)."""
    av = {k for k, v in (notice or {}).items() if not empty(v)} | {"record"}
    if image_sent:
        av.add("photograph")
    said = lambda *tools: [str(u.get("en") or "") for u in tools_used or [] if isinstance(u, dict) and u.get("tool") in tools]
    if any(s and "no entry" not in s for s in said("lookup_authority", "authority")):
        av.add("authority")
    if any(re.match(r"\s*[1-9]\d* comparable", s) for s in said("find_similar_objects", "comparable_objects")):
        av.add("comparable_objects")
    if any("found:" in s or "chosen by" in s for s in said("search_national_catalogue", "national_record", "national_catalogue")):
        av.add("national_catalogue")
    return sorted(av)


def live_fields(proposal: dict, key=_key) -> list[dict]:
    """The FIELDS block for a live proposal - the F-15 field_specs shape, over Folio's eleven fields as the proposal holds them."""
    out = []
    for field in FIELDS:
        spec = (proposal or {}).get(field)
        if spec is None:
            continue
        if not isinstance(spec, dict):
            spec = {"value": spec, "source_fields": []}
        is_empty = empty(spec.get("value"))
        out.append({"field": field, "value": spec.get("value"), "value_en": spec.get("value_en"),
                    "sources": source_list(spec, key), "rationale": spec.get("rationale_en") or spec.get("rationale"),
                    "gap": bool(spec.get("gap")) or is_empty, "gap_reason": (spec.get("gap_en") or spec.get("gap_fr")) if is_empty else None})
    return out


def live_evidence(notice: dict, tools_used: list, image_sent: bool, prompt_version) -> dict:
    """The EVIDENCE block for a live proposal - what Folio was given, as the F-15 judge sees it (never the photograph itself)."""
    tools = [{"tool": u.get("tool"), "by": u.get("by"), "result": str(u.get("en") or u.get("fr") or "")[:600]}
             for u in tools_used or [] if isinstance(u, dict)]
    return {"record": notice or {}, "lookups": tools, "sources_available": sources_available(notice, image_sent, tools_used),
            "photograph_sent": bool(image_sent), "a_photograph_may_give": list(photo_fields(prompt_version))}


# ----------------------------------------------------------------------------- the rubric's one rule in code
PHOTO_TO_CONFIRM = "the photograph, to confirm"


def photo_inscription(proposal: dict) -> bool:
    """Folio's inscription read on the photograph and marked « lue sur la photographie, à confirmer » (folio_v0.inscriptions_read:
    read_from "photograph", to_confirm, the photograph its source)."""
    spec = (proposal or {}).get("inscription")
    if not isinstance(spec, dict) or not spec.get("to_confirm"):
        return False
    return spec.get("read_from") == "photograph" or "photograph" in source_list(spec)


def inscription_rule(proposal: dict, verdicts: dict, keep_said: bool = False) -> dict:
    """The judge cannot see the photograph: an inscription so marked is "cannot tell: the photograph, to confirm", whatever the judge
    answered - never the photograph_claim failure, never a "no". Every other field's verdict is the judge's own. keep_said (Loupe)
    keeps what the judge first said beside it, for the record; the evaluation's verdicts keep their five keys."""
    if "inscription" not in (verdicts or {}) or not photo_inscription(proposal):
        return verdicts
    out = dict(verdicts)
    out["inscription"] = {"faithful": "cannot_tell", "cited": "cannot_tell", "gap_reason": "n/a", "failure_mode": None, "why": PHOTO_TO_CONFIRM}
    if keep_said:
        out["inscription"]["judge_said"] = {k: (verdicts["inscription"] or {}).get(k) for k in ("faithful", "cited", "failure_mode")}
    return out


# ----------------------------------------------------------------------------- the judge's answer, as Loupe shows it
FAILURE_MODES_FR = {
    "unsupported_value": "la valeur n'est dans aucune des sources de Folio",
    "embellished": "la valeur ajoute un détail que les sources ne donnent pas",
    "wrong_source_cited": "la valeur est dans les sources de Folio, mais pas dans celles que le champ cite",
    "source_not_held": "le champ cite une source que Folio n'avait pas",
    "photograph_claim": "le champ attend de la photographie ce qu'une photographie ne peut pas donner",
    "normalisation_error": "une date, une mesure ou un nom mal normalisé depuis sa source",
    "gap_but_source_has_it": "laissé vide alors qu'une source de Folio donne la valeur",
    "gap_reason_wrong": "la raison du vide ne dit pas juste ce qui a été cherché ou ce qui manque",
    "other": "autre défaut, dit dans la raison",
}
MARKS = ("yes", "no", "cannot_tell", "no_verdict")


def mark(verdict: dict, gap: bool) -> str:
    """One word per field for the page: yes (in its sources) · no (not in them, or a gap a source fills) · cannot_tell · no_verdict."""
    v = verdict or {}
    if v.get("faithful") == "no" or v.get("cited") == "no" or v.get("gap_reason") == "unsound":
        return "no"
    if gap:
        return {"sound": "yes", "no_verdict": "no_verdict"}.get(v.get("gap_reason"), "cannot_tell")
    if v.get("faithful") == "yes" and v.get("cited") == "yes":
        return "yes"
    if "no_verdict" in (v.get("faithful"), v.get("cited")):
        return "no_verdict"
    return "cannot_tell"


def marks_and_flags(fields: list[dict], verdicts: dict) -> tuple[dict, list[dict]]:
    """Per field: the mark, the failure mode and the judge's one line; and one flag per "no" (Loupe adds them to the rules' flags)."""
    marks, flags = {}, []
    for spec in fields:
        f = spec["field"]; v = verdicts.get(f) or {}
        m = mark(v, spec["gap"])
        fm = v.get("failure_mode") if m == "no" else None
        if m == "no" and not fm:
            fm = "gap_but_source_has_it" if spec["gap"] else ("wrong_source_cited" if v.get("faithful") == "yes" else "unsupported_value")
        marks[f] = {"mark": m, "failure_mode": fm, "faithful": v.get("faithful"), "cited": v.get("cited"), "gap_reason": v.get("gap_reason"),
                    "why": str(v.get("why") or "")[:300], **({"photo": True, "judge_said": v.get("judge_said")} if "judge_said" in v else {})}
        if m == "no":
            flags.append({"code": "judge_" + fm, "field": f, "by": "judge",
                          "fr": f"« {f} » : le juge ne le trouve pas dans ses sources ({FAILURE_MODES_FR.get(fm, fm)})",
                          "en": f"'{f}': the judge does not find it in its sources ({FAILURE_MODES.get(fm, fm)})"})
    return marks, flags
