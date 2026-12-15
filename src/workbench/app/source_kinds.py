"""source_kinds.py - research sources a curator adds from the Workbench, without code (unit 14, 16 Oct 2026; Alex: "UI-driven and as
easy as possible").

ONE file, two readers. The Workbench's Sources page (v5.37) adds, tests and switches sources with it; Trace reads the same definitions
through src/agents/trace_sources.py, which imports this file (the agent host's image carries a copy - src/agents/Dockerfile). Standard
library only, so neither image needs anything new.

Two kinds, in plain words on the page:
  search_link  "a website's search link": https://…{query}… - the page of results is read for its result links and their text (HTML),
               or for its items (a JSON answer, e.g. a museum's open collection API). Every word read is DATA, never an instruction: it is
               cleaned, cut short and only ever compared with a title; nothing read is handed to a model as something to do.
  list         "a list you upload" (CSV or Excel): the rows are kept with the source; the columns for title, maker, date, owners or
               provenance, and link are chosen once.

Life of a source (every step is one event in the event store's `sources` container, so it is audited and shown on the page):
  SourceTested    a sample search ran (the definition as tested, what came back). A source can be saved only after a test that RAN.
  SourceAdded     saved: the source is ON TRIAL - Trace uses it and its findings say "from a source on trial".
  SourceTrusted   the head of collections trusts it (or switches it back on as trusted).
  SourceDisabled  the head of collections switches it off - Trace stops using it at once.

Safe by design: https only, port 443, a public address (never this network's own), no user name or key in the link, a time limit, a size
limit, at most one request a second per site, no redirect to another site. A source that needs a login still needs a developer - the page
says so. The website's address joins the ALLOWED-SITES list, kept as data (allowed_sites()): the gateway's one generic fetch operation
enforces it (infra/add-source-facade.ps1 v1.2) and, where there is no gateway (the dev box), Trace checks the same list in code.
"""
from __future__ import annotations
import csv, datetime, difflib, html, io, ipaddress, json, re, socket, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request, zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

