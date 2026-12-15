"""MNAR Workbench — v4 (D-09; v2 skeleton + FR/EN + cartel look 28 Sept; v3 editorial look, night theme, cards, tabs, register;
v4: filters as one-click chips, table that never clips, cache-busted stylesheet, header and tab polish).
v5.5 30 Sept: the object page shows ADR-013's three lanes (cataloguing · rights · provenance) beside the record, a
"what happens next" box names who must act, the rights decision reads in the reader's language, and the Proposals tab
is each role's in-tray (?lane=cat|rights|prov|any).
v5.7 1 Oct: the decision screen (E-04, first half) — the Workbench writes events. A curator validates a record (accept as is,
or edit then validate), a documentation officer accepts or edits for the curator, either sends a proposal back; the rights
officer confirms or overrides Cachet's decision (reason required); the curator reads or flags a provenance watch. Every
action is one event with the signed-in person as actor; the allow-list never includes Published (the saga's, E-06).
v5.8 1 Oct: the intake page /objects/new (E-04b, demo beat 1) — a documentation officer registers a newly digitised object
(label fields, archive note, optional photograph) → ObjectRegistered + MetadataImported (+ MediaAttached) +
AssistantsRequested, all in the person's name; the photograph goes to the images container. Until the agent host (E-02)
listens for AssistantsRequested, `python src/agents/demo_set.py --add <ref>` runs the assistants on it.
v5.9 1 Oct: corrections after a decision — nothing is edited in place, a correction is a new signed event that supersedes the
old one: "Correct the record" on a validated (or published) record → RecordEdited {decision: correction, reason} + a new
RecordValidated in one go (the later validation counts; on a published record the publishing sequence re-runs — E-06);
"Decide again" on rights (a new RightsDetermined by a person) and "Review again" on provenance (a new ProvenanceReviewed).
Tracker D-09 · ADR-007 · design-notes/folio-cataloguing-agent.md

What this version does
  /health           liveness for Container Apps and the demo checklist (anonymous)
  /                 signed-in home: who you are, your role(s), the object queue
  /objects          the queue: objects folded from the event store (CQRS read model, rebuilt on request, cached)
  /objects/{ref}    one object: the record, the proposal(s) beside it, the event history. v5.35.2: the latest proposal is reviewed in place -
                    its fields are boxes under the diff, a declared gap an empty box with the assistant's reason (POST /objects/{ref}/cataloguing)
  /api/objects/{ref}/working   (v5.33) what the object page asks every 3 s while the assistants work on it: the latest event
                    number and whether a run is still open, from the object's own events (one small query; signed in; no-store)
  /objects/{ref}/catalogue   (v5.35) catalogue by hand an object with no proposal: the photograph - and its archive entry (register
                    line), when it has one - beside the fields of the M1 bar, a reason for each field left empty; Validate writes
                    one RecordValidated in the person's name. v5.35.1: the fields are Bar v2's - Folio's eleven, under the record's names
  /lang/{fr|en}     language switch (session; UI labels only — the records stay in their original language)
  /theme/{light|dark}, /view/{table|cards}   display preferences (session; no script anywhere in the app)
  /events           the register: latest events across the collection, newest first
  /images/{ref}/{thumb|original}   the object's photograph from the museum's own `images` container (staff only; v5)
  /objects/{ref}/licence/{n}/sign   (v5.36) sign a paid licence with the licensee's billing details - LicenceIssued and InvoiceIssued
                    in one request - or issue the invoice of a paid licence signed without one (POST .../licence/{n}/invoice)
  /objects/{ref}/invoice/{no}   (v5.36) the invoice as issued, in French with English beside it, ready to print; POST .../payment
                    records a payment once, even if the form is posted twice
  /sources          (v5.37, unit 14) the research sources Trace consults: every source (name, kind, status, last test, findings), Joconde
                    "built in"; add a website's search link or an uploaded list, Test it, save it on trial; the head of collections trusts
                    or switches off. POST /sources/test · /sources/{id}/save · /retest · /trust · /off. GET /sources/allowed-sites.json
                    (anonymous): the allowed-sites list the gateway's generic fetch operation enforces
  /objects/{ref}/loan/{n}/agreement, /partnerships/{id}/agreement   (v5.41.3, unit 48) the signed agreement's PDF, uploaded with
                    the loan's terms or the partnership: staff in the loan roles only, as an attachment; ?v=N for an earlier version
  /login, /logout   Microsoft Entra ID sign-in (OpenID Connect, authorization code flow) against the app registration
                    "MNAR Workbench"; app roles Curator / HeadOfCollections / RightsOfficer / DocumentationOfficer / Admin

What it deliberately does NOT do yet: approve / edit / reject — no event is written by this app.
It READS the event store through the user-assigned managed identity id-agents (Cosmos DB Built-in Data Contributor,
assigned 23 Sept) — no connection string, no key, anywhere. Locally it uses DefaultAzureCredential (az login).

Configuration (environment variables — Container Apps "Environment variables", none secret except the client secret,
which lives in Key Vault and is referenced, never typed):
  ENTRA_TENANT_ID        00000000-0000-0000-0000-000000000000
  ENTRA_CLIENT_ID        00000000-0000-0000-0000-000000000011   (MNAR Workbench)
  ENTRA_CLIENT_SECRET    from Key Vault (secretref) — see the portal steps
  REDIRECT_URI           https://<app fqdn>/auth/callback
  SESSION_SECRET         random 32+ chars (secretref)
  COSMOS_ENDPOINT        https://cosmos-museum-demo-frc.documents.azure.com:443/
  AZURE_CLIENT_ID        client id of id-agents (afbe2fb7-…) — tells DefaultAzureCredential which UAMI to use
  AUTH_MODE              "entra" (default) | "persona" (the fallback switcher, labelled 'simulated sign-in' — B-09)
  DEFAULT_LANG           "fr" (default) | "en" — the UI language before the user clicks FR | EN (remembered per browser session)
  PAGE_SIZE              rows per page in the queue (50)
  VISITOR_LOG_WORKSPACE_ID  (v5.26, optional) the Log Analytics workspace ID (customerId) where the visitor guide writes its
                         journal; with it, the museum board's visitor box shows the guide's own counts (id-agents needs
                         "Log Analytics Data Reader" on that workspace). Without it, the box says where the counts are.
  DOCUMENTS_ACCOUNT_URL  (v5.41.3, unit 48) the storage account of the signed agreements - the images account by default (the
                         demonstration's one account); production gives the agreements an account of their own (documents.bicep)
  DOCUMENTS_CONTAINER    "documents" (default) - private, identity only; the Workbench's identity writes and reads it
  APPLICATIONINSIGHTS_CONNECTION_STRING  (v5.41.4) the request traces: a Key Vault reference set by infra/app-telemetry.ps1 -Apply;
                         without it, nothing is sent. What leaves: each request's route template, method, status and duration
"""
from __future__ import annotations
import os, json, re, time, threading, secrets, datetime, unicodedata
from typing import Any
from fastapi import FastAPI, Request, HTTPException, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from . import i18n
from . import content_check as CC  # v5.38: the content check at intake
from . import bulk_intake as BULK   # v5.41 (unit 46): the bulk intake engine - the Import page and the intake job
from . import agreements as AG      # v5.41.3 (unit 48): the signed agreement - the PDF's rules, its fingerprint, where it is kept, how it is served
try:                                # v5.41.4 (21 Oct 2026): the request traces - src/agents/app_telemetry.py, copied into the image by deploy-workbench.ps1
    from . import app_telemetry as telemetry
except ImportError:
    try:
        import app_telemetry as telemetry      # a run with src/agents on the path (the offline tests, a developer's machine)
    except ImportError:                        # an image without the module: the Workbench runs as before, telemetry off
        telemetry = None

APP_NAME = "MNAR Workbench"
TENANT = os.environ.get("ENTRA_TENANT_ID", "00000000-0000-0000-0000-000000000000")
CLIENT_ID = os.environ.get("ENTRA_CLIENT_ID", "00000000-0000-0000-0000-000000000011")
CLIENT_SECRET = os.environ.get("ENTRA_CLIENT_SECRET", "")
REDIRECT_URI = os.environ.get("REDIRECT_URI", "http://localhost:8000/auth/callback")
AUTH_MODE = os.environ.get("AUTH_MODE", "entra")
COSMOS_ENDPOINT = os.environ.get("COSMOS_ENDPOINT", "https://cosmos-museum-demo-frc.documents.azure.com:443/")
COSMOS_DATABASE = os.environ.get("COSMOS_DATABASE", "museum")
COSMOS_CONTAINER = os.environ.get("COSMOS_CONTAINER", "events")
IMAGES_ACCOUNT_URL = os.environ.get("IMAGES_ACCOUNT_URL", "https://stmuseumdemo002.blob.core.windows.net")  # private endpoint inside the VNet
IMAGES_CONTAINER = os.environ.get("IMAGES_CONTAINER", "images")   # filled by data/mirror_images.py; id-agents = Storage Blob Data Reader
DOCUMENTS_ACCOUNT_URL = os.environ.get("DOCUMENTS_ACCOUNT_URL", "").strip() or IMAGES_ACCOUNT_URL   # v5.41.3 (unit 48): the signed agreements' account
DOCUMENTS_CONTAINER = os.environ.get("DOCUMENTS_CONTAINER", "").strip() or AG.CONTAINER             # 'documents': private, never public, never indexed
ROLES = ["Curator", "HeadOfCollections", "RightsOfficer", "DocumentationOfficer", "Admin"]
PERSONAS = {  # fallback only (AUTH_MODE=persona) — the three demo users that exist in the tenant
    "samir":   {"name": "Samir Benhamou",   "roles": ["DocumentationOfficer"]},
    "margaux": {"name": "Margaux Delaunay", "roles": ["Curator"]},
    "julien":  {"name": "Julien Costa",     "roles": ["RightsOfficer"]},
    "claire":  {"name": "Claire Moreau",    "roles": ["VisitorServices"]},   # v5.18 - Service des publics: writes and validates practical information
    "helene":  {"name": "Hélène Garnier",   "roles": ["HeadOfCollections"]},   # v5.37 (unit 14) - the head of collections: trusts a research source or switches it off
}

app = FastAPI(title=APP_NAME, docs_url=None, redoc_url=None)
app.add_middleware(SessionMiddleware, secret_key=os.environ.get("SESSION_SECRET", secrets.token_hex(32)),
                   https_only=REDIRECT_URI.startswith("https"), same_site="lax")
BASE = os.path.dirname(__file__)
templates = Jinja2Templates(directory=os.path.join(BASE, "templates"))
app.mount("/static", StaticFiles(directory=os.path.join(BASE, "static")), name="static")
templates.env.globals.update({"label": i18n.label, "initials": i18n.initials, "conf_class": i18n.conf_class,
                              "as_text": i18n.as_text, "RECORD_FIELDS": i18n.RECORD_FIELDS})
templates.env.filters["ts"] = i18n.fmt_ts
templates.env.filters["sep"] = i18n.sep          # "ESTAMPE;ARTS GRAPHIQUES" → "ESTAMPE · ARTS GRAPHIQUES"
templates.env.filters["actor"] = i18n.actor_name  # {"type":"agent","display":"Folio…"} → "Folio…"
templates.env.filters["actor_kind"] = i18n.actor_kind
PAGE_SIZE = int(os.environ.get("PAGE_SIZE", "50"))


DEFAULT_LANG = i18n.norm_lang(os.environ.get("DEFAULT_LANG", "fr"))   # fixed default, never guessed from the browser
VERSION = "v5.42.11 · 26 Oct 2026 · le nom Lantern (unité 74) : l'en-tête et l'onglet du navigateur nomment le produit, Lantern à côté de l'Espace de travail, sur chaque page et sur la page de connexion ; le musée garde son nom et sa marque là où l'application les montre (Lantern nomme l'outil, le musée nomme le lieu) · v5.42.10 · 26 Oct 2026 · les licences (unité 70) : le délai de la demande à la licence se lit par voie, celle de l'assistant (accès ouvert) et celle d'une personne (au barème), chacune la vraie médiane de ses propres licences avec leur nombre ; un seul chiffre sur les deux voies lisait « 0,0 h » quand une des deux licences avait pris 46,5 h · v5.42.9 · 26 Oct 2026 · les licences (unité 68) : une demande en attente qui ne se signe pas (non concédable en l'état, accord du déposant ou de la personne requis) se refuse sur la fiche, avec son motif et à qui s'adresser, sans bouton Signer ; aucune demande ne reste sans action · v5.42.8 · 23 Oct 2026 · les licences (unité 66) : la tuile des Tableaux de bord et sa liste disent ce qui attend une personne, signer au barème, refuser ou renvoyer vers l'ayant droit ; une fois la licence signée ou refusée, l'avis de l'assistant ne dit plus « à signer » · v5.42.7 · 23 Oct 2026 · Nouvel objet (unité 61) : un numéro d'inventaire déjà dans la collection est refusé avant toute écriture - ni événement ni photographie ; le formulaire revient avec ses valeurs et le lien vers la fiche qui porte ce numéro, comparé comme l'import le compare (casse et espaces répétés ignorés) - un numéro d'inventaire désigne un seul objet · v5.42.6 · 22 Oct 2026 · la recherche de provenance (unité 52e) : un dépôt et une restitution disent de quel côté se trouve le détenteur - « a reçu l'œuvre en dépôt (garde, sans propriété) » ou « a déposé l'œuvre », « a restitué l'œuvre (la détenait jusque-là) » ou « a reçu l'œuvre en restitution » · v5.42.5 · 22 Oct 2026 · la recherche de provenance (unité 52c) : chaque maillon lu par Trace porte le rôle que dit sa citation, pris dans une liste fermée - vendeur, acheteur, succession, attribution MNR, lieu, récupération, auteur, commande s'ajoutent aux rôles connus, et « marchand ou intermédiaire » précise le sien ; sans indice clair dans la citation, la fiche affiche « rôle non indiqué par la citation » · v5.42.4 · 21 Oct 2026 · en production seulement, les groupes de Maquette peuvent venir de son agent Foundry, dans le projet du personnel, et chaque appel au modèle passer par la passerelle IA de ce projet ; rien ne change dans la démonstration, où ces réglages sont absents · v5.42.3 · 21 Oct 2026 · la voie des licences (unité 24b, partie K) : une demande de licence sans réponse est suivie comme un passage des assistants - la page demande toutes les 3 s, 3 min au plus, et se recharge dès que la réponse de l'assistant est là ; le badge en haut à droite dit un état court (« Concédable » ou « Non concédable en l'état »), la phrase passe sous le titre de la voie · v5.42.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet quand une source la dit (sinon une première lacune « origine non documentée ») ; la chaîne rédigée selon l'usage de la profession, du plus ancien au plus récent, ses sources en notes, à copier pour le dossier du chercheur ; le temps de la proposition de Folio, celui que l'on attend, à part du passage complet, et le temps de chaque source consultée par Trace · v5.42.1 · 21 Oct 2026 · Trace lit les textes de provenance avec un modèle quand le réglage est allumé : sur la fiche, les maillons lus par le modèle avec leur citation mot pour mot, les noms à confirmer, les pistes suivies et où chercher ensuite (des suggestions, jamais des maillons) ; sinon, pourquoi les règles seules ont lu la chaîne · v5.42.0 · 21 Oct 2026 · deux assistants lisent avec un modèle, chacun derrière son interrupteur (éteint par défaut) : le juge de Loupe marque chaque champ d'une proposition, Maquette regroupe les œuvres par le sens - les règles décident toujours · v5.41.5 · 21 Oct 2026 · le formulaire des partenariats mis en forme comme les autres (unité 24b) : chaque libellé au-dessus de son champ, les deux dates côte à côte, le lien et le PDF de la convention ensemble, les prêts convenus en liste à cocher - mêmes champs, mêmes mots, même route · v5.41.4 · 21 Oct 2026 · les traces des requêtes vers Application Insights : le modèle de route, la méthode, le statut et la durée - jamais un chemin, une personne ni une référence · v5.41.3 · 20 Oct 2026 · la convention signée d'un prêt ou d'un partenariat : le PDF déposé, son lien, ou les deux - son empreinte SHA-256 au registre, chaque version gardée, téléchargée par les seules équipes des prêts · v5.41.2 · 20 Oct 2026 · relecture des textes en français et en anglais (unité 47) : le bouton dit « Importer des notices » / « Import records », comme le titre de la page ; la note de la page Import dit qui lance l'import en arrière-plan (l'équipe informatique du musée, les exploitants de la plateforme), ce qu'il fait (le même import, sur le stockage d'entrée privé, jusqu'à 50 000 notices par passage, après l'essai à blanc) et qu'il n'est pas mis en place dans la démonstration ; espaces insécables de la typographie française ; les nombres avec leur séparateur (50 000, 9 642) ; plus de terme interne montré au personnel (v5.36, décision 10d, environment.md, deploy-workbench.ps1, grille v2, passerelle) ; mise en page : les champs du panneau latéral sous leur libellé, la pastille des licences, la ligne du motif alignée, les deux années de la période sur une ligne, la version courte sous les tableaux de bord · v5.41.1 · 20 Oct 2026 · les listes déroulantes et les champs de fichier restent dans leur bloc (Nouvel objet : « Détenteur des droits de la photographie ») · v5.41 · 20 Oct 2026 · importer l'export du musée : un essai à blanc d'abord (lignes refusées et pourquoi, photographies rattachées, dates comprises), puis le chargement confirmé - les mêmes événements que « Nouvel objet », rien de publié, rien d'écrit deux fois ; les propositions des assistants demandées par petits paquets, dans un budget par jour · v5.40.3 · 20 Oct 2026 · planification : une année tapée dans le thème devient une période, les années ou le domaine suffisent seuls, les mots anglais sont lus en français, un prénom seul n'est plus pris pour un artiste (Maquette v0.3.0) · v5.40.2 · 20 Oct 2026 · une photographie que le stockage ne sert pas garde sa vignette (l'initiale), jamais l'icône d'image cassée · v5.40.1 · 20 Oct 2026 · Sources et Tableaux de bord à droite de la barre, à l'écart des sections du musée · v5.40 · 19 Oct 2026 · qui détient les droits de chaque photographie : l'entrée enregistre le détenteur (atelier du musée, licence ouverte, tiers ou inconnu) ; la politique photographique du musée, un réglage qu'il fournit, décide de ses propres photographies ; une décision de droits prise par une personne garde la même règle que Cachet ; tableau de bord : « conformes aux droits, en attente d'une photographie du musée » ; l'argent des prêts : un prêt accepté enregistre les conditions de sa convention (redevance, remboursement des frais ou prêt gracieux, en euros), le partenaire, la période et le lien vers la convention signée ; un partenariat regroupe des prêts acceptés et enregistre ses recettes ; le tableau de bord et le rapport des licences les montrent à côté des licences, « suivi » et jamais un zéro quand rien n'est enregistré (unité 42) · v5.39.1 · 19 Oct 2026 · un signalement levé relance les assistants : quand le contrôle à l'entrée les avait retenus (une instruction cachée dans la note d'archive), la conservatrice qui lève le signalement les sollicite du même geste, en son nom, et « Demander aux assistants » reste disponible ensuite (unité 28) · v5.39 · 16 Oct 2026 · retrait d'une œuvre : le responsable des droits en est informé dans sa corbeille jusqu'à ce qu'il note le retrait, en son nom (E-11) · v5.38 · 16 Oct 2026 · contrôle du contenu à l'entrée : le texte, la photographie et la note d'archive passent au service de sécurité du contenu ; un signalement attend une conservatrice, qui le lève avec un motif · v5.37 · 16 Oct 2026 · page Sources : une conservatrice ajoute une source de recherche de provenance sans code - le lien de recherche d'un site (avec {query}) ou une liste importée (CSV ou Excel) -, la teste sur une œuvre, l'enregistre « à l'essai » ; seul·e le·la chef·fe des collections la passe « de confiance » ou la désactive ; chaque geste est un événement du registre des sources ; la liste des sites autorisés, tenue comme donnée, est servie à la passerelle · v5.36 · 16 Oct 2026 · facture de licence : signer une licence payante émet sa facture dans la même requête (numéro continu, dates d'émission, de prestation et d'échéance, la licence et l'œuvre, le musée et le licencié, le droit concédé, HT, TVA et TTC, conditions de paiement et mentions légales, en français avec l'anglais en regard ; TVA à 20 % « à confirmer ») ; un paiement enregistré une seule fois, même envoyé deux fois ; tuile « Revenus des licences — facturés / encaissés » (HT, fiches de test exclues) · v5.35.3 · 16 Oct 2026 · les inscriptions lues par l'assistant sur la photographie (Folio v0.8.0) : la comparaison et la case disent « lu sur la photographie — à confirmer », avec la place de chaque lecture, et montrent les lectures incertaines ; une signature ou une date lue ne fixe jamais l'auteur, la date ni le titre · v5.35.2 · 16 Oct 2026 · relire sur place : les onze champs de la dernière proposition sont des cases sur la fiche de l'objet, sous la comparaison qui reste ; corriger, remplir, valider au même endroit - une validation sans case modifiée reste « acceptée telle quelle », les cases modifiées sont des modifications ; une lacune déclarée est une case vide avec la raison de l'assistant, sur la fiche et sur la page de modification (plus de « — » à effacer) · v5.35.1 · 16 Oct 2026 · grille v2, la notice de base : le formulaire « cataloguer à la main » prend les onze champs de Folio, dans son ordre et sous les noms de la notice (titre, auteur, datation, technique, dimensions, période, école, sujet représenté, inscriptions, description, mots-clés), la règle de chaque champ en français et en anglais ; la photographie et l'inscription au registre à côté, les dimensions pré-remplies comme avant · v5.35 · 16 Oct 2026 · cataloguer à la main un objet sans proposition : la photographie et, s'il y en a une, l'inscription au registre d'inventaire (archive) à côté des sept champs de la grille, la raison de chaque champ laissé vide, une validation signée ; la photographie et l'inscription aussi sur la fiche et sur la page de modification d'une proposition · v5.34 · 14 Oct 2026 · tableaux de bord : chaque tuile qui compte des choses ouvre leur liste (« Œuvres placées hors les murs » : lesquelles, où) ; le chiffre et la liste suivent une seule définition · v5.33 · 14 Oct 2026 · la page d'un objet suit les assistants : elle demande toutes les 3 s où en est l'objet et se recharge dès leur réponse (3 min au plus) ; tuiles des droits titrées (« Dépôts reçus », « Œuvres placées hors les murs ») · v5.32 · 13 Oct 2026 · dépôts lus par le lieu (règle v0.5.2) : reçu en dépôt ou placé hors les murs · v5.31 : contraste ≥ 7:1 pour la projection (pastilles, boutons, pastilles d'état) · v5.30 : dépôts lus comme la règle v0.5.1 : une interdiction de prêt n'est pas un dépôt (musée Condé) ; prêt interdit par le donateur noté, sans effet sur la publication ni les licences · v5.29 · 13 Oct 2026 · tableau : les dépôts comptés d'après la notice, tuile neutre ; historique : lettres du déposant nommées ; « décider à nouveau » : les statuts d'aujourd'hui ; codes d'une décision comme ceux de la règle · v5.28 · 13 Oct 2026 · dépôts comme la règle v0.5 : confirmer ou décider à nouveau garde le dépôt ; écrans des lettres de consentement retirés ; une information pratique reste publiable · v5.27 · 12 Oct 2026 · tableaux : chiffres et unités sur une ligne, sections pleine largeur, le guide sur la vue de l'exploitant · v5.26 · 12 Oct 2026 (nuit) · tableaux : lettres de consentement, compteurs du guide · v5.25 · 12 Oct 2026 · boutons « en cours » · consentement suivi · demande de prêt avec son dossier · v5.24.1 · le guide des visiteurs est en service · v5.24 · 9 Oct 2026 · consentement du déposant · FR/EN · éditorial · nuit · fiches · filtres directs · photographies · trois voies · décisions · nouvel objet · corrections · statut de l'objet · redemander aux assistants · publication · tableaux de bord · actions conservées · lacunes dites · recherche de provenance · informations pratiques · notice nationale au choix"   # v5.38 (unit 24, E-20 - threat model T9): Azure AI Content Safety screens the record's words, its photograph and its archive note when it is saved; a hit (or a check that cannot run) writes ContentFlagged - nothing publishes while it is open (publishing rule 4) - and a curator clears it with a reason (ContentCleared). A planted instruction in the note holds the assistants until then. || v5.37:


def _asset_version() -> str:
    """Short hash of the stylesheet → cache-busting query string on the <link>. Without it a browser kept serving the
    previous version's CSS for hours after a deployment (same URL, heuristic caching) — v3 looked broken on 29 Sept."""
    import hashlib
    try:
        with open(os.path.join(BASE, "static", "workbench.css"), "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()[:8]
    except OSError:
        return "0"


ASSET_V = _asset_version()


def lang_of(request: Request) -> str:
    return i18n.norm_lang(request.session.get("lang") or DEFAULT_LANG)


THEMES = ("light", "dark")
VIEWS = ("table", "cards")


def pref(request: Request, key: str, allowed: tuple, default: str) -> str:
    v = request.session.get(key)
    return v if v in allowed else default


def render(request: Request, name: str, **ctx):
    lang = lang_of(request)
    base = {"request": request, "app": APP_NAME, "lang": lang, "t": lambda k, **kw: i18n.t(lang, k, **kw),
            "L": lambda kind, code: i18n.label(kind, code, lang), "user": current_user(request), "auth_mode": AUTH_MODE,
            "theme": pref(request, "theme", THEMES, "light"), "view": pref(request, "view", VIEWS, "table"),
            "active_tab": "", "version": VERSION, "asset_v": ASSET_V, "nav_counts": None, "today": datetime.date.today().isoformat(),
            "here": request.url.path + (f"?{request.url.query}" if request.url.query else "")}
    if base["user"]:
        try:  # the Proposals tab is the reader's in-tray: what waits for *their* role; read_model() is cached, so this costs nothing
            m = read_model()
            lane = intray_lane(base["user"])
            n = sum(1 for r in m["view"].values() if lane_open(r, lane))
            base["nav_counts"] = {"proposals": n, "href": f"/objects?lane={lane}"}
        except Exception:
            base["nav_counts"] = None
    base.update(ctx)
    return templates.TemplateResponse(name, base)


def intray_lane(user: dict | None) -> str:
    """Which lane a role decides on: the rights officer's in-tray is the Droits lane, the curator's the cataloguing
    lane (plus provenance flags via 'any'); everyone else sees every open human action."""
    roles = set((user or {}).get("roles") or [])
    if roles == {"RightsOfficer"}:
        return "rights"
    if roles == {"VisitorServices"}:
        return "info"              # v5.18 - the visitor-services officer's in-tray: information entries awaiting validation
    if roles and roles <= {"Curator", "DocumentationOfficer"}:
        return "cat"
    return "any"


def lane_open(rec: dict, lane: str) -> bool:
    nxt = (rec.get("lanes") or {}).get("next") or []
    return any(True for l, _ in nxt if lane in ("any", l))


def _safe_next(next: str) -> str:
    return next if next.startswith("/") and not next.startswith("//") else "/"


@app.get("/theme/{mode}")
def set_theme(request: Request, mode: str, next: str = "/"):
    request.session["theme"] = mode if mode in THEMES else "light"
    return RedirectResponse(_safe_next(next), status_code=303)


@app.get("/view/{mode}")
def set_view(request: Request, mode: str, next: str = "/"):
    request.session["view"] = mode if mode in VIEWS else "table"
    return RedirectResponse(_safe_next(next), status_code=303)


@app.get("/lang/{code}")
def set_lang(request: Request, code: str, next: str = "/"):
    request.session["lang"] = i18n.norm_lang(code)
    return RedirectResponse(_safe_next(next), status_code=303)

# ----------------------------------------------------------------------------- identity (Entra ID, OIDC code flow)
def _msal_app():
    import msal
    return msal.ConfidentialClientApplication(
        CLIENT_ID, authority=f"https://login.microsoftonline.com/{TENANT}", client_credential=CLIENT_SECRET)

def current_user(request: Request) -> dict | None:
    return request.session.get("user")

def require_user(request: Request) -> dict:
    u = current_user(request)
    if not u:
        raise HTTPException(status_code=307, headers={"Location": "/login"})
    return u

@app.get("/login")
def login(request: Request, persona: str | None = None):
    if AUTH_MODE == "persona":
        if persona in PERSONAS:
            p = PERSONAS[persona]
            request.session["user"] = {"name": p["name"], "roles": p["roles"], "upn": f"{persona}@demo", "mode": "simulated"}
            return RedirectResponse("/", status_code=303)
        return render(request, "persona.html", personas=PERSONAS)
    flow = _msal_app().initiate_auth_code_flow(scopes=["User.Read"], redirect_uri=REDIRECT_URI)
    request.session["auth_flow"] = flow
    return RedirectResponse(flow["auth_uri"], status_code=303)

@app.get("/auth/callback")
def auth_callback(request: Request):
    flow = request.session.pop("auth_flow", None)
    if not flow:
        return RedirectResponse("/login", status_code=303)
    result = _msal_app().acquire_token_by_auth_code_flow(flow, dict(request.query_params))
    if "error" in result:
        raise HTTPException(status_code=401, detail=result.get("error_description", "sign-in failed"))
    claims = result.get("id_token_claims", {})
    request.session["user"] = {
        "name": claims.get("name") or claims.get("preferred_username"),
        "upn": claims.get("preferred_username"),
        "roles": [r for r in claims.get("roles", []) if r in ROLES],   # app roles arrive in the id token
        "mode": "entra",
    }
    return RedirectResponse("/", status_code=303)

@app.get("/logout")
def logout(request: Request):
    keep = {k: request.session.get(k) for k in ("lang", "theme", "view") if request.session.get(k)}   # preferences survive sign-out
    request.session.clear()
    request.session.update(keep)
    if AUTH_MODE == "persona":
        return RedirectResponse("/login", status_code=303)
    return RedirectResponse(f"https://login.microsoftonline.com/{TENANT}/oauth2/v2.0/logout?post_logout_redirect_uri={REDIRECT_URI.rsplit('/auth',1)[0]}/", status_code=303)

# ----------------------------------------------------------------------------- read model (fold of the event store)
_cache: dict[str, Any] = {"at": 0.0, "view": {}, "events": {}, "counts": {}}
_lock = threading.Lock()
CACHE_SECONDS = int(os.environ.get("VIEW_CACHE_SECONDS", "30"))

_cred = None
_cosmos = None


def _credential():
    """ONE credential for the whole process (v5.2). azure-identity caches tokens per credential instance, so creating a new
    one per request — as v5 did for every thumbnail — meant a sign-in per image and a clogged app. AZURE_CLIENT_ID in the
    environment selects the user-assigned identity id-agents on Container Apps; on a dev box it falls through to az login."""
    global _cred
    if _cred is None:
        from azure.identity import DefaultAzureCredential
        _cred = DefaultAzureCredential(process_timeout=90)
    return _cred


def _events() -> list[dict]:
    global _cosmos
    from azure.cosmos import CosmosClient
    if _cosmos is None:
        _cosmos = CosmosClient(COSMOS_ENDPOINT, credential=_credential())
    cont = _cosmos.get_database_client(COSMOS_DATABASE).get_container_client(COSMOS_CONTAINER)
    ev = list(cont.query_items("SELECT * FROM c", enable_cross_partition_query=True))
    ev.sort(key=lambda e: (str(e.get("objectId")), int(e.get("seq") or 0)))   # composite ORDER BY needs an index → client-side
    return ev

def fold(events: list[dict]) -> tuple[dict, dict, dict]:
    """Same fold as data/load_events.py replay(); kept identical on purpose (one grammar, two readers)."""
    view, per_obj, counts = {}, {}, {}
    for e in events:
        t = e.get("type"); p = e.get("payload", {}) or {}
        counts[t] = counts.get(t, 0) + 1
        oid = e["objectId"]; per_obj.setdefault(oid, []).append(e)
        rec = view.setdefault(oid, {"objectId": oid, "status": "REGISTERED", "rights_status": "NOT_CLEARED", "events": 0, "proposals": []})
        rec["events"] += 1
        if t == "ObjectRegistered":
            rec.update({"inventory": p.get("inventory"), "museum": p.get("museum"), "source_museum": p.get("source_museum"),
                        "isSynthetic": p.get("isSynthetic"), "isStandIn": p.get("isStandIn"),
                        "record_type": p.get("record_type") or "object", "category": p.get("category"), "isDiscovery": bool(p.get("isDiscovery"))})   # v5.16
            if p.get("source") == "bulk-intake":                 # v5.41 (unit 46): the batch that brought it in (a re-run completes it)
                rec["bulk_batch"] = p.get("batch")
        elif t == "MetadataImported":
            rec.update({"record": p.get("record") or {}, "scope": p.get("scope"), "screen_flags": p.get("screen_flags"),
                        "provenance_watch": p.get("provenance_watch"), "status": "IMPORTED",
                        "source_museum": p.get("source_museum") or rec.get("source_museum"), "source_record": p.get("source_record")})
        elif t == "MetadataProposed":
            rec["proposals"].append({"seq": e.get("seq"), "ts": e.get("ts"), "agent": e.get("agent"), **p})
            rec["assistants_working"] = False                                      # v5.17.1: the assistants have answered
            if rec.get("status") not in ("VALIDATED", "PUBLISHED", "WITHDRAWN"):   # v5.12: a fresh proposal on a validated record keeps the record validated;
                rec["status"] = "PROPOSED"                                           # the curator sees it in the lane and decides (a new signed validation)
        elif t == "RecordEdited":            # v5.7: a person accepted / edited / returned the assistant's proposal
            edit = {**p, "seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor")}
            rec.setdefault("edits", []).append(edit); rec["last_edit"] = edit
            if p.get("decision") != "returned" and p.get("record_after"):
                rec["record_draft"] = p.get("record_after")
        elif t == "ContentFlagged":          # v5.38 (E-20): the content check at intake flagged the record - publication waits for a person
            rec["content_flag"] = {"seq": e.get("seq"), "ts": e.get("ts"), "status": p.get("status"), "flags": p.get("flags") or [],
                                   "error": p.get("error"), "cleared": None}
        elif t == "ContentCleared":          # v5.38: a curator read the flag and cleared it with a reason (the publishing gate reads the same two events)
            if rec.get("content_flag"):
                a = e.get("actor") if isinstance(e.get("actor"), dict) else {}
                rec["content_flag"]["cleared"] = {"seq": e.get("seq"), "ts": e.get("ts"), "by": a.get("display") or a.get("id"), "reason": p.get("reason")}
        elif t == "RecordValidated":
            prev_status = rec.get("status")
            rec.update({"validated_by": e.get("actor"), "validated_at": e.get("ts"), "validation": {**p, "seq": e.get("seq")},
                        "validations": rec.get("validations", 0) + 1})
            rec["status"] = "PUBLISHED" if prev_status == "PUBLISHED" else "VALIDATED"   # a correction of a published record stays published until the sequence re-runs
            if p.get("decision") == "correction":
                rec["corrected"] = {"ts": e.get("ts"), "actor": e.get("actor"), "reason": p.get("reason"), "edits": p.get("edits"), "republish": prev_status == "PUBLISHED"}
            if p.get("record_after"):
                rec["record"] = p.get("record_after")   # the validated record is the record
        elif t == "RightsSeeded":
            rec.update({"rights": p, "rights_hint": p.get("rights_hint")})
        elif t == "RightsDetermined":
            actor = e.get("actor")
            by_person = isinstance(actor, dict) and actor.get("type") == "person"
            rec.update({"rights_status": p.get("rights_status"), "rights": p, "rights_hint": p.get("rights_status"),
                        "rights_decision": {**p, "seq": e.get("seq"), "ts": e.get("ts"), "actor": actor, "by_person": by_person}})
        elif t in ("LoanRequested", "LoanAgreed", "LoanDeclined", "LoanTermsRecorded", "PartnershipRecorded"):   # v5.22 (E-21): the loan register per object; v5.40: its money
            ln = rec.setdefault("loans", {"events": [], "requests": 0, "agreed": 0, "declined": 0, "open": 0})
            ln["events"].append({"type": t, "seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor"), **p})
            if t == "LoanRequested": ln["requests"] += 1; ln["open"] += 1
            elif t == "LoanAgreed": ln["agreed"] += 1; ln["open"] = max(0, ln["open"] - 1)
            elif t == "LoanDeclined": ln["declined"] += 1; ln["open"] = max(0, ln["open"] - 1)
        elif t in ("LicenceRequested", "LicenceAssessed", "LicenceIssued", "LicenceDeclined", "LicenceRevoked"):   # v5.18.2 (E-05b): the licence register per object
            lic = rec.setdefault("licences", {"events": [], "requests": 0, "issued": 0, "declined": 0, "revoked": 0, "fees_eur": 0.0, "open": 0})
            lic["events"].append({"type": t, "seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor"), **p})
            if t == "LicenceRequested": lic["requests"] += 1; lic["open"] += 1
            elif t == "LicenceAssessed" and p.get("issued_by_rule"): pass                      # the assistant will issue it; LicenceIssued closes it
            elif t == "LicenceIssued":
                lic["issued"] += 1; lic["fees_eur"] = round(lic["fees_eur"] + float(p.get("fee_eur") or 0), 2); lic["open"] = max(0, lic["open"] - 1)
            elif t == "LicenceDeclined": lic["declined"] += 1; lic["open"] = max(0, lic["open"] - 1)
            elif t == "LicenceRevoked": lic["revoked"] += 1
        elif t in ("InvoiceIssued", "PaymentReceived"):   # v5.36 (L-08): a signed paid licence's invoice and its payments, as written (invoices_of reads them)
            rec.setdefault("invoice_events", []).append({"type": t, "seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor"), **p})
        elif t == "MediaAttached":            # v5.8: a photograph was attached at intake
            rec.setdefault("record", {})["has_image"] = True
            if p.get("licence"):              # v5.19: the photograph's licence is a fact of the ledger (what "licensable" reads first)
                rec["photo_licence"] = p.get("licence"); rec["photo_credit"] = p.get("credit")
            rec["media"] = {**p, "ts": e.get("ts"), "actor": e.get("actor")}
            rec["photo_rights_holder"] = p.get("rights_holder") or None          # v5.40: who holds the photograph's rights, as the intake recorded it
        elif t == "AssistantsRequested":      # v5.8: the intake asked the assistants to run (fan-out, ADR-013 am. 1)
            if p.get("for") == "trace":       # v5.15: the curator's "Try the research again" - Trace alone
                rec["research_requested"] = {"ts": e.get("ts"), "actor": e.get("actor"), "seq": e.get("seq"), **p}
            else:
                rec["assistants_requested"] = {"ts": e.get("ts"), "actor": e.get("actor"), "seq": e.get("seq"), **p}
                rec["assistants_working"] = True                                   # v5.17.1: open until the next proposal or completion arrives
        elif t == "ProposalChecked":          # v5.10: Loupe read a proposal against the record (E-02 host)
            rec.setdefault("checks", {})[int(p.get("checked_seq") or 0)] = {**p, "ts": e.get("ts"), "actor": e.get("actor"), "seq": e.get("seq")}
        elif t == "AssistantsCompleted":      # v5.10: the host finished a pass (timings for measurement M7)
            rec["assistants_completed"] = {"ts": e.get("ts"), **p}
            if p.get("for") != "trace": rec["assistants_working"] = False
            else: rec.pop("research_requested", None)   # v5.33: the host closed the research request - also when Trace is switched off and ran nothing (host v0.6)
        elif t == "ProvenanceReviewed":       # ADR-013 amendment 1: a person has read the provenance flag
            rec.update({"provenance_reviewed": {"seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor"), **p}})
        elif t == "ProvenanceAssessed":       # v5.15: Trace's research - the chain, its gaps, its grade, what was consulted
            prov = {"seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor"), "agent": e.get("agent"), **p}
            gaps = [g for g in (p.get("gaps") or []) if isinstance(g, dict)]
            prov["touches_1933_1945"] = any(g.get("touches_1933_1945") for g in gaps)
            prov["must_read"] = bool(p.get("watch")) or prov["touches_1933_1945"]
            rec["provenance"] = prov
            rec.setdefault("provenance_history", []).append(prov)
            if p.get("watch"):                # Trace's watch terms join the import's: the same flag, one list
                rec["provenance_watch"] = sorted(set(rec.get("provenance_watch") or []) | set(p.get("watch") or []))
            rec["provenance_must_read_seq"] = int(e.get("seq") or 0) if prov["must_read"] else rec.get("provenance_must_read_seq")
            if not p.get("unverified_externally"):
                rec.pop("provenance_deferred", None)   # the source answered: the deferral is over
            rec.pop("research_requested", None)
        elif t == "ProvenanceDeferred":       # v5.15: the source did not answer - the retry schedule, or the final notice
            rec["provenance_deferred"] = {"seq": e.get("seq"), "ts": e.get("ts"), **p}
        elif t == "Published":                 # v5.13: written only by the publishing sequence (E-06)
            rec.update({"status": "PUBLISHED", "published_at": e.get("ts"),
                        "publication": {**p, "ts": e.get("ts"), "actor": e.get("actor"), "seq": e.get("seq")}, "publications": rec.get("publications", 0) + 1})
        elif t in ("RightsRevoked", "Unpublished", "Withdrawn"):
            rec.update({"status": "WITHDRAWN", "withdrawn_at": e.get("ts"), "withdrawn_reason": p.get("reason") or ", ".join(p.get("blocked_by") or []) or None,
                        "withdrawal": {**p, "type": t, "ts": e.get("ts"), "actor": e.get("actor"), "seq": e.get("seq")}})
        elif t == "WithdrawalAcknowledged":   # v5.39 (E-11): the rights officer read the withdrawal and checked what follows from it
            rec["withdrawal_noted"] = {**p, "ts": e.get("ts"), "actor": e.get("actor"), "seq": e.get("seq")}
        elif t == "ObjectStatusChanged":      # v5.11: the object left the collection (sold, destroyed, stolen, restituted, missing) or came back —
            cs = p.get("collection_status") or "IN_COLLECTION"   # a signed, dated status with a reason; the record is never deleted
            entry = {**p, "collection_status": cs, "ts": e.get("ts"), "actor": e.get("actor"), "seq": e.get("seq")}
            rec["collection"] = entry
            rec.setdefault("collection_history", []).append(entry)
            if cs != "IN_COLLECTION" and rec.get("status") == "PUBLISHED" and not p.get("keep_public"):
                rec.update({"status": "WITHDRAWN", "withdrawn_at": e.get("ts"), "withdrawn_reason": p.get("reason")})   # the publishing sequence removes the public copy (E-06)
    for rec in view.values():
        rec["licensable"] = is_licensable(rec)      # v5.19: text AND photograph clear - what the museum may license or give away
        rec["lanes"] = lanes_of(rec)
    return view, per_obj, counts


