"""bulk_intake.py - unit 46 (20 Oct 2026): bulk intake, the museum's own export in, as the one-object intake would write it.

One engine, two ways in (docs/bulk-intake.md):
    the Workbench's Import page (small batches, up to BULK_PAGE_MAX_ROWS rows): upload, dry run, confirm, load;
    the intake job (large batches, the PoC's 20,000 and the collection's 600,000 in parts of BULK_BATCH_ROWS): the museum puts the
    export and the photographs in the private intake container, an operator starts the job (python -m app.bulk_intake ...).

The input is a CSV export (UTF-8 or Windows-1252; ';' or ',' detected), one row per object; photographs named by inventory number
(<inventory>.jpg, <inventory>_2.jpg, ...); a mapping from the museum's column names to ours (mappings/joconde.json by default).
Only the inventory number is required. Nothing is guessed: a value the export does not give stays empty.

    dry_run()          a report before anything is written: rows read, fields mapped, rows refused and why, photographs matched,
                       dates understood or kept as text only, columns that look like personal data. Always first.
    load()             each object becomes exactly the events the one-object intake writes - ObjectRegistered, MetadataImported,
                       ContentFlagged when the content check finds something, MediaAttached per photograph - with fixed sequence
                       numbers, so a second run writes nothing twice and an interrupted run resumes. Paced (BULK_PACE_PER_S objects a
                       second, BULK_WORKERS at a time); at most BULK_BATCH_ROWS objects a run. Nothing is published: every object
                       enters as a draft for a curator.
    queue_proposals()  the cataloguing assistant's proposals, asked for in small numbers: never more than PROPOSALS_MAX_BACKLOG objects
                       waiting for the agent host, never more a day than PROPOSALS_DAILY_BUDGET_USD at the measured cost a record.

No Azure SDK is imported at load: the store, the image container and the content check are passed in, so tests run offline.
"""
from __future__ import annotations

import csv, datetime, hashlib, io, json, math, os, re, threading, time, unicodedata, zipfile
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

VERSION = "bulk-intake-v1.0-2026-10-20"
HERE = os.path.dirname(os.path.abspath(__file__))
UTC = datetime.timezone.utc


def _env_num(name: str, default, kind=float):
    try:
        v = kind(str(os.environ.get(name, "")).strip() or default)
        return v if v > 0 else kind(default)
    except (TypeError, ValueError):
        return kind(default)


# ----------------------------------------------------------------------------- settings (each a production setting; the templates set them)
BATCH_ROWS = _env_num("BULK_BATCH_ROWS", 50000, int)           # X: objects a load run takes at most (Alex, 20 Oct 13:53; docs/bulk-intake.md)
PACE_PER_S = _env_num("BULK_PACE_PER_S", 10.0)                  # objects started a second, at most
WORKERS = _env_num("BULK_WORKERS", 4, int)                      # objects in flight at once
PAGE_MAX_ROWS = _env_num("BULK_PAGE_MAX_ROWS", 500, int)        # the Import page: a few hundred; larger batches go through the intake container
PAGE_MAX_CSV_MB = _env_num("BULK_PAGE_MAX_CSV_MB", 20, int)
PAGE_MAX_ZIP_MB = _env_num("BULK_PAGE_MAX_ZIP_MB", 500, int)
PHOTO_MAX_MB = _env_num("BULK_PHOTO_MAX_MB", 50, int)
COST_PER_RECORD_USD = _env_num("PROPOSALS_COST_PER_RECORD_USD", 0.0335)   # measured: Folio v0.8.2, M2 run 4, 19 Oct 2026 (cost-model-v2.md)
DAILY_BUDGET_USD = _env_num("PROPOSALS_DAILY_BUDGET_USD", 50.0)
MAX_BACKLOG = _env_num("PROPOSALS_MAX_BACKLOG", 20, int)        # objects waiting for the agent host, bulk and interactive together
PER_RUN = _env_num("PROPOSALS_PER_RUN", 100, int)
MUSEUM_CODE = os.environ.get("MUSEUM_CODE", "MNAR")
MUSEUM_NAME = os.environ.get("MUSEUM_NAME", "Musée National des Arts Réunis")
SOURCE = "bulk-intake"
EVENT_TYPES = ("ObjectRegistered", "MetadataImported", "ContentFlagged", "MediaAttached", "AssistantsRequested")   # the Workbench's own words
WATCH_TERMS = ("saisie", "spoliation", "spolié", "confisqu", "aryanis", "mnr", "1933", "1940", "1941", "1942", "1943", "1944", "vente forcée", "juif")
FIELDS = ("inventory", "ref", "title", "author", "author_note", "former_attribution", "school", "date", "period", "epoch", "domain",
          "denomination", "technique", "dimensions", "description", "subject", "inscription", "history", "former_owners", "discovery",
          "legal_status", "acquisition", "deposit", "exhibitions", "bibliography", "location", "artist_under_rights", "public_domain_date",
          "copyright", "museum_name", "museum_code", "archive_note", "photo_rights_holder", "photo_credit", "photo_licence")
PHOTO_HOLDERS = ("museum", "open_licence", "third_party", "unknown")
OPEN_WORDS = ("cc0", "cc by", "cc-by", "licence ouverte", "open licence", "domaine public", "public domain")   # main.py's PHOTO_OPEN_WORDS
PHOTO_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
MAX_IMAGE_SCREEN = 4 * 1024 * 1024        # the content check's limit: a larger photograph is screened from its thumbnail


# ----------------------------------------------------------------------------- small helpers
def fold(text) -> str:
    """Case, accents, spaces and punctuation out: how column names are matched."""
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").casefold()
    return re.sub(r"[^a-z0-9]+", "", s)


def inv_key(inventory) -> str:
    """How two inventory numbers are compared: letter case and repeated spaces do not make a different object."""
    return re.sub(r"\s+", " ", str(inventory or "").strip()).casefold()


def file_key(text) -> str:
    """How a photograph's name is matched to an inventory number: characters a file name cannot hold (/ \\ : * ? \" < > |) and
    spaces read as '_', letter case ignored."""
    return re.sub(r"[\s/\\:*?\"<>|_]+", "_", str(text or "").strip()).casefold().strip("_")


def ref_base(inventory: str) -> str:
    """The object id the one-object intake makes from an inventory number (main.py _new_ref)."""
    return re.sub(r"[^A-Za-z0-9.-]+", "-", str(inventory).strip()).strip("-")[:40] or "NEW"


def now_iso() -> str:
    return datetime.datetime.now(UTC).isoformat()


def plain(x):
    """10.0 -> 10 (a setting shown as the person typed it)."""
    return int(x) if isinstance(x, float) and x.is_integer() else x


def _trunc(x: float, places: int) -> float:
    """Figures are cut, never rounded up (the project's rule for anything reported)."""
    f = 10 ** places
    return math.floor(x * f) / f


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ----------------------------------------------------------------------------- dates: the museum's words kept, a range only when it can be read
ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50}
ORD = r"(?:er|re|e|è|ème|eme|th|st|nd|rd)"
CENT_WORD = r"(?:siècles?|siecles?|s\.?|centur(?:y|ies))"
BCE = r"(?:av\.?\s*j\.?\s*-?\s*c\.?|avant\s+j\.?\s*-?\s*c\.?|bce|b\.?c\.?)"
ABOUT = r"(?:vers|v\.|ca\.?|c\.|circa|environ|about|around|approx\.?|approximately)"
PARTS = [  # (pattern, kind, index) - thirds for early/mid/late, as stated in docs/bulk-intake.md
    (r"(?:1er|1re|premier|première|first)\s+quart|first\s+quarter", "quarter", 1), (r"(?:2e|2ème|second|deuxième)\s+quart|second\s+quarter", "quarter", 2),
    (r"(?:3e|3ème|troisième)\s+quart|third\s+quarter", "quarter", 3), (r"(?:4e|4ème|dernier|quatrième)\s+quart|(?:fourth|last)\s+quarter", "quarter", 4),
    (r"(?:1re|1ère|première)\s+moitié|first\s+half", "half", 1), (r"(?:2e|2ème|seconde|deuxième)\s+moitié|second\s+half", "half", 2),
    (r"début|debut|early", "third", 1), (r"milieu|mid", "third", 2), (r"fin|late", "third", 3)]


def _roman(s: str) -> int | None:
    s = s.lower()
    if not re.fullmatch(r"[ivxl]+", s):
        return None
    total, prev = 0, 0
    for ch in reversed(s):
        v = ROMAN[ch]
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total if 1 <= total <= 21 else None


