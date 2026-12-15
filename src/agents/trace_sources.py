"""trace_sources.py - the external sources Trace may consult, as plug-ins (Alex, 4 Oct 2026: "simple to add a source").

Adding a source = ONE class below (search / fetch / cite) + ONE line in SOURCES + one façade operation on the gateway
(infra; Trace design note §2a, §2c) + a role or Key Vault line only if the source needs a credential. Everything else is shared
and does not change: the quick retries and the deferrals (§2b), the citation written into every chain link, the search log,
the Workbench display. With Joconde alone wired, the mechanism is complete; a second source is an afternoon, not a design.

52b: every source's time on a work is written in its line of the search log (`s`, and `read_s` for its record read) and in Trace's line in
the host's log. Each source has a time limit on a work, as
Folio's lookups have: TRACE_SOURCE_TIMEOUT_S (default 15 s) for its search - every route and pass, the quick retries included - and its
record read; no request starts without time left and none waits past it. All the sources together keep to TRACE_SEARCH_BUDGET_S
(default 20 s) with the model off (trace_v0.assess). A source that runs out is "not consulted" with its time - the national
catalogue as when it does not answer (unverified externally, the research retried later), an added source as when the added sources'
time is up - never "not found", and a search cut part-way is never read as complete.

Every source answers three questions in one shape:
    search(query)  -> list[Candidate]    what the object IS - its name and what the picture shows; never a reference
    fetch(ref)     -> dict | None         the full record behind a candidate
    cite(record)   -> Citation            reference, address, holder, licence line - what every chain link carries
and declares: name, label (fr/en), licence, the public API address, and a path on the gateway façade.
Calls go through the gateway when APIM_GATEWAY_URL is set ({gateway}/sources/<name>/..., same identity and key as the model
calls - the façade logs every query), straight to the public API otherwise (dev box). `TRACE_SOURCES` (comma list, default
"joconde") says which sources are on. `consult()` is what Trace calls: it runs every enabled source with the §2b quick
retries and returns the candidates plus a `consulted` list - one entry per source with status ok | unavailable |
not_connected and the time. Unavailable is never "not found": the caller records a deferral (§2b), it never writes a gap.
No third-party HTTP library: urllib from the standard library, so the host image needs nothing new.

a curator adds a source on the Workbench's
Sources page - a website's search link or an uploaded list - with no code and no redeploy. Those definitions live in the event store's
`sources` container; the host hands them in through STORE (host.py v0.7.5), and enabled_sources() returns the built-ins of TRACE_SOURCES
PLUS the stored sources on trial or trusted. StoredSource runs one through source_kinds.py - the SAME file the Workbench's Test button runs
(src/workbench/app/source_kinds.py; the host image carries a copy). A stored source is fetched through the gateway's one generic fetch
operation ({gateway}/sources/fetch/?source=…&url=…, which enforces the allowed-sites list) when SOURCES_FETCH_VIA_GATEWAY=1, else straight
with the same list checked in code. A stored source never holds Trace up: no quick retries, and its silence is recorded, never deferred.
"""
import datetime, difflib, json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
try:
    import source_kinds as SK                                # the host image: a copy beside this file (src/agents/Dockerfile)
except ImportError:                                          # the repository: the Workbench's file is the one file
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "workbench", "app"))
    import source_kinds as SK

QUICK_RETRIES_S = (2, 10, 30)                       # §2b step 1 - a blip never becomes a deferral (tests set this to ())
USER_AGENT = "MNAR-Trace/0.1 (Lantern; provenance research assistant)"


class SourceUnavailable(Exception):
    """The source could not be reached or answered with a server error - record as 'not consulted', never as 'not found'."""


class NotConnected(Exception):
    """The source exists in the design but is not wired in this demonstration."""


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(v):
    if v is None: return ""
    if isinstance(v, (list, tuple)): return " ; ".join(_text(x) for x in v if x is not None)
    return str(v).strip()


def _pick(record, *names):
    """Case-insensitive field lookup over the candidate names (open-data portals lower-case the Joconde labels)."""
    low = {str(k).lower(): v for k, v in record.items()}
    for n in names:
        if n.lower() in low and _text(low[n.lower()]):
            return _text(low[n.lower()])
    return ""


ARTICLES = ("le ", "la ", "les ", "l'", "l’", "un ", "une ", "des ", "the ", "a ", "an ")


def norm_title(t: str) -> str:
    """One form for the catalogue's spellings of a title: 'Le Radeau de la Méduse' · 'Radeau de la Méduse (Le)' · 'RADEAU DE LA
    MEDUSE' are the same title. Lower case, the inverted or leading article dropped, accents and punctuation ignored."""
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower().strip()
    t = re.sub(r"\s*\((le|la|les|l'|l’|un|une|des|the|a|an)\)\s*$", "", t)           # the inverted article at the end
    for a in ARTICLES:
        if t.startswith(a): t = t[len(a):]; break
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def strip_accents(t: str) -> str:
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode()


def search_title(t: str) -> str:
    """What the extract is asked for: the title without its leading article - a substring of both spellings ('Le Radeau de la
    Méduse' and 'Radeau de la Méduse (Le)' both contain 'Radeau de la Méduse')."""
    t = str(t or "").strip()
    low = t.lower()
    for a in ARTICLES:
        if low.startswith(a): return t[len(a):].strip()
    return t


def similarity(a, b):
    return round(difflib.SequenceMatcher(None, norm_title(a), norm_title(b)).ratio(), 3)


STOP_WORDS = {"le", "la", "les", "l", "de", "du", "des", "d", "et", "au", "aux", "un", "une", "dit", "dite", "aussi", "en", "sur", "sous",
              "avec", "sans", "pour", "par", "the", "of", "and", "portrait", "paysage", "nature", "morte", "etude", "étude", "scene", "scène"}


def key_word(text):
    """The most distinctive word of a title (longest, not a stop word, 5+ letters) - the second pass when the whole title
    is not found as written: 'Radeau de la Méduse (Le)' -> 'Radeau'. Empty when the title has no such word."""
    words = [w.strip("-") for w in re.split(r"[^\w-]+", text or "") if w.strip("-")]
    cands = [w for w in words if len(w) >= 5 and w.lower() not in STOP_WORDS]
    return max(cands, key=len) if cands else ""


