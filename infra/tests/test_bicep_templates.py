"""test_bicep_templates.py - unit 23 (16 Oct 2026). Offline checks of the production Bicep templates (infra/bicep). No network,
no Azure, no Bicep CLI: the compile itself is `az bicep build` on the dev box. What this proves instead:
  - every file is well-formed (brackets, strings, interpolations balance) and every module path exists;
  - every module call passes only parameters the module declares, and every required one; every `<module>.outputs.<x>` exists;
  - every parameter main.bicep needs is set in prod.bicepparam, and prod.bicepparam sets nothing main.bicep does not declare;
  - no unused parameter or variable (the linter's no-unused-* rules are errors in bicepconfig.json);
  - every resource type uses an API version on the checked list (README section 8);
  - the production rules hold: keys off, no public network access on data and AI services, private endpoints, purge protection,
    continuous backup, zone redundancy, replicas, WAF managed rules, staff sign-in, scale, alerts, budget, policy, Defender;
  - role and policy ids come only from roles.resolved.json (no GUID in a template but the Cosmos built-in data role);
  - generated names fit Azure's limits; compile_stub.py writes a stub and --check refuses it;
  - unit 34 (19 Oct 2026): any region - regions.json is sourced row by row, no French name outside the defaults, the templates'
    own region expressions evaluated for other regions (names, partner, policy, zones, storage, probes, the Cosmos DB read copy),
    and whatif-prod.ps1's region check and read-only pre-flight.
  - unit 24b part G (21 Oct 2026): the event store append-only by role (the custom role from the demo's own file) and an alert on any
    delete or rewrite in it.
Run from the repository root:  python infra/tests/test_bicep_templates.py
"""
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
B = os.path.join(ROOT, "infra", "bicep")
ok = 0; fails = []

def check(name, cond, detail=""):
    global ok
    if cond: ok += 1
    else: fails.append(f"{name}{' - ' + detail if detail else ''}")

def read(p): return open(p, encoding="utf-8").read().replace("\r\n", "\n")   # a Windows checkout may hold CRLF

def strip(src):
    """Remove comments and string contents (keeping interpolation expressions); report balance errors."""
    out = []; i = 0; n = len(src); stack = []; errors = []
    mode = ["code"]   # code | str ; interpolation pushes code with a marker
    interp_depth = []
    while i < n:
        c = src[i]
        if mode[-1] == "code":
            if src.startswith("//", i):
                j = src.find("\n", i); i = n if j < 0 else j; continue
            if src.startswith("/*", i):
                j = src.find("*/", i + 2); i = n if j < 0 else j + 2; continue
            if c == "'":
                mode.append("str"); out.append("''"); i += 1; continue
            if c in "([{":
                stack.append(c)
            elif c in ")]}":
                if c == "}" and interp_depth and interp_depth[-1] == len(stack):
                    interp_depth.pop(); mode.pop(); out.append(" "); i += 1; continue   # end of ${...}: back into the string
                if not stack or "([{"[")]}".index(c)] != stack[-1]:
                    errors.append(f"unbalanced {c} at offset {i}")
                else:
                    stack.pop()
            out.append(c); i += 1; continue
        # in a string
        if c == "\\":
            i += 2; continue
        if src.startswith("${", i):
            mode.append("code"); interp_depth.append(len(stack)); out.append(" "); i += 2; continue
        if c == "'":
            mode.pop(); i += 1; continue
        i += 1
    if stack: errors.append(f"unclosed {''.join(stack)}")
    if len(mode) != 1: errors.append("unterminated string")
    return "".join(out), errors

files = sorted([os.path.join(B, f) for f in os.listdir(B) if f.endswith(".bicep")] +
               [os.path.join(B, "modules", f) for f in os.listdir(os.path.join(B, "modules")) if f.endswith(".bicep")])
check("templates exist", len(files) >= 19, f"{len(files)} files")
code = {}
for f in files:
    src = read(f); stripped, errs = strip(src)
    code[f] = (src, stripped)
    check(f"well-formed {os.path.relpath(f, B)}", not errs, "; ".join(errs[:3]))

PARAM_RE = re.compile(r"^param\s+(\w+)\s+(\w+)(\s*=)?", re.M)
OUT_RE = re.compile(r"^output\s+(\w+)\s+", re.M)
VAR_RE = re.compile(r"^var\s+(\w+)\s*=", re.M)

def params_of(src):
    return {m.group(1): bool(m.group(3)) for m in PARAM_RE.finditer(src)}

def block_after(src, start):
    """the {...} block starting at the first '{' after start (strings are skipped)."""
    i = src.index("{", start); depth = 0; j = i; instr = False
    while j < len(src):
        ch = src[j]
        if instr:
            if ch == "\\": j += 2; continue
            if ch == "'": instr = False
        else:
            if ch == "'": instr = True
            elif ch == "{": depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0: return src[i:j + 1]
        j += 1
    return src[i:]

def top_keys(block):
    """keys at depth 1 of a { ... } block"""
    keys = []; depth = 0; instr = False; line = ""
    for ch in block[1:-1]:
        if instr:
            if ch == "'": instr = False
            continue
        if ch == "'": instr = True; continue
        if ch in "{[(": depth += 1
        elif ch in "}])": depth -= 1
        elif ch == "\n" and depth == 0:
            m = re.match(r"\s*(\w+)\s*:", line)
            if m: keys.append(m.group(1))
            line = ""; continue
        if depth == 0: line += ch
    m = re.match(r"\s*(\w+)\s*:", line)
    if m: keys.append(m.group(1))
    return keys

# ---------------------------------------------------------------- modules: paths, params, outputs
MOD_RE = re.compile(r"^module\s+(\w+)\s+'([^']+)'\s*=\s*(\[for[^:]*:\s*)?(if\s*\([^)]*\)\s*)?", re.M)
for f in files:
    src = code[f][0]; d = os.path.dirname(f)
    for m in MOD_RE.finditer(src):
        sym, path = m.group(1), m.group(2)
        target = os.path.normpath(os.path.join(d, path))
        check(f"module path {os.path.relpath(f, B)}:{sym}", os.path.exists(target), path)
        if not os.path.exists(target): continue
        tparams = params_of(read(target))
        blk = block_after(src, m.end() - 1 if src[m.end() - 1] == "{" else m.end())
        pblk = block_after(blk, blk.index("params:")) if "params:" in blk else "{}"
        passed = top_keys(pblk)
        for p in passed:
            check(f"{os.path.relpath(f, B)}:{sym} passes declared param {p}", p in tparams)
        for p, has_default in tparams.items():
            if not has_default:
                check(f"{os.path.relpath(f, B)}:{sym} passes required param {p}", p in passed)
        touts = set(OUT_RE.findall(read(target)))
        for om in re.finditer(r"\b%s!?\.outputs\.(\w+)" % sym, src):   # sym!.outputs: the null-forgiving form (BCP318)
            check(f"{os.path.relpath(f, B)}: {sym}.outputs.{om.group(1)} exists", om.group(1) in touts)

# ---------------------------------------------------------------- unused params and variables
for f in files:
    src, stripped_code = code[f]
    body = stripped_code   # comments and string text removed; interpolations kept
    for name in list(params_of(src)) + VAR_RE.findall(src):
        uses = len(re.findall(r"(?<![\w.])%s\b" % re.escape(name), body))
        check(f"used: {os.path.relpath(f, B)} {name}", uses >= 2, f"{uses} mention(s)")

# ---------------------------------------------------------------- main.bicep <-> prod.bicepparam
main = read(os.path.join(B, "main.bicep")); bp = read(os.path.join(B, "prod.bicepparam"))
mp = params_of(main)
setp = re.findall(r"^param\s+(\w+)\s*=", bp, re.M)
check("prod.bicepparam uses main.bicep", re.search(r"^using\s+'main\.bicep'", bp, re.M) is not None)
for p in setp: check(f"bicepparam sets declared param {p}", p in mp)
for p, has_default in mp.items():
    if not has_default: check(f"bicepparam sets required param {p}", p in setp)
check("main targets the subscription", "targetScope = 'subscription'" in main)
check("no secret values in the parameter file", not re.search(r"(?i)(password|secret|key)\s*[:=]\s*'[^']{8,}'", bp))
envvars = sorted(set(re.findall(r"readEnvironmentVariable\('(\w+)'", bp)))
wi = read(os.path.join(B, "whatif-prod.ps1"))
for v in envvars:
    if v.startswith("IMAGE_TAG") or v in ("MUSEUM_VISITOR_HOST", "MUSEUM_FRONTDOOR_ID"): continue   # unit 55 (21 Oct 2026): rewritten on purpose - staff never come through Front Door, so the Workbench has no public host (MUSEUM_WORKBENCH_HOST is gone)
    check(f"whatif-prod.ps1 sets {v}", ("$env:" + v) in wi)
check("whatif-prod.ps1 cannot deploy", not re.search(r"deployment\s+sub\s+create", wi) and "what-if" in wi)

# ---------------------------------------------------------------- API versions
CHECKED = {
    "Microsoft.Resources/resourceGroups": "2025-04-01",
    "Microsoft.ManagedIdentity/userAssignedIdentities": "2024-11-30",
    "Microsoft.Authorization/roleAssignments": "2022-04-01",
    "Microsoft.Authorization/policyAssignments": "2025-11-01",
    "Microsoft.Security/pricings": "2026-07-01",
    "Microsoft.OperationalInsights/workspaces": "2026-03-01",
    "Microsoft.Insights/components": "2020-02-02",
    "Microsoft.Insights/actionGroups": "2023-01-01",
    "Microsoft.Insights/diagnosticSettings": "2021-05-01-preview",
    "Microsoft.Insights/metricAlerts": "2026-01-01",
    "Microsoft.Insights/scheduledQueryRules": "2026-03-01",
    "Microsoft.Insights/webtests": "2022-06-15",
    "Microsoft.Consumption/budgets": "2026-06-01",
    "Microsoft.Network/networkSecurityGroups": "2026-01-01",
    "Microsoft.Network/virtualNetworks": "2026-01-01",
    "Microsoft.Network/privateEndpoints": "2026-01-01",
    "Microsoft.Network/privateEndpoints/privateDnsZoneGroups": "2026-01-01",
    "Microsoft.Network/privateDnsZones": "2024-06-01",
    "Microsoft.Network/privateDnsZones/virtualNetworkLinks": "2024-06-01",
    "Microsoft.Network/privateDnsZones/A": "2024-06-01",                      # unit 55 (21 Oct 2026): the Workbench's private name
    "Microsoft.Network/FrontDoorWebApplicationFirewallPolicies": "2026-04-01",
    "Microsoft.KeyVault/vaults": "2026-02-01",
    "Microsoft.KeyVault/vaults/secrets": "2026-02-01",
    "Microsoft.DocumentDB/databaseAccounts": "2026-03-15",
    "Microsoft.DocumentDB/databaseAccounts/sqlDatabases": "2026-03-15",
    "Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers": "2026-03-15",
    "Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments": "2026-03-15",
    "Microsoft.DocumentDB/databaseAccounts/sqlRoleDefinitions": "2026-03-15",   # 24b part G: the custom role (Learn, sqlRoleDefinitions 2026-03-15, 21 Oct 2026)
    "Microsoft.Storage/storageAccounts": "2026-04-01",
    "Microsoft.Storage/storageAccounts/blobServices": "2026-04-01",
    "Microsoft.Storage/storageAccounts/blobServices/containers": "2026-04-01",
    "Microsoft.Storage/storageAccounts/blobServices/containers/immutabilityPolicies": "2026-04-01",   # unit 43: the event archive
    "Microsoft.Authorization/locks": "2020-05-01",                 # unit 43: the newest version (Learn, Microsoft.Authorization, all versions)
    "Microsoft.Resources/deploymentScripts": "2023-08-01",         # unit 43: the newest version (Learn, Microsoft.Resources, all versions)
    "Microsoft.Search/searchServices": "2025-05-01",
    "Microsoft.CognitiveServices/accounts": "2025-06-01",
    "Microsoft.CognitiveServices/accounts/projects": "2025-06-01",
    "Microsoft.CognitiveServices/accounts/deployments": "2025-06-01",
    "Microsoft.CognitiveServices/accounts/capabilityHosts": "2025-06-01",            # unit 57: the Agent Service's capability hosts (Learn, 2025-06-01)
    "Microsoft.CognitiveServices/accounts/projects/capabilityHosts": "2025-06-01",   # unit 57
    "Microsoft.CognitiveServices/accounts/projects/connections": "2025-04-01-preview",   # unit 57: the version of Microsoft's samples for these categories (README section 8)
    "Microsoft.Cache/redisEnterprise": "2025-07-01",
    "Microsoft.Cache/redisEnterprise/databases": "2025-07-01",
    "Microsoft.Cache/redisEnterprise/databases/accessPolicyAssignments": "2025-07-01",
    "Microsoft.ContainerRegistry/registries": "2025-11-01",
    "Microsoft.ApiManagement/service": "2024-05-01",
    "Microsoft.ApiManagement/service/apis": "2024-05-01",
    "Microsoft.ApiManagement/service/apis/operations": "2024-05-01",
    "Microsoft.ApiManagement/service/apis/policies": "2024-05-01",
    "Microsoft.ApiManagement/service/subscriptions": "2024-05-01",
    "Microsoft.ApiManagement/service/diagnostics": "2024-05-01",   # unit 57: the logging rule on every API (All APIs)
    "Microsoft.App/managedEnvironments": "2025-01-01",
    "Microsoft.App/containerApps": "2025-01-01",
    "Microsoft.App/containerApps/authConfigs": "2025-01-01",
    "Microsoft.App/jobs": "2025-01-01",                            # unit 46: the intake and proposals jobs (Learn, Microsoft.App jobs 2025-01-01)
    "Microsoft.Storage/storageAccounts/managementPolicies": "2026-04-01",   # unit 46: the intake container's lifecycle rule (Learn, 2026-04-01)
    "Microsoft.Security/defenderForStorageSettings": "2025-06-01",           # unit 48: malware scanning on upload (Learn: the newest GA version, 20 Oct 2026)
    "Microsoft.Web/serverfarms": "2025-03-01",
    "Microsoft.Web/sites": "2025-03-01",
    "Microsoft.Cdn/profiles": "2025-12-01",
    "Microsoft.Cdn/profiles/afdEndpoints": "2025-12-01",
    "Microsoft.Cdn/profiles/originGroups": "2025-12-01",
    "Microsoft.Cdn/profiles/originGroups/origins": "2025-12-01",
    "Microsoft.Cdn/profiles/customDomains": "2025-12-01",
    "Microsoft.Cdn/profiles/afdEndpoints/routes": "2025-12-01",
    "Microsoft.Cdn/profiles/securityPolicies": "2025-12-01",
}
RES_RE = re.compile(r"^resource\s+\w+\s+'([^'@]+)@([^']+)'", re.M)
# unit 34 v3 (19 Oct 2026): the versions are the linter's current ones (README section 8). The one type with no newer version,
# diagnostic settings, carries a marked linter exception on each resource; no other resource may carry one.
WAIVED = {"Microsoft.Insights/diagnosticSettings"}
seen_types = set()
for f in files:
    src_ = code[f][0]
    for m in RES_RE.finditer(src_):
        t, v = m.group(1), m.group(2)
        seen_types.add(t)
        waived = src_[:m.start()].rstrip("\n").rsplit("\n", 1)[-1].strip() == "#disable-next-line use-recent-api-versions"
        check(f"API version {t}@{v} ({os.path.basename(f)})", CHECKED.get(t) == v and waived == (t in WAIVED),
              f"checked list has {CHECKED.get(t)}" + ("" if waived == (t in WAIVED) else "; linter exception " + ("missing" if t in WAIVED else "not allowed")))

