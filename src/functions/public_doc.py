"""The ONE public-document schema, as shipped inside the Function App (which deploys from src/functions alone and cannot import data/).

6 Oct 2026: the sequence had carried its own copy of data/create_indexes.record_to_doc; when the three practical-information fields
(record_type · category · valid_to) and the English text were added to the canonical builder, the copy was not updated, so the first
INFO entries were published WITHOUT them - the visitor page's hours lookup (category eq 'hours') found nothing and an English question
had no English text to match. This module is now the builder the sequence uses, and tests/test_publishing.py asserts, field by
field, that it produces exactly what data/create_indexes.record_to_doc produces - drift fails the build.
"""
import re
import unicodedata
import zlib

DEMO_INSTITUTION = "Musée National des Arts Réunis"
DEMO_WINGS = {"peinture": "Aile des Peintures", "sculpture": "Aile des Sculptures", "arts graphiques": "Cabinet des Arts graphiques (sur rendez-vous)",
              "arts décoratifs": "Galerie des Objets d'art", "archéologie et antiquités": "Galerie des Antiquités"}
ATTRIBUTION = ("Source : base Joconde, Ministère de la Culture, sous Licence Ouverte / Open Licence 2.0 — extraction du 2026-09-15 ; "
               "notice adaptée pour la démonstration (établissement détenteur remplacé par le MNAR, musée fictif).")


def demo_location(rec):
    wing = DEMO_WINGS.get((rec.get("group") or "").strip().lower(), "Réserves (CCE Vaux-la-Rivière)")
    return f"Palais des Arts Réunis · {wing} · salle {1 + zlib.crc32(str(rec.get('ref')).encode('utf-8')) % 24:02d}"


def valid_to(v):
    """An ISO date ('2026-11-12') or nothing -> the index's DateTimeOffset or None (null = no expiry)."""
    if not v: return None
    v = str(v).strip()
    return v if "T" in v else f"{v}T23:59:59Z"


def _fold(text):
    """For the test only: spaces collapsed, accents folded, lower-case (cachet_v0._fold)."""
    s = unicodedata.normalize("NFKD", " ".join(str(text or "").split()))
    return s.encode("ascii", "ignore").decode("ascii").lower()


def _states_deposit(clause):
    """cachet_v0.states_deposit (v0.5.1, 13 Oct 2026; unchanged in v0.5.2): the clause BEGINS with 'dépôt'/'depot' or says 'en dépôt';
    a clause that states a prohibition (« interdiction de prêt et de dépôt », musée Condé) never does."""
    c = _fold(clause)
    return "interdiction" not in c and (c.startswith("depot") or re.search(r"\ben depot", c) is not None)


# (v0.1.14, rule v0.5.2): the deposit field is Joconde's « Lieu de dépôt » - a PLACE. cachet_v0's reading, line for line
# (deposit_place, deposit_received, deposit_clause, placed_at): test_cachet_policy compares them on the real records.
def _field(rec, k):
    return [c for c in (" ".join(x.split()) for x in str(rec.get(k) or "").split(";")) if c]


def _key(text):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", _fold(text)).split())


def _holding(rec):
    """cachet_v0.holding_museum: museum_name (MNAR, the stand-in) and the source museum (« musée des Augustins »), as keys."""
    names = (str(rec.get(k) or "").split(" — ")[0] for k in ("museum_name", "source_museum", "museum_key", "source_museum_key"))
    return {k for k in map(_key, names) if k}


def _names_one_of(clauses, names):
    for p in map(_key, clauses):
        if any(p == n or (" " in p and n.startswith(p + " ")) or (" " in n and p.startswith(n + " ")) for n in names):
            return True
    return False


def _place(rec):
    """cachet_v0.deposit_place: « dépôt ; Toulouse ; chambre de commerce » -> ['chambre de commerce', 'Toulouse']; None: no place."""
    clauses = _field(rec, "deposit")
    i = next((n for n, c in enumerate(clauses) if _states_deposit(c)), None)
    if i is None:
        return None
    j = next((n for n in range(i + 1, len(clauses)) if _states_deposit(clauses[n])), len(clauses))
    m = re.search(r"\bd[eé]p[oô]ts?\s+(?:à|a|au|aux)\s+(\S.*)$", unicodedata.normalize("NFC", clauses[i]), re.I)
    place = ([m.group(1)] if m else []) + clauses[i + 1:j][::-1]
    return place or None


def _received(rec):
    """cachet_v0.deposit_received: the legal status states the deposit, or the Lieu de dépôt is the museum itself on a work the
    legal status does not make the museum's own (« propriété de l'Etat ; achat », notice 00000083429)."""
    legal = _field(rec, "legal_status")
    if any(_states_deposit(c) for c in legal):
        return True
    place, here = _place(rec), _holding(rec)
    return bool(place) and _names_one_of(place, here) and not _names_one_of(legal, here)


