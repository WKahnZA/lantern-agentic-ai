// main.bicep - the museum solution's PRODUCTION target state (tracker G-16; unit 23, 16 Oct 2026).
// Subscription scope: the resource group, the subscription's guardrails (Azure Policy, Defender for Cloud, the budget), then one
// module per service. It is the reusable accelerator, NOT the demonstration: never deployed to the demo subscription.
// Run order (README): resolve-roles.ps1 (names -> ids, read-only) -> az bicep build -> az deployment sub what-if -> (a person decides).
targetScope = 'subscription'

// ------------------------------------------------------------------ parameters (values in prod.bicepparam)
@description('Environment token in every name (CAF): prod, test or demo.')
@allowed(['prod', 'test', 'demo'])
param env string

@description('Primary region: every resource but Front Door (global). Any Azure region; the default is the presentation scenario\'s. A region not in regions.json also needs regionCode and drLocation (README, "Deploy in another region").')
param location string = 'francecentral'

@description('Short code of the primary region in every name (CAF). Empty = from regions.json. Required for a region not in the table: 2 to 5 lower-case letters or digits.')
@maxLength(5)
param regionCode string = ''

@description('Recovery region: the out-of-region backup copy, and the Cosmos DB read copy when it is on. Empty = the recommended partner in regions.json, inside the same residency area (ADR-007).')
param drLocation string = ''

@description('Short code of the recovery region. Empty = from regions.json.')
@maxLength(5)
param drRegionCode string = ''

@description('Regions Azure Policy allows. Empty = the regions this deployment uses (primary, recovery, read copy) plus global. Front Door is global and the built-in policy exempts it.')
param allowedLocations array = []

@description('Cosmos DB read copy: true adds a read-only second region with automatic failover (failover priorities 0 and 1). Off by default: each extra region bills the throughput and storage again (README, "Deploy in another region").')
param cosmosReadCopy bool = false

@description('Region of the Cosmos DB read copy. Empty = the recovery region (the recommended partner unless drLocation is set).')
param cosmosReadRegion string = ''

@description('Cosmos DB: autoscale maximum RU/s of the shared database throughput. Azure scales between a tenth of it and the maximum, billed by the hour; steps of 1,000.')
@minValue(1000)
param cosmosMaxThroughput int = 4000

@description('Cosmos DB: continuous backup window (point-in-time restore). 30 days is the production standard. 7 days has no backup-storage charge (a restore is always charged), and a switch from 30 to 7 days can lose the days beyond 7 (Learn, "Continuous backup with point-in-time restore in Azure Cosmos DB", 13 Jul 2026).')
@allowed(['Continuous30Days', 'Continuous7Days'])
param cosmosBackupTier string = 'Continuous30Days'

@description('Deployment type of the models. DataZoneStandard: processed only inside the data zone (EU, US or APAC); GlobalStandard: may be processed in any Azure region; Standard: processed in the resource\'s geography. The museum\'s residency rule decides (ADR-007; Learn, "Deployment types for Microsoft Foundry Models", 12 Aug 2026).')
@allowed(['DataZoneStandard', 'GlobalStandard', 'Standard'])
param modelDeploymentType string = 'DataZoneStandard'

@description('Staff interface language before a person chooses (the Workbench offers fr and en).')
@allowed(['fr', 'en'])
param uiLanguage string = 'fr'

@description('Language the museum writes its catalogue records in (two-letter code). The guide searches in it and translates to and from it.')
param recordsLanguage string = 'fr'

@description('The museum\'s photography policy, a setting it supplies (unit 42): studio-owned = photographs by its own studio are museum-owned, so its photograph of a public-domain work is licensable as an image service; case-by-case = a person clears each photograph (the default).')
@allowed(['case-by-case', 'studio-owned'])
param photoPolicy string = 'case-by-case'

@description('The credit line the museum\'s studio signs with: recognises its photographs attached before the intake recorded a rights holder. Empty = not set.')
param studioCredit string = ''

@description('Unit 53 (21 Oct 2026): the model steps beside the rules, each OFF by default and each reversible - loupeJudge (LOUPE_JUDGE on the agent host: the judge reads each field of a proposal; a judge no adds a flag, never removes one) and maquetteModel (MAQUETTE_MODEL on the Workbench: groups by meaning; the Workbench then reads the gateway\'s staff key - every model call goes through the gateway). Measure before switching on (runbook).')
param modelSteps object = {
  loupeJudge: false
  maquetteModel: false
}

// ---- unit 52 BEGIN (21 Oct 2026): the Trace v1.0 model step - a switch, off by default (docs/runbook.md: what on and off mean)
@description('Trace reads the provenance texts with a model, follows leads and says where to look next (TRACE_MODEL on the agent host). Off = the rules alone. Turn on only after the measurement (eval/trace_eval.py with the model).')
param traceModel bool = false

// END

