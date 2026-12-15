# price-check.ps1 - unit 30 (Mon 19 Oct 2026). Cost model v2: the production templates (infra/bicep) priced from Azure's own
# v1.1.0:
#   - asks for api-version=2023-01-01-preview: without it the price list returns only "primary" meters, and France Central's
#     AI Search, Key Vault, Container Registry and Content Safety meters are listed there as non-primary (the run found nothing);
#   - tighter descriptions (one meter each) and Azure's own names: gpt-5.4 meters are "5.4 mini Inp Dz", "5.4 opt Dz"; Private Link
# is priced under "Global"; Front Door's Europe is "Zone 6"; Cosmos DB backup is "Cont 30D Bckp"; Defender plans by SKU;
# tiered meters: every tier is used; a EUR 0 row is never the price (a paid row at the same tier wins, a meter with only EUR 0
# rows is set aside); the plan's free grant is applied once - only when the price list's own tiers do not already hold it;
# several matching meters at one price are one price (Front Door lists its base fee per zone); otherwise the plan's
#     preferences decide (meter name, then location, then the region's primary listing), and nothing is guessed;
#   - a line that finds nothing searches more widely: the service under "Global", then in every region, then by product name,
# then by the plan's keyword;
#     every miss prints the five nearest meters, with location and price;
#   - -Save <file> writes every price-list page read (gzipped JSON) in the shape -Recorded reads.
# + unit 34 (v1.0.2, 19 Oct 2026): -ParamFile; a Cosmos DB read copy in prod.bicepparam counts the Cosmos DB line twice.
# v1.0.1: the table of lines is now $Rows (it had a one-letter name that PowerShell, which
# ignores case, shared with the loop variable $r: the dev box stopped with "Cannot index into a null array"). Nothing else changed.
# list prices in euros, read today from the public Azure Retail Prices API (https://prices.azure.com/api/retail/prices).
# Read-only: no sign-in, no Azure module, nothing in Azure changes. It writes docs\cost-model-v2.md and, when asked, the saved list.
#   powershell -ExecutionPolicy Bypass -File price-check.ps1                 laptop with internet, in REPO\infra: prints the lines and
#                                                                            the totals, writes ..\docs\cost-model-v2.md
#   powershell -ExecutionPolicy Bypass -File price-check.ps1 -NoWrite        prints only
#   -Save <file.json.gz>    also writes every price-list page it read (gzipped JSON, the shape -Recorded reads); a bare
# file name goes to REPO\data\raw, which git ignores
#   -Recorded <file>        reads a recorded or saved price list instead of the internet (plain or gzipped JSON; no network)
#   -AsOf yyyy-MM-dd        the date the V labels carry (default today)      -OutFile <path>   write somewhere else
#   -ResultFile <path>      also writes the result as JSON (the test reads it)
#   -ParamFile <path>       the production values file (default bicep\prod.bicepparam beside this script). Unit 34: when it sets
#                           cosmosReadCopy = true, the Cosmos DB line counts twice (a read copy in a second region).
# How a price is taken - never guessed:
# each cost line below is one or more meters, described by service, region, product, SKU, meter name (regular expressions)
# and unit; a meter's rows are its tiers;
#   - a price is used only when the description leaves exactly one price (one meter, or several listings at the same price), in a
#     compatible unit, and its first paid price is within 0.35x - 1.8x of the line's reference price (refUsd, from
#     model-prices.md); anything else is "not found", with the reason and the five nearest meters in the price list printed;
#   - a line with no meter found keeps cost-model.md's figure (USD), converted at Azure's own rate of the day, labelled E;
#     a line with some meters found prices the rest at their reference price, labelled V/E;
# tiers and free grants are taken from the price list itself (a EUR 0 first tier); "free" below applies only when the
# price list shows none.
# The quantities (q = low, expected, high, in the line's unit: hour, gb, second, count or month) and their sources are the
# table that follows. Change a quantity there, run it again.
param([string]$Recorded = '', [string]$OutFile = '', [string]$AsOf = '', [switch]$NoWrite, [string]$ResultFile = '', [string]$Save = '', [string]$ParamFile = '')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'     # Windows PowerShell 5.1 slows every download to draw a progress bar

