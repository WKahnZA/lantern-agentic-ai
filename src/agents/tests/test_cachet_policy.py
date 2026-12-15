"""Unit tests for Cachet's rights policy - the rules on their own, no Azure, no model.
Run:  python -m pytest src/agents/tests -q     (or:  python src/agents/tests/test_cachet_policy.py)
The synthetic fixtures are the oracle: each carries the status the museum's policy must reach."""
import datetime, importlib.util, json, os, re, sys
from dataclasses import asdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))                       # src/agents
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))   # repo root
# G-36 (16 Oct 2026): the policy's own default, never a machine setting - with CACHET_CONFIRM_FIRST_PD=0 the "a person confirms" checks
# compared the code with itself and passed while checking the opposite.
os.environ.pop("CACHET_CONFIRM_FIRST_PD", None)
os.environ.pop("MUSEUM_PHOTO_POLICY", None); os.environ.pop("MUSEUM_STUDIO_CREDIT", None)   # unit 42: the photo policy's default, never the machine's
import cachet_v0 as c

TODAY = datetime.date(2026, 9, 30)


def fixtures():
    with open(os.path.join(REPO, "data", "fixtures", "fixtures.json"), encoding="utf-8") as f:
        return json.load(f)["fixtures"]


def expected_status(fx):
    return re.split(r"[\s(/;]", (fx.get("expected") or {}).get("rights_status", "").strip())[0]


def test_every_fixture_reaches_its_expected_status():
    for fx in fixtures():
        d = c.decide(fx, TODAY)
        assert d.rights_status == expected_status(fx), f"{fx['ref']}: {d.rights_status} ({d.rule}) != {expected_status(fx)}"


def test_default_is_not_cleared_for_an_empty_record():
    d = c.decide({}, TODAY)
    assert d.rights_status == "UNDETERMINED" and d.needs_human and d.escalate_to == "RightsOfficer"


def test_seventy_year_boundary():
    assert c.decide({"author": "X (1880-1955)"}, TODAY).rights_status == "PUBLIC_DOMAIN"     # 70 full years elapsed on 1 Jan 2026
    assert c.decide({"author": "X (1880-1956)"}, TODAY).rights_status == "IN_COPYRIGHT"      # not yet
    assert c.decide({"author": "X (1962-)"}, TODAY).rights_status == "IN_COPYRIGHT"          # living


def test_living_artist_never_clears_the_image():
    d = c.licences(c.decide({"author": "VAUTRIN Claire (1962-)"}, TODAY), {}, True, None)
    assert "bloquée" in d.media_licence and "publiable" in d.metadata_licence


def test_public_domain_never_clears_the_photo_by_itself():
    d = c.licences(c.decide({"author": "anonyme", "date": "1784"}, TODAY), {"comments": "Photographie : Studio Lenoir, 2011 - photographe sous droits"}, True, None)
    assert d.rights_status == "PUBLIC_DOMAIN" and "non publiable sans licence du photographe" in d.media_licence


def test_anonymous_with_a_signature_is_not_anonymous():
    assert c.decide({"author": "ANONYME", "date": "vers 1930", "author_note": "signature illisible"}, TODAY).rights_status == "UNDETERMINED"
    assert c.decide({"author": "ANONYME", "date": "19e siècle"}, TODAY).rights_status == "PUBLIC_DOMAIN"


def test_every_decision_names_its_rule_and_a_statement():
    for fx in fixtures():
        d = c.licences(c.decide(fx, TODAY), fx, True, None)
        assert re.fullmatch(r"R\d[a-c]?", d.rule) and d.rightsstatements_uri.startswith("http")


def test_first_public_domain_decision_asks_a_person_to_confirm():
    d = c.decide({"author": "Berchem Nicolaes Pietersz (1620-1683)"}, TODAY)
    assert d.rights_status == "PUBLIC_DOMAIN" and d.needs_human is c.CONFIRM_FIRST_PD



def test_r0_practical_information_is_the_museums_own_text():
    """v0.2 (5 Oct 2026, ADR-012 amendment 3): record_type info -> LICENSED_PUBLIC by rule, no judgement, no image; only on that type."""
    info = {"record_type": "info", "category": "hours", "title": "Horaires d'ouverture", "author": "MNAR — Service des publics (fictional)", "date": "2026-09-29", "description": "Le musée est ouvert tous les jours sauf le mardi."}
    d = c.licences(c.decide(info, TODAY), info, True, None)
    assert d.rights_status == "LICENSED_PUBLIC" and d.rule == "R0" and d.needs_human is False
    assert d.metadata_licence_code == "TEXT_PUBLISHABLE" and d.media_licence_code == "MEDIA_NONE" and "creativecommons.org/licenses/by" in d.rightsstatements_uri
    assert d.note_en.startswith("The museum's own practical information")
    assert c.decide({k: v for k, v in info.items() if k != "record_type"}, TODAY).rule != "R0"


# v0.5 deposit rules (13 Oct 2026, Alex: deposits as a live museum handles them) - they replace the v0.4 consent tests of 12 Oct.
# A deposit is not a rights status: the copyright rules decide; the decision records the deposit clause and its note; a loan needs the
# owner's agreement; a depositor's consent letter on file changes nothing.
DEP_PD = {"author": "LANDRIEU Célestin (1831-1904)", "legal_status": "dépôt"}
DEP_INC = {"author": "VAUTRIN Claire (1962-)", "legal_status": "propriété de la Ville de Lyon ; dépôt 2015"}


def test_a_public_domain_deposit_is_public_domain_with_its_deposit_recorded():
    d = c.decide(DEP_PD, TODAY)
    assert d.rights_status == "PUBLIC_DOMAIN" and d.rule == "R4", (d.rule, d.rights_status)
    assert d.basis.get("deposit") == "Dépôt" and d.basis.get("author_death_year") == 1904, d.basis
    assert "Dépôt : « Dépôt » — mention à reproduire dans la documentation" in d.note and "accord du propriétaire (Code du patrimoine L. 451-9 et s.)" in d.note
    assert "Deposit: « Dépôt » — quote this credit in the documentation" in d.note_en and "need the owner's agreement" in d.note_en
    assert d.needs_human is c.CONFIRM_FIRST_PD and d.escalate_to is None    # the copyright rule sets it, not the deposit


