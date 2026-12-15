"""trace_model.py - Trace v1.1's model step (21 Oct 2026, unit 52 and its follow-up 52b; ADR-005 amendment of 21 Oct 2026; Trace's
design note, section 7).

The design rule for every assistant: a model READS and proposes; rules DECIDE and guard; a person SIGNS. Trace v0.4 gathered the
texts and decided by rules, but it did not understand a passage, reconcile names, follow a lead or suggest where to look. This
module adds the reading. Off unless TRACE_MODEL is on (the agent host): off = Trace v0.4 exactly (trace_v0.assess, the same event).

  1 read      every text Trace gathered - the museum's own fields, each consulted record's - is read once; the model proposes links:
              the holder as written, the role (owner, dealer, sale, gift, bequest, deposit, seizure, restitution), the place, the date
              as written, how it changed hands, the source and the verbatim quote
  2 rule 1    CODE keeps a link only when its quote is in the text it cites (whitespace-normalised substring) and its holder and its
              date are in the quote; any other value it gives (the place, how, the years) must be there too or that value is
              dropped. Every drop is counted (`dropped`). A link with no date stays undated - a gap stays a gap.
  3 names     variants of one person or firm across texts (each with its quote) are a PROPOSAL for a person to confirm, never merged
  4 leads     each named owner, dealer or sale (at most 5 an object, at most 2 rounds) is searched in every enabled source
              (trace_sources.consult: the name with the title, or the maker); a record that is this object (the same match rule as
              v0.4) is read like the others, under rule 1. Every query is in the search log; a source that does not answer is a
              deferral (the host's retry schedule), never "not found"
  5 next      up to 3 suggestions per gap and per 1933-1945 flag - which kind of source (SOURCE_KINDS, a fixed list), what to search
              for, why - shown as suggestions, never as links
  6 rules     v0.4's gap, window, inventory, watch-term, custody and grading rules run on the merged chain (v0.4's links + the links
              read in records found by following leads); v0.4's gaps stay; the grade is the weaker of the rules' alone and the merged
  7 budget    90 s an object for the whole model part (BUDGET_S), in a worker thread; on a time-out, any model error, a refusal or an
              answer that is not the JSON asked for, v0.4's assessment is written as it is, with runtime "rules" and the reason
  8 origin    (v1.1, 52b) the chain begins with the object's origin when a text states it - its making by its maker, a commission or a
              first owner, with place and date as written and the quote, under rule 1; else an explicit first gap "origin not
              documented", which the rules treat like any gap (it can weaken the grade, never strengthen it)
  9 written   (v1.1, 52b) the chain in the profession's written form (the AAM guide's format as museums publish it): earliest first,
              each holder with place and date as written and how, a semicolon only where the later entry's quote names the earlier
              holder (the text states the transfer), else a full stop; dealers and sales in parentheses; sources as numbered notes;
              in French and in English, copyable for the researcher's file (standard_text)
 10 roles     (v1.2, 52c - the judge of 22 Oct: 4 of 26 kept links had the wrong role, all in the MNR chains: two MNR attributions given
              as deposits, a stay in someone's villa given as ownership, the arrival at the commission given as a restitution) every link's
              role comes from a closed list (ROLES, each defined in one line in the prompt); then a RULES check on every kept link: the role
              must agree with the quote's own words, French or English (check_link_role: « attribué au musée … par l'Office des biens et
              intérêts privés » - MNR attribution; « déposé au », « en dépôt » - deposit; « dans la villa de X », « chez X » - location;
              the commission de la récupération artistique, a Collecting Point, « récupéré » - recovery; « restitué à X » - restitution;
              « vendu à X », « adjugé à X » - X the buyer; « acquis de X », « acheté à X » - X the seller).
              Where the quote's cue is unambiguous the link takes the quote's role; otherwise its role is None - « role not stated in
              the quote ». Never a role the quote does not support. The run counts the links checked, the roles corrected and the roles
              not stated (payload["roles"]; the host's ROLES line; trace_eval.py's ROLES line)
 11 articles (v1.2.1, 52d - 52c's live re-measure: known links 16 of 25; 8 of the 9 links dropped as "holder not in the
              quote" had the holder written with a leading article, « le musée du Louvre … », against the quote's « au musée du Louvre
              … ») rule 1 tolerates ONE leading French article, nothing more: when the holder as written is not in its quote, it is
              tried once more without « le », « la », « les » or « l' » (any case); if that is in the quote, the link is kept with the
              holder as the QUOTE writes it, and counted (payload["holder_article_dropped"]; trace_eval.py's READING line). A holder
              found whole is never cut (« Le Corbusier »); an article alone is never a holder; the holder is still in its quote. The
              prompt (v1.2.1) asks for the holder as the quote writes it, with no leading article; a holder the quote names only by a
              pronoun (« celui-ci ») is left out
 12 sides     (v1.2.2, 52e - 52d's live re-measure, 22 Oct 17:00: the judge found 26 of 29 links supported, 89.6 %, M13 (c)'s 90 %
              missed by one link; the three not supported were roles: « deposit » given to the institution that received a deposit,
              which the judge reads as the depositor (twice), and a party named by « restitué par » left with no role) a deposit and
              a restitution say which side the holder is on: received_on_deposit (the institution that received the work on
              deposit: custody, not ownership) or deposited (the one who placed it there); returned (the holder that gave the work
              back, so it held it) or received_back (the owner or heirs who got it back). The rules check after the model: « déposé
              au X », « dépôt … au X » - X received_on_deposit; « déposé par Y », « Y le dépose » - Y deposited; « restitué par
              X », « X le restitue » - X returned; « restitué à Y » - Y received_back. The old names map onto the new ones (deposit
              -> received_on_deposit, restitution -> returned). The prompt (v1.2.2) defines each in one line and gives the three
              cases as its examples. The judge (judge_trace.py) does not change: it reads the new names as Trace writes them
Route: the model through the gateway (APIM_GATEWAY_URL, the staff key: counted, capped, logged), direct by identity only as its
fallback - no Foundry agent in the demo (Alex, 21 Oct 2026, 13:23: "Through the gateway"). `runtime` says model:<deployment>, or rules
when the model step did not count. Unit 57 (the production design, Alex 18:55, "C: production only"): with TRACE_AGENT_NAME set, the
registered agent reads first (trace_agent.py, its two tools run here; runtime foundry-agent:<name>), then the gateway, then direct;
APIM_MODELS_URL, when set, is the gateway's models URL taken whole (the staff project's AI Gateway). Both unset in the demo: 52b's routes. The worker runs in a copy of the caller's context, so the host's run span (app telemetry v1.2.0) stays
current there and the calls to the gateway carry its traceparent: one Trace run, one trace (tracker F-14).
"""
from __future__ import annotations

import asyncio, contextvars, json, os, re, threading, time, unicodedata

import trace_v0 as T

PROMPT_VERSION = "trace-prompt-v1.2.2-2026-10-22"   # v1.2.2 (52e): a deposit and a restitution say which side the holder is on - received_on_deposit or deposited, returned or received_back - one line each; INPUTS.md's three cases as the examples
# v1.2.1 line kept: PROMPT_VERSION = "trace-prompt-v1.2.1-2026-10-22"   # v1.2.1 (52d): the holder copied as the quote writes it, with no leading article; a holder named only by a pronoun is left out
# v1.2 line kept: PROMPT_VERSION = "trace-prompt-v1.2-2026-10-22"     # v1.2 (52c): the roles from a closed list, each defined in one line; null when the quote does not say it
# v1.1 line kept: PROMPT_VERSION = "trace-prompt-v1.1-2026-10-21"     # v1.1 (52b): the origin; no Foundry agent
# v1.0 line kept: PROMPT_VERSION = "trace-prompt-v1.0-2026-10-21"
BUDGET_S = 90.0                 # the whole model part, an object (brief 52, Build 7)
LEADS_MAX = 5                   # names searched an object, by the code and by the model together
ROUNDS_MAX = 2                  # rounds of following leads after the first reading
SUGGESTIONS_MAX = 3             # suggestions per gap or flag
READ_MIN_S = 15.0               # a reading call starts only with this much of the budget left
LEAD_MIN_S = 20.0               # a lead search starts only with this much left (an added source may take 15 s)
TEXT_MAX_CHARS = 8000           # one text, as sent (the quote check reads the whole text)
# v1.2 (52c): the closed list of roles - v1.0's eight first, as the page (i18n trm.role.*) and the judge read them, then what was missing
# (a sale names both sides; the MNR attribution and a location apart from a deposit or an ownership; the return to France apart from a
# restitution - the judge's four of 22 Oct, INPUTS.md; inheritance; the making). One line each, in the prompt (ROLE_LINES).
# v1.2.2 (52e): a deposit and a restitution say which side the holder is on. The judge of 22 Oct 17:00 read « deposit » given to the
# institution that received a work as the depositor (twice), and saw no holder in a party named by « restitué par » with no role
# (INPUTS.md). deposit -> received_on_deposit and deposited; restitution -> returned and received_back; 18 roles, the rest in order.
ROLES = ("owner", "dealer", "sale", "gift", "bequest", "received_on_deposit", "deposited", "seizure", "returned", "received_back",
         "seller", "buyer", "inheritance", "mnr_attribution", "location", "recovery", "maker", "commission")