def _century_number(tok: str) -> int | None:
    m = re.fullmatch(rf"([ivxl]+|\d{{1,2}})\s*{ORD}?", tok.strip(), re.I)
    if not m:
        return None
    n = _roman(m.group(1)) if not m.group(1).isdigit() else int(m.group(1))
    return n if n and 1 <= n <= 21 else None


def _century_span(n: int, bce: bool) -> tuple[int, int]:
    return (-(n * 100), -((n - 1) * 100 + 1)) if bce else ((n - 1) * 100 + 1, n * 100)


def _part_span(start: int, end: int, kind: str, i: int) -> tuple[int, int]:
    span = end - start + 1                       # 100
    if kind == "quarter":
        a = start + (i - 1) * span // 4; b = start + i * span // 4 - 1
    elif kind == "half":
        a = start + (i - 1) * span // 2; b = start + i * span // 2 - 1
    else:                                        # thirds: 1601-1633, 1634-1666, 1667-1700
        a = start + (i - 1) * (span // 3); b = start + i * (span // 3) - 1 if i < 3 else end
    return a, b


def _clean_date(text: str) -> str:
    s = unicodedata.normalize("NFC", str(text or "")).strip().lower()
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)               # typographic dashes
    s = s.replace("’", "'").replace("\u00a0", " ")
    s = re.sub(r"^[\[(]\s*|\s*[\])]$", "", s)                  # [1650] (1650): the museum's own bracketing
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s


def parse_date(text) -> dict:
    """The museum's wording, as written, and a normalised range with its precision when it can be read; otherwise no range.
    Precisions: exact, decade, about, range, century, part of a century, centuries, before, after, text only (docs/bulk-intake.md)."""
    raw = str(text or "").strip()
    out = {"text": raw, "from": None, "to": None, "precision": "text only" if raw else "none"}
    s = _clean_date(raw)
    if not s:
        return out
    if "?" in s or ";" in s or re.search(r"\b(s\.?\s?d\.?|n\.?\s?d\.?|non dat|inconnu|unknown|undated)\b", s):
        return out                                              # doubtful, a list, or no date: kept as text only
    bce = bool(re.search(BCE + r"\s*$", s))
    s2 = re.sub(r"\s*" + BCE + r"\s*$", "", s).strip()
    sign = -1 if bce else 1

    def res(a, b, precision):
        return {**out, "from": a, "to": b, "precision": precision}

    if re.fullmatch(r"\d{3,4}", s2):                                                   # 1650
        y = sign * int(s2); return res(y, y, "exact")
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{3,4})|(\d{3,4})-(\d{1,2})-(\d{1,2})", s2)   # 12/03/1650, 1650-03-12
    if m:
        y = int(m.group(3) or m.group(4)); return res(y, y, "exact")
    m = re.fullmatch(r"\d{1,2}(?:er)?\s+[a-zéû]+\.?\s+(\d{3,4})", s2)                 # 12 mars 1650
    if m:
        y = int(m.group(1)); return res(y, y, "exact")
    m = re.fullmatch(r"(?:années|annees)\s+(\d{3})0|(\d{3})0\s*'?s", s2)                # années 1650, 1650s
    if m:
        d = int(m.group(1) or m.group(2)) * 10; return res(d, d + 9, "decade")
    def span(a, b):                                                                    # (earliest, latest) as signed years
        return (-max(a, b), -min(a, b)) if bce else ((a, b) if b >= a else None)
    m = re.fullmatch(ABOUT + r"\s*(\d{3,4})(?:\s*-\s*(\d{3,4}))?", s2)                # vers 1650, vers 1650-1660
    if m:
        sp = span(int(m.group(1)), int(m.group(2) or m.group(1)))
        if sp:
            return res(sp[0] - 10, sp[1] + 10, "about")
    m = re.fullmatch(r"(\d{2})(\d{2})\s*-\s*(\d{2})", s2)                              # 1650-60
    if m and not bce:
        a = int(m.group(1) + m.group(2)); b = int(m.group(1) + m.group(3))
        if b >= a:
            return res(a, b, "range")
    m = (re.fullmatch(r"(\d{3,4})\s*(?:-|/|à|to)\s*(\d{3,4})", s2)
         or re.fullmatch(r"(?:entre|between|de|from)\s+(\d{3,4})\s+(?:et|and|à|a|to)\s+(\d{3,4})", s2))
    if m:
        sp = span(int(m.group(1)), int(m.group(2)))
        if sp:
            return res(sp[0], sp[1], "range")
    m = re.fullmatch(r"(?:avant|before|ante)\s+(\d{3,4})", s2)
    if m:
        return res(None, sign * int(m.group(1)), "before")
    m = re.fullmatch(r"(?:après|apres|after|post)\s+(\d{3,4})", s2)
    if m:
        return res(sign * int(m.group(1)), None, "after")
    # centuries: "XVIIe siècle", "17th century", "XVIIe-XVIIIe siècle", "milieu du XVIIe", "2e moitié du 17e siècle", "mid-17th century"
    part = None
    for pat, kind, i in PARTS:
        pm = re.match(rf"(?:{pat})\s*(?:-\s*|du\s+|de\s+la\s+|de\s+l'|des\s+|d'|of\s+the\s+|of\s+)?", s2)
        if pm and pm.end() < len(s2):
            part = (kind, i); s3 = s2[pm.end():].strip(); break
    else:
        s3 = s2
    s3 = re.sub(r"^(?:the\s+)", "", s3)
    m = re.fullmatch(rf"([ivxl]+|\d{{1,2}})\s*{ORD}?\s*(?:-|/|et|and|ou)\s*([ivxl]+|\d{{1,2}})\s*{ORD}?\s*{CENT_WORD}", s3, re.I)
    if m and part is None:
        a, b = _century_number(m.group(1)), _century_number(m.group(2))
        if a and b and b >= a:
            lo = _century_span(a, bce); hi = _century_span(b, bce)
            return res(min(lo[0], hi[0]), max(lo[1], hi[1]), "centuries")
    m = re.fullmatch(rf"([ivxl]+|\d{{1,2}})\s*{ORD}\s*(?:{CENT_WORD})?|([ivxl]+|\d{{1,2}})\s*{ORD}?\s*{CENT_WORD}", s3, re.I)
    if m:
        n = _century_number(m.group(1) or m.group(2))
        if n:
            a, b = _century_span(n, bce)
            if part:
                if bce:
                    return out                                  # parts of a century before the common era: kept as text only
                a, b = _part_span(a, b, *part)
                return res(a, b, "part of a century")
            return res(a, b, "century")
    return out


# ----------------------------------------------------------------------------- makers: the qualifier kept, never promoted to a firm attribution
QUALIFIERS = [  # (pattern, qualifier)
    (r"anonyme|anonymous|auteur inconnu|artiste inconnu|inconnu|unknown(?: artist)?", "anonymous"),
    (r"attribu[ée]e? à|attribue a|attr\.|attributed to", "attributed"),
    (r"atelier de|atelier d'|workshop of|studio of", "workshop"),
    (r"copie d'après|copie d'apres|d'après|d'apres|d apres|copy after|after", "after"),
    (r"école de|ecole de|école d'|ecole d'|école|ecole|school of", "school"),
    (r"entourage de|entourage d'|cercle de|circle of", "circle"),
    (r"suiveur de|suiveur d'|élève de|eleve de|follower of|pupil of", "follower"),
    (r"genre de|manière de|maniere de|style de|dans le goût de|dans le gout de|in the manner of|manner of|style of", "manner"),
]


def parse_maker(text) -> dict | None:
    """{text (as written), qualifier (the first maker's), qualifiers, makers: [{name, qualifier}]}. The record keeps the museum's words;
    this is what the dry run reports and what the assistants may read. None when the export gives no maker."""
    raw = str(text or "").strip()
    if not raw:
        return None
    makers = []
    for p in [x.strip() for x in re.split(r"\s*;\s*", raw) if x.strip()]:
        low = p.replace("’", "'").lower()
        q, name = "known", p
        for pat, qual in QUALIFIERS:
            m1 = re.match(rf"(?:{pat})(?:\b|\s|$)\s*", low)
            m2 = None if m1 else re.search(rf"\s*\((?:{pat})\)\s*$", low)
            if m1 or m2:
                q = qual
                if len(low) == len(p):
                    name = (p[m1.end():] if m1 else p[:m2.start()]).strip()
                break
        if q == "anonymous":
            name = ""
        makers.append({"name": name, "qualifier": q})
    return {"text": raw, "qualifier": makers[0]["qualifier"], "qualifiers": [m["qualifier"] for m in makers], "makers": makers}


