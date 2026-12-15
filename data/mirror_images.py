"""mirror_images.py — copy each curated object's photograph from POP (the Ministry's Joconde photo library) into the
museum's own private Storage container `images`, so the Workbench never depends on an external site during the demo.

Why (Alex, 29 Sept 2026): "I don't want to depend on POP or external sources during the demo." ADR-001 4a already puts
binaries in Storage; the container `images` exists and id-agents holds Storage Blob Data Reader on it (environment.md §4.2).

What it does, per curated record with has_image = true
  1. finds the photograph's address — from the Parquet's image column if you pass --parquet and it has one, otherwise from the
     record's POP notice page (pop_url), reading the notice JSON the page embeds (fallback: any pop-phototeque link in the HTML);
  2. downloads the first image (politely: one request at a time, a pause between records, a clear User-Agent);
  3. writes  {ref}/original.{jpg|png}  and a 480-px  {ref}/thumb.jpg  into the `images` container (identity-based; no key);
  4. records source URL, POP notice, source museum and fetch date in data/curated/images_manifest.json (also uploaded as
     _manifest/images_manifest.json) — the honesty trail for every copied photograph.

Rights, stated plainly: Joconde METADATA is open (Licence Ouverte 2.0); the PHOTOGRAPHS are not — each carries its own
rights (the museum's photographer or agency; Cachet's second layer). The copies live in a private container reachable only
inside the VNet and are shown to signed-in staff with their credit line, for consultation, exactly as POP shows them publicly.
Nothing here publishes an image: the public copy and the visitor guide only ever get an image with a clearing media licence
(RightsDetermined). Delete the container after the programme (tracker M5 teardown).

Run ON THE DEV BOX (internet for POP, private endpoint for Storage), signed in as yourself:
    az login --tenant 00000000-0000-0000-0000-000000000000
    pip install requests azure-identity azure-storage-blob pillow
    python data/mirror_images.py --records data/curated/joconde_candidates_500.json --limit 5      # dry run on 5 objects
    python data/mirror_images.py --records data/curated/joconde_candidates_500.json                # the lot (~10–15 min)
High definition for the OPEN photographs (12 Oct 2026; Alex: "the artwork image in the background looks low res" - the national
catalogue passes on Paris Musées' `thumbnail` derivative, 300 px; Paris Musées publishes the same CC0 works in high definition):
    python data/mirror_images.py --probe-hd M1111160014032        # one object: what each candidate size answers - writes nothing
    python data/mirror_images.py --upgrade-open --dry-run         # the open works: what would be replaced, and by how many pixels
    python data/mirror_images.py --upgrade-open                   # replace {ref}/original.jpg + thumb.jpg when a bigger copy answers
  The candidates are derived from the small address (the original file behind the style, the store's other styles, the portal's
  store) and kept only if they answer with an image; their names are read from the live answers, never assumed. Rights unchanged:
  the same CC0 work, the same credit line; the manifest records where the larger copy came from (honesty trail).
Options: --parquet <file> (use its image column if present) · --force (re-copy existing blobs) · --no-thumbs · --dry-run (no upload)
         --debug (show each request to POP: status, content type, size — use it when "no image address found")
Needs: Storage Blob Data Contributor on stmuseumdemo002 (or on the `images` container) for your own identity — the same
role that let you upload the dataset to `curated`.
"""
from __future__ import annotations
import argparse, io, json, os, re, sys, time
from datetime import datetime, timezone

ACCOUNT_URL = os.environ.get("IMAGES_ACCOUNT_URL", "https://stmuseumdemo002.blob.core.windows.net")
CONTAINER = os.environ.get("IMAGES_CONTAINER", "images")
PHOTOTEQUE = "https://popcorn-prd-perf-assets.s3.gra.io.cloud.ovh.net/"   # POP photo store (OVH), live 29 Sept 2026
AWS_LEGACY = "https://s3.eu-west-3.amazonaws.com/pop-phototeque/"                # the store named in older documentation
UA = "Lantern-mirror/1.3 (staff-only consultation copy)"
PAUSE = 0.5          # seconds between records — be a polite client of a public service
THUMB_W = 480
HD_MAX = 3200        # the stored high-definition copy is capped on its long side (the hero needs 1,600-1,920 px)
HD_STYLES = ("large", "full", "hd", "max_2600x2600", "max_1300x1300", "pm_notice", "medium")
PORTAL_FILES = "https://www.parismuseescollections.paris.fr/sites/default/files"
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # v1.3.1 (12 Oct night): every default path is the repo's, wherever the tool is started from
OPEN_FILE = os.path.join(REPO, "data", "curated", "images_open_licence.json")
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff")


