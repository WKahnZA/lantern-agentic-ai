"""test_price_check.py - unit 30 (19 Oct 2026), unit 30b (19 Oct 2026): infra/price-check.ps1, the cost model v2 price check, offline.
A recorded price-list response, kept in this test (the Retail Prices API's own schema, EUR = USD x 0.88), is fed to the script's
rules and totals. Its names are Azure's own, taken from the first live run (19 Oct, 14:13) and from the price list's pages: AI Search
"Standard S1 Unit" listed as non-primary in France Central, APIM "Standard v2 Unit" beside "Standard v2 Secondary Unit", Front Door's
base fee per zone with Europe as "Zone 6", Container Apps and Flex Consumption with a EUR 0 row at the paid tier, Cosmos DB "Cont 30D
Bckp" beside "Cont 7D Bkup", Private Link under "Global", Defender plans by SKU ("Storage Storage Account", "Key Vault Node", Trial
rows), gpt-5.4 as "5.4 mini Inp Dz" / "5.4 opt Dz", text-embedding-3-large "-glbl" and "-grader" beside the Data Zone meter, Content
Safety's commitment tiers. Where the run showed no name (Cosmos DB autoscale, the alert rules, the standard test, Content Safety's
pay-as-you-go meters) the recording uses the likeliest name and says so; the live run with -Save settles them.
One rule each:
  - a tighter description leaves exactly one meter (each decoy above is in the recording and never taken);
  - every tier is used; a EUR 0 row is never the price; the free grant is applied once (from the list's tiers, or the plan's);
  - several meters at one price are one price; otherwise the preferences decide (Zone 6, the preferred meter, the primary listing);
  - a part that finds nothing searches wider (Global, every region, the product name), and every miss lists up to five nearest;
  - -Save writes what was read, gzipped, in the shape -Recorded reads (the dev box runs the round trip);
  - missing, ambiguous and implausible parts fall back to E (a second recording, REC_EDGE, holds those cases);
  - the EUR formatting (InvariantCulture); nothing calls the network; no two PowerShell names differ only by case.
Unit 34 (merged): a Cosmos DB read copy switched on in prod.bicepparam counts the Cosmos DB line twice (section 12).
Where PowerShell exists (the dev box), the script itself runs on both recordings and must give the reference's figures to the cent.
Elsewhere that half is skipped and said so.
    python infra/tests/test_price_check.py
"""
import copy, gzip, json, os, re, shutil, socket, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
SCRIPT = os.path.join(ROOT, "infra", "price-check.ps1")

# ------------------------------------------------------------------ network guard (loopback stays open: asyncio's socketpair on Windows)
ATTEMPTS = []
_connect, _gai = socket.socket.connect, socket.getaddrinfo
def _guard_connect(self, addr):
    if getattr(socket, "AF_UNIX", None) is not None and self.family == socket.AF_UNIX:
        return _connect(self, addr)
    if isinstance(addr, tuple) and addr and str(addr[0]) in ("127.0.0.1", "::1", "localhost"):
        return _connect(self, addr)
    ATTEMPTS.append(addr); raise OSError("test_price_check: network blocked")
def _guard_gai(host, *a, **k):
    if host in (None, "localhost", "127.0.0.1", "::1"):
        return _gai(host, *a, **k)
    ATTEMPTS.append(host); raise socket.gaierror("test_price_check: network blocked")
socket.socket.connect = _guard_connect; socket.getaddrinfo = _guard_gai

ok = 0; fails = []
def check(name, cond):
    global ok
    if cond: ok += 1
    else: fails.append(name)

SRC = open(SCRIPT, encoding="utf-8").read()
PLAN = json.loads(re.search(r"\$PlanJson = @'\r?\n(.*?)\r?\n'@", SRC, re.S).group(1))
PARTS = {p["id"]: p for l in PLAN["lines"] for p in l.get("parts", [])}

# ------------------------------------------------------------------ the reference: the script's rules, in Python
def rx(text, pattern):
    return True if not pattern else re.search(pattern, text or "", re.I) is not None
def kind_of(rest):
    r = (rest or "").lower()
    if "second" in r: return "second"
    if "hour" in r: return "hour"
    if re.search(r"\btb\b", r): return "tb"
    if re.search(r"\bgi?b\b", r): return "gb"
    if re.search(r"\bday", r): return "day"
    if "month" in r: return "month"
    return "count"
def unit_info(u):
    m = re.match(r"^\s*([0-9][0-9,\.]*)\s*([KkMmBb]?)\b\s*/?\s*(.*)$", u or "")
    if not m: return 1.0, kind_of(u)
    n = float(m.group(1).replace(",", "")) * {"K": 1e3, "M": 1e6, "B": 1e9}.get(m.group(2).upper(), 1)
    return n, kind_of(m.group(3))
def convert(q, dim, ui):
    m, k = ui
    if dim == "hour":
        if k == "hour": return q / m
        if k == "day": return q / (24 * m)
        if k == "month": return q / (730 * m)
    if dim == "month":
        if k in ("month", "count"): return q / m
        if k == "hour": return q * 730 / m
        if k == "day": return q * 730 / 24 / m
    if dim == "gb":
        if k == "gb": return q / m
        if k == "tb": return q / (1024 * m)
    if dim == "second":
        if k == "second": return q / m
        if k == "hour": return q / (3600 * m)
    if dim == "count" and k in ("count", "month"): return q / m
    return None

def items(rec, cur, svc, where, extra, max_pages):
    key = f"{cur}|{svc}|{where}" + (f"|{extra}" if extra else "")
    out = []
    for n, page in enumerate(p for p in (rec["queries"].get(key) or []) if p is not None):
        if n >= max_pages: break
        out += [x for x in page.get("Items") or [] if x is not None]
    return out

def steps(part):
    reg = part["region"]; st = [dict(name=reg, services=part["services"], region=reg, extra="", wide=False)]
    if reg not in ("*", "Global"): st.append(dict(name="Global", services=part["services"], region="Global", extra="", wide=False))
    if reg != "*": st.append(dict(name="every region", services=part["services"], region="*", extra=part.get("wide") or "", wide=True))
    for pn in part.get("products") or []:
        st.append(dict(name="product " + pn, services=[""], region="*", extra=f"productName eq '{pn}'", wide=True))
    if part.get("keyword"): st.append(dict(name="keyword " + part["keyword"], services=[""], region="*", extra=part["keyword"], wide=True))
    return st

def accept(part, step, it):
    reg, ar = part["region"], it.get("armRegionName") or ""
    if reg == "*": return rx(ar, part.get("regionRx") or "^(global)?$")
    if not step["wide"]: return True
    return ar.lower() in (reg.lower(), "global", "")

def all_text(it): return f"{it.get('productName') or ''} | {it.get('skuName') or ''} | {it.get('meterName') or ''}"

def select(part, step, rows):
    out = []
    for it in rows:
        if it.get("type") and it["type"] != "Consumption": continue
        if not accept(part, step, it): continue
        allt = all_text(it)
        if not (rx(it.get("location"), part.get("locationRx")) and rx(it.get("productName"), part.get("productRx")) and rx(it.get("skuName"), part.get("skuRx"))
                and rx(it.get("meterName"), part.get("meterRx")) and rx(allt, part.get("allRx"))): continue
        if part.get("excludeRx") and rx(allt, part["excludeRx"]): continue
        if convert(1.0, part["dim"], unit_info(it.get("unitOfMeasure"))) is None: continue
        out.append(it)
    return out

def fmt_price(v):
    s = ("%.8f" % v).rstrip("0").rstrip("."); return "\u20ac" + (s if s else "0")
def desc(it):
    loc = it.get("location") or it.get("armRegionName") or "no location"
    return f"{all_text(it)} ({it.get('unitOfMeasure') or ''}) - {loc} - {fmt_price(float(it.get('retailPrice') or 0))}"

def new_group(part, key, rows):
    by = {}
    for it in rows:
        tk = float(it.get("tierMinimumUnits") or 0)
        if tk not in by: by[tk] = it; continue
        cur = by[tk]; xp = float(it.get("retailPrice") or 0) > 0; cp = float(cur.get("retailPrice") or 0) > 0
        if xp != cp:
            if xp: by[tk] = it
            continue
        if str(it.get("effectiveStartDate")) > str(cur.get("effectiveStartDate")): by[tk] = it
    tiers = [by[k] for k in sorted(by)]
    first = tiers[0]; ui = unit_info(first.get("unitOfMeasure")); per = convert(1.0, part["dim"], ui)
    paid = [t for t in tiers if float(t.get("retailPrice") or 0) > 0]
    price = float(paid[0]["retailPrice"]) if paid else 0.0
    sig = ";".join(format(float(t.get("tierMinimumUnits") or 0) / per, ".10g") + "@" + format(float(t.get("retailPrice") or 0) * per, ".10g") for t in tiers)
    loc = first.get("location") or first.get("armRegionName") or ""
    return dict(key=key, tiers=tiers, first=first, ui=ui, price=price, paid=bool(paid), zero=any(float(t.get("retailPrice") or 0) == 0 for t in tiers),
                sig=sig, primary=any(r.get("isPrimaryMeterRegion") is not False for r in rows), meterName=first.get("meterName") or "", location=loc,
                desc=f"{all_text(first)} ({first.get('unitOfMeasure') or ''}) - {loc} - {fmt_price(price)}")

