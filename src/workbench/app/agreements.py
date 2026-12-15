"""agreements.py - Lantern (the museum scenario, MNAR) - the signed agreement of a loan's terms or of a partnership: the PDF
uploaded, its link, or both (Workbench v5.41.3, unit 48; Alex, 20 Oct 2026, 17:40: "Upload, or link").

Pure rules, no FastAPI and no Azure SDK at import, so they are tested offline (tests/test_loan_agreement.py). main.py reads the
form and calls these; storage is reached through a small adapter (AzureBlobs over the documents container in the app, a fake in
the tests).

  The file      a PDF, recognised by its content - the PDF signature at its very start and the end-of-file marker at its end
                (PDF_HEAD, PDF_TAIL below) - never by its name; MAX_BYTES at most; one per record (LoanTermsRecorded,
                PartnershipRecorded). A second upload is a new record with a new file: the first file stays where it is, and so
                does the record that names it.
  Where         the private 'documents' container of the museum's storage account: identity-only, no shared key, never public,
                never in an index. The name is made here, never taken from the browser - <kind>/<key>/<UTC time>-<SHA-256, 12>.pdf
                - and written with overwrite off, so a stored agreement is never replaced.
  The ledger    agreement_file = {path, bytes, sha256, md5, name, content_type, uploaded_by, uploaded_at, version}, beside
                agreement_url (kept, unchanged). Recording the terms again without a new file carries the last file forward.
  Reading it    signed-in staff in the loan roles only (main.py LANE_ROLES['loan_doc']): no session -> 404, another role -> 403.
                Served as an attachment with a safe name, nosniff, never cached. Each download recomputes the SHA-256: a file
                that no longer matches its fingerprint is not served, and the page says so.
"""
from __future__ import annotations

import base64
import hashlib
import re
import unicodedata
import urllib.parse

VERSION = "agreements-v1.0-2026-10-20"
CONTAINER = "documents"
MAX_BYTES = 20_000_000                    # 20 MB, the Workbench's other upload limit (main.py SOURCE_UPLOAD_MAX)
REQUEST_MARGIN = 1_000_000                # the form's other fields; a request longer than MAX_BYTES + this is refused unread
CONTENT_TYPE = "application/pdf"
PDF_HEAD = b"%PDF-"
PDF_TAIL = b"%%EOF"
TAIL_WINDOW = 4096                        # a PDF ends with %%EOF; a little padding after it is tolerated
KINDS = ("loans", "partnerships")
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
STATES = ("ok", "changed", "missing", "unknown")


# ---------------------------------------------------------------- the file
def check_pdf(data: bytes) -> str | None:
    """None when the bytes are a PDF within the limit, else the i18n key of what is wrong. Never the name: a text file renamed
    .pdf is refused, and so is a PDF cut short in transit (no %%EOF at its end)."""
    if not data:
        return "agreement.err.empty"
    if len(data) > MAX_BYTES:
        return "agreement.err.size"
    if not data.startswith(PDF_HEAD) or PDF_TAIL not in data[-TAIL_WINDOW:]:
        return "agreement.err.type"
    return None


def too_long(content_length) -> bool:
    """A request whose declared length is beyond one agreement and its form is refused before it is read."""
    try:
        return int(content_length or 0) > MAX_BYTES + REQUEST_MARGIN
    except (TypeError, ValueError):
        return False


def fingerprints(data: bytes) -> tuple[str, str]:
    """(SHA-256 in hex: the fingerprint the ledger keeps; MD5 in base64: what storage records, for the page's quick check)."""
    return hashlib.sha256(data).hexdigest(), base64.b64encode(hashlib.md5(data).digest()).decode("ascii")


def clean_name(original) -> str:
    """The file's own name as the person's browser sent it, kept for the record: no folder (some browsers send C:\\fakepath\\...),
    no control character, NFC, 200 characters at most; 'agreement.pdf' when nothing is left."""
    s = unicodedata.normalize("NFC", str(original or "")).replace("\\", "/").split("/")[-1]
    s = "".join(ch for ch in s if unicodedata.category(ch)[0] != "C").strip().strip(".")
    return s[:200] or "agreement.pdf"