def log(msg: str) -> None:
    print(msg, flush=True)


# ----------------------------------------------------------------------------- finding the photograph's address
def urls_from_value(v) -> list[str]:
    """Normalise whatever the data holds (a path, a URL, a list, a JSON string) into full image URLs."""
    out: list[str] = []
    if v is None:
        return out
    if isinstance(v, (list, tuple)):
        for x in v:
            out += urls_from_value(x)
        return out
    s = str(v).strip()
    if not s or s.lower() in ("nan", "none", "oui", "non", "true", "false"):
        return out
    if s.startswith("[") or s.startswith("{"):
        try:
            return urls_from_value(json.loads(s))
        except Exception:
            pass
    for part in re.split(r"[;,\s]+", s):
        part = part.strip().strip('"\'')
        if not part:
            continue
        low = part.lower().split("?")[0]
        if part.startswith("http"):
            if low.endswith(IMG_EXT) or "phototeque" in low:   # a photograph, not a video or a web page
                out.append(part)
        elif low.endswith(IMG_EXT):
            out.append(PHOTOTEQUE + part.lstrip("/"))
    return out


def urls_from_parquet(parquet_path: str) -> dict[str, list[str]]:
    """ref -> image URLs, if the Parquet has a column that holds image paths (not just Oui/Non)."""
    import pyarrow.parquet as pq
    names = pq.ParquetFile(parquet_path).schema.names
    # Joconde's historical field for image references is called "Video" (vidéodisque) — Lien_Video is the first candidate;
    # Presence_image is only Oui/Non and is skipped by urls_from_value.
    cands = [c for c in names if any(k in c.lower() for k in ("lien_video", "video", "image", "img", "photo", "url"))
             and "presence" not in c.lower() and "site" not in c.lower() and "inha" not in c.lower() and "arcade" not in c.lower()]
    ref_col = next((c for c in names if c.lower() in ("reference", "ref")), None)
    if not ref_col or not cands:
        log(f"  parquet: no usable image column among {cands}; falling back to POP pages")
        return {}
    table = pq.read_table(parquet_path, columns=[ref_col] + cands).to_pylist()
    found: dict[str, list[str]] = {}
    for row in table:
        urls: list[str] = []
        for c in cands:
            urls += urls_from_value(row.get(c))
        if urls:
            found[str(row[ref_col])] = list(dict.fromkeys(urls))
    log(f"  parquet: image addresses for {len(found):,} records (columns {cands})")
    return found


API_URLS = ("https://api.pop.culture.gouv.fr/notices/joconde/{ref}",   # the route the site's IIIF viewer uses
            "https://api.pop.culture.gouv.fr/joconde/{ref}", "https://api.pop.culture.gouv.fr/notice/joconde/{ref}")
CREDIT_KEYS = ("COPY", "CREDIT", "CREDITS", "CREDIT_PHOTO", "CREDITS_PHOTO", "PHOT", "PHOTO_CREDIT", "DROITS", "MENTION")
CREDITS: dict[str, str] = {}   # ref -> photo credit line found in the notice JSON, kept in the manifest
IMG_KEYS = ("IMG", "IMAGE", "IMAGES", "MEMOIRE_IMG", "URL_IMAGE", "IMG_URL", "PHOTO", "THUMBNAIL")
DEBUG = False


def _collect_image_values(data) -> list[str]:
    urls: list[str] = []

    def walk(node, key=None):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k)
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif isinstance(node, str) and key and key.upper() in IMG_KEYS:
            urls.extend(urls_from_value(node))
    walk(data)
    return list(dict.fromkeys(urls))