def groups(part, cands):
    by = {}
    for it in cands:
        k = it.get("meterId") or f"{it.get('productName')}|{it.get('skuName')}|{it.get('meterName')}|{it.get('unitOfMeasure')}"
        by.setdefault(k, []).append(it)
    return [new_group(part, k, v) for k, v in by.items()]

def same_sig(gs): return len({g["sig"] for g in gs}) == 1

def resolve(part, gs):
    pick = list(gs)
    if len(pick) == 1: return pick[0], pick
    if same_sig(pick): return pick[0], pick
    prefs = [("meter", v) for v in (part.get("prefer") or []) if v] + [("location", v) for v in (part.get("preferLocation") or []) if v] + [("primary", "")]
    for kind, prx in prefs:
        sub = [g for g in pick if (kind == "primary" and g["primary"]) or (kind == "meter" and rx(g["meterName"], prx)) or (kind == "location" and rx(g["location"], prx))]
        if not sub or len(sub) == len(pick): continue
        pick = sub
        if len(pick) == 1 or same_sig(pick): return pick[0], pick
    return None, pick

def nearest_count(pool):
    return min(5, len({desc(it).lower() for it in pool}))

def find(rec, part, cur):
    pool, cands, stepno, used = [], [], 0, None
    for st in steps(part):
        read = []
        for svc in st["services"]:
            read += items(rec, cur, svc, st["region"], st["extra"], 30 if st["wide"] else 300)
        pool += read
        cands = select(part, st, read)
        if cands: used = st["name"]; break
        stepno += 1
    if not cands: return {"status": "missing", "near": nearest_count(pool), "pool": pool, "nothing": not pool}
    gs = groups(part, cands)
    paid = [g for g in gs if g["paid"]]
    if not paid: return {"status": "implausible", "near": nearest_count(pool), "pool": pool, "free_only": True}
    g, left = resolve(part, paid)
    if g is None: return {"status": "ambiguous", "near": min(5, len(left)), "pool": pool, "left": left}
    return {"status": "found", "tiers": g["tiers"], "ui": g["ui"], "price": g["price"], "zero": g["zero"], "pool": pool, "group": g,
            "wider": stepno > 0, "step": used}

def tier_cost(tiers, q):
    c = 0.0
    for i, t in enumerate(tiers):
        lo = float(t.get("tierMinimumUnits") or 0); hi = float(tiers[i + 1].get("tierMinimumUnits") or 0) if i + 1 < len(tiers) else float("inf")
        u = min(q, hi) - lo
        if u > 0: c += u * float(t["retailPrice"])
    return c

def part_cost(part, hit):
    per = convert(1.0, part["dim"], hit["ui"]); per_unit = hit["price"] * per if per and per > 0 else 0.0
    ref = float(part.get("refUsd") or 0)
    if ref > 0 and (per_unit < 0.35 * ref or per_unit > 1.8 * ref): return None
    costs = []
    for i in range(3):
        q = convert(float(part["q"][i]), part["dim"], hit["ui"]); free = float(part.get("free") or 0)
        if free > 0 and not hit["zero"]: q = max(0.0, q - convert(free, part["dim"], hit["ui"]))
        costs.append(tier_cost(hit["tiers"], q))
    return costs

def reference(rec):
    R = {}
    for line in PLAN["lines"]:
        r = {"id": line["id"], "set": line["set"], "area": line["area"], "kind": line["kind"], "parts": [], "eur": [0.0] * 3, "usd": [0.0] * 3, "label": ""}
        for p in line.get("parts", []) if line["kind"] == "meter" else []:
            pr = {"id": p["id"], "status": "missing", "eur": [0.0] * 3, "usd": [0.0] * 3, "usdFound": False, "p": p, "near": 0}
            if p.get("noListPrice"):
                pr["status"] = "no list price"
            else:
                he = find(rec, p, "EUR"); pr["hit"] = he
                if he["status"] == "found":
                    ce = part_cost(p, he)
                    if ce is not None:
                        pr.update(status="found", eur=ce)
                        hu = find(rec, p, "USD")
                        if hu["status"] == "found":
                            cu = part_cost(p, hu)
                            if cu is not None: pr.update(usd=cu, usdFound=True)
                    else:
                        pr.update(status="implausible", near=nearest_count(he["pool"]))
                else:
                    pr.update(status=he["status"], near=he["near"])
            r["parts"].append(pr)
        R[line["id"]] = r
    se = sum(pr["eur"][1] for r in R.values() for pr in r["parts"] if pr["status"] == "found" and pr["usdFound"] and pr["usd"][1] > 0)
    su = sum(pr["usd"][1] for r in R.values() for pr in r["parts"] if pr["status"] == "found" and pr["usdFound"] and pr["usd"][1] > 0)
    rate = se / su
    for line in PLAN["lines"]:
        r = R[line["id"]]; fb = line.get("fallbackUsd") or [0, 0, 0]
        if r["kind"] == "measured":
            r["usd"] = [line["usdPerUnit"] * line["q"][i] for i in range(3)]; r["eur"] = [u * rate for u in r["usd"]]; r["label"] = "M"; continue
        if r["kind"] in ("estimate", "not-azure"):
            r["usd"] = list(map(float, fb)); r["eur"] = [u * rate for u in r["usd"]]; r["label"] = "E" if r["kind"] == "estimate" else "N"; continue
        found = [pr for pr in r["parts"] if pr["status"] == "found"]
        if not found:
            r["usd"] = list(map(float, fb)); r["eur"] = [u * rate for u in r["usd"]]; r["label"] = "E"; continue
        for pr in r["parts"]:
            if pr["status"] != "found":
                pr["usd"] = [pr["p"]["q"][i] * pr["p"]["refUsd"] for i in range(3)]; pr["eur"] = [u * rate for u in pr["usd"]]
            elif not pr["usdFound"]:
                pr["usd"] = [e / rate for e in pr["eur"]]
            for i in range(3):
                r["eur"][i] += pr["eur"][i]; r["usd"][i] += pr["usd"][i]
        r["label"] = "V" if len(found) == len(r["parts"]) else "V/E"
    def total(s, area=None):
        rs = [r for r in R.values() if r["set"] == s and (area is None or r["area"] == area)]
        return [sum(r["eur"][i] for r in rs) for i in range(3)] + [sum(r["usd"][1] for r in rs)]
    return R, rate, total

def fmt_eur(v, dec=0):
    return "\u20ac" + format(v, f",.{dec}f")

# ------------------------------------------------------------------ the recorded response (EUR = USD x 0.88)
FX = 0.88
def item(svc, region, product, sku, meter, unit, usd, tier=0.0, loc=None, mid=None, typ="Consumption", primary=True, start="2026-10-01T00:00:00Z"):
    return {"serviceName": svc, "armRegionName": region, "location": loc if loc is not None else (region or "Global"), "productName": product,
            "skuName": sku, "meterName": meter, "unitOfMeasure": unit, "retailPrice": usd, "unitPrice": usd, "tierMinimumUnits": tier,
            "type": typ, "isPrimaryMeterRegion": primary, "effectiveStartDate": start,
            "meterId": mid or f"{svc}/{product}/{sku}/{meter}/{unit}/{region}".lower()}
FC, SC = "francecentral", "swedencentral"
AFDS = "Azure Front Door Service"
def zones(sku, meter, unit, prices, tiers=None):
    # one meter per Front Door zone (Zone 1 North America ... Zone 6 Europe ...), as the price list lists them
    out = []
    for z, usd in prices.items():
        for tmin, tusd in (tiers or {}).get(z, [(0.0, usd)]):
            out.append(item(AFDS, "Zone " + str(z), "Azure Front Door", sku, meter, unit, tusd, tier=tmin, loc="Zone " + str(z)))
    return out