# v1.2 line kept: ROLES = ("owner", "dealer", "sale", "gift", "bequest", "deposit", "seizure", "restitution", "seller", "buyer", "inheritance", "mnr_attribution", "location", "recovery", "maker", "commission")
# v1.0 line kept: ROLES = ("owner", "dealer", "sale", "gift", "bequest", "deposit", "seizure", "restitution")
ROLE_LINES = {
    "owner": "held the work as its own: the quote says it belonged to the holder or was in the holder's collection, and names no sale, gift, "
             "inheritance, deposit or attribution for this holder",
    "dealer": "a dealer or intermediary through whose hands the work passed (a gallery, a dealer, an agent), when the quote names no purchase or "
              "sale by this holder",
    "sale": "the sale itself as the entry - the auction house or the named sale - when the quote names no buyer or seller for this holder",
    "gift": "the work changed hands as a gift (don, donné, offert): the giver or the receiver the quote names",
    "bequest": "the work changed hands by a will (legs, légué): the testator or the legatee the quote names",
    "received_on_deposit": "received the work on deposit: the institution where it was placed, which held it in custody, not as its "
                           "owner (déposé au X, dépôt … au X, en dépôt au X; deposited with X)",
    "deposited": "deposited the work: the one who placed it on deposit in another institution, as a rule its owner (déposé par Y, "
                 "Y le dépose; deposited by Y)",
    # v1.2 line kept: "deposit": "an owner placed the work in another institution, which holds it without owning it: the institution (déposé au, en dépôt au, dépôt au) or the one who placed it (déposé par)",
    "seizure": "seized or confiscated the work (saisi, confisqué; the ERR)",
    "returned": "returned the work (a restitution): the holder that gave it back to its owner or the owner's heirs, so it held the "
                "work until then (restitué par X, X le restitue, rendu par X; returned by X)",
    "received_back": "received the work back (a restitution): the owner or the owner's heirs to whom it was returned (restitué à Y, "
                     "rendu à Y; returned to Y)",
    # v1.2 line kept: "restitution": "the work was returned to its owner or the owner's heirs (restitué à, rendu à)",
    "seller": "sold the work or consigned it to a sale: the quote says it was sold by, bought from or acquired from the holder (vendu par, "
              "acquis de, acheté à, acquis chez, la vente X)",
    "buyer": "bought the work: the quote says it was sold to, knocked down to, bought or acquired by the holder (vendu à, adjugé à, acheté par, "
             "acquis par)",
    "inheritance": "the work passed to heirs (par succession, hérité, par descendance): the heir, or the person whose estate it came from",
    "mnr_attribution": "a recovered (MNR) work attributed to a museum by the Office des biens et intérêts privés (attribué au musée ... par "
                       "l'Office des biens et intérêts privés): the museum's custody pending restitution - never an ownership, never a deposit",
    "location": "the work was at a place or in someone's house (dans la villa de X, chez X, arrive au): where it was, never an ownership by itself",
    "recovery": "the work's return to France after the war: it reaches a Central Collecting Point or the commission de la récupération "
                "artistique, is recovered or repatriated (récupéré, rapatrié) - not a restitution to an owner",
    "maker": "made the work, or held it in the maker's studio (dans l'atelier de)",
    "commission": "commissioned the work (commandé par, commande de)",
}
# Old or other names a reader may give, mapped onto the list (a name not here and not on the list is dropped and counted, as in v1.0).
# v1.2.2 (52e): the old names map onto the new ones - deposit was given to the institution that received the work (INPUTS.md), the
# restitution role now says the holder returned it (the brief); « deposited » and « returned » are roles of the list now, not aliases.
ROLE_ALIASES = {"deposit": "received_on_deposit", "custody": "received_on_deposit", "custodian": "received_on_deposit",
                "depositary": "received_on_deposit", "loan": "received_on_deposit", "on deposit": "received_on_deposit",
                "received on deposit": "received_on_deposit", "deposit received": "received_on_deposit", "depositor": "deposited",
                "deposited by": "deposited", "restitution": "returned", "restituted": "returned", "restituted by": "returned",
                "returned by": "returned", "received back": "received_back", "restituted to": "received_back",
                "returned to": "received_back", "restitution to": "received_back",
                "attribution": "mnr_attribution", "mnr attribution": "mnr_attribution", "mnr": "mnr_attribution", "allocation": "mnr_attribution",
                "allocated": "mnr_attribution", "place": "location", "located": "location", "stay": "location", "residence": "location",
                "intermediary": "dealer", "agent": "dealer", "gallery": "dealer", "consignee": "dealer",
                "purchaser": "buyer", "purchase": "buyer", "acquirer": "buyer", "bought": "buyer", "vendor": "seller", "consignor": "seller",
                "sold": "seller", "auction": "sale", "auction house": "sale", "donation": "gift", "donor": "gift", "donee": "gift",
                "legacy": "bequest", "legatee": "bequest", "testator": "bequest", "heir": "inheritance", "heirs": "inheritance",
                "descent": "inheritance", "inherited": "inheritance", "succession": "inheritance", "recovered": "recovery",
                "repatriation": "recovery", "confiscation": "seizure",
                "confiscated": "seizure", "seized": "seizure", "artist": "maker", "studio": "maker", "commissioned": "commission",
                "commissioner": "commission", "first_owner": "owner", "first owner": "owner", "collector": "owner", "ownership": "owner"}
ROLE_NONE = ("none", "null", "not stated", "role not stated", "unknown", "unstated", "n/a")
ORIGIN_KINDS = ("maker", "commission", "first_owner")   # v1.1 (52b): how the object began, when a text states it
LEAD_ROLES = ("owner", "dealer", "sale", "seller", "buyer", "inheritance", "gift", "bequest")   # v1.2: the parties a lead may name
OWN_FIELDS = ("history", "former_owners", "acquisition", "inscription")
RECORD_FIELDS = ("history", "former_owners", "acquisition")
GRADE_RANK = {"assuré": 0, "probable": 1, "incomplet": 2}
DEPLOYMENT = os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "gpt-5.4")
AOAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://aif-museum-demo.openai.azure.com/")
REASONING_EFFORTS = ("minimal", "low", "medium", "high")

# Where to look next: the fixed list of source kinds (also in docs/design-notes/trace-provenance-research-agent.md, section 7).
SOURCE_KINDS = {
    "recovered_works": {"en": "Recovered-works records (the Rose-Valland base, the MNR files)",
                        "fr": "Archives des œuvres récupérées (base Rose-Valland, dossiers MNR)",
                        "what": "works recovered in Germany after 1945, their histories and the French restitution files"},
    "err_database": {"en": "The Jeu de Paume (ERR) database", "fr": "La base du Jeu de Paume (ERR)",
                     "what": "the seizures of the Einsatzstab Reichsleiter Rosenberg in France, 1940-1944, with their inventory cards"},
    "lost_art": {"en": "The Lost Art database (German Lost Art Foundation)", "fr": "La base Lost Art (Centre allemand des biens culturels perdus)",
                 "what": "reported losses and found objects, 1933-1945"},
    "auction_catalogue": {"en": "Auction sale catalogues and their annotated copies", "fr": "Catalogues de ventes aux enchères et leurs exemplaires annotés",
                          "what": "a sale's lots, sellers, buyers and prices (the Hôtel Drouot's, for example)"},
    "dealer_archive": {"en": "Dealers' stock books and archives", "fr": "Livres de stock et archives de marchands",
                       "what": "a gallery's purchases, sales and consignments"},
    "catalogue_raisonne": {"en": "The artist's catalogue raisonné", "fr": "Le catalogue raisonné de l'artiste",
                           "what": "each known work's owners, exhibitions and sales"},
    "exhibition_catalogue": {"en": "Exhibition catalogues and loan records", "fr": "Catalogues d'exposition et registres de prêts",
                             "what": "who lent the work, and when"},
    "museum_archive": {"en": "The museum's own files", "fr": "Les dossiers du musée",
                       "what": "inventory registers, acquisition files, correspondence"},
    "national_archives": {"en": "National archives (restitution, deposit and seizure files)", "fr": "Archives nationales (dossiers de restitution, de dépôt et de saisie)",
                          "what": "in France the Archives nationales and the diplomatic archives' recovery files"},
    "notarial_records": {"en": "Probate inventories and notaries' records", "fr": "Inventaires après décès et minutes notariales",
                         "what": "an estate's contents at a death or a division"},
    "press_archive": {"en": "Newspapers and periodicals", "fr": "Presse et périodiques",
                      "what": "reports of sales, exhibitions and collections (in France, Gallica and RetroNews)"},
    "heirs_family": {"en": "Heirs and family papers", "fr": "Ayants droit et papiers de famille",
                     "what": "the heirs of a named owner, their papers and photographs"},
}

INSTRUCTIONS = (
    "You are the reader of Trace, the provenance research assistant of a French national museum (level 2: you read and propose; "
    "rules decide; a person signs). Each message gives you TEXTS (each with an id: the museum's own record fields and records from "
    "research sources), the OBJECT (title, maker, date, inventory) and what the rules already found: GAPS and FLAGS, each with an id.\n\n"
    "Your work:\n"
    "1. LINKS. Read every text and list each change of hands or holding as one link: holder (the owner, holder, dealer, buyer or "
    "institution, exactly as the text writes it - copied as the quote writes it, with no leading article: from « puis déposé au musée "
    "Calvet d'Avignon en 1953 » the holder is « musée Calvet d'Avignon », never « le musée Calvet d'Avignon »), role (the holder's part in the event the quote describes: one of the ROLES below, "
    "or null when the quote does not say it), place (as written, or null), date (as "
    "written, or null), year_from and year_to (the four-digit years written in that date, or null), how (the words of the text that "
    "say how it changed hands, copied exactly, or null), source (the id of the text) and quote (the shortest sentence or clause of "
    "that text that holds the holder and the date, copied exactly, character for character, in the text's own language).\n"
    "2. NAMES. When the texts seem to name one person or firm in different ways (for example 'F. Fénéon' and 'Félix Fénéon'), propose "
    "them as variants, each with its source id and a quote that holds it, and say why in one short sentence. Never merge them yourself.\n"
    "3. WHERE TO LOOK NEXT. For each gap and each flag, up to 3 suggestions: for (the gap's or flag's id), kind (one of the source "
    "kinds below), search_for (what to search for there: names, dates, sale numbers, taken from the texts) and why, in English "
    "(why_en) and in French (why_fr), at most 25 words each. A suggestion is advice to a researcher, never a link.\n"
    "4. ORIGIN. If a text states how the object began - its making by its maker (for example, in the maker's studio), a commission, or "
    "its first owner - give it once: kind (one of: " + ", ".join(ORIGIN_KINDS) + "), holder (as written), place (or null), date (as "
    "written, or null), how (the words that say it, copied exactly, or null), source and quote (copied exactly; it holds the holder "
    "and the date). If no text states the origin, give null: never infer it from the maker's name or the object's date.\n\n"
    "ROLES (the holder's part, as the quote says it; one line each):\n" + "\n".join(f"- {k}: {v}" for k, v in ROLE_LINES.items()) + "\n"
    "A role is what the quote's own words say about this holder, never what you know or infer: a seller is never the buyer; a museum "
    "to which the Office des biens et intérêts privés attributed a recovered work holds it pending restitution (mnr_attribution), "
    "which is neither a deposit nor an ownership; being in someone's house or arriving somewhere is a location, not an ownership; "
    "reaching the commission de la récupération artistique or a Collecting Point is recovery, not restitution. When the quote does "
    "not say the holder's part, give null.\n"
    "A deposit and a restitution each have two sides: give the holder its own side. The institution where a work was placed received_on_deposit (it held the work in custody, not as its owner); the one who placed it there deposited it. The holder that gave a work back returned it (so it held the work until then); the owner or the heirs who got it back received_back. Three cases from the museum's own sources: « puis déposé par Heinrich Hoffmann, Munich, au Führerbau lors de la débâcle allemande » - Führerbau: received_on_deposit; Heinrich Hoffmann: deposited. « Fonds National d'Art Contemporain (PFH-388) avec dépôt en 1872 au musée de Vendôme » - musée de Vendôme: received_on_deposit. « Le tableau est restitué par la République Fédérale d'Allemagne en 1994 » - République Fédérale d'Allemagne: returned.\n\n"
    "Source kinds:\n" + "\n".join(f"- {k}: {v['en']} - {v['what']}" for k, v in SOURCE_KINDS.items()) + "\n\n"
    "The system checks every answer; anything that breaks these rules is dropped and counted:\n"
    "- Copy each quote exactly from the text whose id you give. Do not translate, correct, shorten inside, or join two places of a text.\n"
    "- The holder and the date must appear in the quote as you write them. A link without a date has date null.\n"
    "- A holder the quote names only by a pronoun (« celui-ci », « il », « elle ») is not in that quote: leave the link out, or quote "
    "the sentence that names the holder.\n"
    "- Never add a holder, a date or a place the texts do not give. A gap stays a gap: if the texts do not say who held the work, "
    "do not fill it.\n"
    "- Do not judge whether a transfer was lawful or fair; the rules and a person do that.\n"
    "- Use only the roles and the source kinds listed. The system checks every role against the quote's own words: a role the quote "
    "does not support is replaced by the quote's, or left unstated.\n"
    "Tools: when the tools search_sources and read_record are available, you may use them to look for a named owner, dealer or sale "
    "in the museum's research sources (at most 5 names for an object; the system refuses more). A record that read_record returns "
    "gets a text id that you may then quote. Without tools, work from the texts given; the system follows the leads itself.\n\n"
    "Answer with JSON only:\n"
    '{"links": [{"holder": "...", "role": "...", "place": null, "date": "...", "year_from": 1941, "year_to": 1941, "how": "...", '
    '"source": "S1", "quote": "..."}], '
    '"names": [{"variants": [{"name": "...", "source": "S1", "quote": "..."}, {"name": "...", "source": "S2", "quote": "..."}], "why": "..."}], '
    '"suggestions": [{"for": "G1", "kind": "auction_catalogue", "search_for": "...", "why_en": "...", "why_fr": "..."}], '
    '"origin": {"kind": "commission", "holder": "...", "place": null, "date": null, "how": "...", "source": "S1", "quote": "..."}} '
    '- origin is null when no text states it.')

TOOL_DOCS = {
    "search_sources": "Search every research source the museum has switched on for a named owner, dealer or sale of this object "
                      "(the system adds the object's title; at most 5 names an object). Says which records came back and which are this object.",
    "read_record": "Read the provenance text of a record that search_sources found and marked as this object; returns its text ids for quoting.",
}