def _collect_credit(data) -> str:
    hits: list[str] = []

    def walk(node, key=None):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k)
        elif isinstance(node, list):
            for v in node:
                walk(v, key)
        elif isinstance(node, str) and key and key.upper() in CREDIT_KEYS and node.strip():
            hits.append(node.strip())
    walk(data)
    return " · ".join(dict.fromkeys(hits))[:300]


def urls_from_api(session, ref: str) -> list[str]:
    """POP's own API returns the notice as JSON; the IMG field lists the photograph paths."""
    for tpl in API_URLS:
        u = tpl.format(ref=ref)
        try:
            r = session.get(u, timeout=25, headers={"Accept": "application/json"})
        except Exception as e:
            if DEBUG: log(f"    GET {u} -> error {e}")
            continue
        ctype = r.headers.get("content-type", "")
        if DEBUG: log(f"    GET {u} -> {r.status_code} {ctype[:40]} {len(r.content)} B")
        if r.ok and "json" in ctype:
            try:
                data = r.json()
                urls = _collect_image_values(data)
                credit = _collect_credit(data)
                if credit:
                    CREDITS[ref] = credit
            except Exception:
                urls = []
            if DEBUG: log(f"    -> {len(urls)} image value(s): {urls[:2]}")
            if urls:
                return urls
    return []


ASSETS = "https://popcorn-prd-perf-assets.s3.gra.io.cloud.ovh.net/"   # POP's photo store (OVH object storage), seen 29 Sept 2026
NEXT_IMAGE = "https://pop.culture.gouv.fr/_next/image?url={u}&w=1920&q=90"  # the site's own image proxy — fallback if the store refuses


def urls_from_pop(session, pop_url: str, ref: str = "") -> list[str]:
    """The notice page is a Next.js app: the notice data is streamed inside <script> chunks as escaped JSON, and the
    photograph is shown through /_next/image?url=<store URL>. So: unescape the page text, then look for (1) full store
    URLs, (2) relative store paths that name this object — joconde/<REF>/<file>.jpg — and (3) url= parameters of the proxy."""
    import html as _html, urllib.parse
    r = session.get(pop_url, timeout=25)
    r.raise_for_status()
    txt = r.text.replace("\\u002F", "/").replace("\\/", "/").replace('\\"', '"')
    txt = _html.unescape(txt)
    found: list[str] = []
    found += re.findall(r"https://popcorn-prd-perf-assets\.s3\.gra\.io\.cloud\.ovh\.net/[^\"'\s<>\\)]+", txt)
    if ref:
        for m in re.finditer(r"(?:joconde|memoire|palissy|museo)/" + re.escape(ref) + r"/[A-Za-z0-9._%-]+\.(?:jpe?g|png|tiff?|webp)", txt, re.I):
            found.append(ASSETS + m.group(0))
    for m in re.finditer(r"_next/image\?url=([^&\"'\s]+)", txt):
        u = urllib.parse.unquote(m.group(1))
        if u.startswith("http"):
            found.append(u)
    urls: list[str] = []
    for u in found:
        u = u.split("?")[0].rstrip("\\")
        if u.lower().endswith(IMG_EXT) and u not in urls:
            urls.append(u)
    if DEBUG:
        log(f"    GET {pop_url} -> {r.status_code} {len(r.content)} B; photograph addresses: {len(urls)}")
        for u in urls[:6]: log(f"      · {u}")
    rl = ref.lower()
    preferred = [u for u in urls if rl and f"/{rl}/" in u.lower()]
    return preferred or urls