def _expires_within(valid_to, days: int) -> bool:
    """True when a practical-information entry's validity ends within `days` from today (0 = already expired)."""
    if not valid_to: return False
    try:
        d = datetime.date.fromisoformat(str(valid_to)[:10])
    except ValueError:
        return False
    delta = (d - datetime.date.today()).days
    return delta < 0 if days == 0 else 0 <= delta <= days


# ----------------------------------------------------------------------------- v5.34: the boards' tiles open their lists
# Alex, 14 Oct: "make the dashboard click through to get more information where applicable for example 7 Works placed elsewhere, this means
# little without more information so clicking on it should give me what 7 works and where are they". One definition per set: BOARD_SETS names
# each set's rows (a pure function of the read model), boards() counts those rows, and /boards/{view}/{set} lists the same rows - a tile's
# number and its list cannot disagree. No list for the visitor guide's counts (visitors' questions are not stored) nor for the register's
# total (its own page, the Register tab).
def board_universe(view: dict, per_obj: dict | None = None, counts: dict | None = None) -> dict:
    """What every board set reads: the collection (objects without the practical information and the hidden-answer pool, as boards()
    always counted it), its real works (no fixture), the information entries, the pool, and each object's events."""
    everything = list(view.values())
    infos = [r for r in everything if (r.get("record_type") or (r.get("record") or {}).get("record_type")) == "info"]      # v5.16: practical information
    pool = [r for r in everything if r.get("isDiscovery")]                                                                   # v5.16: the hidden-answer pool
    recs = [r for r in everything if r not in infos and r not in pool]                                                       # the collection itself
    return {"view": view, "per_obj": per_obj or {}, "counts": counts or {}, "infos": infos, "pool": pool, "recs": recs,
            "real": [r for r in recs if not r.get("isSynthetic")], "memo": {}}


def _when(ts):
    return datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def _cstat(r: dict) -> str:
    return (r.get("collection") or {}).get("collection_status") or "IN_COLLECTION"


def _rstat(r: dict) -> str:
    return (r.get("rights_decision") or {}).get("rights_status") or "NOT_CLEARED"


def _decision_rows(u: dict) -> list[dict]:
    """The curators' cataloguing decisions as boards() always read them: a proposal sent back (RecordEdited 'returned') and every validation
    (accepted as is; 'edited', 'accepted' and 'correction' count as accepted after edits; another decision is not counted as decided),
    each with the seconds since the object's latest proposal when there was one."""
    out = []
    for r in u["recs"]:
        last_prop_ts = None
        for e in sorted(u["per_obj"].get(r["objectId"], []), key=lambda e: int(e.get("seq") or 0)):
            t = e.get("type"); p = e.get("payload") or {}
            if t == "MetadataProposed":
                last_prop_ts = e.get("ts")
            elif t == "RecordEdited" and p.get("decision") == "returned":
                out.append({"rec": r, "e": e, "kind": "returned", "secs": None})
            elif t == "RecordValidated":
                d = p.get("decision"); secs = None
                if last_prop_ts and e.get("ts"):
                    try:
                        a, b = _when(last_prop_ts), _when(e["ts"])
                        if b >= a: secs = (b - a).total_seconds()
                    except Exception:
                        pass
                out.append({"rec": r, "e": e, "kind": "accepted_as_is" if d == "accepted_as_is" else "edited" if d in ("edited", "accepted", "correction") else None, "secs": secs})
    return out


def _licence_rows(u: dict) -> list[dict]:
    out = []
    for r in u["recs"]:
        for q in licence_requests(r):
            d = q.get("decision"); issued = bool(d and d["type"] == "LicenceIssued"); hours = None
            if issued:
                try:
                    a, b = _when(q["ts"]), _when(d["ts"])
                    if b >= a: hours = (b - a).total_seconds() / 3600
                except Exception:
                    pass
            out.append({"rec": r, "q": q, "d": d, "issued": issued, "hours": hours, "fee": float(d.get("fee_eur") or 0) if issued else None})
    return out


def _run_rows(u: dict) -> list[dict]:
    out = []
    for r in u["recs"]:
        ac = r.get("assistants_completed")
        if ac and ac.get("total_s") is not None:
            fs = (ac.get("timings_s") or {}).get("folio_s")
            out.append({"rec": r, "ac": ac, "secs": float(ac["total_s"]), "folio": float(fs) if fs is not None else None})
    return out


def _entry_rows(u: dict) -> list[dict]:
    out = []
    for evs in u["per_obj"].values():
        for e in evs:
            a = e.get("actor")
            out.append({"rec": u["view"].get(e.get("objectId")), "e": e, "kind": a.get("type") if isinstance(a, dict) else "loader"})
    return out


def _consult_rows(u: dict) -> list[dict]:
    """Every consultation of a source Trace recorded (answered or not), in the order boards() reads them."""
    out = []
    for r in u["recs"]:
        for a in r.get("provenance_history") or []:
            for c in a.get("sources_consulted") or []:
                if isinstance(c, dict) and c.get("status") in ("ok", "unavailable") and not c.get("stored"):   # v5.37: an added source is not the national catalogue
                    out.append({"rec": r, "at": c.get("at") or a.get("ts") or "", "status": c["status"], "source": c.get("source"), "attempts": c.get("attempts"), "error": c.get("error")})
    return out


def _memo(u: dict, name: str, fn) -> list:
    if name not in u["memo"]:
        u["memo"][name] = fn(u)
    return u["memo"][name]


def _objs(rs, **kw) -> list[dict]:
    return [{"rec": r, **kw} for r in rs]


_DEC = lambda u: _memo(u, "dec", _decision_rows)
_LIC = lambda u: _memo(u, "lic", _licence_rows)
_LOAN = lambda u: _memo(u, "loan", lambda v: [{"rec": r, "q": q, "d": q.get("decision")} for r in v["recs"] for q in loan_requests(r)])
_RUN = lambda u: _memo(u, "run", _run_rows)
_ENT = lambda u: _memo(u, "ent", _entry_rows)
_PUBLISHED = lambda u: _objs([r for r in u["recs"] if r.get("status") == "PUBLISHED"])
_COLLECTION = lambda u: _objs(u["recs"])
_GO_FLAGS = ("GO", "CONDITIONAL")


def _bs(view, sec, label, rows, n, cols, value=None, sort="title", anchor="", title=None, measure="count", lkw=None):
    """One board set: its view and section, the tile's words (label, optional short title), its rows, the board number that counts them
    (n), the tile's shown value when it is not that count (a percentage, a median, a sum), the list's columns, its order and the object
    page's anchor the rows open on."""
    return {"view": view, "sec": sec, "label": label, "title": title, "rows": rows, "n": n, "value": value, "cols": cols, "sort": sort,
            "anchor": anchor, "measure": measure, "lkw": lkw or (lambda b: {})}


def _pct(path):
    return lambda b: None if path(b) is None else f"{path(b)} %"


_MV = lambda b: b["museum"]
_OV = lambda b: b["operator"]
BOARD_SETS = {
    # the museum view - collection
    "objects": _bs("museum", "collection", "board.objects", _COLLECTION, lambda b: _MV(b)["collection"]["objects"], ("object", "status", "rights")),
    "catalogued": _bs("museum", "collection", "board.catalogued", lambda u: _objs([r for r in u["recs"] if r.get("validation")]),
                      lambda b: _MV(b)["collection"]["catalogued"], ("object", "validated_by", "validated_at", "status"), sort="-validated_at", anchor="#lane-cat"),
    "published": _bs("museum", "collection", "board.published", _PUBLISHED, lambda b: _MV(b)["collection"]["published"], ("object", "published_at", "rights"), sort="-published_at"),
    "visible": _bs("museum", "collection", "board.visible", _PUBLISHED, lambda b: _MV(b)["collection"]["published"], ("object", "published_at", "rights"),
                   value=_pct(lambda b: _MV(b)["collection"]["visible_pct"]), sort="-published_at", measure="pct"),
    "awaiting": _bs("museum", "collection", "board.awaiting", lambda u: _objs([r for r in u["recs"] if r.get("status") == "PROPOSED"]),
                    lambda b: _MV(b)["collection"]["awaiting_review"], ("object", "proposed_at", "check"), sort="proposed_at", anchor="#lane-cat"),
    "not-started": _bs("museum", "collection", "board.not_started", lambda u: _objs([r for r in u["recs"] if r.get("status") in ("IMPORTED", "REGISTERED")]),
                       lambda b: _MV(b)["collection"]["not_started"], ("object", "status", "rights")),
    "gone": _bs("museum", "collection", "board.gone", lambda u: _objs([r for r in u["recs"] if _cstat(r) not in ("IN_COLLECTION", "ON_LOAN")]),
                lambda b: _MV(b)["collection"]["gone"], ("object", "coll", "coll_at", "coll_reason"), sort="-coll_at", anchor="#lane-coll"),
    # cataloguing
    "proposals": _bs("museum", "cataloguing", "board.proposals", lambda u: [{"rec": r, "p": p} for r in u["recs"] for p in r.get("proposals") or []],
                     lambda b: _MV(b)["cataloguing"]["proposals"], ("object", "p_at", "p_by", "p_flags"), sort="-p_at", anchor="#lane-cat"),
    "decided": _bs("museum", "cataloguing", "board.decided", lambda u: [x for x in _DEC(u) if x["kind"]], lambda b: _MV(b)["cataloguing"]["decided"],
                   ("object", "decision", "e_by", "e_at"), sort="-e_at", anchor="#lane-cat"),
    "accepted": _bs("museum", "cataloguing", "board.acceptance", lambda u: [x for x in _DEC(u) if x["kind"] in ("accepted_as_is", "edited")],
                    lambda b: _MV(b)["cataloguing"]["accepted_as_is"] + _MV(b)["cataloguing"]["edited"], ("object", "decision", "e_by", "e_at"),
                    value=_pct(lambda b: _MV(b)["cataloguing"]["acceptance_pct"]), sort="-e_at", anchor="#lane-cat", measure="pct"),
    "returned": _bs("museum", "cataloguing", "board.returned", lambda u: [x for x in _DEC(u) if x["kind"] == "returned"], lambda b: _MV(b)["cataloguing"]["returned"],
                    ("object", "e_reason", "e_by", "e_at"), sort="-e_at", anchor="#lane-cat"),
    "ttv": _bs("museum", "cataloguing", "board.ttv", lambda u: [x for x in _DEC(u) if x["e"].get("type") == "RecordValidated" and x["secs"] is not None],
               lambda b: _MV(b)["cataloguing"]["n_timed"], ("object", "wait_min", "e_by", "e_at"), sort="secs", anchor="#lane-cat", measure="median",
               value=lambda b: None if _MV(b)["cataloguing"]["time_to_validate_median_min"] is None else f'{_MV(b)["cataloguing"]["time_to_validate_median_min"]} min',
               lkw=lambda b: {"n": _MV(b)["cataloguing"]["n_timed"]}),
    # rights
    "deposits": _bs("museum", "rights", "board.deposits", lambda u: [{"rec": r, "credit": c} for r in u["real"] if (c := deposit_clause(r.get("record") or {})) is not None],
                    lambda b: _MV(b)["rights"]["deposits"], ("object", "credit", "rights"), sort="credit", anchor="#lane-rights", title="board.deposits.title"),
    "placed": _bs("museum", "rights", "board.placed", lambda u: [{"rec": r, "place": p} for r in u["real"] if (p := placed_at(r.get("record") or {})) is not None],
                  lambda b: _MV(b)["rights"]["placed"], ("object", "place", "rights"), sort="place", anchor="#lane-rights", title="board.placed.title"),
    "undetermined": _bs("museum", "rights", "board.judgement", lambda u: _objs([r for r in u["real"] if _rstat(r) == "UNDETERMINED"]),
                        lambda b: _MV(b)["rights"]["needs_judgement"], ("object", "rule_reason", "rd_at"), value=_pct(lambda b: _MV(b)["rights"]["needs_judgement_pct"]),
                        anchor="#lane-rights", title="board.judgement.title", measure="pct"),
    "signed": _bs("museum", "rights", "board.confirmed", lambda u: _objs([r for r in u["real"] if (r.get("rights_decision") or {}).get("by_person")]),
                  lambda b: _MV(b)["rights"]["confirmed_by_person"], ("object", "rights", "rd_by", "rd_at"), sort="-rd_at", anchor="#lane-rights", title="board.confirmed.title"),
    # provenance
    "screened": _bs("museum", "provenance", "board.screened", lambda u: _objs([r for r in u["recs"] if r.get("record")]), lambda b: _MV(b)["provenance"]["screened"],
                    ("object", "terms", "prov_state"), value=_pct(lambda b: _MV(b)["provenance"]["screened_pct"]), anchor="#lane-prov", measure="pct"),
    "flagged": _bs("museum", "provenance", "board.flagged", lambda u: _objs([r for r in u["recs"] if r.get("provenance_watch") or (r.get("provenance") or {}).get("must_read")]),
                   lambda b: _MV(b)["provenance"]["flagged"], ("object", "terms", "prov_state"), anchor="#lane-prov"),
    "prov-read": _bs("museum", "provenance", "board.read", lambda u: _objs([r for r in u["recs"] if r.get("provenance_reviewed")]), lambda b: _MV(b)["provenance"]["read"],
                     ("object", "outcome", "pr_by", "pr_at"), sort="-pr_at", anchor="#lane-prov"),
    "prov-blocking": _bs("museum", "provenance", "board.blocking", lambda u: _objs([r for r in u["recs"] if (r.get("provenance_reviewed") or {}).get("outcome") == "flagged"]),
                         lambda b: _MV(b)["provenance"]["blocking"], ("object", "pr_note", "pr_by", "pr_at"), sort="-pr_at", anchor="#lane-prov"),
    "researched": _bs("museum", "provenance", "board.researched", lambda u: _objs([r for r in u["recs"] if r.get("provenance")]), lambda b: _MV(b)["provenance"]["researched"],
                      ("object", "grade", "national", "pv_at"), sort="-pv_at", anchor="#trace"),
    "national": _bs("museum", "provenance", "board.with_national", lambda u: _objs([r for r in u["recs"] if r.get("provenance") and (r.get("provenance") or {}).get("national_match")]),
                    lambda b: _MV(b)["provenance"]["with_national"], ("object", "national", "grade"), anchor="#trace"),
    "deferred": _bs("museum", "provenance", "board.deferred", lambda u: _objs([r for r in u["recs"] if r.get("provenance_deferred")]), lambda b: _MV(b)["provenance"]["deferred"],
                    ("object", "pd_source", "pd_attempts", "pd_at"), sort="-pd_at", anchor="#trace"),
    "consultations": _bs("museum", "provenance", "board.source", lambda u: _memo(u, "cons", _consult_rows), lambda b: _MV(b)["provenance"]["source"]["asked"],
                         ("object", "c_at", "c_source", "c_result"), sort="-c_at", anchor="#trace", measure="ratio",
                         value=lambda b: f'{_MV(b)["provenance"]["source"]["answered"]}/{_MV(b)["provenance"]["source"]["asked"]}' if _MV(b)["provenance"]["source"]["asked"] else None,
                         lkw=lambda b: {"ok": _MV(b)["provenance"]["source"]["answered"], "n": _MV(b)["provenance"]["source"]["asked"]}),
    # practical information and the pool (counted apart)
    "info": _bs("museum", "information", "board.info.entries", lambda u: _objs(u["infos"]), lambda b: _MV(b)["information"]["entries"], ("object", "category", "status", "valid_to")),
    "info-published": _bs("museum", "information", "board.info.published", lambda u: _objs([r for r in u["infos"] if r.get("status") == "PUBLISHED"]),
                          lambda b: _MV(b)["information"]["published"], ("object", "category", "valid_to")),
    "info-awaiting": _bs("museum", "information", "board.info.awaiting", lambda u: _objs([r for r in u["infos"] if r.get("status") in ("IMPORTED", "PROPOSED")]),
                         lambda b: _MV(b)["information"]["awaiting_validation"], ("object", "category", "status", "valid_to")),
    "info-expiring": _bs("museum", "information", "board.info.expiring", lambda u: _objs([r for r in u["infos"] if _expires_within(((r.get("record") or {}).get("valid_to")), 30)]),
                         lambda b: _MV(b)["information"]["expiring_30d"], ("object", "category", "valid_to"), sort="valid_to"),
    "pool": _bs("museum", "information", "board.pool", lambda u: _objs(u["pool"]), lambda b: _MV(b)["pool"]["objects"], ("object", "status")),
    # loans and partnerships
    "loans": _bs("museum", "partnerships", "board.partners.requests", _LOAN, lambda b: _MV(b)["partnerships"]["requests"],
                 ("object", "borrower", "destination", "dates", "loan_state", "q_at"), sort="-q_at", anchor="#lane-loan"),
    "loans-waiting": _bs("museum", "partnerships", "board.partners.waiting", lambda u: [x for x in _LOAN(u) if x["q"]["waits"]], lambda b: _MV(b)["partnerships"]["waiting"],
                         ("object", "borrower", "destination", "dates", "q_at"), sort="q_at", anchor="#lane-loan"),
    "loans-agreed": _bs("museum", "partnerships", "board.partners.agreed", lambda u: [x for x in _LOAN(u) if not x["q"]["waits"] and x["d"] and x["d"]["type"] == "LoanAgreed"],
                        lambda b: _MV(b)["partnerships"]["agreed"], ("object", "borrower", "destination", "dates", "d_by", "d_at"), sort="-d_at", anchor="#lane-loan"),
    "loans-declined": _bs("museum", "partnerships", "board.partners.declined", lambda u: [x for x in _LOAN(u) if not x["q"]["waits"] and x["d"] and x["d"]["type"] == "LoanDeclined"],
                          lambda b: _MV(b)["partnerships"]["declined"], ("object", "borrower", "destination", "d_by", "d_at"), sort="-d_at", anchor="#lane-loan"),
    "loans-feasible": _bs("museum", "partnerships", "board.partners.feasible", lambda u: [x for x in _LOAN(u) if ((x["d"] or {}).get("feasibility") or {}).get("flag") in _GO_FLAGS],
                          lambda b: _MV(b)["partnerships"]["feasible_decided"], ("object", "borrower", "feasibility", "loan_state", "d_at"), sort="-d_at", anchor="#lane-loan"),
    "loan-money": _bs("museum", "partnerships", "board.partners.money", lambda u: [x for x in _LOAN(u) if not x["q"]["waits"] and x["d"] and x["d"]["type"] == "LoanAgreed" and x["q"].get("terms")],
                      lambda b: _MV(b)["partnerships"]["terms_recorded"], ("object", "borrower", "loan_money", "dates", "d_at"), value=lambda b: _MV(b)["partnerships"]["money_tile"],
                      sort="-d_at", anchor="#lane-loan", measure="revenue"),                                  # v5.40 (unit 42): the money the agreements record
    "loan-terms-missing": _bs("museum", "partnerships", "board.partners.terms_missing",
                              lambda u: [x for x in _LOAN(u) if not x["q"]["waits"] and x["d"] and x["d"]["type"] == "LoanAgreed" and not x["q"].get("terms")],
                              lambda b: _MV(b)["partnerships"]["terms_missing"], ("object", "borrower", "destination", "dates", "d_at"), sort="-d_at", anchor="#lane-loan"),
    "loan-partnerships": _bs("museum", "partnerships", "board.partners.partnerships", lambda u: [x for x in _LOAN(u) if not x["q"]["waits"] and x["d"] and x["d"]["type"] == "LoanAgreed" and x["q"].get("partnership")],
                             lambda b: _MV(b)["partnerships"]["partnership_loans"], ("object", "borrower", "partnership", "dates", "d_at"),
                             value=lambda b: _MV(b)["partnerships"]["partnership_tile"], sort="-d_at", anchor="#lane-loan", measure="revenue"),   # v5.40: each partnership's income once
    "on-loan": _bs("museum", "partnerships", "board.partners.on_loan", lambda u: _objs([r for r in u["recs"] if _cstat(r) == "ON_LOAN"]), lambda b: _MV(b)["partnerships"]["on_loan"],
                   ("object", "coll_borrower", "coll_until"), sort="coll_until", anchor="#lane-coll"),
    # licences
    "licensable": _bs("museum", "licensing", "board.licensing.licensable", lambda u: _objs([r for r in u["real"] if r.get("licensable")]),
                      lambda b: _MV(b)["licensing"]["licensable"], ("object", "status"), anchor="#lane-lic"),
    "licensable-public": _bs("museum", "licensing", "board.licensing.public", lambda u: _objs([r for r in u["real"] if r.get("licensable") and r.get("status") == "PUBLISHED"]),
                             lambda b: _MV(b)["licensing"]["licensable_public"], ("object", "published_at"), anchor="#lane-lic"),
    "lic-ready": _bs("museum", "licensing", "board.licensing.ready", lambda u: _objs([r for r in u["real"] if rights_ready(r) and not r.get("licensable")]),
                     lambda b: _MV(b)["licensing"]["ready_waiting"], ("object", "photo", "status"), anchor="#lane-lic"),   # v5.40 (unit 42)
    "lic-pd": _bs("museum", "licensing", "board.licensing.pd", lambda u: _objs([r for r in u["real"] if (r.get("rights_decision") or {}).get("rights_status") == "PUBLIC_DOMAIN"]),
                  lambda b: _MV(b)["licensing"]["public_domain_text"], ("object", "photo", "status"), anchor="#lane-lic"),
    "licences": _bs("museum", "licensing", "board.licensing.requests", _LIC, lambda b: _MV(b)["licensing"]["requests"],
                    ("object", "requester", "use", "tier", "lic_state", "q_at"), sort="-q_at", anchor="#lane-lic"),
    "licences-waiting": _bs("museum", "licensing", "board.licensing.waiting", lambda u: [x for x in _LIC(u) if x["q"]["waits"]], lambda b: _MV(b)["licensing"]["waiting"],
                            ("object", "requester", "use", "tier", "q_at"), sort="q_at", anchor="#lane-lic"),
    "licences-open": _bs("museum", "licensing", "board.licensing.open", lambda u: [x for x in _LIC(u) if x["issued"] and x["d"].get("issued_by_rule")],
                         lambda b: _MV(b)["licensing"]["issued_open"], ("object", "requester", "use", "licence_id", "d_at"), sort="-d_at", anchor="#lane-lic"),
    "licences-card": _bs("museum", "licensing", "board.licensing.card", lambda u: [x for x in _LIC(u) if x["issued"] and not x["d"].get("issued_by_rule")],
                         lambda b: _MV(b)["licensing"]["issued_card"], ("object", "requester", "use", "fee", "d_by", "d_at"), sort="-d_at", anchor="#lane-lic"),
    "licences-declined": _bs("museum", "licensing", "board.licensing.declined", lambda u: [x for x in _LIC(u) if not x["issued"] and x["d"] and x["d"]["type"] == "LicenceDeclined"],
                             lambda b: _MV(b)["licensing"]["declined"], ("object", "requester", "use", "d_by", "d_at"), sort="-d_at", anchor="#lane-lic"),
    "licence-fees": _bs("museum", "licensing", "board.licensing.fees", lambda u: [x for x in _LIC(u) if x["issued"] and not x["q"]["revoked"]], None,
                        ("object", "requester", "fee", "d_at"), value=lambda b: "%.0f" % (_MV(b)["licensing"]["fees_eur"] or 0), sort="-fee", anchor="#lane-lic", measure="sum"),
    # v5.42.10 (unit 70; E-05b walked live, 26 Oct 12:57): the time from request to licence, path by path - the assistant's (open access, issued
    # at once) and a person's (rate card, signed) - each the true median of its own licences (statistics.median, as the time to validate) with its
    # count. One figure over both paths read "0.0 h" when one of the two licences took 46.5 h: pct(xs, 0.5) takes the lower of two values.
    "licence-hours-assistant": _bs("museum", "licensing", "board.licensing.hours.assistant",
                                   lambda u: [x for x in _LIC(u) if x["hours"] is not None and x["d"].get("issued_by_rule")],
                                   lambda b: _MV(b)["licensing"]["n_by_assistant"], ("object", "requester", "hours", "d_at"), sort="hours", anchor="#lane-lic", measure="median",
                                   value=lambda b: None if _MV(b)["licensing"]["hours_by_assistant"] is None else f'{_MV(b)["licensing"]["hours_by_assistant"]} h',
                                   lkw=lambda b: {"n": _MV(b)["licensing"]["n_by_assistant"]}),
    "licence-hours-person": _bs("museum", "licensing", "board.licensing.hours.person",
                                lambda u: [x for x in _LIC(u) if x["hours"] is not None and not x["d"].get("issued_by_rule")],
                                lambda b: _MV(b)["licensing"]["n_by_person"], ("object", "requester", "hours", "d_at"), sort="hours", anchor="#lane-lic", measure="median",
                                value=lambda b: None if _MV(b)["licensing"]["hours_by_person"] is None else f'{_MV(b)["licensing"]["hours_by_person"]} h',
                                lkw=lambda b: {"n": _MV(b)["licensing"]["n_by_person"]}),
    # v5.36 (L-08, M15c): the invoices on the real objects - invoiced and received excluding VAT (decisions page 10g), test records left out
    "licence-revenue": _bs("museum", "licensing", "board.licensing.revenue", lambda u: _memo(u, "inv", _invoice_rows), lambda b: _MV(b)["licensing"]["invoices"],
                           ("object", "inv_no", "inv_at", "inv_net", "inv_received", "inv_state"), value=lambda b: _MV(b)["licensing"]["revenue_tile"],
                           sort="-inv_at", anchor="#lane-lic", measure="revenue"),
    # the operator view - the assistants
    "runs": _bs("operator", "assistants", "board.runs", _RUN, lambda b: _OV(b)["assistants"]["runs"], ("object", "run_at", "ran", "total_s", "folio_s"), sort="-run_at", anchor="#lane-cat"),
    "runs-p50": _bs("operator", "assistants", "board.p50", _RUN, lambda b: _OV(b)["assistants"]["runs"], ("object", "total_s", "folio_s", "run_at"),
                    value=lambda b: None if _OV(b)["assistants"]["total_p50_s"] is None else f'{_OV(b)["assistants"]["total_p50_s"]} s', sort="secs", anchor="#lane-cat", measure="median"),
    "runs-p95": _bs("operator", "assistants", "board.p95", _RUN, lambda b: _OV(b)["assistants"]["runs"], ("object", "total_s", "folio_s", "run_at"),
                    value=lambda b: None if _OV(b)["assistants"]["total_p95_s"] is None else f'{_OV(b)["assistants"]["total_p95_s"]} s', sort="secs", anchor="#lane-cat", measure="p95"),
    "runs-folio": _bs("operator", "assistants", "board.folio", lambda u: [x for x in _RUN(u) if x["folio"] is not None], None, ("object", "folio_s", "total_s", "run_at"),
                      value=lambda b: None if _OV(b)["assistants"]["folio_p50_s"] is None else f'{_OV(b)["assistants"]["folio_p50_s"]} s', sort="folio", anchor="#lane-cat", measure="median"),
    "runs-under": _bs("operator", "assistants", "board.under", lambda u: [x for x in _RUN(u) if x["secs"] <= 20], lambda b: _OV(b)["assistants"]["under_target"],
                      ("object", "total_s", "run_at"), value=lambda b: f'{_OV(b)["assistants"]["under_target"]} / {_OV(b)["assistants"]["runs"]}', sort="secs", anchor="#lane-cat",
                      lkw=lambda b: {"t": _OV(b)["assistants"]["target_s"]}),
    # the register
    "ledger-objects": _bs("operator", "ledger", "board.objects.ledger", _COLLECTION, lambda b: _OV(b)["ledger"]["objects"], ("object", "status", "entries")),
    "entries-person": _bs("operator", "ledger", "board.by_person", lambda u: [x for x in _ENT(u) if x["kind"] == "person"], lambda b: _OV(b)["ledger"]["by_person"],
                          ("e_at", "event", "object", "e_by"), sort="-e_at"),
    "entries-agent": _bs("operator", "ledger", "board.by_agent", lambda u: [x for x in _ENT(u) if x["kind"] == "agent"], lambda b: _OV(b)["ledger"]["by_agent"],
                         ("e_at", "event", "object", "e_by"), sort="-e_at"),
    "entries-system": _bs("operator", "ledger", "board.by_system", lambda u: [x for x in _ENT(u) if x["kind"] == "system"], lambda b: _OV(b)["ledger"]["by_system"],
                          ("e_at", "event", "object", "e_by"), sort="-e_at"),
    # publication
    "pub-copies": _bs("operator", "publishing", "board.pubcopies", _PUBLISHED, lambda b: _OV(b)["publishing"]["published"], ("object", "published_at", "rights"), sort="-published_at"),
    "withdrawn": _bs("operator", "publishing", "board.withdrawn", lambda u: _objs([r for r in u["recs"] if r.get("status") == "WITHDRAWN"]),
                     lambda b: _OV(b)["publishing"]["withdrawn"], ("object", "withdrawn_at", "withdrawn_reason"), sort="-withdrawn_at"),
}
# the rights pills under the tiles: one set per status the rights rule or a person can write (a status without a label stays a plain pill)
for _st in ("PUBLIC_DOMAIN", "IN_COPYRIGHT", "UNDETERMINED", "BLOCKED_DEPOT", "QUARANTINE_IMAGE_RIGHTS", "PENDING_OOC_6_MONTHS", "LICENSED_PUBLIC", "ORPHAN", "NOT_CLEARED"):
    BOARD_SETS["rights-" + _st.lower().replace("_", "-")] = _bs("museum", "rights", None, (lambda st: lambda u: _objs([r for r in u["real"] if _rstat(r) == st]))(_st),
                                                              (lambda st: lambda b: _MV(b)["rights"]["distribution"].get(st, 0))(_st), ("object", "rights", "rd_who", "rd_at"),
                                                              anchor="#lane-rights", title=("rights", _st))
del _st


def board_rows(key: str, u: dict) -> list[dict]:
    """The rows of one board set over a universe (memoised: boards() and the list read the same rows once)."""
    return _memo(u, "set:" + key, BOARD_SETS[key]["rows"])


def board_links() -> dict:
    return {k: f"/boards/{s['view']}/{k}" for k, s in BOARD_SETS.items()}


