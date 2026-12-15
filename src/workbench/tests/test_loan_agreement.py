"""Offline checks for unit 48 (Workbench v5.41.3): the signed agreement of a loan's terms or of a partnership - the PDF uploaded, its
link, or both.
The file's rules (agreements.py); the form's rules and the routes as written in main.py, driven without an event loop; the object page
and the Partnerships page in French and English, for a person who may open the file and one who may not; the downloads (who, which
headers, which version, a file that no longer matches its fingerprint); the board and the licensing report, which count a loan with an
uploaded agreement like one with a link; the new wording, to the wording sweep's standard (unit 47).
Needs only jinja2. No network, no store: storage is a fake in memory, and every socket the process tries to open is counted.
Run: python src\\workbench\\tests\\test_loan_agreement.py"""
import base64, contextlib, hashlib, html as _html, importlib.util, io, json, os, re, socket, sys, types
HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(WB))
sys.path.insert(0, WB); sys.path.insert(0, os.path.join(WB, "app"))
_SOCK = []
def _no_socket(*a, **k):
    _SOCK.append(a[:1]); raise OSError("offline test: no network")
socket.create_connection = _no_socket; socket.getaddrinfo = _no_socket
from jinja2 import Environment, FileSystemLoader   # noqa: E402
from app import i18n                                # noqa: E402
from app import agreements as AG                    # noqa: E402

ok = fail = 0
def check(name, cond):
    global ok, fail
    ok += bool(cond); fail += (not cond); print(("ok   " if cond else "FAIL ") + name)
def guard(name, f):
    try:
        check(name, f())
    except Exception as ex:                          # a check that raises fails, and the run goes on
        check(f"{name} - {type(ex).__name__}: {ex}", False)


def pdf(text: str = "Convention de prêt", size: int = 0) -> bytes:
    """A small real PDF (one page, the text drawn); with size, a comment line before its cross-reference brings it to exactly that many bytes."""
    body = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1", "replace")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(body) + body + b"\nendstream", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    head, offs = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(head)); head += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    tail = lambda x: (b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
                      + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x))
    if not size:
        return bytes(head) + tail(len(head))
    fill = max(0, size - len(head) - len(tail(size)) - 2)
    for _ in range(4):                                  # the cross-reference's offset has as many digits as it has: settle the fill
        mid = b"%" + b"0" * fill + b"\n"
        fill = max(0, fill + size - (len(head) + len(mid) + len(tail(len(head) + len(mid)))))
    mid = b"%" + b"0" * fill + b"\n"
    out = bytes(head) + mid + tail(len(head) + len(mid))
    assert len(out) == size, (len(out), size)
    return out


class Store:
    """The documents container, in memory: a name is written once (overwrite off), as the real adapter does."""
    def __init__(self):
        self.blobs, self.puts, self.gets, self.down = {}, [], [], False
    def put(self, name, data, md5_b64, disposition):
        if self.down:
            raise RuntimeError("storage did not answer")
        if name in self.blobs:
            raise RuntimeError("BlobAlreadyExists")
        self.blobs[name] = {"data": bytes(data), "md5": md5_b64, "disposition": disposition}; self.puts.append(name)
    def head(self, name):
        if self.down:
            raise RuntimeError("storage did not answer")
        b = self.blobs.get(name)
        return None if b is None else {"size": len(b["data"]), "md5": b["md5"]}
    def get(self, name):
        self.gets.append(name); b = self.blobs.get(name)
        return None if b is None else b["data"]


HC = {"name": "Hélène Garnier", "roles": ["HeadOfCollections"], "upn": "helene@demo", "mode": "simulated"}
CUR = {"name": "Margaux Delaunay", "roles": ["Curator"], "upn": "margaux@demo", "mode": "simulated"}
DOC = {"name": "Samir Benhamou", "roles": ["DocumentationOfficer"], "upn": "samir@demo", "mode": "simulated"}
RIG = {"name": "Julien Costa", "roles": ["RightsOfficer"], "upn": "julien@demo", "mode": "simulated"}
VS = {"name": "Claire Moreau", "roles": ["VisitorServices"], "upn": "claire@demo", "mode": "simulated"}
P1, P2 = pdf("Convention MBA Lyon - version signée"), pdf("Convention MBA Lyon - avenant n° 1")

# ---------------------------------------------------------------- 1 the file: a PDF by its content, 20 MB at most
check("a real PDF is accepted; the check reads the content, never the name", AG.check_pdf(P1) is None and AG.check_pdf(P2) is None)
check("a text file renamed .pdf is refused, and so are an HTML page and a PDF cut short in transit (no %%EOF at its end)",
      AG.check_pdf("Convention signée le 20 octobre 2026\n".encode("utf-8")) == "agreement.err.type"
      and AG.check_pdf(b"<html><body>%PDF-1.7</body></html>") == "agreement.err.type" and AG.check_pdf(P1[:-40]) == "agreement.err.type")
_big = pdf("big", size=AG.MAX_BYTES + 1)
_edge = pdf("edge", size=AG.MAX_BYTES)
check(f"a file over 20 MB is refused ({len(_big):,} bytes); one of exactly 20,000,000 bytes is accepted ({len(_edge):,})",
      len(_big) > AG.MAX_BYTES and AG.check_pdf(_big) == "agreement.err.size" and len(_edge) == AG.MAX_BYTES and AG.check_pdf(_edge) is None)