# ----------------------------------------------------------------------------- personal data in the export (flagged, never stored unless mapped)
EMAIL = re.compile(r"[^@\s;,<>()\"']+@[^@\s;,<>()\"']+\.[a-z]{2,}", re.I)
PHONE = re.compile(r"(?<![\w.])(?:\+\d{1,3}[ .-]?(?:\(0\)[ .-]?)?\d(?:[ .-]?\d){7,12}|0[1-9](?:[ .-]?\d{2}){4})(?![\w.])")


def personal_data(header: list[str], rows: list[list[str]], mapped_cols: set[str]) -> list[dict]:
    out = []
    for i, col in enumerate(header):
        mails = phones = 0
        for r in rows:
            v = r[i] if i < len(r) else ""
            if not v:
                continue
            if EMAIL.search(v):
                mails += 1
            if PHONE.search(v):
                phones += 1
        for kind, n in (("e-mail address", mails), ("phone number", phones)):
            if n:
                out.append({"column": col, "kind": kind, "rows": n, "mapped": col in mapped_cols})
    return out


# ----------------------------------------------------------------------------- the export: decoding, separator, mapping
class ExportError(Exception):
    """The export cannot be read at all (the page and the job say why; nothing is written)."""


def decode(data: bytes) -> tuple[str, str]:
    if b"\x00" in data[:4096]:
        raise ExportError("not a text file (binary content)")
    try:
        return data.decode("utf-8-sig"), "UTF-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252"), "Windows-1252"
    except UnicodeDecodeError as ex:
        raise ExportError(f"neither UTF-8 nor Windows-1252 (byte {ex.start})")


def separator(text: str) -> str:
    """';' or ',' (a tab is accepted too), from the header line, outside quotes."""
    line = text.split("\n", 1)[0]
    line = re.sub(r'"[^"]*"', "", line)
    counts = {sep: line.count(sep) for sep in (";", ",", "\t")}
    sep = max(counts, key=lambda k: counts[k])
    if counts[sep] == 0:
        raise ExportError("no separator in the header line (';' or ',')")
    return sep


def load_mapping(spec: dict | None = None, name: str = "joconde") -> dict:
    """A mapping: {name, fields: {our field: [their column names, first match wins]}}. Unknown fields are refused; the inventory
    number must be mapped."""
    if spec is None:
        with open(os.path.join(HERE, "mappings", f"{name}.json"), encoding="utf-8") as f:
            spec = json.load(f)
    fields = spec.get("fields") if isinstance(spec, dict) else None
    if not isinstance(fields, dict) or not fields:
        raise ExportError("the mapping has no 'fields'")
    bad = [k for k in fields if k not in FIELDS]
    if bad:
        raise ExportError(f"the mapping names fields this system does not keep: {', '.join(sorted(bad)[:5])}")
    if "inventory" not in fields:
        raise ExportError("the mapping does not say which column holds the inventory number")
    norm = {k: [v] if isinstance(v, str) else [str(x) for x in v or []] for k, v in fields.items()}
    return {"name": str(spec.get("name") or "custom")[:60], "fields": norm}


def resolve_columns(header: list[str], mapping: dict) -> dict:
    """{our field: column index} - first candidate present wins (case, accents and punctuation ignored)."""
    idx = {}
    folded = {}
    for i, h in enumerate(header):
        folded.setdefault(fold(h), i)
    for field, cands in mapping["fields"].items():
        for c in cands:
            i = folded.get(fold(c))
            if i is not None:
                idx[field] = i; break
    return idx


# ----------------------------------------------------------------------------- photographs: <inventory>.jpg, <inventory>_2.jpg, ...
def photo_index(names: list[str], inventories: dict[str, str]) -> tuple[dict, list[str], list[str]]:
    """{inventory key: [(n, name)] in order}, the file names that match no row, the files of a type not accepted.
    inventories: {inventory key: inventory as written}. The full name is tried first, then the name without its _n."""
    by_file = {file_key(inv): k for k, inv in inventories.items()}
    out: dict = {}; unmatched, refused = [], []
    for name in names:
        base = os.path.basename(name.replace("\\", "/"))
        if not base or base.startswith(".") or "__macosx" in name.lower():
            continue
        stem, ext = os.path.splitext(base)
        k = by_file.get(file_key(stem)); n = 1
        if k is None:
            m = re.fullmatch(r"(.+?)_(\d{1,2})", stem)
            if m and m.group(2) != "1":
                k = by_file.get(file_key(m.group(1))); n = int(m.group(2))
        if k is None:
            unmatched.append(base); continue
        if ext.lower() not in PHOTO_TYPES:
            refused.append(base); continue
        out.setdefault(k, []).append((n, name))
    for k in out:
        out[k].sort()
    return out, sorted(unmatched), sorted(refused)


def image_kind(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


def make_thumb(data: bytes) -> bytes | None:
    """A 480 px JPEG (main.py _thumb): Pillow when present, otherwise none - the Workbench then serves the original."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)); im.thumbnail((480, 480))
        out = io.BytesIO(); im.convert("RGB").save(out, "JPEG", quality=82); return out.getvalue()
    except Exception:
        return None


class DirPhotos:
    """Photographs in a folder (the operator's copy, or the tests)."""
    def __init__(self, path: str):
        self.path = path
    def names(self) -> list[str]:
        return sorted(f for f in os.listdir(self.path) if os.path.isfile(os.path.join(self.path, f))) if os.path.isdir(self.path) else []
    def size(self, name: str) -> int:
        return os.path.getsize(os.path.join(self.path, os.path.basename(name)))
    def read(self, name: str) -> bytes:
        with open(os.path.join(self.path, os.path.basename(name)), "rb") as f:
            return f.read()


class ZipPhotos:
    """Photographs in a zip (the Import page). Only the base names count; a file over the limit is never read whole."""
    def __init__(self, data_or_path, max_file_mb: int = PHOTO_MAX_MB):
        self.z = zipfile.ZipFile(io.BytesIO(data_or_path) if isinstance(data_or_path, (bytes, bytearray)) else data_or_path)
        self.limit = max_file_mb * 1024 * 1024
        self.lock = threading.Lock()
    def names(self) -> list[str]:
        return [i.filename for i in self.z.infolist() if not i.is_dir() and not i.filename.startswith("__MACOSX/")
                and not os.path.basename(i.filename).startswith("._")]                       # a Mac's zip adds shadow files
    def size(self, name: str) -> int:
        return self.z.getinfo(name).file_size
    def read(self, name: str) -> bytes:
        with self.lock, self.z.open(name) as f:
            data = f.read(self.limit + 1)
        if len(data) > self.limit:
            raise ExportError(f"{os.path.basename(name)} is larger than {self.limit // (1024 * 1024)} MB")
        return data


class NoPhotos:
    def names(self): return []
    def size(self, name): return 0
    def read(self, name): raise FileNotFoundError(name)


# ----------------------------------------------------------------------------- the dry run
REASONS = {"no_inventory": "no inventory number", "duplicate_in_file": "duplicate in the file", "already_in": "already in the collection",
           "unreadable": "unreadable row"}


def read_export(data: bytes) -> dict:
    text, enc = decode(data)
    sep = separator(text)
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=sep))
    while rows and not any(c.strip() for c in rows[-1]):
        rows.pop()
    if not rows:
        raise ExportError("the file is empty")
    header = [h.strip() for h in rows[0]]
    return {"encoding": enc, "separator": sep, "header": header, "rows": rows[1:], "bytes": len(data), "sha256": sha256(data)}


