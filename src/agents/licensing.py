"""licensing.py - Lantern (sample museum: MNAR) - Cachet v1: the licence tiers, as rules (tracker E-05b; design note
docs/design-notes/revenue-path-licences-loans.md section 2).

The brief's line for the Rights & Licensing agent has two verbs: it *determines* rights (cachet_v0.decide - the rules R0-R6) and it
*manages licences*. This module is the second verb: given a request to use an image of an object, and the rights decision the agent
already took for that object, it answers by rule which TIER the request falls in, what the licence would say, and who acts:

    OPEN_ACCESS        public-domain work + a photograph the museum may give away (open-licence list, or its own photograph cleared)
                       + a non-commercial use  ->  free, with the credit line; THE ASSISTANT ISSUES IT (L3 - acts within policy: the
                       licence is a statement of what is already free, not a negotiation)
    RATE_CARD          the same image, a commercial or large editorial use  ->  a draft licence from the museum's rate card (fee, term,
                       territory); the rights officer signs or declines
    REFERRED           an in-copyright work  ->  no licence from the museum; the requester is referred to the rights holder's society
                       (ADAGP for most French artists); the record text may still be quoted (Licence Ouverte)
    NEEDS_DEPOSITOR    a deposited work, any use but open access  ->  reproduction licences are the owner's to grant under the deposit
                       agreement; the request is referred to the owner (v0.2, 13 Oct 2026: open access is unaffected by a deposit)
    NEEDS_CONSENT      an identifiable person in the photograph  ->  blocked until that person's consent
    NOT_LICENSABLE     no rights decision yet, an undetermined status, a photograph whose own rights are not cleared (a third party's,
                       or the museum's reserved staff copy) - with the reason; the record text stays free under Licence Ouverte

v0.3 (19 Oct 2026, unit 42): WHO HOLDS EACH PHOTOGRAPH'S RIGHTS. A photograph attached to a record (MediaAttached) states its
rights holder - the museum's own studio, an open licence, a third party, or unknown - and the museum's photography policy, a
setting the museum supplies (MUSEUM_PHOTO_POLICY: "studio-owned" = photographs by our studio are museum-owned; "case-by-case",
the default = each photograph is cleared by a person). photo_rights() reads the two; Cachet records the result on its rights
decision (media_rights_holder, media_cleared), so every reader below keeps one test. A museum-owned photograph of a PUBLIC-DOMAIN
work is licensable as an image service: a faithful reproduction of a public-domain work of visual art carries no new copyright
(Directive (EU) 2019/790, art. 14), so what the museum supplies is its file and its terms. In copyright, a deposit and a person's
consent keep their tiers.

Pure functions, no Azure, no model: tested offline (src/agents/tests/test_licensing.py). The money is the museum's own rate card
(data/fixtures/licence-rate-card.json - fictional, labelled); the module never forecasts revenue, it prices one request.

Events this module shapes (written by the agent host for the assistant, by the Workbench for a person):
    LicenceRequested  {requester, organisation, use, format, territory, duration_months, purpose, channel}      - a person registers it
    LicenceAssessed   {tier, licence_code, fee_eur, currency, terms, credit_line, reason, reason_en, needs_human, rule_version}  - the assistant
    LicenceIssued     {licence_id, tier, fee_eur, terms, credit_line, issued_by_rule}  - the assistant (open access) or a person (rate card)
    LicenceDeclined   {reason}                                                        - a person
    LicenceRevoked    {licence_id, reason}                                            - the sequence/assistant after RightsRevoked (open licences)
"""
from __future__ import annotations
import datetime, json, os
from dataclasses import dataclass, asdict, field

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
RATE_CARD_FILE = os.path.join(REPO_ROOT, "data", "fixtures", "licence-rate-card.json")
RULE_VERSION = "licensing-policy-v0.3-2026-10-19"   # v0.3 (19 Oct, with Cachet v0.6): the photograph's rights holder (photo_rights); museum-owned photographs as an image service
# v0.2 line kept: RULE_VERSION = "licensing-policy-v0.2-2026-10-13"   # v0.2 (13 Oct, with Cachet v0.5): a deposit is read from the rights decision (basis.deposit, or an old BLOCKED_DEPOT); open access is unaffected by it, any other use goes to the owner
AGENT_ID = "cachet"
ACTOR = {"type": "agent", "id": AGENT_ID, "display": "Cachet - assistant droits et licences (niveau 3)"}
CREDIT_LINE = "Musée National des Arts Réunis"
RIGHTS_SOCIETY = "ADAGP (Société des auteurs dans les arts graphiques et plastiques)"

