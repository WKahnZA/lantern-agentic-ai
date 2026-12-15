"""cachet_v0.py - Lantern (sample museum: MNAR) - tracker E-05 (first cut, 30 Sept 2026)

CACHET, the Rights & Licensing assistant (autonomy level 3: ACTS WITHIN POLICY - decides by rule, a person can override).
Reads one object's events, applies the museum's rights policy to the RECORD's own fields, and appends ONE event:

    RightsDetermined (next seq)  payload = { rights_status, rule, rule_version, basis, metadata_licence, media_licence,
                                             rightsstatements_uri, attribution, needs_human, escalate_to, decidedBy: "cachet" }

The policy is a PURE FUNCTION (decide(record, today) -> Decision) with no model call at all: the rules are the museum's,
not the AI's judgement (design note cachet-rights-licensing-agent.md §2). v0 reads the death year from the author string
with a regular expression; v1 adds the model as a READER for author strings the regex cannot parse, still
followed by the same rules. Every decision carries the rule that fired, so a rights officer can check it in one glance.

Rules, in order (the first that matches decides; R1 only records):
    R1 DEPOT          a clause of legal_status/deposit states a deposit -> no status of its own (v0.5, 13 Oct 2026): the rules below decide as
                      for any work; the decision records the deposit clause (basis.deposit, the credit the documentation quotes) and
                      that an onward loan (EXHIBIT_NEEDS_DEPOSITOR) and commercial reproduction licences need the owner's agreement.
                      v0.5.1: a clause states a deposit when it BEGINS with "dépôt"/"depot" or says "en dépôt"; one that states a
                      prohibition never does - « interdiction de prêt et de dépôt » is the condition of a gift (musée Condé), and R1
                      records it as a loan ban (basis.loan_prohibited, EXHIBIT_PROHIBITED); publication and licences are unaffected
                      v0.5.2: the deposit field is Joconde's « Lieu de dépôt » (DEPO) - a PLACE. A deposit RECEIVED (basis.deposit, as
                      above) is one the legal status states, or a Lieu de dépôt that is the museum itself on a work the legal status
                      does not make the museum's own (« propriété de l'Etat ; achat », notice 00000083429); its credit names the owner.
                      Any other place is the museum's own work placed elsewhere: basis.placed_at (« chambre de commerce, Toulouse »)
                      and its note; the copyright rules decide loans and licences - the museum lends its own work once recalled
    R1b IMAGE RIGHTS  a photograph showing an identifiable person  -> QUARANTINE_IMAGE_RIGHTS (Code civil art. 9: notice publishable, image needs consent)
    R2 PUBLIC_DOMAIN  public_domain_date already passed             -> PUBLIC_DOMAIN     (text and image of the WORK free; photo licence separate)
    R3 IN_COPYRIGHT   author died <= 70 years ago, or living, or the Joconde rights flag is set (R3c)
                                                                    -> IN_COPYRIGHT      (record text may publish; image blocked)
    R3b OUT OF COMMERCE  in copyright AND the record says the work is unavailable in commerce
                                                                    -> PENDING_OOC_6_MONTHS (CPI L. 138-1: EUIPO portal, six-month timer, opt-out)
    R4 PUBLIC_DOMAIN  author died > 70 years ago                    -> PUBLIC_DOMAIN
    R5 PUBLIC_DOMAIN  anonymous or uncertain attribution, work dated before 1850 (a century counts: "17e siècle")
                      or the named artist dead more than 120 years -> PUBLIC_DOMAIN     (public domain whoever the maker was)
    R5a PUBLIC_DOMAIN anonymous work whose latest possible date is more than 70 years ago (CPI L. 123-3: term from publication) -
                      unless the object carries a signature or mark (an author exists: orphan-work candidate -> R6)
    R6 UNDETERMINED   everything else                                -> UNDETERMINED      (escalate; diligent search; nothing publishes)
                      v0.5.3 (16 Oct 2026): before R6 is final the record is READ AGAIN where v0.5.2 never looks, then the same rules
                      decide - (a) the death year in « Précisions sur l'auteur » (author_note), only when the author field has none, given
                      to the right person (a « Nom : » prefix, or the one person the author field names; a copyist's dates never decide a
                      copy; co-authors need every death, CPI L. 123-2); (b) the date fields in full - « 712 av JC », a part of a century
                      by its LAST year (« 1ère moitié 19e siècle » -> 1850), open dates (« après 1893 ») never. A death year read in
                      today's « mort pour la France » window (1926-1955 in 2026: CPI L. 123-10 adds 30 years, only the death certificate
                      says so) stays with a person (decisions page 3b: hold). What stays with a person says why (basis.reason, the note).
                      Every decision v0.5.2 did not send to a person is unchanged, field by field (READ_AGAIN = False gives v0.5.2).
v0.6 (19 Oct 2026, unit 42): the photograph's licence reads WHO HOLDS ITS RIGHTS. The latest MediaAttached states it (the museum's
                  own studio, an open licence, a third party, or unknown) and the museum's photography policy decides the
                  museum's own (MUSEUM_PHOTO_POLICY, licensing.photo_rights). On a public-domain work: an open licence or a
                  museum-owned photograph under "studio-owned" is cleared (media_cleared, MEDIA_SEPARATE as before, so every reader
                  keeps one test); a third party's stays MEDIA_THIRD_PARTY; unknown, or the museum's under "case-by-case", stays to
                  clear. Every other status is unchanged: the work's rights always come first. A record with no MediaAttached
                  is decided as in v0.5.3, field by field.
Always: attribution string; RightsStatements.org / CC statement; two licences (record text, photograph); needs_human is
true for R1b, R3b and R6 (a person must act; a deposit does not set it) and for the FIRST public-domain decision on an object if the policy says so
(CONFIRM_FIRST_PD, default true - "a person confirms the first time" per the design note).

Run on the dev box (Cosmos DB is private), signed in with az login:
    python src/agents/cachet_v0.py --ref SYN-0001 --dry-run       # decide, print, write nothing
    python src/agents/cachet_v0.py --ref SYN-0001                 # decide and append RightsDetermined
    python src/agents/cachet_v0.py --fixtures --dry-run           # all synthetic fixtures: decision vs the fixture's expected outcome
    python src/agents/cachet_v0.py --all --dry-run                # the whole collection: distribution of decisions, no writes
Then:  python data/load_events.py --replay   (rights_status changes from NOT_CLEARED for the decided objects)
"""
from __future__ import annotations
import argparse, datetime, json, os, re, sys, unicodedata
from dataclasses import dataclass, asdict, field

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO_ROOT, "data"))

AGENT_ID = "cachet"
ACTOR = {"type": "agent", "id": AGENT_ID, "display": "Cachet - assistant droits et licences (niveau 3)"}
RULE_VERSION = "cachet-policy-v0.6-2026-10-19"   # v0.6 (19 Oct, unit 42): the photograph's rights holder (MediaAttached + the museum's policy) - media_rights_holder, media_cleared
# v0.5.3 line kept: RULE_VERSION = "cachet-policy-v0.5.3-2026-10-16"   # v0.5.3 (16 Oct; built 15 Oct 19:41, rebuilt 16 Oct - decisions page 3: "3 yes, hold, target after count"): a work v0.5.2 sends to a person is read again - the death year in « Précisions sur l'auteur » and the date fields in full (« av JC », part of a century) - then the same rules decide; a death in 1926-1955 is held with a person (« mort pour la France », CPI L. 123-10); what stays with a person says why; every other decision unchanged · v0.5.2 (13 Oct): the deposit field is a PLACE (Joconde's Lieu de dépôt) - 7 of the 8 Augustins "deposits" are the museum's own works placed elsewhere (basis.placed_at; loans and licences by copyright, the museum decides), 1 is the State's work deposited at the museum (credit « Dépôt de l'Etat »); image-rights and out-of-commerce decisions say In Copyright (InC), not the EU orphan-work statement · v0.5.1 (13 Oct): one deposit test - a clause states a deposit when it begins with "dépôt"/"depot" or says "en dépôt", never when it states a prohibition (the musée Condé's « interdiction de prêt et de dépôt » read as a deposit: 362 "deposits", 72 %); a donor's loan ban is recorded (basis.loan_prohibited, EXHIBIT_PROHIBITED) and blocks neither publication nor licences · v0.5 (13 Oct, Alex's decision: deposits as a live museum handles them - nothing invented): a deposit no longer blocks anything - the copyright rules decide as for any work; the decision records the deposit clause and its note; a loan needs the owner's agreement (EXHIBIT_NEEDS_DEPOSITOR); a consent letter on file changes no decision · v0.4 (9 Oct, withdrawn by v0.5): an invented gate - R1 blocked every deposit until a depositor's consent letter was on file · v0.3: the exhibition/travel permission on every decision (the loans piece of the brief's licensing agent)
# The third permission on every decision (design note revenue-path-licences-loans.md section 2): may the work leave and be shown
# elsewhere? Public exhibition is an act of representation (CPI L. 122-2 - counsel confirms the reading); a deposit travels only with
# the depositor's consent; an identifiable person's portrait is shown only with that person's consent (Code civil art. 9).
EXHIBITION = {"PUBLIC_DOMAIN": "EXHIBIT_FREE", "IN_COPYRIGHT": "EXHIBIT_NEEDS_RIGHTS_HOLDER", "PENDING_OOC_6_MONTHS": "EXHIBIT_NEEDS_RIGHTS_HOLDER",
              "BLOCKED_DEPOT": "EXHIBIT_NEEDS_DEPOSITOR", "QUARANTINE_IMAGE_RIGHTS": "EXHIBIT_NEEDS_CONSENT", "UNDETERMINED": "EXHIBIT_UNDETERMINED",
              "LICENSED_PUBLIC": "EXHIBIT_NA"}   # 2 Oct: reads the current (corrected) record - the rules are unchanged   # v0.1: English notes and licence codes in the event