// ---- unit 69 BEGIN (26 Oct 2026): the guide's voice on the visitor page - a visitor speaks a question and hears the answer, in the twelve
// languages. Azure Speech on the Foundry resource (the region of `location`), with the visitor identity (Cognitive Services Speech User);
// no key and no token reaches the browser. The voices are src/visitor/app/voices.json's unless visitorVoices names others.
@description('Unit 69: the guide\'s voice - on (a microphone beside the question box, the answer read aloud, a Listen button; the visitor identity gets Cognitive Services Speech User on the Foundry resource) or off (none of them; the voice routes answer 404). The visitor page\'s app setting VOICE.')
@allowed([
  'on'
  'off'
])
param visitorVoice string = 'on'
@description('Unit 69: per language, the recognition locale and the neural voice that replace src/visitor/app/voices.json\'s - in the form { <language>: { locale: <locale>, voice: <neural voice> } }. Empty: the file\'s twelve. The visitor page\'s app setting VOICE_TABLE.')
param visitorVoices object = {}
// END
// ---- unit 77 (27 Oct 2026): the voice where the region allows it. regions.json says, per region, whether Azure Speech serves it and
// whether it offers fast transcription (the language detected among the twelve), from the Speech regions table (read 27 Oct 2026).
// No Speech in the region: the voice is off whatever visitorVoice says. No fast transcription: the real-time recognition alone, in the
// page language (VOICE_FAST_TRANSCRIPTION off). A region not in the table keeps the code defaults (on, on).
@description('Unit 77: fast transcription for the voice (the language detected among the twelve) - on or off; empty = from regions.json: on where the Speech regions table lists fast transcription in the region, off where it lists real-time transcription only (the real-time recognition alone, in the page language); a region not in the table: on. The visitor page setting VOICE_FAST_TRANSCRIPTION.')
@allowed([
  ''
  'on'
  'off'
])
param visitorVoiceFastTranscription string = ''
// ---- unit 77 END

@description('Availability-test probe locations (Application Insights location ids; two or more). Empty = the probes regions.json lists for the region\'s residency area.')
param availabilityTestLocations array = []

@description('Tags required on every resource group and resource (Azure Policy denies a resource without them).')
param tags object

@description('Address space of the solution VNet (must not overlap the demo, 10.60.0.0/22).')
param vnetAddressPrefix string = '10.70.0.0/22'

// ---- BEGIN unit 55 (21 Oct 2026; Alex 17:33-17:46): staff reach the Workbench only from inside the museum's network - never through Front Door
@description('The landing zone\'s hub VNet (resource id), where the museum\'s VPN or ExpressRoute arrives. When set, the Workbench\'s private DNS zone is also linked to it, so the museum\'s resolvers find the Workbench\'s private name. Empty: the zone is linked to the solution VNet only, and the platform team forwards it (output workbenchPrivateZone). The spoke\'s connection to the hub and the VPN or ExpressRoute are the platform team\'s: a stated assumption, not built here.')
param hubVnetId string = ''
// END

// ---- BEGIN unit 57 (21 Oct 2026; Alex 18:55, "C: production only"): every model call through Foundry's AI Gateway (our API Management),
// a visitor project and a staff project, each with its own token limit; Folio, Trace and Maquette as Foundry agents in the staff project.
@description('Unit 57: tokens a minute the VISITOR project may use - the AI Gateway\'s limit for the guide, typed in the Foundry portal after the deployment (output aiGatewayLimits; no Bicep or CLI step is documented). 150,000 = the 21 Oct measurement (M16 met: 20 visitors at once, p95 7.51 s).')
@minValue(1000)
param aiGatewayVisitorTokensPerMinute int = 150000

@description('Unit 57: tokens a minute the STAFF project may use (Folio, Trace and Maquette as agents, Loupe\'s judge) - typed in the portal.')
@minValue(1000)
param aiGatewayStaffTokensPerMinute int = 50000

@description('Unit 57: each project\'s AI Gateway URL, { visitor, staff }, as the Foundry portal shows it after the portal step (README section 5, step 11). Empty until then. Set together with aiGatewayKeys: the apps call their project\'s gateway (APIM_MODELS_URL), the agents\' connection follows, and the per-key subscriptions are suspended.')
param aiGatewayUrls object = {
  visitor: ''
  staff: ''
}

@secure()
@description('Unit 57: each project\'s AI Gateway key, { visitor, staff }, from the Foundry portal. Written into Key Vault as the apps\' gateway keys; never an output.')
param aiGatewayKeys object = {}

@description('Unit 57: the agents registered in the staff project, { folio, trace, maquette } (FOLIO_AGENT_NAME, TRACE_AGENT_NAME, MAQUETTE_AGENT_NAME). Trace\'s and Maquette\'s are used only while their model step is on. Empty: the model through the gateway.')
param agentNames object = {
  folio: 'Folio'
  trace: 'Trace'
  maquette: 'Maquette'
}

@description('Unit 57: the agent host and the Workbench delete each agent run\'s conversation when the run ends (AGENT_DELETE_CONVERSATIONS) - the agent state in the museum\'s Cosmos DB is kept only while a run lasts. On in production; the demo never sets it.')
param agentDeleteConversations bool = true

@description('Unit 57: an inbound private endpoint for API Management - the AI Gateway needs it privately reachable while the Foundry resource has no public access (Microsoft Learn).')
param gatewayPrivateEndpoint bool = true
// END

@description('Entra tenant of the museum (staff sign-in).')
param tenantId string = tenant().tenantId

@description('Client (application) id of the Workbench app registration (created by infra/bicep/entra-app.ps1; app roles in README).')
param workbenchClientId string

@description('Publisher of the API gateway (shown on its developer portal, which stays off).')
param apimPublisherName string

@description('Publisher e-mail of the API gateway.')
param apimPublisherEmail string

@description('Who the action group pages (on-call mailbox). No personal address in the repo: set in prod.bicepparam.')
param alertEmails array

@description('Monthly budget for the resource group, in the billing currency.')
param monthlyBudget int

@description('First day of the budget (yyyy-MM-01).')
param budgetStartDate string

@description('Model deployments on the Foundry resource (deployment type: modelDeploymentType).')
param modelDeployments array

@description('Container images, by app (tags built by CI). Phase 1 deploys the platform with deployApps = false; CI pushes the images; phase 2 sets it true.')
param images object = {}

@description('Phase switch: false = platform only (registry empty); true = the three apps and the Function app code settings.')
param deployApps bool = false

@description('Public host name on Front Door (the museum\'s own DNS name): { visitor } - the guide\'s address. 21 Oct 2026: staff never come through Front Door; the Workbench\'s name is its private one (output workbenchHost).')
param publicHosts object