# ----------------------------------------------------------------------------- images
def download(session, url: str) -> tuple[bytes, str]:
    import urllib.parse
    r = session.get(url, timeout=40)
    ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    if not (r.ok and ctype.startswith("image/")) and url.startswith(PHOTOTEQUE):
        alt = AWS_LEGACY + url[len(PHOTOTEQUE):]
        if DEBUG: log(f"    store answered {r.status_code} {ctype or '-'} — trying {alt}")
        r = session.get(alt, timeout=40)
        ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    if not (r.ok and ctype.startswith("image/")):
        if DEBUG: log(f"    store answered {r.status_code} {ctype or '-'} — using the site's image proxy")
        r = session.get(NEXT_IMAGE.format(u=urllib.parse.quote(url, safe="")), timeout=60, headers={"Accept": "image/jpeg,image/*"})
        r.raise_for_status()
        ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/tiff": ".tif"}.get(ctype)
    if not ext:
        low = url.lower().split("?")[0]
        ext = next((e for e in IMG_EXT if low.endswith(e)), ".jpg")
        ext = ".jpg" if ext == ".jpeg" else ext
    return r.content, ext


def make_thumb(data: bytes) -> bytes | None:
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return None
    im = Image.open(io.BytesIO(data))
    im = ImageOps.exif_transpose(im).convert("RGB")
    w, h = im.size
    if w > THUMB_W:
        im = im.resize((THUMB_W, max(1, round(h * THUMB_W / w))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82, optimize=True, progressive=True)
    return buf.getvalue()


# ----------------------------------------------------------------------------- high definition (v1.3, 12 Oct 2026)
def hd_candidates(url: str) -> list[str]:
    """Larger renditions of a Paris Musées image address, derived from the small one the catalogue passes on
    (.../sites/default/files/styles/thumbnail/collections/atoms/images/PPA/58754-5.jpg?itok=...). In order: the original file behind
    the style, the same path under the store's other styles, the collections portal's store. Only what answers is kept (--probe-hd)."""
    import urllib.parse
    if not url:
        return []
    u = urllib.parse.urlsplit(url)
    m = re.match(r"^(?P<base>.*/sites/default/files)/styles/(?P<style>[^/]+)/(?P<rest>.+)$", u.path)
    if not m:
        return []
    host = f"{u.scheme}://{u.netloc}"
    base, rest = m.group("base"), m.group("rest")
    out = [f"{host}{base}/{rest}"]
    if rest.startswith("collections/"):
        out.append(f"{host}{base}/{rest[len('collections/'):]}")
    for st in HD_STYLES:
        if st != m.group("style"):
            out.append(f"{host}{base}/styles/{st}/{rest}")
    if "atoms/" in rest:
        tail = "atoms/" + rest.split("atoms/", 1)[1]
        out.append(f"{PORTAL_FILES}/{tail}")
        for st in ("pm_notice", "large", "full"):
            out.append(f"{PORTAL_FILES}/styles/{st}/public/{tail}")
    seen: list[str] = []
    for x in out:
        if x not in seen:
            seen.append(x)
    return seen


def image_pixels(data: bytes):
    try:
        from PIL import Image
        return Image.open(io.BytesIO(data)).size
    except Exception:
        return None


def fetch_candidates(session, url: str) -> list[dict]:
    """Ask each candidate once (politely); keep status, type, bytes and pixels - and the bytes of those that are images."""
    rows = []
    for c in hd_candidates(url):
        row = {"url": c}
        try:
            r = session.get(c, timeout=60)
            ctype = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
            row.update(status=r.status_code, type=ctype or "-", bytes=len(r.content))
            if r.ok and ctype.startswith("image/"):
                px = image_pixels(r.content)
                if px:
                    row["pixels"] = list(px); row["_data"] = r.content
        except Exception as e:
            row.update(status="error", type="-", bytes=0, error=f"{type(e).__name__}: {str(e)[:100]}")
        rows.append(row)
        time.sleep(PAUSE)
    return rows


def as_jpeg(data: bytes) -> bytes:
    from PIL import Image, ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    if im.mode not in ("RGB", "L"):
        im = im.convert("RGB")
    w, h = im.size
    if max(w, h) > HD_MAX:
        k = HD_MAX / max(w, h)
        im = im.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=88, optimize=True, progressive=True)
    return buf.getvalue()