USD = {
 ("Azure Cognitive Search", FC): [[
    item("Azure Cognitive Search", FC, "Azure AI Search", "Standard S1", "Standard S1 Unit", "1 Hour", 0.336, primary=False, mid="s1-shared-meter"),
    item("Azure Cognitive Search", FC, "Azure AI Search", "Standard S1 CC", "Standard S1 CC Unit", "1 Hour", 0.4032),
    item("Azure Cognitive Search", FC, "Azure AI Search", "Basic", "Basic Unit", "1 Hour", 0.101, primary=False, mid="basic-shared-meter"),
    item("Azure Cognitive Search", FC, "Azure AI Search", "Basic CC", "Basic CC Unit", "1 Hour", 0.1212),
    item("Azure Cognitive Search", FC, "Azure AI Search", "Standard S1", "Standard S1 Unit", "1 Hour", 0.2, typ="Reservation", mid="res")]],
 ("API Management", FC): [[
    item("API Management", FC, "API Management", "Standard v2", "Standard v2 Unit", "1 Hour", 0.9589),
    item("API Management", FC, "API Management", "Standard v2", "Standard v2 Secondary Unit", "1 Hour", 0.4795),
    item("API Management", FC, "API Management", "Basic v2", "Basic v2 Unit", "1 Hour", 0.2055),
    item("API Management", FC, "API Management", "Basic v2", "Basic v2 Secondary Unit", "1 Hour", 0.1028)]],
 (AFDS, "*"): [
    zones("Premium", "Premium Base Fees", "1/Month", {z: 330.0 for z in range(1, 10)})
    + zones("Premium", "Premium Requests", "10K", {1: 0.010, 2: 0.012, 6: 0.0105, 9: 0.0125})
    + zones("Premium", "Premium Data Transfer Out", "1 GB", {1: 0.083, 2: 0.115, 6: 0.083},
            tiers={1: [(0.0, 0.083), (10240.0, 0.066)], 2: [(0.0, 0.115), (10240.0, 0.098)], 6: [(0.0, 0.083), (10240.0, 0.066)]})
    + zones("Premium", "Premium Data Transfer from Edge to Origin", "1 GB", {6: 0.02}),
    zones("Standard", "Standard Base Fees", "1/Month", {z: 35.0 for z in range(1, 10)})
    + zones("Standard", "Standard Requests", "10K", {1: 0.0075, 6: 0.009})
    + zones("Standard", "Standard Data Transfer Out", "1 GB", {1: 0.083, 6: 0.083})],
 ("Azure Container Apps", FC): [[
    item("Azure Container Apps", FC, "Azure Container Apps", "Standard", "Standard vCPU Active Usage", "1 Second", 0.000024, mid="aca-cpu-active", start="2022-06-01T00:00:00Z"),
    item("Azure Container Apps", FC, "Azure Container Apps", "Standard", "Standard vCPU Active Usage", "1 Second", 0.0, mid="aca-cpu-active", start="2026-09-01T00:00:00Z"),
    item("Azure Container Apps", FC, "Azure Container Apps", "Standard", "Standard vCPU Idle Usage", "1 Second", 0.000003),
    item("Azure Container Apps", FC, "Azure Container Apps", "Standard", "Standard Memory Active Usage", "1 GiB Second", 0.0, mid="aca-mem-active"),
    item("Azure Container Apps", FC, "Azure Container Apps", "Standard", "Standard Memory Active Usage", "1 GiB Second", 0.000003, tier=360000, mid="aca-mem-active"),
    item("Azure Container Apps", FC, "Azure Container Apps", "Standard", "Standard Memory Idle Usage", "1 GiB Second", 0.000003, mid="aca-mem-idle"),
    item("Azure Container Apps", FC, "Azure Container Apps", "Standard", "Standard Memory Idle Usage", "1 GiB Second", 0.0, mid="aca-mem-idle-free"),
    item("Azure Container Apps", FC, "Azure Container Apps", "Standard", "Standard Requests", "1M", 0.0),
    item("Azure Container Apps", FC, "Azure Container Apps", "Standard", "Standard Requests", "1M", 0.40, tier=2),
    item("Azure Container Apps", FC, "Azure Container Apps", "Dedicated", "Dedicated vCPU Usage", "1 Hour", 0.0571),
    item("Azure Container Apps", FC, "Azure Container Apps", "Environment", "Environment Private Endpoint", "1 Hour", 0.1)]],
 ("Functions", FC): [[
    item("Functions", FC, "Flex Consumption", "On Demand", "On Demand Execution Time", "1 GB Second", 0.000026, mid="flex-gbs", start="2024-11-01T00:00:00Z"),
    item("Functions", FC, "Flex Consumption", "On Demand", "On Demand Execution Time", "1 GB Second", 0.0, mid="flex-gbs", start="2026-08-01T00:00:00Z"),
    item("Functions", FC, "Flex Consumption", "On Demand", "On Demand Total Executions", "10", 0.000004, mid="flex-exec", start="2024-11-01T00:00:00Z"),
    item("Functions", FC, "Flex Consumption", "On Demand", "On Demand Total Executions", "10", 0.0, mid="flex-exec", start="2026-08-01T00:00:00Z"),
    item("Functions", FC, "Flex Consumption", "Always Ready", "Always Ready Execution Time", "1 GB Second", 0.0000162),
    item("Functions", FC, "Flex Consumption", "Always Ready", "Always Ready Baseline", "1 GB Second", 0.000004)]],
 ("Azure Cosmos DB", FC): [[   # autoscale: the likeliest name (the run showed none)
    item("Azure Cosmos DB", FC, "Azure Cosmos DB autoscale", "RUs", "100 RU/s", "1 Hour", 0.012),
    item("Azure Cosmos DB", FC, "Azure Cosmos DB autoscale", "RUs", "100 Multi-master RU/s", "1 Hour", 0.024),
    item("Azure Cosmos DB", FC, "Azure Cosmos DB", "RUs", "100 RU/s", "1 Hour", 0.008),
    item("Azure Cosmos DB", FC, "Azure Cosmos DB", "RUs", "Data Stored", "1 GB/Month", 0.25),
    item("Azure Cosmos DB", FC, "Azure Cosmos DB", "Free Tier", "Data Stored", "1 GB/Month", 0.0),
    item("Azure Cosmos DB", FC, "Azure Cosmos DB", "RUs", "Analytical Storage Data Stored", "1 GB/Month", 0.03),
    item("Azure Cosmos DB", FC, "Azure Cosmos DB - PITR", "Backup", "Cont 30D Bckp Continuous Backup", "1 GB", 0.20),
    item("Azure Cosmos DB", FC, "Azure Cosmos DB - PITR", "Cont 7D Bkup", "Cont 7D Bkup Continuous Backup", "1 GB", 0.0)]],
 ("Redis Cache", FC): [[
    item("Redis Cache", FC, "Azure Managed Redis - Balanced", "B1", "B1 Cache Instance", "1 Hour", 0.0371),
    item("Redis Cache", FC, "Azure Managed Redis - Balanced", "B0", "B0 Cache Instance", "1 Hour", 0.018),
    item("Redis Cache", FC, "Azure Managed Redis - Balanced", "B10", "B10 Cache Instance", "1 Hour", 0.28),
    item("Redis Cache", FC, "Azure Managed Redis - Balanced", "B1", "B1 Non-HA Cache Instance", "1 Hour", 0.0186)]],
 ("Container Registry", FC): [[
    item("Container Registry", FC, "Container Registry", "Basic", "Basic Registry Unit", "1/Day", 0.167)]],
 ("Container Registry", "Global"): [[
    item("Container Registry", "Global", "Container Registry", "Premium", "Premium Registry Unit", "1/Day", 1.667),
    item("Container Registry", "Global", "Container Registry", "Premium", "Premium Geo Replication Unit", "1/Day", 1.667)]],
 ("Storage", FC): [[
    item("Storage", FC, "General Block Blob v2", "Hot GZRS", "Hot GZRS Data Stored", "1 GB/Month", 0.045),
    item("Storage", FC, "General Block Blob v2", "Hot GZRS", "Hot GZRS Data Stored", "1 GB/Month", 0.0432, tier=51200),
    item("Storage", FC, "General Block Blob v2", "Hot GZRS", "Hot GZRS Write Operations", "10K", 0.11)], [
    item("Storage", FC, "General Block Blob v2", "Hot ZRS", "Hot ZRS Data Stored", "1 GB/Month", 0.023)]],
 ("Storage", SC): [[
    item("Storage", SC, "General Block Blob v2", "Cool ZRS", "Cool ZRS Data Stored", "1 GB/Month", 0.0125)]],
 ("Key Vault", FC): [[
    item("Key Vault", FC, "Key Vault", "Standard", "Operations", "10K", 0.03, primary=False, mid="kv-ops-shared"),
    item("Key Vault", FC, "Key Vault", "Standard", "Advanced Key Operations", "10K", 0.15),
    item("Key Vault", FC, "Key Vault", "Premium", "Operations", "10K", 0.03)]],
 ("Virtual Network", "Global"): [[
    item("Virtual Network", "Global", "Virtual Network Private Link", "Standard", "Standard Private Endpoint", "1 Hour", 0.01),
    item("Virtual Network", "Global", "Virtual Network Private Link", "Standard", "Standard Data Processed - Ingress", "1 GB", 0.01, mid="pl-in"),
    item("Virtual Network", "Global", "Virtual Network Private Link", "Standard", "Standard Data Processed - Ingress", "1 GB", 0.006, tier=1000000, mid="pl-in"),
    item("Virtual Network", "Global", "Virtual Network Private Link", "Standard", "Standard Data Processed - Ingress", "1 GB", 0.004, tier=5000000, mid="pl-in"),
    item("Virtual Network", "Global", "Virtual Network Private Link", "Standard", "Standard Data Processed - Egress", "1 GB", 0.01, mid="pl-out"),
    item("Virtual Network", "Global", "Virtual Network Private Link", "Standard", "Standard Data Processed - Egress", "1 GB", 0.006, tier=1000000, mid="pl-out")]],
 ("Log Analytics", FC): [[
    item("Log Analytics", FC, "Log Analytics", "Analytics Logs", "Analytics Logs Data Ingestion", "1 GB", 0.0, mid="la"),
    item("Log Analytics", FC, "Log Analytics", "Analytics Logs", "Analytics Logs Data Ingestion", "1 GB", 2.76, tier=5, mid="la"),
    item("Log Analytics", FC, "Log Analytics", "Pay-as-you-go", "Pay-as-you-go Data Ingestion", "1 GB", 2.76),
    item("Log Analytics", FC, "Log Analytics", "Basic Logs", "Basic Logs Data Ingestion", "1 GB", 0.6)]],
 ("Application Insights", FC): [[
    item("Application Insights", FC, "Application Insights", "Classic", "Classic Ping Test", "1/Month", 0.0)]],
 ("Application Insights", "*"): [[   # the standard test and the alert rules: the likeliest names, listed with no region
    item("Application Insights", "", "Application Insights", "Standard Web Test", "Standard Web Test Execution", "1", 0.0006, loc=""),
    item("Application Insights", "", "Application Insights", "Multi-step Web Test", "Multi-step Web Test", "1/Month", 10.0, loc="")]],
 ("Azure Monitor", "*"): [[
    item("Azure Monitor", "", "Azure Monitor", "Alerts", "Alerts Metrics Monitored", "1/Month", 0.10, loc=""),
    item("Azure Monitor", "", "Azure Monitor", "Alerts", "Alerts Metrics Monitored Dynamic Threshold", "1/Month", 0.20, loc=""),
    item("Azure Monitor", "", "Azure Monitor", "Alerts", "Alerts Log Monitored at 5 Minute Frequency", "1/Month", 1.50, loc=""),
    item("Azure Monitor", "", "Azure Monitor", "Alerts", "Alerts Log Monitored at 1 Minute Frequency", "1/Month", 3.00, loc=""),
    item("Azure Monitor", "", "Azure Monitor", "Alerts", "Alerts SMS Notification", "1", 0.0065, loc=""),
    item("Azure Monitor", "westeurope", "Azure Monitor", "Alerts", "Alerts Metrics Monitored", "1/Month", 0.12)]],
 ("Microsoft Defender for Cloud", "*"): [[
    item("Microsoft Defender for Cloud", FC, "Microsoft Defender for Cloud", "Storage Storage Account", "Storage Storage Account Defender Workload Unit", "1/Hour", round(10 / 730, 10), mid="dfs"),
    item("Microsoft Defender for Cloud", "westeurope", "Microsoft Defender for Cloud", "Storage Storage Account", "Storage Storage Account Defender Workload Unit", "1/Hour", round(10 / 730, 10), mid="dfs", primary=False),
    item("Microsoft Defender for Cloud", FC, "Microsoft Defender for Cloud", "Storage Trial Storage Account", "Storage Trial Storage Account Defender Workload Unit", "1/Hour", 0.0),
    item("Microsoft Defender for Cloud", FC, "Microsoft Defender for Cloud", "Key Vault Node", "Key Vault Node Defender Workload Unit", "1/Hour", round(0.25 / 730, 10)),
    item("Microsoft Defender for Cloud", FC, "Microsoft Defender for Cloud", "Key Vault Trial Node", "Key Vault Trial Node Defender Workload Unit", "1/Hour", 0.0),
    item("Microsoft Defender for Cloud", FC, "Microsoft Defender for Azure Cosmos DB", "Standard", "Standard 100 RU/s", "1/Hour", 0.0012),
    item("Microsoft Defender for Cloud", FC, "Microsoft Defender for Azure Cosmos DB", "Standard Trial", "Standard Trial 100 RU/s", "1/Hour", 0.0),
    item("Microsoft Defender for Cloud", FC, "Microsoft Defender for AI Services", "Standard", "Standard Tokens", "1K", 0.0008),
    item("Microsoft Defender for Cloud", FC, "Microsoft Defender for AI Services", "Trial", "Trial Tokens", "1K", 0.0),
    item("Microsoft Defender for Cloud", FC, "Microsoft Defender for Cloud", "AI Services 1K tokens", "AI Services 1K tokens Defender Workload Unit", "1/Hour", 0.0011),
    item("Microsoft Defender for Cloud", FC, "Defender for APIs", "Per Sub Billing P3", "Per Sub Billing P3 Subscription", "1 Hour", 0.95),
    item("Microsoft Defender for Cloud", FC, "Microsoft Defender for PostgreSQL", "Standard Trial", "Standard Trial Node", "1/Month", 0.0)]],
 ("Foundry Models", FC): [[
    item("Foundry Models", FC, "Azure OpenAI GPT5", "5.4 mini Inp Dz", "5.4 mini Inp Dz 1M Tokens", "1M", 0.825),
    item("Foundry Models", FC, "Azure OpenAI GPT5", "5.4 mini opt Dz", "5.4 mini opt Dz 1M Tokens", "1M", 4.95),
    item("Foundry Models", FC, "Azure OpenAI GPT5", "5.4 mini Inp Gl", "5.4 mini Inp Gl 1M Tokens", "1M", 0.75),
    item("Foundry Models", FC, "Azure OpenAI GPT5", "5.4 mini cd Inp Dz", "5.4 mini cd Inp Dz 1M Tokens", "1M", 0.0825),
    item("Foundry Models", FC, "Azure OpenAI GPT5", "5.4 inp Dz", "5.4 inp Dz 1M Tokens", "1M", 2.75),
    item("Foundry Models", FC, "Azure OpenAI GPT5", "5.4 opt Dz", "5.4 opt Dz 1M Tokens", "1M", 16.5),
    item("Foundry Models", FC, "Azure OpenAI GPT5", "5.4 inp Gl", "5.4 inp Gl 1M Tokens", "1M", 2.5)], [
    item("Foundry Models", FC, "Azure OpenAI GPT5", "5.4 pro inp Dz", "5.4 pro inp Dz 1M Tokens", "1M", 33.0),
    item("Foundry Models", FC, "Azure OpenAI GPT5", "5.4 nano inp Dz", "5.4 nano inp Dz 1M Tokens", "1M", 0.22),
    item("Foundry Models", FC, "Azure OpenAI GPT5", "GPT 5 Mini Batch Inpt DZone", "GPT 5 Mini Batch Inpt DZone 1M Tokens", "1M", 0.1375),
    item("Foundry Models", FC, "Azure OpenAI", "text-embedding-3-large-glbl", "text-embedding-3-large-glbl Tokens", "1K", 0.00013),
    item("Foundry Models", FC, "Azure OpenAI", "text-embedding-3-large-grader", "text-embedding-3-large-grader Tokens", "1K", 0.00013),
    item("Foundry Models", FC, "Azure OpenAI", "text-embedding-3-large-DZ", "text-embedding-3-large-DZ Tokens", "1K", 0.000143),
    item("Foundry Models", FC, "Azure OpenAI", "text-embedding-3-large", "text-embedding-3-large Tokens", "1K", 0.00015)]],
 ("Cognitive Services", FC): [[   # Content Safety pay-as-you-go: the likeliest names (the run showed only the commitment tiers)
    item("Cognitive Services", FC, "Content Safety", "Standard", "Standard Text Records", "1K", 0.38),
    item("Cognitive Services", FC, "Content Safety", "Standard", "Standard Images", "1K", 0.75),
    item("Cognitive Services", FC, "Content Safety", "Commitment Tier Image Azure 250K", "Commitment Tier Image Azure 250K CT Overage Transactions", "1K", 0.6),
    item("Cognitive Services", FC, "Content Safety", "Commitment Tier Image Azure 250K", "Commitment Tier Image Azure 250K Unit", "1/Month", 150.0),
    item("Cognitive Services", FC, "Content Safety", "Commitment Tier Image Conn 250K", "Commitment Tier Image Conn 250K CT Overage Transactions", "1K", 0.6),
    item("Cognitive Services", FC, "Content Safety", "Free", "Free Text Records", "1K", 0.0),
    item("Cognitive Services", FC, "Azure Speech", "Live Interpreter Text Output", "Live Interpreter Text Output Characters", "1M", 10.0)]],
}

