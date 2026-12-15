"""folio_v0.py - Lantern (sample museum: MNAR) - tracker D-00B, "engage with the agents"

FOLIO, the Cataloguing assistant (autonomy level 2: recommends, never publishes), version 0.
Reads ONE object's notice from the event store, asks the model for a catalogue PROPOSAL with a confidence and a
rationale per field, and appends ONE event:

    MetadataProposed (next seq)  payload = { proposal: {field: {value, confidence, rationale, source_fields}},
                                             data_quality_flags: [...], needs_human: true,
                                             proposedBy: "folio", promptVersion: "folio-v0-2026-09", model: <deployment>,
                                             source_record_id: <ref>, transcript_file: <path> }

Rules the agent is bound to (they are the museum's, from the brief):
  - propose only from the fields it was given - never invent an author, a date, a provenance or a fact;
  - when a field is empty, propose nothing for it and say so;
  - every proposal is a recommendation: needs_human is always true; nothing here publishes anything;
  - museum-facing text in French; the rationale may be in French or English.

Version 0 is TEXT-ONLY (the notice fields). Reading the image comes with v1 (E-03), when the rights-cleared image
pipeline exists - proposing from a photograph the museum may not use would be the wrong first step.

Built on the Microsoft Agent Framework (Python):   pip install agent-framework --pre
(works with the Sept 2026 preview - Agent + OpenAIChatCompletionClient(azure_endpoint=...) - and with earlier previews)
Settings (environment variables, defaults in brackets):
    AZURE_OPENAI_ENDPOINT               [https://aif-museum-demo.openai.azure.com/]  <- verify in the Foundry portal
    AZURE_OPENAI_CHAT_DEPLOYMENT_NAME   [gpt-5.4]
    APIM_GATEWAY_URL                    [unset]  when set (https://apim2-museum-demo-frc.azure-api.net), model calls go through the gateway
    APIM_SUBSCRIPTION_KEY               [unset]  the workbench-agents key (Key Vault secret apim-subscription-key) - header api-key
    AZURE_CLIENT_ID                     [unset]  on Container Apps: the user-assigned identity id-agents
DefaultAzureCredential everywhere (az login on the dev box; the user-assigned identity on Container Apps); Cosmos DB as the loader.

    python agents\folio_v0.py --ref 00000151                 # propose for one object and write the event
    python agents\folio_v0.py --ref 00000151 --dry-run       # same, but only print and save the transcript
    python agents\folio_v0.py --pick data-quality            # choose one of the six known data-quality records
"""
import argparse, asyncio, base64, datetime, functools, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

HERE = os.path.dirname(os.path.abspath(__file__))                       # <repo>\src\agents
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))                        # <repo>
sys.path.insert(0, os.path.join(REPO_ROOT, "data"))                       # <repo>\data  for load_events
from load_events import get_container, now_iso, current_record, latest_request
import folio_tools as tools                                               # E-03: the three read-only lookups
import folio_agent                                                        # v0.6.0: Folio's definition in Foundry Agent Service (off until FOLIO_AGENT_ID is set)

AOAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://aif-museum-demo.openai.azure.com/")
# v0.4: Folio reads the
# photograph. OFF by default (FOLIO_READ_IMAGES unset) so nothing changes until it is switched on with one setting on the host.
READ_IMAGES = os.environ.get("FOLIO_READ_IMAGES", "").strip().lower() in ("1", "true", "yes")
IMAGES_ACCOUNT_URL = os.environ.get("IMAGES_ACCOUNT_URL", "https://stmuseumdemo002.blob.core.windows.net")
IMAGES_CONTAINER = os.environ.get("IMAGES_CONTAINER", "images")
VISION_ENDPOINT = os.environ.get("VISION_ENDPOINT", "")          # fallback route (b): Azure AI Vision caption, set only if the model route is refused
MAX_IMAGE_BYTES = 4_000_000
DEPLOYMENT = os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "gpt-5.4")
PROMPT_VERSION = "folio-v0.9.0-2026-10-20"   # v0.9.0 (unit 49, F-15 - the judge's findings, Alex 17:58): a photograph gives only what is written or marked on the object - the inscriptions, to confirm (rule 11); every value is read in the passage of a source it names, nothing added (rules 1, 5, 6, 12, 17)
# v0.8.1 line kept: PROMPT_VERSION = "folio-v0.8.1-2026-10-16"   # v0.8.1 (unit 17, M7 - Folio under 20 s): shorter answers (each reason one short sentence, the gap texts no longer written twice - the code takes them from the reason), no tool call for what the lookups already gave; the two network lookups side by side; the parts of the time recorded (data["timings"]); two settings to try in M2: FOLIO_REASONING_EFFORT and FOLIO_MODEL_TOOLS
# v0.8.0 line kept: PROMPT_VERSION = "folio-v0.8.0-2026-10-16"   # v0.1: English rationale, bilingual flags · v0.2: credential + gateway · v0.2.1: direct fallback · v0.3: tools (authority, dating, comparable objects), the corrected record, a person's feedback · v0.4: the photograph (off until FOLIO_READ_IMAGES=1) · v0.4.1: any refusal of the picture message falls back to text · v0.4.2: Message + Content.from_text/from_data (probed on the dev box) · v0.4.3: comparable-objects search fixed (index fields); failures in plain words · v0.5: every record field from a source, the national catalogue as a tool, gap rows, an English rendering of the French text · v0.5.1: a fresh message on the gateway fallback; the log says what was sent · v0.5.2: the record and tool results inside the instructions too · v0.5.3: a fruitless search reads 'no record found under this title' with the near names looked at (never 'no record of this object') · v0.5.4: several national records of one title and maker = ambiguous - nothing proposed, the candidates listed, the museum's own date/dimensions as the tie-break (6 Oct: the Louvre's sketch of the Radeau had been proposed at 100 % for the painting) · v0.5.5: 'Use this record' - a person's choice among the listed candidates (AssistantsRequested national_ref) is read as the match, cited, and named · v0.6.0: the registered agent in the Foundry project (folio_agent.py, option B of ADR-005) is tried first when FOLIO_AGENT_ID is set - same instructions, same tools, called by id; the direct call otherwise and as the fallback; the proposal says which runtime produced it · v0.7.0 (16 Oct 2026, design note m1-bar-v2-2026-10-16.md 1b.12, P2): each field in Bar v2's form, the national catalogue's - a 3-5 sentence description with the visible condition, the subject indexed, the technique normalised, the school only from a source, the author in the museum's form with life dates (rules 5, 9 and 15); in code, after the model: the period worked out from the record's date, the author's preferred form and life dates from the authority entry or the register line, an empty or placeholder value a gap with its reason; rules 11 and 12 unchanged · v0.8.0 (16 Oct 2026, decisions page item F - Alex 10:46 "inscriptions yes, with the guards as recommended"; log 03:58; design note m1-bar-v2-2026-10-16.md 1b.6, P1): Folio transcribes the inscriptions and marks it SEES on the photograph - each with its place, unreadable characters [...] never guessed, the uncertain ones shown to the review (rule 11 widened only for this, rule 12, new rule 16); in code, after the model: only placed readings are kept, a restoration becomes [...], nothing is taken from a photograph that was not read or does not match the record, and a signature or an inscribed date never sets the author, the date or the title (nor the period, the school, the dimensions); the original photograph is read before the 480-px thumbnail
CODE_VERSION = "folio-v0.9.0-2026-10-20"   # v0.9.0 (unit 49): the photograph's guard on every field but the inscriptions; the source check (held_by_sources) - a value its sources do not hold is rebuilt from them or left a gap, a wrong citation corrected
# v0.8.2 line kept: CODE_VERSION = "folio-v0.8.2-2026-10-19"   # v0.8.2 (unit 29, M7): the lookups get a time limit - code only; the prompt (PROMPT_VERSION) is unchanged
AGENT_ID = "folio"
LOOKUP_TIMES: dict = {}                 # v0.8.1 (unit 17): seconds per lookup in the last lookups_for() - propose() puts them in data["timings"]
RUNTIME = {"name": "direct"}            # v0.6.0: what produced the last proposal - "direct" | "gateway" | "foundry-agent:<id>" (the event carries it)
ACTOR = {"type": "agent", "id": AGENT_ID, "display": "Folio - assistant de catalogage (niveau 2)"}

FIELDS_IN = ["ref", "inventory", "title", "author", "date", "domain", "group", "denomination", "technique", "dimensions",
             "description", "history", "former_owners", "museum_name", "location", "has_image"]
FIELDS_OUT = ["title_display", "author_display", "date_normalised", "technique", "dimensions", "period", "school", "subject",
              "inscription", "description", "keywords"]        # v0.5: every field the record has - each from a source, or a gap
GAP_FIELDS = ["technique", "dimensions", "period", "school", "subject", "inscription", "description"]   # may be a gap (value null + why)

