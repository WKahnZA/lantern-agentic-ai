"""maquette.py - Lantern (sample museum: MNAR) - Maquette v0, the Exhibition Planning assistant (L1 - assist; tracker E-13b)

The brief: "suggests object groupings and loan feasibility - L1, assist". Two pure functions over the Workbench's read model - no model
call, no event, no write anywhere (that is what L1 means here, and the Workbench's identity has no writer role to give it):

    feasibility(rec, destination, today)  -> can this work leave and be shown elsewhere?  GO · CONDITIONAL · NO, with every reason
    group(theme, recs, k)                  -> which objects belong together for a theme?  a ranked shortlist with the reason per object

Feasibility reads what the other assistants and the people produced: the publication status (a curator's signature and a rights
decision), the travel permission on the rights decision (Cachet v0.3: EXHIBIT_*), the provenance grade and flags (Trace and the
curator's reading), the deposit status, the collection status (missing, stolen, destroyed, restituted, deaccessioned, on loan), the
destination (outside the EU: export formalities), the material (works on paper: exposure limits) - and says "condition unknown"
every time, because there is no collection management system in the demonstration (design note maquette-exhibition-planning-agent.md).

Groupings in v0 are facet-and-word similarity over the read model (artist · period · school · domain · technique · subject · the
title's and description's content words), deterministic and explainable; the vector search over the research index (built 23 Sept)
is the v1 mechanism and plugs in here (score_fn) without changing the page. Tested offline: tests/test_maquette.py.

v0.4.0 (21 Oct 2026, unit 53) - groups by meaning, behind MAQUETTE_MODEL (off by default: the page is v0.3.0's). The model step and its
calls live in maquette_model.py; what stays here is pure and decides: which works may be candidates (published, in the collection,
the year and domain boxes applied - eligible), which of the model's groups are kept and what is dropped (keep_groups), and the rows
of a group a curator takes to the dossier (rows_for_refs) - feasibility by the same rules as v0.3.0. Tested offline:
tests/test_maquette.py and tests/test_maquette_model.py.
"""
from __future__ import annotations
import datetime, json, os, re, unicodedata

VERSION = "maquette-v0.4.0-2026-10-21"   # v0.4.0 (unit 53, 21 Oct 2026; Alex 11:54: "ok lets do it then it's a proper solution"): groups by MEANING behind the switch MAQUETTE_MODEL (default off) - candidates from the research index's vectors (the embeddings deployment if the index cannot answer), a model proposes up to 4 groups, code keeps only published candidates, the fields the works hold and the quotes their records hold (maquette_model.py); feasibility stays v0.3.0's rules; a group can be taken to the dossier (rows_for_refs)
# v0.3.0 line kept: VERSION = "maquette-v0.3.0-2026-10-20"   # v0.3.0 (unit 45, 20 Oct 2026; Alex, 11:12: "yes apply the above fixes"): a year typed in the theme becomes a period (1600 -> 1575-1625; "1600-1650" -> that range; "1600s" -> 1600-1699), and a search runs on a period or a domain alone; English theme words are mapped to the catalogue's French (landscape -> paysage, still life -> nature morte, Dutch -> Pays-Bas...), the reason saying which; an artist is recognised only by the surname (or a manufactory by its place), so a first name alone ("Henri IV", "Louis") no longer lists every Henri's or Louis's works
# v0.2.4 line kept: VERSION = "maquette-v0.2.4-2026-10-13"   # v0.2.4: a work the rule places elsewhere (basis.placed_at, rule v0.5.2) is CONDITIONAL - recalled first, the museum's own decision, no owner's agreement; a donor's loan ban stays NO
# v0.2.3 line kept: VERSION = "maquette-v0.2.3-2026-10-13"   # v0.2.3: EXHIBIT_PROHIBITED (rule v0.5.1) - a donor's loan ban says NO, « Prêt interdit (conditions du don) » / "Loan forbidden (donor's conditions)", with the clause
# v0.2.2 line kept: VERSION = "maquette-v0.2.2-2026-10-12"   # v0.2.2: a loan request registered from the dossier carries it - the overview shows its id, its works and its total
# v0.2.1 line kept: VERSION = "maquette-v0.2.1-2026-10-08"   # v0.2.1: an artist is matched on the whole name (a shared first name no longer pulls in other artists); a theme of several words needs more than one of them; several versions of one title count once · v0.2: the dossier - paperwork and costs at the museum's own tariff after the shortlist; the assistant never values a work
GO, CONDITIONAL, NO = "GO", "CONDITIONAL", "NO"
PAPER_WORDS = ("dessin", "estampe", "gravure", "aquarelle", "pastel", "photographie", "arts graphiques", "papier", "textile", "tapisserie", "manuscrit", "lithographie", "eau-forte", "fusain")
EU = {"france", "eu", "allemagne", "germany", "belgique", "belgium", "espagne", "spain", "italie", "italy", "pays-bas", "netherlands", "portugal", "autriche", "austria",
      "irlande", "ireland", "danemark", "denmark", "suède", "sweden", "finlande", "finland", "pologne", "poland", "grèce", "greece", "luxembourg", "tchéquie", "czechia",
      "hongrie", "hungary", "roumanie", "romania", "bulgarie", "bulgaria", "croatie", "croatia", "slovénie", "slovenia", "slovaquie", "slovakia", "estonie", "estonia",
      "lettonie", "latvia", "lituanie", "lithuania", "malte", "malta", "chypre", "cyprus"}


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", s).strip()


def outside_eu(destination: str) -> bool:
    d = _norm(destination)
    if not d:
        return False
    if d in ("eu", "ue", "europe", "union europeenne", "european union"):
        return False
    return not any(_norm(c) == d or _norm(c) in d for c in EU)