def dry_run(data: bytes, mapping: dict | None = None, photos=None, registered: dict | None = None, batch: str = "",
            batch_rows: int | None = None, photo_holder: str = "unknown", photo_credit: str = "", photo_licence: str = "") -> dict:
    """The report before anything is written. registered: {inventory key: {objectId, batch}} already in the store.
    Each row: ok (will load) or refused, with the reason; photographs matched; the date read; the maker's qualifier."""
    mapping = mapping or load_mapping()
    ex = read_export(data)
    header, rows = ex["header"], ex["rows"]
    cols = resolve_columns(header, mapping)
    if "inventory" not in cols:
        raise ExportError("no column holds the inventory number - check the mapping (" + ", ".join(mapping["fields"]["inventory"][:4]) + ")")
    registered = registered or {}
    photos = photos or NoPhotos()
    seen: dict = {}; out_rows = []
    for n, r in enumerate(rows, start=2):                      # the file's own line number (the header is line 1)
        if not any(c.strip() for c in r):
            continue
        row = {"line": n, "inventory": "", "status": "ok", "reason": "", "fields": {}}
        if len(r) != len(header):
            row.update(status="refused", reason="unreadable", detail=f"{len(r)} values for {len(header)} columns"); out_rows.append(row); continue
        values = {f: r[i].strip() for f, i in cols.items() if r[i].strip()}
        inv = values.get("inventory", "")
        row.update(inventory=inv, fields=values)
        if not inv:
            row.update(status="refused", reason="no_inventory"); out_rows.append(row); continue
        k = inv_key(inv)
        if k in seen:
            row.update(status="refused", reason="duplicate_in_file", detail=f"first on line {seen[k]}"); out_rows.append(row); continue
        seen[k] = n
        if k in registered and (registered[k].get("batch") != batch or not batch):
            row.update(status="refused", reason="already_in", detail=registered[k].get("objectId")); out_rows.append(row); continue
        if k in registered:
            row["resume"] = registered[k].get("objectId")      # loaded by this batch already: the load completes it, writes nothing twice
        out_rows.append(row)
    ok_rows = [r for r in out_rows if r["status"] == "ok"]
    pidx, unmatched, refused_types = photo_index(photos.names(), {inv_key(r["inventory"]): r["inventory"] for r in ok_rows})
    too_big = []
    lim = PHOTO_MAX_MB * 1024 * 1024
    for r in out_rows:
        if r["status"] != "ok":
            continue
        f = r["fields"]
        r["photos"] = []
        for n_, name in pidx.get(inv_key(r["inventory"]), []):
            try:
                if photos.size(name) > lim:
                    too_big.append(os.path.basename(name)); continue
            except Exception:
                too_big.append(os.path.basename(name)); continue
            r["photos"].append(name)
        r["date"] = parse_date(f.get("date") or "")
        if r["date"]["from"] is None and r["date"]["to"] is None and f.get("period"):
            alt = parse_date(f.get("period"))
            if alt["from"] is not None or alt["to"] is not None:
                r["date"] = {**alt, "from_field": "period"}
        r["maker"] = parse_maker(f.get("author"))
        r["title_state"] = "untitled" if re.fullmatch(r"(?i)\s*(sans titre|untitled|s\.\s?t\.)\s*", f.get("title", "")) else ("empty" if not f.get("title") else "named")
    batch_rows = batch_rows or BATCH_ROWS
    ok_rows = [r for r in out_rows if r["status"] == "ok"]
    c = {"rows_read": len(out_rows), "ok": len(ok_rows), "refused": len(out_rows) - len(ok_rows),
         "refused_by_reason": {}, "resume": sum(1 for r in ok_rows if r.get("resume")),
         "photos_matched": sum(len(r["photos"]) for r in ok_rows), "objects_with_photo": sum(1 for r in ok_rows if r["photos"]),
         "objects_without_photo": sum(1 for r in ok_rows if not r["photos"]), "photo_files": len(photos.names()),
         "photos_unmatched": len(unmatched), "photos_type_refused": len(refused_types), "photos_too_large": len(too_big),
         "dates_understood": sum(1 for r in ok_rows if r["date"]["from"] is not None or r["date"]["to"] is not None),
         "dates_text_only": sum(1 for r in ok_rows if r["date"]["precision"] == "text only"),
         "dates_none": sum(1 for r in ok_rows if r["date"]["precision"] == "none"),
         "dates_by_precision": {}, "makers_by_qualifier": {}, "titles": {"named": 0, "untitled": 0, "empty": 0},
         "fields_mapped_per_row": _trunc(sum(len(r["fields"]) for r in ok_rows) / len(ok_rows), 1) if ok_rows else 0}
    for r in out_rows:
        if r["status"] != "ok":
            c["refused_by_reason"][r["reason"]] = c["refused_by_reason"].get(r["reason"], 0) + 1
    for r in ok_rows:
        p = r["date"]["precision"]; c["dates_by_precision"][p] = c["dates_by_precision"].get(p, 0) + 1
        q = (r["maker"] or {}).get("qualifier", "none"); c["makers_by_qualifier"][q] = c["makers_by_qualifier"].get(q, 0) + 1
        c["titles"][r["title_state"]] += 1
    parts = max(1, math.ceil(len(ok_rows) / batch_rows)) if ok_rows else 0
    holder = photo_holder if photo_holder in PHOTO_HOLDERS else "unknown"
    return {"version": VERSION, "batch": batch, "at": now_iso(), "photo_holder": holder,
            "photo_defaults": {"holder": holder, "credit": (photo_credit or "").strip(), "licence": (photo_licence or "").strip()},
            "file": {k: ex[k] for k in ("encoding", "separator", "bytes", "sha256")} | {"columns": len(header)},
            "mapping": {"name": mapping["name"], "sha256": sha256(json.dumps(mapping, sort_keys=True).encode()),
                        "fields": {f: header[i] for f, i in sorted(cols.items())},
                        "not_found": sorted(f for f in mapping["fields"] if f not in cols),
                        "ignored_columns": [h for i, h in enumerate(header) if i not in cols.values()]},
            "counts": c, "rows": out_rows, "photos_unmatched": unmatched, "photos_type_refused": refused_types, "photos_too_large": sorted(too_big),
            "personal_data": personal_data(header, [r for r in ex["rows"]], {header[i] for i in cols.values()}),
            "plan": {"batch_rows": batch_rows, "runs": parts, "pace_per_s": plain(PACE_PER_S), "workers": WORKERS,
                     "seconds_at_pace_cap": len(ok_rows) / PACE_PER_S if ok_rows else 0,
                     "proposals_cost_usd": float(Decimal(str(COST_PER_RECORD_USD)) * len(ok_rows))}}


REPORT_COLUMNS = ("line", "inventory", "status", "reason", "detail", "title", "maker", "maker_qualifier", "date_text", "date_from", "date_to",
                  "date_precision", "photos", "fields_mapped")


def report_csv(report: dict) -> bytes:
    """The dry-run report as a CSV (UTF-8 with a BOM, ';' - it opens in Excel in French and English): one line per row of the export,
    then one line per photograph that matches no row."""
    buf = io.StringIO(); w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(REPORT_COLUMNS)
    for r in report["rows"]:
        f = r.get("fields") or {}; d = r.get("date") or {}; mk = r.get("maker") or {}
        w.writerow([r["line"], r.get("inventory", ""), r["status"], REASONS.get(r.get("reason"), r.get("reason") or ""), r.get("detail", "") or "",
                    f.get("title", ""), f.get("author", ""), mk.get("qualifier", ""), d.get("text", ""), d.get("from", "") if d.get("from") is not None else "",
                    d.get("to", "") if d.get("to") is not None else "", d.get("precision", ""), " ".join(os.path.basename(p) for p in r.get("photos") or []),
                    len(f)])
    for name in report.get("photos_unmatched") or []:
        w.writerow(["", "", "photograph", "matches no row", name] + [""] * (len(REPORT_COLUMNS) - 5))
    for name in report.get("photos_type_refused") or []:
        w.writerow(["", "", "photograph", "type not accepted (JPEG or PNG)", name] + [""] * (len(REPORT_COLUMNS) - 5))
    for name in report.get("photos_too_large") or []:
        w.writerow(["", "", "photograph", f"larger than {PHOTO_MAX_MB} MB", name] + [""] * (len(REPORT_COLUMNS) - 5))
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# ----------------------------------------------------------------------------- the content check, with retries (a throttled call must not flag thousands)
def retrying_post(credential=None, tries: int = 4, sleep=time.sleep, http=None):
    """content_check's transport, retried on 429, 5xx and network errors (Retry-After honoured, up to 30 s): at bulk pace a moment's
    throttling would otherwise turn into 'unavailable' - and every such object flagged for a curator (the check fails closed)."""
    def post(endpoint, path, body, timeout):
        if http is None:
            try:
                from . import content_check as cc
            except (ImportError, KeyError):
                import content_check as cc
            call = lambda: cc._http(endpoint, path, body, timeout, credential)
        else:
            call = lambda: http(endpoint, path, body, timeout)
        for attempt in range(tries):
            try:
                return call()
            except Exception as ex:
                code = getattr(ex, "code", None)
                transient = code is None or code == 429 or (isinstance(code, int) and code >= 500)
                if not transient or attempt == tries - 1:
                    raise
                wait = 2 ** attempt
                try:
                    wait = min(30.0, float((getattr(ex, "headers", None) or {}).get("Retry-After") or wait))
                except (TypeError, ValueError):
                    pass
                sleep(wait)
    return post