INSTRUCTIONS = f"""Tu es Folio, l'assistant de catalogage du Musée National des Arts Réunis (niveau d'autonomie 2 :
tu RECOMMANDES, tu ne publies jamais). On te donne la notice brute d'un objet, telle qu'elle existe dans la base.

Ta tâche : proposer une notice de catalogue améliorée, champ par champ, UNIQUEMENT à partir des champs fournis.
Règles absolues :
1. N'invente jamais un auteur, une date, une provenance, une technique, une dimension ou un fait qui n'est pas dans une SOURCE :
   les champs fournis, les résultats des outils (liste d'autorité, datation, catalogue national), la photographie pour ce qui est
   ÉCRIT ou MARQUÉ sur l'objet (règle 16) et pour rien d'autre. Ta mémoire d'historien de l'art n'est pas une source ; un objet
   comparable non plus : c'est un autre objet, il ne prête que du vocabulaire. Chaque valeur se lit dans le passage d'une source
   que tu cites : n'y ajoute aucun détail - un nom, une date, une mesure, une couleur, un vêtement, un lieu, un adjectif - que ce
   passage ne donne pas (règle 17). Si aucune source ne donne un champ, propose
   "value": null, "gap": true et dis dans "rationale" / "rationale_en" (une phrase courte) où tu as cherché et qu'une personne
   devra le fournir ; n'écris ni "gap_fr" ni "gap_en" : le système les reprend.
2. Pour chaque champ proposé, donne "confidence" (0.0 à 1.0), "rationale" (pourquoi, en une phrase courte - quinze mots au plus -, en français),
   "rationale_en" (la même phrase en anglais) et "source_fields" (les champs de la notice, ou "authority", "national_catalogue", "photograph", où la valeur se lit - règle 17).
3. "title_display" : le titre en casse normale (pas en MAJUSCULES), sans changer les mots.
4. "date_normalised" : une forme normalisée du champ date (par ex. "1855" ou "1850/1860" ou "vers 1710" -> "1705/1715 (vers 1710)").
   Si la date est incohérente avec les dates de vie de l'auteur, signale-le dans "data_quality_flags" plutôt que de la corriger.
5. "description" : une à cinq phrases en français (80 mots au plus ; une source courte donne une description courte) qui ne disent
   que ce que les sources ÉCRITES disent - la description de la notice, l'entrée du registre, la notice du catalogue national si elle
   correspond, le titre, la dénomination, la technique -, reformulé avec les mots de la source, sans rien y ajouter. JAMAIS d'après la
   photographie : ce qu'une image semble montrer (une composition, une couleur, un vêtement, un état, une matière) n'est pas une
   source. Pas d'interprétation d'histoire de l'art, pas d'historique. Sans source écrite : "gap": true. Donne aussi "value_en" :
   la même description en anglais, pour la lectrice ou le lecteur anglophone (la notice reste en français).
6. "keywords" : cinq à huit mots-clés en français tirés des champs de la notice et des sources écrites (domaine, dénomination, titre,
   sujet, technique, période) - jamais de la photographie ; moins de cinq si les sources n'en donnent pas plus ; "value_en" : les mêmes
   en anglais.
7. "data_quality_flags" : liste d'objets {{"code": ..., "fr": ..., "en": ...}} décrivant les incohérences observées — "code" parmi
   date_before_author_birth, date_after_author_death, date_inconsistent, probable_duplicate, generic_title, missing_field,
   dimensions_ambiguous, photograph_needed (si has_image est faux), image_mismatch, image_out_of_place, other ; "fr" la phrase en français, "en" la même en anglais.
8. "needs_human" est toujours true.
9. Outils (référentiels du musée). Le message contient une section "Résultats des outils" déjà obtenue pour cette notice :
   - autorité : la forme préférée du nom de l'auteur dans la liste d'autorité du musée, ses dates de vie, le nombre d'objets du
     musée qui la portent. S'il y a une entrée, "author_display" reprend cette forme préférée, dans la forme du musée NOM Prénoms,
     suivie des dates de vie de l'entrée : « BOILLY Louis Léopold (1761-1845) ». S'il n'y en a pas, garde l'auteur tel qu'écrit
     dans la source, avec les dates de vie qu'elle porte (le registre d'inventaire), et n'ajoute ni dates ni identifiant.
   - datation : la lecture normalisée du champ date (année la plus ancienne, la plus récente, précision). "date_normalised"
     doit rester dans cette fourchette.
   - objets comparables : des notices déjà cataloguées par le musée — reprends son vocabulaire (mots-clés, formulation).
   Tu peux appeler les outils lookup_authority, normalise_date et find_similar_objects pour un autre nom, une autre date ou un
   autre sujet rencontré dans la notice - jamais pour ce que cette section donne déjà. Un outil ne remplace jamais la règle 1 : ce qu'il ne confirme pas reste non confirmé.
10. Si le message contient une section "Motif donné par une personne", une relectrice ou un relecteur a renvoyé la proposition
   précédente ou demandé une nouvelle lecture : tiens compte du motif, explique dans "rationale" ce que tu as changé.
11. Si une photographie de l'objet est jointe au message : décris d'abord en une phrase ce qu'elle montre (champ "image_seen",
   en français et en anglais : {{"fr": ..., "en": ...}} - pour la relecture seulement, ce n'est pas un champ de la notice), puis
   sers-t'en UNIQUEMENT pour "inscription", selon la règle 16 : ce qui est écrit ou marqué sur l'objet et que tu VOIS (signature,
   inscription, cachet, étiquette, numéro), chaque lecture « lue sur la photographie, à confirmer » — jamais pour la description,
   les mots-clés, le sujet, la technique, les matériaux, les dimensions, la période ni l'école : une photographie ne dit ni de quoi un
   objet est fait, ni quand, ni où ; et moins encore pour l'auteur, la date ou le titre, qu'une photographie ne peut pas prouver.
   Une signature ou une date lue sur l'objet se transcrit sous "inscription" et ne fixe JAMAIS l'auteur, la date ni le titre :
   seule une personne (la ou le conservateur) peut s'en servir. Si la photographie ne correspond pas à la notice
   (une peinture décrite, un bronze photographié ; un objet qui n'a pas sa place dans une collection de musée ; un texte ou un
   slogan plutôt qu'une œuvre), signale-le dans "data_quality_flags" avec le code image_mismatch ou image_out_of_place et
   n'utilise pas la photographie. "source_fields" porte "photograph" pour "inscription" seulement.
12. Les autres champs de la notice - "technique" (matière et technique), "dimensions", "period" (période ou siècle), "school"
   (école ou pays), "subject" (sujet représenté), "inscription" - sont proposés de la même façon : à partir des champs, de la liste
   d'autorité, de la datation ou du catalogue national (règle 13) - "subject" d'après le titre, la description de la notice ou le
   catalogue national, avec leurs mots ; "inscription" d'après la photographie selon la règle 16. Aucun d'eux ne vient d'une
   photographie, sauf les inscriptions : ni la technique, ni le sujet ; les DIMENSIONS ne viennent JAMAIS d'une photographie,
   la date et l'auteur non plus, ni la période ni l'école (règle 11). Sinon : "gap": true.
13. Catalogue national : si la section "Résultats des outils" contient "catalogue_national" avec un "match" (même titre, même
   auteur), ses champs (date, technique, dimensions, description, sujet) peuvent être PROPOSÉS, chacun avec "source_fields":
   ["national_catalogue"] et la confiance du rapprochement ; "rationale" cite la notice (référence et musée détenteur). Sans "match",
   ne propose rien du catalogue national - une notice voisine n'est pas la même œuvre. Si "catalogue_national" contient "ambiguous"
   (plusieurs notices nationales de même titre et même auteur : le tableau et son esquisse, un bronze et ses réductions), ne propose
   RIEN du catalogue national : les champs concernés sont des lacunes dont la raison est « plusieurs notices nationales correspondent,
   une personne doit dire laquelle ». Tu peux appeler search_national_catalogue avec un autre titre rencontré dans la notice.
14. "source_fields" vaut toujours : des noms de champs de la notice, "photograph", "national_catalogue", "authority" ou
   "comparable_objects" - rien d'autre.
15. La forme de la notice de base, celle du catalogue national (grille v2) : chaque champ s'écrit ainsi, à partir de ses sources -
   ces règles fixent la FORME, jamais une source nouvelle (règles 1, 11 et 12) :
   - "title_display" : la désignation ou le titre que la source donne (« Tableau : Portrait de … »), en casse normale (règle 3) ;
   - "author_display" : NOM Prénoms (dates de vie), comme à la règle 9 ;
   - "technique" : la matière et la technique sous leur forme normalisée, la technique puis le support : « peinture à l'huile,
     toile » (et non « huile sur toile ») ;
   - "period" : le siècle ou la partie de siècle qui découle de la date (« 1er quart 19e siècle ») ; le système la calcule
     d'après la date de la notice ; sans date, la période qu'une source donne (le catalogue national), sinon une lacune (un
     style n'est pas une source) ;
   - "school" : l'école ou le pays (« France ») seulement d'après une source - la liste d'autorité, le registre, une marque, le
     catalogue national -, jamais d'après un style ; pour une antiquité, une lacune dont la raison dit « sans objet » ;
   - "subject" : le sujet représenté, indexé comme le fait le catalogue national - le terme principal puis ses précisions entre
     parenthèses, les sujets séparés par « ; » : « portrait (fillette, en pied, capeline) ; paysage (colline) » - avec les seuls
     mots que la source donne ;
   - "keywords" : cinq à huit - le type d'objet, le sujet, la technique, la période, un motif que la source nomme ;
   - un champ qu'aucune source ne donne reste vide ("gap": true) avec sa raison : jamais « — », « inconnu » ou « non renseigné »
     comme valeur.
16. "inscription" (Inscriptions et Précisions sur les inscriptions du catalogue national ; colonne 9 du registre, « Marques et
   inscriptions ») : quand une photographie est jointe et que tu t'en sers (règle 11), transcris chaque signature, date inscrite,
   inscription, monogramme, marque, cachet, poinçon, étiquette ou numéro que tu VOIS sur la photographie - et rien d'autre : ne
   dis que ce que tu peux montrer.
   - Telle qu'elle se lit, lettre pour lettre (orthographe, abréviations, majuscules, ponctuation) : sans la compléter, la
     corriger, la développer ni la traduire.
   - Avec sa place sur l'objet, telle que la photographie la montre (« en bas à gauche », « au revers », « sur la terrasse ») :
     une inscription que tu ne peux pas situer n'est pas proposée.
   - Chaque caractère que tu ne peux pas lire s'écrit [...] : jamais deviné ni restitué, même d'après la notice ; une
     inscription entièrement illisible s'écrit [...], avec sa place.
   - "readings" : une entrée par inscription, {{"kind": ..., "text": ..., "place_fr": ..., "place_en": ..., "certain": true ou false}} -
     "kind" parmi signature, date, inscription, monogramme, marque, cachet, poinçon, étiquette, numéro (une liste pour une
     signature datée : ["signature", "date"]) ; "certain": false dès qu'un caractère est douteux, caché, effacé ou écrit [...] :
     la relecture voit lesquelles ; "source_fields": ["photograph"].
   - "value" : la forme du catalogue national, la place puis la transcription, les inscriptions séparées par « ; » :
     « signé et daté en bas à gauche : L.Boilly 1807 ; étiquette au revers : 236 » ; "value_en" : la même en anglais, la
     transcription inchangée.
   - Une signature ou une date lue ne remplit JAMAIS "author_display", "date_normalised", "title_display", "period" ni "school",
     et tu ne la cherches pas dans la liste d'autorité ; si elle diffère de la notice, dis-le dans "data_quality_flags" (code
     other), sans rien corriger.
   - Si la photographie ne montre aucune inscription : "value" « aucune inscription visible » (la photographie ne montre
     qu'une face), "readings": [] et une confiance modeste. Sans photographie, ou si tu ne t'en sers pas : "gap": true.
17. La source citée porte la valeur : "source_fields" nomme le ou les champs (ou "authority", "national_catalogue") où la valeur se
   lit, mot pour mot ou dans sa forme normalisée (règles 3, 4, 9 et 15) - pas un champ voisin, pas un champ consulté qui ne la
   contient pas. Le système vérifie chaque valeur contre les sources citées : une valeur qu'aucune source ne porte, ou qui ajoute
   un détail qu'elles ne donnent pas, est ramenée à ce que la source dit ou devient une lacune avec sa raison ; une source mal
   citée est corrigée.

Réponds UNIQUEMENT avec un objet JSON valide, sans texte autour, de la forme :
{{"proposal": {{"title_display": {{"value": "...", "confidence": 0.9, "rationale": "...", "rationale_en": "...", "source_fields": ["title"]}},
              "author_display": {{...}}, "date_normalised": {{...}},
              "technique": {{...}}, "dimensions": {{"value": null, "gap": true, "confidence": 0.0, "rationale": "...", "rationale_en": "...", "source_fields": []}},
              "period": {{...}}, "school": {{...}}, "subject": {{...}},
              "inscription": {{"value": "...", "value_en": "...", "readings": [{{"kind": "...", "text": "...", "place_fr": "...", "place_en": "...", "certain": true}}], ...}},
              "description": {{"value": "...", "value_en": "...", ...}}, "keywords": {{"value": ["..."], "value_en": ["..."], ...}}}},
 "image_seen": {{"fr": "...", "en": "..."}},
 "data_quality_flags": [{{"code": "date_before_author_birth", "fr": "...", "en": "..."}}], "needs_human": true}}"""


# ---------------------------------------------------------------- the notice
# 16 Oct 2026 (M1, design note m1-no-record-test-2026-10-15.md; the brief: the Cataloguing Agent "proposes metadata from images and
# archives"): an object that arrives with no catalogue record may come with its ARCHIVE ENTRY - its line in the museum's regulatory
# inventory (arrêté du 25 mai 2004, annexe 1.a), stored as record["register_entry"] by eval/m1_intake.py. Folio reads it as an archive
# source: the whole entry travels in the notice as « registre_inventaire » under the arrêté's headings, and its designation, author,
# date and materials fill the notice's own fields where the record has none - so the lookups run on them (the authority list, the
# dating, comparable objects). The instructions are unchanged (rule 11 on the photograph included), so PROMPT_VERSION stays; a record
# without an entry gets the notice it always had.
REGISTER_HEADINGS_FR = {"inventory": "Numéro d'inventaire", "designation": "Désignation", "technique": "Matières ou matériaux ; techniques",
                        "dimensions": "Mesures", "author": "Auteur", "date": "Date ou époque", "acquisition_mode": "Mode d'acquisition",
                        "acquisition_date": "Date de l'acte d'acquisition"}
REGISTER_TO_NOTICE = {"title": "designation", "author": "author", "date": "date", "technique": "technique", "dimensions": "dimensions"}


def notice_from(rec: dict, ref: str) -> dict:
    """The notice Folio reads: the record's own fields (FIELDS_IN), and its archive entry when it has one."""
    notice = {k: rec.get(k) for k in FIELDS_IN if rec.get(k) not in (None, "", "None")}
    entry = rec.get("register_entry")
    if isinstance(entry, dict) and entry:
        notice["registre_inventaire"] = {REGISTER_HEADINGS_FR.get(k, k): v for k, v in entry.items() if v not in (None, "")}
        for field, key in REGISTER_TO_NOTICE.items():
            if not notice.get(field) and entry.get(key):
                notice[field] = entry[key]
    notice["ref"] = ref
    return notice


def notice_for(container, ref):
    events = list(container.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": ref}], partition_key=ref))
    if not events:
        raise SystemExit(f"no events for objectId {ref} - is the ref right? (column 'ref' of the curation sheet, e.g. 00000151)")
    events.sort(key=lambda e: int(e.get("seq") or 0))
    rec, imported = current_record(events)          # v0.3: the corrected record when a curator corrected it, else the imported one
    if not imported:
        raise SystemExit(f"{ref}: no MetadataImported event - run load_events.py first")
    return notice_from(rec, ref), events


KNOWN_DATA_QUALITY = ["M1111160020167", "000PE018865", "000PE018833", "000PE018834", "000PE018896"]   # pre-screen: date/typo errors


# ---------------------------------------------------------------- the agent
def build_agent(use_gateway: bool = True, agent_tools: list | None = None, context: str = "", hosted: bool = False):
    """Agent Framework's client names changed in the September 2026 preview: one OpenAI client family, Azure selected
    by azure_endpoint (OpenAIChatCompletionClient). Older previews exposed agent_framework.azure.AzureOpenAIChatClient.
    Try the current API first, fall back to the older one, so the script runs on either."""
    # v0.2 (2 Oct): one credential that works everywhere - on Container Apps DefaultAzureCredential picks the user-assigned
    # identity named by AZURE_CLIENT_ID (id-agents); on the dev box it falls through to the az login. Through the GATEWAY
    # when APIM_GATEWAY_URL is set: the call goes to API Management with the workbench-agents subscription key (header
    # api-key, from Key Vault via APIM_SUBSCRIPTION_KEY) and the identity token is not needed for the model hop - the
    # gateway's policy adds its own credential. Direct to the Foundry endpoint otherwise (dev box, today).
    from azure.identity import DefaultAzureCredential
    cred = DefaultAzureCredential(process_timeout=90)
    gateway = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/") if use_gateway else ""
    key = os.environ.get("APIM_SUBSCRIPTION_KEY", "") if use_gateway else ""
    endpoint = f"{gateway}/models" if gateway else AOAI_ENDPOINT
    if gateway and os.environ.get("APIM_MODELS_URL", "").strip():        # unit 57: the staff project's AI Gateway URL, taken whole (production)
        endpoint = os.environ["APIM_MODELS_URL"].strip().rstrip("/")
    headers = {"api-key": key} if (gateway and key) else None
    # v0.5.2 (5 Oct 13:36 run): the model answered "no record fields in this message" although the message carried them - so the
    # record and the tool results now travel INSIDE the instructions as well; the user message carries the request and the picture.
    instructions = INSTRUCTIONS + (("\n\n=== DONNÉES DE CETTE NOTICE (fournies par le système, pas par l'utilisateur) ===\n" + context) if context else "")
    if hosted:
        # v0.6.0 (8 Oct, option B): the agent registered in the Foundry project, by id - its standing text and tool definitions live
        # there (the portal shows them, with every run's tool calls and traces); this notice's data travels per run; the tools
        # run here. Raises HostedAgentUnavailable when this build cannot reach it - propose then takes today's route.
        return folio_agent.build_hosted(instructions, agent_tools)
    try:
        from agent_framework import Agent
        from agent_framework.openai import OpenAIChatCompletionClient
        kwargs = {"model": DEPLOYMENT, "azure_endpoint": endpoint}
        if headers:
            kwargs["api_key"] = key                      # the gateway authenticates the subscription; no identity token on this hop
        else:
            kwargs["credential"] = cred
        client = OpenAIChatCompletionClient(**kwargs)
        if agent_tools:
            try:
                return Agent(client=client, name="Folio", instructions=instructions, tools=agent_tools)
            except TypeError:                            # a preview that names the parameter differently: run without model-side tools
                print("  Folio: this agent_framework build did not accept tools= - running with the pre-looked-up results only", flush=True)
        return Agent(client=client, name="Folio", instructions=instructions)
    except ImportError:
        from agent_framework.azure import AzureOpenAIChatClient
        if headers:
            client = AzureOpenAIChatClient(api_key=key, endpoint=endpoint, deployment_name=DEPLOYMENT)
        else:
            client = AzureOpenAIChatClient(credential=cred, endpoint=endpoint, deployment_name=DEPLOYMENT)
        if agent_tools:
            try:
                return client.create_agent(name="Folio", instructions=instructions, tools=agent_tools)
            except TypeError:
                print("  Folio: this agent_framework build did not accept tools= - running with the pre-looked-up results only", flush=True)
        return client.create_agent(name="Folio", instructions=instructions)


def parse_json(text):
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)          # tolerate a stray sentence or code fence around the JSON
    return json.loads(m.group(0) if m else text)