def _owner_credit(legal):
    for c in legal:
        m = re.match(r"propri[ée]t[ée]\s+((?:de|du|des)\s+\S.*|d['’]\s*\S.*)$", unicodedata.normalize("NFC", c), re.I)
        if m:
            return f"Dépôt {m.group(1)}"
    return None


def _names_depositor(clause):
    return _states_deposit(clause) and re.match(r"(?:mis )?(?:en )?depots? (?:(?:de|du|des)\b|d')", _fold(clause)) is not None


def deposit_mention(rec):
    """13 Oct 2026: a deposited work's public record names the deposit, as a museum's does (Code du patrimoine L. 451-9 ff.: the
    deposit contract fixes « les mentions à faire figurer dans la documentation »). v0.1.14 (rule v0.5.2): a deposit RECEIVED only -
    the clause of the legal status that states it, in the record's own words; a bare 'dépôt' gives way to a clause that names the
    deposit (fixture SYN-0004), then to the owner the legal status names (« Dépôt de l'Etat », notice 00000083429). None when the
    work is not a deposit received - a work the museum placed elsewhere is its own (placed_mention). cachet_v0.deposit_clause's words."""
    if not _received(rec):
        return None
    legal, dep = _field(rec, "legal_status"), _field(rec, "deposit")
    hits = [x for x in legal if _states_deposit(x)]
    named = [x for x in hits if _fold(x) != "depot"] + [x for x in dep if _names_depositor(x)]
    clause = named[0] if named else (_owner_credit(legal) or (hits or ["dépôt"])[0])
    return f"Dépôt / On deposit : {clause[:1].upper()}{clause[1:]}"


def placed_mention(rec):
    """v0.1.14 (13 Oct 2026, rule v0.5.2): the museum's own work deposited elsewhere says where it is - « Déposé à / Placed at :
    chambre de commerce, Toulouse » (cachet_v0.placed_at's words); it is the public location, never a gallery room. None: no place
    in the Lieu de dépôt, or the place is the museum itself."""
    place = _place(rec)
    if not place or _names_one_of(place, _holding(rec)):
        return None
    return f"Déposé à / Placed at : {', '.join(place)}"


def record_to_doc(rec, scope, synthetic, corpus_version="m1-2026-09"):
    """Identical to data/create_indexes.record_to_doc - keep the two in step (the test compares them)."""
    placed = placed_mention(rec)
    if rec.get("on_loan") and rec.get("location"):
        location = rec["location"]                    # v0.1.7 (7 Oct): a work on loan says where it is
    elif placed:
        location = placed                             # v0.1.14 (13 Oct): a work placed elsewhere says where it is - no gallery room
    elif synthetic and rec.get("location"):
        location = rec["location"]
    else:
        location = demo_location(rec)
    source_museum = "" if synthetic else (rec.get("museum_name") or rec.get("museum_key") or "")
    inventory = str(rec.get("inventory") or "").split(";")[0].strip()                 # 8 Oct 2026: the number printed on the label - 8 of 9 false refusals on the first live run asked for it
    parts = [rec.get("title"), rec.get("author"), rec.get("date"), rec.get("domain"), rec.get("denomination"),
             rec.get("technique"), deposit_mention(rec), placed,   # 13 Oct 2026: the deposit credit, or where the work is placed - where a label puts it, inside the 1,200 characters the guide reads
             rec.get("description"), rec.get("description_en"), rec.get("subject"), rec.get("history"),
             (f"N° d'inventaire : {inventory} · Inventory number: {inventory}" if inventory else None), DEMO_INSTITUTION,
             None if placed and location == placed else location]
    content = " · ".join(str(x) for x in parts if x)
    attribution = ATTRIBUTION if not synthetic else "Synthetic fixture (MNAR, fictional) — not a real object."
    return {
        "id": re.sub(r"[^A-Za-z0-9_\-=]", "_", str(rec["ref"])), "objectId": rec["ref"], "title": rec.get("title") or "", "author": rec.get("author") or "",
        "date": rec.get("date") or "", "domain": rec.get("domain") or "", "group": rec.get("group") or "",
        "museum": DEMO_INSTITUTION, "location": location, "content": content,
        "source_museum": source_museum, "source_record": (rec.get("pop_url") or "") if not synthetic else "", "isStandIn": not synthetic,
        "rights_status": "NOT_CLEARED", "scope": scope, "isSynthetic": bool(synthetic),
        "has_image": bool(rec.get("has_image")), "pop_url": rec.get("pop_url") or "", "attribution": attribution,
        "corpus_version": corpus_version,
        "inventory": inventory,                        # 8 Oct 2026: the label's number, searchable through content, filterable here
        "image_open": bool(rec.get("image_open")),   # 8 Oct 2026: the visitor may download the photograph free of charge with the credit line (set by the sequence)
        "record_type": (rec.get("record_type") or "object"), "category": rec.get("category") or "",
        "valid_to": valid_to(rec.get("valid_to")),
    }