def is_work_on_paper(record: dict) -> bool:
    text = _norm(" ".join(str(record.get(k) or "") for k in ("domain", "technique", "denomination", "group")))
    return any(_norm(w) in text for w in PAPER_WORDS)


def feasibility(rec: dict, destination: str = "eu", today: datetime.date | None = None) -> dict:
    """One object, one answer. `rec` is the Workbench's read-model entry (fold()). Returns {flag, reasons: [{code, text_fr, text_en, severity}]}."""
    today = today or datetime.date.today()
    record = rec.get("record") or {}
    reasons: list[dict] = []
    def add(code, fr, en, severity):
        reasons.append({"code": code, "fr": fr, "en": en, "severity": severity})   # severity: "no" | "conditional" | "info"

    # 1. the object itself: is it here?
    coll = (rec.get("collection") or {}).get("collection_status") or "IN_COLLECTION"
    if coll != "IN_COLLECTION":
        if coll == "ON_LOAN":
            back = (rec.get("collection") or {}).get("loan_to") or (rec.get("collection") or {}).get("until")
            add("on_loan", f"Œuvre actuellement en prêt{(' jusqu au ' + str(back)) if back else ''} : indisponible avant son retour.",
                f"Currently on loan{(' until ' + str(back)) if back else ''}: unavailable before its return.", "no")
        else:
            add("left_collection", f"Objet hors collection ({coll.lower()}) : ne peut être prêté.", f"Object not in the collection ({coll.lower()}): cannot be lent.", "no")
    rd = rec.get("rights_decision") or {}
    placed = (rd.get("basis") or {}).get("placed_at") if isinstance(rd.get("basis"), dict) else None
    if placed:  # v0.2.4: the Lieu de dépôt, read by the rule
        add("placed_elsewhere", f"Œuvre placée hors les murs ({placed}) : à rappeler avant le prêt — décision du musée seul, sans accord d'un propriétaire.",
            f"Placed elsewhere ({placed}): to be recalled before the loan — the museum's own decision, no owner's agreement.", "conditional")
    # 2. the record and the rights
    status = rec.get("status")
    if status not in ("VALIDATED", "PUBLISHED"):
        add("not_validated", "Notice non validée par un conservateur : à valider avant toute proposition de prêt.", "Record not yet validated by a curator: validate before any loan proposal.", "conditional")
    ex = rd.get("exhibition_code")
    if not rd:
        add("no_rights", "Pas de décision de droits : la permission d'exposition n'est pas établie.", "No rights decision: the exhibition permission is not established.", "conditional")
    elif ex == "EXHIBIT_PROHIBITED":                                       # v0.2.3 (13 Oct 2026, rule v0.5.1): the donor's conditions
        ban = (rd.get("basis") or {}).get("loan_prohibited")
        fr, en = (f" : « {ban} »", f": « {ban} »") if ban else ("", "")
        add("loan_prohibited", f"Prêt interdit (conditions du don){fr}.", f"Loan forbidden (donor's conditions){en}.", "no")
    elif ex == "EXHIBIT_NEEDS_DEPOSITOR" or rd.get("rights_status") == "BLOCKED_DEPOT":
        add("deposit", "Œuvre reçue en dépôt : le prêt suppose l'accord du propriétaire (Code du patrimoine L. 451-9 et s.).",   # v0.2.4: the rule's words (v0.5)
            "Work received on deposit: the loan needs the owner's agreement (Heritage Code L. 451-9 ff.).", "conditional")
    elif ex == "EXHIBIT_NEEDS_RIGHTS_HOLDER" or rd.get("rights_status") in ("IN_COPYRIGHT", "PENDING_OOC_6_MONTHS"):
        add("rights_holder", "Œuvre protégée : l'exposition publique et le catalogue supposent l'autorisation de l'ayant droit.", "In copyright: public exhibition and the catalogue need the rights holder's authorisation.", "conditional")
    elif ex == "EXHIBIT_NEEDS_CONSENT" or rd.get("rights_status") == "QUARANTINE_IMAGE_RIGHTS":
        add("person_consent", "Personne identifiable : exposition soumise au consentement de la personne (Code civil art. 9).", "Identifiable person: exhibition subject to that person's consent (Civil Code art. 9).", "conditional")
    elif ex == "EXHIBIT_UNDETERMINED" or rd.get("rights_status") == "UNDETERMINED":
        add("rights_undetermined", "Droits indéterminés : recherche diligente avant tout prêt.", "Rights undetermined: a diligent search before any loan.", "conditional")
    # 3. provenance
    pr = rec.get("provenance_reviewed") or {}
    prov = rec.get("provenance") or {}
    grade = _norm(prov.get("grade"))
    if pr.get("outcome") == "flagged":
        add("provenance_flagged", "Provenance contestée par un conservateur : ne pas proposer.", "Provenance flagged by a curator: do not offer.", "no")
    elif prov.get("touches_1933_1945") and not pr:
        add("provenance_1933_1945", "Lacune de provenance touchant 1933–1945 non encore lue : ne pas proposer avant la lecture.", "A provenance gap touching 1933–1945 not yet read: do not offer before it is read.", "no")
    elif (rec.get("provenance_watch") or prov.get("watch")) and not pr:
        add("provenance_unread", "Terme de vigilance dans l'historique, non encore lu par une personne.", "A watch term in the history, not yet read by a person.", "conditional")
    elif grade in ("incomplet", "incomplete", "c"):
        add("provenance_incomplete", "Provenance incomplète (grade de l'assistant) : signalée au prêteur.", "Incomplete provenance (the assistant's grade): flagged to the lender.", "conditional")
    # 4. destination and material
    if outside_eu(destination):
        add("export", f"Destination hors Union européenne ({destination}) : formalités d'exportation temporaire d'un bien culturel (à vérifier — conseil).",
            f"Destination outside the European Union ({destination}): temporary export formalities for a cultural good (to verify — counsel).", "conditional")
    if is_work_on_paper(record):
        add("exposure", "Œuvre sur papier ou textile : limites d'exposition à la lumière (durée, lux) — la conservation confirme.", "Work on paper or textile: light-exposure limits (duration, lux) — conservation confirms.", "conditional")
    # 5. always: what the demonstration does not hold
    add("condition_unknown", "État de conservation inconnu : pas de système de gestion des collections dans la démonstration — rapport de condition à établir.",
        "Condition unknown: no collection management system in the demonstration — a condition report is needed.", "info")
    flag = NO if any(r["severity"] == "no" for r in reasons) else (CONDITIONAL if any(r["severity"] == "conditional" for r in reasons) else GO)
    return {"flag": flag, "reasons": reasons, "version": VERSION}


