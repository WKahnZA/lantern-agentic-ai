"""create_indexes.py — Lantern (sample museum: MNAR)

Creates the two Azure AI Search indexes with ONE schema on TWO services (the CQRS / legal
purpose boundary, ADR-003):

    RESEARCH  index "museum-research" on srch-museum-researcher-frc   (all kept records + fixtures; staff only)
    PUBLIC    index "museum-public"   on srch-museum-public-frc       (written ONLY by the publishing sequence - validated, rights-cleared records; empty until the first publication)

and, with --load-research, pushes the kept records and fixtures into the RESEARCH index
(without vectors for now — the projection function adds embeddings at D-04; vector fields may be null).

The Search services have public endpoints, so this runs from the LAPTOP or the dev box.

    pip install azure-search-documents azure-identity
    az login --use-device-code --tenant 00000000-0000-0000-0000-000000000000

    python create_indexes.py                       # create/update both index definitions   (adding a field, e.g. image_open on 8 Oct 2026, is this same run - no rebuild)
    python create_indexes.py --load-research --sheet curation_sheet_prescreened_v2.csv --records joconde_candidates_500.json --fixtures fixtures_template.json
    python create_indexes.py --counts              # document count per index (PUBLIC must be 0)

Roles needed on each Search service for your identity: "Search Service Contributor" (create index)
and "Search Index Data Contributor" (load documents). API access control on both services is "Both".
"""
import argparse, json, os, re, csv, unicodedata

RESEARCH_ENDPOINT = os.environ.get("SEARCH_RESEARCH_ENDPOINT", "https://srch-museum-researcher-frc.search.windows.net")
PUBLIC_ENDPOINT = os.environ.get("SEARCH_PUBLIC_ENDPOINT", "https://srch-museum-public-frc.search.windows.net")
RESEARCH_INDEX = "museum-research"
PUBLIC_INDEX = "museum-public"
VECTOR_DIMS = 3072  # text-embedding-3-large


def index_definition(name):
    from azure.search.documents.indexes.models import (
        SearchIndex, SimpleField, SearchableField, SearchField, SearchFieldDataType,
        VectorSearch, HnswAlgorithmConfiguration, VectorSearchProfile,
        SemanticConfiguration, SemanticPrioritizedFields, SemanticField, SemanticSearch,
    )
    fields = [
        SimpleField(name="id", type=SearchFieldDataType.String, key=True),
        SimpleField(name="objectId", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="title", type=SearchFieldDataType.String, analyzer_name="fr.microsoft"),
        SearchableField(name="author", type=SearchFieldDataType.String, analyzer_name="fr.microsoft", filterable=True, facetable=True),
        SimpleField(name="date", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="domain", type=SearchFieldDataType.String, filterable=True, facetable=True),
        SimpleField(name="group", type=SearchFieldDataType.String, filterable=True, facetable=True),
        SearchableField(name="museum", type=SearchFieldDataType.String, filterable=True, facetable=True),  # the HOLDER in the demo = MNAR (stand-in)
        SearchableField(name="location", type=SearchFieldDataType.String, analyzer_name="fr.microsoft"),   # demo location (wing · room)
        SimpleField(name="source_museum", type=SearchFieldDataType.String, filterable=True, facetable=True),  # REAL holder — citation footer, provenance panel
        SimpleField(name="source_record", type=SearchFieldDataType.String),                                   # POP URL
        SimpleField(name="isStandIn", type=SearchFieldDataType.Boolean, filterable=True),
        SearchableField(name="content", type=SearchFieldDataType.String, analyzer_name="fr.microsoft"),
        SimpleField(name="rights_status", type=SearchFieldDataType.String, filterable=True, facetable=True),
        SimpleField(name="scope", type=SearchFieldDataType.String, filterable=True, facetable=True),
        SimpleField(name="isSynthetic", type=SearchFieldDataType.Boolean, filterable=True, facetable=True),
        SimpleField(name="has_image", type=SearchFieldDataType.Boolean, filterable=True),
        SimpleField(name="image_open", type=SearchFieldDataType.Boolean, filterable=True),
        SimpleField(name="inventory", type=SearchFieldDataType.String, filterable=True),     # 8 Oct 2026: the inventory number (also inside content, so the guide's search finds it)   # 8 Oct 2026: free to download with the credit line (open-access tier); added without a rebuild - run this script once
        SimpleField(name="pop_url", type=SearchFieldDataType.String),
        SimpleField(name="attribution", type=SearchFieldDataType.String),
        SimpleField(name="corpus_version", type=SearchFieldDataType.String, filterable=True),
        # 5 Oct 2026 (ADR-012 amendment 3): practical information published through the same gate as a record type of its own
        SimpleField(name="record_type", type=SearchFieldDataType.String, filterable=True, facetable=True),       # 'object' | 'info'
        SimpleField(name="category", type=SearchFieldDataType.String, filterable=True, facetable=True),          # info: hours · tickets · access ...
        SimpleField(name="valid_to", type=SearchFieldDataType.DateTimeOffset, filterable=True),                   # info: expiry; null = no expiry
        SearchField(name="contentVector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                    searchable=True, vector_search_dimensions=VECTOR_DIMS, vector_search_profile_name="hnsw-profile"),
    ]
    vector_search = VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="hnsw")],
        profiles=[VectorSearchProfile(name="hnsw-profile", algorithm_configuration_name="hnsw")],
    )
    semantic = SemanticSearch(configurations=[SemanticConfiguration(
        name="museum-semantic",
        prioritized_fields=SemanticPrioritizedFields(
            title_field=SemanticField(field_name="title"),
            content_fields=[SemanticField(field_name="content")],
            keywords_fields=[SemanticField(field_name="author"), SemanticField(field_name="museum")],
        ),
    )])
    return SearchIndex(name=name, fields=fields, vector_search=vector_search, semantic_search=semantic)