def recording(src):
    q = {}
    for cur, fx in (("USD", 1.0), ("EUR", FX)):
        for (svc, where, *extra), pages in src.items():
            out = []
            for i, pg in enumerate(pages):
                its = [dict(x, retailPrice=round(x["retailPrice"] * fx, 10), unitPrice=round(x["unitPrice"] * fx, 10), currencyCode=cur) for x in pg]
                out.append({"BillingCurrency": cur, "CustomerEntityId": "Default", "CustomerEntityType": "Retail", "Items": its,
                            "NextPageLink": f"recorded:{i + 1}" if i + 1 < len(pages) else None, "Count": len(its)})
            q[f"{cur}|{svc}|{where}" + (f"|{extra[0]}" if extra else "")] = out
    return {"recorded": "unit 30b test response: the Retail Prices API's schema (api-version 2023-01-01-preview), EUR = USD x 0.88", "queries": q}

# the edge cases: a EUR 0 meter only, two image meters at different prices, Key Vault at ten times its price, no monitoring meter
# at all, and Container Registry found only by its product name
EDGE = copy.deepcopy(USD)
EDGE[("Azure Container Apps", FC)][0] = [x for x in EDGE[("Azure Container Apps", FC)][0] if not (x["meterName"] == "Standard vCPU Active Usage" and x["retailPrice"] > 0)]
EDGE[("Cognitive Services", FC)][0].append(item("Cognitive Services", FC, "Content Safety", "S1", "S1 Images", "1K", 0.9))
EDGE[("Key Vault", FC)][0][0] = dict(EDGE[("Key Vault", FC)][0][0], retailPrice=0.3, unitPrice=0.3)
for k in [("Application Insights", FC), ("Application Insights", "*"), ("Azure Monitor", "*"), ("Redis Cache", FC)]: EDGE.pop(k)
EDGE[("", "*", "contains(meterName,'Alert')")] = [[dict(x, serviceName="Azure Monitor Alerts") for x in USD[("Azure Monitor", "*")][0]]]
for k in [("Container Registry", FC), ("Container Registry", "Global")]: EDGE.pop(k)
EDGE[("", "*", "productName eq 'Container Registry'")] = [[
    item("Azure Container Registry", FC, "Container Registry", "Premium", "Premium Registry Unit", "1/Day", 1.667),
    item("Azure Container Registry", "westeurope", "Container Registry", "Premium", "Premium Registry Unit", "1/Day", 1.667)]]