def open_refs(path: str = OPEN_FILE) -> list[str]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = (data.get("objects") or data.get("refs") or []) if isinstance(data, dict) else data
    out = []
    for it in items:
        r = it if isinstance(it, str) else (it.get("ref") or it.get("objectId") or it.get("id"))
        if r:
            out.append(str(r))
    return out


def run_probe_hd(session, items: dict, ref: str) -> int:
    e = items.get(ref) or {}
    if not e.get("source_url"):
        log(f"{ref}: no source address in the manifest - nothing to probe"); return 1
    log(f"{ref}: the copy today came from\n  {e['source_url']}")
    rows = fetch_candidates(session, e["source_url"])
    for r in rows:
        px = "x".join(str(v) for v in r.get("pixels", [])) or "-"
        log(f"  {str(r.get('status')):>5}  {r.get('type', '-'):<11} {r.get('bytes', 0):>9,} B  {px:>11}  {r['url']}")
    best = max((r for r in rows if r.get("pixels")), key=lambda r: r["pixels"][0] * r["pixels"][1], default=None)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    os.makedirs(os.path.join(REPO, "data", "demo"), exist_ok=True)
    with open(os.path.join(REPO, "data", "demo", f"hd-probe-{stamp}.json"), "w", encoding="utf-8") as f:
        json.dump({"ref": ref, "source_url": e["source_url"], "rows": [{k: v for k, v in r.items() if k != "_data"} for r in rows]}, f, ensure_ascii=False, indent=1)
    if best:
        log(f"largest that answers: {best['pixels'][0]} x {best['pixels'][1]} px - {best['url']}")
        log("next: python data/mirror_images.py --upgrade-open --dry-run")
    else:
        log("no larger copy answered at any candidate address - keep this block (plan B: the Paris Musées API)")
    log(f"evidence: data/demo/hd-probe-{stamp}.json")
    return 0


def run_upgrade_open(session, cc, manifest: dict, items: dict, args) -> int:
    refs = open_refs()
    log(f"{len(refs)} open works on the list; {'DRY RUN - nothing written' if cc is None else 'container ' + CONTAINER}")
    n_up = n_same = n_none = n_fail = 0
    for i, ref in enumerate(refs, 1):
        e = items.get(ref) or {}
        try:
            cur = None
            if cc is not None and e.get("original"):
                try:
                    cur = image_pixels(cc.get_blob_client(e["original"]).download_blob().readall())
                except Exception:
                    cur = None
            cur = cur or tuple(e.get("pixels") or ()) or None
            rows = fetch_candidates(session, e.get("source_url") or "")
            best = max((r for r in rows if r.get("pixels")), key=lambda r: r["pixels"][0] * r["pixels"][1], default=None)
            cur_area = (cur[0] * cur[1]) if cur else 0
            if not best:
                n_none += 1; log(f"[{i}/{len(refs)}] {ref}: no larger copy answers"); continue
            if best["pixels"][0] * best["pixels"][1] <= cur_area * 1.2:
                n_same += 1; log(f"[{i}/{len(refs)}] {ref}: already the best copy ({'x'.join(map(str, cur)) if cur else '?'} px)"); continue
            line = f"[{i}/{len(refs)}] {ref}: {'x'.join(map(str, cur)) if cur else '?'} -> {best['pixels'][0]}x{best['pixels'][1]} px"
            if cc is None:
                n_up += 1; log(line + "  (dry run)"); continue
            hd = as_jpeg(best["_data"])
            meta = {"ref": ref, "source_url": best["url"], "upgraded_from": e.get("source_url") or "", "fetched": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "use": "open licence (CC0) - same work, same credit line"}
            upload(cc, f"{ref}/original.jpg", hd, "image/jpeg", meta, True)
            th = make_thumb(hd)
            if th:
                upload(cc, f"{ref}/thumb.jpg", th, "image/jpeg", meta, True)
            e.update({"original": f"{ref}/original.jpg", "thumb": f"{ref}/thumb.jpg" if th else e.get("thumb"),
                      "hd": {"source_url": best["url"], "pixels": image_pixels(hd), "bytes": len(hd), "upgraded": meta["fetched"],
                             "upgraded_from": e.get("source_url"), "previous_pixels": list(cur) if cur else None}})
            items[ref] = e
            n_up += 1; log(line + f"  uploaded ({len(hd)//1024} KB)")
        except Exception as ex:
            n_fail += 1; log(f"[{i}/{len(refs)}] {ref}: FAILED {type(ex).__name__}: {str(ex)[:160]}")
    log(f"\nupgraded {n_up} · already best {n_same} · no larger copy {n_none} · failed {n_fail}")
    if cc is not None and n_up:
        manifest["hd_upgrade"] = {"run": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "upgraded": n_up, "already_best": n_same, "none": n_none, "failed": n_fail}
        with open(args.manifest, "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=1)
        upload(cc, "_manifest/images_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"), "application/json", {"use": "manifest"}, True)
        log("next (laptop): .\\infra\\deploy-visitor.ps1  - a fresh picture cache; the hero fills the width from 900 px")
    return 0 if n_fail == 0 else 2