CONFIRM_FIRST_PD = os.environ.get("CACHET_CONFIRM_FIRST_PD", "1") != "0"
TERM_YEARS = 70

RS = {
    "PUBLIC_DOMAIN": "https://creativecommons.org/publicdomain/mark/1.0/",
    "LICENSED_PUBLIC": "https://creativecommons.org/licenses/by/4.0/",                    # the museum's own text, under its own open licence (R0)
    "IN_COPYRIGHT": "http://rightsstatements.org/vocab/InC/1.0/",
    "UNDETERMINED": "http://rightsstatements.org/vocab/UND/1.0/",
    "BLOCKED_DEPOT": "http://rightsstatements.org/vocab/UND/1.0/",
    "QUARANTINE_IMAGE_RIGHTS": "http://rightsstatements.org/vocab/InC/1.0/",   # v0.5.2: In Copyright - the photograph is protected; a person's image rights add a consent (Code civil art. 9)
    "PENDING_OOC_6_MONTHS": "http://rightsstatements.org/vocab/InC/1.0/",      # v0.5.2: In Copyright - the out-of-commerce procedure (CPI L. 138-1) runs on a protected work
}   # v0.5.2 (13 Oct 2026): InC-OW-EU ("EU Orphan Work") is for works registered as orphan works (EUIPO database) - none of these are
ATTRIBUTION_REAL = ("Source : base Joconde, Ministère de la Culture, sous Licence Ouverte / Open Licence 2.0 - "
                    "notice adaptée pour la démonstration ; détenteur réel : {source_museum}")
ATTRIBUTION_SYN = "Objet fictif (fixture de démonstration) - Musée National des Arts Réunis, musée fictif"


@dataclass
class Decision:
    rights_status: str                 # PUBLIC_DOMAIN | IN_COPYRIGHT | UNDETERMINED | BLOCKED_DEPOT | QUARANTINE_IMAGE_RIGHTS | PENDING_OOC_6_MONTHS
    rule: str                          # R1..R6 - the rule that fired
    basis: dict = field(default_factory=dict)
    needs_human: bool = False
    escalate_to: str | None = None     # "RightsOfficer" when a person must act
    metadata_licence: str = ""
    media_licence: str = ""
    rightsstatements_uri: str = ""
    note: str = ""                     # French — the museum's working language
    note_en: str = ""                  # English — the Workbench shows the reader's language (both are written into the event)
    metadata_licence_code: str = ""    # TEXT_PUBLISHABLE | TEXT_BLOCKED
    media_licence_code: str = ""       # MEDIA_SEPARATE | MEDIA_BLOCKED | MEDIA_BLOCKED_CONSENT | MEDIA_THIRD_PARTY
    media_rights_holder: str = ""      # v0.6: museum | open_licence | third_party | unknown | none - from the latest MediaAttached ("" = not read)
    media_cleared: bool = False        # v0.6: the photograph may be given or licensed by the museum (an open licence, or its own under its policy)
    exhibition_code: str = ""          # v0.3 (7 Oct): may the WORK travel and be shown elsewhere? EXHIBIT_FREE | EXHIBIT_NEEDS_RIGHTS_HOLDER |
                                       # EXHIBIT_NEEDS_DEPOSITOR | EXHIBIT_NEEDS_CONSENT | EXHIBIT_UNDETERMINED | EXHIBIT_NA (information) - what a loan reads
                                       # v0.5.1: EXHIBIT_PROHIBITED - the donor's conditions forbid any loan (never replaces EXHIBIT_NA)
                                       # v0.5.2: a work placed elsewhere (basis.placed_at) keeps the copyright code - the museum owns it; it is recalled before a loan


# ----------------------------------------------------------------------------- reading the record (no model in v0)
def death_year(author: str | None) -> int | None:
    """The author's death year if the string carries life dates; 9999 = living ("(1962-)"); None = unknown."""
    if not author:
        return None
    m = re.search(r"(\d{4})\s*[-–]\s*(\d{4})\s*\)", author)
    if m:
        return int(m.group(2))
    m = re.search(r"(\d{4})\s*[-–]\s*\)", author)
    if m:
        return 9999
    m = re.search(r"\b(?:mort|died|†|décédé)\D{0,12}(\d{4})", author, re.I)
    if m:
        return int(m.group(1))
    return None


def first_year(text) -> int | None:
    """A year in the text - a 4-digit year, or a French century ("17e siècle" -> 1650, the middle of the century)."""
    t = str(text or "")
    m = re.search(r"\b(1[0-9]{3}|20[0-9]{2})\b", t)
    if m:
        return int(m.group(1))
    m = re.search(r"\b(\d{1,2})\s*(?:e|er|ème)\s*si[èe]cle", t, re.I)
    if m:
        return (int(m.group(1)) - 1) * 100 + 50
    return None


def work_year(record: dict) -> int | None:
    """The work's date from the date field, then the period, then the author string ("ANONYME (France, vers 1784)")."""
    for k in ("date", "period", "author"):
        y = first_year(record.get(k))
        if y:
            return y
    return None


def work_year_latest(record: dict) -> int | None:
    """The LATEST year the work can date from - a century's last year ("19e siècle" -> 1900), else the year itself.
    Used for the anonymous-work term, which runs from publication, so the pessimistic bound is the safe one."""
    for k in ("date", "period", "author"):
        t = str(record.get(k) or "")
        m = re.search(r"\b(\d{1,2})\s*(?:e|er|ème)\s*si[èe]cle", t, re.I)
        if m and not re.search(r"\b(1[0-9]{3}|20[0-9]{2})\b", t):
            return int(m.group(1)) * 100
        y = first_year(t)
        if y:
            return y
    return None


def is_anonymous(author: str | None) -> bool:
    return "anonyme" in (author or "").lower()


def author_exists_unidentified(record: dict) -> bool:
    """'Anonymous' but the object carries a signature, monogram or illegible mark: an author exists and could be identified,
    so the anonymous-work term does not apply - it is an orphan-work candidate (diligent search), not an anonymous work."""
    text = " ".join(str(record.get(k) or "") for k in ("author_note", "inscription", "comments")).lower()
    return any(k in text for k in ("signature", "signé", "monogramme", "illisible", "cachet d'atelier"))


def is_attributed(author: str | None) -> bool:
    """Attribution uncertain (attribué à, atelier de, d'après ...) - the named artist's dates may not be the maker's."""
    a = (author or "").lower()
    return any(k in a for k in ("attribué", "atelier de", "entourage de", "d'après", "suiveur", "école de", "cercle de"))


def is_museum_photo_of_person(record: dict) -> bool:
    """A photograph made by/for the museum showing an identifiable person - image rights (Code civil art. 9), not copyright."""
    dom = (record.get("domain") or "").lower()
    text = " ".join(str(record.get(k) or "") for k in ("description", "subject", "comments", "title")).lower()
    return "photograph" in dom and any(k in text for k in ("identifiable", "portrait d'un", "portrait d'une", "personne identifiable"))