# ======================================================================================================== THE PLAN (quantities and sources)
$PlanJson = @'
{
 "version": "cost model v2 plan; meters matched to Azure's own names",
 "hoursPerMonth": 730,
 "questionsPerMonth": 150000,
 "answeredQuestions": [75000, 90000, 112500],
 "recordsPerMonth": 1667,
 "backlogObjects": 552000,
 "costModelUsdExpected": 3374,
 "lines": [
  {"id": "search", "set": "prod", "area": "Platform", "line": "AI Search - PUBLIC + RESEARCH", "sku": "Standard S1, 2 replicas each = 4 search units", "kind": "meter", "fallbackUsd": [981.12, 981.12, 981.12], "parts": [
    {"id": "search.s1", "what": "S1 search unit-hours", "services": ["Azure Cognitive Search"], "region": "francecentral", "products": ["Azure AI Search"], "skuRx": "^Standard S1$", "meterRx": "^Standard S1 Unit$", "dim": "hour", "q": [2920, 2920, 2920], "free": 0, "refUsd": 0.336, "src": "prod.bicepparam search: 2 services x 2 replicas x 730 h"}
  ]},
  {"id": "apim", "set": "prod", "area": "Platform", "line": "API Management", "sku": "Standard v2, 1 unit", "kind": "meter", "fallbackUsd": [700, 700, 700], "parts": [
    {"id": "apim.stdv2", "what": "Standard v2 unit-hours", "services": ["API Management"], "region": "francecentral", "skuRx": "^Standard v2$", "meterRx": "^Standard v2 Unit$", "dim": "hour", "q": [730, 730, 730], "free": 0, "refUsd": 0.9589, "src": "apim.bicep: StandardV2, capacity 1"}
  ]},
  {"id": "afd", "set": "prod", "area": "Platform", "line": "Front Door", "sku": "Premium (WAF managed rules, bot rules, private link)", "kind": "meter", "fallbackUsd": [340, 344, 350], "parts": [
    {"id": "afd.base", "what": "Premium base fee", "services": ["Azure Front Door Service", "Azure Front Door"], "region": "*", "regionRx": ".*", "skuRx": "^Premium$", "meterRx": "^Premium Base Fees?$", "preferLocation": ["\\bZone 6\\b", "Europe", "^Global$"], "dim": "hour", "q": [730, 730, 730], "free": 0, "refUsd": 0.452, "src": "frontdoor.bicep: Premium_AzureFrontDoor, one profile"},
    {"id": "afd.req", "what": "requests (Europe, Zone 6)", "services": ["Azure Front Door Service", "Azure Front Door"], "region": "*", "regionRx": ".*", "skuRx": "^Premium$", "meterRx": "^Premium Requests$", "preferLocation": ["\\bZone 6\\b", "Europe", "\\bEU\\b"], "dim": "count", "q": [1200000, 1500000, 2000000], "free": 0, "refUsd": 9e-07, "src": "model-prices.md section 3: 10 requests a visitor question x 150,000 questions"},
    {"id": "afd.out", "what": "edge to visitor, GB (Europe, Zone 6)", "services": ["Azure Front Door Service", "Azure Front Door"], "region": "*", "regionRx": ".*", "skuRx": "^Premium$", "meterRx": "^Premium Data Transfer Out$", "excludeRx": "Origin", "preferLocation": ["\\bZone 6\\b", "Europe", "\\bEU\\b"], "dim": "gb", "q": [120, 150, 200], "free": 0, "refUsd": 0.083, "src": "model-prices.md section 3: 1 MB a visitor question"}
  ]},
  {"id": "aca", "set": "prod", "area": "Platform", "line": "Container Apps", "sku": "consumption: visitor min 2 x (0.5 vCPU, 1 GiB), Workbench 1 x (0.5, 1), agent host 1 x (1, 2)", "kind": "meter", "fallbackUsd": [116, 130, 160], "parts": [
    {"id": "aca.cpu.active", "what": "vCPU-seconds active", "services": ["Azure Container Apps"], "region": "francecentral", "meterRx": "vCPU Active", "excludeRx": "Dedicated|GPU|Session|Workload|Premium|Flex|Hybrid", "dim": "second", "q": [1314000, 1971000, 3285000], "free": 180000, "refUsd": 2.4e-05, "src": "prod.bicepparam scale: 2.5 vCPU always on x 2,628,000 s x 20 / 30 / 50 % active; free 180,000 vCPU-s"},
    {"id": "aca.cpu.idle", "what": "vCPU-seconds idle", "services": ["Azure Container Apps"], "region": "francecentral", "meterRx": "vCPU Idle", "excludeRx": "Dedicated|GPU|Session|Workload|Premium|Flex|Hybrid", "dim": "second", "q": [5256000, 4599000, 3285000], "free": 0, "refUsd": 3e-06, "src": "the rest of the month, idle"},
    {"id": "aca.mem.active", "what": "GiB-seconds active", "services": ["Azure Container Apps"], "region": "francecentral", "meterRx": "Memory Active", "excludeRx": "Dedicated|GPU|Session|Workload|Premium|Flex|Hybrid", "dim": "second", "q": [2628000, 3942000, 6570000], "free": 360000, "refUsd": 3e-06, "src": "5 GiB always on x 2,628,000 s x 20 / 30 / 50 %; free 360,000 GiB-s"},
    {"id": "aca.mem.idle", "what": "GiB-seconds idle", "services": ["Azure Container Apps"], "region": "francecentral", "meterRx": "Memory Idle", "excludeRx": "Dedicated|GPU|Session|Workload|Premium|Flex|Hybrid", "dim": "second", "q": [10512000, 9198000, 6570000], "free": 0, "refUsd": 3e-06, "src": "the rest of the month, idle"},
    {"id": "aca.req", "what": "requests", "services": ["Azure Container Apps"], "region": "francecentral", "meterRx": "Request", "excludeRx": "Dedicated|GPU|Session|Workload|Premium|Flex|Hybrid", "dim": "count", "q": [1800000, 2000000, 3000000], "free": 2000000, "refUsd": 4e-07, "src": "visitor page and Workbench; free 2 M a month"}
  ]},
  {"id": "func", "set": "prod", "area": "Platform", "line": "Functions", "sku": "Flex Consumption (publishing sequence)", "kind": "meter", "fallbackUsd": [0, 0, 5], "parts": [
    {"id": "func.gbs", "what": "GB-seconds on demand", "services": ["Functions"], "region": "francecentral", "productRx": "Flex", "meterRx": "Execution Time", "excludeRx": "Always Ready|Baseline", "dim": "second", "q": [50000, 90000, 150000], "free": 100000, "refUsd": 2.6e-05, "src": "timer every 30 s + one run per object; free 100,000 GB-s"},
    {"id": "func.exec", "what": "executions on demand", "services": ["Functions"], "region": "francecentral", "productRx": "Flex", "meterRx": "Executions", "excludeRx": "Always Ready|Baseline|Time", "dim": "count", "q": [150000, 250000, 500000], "free": 250000, "refUsd": 4e-07, "src": "86,400 timer runs + activities; free 250,000"}
  ]},
  {"id": "cosmos", "set": "prod", "area": "Platform", "line": "Cosmos DB (event store)", "sku": "NoSQL, autoscale max 4,000 RU/s, zone-redundant, continuous backup 30 days, 20 GB", "kind": "meter", "fallbackUsd": [52.8, 118.5, 228], "parts": [
    {"id": "cosmos.ru", "what": "100 RU/s-hours (autoscale, x 1.25 for zones)", "services": ["Azure Cosmos DB"], "region": "francecentral", "allRx": "(?=.*autoscale)(?=.*\\b100 RU)", "excludeRx": "Multi|Serverless|Analytical|Reserved|Dedicated|Burst|vCore|Free|Write|Zone|\\bAZ\\b|Mongo|Cassandra|Gremlin|Table|Postgre|Garnet", "hint": "Azure Cosmos DB autoscale RUs 100 RU/s", "dim": "hour", "q": [3650, 9125, 18250], "free": 0, "refUsd": 0.012, "src": "cosmos.bicep: billed 400 / 1,000 / 2,000 RU/s on average (10-100 % of 4,000) / 100 x 730 h x 1.25"},
    {"id": "cosmos.gb", "what": "GB stored", "services": ["Azure Cosmos DB"], "region": "francecentral", "skuRx": "^RUs$", "meterRx": "^Data Stored$", "dim": "gb", "q": [20, 20, 20], "free": 0, "refUsd": 0.25, "src": "model-prices.md section 3: 20 GB"},
    {"id": "cosmos.backup", "what": "GB under continuous backup (30 days)", "services": ["Azure Cosmos DB"], "region": "francecentral", "productRx": "PITR|Backup", "meterRx": "Continuous Backup", "allRx": "\\b30 ?D", "excludeRx": "\\b7 ?D", "dim": "gb", "q": [20, 20, 20], "free": 0, "refUsd": 0.2, "src": "cosmos.bicep: Continuous30Days, 20 GB"}
  ]},
  {"id": "redis", "set": "prod", "area": "Platform", "line": "Managed Redis (answer cache)", "sku": "Balanced B1, high availability (two nodes)", "kind": "meter", "fallbackUsd": [51.1, 51.1, 105.12], "parts": [
    {"id": "redis.b1", "what": "B1 node-hours (2 nodes)", "services": ["Redis Cache", "Azure Managed Redis"], "region": "francecentral", "productRx": "Managed Redis", "meterRx": "\\bB1\\b", "excludeRx": "Geo|Non[- ]?HA|Flash|Memory Optimized|Compute Optimized|Enterprise", "dim": "hour", "q": [1460, 1460, 1460], "free": 0, "refUsd": 0.035, "src": "redis.bicep: Balanced_B1, high availability = 2 nodes x 730 h"}
  ]},
  {"id": "acr", "set": "prod", "area": "Platform", "line": "Container Registry", "sku": "Premium (private endpoint, zone redundancy)", "kind": "meter", "fallbackUsd": [50, 50, 50], "parts": [
    {"id": "acr.premium", "what": "Premium registry", "services": ["Container Registry"], "region": "francecentral", "products": ["Container Registry"], "skuRx": "^Premium$", "meterRx": "Registry Unit", "excludeRx": "Geo|Replication|Storage|Task|Build|Data", "dim": "hour", "q": [730, 730, 730], "free": 0, "refUsd": 0.0694, "src": "registry.bicep: Premium"}
  ]},
  {"id": "storage", "set": "prod", "area": "Platform", "line": "Storage (photographs GZRS, Functions ZRS, recovery copy ZRS cool in Sweden Central)", "sku": "3 accounts", "kind": "meter", "fallbackUsd": [5, 8, 15], "parts": [
    {"id": "st.images", "what": "photographs, GB (Hot GZRS)", "services": ["Storage"], "region": "francecentral", "productRx": "General Block Blob v2", "skuRx": "^Hot GZRS$", "meterRx": "Data Stored$", "excludeRx": "Index|Hierarchical|Premium|Archive", "dim": "gb", "q": [25, 50, 100], "free": 0, "refUsd": 0.045, "src": "assumption: 20,000 records a year x about 2.5 MB (original + thumbnail)"},
    {"id": "st.func", "what": "Functions storage, GB (Hot ZRS)", "services": ["Storage"], "region": "francecentral", "productRx": "General Block Blob v2", "skuRx": "^Hot ZRS$", "meterRx": "Data Stored$", "excludeRx": "Index|Hierarchical|Premium|Archive", "dim": "gb", "q": [1, 1, 2], "free": 0, "refUsd": 0.023, "src": "the Functions app's state"},
    {"id": "st.recovery", "what": "recovery copy, GB (Cool ZRS, Sweden Central)", "services": ["Storage"], "region": "swedencentral", "productRx": "General Block Blob v2", "skuRx": "^Cool ZRS$", "meterRx": "Data Stored$", "excludeRx": "Index|Hierarchical|Premium|Archive", "dim": "gb", "q": [20, 100, 600], "free": 0, "refUsd": 0.0125, "src": "the nightly export of a 20 GB store; soft delete keeps 30 days of overwritten copies at most"}
  ]},
  {"id": "kv", "set": "prod", "area": "Platform", "line": "Key Vault", "sku": "Standard, RBAC", "kind": "meter", "fallbackUsd": [1, 1, 2], "parts": [
    {"id": "kv.ops", "what": "operations", "services": ["Key Vault"], "region": "francecentral", "products": ["Key Vault"], "skuRx": "^Standard$", "meterRx": "^Operations$", "excludeRx": "Advanced|HSM|Certificate|Renewal|Protected|Managed", "dim": "count", "q": [100000, 300000, 1000000], "free": 0, "refUsd": 3e-06, "src": "managed identities read secrets at start and on rotation"}
  ]},
  {"id": "pe", "set": "prod", "area": "Platform", "line": "Private endpoints", "sku": "14 in the templates", "kind": "meter", "fallbackUsd": [102, 105, 112], "parts": [
    {"id": "pe.hours", "what": "endpoint-hours (14)", "services": ["Virtual Network"], "region": "Global", "products": ["Virtual Network Private Link"], "productRx": "Private Link", "meterRx": "Private Endpoint$", "excludeRx": "Processed|Data", "dim": "hour", "q": [10220, 10220, 10220], "free": 0, "refUsd": 0.01, "src": "pe.bicep: 14 endpoints x 730 h"},
    {"id": "pe.in", "what": "GB processed in", "services": ["Virtual Network"], "region": "Global", "products": ["Virtual Network Private Link"], "productRx": "Private Link", "meterRx": "Ingress", "dim": "gb", "q": [50, 150, 500], "free": 0, "refUsd": 0.01, "src": "assumption: app traffic to the data services"},
    {"id": "pe.out", "what": "GB processed out", "services": ["Virtual Network"], "region": "Global", "products": ["Virtual Network Private Link"], "productRx": "Private Link", "meterRx": "Egress", "dim": "gb", "q": [50, 150, 500], "free": 0, "refUsd": 0.01, "src": "assumption: app traffic to the data services"}
  ]},
  {"id": "logs", "set": "prod", "area": "Operations", "line": "Log Analytics + Application Insights", "sku": "workspace-based, 30-day retention", "kind": "meter", "fallbackUsd": [23, 46, 92], "parts": [
    {"id": "logs.gb", "what": "GB ingested", "services": ["Log Analytics"], "region": "francecentral", "meterRx": "Data Ingestion", "excludeRx": "Basic|Auxiliary|Commitment|Retention|Search|Restore|Export|Archive|Dedicated", "prefer": ["^Analytics Logs Data Ingestion$"], "dim": "gb", "q": [10, 20, 40], "free": 5, "refUsd": 2.3, "src": "model-prices.md section 3: 20 GB a month; 5 GB free per billing account"}
  ]},
  {"id": "monitor", "set": "prod", "area": "Operations", "line": "Availability tests + alert rules", "sku": "2 standard tests x 3 EU locations every 5 min; 7 metric + 4 log alert rules", "kind": "meter", "fallbackUsd": [40, 73, 80], "parts": [
    {"id": "mon.tests", "what": "standard test executions", "services": ["Application Insights", "Azure Monitor"], "region": "francecentral", "products": ["Application Insights"], "allRx": "(?=.*Standard)(?=.*Test)", "excludeRx": "Classic|Multi|Ping|Retention|Data|Basic", "keyword": "contains(meterName,'Web Test')", "hint": "Application Insights Standard Web Test Execution", "dim": "count", "q": [52560, 52560, 52560], "free": 0, "refUsd": 0.0006, "src": "alerts.bicep: 2 tests x 3 locations x 8,760 runs (every 300 s)"},
    {"id": "mon.metric", "what": "metric alert rules (one time series each)", "services": ["Azure Monitor"], "region": "francecentral", "products": ["Azure Monitor"], "allRx": "(?=.*Alert)(?=.*Metric)", "excludeRx": "Dynamic|Health|Log|Notification|SMS|Email|Voice|Webhook|Push|ITSM", "keyword": "contains(meterName,'Alert')", "hint": "Azure Monitor Alerts Metrics Monitored", "dim": "month", "q": [7, 7, 7], "free": 0, "refUsd": 0.1, "src": "alerts.bicep: 2 availability + 3 x 5xx + host stopped + host restarts"},
    {"id": "mon.log", "what": "log alert rules every 5 minutes", "services": ["Azure Monitor"], "region": "francecentral", "products": ["Azure Monitor"], "allRx": "(?=.*Alert)(?=.*Log)(?=.*\\b5[- ]?Min)", "excludeRx": "Dynamic|Health|Metric|Notification", "keyword": "contains(meterName,'Alert')", "hint": "Azure Monitor Alerts Log Monitored at 5 Minute Frequency", "dim": "month", "q": [4, 4, 4], "free": 0, "refUsd": 1.5, "src": "alerts.bicep: 2 x p95 + publishing stalled + publishing failed"}
  ]},
  {"id": "defender", "set": "prod", "area": "Operations", "line": "Defender for Cloud", "sku": "Storage (3 accounts), Key Vault, Cosmos DB, AI services, Resource Manager; Containers: nothing billable (no AKS)", "kind": "meter", "fallbackUsd": [50, 75, 120], "parts": [
    {"id": "def.storage", "what": "storage accounts", "services": ["Microsoft Defender for Cloud", "Advanced Threat Protection", "Security Center"], "region": "*", "regionRx": "^(francecentral|global)?$", "allRx": "Storage", "meterRx": "Storage Account", "excludeRx": "Trial|Malware|Scan|Transaction|Classic|Overage|Sensitive", "hint": "Storage Storage Account Defender Workload Unit", "dim": "month", "q": [3, 3, 3], "free": 0, "refUsd": 10, "src": "storage.bicep: 3 accounts (DefenderForStorageV2)"},
    {"id": "def.kv", "what": "key vaults", "services": ["Microsoft Defender for Cloud", "Advanced Threat Protection", "Security Center"], "region": "*", "regionRx": "^(francecentral|global)?$", "allRx": "Key Vault", "meterRx": "Node|Vault", "excludeRx": "Trial|Transaction", "hint": "Key Vault Node Defender Workload Unit", "dim": "month", "q": [1, 1, 1], "free": 0, "refUsd": 0.25, "src": "keyvault.bicep: 1 vault (PerKeyVault)"},
    {"id": "def.cosmos", "what": "100 RU/s-hours protected", "services": ["Microsoft Defender for Cloud", "Advanced Threat Protection", "Security Center"], "region": "*", "regionRx": "^(francecentral|global)?$", "productRx": "Cosmos", "meterRx": "100 RU", "excludeRx": "Trial", "hint": "Microsoft Defender for Azure Cosmos DB Standard 100 RU/s", "dim": "hour", "q": [2920, 7300, 14600], "free": 0, "refUsd": 0.0012, "src": "the billed throughput / 100 x 730 h"},
    {"id": "def.ai", "what": "model tokens protected", "services": ["Microsoft Defender for Cloud", "Advanced Threat Protection", "Security Center"], "region": "*", "regionRx": "^(francecentral|global)?$", "productRx": "\\bAI\\b", "meterRx": "Token", "excludeRx": "Trial|Workload", "hint": "Microsoft Defender for AI Services Standard Tokens", "dim": "count", "q": [283000000, 342000000, 432000000], "free": 0, "refUsd": 8e-07, "src": "every model token of the usage lines: Echo, translation, Cachet, Folio (about 10 M), embeddings"},
    {"id": "def.arm", "what": "subscription (Resource Manager)", "services": ["Microsoft Defender for Cloud", "Advanced Threat Protection", "Security Center"], "region": "*", "regionRx": "^(francecentral|global)?$", "allRx": "Resource Manager|\\bARM\\b", "excludeRx": "Trial|API|Call|Overage", "keyword": "contains(meterName,'Resource Manager')", "hint": "Microsoft Defender for Resource Manager Subscription", "dim": "month", "q": [1, 1, 1], "free": 0, "refUsd": 5, "src": "one subscription (PerSubscription)"}
  ]},
  {"id": "echo", "set": "prod", "area": "Usage", "line": "Echo - the guide (gpt-5.4-mini, Data Zone, after the cache)", "sku": "150,000 questions a month; cache hit 50 / 40 / 25 %", "kind": "meter", "fallbackUsd": [335, 402, 503], "parts": [
    {"id": "echo.in", "what": "input tokens (3,000 an answer)", "services": ["Foundry Models"], "region": "francecentral", "excludeRx": "\\b(cd|cchd|cached|cache|batch|bt|gl|glbl|global|regnl|rgnl|regional|ft|fine|grdr|grader|training|hosting|ptu|provisioned|pri|priority|flex|aud|audio|img|image|rt|realtime)\\b", "wide": "contains(meterName,'5.4')", "meterRx": "^(gpt[- ]?)?5\\.4[- ]mini\\b", "allRx": "(?=.*\\b(inp|inpt|input)\\b)(?=.*\\b(dz|dzone|datazone|data ?zone)\\b)", "hint": "5.4 mini Inp Dz 1M Tokens", "dim": "count", "q": [225000000, 270000000, 337500000], "free": 0, "refUsd": 8.3e-07, "src": "model-prices.md section 3: 75,000 / 90,000 / 112,500 answers x 3,000 tokens"},
    {"id": "echo.out", "what": "output tokens (400 an answer)", "services": ["Foundry Models"], "region": "francecentral", "excludeRx": "\\b(cd|cchd|cached|cache|batch|bt|gl|glbl|global|regnl|rgnl|regional|ft|fine|grdr|grader|training|hosting|ptu|provisioned|pri|priority|flex|aud|audio|img|image|rt|realtime)\\b", "wide": "contains(meterName,'5.4')", "meterRx": "^(gpt[- ]?)?5\\.4[- ]mini\\b", "allRx": "(?=.*\\b(opt|outp|outpt|output)\\b)(?=.*\\b(dz|dzone|datazone|data ?zone)\\b)", "hint": "5.4 mini opt Dz 1M Tokens", "dim": "count", "q": [30000000, 36000000, 45000000], "free": 0, "refUsd": 4.95e-06, "src": "x 400 tokens"}
  ]},
  {"id": "translate", "set": "prod", "area": "Usage", "line": "Translation by the guide's own model (gpt-5.4, Data Zone)", "sku": "non-French questions after the cache: 45,000 / 54,000 / 67,500", "kind": "meter", "fallbackUsd": [130, 156, 195], "parts": [
    {"id": "tr.in", "what": "input tokens (150 a question)", "services": ["Foundry Models"], "region": "francecentral", "excludeRx": "\\b(cd|cchd|cached|cache|batch|bt|gl|glbl|global|regnl|rgnl|regional|ft|fine|grdr|grader|training|hosting|ptu|provisioned|pri|priority|flex|aud|audio|img|image|rt|realtime)\\b", "wide": "contains(meterName,'5.4')", "meterRx": "^(gpt[- ]?)?5\\.4 (inp|inpt|input)\\b", "allRx": "(?=.*\\b(dz|dzone|datazone|data ?zone)\\b)", "hint": "5.4 inp Dz 1M Tokens", "dim": "count", "q": [6750000, 8100000, 10125000], "free": 0, "refUsd": 2.75e-06, "src": "model-prices.md section 3 note: 150 tokens in and 150 out a question"},
    {"id": "tr.out", "what": "output tokens (150 a question)", "services": ["Foundry Models"], "region": "francecentral", "excludeRx": "\\b(cd|cchd|cached|cache|batch|bt|gl|glbl|global|regnl|rgnl|regional|ft|fine|grdr|grader|training|hosting|ptu|provisioned|pri|priority|flex|aud|audio|img|image|rt|realtime)\\b", "wide": "contains(meterName,'5.4')", "meterRx": "^(gpt[- ]?)?5\\.4 (opt|outp|outpt|output)\\b", "allRx": "(?=.*\\b(dz|dzone|datazone|data ?zone)\\b)", "hint": "5.4 opt Dz 1M Tokens", "dim": "count", "q": [6750000, 8100000, 10125000], "free": 0, "refUsd": 1.65e-05, "src": "the same"}
  ]},
  {"id": "folio", "set": "prod", "area": "Usage", "line": "Folio + Loupe (gpt-5.4)", "sku": "1,667 records a month (re-runs: x 0.8 / 1 / 1.5)", "kind": "measured", "usdPerUnit": 0.0335, "q": [1333.6, 1667, 2500.5], "unit": "records", "src": "measured: M2 run 4, 19 Oct 2026, Folio v0.8.2, photographs on ($0.0335 a record at model-prices.md's prices); volume: 20,000 records a year"},
  {"id": "cachet", "set": "prod", "area": "Usage", "line": "Cachet (gpt-5.4-mini) + embeddings", "sku": "one rights run a record; embeddings of records and questions", "kind": "meter", "fallbackUsd": [4, 6, 8], "parts": [
    {"id": "cachet.in", "what": "input tokens (2,000 a run)", "services": ["Foundry Models"], "region": "francecentral", "excludeRx": "\\b(cd|cchd|cached|cache|batch|bt|gl|glbl|global|regnl|rgnl|regional|ft|fine|grdr|grader|training|hosting|ptu|provisioned|pri|priority|flex|aud|audio|img|image|rt|realtime)\\b", "wide": "contains(meterName,'5.4')", "meterRx": "^(gpt[- ]?)?5\\.4[- ]mini\\b", "allRx": "(?=.*\\b(inp|inpt|input)\\b)(?=.*\\b(dz|dzone|datazone|data ?zone)\\b)", "hint": "5.4 mini Inp Dz 1M Tokens", "dim": "count", "q": [2000000, 3334000, 5000000], "free": 0, "refUsd": 8.3e-07, "src": "1,000 / 1,667 / 2,500 runs x 2,000 tokens (reproduces model-prices.md's $5)"},
    {"id": "cachet.out", "what": "output tokens (300 a run)", "services": ["Foundry Models"], "region": "francecentral", "excludeRx": "\\b(cd|cchd|cached|cache|batch|bt|gl|glbl|global|regnl|rgnl|regional|ft|fine|grdr|grader|training|hosting|ptu|provisioned|pri|priority|flex|aud|audio|img|image|rt|realtime)\\b", "wide": "contains(meterName,'5.4')", "meterRx": "^(gpt[- ]?)?5\\.4[- ]mini\\b", "allRx": "(?=.*\\b(opt|outp|outpt|output)\\b)(?=.*\\b(dz|dzone|datazone|data ?zone)\\b)", "hint": "5.4 mini opt Dz 1M Tokens", "dim": "count", "q": [300000, 500100, 750000], "free": 0, "refUsd": 4.95e-06, "src": "x 300 tokens"},
    {"id": "embed", "what": "embedding tokens (Data Zone)", "services": ["Foundry Models"], "region": "francecentral", "meterRx": "text-embedding-3-large", "excludeRx": "\\b(glbl|global|gl|grader|grdr|batch|bt|ft|fine|training)\\b", "prefer": ["\\b(dz|dzone|datazone|data ?zone)\\b"], "wide": "contains(meterName,'embedding-3-large')", "hint": "text-embedding-3-large DZ Tokens", "dim": "count", "q": [4000000, 6200000, 9000000], "free": 0, "refUsd": 1.43e-07, "src": "150,000 questions x 30 tokens + 1,667 records x 1,000 tokens"}
  ]},
  {"id": "safety", "set": "prod", "area": "Usage", "line": "Content Safety", "sku": "Prompt Shields on every question + the intake check (text, photograph, note) on every new record", "kind": "meter", "fallbackUsd": [58, 60, 66], "parts": [
    {"id": "cs.text", "what": "text records", "services": ["Cognitive Services", "Foundry Tools"], "region": "francecentral", "products": ["Content Safety", "Azure AI Content Safety"], "productRx": "Content Safety", "meterRx": "Text", "excludeRx": "Free|Custom|Image|Commitment|\\bCT\\b|Overage|Conn|Groundedness|Protected", "hint": "Content Safety Standard Text Records", "dim": "count", "q": [155000, 155000, 155000], "free": 0, "refUsd": 0.00038, "src": "150,000 questions + 1,667 records x 3 (text, archive note shield)"},
    {"id": "cs.image", "what": "images", "services": ["Cognitive Services", "Foundry Tools"], "region": "francecentral", "products": ["Content Safety", "Azure AI Content Safety"], "productRx": "Content Safety", "meterRx": "Image", "excludeRx": "Free|Custom|Text|Commitment|\\bCT\\b|Overage|Conn", "hint": "Content Safety Standard Images", "dim": "count", "q": [1667, 1667, 1667], "free": 0, "refUsd": 0.00075, "src": "one photograph a new record"}
  ]},
  {"id": "demo.search", "set": "demo", "area": "Demo", "line": "AI Search - 2 x Basic", "sku": "srch-museum-public-frc, srch-museum-researcher-frc", "kind": "meter", "fallbackUsd": [147, 147, 147], "parts": [
    {"id": "demo.search.basic", "what": "Basic search unit-hours", "services": ["Azure Cognitive Search"], "region": "francecentral", "products": ["Azure AI Search"], "skuRx": "^Basic$", "meterRx": "^Basic Unit$", "dim": "hour", "q": [1460, 1460, 1460], "free": 0, "refUsd": 0.101, "src": "environment.md: 2 services, 1 replica each"}
  ]},
  {"id": "demo.apim", "set": "demo", "area": "Demo", "line": "API Management Basic v2", "sku": "apim2-museum-demo-frc", "kind": "meter", "fallbackUsd": [150, 150, 150], "parts": [
    {"id": "demo.apim.basicv2", "what": "Basic v2 unit-hours", "services": ["API Management"], "region": "francecentral", "skuRx": "^Basic v2$", "meterRx": "^Basic v2 Unit$", "dim": "hour", "q": [730, 730, 730], "free": 0, "refUsd": 0.2055, "src": "environment.md: Basic v2, 1 unit"}
  ]},
  {"id": "demo.afd", "set": "demo", "area": "Demo", "line": "Front Door Standard", "sku": "afd-museum-demo-frc (base fee; traffic is cents at demo scale)", "kind": "meter", "fallbackUsd": [35, 35, 36], "parts": [
    {"id": "demo.afd.base", "what": "Standard base fee", "services": ["Azure Front Door Service", "Azure Front Door"], "region": "*", "regionRx": ".*", "skuRx": "^Standard$", "meterRx": "^Standard Base Fees?$", "preferLocation": ["\\bZone 6\\b", "Europe", "^Global$"], "dim": "hour", "q": [730, 730, 730], "free": 0, "refUsd": 0.0479, "src": "environment.md: Standard, one profile"}
  ]},
  {"id": "demo.redis", "set": "demo", "area": "Demo", "line": "Managed Redis B0", "sku": "amr-museum-demo-frc (one node)", "kind": "meter", "fallbackUsd": [13, 13, 13], "parts": [
    {"id": "demo.redis.b0", "what": "B0 node-hours", "services": ["Redis Cache", "Azure Managed Redis"], "region": "francecentral", "productRx": "Managed Redis", "meterRx": "\\bB0\\b", "excludeRx": "Geo|Non[- ]?HA|Flash|Memory Optimized|Compute Optimized|Enterprise", "dim": "hour", "q": [730, 730, 730], "free": 0, "refUsd": 0.018, "src": "environment.md: Balanced B0"}
  ]},
  {"id": "demo.pe", "set": "demo", "area": "Demo", "line": "Private endpoints (7)", "sku": "Cosmos, images blob, Functions blob/queue/table, Key Vault, answer cache", "kind": "meter", "fallbackUsd": [51, 51, 51], "parts": [
    {"id": "demo.pe.hours", "what": "endpoint-hours (7)", "services": ["Virtual Network"], "region": "Global", "products": ["Virtual Network Private Link"], "productRx": "Private Link", "meterRx": "Private Endpoint$", "excludeRx": "Processed|Data", "dim": "hour", "q": [5110, 5110, 5110], "free": 0, "refUsd": 0.01, "src": "model-prices.md section 2: 7 endpoints x 730 h"}
  ]},
  {"id": "demo.rest", "set": "demo", "area": "Demo", "line": "Usage and small lines at demonstration scale", "sku": "models, Container Apps, Functions, Cosmos serverless, Content Safety, translation, logs, dev VM", "kind": "estimate", "fallbackUsd": [23, 133, 416], "src": "model-prices.md section 2 (v1.5): the usage lines and the dev VM, not priced by meter here"},
  {"id": "whatif.echo54", "set": "whatif", "replaces": "echo", "area": "What if", "line": "The guide on gpt-5.4 instead of gpt-5.4-mini (as the demo runs today)", "kind": "meter", "fallbackUsd": [1113.75, 1336.5, 1670.63], "parts": [
    {"id": "w.echo54.in", "what": "input tokens", "services": ["Foundry Models"], "region": "francecentral", "excludeRx": "\\b(cd|cchd|cached|cache|batch|bt|gl|glbl|global|regnl|rgnl|regional|ft|fine|grdr|grader|training|hosting|ptu|provisioned|pri|priority|flex|aud|audio|img|image|rt|realtime)\\b", "wide": "contains(meterName,'5.4')", "meterRx": "^(gpt[- ]?)?5\\.4 (inp|inpt|input)\\b", "allRx": "(?=.*\\b(dz|dzone|datazone|data ?zone)\\b)", "hint": "5.4 inp Dz 1M Tokens", "dim": "count", "q": [225000000, 270000000, 337500000], "free": 0, "refUsd": 2.75e-06, "src": "Echo's tokens"},
    {"id": "w.echo54.out", "what": "output tokens", "services": ["Foundry Models"], "region": "francecentral", "excludeRx": "\\b(cd|cchd|cached|cache|batch|bt|gl|glbl|global|regnl|rgnl|regional|ft|fine|grdr|grader|training|hosting|ptu|provisioned|pri|priority|flex|aud|audio|img|image|rt|realtime)\\b", "wide": "contains(meterName,'5.4')", "meterRx": "^(gpt[- ]?)?5\\.4 (opt|outp|outpt|output)\\b", "allRx": "(?=.*\\b(dz|dzone|datazone|data ?zone)\\b)", "hint": "5.4 opt Dz 1M Tokens", "dim": "count", "q": [30000000, 36000000, 45000000], "free": 0, "refUsd": 1.65e-05, "src": "Echo's tokens"}
  ]},
  {"id": "whatif.searchbasic", "set": "whatif", "replaces": "search", "area": "What if", "line": "AI Search Basic instead of S1 (if the indexes fit 15 GB and 15 indexes)", "kind": "meter", "fallbackUsd": [295, 295, 295], "parts": [
    {"id": "w.search.basic", "what": "Basic search unit-hours", "services": ["Azure Cognitive Search"], "region": "francecentral", "products": ["Azure AI Search"], "skuRx": "^Basic$", "meterRx": "^Basic Unit$", "dim": "hour", "q": [2920, 2920, 2920], "free": 0, "refUsd": 0.101, "src": "4 units x 730 h"}
  ]},
  {"id": "whatif.search1rep", "set": "whatif", "replaces": "search", "area": "What if", "line": "One Search replica instead of two (the read SLA is lost)", "kind": "meter", "fallbackUsd": [490.56, 490.56, 490.56], "parts": [
    {"id": "w.search.1rep", "what": "S1 search unit-hours", "services": ["Azure Cognitive Search"], "region": "francecentral", "products": ["Azure AI Search"], "skuRx": "^Standard S1$", "meterRx": "^Standard S1 Unit$", "dim": "hour", "q": [1460, 1460, 1460], "free": 0, "refUsd": 0.336, "src": "2 units x 730 h"}
  ]},
  {"id": "whatif.afdstd", "set": "whatif", "replaces": "afd", "area": "What if", "line": "Front Door Standard instead of Premium (no managed rules, no private link: the apps need public ingress)", "kind": "meter", "fallbackUsd": [46.04, 48.8, 53.4], "parts": [
    {"id": "w.afd.base", "what": "Standard base fee", "services": ["Azure Front Door Service", "Azure Front Door"], "region": "*", "regionRx": ".*", "skuRx": "^Standard$", "meterRx": "^Standard Base Fees?$", "preferLocation": ["\\bZone 6\\b", "Europe", "^Global$"], "dim": "hour", "q": [730, 730, 730], "free": 0, "refUsd": 0.0479, "src": "one profile"},
    {"id": "w.afd.req", "what": "requests (Europe, Zone 6)", "services": ["Azure Front Door Service", "Azure Front Door"], "region": "*", "regionRx": ".*", "skuRx": "^Standard$", "meterRx": "^Standard Requests$", "preferLocation": ["\\bZone 6\\b", "Europe", "\\bEU\\b"], "dim": "count", "q": [1200000, 1500000, 2000000], "free": 0, "refUsd": 9e-07, "src": "as Premium"},
    {"id": "w.afd.out", "what": "edge to visitor, GB (Europe, Zone 6)", "services": ["Azure Front Door Service", "Azure Front Door"], "region": "*", "regionRx": ".*", "skuRx": "^Standard$", "meterRx": "^Standard Data Transfer Out$", "excludeRx": "Origin", "preferLocation": ["\\bZone 6\\b", "Europe", "\\bEU\\b"], "dim": "gb", "q": [120, 150, 200], "free": 0, "refUsd": 0.083, "src": "as Premium"}
  ]}
 ]
}
'@