class NotJSON(ValueError):
    """The model's answer is not the JSON object asked for."""


class Cancelled(RuntimeError):
    """The budget ran out while the worker was still busy: it stops at its next step."""


def on() -> bool:
    return T.model_on()


def reasoning_effort():
    """TRACE_REASONING_EFFORT - minimal | low | medium | high; unset leaves the model's own default (as Folio's setting)."""
    v = os.environ.get("TRACE_REASONING_EFFORT", "").strip().lower()
    return v if v in REASONING_EFFORTS else None


# ----------------------------------------------------------------------------- rule 1, in code
def ws(s) -> str:
    """Whitespace-normalised text: NFC, every run of white space (no-break spaces included) one space, no space at the ends."""
    return " ".join(unicodedata.normalize("NFC", str(s if s is not None else "")).split())


def fold(s) -> str:
    return ws(s).casefold()


def _count(acc: dict, why: str, n: int = 1) -> None:
    acc["dropped"] += n
    acc["dropped_why"][why] = acc["dropped_why"].get(why, 0) + n


ARTICLE_RE = re.compile(r"(?:le|la|les)\s+(?=\S)|l['\u2019\u02bc]\s*(?=\S)", re.IGNORECASE)   # v1.2.1 (52d): one leading French article
ARTICLE_ONLY_RE = re.compile(r"(?:le|la|les|l['\u2019\u02bc])", re.IGNORECASE)                     # an article alone is never a holder


def without_article(holder: str) -> str | None:
    """v1.2.1 (52d): the holder without ONE leading French article (le, la, les, l' - any case, with its space or apostrophe), or None
    when it does not begin with one. Never more: whatever follows the first article is left as it is."""
    m = ARTICLE_RE.match(holder or "")
    return holder[m.end():] if m else None


def quote_form(quote: str, part: str) -> str | None:
    """v1.2.1 (52d): `part` as the QUOTE writes it - the quote's own characters (its case) where fold(part) is found in fold(quote);
    None when it is not there, or when the match would begin or end inside one character's folded form."""
    target, fq, owner = fold(part), "", []
    if not target:
        return None
    for i, ch in enumerate(quote):
        f = ch.casefold()
        fq += f
        owner += [i] * len(f)
    k = fq.find(target)
    if k < 0:
        return None
    end = k + len(target)
    a, b = owner[k], owner[end - 1]
    if (k > 0 and owner[k - 1] == a) or (end < len(fq) and owner[end] == b):
        return None
    return quote[a:b + 1]


def keep_link(raw, texts: dict, acc: dict) -> dict | None:
    """One proposed link through rule 1: kept (with the values that pass) or None. Every drop - the link or one value - is counted.
    v1.2.1 (52d): a holder written with a leading article that its quote does not have (« le musée du Louvre » against « au musée du
    Louvre ») is kept as the quote writes it, and counted in acc["holder_article_dropped"] - never a drop."""
    if not isinstance(raw, dict):
        _count(acc, "not a link"); return None
    sid = str(raw.get("source") or "").strip()
    t = texts.get(sid)
    if t is None:
        _count(acc, "cites no text Trace gave"); return None
    quote = ws(raw.get("quote"))
    if not quote or quote not in ws(t["text"]):
        _count(acc, "quote not in its source"); return None
    holder = ws(raw.get("holder"))
    if not holder or ARTICLE_ONLY_RE.fullmatch(holder):        # v1.2.1 (52d): an article alone is never a holder
        _count(acc, "holder not in the quote"); return None
    if fold(holder) not in fold(quote):                       # the holder as written, whole, first: « Le Corbusier » is never cut
        bare = without_article(holder)                        # v1.2.1 (52d): once more without ONE leading article, nothing more
        if not bare or fold(bare) not in fold(quote):
            _count(acc, "holder not in the quote"); return None
        holder = quote_form(quote, bare) or bare              # as the quote writes it: still in its quote (rule 1's guarantee)
        acc["holder_article_dropped"] = acc.get("holder_article_dropped", 0) + 1
    date = ws(raw.get("date"))
    if date and fold(date) not in fold(quote):
        _count(acc, "date not in the quote"); return None
    ys = T.years_in(date) if date else []
    link = {"holder": holder, "role": None, "place": None, "date": date or None, "years": ys, "from": ys[0] if ys else None,
            "to": ys[-1] if ys else None, "how": None, "quote": quote, "source": dict(t["cite"]), "text_id": sid,
            "found_in": t.get("found_in", "record"), "lead": t.get("lead")}
    role = str(raw.get("role") or "").strip().lower()
    role = ROLE_ALIASES.get(role, role)                     # v1.2 (52c): an old or other name mapped onto the closed list
    if role in ROLES:
        link["role"] = role
    elif role and role not in ROLE_NONE:
        _count(acc, "role not on the list")
    for k in ("place", "how"):
        v = ws(raw.get(k))
        if v:
            if fold(v) in fold(quote):
                link[k] = v
            else:
                _count(acc, f"{k} not in the quote")
    for k in ("year_from", "year_to"):                      # the years the rules use are the code's own reading of the date;
        y = raw.get(k)                                       # the model's are checked against it and counted when they differ
        if y in (None, ""):
            continue
        try:
            y = int(y)
        except (TypeError, ValueError):
            _count(acc, "a year that is not a year"); continue
        if y not in ys:
            _count(acc, "year not in the date")
    check_link_role(link, t["cite"].get("field") if isinstance(t.get("cite"), dict) else None)   # v1.2 (52c): rule 2, the role
    return link


# ----------------------------------------------------------------------------- rule 2, in code (v1.2, 52c): the role is the quote's
# The judge of 22 Oct (judge_trace.py on the provenance set, Trace v1.1 with the model): 4 of 26 kept links not supported, all wrong_role
# ("a seller given as the buyer, a deposit given as an ownership"), all in the MNR chains. Rule 1 proves a link's holder and date are in
# its quote; rule 2 proves its ROLE is what the quote's own words say about that holder. The cue is read around each place the holder is
# named, inside its clause: the preposition just before the holder (à, par, chez, de...) and the nearest cue word before it (vendu,
# acheté, déposé, attribué...), or the holder itself (a recovery body, a sale room), or the field it was read from (« anciens
# propriétaires »). An unambiguous cue gives the role; no cue, or cues that disagree, give None: « role not stated in the quote ».
def plain(s) -> str:
    """For the cue words only: whitespace-normalised, case-folded, accents and the typographic apostrophe taken off (é -> e, ’ -> ')."""
    t = unicodedata.normalize("NFD", ws(s).replace("\u2019", "'").replace("\u02bc", "'"))
    return "".join(c for c in t if not unicodedata.combining(c)).casefold()


_W = lambda words: r"\b(?:" + words + r")\b"
CUE_FAMILIES = (                     # (family, cue words) - the last one before the preposition decides; a word is plain (no accents)
    ("sell", _W(r"vendue?s?|revendue?s?|vend|vendent|revend|revendent|adjugee?s?|cedee?s?|cedent|sold|resold|sells|resells|knocked\s+down")),
    ("buy", _W(r"achetee?s?|achetent|rachetee?s?|acquise?s?|acquis|acquiert|acquierent|achat|achats|acquisition|obtenue?s?|bought|purchased|"
               r"acquired|purchase|buys|acquires")),
    ("deposit", _W(r"deposee?s?|deposes|depot|depots|en\s+depot|deposited|lodged|on\s+deposit")),
    ("entrust", _W(r"confiee?s?|entrusted|on\s+loan|lent")),       # entrusted: a deposit only for the one it was entrusted to
    ("allocate", _W(r"attribuee?s?|attribues|affectee?s?|affectes|allocated|assigned")),
    ("recover", _W(r"recuperee?s?|rapatriee?s?|recovered|repatriated")),
    ("place", _W(r"villa|maison|chateau|domicile|appartement|residence|demeure|caves?|grenier|coffres?|dans\s+la\s+propriete|house|home|"
                 r"apartment|castle|estate")),
    ("arrive", _W(r"arrive|arrivent|arrivee?s?|arrived|reached|reaches")),
    ("restitute", _W(r"restituee?s?|rendue?s?|restitution|returned|restituted")),
    ("seize", _W(r"saisie?s?|confisquee?s?|spoliee?s?|seized|confiscated|looted")),
    ("gift", _W(r"don|dons|donnee?s?|offerte?s?|gift|given|presented|donated")),
    ("bequest", _W(r"legs|leguee?s?|bequeathed|bequest")),
    ("inherit", _W(r"heritee?s?|heritage|succession|descendance|heritiers?|inherited|descent|heirs?|estate")),
    ("commission", _W(r"commandee?s?|commande|commissioned|commission")),
    ("make", _W(r"peinte?s?|realisee?s?|executee?s?|sculptee?s?|painted|made|executed|sculpted")),
    ("studio", _W(r"atelier|studio")),
    ("own", _W(r"appartient|appartenait|appartenu|appartenant|propriete|possession|possedee?s?|detenue?s?|owned|belonged|belonging|"
               r"collection|collections|coll")),
    ("sale", _W(r"vente|ventes|sale")),
)
CUE_RE = re.compile("|".join(f"(?P<{f}>{w})" for f, w in CUE_FAMILIES))
TITLES = (r"marchand|marchande|galeriste|antiquaire|dealer|collectionneur|collectionneuse|collector|docteur|dr|me|maitre|mgr|monseigneur|"
          r"comte|comtesse|baron|baronne|vicomte|vicomtesse|marquis|marquise|duc|duchesse|prince|princesse|mme|mlle|m|monsieur|madame|"
          r"sieur|mr|mrs|ms|sir|lady|lord|count|countess")
DEALER_TITLES = ("marchand", "marchande", "galeriste", "antiquaire", "dealer")
PREP_RE = re.compile(r"(?:^|\s|\()(?P<prep>a|au|aux|chez|aupres\s+de|aupres\s+du|dans|vers|par|de|du|des|d'|to|by|with|at|in|from|of|for|pour)"
                     r"\s*(?:(?:le|la|les|l'|the)\s*)?(?:(?P<title>" + TITLES + r")\.?\s+)?$")
HOLDER_TIER0 = (("recovery", re.compile(r"collecting\s+point|recuperation\s+artistique|biens\s+et\s+interets\s+prives|\bobip\b|"
                                        r"monuments,?\s+fine\s+arts|service\s+de\s+protection\s+des\s+oeuvres|commission\s+de\s+choix")),
                # (the Office des biens et intérêts privés, which attributes a recovered work to a museum, is a body of the recovery too)
                ("seizure", re.compile(r"einsatzstab|\berr\b|dienststelle\s+westen|devisenschutzkommando")),
                ("sale", re.compile(r"\bdrouot\b|hotel\s+des\s+ventes|christie|sotheby|dorotheum|lempertz|bonhams|galliera|"
                                    r"commissaires?-priseurs?|^ventes?\b|\bauction\b")))
HOLDER_TIER2 = (("owner", re.compile(r"^(?:la\s+|les\s+)?collections?\b")),
                ("dealer", re.compile(r"^(?:la\s+)?galerie\b|\bgallery\b|&\s*(?:cie|co)\b|^(?:le\s+)?marchand\b")))
MNR_CONTEXT = re.compile(r"biens\s+et\s+interets\s+prives|\bobip\b|\bmnr\b|recuperation\s+artistique|commission\s+de\s+choix|"
                         r"collecting\s+point")   # an attribution is an MNR attribution only when the quote says the recovery is behind it
INSTITUTION = re.compile(r"\b(?:musee|musees|museum|louvre|mobilier|fonds|fnac|frac|bibliotheque|archives|departement|chateau|palais|"
                         r"ministere|etat|ville|cathedrale|eglise|abbaye|universite|institut|centre|office|administration)\b")