# ----------------------------------------------------------------------------- groupings (facets and words; the vector search plugs in as score_fn)
STOP = set("le la les de des du un une et en au aux a d l par pour sur avec dans the of and a an in on with to for by at from au-dessus sans".split())


def _stem(w: str) -> str:
    """A light French/English plural fold so 'vaches' meets 'vache' and 'paysages' meets 'paysage' (v0: no real stemmer)."""
    if len(w) > 4 and w.endswith("aux"):
        return w[:-3] + "al"
    if len(w) > 4 and w.endswith(("s", "x")):
        return w[:-1]
    return w


def content_words(text) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z0-9]{3,}", _norm(text)) if w not in STOP}


def year_of(record: dict) -> int | None:
    m = re.search(r"(1[0-9]{3}|20[0-9]{2})", str(record.get("date") or ""))
    return int(m.group(1)) if m else None


def surnames_of(author) -> set[str]:
    """The surname of each artist in an author field - the first word of each ';'-separated name, the way the national catalogue
    writes them ("DAURA Pierre (1896-1976)" -> daura; "Berchem, Nicolaes" -> berchem; "LIGEY Agnès;LIGEY Pierre" -> ligey)."""
    out = set()
    for seg in str(author or "").split(";"):
        seg = re.sub(r"\(.*?\)", " ", seg)
        seg = re.sub(r"^(attribue a|attribuee a|atelier de|d apres|entourage de|ecole de|suiveur de|maniere de)\s+", "", _norm(seg))
        w = re.findall(r"[a-z]{2,}", seg)
        if w:
            out.add(w[0])
    return out


# ----------------------------------------------------------------------------- v0.3.0: the theme, read better
YEAR_SPAN = 25          # one year typed in the theme searches this many years either side: 1600 -> 1575-1625
CONNECTORS = set("between entre from until around circa vers about depuis jusqu jusque".split())   # words that only join two years
_YEAR_RX = re.compile(r"(?<![0-9])(1[0-9]{3}|20[0-9]{2})(s?)(?![0-9])")
_CENTURY_RX = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)[\s-]+centur(?:y|ies)\b")
_ROMAN = {1: "i", 2: "ii", 3: "iii", 4: "iv", 5: "v", 6: "vi", 7: "vii", 8: "viii", 9: "ix", 10: "x", 11: "xi", 12: "xii", 13: "xiii", 14: "xiv",
          15: "xv", 16: "xvi", 17: "xvii", 18: "xviii", 19: "xix", 20: "xx", 21: "xxi"}
# English words a curator may type, and the catalogue's French for them (the records are the national catalogue's, in French).
# Single words: record-word stems (as _stem leaves them). Phrases (with a space or a hyphen): matched as phrases in the record's text and facets.
EN_PHRASES = {"still life": ["nature morte"], "decorative art": ["arts decoratifs", "art decoratif"], "decorative arts": ["arts decoratifs", "art decoratif"],
              "oil on canvas": ["huile sur toile"], "oil on panel": ["huile sur bois"], "low countries": ["pays-bas"], "works on paper": ["arts graphiques"],
              "graphic arts": ["arts graphiques"], "applied arts": ["arts decoratifs"]}
EN_WORDS = {
    "landscape": ["paysage"], "seascape": ["marine"], "portrait": ["portrait"], "self-portrait": ["autoportrait"], "selfportrait": ["autoportrait"],
    "hunt": ["chasse"], "hunting": ["chasse"], "dog": ["chien"], "horse": ["cheval"], "cow": ["vache"], "cattle": ["vache"], "sheep": ["mouton", "brebi"],
    "shepherd": ["berger"], "lion": ["lion"], "tiger": ["tigre"], "bear": ["ours"], "stag": ["cerf"], "deer": ["cerf"], "boar": ["sanglier"], "bird": ["oiseau"],
    "eagle": ["aigle"], "animal": ["animal"], "flower": ["fleur"], "fruit": ["fruit"], "bust": ["buste"], "head": ["tete"], "woman": ["femme"], "women": ["femme"],
    "man": ["homme"], "men": ["homme"], "child": ["enfant"], "children": ["enfant"], "king": ["roi"], "queen": ["reine"], "prince": ["prince"], "princess": ["princesse"],
    "duke": ["duc"], "duchess": ["duchesse"], "virgin": ["vierge"], "madonna": ["vierge"], "christ": ["christ"], "saint": ["saint"], "castle": ["chateau"],
    "church": ["eglise"], "view": ["vue"], "battle": ["bataille"], "weapon": ["arme"], "arms": ["arme"], "love": ["amour"], "cupid": ["amour"], "allegory": ["allegorie"],
    "mythology": ["mythologie"], "sea": ["mer", "marine"], "river": ["riviere"], "garden": ["jardin"], "forest": ["foret"], "tree": ["arbre"], "boat": ["bateau"],
    "ship": ["navire", "bateau"], "gondola": ["gondole"], "venice": ["venise"], "plate": ["assiette"], "dish": ["plat"], "cup": ["tasse"], "vase": ["vase"],
    "painting": ["peinture"], "drawing": ["dessin"], "print": ["estampe", "gravure"], "engraving": ["gravure", "estampe"], "etching": ["eau-forte"],
    "lithograph": ["lithographie"], "watercolour": ["aquarelle"], "watercolor": ["aquarelle"], "oil": ["huile"], "canvas": ["toile"], "panel": ["bois"],
    "sculpture": ["sculpture"], "statue": ["statue"], "statuette": ["statuette"], "bronze": ["bronze"], "marble": ["marbre"], "ceramic": ["ceramique"],
    "porcelain": ["porcelaine"], "earthenware": ["faience"], "silver": ["orfevrerie", "argent"], "silverware": ["orfevrerie"], "goldsmith": ["orfevrerie"],
    "coin": ["numismatique", "monnaie"], "medal": ["medaille"], "tapestry": ["tapisserie"], "furniture": ["mobilier", "meuble"], "photograph": ["photographie"],
    "photography": ["photographie"], "dutch": ["hollandai", "pays-bas"], "flemish": ["flamand", "flandre"], "french": ["france", "francai"],
    "italian": ["italie", "italien"], "spanish": ["espagne", "espagnol"], "german": ["allemagne", "allemand"], "english": ["angleterre", "anglai"],
    "british": ["angleterre", "anglai"], "century": ["siecle"]}