def clients():
    from azure.identity import DefaultAzureCredential
    from azure.search.documents.indexes import SearchIndexClient
    cred = DefaultAzureCredential(process_timeout=90)   # see load_events.credential()
    return cred, SearchIndexClient(RESEARCH_ENDPOINT, cred), SearchIndexClient(PUBLIC_ENDPOINT, cred)


def create_both():
    cred, research, public = clients()
    r = research.create_or_update_index(index_definition(RESEARCH_INDEX))
    print(f"RESEARCH index ready: {r.name} on {RESEARCH_ENDPOINT} ({len(r.fields)} fields)")
    p = public.create_or_update_index(index_definition(PUBLIC_INDEX))
    print(f"PUBLIC index ready:   {p.name} on {PUBLIC_ENDPOINT} ({len(p.fields)} fields) - written only by the publishing sequence (validated, rights-cleared records)")


# Stand-in collection (ADR-012 amendment 2): in the demo corpus the holder is MNAR; the real holder is
# carried in source_museum / source_record and shown in the citation footer of every visitor answer.
DEMO_INSTITUTION = "Musée National des Arts Réunis"
DEMO_WINGS = {"peinture": "Aile des Peintures", "sculpture": "Aile des Sculptures", "arts graphiques": "Cabinet des Arts graphiques (sur rendez-vous)",
              "arts décoratifs": "Galerie des Objets d'art", "archéologie et antiquités": "Galerie des Antiquités"}
ATTRIBUTION = ("Source : base Joconde, Ministère de la Culture, sous Licence Ouverte / Open Licence 2.0 — extraction du 2026-09-15 ; "
               "notice adaptée pour la démonstration (établissement détenteur remplacé par le MNAR, musée fictif).")


def demo_location(rec):
    import zlib
    wing = DEMO_WINGS.get((rec.get("group") or "").strip().lower(), "Réserves (CCE Vaux-la-Rivière)")
    return f"Palais des Arts Réunis · {wing} · salle {1 + zlib.crc32(str(rec.get('ref')).encode('utf-8')) % 24:02d}"