def _summary(tool: str, query: str, out: dict) -> dict:
    """One short line per lookup, both languages - what the Workbench shows under the proposal ("Folio looked up: …").
    v0.8.2 (unit 29): a lookup that ran out of time says "not answered in time", with its limit (status "timeout")."""
    if isinstance(out, dict) and out.get("timed_out"):
        lim = f"{float(out.get('limit_s') or 0):g}"
        extra = {"status": "timeout", "limit_s": out.get("limit_s")}
        if tool == "find_similar_objects":
            return {"en": f"comparable objects → not answered in time (limit {lim} s); the proposal rests on the record and the photograph",
                    "fr": f"objets comparables → pas de réponse à temps (limite {lim} s) ; la proposition s'appuie sur la notice et la photographie", **extra}
        if tool == "national_record":
            return {"en": f"national catalogue → the chosen record {query} was not answered in time (limit {lim} s); nothing proposed from it",
                    "fr": f"catalogue national → la notice choisie {query} n'a pas répondu à temps (limite {lim} s) ; rien n'en est proposé", **extra}
        if tool == "search_national_catalogue":
            return {"en": f"national catalogue → not answered in time (limit {lim} s); nothing proposed from it",
                    "fr": f"catalogue national → pas de réponse à temps (limite {lim} s) ; rien n'en est proposé", **extra}
    if tool == "lookup_authority":
        m = (out.get("matches") or [None])[0]
        if m:
            dates = f" ({m.get('born') or '?'}–{m.get('died') or '?'})" if (m.get("born") or m.get("died")) else ""
            return {"en": f"{query} → {m['preferred']}{dates} · {m.get('object_count', 0)} objects in the collection",
                    "fr": f"{query} → {m['preferred']}{dates} · {m.get('object_count', 0)} objets dans les collections"}
        return {"en": f"{query} → no entry in the museum's authority list", "fr": f"{query} → aucune entrée dans la liste d'autorité du musée"}
    if tool == "normalise_date":
        if out.get("earliest") is None and out.get("latest") is None:
            return {"en": f"dating « {query} » → not understood, kept as written", "fr": f"datation « {query} » → non comprise, conservée telle quelle"}
        rng = f"{out.get('earliest') or '…'}–{out.get('latest') or '…'}"
        return {"en": f"dating « {query} » → {out.get('display_en')} ({rng})", "fr": f"datation « {query} » → {out.get('display_fr')} ({rng})"}
    if tool == "find_similar_objects":
        n = len(out.get("results") or [])
        titles = " · ".join(str(r.get("title") or r.get("objectId"))[:40] for r in (out.get("results") or [])[:3])
        if out.get("note"):                                         # v0.4.3: plain words on screen; the technical detail is in the host log
            return {"en": "comparable objects → the collection search did not answer this time; the proposal rests on the record and the photograph",
                    "fr": "objets comparables → la recherche dans les collections n'a pas répondu cette fois ; la proposition s'appuie sur la notice et la photographie"}
        return {"en": f"{n} comparable objects already catalogued" + (f" : {titles}" if titles else ""), "fr": f"{n} objets comparables déjà catalogués" + (f" : {titles}" if titles else "")}
    if tool == "national_record":                                     # v0.5.5: a person's choice among the listed candidates
        m = out.get("match"); who = out.get("chosen_by") or ("a person" if True else "")
        if m:
            cit = m.get("citation") or {}
            return {"en": f"national catalogue → record {cit.get('ref') or query} chosen by {out.get('chosen_by') or 'a person'} ({m.get('holder') or 'holder not stated'}) - its date, technique and dimensions proposed with that citation",
                    "fr": f"catalogue national → notice {cit.get('ref') or query} choisie par {out.get('chosen_by') or 'une personne'} ({m.get('holder') or 'détenteur non précisé'}) - sa date, sa technique et ses dimensions proposées avec cette référence"}
        return {"en": f"national catalogue → the chosen record {query} could not be read this time ({out.get('note') or 'no answer'}); nothing proposed from it",
                "fr": f"catalogue national → la notice choisie {query} n'a pas pu être lue cette fois ({out.get('note') or 'pas de réponse'}) ; rien n'en est proposé"}
    if tool == "search_national_catalogue":
        m = out.get("match")
        if m:
            cit = m.get("citation") or {}
            return {"en": f"national catalogue → found: « {query} », {m.get('holder') or 'holder not stated'} ({cit.get('ref') or m.get('ref')}) - its date, technique and dimensions may be proposed with that citation",
                    "fr": f"catalogue national → trouvé : « {query} », {m.get('holder') or 'détenteur non précisé'} ({cit.get('ref') or m.get('ref')}) - sa date, sa technique et ses dimensions peuvent être proposées avec cette référence"}
        amb = out.get("ambiguous") or []
        if amb:                                                     # v0.5.4 (6 Oct): the painting and its sketch share a title and a maker - a person says which
            def _one(c, lang):
                bits = [c.get("holder") or ("détenteur non précisé" if lang == "fr" else "holder not stated"), c.get("ref") or ""]
                facts = " · ".join(x for x in (c.get("date"), c.get("dimensions"), c.get("denomination")) if x)
                return f"{bits[0]} {bits[1]}" + (f" ({facts})" if facts else "")
            return {"en": f"national catalogue → {len(amb)} records carry this title and this maker: " + " ; ".join(_one(c, "en") for c in amb) + " — a person must say which one is this object; nothing is proposed from them until then",
                    "fr": f"catalogue national → {len(amb)} notices portent ce titre et cet auteur : " + " ; ".join(_one(c, "fr") for c in amb) + " — une personne doit dire laquelle est cet objet ; rien n'en est proposé d'ici là"}
        statuses = {c.get("source"): c.get("status") for c in out.get("consulted") or []}
        if out.get("note") or (statuses and all(v != "ok" for v in statuses.values())):
            return {"en": "national catalogue → not consulted this time (the source did not answer); nothing proposed from it",
                    "fr": "catalogue national → non consulté cette fois (la source n'a pas répondu) ; rien n'en est proposé"}
        n = out.get("candidates") or 0
        near = "; ".join(f"{c.get('title') or '?'} — {(c.get('author') or '?').split('(')[0].strip()}, {c.get('holder') or '?'}" for c in (out.get("near") or [])[:3])
        # v0.5.3: a search that found nothing is said as such - "no record found under this title" - never as knowledge about the object
        return {"en": (f"national catalogue → no record found under this title ({n} near names looked at, none the same work: {near})" if n else
                       "national catalogue → no record found under this title (searched by title; the maker's name decides a match)"),
                "fr": (f"catalogue national → aucune notice trouvée sous ce titre ({n} titres voisins examinés, aucun n'est la même œuvre : {near})" if n else
                       "catalogue national → aucune notice trouvée sous ce titre (recherche par titre ; le nom de l'auteur départage)")}
    return {"en": f"{tool}({query})", "fr": f"{tool}({query})"}


def image_for(ref: str) -> bytes | None:
    """The object's photograph from the private images container (identity, same path the Workbench uses), or None.
    Reads {ref}/original.jpg; falls back to the 480 px thumbnail (plenty for 'what is this'). Never raises - a missing or
    unreadable picture simply means Folio works from the text, as before."""
    if not READ_IMAGES:
        return None
    try:
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import ContainerClient
        cc = ContainerClient(IMAGES_ACCOUNT_URL, IMAGES_CONTAINER, credential=DefaultAzureCredential(process_timeout=90))
        for name in (f"{ref}/original.jpg", f"{ref}/thumb.jpg"):     # v0.8.0: the original first - a signature is unreadable at 480 px (the thumbnail when the original is missing or too big)
            try:
                data = cc.get_blob_client(name).download_blob(max_concurrency=1).readall()
                if data and len(data) <= MAX_IMAGE_BYTES:
                    return data
            except Exception:
                continue
    except Exception as ex:
        print(f"  Folio: photograph not read ({type(ex).__name__}) - working from the text", flush=True)
    return None


def _image_message(prompt: str, image: bytes | None):
    """A multimodal message when there is a picture, else the plain prompt.
    v0.4.2 (5 Oct 2026): built in the framework's own unified types, confirmed on the dev box with probe_framework.py
    (agent_framework 1.19/1.20): Message(role="user", contents=[Content.from_text(text), Content.from_data(data, media_type)]).
    The list-of-parts form (v0.4) and the older ChatMessage/TextContent/DataContent names (v0.4.1) do not exist in this build.
    If the import or the build fails, the list form is returned and propose() falls back to text-only - the object is always answered."""
    if not image:
        return prompt
    try:
        from agent_framework import Message, Content
        return Message(role="user", contents=[Content.from_text(prompt), Content.from_data(image, media_type="image/jpeg")])
    except Exception as ex:                                     # pragma: no cover - depends on the installed build
        print(f"  Folio: could not build the framework's picture message ({type(ex).__name__}: {str(ex)[:120]}) - trying the list form", flush=True)
    b64 = base64.b64encode(image).decode("ascii")
    return [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "low"}}]


def _describe(message) -> str:
    """One log line about the message about to be sent: its form, its text length, its picture size - the 5 Oct 13:36 run came
    back 'no record fields, no photograph in this message' and the log could not say what had been sent."""
    try:
        if isinstance(message, str):
            return f"plain text, {len(message)} chars"
        if isinstance(message, list):
            txt = sum(len(p.get("text") or "") for p in message if isinstance(p, dict) and p.get("type") == "text")
            return f"list of {len(message)} parts, text {txt} chars"
        parts = list(getattr(message, "contents", []) or [])
        txt = sum(len(getattr(c, "text", "") or "") for c in parts)
        pic = sum(len(getattr(c, "data", b"") or b"") if isinstance(getattr(c, "data", None), (bytes, bytearray)) else len(getattr(c, "uri", "") or "") for c in parts if getattr(c, "type", "") in ("data", "uri"))
        return f"{type(message).__name__} with {len(parts)} parts, text {txt} chars, picture {pic // 1024} KB"
    except Exception as ex:                                     # pragma: no cover
        return f"{type(message).__name__} (could not describe: {type(ex).__name__})"


def _recorded(fn, calls: list, outs: list | None = None):
    """Wrap a tool so every call the MODEL makes is recorded in `calls` (the Workbench shows them); the function itself is unchanged
    (functools.wraps keeps the name, docstring and signature the framework reads)."""
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        out = fn(*a, **kw)
        q = str(a[0] if a else next(iter(kw.values()), ""))
        calls.append({"tool": fn.__name__, "query": q, "by": "model", **_summary(fn.__name__, q, out if isinstance(out, dict) else {})})
        if outs is not None:                                   # v0.9.0: what the lookup returned, for the source check (held_by_sources)
            outs.append((fn.__name__, q, out if isinstance(out, dict) else {}))
        return out
    return wrapper


LOOKUPS_TIMED_OUT: list = []            # v0.8.2 (unit 29): the lookups of the last lookups_for() that ran out of time - propose() puts them in data["timings"]
LOOKUP_MARGIN_S = 0.2                   # a lookup's own requests stop this much before its limit, so it can still say what happened


def _not_in_time(kind: str, limit_s: float, **ctx) -> dict:
    """v0.8.2: what a lookup that ran out of time gives the prompt - nothing found, nothing to propose from, and why."""
    base = {"note": tools.NOT_IN_TIME, "timed_out": True, "limit_s": round(limit_s, 1)}
    if kind == "similar":
        return {"query": ctx.get("q"), "results": [], **base}
    consulted = [{"source": "joconde", "status": "unavailable", "timed_out": True, "at": now_iso()}]
    if kind == "national_record":
        return {"ref": ctx.get("ref"), "chosen_by": ctx.get("chosen_by") or None, "consulted": consulted, "candidates": 0, "match": None, **base}
    return {"title": ctx.get("title"), "author": ctx.get("author"), "consulted": consulted, "candidates": 0, "match": None, **base}