def boards(view: dict, per_obj: dict, counts: dict, u: dict | None = None) -> dict:
    """v5.13 — the two boards (D-31, measurement plan): the MUSEUM view (the brief's own measures, in the museum's words) and the
    OPERATOR view (what the platform is doing). Everything here is derived from the event store; the numbers the store cannot
    know (request latency, errors, tokens against quota) live in the Application Insights workbook and the operator view says so.
    Pure function over the folded view: no I/O, testable offline. v5.34: every number a tile links from is the length - or the
    percentage, median or sum - of a BOARD_SETS set's rows, the rows its list shows."""
    import statistics
    u = u or board_universe(view, per_obj, counts)
    S = lambda key: board_rows(key, u)
    recs, real, infos, pool = u["recs"], u["real"], u["infos"], u["pool"]
    total = len(S("objects"))
    gone, on_loan = len(S("gone")), len(S("on-loan"))
    proposals, validated, published = len(S("proposals")), len(S("catalogued")), len(S("published"))
    accepted_as_is = sum(1 for x in S("decided") if x["kind"] == "accepted_as_is")
    edited = sum(1 for x in S("decided") if x["kind"] == "edited")
    returned = len(S("returned"))
    ttv = [x["secs"] for x in S("ttv")]
    decided = len(S("decided"))
    rights_dist = {}
    for r in real:
        st = _rstat(r)
        rights_dist[st] = rights_dist.get(st, 0) + 1
    by_person, needs_judgement = len(S("signed")), len(S("undetermined"))
    deposits = len(S("deposits"))   # v5.29: the record's own legal status, not a decision; v5.32: deposits RECEIVED (rule v0.5.2)
    placed = len(S("placed"))       # v5.32: the museum's own works the Lieu de dépôt places elsewhere
    screened, watch, prov_read, prov_blocked = len(S("screened")), len(S("flagged")), len(S("prov-read")), len(S("prov-blocking"))
    researched = [x["rec"] for x in S("researched")]                                       # v5.15: Trace has assessed the object
    with_national, deferred = len(S("national")), len(S("deferred"))
    grades = {}
    for r in researched:
        g = (r.get("provenance") or {}).get("grade") or "—"; grades[g] = grades.get(g, 0) + 1
    # the national catalogue's availability: every consultation Trace recorded (ok / unavailable), newest last
    consults = sorted(S("consultations"), key=lambda c: c["at"])
    src_ok = sum(1 for c in consults if c["status"] == "ok"); src_down = len(consults) - src_ok
    last_outage = next((c["at"] for c in reversed(consults) if c["status"] == "unavailable"), None)
    runs = [x["secs"] for x in S("runs")]; folio_s = [x["folio"] for x in S("runs-folio")]; loupe_verdicts = {}
    for r in recs:
        for c in (r.get("checks") or {}).values():
            v = c.get("verdict") or "?"; loupe_verdicts[v] = loupe_verdicts.get(v, 0) + 1
    def pct(xs, q):
        if not xs: return None
        xs = sorted(xs); k = max(0, min(len(xs) - 1, int(round(q * (len(xs) - 1)))))
        return round(xs[k], 1)
    licensable_text, licensable, licensable_public = len(S("lic-pd")), len(S("licensable")), len(S("licensable-public"))   # v5.19: text AND photograph clear (M15a)
    ready_waiting = len(S("lic-ready"))                                                                                    # v5.40: rights-ready, waiting for a museum photograph
    loan_req, loan_waiting, loan_agreed = len(S("loans")), len(S("loans-waiting")), len(S("loans-agreed"))                 # v5.22 (M15e)
    loan_declined, loan_feasible = len(S("loans-declined")), len(S("loans-feasible"))
    lm = loan_money(u)                                                                                                     # v5.40 (unit 42): recorded money only
    lic_requests, lic_waiting, lic_issued_open = len(S("licences")), len(S("licences-waiting")), len(S("licences-open"))
    lic_issued_card, lic_declined = len(S("licences-card")), len(S("licences-declined"))
    lic_revoked = sum(1 for x in S("licences") if x["q"]["revoked"])
    lic_fees = 0.0
    for x in S("licence-fees"):
        lic_fees += x["fee"]
    lic_hours_a = [x["hours"] for x in S("licence-hours-assistant")]                   # v5.42.10 (unit 70): each path its own true median
    lic_hours_p = [x["hours"] for x in S("licence-hours-person")]
    hmed = lambda xs: round(statistics.median(xs), 1) if xs else None
    inv_rows = S("licence-revenue")                                                       # v5.36 (M15c): excluding VAT, test records left out
    invoiced = sum((x["inv"]["net"] for x in inv_rows), _Dec("0.00"))
    received = sum((x["inv"]["received_net"] for x in inv_rows), _Dec("0.00"))
    events_total = sum(counts.values()) if counts else 0
    person_events, agent_events, system_events = len(S("entries-person")), len(S("entries-agent")), len(S("entries-system"))
    museum = {
        "collection": {"objects": total, "real": len(real), "catalogued": validated, "published": published,
                       "visible_pct": round(100.0 * published / total, 1) if total else 0.0, "gone": gone, "on_loan": on_loan,
                       "awaiting_review": len(S("awaiting")), "not_started": len(S("not-started"))},
        "information": {"entries": len(S("info")), "published": len(S("info-published")),           # v5.16 practical information
                        "awaiting_validation": len(S("info-awaiting")),
                        "expiring_30d": len(S("info-expiring")),
                        "expired": sum(1 for r in infos if _expires_within(((r.get("record") or {}).get("valid_to")), 0))},
        "pool": {"objects": len(S("pool")), "answered": sum(1 for r in pool if r.get("proposals"))},                               # v5.16 kept apart from the collection
        "cataloguing": {"proposals": proposals, "decided": decided, "accepted_as_is": accepted_as_is, "edited": edited, "returned": returned,
                        "acceptance_pct": round(100.0 * len(S("accepted")) / decided, 1) if decided else None,
                        "time_to_validate_median_min": round(statistics.median(ttv) / 60, 1) if ttv else None, "n_timed": len(ttv)},
        "rights": {"distribution": rights_dist, "deposits": deposits, "deposits_pct": round(100.0 * deposits / len(real), 1) if real else 0.0, "placed": placed,
                   "confirmed_by_person": by_person, "needs_judgement": needs_judgement,
                   "needs_judgement_pct": round(100.0 * needs_judgement / len(real), 1) if real else 0.0},
        "provenance": {"screened": screened, "screened_pct": round(100.0 * screened / total, 1) if total else 0.0, "flagged": watch, "read": prov_read, "blocking": prov_blocked,
                       "researched": len(researched), "researched_pct": round(100.0 * len(researched) / total, 1) if total else 0.0, "with_national": with_national,
                       "deferred": deferred, "grades": grades,
                       "source": {"answered": src_ok, "asked": len(consults), "down": src_down, "last_outage": last_outage}},
        "partnerships": {"requests": loan_req, "waiting": loan_waiting, "agreed": loan_agreed, "declined": loan_declined, "feasible_decided": loan_feasible, "on_loan": on_loan,   # v5.22 (M15e)
                         **{k: v for k, v in lm.items() if k != "agreed"}},  # v5.40
        "licensing": {"public_domain_text": licensable_text, "licensable": licensable, "licensable_public": licensable_public,       # v5.19 (M15a, M15d)
                      "ready_waiting": ready_waiting,                                                                                  # v5.40 (unit 42)
                      "requests": lic_requests, "waiting": lic_waiting, "issued_open": lic_issued_open, "issued_card": lic_issued_card,
                      "declined": lic_declined, "revoked": lic_revoked, "fees_eur": round(lic_fees, 2),
                      "hours_by_assistant": hmed(lic_hours_a), "n_by_assistant": len(lic_hours_a), "hours_by_person": hmed(lic_hours_p), "n_by_person": len(lic_hours_p),
                      "invoices": len(inv_rows), "invoiced_eur": f"{invoiced:.2f}", "received_eur": f"{received:.2f}",                   # v5.36 (M15c, L-08)
                      "revenue_tile": f"{eur_whole(invoiced)} / {eur_whole(received)}" if inv_rows else None},
        "visitors": {"questions": None, "resolved_pct": None, "languages": 12, "since": "2026-10-06",   # v5.24.1: in service since 6 Oct 2026 (Alex, 12 Oct: the board still said "not in service yet"); the counts come with the reading role (v5.25)
                     "url": os.environ.get("VISITOR_PAGE_URL", ""), "counts": None},                     # v5.26: filled by the page from the guide's journal
    }
    operator = {
        "assistants": {"runs": len(runs), "total_p50_s": pct(runs, 0.5), "total_p95_s": pct(runs, 0.95), "folio_p50_s": pct(folio_s, 0.5), "folio_p95_s": pct(folio_s, 0.95),
                       "target_s": 20, "under_target": len(S("runs-under")), "loupe_verdicts": loupe_verdicts},
        "ledger": {"events": events_total, "by_type": dict(sorted((counts or {}).items(), key=lambda kv: -kv[1])), "by_person": person_events, "by_agent": agent_events, "by_system": system_events, "objects": len(S("ledger-objects"))},
        "publishing": {"published": len(S("pub-copies")), "withdrawn": len(S("withdrawn"))},
        "visitors": None,                                         # v5.27: the guide's own figures, filled by the page (like the museum box)
    }
    return {"museum": museum, "operator": operator, "links": board_links()}   # v5.34: the tiles' lists (/boards/{view}/{set})


# the list page: each set's columns as cells in the reader's language (the object cell links to the object's page, at the lane that
# explains the row); the page shows every row - BOARD_LIST_PAGE rows a page - so a list can be read whole whatever its length
BOARD_LIST_PAGE = int(os.environ.get("BOARD_LIST_PAGE", "500"))
_DECISION_LABEL = {"accepted_as_is": "bl.dec.as_is", "edited": "bl.dec.edited", "accepted": "bl.dec.edited", "correction": "bl.dec.correction", "returned": "bl.dec.returned"}


def _row_ts(row: dict, code: str):
    """The time stamp a column shows (and a list sorts on)."""
    r, e, q, d = row.get("rec") or {}, row.get("e") or {}, row.get("q") or {}, row.get("d") or {}
    rd, pr, pv, pd = r.get("rights_decision") or {}, r.get("provenance_reviewed") or {}, r.get("provenance") or {}, r.get("provenance_deferred") or {}
    return {"validated_at": r.get("validated_at"), "published_at": r.get("published_at"), "withdrawn_at": r.get("withdrawn_at"),
            "proposed_at": ((r.get("proposals") or [{}])[-1]).get("ts"), "coll_at": (r.get("collection") or {}).get("ts"),
            "p_at": (row.get("p") or {}).get("ts"), "e_at": e.get("ts"), "rd_at": rd.get("ts"), "pr_at": pr.get("ts"), "pv_at": pv.get("ts"),
            "pd_at": pd.get("ts"), "c_at": row.get("at"), "q_at": q.get("ts"), "d_at": d.get("ts"), "run_at": (row.get("ac") or {}).get("ts"),
            "inv_at": (row.get("inv") or {}).get("ts")}.get(code)   # v5.36: the moment the invoice was issued


def _cell(code: str, row: dict, lang: str) -> dict:
    """One cell: {'text', 'sub', 'cls', 'num'} - plain text (the template escapes it), a muted second line, a pill class, a number."""
    T = lambda k, **kw: i18n.t(lang, k, **kw)
    r, e, q, d = row.get("rec") or {}, row.get("e") or {}, row.get("q") or {}, row.get("d") or {}
    rec = r.get("record") or {}
    rd = r.get("rights_decision") or {}
    if code == "object":
        if not r:
            return {"text": str(e.get("objectId") or "—")}
        return {"text": title_of(r, lang), "sub": i18n.sep(r.get("inventory") or r.get("objectId"))}
    if code == "status":
        return {"text": i18n.label("status", r.get("status"), lang), "cls": f"pill {(r.get('status') or '').lower()}"}
    if code == "rights":
        if r.get("rights_decision"):
            st = _rstat(r)
            return {"text": i18n.label("rights", st, lang), "cls": f"pill rs-{st.lower()}"}
        return {"text": i18n.label("rights", r.get("rights_hint") or "UNKNOWN", lang), "sub": T("bl.hint")}
    if code.endswith("_at"):
        return {"text": i18n.fmt_ts(_row_ts(row, code), lang) or "—", "nowrap": True}
    if code in ("validated_by", "rd_by", "rd_who", "pr_by", "e_by", "d_by"):
        who = {"validated_by": r.get("validated_by"), "rd_by": rd.get("actor"), "rd_who": rd.get("actor"), "pr_by": (r.get("provenance_reviewed") or {}).get("actor"),
               "e_by": e.get("actor"), "d_by": d.get("actor")}[code]
        return {"text": i18n.actor_name(who, lang) if who else "—"}
    if code == "place":
        return {"text": row["place"]}
    if code == "credit":
        return {"text": row["credit"]}
    if code == "rule_reason":
        return {"text": i18n.rights_texts(rd, lang)["note"] or "—"}
    if code == "check":
        p = (r.get("proposals") or [{}])[-1]; c = (r.get("checks") or {}).get(int(p.get("seq") or 0))
        return {"text": T("check." + c["verdict"]) if c and c.get("verdict") in ("clear", "minor", "needs_attention") else T("check.none")}
    if code == "coll":
        return {"text": i18n.label("collection", _cstat(r), lang), "cls": f"pill coll coll-{_cstat(r).lower()}"}
    if code == "coll_reason":
        c = r.get("collection") or {}
        return {"text": c.get("reason") or "—", "sub": c.get("reference")}
    if code == "coll_borrower":
        c = r.get("collection") or {}
        return {"text": c.get("borrower") or c.get("venue") or "—", "sub": ", ".join(x for x in (c.get("city"), c.get("country")) if x) or None}
    if code == "coll_until":
        return {"text": (r.get("collection") or {}).get("until") or "—", "nowrap": True}
    if code == "p_by":
        a = (row.get("p") or {}).get("agent") or {}
        return {"text": a.get("name") or "—"}                                  # the museum view names the assistant, not its model (voice rule)
    if code == "p_flags":
        n = len((row.get("p") or {}).get("data_quality_flags") or [])
        return {"text": str(n), "num": True}
    if code == "decision":
        dec = (e.get("payload") or {}).get("decision") or row.get("kind")
        return {"text": T(_DECISION_LABEL.get(dec, "bl.dec.edited"))}
    if code == "e_reason":
        return {"text": (e.get("payload") or {}).get("reason") or "—"}
    if code == "wait_min":
        return {"text": f"{round(row['secs'] / 60, 1)} min", "num": True}
    if code == "terms":
        terms = sorted(set(r.get("provenance_watch") or []) | set((r.get("provenance") or {}).get("watch") or []))
        touches = (r.get("provenance") or {}).get("touches_1933_1945")
        return {"text": ", ".join(terms) or "—", "sub": T("bl.prov.1933") if touches else None}
    if code == "prov_state":
        pr = r.get("provenance_reviewed")
        if not (r.get("provenance_watch") or (r.get("provenance") or {}).get("must_read")):
            return {"text": T("bl.prov.none")}
        if not pr:
            return {"text": T("bl.prov.unread"), "cls": "pill proposed"}
        return {"text": T("act.flag") if pr.get("outcome") == "flagged" else T("act.read"), "sub": i18n.actor_name(pr.get("actor"), lang)}
    if code == "outcome":
        pr = r.get("provenance_reviewed") or {}
        return {"text": T("act.flag") if pr.get("outcome") == "flagged" else T("act.read")}
    if code == "pr_note":
        return {"text": (r.get("provenance_reviewed") or {}).get("note") or "—"}
    if code == "grade":
        return {"text": i18n.label("grade", (r.get("provenance") or {}).get("grade") or "—", lang)}
    if code == "national":
        nm = (r.get("provenance") or {}).get("national_match") or {}
        return {"text": nm.get("ref") or "—", "sub": nm.get("holder")}
    if code == "pd_source":
        return {"text": str((r.get("provenance_deferred") or {}).get("source") or "—").capitalize(), "sub": (r.get("provenance_deferred") or {}).get("reason")}
    if code == "pd_attempts":
        return {"text": str((r.get("provenance_deferred") or {}).get("attempt") or "—"), "num": True}
    if code == "c_source":
        return {"text": str(row.get("source") or "—").capitalize()}
    if code == "c_result":
        ok = row.get("status") == "ok"
        return {"text": T("bl.src.ok") if ok else T("bl.src.down"), "sub": None if ok else row.get("error"), "cls": "pill ok" if ok else "pill bad"}
    if code == "category":
        return {"text": i18n.label("infocat", r.get("category") or rec.get("category"), lang)}
    if code == "valid_to":
        return {"text": rec.get("valid_to") or "—", "nowrap": True}
    if code == "borrower":
        return {"text": q.get("borrower") or "—", "sub": q.get("venue") if q.get("venue") and q.get("venue") != q.get("borrower") else None}
    if code == "destination":
        return {"text": ", ".join(x for x in (q.get("city"), q.get("country")) if x) or "—"}
    if code == "dates":
        return {"text": f"{q.get('loan_from') or '…'} → {q.get('until') or '…'}" if (q.get("loan_from") or q.get("until")) else "—", "nowrap": True}
    if code == "loan_state":
        k = "bl.loan.waits" if q.get("waits") else "loan.agreed" if d.get("type") == "LoanAgreed" else "loan.declined"
        return {"text": T(k)}
    if code == "loan_money":                                                   # v5.40 (unit 42): the terms recorded on an agreed loan
        tm = q.get("terms") or {}
        if not tm:
            return {"text": T("loan.terms.none.short")}
        b = tm.get("basis") or ""
        return {"text": T("loan.terms.basis." + b) + ("" if b == "no-charge" else " · " + eur(tm.get("amount_eur"))), "sub": tm.get("partner")}
    if code == "partnership":                                                  # v5.40 (unit 42): the partnership that lists the loan
        p = q.get("partnership") or {}
        return {"text": p.get("name") or "—", "sub": (f'{p.get("partnership_id")} · {eur(p.get("income_eur"))}' if p else None)}
    if code == "feasibility":
        f = ((d or {}).get("feasibility") or {}).get("flag")
        return {"text": T("plan.flag." + f) if f in ("GO", "CONDITIONAL", "NO") else "—"}
    if code == "requester":
        return {"text": q.get("requester") or "—", "sub": q.get("organisation")}
    if code == "use":
        return {"text": i18n.label("licuse", q.get("use"), lang)}
    if code == "tier":
        a = q.get("assessment") or {}
        # v5.42.8 (unit 66): once a person has signed or declined, the tier without 'to sign'
        return {"text": i18n.label("lictier.decided" if d else "lictier", a.get("tier"), lang) if a else "—"}
    if code == "lic_state":
        if q.get("waits"):
            return {"text": T("bl.lic.waits")}
        if not d:
            return {"text": T("bl.lic.open")}
        k = "lic.declined" if d.get("type") == "LicenceDeclined" else "lic.issued_rule" if d.get("issued_by_rule") else "lic.issued_person"
        return {"text": T(k), "sub": T("bl.lic.revoked") if q.get("revoked") else None}
    if code == "licence_id":
        return {"text": d.get("licence_id") or "—", "nowrap": True}
    if code == "fee":
        return {"text": f"{float(row['fee'] if row.get('fee') is not None else d.get('fee_eur') or 0):.2f} €", "num": True}
    if code == "hours":
        return {"text": f"{round(row['hours'], 1)} h", "num": True}
    if code in ("inv_no", "inv_net", "inv_received", "inv_state"):   # v5.36: the revenue list - an invoice per row, amounts excluding VAT
        inv = row.get("inv") or {}
        if code == "inv_no":
            return {"text": inv.get("no") or "—", "nowrap": True}
        if code == "inv_state":
            return {"text": i18n.label("invstate", inv.get("state"), lang), "cls": {"paid": "pill ok", "overdue": "pill bad"}.get(inv.get("state"), "pill")}
        return {"text": eur(inv.get("net") if code == "inv_net" else inv.get("received_net")), "num": True}
    if code == "photo":
        return {"text": T("bl.photo.open") if r.get("licensable") else T("bl.photo.closed")}
    if code == "ran":
        return {"text": " · ".join(str(x).capitalize() for x in ((row.get("ac") or {}).get("ran") or [])) or "—"}
    if code == "total_s":
        return {"text": f"{round(row['secs'], 1)} s", "num": True}
    if code == "folio_s":
        return {"text": "—" if row.get("folio") is None else f"{round(row['folio'], 1)} s", "num": True}
    if code == "event":
        return {"text": i18n.label("event", e.get("type"), lang), "sub": f"{e.get('type')} · {e.get('seq')}"}
    if code == "entries":
        return {"text": str(r.get("events") or 0), "num": True}
    if code == "withdrawn_reason":
        why = r.get("withdrawn_reason") or "—"
        return {"text": i18n.humanize(why) if re.fullmatch(r"[A-Za-z]+(?:_[A-Za-z]+)+", why) else why}   # the sequence's own codes (left_collection_DESTROYED) read as words
    return {"text": "—"}


def _sortable(text) -> str:
    """A sort key that reads French as a reader expects - accents with their letter, œ as oe - whatever the machine's locale."""
    t = str(text or "").replace("œ", "oe").replace("Œ", "Oe").replace("æ", "ae").replace("Æ", "Ae")
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c)).casefold()


def _sort_key(spec: dict, lang: str):
    code = spec["sort"].lstrip("-")
    title = lambda x: (_sortable(title_of(x["rec"], lang)) if x.get("rec") else "", (x.get("rec") or {}).get("objectId") or "")
    if code == "title":
        return title
    if code in ("place", "credit"):
        return lambda x: (_sortable(x[code]), title(x))
    if code in ("secs", "folio", "hours", "fee"):
        return lambda x: (x[code] if x.get(code) is not None else -1, title(x))
    if code in ("valid_to", "coll_until"):
        return lambda x: (str(((x["rec"].get("record") or {}).get("valid_to") if code == "valid_to" else (x["rec"].get("collection") or {}).get("until")) or "9999"), title(x))
    return lambda x: (str(_row_ts(x, code) or ""), title(x))


def board_set_title(key: str, b: dict, lang: str) -> str:
    """The tile's words: its short title when it has one (the rights tiles), else its label - the rights pills read their status."""
    spec = BOARD_SETS[key]
    if isinstance(spec["title"], tuple):
        return i18n.label(*spec["title"], lang)
    return i18n.t(lang, spec["title"] or spec["label"], **spec["lkw"](b))


def board_list(which: str, key: str, view: dict, per_obj: dict, counts: dict, lang: str, page: int = 1) -> dict | None:
    """v5.34 - the context of /boards/{which}/{key}: the tile's title, number and shown value, one sentence saying what the list holds,
    the columns and every row of the set (BOARD_LIST_PAGE a page) - the rows boards() counted, from the same read model. None: no such
    set on that view."""
    spec = BOARD_SETS.get(key)
    if not spec or spec["view"] != which:
        return None
    u = board_universe(view, per_obj, counts)
    b = boards(view, per_obj, counts, u=u)
    rows = sorted(board_rows(key, u), key=_sort_key(spec, lang), reverse=spec["sort"].startswith("-"))
    n = len(rows)
    pages = max(1, -(-n // BOARD_LIST_PAGE))
    page = min(max(1, page), pages)
    start = (page - 1) * BOARD_LIST_PAGE
    shown = []
    for x in rows[start:start + BOARD_LIST_PAGE]:
        ref = (x.get("rec") or {}).get("objectId") or (x.get("e") or {}).get("objectId")
        cells = [_cell(c, x, lang) for c in spec["cols"]]
        shown.append({"ref": ref, "href": f"/objects/{ref}{spec['anchor']}" if ref else None, "cells": cells,
                      "link": spec["cols"].index("object") if "object" in spec["cols"] else None})
    value = spec["value"](b) if spec["value"] else str(spec["n"](b))
    note = i18n.t(lang, spec["label"], **spec["lkw"](b)) if spec["title"] and spec["label"] else None
    what_key = "bl.what." + (key if not key.startswith("rights-") else "rights")
    return {"which": which, "key": key, "spec": spec, "section": i18n.t(lang, "board.sec." + spec["sec"]), "heading": board_set_title(key, b, lang),
            "note": note, "value": "—" if value is None else value, "count": n, "measure": spec["measure"],
            "what": i18n.t(lang, what_key, status=i18n.label("rights", spec["title"][1], lang) if isinstance(spec["title"], tuple) else "", **spec["lkw"](b)),
            "cols": [i18n.t(lang, "bl.col." + c) for c in spec["cols"]], "col_codes": list(spec["cols"]), "rows": shown, "all_rows": rows,
            "page": page, "pages": pages, "start": start, "back": f"/boards?which={which}"}


def lanes_of(rec: dict) -> dict:
    """ADR-013: one status ladder, three lanes. Each lane's state is derived from the events, never stored.
    cat    — pending (no proposal yet) · review (Folio proposed, curator to decide) · done (validated / published)
    rights — pending (no decision) · review (Cachet decided, rights officer to confirm) · decided (rule without judgement)
             · confirmed (a person wrote the decision)
    prov   — clear (no flag) · flag (a term to read) · done (a person has read it)
    `next` lists the human actions still open as (lane, role) — the "what happens next" box and the in-tray filters."""
    st = rec.get("status")
    last_edit = rec.get("last_edit") or {}
    props = rec.get("proposals") or []
    last_prop_seq = max([int(p.get("seq") or 0) for p in props] + [0])
    val_seq = int((rec.get("validation") or {}).get("seq") or 0)
    edit_seq = int(last_edit.get("seq") or 0)
    if st in ("VALIDATED", "PUBLISHED"):
        cat = "review" if (last_prop_seq > val_seq and last_prop_seq > edit_seq) else "done"   # v5.12: a proposal newer than the validation waits for the curator
    elif last_edit and edit_seq > last_prop_seq and last_edit.get("decision") == "returned":
        cat = "returned"           # sent back to the assistant: waits for a new proposal, not for a person
    elif last_edit and edit_seq > last_prop_seq:
        cat = "edited"             # accepted or edited by an officer: the curator validates
    elif props:
        cat = "review"
    else:
        cat = "pending"
    rd = rec.get("rights_decision")
    if not rd:
        rights = "pending"
    elif rd.get("by_person"):
        rights = "confirmed"
    elif rd.get("needs_human"):
        rights = "review"
    else:
        rights = "decided"
    pr = rec.get("provenance_reviewed") or {}
    raised = int(rec.get("provenance_must_read_seq") or 0)                   # v5.15: Trace raised a watch term or a 1933-1945 gap at this seq
    read_counts = bool(pr) and int(pr.get("seq") or 0) >= raised             # a reading older than what Trace raised does not count
    if pr.get("outcome") == "flagged":
        prov = "blocked"           # a person read it and objects: publication stays blocked until resolved
    elif read_counts:
        prov = "done"
    elif rec.get("provenance_watch") or raised:
        prov = "flag"
    else:
        prov = "clear"
    gone = ((rec.get("collection") or {}).get("collection_status") or "IN_COLLECTION") not in ("IN_COLLECTION", "ON_LOAN")   # v5.21: a loan keeps the record in the queues
    nxt = []
    is_info = (rec.get("record_type") or (rec.get("record") or {}).get("record_type")) == "info"
    if st not in ("PUBLISHED", "WITHDRAWN") and not gone:      # v5.11: an object that left the collection leaves the work queues too;
        if cat in ("review", "edited"): nxt.append(("cat", "Curator"))                       # its record stays and may still be corrected
        if is_info and cat == "pending" and st not in ("VALIDATED",): nxt.append(("info", "VisitorServices"))   # v5.18: validate the information as written
        if rights == "review": nxt.append(("rights", (rd or {}).get("escalate_to") or "RightsOfficer"))
        if prov == "flag": nxt.append(("prov", "Curator"))
    wd, noted = rec.get("withdrawal") or {}, rec.get("withdrawal_noted") or {}
    if st == "WITHDRAWN" and wd and int(noted.get("seq") or 0) < int(wd.get("seq") or 0):
        nxt.append(("rights", "RightsOfficer"))    # v5.39 (E-11): every withdrawal is told to the rights officer, in the in-tray, until noted
    lic = rec.get("licences") or {}
    if lic.get("open") and not gone and licence_waits_for_person(rec):     # v5.19: a licence request the assistant assessed and a person must sign or decline
        nxt.append(("lic", "RightsOfficer"))
    if (rec.get("loans") or {}).get("open") and not gone:                  # v5.22: a partner's loan request waits for the head of collections
        nxt.append(("loan", "HeadOfCollections"))
    return {"cat": cat, "rights": rights, "prov": prov, "next": nxt, "gone": gone}


def loan_requests(rec: dict) -> list[dict]:
    """v5.22: the loan register of one object - each request with the decision (if any). v5.40 (unit 42): an agreed request also carries
    the latest terms recorded on it (LoanTermsRecorded: the money, the partner, the period, the signed agreement) and the partnership
    that lists it (the latest PartnershipRecorded on this object: every version is written on each object it lists or listed)."""
    evs = (rec.get("loans") or {}).get("events") or []
    decided = {int(e.get("request_seq") or 0): e for e in evs if e["type"] in ("LoanAgreed", "LoanDeclined")}
    terms: dict = {}
    for e in evs:
        if e["type"] == "LoanTermsRecorded":
            k = int(e.get("request_seq") or 0)
            if k not in terms or int(e.get("seq") or 0) > int(terms[k].get("seq") or 0):
                terms[k] = e
    member = {(str(x.get("ref")), int(x.get("request_seq") or 0)): p for p in partnerships_index([rec]).values() for x in (p.get("members") or [])}
    out = []
    for e in evs:
        if e["type"] != "LoanRequested":
            continue
        seq = int(e.get("seq") or 0)
        agreed = (decided.get(seq) or {}).get("type") == "LoanAgreed"
        tm = terms.get(seq) if agreed else None
        out.append({"seq": seq, "ts": e.get("ts"), "actor": e.get("actor"), "borrower": e.get("borrower"), "venue": e.get("venue"), "city": e.get("city"), "country": e.get("country"),
                    "loan_from": e.get("loan_from"), "until": e.get("until"), "exhibition": e.get("exhibition"), "purpose": e.get("purpose"), "decision": decided.get(seq), "waits": seq not in decided,
                    "dossier_id": e.get("dossier_id"), "dossier": e.get("dossier"), "this_work": e.get("this_work"),
                    "terms": {**tm, "amount_text": eur(tm.get("amount_eur"))} if tm else None,   # v5.40
                    "partnership": member.get((str(rec.get("objectId")), seq)) if agreed else None})   # v5.25: a request registered from the dossier carries it
    return out


def _loan_rows_with_feasibility(rec: dict) -> list[dict]:
    """The page's rows: an open request shows Maquette's feasibility computed now; a decided one shows the snapshot the person saw."""
    try: from . import maquette          # the container runs the app as a package (uvicorn app.main:app) - 8 Oct 2026: 'import maquette' alone raised ModuleNotFoundError live
    except (ImportError, KeyError): import maquette   # the offline tests import the file by path (an exec'd slice has no package: KeyError)
    rows = loan_requests(rec)
    for q in rows:
        q["feasibility"] = maquette.feasibility(rec, q.get("country") or "eu") if q["waits"] else None
    return rows


# ----------------------------------------------------------------------------- licences (v5.19, E-05b) - what the Workbench derives from the Licence* events
LICENCE_USES = ("personal", "education", "research", "editorial", "catalogue", "commercial", "advertising", "film_tv")   # mirrors src/agents/licensing.USES
LICENCE_FORMATS = ("web", "print", "high_resolution")
LICENCE_TERRITORIES = ("france", "eu", "world")
_open_refs: set[str] | None = None


def _open_licence_files() -> tuple[str, ...]:
    """Where the open-licence list may be: beside the app (the deploy script copies it into the image) or in the repository."""
    here = os.path.dirname(os.path.abspath(globals().get("__file__") or "."))
    return (os.path.join(here, "data", "images_open_licence.json"),
            os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(here))), "data", "curated", "images_open_licence.json"))


def open_licence_refs() -> set[str]:
    """The objects whose photograph the museum may give away (the open-licence list); mirrors src/agents/host.open_licence_refs."""
    global _open_refs
    if _open_refs is None:
        _open_refs = set()
        for path in _open_licence_files():
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (FileNotFoundError, OSError, ValueError):
                continue
            items = (data.get("objects") or data.get("refs") or list(data.keys())) if isinstance(data, dict) else data
            for it in items:
                r = it if isinstance(it, str) else (it.get("ref") or it.get("objectId") or it.get("id"))
                if r: _open_refs.add(str(r))
            break
    return _open_refs


# v5.40 (19 Oct 2026, unit 42): who holds each photograph's rights - the same rule as src/agents/licensing.photo_rights (the render test
# compares the two for every holder and policy, so they cannot drift). The museum's photography policy is a setting it supplies.
PHOTO_HOLDERS = ("museum", "open_licence", "third_party", "unknown")
PHOTO_POLICIES = ("case-by-case", "studio-owned")
PHOTO_OPEN_WORDS = ("cc0", "cc by", "cc-by", "licence ouverte", "open licence", "domaine public", "public domain")


def photo_policy(environ=None) -> str:
    """MUSEUM_PHOTO_POLICY: "studio-owned" (photographs by the museum's studio are museum-owned) or "case-by-case" (the default)."""
    v = str((environ if environ is not None else os.environ).get("MUSEUM_PHOTO_POLICY") or "").strip().lower()
    return v if v in PHOTO_POLICIES else "case-by-case"


def studio_credit(environ=None) -> str:
    """MUSEUM_STUDIO_CREDIT: the credit line the museum's studio signs with (recognises a photograph attached before v5.40)."""
    return str((environ if environ is not None else os.environ).get("MUSEUM_STUDIO_CREDIT") or "").strip()


def photo_rights(media, policy: str = "case-by-case", studio: str = "") -> dict:
    """licensing.photo_rights, as the Workbench applies it to a person's rights decision."""
    if not media:
        return {"holder": "none", "cleared": False, "licence": "", "credit": "", "why": "no photograph attached"}
    lic, credit = str(media.get("licence") or "").strip(), str(media.get("credit") or "").strip()
    holder = str(media.get("rights_holder") or "").strip().lower()
    why = "recorded at intake"
    if holder not in PHOTO_HOLDERS:
        if any(k in lic.lower() for k in PHOTO_OPEN_WORDS):
            holder, why = "open_licence", "its licence names an open licence"
        elif studio and studio.lower() in credit.lower():
            holder, why = "museum", "its credit is the museum's studio (MUSEUM_STUDIO_CREDIT)"
        else:
            holder, why = "unknown", "no rights holder recorded"
    if holder == "open_licence" and not any(k in lic.lower() for k in PHOTO_OPEN_WORDS):
        holder, why = "unknown", "an open licence was ticked but none is named"
    cleared = holder == "open_licence" or (holder == "museum" and policy == "studio-owned")
    if holder == "museum" and not cleared:
        why += "; the museum's policy is case by case: a person clears it"
    return {"holder": holder, "cleared": cleared, "licence": lic, "credit": credit, "why": why}


def media_of(rec: dict):
    """The latest MediaAttached payload as written (None = no photograph): what Cachet's latest_record() reads."""
    m = rec.get("media")
    return {k: v for k, v in m.items() if k not in ("ts", "actor")} if m else None


def rights_ready(rec: dict) -> bool:
    """v5.40 (unit 42): the museum may license this work once it holds a cleared photograph of it - the rights decision in force is
    public domain and the work is not a deposit (a paid licence on a deposit is the owner's). Rights-ready and not licensable =
    waiting for a museum photograph (the board's tile, the licensing report's line and its photograph-next list)."""
    rd = rec.get("rights_decision") or {}
    return rd.get("rights_status") == "PUBLIC_DOMAIN" and not (rd.get("basis") or {}).get("deposit")


def photograph_open(rec: dict) -> bool:
    if rec["objectId"] in open_licence_refs():
        return True
    rd = rec.get("rights_decision") or {}
    if rd.get("media_licence_code") == "MEDIA_SEPARATE" and rd.get("media_cleared"):
        return True
    lic = str(((rec.get("intake") or {}).get("photo") or {}).get("licence") or rec.get("photo_licence") or "").lower()
    return any(k in lic for k in ("cc0", "cc by", "cc-by", "licence ouverte", "open licence", "domaine public", "public domain"))


def is_licensable(rec: dict) -> bool:
    """M15a as it was always meant: the record text publishable (public domain) AND the photograph clear."""
    rd = rec.get("rights_decision") or {}
    return rd.get("rights_status") == "PUBLIC_DOMAIN" and photograph_open(rec)


def licence_requests(rec: dict) -> list[dict]:
    """The register of one object, request by request: the request, the assistant's assessment, the person's decision (if any)."""
    evs = (rec.get("licences") or {}).get("events") or []
    assessed = {int(e.get("request_seq") or 0): e for e in evs if e["type"] == "LicenceAssessed"}
    decided = {int(e.get("request_seq") or 0): e for e in evs if e["type"] in ("LicenceIssued", "LicenceDeclined")}
    revoked = {e.get("licence_id") for e in evs if e["type"] == "LicenceRevoked"}
    out = []
    for e in evs:
        if e["type"] != "LicenceRequested":
            continue
        seq = int(e.get("seq") or 0); a = assessed.get(seq); d = decided.get(seq)
        out.append({"seq": seq, "ts": e.get("ts"), "actor": e.get("actor"), "requester": e.get("requester"), "organisation": e.get("organisation"), "use": e.get("use"),
                    "format": e.get("format"), "territory": e.get("territory"), "duration_months": e.get("duration_months"), "purpose": e.get("purpose"),
                    "assessment": a, "decision": d, "revoked": bool(d and d.get("licence_id") in revoked),
                    "waits": bool(a) and not d and not a.get("issued_by_rule") and a.get("tier") in ("RATE_CARD", "NEEDS_DEPOSITOR", "NEEDS_CONSENT", "NOT_LICENSABLE") and bool(a.get("needs_human"))})
    return _with_invoices(rec, out)   # v5.36: each signed paid licence with its invoice


def licence_waits_for_person(rec: dict) -> bool:
    return any(r["waits"] for r in licence_requests(rec))


# ----------------------------------------------------------------------------- v5.36 BEGIN - the licence invoice: read model
# Tracker L-08, M15's revenue leg (decisions log 15 Oct 21:04; decisions page item 10). Signing a paid licence writes InvoiceIssued in the
# same request (the routes, after the pages); PaymentReceived records a payment once even if the form is posted twice; the museum board
# counts the revenue excluding VAT (10g), test records left out. eval/licensing_report.py replicates money, paris_date and invoices_of and
# runs BOARD_SETS["licence-revenue"] to check the board: change them together. Pure functions, no Azure: the render test and the report
# exec this part of the file.
from decimal import Decimal as _Dec, ROUND_HALF_UP as _HALF_UP, ROUND_DOWN as _DOWN   # v5.40: money on loans is shown rounded down, never up