# ---------------------------------------------------------------- production rules (per module)
def mod(name): return read(os.path.join(B, "modules", name))
cos = mod("cosmos.bicep"); st = mod("storage.bicep"); se = mod("search.bicep"); fo = mod("foundry.bicep"); kv = mod("keyvault.bicep")
rd = mod("redis.bicep"); cr = mod("registry.bicep"); ap = mod("apim.bicep"); ca = mod("containerapps.bicep"); fn = mod("functions.bicep")
fd = mod("frontdoor.bicep"); al = mod("alerts.bicep"); gv = mod("governance.bicep"); rl = mod("roles.bicep"); mo = mod("monitoring.bicep")
bu = mod("budget.bicep"); nw = mod("network.bicep")
rules = [
    ("Cosmos keys off", "disableLocalAuth: true" in cos),
    ("Cosmos no public access", "publicNetworkAccess: 'Disabled'" in cos),
    ("Cosmos continuous backup: 30 days by default, 7 allowed (cosmosBackupTier)", "type: 'Continuous'" in cos and "tier: backupTier" in cos
     and "@allowed(['Continuous30Days', 'Continuous7Days'])\nparam cosmosBackupTier string = 'Continuous30Days'" in main),
    ("Cosmos zone-redundant where the region has zones (regions.json)", "isZoneRedundant: zoneRedundant" in cos and "zoneRedundant: zonesHere" in main),
    ("Cosmos private endpoint (Sql)", "groupId: 'Sql'" in cos),
    ("Cosmos containers as the code writes them", "{ name: 'events', pk: '/objectId'" in cos and "{ name: 'sources', pk: '/objectId'" in cos and "{ name: 'visitor-events', pk: '/answerId', ttl: 2592000 }" in cos),
    ("Storage shared keys off", st.count("allowSharedKeyAccess: false") == 1 and "properties: common" in st and st.count("union(common") == 2),
    ("Storage no public access", "publicNetworkAccess: 'Disabled'" in st),
    ("Storage images GZRS + versioning + soft delete + restore", "Standard_GZRS" in st and "isVersioningEnabled: true" in st and "restorePolicy" in st and "deleteRetentionPolicy" in st),
    ("Storage recovery copy in the DR region", "location: drLocation" in st),
    ("Storage private endpoints blob/queue/table", all(f"group: '{g}'" in st for g in ("blob", "queue", "table"))),
    ("Search keys off + no public access", "disableLocalAuth: true" in se and "publicNetworkAccess: 'disabled'" in se),
    ("Search replicas from parameters", "replicaCount: s.replicas" in se),
    ("Foundry + Content Safety keys off", fo.count("disableLocalAuth: true") == 2),
    ("Foundry + Content Safety no public access", fo.count("publicNetworkAccess: 'Disabled'") == 2),
    ("Models' deployment type a parameter, Data Zone Standard by default", "name: deploymentType" in fo and "param modelDeploymentType string = 'DataZoneStandard'" in main and "deploymentType: modelDeploymentType" in main),
    ("Key Vault RBAC + purge protection + private", all(x in kv for x in ("enableRbacAuthorization: true", "enablePurgeProtection: true", "publicNetworkAccess: 'Disabled'"))),
    ("Redis HA + private + Entra only + RediSearch", all(x in rd for x in ("highAvailability: 'Enabled'", "publicNetworkAccess: 'Disabled'", "accessKeysAuthentication: 'Disabled'", "RediSearch"))),
    ("Registry admin off + private + zone-redundant", all(x in cr for x in ("adminUserEnabled: false", "publicNetworkAccess: 'Disabled'", "zoneRedundancy: zoneRedundant ? 'Enabled' : 'Disabled'"))),
    ("Gateway Standard v2 + VNet + identity to the models", all(x in ap for x in ("'StandardV2'", "subnetResourceId", "SystemAssigned"))),
    ("Gateway path 'models' + header api-key (as the apps call it)", "path: 'models'" in ap and "header: 'api-key'" in ap),
    ("Gateway keys only into Key Vault (never an output)", "listSecrets()" in ap and not re.search(r"^output .*listSecrets", ap, re.M)),
    ("Gateway token cap policy", "azure-openai-token-limit" in read(os.path.join(B, "policies", "openai-gateway.xml")) and "authentication-managed-identity" in read(os.path.join(B, "policies", "openai-gateway.xml"))),
    ("Container Apps environment internal + zone-redundant + mTLS", all(x in ca for x in ("internal: true", "zoneRedundant: zoneRedundant", "encryption: { enabled: true }"))),
    ("Container Apps logs without a shared key", "destination: 'azure-monitor'" in ca and "sharedKey" not in ca),
    ("The museum's photography policy reaches the Workbench and the assistants, case by case by default (unit 42)",
     ca.count("{ name: 'MUSEUM_PHOTO_POLICY', value: photoPolicy }") == 2 and ca.count("{ name: 'MUSEUM_STUDIO_CREDIT', value: studioCredit }") == 2
     and "@allowed(['case-by-case', 'studio-owned'])\nparam photoPolicy string = 'case-by-case'" in main),
    ("Workbench behind built-in authentication", "authConfigs" in ca and "unauthenticatedClientAction: 'RedirectToLoginPage'" in ca and "excludedPaths: ['/health']" in ca),
    ("Workbench never configured with the persona switcher", "persona" not in re.sub(r"//.*", "", ca)),
    ("Secrets only as Key Vault references [unit 53: rewritten on purpose - a sixth, the staff key on the Workbench, only with the Maquette model step]",
     ca.count("keyVaultUrl:") == 6 and all("keyVaultUrl" in ln for blk in re.findall(r"secrets: (?:concat\(\[|\[)(.*?)\n      \]", ca, re.S) for ln in blk.splitlines() if ln.strip().startswith("{"))
     and "steps.maquetteModel ? [\n        { name: 'apim-key', keyVaultUrl: '${kvRef}apim-agents-key', identity: identityIds.workbench }" in ca),
    ("Agent host one replica (min = max from scale.agents)", "minReplicas: scale.agents.min" in ca and "maxReplicas: scale.agents.max" in ca),
    ("Visitor and Workbench scale by HTTP concurrency", ca.count("concurrentRequests") == 2),
    ("Functions identity storage + private + VNet", all(x in fn for x in ("AzureWebJobsStorage__credential", "publicNetworkAccess: 'Disabled'", "virtualNetworkSubnetId", "Authorization=AAD"))),
    ("Front Door Premium + private link + WAF Prevention + managed rules + rate limit", all(x in fd for x in ("Premium_AzureFrontDoor", "sharedPrivateLinkResource", "mode: 'Prevention'", "Microsoft_DefaultRuleSet", "Microsoft_BotManagerRuleSet", "RateLimitRule", "askRateLimit"))),
    ("Front Door HTTPS only", "forwardingProtocol: 'HttpsOnly'" in fd and "httpsRedirect: 'Enabled'" in fd),
    ("Alerts: availability, 5xx, p95, host stopped, host restarting, publishing stalled and failed", all(x in al for x in ("WebtestLocationAvailabilityCriteria", "'5xx'", "percentile(DurationMs, 95)", "metricName: 'Replicas'", "RestartCount", "publish_scan", "PublishScanFailed"))),
    ("Budget alerts to the action group", "contactGroups: [actionGroupId]" in bu and "Forecasted" in bu),
    ("Policy: allowed locations (resources + groups), tags on groups, tag inheritance", all(x in gv for x in ("policyIds.allowedLocations", "policyIds.allowedLocationsResourceGroups", "policyIds.requireTagOnResourceGroups", "policyIds.inheritTagFromResourceGroup"))),
    ("Defender plans from parameters, one at a time", "Microsoft.Security/pricings" in gv and "@batchSize(1)" in gv),
    ("Monitoring local auth off", "disableLocalAuth: true" in mo and "DisableLocalAuth: true" in mo),
    ("Every data/AI module has diagnostic settings", all("diagnosticSettings" in m for m in (cos, st, se, fo, kv, rd, cr, ap, ca, fn, fd))),
    ("Network: Search and Foundry zones present (target state: everything private)", "privatelink.search.windows.net" in nw and "privatelink.openai.azure.com" in nw),
    ("Visitor reads PUBLIC only (never RESEARCH)", "principals.visitor, r: roleIds.searchIndexDataReader }" in rl.split("var publicGrants")[1] and "principals.visitor" not in rl.split("var researchGrants")[1].split("]")[0]),
    ("Visitor's event-store grant is its own container only", "{ p: principals.visitor, scope: '/dbs/museum/colls/visitor-events' }" in rl),
]
for name, cond in rules: check(name, cond)

# ---------------------------------------------------------------- ids: no GUID from memory
GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
for f in files:
    # the two Cosmos DB built-in data-plane roles: ...0002 Data Contributor (used live since 23 Sept), ...0001 Data Reader (unit 43; Microsoft Learn,
    # "Azure Cosmos DB for NoSQL data plane security reference", checked 20 Oct 2026)
    found = [g for g in GUID.findall(re.sub(r"//.*", "", code[f][0])) if g not in ("00000000-0000-0000-0000-000000000002", "00000000-0000-0000-0000-000000000001")]
    check(f"no pinned GUID in {os.path.basename(f)}", not found, ", ".join(found))
spec = json.load(open(os.path.join(B, "roles.json"), encoding="utf-8"))
for k in set(re.findall(r"roleIds\.(\w+)", rl)): check(f"roles.json names {k}", k in spec["roles"])
for k in set(re.findall(r"resolved\.roles\.(\w+)", main)): check(f"roles.json names {k} (main)", k in spec["roles"])
for k in set(re.findall(r"policyIds\.(\w+)", gv)): check(f"roles.json names policy {k}", k in spec["policies"])
check("roles.json holds names, not ids", not GUID.search(json.dumps(spec)))
check("no listKeys anywhere", not any("listKeys(" in code[f][0] for f in files))

# ---------------------------------------------------------------- names fit Azure's limits (env = prod)
def name_of(tmpl, env="prod", rc="frc", drc="sdc", w="museum"):
    return (tmpl.replace("${w}", w).replace("${env}", env).replace("${regionCodeUsed}", rc).replace("${drRegionCodeUsed}", drc)
            .replace("${regionCode}", rc).replace("${drRegionCode}", drc))
nm = dict(re.findall(r"^\s+(\w+):\s+'([^']+)'", main.split("var names = {")[1].split("}\n")[0], re.M))
limits = {"stImages": 24, "stFunc": 24, "stBackup": 24, "stDocuments": 24, "kv": 24, "acr": 50, "caWorkbench": 32, "caAgents": 32, "caVisitor": 32,
          "cae": 60, "cosmos": 44, "srchPublic": 60, "srchResearch": 60, "amr": 60, "apim": 50, "func": 60, "waf": 128}
for k, lim in limits.items():
    v = name_of(nm.get(k, ""))
    check(f"name {k} = {v} fits {lim}", 0 < len(v) <= lim)
for k in ("stImages", "stFunc", "stBackup", "stDocuments", "acr", "waf"):
    check(f"name {k} lower-case alphanumeric", re.fullmatch(r"[a-z0-9]+", name_of(nm.get(k, ""))) is not None)

# ---------------------------------------------------------------- the compile stub
tmp = tempfile.mkdtemp()
try:
    shutil.copy(os.path.join(B, "compile_stub.py"), tmp); shutil.copy(os.path.join(B, "roles.json"), tmp)
    r1 = subprocess.run([sys.executable, os.path.join(tmp, "compile_stub.py")], capture_output=True, text=True)
    stub = json.load(open(os.path.join(tmp, "roles.resolved.json")))
    check("compile stub written", r1.returncode == 0 and stub.get("stub") is True and set(stub["roles"]) == set(spec["roles"]))
    r2 = subprocess.run([sys.executable, os.path.join(tmp, "compile_stub.py"), "--check"], capture_output=True, text=True)
    check("compile stub refused for a what-if", r2.returncode == 1)
    json.dump({"roles": {k: "x" for k in spec["roles"]}, "policies": {}}, open(os.path.join(tmp, "roles.resolved.json"), "w"))
    r3 = subprocess.run([sys.executable, os.path.join(tmp, "compile_stub.py")], capture_output=True, text=True)
    check("a resolved file is never overwritten by the stub", "kept" in r3.stdout and "stub" not in json.load(open(os.path.join(tmp, "roles.resolved.json"))))
finally:
    shutil.rmtree(tmp, ignore_errors=True)
check(".gitignore keeps roles.resolved.json out of the repo", "roles.resolved.json" in read(os.path.join(ROOT, ".gitignore")))

# ---------------------------------------------------------------- a small evaluator for the region expressions
# No Bicep CLI offline, so these checks evaluate the templates' OWN expressions (parameter defaults, variables, module
# parameters) for a chosen region: literals, interpolated strings, arrays, objects, . and [] access, ! && || == != ?: and the
# few functions the region logic uses. An expression outside that set fails the check loudly; it is never guessed.
class BicepEval:
    TOK = re.compile(r"(?P<nl>\n)|(?P<num>\d+)|(?P<id>[A-Za-z_]\w*)|(?P<str>')|(?P<op>=>|==|!=|&&|\|\||\?\?|\.\?|[?:!.,\[\]{}()])")

    def __init__(self, src, base_dir, values=None):
        self.dir = base_dir; self.values = dict(values or {}); self.memo = {}; self.decl = {}
        for m in re.finditer(r"^(?:param|var)\s+(\w+)(?:\s+\w+)?\s*=\s*", src, re.M):
            self.decl[m.group(1)] = expr_text(src, m.end())

    def get(self, name):
        if name in self.values: return self.values[name]
        if name not in self.memo:
            if name not in self.decl: raise KeyError(f"no value for {name}")
            self.memo[name] = self.eval(self.decl[name])
        return self.memo[name]

    def eval(self, text, scope=None):
        return self.run(parse_expr(text), scope or {})

    def run(self, n, scope):
        k = n[0]
        if k == "lit": return n[1]
        if k == "str": return "".join(p if isinstance(p, str) else str(self.run(p, scope)) for p in n[1])
        if k == "id": return scope[n[1]] if n[1] in scope else self.get(n[1])
        if k == "arr": return [self.run(x, scope) for x in n[1]]
        if k == "obj": return {key: self.run(x, scope) for key, x in n[1]}
        if k == "get": return self.run(n[1], scope)[n[2]]
        if k == "sget":
            base = self.run(n[1], scope); return base.get(n[2]) if isinstance(base, dict) else None
        if k == "coal":
            a = self.run(n[1], scope); return a if a is not None else self.run(n[2], scope)
        if k == "idx": return self.run(n[1], scope)[self.run(n[2], scope)]
        if k == "not": return not self.run(n[1], scope)
        if k == "tern": return self.run(n[2] if self.run(n[1], scope) else n[3], scope)   # only the chosen branch, as ARM's if()
        if k == "bin":
            op = n[1]; a = self.run(n[2], scope)
            if op == "&&": return a and self.run(n[3], scope)
            if op == "||": return a or self.run(n[3], scope)
            b = self.run(n[3], scope)
            return a == b if op == "==" else a != b
        if k == "call": return self.call(n[1], n[2], scope)
        raise ValueError(f"cannot evaluate {k}")

    def call(self, fn, argn, scope):
        if fn == "map":
            arr = self.run(argn[0], scope); lam = argn[1]
            return [self.run(lam[2], dict(scope, **{lam[1]: x})) for x in arr]
        a = [self.run(x, scope) for x in argn]
        if fn == "loadJsonContent": return json.load(open(os.path.join(self.dir, a[0]), encoding="utf-8"))
        if fn == "empty": return len(a[0]) == 0
        if fn == "contains": return a[1] in a[0]
        if fn == "length": return len(a[0])
        if fn == "toLower": return a[0].lower()
        if fn == "concat": return "".join(a) if all(isinstance(x, str) for x in a) else [y for x in a for y in x]
        if fn == "union":
            if all(isinstance(x, dict) for x in a):
                out = {}
                for x in a: out.update(x)
                return out
            out = []
            for x in a:
                for y in x:
                    if y not in out: out.append(y)
            return out
        raise ValueError(f"function {fn} is not supported by the test evaluator")