class Candidate(dict):
    """ref, title, author, date, holder, score, source - plus 'why' (the words that matched)."""


class Citation(dict):
    """source, ref, url, holder, licence, retrieved_at - the shape written into every provenance link."""


class ExternalSource:
    name = "base"; label = {"fr": "source externe", "en": "external source"}
    licence = ""; public_base = ""; facade_path = ""; timeout_s = 12
    transport = None                                  # tests inject (url, headers, timeout) -> (status, body_text)

    @property
    def enabled(self):
        return self.name in [s.strip() for s in os.environ.get("TRACE_SOURCES", "joconde").split(",") if s.strip()]

    @staticmethod
    def via_gateway() -> bool:
        """The façade operations on the gateway (/sources/<name>/...) are added by infra (design note §2c, backlog item 10). Until
        they exist, calls go straight to the public API even when APIM_GATEWAY_URL is set - switch with SOURCES_VIA_GATEWAY=1."""
        return bool(os.environ.get("APIM_GATEWAY_URL")) and os.environ.get("SOURCES_VIA_GATEWAY", "").strip().lower() in ("1", "true", "yes")

    def base_url(self):
        gw = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/")
        return f"{gw}/sources/{self.name}" if self.via_gateway() else self.public_base.rstrip("/")

    def _request(self, url, params=None, method="GET", body=None, content_type=None):
        """One HTTP call with the shared error mapping: 404 -> None (not found); 5xx/429/network -> SourceUnavailable;
        anything that is not JSON -> SourceUnavailable (an HTML error page is not an answer)."""
        if params:
            url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if content_type:
            headers["Content-Type"] = content_type
        key = os.environ.get("APIM_SUBSCRIPTION_KEY", "")
        if self.via_gateway() and key:
            headers["api-key"] = key
        data = body.encode("utf-8") if isinstance(body, str) else body
        wait = window_timeout(self.name, self.timeout_s)              # 52b: no request without time left on this work; none waits past it
        try:
            if self.transport:
                try:
                    status, text = self.transport(url, headers, wait, method, data)
                except TypeError:                                   # older test fakes take three arguments
                    status, text = self.transport(url, headers, wait)
            else:
                req = urllib.request.Request(url, data=data, headers=headers, method=method)
                with urllib.request.urlopen(req, timeout=wait) as r:
                    status, text = r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as ex:
            if ex.code == 404: return None
            raise SourceUnavailable(f"{self.name}: HTTP {ex.code}") from ex
        except (urllib.error.URLError, TimeoutError, OSError) as ex:
            if window_spent():                                      # 52b: the time ran out during the request
                _LIMIT["hit"] = True
                raise SourceTimeLimit(f"{self.name}: {window_note()}") from ex
            raise SourceUnavailable(f"{self.name}: {type(ex).__name__}: {str(ex)[:120]}") from ex
        if status == 404: return None
        if status >= 500 or status == 429: raise SourceUnavailable(f"{self.name}: HTTP {status}")
        if status >= 400: raise SourceUnavailable(f"{self.name}: HTTP {status} (query refused)")
        try:
            return json.loads(text)
        except ValueError as ex:
            raise SourceUnavailable(f"{self.name}: not JSON ({(text or '').strip()[:60]!r})") from ex

    def _get(self, path, params=None):
        return self._request(self.base_url() + path, params)

    # the three questions - a source overrides these
    def search(self, query): raise NotImplementedError
    def fetch(self, ref): raise NotImplementedError
    def cite(self, record): raise NotImplementedError
    def available(self):
        """Health probe for the deferral logic: True / False, never raises."""
        try:
            self.search("test"); return True
        except (SourceUnavailable, NotConnected): return False