# ======================================================================================================== the engine (no edits needed)
$Inv = [Globalization.CultureInfo]::InvariantCulture
$Plan = $PlanJson | ConvertFrom-Json
$Euro = [string][char]0x20AC
$ApiBase = 'https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview'
$script:Offline = [bool]$Recorded
$script:NetCalls = 0
$script:Cache = @{}
$script:SavedKeys = New-Object System.Collections.ArrayList
$script:SavedPages = @{}
$script:Cut = New-Object System.Collections.ArrayList

function Resolve-PathHere([string]$PathText) {
    if ([IO.Path]::IsPathRooted($PathText)) { return $PathText }
    return (Join-Path (Get-Location).Path $PathText)
}

function Read-Recording([string]$PathText) {
    # a recorded or saved price list: plain JSON, or the same JSON gzipped (what -Save writes)
    $bytes = [IO.File]::ReadAllBytes($PathText)
    if ($bytes.Length -ge 2 -and $bytes[0] -eq 0x1F -and $bytes[1] -eq 0x8B) {
        $ms = New-Object IO.MemoryStream(,$bytes)
        $gz = New-Object IO.Compression.GZipStream($ms, [IO.Compression.CompressionMode]::Decompress)
        $sr = New-Object IO.StreamReader($gz, (New-Object Text.UTF8Encoding $false))
        $json = $sr.ReadToEnd()
        $sr.Close()
    } else {
        $json = [IO.File]::ReadAllText($PathText, (New-Object Text.UTF8Encoding $false))
    }
    return ($json | ConvertFrom-Json)
}