INVOICE_EVENTS = ("InvoiceIssued", "PaymentReceived")
INVOICE_STATES = ("paid", "overdue", "part", "due")
PAYMENT_METHODS = ("transfer", "cheque", "card", "other")
LICENSEE_COUNTRIES = ("FR", "EU", "OTHER")          # what the form offers; only a licensee in France is invoiced for now (decisions page 10d)
_CENT = _Dec("0.01")
_rate_card: dict | None = None


def paris_date(ts=None) -> str:
    """The Paris calendar date (YYYY-MM-DD) of a UTC moment - an ISO time stamp, a datetime, or now: UTC+2 from the last Sunday of March
    to the last Sunday of October at 01:00 UTC, else UTC+1. The EU rule, so no time-zone database is needed (a Windows box has none)."""
    if ts is None:
        d = datetime.datetime.now(datetime.timezone.utc)
    elif isinstance(ts, datetime.datetime):
        d = ts
    else:
        d = datetime.datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", str(ts).strip().replace("Z", "+00:00")))
    d = (d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)).astimezone(datetime.timezone.utc)

    def last_sunday(month):
        x = datetime.datetime(d.year, month, 31, 1, tzinfo=datetime.timezone.utc)
        return x - datetime.timedelta(days=(x.weekday() + 1) % 7)
    return (d + datetime.timedelta(hours=2 if last_sunday(3) <= d < last_sunday(10) else 1)).date().isoformat()


def money(value) -> _Dec:
    """An amount to the cent, half up, from what an event holds ("60.00", 60.0, 60) - through str, so 0.1 stays 0.1; unreadable: 0.00."""
    try:
        return _Dec(str(value if value not in (None, "") else "0")).quantize(_CENT, rounding=_HALF_UP)
    except Exception:
        return _Dec("0.00")


def parse_amount(text) -> _Dec | None:
    """An amount typed in a form ("72", "72.00", "72,00", "1 234,50"), to the cent - None when it is not a positive finite amount."""
    s = re.sub(r"[\s\u00a0\u202f€]", "", str(text or "")).replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", s):
        return None
    d = _Dec(s).quantize(_CENT, rounding=_HALF_UP)
    return d if d > 0 else None


def vat_of(net, rate_pct) -> _Dec:
    """VAT = the amount excluding VAT x the rate, to the cent, half up - the rate card's rounding rule (one line, one rate)."""
    return (money(net) * _Dec(str(rate_pct)) / _Dec(100)).quantize(_CENT, rounding=_HALF_UP)


def eur(value) -> str:
    """60 -> '60.00 €' (the Workbench's way of showing a fee, both languages)."""
    return f"{money(value):.2f} €"


def eur_whole(value) -> str:
    return str(money(value).quantize(_Dec(1), rounding=_HALF_UP))


def invoices_of(rec: dict, today: str | None = None) -> list[dict]:
    """Each invoice of one object with its payments: what is paid, the balance, the share received excluding VAT (paid x net / total) and
    its state - paid · overdue (due date passed, a balance left) · part · due. eval/licensing_report.py replicates the first keys one for
    one; the last ones are what the pages show. A payment counts against the invoice it names."""
    today = today or paris_date()
    evs = rec.get("invoice_events") or []
    pays: dict = {}
    for e in evs:
        if e["type"] == "PaymentReceived":
            pays.setdefault(e.get("invoice_no"), []).append(e)
    out = []
    for e in evs:
        if e["type"] != "InvoiceIssued":
            continue
        net, vat, total = money(e.get("net")), money(e.get("vat")), money(e.get("total"))
        ps = sorted(pays.get(e.get("invoice_no"), []), key=lambda p: (str(p.get("date") or ""), int(p.get("seq") or 0)))
        paid = sum((money(p.get("amount")) for p in ps), _Dec("0.00"))
        balance = max(total - paid, _Dec("0.00"))
        received_net = (min(paid, total) * net / total).quantize(_CENT, rounding=_HALF_UP) if total > 0 else _Dec("0.00")
        state = ("paid" if total > 0 and balance == 0 else "overdue" if str(e.get("due_date") or "9999-12-31") < today
                 else "part" if paid > 0 else "due")
        out.append({"no": e.get("invoice_no"), "seq": int(e.get("invoice_seq") or 0), "licence_id": e.get("licence_id"), "net": net, "vat": vat,
                    "total": total, "vat_rate": str(e.get("vat_rate") if e.get("vat_rate") is not None else ""), "currency": e.get("currency") or "EUR",
                    "vat_status": (e.get("vat_basis") or {}).get("status"), "due_date": e.get("due_date"), "paid": paid, "balance": balance,
                    "received_net": received_net, "state": state, "payments": len(ps),
                    "issue_date": e.get("issue_date"), "ts": e.get("ts"), "buyer": e.get("buyer") or {}, "payment_rows": ps,
                    "form_id": f"{e.get('invoice_no')}-p{len(ps) + 1}"})   # the next payment's form: posted twice, recorded once
    return out


def _with_invoices(rec: dict, rows: list[dict]) -> list[dict]:
    """The licence register's rows with what invoicing needs: the fee, whether the licence is a paid one a person signed, its invoice,
    whether it still needs one (signed before v5.36, or the invoice could not be written), and whether signing it asks for billing."""
    invs = {i["licence_id"]: i for i in invoices_of(rec)} if rec.get("invoice_events") else {}
    for q in rows:
        a, d = q.get("assessment") or {}, q.get("decision") or {}
        issued = d.get("type") == "LicenceIssued"
        q["fee"] = money(d.get("fee_eur") if issued else a.get("fee_eur"))
        q["paid_licence"] = bool(issued and not d.get("issued_by_rule") and q["fee"] > 0)
        q["invoice"] = invs.get(d.get("licence_id")) if issued else None
        q["needs_invoice"] = bool(q["paid_licence"] and not q.get("revoked") and not q["invoice"])
        q["sign_billing"] = bool(q.get("waits") and a.get("tier") == "RATE_CARD" and q["fee"] > 0)
    return rows


def _invoice_rows(u: dict) -> list[dict]:
    """The revenue tile's rows: every invoice on the collection's real objects - test records, the information entries and the pool left
    out, as eval/licensing_report.py leaves them out."""
    today = paris_date()
    return [{"rec": r, "inv": i} for r in u["real"] for i in invoices_of(r, today)]


def rate_card() -> dict:
    """The museum's rate card: beside the app in the image (deploy-workbench.ps1 copies it there since v5.36) or in the repository
    (data/fixtures/licence-rate-card.json). {} when neither can be read - then no paid licence is signed: its invoice needs the card's terms."""
    global _rate_card
    if _rate_card is None:
        here = os.path.dirname(os.path.abspath(globals().get("__file__") or "."))
        for path in (os.path.join(here, "data", "licence-rate-card.json"),
                     os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(here))), "data", "fixtures", "licence-rate-card.json")):
            try:
                with open(path, encoding="utf-8") as f:
                    _rate_card = json.load(f)
                break
            except (OSError, ValueError):
                continue
    return _rate_card or {}


def invoice_settings() -> dict | None:
    """The rate card's invoicing terms (series, VAT rate and status, payment terms, the museum's identity and bank - fictional placeholders,
    decisions page 10b), or None when the card or a term the invoice needs is missing."""
    s = rate_card().get("invoicing") or {}
    ok = (s.get("series") and (s.get("vat") or {}).get("rate") not in (None, "") and (s.get("seller") or {}).get("name") and s.get("payment_days")
          and s.get("late_rate") and s.get("recovery_fee") and (s.get("bank") or {}).get("iban"))
    return s if ok else None


def vat_confirmed(inv: dict) -> bool:
    return ((inv or {}).get("vat_basis") or {}).get("status") == "CONFIRMED"


def licensee_from(form) -> tuple[dict, str | None]:
    """The licensee's billing details from the sign or invoice form (fields lic_*), tidied, and the first problem as an i18n key (None:
    all good). Only a licensee in France is invoiced for now (decisions page 10d: refused at signing, and said so); then the name, the
    address, a five-digit postcode and the city are required; the SIREN (nine digits) and a French VAT number are optional."""
    g = lambda k: re.sub(r"\s+", " ", str(form.get("lic_" + k) or "")).strip()
    country = g("country") or "FR"
    b = {"name": g("name"), "kind": "company", "address": g("address"), "postcode": g("postcode"), "city": g("city"),
         "country": country if country in LICENSEE_COUNTRIES else "OTHER", "siren": re.sub(r"\D", "", g("siren")),
         "vat_number": re.sub(r"[\s.]", "", g("vat_number")).upper(), "reference": g("reference")}
    if b["country"] != "FR":
        return b, "inv.err.country"
    if not (b["name"] and b["address"] and b["postcode"] and b["city"]):
        return b, "inv.err.required"
    if not re.fullmatch(r"\d{5}", b["postcode"]):
        return b, "inv.err.postcode"
    if b["siren"] and len(b["siren"]) != 9:
        return b, "inv.err.siren"
    if b["vat_number"] and not re.fullmatch(r"FR[0-9A-Z]{2}\d{9}", b["vat_number"]):
        return b, "inv.err.vat"
    return {k: v for k, v in b.items() if v}, None


def next_invoice_seq(seqs) -> int:
    """The next number of the series: one more than the highest written (test records' invoices count - the series is the museum's)."""
    return max([int(s or 0) for s in seqs or []] + [0]) + 1


def build_invoice(rec: dict, q: dict, licence: dict, settings: dict, seq: int, issued_at: str, buyer: dict) -> dict:
    """The InvoiceIssued payload for one signed paid licence. Everything the invoice shows is written into the event, so an invoice never
    changes once issued: the number, the issue, service and due dates (Paris dates), the licence and the work, the museum and the licensee,
    the right granted from the licence's terms, net, VAT rate and amount and total as exact strings, the payment terms and the legal
    mentions (CGI annexe II art. 242 nonies A; Code de commerce L441-9, L441-10, D441-5) in French with English beside them."""
    vat = settings.get("vat") or {}
    rate = str(vat.get("rate"))
    net = money(licence.get("fee_eur"))
    tax = vat_of(net, rate)
    total = net + tax
    issue = paris_date(issued_at)
    service = paris_date(licence.get("ts") or issued_at)
    days = int(settings.get("payment_days") or 30)
    due = (datetime.date.fromisoformat(issue) + datetime.timedelta(days=days)).isoformat()
    record = rec.get("record") or {}
    title, inv_no = (record.get("title") or rec.get("inventory") or rec["objectId"]).strip(), rec.get("inventory") or record.get("inventory") or rec["objectId"]
    lid = licence.get("licence_id")
    use, fmt, terr = q.get("use"), q.get("format"), licence.get("territory") or q.get("territory")
    months = licence.get("duration_months") or q.get("duration_months")
    late, fee = str(settings.get("late_rate")), money(settings.get("recovery_fee"))
    fr_day = lambda iso: "/".join(reversed(iso.split("-")))
    en_day = lambda iso: f"{int(iso[8:10])} {i18n.MONTHS['en'][int(iso[5:7]) - 1]} {iso[:4]}"
    line = {"description_fr": f"Licence d'utilisation d'image {lid} — œuvre «\u00a0{title}\u00a0» (inventaire {inv_no})\u00a0: usage {i18n.label('licuse', use, 'fr')}, "
                              f"{i18n.label('licformat', fmt, 'fr')}, territoire {i18n.label('licterritory', terr, 'fr')}" + (f", {months} mois" if months else ""),
            "description_en": f"Image-use licence {lid} — the work “{title}” (inventory {inv_no}): {i18n.label('licuse', use, 'en')} use, "
                              f"{i18n.label('licformat', fmt, 'en')}, territory {i18n.label('licterritory', terr, 'en')}" + (f", {months} months" if months else ""),
            "terms_fr": licence.get("terms") or "", "terms_en": licence.get("terms_en") or "",
            "quantity": 1, "unit_price": f"{net:.2f}", "net": f"{net:.2f}", "vat_rate": rate}
    mentions = [
        {"fr": f"Paiement à {days} jours à compter de la date de facture, soit au plus tard le {fr_day(due)}, par virement (coordonnées ci-dessous).",
         "en": f"Payment within {days} days of the invoice date, i.e. by {en_day(due)} at the latest, by bank transfer (details below)."},
        {"fr": "Pas d'escompte pour paiement anticipé.", "en": "No discount for early payment."},
        {"fr": f"En cas de retard de paiement\u00a0: pénalités au taux annuel de {late.replace('.', ',')}\u00a0% ({settings.get('late_rate_fr')}) et indemnité forfaitaire "
               f"pour frais de recouvrement de {f'{fee:.2f}'.replace('.', ',')} € (C. com. art. D441-5).",
         "en": f"Late payment: penalties at an annual rate of {late} % ({settings.get('late_rate_en')}) and a fixed recovery fee of €{fee:.2f} "
               f"(Commercial Code art. D441-5)."},
        {"fr": f"TVA au taux de {rate.replace('.', ',')}\u00a0% ({vat.get('basis')}).", "en": f"VAT at {rate} % ({vat.get('basis')})."},
        {"fr": "Document de démonstration\u00a0: le musée, ses identifiants et ses coordonnées bancaires sont fictifs.",
         "en": "Demonstration document: the museum, its identifiers and its bank details are fictional."}]
    return {"invoice_no": f"{settings.get('series')}-{seq:0{int(settings.get('digits') or 6)}d}", "invoice_seq": seq, "series": settings.get("series"),
            "issue_date": issue, "service_date": service, "due_date": due, "licence_id": lid, "request_seq": q.get("seq"),
            "work": {"ref": rec["objectId"], "inventory": inv_no, "title": title}, "seller": settings.get("seller") or {}, "bank": settings.get("bank") or {},
            "buyer": buyer, "currency": settings.get("currency") or "EUR", "lines": [line],
            "net": f"{net:.2f}", "vat_rate": rate, "vat": f"{tax:.2f}", "total": f"{total:.2f}",
            "vat_basis": {"basis": vat.get("basis"), "status": vat.get("status") or "TO_CONFIRM", "question_fr": vat.get("question_fr"), "question_en": vat.get("question_en")},
            "nature": settings.get("nature") or "services", "payment_days": days, "late_rate": late, "recovery_fee": f"{fee:.2f}",
            "mentions": mentions, "test_record": bool(rec.get("isSynthetic")), "terms_from": f"licence-rate-card {rate_card().get('version') or '?'}"}


def payment_problem(inv: dict | None, amount: _Dec | None, day: str, today: str) -> str | None:
    """Why a payment cannot be recorded (an i18n key), or None: an invoice of this object, an amount above zero and no more than what is
    still due, a date (YYYY-MM-DD) that is not in the future."""
    if not inv:
        return "pay.err.state"
    if amount is None or amount > inv["balance"]:
        return "pay.err.amount"
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day or ""):
        return "pay.err.date"
    try:
        datetime.date.fromisoformat(day)
    except ValueError:
        return "pay.err.date"
    return "pay.err.date" if day > today else None
# ----------------------------------------------------------------------------- v5.36 END (read model)

_refreshing = False


def _refresh_model() -> None:
    """Read every event and fold it into the current state; swap the cache in one step."""
    view, per_obj, counts = fold(_events())
    with _lock:
        _cache.update({"at": time.time(), "view": view, "events": per_obj, "counts": counts})


def _refresh_in_background() -> None:
    global _refreshing
    with _lock:
        if _refreshing:
            return
        _refreshing = True
    try:
        _refresh_model()
    except Exception:
        pass                      # the page keeps the model it has; the next request tries again
    finally:
        with _lock:
            _refreshing = False


def read_model(force: bool = False) -> dict:
    """Stale-while-revalidate (v5.1): the first request on a fresh replica builds the model (unavoidable once); after that
    a request never waits for Cosmos — when the copy is older than CACHE_SECONDS it is served as is and refreshed behind
    the scenes. Startup also warms the model, so on Container Apps the first visitor usually finds it ready."""
    if force or not _cache["view"]:
        _refresh_model()
        return _cache
    if time.time() - _cache["at"] > CACHE_SECONDS:
        threading.Thread(target=_refresh_in_background, name="model-refresh", daemon=True).start()
    return _cache


# v5.33 (14 Oct 2026; Alex: "ask the agents again doesn't refresh once the agent is finished - I had to press refresh myself"). The working
# page reloaded every 12 s from the shared copy above: re-read by the person's own request, then kept 30 s, then served stale while the whole
# register is re-read behind the scenes - Folio's answer at 26 s first showed on the reload at about 48 s, and the reload at 36 s still said
# "working". While a run is open, the object page and its status endpoint read that object's own events now (one query on the object id)
# and lay them over the shared copy; the page asks every 3 s, reloads as soon as something new is there, and stops after 3 minutes.
WATCH_SECONDS = 180          # how long an object page watches for the assistants' answer, from the request
WATCH_EVERY_S = 3            # how often it asks
RUN_DONE = ("cat_asked", "cat_chosen", "cat_returned", "prov_research", "registered", "content_asked",   # v5.39.1: a clear that asked the assistants   # the banners that follow a request for the assistants
            "lic_requested")   # v5.42.3 (unit 24b part K): a licence request - the page reads the object's own events and watches for the answer


def last_seq(events: list | None) -> int:
    return max([int(e.get("seq") or 0) for e in events or []] + [0])


def open_run(rec: dict | None, events: list | None) -> dict | None:
    """The request the assistants (or the research) have not finished on this object, or None: the working box is open (closed by the
    proposal, v5.17.1), the research box is open, or the latest AssistantsRequested has no AssistantsCompleted after it yet (the host
    writes the proposal, the check, the rights decision and the research one after another, then AssistantsCompleted)."""
    asks = [e for e in events or [] if e.get("type") == "AssistantsRequested"]
    if not asks:
        return None
    ask = max(asks, key=lambda e: int(e.get("seq") or 0))
    done = any(e.get("type") == "AssistantsCompleted" and int(e.get("seq") or 0) > int(ask.get("seq") or 0) for e in events)
    return ask if (rec or {}).get("assistants_working") or (rec or {}).get("research_requested") or not done else None


def open_licence_request(events: list | None) -> dict | None:
    """v5.42.3 (21 Oct 2026, unit 24b part K - E-05b walk: Cachet answered within 0.1 s of the host's poll, the page kept "waiting" for a
    minute or more until reloaded twice): the newest licence request on this object that the assistant has not answered - a
    LicenceRequested with no LicenceAssessed carrying its seq as request_seq (the host's own rule, licensing.py) - or None. The page
    watches it as it watches an assistants' run: every 3 s, WATCH_SECONDS from the request at most, reloading when the answer is there."""
    answered = {int((e.get("payload") or {}).get("request_seq") or 0) for e in events or [] if e.get("type") == "LicenceAssessed"}
    asks = [e for e in events or [] if e.get("type") == "LicenceRequested" and int(e.get("seq") or 0) not in answered]
    return max(asks, key=lambda e: int(e.get("seq") or 0)) if asks else None