def expr_text(src, i):
    """the text of one Bicep expression starting at i: up to the newline where every bracket is closed."""
    depth = 0; j = i
    while j < len(src):
        c = src[j]
        if c == "'": j = skip_str(src, j); continue
        if src.startswith("//", j) and depth == 0: break
        if c in "([{": depth += 1
        elif c in ")]}": depth -= 1
        elif c == "\n" and depth == 0: break
        j += 1
    return src[i:j]

def skip_str(s, j):
    j += 1; depth = 0
    while j < len(s):
        if s[j] == "\\": j += 2; continue
        if s.startswith("${", j): depth += 1; j += 2; continue
        if s[j] == "}" and depth: depth -= 1; j += 1; continue
        if s[j] == "'" and not depth: return j + 1
        j += 1
    raise ValueError("unterminated string")

def lex(text):
    out = []; i = 0
    while i < len(text):
        if text[i] in " \t\r": i += 1; continue
        if text.startswith("//", i):
            j = text.find("\n", i); i = len(text) if j < 0 else j; continue
        m = BicepEval.TOK.match(text, i)
        if not m: raise ValueError(f"cannot read {text[i:i + 20]!r}")
        if m.lastgroup == "str":
            j = skip_str(text, i); out.append(("str", text[i + 1:j - 1])); i = j; continue
        out.append((m.lastgroup, m.group(m.lastgroup))); i = m.end()
    return out

def parse_expr(text):
    toks = lex(text); k = [0]
    def peek(): return toks[k[0]] if k[0] < len(toks) else (None, None)
    def take(v=None):
        t = peek()
        if v is not None and t[1] != v: raise ValueError(f"expected {v!r}, got {t!r} in {text!r}")
        k[0] += 1; return t
    def nl():
        while peek()[0] == "nl": k[0] += 1
    def tern():
        c = coal()
        if peek()[1] == "?":
            take("?"); nl(); a = tern(); nl(); take(":"); nl(); b = tern(); return ("tern", c, a, b)
        return c
    def coal():
        v = orr()
        while peek()[1] == "??": take(); v = ("coal", v, orr())
        return v
    def orr():
        v = andd()
        while peek()[1] == "||": take(); v = ("bin", "||", v, andd())
        return v
    def andd():
        v = eq()
        while peek()[1] == "&&": take(); v = ("bin", "&&", v, eq())
        return v
    def eq():
        v = unary()
        while peek()[1] in ("==", "!="): op = take()[1]; v = ("bin", op, v, unary())
        return v
    def unary():
        if peek()[1] == "!": take(); return ("not", unary())
        return post()
    def post():
        v = prim()
        while True:
            if peek()[1] == ".": take(); v = ("get", v, take()[1])
            elif peek()[1] == ".?": take(); v = ("sget", v, take()[1])
            elif peek()[1] == "[": take(); nl(); key = tern(); nl(); take("]"); v = ("idx", v, key)
            else: return v
    def seq(close, item):
        out = []
        while True:
            nl()
            if peek()[1] == close: take(); return out
            out.append(item()); nl()
            if peek()[1] == ",": take()
    def prim():
        kind, val = take()
        if kind == "num": return ("lit", int(val))
        if kind == "str": return ("str", interp(val))
        if val == "(": nl(); v = tern(); nl(); take(")"); return v
        if val == "[": return ("arr", seq("]", tern))
        if val == "{":
            def prop():
                key = take()[1]; take(":"); return (key, tern())
            return ("obj", seq("}", prop))
        if kind == "id":
            if val in ("true", "false"): return ("lit", val == "true")
            if peek()[1] == "=>": take(); return ("lambda", val, tern())
            if peek()[1] == "(": take("("); return ("call", val, seq(")", tern))
            return ("id", val)
        raise ValueError(f"unexpected {val!r} in {text!r}")
    def interp(raw):
        parts = []; i = 0; buf = ""
        while i < len(raw):
            if raw.startswith("${", i):
                depth = 1; j = i + 2
                while depth:
                    if raw[j] == "{": depth += 1
                    elif raw[j] == "}": depth -= 1
                    j += 1
                if buf: parts.append(buf); buf = ""
                parts.append(parse_expr(raw[i + 2:j - 1])); i = j; continue
            if raw[i] == "\\": buf += raw[i + 1]; i += 2; continue
            buf += raw[i]; i += 1
        if buf: parts.append(buf)
        return parts
    nl(); v = tern(); nl()
    if k[0] != len(toks): raise ValueError(f"trailing text in {text!r}")
    return v

def module_params(src, sym):
    """{param: expression text} of one module call"""
    m = re.search(r"^module\s+%s\s+'[^']+'\s*=" % sym, src, re.M)
    blk = block_after(src, m.end()); pblk = block_after(blk, blk.index("params:"))
    return {pm.group(1): expr_text(pblk, pm.end()) for pm in re.finditer(r"^    (\w+):\s*", pblk, re.M)}

# ---------------------------------------------------------------- deployable in any region
RJ = json.load(open(os.path.join(B, "regions.json"), encoding="utf-8"))
RROWS = RJ["regions"]; RSRC = RJ["sources"]
# Restricted regions (Learn, "Support matrix for Azure VM disaster recovery between Azure regions": reserved for in-country
# recovery), plus Sweden South, which "List of Azure regions" (12 Oct 2026) does not list as open.
RESTRICTED = {"francesouth", "germanynorth", "switzerlandwest", "norwaywest", "southafricawest", "uaecentral", "brazilsoutheast",
              "jioindiacentral", "swedensouth"}
check("regions.json: every source has a title, a Learn address, a date and the day it was read",
      all(s.get("title") and s.get("url", "").startswith("https://learn.microsoft.com/") and s.get("updated") and s.get("read")
          for s in RSRC.values()))
for r, row in RROWS.items():
    check(f"regions.json {r}: sourced (Learn pages named, reason given)", bool(row.get("sources")) and all(x in RSRC for x in row["sources"]) and bool(row.get("why")))
    check(f"regions.json {r}: code of 2-5 lower-case letters or digits", re.fullmatch(r"[a-z0-9]{2,5}", row.get("code", "")) is not None)
    check(f"regions.json {r}: area known, zones yes or no", row.get("area") in RJ["areas"] and isinstance(row.get("zones"), bool))
    p = row.get("partner", "")
    check(f"regions.json {r}: partner {p} is in the table, in the same area, not itself", p in RROWS and p != r and RROWS[p]["area"] == row["area"])
    check(f"regions.json {r}: partner {p} is not a restricted region", p not in RESTRICTED)
    if row["pairOpen"] and row["pair"] in RROWS and RROWS[row["pair"]]["zones"]:
        check(f"regions.json {r}: an open pair with zones is the partner", p == row["pair"])
    check(f"regions.json {r}: a restricted pair is marked closed", row["pair"] not in RESTRICTED or row["pairOpen"] is False)
check("regions.json: codes unique", len({row["code"] for row in RROWS.values()}) == len(RROWS))
check("regions.json: probes for every area, sourced", set(RJ["probes"]) == set(RJ["areas"]) and all(RJ["probes"].values())
      and all(x in RSRC for x in RJ["probeSources"]))
check("regions.json: France Central -> Sweden Central (France South restricted; decision 9j)",
      RROWS["francecentral"]["partner"] == "swedencentral" and RROWS["francecentral"]["pairOpen"] is False)

# no French region, French region code or Paris outside the defaults (location's default, and the table itself)
FRENCH = re.compile(r"(?i)france\s?central|france\s?south|\bfrc\b|paris|emea-fr-pra")
readme_lines = read(os.path.join(B, "README.md")).split("\n")
sec = [i for i, ln in enumerate(readme_lines) if ln.startswith("## ")]
reg = next((i for i in sec if "Deploy in another region" in readme_lines[i]), None)
reg_end = next((i for i in sec if reg is not None and i > reg), len(readme_lines))
check("README has a 'Deploy in another region' section", reg is not None)
n6 = next((i for i in sec if readme_lines[i].startswith("## 6. Names")), -1)
names_sec = (n6, next((i for i in sec if i > n6), len(readme_lines)) if n6 >= 0 else -1)
for dirpath, _, fnames in os.walk(B):
    for fn_ in sorted(fnames):
        rel = os.path.relpath(os.path.join(dirpath, fn_), B).replace(os.sep, "/")
        if rel in ("regions.json", "roles.resolved.json") or not fn_.endswith((".bicep", ".bicepparam", ".ps1", ".json", ".md", ".xml", ".py")):
            continue
        if fn_.endswith(".json") and '"_generator"' in read(os.path.join(dirpath, fn_)):
            continue   # 20 Oct 2026: compiled output of `az bicep build` (main.json) - generated on the dev box, never committed; its values are main.bicep's
        bad = []
        for i, ln in enumerate(read(os.path.join(dirpath, fn_)).split("\n")):
            if not FRENCH.search(ln): continue
            if rel == "main.bicep" and ln.strip() == "param location string = 'francecentral'": continue
            if rel == "README.md" and reg is not None and reg < i < reg_end: continue          # the region section's examples
            if rel == "README.md" and names_sec[0] < i < names_sec[1] and ln.startswith("|") and not FRENCH.search(ln.split("|")[-2]):
                continue                                                                          # the demo's own names (section 6)
            bad.append(f"line {i + 1}")
        check(f"no French region, code or Paris outside the defaults: {rel}", not bad, ", ".join(bad[:5]))

# the templates' own expressions, evaluated for a region
def deployment(**over):
    return BicepEval(main, B, dict({"env": "prod"}, **over))

def module_values(ev, sym, names_):
    mp = module_params(main, sym)
    return {k: ev.eval(mp[k]) for k in names_ if k in mp}

def cosmos_of(ev):
    vals = module_values(ev, "cosmos", ("location", "zoneRedundant", "readCopy", "readRegion", "readZoneRedundant"))
    ce = BicepEval(cos, os.path.join(B, "modules"), vals)
    acct = cos[cos.index("resource account "):]
    locs = ce.eval(expr_text(acct, acct.index("locations:") + len("locations:")))
    auto = ce.eval(expr_text(acct, acct.index("enableAutomaticFailover:") + len("enableAutomaticFailover:")))
    return locs, auto

def skus_of(ev):
    vals = module_values(ev, "storage", ("zoneRedundant", "drZoneRedundant", "geoRedundant"))
    se_ = BicepEval(st, os.path.join(B, "modules"), vals); out = {}
    for acct_ in ("images", "func", "backup"):
        blk = st[st.index(f"resource {acct_} 'Microsoft.Storage/storageAccounts@"):]
        out[acct_] = se_.eval(expr_text(blk, blk.index("sku:") + len("sku:")))["name"]
    return out

def names_of(ev):
    return dict(ev.get("names"), rg=ev.get("rgName"))

try:
    fr = deployment()
    check("default region: France Central, code frc, partner Sweden Central (sdc)",
          (fr.get("location"), fr.get("regionCodeUsed"), fr.get("drUsed"), fr.get("drRegionCodeUsed")) == ("francecentral", "frc", "swedencentral", "sdc"))
    frn = names_of(fr)
    check('default names unchanged', frn["rg"] == "rg-museum-prod-frc-001" and frn["cosmos"] == "cosmos-museum-prod-frc"
          and frn["stBackup"] == "stbkpmuseumprodsdc" and all(v == name_of(nm[k]) for k, v in frn.items() if k in nm))
    check("default policy: allowed regions are the regions used, plus global", fr.get("allowedRegions") == ["francecentral", "swedencentral", "global"])
    check("default probes: today's three", fr.get("probes") == ["emea-fr-pra-edge", "emea-nl-ams-azr", "emea-gb-db3-azr"])
    check("default model deployment type: Data Zone Standard", module_values(fr, "foundry", ("deploymentType",))["deploymentType"] == "DataZoneStandard")
    check("default storage: images GZRS, Functions host ZRS, recovery copy ZRS", skus_of(fr) == {"images": "Standard_GZRS", "func": "Standard_ZRS", "backup": "Standard_ZRS"})
    check("default languages: fr and fr", (fr.get("uiLanguage"), fr.get("recordsLanguage")) == ("fr", "fr"))

    locs, auto = cosmos_of(fr)
    check("read copy off by default: one location, priority 0, zone-redundant, automatic failover off",
          fr.get("cosmosReadCopy") is False and locs == [{"locationName": "francecentral", "failoverPriority": 0, "isZoneRedundant": True}] and auto is False)
    on = deployment(cosmosReadCopy=True); locs, auto = cosmos_of(on)
    check("read copy on: two locations, priorities 0 and 1, the partner, automatic failover on",
          locs == [{"locationName": "francecentral", "failoverPriority": 0, "isZoneRedundant": True},
                   {"locationName": "swedencentral", "failoverPriority": 1, "isZoneRedundant": True}] and auto is True)
    check("read copy on: its region is allowed by policy", on.get("allowedRegions") == ["francecentral", "swedencentral", "global"])
    other = deployment(cosmosReadCopy=True, cosmosReadRegion="westeurope"); locs, auto = cosmos_of(other)
    check("read copy on, cosmosReadRegion set: that region, priority 1, allowed by policy",
          locs[1] == {"locationName": "westeurope", "failoverPriority": 1, "isZoneRedundant": True} and "westeurope" in other.get("allowedRegions"))
    uk = deployment(location="uksouth", cosmosReadCopy=True); locs, auto = cosmos_of(uk)
    check("read copy in a region without zones (UK West): zone redundancy off there only",
          locs == [{"locationName": "uksouth", "failoverPriority": 0, "isZoneRedundant": True},
                   {"locationName": "ukwest", "failoverPriority": 1, "isZoneRedundant": False}] and auto is True)
    check("UK South: recovery copy LRS in UK West (no zones), probes from the UK list",
          skus_of(uk)["backup"] == "Standard_LRS" and uk.get("probes") == RJ["probes"]["UK"])

    for loc in ("westeurope", "swedencentral", "eastus2", "italynorth"):
        ev = deployment(location=loc); row = RROWS[loc]; pr = RROWS[row["partner"]]
        nms = names_of(ev)
        regional = {k: v for k, v in nms.items() if "${regionCode" in nm.get(k, "${regionCode") and k != "stBackup"}
        check(f"{loc}: names built from the table ({row['code']}), none French",
              all(row["code"] in v for v in regional.values()) and not any(FRENCH.search(v) for v in nms.values())
              and nms["stBackup"].endswith(pr["code"]))
        check(f"{loc}: recovery region is the table's partner ({row['partner']})", ev.get("drUsed") == row["partner"])
        for k, lim in limits.items():
            check(f"{loc}: name {k} = {nms.get(k)} fits {lim}", 0 < len(nms.get(k, "")) <= lim)
        check(f"{loc}: policy allows exactly the regions used", ev.get("allowedRegions") == [loc, row["partner"], "global"])
    check("Italy North (no Azure pair): images ZRS, not GZRS", skus_of(deployment(location="italynorth"))["images"] == "Standard_ZRS")
    unk = deployment(location="brazilsouth")
    check("a region not in the table: no code invented (the what-if stops)", unk.get("regionCodeUsed") == "" and unk.get("drUsed") == "")
    given = deployment(location="brazilsouth", regionCode="brs", drLocation="brazilsoutheast", drRegionCode="bse",
                       availabilityTestLocations=["latam-br-gru-edge"])
    check("a region not in the table, values passed: names use them",
          names_of(given)["cosmos"] == "cosmos-museum-prod-brs" and names_of(given)["stBackup"] == "stbkpmuseumprodbse" and given.get("probes") == ["latam-br-gru-edge"])
    check("an explicit regionCode wins over the table", names_of(deployment(regionCode="fc1"))["kv"] == "kv-museum-prod-fc1")