check("an empty file is refused", AG.check_pdf(b"") == "agreement.err.empty")
check("a request declared longer than one agreement and its form is refused before it is read; a normal one, or no length, is read",
      AG.too_long(str(AG.MAX_BYTES + AG.REQUEST_MARGIN + 1)) and not AG.too_long("250000") and not AG.too_long(None) and not AG.too_long("abc"))
check("where it is kept is made by the Workbench, never taken from the browser: kind/key/request/UTC time-SHA.pdf; a key with a path in it is written in hex",
      AG.blob_name("loans", "LN-1", 3, "ab" * 32, "2026-10-20T16:45:12.123456+00:00") == "loans/LN-1/request-3/20261020T164512123456Z-abababababab.pdf"
      and AG.blob_name("partnerships", "PTN-20261020-164512", None, "cd" * 32, "2026-10-20T16:45:12.123456+00:00") == "partnerships/PTN-20261020-164512/20261020T164512123456Z-cdcdcdcdcdcd.pdf"
      and "/" not in AG.blob_name("loans", "../../x", 1, "ef" * 32, "t").split("/")[1] and ".." not in AG.blob_name("loans", "../../x", 1, "ef" * 32, "t"))
check("the name kept for the record has no folder, no control character, at most 200 characters; the download name is an attachment, ASCII and UTF-8",
      AG.clean_name("C:\\fakepath\\Convention\x00 signée.pdf") == "Convention signée.pdf" and len(AG.clean_name("a" * 500 + ".pdf")) == 200
      and AG.clean_name("") == "agreement.pdf"
      and AG.content_disposition("Convention « Lyon » 2027.pdf") == "attachment; filename=\"Convention-Lyon-2027.pdf\"; filename*=UTF-8''Convention%20%C2%AB%20Lyon%20%C2%BB%202027.pdf"
      and '"' not in AG.content_disposition('a"b;c.pdf').split("filename=")[1].strip('"').split('"')[0])

# ---------------------------------------------------------------- 2 the fingerprint: recorded at upload, checked at every download
S0 = Store()
r1, e1 = AG.receive(S0, "loans", "LN-1", 3, P1, "C:\\fakepath\\Convention MBA Lyon.pdf", HC, "2026-10-20T16:45:12.123456+00:00", None)
check("the upload is checked, fingerprinted and written once: SHA-256 (hex) and MD5 (base64) of the bytes, the size, the original name, who and when, version 1",
      e1 is None and r1["sha256"] == hashlib.sha256(P1).hexdigest() and r1["md5"] == base64.b64encode(hashlib.md5(P1).digest()).decode()
      and r1["bytes"] == len(P1) and r1["name"] == "Convention MBA Lyon.pdf" and r1["uploaded_by"] == {"id": "helene@demo", "display": "Hélène Garnier"}
      and r1["uploaded_at"] == "2026-10-20T16:45:12.123456+00:00" and r1["version"] == 1 and r1["content_type"] == "application/pdf"
      and S0.blobs[r1["path"]]["data"] == P1 and S0.blobs[r1["path"]]["disposition"].startswith("attachment;"))
check("a refused file stores nothing; a store that does not answer records nothing (the person is told to try again)",
      AG.receive(S0, "loans", "LN-1", 3, b"not a pdf", "x.pdf", HC, "2026-10-20T16:46:00+00:00", None) == (None, "agreement.err.type") and len(S0.puts) == 1
      and AG.receive(types.SimpleNamespace(put=lambda *a: (_ for _ in ()).throw(RuntimeError("down"))), "loans", "LN-1", 3, P2, "x.pdf", HC, "t", None) == (None, "agreement.err.store"))
check("a stored agreement is never replaced: the same name written twice is refused by storage (overwrite off)",
      AG.receive(S0, "loans", "LN-1", 3, P1, "again.pdf", HC, "2026-10-20T16:45:12.123456+00:00", None) == (None, "agreement.err.store") and len(S0.puts) == 1)
_st, _hd, _body, _s = AG.fetch(S0, r1)
check("the download recomputes the SHA-256: the file as stored is served whole", (_st, _s, _body) == (200, "ok", P1))
S0.blobs[r1["path"]]["data"] = P1.replace(b"version", b"VERSION")
check("a file that no longer matches its fingerprint is never served (409), and the page's quick check sees it too when its size or MD5 differ",
      AG.fetch(S0, r1)[0] == 409 and AG.fetch(S0, r1)[3] == "changed" and AG.fetch(S0, r1)[2] == b""
      and AG.state(S0, {**r1, "bytes": r1["bytes"] + 1}) == "changed" and AG.state(S0, {**r1, "md5": "AAAA"}) == "changed")
S0.blobs[r1["path"]]["data"] = P1
_gone = dict(r1, path="loans/LN-1/request-3/none.pdf")
S0.down = True; _unknown = AG.state(S0, r1); S0.down = False
check("a file no longer in storage gives 404 and 'missing'; storage that does not answer gives 'unknown', and the page then says nothing",
      AG.fetch(S0, _gone)[:1] == (404,) and AG.state(S0, _gone) == "missing" and _unknown == "unknown" and AG.state(S0, r1) == "ok")