# ----------------------------------------------------------------------------- the load
class Pace:
    """At most `rate` starts a second, shared by every worker."""
    def __init__(self, rate: float, clock=time.monotonic, sleep=time.sleep):
        self.gap = 1.0 / rate if rate and rate > 0 else 0.0
        self.clock, self.sleep, self.next, self.lock, self.slept = clock, sleep, None, threading.Lock(), 0.0
    def wait(self) -> None:
        with self.lock:
            now = self.clock()
            at = now if self.next is None else max(now, self.next)
            self.next = at + self.gap
        if at > now:
            self.slept += at - now; self.sleep(at - now)


def record_of(row: dict) -> dict:
    """The record as the one-object intake keeps it: the museum's words, nothing guessed; plus has_image and the museum's name."""
    rec = {k: v for k, v in (row.get("fields") or {}).items() if k not in ("archive_note", "photo_rights_holder", "photo_credit", "photo_licence")}
    rec["has_image"] = bool(row.get("photos"))
    rec.setdefault("museum_name", MUSEUM_NAME)
    return rec


def watch(record: dict) -> list[str]:
    text = " ".join(str(record.get(k) or "") for k in ("history", "former_owners", "description")).lower()
    return sorted({t for t in WATCH_TERMS if t in text})


def screen_object(screen, record: dict, note: str, images: list[bytes]) -> dict:
    """The content check at intake (content_check.screen) on the record, its note and EVERY photograph: the first call carries the
    text, the note and the first photograph; each further photograph its own call. One result, as the one-object intake records it."""
    first = screen(record, note, images[0] if images else None)
    flags, checked, errors = list(first.get("flags") or []), list(first.get("checked") or []), [first["error"]] if first.get("error") else []
    status = first.get("status")
    for i, img in enumerate(images[1:], start=2):
        r = screen({}, "", img)
        for fl in r.get("flags") or []:
            flags.append({**fl, "where": f"image {i}"})
        if "image" in (r.get("checked") or []):
            checked.append(f"image {i}")
        if r.get("error"):
            errors.append(f"image {i}: {r['error']}")
        if r.get("status") == "unavailable":
            status = "unavailable"
    if status != "off":
        status = "unavailable" if errors else ("flagged" if flags else "clear")
    return {**first, "status": status, "flags": flags, "checked": checked, "error": "; ".join(errors) or None}


def plan_events(row: dict, ref: str, actor: dict, screen_res: dict, photos_meta: list[dict], batch: str, written_by: str,
                check_actor: dict | None = None, ts: str | None = None) -> list[dict]:
    """The object's events, in order, with fixed sequence numbers: what the one-object intake writes (ObjectRegistered, MetadataImported,
    ContentFlagged when the check found something or could not run, MediaAttached per photograph - the main one last, so it is the
    object's photograph). No AssistantsRequested: the proposals are asked for by queue_proposals(), at a pace and within a budget."""
    ts = ts or now_iso()
    rec = record_of(row)
    f = row.get("fields") or {}
    out = []
    def ev(t, payload, who=None):
        seq = len(out) + 1
        out.append({"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": t, "ts": ts, "actor": who or actor, "payload": payload,
                    "writtenBy": written_by})
    ev("ObjectRegistered", {"ref": ref, "inventory": row["inventory"], "museum": MUSEUM_CODE, "domain": rec.get("domain"), "source": SOURCE,
                            "batch": batch, "line": row["line"], "isSynthetic": False, "isStandIn": False, "role": actor.get("roles")})
    ev("MetadataImported", {"record": rec, "source": SOURCE, "scope": "PUBLIC-CANDIDATE", "screen_flags": screen_res.get("flags") or [],
                            "screen": {"status": screen_res.get("status"), "checked": screen_res.get("checked"), "checker": screen_res.get("version")},
                            "provenance_watch": watch(rec), "rights_status": "NOT_CLEARED", "isSynthetic": False, "isStandIn": False,
                            "source_museum": None, "source_record": None, "archive_note": f.get("archive_note", ""), "batch": batch,
                            "date_norm": row.get("date"), "maker": row.get("maker"), "bulk": VERSION})
    if screen_res.get("status") in ("flagged", "unavailable"):
        ev("ContentFlagged", {"status": screen_res["status"], "flags": screen_res.get("flags") or [], "checked": screen_res.get("checked"),
                              "error": screen_res.get("error"), "service": screen_res.get("service"), "checker": screen_res.get("version"),
                              "api_version": screen_res.get("api_version")}, check_actor)
    for pm in sorted(photos_meta, key=lambda p: -p["index"]):     # the extra photographs first, the main one (lowest number) last
        ev("MediaAttached", {k: pm[k] for k in ("blob", "thumb", "bytes", "content_type", "credit", "licence", "rights_holder", "file", "index")})
    return out


def _holds(screen_res: dict) -> bool:
    return any(f.get("kind") == "prompt_attack" for f in screen_res.get("flags") or [])


class Interrupted(Exception):
    """The run stopped on purpose (its window ended) - what is done stays; the next run resumes."""