except Exception as e:   # an expression the evaluator cannot read is a failure, never a pass
    check("region expressions evaluate", False, f"{type(e).__name__}: {e}")

# unit 34 v4 (19 Oct 2026): the service sizes are parameters; each reaches its resource, today's value by default
SIZE_OBJ = {"search": {"sku": "standard", "publicReplicas": 2, "researchReplicas": 2}, "scale": {"functions": {"maxInstances": 40}}}
SIZES = [  # module symbol, module param, main.bicep parameter or object path, today's value, another value
    ("cosmos", "maxThroughput", "cosmosMaxThroughput", 4000, 10000),
    ("cosmos", "backupTier", "cosmosBackupTier", "Continuous30Days", "Continuous7Days"),
    ("gateway", "units", "gatewayUnits", 1, 2),
    ("redis", "skuName", "redisSku", "Balanced_B1", "Balanced_B3"),
    ("storage", "retentionDays", "storageRetentionDays", 30, 14),
    ("searchServices", "partitions", "search.partitions", 1, 2),
    ("functions", "instanceMemoryMB", "scale.functions.instanceMemoryMB", 2048, 4096),
]
try:
    for sym, mparam, src, today, other in SIZES:
        base = deployment(**SIZE_OBJ)
        if "." in src:
            top, *path = src.split(".")
            val = json.loads(json.dumps(SIZE_OBJ[top])); node = val
            for k in path[:-1]: node = node[k]
            node[path[-1]] = other
            changed = deployment(**dict(SIZE_OBJ, **{top: val}))
        else:
            changed = deployment(**dict(SIZE_OBJ, **{src: other}))
        got = (module_values(base, sym, (mparam,)).get(mparam), module_values(changed, sym, (mparam,)).get(mparam))
        check(f"size {src}: {today} by default, and a new value reaches {sym}.{mparam}", got == (today, other), f"got {got}")
except Exception as e:
    check("size expressions evaluate", False, f"{type(e).__name__}: {e}")
check("sizes: each module uses its parameter", "maxThroughput: maxThroughput" in cos and "capacity: units" in ap and "partitionCount: partitions" in se
      and "instanceMemoryMB: instanceMemoryMB" in fn and "sku: { name: skuName }" in rd and st.count("days: retentionDays") >= 3)
check("sizes: prod.bicepparam states today's values", all(x in bp for x in ("param cosmosMaxThroughput = 4000", "param cosmosBackupTier = 'Continuous30Days'",
      "param gatewayUnits = 1", "param redisSku = 'Balanced_B1'", "param storageRetentionDays = 30", "maxInstances: 40, instanceMemoryMB: 2048", "partitions: 1")))

# prod.bicepparam: no region values (all derived), the read copy off with its one comment line
check("prod.bicepparam sets no region, code or allowed list (all from location and regions.json)",
      not re.search(r"^param\s+(location|regionCode|drLocation|drRegionCode|allowedLocations)\s*=", bp, re.M))
m34 = re.search(r"^(//[^\n]*)\nparam cosmosReadCopy = false$", bp, re.M)
check("prod.bicepparam: cosmosReadCopy = false, one comment line on its cost", m34 is not None and "bill" in m34.group(1).lower())

# whatif-prod.ps1: the region code check and the read-only pre-flight
wi_code = "\n".join(ln for ln in wi.split("\n") if not ln.lstrip().startswith("#"))
check("whatif-prod.ps1 reads regions.json", "regions.json" in wi_code and "ConvertFrom-Json" in wi_code)
check("whatif-prod.ps1 stops with a plain message when the region has no code", "is not in regions.json" in wi_code and "regionCode" in wi_code)
check("whatif-prod.ps1 has no French default", not FRENCH.search(wi))
for item in ("Flex Consumption", "API Management v2", "Container Apps workload profiles", "AI Search", "model", "availability zones"):
    check(f"whatif-prod.ps1 pre-flight covers {item}", f'"{item}' in wi_code or f"'{item}" in wi_code)
check("whatif-prod.ps1 pre-flight prints OK or MISSING with the fix", re.search(r'"\s*OK\s', wi_code) is not None and re.search(r'"\s*MISSING\s+\{0\} - \{1\}', wi_code) is not None)
AZ_WRITE = re.compile(r"\baz\s+(?:[\w-]+\s+){0,4}(create|delete|update|set|purge|start|stop|restart|import|assign|register)\b")
check("whatif-prod.ps1 calls Azure read-only (no create, delete, update, set, register)", not AZ_WRITE.search(wi_code))

def ps_case_clashes(src):
    """ps_case_clashes."""
    seen = {}
    for v in re.findall(r"\$(?!env:)(\w+)", re.sub(r"(?m)^\s*#.*$", "", src)):
        seen.setdefault(v.lower(), set()).add(v)
    return sorted("/".join(sorted(s)) for s in seen.values() if len(s) > 1)
clash = ps_case_clashes(wi)
# "$name:" inside a double-quoted string: PowerShell reads it as a drive and refuses to parse the whole script
drive_refs = [v.group(0) for ln in wi.split("\n") if not ln.lstrip().startswith("#")
              for q in re.findall(r'"([^"]*)"', re.sub(r"'[^']*'", "''", ln))
              for v in re.finditer(r"\$(?!env:|script:|global:|local:|private:|using:)[A-Za-z_]\w*:(?!:)", q)]
check("whatif-prod.ps1: no variable names that differ only by case, no \"$name:\" inside a string",
      not clash and not drive_refs, ", ".join(clash + drive_refs))
check("whatif-prod.ps1: no function named Az (it would hide az)", not re.search(r"(?im)^\s*function\s+az\b", wi))

# ---------------------------------------------------------------- unit 43 (20 Oct 2026): production backup - the event archive, delete locks
arc = mod("archive.bicep"); lk = mod("locks.bicep"); ids_ = mod("identities.bicep")
prodp = read(os.path.join(B, "prod.bicepparam"))
fapp = read(os.path.join(ROOT, "src", "functions", "function_app.py"))
earc = read(os.path.join(ROOT, "src", "functions", "event_archive.py"))
arc_code = re.sub(r"//.*", "", arc)
u43 = [
    ("43 archive container 'event-archive' in the backup account (the recovery region: storage.bicep's drLocation, nothing regional here)",
     "name: containerName" in arc and "var containerName = 'event-archive'" in arc and "parent: backupBlob" in arc
     and "backupAccountName: storage.outputs.backupAccountName" in main and not re.search(r"(?i)france|frc|sweden|sdc", arc_code + re.sub(r"//.*", "", lk))),
    ("43 archive immutable: a time-based retention policy of archiveRetentionDays (365 by default) with protected append writes (append blobs only)",
     "immutabilityPeriodSinceCreationInDays: retentionDays" in arc and "allowProtectedAppendWrites: true" in arc and "allowProtectedAppendWritesAll" not in arc_code
     and "@minValue(1)\n@maxValue(146000)\nparam archiveRetentionDays int = 365" in main and "retentionDays: archiveRetentionDays" in main),
    ("43 the policy is unlocked by default; the lock is a parameter whose description says IRREVERSIBLE, and nothing locks unless it is true",
     "param archiveLockPolicy bool = false" in main and "IRREVERSIBLE" in main.split("param archiveLockPolicy")[0].rsplit("@description", 1)[1]
     and "param archiveLockPolicy = false" in prodp and "IRREVERSIBLE" in prodp
     and "resource lockScript 'Microsoft.Resources/deploymentScripts@2023-08-01' = if (lockPolicy)" in arc and "resource raLock 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (lockPolicy)" in arc
     and "= if (archiver && archiveLock)" in ids_ and "lockPolicy: archiveLockPolicy" in main),
    ("43 the lock runs once and safely: it leaves a locked policy as it is, waits for its role, locks with the policy's etag; one line (any checkout's line endings)",
     "already-locked" in arc and "sleep 30" in arc and "--if-match \"$etag\"" in arc and "scriptContent: join([" in arc and "'" * 3 not in arc),
    ("43 the lock's identity may manage the archive container only (Storage Account Contributor scoped to it, not the account)",
     re.search(r"resource raLock [^\n]*\n  name: guid\(archive\.id, lockPrincipalId, roleIds\.storageAccountContributor\)\n  scope: archive\n", arc) is not None
     and "storageAccountContributor" in spec["roles"]),
    ("43 the archiver's own identity, only with eventArchive (identities.bicep), attached to the Function app",
     "resource arch 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = if (archiver)" in ids_ and "archiver: eventArchive" in main
     and "idArchiver: 'id-archiver-${w}-${env}-${regionCodeUsed}'" in main and "extraIdentities: eventArchive ? { '${identities.outputs.archiver.resourceId}': {} } : {}" in main
     and "union({ '${identityId}': {} }, extraIdentities)" in fn),
    ("43 least privilege: the archiver reads 'events' (Cosmos DB Built-in Data Reader), writes 'leases' only (Data Contributor), writes the archive container only",
     re.findall(r"\{ role: '([0-9-]+)', scope: '([^']+)' \}", arc) == [("00000000-0000-0000-0000-000000000001", "/dbs/museum/colls/events"), ("00000000-0000-0000-0000-000000000002", "/dbs/museum/colls/leases")]
     and re.search(r"resource raArchive [^\n]*\n  name: guid\(archive\.id, archiverPrincipalId, roleIds\.storageBlobDataContributor\)\n  scope: archive\n", arc) is not None
     and arc_code.count("principalId: archiverPrincipalId") == 2 and "archiver" not in rl),
    ("43 the publishing sequence no longer writes the recovery copy (its grant was for the dev-box era's nightly export)",
     "backupSt" not in rl and "raBackup" not in rl and "backupAccountName" not in rl),
    ("43 the lease container 'leases' (partition /id, as the trigger requires) with the archive",
     "leases ? [\n  { name: 'leases', pk: '/id', ttl: -2 }\n] : []" in cos and "param leases bool = false" in cos and "leases: eventArchive" in main),
    ("43 the switch: off by default, on in prod.bicepparam",
     "param eventArchive bool = false" in main and re.search(r"^param eventArchive = true$", prodp, re.M) is not None),
    ("43 the Function app's archive settings exist only with the switch; the trigger's identity connection; trace sampling off for the alerts",
     all(f"{k}:" in main.split("}, eventArchive ? {")[1].split("} : {})")[0] for k in ("EVENT_ARCHIVE_ENABLED", "ARCHIVE_COSMOS__accountEndpoint", "ARCHIVE_COSMOS__credential",
         "ARCHIVE_COSMOS__clientId", "ARCHIVE_BLOB_ENDPOINT", "ARCHIVE_CONTAINER", "ARCHIVER_CLIENT_ID", "ARCHIVE_CHECK_SCHEDULE",
         "AzureFunctionsJobHost__logging__applicationInsights__samplingSettings__excludedTypes"))
     and main.count("EVENT_ARCHIVE_ENABLED: '1'") == 1 and "ARCHIVE_COSMOS__credential: 'managedidentity'" in main
     and 'connection="ARCHIVE_COSMOS"' in fapp and 'lease_container_name=ARCHIVE_LEASES' in fapp and 'ARCHIVE_LEASES = "leases"' in fapp),
    ("43 alerts into the existing action group: the archiver failing, the change-feed lag over archiveLagAlertSeconds (900), the daily check failing or not run",
     "resource archiveAlerts 'Microsoft.Insights/scheduledQueryRules@2026-03-01' = [for r in archiveRules: if (eventArchive)" in al
     and all(k in al for k in ("key: 'archive-failed'", "key: 'archive-lag'", "key: 'archive-check'", "where lag > ${archiveLagSeconds}", "where runs == 0 or fails > 0"))
     and "actionGroups: [actionGroupId]" in al.split("resource archiveAlerts")[1]
     and "@minValue(60)\nparam archiveLagAlertSeconds int = 900" in main and "archiveLagSeconds: archiveLagAlertSeconds" in main and "eventArchive: eventArchive" in main),
    ("43 the alerts read the very log lines the code writes (EventArchiveFailed, EventArchived with lag_seconds, EventArchiveCheck with result)",
     all(f"\\'{e}\\'" in al and f'log("{e}"' in fapp for e in ("EventArchiveFailed", "EventArchived", "EventArchiveCheck"))
     and '"lag_seconds"' in earc and '"result"' in earc),
    ("43 delete locks (CanNotDelete) on the Cosmos DB, images and backup accounts, a parameter on by default",
     lk.count("level: 'CanNotDelete'") == 3 and all(f"scope: {x}\n" in lk for x in ("cosmosAcc", "images", "backup"))
     and "@description('CanNotDelete locks" in main and "param deleteLocks bool = true" in main and "module locks 'modules/locks.bicep' = if (deleteLocks)" in main
     and "param deleteLocks = true" in prodp),
    ("43 Key Vault purge protection checked: on, and not a parameter that could turn it off", "enablePurgeProtection: true" in kv and "enablePurgeProtection: purge" not in kv),
    ("43 no backup on a person's machine: the storage template says so where the nightly export used to be described",
     "nightly export" not in st and "no backup depends on a person's machine" in st),
]
for name, cond in u43: check(name, cond)

# ---------------------------------------------------------------- unit 46 (20 Oct 2026): bulk intake - the intake container, the jobs, the grants
itk = mod("intake.bicep"); itk_code = re.sub(r"//.*", "", itk)
def _cosmos_scopes(src): return re.findall(r"scope: '\$\{cosmosAcc\.id\}(/dbs/[^']+)'", src)
u46 = [
    ("46 the intake container 'intake' in the images account, private, with a lifecycle rule: files and their versions go intakeRetentionDays after they were last written",
     "name: 'intake'\n  properties: { publicAccess: 'None' }" in itk and "parent: imagesBlob" in itk and "prefixMatch: ['intake/']" in itk
     and "baseBlob: { delete: { daysAfterModificationGreaterThan: retentionDays } }" in itk and "version: { delete: { daysAfterCreationGreaterThan: retentionDays } }" in itk
     and "retentionDays: intakeRetentionDays" in main and "param intakeRetentionDays int = 30" in main and "managementPolicies" not in st),
    ("46 the intake job: the Workbench's image and code (python -m app.bulk_intake), Manual (an operator starts it after the dry run), no retry, the window in hours",
     "resource intakeJob 'Microsoft.App/jobs@2025-01-01' = if (deployJobs)" in itk and "triggerType: 'Manual'" in itk and "replicaTimeout: timeoutHours * 3600" in itk
     and itk.count("replicaRetryLimit: 0") == 2 and itk.count("command: ['python', '-m', 'app.bulk_intake']") == 2
     and "image: '${registry.outputs.loginServer}/workbench:${images.?workbench ?? 'none'}'" in main and "deployJobs: deployApps" in main
     and "{ name: 'BULK_JOB_HOURS', value: string(timeoutHours) }" in itk),
    ("46 the proposals job: on a schedule, 'propose', within the budget a day and the backlog cap",
     "triggerType: 'Schedule'" in itk and "cronExpression: proposalsSchedule" in itk and "args: ['propose']" in itk
     and all(f"{{ name: '{k}', value: string({v}) }}" in itk for k, v in (("PROPOSALS_DAILY_BUDGET_USD", "proposalsDailyBudgetUsd"), ("PROPOSALS_MAX_BACKLOG", "proposalsMaxBacklog"),
             ("BULK_BATCH_ROWS", "batchRows"), ("BULK_PACE_PER_S", "pacePerSecond"), ("BULK_WORKERS", "workers")))),
    ("46 X is a setting, not a constant: bulkBatchRows (50,000) in main.bicep and prod.bicepparam, which says 20,000 is the PoC's batch only",
     "param bulkBatchRows int = 50000" in main and "batchRows: bulkBatchRows" in main and re.search(r"^param bulkBatchRows = 50000$", prodp, re.M) is not None
     and "20,000 is the PoC's batch only" in prodp and "600,000" in prodp and "20000" not in itk_code),
    ("46 job names: under 32 characters for every environment name up to 7 letters and a 3-letter region (Container Apps' rule)",
     "cajIntake: 'caj-intake-${w}-${env}-${regionCodeUsed}'" in main and "cajProposals: 'caj-prop-${w}-${env}-${regionCodeUsed}'" in main
     and len("caj-intake-museum-staging-frc") < 32 and len("caj-prop-museum-staging-frc") < 32),
    ("46 the intake identity, its own (identities.bicep): writes 'events' only, the images and intake containers only, calls Content Safety, pulls the image",
     "resource intake 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = {" in ids_ and "intake: names.idIntake" in main
     and "idIntake: 'id-intake-${w}-${env}-${regionCodeUsed}'" in main and _cosmos_scopes(itk) == ["/dbs/museum/colls/events"]
     and "var writers = [identityPrincipalId, workbenchPrincipalId]" in itk and "scope: imagesContainer\n" in itk and itk.count("scope: intake\n") == 2
     and "scope: cs\n" in itk and "guid(acr.id, identityPrincipalId, roleIds.acrPull)" in itk and "scope: images\n" not in itk),
    ("46 the Workbench may now write photographs (the one-object intake stores them) and screen them: Blob Data Contributor on the images container, Cognitive Services User",
     "workbenchPrincipalId: identities.outputs.principalIds.workbench" in main and "{ name: 'CONTENT_SAFETY_ENDPOINT', value: endpoints.contentSafety }" in ca.split("resource agents")[0]
     and "{ name: 'INTAKE_CONTAINER', value: intake.?container ?? '' }" in ca and "intake: { container: 'intake'," in main),
    ("46 uploaders (people or groups) may write the intake container only, and only those listed", "resource raUploaders" in itk
     and "for p in uploaderPrincipalIds" in itk and "param intakeUploaderPrincipalIds array = []" in main and "uploaderPrincipalIds: intakeUploaderPrincipalIds" in main),
    ("46 nothing regional in the intake template", not re.search(r"(?i)france|frc|sweden|sdc|europe/paris", itk_code)),
]
for name, cond in u46: check(name, cond)