def test_an_in_copyright_deposit_publishes_its_text_and_blocks_its_image_by_copyright():
    d = c.licences(c.decide(DEP_INC, TODAY), DEP_INC, False, None)
    assert d.rights_status == "IN_COPYRIGHT" and d.rule == "R3" and d.needs_human is False, (d.rule, d.rights_status, d.needs_human)
    assert d.metadata_licence_code == "TEXT_PUBLISHABLE" and d.media_licence_code == "MEDIA_BLOCKED"
    assert d.basis.get("deposit") == "Dépôt 2015", d.basis


def test_staff_and_public_read_the_same_deposit_wording():
    syn4 = next(f for f in fixtures() if f["ref"] == "SYN-0004")
    d = c.decide(syn4, TODAY)
    assert d.basis.get("deposit") == "Dépôt du Musée départemental des Deux-Rives (fictional), 1998", d.basis
    assert "dépôt dépôt" not in d.note.lower() and "« Dépôt du Musée départemental des Deux-Rives (fictional), 1998 »" in d.note_en
    path = os.path.join(REPO, "src", "functions", "public_doc.py")          # the public copy's builder (the Function App's file)
    if not os.path.exists(path):
        print("    (comparison skipped: src/functions/public_doc.py is not on this machine)"); return
    spec = importlib.util.spec_from_file_location("public_doc", path); pub = importlib.util.module_from_spec(spec); spec.loader.exec_module(pub)
    prefix = "Dépôt / On deposit : "
    for rec in (syn4, DEP_PD, DEP_INC, {"legal_status": "propriété de l'Etat ; dépôt du musée du Louvre 1937"}, {"deposit": "Dépôt du Musée du Louvre"},
                {"legal_status": "propriete de l'Etat ; depot de l'Etat (FNAC) 1952"}, {"legal_status": "  dépôt   de l'État  "},
                {"legal_status": "propriété de la commune ; achat 1952"}, {},
                *({"legal_status": x} for x in (*CONDE.values(), CONDE_NO_BAN, TOULOUSE, LOUVRE, "dépôt de l'Etat", "dépôt du Centre national des arts plastiques")),
                {"deposit": "interdiction de prêt et de dépôt"}, {"legal_status": "propriété de l'Etat ; mis en dépôt au musée 1937"}):
        public = pub.deposit_mention(rec)
        assert public is None or public.startswith(prefix), public
        assert c.deposit_clause(rec) == (public[len(prefix):] if public else None), (rec, c.deposit_clause(rec), public)


def test_a_deposit_travels_only_with_the_owners_agreement():
    for rec in (DEP_PD, DEP_INC, {"author": "ANONYME", "legal_status": "dépôt de l'État"}):
        d = c.licences(c.decide(rec, TODAY), rec, False, None)
        assert d.exhibition_code == "EXHIBIT_NEEDS_DEPOSITOR", (rec, d.rights_status, d.exhibition_code)
    owned = {**DEP_PD, "legal_status": "propriété de l'État"}
    assert c.licences(c.decide(owned, TODAY), owned, False, None).exhibition_code == "EXHIBIT_FREE"


def test_a_consent_letter_on_file_changes_nothing():
    for scope in ("texts", "texts_and_photographs"):
        for rec in (DEP_PD, DEP_INC):
            with_letter = {**rec, "deposit_consent": {"depositor": "Ville de Toulouse", "reference": "LET-2026-001", "letter_date": "2026-10-09", "scope": scope}}
            assert asdict(c.licences(c.decide(with_letter, TODAY), with_letter, False, None)) == asdict(c.licences(c.decide(rec, TODAY), rec, False, None)), (scope, rec)

# v0.5.1 (13 Oct 2026) - one deposit test. The musée Condé's real legal statuses (pop.culture.gouv.fr, verified 13 Oct): « interdiction
# de prêt et de dépôt » is the condition of the duc d'Aumale's gift - the works may never be lent or deposited. It is no deposit.
CONDE = {"000PE018875": "propriété privée personne morale ; interdiction de prêt et de dépôt ; donation sous réserve d'usufruit ; Chantilly ; musée Condé",
         "00000105273": "propriété privée personne morale ; donation sous réserve d'usufruit ; Chantilly ; musée Condé ; interdiction de prêt et de dépôt",
         "M5052000118": "propriété privée personne morale ; donation sous réserve d'usufruit ; Chantilly ; musée Condé ; interdiction de prêt ou de dépôt"}
CONDE_NO_BAN = "propriété privée personne morale, donation sous réserve d'usufruit, Chantilly, musée Condé"      # 50520006901
LOUVRE = "propriété de l'Etat ; dépôt du musée du Louvre 1937"
TOULOUSE = "propriété de la commune ; don manuel ; Toulouse ; musée des Augustins"
WORKS = ({"author": "CLOUET François (vers 1515-1572)", "date": "1540"}, {"author": "VAUTRIN Claire (1962-)"}, {"author": "MARTIN Paul", "date": "vers 1950"})


def _both(work, legal_status):
    """The rule's decision on the work with this legal status, and on the same work with none (copyright alone)."""
    rec = {**work, "legal_status": legal_status}
    return rec, c.licences(c.decide(rec, TODAY), rec, False, None), c.licences(c.decide(dict(work), TODAY), dict(work), False, None)


def test_the_rule_version_is_v0_6():
    assert c.RULE_VERSION == "cachet-policy-v0.6-2026-10-19", c.RULE_VERSION   # v0.6 (19 Oct 2026, unit 42): the photograph's rights holder


# ----------------------------------------------------------------------------- v0.6 (unit 42): who holds the photograph's rights
import contextlib
import licensing as lic


@contextlib.contextmanager
def policy(value):
    old = os.environ.get("MUSEUM_PHOTO_POLICY")
    os.environ["MUSEUM_PHOTO_POLICY"] = value
    try:
        yield
    finally:
        if old is None: os.environ.pop("MUSEUM_PHOTO_POLICY", None)
        else: os.environ["MUSEUM_PHOTO_POLICY"] = old


PD_REC = {"ref": "PH-PD", "title": "Vue du port", "author": "VERNET Joseph (1714-1789)", "date": "1754"}
MUSEUM = {"blob": "PH/original.jpg", "rights_holder": "museum", "credit": "Atelier MNAR", "licence": ""}


def decided(rec, media, value="case-by-case"):
    with policy(value):
        r = dict(rec, _media=media)
        return c.licences(c.decide(r, TODAY), r, False, None)


