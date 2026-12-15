"""local_store.py - the event store and the blob containers on this machine, for trying Lantern without Azure.

With EVENT_STORE=local the Workbench keeps its events in JSON Lines files and its pictures and documents in folders under
LOCAL_DATA_DIR (default: .local at the repository root) instead of Azure Cosmos DB and Azure Storage. Only the calls the
Workbench makes are implemented, and only the query shapes it uses:

    SELECT * | VALUE MAX(c.x) | c.a, c.b.c [AS d], ... FROM c [WHERE c.p = @v|'text'|number [AND c.q IN ('a', 'b') ...]]

One process at a time: this is for one person on one laptop, never for a shared or production store."""
from __future__ import annotations
import json, os, re, threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
DATA_DIR = os.environ.get("LOCAL_DATA_DIR") or os.path.join(ROOT, ".local")

try:                                                       # the same exception types the Azure SDKs raise, when installed
    from azure.core.exceptions import ResourceNotFoundError as _NotFound, ResourceExistsError as _Exists
except ImportError:                                        # pragma: no cover - the tests run without the Azure SDK
    class _NotFound(Exception):
        pass

    class _Exists(Exception):
        pass


class LocalConflictError(_Exists):
    """An item with that id exists already (Cosmos DB answers 409 Conflict)."""
    status_code = 409


class LocalNotFoundError(_NotFound):
    status_code = 404


def _path_get(doc, path):
    cur = doc
    for part in path.split(".")[1:]:                       # 'c.payload.batch' -> payload, batch
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _value(tok, params):
    tok = tok.strip()
    if tok.startswith("@"):
        return params.get(tok)
    if tok[:1] in ("'", '"'):
        return tok[1:-1]
    if tok in ("true", "false"):
        return tok == "true"
    if tok == "null":
        return None
    return float(tok) if "." in tok else int(tok)


_SQL = re.compile(r"^\s*SELECT\s+(?P<sel>.+?)\s+FROM\s+c(?:\s+WHERE\s+(?P<where>.+?))?(?:\s+ORDER\s+BY\s+(?P<order>c[\w.]+)(?:\s+(?P<dir>ASC|DESC))?)?\s*$", re.I | re.S)
_COND = re.compile(r"^\s*(?P<path>c(?:\.\w+)+)\s*(?:(?P<op>=|!=|<>)\s*(?P<val>@\w+|'[^']*'|\"[^\"]*\"|-?\d+(?:\.\d+)?|true|false|null)|\s+IN\s*\((?P<list>[^)]*)\))\s*$", re.I)


def query(docs, sql, parameters=None):
    params = {p["name"]: p["value"] for p in (parameters or [])}
    m = _SQL.match(sql)
    if not m:
        raise ValueError(f"local store: query not supported: {sql}")
    conds = []
    if m.group("where"):
        for part in re.split(r"\s+AND\s+", m.group("where"), flags=re.I):
            c = _COND.match(part)
            if not c:
                raise ValueError(f"local store: condition not supported: {part}")
            conds.append(c)

    def keep(d):
        for c in conds:
            v = _path_get(d, c.group("path"))
            if c.group("list") is not None:
                if v not in [_value(x, params) for x in c.group("list").split(",") if x.strip()]:
                    return False
            elif c.group("op") == "=":
                if v != _value(c.group("val"), params):
                    return False
            elif v == _value(c.group("val"), params):
                return False
        return True

    rows = [d for d in docs if keep(d)]
    if m.group("order"):
        rows.sort(key=lambda d: (_path_get(d, m.group("order")) is None, _path_get(d, m.group("order"))),
                  reverse=(m.group("dir") or "").upper() == "DESC")
    sel = m.group("sel").strip()
    if sel == "*":
        return [dict(d) for d in rows]
    agg = re.match(r"^VALUE\s+(MAX|MIN|COUNT)\((c[\w.]*)\)$", sel, re.I)
    if agg:
        vals = [_path_get(d, agg.group(2)) for d in rows]
        vals = [v for v in vals if v is not None]
        f = agg.group(1).upper()
        return [len(rows)] if f == "COUNT" else [(max(vals) if f == "MAX" else min(vals)) if vals else None]
    if re.match(r"^VALUE\s+c[\w.]*$", sel, re.I):
        return [_path_get(d, sel.split()[1]) for d in rows]
    cols = []
    for part in sel.split(","):
        p = re.match(r"^\s*(c(?:\.\w+)+)(?:\s+AS\s+(\w+))?\s*$", part, re.I)
        if not p:
            raise ValueError(f"local store: projection not supported: {part}")
        cols.append((p.group(1), p.group(2) or p.group(1).split(".")[-1]))
    out = []
    for d in rows:
        r = {}
        for path, name in cols:
            v = _path_get(d, path)
            if v is not None:
                r[name] = v
        out.append(r)
    return out