def watch_left(ask: dict | None, now: float | None = None) -> int:
    """Seconds the page still watches: WATCH_SECONDS from the request's time stamp, 0 once they have passed or when nothing is open -
    a request the host never answers is not watched for ever (the 12-s reload used to run as long as the page stayed open)."""
    if not ask:
        return 0
    try:
        at = datetime.datetime.fromisoformat(str(ask.get("ts") or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return WATCH_SECONDS
    return max(0, min(WATCH_SECONDS, round(at + WATCH_SECONDS - (time.time() if now is None else now))))


def object_events(ref: str) -> list[dict]:
    """One object's events as the store holds them now - one query on the object id (its partition), as write_event's; never the shared copy."""
    rows = list(_container().query_items("SELECT * FROM c WHERE c.objectId = @o", parameters=[{"name": "@o", "value": ref}], partition_key=ref))
    rows.sort(key=lambda e: int(e.get("seq") or 0))
    return rows


def fresh_object(ref: str) -> tuple[dict | None, list[dict]]:
    """The object folded from its own events read now, laid over the shared copy when newer (the queue and the in-tray show it at once
    too), without re-reading the whole register. (None, []) when the store has no such object."""
    evs = object_events(ref)
    if not evs:
        return None, []
    rec = fold(evs)[0][ref]
    with _lock:
        if _cache["view"] and last_seq(evs) >= last_seq(_cache["events"].get(ref)):
            _cache["view"] = {**_cache["view"], ref: rec}          # a new dict, swapped in one step: a page reading the old one is not disturbed
            _cache["events"] = {**_cache["events"], ref: evs}
    return rec, evs


def title_of(rec: dict, lang: str = "fr") -> str:
    """v5.18.1: a practical-information entry is shown in the Workbench's language - its English title when the reader works in English."""
    r = rec.get("record") or {}
    if lang == "en" and str(r.get("record_type") or "").lower() == "info" and r.get("title_en"):
        return str(r["title_en"]).strip()
    return (r.get("title") or rec.get("inventory") or rec["objectId"]).strip()

# ----------------------------------------------------------------------------- v5.40 BEGIN (19 Oct 2026, unit 42, brief step 8) - the money on a loan, and a partnership's income: read model
# "A loan agreement records its terms: fee or cost recovery (EUR), the partner, the period, and a link to the agreement document. A partnership
# (several loans or an exhibition) groups loans and records its income. Both reach the board and the licensing report's revenue section, beside
# the licences ('tracked', never shown as zero when nothing is recorded)." The loan path stays as it was (the request, Maquette's feasibility,
# the head of collections' answer); two events follow an agreement, both written by a person: LoanTermsRecorded and PartnershipRecorded.
LOAN_BASES = ("fee", "cost-recovery", "no-charge")   # a fee; the borrower reimburses the museum's costs; lent at no charge (the borrower pays the carriers itself)
LOAN_TERM_FIELDS = ("basis", "amount_eur", "partner", "period_from", "period_to", "agreement_url")
PARTNERSHIP_FIELDS = ("partnership_id", "name", "partner", "period_from", "period_to", "income_eur", "agreement_url")


def amount_eur(text) -> str | None:
    """What a person types for euros - '2500', '2 500,50', '2500.5' - as '2500.50'; None when it is not an amount. Never rounded: two decimals at most."""
    s = re.sub(r"[\s\u00a0\u202f]", "", str(text or "")).replace(",", ".")
    return f"{_Dec(s):.2f}" if re.fullmatch(r"\d{1,10}(\.\d{1,2})?", s) else None


def agreement_link(text) -> str | None:
    """The signed agreement's address (SharePoint, for example): https only, no space, quote or angle bracket - it becomes a link on the page."""
    s = str(text or "").strip()
    return s if re.fullmatch(r"https://[^\s<>\"'`]{3,600}", s) else None


def _period_error(p_from: str, p_to: str) -> str | None:
    """None when the period reads right (real ISO dates, the end not before the start), else the i18n key of what is wrong."""
    for d in (p_from, p_to):
        if d:
            try:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
                    raise ValueError(d)
                datetime.date.fromisoformat(d)
            except ValueError:
                return "info.err.date"
    return "loan.terms.err.period" if p_from and p_to and p_to < p_from else None


def loan_terms_from_form(form: dict, q: dict, has_file: bool = False) -> tuple[dict | None, str | None]:
    """The terms of an agreed loan as the head of collections types them from the signed agreement: (payload, None), or (None, the i18n key
    of what is wrong). The partner and the period default to the request's; a loan at no charge records 0.00 (a recorded zero, not a blank).
    v5.41.3 (unit 48): the signed agreement is its PDF (has_file: uploaded now, or on record), its link, or both - never neither."""
    g = lambda k: str(form.get(k) or "").strip()
    basis = g("basis")
    if basis not in LOAN_BASES:
        return None, "loan.terms.err.basis"
    amount = "0.00" if basis == "no-charge" else amount_eur(g("amount_eur"))
    if amount is None or (basis != "no-charge" and _Dec(amount) <= 0):
        return None, "loan.terms.err.amount"
    partner = g("partner") or str(q.get("borrower") or "").strip()
    if not partner:
        return None, "loan.terms.err.partner"
    p_from, p_to = g("period_from") or str(q.get("loan_from") or ""), g("period_to") or str(q.get("until") or "")
    err = _period_error(p_from, p_to)
    if err:
        return None, err
    link = agreement_link(g("agreement_url"))
    if g("agreement_url") and not link:                   # v5.41.3: a link typed wrong is still refused
        return None, "loan.terms.err.link"
    if not link and not has_file:
        return None, "agreement.err.none"
    return {"request_seq": int(q.get("seq") or 0), "basis": basis, "amount_eur": amount, "partner": partner[:200],
            "period_from": p_from, "period_to": p_to, "agreement_url": link or ""}, None


def partnerships_index(recs) -> dict:
    """Every partnership as last recorded. Each version of a PartnershipRecorded is written whole on every object it lists (and on those it
    no longer lists); the highest version wins, then the later record time - so a partnership's income counts ONCE, whatever the copies."""
    best: dict = {}
    for r in recs:
        for e in ((r or {}).get("loans") or {}).get("events") or []:
            if e.get("type") != "PartnershipRecorded" or not e.get("partnership_id"):
                continue
            pid, key = str(e["partnership_id"]), (int(e.get("version") or 0), str(e.get("recorded_at") or e.get("ts") or ""))
            if pid not in best or key > best[pid][0]:
                best[pid] = (key, e)
    return {pid: e for pid, (_, e) in best.items()}


def _plus_years(d, n: int):
    try:
        return d.replace(year=d.year + n)
    except ValueError:                                    # 29 February in a year that has none
        return d.replace(year=d.year + n, day=28)


def period_years(p_from, p_to):
    """A period's length in years, calendar-true: its whole years, then the days left over the length of the year they fall in (2027-01-01 to
    2029-12-31 is exactly 3, leap day or not). None without two real dates or when the end is before the start."""
    try:
        start, end = datetime.date.fromisoformat(str(p_from)), datetime.date.fromisoformat(str(p_to)) + datetime.timedelta(days=1)
    except (TypeError, ValueError):
        return None
    if end <= start:
        return None
    n = 0
    while _plus_years(start, n + 1) <= end:
        n += 1
    rest_from, next_year = _plus_years(start, n), _plus_years(start, n + 1)
    return _Dec(n) + _Dec((end - rest_from).days) / _Dec((next_year - rest_from).days)


def per_year_eur(amount, p_from, p_to) -> str | None:
    """A period's income as a yearly figure: the amount over the period's years (calendar-true), rounded DOWN to the cent; None without two dates."""
    years = period_years(p_from, p_to)
    return f"{(money(amount) / years).quantize(_CENT, rounding=_DOWN):.2f}" if years else None


def eur_down(value) -> str:
    """Whole euros for a tile, rounded DOWN: a figure is never shown higher than it was recorded."""
    return str(money(value).quantize(_Dec(1), rounding=_DOWN))


def agreed_loans(recs, idx: dict | None = None, lang: str = "fr") -> list[dict]:
    """The agreed loans a partnership may group, each with the partnership that lists it now (if any)."""
    idx = partnerships_index(recs) if idx is None else idx
    member = {(str(x.get("ref")), int(x.get("request_seq") or 0)): pid for pid, p in idx.items() for x in (p.get("members") or [])}
    out = []
    for r in recs:
        for q in loan_requests(r):
            if (q.get("decision") or {}).get("type") != "LoanAgreed":
                continue
            ref = str(r.get("objectId"))
            out.append({"ref": ref, "seq": q["seq"], "key": f"{ref}:{q['seq']}", "title": title_of(r, lang), "borrower": q.get("borrower"),
                        "loan_from": q.get("loan_from"), "until": q.get("until"), "dossier_id": q.get("dossier_id"), "terms": q.get("terms"),
                        "partnership_id": member.get((ref, q["seq"]))})
    return sorted(out, key=lambda x: (str(x.get("dossier_id") or "~"), x["title"] or "", x["ref"], x["seq"]))


def partnership_from_form(form: dict, picked, agreed: list[dict], known: dict, stamp: str, now: str, has_file: bool = False) -> tuple[dict | None, str | None]:
    """A partnership as the head of collections records it from the signed agreement: a name, the partner, the period, the income for that
    period (excl. VAT; 0.00 is a recorded zero) and the agreement's link, grouping agreed loans ('REF:SEQ'). A loan is in one partnership at
    most. An existing id records the next version. Returns (payload, None) or (None, the i18n key of what is wrong).
    v5.41.3 (unit 48): the signed agreement is its PDF (has_file), its link, or both - never neither."""
    g = lambda k: str(form.get(k) or "").strip()
    pid = g("partnership_id")
    if pid and pid not in known:
        return None, "partner.err.unknown"
    name, partner = g("name"), g("partner")
    if not name or not partner:
        return None, "partner.err.required"
    income = amount_eur(g("income_eur"))
    if income is None:
        return None, "partner.err.amount"
    p_from, p_to = g("period_from"), g("period_to")
    if not p_from or not p_to:
        return None, "partner.err.period"
    err = _period_error(p_from, p_to)
    if err:
        return None, err
    link = agreement_link(g("agreement_url"))
    if g("agreement_url") and not link:                   # v5.41.3: a link typed wrong is still refused
        return None, "loan.terms.err.link"
    if not link and not has_file:
        return None, "agreement.err.none"
    ok = {x["key"]: x for x in agreed}
    keys = sorted({str(k).strip() for k in (picked or []) if str(k).strip()})
    if not keys or any(k not in ok for k in keys):
        return None, "partner.err.loans"
    if any(ok[k].get("partnership_id") and ok[k]["partnership_id"] != pid for k in keys):
        return None, "partner.err.taken"
    pid = pid or "PTN-" + stamp
    return {"partnership_id": pid, "version": int((known.get(pid) or {}).get("version") or 0) + 1, "name": name[:200], "partner": partner[:200],
            "period_from": p_from, "period_to": p_to, "income_eur": income, "agreement_url": link or "",
            "members": [{"ref": ok[k]["ref"], "request_seq": int(ok[k]["seq"])} for k in keys], "recorded_at": now}, None


def loan_money(u: dict) -> dict:
    """The money on loans as the board and the licensing report show it: recorded amounts only. Until the first terms are recorded (or the
    first partnership) the amounts are None - shown as 'tracked, nothing recorded yet', never as a zero."""
    agreed = [x for x in _LOAN(u) if not x["q"]["waits"] and x["d"] and x["d"]["type"] == "LoanAgreed"]
    withm = [x for x in agreed if x["q"].get("terms")]
    tot = lambda basis: sum((money(x["q"]["terms"].get("amount_eur")) for x in withm if x["q"]["terms"].get("basis") == basis), _Dec("0.00"))
    inp = [x for x in agreed if x["q"].get("partnership")]                 # the loans a partnership lists; each partnership once, as these rows hold it
    idx: dict = {}
    for x in inp:
        idx.setdefault(str(x["q"]["partnership"].get("partnership_id")), x["q"]["partnership"])
    income = sum((money(p.get("income_eur")) for p in idx.values()), _Dec("0.00"))
    years = [per_year_eur(p.get("income_eur"), p.get("period_from"), p.get("period_to")) for p in idx.values()]
    fees, cost = tot("fee"), tot("cost-recovery")
    return {"agreed": len(agreed), "terms_recorded": len(withm), "terms_missing": len(agreed) - len(withm),
            "no_charge": sum(1 for x in withm if x["q"]["terms"].get("basis") == "no-charge"),
            "fees_eur": f"{fees:.2f}" if withm else None, "cost_recovered_eur": f"{cost:.2f}" if withm else None,
            "money_tile": eur_down(fees + cost) if withm else None,
            "partnership_count": len(idx), "partnership_loans": len(inp), "partnership_income_eur": f"{income:.2f}" if idx else None,
            "partnership_per_year_eur": f"{sum((money(y) for y in years), _Dec('0.00')):.2f}" if idx and None not in years else None,
            "partnership_tile": eur_down(income) if idx else None}
# ----------------------------------------------------------------------------- v5.40 END (read model)


# ----------------------------------------------------------------------------- pages
@app.on_event("startup")
def _warm_up() -> None:
    """Build the read model as soon as the container starts (token + Cosmos read + fold), not on the first click; then
    warm the thumbnail cache in the same background thread."""
    def run():
        _refresh_in_background()
        if PREFETCH_THUMBS:
            _prefetch_thumbs()
    threading.Thread(target=run, name="warm-up", daemon=True).start()

@app.get("/health")
def health():
    return {"status": "ok", "component": "ca-workbench-museum-demo-frc", "version": VERSION, "auth_mode": AUTH_MODE, "default_lang": DEFAULT_LANG,
            "identity": "user-assigned id-agents via AZURE_CLIENT_ID" if os.environ.get("AZURE_CLIENT_ID") else "DefaultAzureCredential (local)",
            "visitor_counts": "on" if os.environ.get("VISITOR_LOG_WORKSPACE_ID") else "off"}          # v5.26: the board's visitor box reads the guide's journal

# ----------------------------------------------------------------------------- photographs (staff consultation copies)
_img_cache: dict[str, tuple[bytes, str]] = {}
_img_missing: dict[str, float] = {}
_blob_cc = None
IMG_CACHE_MAX = int(os.environ.get("IMG_CACHE_MAX", "1500"))        # entries; ~460 thumbnails ≈ 15–20 MB
PREFETCH_THUMBS = os.environ.get("PREFETCH_THUMBS", "1") != "0"     # warm every thumbnail at start-up (demo corpus is small)


def _images():
    global _blob_cc
    if _blob_cc is None:
        from azure.storage.blob import ContainerClient
        _blob_cc = ContainerClient(IMAGES_ACCOUNT_URL, IMAGES_CONTAINER, credential=_credential())
    return _blob_cc


def _prefetch_thumbs() -> None:
    """Background, once per replica: load every {ref}/thumb.jpg into memory so the queue and the cards never wait for
    Storage during a demo. Failures are silent — the per-request path still works."""
    try:
        cc = _images()
        n = 0
        for b in cc.list_blobs():
            if not b.name.endswith("/thumb.jpg") or n >= IMG_CACHE_MAX - 100:
                continue
            key = b.name.split("/")[0] + "/thumb"
            if key in _img_cache:
                continue
            try:
                _img_cache[key] = (cc.get_blob_client(b.name).download_blob().readall(), "image/jpeg")
                n += 1
            except Exception:
                pass
    except Exception:
        pass


@app.get("/images/{ref}/{kind}")
def image(request: Request, ref: str, kind: str):
    """The object's photograph from the museum's own container — never from an external site. `thumb` (480 px JPEG) for
    cards and table rows, `original` for the object page. Staff only (session). Missing → 404, which the templates hide
    (alt="" on a decorative image), so an object without a copy simply shows its initial tile."""
    require_user(request)
    if kind not in ("thumb", "original") or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", ref):
        raise HTTPException(status_code=404)
    key = f"{ref}/{kind}"
    if key in _img_missing and time.time() - _img_missing[key] < 600:
        raise HTTPException(status_code=404)
    if key not in _img_cache:
        try:
            cc = _images()
            name = None
            if kind == "thumb" and cc.get_blob_client(f"{ref}/thumb.jpg").exists():
                name = f"{ref}/thumb.jpg"
            if name is None:                 # v5.13.3: no thumbnail (an intake photograph stored without one) -> serve the original
                blobs = [b.name for b in cc.list_blobs(name_starts_with=f"{ref}/original")]
                if not blobs:
                    raise FileNotFoundError(key)
                name = blobs[0]
            bc = cc.get_blob_client(name)
            props = bc.get_blob_properties()
            data = bc.download_blob().readall()
            ctype = (props.content_settings.content_type if props.content_settings else None) or "image/jpeg"
            if kind == "thumb" and not name.endswith("/thumb.jpg"):
                small = _thumb(data)         # make the small copy now if Pillow is present, and keep it for next time
                if small:
                    try:
                        from azure.storage.blob import ContentSettings
                        cc.upload_blob(f"{ref}/thumb.jpg", small, overwrite=True, content_settings=ContentSettings(content_type="image/jpeg"))
                    except Exception:
                        pass
                    data, ctype = small, "image/jpeg"
        except Exception as exc:
            _img_missing[key] = time.time()       # v5.40.2: logged once per image per 10 minutes, so a storage fault shows in the log
            import logging as _lg
            _lg.getLogger("workbench.images").warning("image %s not served: %s", key, type(exc).__name__)
            raise HTTPException(status_code=404)
        if len(_img_cache) > IMG_CACHE_MAX:
            _img_cache.clear()
        _img_cache[key] = (data, ctype)
    data, ctype = _img_cache[key]
    return Response(content=data, media_type=ctype, headers={"Cache-Control": "private, max-age=86400"})


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = current_user(request)
    if not user:
        return render(request, "welcome.html")
    return RedirectResponse("/objects", status_code=303)

@app.get("/objects", response_class=HTMLResponse)
def objects(request: Request, status: str | None = None, q: str | None = None, rights: str | None = None, lane: str | None = None, page: int = 1):
    user = require_user(request)
    m = read_model()
    everything = list(m["view"].values())
    order = {"PROPOSED": 0, "IMPORTED": 1, "VALIDATED": 2, "PUBLISHED": 3, "WITHDRAWN": 4, "REGISTERED": 5}
    lane = lane if lane in ("any", "cat", "rights", "prov", "info") else None

    def narrow(rs, *, st=None, ri=None, text=None, ln=None):
        if st: rs = [r for r in rs if r.get("status") == st]
        if ri: rs = [r for r in rs if (r.get("rights_hint") or "UNKNOWN") == ri]
        if ln: rs = [r for r in rs if lane_open(r, ln)]
        if text:
            ql = text.lower()
            rs = [r for r in rs if ql in json.dumps(r.get("record") or {}, ensure_ascii=False).lower() or ql in r["objectId"].lower()]
        return rs

    rows = narrow(everything, st=status, ri=rights, text=q, ln=lane)
    rows.sort(key=lambda r: (order.get(r.get("status"), 9), title_of(r)))
    # chip counts follow the other filters (a chip answers "how many if I click this?") — the KPI strip stays global
    for_status = narrow(everything, ri=rights, text=q, ln=lane)
    totals = {s: sum(1 for r in for_status if r.get("status") == s) for s in order}
    for_rights = narrow(everything, st=status, text=q, ln=lane)
    rights_totals: dict[str, int] = {}
    for r in for_rights:
        h = r.get("rights_hint") or "UNKNOWN"; rights_totals[h] = rights_totals.get(h, 0) + 1
    for_lanes = narrow(everything, st=status, ri=rights, text=q)
    lane_totals = {l: sum(1 for r in for_lanes if lane_open(r, l)) for l in ("cat", "rights", "prov", "info", "lic", "loan")}
    global_totals = {s: sum(1 for r in everything if r.get("status") == s) for s in order}
    pages = max(1, -(-len(rows) // PAGE_SIZE))
    page = min(max(1, page), pages)
    start = (page - 1) * PAGE_SIZE
    kpis = {"objects": len(everything), "awaiting": global_totals.get("PROPOSED", 0), "imported": global_totals.get("IMPORTED", 0),
            "published": global_totals.get("PUBLISHED", 0), "events": sum(m["counts"].values())}
    qs = "".join([f"&q={q}" if q else "", f"&status={status}" if status else "", f"&rights={rights}" if rights else "", f"&lane={lane}" if lane else ""])
    return render(request, "objects.html", rows=rows[start:start + PAGE_SIZE], count=len(rows), totals=totals, rights_totals=rights_totals,
                  flash_ok=request.session.pop("flash_ok", None), flash_error=request.session.pop("flash_error", None),
                  lane_totals=lane_totals, lane=lane or "", lanes_all=len(for_lanes), intray=bool(lane) and lane == intray_lane(user),
                  status_all=len(for_status), rights_all=len(for_rights),
                  kpis=kpis, status=status or "", q=q or "", rights=rights or "", page=page, pages=pages, start=start, qs=qs,
                  title_of=(lambda r, _l=lang_of(request): title_of(r, _l)), active_tab="proposals" if (status == "PROPOSED" or lane) else "queue")


@app.get("/boards", response_class=HTMLResponse)
def boards_page(request: Request, which: str = "museum"):
    """v5.13 — the two boards (D-31): ?which=museum (default) · ?which=operator."""
    require_user(request)
    m = read_model()
    b = boards(m["view"], m["events"], m["counts"])
    which = "operator" if which == "operator" else "museum"
    vc = visitor_counts()                                            # v5.26: None unless VISITOR_LOG_WORKSPACE_ID is set and readable
    b["museum"]["visitors"]["counts"] = vc
    b["operator"]["visitors"] = vc                                   # v5.27: the operator tab shows the guide too (Alex, 12 Oct)
    return render(request, "boards.html", board=b, which=which, museum=b["museum"], operator=b["operator"], active_tab="boards",
                  insights_url=os.environ.get("INSIGHTS_WORKBOOK_URL", ""), version=VERSION, asof=model_asof(m))


def model_asof(m: dict) -> str | None:
    """v5.34: the moment the read model was folded (UTC, to the second) - the board and its lists say which copy they were computed from."""
    at = m.get("at")
    return datetime.datetime.fromtimestamp(at, datetime.timezone.utc).isoformat(timespec="seconds") if at else None


@app.get("/boards/{which}/{key}", response_class=HTMLResponse)
def board_list_page(request: Request, which: str, key: str, page: int = 1):
    """v5.34 - a tile's list (Alex, 14 Oct: "clicking on it should give me what 7 works and where are they"): the rows of BOARD_SETS[key],
    the very rows the board counted, from the same read model. The same check as /boards: signed in, whatever the role."""
    require_user(request)
    m = read_model()
    lang = lang_of(request)
    lst = board_list(which, key, m["view"], m["events"], m["counts"], lang, page=page)
    if lst is None:
        raise HTTPException(status_code=404, detail=i18n.t(lang, "bl.notfound"))
    return render(request, "board_list.html", active_tab="boards", version=VERSION, asof=model_asof(m), **lst)


# ----------------------------------------------------------------------------- loans (v5.22, E-21) - a partner's request, the assistant's feasibility (live), the head of collections' answer
@app.get("/objects/{ref}/loan/new", response_class=HTMLResponse)
def loan_form(request: Request, ref: str, borrower: str = "", venue: str = "", city: str = "", country: str = "", loan_from: str = "", until: str = "", exhibition: str = ""):
    user = require_user(request)
    if not can(user, "loan_request"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    try: from . import maquette          # the container runs the app as a package (uvicorn app.main:app) - 8 Oct 2026: 'import maquette' alone raised ModuleNotFoundError live
    except (ImportError, KeyError): import maquette   # the offline tests import the file by path (an exec'd slice has no package: KeyError)
    values = request.session.pop("loan_values", None) or {k: v for k, v in (("borrower", borrower), ("venue", venue), ("city", city), ("country", country), ("loan_from", loan_from), ("until", until), ("exhibition", exhibition)) if v}   # v5.23: the dossier's link prefills the partner's request
    return render(request, "loan.html", rec=rec, title=title_of(rec, lang_of(request)), csrf=csrf_token(request), values=values,
                  error=request.session.pop("flash_error", None), feas=maquette.feasibility(rec, country.strip() or "eu"), active_tab="plan" if country else "queue")


@app.post("/objects/{ref}/loan/new")
async def loan_submit(request: Request, ref: str):
    user = require_user(request)
    form = await request.form()
    _check(request, user, "loan_request", form.get("csrf", ""))
    v = {k: (form.get(k) or "").strip() for k in ("borrower", "venue", "city", "country", "loan_from", "until", "exhibition", "purpose")}
    if not v["borrower"] or not v["country"]:
        request.session["flash_error"] = i18n.t(lang_of(request), "loan.err.required"); request.session["loan_values"] = v
        return RedirectResponse(f"/objects/{ref}/loan/new", status_code=303)
    for k in ("loan_from", "until"):
        if v[k] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v[k]):
            request.session["flash_error"] = i18n.t(lang_of(request), "info.err.date"); request.session["loan_values"] = v
            return RedirectResponse(f"/objects/{ref}/loan/new", status_code=303)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    try:
        write_event(ref, "LoanRequested", {**v, "channel": "workbench", "role": user.get("roles")}, user)
    except HTTPException:
        raise
    except Exception as ex:
        return _fail(request, ref, ex)
    return RedirectResponse(f"/objects/{ref}?done=loan_requested#lane-loan", status_code=303)


@app.post("/objects/{ref}/loan/{req_seq}")
async def loan_decide(request: Request, ref: str, req_seq: int, action: str = Form(...), reason: str = Form(""), csrf: str = Form("")):
    """Agree or decline a loan request. The event carries the feasibility the person saw (Maquette, computed live) - the assistant
    never writes a loan event; the person's signature does."""
    user = require_user(request)
    _check(request, user, "loan", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    q = next((x for x in loan_requests(rec) if x["seq"] == req_seq), None)
    if not q or not q["waits"]:
        request.session["flash_error"] = i18n.t(lang_of(request), "lic.err.state"); return RedirectResponse(f"/objects/{ref}#lane-loan", status_code=303)
    try: from . import maquette          # the container runs the app as a package (uvicorn app.main:app) - 8 Oct 2026: 'import maquette' alone raised ModuleNotFoundError live
    except (ImportError, KeyError): import maquette   # the offline tests import the file by path (an exec'd slice has no package: KeyError)
    feas = maquette.feasibility(rec, q.get("country") or "eu")
    snapshot = {"flag": feas["flag"], "codes": [x["code"] for x in feas["reasons"]], "version": feas["version"]}
    try:
        if action == "agree":
            write_event(ref, "LoanAgreed", {"request_seq": req_seq, "borrower": q.get("borrower"), "venue": q.get("venue"), "city": q.get("city"), "country": q.get("country"),
                                            "loan_from": q.get("loan_from"), "until": q.get("until"), "feasibility": snapshot, "note": reason.strip(), "role": user.get("roles")}, user)
            return RedirectResponse(f"/objects/{ref}?done=loan_agreed#lane-loan", status_code=303)
        if action == "decline":
            if not reason.strip():
                request.session["flash_error"] = i18n.t(lang_of(request), "err.reason"); return RedirectResponse(f"/objects/{ref}#lane-loan", status_code=303)
            write_event(ref, "LoanDeclined", {"request_seq": req_seq, "reason": reason.strip(), "feasibility": snapshot, "role": user.get("roles")}, user)
            return RedirectResponse(f"/objects/{ref}?done=loan_declined#lane-loan", status_code=303)
        raise HTTPException(400, "unknown action")
    except HTTPException:
        raise
    except Exception as ex:
        return _fail(request, ref, ex)


@app.post("/objects/{ref}/loan/{req_seq}/terms")
async def loan_terms_submit(request: Request, ref: str, req_seq: int):
    """v5.40 (unit 42): the money on an agreed loan - basis, amount, partner, period, the signed agreement's link - recorded by the person who
    signs for loans. A later record replaces the earlier one on the page and in every count; the ledger keeps both.
    v5.41.3 (unit 48): the signed agreement's PDF may be uploaded with the terms (or instead of the link); without a new upload, the file
    on record carries forward."""
    user = require_user(request)
    if AG.too_long(request.headers.get("content-length")):     # v5.41.3: more than one agreement and its form - refused unread
        request.session["flash_error"] = i18n.t(lang_of(request), "agreement.err.size"); return RedirectResponse(f"/objects/{ref}#lane-loan", status_code=303)
    form = await request.form()
    _check(request, user, "loan", form.get("csrf", ""))
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    q = next((x for x in loan_requests(rec) if x["seq"] == req_seq), None)
    if not q or (q.get("decision") or {}).get("type") != "LoanAgreed":
        request.session["flash_error"] = i18n.t(lang_of(request), "lic.err.state"); return RedirectResponse(f"/objects/{ref}#lane-loan", status_code=303)
    up, prev = _upload_of(form), (q.get("terms") or {}).get("agreement_file")    # v5.41.3
    payload, err = loan_terms_from_form({k: form.get(k) for k in LOAN_TERM_FIELDS}, q, has_file=up is not None or bool(prev))
    if not err and (up is not None or prev):
        f, err = await _agreement_take(up, "loans", ref, req_seq, prev, user)
        payload = {**payload, "agreement_file": f} if not err else payload
    if err:
        request.session["flash_error"] = i18n.t(lang_of(request), err); return RedirectResponse(f"/objects/{ref}#lane-loan", status_code=303)
    try:
        write_event(ref, "LoanTermsRecorded", {**payload, "role": user.get("roles")}, user)
    except HTTPException:
        raise
    except Exception as ex:
        return _fail(request, ref, ex)
    return RedirectResponse(f"/objects/{ref}?done=loan_terms#lane-loan", status_code=303)


@app.get("/partnerships", response_class=HTMLResponse)
def partnerships_page(request: Request, id: str = ""):
    """v5.40 (unit 42): the partnerships - each groups agreed loans (an exhibition, or several loans to one partner) and records its income,
    from the signed agreement. Read by everyone signed in; recorded by the person who signs for loans."""
    user = require_user(request)
    lang = lang_of(request)
    m = read_model(); recs = list(m["view"].values())
    idx = partnerships_index(recs)
    agreed = agreed_loans(recs, idx, lang)
    edit = idx.get(id) if id else None
    values = request.session.pop("ptn_values", None) or (dict(edit) if edit else {})
    picked = set(request.session.pop("ptn_picked", None) or [f"{x.get('ref')}:{x.get('request_seq')}" for x in ((edit or {}).get("members") or [])])
    titles = {x["key"]: x["title"] for x in agreed}
    rows = [{**p, "per_year": per_year_eur(p.get("income_eur"), p.get("period_from"), p.get("period_to")), "income_text": eur(p.get("income_eur")),
             "loans": [{"ref": x.get("ref"), "seq": x.get("request_seq"), "title": titles.get(f"{x.get('ref')}:{x.get('request_seq')}") or x.get("ref")} for x in p.get("members") or []]}
            for p in sorted(idx.values(), key=lambda p: (str(p.get("period_from") or ""), str(p.get("partnership_id"))), reverse=True)]
    docs = _ptn_agreement_view(recs, lang)                 # v5.41.3 (unit 48): each partnership's signed PDF, its versions, its state
    rows = [{**p, "agreement": docs.get(str(p.get("partnership_id")))} for p in rows]
    return render(request, "partnerships.html", active_tab="plan", version=VERSION, rows=rows, agreed=agreed, edit=edit, values=values, picked=picked,
                  csrf=csrf_token(request), can_loan=can(user, "loan"), error=request.session.pop("flash_error", None), ok=request.session.pop("flash_ok", None),
                  can_loan_doc=can(user, "loan_doc"))


@app.post("/partnerships")
async def partnerships_submit(request: Request):
    """v5.40 (unit 42): record a partnership, or its next version. The record is written whole on every object whose loan it lists and on
    those it no longer lists (one event each, in one batch); the board and the report read the highest version, so the income counts once."""
    import urllib.parse
    user = require_user(request)
    lang = lang_of(request)
    if AG.too_long(request.headers.get("content-length")):     # v5.41.3: more than one agreement and its form - refused unread
        request.session["flash_error"] = i18n.t(lang, "agreement.err.size"); return RedirectResponse("/partnerships#ptn-form", status_code=303)
    form = await request.form()
    _check(request, user, "loan", form.get("csrf", ""))
    m = read_model(); recs = list(m["view"].values())
    idx = partnerships_index(recs)
    picked = form.getlist("loan")
    now = datetime.datetime.now(datetime.timezone.utc)
    up, prev = _upload_of(form), (idx.get(str(form.get("partnership_id") or "")) or {}).get("agreement_file")    # v5.41.3
    payload, err = partnership_from_form({k: form.get(k) for k in PARTNERSHIP_FIELDS}, picked, agreed_loans(recs, idx, lang), idx,
                                         now.strftime("%Y%m%d-%H%M%S"), now_iso(), has_file=up is not None or bool(prev))
    if not err and (up is not None or prev):
        f, err = await _agreement_take(up, "partnerships", payload["partnership_id"], None, prev, user)
        payload = {**payload, "agreement_file": f} if not err else payload
    back = "/partnerships" + (("?" + urllib.parse.urlencode({"id": form.get("partnership_id")})) if form.get("partnership_id") else "")
    if err:
        request.session["flash_error"] = i18n.t(lang, err)
        request.session["ptn_values"] = {k: str(form.get(k) or "") for k in PARTNERSHIP_FIELDS}; request.session["ptn_picked"] = [str(x) for x in picked]
        return RedirectResponse(back + "#ptn-form", status_code=303)
    pid = payload["partnership_id"]
    refs = sorted({str(x.get("ref")) for x in ((idx.get(pid) or {}).get("members") or [])} | {x["ref"] for x in payload["members"]})
    try:
        write_many([(ref, "PartnershipRecorded", {**payload, "role": user.get("roles")}) for ref in refs], user)
    except Exception as ex:
        request.session["flash_error"] = f"{type(ex).__name__}: {str(ex)[:300]}"
        return RedirectResponse(back + "#ptn-form", status_code=303)
    request.session["flash_ok"] = i18n.t(lang, "partner.done", id=pid, n=len(payload["members"]))
    return RedirectResponse(f"/partnerships#{pid}", status_code=303)


# ----------------------------------------------------------------------------- v5.41.3 BEGIN (20 Oct 2026, unit 48) - the signed agreement's PDF
# Alex, 20 Oct 2026, 17:40: "Upload, or link". The PDF goes to the private 'documents' container (identity only, never public, never
# indexed); the event names it with its SHA-256; staff in the loan roles download it as an attachment. The rules are in agreements.py.
_doc_store = None
_AG_STATE: dict = {}                                       # path -> (when checked, state): the page asks storage once in 10 minutes


def _documents():
    global _doc_store
    if _doc_store is None:
        from azure.storage.blob import ContainerClient
        _doc_store = AG.AzureBlobs(ContainerClient(DOCUMENTS_ACCOUNT_URL, DOCUMENTS_CONTAINER, credential=_credential()))
    return _doc_store


def _upload_of(form):
    """The PDF chosen in the form, or None (a form sent without a file has an empty part with no name)."""
    up = form.get("agreement_file")
    return up if up is not None and not isinstance(up, str) and getattr(up, "filename", "") else None


async def _agreement_take(up, kind: str, key: str, seq, prev, user: dict):
    """(the agreement_file to record, None) or (None, the i18n key of what is wrong). No new upload: the file on record carries forward."""
    if up is None:
        return prev, None
    data = await up.read(AG.MAX_BYTES + 1)                 # never more than one agreement read into memory
    try:
        store = _documents()
    except Exception:
        return None, "agreement.err.store"
    return AG.receive(store, kind, key, seq, data, getattr(up, "filename", ""), user, now_iso(), prev)


def _agreement_state(f: dict) -> str:
    hit = _AG_STATE.get(f.get("path"))
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    try:
        st = AG.state(_documents(), f)
    except Exception:
        st = "unknown"
    if st != "unknown":
        _AG_STATE[f.get("path")] = (time.time(), st)
    return st


def _agreement_files_view(files: list[dict], lang: str) -> dict | None:
    """The files as the page shows them, newest first: the size in the reader's language and the upload's date; the newest one's state."""
    if not files:
        return None
    return {"files": [{**f, "size_text": AG.size_text(f.get("bytes"), lang), "when_text": i18n.fmt_ts(f.get("uploaded_at"), lang).split(",")[0]} for f in files],
            "state": _agreement_state(files[0])}


def _terms_files(rec: dict | None, req_seq: int) -> list[dict]:
    return AG.versions([e for e in ((rec or {}).get("loans") or {}).get("events") or []
                        if e.get("type") == "LoanTermsRecorded" and int(e.get("request_seq") or 0) == int(req_seq)])


def _ptn_files(recs, pid: str) -> list[dict]:
    return AG.versions([e for r in recs for e in ((r or {}).get("loans") or {}).get("events") or []
                        if e.get("type") == "PartnershipRecorded" and str(e.get("partnership_id")) == str(pid)])


def _ptn_agreement_view(recs, lang: str) -> dict:
    pids = {str(e.get("partnership_id")) for r in recs for e in ((r or {}).get("loans") or {}).get("events") or []
            if e.get("type") == "PartnershipRecorded" and isinstance(e.get("agreement_file"), dict)}
    return {pid: _agreement_files_view(_ptn_files(recs, pid), lang) for pid in sorted(pids)}


def _agreement_response(request: Request, user: dict, files: list[dict], v: int, what: str) -> Response:
    """The file asked for, as an attachment - or 404 when there is none, 409 when it no longer matches its fingerprint. Logged either way."""
    f = AG.pick(files, v)
    if not f:
        raise HTTPException(status_code=404, detail=i18n.t(lang_of(request), "err.notfound"))
    status, headers, body, st = AG.fetch(_documents(), f)
    _AG_STATE[f["path"]] = (time.time(), st)
    print(f"workbench: agreement {what} v{f.get('version')} {st} - {f['path']} - for {user.get('upn')}", flush=True)
    if status != 200:
        raise HTTPException(status_code=status, detail=i18n.t(lang_of(request), "agreement.err." + st))
    return Response(content=body, status_code=200, headers=headers)


@app.get("/objects/{ref}/loan/{req_seq}/agreement")
def loan_agreement(request: Request, ref: str, req_seq: int, v: int = 0):
    """The signed agreement of a loan's terms - the newest version, or ?v=N. Staff in the loan roles only: no session 404, another role 403."""
    user = current_user(request)
    deny = AG.access(user, can(user, "loan_doc"))
    if deny:
        raise HTTPException(status_code=deny)
    return _agreement_response(request, user, _terms_files(read_model()["view"].get(ref), req_seq), v, f"{ref} loan {req_seq}")


@app.get("/partnerships/{pid}/agreement")
def partnership_agreement(request: Request, pid: str, v: int = 0):
    """The signed agreement of a partnership - the newest version, or ?v=N. The same people as a loan's."""
    user = current_user(request)
    deny = AG.access(user, can(user, "loan_doc"))
    if deny:
        raise HTTPException(status_code=deny)
    return _agreement_response(request, user, _ptn_files(list(read_model()["view"].values()), pid), v, f"partnership {pid}")
# ----------------------------------------------------------------------------- v5.41.3 END


# ----------------------------------------------------------------------------- v5.42.0 BEGIN (21 Oct 2026, unit 53): Maquette groups by meaning (MAQUETTE_MODEL)
def maquette_meaning(maquette, theme: str, recs: list, period, domain, lang: str, destination: str):
    """None while MAQUETTE_MODEL is off - the page is v5.41's. On: the groups by meaning (maquette_model.py, within 15 s), or why the
    page keeps v0.3.0's word grouping. Read-only, like the rest of the planner: nothing is written."""
    try: from . import maquette_model
    except (ImportError, KeyError): import maquette_model
    if not maquette_model.on():
        return None
    return maquette_model.on_the_clock(theme, recs, period, domain, lang, destination)


def plan_rows(maquette, works: str, theme: str, recs: list, destination: str, k: int, period, domain):
    """The shortlist the dossier, the CSV and the loan request share: a group the curator took (?works=) - the same rules' rows - or the
    search as before."""
    refs = maquette.parse_refs(works) if (works and hasattr(maquette, "parse_refs")) else []
    if refs:
        return maquette.rows_for_refs(refs, recs, destination)
    return maquette.shortlist(theme, recs, destination=destination, k=k, period=period, domain=domain) if (theme or period or domain) else []
# ----------------------------------------------------------------------------- v5.42.0 END


@app.get("/plan", response_class=HTMLResponse)
def plan_page(request: Request, theme: str = "", destination: str = "eu", k: int = 10, domain: str = "", year_from: str = "", year_to: str = "", works: str = ""):
    """v5.20 - Maquette v0 (E-13b): plan an exhibition or answer a loan request. Read-only: a theme (and a destination) in, a ranked
    shortlist with a feasibility flag and the reasons out. Writes nothing - L1 assist. Curators and the head of collections.
    v5.23 (8 Oct): after the shortlist, the DOSSIER - the paperwork each work's conditions call for and the cost at the museum's own
    tariff, the insurance premium on the agreed value the curator types (v_<ref> in the query; the assistant never values a work) -
    and the loans half of the tab: requests to decide, loans agreed, works out today."""
    user = require_user(request)
    if not can(user, "plan"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    try: from . import maquette          # the container runs the app as a package (uvicorn app.main:app) - 8 Oct 2026: 'import maquette' alone raised ModuleNotFoundError live
    except (ImportError, KeyError): import maquette   # the offline tests import the file by path (an exec'd slice has no package: KeyError)
    m = read_model()
    period = None
    try:
        if year_from.strip() or year_to.strip():
            period = (int(year_from or 0), int(year_to or 2100))
    except ValueError:
        period = None
    rows, summ, doss = [], None, None
    theme_period = maquette.theme_period(theme) if (theme.strip() and not period) else None  # v5.40.3: a year typed in the theme is a period
    refs = maquette.parse_refs(works) if hasattr(maquette, "parse_refs") else []                # v5.42.0 (unit 53): a group taken to the dossier
    if refs:
        rows = maquette.rows_for_refs(refs, list(m["view"].values()), destination.strip() or "eu")
        summ = maquette.summary(rows)
    elif theme.strip() or period or domain.strip():                                          # v5.40.3: a period or a domain alone runs the search
        rows = maquette.shortlist(theme.strip(), list(m["view"].values()), destination=destination.strip() or "eu", k=max(1, min(int(k or 10), 50)),
                                  period=period, domain=domain.strip() or None)
        summ = maquette.summary(rows)
    if rows or summ:
        values = {key[2:]: val for key, val in request.query_params.items() if key.startswith("v_") and val.strip()}
        doss = maquette.dossier(rows, m["view"], destination.strip() or "eu", values)
    meaning = maquette_meaning(maquette, theme.strip(), list(m["view"].values()), period, domain.strip() or None, lang_of(request), destination.strip() or "eu") \
        if (theme.strip() and not refs) else None                                              # v5.42.0 (unit 53): MAQUETTE_MODEL
    loans = maquette.loans_overview(list(m["view"].values()), loan_requests)
    return render(request, "plan.html", rows=rows, summary=summ, dossier=doss, loans=loans, theme=theme, destination=destination, k=k, domain=domain, year_from=year_from, year_to=year_to,
                  theme_period=theme_period, meaning=meaning, works=",".join(refs),
                  title_of=(lambda r, _l=lang_of(request): title_of(r, _l)), active_tab="plan", maquette_version=maquette.VERSION,
                  can_loan_request=can(user, "loan_request"), can_loan=can(user, "loan"),
                  csrf=csrf_token(request) if can(user, "loan_request") else "",                       # v5.25: the dossier's request form
                  flash_ok=request.session.pop("flash_ok", None), flash_error=request.session.pop("flash_error", None))


@app.post("/plan/loan")
async def plan_loan_submit(request: Request):
    """v5.25 (12 Oct 2026; Alex: "when registering the loan request it should contain the pieces identified in the previous step as well
    as costs total"): ONE request for the selection. The server re-runs the shortlist and the dossier from the same inputs (it never takes a
    cost from the browser) and writes a LoanRequested on every work that travels - each carrying the whole dossier (the works, their
    paperwork, the costs at the museum's tariff, the totals) and its own line. The head of collections still decides work by work."""
    user = require_user(request)
    form = await request.form()
    _check(request, user, "loan_request", form.get("csrf", ""))
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(_plan_loan, request, user, form)


def _plan_loan(request: Request, user: dict, form) -> RedirectResponse:
    try: from . import maquette
    except (ImportError, KeyError): import maquette
    import urllib.parse
    lang = lang_of(request)
    g = lambda key: str(form.get(key) or "").strip()
    theme, destination = g("theme"), g("destination") or "eu"
    try:
        k = max(1, min(int(g("k") or 10), 50))
    except ValueError:
        k = 10
    period = None
    try:
        if g("year_from") or g("year_to"):
            period = (int(g("year_from") or 0), int(g("year_to") or 2100))
    except ValueError:
        period = None
    back = "/plan?" + urllib.parse.urlencode({"theme": theme, "destination": destination, "k": k, "domain": g("domain"), "year_from": g("year_from"), "year_to": g("year_to"),
                                              **({"works": g("works")} if g("works") else {})})   # v5.42.0: a group's works come back with it
    v = {key: g(key) for key in ("borrower", "venue", "city", "country", "loan_from", "until", "exhibition", "purpose")}
    v["country"] = v["country"] or destination
    v["exhibition"] = v["exhibition"] or theme
    if not v["borrower"]:
        request.session["flash_error"] = i18n.t(lang, "loan.err.required")
        return RedirectResponse(back + "#dossier-request", status_code=303)
    for key in ("loan_from", "until"):
        if v[key] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v[key]):
            request.session["flash_error"] = i18n.t(lang, "info.err.date")
            return RedirectResponse(back + "#dossier-request", status_code=303)
    m = read_model()
    rows = plan_rows(maquette, g("works"), theme, list(m["view"].values()), destination, k, period, g("domain") or None)   # v5.40.3; v5.42.0: or a group's works
    values = {key[2:]: val for key, val in form.items() if key.startswith("v_") and str(val).strip()}
    doss = maquette.dossier(rows, m["view"], destination, values)
    travel = [d for d in doss["rows"] if d["travels"]]
    if not travel:
        request.session["flash_error"] = i18n.t(lang, "plan.req.err.none")
        return RedirectResponse(back + "#dossier", status_code=303)
    dossier_id = "DOS-" + datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    keys = ("ref", "title", "author", "date", "category", "flag", "fee", "packing", "condition", "transport", "courier", "value", "premium", "subtotal", "total")
    snapshot = {"works": [{**{key: d.get(key) for key in keys}, "paperwork": [{"en": x.get("en"), "fr": x.get("fr")} if isinstance(x, dict) else {"en": str(x), "fr": str(x)} for x in (d.get("paperwork") or [])]} for d in travel],
                "totals": doss["totals"], "travelling": doss["travelling"], "not_travelling": doss["not_travelling"], "missing_values": doss["missing_values"],
                "zone": doss["zone"], "insurance_rate_pct": doss["insurance_rate_pct"], "tariff_version": doss["tariff_version"], "maquette_version": doss["version"],
                "theme": theme, "destination": destination}
    items = []
    for d in travel:
        this = {key: d.get(key) for key in ("category", "flag", "fee", "packing", "condition", "transport", "courier", "value", "premium", "subtotal", "total")}
        items.append((d["ref"], "LoanRequested", {**v, "channel": "plan", "role": user.get("roles"), "dossier_id": dossier_id, "dossier": snapshot, "this_work": this}))
    try:
        n = write_many(items, user)
    except Exception as ex:
        request.session["flash_error"] = f"{type(ex).__name__}: {str(ex)[:300]}"
        return RedirectResponse(back + "#dossier-request", status_code=303)
    total = f"{doss['totals']['total']:,.0f}".replace(",", "\u202f" if lang == "fr" else ",")
    request.session["flash_ok"] = i18n.t(lang, "plan.req.done", id=dossier_id, n=n, total=total)
    return RedirectResponse(back + "#loans", status_code=303)


@app.get("/plan.csv")
def plan_csv(request: Request, theme: str = "", destination: str = "eu", k: int = 10, domain: str = "", year_from: str = "", year_to: str = "", works: str = ""):
    user = require_user(request)
    if not can(user, "plan"):
        raise HTTPException(403)
    import csv, io
    try: from . import maquette          # the container runs the app as a package (uvicorn app.main:app) - 8 Oct 2026: 'import maquette' alone raised ModuleNotFoundError live
    except (ImportError, KeyError): import maquette   # the offline tests import the file by path (an exec'd slice has no package: KeyError)
    m = read_model(); lang = lang_of(request)
    try:                                                                                     # v5.40.3: as the page reads them
        period = (int(year_from or 0), int(year_to or 2100)) if (year_from.strip() or year_to.strip()) else None
    except ValueError:
        period = None
    rows = plan_rows(maquette, works, theme.strip(), list(m["view"].values()), destination.strip() or "eu", max(1, min(int(k or 10), 50)), period, domain.strip() or None)   # v5.42.0: or a group's works
    values = {key[2:]: val for key, val in request.query_params.items() if key.startswith("v_") and val.strip()}
    doss = maquette.dossier(rows, m["view"], destination.strip() or "eu", values)
    by_ref = {d["ref"]: d for d in doss["rows"]}
    L = "en" if lang == "en" else "fr"
    buf = io.StringIO(); w = csv.writer(buf, delimiter=";")
    w.writerow(["ref", "title", "author", "date", "domain", "score", "why", "feasibility", "reasons",
                "category", "paperwork", "fee_eur", "packing_eur", "condition_report_eur", "transport_share_eur", "courier_share_eur", "agreed_value_eur", "insurance_premium_eur", "total_eur"])
    for r in rows:
        d = by_ref.get(r["ref"], {})
        w.writerow([r["ref"], r["title"], r["author"], r["date"], r["domain"], r["score"], " | ".join(f"{a}: {b}" for a, b in r["why"]), r["feasibility"]["flag"],
                    " | ".join(x[L] for x in r["feasibility"]["reasons"]),
                    d.get("category"), " | ".join(x[L] for x in d.get("paperwork") or []), d.get("fee"), d.get("packing"), d.get("condition"), d.get("transport"), d.get("courier"),
                    d.get("value") if d.get("value") is not None else "", d.get("premium") if d.get("premium") is not None else "", d.get("total")])
    t = doss["totals"]
    w.writerow(["TOTAL", "", "", "", "", "", "", f"{doss['travelling']} travel", f"{doss['not_travelling']} do not", "", doss["tariff_version"], t["fee"], t["packing"], t["condition"], t["transport"], t["courier"], t["value"], t["premium"], t["total"]])
    from fastapi.responses import Response
    return Response(("\ufeff" + buf.getvalue()).encode("utf-8"), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="shortlist.csv"'})


@app.get("/events", response_class=HTMLResponse)
def events_page(request: Request, limit: int = 100):
    user = require_user(request)
    m = read_model()
    allev = [e for evs in m["events"].values() for e in evs]
    allev.sort(key=lambda e: (str(e.get("ts") or ""), int(e.get("seq") or 0)), reverse=True)
    limit = min(max(10, limit), 500)
    rows = [{"e": e, "title": title_of(m["view"].get(e["objectId"], {"objectId": e["objectId"]}), lang_of(request)),
             "inventory": (m["view"].get(e["objectId"]) or {}).get("inventory")} for e in allev[:limit]]
    return render(request, "events.html", rows=rows, total=len(allev), shown=len(rows), active_tab="register")

@app.get("/objects/{ref}", response_class=HTMLResponse)
def object_detail(request: Request, ref: str):
    if ref == "new":                       # v5.8.2: routes match in declaration order — the intake page is declared further down
        return intake_form(request)
    user = require_user(request)
    m = read_model()
    rec, events = m["view"].get(ref), m["events"].get(ref, [])
    if rec is None or request.query_params.get("done") in RUN_DONE or watch_left(open_run(rec, events)) or watch_left(open_licence_request(events)):
        try:                                                # v5.33: a run open (or just asked for): the page is built from the object's own events, read now
            fresh, evs = fresh_object(ref)
            if fresh:
                rec, events = fresh, evs
        except Exception:
            pass                                            # the store did not answer: the shared copy is shown and the page keeps watching
    if not rec:
        raise HTTPException(status_code=404, detail=i18n.t(lang_of(request), "err.notfound"))
    run = open_run(rec, events)
    lic = open_licence_request(events)                              # v5.42.3 (24b part K): an unanswered licence request is watched the same way
    if lic and (not run or watch_left(lic) > watch_left(run)):
        run = lic
    watch = {"left": watch_left(run), "seq": last_seq(events), "every": WATCH_EVERY_S} if run else None
    lang = lang_of(request)
    record, info_note = info_display(rec.get("record") or {}, lang)   # v5.18.1: a practical-information entry in the reader's language
    checks = rec.get("checks") or {}
    proposals = [{**p, "rows": i18n.proposal_rows(record, p.get("proposal") or {}, lang),
                  "flags": [i18n.flag_text(fl, lang) for fl in (p.get("data_quality_flags") or [])],
                  "check": checks.get(int(p.get("seq") or 0)),
                  "tools": [i18n.tool_text(u, lang) for u in (p.get("tools_used") or [])]} for p in rec.get("proposals", [])]   # v5.12: what Folio looked up; v5.13.4: the template shows the latest first
    flash_error = request.session.pop("flash_error", None)
    return render(request, "object.html", rec=rec, record=record, rec_status=rec.get("status"), proposals=proposals,
                  watch=watch, auto_refresh=bool(watch and watch["left"]),   # v5.33: the 3-s watch, and the 12-s reload only without script; 3 minutes at most
                  lanes=rec.get("lanes") or lanes_of(rec), rx=i18n.rights_texts(rec.get("rights_decision"), lang_of(request)),
                  source_museum=rec.get("source_museum"), events=events, title=title_of(rec, lang), info_note=info_note, active_tab="queue",
                  can_cat=can(user, "cat"), can_validate=can(user, "validate"), can_info=can(user, "info"), can_rights=can(user, "rights"), can_prov=can(user, "prov"), can_content=can(user, "content"),
                  can_collection=can(user, "collection"), collection_statuses=COLLECTION_STATUSES,
                  can_lic=can(user, "lic"), can_lic_request=can(user, "lic_request"), licence_rows=licence_requests(rec), licensable=rec.get("licensable"),
                  can_loan=can(user, "loan"), can_loan_request=can(user, "loan_request"), loan_rows=_loan_rows_with_feasibility(rec),
                  csrf=csrf_token(request), done=request.query_params.get("done"), flash_error=flash_error,
                  rights_statuses=list(DECISION_STATUSES),
                  can_loan_doc=can(user, "loan_doc"), agreement_view=_loan_agreement_view(rec, lang))   # v5.41.3 (unit 48)


def _loan_agreement_view(rec: dict, lang: str) -> dict:
    """state). Storage is asked only when a file exists - an object without one costs nothing."""
    seqs = sorted({int(e.get("request_seq") or 0) for e in ((rec.get("loans") or {}).get("events") or [])
                   if e.get("type") == "LoanTermsRecorded" and isinstance(e.get("agreement_file"), dict)})
    return {n: _agreement_files_view(_terms_files(rec, n), lang) for n in seqs}

@app.get("/api/objects/{ref}")
def object_json(request: Request, ref: str):
    require_user(request)
    m = read_model()
    if ref not in m["view"]: raise HTTPException(404)
    return JSONResponse({"record": m["view"][ref], "events": m["events"].get(ref, [])})

NO_STORE = {"Cache-Control": "no-store"}


@app.get("/api/objects/{ref}/working")
def object_working(request: Request, ref: str):
    """v5.33 - what the object page asks every 3 s while the assistants (or the research) work on it: the object's latest event number
    and whether a run is still open, from that object's own events read now (one small query) - never the shared 30-s copy. The fresh
    events are laid over the shared copy, so the reload that follows shows the answer at once. Signed-in people only, as the page."""
    require_user(request)
    try:
        rec, evs = fresh_object(ref)
    except Exception:
        return JSONResponse({"error": "store"}, status_code=503, headers=NO_STORE)
    if not rec:
        return JSONResponse({"error": "not found"}, status_code=404, headers=NO_STORE)
    return JSONResponse({"seq": last_seq(evs), "working": bool(open_run(rec, evs) or open_licence_request(evs))}, headers=NO_STORE)   # v5.42.3: or a licence request

# ----------------------------------------------------------------------------- decisions (E-04, first half — v5.7)
WORKBENCH_EVENTS = ("RecordEdited", "RecordValidated", "RightsDetermined", "ProvenanceReviewed", "Withdrawn", "WithdrawalAcknowledged",   # v5.39 (E-11)   # v5.28: DepositorConsentRecorded no longer written (a letter changes no decision)
                    "ObjectRegistered", "MetadataImported", "MediaAttached", "AssistantsRequested",
                    "ObjectStatusChanged",
                    "LicenceRequested", "LicenceIssued", "LicenceDeclined",   # v5.18.2:
                    "InvoiceIssued", "PaymentReceived",   # v5.36 (L-08): a signed paid licence's invoice, in the same request, and the payments recorded against it
                    "LoanRequested", "LoanAgreed", "LoanDeclined",
                    "LoanTermsRecorded", "PartnershipRecorded",   # v5.40 (unit 42): the money an agreed loan's convention records; a partnership's loans and income
                    "ContentFlagged", "ContentCleared")   # v5.22: a partner's loan request and the head of collections' answer (E-21); the feasibility is derived live (Maquette), never a stored agent event a person's licence events (E-05b); LicenceAssessed is the assistant's, LicenceRevoked the assistant's after a revocation   # allow-list: never Published
LANE_ROLES = {"info": {"VisitorServices", "Curator", "HeadOfCollections", "Admin"},   # v5.18 - practical information: write it, validate it as written
              "cat": {"Curator", "HeadOfCollections", "DocumentationOfficer", "Admin"},
              "intake": {"DocumentationOfficer", "Curator", "HeadOfCollections", "Admin"},
              "import": {"DocumentationOfficer", "HeadOfCollections", "Admin"},   # v5.41 (unit 46): the Import page - a batch of the museum's records
              "validate": {"Curator", "HeadOfCollections", "Admin"},          # gate 1 — a curator's signature
              "rights": {"RightsOfficer", "HeadOfCollections", "Admin"},
              "prov": {"Curator", "HeadOfCollections", "Admin"},
              "content": {"Curator", "HeadOfCollections", "Admin"},       # v5.38 (E-20): read a content flag and clear it with a reason
              "collection": {"Curator", "HeadOfCollections", "Admin"},        # v5.11 — the object's status: left the collection / back
              "lic": {"RightsOfficer", "HeadOfCollections", "Admin"},          # v5.19 — sign or decline a rate-card licence
              "lic_request": {"RightsOfficer", "VisitorServices", "HeadOfCollections", "Admin"},   # v5.19 — register a request (the image service types it from the mailbox)
              "plan": {"Curator", "HeadOfCollections", "Admin"},                  # v5.20 — plan an exhibition / assess a loan (Maquette, read-only)
              "loan": {"Curator", "HeadOfCollections", "Admin"},                  # v5.22 — agree or decline a loan (the head of collections; the curator in the demonstration)
              "loan_request": {"Curator", "HeadOfCollections", "VisitorServices", "Admin"},   # v5.22 — register a partner's request (the loans office types it)
              "loan_doc": {"Curator", "HeadOfCollections", "VisitorServices", "Admin"},       # v5.41.3 (unit 48) — open a signed agreement's PDF (those who agree or register loans)
              "src_add": {"Curator", "HeadOfCollections"},                         # v5.37 (unit 14) — add and test a research source (source_kinds.ADD_ROLES)
              "src_trust": {"HeadOfCollections"}}                                  # v5.37 — trust a source or switch it off (source_kinds.TRUST_ROLES)
# v5.11 — an object is never deleted. When it is sold (after déclassement), destroyed, stolen, restituted or not found at the
# inventory check, a person records a dated status with a reason; the record and every earlier decision stay in the register.
# Leaving statuses first, "back in the collection" last (it is the only option offered once an object has left).
COLLECTION_STATUSES = ("ON_LOAN", "MISSING", "STOLEN", "DESTROYED", "RESTITUTED", "DEACCESSIONED", "IN_COLLECTION")   # v5.21: a loan is a status, not a disappearance (E-21)
LOAN_FIELDS = ("borrower", "venue", "city", "country", "loan_from", "until", "agreement")
# v5.29 (13 Oct 2026) - what Confirm's override and Decide again may set: the statuses a decision can carry today, and ORPHAN - a person's
# own determination after a diligent search. Not the catalogue hints (DEPOT, UNKNOWN), NOT_CLEARED or the withdrawn BLOCKED_DEPOT; every
# label stays in i18n, so older decisions still read.
DECISION_STATUSES = ("PUBLIC_DOMAIN", "IN_COPYRIGHT", "UNDETERMINED", "QUARANTINE_IMAGE_RIGHTS", "PENDING_OOC_6_MONTHS", "LICENSED_PUBLIC", "ORPHAN")
RIGHTS_TEXT_OK = ("PUBLIC_DOMAIN", "IN_COPYRIGHT", "QUARANTINE_IMAGE_RIGHTS", "LICENSED_PUBLIC")   # v5.28: as cachet_v0.licences (ADR-011, found 12 Oct)
# v5.18.2 (7 Oct) - the third permission on a rights decision: may the work travel and be shown elsewhere? Mirrors cachet_v0.EXHIBITION
# (the render test compares R0 field by field); a loan reads it (design note revenue-path-licences-loans.md section 2). v5.30: a donor's
# loan ban (basis.loan_prohibited) gives EXHIBIT_PROHIBITED in licence_codes, as cachet_v0.licences does.
EXHIBITION = {"PUBLIC_DOMAIN": "EXHIBIT_FREE", "IN_COPYRIGHT": "EXHIBIT_NEEDS_RIGHTS_HOLDER", "PENDING_OOC_6_MONTHS": "EXHIBIT_NEEDS_RIGHTS_HOLDER",
              "BLOCKED_DEPOT": "EXHIBIT_NEEDS_DEPOSITOR", "QUARANTINE_IMAGE_RIGHTS": "EXHIBIT_NEEDS_CONSENT", "UNDETERMINED": "EXHIBIT_UNDETERMINED",
              "LICENSED_PUBLIC": "EXHIBIT_NA"}
# v5.29 (13 Oct 2026) - cachet_v0.RS as it stands, for every status the rule writes; NOT_CLEARED and ORPHAN are the Workbench's own.
# v5.32 (rule v0.5.2): image rights and out of commerce say In Copyright (InC); the EU orphan-work statement stays for ORPHAN only -
# a person's own determination after a diligent search, which is what that statement is for
RS_URI = {"PUBLIC_DOMAIN": "https://creativecommons.org/publicdomain/mark/1.0/", "LICENSED_PUBLIC": "https://creativecommons.org/licenses/by/4.0/",
          "IN_COPYRIGHT": "http://rightsstatements.org/vocab/InC/1.0/", "UNDETERMINED": "http://rightsstatements.org/vocab/UND/1.0/",
          "BLOCKED_DEPOT": "http://rightsstatements.org/vocab/UND/1.0/", "QUARANTINE_IMAGE_RIGHTS": "http://rightsstatements.org/vocab/InC/1.0/",
          "PENDING_OOC_6_MONTHS": "http://rightsstatements.org/vocab/InC/1.0/",
          "NOT_CLEARED": "http://rightsstatements.org/vocab/UND/1.0/", "ORPHAN": "http://rightsstatements.org/vocab/InC-OW-EU/1.0/"}


def _fold(text) -> str:
    """v5.30 (13 Oct 2026) - cachet_v0._fold: for the tests only - spaces collapsed, accents folded, lower-case."""
    s = unicodedata.normalize("NFKD", " ".join(str(text or "").split()))
    return s.encode("ascii", "ignore").decode("ascii").lower()


def states_deposit(clause) -> bool:
    """v5.30 (13 Oct 2026) - cachet_v0.states_deposit, line for line (rule v0.5.1): a clause states a deposit when it BEGINS with
    'dépôt'/'depot' or says 'en dépôt'; a clause that states a prohibition (« interdiction de prêt et de dépôt », musée Condé) never does."""
    c = _fold(clause)
    return "interdiction" not in c and (c.startswith("depot") or re.search(r"\ben depot", c) is not None)


def _clauses(record: dict) -> list[str]:
    """v5.30 - cachet_v0._clauses: the clauses of legal_status and of the deposit field, split on ';', spaces collapsed."""
    return [" ".join(x.split()) for k in ("legal_status", "deposit") for x in str(record.get(k) or "").split(";")]


# v5.32 - the deposit field is Joconde's « Lieu de dépôt »: a PLACE. cachet_v0's reading, line for line
# (_field, _key, holding_museum, _names_one_of, deposit_place, deposit_received, _owner_credit, _names_depositor, deposit_clause,
# placed_at); the render test compares every function with the rule's on the eight Augustins records and a grid of variants.
def _field(record: dict, field: str) -> list[str]:
    """cachet_v0._field: one field's ';' clauses, spaces collapsed, empty ones dropped - the record's own words."""
    return [c for c in (" ".join(x.split()) for x in str(record.get(field) or "").split(";")) if c]


def _key(text) -> str:
    """cachet_v0._key: a name as a key - accents folded, lower-case, punctuation to spaces."""
    return " ".join(re.sub(r"[^a-z0-9]+", " ", _fold(text)).split())


def holding_museum(record: dict) -> set[str]:
    """cachet_v0.holding_museum: the museum that holds the record, as keys - museum_name (MNAR, the stand-in) and the source museum."""
    names = (str(record.get(k) or "").split(" — ")[0] for k in ("museum_name", "source_museum", "museum_key", "source_museum_key"))
    return {k for k in map(_key, names) if k}


def _names_one_of(clauses: list[str], names: set[str]) -> bool:
    """cachet_v0._names_one_of: a clause IS one of the names (equal as keys, or the head of a longer name; a one-word clause must be equal)."""
    for p in map(_key, clauses):
        if any(p == n or (" " in p and n.startswith(p + " ")) or (" " in n and p.startswith(n + " ")) for n in names):
            return True
    return False


def deposit_place(record: dict) -> list[str] | None:
    """cachet_v0.deposit_place: the place the Lieu de dépôt names, institution first (« dépôt ; Toulouse ; chambre de commerce » ->
    ['chambre de commerce', 'Toulouse']); None: no deposit stated, or no place (« dépôt du musée X » names a depositor)."""
    clauses = _field(record, "deposit")
    i = next((n for n, c in enumerate(clauses) if states_deposit(c)), None)
    if i is None:
        return None
    j = next((n for n in range(i + 1, len(clauses)) if states_deposit(clauses[n])), len(clauses))
    m = re.search(r"\bd[eé]p[oô]ts?\s+(?:à|a|au|aux)\s+(\S.*)$", unicodedata.normalize("NFC", clauses[i]), re.I)
    place = ([m.group(1)] if m else []) + clauses[i + 1:j][::-1]
    return place or None


def deposit_received(record: dict) -> bool:
    """cachet_v0.deposit_received: the legal status states the deposit, or the Lieu de dépôt is the museum itself on a work the legal
    status does not make the museum's own (00000083429: « propriété de l'Etat ; achat », deposited at the musée des Augustins)."""
    legal = _field(record, "legal_status")
    if any(states_deposit(c) for c in legal):
        return True
    place, here = deposit_place(record), holding_museum(record)
    return bool(place) and _names_one_of(place, here) and not _names_one_of(legal, here)


def _owner_credit(legal: list[str]) -> str | None:
    """cachet_v0._owner_credit: « propriété de l'Etat » -> « Dépôt de l'Etat »; None when no clause names an owner that way."""
    for c in legal:
        m = re.match(r"propri[ée]t[ée]\s+((?:de|du|des)\s+\S.*|d['’]\s*\S.*)$", unicodedata.normalize("NFC", c), re.I)
        if m:
            return f"Dépôt {m.group(1)}"
    return None


def _names_depositor(clause: str) -> bool:
    """cachet_v0._names_depositor: a deposit-field clause that names whose deposit it is (« dépôt du Musée départemental … »)."""
    return states_deposit(clause) and re.match(r"(?:mis )?(?:en )?depots? (?:(?:de|du|des)\b|d')", _fold(clause)) is not None


def deposit_clause(record: dict) -> str | None:
    """v5.28 (13 Oct 2026) - cachet_v0.deposit_clause, line for line: the deposit as the documentation names it; None when the record
    names no deposit (v5.30: the one test, states_deposit). v5.32 (rule v0.5.2): a deposit RECEIVED only - a work the Lieu de dépôt
    places elsewhere is the museum's own (placed_at). The render test holds the two in step."""
    if not deposit_received(record):
        return None
    legal, dep = _field(record, "legal_status"), _field(record, "deposit")
    hits = [x for x in legal if states_deposit(x)]
    named = [x for x in hits if _fold(x) != "depot"] + [x for x in dep if _names_depositor(x)]
    clause = named[0] if named else (_owner_credit(legal) or (hits or ["dépôt"])[0])
    return clause[:1].upper() + clause[1:]


def placed_at(record: dict) -> str | None:
    """v5.32 (13 Oct 2026) - cachet_v0.placed_at, line for line: where the work is deposited when that is not the museum itself
    (« chambre de commerce, Toulouse »); None: no place, or the museum itself."""
    place = deposit_place(record)
    if not place or _names_one_of(place, holding_museum(record)):
        return None
    return ", ".join(place)


def loan_ban_clause(record: dict) -> str | None:
    """v5.30 (13 Oct 2026) - cachet_v0.loan_ban_clause, line for line: the donor's loan ban (« interdiction de prêt … ») in its own
    words, first letter upper-case; None when the record states none."""
    clause = next((x for x in _clauses(record) if "interdiction de pret" in _fold(x)), None)
    return clause[:1].upper() + clause[1:] if clause else None


def keep_deposit(payload: dict, record: dict) -> dict:
    """v5.28 (13 Oct 2026) - a person's rights decision on a deposited work keeps what Cachet v0.5 keeps (cachet_v0.decide): the clause
    in basis.deposit and the deposit note; licence_codes then sets EXHIBIT_NEEDS_DEPOSITOR. v5.30 (rule v0.5.1): a donor's loan ban is
    kept the same way (basis.loan_prohibited and its note; licence_codes sets EXHIBIT_PROHIBITED). v5.32 (rule v0.5.2): a work the
    Lieu de dépôt places elsewhere keeps basis.placed_at and its note; its travel permission stays the copyright one (licence_codes).
    The render test holds the two in step."""
    clause = deposit_clause(record)
    if clause:
        payload["basis"]["deposit"] = clause
        payload["note"] = f"{payload['note']} Dépôt : « {clause} » — mention à reproduire dans la documentation ; prêt à un tiers et licences de reproduction " \
                          "commerciale : accord du propriétaire (Code du patrimoine L. 451-9 et s.)."
        payload["note_en"] = f"{payload['note_en']} Deposit: « {clause} » — quote this credit in the documentation; an onward loan and commercial reproduction " \
                             "licences need the owner's agreement (Heritage Code L. 451-9 ff.)."
    place = placed_at(record)
    if place:
        payload["basis"]["placed_at"] = place
        if clause:
            payload["note"] = f"{payload['note']} Déposé à : {place} — placée hors les murs ; à rappeler avant tout prêt."
            payload["note_en"] = f"{payload['note_en']} Placed at: {place} — held elsewhere; to be recalled before any loan."
        else:
            payload["note"] = f"{payload['note']} Déposé à : {place} — œuvre du musée placée hors les murs ; un prêt relève du musée seul, après rappel de l'œuvre."
            payload["note_en"] = f"{payload['note_en']} Placed at: {place} — the museum's own work, held elsewhere; a loan is the museum's own decision, once the work is recalled."
    ban = loan_ban_clause(record)
    if ban:
        payload["basis"]["loan_prohibited"] = ban
        payload["note"] = f"{payload['note']} Prêt interdit : « {ban} » — conditions de la donation."
        payload["note_en"] = f"{payload['note_en']} Loans forbidden: « {ban} » — the donor's conditions."
    return payload


def licence_codes(payload: dict, record: dict) -> dict:
    """v5.29 (13 Oct 2026) - cachet_v0.licences for a person's decision: the record text's code, the photograph's (a third party's
    photograph and the museum's own text included), the rights statement and the travel permission, from the status, the record and
    the deposit (v5.30: and a donor's loan ban - EXHIBIT_PROHIBITED) - one rule for the rule's decisions and a person's. The render
    test compares them with Cachet's for every status."""
    status = payload["rights_status"]
    comments = " ".join(str(record.get(k) or "") for k in ("comments", "description")).lower()
    third_party_photo = "photograph" in comments and any(k in comments for k in ("sous droits", "studio", "agence", "©"))
    photo = None
    if "_media" in record:                       # v5.40: the photograph's rights holder and the museum's policy (cachet_v0 v0.6)
        photo = photo_rights(record.get("_media"), photo_policy(), studio_credit())
        third_party_photo = third_party_photo or photo["holder"] == "third_party"
    payload["metadata_licence_code"] = "TEXT_PUBLISHABLE" if status in RIGHTS_TEXT_OK else "TEXT_BLOCKED"
    payload["media_licence_code"] = ("MEDIA_BLOCKED_CONSENT" if status == "QUARANTINE_IMAGE_RIGHTS" else "MEDIA_NONE" if status == "LICENSED_PUBLIC"
                                     else "MEDIA_BLOCKED" if status != "PUBLIC_DOMAIN" else "MEDIA_THIRD_PARTY" if third_party_photo else "MEDIA_SEPARATE")
    payload["media_rights_holder"] = photo["holder"] if photo else ""
    payload["media_cleared"] = bool(photo and photo["cleared"] and payload["media_licence_code"] == "MEDIA_SEPARATE")
    payload["rightsstatements_uri"] = RS_URI.get(status, payload.get("rightsstatements_uri"))
    payload["exhibition_code"] = EXHIBITION.get(status, "EXHIBIT_UNDETERMINED")
    if payload["basis"].get("loan_prohibited") and payload["exhibition_code"] != "EXHIBIT_NA":     # v5.30: the donor's conditions - never travels
        payload["exhibition_code"] = "EXHIBIT_PROHIBITED"
    elif payload["basis"].get("deposit") and payload["exhibition_code"] != "EXHIBIT_NA":
        payload["exhibition_code"] = "EXHIBIT_NEEDS_DEPOSITOR"
    return payload


def can(user: dict | None, lane: str) -> bool:
    return bool(set((user or {}).get("roles") or []) & LANE_ROLES[lane])


def csrf_token(request: Request) -> str:
    tok = request.session.get("csrf")
    if not tok:
        tok = secrets.token_urlsafe(24); request.session["csrf"] = tok
    return tok


def _check(request: Request, user: dict, lane: str, csrf: str) -> None:
    if not can(user, lane):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    if not csrf or csrf != request.session.get("csrf"):
        raise HTTPException(400, "Formulaire expiré\u00a0: rechargez la page." if lang_of(request) == "fr" else "Form expired: reload the page.")   # v5.41.2: in the reader's language


def _container():
    global _cosmos
    from azure.cosmos import CosmosClient
    if _cosmos is None:
        _cosmos = CosmosClient(COSMOS_ENDPOINT, credential=_credential())
    return _cosmos.get_database_client(COSMOS_DATABASE).get_container_client(COSMOS_CONTAINER)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + f".{int((time.time() % 1) * 1000000):06d}+00:00"


def write_event(ref: str, etype: str, payload: dict, user: dict, refresh: bool = True, actor: dict | None = None) -> dict:
    """The Workbench's one event writer. The signed-in person is the actor; the type must be on the allow-list; the sequence
    number is the object's next (a collision retries once). Never Published — that is the publishing sequence's event."""
    if etype not in WORKBENCH_EVENTS:
        raise HTTPException(403, f"the Workbench may not write {etype}")
    cont = _container()
    rows = list(cont.query_items("SELECT c.seq FROM c WHERE c.objectId = @o", parameters=[{"name": "@o", "value": ref}],
                                 enable_cross_partition_query=True))
    seq = max([int(r.get("seq") or 0) for r in rows] + [0]) + 1
    if actor is None or etype != "ContentFlagged":                # v5.38: only the content check's own flag is written in the service's name
        actor = {"type": "person", "id": user.get("upn"), "display": user.get("name"), "roles": user.get("roles"), "mode": user.get("mode")}
    else:
        actor = {**actor, "on_behalf_of": user.get("upn")}         # the person whose save ran the check
    for attempt in (0, 1):
        ev = {"id": f"{ref}:{seq + attempt:04d}", "objectId": ref, "seq": seq + attempt, "type": etype, "ts": now_iso(), "actor": actor,
              "payload": payload, "writtenBy": "workbench " + VERSION.split(" · ")[0]}
        try:
            cont.create_item(ev)
            break
        except Exception as ex:                                  # a concurrent writer took the number: try the next one, once
            if attempt == 1 or "Conflict" not in type(ex).__name__ + str(ex):
                raise
    if refresh:                                                  # v5.25: a batch refreshes ONCE at the end (write_many) - a full re-read of the ledger
        read_model(force=True)                                   # after every event made the consent button take about a minute (12 Oct)
    return ev


def write_many(items: list, user: dict, workers: int = 8) -> int:
    """v5.25 (12 Oct 2026): several objects' events at once - each object's events in order, the objects in parallel, and ONE read-model
    refresh at the end (it used to re-read the whole ledger after every event). Returns the number of events written."""
    from concurrent.futures import ThreadPoolExecutor
    by_ref: dict = {}
    for ref, etype, payload in items:
        by_ref.setdefault(ref, []).append((etype, payload))
    def one(ref):
        for etype, payload in by_ref[ref]:
            write_event(ref, etype, payload, user, refresh=False)
        return len(by_ref[ref])
    n = 0
    try:
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(by_ref) or 1))) as pool:
            for k in pool.map(one, list(by_ref)):
                n += k
    finally:
        read_model(force=True)
    return n


def _redirect_done(ref: str, code: str) -> RedirectResponse:
    return RedirectResponse(f"/objects/{ref}?done={code}#lane-{code.split('_')[0]}", status_code=303)


def _fail(request: Request, ref: str, ex: Exception) -> RedirectResponse:
    request.session["flash_error"] = f"{type(ex).__name__}: {str(ex)[:300]}"
    return RedirectResponse(f"/objects/{ref}?done=error", status_code=303)


def merged_record(record: dict, proposal: dict, edits: dict | None = None) -> dict:
    """The record as it would read after the proposal (and a person's edits) are accepted: proposal fields map onto record
    fields (i18n.PROPOSAL_TO_RECORD); a field with no record counterpart is added under its own name; lists join with ' ; '."""
    after = dict(record or {})
    for f, spec in (proposal or {}).items():
        target = i18n.PROPOSAL_TO_RECORD.get(f, f) or f
        val = spec.get("value") if isinstance(spec, dict) else spec
        if edits and f in edits:
            val = edits[f]
        if isinstance(val, list):
            val = " ; ".join(str(v) for v in val)
        if val not in (None, ""):
            after[target] = val
    return after


def box_edits(proposal: dict, form) -> tuple[dict, dict]:
    """v5.35.2 - the review boxes (f_<field>) as the person left them: (every box's value, only the boxes the person changed). A box is
    compared with what it showed (i18n.box_text): a declared gap shows an empty box, so leaving it empty is no edit and never writes « — »;
    keywords compare as their list; spaces are tidied. A field whose box the form does not carry is not an edit."""
    values, changed = {}, {}
    for f, spec in (proposal or {}).items():
        raw = form.get(f"f_{f}")
        if raw is None:
            continue
        raw, shown = str(raw).strip(), i18n.box_text(f, spec)
        if f == "keywords":
            value = [k.strip() for k in re.split(r"[,;]", raw) if k.strip()]
            same = value == [k.strip() for k in re.split(r"[,;]", shown) if k.strip()]
        else:
            value = raw
            same = " ".join(raw.split()) == " ".join(shown.split())
        values[f] = value
        if not same:
            changed[f] = value
    return values, changed


def _proposal(rec: dict, seq: int) -> dict:
    for p in rec.get("proposals", []):
        if int(p.get("seq") or 0) == seq:
            return p
    raise HTTPException(404, "proposal not found")


@app.post("/objects/{ref}/validate-information")
async def validate_information(request: Request, ref: str, csrf: str = Form("")):
    """v5.16 - practical information (record_type info) has no assistant's proposal: the curator validates the text as written.
    One RecordValidated in the person's name (decision validated_as_imported, the record as the record_after); the publishing
    sequence takes it from there like any record. Objects proper keep the proposal path."""
    user = require_user(request)
    _check(request, user, "info", csrf)                           # v5.18: the visitor-services officer validates her own entries; a curator may too
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    record = rec.get("record") or {}
    if (rec.get("record_type") or record.get("record_type")) != "info":
        raise HTTPException(400, i18n.t(lang_of(request), "err.not_info"))
    try:
        write_event(ref, "RecordValidated", {"proposal_seq": None, "decision": "validated_as_imported", "record_after": record, "role": user.get("roles")}, user)
        return _redirect_done(ref, "cat_validated")
    except Exception as ex:
        return _fail(request, ref, ex)


@app.post("/objects/{ref}/cataloguing")
async def decide_cataloguing(request: Request, ref: str, action: str = Form(...), proposal_seq: int = Form(...), reason: str = Form(""), csrf: str = Form("")):
    user = require_user(request)
    _check(request, user, "validate" if action == "validate" else "cat", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    prop = _proposal(rec, proposal_seq)
    try:
        if action == "return":
            if not reason.strip():
                raise HTTPException(400, i18n.t(lang_of(request), "err.reason"))
            write_event(ref, "RecordEdited", {"proposal_seq": proposal_seq, "decision": "returned", "reason": reason.strip(), "role": user.get("roles")}, user)
            write_event(ref, "AssistantsRequested", {"reason": reason.strip(), "after": "returned", "proposal_seq": proposal_seq, "role": user.get("roles")}, user)   # v5.12: the assistant runs again, with the reason
            return _redirect_done(ref, "cat_returned")
        after = merged_record(rec.get("record") or {}, prop.get("proposal") or {})
        boxes, changed = box_edits(prop.get("proposal") or {}, await request.form())   # v5.35.2: the review in place - the boxes under the diff
        if changed:                                              # a box corrected or filled: the person's edits, as on the edit page
            after = merged_record(rec.get("record") or {}, prop.get("proposal") or {}, boxes)
            if action == "validate":
                write_event(ref, "RecordValidated", {"proposal_seq": proposal_seq, "decision": "edited", "edits": changed, "record_after": after, "role": user.get("roles")}, user)
                return _redirect_done(ref, "cat_validated")
            write_event(ref, "RecordEdited", {"proposal_seq": proposal_seq, "decision": "edited", "edits": changed, "record_after": after, "role": user.get("roles")}, user)
            return _redirect_done(ref, "cat_edited")
        if action == "validate":
            write_event(ref, "RecordValidated", {"proposal_seq": proposal_seq, "decision": "accepted_as_is", "record_after": after, "role": user.get("roles")}, user)
            return _redirect_done(ref, "cat_validated")
        write_event(ref, "RecordEdited", {"proposal_seq": proposal_seq, "decision": "accepted", "record_after": after, "role": user.get("roles")}, user)
        return _redirect_done(ref, "cat_accepted")
    except HTTPException:
        raise
    except Exception as ex:
        return _fail(request, ref, ex)


@app.get("/objects/{ref}/edit/{proposal_seq}", response_class=HTMLResponse)
def edit_form(request: Request, ref: str, proposal_seq: int):
    user = require_user(request)
    if not can(user, "cat"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    prop = _proposal(rec, proposal_seq); record = rec.get("record") or {}
    rows = i18n.proposal_rows(record, prop.get("proposal") or {})
    return render(request, "edit.html", rec=rec, record=record, prop=prop, rows=rows, title=title_of(rec), csrf=csrf_token(request),
                  can_validate=can(user, "validate"), active_tab="queue")


@app.post("/objects/{ref}/edit/{proposal_seq}")
async def edit_submit(request: Request, ref: str, proposal_seq: int):
    user = require_user(request)
    form = await request.form()
    action = form.get("action", "save"); csrf = form.get("csrf", "")
    _check(request, user, "validate" if action == "validate" else "cat", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    prop = _proposal(rec, proposal_seq)
    edits, changed = box_edits(prop.get("proposal") or {}, form)   # v5.35.2: compared with what each box showed - an empty gap box is no edit
    after = merged_record(rec.get("record") or {}, prop.get("proposal") or {}, edits)
    try:
        if action == "validate":
            write_event(ref, "RecordValidated", {"proposal_seq": proposal_seq, "decision": "edited", "edits": changed, "record_after": after, "role": user.get("roles")}, user)
            return _redirect_done(ref, "cat_validated")
        write_event(ref, "RecordEdited", {"proposal_seq": proposal_seq, "decision": "edited", "edits": changed, "record_after": after, "role": user.get("roles")}, user)
        return _redirect_done(ref, "cat_edited")
    except Exception as ex:
        return _fail(request, ref, ex)


@app.get("/objects/{ref}/correct", response_class=HTMLResponse)
def correct_form(request: Request, ref: str):
    """v5.9 — correct a validated or published record: the same edit form, pre-filled with the CURRENT record (not a proposal);
    a reason is required; saving writes RecordEdited {correction} + a new RecordValidated — a new signed decision, never an edit
    in place. Curators and the Head of Collections only (gate 1 belongs to them)."""
    user = require_user(request)
    if not can(user, "validate"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    if rec.get("status") not in ("VALIDATED", "PUBLISHED"):
        return RedirectResponse(f"/objects/{ref}#lane-cat", status_code=303)
    record = rec.get("record") or {}
    rows = [{"field": k, "current": record.get(k), "proposed": i18n.as_text(record.get(k)), "confidence": None, "why": None, "same": True}
            for k in ("title", "author", "date", "description", "keywords") if k in record or k in ("title", "author", "date", "description")]
    return render(request, "edit.html", rec=rec, record=record, prop=None, rows=rows, title=title_of(rec), csrf=csrf_token(request),
                  can_validate=True, correction=True, error=request.session.pop("flash_error", None), active_tab="queue")


@app.post("/objects/{ref}/correct")
async def correct_submit(request: Request, ref: str):
    user = require_user(request)
    form = await request.form()
    _check(request, user, "validate", form.get("csrf", ""))
    m = read_model(); rec = m["view"].get(ref)
    if not rec or rec.get("status") not in ("VALIDATED", "PUBLISHED"):
        raise HTTPException(404)
    reason = (form.get("reason") or "").strip()
    if not reason:
        request.session["flash_error"] = i18n.t(lang_of(request), "err.reason")
        return RedirectResponse(f"/objects/{ref}/correct", status_code=303)
    record = dict(rec.get("record") or {})
    edits = {}
    for k in ("title", "author", "date", "description", "keywords"):
        if f"f_{k}" in form:
            v = (form.get(f"f_{k}") or "").strip()
            if k == "keywords":
                v = " ; ".join(x.strip() for x in re.split(r"[,;]", v) if x.strip())
            if v != i18n.as_text(record.get(k)) and not (v == "" and not record.get(k)):
                edits[k] = v
    after = {**record, **edits}
    try:
        write_event(ref, "RecordEdited", {"decision": "correction", "reason": reason, "edits": edits, "record_after": after, "role": user.get("roles")}, user)
        write_event(ref, "RecordValidated", {"decision": "correction", "reason": reason, "edits": edits, "record_after": after, "role": user.get("roles"),
                                             "republish": rec.get("status") == "PUBLISHED"}, user)
        return _redirect_done(ref, "cat_corrected")
    except Exception as ex:
        return _fail(request, ref, ex)


# ----------------------------------------------------------------------------- v5.35 (16 Oct 2026): catalogue by hand - an object with no proposal
# M1, decided by Alex on 15 Oct (15:54): "the 5x claim is an object with no record and manual cataloguing". A curator catalogues an object
# that arrived with no record - its photograph, inventory number and measurements - to the protocol's seven-field bar and validates it: one
# RecordValidated in the person's name (decision catalogued_by_hand). Only where there is nothing to review: no proposal, nothing validated,
# not practical information, still in the collection, the assistants not at work. A field left empty may carry its reason (the bar: nothing
# invented - a field no source gives stays empty and is noted). Design note docs/design-notes/m1-no-record-test-2026-10-15.md, section 4.
# v5.35.1 (16 Oct 2026) - Bar v2, the basic catalogue record (design note m1-bar-v2-2026-10-16.md, 1b.3 and 1b.8): the hand form's fields are
# Folio's eleven (folio_v0.FIELDS_OUT), in its order, under the record's own names (i18n.PROPOSAL_TO_RECORD; keywords keep their own name) -
# the keys merged_record writes for the assisted half, so both halves' record_after carry the same fields. The POST reads the form through
# HAND_FIELDS, so it takes all eleven; its logic is unchanged. v5.35 had the protocol's seven (title ... keywords, no period, school,
# subject or inscription).
HAND_FIELDS = ("title", "author", "date", "technique", "dimensions", "period", "school", "subject", "inscription", "description", "keywords")


def hand_ready(rec: dict | None) -> bool:
    """May this object be catalogued by hand? No proposal to review, nothing validated, not information, in the collection, no run open."""
    if not rec:
        return False
    lanes = rec.get("lanes") or lanes_of(rec)
    is_info = (rec.get("record_type") or (rec.get("record") or {}).get("record_type")) == "info"
    return (not rec.get("proposals") and lanes.get("cat") == "pending" and not is_info and not lanes.get("gone")
            and rec.get("status") not in ("VALIDATED", "PUBLISHED", "WITHDRAWN") and not rec.get("assistants_working"))


def hand_record(record: dict, form) -> tuple[dict, dict, dict]:
    """The form's fields (v5.35.1: Bar v2's eleven) and their reasons -> (the record after, the fields written, the gaps noted). Keywords as the Workbench
    writes them (' ; ' between); an empty field never overwrites the record's value; a reason is kept only for a field left empty."""
    fields, gaps = {}, {}
    for k in HAND_FIELDS:
        raw = str(form.get(f"f_{k}") or "").strip()
        v = raw if k == "description" else re.sub(r"\s+", " ", raw)
        if k == "keywords":
            v = " ; ".join(x.strip() for x in re.split(r"[,;]", v) if x.strip())
        if v:
            fields[k] = v
        elif str(form.get(f"g_{k}") or "").strip():
            gaps[k] = str(form.get(f"g_{k}")).strip()
    return {**(record or {}), **fields}, fields, gaps


def _hand_object(ref: str) -> dict:
    """The object from the shared copy - or, when an object registered moments ago is not in it yet, from its own events read now."""
    rec = read_model()["view"].get(ref)
    if not rec:
        try:
            rec = fresh_object(ref)[0]
        except Exception:
            rec = None
    if not rec:
        raise HTTPException(404)
    return rec


@app.get("/objects/{ref}/catalogue", response_class=HTMLResponse)
def catalogue_form(request: Request, ref: str):
    user = require_user(request)
    if not can(user, "validate"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    rec = _hand_object(ref)
    if not hand_ready(rec):
        return RedirectResponse(f"/objects/{ref}#lane-cat", status_code=303)
    record = rec.get("record") or {}
    values = request.session.pop("hand_values", None) or {f"f_{k}": i18n.as_text(record.get(k)) for k in HAND_FIELDS if record.get(k)}
    return render(request, "catalogue.html", rec=rec, record=record, fields=HAND_FIELDS, values=values, title=title_of(rec, lang_of(request)),
                  csrf=csrf_token(request), error=request.session.pop("flash_error", None), active_tab="queue")


@app.post("/objects/{ref}/catalogue")
async def catalogue_submit(request: Request, ref: str):
    user = require_user(request)
    form = await request.form()
    _check(request, user, "validate", form.get("csrf", ""))
    rec = _hand_object(ref)
    if not hand_ready(rec):
        return RedirectResponse(f"/objects/{ref}#lane-cat", status_code=303)
    after, fields, gaps = hand_record(rec.get("record") or {}, form)
    if not fields:
        request.session["flash_error"] = i18n.t(lang_of(request), "hand.err.empty")
        request.session["hand_values"] = {k: str(form.get(k) or "") for k in form.keys() if k[:2] in ("f_", "g_")}
        return RedirectResponse(f"/objects/{ref}/catalogue", status_code=303)
    try:
        write_event(ref, "RecordValidated", {"proposal_seq": None, "decision": "catalogued_by_hand", "record_after": after, "fields": sorted(fields),
                                             "gaps": gaps, "role": user.get("roles")}, user)
        return _redirect_done(ref, "cat_hand")
    except Exception as ex:
        return _fail(request, ref, ex)


# ----------------------------------------------------------------------------- v5.26 (12 Oct 2026 night): the visitor box reads the guide's journal
# The guide writes one JSON line per step of each question to its container log (Log Analytics). The board asks the workspace
# for one row (last 7 days) through the Log Analytics query API with the Workbench's identity, at most every five minutes;
# any failure leaves the box as it was (it never costs the board). Verified 12 Oct against Microsoft Learn: endpoint
# https://api.loganalytics.azure.com/v1/workspaces/{id}/query, token scope https://api.loganalytics.io/.default,
# response {"tables": [{"columns": [{"name"}], "rows": [[...]]}]}; least-privilege role "Log Analytics Data Reader".
VISITOR_APP = "ca-visitor-museum-demo-frc"
VISITOR_COUNTS_KQL = (
    "let ev = ContainerAppConsoleLogs_CL\n"
    f"| where ContainerAppName_s == '{VISITOR_APP}' and Log_s has 'answerId'\n"
    "| extend j = parse_json(substring(Log_s, indexof(Log_s, '{')))\n"
    "| extend Type = tostring(j.type), Lang = tostring(j.payload.lang), Ms = todouble(j.payload.ms), Reason = tostring(j.payload.reason);\n"
    "let thumbs = ev | where Type == 'VisitorFeedback' | summarize Useful = countif(tobool(j.payload.useful)), Thumbs = count();\n"
    "let reasons = ev | where Type == 'AnswerRefused' and isnotempty(Reason) | summarize n = count() by Reason | summarize Reasons = make_bag(bag_pack(Reason, n));\n"
    "let langs = ev | where Type in ('AnswerServed', 'AnswerRefused') and isnotempty(Lang) | summarize n = count() by Lang | summarize Langs = make_bag(bag_pack(Lang, n));\n"
    "ev | where Type in ('AnswerServed', 'AnswerRefused')\n"
    "| summarize Answered = countif(Type == 'AnswerServed'), Refused = countif(Type == 'AnswerRefused'), Languages = dcount(Lang), P50_ms = percentile(Ms, 50), P95_ms = percentile(Ms, 95)\n"
    "| extend Useful = toscalar(thumbs | project Useful), Thumbs = toscalar(thumbs | project Thumbs), Reasons = toscalar(reasons), Langs = toscalar(langs)")
_vc_cache: dict = {"at": 0.0, "value": None}


def visitor_counts_from(resp: dict, days: int = 7) -> dict | None:
    """The one row the query returns -> the boxes' numbers (museum board and operator tab); None when there is nothing to show.
    v5.27: also the slow end (p95), the refusals by reason and the questions by language - the Log Analytics API returns a
    dynamic column as JSON text, so both shapes are read."""
    tables = (resp or {}).get("tables") or []
    if not tables or not tables[0].get("rows"):
        return None
    row = dict(zip([c.get("name") for c in tables[0].get("columns") or []], tables[0]["rows"][0]))
    num = lambda k: float(row.get(k) or 0)
    answered, refused = int(num("Answered")), int(num("Refused"))
    if answered + refused == 0:
        return None
    return {"days": days, "answered": answered, "refused": refused, "questions": answered + refused,
            "answered_pct": round(100.0 * answered / (answered + refused), 1), "languages": int(num("Languages")),
            "p50_s": round(num("P50_ms") / 1000.0, 1), "useful": int(num("Useful")), "thumbs": int(num("Thumbs")),
            "p95_s": round(num("P95_ms") / 1000.0, 1), "reasons": _bag(row.get("Reasons")), "langs": _bag(row.get("Langs"))}


def _bag(v) -> list:
    """{"not_in_records": 3, ...} (or its JSON text) -> [("not_in_records", 3), ...], largest first."""
    import json as _json
    if isinstance(v, str):
        try:
            v = _json.loads(v)
        except Exception:
            return []
    if not isinstance(v, dict):
        return []
    out = []
    for k, n in v.items():
        try:
            if str(k).strip():
                out.append((str(k), int(float(n or 0))))
        except (TypeError, ValueError):
            continue
    return sorted(out, key=lambda kv: (-kv[1], kv[0]))


def visitor_counts(days: int = 7) -> dict | None:
    import os as _os, time as _time, json as _json, urllib.request as _rq
    ws = _os.environ.get("VISITOR_LOG_WORKSPACE_ID", "").strip()
    if not ws:
        return None
    now = _time.time()
    if now - _vc_cache["at"] < 300:
        return _vc_cache["value"]
    value = None
    try:
        tok = _credential().get_token("https://api.loganalytics.io/.default").token
        req = _rq.Request(f"https://api.loganalytics.azure.com/v1/workspaces/{ws}/query?timespan=P{int(days)}D",
                          data=_json.dumps({"query": VISITOR_COUNTS_KQL}).encode("utf-8"), method="POST",
                          headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
        with _rq.urlopen(req, timeout=8) as r:
            value = visitor_counts_from(_json.loads(r.read().decode("utf-8")), days)
    except Exception as ex:                                   # 403 before the role, a timeout: the box keeps its sentence
        print(f"workbench: visitor counts not read ({type(ex).__name__}: {str(ex)[:160]})", flush=True)
    _vc_cache.update(at=now, value=value)
    return value


@app.post("/objects/{ref}/rights")
async def decide_rights(request: Request, ref: str, action: str = Form(...), status: str = Form(""), reason: str = Form(""), csrf: str = Form("")):
    user = require_user(request)
    _check(request, user, "rights", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    prev = rec.get("rights_decision") or {}
    if action == "override":
        if status not in DECISION_STATUSES or not reason.strip():   # v5.13.1: back to the page with the banner, not a bare error page; v5.29: today's statuses only
            request.session["flash_error"] = i18n.t(lang_of(request), "err.reason")
            return RedirectResponse(f"/objects/{ref}", status_code=303)
        new_status = status
    else:
        new_status = prev.get("rights_status") or rec.get("rights_hint") or "NOT_CLEARED"
    payload = {"rights_status": new_status, "rule": "confirm" if action != "override" else "override",
               "rule_version": prev.get("rule_version"), "confirmed_from_seq": prev.get("seq"), "previous_status": prev.get("rights_status"),
               "basis": {"decided_by_person": True, "previous_rule": prev.get("rule")}, "needs_human": False, "escalate_to": None,
               "rightsstatements_uri": prev.get("rightsstatements_uri"),      # kept only for a status RS_URI does not know (an older hint)
               "attribution": prev.get("attribution"),
               "note": reason.strip() or ("Décision de l'assistant confirmée." if action != "override" else ""),
               "note_en": reason.strip() or ("The assistant's decision is confirmed." if action != "override" else ""),
               "role": user.get("roles")}
    keep_deposit(payload, rec.get("record") or {})                     # v5.28: confirming or deciding again no longer drops the deposit
    licence_codes(payload, {**(rec.get("record") or {}), "_media": media_of(rec)})   # v5.29: the codes and the statement as cachet_v0.licences sets them (v5.40: with the photograph's rights)
    try:
        write_event(ref, "RightsDetermined", payload, user)
        return _redirect_done(ref, "rights_confirmed" if action != "override" else "rights_overridden")
    except Exception as ex:
        return _fail(request, ref, ex)


@app.post("/objects/{ref}/provenance")
async def decide_provenance(request: Request, ref: str, action: str = Form(...), note: str = Form(""), csrf: str = Form("")):
    user = require_user(request)
    _check(request, user, "prov", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    outcome = "flagged" if action == "flag" else "no_objection"
    if outcome == "flagged" and not note.strip():
        raise HTTPException(400, i18n.t(lang_of(request), "err.reason"))
    try:
        write_event(ref, "ProvenanceReviewed", {"outcome": outcome, "note": note.strip(), "watch_terms": rec.get("provenance_watch"),
                                                "assessed_seq": (rec.get("provenance") or {}).get("seq"), "role": user.get("roles")}, user)   # v5.15: which chain was read
        return _redirect_done(ref, "prov_read" if outcome == "no_objection" else "prov_flagged")
    except Exception as ex:
        return _fail(request, ref, ex)


@app.post("/objects/{ref}/content/clear")
async def clear_content_flag(request: Request, ref: str, reason: str = Form(""), csrf: str = Form("")):
    """v5.38 (E-20): a curator has read the content check's flag and clears it, with a reason - a person decides. Clearing does not
    publish anything: the record still needs its validation and its rights; it only lifts publishing rule 4.
    v5.39.1 (unit 28): when the intake held the assistants (no AssistantsRequested on the record yet), the clear also asks them -
    AssistantsRequested {assistants: folio, cachet, trace; after: content_cleared}, in the curator's name, right after ContentCleared.
    A record that already has a request (the intake asked, or someone asked again) gets none. A Trace-only research request does not
    count: Folio and Cachet have not run."""
    user = require_user(request)
    _check(request, user, "content", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    cf = rec.get("content_flag") or {}
    if not cf or cf.get("cleared"):
        raise HTTPException(409, i18n.t(lang_of(request), "content.err.nothing"))
    if len(reason.strip()) < 5:
        raise HTTPException(400, i18n.t(lang_of(request), "err.reason"))
    ask = not rec.get("assistants_requested")    # v5.39.1 (unit 28): the intake held the assistants (a planted instruction), so none has been asked yet
    try:
        write_event(ref, "ContentCleared", {"reason": reason.strip(), "flag_seq": cf.get("seq"), "flags_read": cf.get("flags"), "role": user.get("roles")}, user,
                    refresh=not ask)                                   # one refresh of the shared model, after the last event
        if ask:                                                         # right after the clear, in the same person's name; a request that exists is never repeated
            write_event(ref, "AssistantsRequested", {"assistants": ["folio", "cachet", "trace"], "reason": reason.strip(), "after": "content_cleared",
                                                     "via": "workbench", "role": user.get("roles")}, user)
            return _redirect_done(ref, "content_asked")
        return _redirect_done(ref, "content_cleared")
    except Exception as ex:
        return _fail(request, ref, ex)


@app.post("/objects/{ref}/withdrawal/noted")
async def note_withdrawal(request: Request, ref: str, note: str = Form(""), csrf: str = Form("")):
    """v5.39 (E-11): the rights officer is told of every withdrawal - the work waits in their in-tray - and notes here that they have
    read it and checked what follows from it (licences granted on the work, images in circulation). Noting changes nothing in the
    publication: the publishing sequence has already removed the public copy. It only takes the work out of the in-tray, in the
    officer's name. A later withdrawal step (the sequence's Unpublished after a revocation) asks again, so the officer sees it done."""
    user = require_user(request)
    _check(request, user, "rights", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    wd, noted = rec.get("withdrawal") or {}, rec.get("withdrawal_noted") or {}
    if rec.get("status") != "WITHDRAWN" or not wd or int(noted.get("seq") or 0) >= int(wd.get("seq") or 0):
        raise HTTPException(409, i18n.t(lang_of(request), "wd.err.nothing"))
    try:
        write_event(ref, "WithdrawalAcknowledged", {"withdrawal_seq": wd.get("seq"), "withdrawal_type": wd.get("type"),
                                                    "reason_read": rec.get("withdrawn_reason"), "note": note.strip()[:500],
                                                    "role": user.get("roles")}, user)
        return _redirect_done(ref, "withdrawal_noted")
    except Exception as ex:
        return _fail(request, ref, ex)


@app.post("/objects/{ref}/assistants")
async def ask_assistants_again(request: Request, ref: str, reason: str = Form(""), csrf: str = Form(""), national_ref: str = Form("")):
    """v5.12 — ask the assistants to look again (after a correction, a new photograph, or simply doubt). One AssistantsRequested
    event in the person's name, with the reason; the agent host answers within seconds with a fresh proposal, check and (unless a
    person has already decided the rights) a fresh rights decision. Nothing is deleted: the earlier proposal stays in the register."""
    user = require_user(request)
    _check(request, user, "cat", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    if ((rec.get("collection") or {}).get("collection_status") or "IN_COLLECTION") not in ("IN_COLLECTION", "ON_LOAN"):
        raise HTTPException(400, i18n.t(lang_of(request), "err.gone"))
    try:
        if national_ref.strip():                                     # v5.17: 'Use this record' - the curator chose among the national records the card listed
            write_event(ref, "AssistantsRequested", {"reason": reason.strip() or None, "after": "national_record_chosen", "national_ref": national_ref.strip(), "role": user.get("roles")}, user)
            return _redirect_done(ref, "cat_chosen")
        write_event(ref, "AssistantsRequested", {"reason": reason.strip() or None, "after": "asked_again", "role": user.get("roles")}, user)
        return _redirect_done(ref, "cat_asked")
    except Exception as ex:
        return _fail(request, ref, ex)


@app.post("/objects/{ref}/research")
async def ask_research_again(request: Request, ref: str, reason: str = Form(""), csrf: str = Form("")):
    """v5.15 — the curator asks Trace to try the provenance research again (after the source came back, a corrected history,
    or simply doubt). One AssistantsRequested {for: trace} in the person's name; the host runs Trace alone (host v0.6) and
    the chain appears in the lane. Nothing is deleted: every earlier assessment stays in the register."""
    user = require_user(request)
    _check(request, user, "prov", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    if ((rec.get("collection") or {}).get("collection_status") or "IN_COLLECTION") not in ("IN_COLLECTION", "ON_LOAN"):
        raise HTTPException(400, i18n.t(lang_of(request), "err.gone"))
    try:
        write_event(ref, "AssistantsRequested", {"for": "trace", "reason": reason.strip() or None, "after": "research_again", "role": user.get("roles")}, user)
        return _redirect_done(ref, "prov_research")
    except Exception as ex:
        return _fail(request, ref, ex)


@app.post("/objects/{ref}/status")
async def change_object_status(request: Request, ref: str, collection_status: str = Form(...), reason: str = Form(""), reference: str = Form(""),
                               keep_public: str = Form(""), csrf: str = Form(""),
                               borrower: str = Form(""), venue: str = Form(""), city: str = Form(""), country: str = Form(""), loan_from: str = Form(""), until: str = Form(""), agreement: str = Form("")):
    """v5.11 — the object left the collection (or came back). One signed event with the status, the reason and the reference to
    the act, decision or police report. Nothing is deleted: the record stays with its history, the object leaves the work queues,
    and a published copy is withdrawn by the publishing sequence (a stolen object may stay public, marked, to help recovery)."""
    user = require_user(request)
    _check(request, user, "collection", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    if collection_status not in COLLECTION_STATUSES:
        raise HTTPException(400, "unknown status")
    prev = (rec.get("collection") or {}).get("collection_status") or "IN_COLLECTION"
    if not reason.strip():
        request.session["flash_error"] = i18n.t(lang_of(request), "err.reason")
        return RedirectResponse(f"/objects/{ref}?done=error#lane-coll", status_code=303)
    if collection_status == prev:
        return RedirectResponse(f"/objects/{ref}#lane-coll", status_code=303)
    payload = {"collection_status": collection_status, "previous_status": prev, "reason": reason.strip(), "reference": reference.strip() or None,
               "keep_public": (bool(keep_public) and collection_status == "STOLEN") or collection_status in ("ON_LOAN", "IN_COLLECTION"),   # v5.21: a loan and a return keep the record public
               "record_status_before": rec.get("status"), "role": user.get("roles")}
    if collection_status == "ON_LOAN":        # v5.21: where the work is, until when, under which agreement - the public copy says it (publishing v0.1.7)
        loan = {"borrower": borrower.strip(), "venue": venue.strip() or borrower.strip(), "city": city.strip(), "country": country.strip(), "loan_from": loan_from.strip() or None, "until": until.strip() or None, "agreement": agreement.strip() or None}
        if not loan["borrower"]:
            request.session["flash_error"] = i18n.t(lang_of(request), "coll.loan.err"); return RedirectResponse(f"/objects/{ref}?done=error#lane-coll", status_code=303)
        for k in ("loan_from", "until"):
            if loan[k] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", loan[k]):
                request.session["flash_error"] = i18n.t(lang_of(request), "info.err.date"); return RedirectResponse(f"/objects/{ref}?done=error#lane-coll", status_code=303)
        payload.update(loan)
    try:
        write_event(ref, "ObjectStatusChanged", payload, user)
        return _redirect_done(ref, "coll_back" if collection_status == "IN_COLLECTION" else ("coll_loan" if collection_status == "ON_LOAN" else "coll_changed"))
    except Exception as ex:
        return _fail(request, ref, ex)


# ----------------------------------------------------------------------------- intake — « Nouvel objet » (E-04b, v5.8 · demo beat 1)
WATCH_TERMS = ("saisie", "spoliation", "spolié", "confisqu", "aryanis", "mnr", "1933", "1940", "1941", "1942", "1943", "1944", "vente forcée", "juif")
INTAKE_FIELDS = ("inventory", "title", "author", "date", "domain", "denomination", "technique", "dimensions", "description", "history", "former_owners", "location")


def _watch(record: dict) -> list[str]:
    """The import-time provenance watch (same terms as data/load_events.py): a term a person must read before publication."""
    text = " ".join(str(record.get(k) or "") for k in ("history", "former_owners", "description")).lower()
    return sorted({t for t in WATCH_TERMS if t in text})


def _new_ref(m: dict, inventory: str) -> str:
    """A stable object id from the inventory number (letters, digits, dots and dashes), unique in the store."""
    base = re.sub(r"[^A-Za-z0-9.-]+", "-", inventory.strip()).strip("-")[:40] or "NEW"
    ref, n = base, 1
    while ref in m["view"]:
        n += 1; ref = f"{base}-{n}"
    return ref


INTAKE_KEPT = ("archive_note", "photo_credit", "photo_licence", "photo_rights_holder")   # v5.42.7 (unit 61): typed beside the fields, kept when the form comes back


def _intake_kept(form, values: dict) -> dict:
    """_intake_kept."""
    return dict(values, **{k: (form.get(k) or "").strip() for k in INTAKE_KEPT}, synthetic="1" if form.get("synthetic") else "")


def intake_duplicate(view: dict, inventory: str, lang: str = "fr") -> dict | None:
    """v5.42.7 (unit 61; Alex, 23 Oct 10:10: "what happens if a duplicate object is uploaded either manually or via the bulk upload?").
    The record that already holds this inventory number, or None. Numbers are compared as the import compares them (bulk_intake.inv_key:
    letter case and repeated spaces ignored), on the import's own map (bulk_registered), so the two ways in agree. An inventory number
    names one object: New object refuses it; nothing overrides that (a change to the existing record is a correction, on its page)."""
    hit = bulk_registered(view).get(BULK.inv_key(inventory))
    if not hit:
        return None
    rec = view.get(hit["objectId"]) or {"objectId": hit["objectId"]}
    return {"ref": hit["objectId"], "inventory": rec.get("inventory") or inventory, "title": title_of(rec, lang), "status": rec.get("status")}


def _intake_screen(record: dict, archive_note: str, photo_bytes: bytes | None, endpoint: str | None = None, post=None, credential=None) -> tuple:
    """v5.38 (E-20): screen a record at intake. Returns (result, flag_payload or None, hold_assistants). The record is registered as
    typed whatever the result; a hit, or a check that could not run, becomes a ContentFlagged event (fails closed)."""
    res = CC.screen(record, archive_note, photo_bytes or None, endpoint=endpoint, post=post, credential=credential)
    flag = None
    if CC.needs_flag(res):
        flag = {"status": res["status"], "flags": res["flags"], "checked": res["checked"], "error": res["error"],
                "service": res["service"], "checker": res["version"], "api_version": res["api_version"]}
    return res, flag, CC.holds_assistants(res)


def _thumb(data: bytes) -> bytes | None:
    """A 480 px JPEG for the cards and the table (Pillow when present, otherwise none — the page then serves the original)."""
    try:
        from PIL import Image
        import io
        im = Image.open(io.BytesIO(data)); im.thumbnail((480, 480))
        out = io.BytesIO(); im.convert("RGB").save(out, "JPEG", quality=82); return out.getvalue()
    except Exception:
        return None


@app.get("/objects/new", response_class=HTMLResponse)
def intake_form(request: Request):
    user = require_user(request)
    if not can(user, "intake"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    return render(request, "intake.html", csrf=csrf_token(request), fields=INTAKE_FIELDS, values=request.session.pop("intake_values", {}),
                  error=request.session.pop("flash_error", None), active_tab="queue", photo_holders=PHOTO_HOLDERS, photo_policy=photo_policy(),
                  dup=request.session.pop("intake_dup", None))      # v5.42.7 (unit 61): the record that already holds the number


@app.post("/objects/new")
async def intake_submit(request: Request):
    user = require_user(request)
    form = await request.form()
    _check(request, user, "intake", form.get("csrf", ""))
    values = {k: (form.get(k) or "").strip() for k in INTAKE_FIELDS}
    if not values["inventory"] or not values["title"]:
        request.session["flash_error"] = i18n.t(lang_of(request), "intake.err.required"); request.session["intake_values"] = values
        return RedirectResponse("/objects/new", status_code=303)
    photo = form.get("photo")
    photo_bytes = await photo.read() if photo is not None and getattr(photo, "filename", "") else b""
    # v5.42.7 (unit 61): an inventory number already in the collection is refused before anything is written - no event, no photograph.
    # The photograph is read first: it is the route's last await, so nothing else runs on this replica between the check and the writes.
    # The read is fresh (the import's load reads the same way, _WorkbenchStore.registered); the intake already re-reads after each event.
    try:
        m = read_model(force=True)
    except Exception as ex:                      # the collection could not be read: nothing is written, the form comes back as typed
        request.session["flash_error"] = f"{type(ex).__name__}: {str(ex)[:300]}"
        request.session["intake_values"] = _intake_kept(form, values)
        return RedirectResponse("/objects/new", status_code=303)
    dup = intake_duplicate(m["view"], values["inventory"], lang_of(request))
    if dup:
        request.session["intake_dup"] = dict(dup, can_correct=can(user, "validate"), photo=bool(photo_bytes))
        request.session["intake_values"] = _intake_kept(form, values)
        return RedirectResponse("/objects/new", status_code=303)
    ref = _new_ref(m, values["inventory"])
    holder = (form.get("photo_rights_holder") or "unknown").strip().lower()             # v5.40: who holds the photograph's rights
    holder = holder if holder in PHOTO_HOLDERS else "unknown"
    if photo_bytes and holder == "open_licence" and not any(k in (form.get("photo_licence") or "").lower() for k in PHOTO_OPEN_WORDS):
        request.session["flash_error"] = i18n.t(lang_of(request), "intake.err.open_licence"); request.session["intake_values"] = values
        return RedirectResponse("/objects/new", status_code=303)
    record = {k: v for k, v in values.items() if v}
    record["has_image"] = bool(photo_bytes)
    record["museum_name"] = "Musée National des Arts Réunis"
    watch = _watch(record)
    archive_note = (form.get("archive_note") or "").strip()
    screen, flag, hold = _intake_screen(record, archive_note, photo_bytes, credential=_credential())   # v5.38 (E-20)
    try:
        write_event(ref, "ObjectRegistered", {"ref": ref, "inventory": values["inventory"], "museum": "MNAR", "domain": values.get("domain"),
                                              "source": "intake", "isSynthetic": bool(form.get("synthetic")), "isStandIn": False, "role": user.get("roles")}, user)
        write_event(ref, "MetadataImported", {"record": record, "source": "intake", "scope": "PUBLIC-CANDIDATE", "screen_flags": screen["flags"],
                                              "screen": {"status": screen["status"], "checked": screen["checked"], "checker": screen["version"]},   # v5.38
                                              "provenance_watch": watch, "rights_status": "NOT_CLEARED", "isSynthetic": bool(form.get("synthetic")),
                                              "isStandIn": False, "source_museum": None, "source_record": None, "archive_note": archive_note}, user)
        if flag:                                                 # v5.38 (E-20): publication waits for a curator (publishing rule 4)
            write_event(ref, "ContentFlagged", flag, user, actor=CC.ACTOR)
        media_error = None
        if photo_bytes:
            try:
                cc = _images()
                name = getattr(photo, "filename", "photo.jpg"); ext = os.path.splitext(name)[1].lower() or ".jpg"
                ctype = getattr(photo, "content_type", None) or "image/jpeg"
                from azure.storage.blob import ContentSettings
                cc.upload_blob(f"{ref}/original{ext}", photo_bytes, overwrite=True, content_settings=ContentSettings(content_type=ctype))
                th = _thumb(photo_bytes)
                if th:
                    cc.upload_blob(f"{ref}/thumb.jpg", th, overwrite=True, content_settings=ContentSettings(content_type="image/jpeg"))
                    _img_cache[f"{ref}/thumb"] = (th, "image/jpeg")
                _img_cache[f"{ref}/original"] = (photo_bytes, ctype); _img_missing.pop(f"{ref}/original", None); _img_missing.pop(f"{ref}/thumb", None)
                write_event(ref, "MediaAttached", {"blob": f"{ref}/original{ext}", "thumb": bool(th), "bytes": len(photo_bytes), "content_type": ctype,
                                                   "credit": (form.get("photo_credit") or "").strip() or (studio_credit() if holder == "museum" else ""),
                                                   "licence": (form.get("photo_licence") or "").strip(), "rights_holder": holder}, user)
            except Exception as ex:                  # the record stands even if the photograph could not be stored
                media_error = f"{type(ex).__name__}: {str(ex)[:200]}"
        if not hold:                                             # v5.38: a planted instruction in the note holds the assistants until a curator clears it
            write_event(ref, "AssistantsRequested", {"assistants": ["folio", "cachet", "trace"], "reason": "intake", "via": "workbench",
                                                     "note": "run by the agent host when it listens (E-02); until then: python src/agents/demo_set.py --add " + ref}, user)
    except HTTPException:
        raise
    except Exception as ex:
        request.session["flash_error"] = f"{type(ex).__name__}: {str(ex)[:300]}"; request.session["intake_values"] = values
        return RedirectResponse("/objects/new", status_code=303)
    if media_error:
        request.session["flash_error"] = i18n.t(lang_of(request), "intake.err.photo") + " " + media_error
        return RedirectResponse(f"/objects/{ref}?done=error", status_code=303)
    return RedirectResponse(f"/objects/{ref}?done=registered", status_code=303)


# ----------------------------------------------------------------------------- v5.41 (20 Oct 2026, unit 46): the Import page - the museum's own export
# The engine (app/bulk_intake.py) is also the intake job's: the same mapping, dry run, content check and events as "New object".
# The page takes BULK_PAGE_MAX_ROWS rows at most; larger batches go through the intake container and the job (docs/bulk-intake.md).
INTAKE_ACCOUNT_URL = os.environ.get("INTAKE_ACCOUNT_URL", "").strip()
INTAKE_CONTAINER = os.environ.get("INTAKE_CONTAINER", "").strip()
BULK_LOCAL_DIR = os.environ.get("BULK_LOCAL_DIR", "").strip()
BATCH_NAME = re.compile(r"[a-z0-9][a-z0-9-]{2,62}")
MAPPING_MAX_BYTES = 64 * 1024
_bulk_running: dict = {}


def _bulk_root() -> str:
    import tempfile
    return BULK_LOCAL_DIR or os.path.join(tempfile.gettempdir(), "mnar-bulk-intake")


def _bulk_batch(name: str):
    """One batch: in the private intake container when it is configured, otherwise in a folder on this replica (one replica only)."""
    if not BATCH_NAME.fullmatch(name or ""):
        raise HTTPException(404, "no such batch")
    if INTAKE_ACCOUNT_URL and INTAKE_CONTAINER:
        from azure.storage.blob import ContainerClient
        return BULK.BlobBatch(ContainerClient(INTAKE_ACCOUNT_URL, INTAKE_CONTAINER, credential=_credential()), name)
    return BULK.DirBatch(_bulk_root(), name)


def bulk_registered(view: dict) -> dict:
    """What the collection holds now, by inventory number - the read model's view (the job reads the store itself)."""
    return {BULK.inv_key(r.get("inventory")): {"objectId": ref, "batch": r.get("bulk_batch")} for ref, r in view.items() if r.get("inventory")}


class _WorkbenchStore(BULK.CosmosStore):
    """The engine's store through the Workbench's own identity; what is registered comes from a fresh read model."""
    def registered(self) -> dict:
        return bulk_registered(read_model(force=True)["view"])


def _person(user: dict) -> dict:
    return {"type": "person", "id": user.get("upn"), "display": user.get("name"), "roles": user.get("roles"), "mode": user.get("mode")}


def _written_by() -> str:
    return "workbench " + VERSION.split(" · ")[0] + " " + BULK.VERSION


def _upload_size(f) -> int:
    f.file.seek(0, 2); n = f.file.tell(); f.file.seek(0)
    return n


def _bulk_age_s(at) -> float:
    """Seconds since a load last wrote its progress (it writes every 25 objects); unknown = long ago."""
    try:
        return time.time() - datetime.datetime.fromisoformat(str(at)).timestamp()
    except (TypeError, ValueError):
        return float("inf")


def _bulk_json(batch, rel: str) -> dict | None:
    raw = batch.get(rel)
    return json.loads(raw.decode("utf-8")) if raw else None


def _bulk_load(name: str, user: dict) -> None:
    """The load, in the background: run_load writes its progress into the batch; the page reads it."""
    batch = _bulk_batch(name)
    try:
        post = BULK.retrying_post(_credential())
        BULK.run_load(batch, _WorkbenchStore(_container()), BULK.BlobImages(_images()),
                      lambda rec, note, img: CC.screen(rec, note, img, post=post), _person(user), _written_by(),
                      {**CC.ACTOR, "on_behalf_of": user.get("upn")}, confirmed_by=user.get("name") or user.get("upn") or "",
                      max_objects=BULK.PAGE_MAX_ROWS, studio_credit=studio_credit())
    except Exception as ex:
        state = _bulk_json(batch, "load-state.json") or {}
        state.update({"running": False, "error": f"{type(ex).__name__}: {str(ex)[:300]}", "at": now_iso()})
        batch.put("load-state.json", json.dumps(state).encode(), "application/json")
    finally:
        _bulk_running.pop(name, None)
        _img_missing.clear()
        try:
            read_model(force=True)
        except Exception:
            pass


def _import_ctx(request: Request, user: dict, name: str | None = None) -> dict:
    ctx = {"csrf": csrf_token(request), "error": request.session.pop("flash_error", None), "notice": request.session.pop("flash_notice", None),
           "active_tab": "queue", "photo_holders": PHOTO_HOLDERS, "photo_policy": photo_policy(), "x_rows": BULK.BATCH_ROWS,
           "limits": {"rows": BULK.PAGE_MAX_ROWS, "csv": BULK.PAGE_MAX_CSV_MB, "zip": BULK.PAGE_MAX_ZIP_MB, "photo": BULK.PHOTO_MAX_MB},
           "proposals": {"backlog": BULK.MAX_BACKLOG, "budget": BULK.plain(BULK.DAILY_BUDGET_USD), "per": BULK.COST_PER_RECORD_USD},
           "store_kind": "container" if (INTAKE_ACCOUNT_URL and INTAKE_CONTAINER) else "local",
           "batches": request.session.get("bulk_batches") or [], "batch": name, "rep": None, "state": None, "running": False}
    if name:
        batch = _bulk_batch(name)
        rep = _bulk_json(batch, "dry-run.json")
        if rep is None:
            raise HTTPException(404, "no such batch")
        state = _bulk_json(batch, "load-state.json") or {}
        rows = rep.pop("rows")
        ctx.update(rep=rep, state=state, running=name in _bulk_running or bool(state.get("running")),
                   refused=[r for r in rows if r["status"] != "ok"][:200], sample=[r for r in rows if r["status"] == "ok"][:12],
                   too_many=rep["counts"]["ok"] > BULK.PAGE_MAX_ROWS, last=(state.get("runs") or [None])[-1],
                   plan_time=BULK.duration_text(rep["plan"]["seconds_at_pace_cap"]))
    return ctx


@app.get("/import", response_class=HTMLResponse)
def import_form(request: Request):
    user = require_user(request)
    if not can(user, "import"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    return render(request, "import.html", **_import_ctx(request, user))


@app.post("/import")
async def import_submit(request: Request):
    """Store the files as a batch, then the dry run: nothing is written to the collection here."""
    user = require_user(request)
    form = await request.form()
    _check(request, user, "import", form.get("csrf", ""))
    lang = lang_of(request)

    def fail(key, **kw):
        request.session["flash_error"] = i18n.t(lang, key, **kw)
        return RedirectResponse("/import", status_code=303)
    export, photos, mapf = form.get("export"), form.get("photos"), form.get("mapping")
    if export is None or not getattr(export, "filename", ""):
        return fail("imp.err.no_file")
    if os.path.splitext(export.filename)[1].lower() not in (".csv", ".txt"):
        return fail("imp.err.csv_type")
    if _upload_size(export) > BULK.PAGE_MAX_CSV_MB * 1024 * 1024:
        return fail("imp.err.csv_size", mb=BULK.PAGE_MAX_CSV_MB)
    has_zip = photos is not None and bool(getattr(photos, "filename", ""))
    if has_zip:
        import zipfile
        if os.path.splitext(photos.filename)[1].lower() != ".zip":
            return fail("imp.err.zip_type")
        if _upload_size(photos) > BULK.PAGE_MAX_ZIP_MB * 1024 * 1024:
            return fail("imp.err.zip_size", mb=BULK.PAGE_MAX_ZIP_MB)
        if not zipfile.is_zipfile(photos.file):
            return fail("imp.err.zip_bad")
        photos.file.seek(0)
    mapping = None
    if mapf is not None and getattr(mapf, "filename", ""):
        raw = await mapf.read(MAPPING_MAX_BYTES + 1)
        try:
            if len(raw) > MAPPING_MAX_BYTES:
                raise ValueError("larger than 64 KB")
            mapping = BULK.load_mapping(json.loads(raw.decode("utf-8-sig")))
        except Exception as ex:
            return fail("imp.err.mapping", why=str(ex)[:200])
    holder = (form.get("photo_rights_holder") or "unknown").strip().lower()
    holder = holder if holder in PHOTO_HOLDERS else "unknown"
    credit, licence = (form.get("photo_credit") or "").strip()[:200], (form.get("photo_licence") or "").strip()[:200]
    if has_zip and holder == "open_licence" and not any(k in licence.lower() for k in PHOTO_OPEN_WORDS):
        return fail("intake.err.open_licence")
    name = time.strftime("%Y%m%d-%H%M%S", time.gmtime()) + "-" + secrets.token_hex(3)
    batch = _bulk_batch(name)
    batch.put_stream("export.csv", export.file, "text/csv")
    if has_zip:
        batch.put_stream("photos.zip", photos.file, "application/zip")
    if mapping:
        batch.put("mapping.json", json.dumps(mapping, ensure_ascii=False).encode("utf-8"), "application/json")
    try:
        BULK.run_dry(batch, bulk_registered(read_model(force=True)["view"]), holder, photo_credit=credit, photo_licence=licence)
    except BULK.ExportError as ex:
        return fail("imp.err.export", why=str(ex)[:300])
    request.session["bulk_batches"] = ([name] + [b for b in (request.session.get("bulk_batches") or []) if b != name])[:10]
    return RedirectResponse(f"/import/{name}", status_code=303)


@app.get("/import/{name}", response_class=HTMLResponse)
def import_batch(request: Request, name: str):
    user = require_user(request)
    if not can(user, "import"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    return render(request, "import.html", **_import_ctx(request, user, name))


@app.get("/import/{name}/{kind}.csv")
def import_csv(request: Request, name: str, kind: str):
    user = require_user(request)
    if not can(user, "import"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    batch = _bulk_batch(name)
    if kind == "report":
        rel = "dry-run.csv"
    elif kind == "load":
        rel = (_bulk_json(batch, "load-state.json") or {}).get("last_report") or ""
    else:
        raise HTTPException(404, "no such report")
    data = batch.get(rel) if re.fullmatch(r"(dry-run|load-\d{8}T\d{6})\.csv", rel) else None
    if data is None:
        raise HTTPException(404, "no such report")
    return Response(data, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}-{rel}"'})


@app.post("/import/{name}/load")
async def import_load(request: Request, name: str):
    """The load, after the dry run, confirmed with the number of records the person saw."""
    user = require_user(request)
    form = await request.form()
    _check(request, user, "import", form.get("csrf", ""))
    lang = lang_of(request)
    batch = _bulk_batch(name)
    back = RedirectResponse(f"/import/{name}", status_code=303)
    try:
        rep = BULK.dry_run_current(batch)
    except BULK.ExportError as ex:
        request.session["flash_error"] = i18n.t(lang, "imp.err.export", why=str(ex)[:300]); return back
    n = rep["counts"]["ok"]
    if n > BULK.PAGE_MAX_ROWS:
        request.session["flash_error"] = i18n.t(lang, "imp.too_many", n=n, max=BULK.PAGE_MAX_ROWS); return back
    if str(form.get("confirm_rows") or "") != str(n):
        request.session["flash_error"] = i18n.t(lang, "imp.err.confirm"); return back
    state = _bulk_json(batch, "load-state.json") or {}
    if name in _bulk_running or (state.get("running") and _bulk_age_s(state.get("at")) < 600):   # another replica may be loading it
        request.session["flash_error"] = i18n.t(lang, "imp.err.running"); return back
    batch.put("load-state.json", json.dumps({**state, "running": True, "error": None, "this_run_done": 0, "this_run_total": n,
                                             "at": now_iso()}).encode(), "application/json")
    th = threading.Thread(target=_bulk_load, args=(name, dict(user)), daemon=True, name=f"bulk-{name}")
    _bulk_running[name] = th
    th.start()
    return back


@app.post("/import/proposals")
async def import_proposals(request: Request):
    """Ask the assistants for the next bulk-loaded objects - at most the backlog's room, within the day's budget (the job does it on a
    schedule where there is one)."""
    user = require_user(request)
    form = await request.form()
    _check(request, user, "import", form.get("csrf", ""))
    back = str(form.get("back") or "/import")
    back = back if re.fullmatch(r"/import(/[a-z0-9-]{3,63})?", back) else "/import"
    res = BULK.queue_proposals(_WorkbenchStore(_container()), _person(user), _written_by())
    read_model(force=True)
    request.session["flash_notice"] = i18n.t(lang_of(request), "imp.prop.done", queued=res["queued"], left=res["left"], today=res["asked_today"],
                                             spent=res["spent_today_usd"], budget=res["budget_usd_a_day"])
    return RedirectResponse(back, status_code=303)



# ----------------------------------------------------------------------------- v5.18 practical information - the front door
INFO_CATEGORIES = ("hours", "tickets", "access", "accessibility", "services", "rules", "visits", "exhibitions", "contact", "about")
INFO_FIELDS = ("category", "title_fr", "title_en", "text_fr", "text_en", "valid_from", "valid_to", "location")   # v5.18.1: one language on screen - the Workbench's; the other is optional
R0_RULE_VERSION = "cachet-policy-v0.6-2026-10-19"   # mirrors src/agents/cachet_v0.RULE_VERSION - tests/render_test.py compares the two payloads field by field


def info_languages(v: dict) -> list[str]:
    """Which languages the form filled completely (title and text). v5.18.1: at least one is required, either one will do."""
    out = []
    if (v.get("title_fr") or v.get("title") or "").strip() and (v.get("text_fr") or "").strip():
        out.append("fr")
    if (v.get("title_en") or "").strip() and (v.get("text_en") or "").strip():
        out.append("en")
    return out


def info_record(ref: str, v: dict, today: str, lang: str = "fr") -> dict:
    """The same record shape data/load_info.py writes (record_of) - one shape for the loader and the form. v5.18.1: the entry is
    written in ONE language (the Workbench's); `title`/`description` carry the French text when there is one, else the English
    text, and `lang` says which; `title_en`/`description_en` carry the English text when there is one. The visitor guide searches in
    French and English and answers in the visitor's language, so a single-language entry is found and used all the same."""
    title_fr = (v.get("title_fr") or v.get("title") or "").strip() or None
    text_fr = (v.get("text_fr") or "").strip() or None
    title_en = (v.get("title_en") or "").strip() or None
    text_en = (v.get("text_en") or "").strip() or None
    has_fr = bool(title_fr and text_fr)
    return {"inventory": ref, "ref": ref, "record_type": "info", "category": v["category"],
            "title": title_fr if has_fr else title_en, "title_en": title_en,
            "lang": "fr" if has_fr else "en",
            "author": "MNAR — Service des publics (fictional)", "date": today, "last_updated": today,
            "description": text_fr if has_fr else text_en, "description_en": text_en, "domain": "information pratique", "group": "info",
            "location": v.get("location") or "Palais des Arts Réunis", "valid_from": v.get("valid_from") or None, "valid_to": v.get("valid_to") or None,
            "museum_name": "Musée National des Arts Réunis", "has_image": False, "sample_questions": None}


def info_display(record: dict, lang: str) -> tuple[dict, str | None]:
    """The entry as the reader should see it: title and text in the Workbench's language when that version exists, else the
    version that exists - with a one-line note saying so. Returns (record_for_the_page, note_key_or_None)."""
    r = dict(record or {})
    if str(r.get("record_type") or "").lower() != "info":
        return r, None
    written = r.get("lang") or "fr"
    if lang == "en":
        if r.get("description_en"):
            r["title"] = r.get("title_en") or r.get("title"); r["description"] = r["description_en"]
            return r, None
        return r, "info.lang.only_fr" if written == "fr" else None
    # French reader: `title`/`description` are French when a French version exists; an English-only entry shows its English text
    return r, ("info.lang.only_en" if written == "en" else None)


def r0_rights_payload(record: dict, decided_by: str) -> dict:
    """Rule R0 of the rights engine, as the Workbench writes it for an information entry: the museum's own text, publishable under
    the museum's licence, no judgement. Field by field the same as cachet_v0.licences(cachet_v0.decide(record), record, True, None)
    - the render test asserts it, so the two cannot drift (6 Oct 2026 lesson: a copied builder drifted once already)."""
    return {"rights_status": "LICENSED_PUBLIC", "rule": "R0",
            "basis": {"institutional_text": True, "category": record.get("category"), "last_updated": record.get("date") or record.get("last_updated")},
            "needs_human": False, "escalate_to": None,
            "metadata_licence": "fictif - publiable après validation", "media_licence": "pas d'image : information pratique",
            "rightsstatements_uri": "https://creativecommons.org/licenses/by/4.0/",
            "note": "Information pratique du musée : texte institutionnel, publiable sous la licence du musée ; expire selon sa date de validité.",
            "note_en": "The museum's own practical information: institutional text, publishable under the museum's licence; expires on its validity date.",
            "metadata_licence_code": "TEXT_PUBLISHABLE", "media_licence_code": "MEDIA_NONE", "exhibition_code": "EXHIBIT_NA",
            "media_rights_holder": "", "media_cleared": False,
            "rule_version": R0_RULE_VERSION, "decidedBy": decided_by,
            "attribution": "Objet fictif (fixture de démonstration) - Musée National des Arts Réunis, musée fictif"}


def _next_info_ref(m: dict) -> str:
    nums = [int(k.split("-")[1]) for k in m["view"] if k.startswith("INFO-") and k.split("-")[1].isdigit()]
    return f"INFO-{(max(nums) + 1) if nums else 1:04d}"


@app.get("/information/new", response_class=HTMLResponse)
def information_form(request: Request):
    user = require_user(request)
    if not can(user, "info"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    return render(request, "information.html", csrf=csrf_token(request), categories=INFO_CATEGORIES, values=request.session.pop("info_values", {}),
                  error=request.session.pop("flash_error", None), active_tab="queue")


@app.post("/information/new")
async def information_submit(request: Request):
    """v5.18 - practical information has a front door. The visitor-services officer types the entry; the Workbench writes the same
    three events the loader wrote (registered, imported, R0 rights decision) in HER name; the entry lands in her in-tray; she
    validates it as written; the publishing sequence makes it public within the minute; the visitor guide answers from it."""
    user = require_user(request)
    form = await request.form()
    _check(request, user, "info", form.get("csrf", ""))
    values = {k: (form.get(k) or "").strip() for k in INFO_FIELDS}
    if values["category"] not in INFO_CATEGORIES or not info_languages(values):   # v5.18.1: one complete language, either one
        request.session["flash_error"] = i18n.t(lang_of(request), "info.err.required"); request.session["info_values"] = values
        return RedirectResponse("/information/new", status_code=303)
    for k in ("valid_from", "valid_to"):
        if values[k] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", values[k]):
            request.session["flash_error"] = i18n.t(lang_of(request), "info.err.date"); request.session["info_values"] = values
            return RedirectResponse("/information/new", status_code=303)
    m = read_model()
    ref = _next_info_ref(m)
    today = now_iso()[:10]
    record = info_record(ref, values, today, lang_of(request))
    try:
        write_event(ref, "ObjectRegistered", {"ref": ref, "inventory": ref, "museum": "Musée National des Arts Réunis", "source_museum": None, "domain": "information pratique",
                                              "source": "workbench-information", "record_type": "info", "category": values["category"], "isSynthetic": True, "isStandIn": False, "role": user.get("roles")}, user)
        write_event(ref, "MetadataImported", {"record": record, "source": "workbench-information", "scope": "PUBLIC-CANDIDATE", "screen_flags": [], "provenance_watch": [],
                                              "rights_status": "NOT_CLEARED", "record_type": "info", "category": values["category"], "valid_to": record["valid_to"],
                                              "isSynthetic": True, "isStandIn": False, "source_museum": None, "source_record": None}, user)
        write_event(ref, "RightsDetermined", r0_rights_payload(record, "workbench:" + ",".join(user.get("roles") or [])), user)
    except HTTPException:
        raise
    except Exception as ex:
        request.session["flash_error"] = f"{type(ex).__name__}: {str(ex)[:300]}"; request.session["info_values"] = values
        return RedirectResponse("/information/new", status_code=303)
    return RedirectResponse(f"/objects/{ref}?done=info_registered", status_code=303)


# ----------------------------------------------------------------------------- licences (v5.19, E-05b) - the routes; the helpers sit after lanes_of()
@app.get("/objects/{ref}/licence/new", response_class=HTMLResponse)
def licence_form(request: Request, ref: str):
    """A request to use an image of this object - typed by the image service from the images@ mailbox (the same front door as practical
    information). The assistant answers by rule within the minute (LicenceAssessed; open access issued); the rest waits here for the
    rights officer."""
    user = require_user(request)
    if not can(user, "lic_request"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    return render(request, "licence.html", rec=rec, title=title_of(rec, lang_of(request)), csrf=csrf_token(request), uses=LICENCE_USES, formats=LICENCE_FORMATS,
                  territories=LICENCE_TERRITORIES, values=request.session.pop("lic_values", {}), error=request.session.pop("flash_error", None), active_tab="queue")


@app.post("/objects/{ref}/licence/new")
async def licence_submit(request: Request, ref: str):
    user = require_user(request)
    form = await request.form()
    _check(request, user, "lic_request", form.get("csrf", ""))
    v = {k: (form.get(k) or "").strip() for k in ("requester", "organisation", "use", "format", "territory", "duration_months", "purpose")}
    if not v["requester"] or v["use"] not in LICENCE_USES or v["format"] not in LICENCE_FORMATS or v["territory"] not in LICENCE_TERRITORIES:
        request.session["flash_error"] = i18n.t(lang_of(request), "lic.err.required"); request.session["lic_values"] = v
        return RedirectResponse(f"/objects/{ref}/licence/new", status_code=303)
    try:
        months = int(v["duration_months"] or 36)
    except ValueError:
        months = 36
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    try:
        write_event(ref, "LicenceRequested", {**v, "duration_months": months, "channel": "workbench", "role": user.get("roles")}, user)
    except HTTPException:
        raise
    except Exception as ex:
        return _fail(request, ref, ex)
    return RedirectResponse(f"/objects/{ref}?done=lic_requested#lane-lic", status_code=303)


@app.post("/objects/{ref}/licence/{req_seq}")
async def licence_decide(request: Request, ref: str, req_seq: int, action: str = Form(...), reason: str = Form(""), csrf: str = Form("")):
    """The rights officer signs (LicenceIssued with the assessed terms and fee) or declines (with a reason). Open-access licences were
    issued by the assistant already; a request without an assessment cannot be signed (the assistant answers within the minute)."""
    user = require_user(request)
    _check(request, user, "lic", csrf)
    m = read_model(); rec = m["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    q = next((x for x in licence_requests(rec) if x["seq"] == req_seq), None)
    if not q or not q.get("assessment") or q.get("decision"):
        request.session["flash_error"] = i18n.t(lang_of(request), "lic.err.state"); return RedirectResponse(f"/objects/{ref}#lane-lic", status_code=303)
    a = q["assessment"]
    try:
        if action == "issue":
            if a.get("tier") != "RATE_CARD":
                request.session["flash_error"] = i18n.t(lang_of(request), "lic.err.tier"); return RedirectResponse(f"/objects/{ref}#lane-lic", status_code=303)
            if money(a.get("fee_eur")) > 0:                  # v5.36: a paid licence is signed with its invoice, in this request
                return await _sign_paid(request, user, ref, req_seq, reason)
            ev_seq = max(int(e.get("seq") or 0) for e in m["events"].get(ref, [])) + 1
            write_event(ref, "LicenceIssued", {"licence_id": f"LIC-{ref}-{ev_seq:04d}", "tier": a.get("tier"), "licence_code": a.get("licence_code"), "fee_eur": a.get("fee_eur"),
                                               "currency": a.get("currency") or "EUR", "terms": a.get("terms"), "terms_en": a.get("terms_en"), "credit_line": a.get("credit_line"),
                                               "territory": a.get("territory"), "duration_months": a.get("duration_months"), "request_seq": req_seq, "issued_by_rule": False,
                                               "rule_version": a.get("rule_version"), "note": reason.strip(), "role": user.get("roles")}, user)
            return RedirectResponse(f"/objects/{ref}?done=lic_issued#lane-lic", status_code=303)
        if action == "decline":
            if not reason.strip():
                request.session["flash_error"] = i18n.t(lang_of(request), "err.reason"); return RedirectResponse(f"/objects/{ref}#lane-lic", status_code=303)
            write_event(ref, "LicenceDeclined", {"request_seq": req_seq, "tier": a.get("tier"), "reason": reason.strip(), "role": user.get("roles")}, user)
            return RedirectResponse(f"/objects/{ref}?done=lic_declined#lane-lic", status_code=303)
        raise HTTPException(400, "unknown action")
    except HTTPException:
        raise
    except Exception as ex:
        return _fail(request, ref, ex)


# ----------------------------------------------------------------------------- v5.36 BEGIN - the licence invoice: routes
# Signing a paid licence issues its invoice in the same request; "Issue the invoice" for a paid licence that has none; the invoice page;
# a payment recorded once. Numbers: the next is read from the store and written under _INVOICE_LOCK in the same request - no gap and no
# duplicate with ONE Workbench replica (decisions page 10c: pin it); two replicas signing at the same instant could take the same number
# (render_test shows it).
_INVOICE_LOCK = threading.Lock()
SIGN_FIELDS = ("lic_name", "lic_address", "lic_postcode", "lic_city", "lic_country", "lic_siren", "lic_vat_number", "lic_reference", "reason")


def _invoice_seqs_in_store() -> list[int]:
    """Every invoice number written so far, read from the store now (one query across objects) - never the 30-s copy."""
    rows = _container().query_items("SELECT c.payload.invoice_seq AS s FROM c WHERE c.type = 'InvoiceIssued'", enable_cross_partition_query=True)
    return [int(r.get("s") or 0) for r in rows]


def _object_now(ref: str) -> tuple[dict | None, list[dict]]:
    """One object folded from its own events as the store holds them now (a second post of the same form finds the first one's events)."""
    evs = object_events(ref)
    return (fold(evs)[0].get(ref) if evs else None), evs


def _back_to_form(request: Request, ref: str, req_seq: int, form, key: str) -> RedirectResponse:
    request.session["flash_error"] = i18n.t(lang_of(request), key)
    request.session["sign_values"] = {k: str(form.get(k) or "") for k in SIGN_FIELDS}
    return RedirectResponse(f"/objects/{ref}/licence/{req_seq}/sign", status_code=303)


async def _sign_paid(request: Request, user: dict, ref: str, req_seq: int, note: str) -> RedirectResponse:
    """The rights officer signs a paid rate-card licence: LicenceIssued, now with the licensee's billing details, then InvoiceIssued -
    one request, the number read from the store under the lock. A post without billing details (the object page's one-click button)
    goes to the billing form first; a licensee outside France is refused for now (decisions page 10d); nothing is written on a refusal."""
    form = await request.form()
    if not any(str(form.get(k) or "").strip() for k in SIGN_FIELDS[:4]):
        return RedirectResponse(f"/objects/{ref}/licence/{req_seq}/sign", status_code=303)
    settings = invoice_settings()
    if not settings:
        return _back_to_form(request, ref, req_seq, form, "inv.err.settings")
    buyer, problem = licensee_from(form)
    if problem:
        return _back_to_form(request, ref, req_seq, form, problem)
    with _INVOICE_LOCK:
        rec, evs = _object_now(ref)
        q = next((x for x in licence_requests(rec or {}) if x["seq"] == req_seq), None)
        if not q or not q.get("sign_billing"):
            request.session["flash_error"] = i18n.t(lang_of(request), "lic.err.state")
            return RedirectResponse(f"/objects/{ref}?done=error#lane-lic", status_code=303)
        a = q["assessment"]
        seq = next_invoice_seq(_invoice_seqs_in_store())
        licence = {"licence_id": f"LIC-{ref}-{last_seq(evs) + 1:04d}", "tier": a.get("tier"), "licence_code": a.get("licence_code"), "fee_eur": a.get("fee_eur"),
                   "currency": a.get("currency") or "EUR", "terms": a.get("terms"), "terms_en": a.get("terms_en"), "credit_line": a.get("credit_line"),
                   "territory": a.get("territory"), "duration_months": a.get("duration_months"), "request_seq": req_seq, "issued_by_rule": False,
                   "rule_version": a.get("rule_version"), "note": (note or "").strip(), "licensee": buyer, "role": user.get("roles")}
        lev = write_event(ref, "LicenceIssued", licence, user, refresh=False)
        try:
            invoice = build_invoice(rec, q, {**licence, "ts": lev.get("ts")}, settings, seq, lev.get("ts") or now_iso(), buyer)
            write_event(ref, "InvoiceIssued", {**invoice, "role": user.get("roles")}, user)
        except Exception as ex:                             # the licence is signed; its invoice is issued from the object page ("Issue the invoice")
            read_model(force=True)
            request.session["flash_error"] = i18n.t(lang_of(request), "inv.err.after_licence") + f" {type(ex).__name__}: {str(ex)[:200]}"
            return RedirectResponse(f"/objects/{ref}?done=error#lane-lic", status_code=303)
    return RedirectResponse(f"/objects/{ref}?done=lic_invoiced#lane-lic", status_code=303)


@app.get("/objects/{ref}/licence/{req_seq}/sign", response_class=HTMLResponse)
def licence_sign_form(request: Request, ref: str, req_seq: int):
    """Sign a paid licence and issue its invoice - or issue the invoice of a paid licence signed without one: the request, the fee, the
    VAT and the total as the invoice will show them, the licensee's billing details, one button. The rights officer's step."""
    user = require_user(request)
    if not can(user, "lic"):
        raise HTTPException(403, i18n.t(lang_of(request), "err.role"))
    rec = read_model()["view"].get(ref)
    if not rec:
        raise HTTPException(404)
    q = next((x for x in licence_requests(rec) if x["seq"] == req_seq), None)
    mode = "sign" if q and q.get("sign_billing") else "invoice" if q and q.get("needs_invoice") else None
    if not mode:
        return RedirectResponse(f"/objects/{ref}#lane-lic", status_code=303)
    settings = invoice_settings()
    vat = (settings or {}).get("vat") or {}
    rate = str(vat.get("rate") or "")
    tax = vat_of(q["fee"], rate) if rate else None
    prices = {"net": eur(q["fee"]), "rate": rate, "vat": eur(tax) if tax is not None else "—", "total": eur(q["fee"] + tax) if tax is not None else "—"}
    values = request.session.pop("sign_values", None) or {"lic_name": q.get("organisation") or q.get("requester") or "", "lic_country": "FR"}
    return render(request, "licence_sign.html", rec=rec, q=q, mode=mode, title=title_of(rec, lang_of(request)), prices=prices, settings=settings or {},
                  ready=bool(settings), vat_question=vat.get("question_en" if lang_of(request) == "en" else "question_fr"), vat_confirmed=vat.get("status") == "CONFIRMED",
                  countries=LICENSEE_COUNTRIES, values=values, csrf=csrf_token(request), error=request.session.pop("flash_error", None), active_tab="queue")


@app.post("/objects/{ref}/licence/{req_seq}/invoice")
async def invoice_issue(request: Request, ref: str, req_seq: int):
    """'Issue the invoice' for a paid licence that has none - signed before v5.36, or its invoice could not be written: the same numbering
    under the same lock; the licence itself is not touched. Decisions page 10e: the demonstration's older paid licences are left as they are."""
    user = require_user(request)
    form = await request.form()
    _check(request, user, "lic", str(form.get("csrf") or ""))
    settings = invoice_settings()
    if not settings:
        return _back_to_form(request, ref, req_seq, form, "inv.err.settings")
    buyer, problem = licensee_from(form)
    if problem:
        return _back_to_form(request, ref, req_seq, form, problem)
    try:
        with _INVOICE_LOCK:
            rec, evs = _object_now(ref)
            if rec is None:
                raise HTTPException(404)
            q = next((x for x in licence_requests(rec) if x["seq"] == req_seq), None)
            if not q or not q.get("needs_invoice"):
                request.session["flash_error"] = i18n.t(lang_of(request), "inv.err.state")
                return RedirectResponse(f"/objects/{ref}?done=error#lane-lic", status_code=303)
            invoice = build_invoice(rec, q, q["decision"], settings, next_invoice_seq(_invoice_seqs_in_store()), now_iso(), buyer)
            write_event(ref, "InvoiceIssued", {**invoice, "role": user.get("roles")}, user)
    except HTTPException:
        raise
    except Exception as ex:
        return _fail(request, ref, ex)
    return RedirectResponse(f"/objects/{ref}?done=inv_issued#lane-lic", status_code=303)


@app.get("/objects/{ref}/invoice/{invoice_no}", response_class=HTMLResponse)
def invoice_page(request: Request, ref: str, invoice_no: str):
    """One invoice as it was issued, ready to print: in French with English beside it (invoices must be in French), from its InvoiceIssued
    event alone - an invoice never changes once issued - with its payments and what is still due; the staff warning while the VAT rate is
    to be confirmed (decisions page 10a). Signed-in staff."""
    user = require_user(request)
    rec = read_model()["view"].get(ref)
    find = lambda r: next((e for e in (r or {}).get("invoice_events") or [] if e["type"] == "InvoiceIssued" and e.get("invoice_no") == invoice_no), None)
    ev = find(rec)
    if ev is None:
        try:
            rec, _ = fresh_object(ref)                      # issued moments ago, not yet in the shared copy
        except Exception:
            rec = None
        ev = find(rec)
    if ev is None:
        raise HTTPException(404, i18n.t(lang_of(request), "err.notfound"))
    inv = next(i for i in invoices_of(rec) if i["no"] == invoice_no)
    return render(request, "invoice.html", rec=rec, ev=ev, inv=inv, title=f"{invoice_no} · {title_of(rec, lang_of(request))}", can_pay=can(user, "lic"),
                  methods=PAYMENT_METHODS, today=paris_date(), csrf=csrf_token(request), eur=eur, tf=lambda k, **kw: i18n.t("fr", k, **kw),
                  te=lambda k, **kw: i18n.t("en", k, **kw), active_tab="queue")


@app.post("/objects/{ref}/invoice/{invoice_no}/payment")
async def payment_record(request: Request, ref: str, invoice_no: str):
    """A payment against one invoice, recorded ONCE even if the form is posted twice: the form carries its own id (the invoice and the
    payment's number), and a payment with that id already in the store is not written again. The amount is at most what is still due."""
    user = require_user(request)
    form = await request.form()
    _check(request, user, "lic", str(form.get("csrf") or ""))
    form_id = str(form.get("form_id") or "").strip()[:80]
    amount, day = parse_amount(form.get("amount")), str(form.get("date") or "").strip()
    method = form.get("method") if form.get("method") in PAYMENT_METHODS else "other"
    reference = re.sub(r"\s+", " ", str(form.get("reference") or "")).strip()[:120]
    try:
        with _INVOICE_LOCK:
            rec, evs = _object_now(ref)
            if rec is None:
                raise HTTPException(404)
            if form_id and any(e.get("type") == "PaymentReceived" and (e.get("payload") or {}).get("form_id") == form_id for e in evs):
                return RedirectResponse(f"/objects/{ref}?done=pay_once#lane-lic", status_code=303)
            inv = next((i for i in invoices_of(rec) if i["no"] == invoice_no), None)
            problem = payment_problem(inv, amount, day, paris_date()) or (None if form_id else "pay.err.state")
            if problem:
                request.session["flash_error"] = i18n.t(lang_of(request), problem)
                return RedirectResponse(f"/objects/{ref}?done=error#lane-lic", status_code=303)
            write_event(ref, "PaymentReceived", {"invoice_no": inv["no"], "invoice_seq": inv["seq"], "licence_id": inv["licence_id"], "amount": f"{amount:.2f}",
                                                 "currency": inv["currency"], "date": day, "method": method, "reference": reference, "form_id": form_id,
                                                 "balance_after": f"{inv['balance'] - amount:.2f}", "role": user.get("roles")}, user)
    except HTTPException:
        raise
    except Exception as ex:
        return _fail(request, ref, ex)
    return RedirectResponse(f"/objects/{ref}?done=pay_recorded#lane-lic", status_code=303)
# ----------------------------------------------------------------------------- v5.36 END (routes)


@app.post("/admin/refresh")
def refresh(request: Request):
    user = require_user(request)
    if "Admin" not in user.get("roles", []) and user.get("mode") != "simulated":
        raise HTTPException(403, "Rôle Administration requis." if lang_of(request) == "fr" else "Administrator role required.")   # v5.41.2: in the reader's language
    m = read_model(force=True)
    return {"objects": len(m["view"]), "events": sum(m["counts"].values()), "by_type": m["counts"]}


# ----------------------------------------------------------------------------- v5.37 (16 Oct 2026, unit 14): the Sources page
# Alex (16 Oct 14:26): adding a research source must be "UI-driven and as easy as possible". A curator adds a website's search link or an
# uploaded list, tests it on a work, saves it ON TRIAL; Trace uses it at once ("Ask the assistants again"); only the head of collections
# trusts it or switches it off. Every step is an event in the event store's own `sources` container (same account, same identity and
# role; the ~20 readers of the object ledger never see a source stream). The rules live in source_kinds.py - the same file Trace runs.
from . import source_kinds as SK  # noqa: E402

SOURCES_CONTAINER = os.environ.get("SOURCES_CONTAINER", "sources")
SOURCE_SAMPLE = os.environ.get("SOURCE_SAMPLE_TITLE", "Lion au serpent")    # the known work a test searches for when no work is open
SOURCE_UPLOAD_MAX = 20_000_000                                              # an uploaded list is read up to this size, then refused
_src_cache = {"at": 0.0, "events": None, "error": None}
SOURCE_FORM_KEYS = ("name", "holds", "link", "language", "terms_ack", "sample", "draft", "file_name") + tuple("col_" + f for f in SK.FIELDS)


def _sources_container():
    global _cosmos
    from azure.cosmos import CosmosClient
    if _cosmos is None:
        _cosmos = CosmosClient(COSMOS_ENDPOINT, credential=_credential())
    return _cosmos.get_database_client(COSMOS_DATABASE).get_container_client(SOURCES_CONTAINER)


def source_events(force: bool = False) -> list[dict] | None:
    """The register's events (10 s cache); None when it cannot be read (the container is not created yet) - the page says so."""
    now = time.time()
    if not force and _src_cache["events"] is not None and now - _src_cache["at"] < 10:
        return _src_cache["events"]
    try:
        ev = [{k: v for k, v in e.items() if not k.startswith("_")} for e in _sources_container().query_items("SELECT * FROM c", enable_cross_partition_query=True)]
        _src_cache.update(at=now, events=ev, error=None)
    except Exception as ex:
        _src_cache.update(at=now, events=None, error=type(ex).__name__)
    return _src_cache["events"]


def write_source_event(sid: str, etype: str, payload: dict, user: dict) -> dict:
    """The register's one writer: the signed-in person as actor, the next number of that source's stream (a collision retries once)."""
    if etype not in SK.EVENTS or not str(sid).startswith(SK.STREAM_PREFIX):
        raise HTTPException(403, f"the Workbench may not write {etype} to {sid}")
    cont = _sources_container()
    rows = list(cont.query_items("SELECT c.seq FROM c WHERE c.objectId = @o", parameters=[{"name": "@o", "value": sid}], partition_key=sid))
    seq = max([int(r.get("seq") or 0) for r in rows] + [0]) + 1
    actor = {"type": "person", "id": user.get("upn"), "display": user.get("name"), "roles": user.get("roles"), "mode": user.get("mode")}
    for attempt in (0, 1):
        ev = {"id": f"{sid}:{seq + attempt:04d}", "objectId": sid, "seq": seq + attempt, "type": etype, "ts": now_iso(), "actor": actor,
              "payload": payload, "writtenBy": "workbench " + VERSION.split(" · ")[0]}
        try:
            cont.create_item(ev)
            break
        except Exception as ex:
            if attempt == 1 or "Conflict" not in type(ex).__name__ + str(ex):
                raise
    source_events(force=True)
    return ev


def _src_back(request: Request, sid: str = "", code: str = "", error: str = "") -> RedirectResponse:
    if error:
        request.session["flash_error"] = error
    q = (f"?draft={sid}" if sid and not code else (f"?done={code}" if code else "")) + (f"#src-{sid}" if code and sid else ("#test" if sid else ""))
    return RedirectResponse("/sources" + q, status_code=303)


@app.get("/sources", response_class=HTMLResponse)
def sources_page(request: Request, draft: str = "", ref: str = "", kind: str = "", done: str = ""):
    user = require_user(request)
    events = source_events()
    m = read_model()
    work = m["view"].get(ref) if ref else None
    sample = title_of(work) if work else SOURCE_SAMPLE
    assessed = [pv for r in m["view"].values() for pv in (r.get("provenance_history") or [])]
    ctx = SK.page_context(events or [], (user or {}).get("roles"), findings=SK.findings(assessed), draft_id=draft)
    form = request.session.pop("src_form", None) or {}
    if ctx.get("draft") and not form:
        form = SK.form_from(ctx["draft"])
    kind = kind if kind in SK.KINDS else ((ctx.get("draft") or {}).get("kind") or "search_link")
    return render(request, "sources.html", active_tab="sources", store_ok=events is not None, csrf=csrf_token(request), form=form,
                  sample=form.get("sample") or sample, ref=ref, kind=kind, done=done,
                  error=request.session.pop("flash_error", None), **ctx)


@app.post("/sources/test")
async def sources_test(request: Request):
    """Test a source before it is saved: the definition as typed (or the list as uploaded), one sample search, what came back - one
    SourceTested event on the source's (draft) stream. Saving is a separate press, after a test that RAN."""
    user = require_user(request)
    form = await request.form()
    _check(request, user, "src_add", form.get("csrf", ""))
    kind = form.get("kind") if form.get("kind") in SK.KINDS else "search_link"
    vals = {k: str(form.get(k) or "").strip() for k in SOURCE_FORM_KEYS}
    events = source_events(force=True)
    if events is None:
        return _src_back(request, error=i18n.t(lang_of(request), "src.err.store"))
    existing = SK.fold_sources(events)
    prev = existing.get(vals["draft"]) if (existing.get(vals["draft"]) or {}).get("status") == "draft" else None
    header, rows = [], []
    if kind == "list":
        up = form.get("file")
        data = await up.read(SOURCE_UPLOAD_MAX + 1) if up is not None and getattr(up, "filename", "") else b""
        if len(data) > SOURCE_UPLOAD_MAX:                             # never more than 20 MB read into memory
            request.session["src_form"] = vals
            return _src_back(request, error=i18n.t(lang_of(request), "src.err.file.size"))
        if data:
            header, rows, ferr = SK.parse_upload(up.filename, data)
            if ferr:
                request.session["src_form"] = vals
                return _src_back(request, error=i18n.t(lang_of(request), "src.err." + ferr))
            vals["file_name"] = up.filename
            if not any(vals.get("col_" + f) for f in SK.FIELDS):
                vals.update({"col_" + f: c for f, c in SK.guess_columns(header).items()})
        elif prev and (prev.get("definition") or {}).get("kind") == "list":
            header, rows = (prev.get("definition") or {}).get("header") or [], prev.get("rows") or []     # the columns chosen again: the rows stay
            vals["file_name"] = vals["file_name"] or (prev.get("definition") or {}).get("file") or ""
    d = SK.definition_from(vals, kind, header, rows)
    sid = prev["id"] if prev else SK.new_source_id(d["name"], existing)
    test = SK.run_test(dict(d, id=sid), vals["sample"] or SOURCE_SAMPLE, SK.Fetcher())
    try:
        write_source_event(sid, "SourceTested", {"definition": d, "test": test, "draft": True, "role": user.get("roles")}, user)
    except Exception as ex:
        request.session["src_form"] = {k: v for k, v in vals.items() if k != "draft"}
        return _src_back(request, error=f"{type(ex).__name__}: {str(ex)[:200]}")
    request.session["src_form"] = dict(vals, draft=sid)
    return _src_back(request, sid)


@app.post("/sources/{sid}/save")
async def sources_save(request: Request, sid: str, csrf: str = Form("")):
    user = require_user(request)
    _check(request, user, "src_add", csrf)
    s = SK.fold_sources(source_events(force=True) or []).get(sid)
    if not s or s["status"] != "draft":
        raise HTTPException(404)
    last = s.get("last_test") or {}
    if not last.get("ran"):
        return _src_back(request, sid, error=i18n.t(lang_of(request), "src.err.untested"))
    d = {k: v for k, v in (s.get("definition") or {}).items() if k != "rows"}
    write_source_event(sid, "SourceAdded", {"tested_seq": last.get("seq"), "definition": d, "status": "trial", "role": user.get("roles")}, user)
    request.session.pop("src_form", None)
    return _src_back(request, sid, code="added")


@app.post("/sources/{sid}/retest")
async def sources_retest(request: Request, sid: str, csrf: str = Form(""), sample: str = Form("")):
    user = require_user(request)
    _check(request, user, "src_add", csrf)
    s = SK.fold_sources(source_events(force=True) or []).get(sid)
    if not s or s["status"] == "draft":
        raise HTTPException(404)
    test = SK.run_test(SK.as_definition(s), sample.strip() or SOURCE_SAMPLE, SK.Fetcher())
    write_source_event(sid, "SourceTested", {"test": test, "draft": False, "role": user.get("roles")}, user)
    return _src_back(request, sid, code="tested")


@app.post("/sources/{sid}/{action}")
async def sources_status(request: Request, sid: str, action: str, csrf: str = Form(""), reason: str = Form("")):
    """The head of collections: trust a source (also switches an 'off' source back on, as trusted) or switch it off."""
    if action not in ("trust", "off"):
        raise HTTPException(404)
    user = require_user(request)
    _check(request, user, "src_trust", csrf)
    s = SK.fold_sources(source_events(force=True) or []).get(sid)
    if not s or s["status"] not in (("trial", "off") if action == "trust" else ("trial", "trusted")):
        raise HTTPException(404)
    write_source_event(sid, "SourceTrusted" if action == "trust" else "SourceDisabled", {"reason": reason.strip()[:300] or None, "role": user.get("roles")}, user)
    return _src_back(request, sid, code=("trusted" if action == "trust" else "off"))


@app.get("/sources/allowed-sites.json")
def allowed_sites_json():
    """The allowed-sites list, kept as data: the sites of the search links on trial or trusted. Anonymous on purpose - the gateway reads
    it (cached 60 s) and it names public websites only; 503 when the register cannot be read, so the gateway refuses (fails closed)."""
    events = source_events()
    if events is None:
        return JSONResponse({"sites": [], "error": "register unavailable"}, status_code=503, headers=NO_STORE)
    return JSONResponse({"sites": SK.allowed_sites(SK.fold_sources(events)), "as_of": now_iso(), "by": "workbench " + VERSION.split(" · ")[0]},
                        headers={"Cache-Control": "max-age=30"})


# ----------------------------------------------------------------------------- v5.41.4 BEGIN (21 Oct 2026, unit 48) - the request traces
# Alex, 21 Oct 2026, 07:50: "add traces" (the response-time alert alert-p95-workbench had nothing to read). The shared module's rules
# hold here too: per request the route TEMPLATE FastAPI matched (only the templates registered at start-up), the method, the status
# and the duration - never the path (it carries object references), never the signed-in person. Off without the connection string.
@app.on_event("startup")
def _traces_start() -> None:
    if telemetry is None:
        print("workbench: telemetry off (app_telemetry.py not in the image)", flush=True)
        return
    n = telemetry.register_routes([getattr(r, "path", None) for r in app.routes])
    print(f"workbench: telemetry {telemetry.start('workbench', VERSION.split(' · ')[0])} ({n} route templates)", flush=True)


@app.middleware("http")
async def _traces(request: Request, call_next):
    """Each request timed for the traces. The route is read after the router has matched it; a request no route matched is "(other)"."""
    if telemetry is None:
        return await call_next(request)
    t0 = time.perf_counter()
    try:
        resp = await call_next(request)
    except Exception:
        _trace_request(request, 500, t0)
        raise
    _trace_request(request, resp.status_code, t0)
    return resp


def _trace_request(request: Request, status: int, t0: float) -> None:
    route = request.scope.get("route")
    telemetry.request_route(request.method, getattr(route, "path", None), status, time.perf_counter() - t0)
# ----------------------------------------------------------------------------- v5.41.4 END