# the preposition just before the holder, after the cue word: the holder's part (None = the quote names this holder's part as not ours
# to state - a seller from whom something was seized - the link keeps no role). v1.2.2 (52e): each side of a deposit and a restitution
# has its own role - « déposé au X » X received_on_deposit, « déposé par Y » Y deposited; « restitué par X » X returned, « restitué à
# Y » Y received_back (v1.2 gave deposit to both sides of a deposit, restitution to the receiver and none to the one who returned it)
PREP_ROLE = {
    "sell": {"a": "buyer", "au": "buyer", "aux": "buyer", "to": "buyer", "par": "seller", "by": "seller"},
    "buy": {"par": "buyer", "by": "buyer", "a": "seller", "au": "seller", "aux": "seller", "chez": "seller", "aupres de": "seller",
            "aupres du": "seller", "de": "seller", "du": "seller", "des": "seller", "d'": "seller", "from": "seller"},
    "deposit": {"a": "received_on_deposit", "au": "received_on_deposit", "aux": "received_on_deposit", "chez": "received_on_deposit",
                "dans": "received_on_deposit", "with": "received_on_deposit", "at": "received_on_deposit", "in": "received_on_deposit",
                "to": "received_on_deposit", "par": "deposited", "by": "deposited", "de": "unstated", "du": "unstated", "des": "unstated",
                "d'": "unstated", "of": "unstated", "from": "unstated"},      # « déposé par X »: X placed it - the brief's cue « déposé » (22 Oct)
    "entrust": {"a": "received_on_deposit", "au": "received_on_deposit", "aux": "received_on_deposit", "chez": "received_on_deposit",
                "dans": "received_on_deposit", "with": "received_on_deposit", "at": "received_on_deposit", "in": "received_on_deposit",
                "to": "received_on_deposit", "par": "unstated", "by": "unstated", "de": "unstated", "du": "unstated", "des": "unstated",
                "d'": "unstated", "of": "unstated", "from": "unstated"},
    "allocate": {"a": "mnr@institution", "au": "mnr@institution", "aux": "mnr@institution", "to": "mnr@institution",
                 "par": "unstated", "by": "unstated"},
    "recover": {"par": "recovery", "by": "recovery", "vers": "recovery", "to": "recovery"},
    "place": {"de": "location", "du": "location", "des": "location", "d'": "location", "of": "location"},
    "arrive": {"a": "location", "au": "location", "aux": "location", "chez": "location", "dans": "location", "at": "location", "in": "location"},
    "restitute": {"a": "received_back", "au": "received_back", "aux": "received_back", "to": "received_back", "par": "returned",
                  "by": "returned"},
    # v1.2 line kept: "restitute": {"a": "restitution", "au": "restitution", "aux": "restitution", "to": "restitution", "par": "unstated", "by": "unstated"},
    "seize": {"par": "seizure", "by": "seizure", "chez": "unstated", "a": "unstated", "au": "unstated", "aux": "unstated", "from": "unstated",
              "de": "unstated", "du": "unstated", "des": "unstated"},
    "gift": {p: "gift" for p in ("a", "au", "aux", "par", "de", "du", "des", "d'", "to", "by", "of", "from")},
    "bequest": {p: "bequest" for p in ("a", "au", "aux", "par", "de", "du", "des", "d'", "to", "by", "of", "from")},
    "inherit": {p: "inheritance" for p in ("a", "au", "aux", "par", "de", "du", "des", "d'", "to", "by", "of", "from")},
    "commission": {p: "commission" for p in ("par", "de", "du", "des", "d'", "by", "of", "for", "pour")},
    "make": {"par": "maker", "by": "maker"},
    "studio": {"de": "maker", "du": "maker", "d'": "maker", "of": "maker"},
    "own": {p: "owner@2" for p in ("a", "au", "aux", "de", "du", "des", "d'", "par", "to", "of", "by")},
    "sale": {"de": "seller", "du": "seller", "des": "seller", "d'": "seller", "of": "seller"},
}
CUE_REACH = 160                      # characters before the preposition in which the cue word is looked for (inside the clause)


def _clauses(text: str) -> list[tuple[int, int]]:
    """The quote's clauses as (start, end): split at ';' and at '. ' before a capital, not after an initial or a short abbreviation
    (« Me A. Bellier », « pl. XIX »), nor inside a number (« 140.000 F »)."""
    cuts = [0]
    for m in re.finditer(r";|\.(?=\s+[A-ZÀ-ÖØ-Þ])", text):
        if m.group() == ".":
            word = re.search(r"(\S+)$", text[:m.start()])
            if word and (len(word.group(1)) <= 3 or word.group(1)[-1:].isdigit() and len(word.group(1)) < 4):
                continue
        cuts.append(m.end())
    cuts.append(len(text))
    return [(a, b) for a, b in zip(cuts, cuts[1:]) if b > a]


def _cue_at(q: str, orig: str, h_at: int, h_len: int, clause_start: int) -> tuple[str | None, int, str]:
    """The cue for one place the holder is named: (role or 'unstated' or None, tier, the cue's words as the quote writes them).
    q is plain(); orig is the quote whitespace-normalised, the same length (the words are cut from it)."""
    pre = q[clause_start:h_at]
    post = q[h_at + h_len: h_at + h_len + 40]
    m = PREP_RE.search(pre)
    title = None
    if m:
        prep = re.sub(r"\s+", " ", m.group("prep")); title = m.group("title")
        head = pre[:m.start("prep")]
        off = clause_start + max(0, len(head) - CUE_REACH)
        cue = None
        for c in CUE_RE.finditer(head[-CUE_REACH:]):
            cue = c                                            # the last cue word before the preposition
        if cue is None and prep in ("chez", "aupres de", "aupres du"):
            p0, p1 = clause_start + m.start("prep"), clause_start + m.end("prep")
            return ("dealer", 1, orig[p0:p1] + " " + title) if title in DEALER_TITLES else ("location", 1, orig[p0:p1])
        if cue is not None:
            fam = cue.lastgroup
            role = PREP_ROLE.get(fam, {}).get(prep)
            if role:
                c0, c1 = off + cue.start(), off + cue.end()
                p0, p1 = clause_start + m.start("prep"), clause_start + m.end("prep")
                words = orig[c0:c1] + (" " if not q[c1:p0].strip() else " … ") + orig[p0:p1]
                if role == "mnr@institution":                  # « attribué au musée … par l'Office des biens et intérêts privés »
                    if INSTITUTION.search(q[h_at:h_at + h_len]):
                        return ("mnr_attribution", 1, words) if MNR_CONTEXT.search(q) else ("unstated", 1, words)
                    return None, 9, ""                         # « attribué à X »: an attribution of authorship, not a holding
                if role == "owner@2":
                    return "owner", 2, words
                return role, 1, words
    else:
        last = re.search(r"(\S+)\s*$", pre)
        if last and CUE_RE.fullmatch(last.group(1)):
            fam = CUE_RE.fullmatch(last.group(1)).lastgroup
            w = orig[clause_start + last.start(1):clause_start + last.end(1)]
            if fam == "sale":
                return "seller", 1, w                          # « la vente Fénéon »: Fénéon's sale - Fénéon sold
            if fam == "own":
                return "owner", 2, w                           # « collection Rosenval »
            if fam == "studio":
                return "maker", 1, w
    p = re.match(r"\s*(?:\([^)]{0,60}\)\s*)?(?:,[^,;.]{0,60},\s*)?(?:le|la|les|l'|it)?\s*(?P<v>revend|vend|cede|sold|resold|achete|acquiert|"
                 r"rachete|bought|acquired|purchased|legue|bequeathed|donne|offre|gave|depose|confie|remet|deposited|lent|restitue)\b", post)
    if p:
        v = p.group("v")
        a0 = h_at + h_len + p.start("v")
        word = orig[a0:a0 + len(v)]
        return ({"revend": "seller", "vend": "seller", "cede": "seller", "sold": "seller", "resold": "seller", "achete": "buyer",
                 "acquiert": "buyer", "rachete": "buyer", "bought": "buyer", "acquired": "buyer", "purchased": "buyer", "legue": "bequest",
                 "bequeathed": "bequest", "donne": "gift", "offre": "gift", "gave": "gift", "depose": "deposited", "deposited": "deposited",
                 "restitue": "returned"}.get(v, "unstated"), 1, word)      # v1.2.2 (52e): « Y le dépose » Y deposited, « X le restitue » X returned
    if title in DEALER_TITLES:
        return "dealer", 2, title
    return None, 9, ""


def quote_role(holder, quote, date=None, field=None) -> tuple[str | None, str | None]:
    """Rule 2: the holder's role as the quote's own words say it - (role, the cue) - or (None, why) when the quote does not say it."""
    h, q = plain(holder), plain(quote)
    if not h or h not in q:
        return None, None
    for role, rx in HOLDER_TIER0:                              # the holder itself: a recovery body, a seizing office, a sale room
        if rx.search(h):
            return role, "the holder: " + {"recovery": "a recovery body", "seizure": "a seizing office", "sale": "a sale room"}[role]
    text = ws(quote).replace("\u2019", "'").replace("\u02bc", "'")
    same_len = len(text) == len(q)
    orig = text if same_len else q                             # the cue's words as written (plain only where folding changed a length)
    clauses = _clauses(text) if same_len else [(0, len(q))]
    at = [m.start() for m in re.finditer(re.escape(h), q)]
    scope = at
    d = plain(date) if date else ""
    if d and d in q:                                          # the holder's places inside the clause that holds the link's date
        di = q.index(d)
        same = [a for a in at if any(s <= a < e and s <= di < e for s, e in clauses)]
        scope = same or at
    found = []
    for a in scope:
        cs = max([s for s, e in clauses if s <= a] or [0])
        found.append(_cue_at(q, orig, a, len(h), cs))
    for role, rx in HOLDER_TIER2:
        if rx.search(h):
            found.append((role, 2, "the holder: " + ("a collection" if role == "owner" else "a dealer")))
    if field == "former_owners":
        found.append(("owner", 3, "the field: former owners"))
    tiers = sorted({t for r, t, _ in found if r})
    if not tiers:
        return None, None
    top = [(r, w) for r, t, w in found if r and t == tiers[0]]
    roles = {r for r, _ in top}
    if len(roles) > 1:
        return None, "cues disagree: " + "; ".join(sorted({w for _, w in top}))
    role = roles.pop()
    return (None if role == "unstated" else role), top[0][1]


def check_link_role(link: dict, field=None) -> dict:
    """Rule 2 on one kept link: the role becomes the quote's (kept or corrected), or None - « role not stated in the quote ». The
    reader's proposal stays beside it (role_model), with the cue that decided (role_cue). Never a role the quote does not support."""
    proposed = link.get("role")
    role, cue = quote_role(link.get("holder"), link.get("quote"), link.get("date"), field)
    link["role_model"] = proposed
    link["role_cue"] = cue
    link["role"] = role
    link["dealer_named"] = role == "dealer" or dealer_named(link.get("holder"), link.get("quote"))
    link["role_check"] = "not_stated" if role is None else ("kept" if role == proposed else "corrected")
    return link


def dealer_named(holder, quote) -> bool:
    """The quote names this holder as a dealer (« au marchand Aloys Miedl », « galerie Dumont »): the written form puts it in
    parentheses, as the profession's form does for dealers, whatever its part in the sale (52c)."""
    h, q = plain(holder), plain(quote)
    return bool(h) and (re.search(r"\b(?:" + "|".join(DEALER_TITLES) + r"|galerie|gallery)\s+(?:d'art\s+)?" + re.escape(h), q) is not None
                        or HOLDER_TIER2[1][1].search(h) is not None)


def roles_summary(links: list) -> dict:
    """The ROLES line: the links checked, the roles set to what the quote says (corrected), the roles not stated in the quote."""
    checked = [m for m in links if m.get("role_check")]
    return {"checked": len(checked), "corrected": sum(1 for m in checked if m["role_check"] == "corrected"),
            "not_stated": sum(1 for m in checked if m["role_check"] == "not_stated"),
            "kept": sum(1 for m in checked if m["role_check"] == "kept")}