class JocondeSource(ExternalSource):
    """The national catalogue of the musées de France (Ministry of Culture, POP). Metadata: Licence Ouverte 2.0.
    Search, in order: POP's own search service (api.pop.culture.gouv.fr/search/joconde - Elasticsearch, ranked), then
    data.gouv.fr's tabular API over the weekly open-data extract (resource 7e3307c2…, refreshed every Wednesday 06:00).
    The Ministry's former Opendatasoft portal (data.culture.gouv.fr) answers with a web page since autumn 2026 - its successor
    culture.data.gouv.fr is a data.gouv.fr variant, so the tabular API is the open-data door now (5 Oct 2026).
    Fetch: POP's own notice API - the route mirror_images.py has used since 29 Sept 2026.
    On the dev box:  python trace_sources.py --probe  prints what every route answers (status, first characters)."""
    name = "joconde"; label = {"fr": "Joconde — catalogue collectif des musées de France", "en": "Joconde — the national catalogue of the musées de France"}
    licence = "Metadata: Licence Ouverte / Open Licence 2.0 (Ministère de la Culture). Photographs: each carries its own rights."
    public_base = "https://www.pop.culture.gouv.fr"
    notice_api = "https://api.pop.culture.gouv.fr/notices/joconde/{ref}"
    notice_url = "https://www.pop.culture.gouv.fr/notice/joconde/{ref}"

    # Tried in order; the first route that answers JSON with rows wins; the route used is kept in last_route for the log.
    # 5 Oct 2026 on the dev box: pop_msearch 404, pop_search 404 (POP's own search page said "impossible de se connecter au
    # serveur" the same afternoon), the portal route HTML - so the tabular route is the one expected to answer.
    SEARCH_ROUTES = ("pop_msearch", "pop_search", "pop_search_post", "datagouv_tabular")
    pop_api = "https://api.pop.culture.gouv.fr"
    tabular_resource = "https://tabular-api.data.gouv.fr/api/resources/7e3307c2-f2ff-455c-bbca-bb6f11aec7bb"   # base-joconde-extrait.csv (data.gouv.fr)

    @property
    def tabular(self):
        """The extract's rows. Through the gateway façade: {gateway}/sources/joconde/extract/data/ (infra/add-source-facade.ps1)."""
        gw = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/")
        return (f"{gw}/sources/{self.name}/extract/data/" if self.via_gateway() else self.tabular_resource + "/data/")

    @property
    def tabular_profile(self):
        gw = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/")
        return (f"{gw}/sources/{self.name}/extract/profile/" if self.via_gateway() else self.tabular_resource + "/profile/")
    TITLE_COLUMNS = ("Titre", "TITR", "titre", "TITRE", "title")    # the extract's title column, whichever spelling this week's file uses
    _title_column = None                                             # learned once per process from the file's own header
    _seen = {}                                                       # full extract rows by reference, from the last searches (fetch reads them first)
    last_route = None
    last_query = None                                                # what was actually searched (the title, or its key word on the second pass)

    def _tabular_title_column(self):
        """The title column of the open-data extract, read from the file's header (/profile/) - never assumed."""
        if JocondeSource._title_column: return JocondeSource._title_column
        col = self.TITLE_COLUMNS[0]
        try:
            prof = self._request(self.tabular_profile)
            header = ((prof or {}).get("profile") or {}).get("header") or []
            col = next((c for c in self.TITLE_COLUMNS if c in header), col)
            if header: JocondeSource._title_column = col
        except SourceUnavailable:
            pass
        return col

    def _plan(self, route, q, title, limit):
        """The request a route makes: (url, params, method, body, content_type) - one place to read when a route changes."""
        gw = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/")
        pop = f"{gw}/sources/{self.name}" if self.via_gateway() else self.pop_api
        es_query = {"query": {"multi_match": {"query": q, "fields": ["TICO^3", "TITR^3", "AUTR", "DENO"], "operator": "and"}}, "size": limit}
        if route == "pop_msearch":                                   # the site's own search service (Elasticsearch multi-search)
            body = json.dumps({"preference": "res"}) + "\n" + json.dumps(es_query) + "\n"
            return (f"{pop}/search/joconde/_msearch", None, "POST", body, "application/x-ndjson")
        if route == "pop_search":
            return (f"{pop}/search/joconde/_search", {"q": q, "size": limit}, "GET", None, None)
        if route == "pop_search_post":
            return (f"{pop}/search/joconde/_search", None, "POST", json.dumps(es_query), "application/json")
        if route == "datagouv_tabular":                              # data.gouv.fr's tabular API over the open-data CSV
            col = self._tabular_title_column()
            return (self.tabular, {f"{col}__contains": search_title(title or q), "page_size": max(limit, 20)}, "GET", None, None)   # 6 Oct: without the article, so both spellings answer
        return None

    def _route(self, route, q, title, limit):
        plan = self._plan(route, q, title, limit)
        if not plan: return None
        url, params, method, body, ctype = plan
        return self._request(url, params, method=method, body=body, content_type=ctype)

    def _raw(self, url, params=None, method="GET", body=None, content_type=None):
        """Probe only: (status, content-type, text) of whatever comes back - no JSON parsing, no error mapping."""
        if params: url = url + ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if content_type: headers["Content-Type"] = content_type
        data = body.encode("utf-8") if isinstance(body, str) else body
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                return r.status, r.headers.get("Content-Type", ""), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as ex:
            return ex.code, ex.headers.get("Content-Type", ""), (ex.read() or b"").decode("utf-8", "replace")
        except Exception as ex:
            return 0, type(ex).__name__, str(ex)[:200]

    @staticmethod
    def _rows(data):
        """The records in whatever shape the route returns."""
        if not isinstance(data, dict): return []
        if "responses" in data:                                      # _msearch
            hits = ((data.get("responses") or [{}])[0].get("hits") or {}).get("hits") or []
            return [h.get("_source") or {} for h in hits]
        if "hits" in data:                                           # _search
            return [h.get("_source") or {} for h in ((data.get("hits") or {}).get("hits") or [])]
        if "data" in data:                                           # tabular api
            return data.get("data") or []
        rows = data.get("results") or data.get("records") or []     # any portal that answers results/records
        return [r.get("record", {}).get("fields", r) if isinstance(r, dict) and "record" in r else r for r in rows]

    def search(self, query, limit=10, title=None):
        q = " ".join(w for w in query.replace('"', " ").split() if len(w) > 2)[:200]
        if not q: return []
        errors, failed = [], False
        for route in self.SEARCH_ROUTES:
            try:
                data = self._route(route, q, title, limit)
            except SourceUnavailable as ex:
                errors.append(f"{route}: {str(ex)[:80]}"); failed = True; continue
            if data is None:
                errors.append(f"{route}: 404"); continue
            if isinstance(data, dict) and data.get("error") and not data.get("responses") and not data.get("hits"):
                errors.append(f"{route}: {str(data.get('error'))[:60]}"); failed = True; continue      # an error written as JSON is not an answer
            rows = self._rows(data)
            self.last_query = title or q
            if route == "datagouv_tabular":
                # 6 Oct: the extract spells one title several ways - 'Le Radeau de la Méduse' (a regional museum) and 'LE RADEAU DE LA
                # MEDUSE' (the Louvre, no accents). A substring search sees one form at a time, so the unaccented form is asked too
                # and the rows merged by reference - the versions of a work must ALL come back for the ambiguity rule to see them.
                col = self._tabular_title_column()
                asked = search_title(title or q); plain = strip_accents(asked)
                if plain.lower() != asked.lower():
                    try:
                        more = self._rows(self._request(self.tabular, {f"{col}__contains": plain, "page_size": max(limit, 20)}) or {})
                        seen_refs = {_pick(r, "Reference", "REF", "reference") for r in rows}
                        rows += [r for r in more if _pick(r, "Reference", "REF", "reference") not in seen_refs]
                    except SourceUnavailable as ex:
                        errors.append(f"{route} (unaccented): {str(ex)[:80]}")
                if not rows:                                                                          # the title as written is not in the extract:
                    key = key_word(plain or asked)                                                    # a pass on its most distinctive word
                    if key and key.lower() != asked.lower():
                        try:
                            data = self._request(self.tabular, {f"{col}__contains": key, "page_size": max(limit, 20)})
                            rows = self._rows(data) if data else []; self.last_query = key
                        except SourceUnavailable as ex:
                            errors.append(f"{route} (word): {str(ex)[:80]}")
            if not rows and route != self.SEARCH_ROUTES[-1]:
                errors.append(f"{route}: 0 rows"); continue                                            # try the next route before saying 'nothing'
            self.last_route = route
            out = []
            if len(JocondeSource._seen) > 1000: JocondeSource._seen.clear()
            for r in rows:
                ref = _pick(r, "REF", "reference", "Référence", "ref"); t = _pick(r, "TICO", "TITR", "titre", "Titre", "title")
                if not ref: continue
                if route == "datagouv_tabular": JocondeSource._seen[ref] = r      # every column of the record is already here
                out.append(Candidate(ref=ref, title=t, author=_pick(r, "AUTR", "auteur", "Auteur", "author"), date=_pick(r, "MILL", "millesime_de_creation", "Millésime de création", "Millesime de creation", "date"),
                                     holder=_pick(r, "NOMOFF", "nom_officiel_musee", "Nom officiel du musée", "Nom officiel musée", "museum_name"), city=_pick(r, "VILLE_M", "VILLE", "ville", "Ville", "city"),
                                     domain=_pick(r, "DOMN", "domaine", "Domaine", "domain"), score=similarity(query, t), source=self.name,
                                     dimensions=_pick(r, "Mesures", "DIMS"), technique=_pick(r, "Materiaux_techniques", "TECH"), denomination=_pick(r, "Denomination", "DENO"),
                                     why=[w for w in q.split() if w.lower() in t.lower()], route=route))
            return sorted(out, key=lambda c: -c["score"])
        if not failed:                                               # every route answered 404: nothing found, not unavailable
            return []
        raise SourceUnavailable("joconde search: " + " | ".join(errors))

    def fetch(self, ref):
        """The full record behind a reference. Door 1: the open-data extract (every column of the record; the row kept from
        the search when there is one, else one call by reference). Door 2: POP's notice API, read when the extract has no
        row for this reference (a record newer than this week's extract). None = no such record in either; SourceUnavailable
        only when the extract could not be asked and POP did not answer either."""
        row = JocondeSource._seen.get(ref)
        extract_asked, err = row is not None, ""
        if row is None:
            try:
                data = self._request(self.tabular, {"Reference__exact": ref, "page_size": 1})
                rows = self._rows(data) if data else []
                row = rows[0] if rows and _pick(rows[0], "Reference", "REF", "reference") == ref else None
                extract_asked = True
            except SourceUnavailable as ex:
                err = str(ex)
        if row is not None:
            self.last_route = "datagouv_tabular"
            return self._record(row, ref)
        gw = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/")
        url = f"{gw}/sources/{self.name}/notices/joconde/{ref}" if self.via_gateway() else self.notice_api.format(ref=ref)   # the façade passes /notices/* through to POP
        self_base = None
        try:
            # reuse _get's transport and error mapping by temporarily pointing the base at the notice API
            self_base, self.public_base = self.public_base, url.rsplit("/notices/", 1)[0]
            data = self._get("/notices/" + url.rsplit("/notices/", 1)[1])      # /notices/joconde/<ref> - the base's name stays in the path
        except SourceUnavailable:
            if extract_asked: return None                        # the extract answered 'no such reference'; POP being down adds nothing
            raise
        finally:
            if self_base is not None: self.public_base = self_base
        if not data:
            if extract_asked or not err: return None
            raise SourceUnavailable(err)                          # neither door answered
        self.last_route = "pop_notice"
        return self._record(data if isinstance(data, dict) else {}, ref)

    def _record(self, rec, ref):
        """One shape for both doors: the extract's labelled columns (Titre, Mesures, Historique …) and POP's field codes (TITR, DIMS, HIST …)."""
        loc = _pick(rec, "Localisation", "LOCA")
        return {"ref": ref, "title": _pick(rec, "Titre", "TICO", "TITR", "titre"), "author": _pick(rec, "Auteur", "AUTR", "auteur"),
                "date": _pick(rec, "Millesime_de_creation", "MILL", "millesime_de_creation"),
                "period": _pick(rec, "Periode_de_creation", "PERI", "Epoque", "EPOQ"),
                "technique": _pick(rec, "Materiaux_techniques", "Technique", "TECH"), "dimensions": _pick(rec, "Mesures", "DIMS"),
                "description": _pick(rec, "Description", "DESC"), "subject": _pick(rec, "Sujet_represente", "REPR"),
                "inscriptions": _pick(rec, "Inscription", "INSC"), "school": _pick(rec, "Ecole_pays", "ECOL"),
                "domain": _pick(rec, "Domaine", "DOMN"), "denomination": _pick(rec, "Denomination", "DENO"),
                "inventory": _pick(rec, "Numero_inventaire", "INV"),
                "history": _pick(rec, "Historique", "HIST", "historique"), "former_owners": _pick(rec, "Ancienne_appartenance", "APTN", "ancienne_appartenance"),
                "acquisition": _pick(rec, "Date_d_acquisition", "DACQ"), "legal_status": _pick(rec, "Statut_juridique", "STAT"),
                "deposit": _pick(rec, "Lieu_de_depot", "DEPO"), "discovery": _pick(rec, "Decouverte_collecte", "DECV"),
                "bibliography": _pick(rec, "Bibliographie", "BIBL"), "exhibitions": _pick(rec, "Exposition", "EXPO"),
                "holder": _pick(rec, "Nom_officiel_musee", "NOMOFF", "nom_officiel_musee"),
                "city": _pick(rec, "Ville", "VILLE_M", "VILLE", "ville") or (loc.split(";")[0].strip() if loc else ""),
                "image": _pick(rec, "Lien_image", "Images", "IMG", "image"), "updated": _pick(rec, "Date_de_mise_a_jour", "DMAJ"),
                "source": self.name}

    def cite(self, record):
        return Citation(source=self.name, ref=record.get("ref", ""), url=self.notice_url.format(ref=record.get("ref", "")),
                        holder=record.get("holder", ""), licence="Licence Ouverte 2.0 — Ministère de la Culture, base Joconde",
                        record_updated=record.get("updated", ""), retrieved_at=now_iso())