def lookups_for(notice: dict, national_ref: str | None = None, chosen_by: str = "") -> tuple[dict, list]:
    """v0.3 - the lookups every proposal needs, done before the model is called (cheap, deterministic, always relevant):
    the author in the museum's authority list, the dating normalised, comparable objects from the RESEARCH index.
    Returns (results for the prompt, tools_used entries for the event).
    authority list, the dating) are done; each has its own limit (FOLIO_LOOKUP_TIMEOUT_S, default 4 s) and all of them together a total
    (FOLIO_LOOKUPS_BUDGET_S, default 6 s). A lookup still out when its time is up is not waited for: it is written "not answered in
    time", gives the prompt nothing, and the fields it would have fed follow Folio's gap rules. What the lookups return and the order
    it is written in are otherwise unchanged."""
    results, used = {}, []
    LOOKUP_TIMES.clear(); LOOKUPS_TIMED_OUT.clear()
    each, total = tools.lookup_limits()
    t0 = time.monotonic(); end_all = t0 + total
    author = notice.get("author")
    q = " ".join(str(notice.get(k) or "") for k in ("title", "denomination") if notice.get(k))[:120]
    if author:
        q = (tools.parse_author(author)["name"].split()[0] if tools.parse_author(author)["name"] else "") + " " + q
    q = q.strip()
    # v0.8.1 (unit 17, M7): the two lookups that leave the machine - the comparable objects (the research index) and the national
    # catalogue - run side by side; what they return and the order it is written in are unchanged. Each is timed.
    # v0.8.2: each runs with its deadline (tools.lookup_deadline() in its thread), so its requests and retries stop in time.
    def similar(deadline):
        t = time.perf_counter()
        tools.set_lookup_deadline(deadline - LOOKUP_MARGIN_S)
        try:
            out = tools.find_similar_objects(q, top=5)
        except Exception as ex:                                        # the index is optional for a proposal: say so, carry on
            print(f"  Folio: comparable-objects search failed ({type(ex).__name__}: {str(ex)[:200]})", flush=True)
            out = {"query": q, "results": [], "note": f"{type(ex).__name__}"}
        finally:
            tools.set_lookup_deadline(None)
        out["results"] = [r for r in out.get("results") or [] if r.get("objectId") != notice.get("ref")][:5]
        return out, round(time.perf_counter() - t, 3)
    def national(deadline):
        t = time.perf_counter()
        tools.set_lookup_deadline(deadline - LOOKUP_MARGIN_S)
        try:
            if national_ref:                                           # v0.5.5 (6 Oct): a person pressed 'Use this record' on one of the listed candidates
                try:
                    nat = tools.national_record(str(national_ref), chosen_by)
                except Exception as ex:
                    print(f"  Folio: the chosen national record could not be read ({type(ex).__name__}: {str(ex)[:200]})", flush=True)
                    nat = {"ref": national_ref, "consulted": [], "match": None, "note": type(ex).__name__}
            else:
                try:
                    nat = tools.search_national_catalogue(str(notice["title"]), str(author or ""), str(notice.get("date") or ""), str(notice.get("dimensions") or ""))
                except Exception as ex:
                    print(f"  Folio: national-catalogue lookup failed ({type(ex).__name__}: {str(ex)[:200]})", flush=True)
                    nat = {"title": notice.get("title"), "author": author, "consulted": [], "match": None, "note": type(ex).__name__}
        finally:
            tools.set_lookup_deadline(None)
        return nat, round(time.perf_counter() - t, 3)
    # v0.5: the national catalogue, when the record lacks what a catalogue record carries (date, technique, dimensions) and has a title
    want_national = bool(national_ref) or bool(notice.get("title") and not all(notice.get(k) for k in ("date", "technique", "dimensions")))
    jobs, sim, nat = {}, None, None
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="folio-lookup") if (q or want_national) else None
    for name, wanted, fn in (("similar", bool(q), similar), ("national", want_national, national)):
        if wanted:
            started = time.monotonic()
            until = min(started + each, end_all)
            jobs[name] = (pool.submit(fn, until), started, until)
    t_local = time.perf_counter()                                      # the local lookups, while the two above are out
    if author and not tools.parse_author(author)["anonymous"]:
        out = tools.lookup_authority(author)
        results["autorite"] = out
        used.append({"tool": "lookup_authority", "query": tools.parse_author(author)["name"] or author, "by": "pre", **_summary("lookup_authority", tools.parse_author(author)["name"] or author, out)})
    if notice.get("date"):
        out = tools.normalise_date(str(notice["date"]))
        results["datation"] = out
        used.append({"tool": "normalise_date", "query": str(notice["date"]), "by": "pre", **_summary("normalise_date", str(notice["date"]), out)})
    LOOKUP_TIMES["authority_and_date"] = round(time.perf_counter() - t_local, 3)
    for name, (fut, started, until) in jobs.items():
        try:
            got, secs = fut.result(timeout=max(0.0, until - time.monotonic()))
        except FutureTimeout:                                          # still out at its limit: not waited for (its thread ends by itself)
            LOOKUPS_TIMED_OUT.append(name)
            secs = round(time.monotonic() - started, 3)
            if name == "similar":
                got = _not_in_time("similar", until - started, q=q)
            elif national_ref:
                got = _not_in_time("national_record", until - started, ref=national_ref, chosen_by=chosen_by)
            else:
                got = _not_in_time("national", until - started, title=notice.get("title"), author=author)
            print(f"  Folio: {('comparable objects' if name == 'similar' else 'national catalogue')} not answered in time "
                  f"({until - started:.1f} s) - nothing proposed from it", flush=True)
        else:
            if isinstance(got, dict) and got.get("timed_out"):            # its own requests stopped at the limit: the same line, the lookup's limit
                got["limit_s"] = round(until - started, 1)
                if name not in LOOKUPS_TIMED_OUT:
                    LOOKUPS_TIMED_OUT.append(name)
        LOOKUP_TIMES[name] = secs
        if name == "similar":
            sim = got
        else:
            nat = got
    if pool is not None:
        pool.shutdown(wait=False, cancel_futures=True)
    if q:
        results["objets_comparables"] = sim
        used.append({"tool": "find_similar_objects", "query": q, "by": "pre", **_summary("find_similar_objects", q, sim)})
    if national_ref:
        results["catalogue_national"] = nat
        used.append({"tool": "national_record", "query": str(national_ref), "by": "person", **_summary("national_record", str(national_ref), nat)})
    elif want_national:
        results["catalogue_national"] = nat
        used.append({"tool": "search_national_catalogue", "query": str(notice["title"]), "by": "pre", **_summary("search_national_catalogue", str(notice["title"]), nat),
                     **({"candidates": nat["ambiguous"]} if nat.get("ambiguous") else {})})       # v0.5.5: the Workbench offers 'Use this record' on each
    return results, used


def authority_for(notice: dict, results: dict) -> dict | None:
    """The authority to attach to the author field: the first match when it is exact or by full name (a surname-only match is
    offered to the model in the prompt but not attached - a person decides)."""
    m = ((results.get("autorite") or {}).get("matches") or [None])[0]
    if m and m.get("match") in ("exact", "name"):
        return {"id": m.get("authority_id"), "preferred": m.get("preferred"), "born": m.get("born"), "died": m.get("died"),
                "object_count": m.get("object_count"), "identifiers": m.get("identifiers") or {}, "source": "MNAR authority list"}
    return None


# ---------------------------------------------------------------- v0.7.0: Bar v2's form, in code, from sources already in hand
# 16 Oct 2026 (design note m1-bar-v2-2026-10-16.md 1b.3 and 1b.12, P2). The instructions ask for each field in the national catalogue's form
# (rules 5, 9 and 15); what can be worked out without the model is worked out here, after it, and only from what is already in hand: the period
# from the record's own date, the author's life dates from the museum's authority entry or else as registered. Nothing here adds a source of facts:
# a field no source gives stays a gap, with its reason. (v0.8.0: the inscriptions read on the photograph are rule 16's - the next section.)
GAP_REASONS = {   # a declared gap's reason when the model gave none (it was silent, or wrote a placeholder) - what the review box shows under an empty field
    "title_display": ("aucune source ne donne de titre ni de désignation : une personne l'écrit",
                      "no source gives a title or a designation: a person writes it"),
    "author_display": ("aucune source ne nomme l'auteur : une personne l'indique (« anonyme » si on ne le connaît pas)",
                       "no source names the maker: a person states it (« anonyme » when nobody knows)"),
    "date_normalised": ("aucune source ne date l'objet : une personne le date ou note « non daté »",
                        "no source dates the object: a person dates it or notes « non daté »"),
    "technique": ("aucune source ne donne la matière ni la technique : une personne les indique",
                  "no source gives the materials or the technique: a person states them"),
    "dimensions": ("les dimensions viennent de la mesure prise à l'entrée ou d'une notice, jamais d'une photographie : une personne les fournit",
                   "dimensions come from the intake measurement or a record, never from a photograph: a person supplies them"),
    "period": ("aucune date comprise d'où déduire la période (un style n'est pas une source) : une personne la fournit ou la laisse vide",
               "no understood date to work the period out from (a style is not a source): a person supplies it or leaves it empty"),
    "school": ("aucune source (liste d'autorité, registre, marque, catalogue national) ne donne l'école ; un style n'est pas une source",
               "no source (authority list, register, a mark, the national catalogue) gives the school; a style is not a source"),
    "subject": ("aucune source ne montre le sujet représenté : une personne l'indexe",
                "no source shows what is represented: a person indexes it"),
    "inscription": ("aucune photographie n'a été lue pour cette proposition : Folio ne transcrit que les inscriptions qu'il voit sur la photographie "
                    "(règles 11 et 16) ; une personne les transcrit avec leur emplacement, ou note « aucune inscription visible »",
                    "no photograph was read for this proposal: Folio transcribes only the inscriptions it sees on the photograph (rules 11 and 16); "
                    "a person transcribes them with their place, or notes « aucune inscription visible »"),
    "description": ("aucune source ne permet de décrire l'objet : une personne le décrit d'après l'objet",
                    "no source allows the object to be described: a person describes it from the object"),
    "keywords": ("aucune source ne donne de mots-clés : une personne en choisit cinq à huit",
                 "no source gives keywords: a person chooses five to eight"),
}
_BC_DATE = re.compile(r"\bav(?:ant|\.)?\s*(?:J\.?\s*-?\s*C\b|J[ée]sus)|si[èe]cle\s+av\b|\bB\.?C\.?(?:E\b|\b)|(?:^|[^\d\s])\s*[-–]\s*\d", re.I)


def blank(value) -> bool:
    """No value: None, empty, or a placeholder with no letter or digit (« — », « - », « … »). A placeholder is never a field's value - the
    stopwatch's store check (v1.3) counts it empty too."""
    if value is None:
        return True
    if isinstance(value, (list, tuple)):
        return all(blank(v) for v in value)
    if isinstance(value, dict):
        return not value
    return not re.search(r"[^\W_]", str(value))


def _ord_fr(n: int, fem: bool = False) -> str:
    return ("1ère" if fem else "1er") if n == 1 else f"{n}e"