# ---------------------------------------------------------------- unit 48 (20 Oct 2026): the signed loan and partnership agreements
doc = mod("documents.bicep"); doc_code = re.sub(r"//.*", "", doc)
def doc_sku(ev):
    vals = module_values(ev, "documents", ("zoneRedundant", "geoRedundant"))
    blk = doc[doc.index("resource account 'Microsoft.Storage/storageAccounts@"):]
    return BicepEval(doc, os.path.join(B, "modules"), vals).eval(expr_text(blk, blk.index("sku:") + len("sku:")))["name"]
try:
    _d48 = {loc: doc_sku(deployment(location=loc)) for loc in ("francecentral", "italynorth", "uksouth")}
except Exception as e:
    _d48 = {"error": f"{type(e).__name__}: {e}"}
u48 = [
    ("48 an account of its own, identity only: shared keys off, Entra by default, no public network access, TLS 1.2, nothing anonymous, a private endpoint for blob",
     all(x in doc for x in ("allowSharedKeyAccess: false", "defaultToOAuthAuthentication: true", "publicNetworkAccess: 'Disabled'", "minimumTlsVersion: 'TLS1_2'",
                            "allowBlobPublicAccess: false", "defaultAction: 'Deny'", "groupId: 'blob'", "dnsZoneIds: [dnsZoneIds.blob]"))
     and "name: names.stDocuments" in main and "stDocuments: 'stdoc${w}${env}${regionCodeUsed}'" in main),
    ("48 the images account's redundancy, from the region table: GZRS by default, ZRS without a pair (Italy North), GZRS in UK South", _d48 == {"francecentral": "Standard_GZRS", "italynorth": "Standard_ZRS", "uksouth": "Standard_GZRS"}, str(_d48)),
    ("48 versioning, soft delete for blobs and containers, the change feed - and no point-in-time restore (it cannot be combined with write-once retention)",
     "isVersioningEnabled: true" in doc and "deleteRetentionPolicy: { enabled: true, days: retentionDays }" in doc and "containerDeleteRetentionPolicy: { enabled: true, days: retentionDays }" in doc
     and "changeFeed: { enabled: true, retentionInDays: retentionDays }" in doc and "restorePolicy" not in doc_code and "retentionDays: storageRetentionDays" in main.split("module documents")[1].split("\n}\n")[0]),
    ("48 the container 'documents', private; the Workbench's identity writes and reads it and nothing else in the account",
     "var containerName = 'documents'" in doc and "name: containerName\n  properties: { publicAccess: 'None' }" in doc
     and re.search(r"resource raWorkbench [^\n]*\n  name: guid\(container\.id, workbenchPrincipalId, roleIds\.storageBlobDataContributor\)\n  scope: container\n", doc) is not None
     and doc_code.count("roleAssignments@") == 1 and "workbenchPrincipalId: identities.outputs.principalIds.workbench" in main.split("module documents")[1].split("\n}\n")[0]),
    ("48 the Workbench is told where the agreements are: DOCUMENTS_ACCOUNT_URL from this account, DOCUMENTS_CONTAINER 'documents'",
     "{ name: 'DOCUMENTS_ACCOUNT_URL', value: endpoints.documents }" in ca.split("resource agents")[0] and "{ name: 'DOCUMENTS_CONTAINER', value: 'documents' }" in ca.split("resource agents")[0]
     and "documents: documents.outputs.blobEndpoint" in main and "output blobEndpoint string = account.properties.primaryEndpoints.blob" in doc),
    ("48 malware scanning on upload: Defender for Storage on this account when the StorageAccounts plan is on, capped a month, results as index tags",
     "resource scan 'Microsoft.Security/defenderForStorageSettings@2025-06-01' = if (malwareScanning)" in doc and "name: 'current'\n  scope: account" in doc
     and "capGBPerMonth: scanCapGBPerMonth" in doc and "blobScanResultsOptions: 'blobIndexTags'" in doc and "overrideSubscriptionLevelSettings: true" in doc
     and "malwareScanning: contains(map(defenderPlans, p => p.name), 'StorageAccounts')" in main and "@minValue(1)\nparam documentsScanCapGBPerMonth int = 10" in main
     and "scanCapGBPerMonth: documentsScanCapGBPerMonth" in main and "{ name: 'StorageAccounts', subPlan: 'DefenderForStorageV2' }" in prodp),
    ("48 retention: contractRetentionYears (10 by default, 1 to 100), the museum's setting; the term in days counts the leap days it can hold",
     "@minValue(1)\n@maxValue(100)\nparam contractRetentionYears int = 10" in main and "retentionYears: contractRetentionYears" in main
     and "var wormDays = retentionYears * 365 + (retentionYears + 3) / 4" in doc and 10 * 365 + (10 + 3) // 4 == 3653 and 100 * 365 + (100 + 3) // 4 <= 146000
     and re.search(r"^param contractRetentionYears = 10$", prodp, re.M) is not None),
    ("48 write-once is an option, deployed UNLOCKED; nothing in the templates locks it (a person's irreversible step, documented)",
     "resource worm 'Microsoft.Storage/storageAccounts/blobServices/containers/immutabilityPolicies@2026-04-01' = if (immutability)" in doc
     and "immutabilityPeriodSinceCreationInDays: wormDays" in doc and "allowProtectedAppendWrites: false" in doc and "param contractImmutability bool = false" in main
     and "immutability: contractImmutability" in main and "UNLOCKED" in main.split("param contractImmutability")[0].rsplit("@description", 1)[1]
     and "immutability-policy lock" not in doc_code and "deploymentScripts" not in doc_code and re.search(r"^param contractImmutability = (true|false)$", prodp, re.M) is not None),
    ("48 a delete lock with the others' switch (deleteLocks), in this module - locks.bicep keeps its three",
     "resource lock 'Microsoft.Authorization/locks@2020-05-01' = if (deleteLock)" in doc and "level: 'CanNotDelete'" in doc and "deleteLock: deleteLocks" in main and lk.count("level: 'CanNotDelete'") == 3),
    ("48 the audit logs to Log Analytics, with the marked diagnostic-settings exception", "categoryGroup: 'audit'" in doc and "scope: blob\n" in doc and "workspaceId: monitoring.outputs.workspaceId" in main.split("module documents")[1].split("\n}\n")[0]),
    ("48 nothing regional in the documents template", not re.search(r"(?i)france|frc|sweden|sdc|europe/paris", doc_code)),
    ("48 the README lists the module, its grant and its API version", any("`documents.bicep` (unit 48)" in ln for ln in readme_lines)
     and any("Microsoft.Security/defenderForStorageSettings" in ln for ln in readme_lines)),
]
for name, cond, *det in u48: check(name, cond, *det)

# ---------------------------------------------------------------- unit 24b (21 Oct 2026): the gateway's caps fit the model deployment
# Each key its own cap, the caps together within the deployment's capacity (BRIEF-24b part A, item 4). Measured figures only: the
# split is docs/runbook.md's ("The gateway's caps"), the same in infra/gateway-budget.ps1 (the live gateway) and prod.bicepparam.
ap24 = mod("apim.bicep"); gx = read(os.path.join(B, "policies", "openai-gateway.xml"))
gb24 = read(os.path.join(ROOT, "infra", "gateway-budget.ps1"))
def _bp_int(name_):
    m_ = re.search(r"^param\s+%s\s*=\s*(\d+)\s*$" % name_, bp, re.M)
    return int(m_.group(1)) if m_ else None
caps24 = {k: _bp_int(k) for k in ("gatewayVisitorTokensPerMinute", "gatewayStaffTokensPerMinute", "gatewayDirectTokensPerMinute")}
dep24 = re.search(r"\{ name: 'gpt-5\.4', model: 'gpt-5\.4', [^}\n]*capacity: (\d+) \}", bp)
tpm24 = int(dep24.group(1)) * 1000 if dep24 else 0
sum24 = sum(caps24.values()) if all(v is not None for v in caps24.values()) else None   # 24b part J: 0 is an allowance too (no direct calls)
ps24 = {k: re.search(r"^\$%s = (\d+)" % k, gb24, re.M) for k in ("adviceVisitor", "adviceStaff")}
psf24 = re.search(r"\[int\]\$Direct = (\d+)", gb24)
head24 = ("var gatewayHeadroomTokensPerMinute = filter(modelDeployments, md => md.name == gatewayModelDeployment)[0].capacity * 1000"
          " - (aiGatewayOn ? aiGatewayVisitorTokensPerMinute + aiGatewayStaffTokensPerMinute : gatewayVisitorTokensPerMinute + gatewayStaffTokensPerMinute)"
          " - gatewayDirectTokensPerMinute")   # [57: rewritten on purpose - the one check also sums the two projects' limits while the AI Gateway is in force]
u24b = [
    ("24b the caps are parameters: the visitor key's and every other key's (at least 1,000 each), the direct calls' allowance (0 or more), the deployment they fit in (gpt-5.4); the single cap is gone",
     "@minValue(1000)\nparam gatewayVisitorTokensPerMinute int" in main and "@minValue(1000)\nparam gatewayStaffTokensPerMinute int" in main
     and "@minValue(0)\nparam gatewayDirectTokensPerMinute int" in main and "param gatewayModelDeployment string = 'gpt-5.4'" in main
     and "gatewayTokensPerMinute" not in main and "gatewayTokensPerMinute" not in bp and "param tokensPerMinute int" not in ap24),
    ("24b prod.bicepparam: 150,000 for the visitor key, 50,000 for every other key, 0 for direct calls (Folio counted once, in the staff share), "
     "on the measured basis and with the larger-quota comment [24b part J: rewritten on purpose - measured 21 Oct: 100,000 missed M16, 150,000 met it]",
     caps24 == {"gatewayVisitorTokensPerMinute": 150000, "gatewayStaffTokensPerMinute": 50000, "gatewayDirectTokensPerMinute": 0}
     and all(x in bp for x in ("p95 12.89 s", "p95 30.06 s,\n// 32 errors of 60", "p50 3.85 s, p95 7.51 s, 0 errors", "Folio is counted once, in the staff share",
                               "raises the visitor cap first")), str(caps24)),
    ("24b prod.bicepparam: the two caps and the allowance sum to at most gpt-5.4's capacity (200 thousand tokens a minute)",
     tpm24 == 200000 and sum24 is not None and sum24 <= tpm24, f"{sum24} of {tpm24}"),
    ("24b main.bicep: the headroom is the named deployment's capacity less the caps and the allowance, and it reaches the gateway module [57: rewritten on purpose - with the AI Gateway in force, the projects' limits instead of the keys' caps]",
     head24 in main and "    visitorTokensPerMinute: gatewayVisitorTokensPerMinute\n    staffTokensPerMinute: gatewayStaffTokensPerMinute\n"
     "    headroomTokensPerMinute: gatewayHeadroomTokensPerMinute\n" in main),
    ("24b the gateway module takes the headroom with @minValue(0) - caps that do not fit stop the deployment - and writes all three into the policy",
     "@minValue(0)\nparam headroomTokensPerMinute int" in ap24 and "format(loadTextContent('../policies/openai-gateway.xml'), string(visitorTokensPerMinute), "
     "string(staffTokensPerMinute), string(headroomTokensPerMinute))" in ap24),
    ("24b the arithmetic as the deployment does it: today's values leave 0 or more; v1.0's 200,000 a key (20 Oct) would leave a negative headroom",
     sum24 is not None and tpm24 - sum24 >= 0 and tpm24 - (200000 + 200000 + 50000) < 0),
    ("24b the policy: the visitor caller's key on its own counter ({0}), every other key on one shared counter ({1}), the headroom stated ({2})",
     '<when condition="@(context.Subscription?.Id == "caller-visitor")">' in gx and 'counter-key="caller-visitor" tokens-per-minute="{0}"' in gx
     and 'counter-key="staff-keys" tokens-per-minute="{1}"' in gx and "{2}" in gx and gx.count("<azure-openai-token-limit ") == 2
     and set(re.findall(r"\{[^}]*\}", gx)) == {"{0}", "{1}", "{2}"} and gx.count("{") == gx.count("}") and "<otherwise>" in gx and "authentication-managed-identity" in gx and "var callers = ['agents', 'visitor']" in ap24
     and "name: 'caller-${c}'" in ap24),
    ("24b the live gateway's script and the templates give the same split (gateway-budget.ps1: -Visitor 150000 -Staff 50000, -Direct 0) "
     "[24b part J: rewritten on purpose - the split as measured 21 Oct]",
     all(ps24.values()) and psf24 is not None and int(ps24["adviceVisitor"].group(1)) == caps24["gatewayVisitorTokensPerMinute"]
     and int(ps24["adviceStaff"].group(1)) == caps24["gatewayStaffTokensPerMinute"] and int(psf24.group(1)) == caps24["gatewayDirectTokensPerMinute"]),
    ("24b an Application Insights diagnostic on the production gateway, if one is ever added, continues the caller's trace (W3C) [57: rewritten on purpose - the service-wide Azure Monitor diagnostic of the logging rule is not an Application Insights one]",
     "name: 'applicationinsights'" not in ap24 or "httpCorrelationProtocol: 'W3C'" in ap24),
    ("24b the README lists the new parameters", any("`gatewayVisitorTokensPerMinute`" in ln and "`gatewayDirectTokensPerMinute`" in ln for ln in readme_lines)),
]
for name, cond, *det in u24b: check(name, cond, *det)