def test_v06_a_museum_photograph_of_a_public_domain_work_is_cleared_under_studio_owned():
    d = decided(PD_REC, MUSEUM, "studio-owned")
    assert (d.rights_status, d.media_licence_code, d.media_rights_holder, d.media_cleared) == ("PUBLIC_DOMAIN", "MEDIA_SEPARATE", "museum", True), asdict(d)
    assert "2019/790, art. 14" in d.media_licence and "service d'image" in d.media_licence


def test_v06_case_by_case_leaves_the_museums_photograph_to_a_person():
    d = decided(PD_REC, MUSEUM, "case-by-case")
    assert (d.media_licence_code, d.media_rights_holder, d.media_cleared) == ("MEDIA_SEPARATE", "museum", False) and "au cas par cas" in d.media_licence
    d2 = decided(PD_REC, MUSEUM, "anything-else")                   # an unknown setting reads as the safe default
    assert d2.media_cleared is False


def test_v06_an_open_licence_photograph_is_cleared_and_named():
    d = decided(PD_REC, {"rights_holder": "open_licence", "licence": "CC0 1.0"})
    assert (d.media_rights_holder, d.media_cleared) == ("open_licence", True) and "CC0 1.0" in d.media_licence
    d2 = decided(PD_REC, {"rights_holder": "open_licence", "licence": ""}, "studio-owned")   # ticked, none named: unknown
    assert (d2.media_rights_holder, d2.media_cleared) == ("unknown", False)


def test_v06_a_third_partys_photograph_stays_blocked_and_unknown_stays_to_clear():
    d = decided(PD_REC, {"rights_holder": "third_party", "credit": "Agence X", "licence": "CC BY"}, "studio-owned")
    assert (d.media_licence_code, d.media_cleared) == ("MEDIA_THIRD_PARTY", False)
    d2 = decided(PD_REC, {"rights_holder": "unknown"}, "studio-owned")
    assert (d2.media_licence_code, d2.media_rights_holder, d2.media_cleared) == ("MEDIA_SEPARATE", "unknown", False)


def test_v06_the_works_rights_come_first():
    living = dict(PD_REC, author="DUPONT Jeanne (1962-)", date="1999")
    d = decided(living, MUSEUM, "studio-owned")
    assert (d.rights_status, d.media_licence_code, d.media_cleared) == ("IN_COPYRIGHT", "MEDIA_BLOCKED", False)
    a = lic.assess({"use": "commercial", "format": "print", "territory": "france", "duration_months": 12}, asdict(d), False)
    assert a.tier == "REFERRED"


def test_v06_a_deposit_keeps_its_restrictions():
    dep = dict(PD_REC, legal_status="dépôt de l'Etat", deposit="dépôt de l'Etat")
    d = decided(dep, MUSEUM, "studio-owned")
    assert d.basis.get("deposit") and d.media_cleared is True and d.exhibition_code == "EXHIBIT_NEEDS_DEPOSITOR", asdict(d)
    p = asdict(d)
    assert lic.assess({"use": "commercial", "format": "print", "territory": "france", "duration_months": 12}, p, False).tier == "NEEDS_DEPOSITOR"
    assert lic.assess({"use": "education", "format": "web"}, p, False).tier == "OPEN_ACCESS"


def test_v06_licensing_reads_a_museum_photograph_as_an_image_service():
    p = asdict(decided(PD_REC, MUSEUM, "studio-owned"))
    free = lic.assess({"use": "education", "format": "web"}, p, False)
    paid = lic.assess({"use": "commercial", "format": "print", "territory": "france", "duration_months": 12}, p, False)
    assert free.tier == "OPEN_ACCESS" and paid.tier == "RATE_CARD" and paid.fee_eur > 0
    assert all("2019/790, art. 14" in x for x in (free.terms, free.terms_en, paid.terms, paid.terms_en))
    assert paid.basis["photo_rights_holder"] == "museum" and lic.RULE_VERSION == "licensing-policy-v0.3-2026-10-19"
    p2 = asdict(decided(PD_REC, MUSEUM, "case-by-case"))
    assert lic.assess({"use": "commercial", "format": "print"}, p2, False).tier == "NOT_LICENSABLE"


def test_v06_latest_record_reads_the_latest_photograph():
    base = [{"objectId": "PH-1", "seq": 1, "type": "ObjectRegistered", "payload": {"ref": "PH-1"}},
            {"objectId": "PH-1", "seq": 2, "type": "MetadataImported", "payload": {"record": dict(PD_REC)}}]
    rec, _ = c.latest_record(base)
    assert rec["_media"] is None
    evs = base + [{"objectId": "PH-1", "seq": 4, "type": "MediaAttached", "payload": {"rights_holder": "third_party"}},
                  {"objectId": "PH-1", "seq": 3, "type": "MediaAttached", "payload": {"rights_holder": "museum"}}]
    rec, _ = c.latest_record(evs)
    assert rec["_media"] == {"rights_holder": "third_party"}       # the latest by seq, whatever the order read


def test_v06_a_record_with_no_photograph_read_is_decided_as_v053():
    for fx in fixtures():
        d = c.licences(c.decide(dict(fx), TODAY), dict(fx), True, None)
        assert d.media_rights_holder == "" and d.media_cleared is False, fx.get("ref")


def test_v06_photo_rights_reads_a_photograph_attached_before_the_holder_was_recorded():
    assert lic.photo_rights({"licence": "Licence Ouverte 2.0"})["holder"] == "open_licence"
    assert lic.photo_rights({"credit": "Atelier MNAR, 2025"}, "studio-owned", "atelier mnar") == {
        "holder": "museum", "cleared": True, "licence": "", "credit": "Atelier MNAR, 2025", "why": "its credit is the museum's studio (MUSEUM_STUDIO_CREDIT)"}
    assert lic.photo_rights({"credit": "Atelier MNAR"}, "studio-owned", "")["holder"] == "unknown"     # no studio credit set: never guessed
    assert lic.photo_rights(None)["holder"] == "none" and lic.photo_policy({}) == "case-by-case"


