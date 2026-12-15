// prod.bicepparam - the museum's production values. Values only the museum can give are read from the environment, so nothing
// personal or invented sits in the repo; whatif-prod.ps1 sets them for a what-if (README).
using 'main.bicep'

param env = 'prod'
// Region: main.bicep's default; codes, recovery region, allowed regions and probes follow from regions.json. Another region:
// one line here, param location = '<region>' (README, "Deploy in another region").
param vnetAddressPrefix = '10.70.0.0/22'

// Each extra Cosmos DB region bills the provisioned throughput and the storage again, about double for one read copy (Learn, "Optimize multi-region cost in Azure Cosmos DB", 27 Apr 2026).
param cosmosReadCopy = false

// Sizes, today's values. Cosmos DB autoscale maximum (RU/s, steps of 1,000) and backup window (30 or 7 days);
// the gateway's Standard v2 units; the answer cache's Redis SKU; storage soft delete and restore window (days). AI Search
// partitions and the Functions instance memory are in the search and scale objects below.
param cosmosMaxThroughput = 4000
param cosmosBackupTier = 'Continuous30Days'
param gatewayUnits = 1
param redisSku = 'Balanced_B1'
param storageRetentionDays = 30

// The museum's photography policy and its studio's credit line (unit 42): settings the museum supplies. 'studio-owned' when the rights of
// its studio's photographs are the museum's; 'case-by-case' (today's value) while that is not confirmed.
param photoPolicy = 'case-by-case'
param studioCredit = ''

// The Trace v1.0 model step (unit 52): off until the museum has measured it (eval/trace_eval.py with the model, off then on).
// On: Trace reads the provenance texts with a model, through the gateway's staff key; the rules still grade.
param traceModel = false

param tags = {
  env: 'prod'
  owner: readEnvironmentVariable('MUSEUM_OWNER')
  costcentre: readEnvironmentVariable('MUSEUM_COSTCENTRE')
  workload: 'museum'
}

param workbenchClientId = readEnvironmentVariable('MUSEUM_WORKBENCH_CLIENT_ID')
param publicHosts = {
  visitor: readEnvironmentVariable('MUSEUM_VISITOR_HOST', '')
}
// unit 55 (21 Oct 2026): staff reach the Workbench only from the museum's network; with the hub's id, its private DNS zone is linked there too
param hubVnetId = readEnvironmentVariable('MUSEUM_HUB_VNET_ID', '')
param apimPublisherName = 'Musée National des Arts Réunis'
param apimPublisherEmail = readEnvironmentVariable('MUSEUM_OPS_EMAIL')
param alertEmails = [readEnvironmentVariable('MUSEUM_OPS_EMAIL')]
param monthlyBudget = int(readEnvironmentVariable('MUSEUM_MONTHLY_BUDGET'))
param budgetStartDate = readEnvironmentVariable('MUSEUM_BUDGET_START')

// Deployment type: modelDeploymentType (main.bicep; Data Zone Standard by default). Versions as the deployment list reports them (whatif-prod.ps1 reads them from the running resource);
// capacities in thousands of tokens a minute, as on the demo's deployments (environment.md section 3).
param modelDeployments = [
  { name: 'gpt-5.4', model: 'gpt-5.4', version: readEnvironmentVariable('MODEL_VERSION_GPT54'), capacity: 200 }
  { name: 'gpt-5.4-mini', model: 'gpt-5.4-mini', version: readEnvironmentVariable('MODEL_VERSION_GPT54MINI'), capacity: 400 }
  { name: 'text-embedding-3-large', model: 'text-embedding-3-large', version: readEnvironmentVariable('MODEL_VERSION_EMBED3L'), capacity: 450 }
]

// Phase 1 = platform (false); CI pushes the images; phase 2 = true with the image tags.
param deployApps = bool(readEnvironmentVariable('MUSEUM_DEPLOY_APPS', 'false'))
param images = {
  workbench: readEnvironmentVariable('IMAGE_TAG_WORKBENCH', '')
  agents: readEnvironmentVariable('IMAGE_TAG_AGENTS', '')
  visitor: readEnvironmentVariable('IMAGE_TAG_VISITOR', '')
}
param frontDoorId = readEnvironmentVariable('MUSEUM_FRONTDOOR_ID', '')

// From E-27 and the crowd test (M16): the guide scales by concurrent requests; the agent host is ONE replica by design.
param scale = {
  workbench: { min: 1, max: 3, concurrency: 30, cpu: '0.5', memory: '1Gi' }
  agents: { min: 1, max: 1, cpu: '1.0', memory: '2Gi' }
  visitor: { min: 2, max: 10, concurrency: 20, cpu: '0.5', memory: '1Gi' }
  functions: { maxInstances: 40, instanceMemoryMB: 2048 }
  p95AlertSeconds: { workbench: 3, visitor: 8 }
}

param search = {
  sku: 'standard'
  publicReplicas: 2
  researchReplicas: 2
  partitions: 1
}