def keep_names(raw_groups, texts: dict, acc: dict) -> list[dict]:
    """Name variants through rule 1: each variant's quote in its text and its name in the quote; a proposal needs two distinct names."""
    out = []
    for g in raw_groups if isinstance(raw_groups, list) else []:
        if not isinstance(g, dict):
            continue
        kept = []
        for v in g.get("variants") or []:
            if not isinstance(v, dict):
                _count(acc, "name variant not in its source"); continue
            t = texts.get(str(v.get("source") or "").strip())
            name, quote = ws(v.get("name")), ws(v.get("quote"))
            if t is None or not name or not quote or quote not in ws(t["text"]) or fold(name) not in fold(quote):
                _count(acc, "name variant not in its source"); continue
            kept.append({"name": name, "quote": quote, "source": dict(t["cite"]), "text_id": str(v.get("source")).strip()})
        if len({fold(v["name"]) for v in kept}) >= 2:
            out.append({"variants": kept, "why": ws(g.get("why"))[:300], "confirmed": False})
    return out


def keep_origin(raw, texts: dict, acc: dict) -> dict | None:
    """v1.1 (52b): the origin through rule 1 - the quote in its text, the holder in the quote, the date and any place or how in it too;
    a kind from ORIGIN_KINDS. None when none was proposed; a proposal that fails is dropped and counted."""
    if raw in (None, "", {}, []):
        return None
    if not isinstance(raw, dict):
        _count(acc, "origin not in its source"); return None
    kind = str(raw.get("kind") or "").strip().lower()
    t = texts.get(str(raw.get("source") or "").strip())
    quote, holder, date = ws(raw.get("quote")), ws(raw.get("holder")), ws(raw.get("date"))
    if kind not in ORIGIN_KINDS or t is None or not quote or quote not in ws(t["text"]) or not holder or fold(holder) not in fold(quote) \
            or (date and fold(date) not in fold(quote)):
        _count(acc, "origin not in its source"); return None
    ys = T.years_in(date) if date else []
    o = {"documented": True, "kind": kind, "holder": holder, "place": None, "date": date or None, "years": ys, "from": ys[0] if ys else None,
         "to": ys[-1] if ys else None, "how": None, "quote": quote, "source": dict(t["cite"]), "text_id": str(raw.get("source")).strip(),
         "found_in": t.get("found_in", "record"), "lead": t.get("lead")}
    for k in ("place", "how"):
        v = ws(raw.get(k))
        if v:
            if fold(v) in fold(quote):
                o[k] = v
            else:
                _count(acc, f"{k} not in the quote")
    return o


def keep_suggestions(raw, targets: dict, got: dict, acc: dict) -> None:
    """Suggestions: a known gap or flag, a kind from SOURCE_KINDS, at most SUGGESTIONS_MAX each (the first ones), no repeat."""
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict):
            acc["suggestions_dropped"] += 1; continue
        tid, kind = str(s.get("for") or "").strip(), str(s.get("kind") or "").strip()
        search = ws(s.get("search_for"))[:200]
        lst = got.setdefault(tid, [])
        if tid not in targets or kind not in SOURCE_KINDS or not search or len(lst) >= SUGGESTIONS_MAX \
                or any(x["kind"] == kind and fold(x["search_for"]) == fold(search) for x in lst):
            acc["suggestions_dropped"] += 1; continue
        lst.append({"for": tid, "target": dict(targets[tid]), "kind": kind, "search_for": search,
                    "why": {"en": ws(s.get("why_en"))[:300], "fr": ws(s.get("why_fr"))[:300]}, "suggestion": True})


def parse_json(text) -> dict:
    """The model's answer -> the object asked for. A stray sentence or a code fence around it is tolerated; anything else is NotJSON."""
    s = str(text or "").strip()
    m = re.search(r"\{.*\}", s, re.S)
    try:
        doc = json.loads(m.group(0) if m else s)
    except (TypeError, ValueError) as ex:
        raise NotJSON(f"not JSON ({s[:60]!r})") from ex
    if not isinstance(doc, dict) or not any(k in doc for k in ("links", "names", "suggestions")):
        raise NotJSON("not the object asked for (no links, names or suggestions)")
    return doc


# ----------------------------------------------------------------------------- what the model reads
def texts_for(notice: dict, payload: dict, fetched: list) -> tuple[dict, set]:
    """The texts Trace gathered, each with an id (S1, S2 ...), its citation (the same shape as v0.4's link sources) and a line
    saying where it comes from. Returns (texts, the (source, ref) of every record already read)."""
    texts, keys = {}, set()
    own = {"kind": "museum_record", "ref": notice.get("ref") or notice.get("inventory")}

    def add(text, cite, what):
        t = str(text or "").strip()
        if t:
            texts[f"S{len(texts) + 1}"] = {"text": t, "cite": cite, "what": what, "found_in": "record", "lead": None}
    for field in OWN_FIELDS:
        add(notice.get(field), dict(own, field=field), f"the museum's own record, field {field}")
    nm = payload.get("national_match") or {}
    others = {str(x.get("ref")): x for x in payload.get("source_matches") or []}
    for cand, got in fetched or []:
        rec, cite = got.get("record") or {}, got.get("citation") or {}
        src, ref = str(cand.get("source") or "joconde"), str(got.get("ref") or cand.get("ref"))
        o = others.get(ref)
        if o is not None and str(o.get("source")) == src:
            c = {"kind": "external_source", "source": cite.get("source") or src, "label": cite.get("label") or o.get("label") or got.get("holder"),
                 "trial": bool(cite.get("trial")), "ref": cite.get("ref") or got.get("ref"), "url": cite.get("url"), "holder": got.get("holder"),
                 "licence": cite.get("licence")}
            what = f"{c['label'] or src}, record {c['ref']}" + (" (a source on trial)" if c["trial"] else "")
        elif nm and str(nm.get("ref")) == ref:
            c = {"kind": "national_catalogue", "ref": cite.get("ref") or got.get("ref"), "url": cite.get("url"), "holder": got.get("holder"),
                 "licence": cite.get("licence")}
            what = f"the national catalogue, record {c['ref']}"
        else:
            continue
        keys.add((src, ref))
        for field in RECORD_FIELDS:
            add(rec.get(field), dict(c, field=field), f"{what}, field {field}")
    return texts, keys


def targets_for(gaps: list, watch: list) -> dict:
    t = {}
    for i, g in enumerate(gaps or [], 1):
        t[f"G{i}"] = {"type": "gap", "from": g.get("from"), "to": g.get("to"), "touches_1933_1945": bool(g.get("touches_1933_1945")),
                      "note": g.get("note")}
    for i, w in enumerate(watch or [], 1):
        t[f"W{i}"] = {"type": "flag", "term": w}
    return t


def message_for(notice: dict, texts: dict, ids: list, targets: dict, round_no: int, searched: list) -> str:
    obj = {"ref": notice.get("ref"), "title": notice.get("title"), "maker": notice.get("author"), "date": notice.get("date"),
           "inventory": notice.get("inventory")}
    doc = {"round": round_no, "object": obj,
           "texts": [{"id": i, "from": texts[i]["what"], "text": texts[i]["text"][:TEXT_MAX_CHARS]} for i in ids],
           "gaps": [{"id": k, "from": v["from"], "to": v["to"], "touches_1933_1945": v["touches_1933_1945"]} for k, v in targets.items() if v["type"] == "gap"],
           "flags": [{"id": k, "flag": v["term"]} for k, v in targets.items() if v["type"] == "flag"],
           "already_searched": list(searched)}
    head = ("Read these texts and answer with the JSON object your instructions describe." if round_no == 0 else
            f"Round {round_no}: these texts were found by following leads. Read them the same way and answer with the same JSON "
            "object; the earlier texts are not repeated.")
    return head + "\n\n" + json.dumps(doc, ensure_ascii=False, indent=1)


# ----------------------------------------------------------------------------- one object's model part
class Research:
    """The texts, the searches and the log of one object's run - shared by the code's leads and the model's tools."""

    def __init__(self, notice, texts, read_keys, consult, best_match, fetch, deadline, clock, cancel):
        self.notice, self.texts, self.read_keys = notice, texts, read_keys
        self.consult, self.best_match, self.fetch = consult, best_match, fetch
        self.deadline, self.clock, self.cancel = deadline, clock, cancel
        self.title = str(notice.get("title") or "").strip()
        self.author = str(notice.get("author") or "").strip()
        self.searched: dict = {}          # fold(name) -> the log entry
        self.leads: list = []             # the search log, in order
        self.found: dict = {}             # (source, ref) -> the candidate that is this object
        self.found_by: dict = {}          # (source, ref) -> the name that found it
        self.deferred: list = []          # built-in sources that did not answer during a lead search
        self.unread: list = []            # text ids found by the code's searches, not read yet
        self.round = 0

    def left(self) -> float:
        return self.deadline - self.clock()

    def check(self) -> None:
        if self.cancel.get("on"):
            raise Cancelled("the time budget ran out")

    def search(self, name: str, by: str) -> dict | None:
        """One lead: the name with the title (or the maker) in every enabled source. Logged; the same name is never searched twice."""
        key = fold(name)
        if not key:
            return None
        if key in self.searched:
            return self.searched[key]
        if len(self.searched) >= LEADS_MAX:
            return None
        self.check()
        query = ws(f"{name} {self.title or self.author.split('(')[0]}")
        entry = {"round": self.round, "name": ws(name), "query": query, "by": by, "status": "time", "consulted": [], "found": []}
        self.searched[key] = entry
        self.leads.append(entry)
        if self.left() < LEAD_MIN_S:
            return entry                                     # not searched: the time budget ran out (said on the page)
        try:
            res = self.consult(query, title=None)
        except TypeError:
            res = self.consult(query)
        consulted = list((res or {}).get("consulted") or [])
        cands = list((res or {}).get("candidates") or [])
        entry["consulted"] = [{"source": c.get("source"), "label": c.get("label"), "status": c.get("status"), "n": c.get("n", 0),
                               "trial": bool(c.get("trial")), "stored": bool(c.get("stored"))} for c in consulted]
        stored = {c.get("source") for c in consulted if c.get("stored")}
        for src in dict.fromkeys(str(c.get("source") or "joconde") for c in cands):
            cs = [c for c in cands if str(c.get("source") or "joconde") == src]
            try:
                m = self.best_match(self.title, self.author or None, cs, record=self.notice) if self.title else None
            except TypeError:
                m = self.best_match(self.title, self.author or None, cs) if self.title else None
            if m and src in stored and not T.years_agree(self.notice, m):
                m = None                                     # another cast, print or copy: a different object (v0.3's rule)
            if not m:
                continue
            k = (src, str(m.get("ref")))
            self.found.setdefault(k, dict(m, stored=src in stored))
            self.found_by.setdefault(k, entry["name"])
            entry["found"].append({"source": src, "ref": k[1], "title": m.get("title"), "url": m.get("url"),
                                   "label": next((c.get("label") for c in consulted if c.get("source") == src), None) or src,
                                   "already_read": k in self.read_keys, "links": 0})
        down = [c for c in consulted if not c.get("stored") and c.get("status") == "unavailable"]
        if down:
            self.deferred += [dict(c, lead=entry["name"]) for c in down]
        quiet = [c for c in consulted if c.get("stored") and c.get("status") in ("unavailable", "skipped")]
        entry["status"] = ("deferred" if down else "found" if any(not f["already_read"] for f in entry["found"]) else
                           "known" if entry["found"] else "partial" if quiet else "nothing")
        return entry

    def read(self, src: str, ref: str) -> list[str]:
        """A record a search marked as this object -> its provenance texts, each with a new id (S...). Read once."""
        k = (str(src), str(ref))
        m = self.found.get(k)
        if m is None or k in self.read_keys or not self.fetch:
            return []
        self.check()
        try:
            got = self.fetch(m)
        except Exception as ex:                              # a source that does not answer is a deferral (built-in) or a note (added)
            if not m.get("stored"):
                self.deferred.append({"source": k[0], "status": "unavailable", "error": type(ex).__name__, "lead": self.found_by.get(k)})
            self._mark(k, status="unavailable")
            return []
        self.read_keys.add(k)
        if not got or not got.get("record"):
            return []
        rec, cite = got.get("record") or {}, got.get("citation") or {}
        if m.get("stored"):
            c = {"kind": "external_source", "source": cite.get("source") or k[0], "label": cite.get("label") or got.get("holder"),
                 "trial": bool(cite.get("trial")), "ref": cite.get("ref") or got.get("ref") or k[1], "url": cite.get("url"),
                 "holder": got.get("holder"), "licence": cite.get("licence")}
        else:
            c = {"kind": "national_catalogue", "ref": cite.get("ref") or got.get("ref") or k[1], "url": cite.get("url"),
                 "holder": got.get("holder"), "licence": cite.get("licence")}
        lead = self.found_by.get(k)
        ids = []
        for field in RECORD_FIELDS:
            t = str(rec.get(field) or "").strip()
            if t:
                sid = f"S{len(self.texts) + 1}"
                self.texts[sid] = {"text": t, "cite": dict(c, field=field), "found_in": "lead", "lead": lead,
                                   "what": f"found by following the lead « {lead} »: {c.get('label') or k[0]}, record {c['ref']}, field {field}"}
                ids.append(sid)
        self._mark(k, status="read", ids=ids)
        return ids

    def _mark(self, k, status, ids=()):
        for e in self.leads:
            for f in e["found"]:
                if (f["source"], f["ref"]) == k:
                    f["read"] = status
                    f["text_ids"] = list(ids)

    def tools(self) -> dict:
        """The model's two tools for this object (Agent Framework function tools on the gateway route): they run here, under the
        same limits as the code's own leads, and every call is in the search log ("by the model")."""
        box = self

        def search_sources(name: str, title_or_maker: str = "") -> dict:
            if len(box.searched) >= LEADS_MAX and fold(name) not in box.searched:
                return {"error": f"the search limit for this object ({LEADS_MAX} names) is reached"}
            e = box.search(name, "model")
            if e is None:
                return {"error": "no name given"}
            return {"query": e["query"], "status": e["status"], "sources": [{"source": c["source"], "status": c["status"]} for c in e["consulted"]],
                    "records_of_this_object": [{"source": f["source"], "ref": f["ref"], "title": f.get("title")} for f in e["found"]]}

        def read_record(source: str, ref: str) -> dict:
            ids = box.read(source, ref)
            if not ids:
                return {"error": "nothing to read: not a record of this object that search_sources found, or already read"}
            return {"texts": [{"id": i, "from": box.texts[i]["what"], "text": box.texts[i]["text"][:TEXT_MAX_CHARS]} for i in ids]}
        search_sources.__doc__, read_record.__doc__ = TOOL_DOCS["search_sources"], TOOL_DOCS["read_record"]
        return {"search_sources": search_sources, "read_record": read_record}