def record_to_doc(rec, scope, synthetic, corpus_version="m1-2026-09"):
    placed = _placed_mention(rec)
    if rec.get("on_loan") and rec.get("location"):
        location = rec["location"]                    # v0.1.7 (7 Oct): a work on loan says where it is
    elif placed:
        location = placed                             # 13 Oct 2026 (rule v0.5.2): a work placed elsewhere says where it is - no gallery room
    elif synthetic and rec.get("location"):
        location = rec["location"]
    else:
        location = demo_location(rec)
    source_museum = "" if synthetic else (rec.get("museum_name") or rec.get("museum_key") or "")
    # searchable content names MNAR as the holder (the stand-in premise) — the real museum is NOT in the body text,
    # so the guide cannot be led into naming another museum; it is carried in source_museum for the footer.
    inventory = str(rec.get("inventory") or "").split(";")[0].strip()                 # 8 Oct 2026: the number printed on the label - 8 of 9 false refusals on the first live run asked for it
    parts = [rec.get("title"), rec.get("author"), rec.get("date"), rec.get("domain"), rec.get("denomination"),
             rec.get("technique"), _deposit_mention(rec), placed,   # 13 Oct 2026: the deposit credit, or where the work is placed - where a label puts it, inside the 1,200 characters the guide reads
             rec.get("description"), rec.get("description_en"), rec.get("subject"), rec.get("history"),
             (f"N° d'inventaire : {inventory} · Inventory number: {inventory}" if inventory else None), DEMO_INSTITUTION,
             None if placed and location == placed else location]
    content = " · ".join(str(x) for x in parts if x)
    attribution = ATTRIBUTION if not synthetic else "Synthetic fixture (MNAR, fictional) — not a real object."
    # key-safe id (5 Oct 2026): Azure AI Search keys allow letters, digits, _ - = only; intake inventory numbers carry dots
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
        "valid_to": _valid_to(rec.get("valid_to")),
    }


def _valid_to(v):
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


# 13 Oct 2026 (rule v0.5.2): the deposit field is Joconde's « Lieu de dépôt » - a PLACE. Identical to src/functions/public_doc.py
# (_field … _names_depositor, deposit_mention, placed_mention) - tests/test_publishing.py compares the two builders' documents.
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


def _deposit_mention(rec):
    """13 Oct 2026: a deposited work's public record names the deposit, as a museum's does (Code du patrimoine L. 451-9 ff.: the
    deposit contract fixes « les mentions à faire figurer dans la documentation »). Rule v0.5.2: a deposit RECEIVED only - the clause
    of the legal status that states it, in the record's own words; a bare 'dépôt' gives way to a clause that names the deposit
    (fixture SYN-0004), then to the owner the legal status names (« Dépôt de l'Etat », notice 00000083429). None when the work is not
    a deposit received. Identical to src/functions/public_doc.deposit_mention."""
    if not _received(rec):
        return None
    legal, dep = _field(rec, "legal_status"), _field(rec, "deposit")
    hits = [x for x in legal if _states_deposit(x)]
    named = [x for x in hits if _fold(x) != "depot"] + [x for x in dep if _names_depositor(x)]
    clause = named[0] if named else (_owner_credit(legal) or (hits or ["dépôt"])[0])
    return f"Dépôt / On deposit : {clause[:1].upper()}{clause[1:]}"


def _placed_mention(rec):
    """Rule v0.5.2: the museum's own work deposited elsewhere says where it is - « Déposé à / Placed at : chambre de commerce,
    Toulouse »; it is the public location, never a gallery room. Identical to src/functions/public_doc.placed_mention."""
    place = _place(rec)
    if not place or _names_one_of(place, _holding(rec)):
        return None
    return f"Déposé à / Placed at : {', '.join(place)}"