TIERS = ("OPEN_ACCESS", "RATE_CARD", "REFERRED", "NEEDS_DEPOSITOR", "NEEDS_CONSENT", "NOT_LICENSABLE")
USES = ("personal", "education", "research", "editorial", "catalogue", "commercial", "advertising", "film_tv")
NON_COMMERCIAL = ("personal", "education", "research")
FORMATS = ("web", "print", "high_resolution")
TERRITORIES = ("france", "eu", "world")

# v0.3 (unit 42): the photograph's rights holder, as the intake records it (MediaAttached.rights_holder), and the museum's policy
PHOTO_HOLDERS = ("museum", "open_licence", "third_party", "unknown")
PHOTO_POLICIES = ("case-by-case", "studio-owned")
OPEN_WORDS = ("cc0", "cc by", "cc-by", "licence ouverte", "open licence", "domaine public", "public domain")   # the open licences readers accept


@dataclass
class Assessment:
    tier: str
    licence_code: str                   # what the licence is called in the register
    fee_eur: float = 0.0
    currency: str = "EUR"
    duration_months: int | None = None
    territory: str | None = None
    terms: str = ""                     # the sentence the licence carries (French)
    terms_en: str = ""
    credit_line: str = CREDIT_LINE
    reason: str = ""                    # why this tier (French)
    reason_en: str = ""
    needs_human: bool = True
    escalate_to: str | None = "RightsOfficer"
    issued_by_rule: bool = False        # True only for OPEN_ACCESS - the assistant issues within policy
    basis: dict = field(default_factory=dict)
    rule_version: str = RULE_VERSION


# ----------------------------------------------------------------------------- the rate card (the museum's own numbers)
def load_rate_card(path: str = RATE_CARD_FILE) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def price(rate_card: dict, use: str, fmt: str, territory: str, duration_months: int) -> tuple[float, int, str]:
    """The rate-card fee for one image: base by use x format, x territory factor, x term factor. Returns (fee, months, territory)."""
    tiers = rate_card["tiers"]
    base = tiers.get(use, {}).get(fmt)
    if base is None:
        base = tiers.get(use, {}).get("print", 0.0)
    terr = rate_card["territory_factor"].get(territory, 1.0)
    months = duration_months or rate_card["default_duration_months"]
    term = 1.0 if months <= rate_card["default_duration_months"] else rate_card["long_term_factor"]
    return round(float(base) * terr * term, 2), months, territory


# ----------------------------------------------------------------------------- the photograph's rights (v0.3, unit 42)
def photo_policy(environ=None) -> str:
    """The museum's photography policy - a setting the museum supplies (MUSEUM_PHOTO_POLICY). Anything else reads as the default,
    "case-by-case": no photograph is cleared without a person."""
    v = str((environ if environ is not None else os.environ).get("MUSEUM_PHOTO_POLICY") or "").strip().lower()
    return v if v in PHOTO_POLICIES else "case-by-case"


def studio_credit(environ=None) -> str:
    """The credit line the museum's own studio signs with (MUSEUM_STUDIO_CREDIT), used to recognise a photograph attached before the
    intake recorded its rights holder. Empty = not set: such a photograph stays "unknown"."""
    return str((environ if environ is not None else os.environ).get("MUSEUM_STUDIO_CREDIT") or "").strip()


def names_open_licence(text) -> bool:
    t = str(text or "").lower()
    return any(k in t for k in OPEN_WORDS)


def photo_rights(media: dict | None, policy: str = "case-by-case", studio: str = "") -> dict:
    """Who holds one photograph's rights, and is it cleared for the museum to give or license? `media`: the latest MediaAttached
    payload (None = no photograph). holder: museum | open_licence | third_party | unknown | none. The holder the intake recorded
    wins; a photograph attached before v0.3 is read from its licence (an open one named) or its credit (the studio's). An "open
    licence" that names none is unknown. Cleared: an open licence always; the museum's own studio only under "studio-owned"."""
    if not media:
        return {"holder": "none", "cleared": False, "licence": "", "credit": "", "why": "no photograph attached"}
    lic, credit = str(media.get("licence") or "").strip(), str(media.get("credit") or "").strip()
    holder = str(media.get("rights_holder") or "").strip().lower()
    why = "recorded at intake"
    if holder not in PHOTO_HOLDERS:
        if names_open_licence(lic):
            holder, why = "open_licence", "its licence names an open licence"
        elif studio and studio.lower() in credit.lower():
            holder, why = "museum", "its credit is the museum's studio (MUSEUM_STUDIO_CREDIT)"
        else:
            holder, why = "unknown", "no rights holder recorded"
    if holder == "open_licence" and not names_open_licence(lic):
        holder, why = "unknown", "an open licence was ticked but none is named"
    cleared = holder == "open_licence" or (holder == "museum" and policy == "studio-owned")
    if holder == "museum" and not cleared:
        why += "; the museum's policy is case by case: a person clears it"
    return {"holder": holder, "cleared": cleared, "licence": lic, "credit": credit, "why": why}