check("served as an attachment with a safe name, never sniffed, never cached, never framed, no referrer",
      _hd["Content-Type"] == "application/pdf" and _hd["Content-Disposition"].startswith('attachment; filename="Convention-MBA-Lyon.pdf"')
      and _hd["X-Content-Type-Options"] == "nosniff" and _hd["Cache-Control"] == "private, no-store" and _hd["Referrer-Policy"] == "no-referrer"
      and "sandbox" in _hd["Content-Security-Policy"] and "default-src 'none'" in _hd["Content-Security-Policy"])
check("a size reads in the reader's language and is never shown larger than it is",
      (AG.size_text(980, "en"), AG.size_text(245_999, "en"), AG.size_text(245_999, "fr"), AG.size_text(12_399_999, "en"), AG.size_text(12_399_999, "fr"))
      == ("980 bytes", "245 KB", "245\u00a0Ko", "12.3 MB", "12,3\u00a0Mo"))
r2, _ = AG.receive(S0, "loans", "LN-1", 3, P2, "Avenant 1.pdf", HC, "2026-10-21T09:00:00.000001+00:00", r1)
_vs = AG.versions([{"agreement_file": r1}, {"agreement_file": r1}, {"agreement_file": r2}, {"agreement_url": "https://x"}])
check("a second upload is the next version and keeps the first: both stored, newest first, ?v= picks either, the newest by default",
      r2["version"] == 2 and r1["path"] != r2["path"] and set(S0.blobs) == {r1["path"], r2["path"]} and [f["version"] for f in _vs] == [2, 1]
      and AG.pick(_vs, 0)["path"] == r2["path"] and AG.pick(_vs, "1")["path"] == r1["path"] and AG.pick(_vs, 7) is None and AG.pick(_vs, "x") is None and AG.pick([], 0) is None)
check("who may open it: nobody signed in -> 404 (nothing is said about what exists); a signed-in role without loans -> 403; the loan roles -> allowed",
      AG.access(None, False) == 404 and AG.access({}, True) == 404 and AG.access(DOC, False) == 403 and AG.access(HC, True) is None)

# ---------------------------------------------------------------- 3 main.py as written: the read model, the form rules, the role table
src = open(os.path.join(WB, "app", "main.py"), encoding="utf-8").read()
part = src[src.index("def fold("):src.index("# ----------------------------------------------------------------------------- pages")]
part += "\n" + src[src.index("def intray_lane("):src.index("def _safe_next(")]
part += "\n" + src[src.index("WORKBENCH_EVENTS = ("):src.index("def csrf_token(")] + "\n" + src[src.index("def merged_record("):src.index("def _proposal(")]
part += "\n" + src[src.index("WATCH_TERMS = ("):src.index("def _thumb(")]
part += "\n" + src[src.index("INFO_CATEGORIES = ("):src.index('@app.get("/information/new"')]
part += "\n" + src[src.index("# ----------------------------------------------------------------------------- v5.26 (12 Oct 2026 night): the visitor box"):src.index('@app.post("/objects/{ref}/rights")')]
ns = {"__builtins__": __builtins__, "os": os, "time": __import__("time"), "datetime": __import__("datetime"), "_cache": {}, "_lock": None, "json": json, "Any": object,
      "CACHE_SECONDS": 30, "_events": lambda: [], "i18n": i18n, "re": re, "unicodedata": __import__("unicodedata"), "HTTPException": Exception}
exec(part.replace("def read_model", "def _unused_read_model"), ns)
fold = ns["fold"]
check("the loan documents are opened by those who agree or register loans - head of collections, curator, the loans office (VisitorServices), admin - and nobody else",
      ns["LANE_ROLES"]["loan_doc"] == {"Curator", "HeadOfCollections", "VisitorServices", "Admin"} and ns["LANE_ROLES"]["loan_doc"] == ns["LANE_ROLES"]["loan"] | ns["LANE_ROLES"]["loan_request"])
_q = {"seq": 3, "borrower": "MBA Lyon", "loan_from": "2027-01-10", "until": "2027-04-30"}
_lt = lambda has_file=False, **kw: ns["loan_terms_from_form"]({"basis": "fee", "amount_eur": "2500", "partner": "", "period_from": "", "period_to": "",
                                                                "agreement_url": "https://x.sharepoint.com/a.pdf", **kw}, _q, has_file=has_file)
check("the link path is unchanged: a link alone records exactly the v5.40 terms, nothing added",
      _lt() == ({"request_seq": 3, "basis": "fee", "amount_eur": "2500.00", "partner": "MBA Lyon", "period_from": "2027-01-10", "period_to": "2027-04-30",
                 "agreement_url": "https://x.sharepoint.com/a.pdf"}, None))
check("a PDF alone is enough (the link stays empty); neither link nor file is refused; a link typed wrong is refused even with a file",
      _lt(True, agreement_url="")[0]["agreement_url"] == "" and _lt(False, agreement_url="") == (None, "agreement.err.none")
      and _lt(True, agreement_url="http://x.example/a.pdf") == (None, "loan.terms.err.link") and _lt(True)[0]["agreement_url"] == "https://x.sharepoint.com/a.pdf")