def _theme_norm(theme) -> str:
    """The theme, normalised as the records are (no accents, lower case), with every dash read as a hyphen first: _norm() alone would drop
    an en dash and glue "1600–1650" into one number."""
    return _norm(re.sub(r"[\u2010-\u2015\u2212]", "-", str(theme or "")))


def theme_period(theme) -> tuple[int, int] | None:
    """The period a theme names by its years, or None. One year searches YEAR_SPAN years either side (1600 -> 1575-1625); two or more give
    their range (1600-1650, "1600 1650", "entre 1600 et 1650"); "1600s" is the century (1600-1699) and "1620s" the decade (1620-1629)."""
    spans, plain = [], []
    for m in _YEAR_RX.finditer(_theme_norm(theme)):
        y = int(m.group(1))
        if m.group(2):
            spans.append((y, y + 99) if y % 100 == 0 else ((y, y + 9) if y % 10 == 0 else (y, y)))
        else:
            plain.append(y)
    if len(plain) == 1:
        spans.append((plain[0] - YEAR_SPAN, plain[0] + YEAR_SPAN))
    elif len(plain) > 1:
        spans.append((min(plain), max(plain)))
    if not spans:
        return None
    return (min(a for a, _ in spans), max(b for _, b in spans))


def _en_lookup(w: str) -> list[str] | None:
    """The catalogue's French for an English word (singular or plural), or None."""
    for cand in (w, w[:-1] if w.endswith("s") else None, w[:-2] if w.endswith("es") else None, (w[:-3] + "y") if w.endswith("ies") else None):
        if cand and cand in EN_WORDS:
            return EN_WORDS[cand]
    return None


def theme_concepts(theme) -> list[dict]:
    """The theme's words, each one concept a record may match: {"word": what was typed (normalised), "stems": record-word stems that match it,
    "phrases": phrases matched in the record's text and facets, "en": True when the word was English and is read in the catalogue's French}.
    The years (theme_period) and the words that only join them are left out. A French word is one concept with itself as its only stem, so a
    French theme reads exactly as in v0.2.4."""
    t = _YEAR_RX.sub(" ", _theme_norm(theme))
    out = []
    for m in list(_CENTURY_RX.finditer(t)):                       # "17th century" -> the catalogue's "17e siecle" (and "XVIIe")
        n = int(m.group(1))
        stems = {f"{n}e"} | ({_ROMAN[n] + "e"} if n in _ROMAN else set())
        out.append({"word": m.group(0), "stems": stems, "phrases": {f"{n}e siecle"}, "en": True})
    t = _CENTURY_RX.sub(" ", t)
    for en in sorted(EN_PHRASES, key=len, reverse=True):          # English phrases first, the longest first
        if re.search(r"\b" + re.escape(en) + r"\b", t):
            fr = EN_PHRASES[en]
            out.append({"word": en, "stems": set(), "phrases": set(fr), "en": True})
            t = re.sub(r"\b" + re.escape(en) + r"\b", " ", t)
    for raw in re.findall(r"[a-z0-9]{3,}(?:-[a-z0-9]{2,})?", t):
        parts = [raw] if "-" not in raw else ([raw] if raw in EN_WORDS else raw.split("-"))
        for w in parts:
            if len(w) < 3 or w in STOP or w in CONNECTORS:
                continue
            fr = _en_lookup(w)
            if fr and fr != [_stem(w)]:
                if not any(c["word"] == w and c["en"] for c in out):
                    out.append({"word": w, "stems": {x for x in fr if "-" not in x and " " not in x}, "phrases": {x for x in fr if "-" in x or " " in x}, "en": True})
            else:
                st = _stem(w)
                if not any(c["word"] == st and not c["en"] for c in out):
                    out.append({"word": st, "stems": {st}, "phrases": set(), "en": False})
    return out


def _phrase_in(text: str, phrase: str) -> bool:
    """A phrase (one or more words) as whole words in a normalised text, a plural s or x allowed on its last word."""
    words = re.split(r"[\s-]+", phrase.strip())
    rx = r"\b" + r"[\s-]+".join(re.escape(w) for w in words[:-1]) + (r"[\s-]+" if len(words) > 1 else "") + re.escape(words[-1]) + r"[sx]?\b"
    return re.search(rx, text) is not None