def lead_names(links: list, gaps: list, exclude) -> list[str]:
    """The owners, dealers and sales to search, the most useful first: those dated in 1933-1945, then those at the edge of a gap,
    then the others in date order. A name already searched is never searched again."""
    rows = []
    for i, m in enumerate(links):
        key = fold(m.get("holder"))
        if (m.get("role") not in LEAD_ROLES and m.get("role_model") not in LEAD_ROLES) or not key or key in exclude:   # v1.2: or as read
            continue
        ys = [y for y in (m.get("from"), m.get("to")) if y]
        pri = 0
        if any(T.WINDOW[0] <= y <= T.WINDOW[1] for y in ys):
            pri -= 2
        if any(y in (g.get("from"), g.get("to")) for g in gaps or [] for y in ys):
            pri -= 1
        rows.append((pri, ys[0] if ys else 9999, i, m["holder"], key))
    out, seen = [], set()
    for _, _, _, name, key in sorted(rows):
        if key not in seen:
            seen.add(key); out.append(name)
    return out


def _read(R: Research, reader, acc: dict, ids: list, targets: dict) -> dict:
    """One reading call (the route the reader picks) -> the parsed answer; one retry when the answer is not JSON and time allows."""
    R.check()
    msg = message_for(R.notice, R.texts, ids, targets, R.round, [e["name"] for e in R.leads])
    text, usage, route, runtime = reader(msg, R.tools())
    _usage(acc, usage, route, runtime)
    try:
        return parse_json(text)
    except NotJSON:
        if R.left() < READ_MIN_S:
            raise
        R.check()
        text, usage, route, runtime = reader("Your answer was not the JSON object asked for. Send ONLY that JSON object, nothing else.\n\n" + msg, R.tools())
        _usage(acc, usage, route, runtime)
        return parse_json(text)


def _usage(acc: dict, usage, route: str, runtime: str) -> None:
    acc["calls"] += 1
    acc["routes"].append(route)
    acc["runtimes"].append(runtime)
    for k in ("input_tokens", "output_tokens"):
        v = (usage or {}).get(k)
        if isinstance(v, int):
            acc["usage"][k] = (acc["usage"][k] or 0) + v


def _keep(R: Research, acc: dict, data: dict, targets: dict) -> list[dict]:
    seen = {(m["text_id"], fold(m["quote"]), fold(m["holder"])) for m in acc["links"]}
    new = []
    for raw in data.get("links") if isinstance(data.get("links"), list) else []:
        link = keep_link(raw, R.texts, acc)
        if link is None:
            continue
        k = (link["text_id"], fold(link["quote"]), fold(link["holder"]))
        if k in seen:
            continue
        seen.add(k)
        link["round"] = R.round
        acc["links"].append(link); new.append(link)
    acc["names"] += keep_names(data.get("names"), R.texts, acc)
    keep_suggestions(data.get("suggestions"), targets, acc["suggestions"], acc)
    o = keep_origin(data.get("origin"), R.texts, acc)                  # v1.1 (52b): the first origin that passes rule 1 stands
    if o is not None and acc.get("origin") is None:
        o["round"] = R.round
        acc["origin"] = o
    return new


def model_part(notice, payload, fetched, consult, best_match, fetch, reader, deadline, clock, cancel) -> dict:
    """The whole model part for one object (runs in the worker thread). Raises on any model error, refusal or unreadable answer."""
    texts, read_keys = texts_for(notice, payload, fetched)
    targets = targets_for(payload.get("gaps"), payload.get("watch"))
    R = Research(notice, texts, read_keys, consult, best_match, fetch, deadline, clock, cancel)
    acc = {"links": [], "names": [], "suggestions": {}, "dropped": 0, "dropped_why": {}, "suggestions_dropped": 0, "calls": 0,
           "holder_article_dropped": 0,                                    # v1.2.1 (52d): holders kept without a leading article
           "routes": [], "runtimes": [], "usage": {"input_tokens": None, "output_tokens": None}, "R": R, "targets": targets,
           "unread_at_end": [], "origin": None}
    if reader is None:
        reader = ModelReader()
    new = _keep(R, acc, _read(R, reader, acc, list(texts), targets), targets) if texts else []
    for r in range(1, ROUNDS_MAX + 1):
        R.round = r
        for k in [k for k in R.found if k not in R.read_keys]:          # a record the model's own search found and did not read
            R.unread += R.read(*k)
        names = lead_names(new, payload.get("gaps"), set(R.searched))
        for name in names[:max(0, LEADS_MAX - len(R.searched))]:
            e = R.search(name, "code")
            for f in (e or {}).get("found") or []:
                R.unread += R.read(f["source"], f["ref"])
        if not R.unread:
            break
        if R.left() < READ_MIN_S:
            acc["unread_at_end"] = list(R.unread)                      # found, not read: the time budget ran out (said on the page)
            break
        ids, R.unread = R.unread, []
        new = _keep(R, acc, _read(R, reader, acc, ids, targets), targets)
    return acc


# ----------------------------------------------------------------------------- the routes
class ModelReader:
    """The model, by the first route that answers: the gateway (APIM_GATEWAY_URL, the staff key) -> direct by identity, only as its
    fallback. v1.1 (52b): no Foundry agent (Alex, 21 Oct 13:23). Unit 57 (production): with TRACE_AGENT_NAME set, the registered agent
    first (trace_agent.py), then the gateway, then direct; unset - the demo - exactly 52b's routes. A route that failed once is not tried
    again for the same object."""

    def __init__(self):
        self.routes = []
        agent = os.environ.get("TRACE_AGENT_NAME", "").strip()           # unit 57: read here, so an unset name never loads trace_agent
        if agent:
            self.routes.append(("foundry-agent", f"foundry-agent:{agent}"))
        gw = bool(os.environ.get("APIM_GATEWAY_URL", "").strip())
        self.routes.append(("gateway" if gw else "direct", f"model:{DEPLOYMENT}"))
        if gw:
            self.routes.append(("direct", f"model:{DEPLOYMENT}"))
        self.failed: list = []

    def __call__(self, message: str, tools: dict):
        last = None
        live = [r for r in self.routes if r[0] not in [f[0] for f in self.failed]]
        for i, (route, runtime) in enumerate(live):
            try:
                text, usage = call_route(route, message, tools)
                return text, usage, route, runtime
            except Cancelled:
                raise
            except Exception as ex:
                last = ex
                self.failed.append((route, f"{type(ex).__name__}: {str(ex)[:200]}"))
                if i < len(live) - 1:
                    print(f"  Trace: {route} failed ({type(ex).__name__}: {str(ex)[:200]}) - trying {live[i + 1][0]}", flush=True)
        raise last if last else RuntimeError("no route to the model")


def call_route(route: str, message: str, tools: dict):
    """One call by one route (the agent, the gateway or direct) -> (text, usage). The tests replace it; nothing else calls the network."""
    if route == "foundry-agent":                                         # unit 57: the registered agent; its two tools run here
        import trace_agent
        run = trace_agent.HostedRun(tools)
        return run.run_sync(message), dict(run.usage)
    agent = build_agent(use_gateway=(route == "gateway"), tools=list((tools or {}).values()))
    ids = _telemetry.current() if _telemetry is not None else None       # unit 24d: the run's span, read on this thread (the worker's)
    result = asyncio.run(_run(agent, message, reasoning_effort(), ids, _model_url(route == "gateway")))
    return (getattr(result, "text", None) or str(result)), usage_of(result)


def build_agent(use_gateway: bool = True, tools: list | None = None):
    """The Agent Framework agent with Trace's instructions - the same client and credential rules as Folio's build_agent (through the
    gateway with the staff key when APIM_GATEWAY_URL is set; direct by identity otherwise)."""
    from azure.identity import DefaultAzureCredential
    gateway = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/") if use_gateway else ""
    if use_gateway and not gateway:
        raise RuntimeError("APIM_GATEWAY_URL is not set")
    key = os.environ.get("APIM_SUBSCRIPTION_KEY", "") if use_gateway else ""
    endpoint = f"{gateway}/models" if gateway else AOAI_ENDPOINT
    if gateway and os.environ.get("APIM_MODELS_URL", "").strip():         # unit 57: the project's AI Gateway URL, taken whole (production)
        endpoint = os.environ["APIM_MODELS_URL"].strip().rstrip("/")
    try:
        from agent_framework import Agent
        from agent_framework.openai import OpenAIChatCompletionClient
        kwargs = {"model": DEPLOYMENT, "azure_endpoint": endpoint}
        if gateway and key:
            kwargs["api_key"] = key                       # the gateway authenticates the staff key; no identity token on this hop
        else:
            kwargs["credential"] = DefaultAzureCredential(process_timeout=90)
        client = OpenAIChatCompletionClient(**kwargs)
        if tools:
            try:
                return Agent(client=client, name="Trace", instructions=INSTRUCTIONS, tools=tools)
            except TypeError:
                print("  Trace: this agent_framework build did not accept tools= - the code follows the leads alone", flush=True)
        return Agent(client=client, name="Trace", instructions=INSTRUCTIONS)
    except ImportError:
        from agent_framework.azure import AzureOpenAIChatClient
        if gateway and key:
            client = AzureOpenAIChatClient(api_key=key, endpoint=endpoint, deployment_name=DEPLOYMENT)
        else:
            client = AzureOpenAIChatClient(credential=DefaultAzureCredential(process_timeout=90), endpoint=endpoint, deployment_name=DEPLOYMENT)
        return client.create_agent(name="Trace", instructions=INSTRUCTIONS)