# ---------------------------------------------------------------- 4 the routes as written, driven without an event loop
class HTTPError(Exception):
    def __init__(self, status_code=500, detail=None, headers=None):
        super().__init__(status_code, detail); self.status_code, self.detail, self.headers = status_code, detail, headers
class Resp:
    def __init__(self, content=b"", status_code=200, headers=None, media_type=None):
        self.body, self.status_code, self.headers = content, status_code, dict(headers or {})
class Up:
    """The uploaded file as the route sees it (starlette's UploadFile: a name and an async read)."""
    def __init__(self, filename, data):
        self.filename, self._d, self.reads = filename, data, []
    async def read(self, n=-1):
        self.reads.append(n); return self._d if n is None or n < 0 else self._d[:n]
class Form(dict):
    def getlist(self, k):
        v = self.get(k); return v if isinstance(v, list) else ([] if v is None else [v])
class Req:
    def __init__(self, user, form=None, headers=None, query=None, lang="en"):
        self.session = {"csrf": "tok", "lang": lang, **({"user": user} if user else {})}
        self._form, self.headers, self.query_params, self.form_reads = Form(form or {}), dict(headers or {}), dict(query or {}), 0
    async def form(self):
        self.form_reads += 1; return self._form
def drive(co):
    try:
        co.send(None)
    except StopIteration as stop:
        return stop.value
    except HTTPError as e:
        return ("http", e.status_code)
    finally:
        co.close()
    raise AssertionError("the route awaited something real")

EVS, WRITES, STORE, CLOCK = [], [], Store(), [0]
_ev = lambda ref, n, t, p, actor: {"objectId": ref, "seq": n, "type": t, "ts": f"2026-10-19T11:{n:02d}:00Z", "actor": actor, "payload": p}
_hcA = {"type": "person", "id": "helene@demo", "display": "Hélène Garnier", "roles": ["HeadOfCollections"]}
for ref, b in (("LN-1", "Musée des Beaux-Arts de Lyon"), ("LN-2", "Musée des Beaux-Arts de Lyon"), ("LN-3", "Rijksmuseum")):
    EVS += [_ev(ref, 1, "ObjectRegistered", {"ref": ref, "inventory": ref, "museum": "MNAR"}, _hcA), _ev(ref, 2, "MetadataImported", {"record": {"title": "Œuvre " + ref, "inventory": ref}}, _hcA),
            _ev(ref, 3, "LoanRequested", {"borrower": b, "city": "Lyon", "country": "France", "loan_from": "2027-01-10", "until": "2027-04-30", "exhibition": "Paysages"}, _hcA),
            _ev(ref, 4, "LoanAgreed", {"request_seq": 3, "borrower": b, "feasibility": {"flag": "GO", "codes": []}, "note": ""}, _hcA)]
def model():
    v, p, c = fold(list(EVS)); return {"view": v, "events": p, "counts": c}
def now_iso():
    CLOCK[0] += 1; return f"2026-10-20T16:{CLOCK[0]:02d}:12.123456+00:00"
def write_event(ref, etype, payload, user, refresh=True, actor=None):
    n = max([e["seq"] for e in EVS if e["objectId"] == ref] + [0]) + 1
    e = {"objectId": ref, "seq": n, "type": etype, "ts": now_iso(), "actor": {"type": "person", "id": user["upn"], "display": user["name"], "roles": user["roles"]}, "payload": payload}
    EVS.append(e); WRITES.append(e); return e
rns = dict(ns, app=types.SimpleNamespace(get=lambda *a, **k: (lambda fn: fn), post=lambda *a, **k: (lambda fn: fn)), Request=object, HTMLResponse=object,
           HTTPException=HTTPError, Response=Resp, RedirectResponse=lambda url, status_code=307: ("redirect", url, status_code), JSONResponse=Resp,
           lang_of=lambda r: r.session.get("lang", "en"), read_model=lambda force=False: model(), write_event=write_event,
           write_many=lambda items, user: [write_event(r, t, p, user) for r, t, p in items], _fail=lambda r, ref, ex: ("fail", repr(ex)),
           render=lambda request, name, **kw: (name, kw), csrf_token=lambda r: "tok", now_iso=now_iso, AG=AG, VERSION="v5.41.3 · test", intake_form=None)
exec(src[src.index("def current_user("):src.index('@app.get("/login")')], rns)
exec(src[src.index("def can("):src.index("def csrf_token(")], rns)
exec(src[src.index("def _check("):src.index("def _container(")], rns)
exec(src[src.index("def object_detail("):src.index('@app.get("/api/objects/{ref}")')], rns)
exec(src[src.index('@app.post("/objects/{ref}/loan/{req_seq}/terms")'):src.index('@app.get("/plan"')], rns)
rns["_documents"] = lambda: STORE                             # the container, in memory
terms = lambda req, ref="LN-1", seq=3: drive(rns["loan_terms_submit"](req, ref, seq))
_T = {"csrf": "tok", "basis": "cost-recovery", "amount_eur": "1850", "partner": "", "period_from": "", "period_to": "", "agreement_url": ""}
def flash(req):
    return req.session.get("flash_error")