class LocalContainer:
    """A Cosmos DB container as a JSON Lines file: one item per line, the latest line for an id wins."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.items = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        d = json.loads(line)
                        self.items[d["id"]] = d

    def _write(self, d):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")

    def query_items(self, query=None, parameters=None, enable_cross_partition_query=None, partition_key=None, **kw):
        with self.lock:
            docs = list(self.items.values())
        if partition_key is not None:
            docs = [d for d in docs if d.get("objectId", d.get("id")) == partition_key]
        return iter(globals()["query"](docs, query, parameters))

    def read_all_items(self, **kw):
        with self.lock:
            return iter([dict(d) for d in self.items.values()])

    def create_item(self, body, **kw):
        with self.lock:
            if body["id"] in self.items:
                raise LocalConflictError(f"Conflict: an item with id {body['id']} exists already")
            self.items[body["id"]] = dict(body)
            self._write(body)
        hook = kw.get("response_hook")
        if hook:
            hook({"x-ms-request-charge": "0"}, body)
        return dict(body)

    def upsert_item(self, body, **kw):
        with self.lock:
            self.items[body["id"]] = dict(body)
            self._write(body)
        return dict(body)

    def read_item(self, item, partition_key=None, **kw):
        with self.lock:
            d = self.items.get(item)
        if d is None:
            raise LocalNotFoundError(f"no item {item}")
        return dict(d)


class _Props:
    def __init__(self, size, content_type=None, md5=None):
        self.size = size
        self.content_settings = type("ContentSettings", (), {"content_type": content_type, "content_md5": md5})()


class _Blob:
    def __init__(self, name, path):
        self.name, self.path = name, path

    @property
    def size(self):
        return os.path.getsize(self.path)


class _Download:
    def __init__(self, data):
        self.data = data

    def readall(self):
        return self.data


class LocalBlobClient:
    def __init__(self, container, name):
        self.container, self.blob_name = container, name
        self.path = os.path.join(container.root, *name.split("/"))

    def exists(self):
        return os.path.isfile(self.path)

    def download_blob(self, **kw):
        if not self.exists():
            raise LocalNotFoundError(f"no blob {self.blob_name}")
        with open(self.path, "rb") as f:
            return _Download(f.read())

    def get_blob_properties(self, **kw):
        if not self.exists():
            raise LocalNotFoundError(f"no blob {self.blob_name}")
        meta = self.path + ".meta.json"
        m = json.load(open(meta, encoding="utf-8")) if os.path.exists(meta) else {}
        md5 = bytearray(bytes.fromhex(m["md5"])) if m.get("md5") else None
        return _Props(os.path.getsize(self.path), m.get("content_type"), md5)

    def upload_blob(self, data, overwrite=False, content_settings=None, **kw):
        if self.exists() and not overwrite:
            raise LocalConflictError(f"Conflict: the blob {self.blob_name} exists already")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        if hasattr(data, "read"):
            data = data.read()
        with open(self.path, "wb") as f:
            f.write(data if isinstance(data, (bytes, bytearray)) else str(data).encode("utf-8"))
        if content_settings is not None:
            md5 = getattr(content_settings, "content_md5", None)
            json.dump({"content_type": getattr(content_settings, "content_type", None),
                       "md5": bytes(md5).hex() if md5 else None}, open(self.path + ".meta.json", "w", encoding="utf-8"))
        return {"name": self.blob_name}

    def delete_blob(self, **kw):
        if self.exists():
            os.remove(self.path)


class LocalBlobContainer:
    """An Azure Storage blob container as a folder: a blob 'a/b.jpg' is the file a/b.jpg."""

    def __init__(self, root):
        self.root = root

    def get_blob_client(self, name):
        return LocalBlobClient(self, name)

    def list_blobs(self, name_starts_with=None, **kw):
        out = []
        if os.path.isdir(self.root):
            for dp, dn, fn in os.walk(self.root):
                for f in sorted(fn):
                    if f.endswith(".meta.json"):
                        continue
                    p = os.path.join(dp, f)
                    name = os.path.relpath(p, self.root).replace(os.sep, "/")
                    if not name_starts_with or name.startswith(name_starts_with):
                        out.append(_Blob(name, p))
        return iter(out)

    def download_blob(self, name, **kw):
        return self.get_blob_client(name).download_blob()

    def upload_blob(self, name, data, overwrite=False, content_settings=None, **kw):
        return self.get_blob_client(name).upload_blob(data, overwrite=overwrite, content_settings=content_settings)

    def delete_blob(self, name, **kw):
        return self.get_blob_client(name).delete_blob()


_containers, _blobs, _lock = {}, {}, threading.Lock()


def container(name):
    """The local stand-in for a Cosmos DB container (one per name, per process)."""
    with _lock:
        if name not in _containers:
            _containers[name] = LocalContainer(os.path.join(DATA_DIR, f"{name}.jsonl"))
        return _containers[name]


def blobs(name):
    """The local stand-in for a blob container."""
    with _lock:
        if name not in _blobs:
            _blobs[name] = LocalBlobContainer(os.path.join(DATA_DIR, "blobs", name))
        return _blobs[name]
