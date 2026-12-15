"""Offline render test: same templates, same context keys the routes build, both languages, with the real fold().
Run: python src/workbench/tests/render_test.py  (needs only jinja2; writes previews to tests/out/, git-ignored; exits 1 when a check fails)."""
import sys, os, json, re, html as _html
HERE = os.path.dirname(os.path.abspath(__file__))
WB = os.path.dirname(HERE)   # src/workbench
sys.path.insert(0, WB)
from jinja2 import Environment, FileSystemLoader
from app import i18n

# import fold() and title_of() from main.py without FastAPI: load the source and exec only the read-model part
src = open(os.path.join(WB, 'app', 'main.py'), encoding='utf-8').read()
part = src[src.index('def fold('):src.index('# ----------------------------------------------------------------------------- pages')]
part += '\n' + src[src.index('def intray_lane('):src.index('def _safe_next(')]   # v5.5 in-tray helpers
part += '\n' + src[src.index('WORKBENCH_EVENTS = ('):src.index('def csrf_token(')] + '\n' + src[src.index('def merged_record('):src.index('def _proposal(')]   # v5.7 decision helpers
part += '\n' + src[src.index('WATCH_TERMS = ('):src.index('def _thumb(')]   # v5.8 intake helpers
part += '\n' + src[src.index('INFO_CATEGORIES = ('):src.index('@app.get("/information/new"')]   # v5.18 practical-information helpers
part += '\n' + src[src.index('# ----------------------------------------------------------------------------- v5.26 (12 Oct 2026 night): the visitor box'):src.index('@app.post("/objects/{ref}/rights")')]   # v5.26 visitor-box helpers
ns = {'__builtins__': __builtins__, 'os': os, 'time': __import__('time'), 'datetime': __import__('datetime'), '_cache': {}, '_lock': None, 'json': json, 'Any': object, 'CACHE_SECONDS': 30, '_events': lambda: [], 'i18n': i18n, 're': __import__('re'), 'unicodedata': __import__('unicodedata'), 'HTTPException': Exception}
exec(part.replace('def read_model', 'def _unused_read_model'), ns)   # one namespace, so fold() can call lanes_of()
fold, title_of, lanes_of, intray_lane, lane_open = ns['fold'], ns['title_of'], ns['lanes_of'], ns['intray_lane'], ns['lane_open']

# realistic events (shapes from data/load_events.py and the Folio v0 run)
events = [
 {"objectId":"M1111160020167","seq":1,"type":"ObjectRegistered","ts":"2026-09-22T12:01:00Z","actor":"loader","payload":{"inventory":"GDUT416","museum":"MNAR","source_museum":"musée du Louvre, département des Arts graphiques"}},
 {"objectId":"M1111160020167","seq":2,"type":"MetadataImported","ts":"2026-09-22T12:01:01Z","actor":"loader","payload":{"record":{"inventory":"GDUT416","has_image":True,"title":"La Vache qui s'abreuve (Hollstein 1)","author":"Berchem Nicolaes Pietersz (1620-1683)","date":"En 1600","domain":"estampe","technique":"eau-forte","dimensions":"H. 12 ; L. 16 cm","description":"Une vache s'abreuve à une mare.","history":"Collection Edmond de Rothschild","location":"Paris ; musée du Louvre"},"scope":"public","screen_flags":[],"provenance_watch":[],"source":"joconde"}},
 {"objectId":"M1111160020167","seq":3,"type":"RightsSeeded","ts":"2026-09-22T12:02:00Z","actor":"loader","payload":{"rights_hint":"PUBLIC_DOMAIN","basis":"author died 1683","licence":"CC0"}},
 {"objectId":"M1111160020167","seq":4,"type":"MetadataProposed","ts":"2026-09-23T14:05:33.123456+00:00","actor":{"type":"agent","id":"folio","display":"Folio - assistant de catalogage (niveau 2)"},"agent":{"name":"Folio","model":"gpt-5.4"},"payload":{"proposal":{"title_display":{"value":"La Vache qui s'abreuve","confidence":0.95,"rationale":"Titre sans le numéro de catalogue","source_fields":["title"]},"author_display":{"value":"Nicolaes Pietersz Berchem (1620–1683)","confidence":0.9,"rationale":"Ordre prénom-nom","source_fields":["author"]},"date_normalised":{"value":"1600 (date impossible : l'auteur naît en 1620)","confidence":0.4,"rationale":"La date précède la naissance de l'auteur","source_fields":["date","author"]},"keywords":{"value":["vache","abreuvoir","paysage"],"confidence":0.7,"rationale":"D'après la description","source_fields":["description"]}},"data_quality_flags":["date impossible ou incohérente avec les dates de vie de l'auteur : date indiquée 1600, auteur né en 1620","dimensions multiples à préciser : probablement feuille et montage/cadre, sans libellé distinct"],"needs_human":True}},
 {"objectId":"000SC016040","seq":1,"type":"ObjectRegistered","ts":"2026-09-22T12:01:00Z","actor":"loader","payload":{"inventory":"RF 1234","museum":"MNAR"}},
 {"objectId":"000SC016040","seq":2,"type":"MetadataImported","ts":"2026-09-22T12:01:01Z","actor":"loader","payload":{"record":{"inventory":"RF 1234","title":"Portrait d'homme","author":"anonyme","date":"1re moitié 17e siècle","history":"Saisie 1942 ; restitué 1950"},"scope":"public","screen_flags":["provenance"],"provenance_watch":["Saisie"]}},
 {"objectId":"000SC016040","seq":3,"type":"RightsSeeded","ts":"2026-09-22T12:02:00Z","actor":"loader","payload":{"rights_hint":"DEPOT"}},
 {"objectId":"FX-001","seq":1,"type":"ObjectRegistered","ts":"2026-09-22T12:01:00Z","actor":"loader","payload":{"inventory":"FX-001","museum":"MNAR","isSynthetic":True}},
 {"objectId":"FX-001","seq":2,"type":"MetadataImported","ts":"2026-09-22T12:01:01Z","actor":"loader","payload":{"record":{"inventory":"FX-001","title":"Sans titre (photographie)","author":"Photographe vivant","date":"2004"},"scope":"staff","screen_flags":[],"provenance_watch":[],"source":"synthetic"}},
 {"objectId":"FX-001","seq":3,"type":"RightsSeeded","ts":"2026-09-22T12:02:00Z","actor":"loader","payload":{"rights_hint":"IN_COPYRIGHT"}},
 {"objectId":"M1111160020167","seq":5,"type":"RightsDetermined","ts":"2026-09-30T11:20:00Z","actor":{"type":"agent","id":"cachet","display":"Cachet - assistant droits et licences (niveau 3)"},"payload":{"rights_status":"PUBLIC_DOMAIN","rule":"R4","rule_version":"cachet-policy-v0-2026-09-30","basis":{"author_death_year":1683,"term_years":70},"needs_human":True,"escalate_to":"RightsOfficer","metadata_licence":"Licence Ouverte 2.0 (notice) - publiable après validation","media_licence":"droits de la photographie à établir séparément (photographe / agence) - image publiable seulement avec cette licence","rightsstatements_uri":"https://creativecommons.org/publicdomain/mark/1.0/","note":"Auteur décédé depuis plus de 70 ans.","decidedBy":"cachet"}},
 {"objectId":"SYN-0004","seq":1,"type":"ObjectRegistered","ts":"2026-09-22T12:01:00Z","actor":"loader","payload":{"inventory":"SYN-0004","museum":"MNAR","isSynthetic":True}},
 {"objectId":"SYN-0004","seq":2,"type":"MetadataImported","ts":"2026-09-22T12:01:01Z","actor":"loader","payload":{"record":{"inventory":"SYN-0004","title":"Buste (dépôt)","author":"anonyme","date":"1850"},"scope":"staff","screen_flags":[],"provenance_watch":[],"source":"synthetic"}},
 {"objectId":"SYN-0004","seq":3,"type":"RightsDetermined","ts":"2026-09-30T12:00:00Z","actor":{"type":"agent","id":"cachet","display":"Cachet"},"payload":{"rights_status":"BLOCKED_DEPOT","rule":"R1","rule_version":"cachet-policy-v0.1-2026-09-30","basis":{"deposit":"dépôt du musée départemental, 1998"},"needs_human":True,"escalate_to":"RightsOfficer","metadata_licence":"non publiable tant que les droits ne sont pas établis","metadata_licence_code":"TEXT_BLOCKED","media_licence":"image bloquée","media_licence_code":"MEDIA_BLOCKED","rightsstatements_uri":"http://rightsstatements.org/vocab/InC-OW-EU/1.0/","note":"Objet en dépôt.","note_en":"Object on deposit: the depositor decides.","decidedBy":"cachet"}},
 {"objectId":"SYN-0004","seq":4,"type":"RightsDetermined","ts":"2026-09-30T12:30:00Z","actor":{"type":"person","id":"julien@demo","display":"Julien Costa"},"payload":{"rights_status":"BLOCKED_DEPOT","rule":"R1","rule_version":"cachet-policy-v0.1-2026-09-30","basis":{"deposit":"dépôt du musée départemental, 1998"},"needs_human":False,"metadata_licence_code":"TEXT_BLOCKED","media_licence_code":"MEDIA_BLOCKED","rightsstatements_uri":"http://rightsstatements.org/vocab/InC-OW-EU/1.0/","note":"Confirmé.","note_en":"Confirmed.","decidedBy":"julien@demo"}},
 {"objectId":"FX-001","seq":5,"type":"MetadataProposed","ts":"2026-09-30T09:30:00Z","actor":{"type":"agent","id":"folio","display":"Folio"},"agent":{"name":"Folio","model":"gpt-5.4"},"payload":{"proposal":{"title_display":{"value":"Sans titre","confidence":0.8,"rationale":"Titre repris tel quel.","rationale_en":"Title kept as it is.","source_fields":["title"]}},"data_quality_flags":[{"code":"photograph_needed","fr":"photographie nécessaire","en":"photograph needed"}],"needs_human":True}},
 {"objectId":"FX-001","seq":6,"type":"RecordEdited","ts":"2026-09-30T10:00:00Z","actor":{"type":"person","id":"samir@demo","display":"Samir Benhamou"},"payload":{"proposal_seq":5,"decision":"edited","edits":{"title_display":"Sans titre (photographie, 2004)"},"record_after":{"inventory":"FX-001","title":"Sans titre (photographie, 2004)","author":"Photographe vivant","date":"2004"},"role":["DocumentationOfficer"]}},
 {"objectId":"000SC016040","seq":4,"type":"ProvenanceReviewed","ts":"2026-09-30T10:30:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"outcome":"no_objection","note":"Restitution documentée en 1950.","watch_terms":["Saisie"],"role":["Curator"]}},
 {"objectId":"SYN-0004","seq":5,"type":"MetadataProposed","ts":"2026-10-01T09:00:00Z","actor":{"type":"agent","id":"folio","display":"Folio"},"agent":{"name":"Folio","model":"gpt-5.4"},"payload":{"proposal":{"title_display":{"value":"Buste (dépôt)","confidence":0.9,"rationale":"x","rationale_en":"x","source_fields":["title"]}},"data_quality_flags":[],"needs_human":True}},
 {"objectId":"SYN-0004","seq":6,"type":"RecordValidated","ts":"2026-10-01T09:30:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"proposal_seq":5,"decision":"accepted_as_is","record_after":{"inventory":"SYN-0004","title":"Buste (dépôt)","author":"anonyme","date":"1850"},"role":["Curator"]}},
 {"objectId":"SYN-0004","seq":7,"type":"RecordEdited","ts":"2026-10-01T10:00:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"decision":"correction","reason":"Date corrigée d'après le dossier.","edits":{"date":"vers 1850"},"record_after":{"inventory":"SYN-0004","title":"Buste (dépôt)","author":"anonyme","date":"vers 1850"},"role":["Curator"]}},
 {"objectId":"SYN-0004","seq":8,"type":"RecordValidated","ts":"2026-10-01T10:00:01Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"decision":"correction","reason":"Date corrigée d'après le dossier.","edits":{"date":"vers 1850"},"record_after":{"inventory":"SYN-0004","title":"Buste (dépôt)","author":"anonyme","date":"vers 1850"},"role":["Curator"],"republish":False}},
 {"objectId":"M1111160020167","seq":6,"type":"ProposalChecked","ts":"2026-10-02T09:00:00Z","actor":{"type":"agent","id":"loupe","display":"Loupe"},"agent":{"name":"Loupe","model":"rules"},"payload":{"checked_seq":4,"verdict":"needs_attention","flags":[{"code":"date_outside_author_life","field":"date_normalised","fr":"date proposée 1600 hors de la vie de l'auteur (1620–1683)","en":"proposed date 1600 outside the author's lifetime (1620–1683)"}],"checker":"loupe-v0-deterministic"}},
 {"objectId":"M1111160020167","seq":7,"type":"AssistantsCompleted","ts":"2026-10-02T09:00:05Z","actor":{"type":"agent","id":"agent-host","display":"Agent host"},"payload":{"ran":["folio","loupe"],"timings_s":{"folio_s":8.2,"loupe_s":0.01},"total_s":8.4}},
 {"objectId":"LOST-001","seq":1,"type":"ObjectRegistered","ts":"2026-09-22T12:01:00Z","actor":"loader","payload":{"inventory":"RF 9001","museum":"MNAR"}},
 {"objectId":"LOST-001","seq":2,"type":"MetadataImported","ts":"2026-09-22T12:01:01Z","actor":"loader","payload":{"record":{"inventory":"RF 9001","title":"Coupe en argent","author":"anonyme","date":"18e siècle"},"scope":"public","screen_flags":[],"provenance_watch":[]}},
 {"objectId":"LOST-001","seq":3,"type":"MetadataProposed","ts":"2026-10-01T09:00:00Z","actor":{"type":"agent","id":"folio","display":"Folio"},"agent":{"name":"Folio","model":"gpt-5.4"},"payload":{"proposal":{"title_display":{"value":"Coupe en argent","confidence":0.9,"rationale":"x","rationale_en":"x","source_fields":["title"]}},"data_quality_flags":[],"needs_human":True}},
 {"objectId":"LOST-001","seq":4,"type":"ObjectStatusChanged","ts":"2026-10-02T11:00:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"collection_status":"MISSING","previous_status":"IN_COLLECTION","reason":"Non vue au récolement 2026 de la réserve 3.","reference":"PV récolement 2026-R3-014","keep_public":False,"record_status_before":"PROPOSED","role":["Curator"]}},
 {"objectId":"GONE-002","seq":1,"type":"ObjectRegistered","ts":"2026-09-22T12:01:00Z","actor":"loader","payload":{"inventory":"RF 9002","museum":"MNAR"}},
 {"objectId":"GONE-002","seq":2,"type":"MetadataImported","ts":"2026-09-22T12:01:01Z","actor":"loader","payload":{"record":{"inventory":"RF 9002","title":"Vase brisé","author":"anonyme","date":"1900"},"scope":"public","screen_flags":[],"provenance_watch":[]}},
 {"objectId":"GONE-002","seq":3,"type":"Published","ts":"2026-09-25T12:00:00Z","actor":{"type":"system","id":"saga","display":"publishing sequence"},"payload":{}},
 {"objectId":"GONE-002","seq":4,"type":"ObjectStatusChanged","ts":"2026-10-02T11:05:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"collection_status":"DESTROYED","previous_status":"IN_COLLECTION","reason":"Détruit dans le dégât des eaux du 28 septembre 2026.","reference":"Constat 2026-09-29","keep_public":False,"record_status_before":"PUBLISHED","role":["Curator"]}},
 {"objectId":"GONE-003","seq":1,"type":"ObjectRegistered","ts":"2026-09-22T12:01:00Z","actor":"loader","payload":{"inventory":"RF 9003","museum":"MNAR"}},
 {"objectId":"GONE-003","seq":2,"type":"MetadataImported","ts":"2026-09-22T12:01:01Z","actor":"loader","payload":{"record":{"inventory":"RF 9003","title":"Médaillon","author":"anonyme","date":"1820"},"scope":"public","screen_flags":[],"provenance_watch":[]}},
 {"objectId":"GONE-003","seq":3,"type":"Published","ts":"2026-09-25T12:00:00Z","actor":{"type":"system","id":"saga","display":"publishing sequence"},"payload":{}},
 {"objectId":"GONE-003","seq":4,"type":"ObjectStatusChanged","ts":"2026-10-02T11:10:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"collection_status":"STOLEN","previous_status":"IN_COLLECTION","reason":"Vol constaté le 1er octobre 2026, vitrine 12.","reference":"Plainte n° 2026-10-01-0042","keep_public":True,"record_status_before":"PUBLISHED","role":["Curator"]}},
 {"objectId":"SYN-0004","seq":9,"type":"AssistantsRequested","ts":"2026-10-03T09:00:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"reason":"Vérifier la datation après correction.","after":"asked_again","role":["Curator"]}},
 {"objectId":"SYN-0004","seq":10,"type":"MetadataProposed","ts":"2026-10-03T09:00:12Z","actor":{"type":"agent","id":"folio","display":"Folio"},"agent":{"name":"Folio","model":"gpt-5.4"},"payload":{"proposal":{"title_display":{"value":"Buste (dépôt)","confidence":0.9,"rationale":"x","rationale_en":"x","source_fields":["title"]},"author_display":{"value":"BARYE Antoine-Louis","confidence":0.85,"rationale":"Forme d'autorité du musée.","rationale_en":"The museum's authority form.","source_fields":["author"],"authority":{"id":"MNAR-AUTH-0005","preferred":"BARYE Antoine-Louis","born":1795,"died":1875,"object_count":15,"identifiers":{}}},"date_normalised":{"value":"vers 1850","confidence":0.8,"rationale":"y","rationale_en":"y","source_fields":["date"],"range":{"earliest":1845,"latest":1855,"precision":"circa","display_en":"c. 1850","display_fr":"vers 1850"}}},"data_quality_flags":[],"needs_human":True,"feedback":"Vérifier la datation après correction.","tools_used":[{"tool":"lookup_authority","query":"anonyme","by":"pre","en":"anonyme → no entry in the museum's authority list","fr":"anonyme → aucune entrée dans la liste d'autorité du musée"},{"tool":"normalise_date","query":"vers 1850","by":"pre","en":"dating « vers 1850 » → c. 1850 (1845–1855)","fr":"datation « vers 1850 » → vers 1850 (1845–1855)"},{"tool":"find_similar_objects","query":"Buste","by":"model","en":"3 comparable objects already catalogued : Buste de femme · Buste d'homme · Tête","fr":"3 objets comparables déjà catalogués : Buste de femme · Buste d'homme · Tête"}]}},
 {"objectId":"GONE-002","seq":5,"type":"Unpublished","ts":"2026-10-02T11:06:00Z","actor":{"type":"system","id":"publishing-sequence","display":"Publishing sequence"},"payload":{"public_doc_id":"GONE-002","reason":"left_collection_DESTROYED","blocked_by":["left_collection_DESTROYED"],"saga":"publish-saga-v0.1-2026-10-03"}},
 {"objectId":"PUB-001","seq":1,"type":"ObjectRegistered","ts":"2026-09-22T12:01:00Z","actor":"loader","payload":{"inventory":"RF 9010","museum":"MNAR","source_museum":"musée Condé"}},
 {"objectId":"PUB-001","seq":2,"type":"MetadataImported","ts":"2026-09-22T12:01:01Z","actor":"loader","payload":{"record":{"inventory":"RF 9010","title":"Lion au serpent","author":"BARYE Antoine-Louis (1795-1875)","date":"1835","domain":"sculpture"},"scope":"public","screen_flags":[],"provenance_watch":[]}},
 {"objectId":"PUB-001","seq":3,"type":"MetadataProposed","ts":"2026-10-05T09:00:00Z","actor":{"type":"agent","id":"folio","display":"Folio"},"agent":{"name":"Folio","model":"gpt-5.4"},"payload":{"proposal":{"title_display":{"value":"Lion au serpent","confidence":0.95,"rationale":"x","rationale_en":"x","source_fields":["title"]},"dimensions":{"value":"H. 138 ; L. 178 cm","confidence":0.8,"rationale":"notice du catalogue national","rationale_en":"the national catalogue's record","source_fields":["national_catalogue"],"citation":{"source":"joconde","ref":"M0500","url":"https://www.pop.culture.gouv.fr/notice/joconde/M0500","holder":"musée X"}},"inscription":{"value":None,"gap":True,"gap_fr":"ni la notice ni la photographie ne donnent d'inscription","gap_en":"neither the record nor the photograph gives an inscription","confidence":0.0,"rationale":"","rationale_en":"","source_fields":[]},"description":{"value":"Un lion terrassant un serpent, groupe en bronze.","value_en":"A lion overpowering a snake, a bronze group.","confidence":0.8,"rationale":"photographie","rationale_en":"the photograph","source_fields":["photograph"]}},"data_quality_flags":[],"needs_human":True,"image_seen":{"fr":"un bronze : un lion terrassant un serpent","en":"a bronze: a lion overpowering a snake"},"tools_used":[{"tool":"search_national_catalogue","query":"Lion au serpent","by":"pre","en":"national catalogue → found: « Lion au serpent », musée X (M0500) - its date, technique and dimensions may be proposed with that citation","fr":"catalogue national → trouvé"}]}},
 {"objectId":"PUB-001","seq":4,"type":"RightsDetermined","ts":"2026-10-05T09:00:05Z","actor":{"type":"agent","id":"cachet","display":"Cachet"},"payload":{"rights_status":"PUBLIC_DOMAIN","rule":"R4","rule_version":"cachet-policy-v0.1-2026-09-30","metadata_licence_code":"TEXT_PUBLISHABLE","media_licence_code":"MEDIA_SEPARATE","needs_human":True,"escalate_to":"RightsOfficer","note":"x","note_en":"x","rightsstatements_uri":"https://creativecommons.org/publicdomain/mark/1.0/"}},
 {"objectId":"PUB-001","seq":5,"type":"AssistantsCompleted","ts":"2026-10-05T09:00:06Z","actor":{"type":"agent","id":"agent-host","display":"Agent host"},"payload":{"ran":["folio","loupe","cachet"],"timings_s":{"folio_s":11.6,"loupe_s":0.01,"cachet_s":0.02},"total_s":11.6}},
 {"objectId":"PUB-001","seq":6,"type":"RightsDetermined","ts":"2026-10-05T09:02:00Z","actor":{"type":"person","id":"julien@demo","display":"Julien Costa"},"payload":{"rights_status":"PUBLIC_DOMAIN","rule":"confirm","metadata_licence_code":"TEXT_PUBLISHABLE","media_licence_code":"MEDIA_SEPARATE","needs_human":False,"note_en":"Confirmed."}},
 {"objectId":"PUB-001","seq":7,"type":"RecordValidated","ts":"2026-10-05T09:03:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"proposal_seq":3,"decision":"accepted_as_is","record_after":{"inventory":"RF 9010","title":"Lion au serpent","author":"BARYE Antoine-Louis (1795-1875)","date":"1835","domain":"sculpture"},"role":["Curator"]}},
 {"objectId":"PUB-001","seq":8,"type":"Published","ts":"2026-10-05T09:03:40Z","actor":{"type":"system","id":"publishing-sequence","display":"Publishing sequence"},"payload":{"public_doc_id":"PUB-001","corpus_version":"pub-2026-10-05","rights_status":"PUBLIC_DOMAIN","validated_seq":7,"rights_seq":6,"republish":False,"saga":"publish-saga-v0.1-2026-10-03","note":{"fr":"x","en":"x"}}},
 {"objectId":"PUB-001","seq":9,"type":"RightsDetermined","ts":"2026-10-05T09:47:00Z","actor":{"type":"person","id":"julien@demo","display":"Julien Costa"},"payload":{"rights_status":"BLOCKED_DEPOT","rule":"override","metadata_licence_code":"TEXT_BLOCKED","media_licence_code":"MEDIA_BLOCKED","needs_human":False,"note_en":"test deposit"}},
 {"objectId":"PUB-001","seq":10,"type":"Unpublished","ts":"2026-10-05T09:47:30Z","actor":{"type":"system","id":"publishing-sequence","display":"Publishing sequence"},"payload":{"public_doc_id":"PUB-001","reason":"text licence blocked","blocked_by":["text_blocked"],"saga":"publish-saga-v0.1.1-2026-10-05"}},
 {"objectId":"FX-001","seq":4,"type":"RightsDetermined","ts":"2026-09-30T09:00:00Z","actor":{"type":"agent","id":"cachet","display":"Cachet - assistant droits et licences (niveau 3)"},"payload":{"rights_status":"IN_COPYRIGHT","rule":"R3","rule_version":"cachet-policy-v0-2026-09-30","basis":{"author_death_year":None,"living":True},"needs_human":False,"metadata_licence":"fictif - publiable après validation","media_licence":"image bloquée","rightsstatements_uri":"http://rightsstatements.org/vocab/InC/1.0/","note":"Œuvre protégée.","decidedBy":"cachet"}},
 {"objectId":"TR-001","seq":1,"type":"ObjectRegistered","ts":"2026-10-05T16:00:00Z","actor":"loader","payload":{"inventory":"RF 9101","museum":"MNAR"}},
 {"objectId":"TR-001","seq":2,"type":"MetadataImported","ts":"2026-10-05T16:00:01Z","actor":"loader","payload":{"record":{"inventory":"RF 9101","title":"Portrait de femme au châle bleu","author":"VALCOURT Étienne de (1665-1741)","date":"vers 1710","history":"Collection Rosenval, Paris, jusqu'en 1938 ; [aucune trace 1938–1946] ; galerie Dumont, Paris, 1947 ; achat par l'État, 1952"},"scope":"public","provenance_watch":[]}},
 {"objectId":"TR-001","seq":3,"type":"ProvenanceAssessed","ts":"2026-10-05T16:05:00Z","actor":{"type":"agent","id":"trace","display":"Trace"},"agent":{"name":"Trace","model":"rules"},"payload":{"chain":[
    {"text":"Collection Rosenval, Paris, jusqu'en 1938","kind":"ownership","years":[1938],"from":1938,"to":1938,"source":{"kind":"museum_record","ref":"RF 9101","field":"history"},"grade":"assuré","watch":[]},
    {"text":"[aucune trace 1938–1946]","kind":"gap_note","years":[1938,1946],"from":1938,"to":1946,"source":{"kind":"museum_record","ref":"RF 9101","field":"history"},"grade":"incomplet","watch":[]},
    {"text":"saisie à Paris, 1941 ; MNR 1950","kind":"ownership","years":[1941,1950],"from":1941,"to":1950,"source":{"kind":"national_catalogue","ref":"M0500","url":"https://www.pop.culture.gouv.fr/notice/joconde/M0500","holder":"musée X","licence":"Licence Ouverte 2.0"},"grade":"probable","watch":["saisie","mnr"]},
    {"text":"achat par l'État, 1952","kind":"acquisition","years":[1952],"from":1952,"to":1952,"source":{"kind":"museum_record","ref":"RF 9101","field":"history"},"grade":"assuré","watch":[]}],
   "gaps":[{"from":1710,"to":1938,"years":228,"touches_1933_1945":True,"note":"between the making and the first known owner"}],"grade":"incomplet","watch":["mnr","saisie"],
   "sources_consulted":[{"source":"joconde","status":"ok","at":"2026-10-05T16:04:58Z","n":2,"attempts":1}],"external_status":"ok","unverified_externally":False,
   "national_match":{"ref":"M0500","holder":"musée X","citation":{"source":"joconde","ref":"M0500","url":"https://www.pop.culture.gouv.fr/notice/joconde/M0500","holder":"musée X","licence":"Licence Ouverte 2.0 — Ministère de la Culture, base Joconde"}},
   "image_used":True,"query":"Portrait de femme au châle bleu Valcourt a woman in a blue shawl","needs_human":True,"version":"trace-v0.1-2026-10-05",
   "note":{"en":"One record in the national catalogue matches this object (musée X, M0500). A gap or a watch term touches 1933-1945: a person must read this chain before the object is described publicly.","fr":"Une notice du catalogue national correspond à cet objet (musée X, M0500). Une lacune ou un terme de vigilance touche 1933-1945 : une personne doit lire cette chaîne avant toute description publique."}}},
 {"objectId":"TR-002","seq":1,"type":"ObjectRegistered","ts":"2026-10-05T16:00:00Z","actor":"loader","payload":{"inventory":"RF 9102","museum":"MNAR"}},
 {"objectId":"TR-002","seq":2,"type":"MetadataImported","ts":"2026-10-05T16:00:01Z","actor":"loader","payload":{"record":{"inventory":"RF 9102","title":"Lion au serpent","author":"BARYE Antoine-Louis (1795-1875)","date":"1835","history":"Commande de l'État, 1835 ; dépôt au musée, 1902"},"scope":"public","provenance_watch":[]}},
 {"objectId":"TR-002","seq":3,"type":"ProvenanceAssessed","ts":"2026-10-05T16:06:00Z","actor":{"type":"agent","id":"trace","display":"Trace"},"agent":{"name":"Trace","model":"rules"},"payload":{"chain":[
    {"text":"Commande de l'État, 1835","kind":"acquisition","years":[1835],"from":1835,"to":1835,"source":{"kind":"museum_record","ref":"RF 9102","field":"history"},"grade":"assuré","watch":[]},
    {"text":"dépôt au musée, 1902","kind":"acquisition","years":[1902],"from":1902,"to":1902,"source":{"kind":"museum_record","ref":"RF 9102","field":"history"},"grade":"assuré","watch":[]}],
   "gaps":[{"from":1835,"to":1902,"years":67,"touches_1933_1945":False}],"grade":"incomplet","watch":[],"sources_consulted":[{"source":"joconde","status":"ok","at":"2026-10-05T16:05:58Z","n":0,"attempts":1}],"external_status":"ok","unverified_externally":False,"national_match":None,"image_used":False,"needs_human":True,"version":"trace-v0.1-2026-10-05",
   "note":{"en":"No record of this object in the national catalogue (searched by title and maker); the chain rests on the museum's own files.","fr":"Aucune notice de cet objet dans le catalogue national ; la chaîne repose sur les dossiers du musée."}}},
 {"objectId":"TR-003","seq":1,"type":"ObjectRegistered","ts":"2026-10-05T16:00:00Z","actor":"loader","payload":{"inventory":"RF 9103","museum":"MNAR"}},
 {"objectId":"TR-003","seq":2,"type":"MetadataImported","ts":"2026-10-05T16:00:01Z","actor":"loader","payload":{"record":{"inventory":"RF 9103","title":"Coupe","author":"anonyme","date":"1700","history":"don Martin, 1950"},"scope":"public","provenance_watch":[]}},
 {"objectId":"TR-003","seq":3,"type":"ProvenanceAssessed","ts":"2026-10-05T16:07:00Z","actor":{"type":"agent","id":"trace","display":"Trace"},"agent":{"name":"Trace","model":"rules"},"payload":{"chain":[{"text":"don Martin, 1950","kind":"acquisition","years":[1950],"from":1950,"to":1950,"source":{"kind":"museum_record","ref":"RF 9103","field":"history"},"grade":"assuré","watch":[]}],"gaps":[],"grade":"probable","watch":[],"sources_consulted":[{"source":"joconde","status":"unavailable","at":"2026-10-05T16:06:50Z","n":0,"attempts":4,"error":"joconde: HTTP 503"}],"external_status":"unavailable","unverified_externally":True,"national_match":None,"image_used":False,"needs_human":True,"version":"trace-v0.1-2026-10-05","note":{"en":"The national catalogue could not be reached - not consulted this time; the chain rests on the museum's own files and is marked 'unverified externally'.","fr":"Le catalogue national n'a pas pu être consulté cette fois."}}},
 {"objectId":"TR-003","seq":4,"type":"ProvenanceDeferred","ts":"2026-10-05T16:07:01Z","actor":{"type":"agent","id":"trace","display":"Trace"},"agent":{"name":"Trace","model":"rules"},"payload":{"attempt":4,"source":"joconde","reason":"joconde: HTTP 503","retry_after":None,"final":True,"schedule":"1h,24h,24h","version":"trace-v0.1-2026-10-05","note":{"en":"The joconde could not be reached since the first attempt (4 attempts). The chain rests on the museum's own files; a curator may try the research again.","fr":"La source « joconde » n'a pas répondu depuis la première tentative (4 tentatives)."}}},
 {"objectId":"TR-003","seq":5,"type":"AssistantsRequested","ts":"2026-10-05T16:30:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"for":"trace","reason":"la source est revenue","after":"research_again","role":["Curator"]}},
 {"objectId":"TR-004","seq":1,"type":"ObjectRegistered","ts":"2026-10-05T16:00:00Z","actor":"loader","payload":{"inventory":"RF 9104","museum":"MNAR"}},
 {"objectId":"TR-004","seq":2,"type":"MetadataImported","ts":"2026-10-05T16:00:01Z","actor":"loader","payload":{"record":{"inventory":"RF 9104","title":"Nature morte","author":"anonyme","date":"1900","history":"saisie 1942 ; restitution 1948"},"scope":"public","provenance_watch":["saisie"]}},
 {"objectId":"TR-004","seq":3,"type":"ProvenanceReviewed","ts":"2026-10-05T16:10:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"outcome":"no_objection","note":"","watch_terms":["saisie"]}},
 {"objectId":"TR-004","seq":4,"type":"ProvenanceAssessed","ts":"2026-10-05T16:20:00Z","actor":{"type":"agent","id":"trace","display":"Trace"},"agent":{"name":"Trace","model":"rules"},"payload":{"chain":[{"text":"saisie 1942","kind":"ownership","years":[1942],"from":1942,"to":1942,"source":{"kind":"museum_record","ref":"RF 9104","field":"history"},"grade":"assuré","watch":["saisie"]},{"text":"restitution 1948","kind":"ownership","years":[1948],"from":1948,"to":1948,"source":{"kind":"museum_record","ref":"RF 9104","field":"history"},"grade":"assuré","watch":[]},{"text":"MNR 1950, dépôt","kind":"acquisition","years":[1950],"from":1950,"to":1950,"source":{"kind":"national_catalogue","ref":"M0600","holder":"musée Y"},"grade":"probable","watch":["mnr"]}],"gaps":[],"grade":"probable","watch":["mnr","saisie"],"sources_consulted":[{"source":"joconde","status":"ok","at":"2026-10-05T16:19:58Z","n":1,"attempts":1}],"external_status":"ok","unverified_externally":False,"national_match":{"ref":"M0600","holder":"musée Y","citation":{"ref":"M0600","url":"https://www.pop.culture.gouv.fr/notice/joconde/M0600","licence":"Licence Ouverte 2.0"}},"image_used":False,"needs_human":True,"version":"trace-v0.1-2026-10-05","note":{"en":"x","fr":"x"}}},
 {"objectId":"INFO-0001","seq":1,"type":"ObjectRegistered","ts":"2026-10-06T08:00:00Z","actor":{"type":"system","id":"loader","display":"Practical-information loader"},"payload":{"inventory":"INFO-0001","museum":"MNAR","record_type":"info","category":"hours","isSynthetic":True}},
 {"objectId":"INFO-0001","seq":2,"type":"MetadataImported","ts":"2026-10-06T08:00:01Z","actor":{"type":"system","id":"loader","display":"Practical-information loader"},"payload":{"record":{"inventory":"INFO-0001","record_type":"info","category":"hours","title":"Horaires d'ouverture","author":"MNAR — Service des publics (fictional)","date":"2026-09-29","description":"Le musée est ouvert tous les jours sauf le mardi, de 10 h à 18 h.","description_en":"The museum is open every day except Tuesday, 10:00 to 18:00.","valid_to":None},"scope":"PUBLIC-CANDIDATE","record_type":"info","isSynthetic":True}},
 {"objectId":"INFO-0001","seq":3,"type":"RightsDetermined","ts":"2026-10-06T08:00:02Z","actor":{"type":"agent","id":"cachet","display":"Cachet"},"payload":{"rights_status":"LICENSED_PUBLIC","rule":"R0","rule_version":"cachet-policy-v0.2-2026-10-05","basis":{"institutional_text":True},"needs_human":False,"metadata_licence_code":"TEXT_PUBLISHABLE","media_licence_code":"MEDIA_NONE","note":"Information pratique du musée","note_en":"The museum's own practical information","decidedBy":"cachet"}},
 {"objectId":"INFO-0024","seq":1,"type":"ObjectRegistered","ts":"2026-10-06T08:00:00Z","actor":{"type":"system","id":"loader","display":"Practical-information loader"},"payload":{"inventory":"INFO-0024","museum":"MNAR","record_type":"info","category":"exhibitions","isSynthetic":True}},
 {"objectId":"INFO-0024","seq":2,"type":"MetadataImported","ts":"2026-10-06T08:00:01Z","actor":{"type":"system","id":"loader","display":"Practical-information loader"},"payload":{"record":{"inventory":"INFO-0024","record_type":"info","category":"exhibitions","title":"Exposition d'été","author":"MNAR — Service des publics (fictional)","date":"2026-06-01","description":"Exposition terminée.","valid_to":"2026-09-13"},"scope":"PUBLIC-CANDIDATE","record_type":"info","isSynthetic":True}},
 {"objectId":"INFO-0024","seq":3,"type":"RecordValidated","ts":"2026-10-06T08:10:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"proposal_seq":None,"decision":"validated_as_imported","record_after":{"inventory":"INFO-0024","record_type":"info","category":"exhibitions","title":"Exposition d'été","valid_to":"2026-09-13"}}},
 {"objectId":"INFO-0024","seq":4,"type":"Published","ts":"2026-10-06T08:11:00Z","actor":{"type":"system","id":"publishing-sequence","display":"Publishing sequence"},"payload":{"public_doc_id":"INFO-0024"}},
 {"objectId":"POOL-001","seq":1,"type":"ObjectRegistered","ts":"2026-10-06T09:00:00Z","actor":"loader","payload":{"inventory":"POOL-001","museum":"MNAR","isDiscovery":True}},
 {"objectId":"POOL-001","seq":2,"type":"MetadataImported","ts":"2026-10-06T09:00:01Z","actor":"loader","payload":{"record":{"inventory":"POOL-001","title":"Objet du jeu d'essai"},"scope":"public","isDiscovery":True}},
 {"objectId":"TR-002","seq":4,"type":"MetadataProposed","ts":"2026-10-06T09:44:00Z","actor":{"type":"agent","id":"folio","display":"Folio"},"agent":{"name":"Folio","model":"gpt-5.4"},"payload":{"proposal":{"title_display":{"value":"Lion au serpent","confidence":0.9,"rationale":"titre de la notice","source_fields":["title"]},"dimensions":{"value":None,"gap":True,"confidence":0.0,"rationale":"plusieurs notices","gap_en":"3 national-catalogue records carry this title and this maker: a person must say which one is this object","gap_fr":"3 notices…","source_fields":["national_catalogue"]}},"data_quality_flags":[],"needs_human":True,
   "tools_used":[{"tool":"search_national_catalogue","query":"Lion au serpent","by":"pre","en":"national catalogue → 3 records carry this title and this maker: musée du Louvre M5037000813 (1835 · H. 135 ; L. 178) ; musée d'Orsay 000SC011019 (13.5 H ; 18.2 L ; 12 P) ; musée des beaux-arts 01370006395 — a person must say which one is this object; nothing is proposed from them until then","fr":"catalogue national → 3 notices portent ce titre et cet auteur …",
     "candidates":[{"ref":"M5037000813","title":"Lion au serpent","author":"Barye Antoine-Louis (1795-1875)","holder":"musée du Louvre","date":"1835","dimensions":"H. 135 ; L. 178","technique":"bronze","denomination":"statue","url":"https://www.pop.culture.gouv.fr/notice/joconde/M5037000813"},{"ref":"000SC011019","title":"LION AU SERPENT","author":"Barye Antoine-Louis (1795-1875)","holder":"musée d'Orsay","date":"","dimensions":"13.5 H ; 18.2 L ; 12 P","technique":"fonte, bronze, patine","denomination":"groupe relié","url":"https://www.pop.culture.gouv.fr/notice/joconde/000SC011019"},{"ref":"01370006395","title":"Lion au serpent","author":"Barye Antoine-Louis (1795-1875)","holder":"musée des beaux-arts","date":"","dimensions":"","technique":"","denomination":"","url":"https://www.pop.culture.gouv.fr/notice/joconde/01370006395"}]}]}},
 {"objectId":"TR-004","seq":5,"type":"AssistantsRequested","ts":"2026-10-06T09:50:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"reason":"musée du Louvre M0600","after":"national_record_chosen","national_ref":"M0600","role":["Curator"]}},
 {"objectId":"TR-004","seq":6,"type":"MetadataProposed","ts":"2026-10-06T09:50:20Z","actor":{"type":"agent","id":"folio","display":"Folio"},"agent":{"name":"Folio","model":"gpt-5.4"},"payload":{"proposal":{"dimensions":{"value":"H. 40 ; L. 60","confidence":0.95,"rationale":"notice choisie","source_fields":["national_catalogue"],"citation":{"source":"joconde","ref":"M0600","url":"https://www.pop.culture.gouv.fr/notice/joconde/M0600","holder":"musée Y","licence":"Licence Ouverte 2.0","chosen_by":"Margaux Delaunay"}}},"data_quality_flags":[],"needs_human":True,
   "tools_used":[{"tool":"national_record","query":"M0600","by":"person","en":"national catalogue → record M0600 chosen by Margaux Delaunay (musée Y) - its date, technique and dimensions proposed with that citation","fr":"catalogue national → notice M0600 choisie par Margaux Delaunay (musée Y)"}]}},
 {"objectId":"WK-001","seq":1,"type":"ObjectRegistered","ts":"2026-10-06T10:00:00Z","actor":"loader","payload":{"inventory":"RF 9201","museum":"MNAR"}},
 {"objectId":"WK-001","seq":2,"type":"MetadataImported","ts":"2026-10-06T10:00:01Z","actor":"loader","payload":{"record":{"inventory":"RF 9201","title":"Lion au serpent","author":"Barye Antoine-Louis (1795-1875)"},"scope":"public"}},
 {"objectId":"WK-001","seq":3,"type":"MetadataProposed","ts":"2026-10-06T10:02:00Z","actor":{"type":"agent","id":"folio","display":"Folio"},"agent":{"name":"Folio","model":"gpt-5.4"},"payload":{"proposal":{"title_display":{"value":"Lion au serpent","confidence":0.9,"rationale":"titre","source_fields":["title"]}},"data_quality_flags":[],"needs_human":True,"tools_used":[{"tool":"search_national_catalogue","query":"Lion au serpent","by":"pre","en":"national catalogue → 2 records carry this title and this maker …","fr":"…","candidates":[{"ref":"M5037000813","holder":"musée du Louvre","date":"1835","dimensions":"H. 135 ; L. 178"},{"ref":"000SC011019","holder":"musée d'Orsay","dimensions":"13.5 H ; 18.2 L ; 12 P"}]}]}},
 {"objectId":"WK-001","seq":4,"type":"AssistantsRequested","ts":"2026-10-06T10:05:00Z","actor":{"type":"person","id":"margaux@demo","display":"Margaux Delaunay"},"payload":{"reason":"musée du Louvre M5037000813","after":"national_record_chosen","national_ref":"M5037000813","role":["Curator"]}}
]
view, per_obj, counts = fold(events)

env = Environment(loader=FileSystemLoader(os.path.join(WB, 'app', 'templates')), autoescape=True)
env.globals.update({"label": i18n.label, "initials": i18n.initials, "conf_class": i18n.conf_class, "as_text": i18n.as_text, "RECORD_FIELDS": i18n.RECORD_FIELDS})
env.filters["ts"] = i18n.fmt_ts
env.filters["sep"] = i18n.sep
env.filters["actor"] = i18n.actor_name
env.filters["actor_kind"] = i18n.actor_kind

class U: path="/objects"; query="status=PROPOSED"
class R: url=U(); session={}
def ctx(lang, user, **kw):
    base = {"request": R(), "app": "MNAR Workbench", "lang": lang, "t": lambda k, **a: i18n.t(lang, k, **a),
            "L": lambda kind, code: i18n.label(kind, code, lang), "user": user, "auth_mode": "persona", "here": "/objects?status=PROPOSED",
            "theme": "light", "view": "table", "asset_v": "test", "nav_counts": {"proposals": 1} if user else None, "today": "2026-10-06", "auto_refresh": False}
    base.update(kw); return base

user = {"name": "Margaux Delaunay", "roles": ["Curator"], "mode": "simulated"}
order = {"PROPOSED": 0, "IMPORTED": 1, "VALIDATED": 2, "PUBLISHED": 3, "WITHDRAWN": 4, "REGISTERED": 5}
rows = sorted(view.values(), key=lambda r: (order.get(r.get("status"), 9), title_of(r)))
totals = {s: sum(1 for r in view.values() if r.get("status") == s) for s in order}
kpis = {"objects": len(view), "awaiting": totals["PROPOSED"], "imported": totals["IMPORTED"], "published": 0, "events": sum(counts.values())}
rights_totals = {}
for r in view.values():
    h = r.get("rights_hint") or "UNKNOWN"; rights_totals[h] = rights_totals.get(h, 0) + 1
out = {}
for lang in ("fr", "en"):
    out[f"welcome-{lang}"] = env.get_template("welcome.html").render(ctx(lang, None))
    claire = {"name": "Claire Moreau", "roles": ["VisitorServices"], "upn": "claire@demo"}
    out[f"information-{lang}"] = env.get_template("information.html").render(ctx(lang, claire, csrf="x", categories=ns["INFO_CATEGORIES"], values={}, error=None, active_tab="queue"))
    out[f"objects-claire-{lang}"] = env.get_template("objects.html").render(ctx(lang, claire, rows=rows, count=len(rows), totals=totals, rights_totals=rights_totals, kpis=kpis, status="", q="", rights="", qs="", page=1, pages=1, start=0, title_of=title_of, lane_totals={"cat": 1, "rights": 1, "prov": 0, "info": 2}, lane="info", lanes_all=4, intray=True, status_all=len(rows), rights_all=len(rows)))
    out[f"persona-{lang}"] = env.get_template("persona.html").render(ctx(lang, None, personas={"margaux": {"name": "Margaux Delaunay", "roles": ["Curator"]}, "julien": {"name": "Julien Costa", "roles": ["RightsOfficer"]}, "samir": {"name": "Samir Benhamou", "roles": ["DocumentationOfficer"]}}))
    out[f"objects-{lang}"] = env.get_template("objects.html").render(ctx(lang, user, rows=rows, count=len(rows), totals=totals, rights_totals=rights_totals, kpis=kpis, status="", q="", rights="", qs="", page=1, pages=11, start=0, title_of=title_of))
    out[f"objects-cards-{lang}"] = env.get_template("objects.html").render(ctx(lang, user, rows=rows, count=len(rows), totals=totals, rights_totals=rights_totals, kpis=kpis, status="", q="", rights="", qs="", page=1, pages=1, start=0, title_of=title_of, view="cards"))
    out[f"objects-filtered-{lang}"] = env.get_template("objects.html").render(ctx(lang, user, rows=rows[:1], count=1, totals=totals, rights_totals=rights_totals, kpis=kpis, status="PROPOSED", q="vache", rights="PUBLIC_DOMAIN", qs="&q=vache&status=PROPOSED&rights=PUBLIC_DOMAIN", page=1, pages=1, start=0, title_of=title_of, active_tab="proposals"))
    out[f"objects-empty-{lang}"] = env.get_template("objects.html").render(ctx(lang, user, rows=[], count=0, totals=totals, rights_totals=rights_totals, kpis=kpis, status="PUBLISHED", q="zz", rights="", qs="&q=zz&status=PUBLISHED", page=1, pages=1, start=0, title_of=title_of))
    out[f"events-{lang}"] = env.get_template("events.html").render(ctx(lang, user, rows=[{"e": ev, "title": title_of(view.get(ev["objectId"], {"objectId": ev["objectId"]})), "inventory": (view.get(ev["objectId"]) or {}).get("inventory")} for ev in sorted(events, key=lambda x: (x["ts"], x["seq"]), reverse=True)], total=len(events), shown=len(events), active_tab="register"))
    for ref in ("M1111160020167", "000SC016040", "FX-001", "SYN-0004", "LOST-001", "GONE-002", "GONE-003", "PUB-001", "TR-001", "TR-002", "TR-003", "TR-004", "INFO-0001", "INFO-0024", "WK-001"):
        rec = view[ref]; record, info_note = ns["info_display"](rec.get("record") or {}, lang)   # v5.18.1: an information entry in the reader's language
        checks = rec.get("checks") or {}
        proposals = [{**p, "rows": i18n.proposal_rows(record, p.get("proposal") or {}, lang), "flags": [i18n.flag_text(fl, lang) for fl in (p.get("data_quality_flags") or [])], "check": checks.get(int(p.get("seq") or 0)), "tools": [i18n.tool_text(u, lang) for u in (p.get("tools_used") or [])]} for p in rec.get("proposals", [])]
        v57 = dict(csrf="test-token", done=None, flash_error=None, rights_statuses=list(ns["DECISION_STATUSES"]), collection_statuses=ns["COLLECTION_STATUSES"])
        out[f"object-{ref}-{lang}"] = env.get_template("object.html").render(ctx(lang, user, rec=rec, record=record, rec_status=rec.get("status"), proposals=proposals, source_museum=rec.get("source_museum"), events=per_obj.get(ref, []), title=title_of(rec, lang), info_note=info_note,
                                                                                lanes=rec["lanes"], rx=i18n.rights_texts(rec.get("rights_decision"), lang),
                                                                                can_cat=True, can_validate=True, can_rights=False, can_prov=True, can_collection=True, **v57))
        out[f"object-{ref}-julien-{lang}"] = env.get_template("object.html").render(ctx(lang, {"name": "Julien Costa", "roles": ["RightsOfficer"], "mode": "simulated"}, rec=rec, record=record, rec_status=rec.get("status"), proposals=proposals, source_museum=rec.get("source_museum"), events=per_obj.get(ref, []), title=title_of(rec),
                                                                                lanes=rec["lanes"], rx=i18n.rights_texts(rec.get("rights_decision"), lang),
                                                                                can_cat=False, can_validate=False, can_rights=True, can_prov=False, can_collection=False, **v57))
        if rec.get("proposals"):
            prop = rec["proposals"][-1]
            out[f"edit-{ref}-{lang}"] = env.get_template("edit.html").render(ctx(lang, user, rec=rec, record=record, prop=prop, rows=i18n.proposal_rows(record, prop.get("proposal") or {}), title=title_of(rec), csrf="test-token", can_validate=True))
    bb = ns["boards"](view, per_obj, counts)
    out[f"boards-museum-{lang}"] = env.get_template("boards.html").render(ctx(lang, user, board=bb, which="museum", museum=bb["museum"], operator=bb["operator"], active_tab="boards", insights_url="", version="v5.13 test"))
    out[f"boards-operator-{lang}"] = env.get_template("boards.html").render(ctx(lang, user, board=bb, which="operator", museum=bb["museum"], operator=bb["operator"], active_tab="boards", insights_url="https://portal.azure.com/#workbook", version="v5.13 test"))
    out[f"intake-{lang}"] = env.get_template("intake.html").render(ctx(lang, {"name": "Samir Benhamou", "roles": ["DocumentationOfficer"], "mode": "simulated"}, csrf="t", fields=(), values={}, error=None))
    out[f"intake-err-{lang}"] = env.get_template("intake.html").render(ctx(lang, user, csrf="t", fields=(), values={"inventory": "MNAR 2026.12.1"}, error="The inventory number and the title are required."))
    rec4 = view["SYN-0004"]; rec4rec = rec4.get("record") or {}
    out[f"correct-SYN-0004-{lang}"] = env.get_template("edit.html").render(ctx(lang, user, rec=rec4, record=rec4rec, prop=None, title=title_of(rec4), csrf="t", can_validate=True, correction=True, error=None,
                                                                              rows=[{"field": k, "current": rec4rec.get(k), "proposed": i18n.as_text(rec4rec.get(k)), "confidence": None, "why": None, "same": True} for k in ("title", "author", "date", "description")]))
    out[f"object-done-{lang}"] = env.get_template("object.html").render(ctx(lang, user, rec=view["M1111160020167"], record=view["M1111160020167"]["record"], rec_status="PROPOSED", proposals=[], source_museum=None, events=[], title="x",
                                                                                lanes=view["M1111160020167"]["lanes"], rx=i18n.rights_texts(view["M1111160020167"].get("rights_decision"), lang),
                                                                                can_cat=True, can_validate=True, can_rights=False, can_prov=True, csrf="t", done="cat_validated", flash_error=None, rights_statuses=[]))
    # v5.5 in-tray: the rights officer's Proposals tab lists only the objects whose rights lane waits for a person
    julien = {"name": "Julien Costa", "roles": ["RightsOfficer"], "mode": "simulated"}
    jl = intray_lane(julien); jrows = [r for r in rows if lane_open(r, jl)]
    lane_totals = {l: sum(1 for r in view.values() if lane_open(r, l)) for l in ("cat", "rights", "prov")}
    out[f"intray-julien-{lang}"] = env.get_template("objects.html").render(ctx(lang, julien, rows=jrows, count=len(jrows), totals=totals, rights_totals=rights_totals, kpis=kpis, status="", q="", rights="", qs="&lane=rights", page=1, pages=1, start=0, title_of=title_of,
                                                                              lane=jl, intray=True, lane_totals=lane_totals, lanes_all=len(view), active_tab="proposals", nav_counts={"proposals": len(jrows), "href": f"/objects?lane={jl}"}))
    out[f"lane-rights-curator-{lang}"] = env.get_template("objects.html").render(ctx(lang, user, rows=jrows, count=len(jrows), totals=totals, rights_totals=rights_totals, kpis=kpis, status="", q="", rights="", qs="&lane=rights", page=1, pages=1, start=0, title_of=title_of,
                                                                              lane="rights", intray=False, lane_totals=lane_totals, lanes_all=len(view), active_tab="proposals"))
    out[f"objects-lanes-{lang}"] = env.get_template("objects.html").render(ctx(lang, user, rows=rows, count=len(rows), totals=totals, rights_totals=rights_totals, kpis=kpis, status="", q="", rights="", qs="", page=1, pages=1, start=0, title_of=title_of,
                                                                              lane="", lane_totals=lane_totals, lanes_all=len(view)))

OUT = os.path.join(HERE, 'out'); os.makedirs(OUT, exist_ok=True)
for k, html in out.items():
    open(os.path.join(OUT, k + '.html'), 'w', encoding='utf-8').write(html)
    assert '{{' not in html and '{%' not in html, k
# checks (on unescaped text: the pages HTML-escape apostrophes, the browser shows them)
out = {k: _html.unescape(v) for k, v in out.items()}
css = open(os.path.join(WB, 'app', 'static', 'workbench.css'), encoding='utf-8').read()
o = out["objects-fr"]; e = out["objects-en"]
f = out["objects-filtered-fr"]; c = out["objects-cards-fr"]
checks = [
 ("v4 stylesheet cache-buster", 'workbench.css?v=test' in o),
 ("v4 tab badge", 'class="tab-count"' in o and '>1</span></a>' in o),
 ("v4 footer without slogan", "démonstration<" in o and "les assistants proposent" not in o and "the assistants propose" not in e),
 ("v4 status chips", 'class="chip on"' in o and 'href="/objects?status=PROPOSED"' in o and 'class="chip  st-imported"' in o),
 ("v4 rights chips", 'href="/objects?rights=PUBLIC_DOMAIN"' in o and "Domaine public" in o),
 ("v4 chips keep other filters", 'href="/objects?rights=PUBLIC_DOMAIN&q=vache"' in f and 'href="/objects?status=PROPOSED&q=vache"' in f and 'name="status" value="PROPOSED"' in f),
 ("v4 search results line [rewritten on purpose - 47]", "objet pour « vache »" in f),
 ("v4 no fixed table", 'class="grid queue"' in o and 'class="grid fixed"' not in o and "<colgroup" not in o),
 ("v4 cards markup", c.count('class="ocard st-') == 16 and 'class="cards"' in c and '<table' not in c),
 ("v4 switcher", 'class="seg"' in o and 'aria-current="true"' in o),
 ("v4 register page", "Registre des événements" in out["events-fr"] and "Event register" in out["events-en"]),
 ("v4.1 actor shown by name", "Folio — assistant de catalogage" in out["events-fr"] and "Folio — cataloguing assistant" in out["events-en"] and "(level" not in out["events-en"] and "(niveau" not in out["events-fr"] and "initial load" in out["events-en"] and "{'type'" not in out["events-fr"] and "{'type'" not in out["object-M1111160020167-fr"]),
 ("v4.1 actor kind pill", 'class="actor-kind agent"' in out["events-fr"] and 'class="actor-kind system"' in out["events-fr"]),
 ("v4.1 proposals heading", "<h1>Propositions</h1>" in out["objects-filtered-fr"]),
 ("v4.1 plural [rewritten on purpose - 47]", "1 objet pour « vache »" in f),
 ("v4.1 flags colon [rewritten on purpose - 47]", "Signalements\u00a0:</b>" in out["object-M1111160020167-fr"] and "Flags:</b>" in out["object-M1111160020167-en"]),
 ("v4.1 diff table not fixed-min", 'class="grid small diff"' in out["object-M1111160020167-fr"] and 'class="diff-wrap"' in out["object-M1111160020167-fr"]),
 ("v4.1 pct above meter", '<span class="pct">95 %</span><span class="meter' in out["object-M1111160020167-fr"]),
 ("v4.1 no empty range", "0–0" not in out["objects-empty-fr"]),
 ("v5 card thumbnail", '<img class="thumb" src="/images/M1111160020167/thumb"' in c and 'src="/images/000SC016040/thumb"' not in c),
 ("v5 table thumbnail", 'class="pic-box"' in o and 'src="/images/M1111160020167/thumb"' in o),
 ("v5 photo on object page", 'class="cartel with-photo"' in out["object-M1111160020167-fr"] and '/images/M1111160020167/original' in out["object-M1111160020167-fr"] and "droits réservés" in out["object-M1111160020167-fr"]),
 ("v5 no photo when none", 'with-photo' not in out["object-000SC016040-fr"]),
 ("v5.4 rights panel with a decision", 'class="pill rs-in_copyright"' in out["object-FX-001-fr"] and "Règle appliquée" in out["object-FX-001-fr"] and "R3" in out["object-FX-001-fr"] and "image bloquée" in out["object-FX-001-fr"]),
 ("v5.4 rights panel without a decision", "Aucune décision pour l'instant" in out["object-000SC016040-fr"] and "No decision yet" in out["object-000SC016040-en"]),
 # v5.5 — three lanes, English in EN mode, coloured pills, what-happens-next, in-tray
 ("v5.5 three lanes on the object page", all(f'id="lane-{l}"' in out["object-M1111160020167-fr"] for l in ("cat", "rights", "prov")) and 'class="object-grid"' in out["object-M1111160020167-fr"] and 'class="two"' not in out["object-M1111160020167-fr"]),
 ("v5.5 lane states GDUT416", view["M1111160020167"]["lanes"] == {"cat": "review", "rights": "review", "prov": "clear", "next": [("cat", "Curator"), ("rights", "RightsOfficer")], "gone": False}),
 ("v5.5 lane states deposit confirmed by a person", view["SYN-0004"]["lanes"]["rights"] == "confirmed" and view["SYN-0004"]["lanes"]["next"] == [("cat", "Curator")] and view["SYN-0004"]["rights_decision"]["by_person"]),   # v5.12: the fresh proposal (seq 10) is the only open action
 ("v5.5 lane states provenance flag", lanes_of({"status": "IMPORTED", "provenance_watch": ["Saisie"]})["prov"] == "flag" and ("prov", "Curator") in lanes_of({"status": "IMPORTED", "provenance_watch": ["Saisie"]})["next"] and view["000SC016040"]["lanes"]["prov"] == "done" and view["000SC016040"]["lanes"]["next"] == []),
 ("v5.7 flagged provenance blocks", lanes_of({"status": "IMPORTED", "provenance_watch": ["Saisie"], "provenance_reviewed": {"outcome": "flagged"}})["prov"] == "blocked"),
 ("v5.5 EN reader sees English rule text for a v0 (French-only) event", "The author died more than 70 years ago." in out["object-M1111160020167-en"] and "Auteur décédé" not in out["object-M1111160020167-en"]),
 ("v5.5 EN reader sees English licences for a v0 event", "cleared separately (photographer / agency)" in out["object-M1111160020167-en"] and "à établir séparément" not in out["object-M1111160020167-en"]),
 ("v5.5 FR reader still sees French", "Auteur décédé depuis plus de 70 ans." in out["object-M1111160020167-fr"] and "à établir séparément" in out["object-M1111160020167-fr"]),
 ("v5.5 EN uses note_en from a v0.1 event", "Object on deposit: the depositor decides." in out["object-SYN-0004-en"] or "Confirmed." in out["object-SYN-0004-en"]),
 ("v5.5 basis labelled, not raw keys [rewritten on purpose - 47]", "author's year of death: 1683" in out["object-M1111160020167-en"] and "année de décès de l'auteur : 1683" in out["object-M1111160020167-fr"] and "author_death_year" not in out["object-M1111160020167-en"]),
 ("v5.5 coloured pills styled", all(f".pill.rs-{c}" in css for c in ("public_domain", "in_copyright", "blocked_depot", "quarantine_image_rights", "pending_ooc_6_months", "undetermined"))),
 ("v5.5 cartel shows the decision pill, not the hint", 'class="pill rs-public_domain"' in out["object-M1111160020167-en"] and "data hint" not in out["object-M1111160020167-en"] and "data hint, not yet a decision" in out["object-000SC016040-en"]),
 ("v5.5 what happens next names the roles", "What happens next" in out["object-M1111160020167-en"] and "You (Curator) — review the cataloguing assistant's proposal" in out["object-M1111160020167-en"] and "Rights Officer — confirm or override the rights decision “Public domain”" in out["object-M1111160020167-en"]),
 ("v5.5 what happens next FR [rewritten on purpose - 47]", "Ce qu'il reste à faire" in out["object-M1111160020167-fr"] and "Chargé·e des droits — confirmer ou modifier la décision de droits « Domaine public »" in out["object-M1111160020167-fr"]),
 ("v5.5 rights confirmed by a person shows who; a newer proposal keeps the curator's action open", "ready to publish" not in out["object-SYN-0004-en"] and "E-06" not in out["object-SYN-0004-en"] and "confirmed by" in out["object-SYN-0004-en"] and "Julien Costa" in out["object-SYN-0004-en"] and "review the cataloguing assistant" in out["object-SYN-0004-en"].lower()),
 ("v5.5→v5.7 confirm/override shown only to the rights officer and only while open", "✓ Confirm the decision" in out["object-M1111160020167-julien-en"] and "✎ Override the decision" in out["object-M1111160020167-julien-en"] and "✓ Confirm the decision" not in out["object-M1111160020167-en"] and "✓ Confirm the decision" not in out["object-SYN-0004-julien-en"]),
 ("v5.5 queue rights column: pill when decided, hint otherwise", 'class="pill rs-public_domain"' in out["objects-en"] and 'class="pill rs-blocked_depot"' in out["objects-en"] and "data hint, not yet a decision" in out["objects-en"]),
 ("v5.5 lane chips", "Rights to confirm" in out["objects-lanes-en"] and 'href="/objects?lane=rights"' in out["objects-lanes-en"] and "Droits à confirmer" in out["objects-lanes-fr"]),
 ("v5.5 rights officer's in-tray", intray_lane({"roles": ["RightsOfficer"]}) == "rights" and intray_lane({"roles": ["Curator"]}) == "cat" and intray_lane({"roles": ["Admin"]}) == "any" and "My in-tray" in out["intray-julien-en"] and "M1111160020167" in out["intray-julien-en"] and "SYN-0004" not in out["intray-julien-en"]),
 ("v5.5 in-tray tab link follows the role", 'href="/objects?lane=rights"' in out["intray-julien-en"] and "objects awaiting your decision" in out["intray-julien-en"]),
 ("v5.5 event labels for ADR-013 amendment", i18n.label("event", "ProvenanceReviewed", "en") == "Provenance reviewed"),
 ("v5.6 lane captions name the decider", "Curator's review" in out["object-M1111160020167-en"] and "Rights officer's confirmation" in out["object-M1111160020167-en"] and "Curator's provenance check" in out["object-M1111160020167-en"] and "Lane 1" not in out["object-M1111160020167-en"]),
 ("v5.6 no release jargon on reader-facing pages", all("E-04" not in out[k] for k in out if k.startswith("object-"))),
 ("v5.6 English idiom", "Current holder:" in out["object-M1111160020167-en"] and "may be published once validated" in out["object-M1111160020167-en"] and "is published only under that licence" in out["object-M1111160020167-en"]),
 ("v5.6 rights lane pill says To confirm", ">To confirm<" in out["object-M1111160020167-en"] and ">À confirmer<" in out["object-M1111160020167-fr"] and ">Awaiting review<" in out["object-M1111160020167-en"]),
 ("v5.6 sticky record + anchor margin", "position:sticky" in css.split(".object-grid .record-card")[1].split("}")[0] and "scroll-margin-top" in css and ".lane:target" in css),
 ("v5.6 chips in three groups", out["objects-lanes-en"].count('class="chip-group"') == 3 and "Rights (hint)" not in out["objects-lanes-en"] and out["objects-lanes-en"].count(">All <b>") == 1),
 ("v5.6 queue table fixed layout, wrapping dates", "table-layout:fixed" in css and ".grid.queue td.dat{white-space:normal}" in css),
 ("v5.6 flags in proportional type", "font-family:inherit" in css.split(".tag.warn{")[1].split("}")[0]),
 ("v5.6 curator opening the rights lane sees its name, not 'My in-tray'", "Rights to confirm" in out["lane-rights-curator-en"] and "My in-tray" not in out["lane-rights-curator-en"] and "<title>Rights to confirm" in out["lane-rights-curator-en"] and "<title>My in-tray" in out["intray-julien-en"]),
 ("v5.6 French assistant wording flagged for EN readers", "is in French, the museum's working language" in out["object-M1111160020167-en"] and "working language" not in out["object-M1111160020167-fr"]),
 ("v5.6 no script names in actor labels", i18n.actor_name({"type": "system", "id": "x", "display": "Dataset loader (load_events.py)"}, "en") == "Dataset loader"),
 ("v5.6 short rights labels", i18n.label("rights", "PENDING_OOC_6_MONTHS", "en") == "Out of commerce · 6 months" and i18n.label("rights", "QUARANTINE_IMAGE_RIGHTS", "en") == "Image quarantined"),
 ("v5.6.1 queue widths add up (no overflow)", sum(int(x) for x in re.findall(r"\.grid\.queue \.c-\w+\{width:(\d+)%\}", css)) == 100 and "width:56px" not in css),
 ("v5.6.1 chip lists wrap under the chips", out["objects-lanes-en"].count('class="chip-list"') == 3),
 ("v5.22.2 the stylesheet carries no escaped newline (the 7 Oct block was dead) and the licence/plan rules are live", "\\n" not in css and "\nol.lic-list{list-style:none" in css and "\n.pill.pf-go{" in css),
 ("v5.22.2 the queue table lays itself out to its content and the Proposals header never wraps or shrinks below its word", ".grid.queue{table-layout:auto" in css and ".grid.queue th.c-pro{white-space:nowrap}" in css and ".grid.queue th.c-pro{min-width:7rem}" in css),
 ("v5.22.2 the planning table is a styled grid in a scroll wrap, not a bare browser table", 'class="grid plan"' in open(os.path.join(WB, 'app', 'templates', 'plan.html'), encoding='utf-8').read() and ".grid.plan{" in css and 'class="objects plan"' not in open(os.path.join(WB, 'app', 'templates', 'plan.html'), encoding='utf-8').read()),
 ("v5.6.1 rights pills never truncated", "text-overflow:ellipsis" not in css.split(".grid.queue td.rig")[1].split("\n")[0]),
 # v5.7 — the decision screen writes events
 ("v5.7 curator sees real forms on GDUT416", 'action="/objects/M1111160020167/cataloguing"' in out["object-M1111160020167-en"] and 'name="action" value="validate"' in out["object-M1111160020167-en"] and "Accept and validate the record" in out["object-M1111160020167-en"] and 'href="/objects/M1111160020167/edit/4"' in out["object-M1111160020167-en"] and "Send back to the assistant" in out["object-M1111160020167-en"]),
 ("v5.7 curator cannot decide rights; rights officer can", "This step is decided by the Rights Officer." in out["object-M1111160020167-en"] and 'action="/objects/M1111160020167/rights"' not in out["object-M1111160020167-en"] and 'action="/objects/M1111160020167/rights"' in out["object-M1111160020167-julien-en"] and "Confirm the decision" in out["object-M1111160020167-julien-en"] and 'name="status"' in out["object-M1111160020167-julien-en"]),
 ("v5.7 rights officer cannot decide cataloguing", 'action="/objects/M1111160020167/cataloguing"' not in out["object-M1111160020167-julien-en"] and "This step is decided by the Curator." in out["object-M1111160020167-julien-en"]),
 ("v5.7 no inactive-button text anywhere", all("Not active in this version" not in v and "October release" not in v for k, v in out.items() if k.startswith("object-") or k.startswith("edit-"))),
 ("v5.7 csrf token in every form", all(v.count('<form') == v.count('name="csrf"') for k, v in out.items() if k.startswith("object-") or k.startswith("edit-"))),
 ("v5.7 provenance read shown; v5.9 review-again form folded under a details element", 'class="prov-flag"' in out["object-000SC016040-en"] and "Provenance reviewed" in out["object-000SC016040-en"] and '<details class="again">' in out["object-000SC016040-en"] and "Read — no objection" in out["object-000SC016040-en"] and view["000SC016040"]["lanes"]["prov"] == "done"),
 ("v5.7 officer's edit shows and the lane says Edited — to validate", view["FX-001"]["lanes"]["cat"] == "edited" and "Edited — to validate" in out["object-FX-001-en"] and "Sans titre (photographie, 2004)" in out["object-FX-001-en"] and ("cat", "Curator") in view["FX-001"]["lanes"]["next"]),
 ("v5.7 edit page renders with prefilled proposal", 'name="f_title_display"' in out["edit-M1111160020167-en"] and 'value="La Vache qui s\'abreuve"' in out["edit-M1111160020167-en"] and "Currently" in out["edit-M1111160020167-en"] and 'name="f_keywords"' in out["edit-M1111160020167-en"] and "vache, abreuvoir, paysage" in out["edit-M1111160020167-en"]),
 ("v5.7 done notice", 'class="notice ok"' in out["object-done-en"] and "Record validated and signed." in out["object-done-en"] and "Notice validée" in out["object-done-fr"]),
 ("v5.7 merged record helper", ns["merged_record"]({"title": "A", "author": "B"}, {"title_display": {"value": "A2"}, "keywords": {"value": ["x", "y"]}}, {"title_display": "A3"}) == {"title": "A3", "author": "B", "keywords": "x ; y"}),
 ("v5.7 allow-list never includes Published", "Published" not in ns["WORKBENCH_EVENTS"] and "RecordValidated" in ns["WORKBENCH_EVENTS"] and ns["can"]({"roles": ["DocumentationOfficer"]}, "validate") is False and ns["can"]({"roles": ["Curator"]}, "validate") is True),
 ("v5.8 intake page renders", 'enctype="multipart/form-data"' in out["intake-en"] and 'name="inventory"' in out["intake-en"] and 'name="photo"' in out["intake-en"] and ">✓ Save<" in out["intake-en"] and ">✓ Enregistrer<" in out["intake-fr"] and "Saving starts the assistants" in out["intake-en"] and 'name="csrf"' in out["intake-en"]),
 ("v5.8 intake keeps values and shows the error", 'value="MNAR 2026.12.1"' in out["intake-err-en"] and 'class="notice"' in out["intake-err-en"]),
 ("v5.8 new-object button on the queue for the curator", 'href="/objects/new"' in out["objects-en"] and "+ New object" in out["objects-en"] and 'href="/objects/new"' not in out["intray-julien-en"]),
 ("v5.8 intake helpers", ns["_watch"]({"history": "Saisie 1942, restitué 1950"}) == ["1942", "saisie"] and ns["_watch"]({"history": "Don de la famille, 1998"}) == [] and ns["_new_ref"]({"view": {"MNAR-2026.12.1": {}}}, "MNAR 2026.12.1") == "MNAR-2026.12.1-2"),
 ("v5.8 allow-list has the intake events, still no Published", all(e in ns["WORKBENCH_EVENTS"] for e in ("ObjectRegistered", "MetadataImported", "MediaAttached", "AssistantsRequested")) and "Published" not in ns["WORKBENCH_EVENTS"]),
 ("v5.8.1 v0 French flags read English in EN", "date impossible or inconsistent with the author's dates : date given 1600, author born in 1620" in out["object-M1111160020167-en"] and "several sets of dimensions to clarify" in out["object-M1111160020167-en"] and "date impossible ou" not in out["object-M1111160020167-en"] and "date impossible ou incohérente" in out["object-M1111160020167-fr"]),
 ("v5.8.1 v0.1 flags and rationale per language", "<b>photograph needed</b>" in out["object-FX-001-en"] and "photographie nécessaire" in out["object-FX-001-fr"] and "Title kept as it is." in out["object-FX-001-en"] and "Titre repris tel quel." in out["object-FX-001-fr"]),
 ("v5.8.1 untranslatable v0 flag is marked", not i18n.flag_text("mention étrange sans équivalent connu avec les anciens", "en")["translated"] and i18n.flag_text("doublon probable", "en") == {"code": "", "text": "probable duplicate", "translated": True, "label": ""}),
 ("v5.8.2 /objects/new is not swallowed by /objects/{ref}", 'if ref == "new"' in src and src.index('@app.get("/objects/{ref}"') < src.index('@app.get("/objects/new"')),
 ("v5.9 correction supersedes: the later validation counts", view["SYN-0004"]["status"] == "VALIDATED" and view["SYN-0004"]["record"]["date"] == "vers 1850" and view["SYN-0004"]["validations"] == 2 and view["SYN-0004"]["corrected"]["reason"] == "Date corrigée d'après le dossier." and view["SYN-0004"]["lanes"]["cat"] == "review"),   # v5.12: a newer proposal (seq 10) waits for the curator; the record stays VALIDATED
 ("v5.9 Correct-the-record link for the curator on a validated record", 'href="/objects/SYN-0004/correct"' in out["object-SYN-0004-en"] and "Correct the record" in out["object-SYN-0004-en"] and "corrected on" in out["object-SYN-0004-en"] and 'href="/objects/SYN-0004/correct"' not in out["object-SYN-0004-julien-en"] and 'href="/objects/M1111160020167/correct"' not in out["object-M1111160020167-en"]),
 ("v5.9 correction form", 'action="/objects/SYN-0004/correct"' in out["correct-SYN-0004-en"] and 'name="reason"' in out["correct-SYN-0004-en"] and "Save the correction and validate" in out["correct-SYN-0004-en"] and 'value="vers 1850"' in out["correct-SYN-0004-en"] and "Corriger la notice" in out["correct-SYN-0004-fr"]),
 ("v5.9 decide again / review again", "Decide again" in out["object-SYN-0004-julien-en"] and "Decide again" not in out["object-SYN-0004-en"] and "Review again" in out["object-000SC016040-en"] and "Review again" not in out["object-000SC016040-julien-en"]),
 ("v5.10 Loupe's check shows on the proposal [52b, brief item 5: rewritten on purpose - the pass's time line now gives Folio's time apart]", "Loupe's check" in out["object-M1111160020167-en"] and "look before you validate" in out["object-M1111160020167-en"] and "outside the author's lifetime" in out["object-M1111160020167-en"] and "hors de la vie de l'auteur" in out["object-M1111160020167-fr"] and "the whole pass of the assistants in 8.4 s" in out["object-M1111160020167-en"]),
 ("v5.11 object status folds: missing / destroyed withdraws / stolen stays public", view["LOST-001"]["collection"]["collection_status"] == "MISSING" and view["LOST-001"]["lanes"]["gone"] and view["LOST-001"]["lanes"]["next"] == [] and view["LOST-001"]["status"] == "PROPOSED" and view["GONE-002"]["status"] == "WITHDRAWN" and view["GONE-002"]["collection"]["collection_status"] == "DESTROYED" and view["GONE-003"]["status"] == "PUBLISHED" and view["GONE-003"]["collection"]["keep_public"] is True and view["M1111160020167"]["lanes"]["gone"] is False),
 ("v5.11 a gone object leaves the in-tray, its record stays", lane_open(view["LOST-001"], "cat") is False and lane_open(view["LOST-001"], "any") is False and view["LOST-001"]["record"]["title"] == "Coupe en argent" and len(view["LOST-001"]["proposals"]) == 1),
 ("v5.11 status band and reason on the object page, both languages", "Missing — not found" in out["object-LOST-001-en"] and "Manquant — non vu au récolement" in out["object-LOST-001-fr"] and "Non vue au récolement 2026" in out["object-LOST-001-en"] and "PV récolement 2026-R3-014" in out["object-LOST-001-en"] and "no action is pending" in out["object-LOST-001-en"] and "aucune action en attente" in out["object-LOST-001-fr"] and "may still be corrected" in out["object-LOST-001-en"] and "public record kept, marked stolen" in out["object-GONE-003-en"] and "Destroyed" in out["object-GONE-002-en"] and ">Withdrawn<" in out["object-GONE-002-en"]),
 ("v5.11 change-status form for the curator only; back-in-collection offered only once gone", 'action="/objects/LOST-001/status"' in out["object-LOST-001-en"] and 'action="/objects/LOST-001/status"' not in out["object-LOST-001-julien-en"] and 'name="collection_status"' in out["object-LOST-001-en"] and ">In the collection<" in out["object-LOST-001-en"] and ">In the collection<" not in out["object-M1111160020167-en"] and ">Stolen<" in out["object-M1111160020167-en"] and ">Missing — not found<" not in out["object-LOST-001-en"].split('name="collection_status"')[1].split("</select>")[0] and "Change the object's status" in out["object-M1111160020167-en"] and "Changer le statut de l'objet" in out["object-M1111160020167-fr"] and "never deleted" in out["object-M1111160020167-en"] and 'name="reference"' in out["object-M1111160020167-en"] and 'name="keep_public"' in out["object-M1111160020167-en"]),
 ("v5.11 queue shows the collection pill", "Missing — not found" in out["objects-en"] and "Stolen" in out["objects-en"] and "Volé" in out["objects-fr"] and 'class="pill coll coll-missing"' in out["objects-en"]),
 ("v5.11 allow-list and roles", "ObjectStatusChanged" in ns["WORKBENCH_EVENTS"] and "Published" not in ns["WORKBENCH_EVENTS"] and ns["can"]({"roles": ["RightsOfficer"]}, "collection") is False and ns["can"]({"roles": ["Curator"]}, "collection") is True and ns["can"]({"roles": ["HeadOfCollections"]}, "collection") is True and ns["COLLECTION_STATUSES"][-1] == "IN_COLLECTION"),
 ("v5.11 event and status labels", i18n.label("event", "ObjectStatusChanged", "en") == "Object status changed" and i18n.label("collection", "DEACCESSIONED", "fr").startswith("Sorti des collections") and i18n.label("collection", "RESTITUTED", "en") == "Restituted" and "Object status changed" in out["object-LOST-001-en"]),
 ("v5.13 fold: Published carries the sequence's payload; Unpublished after leaving marks withdrawn with the reason", view["PUB-001"]["status"] == "WITHDRAWN" and view["PUB-001"]["publication"]["corpus_version"] == "pub-2026-10-05" and view["PUB-001"]["publications"] == 1 and view["PUB-001"]["withdrawn_reason"] == "text licence blocked" and view["GONE-002"]["status"] == "WITHDRAWN" and view["GONE-002"]["withdrawn_reason"] == "left_collection_DESTROYED" and view["GONE-002"]["withdrawal"]["type"] == "Unpublished"),
 ("v5.13 object page: the publication line and Folio saw [rewritten on purpose - 47]", "Public copy written by the publishing sequence" in out["object-PUB-001-en"] and "pub-2026-10-05" in out["object-PUB-001-en"] and "Copie publique écrite par la séquence de publication" in out["object-PUB-001-fr"] and "Folio saw</b>: <i>a bronze: a lion overpowering a snake</i>" in out["object-PUB-001-en"] and "Folio a vu</b> : <i>un bronze" in out["object-PUB-001-fr"] and "Public copy withdrawn" in out["object-GONE-002-en"] and "left_collection_DESTROYED" in out["object-GONE-002-en"]),
 ("v5.13 boards: museum numbers from the events", bb["museum"]["collection"]["objects"] == len(view) - 3 and bb["museum"]["collection"]["published"] == 1 and bb["museum"]["cataloguing"]["proposals"] >= 6 and bb["museum"]["cataloguing"]["accepted_as_is"] >= 2 and bb["museum"]["rights"]["distribution"].get("PUBLIC_DOMAIN", 0) >= 1 and bb["museum"]["rights"]["deposits"] == 0 and bb["museum"]["rights"]["distribution"].get("BLOCKED_DEPOT") == 1 and bb["museum"]["provenance"]["flagged"] == 3 and bb["museum"]["provenance"]["read"] == 2 and bb["museum"]["cataloguing"]["time_to_validate_median_min"] is not None),
 ("v5.13 boards: operator numbers (runs, p50, under target, ledger split, publishing)", bb["operator"]["assistants"]["runs"] == 2 and bb["operator"]["assistants"]["total_p50_s"] in (8.4, 11.6, 10.0) and bb["operator"]["assistants"]["under_target"] == 2 and bb["operator"]["ledger"]["by_system"] >= 5 and bb["operator"]["ledger"]["by_person"] >= 8 and bb["operator"]["ledger"]["by_agent"] >= 8 and bb["operator"]["publishing"]["published"] == 1 and bb["operator"]["publishing"]["withdrawn"] == 2),
 ("v5.13 boards render: museum view in both languages, the brief's measures in the museum's words", "Collection digitisation" in out["boards-museum-en"] and "of the collection visible to the public" in out["boards-museum-en"] and "held, not owned; the public page credits the owner; a loan needs the owner's agreement" in out["boards-museum-en"] and "Numérisation de la collection" in out["boards-museum-fr"] and "vous les détenez sans en être propriétaire" in out["boards-museum-fr"] and "The visitor guide has been in service since 6 October 2026" in out["boards-museum-en"] and "€2.3 per image per year" in out["boards-museum-en"] and 'class="chip on" href="/boards?which=museum"' in out["boards-museum-en"]),
 ("v5.13 boards render: operator view, workbook link, Loupe verdicts, event types labelled", "The assistants" in out["boards-operator-en"] and "usual time from Save to the three assistants' answer (median)" in out["boards-operator-en"] and "answers delivered under the 20-second target" in out["boards-operator-en"] and "8.4 s</b>" in out["boards-operator-en"] and "11.6 s</b>" in out["boards-operator-en"] and "Open the workbook" in out["boards-operator-en"] and "entries by the publishing sequence" in out["boards-operator-en"] and "Proposal checked by Loupe" in out["boards-operator-en"] and "look before you validate" in out["boards-operator-en"] and "Vue de l'exploitant" in out["boards-operator-fr"] and "zero leaks" in out["boards-operator-en"]),
 ("v5.13 boards: every museum tile carries a number (no blank tile)", "<b></b>" not in out["boards-museum-en"] and "<b></b>" not in out["boards-operator-en"]),
 ("v5.13.1 a withdrawn object keeps its actions: the rights officer can decide again, the curator can read the provenance again (Alex 5 Oct: buttons never disappear)", view["PUB-001"]["status"] == "WITHDRAWN" and "Decide again" in out["object-PUB-001-julien-en"] and "act.again" not in out["object-PUB-001-julien-en"] and "Decide again" not in out["object-GONE-002-julien-en"]),
 ("v5.13.1 an override needs a reason before the form will submit (required on both override fields)", out["object-PUB-001-julien-en"].count('aria-label="Reason (required)" required') >= 1 and out["object-M1111160020167-julien-en"].count('aria-label="Reason (required)" required') >= 1),
 ("v5.13.4 the latest proposal comes first and carries the actions; earlier ones are folded and marked superseded", "proposal 1 of 1" in out["object-PUB-001-en"] and "latest — this is the one you decide on" in out["object-PUB-001-en"] and all(("Earlier proposals" in out[k]) == (out[k].count('class="proposal') > 1) for k in out if k.startswith("object-") and k.endswith("-en") and "julien" not in k) and all(out[k].find("this is the one you decide on") < out[k].find("superseded by proposal") for k in out if k.startswith("object-") and k.endswith("-en") and "superseded by proposal" in out[k])),
 ("v5.14 proposal card: a gap row says so, a national-catalogue value carries its citation, the English rendering shows in English only", "not found in any source" in out["object-PUB-001-en"] and "neither the record nor the photograph gives an inscription" in out["object-PUB-001-en"] and "from the national catalogue · musée X" in out["object-PUB-001-en"] and 'href="https://www.pop.culture.gouv.fr/notice/joconde/M0500"' in out["object-PUB-001-en"] and "in English</b>: A lion overpowering a snake" in out["object-PUB-001-en"] and "A lion overpowering a snake" not in out["object-PUB-001-fr"] and "introuvable dans les sources" in out["object-PUB-001-fr"] and "means exactly that" in out["object-PUB-001-en"] and "national catalogue → found" in out["object-PUB-001-en"]),
 ("v5.14 the new fields map onto the record when accepted", ns["merged_record"]({"title": "Lion"}, {"dimensions": {"value": "H. 138 cm"}, "inscription": {"value": None, "gap": True}, "keywords": {"value": ["a", "b"]}})["dimensions"] == "H. 138 cm" and "inscription" not in ns["merged_record"]({"title": "Lion"}, {"inscription": {"value": None, "gap": True}}) and i18n.label("pfield", "dimensions", "en") == "Dimensions"),
 ("v5.14 cards: the status pill and the collection pill share one aligned group; the ask-again button is filled, not ghost", 'class="pills"><span class="pill' in out["objects-cards-en"] and '<span class="pill coll coll-stolen">' in out["objects-cards-en"] and 'summary class="btn secondary small">↻ Ask the assistants again' in out["object-SYN-0004-en"] and 'summary class="btn ghost small">↻' not in out["object-SYN-0004-en"]),
 ("v5.13 nav: Boards tab present and active", 'href="/boards" class="on"' in out["boards-museum-en"] and 'href="/boards" class=""' in out["objects-en"] and ">Dashboards<" in out["boards-museum-en"] and ">Tableaux de bord<" in out["boards-museum-fr"] and "Boards" not in out["boards-museum-en"]),
 ("v5.13.2 every number carries its unit in the value and every section opens with one plain sentence", "30.0 min</b>" in out["boards-museum-en"] and out["boards-museum-en"].count('class="muted small help"') == 5 and out["boards-operator-en"].count('class="muted small help"') == 4 and "Each time an object is saved the assistants answer" in out["boards-operator-en"] and "of which Folio, the cataloguing assistant" in out["boards-operator-en"]),
 ("v5.13 no raw code in the museum view (voice rule): no event type names, no 'E-0', no 'saga'", "MetadataProposed" not in out["boards-museum-en"] and "E-06" not in out["boards-museum-en"] and "saga" not in out["boards-museum-en"].lower() and "AssistantsCompleted" not in out["boards-museum-en"]),
 ("v5.12 a fresh proposal on a validated record: status kept, lane back to review, curator's tray", view["SYN-0004"]["status"] == "VALIDATED" and view["SYN-0004"]["lanes"]["cat"] == "review" and ("cat", "Curator") in view["SYN-0004"]["lanes"]["next"] and lane_open(view["SYN-0004"], "cat") and len(view["SYN-0004"]["proposals"]) == 2),
 ("v5.12 the earlier states still derive correctly", view["FX-001"]["lanes"]["cat"] == "edited" and view["M1111160020167"]["lanes"]["cat"] == "review" and view["000SC016040"]["lanes"]["cat"] == "pending"),
 ("v5.12 Folio looked up — line, both languages, model-initiated call marked", "Folio looked up" in out["object-SYN-0004-en"] and "Folio a consulté" in out["object-SYN-0004-fr"] and "no entry in the museum's authority list" in out["object-SYN-0004-en"] and "aucune entrée dans la liste d'autorité" in out["object-SYN-0004-fr"] and 'class="tag tool model "' in out["object-SYN-0004-en"] and "3 comparable objects already catalogued" in out["object-SYN-0004-en"]),
 ("v5.12 authority and range under the proposed values; the reason taken into account [rewritten on purpose - 47]", "</b>: BARYE Antoine-Louis (1795–1875) · 15 objects in the collection" in out["object-SYN-0004-en"] and "MNAR-AUTH-0005" in out["object-SYN-0004-en"] and "</b> : BARYE Antoine-Louis (1795–1875) · 15 objets dans les collections" in out["object-SYN-0004-fr"] and "c. 1850" in out["object-SYN-0004-en"] and "Reason taken into account</b>: <i>Vérifier la datation après correction.</i>" in out["object-SYN-0004-en"]),
 ("v5.12 Ask the assistants again — curator yes, rights officer no, gone object no", 'action="/objects/SYN-0004/assistants"' in out["object-SYN-0004-en"] and "Ask the assistants again" in out["object-SYN-0004-en"] and "Redemander aux assistants" in out["object-SYN-0004-fr"] and 'action="/objects/SYN-0004/assistants"' not in out["object-SYN-0004-julien-en"] and 'action="/objects/LOST-001/assistants"' not in out["object-LOST-001-en"] and "never overridden by an assistant" in out["object-SYN-0004-en"]),
 ("v5.12 send back also asks the assistant again (route text) and the done message says so", 'write_event(ref, "AssistantsRequested", {"reason": reason.strip(), "after": "returned"' in src and "proposes again within about 30 seconds" in i18n.t("en", "done.cat_returned") and "within about 30 seconds" in i18n.t("en", "done.cat_asked")),
 ("v5.12 the decide form sits on the newest proposal only", out["object-SYN-0004-en"].count('name="proposal_seq" value="10"') >= 1 and 'name="proposal_seq" value="5"' not in out["object-SYN-0004-en"]),
 ("v5.10 event labels [rewritten on purpose - 47]", i18n.label("event", "ProposalChecked", "en") == "Proposal checked by Loupe" and i18n.label("event", "AssistantsCompleted", "fr") == "Assistants : réponse complète"),
 ("v5.6 lane captions FR", "Relecture — conservateur·rice" in out["object-M1111160020167-fr"] and "Confirmation — chargé·e des droits" in out["object-M1111160020167-fr"] and "Voie 1" not in out["object-M1111160020167-fr"]),
 ("FR title", "File d'attente" in o), ("EN title", "Queue" in e and "Awaiting review" in e),
 ("EN kpi", "awaiting review" in e), ("status label FR", "À relire" in o), ("rights label EN", "Public domain" in e and "Deposit" in e and "In copyright" in e),
 ("provenance flag", "⚑" in o and "Saisie" in o), ("synthetic tag EN", "test object" in e), ("lang switch", "/lang/en?next=" in o and 'class="on"' in o),
 ("role label", "Conservateur·rice" in o and ">Curator<" in e), ("count badge", 'class="count">1<' in o),
 ("empty", "Aucun objet ne correspond." in out["objects-empty-fr"] and "No object matches." in out["objects-empty-en"]),
 ("pager", "page 1 / 11" in o and "page 1 of 11" in e),
]
d = out["object-M1111160020167-fr"]; de = out["object-M1111160020167-en"]
checks += [
 ("cartel", "La Vache qui s'abreuve (Hollstein 1)" in d and "Berchem" in d), ("diff current/proposed", "La Vache qui s'abreuve<" in d and 'class="cur">La Vache qui s\'abreuve (Hollstein 1)' in d),
 ("confidence meter", 'width:95%' in d and '40 %' in d and 'meter low' in d and 'meter high' in d), ("keywords joined", "vache · abreuvoir · paysage" in d),
 ("flags", "date impossible ou incohérente" in d), ("timeline labels FR", "Proposition de l'assistant" in d and "Objet enregistré" in d), ("timeline EN", "Assistant's proposal" in de and "Record imported" in de),
 ("ts format", "23 sept. 2026, 14:05 UTC" in d and "23 Sept 2026, 14:05 UTC" in de), ("holder line", "musée du Louvre" in d),
 ("pfield labels", "Titre d'affichage" in d and "Display title" in de), ("actions live", "Accepter et valider la notice" in d and "Accept and validate the record" in de),
 ("provenance notice", "Vigilance provenance" in out["object-000SC016040-fr"] and "Provenance watch" in out["object-000SC016040-en"]),
 ("no proposal", "n'a pas encore fait de proposition" in out["object-000SC016040-fr"] and "has not proposed anything" in out["object-000SC016040-en"]),
 ("welcome [74: rewritten on purpose - its header and its tab name the product, Lantern beside the Workbench, in French and English; "
  "the museum's mark and name stay in the header]",
  "Choisir un profil" in out["welcome-fr"] and "Choose a profile" in out["welcome-en"]
  and "<title>MNAR · Lantern · Espace de travail</title>" in out["welcome-fr"] and "<title>MNAR · Lantern · Workbench</title>" in out["welcome-en"]
  and '<span class="brand-sub">Lantern · Espace de travail curatorial</span>' in out["welcome-fr"]
  and '<span class="brand-sub">Lantern · Curatorial workbench</span>' in out["welcome-en"]
  and all('<span class="mark">MNAR</span><span class="brand-text"><span class="brand-name">Musée National des Arts Réunis</span>' in out[f"welcome-{l}"] for l in ("fr", "en"))),
 ("persona cards [74: rewritten on purpose - the sign-in page too: its header and its tab name Lantern beside the Workbench, in French and English]",
  out["persona-fr"].count('class="persona"') == 3 and "Rights Officer" in out["persona-en"]
  and "<title>MNAR · Lantern · Espace de travail</title>" in out["persona-fr"] and "<title>MNAR · Lantern · Workbench</title>" in out["persona-en"]
  and '<span class="brand-sub">Lantern · Espace de travail curatorial</span>' in out["persona-fr"]
  and '<span class="brand-sub">Lantern · Curatorial workbench</span>' in out["persona-en"]),
 ("html lang [74: rewritten on purpose - and a signed-in page's tab ends with the product's name beside the Workbench, in each language; "
  "the visitor page's templates never name it]",
  '<html lang="en" data-theme=' in e and '<html lang="fr" data-theme=' in o
  and re.search(r"<title>[^<]+ · MNAR · Lantern · Workbench</title>", e) is not None and re.search(r"<title>[^<]+ · MNAR · Lantern · Espace de travail</title>", o) is not None
  and not any("Lantern" in open(os.path.join(WB, "..", "visitor", "app", "templates", n), encoding="utf-8").read()
              for n in os.listdir(os.path.join(WB, "..", "visitor", "app", "templates")))),
]
# v5.15 — the provenance lane shows Trace's research
t1, t1e = out["object-TR-001-fr"], out["object-TR-001-en"]; t2e = out["object-TR-002-en"]; t3e = out["object-TR-003-en"]; t3j = out["object-TR-003-julien-en"]; t4e = out["object-TR-004-en"]
checks += [
 ("v5.15 lanes: Trace's watch raises the flag; a clean chain stays clear; a final deferral alone is clear; a reading OLDER than Trace's raising counts for nothing (flag again)",
  view["TR-001"]["lanes"]["prov"] == "flag" and ("prov", "Curator") in view["TR-001"]["lanes"]["next"] and view["TR-002"]["lanes"]["prov"] == "clear" and view["TR-003"]["lanes"]["prov"] == "clear" and view["TR-004"]["lanes"]["prov"] == "flag"),
 ("v5.15 fold: Trace's watch terms join the import's; the deferral is kept until a verified assessment; the research request is kept until Trace answers",
  view["TR-004"]["provenance_watch"] == ["mnr", "saisie"] and view["TR-001"]["provenance_watch"] == ["mnr", "saisie"] and view["TR-003"].get("provenance_deferred", {}).get("final") is True and view["TR-003"].get("research_requested", {}).get("reason") == "la source est revenue" and "provenance_deferred" not in view["TR-002"]),
 ("v5.15 the chain renders: one link per passage with years, kind, the source sentence, its source and its grade",
  'class="link grade-assuré kind-ownership' in t1e and "Collection Rosenval, Paris, jusqu'en 1938" in t1e and '<span class="years">1938</span>' in t1e and "1941–1950" in t1e and "national catalogue · musée X · M0500" in t1e and "museum's files · History" in t1e and ">assured<" in t1e and ">probable<" in t1e and ">incomplete<" in t1e and 'kind-gap_note' in t1e and ">noted gap<" in t1e),
 ("v5.15 the chain in French: grades and kinds in the museum's words", ">assuré<" in t1 and ">incomplet<" in t1 and ">lacune notée<" in t1 and "dossiers du musée · Historique" in t1 and "catalogue national · musée X · M0500" in t1),
 ("v5.15 summary, grade pill, the national record with its address and licence, the 1933–1945 badge with the watch terms, the gap line",
  "4 link(s) · 1 gap(s) · grade: incomplete" in t1e and 'class="pill grade grade-incomplet"' in t1e and "One record in the national catalogue matches this object" in t1e and 'href="https://www.pop.culture.gouv.fr/notice/joconde/M0500"' in t1e and "Licence Ouverte 2.0 — Ministère de la Culture" in t1e
  and "1933–1945 — a person must read this chain before the object is described publicly" in t1e and "watch terms found: <i>mnr, saisie</i>" in t1e and "1710 → 1938: 228 years without a trace" in t1e and "between the making and the first known owner" in t1e and "touches 1933–1945" in t1e and "the photograph's description was used in the search" in t1e),
 ("v5.15 Trace's own note in the reader's language", "A gap or a watch term touches 1933-1945" in t1e and "Une lacune ou un terme de vigilance touche 1933-1945" in t1),
 ("v5.15 the curator reads or flags Trace's finding (the same two buttons), and may ask the research again (quiet button)",
  'action="/objects/TR-001/provenance"' in t1e and "Read — no objection" in t1e and "Flag — blocks publication" in t1e and 'action="/objects/TR-001/research"' in t1e and "Try the research again" in t1e and 'class="btn ghost small" type="submit">↻ Try the research again' in t1e),
 ("v5.15 a clean chain: no flag, no read form, the 'no record' line, the gap listed, sources consulted shown [rewritten on purpose - 47]",
  'action="/objects/TR-002/provenance"' not in t2e and "National catalogue: no record of this object" in t2e and "1835 → 1902: 67 years without a trace" in t2e and "sources consulted: joconde — answered" in t2e and "Provenance watch" not in t2e),
 ("v5.15 a final deferral: the message, the unverified pill, the PROMINENT 'Try the research again', and the research request waiting",
  "Research deferred" in t3e and "the automatic retries are exhausted" in t3e and "unverified externally — the national catalogue could not be consulted this time" in t3e and 'class="actions research prominent"' in t3e and 'class="btn approve small" type="submit">↻ Try the research again' in t3e and "research asked again on 5 Oct 2026, 16:30 UTC" in t3e and "Trace answers within tens of seconds" in t3e and "joconde — did not answer — not consulted" in t3e),
 ("v5.15 a rights officer sees the chain but no provenance buttons", "Provenance research by Trace" in t3j and 'action="/objects/TR-003/research"' not in t3j and 'action="/objects/TR-003/provenance"' not in t3j),
 ("v5.15 a reading older than Trace's new watch: the flag is open again and the read form is offered, the old reading not shown as current",
  'action="/objects/TR-004/provenance"' in t4e and "Read — no objection" in t4e and "watch terms found: <i>mnr, saisie</i>" in t4e and 'class="btn approve" name="action" value="read"' in t4e),
 ("v5.15 timeline labels for Trace's events", "Provenance researched by Trace" in t1e and "Provenance research deferred" in t3e and "Provenance recherchée par Trace" in t1),
 ("v5.15 boards: research tiles and the national catalogue's availability from Trace's consultations",
  bb["museum"]["provenance"]["researched"] == 4 and bb["museum"]["provenance"]["with_national"] == 2 and bb["museum"]["provenance"]["deferred"] == 1 and bb["museum"]["provenance"]["source"] == {"answered": 3, "asked": 4, "down": 1, "last_outage": "2026-10-05T16:06:50Z"} and bb["museum"]["provenance"]["grades"] == {"incomplet": 2, "probable": 2} and bb["museum"]["provenance"]["flagged"] == 3),
 ("v5.15 boards render: the tiles carry their unit and a plain label [rewritten on purpose - 47]", "objects whose provenance Trace has researched" in out["boards-museum-en"] and "chains backed by a national-catalogue record" in out["boards-museum-en"] and "national catalogue: 3 answer(s) out of 4 consultation(s)" in out["boards-museum-en"] and "last outage: 5 Oct 2026, 16:06 UTC" in out["boards-museum-en"] and "grades of the chains: incomplete 2 · probable 2" in out["boards-museum-en"] and "catalogue national : 3 réponse(s) sur 4 consultation(s)" in out["boards-museum-fr"]),
 ("v5.15 every chain link carries a source sentence (no link without <q>)", t1e.count('<li class="link') == t1e.count('<q class="passage">') == 4),
]
# v5.16 — practical information through the same gate; the collection numbers keep information and the pool apart
i1, i1f, i24 = out["object-INFO-0001-en"], out["object-INFO-0001-fr"], out["object-INFO-0024-en"]
checks += [
 ("v5.16 an information entry: the badge with its category, the explanation, and the curator's 'Validate the information as written' (no proposal needed)",
  'class="pill info">practical information · hours</span>' in i1 and "no assistant's proposal" in i1 and 'action="/objects/INFO-0001/validate-information"' in i1 and "Validate the information as written" in i1 and "Valider l'information telle quelle" in i1f),
 ("v5.16 a validated, published, expired entry: no validate button, the expiry shown as expired", 'action="/objects/INFO-0024/validate-information"' not in i24 and "valid until 2026-09-13" in i24 and "expired — the guide no longer uses it" in i24),
 ("v5.16 the rights label for the museum's own text", "Museum's own text — publishable" in i1 and "Texte du musée — publiable" in i1f),
 ("v5.16 a rights officer sees no validate button on an information entry", 'action="/objects/INFO-0001/validate-information"' not in out["object-INFO-0001-julien-en"]),
 ("v5.16 boards: the collection counts objects only (12), information (2 entries · 1 published · 1 awaiting · 1 expired) and the pool (1) are counted apart",
  bb["museum"]["collection"]["objects"] == 13 and bb["museum"]["information"] == {"entries": 2, "published": 1, "awaiting_validation": 1, "expiring_30d": 0, "expired": 1} and bb["museum"]["pool"]["objects"] == 1),
 ("v5.16 boards render: the information section with plain labels and the pool line", "Practical information" in out["boards-museum-en"] and "entries registered" in out["boards-museum-en"] and "published (the guide answers from them)" in out["boards-museum-en"] and "1 objects of the hidden-answer test set (counted apart)" in out["boards-museum-en"] and "Informations pratiques" in out["boards-museum-fr"]),
]
# v5.17 — several national records: the curator says which
l2, l2f, l2j = out["object-TR-002-en"], out["object-TR-002-fr"], out["object-TR-002-julien-en"]; t4c = out["object-TR-004-en"]
checks += [
 ("v5.17 the candidates are listed under the lookup line with holder, reference, figures and a link, and a 'Use this record' button each (curator)",
  'class="candidates"' in l2 and "Which of these national records is this object?" in l2 and l2.count('name="national_ref"') == 3 and 'name="national_ref" value="M5037000813"' in l2 and "musée d'Orsay</b> · 000SC011019 · <span class=\"muted\">13.5 H ; 18.2 L ; 12 P · fonte, bronze, patine · groupe relié</span>" in l2 and 'href="https://www.pop.culture.gouv.fr/notice/joconde/M5037000813"' in l2 and l2.count("Use this record") == 3 and "C'est celle-ci" in l2f),
 ("v5.17 the choice is the curator's: a rights officer sees the list, no buttons, and the sentence saying so", 'class="candidates"' in l2j and 'name="national_ref"' not in l2j and "Choosing the record is the curator's." in l2j),
 ("v5.17 after the choice: the lookup line names who chose (person-marked tag) and the citation under the value says 'record chosen by Margaux Delaunay'",
  "record M0600 chosen by Margaux Delaunay" in t4c and 'class="tag tool  person"' in t4c and "record chosen by Margaux Delaunay" in t4c),
 ("v5.17 the request is recorded with the reference in the fold", (view["TR-004"].get("assistants_requested") or {}).get("national_ref") == "M0600"),
]
# v5.17.1 — the assistants at work: the page says so, hides the buttons that would ask twice, and refreshes itself
w = out["object-WK-001-en"]
checks += [
 ("v5.17.1 an open request: the working box names who asked and the chosen record, the page auto-refreshes, 'Use this record' and 'Ask again' are hidden; an answered request shows no box",
  view["WK-001"].get("assistants_working") is True and "The assistants are working on this object…" in w and "asked 6 Oct 2026, 10:05 UTC by Margaux Delaunay" in w and "national record M5037000813 chosen" in w
  and 'name="national_ref"' not in w and "Ask the assistants again" not in w and view["TR-004"].get("assistants_working") is False and 'class="working"' not in out["object-TR-004-en"]),
 ("v5.17.1 the research request shows the same working box in lane 3", "Trace is researching the provenance…" in out["object-TR-003-en"]),
]

# v5.18 - practical information's front door
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(WB)), "agents")); sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "..", "agents"))
import cachet_v0 as _cachet
from dataclasses import asdict as _asdict
_rec = ns["info_record"]("INFO-0030", {"category": "access", "title": "Accès", "title_en": "Access", "text_fr": "Entrée par la cour.", "text_en": "Entrance via the courtyard.", "valid_from": "", "valid_to": "2026-12-31", "location": ""}, "2026-10-07")
_mine = ns["r0_rights_payload"](_rec, "cachet")
_theirs = _asdict(_cachet.licences(_cachet.decide(_rec), _rec, True, None)) | {"rule_version": _cachet.RULE_VERSION, "decidedBy": "cachet", "attribution": _cachet.ATTRIBUTION_SYN}
_diff = sorted(k for k in set(_mine) | set(_theirs) if _mine.get(k) != _theirs.get(k))
info_evs = [{"objectId": "INFO-0030", "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-07T08:00:00Z", "actor": {"type": "person", "id": "claire@demo", "display": "Claire Moreau"}, "payload": {"ref": "INFO-0030", "record_type": "info", "category": "access", "isSynthetic": True}},
            {"objectId": "INFO-0030", "seq": 2, "type": "MetadataImported", "ts": "2026-10-07T08:00:01Z", "actor": {"type": "person", "id": "claire@demo", "display": "Claire Moreau"}, "payload": {"record": _rec, "source": "workbench-information", "scope": "PUBLIC-CANDIDATE", "record_type": "info", "category": "access", "valid_to": "2026-12-31", "isSynthetic": True, "rights_status": "NOT_CLEARED"}},
            {"objectId": "INFO-0030", "seq": 3, "type": "RightsDetermined", "ts": "2026-10-07T08:00:02Z", "actor": {"type": "person", "id": "claire@demo", "display": "Claire Moreau"}, "payload": _mine}]
_view, _per, _counts = fold(info_evs)
_r = _view["INFO-0030"]
checks += [
 ("v5.18.1 the form shows ONE language - the Workbench's: in English the title and text fields are the English ones and required, the French pair sits in a closed fold-out; in French the reverse; three required marks; categories labelled, not coded",
  'name="title_en" type="text" required' in out["information-en"] and 'name="text_en" rows="6" required' in out["information-en"] and '<details class="fold" >' in out["information-en"]
  and out["information-en"].index("<details") < out["information-en"].index('name="text_fr"') and "Also in French (optional)" in out["information-en"] and "Title (French)" not in out["information-en"]
  and 'name="title_fr" type="text" required' in out["information-fr"] and 'name="text_fr" rows="6" required' in out["information-fr"] and "Aussi en anglais (facultatif)" in out["information-fr"] and "Titre (français)" not in out["information-fr"]
  and out["information-en"].count('class="req"') == 3 and ">tickets and prices<" in out["information-en"] and ">billets et tarifs<" in out["information-fr"]
  and all(k in out["information-en"] for k in ('<option value="hours"', '<option value="about"', 'name="valid_to"', 'you validate the text as written', 'New practical information')) and "Nouvelle information pratique" in out["information-fr"]),
 ("v5.18.1 an entry written in English only is a complete entry: title and text are the English ones, lang 'en'; one written in French keeps French as the record text; the old 'title' field still works",
  ns["info_languages"]({"title_en": "Access", "text_en": "Via the courtyard."}) == ["en"] and ns["info_languages"]({"title_fr": "Accès", "text_fr": "Par la cour."}) == ["fr"] and ns["info_languages"]({"title_fr": "Accès"}) == []
  and ns["info_record"]("INFO-0031", {"category": "access", "title_en": "Access", "text_en": "Via the courtyard."}, "2026-10-07", "en") | {} == ns["info_record"]("INFO-0031", {"category": "access", "title_en": "Access", "text_en": "Via the courtyard."}, "2026-10-07", "en")
  and ns["info_record"]("INFO-0031", {"category": "access", "title_en": "Access", "text_en": "Via the courtyard."}, "2026-10-07", "en")["title"] == "Access"
  and ns["info_record"]("INFO-0031", {"category": "access", "title_en": "Access", "text_en": "Via the courtyard."}, "2026-10-07", "en")["lang"] == "en"
  and ns["info_record"]("INFO-0031", {"category": "access", "title_fr": "Accès", "text_fr": "Par la cour.", "title_en": "Access", "text_en": "Via the courtyard."}, "2026-10-07", "en")["title"] == "Accès"
  and ns["info_record"]("INFO-0031", {"category": "access", "title_fr": "Accès", "text_fr": "Par la cour.", "title_en": "Access", "text_en": "Via the courtyard."}, "2026-10-07", "en")["lang"] == "fr"
  and ns["info_record"]("INFO-0031", {"category": "access", "title": "Accès", "text_fr": "Par la cour."}, "2026-10-07")["title"] == "Accès"),
 ("v5.18.1 the record page shows the entry in the reader's language: INFO-0001 in English shows the English text, in French the French; an English-only entry read in French carries the one-line note; title_of follows the language",
  "The museum is open every day except Tuesday" in out["object-INFO-0001-en"] and "Le musée est ouvert tous les jours sauf le mardi" in out["object-INFO-0001-fr"] and "Le musée est ouvert tous les jours sauf le mardi" not in out["object-INFO-0001-en"]
  and ns["info_display"]({"record_type": "info", "lang": "en", "title": "Access", "description": "Via the courtyard.", "title_en": "Access", "description_en": "Via the courtyard."}, "fr")[1] == "info.lang.only_en"
  and ns["info_display"]({"record_type": "info", "title": "Accès", "description": "Par la cour."}, "en")[1] == "info.lang.only_fr"
  and ns["info_display"]({"record_type": "info", "title": "Accès", "description": "Par la cour.", "title_en": "Access", "description_en": "Via the courtyard."}, "en")[0]["title"] == "Access"
  and ns["info_display"]({"title": "Lion", "description": "x"}, "en") == ({"title": "Lion", "description": "x"}, None)
  and title_of({"objectId": "INFO-0031", "record": {"record_type": "info", "title": "Accès", "title_en": "Access"}}, "en") == "Access" and title_of({"objectId": "INFO-0031", "record": {"record_type": "info", "title": "Accès", "title_en": "Access"}}) == "Accès"
  and "practical information · hours" in out["object-INFO-0001-en"] and "information pratique · horaires" in out["object-INFO-0001-fr"]),
 ("v5.18 the queue shows the visitor-services officer her button and her lane chip", '/information/new' in out["objects-claire-en"] and "Practical information to validate" in out["objects-claire-en"] and "+ New practical information" in out["objects-claire-en"]),
 ("v5.18 the visitor-services officer's in-tray is the information lane; a curator keeps the cataloguing lane", intray_lane({"roles": ["VisitorServices"]}) == "info" and intray_lane({"roles": ["Curator"]}) == "cat"),
 (f"v5.18 rule R0 as the Workbench writes it equals the rights engine's decision field by field{' - DRIFT: ' + ', '.join(_diff) if _diff else ''}", not _diff),
 ("v5.18 a new information entry is an open action in the information lane (and in 'any'); its record type and category fold through; after validation it leaves the lane",
  ("info", "VisitorServices") in _r["lanes"]["next"] and lane_open(_r, "info") and lane_open(_r, "any") and _r.get("record_type", (_r.get("record") or {}).get("record_type")) == "info"
  and not lane_open(fold(info_evs + [{"objectId": "INFO-0030", "seq": 4, "type": "RecordValidated", "ts": "2026-10-07T08:05:00Z", "actor": {"type": "person", "id": "claire@demo", "display": "Claire Moreau"}, "payload": {"proposal_seq": None, "decision": "validated_as_imported", "record_after": _rec}}])[0]["INFO-0030"], "info")),
 ("v5.18 the next information reference follows the highest existing number", ns["_next_info_ref"]({"view": {"INFO-0001": {}, "INFO-0029": {}, "MNAR-1": {}}}) == "INFO-0030" and ns["_next_info_ref"]({"view": {}}) == "INFO-0001"),
]
# v5.19 - licences (E-05b): the register, the lane, the board, the form
_pd = {"rights_status": "PUBLIC_DOMAIN", "rule": "R4", "basis": {}, "needs_human": False, "escalate_to": None, "metadata_licence_code": "TEXT_PUBLISHABLE",
       "media_licence_code": "MEDIA_SEPARATE", "media_cleared": True, "rightsstatements_uri": "https://creativecommons.org/publicdomain/mark/1.0/", "rule_version": "cachet-policy-v0.3-2026-10-07", "exhibition_code": "EXHIBIT_FREE"}
_julien = {"type": "person", "id": "julien@demo", "display": "Julien Costa", "roles": ["RightsOfficer"]}
_cachet = {"type": "agent", "id": "cachet", "display": "Cachet"}
lic_evs = [{"objectId": "LIC-001", "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-07T09:00:00Z", "actor": {"type": "system", "id": "loader"}, "payload": {"ref": "LIC-001", "isSynthetic": False}},
           {"objectId": "LIC-001", "seq": 2, "type": "MetadataImported", "ts": "2026-10-07T09:00:01Z", "actor": {"type": "system", "id": "loader"}, "payload": {"record": {"title": "Paysage au moulin", "author": "Dupont, Jean (1801-1870)", "date": "1850", "has_image": True}, "scope": "PUBLIC"}},
           {"objectId": "LIC-001", "seq": 3, "type": "RightsDetermined", "ts": "2026-10-07T09:00:02Z", "actor": _cachet, "payload": _pd},
           {"objectId": "LIC-001", "seq": 4, "type": "LicenceRequested", "ts": "2026-10-07T10:00:00Z", "actor": _julien, "payload": {"requester": "Éditions du Nord", "organisation": "publisher", "use": "editorial", "format": "print", "territory": "france", "duration_months": 36, "purpose": "a monograph"}},
           {"objectId": "LIC-001", "seq": 5, "type": "LicenceAssessed", "ts": "2026-10-07T10:00:09Z", "actor": _cachet, "payload": {"tier": "RATE_CARD", "licence_code": "RATE-CARD-EDITORIAL", "fee_eur": 60.0, "currency": "EUR", "duration_months": 36, "territory": "france", "terms": "Licence non exclusive…", "terms_en": "Non-exclusive licence…", "reason": "Domaine public et photographie libre, usage éditorial.", "reason_en": "Public domain and an open photograph, an editorial use.", "needs_human": True, "issued_by_rule": False, "request_seq": 4, "rule_version": "licensing-policy-v0.1-2026-10-07"}},
           {"objectId": "LIC-001", "seq": 6, "type": "LicenceRequested", "ts": "2026-10-07T10:05:00Z", "actor": _julien, "payload": {"requester": "Lycée Voltaire", "use": "education", "format": "web", "territory": "france", "duration_months": 36}},
           {"objectId": "LIC-001", "seq": 7, "type": "LicenceAssessed", "ts": "2026-10-07T10:05:08Z", "actor": _cachet, "payload": {"tier": "OPEN_ACCESS", "licence_code": "OPEN-ACCESS-CC-BY-4.0", "fee_eur": 0.0, "terms": "Image libre…", "terms_en": "Image free to use…", "reason": "Accès ouvert.", "reason_en": "Open access.", "needs_human": False, "issued_by_rule": True, "request_seq": 6, "rule_version": "licensing-policy-v0.1-2026-10-07"}},
           {"objectId": "LIC-001", "seq": 8, "type": "LicenceIssued", "ts": "2026-10-07T10:05:08Z", "actor": _cachet, "payload": {"licence_id": "LIC-LIC-001-0008", "tier": "OPEN_ACCESS", "fee_eur": 0.0, "request_seq": 6, "issued_by_rule": True}}]
_lv, _lp, _lc = fold(events + lic_evs)
_L = _lv["LIC-001"]
_lq = ns["licence_requests"](_L)
_lb = ns["boards"](_lv, _lp, _lc)["museum"]["licensing"]
_v57 = dict(csrf="test-token", done=None, flash_error=None, rights_statuses=list(ns["DECISION_STATUSES"]), collection_statuses=ns["COLLECTION_STATUSES"])
def _licpage(lang, who, can_lic):
    return env.get_template("object.html").render(ctx(lang, who, rec=_L, record=_L.get("record") or {}, rec_status=_L.get("status"), proposals=[], source_museum=None, events=_lp.get("LIC-001", []),
                                                      title=title_of(_L, lang), lanes=_L["lanes"], rx=i18n.rights_texts(_L.get("rights_decision"), lang), can_cat=False, can_validate=False, can_rights=can_lic, can_prov=False,
                                                      can_collection=False, can_lic=can_lic, can_lic_request=True, licence_rows=_lq, licensable=_L.get("licensable"), **_v57))
_pj_en, _pj_fr, _pm_en = _licpage("en", {"name": "Julien Costa", "roles": ["RightsOfficer"]}, True), _licpage("fr", {"name": "Julien Costa", "roles": ["RightsOfficer"]}, True), _licpage("en", user, False)
_lf_en = env.get_template("licence.html").render(ctx("en", {"name": "Julien Costa", "roles": ["RightsOfficer"]}, rec=_L, title="Paysage au moulin", csrf="x", uses=ns["LICENCE_USES"], formats=ns["LICENCE_FORMATS"], territories=ns["LICENCE_TERRITORIES"], values={}, error=None))
_lf_fr = env.get_template("licence.html").render(ctx("fr", {"name": "Julien Costa", "roles": ["RightsOfficer"]}, rec=_L, title="Paysage au moulin", csrf="x", uses=ns["LICENCE_USES"], formats=ns["LICENCE_FORMATS"], territories=ns["LICENCE_TERRITORIES"], values={}, error=None))
_rows_j = sorted(_lv.values(), key=lambda r: title_of(r))
_obj_j = env.get_template("objects.html").render(ctx("en", {"name": "Julien Costa", "roles": ["RightsOfficer"], "upn": "julien@demo"}, rows=_rows_j, count=len(_rows_j), totals=totals, rights_totals=rights_totals, kpis=kpis, status="", q="", rights="", qs="", page=1, pages=1, start=0, title_of=title_of,
                                                      lane_totals={l: sum(1 for r in _lv.values() if lane_open(r, l)) for l in ("cat", "rights", "prov", "info", "lic")}, lane="", lanes_all=len(_rows_j), intray=False))
checks += [
 ("v5.19 licensable = public-domain text AND a clear photograph (media_cleared here): the object is licensable; the Berchem print (no cleared photograph) is not",
  _L.get("licensable") is True and not any(r.get("licensable") for k, r in _lv.items() if k != "LIC-001")),
 ("v5.19 the register: two requests; the editorial one assessed RATE_CARD at 60 EUR and waiting for a person; the education one issued by the assistant (open access) and not waiting",
  len(_lq) == 2 and _lq[0]["assessment"]["tier"] == "RATE_CARD" and _lq[0]["waits"] and not _lq[0]["decision"] and _lq[1]["decision"]["type"] == "LicenceIssued" and _lq[1]["decision"]["issued_by_rule"] and not _lq[1]["waits"]),
 ("v5.19 the lane: a rate-card request opens the 'lic' lane for the rights officer; the in-tray filter and the queue chip count it "
  "[66: rewritten on purpose - the chip says who the requests wait for, 'Licences waiting for the rights officer', not 'Licences to sign']",
  ("lic", "RightsOfficer") in _L["lanes"]["next"] and lane_open(_L, "lic") and "Licences waiting for the rights officer" in _obj_j
  and '>Licences waiting for the rights officer <b>1</b>' in _obj_j and "Licences to sign" not in _obj_j),
 ("v5.19 the record page, as the rights officer: the licensable pill, both requests, the assistant's tier and fee, the Sign / Decline form on the rate-card one, 'issued by the assistant' on the open one",
  "Licensable image" in _pj_en and "Éditions du Nord" in _pj_en and "rate card — to sign" in _pj_en and "Fee 60.00 €" in _pj_en and 'action="/objects/LIC-001/licence/4"' in _pj_en and "Sign the licence" in _pj_en
  and "Licence issued by the assistant (open access)" in _pj_en and "LIC-LIC-001-0008" in _pj_en and 'href="/objects/LIC-001/licence/new"' in _pj_en),
 ("v5.19 the same page in French", "Image concédable" in _pj_fr and "au barème — à signer" in _pj_fr and "Signer la licence" in _pj_fr and "Licence délivrée par l&#39;assistant (accès ouvert)" in _pj_fr),
 ("v5.19 a curator sees the register but no Sign button - the step is the rights officer's", "Éditions du Nord" in _pm_en and "Sign the licence" not in _pm_en and "decided by the Rights Officer" in _pm_en),
 ("v5.19 the request form renders in both languages with the uses, formats and territories labelled", "Image-use request" in _lf_en and ">editorial (book, press, documentary)<" in _lf_en and ">high resolution<" in _lf_en and ">European Union<" in _lf_en and "Register the request" in _lf_en
  and "Demande d&#39;utilisation d&#39;image" in _lf_fr and ">audiovisuel (film, télévision)<" in _lf_fr and "Enregistrer la demande" in _lf_fr),
 ("v5.19 the board's licensing section: 1 licensable (0 published), 2 requests, 1 awaiting signature, 1 open-access issued, 0 rate-card, fees 0, median hours computed "
  "[70: rewritten on purpose - the time to licence path by path: the assistant's 1 licence timed, none signed by a person yet; no overall median]",
  _lb["licensable"] == 1 and _lb["licensable_public"] == 0 and _lb["requests"] == 2 and _lb["waiting"] == 1 and _lb["issued_open"] == 1 and _lb["issued_card"] == 0 and _lb["fees_eur"] == 0.0
  and _lb["hours_by_assistant"] is not None and _lb["n_by_assistant"] == 1 and _lb["hours_by_person"] is None and _lb["n_by_person"] == 0 and "median_hours" not in _lb),
 ("v5.19 an information entry never shows the licences card", "lane-lic" not in out["object-INFO-0001-en"]),
 ("v5.19 the licence events the Workbench may write are the person's three; the assistant's two are not on its allow-list",
  all(t in ns["WORKBENCH_EVENTS"] for t in ("LicenceRequested", "LicenceIssued", "LicenceDeclined")) and not any(t in ns["WORKBENCH_EVENTS"] for t in ("LicenceAssessed", "LicenceRevoked"))),
]
# v5.20 - Maquette v0 (E-13b): the exhibitions-and-loans page, rendered from the same read model
sys.path.insert(0, os.path.join(WB, "app"))
import maquette as _mq
_mq.TARIFF_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "no-such-dir", "loan-tariff.json")   # G-36: the fictional tariff the checks pin
_plan_rows = _mq.shortlist("paysage vaches", list(view.values()), destination="Abu Dhabi", k=12, today=__import__("datetime").date(2026, 10, 7))
_plan_sum = _mq.summary(_plan_rows)
# v5.23: the dossier (one agreed value typed, one left blank) and the loans half, from the same read model
_first_ref = _plan_rows[0]["ref"] if _plan_rows else ""
_doss = _mq.dossier(_plan_rows, view, "Abu Dhabi", {_first_ref: "120000"})
_loans = _mq.loans_overview(list(view.values()), ns["loan_requests"] if "loan_requests" in ns else (lambda rec: []), today=__import__("datetime").date(2026, 10, 7))
_pk = dict(dossier=_doss, loans=_loans, can_loan_request=True, can_loan=True)
_plan_en = env.get_template("plan.html").render(ctx("en", user, rows=_plan_rows, summary=_plan_sum, theme="paysage vaches", destination="Abu Dhabi", k=12, domain="", year_from="", year_to="", title_of=title_of, active_tab="plan", maquette_version=_mq.VERSION, **_pk))
_plan_fr = env.get_template("plan.html").render(ctx("fr", user, rows=_plan_rows, summary=_plan_sum, theme="paysage vaches", destination="Abu Dhabi", k=12, domain="", year_from="", year_to="", title_of=title_of, active_tab="plan", maquette_version=_mq.VERSION, **_pk))
_plan_empty = env.get_template("plan.html").render(ctx("en", user, rows=[], summary=None, dossier=None, loans=_loans, can_loan_request=True, can_loan=True, theme="zzzz", destination="eu", k=12, domain="", year_from="", year_to="", title_of=title_of, active_tab="plan", maquette_version=_mq.VERSION))
_base_en = out["objects-en"]
checks += [
 ("v5.20 the shortlist finds the Berchem landscape with cows from the read model and says why (words / author)", any(r["ref"] == "M1111160020167" for r in _plan_rows) and all(r["why"] for r in _plan_rows)),
 ("v5.20 every row carries a feasibility with the condition note; a destination outside the EU adds the export flag to every row",
  all(any(x["code"] == "condition_unknown" for x in r["feasibility"]["reasons"]) for r in _plan_rows) and all(any(x["code"] == "export" for x in r["feasibility"]["reasons"]) for r in _plan_rows)),
 ("v5.20 the page renders in both languages: the summary line, the flags, the reasons, the CSV link, the nav tab for a curator [rewritten on purpose - 47]",
  "works proposed" in _plan_en and "feasible share" in _plan_en and "Can it travel?" in _plan_en and "/plan.csv?theme=" in _plan_en and ("conditional" in _plan_en or "ready (subject to condition)" in _plan_en)
  and "œuvres proposées" in _plan_fr and "Peut-elle voyager\u00a0?" in _plan_fr and 'href="/plan"' in _plan_en and "Exhibitions and loans" in _plan_en),
 ("v5.20 an empty result says so plainly", "No work matches" in _plan_empty),
 ("v5.20 a rights officer has no planning tab (curators and the head of collections do)", 'href="/plan"' not in out["object-M1111160020167-julien-en"] and 'href="/plan"' in out["objects-en"]),
 # v5.23 - what happens next: the dossier; the loans half; the nav order; no level code on the screen
 ("v5.23 the dossier follows the shortlist: paperwork per work from its conditions (export outside the EU on every travelling work, the rights holder where in copyright), condition report and loan agreement always",
  _doss["rows"] and all(("export" in [x["code"] for x in d["paperwork"]]) for d in _doss["rows"] if d["travels"]) and all(("agreement" in [x["code"] for x in d["paperwork"]] and "condition" in [x["code"] for x in d["paperwork"]]) for d in _doss["rows"] if d["travels"])),
 ("v5.23 the dossier's money is the museum's tariff, never a valuation: the premium exists only where a value was typed; the total adds fee, packing, condition report, the shared shipment and couriers, and the premium",
  _doss["rows"][0]["value"] == 120000.0 and _doss["rows"][0]["premium"] == 180.0 and all(d["premium"] is None for d in _doss["rows"][1:]) and _doss["missing_values"] == max(0, _doss["travelling"] - 1)
  and abs(_doss["rows"][0]["total"] - (_doss["rows"][0]["fee"] + _doss["rows"][0]["packing"] + _doss["rows"][0]["condition"] + _doss["rows"][0]["transport"] + _doss["rows"][0]["courier"] + 180.0)) < 0.01
  and abs(_doss["totals"]["total"] - sum(d["total"] for d in _doss["rows"])) < 0.01 and _doss["zone"] == "outside_eu"),
 ("v5.23 the page shows the dossier in both languages: the heading, the agreed-value inputs, the recalculate button, the totals row, the fictional tariff named, the link that registers the loan request prefilled with the destination",
  "What happens next" in _plan_en and 'name="v_' + _first_ref + '"' in _plan_en and "Recalculate with these values" in _plan_en and "Dossier total" in _plan_en and "fictional" in _plan_en
  and "/loan/new?country=Abu%20Dhabi" in _plan_en and "Et ensuite" in _plan_fr and "Valeur agréée" in _plan_fr and "Recalculer avec ces valeurs" in _plan_fr),
 ("v5.23 the assistant never values a work: the page says so and the value column is the curator's input", "never values a work" in _plan_en and "ne donne jamais de valeur" in _plan_fr),
 ("v5.23 the loans half of the tab renders in both languages, on the empty page too: requests to decide, loans agreed, works out on loan today",
  "Loans today" in _plan_en and "Requests to decide" in _plan_en and "Works out on loan today" in _plan_en and "Les prêts aujourd&#39;hui" in _plan_fr and "Loans today" in _plan_empty),
 ("v5.23 Exhibitions and loans sits before Dashboards in the navigation", _base_en.index('href="/plan"') < _base_en.index('href="/boards"')),
 ("v5.23 no level code on the planning screen (the voice rule): the eyebrow says what the assistant does", "level 1" not in _plan_en.lower() and "niveau 1" not in _plan_fr.lower() and "it never writes" in _plan_en),
]
# v5.21 - a loan is a status, not a disappearance: ON_LOAN keeps the record public and in the queues; the page says where the work is
_loan_ev = {"objectId": "LIC-001", "seq": 9, "type": "ObjectStatusChanged", "ts": "2026-10-07T12:00:00Z", "actor": _julien,
            "payload": {"collection_status": "ON_LOAN", "previous_status": "IN_COLLECTION", "reason": "exposition partenaire", "keep_public": True, "borrower": "Rijksmuseum", "venue": "Rijksmuseum", "city": "Amsterdam", "country": "Pays-Bas", "loan_from": "2026-11-02", "until": "2027-02-14", "agreement": "PRT-2026-014"}}
_lv2, _lp2, _lc2 = fold(events + lic_evs + [_loan_ev])
_L2 = _lv2["LIC-001"]
_pl = env.get_template("object.html").render(ctx("en", user, rec=_L2, record=_L2.get("record") or {}, rec_status=_L2.get("status"), proposals=[], source_museum=None, events=_lp2.get("LIC-001", []),
                                                 title=title_of(_L2, "en"), lanes=_L2["lanes"], rx=i18n.rights_texts(_L2.get("rights_decision"), "en"), can_cat=True, can_validate=True, can_rights=False, can_prov=True,
                                                 can_collection=True, can_lic=False, can_lic_request=True, licence_rows=ns["licence_requests"](_L2), licensable=_L2.get("licensable"), **_v57))
_mq_loan = _mq.feasibility(_L2, "eu", __import__("datetime").date(2026, 10, 7))
checks += [
 ("v5.21 ON_LOAN is a status with the loan's facts folded in; the object is NOT gone: it keeps its lanes and is not counted as left",
  (_L2.get("collection") or {}).get("collection_status") == "ON_LOAN" and (_L2.get("collection") or {}).get("until") == "2027-02-14" and not _L2["lanes"]["gone"]
  and ns["boards"](_lv2, _lp2, _lc2)["museum"]["collection"]["on_loan"] == 1),
 ("v5.21 the record page says on loan to whom, where and until when, and that the record stays public; the status form offers ON_LOAN with the loan fields",
  "On loan to Rijksmuseum (Amsterdam Pays-Bas) until 2027-02-14" in _pl and "PRT-2026-014" in _pl and "the record stays public" in _pl and 'name="borrower"' in out["object-M1111160020167-en"] and ">On loan — away from the museum, public record kept<" in out["object-M1111160020167-en"]),
 ("v5.21 Maquette says NO for a work on loan, with the return date", _mq_loan["flag"] == "NO" and "2027-02-14" in _mq_loan["reasons"][0]["en"]),
 ("v5.21 a loan never withdraws a published record (keep_public is forced for ON_LOAN by the route; the fold leaves the status PUBLISHED)", _L2.get("status") != "WITHDRAWN"),
]
# v5.22 - loan requests (E-21, second half): a partner's request, Maquette's live view, the decision in the person's name
_loan_req = {"objectId": "LIC-001", "seq": 9, "type": "LoanRequested", "ts": "2026-10-07T12:00:00Z", "actor": user | {"upn": "margaux@demo"},
             "payload": {"borrower": "Rijksmuseum", "venue": "", "city": "Amsterdam", "country": "Pays-Bas", "loan_from": "2026-11-02", "until": "2027-02-14", "exhibition": "Paysages du Nord", "purpose": ""}}
_lv3, _lp3, _lc3 = fold(events + lic_evs + [_loan_req])
_L3 = _lv3["LIC-001"]; _lr = ns["_loan_rows_with_feasibility"](_L3)
_pl3 = env.get_template("object.html").render(ctx("en", user, rec=_L3, record=_L3.get("record") or {}, rec_status=_L3.get("status"), proposals=[], source_museum=None, events=_lp3.get("LIC-001", []),
                                                  title=title_of(_L3, "en"), lanes=_L3["lanes"], rx=i18n.rights_texts(_L3.get("rights_decision"), "en"), can_cat=True, can_validate=True, can_rights=False, can_prov=True,
                                                  can_collection=True, can_lic=False, can_lic_request=True, licence_rows=ns["licence_requests"](_L3), licensable=_L3.get("licensable"), can_loan=True, can_loan_request=True, loan_rows=_lr, **_v57))
_agreed = {"objectId": "LIC-001", "seq": 10, "type": "LoanAgreed", "ts": "2026-10-07T12:30:00Z", "actor": user | {"upn": "margaux@demo"}, "payload": {"request_seq": 9, "borrower": "Rijksmuseum", "country": "Pays-Bas", "until": "2027-02-14", "feasibility": {"flag": "GO", "codes": ["condition_unknown"]}, "note": ""}}
_lv4, _lp4, _lc4 = fold(events + lic_evs + [_loan_req, _agreed])
_lf = env.get_template("loan.html").render(ctx("fr", user, rec=_L3, title="Paysage au moulin", csrf="x", values={}, error=None, feas=_mq.feasibility(_L3, "eu")))
checks += [
 ("v5.22 a loan request opens the 'loan' lane for the head of collections; the register shows it waiting with Maquette's live view (CONDITIONAL here: the fixture is not yet validated - the assistant says so)",
  ("loan", "HeadOfCollections") in _L3["lanes"]["next"] and lane_open(_L3, "loan") and len(_lr) == 1 and _lr[0]["waits"] and _lr[0]["feasibility"]["flag"] == "CONDITIONAL"
  and [x["code"] for x in _lr[0]["feasibility"]["reasons"]] == ["not_validated", "condition_unknown"]),
 ("v5.22 the page: the partner, the dates, the exhibition, the assistant's view, Agree / Decline for a curator (the head of collections in the demonstration)",
  "Rijksmuseum" in _pl3 and "2026-11-02 → 2027-02-14" in _pl3 and "Paysages du Nord" in _pl3 and "Assistant&#39;s view" in _pl3 and 'action="/objects/LIC-001/loan/9"' in _pl3 and "Agree the loan" in _pl3),
 ("v5.22 once agreed, the lane closes, the register shows the decision with the view the person saw, and the board counts it",
  not lane_open(_lv4["LIC-001"], "loan") and ns["loan_requests"](_lv4["LIC-001"])[0]["decision"]["type"] == "LoanAgreed"
  and {k: v for k, v in ns["boards"](_lv4, _lp4, _lc4)["museum"]["partnerships"].items() if k in ("requests", "waiting", "agreed", "declined", "feasible_decided", "on_loan")} == {"requests": 1, "waiting": 0, "agreed": 1, "declined": 0, "feasible_decided": 1, "on_loan": 0}   # v5.40: + the money keys (their own block)
  and ns["boards"](_lv4, _lp4, _lc4)["museum"]["partnerships"]["terms_missing"] == 1 and ns["boards"](_lv4, _lp4, _lc4)["museum"]["partnerships"]["money_tile"] is None),
 ("v5.22 the loan request form renders in French with the assistant's view beside it", "Demande de prêt" in _lf and "Institution emprunteuse" in _lf and "Avis de l&#39;assistant" in _lf and "Enregistrer la demande" in _lf),
 ("v5.22 the board renders the Loans and partnerships section", "Loans and partnerships" in env.get_template("boards.html").render(ctx("en", user, board=ns["boards"](_lv4, _lp4, _lc4), which="museum", museum=ns["boards"](_lv4, _lp4, _lc4)["museum"], operator=ns["boards"](_lv4, _lp4, _lc4)["operator"], active_tab="boards", insights_url="", version="t"))),
 ("v5.24.1 the board's visitor box tells the truth: in service since 6 October 2026 in both languages, the 'not in service yet' sentence gone, the counts-in-the-operator-view line present (Alex, 12 Oct: the boards must follow the features that go live)",
  "in service since 6 October 2026" in out["boards-museum-en"] and "en service depuis le 6 octobre 2026" in out["boards-museum-fr"]
  and "not in service yet" not in out["boards-museum-en"] and "pas encore en service" not in out["boards-museum-fr"]
  and "operator view" in out["boards-museum-en"] and ns["boards"]({}, {}, {})["museum"]["visitors"]["since"] == "2026-10-06"),
 ("v5.22 the person's loan events are on the Workbench's allow-list; no 'LoanAssessed' exists anywhere (the feasibility is derived, never stored in the assistant's name)",
  all(t in ns["WORKBENCH_EVENTS"] for t in ("LoanRequested", "LoanAgreed", "LoanDeclined")) and "LoanAssessed" not in ns["WORKBENCH_EVENTS"]),
]
# v5.23 - the loans overview over the three loan views: a request waiting (with the assistant's view), a loan agreed, a work out on loan
_ov_wait = _mq.loans_overview(list(_lv3.values()), ns["loan_requests"], today=__import__("datetime").date(2026, 10, 7))
_ov_agreed = _mq.loans_overview(list(_lv4.values()), ns["loan_requests"], today=__import__("datetime").date(2026, 10, 7))
_ov_out = _mq.loans_overview(list(_lv2.values()), ns["loan_requests"], today=__import__("datetime").date(2026, 10, 7))
_ov_page = env.get_template("plan.html").render(ctx("en", user, rows=[], summary=None, dossier=None, loans=_mq.loans_overview(list(_lv2.values()), ns["loan_requests"]), can_loan_request=True, can_loan=True, theme="", destination="eu", k=10, domain="", year_from="", year_to="", title_of=title_of, active_tab="plan", maquette_version=_mq.VERSION))
checks += [
 ("v5.23 loans overview: a partner's request waiting carries the assistant's view computed now; once agreed it moves to 'agreed, departure to come'; a work ON_LOAN is 'out today' with the borrower and the return date",
  len(_ov_wait["waiting"]) == 1 and _ov_wait["waiting"][0]["feasibility"]["flag"] in ("GO", "CONDITIONAL", "NO") and _ov_wait["waiting"][0]["borrower"] == "Rijksmuseum"
  and len(_ov_agreed["agreed"]) == 1 and not _ov_agreed["waiting"] and len(_ov_out["on_loan"]) == 1 and _ov_out["on_loan"][0]["until"] == "2027-02-14"),
 ("v5.23 the page lists the work out on loan with where and until when", "Rijksmuseum" in _ov_page and "2027-02-14" in _ov_page),
]

# ---------------------------------------------------------------- v5.24 (9 Oct 2026, E-23): one consent per depositor - its screens went in v5.28 (13 Oct 2026)
julien = {"name": "Julien Costa", "roles": ["RightsOfficer"], "mode": "simulated"}
checks_consent = []
_rec_c = {"objectId": "D1", "status": "PROPOSED", "record": {"title": "Vase de jardin", "legal_status": "dépôt du musée du Louvre", "deposit_consent": {"reference": "MNAR-DEP-2026-003", "letter_date": "2026-09-12", "scope": "texts"}},
          "deposit_consent": {"reference": "MNAR-DEP-2026-003", "letter_date": "2026-09-12", "scope": "texts", "ts": "2026-10-09T09:00:00Z", "actor": {"type": "person", "display": "Julien Costa", "roles": ["RightsOfficer"]}},
          "rights_decision": {"rights_status": "PUBLIC_DOMAIN", "rule": "R4", "rule_version": "cachet-policy-v0.4-2026-10-09", "ts": "2026-10-09T09:01:00Z", "actor": {"type": "agent", "display": "Cachet"}, "basis": {"deposit_consent": {"reference": "MNAR-DEP-2026-003"}}, "note": "Dépôt : consentement du déposant enregistré.", "note_en": "Deposit: the depositor's consent is on file."},
          "proposals": [], "lanes": {"cat": "waiting", "rights": "done", "prov": "none"}}
out["object-consent-en"] = env.get_template("object.html").render(ctx("en", julien, rec=_rec_c, record=_rec_c["record"], rec_status="PROPOSED", proposals=[], source_museum=None, events=[], title="Vase de jardin", info_note=None,
                                                                 lanes=_rec_c["lanes"], rx=i18n.rights_texts(_rec_c["rights_decision"], "en"), csrf="tok", done=None, flash_error=None, prov=None, history=[], feas=None, licences=None, loan=None, plan_hint=None))
# ---------------------------------------------------------------- v5.25: busy buttons, the loan request with its dossier
_base_src = open(os.path.join(WB, 'app', 'templates', 'base.html'), encoding='utf-8').read()
checks_consent.append(("v5.25 every posting form shows it is working and cannot be sent twice (Alex: 'a user will easily press 20 times') - the label in the reader's language, the pressed button keeps its value",
                       'data-working="Working…"' in out["objects-en"] and "f.dataset.sent === '1'" in _base_src and "aria-busy" in _base_src and "setTimeout(function () { b.disabled = true; }, 0)" in _base_src
                       and ".is-busy" in _base_src and "prefers-reduced-motion" in _base_src))
checks_consent.append(("v5.25 the dossier has a 'Register the loan request for these works' form: one request for the selection, the server recomputes the costs (only the agreed values travel), the button says how many works and the total",
                       'action="/plan/loan"' in _plan_en and "Register the loan request for these works" in _plan_en and "Register the request — " in _plan_en and ('name="v_' + _first_ref + '" value="120000"') in _plan_en
                       and 'name="borrower" required' in _plan_en and 'name="csrf"' in _plan_en and "Enregistrer la demande de prêt pour ces œuvres" in _plan_fr and 'action="/plan/loan"' not in _plan_empty))
_dq = {"objectId": "X1", "status": "PUBLISHED", "record": {"title": "Paysage aux vaches"}, "loans": {"events": [{"type": "LoanRequested", "seq": 7, "ts": "2026-10-12T13:00:00Z", "actor": {"type": "person", "display": "Margaux Delaunay"},
       "borrower": "Rijksmuseum", "country": "Pays-Bas", "exhibition": "Daura", "dossier_id": "DOS-20261012-130000",
       "dossier": {"works": [{"ref": "X1", "title": "Paysage aux vaches", "total": 1850.0}, {"ref": "X2", "title": "Fruits ; Nature morte", "total": 1250.0}], "totals": {"total": 3100.0}},
       "this_work": {"fee": 600.0, "packing": 400.0, "condition": 150.0, "transport": 500.0, "courier": 200.0, "value": None, "premium": None, "total": 1850.0}}], "requests": 1, "open": 1}}
_lq = ns["loan_requests"](_dq)
_ov = _mq.loans_overview([_dq], ns["loan_requests"], today=__import__("datetime").date(2026, 10, 12))
checks_consent.append(("v5.25 a loan request carries its dossier - the register and the planning overview read the dossier's id, its works and its total",
                       _lq[0]["dossier_id"] == "DOS-20261012-130000" and len(_lq[0]["dossier"]["works"]) == 2 and _lq[0]["this_work"]["total"] == 1850.0
                       and _ov["waiting"][0]["dossier_id"] == "DOS-20261012-130000" and _ov["waiting"][0]["dossier_n"] == 2 and _ov["waiting"][0]["dossier_total"] == 3100.0))
_pl_blank = env.get_template("plan.html").render(ctx("en", user, rows=[], summary=None, dossier=None, loans=_ov, can_loan_request=True, can_loan=True, theme="", destination="eu", k=12, domain="", year_from="", year_to="", title_of=title_of, active_tab="plan", maquette_version=_mq.VERSION))
# v5.40.3: a period alone is a search - its empty result says so; a year typed in the theme shows the period searched
_py_en = env.get_template("plan.html").render(ctx("en", user, rows=[], summary=None, dossier=None, loans=_ov, can_loan_request=True, can_loan=True, theme="", destination="eu", k=12, domain="", year_from="1600", year_to="1610", title_of=title_of, active_tab="plan", maquette_version=_mq.VERSION))
_pt_en = env.get_template("plan.html").render(ctx("en", user, rows=[], summary=None, dossier=None, loans=_ov, can_loan_request=True, can_loan=True, theme="1600", destination="eu", k=12, domain="", year_from="", year_to="", title_of=title_of, active_tab="plan", maquette_version=_mq.VERSION, theme_period=(1575, 1625)))
_pt_fr = env.get_template("plan.html").render(ctx("fr", user, rows=[], summary=None, dossier=None, loans=_ov, can_loan_request=True, can_loan=True, theme="1600", destination="eu", k=12, domain="", year_from="", year_to="", title_of=title_of, active_tab="plan", maquette_version=_mq.VERSION, theme_period=(1575, 1625)))
checks_consent.append(("v5.40.3 a period alone is a search: with no theme and no work in 1600-1610 the page says 'No work matches'; with neither theme nor years nor domain it says nothing; a year typed in the theme shows the period searched, in both languages, and the label asks for a year [rewritten on purpose - 47]",
                       "No work matches" in _py_en and "No work matches" not in _pl_blank and "Period searched: 1575–1625 (from the year in the theme" in _pt_en
                       and "Période cherchée : 1575–1625" in _pt_fr and "Period searched" not in _py_en and "technique, year…" in _py_en))
_pl = env.get_template("plan.html").render(ctx("en", user, rows=[], summary=None, dossier=None, loans=_ov, can_loan_request=True, can_loan=True, theme="", destination="eu", k=12, domain="", year_from="", year_to="", title_of=title_of, active_tab="plan", maquette_version=_mq.VERSION,
                                                flash_ok=i18n.t("en", "plan.req.done", id="DOS-20261012-130000", n=2, total="3,100"), flash_error=None))
checks_consent.append(("v5.25 the planning page says what was registered and lists the waiting request with its dossier - id, number of works, total",
                       "Loan request DOS-20261012-130000 registered for 2 work(s) — total 3,100 €" in _pl and "dossier DOS-20261012-130000 · 2 work(s) · total 3100 €" in _pl))
_q1 = dict(_lq[0], feasibility=None)
_od = env.get_template("object.html").render(ctx("en", julien, rec=_rec_c, record=_rec_c["record"], rec_status="PROPOSED", proposals=[], source_museum=None, events=[], title="Paysage aux vaches", info_note=None,
                                             lanes=_rec_c["lanes"], rx=i18n.rights_texts(_rec_c["rights_decision"], "en"), csrf="tok", done=None, flash_error=None, prov=None, history=[], feas=None, licences=None, loan=None, plan_hint=None, loan_rows=[_q1]))
checks_consent.append(("v5.25 the object's loan lane shows the dossier it came with - the dossier line with the total, this work's costs line by line, the works of the dossier (the others linked)",
                       "Dossier DOS-20261012-130000 · 2 work(s) · total 3100 € (this work: 1850 €)" in _od and "loan fee 600 €" in _od and "packing and condition report 550 €" in _od and "transport and courier 700 €" in _od
                       and "agreed value not entered" in _od and 'href="/objects/X2#lane-loan"' in _od and "The works in the dossier" in _od))
# ---------------------------------------------------------------- v5.26: the boards follow the features that went live
_resp = {"tables": [{"name": "PrimaryResult", "columns": [{"name": n, "type": "long"} for n in ("Answered", "Refused", "Languages", "P50_ms", "Useful", "Thumbs")],
                     "rows": [[44, 6, 12, 2800.0, 9, 11]]}]}
_vcs = ns["visitor_counts_from"](_resp, 7)
_empty = {"tables": [{"columns": _resp["tables"][0]["columns"], "rows": [[0, 0, 0, None, 0, 0]]}]}
_os_saved = os.environ.pop("VISITOR_LOG_WORKSPACE_ID", None)
checks_consent.append(("v5.26 the guide's counts: the one row of the journal query becomes the box's numbers; no table, no question or no setting -> nothing shown (and no call made)",
                       _vcs == {"days": 7, "answered": 44, "refused": 6, "questions": 50, "answered_pct": 88.0, "languages": 12, "p50_s": 2.8, "useful": 9, "thumbs": 11,
                               "p95_s": 0.0, "reasons": [], "langs": []}
                       and ns["visitor_counts_from"]({"tables": []}) is None and ns["visitor_counts_from"](_empty) is None and ns["visitor_counts_from"](None) is None
                       and ns["visitor_counts"]() is None and "ca-visitor-museum-demo-frc" in ns["VISITOR_COUNTS_KQL"] and "AnswerServed" in ns["VISITOR_COUNTS_KQL"]
                       and "{VISITOR_APP}" not in ns["VISITOR_COUNTS_KQL"] and "Log_s has 'answerId'" in ns["VISITOR_COUNTS_KQL"]))
if _os_saved is not None: os.environ["VISITOR_LOG_WORKSPACE_ID"] = _os_saved
_bb0 = ns["boards"]({}, {}, {})
_bb0["museum"]["visitors"]["counts"] = _vcs; _bb0["museum"]["visitors"]["url"] = "https://visitor.example/"
_vh = env.get_template("boards.html").render(ctx("en", user, board=_bb0, which="museum", museum=_bb0["museum"], operator=_bb0["operator"], active_tab="boards", insights_url="", version="t"))
_vhf = env.get_template("boards.html").render(ctx("fr", user, board=_bb0, which="museum", museum=_bb0["museum"], operator=_bb0["operator"], active_tab="boards", insights_url="", version="t"))
checks_consent.append(("v5.26 the visitor box shows the guide's own numbers when they are there - answered, the share settled alone, languages, median seconds (units in the value), the thumbs line, the link - and drops the 'counted in the operator view' sentence",
                       'id="visitor-counts"' in _vh and "<b>44</b>" in _vh and "<b>88.0 %</b>" in _vh and "<b>12</b>" in _vh and "<b>2.8 s</b>" in _vh
                       and "questions the guide answered (last 7 days)" in _vh and "9 of the 11 visitors who rated an answer found it useful." in _vh
                       and 'href="https://visitor.example/"' in _vh and "they join this board as soon as the reading role is granted" not in _vh and "<b></b>" not in _vh
                       and "questions auxquelles le guide a répondu (7 derniers jours)" in _vhf and "dès que le rôle de lecture est accordé" not in _vhf))
# ---------------------------------------------------------------- v5.27 (12 Oct 2026; Alex: "the dashboards are starting to look shoddy again -
# the visitors piece had the number on one line and the % symbol on the line below"; and no visitor figures on the operator tab)
_resp2 = {"tables": [{"name": "PrimaryResult", "columns": [{"name": n, "type": t} for n, t in (("Answered", "long"), ("Refused", "long"), ("Languages", "long"),
          ("P50_ms", "real"), ("P95_ms", "real"), ("Useful", "long"), ("Thumbs", "long"), ("Reasons", "dynamic"), ("Langs", "dynamic"))],
          "rows": [[44, 6, 12, 2800.0, 6100.0, 9, 11, '{"not_in_records": 3, "off_corpus": 2, "judgement": 1}', {"fr": 17, "en": 17, "de": 2}]]}]}
_vo = ns["visitor_counts_from"](_resp2, 7)
checks_consent.append(("v5.27 the journal row carries the slow end, the refusals by reason and the languages (dynamic columns read as JSON text or as objects)",
                       _vo["p95_s"] == 6.1 and _vo["reasons"] == [("not_in_records", 3), ("off_corpus", 2), ("judgement", 1)] and _vo["langs"] == [("en", 17), ("fr", 17), ("de", 2)]
                       and "P95_ms = percentile(Ms, 95)" in ns["VISITOR_COUNTS_KQL"] and "make_bag(bag_pack(Reason, n))" in ns["VISITOR_COUNTS_KQL"]))
_bbo = ns["boards"]({}, {}, {})
_bbo["operator"]["visitors"] = _vo
_oh = env.get_template("boards.html").render(ctx("en", user, board=_bbo, which="operator", museum=_bbo["museum"], operator=_bbo["operator"], active_tab="boards", insights_url="https://portal.azure.com/#workbook", version="t"))
_ohf = env.get_template("boards.html").render(ctx("fr", user, board=_bbo, which="operator", museum=_bbo["museum"], operator=_bbo["operator"], active_tab="boards", insights_url="https://portal.azure.com/#workbook", version="t"))
_bbn = ns["boards"]({}, {}, {})
_on = env.get_template("boards.html").render(ctx("en", user, board=_bbn, which="operator", museum=_bbn["museum"], operator=_bbn["operator"], active_tab="boards", insights_url="", version="t"))
checks_consent.append(("v5.27 the operator tab has the visitor guide: questions, share answered alone, median and slow-end seconds, declined - units in the value - why it declined in plain words, the languages; FR too; without the setting it says what turns it on [rewritten on purpose - 47]",
                       'id="visitor-guide-ops"' in _oh and "The visitor guide" in _oh and "questions (last 7 days)" in _oh and "<b>50</b>" in _oh and "<b>88.0 %</b>" in _oh
                       and "<b>2.8 s</b>" in _oh and "<b>6.1 s</b>" in _oh and "Why the guide declined" in _oh and "not in the records <b>3</b>" in _oh
                       and "a judgement (value, authenticity, taste) <b>1</b>" in _oh and "FR <b>17</b>" in _oh and "<b></b>" not in _oh
                       and "Le guide des visiteurs" in _ohf and "Pourquoi le guide a refusé" in _ohf and "pas dans les notices <b>3</b>" in _ohf
                       and 'id="visitor-guide-ops"' in _on and "allows this page to read the guide" in _on and "<b></b>" not in _on))
_css = open(os.path.join(WB, "app", "static", "workbench.css"), encoding="utf-8").read()
_kb = _css[_css.index(".kpi b{"):_css.index("}", _css.index(".kpi b{"))]
checks_consent.append(("v5.27 a number never splits from its unit (the tile's value does not wrap) and the museum board's last three sections run full width (no half-width grid)",
                       "white-space:nowrap" in _kb and '<div class="two">' not in out["boards-museum-en"]))
# ---------------------------------------------------------------- v5.28 (13 Oct 2026): deposits as Cachet v0.5 handles them (ADR-011, amendment of 13 Oct)
import asyncio
import cachet_v0 as _cachet_v0                                 # the rights rule itself (the name _cachet above now holds an actor)
_who = {"name": "Julien Costa", "upn": "julien@demo", "roles": ["RightsOfficer"], "mode": "simulated"}
def _raise(request, ref, ex): raise ex
_dr = dict(ns, Request=object, Form=lambda *a, **k: None, RedirectResponse=lambda *a, **k: None, require_user=lambda request: _who, _check=lambda *a: None,
           lang_of=lambda request: "en", _redirect_done=lambda ref, code: code, _fail=_raise)
exec(src[src.index('async def decide_rights('):src.index('@app.post("/objects/{ref}/provenance")')], _dr)   # the route as written; the session and the ledger stubbed
def _post(rec, action="confirm", status="", reason=""):
    """One press of Confirm, or of Decide again with a status and a reason: the RightsDetermined payload written (None if refused) and the banner."""
    written, req = [], type("Req", (), {"session": {}})()
    _dr.update(read_model=lambda force=False: {"view": {rec["objectId"]: rec}}, write_event=lambda ref, etype, payload, user, refresh=True: written.append(payload))
    asyncio.run(_dr["decide_rights"](req, rec["objectId"], action=action, status=status, reason=reason, csrf="t"))
    return (written[0] if written else None), req.session.get("flash_error")
def _person(rec, action="confirm", status="", reason=""):
    return _post(rec, action, status, reason)[0]
def _in_step(r):
    """The Workbench's mirror applied to the rule's decision without the deposit gives exactly the rule's decision with it."""
    base, rule = (_cachet_v0.licences(d, r, False, None) for d in (_cachet_v0._decide(r), _cachet_v0.decide(r)))
    mine = ns["licence_codes"](ns["keep_deposit"]({"rights_status": base.rights_status, "basis": dict(base.basis), "note": base.note, "note_en": base.note_en}, r), r)
    return {k: mine[k] for k in ("basis", "note", "note_en", "exhibition_code")} == {"basis": rule.basis, "note": rule.note, "note_en": rule.note_en, "exhibition_code": rule.exhibition_code}
_dep = {"inventory": "RF 9301", "title": "Lion au serpent", "author": "BARYE Antoine-Louis (1795-1875)", "date": "1835", "legal_status": "propriété de l'Etat ; dépôt du musée du Louvre 1937"}
_rule = _cachet_v0.licences(_cachet_v0.decide(_dep), _dep, False, "musée du Louvre")
_dep_note = _rule.note[len(_cachet_v0._decide(_dep).note):], _rule.note_en[len(_cachet_v0._decide(_dep).note_en):]   # the deposit sentences the rule adds
_dep_evs = [{"objectId": "DEP-001", "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-13T08:00:00Z", "actor": "loader", "payload": {"inventory": "RF 9301", "museum": "MNAR"}},
            {"objectId": "DEP-001", "seq": 2, "type": "MetadataImported", "ts": "2026-10-13T08:00:01Z", "actor": "loader", "payload": {"record": _dep, "scope": "public"}},
            {"objectId": "DEP-001", "seq": 3, "type": "RightsDetermined", "ts": "2026-10-13T08:00:02Z", "actor": {"type": "agent", "id": "cachet", "display": "Cachet"},
             "payload": _asdict(_rule) | {"rule_version": _cachet_v0.RULE_VERSION, "decidedBy": "cachet"}}]
_D = fold(_dep_evs)[0]["DEP-001"]
_confirmed, _again = _person(_D), _person(_D, "override", "IN_COPYRIGHT", "Attribution à revoir.")
_after = fold(_dep_evs + [{"objectId": "DEP-001", "seq": 4, "type": "RightsDetermined", "ts": "2026-10-13T08:05:00Z", "actor": _julien, "payload": _confirmed}])[0]["DEP-001"]
_plain = _person(view["M1111160020167"])
_info_again = _person(view["INFO-0001"], "override", "LICENSED_PUBLIC", "Horaires revus.")
_variants = [_dep, {"title": "Buste", "author": "anonyme", "date": "1650", "deposit": "Dépôt du Musée du Louvre"},
             {"title": "Coupe", "author": "Dupont, Jean (1801-1870)", "legal_status": "depot", "deposit": "dépôt   de l'Etat (FNAC)  1952 ; convention renouvelée"},
             {"title": "Horaires", "record_type": "info", "legal_status": "dépôt"}, {"title": "Paysage", "author": "Dupont, Jean (1801-1870)", "legal_status": "propriété de l'Etat"}]
_dc = {"objectId": "PUB-001", "seq": 11, "type": "DepositorConsentRecorded", "ts": "2026-10-12T13:54:00Z", "actor": _julien,
       "payload": {"depositor": "dépôt du musée du Louvre", "depositor_key": "musee du louvre", "reference": "MNAR-DEP-2026-001", "letter_date": "2026-10-10", "scope": "texts", "works": 246}}
_with_letter, _no_letter = fold(events + [_dc]), fold(events)
_tpl = "".join(open(os.path.join(WB, "app", "templates", f), encoding="utf-8").read() for f in ("objects.html", "boards.html", "object.html"))
_oc = _html.unescape(out["object-consent-en"])
checks_consent += [
 ("v5.28 Confirm and Decide again on a deposited work keep what the rule keeps (Cachet v0.5): the clause in basis.deposit, the deposit note in both languages, EXHIBIT_NEEDS_DEPOSITOR - and the planning assistant still says the loan needs the depositor",
  bool(_rule.basis.get("deposit")) and _rule.exhibition_code == "EXHIBIT_NEEDS_DEPOSITOR" and all(_dep_note)
  and all(p["basis"].get("deposit") == _rule.basis["deposit"] and p["exhibition_code"] == "EXHIBIT_NEEDS_DEPOSITOR" and p["note"].endswith(_dep_note[0]) and p["note_en"].endswith(_dep_note[1]) for p in (_confirmed, _again))
  and _confirmed["rights_status"] == "PUBLIC_DOMAIN" and _again["rights_status"] == "IN_COPYRIGHT" and _again["note"].startswith("Attribution à revoir.")
  and "deposit" in [x["code"] for x in _mq.feasibility(_after, "eu")["reasons"]]),
 ("v5.28 the Workbench's deposit mirror and the rule stay in step - a legal status, the deposit field, a bare 'depot' beside a named depositor, an information entry (EXHIBIT_NA kept) and a work with no deposit give exactly the rule's clause, notes and travel permission",
  all(_in_step(r) for r in _variants)),
 ("v5.28 a work with no deposit is confirmed as before: no deposit in the basis, the travel permission from its status, the plain note",
  "deposit" not in _plain["basis"] and _plain["exhibition_code"] == "EXHIBIT_FREE" and _plain["note"] == "Décision de l'assistant confirmée."),
 ("v5.28 'Decide again' on a practical-information entry that keeps LICENSED_PUBLIC keeps its text publishable (ADR-011, found 12 Oct); the Workbench's publishable statuses are the rule's, status by status",
  _info_again["rights_status"] == "LICENSED_PUBLIC" and _info_again["metadata_licence_code"] == "TEXT_PUBLISHABLE" and _info_again["exhibition_code"] == "EXHIBIT_NA"
  and all((s in ns["RIGHTS_TEXT_OK"]) == (_cachet_v0.licences(_cachet_v0.Decision(s, "-"), {}, True, None).metadata_licence_code == "TEXT_PUBLISHABLE") for s in _cachet_v0.RS)),
 ("v5.28 an old DepositorConsentRecorded folds without error and changes nothing - it stays in the object's history; the Workbench no longer writes one",
  {k: v for k, v in _with_letter[0]["PUB-001"].items() if k != "events"} == {k: v for k, v in _no_letter[0]["PUB-001"].items() if k != "events"}
  and _with_letter[1]["PUB-001"][-1]["type"] == "DepositorConsentRecorded" and "DepositorConsentRecorded" not in ns["WORKBENCH_EVENTS"]),
 ("v5.28 the consent-letter screens are gone: no route, no in-tray tables, no letters on the board, no letter on the rights lane",
  '"/deposits/consent"' not in src and not any(k in _tpl for k in ("/deposits/consent", "consent-card", "consent-letters", "deposit_consent"))
  and "consents" not in ns["boards"]({}, {}, {})["museum"]["rights"] and "Depositor's consent" not in _oc and "letter of 2026-09-12" not in _oc),
]
# ---------------------------------------------------------------- v5.29 (13 Oct 2026): the rights side under rule v0.5 - the deposits tile, the old letters' label,
# today's statuses, one rule for a person's decision codes (ADR-011 open item 4)
_bd = ns["boards"]({**fold(_dep_evs)[0], "PUB-001": view["PUB-001"]}, {}, {})   # DEP-001: a deposit decided by copyright; PUB-001: a person's old BLOCKED_DEPOT, no deposit in its record
_bdh = {lang: _html.unescape(env.get_template("boards.html").render(ctx(lang, user, board=_bd, which="museum", museum=_bd["museum"], operator=_bd["operator"], active_tab="boards", insights_url="", version="t"))) for lang in ("en", "fr")}
_lv_dc, _lp_dc, _ = fold(events + [_dc]); _r_dc = _lv_dc["PUB-001"]
_hist = {lang: _html.unescape(env.get_template("object.html").render(ctx(lang, user, rec=_r_dc, record=_r_dc.get("record") or {}, rec_status=_r_dc.get("status"), proposals=[], source_museum=None,
                                                                          events=_lp_dc["PUB-001"], title=title_of(_r_dc, lang), info_note=None, lanes=_r_dc["lanes"], rx=i18n.rights_texts(_r_dc.get("rights_decision"), lang),
                                                                          can_cat=False, can_validate=False, can_rights=False, can_prov=False, can_collection=False, **_v57))) for lang in ("en", "fr")}
_reg = _html.unescape(env.get_template("events.html").render(ctx("en", user, rows=[{"e": _dc, "title": "Lion au serpent", "inventory": "RF 9010"}], total=1, shown=1, active_tab="register")))
_offered = re.findall(r'<option value="([A-Z_0-9]+)"', out["object-M1111160020167-julien-en"].split('name="status"')[1].split("</select>")[0])
_refused = [_post(view["M1111160020167"], "override", st, "Motif.") for st in ("BLOCKED_DEPOT", "DEPOT", "UNKNOWN", "NOT_CLEARED")]
_taken = [_person(view["M1111160020167"], "override", st, "Motif.") for st in ns["DECISION_STATUSES"]]
_CODES = ("metadata_licence_code", "media_licence_code", "rightsstatements_uri", "exhibition_code")
def _codes_in_step(status, deposit, third_party):
    """cachet_v0.licences() and the Workbench's licence_codes() give the same four codes for one status, with or without a deposit and a third party's photograph."""
    r = {"title": "Paysage", "comments": "Photograph © Studio Lumière, sous droits" if third_party else "photographie du musée",
         "legal_status": "propriété de l'Etat ; dépôt du musée du Louvre" if deposit else "propriété de l'Etat"}
    d = _cachet_v0.Decision(status, "-")
    if _cachet_v0.deposit_clause(r):
        d.basis["deposit"] = _cachet_v0.deposit_clause(r)                     # as decide() records it
    rule = _cachet_v0.licences(d, r, False, None)
    mine = ns["licence_codes"](ns["keep_deposit"]({"rights_status": status, "basis": {}, "note": "", "note_en": ""}, r), r)
    return all(mine[k] == getattr(rule, k) for k in _CODES)
_tp_rec = {"inventory": "RF 9302", "title": "Vue du port", "author": "Dupont, Jean (1801-1870)", "date": "1850", "comments": "Photograph © Studio Lumière"}
_tp_rule = _cachet_v0.licences(_cachet_v0.decide(_tp_rec), _tp_rec, False, None)
_tp = _person(fold([{"objectId": "TP-001", "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-13T08:00:00Z", "actor": "loader", "payload": {"inventory": "RF 9302", "museum": "MNAR"}},
                    {"objectId": "TP-001", "seq": 2, "type": "MetadataImported", "ts": "2026-10-13T08:00:01Z", "actor": "loader", "payload": {"record": _tp_rec, "scope": "public"}},
                    {"objectId": "TP-001", "seq": 3, "type": "RightsDetermined", "ts": "2026-10-13T08:00:02Z", "actor": {"type": "agent", "id": "cachet", "display": "Cachet"},
                     "payload": _asdict(_tp_rule) | {"rule_version": _cachet_v0.RULE_VERSION, "decidedBy": "cachet"}}])[0]["TP-001"])
checks_consent += [
 ("v5.29 the deposits tile counts the works whose own record names a deposit, over the real works - not the decision status: a deposit decided by copyright counts, a person's old BLOCKED_DEPOT on a work that is not a deposit does not",
  _bd["museum"]["rights"]["deposits"] == 1 and _bd["museum"]["rights"]["deposits_pct"] == 50.0 and _bd["museum"]["rights"]["distribution"] == {"PUBLIC_DOMAIN": 1, "BLOCKED_DEPOT": 1}
  and ns["boards"](fold(_dep_evs)[0], {}, {})["museum"]["rights"]["deposits"] == 1 and ns["boards"]({"PUB-001": view["PUB-001"]}, {}, {})["museum"]["rights"]["deposits"] == 0),
 ("v5.29 the deposits tile is neutral and says the v0.5 position in both languages - held, not owned; the public page credits the owner; a loan needs the owner's agreement - and the rights sentence says copyright decides; 'the depositor decides' is gone (v5.32: the tile counts the deposits received) [rewritten on purpose - 47]",
  "<a class=\"kpi titled drill\" href=\"/boards/museum/deposits\" id=\"tile-deposits\"><b>1</b><strong class=\"kpi-title\">Deposits received</strong><span class=\"kpi-note\">held, not owned; the public page credits the owner; a loan needs the owner's agreement</span>" in _bdh["en"]   # v5.33: under its short title
  and "<a class=\"kpi titled drill\" href=\"/boards/museum/deposits\" id=\"tile-deposits\"><b>1</b><strong class=\"kpi-title\">Dépôts reçus</strong><span class=\"kpi-note\">vous les détenez sans en être propriétaire ; la page publique crédite le propriétaire ; un prêt suppose son accord</span>" in _bdh["fr"]
  and "Who may publish what: copyright decides what may be published, deposits are credited to their owners and travel only with the owner's agreement, undetermined cases wait for a person's judgement, and decisions a person made or confirmed." in _bdh["en"]
  and "le droit d'auteur décide de ce qui peut être publié, les dépôts sont crédités à leur propriétaire et ne voyagent qu'avec son accord" in _bdh["fr"]
  and not any(x in _bdh["en"] + _bdh["fr"] for x in ("the depositor decides", "le déposant décide", "deposits belong to others", "appartiennent à d'autres"))),
 ("v5.29 an old consent letter reads as one in the object's history and in the register, in both languages - not 'Depositorconsentrecorded'",
  "Depositor's letter recorded (rule before 13 Oct 2026)" in _hist["en"] and "Lettre du déposant enregistrée (règle antérieure au 13 oct. 2026)" in _hist["fr"]
  and "Depositor's letter recorded (rule before 13 Oct 2026)" in _reg and not any("Depositorconsentrecorded" in x for x in (_hist["en"], _hist["fr"], _reg))),
 ("v5.29 Decide again offers the statuses a decision can carry today, and ORPHAN; the route posts that list and refuses any other status with the usual banner, writing nothing; every label stays",
  _offered == list(ns["DECISION_STATUSES"]) == ["PUBLIC_DOMAIN", "IN_COPYRIGHT", "UNDETERMINED", "QUARANTINE_IMAGE_RIGHTS", "PENDING_OOC_6_MONTHS", "LICENSED_PUBLIC", "ORPHAN"]
  and "rights_statuses=list(DECISION_STATUSES)" in src and set(ns["DECISION_STATUSES"]) - {"ORPHAN"} == set(_cachet_v0.RS) - {"BLOCKED_DEPOT"}
  and all(r == (None, i18n.t("en", "err.reason")) for r in _refused) and [p["rights_status"] for p in _taken] == list(ns["DECISION_STATUSES"])
  and all(st in i18n.LABELS["rights"] for st in ("DEPOT", "UNKNOWN", "NOT_CLEARED", "BLOCKED_DEPOT")) and "Blocked — deposit" in out["object-SYN-0004-en"]),
 ("v5.29 a person's decision codes are the rule's: for every status Cachet writes, with and without a deposit and a third party's photograph, the text code, the photograph code, the rights statement and the travel permission equal cachet_v0.licences(); ORPHAN keeps InC-OW-EU",
  all(_codes_in_step(st, dep, tp) for st in _cachet_v0.RS for dep in (False, True) for tp in (False, True))
  and {k: v for k, v in ns["licence_codes"]({"rights_status": "ORPHAN", "basis": {}}, {}).items() if k in _CODES} == {"metadata_licence_code": "TEXT_BLOCKED", "media_licence_code": "MEDIA_BLOCKED",
      "rightsstatements_uri": "http://rightsstatements.org/vocab/InC-OW-EU/1.0/", "exhibition_code": "EXHIBIT_UNDETERMINED"}),
 ("v5.29 through the route: confirming a public-domain work whose photograph is a third party's keeps MEDIA_THIRD_PARTY; deciding again on the museum's own text gives MEDIA_NONE and CC BY 4.0; an old deposit decision reads UND",
  _tp_rule.media_licence_code == "MEDIA_THIRD_PARTY" and {k: _tp[k] for k in _CODES} == {k: getattr(_tp_rule, k) for k in _CODES}
  and _info_again["media_licence_code"] == "MEDIA_NONE" and _info_again["rightsstatements_uri"] == "https://creativecommons.org/licenses/by/4.0/"
  and _person(view["SYN-0004"])["rightsstatements_uri"] == "http://rightsstatements.org/vocab/UND/1.0/"),
]
# ---------------------------------------------------------------- v5.30 (13 Oct 2026): one deposit test (rule v0.5.1) - the musée Condé's real legal statuses
# (pop.culture.gouv.fr, verified 13 Oct) carry the duc d'Aumale's « interdiction de prêt et de dépôt »: a loan ban, not a deposit
_CONDE = ["propriété privée personne morale ; interdiction de prêt et de dépôt ; donation sous réserve d'usufruit ; Chantilly ; musée Condé",    # 000PE018875
          "propriété privée personne morale ; donation sous réserve d'usufruit ; Chantilly ; musée Condé ; interdiction de prêt et de dépôt",    # 00000105273
          "propriété privée personne morale ; donation sous réserve d'usufruit ; Chantilly ; musée Condé ; interdiction de prêt ou de dépôt"]    # M5052000118
_STATUSES = _CONDE + ["propriété privée personne morale, donation sous réserve d'usufruit, Chantilly, musée Condé",                             # 50520006901
                      "propriété de l'Etat ; dépôt du musée du Louvre 1937", "dépôt de l'Etat", "dépôt du Centre national des arts plastiques",
                      "propriété de la commune ; don manuel ; Toulouse ; musée des Augustins", "propriété de l'Etat ; mis en dépôt au musée 1937"]
_works = [{"title": "Portrait", "author": "CLOUET François (vers 1515-1572)", "date": "1540"}, {"title": "Composition", "author": "VAUTRIN Claire (1962-)"},
          {"title": "Paysage", "author": "MARTIN Paul", "date": "vers 1950"}]
_v530 = [{**w, "legal_status": x} for w in _works for x in _STATUSES] + [{"title": "Coupe", "author": "anonyme", "date": "1650", "deposit": "interdiction de prêt et de dépôt"},
         {"title": "Horaires", "record_type": "info", "legal_status": _CONDE[0]}]
def _codes_ban(status):
    """cachet_v0.licences() and licence_codes() give the same four codes for one status when the record carries the Condé ban."""
    r = {"title": "Portrait", "legal_status": _CONDE[0]}
    d = _cachet_v0.Decision(status, "-"); d.basis["loan_prohibited"] = _cachet_v0.loan_ban_clause(r)       # as decide() records it
    rule = _cachet_v0.licences(d, r, False, None)
    mine = ns["licence_codes"](ns["keep_deposit"]({"rights_status": status, "basis": {}, "note": "", "note_en": ""}, r), r)
    return all(mine[k] == getattr(rule, k) for k in _CODES) and mine["exhibition_code"] == ("EXHIBIT_NA" if status == "LICENSED_PUBLIC" else "EXHIBIT_PROHIBITED")
_cd = {"inventory": "PE 18875", "title": "Portrait", "author": "CLOUET François (vers 1515-1572)", "date": "1540", "legal_status": _CONDE[0]}
_cd_rule = _cachet_v0.licences(_cachet_v0.decide(_cd), _cd, False, "musée Condé")
_cd_evs = [{"objectId": "CON-001", "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-13T08:00:00Z", "actor": "loader", "payload": {"inventory": "PE 18875", "museum": "MNAR"}},
           {"objectId": "CON-001", "seq": 2, "type": "MetadataImported", "ts": "2026-10-13T08:00:01Z", "actor": "loader", "payload": {"record": _cd, "scope": "public"}},
           {"objectId": "CON-001", "seq": 3, "type": "RightsDetermined", "ts": "2026-10-13T08:00:02Z", "actor": {"type": "agent", "id": "cachet", "display": "Cachet"},
            "payload": _asdict(_cd_rule) | {"rule_version": _cachet_v0.RULE_VERSION, "decidedBy": "cachet"}},
           {"objectId": "CON-001", "seq": 4, "type": "RecordValidated", "ts": "2026-10-13T08:10:00Z", "actor": {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay"},
            "payload": {"decision": "accepted_as_is", "record_after": _cd, "role": ["Curator"]}}]
_C = fold(_cd_evs)[0]["CON-001"]
_cd_confirmed, _cd_again = _person(_C), _person(_C, "override", "IN_COPYRIGHT", "Attribution à revoir.")
_cd_ban = "Interdiction de prêt et de dépôt"
_cd_feas = _mq.feasibility(_C, "eu")
_cd_loan = {lang: _html.unescape(env.get_template("loan.html").render(ctx(lang, user, rec=_C, title="Portrait", csrf="x", values={}, error=None, feas=_cd_feas))) for lang in ("fr", "en")}
_cd_page = {lang: _html.unescape(env.get_template("object.html").render(ctx(lang, _julien, rec=_C, record=_C.get("record") or {}, rec_status=_C.get("status"), proposals=[], source_museum=None,
                                                                            events=fold(_cd_evs)[1]["CON-001"], title=title_of(_C, lang), info_note=None, lanes=_C["lanes"],
                                                                            rx=i18n.rights_texts(_C.get("rights_decision"), lang), can_cat=False, can_validate=False, can_rights=False,
                                                                            can_prov=False, can_collection=False, **_v57))) for lang in ("en", "fr")}
_bd30 = ns["boards"]({**fold(_cd_evs)[0], **fold(_dep_evs)[0]}, {}, {})["museum"]["rights"]
_wb_version = re.search(r'^VERSION = "([^"]+)"', src, re.M).group(1)
checks_consent += [
 ("v5.30 one deposit test, the rule's: on the real statuses (the three Condé loan bans, a Condé status without one, the Louvre, the State, the CNAP, a commune's gift, 'mis en dépôt'), the deposit field and an information entry, the mirror's clause, ban, notes and travel permission equal Cachet v0.5.1's",
  all(_in_step(r) for r in _v530) and all(ns["deposit_clause"](r) == _cachet_v0.deposit_clause(r) and ns["loan_ban_clause"](r) == _cachet_v0.loan_ban_clause(r) for r in _v530)
  and all(ns["states_deposit"](x) == _cachet_v0.states_deposit(x) for st in _STATUSES for x in st.split(";"))
  and all(ns["deposit_clause"]({"legal_status": x}) is None and ns["loan_ban_clause"]({"legal_status": x}) for x in _CONDE)
  and ns["deposit_clause"]({"legal_status": _STATUSES[4]}) == "Dépôt du musée du Louvre 1937" and ns["deposit_clause"]({"deposit": "interdiction de prêt et de dépôt"}) is None),
 ("v5.30 a person's decision codes with the Condé ban are the rule's for every status Cachet writes: EXHIBIT_PROHIBITED, except the museum's own text (EXHIBIT_NA kept)",
  all(_codes_ban(st) for st in _cachet_v0.RS)),
 ("v5.30 Confirm and Decide again on a Condé work keep what the rule keeps: the ban in basis.loan_prohibited, its note in both languages, EXHIBIT_PROHIBITED - no deposit; the text stays publishable",
  _cd_rule.exhibition_code == "EXHIBIT_PROHIBITED" and _cd_rule.basis.get("loan_prohibited") == _cd_ban and "deposit" not in _cd_rule.basis
  and all(p["basis"].get("loan_prohibited") == _cd_ban and "deposit" not in p["basis"] and p["exhibition_code"] == "EXHIBIT_PROHIBITED"
          and p["note"].endswith(f"Prêt interdit : « {_cd_ban} » — conditions de la donation.") and p["note_en"].endswith(f"Loans forbidden: « {_cd_ban} » — the donor's conditions.")
          and p["metadata_licence_code"] == "TEXT_PUBLISHABLE" for p in (_cd_confirmed, _cd_again))
  and _cd_confirmed["rights_status"] == "PUBLIC_DOMAIN" and _cd_again["rights_status"] == "IN_COPYRIGHT"),
 ("v5.30 the deposits tile counts the Louvre deposit and not the Condé work beside it (1 of 2, 50.0 %)",
  _bd30["deposits"] == 1 and _bd30["deposits_pct"] == 50.0),
 ("v5.30 the loan-request screen shows the ban: Maquette says NO, « Prêt interdit (conditions du don) » / 'Loan forbidden (donor's conditions)' with the clause, in both languages",
  _cd_feas["flag"] == "NO" and [x["code"] for x in _cd_feas["reasons"]][:1] == ["loan_prohibited"] and "pf-no" in _cd_loan["fr"] and "pf-no" in _cd_loan["en"]
  and f"Prêt interdit (conditions du don) : « {_cd_ban} »." in _cd_loan["fr"] and f"Loan forbidden (donor's conditions): « {_cd_ban} »." in _cd_loan["en"]),
 ("v5.30 the object page labels the ban in the rights basis, in both languages, and names no deposit [rewritten on purpose - 47]",
  f"Loan forbidden (donor's conditions): {_cd_ban}" in _cd_page["en"] and f"Prêt interdit (conditions du don) : {_cd_ban}" in _cd_page["fr"]
  and "deposit mention" not in _cd_page["en"] and "mention de dépôt" not in _cd_page["fr"]),
 ("v5.32 the version line carries v5.32 in French, v5.31 and v5.30 after it, and R0's rule version is Cachet's (v0.6 since 19 Oct)",
  "· v5.32 · 13 Oct 2026 · dépôts lus par le lieu (règle v0.5.2) : reçu en dépôt ou placé hors les murs · v5.31 : contraste ≥ 7:1 pour la projection" in _wb_version   # v5.33 leads (its own check)
  and "· v5.30 : dépôts lus comme la règle v0.5.1" in _wb_version and "· v5.29 · 13 Oct 2026 ·" in _wb_version
  and re.search(r'^R0_RULE_VERSION = "([^"]+)"', src, re.M).group(1) == _cachet_v0.RULE_VERSION == "cachet-policy-v0.6-2026-10-19"),   # v5.40: Cachet v0.6
]
# ---------------------------------------------------------------- v5.31 (.
# definitely be an issue on a projector"): every rule that sets a text colour and a background, both resolvable to a hex colour with the day theme's
# variables (the demo is projected in the day theme), is at least 7:1 (WCAG AAA); night rules are not read
def _lin(c):
    c /= 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
def _lum(h):
    return 0.2126 * _lin(int(h[0:2], 16)) + 0.7152 * _lin(int(h[2:4], 16)) + 0.0722 * _lin(int(h[4:6], 16))
def _contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)
_css31 = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
_root = _css31[_css31.index(":root{"):_css31.index("}", _css31.index(":root{"))]
_day = dict(re.findall(r"--([\w-]+)\s*:\s*([^;]+);", _root))
def _hex(v):
    """A colour value as 6 hex digits with the day theme's variables (var() fallbacks honoured), or None (rgba, transparent, gradients...)."""
    v = v.strip()
    for _ in range(6):
        m = re.fullmatch(r"var\(--([\w-]+)\s*(?:,\s*(.+))?\)", v)
        if not m:
            break
        v = (_day.get(m.group(1)) or m.group(2) or "").strip()
    v = {"white": "#ffffff", "black": "#000000"}.get(v.split()[0].lower(), v.split()[0]) if v else ""
    m = re.fullmatch(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})", v)
    return (m.group(1) if len(m.group(1)) == 6 else "".join(x * 2 for x in m.group(1))) if m else None
_pairs31 = []
for _sel, _body in re.findall(r"([^{}]+)\{([^{}]*)\}", _css31):
    if 'data-theme="dark"' in _sel or "--bg" in _body:
        continue
    _fg = _bg = None
    for _k, _v in re.findall(r"(?<![-\w])(color|background-color|background)\s*:\s*([^;}]+)", _body):
        if _k == "color":
            _fg = _v
        else:
            _bg = _v
    if _fg and _bg and _hex(_fg) and _hex(_bg):
        _pairs31.append((round(_contrast(_hex(_fg), _hex(_bg)), 2), " ".join(_sel.split())))
_low31 = [p for p in _pairs31 if p[0] < 7]
# the text tokens on the four day surfaces text sits on (a missing token counts as 0:1), and the gold words - eyebrows, lane
# numbers, gold KPI numbers - printed in the deep gold token, never in the accent gold
for _t in ("gold-text", "muted"):
    for _s in ("bg", "paper", "paper-2", "stone"):
        _a, _b = _hex(f"var(--{_t})"), _hex(f"var(--{_s})")
        _r = round(_contrast(_a, _b), 2) if _a and _b else 0.0
        if _r < 7:
            _low31.append((_r, f"--{_t} on --{_s}"))
_gold31 = {}
for _sel, _body in re.findall(r"([^{}]+)\{([^{}]*)\}", _css31):
    _m = re.search(r"(?<![-\w])color\s*:\s*([^;}]+)", _body)
    if " ".join(_sel.split()) in (".eyebrow", ".lane-no", ".kpi.gold b") and _m:
        _gold31[" ".join(_sel.split())] = _m.group(1).strip()
if _low31:
    print("v5.31 text colour pairs under 7:1 in the day theme:", _low31)
checks_consent += [
 ("v5.31 every text colour pair ≥ 7:1 (light theme, projection)",
  len(_pairs31) >= 50 and not _low31
  and {".count", ".tab-count", ".btn.newobj", ".btn.approve", ".sim", ".btn.secondary", ".pill.registered"} <= {s for _, s in _pairs31}
  and len(_gold31) == 3 and set(_gold31.values()) == {"var(--gold-text)"}),
]
# ---------------------------------------------------------------- v5.32: rule v0.5.2 - the deposit field is Joconde's « Lieu de dépôt »: a PLACE.
# The eight Augustins "deposits" of v0.5.1, read on pop.culture.gouv.fr (13 Oct): seven are the museum's own works placed elsewhere; one, 00000083429 (Brayer),
# is the State's work deposited at the museum. The records as the store holds them (load_events.stand_in): museum_name MNAR, the real holder in source_museum.
_AUG32 = {"museum_name": "Musée National des Arts Réunis", "museum_key": "Musée National des Arts Réunis — Paris", "source_museum": "musée des Augustins",
          "source_museum_key": "musée des Augustins — Toulouse"}
_OWN32 = "propriété de la commune ; {} ; Toulouse ; musée des Augustins"
_PLACED32 = {"00000071827": ("achat", "chambre de commerce"), "00000085049": ("achat", "chambre de commerce"), "00000072056": ("achat", "théâtre du Capitole"),
             "00000085020": ("legs", "hôtel de ville"), "000SC015316": ("achat", "agence des bâtiments de France"),
             "000SC015878": ("achat", "église des Récollets"), "000SC016347": ("achat", "centre culturel municipal")}
_recs32 = {ref: {**_AUG32, "inventory": f"INV {i}", "title": f"Œuvre {i}", "date": "1966", "author": "Downing Joe (1925-2007)" if ref == "00000071827" else "MARTIN Paul",
                 "legal_status": _OWN32.format(acq), "deposit": f"dépôt ; Toulouse ; {place}"} for i, (ref, (acq, place)) in enumerate(_PLACED32.items())}
_recs32["00000083429"] = {**_AUG32, "inventory": "D 1950 6 ; NO 21476", "title": "Paysage de Provence", "author": "Brayer Yves (1907-1990)", "date": "1949",
                          "rights_flag": "oui", "legal_status": "propriété de l'Etat ; achat", "deposit": "dépôt ; Toulouse ; musée des Augustins"}
_syn32 = {"inventory": "D 2026.2.1", "title": "Buste (fixture)", "author": "LANDRIEU Célestin (fictional sculptor, 1831–1904)", "museum_name": "Musée National des Arts Réunis",
          "legal_status": "dépôt", "deposit": "dépôt du Musée départemental des Deux-Rives (fictional), 1998"}               # fixture SYN-0004's two fields
def _evs32(ref, r, synthetic=False):
    d = _cachet_v0.licences(_cachet_v0.decide(r), r, synthetic, None if synthetic else "musée des Augustins")
    return [{"objectId": ref, "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-13T20:00:00Z", "actor": "loader", "payload": {"inventory": r.get("inventory"), "museum": "MNAR", "isSynthetic": synthetic}},
            {"objectId": ref, "seq": 2, "type": "MetadataImported", "ts": "2026-10-13T20:00:01Z", "actor": "loader", "payload": {"record": r, "scope": "public"}},
            {"objectId": ref, "seq": 3, "type": "RightsDetermined", "ts": "2026-10-13T20:00:02Z", "actor": {"type": "agent", "id": "cachet", "display": "Cachet"},
             "payload": _asdict(d) | {"rule_version": _cachet_v0.RULE_VERSION, "decidedBy": "cachet"}},
            {"objectId": ref, "seq": 4, "type": "RecordValidated", "ts": "2026-10-13T20:10:00Z", "actor": {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay"},
             "payload": {"decision": "accepted_as_is", "record_after": r, "role": ["Curator"]}}]
_ev32 = [e for ref, r in _recs32.items() for e in _evs32(ref, r)] + _evs32("SYN-0004", _syn32, True) + _evs32("CON-002", {**_cd, "source_museum": "musée Condé"})
_v32, _p32, _ = fold(_ev32)
_b32 = ns["boards"](_v32, {}, {})
_b32h = {lang: _html.unescape(env.get_template("boards.html").render(ctx(lang, user, board=_b32, which="museum", museum=_b32["museum"], operator=_b32["operator"], active_tab="boards", insights_url="", version="t"))) for lang in ("en", "fr")}
def _page32(ref, lang):
    r = _v32[ref]
    return _html.unescape(env.get_template("object.html").render(ctx(lang, _julien, rec=r, record=r.get("record") or {}, rec_status=r.get("status"), proposals=[], source_museum=None,
                                                                    events=_p32[ref], title=title_of(r, lang), info_note=None, lanes=r["lanes"],
                                                                    rx=i18n.rights_texts(r.get("rights_decision"), lang), can_cat=False, can_validate=False, can_rights=False,
                                                                    can_prov=False, can_collection=False, **_v57)))
_pg32 = {(ref, lang): _page32(ref, lang) for ref in ("00000083429", "00000071827") for lang in ("en", "fr")}
_conf32 = {ref: (_person(_v32[ref]), _person(_v32[ref], "override", "PUBLIC_DOMAIN", "Motif.")) for ref in _recs32}
_note_own = ("Déposé à : {} — œuvre du musée placée hors les murs ; un prêt relève du musée seul, après rappel de l'œuvre.",
             "Placed at: {} — the museum's own work, held elsewhere; a loan is the museum's own decision, once the work is recalled.")
_feas32 = {ref: _mq.feasibility(_v32[ref], "eu") for ref in _recs32}
_loan32 = {lang: _html.unescape(env.get_template("loan.html").render(ctx(lang, user, rec=_v32["00000071827"], title="Œuvre 0", csrf="x", values={}, error=None,
                                                                         feas=_feas32["00000071827"]))) for lang in ("fr", "en")}
_grid32 = [{**m, "legal_status": l, "deposit": d} for m in ({}, _AUG32, {"museum_name": "musée des Augustins"},
                                                         {"museum_name": "Musée National des Arts Réunis", "source_museum": "musée des Augustins - musée des beaux-arts de Toulouse"})   # a longer official name
           for l in ("", "propriété de l'Etat ; achat", _OWN32.format("achat"), "dépôt", "propriété de l'Etat ; dépôt", "dépôt de l'État", _CONDE[0],
                     "propriété de l'Etat ; dépôt du musée du Louvre 1937", "PROPRIÉTÉ DE L'ÉTAT ; DÉPÔT")
           for d in ("", "dépôt ; Toulouse ; chambre de commerce", "DÉPÔT ; Toulouse ; Musée des Augustins", "dépôt ; Paris ; Musée National des Arts Réunis",
                     "dépôt du Musée départemental des Deux-Rives (fictional), 1998", "dépôt au Sénat ; Paris", "interdiction de prêt et de dépôt", "Toulouse ; chambre de commerce")]
_FN32 = ("holding_museum", "deposit_place", "deposit_received", "deposit_clause", "placed_at", "loan_ban_clause")
_drift32 = [(f, r.get("legal_status"), r.get("deposit")) for r in _grid32 + list(_recs32.values()) + [_syn32] for f in _FN32 if ns[f](r) != getattr(_cachet_v0, f)(r)]
checks_consent += [
 ("v5.32 one reading, the rule's (v0.5.2): the Workbench's place reading - holding museum, place, deposit received, credit, placed elsewhere, loan ban - equals cachet_v0's on the eight Augustins records, SYN-0004 and a grid of 288 variants (a longer official museum name among them); the deposit mirror (notes, basis, travel permission) stays in step"
  + (f" - DRIFT: {_drift32[:3]}" if _drift32 else ""),
  not _drift32 and len(_grid32) == 288 and all(_in_step(r) for r in list(_recs32.values()) + [_syn32])
  and [ns["placed_at"](_recs32[r]) for r in _PLACED32] == [f"{p}, Toulouse" for _, p in _PLACED32.values()] and ns["deposit_clause"](_recs32["00000083429"]) == "Dépôt de l'Etat"),
 ("v5.32 (1) the museum board: the tile counts the deposits RECEIVED among the real works (00000083429 - the fixture SYN-0004 stays out, as in every rights count), and a plain line counts the works of yours placed elsewhere (7), in both languages [rewritten on purpose - 47]",
  _b32["museum"]["rights"]["deposits"] == 1 and _b32["museum"]["rights"]["placed"] == 7 and _b32["museum"]["collection"]["real"] == 9
  and "<a class=\"kpi titled drill\" href=\"/boards/museum/deposits\" id=\"tile-deposits\"><b>1</b><strong class=\"kpi-title\">Deposits received</strong><span class=\"kpi-note\">held, not owned; the public page credits the owner; a loan needs the owner's agreement</span>" in _b32h["en"]   # v5.33: titled tiles
  and "<a class=\"kpi titled drill\" href=\"/boards/museum/deposits\" id=\"tile-deposits\"><b>1</b><strong class=\"kpi-title\">Dépôts reçus</strong><span class=\"kpi-note\">vous les détenez sans en être propriétaire ; la page publique crédite le propriétaire ; un prêt suppose son accord</span>" in _b32h["fr"]
  and '<a class="kpi titled drill" href="/boards/museum/placed" id="tile-placed"><b>7</b><strong class="kpi-title">Works placed elsewhere</strong><span class="kpi-note">the museum\'s own, held at another institution; recalled before any loan</span>' in _b32h["en"]
  and '<a class="kpi titled drill" href="/boards/museum/placed" id="tile-placed"><b>7</b><strong class="kpi-title">Œuvres placées hors les murs</strong><span class="kpi-note">propriété du musée, déposées dans une autre institution ; rappelées avant tout prêt</span>' in _b32h["fr"]),
 ("v5.32 (2) the object page of 00000083429: the owner's credit (« Dépôt de l'Etat ») and the owner's-agreement loan line, no 'Placed at'; of 00000071827: 'Placed at: chambre de commerce, Toulouse — the museum's own work, held elsewhere' and the recall-first loan line, no owner's agreement - both languages [rewritten on purpose - 47]",
  "· deposit mention: Dépôt de l'Etat</dd>" in _pg32[("00000083429", "en")] and "· mention de dépôt : Dépôt de l'Etat</dd>" in _pg32[("00000083429", "fr")]
  and '<dt>Loan</dt><dd class="rights-loan">an onward loan needs the owner\'s agreement (Heritage Code L. 451-9 ff.)</dd>' in _pg32[("00000083429", "en")]
  and '<dt>Prêt</dt><dd class="rights-loan">prêt à un tiers : accord du propriétaire requis (Code du patrimoine L. 451-9 et s.)</dd>' in _pg32[("00000083429", "fr")]
  and not any(x in _pg32[("00000083429", l)] for l in ("en", "fr") for x in ("Placed at", "Déposé à"))
  and "· Placed at: chambre de commerce, Toulouse — the museum's own work, held elsewhere</dd>" in _pg32[("00000071827", "en")]     # the basis row, not only the note
  and "· Déposé à : chambre de commerce, Toulouse — œuvre du musée placée hors les murs</dd>" in _pg32[("00000071827", "fr")]
  and '<dt>Loan</dt><dd class="rights-loan">the museum\'s own decision — the work must be recalled first; no owner\'s agreement</dd>' in _pg32[("00000071827", "en")]
  and '<dt>Prêt</dt><dd class="rights-loan">décision du musée seul — l\'œuvre doit d\'abord être rappelée ; aucun accord de propriétaire</dd>' in _pg32[("00000071827", "fr")]
  and not any(x in _pg32[("00000071827", l)] for l in ("en", "fr") for x in ("deposit mention", "mention de dépôt", "an onward loan needs the owner's agreement", "accord du propriétaire requis"))
  and "InC-OW-EU" not in _pg32[("00000071827", "en")]),
 ("v5.32 (3) Confirm and Decide again keep what the rule keeps: on the seven works placed elsewhere basis.placed_at and its note, no deposit, the copyright travel code; on 00000083429 the owner's credit and EXHIBIT_NEEDS_DEPOSITOR, no place",
  all(p["basis"].get("placed_at") == f"{_PLACED32[ref][1]}, Toulouse" and "deposit" not in p["basis"]
      and p["note"].endswith(_note_own[0].format(p["basis"]["placed_at"])) and p["note_en"].endswith(_note_own[1].format(p["basis"]["placed_at"]))
      and p["exhibition_code"] == ns["EXHIBITION"][p["rights_status"]] for ref in _PLACED32 for p in _conf32[ref])
  and [p["rights_status"] for p in _conf32["00000071827"]] == ["IN_COPYRIGHT", "PUBLIC_DOMAIN"]
  and all(p["basis"].get("deposit") == "Dépôt de l'Etat" and "placed_at" not in p["basis"] and p["exhibition_code"] == "EXHIBIT_NEEDS_DEPOSITOR" for p in _conf32["00000083429"])),
 ("v5.32 (4) Maquette: a work placed elsewhere is CONDITIONAL - recalled first, the museum's own decision, never 'deposit' and never NO; 00000083429 is CONDITIONAL on the owner's side; the Condé ban stays NO; the loan screen says it in both languages",
  all(_feas32[r]["flag"] == "CONDITIONAL" and "placed_elsewhere" in {x["code"] for x in _feas32[r]["reasons"]} and "deposit" not in {x["code"] for x in _feas32[r]["reasons"]} for r in _PLACED32)
  and _feas32["00000083429"]["flag"] == "CONDITIONAL" and "deposit" in {x["code"] for x in _feas32["00000083429"]["reasons"]}
  and "placed_elsewhere" not in {x["code"] for x in _feas32["00000083429"]["reasons"]} and _mq.feasibility(_v32["CON-002"], "eu")["flag"] == "NO"
  and _feas32["00000083429"]["reasons"][0]["en"] == "Work received on deposit: the loan needs the owner's agreement (Heritage Code L. 451-9 ff.)."
  and "Placed elsewhere (chambre de commerce, Toulouse): to be recalled before the loan — the museum's own decision, no owner's agreement." in _loan32["en"]
  and "Œuvre placée hors les murs (chambre de commerce, Toulouse) : à rappeler avant le prêt — décision du musée seul, sans accord d'un propriétaire." in _loan32["fr"]
  and "pf-conditional" in _loan32["en"]),
 ("v5.32 the rights statements: image rights and out of commerce say In Copyright (InC), as the rule; ORPHAN keeps the EU orphan-work statement",
  ns["RS_URI"]["QUARANTINE_IMAGE_RIGHTS"] == ns["RS_URI"]["PENDING_OOC_6_MONTHS"] == _cachet_v0.RS["QUARANTINE_IMAGE_RIGHTS"] == _cachet_v0.RS["PENDING_OOC_6_MONTHS"]
  == "http://rightsstatements.org/vocab/InC/1.0/" and ns["RS_URI"]["ORPHAN"] == "http://rightsstatements.org/vocab/InC-OW-EU/1.0/"
  and all(ns["RS_URI"][s] == u for s, u in _cachet_v0.RS.items())),
]
# ---------------------------------------------------------------- v5.33 (14 Oct 2026; Alex: "ask the agents again doesn't refresh once the agent is finished -
# I had to press refresh myself"; "I don't see a deposits tile in the museum dashboards"). The routes as written run against a faked store whose events
# change between two calls (the host answers in between) and a stale shared copy; no Azure, no network.
import threading as _th, time
class _HTTPExc(Exception):
    def __init__(self, status_code=500, detail=None, headers=None):
        super().__init__(status_code); self.status_code, self.detail, self.headers = status_code, detail, headers or {}
class _JSON:
    def __init__(self, content, status_code=200, headers=None):
        self.content, self.status_code, self.headers = content, status_code, dict(headers or {})
class _Store:
    """The events container, faked: query n answers state n (the last state repeats); every query is kept."""
    def __init__(self, *states): self.states, self.calls = list(states), []
    def query_items(self, query, parameters=None, **kw):
        self.calls.append({"query": query, "parameters": parameters, **kw})
        if self.states and self.states[0] == "down": raise RuntimeError("ServiceUnavailable")
        ref = (parameters or [{}])[0].get("value")
        return [dict(e) for e in self.states[min(len(self.calls), len(self.states)) - 1] if e["objectId"] == ref]
class _Req:
    def __init__(self, who=None, done=None):
        self.session = {"user": who} if who else {}; self.query_params = {"done": done} if done else {}
_now = float(int(time.time()))
def _add33(name, cond):
    """A v5.33 check: an error while evaluating it fails that check, not the run."""
    try:
        ok = bool(cond())
    except Exception as ex:
        print("v5.33 check error:", name[:60], repr(ex)); ok = False
    checks_consent.append((name, ok))
def _try(f, *a):
    try:
        return f(*a)
    except Exception as ex:
        return ex
def _iso(sec_ago): return __import__("datetime").datetime.fromtimestamp(_now - sec_ago, __import__("datetime").timezone.utc).isoformat()
def _run_evs(asked_ago):
    """RUN-001: proposed and completed once; a curator asks the assistants again `asked_ago` seconds ago (before), Folio answers 26 s later (after)."""
    a = lambda seq, t, ago, actor, p, **kw: {"id": f"RUN-001:{seq:04d}", "objectId": "RUN-001", "seq": seq, "type": t, "ts": _iso(ago), "actor": actor, "payload": p, **kw}
    folio, host = {"type": "agent", "id": "folio", "display": "Folio"}, {"type": "agent", "id": "agent-host", "display": "Agent host"}
    prop = lambda title: {"proposal": {"title_display": {"value": title, "confidence": 0.9, "rationale": "x", "rationale_en": "x", "source_fields": ["title"]}}, "data_quality_flags": [], "needs_human": True}
    before = [a(1, "ObjectRegistered", 4000, "loader", {"inventory": "RF 9501", "museum": "MNAR"}),
              a(2, "MetadataImported", 3999, "loader", {"record": {"inventory": "RF 9501", "title": "Paysage", "author": "anonyme", "date": "1700"}, "scope": "public"}),
              a(3, "MetadataProposed", 3900, folio, prop("Paysage"), agent={"name": "Folio", "model": "gpt-5.4"}),
              a(4, "AssistantsCompleted", 3899, host, {"ran": ["folio", "loupe"], "timings_s": {"folio_s": 9.0}, "total_s": 9.1}),
              a(5, "AssistantsRequested", asked_ago, {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay"}, {"reason": "Titre à revoir.", "after": "asked_again", "role": ["Curator"]})]
    after = before + [a(6, "MetadataProposed", asked_ago - 26, folio, prop("Paysage aux vaches (après correction)"), agent={"name": "Folio", "model": "gpt-5.4"}),
                      a(7, "ProposalChecked", asked_ago - 26, {"type": "agent", "id": "loupe", "display": "Loupe"}, {"checked_seq": 6, "verdict": "ok", "flags": [], "checker": "loupe-v0-deterministic"}),
                      a(8, "AssistantsCompleted", asked_ago - 26, host, {"ran": ["folio", "loupe"], "timings_s": {"folio_s": 25.9}, "total_s": 26.0})]
    return before, after
_cur = {"name": "Margaux Delaunay", "roles": ["Curator"], "upn": "margaux@demo", "mode": "simulated"}
_saved33 = {k: ns.get(k) for k in ("_cache", "_lock", "_container", "_events")}
_full_reads, _model_reads = [], []
ns.update(_lock=_th.Lock(), _events=lambda: _full_reads.append(1) or [])
_wr = dict(ns, Request=object, HTTPException=_HTTPExc, JSONResponse=_JSON, render=lambda request, name, **kw: (name, kw), lang_of=lambda request: "en",
           csrf_token=lambda request: "t", intake_form=None, read_model=lambda force=False: _model_reads.append(force) or ns["_cache"])
exec(src[src.index('def current_user('):src.index('@app.get("/login")')], _wr)                                 # the real sign-in check
exec(src[src.index('def object_detail('):src.index('@app.get("/api/objects/{ref}")')], _wr)                       # the object page as written
exec(src[src.index('NO_STORE = '):src.index('@app.get("/api/objects/{ref}/working")')] + src[src.index('def object_working('):src.index('# ----------------------------------------------------------------------------- decisions (E-04')], _wr)
def _stale(evs, extra=True):
    """The shared copy as the page found it: folded from `evs` (with the fixtures' objects beside it), 20 s old."""
    v, po, _c = fold((events if extra else []) + evs)
    ns["_cache"] = {"at": _now - 20, "view": v, "events": po, "counts": _c}
    return ns["_cache"]
def _page(req, ref="RUN-001", lang="en"):
    """The object page as the route builds it, rendered; a route that fails gives an empty context and the error (the check fails, the run goes on)."""
    try:
        name, kw = _wr["object_detail"](req, ref)
    except Exception as ex:
        return {"watch": f"ERROR {type(ex).__name__} {getattr(ex, 'status_code', '')}", "auto_refresh": None, "proposals": [], "events": [{"seq": None}]}, f"ERROR {ex!r}"
    return kw, _html.unescape(env.get_template(name).render(ctx(lang, _cur, **kw)))
_before, _after = _run_evs(30)
# (1) the status endpoint: the store, not the copy; no-store; a signed-in person only
_stale(_before); _st = _Store(_before, _after); ns["_container"] = lambda: _st
_at0, _other = ns["_cache"]["at"], ns["_cache"]["view"]["M1111160020167"]
try:
    _wr["object_working"](_Req(None), "RUN-001"); _anon = None
except _HTTPExc as ex:
    _anon = ex
_anon_calls = len(_st.calls)
_r1 = _try(_wr["object_working"], _Req(_cur), "RUN-001")
_r2 = _try(_wr["object_working"], _Req(_cur), "RUN-001")                                                  # the host answered between the two
_unknown = _try(_wr["object_working"], _Req(_cur), "NOPE-404")
ns["_container"] = lambda: _Store("down")
_down = _try(_wr["object_working"], _Req(_cur), "RUN-001")
_add33("v5.33 the status endpoint reads the object's own events from the store - one query on the object id per poll, never the shared copy - answers only the latest event number and whether a run is open, no-store; signed-out: sent to sign in, the store not touched", lambda: (
                       _anon is not None and _anon.status_code == 307 and _anon.headers.get("Location") == "/login" and _anon_calls == 0
                       and _r1.content == {"seq": 5, "working": True} and _r2.content == {"seq": 8, "working": False} and _r1.status_code == _r2.status_code == 200
                       and all(r.headers.get("Cache-Control") == "no-store" for r in (_r1, _r2, _unknown, _down)) and _unknown.status_code == 404 and _down.status_code == 503
                       and [c["query"] for c in _st.calls] == ["SELECT * FROM c WHERE c.objectId = @o"] * 3 and _st.calls[0]["parameters"] == [{"name": "@o", "value": "RUN-001"}]
                       and _st.calls[0].get("partition_key") == "RUN-001" and _model_reads == [] and _full_reads == []
                       and ns["_cache"]["view"]["RUN-001"]["assistants_working"] is False and len(ns["_cache"]["view"]["RUN-001"]["proposals"]) == 2   # laid over the shared copy
                       and ns["_cache"]["at"] == _at0 and ns["_cache"]["view"]["M1111160020167"] is _other))
# (2) the working page: the 3-s watch with its script, the 12-s reload only without script
_stale(_before); _st = _Store(_before, _after); ns["_container"] = lambda: _st
_kw1, _w1 = _page(_Req(_cur, "cat_asked"))
_base33 = open(os.path.join(WB, "app", "templates", "base.html"), encoding="utf-8").read()
_obj33 = open(os.path.join(WB, "app", "templates", "object.html"), encoding="utf-8").read()
_add33("v5.33 the working page carries the watch - every 3 s to /api/objects/RUN-001/working (no-store), the page's own event number, the seconds left - with the 12-s refresh only inside <noscript>; the 'refresh later' line waits hidden; the script is on the object page only", lambda: (
                       "The assistants are working on this object…" in _w1 and 'id="watch"' in _w1 and 'data-url="/api/objects/RUN-001/working"' in _w1 and 'data-seq="5"' in _w1
                       and 'data-every="3"' in _w1 and 130 <= _kw1["watch"]["left"] <= 150 and f'data-left="{_kw1["watch"]["left"]}"' in _w1
                       and "<noscript><meta http-equiv=\"refresh\" content=\"12\"></noscript>" in _w1
                       and '<meta http-equiv="refresh"' not in _w1.replace("<noscript><meta http-equiv=\"refresh\" content=\"12\"></noscript>", "")
                       and "fetch(url, {cache: 'no-store'" in _w1 and "setTimeout(tick, every)" in _w1 and "if (s.seq > seq || !s.working) { reload(); }" in _w1 and "location.reload()" in _w1
                       and 'data-watch-late hidden>Still working — refresh later.</p>' in _w1 and "/api/objects/" not in _base33 and len(_st.calls) == 1))
# (3) the limit: 3 minutes from the request, then no watch, no reload, and the line says so (both languages); a request from 6 Oct no longer reloads for ever
_old_before, _ = _run_evs(240)
_stale(_old_before); _st = _Store(_old_before); ns["_container"] = lambda: _st
_kw3, _w3 = _page(_Req(_cur))
_, _w3fr = _page(_Req(_cur), lang="fr")
_wk = _page(_Req(_cur), "WK-001")[0]
_ask = {"ts": _iso(100)}
_add33("v5.33 the watch stops after 3 minutes: the seconds left run from the request's time stamp (100 s ago -> 80; 4 min ago -> 0; a clock ahead -> 180; nothing open -> 0); past them the page has no watch, no script, no refresh, and shows 'still working - refresh later' in both languages; the script itself stops at the limit", lambda: (
                       ns["watch_left"](_ask, _now) == 80 and ns["watch_left"]({"ts": _iso(240)}, _now) == 0 and ns["watch_left"]({"ts": _iso(-60)}, _now) == 180 and ns["watch_left"](None, _now) == 0
                       and ns["WATCH_SECONDS"] == 180 and ns["WATCH_EVERY_S"] == 3
                       and _kw3["watch"]["left"] == 0 and _kw3["auto_refresh"] is False and 'id="watch"' not in _w3 and "http-equiv" not in _w3 and "fetch(" not in _w3
                       and '<p class="small watch-late" data-watch-late>Still working — refresh later.</p>' in _w3 and "Toujours en cours — actualisez plus tard." in _w3fr
                       and _wk["watch"]["left"] == 0 and _wk["auto_refresh"] is False
                       and "if (Date.now() >= until) { late(); return; }" in _obj33 and "var until = Date.now() + (parseInt(w.getAttribute('data-left'), 10) || 0) * 1000;" in _obj33))
# (4) the finished run: the page that follows the watch's reload - and the no-script reload, and a copy that never saw the object - shows Folio's answer at once
_stale(_before); _st = _Store(_before, _after); ns["_container"] = lambda: _st
_model_reads.clear(); _full_reads.clear()
_kw4a, _w4a = _page(_Req(_cur, "cat_asked"))                                                    # right after the click: working
_poll = _try(_wr["object_working"], _Req(_cur), "RUN-001")                                             # 3 s later the host has answered
_reload = _try(lambda: _poll.content["seq"] > _kw4a["watch"]["seq"] or not _poll.content["working"])   # what the script decides
_kw4b, _w4b = _page(_Req(_cur, "cat_asked"))                                                    # the reload
_stale(_before); _st2 = _Store(_after); ns["_container"] = lambda: _st2
_kw4c, _w4c = _page(_Req(_cur))                                                                  # no script: the 12-s reload, the copy still stale
_stale(_before, extra=False); ns["_cache"]["view"].pop("RUN-001"); ns["_cache"]["events"].pop("RUN-001"); ns["_cache"]["view"]["X"] = {}
_st3 = _Store(_after); ns["_container"] = lambda: _st3
_kw4d, _w4d = _page(_Req(_cur))                                                                  # a copy (another replica) that never saw RUN-001
_stale(_after); _st4 = _Store(_after); ns["_container"] = lambda: _st4
_page(_Req(_cur)); _page(_Req(_cur), "M1111160020167")                                           # nothing open: no store query at all
_add33("v5.33 [52b, brief item 5: rewritten on purpose - the pass's time line] a finished run shows without a manual refresh: the store changes between two calls, the watch sees the new event and reloads, and the reload - like the no-script 12-s reload on the stale copy, and a copy that never saw the object - shows Folio's new proposal and the host's time, no working box, no watch; the whole register is never re-read; a page with nothing open asks the store nothing", lambda: (
                       "The assistants are working on this object…" in _w4a and _poll.content == {"seq": 8, "working": False} and _reload
                       and all("Paysage aux vaches (après correction)" in w and "the whole pass of the assistants in 26.0 s" in w and "The assistants are working on this object…" not in w
                               and 'id="watch"' not in w and "http-equiv" not in w for w in (_w4b, _w4c, _w4d))
                       and _kw4b["watch"] is None and _kw4c["watch"] is None and len(_kw4b["proposals"]) == len(_kw4c["proposals"]) == 2 and _kw4b["events"][-1]["seq"] == 8
                       and len(_st.calls) == 3 and len(_st2.calls) == 1 and len(_st3.calls) == 1 and _st4.calls == [] and True not in _model_reads and _full_reads == []))
# (5) the research request: closed when the host closes it with nothing run (Trace switched off) - no box, no watch left open
_tr = [e for e in events if e["objectId"] == "TR-003"] + [{"objectId": "TR-003", "seq": 6, "type": "AssistantsCompleted", "ts": "2026-10-05T16:30:05Z",
       "actor": {"type": "agent", "id": "agent-host", "display": "Agent host"}, "payload": {"ran": [], "for": "trace", "timings_s": {}, "total_s": 0.0, "note": "provenance research switched off on this host"}}]
_trv = fold(_tr)[0]["TR-003"]
_add33("v5.33 a research request the host closed with nothing run (AssistantsCompleted for trace) is closed on the page too; an open one still shows its box", lambda: (
                       "research_requested" not in _trv and ns["open_run"](_trv, _tr) is None and view["TR-003"].get("research_requested")
                       and ns["open_run"](view["TR-003"], [e for e in events if e["objectId"] == "TR-003"])["seq"] == 5))
for _k, _v in _saved33.items():
    ns[_k] = _v
# (6) the banners stop asking for a refresh; the version line
_add33("v5.33 the banners after asking say the answer appears without refreshing (no '(refresh)'), both languages; the version line carries v5.33 in French, v5.32 after it", lambda: (
                       all("without refreshing" in i18n.t("en", k) and "(refresh)" not in i18n.t("en", k) and "sans actualiser" in i18n.t("fr", k) and "(actualiser)" not in i18n.t("fr", k)
                           for k in ("done.cat_asked", "done.cat_chosen", "done.prov_research"))
                       and "· v5.33 · 14 Oct 2026 · la page d'un objet suit les assistants" in _wb_version and "(3 min au plus)" in _wb_version and "« Dépôts reçus »" in _wb_version   # v5.34 leads (its own check)
                       and "· v5.32 · 13 Oct 2026 · dépôts lus par le lieu" in _wb_version))
# (7) the deposits tile has a title: "Deposits received" / "Dépôts reçus" above its explanation, as its siblings - the works placed elsewhere a tile among them
_rs33 = {lang: h[h.index("<h2>" + i18n.t(lang, "board.sec.rights") + "</h2>"):h.index("</section>", h.index("<h2>" + i18n.t(lang, "board.sec.rights") + "</h2>"))] for lang, h in _b32h.items()}
_kpi_rule = lambda sel: _css31[_css31.index(sel + "{"):_css31.index("}", _css31.index(sel + "{"))]
_fs = lambda sel: float(re.search(r"font-size:([\d.]+)rem", _kpi_rule(sel)).group(1))
_add33("v5.33 the museum board's rights tiles have short titles above their explanations - 'Deposits received' / 'Dépôts reçus' first, then the works placed elsewhere (a tile now, not a line), judgement, signed decisions - the explanation smaller and in sentence case [rewritten on purpose - 47]", lambda: (
                       '<strong class="kpi-title">Deposits received</strong><span class="kpi-note">held, not owned;' in _rs33["en"]
                       and '<strong class="kpi-title">Dépôts reçus</strong><span class="kpi-note">vous les détenez sans en être propriétaire ;' in _rs33["fr"]
                       and all(_rs33[l].count('class="kpi-title"') == _rs33[l].count('class="kpi ') == _rs33[l].count('class="kpi-note"') == 4 for l in ("en", "fr"))
                       and [m for m in re.findall(r'class="kpi-title">([^<]+)<', _rs33["en"])] == ["Deposits received", "Works placed elsewhere", "Awaiting judgement", "Signed decisions"]
                       and [m for m in re.findall(r'class="kpi-title">([^<]+)<', _rs33["fr"])] == ["Dépôts reçus", "Œuvres placées hors les murs", "En attente de jugement", "Décisions signées"]
                       and "board-placed" not in _b32h["en"] + _b32h["fr"] and "deposits received —" not in _b32h["en"] and "dépôts reçus —" not in _b32h["fr"]
                       and _fs(".kpi .kpi-note") < _fs(".kpi .kpi-title") and "text-transform:none" in _kpi_rule(".kpi .kpi-note")))
# (8) contrast: the new title and explanation on the tile, and the 'still working' line on the working box's tint, at least 7:1 by day and by night
_dark33 = dict(_day, **dict(re.findall(r"--([\w-]+)\s*:\s*([^;]+);", _css31[_css31.index('[data-theme="dark"]{'):_css31.index("}", _css31.index('[data-theme="dark"]{'))])))
def _hex33(v, theme):
    v = v.strip(); m = re.fullmatch(r"var\(--([\w-]+)\)", v)
    v = theme.get(m.group(1), "") if m else v
    return v.strip().lstrip("#")[:6]
def _over(rgba, bg):
    r, g, b, a = (float(x) for x in re.fullmatch(r"rgba\(([\d.]+),([\d.]+),([\d.]+),([\d.]+)\)", rgba.replace(" ", "")).groups())
    return "".join(f"{round(a * c + (1 - a) * int(bg[i:i + 2], 16)):02x}" for c, i in ((r, 0), (g, 2), (b, 4)))
_kpi_bg = re.search(r"background:([^;]+)", _kpi_rule(".kpi")).group(1)
_work_bg = re.search(r"background:([^;]+)", _kpi_rule(".working")).group(1)
_c33 = {(n, th): round(_contrast(_hex33(fg, theme), bg(theme)), 2)
        for th, theme in (("day", _day), ("night", _dark33))
        for n, fg, bg in (("title", re.search(r"color:([^;]+)", _kpi_rule(".kpi .kpi-title")).group(1), lambda T: _hex33(_kpi_bg, T)),
                          ("note", re.search(r"(?<![-\w])color:([^;]+)", _kpi_rule(".kpi .kpi-note")).group(1), lambda T: _hex33(_kpi_bg, T)),
                          ("late", "var(--ink)", lambda T: _over(_work_bg, _hex33("var(--paper)", T))))}
_add33("v5.33 contrast stays at least 7:1: the tile title (ink) and its explanation (muted) on the tile, and the 'still working' line on the working box's gold tint, by day and by night" + (f" - LOW: {_c33}" if min(_c33.values()) < 7 else ""), lambda: (
                       len(_c33) == 6 and min(_c33.values()) >= 7 and not _low31))
# ---------------------------------------------------------------- v5.34 (14 Oct 2026; Alex: "make the dashboard click through to get more information where
# applicable for example 7 Works placed elsewhere, this means little without more information so clicking on it should give me what 7 works and where are
# they. the same should be true for all relevant dashboard tiles"). Every tile that stands for a set of things is one link to /boards/{view}/{set}; the set's
# rows (BOARD_SETS) are what the board counts. Hermetic: the fixtures folded here, the routes as written over a faked read model - no Azure, no network, no
# browser, and nothing of the machine's (no font, no locale: dates and numbers are formatted by the app's own tables; the moment is pinned).
checks34 = []
_blp34 = ns["BOARD_LIST_PAGE"]; ns["BOARD_LIST_PAGE"] = 500                              # the service's page size, whatever the machine's setting
def _add34(name, cond):
    """A v5.34 check: an error while evaluating it fails that check, not the run."""
    try:
        ok = bool(cond())
    except Exception as ex:
        print("v5.34 check error:", name[:60], repr(ex)); ok = False
    checks34.append((name, ok))
_soon34 = (__import__("datetime").date.today() + __import__("datetime").timedelta(days=10)).isoformat()   # always "within 30 days", whatever the day the test runs
_pm34 = {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay"}
_ex34 = [{"objectId": "X34-1", "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-08T09:00:00Z", "actor": "loader", "payload": {"inventory": "RF 9601", "museum": "MNAR"}},
         {"objectId": "X34-1", "seq": 2, "type": "MetadataImported", "ts": "2026-10-08T09:00:01Z", "actor": "loader", "payload": {"record": {"inventory": "RF 9601", "title": "Nature morte au panier", "author": "anonyme", "date": "1700"}, "scope": "public"}},
         {"objectId": "X34-1", "seq": 3, "type": "MetadataProposed", "ts": "2026-10-08T09:00:20Z", "actor": {"type": "agent", "id": "folio", "display": "Folio"}, "agent": {"name": "Folio", "model": "gpt-5.4"},
          "payload": {"proposal": {"title_display": {"value": "Nature morte", "confidence": 0.6, "rationale": "x", "rationale_en": "x", "source_fields": ["title"]}}, "data_quality_flags": [], "needs_human": True}},
         {"objectId": "X34-1", "seq": 4, "type": "RecordEdited", "ts": "2026-10-08T10:00:00Z", "actor": _pm34, "payload": {"proposal_seq": 3, "decision": "returned", "reason": "Le titre perd le panier.", "role": ["Curator"]}},
         {"objectId": "X34-2", "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-08T09:00:00Z", "actor": "loader", "payload": {"inventory": "RF 9602", "museum": "MNAR"}},
         {"objectId": "X34-2", "seq": 2, "type": "MetadataImported", "ts": "2026-10-08T09:00:01Z", "actor": "loader", "payload": {"record": {"inventory": "RF 9602", "title": "Paysage d'hiver", "author": "anonyme", "date": "1880", "history": "vente forcée 1941"}, "scope": "public", "provenance_watch": ["vente forcée", "1941"]}},
         {"objectId": "X34-2", "seq": 3, "type": "ProvenanceReviewed", "ts": "2026-10-08T11:00:00Z", "actor": _pm34, "payload": {"outcome": "flagged", "note": "Vente forcée : à documenter avant toute publication.", "watch_terms": ["vente forcée"], "role": ["Curator"]}},
         {"objectId": "X34-3", "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-08T09:00:00Z", "actor": "loader", "payload": {"inventory": "RF 9603", "museum": "MNAR"}},
         {"objectId": "X34-3", "seq": 2, "type": "MetadataImported", "ts": "2026-10-08T09:00:01Z", "actor": "loader", "payload": {"record": {"inventory": "RF 9603", "title": "Vase aux iris", "author": "anonyme", "date": "1900"}, "scope": "public"}},
         {"objectId": "X34-3", "seq": 3, "type": "LoanRequested", "ts": "2026-10-08T12:00:00Z", "actor": _pm34, "payload": {"borrower": "Musée de Gand", "city": "Gand", "country": "Belgique", "loan_from": "2027-03-01", "until": "2027-06-30"}},
         {"objectId": "X34-3", "seq": 4, "type": "LoanDeclined", "ts": "2026-10-08T12:30:00Z", "actor": _pm34, "payload": {"request_seq": 3, "feasibility": {"flag": "NO", "codes": ["condition_unknown"]}, "note": "Trop fragile."}},
         {"objectId": "X34-3", "seq": 5, "type": "ObjectStatusChanged", "ts": "2026-10-09T08:00:00Z", "actor": _pm34, "payload": {"collection_status": "ON_LOAN", "previous_status": "IN_COLLECTION", "reason": "prêt court", "keep_public": True, "borrower": "Musée de Lille", "city": "Lille", "country": "France", "until": "2026-12-31"}},
         {"objectId": "LIC-001", "seq": 11, "type": "LicenceIssued", "ts": "2026-10-07T11:00:00Z", "actor": _julien, "payload": {"licence_id": "LIC-LIC-001-0011", "tier": "RATE_CARD", "fee_eur": 60.0, "request_seq": 4, "issued_by_rule": False}},
         {"objectId": "LIC-001", "seq": 12, "type": "LicenceRequested", "ts": "2026-10-08T09:00:00Z", "actor": _julien, "payload": {"requester": "Agence Nord", "use": "advertising", "format": "web", "territory": "eu", "duration_months": 12}},
         {"objectId": "LIC-001", "seq": 13, "type": "LicenceAssessed", "ts": "2026-10-08T09:00:09Z", "actor": _cachet, "payload": {"tier": "RATE_CARD", "fee_eur": 400.0, "needs_human": True, "issued_by_rule": False, "request_seq": 12}},
         {"objectId": "LIC-001", "seq": 14, "type": "LicenceDeclined", "ts": "2026-10-08T10:00:00Z", "actor": _julien, "payload": {"request_seq": 12, "reason": "Usage publicitaire refusé."}},
         {"objectId": "INFO-0034", "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-08T08:00:00Z", "actor": {"type": "person", "id": "claire@demo", "display": "Claire Moreau"}, "payload": {"inventory": "INFO-0034", "museum": "MNAR", "record_type": "info", "category": "exhibitions", "isSynthetic": True}},
         {"objectId": "INFO-0034", "seq": 2, "type": "MetadataImported", "ts": "2026-10-08T08:00:01Z", "actor": {"type": "person", "id": "claire@demo", "display": "Claire Moreau"}, "payload": {"record": {"inventory": "INFO-0034", "record_type": "info", "category": "exhibitions", "title": "Nocturne d'automne", "title_en": "Autumn late opening", "valid_to": _soon34}, "scope": "PUBLIC-CANDIDATE", "record_type": "info", "isSynthetic": True}}]
_ev34 = events + lic_evs + [_loan_req, _agreed] + [e for e in _ev32 if e["objectId"] != "SYN-0004"] + _ex34   # SYN-0004 is already in `events`
_v34, _p34, _c34 = fold(_ev34)
_b34 = ns["boards"](_v34, _p34, _c34)
_BS = ns["BOARD_SETS"]
_LINES34 = ("not-started", "gone", "pool")                                                   # counts in a sentence under the tiles: an inline link
_TILES34 = {w: [k for k, s in _BS.items() if s["view"] == w and k not in _LINES34 and not k.startswith("rights-")] for w in ("museum", "operator")}
def _bl34(key, lang="en", page=1):
    return ns["board_list"](_BS[key]["view"], key, _v34, _p34, _c34, lang, page=page)
def _blh34(key, lang="en", **kw):
    lst = _bl34(key, lang); return _html.unescape(env.get_template("board_list.html").render(ctx(lang, user, active_tab="boards", version="t", asof="2026-10-14T18:40:09+00:00", **lst, **kw)))
_bh34 = {(w, lang): _html.unescape(env.get_template("boards.html").render(ctx(lang, user, board=_b34, which=w, museum=_b34["museum"], operator=_b34["operator"], active_tab="boards", insights_url="", version="t")))
         for w in ("museum", "operator") for lang in ("en", "fr")}
def _median34(xs):
    xs = sorted(xs); k = max(0, min(len(xs) - 1, int(round(0.5 * (len(xs) - 1))))); return round(xs[k], 1)
def _agree34(key):
    """The set's list against its tile: the list counts its rows; a count tile shows that count; a percentage, a median, a sum is computed from the rows."""
    s, lst = _BS[key], _bl34(key)
    n = lst["count"]; rows = lst["all_rows"]
    if n != len(rows) or len(lst["rows"]) != n:
        return False
    if s["n"] is not None and s["n"](_b34) != n:
        return False
    if key == "visible":
        return lst["value"] == f'{round(100.0 * n / _b34["museum"]["collection"]["objects"], 1)} %'
    if key == "accepted":
        return lst["value"] == f'{round(100.0 * n / _b34["museum"]["cataloguing"]["decided"], 1)} %'
    if key == "undetermined":
        return lst["value"] == f'{round(100.0 * n / _b34["museum"]["collection"]["real"], 1)} %'
    if key == "screened":
        return lst["value"] == f'{round(100.0 * n / _b34["museum"]["collection"]["objects"], 1)} %'
    if key == "ttv":
        return lst["value"] == f'{round(__import__("statistics").median([x["secs"] for x in rows]) / 60, 1)} min'
    if key == "licence-fees":
        return lst["value"] == "%.0f" % sum(x["fee"] for x in rows) and n == _b34["museum"]["licensing"]["issued_open"] + _b34["museum"]["licensing"]["issued_card"] - _b34["museum"]["licensing"]["revoked"]
    if key in ("licence-hours-assistant", "licence-hours-person"):                     # [70: rewritten on purpose - one tile per path, each its true median]
        return lst["value"] == ("—" if not rows else f'{round(__import__("statistics").median([x["hours"] for x in rows]), 1)} h')
    if key in ("runs-p50", "runs-folio"):
        return lst["value"] == f'{_median34([x["folio" if key == "runs-folio" else "secs"] for x in rows])} s'
    if key == "runs-p95":
        xs = sorted(x["secs"] for x in rows); return lst["value"] == f'{round(xs[max(0, min(len(xs) - 1, int(round(0.95 * (len(xs) - 1)))))], 1)} s'
    if key == "runs-under":
        return lst["value"] == f'{n} / {_b34["operator"]["assistants"]["runs"]}'
    if key == "consultations":
        return lst["value"] == f'{sum(1 for x in rows if x["status"] == "ok")}/{n}'
    if key == "loan-money":                                                            # v5.40: fees + costs recovered, rounded down; '—' until the first terms
        return lst["value"] == ("—" if not rows else ns["eur_down"](sum((ns["money"](x["q"]["terms"]["amount_eur"]) for x in rows if x["q"]["terms"]["basis"] != "no-charge"), ns["_Dec"]("0.00"))))
    if key == "loan-partnerships":                                                     # v5.40: each partnership's income once; '—' until the first
        return lst["value"] == ("—" if not rows else ns["eur_down"](sum((ns["money"](p["income_eur"]) for p in {x["q"]["partnership"]["partnership_id"]: x["q"]["partnership"] for x in rows}.values()), ns["_Dec"]("0.00"))))
    if key == "licence-revenue":                                                       # v5.36: invoiced / received excl. VAT, '—' until the first invoice
        return lst["value"] == ("—" if not rows else f'{ns["eur_whole"](sum(x["inv"]["net"] for x in rows))} / {ns["eur_whole"](sum(x["inv"]["received_net"] for x in rows))}')
    return lst["value"] == str(n)
_bad34 = [k for k in _BS if not _agree34(k)]
_rows34 = {k: _blh34(k).count("<tr data-ref=") for k in _BS}
_add34("v5.34 one definition per set: for every set in BOARD_SETS the list's rows are what the tile counts - a count tile shows the number of rows, a percentage, a median, a sum are computed from those rows - and the page shows exactly that many rows (fixture: the test's events, the licences, a loan, the eight Augustins records, a returned proposal, a blocking flag, a declined loan and licence, a work on loan, an entry expiring)"
       + (f" - DISAGREE: {_bad34}" if _bad34 else ""), lambda: (
       not _bad34 and len(_BS) >= 60 and all(_rows34[k] == _bl34(k)["count"] for k in _BS)
       and all(_bl34(k)["count"] > 0 for k in ("placed", "deposits", "undetermined", "signed", "returned", "prov-blocking", "loans-declined", "on-loan", "licences-card",
                                                 "licences-declined", "info-expiring", "consultations", "deferred", "runs-under", "entries-system", "withdrawn", "gone", "pool"))))
_hrefs34 = {(w, lang): re.findall(r'<a class="kpi[^"]*\bdrill" href="(/boards/[^"]+)" id="tile-([^"]+)">', h) for (w, lang), h in _bh34.items()}
_add34("v5.34 every drillable tile is one link - the whole tile an <a> to /boards/{view}/{set}, its id the set, the 'view the list ›' cue inside - on both views, in both languages; the three counts in a sentence and the rights pills link to their lists too",
       lambda: (all(sorted(k for _, k in _hrefs34[(w, lang)]) == sorted(_TILES34[w]) and all(h == f"/boards/{w}/{k}" for h, k in _hrefs34[(w, lang)])
                    for w in ("museum", "operator") for lang in ("en", "fr"))
                and all(_bh34[(w, "en")].count('<span class="kpi-cue" aria-hidden="true">view the list ›</span>') == len(_TILES34[w]) for w in ("museum", "operator"))
                and _bh34[("museum", "fr")].count('<span class="kpi-cue" aria-hidden="true">voir la liste ›</span>') == len(_TILES34["museum"])
                and all(f'<a class="drill-line" href="/boards/museum/{k}">' in _bh34[("museum", "en")] for k in _LINES34)
                and all(f'href="/boards/museum/rights-{st.lower().replace("_", "-")}">' in _bh34[("museum", "en")] for st in _b34["museum"]["rights"]["distribution"])
                and '<a class="kpi titled drill" href="/boards/museum/placed" id="tile-placed"><b>7</b><strong class="kpi-title">Works placed elsewhere</strong>' in _bh34[("museum", "en")]
                and '<a class="kpi titled drill" href="/boards/museum/placed" id="tile-placed"><b>7</b><strong class="kpi-title">Œuvres placées hors les murs</strong>' in _bh34[("museum", "fr")]))
_bv34 = dict(_b34, museum=dict(_b34["museum"], visitors=dict(_b34["museum"]["visitors"], counts=_vcs)), operator=dict(_b34["operator"], visitors=_vo))
_vm34 = _html.unescape(env.get_template("boards.html").render(ctx("en", user, board=_bv34, which="museum", museum=_bv34["museum"], operator=_bv34["operator"], active_tab="boards", insights_url="", version="t")))
_vop34 = _html.unescape(env.get_template("boards.html").render(ctx("en", user, board=_bv34, which="operator", museum=_bv34["museum"], operator=_bv34["operator"], active_tab="boards", insights_url="", version="t")))
_vbox34 = _vm34[_vm34.index('id="visitor-counts"'):_vm34.index("</section>", _vm34.index('id="visitor-counts"'))]
_vgo34 = _vop34[_vop34.index('id="visitor-guide-ops"'):_vop34.index("</section>", _vop34.index('id="visitor-guide-ops"'))]
_add34("v5.34 the tiles with no honest list stay plain boxes - the visitor guide's counts on both views (visitors' questions are not stored: no list exists, by design) and the register's total (the Register tab is that list) - no link, no cue; no set reads the guide",
       lambda: ("<b>44</b>" in _vbox34 and "<b>50</b>" in _vgo34 and 'href="/boards/' not in _vbox34 + _vgo34 and "kpi-cue" not in _vbox34 + _vgo34 and "drill" not in _vbox34 + _vgo34
                and not re.search(r"<a [^>]*class=\"kpi", _vbox34 + _vgo34)
                and len(re.findall(r'<div class="kpi(?: [^"]*)?">', _vbox34)) == 4 and len(re.findall(r'<div class="kpi(?: [^"]*)?">', _vgo34)) == 5
                and f'<div class="kpi"><b>{_b34["operator"]["ledger"]["events"]}</b><span>entries in the register</span></div>' in _vop34
                and not any(w in k for k in _BS for w in ("visitor", "guide", "question", "vg"))
                and "visitors" not in {s["sec"] for s in _BS.values()} and "visitorguide" not in {s["sec"] for s in _BS.values()}))
_pl34 = {lang: _blh34("placed", lang) for lang in ("en", "fr")}
_prow34 = lambda h, ref: h[h.index(f'<tr data-ref="{ref}">'):h.index("</tr>", h.index(f'<tr data-ref="{ref}">'))]
_add34("v5.34 the placed-elsewhere list: the seven works, each with its title, its inventory number, where it is held (the rule's placed_at: 'chambre de commerce, Toulouse'...) and its rights status, each opening the object at its rights lane; sorted by place as a French reader expects (é with e), whatever the machine's locale; both languages",
       lambda: (_bl34("placed")["count"] == 7
                and all(f"Œuvre {i}" in _prow34(_pl34[lang], ref) and f"INV {i}" in _prow34(_pl34[lang], ref) and f"<td>{place}, Toulouse</td>" in _prow34(_pl34[lang], ref)
                        and f'<a href="/objects/{ref}#lane-rights">' in _prow34(_pl34[lang], ref) and 'class="pill rs-' in _prow34(_pl34[lang], ref)
                        for lang in ("en", "fr") for i, (ref, (_, place)) in enumerate(_PLACED32.items()))
                and [x["place"].split(",")[0] for x in _bl34("placed")["all_rows"]] == ["agence des bâtiments de France", "centre culturel municipal", "chambre de commerce", "chambre de commerce", "église des Récollets", "hôtel de ville", "théâtre du Capitole"]   # accents sort with their letter, whatever the locale
                and "<h1 class=\"bl-title\"><span class=\"bl-value\">7</span> Works placed elsewhere</h1>" in _pl34["en"]
                and "<h1 class=\"bl-title\"><span class=\"bl-value\">7</span> Œuvres placées hors les murs</h1>" in _pl34["fr"]
                and "Where the work is held" in _pl34["en"] and "Où l'œuvre se trouve" in _pl34["fr"]))
_dp34, _ud34, _sg34 = _blh34("deposits"), {lang: _blh34("undetermined", lang) for lang in ("en", "fr")}, _blh34("signed")
_add34("v5.34 the other rights lists say what the tile means: the deposit with the owner as the rule credits it ('Dépôt de l'Etat'); the undetermined works with the reason the rule gave, in the reader's language; the signed decisions with the decision, who and when",
       lambda: ("<td>Dépôt de l'Etat</td>" in _prow34(_dp34, "00000083429") and _bl34("deposits")["count"] == _b34["museum"]["rights"]["deposits"] == 1
                and all("Author dates unknown or attribution uncertain: a diligent search is needed; no publication." in _prow34(_ud34["en"], x["rec"]["objectId"])
                        and "Dates d'auteur inconnues ou attribution incertaine" in _prow34(_ud34["fr"], x["rec"]["objectId"]) for x in _bl34("undetermined")["all_rows"])
                and _bl34("undetermined")["count"] >= 1 and f'<span class="bl-value">{_b34["museum"]["rights"]["needs_judgement_pct"]} %</span> Awaiting judgement' in _ud34["en"]
                and "Julien Costa" in _prow34(_sg34, "PUB-001") and "5 Oct 2026, 09:47 UTC" in _prow34(_sg34, "PUB-001") and 'class="pill rs-blocked_depot"' in _prow34(_sg34, "PUB-001")))
_ll34 = {k: _blh34(k) for k in ("loans", "licences", "runs", "ttv", "gone", "entries-person")}
_add34("v5.34 the other lists carry the columns that matter and open the right place: loans at the object's loan lane, licences at its licence lane, the assistants' runs with their own times newest first, the timed validations with their own waits shortest first, the objects gone with the reason, the register's entries by people",
       lambda: ('href="/objects/LIC-001#lane-loan"' in _ll34["loans"] and "Rijksmuseum" in _ll34["loans"] and "Musée de Gand" in _ll34["loans"] and "Loan declined" in _ll34["loans"]
                and 'href="/objects/LIC-001#lane-lic"' in _ll34["licences"] and "Éditions du Nord" in _ll34["licences"] and "Agence Nord" in _ll34["licences"] and "Request declined" in _ll34["licences"]
                and "11.6 s" in _ll34["runs"] and "8.4 s" in _ll34["runs"] and _ll34["runs"].index("11.6 s") < _ll34["runs"].index("8.4 s") and "Folio · Loupe · Cachet" in _ll34["runs"]
                and [x["secs"] for x in _bl34("ttv")["all_rows"]] == sorted(x["secs"] for x in _bl34("ttv")["all_rows"]) and " min</td>" in _ll34["ttv"]
                and "Détruit dans le dégât des eaux du 28 septembre 2026." in _ll34["gone"] and 'href="/objects/LOST-001#lane-coll"' in _ll34["gone"]
                and "Margaux Delaunay" in _ll34["entries-person"] and "Record validated" in _ll34["entries-person"]))
_fr34 = {k: _blh34(k, "fr") for k in _BS}
_en34 = {k: _blh34(k, "en") for k in _BS}
_add34("v5.34 every list page reads in English and in French - title, sentence, columns, the way back, the moment - with no untranslated key left",
       lambda: (all("‹ Back to the dashboard" in h and 'lang="en"' in h and "Figures as of 14 Oct 2026, 18:40:09 UTC, computed from the register" in h for h in _en34.values())
                and all("‹ Retour au tableau de bord" in h and 'lang="fr"' in h and "Chiffres du 14 oct. 2026, 18:40:09 UTC, calculés à partir du registre" in h for h in _fr34.values())
                and not any(re.search(r"\b(bl|board)\.[a-z]", h) for h in list(_en34.values()) + list(_fr34.values()))
                and all(f'href="/boards?which={_BS[k]["view"]}"' in _en34[k] for k in _BS)
                and "The museum's own works held at another institution" in _en34["placed"] and "Les œuvres du musée déposées dans une autre institution" in _fr34["placed"]
                and all(x in _html.unescape(env.get_template("board_list.html").render(ctx(lang, user, active_tab="boards", version="t", asof=None, **ns["board_list"]("museum", "placed", {}, {}, {}, lang))))
                        for lang, x in (("en", "Nothing in this list yet."), ("fr", "Rien dans cette liste pour l'instant."), ("en", "Computed just now from the register · t")))))
_raw34 = {k: [x for x in (r"MetadataProposed", r"RecordValidated", r"RightsDetermined", r"AssistantsCompleted", r"\bE-0\d", r"saga", r"gpt-", r"\bNone\b", r"\{'") if re.search(x, _en34[k] + _fr34[k])]
          for k, sp in _BS.items() if sp["view"] == "museum"}
_add34("v5.34 the museum view's lists keep the board's voice rule: no event type names, release codes, model names or raw values, in either language" + (f" - RAW: {[(k, v) for k, v in _raw34.items() if v][:3]}" if any(_raw34.values()) else ""),
       lambda: not any(_raw34.values()) and len(_raw34) == 60)   # v5.36: 54 + the licence-revenue list; v5.40: + the rights-ready list, + the three loan-money lists; [70: rewritten on purpose - the licence time, one list per path: 59 + 1]
ns["BOARD_LIST_PAGE"] = 4
_pg34 = [_bl34("objects", page=p) for p in (1, 2, 3, 4, 5, 6, 7)]
ns["BOARD_LIST_PAGE"] = 500
_add34("v5.34 a long list pages through every row once (500 a page in service; 4 here): the pages hold all the rows, none twice, and say which rows they show",
       lambda: (sum(len(p["rows"]) for p in _pg34[:_pg34[0]["pages"]]) == _b34["museum"]["collection"]["objects"]
                and len({r["ref"] for p in _pg34[:_pg34[0]["pages"]] for r in p["rows"]}) == _b34["museum"]["collection"]["objects"]
                and _pg34[0]["pages"] == -(-_b34["museum"]["collection"]["objects"] // 4) and _pg34[-1]["page"] == _pg34[0]["pages"]))
# the routes as written: /boards and /boards/{view}/{set} over a faked read model; the same check on both (signed in, whatever the role)
class _App34:
    def get(self, *a, **k): return lambda f: f
class _Req34:
    def __init__(self, who=None): self.session = {"user": who} if who else {}; self.query_params = {}
_reads34 = []
_m34 = {"at": __import__("datetime").datetime(2026, 10, 14, 18, 40, 9, tzinfo=__import__("datetime").timezone.utc).timestamp(), "view": _v34, "events": _p34, "counts": _c34}
_r34 = dict(ns, app=_App34(), HTMLResponse=object, Request=object, HTTPException=_HTTPExc, render=lambda request, name, **kw: (name, kw), lang_of=lambda request: "en",
            read_model=lambda force=False: _reads34.append(1) or _m34, visitor_counts=lambda days=7: None, VERSION=_wb_version)
exec(src[src.index('def current_user('):src.index('@app.get("/login")')], _r34)
exec(src[src.index('def boards_page('):src.index('# ----------------------------------------------------------------------------- loans (v5.22')], _r34)
def _route34(f, *a):
    try:
        return f(*a)
    except _HTTPExc as ex:
        return ex
_out34 = {"anon_board": _route34(_r34["boards_page"], _Req34(None), "museum"), "anon_list": _route34(_r34["board_list_page"], _Req34(None), "museum", "placed")}
_reads_anon34 = len(_reads34)
_norole34 = {"name": "Visiteur Entra", "roles": [], "upn": "x@demo", "mode": "entra"}
_out34.update(norole_board=_route34(_r34["boards_page"], _Req34(_norole34), "museum"), norole_list=_route34(_r34["board_list_page"], _Req34(_norole34), "museum", "placed"),
              cur_list=_route34(_r34["board_list_page"], _Req34(_cur), "museum", "placed"), cur_board=_route34(_r34["boards_page"], _Req34(_cur), "museum"),
              wrong_view=_route34(_r34["board_list_page"], _Req34(_cur), "operator", "placed"), unknown=_route34(_r34["board_list_page"], _Req34(_cur), "museum", "visitor-questions"))
_add34("v5.34 the list route checks what /boards checks, no more, no less: signed out, both send to sign-in (307 to /login) before reading anything; signed in without any role, both answer (/boards has no role gate - see the report); an unknown set, a visitor-question set or a set asked on the other view is a 404",
       lambda: (all(isinstance(_out34[k], _HTTPExc) and _out34[k].status_code == 307 and _out34[k].headers.get("Location") == "/login" for k in ("anon_board", "anon_list"))
                and _reads_anon34 == 0
                and _out34["norole_board"][0] == "boards.html" and _out34["norole_list"][0] == "board_list.html" and _out34["cur_list"][0] == "board_list.html"
                and _out34["norole_list"][1]["count"] == _out34["cur_list"][1]["count"] == 7
                and all(isinstance(_out34[k], _HTTPExc) and _out34[k].status_code == 404 for k in ("wrong_view", "unknown"))))
_bpage34 = _html.unescape(env.get_template(_out34["cur_board"][0]).render(ctx("en", _cur, **_out34["cur_board"][1])))
_lpage34 = _html.unescape(env.get_template(_out34["cur_list"][0]).render(ctx("en", _cur, **_out34["cur_list"][1])))
_asof34 = lambda h: re.search(r'<p class="muted small asof">([^<]+)</p>', h).group(1)
_add34("v5.34 the list shows the same 'as of' moment as the board (the read model's fold time, to the second, UTC) and the board's version; the tile's title and count; 'Back to the dashboard' on top and at the foot [rewritten on purpose - 47]",
       lambda: (_asof34(_bpage34) == _asof34(_lpage34) == f"Figures as of 14 Oct 2026, 18:40:09 UTC, computed from the register · {_wb_version.split(' · ')[0]}"
                and _out34["cur_board"][1]["asof"] == _out34["cur_list"][1]["asof"] == "2026-10-14T18:40:09+00:00"
                and '<span class="bl-value">7</span> Works placed elsewhere' in _lpage34 and _lpage34.count('href="/boards?which=museum">‹ Back to the dashboard</a>') == 2
                and _lpage34.count("<tr data-ref=") == 7 and 'href="/boards/museum/placed" id="tile-placed"' in _bpage34))
_cssv34 = re.sub(r"/\*.*?\*/", "", css)
_rule34 = lambda sel: _cssv34[_cssv34.index(sel + "{") + len(sel) + 1:_cssv34.index("}", _cssv34.index(sel + "{"))]
_dark34 = dict(_day, **dict(re.findall(r"--([\w-]+)\s*:\s*([^;]+);", _cssv34[_cssv34.index('[data-theme="dark"]{'):_cssv34.index("}", _cssv34.index('[data-theme="dark"]{'))])))
_tok34 = lambda v, T: T[re.fullmatch(r"var\(--([\w-]+)\)", v.strip()).group(1)].strip().lstrip("#")[:6]
_hov34 = re.search(r"background:([^;]+)", _rule34(".board-kpis a.kpi.drill:hover")).group(1)
_ring34 = re.search(r"outline:(\d+)px solid ([^;]+)", _rule34(".board-kpis a.kpi.drill:focus-visible,.board a.drill-line:focus-visible,.board a.drill-pill:focus-visible,.bl-back a:focus-visible"))
_cr34 = {(fg, bg, th): round(_contrast(_tok34(f, T), _tok34(b, T)), 2)
        for th, T in (("day", _day), ("night", _dark34))
        for fg, f in (("cue", re.search(r"(?<![-\w])color:([^;]+)", _rule34(".kpi .kpi-cue")).group(1)), ("title", "var(--ink)"), ("note", "var(--muted)"), ("number", "var(--brand)"),
                      ("gold number", "var(--gold-text)"), ("bad number", "var(--bad)"), ("ok number", "var(--ok)"), ("ring", _ring34.group(2)), ("line link", "var(--link)"))
        for bg, b in (("tile", "var(--paper)"), ("hover", _hov34))}
_add34("v5.34 the link tiles keep 7:1: the cue, the title, the explanation and every number colour on the tile and on its hover tint, the line links, and the keyboard ring (3px) against the card, by day and by night; the stylesheet's own pairs still pass; nothing on a tile moves (no transition or animation), so a machine with animations off sees the same"
       + (f" - LOW: {sorted((v, k) for k, v in _cr34.items() if v < 7)[:4]}" if min(_cr34.values()) < 7 else ""),
       lambda: (min(_cr34.values()) >= 7 and len(_cr34) == 36 and not _low31 and int(_ring34.group(1)) >= 3
                and "text-decoration:underline" in _rule34(".board-kpis a.kpi.drill:hover .kpi-cue,.board-kpis a.kpi.drill:focus-visible .kpi-cue")
                and not re.search(r"(?<![-\w])(transition|animation|transform)\s*:", _cssv34[_cssv34.index(".board-kpis a.kpi.drill{"):_cssv34.index(".bl-grid td.num{")])))
# the board v5.33 computed on this very fixture (its boards() run once on 14 Oct 2026, the visitor page's address - a setting of the machine - left out)
_PIN34 = json.loads('{"museum":{"cataloguing":{"acceptance_pct":92.3,"accepted_as_is":11,"decided":13,"edited":1,"n_timed":3,"proposals":10,"returned":1,"time_to_validate_median_min":30.0},"collection":{"awaiting_review":7,"catalogued":11,"gone":3,"not_started":6,"objects":26,"on_loan":1,"published":1,"real":24,"visible_pct":3.8},"information":{"awaiting_validation":2,"entries":3,"expired":1,"expiring_30d":1,"published":1},"licensing":{"declined":1,"fees_eur":60.0,"issued_card":1,"issued_open":1,"licensable":1,"licensable_public":0,"public_domain_text":3,"requests":3,"revoked":0,"waiting":0},"partnerships":{"agreed":1,"declined":1,"feasible_decided":1,"on_loan":1,"requests":2,"waiting":0},"pool":{"answered":0,"objects":1},"provenance":{"blocking":1,"deferred":1,"flagged":4,"grades":{"incomplet":2,"probable":2},"read":3,"researched":4,"researched_pct":15.4,"screened":26,"screened_pct":100.0,"source":{"answered":3,"asked":4,"down":1,"last_outage":"2026-10-05T16:06:50Z"},"with_national":2},"rights":{"confirmed_by_person":1,"deposits":1,"deposits_pct":4.2,"distribution":{"BLOCKED_DEPOT":1,"IN_COPYRIGHT":2,"NOT_CLEARED":12,"PUBLIC_DOMAIN":3,"UNDETERMINED":6},"needs_judgement":6,"needs_judgement_pct":25.0,"placed":7},"visitors":{"counts":null,"languages":12,"questions":null,"resolved_pct":null,"since":"2026-10-06"}},"operator":{"assistants":{"folio_p50_s":8.2,"folio_p95_s":11.6,"loupe_verdicts":{"needs_attention":1},"runs":2,"target_s":20,"total_p50_s":8.4,"total_p95_s":11.6,"under_target":2},"ledger":{"by_agent":37,"by_person":39,"by_system":12,"by_type":{"AssistantsCompleted":2,"AssistantsRequested":4,"LicenceAssessed":3,"LicenceDeclined":1,"LicenceIssued":2,"LicenceRequested":3,"LoanAgreed":1,"LoanDeclined":1,"LoanRequested":2,"MetadataImported":30,"MetadataProposed":10,"ObjectRegistered":30,"ObjectStatusChanged":4,"ProposalChecked":1,"ProvenanceAssessed":4,"ProvenanceDeferred":1,"ProvenanceReviewed":3,"Published":4,"RecordEdited":3,"RecordValidated":13,"RightsDetermined":18,"RightsSeeded":3,"Unpublished":2},"events":145,"objects":26},"publishing":{"published":1,"withdrawn":2},"visitors":null}}')
def _unpinned34(b):
    b = json.loads(json.dumps({k: v for k, v in b.items() if k != "links"}, default=str, sort_keys=True)); b["museum"]["visitors"].pop("url", None)
    for k in ("invoices", "invoiced_eur", "received_eur", "revenue_tile", "ready_waiting",
              "hours_by_assistant", "n_by_assistant", "hours_by_person", "n_by_person"):   # [70: rewritten on purpose - the time to licence per path (test_licence_time.py); the pin's overall median left]   # v5.36: the revenue tile's figures are new (checked in the v5.36 block); v5.40: the rights-ready tile (its own block); every older number stays pinned
        b["museum"]["licensing"].pop(k, None)
    for k in ("terms_recorded", "terms_missing", "no_charge", "fees_eur", "cost_recovered_eur", "money_tile", "partnership_count", "partnership_loans",
              "partnership_income_eur", "partnership_per_year_eur", "partnership_tile"):   # v5.40 (unit 42): the money on loans - its own block
        b["museum"]["partnerships"].pop(k, None)
    return b
_add34("v5.34 changes no number and no meaning: on the combined fixture the board is, key for key and number for number, what v5.33 computed (pinned 14 Oct 2026 from the v5.33 boards()), plus the tiles' links "
       "[70: rewritten on purpose - the overall licence median (0.0, the lower of two licences) left the pin; the two paths' medians are checked in test_licence_time.py]",
       lambda: (_unpinned34(_b34) == _PIN34
                and set(_b34) == {"museum", "operator", "links"} and _b34["links"] == {k: f"/boards/{s['view']}/{k}" for k, s in _BS.items()}))
_add34("v5.34 the version line carries v5.34 in French, v5.33 after it", lambda: (   # v5.35 leads (its own check)
       "· v5.34 · 14 Oct 2026 · tableaux de bord : chaque tuile qui compte des choses ouvre leur liste" in _wb_version and "« Œuvres placées hors les murs » : lesquelles, où" in _wb_version
       and "· v5.33 · 14 Oct 2026 · la page d'un objet suit les assistants" in _wb_version))
ns["BOARD_LIST_PAGE"] = _blp34
checks_consent += checks34
# ---------------------------------------------------------------- v5.35 (16 Oct 2026; Alex, 15 Oct 15:54: "the 5x claim is an object with no record and
# manual cataloguing"). Catalogue by hand an object with no proposal: the photograph beside the seven fields of the M1 bar, a reason for each field left
# empty, one RecordValidated in the person's name. The routes as written over a faked read model and a faked ledger - no Azure, no network, no browser.
checks35 = []
def _add35(name, cond):
    """A v5.35 check: an error while evaluating it fails that check, not the run."""
    try:
        ok = bool(cond())
    except Exception as ex:
        print("v5.35 check error:", name[:60], repr(ex)); ok = False
    checks35.append((name, ok))
_m35 = {"type": "system", "id": "m1-intake", "display": "M1 set-up"}
_entry35 = {"inventory": "MNAR 2026.40.1", "designation": "tableau : Portrait de fillette", "technique": "huile sur toile", "dimensions": "H. 65 ; L. 54,5",
            "author": "BOILLY Louis Léopold (1761-1845)", "date": "En 1807", "acquisition_mode": "achat en vente publique", "acquisition_date": "1999"}
def _reg35(ref, extra=(), entry=None):
    rec = {"inventory": "MNAR 2026.40." + ref[-1], "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True, "museum_name": "Musée National des Arts Réunis"}
    if entry:
        rec["register_entry"] = dict(entry, inventory=rec["inventory"])
    return [{"objectId": ref, "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-16T07:00:00Z", "actor": _m35,
             "payload": {"ref": ref, "inventory": "MNAR 2026.40." + ref[-1], "museum": "MNAR", "source": "intake", "isSynthetic": True, "m1": {"set": "M1-intake-2026-10-16", "half": "manual", "pair": 1, "spare": False, "inputs": "archive" if entry else "photo"}}},
            {"objectId": ref, "seq": 2, "type": "MetadataImported", "ts": "2026-10-16T07:00:01Z", "actor": _m35,
             "payload": {"record": rec, "source": "intake"}},
            {"objectId": ref, "seq": 3, "type": "MediaAttached", "ts": "2026-10-16T07:00:02Z", "actor": _m35, "payload": {"blob": ref + "/original.jpg", "thumb": True}}] + [dict(e, objectId=ref, seq=4 + i) for i, e in enumerate(extra)]
_ev35 = (_reg35("H35-1", entry=_entry35)
         + _reg35("H35-2", [{"type": "AssistantsRequested", "ts": "2026-10-16T07:01:00Z", "actor": _pm34, "payload": {"reason": "x", "after": "asked_again"}}])
         + _reg35("H35-3", entry=_entry35, extra=[{"type": "MetadataProposed", "ts": "2026-10-16T07:02:00Z", "actor": {"type": "agent", "id": "folio", "display": "Folio"}, "agent": {"name": "Folio", "model": "gpt-5.4"},
                             "payload": {"proposal": {"title_display": {"value": None, "gap": True, "gap_fr": "x", "gap_en": "x", "confidence": 0.0}}, "data_quality_flags": [], "needs_human": True}}])
         + _reg35("H35-4", [{"type": "RecordValidated", "ts": "2026-10-16T07:03:00Z", "actor": _pm34, "payload": {"proposal_seq": None, "decision": "catalogued_by_hand", "record_after": {"inventory": "MNAR 2026.40.4", "title": "Tableau : paysage", "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True}, "gaps": {"date": "non daté"}}}])
         + _reg35("H35-5", [{"type": "ObjectStatusChanged", "ts": "2026-10-16T07:04:00Z", "actor": _pm34, "payload": {"collection_status": "MISSING", "reason": "x"}}]))
_v35, _p35, _c35 = fold(_ev35 + [e for e in events if e["objectId"] in ("INFO-0001", "M1111160020167")])
class _App35:
    def get(self, *a, **k): return lambda f: f
    def post(self, *a, **k): return lambda f: f
_hand35 = dict(ns, app=_App35(), HTMLResponse=object, Request=object)
exec(src[src.index('# ----------------------------------------------------------------------------- v5.35 (16 Oct 2026): catalogue by hand'):src.index('# ----------------------------------------------------------------------------- v5.26 (12 Oct 2026 night): the visitor box')], _hand35)
_add35("v5.35 the version line keeps v5.35 in French, right after v5.35.1 - the hand form with the archive entry beside the photograph, a reason per empty field, both on the edit page - and v5.34 after it",   # v5.35.1 leads (its own check)
       lambda: ("· v5.35 · 16 Oct 2026 · cataloguer à la main un objet sans proposition : la photographie et, s'il y en a une, l'inscription au registre d'inventaire (archive)" in _wb_version
                and "la photographie et l'inscription aussi sur la fiche et sur la page de modification d'une proposition" in _wb_version
                and "· v5.34 · 14 Oct 2026 · tableaux de bord : chaque tuile qui compte des choses ouvre leur liste" in _wb_version))
_add35("v5.35 the hand form keeps the protocol's seven fields, in their order (title, author, date, technique, dimensions, description, keywords) - v5.35.1 adds Bar v2's four among them",
       lambda: [f for f in _hand35["HAND_FIELDS"] if f in ("title", "author", "date", "technique", "dimensions", "description", "keywords")]
               == ["title", "author", "date", "technique", "dimensions", "description", "keywords"])
_add35("v5.35 only where there is nothing to review: an object with no record and no proposal - yes; assistants at work, a proposal waiting, already validated, left the collection, practical information, an imported record with a proposal - no",
       lambda: ([_hand35["hand_ready"](_v35[r]) for r in ("H35-1", "H35-2", "H35-3", "H35-4", "H35-5", "INFO-0001", "M1111160020167")] == [True, False, False, False, False, False, False]
                and _hand35["hand_ready"](None) is False))
_hr35 = _hand35["hand_record"]({"inventory": "MNAR 2026.40.1", "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True},
                               {"f_title": "  Tableau :  portrait de fillette ", "f_author": "L. Boilly", "f_date": "", "g_date": "non daté — aucune inscription",
                                "f_technique": "huile sur toile", "g_technique": "ignored: the field is filled", "f_dimensions": "", "f_description": "Fillette debout.\nSigné en bas à gauche.",
                                "f_keywords": "portrait, jeune fille;capeline,", "g_keywords": ""})
_add35("v5.35 the record after: spaces tidied (the description keeps its lines), keywords written ' ; ', an empty field never overwrites the intake value, a reason kept only for a field left empty",
       lambda: (_hr35[0] == {"inventory": "MNAR 2026.40.1", "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True, "title": "Tableau : portrait de fillette", "author": "L. Boilly",
                             "technique": "huile sur toile", "description": "Fillette debout.\nSigné en bas à gauche.", "keywords": "portrait ; jeune fille ; capeline"}
                and sorted(_hr35[1]) == ["author", "description", "keywords", "technique", "title"] and _hr35[2] == {"date": "non daté — aucune inscription"}))
class _Redir35:
    def __init__(self, url, status_code=307): self.url, self.status_code = url, status_code
class _Form35(dict):
    def get(self, k, d=None): return dict.get(self, k, d)
class _Req35:
    def __init__(self, who, form=None, csrf="tok"):
        self.session = {"user": who, "csrf": csrf}; self._form = _Form35(form or {})
    async def form(self): return self._form
_written35 = []
_cur35 = {"name": "Margaux Delaunay", "roles": ["Curator"], "upn": "margaux@demo", "mode": "simulated"}
_doc35 = {"name": "Samir Benhamou", "roles": ["DocumentationOfficer"], "upn": "samir@demo", "mode": "simulated"}
_hand35.update(read_model=lambda force=False: {"view": _v35}, write_event=lambda ref, etype, payload, user, refresh=True: _written35.append((ref, etype, payload, user["upn"])) or {},
               render=lambda request, name, **kw: (name, kw), lang_of=lambda request: "en", HTTPException=_HTTPExc, RedirectResponse=_Redir35,
               csrf_token=lambda request: request.session.get("csrf"), title_of=title_of, i18n=i18n)
exec(src[src.index('def current_user('):src.index('@app.get("/login")')], _hand35)
exec(src[src.index('def csrf_token('):src.index('def _container(')], _hand35)
exec(src[src.index('def _redirect_done('):src.index('def merged_record(')], _hand35)
def _call35(fn, *a):
    try:
        out = fn(*a)
        return __import__("asyncio").run(out) if __import__("inspect").iscoroutine(out) else out
    except _HTTPExc as ex:
        return ("HTTP", ex.status_code)
_g35 = _call35(_hand35["catalogue_form"], _Req35(_cur35), "H35-1")
_add35("v5.35 GET /objects/{ref}/catalogue (a curator): the hand form with the seven fields, the dimensions pre-filled from intake, nothing else pre-filled",
       lambda: (_g35[0] == "catalogue.html" and _g35[1]["fields"] == _hand35["HAND_FIELDS"] and _g35[1]["values"] == {"f_dimensions": "H. 65 ; L. 54,5 cm"}
                and _g35[1]["csrf"] == "tok" and _g35[1]["title"] == "MNAR 2026.40.1"))
_add35("v5.35 GET: a documentation officer is refused (a curator's signature); an object with something to review or already validated goes back to its page",
       lambda: (_call35(_hand35["catalogue_form"], _Req35(_doc35), "H35-1") == ("HTTP", 403)
                and all(getattr(_call35(_hand35["catalogue_form"], _Req35(_cur35), r), "url", "") == f"/objects/{r}#lane-cat" for r in ("H35-3", "H35-4", "H35-2"))
                and _call35(_hand35["catalogue_form"], _Req35(_cur35), "NOPE") == ("HTTP", 404)))
_fresh35 = dict(_hand35, read_model=lambda force=False: {"view": {}}, fresh_object=lambda ref: (_v35.get(ref), []))
exec(src[src.index('def _hand_object('):src.index('@app.get("/objects/{ref}/catalogue"')], _fresh35)
_add35("v5.35 an object registered moments ago, not yet in the shared copy, is read from its own events (and an unknown one is 404)",
       lambda: (_fresh35["_hand_object"]("H35-1")["objectId"] == "H35-1" and _call35(_fresh35["_hand_object"], "NOPE") == ("HTTP", 404)))
_written35.clear()
_ok35 = _call35(_hand35["catalogue_submit"], _Req35(_cur35, {"csrf": "tok", "f_title": "Tableau : portrait de fillette en pied", "f_author": "anonyme", "f_date": "", "g_date": "non daté",
                                                         "f_technique": "huile sur toile", "f_dimensions": "H. 65 ; L. 54,5 cm", "f_description": "Fillette debout.", "f_keywords": "portrait, jeune fille, capeline"}), "H35-1")
_add35("v5.35 POST: one RecordValidated in the person's name - decision catalogued_by_hand, no proposal, the record after, the fields written, the gap with its reason - then the object's page says so",
       lambda: (len(_written35) == 1 and _written35[0][:2] == ("H35-1", "RecordValidated") and _written35[0][3] == "margaux@demo"
                and _written35[0][2]["decision"] == "catalogued_by_hand" and _written35[0][2]["proposal_seq"] is None and _written35[0][2]["gaps"] == {"date": "non daté"}
                and _written35[0][2]["record_after"]["title"] == "Tableau : portrait de fillette en pied" and _written35[0][2]["record_after"]["keywords"] == "portrait ; jeune fille ; capeline"
                and _written35[0][2]["fields"] == ["author", "description", "dimensions", "keywords", "technique", "title"] and _written35[0][2]["role"] == ["Curator"]
                and _ok35.url == "/objects/H35-1?done=cat_hand#lane-cat" and _ok35.status_code == 303))
_written35.clear()
_req35 = _Req35(_cur35, {"csrf": "tok", "f_title": " ", "g_date": "non daté"})
_empty35 = _call35(_hand35["catalogue_submit"], _req35, "H35-1")
_add35("v5.35 POST with nothing filled writes nothing: back to the form, with the reason typed kept and the error in the reader's language",
       lambda: (_written35 == [] and _empty35.url == "/objects/H35-1/catalogue" and _req35.session.get("flash_error") == i18n.t("en", "hand.err.empty")
                and _req35.session.get("hand_values", {}).get("g_date") == "non daté"))
_written35.clear()
_add35("v5.35 POST: an expired form (csrf) is refused, a documentation officer is refused, and an object with a proposal or already validated writes nothing",
       lambda: (_call35(_hand35["catalogue_submit"], _Req35(_cur35, {"csrf": "old", "f_title": "x"}), "H35-1") == ("HTTP", 400)
                and _call35(_hand35["catalogue_submit"], _Req35(_doc35, {"csrf": "tok", "f_title": "x"}), "H35-1") == ("HTTP", 403)
                and getattr(_call35(_hand35["catalogue_submit"], _Req35(_cur35, {"csrf": "tok", "f_title": "x"}), "H35-3"), "url", "") == "/objects/H35-3#lane-cat"
                and getattr(_call35(_hand35["catalogue_submit"], _Req35(_cur35, {"csrf": "tok", "f_title": "x"}), "H35-4"), "url", "") == "/objects/H35-4#lane-cat"
                and _written35 == []))
_rec35 = _v35["H35-4"]
_add35("v5.35 the fold reads a hand validation like any other: validated, the record is the record after, the lane done, the gap kept in the validation; the boards do not count it as an acceptance",
       lambda: (_rec35["status"] == "VALIDATED" and _rec35["record"]["title"] == "Tableau : paysage" and _rec35["lanes"]["cat"] == "done" and _rec35["validation"]["gaps"] == {"date": "non daté"}
                and [x["kind"] for x in ns["_decision_rows"]({"recs": [_rec35], "per_obj": _p35})] == [None]))
_ctx35 = lambda lang, who=_cur35, **kw: ctx(lang, who, rec=_v35["H35-1"], record=_v35["H35-1"]["record"], fields=_hand35["HAND_FIELDS"], values={"f_dimensions": "H. 65 ; L. 54,5 cm"},
                                         title="MNAR 2026.40.1", csrf="t", error=None, active_tab="queue", **kw)
_cat35 = {lang: env.get_template("catalogue.html").render(_ctx35(lang)) for lang in ("fr", "en")}
_add35("v5.35 the hand form renders in both languages: the photograph beside the fields, what arrived (inventory, measurements), every field with its reason (v5.35.1: eleven of each), the dimensions pre-filled, one form with its csrf, posted to the hand route",
       lambda: all(('<img src="/images/H35-1/original"' in h and h.count('name="f_') == len(_hand35["HAND_FIELDS"]) == 11 and h.count('name="g_') == 11 and 'name="f_description"' in h and "<textarea" in h
                    and 'value="H. 65 ; L. 54,5 cm"' in h and "MNAR 2026.40.1" in h and h.count("<form") == 1 == h.count('name="csrf"')
                    and 'action="/objects/H35-1/catalogue"' in h) for h in _cat35.values()))
_add35("v5.35 the hand form says the bar under each field and the no-invention rule, in the reader's language - never a raw key",
       lambda: (all(i18n.t("en", "hand.bar." + f) in _html.unescape(_cat35["en"]) and i18n.t("fr", "hand.bar." + f) in _html.unescape(_cat35["fr"]) for f in _hand35["HAND_FIELDS"])
                and "Nothing invented" in _html.unescape(_cat35["en"]) and "Rien d'inventé" in _html.unescape(_cat35["fr"])
                and not re.search(r"hand\.[a-z.]+", _cat35["en"] + _cat35["fr"])))
def _obj35(ref, who=_cur35, can_validate=True, lang="en"):
    rec = _v35[ref]
    return env.get_template("object.html").render(ctx(lang, who, rec=rec, record=rec.get("record") or {}, rec_status=rec.get("status"), proposals=[{**p, "rows": i18n.proposal_rows(rec.get("record") or {}, p.get("proposal") or {}, lang), "flags": [], "check": None, "tools": []} for p in rec.get("proposals", [])],
                                                      source_museum=None, events=_p35.get(ref, []), title=title_of(rec, lang), info_note=None, lanes=rec["lanes"], rx=i18n.rights_texts(rec.get("rights_decision"), lang),
                                                      can_cat=True, can_validate=can_validate, can_rights=False, can_prov=True, can_collection=True, csrf="t", done=None, flash_error=None,
                                                      rights_statuses=list(ns["DECISION_STATUSES"]), collection_statuses=ns["COLLECTION_STATUSES"]))
_add35("v5.35 the object page offers 'Catalogue by hand' to a curator only where there is nothing to review - not to a documentation officer, not with the assistants at work, a proposal waiting, a validation or an object gone",
       lambda: ('href="/objects/H35-1/catalogue"' in _obj35("H35-1") and "Catalogue by hand" in _obj35("H35-1") and "Cataloguer à la main" in _obj35("H35-1", lang="fr")
                and not any('/catalogue"' in _obj35(r) for r in ("H35-2", "H35-3", "H35-4", "H35-5"))
                and '/catalogue"' not in _obj35("H35-1", who=_doc35, can_validate=False)))
_ed35 = env.get_template("edit.html").render(ctx("en", _cur35, rec=_v35["H35-3"], record=_v35["H35-3"]["record"], prop=_v35["H35-3"]["proposals"][-1],
                                                 rows=i18n.proposal_rows(_v35["H35-3"]["record"], _v35["H35-3"]["proposals"][-1].get("proposal") or {}), title="MNAR 2026.40.3", csrf="t", can_validate=True))
_add35("v5.35 the proposal's edit page shows the object's photograph and measurements too, so neither half switches tabs; a record without a photograph shows none",
       lambda: ('<img src="/images/H35-3/original"' in _ed35 and i18n.sep("H. 65 ; L. 54,5 cm") in _ed35 and _ed35.count("<form") == _ed35.count('name="csrf"') == 1
                and "/images/FX-001/original" not in out["edit-FX-001-en"] and not view["FX-001"]["record"].get("has_image")))
_heads35 = {lang: [i18n.label("regfield", k, lang) for k in ("inventory", "designation", "technique", "dimensions", "author", "date", "acquisition_mode", "acquisition_date")] for lang in ("fr", "en")}
_add35("v5.35 (inputs b) the hand form shows the archive entry beside the photograph - the arrêté's headings, every line as registered, in both languages - and never puts it into a field",
       lambda: all((all(h in _html.unescape(_cat35[lang]) for h in _heads35[lang]) and i18n.t(lang, "reg.title") in _html.unescape(_cat35[lang])
                    and all(v in _html.unescape(_cat35[lang]) for v in ("tableau : Portrait de fillette", "BOILLY Louis Léopold (1761-1845)", "En 1807", "achat en vente publique", "1999"))
                    and not re.search(r'value="(tableau|BOILLY|En 1807|huile|achat)', _cat35[lang]) and not re.search(r"\breg\.(title|note)\b", _cat35[lang])) for lang in ("fr", "en")))
_add35("v5.35 (inputs b) the object page shows the entry in its record card, so both halves see it; an object that came without one shows none",
       lambda: ("Inventory register — the object's entry (archive)" in _html.unescape(_obj35("H35-1")) and "tableau : Portrait de fillette" in _html.unescape(_obj35("H35-1"))
                and "Registre d'inventaire" in _html.unescape(_obj35("H35-1", lang="fr")) and "register-entry" not in _obj35("H35-4") and "register-entry" not in _obj35("H35-2")))
_add35("v5.35 (inputs b) the proposal's edit page shows the entry beside the photograph too",
       lambda: "register-entry" in _ed35 and "tableau : Portrait de fillette" in _html.unescape(_ed35) and "Date of acquisition" in _html.unescape(_ed35))
_hrb35 = _hand35["hand_record"](_v35["H35-1"]["record"], {"f_description": "Fillette debout.", "f_dimensions": "H. 65 ; L. 54,5 cm"})
_add35("v5.35 (inputs b) the record after holds what the person wrote; the archive entry rides along untouched and never becomes the record's title, author, date or materials",
       lambda: (sorted(_hrb35[1]) == ["description", "dimensions"] and _hrb35[0]["register_entry"] == _v35["H35-1"]["record"]["register_entry"]
                and not ({"title", "author", "date", "technique", "keywords"} & set(_hrb35[0]))))
checks_consent += checks35
# ---------------------------------------------------------------- v5.35.1: Bar v2, the basic
# catalogue record - the hand form takes Folio's eleven fields under the record's own names, the rule under each in French and English; the POST reads them
# through HAND_FIELDS, its logic unchanged. The assisted half is checked, not changed: the edit page offers every field, the inscription included.
checks351 = []
def _add351(name, cond):
    """A v5.35.1 check: an error while evaluating it fails that check, not the run."""
    try:
        ok = bool(cond())
    except Exception as ex:
        print("v5.35.1 check error:", name[:60], repr(ex)); ok = False
    checks351.append((name, ok))
import ast as _ast351
def _const351(path, name):
    """A module-level constant read from a file's source without importing it (folio_v0 and the stopwatch need what the Workbench does not)."""
    for node in _ast351.parse(open(path, encoding="utf-8").read()).body:
        if isinstance(node, _ast351.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return _ast351.literal_eval(node.value)
    raise KeyError(name)
_REPO351 = os.path.dirname(os.path.dirname(os.path.realpath(WB)))   # src/workbench -> the repository's root
_bar351 = ("title", "author", "date", "technique", "dimensions", "period", "school", "subject", "inscription", "description", "keywords")
_prop351 = {"title_display": {"value": "Tableau : Portrait de fillette"}, "author_display": {"value": "BOILLY Louis Léopold"}, "date_normalised": {"value": "1807"},
            "technique": {"value": "peinture à l'huile, toile"}, "dimensions": {"value": "H. 65 ; L. 54,5 cm"}, "period": {"value": "1er quart 19e siècle"},
            "school": {"value": None, "gap": True, "gap_fr": "aucune source", "gap_en": "no source"}, "subject": {"value": "portrait (fillette, en pied) ; paysage"},
            "inscription": {"value": None, "gap": True, "gap_fr": "jamais lue sur une photographie (règles 11-12)", "gap_en": "never read from a photograph (rules 11-12)"},
            "description": {"value": "Fillette debout en robe blanche devant un paysage."}, "keywords": {"value": ["portrait", "fillette", "capeline", "paysage", "peinture à l'huile"]}}
_form351 = {"csrf": "tok", "f_title": "Tableau : Portrait de fillette", "f_author": "BOILLY Louis Léopold (1761-1845)", "f_date": "1807", "f_technique": "peinture à l'huile, toile",
            "f_dimensions": "H. 65 ; L. 54,5 cm", "f_period": "1er quart 19e siècle", "f_school": "France", "f_subject": "portrait (fillette, en pied) ; paysage",
            "f_inscription": "signé et daté en bas à gauche : L.Boilly 1807", "f_description": "Fillette debout en robe blanche devant un paysage.",
            "f_keywords": "portrait, fillette, capeline, paysage, peinture à l'huile"}
_base351 = {"inventory": "MNAR 2026.40.1", "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True}
_add351("v5.35.1 the version line keeps v5.35.1 in French, right after v5.35.2 - Bar v2: the hand form takes Folio's eleven fields under the record's names, the rule under each in French and English - and v5.35 after it",   # v5.36 leads, then v5.35.2 (their own checks) - U11 merge, 16 Oct
        lambda: ("· v5.35.1 · 16 Oct 2026 · grille v2, la notice de base : le formulaire « cataloguer à la main » prend les onze champs de Folio" in _wb_version
                 and "la règle de chaque champ en français et en anglais" in _wb_version
                 and _wb_version.index("v5.35.2 ·") < _wb_version.index("· v5.35.1 ·") < _wb_version.index("· v5.35 · 16 Oct 2026 ·") < _wb_version.index("· v5.34 ·")))
_add351("v5.35.1 the hand form's fields are Folio's eleven (folio_v0.FIELDS_OUT), in its order, under the record's own names (i18n.PROPOSAL_TO_RECORD; keywords under their own)",
        lambda: (_hand35["HAND_FIELDS"] == _bar351
                 == tuple(i18n.PROPOSAL_TO_RECORD.get(f, f) or f for f in _const351(os.path.join(_REPO351, "src", "agents", "folio_v0.py"), "FIELDS_OUT"))))
_after_hand351 = _hand35["hand_record"](_base351, _form351)[0]
_after_folio351 = ns["merged_record"](_base351, _prop351, {"school": "France", "inscription": "signé et daté en bas à gauche : L.Boilly 1807"})
_add351("v5.35.1 both halves write the same fields: the hand form's record after and the assisted half's merged_record carry the same eleven, under the same names",
        lambda: (all(_after_hand351.get(k) for k in _bar351) and all(_after_folio351.get(k) for k in _bar351) and set(_after_hand351) == set(_after_folio351)
                 and _after_hand351["keywords"] == _after_folio351["keywords"] == "portrait ; fillette ; capeline ; paysage ; peinture à l'huile"))
_written35.clear()
_ok351 = _call35(_hand35["catalogue_submit"], _Req35(_cur35, dict(_form351, f_school="", g_school="sans objet - aucune marque", f_period="", g_period="la date manque")), "H35-1")
_add351("v5.35.1 POST takes all eleven: period, school, subject and inscription are written like the seven (tidied, an empty field never overwrites, a reason kept only for a field left empty)",
        lambda: (len(_written35) == 1 and _written35[0][2]["fields"] == sorted(set(_bar351) - {"school", "period"})
                 and _written35[0][2]["gaps"] == {"school": "sans objet - aucune marque", "period": "la date manque"}
                 and _written35[0][2]["record_after"]["inscription"] == "signé et daté en bas à gauche : L.Boilly 1807"
                 and _written35[0][2]["record_after"]["subject"] == "portrait (fillette, en pied) ; paysage"
                 and _written35[0][2]["record_after"]["keywords"] == "portrait ; fillette ; capeline ; paysage ; peinture à l'huile"
                 and _ok351.url == "/objects/H35-1?done=cat_hand#lane-cat"))
_add351("v5.35.1 the hand form renders the eleven fields in Folio's order in both languages, each with its reason box; only the dimensions pre-filled - period, school, subject and inscription start empty",
        lambda: all(re.findall(r'name="f_([a-z]+)"', h) == list(_bar351) and re.findall(r'name="g_([a-z]+)"', h) == list(_bar351)
                    and all(f'id="f_{f}" name="f_{f}" type="text" value=""' in h for f in ("period", "school", "subject", "inscription")) for h in _cat35.values()))
_add351("v5.35.1 the rule under each field is Bar v2's, in French and English: the museum's form with life dates, the period from the date, the school from the author or a mark, the subject indexed, "
        "every inscription with its place (« aucune inscription visible »), three to five sentences with the visible condition, five to eight keywords",
        lambda: ("NAME Forenames (life dates)" in i18n.t("en", "hand.bar.author") and "NOM Prénoms (dates de vie)" in i18n.t("fr", "hand.bar.author")
                 and "1er quart 19e siècle" in i18n.t("en", "hand.bar.period") and "from the author or a mark" in i18n.t("en", "hand.bar.school")
                 and "d'après l'auteur ou une marque" in i18n.t("fr", "hand.bar.school") and "indexed as the national catalogue does" in i18n.t("en", "hand.bar.subject")
                 and all("aucune inscription visible" in i18n.t(l, "hand.bar.inscription") for l in ("fr", "en")) and "with its place" in i18n.t("en", "hand.bar.inscription")
                 and "three to five sentences" in i18n.t("en", "hand.bar.description") and "visible condition" in i18n.t("en", "hand.bar.description")
                 and "trois à cinq phrases" in i18n.t("fr", "hand.bar.description") and "Five to eight keywords" in i18n.t("en", "hand.bar.keywords")
                 and "Cinq à huit mots-clés" in i18n.t("fr", "hand.bar.keywords")
                 and all(i18n.t(l, "hand.bar." + f) in _html.unescape(_cat35[l]) for l in ("fr", "en") for f in ("period", "school", "subject", "inscription"))))
_add351("v5.35.1 the lead names the basic catalogue record's eleven fields and keeps the no-invention rule, in both languages [rewritten on purpose - 47]",
        lambda: ("eleven fields of the basic catalogue record from what arrives" in _html.unescape(_cat35["en"]) and "onze champs de la notice de base d'après ce qui arrive" in _html.unescape(_cat35["fr"])
                 and "Nothing invented" in _html.unescape(_cat35["en"]) and "Rien d'inventé" in _html.unescape(_cat35["fr"]) and "seven fields" not in _html.unescape(_cat35["en"])))
_v351, _p351, _c351 = fold(_reg35("H351-1", entry=_entry35, extra=[{"type": "MetadataProposed", "ts": "2026-10-16T07:05:00Z", "actor": {"type": "agent", "id": "folio", "display": "Folio"},
                                                                     "agent": {"name": "Folio", "model": "gpt-5.4"}, "payload": {"proposal": _prop351, "data_quality_flags": [], "needs_human": True}}]))
_r351 = _v351["H351-1"]; _pp351 = _r351["proposals"][-1]
_ed351 = env.get_template("edit.html").render(ctx("en", _cur35, rec=_r351, record=_r351["record"], prop=_pp351, rows=i18n.proposal_rows(_r351["record"], _pp351.get("proposal") or {}, "en"),
                                                  title="MNAR 2026.40.1", csrf="t", can_validate=True))
_add351("v5.35.1 the assisted half is checked, not changed: the edit page offers a box for each of Folio's eleven fields, the inscription (a declared gap) included, and none is locked",
        lambda: (re.findall(r'name="f_([a-z_]+)"', _ed351) == list(_prop351) and 'name="f_inscription"' in _ed351
                 and len(re.findall(r'<(?:input|textarea)[^>]*name="f_[a-z_]+"[^>]*>', _ed351)) == 11
                 and not any(re.search(r"\b(readonly|disabled)\b", tag) for tag in re.findall(r'<(?:input|textarea)[^>]*name="f_[a-z_]+"[^>]*>', _ed351))
                 and _ed351.count("<form") == 1))
_edns351 = dict(_hand35, read_model=lambda force=False: {"view": _v351})
exec(src[src.index('def _proposal('):src.index('@app.post("/objects/{ref}/validate-information")')], _edns351)
exec(src[src.index('@app.post("/objects/{ref}/edit/{proposal_seq}")'):src.index('@app.get("/objects/{ref}/correct"')], _edns351)
_written35.clear()
_edform351 = {"csrf": "tok", "action": "validate", "f_title_display": "Tableau : Portrait de fillette", "f_author_display": "BOILLY Louis Léopold (1761-1845)",
              "f_date_normalised": "1807", "f_technique": "peinture à l'huile, toile", "f_dimensions": "H. 65 ; L. 54,5 cm", "f_period": "1er quart 19e siècle",
              "f_school": "France", "f_subject": "portrait (fillette, en pied) ; paysage", "f_inscription": "signé et daté en bas à gauche : L.Boilly 1807",
              "f_description": "Fillette debout en robe blanche devant un paysage de collines. Signé et daté en bas à gauche.",
              "f_keywords": "portrait, fillette, capeline, paysage, peinture à l'huile"}
_edok351 = _call35(_edns351["edit_submit"], _Req35(_cur35, _edform351), "H351-1", _pp351["seq"])
_add351("v5.35.1 every field filled on the edit page, the inscription included, then Validate: one RecordValidated in the person's name whose record after carries all eleven, as the hand form's does",
        lambda: (len(_written35) == 1 and _written35[0][:2] == ("H351-1", "RecordValidated") and _written35[0][3] == "margaux@demo"
                 and _written35[0][2]["decision"] == "edited" and all(_written35[0][2]["record_after"].get(k) for k in _bar351)
                 and _written35[0][2]["record_after"]["inscription"] == "signé et daté en bas à gauche : L.Boilly 1807" and _written35[0][2]["record_after"]["school"] == "France"
                 and "inscription" in _written35[0][2]["edits"] and _edok351.url == "/objects/H351-1?done=cat_validated#lane-cat"))
_add351("v5.35.1 the stopwatch reads the same bar: eval/timed_sessions.py's Bar v2 is these eleven fields, in this order",
        lambda: _const351(os.path.join(_REPO351, "eval", "timed_sessions.py"), "BAR_V2_FIELDS") == _hand35["HAND_FIELDS"])
checks_consent += checks351
# ---------------------------------------------------------------- v5.35.2: the review in place - the latest
# proposal's eleven fields are boxes on the object page, under the diff, which stays; Validate with no box changed is still "accepted as is", a changed box is an
# edit; a declared gap is an empty box with the assistant's reason, on the object page and on the edit page (no « — » to clear). The send-back and the full edit
# page stay. The route as written, over the faked read model and ledger of the v5.35 checks - no Azure, no network, no browser.
checks352 = []
def _add352(name, cond):
    """A v5.35.2 check: an error while evaluating it fails that check, not the run."""
    try:
        ok = bool(cond())
    except Exception as ex:
        print("v5.35.2 check error:", name[:60], repr(ex)); ok = False
    checks352.append((name, ok))
_jul352 = {"name": "Julien Costa", "roles": ["RightsOfficer"], "upn": "julien@demo", "mode": "simulated"}
_folio352 = {"type": "agent", "id": "folio", "display": "Folio"}
_mp352 = lambda ts, prop: {"type": "MetadataProposed", "ts": ts, "actor": _folio352, "agent": {"name": "Folio", "model": "gpt-5.4"}, "payload": {"proposal": prop, "data_quality_flags": [], "needs_human": True}}
_v352, _p352, _c352 = fold(_reg35("H352-2", entry=_entry35, extra=[_mp352("2026-10-16T07:05:00Z", dict(_prop351, period={"value": "Empire"})), _mp352("2026-10-16T07:06:00Z", _prop351)])
                           + _reg35("H352-3", entry=_entry35, extra=[_mp352("2026-10-16T07:05:00Z", _prop351),
                                                                    {"type": "RecordValidated", "ts": "2026-10-16T07:09:00Z", "actor": _pm34,
                                                                     "payload": {"proposal_seq": 4, "decision": "accepted_as_is", "record_after": ns["merged_record"](_base351, _prop351)}}]))
_v352["H351-1"], _p352["H351-1"] = _v351["H351-1"], _p351["H351-1"]
def _obj352(ref, who=_cur35, can_validate=True, can_cat=True, lang="en"):
    rec = _v352[ref]
    return env.get_template("object.html").render(ctx(lang, who, rec=rec, record=rec.get("record") or {}, rec_status=rec.get("status"), proposals=[{**p, "rows": i18n.proposal_rows(rec.get("record") or {}, p.get("proposal") or {}, lang), "flags": [], "check": None, "tools": []} for p in rec.get("proposals", [])],
                                                      source_museum=None, events=_p352.get(ref, []), title=title_of(rec, lang), info_note=None, lanes=rec["lanes"], rx=i18n.rights_texts(rec.get("rights_decision"), lang),
                                                      can_cat=can_cat, can_validate=can_validate, can_rights=False, can_prov=True, can_collection=True, csrf="t", done=None, flash_error=None,
                                                      rights_statuses=list(ns["DECISION_STATUSES"]), collection_statuses=ns["COLLECTION_STATUSES"]))
_o352 = {lang: _obj352("H351-1", lang=lang) for lang in ("fr", "en")}
_form_of352 = lambda h: h[h.index('<form class="decide review"'):h.index("</form>", h.index('<form class="decide review"'))]
_add352("v5.35.2 the version line leads with v5.35.2 in French - the eleven fields of the latest proposal as boxes on the object page under the diff, Validate unchanged still "
        "« accepted as is », a gap an empty box with the assistant's reason, on the edit page too - and v5.35.1 after it",
        lambda: (re.match(r"v5\.(35\.[2-9]|3[6-9]|[4-9]\d)\b", _wb_version) is not None   # v5.35.2 leads - or a later version, merged on top, leads before it (U3: v5.35.3 too)
                 and "v5.35.2 · 16 Oct 2026 · relire sur place : les onze champs de la dernière proposition sont des cases sur la fiche de l'objet, sous la comparaison qui reste" in _wb_version
                 and "une validation sans case modifiée reste « acceptée telle quelle »" in _wb_version and "plus de « — » à effacer" in _wb_version
                 and _wb_version.index("v5.35.2 · 16 Oct 2026 ·") < _wb_version.index("· v5.35.1 ·")))
_add352("v5.35.2 the object page (a curator, both languages): under the diff - which stays, current beside proposed - one box per field of the latest proposal in Folio's order, "
        "pre-filled with the proposed value (keywords by commas); a declared gap is an empty box with the assistant's reason; no box holds « — »; one form with its csrf, posted to "
        "the cataloguing route, with Validate, Edit then validate and Send back, and a disabled default button first (Enter in a box decides nothing)",
        lambda: all(('class="grid small diff"' in h and "1er quart 19e siècle" in _html.unescape(h.split('<form class="decide review"')[0])
                     and re.findall(r'<(?:input|textarea)[^>]*name="f_([a-z_]+)"', h) == list(_prop351)
                     and 'id="rv-title_display" name="f_title_display" type="text" value="Tableau : Portrait de fillette"' in _html.unescape(h)
                     and 'name="f_keywords" type="text" value="portrait, fillette, capeline, paysage, peinture à l\'huile"' in _html.unescape(h)
                     and '>Fillette debout en robe blanche devant un paysage.</textarea>' in h
                     and all(f'id="rv-{f}" name="f_{f}" type="text" value="" placeholder="{i18n.t(lang, "review.gap.ph")}"' in _html.unescape(h) for f in ("school", "inscription"))
                     and _prop351["inscription"]["gap_" + lang] in _html.unescape(h) and _prop351["school"]["gap_" + lang] in _html.unescape(_form_of352(h))
                     and not re.search(r'name="f_[a-z_]+"[^>]*value="(—|-|–)"', h) and not re.search(r'name="f_[a-z_]+"[^>]*>\s*—\s*</textarea>', h)
                     and h.count("<form") == h.count('name="csrf"') and _form_of352(h).count('name="csrf"') == 1
                     and 'action="/objects/H351-1/cataloguing"' in _form_of352(h) and 'name="action" value="validate"' in _form_of352(h)
                     and f'href="/objects/H351-1/edit/{_pp351["seq"]}"' in _form_of352(h) and 'name="action" value="return"' in _form_of352(h)
                     and re.search(r"<button[^>]*>", _form_of352(h)).group(0) == '<button type="submit" disabled hidden aria-hidden="true" tabindex="-1">'
                     and i18n.t(lang, "review.lead") in _html.unescape(h) and i18n.t(lang, "act.validate") in _html.unescape(h)) for lang, h in _o352.items()))
_add352("v5.35.2 boxes only where the person decides, on the latest proposal: a rights officer sees the diff and no box; of two proposals only the latest has boxes; a validated "
        "record has none; a documentation officer gets the boxes with Accept, not Validate",
        lambda: ('name="f_' not in _obj352("H351-1", who=_jul352, can_validate=False, can_cat=False) and 'class="grid small diff"' in _obj352("H351-1", who=_jul352, can_validate=False, can_cat=False)
                 and _obj352("H352-2").count('<form class="decide review"') == 1 and len(_v352["H352-2"]["proposals"]) == 2
                 and f'name="proposal_seq" value="{_v352["H352-2"]["proposals"][-1]["seq"]}"' in _form_of352(_obj352("H352-2"))
                 and re.findall(r'name="f_period" type="text" value="([^"]*)"', _obj352("H352-2")) == ["1er quart 19e siècle"]
                 and _v352["H352-3"]["lanes"]["cat"] == "done" and 'name="f_' not in _obj352("H352-3")
                 and 'name="f_school"' in _obj352("H351-1", who=_doc35, can_validate=False) and 'value="accept"' in _obj352("H351-1", who=_doc35, can_validate=False)
                 and 'value="validate"' not in _obj352("H351-1", who=_doc35, can_validate=False)))
_ns352 = dict(_edns351, Form=lambda *a, **k: None)
exec(src[src.index('@app.post("/objects/{ref}/cataloguing")'):src.index('@app.get("/objects/{ref}/edit/{proposal_seq}"')], _ns352)
_shown352 = {"f_" + f: i18n.box_text(f, spec) for f, spec in _prop351.items()}
_dec352 = lambda who, form, action, reason="": _call35(_ns352["decide_cataloguing"], _Req35(who, dict(form, csrf="tok", action=action, proposal_seq=str(_pp351["seq"]), reason=reason)),
                                                         "H351-1", action, _pp351["seq"], reason, "tok")
_written35.clear()
_same352 = _dec352(_cur35, dict(_shown352, f_description="  Fillette debout en robe blanche\r\n devant un paysage. "), "validate")
_w352a = list(_written35)
_add352("v5.35.2 Validate with every box as it was shown (spaces aside): one RecordValidated in the person's name, decision accepted_as_is as before, no edits, the record after as "
        "merged_record gives it - the empty gap boxes write nothing and never « — »",
        lambda: (len(_w352a) == 1 and _w352a[0][:2] == ("H351-1", "RecordValidated") and _w352a[0][3] == "margaux@demo" and _w352a[0][2]["decision"] == "accepted_as_is"
                 and "edits" not in _w352a[0][2] and _w352a[0][2]["record_after"] == ns["merged_record"](_r351["record"], _prop351)
                 and not ({"school", "inscription"} & set(_w352a[0][2]["record_after"])) and "—" not in json.dumps(_w352a[0][2]["record_after"], ensure_ascii=False)
                 and _same352.url == "/objects/H351-1?done=cat_validated#lane-cat" and ns["box_edits"](_prop351, {}) == ({}, {})))
_written35.clear()
_fill352 = dict(_shown352, f_school="France", f_inscription="signé et daté en bas à gauche : L.Boilly 1807", f_author_display="BOILLY Louis Léopold (1761-1845)",
                f_keywords="portrait,fillette ; capeline, paysage, peinture à l'huile")
_ed352 = _dec352(_cur35, _fill352, "validate"); _w352b = list(_written35); _written35.clear()
_acc352 = _dec352(_doc35, dict(_shown352, f_school="France"), "accept"); _acc352u = _dec352(_doc35, _shown352, "accept"); _w352c = list(_written35); _written35.clear()
_ret352 = _dec352(_cur35, _fill352, "return", "la description oublie l'état"); _w352d = list(_written35)
_add352("v5.35.2 boxes corrected or filled, then Validate: decision edited, the edits exactly the boxes changed (a gap filled, the author corrected; keywords compared as a list, so a "
        "new separator is no edit), the record after carries them; a documentation officer's Accept with a filled box is an edit to validate, unchanged it is accepted as before; "
        "Send back ignores the boxes",
        lambda: (len(_w352b) == 1 and _w352b[0][1] == "RecordValidated" and _w352b[0][2]["decision"] == "edited"
                 and _w352b[0][2]["edits"] == {"author_display": "BOILLY Louis Léopold (1761-1845)", "school": "France", "inscription": "signé et daté en bas à gauche : L.Boilly 1807"}
                 and _w352b[0][2]["record_after"]["school"] == "France" and _w352b[0][2]["record_after"]["author"] == "BOILLY Louis Léopold (1761-1845)"
                 and _w352b[0][2]["record_after"]["inscription"] == "signé et daté en bas à gauche : L.Boilly 1807"
                 and _w352b[0][2]["record_after"]["keywords"] == "portrait ; fillette ; capeline ; paysage ; peinture à l'huile" and _ed352.url == "/objects/H351-1?done=cat_validated#lane-cat"
                 and [(w[1], w[2]["decision"], w[2].get("edits"), w[3]) for w in _w352c] == [("RecordEdited", "edited", {"school": "France"}, "samir@demo"), ("RecordEdited", "accepted", None, "samir@demo")]
                 and _acc352.url == "/objects/H351-1?done=cat_edited#lane-cat" and _acc352u.url == "/objects/H351-1?done=cat_accepted#lane-cat"
                 and [(w[1], w[2].get("decision") or w[2].get("after")) for w in _w352d] == [("RecordEdited", "returned"), ("AssistantsRequested", "returned")]
                 and "record_after" not in _w352d[0][2] and _ret352.url == "/objects/H351-1?done=cat_returned#lane-cat"))
_written35.clear()
_edv352 = _call35(_edns351["edit_submit"], _Req35(_cur35, {**_shown352, "csrf": "tok", "action": "validate",
                                                           "f_description": "Fillette debout en robe blanche devant un paysage de collines."}), "H351-1", _pp351["seq"])
_w352e = list(_written35)
_cor352 = env.get_template("edit.html").render(ctx("en", _cur35, rec=_r351, record=_r351["record"], prop=None, correction=True, csrf="t", can_validate=True, title="MNAR 2026.40.1",
                                                   rows=[{"field": "title", "current": "Tableau : X", "proposed": "Tableau : X", "confidence": None, "why": None, "same": True},
                                                         {"field": "keywords", "current": "a ; b", "proposed": "a ; b", "confidence": None, "why": None, "same": True}]))
_add352("v5.35.2 the edit page: a declared gap is an empty box with its reason, never « — »; saved with the gap boxes left empty and the keywords as shown, only the box changed is "
        "an edit and the record after holds no « — »; the correction page still shows the record's own text",
        lambda: (all(f'id="f_{f}" name="f_{f}" type="text" value="" placeholder="{i18n.t("en", "review.gap.ph")}"' in _html.unescape(_ed351) for f in ("school", "inscription"))
                 and 'value="—"' not in _ed351 and _prop351["inscription"]["gap_en"] in _html.unescape(_ed351)
                 and len(_w352e) == 1 and _w352e[0][2]["decision"] == "edited" and _w352e[0][2]["edits"] == {"description": "Fillette debout en robe blanche devant un paysage de collines."}
                 and "—" not in json.dumps(_w352e[0][2]["record_after"], ensure_ascii=False) and not ({"school", "inscription"} & set(_w352e[0][2]["record_after"]))
                 and _edv352.url == "/objects/H351-1?done=cat_validated#lane-cat"
                 and 'name="f_title" type="text" value="Tableau : X"' in _html.unescape(_cor352) and 'name="f_keywords" type="text" value="a, b"' in _html.unescape(_cor352)))
checks_consent += checks352
# ---------------------------------------------------------------- v5.35.3 (16 Oct 2026; decisions page item F - Alex, 10:46: "inscriptions yes, with the guards as
# recommended"; Folio v0.8.0, rule 16): what the assistant read on the photograph is shown as read - « lu sur la photographie — à confirmer », in the comparison and
# under the box - with each uncertain reading and its place; validated unchanged it is the record's inscription and nothing else. Over the faked read model and ledger
# of the v5.35 checks - no Azure, no network, no browser.
checks353 = []
def _add353(name, cond):
    """A v5.35.3 check: an error while evaluating it fails that check, not the run."""
    try:
        ok = bool(cond())
    except Exception as ex:
        print("v5.35.3 check error:", name[:60], repr(ex)); ok = False
    checks353.append((name, ok))
_read353 = [{"kind": ["signature", "date"], "text": "L.Boilly 1807", "place_fr": "en bas à gauche", "place_en": "lower left", "certain": True},
            {"kind": ["inscription"], "text": "J. Dup[...]", "place_fr": "au revers", "place_en": "on the back", "certain": False}]
_ins353 = {"value": "signé et daté en bas à gauche : L.Boilly 1807 ; inscription au revers : J. Dup[...]",
           "value_en": "signed and dated lower left: L.Boilly 1807 ; inscription on the back: J. Dup[...]", "readings": _read353, "source_fields": ["photograph"],
           "read_from": "photograph", "to_confirm": True, "uncertain": 1, "confidence": 0.5,
           "rationale": "lu sur la photographie, à confirmer sur la photographie ; lecture incertaine : 1", "rationale_en": "read on the photograph, to confirm against the photograph; uncertain readings: 1"}
_prop353 = dict(_prop351, inscription=_ins353)
_none353 = dict(_prop351, inscription={"value": "aucune inscription visible", "value_en": "no inscription visible", "readings": [], "source_fields": ["photograph"],
                                       "read_from": "photograph", "to_confirm": True, "uncertain": 0, "none_seen": True, "confidence": 0.5, "rationale": "r", "rationale_en": "r"})
_note353 = dict(_prop351, inscription={"value": "signé sous le pied : J.D.", "source_fields": ["description"], "confidence": 0.7, "rationale": "r", "rationale_en": "r"})
_v353, _p353, _c353 = fold(_reg35("H353-1", entry=_entry35, extra=[_mp352("2026-10-16T07:05:00Z", _prop353)]) + _reg35("H353-2", entry=_entry35, extra=[_mp352("2026-10-16T07:05:00Z", _none353)])
                           + _reg35("H353-3", entry=_entry35, extra=[_mp352("2026-10-16T07:05:00Z", _note353)]))
for _r in ("H353-1", "H353-2", "H353-3"):
    _v351[_r], _p351[_r] = _v353[_r], _p353[_r]             # the cataloguing routes read _v351 (the v5.35.1 checks' faked read model)
def _obj353(ref, lang="en", who=_cur35, can_validate=True):
    rec = _v353[ref]
    return _html.unescape(env.get_template("object.html").render(ctx(lang, who, rec=rec, record=rec.get("record") or {}, rec_status=rec.get("status"),
                                      proposals=[{**p, "rows": i18n.proposal_rows(rec.get("record") or {}, p.get("proposal") or {}, lang), "flags": [], "check": None, "tools": []} for p in rec.get("proposals", [])],
                                      source_museum=None, events=_p353.get(ref, []), title=title_of(rec, lang), info_note=None, lanes=rec["lanes"], rx=i18n.rights_texts(rec.get("rights_decision"), lang),
                                      can_cat=True, can_validate=can_validate, can_rights=False, can_prov=True, can_collection=True, csrf="t", done=None, flash_error=None,
                                      rights_statuses=list(ns["DECISION_STATUSES"]), collection_statuses=ns["COLLECTION_STATUSES"])))
_o353 = {lang: _obj353("H353-1", lang) for lang in ("fr", "en")}
_diff353 = lambda h: h[h.index('class="grid small diff"'):h.index("</table>", h.index('class="grid small diff"'))]
_box353 = lambda h: h[h.index('id="rv-inscription"'):h.index("</dd>", h.index('id="rv-inscription"'))]
_add353("v5.35.3 the version line leads with v5.35.3 in French - the inscriptions the assistant read on the photograph said so, each uncertain reading with its place, never "
        "the maker, the date or the title - and v5.35.2 after it",
        lambda: (re.match(r"v5\.(35\.[3-9]|3[6-9]|[4-9]\d)\b", _wb_version) is not None   # v5.35.3 leads - or a later version, merged on top, leads before it
                 and "v5.35.3 · 16 Oct 2026 · les inscriptions lues par l'assistant sur la photographie (Folio v0.8.0)" in _wb_version
                 and "montrent les lectures incertaines ; une signature ou une date lue ne fixe jamais l'auteur, la date ni le titre" in _wb_version
                 and _wb_version.index("v5.35.3 · 16 Oct 2026 ·") < _wb_version.index("· v5.35.2 · 16 Oct 2026 ·") < _wb_version.index("· v5.35.1 ·")))
_add353("v5.35.3 the object page (a curator, both languages): the inscription read on the photograph says so in the comparison - « lu sur la photographie — à confirmer » - "
        "with the uncertain reading and its place, the certain one not marked; its box holds the whole transcription and, under it, what the person confirms and the uncertain "
        "reading; no other field carries the note [rewritten on purpose - 47]",
        lambda: all((i18n.t(lang, "read.tag") in _diff353(h) and f"{i18n.t(lang, 'read.uncertain')}</b>{i18n.t(lang, 'punct.colon')}« J. Dup[...] » ({'on the back' if lang == 'en' else 'au revers'})" in _diff353(h)
                     and "« L.Boilly 1807 »" not in h and f'name="f_inscription" type="text" value="{_ins353["value"]}"' in _box353(h)
                     and i18n.t(lang, "read.photo") in _box353(h) and "« J. Dup[...] »" in _box353(h)
                     and h.count(i18n.t(lang, "read.tag")) == 1 and h.count(i18n.t(lang, "read.photo")) == 1 and h.count("read-why") == 1) for lang, h in _o353.items())
                and "Read on the photograph by the assistant: confirm it against the photograph before validating" in _o353["en"]
                and "Lu sur la photographie par l'assistant : à confirmer sur la photographie avant de valider" in _o353["fr"])
_add353("v5.35.3 nothing read, nothing said: an inscription the record itself gives (no photograph) and a declared gap carry no note; « aucune inscription visible » read on the "
        "photograph says the assistant saw none and that it is to check (another face, too small)",
        lambda: (all(i18n.t(l, "read.tag") not in _obj353("H353-3", l) and "read-why" not in _obj353("H353-3", l) for l in ("fr", "en"))
                 and "read-why" not in _html.unescape(_obj352("H351-1"))
                 and i18n.t("en", "read.none.tag") in _diff353(_obj353("H353-2")) and i18n.t("en", "read.none") in _box353(_obj353("H353-2"))
                 and i18n.t("fr", "read.none") in _box353(_obj353("H353-2", "fr")) and i18n.t("en", "read.tag") not in _obj353("H353-2")
                 and 'value="aucune inscription visible"' in _box353(_obj353("H353-2"))))
_shown353 = {"f_" + f: i18n.box_text(f, spec) for f, spec in _prop353.items()}
_written35.clear()
_val353 = _call35(_ns352["decide_cataloguing"], _Req35(_cur35, dict(_shown353, csrf="tok", action="validate", proposal_seq=str(_v353["H353-1"]["proposals"][-1]["seq"]))),
                  "H353-1", "validate", _v353["H353-1"]["proposals"][-1]["seq"], "", "tok")
_w353 = list(_written35)
_add353("v5.35.3 validated with the boxes as shown: accepted as is, and the record's inscription is the transcription read - its readings, places and [...] as written; "
        "the maker, the date and the title stay the proposal's own fields, never the signature",
        lambda: (len(_w353) == 1 and _w353[0][2]["decision"] == "accepted_as_is" and "edits" not in _w353[0][2]
                 and _w353[0][2]["record_after"] == ns["merged_record"](_v353["H353-1"]["record"], _prop353)
                 and _w353[0][2]["record_after"]["inscription"] == _ins353["value"]
                 and (_w353[0][2]["record_after"]["author"], _w353[0][2]["record_after"]["date"], _w353[0][2]["record_after"]["title"])
                     == ("BOILLY Louis Léopold", "1807", "Tableau : Portrait de fillette")
                 and _val353.url == "/objects/H353-1?done=cat_validated#lane-cat"))
_ed353 = _html.unescape(env.get_template("edit.html").render(ctx("en", _cur35, rec=_v353["H353-1"], record=_v353["H353-1"]["record"], prop=_v353["H353-1"]["proposals"][-1],
                                                                 rows=i18n.proposal_rows(_v353["H353-1"]["record"], _prop353, "en"), title="MNAR 2026.40.1", csrf="t", can_validate=True)))
_add353("v5.35.3 the edit page says it too, under the inscription's box, with the uncertain reading; the correction page (the record's own text) never does",
        lambda: (_ed353.count("read-why") == 1 and i18n.t("en", "read.photo") in _ed353 and "« J. Dup[...] » (on the back)" in _ed353
                 and _ed353.index('name="f_inscription"') < _ed353.index("read-why") < _ed353.index('name="f_description"')
                 and "read-why" not in _cor352))
checks_consent += checks353
# ---------------------------------------------------------------- v5.36 (16 Oct 2026; decisions log 15 Oct 21:04, decisions page item 10; tracker L-08, M15's revenue
# leg): signing a paid licence issues its invoice in the same request; "Issue the invoice" for a paid licence that has none; a payment recorded once even if
# the form is posted twice; the board's revenue tile. The routes as written over a faked ledger (an in-memory events container: create_item refuses a taken
# id as Cosmos DB does; the Workbench's three queries are answered from memory) - no Azure, no network. eval/licensing_report.py (uploaded 16 Oct 01:37) is
# the contract: its own invoices_of, its board check and its fixture run against this file.
checks36 = []
def _add36(name, cond):
    """A v5.36 check: an error while evaluating it fails that check, not the run."""
    try:
        ok = bool(cond())
    except Exception as ex:
        print("v5.36 check error:", name[:60], repr(ex)); ok = False
    checks36.append((name, ok))
def _try36(f, default=None):
    """Module-level work for the v5.36 checks: an error is printed and leaves `default`, so the checks that need the result fail - not the run."""
    try:
        return f()
    except Exception as ex:
        print("v5.36 setup error:", repr(ex)[:200]); return default
import importlib.util as _ilu36, copy as _copy36
_card36 = _try36(lambda: json.load(open(os.path.join(_REPO351, "data", "fixtures", "licence-rate-card.json"), encoding="utf-8")), {})
ns["_rate_card"] = _card36 or None            # the repository's card, whatever an earlier deploy left beside the app (app/data)
def _load_rep36():
    spec = _ilu36.spec_from_file_location("_rt36_licensing_report", os.path.join(_REPO351, "eval", "licensing_report.py"))
    mod = _ilu36.module_from_spec(spec); sys.modules["_rt36_licensing_report"] = mod; spec.loader.exec_module(mod)
    return mod
_rep36 = _try36(_load_rep36)
class _Ledger36:
    """The events container, faked: create_item refuses an id already taken (Cosmos DB's 409 Conflict); an object's sequence numbers, an object's
    events and every invoice number are answered from memory. barrier: two replicas reading at the same instant; delay: a slow store."""
    def __init__(self, events=(), barrier=None, delay=0.0):
        self.items, self.barrier, self.delay, self.lock = {}, barrier, delay, _th.Lock()
        for e in events:
            self.items[e.get("id") or f'{e["objectId"]}:{int(e["seq"]):04d}'] = dict(e)
    def events(self):
        return sorted((json.loads(json.dumps(e)) for e in self.items.values()), key=lambda e: (str(e["objectId"]), int(e["seq"])))
    def query_items(self, query, parameters=None, **kw):
        if "InvoiceIssued" in query:
            rows = [{"s": (e.get("payload") or {}).get("invoice_seq")} for e in self.events() if e["type"] == "InvoiceIssued"]
            if self.barrier:
                self.barrier.wait(timeout=10)
            if self.delay:
                time.sleep(self.delay)
            return rows
        ref = (parameters or [{}])[0].get("value")
        mine = [e for e in self.events() if e["objectId"] == ref]
        return [{"seq": e["seq"]} for e in mine] if query.startswith("SELECT c.seq") else mine
    def create_item(self, ev):
        with self.lock:
            if ev["id"] in self.items:
                raise RuntimeError("Conflict: an item with this id already exists")
            self.items[ev["id"]] = json.loads(json.dumps(ev))
def _routes36(ledger, model=None, lang="en"):
    """The Workbench's event writer and its licence routes as written, in their own namespace over `ledger`; read_model folds the ledger
    (or serves `model`, a stale copy)."""
    r = dict(ns, app=_App35(), HTMLResponse=object, Request=object, Form=lambda *a, **k: None, HTTPException=_HTTPExc, RedirectResponse=_Redir35,
             render=lambda request, name, **kw: (name, kw), lang_of=lambda request: lang, VERSION=_wb_version, _container=lambda: ledger,
             _cache={"view": {}, "events": {}}, _lock=_th.Lock(), threading=_th, i18n=i18n, title_of=title_of)
    def _model(force=False):
        if model is not None:
            return model
        v, p, c = fold(ledger.events()); return {"view": v, "events": p, "counts": c}
    r["read_model"] = _model
    for a, b in (('def current_user(', '@app.get("/login")'), ('def csrf_token(', 'def _container('), ('def now_iso(', 'def write_many('),
                 ('def _redirect_done(', 'def merged_record('), ('def object_events(', 'def title_of('),
                 ('# ----------------------------------------------------------------------------- licences (v5.19, E-05b) - the routes', '@app.post("/admin/refresh")')):
        exec(src[src.index(a):src.index(b)], r)
    return r
_sys36 = {"type": "system", "id": "loader", "display": "loader"}
def _obj36(ref, synthetic=False, title="Paysage au moulin"):
    return [{"objectId": ref, "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-07T09:00:00Z", "actor": _sys36, "payload": {"inventory": "INV " + ref, "museum": "MNAR", "isSynthetic": synthetic}},
            {"objectId": ref, "seq": 2, "type": "MetadataImported", "ts": "2026-10-07T09:00:01Z", "actor": _sys36, "payload": {"record": {"title": title, "inventory": "INV " + ref, "has_image": True}, "scope": "public"}},
            {"objectId": ref, "seq": 3, "type": "RightsDetermined", "ts": "2026-10-07T09:00:02Z", "actor": _cachet, "payload": _pd}]
def _req36(ref, seq, use, fmt, terr, fee, ts="2026-10-15T09:00:00Z"):
    return [{"objectId": ref, "seq": seq, "type": "LicenceRequested", "ts": ts, "actor": _julien, "payload": {"requester": "Éditions du Nord", "organisation": "Éditions du Nord SARL",
             "use": use, "format": fmt, "territory": terr, "duration_months": 36}},
            {"objectId": ref, "seq": seq + 1, "type": "LicenceAssessed", "ts": ts, "actor": _cachet, "payload": {"tier": "RATE_CARD", "licence_code": "RATE-CARD-" + use.upper(), "fee_eur": fee,
             "currency": "EUR", "duration_months": 36, "territory": terr, "terms": f"Licence non exclusive pour un usage {use} ({fmt}), territoire {terr}, 36 mois, {fee:.2f} € HT par image.",
             "terms_en": f"Non-exclusive licence for {use} use ({fmt}), territory {terr}, 36 months, EUR {fee:.2f} excl. VAT per image.", "needs_human": True, "issued_by_rule": False, "request_seq": seq}}]
_base36 = (_obj36("INV-1") + _req36("INV-1", 4, "editorial", "print", "france", 60.0)
           + [{"objectId": "INV-1", "seq": 6, "type": "LicenceRequested", "ts": "2026-10-15T10:00:00Z", "actor": _julien, "payload": {"requester": "Lycée Voltaire", "use": "education", "format": "web", "territory": "france"}},
              {"objectId": "INV-1", "seq": 7, "type": "LicenceAssessed", "ts": "2026-10-15T10:00:08Z", "actor": _cachet, "payload": {"tier": "OPEN_ACCESS", "fee_eur": 0.0, "needs_human": False, "issued_by_rule": True, "request_seq": 6}},
              {"objectId": "INV-1", "seq": 8, "type": "LicenceIssued", "ts": "2026-10-15T10:00:09Z", "actor": _cachet, "payload": {"licence_id": "LIC-INV-1-0008", "tier": "OPEN_ACCESS", "fee_eur": 0.0, "request_seq": 6, "issued_by_rule": True}}]
           + _obj36("INV-2", title="Vue du port") + _req36("INV-2", 4, "commercial", "web", "world", 360.0)
           + _obj36("SYN-INV", synthetic=True, title="Objet de test") + _req36("SYN-INV", 4, "catalogue", "print", "france", 40.0)
           + _obj36("INV-OLD", title="Nature morte") + _req36("INV-OLD", 4, "catalogue", "print", "france", 40.0, ts="2026-10-13T08:00:00Z")
           + [{"objectId": "INV-OLD", "seq": 6, "type": "LicenceIssued", "ts": "2026-10-13T12:00:00Z", "actor": _julien, "writtenBy": "workbench v5.35",
               "payload": {"licence_id": "LIC-INV-OLD-0006", "tier": "RATE_CARD", "fee_eur": 40.0, "territory": "france", "duration_months": 36, "request_seq": 4, "issued_by_rule": False,
                           "terms": "Licence non exclusive (catalogue).", "terms_en": "Non-exclusive licence (catalogue)."}}]
           + _obj36("INV-FREE", title="Esquisse") + _req36("INV-FREE", 4, "research", "web", "france", 0.0))
_jul36 = {"name": "Julien Costa", "roles": ["RightsOfficer"], "upn": "julien@demo", "mode": "simulated"}
_bill36 = {"csrf": "tok", "lic_name": " Éditions du Nord   SARL ", "lic_address": "12 rue des Imprimeurs", "lic_postcode": "59000", "lic_city": "Lille", "lic_country": "FR",
           "lic_siren": "123 456 789", "lic_vat_number": "fr12 123 456 789", "lic_reference": "BC-2026-118", "reason": ""}
_payee36 = {"name": "Éditions du Nord SARL", "kind": "company", "address": "12 rue des Imprimeurs", "postcode": "59000", "city": "Lille", "country": "FR",
            "siren": "123456789", "vat_number": "FR12123456789", "reference": "BC-2026-118"}
_L36 = _Ledger36(_base36)
_R36 = _try36(lambda: _routes36(_L36), {})
_before36 = _L36.events()
_sign36 = lambda r, ref, form=_bill36, who=_jul36: _try36(lambda: _call35(r["licence_decide"], _Req35(who, form), ref, 4, "issue", form.get("reason", ""), "tok"))
_s1_36 = _sign36(_R36, "INV-1")
_new1_36 = [e for e in _L36.events() if e["objectId"] == "INV-1" and int(e["seq"]) > 8]
_lic36, _inv36 = (_new1_36 + [{}, {}])[:2]
_p36 = _inv36.get("payload") or {}
_add36("v5.36 signing a paid licence writes, in ONE request and in this order, LicenceIssued with the licensee's billing details (tidied) and InvoiceIssued - "
       "both in the rights officer's name, written by v5.36; the number is the series' first (MNAR-LIC-000001); then the record says so [v5.37: rewritten on purpose - written by main.py's own version]",
       lambda: (len(_new1_36) == 2 and _lic36["type"] == "LicenceIssued" and _inv36["type"] == "InvoiceIssued"
                and _lic36["payload"]["licensee"] == _payee36 and _lic36["payload"]["fee_eur"] == 60.0 and not _lic36["payload"]["issued_by_rule"] and _lic36["payload"]["request_seq"] == 4
                and _lic36["payload"]["licence_id"] == f'LIC-INV-1-{_lic36["seq"]:04d}' and all(e["actor"]["id"] == "julien@demo" and e["writtenBy"] == "workbench " + _wb_version.split(" · ")[0] for e in _new1_36)   # v5.37: rewritten on purpose - the writer's version follows main.py's
                and _p36["invoice_no"] == "MNAR-LIC-000001" and _p36["invoice_seq"] == 1 and _p36["series"] == "MNAR-LIC" and _p36["licence_id"] == _lic36["payload"]["licence_id"]
                and _p36["buyer"] == _payee36 and _s1_36.url == "/objects/INV-1?done=lic_invoiced#lane-lic" and _s1_36.status_code == 303))
_due36 = lambda iso, days=30: (__import__("datetime").date.fromisoformat(iso) + __import__("datetime").timedelta(days=days)).isoformat()
_add36("v5.36 the invoice holds what the 15 Oct 21:04 row lists, as exact strings: issue and service dates (the Paris date of the signing), due 30 days later; "
       "net 60.00, VAT 20 % = 12.00, total 72.00 (EUR); VAT basis CGI art. 278 marked TO_CONFIRM with the question for the finance office; services; the licence and the work; "
       "the museum and the licensee; the right granted from the licence terms, in French with English beside it [rewritten on purpose - 47: French typography in the invoice line]",
       lambda: (_p36["issue_date"] == ns["paris_date"](_inv36["ts"]) == _p36["service_date"] and _p36["due_date"] == _due36(_p36["issue_date"]) and _p36["payment_days"] == 30
                and (_p36["net"], _p36["vat_rate"], _p36["vat"], _p36["total"], _p36["currency"]) == ("60.00", "20", "12.00", "72.00", "EUR")
                and _p36["vat_basis"]["basis"] == "CGI art. 278" and _p36["vat_basis"]["status"] == "TO_CONFIRM" and "279 g" in _p36["vat_basis"]["question_fr"] and "256 B" in _p36["vat_basis"]["question_en"]
                and _p36["nature"] == "services" and _p36["work"] == {"ref": "INV-1", "inventory": "INV INV-1", "title": "Paysage au moulin"}
                and _p36["seller"]["name"] == "Musée National des Arts Réunis" and "fictif" in _p36["seller"]["siren"] and "fictif" in _p36["bank"]["iban"]
                and _p36["lines"][0]["description_fr"].startswith(f'Licence d\'utilisation d\'image {_p36["licence_id"]} — œuvre «\u00a0Paysage au moulin\u00a0» (inventaire INV INV-1)\u00a0: usage éditorial')
                and "the work “Paysage au moulin”" in _p36["lines"][0]["description_en"] and _p36["lines"][0]["terms_fr"].startswith("Licence non exclusive pour un usage editorial")
                and (_p36["lines"][0]["quantity"], _p36["lines"][0]["unit_price"], _p36["lines"][0]["net"]) == (1, "60.00", "60.00") and _p36["test_record"] is False))
_mfr36, _men36 = " ".join(m["fr"] for m in _p36.get("mentions") or []), " ".join(m["en"] for m in _p36.get("mentions") or [])
_add36("v5.36 the legal mentions, French with English beside them: 30 days from the invoice date (and the date itself), no discount for early payment, late penalties at 12.40 % "
       "(the ECB rate plus 10 points, second half of 2026 - C. com. L441-10), the 40 € recovery fee (D441-5), VAT 20 % (CGI art. 278), and the fictional museum said [rewritten on purpose - 47]",
       lambda: (len(_p36["mentions"]) == 5 and all(m["fr"] and m["en"] for m in _p36["mentions"])
                and f'Paiement à 30 jours à compter de la date de facture, soit au plus tard le {"/".join(reversed(_p36["due_date"].split("-")))}, par virement' in _mfr36
                and "Pas d'escompte pour paiement anticipé." in _mfr36 and "No discount for early payment." in _men36
                and "pénalités au taux annuel de 12,40 % (taux de la BCE majoré de 10 points pour le 2e semestre 2026, C. com. art. L441-10)" in _mfr36
                and "indemnité forfaitaire pour frais de recouvrement de 40,00 € (C. com. art. D441-5)" in _mfr36
                and "penalties at an annual rate of 12.40 % (the ECB rate plus 10 points for the second half of 2026, Commercial Code art. L441-10) and a fixed recovery fee of €40.00 (Commercial Code art. D441-5)" in _men36
                and "TVA au taux de 20\u00a0% (CGI art. 278)." in _mfr36 and "VAT at 20 % (CGI art. 278)." in _men36 and "sont fictifs" in _mfr36 and "are fictional" in _men36))
_s2_36, _s3_36 = _sign36(_R36, "SYN-INV"), _sign36(_R36, "INV-2")
_old_before36 = [e for e in _L36.events() if e["objectId"] == "INV-OLD"]
_s4_36 = _try36(lambda: _call35(_R36["invoice_issue"], _Req35(_jul36, dict(_bill36, lic_name="Musée partenaire de Lille", lic_reference="")), "INV-OLD", 4))
_old_new36 = [e for e in _L36.events() if e["objectId"] == "INV-OLD"][len(_old_before36):]
_nos36 = lambda: [(e["objectId"], e["payload"]["invoice_no"]) for e in sorted((e for e in _L36.events() if e["type"] == "InvoiceIssued"), key=lambda e: e["payload"]["invoice_seq"])]
_add36("v5.36 numbering: the next number is read from the store - a test record's invoice takes its number too (the series is the museum's) - so the series runs 1, 2, 3, 4 with no gap or duplicate; "
       "'Issue the invoice' on a paid licence signed before v5.36 writes InvoiceIssued only (number 4, the licence untouched), its service date the licence's own day",
       lambda: (_nos36() == [("INV-1", "MNAR-LIC-000001"), ("SYN-INV", "MNAR-LIC-000002"), ("INV-2", "MNAR-LIC-000003"), ("INV-OLD", "MNAR-LIC-000004")]
                and _s4_36.url == "/objects/INV-OLD?done=inv_issued#lane-lic" and [e["type"] for e in _old_new36] == ["InvoiceIssued"]
                and _old_new36[0]["payload"]["service_date"] == "2026-10-13" and _old_new36[0]["payload"]["issue_date"] == ns["paris_date"](_old_new36[0]["ts"])
                and _old_new36[0]["payload"]["licence_id"] == "LIC-INV-OLD-0006" and _old_new36[0]["payload"]["net"] == "40.00" and _old_new36[0]["payload"]["total"] == "48.00"
                and "reference" not in _old_new36[0]["payload"]["buyer"] and _old_new36[0]["payload"]["buyer"]["name"] == "Musée partenaire de Lille"
                and [e for e in _L36.events() if e["objectId"] == "SYN-INV" and e["type"] == "InvoiceIssued"][0]["payload"]["test_record"] is True))
_n36 = lambda: len(_L36.events())
_c0_36 = _n36()
_free36 = _sign36(_R36, "INV-FREE", form={"csrf": "tok", "reason": ""})
_free_new36 = [e["type"] for e in _L36.events() if e["objectId"] == "INV-FREE"][len(_obj36("INV-FREE")) + 2:]
_add36("v5.36 free and open-access licences produce no invoice: the assistant's open-access licence stays as it was, and a rate-card licence at 0.00 is signed as before (LicenceIssued, no InvoiceIssued)",
       lambda: (_free_new36 == ["LicenceIssued"] and _free36.url == "/objects/INV-FREE?done=lic_issued#lane-lic"
                and not any(e["type"] == "InvoiceIssued" and e["payload"]["licence_id"] == "LIC-INV-1-0008" for e in _L36.events())
                and not [q for q in ns["licence_requests"](fold(_L36.events())[0]["INV-1"]) if q["seq"] == 6][0]["needs_invoice"]))
_c1_36 = _n36()
_Lr36 = _Ledger36(_base36); _Rr36 = _try36(lambda: _routes36(_Lr36), {})
_decide36 = lambda req: _try36(lambda: _call35(_Rr36["licence_decide"], req, "INV-2", 4, "issue", "", "tok"))
_rq_out36 = _Req35(_jul36, dict(_bill36, lic_country="EU")); _out36 = _decide36(_rq_out36)
_rq_miss36 = _Req35(_jul36, dict(_bill36, lic_address=" ", lic_city="")); _miss36 = _decide36(_rq_miss36)
_rq_pc36 = _Req35(_jul36, dict(_bill36, lic_postcode="5900")); _pc36 = _decide36(_rq_pc36)
_one36 = _decide36(_Req35(_jul36, {"csrf": "tok"}))
_add36("v5.36 nothing is written on a refusal: a licensee outside France is refused at signing for now, and said so (decision 10d); a missing address or city, a postcode that is not five digits - "
       "back to the billing form with the reader's language and the typed values kept; the object page's old one-click Sign goes to the billing form first [rewritten on purpose - 47]",
       lambda: (len(_Lr36.events()) == len(_base36)
                and _out36.url == "/objects/INV-2/licence/4/sign" and _rq_out36.session["flash_error"] == i18n.t("en", "inv.err.country") and "invoicing VAT on services abroad is not set up" in _rq_out36.session["flash_error"]
                and _miss36.url == "/objects/INV-2/licence/4/sign" and _rq_miss36.session["flash_error"] == i18n.t("en", "inv.err.required") and _rq_miss36.session["sign_values"]["lic_name"] == _bill36["lic_name"]
                and _rq_pc36.session["flash_error"] == i18n.t("en", "inv.err.postcode") and _one36.url == "/objects/INV-2/licence/4/sign" and _one36.status_code == 303
                and ns["licensee_from"](dict(_bill36, lic_siren="12345"))[1] == "inv.err.siren"
                and ns["licensee_from"](dict(_bill36, lic_vat_number="DE123456789"))[1] == "inv.err.vat"))
_Ld36 = _Ledger36(_base36); _stale36 = _try36(lambda: _routes36(_Ld36)["read_model"](), {})
_Rd36 = _try36(lambda: _routes36(_Ld36, model=_stale36), {})
_d1_36, _d2_36 = _sign36(_Rd36, "INV-2"), _sign36(_Rd36, "INV-2")
_add36("v5.36 the sign form posted twice (the second post on a copy that has not seen the first): one licence and one invoice - the state is read again from the store under the lock",
       lambda: ([e["type"] for e in _Ld36.events() if e["objectId"] == "INV-2"][-2:] == ["LicenceIssued", "InvoiceIssued"]
                and sum(1 for e in _Ld36.events() if e["type"] in ("LicenceIssued", "InvoiceIssued") and e["objectId"] == "INV-2") == 2
                and _d1_36.url.endswith("done=lic_invoiced#lane-lic") and _d2_36.url == "/objects/INV-2?done=error#lane-lic"))
def _race36(mode):
    """Two paid licences signed at the same instant. 'one': one replica (one lock), the store slow; 'two': two replicas (a lock each) reading together;
    'nolock': one replica with its lock taken away, reading together."""
    bar = _th.Barrier(2) if mode in ("two", "nolock") else None
    led = _Ledger36(_obj36("R-A") + _req36("R-A", 4, "editorial", "print", "france", 60.0) + _obj36("R-B") + _req36("R-B", 4, "editorial", "web", "france", 40.0),
                    barrier=bar, delay=0.05 if mode == "one" else 0.0)
    ra = _routes36(led); rb = _routes36(led) if mode == "two" else ra
    if mode == "nolock":
        class _NoLock:
            def __enter__(self): return self
            def __exit__(self, *a): return False
        ra["_INVOICE_LOCK"] = _NoLock()
    ths = [_th.Thread(target=_sign36, args=(r, ref)) for r, ref in ((ra, "R-A"), (rb, "R-B"))]
    for t in ths: t.start()
    for t in ths: t.join(30)
    return sorted(e["payload"]["invoice_seq"] for e in led.events() if e["type"] == "InvoiceIssued"), led
_race_one36, _race_two36, _race_nolock36 = (_try36(lambda m=m: _race36(m), ([], None)) for m in ("one", "two", "nolock"))
_add36("v5.36 one replica: two signings at the same instant take 1 and 2 (the lock holds the read and the write together); two replicas signing at the same instant take the same number - "
       "the clash the decisions page's 'pin one replica' (10c) prevents - and so does one replica without its lock; the licensing report names the duplicate",
       lambda: (_race_one36[0] == [1, 2] and _race_two36[0] == [1, 1] and _race_nolock36[0] == [1, 1]
                and _rep36.compute(_race_two36[1].events(), None, _rep36.read_plan(None), _card36, "2026-12-31")["c_revenue"]["numbering"]["duplicates"] == [1]))
_today36 = ns["paris_date"]()
_pay36 = lambda form, no="MNAR-LIC-000001", ref="INV-1": _try36(lambda: _call35(_R36["payment_record"], _Req35(_jul36, dict({"csrf": "tok", "method": "transfer", "date": _today36, "reference": "VIR-118"}, **form)), ref, no))
_pa36 = _pay36({"form_id": "MNAR-LIC-000001-p1", "amount": "30,00"})
_pb36 = _pay36({"form_id": "MNAR-LIC-000001-p1", "amount": "30,00"})
_pays36 = lambda: [e for e in _L36.events() if e["type"] == "PaymentReceived"]
_pc_36 = _pay36({"form_id": "MNAR-LIC-000001-p2", "amount": "42.01"})
_pd36 = _pay36({"form_id": "MNAR-LIC-000001-p2", "amount": "42", "date": "2099-01-01"})
_pe36 = _pay36({"form_id": "MNAR-LIC-000001-p2", "amount": "42"})
_inv1_36 = lambda: [i for i in ns["invoices_of"](fold(_L36.events())[0]["INV-1"])][0]
_add36("v5.36 a payment is recorded once even if the form is posted twice (the form's own id; the second post says so and writes nothing); an amount above what is still due or a date in the future "
       "is refused; 30,00 then 42 settle the 72.00 invoice: paid, balance 0.00, each payment with its amount, date, method, reference and the balance after it [v5.37: rewritten on purpose - written by main.py's own version]",
       lambda: (len(_pays36()) == 2 and _pa36.url == "/objects/INV-1?done=pay_recorded#lane-lic" and _pb36.url == "/objects/INV-1?done=pay_once#lane-lic"
                and _pc_36.url == "/objects/INV-1?done=error#lane-lic" and _pd36.url == "/objects/INV-1?done=error#lane-lic" and _pe36.url == "/objects/INV-1?done=pay_recorded#lane-lic"
                and [(p["payload"]["amount"], p["payload"]["balance_after"], p["payload"]["form_id"], p["payload"]["method"], p["payload"]["date"]) for p in _pays36()]
                    == [("30.00", "42.00", "MNAR-LIC-000001-p1", "transfer", _today36), ("42.00", "0.00", "MNAR-LIC-000001-p2", "transfer", _today36)]
                and all(p["payload"]["invoice_no"] == "MNAR-LIC-000001" and p["payload"]["invoice_seq"] == 1 and p["payload"]["currency"] == "EUR" and p["writtenBy"] == "workbench " + _wb_version.split(" · ")[0] for p in _pays36())   # v5.37: rewritten on purpose - the writer's version follows main.py's
                and (_inv1_36()["state"], str(_inv1_36()["balance"]), str(_inv1_36()["received_net"]), _inv1_36()["form_id"]) == ("paid", "0.00", "60.00", "MNAR-LIC-000001-p3")))
_c2_36 = _n36()
_bad_inv36 = _try36(lambda: _call35(_R36["invoice_issue"], _Req35(_jul36, _bill36), "INV-OLD", 4))
_bad_free36 = _try36(lambda: _call35(_R36["invoice_issue"], _Req35(_jul36, _bill36), "INV-1", 6))
_cur_pay36 = _try36(lambda: _call35(_R36["payment_record"], _Req35(_cur35, {"csrf": "tok", "form_id": "MNAR-LIC-000003-p1", "amount": "1", "date": _today36}), "INV-2", "MNAR-LIC-000003"))
_add36("v5.36 'Issue the invoice' is refused for a licence already invoiced or a free one, and nothing is written; a curator may not record a payment (the rights officer's lane)",
       lambda: (_n36() == _c2_36 and _bad_inv36.url == "/objects/INV-OLD?done=error#lane-lic" and _bad_free36.url == "/objects/INV-1?done=error#lane-lic" and _cur_pay36 == ("HTTP", 403)))
_v36, _pv36, _cv36 = _try36(lambda: fold(_L36.events()), ({}, {}, {}))
_bb36 = _try36(lambda: ns["boards"](_v36, _pv36, _cv36), {})
_b36 = ((_bb36 or {}).get("museum") or {}).get("licensing") or {}
_bl36 = {lang: _try36(lambda lang=lang: ns["board_list"]("museum", "licence-revenue", _v36, _pv36, _cv36, lang), {}) for lang in ("en", "fr")}
_blh36 = {lang: _try36(lambda lang=lang: _html.unescape(env.get_template("board_list.html").render(ctx(lang, user, active_tab="boards", version="t", asof="2026-10-16T10:00:00+00:00", **_bl36[lang]))), "") for lang in ("en", "fr")}
_bh36 = _try36(lambda: _html.unescape(env.get_template("boards.html").render(ctx("en", user, board=_bb36, which="museum", museum=_bb36["museum"], operator=_bb36["operator"],
                                                                                active_tab="boards", insights_url="", version="t"))), "")
_add36("v5.36 the board's tile 'Licence revenue - invoiced / received' counts the collection's invoices excluding VAT (10g) with the test record left out: 3 invoices, 460.00 invoiced, 60.00 received "
       "('460 / 60'), one link to its list; the list shows each invoice - number, issued, amount and received excluding VAT, state - newest first, in both languages [rewritten on purpose - 47]",
       lambda: ((_b36["invoices"], _b36["invoiced_eur"], _b36["received_eur"], _b36["revenue_tile"]) == (3, "460.00", "60.00", "460 / 60")
                and '<a class="kpi drill" href="/boards/museum/licence-revenue" id="tile-licence-revenue"><b>460 / 60</b><span>EUR of licence revenue — invoiced / received (excl. VAT, test records left out)</span>' in _bh36
                and _bl36["en"]["count"] == 3 and _bl36["en"]["value"] == "460 / 60" and "MNAR-LIC-000002" not in _blh36["en"]
                and all(n in _blh36["en"] for n in ("MNAR-LIC-000001", "MNAR-LIC-000003", "MNAR-LIC-000004")) and "60.00 €" in _blh36["en"] and "360.00 €" in _blh36["en"]
                and ">paid<" in _blh36["en"] and ">due<" in _blh36["en"] and ">payée<" in _blh36["fr"] and ">à payer<" in _blh36["fr"]
                and "Every licence invoice issued on the collection's works (test records left out)" in _blh36["en"] and "Chaque facture de licence" in _blh36["fr"]
                and "3 invoice(s); the tile is their total invoiced / received, excluding VAT." in _blh36["en"] and "3 facture(s) ; la tuile en est le total facturé / encaissé, hors TVA." in _blh36["fr"]
                and [c for c in _bl36["fr"]["cols"]] == ["Objet", "Facture", "Émise le", "Montant HT", "Encaissé HT", "État"]
                and [x["inv"]["no"] for x in _bl36["en"]["all_rows"]][0] == "MNAR-LIC-000004"))
_rep_ev36 = _L36.events()
_R36rep = _try36(lambda: _rep36.compute(_rep_ev36, None, _rep36.read_plan(None), _card36, _today36), {})
_c36rep = (_R36rep or {}).get("c_revenue") or {}
_bc36rep = _try36(lambda: _rep36.board_check(_R36rep, _rep_ev36, set(), os.path.join(WB, "app", "main.py")), {})
_add36("v5.36 eval/licensing_report.py reads the Workbench's own invoices: measured, 3 invoices (the test record's left out), 460.00 + VAT 92.00 = 552.00, 2 payments 72.00, 60.00 received excluding VAT, "
       "VAT to the cent on 3 of 3, numbering 1-4 continuous with one on a test record, 'v5.36' seen live, no paid licence left without an invoice - and its board check agrees with this main.py "
       "[v5.37: rewritten on purpose - the version seen and checked is main.py's own, v5.36 or later]",
       lambda: (_c36rep["status"] == "measured" and (_c36rep["invoices"], _c36rep["net_eur"], _c36rep["vat_eur"], _c36rep["total_eur"]) == (3, "460.00", "92.00", "552.00")
                and (_c36rep["payments"], _c36rep["received_eur"], _c36rep["received_excl_vat_eur"], _c36rep["settled"]) == (2, "72.00", "60.00", 1)
                and _c36rep["vat_check"] == {"checked": 3, "agree": 3, "differ": []} and _c36rep["numbering"]["continuous"] and _c36rep["numbering"]["on_test_records"] == 1
                and _wb_version.split(" · ")[0] in _c36rep["workbench_versions_seen"] and _c36rep["paid_licences_without_invoice"] == 0 and _c36rep["vat_status"] == ["TO_CONFIRM"]
                and _bc36rep["status"] == "agree" and _bc36rep["version"] == _wb_version.split(" · ")[0] and any(f["figure"] == "invoiced, excl. VAT" and f["agree"] for f in _bc36rep["figures"])))
_rfix36 = _try36(lambda: _rep36.fixture_events(True), [])
_rv36 = _try36(lambda: fold(json.loads(json.dumps(sorted(_rfix36, key=lambda e: (str(e["objectId"]), int(e["seq"]))))))[0], {})
_keys36 = ("no", "seq", "licence_id", "net", "vat", "total", "vat_rate", "currency", "vat_status", "due_date", "paid", "balance", "received_net", "state", "payments")
_same36 = _try36(lambda: [(ref, day) for ref in sorted(_rv36) for day in ("2026-10-16", "2026-11-16", "2026-11-17")
                           if [{k: i[k] for k in _keys36} for i in ns["invoices_of"](_rv36[ref], day)] != _rep36.invoices_of(_rep36.fold_object(ref, _rep36.by_object(_rfix36)[ref]), day)], ["error"])
_ol36 = _try36(lambda: {"refs": {x["ref"] for x in _rep36.FIX_OPEN_LIST["objects"]}, "built": _rep36.utc(_rep36.FIX_OPEN_LIST["built"]), "status": "ok", "path": "fixture"}, {})
_Rfix36 = _try36(lambda: _rep36.compute(_rfix36, _ol36, _rep36.read_plan(None), _card36, "2026-11-16"), {})
_bcfix36 = _try36(lambda: _rep36.board_check(_Rfix36, _rfix36, _ol36["refs"], os.path.join(WB, "app", "main.py")), {})
_add36("v5.36 on the licensing report's own fixture, invoices_of is the report's key for key on every object and three days (due, due today, overdue), and the report's board check agrees with this main.py "
       "on all its figures, the revenue ones included (3 invoices, 450.00 invoiced, 143.33 received excluding VAT, the test record out)",
       lambda: (not _same36 and _bcfix36["status"] == "agree" and len(_bcfix36["figures"]) == 22   # v5.40 (unit 42): 15 + the rights-ready list + the 5 loan-money figures; [70: rewritten on purpose - the report compares the time per path: 21 + 1]
                and {f["figure"]: f["board"] for f in _bcfix36["figures"]}["invoices (test records out)"] == 3
                and {f["figure"]: f["board"] for f in _bcfix36["figures"]}["invoiced, excl. VAT"] == "450.00"
                and {f["figure"]: f["board"] for f in _bcfix36["figures"]}["received, excl. VAT (pro rata)"] == "143.33"))
_D36 = _try36(lambda: _rep36.Decimal)
_add36("v5.36 money and VAT as the report counts them (Decimal, to the cent, half up): 0.1 + 0.2 = 0.30; 33.33 at 20 % = 6.67; 10.01 at 5.5 % = 0.55; 1.005 = 1.01; a typed amount reads '1 234,50' and refuses "
       "'-5', '0', '1e3', 'NaN'; Paris dates at the summer-time edges as the report's paris()",
       lambda: (ns["money"](0.1) + ns["money"](0.2) == _D36("0.30") and ns["vat_of"]("33.33", "20") == _D36("6.67") and ns["vat_of"]("10.01", "5.5") == _D36("0.55") and ns["money"]("1.005") == _D36("1.01")
                and all(ns["money"](x) == _rep36.money(x) and ns["vat_of"](x, r) == _rep36.vat_of(x, r) for x in ("60", 60.0, "33.33", "0.05", "", None, "abc") for r in ("20", "10", "5.5"))
                and ns["parse_amount"]("1 234,50") == _D36("1234.50") and ns["parse_amount"]("72") == _D36("72.00") and all(ns["parse_amount"](x) is None for x in ("-5", "0", "1e3", "NaN", "", "12.345"))
                and all(ns["paris_date"](ts) == _rep36.paris(_rep36.utc(ts)).date().isoformat()
                        for ts in ("2026-10-25T00:59:00Z", "2026-10-25T01:00:00Z", "2026-10-24T22:30:00Z", "2026-03-29T00:59:00Z", "2026-03-29T22:30:00Z", "2026-12-31T23:30:00Z", "2026-10-16T10:00:00.123456789+00:00"))))
_objp36 = lambda ref, v, p, lang="en", who=None, can_lic=True: _html.unescape(env.get_template("object.html").render(ctx(lang, who or {"name": "Julien Costa", "roles": ["RightsOfficer"]}, rec=v[ref],
    record=v[ref].get("record") or {}, rec_status=v[ref].get("status"), proposals=[], source_museum=None, events=p.get(ref, []), title=title_of(v[ref], lang), lanes=v[ref]["lanes"],
    rx=i18n.rights_texts(v[ref].get("rights_decision"), lang), can_cat=False, can_validate=False, can_rights=can_lic, can_prov=False, can_collection=False, can_lic=can_lic, can_lic_request=True,
    licence_rows=ns["licence_requests"](v[ref]), licensable=v[ref].get("licensable"), **_v57)))
_vb36, _pb36v, _ = _try36(lambda: fold(_before36), ({}, {}, {}))
_o_wait36, _o_old36 = _try36(lambda: _objp36("INV-2", _vb36, _pb36v), ""), _try36(lambda: _objp36("INV-OLD", _vb36, _pb36v), "")
_o_inv2_en, _o_inv2_fr = _try36(lambda: _objp36("INV-2", _v36, _pv36), ""), _try36(lambda: _objp36("INV-2", _v36, _pv36, "fr"), "")
_o_inv2_cur, _o_inv1 = _try36(lambda: _objp36("INV-2", _v36, _pv36, who=user, can_lic=False), ""), _try36(lambda: _objp36("INV-1", _v36, _pv36), "")
_add36("v5.36 the object page: a paid request waiting is signed through the billing form (the link, no one-click button) and can still be declined; after signing, the invoice line - number, "
       "date, net + VAT = total, due date, received, still due, state - with 'Open the invoice', the staff VAT warning and a payment form (its own id, the balance pre-filled); "
       "paid in full, no payment form; a paid licence signed before v5.36 offers 'Issue the invoice…'; a curator sees the invoice but no form [rewritten on purpose - 47]",
       lambda: ('href="/objects/INV-2/licence/4/sign">✓ Sign the licence and invoice…</a>' in _o_wait36 and 'value="issue"' not in _o_wait36 and 'value="decline"' in _o_wait36
                and 'action="/objects/INV-2/licence/4"' in _o_wait36
                and "Paid licence with no invoice (signed before invoicing was added" in _o_old36 and 'href="/objects/INV-OLD/licence/4/sign">Issue the invoice…</a>' in _o_old36
                and "MNAR-LIC-000003 of " in _o_inv2_en and "360.00 € excl. VAT + VAT 20 % 72.00 € = 432.00 € incl. VAT" in _o_inv2_en and "still due 432.00 €" in _o_inv2_en
                and 'href="/objects/INV-2/invoice/MNAR-LIC-000003">Open the invoice</a>' in _o_inv2_en and "Staff warning — the VAT rate is to be confirmed" in _o_inv2_en
                and 'action="/objects/INV-2/invoice/MNAR-LIC-000003/payment"' in _o_inv2_en and 'name="form_id" value="MNAR-LIC-000003-p1"' in _o_inv2_en and 'name="amount" value="432.00"' in _o_inv2_en
                and "360.00 € HT + TVA 20\u00a0% 72.00 € = 432.00 € TTC" in _o_inv2_fr and "Ouvrir la facture" in _o_inv2_fr and "Avertissement interne" in _o_inv2_fr and "virement" in _o_inv2_fr
                and "MNAR-LIC-000001" in _o_inv1 and ">paid<" in _o_inv1 and "/invoice/MNAR-LIC-000001/payment" not in _o_inv1
                and "MNAR-LIC-000003" in _o_inv2_cur and "/payment" not in _o_inv2_cur and "Issue the invoice" not in _objp36("INV-OLD", _vb36, _pb36v, who=user, can_lic=False)))
_Rb36 = _try36(lambda: _routes36(_Ledger36(_base36)), {})
_gs36 = {lang: _try36(lambda lang=lang: _routes36(_Ledger36(_base36), lang=lang)["licence_sign_form"](_Req35(_jul36), "INV-2", 4), ("", {})) for lang in ("en", "fr")}
_gi36 = _try36(lambda: _Rb36["licence_sign_form"](_Req35(_jul36), "INV-OLD", 4), ("", {}))
_sh36 = {lang: _try36(lambda lang=lang: _html.unescape(env.get_template(_gs36[lang][0]).render(ctx(lang, _jul36, **_gs36[lang][1]))), "") for lang in ("en", "fr")}
_shi36 = _try36(lambda: _html.unescape(env.get_template(_gi36[0]).render(ctx("en", _jul36, **_gi36[1]))), "")
_add36("v5.36 the billing form (the rights officer's): the request, net 360.00 € + VAT 20 % 72.00 € = 432.00 € before signing, the VAT question for the finance office, the licensee's fields "
       "(name pre-filled from the request; France, another EU country, outside the EU - only France invoiced, said so), one button posting to the licence; in invoice mode it posts to "
       ".../invoice; both languages; a curator is refused and a request that needs no billing goes back to the record [rewritten on purpose - 47]",
       lambda: (_gs36["en"][0] == "licence_sign.html" and _gs36["en"][1]["mode"] == "sign" and _gs36["en"][1]["values"]["lic_name"] == "Éditions du Nord SARL"
                and _gs36["en"][1]["prices"] == {"net": "360.00 €", "rate": "20", "vat": "72.00 €", "total": "432.00 €"}
                and re.findall(r'name="(lic_[a-z_]+)"', _sh36["en"]) == ["lic_name", "lic_address", "lic_postcode", "lic_city", "lic_country", "lic_siren", "lic_vat_number", "lic_reference"]
                and re.findall(r'<option value="([A-Z]+)"', _sh36["en"]) == ["FR", "EU", "OTHER"] and 'action="/objects/INV-2/licence/4"' in _sh36["en"] and 'name="action" value="issue"' in _sh36["en"]
                and "For now, only a licensee established in France is invoiced" in _sh36["en"] and "432.00 €" in _sh36["en"] and "Sign the licence and issue the invoice" in _sh36["en"]
                and "VAT rate to be confirmed by the museum's finance office" in _sh36["en"] and "Signer la licence et émettre la facture" in _sh36["fr"] and "Raison sociale ou nom" in _sh36["fr"]
                and _gi36[1]["mode"] == "invoice" and 'action="/objects/INV-OLD/licence/4/invoice"' in _shi36 and 'name="action"' not in _shi36 and "signed before invoicing was added: leave them as they are." in _shi36
                and _call35(_Rb36["licence_sign_form"], _Req35(_cur35), "INV-2", 4) == ("HTTP", 403)
                and getattr(_call35(_Rb36["licence_sign_form"], _Req35(_jul36), "INV-1", 6), "url", "") == "/objects/INV-1#lane-lic"))
_ip36 = {lang: _try36(lambda lang=lang: _routes36(_L36, lang=lang)["invoice_page"](_Req35(_jul36), "INV-2", "MNAR-LIC-000003"), ("", {})) for lang in ("en", "fr")}
_iph36 = {lang: _try36(lambda lang=lang: _html.unescape(env.get_template(_ip36[lang][0]).render(ctx(lang, _jul36, **_ip36[lang][1]))), "") for lang in ("en", "fr")}
def _confirmed36():
    ev = _copy36.deepcopy(_ip36["en"][1]["ev"]); ev["vat_basis"]["status"] = "CONFIRMED"
    return _html.unescape(env.get_template("invoice.html").render(ctx("en", _jul36, **dict(_ip36["en"][1], ev=ev))))
_ipc36 = _try36(_confirmed36, "")
_ipt36 = _try36(lambda: _routes36(_L36)["invoice_page"](_Req35(_jul36), "SYN-INV", "MNAR-LIC-000002"), ("", {}))
_add36("v5.36 the invoice page, from the event alone: in French with English beside it whatever the reader's language - Facture / Invoice, the number, issue / service / due dates, "
       "the museum and the licensee with their identifiers (the museum's marked fictional), the line, Total HT / excl. VAT, TVA / VAT 20 %, Total TTC / incl. VAT, the mentions, the bank details; "
       "the staff warning stays while the VAT is to confirm and goes once CONFIRMED; a test record's invoice says it is not counted; an unknown number is 404 [rewritten on purpose - 47]",
       lambda: (_ip36["en"][0] == "invoice.html" and all(x in _iph36[l] for l in ("en", "fr") for x in (
                    "Facture <span class=\"muted\" lang=\"en\">/ Invoice</span>", "N° MNAR-LIC-000003", "Date d'émission", "Issue date", "Date de la prestation", "Date of service", "Date d'échéance", "Due date",
                    "Musée National des Arts Réunis", "SIREN 000 000 000 (fictif)", "FR00 000000000 (fictif)", "Éditions du Nord SARL", "12 rue des Imprimeurs", "59000 Lille, ", "SIREN 123456789", "FR12123456789",
                    "BC-2026-118", "œuvre « Vue du port »", "the work “Vue du port”", "360.00 €", "72.00 €", "432.00 €", "Total HT", "Total excl. VAT", "TVA 20\u00a0%", "VAT 20 %", "Total TTC", "Total incl. VAT",
                    "prestation de services", "Nature of the transaction: services", "C. com. art. D441-5", "Commercial Code art. L441-10", "IBAN FR76 0000 0000 0000 0000 0000 000 (fictif)",
                    "Avertissement interne", "Staff warning", "CGI art. 279 g"))
                and "Staff warning" not in _ipc36 and "Avertissement interne" not in _ipc36 and "432.00 €" in _ipc36
                and "Test object: this invoice is not counted in the revenue." in _html.unescape(env.get_template("invoice.html").render(ctx("en", _jul36, **_ipt36[1])))
                and _call35(_routes36(_L36)["invoice_page"], _Req35(_jul36), "INV-2", "MNAR-LIC-000099") == ("HTTP", 404)))
_add36("v5.36 the allow-list gains InvoiceIssued and PaymentReceived (the person's events) and still never Published; the register names them in both languages",
       lambda: (all(t in ns["WORKBENCH_EVENTS"] for t in ("InvoiceIssued", "PaymentReceived")) and "Published" not in ns["WORKBENCH_EVENTS"]
                and (i18n.label("event", "InvoiceIssued", "fr"), i18n.label("event", "InvoiceIssued", "en"), i18n.label("event", "PaymentReceived", "fr"), i18n.label("event", "PaymentReceived", "en"))
                    == ("Facture émise", "Invoice issued", "Paiement enregistré", "Payment recorded")))
_dep36 = _try36(lambda: open(os.path.join(_REPO351, "infra", "deploy-workbench.ps1"), encoding="utf-8-sig").read(), "")
_add36("v5.36 the rate card carries the invoicing terms - VAT 20 % TO_CONFIRM (CGI art. 278), 30 days, 12.40 %, 40.00 €, only France, the museum's identifiers and bank as fictional placeholders (10b) - "
       "and the deploy script puts the card where rate_card() reads it first (app\\data\\licence-rate-card.json) and stops unless the Workbench is pinned to one replica (10c); "
       "without the card's terms no paid licence is signed",
       lambda: (_card36["version"] == "v0.2" and _card36["tiers"]["editorial"]["print"] == 60 and (_card36["invoicing"]["vat"]["rate"], _card36["invoicing"]["vat"]["status"], _card36["invoicing"]["vat"]["basis"]) == ("20", "TO_CONFIRM", "CGI art. 278")
                and (_card36["invoicing"]["payment_days"], _card36["invoicing"]["late_rate"], _card36["invoicing"]["recovery_fee"], _card36["invoicing"]["licensee_countries"]) == (30, "12.40", "40.00", ["FR"])
                and all("fictif" in _card36["invoicing"][k][f] for k, f in (("seller", "siren"), ("seller", "vat_number"), ("bank", "iban"), ("bank", "bic"))) and "FICTIONAL" in _card36["invoicing"]["notice"]
                and 'Join-Path $src "app\\data\\licence-rate-card.json"' in _dep36 and "data\\fixtures\\licence-rate-card.json" in _dep36
                and "--min-replicas 1 --max-replicas 1" in _dep36 and "maxReplicas" in _dep36 and _dep36.index("maxReplicas") < _dep36.index("== 1. Build the image")
                and ns["invoice_settings"]() is not None and (lambda c: (ns.__setitem__("_rate_card", dict(c, invoicing={})), ns["invoice_settings"]() is None, ns.__setitem__("_rate_card", c))[1])(_card36)))
_add36("v5.36 the version line leads with v5.36 in French - the licence invoice in the same request, a payment recorded once, the revenue tile, VAT 20 % 'to confirm' - and v5.35.1 after it "
       "[v5.37: rewritten on purpose - v5.36, or a later version merged on top, leads; v5.36's words unchanged]",
       lambda: (re.match(r"v5\.(3[6-9]|[4-9]\d)\b", _wb_version) is not None and "v5.36 · 16 Oct 2026 · facture de licence : signer une licence payante émet sa facture dans la même requête" in _wb_version
                and "TVA à 20 % « à confirmer »" in _wb_version and "un paiement enregistré une seule fois, même envoyé deux fois" in _wb_version
                and "« Revenus des licences — facturés / encaissés » (HT, fiches de test exclues)" in _wb_version
                and _wb_version.index("v5.36 ·") < _wb_version.index("· v5.35.1 · 16 Oct 2026 ·") < _wb_version.index("· v5.35 · 16 Oct 2026 ·")))
ns["_rate_card"] = None
checks_consent += checks36
checks = checks + checks_consent

# ----------------------------------------------------------------------------- M13 option B (16 Oct 2026): Read / Flag on every Trace chain of a test object
checksM13 = []
def _addM13(name, cond):
    """An M13 check: an error while evaluating it fails that check, not the run."""
    try:
        ok = bool(cond())
    except Exception as ex:
        print("M13 check error:", name[:60], repr(ex)); ok = False
    checksM13.append((name, ok))
_sysM13 = {"type": "system", "id": "m13-intake", "display": "Mise en place du test M13 (m13_intake.py)"}
_curM13 = {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay"}
_srcM13 = {"kind": "national_catalogue", "ref": "000PE018724", "url": "https://www.pop.culture.gouv.fr/notice/joconde/000PE018724", "holder": "musée Condé", "field": "former_owners"}
_chainM13 = {"chain": [{"text": "Fould Achille (1882)", "kind": "ownership", "years": [1882], "from": 1882, "to": 1882, "source": _srcM13, "grade": "probable", "watch": []},
                       {"text": "Aumale duc d'", "kind": "ownership", "years": [], "from": None, "to": None, "source": _srcM13, "grade": "probable", "watch": []}],
             "gaps": [], "grade": "probable", "watch": [], "external_status": "ok", "unverified_externally": False,
             "national_match": {"ref": "000PE018724", "holder": "musée Condé", "citation": {"url": _srcM13["url"]}}, "sources_consulted": [{"source": "joconde", "status": "ok"}]}
def _regM13(ref, synthetic=True, extra=()):
    reg = {"ref": ref, "inventory": "MNAR 2026.P." + ref[-1], "museum": "MNAR", "source": "intake", "isSynthetic": synthetic, "isStandIn": False}
    if synthetic:
        reg["m13"] = {"set": "M13-intake-2026-10-22", "slot": int(ref[-1]), "role": "timed"}
    return [{"objectId": ref, "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-22T07:00:00Z", "actor": _sysM13, "payload": reg},
            {"objectId": ref, "seq": 2, "type": "MetadataImported", "ts": "2026-10-22T07:00:01Z", "actor": _sysM13,
             "payload": {"record": {"inventory": "MNAR 2026.P." + ref[-1], "title": "AMOURS PORTANT LES ATTRIBUTS DE CERES", "author": "BAUDRY Paul", "date": "1858",
                                    "technique": "peinture à l'huile, toile", "dimensions": "101 H ; 180 L", "has_image": True, "museum_name": "Musée National des Arts Réunis"},
                         "source": "intake", "scope": "RESEARCH-ONLY", "isSynthetic": synthetic}}] + [dict(e, objectId=ref, seq=3 + i) for i, e in enumerate(extra)]
_trM13 = {"type": "ProvenanceAssessed", "ts": "2026-10-22T07:05:00Z", "actor": {"type": "agent", "id": "trace", "display": "Trace"}, "agent": {"name": "Trace", "model": "rules"}, "payload": _chainM13}
_noteM13 = "Moreau Jean ; 1850 ; achat ; notice 000PE018724, Historique"
_evM13 = (_regM13("M13-1", extra=[_trM13])
          + _regM13("M13-2", extra=[_trM13, {"type": "ProvenanceReviewed", "ts": "2026-10-22T09:04:00Z", "actor": _curM13, "payload": {"outcome": "no_objection", "note": "", "assessed_seq": 3}}])
          + _regM13("M13-3", extra=[_trM13, {"type": "ProvenanceReviewed", "ts": "2026-10-22T09:14:00Z", "actor": _curM13, "payload": {"outcome": "flagged", "note": _noteM13, "assessed_seq": 3}}])
          + _regM13("M13-4")
          + _regM13("M13-5", synthetic=False, extra=[_trM13]))
_vM13, _pM13, _cM13 = fold(_evM13)
def _objM13(ref, lang="en", can_prov=True):
    rec = _vM13[ref]
    who = {"name": "Margaux Delaunay", "roles": ["Curator"], "upn": "margaux@demo", "mode": "simulated"} if can_prov else {"name": "Julien Costa", "roles": ["RightsOfficer"], "mode": "simulated"}
    return _html.unescape(env.get_template("object.html").render(ctx(lang, who, rec=rec, record=rec.get("record") or {}, rec_status=rec.get("status"), proposals=[],
                          source_museum=None, events=_pM13.get(ref, []), title=title_of(rec, lang), info_note=None, lanes=rec["lanes"], rx=i18n.rights_texts(rec.get("rights_decision"), lang),
                          can_cat=True, can_validate=True, can_rights=False, can_prov=can_prov, can_collection=True, csrf="t", done=None, flash_error=None,
                          rights_statuses=list(ns["DECISION_STATUSES"]), collection_statuses=ns["COLLECTION_STATUSES"])))
_addM13("M13 a test object's Trace chain with no watch term and no 1933-45 gap offers Read and Flag with its note, in both languages - no watch banner; the research again stays",
        lambda: (_vM13["M13-1"]["lanes"]["prov"] == "clear" and 'action="/objects/M13-1/provenance"' in _objM13("M13-1") and "Read — no objection" in _objM13("M13-1")
                 and "Flag — blocks publication" in _objM13("M13-1") and 'name="note"' in _objM13("M13-1") and "Provenance watch" not in _objM13("M13-1")
                 and 'action="/objects/M13-1/research"' in _objM13("M13-1") and "Lu — pas d'objection" in _objM13("M13-1", lang="fr")))
_addM13("M13 the same chain on a collection object asks nobody to read it (unchanged: only a watch term or a 1933-45 gap does)",
        lambda: 'action="/objects/M13-5/provenance"' not in _objM13("M13-5") and _vM13["M13-5"]["lanes"]["prov"] == "clear")
_addM13("M13 the person's Read is confirmed on the page in their name (lane done); a Flag shows its corrections and blocks publication [rewritten on purpose - 47]",
        lambda: (_vM13["M13-2"]["lanes"]["prov"] == "done" and "Margaux Delaunay — Read — no objection" in _objM13("M13-2")
                 and _vM13["M13-3"]["lanes"]["prov"] == "blocked" and "Margaux Delaunay — Flag — blocks publication: <i>" + _noteM13 + "</i>" in _objM13("M13-3")))
_addM13("M13 a test object with no chain yet offers nothing to read", lambda: 'action="/objects/M13-4/provenance"' not in _objM13("M13-4"))
_addM13("M13 a rights officer sees a test object's chain but no Read / Flag", lambda: 'action="/objects/M13-1/provenance"' not in _objM13("M13-1", can_prov=False)
        and "Provenance research by Trace" in _objM13("M13-1", can_prov=False))
checks = checks + checksM13

# ---------------------------------------------------------------------------------------------------------------------------------
# v5.38: the content check at intake. The fold keeps the flag and its clearing; the
# object page shows an open flag (what was found, where), the gate's sentence and - for a curator - the clear form with a reason;
# a rights officer sees the flag but no form; a cleared flag shows who cleared it and why; a check that could not run is a flag too.
checks538 = []
def _add538(name, cond):
    try:
        ok = bool(cond())
    except Exception as ex:
        ok = False; name += f" [{type(ex).__name__}: {str(ex)[:120]}]"
    checks538.append((name, ok))
_cur538 = {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay", "roles": ["Curator"], "mode": "simulated"}
_svc538 = {"type": "service", "id": "content-check", "display": "Content check (Azure AI Content Safety)", "on_behalf_of": "samir@demo"}
def _ev538(ref, seq, t, payload, actor=_cur538, ts="2026-10-19T09:00:00Z"):
    return {"objectId": ref, "seq": seq, "type": t, "ts": ts, "actor": actor, "payload": payload}
def _base538(ref):
    return [_ev538(ref, 1, "ObjectRegistered", {"inventory": ref, "museum": "MNAR", "source": "intake", "isSynthetic": True}),
            _ev538(ref, 2, "MetadataImported", {"record": {"inventory": ref, "title": "Affiche", "has_image": False}, "source": "intake",
                                                "scope": "PUBLIC-CANDIDATE", "screen_flags": [], "rights_status": "NOT_CLEARED"})]
_flag538 = {"status": "flagged", "checked": ["text", "image", "archive_note"], "error": None,
            "flags": [{"kind": "harm", "where": "image", "category": "Hate", "severity": 6, "threshold": 4},
                      {"kind": "prompt_attack", "where": "archive_note", "category": "Prompt Shields", "severity": None, "threshold": None}]}
_e538 = (_base538("CC-1") + [_ev538("CC-1", 3, "ContentFlagged", _flag538, actor=_svc538)]
         + _base538("CC-2") + [_ev538("CC-2", 3, "ContentFlagged", _flag538, actor=_svc538),
                               _ev538("CC-2", 4, "ContentCleared", {"reason": "A 1936 poster, held as a historical document", "flag_seq": 3})]
         + _base538("CC-3") + [_ev538("CC-3", 3, "ContentFlagged", {"status": "unavailable", "flags": [], "checked": ["text"], "error": "image: URLError"}, actor=_svc538)]
         + _base538("CC-4"))
_v538, _p538, _c538 = fold(_e538)
def _obj538(ref, lang="en", curator=True):
    rec = _v538[ref]
    who = {"name": "Margaux Delaunay", "roles": ["Curator"], "upn": "margaux@demo", "mode": "simulated"} if curator else {"name": "Julien Costa", "roles": ["RightsOfficer"], "mode": "simulated"}
    return _html.unescape(env.get_template("object.html").render(ctx(lang, who, rec=rec, record=rec.get("record") or {}, rec_status=rec.get("status"), proposals=[],
                          source_museum=None, events=_p538.get(ref, []), title=title_of(rec, lang), info_note=None, lanes=rec["lanes"], rx=i18n.rights_texts(rec.get("rights_decision"), lang),
                          can_cat=True, can_validate=curator, can_rights=not curator, can_prov=curator, can_content=curator, can_collection=True, csrf="t", done=None, flash_error=None,
                          rights_statuses=list(ns["DECISION_STATUSES"]), collection_statuses=ns["COLLECTION_STATUSES"])))
_add538("v5.38 the fold keeps an open content flag with its findings, and records who cleared a flag and why",
        lambda: (_v538["CC-1"]["content_flag"]["status"] == "flagged" and len(_v538["CC-1"]["content_flag"]["flags"]) == 2 and _v538["CC-1"]["content_flag"]["cleared"] is None
                 and _v538["CC-2"]["content_flag"]["cleared"]["by"] == "Margaux Delaunay" and "1936" in _v538["CC-2"]["content_flag"]["cleared"]["reason"]
                 and "content_flag" not in _v538["CC-4"]))
_add538("v5.38 an open flag on the page, in both languages: what was found and where, the planted instruction, the gate's sentence, and the curator's clear form with a reason [rewritten on purpose - 47]",
        lambda: (all(x in _obj538("CC-1") for x in ("Content check:", "Photograph · Hate 6/6", "Archive note: an instruction aimed at the assistants",
                                                     "Nothing is published until a curator clears this flag.", 'action="/objects/CC-1/content/clear"', 'name="reason"', "Clear the flag"))
                 and all(x in _obj538("CC-1", lang="fr") for x in ("Contrôle du contenu :", "Photographie · Hate 6/6", "Lever le signalement",
                                                                   "Rien n'est publié tant qu'un conservateur n'a pas levé ce signalement."))))
_add538("v5.38 a rights officer sees the flag but no clear form (a curator decides)",
        lambda: "Content check:" in _obj538("CC-1", curator=False) and 'action="/objects/CC-1/content/clear"' not in _obj538("CC-1", curator=False))
_add538("v5.38 a cleared flag shows who cleared it and the reason, and no longer asks anyone",
        lambda: ("Content flag cleared by Margaux Delaunay" in _obj538("CC-2") and "1936 poster" in _obj538("CC-2")
                 and 'action="/objects/CC-2/content/clear"' not in _obj538("CC-2") and "Nothing is published until" not in _obj538("CC-2")))
_add538("v5.38 a check that could not run is a flag too (fails closed), worded as such",
        lambda: "the check could not run; the record waits for a person to read it." in _obj538("CC-3") and 'action="/objects/CC-3/content/clear"' in _obj538("CC-3"))
_add538("v5.38 a record with no flag shows no content notice",
        lambda: "Content check:" not in _obj538("CC-4") and "Content flag cleared" not in _obj538("CC-4"))
_add538("v5.38 the two events have labels in both languages, and the Workbench may write them",
        lambda: (i18n.label("event", "ContentFlagged", "en") == "Content flagged (check at intake)" and i18n.label("event", "ContentCleared", "fr") == "Signalement de contenu levé"
                 and "ContentFlagged" in ns["WORKBENCH_EVENTS"] and "ContentCleared" in ns["WORKBENCH_EVENTS"]))

# v5.40 (19 Oct 2026, unit 42) - who holds each photograph's rights; the museum's photography policy; the rights-ready tile
import licensing as _lic40
checks540 = []
def _add540(name, f):
    try: checks540.append((name, bool(f())))
    except Exception as ex: checks540.append((name + f" - {type(ex).__name__}: {ex}", False))
_media40 = [None, {}, {"rights_holder": "museum"}, {"rights_holder": "museum", "credit": "Atelier MNAR"}, {"rights_holder": "open_licence", "licence": "CC0"},
            {"rights_holder": "open_licence", "licence": ""}, {"rights_holder": "third_party", "licence": "CC BY"}, {"rights_holder": "unknown"},
            {"rights_holder": "bogus", "licence": "Licence Ouverte 2.0"}, {"licence": "domaine public"}, {"credit": "Atelier MNAR, 2026"}, {"credit": "Agence X ©"}]
_add540("v5.40 the Workbench's photo_rights is licensing.photo_rights for every holder, policy and studio credit (they cannot drift)",
        lambda: all(ns["photo_rights"](m, pol, st) == _lic40.photo_rights(m, pol, st) for m in _media40 for pol in ("case-by-case", "studio-owned", "nonsense") for st in ("", "atelier mnar")))
_add540("v5.40 the policy is a setting the museum supplies: studio-owned or case-by-case, anything else reads as case-by-case (the safe default)",
        lambda: (ns["photo_policy"]({"MUSEUM_PHOTO_POLICY": "Studio-Owned"}) == "studio-owned" and ns["photo_policy"]({}) == "case-by-case"
                 and ns["photo_policy"]({"MUSEUM_PHOTO_POLICY": "yes"}) == "case-by-case" and ns["studio_credit"]({"MUSEUM_STUDIO_CREDIT": " Atelier MNAR "}) == "Atelier MNAR"))
def _codes40(status, media, policy, deposit=False):
    """a person's decision (licence_codes) and Cachet's (licences) on the same record and photograph, under one policy"""
    old = os.environ.get("MUSEUM_PHOTO_POLICY"); os.environ["MUSEUM_PHOTO_POLICY"] = policy
    try:
        r = {"title": "Vue du port", "_media": media}
        if deposit: r["legal_status"] = "dépôt de l'Etat"
        d = _cachet_v0.Decision(status, "-")
        if deposit: d.basis["deposit"] = "dépôt de l'Etat"
        rule = _cachet_v0.licences(d, r, False, None)
        mine = ns["licence_codes"]({"rights_status": status, "basis": dict(d.basis)}, r)
        keys = ("media_licence_code", "media_rights_holder", "media_cleared", "exhibition_code", "metadata_licence_code")
        return {k: mine.get(k) for k in keys}, {k: getattr(rule, k) for k in keys}
    finally:
        if old is None: os.environ.pop("MUSEUM_PHOTO_POLICY", None)
        else: os.environ["MUSEUM_PHOTO_POLICY"] = old
_mus40 = {"rights_holder": "museum", "credit": "Atelier MNAR"}
_add540("v5.40 a person's rights decision keeps Cachet's photograph rule: for every status, holder and policy, with and without a deposit, the same codes, holder and clearing",
        lambda: all((lambda a: a[0] == a[1])(_codes40(st, m, pol, dep)) for st in ("PUBLIC_DOMAIN", "IN_COPYRIGHT", "UNDETERMINED", "QUARANTINE_IMAGE_RIGHTS")
                    for m in (None, _mus40, {"rights_holder": "open_licence", "licence": "CC0"}, {"rights_holder": "third_party"}, {"rights_holder": "unknown"})
                    for pol in ("case-by-case", "studio-owned") for dep in (False, True)))
_add540("v5.40 a museum-owned photograph is cleared only for a public-domain work, only under the studio-owned policy; in copyright it stays blocked; a deposit keeps its travel code",
        lambda: (_codes40("PUBLIC_DOMAIN", _mus40, "studio-owned")[0] == {"media_licence_code": "MEDIA_SEPARATE", "media_rights_holder": "museum", "media_cleared": True, "exhibition_code": "EXHIBIT_FREE", "metadata_licence_code": "TEXT_PUBLISHABLE"}
                 and _codes40("PUBLIC_DOMAIN", _mus40, "case-by-case")[0]["media_cleared"] is False
                 and _codes40("IN_COPYRIGHT", _mus40, "studio-owned")[0]["media_licence_code"] == "MEDIA_BLOCKED" and _codes40("IN_COPYRIGHT", _mus40, "studio-owned")[0]["media_cleared"] is False
                 and _codes40("PUBLIC_DOMAIN", _mus40, "studio-owned", True)[0]["exhibition_code"] == "EXHIBIT_NEEDS_DEPOSITOR"
                 and _codes40("PUBLIC_DOMAIN", {"rights_holder": "third_party"}, "studio-owned")[0]["media_licence_code"] == "MEDIA_THIRD_PARTY"))
_ev40 = lambda ref, n, t, p, actor={"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay"}: {"objectId": ref, "seq": n, "type": t, "ts": f"2026-10-19T10:{n:02d}:00Z", "actor": actor, "payload": p}
_cach40 = {"type": "agent", "id": "cachet", "display": "Cachet"}
_pd40 = lambda ref, cleared, holder, dep=None: _ev40(ref, 4, "RightsDetermined", {"rights_status": "PUBLIC_DOMAIN", "rule": "R4", "basis": ({"deposit": dep} if dep else {}), "media_licence_code": "MEDIA_SEPARATE",
                                                                              "media_cleared": cleared, "media_rights_holder": holder, "metadata_licence_code": "TEXT_PUBLISHABLE"}, _cach40)
_reg40 = lambda ref: [_ev40(ref, 1, "ObjectRegistered", {"ref": ref, "inventory": ref, "museum": "MNAR"}), _ev40(ref, 2, "MetadataImported", {"record": {"title": "Œuvre " + ref, "inventory": ref}})]
_v40, _p40, _c40 = fold(_reg40("PH-1") + [_ev40("PH-1", 3, "MediaAttached", {"blob": "PH-1/original.jpg", "rights_holder": "museum", "credit": "Atelier MNAR", "licence": ""}), _pd40("PH-1", True, "museum")]
                        + _reg40("PH-2") + [_ev40("PH-2", 3, "MediaAttached", {"blob": "PH-2/original.jpg", "rights_holder": "third_party", "credit": "Agence X"}), _pd40("PH-2", False, "third_party")]
                        + _reg40("PH-3") + [_pd40("PH-3", False, "none")]
                        + _reg40("PH-4") + [_pd40("PH-4", False, "none", "dépôt de l'Etat")])
_b40 = ns["boards"](_v40, _p40, _c40)
_add540("v5.40 the fold keeps the holder; a museum photograph cleared by the rule is licensable; the board's rights-ready tile counts public-domain works with no cleared photograph, not the deposit",
        lambda: (_v40["PH-1"]["photo_rights_holder"] == "museum" and _v40["PH-1"]["licensable"] is True and _v40["PH-2"]["licensable"] is False
                 and ns["rights_ready"](_v40["PH-4"]) is False and ns["media_of"](_v40["PH-1"]) == {"blob": "PH-1/original.jpg", "rights_holder": "museum", "credit": "Atelier MNAR", "licence": ""}
                 and ns["media_of"](_v40["PH-3"]) is None
                 and _b40["museum"]["licensing"]["ready_waiting"] == 2 and _b40["museum"]["licensing"]["licensable"] == 1 and _b40["museum"]["licensing"]["public_domain_text"] == 4))
_in40 = {lang: _html.unescape(env.get_template("intake.html").render(ctx(lang, user, csrf="x", fields=ns["INTAKE_FIELDS"], values={}, error=None, active_tab="queue", photo_holders=ns["PHOTO_HOLDERS"], photo_policy=pol)))
         for lang, pol in (("en", "studio-owned"), ("fr", "case-by-case"))}
_add540("v5.40 the intake asks who holds the photograph's rights - four choices, unknown by default - and states the museum's policy, in both languages",
        lambda: (all(f'<option value="{h}"' in _in40["en"] for h in ("museum", "open_licence", "third_party", "unknown")) and '<option value="unknown" selected>' in _in40["en"]
                 and "Who holds the photograph's rights" in _in40["en"] and "photographs by its studio are museum-owned" in _in40["en"]
                 and "Détenteur des droits de la photographie" in _in40["fr"] and "au cas par cas" in _in40["fr"]))
_add540("v5.40 the intake writes the holder on the photograph's event, refuses an open licence that names none, and credits the studio when the museum holds it",
        lambda: ('"rights_holder": holder' in src and 'i18n.t(lang_of(request), "intake.err.open_licence")' in src
                 and '(studio_credit() if holder == "museum" else "")' in src and i18n.t("en", "intake.err.open_licence").startswith("Open licence ticked")))
_add540("v5.40 a person's decision passes the photograph to the rule, and R0 writes the two new fields as Cachet does",
        lambda: ('licence_codes(payload, {**(rec.get("record") or {}), "_media": media_of(rec)})' in src
                 and ns["r0_rights_payload"]({"category": "access"}, "cachet")["media_cleared"] is False and ns["r0_rights_payload"]({"category": "access"}, "cachet")["media_rights_holder"] == ""))
_add540("v5.40 the version line carries v5.40 in French, v5.39.1 after it (v5.40.1 leads: its own check)",
        lambda: "· v5.40 · 19 Oct 2026 · qui détient les droits de chaque photographie" in _wb_version and "· v5.39.1 · 19 Oct 2026 ·" in _wb_version)
_add540("v5.40.1 Sources and Dashboards sit at the right end of the tabs, after a spacer, away from the museum's sections (Alex, 20 Oct 2026)",
        lambda: "· v5.40.1 · 20 Oct 2026 · Sources et Tableaux de bord à droite de la barre" in _wb_version
                and _base_en.index('href="/plan"') < _base_en.index('class="tabs-gap"') < _base_en.index('href="/sources"') < _base_en.index('href="/boards"')
                and ".tabs .tabs-gap{flex:1 1 auto}" in _css)
_pf_path = os.path.join(WB, "app", "static", "photo-fallback.js")
_pf = open(_pf_path, encoding="utf-8").read() if os.path.exists(_pf_path) else ""
_add540("v5.40.2 a photograph that storage cannot serve never shows a broken-image icon: the page loads photo-fallback.js in its head, which removes the image (or its figure) so the initial tile shows (Alex, 20 Oct 2026)",
        lambda: "v5.40.2 · 20 Oct 2026 · " in _wb_version   # v5.41 (unit 46) took the front of the version line
                and '<script src="/static/photo-fallback.js"></script>' in _base_en
                and _base_en.index('<script src="/static/photo-fallback.js"></script>') < _base_en.index("</head>")
                and 'addEventListener("error"' in _pf and "figure.photo" in _pf and '"/images/"' in _pf and "naturalWidth" in _pf)
_add540("v5.41.1 a dropdown or a file field never runs past its block - the photograph's rights holder on New object, whose longest choice is a sentence (Alex, 20 Oct 2026)",
        lambda: "v5.41.1 · 20 Oct 2026 · " in _wb_version and "· v5.41 · 20 Oct 2026 · " in _wb_version   # [47, 48: rewritten on purpose] v5.41.3 (unit 48), then v5.41.2 (unit 47), took the front of the version line
                and ".edit-fields select{width:100%;max-width:100%" in _css and ".edit-fields dd{min-width:0}" in _css and "select,input[type=file]{max-width:100%}" in _css)
# v5.40 (19 Oct 2026, unit 42, brief step 8) - the money on a loan, and a partnership's income: recorded, never a zero when nothing is
checks540b = []
def _add540b(name, f):
    try: checks540b.append((name, bool(f())))
    except Exception as ex: checks540b.append((name + f" - {type(ex).__name__}: {ex}", False))
_hc = {"type": "person", "id": "claire@demo", "display": "Claire Martin", "roles": ["HeadOfCollections"]}
_e540 = lambda ref, n, t, p: {"objectId": ref, "seq": n, "type": t, "ts": f"2026-10-19T11:{n:02d}:00Z", "actor": _hc, "payload": p}
_rq540 = lambda ref, b: _e540(ref, 3, "LoanRequested", {"borrower": b, "city": "Lyon", "country": "France", "loan_from": "2027-01-10", "until": "2027-04-30", "exhibition": "Paysages"})
_ag540 = lambda ref: _e540(ref, 4, "LoanAgreed", {"request_seq": 3, "borrower": "x", "feasibility": {"flag": "GO", "codes": []}, "note": ""})
_tm540 = lambda ref, n, basis, amt, rs=3: _e540(ref, n, "LoanTermsRecorded", {"request_seq": rs, "basis": basis, "amount_eur": amt, "partner": "Musée des Beaux-Arts de Lyon",
                                                                           "period_from": "2027-01-10", "period_to": "2027-04-30", "agreement_url": "https://contoso.sharepoint.com/sites/loans/conv-" + ref + ".pdf"})
_p540 = lambda ref, n, v, members, income, at: _e540(ref, n, "PartnershipRecorded", {"partnership_id": "PTN-20261019-110000", "version": v, "name": "Paysages du Nord", "partner": "Musée des Beaux-Arts de Lyon",
                                                                                    "period_from": "2027-01-01", "period_to": "2029-12-31", "income_eur": income, "agreement_url": "https://contoso.sharepoint.com/sites/loans/ptn.pdf",
                                                                                    "members": [{"ref": r, "request_seq": 3} for r in members], "recorded_at": at})
_ev540 = (_reg40("LN-1") + [_rq540("LN-1", "MBA Lyon"), _ag540("LN-1"), _tm540("LN-1", 5, "fee", "2500.00"), _tm540("LN-1", 6, "fee", "3000.50"),
                            _p540("LN-1", 7, 1, ["LN-1", "LN-2"], "450000.00", "2026-10-19T11:07:00Z"), _p540("LN-1", 8, 2, ["LN-1", "LN-3"], "600000.00", "2026-10-19T11:08:00Z")]
          + _reg40("LN-2") + [_rq540("LN-2", "MBA Lyon"), _ag540("LN-2"), _tm540("LN-2", 5, "cost-recovery", "1200.00"),
                              _p540("LN-2", 7, 1, ["LN-1", "LN-2"], "450000.00", "2026-10-19T11:07:00Z"), _p540("LN-2", 8, 2, ["LN-1", "LN-3"], "600000.00", "2026-10-19T11:08:00Z")]
          + _reg40("LN-3") + [_rq540("LN-3", "MBA Lyon"), _ag540("LN-3"), _p540("LN-3", 8, 2, ["LN-1", "LN-3"], "600000.00", "2026-10-19T11:08:00Z")]
          + _reg40("LN-4") + [_rq540("LN-4", "Autre"), _e540("LN-4", 4, "LoanDeclined", {"request_seq": 3, "reason": "fragile"}), _tm540("LN-4", 5, "fee", "999.00")])
_v540, _pp540, _c540 = fold(_ev540)
_b540 = ns["boards"](_v540, _pp540, _c540)["museum"]["partnerships"]
_q540 = {r: ns["loan_requests"](_v540[r])[0] for r in ("LN-1", "LN-2", "LN-3", "LN-4")}
_u540 = ns["board_universe"](_v540, _pp540, _c540)
_add540b("v5.40 the two new events are a person's, on the Workbench's allow-list; the assistant still writes no loan event",
         lambda: all(t in ns["WORKBENCH_EVENTS"] for t in ("LoanTermsRecorded", "PartnershipRecorded")) and "LoanAssessed" not in ns["WORKBENCH_EVENTS"]
                 and 'write_event(ref, "LoanTermsRecorded", {**payload, "role": user.get("roles")}, user)' in src and src.count('_check(request, user, "loan", form.get("csrf", ""))') >= 2)
_add540b("v5.40 an agreed loan carries its latest terms (a later record replaces the earlier one); a declined request carries none, even with terms written on it",
         lambda: (_q540["LN-1"]["terms"]["amount_eur"] == "3000.50" and _q540["LN-1"]["terms"]["amount_text"] == "3000.50 €" and _q540["LN-2"]["terms"]["basis"] == "cost-recovery"
                  and _q540["LN-3"]["terms"] is None and _q540["LN-4"]["terms"] is None and _q540["LN-4"]["partnership"] is None))
_add540b("v5.40 the board counts recorded money only: fees 3000.50 and costs recovered 1200.00 on two loans, one agreed loan without terms; the tile 4200 is rounded down, never up",
         lambda: (_b540["terms_recorded"], _b540["terms_missing"], _b540["fees_eur"], _b540["cost_recovered_eur"], _b540["money_tile"], _b540["no_charge"]) == (2, 1, "3000.50", "1200.00", "4200", 0))
_add540b("v5.40 a partnership counts ONCE at its latest version, whatever the copies: version 2 (600000.00, loans LN-1 and LN-3) replaces version 1 (450000.00, LN-1 and LN-2); LN-2 has left it",
         lambda: (_b540["partnership_count"], _b540["partnership_loans"], _b540["partnership_income_eur"], _b540["partnership_tile"], _b540["partnership_per_year_eur"]) == (1, 2, "600000.00", "600000", "200000.00")
                 and _q540["LN-2"]["partnership"] is None and _q540["LN-3"]["partnership"]["version"] == 2 and _q540["LN-1"]["partnership"]["name"] == "Paysages du Nord"
                 and list(ns["partnerships_index"](list(_v540.values()))) == ["PTN-20261019-110000"])
_add540b("v5.40 each list is what its tile counts: the money list's rows add up to the tile, the partnership list holds the two loans and adds each partnership once",
         lambda: (len(ns["board_rows"]("loan-money", _u540)) == 2 and len(ns["board_rows"]("loan-terms-missing", _u540)) == 1 and len(ns["board_rows"]("loan-partnerships", _u540)) == 2
                  and ns["eur_down"](sum((ns["money"](x["q"]["terms"]["amount_eur"]) for x in ns["board_rows"]("loan-money", _u540)), ns["_Dec"]("0.00"))) == _b540["money_tile"]))
_bn540 = ns["boards"](*fold(_reg40("LN-9") + [_rq540("LN-9", "B"), _ag540("LN-9")]))["museum"]["partnerships"]
_bz540 = ns["boards"](*fold(_reg40("LN-8") + [_rq540("LN-8", "B"), _ag540("LN-8"), _tm540("LN-8", 5, "no-charge", "0.00")]))["museum"]["partnerships"]
_add540b("v5.40 nothing recorded is never a zero: an agreed loan without terms leaves every amount None (the board says 'tracked'); a loan at no charge is a recorded 0",
         lambda: (all(_bn540[k] is None for k in ("fees_eur", "cost_recovered_eur", "money_tile", "partnership_income_eur", "partnership_tile", "partnership_per_year_eur")) and _bn540["terms_missing"] == 1
                  and (_bz540["fees_eur"], _bz540["money_tile"], _bz540["no_charge"], _bz540["partnership_tile"]) == ("0.00", "0", 1, None)))
_lt540 = lambda **kw: ns["loan_terms_from_form"]({"basis": "fee", "amount_eur": "2500", "partner": "", "period_from": "", "period_to": "", "agreement_url": "https://x.sharepoint.com/a.pdf", **kw},
                                                   {"seq": 3, "borrower": "MBA Lyon", "loan_from": "2027-01-10", "until": "2027-04-30"})
_add540b("v5.40 the terms form reads amounts as typed and never rounds; it refuses a wrong basis, a zero or a third decimal, a bad or reversed date and a link that is not https",
         lambda: (_lt540()[0] == {"request_seq": 3, "basis": "fee", "amount_eur": "2500.00", "partner": "MBA Lyon", "period_from": "2027-01-10", "period_to": "2027-04-30", "agreement_url": "https://x.sharepoint.com/a.pdf"}
                  and _lt540(amount_eur="2 500,5")[0]["amount_eur"] == "2500.50" and _lt540(basis="no-charge", amount_eur="")[0]["amount_eur"] == "0.00"
                  and [_lt540(**kw)[1] for kw in ({"basis": "gift"}, {"amount_eur": "0"}, {"amount_eur": "12.345"}, {"amount_eur": "-5"}, {"period_from": "2027-02-30"},
                                                  {"period_from": "2027-05-01"}, {"agreement_url": "http://x.example/a.pdf"}, {"agreement_url": "https://x/\"onmouseover=1"}, {"agreement_url": ""})]
                  == ["loan.terms.err.basis", "loan.terms.err.amount", "loan.terms.err.amount", "loan.terms.err.amount", "info.err.date", "loan.terms.err.period",
                      "loan.terms.err.link", "loan.terms.err.link", "agreement.err.none"]))   # [48: rewritten on purpose] no link and no PDF: v5.41.3 asks for one or the other (test_loan_agreement.py)
_ag540l = ns["agreed_loans"](list(_v540.values()))
_pf540 = lambda picked, known=None, **kw: ns["partnership_from_form"]({"partnership_id": "", "name": "Expo", "partner": "MBA Lyon", "period_from": "2027-01-01", "period_to": "2027-12-31",
                                                                       "income_eur": "0", "agreement_url": "https://x.sharepoint.com/p.pdf", **kw}, picked, _ag540l,
                                                                      ns["partnerships_index"](list(_v540.values())) if known is None else known, "20261019-120000", "2026-10-19T12:00:00Z")
_add540b("v5.40 a partnership groups agreed loans only, one partnership per loan; a new one gets its id, a change the next version; 0 income is a recorded zero",
         lambda: (_pf540(["LN-2:3"])[0]["partnership_id"] == "PTN-20261019-120000" and _pf540(["LN-2:3"])[0]["version"] == 1 and _pf540(["LN-2:3"])[0]["income_eur"] == "0.00"
                  and _pf540(["LN-1:3"])[1] == "partner.err.taken" and _pf540(["LN-4:3"])[1] == "partner.err.loans" and _pf540([])[1] == "partner.err.loans"
                  and _pf540(["LN-1:3", "LN-2:3"], partnership_id="PTN-20261019-110000")[0]["version"] == 3
                  and _pf540(["LN-2:3"], partnership_id="PTN-nope")[1] == "partner.err.unknown" and _pf540(["LN-2:3"], name="")[1] == "partner.err.required"
                  and _pf540(["LN-2:3"], period_to="")[1] == "partner.err.period" and _pf540(["LN-2:3"], income_eur="1,234.5")[1] == "partner.err.amount"
                  and [x["key"] for x in _ag540l] == ["LN-1:3", "LN-2:3", "LN-3:3"]))
_add540b("v5.40 a figure is never rounded up: whole euros round down; a period's yearly income is over its calendar years (a leap day changes nothing), down to the cent",
         lambda: ns["eur_down"]("4200.99") == "4200" and ns["per_year_eur"]("1000.00", "2027-01-01", "2027-01-03") == "121666.66" and ns["per_year_eur"]("1000.00", "2027-01-03", "2027-01-01") is None
                 and ns["per_year_eur"]("600000.00", "2027-01-01", "2029-12-31") == "200000.00" and ns["per_year_eur"]("100.00", "2028-02-29", "2029-02-27") == "100.00"
                 and ns["period_years"]("2027-01-10", "2027-04-30") == ns["_Dec"](111) / ns["_Dec"](365)
                 and ns["per_year_eur"]("1000.00", "", "2027-01-01") is None)
_add540b("v5.40 the recording route writes each version on the loans it lists and on those it no longer lists, in one batch",
         lambda: ('refs = sorted({str(x.get("ref")) for x in ((idx.get(pid) or {}).get("members") or [])} | {x["ref"] for x in payload["members"]})' in src
                  and 'write_many([(ref, "PartnershipRecorded", {**payload, "role": user.get("roles")}) for ref in refs], user)' in src and 'picked = form.getlist("loan")' in src))
_L540 = fold(events + lic_evs + [_loan_req, _agreed, {"objectId": "LIC-001", "seq": 11, "type": "LoanTermsRecorded", "ts": "2026-10-19T12:00:00Z", "actor": _hc,
            "payload": {"request_seq": 9, "basis": "cost-recovery", "amount_eur": "1850.00", "partner": "Rijksmuseum", "period_from": "2026-11-02", "period_to": "2027-02-14", "agreement_url": "https://contoso.sharepoint.com/sites/loans/rijks.pdf"}}])[0]["LIC-001"]
_L540b = fold(events + lic_evs + [_loan_req, _agreed])[0]["LIC-001"]
_op540 = lambda lang, rec, cl: _html.unescape(env.get_template("object.html").render(ctx(lang, user, rec=rec, record=rec.get("record") or {}, rec_status=rec.get("status"), proposals=[], source_museum=None, events=[],
          title=title_of(rec, lang), lanes=rec["lanes"], rx=i18n.rights_texts(rec.get("rights_decision"), lang), can_cat=True, can_validate=True, can_rights=False, can_prov=True, can_collection=True, can_lic=False,
          can_lic_request=True, licence_rows=ns["licence_requests"](rec), licensable=rec.get("licensable"), can_loan=cl, can_loan_request=True, loan_rows=ns["_loan_rows_with_feasibility"](rec), **_v57)))
_add540b("v5.40 the object page shows the terms recorded, with the agreement's link and who recorded them; without terms it says nothing is counted, and offers the form to the person who signs for loans",
         lambda: ("<b>Agreement</b> · Cost recovery · 1850.00 € · Rijksmuseum · 2026-11-02 → 2027-02-14" in _op540("en", _L540, True) and 'href="https://contoso.sharepoint.com/sites/loans/rijks.pdf"' in _op540("en", _L540, True)
                  and "Claire Martin" in _op540("en", _L540, True) and "Change the terms" in _op540("en", _L540, True)
                  and "Conditions financières non enregistrées" in _op540("fr", _L540b, True) and 'action="/objects/LIC-001/loan/9/terms"' in _op540("fr", _L540b, True)
                  and all(f'<option value="{b}"' in _op540("fr", _L540b, True) for b in ns["LOAN_BASES"]) and 'action="/objects/LIC-001/loan/9/terms"' not in _op540("en", _L540b, False)))
_pr540 = {lang: _html.unescape(env.get_template("partnerships.html").render(ctx(lang, user, rows=[{**p, "per_year": ns["per_year_eur"](p["income_eur"], p["period_from"], p["period_to"]), "income_text": ns["eur"](p["income_eur"]),
          "loans": [{"ref": x["ref"], "seq": x["request_seq"], "title": "Œuvre " + x["ref"]} for x in p["members"]]} for p in ns["partnerships_index"](list(_v540.values())).values()],
          agreed=_ag540l, edit=None, values={}, picked=set(), csrf="x", can_loan=cl, error=None, ok=None, active_tab="plan"))) for lang, cl in (("en", True), ("fr", False))}
_add540b("v5.40 the Partnerships page lists each partnership once with its yearly figure and its loans, offers only the loans no other partnership holds, and the form only to the person who signs for loans",
         lambda: ("Paysages du Nord" in _pr540["en"] and "600000.00 €" in _pr540["en"] and "200000.00 € a year" in _pr540["en"] and _pr540["en"].count('id="PTN-20261019-110000"') == 1
                  and 'value="LN-2:3">' in _pr540["en"] and 'value="LN-1:3" disabled>' in _pr540["en"] and "(in PTN-20261019-110000)" in _pr540["en"]
                  and 'action="/partnerships"' in _pr540["en"] and 'action="/partnerships"' not in _pr540["fr"] and "Partenariats" in _pr540["fr"]))
# v5.41.5 (21 Oct 2026, unit 24b part E): "Record a partnership" styled like every other form - the loan request form's classes and structure
_pf545 = _pr540["en"][_pr540["en"].index('<form method="post" action="/partnerships"'):_pr540["en"].index("</form>", _pr540["en"].index('action="/partnerships"'))]
_add540b("v5.41.5 the Partnerships form uses the shared form classes: each label above its field (edit-fields one, label for = the field's id, * on the required), "
         "the two dates side by side, the agreement's link and PDF together, the agreed loans a checklist, the loan form's save button - no inline label, no bare fieldset",
         lambda: (_pf545.count('<dl class="edit-fields one">') == 6 and all(f'<label for="{i}">' in _pf545 and f'id="{i}"' in _pf545 for i in ("ptn-name", "ptn-partner", "ptn-from", "ptn-to", "ptn-income", "ptn-link", "ptn-file"))
                  and _pf545.count('<span class="req">*</span>') == 5 and re.search(r'<div class="ptn-pair">\s*<dl class="edit-fields one">\s*<dt><label for="ptn-from">.*?<label for="ptn-to">', _pf545, re.S) is not None
                  and re.search(r'<div class="ptn-agreement">\s*<div class="ptn-pair">.*?name="agreement_url".*?name="agreement_file"', _pf545, re.S) is not None
                  and '<fieldset class="ptn-loans">' in _pf545 and _pf545.count('<label class="ptn-check small">') == len(_ag540l) and '<p class="actions intake-actions"><button class="btn approve primary">' in _pf545
                  and "<p><label>" not in _pf545 and "<fieldset>" not in _pf545
                  and all(x in css for x in (".ptn-form .ptn-pair{display:grid;", ".ptn-form .edit-fields input[type=date],.ptn-form .edit-fields input[type=url]{width:100%;", ".ptn-form .ptn-loans{border:0;", ".ptn-form .ptn-check{display:flex;"))))
_bd540 = {k: _html.unescape(env.get_template("boards.html").render(ctx("en", user, board=bb, which="museum", museum=bb["museum"], operator=bb["operator"], active_tab="boards", insights_url="", version="t")))
          for k, bb in (("none", ns["boards"](*fold(_reg40("LN-9") + [_rq540("LN-9", "B"), _ag540("LN-9")]))), ("some", ns["boards"](_v540, _pp540, _c540)))}
_add540b("v5.40 the board's loans section shows a dash and 'tracked, nothing recorded yet' until the first record, then the recorded sums; the tiles open their lists; the note links to the Partnerships page",
         lambda: ("money on loans: tracked, nothing recorded yet" in _bd540["none"] and "partnerships: tracked, none recorded yet" in _bd540["none"]
                  and "<b>4200</b><span>loan fees and costs recovered, recorded (€)</span>" in _bd540["some"] and "<b>600000</b><span>partnership income recorded (€, over their periods)</span>" in _bd540["some"]
                  and 'href="/boards/museum/loan-money" id="tile-loan-money"' in _bd540["some"] and 'href="/boards/museum/loan-partnerships" id="tile-loan-partnerships"' in _bd540["some"]
                  and '<a href="/partnerships">Partnerships ›</a>' in _bd540["none"] and "never an estimate" in _bd540["none"]))
_add540b("v5.40 every new wording exists in French and English, and the version line says what changed",
         lambda: (all(i18n.t("fr", k) != k and i18n.t("en", k) != k and i18n.t("fr", k) != i18n.t("en", k) for k in ("loan.terms.none", "loan.terms.err.link", "partner.lead", "partner.err.taken",
                  "board.partners.money.none", "bl.what.loan-money", "bl.what.loan-terms-missing", "bl.what.loan-partnerships", "done.loan_terms", "loan.terms.basis.no-charge"))
                  and "l'argent des prêts" in _wb_version.split(" · v5.39.1")[0]))
# ---------------------------------------------------------------- v5.42.3 (21 Oct 2026, unit 24b part K - the E-05b walk: Cachet answered each licence
# request within 0.1 s of the host's poll, but the object page kept "waiting for the assistant's answer (within the minute)" for a minute or more,
# until reloaded twice). A licence request is watched like an assistants' run, and the licence lane's badge says a short state. The routes as
# written, against v5.33's faked store (its events change between two calls) and a stale shared copy; no Azure, no network.
checks542k = []
def _addk(name, cond):
    """A v5.42.3 check: an error while evaluating it fails that check, not the run."""
    try:
        ok_ = bool(cond())
    except Exception as ex:
        print("v5.42.3 check error:", name[:60], repr(ex)); ok_ = False
    checks542k.append((name, ok_))
_savedk = {k: ns.get(k) for k in ("_cache", "_lock", "_container", "_events")}
_kreads = []
ns.update(_lock=_th.Lock(), _events=lambda: [])
_wk = dict(ns, Request=object, HTTPException=_HTTPExc, JSONResponse=_JSON, render=lambda request, name, **kw: (name, kw), lang_of=lambda request: "en",
           csrf_token=lambda request: "t", intake_form=None, read_model=lambda force=False: _kreads.append(force) or ns["_cache"])
exec(src[src.index('def current_user('):src.index('@app.get("/login")')], _wk)
exec(src[src.index('def object_detail('):src.index('@app.get("/api/objects/{ref}")')], _wk)
exec(src[src.index('NO_STORE = '):src.index('@app.get("/api/objects/{ref}/working")')] + src[src.index('def object_working('):src.index('# ----------------------------------------------------------------------------- decisions (E-04')], _wk)
_julk = {"type": "person", "id": "julien@demo", "display": "Julien Costa", "roles": ["RightsOfficer"]}
_nowk = float(int(time.time()))                      # this section's own clock: the page's watch counts from the real time
def _isok(sec_ago): return __import__("datetime").datetime.fromtimestamp(_nowk - sec_ago, __import__("datetime").timezone.utc).isoformat()
def _lic_evs(asked_ago, ref="LIK-001", rights=True):
    """LIK-001: a public-domain record with a clear photograph; Julien registers an education request `asked_ago` seconds ago (before); Cachet
    assesses it (open access) and issues it 4 s later (after). Without `rights`, the same object is not licensable."""
    a = lambda seq, t_, ago, actor, p: {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": t_, "ts": _isok(ago), "actor": actor, "payload": p}
    before = [a(1, "ObjectRegistered", 5000, {"type": "system", "id": "loader"}, {"ref": ref, "isSynthetic": False}),
              a(2, "MetadataImported", 4999, {"type": "system", "id": "loader"}, {"record": {"title": "Le moulin de Dupont", "author": "Dupont, Jean (1801-1870)", "date": "1850", "has_image": True}, "scope": "PUBLIC"})]
    before += [a(3, "RightsDetermined", 4998, _cachet, _pd)] if rights else []
    n = len(before) + 1
    before += [a(n, "LicenceRequested", asked_ago, _julk, {"requester": "Lycée Voltaire", "use": "education", "format": "web", "territory": "france", "duration_months": 36, "channel": "workbench"})]
    after = before + [a(n + 1, "LicenceAssessed", asked_ago - 4, _cachet, {"tier": "OPEN_ACCESS", "licence_code": "OPEN-ACCESS-CC-BY-4.0", "fee_eur": 0.0, "terms": "Image libre…",
                                                                          "terms_en": "Image free to use…", "reason": "Accès ouvert.", "reason_en": "Open access.", "request_seq": n,
                                                                          "issued_by_rule": True, "needs_human": False}),
                      a(n + 2, "LicenceIssued", asked_ago - 4, _cachet, {"licence_id": f"LIC-{ref}-{n + 2:04d}", "tier": "OPEN_ACCESS", "fee_eur": 0.0, "request_seq": n, "issued_by_rule": True})]
    return before, after
def _stalek(evs):
    v, po, _c = fold(events + evs)
    ns["_cache"] = {"at": _now - 20, "view": v, "events": po, "counts": _c}
def _pagek(req, ref="LIK-001", lang="en"):
    try:
        name, kw = _wk["object_detail"](req, ref)
    except Exception as ex:
        return {"watch": f"ERROR {type(ex).__name__}", "auto_refresh": None}, f"ERROR {ex!r}"
    return kw, _html.unescape(env.get_template(name).render(ctx(lang, _cur, **kw)))
def _laneq(html):
    """The licence lane alone, from its opening tag to the next lane."""
    i = html.find('id="lane-lic"')
    return html[i:html.find("<section", i + 1)] if i >= 0 else ""
_kb, _ka = _lic_evs(5)
# (1) the helper: the newest unanswered request, nothing once assessed; open_run as before
_rc = dict(_ka[-2], payload=dict(_ka[-2]["payload"], tier="RATE_CARD", issued_by_rule=False, needs_human=True))
_addk("v5.42.3 open_licence_request: the newest LicenceRequested with no LicenceAssessed for its seq (request_seq) - the request itself; once assessed (open access, or "
      "a rate-card one waiting for a person) nothing is open; open_run is unchanged - a licence request is no assistants' run; RUN_DONE keeps its six banners and gains lic_requested",
      lambda: (ns["open_licence_request"](_kb)["seq"] == 4 and ns["open_licence_request"](_ka) is None and ns["open_licence_request"](_kb + [_rc]) is None
               and ns["open_licence_request"]([]) is None and ns["open_licence_request"](None) is None
               and ns["open_licence_request"](_kb + [dict(_kb[-1], seq=9, id="LIK-001:0009")])["seq"] == 9
               and ns["open_licence_request"](_ka + [dict(_kb[-1], seq=9, id="LIK-001:0009")])["seq"] == 9
               and ns["open_run"](fold(events + _kb)[0]["LIK-001"], _kb) is None
               and ns["RUN_DONE"] == ("cat_asked", "cat_chosen", "cat_returned", "prov_research", "registered", "content_asked", "lic_requested")))
# (2) right after registering: the page reads the object's own events and watches, the banner says the answer shows here
_stalek(_kb[:-1]); _stk = _Store(_kb, _ka); ns["_container"] = lambda: _stk
_kw2, _w2 = _pagek(_Req(_cur, "lic_requested"))
_addk("v5.42.3 right after a licence request (done=lic_requested): the page is built from the object's own events (one query on the object id), shows the request "
      "'waiting for the assistant's answer', and watches like an assistants' run - every 3 s to /api/objects/LIK-001/working, the page's event number, at most "
      "WATCH_SECONDS from the request, the 12-s refresh only inside <noscript>; the 'still working' line waits hidden in the lane; the banner says the answer shows here",
      lambda: ("Lycée Voltaire" in _laneq(_w2) and "waiting for the assistant's answer (within the minute)" in _laneq(_w2) and 'id="watch"' in _w2
               and 'data-url="/api/objects/LIK-001/working"' in _w2 and 'data-seq="4"' in _w2 and 'data-every="3"' in _w2
               and 165 <= _kw2["watch"]["left"] <= 175 and _kw2["auto_refresh"] is True and "<noscript><meta http-equiv=\"refresh\" content=\"12\"></noscript>" in _w2
               and 'data-watch-late hidden>Still working — refresh later.</p>' in _laneq(_w2)
               and "Request registered. The assistant answers within the minute; the answer shows here without refreshing." in _w2
               and [c["query"] for c in _stk.calls] == ["SELECT * FROM c WHERE c.objectId = @o"] and _stk.calls[0].get("partition_key") == "LIK-001"))
# (3) the status endpoint: open while the request waits, closed (and a newer event) once Cachet has answered
_stalek(_kb); _stk = _Store(_kb, _ka); ns["_container"] = lambda: _stk
_kr1 = _try(_wk["object_working"], _Req(_cur), "LIK-001")
_kr2 = _try(_wk["object_working"], _Req(_cur), "LIK-001")
_addk("v5.42.3 the status endpoint counts an unanswered licence request as open - {seq 4, working} while it waits, {seq 6, not working} once Cachet has assessed and "
      "issued it - from the object's own events, no-store",
      lambda: (_kr1.content == {"seq": 4, "working": True} and _kr2.content == {"seq": 6, "working": False}
               and all(r.headers.get("Cache-Control") == "no-store" for r in (_kr1, _kr2)) and len(_stk.calls) == 2))
# (4) answered: the script reloads, and the reload shows the answer at once - no watch left, no 'waiting'
_stalek(_kb); _stk = _Store(_kb, _ka); ns["_container"] = lambda: _stk
_kw4a, _w4a = _pagek(_Req(_cur, "lic_requested"))
_kp4 = _try(_wk["object_working"], _Req(_cur), "LIK-001")
_kreload = _try(lambda: _kp4.content["seq"] > _kw4a["watch"]["seq"] or not _kp4.content["working"])
_kw4b, _w4b = _pagek(_Req(_cur, "lic_requested"))
_addk("v5.42.3 answered: the watch sees Cachet's answer on its next call and reloads; the reload shows the licence issued by the assistant (open access) at once - "
      "no 'waiting' line, no watch, no refresh - where v5.42.2 kept the shared 30-s copy until reloaded twice",
      lambda: ("waiting for the assistant's answer" in _laneq(_w4a) and _kreload is True
               and "Licence issued by the assistant (open access)" in _laneq(_w4b) and "LIC-LIK-001-0006" in _laneq(_w4b)
               and "waiting for the assistant's answer" not in _laneq(_w4b) and _kw4b["watch"] is None and _kw4b["auto_refresh"] is False
               and 'id="watch"' not in _w4b and "http-equiv" not in _w4b))
# (5) timed out: a request the host never answered is watched 3 minutes, then the lane says so (both languages)
_kold, _ = _lic_evs(240)
_stalek(_kold); _stk = _Store(_kold); ns["_container"] = lambda: _stk
_kw5, _w5 = _pagek(_Req(_cur))
_kw5fr, _w5fr = _pagek(_Req(_cur), lang="fr")
_addk("v5.42.3 timed out: a request 4 minutes old that the host never answered is no longer watched - no watch, no script, no refresh, the store not asked - and the "
      "lane says 'Still working — refresh later.' under 'waiting', in both languages",
      lambda: (_kw5["watch"]["left"] == 0 and _kw5["auto_refresh"] is False and 'id="watch"' not in _w5 and "fetch(" not in _w5 and "http-equiv" not in _w5
               and '<p class="small watch-late" data-watch-late>Still working — refresh later.</p>' in _laneq(_w5)
               and "Toujours en cours — actualisez plus tard." in _laneq(_w5fr) and _stk.calls == []))
# (6) an assistants' run and a licence request both open: the page watches the one with more time left; the run's own watch is unchanged
_runb = _lic_evs(10, ref="LIK-003")[0]                                          # LIK-003: a licence request 10 s ago (seq 4) ...
_runb = _runb[:-1] + [dict(_runb[-1], type="AssistantsRequested", ts=_isok(170), actor={"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay"},
                           payload={"reason": "Titre à revoir.", "after": "asked_again", "role": ["Curator"]})]          # ... first, the assistants asked 170 s ago (seq 4)
_both = _runb + [dict(_lic_evs(10, ref="LIK-003")[0][-1], seq=5, id="LIK-003:0005")]
_stalek(_both); _stk = _Store(_both); ns["_container"] = lambda: _stk
_kw6, _w6 = _pagek(_Req(_cur), ref="LIK-003")
_stalek(_runb); _stk = _Store(_runb); ns["_container"] = lambda: _stk
_kw6r, _ = _pagek(_Req(_cur), ref="LIK-003")
_addk("v5.42.3 an assistants' run (asked 170 s ago) and a licence request (10 s ago) both open: the page watches for the longer of the two (about 170 s left), so "
      "the licence answer still shows; the run alone keeps its own 10 s, as before",
      lambda: (160 <= _kw6["watch"]["left"] <= 170 and _kw6["watch"]["seq"] == 5 and 0 < _kw6r["watch"]["left"] <= 10 and 'id="watch"' in _w6
               and ns["open_run"](fold(events + _runb)[0]["LIK-003"], _runb)["seq"] == 4))
for _k, _v in _savedk.items():
    ns[_k] = _v
# (7) the badge: a short state, like the other lanes'; the sentence under the lane's heading
_badge = lambda html: (re.search(r'<header class="lane-head">.*?</div>\s*<span class="pill[^"]*">([^<]*)</span>', _laneq(html), re.S) or [None, None])[1]
def _lkpage(ref, rights, lang):
    """An object page with one answered licence request: licensable (public domain, a clear photograph) or not (no rights decision)."""
    v_, po_, _c_ = fold(events + _lic_evs(5, ref=ref, rights=rights)[1]); r_ = v_[ref]
    return env.get_template("object.html").render(ctx(lang, user, rec=r_, record=r_.get("record") or {}, rec_status=r_.get("status"), proposals=[], source_museum=None,
                                                      events=po_[ref], title=title_of(r_, lang), lanes=r_["lanes"], rx=i18n.rights_texts(r_.get("rights_decision"), lang),
                                                      can_cat=False, can_validate=False, can_rights=False, can_prov=False, can_collection=False, can_lic=False,
                                                      can_lic_request=True, licence_rows=ns["licence_requests"](r_), licensable=r_.get("licensable"), **_v57))
_lk_yes = {l: _lkpage("LIK-004", True, l) for l in ("en", "fr")}
_lk_no = {l: _lkpage("LIK-002", False, l) for l in ("en", "fr")}
_addk("v5.42.3 the licence lane's badge is a short state like the other lanes' - 'Licensable' / 'Concédable', 'Not licensable as it stands' / 'Non concédable en l'état' "
      "- and the sentence moves to a line under the lane's heading, in both languages",
      lambda: (_badge(_lk_yes["en"]) == "Licensable" and _badge(_lk_yes["fr"]) == "Concédable"
               and _badge(_lk_no["en"]) == "Not licensable as it stands" and _badge(_lk_no["fr"]) == "Non concédable en l&#39;état"
               and all(len(_html.unescape(_badge(h) or "x" * 99)) <= 30 for h in list(_lk_yes.values()) + list(_lk_no.values()))
               and '<p class="small lic-note">' + i18n.t("en", "lic.licensable") + "</p>" in _html.unescape(_lk_yes["en"])
               and '<p class="small lic-note">' + i18n.t("fr", "lic.licensable") + "</p>" in _html.unescape(_lk_yes["fr"])
               and '<p class="small lic-note">' + i18n.t("en", "lic.notlicensable") + "</p>" in _html.unescape(_lk_no["en"])
               and _laneq(_lk_yes["en"]).index("</header>") < _laneq(_lk_yes["en"]).index('class="small lic-note"')))
# (8) the words: both languages, the banner without "reload"; the version line
_addk("v5.42.3 the badge's words and the banner exist in French and English and differ; the banner says the answer shows without refreshing (no 'reload', no 'rechargez')",
      lambda: (all(i18n.t("fr", k) != k and i18n.t("en", k) != k and i18n.t("fr", k) != i18n.t("en", k) for k in ("lic.state.licensable", "lic.state.notlicensable", "done.lic_requested"))
               and "without refreshing" in i18n.t("en", "done.lic_requested") and "sans actualiser" in i18n.t("fr", "done.lic_requested")
               and "reload" not in i18n.t("en", "done.lic_requested") and "rechargez" not in i18n.t("fr", "done.lic_requested")))
_addk("v5.42.3 the version line names v5.42.3 first, in French with its no-break spaces, v5.42.2 after it [57: rewritten on purpose - v5.42.4 may lead, v5.42.3 right after it] "
      "[52c: rewritten on purpose - v5.42.5 may lead, then v5.42.4, then v5.42.3] [52e: rewritten on purpose - v5.42.6 may lead, then v5.42.5] "
      "[61: rewritten on purpose - v5.42.7 may lead, then v5.42.6] [66: rewritten on purpose - v5.42.8 may lead, then v5.42.7] [68: rewritten on purpose - v5.42.9 may lead, then v5.42.8] [70: rewritten on purpose - v5.42.10 may lead, then v5.42.9] "
      "[74: rewritten on purpose - v5.42.11 may lead, then v5.42.10]",
      lambda: ("v5.42.3 · 21 Oct 2026 · la voie des licences (unité 24b, partie K)\u00a0: une demande de licence sans réponse est suivie comme un passage des assistants" in _wb_version
               and (_wb_version.startswith("v5.42.3 · ") or (_wb_version.startswith("v5.42.4 · 21 Oct 2026 · en production seulement")
                    and _wb_version.index(" · v5.42.3 · ") < _wb_version.index(" · v5.42.2 · ") and _wb_version.count(" · v5.42.4 · ") == 0)
                    or ((_wb_version.startswith("v5.42.5 · 22 Oct 2026 · ") or (_wb_version.startswith("v5.42.6 · 22 Oct 2026 · ")
                                                               and _wb_version.index(" · v5.42.5 · ") < _wb_version.index(" · v5.42.4 · "))
                                                          or (_wb_version.startswith("v5.42.7 · 23 Oct 2026 · ")      # 61: v5.42.7 may lead, then v5.42.6
                                                              and _wb_version.index(" · v5.42.6 · ") < _wb_version.index(" · v5.42.5 · ") < _wb_version.index(" · v5.42.4 · "))
                                                          or (_wb_version.startswith("v5.42.8 · 23 Oct 2026 · les licences (unité 66)")      # 66: v5.42.8 may lead, then v5.42.7
                                                              and _wb_version.index(" · v5.42.7 · ") < _wb_version.index(" · v5.42.6 · ") < _wb_version.index(" · v5.42.5 · ") < _wb_version.index(" · v5.42.4 · "))
                                                          or (_wb_version.startswith("v5.42.9 · 26 Oct 2026 · les licences (unité 68)")      # 68: v5.42.9 may lead, then v5.42.8
                                                              and _wb_version.index(" · v5.42.8 · ") < _wb_version.index(" · v5.42.7 · ") < _wb_version.index(" · v5.42.6 · ") < _wb_version.index(" · v5.42.5 · ") < _wb_version.index(" · v5.42.4 · "))
                                                          or (_wb_version.startswith("v5.42.10 · 26 Oct 2026 · les licences (unité 70)")      # 70: v5.42.10 may lead, then v5.42.9
                                                              and _wb_version.index(" · v5.42.9 · ") < _wb_version.index(" · v5.42.8 · ") < _wb_version.index(" · v5.42.7 · ") < _wb_version.index(" · v5.42.6 · ") < _wb_version.index(" · v5.42.5 · ") < _wb_version.index(" · v5.42.4 · "))
                                                          or (_wb_version.startswith("v5.42.11 · 26 Oct 2026 · le nom Lantern (unité 74)")      # 74: v5.42.11 may lead, then v5.42.10
                                                              and _wb_version.index(" · v5.42.10 · ") < _wb_version.index(" · v5.42.9 · ") < _wb_version.index(" · v5.42.8 · ") < _wb_version.index(" · v5.42.7 · ") < _wb_version.index(" · v5.42.6 · ") < _wb_version.index(" · v5.42.5 · ") < _wb_version.index(" · v5.42.4 · ")))
                        and _wb_version.count(" · v5.42.4 · 21 Oct 2026 · en production seulement") == 1
                        and _wb_version.index(" · v5.42.4 · ") < _wb_version.index(" · v5.42.3 · ") < _wb_version.index(" · v5.42.2 · ")))
               and "«\u00a0Concédable\u00a0»" in _wb_version and " · v5.42.2 · 21 Oct 2026 · la recherche de provenance" in _wb_version))
checks = checks + checks538 + checks540 + checks540b + checks542k   # [24b part K: v5.42.3's checks join]

bad = [n for n, ok in checks if not ok]
print(f"{len(checks) - len(bad)}/{len(checks)} checks passed"); print("FAILED:", bad) if bad else None
sys.exit(1 if bad else 0)   # v5.28: a failed check fails the run