if ($script:Offline) {
    $script:Rec = Read-Recording (Resolve-PathHere $Recorded)
} else {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
}
if (-not $AsOf) { $AsOf = (Get-Date).ToString('yyyy-MM-dd', $Inv) }

function D($x) { if ($null -eq $x -or [string]$x -eq '') { return 0.0 }; return [double]$x }
function Q3($a, [int]$i) { return (D (@($a)[$i])) }
function DateKey($x) { if ($x -is [datetime]) { return $x.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss', $Inv) }; return [string]$x }
function Fmt-Eur([double]$Amount, [int]$Dec = 0) { $f = '#,##0'; if ($Dec -gt 0) { $f = '#,##0.' + ('0' * $Dec) }; return $Euro + $Amount.ToString($f, $Inv) }
function Fmt-Usd([double]$Amount, [int]$Dec = 0) { $f = '#,##0'; if ($Dec -gt 0) { $f = '#,##0.' + ('0' * $Dec) }; return '$' + $Amount.ToString($f, $Inv) }
function Fmt-Price([double]$Amount) { return $Euro + $Amount.ToString('0.########', $Inv) }

function Get-ApiPage([string]$Url) {
    # the ONLY network call: one page of Azure's public price list (no sign-in); returns the page as JSON text
    if ($script:Offline) { throw 'offline: no network call allowed' }
    $script:NetCalls++
    if ($script:NetCalls % 10 -eq 0) { Write-Host -NoNewline '.' }     # a dot every 10 requests: it is working
    $tries = 0
    while ($true) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 60
            return [Text.Encoding]::UTF8.GetString($resp.RawContentStream.ToArray())
        }
        catch { $tries++; if ($tries -ge 5) { throw }; Start-Sleep -Seconds (3 * $tries) }
    }
}