// Unit 24b (21 Oct 2026): the caps together within gpt-5.4's 200,000 (docs/runbook.md, "The gateway's caps"). Part J, as measured
// on 21 Oct (decisions log 16:02, 16:07): at 100,000 the visitor guide missed M16 (10 at once p95 12.89 s; 20 at once p95 30.06 s,
// 32 errors of 60); at 150,000 (staff 50,000, no direct allowance) it met it (20 at once p50 3.85 s, p95 7.51 s, 0 errors).
// Folio is counted once, in the staff share: at most 4 records a minute x at most 12,181 tokens = 48,724, and one record at a
// time, so its hosted route and its gateway route never run at once. Trace, Maquette and Loupe go through the gateway on the
// staff key. A larger quota (Alex has asked for one) raises the visitor cap first; the three stay within the capacity.
param gatewayVisitorTokensPerMinute = 150000
param gatewayStaffTokensPerMinute = 50000
param gatewayDirectTokensPerMinute = 0
param logRetentionDays = 30

param defenderPlans = [
  { name: 'StorageAccounts', subPlan: 'DefenderForStorageV2' }
  { name: 'KeyVaults', subPlan: 'PerKeyVault' }
  { name: 'CosmosDbs', subPlan: '' }
  { name: 'Containers', subPlan: '' }
  { name: 'AI', subPlan: '' }
  { name: 'Arm', subPlan: 'PerSubscription' }
]

// Unit 43 (20 Oct 2026): the event store's four layers - zone redundancy and continuous backup (above), the read copy (a switch, above),
// and the event archive: every event copied, as it is written, into write-once storage in the recovery region, with its own identity,
// a daily check and three alerts (docs/bcdr.md). No backup depends on a person's machine.
param eventArchive = true
param archiveRetentionDays = 365
// IRREVERSIBLE if set to true: a locked retention policy can never be removed or shortened. The museum decides (legal and records review).
param archiveLockPolicy = false
param archiveLagAlertSeconds = 900
param deleteLocks = true
// 24b part G (21 Oct 2026): the event store is append-only by role (MNAR Ledger Append-Only, roles.bicep), and any Delete, Replace,
// Upsert or Patch on 'events' or 'sources' raises an alert to the on-call group.
param eventStoreDeleteAlert = true

// Unit 46 (20 Oct 2026): bulk intake (docs/bulk-intake.md). X = 50,000 objects a run: 20,000 is the PoC's batch only; the whole collection
// (600,000 objects) takes 12 runs. The rule: X = the measured objects a second x the run's window, cut to a round number - at an assumed
// 2 objects a second with photographs, 50,000 take 6 h 56 min, inside the 8-hour window. The acceptance check measures the real pace;
// change X here when it is known. Proposals: $50 a day at the measured $0.0335 a record = 1,492 records a day; 20 waiting at most.
param bulkBatchRows = 50000
param bulkPacePerSecond = 10
param bulkWorkers = 4
param intakeJobTimeoutHours = 8
param intakeRetentionDays = 30
param intakeUploaderPrincipalIds = []
param proposalsSchedule = '*/15 * * * *'
param proposalsDailyBudgetUsd = 50
param proposalsMaxBacklog = 20

// Unit 48 (20 Oct 2026): the signed loan and partnership agreements (modules/documents.bicep, docs/loan-agreements.md). Kept 10 years, the
// museum's setting [to confirm with its legal adviser]; write-once for that term, deployed UNLOCKED: it can still be shortened or removed.
// Locking it is a person's irreversible decision (runbook A10), never this file's. Malware scanning on upload: 10 GB a month at most.
param contractRetentionYears = 10
param contractImmutability = true
param documentsScanCapGBPerMonth = 10

// Unit 53 (21 Oct 2026): the model steps beside the rules - each off until it has been measured (runbook: what on and off mean, what to
// watch, how to turn it off). Loupe's judge on the agent host; Maquette's groups by meaning on the Workbench, through the gateway.
param modelSteps = {
  loupeJudge: false
  maquetteModel: false
}

// ---- BEGIN unit 57 (21 Oct 2026; Alex 18:55, "C: production only"): every model call through Foundry's AI Gateway (our API Management),
// a visitor project and a staff project. The limits are typed in the Foundry portal after the deployment (README section 5, step 11):
// 150,000 + 50,000 = gpt-5.4's 200,000 (the 21 Oct measurement), so with the AI Gateway in force the direct calls' allowance must be 0.
// Before the portal step the URLs and keys are empty and every caller keeps its key and its per-key cap (above).
param aiGatewayVisitorTokensPerMinute = 150000
param aiGatewayStaffTokensPerMinute = 50000
param aiGatewayUrls = {
  visitor: readEnvironmentVariable('MUSEUM_AIGW_VISITOR_URL', '')
  staff: readEnvironmentVariable('MUSEUM_AIGW_STAFF_URL', '')
}
param aiGatewayKeys = {
  visitor: readEnvironmentVariable('MUSEUM_AIGW_VISITOR_KEY', '')
  staff: readEnvironmentVariable('MUSEUM_AIGW_STAFF_KEY', '')
}
// Folio, Trace and Maquette as Foundry agents in the staff project (registered by infra/register-agents.ps1 -Register); each run's
// conversation deleted when the run ends; API Management privately reachable (the AI Gateway with a private Foundry).
param agentNames = {
  folio: 'Folio'
  trace: 'Trace'
  maquette: 'Maquette'
}
param agentDeleteConversations = true
param gatewayPrivateEndpoint = true
// END