# ----------------------------------------------------------------------------- storage
def container_client():
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import BlobServiceClient
    cred = DefaultAzureCredential(exclude_interactive_browser_credential=True, process_timeout=90)
    return BlobServiceClient(ACCOUNT_URL, credential=cred).get_container_client(CONTAINER)


def upload(cc, name: str, data: bytes, content_type: str, metadata: dict, force: bool) -> str:
    from azure.storage.blob import ContentSettings
    bc = cc.get_blob_client(name)
    if not force and bc.exists():
        return "exists"
    bc.upload_blob(data, overwrite=True, content_settings=ContentSettings(content_type=content_type, cache_control="private, max-age=86400"),
                   metadata={k: str(v)[:250] for k, v in metadata.items()})
    return "uploaded"


# ----------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--records", default=os.path.join(REPO, "data", "curated", "joconde_candidates_500.json"))
    ap.add_argument("--manifest", default=os.path.join(REPO, "data", "curated", "images_manifest.json"))
    ap.add_argument("--parquet", help="the Joconde Parquet — used only if it has a column with image addresses")
    ap.add_argument("--limit", type=int, default=0, help="stop after N objects (test run)")
    ap.add_argument("--force", action="store_true", help="re-copy blobs that already exist")
    ap.add_argument("--no-thumbs", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="find and download, but upload nothing")
    ap.add_argument("--debug", action="store_true", help="print every request made to POP (status, type, size)")
    ap.add_argument("--probe-hd", metavar="REF", help="one object: what each larger candidate answers (status, type, bytes, pixels) - writes nothing")
    ap.add_argument("--upgrade-open", action="store_true", help="the open-licence works: replace the copy when a larger one answers (with --dry-run: report only)")
    args = ap.parse_args()
    global DEBUG
    DEBUG = args.debug
    if args.probe_hd or args.upgrade_open:
        import requests
        man: dict = {}
        if os.path.exists(args.manifest):
            with open(args.manifest, encoding="utf-8") as f:
                man = json.load(f)
        its = man.setdefault("images", {})
        sess = requests.Session(); sess.headers["User-Agent"] = UA
        if args.probe_hd:
            return run_probe_hd(sess, its, args.probe_hd)
        return run_upgrade_open(sess, None if args.dry_run else container_client(), man, its, args)

    import requests
    with open(args.records, encoding="utf-8") as f:
        records = json.load(f)
    records = records.get("records", records) if isinstance(records, dict) else records
    todo = [r for r in records if r.get("has_image") and (r.get("pop_url") or r.get("ref"))]
    log(f"{len(records):,} curated records; {len(todo):,} with an image; account {ACCOUNT_URL}, container {CONTAINER}")
    if args.limit:
        todo = todo[: args.limit]

    from_parquet = urls_from_parquet(args.parquet) if args.parquet else {}
    manifest: dict = {}
    if os.path.exists(args.manifest):
        with open(args.manifest, encoding="utf-8") as f:
            manifest = json.load(f)
    items = manifest.setdefault("images", {})
    manifest["about"] = ("Staff-only consultation copies of Joconde photographs mirrored from POP into the private container "
                         f"'{CONTAINER}'. Metadata: Licence Ouverte 2.0. Photographs: rights reserved by each source museum / "
                         "photographer — never published without a clearing media licence (Cachet).")

    session = requests.Session()
    session.headers["User-Agent"] = UA
    cc = None if args.dry_run else container_client()
    if cc is not None and not cc.exists():
        log(f"STOP: container '{CONTAINER}' not found on {ACCOUNT_URL} — create it (private) first"); return 1

    n_ok = n_skip = n_fail = n_nourl = 0
    t0 = time.time()
    for i, rec in enumerate(todo, 1):
        ref = str(rec["ref"])
        pop_url = rec.get("pop_url") or f"https://www.pop.culture.gouv.fr/notice/joconde/{ref}"
        try:
            prev = items.get(ref) or {}
            if not args.force and cc is not None and prev.get("original") and cc.get_blob_client(prev["original"]).exists():
                n_skip += 1          # a real copy exists — skip; entries that failed or had no address are retried
                continue
            urls = from_parquet.get(ref) or urls_from_api(session, ref) or urls_from_pop(session, pop_url, ref)
            if not urls:
                n_nourl += 1
                items[ref] = {"status": "no_image_address", "pop_url": pop_url}
                log(f"[{i}/{len(todo)}] {ref}: no image address found")
                continue
            data, ext = download(session, urls[0])
            thumb = None if args.no_thumbs else make_thumb(data)
            entry = {"original": f"{ref}/original{ext}", "thumb": f"{ref}/thumb.jpg" if thumb else None, "source_url": urls[0],
                     "all_source_urls": urls[:5], "pop_url": pop_url, "source_museum": rec.get("source_museum") or rec.get("museum_name"),
                     "source_city": rec.get("source_city") or rec.get("city"), "photo_credit": CREDITS.get(ref), "bytes": len(data),
                     "fetched": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "status": "ok"}
            if cc is not None:
                meta = {"ref": ref, "source_url": urls[0], "pop_url": pop_url, "fetched": entry["fetched"], "use": "staff-consultation-only"}
                s1 = upload(cc, entry["original"], data, {".png": "image/png", ".webp": "image/webp", ".tif": "image/tiff"}.get(ext, "image/jpeg"), meta, args.force)
                if thumb:
                    upload(cc, entry["thumb"], thumb, "image/jpeg", meta, args.force)
                entry["upload"] = s1
            items[ref] = entry
            n_ok += 1
            log(f"[{i}/{len(todo)}] {ref}: {len(data)//1024} KB{' + thumb' if thumb else ''} {'(dry run)' if cc is None else entry.get('upload','')}")
        except Exception as e:  # keep going; the manifest records the failure
            n_fail += 1
            items[ref] = {"status": "failed", "error": str(e)[:200], "pop_url": pop_url}
            log(f"[{i}/{len(todo)}] {ref}: FAILED {e}")
        finally:
            if i % 10 == 0:
                os.makedirs(os.path.dirname(args.manifest) or ".", exist_ok=True)
                with open(args.manifest, "w", encoding="utf-8") as f:
                    json.dump(manifest, f, ensure_ascii=False, indent=1)
            time.sleep(PAUSE)

    manifest["summary"] = {"copied": n_ok, "already_there": n_skip, "no_image_address": n_nourl, "failed": n_fail,
                           "run": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "seconds": round(time.time() - t0)}
    os.makedirs(os.path.dirname(args.manifest) or ".", exist_ok=True)
    with open(args.manifest, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    if cc is not None:
        upload(cc, "_manifest/images_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"),
               "application/json", {"use": "manifest"}, True)
    log(f"\ncopied {n_ok} · already there {n_skip} · no address {n_nourl} · failed {n_fail} · {round(time.time()-t0)} s → {args.manifest}")
    if not args.no_thumbs and n_ok and all(not (v.get("thumb")) for v in items.values() if v.get("status") == "ok"):
        log("note: no thumbnails were made — install Pillow (pip install pillow) and re-run with --force for fast card views")
    return 0 if n_fail == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