REC, REC_EDGE = recording(USD), recording(EDGE)
R, RATE, TOTAL = reference(REC)
RE, RATE_E, TOTAL_E = reference(REC_EDGE)
near = lambda a, b, tol=0.005: abs(a - b) <= tol
st = lambda RR, pid: next(pr for r in RR.values() for pr in r["parts"] if pr["id"] == pid)

# ------------------------------------------------------------------ 1. the plan (the table at the top of the script)
ids = [l["id"] for l in PLAN["lines"]]; pids = [p["id"] for l in PLAN["lines"] for p in l.get("parts", [])]
check("plan: line and part ids are unique", len(ids) == len(set(ids)) and len(pids) == len(set(pids)))
check("plan: every part has a source, three quantities, a known unit and a reference price", all(
      p.get("src") and len(p["q"]) == 3 and p["dim"] in ("hour", "gb", "second", "count", "month") and p.get("refUsd", 0) > 0
      for l in PLAN["lines"] for p in l.get("parts", [])))
check("plan: every meter line has cost-model.md's figure to fall back to", all(len(l.get("fallbackUsd") or []) == 3 for l in PLAN["lines"] if l["kind"] != "measured"))
check("plan: what-if lines replace a line that exists", all(l["replaces"] in ids for l in PLAN["lines"] if l["set"] == "whatif"))
check("plan: Folio is the M2 run 4 measurement, $0.0335 a record", next(l for l in PLAN["lines"] if l["id"] == "folio")["usdPerUnit"] == 0.0335
      and "M2 run 4" in next(l for l in PLAN["lines"] if l["id"] == "folio")["src"])
check("plan: no line is marked 'not an Azure meter', and no part as 'no list price' (none known)",
      not any(l["kind"] == "not-azure" for l in PLAN["lines"]) and not any(p.get("noListPrice") for p in PARTS.values()))
bp = open(os.path.join(ROOT, "infra", "bicep", "prod.bicepparam"), encoding="utf-8").read()
scale = {m.group(1): (int(m.group(2)), float(m.group(3)), float(m.group(4))) for m in
         re.finditer(r"(\w+): \{ min: (\d+), max: \d+(?:, concurrency: \d+)?, cpu: '([\d.]+)', memory: '([\d.]+)Gi' \}", bp)}
vcpu = sum(n * c for n, c, _ in scale.values()); mem = sum(n * g for n, _, g in scale.values())
aca = {p["id"]: p for p in next(l for l in PLAN["lines"] if l["id"] == "aca")["parts"]}
check(f"plan: Container Apps quantities follow prod.bicepparam's replicas and sizes ({vcpu} vCPU, {mem} GiB always on)",
      set(scale) == {"workbench", "agents", "visitor"} and aca["aca.cpu.active"]["q"] == [round(vcpu * 2628000 * a) for a in (0.2, 0.3, 0.5)]
      and aca["aca.mem.active"]["q"] == [round(mem * 2628000 * a) for a in (0.2, 0.3, 0.5)]
      and all(aca["aca.cpu.active"]["q"][i] + aca["aca.cpu.idle"]["q"][i] == vcpu * 2628000 for i in range(3)))
reps = re.search(r"publicReplicas: (\d+)\s+researchReplicas: (\d+)", bp)
check("plan: AI Search quantity follows prod.bicepparam's replicas", reps and PARTS["search.s1"]["q"][1] == (int(reps.group(1)) + int(reps.group(2))) * 730)
check("plan: the model parts use Azure's own names (5.4 mini Inp Dz / 5.4 opt Dz; no 'gpt' needed) and the Data Zone deployments of the templates",
      rx("5.4 mini Inp Dz 1M Tokens", PARTS["echo.in"]["meterRx"]) and rx("5.4 mini | 5.4 mini Inp Dz | 5.4 mini Inp Dz 1M Tokens", PARTS["echo.in"]["allRx"])
      and rx("5.4 opt Dz 1M Tokens", PARTS["tr.out"]["meterRx"]) and not rx("5.4 mini opt Dz 1M Tokens", PARTS["tr.out"]["meterRx"])
      and any("DataZoneStandard" in open(os.path.join(d, f), encoding="utf-8").read() for d, _, fs in os.walk(os.path.join(ROOT, "infra", "bicep")) for f in fs if f.endswith(".bicep")))
check("plan: Private Link is priced under 'Global'; Front Door's Europe is Zone 6 (Zone 1 is North America)",
      all(PARTS[i]["region"] == "Global" for i in ("pe.hours", "pe.in", "pe.out", "demo.pe.hours"))
      and all(PARTS[i]["preferLocation"][0] == r"\bZone 6\b" for i in ("afd.base", "afd.req", "afd.out", "w.afd.req", "w.afd.out"))
      and not any("Zone 1" in json.dumps(p) for p in PARTS.values()))

# ------------------------------------------------------------------ 2. one meter each: the decoys from the live run are never taken
sp = lambda pid: st(R, pid)["hit"]["group"]["first"]["meterName"] if st(R, pid)["status"] == "found" else None
check("AI Search: 'Standard S1 Unit', listed as non-primary in France Central, is taken (not the CC unit, not the reservation)",
      R["search"]["label"] == "V" and sp("search.s1") == "Standard S1 Unit" and all(near(x, 2920 * 0.336 * FX) for x in R["search"]["eur"]))
check("API Management: 'Standard v2 Unit', not 'Standard v2 Secondary Unit' (EUR 616.00 at 0.9589 x 730 x 0.88)",
      R["apim"]["label"] == "V" and sp("apim.stdv2") == "Standard v2 Unit" and near(R["apim"]["eur"][1], 730 * 0.9589 * FX))
check("Cosmos DB: autoscale 100 RU/s (not multi-master, not standard 100 RU/s); 'Data Stored' of RUs (not Free Tier); 'Cont 30D Bckp' (not 7D)",
      R["cosmos"]["label"] == "V" and near(R["cosmos"]["eur"][1], (9125 * 0.012 + 20 * 0.25 + 20 * 0.20) * FX))