def name_keys(author) -> set[str]:
    """What an artist is known by in a theme: the SURNAME, the first word of each ';'-separated name as the catalogue writes it
    (surnames_of), and for a manufactory ("manufacture de Sevres") the place. Stems, as the theme's words are. v0.3.0: a first name alone
    is no longer enough - "Henri IV" is not Henri Harpignies, "Louis" is not Antoine-Louis Barye."""
    keys = set()
    for seg in str(author or "").split(";"):
        seg = re.sub(r"\(.*?\)", " ", seg)
        seg = re.sub(r"^(attribue a|attribuee a|atelier de|d apres|entourage de|ecole de|suiveur de|maniere de)\s+", "", _norm(seg))
        w = re.findall(r"[a-z]{2,}", seg)
        if not w:
            continue
        if w[0] in ("manufacture", "fabrique"):
            keys.update(_stem(x) for x in w[1:] if x not in STOP and len(x) > 2)
        else:
            keys.add(_stem(w[0]))
    return keys


def _facets(record: dict) -> dict:
    return {"author": _norm(record.get("author")), "school": _norm(record.get("school")), "domain": _norm(record.get("domain")),
            "technique": _norm(record.get("technique")), "period": _norm(record.get("period")), "year": year_of(record),
            "words": content_words(" ".join(str(record.get(k) or "") for k in ("title", "subject", "description", "denomination", "keywords"))),
            "text": _norm(" ".join(str(record.get(k) or "") for k in ("title", "subject", "description", "denomination", "keywords"))),
            "author_words": {_stem(w) for w in re.findall(r"[a-z]{2,}", _norm(record.get("author")))}}


def group(theme: str, recs: list[dict], k: int = 12, period: tuple[int, int] | None = None, domain: str | None = None, score_fn=None, max_per_title: int = 2) -> list[dict]:
    """The candidate group for a theme, ranked, each with the reason it belongs. Only objects a curator could show: validated or
    published, in the collection. `score_fn(theme, rec) -> (score, why)` replaces the facet scoring when the vector search is wired.
    v0.2.1 (8 Oct, after the first live run): an artist is recognised by the SURNAME - the first word of the author field, the
    way the national catalogue writes it ("DAURA Pierre (1896-1976)", "Berchem, Nicolaes") - so "Pierre Daura" no longer pulls in
    every Pierre; when the theme names an artist in full, the list is that artist's works; a theme of three words or more needs at
    least two of them in a record (a Dutch-landscape theme no longer fills with any "paysage"); several versions of one title by
    one artist count once (max_per_title) so a shortlist is not five "Trophée d'armes".
    a period or a domain alone lists its works in date order; an artist is matched by surname only (name_keys)."""
    tn = _theme_norm(theme)
    concepts = theme_concepts(theme)                                            # v0.3.0: the words, English read in French, the years left out
    if period is None:
        period = theme_period(theme)                                            # v0.3.0: a year typed in the theme is a period (the year boxes win)
    if not concepts and not score_fn and not period and not domain:
        return []                                                               # nothing asked
    name_words = [c["word"] for c in concepts if not c["en"] and not c["word"].isdigit() and len(c["word"]) > 2]
    n_words = len([c for c in concepts if not c["word"].isdigit()])
    terms = set().union(*[c["stems"] | c["phrases"] for c in concepts]) if concepts else set()
    artist_mode = False
    out = []
    for rec in recs:
        record = rec.get("record") or {}
        if not record.get("title"):
            continue
        if (record.get("record_type") or rec.get("record_type")) == "info":
            continue
        if ((rec.get("collection") or {}).get("collection_status") or "IN_COLLECTION") != "IN_COLLECTION":
            continue
        f = _facets(record)
        if domain and _norm(domain) not in f["domain"]:
            continue
        if period and (f["year"] is None or not (period[0] <= f["year"] <= period[1])):
            continue
        if score_fn:
            score, why = score_fn(theme, rec)
        else:
            score, why = 0.0, []
            if f["author"] and name_words:
                named = [w for w in name_words if w in name_keys(record.get("author"))]   # v0.3.0: the surname, never a first name alone
                if named:
                    in_author = [w for w in name_words if w in f["author_words"]]
                    if f["author"] in tn or len(in_author) == len(name_words):  # the whole name typed is this artist's
                        score += 6; why.append(("author", record.get("author"))); artist_mode = True
                    else:                                                       # a surname among the theme's words
                        score += 3; why.append(("author", record.get("author")))
            for key, weight in (("school", 1.5), ("technique", 1.5), ("domain", 1.0), ("period", 1.0)):
                if f[key] and any(term in f[key] for term in terms):
                    score += weight; why.append((key, record.get(key)))
            hits = []
            for c in concepts:
                found = sorted(c["stems"] & f["words"]) or [ph for ph in sorted(c["phrases"]) if _phrase_in(f["text"], ph)]
                if found:
                    hits.append(found[0] + (f" ({c['word']})" if c["en"] else ""))
            if hits and (len(hits) >= 2 or n_words < 3 or score > 0):           # a long theme needs two of its words, unless a facet already placed the work
                score += min(3.0, 0.8 * len(hits)) + 1.5 * len(hits) / max(1, n_words); why.append(("words", ", ".join(sorted(hits)[:6])))
            if period and f["year"]:
                score += 0.5; why.append(("date", record.get("date")))
            if not concepts and domain and not period:
                score += 0.5                                                    # v0.3.0: a domain alone lists its works
        if score > 0:
            out.append({"ref": rec["objectId"], "title": record.get("title"), "author": record.get("author"), "date": record.get("date"), "domain": record.get("domain"),
                        "score": round(score, 2), "why": why, "status": rec.get("status"), "licensable": rec.get("licensable")})
    if artist_mode:                                                             # the curator typed an artist's name: that artist's works, nothing else
        out = [row for row in out if any(k == "author" for k, _ in row["why"])]
    if concepts or score_fn:
        out.sort(key=lambda x: (-x["score"], x["ref"]))
    else:                                                                       # v0.3.0: a period or a domain alone - in date order
        out.sort(key=lambda x: (-x["score"], year_of({"date": x.get("date")}) or 9999, x["ref"]))
    if max_per_title:                                                           # several versions of one title by one artist: at most max_per_title in the list
        seen: dict = {}; kept = []
        for row in out:
            key = (_norm(row.get("title"))[:40], _norm(row.get("author"))[:30])
            seen[key] = seen.get(key, 0) + 1
            if seen[key] <= max_per_title:
                kept.append(row)
        out = kept
    return out[:k]