@description('Front Door profile id (X-Azure-FDID) the visitor page accepts: empty on the first deployment, then the frontDoorId output.')
param frontDoorId string = ''

@description('Scale settings per app (E-27, the crowd test M16, scaling-and-load.md). functions: { maxInstances, instanceMemoryMB (optional: 512, 2048 or 4096; 2048 if absent) }.')
param scale object

@description('Retention, in days, of the operations logs (Log Analytics). The GDPR data map (L-13) decides; 30 is the proposal.')
param logRetentionDays int = 30

@description('Defender for Cloud plans switched on for the subscription.')
param defenderPlans array

@description('AI Search: replicas per service (2 or more for the read SLA, 3 for read-write) and tier. partitions: optional, 1 if absent.')
param search object

// unit 24b (21 Oct 2026): each key its own cap, and the caps together within the model deployment (docs/runbook.md, "The gateway's caps").
@description('Tokens a minute the gateway allows the visitor guide\'s key (caller-visitor), its own counter.')
@minValue(1000)
param gatewayVisitorTokensPerMinute int

@description('Tokens a minute the gateway allows every other key together (caller-agents: Loupe, Cachet, Folio or Trace on the gateway route), one shared counter.')
@minValue(1000)
param gatewayStaffTokensPerMinute int

@description('Tokens a minute kept on the model deployment for calls that do not pass the gateway (Folio; Trace and Maquette when they run as registered Foundry agents).')
@minValue(0)
param gatewayDirectTokensPerMinute int

@description('The model deployment (modelDeployments) whose capacity the two caps and the direct allowance must fit in.')
param gatewayModelDeployment string = 'gpt-5.4'

// What is left of that deployment's capacity (thousands of tokens a minute) after the caps and the allowance. The gateway module
// takes it with @minValue(0): caps that do not fit stop the deployment before the policy is written.
// Unit 57 (21 Oct 2026): still ONE check - every allowance a caller can reach on the deployment, summed. Before the AI Gateway is in force,
// each key's cap (every caller uses its key); with it, the two projects' limits (the per-key subscriptions are then suspended: no key
// can reach the deployment beside the projects); and, always, the direct calls' allowance.
var aiGatewayOn = !empty(aiGatewayUrls.?visitor ?? '') && !empty(aiGatewayUrls.?staff ?? '') && !empty(aiGatewayKeys.?visitor ?? '') && !empty(aiGatewayKeys.?staff ?? '')
var gatewayHeadroomTokensPerMinute = filter(modelDeployments, md => md.name == gatewayModelDeployment)[0].capacity * 1000 - (aiGatewayOn ? aiGatewayVisitorTokensPerMinute + aiGatewayStaffTokensPerMinute : gatewayVisitorTokensPerMinute + gatewayStaffTokensPerMinute) - gatewayDirectTokensPerMinute

@description('API Management (Standard v2): scale units. One unit is today\'s size.')
@minValue(1)
param gatewayUnits int = 1

@description('Azure Managed Redis (the answer cache, ADR-014): SKU. Balanced_B1 is today\'s size; a larger Balanced, Memory Optimized or Compute Optimized SKU scales it up.')
param redisSku string = 'Balanced_B1'

@description('Images and recovery-copy storage: days of blob soft delete, container soft delete and change feed; point-in-time restore covers one day less. 30 is today\'s value.')
@minValue(2)
@maxValue(365)
param storageRetentionDays int = 30

@description('Event archive (unit 43): layer 4 of the event store\'s protection. The change feed of \'events\' is copied, as it is written, into write-once storage in the recovery region (modules/archive.bicep), with its own identity, a daily check and three alerts. Off by default; on in prod.bicepparam.')
param eventArchive bool = false

@description('Event archive: days each archived blob is kept write-once. While the policy is unlocked this can be changed; once locked it can only be extended.')
@minValue(1)
@maxValue(146000)
param archiveRetentionDays int = 365

@description('IRREVERSIBLE when true: locks the event archive\'s retention policy. A locked policy can never be removed or shortened, and the backup account cannot be deleted while it holds retained data. Leave false until the museum has decided (legal and records review).')
param archiveLockPolicy bool = false

@description('Event archive: change-feed lag, in seconds, above which an alert fires.')
@minValue(60)
param archiveLagAlertSeconds int = 900

@description('CanNotDelete locks on the Cosmos DB account, the images account and the backup account. On by default: an Owner removes a lock before deleting an account on purpose.')
param deleteLocks bool = true

@description('An alert on any Delete, Replace, Upsert or Patch on the event store\'s append-only containers (events, sources), to the on-call action group (24b part G). On by default: the apps only create and read events, so any such operation is an incident.')
param eventStoreDeleteAlert bool = true

// ------------------------------------------------------------------ unit 46 (20 Oct 2026): bulk intake (modules/intake.bicep, docs/bulk-intake.md)
@description('Bulk intake: X, the objects one run of the intake job loads at most (BULK_BATCH_ROWS). 20,000 is the PoC\'s batch only; X is set for the whole collection - docs/bulk-intake.md gives the rule (measured objects a second x the window) and the time and cost.')
@minValue(1)
param bulkBatchRows int = 50000

@description('Bulk intake: objects started a second, at most (BULK_PACE_PER_S) - the event store and Content Safety see a steady load.')
@minValue(1)
param bulkPacePerSecond int = 10

@description('Bulk intake: objects in flight at once in one run (BULK_WORKERS).')
@minValue(1)
@maxValue(16)
param bulkWorkers int = 4

@description('Bulk intake: hours one run may take (the job\'s replica timeout); the job stops starting objects a quarter of an hour before.')
@minValue(1)
@maxValue(24)
param intakeJobTimeoutHours int = 8