check("Defender: Storage Storage Account, Key Vault Node, Cosmos DB and AI tokens by SKU - every Trial row set aside",
      all(st(R, i)["status"] == "found" for i in ("def.storage", "def.kv", "def.cosmos", "def.ai"))
      and near(st(R, "def.storage")["eur"][1], 3 * 730 * round(10 / 730, 10) * FX) and near(st(R, "def.ai")["eur"][1], 342000 * 0.0008 * FX))
check("Echo (gpt-5.4-mini, Data Zone): 'Inp Dz' and 'opt Dz' - not Global, not cached, not batch, not GPT 5 Mini",
      R["echo"]["label"] == "V" and near(R["echo"]["eur"][1], (270 * 0.825 + 36 * 4.95) * FX))
check("translation (gpt-5.4, Data Zone): '5.4 inp Dz' and '5.4 opt Dz' - never mini, nano or pro",
      R["translate"]["label"] == "V" and near(R["translate"]["eur"][1], (8.1 * 2.75 + 8.1 * 16.5) * FX))
check("embeddings: the Data Zone meter is preferred over the regional one; -glbl and -grader are set aside",
      st(R, "embed")["status"] == "found" and sp("embed") == "text-embedding-3-large-DZ Tokens" and near(st(R, "embed")["eur"][1], 6200 * 0.000143 * FX))
check("Content Safety: pay-as-you-go text and images; the commitment tiers and Azure Speech's text meters are set aside",
      R["safety"]["label"] == "V" and near(R["safety"]["eur"][1], (155 * 0.38 + 1.667 * 0.75) * FX))
check("Log Analytics: two ingestion meters, the plan's preferred one is taken; 20 GB with the list's own 5 GB free tier",
      R["logs"]["label"] == "V" and near(R["logs"]["eur"][1], 15 * 2.76 * FX))

# ------------------------------------------------------------------ 3. tiers: every tier, a EUR 0 row never the price, the free grant once
aca_usd = (1971000 - 180000) * 0.000024 + 4599000 * 0.000003 + (3942000 - 360000) * 0.000003 + 9198000 * 0.000003 + 0.0
check(f"Container Apps: a EUR 0 row at the paid tier is not the price, the grant is taken once - from the plan (vCPU) or from the list (memory) ({R['aca']['eur'][1]:.4f})",
      R["aca"]["label"] == "V" and near(R["aca"]["eur"][1], aca_usd * FX) and near(R["aca"]["eur"][2], ((3285000 - 180000) * 0.000024 + 3285000 * 0.000003 + (6570000 - 360000) * 0.000003 + 6570000 * 0.000003 + 1 * 0.40) * FX))
check("Container Apps: a second meter with only EUR 0 rows (memory idle) is set aside, never the price",
      st(R, "aca.mem.idle")["status"] == "found" and near(st(R, "aca.mem.idle")["eur"][1], 9198000 * 0.000003 * FX))
func_high = (150000 - 100000) * 0.000026 + (500000 - 250000) / 10 * 0.000004
check("Functions (Flex): the paid row wins over a newer EUR 0 row; the plan's grant then applies once (expected 0, high EUR 1.23)",
      R["func"]["label"] == "V" and near(R["func"]["eur"][1], 0.0) and near(R["func"]["eur"][2], func_high * FX))
check("Front Door data out: the tiers of the Zone 6 meter (first 10 TB at 0.083)", near(st(R, "afd.out")["eur"][1], 150 * 0.083 * FX))
check("Private Link: data processed through its tiers (1 PB at 0.01 first)", near(st(R, "pe.in")["eur"][2], 500 * 0.01 * FX))
check("paging: the Storage line reads both pages of the price list (Hot GZRS on page 1, Hot ZRS on page 2)",
      R["storage"]["label"] == "V" and near(R["storage"]["eur"][1], (50 * 0.045 + 1 * 0.023 + 100 * 0.0125) * FX))

# ------------------------------------------------------------------ 4. one price: the same price everywhere, else the preferences
check("Front Door base fee: nine zone listings at one price are one price (EUR 290.40 a month)",
      st(R, "afd.base")["status"] == "found" and near(st(R, "afd.base")["eur"][1], 330 * FX))
check("Front Door requests: four zones at different prices - Zone 6 (Europe) is taken, not Zone 1 (North America)",
      st(R, "afd.req")["status"] == "found" and st(R, "afd.req")["hit"]["group"]["location"] == "Zone 6" and near(st(R, "afd.req")["eur"][1], 150 * 0.0105 * FX))
check("Front Door line: base + Zone 6 requests + Zone 6 data out (edge-to-origin ignored)", R["afd"]["label"] == "V" and
      near(R["afd"]["eur"][1], (330 + 150 * 0.0105 + 150 * 0.083) * FX))
check("Defender for Storage: the same meter listed in two regions is one meter (westeurope is outside regionRx anyway)",
      st(R, "def.storage")["status"] == "found" and len(st(R, "def.storage")["hit"]["group"]["tiers"]) == 1)

# ------------------------------------------------------------------ 5. the wider search, and the five nearest for every miss
check("Container Registry: nothing Premium in France Central, so 'Global' is searched and the Premium Registry Unit found there",
      st(R, "acr.premium")["status"] == "found" and st(R, "acr.premium")["hit"]["step"] == "Global" and near(R["acr"]["eur"][1], 730 / 24 * 1.667 * FX))
check("monitoring: nothing in France Central or under 'Global', so every region is searched; rows with no region are taken, westeurope is not",
      R["monitor"]["label"] == "V" and st(R, "mon.metric")["hit"]["step"] == "every region" and near(R["monitor"]["eur"][1], (52560 * 0.0006 + 7 * 0.10 + 4 * 1.50) * FX))
check("Resource Manager (no such meter in the recording): missing after every search, five nearest meters listed, the part at its reference, Defender V/E",
      st(R, "def.arm")["status"] == "missing" and st(R, "def.arm")["near"] == 5 and R["defender"]["label"] == "V/E"
      and near(R["defender"]["eur"][1], (30 + 0.25 + 7300 * 0.0012 + 342000 * 0.0008) * FX + 5 * RATE))
check("Container Registry (edge recording): found only by its product name, in France Central (westeurope's row not taken)",
      st(RE, "acr.premium")["status"] == "found" and st(RE, "acr.premium")["hit"]["step"] == "product Container Registry" and RE["acr"]["label"] == "V")

# ------------------------------------------------------------------ 6. nothing is guessed: missing, ambiguous, implausible (the edge recording)
check("a whole line not found (no Redis meter anywhere): E, cost-model.md's $51.10 at Azure's rate; the reason says nothing came back",
      RE["redis"]["label"] == "E" and near(RE["redis"]["eur"][1], 51.1 * RATE_E) and st(RE, "redis.b1")["status"] == "missing" and st(RE, "redis.b1")["hit"]["nothing"])
check("the last search, by keyword in any service: the alert rules listed under another service name are found; the standard test, listed nowhere, is not",
      st(RE, "mon.metric")["status"] == "found" and st(RE, "mon.metric")["hit"]["step"].startswith("keyword") and st(RE, "mon.tests")["status"] == "missing"
      and RE["monitor"]["label"] == "V/E" and near(RE["monitor"]["eur"][1], (7 * 0.10 + 4 * 1.50) * FX + 52560 * 0.0006 * RATE_E))
check("only EUR 0 rows (vCPU active): never the price - not found, that part at its reference, the line V/E",
      st(RE, "aca.cpu.active")["status"] == "implausible" and st(RE, "aca.cpu.active")["hit"].get("free_only") and RE["aca"]["label"] == "V/E"
      and near(st(RE, "aca.cpu.active")["eur"][1], 1971000 * 0.000024 * RATE_E))
check("two image meters at different prices and no preference: ambiguous, both listed, the part at its reference",
      st(RE, "cs.image")["status"] == "ambiguous" and st(RE, "cs.image")["near"] == 2 and RE["safety"]["label"] == "V/E")
check("an implausible price (Key Vault at ten times the reference): not used, the line E with cost-model.md's $1",
      st(RE, "kv.ops")["status"] == "implausible" and RE["kv"]["label"] == "E" and near(RE["kv"]["eur"][1], 1 * RATE_E))