# ---------------------------------------------------------------- Trace v1.0's model step - a switch, off by default 52b: no Foundry agent
# - the agent's name is no longer a parameter or a setting
_m52 = read(os.path.join(B, "main.bicep")); _c52 = read(os.path.join(B, "modules", "containerapps.bicep")); _p52 = read(os.path.join(B, "prod.bicepparam"))
_c52_agents = _c52[_c52.index("name: 'agents'"):_c52.index("// ---------------------------------------------------------------- the visitor page")]
u52 = [
    ("52 main.bicep: traceModel is a parameter, off by default, described [52b: rewritten on purpose - no agent name]",
     "param traceModel bool = false" in _m52 and "(TRACE_MODEL on the agent host)" in _m52),
    ("52 main.bicep passes it to the apps module [52b: rewritten on purpose]", "traceModel: traceModel" in _m52),
    ("52 the agent host gets TRACE_MODEL from the switch ('1' on, '0' off) [52b: rewritten on purpose]",
     "{ name: 'TRACE_MODEL', value: traceModel ? '1' : '0' }" in _c52_agents),
    ("52b no traceAgentName parameter; TRACE_AGENT_NAME only from agentNames.trace on the agent host [57: rewritten on purpose - the production design restores the agent route behind TRACE_AGENT_NAME, off in the demo]",
     "traceAgentName" not in _m52 + _c52 + _p52 and (_m52 + _c52 + _p52).count("name: 'TRACE_AGENT_NAME'") == 1
     and "{ name: 'TRACE_AGENT_NAME', value: agentNames.?trace ?? '' }" in _c52_agents),
    ("52 prod.bicepparam keeps it off and says why", "param traceModel = false" in _p52 and "off until the museum has measured it" in _p52),
    ("52 no new resource: nothing in the templates names Trace's model step outside these settings",
     not re.search(r"(?m)^resource\s+\w*trace", _m52 + _c52, re.I)),
]
for name, cond, *det in u52: check(name, cond, *det)

# ---- BEGIN unit 55 (21 Oct 2026; Alex 17:33-17:46): staff reach the Workbench only from inside the museum's network - Front Door carries visitors only
# Front Door is outside the EU Data Boundary (ADR-007; GDPR data map section 6, caveat 2): no staff traffic may cross it.
_mS = read(os.path.join(B, "main.bicep")); _fS = mod("frontdoor.bicep"); _aS = mod("alerts.bicep"); _cS = mod("containerapps.bicep")
_nS = mod("network.bicep"); _dS = mod("staffdns.bicep"); _pS = read(os.path.join(B, "prod.bicepparam")); _wS = read(os.path.join(B, "whatif-prod.ps1"))
_rS = read(os.path.join(B, "README.md")); _eS = read(os.path.join(B, "entra-app.ps1"))
_code = lambda t: re.sub(r"(?m)^\s*//.*$|\s//\s.*$", "", t)      # the template without its comments
_edge = _mS[_mS.index("module edge 'modules/frontdoor.bicep'"):]; _edge = _edge[:_edge.index("\n}\n")]
_alert = _mS[_mS.index("module alerts 'modules/alerts.bicep'"):]; _alert = _alert[:_alert.index("\n}\n")]
_sites = _fS[_fS.index("var sites = ["):]; _sites = _sites[:_sites.index("\n]")]
_sec = _fS[_fS.index("resource security "):]; _sec = _sec[:_sec.index("\n}\n")]
_dns = _mS[_mS.index("module staffDns 'modules/staffdns.bicep'"):]; _dns = _dns[:_dns.index("\n}\n")]
_wb = _cS[_cS.index("resource workbench 'Microsoft.App/containerApps"):]; _wb = _wb[:_wb.index("\n}\n")]
_ing = _wb[_wb.index("ingress: {"):]; _ing = _ing[:_ing.index("}")]
uS = [
    ("55 staff 1 Front Door publishes the visitor page only: no route, origin group or Private Link origin for the Workbench - the word is nowhere in its code",
     "key: 'visitor'" in _sites and _sites.count("key: '") == 1 and "workbench" not in _code(_fS).lower()),
    ("55 staff 2 Front Door's WAF policy covers the one endpoint (and its custom domain when there is one)",
     "endpoints[0].id" in _sec and "endpoints[1]" not in _sec and "customDomains[0].id" in _sec and "customDomains[1]" not in _sec),
    ("55 staff 3 main.bicep gives Front Door no Workbench and the alerts no Workbench URL; the Workbench's address is its private one",
     "workbenchHost" not in _edge and "workbenchUrl" not in _alert
     and "output workbenchUrl string = deployApps ? 'https://${apps.outputs.workbenchFqdn}' : ''" in _mS
     and "output workbenchHost string = '${names.caWorkbench}.${apps.outputs.defaultDomain}'" in _mS and "edge!.outputs.workbenchUrl" not in _mS),
    ("55 staff 4 no public ingress anywhere for the Workbench: the environment is internal (no public endpoint); its ingress takes traffic from the VNet "
     "('anywhere' on an internal environment means the VNet - Microsoft Learn), never 'environment only', which would hide it from the museum's network too; "
     "its sign-in returns to its private name",
     "internal: true" in _cS and "external: true" in _ing and "external: false" not in _ing and "publicHosts.workbench" not in _cS
     and "'https://${appNames.workbench}.${cae.properties.defaultDomain}/auth/callback'" in _wb
     and "output defaultDomain string = cae.properties.defaultDomain" in _cS and "output staticIp string = cae.properties.staticIp" in _cS),
    ("55 staff 5 the Workbench's private name: a zone for the environment's domain, every name and the apex to its private address, linked to the spoke's VNet and, when hubVnetId is set, the hub's",
     "name: zoneName" in _dS and _dS.count("Microsoft.Network/privateDnsZones/A@2024-06-01") == 2 and "name: '*'" in _dS and "name: '@'" in _dS
     and _dS.count("{ ipv4Address: staticIp }") == 2 and _dS.count("ttl: ttlSeconds") == 2 and "[for (vnetId, i) in vnetIds:" in _dS and "registrationEnabled: false" in _dS
     and "zoneName: apps.outputs.defaultDomain" in _dns and "staticIp: apps.outputs.staticIp" in _dns
     and "vnetIds: empty(hubVnetId) ? [network.outputs.vnetId] : [network.outputs.vnetId, hubVnetId]" in _dns),
    ("55 staff 6 the hub is an optional parameter (empty by default) used for the zone's link only: no peering or gateway is built here - the spoke's connection to the hub and the VPN or ExpressRoute are the platform team's (a stated assumption)",
     "param hubVnetId string = ''" in _mS and "virtualNetworkPeerings" not in _code(_nS) + _code(_mS) + _code(_dS)
     and "hubGatewayTransit" not in _mS + _pS and "staffDnsVnetIds" not in _mS + _pS),
    ("55 staff 7 no internet availability test for the Workbench (it has no public address); the visitor page keeps its own; the Workbench's 5xx and p95 alerts stay",
     "url: '${visitorUrl}/health'" in _aS and "workbenchUrl" not in _aS and "{ key: 'workbench', id: appIds.workbench }" in _aS
     and "{ key: 'workbench', role: 'workbench', seconds: p95Seconds.workbench }" in _aS),
    ("55 staff 8 the parameter file: no public Workbench host; the hub's id from MUSEUM_HUB_VNET_ID, empty by default (the what-if sets it empty)",
     "MUSEUM_WORKBENCH_HOST" not in _pS and "param hubVnetId = readEnvironmentVariable('MUSEUM_HUB_VNET_ID', '')" in _pS and '$env:MUSEUM_HUB_VNET_ID = ""' in _wS),
    ("55 staff 9 the README's table and steps: Front Door 'for visitors only', the new module's row, the private name, the hub's id, the new API version; no peering",
     "| `frontdoor.bicep` | The public edge, for visitors only |" in _rS and "| `staffdns.bicep` (unit 55, 21 Oct 2026) | The Workbench's private name |" in _rS
     and "Staff never come through Front Door" in _rS and "workbenchHost" in _rS and "MUSEUM_HUB_VNET_ID" in _rS
     and "Microsoft.Network/privateDnsZones/A" in _rS and "virtualNetworkPeerings" not in _rS),
    ("55 staff 10 the sign-in script returns to the Workbench's private name (the workbenchHost output)", "workbenchHost output" in _eS),
    ("55 staff 11 nothing region-specific in the new module: every value a parameter (zone name, address, VNets, time to live)",
     not FRENCH.search(_dS) and all(f"param {x}" in _dS for x in ("zoneName", "staticIp", "vnetIds", "ttlSeconds"))),
]
for name, cond, *det in uS: check(name, cond, *det)
# END

# ---------------------------------------------------------------- unit 24b part G (21 Oct 2026): the event store append-only by role, an alert on any delete
# The demo's writers have held the custom role MNAR Ledger Append-Only since 9 Oct (Z2: infra/cosmos-append-only-role.json, applied by
# infra/cosmos-append-only.ps1); production gave its writers the built-in Data Contributor, which may delete and rewrite.
LEDGER_ACTIONS = ["Microsoft.DocumentDB/databaseAccounts/readMetadata",
                  "Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers/items/create",
                  "Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers/items/read",
                  "Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers/executeQuery",
                  "Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers/readChangeFeed"]
DC = "00000000-0000-0000-0000-000000000002"                    # Cosmos DB Built-in Data Contributor
role_json = json.load(open(os.path.join(ROOT, "infra", "cosmos-append-only-role.json"), encoding="utf-8"))
rl_g = re.sub(r"//.*", "", rl); itk_g = re.sub(r"//.*", "", mod("intake.bicep")); arc_g = re.sub(r"//.*", "", mod("archive.bicep"))
al_g = mod("alerts.bicep"); bcdr_g = read(os.path.join(ROOT, "docs", "bcdr.md")); _ADR7 = os.path.exists(os.path.join(ROOT, "docs", "adr", "ADR-007-identity-gdpr-eu-residency.md"))   # the record with its amendments: not in every copy
adr7_g = read(os.path.join(ROOT, "docs", "adr", "ADR-007-identity-gdpr-eu-residency.md")) if _ADR7 else ""
_led = block_after(rl_g, rl_g.index("resource ledgerAppendOnly ") + len("resource ledgerAppendOnly ")) if "resource ledgerAppendOnly " in rl_g else ""
_lra = block_after(rl_g, rl_g.index("resource ledgerRa ") + len("resource ledgerRa ")) if "resource ledgerRa " in rl_g else ""
_cra = rl_g.split("resource cosmosRa ", 1)[1].split("\n}]", 1)[0] if "resource cosmosRa " in rl_g else ""
_dc_grants = (re.findall(r"\{ p: principals\.(\w+), scope: '([^']+)' \}", rl_g.split("var cosmosGrants", 1)[1].split("]", 1)[0]) if "var cosmosGrants" in rl_g else None)
_sql_files = sorted(os.path.basename(f) for f in files if "sqlRoleAssignments" in code[f][0])
_dc_files = sorted(os.path.basename(f) for f in files if DC in re.sub(r"//.*", "", code[f][0]))
_alert = al_g.split("resource eventStoreDeletes ", 1)[1] if "resource eventStoreDeletes " in al_g else ""
_q = (re.search(r"\n          query: '((?:[^'\\]|\\.)*)'", _alert) or re.search("x^", "")) if _alert else None
_q = _q.group(1) if _q else ""
_diag = cos.split("resource diag ", 1)[1] if "resource diag " in cos else ""
_cos_row = next((ln for ln in bcdr_g.splitlines() if ln.startswith("| **Cosmos DB** |")), "")
# the writers' own code: each identity's code creates and reads only (the visitor's guide and the dev box's demo_set.py excepted, below)
_writer_code = []
for d_, keep in ((os.path.join(ROOT, "src", "agents"), lambda n: n not in ("echo_v0.py", "demo_set.py")), (os.path.join(ROOT, "src", "workbench", "app"), lambda n: True),
                 (os.path.join(ROOT, "src", "functions"), lambda n: True)):
    for n in sorted(os.listdir(d_)):
        if n.endswith(".py") and keep(n):
            _writer_code.append((n, read(os.path.join(d_, n))))
_rewrites = [n for n, t in _writer_code if re.search(r"\.(upsert_item|replace_item|patch_item|delete_item|delete_all_items_by_partition_key|execute_item_batch)\(", t)]
_creates = sorted({n for n, t in _writer_code if ".create_item(" in t})
u24g = [
    ("24b G the custom role's actions are exactly the five - readMetadata, items/create, items/read, executeQuery, readChangeFeed "
     "(infra/cosmos-append-only-role.json, MNAR Ledger Append-Only, the demo's since 9 Oct): no replace, upsert, patch or delete",
     role_json.get("RoleName") == "MNAR Ledger Append-Only" and len(role_json.get("Permissions") or []) == 1
     and sorted(role_json["Permissions"][0].get("DataActions") or []) == sorted(LEDGER_ACTIONS) and len(role_json["Permissions"][0]["DataActions"]) == 5
     and not role_json["Permissions"][0].get("NotDataActions") and not re.search(r"(?i)replace|upsert|patch|delete|\*", json.dumps(role_json["Permissions"]))),
    ("24b G roles.bicep defines that role from the same file (loadJsonContent): a CustomRole, assignable at the database only, its name and "
     "id from the account (no GUID pinned)",
     "var ledgerRole = loadJsonContent('../../cosmos-append-only-role.json')" in rl_g
     and os.path.exists(os.path.normpath(os.path.join(B, "modules", "../../cosmos-append-only-role.json")))
     and "'Microsoft.DocumentDB/databaseAccounts/sqlRoleDefinitions@2026-03-15'" in rl_g.split("resource ledgerAppendOnly ", 1)[-1].split("\n", 1)[0]
     and all(x in _led for x in ("name: guid(cosmosAcc.id, ledgerRole.RoleName)", "roleName: ledgerRole.RoleName", "type: 'CustomRole'",
                                 "assignableScopes: ['${cosmosAcc.id}/dbs/museum']", "{ dataActions: ledgerRole.Permissions[0].DataActions }"))
     and "notDataActions" not in rl_g and "output ledgerRoleDefinitionId string = ledgerAppendOnly.id" in rl_g),
    ("24b G the agents, the Workbench and the publishing sequence hold the custom role at /dbs/museum, in place of the built-in Data "
     "Contributor - the same assignment names, so a redeploy updates them",
     "var ledgerWriters = [principals.agents, principals.workbench, principals.saga]" in rl_g and "[for p in ledgerWriters:" in rl_g
     and all(x in _lra for x in ("name: guid(cosmosAcc.id, p, '/dbs/museum')", "roleDefinitionId: ledgerAppendOnly.id", "principalId: p",
                                 "scope: '${cosmosAcc.id}/dbs/museum'"))),
    ("24b G the intake job (unit 46) holds it too, on 'events' only: its code creates and reads events (CosmosStore)",
     "roleDefinitionId: ledgerRoleDefinitionId" in itk_g and DC not in itk_g and "param ledgerRoleDefinitionId string" in itk_g
     and "ledgerRoleDefinitionId: access.outputs.ledgerRoleDefinitionId" in main and _cosmos_scopes(mod("intake.bicep")) == ["/dbs/museum/colls/events"]),
    ("24b G no production identity holds the built-in Data Contributor on the event store: it is left on the visitor's own container (as it "
     "was) and the archive's 'leases' (unit 43) only - never the database, 'events' or 'sources' [57: rewritten on purpose - the staff "
     "project's identity holds it on the agents' own database, /dbs/enterprise_memory (the standard agent setup), never on museum]",
     _sql_files == ["agentservice.bicep", "archive.bicep", "intake.bicep", "roles.bicep"] and _dc_files == ["agentservice.bicep", "archive.bicep", "roles.bicep"]
     and _cosmos_scopes(mod("agentservice.bicep")) == ["/dbs/enterprise_memory"]
     and _dc_grants == [("visitor", "/dbs/museum/colls/visitor-events")] and rl_g.count(DC) == 1 and DC in _cra and "[for g in cosmosGrants:" in rl_g
     and [s_ for r_, s_ in re.findall(r"\{ role: '([0-9-]+)', scope: '([^']+)' \}", arc_g) if r_ == DC] == ["/dbs/museum/colls/leases"]),
    ("24b G every production writer's code creates and reads only: no upsert, replace, patch, delete or batch on the event store in the agents, "
     "the Workbench (and the intake job), the publishing sequence",
     not _rewrites and {"host.py", "folio_v0.py", "cachet_v0.py", "main.py", "bulk_intake.py", "function_app.py"} <= set(_creates)),
    ("24b G the delete alert: any Delete, Replace, Upsert or Patch on 'events' or 'sources' (CDBDataPlaneRequests, the museum database), "
     "refused or not - never 'leases' or 'visitor-events' - to the existing action group",
     "resource eventStoreDeletes 'Microsoft.Insights/scheduledQueryRules@2026-03-01' = if (eventStoreDeleteAlert)" in al_g
     and _q.startswith("CDBDataPlaneRequests | ") and "DatabaseName == \\'museum\\'" in _q and "CollectionName in (\\'events\\', \\'sources\\')" in _q
     and "OperationName in (\\'Delete\\', \\'Replace\\', \\'Upsert\\', \\'Patch\\')" in _q and "StatusCode" in _q and "AadPrincipalId" in _q
     and "leases" not in _q and "visitor-events" not in _q and "actionGroups: [actionGroupId]" in _alert and "scopes: [workspaceId]" in _alert
     and "severity: 1" in _alert and "name: 'alert-event-store-delete'" in _alert),
    ("24b G the alert is a parameter, on by default: eventStoreDeleteAlert true in main.bicep, alerts.bicep and prod.bicepparam, passed through",
     "param eventStoreDeleteAlert bool = true" in main and "param eventStoreDeleteAlert bool = true" in al_g and "eventStoreDeleteAlert: eventStoreDeleteAlert" in main
     and re.search(r"^param eventStoreDeleteAlert = true$", bp, re.M) is not None),
    ("24b G the alert's rows exist: the account's diagnostic setting sends every log category (allLogs, DataPlaneRequests among them) to the "
     "workspace, resource-specific (CDBDataPlaneRequests)",
     "scope: account" in _diag and "workspaceId: workspaceId" in _diag and "logAnalyticsDestinationType: 'Dedicated'" in _diag
     and "{ categoryGroup: 'allLogs', enabled: true }" in _diag and "CDBDataPlaneRequests" in cos),
    ("24b G docs: bcdr.md's Cosmos DB row says what stops a delete (the role, the delete lock, the alert, continuous backup, the archive); "
     "ADR-007's amendment line; the README's roles table and parameters",
     all(x in _cos_row for x in ("MNAR Ledger Append-Only", "delete lock", "`eventStoreDeleteAlert`", "continuous backup", "the archive"))
     and ((not _ADR7) or ("**Amendment — 21 October 2026 (unit 24b, part G)" in adr7_g and "MNAR Ledger Append-Only" in adr7_g))
     and sum(1 for ln in readme_lines if ln.startswith(("| agents | MNAR Ledger Append-Only", "| workbench | MNAR Ledger Append-Only", "| saga | MNAR Ledger Append-Only"))) == 3
     and any("`eventStoreDeleteAlert`" in ln for ln in readme_lines)),
]
for name, cond in u24g: check(name, cond)