# ----------------------------------------------------------------------------- the rules
def photograph_open(rights_payload: dict, open_licence: bool) -> bool:
    """May the museum give the photograph away? Yes when the object is on the open-licence list, or when its own photograph has been
    cleared (media_cleared on the rights decision). A reserved staff copy or a third party's photograph: no."""
    p = rights_payload or {}
    if open_licence:
        return True
    return p.get("media_licence_code") == "MEDIA_SEPARATE" and bool(p.get("media_cleared"))


def assess(request: dict, rights_payload: dict | None, open_licence: bool, rate_card: dict | None = None,
           today: datetime.date | None = None) -> Assessment:
    """One request, one object, one answer. `request`: use (USES), format (FORMATS), territory (TERRITORIES), duration_months.
    `rights_payload`: the latest RightsDetermined payload for the object (None = no decision yet)."""
    rate_card = rate_card or load_rate_card()
    use = (request.get("use") or "editorial").lower()
    fmt = (request.get("format") or "web").lower()
    territory = (request.get("territory") or "france").lower()
    months = int(request.get("duration_months") or 0)
    status = (rights_payload or {}).get("rights_status") or "NOT_CLEARED"
    basis = {"rights_status": status, "use": use, "format": fmt, "territory": territory, "open_licence_photograph": open_licence,
             "media_licence_code": (rights_payload or {}).get("media_licence_code"), "rights_rule": (rights_payload or {}).get("rule")}

    if rights_payload is None or status in ("NOT_CLEARED", "UNDETERMINED", "PENDING_OOC_6_MONTHS"):
        return Assessment("NOT_LICENSABLE", "NONE", needs_human=True, basis=basis,
                          reason="Pas de décision de droits exploitable : recherche diligente ou décision du service des droits nécessaire avant toute licence. Le texte de la notice reste libre (Licence Ouverte).",
                          reason_en="No usable rights decision: a diligent search or the rights officer's decision is needed before any licence. The record text stays free (Licence Ouverte).")
    deposit = status == "BLOCKED_DEPOT" or bool(((rights_payload or {}).get("basis") or {}).get("deposit"))
    open_access = status == "PUBLIC_DOMAIN" and use in NON_COMMERCIAL and photograph_open(rights_payload, open_licence)
    if deposit and not open_access:
        return Assessment("NEEDS_DEPOSITOR", "NONE", needs_human=True, basis=basis,
                          reason="Œuvre en dépôt : la licence de reproduction relève du propriétaire (convention de dépôt) ; la demande lui est transmise.",
                          reason_en="Deposited work: reproduction licences are the owner's to grant under the deposit agreement; the request is referred to the owner.")
    if status == "QUARANTINE_IMAGE_RIGHTS":
        return Assessment("NEEDS_CONSENT", "NONE", needs_human=True, basis=basis,
                          reason="Personne identifiable sur la photographie : licence bloquée jusqu'au consentement de la personne (Code civil art. 9).",
                          reason_en="An identifiable person appears in the photograph: no licence until that person consents (Civil Code art. 9).")
    if status == "IN_COPYRIGHT":
        return Assessment("REFERRED", "REFERRAL", needs_human=False, escalate_to=None, basis=basis,
                          reason=f"Œuvre protégée : le musée ne concède pas de licence sur l'image ; demande à adresser à l'ayant droit ou à sa société de gestion ({RIGHTS_SOCIETY}). Le texte de la notice peut être cité.",
                          reason_en=f"In copyright: the museum grants no licence on the image; the request goes to the rights holder or its collecting society ({RIGHTS_SOCIETY}). The record text may be quoted.")
    if status == "LICENSED_PUBLIC":
        return Assessment("NOT_LICENSABLE", "NONE", needs_human=False, escalate_to=None, basis=basis,
                          reason="Information pratique : pas d'image à concéder ; le texte est publié sous la licence du musée.",
                          reason_en="Practical information: no image to license; the text is published under the museum's licence.")
    # PUBLIC_DOMAIN from here
    museum_photo = (rights_payload or {}).get("media_rights_holder") == "museum" and not open_licence
    basis["photo_rights_holder"] = (rights_payload or {}).get("media_rights_holder") or None
    service_fr = (" Photographie du musée : la reproduction fidèle d'une œuvre du domaine public ne crée pas de droit nouveau (directive (UE) "
                  "2019/790, art. 14) ; le musée fournit son fichier et ses conditions (service d'image).") if museum_photo else ""
    service_en = (" The museum's own photograph: a faithful reproduction of a public-domain work carries no new copyright (Directive (EU) "
                  "2019/790, art. 14); the museum supplies its file and its terms (an image service).") if museum_photo else ""
    if not photograph_open(rights_payload, open_licence):
        return Assessment("NOT_LICENSABLE", "NONE", needs_human=True, basis=basis,
                          reason="Œuvre du domaine public, mais les droits propres de la photographie ne sont pas établis (photographe / agence, ou copie de travail réservée) : pas de licence sur cette image ; une nouvelle prise de vue peut être commandée (tarif).",
                          reason_en="Public-domain work, but the photograph's own rights are not cleared (photographer / agency, or a reserved staff copy): no licence on this image; new photography can be ordered (rate card).")
    if use in NON_COMMERCIAL:
        return Assessment("OPEN_ACCESS", "OPEN-ACCESS-CC-BY-4.0", fee_eur=0.0, duration_months=None, territory="world",
                          terms=f"Image libre d'utilisation à des fins personnelles, pédagogiques et de recherche, avec la mention « {CREDIT_LINE} ». Œuvre du domaine public ; photographie du musée sous licence ouverte." + service_fr,
                          terms_en=f"Image free to use for personal, educational and research purposes, with the credit \"{CREDIT_LINE}\". Public-domain work; the museum's photograph under an open licence." + service_en,
                          reason="Domaine public et photographie libre : la politique d'accès ouvert du musée s'applique ; l'assistant délivre la licence dans le cadre de la politique.",
                          reason_en="Public domain and an open photograph: the museum's open-access policy applies; the assistant issues the licence within policy.",
                          needs_human=False, escalate_to=None, issued_by_rule=True, basis=basis)
    fee, months, terr = price(rate_card, use, fmt, territory, months)
    label = rate_card["use_labels"].get(use, {})
    return Assessment("RATE_CARD", f"RATE-CARD-{use.upper()}", fee_eur=fee, duration_months=months, territory=terr,
                      terms=f"Licence non exclusive pour un usage {label.get('fr', use)} ({fmt}), territoire {terr}, {months} mois, {fee:.2f} € HT par image, mention « {CREDIT_LINE} » obligatoire ; selon le barème du musée." + service_fr,
                      terms_en=f"Non-exclusive licence for {label.get('en', use)} use ({fmt}), territory {terr}, {months} months, EUR {fee:.2f} excl. VAT per image, credit \"{CREDIT_LINE}\" required; per the museum's rate card." + service_en,
                      reason="Domaine public et photographie libre, usage commercial ou éditorial : projet de licence au barème ; le service des droits signe.",
                      reason_en="Public domain and an open photograph, a commercial or editorial use: a draft licence at the rate card; the rights officer signs.",
                      needs_human=True, escalate_to="RightsOfficer", issued_by_rule=False, basis=basis)