def shortlist(theme: str, recs: list[dict], destination: str = "eu", k: int = 12, period=None, domain=None, score_fn=None, today=None) -> list[dict]:
    """Groupings + feasibility per object - what the page shows."""
    by_ref = {r["objectId"]: r for r in recs}
    rows = group(theme, recs, k, period, domain, score_fn)
    for row in rows:
        row["feasibility"] = feasibility(by_ref[row["ref"]], destination, today)
    return rows


def summary(rows: list[dict]) -> dict:
    c = {GO: 0, CONDITIONAL: 0, NO: 0}
    for r in rows:
        c[r["feasibility"]["flag"]] += 1
    return {"total": len(rows), **c, "feasible_share": round(100.0 * (c[GO] + c[CONDITIONAL]) / len(rows), 1) if rows else None}


# ----------------------------------------------------------------------------- v0.4.0: groups by meaning - the rules around the model
GROUP_FIELDS = ("title", "author", "date", "period", "domain", "technique", "school", "subject", "keywords", "description", "denomination")
MAX_GROUPS = 4
MAX_PER_GROUP = 8
_QUOTE_RX = re.compile(r"«\s*([^»]{2,200}?)\s*»|\u201c([^\u201d]{2,200}?)\u201d|\"([^\"]{2,200}?)\"")


def eligible(rec: dict, period: tuple[int, int] | None = None, domain: str | None = None) -> bool:
    """A work the model may see as a candidate: PUBLISHED, in the collection, a title, not practical information - and inside the
    year and domain boxes when the curator filled them (the same filters as group())."""
    record = rec.get("record") or {}
    if rec.get("status") != "PUBLISHED" or not record.get("title"):
        return False
    if (record.get("record_type") or rec.get("record_type")) == "info":
        return False
    if ((rec.get("collection") or {}).get("collection_status") or "IN_COLLECTION") != "IN_COLLECTION":
        return False
    if domain and _norm(domain) not in _norm(record.get("domain")):
        return False
    if period:
        y = year_of(record)
        if y is None or not (period[0] <= y <= period[1]):
            return False
    return True


def candidate(rec: dict, score: float | None = None) -> dict:
    """What the model reads of one work: its ref and its catalogue fields (the description cut at 300 characters)."""
    record = rec.get("record") or {}
    out = {"ref": rec["objectId"]}
    for k in GROUP_FIELDS:
        v = record.get(k)
        if v not in (None, "", []):
            out[k] = (str(v)[:300] if k == "description" else v)
    if score is not None:
        out["score"] = round(float(score), 4)
    return out


def _field_text(rec: dict, fields) -> str:
    record = rec.get("record") or {}
    return " ".join(str(record.get(f) if not isinstance(record.get(f), list) else " ".join(map(str, record.get(f)))) for f in fields if record.get(f) not in (None, "", []))


def _quote_held(quote: str, text: str) -> bool:
    q = re.sub(r"\s+", " ", quote).strip().lower()
    return bool(q) and q in re.sub(r"\s+", " ", text).lower()


def keep_groups(answer: dict, candidates: list[dict], recs_by_ref: dict, max_groups: int = MAX_GROUPS) -> tuple[list[dict], dict]:
    """The model's groups -> the groups the page shows, and what code dropped (counted by reason). Kept: works among the candidates
    and PUBLISHED in the read model, each in one group only (2 to 8 a group); the fields the reason names, when the works hold them;
    the reason itself only when every quote in it («...» or "...") is in the named fields of a work of the group. A group left with
    fewer than two works is dropped. The title is the model's label, shown as its proposal."""
    dropped = {"not_a_candidate": 0, "not_published": 0, "repeated": 0, "unknown_field": 0, "quote_not_found": 0, "too_small": 0, "over_limit": 0}
    cand = {c["ref"] for c in candidates}
    used: set = set()
    out = []
    groups = answer.get("groups") if isinstance(answer, dict) else None
    for g in groups if isinstance(groups, list) else []:
        if not isinstance(g, dict):
            dropped["too_small"] += 1; continue
        works = []
        for ref in g.get("works") or []:
            ref = str(ref).strip()
            if ref not in cand:
                dropped["not_a_candidate"] += 1; continue
            if (recs_by_ref.get(ref) or {}).get("status") != "PUBLISHED":
                dropped["not_published"] += 1; continue
            if ref in used or ref in works:
                dropped["repeated"] += 1; continue
            works.append(ref)
        works = works[:MAX_PER_GROUP]
        if len(works) < 2:
            dropped["too_small"] += 1; continue
        if len(out) >= max_groups:
            dropped["over_limit"] += 1; continue
        named = [f for f in (g.get("fields") or []) if isinstance(f, str)]
        fields = [f for f in named if f in GROUP_FIELDS and any((recs_by_ref[r].get("record") or {}).get(f) not in (None, "", []) for r in works)]
        dropped["unknown_field"] += len(named) - len(fields)
        reason = re.sub(r"\s+", " ", str(g.get("reason") or "")).strip()[:300]
        quotes = [next(x for x in m.groups() if x) for m in _QUOTE_RX.finditer(reason)]
        text = " ".join(_field_text(recs_by_ref[r], fields or GROUP_FIELDS) for r in works)
        if quotes and not all(_quote_held(q, text) for q in quotes):
            dropped["quote_not_found"] += 1; reason = ""
        title = re.sub(r"\s+", " ", str(g.get("title") or "")).strip().strip("«»\"' ")[:80]
        used.update(works)
        out.append({"title": title, "reason": reason, "fields": fields, "works": works})
    return out, dropped