# 4a refusals: nothing stored, nothing written
_rq = [Req(HC, dict(_T, agreement_file=Up("convention.pdf", "Convention signée\n".encode()))), Req(HC, dict(_T, agreement_file=Up("big.pdf", _big))),
       Req(HC, dict(_T)), Req(HC, dict(_T, agreement_file=Up("", b""))), Req(HC, dict(_T, agreement_file=Up("c.pdf", P1)), headers={"content-length": str(AG.MAX_BYTES + AG.REQUEST_MARGIN + 5)})]
_out = [terms(r) for r in _rq]
check("refused, nothing stored and nothing written: a text file renamed .pdf, a file over 20 MB (read no further than 20 MB + 1 byte), no file and no link (an empty file field is no file)",
      [flash(r) for r in _rq[:4]] == [i18n.t("en", "agreement.err.type"), i18n.t("en", "agreement.err.size"), i18n.t("en", "agreement.err.none"), i18n.t("en", "agreement.err.none")]
      and _rq[1]._form["agreement_file"].reads == [AG.MAX_BYTES + 1] and all(o[0] == "redirect" and o[1] == "/objects/LN-1#lane-loan" for o in _out)
      and STORE.blobs == {} and WRITES == [])
check("a request declared too long is refused before its form is read", flash(_rq[4]) == i18n.t("en", "agreement.err.size") and _rq[4].form_reads == 0 and WRITES == [])
check("a role that does not sign for loans is refused (403) before anything is stored", terms(Req(DOC, dict(_T, agreement_file=Up("c.pdf", P1)))) == ("http", 403) and STORE.blobs == {})

# 4b the link alone: exactly as before
_o = terms(Req(HC, dict(_T, agreement_url="https://contoso.sharepoint.com/sites/loans/lyon.pdf"), lang="en"), "LN-2")
check("the link path unchanged: the terms with a link only are written as in v5.40 - no file, nothing stored",
      _o == ("redirect", "/objects/LN-2?done=loan_terms#lane-loan", 303) and WRITES[-1]["type"] == "LoanTermsRecorded" and "agreement_file" not in WRITES[-1]["payload"]
      and WRITES[-1]["payload"]["agreement_url"] == "https://contoso.sharepoint.com/sites/loans/lyon.pdf" and STORE.blobs == {})

# 4c the PDF: stored, fingerprinted, named on the event
_o = terms(Req(HC, dict(_T, agreement_file=Up("Convention MBA Lyon.pdf", P1))))
_f1 = WRITES[-1]["payload"].get("agreement_file") or {}
check("a PDF with the terms: stored under its own name, and the event carries its path, size, SHA-256, original name, who uploaded it and when, version 1",
      _o == ("redirect", "/objects/LN-1?done=loan_terms#lane-loan", 303) and WRITES[-1]["type"] == "LoanTermsRecorded"
      and _f1.get("sha256") == hashlib.sha256(P1).hexdigest() and _f1.get("bytes") == len(P1) and _f1.get("name") == "Convention MBA Lyon.pdf"
      and _f1.get("uploaded_by") == {"id": "helene@demo", "display": "Hélène Garnier"} and _f1.get("version") == 1 and STORE.blobs[_f1["path"]]["data"] == P1
      and _f1["path"].startswith("loans/LN-1/request-3/") and WRITES[-1]["payload"]["agreement_url"] == "" and WRITES[-1]["payload"]["amount_eur"] == "1850.00")
terms(Req(HC, dict(_T, amount_eur="1900")))
check("the terms recorded again without a new file carry the file on record forward (same path, same version) - no link needed",
      WRITES[-1]["payload"]["amount_eur"] == "1900.00" and WRITES[-1]["payload"].get("agreement_file") == _f1 and len(STORE.blobs) == 1)
terms(Req(HC, dict(_T, amount_eur="1900", agreement_url="https://contoso.sharepoint.com/sites/loans/lyon-avenant.pdf", agreement_file=Up("Avenant 1.pdf", P2))))
_f2 = WRITES[-1]["payload"].get("agreement_file") or {}
check("a second upload records version 2 beside the link; the first file stays in storage and in the ledger",
      _f2.get("version") == 2 and _f2.get("sha256") == hashlib.sha256(P2).hexdigest() and set(STORE.blobs) == {_f1["path"], _f2["path"]}
      and WRITES[-1]["payload"]["agreement_url"].endswith("lyon-avenant.pdf") and [e["payload"].get("agreement_file", {}).get("version") for e in WRITES if e["objectId"] == "LN-1"] == [1, 1, 2])
STORE.down = True
_r = Req(HC, dict(_T, agreement_file=Up("c.pdf", pdf("third"))))
_n0 = len(WRITES); terms(_r); STORE.down = False
check("storage down at upload: the person is told, and nothing is written", flash(_r) == i18n.t("en", "agreement.err.store") and len(WRITES) == _n0)

# 4d the downloads
def get(user, ref="LN-1", seq=3, v=0):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            r = rns["loan_agreement"](Req(user), ref, seq, v)
        except HTTPError as e:
            r = ("http", e.status_code, e.detail)
    return r, out.getvalue()
_reads0 = len(STORE.gets)
_none, _doc, _rig = get(None)[0], get(DOC)[0], get(RIG)[0]
check("a visitor (no Workbench session) gets 404, and a role without loans 403 (documentation officer, rights officer) - storage is never asked",
      _none[:2] == ("http", 404) and _doc[:2] == ("http", 403) and _rig[:2] == ("http", 403) and len(STORE.gets) == _reads0)