# ----------------------------------------------------------------------------- events
def licence_id(ref: str, seq: int) -> str:
    return f"LIC-{ref}-{seq:04d}"


def assessed_event(ref: str, seq: int, request_seq: int, a: Assessment, ts: str) -> dict:
    return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "LicenceAssessed", "ts": ts, "actor": ACTOR,
            "payload": {**asdict(a), "request_seq": request_seq, "decidedBy": AGENT_ID}}


def issued_event(ref: str, seq: int, request_seq: int, a: Assessment, ts: str) -> dict:
    """Open access only: the assistant issues what is already free. Anything with a fee is a person's signature (the Workbench)."""
    if not a.issued_by_rule:
        raise ValueError("the assistant issues open-access licences only; a rate-card licence is a person's signature")
    return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "LicenceIssued", "ts": ts, "actor": ACTOR,
            "payload": {"licence_id": licence_id(ref, seq), "tier": a.tier, "licence_code": a.licence_code, "fee_eur": 0.0, "currency": "EUR",
                        "terms": a.terms, "terms_en": a.terms_en, "credit_line": a.credit_line, "territory": a.territory, "duration_months": None,
                        "request_seq": request_seq, "issued_by_rule": True, "rule_version": RULE_VERSION, "decidedBy": AGENT_ID}}