def test_a_donors_loan_ban_is_no_deposit_and_copyright_decides_as_before():
    seen = set()
    for ref, status in CONDE.items():
        ban = "Interdiction de prêt ou de dépôt" if " ou de dépôt" in status else "Interdiction de prêt et de dépôt"
        for work in WORKS:
            rec, d, alone = _both(work, status)
            seen.add(d.rights_status)
            assert c.deposit_clause(rec) is None and "deposit" not in d.basis, (ref, d.basis)
            assert c.loan_ban_clause(rec) == ban and d.basis["loan_prohibited"] == ban, (ref, d.basis)
            assert (d.rights_status, d.rule, d.needs_human, d.escalate_to, d.metadata_licence_code, d.media_licence_code, d.rightsstatements_uri) == \
                   (alone.rights_status, alone.rule, alone.needs_human, alone.escalate_to, alone.metadata_licence_code, alone.media_licence_code, alone.rightsstatements_uri), ref
            assert d.exhibition_code == "EXHIBIT_PROHIBITED", (ref, d.exhibition_code)
            assert d.note == f"{alone.note} Prêt interdit : « {ban} » — conditions de la donation.", d.note
            assert d.note_en == f"{alone.note_en} Loans forbidden: « {ban} » — the donor's conditions.", d.note_en
            assert "Dépôt :" not in d.note and "Deposit:" not in d.note_en
    assert seen == {"PUBLIC_DOMAIN", "IN_COPYRIGHT", "UNDETERMINED"}, seen
    rec, d, alone = _both(WORKS[0], CONDE["000PE018875"])
    assert d.metadata_licence_code == "TEXT_PUBLISHABLE" and d.media_licence_code == "MEDIA_SEPARATE"   # publication and licences: as copyright says


def test_a_conde_status_without_a_ban_is_neither():
    for work in WORKS:
        rec, d, alone = _both(work, CONDE_NO_BAN)
        assert c.deposit_clause(rec) is None and c.loan_ban_clause(rec) is None, rec
        assert asdict(d) == asdict(alone), (rec, d.basis, d.exhibition_code)


def test_a_real_deposit_is_still_a_deposit_with_the_public_credit_in_the_same_words():
    rec, d, alone = _both(WORKS[0], LOUVRE)
    assert c.deposit_clause(rec) == "Dépôt du musée du Louvre 1937" and d.basis.get("deposit") == "Dépôt du musée du Louvre 1937", d.basis
    assert "loan_prohibited" not in d.basis and d.exhibition_code == "EXHIBIT_NEEDS_DEPOSITOR", (d.basis, d.exhibition_code)
    assert (d.rights_status, d.rule, d.metadata_licence_code) == (alone.rights_status, alone.rule, alone.metadata_licence_code) == ("PUBLIC_DOMAIN", "R4", "TEXT_PUBLISHABLE")
    assert "Deposit: « Dépôt du musée du Louvre 1937 » — quote this credit in the documentation" in d.note_en
    for status, clause in (("dépôt de l'Etat", "Dépôt de l'Etat"), ("dépôt du Centre national des arts plastiques", "Dépôt du Centre national des arts plastiques"),
                           ("propriété de l'Etat ; mis en dépôt au musée 1937", "Mis en dépôt au musée 1937"), ("DÉPÔT DE L'ÉTAT", "DÉPÔT DE L'ÉTAT")):
        assert c.deposit_clause({"legal_status": status}) == clause, (status, c.deposit_clause({"legal_status": status}))
    path = os.path.join(REPO, "src", "functions", "public_doc.py")
    if not os.path.exists(path):
        print("    (public credit skipped: src/functions/public_doc.py is not on this machine)"); return
    spec = importlib.util.spec_from_file_location("public_doc", path); pub = importlib.util.module_from_spec(spec); spec.loader.exec_module(pub)
    assert pub.deposit_mention(rec) == "Dépôt / On deposit : Dépôt du musée du Louvre 1937", pub.deposit_mention(rec)
    assert all(pub.deposit_mention({"legal_status": x}) is None for x in (*CONDE.values(), CONDE_NO_BAN, TOULOUSE))


def test_a_communes_gift_is_neither():
    rec, d, alone = _both(WORKS[0], TOULOUSE)
    assert c.deposit_clause(rec) is None and c.loan_ban_clause(rec) is None and asdict(d) == asdict(alone) and d.exhibition_code == "EXHIBIT_FREE"


def test_the_deposit_field_is_a_place_read_with_the_same_clause_test():
    """v0.5.2: the deposit field (Lieu de dépôt) speaks through its PLACE - a ban in it is no deposit; « dépôt du … » names no place
    and, without a deposit in the legal status, no deposit received (v0.5.1 read it as one); SYN-0004 (its legal status says « dépôt »)
    keeps its credit in the deposit field's words."""
    assert c.deposit_clause({"deposit": "interdiction de prêt et de dépôt"}) is None and c.placed_at({"deposit": "interdiction de prêt et de dépôt"}) is None
    rec = {"legal_status": CONDE["000PE018875"], "deposit": "Dépôt du Musée du Louvre"}
    assert c.deposit_clause(rec) is None and c.placed_at(rec) is None and c.deposit_place(rec) is None, (c.deposit_clause(rec), c.placed_at(rec))
    syn4 = next(f for f in fixtures() if f["ref"] == "SYN-0004")
    assert c.deposit_clause(syn4) == "Dépôt du Musée départemental des Deux-Rives (fictional), 1998" and c.loan_ban_clause(syn4) is None
    assert c.placed_at(syn4) is None and "placed_at" not in c.decide(syn4, TODAY).basis
    assert c.deposit_place({"deposit": "dépôt ; Toulouse ; chambre de commerce"}) == ["chambre de commerce", "Toulouse"]
    assert c.deposit_place({"deposit": "DÉPÔT AU SÉNAT ; Paris"}) == ["SÉNAT", "Paris"] and c.deposit_place({"deposit": "en dépôt à la préfecture"}) == ["la préfecture"]


# v0.5.2 - the deposit field is Joconde's « Lieu de dépôt » (DEPO): a PLACE, not "a work held for another owner". The eight
# Augustins "deposits" of v0.5.1, read on pop.culture.gouv.fr (13 Oct): seven are the museum's OWN works placed elsewhere; one,
# 00000083429 (Brayer, inventory D 1950 6), is the State's work deposited at the museum in 1950. The records as the store holds them -
# the stand-in (load_events.stand_in): museum_name MNAR, the real holder in source_museum.
STAND_IN = {"museum_name": "Musée National des Arts Réunis", "museum_key": "Musée National des Arts Réunis — Paris",
            "source_museum": "musée des Augustins", "source_museum_key": "musée des Augustins — Toulouse"}