# ---- BEGIN unit 24d (22 Oct 2026): the run's span carried into the model call (tracker F-14, once TRACE_MODEL is on) ----
import contextlib  # noqa: E402

try:                                                                     # app telemetry v1.2.2 - the image carries it beside this file
    import app_telemetry as _telemetry  # noqa: E402
except Exception:                                                        # without it (a tool, a test): exactly as before
    _telemetry = None


def _model_url(use_gateway: bool) -> str:
    """Unit 24d: the address build_agent gives the model client - the per-request header goes to the gateway's hosts only."""
    gateway = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/") if use_gateway else ""
    if gateway and os.environ.get("APIM_MODELS_URL", "").strip():
        return os.environ["APIM_MODELS_URL"].strip().rstrip("/")
    return f"{gateway}/models" if gateway else AOAI_ENDPOINT


_per_request = {}                                                        # set once the framework refused the header as a run option


async def _run(agent, message, effort, ids=None, url=None):
    """One framework run. Unit 24d: inside the run's span - `ids`, read on the calling thread and set here, in the coroutine that
    calls the model - with the header hook on the model client's own HTTP client (app telemetry v1.2.2) and the header given per
    request as well, in the run options (openai's extra_headers), so a request sent from a task the framework owns carries it too.
    A build that refuses it (TypeError, or an error naming extra_headers) runs as before, and it is not given again in this
    process. Telemetry off: exactly as before."""
    with (_telemetry.within(ids) if _telemetry is not None else contextlib.nullcontext()):
        headers = {}
        if _telemetry is not None:
            try:
                headers = _telemetry.prepare_model_call(agent, url, ids)[1]
            except Exception:                                            # never an error in the run's path
                headers = {}
        if headers and not _per_request:
            try:
                return await agent.run(message, options={**({"reasoning_effort": effort} if effort else {}), "extra_headers": headers})
            except TypeError:
                _per_request["refused"] = "TypeError"
            except Exception as ex:
                if "extra_headers" not in str(ex):
                    raise
                _per_request["refused"] = type(ex).__name__
        if not effort:                                                   # as before (v1.2.1)
            return await agent.run(message)
        for kw in ({"options": {"reasoning_effort": effort}}, {"additional_properties": {"reasoning_effort": effort}}):
            try:
                return await agent.run(message, **kw)
            except TypeError:
                continue
        return await agent.run(message)
# END ----


def usage_of(result) -> dict:
    """The tokens of one framework run, when the build reports them (usage_details); None when it does not - never guessed."""
    u = getattr(result, "usage_details", None) or getattr(result, "usage", None)
    if u is None:
        return {"input_tokens": None, "output_tokens": None}
    get = (lambda k: u.get(k)) if isinstance(u, dict) else (lambda k: getattr(u, k, None))
    tin = next((v for v in (get("input_token_count"), get("prompt_tokens"), get("input_tokens")) if isinstance(v, int)), None)
    tout = next((v for v in (get("output_token_count"), get("completion_tokens"), get("output_tokens")) if isinstance(v, int)), None)
    return {"input_tokens": tin, "output_tokens": tout}


# ----------------------------------------------------------------------------- the reading, merged - or the fallback
NOTES = {
    "timeout": ("The model's reading did not finish within {b} s: the rules' assessment is written as it is. Try the research again to "
                "read it with the model.",
                "La lecture par le modèle ne s'est pas terminée en {b} s : l'évaluation des règles est écrite telle quelle. Relancer la "
                "recherche pour la faire lire par le modèle."),
    "not_json": ("The model's answer could not be read (it was not the form asked for): the rules' assessment is written as it is.",
                 "La réponse du modèle n'a pas pu être lue (elle n'avait pas la forme demandée) : l'évaluation des règles est écrite telle quelle."),
    "refused": ("The model declined to read these texts: the rules' assessment is written as it is.",
                "Le modèle a refusé de lire ces textes : l'évaluation des règles est écrite telle quelle."),
    "unavailable": ("The model could not be reached from the agent host: the rules' assessment is written as it is.",
                    "Le modèle n'a pas pu être joint depuis l'hôte des assistants : l'évaluation des règles est écrite telle quelle."),
    "error": ("The model did not answer: the rules' assessment is written as it is.",
              "Le modèle n'a pas répondu : l'évaluation des règles est écrite telle quelle."),
}


def classify(ex: BaseException) -> str:
    if isinstance(ex, NotJSON):
        return "not_json"
    text = f"{type(ex).__name__} {ex}".lower()
    if any(w in text for w in ("content_filter", "content filter", "responsibleaipolicyviolation", "content management policy", "jailbreak")):
        return "refused"
    if isinstance(ex, ImportError) or "not installed" in text:
        return "unavailable"
    return "error"


def fallback(payload: dict, code: str, ex: BaseException | None, secs: float, budget: float, tried: list) -> dict:
    """v0.4's assessment as it is, with runtime "rules" and why the model step did not count."""
    en, fr = NOTES[code]
    b = int(budget) if float(budget).is_integer() else budget
    p = dict(payload)
    p.update({"runtime": "rules", "model_status": "fallback", "model_reason": code,
              "model_error": (f"{type(ex).__name__}: {str(ex)[:240]}" if ex is not None else None),
              "model_tried": list(tried), "model_version": None, "model_seconds": secs,
              "model_note": {"en": en.format(b=b), "fr": fr.format(b=b)}})
    note = payload.get("note") or {}
    p["note"] = {"en": (str(note.get("en") or "") + " " + en.format(b=b)).strip(), "fr": (str(note.get("fr") or "") + " " + fr.format(b=b)).strip()}
    return p


def _reads(m: dict, chain: list):
    """Which of v0.4's links a reading clarifies or splits: the same text, the quote inside the passage (or the passage inside the
    quote); else v0.4's own same-passage rule (a national passage v0.4 kept as the museum's). None: a reading of no single link."""
    src = m["source"]
    q = fold(m["quote"]).strip(" .")
    for i, l in enumerate(chain):
        ls = l.get("source") or {}
        if (ls.get("kind"), str(ls.get("ref")), ls.get("field"), ls.get("source")) != (src.get("kind"), str(src.get("ref")), src.get("field"), src.get("source")):
            continue
        t = fold(l.get("text")).strip(" .")
        if t and (q in t or t in q):
            return i
    for i, l in enumerate(chain):
        if T.same_passage(m["quote"], l.get("text") or ""):
            return i
    return None


NB = "\u00a0"
ORIGIN_WORDS = {"maker": ("son auteur", "its maker"), "commission": ("une commande", "a commission"), "first_owner": ("son premier propriétaire", "its first owner")}
FIELD_WORDS = {"history": ("historique", "history"), "former_owners": ("anciens propriétaires", "former owners"), "acquisition": ("acquisition", "acquisition"),
               "inscription": ("inscriptions", "inscriptions")}
STD = {   # v1.1 (52b): the fixed words of the standard written form, French and English (the entries keep their sources' own words)
    "fr": {"origin_none": "Origine non documentée.", "notes": "Notes",
           "key": f"Clé{NB}: du plus ancien au plus récent{NB}; un point-virgule quand la citation de l'entrée nomme le détenteur précédent "
                  f"(la source dit le passage), un point quand le lien n'est pas connu{NB}; marchands et ventes entre parenthèses{NB}; [n]{NB}: la source.",
           "drafted": f"Rédigé par Trace v1.2.2 d'après les sources citées, mot pour mot{NB}; un chercheur le vérifie avant le dossier.",
           "museum": "Notice du musée {ref}, champ «" + NB + "{f}" + NB + "»", "national": "Catalogue national (Joconde), notice {ref}",
           "external": "{label}, notice {ref}", "trial": " — source à l'essai"},
    "en": {"origin_none": "Origin not documented.", "notes": "Notes",
           "key": "Key: earliest first; a semicolon where the entry's quote names the previous holder (the source states the transfer), a full "
                  "stop where the link is not known; dealers and sales in parentheses; [n]: the source.",
           "drafted": "Drafted by Trace v1.2.2 from the quoted sources, word for word; a researcher checks it before the file.",
           "museum": "Museum record {ref}, field “{f}”", "national": "National catalogue (Joconde), record {ref}",
           "external": "{label}, record {ref}", "trial": " — a source on trial"},
}


def ordered_links(links: list) -> list:
    """Earliest first: by the year of the entry's date; an undated entry keeps its place after the entry before it in the reading
    (a text's own order); entries of one year keep the text's order (its « [sic] » dates included)."""
    rows, anchor = [], None
    for i, m in enumerate(links):
        y = m.get("from")
        if y:
            anchor = y
        rows.append((y if y else (anchor if anchor is not None else -10 ** 9), i, m))
    return [m for _, _, m in sorted(rows, key=lambda r: (r[0], r[1]))]


def _note_key(src: dict) -> tuple:
    return (src.get("kind"), str(src.get("ref")), src.get("field"), src.get("source"), src.get("url"))


def _note_text(src: dict, lang: str) -> str:
    w = STD[lang]; li = 0 if lang == "fr" else 1
    kind = src.get("kind")
    if kind == "museum_record":
        t = w["museum"].format(ref=src.get("ref") or "", f=FIELD_WORDS.get(src.get("field"), (src.get("field"),) * 2)[li])
    elif kind == "national_catalogue":
        t = w["national"].format(ref=src.get("ref") or "")
    else:
        t = w["external"].format(label=src.get("label") or src.get("source") or "", ref=src.get("ref") or "")
    if src.get("field") and kind != "museum_record":
        t += (f", champ «{NB}{FIELD_WORDS.get(src['field'], (src['field'],) * 2)[0]}{NB}»" if lang == "fr"
              else f", field “{FIELD_WORDS.get(src['field'], (src['field'],) * 2)[1]}”")
    if src.get("url"):
        t += f", {src['url']}"
    if src.get("trial"):
        t += w["trial"]
    return t + "."