class RoseVallandSource(ExternalSource):
    """MNR / Rose-Valland: works recovered after 1945 awaiting restitution (same POP platform). In the design (§2a) as the
    1933–45 check; NOT connected in this demonstration - the class shows the shape a second source takes. Turning it on =
    implement search/fetch against POP's 'mnr' base, add 'rose-valland' to TRACE_SOURCES, add the façade operation."""
    name = "rose-valland"; label = {"fr": "Rose-Valland (MNR) — œuvres en attente de restitution", "en": "Rose-Valland (MNR) — works awaiting restitution"}
    licence = "Metadata: Licence Ouverte 2.0 (Ministère de la Culture)."
    public_base = "https://www.pop.culture.gouv.fr"

    @property
    def enabled(self):
        return "rose-valland" in os.environ.get("TRACE_SOURCES", "")

    def search(self, query): raise NotConnected("rose-valland: not connected in this demonstration")
    def fetch(self, ref): raise NotConnected("rose-valland: not connected in this demonstration")
    def cite(self, record): return Citation(source=self.name, ref=record.get("ref", ""), url=f"{self.public_base}/notice/mnr/{record.get('ref', '')}",
                                            holder="", licence=self.licence, retrieved_at=now_iso())


SOURCES = {"joconde": JocondeSource, "rose-valland": RoseVallandSource}     # <- a built-in source: one class above, one line here (unit 14: or none at all - the Sources page)