AUG_OWN = "propriété de la commune ; {} ; Toulouse ; musée des Augustins"
PLACED = {"00000071827": (AUG_OWN.format("achat"), "dépôt ; Toulouse ; chambre de commerce", "chambre de commerce, Toulouse"),
          "00000085049": (AUG_OWN.format("achat"), "dépôt ; Toulouse ; chambre de commerce", "chambre de commerce, Toulouse"),
          "00000072056": (AUG_OWN.format("achat"), "dépôt ; Toulouse ; théâtre du Capitole", "théâtre du Capitole, Toulouse"),
          "00000085020": (AUG_OWN.format("legs"), "dépôt ; Toulouse ; hôtel de ville", "hôtel de ville, Toulouse"),
          "000SC015316": (AUG_OWN.format("achat"), "dépôt ; Toulouse ; agence des bâtiments de France", "agence des bâtiments de France, Toulouse"),
          "000SC015878": (AUG_OWN.format("achat"), "dépôt ; Toulouse ; église des Récollets", "église des Récollets, Toulouse"),
          "000SC016347": (AUG_OWN.format("achat"), "dépôt ; Toulouse ; centre culturel municipal", "centre culturel municipal, Toulouse")}
BRAYER = {**STAND_IN, "ref": "00000083429", "author": "Brayer Yves (1907-1990)", "date": "1949", "rights_flag": "oui", "inventory": "D 1950 6 ; NO 21476",
          "legal_status": "propriété de l'Etat ; achat", "deposit": "dépôt ; Toulouse ; musée des Augustins"}


def _placed(ref):
    legal, depo, _ = PLACED[ref]
    return {**STAND_IN, "ref": ref, "legal_status": legal, "deposit": depo}


def test_seven_augustins_works_placed_elsewhere_are_the_museums_own_and_copyright_decides():
    seen = set()
    for ref, (_, _, place) in PLACED.items():
        for work in WORKS:
            rec = {**_placed(ref), **work}
            d = c.licences(c.decide(rec, TODAY), rec, False, "musée des Augustins")
            alone = c.licences(c.decide(dict(work), TODAY), dict(work), False, "musée des Augustins")
            seen.add(d.rights_status)
            assert c.deposit_clause(rec) is None and not c.deposit_received(rec) and c.placed_at(rec) == place, (ref, c.deposit_clause(rec), c.placed_at(rec))
            assert d.basis.get("placed_at") == place and "deposit" not in d.basis and "loan_prohibited" not in d.basis, (ref, d.basis)
            assert (d.rights_status, d.rule, d.needs_human, d.escalate_to, d.metadata_licence_code, d.media_licence_code, d.rightsstatements_uri, d.exhibition_code) == \
                   (alone.rights_status, alone.rule, alone.needs_human, alone.escalate_to, alone.metadata_licence_code, alone.media_licence_code,
                    alone.rightsstatements_uri, alone.exhibition_code), ref       # the loan: the copyright code - the museum decides
            assert d.note == f"{alone.note} Déposé à : {place} — œuvre du musée placée hors les murs ; un prêt relève du musée seul, après rappel de l'œuvre.", d.note
            assert d.note_en == f"{alone.note_en} Placed at: {place} — the museum's own work, held elsewhere; a loan is the museum's own decision, once the work is recalled.", d.note_en
    assert seen == {"PUBLIC_DOMAIN", "IN_COPYRIGHT", "UNDETERMINED"}, seen
    downing = {**_placed("00000071827"), "author": "Downing Joe (1925-2007)", "date": "1966"}        # the real notice: in copyright until 2078
    d = c.licences(c.decide(downing, TODAY), downing, False, "musée des Augustins")
    assert (d.rights_status, d.rule, d.exhibition_code, d.basis.get("placed_at")) == ("IN_COPYRIGHT", "R3", "EXHIBIT_NEEDS_RIGHTS_HOLDER", "chambre de commerce, Toulouse"), d


def test_brayer_is_the_states_work_deposited_at_the_museum_with_the_owners_credit():
    alone_rec = {k: v for k, v in BRAYER.items() if k not in ("legal_status", "deposit")}
    d, alone = (c.licences(c.decide(r, TODAY), r, False, "musée des Augustins") for r in (BRAYER, alone_rec))
    assert c.deposit_received(BRAYER) and c.deposit_clause(BRAYER) == "Dépôt de l'Etat" and c.placed_at(BRAYER) is None, (c.deposit_clause(BRAYER), c.placed_at(BRAYER))
    assert (d.rights_status, d.rule, d.needs_human, d.escalate_to) == (alone.rights_status, alone.rule, alone.needs_human, alone.escalate_to) == ("IN_COPYRIGHT", "R3", False, None)
    assert (d.metadata_licence_code, d.media_licence_code, d.rightsstatements_uri) == (alone.metadata_licence_code, alone.media_licence_code, alone.rightsstatements_uri)
    assert d.basis.get("deposit") == "Dépôt de l'Etat" and "placed_at" not in d.basis and d.exhibition_code == "EXHIBIT_NEEDS_DEPOSITOR", (d.basis, d.exhibition_code)
    assert d.note == f"{alone.note} Dépôt : « Dépôt de l'Etat » — mention à reproduire dans la documentation ; prêt à un tiers et licences de reproduction " \
                     "commerciale : accord du propriétaire (Code du patrimoine L. 451-9 et s.).", d.note


def test_deposited_here_means_the_museum_itself_on_another_owners_work():
    for depo in ("dépôt ; Toulouse ; musée des Augustins", "DÉPÔT ; Toulouse ; Musée des Augustins", "depot ; Toulouse ; musee des augustins",
                 "dépôt ; Paris ; Musée National des Arts Réunis"):                          # folded and in any case; MNAR stands in for the museum
        rec = {**BRAYER, "deposit": depo}
        assert c.deposit_clause(rec) == "Dépôt de l'Etat" and c.placed_at(rec) is None, (depo, c.deposit_clause(rec), c.placed_at(rec))
    own_here = {**BRAYER, "legal_status": AUG_OWN.format("achat")}                         # the museum's own work, at home: neither
    d = c.licences(c.decide(own_here, TODAY), own_here, False, None)
    assert c.deposit_clause(own_here) is None and c.placed_at(own_here) is None and not ({"deposit", "placed_at"} & set(d.basis)), d.basis
    assert d.exhibition_code == "EXHIBIT_NEEDS_RIGHTS_HOLDER", d.exhibition_code
    louvre = {**_placed("00000072056"), "deposit": "dépôt ; Paris ; musée du Louvre"}       # another museum is another place
    assert c.placed_at(louvre) == "musée du Louvre, Paris" and c.deposit_clause(louvre) is None
    assert c.deposit_clause({**BRAYER, "legal_status": "propriété de l'Etat ; dépôt du musée du Louvre 1937"}) == "Dépôt du musée du Louvre 1937"   # the legal status's own words first