def pending_requests(events_by_object: dict[str, list[dict]]) -> list[tuple[str, dict]]:
    """Requests the assistant has not answered: a LicenceRequested with no LicenceAssessed carrying its request_seq."""
    out = []
    for ref, evs in events_by_object.items():
        answered = {int((e.get("payload") or {}).get("request_seq") or 0) for e in evs if e.get("type") == "LicenceAssessed"}
        for e in evs:
            if e.get("type") == "LicenceRequested" and int(e.get("seq") or 0) not in answered:
                out.append((ref, e))
    return sorted(out, key=lambda x: (str(x[1].get("ts") or ""), x[0]))


def latest_rights(evs: list[dict]) -> dict | None:
    rd = [e for e in evs if e.get("type") == "RightsDetermined"]
    return (max(rd, key=lambda e: int(e.get("seq") or 0)).get("payload") or {}) if rd else None


def revocations(evs: list[dict], ts: str) -> list[dict]:
    """After a RightsRevoked (or a blocking RightsDetermined): the open licences still standing are revoked, one event each; licences
    with a fee are a contract - they are NOT revoked by the system but listed for the rights officer (returned separately)."""
    evs = sorted(evs, key=lambda e: int(e.get("seq") or 0))
    revoked_at = max([int(e.get("seq") or 0) for e in evs if e.get("type") == "RightsRevoked"] or [0])
    rd = latest_rights(evs)
    blocking = rd is not None and rd.get("metadata_licence_code") == "TEXT_BLOCKED"
    if not revoked_at and not blocking:
        return []
    already = {(e.get("payload") or {}).get("licence_id") for e in evs if e.get("type") == "LicenceRevoked"}
    out, seq = [], max(int(e.get("seq") or 0) for e in evs)
    for e in evs:
        if e.get("type") != "LicenceIssued":
            continue
        p = e.get("payload") or {}
        if p.get("licence_id") in already or not p.get("issued_by_rule"):
            continue
        seq += 1
        out.append({"id": f"{e['objectId']}:{seq:04d}", "objectId": e["objectId"], "seq": seq, "type": "LicenceRevoked", "ts": ts, "actor": ACTOR,
                    "payload": {"licence_id": p.get("licence_id"), "reason": "rights_revoked" if revoked_at else "rights_blocked",
                                "note": "Droits révoqués ou bloqués : la licence d'accès ouvert est retirée ; les licences payantes signées sont des contrats et sont signalées au service des droits.",
                                "note_en": "Rights revoked or blocked: the open-access licence is withdrawn; signed fee-bearing licences are contracts and are flagged to the rights officer.",
                                "rule_version": RULE_VERSION, "decidedBy": AGENT_ID}})
    return out


def fold_licences(evs: list[dict]) -> dict:
    """The licence register of one object, as the Workbench board and the page read it."""
    reg = {"requests": [], "issued": [], "declined": [], "revoked": [], "open_requests": 0, "fees_eur": 0.0}
    assessed = {int((e.get("payload") or {}).get("request_seq") or 0): e for e in evs if e.get("type") == "LicenceAssessed"}
    decided = {int((e.get("payload") or {}).get("request_seq") or 0) for e in evs if e.get("type") in ("LicenceIssued", "LicenceDeclined")}
    revoked_ids = {(e.get("payload") or {}).get("licence_id") for e in evs if e.get("type") == "LicenceRevoked"}
    for e in sorted(evs, key=lambda e: int(e.get("seq") or 0)):
        t, p = e.get("type"), e.get("payload") or {}
        if t == "LicenceRequested":
            seq = int(e.get("seq") or 0)
            a = assessed.get(seq)
            reg["requests"].append({"seq": seq, "ts": e.get("ts"), **p, "assessment": (a or {}).get("payload"), "decided": seq in decided})
            if seq not in decided and not ((a or {}).get("payload") or {}).get("issued_by_rule"):
                reg["open_requests"] += 1
        elif t == "LicenceIssued":
            reg["issued"].append({"seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor"), **p, "revoked": p.get("licence_id") in revoked_ids})
            if p.get("licence_id") not in revoked_ids:
                reg["fees_eur"] += float(p.get("fee_eur") or 0)
        elif t == "LicenceDeclined":
            reg["declined"].append({"seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor"), **p})
        elif t == "LicenceRevoked":
            reg["revoked"].append({"seq": e.get("seq"), "ts": e.get("ts"), **p})
    reg["fees_eur"] = round(reg["fees_eur"], 2)
    return reg