VERSION = "source-kinds-v1-2026-10-16"
KINDS = ("search_link", "list")
STATUSES = ("draft", "trial", "trusted", "off")          # draft = tested, never saved (not used, not listed as a source)
ACTIVE = ("trial", "trusted")                             # what Trace consults
EVENTS = ("SourceTested", "SourceAdded", "SourceTrusted", "SourceDisabled")
STREAM_PREFIX = "SRC-"                                    # a source's stream id in the `sources` container: SRC-<name's slug>
LANGS = ("fr", "en", "de", "it", "es", "nl", "other")
FIELDS = ("title", "maker", "date", "owners", "link")     # the list's columns, in the form's order
ADD_ROLES = {"Curator", "HeadOfCollections"}              # the brief: curators and the head of collections add sources
TRUST_ROLES = {"HeadOfCollections"}                       # only the head of collections trusts a source or switches it off
TIMEOUT_S = 10
MAX_BYTES = 2_000_000                                     # a results page or record larger than this is not read
MIN_INTERVAL_S = 1.0                                      # at most one request a second per site
MAX_ROWS = 5000                                           # an uploaded list: rows kept with the source
MAX_LIST_BYTES = 1_500_000                                # ... and their size in the event (the store's item limit is 2 MB)
MAX_RESULTS = 20
MAX_TEXT = 300                                            # a result's text, cut here
MAX_PASSAGE = 1500                                        # a provenance passage read from a record page
USER_AGENT = "MNAR-Trace/0.2 (provenance research assistant; Musee National des Arts Reunis demonstration)"
KEY_WORDS = re.compile(r"(?:^|[?&;])(?:api[_-]?key|apikey|key|token|access[_-]?token|secret|password|passwd|pwd|sig|signature|auth|wskey)=", re.I)


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fold(text) -> str:
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def clean_text(value, n: int = MAX_TEXT) -> str:
    """Words read from a source are DATA: control characters out, white space collapsed, markup out, cut at n characters."""
    t = html.unescape(str(value or ""))
    t = re.sub(r"<[^>]{0,200}>", " ", t)
    t = "".join(ch if (ch.isprintable() or ch in " \t") else " " for ch in t)
    t = " ".join(t.split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def similarity(a, b) -> float:
    """The words of two titles, compared as Trace compares them (trace_sources.similarity reads the same folded words)."""
    fa, fb = _fold(a), _fold(b)
    if not fa or not fb:
        return 0.0
    return round(difflib.SequenceMatcher(None, fa, fb).ratio(), 3)


def slug(name) -> str:
    s = _fold(name).replace(" ", "-")
    return (s[:40].strip("-") or "source")


def new_source_id(name, existing=()) -> str:
    base = STREAM_PREFIX + slug(name)
    if base not in existing:
        return base
    n = 2
    while f"{base}-{n}" in existing:
        n += 1
    return f"{base}-{n}"


# ----------------------------------------------------------------------------- the form: what may be saved
def host_of(url) -> str:
    try:
        return (urllib.parse.urlsplit(str(url or "").strip()).hostname or "").lower()
    except ValueError:
        return ""


def check_search_link(link) -> list[str]:
    """The reasons a search link cannot be used - [] when it can. Codes the page words in French and English (i18n 'src.err.*')."""
    link = str(link or "").strip()
    errs = []
    try:
        u = urllib.parse.urlsplit(link)
    except ValueError:
        return ["link.invalid"]
    if u.scheme.lower() != "https":
        errs.append("link.https")
    if "{query}" not in link:
        errs.append("link.query")
    host = (u.hostname or "").lower()
    if not host or "." not in host:
        errs.append("link.host")
    else:
        try:
            ipaddress.ip_address(host)
            errs.append("link.ip")                     # a name, never a bare address: the allowed-sites list holds names
        except ValueError:
            pass
    try:
        if u.port not in (None, 443):
            errs.append("link.port")
    except ValueError:
        errs.append("link.port")
    if u.username or u.password or KEY_WORDS.search("?" + (u.query or "")):
        errs.append("link.credentials")                # no passwords or keys in the form: such a source still needs a developer
    return errs


def search_url(link, query) -> str:
    """The search link with the words where {query} stands (encoded for a URL)."""
    return str(link).replace("{query}", urllib.parse.quote(str(query or "").strip(), safe=""))


def guess_columns(header) -> dict:
    """The list's columns by their usual names (French or English) - the person can change every choice."""
    names = {
        "title": ("title", "titre", "intitule", "denomination", "objet", "object", "work", "oeuvre"),
        "maker": ("maker", "artist", "artiste", "author", "auteur", "creator", "createur", "attribution"),
        "date": ("date", "datation", "dates", "year", "annee", "millesime"),
        "owners": ("provenance", "owners", "former owners", "historique", "history", "ancienne appartenance", "proprietaires", "ownership"),
        "link": ("link", "url", "lien", "uri", "notice", "record"),
    }
    out = {}
    folded = [(_fold(h), h) for h in header or [] if str(h or "").strip()]
    for field, words in names.items():
        for w in words:
            hit = next((h for f, h in folded if f == w), None) or next((h for f, h in folded if f.startswith(w) or w in f.split()), None)
            if hit and hit not in out.values():
                out[field] = hit
                break
    return out


def check_definition(d: dict) -> list[str]:
    errs = []
    if not str(d.get("name") or "").strip():
        errs.append("name")
    if not str(d.get("holds") or "").strip():
        errs.append("holds")
    if d.get("kind") not in KINDS:
        errs.append("kind")
        return errs
    if d["kind"] == "search_link":
        errs += check_search_link(d.get("link"))
        if not d.get("terms_ack"):
            errs.append("terms")                       # the website allows automated searches (its terms of use): ticked by the person
        if d.get("language") not in LANGS:
            errs.append("language")
    else:
        cols = d.get("columns") or {}
        if not cols.get("title"):
            errs.append("columns.title")
        if not d.get("rows"):
            errs.append("rows")
    return errs


def definition_from(form: dict, kind: str, header=None, rows=None) -> dict:
    """The definition a form describes (nothing checked here - check_definition does that)."""
    name = clean_text(form.get("name"), 80)
    holds = clean_text(form.get("holds"), 200)
    d = {"name": name, "holds": holds, "kind": kind, "version": VERSION}
    if kind == "search_link":
        link = str(form.get("link") or "").strip()
        d.update({"link": link, "site": host_of(link), "language": (form.get("language") or "fr"),
                  "terms_ack": str(form.get("terms_ack") or "").lower() in ("1", "on", "yes", "true")})
    else:
        header = list(header or [])
        cols = {f: form.get("col_" + f) for f in FIELDS if form.get("col_" + f) in header}
        d.update({"columns": cols, "header": header, "rows": rows or [], "file": clean_text(form.get("file_name"), 120)})
    return d


# ----------------------------------------------------------------------------- an uploaded list (CSV or Excel)
def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _xlsx_rows(data: bytes) -> list[list[str]]:
    """The first sheet of an .xlsx, read with the standard library (shared strings, inline strings, numbers)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
        sheet = next((n for n in ("xl/worksheets/sheet1.xml",) if n in names), None) or \
            next((n for n in sorted(names) if n.startswith("xl/worksheets/") and n.endswith(".xml")), None)
        if not sheet:
            return []
        root = ET.fromstring(z.read(sheet))
    rows = []
    for r in root.iter("{%s}row" % ns["m"]):
        cells = {}
        for c in r.findall("m:c", ns):
            ref = c.get("r") or ""
            col = 0
            for ch in re.match(r"[A-Z]*", ref).group(0):
                col = col * 26 + (ord(ch) - 64)
            col = (col - 1) if col else len(cells)
            t, v = c.get("t"), c.find("m:v", ns)
            if t == "s" and v is not None:
                val = shared[int(v.text)] if v.text and v.text.isdigit() and int(v.text) < len(shared) else ""
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter("{%s}t" % ns["m"]))
            else:
                val = v.text if v is not None and v.text is not None else ""
                if re.fullmatch(r"-?\d+\.0", val or ""):
                    val = val[:-2]
            cells[col] = val
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return rows


def parse_upload(filename: str, data: bytes) -> tuple[list[str], list[dict], str | None]:
    """(header, rows as dicts, error code or None). CSV (comma, semicolon or tab; UTF-8 or Windows) or Excel .xlsx. Old .xls: refused."""
    name = str(filename or "").lower()
    if not data:
        return [], [], "file.empty"
    try:
        if name.endswith(".xlsx"):
            table = _xlsx_rows(data)
        elif name.endswith(".csv") or name.endswith(".txt"):
            text = _decode(data)
            first = text.split("\n", 1)[0]
            delim = max((";", "\t", ","), key=lambda c: first.count(c))     # the header line's own separator (a comma inside a value never decides)
            table = list(csv.reader(io.StringIO(text), delimiter=delim if first.count(delim) else ","))
        else:
            return [], [], "file.kind"
    except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError):
        return [], [], "file.unreadable"
    table = [[clean_text(c, 2000) for c in r] for r in table if any(str(c).strip() for c in r)]
    if not table:
        return [], [], "file.empty"
    header = [h or f"column {i + 1}" for i, h in enumerate(table[0])]
    rows = [{header[i]: (r[i] if i < len(r) else "") for i in range(len(header))} for r in table[1:]]
    if len(rows) > MAX_ROWS:
        return header, [], "file.rows"
    if len(json.dumps(rows, ensure_ascii=False).encode("utf-8")) > MAX_LIST_BYTES:
        return header, [], "file.size"
    return header, rows, None


def list_item(d: dict, i: int, row: dict) -> dict:
    cols = d.get("columns") or {}
    g = lambda f: clean_text(row.get(cols.get(f)) if cols.get(f) else "", MAX_PASSAGE if f == "owners" else MAX_TEXT)
    link = g("link")
    return {"ref": f"row-{i + 1}", "title": g("title"), "maker": g("maker"), "date": g("date"), "owners": g("owners"),
            "url": link if link.lower().startswith("https://") else ""}


def search_list(d: dict, query: str, limit: int = 10) -> list[dict]:
    """The uploaded rows whose title is close to the words asked (the same comparison Trace's matching makes later)."""
    out = []
    for i, row in enumerate(d.get("rows") or []):
        it = list_item(d, i, row)
        if not it["title"]:
            continue
        s = similarity(query, it["title"])
        fq, ft = _fold(query), _fold(it["title"])
        if s >= 0.5 or (fq and fq in ft) or (ft and ft in fq):
            out.append(dict(it, score=s))
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


# ----------------------------------------------------------------------------- a results page (untrusted) -> items
class _Links(HTMLParser):
    """Result links and their text. Script, style, head, nav, header, footer and forms are skipped: their words are not results."""
    SKIP = {"script", "style", "head", "nav", "header", "footer", "form", "noscript", "svg", "template", "iframe"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self._a, self._skip, self.title = [], None, 0, ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        if tag == "title":
            self._in_title = True
        if tag == "a" and not self._skip:
            href = dict(attrs).get("href") or ""
            self._a = {"href": href, "text": []}

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in_title = False
        if tag == "a" and self._a is not None:
            self.links.append(self._a)
            self._a = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._a is not None and not self._skip:
            self._a["text"].append(data)


TITLE_KEYS = ("title", "titre", "name", "label", "intitule", "denomination")
MAKER_KEYS = ("artist_display", "artist_title", "artist", "artiste", "author", "auteur", "creator", "maker", "attribution")
DATE_KEYS = ("date_display", "date", "datation", "dates", "year", "millesime_de_creation")
OWNER_KEYS = ("provenance_text", "provenance", "history", "historique", "ownership", "former_owners", "ancienne_appartenance")
LINK_KEYS = ("url", "link", "href", "uri", "web_url", "permalink", "api_link", "@id")
REF_KEYS = ("id", "ref", "reference", "identifier", "object_number", "main_reference_number")


def _pickj(obj: dict, keys) -> str:
    low = {str(k).lower(): v for k, v in obj.items()}
    for k in keys:
        v = low.get(k)
        if isinstance(v, (str, int, float)) and str(v).strip():
            return str(v)
        if isinstance(v, list) and v and all(isinstance(x, (str, int, float)) for x in v):
            return " ; ".join(str(x) for x in v)
        if isinstance(v, dict):
            for sub in ("fr", "en", "value", "@value", "label"):
                if isinstance(v.get(sub), str) and v[sub].strip():
                    return v[sub]
    return ""


def _json_items(data) -> list[dict]:
    """The list of records in a JSON answer: the first list of objects with a title-like field, searched breadth first."""
    queue = [data]
    while queue:
        cur = queue.pop(0)
        if isinstance(cur, list) and cur and all(isinstance(x, dict) for x in cur[:5]) and any(_pickj(x, TITLE_KEYS) for x in cur[:5]):
            return cur
        if isinstance(cur, dict):
            queue.extend(v for v in cur.values() if isinstance(v, (dict, list)))
        elif isinstance(cur, list):
            queue.extend(v for v in cur if isinstance(v, (dict, list)))
    return []


def parse_results(body, content_type: str, page_url: str, query: str, limit: int = MAX_RESULTS) -> list[dict]:
    """What a results page holds, as data: [{ref, title, maker, date, owners, url, score}]. A JSON answer gives its records; an HTML page
    gives its result links (same site, https, with real words - navigation and anchors left out), in the source's own order. Nothing here is ever followed as an
    instruction: the words are only cleaned, cut and compared with the title asked."""
    text = body.decode("utf-8", "replace") if isinstance(body, (bytes, bytearray)) else str(body or "")
    site = host_of(page_url)
    items = []
    looks_json = "json" in (content_type or "").lower() or text.lstrip()[:1] in ("{", "[")
    if looks_json:
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        for rec in _json_items(data) if data is not None else []:
            title = clean_text(_pickj(rec, TITLE_KEYS))
            if not title:
                continue
            link = _pickj(rec, LINK_KEYS)
            ref = _pickj(rec, REF_KEYS) or link
            items.append({"ref": clean_text(ref, 200), "title": title, "maker": clean_text(_pickj(rec, MAKER_KEYS)),
                          "date": clean_text(_pickj(rec, DATE_KEYS), 80), "owners": clean_text(_pickj(rec, OWNER_KEYS), MAX_PASSAGE),
                          "url": link if str(link).lower().startswith("https://") else ""})
        if data is not None:
            for it in items:
                it["score"] = similarity(query, it["title"])
            return items[:limit]                        # the source's own order (its ranking); Trace ranks by title itself
    p = _Links()
    try:
        p.feed(text[:MAX_BYTES])
    except Exception:                                   # a broken page gives what was read before the break
        pass
    seen = set()
    for a in p.links:
        href = urllib.parse.urljoin(page_url, a["href"].strip())
        words = clean_text(" ".join(a["text"]))
        u = urllib.parse.urlsplit(href)
        if u.scheme != "https" or (u.hostname or "").lower() != site or not u.path or u.path == "/" or len(words) < 4:
            continue
        key = urllib.parse.urlunsplit((u.scheme, u.netloc, u.path, u.query, ""))
        if key in seen or key == page_url:
            continue
        seen.add(key)
        items.append({"ref": key, "title": words, "maker": "", "date": "", "owners": "", "url": key, "score": similarity(query, words)})
    return items[:limit]                                # the page's own order


PROV_HEADINGS = re.compile(r"^(?:provenance|historique|history|ownership history|provenienz|herkunft|ancienne appartenance|historique de l'oeuvre)\s*:?\s*$", re.I)


def provenance_passage(body, max_chars: int = MAX_PASSAGE) -> str:
    """A record page's provenance passage, when the page heads one (Provenance, Historique, Provenienz …): the text after that heading,
    up to the next heading, cut at max_chars. '' when the page names none. Data, never an instruction."""
    text = body.decode("utf-8", "replace") if isinstance(body, (bytes, bytearray)) else str(body or "")
    text = re.sub(r"(?is)<(script|style|nav|header|footer|form|noscript)\b.*?</\1>", " ", text[:MAX_BYTES])
    parts = re.split(r"(?i)<\s*(h[1-6]|dt|th|p|div|section|li|dd|td|br)\b[^>]*>", text)
    blocks, heading = [], False                          # [(text, is_heading)] - a block opened by h1-h6, dt or th is a heading
    for k, part in enumerate(parts):
        if k % 2 == 1:
            heading = part.lower() in ("h1", "h2", "h3", "h4", "h5", "h6", "dt", "th")
            continue
        t = clean_text(part, 4000)
        if t:
            blocks.append((t, heading or (len(t) < 40 and t.endswith(":"))))
    for i, (b, _) in enumerate(blocks):
        hb = b.strip().rstrip(":").strip()
        if PROV_HEADINGS.match(hb) or PROV_HEADINGS.match(_fold(hb)):
            after = []
            for nxt, is_head in blocks[i + 1:]:
                if is_head:
                    break
                after.append(nxt)
                if sum(len(x) for x in after) >= max_chars:
                    break
            return clean_text(" ".join(after), max_chars)
    return ""


# ----------------------------------------------------------------------------- fetching, safely
class FetchRefused(Exception):
    """Not fetched, by design: the code says why (https, private address, another site, too large …)."""


class FetchFailed(Exception):
    """The site did not answer usefully (network, time, server error)."""


def _public(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(str(addr).split("%")[0])
    except ValueError:
        return False
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified
                or getattr(ip, "is_site_local", False))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None                                     # a redirect is returned as it is; Fetcher decides (same site, https)


class Fetcher:
    """a time limit, a size limit, one request a second per site, at most two redirects and only within the same site. Tests inject
    transport (url, headers, timeout) -> (status, headers, body), resolve (host) -> [addresses], clock and sleep."""

    _last: dict = {}
    _lock = threading.Lock()

    def __init__(self, allowed=None, transport=None, resolve=None, clock=time.monotonic, sleep=time.sleep, extra_headers=None,
                 timeout_s=TIMEOUT_S, max_bytes=MAX_BYTES, min_interval_s=MIN_INTERVAL_S):
        self.allowed = None if allowed is None else {str(h).lower() for h in allowed}
        self.transport, self.resolve, self.clock, self.sleep = transport, resolve, clock, sleep
        self.extra_headers = dict(extra_headers or {})
        self.timeout_s, self.max_bytes, self.min_interval_s = timeout_s, max_bytes, min_interval_s
        self.requests = []                               # every URL asked, for the test's record and the checks

    def check(self, url: str) -> str:
        u = urllib.parse.urlsplit(str(url or ""))
        host = (u.hostname or "").lower()
        if u.scheme != "https":
            raise FetchRefused("https")
        try:
            if u.port not in (None, 443):
                raise FetchRefused("port")
        except ValueError:
            raise FetchRefused("port")
        if not host:
            raise FetchRefused("host")
        if u.username or u.password:
            raise FetchRefused("credentials")
        try:
            ipaddress.ip_address(host)
            raise FetchRefused("ip")
        except ValueError:
            pass
        if self.allowed is not None and host not in self.allowed:
            raise FetchRefused("not_allowed")
        addrs = (self.resolve or self._resolve)(host)
        if not addrs or not all(_public(a) for a in addrs):
            raise FetchRefused("private_address")
        return host

    @staticmethod
    def _resolve(host: str) -> list[str]:
        try:
            return sorted({ai[4][0] for ai in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})
        except (socket.gaierror, OSError) as ex:
            raise FetchFailed(f"dns: {type(ex).__name__}")

    def _wait_turn(self, host: str) -> None:
        with Fetcher._lock:
            now = self.clock()
            last = Fetcher._last.get(host)
            wait = 0.0 if last is None else self.min_interval_s - (now - last)
            Fetcher._last[host] = now + max(0.0, wait)
        if wait > 0:
            self.sleep(wait)

    def _get(self, url: str, headers: dict) -> tuple[int, dict, bytes]:
        if self.transport:
            return self.transport(url, headers, self.timeout_s)
        opener = urllib.request.build_opener(_NoRedirect)
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with opener.open(req, timeout=self.timeout_s) as r:
                body = r.read(self.max_bytes + 1)
                return r.status, {k.lower(): v for k, v in r.headers.items()}, body
        except urllib.error.HTTPError as ex:
            body = ex.read(2048) if hasattr(ex, "read") else b""
            return ex.code, {k.lower(): v for k, v in (ex.headers or {}).items()}, body
        except (urllib.error.URLError, TimeoutError, OSError) as ex:
            raise FetchFailed(f"{type(ex).__name__}: {str(ex)[:100]}")

    def get(self, url: str) -> tuple[bytes, str]:
        """(body, content type) - FetchRefused or FetchFailed otherwise."""
        hops = 0
        while True:
            host = self.check(url)
            self._wait_turn(host)
            headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/json;q=0.9,*/*;q=0.5", **self.extra_headers}
            self.requests.append(url)
            status, rh, body = self._get(url, headers)
            rh = {str(k).lower(): v for k, v in (rh or {}).items()}
            if status in (301, 302, 303, 307, 308):
                nxt = urllib.parse.urljoin(url, rh.get("location") or "")
                if host_of(nxt) != host or hops >= 2:
                    raise FetchRefused("redirect")
                url, hops = nxt, hops + 1
                continue
            if status == 404:
                return b"", rh.get("content-type", "")
            if status in (401, 403):
                raise FetchRefused("login")              # the site wants a login or refuses robots: a developer's job
            if status == 429 or status >= 500:
                raise FetchFailed(f"HTTP {status}")
            if status >= 400:
                raise FetchFailed(f"HTTP {status}")
            try:
                declared = int(rh.get("content-length") or 0)
            except ValueError:
                declared = 0
            if declared > self.max_bytes or len(body or b"") > self.max_bytes:
                raise FetchRefused("too_large")
            return body or b"", rh.get("content-type", "")


# ----------------------------------------------------------------------------- one search, one record
def query_title(title: str, language: str) -> str:
    """The title to search with: the record's own; for a source in English, the catalogue's English aside when it has one
    (« … (Titre en anglais : The Raft) »)."""
    t = str(title or "").strip()
    m = re.search(r"\(\s*Titre en anglais\s*:\s*([^)]+)\)", t, re.I)
    if language == "en" and m:
        return m.group(1).strip()
    return re.sub(r"\s*\(Titre [^)]*\)\s*", " ", t).strip()


def search(d: dict, query: str, fetcher: Fetcher | None = None, limit: int = 10) -> list[dict]:
    """One search in a source - its items, best first. A list is searched in its rows; a search link is fetched (fetcher)."""
    if d.get("kind") == "list":
        return search_list(d, query, limit)
    url = search_url(d["link"], query)
    body, ctype = fetcher.get(url)
    return parse_results(body, ctype, url, query, limit)


def record(d: dict, item: dict, fetcher: Fetcher | None = None) -> dict:
    """The record behind an item, in the shape Trace reads (title, author, date, history, url, holder). A list's row and a JSON record
    already hold everything; an HTML result's page is read once more for its provenance passage, when it heads one."""
    out = {"ref": item.get("ref"), "title": item.get("title", ""), "author": item.get("maker", ""), "date": item.get("date", ""),
           "history": item.get("owners", ""), "former_owners": "", "url": item.get("url", ""), "holder": d.get("name", ""),
           "source": d.get("id", ""), "kind": d.get("kind")}
    if d.get("kind") == "search_link" and not out["history"] and out["url"] and host_of(out["url"]) == d.get("site") and fetcher is not None:
        try:
            body, _ = fetcher.get(out["url"])
            out["history"] = provenance_passage(body)
        except (FetchRefused, FetchFailed):
            pass
    return out


def run_test(d: dict, query: str, fetcher: Fetcher | None = None) -> dict:
    """The Test button: one sample search, what came back (the first five), whether it RAN - and why not, in a code the page words."""
    t0 = time.perf_counter()
    res = {"query": clean_text(query, 120), "at": now_iso(), "ran": False, "n": 0, "results": [], "error": None}
    errs = check_definition(dict(d, terms_ack=True) if d.get("kind") == "list" else d)
    if errs:
        res["error"] = "definition:" + ",".join(errs)
    else:
        try:
            items = search(d, query, fetcher, limit=MAX_RESULTS)
            res.update({"ran": True, "n": len(items),
                        "results": [{k: it.get(k, "") for k in ("title", "maker", "date", "url")} | {"score": it.get("score", 0)} for it in items[:5]]})
        except FetchRefused as ex:
            res["error"] = f"refused:{ex}"
        except FetchFailed as ex:
            res["error"] = f"failed:{str(ex)[:120]}"
    res["ms"] = int((time.perf_counter() - t0) * 1000)
    return res


# ----------------------------------------------------------------------------- the register (events -> sources)
def fold_sources(events) -> dict:
    """{source id: source} from the `sources` container's events, oldest first. A stream that was only tested is a draft."""
    out = {}
    for e in sorted(events or [], key=lambda e: (str(e.get("objectId")), int(e.get("seq") or 0))):
        sid, t, p = str(e.get("objectId") or ""), e.get("type"), e.get("payload") or {}
        if not sid.startswith(STREAM_PREFIX) or t not in EVENTS:
            continue
        s = out.setdefault(sid, {"id": sid, "status": "draft", "tests": [], "history": [], "definition": None, "rows": []})
        who = (e.get("actor") or {}).get("display") if isinstance(e.get("actor"), dict) else e.get("actor")
        s["history"].append({"seq": e.get("seq"), "type": t, "ts": e.get("ts"), "by": who, "reason": p.get("reason")})
        if t == "SourceTested":
            test = dict(p.get("test") or {}, seq=e.get("seq"), by=who)
            s["tests"].append(test)
            s["last_test"] = test
            if s["status"] == "draft" and p.get("definition"):
                s["definition"] = dict(p["definition"])
                s["rows"] = (p["definition"].get("rows") or []) if p["definition"].get("kind") == "list" else []
        elif t == "SourceAdded" and s["status"] == "draft":
            tested = next((x for x in s["tests"] if x.get("seq") == p.get("tested_seq")), None)
            if tested is None or not tested.get("ran"):
                continue                                  # never saved without a test that ran (the Workbench refuses it too)
            s["definition"] = dict(p.get("definition") or s["definition"] or {})
            s["status"], s["added_at"], s["added_by"] = "trial", e.get("ts"), who
        elif t == "SourceTrusted" and s["status"] in ("trial", "off", "trusted"):
            s["status"], s["trusted_at"], s["trusted_by"] = "trusted", e.get("ts"), who
        elif t == "SourceDisabled" and s["status"] in ("trial", "trusted"):
            s["status"], s["off_at"], s["off_by"] = "off", e.get("ts"), who
    for s in out.values():
        d = s.get("definition") or {}
        s.update({k: d.get(k) for k in ("name", "holds", "kind", "link", "site", "language", "columns", "file")})
        if d.get("kind") == "list":
            s["rows"] = s["rows"] or d.get("rows") or []
    return out


def as_definition(s: dict) -> dict:
    """What search()/record() read for a stored source."""
    d = dict(s.get("definition") or {})
    d.update({"id": s["id"], "status": s["status"]})
    if d.get("kind") == "list":
        d["rows"] = s.get("rows") or d.get("rows") or []
    return d


def active(sources: dict) -> list[dict]:
    return [as_definition(s) for s in sources.values() if s.get("status") in ACTIVE]


def allowed_sites(sources: dict) -> list[str]:
    """THE allowed-sites list, kept as data: the sites of the search links on trial or trusted. The gateway's generic fetch operation
    reads it (the Workbench serves it at /sources/allowed-sites.json); without a gateway Trace checks the same list in code."""
    return sorted({(s.get("site") or "").lower() for s in sources.values() if s.get("status") in ACTIVE and s.get("kind") == "search_link" and s.get("site")})


def can_add(roles) -> bool:
    return bool(set(roles or []) & ADD_ROLES)


def can_trust(roles) -> bool:
    return bool(set(roles or []) & TRUST_ROLES)


# ----------------------------------------------------------------------------- the page's built-in rows
BUILT_IN = [{"id": "joconde", "name": "Joconde — catalogue collectif des musées de France", "kind": "built_in", "status": "built_in",
             "holds": {"fr": "Le catalogue national des collections des musées de France (Ministère de la Culture, Licence Ouverte 2.0)",
                       "en": "The national catalogue of the collections of the musées de France (Ministry of Culture, Licence Ouverte 2.0)"}}]
# No example source ships with the product (Alex, 16 Oct 2026 16:55: "I want the solution to be able to do that, for a prod deployment"):
# the museum adds its own sources; the page explains how to make a search link.



# ----------------------------------------------------------------------------- what the Sources page shows
def findings(assessments) -> dict:
    """{source id: {consulted, answered, matches, last}} from Trace's assessments (ProvenanceAssessed payloads): how often each source
    was asked, how often it answered, and how many objects it matched. Joconde's matches are the national matches."""
    out = {}
    for pv in assessments or []:
        if not isinstance(pv, dict):
            continue
        for c in pv.get("sources_consulted") or []:
            if not isinstance(c, dict) or not c.get("source"):
                continue
            f = out.setdefault(c["source"], {"consulted": 0, "answered": 0, "matches": 0, "last": None})
            f["consulted"] += 1
            f["answered"] += c.get("status") == "ok"
            if c.get("at") and (f["last"] is None or c["at"] > f["last"]):
                f["last"] = c["at"]
        nm = pv.get("national_match")
        if nm:
            src = ((nm.get("citation") or {}).get("source")) or "joconde"
            out.setdefault(src, {"consulted": 0, "answered": 0, "matches": 0, "last": None})["matches"] += 1
        for sm in pv.get("source_matches") or []:
            if isinstance(sm, dict) and sm.get("source"):
                out.setdefault(sm["source"], {"consulted": 0, "answered": 0, "matches": 0, "last": None})["matches"] += 1
    return out


def _row(s: dict, found: dict) -> dict:
    d = s.get("definition") or {}
    return {"id": s["id"], "name": s.get("name") or s["id"], "holds": s.get("holds") or "", "kind": s.get("kind"), "status": s["status"],
            "site": s.get("site") or "", "language": s.get("language"), "file": s.get("file") or "", "rows_n": len(s.get("rows") or []),
            "header": d.get("header") or [], "columns": d.get("columns") or {}, "link": s.get("link") or "", "last_test": s.get("last_test"),
            "findings": found.get(s["id"]), "history": s.get("history") or [], "added_by": s.get("added_by"), "trusted_by": s.get("trusted_by"),
            "off_by": s.get("off_by")}


def page_context(events, roles, findings: dict | None = None, draft_id: str | None = None) -> dict:
    """The Sources page's own context: every source (the built-ins first, then on trial, trusted, off), the draft being tested, and what
    the reader may do. The Workbench adds the request's own parts (csrf, the form, the notices)."""
    found = findings or {}
    sources = fold_sources(events)
    order = {"trial": 0, "trusted": 1, "off": 2}
    rows = [dict(b, findings=found.get(b["id"]), rows_n=0, site="", file="", last_test=None, history=[]) for b in BUILT_IN]
    rows += [_row(s, found) for s in sorted((s for s in sources.values() if s["status"] != "draft"),
                                            key=lambda s: (order.get(s["status"], 9), _fold(s.get("name"))))]
    draft = sources.get(draft_id) if draft_id else None
    return {"sources": rows, "draft": _row(draft, found) if draft and draft["status"] == "draft" else None,
            "can_add": can_add(roles), "can_trust": can_trust(roles), "allowed": allowed_sites(sources),
            "counts": {st: sum(1 for s in sources.values() if s["status"] == st) for st in ("trial", "trusted", "off", "draft")}}


def form_from(draft: dict) -> dict:
    """The form as it was for a draft, so 'change and test again' starts from what was typed (the tick box is never ticked for you)."""
    if not draft:
        return {}
    out = {"name": draft.get("name") or "", "holds": draft.get("holds") or "", "link": draft.get("link") or "", "language": draft.get("language") or "fr",
           "sample": (draft.get("last_test") or {}).get("query") or "", "draft": draft.get("id") or "", "file_name": draft.get("file") or ""}
    out.update({"col_" + f: c for f, c in (draft.get("columns") or {}).items()})
    return out