def is_out_of_commerce(record: dict) -> bool:
    text = " ".join(str(record.get(k) or "") for k in ("comments", "legal_status", "description")).lower()
    return any(k in text for k in ("indisponible dans le commerce", "hors commerce", "out of commerce", "out-of-commerce"))


def _fold(text) -> str:
    """For the tests only: spaces collapsed, accents folded, lower-case. The clauses keep the record's own words."""
    s = unicodedata.normalize("NFKD", " ".join(str(text or "").split()))
    return s.encode("ascii", "ignore").decode("ascii").lower()


def states_deposit(clause) -> bool:
    """v0.5.1 (13 Oct 2026) - the one deposit test: a clause states a deposit when, trimmed, it BEGINS with 'dépôt'/'depot' (any
    case, accented or not) or says 'en dépôt' / 'mis en dépôt'. A clause that states a prohibition never does: « interdiction de
    prêt et de dépôt » (musée Condé) is the condition of the duc d'Aumale's gift - those works may never be lent or deposited."""
    c = _fold(clause)
    return "interdiction" not in c and (c.startswith("depot") or re.search(r"\ben depot", c) is not None)


def _clauses(record: dict) -> list[str]:
    """The clauses of legal_status and of the deposit field (Joconde Lieu_de_depot), split on ';', spaces collapsed."""
    return [" ".join(x.split()) for k in ("legal_status", "deposit") for x in str(record.get(k) or "").split(";")]


def _field(record: dict, field: str) -> list[str]:
    """v0.5.2: one field's ';' clauses, spaces collapsed, empty ones dropped - the record's own words."""
    return [c for c in (" ".join(x.split()) for x in str(record.get(field) or "").split(";")) if c]


def _key(text) -> str:
    """v0.5.2: a name as a key - accents folded, lower-case, punctuation to spaces ('Musée des Augustins.' -> 'musee des augustins')."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", _fold(text)).split())


def holding_museum(record: dict) -> set[str]:
    """v0.5.2 (13 Oct 2026): the museum that holds the record, as keys - its museum_name (MNAR, which stands in for the three
    source museums in this demo) and its source museum (the real holder the stand-in moved aside: « musée des Augustins »);
    the name part of the two '<name> — <city>' keys too."""
    names = (str(record.get(k) or "").split(" — ")[0] for k in ("museum_name", "source_museum", "museum_key", "source_museum_key"))
    return {k for k in map(_key, names) if k}


def _names_one_of(clauses: list[str], names: set[str]) -> bool:
    """v0.5.2: a clause IS one of the names - equal as keys, or the head of a longer official name, or the name followed by more
    words; a one-word clause (a city) must be equal."""
    for p in map(_key, clauses):
        if any(p == n or (" " in p and n.startswith(p + " ")) or (" " in n and p.startswith(n + " ")) for n in names):
            return True
    return False


def deposit_place(record: dict) -> list[str] | None:
    """v0.5.2 (13 Oct 2026): the place the deposit field names, institution first. The field is Joconde's « Lieu de dépôt » (DEPO):
    WHERE the work is deposited - « dépôt ; Toulouse ; chambre de commerce » -> ['chambre de commerce', 'Toulouse']: the words after
    « dépôt à / au / aux » in the clause that states the deposit, then the clauses after it (up to the next), last first. None: the
    field states no deposit, or names no place (« dépôt du musée X » names a depositor, not a place)."""
    clauses = _field(record, "deposit")
    i = next((n for n, c in enumerate(clauses) if states_deposit(c)), None)
    if i is None:
        return None
    j = next((n for n in range(i + 1, len(clauses)) if states_deposit(clauses[n])), len(clauses))
    m = re.search(r"\bd[eé]p[oô]ts?\s+(?:à|a|au|aux)\s+(\S.*)$", unicodedata.normalize("NFC", clauses[i]), re.I)
    place = ([m.group(1)] if m else []) + clauses[i + 1:j][::-1]
    return place or None


def deposit_received(record: dict) -> bool:
    """v0.5.2 (13 Oct 2026): the museum holds the work on deposit for another owner - (1) the legal status states the deposit
    (« dépôt de l'Etat », « propriété de l'Etat ; dépôt du musée du Louvre »), or (2) the Lieu de dépôt is the museum itself and the
    legal status does not name the museum as the work's own (notice 00000083429: « propriété de l'Etat ; achat », Lieu de dépôt
    « dépôt ; Toulouse ; musée des Augustins »). A Lieu de dépôt anywhere else is the museum's own work placed elsewhere (placed_at)."""
    legal = _field(record, "legal_status")
    if any(states_deposit(c) for c in legal):
        return True
    place, here = deposit_place(record), holding_museum(record)
    return bool(place) and _names_one_of(place, here) and not _names_one_of(legal, here)


def _owner_credit(legal: list[str]) -> str | None:
    """v0.5.2: the owner the legal status names, as a deposit credit in its words - « propriété de l'Etat » -> « Dépôt de l'Etat »;
    None when no clause names an owner that way (« propriété privée » names none)."""
    for c in legal:
        m = re.match(r"propri[ée]t[ée]\s+((?:de|du|des)\s+\S.*|d['’]\s*\S.*)$", unicodedata.normalize("NFC", c), re.I)
        if m:
            return f"Dépôt {m.group(1)}"
    return None


def _names_depositor(clause: str) -> bool:
    """v0.5.2: a deposit-field clause that names whose deposit it is (« dépôt du Musée départemental … », fixture SYN-0004) - not a
    bare « dépôt » and not a place (« dépôt à … »)."""
    return states_deposit(clause) and re.match(r"(?:mis )?(?:en )?depots? (?:(?:de|du|des)\b|d')", _fold(clause)) is not None


def deposit_clause(record: dict) -> str | None:
    """The deposit as the documentation names it - for a deposit RECEIVED only (deposit_received, v0.5.2): the clause of the legal
    status that states it, spaces collapsed, first letter upper-case; a bare 'dépôt' gives way to a clause that names the deposit
    (in the legal status, or the deposit field's « dépôt du … », fixture SYN-0004), then to the owner the legal status names
    (« propriété de l'Etat » -> « Dépôt de l'Etat », notice 00000083429). None: not a deposit received - a work placed elsewhere
    is the museum's own (placed_at). The public record's credit line uses the same words (src/functions/public_doc.deposit_mention)
    - test_cachet_policy compares them."""
    if not deposit_received(record):
        return None
    legal, dep = _field(record, "legal_status"), _field(record, "deposit")
    hits = [x for x in legal if states_deposit(x)]
    named = [x for x in hits if _fold(x) != "depot"] + [x for x in dep if _names_depositor(x)]
    clause = named[0] if named else (_owner_credit(legal) or (hits or ["dépôt"])[0])
    return clause[:1].upper() + clause[1:]


def placed_at(record: dict) -> str | None:
    """v0.5.2 (13 Oct 2026): where the work is deposited when that is not the museum itself - the place the Lieu de dépôt names,
    institution first: « dépôt ; Toulouse ; chambre de commerce » -> « chambre de commerce, Toulouse » (7 of the musée des
    Augustins' works, read on POP 13 Oct). None: no place, or the place is the museum itself. The public record's location line
    uses the same words (src/functions/public_doc.placed_mention) - test_cachet_policy compares them."""
    place = deposit_place(record)
    if not place or _names_one_of(place, holding_museum(record)):
        return None
    return ", ".join(place)


def loan_ban_clause(record: dict) -> str | None:
    """v0.5.1 (13 Oct 2026): the donor's loan ban - the first clause that says « interdiction de prêt » (« interdiction de prêt et
    de dépôt », « … ou de dépôt »), in its own words, first letter upper-case. None: the record states no ban."""
    clause = next((x for x in _clauses(record) if "interdiction de pret" in _fold(x)), None)
    return clause[:1].upper() + clause[1:] if clause else None