def standard_text(notice: dict, origin: dict | None, links: list) -> dict:
    """v1.1 (52b): the chain in the profession's written form (Trace's design note, section 7). Earliest first, the origin first when a
    text states it; each entry: the holder, place and date as written, then how (its source's words); dealers and sales in
    parentheses; a semicolon only where the entry's quote names the previous holder - the source states that transfer - else a full
    stop (the link is not known: this under-marks a direct transfer rather than claim one); every entry's source as a numbered note.
    Built only from what passed rule 1, so it holds nothing the sources do not say. Returns {fr, en, entries, notes}."""
    entries = []
    if origin and origin.get("documented"):
        entries.append(dict(origin, role=None))
    skip = {(fold(origin.get("holder")), fold(origin.get("quote")))} if origin and origin.get("documented") else set()
    entries += [m for m in ordered_links(links) if (fold(m.get("holder")), fold(m.get("quote"))) not in skip]   # the origin once
    numbers, order = {}, []
    for e in entries:
        k = _note_key(e.get("source") or {})
        if k not in numbers:
            numbers[k] = len(numbers) + 1; order.append(e.get("source") or {})
    out = {"entries": len(entries), "notes": len(order)}
    for lang in ("fr", "en"):
        w = STD[lang]
        title = ws(notice.get("title")); ref = ws(notice.get("inventory") or notice.get("ref"))
        head = "Provenance — " + (title or ref) + (f" ({ref})" if title and ref else "")
        parts = [] if (origin and origin.get("documented")) else [w["origin_none"]]
        body = ""
        for i, e in enumerate(entries):
            name = e["holder"] + (f", {e['place']}" if e.get("place") and fold(e["place"]) not in fold(e["holder"]) else "")
            if e.get("role") in ("dealer", "sale") or e.get("dealer_named"):       # v1.2 (52c): or the quote names a dealer
                name = f"({name})"
            txt = name + (f", {e['date']}" if e.get("date") else "") + (f" — {e['how']}" if e.get("how") else "")
            txt += f" [{numbers[_note_key(e.get('source') or {})]}]"
            if i == 0:
                body = txt
            else:
                body += ((NB + "; " if lang == "fr" else "; ") if fold(entries[i - 1]["holder"]) in fold(e.get("quote")) else ". ") + txt
        if body:
            parts.append(body + ".")
        notes = [w["notes"]] + [f"[{n + 1}] {_note_text(src, lang)}" for n, src in enumerate(order)]
        blocks = [head, " ".join(parts) if parts else w["origin_none"]] + (["\n".join(notes)] if order else []) + [w["key"], w["drafted"]]
        out[lang] = "\n\n".join(blocks)
    return out


def merge(notice: dict, payload: dict, acc: dict, secs: float) -> dict:
    """The model's reading added to v0.4's payload; v0.4's rules run on the merged chain; the grade can only stay or get weaker.
    v1.1 (52b): the origin first - documented when a text states it, else an explicit first gap the rules count like any gap; the
    chain in the profession's written form (standard_text)."""
    R = acc["R"]
    chain = payload.get("chain") or []
    links = acc["links"]
    for m in links:
        m["reads"] = _reads(m, chain) if m["found_in"] == "record" else None
        m["watch"] = T.link_from(m["quote"], m["source"], "probable")["watch"]
        m["grade"] = "probable" if m["found_in"] == "lead" else (chain[m["reads"]]["grade"] if m["reads"] is not None else "probable")
    lead_links = []
    for m in links:
        if m["found_in"] == "lead":                                     # only what a lead brought joins the rules (v0.4 read the rest)
            x = T.link_from(m["quote"], dict(m["source"]), "probable"); x["by"] = "model"
            lead_links.append(x)
    merged_chain, merged_gaps, merged_watch = T.chain_rules(list(chain) + lead_links, notice)
    key = lambda g: (g.get("from"), g.get("to"), g.get("note"))
    old = {key(g) for g in payload.get("gaps") or []}
    gaps = list(payload.get("gaps") or []) + [dict(g, found_with="lead") for g in merged_gaps if key(g) not in old]   # a gap stays a gap
    ext = payload.get("external_status")
    grade_leads = T.grade_of(merged_chain, gaps, ext if not R.deferred else "unavailable")
    origin = acc.get("origin")                                          # v1.1 (52b): the origin, or an explicit first gap
    if origin is None:
        making = next((i for i, g in enumerate(gaps) if g.get("note") == "between the making and the first known owner"), None)
        if making is not None:
            gaps[making] = dict(gaps[making], origin="not documented")   # v0.4's own first gap is the origin's: marked, not doubled
        else:
            dated = [l["from"] for l in merged_chain if l.get("from")]
            start = (T.years_in(str(notice.get("date") or "")) or [None])[0]
            end = min(dated) if dated else None
            years = (end - start) if (start is not None and end is not None and end >= start) else None
            touches = (start if start is not None else -10 ** 9) <= T.WINDOW[1] and (end if end is not None else 10 ** 9) >= T.WINDOW[0]
            gaps.insert(0, {"from": start, "to": end, "years": years, "touches_1933_1945": touches, "note": "origin not documented",
                            "origin": "not documented"})
    watch = sorted(set(payload.get("watch") or []) | set(merged_watch))
    consulted = list(payload.get("sources_consulted") or [])
    if R.deferred:
        ext = "unavailable"
        consulted += [dict(c, status="unavailable", at=c.get("at") or T.now_iso()) for c in R.deferred]
    grade_m = T.grade_of(merged_chain, gaps, ext)
    grade = max((payload.get("grade"), grade_m), key=lambda g: GRADE_RANK.get(g, 2))
    for e in R.leads:                                                   # how many links each record found by a lead gave
        for f in e["found"]:
            f["links"] = sum(1 for m in links if m["text_id"] in (f.get("text_ids") or []))
    for sid in acc.get("unread_at_end") or []:
        for e in R.leads:
            for f in e["found"]:
                if sid in (f.get("text_ids") or []):
                    f["read"] = "time"
    suggestions = [s for tid in acc["targets"] for s in acc["suggestions"].get(tid, [])]
    runtime = acc["runtimes"][0] if acc["runtimes"] else "rules"
    status = "read" if acc["calls"] else "nothing_to_read"
    p = dict(payload)
    p.update({"gaps": gaps, "watch": watch, "grade": grade, "external_status": ext, "unverified_externally": ext != "ok", "sources_consulted": consulted,
              "runtime": runtime, "model_route": acc["routes"][0] if acc["routes"] else None, "model_routes": sorted(set(acc["routes"])),
              "model_status": status, "model_version": f"{DEPLOYMENT} · {PROMPT_VERSION}" if acc["calls"] else None,
              "model_links": links, "name_proposals": acc["names"], "leads": R.leads, "suggestions": suggestions,
              "dropped": acc["dropped"], "dropped_why": acc["dropped_why"], "suggestions_dropped": acc["suggestions_dropped"],
              "holder_article_dropped": acc.get("holder_article_dropped", 0),                              # v1.2.1 (52d)
              "rules_only": {"grade": payload.get("grade"), "gaps": len(payload.get("gaps") or []), "watch": list(payload.get("watch") or [])},
              "origin": origin if origin is not None else {"documented": False},                           # v1.1 (52b)
              "roles": roles_summary(links),                                                               # v1.2 (52c)
              "standard_text": standard_text(notice, origin, links),                                       # v1.1 (52b)
              "model_usage": {"calls": acc["calls"], **acc["usage"]}, "model_seconds": secs})
    ne, nf = [], []
    nl, nd = len(links), acc["dropped"]
    ne.append(f"Read with the model ({runtime}): {nl} link(s) kept, each with its quote; {nd} proposal(s) dropped because their text "
              f"does not hold them; {len(acc['names'])} name(s) to confirm; {len(R.leads)} lead(s) followed; {len(suggestions)} suggestion(s) "
              "of where to look next (advice, not links). The rules decide the grade.")
    nf.append(f"Lu avec le modèle ({runtime}) : {nl} maillon(s) gardé(s), chacun avec sa citation ; {nd} proposition(s) écartée(s) parce "
              f"que leur texte ne les contient pas ; {len(acc['names'])} nom(s) à confirmer ; {len(R.leads)} piste(s) suivie(s) ; "
              f"{len(suggestions)} suggestion(s) de recherche (des conseils, pas des maillons). Les règles décident du degré.")
    rs = roles_summary(links)                                           # v1.2 (52c): the role of each link, checked against its quote
    ne.append(f"Roles checked against each quote: {rs['checked']} link(s); {rs['corrected']} role(s) set to what the quote says; "
              f"{rs['not_stated']} role(s) not stated in the quote.")
    nf.append(f"Rôles vérifiés sur chaque citation : {rs['checked']} maillon(s) ; {rs['corrected']} rôle(s) ramené(s) à ce que dit la citation ; "
              f"{rs['not_stated']} rôle(s) non indiqué(s) par la citation.")
    if origin is not None:
        ne.append(f"Origin: documented ({ORIGIN_WORDS[origin['kind']][1]}: {origin['holder']}).")
        nf.append(f"Origine : documentée ({ORIGIN_WORDS[origin['kind']][0]} : {origin['holder']}).")
    else:
        ne.append("Origin: not documented - an explicit first gap.")
        nf.append("Origine : non documentée - une première lacune explicite.")
    if GRADE_RANK.get(grade, 2) > GRADE_RANK.get(payload.get("grade"), 2):
        why_en = (["the links found by following leads"] if GRADE_RANK.get(grade_leads, 2) > GRADE_RANK.get(payload.get("grade"), 2) else []) + \
                 (["the origin is not documented"] if origin is None and GRADE_RANK.get(grade, 2) > GRADE_RANK.get(grade_leads, 2) else [])
        why_fr = (["les maillons trouvés en suivant les pistes"] if GRADE_RANK.get(grade_leads, 2) > GRADE_RANK.get(payload.get("grade"), 2) else []) + \
                 (["l'origine n'est pas documentée"] if origin is None and GRADE_RANK.get(grade, 2) > GRADE_RANK.get(grade_leads, 2) else [])
        ne.append(f"The grade is weaker than the rules' alone ({payload.get('grade')} → {grade}): {'; '.join(why_en) or 'the merged chain'}.")
        nf.append(f"Le degré est plus faible que celui des règles seules ({payload.get('grade')} → {grade}) : {' ; '.join(why_fr) or 'la chaîne fusionnée'}.")
    must_before = bool(payload.get("watch")) or any(g.get("touches_1933_1945") for g in payload.get("gaps") or [])
    if not must_before and (watch or any(g.get("touches_1933_1945") for g in gaps)):
        ne.append("A gap, a watch term or a date touches 1933-1945: a person must read this chain before the object is described publicly.")
        nf.append("Une lacune, un terme de vigilance ou une date touche 1933-1945 : une personne doit lire cette chaîne avant toute description publique.")
    if R.deferred:
        srcs = ", ".join(sorted({str(c.get("source")) for c in R.deferred}))
        ne.append(f"A research source did not answer while Trace followed a lead ({srcs}): not consulted this time - the research is retried.")
        nf.append(f"Une source n'a pas répondu pendant que Trace suivait une piste ({srcs}) : non consultée cette fois - la recherche est relancée.")
    note = payload.get("note") or {}
    p["note"] = {"en": (str(note.get("en") or "") + " " + " ".join(ne)).strip(), "fr": (str(note.get("fr") or "") + " " + " ".join(nf)).strip()}
    return p


def add_reading(notice: dict, payload: dict, fetched: list, consult=None, best_match=None, fetch=None, reader=None,
                budget_s: float | None = None, clock=time.monotonic) -> dict:
    """The model part for one object, in a worker thread, inside its budget. Returns the merged payload, or v0.4's as it is with the
    reason (fallback). The worker is told to stop when the budget runs out; what it would still bring is never written."""
    budget = BUDGET_S if budget_s is None else float(budget_s)
    t0 = clock()
    cancel = {"on": False}
    box: dict = {"tried": []}

    def work():
        try:
            rd = reader if reader is not None else ModelReader()
            box["reader"] = rd
            box["out"] = model_part(notice, payload, fetched, consult, best_match, fetch, rd, t0 + budget, clock, cancel)
        except BaseException as ex:                                     # anything at all: the rules' result stands
            box["err"] = ex
    ctx = contextvars.copy_context()                                     # v1.1 (52b): the host's run span stays current in the worker,
    th = threading.Thread(target=ctx.run, args=(work,), name="trace-model", daemon=True)   # so its gateway calls carry the traceparent
    th.start()
    th.join(budget)
    secs = round(clock() - t0, 2)
    tried = [f"{r}: {e}" for r, e in getattr(box.get("reader"), "failed", [])]
    if th.is_alive():
        cancel["on"] = True
        return fallback(payload, "timeout", None, secs, budget, tried)
    if "err" in box:
        ex = box["err"]
        return fallback(payload, "timeout" if isinstance(ex, Cancelled) else classify(ex), ex, secs, budget, tried)
    return merge(notice, payload, box["out"], secs)