@description('Bulk intake: days a batch\'s files stay in the intake container after they were last written (the lifecycle rule).')
@minValue(1)
param intakeRetentionDays int = 30

@description('Bulk intake: who may put batches into the intake container (object ids of people or groups). Empty: the Workbench and the job only.')
param intakeUploaderPrincipalIds array = []

@description('Proposals for bulk-loaded objects: when the proposals job runs (cron, UTC).')
param proposalsSchedule string = '*/15 * * * *'

@description('Proposals for bulk-loaded objects: the budget a day, in US dollars, at the measured cost a record (PROPOSALS_DAILY_BUDGET_USD).')
@minValue(0)
param proposalsDailyBudgetUsd int = 50

@description('Proposals for bulk-loaded objects: objects waiting for the agent host at most, so a curator\'s own request is never stuck behind a batch.')
@minValue(1)
param proposalsMaxBacklog int = 20

// ------------------------------------------------------------------ unit 48 (20 Oct 2026): signed agreements (modules/documents.bicep, docs/loan-agreements.md)
@description('Signed loan and partnership agreements: years each one is kept. The museum\'s setting, to be confirmed with its legal adviser; 10 by default.')
@minValue(1)
@maxValue(100)
param contractRetentionYears int = 10

@description('Signed agreements: write-once for contractRetentionYears (a time-based retention policy on the documents container, deployed UNLOCKED, so it can still be shortened or removed). Locking it is a person\'s irreversible step, never the template\'s.')
param contractImmutability bool = false

@description('Signed agreements: gigabytes Defender for Storage scans a month at most on the documents account (malware scanning on upload, only when the StorageAccounts plan is in defenderPlans).')
@minValue(1)
param documentsScanCapGBPerMonth int = 10

// ------------------------------------------------------------------ regions (regions.json: one table, every row sourced from Learn)
// Sources, title and last-updated date: "Azure region pairs and nonpaired regions" (25 Jun 2026); "List of Azure regions"
// (12 Oct 2026); "Support matrix for Azure VM disaster recovery between Azure regions" (restricted regions; read 19 Oct 2026);
// "Define your naming convention - Cloud Adoption Framework" (25 Jun 2026); "Application Insights availability tests" (28 Sep 2026).
var regionTable = loadJsonContent('regions.json')
var rows = regionTable.regions
var inTable = contains(rows, location)
var regionCodeUsed = !empty(regionCode) ? regionCode : (inTable ? rows[location].code : '')
var drUsed = !empty(drLocation) ? drLocation : (inTable ? rows[location].partner : '')
var drInTable = contains(rows, drUsed)
var drRegionCodeUsed = !empty(drRegionCode) ? drRegionCode : (drInTable ? rows[drUsed].code : '')
var readRegion = !empty(cosmosReadRegion) ? cosmosReadRegion : drUsed
// Zone redundancy and geo-redundant storage follow the table: a region without zones gets none; GZRS needs an Azure pair.
var zonesHere = inTable ? rows[location].zones : false
var zonesDr = drInTable ? rows[drUsed].zones : false
var zonesRead = contains(rows, readRegion) ? rows[readRegion].zones : false
var geoPairHere = inTable ? !empty(rows[location].pair) : false
var usedRegions = union([location, drUsed], cosmosReadCopy ? [readRegion] : [], ['global'])
var allowedRegions = !empty(allowedLocations) ? allowedLocations : usedRegions
var probes = !empty(availabilityTestLocations) ? availabilityTestLocations : (inTable ? regionTable.probes[rows[location].area] : [])
// unit 77: the voice follows the table too - Speech in the region, and its fast transcription
var speechHere = inTable ? rows[location].speech : true
var fastHere = inTable ? rows[location].fastTranscription : true
var voiceUsed = visitorVoice == 'on' && speechHere ? 'on' : 'off'
var voiceFastUsed = !empty(visitorVoiceFastTranscription) ? visitorVoiceFastTranscription : (fastHere ? 'on' : 'off')

// ------------------------------------------------------------------ names (CAF: <type>-museum-<env>-<region>)
var w = 'museum'
var rgName = 'rg-${w}-${env}-${regionCodeUsed}-001'
var names = {
  log: 'log-${w}-${env}-${regionCodeUsed}'
  appi: 'appi-${w}-${env}-${regionCodeUsed}'
  ag: 'ag-${w}-${env}-oncall'
  vnet: 'vnet-${w}-${env}-${regionCodeUsed}'
  kv: 'kv-${w}-${env}-${regionCodeUsed}'
  cosmos: 'cosmos-${w}-${env}-${regionCodeUsed}'
  stImages: 'st${w}${env}${regionCodeUsed}001'
  stFunc: 'stfunc${w}${env}${regionCodeUsed}'
  stBackup: 'stbkp${w}${env}${drRegionCodeUsed}'
  stDocuments: 'stdoc${w}${env}${regionCodeUsed}'
  srchPublic: 'srch-${w}-public-${env}-${regionCodeUsed}'
  srchResearch: 'srch-${w}-research-${env}-${regionCodeUsed}'
  aif: 'aif-${w}-${env}-${regionCodeUsed}'
  aifProjectVisitor: 'proj-${w}-visitor-${env}'
  aifProjectStaff: 'proj-${w}-staff-${env}'
  stAgent: 'stag${w}${env}${regionCodeUsed}'
  cs: 'cs-${w}-${env}-${regionCodeUsed}'
  amr: 'amr-${w}-${env}-${regionCodeUsed}'
  apim: 'apim-${w}-${env}-${regionCodeUsed}'
  acr: 'cr${w}${env}${regionCodeUsed}'
  cae: 'cae-${w}-${env}-${regionCodeUsed}'
  caWorkbench: 'ca-workbench-${w}-${env}-${regionCodeUsed}'
  caAgents: 'ca-agents-${w}-${env}-${regionCodeUsed}'
  caVisitor: 'ca-visitor-${w}-${env}-${regionCodeUsed}'
  aspFunc: 'asp-func-${w}-${env}-${regionCodeUsed}'
  func: 'func-saga-${w}-${env}-${regionCodeUsed}'
  afd: 'afd-${w}-${env}'
  waf: 'waf${w}${env}'
  idAgents: 'id-agents-${w}-${env}-${regionCodeUsed}'
  idWorkbench: 'id-workbench-${w}-${env}-${regionCodeUsed}'
  idVisitor: 'id-visitor-${w}-${env}-${regionCodeUsed}'
  idSaga: 'id-saga-${w}-${env}-${regionCodeUsed}'
  idArchiver: 'id-archiver-${w}-${env}-${regionCodeUsed}'
  idArchiveLock: 'id-archive-lock-${w}-${env}-${regionCodeUsed}'
  idIntake: 'id-intake-${w}-${env}-${regionCodeUsed}'
  cajIntake: 'caj-intake-${w}-${env}-${regionCodeUsed}'
  cajProposals: 'caj-prop-${w}-${env}-${regionCodeUsed}'
}

