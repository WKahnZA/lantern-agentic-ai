"""
Workbench text in two languages (FR default, EN). UI chrome only: the museum's records stay in their original
language. Also the human labels for status codes, rights hints, record fields, proposal fields, events and roles.
No framework imports — testable on its own.
"""
from __future__ import annotations
import re
from datetime import datetime

DEFAULT = "fr"
LANGS = ("fr", "en")

import json as _json, os as _os
with open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "i18n_strings.json"), encoding="utf-8") as _f:
    _DATA = _json.load(_f)
S = _DATA["S"]            # every text the Workbench shows, by key, in French and English: i18n_strings.json

LABELS = _DATA["LABELS"]  # the labels of coded values (statuses, rights, fields), by kind: i18n_strings.json

# which record field a proposal field would replace (None = new information)
PROPOSAL_TO_RECORD = {"title_display": "title", "author_display": "author", "date_normalised": "date",
                      "technique": "technique", "dimensions": "dimensions", "period": "period", "school": "school",
                      "subject": "subject", "inscription": "inscription",                       # every record field
                      "description": "description", "keywords": None}
RECORD_FIELDS = list(LABELS["field"].keys())

MONTHS = {"fr": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
          "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sept", "Oct", "Nov", "Dec"]}


def norm_lang(code: str | None) -> str:
    code = (code or "").lower()[:2]
    return code if code in LANGS else DEFAULT


# a whole number of 1,000 or more given to a sentence is written with its separator - 50,000 in English, 50 000 in French (a narrow
# no-break space, as the loan totals). Years, numbers that name a thing and row positions stay as they are.
_NOT_COUNTS = frozenset({"a", "b", "y", "id", "no", "ref", "seq", "p", "t", "ts", "v", "version", "at", "when", "since", "until", "date", "due"})


def num(value, lang: str) -> str:
    s = f"{value:,}"
    return s.replace(",", "\u202f") if norm_lang(lang) == "fr" else s


def t(lang: str, key: str, **kw) -> str:
    entry = S.get(key)
    if not entry:
        return key
    text = entry.get(lang) or entry.get(DEFAULT) or key
    if not kw:
        return text
    kw = {k: (num(v, lang) if type(v) is int and abs(v) >= 1000 and k not in _NOT_COUNTS else v) for k, v in kw.items()}
    return text.format(**kw)


def humanize(code) -> str:
    return str(code).replace("_", " ").strip().capitalize()


def label(kind: str, code, lang: str) -> str:
    if code is None or code == "":
        return "—"
    entry = LABELS.get(kind, {}).get(str(code))
    if not entry and "." in kind:   # a variant group (lictier.decided) falls back to its base group for the codes it does not change
        entry = LABELS.get(kind.split(".")[0], {}).get(str(code))
    if entry:
        return entry.get(lang) or entry.get(DEFAULT)
    return humanize(code)


def fmt_ts(ts, lang: str, seconds: bool = False) -> str:
    """ISO timestamp → '23 sept. 2026, 12:05 UTC' / ' UTC' ('12:05:09 UTC' with seconds - the board's moment). Unparseable → as is."""
    if not ts:
        return ""
    try:
        s = str(ts).replace("Z", "+00:00")
        d = datetime.fromisoformat(s)
        m = MONTHS[lang if lang in MONTHS else DEFAULT][d.month - 1]
        return f"{d.day} {m} {d.year}, {d:%H:%M:%S} UTC" if seconds else f"{d.day} {m} {d.year}, {d:%H:%M} UTC"
    except Exception:
        return str(ts)


def sep(value) -> str:
    """Joconde packs several values into one field with ';' — show them as ' · '."""
    if value is None:
        return ""
    return " · ".join(p.strip() for p in str(value).split(";") if p.strip())


# the assistants' display names in both languages (the event stores the French form the agent wrote)
AGENT_NAMES = {
    "folio":  {"fr": "Folio — assistant de catalogage", "en": "Folio — cataloguing assistant"},
    "loupe":  {"fr": "Loupe — assistant de contrôle", "en": "Loupe — checking assistant"},
    "trace":  {"fr": "Trace — assistant de provenance", "en": "Trace — provenance assistant"},
    "cachet": {"fr": "Cachet — assistant droits et licences", "en": "Cachet — rights and licences assistant"},
    "echo":   {"fr": "Écho — guide des visiteurs", "en": "Echo — visitor guide"},
    "loader": {"fr": "chargement initial", "en": "initial load"},
}


def actor_name(actor, lang: str = "fr") -> str:
    """Events carry the actor as {'type','id','display'} (or a plain string in older data) — show the display name only,
    in the reader's language for the assistants and the loader."""
    if actor is None:
        return ""
    lang = norm_lang(lang)
    if isinstance(actor, dict):
        aid = str(actor.get("id") or "").lower()
        if aid in AGENT_NAMES:
            return AGENT_NAMES[aid][lang]
        return _no_script_names(str(actor.get("display") or actor.get("id") or actor.get("type") or ""))
    if str(actor).lower() in AGENT_NAMES:
        return AGENT_NAMES[str(actor).lower()][lang]
    return _no_script_names(str(actor))


def _no_script_names(text: str) -> str:
    """'Dataset loader (load_events.py)' → 'Dataset loader': staff never see a script name (translate, don't tour)."""
    return re.sub(r"\s*\([^()]*\.(?:py|ps1|sh)\)", "", text).strip()


def actor_kind(actor) -> str:
    return (actor.get("type") or "") if isinstance(actor, dict) else ("agent" if str(actor).startswith("agent") else "system")