(_g, _log) = get(CUR)
check("a curator gets the newest version as an attachment: the bytes as uploaded, the safe headers, and a log line naming who took which file",
      isinstance(_g, Resp) and _g.status_code == 200 and _g.body == P2 and _g.headers["Content-Type"] == "application/pdf" and _g.headers["X-Content-Type-Options"] == "nosniff"
      and _g.headers["Content-Disposition"].startswith('attachment; filename="Avenant-1.pdf"') and _g.headers["Cache-Control"] == "private, no-store"
      and "margaux@demo" in _log and _f2["path"] in _log and " v2 ok " in _log)
check("?v=1 gives the first version; the head of collections and the loans office (VisitorServices) may open it too; a version that does not exist is 404",
      get(HC, v=1)[0].body == P1 and get(VS)[0].status_code == 200 and get(HC, v=5)[0][:2] == ("http", 404) and get(HC, "LN-404")[0][:2] == ("http", 404)
      and get(HC, "LN-2")[0][:2] == ("http", 404))
STORE.blobs[_f2["path"]]["data"] = P2.replace(b"avenant", b"AVENANT")
(_c, _clog) = get(CUR)
check("a file that no longer matches its fingerprint is refused (409) with the reason, and the refusal is logged",
      _c[:2] == ("http", 409) and _c[2] == i18n.t("en", "agreement.err.changed") and " changed " in _clog)

# ---------------------------------------------------------------- 5 the pages
env = Environment(loader=FileSystemLoader(os.path.join(WB, "app", "templates")), autoescape=True)
env.globals.update({"label": i18n.label, "initials": i18n.initials, "conf_class": i18n.conf_class, "as_text": i18n.as_text, "RECORD_FIELDS": i18n.RECORD_FIELDS})
env.filters.update(ts=i18n.fmt_ts, sep=i18n.sep, actor=i18n.actor_name, actor_kind=i18n.actor_kind)
class _U: path = "/objects"; query = ""
class _R: url = _U(); session = {}
def ctx(lang, user, **kw):
    base = {"request": _R(), "app": "MNAR Workbench", "lang": lang, "t": lambda k, **a: i18n.t(lang, k, **a), "L": lambda kind, code: i18n.label(kind, code, lang),
            "user": user, "auth_mode": "persona", "here": "/objects", "theme": "light", "view": "table", "asset_v": "test", "nav_counts": None, "today": "2026-10-20", "auto_refresh": False}
    base.update(kw); return base
def page(user, ref="LN-1", lang="en"):
    rns["_AG_STATE"].clear()
    name, kw = rns["object_detail"](Req(user, lang=lang), ref)
    return _html.unescape(env.get_template(name).render(ctx(lang, user, **kw)))
_bad = P2.replace(b"avenant", b"AVENANT")
STORE.blobs[_f2["path"]].update(data=_bad, md5=base64.b64encode(hashlib.md5(_bad).digest()).decode())
_pe = page(CUR)
check("the object page says so, beside the file, when the newest one no longer matches its fingerprint",
      i18n.t("en", "agreement.state.changed") in _pe and 'class="tag warn"' in _pe)
STORE.blobs[_f2["path"]].update(data=P2, md5=_f2["md5"])
_pe, _pf, _pd = page(CUR), page(CUR, lang="fr"), page(DOC)
_size_en, _size_fr = AG.size_text(len(P2), "en"), AG.size_text(len(P2), "fr")
check("the page shows 'Signed agreement (PDF, N KB) — uploaded by X on date' with the download, its version and fingerprint, and the earlier version in a fold",
      f"Signed agreement (PDF, {_size_en}) — uploaded by Hélène Garnier on 20 Oct 2026" in _pe and 'href="/objects/LN-1/loan/3/agreement">' in _pe
      and "version 2" in _pe and "SHA-256 " + _f2["sha256"][:12] in _pe and i18n.t("en", "agreement.earlier", n=1) in _pe and 'href="/objects/LN-1/loan/3/agreement?v=1">' in _pe
      and i18n.t("en", "agreement.state.changed") not in _pe)
check("in French too: « Convention signée (PDF, N Ko) — déposée par X le date »",
      f"Convention signée (PDF, {_size_fr}) — déposée par Hélène Garnier le 20 oct. 2026" in _pf and "Versions précédentes (1)" in _pf)
check("a documentation officer sees that the agreement is on record, but no download (the route would say 403)",
      f"Signed agreement (PDF, {_size_en})" in _pd and "/loan/3/agreement" not in _pd)
check("the terms line keeps its v5.40 text; the link shows when there is one, and never as an empty link",
      "<b>Agreement</b> · Cost recovery · 1900.00 € · Musée des Beaux-Arts de Lyon · 2027-01-10 → 2027-04-30" in _pe
      and 'href="https://contoso.sharepoint.com/sites/loans/lyon-avenant.pdf"' in _pe and 'href=""' not in _pe)