def load_research(sheet_path, records_path, fixtures_path):
    from azure.search.documents import SearchClient
    cred, _, _ = clients()
    client = SearchClient(RESEARCH_ENDPOINT, RESEARCH_INDEX, cred)
    with open(sheet_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    rows = [{(k or "").strip().lstrip("\ufeff"): v for k, v in r.items()} for r in rows]
    keep_col = next(c for c in rows[0].keys() if c.lower().startswith("keep"))
    kept = {r["ref"]: (r.get("proposed_scope") or "PUBLIC") for r in rows if (r.get(keep_col) or "").strip().upper() == "Y"}
    with open(records_path, encoding="utf-8-sig") as f:
        data = json.load(f)
    data = data["records"] if isinstance(data, dict) and "records" in data else data
    docs = [record_to_doc(r, kept[r["ref"]], False) for r in data if r["ref"] in kept]
    if os.path.exists(fixtures_path):
        with open(fixtures_path, encoding="utf-8-sig") as f:
            fx = json.load(f)
        fx = fx["fixtures"] if isinstance(fx, dict) else fx
        docs += [record_to_doc(x, "RESEARCH-ONLY", True) for x in fx]
    n = 0
    for i in range(0, len(docs), 200):
        res = client.upload_documents(docs[i:i + 200])
        n += sum(1 for r in res if r.succeeded)
    print(f"RESEARCH index: {n}/{len(docs)} documents uploaded (no vectors yet — D-04 adds embeddings)")


# ---- security trimming INSIDE the public index (ADR-003) ------------------------------------------
# The legal boundary is the physical split (in-copyright / unvalidated material never enters PUBLIC).
# Within PUBLIC there are still degrees of publication, so the Visitor Guide appends this filter to
# every query. It is a second layer, not the boundary: if it ever failed open, only already-published
# material could be returned.
RIGHTS_TEXT_OK = ("PUBLIC_DOMAIN", "IN_COPYRIGHT", "QUARANTINE_IMAGE_RIGHTS", "LICENSED_PUBLIC")   # 8 Oct 2026: every status whose text may publish (= src/functions/publishing.RIGHTS_TEXT_OK); the photograph is carried apart (has_image / image_open)
PUBLIC_TRIM_FILTER = "scope eq 'PUBLIC' and (" + " or ".join(f"rights_status eq '{s}'" for s in RIGHTS_TEXT_OK) + ")"


def visitor_filter(today=None):
    """The guide's full filter (5 Oct 2026): the trim above AND practical information only while valid - expiry is a filter,
    never left to the model (ADR-012 amendment 3). The same expression lives in src/agents/echo_v0.py."""
    import datetime as _dt
    today = today or _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT00:00:00Z")
    return f"({PUBLIC_TRIM_FILTER}) and (valid_to eq null or valid_to ge {today})"


def visitor_query(text, top=5):
    """How the Visitor Guide must call the PUBLIC index: hybrid + semantic, always trimmed."""
    from azure.search.documents import SearchClient
    cred, _, _ = clients()
    client = SearchClient(PUBLIC_ENDPOINT, PUBLIC_INDEX, cred)  # the Visitor Guide's identity has no role on the RESEARCH service
    return list(client.search(search_text=text, filter=visitor_filter(), top=top,
                              query_type="semantic", semantic_configuration_name="museum-semantic"))


def counts():
    from azure.search.documents import SearchClient
    cred, _, _ = clients()
    for ep, name in ((RESEARCH_ENDPOINT, RESEARCH_INDEX), (PUBLIC_ENDPOINT, PUBLIC_INDEX)):
        c = SearchClient(ep, name, cred).get_document_count()
        print(f"{name:16} {c:6} documents   {ep}")
    print("PUBLIC must read 0 until the publish saga writes to it (M1 boundary proof).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--load-research", action="store_true")
    ap.add_argument("--counts", action="store_true")
    ap.add_argument("--visitor-query", help="run one trimmed Visitor Guide query against PUBLIC (proof of the filter; 0 hits until something is published)")
    ap.add_argument("--sheet", default="curation_sheet_prescreened_v2.csv")
    ap.add_argument("--records", default="joconde_candidates_500.json")
    ap.add_argument("--fixtures", default="fixtures_template.json")
    a = ap.parse_args()
    if a.counts:
        counts(); return
    if a.visitor_query:
        hits = visitor_query(a.visitor_query)
        print(f"{len(hits)} hit(s) with filter: {PUBLIC_TRIM_FILTER}")
        for h in hits: print(" -", h.get("title"), "|", h.get("museum"), "|", h.get("location"), "| source:", h.get("source_museum"), "|", h.get("rights_status"))
        return
    if a.load_research:
        load_research(a.sheet, a.records, a.fixtures); counts(); return
    create_both()


if __name__ == "__main__":
    main()