function Get-Items([string]$Currency, [string]$Service, [string]$Where, [string]$Extra, [int]$MaxPages) {
    # one query of the price list, every page up to MaxPages; cached, and kept for -Save. Where: a region, 'Global' or '*' (all)
    $key = $Currency + '|' + $Service + '|' + $Where
    if ($Extra) { $key = $key + '|' + $Extra }
    if ($script:Cache.ContainsKey($key)) { return ,$script:Cache[$key] }
    $found = New-Object System.Collections.ArrayList
    $texts = New-Object System.Collections.Generic.List[string]
    $n = 0
    if ($script:Offline) {
        $prop = $script:Rec.queries.PSObject.Properties[$key]
        $pages = @()
        if ($null -ne $prop) { $pages = @($prop.Value) }
        foreach ($page in $pages) {
            if ($null -eq $page) { continue }
            if ($n -ge $MaxPages) { [void]$script:Cut.Add($key); break }
            foreach ($x in @($page.Items)) { if ($null -ne $x) { [void]$found.Add($x) } }
            if ($Save) { $texts.Add(($page | ConvertTo-Json -Depth 8 -Compress)) }
            $n++
        }
    } else {
        $f = "priceType eq 'Consumption'"
        if ($Service) { $f = "serviceName eq '" + $Service + "' and " + $f }
        if ($Where -ne '*') { $f = $f + " and armRegionName eq '" + $Where + "'" }
        if ($Extra) { $f = $f + ' and ' + $Extra }
        $next = $ApiBase + '&currencyCode=''' + $Currency + '''&$filter=' + [uri]::EscapeDataString($f)
        while ($next) {
            if ($n -ge $MaxPages) { [void]$script:Cut.Add($key); break }
            $pageText = Get-ApiPage $next
            $page = $pageText | ConvertFrom-Json
            if ($page.BillingCurrency -and [string]$page.BillingCurrency -ne $Currency) {
                throw ('the price list answered in ' + [string]$page.BillingCurrency + ' to a query in ' + $Currency + ' (' + $key + '); nothing written')
            }
            foreach ($x in @($page.Items)) { if ($null -ne $x) { [void]$found.Add($x) } }
            if ($Save) { $texts.Add($pageText) }
            $next = [string]$page.NextPageLink
            if ($next -and $next -notmatch 'api-version=') { $next = $next + '&api-version=2023-01-01-preview' }
            $n++
        }
    }
    if ($Save) { [void]$script:SavedKeys.Add($key); $script:SavedPages[$key] = $texts }
    $script:Cache[$key] = $found
    return ,$found
}

function Get-Kind([string]$Rest) {
    $low = $Rest.ToLowerInvariant()
    if ($low -match 'second') { return 'second' }
    if ($low -match 'hour') { return 'hour' }
    if ($low -match '\btb\b') { return 'tb' }
    if ($low -match '\bgi?b\b') { return 'gb' }
    if ($low -match '\bday') { return 'day' }
    if ($low -match 'month') { return 'month' }
    return 'count'
}

function Get-UnitInfo([string]$Unit) {
    $m = [regex]::Match($Unit, '^\s*([0-9][0-9,\.]*)\s*([KkMmBb]?)\b\s*/?\s*(.*)$')
    if (-not $m.Success) { return @{ mult = 1.0; kind = (Get-Kind $Unit) } }
    $num = [double]::Parse(($m.Groups[1].Value -replace ',', ''), $Inv)
    switch ($m.Groups[2].Value.ToUpperInvariant()) { 'K' { $num = $num * 1e3 } 'M' { $num = $num * 1e6 } 'B' { $num = $num * 1e9 } }
    return @{ mult = $num; kind = (Get-Kind $m.Groups[3].Value) }
}

function Convert-Qty([double]$Qty, [string]$Dim, $UnitInfo) {
    # the plan's quantity (in its dimension) -> the meter's own units; $null when the meter is not in that dimension
    $k = $UnitInfo.kind; $mu = [double]$UnitInfo.mult
    if ($Dim -eq 'hour')   { if ($k -eq 'hour') { return $Qty / $mu }; if ($k -eq 'day') { return $Qty / (24 * $mu) }; if ($k -eq 'month') { return $Qty / (730 * $mu) } }
    if ($Dim -eq 'month')  { if ($k -eq 'month' -or $k -eq 'count') { return $Qty / $mu }; if ($k -eq 'hour') { return $Qty * 730 / $mu }; if ($k -eq 'day') { return $Qty * 730 / 24 / $mu } }
    if ($Dim -eq 'gb')     { if ($k -eq 'gb') { return $Qty / $mu }; if ($k -eq 'tb') { return $Qty / (1024 * $mu) } }
    if ($Dim -eq 'second') { if ($k -eq 'second') { return $Qty / $mu }; if ($k -eq 'hour') { return $Qty / (3600 * $mu) } }
    if ($Dim -eq 'count')  { if ($k -eq 'count' -or $k -eq 'month') { return $Qty / $mu } }
    return $null
}

function Test-Rx([string]$Text, $Rx) { if (-not $Rx) { return $true }; return [regex]::IsMatch($Text, [string]$Rx, 'IgnoreCase') }
function Get-AllText($Item) { return ([string]$Item.productName + ' | ' + [string]$Item.skuName + ' | ' + [string]$Item.meterName) }
function Get-Desc($Item) {
    $loc = [string]$Item.location
    if (-not $loc) { $loc = [string]$Item.armRegionName }
    if (-not $loc) { $loc = 'no location' }
    return ((Get-AllText $Item) + ' (' + [string]$Item.unitOfMeasure + ') - ' + $loc + ' - ' + (Fmt-Price (D $Item.retailPrice)))
}

function Get-Steps($Part) {
    # where a part looks, in order: its own region (or every region, regionRx deciding); 'Global'; every region; each product
    # name; the plan's keyword (an OData clause, any service). The next place is searched only when nothing matched so far
    $reg = [string]$Part.region
    $steps = New-Object System.Collections.ArrayList
    [void]$steps.Add(@{ name = $reg; services = @($Part.services); region = $reg; extra = ''; wide = $false })
    if ($reg -ne '*' -and $reg -ne 'Global') { [void]$steps.Add(@{ name = 'Global'; services = @($Part.services); region = 'Global'; extra = ''; wide = $false }) }
    if ($reg -ne '*') { [void]$steps.Add(@{ name = 'every region'; services = @($Part.services); region = '*'; extra = [string]$Part.wide; wide = $true }) }
    foreach ($pn in @($Part.products)) { if ($pn) { [void]$steps.Add(@{ name = 'product ' + [string]$pn; services = @(''); region = '*'; extra = ("productName eq '" + [string]$pn + "'"); wide = $true }) } }
    if ($Part.keyword) { [void]$steps.Add(@{ name = 'keyword ' + [string]$Part.keyword; services = @(''); region = '*'; extra = [string]$Part.keyword; wide = $true }) }
    return ,$steps
}

function Test-Accept($Part, $Step, $Item) {
    # a row counts only in the part's own region (or Global); with region '*', regionRx decides
    $reg = [string]$Part.region
    $ar = [string]$Item.armRegionName
    if ($reg -eq '*') { $rrx = '^(global)?$'; if ($Part.regionRx) { $rrx = [string]$Part.regionRx }; return (Test-Rx $ar $rrx) }
    if (-not $Step.wide) { return $true }
    return ($ar -eq $reg -or $ar -eq 'global' -or $ar -eq '')
}

function Select-Candidates($Part, $Step, $List) {
    $out = New-Object System.Collections.ArrayList
    foreach ($x in $List) {
        if ($null -eq $x) { continue }
        if ($x.type -and [string]$x.type -ne 'Consumption') { continue }
        if (-not (Test-Accept $Part $Step $x)) { continue }
        $all = Get-AllText $x
        if (-not (Test-Rx ([string]$x.location) $Part.locationRx)) { continue }
        if (-not (Test-Rx ([string]$x.productName) $Part.productRx)) { continue }
        if (-not (Test-Rx ([string]$x.skuName) $Part.skuRx)) { continue }
        if (-not (Test-Rx ([string]$x.meterName) $Part.meterRx)) { continue }
        if (-not (Test-Rx $all $Part.allRx)) { continue }
        if ($Part.excludeRx -and (Test-Rx $all $Part.excludeRx)) { continue }
        if ($null -eq (Convert-Qty 1.0 ([string]$Part.dim) (Get-UnitInfo ([string]$x.unitOfMeasure)))) { continue }
        [void]$out.Add($x)
    }
    return ,$out
}

function New-Group($Part, [string]$GroupKey, $List) {
    # one meter's rows -> its tiers. At the same tier a paid row beats a EUR 0 row (the free grant is never the price);
    # otherwise the latest row wins
    $byTier = @{}
    foreach ($x in $List) {
        $tk = (D $x.tierMinimumUnits).ToString('R', $Inv)
        if (-not $byTier.ContainsKey($tk)) { $byTier[$tk] = $x; continue }
        $cur = $byTier[$tk]
        $xPaid = ((D $x.retailPrice) -gt 0)
        $curPaid = ((D $cur.retailPrice) -gt 0)
        if ($xPaid -ne $curPaid) { if ($xPaid) { $byTier[$tk] = $x }; continue }
        if ((DateKey $x.effectiveStartDate) -gt (DateKey $cur.effectiveStartDate)) { $byTier[$tk] = $x }
    }
    $tiers = @($byTier.Values | Sort-Object { D $_.tierMinimumUnits })
    $first = $tiers[0]
    $ui = Get-UnitInfo ([string]$first.unitOfMeasure)
    $per = Convert-Qty 1.0 ([string]$Part.dim) $ui
    $paid = @($tiers | Where-Object { (D $_.retailPrice) -gt 0 })
    $price = 0.0
    if ($paid.Count -gt 0) { $price = D $paid[0].retailPrice }
    $sig = (@($tiers | ForEach-Object { ((D $_.tierMinimumUnits) / $per).ToString('G10', $Inv) + '@' + ((D $_.retailPrice) * $per).ToString('G10', $Inv) }) -join ';')
    $prim = (@($List | Where-Object { $_.isPrimaryMeterRegion -ne $false }).Count -gt 0)
    $loc = [string]$first.location
    if (-not $loc) { $loc = [string]$first.armRegionName }
    $name = [string]$first.productName + ' | ' + [string]$first.skuName + ' | ' + [string]$first.meterName
    return @{ key = $GroupKey; tiers = $tiers; first = $first; ui = $ui; price = $price; paid = ($paid.Count -gt 0)
              zero = (@($tiers | Where-Object { (D $_.retailPrice) -eq 0 }).Count -gt 0); sig = $sig; primary = $prim
              name = $name; meterName = [string]$first.meterName; location = $loc
              desc = ($name + ' (' + [string]$first.unitOfMeasure + ') - ' + $loc + ' - ' + (Fmt-Price $price)) }
}

function Get-Groups($Part, $List) {
    # the matching rows, one group per meter (meterId): a meter listed in several regions is one meter
    $byKey = @{}
    $order = New-Object System.Collections.ArrayList
    foreach ($x in $List) {
        $k = [string]$x.meterId
        if (-not $k) { $k = [string]$x.productName + '|' + [string]$x.skuName + '|' + [string]$x.meterName + '|' + [string]$x.unitOfMeasure }
        if (-not $byKey.ContainsKey($k)) { $byKey[$k] = New-Object System.Collections.ArrayList; [void]$order.Add($k) }
        [void]$byKey[$k].Add($x)
    }
    $out = New-Object System.Collections.ArrayList
    foreach ($k in $order) { [void]$out.Add((New-Group $Part $k $byKey[$k])) }
    return ,$out
}

function Test-SameSig($List) { return (@(@($List) | ForEach-Object { $_.sig } | Select-Object -Unique).Count -eq 1) }

function Resolve-Groups($Part, $List) {
    # one price from the meters that matched: the same price everywhere, else the plan's preferences in order (meter name,
    # location), then the region's primary listing; group = $null when the prices still differ (ambiguous: nothing is guessed)
    $pick = @($List)
    if ($pick.Count -eq 1) { return @{ group = $pick[0]; note = ''; left = $pick } }
    if (Test-SameSig $pick) { return @{ group = $pick[0]; note = ([string]$pick.Count + ' listings, one price'); left = $pick } }
    $prefs = New-Object System.Collections.ArrayList
    foreach ($v in @($Part.prefer)) { if ($v) { [void]$prefs.Add(@('meter', [string]$v)) } }
    foreach ($v in @($Part.preferLocation)) { if ($v) { [void]$prefs.Add(@('location', [string]$v)) } }
    [void]$prefs.Add(@('primary', ''))
    foreach ($pf in $prefs) {
        $kind = [string]$pf[0]; $prx = [string]$pf[1]
        $sub = @($pick | Where-Object { ($kind -eq 'primary' -and $_.primary) -or ($kind -eq 'meter' -and (Test-Rx $_.meterName $prx)) -or ($kind -eq 'location' -and (Test-Rx $_.location $prx)) })
        if ($sub.Count -eq 0 -or $sub.Count -eq $pick.Count) { continue }
        $pick = $sub
        $why = 'preferred ' + $kind
        if ($prx) { $why = $why + ' ' + [regex]::Replace($prx, '\\[bB]|[\^\$]', '') }
        if ($pick.Count -eq 1) { return @{ group = $pick[0]; note = $why; left = $pick } }
        if (Test-SameSig $pick) { return @{ group = $pick[0]; note = ($why + ', ' + [string]$pick.Count + ' listings at one price'); left = $pick } }
    }
    return @{ group = $null; note = ''; left = $pick }
}

function Get-Words([string]$Text) {
    $w = @{}
    foreach ($t in [regex]::Split($Text.ToLowerInvariant(), '[^a-z0-9]+')) { if ($t) { $w[$t] = $true } }
    return $w
}

function Get-Hint($Part) {
    if ($Part.hint) { return [string]$Part.hint }
    $h = [string]$Part.what
    foreach ($v in @($Part.productRx, $Part.skuRx, $Part.meterRx, $Part.allRx)) { if ($v) { $h = $h + ' ' + [regex]::Replace([string]$v, '\\[a-zA-Z]|[^A-Za-z0-9]', ' ') } }
    return $h
}

function Get-Nearest($Part, $List, [int]$HowMany) {
    # the N meters read for this part that come closest to its description: words in common, region, unit, name patterns
    $hint = Get-Words (Get-Hint $Part)
    $hintRx = $null
    if ($hint.Count -gt 0) {
        $alt = (@($hint.Keys) | ForEach-Object { [regex]::Escape([string]$_) }) -join '|'
        $hintRx = New-Object System.Text.RegularExpressions.Regex -ArgumentList ('\b(' + $alt + ')\b'), ([Text.RegularExpressions.RegexOptions]::IgnoreCase)
    }
    $seen = @{}
    $scored = New-Object System.Collections.ArrayList
    foreach ($x in $List) {
        if ($null -eq $x) { continue }
        $d = Get-Desc $x
        if ($seen.ContainsKey($d)) { continue }
        $seen[$d] = $true
        $all = Get-AllText $x
        $s = 0
        if ($null -ne $hintRx -and $hintRx.IsMatch($all)) { foreach ($wd in @((Get-Words $all).Keys)) { if ($hint.ContainsKey($wd)) { $s += 10 } } }
        $ar = [string]$x.armRegionName
        if ($ar -eq [string]$Part.region -or $ar -eq 'global' -or $ar -eq '') { $s += 5 }
        if ($null -ne (Convert-Qty 1.0 ([string]$Part.dim) (Get-UnitInfo ([string]$x.unitOfMeasure)))) { $s += 3 }
        if ($Part.meterRx -and (Test-Rx ([string]$x.meterName) $Part.meterRx)) { $s += 2 }
        if ($Part.skuRx -and (Test-Rx ([string]$x.skuName) $Part.skuRx)) { $s += 2 }
        [void]$scored.Add([pscustomobject]@{ score = $s; desc = $d })
    }
    $top = @($scored | Sort-Object -Property @{ Expression = 'score'; Descending = $true }, @{ Expression = 'desc'; Descending = $false } | Select-Object -First $HowMany)
    return ,@($top | ForEach-Object { [string]$_.desc })
}

function Find-Meter($Part, [string]$Currency) {
    $res = @{ status = 'missing'; why = ''; tiers = @(); meter = ''; unit = ''; price = 0.0; candidates = @(); note = ''; step = ''; pool = $null; hasZeroTier = $false; ui = $null }
    $pool = New-Object System.Collections.ArrayList
    $cands = @()
    $tried = New-Object System.Collections.ArrayList
    $stepNo = 0
    foreach ($st in (Get-Steps $Part)) {
        $read = New-Object System.Collections.ArrayList
        $max = 300
        if ($st.wide) { $max = 30 }
        foreach ($svc in @($st.services)) {
            foreach ($x in (Get-Items $Currency ([string]$svc) ([string]$st.region) ([string]$st.extra) $max)) { [void]$read.Add($x) }
        }
        [void]$tried.Add([string]$st.name)
        $pool.AddRange($read)
        $cands = Select-Candidates $Part $st $read
        if ($cands.Count -gt 0) { $res.step = [string]$st.name; break }
        $stepNo++
    }
    $res.pool = $pool
    if ($cands.Count -eq 0) {
        $res.why = 'no meter matched (searched: ' + (@($tried) -join '; ') + ')'
        if ($pool.Count -eq 0) { $res.why = 'the price list returned nothing at all for ' + (@($Part.services) -join ', ') + ' (searched: ' + (@($tried) -join '; ') + ')' }
        $res.candidates = Get-Nearest $Part $pool 5
        return $res
    }
    $groups = Get-Groups $Part $cands
    $paidGroups = @($groups | Where-Object { $_.paid })
    if ($paidGroups.Count -eq 0) {
        $res.status = 'implausible'
        $res.why = 'only ' + $Euro + '0 rows matched (' + [string]$groups[0].name + '): a free grant or a trial is never the price'
        $res.candidates = Get-Nearest $Part $pool 5
        return $res
    }
    $rv = Resolve-Groups $Part $paidGroups
    if ($null -eq $rv.group) {
        $res.status = 'ambiguous'
        $res.why = [string]@($rv.left).Count + ' meters matched, at different prices'
        $res.candidates = @(@($rv.left) | Select-Object -First 5 | ForEach-Object { [string]$_.desc })
        return $res
    }
    $g = $rv.group
    $notes = @()
    if ($stepNo -gt 0) { $notes += ('found by the wider search: ' + $res.step) }
    if ($rv.note) { $notes += [string]$rv.note }
    $res.status = 'found'; $res.note = ($notes -join '; ')
    $res.tiers = $g.tiers; $res.meter = [string]$g.name; $res.unit = [string]$g.first.unitOfMeasure; $res.ui = $g.ui
    $res.price = [double]$g.price; $res.hasZeroTier = [bool]$g.zero
    return $res
}

function Get-TierCost($TierList, [double]$Qty) {
    $tl = @($TierList)
    $cost = 0.0
    for ($i = 0; $i -lt $tl.Count; $i++) {
        $lo = D $tl[$i].tierMinimumUnits
        $hi = [double]::PositiveInfinity
        if ($i + 1 -lt $tl.Count) { $hi = D $tl[$i + 1].tierMinimumUnits }
        $u = [Math]::Min($Qty, $hi) - $lo
        if ($u -gt 0) { $cost = $cost + $u * (D $tl[$i].retailPrice) }
    }
    return $cost
}

function Get-PartCost($Part, $Hit) {
    # low / expected / high cost of one part on the meter found, through all its tiers; the plan's free grant once, and only
    # when the price list's tiers do not already hold it (a EUR 0 tier). plausible = $false when the price is out of range
    $per = (Convert-Qty 1.0 ([string]$Part.dim) $Hit.ui)
    $perUnit = 0.0
    if ($per -gt 0) { $perUnit = $Hit.price * $per }
    $ref = D $Part.refUsd
    $out = @{ costs = @(0.0, 0.0, 0.0); perUnit = $perUnit; plausible = $true }
    if ($ref -gt 0 -and ($perUnit -lt 0.35 * $ref -or $perUnit -gt 1.8 * $ref)) { $out.plausible = $false; return $out }
    for ($i = 0; $i -lt 3; $i++) {
        $qm = Convert-Qty (Q3 $Part.q $i) ([string]$Part.dim) $Hit.ui
        $free = D $Part.free
        if ($free -gt 0 -and -not $Hit.hasZeroTier) { $qm = [Math]::Max(0.0, $qm - (Convert-Qty $free ([string]$Part.dim) $Hit.ui)) }
        $out.costs[$i] = Get-TierCost $Hit.tiers $qm
    }
    return $out
}

function Save-PriceList([string]$PathText) {
    # every page read, in the shape -Recorded reads: {"recorded": ..., "queries": {"<currency>|<service>|<region>[|<filter>]": [page, ...]}}
    $sb = New-Object System.Text.StringBuilder
    $pagesSaved = 0
    [void]$sb.Append('{"recorded":"price-check.ps1 -Save: every page of the Azure Retail Prices API read on ' + $AsOf + ' (api-version 2023-01-01-preview)","asOf":"' + $AsOf + '","queries":{')
    $firstKey = $true
    foreach ($k in $script:SavedKeys) {
        if (-not $firstKey) { [void]$sb.Append(',') }
        $firstKey = $false
        $pl = $script:SavedPages[$k]
        [void]$sb.Append((ConvertTo-Json ([string]$k) -Compress) + ':[' + ($pl -join ',') + ']')
        $pagesSaved += $pl.Count
    }
    [void]$sb.Append('}}')
    $bytes = (New-Object Text.UTF8Encoding $false).GetBytes($sb.ToString())
    $dir = Split-Path -Parent $PathText
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    $fs = [IO.File]::Create($PathText)
    try {
        $gz = New-Object IO.Compression.GZipStream($fs, [IO.Compression.CompressionMode]::Compress)
        $gz.Write($bytes, 0, $bytes.Length)
        $gz.Close()
    } finally { $fs.Close() }
    return $pagesSaved
}

# ------------------------------------------------------------------------------------------------ pass 1: every meter, in EUR and USD
if (-not $script:Offline) { Write-Host 'Reading Azure''s price list (public, no sign-in; a few minutes)' }
$Rows = [ordered]@{}
foreach ($line in @($Plan.lines)) {
    $r = [ordered]@{ id = [string]$line.id; set = [string]$line.set; area = [string]$line.area; line = [string]$line.line; sku = [string]$line.sku; kind = [string]$line.kind
                     parts = @(); eur = @(0.0, 0.0, 0.0); usd = @(0.0, 0.0, 0.0); label = ''; src = ''; why = @() }
    if ($r.kind -eq 'meter') {
        foreach ($p in @($line.parts)) {
            $pr = [ordered]@{ id = [string]$p.id; what = [string]$p.what; src = [string]$p.src; status = 'missing'; why = ''; meter = ''; unit = ''; price = 0.0; candidates = @(); note = ''
                              eur = @(0.0, 0.0, 0.0); usd = @(0.0, 0.0, 0.0); usdFound = $false; q = @((Q3 $p.q 0), (Q3 $p.q 1), (Q3 $p.q 2)); dim = [string]$p.dim; refUsd = (D $p.refUsd) }
            if ($p.noListPrice) {
                $pr.status = 'no list price'; $pr.why = 'Azure publishes no list price: ' + [string]$p.noListPrice
            } else {
                $he = Find-Meter $p 'EUR'
                if ($he.status -eq 'found') {
                    $ce = Get-PartCost $p $he
                    if ($ce.plausible) {
                        $pr.status = 'found'; $pr.eur = $ce.costs; $pr.meter = $he.meter; $pr.unit = $he.unit; $pr.price = $he.price; $pr.note = $he.note
                        $hu = Find-Meter $p 'USD'
                        if ($hu.status -eq 'found') { $cu = Get-PartCost $p $hu; if ($cu.plausible) { $pr.usd = $cu.costs; $pr.usdFound = $true } }
                    } else {
                        $pr.status = 'implausible'
                        $pr.why = 'found ' + $he.meter + ' at ' + $Euro + $he.price.ToString('0.########', $Inv) + ' / ' + $he.unit + ': outside the plausible range of the reference price (' + $pr.refUsd.ToString('0.##########', $Inv) + ' USD a unit); not used'
                        $pr.candidates = Get-Nearest $p $he.pool 5
                    }
                } else {
                    $pr.status = $he.status; $pr.why = $he.why; $pr.candidates = $he.candidates
                }
            }
            $r.parts += ,$pr
        }
    }
    $Rows[$r.id] = $r
}

# ------------------------------------------------------------------------------------------------ Azure's own rate, from the meters found
$se = 0.0; $su = 0.0
foreach ($r in $Rows.Values) { foreach ($pr in $r.parts) { if ($pr.status -eq 'found' -and $pr.usdFound -and $pr.usd[1] -gt 0) { $se += $pr.eur[1]; $su += $pr.usd[1] } } }
if ($su -le 0) {
    Write-Host 'STOPPED: no price was found in both currencies (no internet, or the price list did not answer). Nothing written.'
    Write-Host ('Network requests: ' + $script:NetCalls)
    exit 1
}
$Rate = $se / $su            # EUR per USD, Azure's own conversion today

# ------------------------------------------------------------------------------------------------ pass 2: estimates where no price was found
foreach ($r in $Rows.Values) {
    $line = @($Plan.lines | Where-Object { [string]$_.id -eq $r.id })[0]
    $fb = @((Q3 $line.fallbackUsd 0), (Q3 $line.fallbackUsd 1), (Q3 $line.fallbackUsd 2))
    if ($r.kind -eq 'measured') {
        for ($i = 0; $i -lt 3; $i++) { $r.usd[$i] = (D $line.usdPerUnit) * (Q3 $line.q $i); $r.eur[$i] = $r.usd[$i] * $Rate }
        $r.label = 'M'; $r.src = [string]$line.src
        continue
    }
    if ($r.kind -eq 'estimate' -or $r.kind -eq 'not-azure') {
        for ($i = 0; $i -lt 3; $i++) { $r.usd[$i] = $fb[$i]; $r.eur[$i] = $fb[$i] * $Rate }
        $r.label = 'E'; if ($r.kind -eq 'not-azure') { $r.label = 'N' }
        $r.src = [string]$line.src
        continue
    }
    $found = @($r.parts | Where-Object { $_.status -eq 'found' })
    if ($found.Count -eq 0) {
        for ($i = 0; $i -lt 3; $i++) { $r.usd[$i] = $fb[$i]; $r.eur[$i] = $fb[$i] * $Rate }
        $r.label = 'E'
        $r.src = 'no price found today; kept from cost-model.md (USD) at Azure''s rate'
        foreach ($pr in $r.parts) { $r.why += ($pr.id + ': ' + $pr.why) }
        continue
    }
    foreach ($pr in $r.parts) {
        if ($pr.status -ne 'found') {
            for ($i = 0; $i -lt 3; $i++) { $pr.usd[$i] = $pr.q[$i] * $pr.refUsd; $pr.eur[$i] = $pr.usd[$i] * $Rate }
            $r.why += ($pr.id + ': ' + $pr.why + ' - priced at the reference ' + $pr.refUsd.ToString('0.##########', $Inv) + ' USD a unit')
        } elseif (-not $pr.usdFound) {
            for ($i = 0; $i -lt 3; $i++) { $pr.usd[$i] = $pr.eur[$i] / $Rate }
        }
        for ($i = 0; $i -lt 3; $i++) { $r.eur[$i] += $pr.eur[$i]; $r.usd[$i] += $pr.usd[$i] }
    }
    if ($found.Count -eq @($r.parts).Count) { $r.label = 'V' } else { $r.label = 'V/E' }
    $r.src = 'Azure price list, ' + $AsOf
}

# ------------------------------------------------------------------------------------------------ the Cosmos DB read copy
# prod.bicepparam can switch on a read copy of the event store in the partner region (cosmosReadCopy = true). Each extra region
# bills the provisioned throughput and the storage again (Learn, "Optimize multi-region cost in Azure Cosmos DB", 27 Apr 2026),
# so the Cosmos DB line - all three of its parts - counts twice. Read from the file; nothing else changes.
$ParamFileGiven = [bool]$ParamFile
if (-not $ParamFile) { $ParamFile = Join-Path $PSScriptRoot 'bicep\prod.bicepparam' }
$ReadCopyOn = $false
if (Test-Path -LiteralPath $ParamFile) { $ReadCopyOn = [regex]::IsMatch((Get-Content -LiteralPath $ParamFile -Raw), '(?m)^\s*param\s+cosmosReadCopy\s*=\s*true\b') } elseif ($ParamFileGiven) { throw ('ParamFile not found: ' + $ParamFile) }
if ($ReadCopyOn) {
    foreach ($r in $Rows.Values) {
        if ($r.id -ne 'cosmos') { continue }
        for ($i = 0; $i -lt 3; $i++) { $r.eur[$i] = 2 * $r.eur[$i]; $r.usd[$i] = 2 * $r.usd[$i] }
        foreach ($pr in $r.parts) { for ($i = 0; $i -lt 3; $i++) { $pr.eur[$i] = 2 * $pr.eur[$i]; $pr.usd[$i] = 2 * $pr.usd[$i] } }
        $r.line = $r.line + ' x2 (read copy)'
        $r.why += 'cosmosReadCopy = true in prod.bicepparam: a second region, so the line counts twice'
    }
}

# ------------------------------------------------------------------------------------------------ totals
function Sum-Set([string]$Set, [string]$Area) {
    $t = @(0.0, 0.0, 0.0, 0.0)
    foreach ($r in $Rows.Values) { if ($r.set -eq $Set -and (-not $Area -or $r.area -eq $Area)) { for ($i = 0; $i -lt 3; $i++) { $t[$i] += $r.eur[$i] }; $t[3] += $r.usd[1] } }
    return ,$t
}

# ------------------------------------------------------------------------------------------------ what the run prints
$Tp = Sum-Set 'prod' ''
$Areas = @('Platform', 'Operations', 'Usage')
$Td = Sum-Set 'demo' ''
$meterLines = @($Rows.Values | Where-Object { $_.set -eq 'prod' -and $_.kind -eq 'meter' })
$nV = @($meterLines | Where-Object { $_.label -eq 'V' }).Count
$nVE = @($meterLines | Where-Object { $_.label -eq 'V/E' }).Count
$nE = @($meterLines | Where-Object { $_.label -eq 'E' }).Count
$UsdRate = 1.0 / $Rate
$Deck = 'Phase 1 costs about ' + (Fmt-Eur ([Math]::Floor($Tp[1]))) + ' a month to run.'
$folioLine = @($Plan.lines | Where-Object { [string]$_.id -eq 'folio' })[0]
$folioUsd = D $folioLine.usdPerUnit

if ($script:NetCalls -ge 10) { Write-Host '' }
Write-Host ('Price check - Azure list prices in EUR, France Central (recovery copy: Sweden Central), ' + $AsOf)
if ($ReadCopyOn) { Write-Host ('Cosmos DB read copy ON (' + $ParamFile + '): the Cosmos DB line counts twice.') }
foreach ($r in $Rows.Values) {
    if ($r.set -ne 'prod') { continue }
    $name = $r.line; if ($name.Length -gt 46) { $name = $name.Substring(0, 46) }
    Write-Host ('{0,-10} {1,-46} {2,9} {3,9} {4,9}  {5}' -f $r.area, $name, (Fmt-Eur $r.eur[0]), (Fmt-Eur $r.eur[1]), (Fmt-Eur $r.eur[2]), $r.label)
    foreach ($pr in $r.parts) {
        if ($pr.status -eq 'found') {
            $tail = ''; if ($pr.note) { $tail = ' (' + $pr.note + ')' }
            Write-Host ('           - ' + $pr.what + ': ' + $pr.meter + ' at ' + (Fmt-Price $pr.price) + ' / ' + $pr.unit + $tail)
        } else {
            Write-Host ('           - ' + $pr.what + ': NOT FOUND (' + $pr.status + ') ' + $pr.why)
            foreach ($c in @($pr.candidates | Select-Object -First 5)) { Write-Host ('               near: ' + $c) }
        }
    }
}
Write-Host ''
Write-Host ('== TOTALS (EUR, Azure list prices, ' + $AsOf + ') ==   low / expected / high')
foreach ($a in $Areas) { $t = Sum-Set 'prod' $a; Write-Host ('{0,-11} {1} / {2} / {3}' -f $a, (Fmt-Eur $t[0]), (Fmt-Eur $t[1]), (Fmt-Eur $t[2])) }
Write-Host ('{0,-11} {1} / {2} / {3}   (USD expected {4}; cost-model.md of 16 Oct: {5})' -f 'Total', (Fmt-Eur $Tp[0]), (Fmt-Eur $Tp[1]), (Fmt-Eur $Tp[2]), (Fmt-Usd $Tp[3]), (Fmt-Usd (D $Plan.costModelUsdExpected)))
Write-Host ('Azure''s rate today: EUR 1 = USD ' + $UsdRate.ToString('0.0000', $Inv) + ' (from the meters found in both currencies)')
Write-Host ('Meter lines: ' + $nV + ' priced today (V), ' + $nVE + ' partly (V/E), ' + $nE + ' kept as estimates (E), of ' + $meterLines.Count)
$nf = @()
foreach ($r in $Rows.Values) { foreach ($pr in $r.parts) { if ($pr.status -ne 'found') { $nf += $pr.id } } }
if ($nf.Count -gt 0) { Write-Host ('Not found today (' + $nf.Count + '; the report''s section 5 lists the nearest meters): ' + ($nf -join ', ')) } else { Write-Host 'Not found today: none' }
Write-Host ('Demo build as it runs today: ' + (Fmt-Eur $Td[1]) + ' a month (fixed lines priced today; usage from model-prices.md section 2)')
Write-Host ('Proposed deck line: "' + $Deck + '"  Footer: estimate at Azure list prices, before discounts')

# ------------------------------------------------------------------------------------------------ the machine-readable result (the test reads it)
$res = [ordered]@{ asOf = $AsOf; rate = [Math]::Round($Rate, 6); netCalls = $script:NetCalls; readCopy = $ReadCopyOn; lines = @(); parts = @()
                   totals = [ordered]@{ prod = @([Math]::Round($Tp[0], 2), [Math]::Round($Tp[1], 2), [Math]::Round($Tp[2], 2), [Math]::Round($Tp[3], 2))
                                        demo = @([Math]::Round($Td[0], 2), [Math]::Round($Td[1], 2), [Math]::Round($Td[2], 2), [Math]::Round($Td[3], 2)) } }
foreach ($r in $Rows.Values) {
    $res.lines += ,([ordered]@{ id = $r.id; label = $r.label; eur = @([Math]::Round($r.eur[0], 2), [Math]::Round($r.eur[1], 2), [Math]::Round($r.eur[2], 2)); usd = [Math]::Round($r.usd[1], 2) })
    foreach ($pr in $r.parts) { $res.parts += ,([ordered]@{ id = $pr.id; status = $pr.status; near = @($pr.candidates).Count }) }
}
$resJson = ($res | ConvertTo-Json -Compress -Depth 6)
Write-Host ('RESULT-JSON ' + $resJson)
if ($ResultFile) {
    $ResultFile = Resolve-PathHere $ResultFile
    [IO.File]::WriteAllText($ResultFile, $resJson, (New-Object Text.UTF8Encoding $false))
}

# ------------------------------------------------------------------------------------------------ docs\cost-model-v2.md
if (-not $NoWrite) {
    if (-not $OutFile) { $OutFile = Join-Path (Join-Path (Split-Path -Parent $PSScriptRoot) 'docs') 'cost-model-v2.md' }
    $OutFile = Resolve-PathHere $OutFile
    $md = New-Object System.Collections.Generic.List[string]
    $md.Add('# Cost model v2 - the production target state, per month, in euros (' + $AsOf + ')')
    $md.Add('')
    $md.Add('**What this is:** the monthly running cost of the production templates (`infra/bicep`, unit 23) at **Azure''s own list prices in euros**, read from the public Azure Retail Prices API on ' + $AsOf + ' by `infra/price-check.ps1`, before any discount. France Central (the recovery copy: Sweden Central). Phase 1 volumes as `model-prices.md` section 3: 20,000 records catalogued a year and 1.8 million visitor questions a year. It replaces nothing: `cost-model.md` (16 Oct, USD) and `model-prices.md` stay as they are.')
    $md.Add('')
    $md.Add('**Labels:**')
    $md.Add('- **V:** the price was found in Azure''s price list on ' + $AsOf + ' (the meter is named beside it).')
    $md.Add('- **V/E:** some of the line''s meters were found; the rest are priced at their reference price (section 5 says which).')
    $md.Add('- **E:** estimate. No price was found today, so the line keeps `cost-model.md`''s figure, converted at Azure''s rate; or the quantity is an assumption.')
    $md.Add('- **M:** measured in this project.')
    $md.Add('')
    $md.Add('**Currency:** euros, as Azure lists them (`currencyCode=EUR`); no conversion for any line labelled V. The USD column is the same meters in Azure''s US-dollar list. Azure''s rate today, from the meters found in both currencies: EUR 1 = USD ' + $UsdRate.ToString('0.0000', $Inv) + '. Lines labelled E or M are converted at that rate.')
    $md.Add('')
    $md.Add('## 1. The month, line by line')
    $md.Add('')
    $md.Add('| Area | Line | SKU in the templates | Meters found (price, unit) | Low | Expected | High | Label | Source |')
    $md.Add('|---|---|---|---|---:|---:|---:|---|---|')
    foreach ($r in $Rows.Values) {
        if ($r.set -ne 'prod') { continue }
        $m = @()
        foreach ($pr in $r.parts) {
            if ($pr.status -eq 'found') { $m += ($pr.what + ': ' + (Fmt-Price $pr.price) + ' / ' + $pr.unit) } else { $m += ($pr.what + ': not found (' + $pr.status + ')') }
        }
        if ($r.kind -eq 'measured') { $m += ('$' + $folioUsd.ToString('0.0000', $Inv) + ' a record, measured') }
        $md.Add('| ' + $r.area + ' | ' + $r.line + ' | ' + $r.sku + ' | ' + ($m -join '<br>') + ' | ' + (Fmt-Eur $r.eur[0]) + ' | ' + (Fmt-Eur $r.eur[1]) + ' | ' + (Fmt-Eur $r.eur[2]) + ' | ' + $r.label + ' | ' + $r.src + ' |')
    }
    foreach ($a in $Areas) { $t = Sum-Set 'prod' $a; $md.Add('| **' + $a + '** | **subtotal** | | | **' + (Fmt-Eur $t[0]) + '** | **' + (Fmt-Eur $t[1]) + '** | **' + (Fmt-Eur $t[2]) + '** | | |') }
    $md.Add('| **All** | **Total per month (EUR)** | | | **' + (Fmt-Eur $Tp[0]) + '** | **' + (Fmt-Eur $Tp[1]) + '** | **' + (Fmt-Eur $Tp[2]) + '** | | Azure list prices, ' + $AsOf + ' |')
    # the event archive's meters, noted under the table (not priced here; the docs part wrote this note, the script now keeps it)
    $md.Add('')
    $md.Add('**Not in the table: the event archive (unit 43, 20 Oct 2026).** The production templates add the archive (`eventArchive`, on in `prod.bicepparam`). Its meters are small and are not priced in the table, so the total above and the deck figure stay:')
    $md.Add('- **archive storage:** append blobs in the recovery account. The recovery copy''s Cool price above may not apply, because append blobs have no access tier: to move them to a cooler tier, "you must first convert them to block blobs" (Microsoft Learn, *Best practices for using blob access tiers*) [to confirm: the meter];')
    $md.Add('- **write operations:** one append for each batch of events and each day it touches [to confirm: the price per 10,000 and the batches a month];')
    $md.Add('- **change-feed reads:** request units inside the event store''s shared autoscale (the database''s throughput, which the lease container `leases` shares too), so there is no new meter. The reads may raise the hours billed above the 10 % floor [to confirm];')
    $md.Add('- **three log alert rules** (`alerts.bicep`): the failure and the lag rules run every 5 minutes, at the table''s log-alert price each; the daily check''s rule runs hourly [to confirm: its price];')
    $md.Add('- **two functions on the existing Flex Consumption app:** the archiver and its daily check (the Functions line above: executions and GB-seconds) [to confirm: executions a month].')
    $md.Add('')
    $md.Add('None of these meters is expected to move the month by ' + $Euro + '50 [to confirm at the next price check]; if one does, it moves into the quantity table at the top of `infra/price-check.ps1`.')
    $md.Add('')
    $md.Add('**Beside it in US dollars:** the expected month is **' + (Fmt-Usd $Tp[3]) + '** at Azure''s US-dollar list today, against **' + (Fmt-Usd (D $Plan.costModelUsdExpected)) + '** in `cost-model.md` (16 Oct). The difference is the prices read today and the quantities taken from the templates (Container Apps at their own sizes; Defender for Cloud plan by plan).')
    $md.Add('')
    $md.Add('## 2. Unit economics (G-20)')
    $md.Add('')
    $folioEur = $folioUsd * $Rate
    $ans = $Rows['echo'].eur[1] + $Rows['translate'].eur[1] + $Rows['safety'].eur[1]
    $answered = Q3 $Plan.answeredQuestions 1
    $fixed = (Sum-Set 'prod' 'Platform')[1] + (Sum-Set 'prod' 'Operations')[1]
    $md.Add('| Unit | Figure | Label | How |')
    $md.Add('|---|---:|---|---|')
    $md.Add('| Model cost per record catalogued (Folio, gpt-5.4) | ' + (Fmt-Eur $folioEur 4) + ' | **M** | measured: $' + $folioUsd.ToString('0.0000', $Inv) + ' a record, M2 run 4, 19 Oct 2026 (Folio v0.8.2, photographs on; p95 18.4 s), at Azure''s rate |')
    $md.Add('| Model cost of proposing the whole backlog (' + (D $Plan.backlogObjects).ToString('#,##0', $Inv) + ' objects) | ' + (Fmt-Eur ($folioEur * (D $Plan.backlogObjects))) + ' | E | the measured cost a record x the museum''s stated backlog |')
    $md.Add('| Cost per visitor answer (model + translation + safety) | ' + (Fmt-Eur ($ans / $answered) 4) + ' | E | section 1''s Echo, translation and Content Safety lines / ' + $answered.ToString('#,##0', $Inv) + ' answers a month; M10 reads the real figure from the bill (20 Oct - 20 Nov) |')
    $md.Add('| Visitor answers for a year | ' + (Fmt-Eur (12 * $ans)) + ' | E | 12 x those three lines |')
    $md.Add('| Platform and operations per month (fixed, whatever the volume) | ' + (Fmt-Eur $fixed) + ' | V/E | section 1, expected case |')
    $md.Add('| Fixed cost per record, if cataloguing carried all of it | ' + (Fmt-Eur ($fixed / (D $Plan.recordsPerMonth)) 2) + ' | E | the fixed month / ' + (D $Plan.recordsPerMonth).ToString('#,##0', $Inv) + ' records |')
    $md.Add('')
    $md.Add('## 3. The deck figure - "Phase 1 costs about ' + $Euro + 'X a month to run"')
    $md.Add('')
    $md.Add('| What | Low | Expected | High | Label |')
    $md.Add('|---|---:|---:|---:|---|')
    $md.Add('| The demonstration build as it runs today (fixed lines priced today; usage and small lines from `model-prices.md` section 2) | ' + (Fmt-Eur $Td[0]) + ' | ' + (Fmt-Eur $Td[1]) + ' | ' + (Fmt-Eur $Td[2]) + ' | V/E |')
    $md.Add('| Phase 1 at the production standard (the templates, section 1) | ' + (Fmt-Eur $Tp[0]) + ' | ' + (Fmt-Eur $Tp[1]) + ' | ' + (Fmt-Eur $Tp[2]) + ' | V/E |')
    $md.Add('')
    foreach ($r in $Rows.Values) { if ($r.set -eq 'demo') { $md.Add('- Demo - ' + $r.line + ': ' + (Fmt-Eur $r.eur[1]) + ' (' + $r.label + ')') } }
    $md.Add('')
    $md.Add('**Proposed deck line:** "' + $Deck + '" **Footer:** estimate at Azure list prices, before discounts.')
    $md.Add('The old line, "about ' + $Euro + '2,000 a month", was `model-prices.md`''s Phase 1 ($2,304) at the ECB rate of 23 Sept; it did not include the production standard (two Search replicas, Front Door Premium, Defender for Cloud, the monitoring).')
    $md.Add('')
    $md.Add('## 4. What moves the number most')
    $md.Add('')
    $md.Add('| If | Effect on the expected month | Label |')
    $md.Add('|---|---:|---|')
    foreach ($r in $Rows.Values) {
        if ($r.set -ne 'whatif') { continue }
        $wl = @($Plan.lines | Where-Object { [string]$_.id -eq $r.id })[0]
        $repId = [string]$wl.replaces
        $rep = $Rows[$repId]
        $delta = $r.eur[1] - $rep.eur[1]
        $sign = '+'; if ($delta -lt 0) { $sign = '-' }
        $md.Add('| ' + $r.line + ' | ' + $sign + (Fmt-Eur ([Math]::Abs($delta))) + ' | ' + $r.label + ' |')
    }
    $md.Add('| Reserved capacity, savings plans, the museum''s own agreement | not modelled: list prices only | - |')
    $md.Add('')
    $md.Add('## 5. Prices not found today (each kept as an estimate, never guessed)')
    $md.Add('')
    $missing = 0
    foreach ($r in $Rows.Values) {
        foreach ($pr in $r.parts) {
            if ($pr.status -eq 'found') { continue }
            $missing++
            $c = ''
            if (@($pr.candidates).Count -gt 0) { $c = ' Nearest in the price list: ' + ((@($pr.candidates) | Select-Object -First 5) -join '; ') + '.' }
            $md.Add('- `' + $pr.id + '` (' + $r.line + ', ' + $pr.what + '): ' + $pr.status + ' - ' + $pr.why + '.' + $c)
        }
    }
    if ($missing -eq 0) { $md.Add('None: every meter was found.') }
    $md.Add('')
    $md.Add('## 6. Estimate against actual - the table F-08 fills')
    $md.Add('')
    $md.Add('| Service | Estimated (section 3, demo build) | Actual (Cost Management, the resource group) | Difference | Cause |')
    $md.Add('|---|---:|---:|---:|---|')
    $md.Add('| *(filled from the read-only query in unit 25''s STEPS)* | | | | |')
    $md.Add('')
    $md.Add('Made by `infra/price-check.ps1` on ' + $AsOf + ' (' + $script:NetCalls + ' requests to the public price list). Run it again to refresh: the quantities and their sources are the table at the top of the script.')
    $dir = Split-Path -Parent $OutFile
    if ($dir -and -not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    [IO.File]::WriteAllText($OutFile, (($md -join "`n") + "`n"), (New-Object Text.UTF8Encoding $false))
    Write-Host ('Written: ' + $OutFile)
}
if ($Save) {
    # a bare file name goes to REPO\data\raw (git-ignored raw downloads; it still syncs with OneDrive); a path is used as given
    $savePath = $Save
    if (-not (Split-Path -Parent $Save)) { $savePath = Join-Path (Join-Path (Join-Path (Split-Path -Parent $PSScriptRoot) 'data') 'raw') $Save }
    $savePath = Resolve-PathHere $savePath
    $nSaved = Save-PriceList $savePath
    Write-Host ('Saved the price list read: ' + $savePath + ' (' + $nSaved + ' pages, ' + $script:SavedKeys.Count + ' queries)')
}
if ($script:Cut.Count -gt 0) { Write-Host ('Searches stopped at their page limit (the nearest meters may be incomplete): ' + (@($script:Cut) -join '; ')) }
Write-Host ('Network requests: ' + $script:NetCalls)