def as_text(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, (list, tuple)):
        return " · ".join(str(v) for v in value)
    if isinstance(value, dict):
        return ", ".join(f"{k}: {v}" for k, v in value.items())
    return str(value)


def initials(name: str | None) -> str:
    parts = [p for p in str(name or "?").replace("-", " ").split() if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


def conf_class(c) -> str:
    try:
        c = float(c or 0)
    except (TypeError, ValueError):
        c = 0.0
    return "high" if c >= 0.9 else "mid" if c >= 0.7 else "low"


FLAG_PHRASES_FR_EN = [
    ("date impossible ou incohérente avec les dates de vie de l'auteur", "date impossible or inconsistent with the author's dates"),
    ("date indiquée", "date given"), ("auteur né en", "author born in"), ("auteur mort en", "author died in"), ("auteur décédé en", "author died in"),
    ("dimensions multiples à préciser", "several sets of dimensions to clarify"),
    ("probablement feuille et montage/cadre, sans libellé distinct", "probably the sheet and the mount/frame, without separate labels"),
    ("doublon probable", "probable duplicate"), ("titre générique", "generic title"), ("photographie nécessaire", "photograph needed"),
    ("champ manquant", "missing field"), ("date absente", "date missing"), ("auteur absent", "author missing"),
]
FLAG_CODES = {
    "date_before_author_birth": {"fr": "date antérieure à la naissance de l'auteur", "en": "date before the author's birth"},
    "date_after_author_death": {"fr": "date postérieure au décès de l'auteur", "en": "date after the author's death"},
    "date_inconsistent": {"fr": "date incohérente", "en": "date inconsistent"},
    "probable_duplicate": {"fr": "doublon probable", "en": "probable duplicate"},
    "generic_title": {"fr": "titre générique", "en": "generic title"},
    "missing_field": {"fr": "champ manquant", "en": "missing field"},
    "dimensions_ambiguous": {"fr": "dimensions à préciser", "en": "dimensions to clarify"},
    "photograph_needed": {"fr": "photographie nécessaire", "en": "photograph needed"},
    "other": {"fr": "signalement", "en": "flag"},
}


def flag_text(flag, lang: str) -> dict:
    """A data-quality flag as the reader's language: {'code', 'text', 'translated', 'label'}. flags carry both languages;
    strings are matched against the phrase table — if a French word survives, the text is shown with a French marker."""
    lang = norm_lang(lang)
    if isinstance(flag, dict):
        code = str(flag.get("code") or "other")
        text = flag.get(lang) or flag.get("fr") or flag.get("en") or ""
        return {"code": code, "text": text, "translated": True, "label": FLAG_CODES.get(code, FLAG_CODES["other"])[lang]}
    text = str(flag or "")
    if lang == "fr":
        return {"code": "", "text": text, "translated": True, "label": ""}
    out = text
    for fr, en in FLAG_PHRASES_FR_EN:
        out = out.replace(fr, en)
    french_left = any(w in f" {out.lower()} " for w in (" ou ", " avec ", " les ", " des ", " du ", " sans ", " probablement ", " incohérent", " nécessaire", " manquant"))
    return {"code": "", "text": out, "translated": not french_left, "label": ""}


def why_text(spec, lang: str) -> str:
    if not isinstance(spec, dict):
        return ""
    if norm_lang(lang) != "fr" and spec.get("rationale_en"):
        return str(spec.get("rationale_en"))
    return str(spec.get("rationale") or "")


def tool_text(u: dict, lang: str = "fr") -> dict:
    """one lookup Folio made, in the reader's language: {text, by_model, tool}."""
    if not isinstance(u, dict):
        return {"text": str(u), "by_model": False, "tool": None}
    text = u.get(lang) or u.get("en") or u.get("fr") or f"{u.get('tool')}({u.get('query')})"
    return {"text": text, "by_model": u.get("by") == "model", "by_person": u.get("by") == "person", "tool": u.get("tool"), "candidates": u.get("candidates") or []}   # the national records a person may choose from


def box_text(field: str, spec) -> str:
    """what a review box shows for a proposed field (the object page and the edit page): the proposed value as text, keywords separated by
    commas. A declared gap, an empty value or a placeholder with no letter or digit (« — ») is an EMPTY box: a box's text becomes the
    record's value when it is validated, so it never holds « — »."""
    val = spec.get("value") if isinstance(spec, dict) else spec
    if val is None or (isinstance(spec, dict) and spec.get("gap") and val in ("", [])):
        return ""
    if isinstance(val, (list, tuple)):
        parts = [str(v).strip() for v in val if re.search(r"[^\W_]", str(v))]
        return (", " if field == "keywords" else " ; ").join(parts)
    text = as_text(val) if isinstance(val, dict) else str(val)
    if not re.search(r"[^\W_]", text):
        return ""
    return text.replace(" · ", ", ").replace(" ; ", ", ") if field == "keywords" else text


def proposal_rows(record: dict, proposal: dict, lang: str = "fr") -> list[dict]:
    """One row per proposed field: current value beside the proposed one (the curator's diff); the rationale in the reader's
    language when the assistant wrote one, otherwise as written."""
    rows = []
    for f, v in (proposal or {}).items():
        if isinstance(v, dict):
            val, conf, why = v.get("value"), v.get("confidence"), why_text(v, lang)
        else:
            val, conf, why = v, None, None
        cur_key = PROPOSAL_TO_RECORD.get(f)
        cur = (record or {}).get(cur_key) if cur_key else None
        row = {"field": f, "current": cur, "proposed": as_text(val), "confidence": conf, "why": why,
               "same": bool(cur) and str(cur).strip() == str(val).strip() if val is not None else False,
               "box": box_text(f, v)}                                         # what its review box shows - empty for a gap
        if isinstance(v, dict) and v.get("gap") and val in (None, "", []):          # a declared gap - shown as such
            row["gap"] = True
            row["why"] = v.get(f"gap_{lang}") or v.get("gap_en") or v.get("gap_fr") or why
        if isinstance(v, dict) and isinstance(v.get("citation"), dict):              # a value from the national catalogue
            c = v["citation"]; row["citation"] = {"ref": c.get("ref"), "url": c.get("url"), "holder": c.get("holder"), "chosen_by": c.get("chosen_by")}   # who chose the record, when a person did
        if isinstance(v, dict) and lang == "en" and v.get("value_en") not in (None, "", []):   # the English rendering for the reader
            row["proposed_en"] = as_text(v.get("value_en"))
        if isinstance(v, dict) and isinstance(v.get("authority"), dict):      # the authority Folio linked
            a = v["authority"]
            dates = f" ({a.get('born') or '?'}–{a.get('died') or '?'})" if (a.get("born") or a.get("died")) else ""
            row["authority"] = {"preferred": a.get("preferred"), "dates": dates, "id": a.get("id"), "count": a.get("object_count"),
                                "identifiers": a.get("identifiers") or {}}
        if isinstance(v, dict) and isinstance(v.get("range"), dict):          # the normalised date range
            r = v["range"]; row["range"] = r.get("display_en" if lang == "en" else "display_fr")
        if isinstance(v, dict) and v.get("read_from") == "photograph" and val not in (None, "", []):   # read on the photograph - said so, to confirm
            place = "place_en" if lang == "en" else "place_fr"
            row["read"] = {"none": bool(v.get("none_seen")),
                           "uncertain": [{"text": str(r.get("text") or ""), "place": str(r.get(place) or r.get("place_fr") or "")}
                                         for r in v.get("readings") or [] if isinstance(r, dict) and not r.get("certain")]}
        rows.append(row)
    return rows


# Cachet's French sentences map back to licence codes (events written before cachet carry text only)
LICENCE_FR_TO_CODE = {
    "Licence Ouverte 2.0 (notice) - publiable après validation": "TEXT_PUBLISHABLE",
    "fictif - publiable après validation": "TEXT_PUBLISHABLE",
    "non publiable tant que les droits ne sont pas établis": "TEXT_BLOCKED",
    "image bloquée jusqu'au consentement de la personne représentée": "MEDIA_BLOCKED_CONSENT",
    "image bloquée": "MEDIA_BLOCKED",
    "photographie d'un tiers sous droits : image non publiable sans licence du photographe (notice publiable)": "MEDIA_THIRD_PARTY",
    "droits de la photographie à établir séparément (photographe / agence) - image publiable seulement avec cette licence": "MEDIA_SEPARATE",
}
BASIS_BOOL = {"fr": ("oui", "non"), "en": ("yes", "no")}


def rights_texts(rd: dict | None, lang: str) -> dict:
    """The rights decision as the reader's language: note, record-text licence, photograph licence, and the basis as labelled
    pairs. French is the museum's working language and is stored in the event; English comes from the event when Cachet
    wrote it and from the rule/licence tables otherwise — an English judge never sees French here."""
    rd = rd or {}
    lang = norm_lang(lang)
    if lang == "fr":
        note = rd.get("note") or label("rule", rd.get("rule"), lang)
    else:
        note = rd.get("note_en") or (label("rule", rd.get("rule"), lang) if rd.get("rule") in LABELS["rule"] else rd.get("note") or "")

    def lic(code_key, text_key):
        code = rd.get(code_key) or LICENCE_FR_TO_CODE.get((rd.get(text_key) or "").strip())
        if code in LABELS["licence"]:
            return label("licence", code, lang)
        return rd.get(text_key) or "—"

    yes, no = BASIS_BOOL[lang]
    raw = rd.get("basis") if isinstance(rd.get("basis"), dict) else {}
    basis = []
    for k, v in raw.items():
        if v is None or v == "":
            continue
        if isinstance(v, bool):
            v = yes if v else no
        if k == "placed_at":                    # where the work is, and whose it is
            v = f"{v} — {t(lang, 'rights.placed.held' if raw.get('deposit') else 'rights.placed.own')}"
        basis.append((label("basis", k, lang) if k in LABELS["basis"] else humanize(k), v))
    # the loan line - what a loan of this work needs, from the decision's own basis (the rule's reading, not a copy of it)
    if raw.get("loan_prohibited"):
        loan = t(lang, "rights.loan.banned")
    elif raw.get("deposit"):
        loan = t(lang, "rights.loan.deposit") + (f"{' ; ' if lang == 'fr' else '; '}{t(lang, 'rights.loan.recall')}" if raw.get("placed_at") else "")
    elif raw.get("placed_at"):
        loan = t(lang, "rights.loan.placed")
    else:
        loan = None
    return {"note": note, "text": lic("metadata_licence_code", "metadata_licence"), "media": lic("media_licence_code", "media_licence"), "basis": basis, "loan": loan}


# the Import page: the museum's own export, a dry run first, then the confirmed load
S.update({
    "nav.import":          {"fr": "⇪ Importer des notices", "en": "⇪ Import records"},
    "tag.no_photo":        {"fr": "en attente d'une photographie", "en": "waiting for a photograph"},
    "imp.title":           {"fr": "Importer des notices", "en": "Import records"},
    "imp.eyebrow":         {"fr": "Import par lots", "en": "Bulk import"},
    "imp.lead":            {"fr": "Les notices exportées de votre système de gestion des collections, avec ou sans photographies. Un essai à blanc d'abord : rien n'est écrit avant que vous ayez lu son rapport et confirmé.",
                            "en": "Records exported from your collection management system, with or without photographs. A dry run comes first: nothing is written until you have read its report and confirmed."},
    "imp.batch":           {"fr": "Lot {name}", "en": "Batch {name}"},
    "imp.files":           {"fr": "Les fichiers", "en": "The files"},
    "imp.export":          {"fr": "Notices exportées (fichier CSV)", "en": "Exported records (CSV file)"},
    "imp.export.help":     {"fr": "Séparateur « ; », « , » ou tabulation ; UTF-8 ou Windows-1252. La première ligne porte les noms des colonnes.",
                            "en": "Separator ';', ',' or tab; UTF-8 or Windows-1252. The first line holds the column names."},
    "imp.photos":          {"fr": "Photographies (zip, facultatif)", "en": "Photographs (zip, optional)"},
    "imp.photos.help":     {"fr": "Chaque fichier porte le numéro d'inventaire : « 2019.3.1.jpg », puis « 2019.3.1_2.jpg » pour une deuxième vue. JPEG ou PNG.",
                            "en": "Each file is named by the inventory number: '2019.3.1.jpg', then '2019.3.1_2.jpg' for a second view. JPEG or PNG."},
    "imp.mapping":         {"fr": "Correspondance des colonnes (JSON, facultatif)", "en": "Column mapping (JSON, optional)"},
    "imp.mapping.help":    {"fr": "Sans fichier : la correspondance Joconde (les colonnes de l'export en données ouvertes de Joconde et leurs anciens codes).",
                            "en": "Without a file: the Joconde mapping (the columns of the Joconde open data export and their older codes)."},
    "imp.limits":          {"fr": "Sur cette page : {rows} notices au plus, un fichier CSV de {csv} Mo, un zip de {zip} Mo, {photo} Mo par photographie. Un lot plus grand passe par l'import en arrière-plan : le même import, lancé par l'équipe informatique du musée (les exploitants de la plateforme) sur des fichiers déposés dans le stockage d'entrée privé du musée, jusqu'à {x} notices par passage, une fois que vous avez lu l'essai à blanc.",
                            "en": "On this page: {rows} records at most, a CSV file of {csv} MB, a zip of {zip} MB, {photo} MB per photograph. A larger batch goes through the background import: the same import, run by the museum's IT team (the platform's operators) on files placed in the museum's private intake storage, up to {x} records a run, once you have read the dry run."},
    "imp.store.local":     {"fr": "Dans cette démonstration, l'import en arrière-plan et le stockage d'entrée privé ne sont pas mis en place : les fichiers restent sur ce serveur jusqu'à son redémarrage.",
                            "en": "In this demonstration, the background import and the private intake storage are not set up: the files stay on this server until it restarts."},
    "imp.store.container": {"fr": "Les fichiers sont gardés dans le stockage d'entrée privé du musée, puis supprimés automatiquement.",
                            "en": "The files are kept in the museum's private intake storage, then deleted automatically."},
    "imp.photo.rights":    {"fr": "Les droits des photographies", "en": "The photographs' rights"},
    "imp.photo.rights.help": {"fr": "Pour toutes les photographies du lot ; quand l'export a une colonne des droits, c'est elle qui s'applique.",
                              "en": "For every photograph in the batch; where the export has a rights column, that column applies."},
    "imp.how":             {"fr": "Ce que fait l'import", "en": "What the import does"},
    "imp.how.dates":       {"fr": "Les dates sont lues telles qu'écrites : l'année, « vers », un intervalle, un siècle, une partie de siècle, avant ou après. Un doute ou deux dates : gardées en texte, jamais devinées.",
                            "en": "Dates are read as written: the year, 'about', a range, a century, part of a century, before or after. A doubt or two dates: kept as text, never guessed."},
    "imp.how.events":      {"fr": "Chaque objet est enregistré comme avec « Nouvel objet » : contrôle du contenu, photographies, rien de publié. Relancer un lot n'écrit rien deux fois.",
                            "en": "Each object is registered as with 'New object': the content check, the photographs, nothing published. Running a batch again writes nothing twice."},
    "imp.submit":          {"fr": "Lancer l'essai à blanc", "en": "Run the dry run"},
    "imp.writes":          {"fr": "L'essai à blanc n'écrit rien dans les collections.", "en": "The dry run writes nothing to the collection."},
    "imp.recent":          {"fr": "Vos lots récents", "en": "Your recent batches"},
    "imp.none":            {"fr": "Aucun lot pour l'instant.", "en": "No batch yet."},
    "imp.report":          {"fr": "Rapport de l'essai à blanc", "en": "Dry-run report"},
    "imp.k.rows":          {"fr": "lignes lues", "en": "rows read"},
    "imp.k.ok":            {"fr": "à charger", "en": "to load"},
    "imp.k.refused":       {"fr": "refusées", "en": "refused"},
    "imp.k.photos":        {"fr": "photographies rattachées", "en": "photographs matched"},
    "imp.k.dates":         {"fr": "dates comprises", "en": "dates understood"},
    "imp.k.detail":        {"fr": "{nophoto} objets sans photographie ; {unmatched} fichiers sans notice, {types} d'un type refusé, {big} trop lourds ; {text} dates gardées en texte ; {resume} objets à compléter.",
                            "en": "{nophoto} objects without a photograph; {unmatched} files matching no row, {types} of a refused type, {big} too large; {text} dates kept as text; {resume} objects to complete."},
    "imp.titles":          {"fr": "Titres : {named} nommés, {untitled} « sans titre », {empty} vides.", "en": "Titles: {named} named, {untitled} 'untitled', {empty} empty."},
    "imp.makers":          {"fr": "Auteurs :", "en": "Makers:"},
    "imp.q.known":         {"fr": "nommé", "en": "named"},
    "imp.q.anonymous":     {"fr": "anonyme", "en": "anonymous"},
    "imp.q.attributed":    {"fr": "attribué", "en": "attributed"},
    "imp.q.workshop":      {"fr": "atelier", "en": "workshop"},
    "imp.q.after":         {"fr": "d'après", "en": "after"},
    "imp.q.school":        {"fr": "école", "en": "school"},
    "imp.q.circle":        {"fr": "entourage", "en": "circle"},
    "imp.q.follower":      {"fr": "suiveur", "en": "follower"},
    "imp.q.manner":        {"fr": "manière de", "en": "manner of"},
    "imp.q.none":          {"fr": "non renseigné", "en": "not given"},
    "imp.mapping.found":   {"fr": "Correspondance « {name} » : {n} champs reconnus.", "en": "Mapping '{name}': {n} fields recognised."},
    "imp.mapping.ignored": {"fr": "Colonnes ignorées : {cols}.", "en": "Columns ignored: {cols}."},
    "imp.report.csv":      {"fr": "Le rapport ligne à ligne (CSV)", "en": "The row-by-row report (CSV)"},
    "imp.personal":        {"fr": "Données personnelles possibles", "en": "Possible personal data"},
    "imp.personal.help":   {"fr": "ces colonnes contiennent des adresses électroniques ou des numéros de téléphone. Elles ne sont chargées que si la correspondance les reprend ; vérifiez avant de confirmer.",
                            "en": "these columns hold e-mail addresses or phone numbers. They are loaded only if the mapping takes them; check before you confirm."},
    "imp.personal.email":  {"fr": "adresses électroniques", "en": "e-mail addresses"},
    "imp.personal.phone":  {"fr": "numéros de téléphone", "en": "phone numbers"},
    "imp.personal.mapped": {"fr": "la correspondance la reprend", "en": "the mapping takes it"},
    "imp.refused.head":    {"fr": "Lignes refusées", "en": "Refused rows"},
    "imp.sample":          {"fr": "Les premières notices à charger", "en": "The first records to load"},
    "imp.col.line":        {"fr": "Ligne", "en": "Line"},
    "imp.col.inventory":   {"fr": "Inventaire", "en": "Inventory"},
    "imp.col.reason":      {"fr": "Motif", "en": "Reason"},
    "imp.col.detail":      {"fr": "Détail", "en": "Detail"},
    "imp.col.title":       {"fr": "Titre", "en": "Title"},
    "imp.col.maker":       {"fr": "Auteur", "en": "Maker"},
    "imp.col.date":        {"fr": "Datation", "en": "Date"},
    "imp.col.photos":      {"fr": "Photographies", "en": "Photographs"},
    "imp.reason.no_inventory":      {"fr": "pas de numéro d'inventaire", "en": "no inventory number"},
    "imp.reason.duplicate_in_file": {"fr": "en double dans le fichier", "en": "duplicate in the file"},
    "imp.reason.already_in":        {"fr": "déjà dans les collections", "en": "already in the collection"},
    "imp.reason.unreadable":        {"fr": "ligne illisible", "en": "unreadable line"},
    "imp.load":            {"fr": "Le chargement", "en": "The load"},
    "imp.plan":            {"fr": "À {pace} objets par seconde au plus, le chargement prend au moins {time}. Les propositions des assistants sont demandées ensuite, au rythme du budget : {cost} $ estimés pour ces {n} notices, au coût mesuré de {per} $ par notice.",
                            "en": "At {pace} objects a second at most, the load takes at least {time}. The assistants' proposals are asked for afterwards, at the budget's pace: an estimated ${cost} for these {n} records, at the measured cost of ${per} a record."},
    "imp.confirm":         {"fr": "Charger {n} notices", "en": "Load {n} records"},
    "imp.confirm.help":    {"fr": "Le chargement porte votre nom ; rien n'est publié.", "en": "The load carries your name; nothing is published."},
    "imp.too_many":        {"fr": "Ce lot a {n} notices à charger : cette page en prend {max} au plus. Demandez à l'équipe informatique du musée de le passer en import en arrière-plan.",
                            "en": "This batch has {n} records to load: this page takes {max} at most. Ask the museum's IT team to run it as a background import."},
    "imp.running":         {"fr": "Chargement en cours : {done} sur {total}.", "en": "Loading: {done} of {total}."},
    "imp.done":            {"fr": "Chargé : {loaded} nouveaux, {completed} complétés, {unchanged} déjà complets, {errors} erreurs ; {already} déjà dans les collections.",
                            "en": "Loaded: {loaded} new, {completed} completed, {unchanged} already complete, {errors} errors; {already} already in the collection."},
    "imp.done.flagged":    {"fr": "{n} objets signalés par le contrôle du contenu attendent un conservateur.", "en": "{n} objects flagged by the content check wait for a curator."},
    "imp.speed":           {"fr": "Mesuré : {ops} objets par seconde ({secs} s en tout).", "en": "Measured: {ops} objects a second ({secs} s in all)."},
    "imp.load.csv":        {"fr": "Le résultat objet par objet (CSV)", "en": "The result, object by object (CSV)"},
    "imp.prop.title":      {"fr": "Les propositions des assistants", "en": "The assistants' proposals"},
    "imp.prop.help":       {"fr": "Les objets chargés en nombre attendent leurs propositions. Elles sont demandées par petits paquets ({backlog} en attente au plus, {budget} $ par jour), pour que la demande d'un conservateur passe toujours en premier.",
                            "en": "Objects loaded in bulk wait for their proposals. They are asked for in small lots ({backlog} waiting at most, ${budget} a day), so a curator's own request always comes first."},
    "imp.prop.button":     {"fr": "Demander les suivantes", "en": "Ask for the next ones"},
    "imp.prop.done":       {"fr": "{queued} demandées ; {left} attendent encore ; aujourd'hui {today} ({spent} $ sur {budget} $).",
                            "en": "{queued} asked for; {left} still waiting; today {today} (${spent} of ${budget})."},
    "imp.back":            {"fr": "← Importer d'autres notices", "en": "← Import more records"},
    "imp.err.no_file":     {"fr": "Choisissez l'export (CSV).", "en": "Choose the export (CSV)."},
    "imp.err.csv_type":    {"fr": "L'export doit être un fichier .csv ou .txt.", "en": "The export must be a .csv or .txt file."},
    "imp.err.csv_size":    {"fr": "L'export dépasse {mb} Mo : demandez à l'équipe informatique du musée de le passer en import en arrière-plan.", "en": "The export is over {mb} MB: ask the museum's IT team to run it as a background import."},
    "imp.err.zip_type":    {"fr": "Les photographies doivent être dans un fichier .zip.", "en": "The photographs must be in a .zip file."},
    "imp.err.zip_size":    {"fr": "Le zip dépasse {mb} Mo : demandez à l'équipe informatique du musée de le passer en import en arrière-plan.", "en": "The zip is over {mb} MB: ask the museum's IT team to run it as a background import."},
    "imp.err.zip_bad":     {"fr": "Le zip ne s'ouvre pas.", "en": "The zip cannot be opened."},
    "imp.err.mapping":     {"fr": "La correspondance est refusée : {why}", "en": "The mapping is refused: {why}"},
    "imp.err.export":      {"fr": "L'export est refusé : {why}", "en": "The export is refused: {why}"},
    "imp.err.confirm":     {"fr": "Le nombre confirmé ne correspond plus au rapport : relisez-le.", "en": "The number confirmed no longer matches the report: read it again."},
    "imp.err.running":     {"fr": "Ce lot est déjà en cours de chargement.", "en": "This batch is already loading."},
    "imp.err.load":        {"fr": "Le chargement s'est arrêté : {why}. Relancez-le : ce qui est fait reste fait.", "en": "The load stopped: {why}. Start it again: what is done stays done."},
})

# ----------------------------------------------------------------------------- the signed agreement - the PDF, its link, or both
# Written to the wording standard of: British English; French typography - a no-break space (\u00a0) before:!? and inside « ».
S.update({
    "agreement.upload":        {"fr": "Convention signée (PDF, 20\u00a0Mo au plus)", "en": "Signed agreement (PDF, 20 MB at most)"},
    "agreement.hint":          {"fr": "Déposez le PDF signé, donnez son lien, ou les deux. Un nouveau dépôt devient la version suivante\u00a0; les précédentes restent.",
                                "en": "Upload the signed PDF, give its link, or both. A new upload becomes the next version; the earlier ones stay."},
    "agreement.current":       {"fr": "Au dossier\u00a0: le PDF, version {n}. Sans nouveau dépôt, il reste la convention de référence.",
                                "en": "On record: the PDF, version {n}. Without a new upload, it remains the agreement of record."},
    "agreement.file":          {"fr": "Convention signée (PDF, {size}) — déposée par {who} le {when}", "en": "Signed agreement (PDF, {size}) — uploaded by {who} on {when}"},
    "agreement.version":       {"fr": "version {n}", "en": "version {n}"},
    "agreement.earlier":       {"fr": "Versions précédentes ({n})", "en": "Earlier versions ({n})"},
    "agreement.sha":           {"fr": "Empreinte SHA-256 enregistrée au dépôt\u00a0: {sha}", "en": "SHA-256 fingerprint recorded at upload: {sha}"},
    "agreement.state.changed": {"fr": "Le fichier stocké ne correspond plus à son empreinte\u00a0: il n'est plus servi. Prévenez l'équipe informatique du musée.",
                                "en": "The stored file no longer matches its fingerprint: it is no longer served. Tell the museum's IT team."},
    "agreement.state.missing": {"fr": "Le fichier n'est plus dans le stockage\u00a0: l'équipe informatique du musée peut en restaurer une version.",
                                "en": "The file is no longer in storage: the museum's IT team can restore a version."},
    "agreement.err.none":      {"fr": "Ajoutez la convention signée\u00a0: déposez son PDF, ou donnez son lien.", "en": "Add the signed agreement: upload its PDF, or give its link."},
    "agreement.err.type":      {"fr": "Ce fichier n'est pas un PDF. Déposez la convention signée en PDF.", "en": "This file is not a PDF. Upload the signed agreement as a PDF."},
    "agreement.err.size":      {"fr": "Le fichier dépasse 20\u00a0Mo. Déposez un PDF plus léger, ou donnez le lien de la convention.",
                                "en": "The file is over 20 MB. Upload a smaller PDF, or give the agreement's link."},
    "agreement.err.empty":     {"fr": "Le fichier est vide.", "en": "The file is empty."},
    "agreement.err.store":     {"fr": "Le PDF n'a pas pu être enregistré, donc rien n'a été inscrit. Réessayez dans un instant.",
                                "en": "The PDF could not be stored, so nothing was recorded. Try again in a moment."},
    "agreement.err.changed":   {"fr": "Ce fichier ne correspond plus à l'empreinte enregistrée lors du dépôt\u00a0: il n'est pas servi comme convention signée.",
                                "en": "This file no longer matches the fingerprint recorded when it was uploaded, so it is not served as the signed agreement."},
    "agreement.err.missing":   {"fr": "Ce fichier n'est plus dans le stockage. L'équipe informatique du musée peut en restaurer une version.",
                                "en": "This file is no longer in storage. The museum's IT team can restore a version."},
})


# ---- v5.42.1 BEGIN (21 Oct 2026, unit 52) - Trace v1.0 on the object page: what the model read (each link with its quote), the names
# to confirm, the leads followed and where to look next (suggestions, never links); the reasons the rules alone read a chain
S.update({
    "trm.title": {"fr": "Lecture par le modèle", "en": "Read by the model"},
    "trm.by.agent": {"fr": "par l'agent {n} de Foundry", "en": "by the Foundry agent {n}"},
    "trm.by.model": {"fr": "par le modèle {m}", "en": "by the model {m}"},
    "trm.intro": {"fr": "Le modèle lit les textes et propose\u00a0; un maillon n'est gardé que si sa citation figure mot pour mot dans sa source. Les règles décident du degré\u00a0; une personne signe.", "en": "The model reads the texts and proposes; a link is kept only if its quote is word for word in its source. The rules decide the grade; a person signs."},
    "trm.reads": {"fr": "précise le maillon {n}", "en": "clarifies link {n}"},
    "trm.fromlead": {"fr": "trouvé en suivant la piste «\u00a0{n}\u00a0»", "en": "found by following the lead “{n}”"},
    "trm.none": {"fr": "Aucun maillon proposé n'a été gardé.", "en": "No proposed link was kept."},
    "trm.dropped": {"fr": "{n} proposition(s) écartée(s)\u00a0: leur texte ne les contient pas.", "en": "{n} proposal(s) dropped: their text does not hold them."},
    "trm.weaker": {"fr": "Avec les maillons trouvés en suivant les pistes, le degré est plus faible\u00a0: {a} → {b}.", "en": "With the links found by following leads, the grade is weaker: {a} → {b}."},
    "trm.names": {"fr": "Noms à confirmer — une même personne ou maison écrite de plusieurs façons", "en": "Names to confirm — one person or firm written several ways"},
    "trm.names.badge": {"fr": "à confirmer", "en": "to confirm"},
    "trm.leads": {"fr": "Pistes suivies — chaque recherche est enregistrée", "en": "Leads followed — every search is logged"},
    "trm.lead.found": {"fr": "une notice de cet objet trouvée et lue", "en": "a record of this object found and read"},
    "trm.lead.known": {"fr": "une notice déjà lue retrouvée", "en": "a record already read, found again"},
    "trm.lead.nothing": {"fr": "les sources ont répondu\u00a0; aucune notice de cet objet sous ce nom", "en": "the sources answered; no record of this object under that name"},
    "trm.lead.partial": {"fr": "une source ajoutée n'a pas répondu cette fois", "en": "an added source did not answer this time"},
    "trm.lead.deferred": {"fr": "une source n'a pas répondu — non consultée cette fois\u00a0; la recherche est relancée", "en": "a source did not answer — not consulted this time; the research is retried"},
    "trm.lead.time": {"fr": "pas cherchée — le temps prévu était écoulé", "en": "not searched — the time allowed had run out"},
    "trm.lead.bymodel": {"fr": "demandée par le modèle", "en": "asked by the model"},
    "trm.lead.query": {"fr": "recherche", "en": "search"},
    "trm.next": {"fr": "Où chercher ensuite", "en": "Where to look next"},
    "trm.next.badge": {"fr": "suggestions — pas des maillons", "en": "suggestions — not links"},
    "trm.next.search": {"fr": "chercher", "en": "search for"},
    "trm.next.gap": {"fr": "pour la lacune {a} → {b}", "en": "for the gap {a} → {b}"},
    "trm.next.flag": {"fr": "pour le signalement «\u00a0{w}\u00a0»", "en": "for the flag “{w}”"},
    "trm.fallback": {"fr": "Lu par les règles seules", "en": "Read by the rules alone"},
    "trm.kind.recovered_works": {"fr": "Archives des œuvres récupérées (base Rose-Valland, dossiers MNR)", "en": "Recovered-works records (the Rose-Valland base, the MNR files)"},
    "trm.kind.err_database": {"fr": "La base du Jeu de Paume (ERR)", "en": "The Jeu de Paume (ERR) database"},
    "trm.kind.lost_art": {"fr": "La base Lost Art (Centre allemand des biens culturels perdus)", "en": "The Lost Art database (German Lost Art Foundation)"},
    "trm.kind.auction_catalogue": {"fr": "Catalogues de ventes aux enchères et leurs exemplaires annotés", "en": "Auction sale catalogues and their annotated copies"},
    "trm.kind.dealer_archive": {"fr": "Livres de stock et archives de marchands", "en": "Dealers' stock books and archives"},
    "trm.kind.catalogue_raisonne": {"fr": "Le catalogue raisonné de l'artiste", "en": "The artist's catalogue raisonné"},
    "trm.kind.exhibition_catalogue": {"fr": "Catalogues d'exposition et registres de prêts", "en": "Exhibition catalogues and loan records"},
    "trm.kind.museum_archive": {"fr": "Les dossiers du musée", "en": "The museum's own files"},
    "trm.kind.national_archives": {"fr": "Archives nationales (dossiers de restitution, de dépôt et de saisie)", "en": "National archives (restitution, deposit and seizure files)"},
    "trm.kind.notarial_records": {"fr": "Inventaires après décès et minutes notariales", "en": "Probate inventories and notaries' records"},
    "trm.kind.press_archive": {"fr": "Presse et périodiques", "en": "Newspapers and periodicals"},
    "trm.kind.heirs_family": {"fr": "Ayants droit et papiers de famille", "en": "Heirs and family papers"},
    "trm.role.owner": {"fr": "propriétaire", "en": "owner"},
    "trm.role.dealer": {"fr": "marchand ou intermédiaire", "en": "dealer or intermediary"},   # (52c); was « marchand » / "dealer"
    "trm.role.sale": {"fr": "vente", "en": "sale"},
    "trm.role.gift": {"fr": "don", "en": "gift"},
    "trm.role.bequest": {"fr": "legs", "en": "bequest"},
    "trm.role.deposit": {"fr": "dépôt", "en": "deposit"},
    "trm.role.seizure": {"fr": "saisie", "en": "seizure"},
    "trm.role.restitution": {"fr": "restitution", "en": "restitution"},
    # (52e): a deposit and a restitution say which side the holder is on - Trace's four roles; the two above stay for the results
    # stored before it (the page shows each link's role as it was written)
    "trm.role.received_on_deposit": {"fr": "a reçu l'œuvre en dépôt (garde, sans propriété)", "en": "received the work on deposit (custody, not ownership)"},
    "trm.role.deposited": {"fr": "a déposé l'œuvre", "en": "deposited the work"},
    "trm.role.returned": {"fr": "a restitué l'œuvre (la détenait jusque-là)", "en": "returned the work (held it until then)"},
    "trm.role.received_back": {"fr": "a reçu l'œuvre en restitution", "en": "received the work back (restitution)"},
    # BEGIN - Trace: each link's role from a closed list, checked against its quote
    "trm.role.none": {"fr": "rôle non indiqué par la citation", "en": "role not stated in the quote"},
    # v5.42.4 line kept: "trm.role.none": {"fr": "rôle non précisé", "en": "role not stated"},
    "trm.role.seller": {"fr": "vendeur", "en": "seller"},
    "trm.role.buyer": {"fr": "acheteur", "en": "buyer"},
    "trm.role.inheritance": {"fr": "succession", "en": "inheritance"},
    "trm.role.mnr_attribution": {"fr": "attribution MNR (garde en attente de restitution)", "en": "MNR attribution (custody pending restitution)"},
    "trm.role.location": {"fr": "lieu", "en": "location"},
    "trm.role.recovery": {"fr": "récupération", "en": "recovery"},
    "trm.role.maker": {"fr": "auteur", "en": "maker"},
    "trm.role.commission": {"fr": "commande", "en": "commission"},
    # ---- END
})
# ---- END

# BEGIN - Trace on the object page: the origin first, the chain in the profession's written form
S.update({
    "trm.origin": {"fr": "Origine", "en": "Origin"},
    "trm.origin.kind.maker": {"fr": "chez son auteur", "en": "with its maker"},
    "trm.origin.kind.commission": {"fr": "une commande", "en": "a commission"},
    "trm.origin.kind.first_owner": {"fr": "son premier propriétaire", "en": "its first owner"},
    "trm.origin.none": {"fr": "non documentée — la chaîne commence par une lacune", "en": "not documented — the chain begins with a gap"},
    "trm.origin.gap": {"fr": "Origine non documentée\u00a0: {a} → {b}", "en": "Origin not documented: {a} → {b}"},
    "trm.origin.mark": {"fr": "origine non documentée", "en": "origin not documented"},
    "trm.std.title": {"fr": "La provenance rédigée selon l'usage de la profession", "en": "The provenance in the profession's written form"},
    "trm.std.help": {"fr": "Du plus ancien au plus récent, chaque entrée avec sa source en note. À copier pour le dossier du chercheur — à vérifier avant tout usage.", "en": "Earliest first, each entry with its source as a note. Copy it for the researcher's file — to be checked before any use."},
    "trm.std.copy": {"fr": "Copier le texte", "en": "Copy the text"},
    # 52b, brief item 5 (16:40): the pass's time said plainly - Folio's proposal (what the curator waits for) apart from the whole pass's
    "host.done.folio": {"fr": "proposition de Folio en {f} s — c'est elle que vous attendez", "en": "Folio's proposal in {f} s — the part you wait for"},
    "host.done.pass": {"fr": "passage complet des assistants en {s} s", "en": "the whole pass of the assistants in {s} s"},
    "host.done.pass_trace": {"fr": "passage complet des assistants en {s} s, dont {tr} s pour la recherche de provenance de Trace, après la proposition",
                             "en": "the whole pass of the assistants in {s} s, of which {tr} s for Trace's provenance research, after the proposal"},
    "host.done.trace": {"fr": "la recherche de provenance de Trace a répondu en {tr} s", "en": "Trace's provenance research answered in {tr} s"},
    # 52b, brief item 6 (16:40): each source's time in the list of sources consulted; a source out of time says so (never "not found")
    "prov.consulted.in": {"fr": "en {s} s", "en": "in {s} s"},
    "prov.consulted.timeout": {"fr": "pas de réponse dans les {s} s prévues — non consultée cette fois", "en": "no answer within the {s} s allowed — not consulted this time"},
    "prov.consulted.timeout0": {"fr": "pas de réponse dans le temps prévu — non consultée cette fois", "en": "no answer within the time allowed — not consulted this time"},
})
# ---- END

# ---- BEGIN - the licence lane's badge: a short state, like the other lanes' (the sentence moves under
# the lane's heading: lic.licensable / lic.notlicensable, unchanged)
S.update({
    "lic.state.licensable": {"fr": "Concédable", "en": "Licensable"},
    "lic.state.notlicensable": {"fr": "Non concédable en l'état", "en": "Not licensable as it stands"},
})
# ---- END