# ----------------------------------------------------------------------------- v0.5.3: reading the record again
# The forms below are the ones read on the national catalogue (POP) on 13-14 Oct (docs/rights-155-sample-2026-10-13.md,
# docs/design-notes/m3-judgement-sample-2026-10-14.md): « La Roche-sur-Yon,1828 ; Paris,1886 », « ?, 1793 ; ?, 1855 ; un des meilleurs
# graveurs… », « PUECH : Gavernac, 03/12/1854 ; Rodez, 12/1942 ; nationalité : Française », « Paris, 1820 ; ?, après 1893 »; dates
# « 712 av JC-332 av JC (?),332 av JC-31 av JC (?) », « 1ère moitié 19e siècle », « 1859 avant », « 1835 vers,? ».
READ_AGAIN = True            # False gives v0.5.2's decisions exactly - the tests switch it off to prove that nothing else changes
MORT_POUR_LA_FRANCE = "hold"  # decisions page 3b, Alex's call ("hold", ours; or "flag"): a death year read in today's window (1926-1955
                              # in 2026) keeps the work with a person - "flag" decides it public domain and asks a person to check instead
PRECISIONS = "Précisions sur l'auteur"
DATE_FIELDS = (("date", "Millésime de création"), ("period", "Période de création"))
_OPEN = re.compile(r"apres|avant|vers|\benv\b|environ|circa|\bca\.|\(\?\)|\d\s*\?|actif|active|\bfl\.|siecle", re.I)
_LIFE = re.compile(r"^(?:(?P<place>[^\d]*?)\s*,\s*)?(?P<date>(?:\d{1,2}/){0,2}\d{4})\s*\.?$")
_PREFIX = re.compile(r"^\s*(?P<name>[^:\d;]{2,60}?)\s*:\s*(?P<rest>.*)$")
_NOT_A_NAME = {"nationalite", "nationality", "nee", "ne", "dit", "dite", "pseudonyme", "sexe", "femme", "homme", "actif", "active", "note", "remarque"}
_BC = r"\s*av(?:ant)?\.?\s*j\.?\s*-?\s*c\b\.?"
_CENTURY = re.compile(r"(?:(?P<n>[1-4])\s*(?:er|ere|re|eme|nde|nd|e)\s+(?P<k>quart|moitie|tiers)\s+)?(?P<c>\d{1,2})\s*(?:er|ere|re|eme|e)\s*siecle(?P<bc>" + _BC + r")?")
_BC_YEAR = re.compile(r"(?<!\d)(?P<y>\d{1,4})" + _BC)
_AD_YEAR = re.compile(r"(?<![\d/])(?P<y>\d{3,4})(?![\d/])")
_PARTS = {"quart": 4, "moitie": 2, "tiers": 3}
_PERSONS = ("person", "copy_of", "attributed", "doubtful")


def _split(text) -> list[str]:
    """';' clauses outside parentheses, spaces collapsed, empty ones dropped (« JULLIEN Pauline (née;attribué) » is one clause)."""
    out, depth, cur = [], 0, []
    for ch in unicodedata.normalize("NFC", str(text or "")):
        depth += (ch == "(") - (ch == ")")
        if ch == ";" and depth <= 0:
            out.append("".join(cur)); cur = []
        else:
            cur.append(ch)
    out.append("".join(cur))
    return [c for c in (" ".join(x.split()) for x in out) if c]


def _kind(name: str, roles: list[str]) -> str:
    """One name of the author field: person · copy_of (the original's author of a copy, « (d'après) ») · attributed · doubtful « (?) » ·
    alias (« (dit) », « (née) » - the same person again) · founder (« (fondeur) ») · firm (manufacture, atelier, maison…) · school ·
    anonymous · mark (initials or a monogram) · empty."""
    n, r = _fold(name), [_fold(x).strip() for x in roles]
    if any(re.fullmatch(r"(?:dit|dite|nee|ne)(?:\s*[,;].*)?", x) for x in r):
        return "alias"
    if any("fondeur" in x for x in r):
        return "founder"
    if not n.strip(" -"):
        return "empty"
    if n.startswith(("anonyme", "inconnu")):
        return "anonymous"
    if n.startswith("ecole") or " ecole " in f" {n} ":
        return "school"
    if any(k in f"{n} {' '.join(r)}" for k in ("attribue", "atelier de", "atelier d'", "entourage de", "suiveur", "cercle de", "genre de", "maniere de", "style de")):
        return "attributed"
    if any("manufacture" in x for x in r) or n.startswith(("manufacture", "maison ", "fabrique", "fonderie", "societe", "compagnie", "atelier ")) \
            or re.search(r"\bet (?:compagnie|cie)\b|&|\bfreres\b", n):
        return "firm"
    if re.fullmatch(r"(?:[a-z]\.?\s*){1,3}", n) or n.startswith(("monogrammiste", "maitre ")):
        return "mark"
    return "doubtful" if any("?" in x for x in r) else "person"


def author_parts(author) -> list[dict]:
    """v0.5.3: the author field's names (Joconde separates them with ';'), each with its roles and kind; « (d'après) » marks the original's
    author of a copy - « MENGIN Charles Auguste;BAUDRY Paul (d'après) » is Mengin's copy after Baudry."""
    out = []
    for raw in _split(author):
        roles = re.findall(r"\(([^()]*)\)", raw)
        name = " ".join(re.sub(r"\([^()]*\)", " ", raw).split())
        kind = _kind(name, roles)
        copy = any(re.search(r"\bd\W?apres\b", _fold(x)) for x in roles) or re.search(r"\bd\W?apres\b", _fold(name)) is not None
        out.append({"text": raw, "name": name, "kind": "copy_of" if copy and kind in ("person", "attributed", "doubtful") else kind, "copy": copy})
    return out


def _life_clause(clause: str) -> tuple[str, int | None]:
    """One clause of « Précisions sur l'auteur »: ('ok', year) - a place (or « ? ») and a year, or a bare year, or dd/mm/yyyy; ('open', None)
    - a year with « après », « avant », « vers », « (?) », « actif »… - not a year of death; ('none', None) - anything else."""
    c = " ".join(unicodedata.normalize("NFC", str(clause)).split())
    m = _LIFE.match(c)
    if m and not _OPEN.search(_fold(m.group("place") or "")):
        return "ok", int(m.group("date")[-4:])
    if re.search(r"\d{3,4}", c) and _OPEN.search(_fold(c)):
        return "open", None
    return "none", None


def life_segments(note) -> list[dict]:
    """v0.5.3: « Précisions sur l'auteur » as one segment per person - {name (the « Nom : » prefix, or None), state: ok | open | unreadable,
    death_year, text}. The first two clauses are birth and death; anything after them is ignored (« femme », « nationalité : Française »,
    a sentence). A second « Nom : » starts the next person (« BOYVIN : … ; PENNI : … »)."""
    segs: list[dict] = []
    for clause in _split(note):
        m = _PREFIX.match(clause)
        rest = m.group("rest").strip() if m else ""
        if m and _key(m.group("name")) not in _NOT_A_NAME and (re.search(r"\d{4}", rest) or rest.startswith("?")):
            segs.append({"name": m.group("name").strip(), "clauses": [rest]})
        elif segs:
            segs[-1]["clauses"].append(clause)
        else:
            segs.append({"name": None, "clauses": [clause]})
    for s in segs:
        birth, death = s["clauses"][0], (s["clauses"][1] if len(s["clauses"]) > 1 else None)
        b = "ok" if birth.strip() == "?" else _life_clause(birth)[0]
        if b == "none":                                  # the first clause is no birth (free text): these are not life dates
            state, year = "unreadable", None
        elif death is None:                              # a birth only, or « actif … » (open)
            state, year = ("open" if b == "open" else "unreadable"), None
        else:
            st, year = _life_clause(death)
            state = {"ok": "ok", "open": "open", "none": "unreadable"}[st]
        s.update(state=state, death_year=year if state == "ok" else None, text=" ; ".join(s["clauses"][:2]))
    return segs


def _same_person(prefix: str, name: str) -> bool:
    """A « Nom : » prefix names this author when every word of it is a word of the author's name (accents and case folded)."""
    p, n = _key(prefix).replace("-", " ").split(), set(_key(name).replace("-", " ").split())
    return bool(p) and all(w in n for w in p)