// Role and policy definition ids are RESOLVED BY NAME at run time (resolve-roles.ps1 writes roles.resolved.json and stops on an
// unknown name - the 9 Oct rule: no GUID written from memory). The names live in roles.json.
var resolved = loadJsonContent('roles.resolved.json')

// ------------------------------------------------------------------ the resource group
resource rg 'Microsoft.Resources/resourceGroups@2025-04-01' = {
  name: rgName
  location: location
  tags: tags
}

// ------------------------------------------------------------------ subscription guardrails
module governance 'modules/governance.bicep' = {
  name: 'governance'
  params: {
    allowedLocations: allowedRegions
    requiredTagNames: map(items(tags), t => t.key)
    policyIds: resolved.policies
    defenderPlans: defenderPlans
    tagContributorRoleId: resolved.roles.tagContributor
    location: location
  }
}

// ------------------------------------------------------------------ one module per service
module monitoring 'modules/monitoring.bicep' = {
  name: 'monitoring'
  scope: rg
  params: {
    location: location
    tags: tags
    workspaceName: names.log
    appInsightsName: names.appi
    actionGroupName: names.ag
    alertEmails: alertEmails
    retentionDays: logRetentionDays
  }
}

module network 'modules/network.bicep' = {
  name: 'network'
  scope: rg
  params: {
    location: location
    tags: tags
    vnetName: names.vnet
    addressPrefix: vnetAddressPrefix
  }
}

module identities 'modules/identities.bicep' = {
  name: 'identities'
  scope: rg
  params: {
    location: location
    tags: tags
    names: {
      agents: names.idAgents
      workbench: names.idWorkbench
      visitor: names.idVisitor
      saga: names.idSaga
      archiver: names.idArchiver
      archiveLock: names.idArchiveLock
      intake: names.idIntake
    }
    archiver: eventArchive
    archiveLock: archiveLockPolicy
  }
}

module keyVault 'modules/keyvault.bicep' = {
  name: 'keyvault'
  scope: rg
  params: {
    location: location
    tags: tags
    name: names.kv
    peSubnetId: network.outputs.subnetIds.pe
    dnsZoneId: network.outputs.dnsZoneIds.vault
    workspaceId: monitoring.outputs.workspaceId
  }
}

module cosmos 'modules/cosmos.bicep' = {
  name: 'cosmos'
  scope: rg
  params: {
    location: location
    tags: tags
    name: names.cosmos
    zoneRedundant: zonesHere
    readCopy: cosmosReadCopy
    readRegion: readRegion
    readZoneRedundant: zonesRead
    maxThroughput: cosmosMaxThroughput
    backupTier: cosmosBackupTier
    leases: eventArchive
    peSubnetId: network.outputs.subnetIds.pe
    dnsZoneId: network.outputs.dnsZoneIds.cosmos
    workspaceId: monitoring.outputs.workspaceId
  }
}

module storage 'modules/storage.bicep' = {
  name: 'storage'
  scope: rg
  params: {
    location: location
    drLocation: drUsed
    zoneRedundant: zonesHere
    drZoneRedundant: zonesDr
    geoRedundant: geoPairHere
    retentionDays: storageRetentionDays
    tags: tags
    imagesName: names.stImages
    funcName: names.stFunc
    backupName: names.stBackup
    peSubnetId: network.outputs.subnetIds.pe
    dnsZoneIds: network.outputs.dnsZoneIds
    workspaceId: monitoring.outputs.workspaceId
  }
}

// unit 48: the signed loan and partnership agreements, in an account of their own (write-once retention cannot share the images
// account's point-in-time restore). The Workbench writes and reads its 'documents' container only; Defender scans each upload.
module documents 'modules/documents.bicep' = {
  name: 'documents'
  scope: rg
  params: {
    location: location
    tags: tags
    name: names.stDocuments
    zoneRedundant: zonesHere
    geoRedundant: geoPairHere
    retentionDays: storageRetentionDays
    retentionYears: contractRetentionYears
    immutability: contractImmutability
    malwareScanning: contains(map(defenderPlans, p => p.name), 'StorageAccounts')
    scanCapGBPerMonth: documentsScanCapGBPerMonth
    deleteLock: deleteLocks
    peSubnetId: network.outputs.subnetIds.pe
    dnsZoneIds: network.outputs.dnsZoneIds
    workspaceId: monitoring.outputs.workspaceId
    workbenchPrincipalId: identities.outputs.principalIds.workbench
    roleIds: resolved.roles
  }
}