def test_staff_and_public_read_the_same_place_and_credit():
    path = os.path.join(REPO, "src", "functions", "public_doc.py")
    if not os.path.exists(path):
        print("    (comparison skipped: src/functions/public_doc.py is not on this machine)"); return
    spec = importlib.util.spec_from_file_location("public_doc", path); pub = importlib.util.module_from_spec(spec); spec.loader.exec_module(pub)
    syn4 = next(f for f in fixtures() if f["ref"] == "SYN-0004")
    recs = [_placed(r) for r in PLACED] + [BRAYER, syn4, {**STAND_IN, "legal_status": CONDE["000PE018875"]}, {**BRAYER, "legal_status": AUG_OWN.format("achat")},
            {**BRAYER, "deposit": "DÉPÔT ; Toulouse ; Musée des Augustins"}, {**_placed("00000072056"), "deposit": "dépôt ; Paris ; musée du Louvre"},
            {"deposit": "dépôt au Sénat ; Paris"}, {"deposit": "dépôt du musée du Louvre"}, {"legal_status": "propriété de l'Etat ; dépôt"},
            {"legal_status": "propriété privée ; dépôt"}, {"legal_status": "dépôt", "deposit": "dépôt ; Paris ; préfecture"}, {}]
    for rec in recs:
        credit, where = pub.deposit_mention(rec), pub.placed_mention(rec)
        assert c.deposit_clause(rec) == (credit[len("Dépôt / On deposit : "):] if credit else None), (rec, c.deposit_clause(rec), credit)
        assert c.placed_at(rec) == (where[len("Déposé à / Placed at : "):] if where else None), (rec, c.placed_at(rec), where)
    assert [pub.placed_mention(_placed(r)) for r in PLACED] == [f"Déposé à / Placed at : {p}" for _, _, p in PLACED.values()]
    assert pub.deposit_mention(BRAYER) == "Dépôt / On deposit : Dépôt de l'Etat" and pub.placed_mention(BRAYER) is None
    assert all(pub.deposit_mention(_placed(r)) is None for r in PLACED)                      # v0.5.1 printed « Dépôt / On deposit : Dépôt » on all seven


def test_image_rights_and_out_of_commerce_say_in_copyright_not_eu_orphan_work():
    inc = "http://rightsstatements.org/vocab/InC/1.0/"
    assert c.RS["QUARANTINE_IMAGE_RIGHTS"] == c.RS["PENDING_OOC_6_MONTHS"] == c.RS["IN_COPYRIGHT"] == inc, c.RS
    assert not any("InC-OW-EU" in uri for uri in c.RS.values())                                # the orphan-work statement is for registered orphan works only
    for ref, status in (("SYN-0005", "QUARANTINE_IMAGE_RIGHTS"), ("SYN-0008", "PENDING_OOC_6_MONTHS")):
        fx = next(f for f in fixtures() if f["ref"] == ref)
        d = c.licences(c.decide(fx, TODAY), fx, True, None)
        assert (d.rights_status, d.rightsstatements_uri) == (status, inc), (ref, d.rights_status, d.rightsstatements_uri)
    assert (c.RS["PUBLIC_DOMAIN"], c.RS["UNDETERMINED"], c.RS["LICENSED_PUBLIC"], c.RS["BLOCKED_DEPOT"]) == \
           ("https://creativecommons.org/publicdomain/mark/1.0/", "http://rightsstatements.org/vocab/UND/1.0/",
            "https://creativecommons.org/licenses/by/4.0/", "http://rightsstatements.org/vocab/UND/1.0/")


def test_a_loan_ban_never_replaces_exhibit_na():
    info = {"record_type": "info", "category": "hours", "title": "Horaires", "legal_status": CONDE["000PE018875"]}
    d = c.licences(c.decide(info, TODAY), info, True, None)
    assert d.rights_status == "LICENSED_PUBLIC" and d.exhibition_code == "EXHIBIT_NA", (d.rights_status, d.exhibition_code)


# ----------------------------------------------------------------------------- v0.5.3 (16 Oct 2026): a work v0.5.2 sends to a person is read again
# The record forms below are the national catalogue's own (POP, read 13-14 Oct: docs/rights-155-sample-2026-10-13.md,
# docs/design-notes/m3-judgement-sample-2026-10-14.md). With c.READ_AGAIN = False, every test here fails but the last one.
def _r(author, note=None, date=None, period=None, **more):
    return {k: v for k, v in {"author": author, "author_note": note, "date": date, "period": period, **more}.items() if v is not None}


def _switch(name, value, fn):
    old = getattr(c, name)
    setattr(c, name, value)
    try:
        return fn()
    finally:
        setattr(c, name, old)


V052_R6 = {"rights_status": "UNDETERMINED", "rule": "R6", "needs_human": True, "escalate_to": "RightsOfficer"}


def test_v053_the_death_year_in_precisions_decides():
    for rec, dy in ((_r("BAUDRY Paul", "La Roche-sur-Yon,1828 ; Paris,1886", "1858", "3e quart 19e siècle"), 1886),          # no space after the comma
                    (_r("ACHENBACH Oswald", "Düsseldorf, 1827 ; Düsseldorf, 1905", "1863"), 1905),
                    (_r("CLAUDE Max", "?, 1824 ; ?, 1904", "1864 vers"), 1904),                                        # places unknown
                    (_r("ORLEANS Marie princesse d'", "Palerme, 1813 ; ?, 1839 ; femme", period="2e quart 19e siècle"), 1839),   # a third clause
                    (_r("CHAPLAIN Jules Clément", "CHAPLAIN : Mortagne-au-Perche, 1839 ; Paris, 1909 ; nationalité : Française", "1889"), 1909),
                    (_r("MARCHAIS Pierre Antoine", "?, 1763 ; ?, 1859", "1859 avant", "4e quart 18e siècle ; 1ère moitié 19e siècle"), 1859)):
        d = c.decide(rec, TODAY)
        assert (d.rights_status, d.rule, d.basis.get("author_death_year")) == ("PUBLIC_DOMAIN", "R4", dy), (rec["author"], d.rights_status, d.rule, d.basis)
        assert d.needs_human == c.CONFIRM_FIRST_PD and rec["author_note"] in d.basis["read_again"] and "Précisions sur l'auteur" in d.basis["read_again"], d.basis
        assert "Relu (règle v0.5.3) : Précisions sur l'auteur" in d.note and "Read again (rule v0.5.3): Précisions sur l'auteur" in d.note_en, (d.note, d.note_en)