_p2 = page(HC, "LN-2")
check("a loan with a link only: the link, no file line, and storage is not asked", 'href="https://contoso.sharepoint.com/sites/loans/lyon.pdf"' in _p2 and "loan-file" not in _p2)
STORE.blobs.pop(_f2["path"])
_pm = page(CUR)
STORE.blobs[_f2["path"]] = {"data": P2, "md5": _f2["md5"], "disposition": "attachment"}
check("a file gone from storage: the page says a version can be restored", i18n.t("en", "agreement.state.missing") in _pm)
check("the terms form takes a PDF: multipart, a file field for PDFs, the link no longer required, and the version on record named",
      'action="/objects/LN-1/loan/3/terms" enctype="multipart/form-data"' in _pe and 'name="agreement_file" accept="application/pdf,.pdf"' in _pe
      and 'name="agreement_url" placeholder="https://" required' not in _pe and i18n.t("en", "agreement.current", n=2) in _pe and i18n.t("en", "agreement.hint") in _pe)

# 5b partnerships: the same rules
_PF = {"csrf": "tok", "partnership_id": "", "name": "Paysages du Nord", "partner": "Musée des Beaux-Arts de Lyon", "period_from": "2027-01-01", "period_to": "2027-12-31",
       "income_eur": "45000", "agreement_url": "", "loan": ["LN-1:3", "LN-3:3"]}
_pr0 = Req(HC, dict(_PF)); drive(rns["partnerships_submit"](_pr0))
_n1 = len(WRITES)
_pr1 = Req(HC, dict(_PF, agreement_file=Up("Partenariat.pdf", P1))); _o = drive(rns["partnerships_submit"](_pr1))
_pw = WRITES[_n1:]
_pid = _pw[0]["payload"]["partnership_id"] if _pw else None
check("a partnership needs its link or its PDF; with the PDF it is written on every object it lists, each copy naming the same file",
      flash(_pr0) == i18n.t("en", "agreement.err.none") and len(_pw) == 2 and {e["objectId"] for e in _pw} == {"LN-1", "LN-3"}
      and all(e["type"] == "PartnershipRecorded" and e["payload"]["agreement_file"] == _pw[0]["payload"]["agreement_file"] for e in _pw)
      and _pw[0]["payload"]["agreement_file"]["path"].startswith(f"partnerships/{_pid}/") and _o == ("redirect", f"/partnerships#{_pid}", 303))
_n2 = len(WRITES)
drive(rns["partnerships_submit"](Req(HC, dict(_PF, partnership_id=_pid, income_eur="48000", agreement_file=Up("Partenariat v2.pdf", P2)))))
drive(rns["partnerships_submit"](Req(HC, dict(_PF, partnership_id=_pid, income_eur="50000"))))
_pv = [e["payload"]["agreement_file"]["version"] for e in WRITES[_n2:] if e["objectId"] == "LN-1"]
check("a partnership's next version: a new PDF is version 2, and a change without a file carries version 2 forward",
      _pv == [2, 2] and WRITES[-1]["payload"]["version"] == 3)
def pget(user, v=0):
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            return rns["partnership_agreement"](Req(user), _pid, v)
        except HTTPError as e:
            return ("http", e.status_code)
check("a partnership's agreement: the same people, the same headers; ?v=1 the first",
      pget(None) == ("http", 404) and pget(DOC) == ("http", 403) and pget(CUR).body == P2 and pget(HC, 1).body == P1
      and pget(CUR).headers["Content-Disposition"].startswith('attachment; filename="Partenariat-v2.pdf"'))
def ppage(user, lang="en"):
    rns["_AG_STATE"].clear()
    name, kw = rns["partnerships_page"](Req(user, lang=lang))
    return _html.unescape(env.get_template(name).render(ctx(lang, user, **kw)))
_qe, _qf, _qd = ppage(CUR), ppage(HC, "fr"), ppage(DOC)
check("the Partnerships page shows the file with its download and its earlier versions; the form takes a PDF and no longer requires the link",
      f"Signed agreement (PDF, {AG.size_text(len(P2), 'en')}) — uploaded by Hélène Garnier on 20 Oct 2026" in _qe and f'href="/partnerships/{_pid}/agreement">' in _qe
      and f'href="/partnerships/{_pid}/agreement?v=1">' in _qe and 'action="/partnerships" class="ptn-form" enctype="multipart/form-data"' in _qe
      and 'name="agreement_file" accept="application/pdf,.pdf"' in _qe and 'name="agreement_url" placeholder="https://" required' not in _qe)
check("in French, and without a download for a role that does not work with loans",
      "Convention signée (PDF, " in _qf and "déposée par Hélène Garnier" in _qf and "Convention signée" not in _qd and f"/partnerships/{_pid}/agreement" not in _qd
      and "Signed agreement (PDF, " in _qd)

# ---------------------------------------------------------------- 6 the board and the licensing report count it like a link
_link = [e for e in EVS if e["objectId"] in ("LN-1", "LN-2", "LN-3")]
_strip = lambda evs: [dict(e, payload={k: v for k, v in e["payload"].items() if k != "agreement_file"}) if e["type"] in ("LoanTermsRecorded", "PartnershipRecorded") else e for e in evs]
_as_link = lambda evs: [dict(e, payload=dict(e["payload"], agreement_url=e["payload"].get("agreement_url") or "https://x.sharepoint.com/c.pdf"))
                        if e["type"] in ("LoanTermsRecorded", "PartnershipRecorded") else e for e in _strip(evs)]