# ----------------------------------------------------------------------------- the sources added on the Workbench's Sources page
STORE = None                 # a function -> the `sources` container's events; the host sets it (host.py v0.7.5). None: built-ins only
STORE_CACHE_S = 30           # a source switched off on the page stops being used within this many seconds
_STORED = {"at": None, "value": {}, "error": None}


def stored_sources(force: bool = False) -> dict:
    """{id: source} folded from the register (source_kinds.fold_sources), read at most every STORE_CACHE_S. If the register cannot be
    read, the last one read stands (none at first) and the reason is kept for the host's line - research never stops for it."""
    if STORE is None:
        return {}
    now = time.monotonic()
    if not force and _STORED["at"] is not None and now - _STORED["at"] < STORE_CACHE_S:
        return _STORED["value"]
    try:
        _STORED.update(value=SK.fold_sources(STORE()), error=None)
    except Exception as ex:                                  # e.g. the container is not created yet (STEPS.md): built-ins only
        _STORED["error"] = f"{type(ex).__name__}: {str(ex)[:120]}"
    _STORED["at"] = now
    return _STORED["value"]


ADDED_MAX_S_DEFAULT = 15.0  # the cap
CLOCK = time.monotonic       # tests: a fake clock
_DEADLINE = {"at": None}     # this work's end of time for the added sources (the host assesses one work at a time; consult() resets it)
_FOUND = {}                  # (source id, ref) -> the item a search found: the record is read after the match through another instance (source_for)
_FOUND_MAX = 2000


class TimeLimit(SourceUnavailable):
    """The time the added sources share on one work ran out: this source was not asked (or its page not read). Never a deferral."""


def added_sources_max_s() -> float:
    """TRACE_ADDED_SOURCES_MAX_S - an app setting on the agents' host, default 15: the seconds ALL the sources added on the Sources page
    share on one work (searches and page reads together; an uploaded list costs none). Held to 1-120 s; a value that is not a number
    gives the default. The built-in national catalogue is never counted or cut."""
    try:
        v = float(os.environ.get("TRACE_ADDED_SOURCES_MAX_S", "").strip() or ADDED_MAX_S_DEFAULT)
    except ValueError:
        return ADDED_MAX_S_DEFAULT
    return min(max(v, 1.0), 120.0) if v == v else ADDED_MAX_S_DEFAULT


def time_left():
    """Seconds left for the added sources on this work; None before the first one is asked."""
    return None if _DEADLINE["at"] is None else _DEADLINE["at"] - CLOCK()


# BEGIN 52b: each source's time, its limit, and the search's budget ----
SOURCE_TIMEOUT_DEFAULT_S = 15.0    # TRACE_SOURCE_TIMEOUT_S: one source on one work - its search (every route, pass and quick retry) and its record read
SEARCH_BUDGET_DEFAULT_S = 20.0     # TRACE_SEARCH_BUDGET_S: every source together on one work, with the model off (trace_v0.assess)
MIN_REQUEST_S = 0.5                # no request starts with less time than this left
_LIMIT = {"source_at": None, "budget_at": None, "limit_s": None, "which": None, "hit": False}
_LAST = {"consulted": []}          # the search log of the last consult(): a record read adds its time to its source's line


class SourceTimeLimit(SourceUnavailable):
    """A source ran out of its time on this work (TRACE_SOURCE_TIMEOUT_S, or the search's TRACE_SEARCH_BUDGET_S): not consulted
    this time, with its time - never 'not found'. consult() writes the national catalogue as 'unavailable' (the research is retried
    later, as when it does not answer) and an added source as 'skipped' (as when the added sources' time is up)."""