def test_v053_a_death_year_read_after_1955_is_in_copyright():
    d = c.decide(_r("DUPONT Jean", "Paris, 1890 ; Paris, 1970", "1950"), TODAY)
    assert (d.rights_status, d.rule, d.basis.get("author_death_year")) == ("IN_COPYRIGHT", "R3", 1970), (d.rights_status, d.rule, d.basis)
    lic = c.licences(d, {}, False, None)
    assert lic.media_licence_code == "MEDIA_BLOCKED" and lic.metadata_licence_code == "TEXT_PUBLISHABLE", (lic.media_licence_code, lic.metadata_licence_code)


def test_v053_a_death_in_the_mort_pour_la_france_window_is_held_with_a_person():
    assert c.mpf_window(TODAY) == (1926, 1955), c.mpf_window(TODAY)
    for rec, dy in ((_r("CAMPRIANI Alceste", "Terni, 1848 ; Lucques, 1933", "1880", "4e quart 19e siècle"), 1933),
                    (_r("PUECH Denys (sculpteur)", "PUECH : Gavernac, 03/12/1854 ; Rodez, 12/1942 ; nationalité : Française", "1909"), 1942),
                    (_r("MAILLART Diogène Ulysse Napoléon", "Chaussée-du-Bois, 1840 ; Paris, 1926", period="4e quart 19e siècle"), 1926),
                    (_r("LABATUT Jules Jacques;CRESCENZI-FUSE A (fondeur)", "Toulouse, 1851 ; Biarritz, 1935", "1881-1882"), 1935),   # the founder is no author
                    (_r("DURAND Pierre", "Paris, 1880 ; Paris, 1955"), 1955)):
        d = c.decide(rec, TODAY)
        assert {k: getattr(d, k) for k in V052_R6} == V052_R6 and d.basis.get("reason") == "check_mort_pour_la_france", (rec["author"], d.rule, d.basis)
        assert d.basis.get("author_death_year") == dy and "L. 123-10" in d.note and "L. 123-10" in d.note_en and str(dy) in d.note, (d.basis, d.note)
    assert (c.decide(_r("DURAND Pierre", "Paris, 1850 ; Paris, 1925"), TODAY).rule, c.decide(_r("DURAND Pierre", "Paris, 1880 ; Paris, 1956"), TODAY).rule) == ("R4", "R3")


def test_v053_flag_instead_of_hold_decides_public_domain_and_asks_a_person_to_check():
    d = _switch("MORT_POUR_LA_FRANCE", "flag", lambda: c.decide(_r("CAMPRIANI Alceste", "Terni, 1848 ; Lucques, 1933", "1880"), TODAY))
    assert (d.rights_status, d.rule, d.needs_human, d.escalate_to) == ("PUBLIC_DOMAIN", "R4", True, "RightsOfficer"), (d.rights_status, d.rule, d.needs_human, d.escalate_to)
    assert d.basis.get("reason") == "check_mort_pour_la_france" and "À vérifier : auteur mort en 1933" in d.note and "L. 123-10" in d.note_en, (d.basis, d.note)


def test_v053_av_jc_dates_are_read():
    for date, wy in (("712 av JC-332 av JC", -332), ("712 av JC-332 av JC (?),332 av JC-31 av JC (?)", -31), ("712 av JC entre, 332 av JC et", -332)):
        d = c.decide({"date": date, "domain": "archéologie;égyptien;sculpture"}, TODAY)              # no author: an Egyptian Late Period object
        assert (d.rights_status, d.rule, d.basis.get("work_date_year")) == ("PUBLIC_DOMAIN", "R5", wy), (date, d.rights_status, d.rule, d.basis)
        assert d.basis["read_again"] == f"Millésime de création : « {date} »", d.basis
    assert [c.date_bound(t) for t in ("2e siècle av JC", "1er siècle av JC ; 1er siècle", "après 1893", "1835 vers,?", "sans date", "")] == \
           [(-101, None), (100, None), (None, "open"), (None, "open"), (None, "unreadable"), (None, None)]


def test_v053_a_part_of_a_century_counts_to_its_last_year():
    assert [c.date_bound(t)[0] for t in ("1er quart 19e siècle", "1ère moitié 19e siècle", "3e quart 19e siècle", "1er tiers 19e siècle", "19e siècle",
                                         "4e quart 18e siècle ; 1ère moitié 19e siècle", "1859 avant", "1858 vers", "1879-80", "1879-1986")] == \
           [1825, 1850, 1875, 1834, 1900, 1850, 1859, 1858, 1880, 1986]
    d = c.decide(_r("ROBERT Hubert (attribué à)", period="1er quart 19e siècle"), TODAY)      # v0.5.2 read the century's middle, 1850
    assert (d.rights_status, d.rule, d.basis.get("work_date_year")) == ("PUBLIC_DOMAIN", "R5", 1825), (d.rights_status, d.rule, d.basis)
    d = c.decide(_r("ROBERT Hubert (attribué à)", period="2e quart 19e siècle"), TODAY)      # up to 1850: not before 1850
    assert d.rule == "R6" and d.basis.get("reason") == "attribution" and d.basis.get("work_year_latest") == 1850, d.basis


def test_v053_a_copy_is_decided_by_the_originals_author_never_the_copyist():
    sevres = "manufacture de Sèvres (manufacture);BARRE Jean Jacques (d'après)"
    d = c.decide(_r(sevres, "?, 1793 ; ?, 1855 ; un des meilleurs graveurs en médailles de son temps…", period="2e quart 19e siècle"), TODAY)
    assert (d.rights_status, d.rule, d.basis.get("author_death_year"), d.basis.get("attributed")) == ("PUBLIC_DOMAIN", "R5", 1855, True), (d.rule, d.basis)
    d = c.decide(_r("MENGIN Charles Auguste;BAUDRY Paul (d'après)", "Mengin : Paris, 1853 ; Paris, 1932", "1858", "2e moitié 19e siècle"), TODAY)
    assert d.rule == "R6" and d.basis.get("reason") == "copy" and "copiste (mort en 1932)" in d.note and "copyist's (died 1932)" in d.note_en, (d.basis, d.note)
    d = c.decide(_r(sevres, "?, 1793 ; ?, 1855 ; …"), TODAY)                                    # nothing dates the copy itself
    assert d.rule == "R6" and d.basis.get("reason") == "copy" and "ne date pas la copie" in d.note, (d.basis, d.note)