def life_reading(record: dict) -> dict:
    """v0.5.3 (a): the year of death « Précisions sur l'auteur » gives, and to whom - read only when the author field gives none.
    Returns {death_year, attributed, guard, problem, text, copyist_death}: death_year is handed to the rules (the latest death when several
    authors are dated - CPI L. 123-2); guard 'copy' / 'firm' asks read_again for the work's own date first; problem says why nothing is
    handed: author_field · absent · no_person · unreadable · open · unassigned · coauthors · copy."""
    note = " ".join(str(record.get("author_note") or "").split())
    out = {"death_year": None, "attributed": is_attributed(record.get("author")), "guard": None, "problem": None, "text": note or None, "copyist_death": None}
    if death_year(record.get("author")) is not None:
        return {**out, "problem": "author_field"}
    if not note:
        return {**out, "problem": "absent"}
    parts = author_parts(record.get("author"))
    persons = [p for p in parts if p["kind"] in _PERSONS]
    if not persons:
        return {**out, "problem": "no_person"}
    segs = life_segments(note)
    given: dict[int, dict] = {}
    if all(s["name"] for s in segs):
        for s in segs:
            hits = [i for i, p in enumerate(persons) if _same_person(s["name"], p["name"])]
            if len(hits) != 1:
                return {**out, "problem": "unassigned"}
            given[hits[0]] = s
    elif len(segs) == 1 and len(persons) == 1:
        given[0] = segs[0]
    else:
        return {**out, "problem": "unassigned"}
    originals = [i for i, p in enumerate(persons) if p["kind"] == "copy_of"]
    makers = [i for i, p in enumerate(persons) if p["kind"] != "copy_of"]
    if originals:                                    # a copy: only the original's author's dates can decide (R5's 120 years)
        dated = [given[i] for i in originals if i in given and given[i]["state"] == "ok"]
        if len(dated) != len(originals):
            copyist = [given[i]["death_year"] for i in makers if i in given and given[i]["state"] == "ok"]
            return {**out, "problem": "copy", "copyist_death": max(copyist) if copyist else None}
        return {**out, "death_year": max(s["death_year"] for s in dated), "attributed": True, "guard": "copy"}
    states = [given[i]["state"] if i in given else "missing" for i in makers]
    if all(s == "ok" for s in states):
        firm = any(p["kind"] == "firm" for p in parts)
        return {**out, "death_year": max(given[i]["death_year"] for i in makers),
                "attributed": out["attributed"] or any(persons[i]["kind"] in ("attributed", "doubtful") for i in makers), "guard": "firm" if firm else None}
    if len(makers) > 1 and "ok" in states:
        return {**out, "problem": "coauthors"}
    return {**out, "problem": "open" if "open" in states else "unreadable"}