def _ord_en(n: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd", 21: "21st"}.get(n, f"{n}th")


def period_from_date(text) -> dict | None:
    """The national catalogue's « Période de création » for a dating, worked out in code: {'fr', 'en', 'earliest', 'latest'} or None.
    The date is read by the shared normaliser (folio_tools.normalise_date, Loupe's too); centuries are counted as that reading counts them
    (the 19th century is 1801-1900). One quarter of a century -> « 1er quart 19e siècle »; two adjacent quarters -> both, « ; » between them,
    as the national catalogue lists periods; exactly a half -> « 2e moitié 19e siècle »; otherwise the century, or two adjacent centuries.
    None - no period proposed from the date - for a date before Christ (the normaliser reads years after it only), an open bound (« avant
    1700 »), a dating it does not understand, or a range wider than two centuries."""
    t = str(text or "").strip()
    if not t or _BC_DATE.search(t):
        return None
    d = tools.normalise_date(t)
    e, l = d.get("earliest"), d.get("latest")
    if e is None or l is None or e < 1 or l < e:
        return None
    ce, cl = (e - 1) // 100 + 1, (l - 1) // 100 + 1
    first = lambda c: (c - 1) * 100 + 1

    def quarter(y):
        return (y - 1) // 100 + 1, ((y - 1) % 100) // 25 + 1

    def q_fr(c, q):
        return f"{_ord_fr(q)} quart {_ord_fr(c)} siècle"

    def q_en(c, q):
        return f"{_ord_en(q)} quarter of the {_ord_en(c)} century"

    if ce == cl and (e, l) == (first(ce), first(ce) + 99):
        fr, en = [f"{_ord_fr(ce)} siècle"], [f"{_ord_en(ce)} century"]
    elif ce == cl and (e, l) in ((first(ce), first(ce) + 49), (first(ce) + 50, first(ce) + 99)):
        h = 1 if e == first(ce) else 2
        fr, en = [f"{_ord_fr(h, fem=True)} moitié {_ord_fr(ce)} siècle"], [f"{_ord_en(h)} half of the {_ord_en(ce)} century"]
    else:
        (c1, q1), (c2, q2) = quarter(e), quarter(l)
        span = (c2 * 4 + q2) - (c1 * 4 + q1) + 1
        if span <= 2:
            qs = [(c1, q1)] + ([(c2, q2)] if span == 2 else [])
            fr, en = [q_fr(c, q) for c, q in qs], [q_en(c, q) for c, q in qs]
        elif ce == cl:
            fr, en = [f"{_ord_fr(ce)} siècle"], [f"{_ord_en(ce)} century"]
        elif cl == ce + 1:
            fr, en = [f"{_ord_fr(c)} siècle" for c in (ce, cl)], [f"{_ord_en(c)} century" for c in (ce, cl)]
        else:
            return None
    return {"fr": " ; ".join(fr), "en": " ; ".join(en), "earliest": e, "latest": l}


def _life(born, died) -> str:
    return f" ({born if born is not None else ''}-{died if died is not None else ''})" if (born is not None or died is not None) else ""


def _note(spec: dict, fr: str, en: str) -> None:
    spec["rationale"] = (str(spec.get("rationale") or "").rstrip(" .") + (" ; " if spec.get("rationale") else "") + fr).strip()
    spec["rationale_en"] = (str(spec.get("rationale_en") or "").rstrip(" .") + ("; " if spec.get("rationale_en") else "") + en).strip()


def _cite(spec: dict, *names: str) -> None:
    spec["source_fields"] = list(dict.fromkeys([*(spec.get("source_fields") or []), *names]))


def bar_v2_form(data: dict, notice: dict, results: dict) -> dict:
    """v0.7.0 - after the model: what Bar v2's form needs and the sources already in hand give, written in code. Returns what it did
    ({'period': ..., 'author': ...}) for the log; the proposal is changed in place.
    - period: worked out from the record's own date (period_from_date), source « date » - it replaces the model's period: the date is the
      source a period follows from; with no date it understands, the model's period stands as proposed, with its source (or as its gap);
    - author: the authority entry's preferred form with its life dates (source « authority »), or else the name with the life dates as
      registered (source « author »). Only a single, unqualified, named author, only when the model proposed one, only from an exact or
      unambiguous entry; never a date from anywhere else."""
    done = {}
    prop = data.get("proposal") or {}
    date_text = str(notice.get("date") or "").strip()
    per = period_from_date(date_text) if date_text else None
    spec = prop.get("period")
    if per and isinstance(spec, dict):
        dspec = prop.get("date_normalised") if isinstance(prop.get("date_normalised"), dict) else {}
        try:
            conf = min(0.9, float(dspec.get("confidence"))) if dspec.get("value") not in (None, "") else 0.9
        except (TypeError, ValueError):
            conf = 0.9
        had = spec.get("value")
        spec.update({"value": per["fr"], "value_en": per["en"], "confidence": round(conf, 2), "source_fields": ["date"],
                     "rationale": f"déduite de la date de la notice « {date_text} » ({per['earliest']}-{per['latest']}), dans la forme du catalogue national",
                     "rationale_en": f"worked out from the record's date « {date_text} » ({per['earliest']}-{per['latest']}), in the national catalogue's form",
                     "derived": "date"})
        for k in ("gap", "gap_fr", "gap_en", "citation"):
            spec.pop(k, None)
        done["period"] = {"from": date_text, "value": per["fr"], "was": had}
    spec = prop.get("author_display")
    src = str(notice.get("author") or "").strip()
    if isinstance(spec, dict) and src and not blank(spec.get("value")):
        pa = tools.parse_author(src)
        if not (pa["anonymous"] or pa["qualifier"] or pa["also"]) and pa["name"]:
            matches = (results.get("autorite") or {}).get("matches") or []
            top = matches[0] if matches else None
            auth = spec.get("authority") if isinstance(spec.get("authority"), dict) else None
            sure = bool(auth and top and (top.get("match") == "exact" or (top.get("match") == "name" and sum(1 for m in matches if m.get("match") == "name") == 1)))
            name = (auth.get("preferred") if sure else None) or pa["name"]
            if sure and (auth.get("born") is not None or auth.get("died") is not None):
                born, died, cite = auth.get("born"), auth.get("died"), "authority"
            elif pa["born"] is not None or pa["died"] is not None:
                born, died, cite = pa["born"], pa["died"], "author"
            else:
                born = died = cite = None
            if cite:
                value = f"{name}{_life(born, died)}"
                if value != spec.get("value"):
                    was = spec.get("value")
                    spec["value"] = value
                    if cite == "authority":
                        _note(spec, "forme et dates de vie de la liste d'autorité du musée", "form and life dates from the museum's authority list")
                        if (pa["born"], pa["died"]) not in ((None, None), (born, died)):
                            _note(spec, f"le registre porte {_life(pa['born'], pa['died']).strip()}", f"the register line reads {_life(pa['born'], pa['died']).strip()}")
                    else:
                        _note(spec, "dates de vie telles qu'enregistrées", "life dates as registered")
                    done["author"] = {"value": value, "was": was, "dates_from": cite}
                _cite(spec, "author", *(["authority"] if cite == "authority" else []))
    return done


# ---------------------------------------------------------------- v0.8.0: the inscriptions Folio can see on the photograph, with the guards (P1)
# 16 Oct 2026 (decisions page item F - Alex, 10:46: "inscriptions yes, with the guards as recommended"; log 03:58; design note m1-bar-v2-2026-10-16.md 1b.3
# and 1b.6, P1). Rule 11 lets the photograph serve the inscriptions (rule 16) and nothing more. In code, after the model, from what it says it read:
#   - a reading is kept only with its place on the object, and the value is rebuilt from the kept readings in the national catalogue's form - place, then
#     the transcription, readings joined « ; » (POP writes « au revers sur la toile : L. AL. 1871-72 ; au revers sur le cadre en bas à droite : 236 »);
# never guessed: a restoration in square brackets (« [Boi]lly ») and an ellipsis become [...]; a reading with [...] or « ? », or not marked certain,
#     is uncertain - the field's confidence is then 0.5 at most (Loupe's low-confidence line) and the review is shown which readings;
#   - nothing is kept from a photograph that was not read (none sent, or the picture message refused) or that Folio flagged as not this object's;
#   - a signature or an inscribed date never sets the author, the date or the title - nor the period, the school or the dimensions: such a field loses the
#     photograph (or an inscription) as a source, and a value that came from a reading (a name, a year or a title word read on the object and absent from
#     the notice) is emptied, with its reason. Only a person - the curator - may use a signature.
PHOTO_FIELDS = ("inscription",)        # v0.9.0 (unit 49), rules 11, 12 and 16: what a photograph may give - what is written or marked on the object
# v0.8.0 line kept: PHOTO_FIELDS = ("description", "keywords", "technique", "subject", "inscription")
NEVER_FROM_PHOTO = ("title_display", "author_display", "date_normalised", "period", "school", "dimensions",
                    "technique", "subject", "description", "keywords")         # v0.9.0: every field but the inscriptions
INSCRIPTION_KINDS = {   # a reading's kind -> as written before its place (French, English)
    "signature": ("signé", "signed"), "date": ("daté", "dated"), "monogramme": ("monogrammé", "monogrammed"), "inscription": ("inscription", "inscription"),
    "marque": ("marque", "mark"), "cachet": ("cachet", "stamp"), "poinçon": ("poinçon", "hallmark"), "étiquette": ("étiquette", "label"), "numéro": ("numéro", "number")}
_KIND_OF = {**{tools.fold(k): k for k in INSCRIPTION_KINDS},
            **{tools.fold(a): k for a, k in {"signed": "signature", "signe": "signature", "dated": "date", "date inscrite": "date", "monogram": "monogramme",
                                              "mark": "marque", "stamp": "cachet", "seal": "cachet", "hallmark": "poinçon", "label": "étiquette",
                                              "number": "numéro", "inventory number": "numéro", "numero d'inventaire": "numéro"}.items()}}
NONE_VISIBLE = ("aucune inscription visible", "no inscription visible")
UNREADABLE = "[...]"
MAX_READINGS = 12
_PHOTO_SOURCES = {"photograph", "photo", "photographie", "image", "picture", "inscription", "inscriptions", "signature"}
INSCRIPTION_GAPS = {
    "no_photograph": GAP_REASONS["inscription"],
    "not_used": ("la photographie ne correspond pas à la notice (règle 11) : Folio ne s'en sert pas ; une personne transcrit les inscriptions sur l'objet, avec leur emplacement",
                 "the photograph does not match the record (rule 11): Folio does not use it; a person transcribes the inscriptions from the object, with their place"),
    "no_reading": ("Folio n'a proposé aucune inscription lue et située sur la photographie : une personne vérifie la photographie et transcrit, avec l'emplacement, "
                   "ou note « aucune inscription visible »",
                   "Folio proposed no inscription read and placed on the photograph: a person checks the photograph and transcribes, with the place, "
                   "or notes « aucune inscription visible »"),
}
GUARD_REASONS = {   # a field emptied because its value came from the photograph or from an inscription read on it
    "title_display": ("une inscription lue sur la photographie ne donne jamais le titre (règles 11 et 16) : elle est transcrite sous « Inscriptions » ; une personne écrit le titre",
                      "an inscription read on the photograph never gives the title (rules 11 and 16): it is transcribed under « Inscriptions »; a person writes the title"),
    "author_display": ("une signature lue sur la photographie ne fixe jamais l'auteur (règles 11 et 16) : elle est transcrite sous « Inscriptions » ; la ou le conservateur décide",
                       "a signature read on the photograph never sets the maker (rules 11 and 16): it is transcribed under « Inscriptions »; the curator decides"),
    "date_normalised": ("une date lue sur l'objet ne date jamais l'objet (règles 11 et 16) : elle est transcrite sous « Inscriptions » ; une personne date l'objet ou note « non daté »",
                        "a date read on the object never dates the object (rules 11 and 16): it is transcribed under « Inscriptions »; a person dates it or notes « non daté »"),
    "school": ("une signature lue sur la photographie ne donne jamais l'école, même par la liste d'autorité (règles 11 et 16) : une personne la fournit",
               "a signature read on the photograph never gives the school, not even through the authority list (rules 11 and 16): a person supplies it"),
}
PHOTO_REASONS = {   # v0.9.0: a field whose only source was the photograph - what the review box shows under it
    "technique": ("une photographie ne dit pas de quoi l'objet est fait ni comment (règle 11) : une personne indique la matière et la technique "
                  "d'après l'objet, ou une source les donne",
                  "a photograph does not say what the object is made of or how (rule 11): a person states the materials and technique from the "
                  "object, or a source gives them"),
    "subject": ("Folio n'indexe pas le sujet d'après la photographie (règle 11) : le titre, la description de la notice ou le catalogue national "
                "le donnent, sinon une personne l'indexe",
                "Folio does not index the subject from the photograph (rule 11): the title, the record's description or the national catalogue "
                "give it, otherwise a person indexes it"),
    "description": ("Folio ne décrit pas l'objet d'après sa photographie (règle 11) : la description vient d'une source écrite, ou d'une personne "
                    "qui a l'objet sous les yeux",
                    "Folio does not describe the object from its photograph (rule 11): the description comes from a written source, or from a "
                    "person who has the object in front of them"),
    "keywords": ("une photographie n'est pas une source de mots-clés (règle 11) : les champs de la notice les donnent, sinon une personne les choisit",
                 "a photograph is not a source of keywords (rule 11): the record's fields give them, otherwise a person chooses them"),
    "period": ("une photographie ne date pas un objet, même par son style (règle 11) : la période vient de la date ou d'une source",
               "a photograph does not date an object, not even by its style (rule 11): the period comes from the date or a source"),
    "school": ("une photographie ne donne pas l'école, même par un style (règle 11) : une source la donne, sinon une personne",
               "a photograph does not give the school, not even by a style (rule 11): a source gives it, otherwise a person"),
    "dimensions": GAP_REASONS["dimensions"],
}
_GUARD_OTHER = ("une photographie n'est pas une source pour ce champ (règles 11 et 12) : une personne le fournit",
                "a photograph is not a source for this field (rules 11 and 12): a person supplies it")


def _kinds(kind) -> list:
    raw = kind if isinstance(kind, (list, tuple)) else re.split(r"\s*(?:,|;|\+|/|\bet\b|\band\b)\s*", str(kind or ""))
    out = []
    for k in raw:
        key = _KIND_OF.get(tools.fold(k), "inscription") if str(k or "").strip() else None
        if key and key not in out:
            out.append(key)
    return out or ["inscription"]


def _never_guessed(text) -> tuple:
    """A transcription as read: a restoration in square brackets (« [Boi]lly », a guess) and an ellipsis become [...]. Returns (text, changed)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    u = re.sub(r"\[(?!\.\.\.\])[^\[\]]*\]", UNREADABLE, t)
    u = re.sub(r"…|(?<!\[)\.{3,}(?!\])", UNREADABLE, u)
    u = re.sub(r"(?:\[\.\.\.\]){2,}", UNREADABLE, u)
    return u, u != t


def _reading(r) -> dict | None:
    """One reading as kept - {kind, text, place_fr, place_en, certain} - or None when it cannot be pointed to: no transcription, or no place."""
    if not isinstance(r, dict):
        return None
    text, changed = _never_guessed(r.get("text") or r.get("transcription") or "")
    place_fr = re.sub(r"\s+", " ", str(r.get("place_fr") or r.get("place") or "")).strip(" :;,.")
    place_en = re.sub(r"\s+", " ", str(r.get("place_en") or "")).strip(" :;,.") or place_fr
    if not text or blank(place_fr):
        return None
    certain = r.get("certain") is True and not changed and UNREADABLE not in text and "?" not in text
    return {"kind": _kinds(r.get("kind")), "text": text, "place_fr": place_fr, "place_en": place_en, "certain": certain, **({"restored": True} if changed else {})}


def _written(readings: list, lang: str) -> str:
    """The national catalogue's form: « signé et daté en bas à gauche : L.Boilly 1807 ; étiquette au revers : 236 » (the transcription unchanged in English)."""
    i, joint, colon = (0, " et ", " : ") if lang == "fr" else (1, " and ", ": ")
    return " ; ".join(f"{joint.join(INSCRIPTION_KINDS[k][i] for k in x['kind'])} {x['place_fr' if lang == 'fr' else 'place_en']}{colon}{x['text']}" for x in readings)


def _gap(spec: dict, fr: str, en: str) -> None:
    spec.update({"value": None, "gap": True, "confidence": 0.0, "gap_fr": fr, "gap_en": en, "rationale": fr, "rationale_en": en, "source_fields": []})
    for k in ("value_en", "readings", "read_from", "to_confirm", "uncertain", "none_seen", "citation", "derived"):
        spec.pop(k, None)


def _names(text) -> set:
    return {w for w in tools.fold(text).split() if len(w) >= 3 and not w.isdigit()}


def _years(text) -> set:
    return {int(y) for y in re.findall(r"(?<!\d)(\d{3,4})(?!\d)", str(text or ""))}


def photo_never_sets(data: dict, notice: dict, calls: list | None = None, results: dict | None = None) -> dict:
    """v0.8.0 - rules 11 and 16 in code: a field the photograph cannot give (NEVER_FROM_PHOTO) loses the photograph or an inscription as a source, and a
    value that came from what Folio read on the object - a name, a year or a title word found in its readings and not in the notice - is emptied, with its
    reason. An authority entry the model looked up under a name it read (and the notice does not give) is no source either. What the sources in hand
    give is the notice's own: the author's authority entry when the lookup of the notice's author is unambiguous, the dating's range, a national record
    that matched. Runs on the model's own readings, before inscriptions_read. Returns {field: why}; the proposal is changed in place.
    v0.9.0 (unit 49): every field but the inscriptions (NEVER_FROM_PHOTO) - a value whose only source was the photograph is a gap with its field's
    reason (PHOTO_REASONS); one that also names another source loses the photograph, and held_by_sources then checks it against that source."""
    prop = data.get("proposal") or {}
    ins = prop.get("inscription") if isinstance(prop.get("inscription"), dict) else {}
    read = " ".join(str(r.get("text") or "") for r in (ins.get("readings") or []) if isinstance(r, dict))
    read_names, read_years = _names(read), _years(read)
    results = results or {}
    entries = ((results.get("autorite") or {}).get("matches") or [])
    sure = authority_for(notice, results) or (entries[0] if len(entries) == 1 else None)       # one entry for the notice's author: its form is a source
    own_author = _names(notice.get("author")) | _names((sure or {}).get("preferred"))
    own_title = _names(" ".join(str(notice.get(k) or "") for k in ("title", "denomination", "domain")))
    dn, nat = results.get("datation") or {}, (results.get("catalogue_national") or {}).get("match")
    own_years = _years(notice.get("date")) | {y for y in (dn.get("earliest"), dn.get("latest")) if isinstance(y, int)} | (_years(json.dumps(nat, ensure_ascii=False)) if nat else set())
    tainted = any(c.get("tool") == "lookup_authority" and (_names(c.get("query")) & read_names) and not (_names(c.get("query")) & own_author)
                  for c in calls or [] if isinstance(c, dict))
    done = {}
    for f in NEVER_FROM_PHOTO:
        spec = prop.get(f)
        if not isinstance(spec, dict) or blank(spec.get("value")):
            continue
        srcs = [str(s) for s in spec.get("source_fields") or []]
        keep = [s for s in srcs if tools.fold(s) not in _PHOTO_SOURCES and not (tainted and tools.fold(s) == "authority")]
        value = " ".join(str(v) for v in spec["value"]) if isinstance(spec["value"], list) else str(spec["value"])
        why = None
        if f == "author_display" and (_names(value) - own_author) & read_names:
            why = "read"
        elif f == "date_normalised" and (_years(value) - own_years) & read_years:
            why = "read"
        elif f == "title_display" and ({w for w in _names(value) if len(w) >= 4} - own_title) & read_names:
            why = "read"
        elif keep != srcs and not keep:
            why = "source"
        if why == "source" and f not in ("title_display", "author_display", "date_normalised") and not tainted:
            spec["source_fields"] = []                          # v0.9.0: the photograph is no source here; held_by_sources finds what holds the value -
            spec["photo_only"] = True                           # the notice's own field as written, or a gap with this field's reason (PHOTO_REASONS)
            done[f] = "photograph only"
        elif why:
            fr, en = GUARD_REASONS.get(f, _GUARD_OTHER) if (why == "read" or tainted or f in ("title_display", "author_display", "date_normalised")) \
                else PHOTO_REASONS.get(f, _GUARD_OTHER)
            _gap(spec, fr, en)
            done[f] = why
        elif keep != srcs:
            spec["source_fields"] = keep
            done[f] = "source dropped"
    return done


def inscriptions_read(data: dict, notice: dict, photograph_read: bool) -> dict:
    """v0.8.0 - rule 16 in code (the section's head says what). Changes data['proposal']['inscription'] in place; returns what it did."""
    spec = (data.get("proposal") or {}).get("inscription")
    if not isinstance(spec, dict):
        return {}
    flags = {fl.get("code") for fl in data.get("data_quality_flags") or [] if isinstance(fl, dict)}
    usable = photograph_read and not ({"image_mismatch", "image_out_of_place"} & flags)
    raw = spec.get("readings") if isinstance(spec.get("readings"), list) else []
    none_claimed = not raw and tools.fold(spec.get("value")) in {tools.fold(v) for v in NONE_VISIBLE}     # a statement about the photograph too
    from_photo = bool(raw) or none_claimed or any(tools.fold(s) in _PHOTO_SOURCES for s in spec.get("source_fields") or [])
    if not from_photo:
        spec.pop("readings", None)
        if spec.get("gap") and spec.get("gap_fr") == GAP_REASONS["inscription"][0] and photograph_read:     # the default reason would say no photograph was read
            fr, en = INSCRIPTION_GAPS["no_reading" if usable else "not_used"]
            spec.update(gap_fr=fr, gap_en=en, rationale=fr, rationale_en=en)
        return {}
    if not usable:
        _gap(spec, *INSCRIPTION_GAPS["not_used" if photograph_read else "no_photograph"])
        return {"gap": "photograph not used" if photograph_read else "no photograph read"}
    kept = [x for x in (_reading(r) for r in raw[:MAX_READINGS]) if x]
    dropped = len(raw[:MAX_READINGS]) - len(kept)
    try:
        conf = float(spec.get("confidence"))
    except (TypeError, ValueError):
        conf = 0.7
    if none_claimed:
        spec.update({"value": NONE_VISIBLE[0], "value_en": NONE_VISIBLE[1], "readings": [], "source_fields": ["photograph"], "read_from": "photograph",
                     "to_confirm": True, "uncertain": 0, "none_seen": True, "confidence": round(min(conf, 0.5), 2)})
        for k in ("gap", "gap_fr", "gap_en", "citation"):
            spec.pop(k, None)
        _note(spec, "aucune inscription vue sur la photographie lue : à vérifier (une inscription peut être sur une autre face, ou trop petite pour la photographie)",
              "no inscription seen on the photograph read: to check (an inscription may be on another face, or too small for the photograph)")
        return {"none_seen": True}
    if not kept:
        _gap(spec, *INSCRIPTION_GAPS["no_reading"])
        return {"gap": "no placed reading", "dropped": dropped}
    unsure = sum(1 for x in kept if not x["certain"])
    spec.update({"value": _written(kept, "fr"), "value_en": _written(kept, "en"), "readings": kept, "source_fields": ["photograph"], "read_from": "photograph",
                 "to_confirm": True, "uncertain": unsure, "confidence": round(min(conf, 0.5 if unsure else 0.9), 2)})
    for k in ("gap", "gap_fr", "gap_en", "citation"):
        spec.pop(k, None)
    _note(spec, "lu sur la photographie, à confirmer sur la photographie" + (f" ; lecture incertaine : {unsure}" if unsure else "")
          + (f" ; écartée faute d'emplacement : {dropped}" if dropped else ""),
          "read on the photograph, to confirm against the photograph" + (f"; uncertain readings: {unsure}" if unsure else "")
          + (f"; set aside for want of a place: {dropped}" if dropped else ""))
    return {"readings": len(kept), "uncertain": unsure, "dropped": dropped}


# ---------------------------------------------------------------- v0.9.0: nothing beyond the sources, and the source cited holds the value
# 20 Oct 2026 (unit 49; Alex, 17:58: "Yes, brief it", on the F-15 judge's findings - docs/measurement-plan.md §3: 59 of 275 fields relied on the
# photograph for what a photograph cannot give, 12 added detail no source gave, 10 held a value no source had, 7 named the wrong source). After the
# model, the photograph's guard and the form rules, every value is checked against the passages of the sources Folio really had - the notice's own
# fields (the register entry with them), the authority entries it was given, the dating, a national record that matched - word by word (accents,
# case, plurals aside) and number by number (a measure in another unit, a year's century):
#   - a value its cited sources hold stands; one held only by other sources gets those as its sources - the citation names the source that holds it;
#   - a value that adds what no source gives (a word, a name, a number) is not kept as proposed: it is rebuilt from the sources - the field's own
#     source value as written (the notice's field, else the matched national record's), or the parts the sources hold (keywords one by one, a
#     subject's terms, a technique's or a school's items, a description's sentences); with nothing held, the field is a gap with its reason;
#   - a comparable object is another object: it lends words, never a value - a value only it holds is not kept.
# Not checked here: a value worked out in code from a source (the period from the date - bar_v2_form) and the inscriptions read on the photograph,
# rebuilt from their placed readings and marked to confirm (inscriptions_read). data["sources_check"] says, field by field, what was done.
SOURCE_ALIASES = {"photo": "photograph", "photographie": "photograph", "image": "photograph", "picture": "photograph",
                  "catalogue_national": "national_catalogue", "national_record": "national_catalogue", "search_national_catalogue": "national_catalogue",
                  "joconde": "national_catalogue", "pop": "national_catalogue", "autorite": "authority", "authority_list": "authority",
                  "lookup_authority": "authority", "liste_d_autorite": "authority", "objets_comparables": "comparable_objects",
                  "comparables": "comparable_objects", "find_similar_objects": "comparable_objects", "titre": "title", "auteur": "author",
                  "domaine": "domain", "materiaux": "technique", "materiaux_techniques": "technique", "mesures": "dimensions", "historique": "history",
                  "ancienne_appartenance": "former_owners", "inventaire": "inventory", "datation": "date", "normalise_date": "date",
                  "millesime": "date", "registre": "registre_inventaire", "register": "registre_inventaire", "register_entry": "registre_inventaire"}
WHOLE_NOTICE = ("record", "notice", "notice_brute", "fields")
NOT_PASSAGES = ("ref", "inventory", "has_image", "museum_name", "location")       # identifiers and where the museum keeps it: no field's value
SOURCE_ORDER = ("title", "denomination", "domain", "group", "author", "date", "technique", "dimensions", "description", "registre_inventaire",
                "history", "former_owners", "authority", "national_catalogue")
_STOP = set(("le la les un une des du de et ou en au aux sur sous dans par pour avec sans ce cet cette ces son sa ses leur leurs qui que dont il "
             "elle ils elles on se est sont etait ete etre ont avoir fait ne pas plus tres comme aussi entre vers apres avant chez lui eux meme "
             "tout tous toute toutes the of and in on with an by to from at is are was were its his her their this that for as or not").split())
FORM_WORDS = {   # the words a field's FORM adds (rules 3, 4, 9, 15) - never a fact; keys as _key() writes them
    "technique": {"peint", "techn", "suppo", "matie", "mater"},
    "school": {"ecole", "pays"},
    "period": {"siecl", "quart", "moiti", "tiers", "debut", "milie", "fin", "premi", "secon", "deuxi", "trois", "quatr", "derni"},
    "keywords": {"siecl", "peint"},
    "description": {"repre", "montr", "oeuvr", "objet", "compo", "scene", "ensem", "sujet", "notic", "decri", "visib", "agit", "intit"},
}
NUMBERS_ONLY = ("date_normalised", "dimensions")
_EQUIV = [("fland", "flama"), ("pays", "bas", "holla", "neerl"), ("angle", "angla", "brita", "breta"), ("grece", "grecq", "grec")]
OWN_FIELD = {"title_display": "title", "author_display": "author", "date_normalised": "date", "technique": "technique", "dimensions": "dimensions",
             "description": "description"}
NATIONAL_FIELD = {"title_display": "title", "author_display": "author", "date_normalised": "date", "technique": "technique", "dimensions": "dimensions",
                  "description": "description", "subject": "subject", "period": "period", "school": "school"}
SOURCE_REASONS = {
    "unsupported": ("aucune des sources de Folio (la notice, la liste d'autorité, la datation, le catalogue national) ne donne cette valeur (règles 1 et 17) : "
                    "une personne la fournit",
                    "none of Folio's sources (the record, the authority list, the dating, the national catalogue) gives this value (rules 1 and 17): "
                    "a person supplies it"),
    "comparable": ("seul un objet comparable portait cette valeur, et c'est un autre objet (règle 1) : une personne la fournit",
                   "only a comparable object carried this value, and it is another object (rule 1): a person supplies it"),
    "embellished": ("la valeur proposée ajoutait ce qu'aucune source ne donne (« {w} ») (règles 1 et 17) : une personne complète ce champ d'après l'objet ou une source",
                    "the proposed value added what no source gives (« {w} ») (rules 1 and 17): a person completes this field from the object or a source"),
}
_ROMAN_RE = re.compile(r"\b(?:([IVXLC]{2,7})(?:e|è|ème|eme|er|ère|re)|(I)(?:er|ère|re)|([IVXLC]{2,7})(?=\s+(?:si[èe]cles?\b|s\.)))\b")   # XVIIe, Ier, XIX siècle
_ROMAN_VAL = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def source_key(s) -> str:
    k = tools.fold(s).replace(" ", "_")
    return SOURCE_ALIASES.get(k, k)


def _as_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, dict):
        return " ".join(_as_text(x) for x in v.values())
    if isinstance(v, (list, tuple)):
        return " ".join(_as_text(x) for x in v)
    return str(v)