def rows_for_refs(refs: list[str], recs: list[dict], destination: str = "eu", today=None) -> list[dict]:
    """The works of a group a curator took to the dossier (?works=ref,ref), in that order - the shortlist's own rows and the same
    feasibility rules (v0.3.0); a ref that is not a showable work (no title, practical information, gone from the collection) is left out."""
    by_ref = {r["objectId"]: r for r in recs}
    rows, seen = [], set()
    for ref in refs:
        rec = by_ref.get(ref)
        if rec is None or ref in seen:
            continue
        record = rec.get("record") or {}
        if not record.get("title") or (record.get("record_type") or rec.get("record_type")) == "info":
            continue
        if ((rec.get("collection") or {}).get("collection_status") or "IN_COLLECTION") != "IN_COLLECTION":
            continue
        seen.add(ref)
        rows.append({"ref": ref, "title": record.get("title"), "author": record.get("author"), "date": record.get("date"), "domain": record.get("domain"),
                     "score": None, "why": [("group", "Maquette")], "status": rec.get("status"), "licensable": rec.get("licensable"),
                     "feasibility": feasibility(rec, destination, today)})
    return rows


def parse_refs(works: str) -> list[str]:
    """?works=ref,ref (a group taken to the dossier) -> the refs, at most 50, in order."""
    return [w for w in (x.strip() for x in str(works or "").split(",")) if w][:50]


# ----------------------------------------------------------------------------- v0.2 - after the shortlist: the dossier
# What happens once the works are chosen: for each one, the paperwork its conditions call for, and what the loan would cost at the
# museum's OWN tariff - fee, packing, condition report, the shipment and the couriers shared across the works that travel, and the
# insurance premium on the AGREED VALUE. The assistant never values a work: the curator sets the agreed value (the collection
# system's field in production; typed here), the assistant computes. Everything below is arithmetic over the museum's numbers.
TARIFF = {                                                      # FICTIONAL tariff for the demonstration - labelled wherever it is shown
    "version": "loan-tariff-v0.1-2026-10-08 (fictional, for the demonstration)",
    "fee_per_work_eur": {"painting": 300.0, "sculpture": 450.0, "paper": 200.0, "other": 250.0},          # the administrative loan fee
    "packing_per_work_eur": {"painting": 650.0, "sculpture": 1200.0, "paper": 250.0, "other": 500.0},     # crate, climate frame, handling
    "condition_report_per_work_eur": 150.0,
    "transport_per_shipment_eur": {"eu": 4500.0, "outside_eu": 14000.0},                                # one shipment out and back, shared
    "courier_per_trip_eur": {"eu": 1800.0, "outside_eu": 3800.0},                                        # one courier, two trips, shared
    "insurance_rate_pct": 0.15,                                   # of the agreed value, nail to nail, for the loan period - the museum's assumption; the insurer quotes
}
TARIFF_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "loan-tariff.json")   # the museum's real tariff, when it exists, replaces the fictional one


def load_tariff() -> dict:
    try:
        with open(TARIFF_FILE, encoding="utf-8") as f:
            t = json.load(f)
        return {**TARIFF, **t}
    except Exception:
        return dict(TARIFF)


def category(record: dict) -> str:
    """painting · sculpture · paper · other - what packing and fee a work calls for."""
    if is_work_on_paper(record):
        return "paper"
    d = _norm(record.get("domain")) + " " + _norm(record.get("technique")) + " " + _norm(record.get("denomination"))
    if "sculpt" in d or "bronze" in d or "marbre" in d or "statue" in d or "buste" in d:
        return "sculpture"
    if "peinture" in d or "huile" in d or "tableau" in d or "toile" in d or "panneau" in d:
        return "painting"
    return "other"


PAPERWORK = {   # the paperwork a reason calls for - plain words, both languages; the order is the order on the page
    "rights_holder": ("Autorisation de l'ayant droit pour l'exposition et le catalogue (ADAGP)", "Rights holder's authorisation for the exhibition and the catalogue (ADAGP)"),
    "deposit": ("Accord écrit du propriétaire (convention de dépôt)", "The owner's written agreement (deposit agreement)"),   # v0.2.4: the rule's words (v0.5)
    "placed_elsewhere": ("Rappel de l'œuvre auprès de l'institution où elle est déposée", "Recall of the work from the institution where it is placed"),   # v0.2.4
    "person_consent": ("Consentement de la personne représentée", "Consent of the person portrayed"),
    "rights_undetermined": ("Recherche diligente des droits", "Diligent search of the rights"),
    "no_rights": ("Décision de droits à prendre", "A rights decision to take"),
    "not_validated": ("Validation de la notice par un conservateur", "Validation of the record by a curator"),
    "provenance_unread": ("Lecture de l'historique par un conservateur", "Reading of the history by a curator"),
    "provenance_incomplete": ("Mention de la provenance incomplète au prêteur", "Note of the incomplete provenance to the borrower"),
    "export": ("Certificat d'exportation temporaire d'un bien culturel (hors UE) — le conseil confirme", "Temporary export certificate for a cultural good (outside the EU) — counsel confirms"),
    "exposure": ("Plan d'exposition à la lumière (lux, durée)", "Light-exposure plan (lux, duration)"),
}
ALWAYS = [("condition", "Rapport de condition au départ et au retour", "Condition report at departure and on return"),
          ("facility", "Rapport d'installation de l'emprunteur (facility report)", "Borrower's facility report"),
          ("agreement", "Convention de prêt : redevance, assurance clou à clou à la valeur agréée, convoyeurs", "Loan agreement: fee, nail-to-nail insurance at the agreed value, couriers")]