# ------------------------------------------------------------------ 7. totals and Azure's rate
tp = TOTAL("prod")
check(f"Azure's rate is read from the meters found in both currencies ({RATE})", near(RATE, FX, 1e-9) and near(RATE_E, FX, 1e-9))
check("Folio: the measured $0.0335 a record x 1,667, at Azure's rate (M)", R["folio"]["label"] == "M" and near(R["folio"]["eur"][1], 0.0335 * 1667 * FX))
check("demo build: the usage and small lines stay model-prices.md section 2's estimate (E)", R["demo.rest"]["label"] == "E" and near(R["demo.rest"]["eur"][1], 133 * FX))
check("the total is the sum of the lines, in each case", all(near(tp[i], sum(r["eur"][i] for r in R.values() if r["set"] == "prod")) for i in range(3)))
check("the areas add up to the total", all(near(sum(TOTAL("prod", a)[i] for a in ("Platform", "Operations", "Usage")), tp[i]) for i in range(3)))
check("with Azure's names, every production meter line but Defender (Resource Manager) is priced today (V)",
      [r["id"] for r in R.values() if r["set"] == "prod" and r["kind"] == "meter" and r["label"] != "V"] == ["defender"])

# ------------------------------------------------------------------ 8. the saved price list: the shape -Recorded reads, gzipped
tmpd = tempfile.mkdtemp()
gz = os.path.join(tmpd, "saved.json.gz")
with gzip.open(gz, "wt", encoding="utf-8") as f: json.dump({"recorded": "test", "asOf": "2026-10-19", "queries": REC["queries"]}, f)
with gzip.open(gz, "rt", encoding="utf-8") as f: back = json.load(f)
RG, RATE_G, TOTAL_G = reference(back)
check("a gzipped list in the recorded shape gives the same figures (the reference reads what -Save writes)",
      near(RATE_G, RATE, 1e-12) and all(near(TOTAL_G("prod")[i], tp[i]) for i in range(3)))
gi = open(os.path.join(ROOT, ".gitignore"), encoding="utf-8").read() if os.path.exists(os.path.join(ROOT, ".gitignore")) else ""
check("a bare -Save file name goes to data\\raw, which git ignores (raw downloads, never committed)",
      "Join-Path (Join-Path (Join-Path (Split-Path -Parent $PSScriptRoot) 'data') 'raw') $Save" in SRC and re.search(r"(?m)^data/raw/\*", gi) is not None)
check("the script writes -Save gzipped, reads gzipped or plain JSON, and walks a query's pages in order",
      "GZipStream" in SRC and "CompressionMode]::Compress" in SRC and "CompressionMode]::Decompress" in SRC and "0x1F" in SRC and "[string]$Save" in SRC)

# ------------------------------------------------------------------ 9. the EUR formatting (InvariantCulture, whatever the laptop's culture)
check("format: EUR 1,234 / EUR 1,234,567.89 / EUR 0.30", fmt_eur(1234.4) == "\u20ac1,234" and fmt_eur(1234567.891, 2) == "\u20ac1,234,567.89" and fmt_eur(0.3, 2) == "\u20ac0.30")
check("the script formats with InvariantCulture only (the laptop is en-ZA: 1 234,00 would appear otherwise)",
      "[Globalization.CultureInfo]::InvariantCulture" in SRC and not re.search(r"\.ToString\('[^']*'\)", SRC))
check("the euro sign is made from its code point (the script stays ASCII, which Windows PowerShell 5.1 reads correctly)",
      "[char]0x20AC" in SRC and all(ord(c) < 128 for c in SRC))
check("the proposed deck line never rounds up (Floor)", "[Math]::Floor($Tp[1])" in SRC)

# ------------------------------------------------------------------ 10. read-only, one network call, Windows PowerShell 5.1, names
calls = [m.start() for m in re.finditer(r"Invoke-RestMethod|Invoke-WebRequest|WebClient|HttpClient", SRC)]
fn = SRC[SRC.index("function Get-ApiPage"):SRC.index("function Get-Items")]
check("one network call, in Get-ApiPage, refused when offline", len(calls) == 1 and "Invoke-WebRequest" in fn and "if ($script:Offline) { throw" in fn)
check("only the public price list is called, with the preview API version (non-primary meters included)",
      set(re.findall(r"https?://([\w.\-]+)", SRC)) == {"prices.azure.com"} and "api-version=2023-01-01-preview" in SRC)
check("no sign-in and no Azure change: no az CLI, no Az module, no tokens",
      not re.search(r"(?m)^\s*az\s|Connect-Az|Get-AzAccessToken|New-Az|Set-Az|Remove-Az|Authorization", SRC))
check("it writes only the report, the result file when asked and the saved list when asked",
      len(re.findall(r"WriteAllText|Set-Content|Out-File|Add-Content|File\]::Create\(|WriteAllBytes", SRC)) == 3)
check("Windows PowerShell 5.1 syntax only (no ??, ?., -AsHashtable, ConvertFrom-Json -Depth, &&, ||, -Parallel)",
      not re.search(r"\?\?|\?\.|-AsHashtable|ConvertFrom-Json\s+-Depth|&&|\|\||-Parallel", re.sub(r"(?m)#.*$", "", SRC.replace("'@", ""))))
check("it writes cost-model-v2.md by default; cost-model.md and model-prices.md are never a path it opens",
      "'cost-model-v2.md'" in SRC and not re.search(r"'cost-model\.md'|'cost-estimate-v1\.md'", SRC))
AUTO = {"input", "args", "host", "error", "this", "foreach", "switch", "event", "sender", "eventargs", "ofs", "pwd", "home", "pid", "profile",
        "psitem", "shellid", "lastexitcode", "matches", "myinvocation", "executioncontext"}
code = re.sub(r"(?ms)^\$PlanJson = @'\n.*?\n'@", "", SRC.replace("\r\n", "\n"))
code = "\n".join(re.sub(r"'[^']*'", "''", ln).split("#")[0] for ln in code.split("\n"))
spell = {}
for m in re.finditer(r"\$(?:script:|global:|env:)?([A-Za-z_]\w*)", code): spell.setdefault(m.group(1).lower(), set()).add(m.group(1))
clash = sorted("/".join(sorted(v)) for v in spell.values() if len(v) > 1)
check(f"no two PowerShell names differ only by case - PowerShell ignores case (19 Oct: $R and $r were one variable) {clash}", not clash)
decl = set(g for m in re.finditer(r"foreach\s*\(\s*\$(\w+)\s+in|(?<![\w.])\$(\w+)\s*(?:\+|-)?=(?!=)", code) for g in m.groups() if g)
decl |= set(v for m in re.finditer(r"(?m)^\s*function\s+[\w-]+\s*\(([^)]*)\)", code) for v in re.findall(r"\$(\w+)", m.group(1)))
comma_fns = [m.group(1) for m in re.finditer(r"(?ms)^function\s+([\w-]+)\s*\(.*?^\}", SRC) if re.search(r"return\s*,", m.group(0))]
wrapped = [f for f in comma_fns if re.search(r"@\(\s*" + re.escape(f) + r"\b", SRC)]
check(f"a function that returns its list whole (return ,$x) is never wrapped in @() by a caller - that nests the list ({wrapped})",
      len(comma_fns) >= 5 and not wrapped)
check(f"no automatic variable is assigned or used as a parameter, and no function is named Az ({sorted(d for d in decl if d.lower() in AUTO)})",
      not any(d.lower() in AUTO for d in decl) and not re.search(r"(?mi)^function\s+az\b", SRC))

# ------------------------------------------------------------------ 12.: a Cosmos DB read copy counts the Cosmos DB line twice
RC_RX = r"(?m)^\s*param\s+cosmosReadCopy\s*=\s*true\b"
check("read copy: -ParamFile, by default bicep\\prod.bicepparam beside the script; a missing given file stops the run",
      "[string]$ParamFile = ''" in SRC and "Join-Path $PSScriptRoot 'bicep\\prod.bicepparam'" in SRC and "throw ('ParamFile not found: '" in SRC)
check("read copy: the script's test is the reference's (true only, never a comment, never 'trueish')",
      ("'" + RC_RX + "'") in SRC and all(bool(re.search(RC_RX, t)) == want for t, want in (
          ("param cosmosReadCopy = true\n", True), ("param cosmosReadCopy = false\n", False), ("// param cosmosReadCopy = true\n", False),
          ("param cosmosReadCopy = trueish\n", False), ("  param cosmosReadCopy=true\r\n", True))))
check("read copy: only the 'cosmos' line doubles, with its three parts (Defender's line is unchanged)",
      "if ($r.id -ne 'cosmos') { continue }" in SRC and [p_["id"] for p_ in next(l for l in PLAN["lines"] if l["id"] == "cosmos")["parts"]] == ["cosmos.ru", "cosmos.gb", "cosmos.backup"])