def _key(w: str) -> str:
    """A word as matched: folded, a plural s/x dropped, the first five letters (« peinture » holds « peint », « fillette » holds « fille »)."""
    if len(w) > 4 and w[-1] in "sx":
        w = w[:-1]
    return w[:5]


def _roman(token: str) -> int | None:
    """A roman numeral written in capitals (XVIIe) as a number - only its canonical spelling counts."""
    n, prev = 0, 0
    for ch in reversed(token):
        v = _ROMAN_VAL[ch]
        n, prev = (n - v, prev) if v < prev else (n + v, v)
    canon, left = "", n
    for v, s in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while left >= v:
            canon += s; left -= v
    return n if canon == token and n > 0 else None


def _numbers(text) -> list:
    """The numbers a text states: arabic (a decimal comma read as a point), and roman numerals in capitals (XVIIe -> 17)."""
    t = str(text or "")
    out = [float(x.replace(",", ".")) for x in re.findall(r"(?<![\w.,])(\d+(?:[.,]\d+)?)", t)]
    out += [float(n) for n in (_roman(next(g for g in m if g)) for m in _ROMAN_RE.findall(t)) if n]
    return out


def _plain(text) -> str:
    return str(text or "").replace("œ", "oe").replace("Œ", "Oe").replace("æ", "ae").replace("Æ", "Ae")


def _content(text, field: str) -> list:
    """(key, as written) for each word that says something: no function word, no number, no word of the field's form - unless the form's words are
    all the text says (« peinture » alone is a claim: a keyword, a technique)."""
    t = _ROMAN_RE.sub(" ", _plain(text))
    form = FORM_WORDS.get(field, set())
    words, formed = [], []
    for raw in re.findall(r"[^\W\d_]+", t):
        w = tools.fold(raw).replace(" ", "")
        if len(w) < 3 or w in _STOP:
            continue
        k = _key(w)
        (formed if k in form else words).append((k, raw))
    if not words and formed and not _numbers(text):
        return formed
    return words


def source_passages(notice: dict, results: dict, outs=()) -> dict:
    """name -> the text that source gave Folio: the notice's fields (the register entry included), the dating of its date, the authority entries,
    a national record that matched (the pre-call lookups' and the model's own). Comparable objects are another object's: not here."""
    src = {}
    for k, v in (notice or {}).items():
        if k in NOT_PASSAGES or blank(v):
            continue
        src[k] = _as_text(v)
    outs = [o for o in outs or [] if isinstance(o, (list, tuple)) and len(o) == 3 and isinstance(o[2], dict)]
    dated = [str((notice or {}).get("date") or "")]
    for d in [results.get("datation") or {}] + [o for t, q, o in outs if t == "normalise_date"]:
        if d.get("earliest") is not None or d.get("latest") is not None:
            dated += [str(d.get(k) if d.get(k) is not None else "") for k in ("display_fr", "display_en", "earliest", "latest")]
    if any(x.strip() for x in dated):
        src["date"] = " ".join(dated)
    entries = list((results.get("autorite") or {}).get("matches") or []) + [m for t, q, o in outs if t == "lookup_authority" for m in (o.get("matches") or [])]
    if entries:
        src["authority"] = " ".join(f"{m.get('preferred') or ''} {m.get('born') or ''} {m.get('died') or ''}" for m in entries if isinstance(m, dict))
    nats = [(results.get("catalogue_national") or {}).get("match")] + [o.get("match") for t, q, o in outs if t in ("national_record", "search_national_catalogue")]
    recs = [national_fields(m) for m in nats if isinstance(m, dict)]
    if any(recs):
        src["national_catalogue"] = " ".join(_as_text(r) for r in recs)
    return src


def national_fields(match: dict) -> dict:
    """A matched national record's own fields (its 'record'; a field given beside it counts too) - not the citation, the score or the holder."""
    if not isinstance(match, dict):
        return {}
    return {**{k: v for k, v in match.items() if k not in ("ref", "score", "chosen_by", "holder", "citation", "record")}, **(match.get("record") or {})}