# BEGIN: every model call through Foundry's AI Gateway - two projects, the
# Agent Service's standard setup in the museum's own resources, the agents' gateway connection, API Management's private endpoint, the
# logging rule on every API, the projects' limits within the one capacity check. The AI Gateway itself is a portal step (no Bicep).
import ipaddress   # noqa: E402
_m57 = read(os.path.join(B, "main.bicep")); _p57 = read(os.path.join(B, "prod.bicepparam")); _r57 = read(os.path.join(B, "README.md"))
_f57 = mod("foundry.bicep"); _a57 = mod("apim.bicep"); _s57 = mod("agentservice.bicep"); _n57 = mod("network.bicep"); _ro57 = mod("roles.bicep")
_c57 = mod("containerapps.bicep"); _j57 = json.load(open(os.path.join(B, "roles.json"), encoding="utf-8"))
_agents57 = _c57[_c57.index("resource agents 'Microsoft.App/containerApps"):_c57.index("// ---------------------------------------------------------------- the visitor page")]
_wb57 = _c57[_c57.index("resource workbench 'Microsoft.App/containerApps"):_c57.index("resource workbenchAuth")]
_vis57 = _c57[_c57.index("resource visitor 'Microsoft.App/containerApps"):]
_log57 = _a57[_a57.index("resource logRule "):]; _log57 = _log57[:_log57.index("\n}\n")]
_mg57 = _ro57.split("var modelGrants = [")[1].split("]")[0]
_rv57 = _ro57[_ro57.index("resource raVisitorProject "):]; _rv57 = _rv57[:_rv57.index("\n}\n")]
_rs57 = _ro57[_ro57.index("resource raStaffProject "):]; _rs57 = _rs57[:_rs57.index("\n}]\n")]
_head57 = ("var gatewayHeadroomTokensPerMinute = filter(modelDeployments, md => md.name == gatewayModelDeployment)[0].capacity * 1000 - (aiGatewayOn ? "
           "aiGatewayVisitorTokensPerMinute + aiGatewayStaffTokensPerMinute : gatewayVisitorTokensPerMinute + gatewayStaffTokensPerMinute) - gatewayDirectTokensPerMinute")
_on57 = ("var aiGatewayOn = !empty(aiGatewayUrls.?visitor ?? '') && !empty(aiGatewayUrls.?staff ?? '') && !empty(aiGatewayKeys.?visitor ?? '') "
         "&& !empty(aiGatewayKeys.?staff ?? '')")
def _bp57(name_):
    m_ = re.search(r"^param\s+%s\s*=\s*(\d+)\s*$" % name_, _p57, re.M)
    return int(m_.group(1)) if m_ else None
_proj57 = {k: _bp57(k) for k in ("aiGatewayVisitorTokensPerMinute", "aiGatewayStaffTokensPerMinute")}
def _left57(on, direct):
    """the check's own arithmetic (main.bicep) on prod.bicepparam's values: gpt-5.4's capacity less what a caller can reach"""
    keys = (caps24.get("gatewayVisitorTokensPerMinute") or 0) + (caps24.get("gatewayStaffTokensPerMinute") or 0)
    return tpm24 - ((_proj57["aiGatewayVisitorTokensPerMinute"] or 0) + (_proj57["aiGatewayStaffTokensPerMinute"] or 0) if on else keys) - direct
try:
    _nm57 = names_of(deployment()); _nm57b = names_of(deployment(location="brazilsouth", regionCode="brs5x"[:4], drLocation="brazilsoutheast", drRegionCode="bse"))
except Exception as e:
    _nm57 = _nm57b = {"error": f"{type(e).__name__}: {e}"}
_vnet57 = ipaddress.ip_network("10.70.0.0/22")
_sub57 = {"apps": list(_vnet57.subnets(new_prefix=23))[0], "func": list(_vnet57.subnets(new_prefix=26))[8], "apim": list(_vnet57.subnets(new_prefix=27))[18],
          "pe": list(_vnet57.subnets(new_prefix=24))[3], "agent": list(_vnet57.subnets(new_prefix=25))[5]}
_files57 = [os.path.join(dp, f) for dp, _, fs in os.walk(B) for f in fs if f.endswith((".bicep", ".bicepparam"))]
u57 = [
    ("57 two Foundry projects, visitor and staff, replace the single project; their names follow the templates' naming (proj-museum-visitor-prod, proj-museum-staff-prod)",
     "aifProject: " not in _m57 and "aifProjectVisitor: 'proj-${w}-visitor-${env}'" in _m57 and "aifProjectStaff: 'proj-${w}-staff-${env}'" in _m57
     and _f57.count("'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {") == 2 and "name: projectNames.visitor" in _f57 and "name: projectNames.staff" in _f57
     and "param projectName string" not in _f57 and "projectNames: { visitor: names.aifProjectVisitor, staff: names.aifProjectStaff }" in _m57
     and _nm57.get("aifProjectVisitor") == "proj-museum-visitor-prod" and _nm57.get("aifProjectStaff") == "proj-museum-staff-prod", str(_nm57.get("error", ""))),
    ("57 the visitor identity holds a role on the visitor project ONLY (Foundry User) - nothing on the staff project or the Foundry resource; the agent host and the Workbench on the staff project "
     "[69: rewritten on purpose - on the Foundry resource, Cognitive Services Speech User for the guide's voice (raVisitorSpeech, checked below), never a model role]",
     "principals.visitor" not in _mg57 and "principals.agents" not in _mg57 and "principals.workbench" not in _mg57
     and "{ p: principals.saga, r: roleIds.cognitiveServicesOpenAIUser }" in _mg57 and "{ p: apimPrincipalId, r: roleIds.cognitiveServicesOpenAIUser }" in _mg57
     and "scope: projVisitor" in _rv57 and "principalId: principals.visitor" in _rv57 and "roleIds.foundryUser" in _rv57 and _ro57.count("scope: projVisitor") == 1
     and "[for p in [principals.agents, principals.workbench]: {\n  name: guid(projStaff.id, p, roleIds.foundryUser)\n  scope: projStaff" in _rs57
     and "visitor" not in _rs57 and _ro57.count("scope: projStaff") == 1 and "foundryProjects: foundry.outputs.projects" in _m57),
    ("57 the agents' state in the museum's own resources (the standard setup): the event store's Cosmos DB account (threads), a storage account of their own (files), RESEARCH search (vectors) - by the staff project's identity, no key",
     all(f"category: '{c}'\n    target: {t}\n    authType: 'AAD'" in _s57 for c, t in (("CosmosDb", "cosmosAcc.properties.documentEndpoint"),
         ("AzureStorageAccount", "files.properties.primaryEndpoints.blob"), ("CognitiveSearch", "searchEndpoint")))
     and _s57.count("isSharedToAll: false") == 5 and "searchName: searchServices.outputs.researchName" in _m57 and "searchEndpoint: searchServices.outputs.researchEndpoint" in _m57
     and "publicName" not in _s57 and "cosmosAccountName: cosmos.outputs.name" in _m57),
    ("57 the capability hosts: the account's (Agents), then the staff project's (threads, files, vectors) after its identity's roles; the state database's data role after it, on enterprise_memory only",
     "capabilityHostKind: 'Agents'" in _f57 and "threadStorageConnections: [connThreads.name]" in _s57 and "storageConnections: [connFiles.name]" in _s57
     and "vectorStoreConnections: [connVectors.name]" in _s57 and "dependsOn: [raCosmos, raFiles, raSearch]" in _s57 and "dependsOn: [capHost]" in _s57
     and "scope: '${cosmosAcc.id}/dbs/enterprise_memory'" in _s57 and "sqlRoleDefinitions/00000000-0000-0000-0000-000000000002" in _s57
     and all(f"roleIds.{r}" in _s57 for r in ("cosmosDbOperator", "storageBlobDataOwner", "searchIndexDataContributor", "searchServiceContributor"))
     and _j57["roles"].get("cosmosDbOperator") == {"name": "Cosmos DB Operator"} and _j57["roles"].get("searchServiceContributor") == {"name": "Search Service Contributor"}
     and "accountCapabilityHostName: foundry.outputs.capabilityHostName" in _m57),
    ("57 the Agent Service runs injected into its own subnet (snet-agent, delegated to Microsoft.App/environments): a /25 of the /22, clear of the four others",
     "agent: cidrSubnet(addressPrefix, 25, 5)" in _n57 and "name: 'snet-agent'" in _n57 and "['apps', 'func', 'apim', 'pe', 'agent']" in _n57
     and "networkSecurityGroup: { id: nsgs[4].id }" in _n57 and "agent: vnet.properties.subnets[4].id" in _n57
     and "scenario: 'agent'\n        subnetArmId: agentSubnetId\n        useMicrosoftManagedNetwork: false" in _f57 and "agentSubnetId: network.outputs.subnetIds.agent" in _m57
     and all(_sub57[a].subnet_of(_vnet57) for a in _sub57) and not any(_sub57[a].overlaps(_sub57[b]) for a in _sub57 for b in _sub57 if a < b)),
    ("57 the agents' files: an account of their own - identity only, no public access, TLS 1.2, a private endpoint; its name fits Azure's rule in any region",
     all(x in _s57 for x in ("allowSharedKeyAccess: false", "publicNetworkAccess: 'Disabled'", "minimumTlsVersion: 'TLS1_2'", "allowBlobPublicAccess: false",
                             "groupId: 'blob'", "dnsZoneIds: [dnsZoneIds.blob]", "name: storageName"))
     and "stAgent: 'stag${w}${env}${regionCodeUsed}'" in _m57 and "storageName: names.stAgent" in _m57
     and all(re.fullmatch(r"[a-z0-9]{3,24}", n.get("stAgent", "")) for n in (_nm57, _nm57b)), f"{_nm57.get('stAgent')} / {_nm57b.get('stAgent')}"),
    ("57 the agents' gateway connection (category ApiManagement, never shared to all): before the AI Gateway the gateway's models API with the staff key (the per-key cap applies); with it the staff project's URL and key",
     "resource connGateway 'Microsoft.CognitiveServices/accounts/projects/connections@2025-04-01-preview' = if (!throughAiGateway)" in _s57
     and "resource connAiGateway 'Microsoft.CognitiveServices/accounts/projects/connections@2025-04-01-preview' = if (throughAiGateway)" in _s57
     and _s57.count("category: 'ApiManagement'") == 2 and "target: '${gatewayUrl}/models/openai'" in _s57 and "key: staffKey.listSecrets().primaryKey" in _s57
     and "target: '${aiGatewayStaffUrl}/openai'" in _s57 and "key: aiGatewayStaffKey" in _s57 and _s57.count("deploymentInPath: 'true'") == 2
     and "@secure()\n@description('The staff project\\'s AI Gateway key" in _s57 and "staffSubscriptionName string = 'caller-agents'" in _s57
     and "connectionName string = 'models-gateway'" in _s57 and "output agentModelConnection string = agentService.outputs.modelConnection" in _m57),
    ("57 API Management's inbound private endpoint (sub-resource Gateway, zone privatelink.azure-api.net): a parameter, on by default and in prod.bicepparam",
     "module pe 'pe.bicep' = if (privateEndpoint)" in _a57 and "groupId: 'Gateway'" in _a57 and "dnsZoneIds: [dnsZoneId]" in _a57
     and "apim: 'privatelink.azure-api.net'" in _n57 and "param gatewayPrivateEndpoint bool = true" in _m57 and "privateEndpoint: gatewayPrivateEndpoint" in _m57
     and "dnsZoneId: network.outputs.dnsZoneIds.apim" in _m57 and re.search(r"^param gatewayPrivateEndpoint = true$", _p57, re.M) is not None),
    ("57 the projects' limits are parameters - visitor 150,000 and staff 50,000 by default and in prod.bicepparam (the 21 Oct measurement) - and an output for the portal step",
     "@minValue(1000)\nparam aiGatewayVisitorTokensPerMinute int = 150000" in _m57 and "@minValue(1000)\nparam aiGatewayStaffTokensPerMinute int = 50000" in _m57
     and _proj57 == {"aiGatewayVisitorTokensPerMinute": 150000, "aiGatewayStaffTokensPerMinute": 50000}
     and "visitor: { project: names.aifProjectVisitor, tokensPerMinute: aiGatewayVisitorTokensPerMinute }" in _m57
     and "staff: { project: names.aifProjectStaff, tokensPerMinute: aiGatewayStaffTokensPerMinute }" in _m57, str(_proj57)),
    ("57 ONE capacity check, 24b's extended: before the AI Gateway the keys' caps, with it the two projects' limits, always the direct allowance - into the same @minValue(0) headroom; no second check",
     _head57 in _m57 and _on57 in _m57 and _m57.count("capacity * 1000") == 1 and _m57.count("gatewayHeadroomTokensPerMinute") == 2
     and "@minValue(0)\nparam headroomTokensPerMinute int" in _a57 and "projectsInForce: aiGatewayOn" in _m57),
    ("57 the arithmetic as the deployment does it, on prod.bicepparam's values: before the AI Gateway the caps fit; with it 150,000 + 50,000 is all of gpt-5.4's 200,000 - 0 left with no direct allowance, a stop with any; a key beside the projects could not fit",
     tpm24 == 200000 and _left57(False, caps24.get("gatewayDirectTokensPerMinute") or 0) >= 0 and _left57(True, 0) == 0 and _left57(True, 1) < 0
     and tpm24 - 150000 - 50000 - 1000 < 0, f"before {_left57(False, caps24.get('gatewayDirectTokensPerMinute') or 0)}; with {_left57(True, 0)}"),
    ("57 with the AI Gateway in force the per-key subscriptions are suspended and Key Vault's gateway keys hold the projects' keys (the apps' references unchanged); every key is a secure parameter, never an output",
     "state: projectsInForce ? 'suspended' : 'active'" in _a57 and "= [for (c, i) in callers: if (!projectsInForce) {" in _a57
     and "= [for c in callers: if (projectsInForce) {" in _a57 and "value: projectKeys[projectOf[c]]" in _a57 and "var projectOf = { agents: 'staff', visitor: 'visitor' }" in _a57
     and re.search(r"@secure\(\)\n@description\([^\n]*\)\nparam projectKeys object", _a57) is not None and re.search(r"@secure\(\)\n@description\([^\n]*\)\nparam aiGatewayKeys object", _m57) is not None
     and not any(re.search(r"(?m)^output .*(aiGatewayKeys|projectKeys|aiGatewayStaffKey|listSecrets|aiGatewayOn)", t) for t in (_m57, _a57, _s57))
     and _c57.count("keyVaultUrl:") == 6),
    ("57 no AI Gateway association in the templates - it is the portal step (Manage > AI Gateway; no Bicep or CLI step is documented): no product, no resource link; the README's step 11 says how",
     not any(re.search(r"Microsoft\.Resources/links|Microsoft\.ApiManagement/service/products|Microsoft\.ApiManagement/service/gateways", read(f_)) for f_ in _files57)
     and "Manage > AI Gateway" in _r57 and "Add project to gateway" in _r57 and "Token management" in _r57),
    ("57 the logging rule on every API (All APIs, so the AI Gateway's API too): every call, no headers, no bodies, no client IP",
     "parent: apim\n  name: 'azuremonitor'" in _log57 and "logClientIp: false" in _log57 and "percentage: 100" in _log57
     and _log57.count("request: { headers: [], body: { bytes: 0 } }") == 2 and _log57.count("response: { headers: [], body: { bytes: 0 } }") == 2
     and "loggerId: '${apim.id}/loggers/azuremonitor'" in _log57),
    ("57 the apps: APIM_MODELS_URL on all three (empty before the portal step); the agents' names; each run's conversation deleted (on in production); the Workbench on the staff project; the guide's cache embeddings through the gateway",
     "{ name: 'APIM_MODELS_URL', value: modelsUrls.?staff ?? '' }" in _agents57 and "{ name: 'APIM_MODELS_URL', value: modelsUrls.?staff ?? '' }" in _wb57
     and "{ name: 'APIM_MODELS_URL', value: modelsUrls.?visitor ?? '' }" in _vis57 and "{ name: 'ECHO_CACHE_EMBED_DIRECT', value: '0' }" in _vis57
     and "{ name: 'FOLIO_AGENT_NAME', value: agentNames.?folio ?? 'Folio' }" in _agents57 and "{ name: 'MAQUETTE_AGENT_NAME', value: agentNames.?maquette ?? '' }" in _wb57
     and "{ name: 'AGENT_DELETE_CONVERSATIONS', value: agentDeleteConversations ? '1' : '0' }" in _agents57 and "{ name: 'AGENT_DELETE_CONVERSATIONS', value: agentDeleteConversations ? '1' : '0' }" in _wb57
     and "{ name: 'FOUNDRY_PROJECT_ENDPOINT', value: endpoints.foundryProject }" in _wb57 and "foundryProject: foundry.outputs.projectEndpoints.staff" in _m57
     and "modelsUrls: aiGatewayOn ? aiGatewayUrls : {}" in _m57 and re.search(r"^param agentDeleteConversations = true$", _p57, re.M) is not None
     and "param agentDeleteConversations bool = false" in _c57 and "MUSEUM_AIGW_STAFF_KEY" in _p57),
    ("57 the README: the new module, the parameters, the portal step, the roles, the API versions, the [to confirm] items",
     "| `agentservice.bicep` (unit 57, 21 Oct 2026) |" in _r57 and "`aiGatewayVisitorTokensPerMinute`" in _r57 and "`aiGatewayUrls`" in _r57
     and "2025-04-01-preview" in _r57 and "privatelink.azure-api.net" in _r57 and "[to confirm]" in _r57 and "<!-- unit 57 BEGIN -->" in _r57 and "<!-- unit 57 END -->" in _r57),
    ("57 nothing region-specific in the new module", not FRENCH.search(_s57) and not re.search(r"(?i)france|sweden|\bsdc\b", re.sub(r"//.*", "", _s57))),
]
for name, cond, *det in u57: check(name, cond, *det)
# END