def blob_name(kind: str, key: str, seq: int | None, sha256: str, stamp: str) -> str:
    """Where the file is kept. Every part is made here; a key the pattern does not allow is written in hex, never as typed."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    k = key if _KEY.fullmatch(str(key or "")) else "x" + str(key or "").encode("utf-8").hex()[:96]
    st = (re.sub(r"[^0-9T]", "", str(stamp or "")[:26]) or "0") + "Z"     # 2026-10-20T16:45:12.123456+00:00 -> 20261020T164512123456Z
    middle = f"{k}/request-{int(seq)}" if kind == "loans" else k
    return f"{kind}/{middle}/{st}-{sha256[:12]}.pdf"


def file_record(path: str, data_len: int, sha256: str, md5_b64: str, original, user: dict, now: str, version: int) -> dict:
    """What the ledger keeps about the stored file (agreement_file on LoanTermsRecorded and PartnershipRecorded)."""
    return {"path": path, "bytes": int(data_len), "sha256": sha256, "md5": md5_b64, "name": clean_name(original),
            "content_type": CONTENT_TYPE, "uploaded_by": {"id": (user or {}).get("upn"), "display": (user or {}).get("name")},
            "uploaded_at": now, "version": int(version)}


def next_version(previous: dict | None) -> int:
    return int((previous or {}).get("version") or 0) + 1


def receive(store, kind: str, key: str, seq: int | None, data: bytes, original, user: dict, now: str, previous: dict | None):
    """The upload: checked, fingerprinted, written once under its own name. Returns (agreement_file, None) or (None, i18n key)."""
    err = check_pdf(data)
    if err:
        return None, err
    sha, md5 = fingerprints(data)
    path = blob_name(kind, key, seq, sha, now)
    try:
        store.put(path, data, md5, content_disposition(clean_name(original)))
    except Exception:
        return None, "agreement.err.store"
    return file_record(path, len(data), sha, md5, original, user, now, next_version(previous)), None


# ---------------------------------------------------------------- versions
def versions(events) -> list[dict]:
    """Every distinct file among the records (each record names one, or carries the last forward), the newest version first."""
    seen: dict = {}
    for e in events or []:
        f = (e or {}).get("agreement_file")
        if isinstance(f, dict) and f.get("path") and f["path"] not in seen:
            seen[f["path"]] = f
    return sorted(seen.values(), key=lambda f: (int(f.get("version") or 0), str(f.get("uploaded_at") or "")), reverse=True)


def pick(files: list[dict], v) -> dict | None:
    """The file asked for: version v, or the newest when v is 0 or absent."""
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        return None
    if not files:
        return None
    if n <= 0:
        return files[0]
    return next((f for f in files if int(f.get("version") or 0) == n), None)


# ---------------------------------------------------------------- reading it
def access(user: dict | None, allowed: bool) -> int | None:
    """None when this person may download agreements; 404 without a session (nothing is said about what exists); 403 for a
    signed-in person whose role does not work with loans."""
    if not user:
        return 404
    return None if allowed else 403


def _ascii_name(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    stem = re.sub(r"\.pdf$", "", s, flags=re.I)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip("-._")[:100]
    return (stem or "agreement") + ".pdf"


def content_disposition(name: str) -> str:
    """An attachment, never shown inline: an ASCII name every browser accepts, and the real name (UTF-8) for those that read it."""
    safe = clean_name(name)
    if not safe.lower().endswith(".pdf"):
        safe += ".pdf"
    return f"attachment; filename=\"{_ascii_name(safe)}\"; filename*=UTF-8''{urllib.parse.quote(safe, safe='')}"


def download_headers(rec: dict) -> dict:
    return {"Content-Type": CONTENT_TYPE, "Content-Disposition": content_disposition(rec.get("name") or "agreement.pdf"),
            "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'; sandbox; frame-ancestors 'none'"}


def fetch(store, rec: dict) -> tuple[int, dict, bytes, str]:
    """(status, headers, body, state). 200 with the file when it is there and still matches its SHA-256; 404 when storage no
    longer has it; 409 when it does not match its fingerprint - such a file is never served as the signed agreement."""
    plain = {"Content-Type": "text/plain; charset=utf-8", "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    data = store.get(rec.get("path") or "")
    if data is None:
        return 404, plain, b"", "missing"
    if hashlib.sha256(data).hexdigest() != rec.get("sha256"):
        return 409, plain, b"", "changed"
    return 200, download_headers(rec), data, "ok"


def state(store, rec: dict) -> str:
    """The page's quick check, without reading the file: storage's size and MD5 against the record. 'unknown' when storage does
    not answer - the page then says nothing, rather than something untrue."""
    try:
        head = store.head(rec.get("path") or "")
    except Exception:
        return "unknown"
    if head is None:
        return "missing"
    if int(head.get("size") or -1) != int(rec.get("bytes") or -2):
        return "changed"
    if rec.get("md5") and head.get("md5") and head["md5"] != rec["md5"]:
        return "changed"
    return "ok"


def size_text(n, lang: str) -> str:
    """'245 KB' / '245 Ko', '12.3 MB' / '12,3 Mo', '980 bytes' / '980 octets' - always rounded down, a file is never shown bigger."""
    n = int(n or 0)
    nb = "\u00a0"
    if n < 1000:
        return f"{n} bytes" if lang == "en" else f"{n}{nb}octets"
    if n < 1_000_000:
        return f"{n // 1000} KB" if lang == "en" else f"{n // 1000}{nb}Ko"
    whole, tenth = divmod(n // 100_000, 10)
    return f"{whole}.{tenth} MB" if lang == "en" else f"{whole},{tenth}{nb}Mo"


# ---------------------------------------------------------------- storage
class AzureBlobs:
    """The documents container, through azure.storage.blob (the Workbench's own identity; no key, no SAS)."""

    def __init__(self, container_client):
        self.cc = container_client

    def put(self, name: str, data: bytes, md5_b64: str, disposition: str) -> None:
        from azure.storage.blob import ContentSettings
        self.cc.upload_blob(name, data, overwrite=False, content_settings=ContentSettings(
            content_type=CONTENT_TYPE, content_disposition=disposition, content_md5=bytearray(base64.b64decode(md5_b64))))

    def head(self, name: str) -> dict | None:
        from azure.core.exceptions import ResourceNotFoundError
        try:
            p = self.cc.get_blob_client(name).get_blob_properties()
        except ResourceNotFoundError:
            return None
        md5 = p.content_settings.content_md5 if p.content_settings else None
        return {"size": p.size, "md5": base64.b64encode(bytes(md5)).decode("ascii") if md5 else None}

    def get(self, name: str) -> bytes | None:
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return self.cc.get_blob_client(name).download_blob().readall()
        except ResourceNotFoundError:
            return None