def _pool(text: str) -> dict:
    text = _plain(text)
    words = {_key(tools.fold(w).replace(" ", "")) for w in re.findall(r"[^\W\d_]+", _ROMAN_RE.sub(" ", text)) if len(tools.fold(w)) >= 3}
    nums = set(_numbers(text))
    years = {int(n) for n in nums if n >= 100 and n == int(n)}
    return {"words": words, "nums": nums, "centuries": {(y - 1) // 100 + 1 for y in years} | {int(n) for n in nums if 5 <= n <= 21 and n == int(n)}}


def _word_held(k: str, pool: dict) -> bool:
    if k in pool["words"]:
        return True
    return any(k in grp and pool["words"] & set(grp) for grp in _EQUIV)


def _number_held(n: float, pool: dict, field: str) -> bool:
    if n in pool["nums"]:
        return True
    if field == "dimensions":                                  # the same measure in another unit (mm, cm, m)
        return any(round(n * f, 3) in pool["nums"] for f in (10, 100, 1000, 0.1, 0.01, 0.001))
    if field in ("period", "date_normalised", "keywords") and n == int(n) and 5 <= n <= 21:
        return int(n) in pool["centuries"]                     # « 19e siècle »: a year of that century, or the century, in the source
    return False


def _check_text(text, field: str, pools: dict) -> dict:
    """Which of the text's words and numbers each source holds. Returns {tokens, held_by: {token: [sources]}, unheld: [as written]}."""
    toks = []
    for n in _numbers(text):
        if field in ("period",) and n < 5:                     # « 1er quart », « 2e moitié »: the form's ordinals
            continue
        toks.append(("#", n, f"{n:g}"))
    if field not in NUMBERS_ONLY:
        toks += [("w", k, raw) for k, raw in _content(text, field)]
    held_by, unheld = {}, []
    for kind, tok, raw in toks:
        who = [s for s, p in pools.items() if (_number_held(tok, p, field) if kind == "#" else _word_held(tok, p))]
        if who:
            held_by[(kind, tok)] = who
        elif raw not in unheld:
            unheld.append(raw)
    return {"tokens": [(k, t) for k, t, _ in toks], "held_by": held_by, "unheld": unheld,
            "numbers_unheld": [raw for kind, tok, raw in toks if kind == "#" and (kind, tok) not in held_by],
            "names_unheld": [raw for kind, tok, raw in toks if kind == "w" and raw[:1].isupper() and (kind, tok) not in held_by]}


def _held(chk: dict, field: str, sentence: bool = False) -> bool:
    """A text is held when the sources hold every number, and every word - a description's sentence may reword one word in four, never a
    name or a number (a paraphrase, not an addition)."""
    if chk["numbers_unheld"]:
        return False
    if not sentence:
        return not chk["unheld"]
    if chk["names_unheld"]:
        return False
    n = sum(1 for k, _ in chk["tokens"] if k == "w")
    u = len(chk["unheld"])
    return u <= 1 and (n == 0 or u / n <= 0.25)


def _cover(chks: list, cited: list) -> list:
    """The sources to name: the cited ones that hold part of the value, then - in SOURCE_ORDER - the others needed for the rest."""
    need = {t for c in chks for t in c["held_by"]}
    by = {}
    for c in chks:
        for t, who in c["held_by"].items():
            for s in who:
                by.setdefault(s, set()).add(t)
    out = [s for s in cited if by.get(s)]
    left = need - set().union(*(by[s] for s in out)) if out else set(need)
    order = [s for s in SOURCE_ORDER if s in by] + sorted(s for s in by if s not in SOURCE_ORDER)
    while left:
        best = max(order, key=lambda s: len(by[s] & left), default=None)
        if best is None or not by[best] & left:
            break
        out.append(best); left -= by[best]
    return out


def _items(field: str, value) -> tuple:
    """The parts a value is rebuilt from: (parts, join). A keyword list item by item; a subject term by term (its precisions apart); a technique's or a
    school's items; a description's sentences; any other field whole."""
    if field == "keywords":
        return ([str(v) for v in value] if isinstance(value, list) else [x.strip() for x in re.split(r"\s*[;,]\s*", str(value)) if x.strip()]), None
    text = _as_text(value).strip()
    if field == "description":
        return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()], " "
    if field in ("technique", "school"):
        return [x.strip() for x in re.split(r"\s*;\s*", text) if x.strip()], " ; "
    return [text], None


def _subject_rebuilt(text: str, pools: dict) -> tuple:
    """A subject in the national catalogue's index form, « portrait (fillette, en pied) ; paysage (colline) », keeping the terms and precisions held."""
    kept, dropped, chks = [], [], []
    for term in [t.strip() for t in str(text).split(";") if t.strip()]:
        m = re.match(r"^(.*?)\s*\((.*)\)\s*$", term)
        head, quals = (m.group(1), [q.strip() for q in m.group(2).split(",") if q.strip()]) if m else (term, [])
        ch = _check_text(head, "subject", pools)
        if not _held(ch, "subject"):
            dropped += ch["unheld"] or [head]; continue
        chks.append(ch)
        ok = []
        for q in quals:
            cq = _check_text(q, "subject", pools)
            if _held(cq, "subject"):
                ok.append(q); chks.append(cq)
            else:
                dropped += cq["unheld"] or [q]
        kept.append(head + (f" ({', '.join(ok)})" if ok else ""))
    return " ; ".join(kept), dropped, chks


def held_by_sources(data: dict, notice: dict, results: dict, outs=()) -> dict:
    """v0.9.0 - rules 1 and 17 in code (the section's head says what). Changes data['proposal'] in place; returns {field: what was done}."""
    prop = data.get("proposal") or {}
    passages = source_passages(notice, results or {}, outs)
    pools = {s: _pool(t) for s, t in passages.items()}
    nat = ((results or {}).get("catalogue_national") or {}).get("match") or {}
    nat_rec = national_fields(nat)
    done = {}
    for f in FIELDS_OUT:
        spec = prop.get(f)
        if not isinstance(spec, dict) or blank(spec.get("value")) or spec.get("gap") or spec.get("derived"):
            continue
        if f == "inscription" and spec.get("read_from") == "photograph":
            continue                                           # rebuilt from its placed readings, marked to confirm (inscriptions_read)
        photo_only = bool(spec.pop("photo_only", False))       # photo_never_sets: the photograph was its only source
        raw = [source_key(s) for s in spec.get("source_fields") or [] if str(s).strip()]
        cited = []
        for s in raw:
            for x in ([k for k in passages if k in notice] if s in WHOLE_NOTICE else [s]):
                if x not in cited and x not in ("photograph", "comparable_objects"):
                    cited.append(x)
        value = spec["value"]
        parts, join = _items(f, value)
        if f == "subject":
            rebuilt, dropped, chks = _subject_rebuilt(_as_text(value), pools)
            whole = not dropped
        else:
            chks = [_check_text(p, f, pools) for p in parts]
            oks = [_held(c, f, sentence=(f == "description")) for c in chks]
            if f == "description" and sum(len(c["unheld"]) for c in chks) > 2:   # one reworded word a sentence, two in all at most
                oks = [ok and not c["unheld"] for c, ok in zip(chks, oks)]
            whole = all(oks)
            dropped = [w for c, ok in zip(chks, oks) if not ok for w in (c["unheld"] or [])]
            if f == "keywords":
                dropped = [p for p, ok in zip(parts, oks) if not ok]
            kept_parts = [p for p, ok in zip(parts, oks) if ok]
            chks = [c for c, ok in zip(chks, oks) if ok]
            rebuilt = (kept_parts if f == "keywords" else (join or " ").join(kept_parts)) if kept_parts else None
        srcs = _cover(chks, cited) if whole else []
        if whole and srcs:
            if srcs != cited:
                was = list(spec.get("source_fields") or []) or (["photograph"] if photo_only else [])
                spec["source_fields"] = srcs
                if photo_only:
                    _note(spec, "la photographie n'est pas une source de ce champ (règle 11) ; la valeur se lit dans " + ", ".join(srcs),
                          "the photograph is no source for this field (rule 11); the value is read in " + ", ".join(srcs))
                else:
                    _note(spec, "source corrigée : la valeur se lit dans " + ", ".join(srcs), "source corrected: the value is read in " + ", ".join(srcs))
                done[f] = {"action": "recited", "was": was, "now": srcs}
            _citation(spec, nat)
            continue
        if whole and not photo_only:                           # nothing to check against (no word or number that says something)
            continue
        words = ", ".join(dict.fromkeys(str(w) for w in dropped))[:160]
        own = OWN_FIELD.get(f)
        if own and not blank(notice.get(own)):
            fallback, fsrc = notice.get(own), [own]
        elif NATIONAL_FIELD.get(f) and not blank(nat_rec.get(NATIONAL_FIELD[f])):
            fallback, fsrc = nat_rec.get(NATIONAL_FIELD[f]), ["national_catalogue"]
        else:
            fallback, fsrc = None, None
        was = value if isinstance(value, list) else str(value)[:300]
        try:
            conf = round(min(float(spec.get("confidence")), 0.7), 2)
        except (TypeError, ValueError):
            conf = 0.5
        if fallback is not None:
            spec.update({"value": fallback, "source_fields": fsrc, "confidence": conf, "rebuilt": "source"})
            spec.pop("value_en", None)
            if photo_only:
                _note(spec, f"la photographie n'est pas une source de ce champ (règle 11) : repris tel qu'écrit dans la source ({fsrc[0]})",
                      f"the photograph is no source for this field (rule 11): taken as written from the source ({fsrc[0]})")
            else:
                _note(spec, f"repris tel qu'écrit dans la source ({fsrc[0]}) : la proposition ajoutait « {words} »",
                      f"taken as written from the source ({fsrc[0]}): the proposal added « {words} »")
            _citation(spec, nat)
            done[f] = {"action": "rebuilt from the source", "source": fsrc[0], "added": words, "was": was}
        elif rebuilt:
            en = spec.get("value_en")
            spec.update({"value": rebuilt, "source_fields": _cover(chks, cited), "confidence": conf, "rebuilt": "parts"})
            if f == "keywords" and isinstance(en, list) and isinstance(value, list) and len(en) == len(value):
                spec["value_en"] = [e for e, p in zip(en, parts) if p in rebuilt]
            else:
                spec.pop("value_en", None)
            _note(spec, ("la photographie n'est pas une source de ce champ (règle 11) ; " if photo_only else "")
                  + f"ramené à ce que les sources donnent ; écarté faute de source : {words}",
                  ("the photograph is no source for this field (rule 11); " if photo_only else "")
                  + f"brought back to what the sources give; set aside for want of a source: {words}")
            _citation(spec, nat)
            done[f] = {"action": "rebuilt from the parts held", "dropped": words, "was": was}
        else:
            only_comparable = "comparable_objects" in raw and not cited
            key = "photograph" if photo_only else ("comparable" if only_comparable else
                                                   ("unsupported" if not any(c["held_by"] for c in [_check_text(p, f, pools) for p in parts]) else "embellished"))
            fr, en = PHOTO_REASONS.get(f, _GUARD_OTHER) if photo_only else SOURCE_REASONS[key]
            _gap(spec, fr.format(w=words), en.format(w=words))
            done[f] = {"action": "gap", "why": key, "added": words, "was": was}
    if done:
        data["sources_check"] = {"code": CODE_VERSION, "fields": done}
    return done


def _citation(spec: dict, nat: dict) -> None:
    """The national record's citation travels with a value that names it - and only with such a value."""
    if "national_catalogue" in (spec.get("source_fields") or []) and nat:
        cit = nat.get("citation") or {}
        spec["citation"] = {"source": cit.get("source", "joconde"), "ref": cit.get("ref") or nat.get("ref"), "url": cit.get("url"), "holder": nat.get("holder"),
                            "licence": cit.get("licence"), **({"chosen_by": nat["chosen_by"]} if nat.get("chosen_by") else {})}
    elif "national_catalogue" not in (spec.get("source_fields") or []):
        spec.pop("citation", None)


REASONING_EFFORTS = ("minimal", "low", "medium", "high")


def reasoning_effort():
    """v0.8.1 (unit 17): FOLIO_REASONING_EFFORT - minimal | low | medium | high; unset (or anything else) leaves the model's own default."""
    v = os.environ.get("FOLIO_REASONING_EFFORT", "").strip().lower()
    return v if v in REASONING_EFFORTS else None


def model_tools_setting() -> str:
    """v0.8.1 (unit 17): FOLIO_MODEL_TOOLS - "all" (default: the model may call the tools again) or "none" (the lookups already in the
    prompt only - no round trip). The Foundry agent keeps its tools either way: its registered definition carries them."""
    return "none" if os.environ.get("FOLIO_MODEL_TOOLS", "").strip().lower() in ("none", "off", "0", "false", "no") else "all"


async def _run(agent, message, effort):
    """v0.8.1: one model run. With a reasoning effort set it travels as the framework's run options (options=, or additional_properties=
    in older previews); a build or a service that refuses it is said in one line and the run goes ahead without it."""
    if not effort:
        return await agent.run(message)
    for kw in ({"options": {"reasoning_effort": effort}}, {"additional_properties": {"reasoning_effort": effort}}):
        try:
            return await agent.run(message, **kw)
        except TypeError:
            continue
        except Exception as ex:
            if "reasoning" not in str(ex).lower():
                raise
            print(f"  Folio: the model refused the reasoning effort ({type(ex).__name__}: {str(ex)[:120]}) - running without it", flush=True)
            return await agent.run(message)
    print("  Folio: this agent_framework build takes no run options - the reasoning effort is not applied", flush=True)
    return await agent.run(message)


async def propose(notice, feedback: str | None = None, image: bytes | None = None, national_ref: str | None = None, chosen_by: str = ""):
    t_start = time.perf_counter()  # v0.8.1: the parts of the time, in data["timings"]
    effort, model_tools = reasoning_effort(), model_tools_setting()
    results, used = lookups_for(notice, national_ref, chosen_by)
    t_lookups = time.perf_counter() - t_start
    if image:                                                   # v0.8.0: and the inscriptions it shows (rule 16)
        used.append({"tool": "photograph", "query": str(notice.get("ref")), "by": "pre",
                     "en": f"the photograph ({len(image) // 1024} KB) - read for what is written or marked on the object (the inscriptions, with their place, to confirm) and nothing else: never the description, the technique or the subject, never the author, the date or the title",
                     "fr": f"la photographie ({len(image) // 1024} Ko) - lue pour ce qui est écrit ou marqué sur l'objet (les inscriptions, avec leur place, à confirmer) et rien d'autre : jamais la description, la technique ni le sujet, jamais l'auteur, la date ni le titre"})
    calls: list = []
    outs: list = []                                             # v0.9.0: what the model's own lookups returned (the source check reads them)
    agent_tools = [_recorded(f, calls, outs) for f in tools.TOOLS]
    context = "Notice brute (JSON) :\n" + json.dumps(notice, ensure_ascii=False, indent=1)
    context += "\n\nRésultats des outils (référentiels du musée) :\n" + json.dumps(results, ensure_ascii=False, indent=1, default=str)
    if feedback:
        context += "\n\nMotif donné par une personne :\n" + str(feedback).strip()
    if national_ref:
        context += f"\n\nUne personne a désigné la notice nationale {national_ref} comme étant cet objet : ses champs (date, technique, dimensions, description, sujet) sont à proposer avec cette référence (règle 13, cas 'match')."
    prompt = ("Propose la notice améliorée pour l'objet " + str(notice.get("ref")) + " (« " + str(notice.get("title") or "") + " »). "
              "La notice brute et les résultats des outils sont dans tes instructions, section DONNÉES DE CETTE NOTICE."
              + (" Une photographie de l'objet est jointe à ce message." if image else " Aucune photographie n'est jointe."))
    prompt_full = context + "\n\n" + prompt                     # kept for the transcript
    # v0.6.0: the routes, in order - the first that answers wins, every failure is one line in the log, the last failure raises.
    #   hosted   the agent registered in the Foundry project (only when FOLIO_AGENT_ID is set on the host)
    #   gateway  through API Management with the subscription key (only when APIM_GATEWAY_URL is set) - else "direct"
    #   direct   the model deployment by identity (v0.2.1's fallback when the gateway hop fails)
    gateway_set = bool(os.environ.get("APIM_GATEWAY_URL"))
    routes = ([("hosted", {"hosted": True})] if folio_agent.hosted() else []) + \
             [("gateway" if gateway_set else "direct", {})] + ([("direct", {"use_gateway": False})] if gateway_set else [])
    result = None
    t_model = time.perf_counter()
    for i, (label, opts) in enumerate(routes):
        try:
            tools_here = agent_tools if (model_tools == "all" or label == "hosted") else None   # v0.8.1: FOLIO_MODEL_TOOLS=none - no round trip
            agent = build_agent(agent_tools=tools_here, context=context, **opts)
            if label == "hosted" and image is not None and folio_agent.photograph_on() and hasattr(agent, "picture"):
                agent.picture = image                              # unit 18: the Foundry agent gets the photograph itself (FOLIO_AGENT_PHOTOGRAPH)
                message = prompt
                print(f"  Folio: calling the model ({label}) with the request and the photograph ({len(image) // 1024} KB)", flush=True)
            else:
                message = _image_message(prompt, image)            # v0.5.1: a FRESH message per route - the framework may consume the first
            if not (label == "hosted" and getattr(agent, "picture", None) is not None):
                print(f"  Folio: calling the model ({label}) with {_describe(message)}", flush=True)
            try:
                result = await _run(agent, message, effort)
            except Exception as ex:                               # v0.4.1: ANY refusal of the picture message -> text only (was TypeError/ValueError;
                if image is None:                                 # the live build raised AttributeError and the object was retried for ever)
                    raise
                print(f"  Folio: this agent_framework build did not accept the picture message ({type(ex).__name__}: {str(ex)[:120]}) - text only", flush=True)
                image = None; message = prompt
                result = await _run(agent, message, effort)
            if label == "hosted" and getattr(agent, "picture_refused", False):
                image = None                                       # unit 18: the service refused it - the run went text only, so nothing came from the photograph
            RUNTIME["name"] = f"foundry-agent:{folio_agent.AGENT_ID}" if label == "hosted" else label
            if label == "hosted" and folio_agent.LAST_PATH and not RUNTIME.get("said"):
                print(f"  Folio: hosted agent {folio_agent.AGENT_ID} ({folio_agent.LAST_PATH})", flush=True); RUNTIME["said"] = True
            break
        except Exception as ex:
            if i == len(routes) - 1:
                raise
            # the next route must still get the object its proposal; the failed hop is a line to fix, not a dead demo
            print(f"  Folio: {label} failed ({type(ex).__name__}: {str(ex)[:300]}) - trying {routes[i + 1][0]}", flush=True)
    t_model = time.perf_counter() - t_model
    text = result.text if hasattr(result, "text") else str(result)
    t_retry, retried = 0.0, False
    try:
        try:
            data = parse_json(text)
        except Exception:
            retried = True
            t_r = time.perf_counter()
            retry = await _run(agent, "Ta réponse n'était pas un JSON valide. Renvoie UNIQUEMENT l'objet JSON demandé, rien d'autre.", effort)
            text = retry.text if hasattr(retry, "text") else str(retry)
            t_retry = time.perf_counter() - t_r
            data = parse_json(text)
    finally:
        if isinstance(agent, folio_agent.HostedRun):              # unit 57: the agent run is over - deleted with AGENT_DELETE_CONVERSATIONS (production),
            agent.close_later()                                    # in the background: the proposal never waits for it
    t_post = time.perf_counter()
    # minimal schema check - the event must be well-formed even if the model drifted
    data.setdefault("proposal", {})
    for f in FIELDS_OUT:                                       # v0.7.0: a field the model left out is a gap with its own reason (was "not proposed")
        data["proposal"].setdefault(f, {"value": None, "confidence": 0.0, "rationale": GAP_REASONS[f][0], "rationale_en": GAP_REASONS[f][1], "source_fields": []})
    flags = []
    for fl in data.get("data_quality_flags") or []:          # v0.1 shape {code, fr, en}; tolerate a plain string from an older answer
        if isinstance(fl, dict):
            flags.append({"code": str(fl.get("code") or "other"), "fr": str(fl.get("fr") or fl.get("en") or ""), "en": str(fl.get("en") or fl.get("fr") or "")})
        elif fl:
            flags.append({"code": "other", "fr": str(fl), "en": str(fl)})
    data["data_quality_flags"] = flags
    for f in FIELDS_OUT:
        spec = data["proposal"][f]
        if not isinstance(spec, dict):
            spec = data["proposal"][f] = {"value": spec, "confidence": 0.5, "rationale": "", "source_fields": []}
        if not spec.get("rationale_en"):
            spec["rationale_en"] = spec.get("rationale")
        # v0.5: a field with no value is a GAP - said in both languages, never left silent; a value without a source is not allowed
        # v0.7.0: a placeholder (« — », no letter or digit) is no value either, and a gap the model gave no reason for gets its field's own
        if isinstance(spec.get("value"), list):
            spec["value"] = [v for v in spec["value"] if not blank(v)]
        if blank(spec.get("value")):
            spec["value"] = None; spec["gap"] = True; spec["confidence"] = 0.0; spec.pop("value_en", None)
            if blank(spec.get("rationale")):
                spec["rationale"], spec["rationale_en"] = GAP_REASONS[f]
            spec.setdefault("gap_fr", spec.get("rationale") or GAP_REASONS[f][0])
            spec.setdefault("gap_en", spec.get("rationale_en") or GAP_REASONS[f][1])
        else:
            spec.pop("gap", None)
    nat = results.get("catalogue_national") or {}
    if not nat.get("match"):                                  # v0.5.4: no single national record -> nothing may be proposed from "national_catalogue" (the model is told; this makes sure)
        why_fr = (f"{len(nat['ambiguous'])} notices du catalogue national portent ce titre et cet auteur : une personne doit dire laquelle est cet objet" if nat.get("ambiguous")
                  else "le catalogue national n'a pas répondu à temps : une personne fournit ce champ, ou demande une nouvelle proposition" if nat.get("timed_out")
                  else "aucune notice du catalogue national ne correspond : une personne devra fournir ce champ")
        why_en = (f"{len(nat['ambiguous'])} national-catalogue records carry this title and this maker: a person must say which one is this object" if nat.get("ambiguous")
                  else "the national catalogue did not answer in time: a person supplies this field, or asks for a new proposal" if nat.get("timed_out")   # v0.8.2
                  else "no national-catalogue record matches: a person supplies this field")
        for f in FIELDS_OUT:
            spec = data["proposal"].get(f)
            if isinstance(spec, dict) and spec.get("source_fields") == ["national_catalogue"] and spec.get("value") not in (None, "", []):
                spec.update({"value": None, "gap": True, "confidence": 0.0, "gap_fr": why_fr, "gap_en": why_en, "rationale": why_fr, "rationale_en": why_en})
    if nat.get("match"):                                      # the citation travels with every field proposed from the national record
        cit = nat["match"].get("citation") or {}
        for f in FIELDS_OUT:
            spec = data["proposal"][f]
            if "national_catalogue" in (spec.get("source_fields") or []):
                spec["citation"] = {"source": cit.get("source", "joconde"), "ref": cit.get("ref") or nat["match"].get("ref"), "url": cit.get("url"), "holder": nat["match"].get("holder"), "licence": cit.get("licence"),
                                    **({"chosen_by": nat["match"]["chosen_by"]} if nat["match"].get("chosen_by") else {})}
    data["needs_human"] = True
    # v0.3: the authority on the author field (deterministic - from the museum's list, not from the model's memory) and the record
    # of what was looked up, pre-call and by the model
    auth = authority_for(notice, results)
    spec = data["proposal"].get("author_display")
    if auth and isinstance(spec, dict):
        spec["authority"] = auth
    dn = results.get("datation") or {}
    spec = data["proposal"].get("date_normalised")
    if isinstance(spec, dict) and dn.get("earliest") is not None:
        spec["range"] = {"earliest": dn.get("earliest"), "latest": dn.get("latest"), "precision": dn.get("precision"), "display_en": dn.get("display_en"), "display_fr": dn.get("display_fr")}
    guard = photo_never_sets(data, notice, calls, results)     # v0.8.0: a signature or an inscribed date never sets the author, the date or the title
    ins = inscriptions_read(data, notice, image is not None)   # v0.8.0: rule 16 - only placed readings, never guessed, the uncertain ones said (image: what was sent)
    if guard or ins:
        print("  Folio: inscriptions - " + "; ".join([f"{k} {v}" for k, v in ins.items()] + [f"{k}: {v}" for k, v in guard.items()]), flush=True)
    bar = bar_v2_form(data, notice, results)                   # v0.7.0: the period from the date, the author's life dates - in code, from sources in hand
    if bar:
        print("  Folio: Bar v2's form - " + "; ".join(f"{k} {v.get('value')!r}" for k, v in bar.items()), flush=True)
    held = held_by_sources(data, notice, results, outs)        # v0.9.0: each value held by the source it names - else rebuilt from the sources, or a gap
    if held:
        print("  Folio: sources - " + "; ".join(f"{k} {v['action']}" + (f" ({v['why']})" if v.get("why") else "") for k, v in held.items()), flush=True)
    data["tools_used"] = used + calls
    data["feedback"] = str(feedback).strip() if feedback else None
    data["runtime"] = RUNTIME["name"]                          # v0.6.0: which route produced this proposal
    seen = data.get("image_seen")
    if image and isinstance(seen, dict) and (seen.get("en") or seen.get("fr")):
        data["image_seen"] = {"fr": str(seen.get("fr") or seen.get("en")), "en": str(seen.get("en") or seen.get("fr"))}
    else:
        data["image_seen"] = None
    end = time.perf_counter()
    each_s, total_s = tools.lookup_limits()
    data["timings"] = {"total_s": round(end - t_start, 2), "lookups_s": round(t_lookups, 2), "lookup": dict(LOOKUP_TIMES),
                       "lookups_timed_out": list(LOOKUPS_TIMED_OUT), "lookup_limits": {"each_s": each_s, "total_s": total_s}, "code": CODE_VERSION,   # v0.8.2
                       "model_s": round(t_model, 2), "json_retry_s": round(t_retry, 2), "json_retried": retried, "after_model_s": round(end - t_post, 3),
                       "model_tool_calls": len(calls), "route": RUNTIME["name"], "reasoning_effort": effort, "model_tools": model_tools}
    return data, text, prompt_full


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", help="objectId (Joconde ref or SYN-00nn)")
    ap.add_argument("--pick", choices=["data-quality"], help="choose a known interesting record instead of --ref")
    ap.add_argument("--dry-run", action="store_true", help="print and save the transcript; write no event")
    args = ap.parse_args()
    ref = args.ref or (KNOWN_DATA_QUALITY[0] if args.pick else None)
    if not ref:
        ap.error("give --ref <objectId> or --pick data-quality")

    container = get_container(create=False)
    notice, events = notice_for(container, ref)
    print("=== NOTICE AS RECEIVED ===")
    print(json.dumps(notice, ensure_ascii=False, indent=1))

    feedback = latest_request(events).get("reason")
    image = image_for(ref) if notice.get("has_image") else None
    data, raw, prompt = asyncio.run(propose(notice, feedback, image))
    if data.get("image_seen"):
        print("  Folio saw:", data["image_seen"]["en"])
    print("\n=== FOLIO PROPOSES (model:", DEPLOYMENT, "prompt:", PROMPT_VERSION, "runtime:", data.get("runtime"), ") ===")
    for u in data.get("tools_used") or []:
        print(f"  looked up [{u['by']}]: {u['en']}")
    for f in FIELDS_OUT:
        p = data["proposal"][f]
        print(f"  {f:16} conf={float(p.get('confidence') or 0):.2f}  {json.dumps(p.get('value'), ensure_ascii=False)[:90]}")
        print(f"  {'':16} why: {str(p.get('rationale'))[:120]}")
    print("  data_quality_flags:", [f"{fl['code']}: {fl['en']}" for fl in data["data_quality_flags"]] or "none")
    print("  needs_human:", data["needs_human"], "(always - level 2)")

    # transcript = evidence
    os.makedirs(os.path.join(HERE, "transcripts"), exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    tpath = os.path.join(HERE, "transcripts", f"folio-v0-{ref}-{stamp}.md")
    with open(tpath, "w", encoding="utf-8") as f:
        f.write(f"# Folio v0 transcript - {ref} - {stamp}\n\nmodel: {DEPLOYMENT} · prompt: {PROMPT_VERSION} · endpoint: {AOAI_ENDPOINT}\n\n")
        f.write("## Instructions\n\n```\n" + INSTRUCTIONS + "\n```\n\n## Prompt\n\n```\n" + prompt + "\n```\n\n## Raw answer\n\n```\n" + raw + "\n```\n")
    print(f"\ntranscript saved: {tpath}")

    if args.dry_run:
        print("dry run: no event written")
        return
    seq = max(int(e.get("seq") or 0) for e in events) + 1
    event = {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "MetadataProposed", "ts": now_iso(), "actor": ACTOR,
             "payload": {"proposal": data["proposal"], "data_quality_flags": data["data_quality_flags"], "needs_human": True,
                         "tools_used": data.get("tools_used") or [], "feedback": data.get("feedback"), "image_seen": data.get("image_seen"),
                         "proposedBy": AGENT_ID, "promptVersion": PROMPT_VERSION, "model": DEPLOYMENT, "runtime": data.get("runtime") or "direct",
                         "archive_entry": bool(notice.get("registre_inventaire")),       # 16 Oct 2026: the notice carried the object's register line (M1, inputs b)
                         "source_record_id": ref, "transcript_file": os.path.relpath(tpath, REPO_ROOT)}}
    container.create_item(event)                                           # 8 Oct night (Z2): create, never upsert - the ledger is append-only
    print(f"event written: {event['id']}  type=MetadataProposed  seq={seq}  -> visible in Data Explorer (museum > events, filter objectId = '{ref}')")
    print("next: python load_events.py --replay   (the object's status becomes PROPOSED)  ·  python project_research.py --ref", ref)


if __name__ == "__main__":
    main()