def load(report: dict, photos, store, images, screen, actor: dict, batch: str, written_by: str, check_actor: dict | None = None,
         max_objects: int | None = None, pace: float | None = None, workers: int | None = None, deadline: float | None = None,
         clock=time.monotonic, sleep=time.sleep, progress=None, photo_holder: str | None = None, studio_credit: str = "") -> dict:
    """Load the rows a dry run passed. store: registered(), create(event) -> 'created' | 'exists' (a create that finds the id in place),
    get(id, objectId). images: put(name, data, content_type). screen(record, note, image) -> the content check's result.
    Idempotent by inventory number and by event id: a second run writes nothing; an interrupted run is resumed by the next."""
    max_objects = max_objects or BATCH_ROWS
    holder = photo_holder or report.get("photo_holder") or "unknown"
    defaults = report.get("photo_defaults") or {}
    registered = store.registered()                               # fresh: what the store holds now, not what the dry run saw
    taken = {v["objectId"] for v in registered.values()}
    todo, skipped = [], []
    for r in report["rows"]:
        if r["status"] != "ok":
            continue
        k = inv_key(r["inventory"])
        hit = registered.get(k)
        if hit and hit.get("batch") != batch:
            skipped.append({**r, "outcome": "already_in", "objectId": hit["objectId"]}); continue
        todo.append((r, hit["objectId"] if hit else None))
    refs, lock = {}, threading.Lock()
    for r, ref in todo:                                           # refs fixed up front, in file order: the same export gives the same refs
        if ref is None:
            base, ref, n = ref_base(r["inventory"]), None, 1
            ref = base
            while ref in taken:
                n += 1; ref = f"{base}-{n}"
        taken.add(ref); refs[r["line"]] = ref
    limiter = Pace(pace or PACE_PER_S, clock=clock, sleep=sleep)
    results, charges = [], []
    counts = {"loaded": 0, "completed": 0, "unchanged": 0, "errors": 0, "events_written": 0, "events_present": 0, "photos_stored": 0,
              "flagged": 0, "held": 0, "without_photo": 0}
    state = {"stopped": None}

    resumed = {r["line"] for r, ref in todo if ref is not None}

    def screen_from(existing: list) -> dict | None:
        mi = next((e for e in existing if e.get("type") == "MetadataImported"), None)
        if not mi:
            return None
        sc = (mi.get("payload") or {}).get("screen") or {}
        return {"status": sc.get("status"), "checked": sc.get("checked"), "version": sc.get("checker"),
                "flags": (mi.get("payload") or {}).get("screen_flags") or [], "error": None}

    def write(evs, existing):
        """New object: the planned numbers. An object this batch began: only what is missing, numbered after what is there."""
        if not existing:
            first = store.create(evs[0])
            if first == "exists":
                return None
            wrote = 1
            if isinstance(first, (int, float)):
                with lock: charges.append(first)
            for e in evs[1:]:
                out = store.create(e)
                if out == "exists":
                    raise RuntimeError(f"{e['id']} is already taken")
                wrote += 1
                if isinstance(out, (int, float)):
                    with lock: charges.append(out)
            return wrote, 0
        have_types = {e.get("type") for e in existing}
        have_blobs = {(e.get("payload") or {}).get("blob") for e in existing if e.get("type") == "MediaAttached"}
        seq = max(int(e.get("seq") or 0) for e in existing)
        wrote = 0
        for e in evs:
            there = (e["payload"].get("blob") in have_blobs) if e["type"] == "MediaAttached" else (e["type"] in have_types)
            if there:
                continue
            seq += 1
            e = {**e, "seq": seq, "id": f"{e['objectId']}:{seq:04d}"}
            out = store.create(e)
            if out == "exists":
                raise RuntimeError(f"{e['id']} is already taken")
            wrote += 1
            if isinstance(out, (int, float)):
                with lock: charges.append(out)
        return wrote, len(evs) - wrote

    def one(r):
        ref = refs[r["line"]]
        t0 = clock()
        try:
            existing = store.events_of(ref) if r["line"] in resumed else []
            imgs, metas = [], []
            for i, name in enumerate(r.get("photos") or [], start=1):
                data = photos.read(name)
                kind = image_kind(data)
                ext = os.path.splitext(name)[1].lower()
                if kind is None or kind != PHOTO_TYPES.get(ext):
                    raise ExportError(f"{os.path.basename(name)} is not a {ext[1:].upper()} image")
                blob = f"{ref}/original{ext}" if i == 1 else f"{ref}/original_{i}{ext}"
                images.put(blob, data, kind)
                th = None
                if i == 1:
                    th = make_thumb(data)
                    if th:
                        images.put(f"{ref}/thumb.jpg", th, "image/jpeg")
                imgs.append(data if len(data) <= MAX_IMAGE_SCREEN else (th or make_thumb(data) or b""))
                f = r.get("fields") or {}
                h = f.get("photo_rights_holder", "").strip().lower() or holder
                h = h if h in PHOTO_HOLDERS else "unknown"
                metas.append({"blob": blob, "thumb": bool(th), "bytes": len(data), "content_type": kind, "index": i, "file": os.path.basename(name),
                              "credit": f.get("photo_credit") or defaults.get("credit") or (studio_credit if h == "museum" else ""),
                              "licence": f.get("photo_licence") or defaults.get("licence") or "",
                              "rights_holder": h})
            rec = record_of(r)
            res = screen_from(existing) or screen_object(screen, rec, (r.get("fields") or {}).get("archive_note", ""), imgs)
            evs = plan_events(r, ref, actor, res, metas, batch, written_by, check_actor)
            done = write(evs, existing)
            if done is None:                                      # the first number was taken meanwhile: whose object is it?
                have = store.get(evs[0]["id"], ref) or {}
                p = have.get("payload") or {}
                if have.get("type") == "ObjectRegistered" and inv_key(p.get("inventory")) == inv_key(r["inventory"]) and p.get("batch") == batch:
                    done = write(evs, store.events_of(ref))
                else:
                    return {"line": r["line"], "inventory": r["inventory"], "objectId": ref, "outcome": "already_in", "seconds": _trunc(clock() - t0, 3)}
            wrote, present = done
            outcome = "loaded" if not existing and present == 0 else ("unchanged" if wrote == 0 else "completed")
            return {"line": r["line"], "inventory": r["inventory"], "objectId": ref, "outcome": outcome, "written": wrote, "present": present,
                    "photos": len(metas), "flag": res.get("status") if res.get("status") in ("flagged", "unavailable") else "",
                    "held": _holds(res), "seconds": _trunc(clock() - t0, 3)}
        except Exception as ex:
            return {"line": r["line"], "inventory": r["inventory"], "objectId": ref, "outcome": "error", "error": f"{type(ex).__name__}: {str(ex)[:200]}",
                    "seconds": _trunc(clock() - t0, 3)}

    started = clock()
    queue = [r for r, _ in todo][:max_objects]
    beyond = len(todo) - len(queue)
    with ThreadPoolExecutor(max_workers=max(1, workers or WORKERS)) as pool:
        futures = []
        for r in queue:
            if deadline is not None and clock() >= deadline:
                state["stopped"] = "window"; break
            limiter.wait()
            futures.append(pool.submit(one, r))
        for fu in futures:
            res = fu.result(); results.append(res)
            o = res["outcome"]
            if o == "error":
                counts["errors"] += 1
            elif o == "already_in":
                skipped.append(res)
            else:
                counts[o] += 1
                counts["events_written"] += res["written"]; counts["events_present"] += res["present"]
                counts["photos_stored"] += res["photos"]
                counts["flagged"] += 1 if res["flag"] else 0
                counts["held"] += 1 if res["held"] else 0
                counts["without_photo"] += 1 if not res["photos"] else 0
            if progress and len(results) % 25 == 0:
                progress(len(results), len(queue))
    took = clock() - started
    done = sum(counts[k] for k in ("loaded", "completed", "unchanged"))
    late = sum(1 for x in results if x["outcome"] == "already_in")      # registered by someone else between the dry run and this object
    left = len(todo) - done - late
    out = {"version": VERSION, "batch": batch, "at": now_iso(), "counts": counts, "already_in": len(skipped), "planned": len(todo),
           "this_run": len(results), "left": left, "beyond_this_run": beyond, "stopped": state["stopped"],
           "seconds": _trunc(took, 1), "per_object_s": _trunc(took / len(results), 3) if results else None,
           "objects_per_s": _trunc(len(results) / took, 2) if results and took > 0 else None, "paced_s": _trunc(limiter.slept, 1),
           "ru_per_event": _trunc(sum(charges) / len(charges), 2) if charges else None, "rows": sorted(results, key=lambda x: x["line"]) + skipped}
    if progress:
        progress(len(results), len(queue))
    return out


LOAD_COLUMNS = ("line", "inventory", "objectId", "outcome", "photos", "flag", "held", "seconds", "error")


def load_csv(result: dict) -> bytes:
    buf = io.StringIO(); w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(LOAD_COLUMNS)
    for r in result["rows"]:
        w.writerow([r.get("line", ""), r.get("inventory", ""), r.get("objectId", ""), r.get("outcome", ""), r.get("photos", ""),
                    r.get("flag", ""), "yes" if r.get("held") else "", r.get("seconds", ""), r.get("error", "")])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# ----------------------------------------------------------------------------- proposals at scale: asked for at a pace, within a budget