def paperwork(feas: dict) -> list[dict]:
    out = []
    seen = set()
    for r in feas.get("reasons") or []:
        code = r.get("code")
        if code in PAPERWORK and code not in seen:
            seen.add(code); fr, en = PAPERWORK[code]; out.append({"code": code, "fr": fr, "en": en})
    for code, fr, en in ALWAYS:
        out.append({"code": code, "fr": fr, "en": en})
    return out


def _money(x: float) -> float:
    return round(float(x) + 1e-9, 2)


def dossier(rows: list[dict], recs_by_ref: dict, destination: str = "eu", values: dict | None = None, tariff: dict | None = None) -> dict:
    """The dossier for a shortlist. `values` = {ref: agreed value in euro} as the curator typed them (None/absent = not set).
    A work the assistant flagged NO travels nothing and costs nothing; the shipment and the couriers are shared across the works that travel."""
    t = tariff or load_tariff(); values = values or {}
    zone = "outside_eu" if outside_eu(destination) else "eu"
    travelling = [r for r in rows if (r.get("feasibility") or {}).get("flag") != NO]
    n = len(travelling)
    transport_share = _money(t["transport_per_shipment_eur"][zone] / n) if n else 0.0
    courier_share = _money(2 * t["courier_per_trip_eur"][zone] / n) if n else 0.0
    out_rows, missing = [], 0
    tot = {"fee": 0.0, "packing": 0.0, "condition": 0.0, "transport": 0.0, "courier": 0.0, "value": 0.0, "premium": 0.0, "subtotal": 0.0, "total": 0.0}
    for r in rows:
        rec = recs_by_ref.get(r["ref"]) or {}
        record = rec.get("record") or {}
        cat = category(record)
        feas = r.get("feasibility") or {}
        travels = feas.get("flag") != NO
        v = values.get(r["ref"])
        try:
            v = float(str(v).replace(" ", "").replace(",", ".")) if v not in (None, "") else None
        except ValueError:
            v = None
        if travels and v is None:
            missing += 1
        fee = t["fee_per_work_eur"][cat] if travels else 0.0
        packing = t["packing_per_work_eur"][cat] if travels else 0.0
        cond = t["condition_report_per_work_eur"] if travels else 0.0
        tr = transport_share if travels else 0.0
        cr = courier_share if travels else 0.0
        premium = _money(v * t["insurance_rate_pct"] / 100.0) if (travels and v is not None) else None
        subtotal = _money(fee + packing + cond + tr + cr)
        total = _money(subtotal + (premium or 0.0))
        row = {"ref": r["ref"], "title": r.get("title"), "author": r.get("author"), "date": r.get("date"), "category": cat, "travels": travels, "flag": feas.get("flag"),
               "paperwork": paperwork(feas) if travels else [], "fee": fee, "packing": packing, "condition": cond, "transport": tr, "courier": cr,
               "value": v, "premium": premium, "subtotal": subtotal, "total": total}
        out_rows.append(row)
        for k in ("fee", "packing", "condition", "transport", "courier", "subtotal", "total"):
            tot[k] = _money(tot[k] + row[k])
        if v is not None and travels:
            tot["value"] = _money(tot["value"] + v)
        if premium:
            tot["premium"] = _money(tot["premium"] + premium)
    return {"rows": out_rows, "totals": tot, "travelling": n, "not_travelling": len(rows) - n, "missing_values": missing,
            "zone": zone, "insurance_rate_pct": t["insurance_rate_pct"], "tariff_version": t["version"], "version": VERSION}


def loans_overview(recs: list[dict], loan_requests_fn, today: datetime.date | None = None) -> dict:
    """The loans half of the tab: requests waiting for a decision (with the assistant's view computed now), loans agreed and not yet
    departed, works out on loan today, and the declined count. `loan_requests_fn(rec)` is the Workbench's loan register of one object."""
    waiting, agreed, out, declined = [], [], [], 0
    for rec in recs:
        coll = rec.get("collection") or {}
        if (coll.get("collection_status") or "IN_COLLECTION") == "ON_LOAN":
            out.append({"ref": rec["objectId"], "title": (rec.get("record") or {}).get("title"), "borrower": coll.get("borrower"), "venue": coll.get("venue"),
                        "city": coll.get("city"), "country": coll.get("country"), "until": coll.get("until"), "loan_from": coll.get("loan_from")})
        for q in loan_requests_fn(rec) or []:
            item = {"ref": rec["objectId"], "title": (rec.get("record") or {}).get("title"), **{k: q.get(k) for k in ("seq", "ts", "borrower", "venue", "city", "country", "loan_from", "until", "exhibition")}}
            if q.get("dossier_id"):                                              # v0.2.2: the request carries its dossier
                ds = q.get("dossier") or {}
                item.update({"dossier_id": q.get("dossier_id"), "dossier_n": len(ds.get("works") or []), "dossier_total": (ds.get("totals") or {}).get("total"),
                             "this_total": (q.get("this_work") or {}).get("total")})
            if q.get("waits"):
                item["feasibility"] = feasibility(rec, q.get("country") or "eu", today); waiting.append(item)
            elif (q.get("decision") or {}).get("type") == "LoanAgreed":
                if (coll.get("collection_status") or "IN_COLLECTION") != "ON_LOAN":
                    agreed.append(item)
            elif (q.get("decision") or {}).get("type") == "LoanDeclined":
                declined += 1
    waiting.sort(key=lambda x: str(x.get("ts") or "")); agreed.sort(key=lambda x: str(x.get("loan_from") or "")); out.sort(key=lambda x: str(x.get("until") or ""))
    return {"waiting": waiting, "agreed": agreed, "on_loan": out, "declined": declined}