BPF = open(os.path.join(os.path.dirname(SCRIPT), "bicep", "prod.bicepparam"), encoding="utf-8").read()
check("read copy: off in the repository's prod.bicepparam, so the default totals do not change", re.search(RC_RX, BPF) is None and "param cosmosReadCopy = false" in BPF)
new_names = ("ParamFile", "ParamFileGiven", "ReadCopyOn")
spell = {}
for v in re.findall(r"\$(\w+)", re.sub(r"(?m)^\s*#.*$", "", SRC)): spell.setdefault(v.lower(), set()).add(v)
check("read copy: its new variable names clash with no other name, whatever the case", all(spell.get(n.lower()) == {n} for n in new_names))
R2 = json.loads(json.dumps(R))
c2 = R2["cosmos"]; c2["eur"] = [2 * x for x in c2["eur"]]; c2["usd"] = [2 * x for x in c2["usd"]]
for pr2 in c2["parts"]: pr2["eur"] = [2 * x for x in pr2["eur"]]; pr2["usd"] = [2 * x for x in pr2["usd"]]
tp2 = [sum(r["eur"][i] for r in R2.values() if r["set"] == "prod") for i in range(3)]
check(f"read copy (reference): the production total rises by exactly the Cosmos DB line (EUR {R['cosmos']['eur'][1]:.2f} a month expected)",
      all(near(tp2[i] - tp[i], R["cosmos"]["eur"][i]) for i in range(3)) and all(R2[k]["eur"] == R[k]["eur"] for k in R if k != "cosmos"))

# ------------------------------------------------------------------ 11. the script itself, where PowerShell exists (the dev box)
def run_ps(ps, rec_path, out_dir, extra=()):
    md, res = os.path.join(out_dir, "cost-model-v2.md"), os.path.join(out_dir, "result.json")
    p = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SCRIPT, "-Recorded", rec_path, "-AsOf", "2026-10-19", "-OutFile", md, "-ResultFile", res, *extra],
                       capture_output=True, timeout=600)
    out = p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
    got = json.load(open(res, encoding="utf-8-sig")) if p.returncode == 0 and os.path.exists(res) else None
    return p.returncode, out, got, md
def same_as_reference(got, RR, rate, total):
    diff = [l["id"] for l in got["lines"] if l["label"] != RR[l["id"]]["label"] or any(not near(l["eur"][i], RR[l["id"]]["eur"][i], 0.011) for i in range(3))]
    stats = {x["id"]: (x["status"], x["near"]) for x in got["parts"]}
    sdiff = [pr["id"] for r in RR.values() for pr in r["parts"] if stats.get(pr["id"]) != (pr["status"], pr["near"])]
    tot = all(near(got["totals"]["prod"][i], total("prod")[i], 0.011) and near(got["totals"]["demo"][i], total("demo")[i], 0.011) for i in range(3))
    return diff, sdiff, tot and near(got["rate"], rate, 1e-6) and len(got["lines"]) == len(RR)
ps = shutil.which("powershell") or shutil.which("pwsh")
if not ps:
    print("skip: PowerShell is not installed here - the script's own runs are checked on the dev box (run-tests.ps1)")
else:
    tmp = tempfile.mkdtemp(); fx = os.path.join(tmp, "recorded.json"); json.dump(REC, open(fx, "w", encoding="utf-8"))
    saved = os.path.join(tmp, "saved-list.json.gz")
    code_, out, got, md = run_ps(ps, fx, tmp, ("-Save", saved))
    check(f"the script runs on the recording, with -Save (exit {code_}): {out.strip()[-400:] if code_ else ''}", code_ == 0 and got is not None)
    if got:
        check("the script made no network request", got["netCalls"] == 0 and "Network requests: 0" in out)
        check("read copy off: the result says so (the repository's prod.bicepparam)", got.get("readCopy") is False and "read copy ON" not in out)
        diff, sdiff, rest = same_as_reference(got, R, RATE, TOTAL)
        check(f"every line: the script's figures and labels equal the reference's, to the cent ({diff})", not diff)
        check(f"every part: the script's status and number of nearest meters equal the reference's ({sdiff})", not sdiff)
        check("the totals and Azure's rate equal the reference's (production and demo)", rest)
        bp_on = os.path.join(tmp, "prod-read-copy.bicepparam"); res2 = os.path.join(tmp, "result-read-copy.json")
        open(bp_on, "w", encoding="utf-8").write("using 'main.bicep'\n\nparam cosmosReadCopy = true\n")
        p2 = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SCRIPT, "-Recorded", fx, "-AsOf", "2026-10-19", "-NoWrite",
                             "-ResultFile", res2, "-ParamFile", bp_on], capture_output=True, timeout=300)
        out2 = p2.stdout.decode("utf-8", "replace") + p2.stderr.decode("utf-8", "replace")
        check(f"read copy on: the script runs (exit {p2.returncode}): {out2.strip()[-300:] if p2.returncode else ''}", p2.returncode == 0 and os.path.exists(res2))
        if p2.returncode == 0 and os.path.exists(res2):
            got2 = json.load(open(res2, encoding="utf-8-sig")); l2 = {l["id"]: l for l in got2["lines"]}
            check("read copy on: the Cosmos DB line doubles, every other line stays, to the cent",
                  got2["readCopy"] is True and all(near(l2[k]["eur"][i], R2[k]["eur"][i], 0.011) for k in R2 for i in range(3)))
            check("read copy on: the totals rise by the Cosmos DB line, and the run says so",
                  all(near(got2["totals"]["prod"][i], tp2[i], 0.011) for i in range(3)) and "Cosmos DB read copy ON" in out2)
        lines_ = out.replace("\r\n", "\n").split("\n"); at = [i for i, l in enumerate(lines_) if "subscription (Resource Manager): NOT FOUND (missing)" in l]
        check("the console lists five nearest meters under the part not found", len(at) == 1 and all(l.lstrip().startswith("near: ") for l in lines_[at[0] + 1:at[0] + 6])
              and not lines_[at[0] + 6].lstrip().startswith("near: "))
        check("the console names the wider search and the one-price rule where they were used",
              "found by the wider search: Global" in out and "9 listings, one price" in out and "preferred location Zone 6" in out)
        raw = open(md, "rb").read(); text = raw.decode("utf-8")
        row = re.search(r"\*\*Total per month \(EUR\)\*\* \| \| \| \*\*\u20ac([\d,]+)\*\* \| \*\*\u20ac([\d,]+)\*\* \| \*\*\u20ac([\d,]+)\*\*", text)
        check("cost-model-v2.md: UTF-8 without BOM, in euros, the totals row equal to the reference's (EUR 1,234 format)", not raw.startswith(b"\xef\xbb\xbf")
              and row is not None and all(abs(int(row.group(i + 1).replace(",", "")) - tp[i]) <= 1 for i in range(3)))
        check("cost-model-v2.md: the deck line, the labels, the part not found with its nearest meters", "Proposed deck line:" in text
              and "estimate at Azure list prices, before discounts" in text and "`def.arm`" in text and "Nearest in the price list:" in text and "| V/E |" in text)
        ok_gz = os.path.exists(saved) and open(saved, "rb").read(2) == b"\x1f\x8b"
        sv = json.load(gzip.open(saved, "rt", encoding="utf-8")) if ok_gz else {}
        check("-Save wrote a gzipped JSON in the recorded shape, holding every query the run made",
              ok_gz and set(sv.get("queries", {})) >= {k for k in REC["queries"] if k.startswith("EUR|Azure Cognitive Search")} and "Saved the price list read:" in out)
        tmp2 = tempfile.mkdtemp()
        code2, out2, got2, _ = run_ps(ps, saved, tmp2)
        check(f"the saved list, read back with -Recorded, gives the same figures (exit {code2})", code2 == 0 and got2 is not None
              and got2["totals"] == got["totals"] and [l["eur"] for l in got2["lines"]] == [l["eur"] for l in got["lines"]])
    fe = os.path.join(tmp, "recorded-edge.json"); json.dump(REC_EDGE, open(fe, "w", encoding="utf-8")); tmp3 = tempfile.mkdtemp()
    code3, out3, got3, _ = run_ps(ps, fe, tmp3)
    check(f"the script runs on the edge recording (exit {code3}): {out3.strip()[-400:] if code3 else ''}", code3 == 0 and got3 is not None)
    if got3:
        diff, sdiff, rest = same_as_reference(got3, RE, RATE_E, TOTAL_E)
        check(f"edge recording: lines, part statuses, nearest counts and totals equal the reference's ({diff} {sdiff})", not diff and not sdiff and rest)
        check("edge recording: the console says why each was not used (EUR 0 rows only; different prices; out of range; nothing returned; found by product name)",
              "rows matched" in out3 and "at different prices" in out3 and "outside the plausible range" in out3 and "the price list returned nothing at all for" in out3
              and "found by the wider search: product Container Registry" in out3)

check(f"nothing called the network during the test ({ATTEMPTS})", not ATTEMPTS)
for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