module searchServices 'modules/search.bicep' = {
  name: 'search'
  scope: rg
  params: {
    location: location
    tags: tags
    publicName: names.srchPublic
    researchName: names.srchResearch
    sku: search.sku
    publicReplicas: search.publicReplicas
    researchReplicas: search.researchReplicas
    partitions: search.?partitions ?? 1
    peSubnetId: network.outputs.subnetIds.pe
    dnsZoneId: network.outputs.dnsZoneIds.search
    workspaceId: monitoring.outputs.workspaceId
  }
}

module foundry 'modules/foundry.bicep' = {
  name: 'foundry'
  scope: rg
  params: {
    location: location
    tags: tags
    name: names.aif
    projectNames: { visitor: names.aifProjectVisitor, staff: names.aifProjectStaff }   // unit 57: two projects
    contentSafetyName: names.cs
    deployments: modelDeployments
    deploymentType: modelDeploymentType
    peSubnetId: network.outputs.subnetIds.pe
    dnsZoneIds: network.outputs.dnsZoneIds
    workspaceId: monitoring.outputs.workspaceId
    agentSubnetId: network.outputs.subnetIds.agent               // unit 57: network injection of the Agent Service
  }
}

module redis 'modules/redis.bicep' = {
  name: 'redis'
  scope: rg
  params: {
    location: location
    tags: tags
    name: names.amr
    peSubnetId: network.outputs.subnetIds.pe
    dnsZoneId: network.outputs.dnsZoneIds.redis
    workspaceId: monitoring.outputs.workspaceId
    readerPrincipalIds: [identities.outputs.principalIds.visitor]
    skuName: redisSku
  }
}

module registry 'modules/registry.bicep' = {
  name: 'registry'
  scope: rg
  params: {
    location: location
    zoneRedundant: zonesHere
    tags: tags
    name: names.acr
    peSubnetId: network.outputs.subnetIds.pe
    dnsZoneId: network.outputs.dnsZoneIds.acr
    workspaceId: monitoring.outputs.workspaceId
  }
}

module gateway 'modules/apim.bicep' = {
  name: 'apim'
  scope: rg
  params: {
    location: location
    tags: tags
    name: names.apim
    publisherName: apimPublisherName
    publisherEmail: apimPublisherEmail
    subnetId: network.outputs.subnetIds.apim
    openAiEndpoint: foundry.outputs.openAiEndpoint
    visitorTokensPerMinute: gatewayVisitorTokensPerMinute
    staffTokensPerMinute: gatewayStaffTokensPerMinute
    headroomTokensPerMinute: gatewayHeadroomTokensPerMinute
    units: gatewayUnits
    workspaceId: monitoring.outputs.workspaceId
    keyVaultName: keyVault.outputs.name
    privateEndpoint: gatewayPrivateEndpoint                       // unit 57: the AI Gateway with a private Foundry
    peSubnetId: network.outputs.subnetIds.pe
    dnsZoneId: network.outputs.dnsZoneIds.apim
    projectsInForce: aiGatewayOn                                  // unit 57: the per-key subscriptions suspended, the project keys in Key Vault
    projectKeys: aiGatewayKeys
  }
}

// unit 57 (21 Oct 2026): Foundry Agent Service for the staff project - the standard setup (the agents' state in the museum's own
// Cosmos DB, storage and RESEARCH search) and the connection that routes the agents' model calls through API Management
module agentService 'modules/agentservice.bicep' = {
  name: 'agentservice'
  scope: rg
  params: {
    location: location
    tags: tags
    foundryName: foundry.outputs.name
    staffProjectName: foundry.outputs.projects.staff
    staffProjectPrincipalId: foundry.outputs.staffProjectPrincipalId
    accountCapabilityHostName: foundry.outputs.capabilityHostName
    cosmosAccountName: cosmos.outputs.name
    searchName: searchServices.outputs.researchName
    searchEndpoint: searchServices.outputs.researchEndpoint
    storageName: names.stAgent
    zoneRedundant: zonesHere
    peSubnetId: network.outputs.subnetIds.pe
    dnsZoneIds: network.outputs.dnsZoneIds
    workspaceId: monitoring.outputs.workspaceId
    roleIds: resolved.roles
    apimName: gateway.outputs.name
    gatewayUrl: gateway.outputs.gatewayUrl
    throughAiGateway: aiGatewayOn
    aiGatewayStaffUrl: aiGatewayUrls.?staff ?? ''
    aiGatewayStaffKey: aiGatewayKeys.?staff ?? ''
  }
}

