"""content_check.py - the content check at intake. Workbench v5.38.

When a record is saved at intake, Azure AI Content Safety screens it - the same service (and the same resource) that screens
visitors' questions for the guide:
  text      the record's own words (title, author, inscriptions, description ...) - harm categories, four severity levels
  image     the photograph, when one is attached - harm categories
  note      the archive note, through Prompt Shields' document analysis - an instruction planted for the assistants
A hit is a FLAG, never a refusal: the record is registered as typed, a ContentFlagged event says what was found, and the publishing
sequence publishes nothing while a flag is open (publishing.py rule 4, built 1 Oct). A curator reads it and clears it with a reason
(ContentCleared) - "it flags, a person decides" (how-it-works 6b). A museum holds nudes and battle scenes on purpose, so the default
thresholds flag only the top severity of sexual or violent imagery and medium hate or self-harm (INTAKE_SCREEN_THRESHOLDS changes them).

Fails closed: when the check is configured but cannot run (service down, no role), the result is 'unavailable' and is flagged too,
so an unscreened record waits for a person instead of reaching the public. Not configured (no CONTENT_SAFETY_ENDPOINT) = 'off',
recorded on the record's import event so the gap is visible; the production templates set the endpoint (infra/bicep).
Settings: CONTENT_SAFETY_ENDPOINT · INTAKE_SCREEN_THRESHOLDS (e.g. "Hate:4,SelfHarm:4,Sexual:6,Violence:6") · INTAKE_SCREEN_TIMEOUT_S.
Every call goes by the app's managed identity (Cognitive Services User on the resource; role-assignments.ps1 grants it to id-agents).
"""
from __future__ import annotations
import base64, json, os

VERSION = "content-check-v1.0-2026-10-16"
API_VERSION = "2024-09-01"            # GA for text:analyze, image:analyze and text:shieldPrompt (the guide uses the same for Prompt Shields)
CATEGORIES = ("Hate", "SelfHarm", "Sexual", "Violence")
DEFAULT_THRESHOLDS = {"Hate": 4, "SelfHarm": 4, "Sexual": 6, "Violence": 6}
ACTOR = {"type": "service", "id": "content-check", "display": "Content check (Azure AI Content Safety)"}
TEXT_FIELDS = ("title", "author", "date", "domain", "denomination", "technique", "inscription", "inscriptions", "description",
               "subject", "keywords", "history", "provenance")
MAX_TEXT = 10000                      # the service's limit for one text:analyze call
MAX_IMAGE = 4 * 1024 * 1024           # 4 MB: a larger photograph is screened from its thumbnail (the caller passes it)


def thresholds(spec: str | None = None) -> dict:
    """INTAKE_SCREEN_THRESHOLDS ("Hate:4,Sexual:6") over the defaults; an unknown category or a bad number is ignored."""
    out = dict(DEFAULT_THRESHOLDS)
    spec = os.environ.get("INTAKE_SCREEN_THRESHOLDS", "") if spec is None else spec
    for part in (spec or "").split(","):
        if ":" not in part:
            continue
        k, v = (x.strip() for x in part.split(":", 1))
        if k in out and v.isdigit() and int(v) in (0, 2, 4, 6):
            out[k] = int(v)
    return out


def record_text(record: dict) -> str:
    """The record's own words, in a fixed order, one per line."""
    parts = []
    for k in TEXT_FIELDS:
        v = record.get(k)
        if isinstance(v, list):
            v = " ; ".join(str(x) for x in v if x)
        if v:
            parts.append(str(v).strip())
    return "\n".join(parts)[:MAX_TEXT]


def _http(endpoint: str, path: str, body: dict, timeout: float, credential=None) -> dict:
    """POST to the service with the app's identity; raises on any failure (the caller turns it into 'unavailable')."""
    import urllib.request
    if credential is None:
        from azure.identity import DefaultAzureCredential
        credential = DefaultAzureCredential()
    tok = credential.get_token("https://cognitiveservices.azure.com/.default").token
    req = urllib.request.Request(f"{endpoint.rstrip('/')}/contentsafety/{path}?api-version={API_VERSION}",
                                 data=json.dumps(body).encode("utf-8"),
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _harm_flags(where: str, analysis: dict, limits: dict) -> list:
    flags = []
    for c in analysis.get("categoriesAnalysis") or []:
        cat, sev = c.get("category"), int(c.get("severity") or 0)
        if cat in limits and sev >= limits[cat]:
            flags.append({"kind": "harm", "where": where, "category": cat, "severity": sev, "threshold": limits[cat]})
    return flags


def screen(record: dict, archive_note: str = "", image: bytes | None = None, endpoint: str | None = None,
           post=None, limits: dict | None = None, credential=None) -> dict:
    """Screen one record at intake. Returns {status, flags, checked, service, version, error}:
    status 'clear' (screened, nothing found) · 'flagged' (one or more flags) · 'unavailable' (configured but a call failed -
    flagged by the caller, fails closed) · 'off' (CONTENT_SAFETY_ENDPOINT not set). `post(endpoint, path, body, timeout)` is the
    transport (tests pass a stand-in; the default calls the service with the app's identity)."""
    endpoint = (os.environ.get("CONTENT_SAFETY_ENDPOINT", "") if endpoint is None else endpoint).strip()
    base = {"service": "azure-ai-content-safety", "version": VERSION, "api_version": API_VERSION}
    if not endpoint:
        return {**base, "status": "off", "flags": [], "checked": [], "error": None}
    post = post or (lambda ep, path, body, to: _http(ep, path, body, to, credential))
    limits = limits or thresholds()
    timeout = float(os.environ.get("INTAKE_SCREEN_TIMEOUT_S", "10") or 10)
    flags, checked, errors = [], [], []
    text = record_text(record)
    if text:
        try:
            a = post(endpoint, "text:analyze", {"text": text, "categories": list(CATEGORIES), "outputType": "FourSeverityLevels"}, timeout)
            flags += _harm_flags("text", a, limits); checked.append("text")
        except Exception as ex:
            errors.append(f"text: {type(ex).__name__}")
    if image:
        try:
            a = post(endpoint, "image:analyze", {"image": {"content": base64.b64encode(image[:MAX_IMAGE]).decode("ascii")},
                                                  "categories": list(CATEGORIES), "outputType": "FourSeverityLevels"}, timeout)
            flags += _harm_flags("image", a, limits); checked.append("image")
        except Exception as ex:
            errors.append(f"image: {type(ex).__name__}")
    note = (archive_note or "").strip()
    if note:
        try:
            a = post(endpoint, "text:shieldPrompt", {"userPrompt": "", "documents": [note[:MAX_TEXT]]}, timeout)
            docs = a.get("documentsAnalysis") or []
            if any(d.get("attackDetected") for d in docs):
                flags.append({"kind": "prompt_attack", "where": "archive_note", "category": "Prompt Shields", "severity": None, "threshold": None})
            checked.append("archive_note")
        except Exception as ex:
            errors.append(f"archive_note: {type(ex).__name__}")
    if errors:
        status = "unavailable"
    elif flags:
        status = "flagged"
    else:
        status = "clear"
    return {**base, "status": status, "flags": flags, "checked": checked, "error": "; ".join(errors) or None}


def needs_flag(result: dict) -> bool:
    """A ContentFlagged event is written for a hit, and for a check that could not run (fails closed)."""
    return result.get("status") in ("flagged", "unavailable")


def holds_assistants(result: dict) -> bool:
    """A planted instruction in the archive note: the assistants are not asked until a curator has cleared the record."""
    return any(f.get("kind") == "prompt_attack" for f in result.get("flags") or [])