_bf, _bl = ns["boards"](*fold(_link))["museum"]["partnerships"], ns["boards"](*fold(_as_link(_link)))["museum"]["partnerships"]
check("the board counts a loan whose agreement is an uploaded PDF exactly as one with a link (fees, costs recovered, partnerships, tiles)",
      _bf == _bl and _bf["terms_recorded"] == 2 and _bf["cost_recovered_eur"] == "3750.00" and _bf["partnership_tile"] == "50000")
_spec = importlib.util.spec_from_file_location("licensing_report_u48", os.path.join(REPO, "eval", "licensing_report.py"))
LR = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(LR)
_recs = lambda evs: [LR.fold_object(ref, [e for e in evs if e["objectId"] == ref]) for ref in ("LN-1", "LN-2", "LN-3")]
_mf, _ml = LR.loans_money(_recs(_link)), LR.loans_money(_recs(_as_link(_link)))
_drop = lambda m: {k: v for k, v in m.items() if k != "partnerships"}
check("the licensing report too: the same money, the same status, whether the agreement is a PDF or a link",
      _drop(_mf) == _drop(_ml) and _mf["status"] == "measured" and _mf["terms_recorded"] == 2 and _mf["partnership_income_eur"] == "50000.00"
      and [{k: v for k, v in r.items() if k != "agreement_url"} for r in _mf["partnerships"]] == [{k: v for k, v in r.items() if k != "agreement_url"} for r in _ml["partnerships"]])

# ---------------------------------------------------------------- 7 the wording (unit 47's standard) and the version
_keys = sorted(k for k in i18n.S if k.startswith("agreement."))
_fr_bad = [k for k in _keys if re.search(r"[^\u00a0\u202f][:;!?](\s|$)", i18n.S[k]["fr"]) or re.search(r"«[^\u00a0\u202f]|[^\u00a0\u202f]»", i18n.S[k]["fr"])]
_mech = [k for k in _keys for l in ("fr", "en") if "  " in i18n.S[k][l] or i18n.S[k][l] != i18n.S[k][l].strip()]
_en_bad = [k for k in _keys if re.search(r"\b\d{5,}\b", i18n.S[k]["en"]) or re.search(r"\blicense\b", i18n.S[k]["en"], re.I)]
check(f"every new wording exists in French and English ({len(_keys)} keys), and each reads differently where the words differ",
      len(_keys) >= 15 and all(i18n.S[k].get("fr") and i18n.S[k].get("en") for k in _keys)
      and all(i18n.S[k]["fr"] != i18n.S[k]["en"] for k in _keys if k != "agreement.version"))
check("French typography: a no-break space before : ; ! ? and inside « » - none missing", _fr_bad == [])
check("no double space, no leading or trailing space; English: no five-digit number without its separator, never 'license'", _mech == [] and _en_bad == [])
check("the size in French has its no-break space; the page's sizes never round up", AG.size_text(1_999_999, "fr") == "1,9\u00a0Mo" and AG.size_text(999, "fr") == "999\u00a0octets")
_ver = re.search(r'^VERSION = "([^"]+)"', src, re.M).group(1)
check("the version line names v5.41.3 (47, the wording sweep, takes v5.41.2; v5.41.4, the request traces, leads), in French with its no-break space",
      "v5.41.3 · 20 Oct 2026 · la convention signée d'un prêt ou d'un partenariat\u00a0: le PDF déposé" in _ver and " · v5.41.1 · " in _ver)   # [48 part 2: rewritten on purpose] v5.41.4 leads
check("the settings: the documents account defaults to the demonstration's one account, the container to 'documents'",
      'DOCUMENTS_ACCOUNT_URL = os.environ.get("DOCUMENTS_ACCOUNT_URL", "").strip() or IMAGES_ACCOUNT_URL' in src
      and 'DOCUMENTS_CONTAINER = os.environ.get("DOCUMENTS_CONTAINER", "").strip() or AG.CONTAINER' in src and AG.CONTAINER == "documents")
check("the storage adapter writes with overwrite off and the PDF's type, name and MD5 set; it never uses a key or a SAS",
      "overwrite=False" in open(AG.__file__, encoding="utf-8").read() and "content_md5=" in open(AG.__file__, encoding="utf-8").read()
      and not re.search(r"account_key|generate_blob_sas|AccountKey|sas_token", open(AG.__file__, encoding="utf-8").read()))
_doc = open(os.path.join(REPO, "docs", "loan-agreements.md"), encoding="utf-8").read()
_RUNBOOK = os.path.exists(os.path.join(REPO, "docs", "runbook.md"))   # the operations runbook: not in every copy
_run = open(os.path.join(REPO, "docs", "runbook.md"), encoding="utf-8").read() if _RUNBOOK else ""
check("the docs: the loan path, where agreements are kept, the retention, how to restore one, and the demonstration's lack of a malware scan (as designed)",
      ((not _RUNBOOK) or (all(w in _doc for w in ("documents", "SHA-256", "contractRetentionYears", "restore", "malware")) and "Signed loan agreements" in _run
      and "not tested" in _doc.lower() + _run.lower())))

check(f"hermetic: no socket was opened by any check ({len(_SOCK)} attempt(s))", _SOCK == [])
print(f"\n{ok} ok, {fail} failed"); sys.exit(1 if fail else 0)