def test_v053_open_or_unreadable_life_dates_are_no_year_of_death():
    for note, reason in (("Paris, 1820 ; ?, après 1893", "death_open"), ("actif à Paris vers 1850", "death_open"),
                         ("Paris, 1820", "dates_unreadable"), ("peintre de fleurs, élève de Redouté", "dates_unreadable")):
        d = c.decide(_r("DECAEN Alfred", note, "1856"), TODAY)
        assert d.rule == "R6" and d.basis.get("reason") == reason and note in d.note and note in d.basis.get("read_again", ""), (note, d.basis, d.note)


def test_v053_coauthors_need_every_death_and_a_firm_needs_its_work_dated():
    two = "DUPONT Jean;MARTIN Paul"
    d = c.decide(_r(two, "DUPONT : Paris, 1800 ; Paris, 1870 ; MARTIN : Lyon, 1810 ; Lyon, 1890"), TODAY)
    assert (d.rule, d.basis.get("author_death_year")) == ("R4", 1890), (d.rule, d.basis)                     # the term runs from the last death
    d = c.decide(_r(two, "DUPONT : Paris, 1800 ; Paris, 1870"), TODAY)
    assert d.rule == "R6" and d.basis.get("reason") == "names" and "L. 123-2" in d.note, (d.basis, d.note)
    d = c.decide(_r(two, "Paris, 1800 ; Paris, 1870"), TODAY)                                                 # whose dates?
    assert d.rule == "R6" and d.basis.get("reason") == "names", d.basis
    firm = "manufacture de Sèvres (manufacture);BARRE Jean Jacques"
    d = c.decide(_r(firm, "?, 1793 ; ?, 1855"), TODAY)                                                         # a collective work: undated
    assert d.rule == "R6" and d.basis.get("reason") == "firm" and "L. 123-3" in d.note, (d.basis, d.note)
    assert c.decide(_r(firm, "?, 1793 ; ?, 1855", period="2e quart 19e siècle"), TODAY).rule == "R4"
    d = c.decide(_r("ATELIER YOSHIDA", date="1889", period="4e quart 19e siècle"), TODAY)
    assert d.rule == "R6" and d.basis.get("reason") == "firm" and "L. 113-2" in d.note, (d.basis, d.note)


def test_v053_what_stays_with_a_person_says_why():
    cases = ((_r("BAVOUX Charles", period="2e moitié 19e siècle"), "no_life_dates", "Lu : le champ auteur et « Précisions sur l'auteur » — aucune année de décès."),
             (_r("G F", "", "1879-1880"), "mark", "marque ou des initiales"),
             ({"domain": "arts décoratifs;céramique"}, "no_author_no_date", "un champ auteur vide n'est pas « anonyme »"),
             (_r(None, period="1ère moitié 19e siècle"), "no_author_dated", "jusqu'à 1850"),
             (_r("anonyme"), "anonymous_undated", "rien sur la notice ne date l'œuvre"),
             (_r("ANONYME", period="1ère moitié 20e siècle", inscription="signé en bas à droite"), "anonymous_signed", "porte une signature"),
             (_r("Maison Hamot (-)", period="19e siècle"), "firm", "œuvre collective ou anonyme"))
    for rec, reason, words in cases:
        d = c.decide(rec, TODAY)
        assert {k: getattr(d, k) for k in V052_R6} == V052_R6 and d.basis.get("reason") == reason, (rec, d.rule, d.basis)
        assert words in d.note and d.note_en and d.note_en != d.note and "no publication" in d.note_en and "aucune publication" in d.note, (reason, d.note, d.note_en)
        lic = c.licences(d, rec, False, None)
        assert (lic.metadata_licence_code, lic.media_licence_code, lic.exhibition_code) == ("TEXT_BLOCKED", "MEDIA_BLOCKED", "EXHIBIT_UNDETERMINED"), reason


def test_v053_the_author_field_comes_first_and_its_dates_are_never_replaced():
    rec = _r("DUPONT Jean (attribué à) (1850-1920)", "Paris, 1850 ; Paris, 1860", "1890")                     # the field's own death year: 1920
    assert c.life_reading(rec)["problem"] == "author_field" and c.life_reading(rec)["death_year"] is None
    d = c.decide(rec, TODAY)
    assert d.rule == "R6" and d.basis.get("death_year_found") is True and d.basis.get("reason") == "attribution", d.basis


def test_v053_every_other_decision_is_unchanged_field_by_field():
    recs = [dict(fx) for fx in fixtures()] + [{}]
    recs += [{**w, "legal_status": s} for w in WORKS for s in list(CONDE.values()) + [CONDE_NO_BAN, LOUVRE, TOULOUSE, "dépôt de l'État"]]
    recs += [_r("BAUDRY Paul (1828-1886)"), _r("X (1962-)"), _r("ANONYME", period="17e siècle"), _r("anonyme", date="1re moitié 17e siècle"),
             {"record_type": "info", "category": "hours", "title": "Horaires"}, _r("X (1880-1955)"), _r("X (1880-1956)")]
    changed = sent = 0
    for rec in recs:
        old = _switch("READ_AGAIN", False, lambda: asdict(c.licences(c.decide(dict(rec), TODAY), dict(rec), False, None)))
        new = asdict(c.licences(c.decide(dict(rec), TODAY), dict(rec), False, None))
        if old["rule"] == "R6":
            sent += 1
            assert {k: new[k] for k in ("rights_status", "rule", "needs_human", "escalate_to", "metadata_licence_code", "media_licence_code", "exhibition_code")} == \
                   {k: old[k] for k in ("rights_status", "rule", "needs_human", "escalate_to", "metadata_licence_code", "media_licence_code", "exhibition_code")} or new["rule"] != "R6", rec
            continue
        changed += old != new
        assert old == new, (rec, [k for k in old if old[k] != new[k]])
    assert changed == 0 and len(recs) - sent >= 30, (changed, sent, len(recs))


if __name__ == "__main__":
    import inspect
    failed = 0
    for name, fn in [(n, f) for n, f in globals().items() if n.startswith("test_") and inspect.isfunction(f)]:
        try:
            fn(); print(f"ok    {name}")
        except AssertionError as e:
            failed += 1; print(f"FAIL  {name}: {e}")
    print(f"\n{failed} failure(s)"); sys.exit(1 if failed else 0)