module apps 'modules/containerapps.bicep' = {
  name: 'containerapps'
  scope: rg
  params: {
    location: location
    zoneRedundant: zonesHere
    uiLanguage: uiLanguage
    recordsLanguage: recordsLanguage
    photoPolicy: photoPolicy
    studioCredit: studioCredit
    modelSteps: modelSteps   // unit 53: the switches of the model steps, off by default
    traceModel: traceModel                 // unit 52: the Trace v1.0 switch, off by default
    agentNames: agentNames // /: the agents in the staff project
    agentDeleteConversations: agentDeleteConversations
    modelsUrls: aiGatewayOn ? aiGatewayUrls : {}   // unit 57: the project gateway of each app, once the AI Gateway is in force
    voice: { state: voiceUsed, table: visitorVoices, endpoint: foundry.outputs.speechEndpoint, resourceId: foundry.outputs.id, fastTranscription: voiceFastUsed }   // unit 69: the voice of the guide; unit 77: as the region allows
    tags: tags
    deployApps: deployApps
    environmentName: names.cae
    infrastructureSubnetId: network.outputs.subnetIds.apps
    workspaceId: monitoring.outputs.workspaceId
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    registryServer: registry.outputs.loginServer
    images: images
    scale: scale
    tenantId: tenantId
    workbenchClientId: workbenchClientId
    keyVaultUri: keyVault.outputs.uri
    identityIds: identities.outputs.resourceIds
    identityClientIds: identities.outputs.clientIds
    publicHosts: publicHosts
    frontDoorId: frontDoorId
    intake: { container: 'intake', dailyBudgetUsd: proposalsDailyBudgetUsd, maxBacklog: proposalsMaxBacklog }   // unit 46: the container made in modules/intake.bicep
    appNames: {
      workbench: names.caWorkbench
      agents: names.caAgents
      visitor: names.caVisitor
    }
    endpoints: {
      cosmos: cosmos.outputs.endpoint
      images: storage.outputs.imagesBlobEndpoint
      documents: documents.outputs.blobEndpoint
      searchPublic: searchServices.outputs.publicEndpoint
      searchResearch: searchServices.outputs.researchEndpoint
      openAi: foundry.outputs.openAiEndpoint
      foundryProject: foundry.outputs.projectEndpoints.staff   // unit 57: the staff project, where the agents run
      contentSafety: foundry.outputs.contentSafetyEndpoint
      gateway: gateway.outputs.gatewayUrl
      redis: redis.outputs.endpoint
    }
  }
}

// unit 43: with eventArchive, the event archive's two functions register on this app (EVENT_ARCHIVE_ENABLED=1). These templates are
// the only place that sets it, so the demo's Function app never runs them, even after a demo deploy. The archive's alerts read trace
// lines, so trace sampling is switched off here by an app setting (host.json keeps sampling them elsewhere).
module functions 'modules/functions.bicep' = {
  name: 'functions'
  scope: rg
  params: {
    location: location
    tags: tags
    planName: names.aspFunc
    name: names.func
    storageAccountName: storage.outputs.funcAccountName
    subnetId: network.outputs.subnetIds.func
    identityId: identities.outputs.resourceIds.saga
    identityClientId: identities.outputs.clientIds.saga
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    maximumInstanceCount: scale.functions.maxInstances
    instanceMemoryMB: scale.functions.?instanceMemoryMB ?? 2048
    workspaceId: monitoring.outputs.workspaceId
    peSubnetId: network.outputs.subnetIds.pe
    sitesDnsZoneId: network.outputs.dnsZoneIds.sites
    extraIdentities: eventArchive ? { '${identities.outputs.archiver.resourceId}': {} } : {}
    settings: union({
      COSMOS_ENDPOINT: cosmos.outputs.endpoint
      COSMOS_DATABASE: 'museum'
      COSMOS_CONTAINER: 'events'
      SEARCH_PUBLIC_ENDPOINT: searchServices.outputs.publicEndpoint
      SEARCH_PUBLIC_INDEX: 'museum-public'
      AZURE_OPENAI_ENDPOINT: foundry.outputs.openAiEndpoint
      AZURE_OPENAI_EMBEDDING_DEPLOYMENT: 'text-embedding-3-large'
      PUBLISH_POLL_SECONDS: '30'
      PUBLISH_REWRITES_PER_SCAN: '10'          // unit 44: old public copies rewritten per 30 s pass after a rule change (0 pauses; up to 20)
    }, eventArchive ? {
      EVENT_ARCHIVE_ENABLED: '1'
      ARCHIVE_COSMOS__accountEndpoint: cosmos.outputs.endpoint
      ARCHIVE_COSMOS__credential: 'managedidentity'
      ARCHIVE_COSMOS__clientId: identities.outputs.archiver.clientId
      ARCHIVE_BLOB_ENDPOINT: storage.outputs.backupBlobEndpoint
      ARCHIVE_CONTAINER: archive!.outputs.containerName
      ARCHIVER_CLIENT_ID: identities.outputs.archiver.clientId
      ARCHIVE_CHECK_SCHEDULE: '0 30 2 * * *'
      AzureFunctionsJobHost__logging__applicationInsights__samplingSettings__excludedTypes: 'Request;Trace'
    } : {})
  }
}

// unit 43: layer 4, the write-once event archive in the recovery region, and its grants (modules/archive.bicep)
module archive 'modules/archive.bicep' = if (eventArchive) {
  name: 'archive'
  scope: rg
  params: {
    location: location
    tags: tags
    backupAccountName: storage.outputs.backupAccountName
    cosmosAccountName: cosmos.outputs.name
    archiverPrincipalId: identities.outputs.archiver.principalId
    retentionDays: archiveRetentionDays
    lockPolicy: archiveLockPolicy
    lockIdentityId: identities.outputs.archiveLock.resourceId
    lockPrincipalId: identities.outputs.archiveLock.principalId
    roleIds: resolved.roles
  }
}

// unit 43: CanNotDelete locks on the three accounts that hold the data (modules/locks.bicep)
module locks 'modules/locks.bicep' = if (deleteLocks) {
  name: 'locks'
  scope: rg
  params: {
    cosmosAccountName: cosmos.outputs.name
    imagesAccountName: storage.outputs.imagesAccountName
    backupAccountName: storage.outputs.backupAccountName
  }
}

module edge 'modules/frontdoor.bicep' = if (deployApps) {
  name: 'frontdoor'
  scope: rg
  params: {
    tags: tags
    profileName: names.afd
    wafName: names.waf
    environmentId: apps.outputs.environmentId
    location: location
    visitorHost: apps.outputs.visitorFqdn
    publicHosts: publicHosts
    workspaceId: monitoring.outputs.workspaceId
  }
}