def date_bound(text) -> tuple[int | None, str | None]:
    """v0.5.3 (b): the LATEST year a date field allows - (year, None); (None, 'open') when it has no upper bound (« après 1893 », an
    alternative « ? »); (None, 'unreadable') when it holds no date. Years before Christ are negative (« 332 av JC » -> -332); a century counts
    to its last year and a part of it to the part's last year (« 1er quart 19e siècle » -> 1825, « 1ère moitié 19e siècle » -> 1850);
    « vers » and « (?) » keep their year, « avant 1859 » is 1859, of several dates or alternatives the latest counts."""
    t = _fold(text)
    if not t:
        return None, None
    if "apres" in t or re.search(r"(?:^|[,;])\s*\?\s*(?=$|[,;])", t):
        return None, "open"
    years: list[int] = []

    def century(m):
        c, n, k = int(m.group("c")), m.group("n"), m.group("k")
        span = -(-100 * int(n) // _PARTS[k]) if n and k else 100
        years.append(-c * 100 + span - 1 if m.group("bc") else (c - 1) * 100 + span)
        return " "

    t = _CENTURY.sub(century, t)
    t = _BC_YEAR.sub(lambda m: (years.append(-int(m.group("y"))), " ")[1], t)
    t = re.sub(r"(?<!\d)(\d{2})(\d{2})\s*-\s*(\d{2})(?![\d/])", lambda m: f"{m.group(1)}{m.group(2)}-{m.group(1)}{m.group(3)}", t)   # « 1879-80 »
    years += [int(m.group("y")) for m in _AD_YEAR.finditer(t)]
    return (max(years), None) if years else (None, "unreadable")


def date_reading(record: dict) -> tuple[int | None, str | None, list[tuple[str, str]]]:
    """v0.5.3 (b): the work's latest possible year from the date (« Millésime de création ») and the period (« Période de création »)
    read in full - the later of the two (when they disagree, the later is the safe one); (None, 'open', …) when one is open-ended."""
    bounds, problem, read = [], None, []
    for k, label in DATE_FIELDS:
        text = " ".join(str(record.get(k) or "").split())
        if not text:
            continue
        y, p = date_bound(text)
        if p == "open":
            problem = "open"; read.append((label, text))
        elif y is not None:
            bounds.append(y); read.append((label, text))
    return (None if problem or not bounds else max(bounds)), problem, read


def mpf_window(today: datetime.date) -> tuple[int, int]:
    """The years of death for which « mort pour la France » (CPI L. 123-10: 30 more years, shown only by the death certificate) can still
    matter today: died Y, free on 1 January Y + 71, or Y + 101 if « mort pour la France » - 1926-1955 in 2026. Deaths before are free on
    any reading; deaths after are in copyright anyway (R3)."""
    return today.year - (TERM_YEARS + 30), today.year - (TERM_YEARS + 1)


def _quote(pairs) -> str:
    return " ; ".join(f"{label} : « {text} »" for label, text in pairs)


def read_again(record: dict, today: datetime.date, first: Decision) -> Decision:
    """v0.5.3: v0.5.2 sent the work to a person (R6, `first`). Read the record where v0.5.2 never looks - (a) life_reading, (b) date_reading
    - and let the same rules decide (_rules with the readings). A death year in today's « mort pour la France » window is held with a person
    (MORT_POUR_LA_FRANCE = "hold") or decided and flagged ("flag"); whatever stays with a person says why (_why)."""
    life, (latest, date_problem, dates_read) = life_reading(record), date_reading(record)
    if life["death_year"] is not None and life["guard"] and not (latest is not None and latest + TERM_YEARS < today.year):
        # a copy, or a firm's share (a collective work, CPI L. 123-3: 70 years from publication): the work's own date must be old enough too
        life = {**life, "death_year": None, "problem": life["guard"] + "_undated"}
    reading = {}
    if latest is not None:
        reading["work_year"] = reading["work_year_latest"] = latest
    if life["death_year"] is not None:
        reading["death_year"], reading["attributed"] = life["death_year"], life["attributed"]
    if reading:
        d = _rules(record, today, reading)
        if d.rule != "R6":
            by_life = d.rule in ("R3", "R3b", "R4") or (d.rule == "R5" and "author_death_year" in d.basis)
            read = [(PRECISIONS, life["text"])] if by_life else dates_read
            lo, hi = mpf_window(today)
            dy = d.basis.get("author_death_year")
            if d.rule == "R4" and isinstance(dy, int) and lo <= dy <= hi:
                if MORT_POUR_LA_FRANCE == "hold":
                    return _why(record, today, first, life, latest, date_problem, held=dy)
                d.needs_human, d.escalate_to = True, "RightsOfficer"
                d.basis["reason"] = "check_mort_pour_la_france"
                d.note += f" À vérifier : auteur mort en {dy} — 30 ans de plus s'il est « mort pour la France » (CPI L. 123-10 ; acte de décès)."
                d.note_en += f" To check: the author died in {dy} — 30 more years if « mort pour la France » (CPI L. 123-10; the death certificate)."
            d.basis["read_again"] = _quote(read)
            d.note += f" Relu (règle v0.5.3) : {_quote(read)}."
            d.note_en += f" Read again (rule v0.5.3): {_quote(read)}."
            return d
    return _why(record, today, first, life, latest, date_problem)


_LEAD = ("Dates d'auteur inconnues ou attribution incertaine : recherche diligente nécessaire ; aucune publication.",     # v0.5.2's R6 note, kept
         "Author dates unknown or attribution uncertain: a diligent search is needed; no publication.")                  # where it is true


def _why(record: dict, today: datetime.date, first: Decision, life: dict, latest, date_problem, held: int | None = None) -> Decision:
    """v0.5.3: the work stays with a person (R6, the same codes as v0.5.2's decision) and says why - basis.reason and a note that names
    the field read and what it lacked (design note m3-judgement-sample §7.3: "make the R6 note true")."""
    parts = author_parts(record.get("author"))
    kinds = {p["kind"] for p in parts}
    note = life["text"]
    d = Decision(**{**asdict(first), "basis": dict(first.basis)})
    b = d.basis
    if note:
        b["read_again"] = _quote([(PRECISIONS, note)])
    if latest is not None:
        b["work_year_latest"] = latest
    q = f" (« {note} »)" if note else ""
    if held is not None:
        reason = "check_mort_pour_la_france"
        b.update(author_death_year=held, death_year_found=True)
        fr = f"Auteur mort en {held} (« {PRECISIONS} ») : domaine public depuis le 1er janvier {held + TERM_YEARS + 1}, sauf s'il est « mort pour la France » " \
             f"(30 ans de plus, CPI L. 123-10) — à vérifier sur l'acte de décès ; aucune publication avant."
        en = f"The author died in {held} (« {PRECISIONS} »): public domain since 1 January {held + TERM_YEARS + 1} unless « mort pour la France » " \
             f"(30 more years, CPI L. 123-10) — check the death certificate; nothing publishes before."
    elif any(p["copy"] for p in parts):
        reason = "copy"
        cd, dy = life.get("copyist_death"), life.get("death_year")
        if life.get("problem") == "copy_undated":
            fr_, en_ = ("la notice ne date pas la copie elle-même de plus de 70 ans", "the record does not date the copy itself more than 70 years back")
        elif dy is not None:
            fr_, en_ = (f"l'auteur de l'original est mort en {dy}, il y a moins de 120 ans : les dates du copiste sont nécessaires aussi",
                        f"the original's author died in {dy}, less than 120 years ago: the copyist's dates are needed too")
        else:
            fr_ = "les dates de l'auteur de l'original ne sont pas sur la notice" + (f" — seules celles du copiste (mort en {cd})" if cd else "")
            en_ = "the original's author's dates are not on the record" + (f" — only the copyist's (died {cd})" if cd else "")
        fr = f"Copie (« d'après ») : {fr_} — recherche nécessaire ; aucune publication."
        en = f"A copy (« d'après »): {en_} — research needed; no publication."
    elif life["problem"] == "open":
        reason = "death_open"
        fr = f"Date de décès ouverte ou incertaine dans « {PRECISIONS} »{q} : ce n'est pas une année de décès — recherche nécessaire ; aucune publication."
        en = f"Death date open-ended or uncertain in « {PRECISIONS} »{q}: not a year of death — research needed; no publication."
    elif life["problem"] in ("unassigned", "coauthors"):
        reason = "names"
        fr = (f"Coauteurs : l'année de décès de chacun est nécessaire (la durée court du dernier décès, CPI L. 123-2){q} — recherche nécessaire ; aucune publication."
              if life["problem"] == "coauthors" else
              f"Plusieurs noms : les dates de « {PRECISIONS} »{q} ne peuvent être données à un seul auteur — recherche nécessaire ; aucune publication.")
        en = (f"Co-authors: each one's year of death is needed (the term runs from the last death, CPI L. 123-2){q} — research needed; no publication."
              if life["problem"] == "coauthors" else
              f"Several names: the dates in « {PRECISIONS} »{q} cannot be given to one author — research needed; no publication.")
    elif life["problem"] == "firm_undated" or (kinds & {"firm"} and not kinds & set(_PERSONS)):
        reason = "firm"
        nd_fr, nd_en = (" ; rien ne date l'objet", "; nothing dates the object") if latest is None else \
            ("", "") if latest + TERM_YEARS < today.year else (f" ; l'objet peut dater de {latest}", f"; the object may date from {latest}")
        fr = f"Atelier, manufacture ou maison : œuvre collective ou anonyme, c'est une qualification juridique (CPI L. 113-2, L. 123-3){nd_fr} — une personne décide ; aucune publication."
        en = f"A workshop, manufactory or firm: whether the work is collective or anonymous is a legal judgement (CPI L. 113-2, L. 123-3){nd_en} — a person decides; no publication."
    elif life["problem"] == "unreadable":
        reason = "dates_unreadable"
        fr = f"« {PRECISIONS} »{q} ne donne pas d'année de décès lisible — recherche nécessaire ; aucune publication."
        en = f"« {PRECISIONS} »{q} gives no readable year of death — research needed; no publication."
    elif kinds & {"attributed", "doubtful", "school"}:
        reason = "attribution"
        fr, en = f"{_LEAD[0]} Motif : attribution incertaine.", f"{_LEAD[1]} Why: uncertain attribution."
    elif kinds & {"person"}:
        reason = "no_life_dates"
        fr = f"{_LEAD[0]} Lu : le champ auteur et « {PRECISIONS} » — aucune année de décès."
        en = f"{_LEAD[1]} Read: the author field and « {PRECISIONS} » — no year of death."
    elif kinds & {"mark"}:
        reason = "mark"
        fr = f"Auteur connu par une marque ou des initiales seulement (« {record.get('author')} ») : un auteur existe mais ne peut être daté — recherche nécessaire ; aucune publication."
        en = f"The maker is known only by a mark or initials (« {record.get('author')} »): an author exists but cannot be dated — research needed; no publication."
    elif date_problem == "open":
        reason = "date_open"
        fr = "La date de l'œuvre est ouverte (« après … ») : elle ne borne pas l'œuvre — recherche nécessaire ; aucune publication."
        en = "The work's date is open-ended (« après … »): it does not bound the work — research needed; no publication."
    elif kinds & {"anonymous"}:
        if author_exists_unidentified(record):
            reason = "anonymous_signed"
            fr = "Anonyme, mais l'objet porte une signature ou une marque : un auteur existe — œuvre orpheline possible, recherche diligente ; aucune publication."
            en = "Anonymous, but the object carries a signature or a mark: an author exists — a possible orphan work, diligent search; no publication."
        elif latest is None:
            reason = "anonymous_undated"
            fr = "Anonyme, mais rien sur la notice ne date l'œuvre — recherche nécessaire ; aucune publication."
            en = "Anonymous, but nothing on the record dates the work — research needed; no publication."
        else:
            reason = "anonymous_recent"
            fr = f"Œuvre anonyme peut-être divulguée il y a moins de 70 ans ({latest}) : CPI L. 123-3 — une personne décide ; aucune publication."
            en = f"An anonymous work possibly made public less than 70 years ago ({latest}): CPI L. 123-3 — a person decides; no publication."
    elif not kinds - {"empty"}:
        reason = "no_author_no_date" if latest is None else "no_author_dated"
        fr = ("Ni auteur ni date : un champ auteur vide n'est pas « anonyme » et rien ne date l'objet — recherche nécessaire ; aucune publication."
              if latest is None else
              f"Pas d'auteur sur un objet daté (jusqu'à {latest}) : au musée de dire si un auteur vide vaut « anonyme » (CPI L. 123-3) ; aucune publication.")
        en = ("No author and no date: an empty author field is not « anonyme », and nothing dates the object — research needed; no publication."
              if latest is None else
              f"No author on a dated object (up to {latest}): the museum decides whether an empty author means « anonyme » (CPI L. 123-3); no publication.")
    else:
        reason, fr, en = "other", first.note, first.note_en
    b["reason"] = reason
    d.note, d.note_en = fr, en
    return d


# ----------------------------------------------------------------------------- the policy (pure function)
def decide(record: dict, today: datetime.date | None = None) -> Decision:
    """v0.5 (13 Oct 2026): a deposit is not a rights status. The copyright rules decide a deposited work as any other (_decide),
    needs_human included; R1 then records the deposit on the decision - the clause the documentation quotes, in the public record's
    words (deposit_clause), and that an onward loan and commercial reproduction licences need the owner's agreement (Code du
    patrimoine L. 451-9 ff.). v0.5.1: a donor's loan ban is recorded the same way (basis.loan_prohibited, the clause in its own
    words, and its note); it blocks neither publication nor licences - the condition is about lending, not reproduction.
    v0.5.2: a deposit is one RECEIVED (deposit_clause); a work the Lieu de dépôt places elsewhere is recorded as such
    (basis.placed_at and its note) - the museum's own work: the copyright rules decide loans and licences, it is recalled first."""
    d = _decide(record, today)
    clause = deposit_clause(record)
    if clause:
        d.basis["deposit"] = clause
        d.note = f"{d.note} Dépôt : « {clause} » — mention à reproduire dans la documentation ; prêt à un tiers et licences de reproduction " \
                 "commerciale : accord du propriétaire (Code du patrimoine L. 451-9 et s.)."
        d.note_en = f"{d.note_en} Deposit: « {clause} » — quote this credit in the documentation; an onward loan and commercial reproduction " \
                    "licences need the owner's agreement (Heritage Code L. 451-9 ff.)."
    place = placed_at(record)
    if place:
        d.basis["placed_at"] = place
        if clause:                                   # a deposit received that the museum placed elsewhere in turn (no real record does)
            d.note = f"{d.note} Déposé à : {place} — placée hors les murs ; à rappeler avant tout prêt."
            d.note_en = f"{d.note_en} Placed at: {place} — held elsewhere; to be recalled before any loan."
        else:
            d.note = f"{d.note} Déposé à : {place} — œuvre du musée placée hors les murs ; un prêt relève du musée seul, après rappel de l'œuvre."
            d.note_en = f"{d.note_en} Placed at: {place} — the museum's own work, held elsewhere; a loan is the museum's own decision, once the work is recalled."
    ban = loan_ban_clause(record)
    if ban:
        d.basis["loan_prohibited"] = ban
        d.note = f"{d.note} Prêt interdit : « {ban} » — conditions de la donation."
        d.note_en = f"{d.note_en} Loans forbidden: « {ban} » — the donor's conditions."
    return d


def _decide(record: dict, today: datetime.date | None = None) -> Decision:
    """The copyright rules on the record (decide() then records the deposit and the loan ban). v0.5.3: when the rules send the work to a
    person (R6), the record is read again (read_again) and the same rules decide on what that reading finds."""
    today = today or datetime.date.today()
    d = _rules(record, today)
    return read_again(record, today, d) if READ_AGAIN and d.rule == "R6" else d


def _rules(record: dict, today: datetime.date | None = None, reading: dict | None = None) -> Decision:
    """The rules R0-R6 (v0.5.2). v0.5.3: `reading` hands them what read_again found - death_year, work_year, work_year_latest,
    attributed; without it every value is read as v0.5.2 reads it."""
    today = today or datetime.date.today()
    pd_cutoff = today.year - (TERM_YEARS + 1)      # died in or before this year -> 70 full years elapsed on 1 January
    author = record.get("author")
    flag = str(record.get("rights_flag") or record.get("artist_under_rights") or "").strip().lower() in ("true", "oui", "1", "yes")
    r = reading or {}
    dy = r["death_year"] if "death_year" in r else death_year(author)
    pdd = (record.get("public_domain_date") or "").strip()
    wy = r["work_year"] if "work_year" in r else work_year(record)
    attributed = r["attributed"] if "attributed" in r else is_attributed(author)

    # R0 (5 Oct 2026, ADR-012 amendment 3) - the museum's own practical information (hours, tickets, access ...) is institutional
    # text: publishable under the museum's own licence, no judgement needed - it still passes the curator's validation like a record
    if str(record.get("record_type") or "").lower() == "info":
        return Decision("LICENSED_PUBLIC", "R0", {"institutional_text": True, "category": record.get("category"), "last_updated": record.get("date") or record.get("last_updated")},
                        needs_human=False, note="Information pratique du musée : texte institutionnel, publiable sous la licence du musée ; expire selon sa date de validité.",
                        note_en="The museum's own practical information: institutional text, publishable under the museum's licence; expires on its validity date.")
    # R1 - a deposit: recorded on the decision by decide() (v0.5) - the rules below decide it as any other work
    # R1b - a photograph of an identifiable person: the image needs the person's consent whatever the copyright says
    if is_museum_photo_of_person(record):
        return Decision("QUARANTINE_IMAGE_RIGHTS", "R1b", {"domain": record.get("domain"), "reason": "personne identifiable"},
                        needs_human=True, escalate_to="RightsOfficer",
                        note="Personne identifiable sur la photographie : droit à l'image (Code civil art. 9) - notice publiable, image bloquée jusqu'au consentement.",
                        note_en="An identifiable person appears in the photograph: image rights (Civil Code art. 9) — the record may publish, the image is blocked until consent.")
    # R2 - the data says when the work entered the public domain
    if pdd:
        y = first_year(pdd)
        if y and y <= today.year:
            return Decision("PUBLIC_DOMAIN", "R2", {"public_domain_date": pdd}, needs_human=CONFIRM_FIRST_PD,
                            note="Date d'entrée dans le domaine public renseignée et passée.",
                            note_en="The recorded public-domain date has passed.")
    # R3 / R4 - the author's death year, when the attribution is firm
    if dy is not None and not attributed:
        if dy == 9999 or dy > pd_cutoff:
            if is_out_of_commerce(record):
                return Decision("PENDING_OOC_6_MONTHS", "R3b", {"author_death_year": None if dy == 9999 else dy, "out_of_commerce": True},
                                needs_human=True, escalate_to="RightsOfficer",
                                note="Œuvre protégée et indisponible dans le commerce : procédure des œuvres indisponibles (CPI L. 138-1 s.) - "
                                     "inscription au portail EUIPO, délai de six mois, opposition de l'ayant droit respectée ; aucune publication avant.",
                                note_en="In copyright and out of commerce: the out-of-commerce procedure applies (CPI L. 138-1 ff.) — EUIPO portal, six-month period, opt-out honoured; nothing publishes before.")
            return Decision("IN_COPYRIGHT", "R3", {"author_death_year": None if dy == 9999 else dy, "living": dy == 9999, "term_years": TERM_YEARS},
                            note="Œuvre protégée : l'auteur est vivant ou décédé depuis moins de 70 ans (CPI L. 123-1). Texte de la notice publiable ; image bloquée.",
                            note_en="In copyright: the author is living or died less than 70 years ago (CPI L. 123-1). The record text may publish; the image is blocked.")
        return Decision("PUBLIC_DOMAIN", "R4", {"author_death_year": dy, "term_years": TERM_YEARS}, needs_human=CONFIRM_FIRST_PD,
                        note="Auteur décédé depuis plus de 70 ans.",
                        note_en="The author died more than 70 years ago.")
    # R3c - the catalogue says the artist is under rights
    if flag:
        return Decision("IN_COPYRIGHT", "R3c", {"joconde_rights_flag": True}, note="Artiste sous droits selon la base Joconde.",
                        note_en="Artist under rights according to the Joconde catalogue.")
    # R5 - old works by unknown or uncertain makers: the work's date decides
    if wy and wy < 1850 and (is_anonymous(author) or attributed or dy is None):
        return Decision("PUBLIC_DOMAIN", "R5", {"work_date_year": wy, "anonymous": is_anonymous(author), "attributed": attributed},
                        needs_human=CONFIRM_FIRST_PD,
                        note="Œuvre antérieure à 1850 d'un auteur anonyme ou d'attribution incertaine : domaine public dans tous les cas plausibles.",
                        note_en="A pre-1850 work by an anonymous or uncertainly attributed maker: public domain in every plausible case.")
    # R5a - an anonymous work: the term runs 70 years from publication (CPI L. 123-3); the latest possible date is the safe bound
    wl = r["work_year_latest"] if "work_year_latest" in r else work_year_latest(record)
    if is_anonymous(author) and dy is None and wl and wl + TERM_YEARS < today.year and not author_exists_unidentified(record):
        return Decision("PUBLIC_DOMAIN", "R5a", {"work_year_latest": wl, "anonymous": True, "term_years": TERM_YEARS}, needs_human=CONFIRM_FIRST_PD,
                        note="Œuvre anonyme divulguée il y a plus de 70 ans (CPI L. 123-3) : domaine public.",
                        note_en="An anonymous work made public more than 70 years ago (CPI L. 123-3): public domain.")
    if dy is not None and attributed and dy <= pd_cutoff - 50:
        return Decision("PUBLIC_DOMAIN", "R5", {"author_death_year": dy, "attributed": True}, needs_human=CONFIRM_FIRST_PD,
                        note="Attribution incertaine, mais l'artiste nommé est mort depuis plus de 120 ans : domaine public quel que soit le véritable auteur de l'époque.",
                        note_en="Uncertain attribution, but the named artist died more than 120 years ago: public domain whoever the actual maker was.")
    # R6 - everything else goes to a person
    return Decision("UNDETERMINED", "R6", {"author": (author or "")[:80], "work_year": wy, "death_year_found": dy is not None, "attributed": attributed},
                    needs_human=True, escalate_to="RightsOfficer",
                    note="Dates d'auteur inconnues ou attribution incertaine : recherche diligente nécessaire ; aucune publication.",
                    note_en="Author dates unknown or attribution uncertain: a diligent search is needed; no publication.")


def licences(d: Decision, record: dict, synthetic: bool, source_museum: str | None) -> Decision:
    """The second licence: the photograph's. The work's status never clears the image by itself. Codes travel with the
    French text so the Workbench can show the reader's language."""
    text_ok = d.rights_status in ("PUBLIC_DOMAIN", "IN_COPYRIGHT", "QUARANTINE_IMAGE_RIGHTS", "LICENSED_PUBLIC")
    d.metadata_licence_code = "TEXT_PUBLISHABLE" if text_ok else "TEXT_BLOCKED"
    d.metadata_licence = ("Licence Ouverte 2.0 (notice) - publiable après validation" if not synthetic else "fictif - publiable après validation") if text_ok \
        else "non publiable tant que les droits ne sont pas établis"
    comments = " ".join(str(record.get(k) or "") for k in ("comments", "description")).lower()
    third_party_photo = "photograph" in comments and any(k in comments for k in ("sous droits", "studio", "agence", "©"))
    photo = None
    if "_media" in record:                       # v0.6: latest_record() attaches the latest MediaAttached (None = no photograph)
        import licensing
        photo = licensing.photo_rights(record.get("_media"), licensing.photo_policy(), licensing.studio_credit())
        d.media_rights_holder = photo["holder"]
        third_party_photo = third_party_photo or photo["holder"] == "third_party"
    if d.rights_status == "QUARANTINE_IMAGE_RIGHTS":
        d.media_licence_code, d.media_licence = "MEDIA_BLOCKED_CONSENT", "image bloquée jusqu'au consentement de la personne représentée"
    elif d.rights_status == "LICENSED_PUBLIC":
        d.media_licence_code, d.media_licence = "MEDIA_NONE", "pas d'image : information pratique"
    elif d.rights_status != "PUBLIC_DOMAIN":
        d.media_licence_code, d.media_licence = "MEDIA_BLOCKED", "image bloquée"
    elif third_party_photo:
        d.media_licence_code, d.media_licence = "MEDIA_THIRD_PARTY", "photographie d'un tiers sous droits : image non publiable sans licence du photographe (notice publiable)"
    elif photo and photo["cleared"] and photo["holder"] == "museum":
        d.media_licence_code, d.media_cleared = "MEDIA_SEPARATE", True
        d.media_licence = ("photographie de l'atelier du musée (politique du musée : propriété du musée) - reproduction fidèle d'une œuvre du "
                           "domaine public, sans droit nouveau (directive (UE) 2019/790, art. 14) : le musée la donne ou la licencie comme service d'image")
    elif photo and photo["cleared"]:
        d.media_licence_code, d.media_cleared = "MEDIA_SEPARATE", True
        d.media_licence = f"photographie sous licence ouverte ({photo['licence']}) - image réutilisable selon cette licence"
    else:
        d.media_licence_code, d.media_licence = "MEDIA_SEPARATE", "droits de la photographie à établir séparément (photographe / agence) - image publiable seulement avec cette licence"
        if photo and photo["holder"] == "museum":
            d.media_licence = "photographie de l'atelier du musée - politique du musée au cas par cas : une personne l'établit avant toute licence"
    d.rightsstatements_uri = RS[d.rights_status]
    d.exhibition_code = EXHIBITION.get(d.rights_status, "EXHIBIT_UNDETERMINED")   # the third permission - the loans piece (E-05b, 7 Oct)
    if d.basis.get("loan_prohibited") and d.exhibition_code != "EXHIBIT_NA":    # v0.5.1: the donor's conditions - the work never travels
        d.exhibition_code = "EXHIBIT_PROHIBITED"
    elif d.basis.get("deposit") and d.exhibition_code != "EXHIBIT_NA":          # v0.5: a deposited work travels only with its owner's agreement
        d.exhibition_code = "EXHIBIT_NEEDS_DEPOSITOR"
    return d


# ----------------------------------------------------------------------------- events
def latest_record(events: list[dict]) -> tuple[dict, dict]:
    from load_events import current_record
    rec, imported = current_record(events)          # 2 Oct: the corrected record when a curator corrected it, else the imported one
    media = [e for e in events if e.get("type") == "MediaAttached"]
    rec = {**rec, "_media": dict(max(media, key=lambda e: int(e.get("seq") or 0)).get("payload") or {}) if media else None}   # v0.6: the photograph's rights
    if not imported:
        raise SystemExit("no MetadataImported event - run load_events.py first")
    registered = next((e for e in events if e["type"] == "ObjectRegistered"), {})
    meta = {"isSynthetic": bool((registered.get("payload") or {}).get("isSynthetic")),
            "source_museum": imported["payload"].get("source_museum") or (registered.get("payload") or {}).get("source_museum"),
            "expected": (imported["payload"].get("expected") or {}).get("rights_status")}
    return rec, meta


def make_event(ref: str, events: list[dict], d: Decision, meta: dict) -> dict:
    seq = max(int(e.get("seq") or 0) for e in events) + 1
    payload = {**asdict(d), "rule_version": RULE_VERSION, "decidedBy": AGENT_ID,
               "attribution": ATTRIBUTION_SYN if meta["isSynthetic"] else ATTRIBUTION_REAL.format(source_museum=meta.get("source_museum") or "?")}
    from load_events import now_iso
    return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "RightsDetermined", "ts": now_iso(), "actor": ACTOR, "payload": payload}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", help="objectId (Joconde ref or SYN-00nn)")
    ap.add_argument("--fixtures", action="store_true", help="all synthetic fixtures - decision vs expected")
    ap.add_argument("--all", action="store_true", help="every object - distribution only unless --write")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--write", action="store_true", help="with --all: write RightsDetermined for every object (not for the demo - one object at a time tells the story)")
    args = ap.parse_args()
    if not (args.ref or args.fixtures or args.all):
        ap.error("give --ref, --fixtures or --all")

    from load_events import get_container
    container = get_container(create=False)
    events = list(container.query_items("SELECT * FROM c", enable_cross_partition_query=True))
    by_obj: dict[str, list[dict]] = {}
    for e in events:
        by_obj.setdefault(e["objectId"], []).append(e)

    refs = [args.ref] if args.ref else [r for r, evs in by_obj.items()
                                         if (not args.fixtures) or any((e.get("payload") or {}).get("isSynthetic") for e in evs if e["type"] == "ObjectRegistered")]
    dist: dict[str, int] = {}
    mismatches = 0
    for ref in sorted(refs):
        evs = by_obj.get(ref)
        if not evs:
            print(f"{ref}: no events"); continue
        if any(e["type"] == "RightsDetermined" for e in evs) and not args.write:
            print(f"{ref}: already decided (RightsDetermined exists) - skipped"); continue
        rec, meta = latest_record(evs)
        d = licences(decide(rec), rec, meta["isSynthetic"], meta.get("source_museum"))
        dist[d.rights_status] = dist.get(d.rights_status, 0) + 1
        verdict = ""
        if meta.get("expected"):
            exp_status = re.split(r"[\s(/;]", meta["expected"].strip())[0]
            ok = exp_status == d.rights_status
            verdict = f"  expected={meta['expected']}  {'OK' if ok else 'MISMATCH'}"
            mismatches += 0 if ok else 1
        if args.ref or args.fixtures:
            print(f"{ref}: {d.rights_status:15} {d.rule}  human={d.needs_human!s:5} {d.basis}{verdict}\n    {d.note}")
        if not args.dry_run and (args.ref or args.write or args.fixtures):
            ev = make_event(ref, evs, d, meta)
            container.create_item(ev)                                  # 8 Oct night (Z2): create, never upsert - the ledger is append-only
            print(f"    event written: {ev['id']}  RightsDetermined  seq={ev['seq']}")
    print(f"\ndecisions: {json.dumps(dist, ensure_ascii=False)}  · rule version {RULE_VERSION}" + (f"  · fixture mismatches: {mismatches}" if args.fixtures else ""))
    if args.dry_run:
        print("dry run: nothing written")
    else:
        print("next: python data\\load_events.py --replay  (the Workbench shows the new rights status within 30 s)")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