def _limit_seconds(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        v = float(raw) if raw else default
    except ValueError:
        return default
    return min(max(v, 1.0), 120.0) if v == v else default


def search_limits() -> tuple:
    """(each, budget): TRACE_SOURCE_TIMEOUT_S (default 15 s) and TRACE_SEARCH_BUDGET_S (default 20 s), read at each call - a host
    setting takes effect without a new image. Not a number: the default; held to 1-120 s."""
    return _limit_seconds("TRACE_SOURCE_TIMEOUT_S", SOURCE_TIMEOUT_DEFAULT_S), _limit_seconds("TRACE_SEARCH_BUDGET_S", SEARCH_BUDGET_DEFAULT_S)


def begin_search() -> None:
    """trace_v0.assess: the model-off search of one work starts - every source together keeps to TRACE_SEARCH_BUDGET_S."""
    _LIMIT["budget_at"] = CLOCK() + search_limits()[1]


def end_search() -> None:
    _LIMIT.update(budget_at=None, source_at=None, hit=False)


def open_window(name: str, spent: float = 0.0) -> None:
    """One source's time on this work: TRACE_SOURCE_TIMEOUT_S less what it has already spent, within the search's budget."""
    each, budget = search_limits()
    at, which, limit = CLOCK() + max(0.0, each - spent), "source", each
    if _LIMIT["budget_at"] is not None and _LIMIT["budget_at"] < at:
        at, which, limit = _LIMIT["budget_at"], "search", budget
    _LIMIT.update(source_at=at, limit_s=limit, which=which, hit=False)


def close_window(entry: dict | None, t0: float, add: float = 0.0) -> None:
    if entry is not None:
        entry["s"] = round(add + CLOCK() - t0, 2)
    _LIMIT.update(source_at=None, hit=False)


def window_left():
    """Seconds left in the open source window; None outside one (a probe, a test without a window: nothing is limited)."""
    return None if _LIMIT["source_at"] is None else _LIMIT["source_at"] - CLOCK()


def window_spent() -> bool:
    left = window_left()
    return left is not None and left < MIN_REQUEST_S


def window_note() -> str:
    lim = _LIMIT["limit_s"]
    return (f"time limit: {lim:g} s for the whole search with the model off (TRACE_SEARCH_BUDGET_S)" if _LIMIT["which"] == "search"
            else f"time limit: {lim:g} s for one source on one work (TRACE_SOURCE_TIMEOUT_S)")


def window_timeout(name: str, timeout_s: float) -> float:
    """The wait for one request: the source's own, never past the window. With the window spent, no request: SourceTimeLimit."""
    left = window_left()
    if left is None:
        return timeout_s
    if left < MIN_REQUEST_S:
        _LIMIT["hit"] = True
        raise SourceTimeLimit(f"{name}: {window_note()}")
    return max(MIN_REQUEST_S, min(timeout_s, left))


def _timed_out(name: str, stored: bool, attempts: int, tag: dict, err: str = "") -> dict:
    return {"source": name, "status": "skipped" if stored else "unavailable", "at": now_iso(), "n": 0, "attempts": attempts,
            "error": window_note() + (f" ({err[:80]})" if err else ""), "timed_out": True, "limit_s": _LIMIT["limit_s"], **tag}


def timed_read(cand: dict, src=None):
    """52b: one record read for Trace within its source's time left on this work (TRACE_SOURCE_TIMEOUT_S less its search, within the
    search's budget). Its time is added to the source's line of the last search log (`read_s`; `s` is then search + read)."""
    src = src or source_for(cand.get("source"))
    entry = next((c for c in reversed(_LAST["consulted"]) if c.get("source") == src.name), None)
    spent = float((entry or {}).get("s") or 0.0)
    t0 = CLOCK(); open_window(src.name, spent)
    try:
        return src.fetch(cand["ref"])
    except SourceUnavailable as ex:
        if _LIMIT["hit"] and not isinstance(ex, (SourceTimeLimit, TimeLimit)):
            raise SourceTimeLimit(f"{src.name}: {window_note()}") from ex
        raise
    finally:
        took, hit, note, lim = CLOCK() - t0, _LIMIT["hit"], window_note(), _LIMIT["limit_s"]
        _LIMIT.update(source_at=None, hit=False)
        if entry is not None:
            entry["read_s"] = round(took, 2); entry["s"] = round(spent + took, 2)
            if hit:
                entry.update(read_timed_out=True, limit_s=lim, read_error=note)
# ---- END 52b ----


def _remember(source_id: str, item: dict):
    if len(_FOUND) >= _FOUND_MAX:
        _FOUND.pop(next(iter(_FOUND)))
    _FOUND[(source_id, item["ref"])] = item


def _time_note(max_s: float) -> str:
    return f"time limit: the added sources share {max_s:g} s on one work (TRACE_ADDED_SOURCES_MAX_S)"


def gateway_fetch_on() -> bool:
    return bool(os.environ.get("APIM_GATEWAY_URL")) and os.environ.get("SOURCES_FETCH_VIA_GATEWAY", "").strip().lower() in ("1", "true", "yes")


class GatewayFetcher(SK.Fetcher):
    """The gateway's ONE generic fetch operation: GET {gateway}/sources/fetch/?source=<id>&url=<the address>, with the gateway key. The
    gateway checks the address against the allowed-sites list (data, served by the Workbench) and keeps one request a second per site;
    the same list is checked here first, so a refusal costs no call."""

    def __init__(self, source_id: str, allowed, transport=None, **kw):
        super().__init__(allowed=allowed, transport=transport, resolve=lambda host: ["0.0.0.0"], **kw)
        self.source_id = source_id

    def get(self, url: str):
        u = urllib.parse.urlsplit(str(url or ""))
        host = (u.hostname or "").lower()
        if u.scheme != "https":
            raise SK.FetchRefused("https")
        if self.allowed is not None and host not in self.allowed:
            raise SK.FetchRefused("not_allowed")
        gw = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/")
        call = f"{gw}/sources/fetch/?" + urllib.parse.urlencode({"source": self.source_id, "url": url})
        headers = {"User-Agent": SK.USER_AGENT, "Accept": "text/html,application/json;q=0.9,*/*;q=0.5"}
        key = os.environ.get("APIM_SUBSCRIPTION_KEY", "")
        if key:
            headers["api-key"] = key
        self.requests.append(call)
        if self.transport:
            status, rh, body = self.transport(call, headers, self.timeout_s)
        else:
            req = urllib.request.Request(call, headers=headers, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                    status, rh, body = r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(self.max_bytes + 1)
            except urllib.error.HTTPError as ex:
                status, rh, body = ex.code, {}, b""
            except (urllib.error.URLError, TimeoutError, OSError) as ex:
                raise SK.FetchFailed(f"gateway: {type(ex).__name__}")
        rh = {str(k).lower(): v for k, v in (rh or {}).items()}
        if status == 403:
            raise SK.FetchRefused("not_allowed")         # the gateway's allowed-sites check
        if status == 404:
            return b"", rh.get("content-type", "")
        if status == 413 or len(body or b"") > self.max_bytes:
            raise SK.FetchRefused("too_large")
        if status >= 400:
            raise SK.FetchFailed(f"HTTP {status}")
        return body or b"", rh.get("content-type", "")


class StoredSource(ExternalSource):
    """A source added on the Sources page: a website's search link or an uploaded list, from its stored definition (source_kinds). Its
    candidates and citations take the shape Joconde's do; its citations carry trial=True while it is on trial, so every finding from it
    says "from a source on trial"."""
    fetch_transport = None   # tests: (url, headers, timeout) -> (status, headers, body)
    resolve = None           # tests: host -> [addresses]

    def __init__(self, d: dict, allowed=None):
        self.d = dict(d)
        self.name = self.d["id"]
        nm = self.d.get("name") or self.name
        self.label = {"fr": nm, "en": nm}
        self.trial = self.d.get("status") != "trusted"
        self.licence = self.d.get("holds") or ""
        self.public_base = self.d.get("link") or ""
        self.allowed = list(allowed) if allowed is not None else ([self.d["site"]] if self.d.get("site") else [])
        self._items = {}

    @property
    def enabled(self):
        return self.d.get("status") in SK.ACTIVE

    def fetcher(self):
        left = time_left()                                  # the cap: no request once the added sources' time on this work is up,
        if left is not None and left <= 0:                  # and none waits longer than the time left (or 10 s)
            raise TimeLimit(f"{self.name}: {_time_note(added_sources_max_s())}")
        t = SK.TIMEOUT_S if left is None else max(0.5, min(SK.TIMEOUT_S, left))
        t = window_timeout(self.name, t)                    # 52b: and never past this source's own time on this work
        if gateway_fetch_on():
            return GatewayFetcher(self.name, self.allowed, transport=self.fetch_transport, timeout_s=t)
        return SK.Fetcher(allowed=self.allowed, transport=self.fetch_transport, resolve=self.resolve, timeout_s=t)

    def search(self, query, limit=10, title=None):
        q = SK.query_title(title or query, self.d.get("language"))
        if not q:
            return []
        try:
            items = SK.search(self.d, q, None if self.d.get("kind") == "list" else self.fetcher(), limit)
        except SK.FetchRefused as ex:
            raise SourceUnavailable(f"{self.name}: refused ({ex})") from ex
        except SK.FetchFailed as ex:
            raise SourceUnavailable(f"{self.name}: {str(ex)[:100]}") from ex
        out = []
        for it in items:
            self._items[it["ref"]] = it
            _remember(self.name, it)                        # Trace reads the record through a new instance (source_for)
            out.append(Candidate(ref=it["ref"], title=it["title"], author=it.get("maker", ""), date=it.get("date", ""), holder=self.d.get("name", ""),
                                 city="", domain="", score=similarity(q, it["title"]), source=self.name, url=it.get("url", ""),
                                 why=[w for w in q.split() if w.lower() in it["title"].lower()], route=self.d.get("kind"), trial=self.trial))
        self.last_query = q
        return sorted(out, key=lambda c: -c["score"])

    def fetch(self, ref):
        it = self._items.get(ref) or _FOUND.get((self.name, ref))   # found by this instance, or by the search before the match
        if it is None and self.d.get("kind") == "list":
            it = next((SK.list_item(self.d, i, row) for i, row in enumerate(self.d.get("rows") or []) if f"row-{i + 1}" == ref), None)
        if it is None:
            return None
        needs_page = self.d.get("kind") == "search_link" and not it.get("owners") and it.get("url")   # only a page still to read costs time
        rec = SK.record(self.d, it, self.fetcher() if needs_page else None)
        return {"ref": rec["ref"], "title": rec["title"], "author": rec["author"], "date": rec["date"], "history": rec["history"],
                "former_owners": "", "acquisition": "", "holder": self.d.get("name", ""), "url": rec["url"], "updated": "", "source": self.name}

    def cite(self, record):
        return Citation(source=self.name, ref=record.get("ref", ""), url=record.get("url") or "", holder=self.d.get("name", ""),
                        licence=(self.d.get("holds") or "")[:200], label=self.d.get("name", ""), trial=self.trial, kind=self.d.get("kind"),
                        retrieved_at=now_iso())


def source_for(name):
    """The source an earlier search named (a candidate's 'source'): a built-in, else a stored source (on trial or trusted)."""
    if name in SOURCES:
        return SOURCES[name]()
    stored = stored_sources()
    s = stored.get(name)
    if s and s.get("status") in SK.ACTIVE:
        return StoredSource(SK.as_definition(s), SK.allowed_sites(stored))
    return JocondeSource()


def matches(title: str, author: str | None, candidates: list, threshold: float = 0.72) -> list:
    """Every candidate a cataloguer would accept as 'the same object in the national catalogue': the title close enough (similarity
    on the words) and, when a maker is known on both sides, the surname present. Best first."""
    out = []
    for c in candidates or []:
        score = similarity(title or "", c.get("title") or "")
        if author and c.get("author"):
            words = [w for w in re.split(r"[\s,()]+", author) if len(w) > 2]
            if words and not any(w.lower() in str(c.get("author")).lower() for w in words):
                continue
        if score >= threshold:
            out.append(dict(c, score=round(score, 3)))
    out.sort(key=lambda c: -c["score"])
    return out


def _years(s) -> set:
    return set(re.findall(r"\b1[0-9]{3}\b|\b20[0-9]{2}\b", str(s or "")))


def _numbers(s) -> set:
    return {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", str(s or ""))}


def discriminate(record: dict, found: list) -> list:
    """Several records of the same title by the same maker (painting · sketch · replica · copy · reduction): what the museum's
    own record already says - its date, its dimensions - narrows them the way a cataloguer would. Returns the candidates that
    agree with every figure the museum gave (all of them when the museum gave none)."""
    if len(found) < 2 or not record: return found
    keep = list(found)
    ys = _years(record.get("date"))
    if ys:
        agree = [c for c in keep if _years(c.get("date")) & ys]
        if agree: keep = agree
    nums = {n for n in _numbers(record.get("dimensions")) if float(n) >= 1}
    if nums:
        agree = [c for c in keep if nums <= _numbers(c.get("dimensions"))]
        if agree: keep = agree
    return keep


def best_match(title: str, author: str | None, candidates: list, threshold: float = 0.72, record: dict | None = None) -> dict | None:
    """The ONE candidate that is 'the same object' - None when nothing qualifies AND when several do: a national catalogue holds
    the painting, its sketch, its replicas and its reductions under one title and one maker (6 Oct 2026: the Louvre's sketch of
    the Radeau, 65 x 83 cm, was proposed at 100 % for the painting). The museum's own date or dimensions, when it has them,
    narrow the field (discriminate); otherwise the caller shows the candidates and a person says which - a guess is never made.
    Folio v0.5 / Trace v0 share this rule so both agents agree on what 'found' means."""
    found = discriminate(record or {}, matches(title, author, candidates, threshold))
    return found[0] if len(found) == 1 else None
def enabled_sources():
    """The built-ins TRACE_SOURCES switches on, then (unit 14) the sources added on the Sources page that are on trial or trusted."""
    out = [cls() for cls in SOURCES.values() if cls().enabled]
    stored = stored_sources()
    allowed = SK.allowed_sites(stored)
    return out + [StoredSource(d, allowed) for d in SK.active(stored)]


def consult(query, sources=None, retries=QUICK_RETRIES_S, sleep=time.sleep, limit=10, title=None):
    """Run every enabled source for one query. Returns {candidates: [...], consulted: [{source, status, at, n, attempts, error}]}.
    Status ok | unavailable | not_connected. The caller (Trace in the host) turns 'unavailable' into a ProvenanceDeferred (§2b)."""
    sources = sources if sources is not None else enabled_sources()
    found, consulted = [], []
    _DEADLINE["at"] = None                                   # a new work: the added sources' shared time starts with the first one asked
    max_s = added_sources_max_s()
    for src in sources:
        attempts, err = 0, ""
        stored = isinstance(src, StoredSource)
        tag = {"label": src.d.get("name"), "trial": src.trial, "stored": True, "kind": src.d.get("kind")} if stored else {}
        tries = () if stored else retries                    # a stored source never holds the research up: no quick retries
        t_src = CLOCK(); open_window(src.name)               # 52b: this source's time on this work (TRACE_SOURCE_TIMEOUT_S), within the search's budget
        is_list = stored and src.d.get("kind") == "list"
        if stored and _DEADLINE["at"] is None:
            _DEADLINE["at"] = CLOCK() + max_s
        if stored and not is_list and time_left() <= 0:     # the cap; an uploaded list costs no time and is never cut
            consulted.append({"source": src.name, "status": "skipped", "at": now_iso(), "n": 0, "attempts": 0, "error": _time_note(max_s), **tag})
            close_window(consulted[-1], t_src); continue
        if not is_list and window_spent():                   # 52b: the search's budget was spent before this source was asked
            consulted.append(_timed_out(src.name, stored, 0, tag)); close_window(consulted[-1], t_src); continue
        while True:
            attempts += 1
            try:
                cands = (src.search(query, limit=limit, title=title) if isinstance(src, (JocondeSource, StoredSource)) else src.search(query))[:limit]
                if _LIMIT["hit"] and not is_list:            # 52b: a pass of the search ran out of time - never a partial answer read as complete
                    raise SourceTimeLimit(f"{src.name}: {window_note()}")
                found += cands; consulted.append({"source": src.name, "status": "ok", "at": now_iso(), "n": len(cands), "attempts": attempts, **tag})
                break
            except TimeLimit:
                consulted.append({"source": src.name, "status": "skipped", "at": now_iso(), "n": 0, "attempts": attempts, "error": _time_note(max_s), **tag}); break
            except NotConnected as ex:
                consulted.append({"source": src.name, "status": "not_connected", "at": now_iso(), "n": 0, "attempts": attempts, "error": str(ex), **tag}); break
            except SourceUnavailable as ex:
                err = str(ex)
                if isinstance(ex, SourceTimeLimit) or _LIMIT["hit"]:     # 52b: its time ran out - not consulted, with its time
                    consulted.append(_timed_out(src.name, stored, attempts, tag, "" if isinstance(ex, SourceTimeLimit) else err)); break
                if attempts > len(tries):
                    consulted.append({"source": src.name, "status": "unavailable", "at": now_iso(), "n": 0, "attempts": attempts, "error": err, **tag}); break
                left = window_left()
                if left is not None and left - tries[attempts - 1] < MIN_REQUEST_S:   # 52b: no quick retry past the source's time
                    consulted.append(_timed_out(src.name, stored, attempts, tag, err)); break
                sleep(tries[attempts - 1])
        close_window(consulted[-1], t_src)                   # 52b: the source's time on this work, in its line of the search log
    found.sort(key=lambda c: -c.get("score", 0))
    _LAST["consulted"] = consulted
    return {"query": query, "candidates": found, "consulted": consulted}


def probe(q="Lion au serpent Barye", title="Lion au serpent"):
    """Dev box: what each search route answers (status, content type, first characters) - run when the search says
    'unavailable' or finds nothing it should. Paste the lines; every route is one line."""
    j = JocondeSource()
    try:
        prof = j._request(j.tabular_profile) or {}
        header = ((prof.get("profile") or {}).get("header") or [])
        print(f"{'extract header':<18} {len(header)} columns: {', '.join(header)}")
    except SourceUnavailable as ex:
        print(f"{'extract header':<18} FAIL   {str(ex)[:160]}")
    for route in j.SEARCH_ROUTES:
        url, params, method, body, ctype = j._plan(route, q, title, 3)
        status, ctype_in, text = j._raw(url, params, method, body, ctype)
        shown = " ".join((text or "").split())[:150]
        try:
            rows = j._rows(json.loads(text)); kind = f"{len(rows)} rows"
        except ValueError:
            rows, kind = [], "not JSON"
        print(f"{route:<18} {method} {status} {kind:<9} {str(ctype_in).split(';')[0]:<24} {shown}")
        if rows: print(f"{'':<18} first: {json.dumps(rows[0], ensure_ascii=False)[:200]}")
    ref = next(iter(JocondeSource._seen), None) or "000SC011019"
    status, ctype_in, text = j._raw(j.notice_api.format(ref=ref))
    print(f"{'notice api (POP)':<18} GET {status} {str(ctype_in).split(';')[0]:<24} {' '.join((text or '').split())[:120]}")
    try:
        rec = j.fetch(ref)
        print(f"{'record ' + ref:<18} {'ok via ' + str(j.last_route) if rec else 'none'}   title: {((rec or {}).get('title') or '')[:40]} · dimensions: {((rec or {}).get('dimensions') or '-')[:40]} · technique: {((rec or {}).get('technique') or '-')[:40]} · updated: {(rec or {}).get('updated') or '-'}")
    except Exception as ex:
        print(f"{'record ' + ref:<18} FAIL   {type(ex).__name__}: {str(ex)[:160]}")


if __name__ == "__main__":                                   # python trace_sources.py "Le Radeau de la Méduse"   (dev box): one consult
    import sys                                               # python trace_sources.py --probe                    : every route's raw answer
    if "--probe" in sys.argv:
        probe(); sys.exit(0)
    words = [a for a in sys.argv[1:] if not a.startswith("--")]
    q = " ".join(words) or "Lion au serpent Barye"
    title = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--title=")), None) or (q if words else "Lion au serpent")
    res = consult(q, retries=(2,), title=title)
    for c in res["consulted"]: print(f"{c['source']:<14} {c['status']:<13} attempts {c['attempts']}  {c.get('error', '')[:300]}")
    for c in res["candidates"][:5]: print(f"  {c['score']:.2f}  {c['ref']:<14} {c['title'][:50]:<50} {c['author'][:30]:<30} {c['holder'][:30]}  via {c.get('route')}")