def queue_proposals(store, actor: dict, written_by: str, now: datetime.datetime | None = None, daily_budget_usd: float | None = None,
                    cost_usd: float | None = None, max_backlog: int | None = None, per_run: int | None = None) -> dict:
    """Ask the assistants for the next bulk-loaded objects that have never been asked: oldest first, never more than max_backlog objects
    waiting for the agent host (so a curator's own request is not stuck behind thousands), never more a day than the budget allows at
    the measured cost a record. An object held by the content check (an instruction planted in its note) or withdrawn is left out."""
    now = (now or datetime.datetime.now(UTC)).astimezone(UTC)
    cost = cost_usd or COST_PER_RECORD_USD
    budget = daily_budget_usd if daily_budget_usd is not None else DAILY_BUDGET_USD
    max_backlog = max_backlog if max_backlog is not None else MAX_BACKLOG
    per_run = per_run or PER_RUN
    req, done, flags, gone, bulk = store.proposal_view()
    last_req: dict = {}; asked_today = 0; today = now.date().isoformat()
    for e in req:
        last_req[e["objectId"]] = max(last_req.get(e["objectId"], 0), int(e.get("seq") or 0))
        if (e.get("reason") == SOURCE) and str(e.get("ts") or "")[:10] == today:
            asked_today += 1
    last_done: dict = {}
    for e in done:
        last_done[e["objectId"]] = max(last_done.get(e["objectId"], 0), int(e.get("seq") or 0))
    backlog = sum(1 for o, s in last_req.items() if s > last_done.get(o, 0))
    held = set()
    for e in sorted(flags, key=lambda x: (x["objectId"], int(x.get("seq") or 0))):
        if e["type"] == "ContentFlagged" and any((f or {}).get("kind") == "prompt_attack" for f in e.get("flags") or []):
            held.add(e["objectId"])
        elif e["type"] == "ContentCleared":
            held.discard(e["objectId"])
    candidates = [b for b in sorted(bulk, key=lambda x: (str(x.get("ts") or ""), x["objectId"]))
                  if b["objectId"] not in last_req and b["objectId"] not in held and b["objectId"] not in gone]
    budget_room = max(0, int(Decimal(str(budget)) // Decimal(str(cost))) - asked_today) if cost > 0 else 0
    room = max(0, min(per_run, max_backlog - backlog, budget_room))
    queued = []
    for b in candidates[:room]:
        seq = store.next_seq(b["objectId"])
        ev = {"id": f"{b['objectId']}:{seq:04d}", "objectId": b["objectId"], "seq": seq, "type": "AssistantsRequested", "ts": now.isoformat(),
              "actor": actor, "payload": {"assistants": ["folio", "cachet", "trace"], "reason": SOURCE, "via": "bulk-queue",
                                          "batch": b.get("batch"), "cost_usd": cost}, "writtenBy": written_by}
        if store.create(ev) == "exists":                          # someone wrote that number first: the next one, once
            ev = {**ev, "seq": seq + 1, "id": f"{b['objectId']}:{seq + 1:04d}"}
            if store.create(ev) == "exists":
                continue
        queued.append(b["objectId"])
    return {"version": VERSION, "at": now.isoformat(), "queued": len(queued), "refs": queued, "backlog_before": backlog,
            "asked_today": asked_today + len(queued), "budget_usd_a_day": plain(budget), "cost_usd_a_record": cost,
            "spent_today_usd": float(Decimal(str(cost)) * (asked_today + len(queued))), "left": len(candidates) - len(queued),
            "held": len(held & {b["objectId"] for b in bulk}), "waiting_room": max(0, max_backlog - backlog)}


# ----------------------------------------------------------------------------- the event store (Cosmos DB) and the containers
class CosmosStore:
    """The event store as the engine needs it. `container` is an azure-cosmos ContainerProxy (the Workbench's own, or the job's)."""
    def __init__(self, container):
        self.c = container

    def _q(self, sql: str, params=None):
        return list(self.c.query_items(sql, parameters=params or [], enable_cross_partition_query=True))

    def registered(self) -> dict:
        out = {}
        for r in self._q("SELECT c.objectId, c.payload.inventory, c.payload.batch FROM c WHERE c.type = 'ObjectRegistered'"):
            if r.get("inventory"):
                out[inv_key(r["inventory"])] = {"objectId": r["objectId"], "batch": r.get("batch")}
        return out

    def create(self, event: dict):
        charge = []
        try:
            self.c.create_item(event, response_hook=lambda headers, _: charge.append(float(headers.get("x-ms-request-charge") or 0)))
        except Exception as ex:
            if "Conflict" in type(ex).__name__ or getattr(ex, "status_code", None) == 409:
                return "exists"
            raise
        return charge[0] if charge else "created"

    def events_of(self, object_id: str) -> list:
        return list(self.c.query_items("SELECT c.id, c.seq, c.type, c.payload FROM c WHERE c.objectId = @o", parameters=[{"name": "@o", "value": object_id}],
                                       partition_key=object_id))

    def get(self, event_id: str, object_id: str):
        try:
            return self.c.read_item(item=event_id, partition_key=object_id)
        except Exception:
            return None

    def next_seq(self, object_id: str) -> int:
        rows = list(self.c.query_items("SELECT VALUE MAX(c.seq) FROM c WHERE c.objectId = @o", parameters=[{"name": "@o", "value": object_id}],
                                       partition_key=object_id))
        return int((rows[0] if rows and rows[0] is not None else 0) or 0) + 1

    def proposal_view(self):
        req = [{"objectId": r["objectId"], "seq": r.get("seq"), "ts": r.get("ts"), "reason": r.get("reason")} for r in
               self._q("SELECT c.objectId, c.seq, c.ts, c.payload.reason FROM c WHERE c.type = 'AssistantsRequested'")]
        done = self._q("SELECT c.objectId, c.seq FROM c WHERE c.type IN ('MetadataProposed', 'AssistantsCompleted')")
        flags = self._q("SELECT c.objectId, c.seq, c.type, c.payload.flags FROM c WHERE c.type IN ('ContentFlagged', 'ContentCleared')")
        gone = {r["objectId"] for r in self._q("SELECT c.objectId FROM c WHERE c.type = 'Withdrawn'")}
        bulk = self._q("SELECT c.objectId, c.ts, c.payload.batch FROM c WHERE c.type = 'ObjectRegistered' AND c.payload.source = 'bulk-intake'")
        return req, done, flags, gone, bulk


class BlobImages:
    """The museum's images container (the photographs and their thumbnails)."""
    def __init__(self, container_client):
        self.cc = container_client
    def put(self, name: str, data: bytes, content_type: str) -> None:
        from azure.storage.blob import ContentSettings
        self.cc.upload_blob(name, data, overwrite=True, content_settings=ContentSettings(content_type=content_type))


class BlobBatch:
    """One batch in the private intake container: batches/<name>/ - export.csv, mapping.json (optional), photos/ or photos.zip, and
    the reports the engine writes back (dry-run.json, dry-run.csv, load-state.json, load-<UTC time>.csv)."""
    def __init__(self, container_client, name: str):
        self.cc, self.name, self.prefix = container_client, name, f"batches/{name}/"
    def get(self, rel: str) -> bytes | None:
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return self.cc.download_blob(self.prefix + rel).readall()
        except ResourceNotFoundError:
            return None
    def put(self, rel: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        from azure.storage.blob import ContentSettings
        self.cc.upload_blob(self.prefix + rel, data, overwrite=True, content_settings=ContentSettings(content_type=content_type))
    def put_stream(self, rel: str, stream, content_type: str = "application/octet-stream") -> None:
        from azure.storage.blob import ContentSettings
        self.cc.upload_blob(self.prefix + rel, stream, overwrite=True, content_settings=ContentSettings(content_type=content_type))
    def photos(self):
        from azure.core.exceptions import ResourceNotFoundError
        import tempfile
        try:
            dl = self.cc.download_blob(self.prefix + "photos.zip")
        except ResourceNotFoundError:
            return BlobPhotos(self.cc, self.prefix + "photos/")
        tmp = tempfile.NamedTemporaryFile(prefix="photos-", suffix=".zip", delete=False)   # a large zip goes to disk, never whole into memory
        with tmp:
            dl.readinto(tmp)
        return ZipPhotos(tmp.name)


class BlobPhotos:
    def __init__(self, cc, prefix: str):
        self.cc, self.prefix = cc, prefix
        self._sizes = {b.name[len(prefix):]: b.size for b in cc.list_blobs(name_starts_with=prefix) if not b.name.endswith("/")}
    def names(self) -> list[str]:
        return sorted(self._sizes)
    def size(self, name: str) -> int:
        return self._sizes[name]
    def read(self, name: str) -> bytes:
        return self.cc.download_blob(self.prefix + name).readall()


class DirBatch:
    """One batch in a folder: the same layout (the Import page without an intake container, the tests, an operator's own machine)."""
    def __init__(self, root: str, name: str):
        self.name, self.path = name, os.path.join(root, name)
        os.makedirs(self.path, exist_ok=True)
    def get(self, rel: str) -> bytes | None:
        p = os.path.join(self.path, rel)
        if not os.path.isfile(p):
            return None
        with open(p, "rb") as f:
            return f.read()
    def put(self, rel: str, data: bytes, content_type: str = "") -> None:
        with open(os.path.join(self.path, rel), "wb") as f:
            f.write(data)
    def put_stream(self, rel: str, stream, content_type: str = "") -> None:
        import shutil
        with open(os.path.join(self.path, rel), "wb") as f:
            shutil.copyfileobj(stream, f, 1024 * 1024)
    def photos(self):
        z = os.path.join(self.path, "photos.zip")
        if os.path.isfile(z):
            return ZipPhotos(z)
        return DirPhotos(os.path.join(self.path, "photos"))


# ----------------------------------------------------------------------------- one batch, start to end (the page and the job)
def run_dry(batch, registered: dict, photo_holder: str = "unknown", batch_rows: int | None = None, photo_credit: str = "",
            photo_licence: str = "") -> dict:
    data = batch.get("export.csv")
    if data is None:
        raise ExportError("no export.csv in the batch")
    mp = batch.get("mapping.json")
    mapping = load_mapping(json.loads(mp.decode("utf-8-sig")) if mp else None)
    rep = dry_run(data, mapping, batch.photos(), registered, batch.name, batch_rows, photo_holder, photo_credit, photo_licence)
    batch.put("dry-run.json", json.dumps(rep, ensure_ascii=False, default=str).encode("utf-8"), "application/json")
    batch.put("dry-run.csv", report_csv(rep), "text/csv")
    return rep


def dry_run_current(batch) -> dict:
    """The dry run of exactly the files in the batch now - the load refuses anything else (a dry run first, always)."""
    raw = batch.get("dry-run.json")
    if raw is None:
        raise ExportError("no dry run for this batch yet: run the dry run first")
    rep = json.loads(raw.decode("utf-8"))
    data = batch.get("export.csv") or b""
    if rep["file"]["sha256"] != sha256(data):
        raise ExportError("the export changed after the dry run: run the dry run again")
    mp = batch.get("mapping.json")
    mapping = load_mapping(json.loads(mp.decode("utf-8-sig")) if mp else None)
    if rep["mapping"]["sha256"] != sha256(json.dumps(mapping, sort_keys=True).encode()):
        raise ExportError("the mapping changed after the dry run: run the dry run again")
    return rep


def run_load(batch, store, images, screen, actor: dict, written_by: str, check_actor=None, confirmed_by: str = "",
             max_objects: int | None = None, hours: float | None = None, clock=time.monotonic, sleep=time.sleep, studio_credit: str = "") -> dict:
    rep = dry_run_current(batch)
    state = json.loads((batch.get("load-state.json") or b"{}").decode("utf-8") or "{}")
    started = clock()
    deadline = started + hours * 3600 if hours else None

    def progress(done, total):
        batch.put("load-state.json", json.dumps({**state, "running": True, "this_run_done": done, "this_run_total": total, "at": now_iso()}).encode(),
                  "application/json")
    res = load(rep, batch.photos(), store, images, screen, actor, batch.name, written_by, check_actor, max_objects=max_objects,
               deadline=deadline, clock=clock, sleep=sleep, progress=progress, studio_credit=studio_credit)
    runs = (state.get("runs") or []) + [{k: res[k] for k in ("at", "this_run", "left", "stopped", "seconds", "objects_per_s", "ru_per_event")} |
                                         {"counts": res["counts"], "confirmed_by": confirmed_by}]
    name = f"load-{res['at'][:19].replace(':', '').replace('-', '')}.csv"
    batch.put(name, load_csv(res), "text/csv")
    batch.put("load-state.json", json.dumps({"running": False, "runs": runs, "left": res["left"], "planned": res["planned"],
                                             "already_in": res["already_in"], "done": res["left"] == 0 and res["counts"]["errors"] == 0,
                                             "at": res["at"], "last_report": name}).encode(), "application/json")
    return res


def duration_text(seconds) -> str:
    """'1 h 23 min 20 s' - whole seconds, cut (never rounded up)."""
    s = int(math.floor(float(seconds or 0)))
    h, rest = divmod(s, 3600); m, sec = divmod(rest, 60)
    parts = ([f"{h} h"] if h else []) + ([f"{m} min"] if m else []) + ([f"{sec} s"] if sec or not (h or m) else [])
    return " ".join(parts)


def summary_lines(kind: str, res: dict) -> list[str]:
    """The lines the job prints (Container Apps keeps them in the logs) - and the page shows the same figures."""
    if kind == "dry-run":
        c = res["counts"]
        return [f"DRY RUN {res['batch']}: {c['rows_read']} rows read, {c['ok']} to load, {c['refused']} refused {c['refused_by_reason']}",
                f"  photographs: {c['photos_matched']} matched on {c['objects_with_photo']} objects, {c['objects_without_photo']} objects without one, "
                f"{c['photos_unmatched']} files match no row",
                f"  dates: {c['dates_understood']} understood, {c['dates_text_only']} kept as text only; makers {c['makers_by_qualifier']}",
                f"  personal data: {len(res['personal_data'])} column flag(s); runs needed at {res['plan']['batch_rows']} a run: {res['plan']['runs']}"]
    if kind == "load":
        c = res["counts"]
        return [f"LOAD {res['batch']}: {c['loaded']} loaded, {c['completed']} completed, {c['unchanged']} already complete, {c['errors']} errors; "
                f"{res['already_in']} already in the collection; {res['left']} left" + (f" (stopped: {res['stopped']})" if res["stopped"] else ""),
                f"  {res['objects_per_s']} objects a second, {res['per_object_s']} s an object, {res['ru_per_event']} RU an event; "
                f"{c['photos_stored']} photographs; {c['flagged']} flagged by the content check"]
    return [f"PROPOSALS: {res['queued']} asked for; {res['left']} waiting; backlog {res['backlog_before']}; today {res['asked_today']} "
            f"(${res['spent_today_usd']} of ${res['budget_usd_a_day']})"]


# ----------------------------------------------------------------------------- the intake job: python -m app.bulk_intake <command> --batch <name>
def _job_clients():
    """The job's own identity (AZURE_CLIENT_ID): the event store, the images container, the intake container."""
    from azure.identity import DefaultAzureCredential
    from azure.cosmos import CosmosClient
    from azure.storage.blob import ContainerClient
    cid = os.environ.get("AZURE_CLIENT_ID")
    cred = DefaultAzureCredential(managed_identity_client_id=cid) if cid else DefaultAzureCredential()
    store = CosmosStore(CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=cred).get_database_client(os.environ.get("COSMOS_DATABASE", "museum"))
                        .get_container_client(os.environ.get("COSMOS_CONTAINER", "events")))
    images = BlobImages(ContainerClient(os.environ["IMAGES_ACCOUNT_URL"], os.environ.get("IMAGES_CONTAINER", "images"), credential=cred))
    intake = ContainerClient(os.environ.get("INTAKE_ACCOUNT_URL") or os.environ["IMAGES_ACCOUNT_URL"], os.environ.get("INTAKE_CONTAINER", "intake"),
                             credential=cred)
    return store, images, intake, cred


JOB_ACTOR = {"type": "service", "id": "bulk-intake", "display": "Bulk intake"}


def main(argv=None, deps=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="python -m app.bulk_intake", description="Bulk intake: dry run, load, proposals (docs/bulk-intake.md)")
    ap.add_argument("command", choices=["dry-run", "load", "propose", "status"])
    ap.add_argument("--batch", default="", help="the batch's folder in the intake container: batches/<name>/")
    ap.add_argument("--by", default="", help="load: who confirmed the batch (recorded on every event)")
    ap.add_argument("--photo-holder", default="unknown", choices=PHOTO_HOLDERS, help="dry-run: who holds the photographs' rights")
    ap.add_argument("--photo-credit", default="", help="dry-run: the credit for every photograph (a column in the export wins)")
    ap.add_argument("--photo-licence", default="", help="dry-run: the licence for every photograph (a column in the export wins)")
    ap.add_argument("--max-rows", type=int, default=0, help=f"load: objects this run (default BULK_BATCH_ROWS = {BATCH_ROWS})")
    ap.add_argument("--hours", type=float, default=0, help="load: stop starting objects after this many hours (the job's window)")
    a = ap.parse_args(argv)
    store, images, intake, cred = (deps or {}).get("clients") or _job_clients()
    batch = (deps or {}).get("batch") or (BlobBatch(intake, a.batch) if a.batch else None)
    written_by = f"bulk-intake job {VERSION}"
    if a.command == "propose":
        res = queue_proposals(store, JOB_ACTOR, written_by)
        print("\n".join(summary_lines("propose", res)), flush=True); return 0
    if batch is None or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", a.batch or getattr(batch, "name", "")):
        print("BULK INTAKE: --batch <name> is required (letters, digits, '.', '_' and '-')", flush=True); return 2
    try:
        if a.command == "dry-run":
            if a.photo_holder == "open_licence" and not any(k in a.photo_licence.lower() for k in OPEN_WORDS):
                print("BULK INTAKE: --photo-holder open_licence needs --photo-licence naming the open licence", flush=True); return 2
            res = run_dry(batch, store.registered(), a.photo_holder, photo_credit=a.photo_credit, photo_licence=a.photo_licence)
            print("\n".join(summary_lines("dry-run", res)), flush=True); return 0
        if a.command == "status":
            st = json.loads((batch.get("load-state.json") or b"{}").decode("utf-8") or "{}")
            print(f"STATUS {batch.name}: " + json.dumps({k: st.get(k) for k in ("running", "planned", "left", "already_in", "done", "at")}), flush=True)
            return 0
        if not a.by.strip():
            print("BULK INTAKE: load needs --by <the person who confirmed the batch>", flush=True); return 2
        try:
            from . import content_check as CC
        except (ImportError, KeyError):
            import content_check as CC
        actor = {**JOB_ACTOR, "on_behalf_of": a.by.strip()}
        post = (deps or {}).get("post") or retrying_post(cred)
        window = os.environ.get("BULK_JOB_HOURS", "").strip()             # the job's replica timeout: stop starting objects 15 min before it
        hours = a.hours or (max(0.25, float(window) - 0.25) if window else None)
        res = run_load(batch, store, images, lambda rec, note, img: CC.screen(rec, note, img, post=post), actor, written_by,
                       {**CC.ACTOR, "on_behalf_of": a.by.strip()}, a.by.strip(), a.max_rows or None, hours,
                       studio_credit=os.environ.get("MUSEUM_STUDIO_CREDIT", ""))
        print("\n".join(summary_lines("load", res)), flush=True)
        return 0 if res["counts"]["errors"] == 0 else 1
    except ExportError as ex:
        print(f"BULK INTAKE STOPPED: {ex}", flush=True); return 2


if __name__ == "__main__":
    raise SystemExit(main())