module access 'modules/roles.bicep' = {
  name: 'roles'
  scope: rg
  params: {
    roleIds: resolved.roles
    principals: identities.outputs.principalIds
    cosmosAccountName: cosmos.outputs.name
    imagesAccountName: storage.outputs.imagesAccountName
    funcAccountName: storage.outputs.funcAccountName
    searchPublicName: searchServices.outputs.publicName
    searchResearchName: searchServices.outputs.researchName
    foundryName: foundry.outputs.name
    contentSafetyName: foundry.outputs.contentSafetyName
    keyVaultName: keyVault.outputs.name
    registryName: registry.outputs.name
    appInsightsName: monitoring.outputs.appInsightsName
    workspaceName: names.log
    apimPrincipalId: gateway.outputs.principalId
    foundryProjects: foundry.outputs.projects                    // unit 57: each identity on its own project
    voiceOn: voiceUsed == 'on'                                   // unit 69: the speech role of the visitor identity on the Foundry resource; unit 77: only where Speech serves the region
  }
}

// unit 46: bulk intake - the intake container and its lifecycle rule, the grants, and (with the apps) the intake and proposals jobs
module intake 'modules/intake.bicep' = {
  name: 'intake'
  scope: rg
  params: {
    location: location
    tags: tags
    environmentId: apps.outputs.environmentId
    deployJobs: deployApps
    registryServer: registry.outputs.loginServer
    image: '${registry.outputs.loginServer}/workbench:${images.?workbench ?? 'none'}'
    identityId: identities.outputs.intake.resourceId
    identityClientId: identities.outputs.intake.clientId
    identityPrincipalId: identities.outputs.intake.principalId
    workbenchPrincipalId: identities.outputs.principalIds.workbench
    uploaderPrincipalIds: intakeUploaderPrincipalIds
    imagesAccountName: storage.outputs.imagesAccountName
    cosmosAccountName: cosmos.outputs.name
    ledgerRoleDefinitionId: access.outputs.ledgerRoleDefinitionId
    contentSafetyName: foundry.outputs.contentSafetyName
    registryName: registry.outputs.name
    roleIds: resolved.roles
    jobNames: { intake: names.cajIntake, proposals: names.cajProposals }
    endpoints: {
      cosmos: cosmos.outputs.endpoint
      images: storage.outputs.imagesBlobEndpoint
      contentSafety: foundry.outputs.contentSafetyEndpoint
    }
    appInsightsConnectionString: monitoring.outputs.appInsightsConnectionString
    retentionDays: intakeRetentionDays
    batchRows: bulkBatchRows
    pacePerSecond: bulkPacePerSecond
    workers: bulkWorkers
    timeoutHours: intakeJobTimeoutHours
    proposalsSchedule: proposalsSchedule
    proposalsDailyBudgetUsd: proposalsDailyBudgetUsd
    proposalsMaxBacklog: proposalsMaxBacklog
    studioCredit: studioCredit
  }
}

module alerts 'modules/alerts.bicep' = if (deployApps) {
  name: 'alerts'
  scope: rg
  params: {
    location: location
    tags: tags
    actionGroupId: monitoring.outputs.actionGroupId
    workspaceId: monitoring.outputs.workspaceId
    appInsightsId: monitoring.outputs.appInsightsId
    appIds: apps.outputs.appIds
    functionAppName: names.func
    visitorUrl: deployApps ? edge!.outputs.visitorUrl : ''
    p95Seconds: scale.p95AlertSeconds
    testLocations: probes
    eventArchive: eventArchive
    archiveLagSeconds: archiveLagAlertSeconds
    eventStoreDeleteAlert: eventStoreDeleteAlert
    voiceAlert: voiceUsed == 'on'                                // unit 77: the voice failing or falling back, from its lines in the visitor app log
    visitorAppName: names.caVisitor
  }
}

// unit 55 (21 Oct 2026): the Workbench's private name - a private DNS zone for the internal environment's domain
module staffDns 'modules/staffdns.bicep' = {
  name: 'staffdns'
  scope: rg
  params: {
    tags: tags
    zoneName: apps.outputs.defaultDomain
    staticIp: apps.outputs.staticIp
    vnetIds: empty(hubVnetId) ? [network.outputs.vnetId] : [network.outputs.vnetId, hubVnetId]
  }
}

module budget 'modules/budget.bicep' = {
  name: 'budget'
  scope: rg
  params: {
    name: 'budget-${w}-${env}'
    amount: monthlyBudget
    startDate: budgetStartDate
    actionGroupId: monitoring.outputs.actionGroupId
  }
}

output resourceGroup string = rg.name
output visitorUrl string = deployApps ? edge!.outputs.visitorUrl : ''
// 21 Oct 2026: the Workbench's address is private - staff open it from the museum's network (README section 5, step 10)
output workbenchUrl string = deployApps ? 'https://${apps.outputs.workbenchFqdn}' : ''
output workbenchHost string = '${names.caWorkbench}.${apps.outputs.defaultDomain}'
output workbenchPrivateZone string = apps.outputs.defaultDomain
output gatewayUrl string = gateway.outputs.gatewayUrl
// unit 57: what the portal step needs (README section 5, step 11) - the projects and the limits to type, the agents' connection
output aiGatewayLimits object = {
  deployment: gatewayModelDeployment
  visitor: { project: names.aifProjectVisitor, tokensPerMinute: aiGatewayVisitorTokensPerMinute }
  staff: { project: names.aifProjectStaff, tokensPerMinute: aiGatewayStaffTokensPerMinute }
}
output foundryProjectEndpoints object = foundry.outputs.projectEndpoints
output agentModelConnection string = agentService.outputs.modelConnection
output frontDoorId string = deployApps ? edge!.outputs.frontDoorId : ''
output visitorVoiceUsed object = { state: voiceUsed, fastTranscription: voiceFastUsed }   // unit 77: the voice as the region allows it