# ---- BEGIN unit 69 (26 Oct 2026): the guide's voice - the visitor page reads Azure Speech on the Foundry resource with its own identity
_m69 = read(os.path.join(B, "main.bicep")); _r69 = mod("roles.bicep"); _c69 = mod("containerapps.bicep"); _f69 = mod("foundry.bicep")
_rj69 = json.loads(read(os.path.join(B, "roles.json"))); _rd69 = read(os.path.join(B, "README.md"))
_rv69 = _r69[_r69.index("resource raVisitorSpeech "):]; _rv69 = _rv69[:_rv69.index("\n}\n")]
_ca69 = _m69[_m69.index("module apps 'modules/containerapps.bicep'"):]; _ca69 = _ca69[:_ca69.index("\n}\n")]
_ac69 = _m69[_m69.index("module access 'modules/roles.bicep'"):]; _ac69 = _ac69[:_ac69.index("\n}\n")]
_all69 = "\n".join(read(os.path.join(dp, f)) for dp, _, fs in os.walk(B) for f in fs if f.endswith((".bicep", ".bicepparam", ".json")))
u69 = [
    ("69 the visitor identity reads Azure Speech on the Foundry resource: Cognitive Services Speech User (resolved by name, roles.json), scoped to the "
     "account, given only while the voice is on - and still no model role on the resource (the gateway's and the publishing sequence's only)",
     _rj69["roles"].get("cognitiveServicesSpeechUser") == {"name": "Cognitive Services Speech User"} and "= if (voiceOn) {" in _rv69
     and "scope: aif" in _rv69 and "principalId: principals.visitor" in _rv69 and "roleIds.cognitiveServicesSpeechUser" in _rv69
     and "param voiceOn bool = true" in _r69 and "principals.visitor" not in _r69.split("var modelGrants = [")[1].split("]")[0]
     and _r69.count("roleIds.cognitiveServicesSpeechUser") == 2),
    ("69 the switch and the voices: visitorVoice on|off (on by default), visitorVoices an object ({} = the twelve of the app's voices.json); the "
     "apps get them with the account's own address and id, the roles module the switch [77: rewritten on purpose - the apps get the voice "
     "as the region allows it (voiceUsed) with its fast transcription (voiceFastUsed), the roles module voiceUsed]",
     "@allowed([\n  'on'\n  'off'\n])\nparam visitorVoice string = 'on'" in _m69 and "param visitorVoices object = {}" in _m69
     and "voice: { state: voiceUsed, table: visitorVoices, endpoint: foundry.outputs.speechEndpoint, resourceId: foundry.outputs.id, fastTranscription: voiceFastUsed }" in _ca69
     and "voiceOn: voiceUsed == 'on'" in _ac69 and "output speechEndpoint string = 'https://${name}.cognitiveservices.azure.com'" in _f69
     and "output id string = aif.id" in _f69),
    ("69 the visitor container's settings: VOICE, SPEECH_ENDPOINT (the account's address - its private endpoint), SPEECH_RESOURCE_ID and VOICE_TABLE "
     "from the voice parameter; nothing else of the container changed; no key, no region and no language hard-coded",
     "{ name: 'VOICE', value: voice.state }" in _c69 and "{ name: 'SPEECH_ENDPOINT', value: voice.endpoint }" in _c69
     and "{ name: 'SPEECH_RESOURCE_ID', value: voice.resourceId }" in _c69 and "{ name: 'VOICE_TABLE', value: string(voice.table) }" in _c69
     and "param voice object = { state: 'off', table: {}, endpoint: '', resourceId: '', fastTranscription: 'on' }" in _c69   # [77: rewritten on purpose - fastTranscription]
     and not re.search(r"\b[a-z]{2}-[A-Z]{2}-\w+Neural\b", _all69) and not re.search(r"(?i)speech[-_]?key|Ocp-Apim-Subscription-Key", _all69)
     and not FRENCH.search(re.sub(r"//.*", "", _rv69 + _ca69))),
    ("69 the README: the voice's parameters and its role, in the roles section and the parameters",
     "<!-- unit 69 BEGIN -->" in _rd69 and "<!-- unit 69 END -->" in _rd69 and "`visitorVoice`" in _rd69 and "`visitorVoices`" in _rd69
     and "Cognitive Services Speech User" in _rd69),
]
for name, cond, *det in u69: check(name, cond, *det)
# END

# ---- BEGIN unit 77 (27 Oct 2026): the voice where the region allows it (regions.json: speech, fastTranscription), and its alert
_m77 = read(os.path.join(B, "main.bicep")); _c77 = mod("containerapps.bicep"); _a77 = mod("alerts.bicep"); _rd77 = read(os.path.join(B, "README.md"))
_al77 = _m77[_m77.index("module alerts 'modules/alerts.bicep'"):]; _al77 = _al77[:_al77.index("\n}\n")]
_vd77 = _a77[_a77.index("resource voiceDegraded "):]; _vd77 = _vd77[:_vd77.index("\n}\n")]
_SPEECH77 = {"francecentral": (True, True), "swedencentral": (True, True), "westeurope": (True, True), "northeurope": (True, True),
             "germanywestcentral": (True, True), "italynorth": (True, True), "spaincentral": (False, False), "polandcentral": (False, False),
             "uksouth": (True, True), "ukwest": (True, False), "eastus2": (True, True), "centralus": (True, False)}
def _voice77(**over):
    ev = deployment(**over)
    return ev.get("voiceUsed"), ev.get("voiceFastUsed")
u77 = [
    ("77 regions.json: the Speech regions table is a source (Learn, updated 26 Oct 2026, read 27 Oct 2026); every row says speech and "
     "fastTranscription (yes or no) and names it; fast transcription only where Speech serves the region; a row with either no says why",
     RSRC.get("speech", {}).get("url") == "https://learn.microsoft.com/en-us/azure/ai-services/speech-service/regions"
     and RSRC["speech"].get("updated") == "2026-10-26" and RSRC["speech"].get("read") == "2026-10-27"
     and all(isinstance(r.get("speech"), bool) and isinstance(r.get("fastTranscription"), bool) and "speech" in r["sources"] for r in RROWS.values())
     and all(r["speech"] or not r["fastTranscription"] for r in RROWS.values())
     and all(bool(r.get("speechWhy")) == (not (r["speech"] and r["fastTranscription"])) for r in RROWS.values())),
    ("77 regions.json as read on 27 Oct 2026: fast transcription in eight of the twelve regions; real-time only in UK West and Central US; "
     "Spain Central and Poland Central not Speech regions",
     {k: (r["speech"], r["fastTranscription"]) for k, r in RROWS.items()} == _SPEECH77),
    ("77 the voice per region, from the table (evaluated): on with fast transcription in the eight; on with the real-time recognition alone in "
     "UK West and Central US; off in Spain Central and Poland Central (no Speech role there either: roles get voiceUsed)",
     all(_voice77(location=k) == (("on" if sp else "off"), ("on" if ft else "off")) for k, (sp, ft) in _SPEECH77.items())),
    ("77 visitorVoiceFastTranscription overrides the table (empty by default); visitorVoice off stays off everywhere; a region not in the "
     "table keeps the code defaults (on, on)",
     "@allowed([\n  ''\n  'on'\n  'off'\n])\nparam visitorVoiceFastTranscription string = ''" in _m77
     and _voice77(location="ukwest", visitorVoiceFastTranscription="on") == ("on", "on")
     and _voice77(location="swedencentral", visitorVoiceFastTranscription="off") == ("on", "off")
     and _voice77(location="westeurope", visitorVoice="off") == ("off", "on")
     and _voice77(location="koreacentral", regionCode="krc", drLocation="japaneast", drRegionCode="jpe") == ("on", "on")),
    ("77 the visitor container gets VOICE_FAST_TRANSCRIPTION from the voice parameter (on when not given); the deployment says what it got "
     "(output visitorVoiceUsed)",
     "{ name: 'VOICE_FAST_TRANSCRIPTION', value: voice.?fastTranscription ?? 'on' }" in _c77
     and "output visitorVoiceUsed object = { state: voiceUsed, fastTranscription: voiceFastUsed }" in _m77),
    ("77 the voice alert: added while the voice is on, from the voice step lines in the visitor app log (ContainerAppConsoleLogs, its type "
     "VoiceQuestion); failures (outcome error) and fallbacks (stt short_*, not short_off) over the questions asked, above voiceAlertPercent "
     "(10, [architect]) with at least voiceAlertMinQuestions (10) in an hour, checked every 15 minutes, to the on-call group",
     "resource voiceDegraded 'Microsoft.Insights/scheduledQueryRules@" in _a77 and "= if (voiceAlert) {" in _vd77
     and "ContainerAppConsoleLogs | where ContainerAppName == \\'${visitorAppName}\\'" in _vd77 and "VoiceQuestion" in _vd77
     and "countif(outcome == \\'error\\')" in _vd77 and "countif(stt startswith \\'short_\\' and stt != \\'short_off\\')" in _vd77
     and "where asked >= ${voiceAlertMinQuestions} and (failed + fellBack) * 100.0 / asked > ${voiceAlertPercent}" in _vd77
     and "param voiceAlertPercent int = 10" in _a77 and "param voiceAlertMinQuestions int = 10" in _a77 and "param voiceAlert bool = false" in _a77
     and "windowSize: 'PT1H'" in _vd77 and "evaluationFrequency: 'PT15M'" in _vd77 and "actionGroups: [actionGroupId]" in _vd77
     and "voiceAlert: voiceUsed == 'on'" in _al77 and "visitorAppName: names.caVisitor" in _al77),
    ("77 the README says it (the table's two columns, the parameter, the alert); nothing region-specific in the new template lines",
     "<!-- unit 77 BEGIN -->" in _rd77 and "<!-- unit 77 END -->" in _rd77 and "`visitorVoiceFastTranscription`" in _rd77 and "`alert-voice-degraded`" in _rd77
     and not FRENCH.search(_vd77) and not FRENCH.search(_m77[_m77.index("// ---- unit 77 (27 Oct 2026)"):_m77.index("// ---- unit 77 END")])),
]
for name, cond, *det in u77: check(name, cond, *det)
# END

for x in fails: print("FAIL:", x)
print(f"{ok} checks, {len(fails)} failure(s)")
sys.exit(1 if fails else 0)
