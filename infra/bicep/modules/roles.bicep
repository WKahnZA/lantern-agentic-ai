// roles.bicep - least privilege, one identity per kind of work (ADR-007, environment.md section 4). Role definition ids come from
// roles.resolved.json (resolved BY NAME at run time by resolve-roles.ps1). The Cosmos DB data-plane role of the apps' writers is the
// custom MNAR Ledger Append-Only (24b part G, 21 Oct 2026: create and read only, as the demo's writers since 9 Oct); the visitor keeps
// the built-in "Cosmos DB Built-in Data Contributor" (00000000-0000-0000-0000-000000000002) on its own container. The boundary that
// matters: the guide (visitor) reads the PUBLIC index only - never RESEARCH, never the event store beyond its own counters container.
param roleIds object
@description('Principal (object) ids by kind of work: agents, workbench, visitor, saga.')
param principals object
param cosmosAccountName string
param imagesAccountName string
param funcAccountName string
param searchPublicName string
param searchResearchName string
param foundryName string
param contentSafetyName string
param keyVaultName string
param registryName string
param appInsightsName string
param workspaceName string
param apimPrincipalId string
@description('Unit 57: the Foundry projects\' names, { visitor, staff } (foundry.bicep): each identity holds its role on its own project only.')
param foundryProjects object
@description('Unit 69: the guide\'s voice is on (main.bicep: visitorVoice) - the visitor identity reads Azure Speech on the Foundry resource.')
param voiceOn bool = true



resource cosmosAcc 'Microsoft.DocumentDB/databaseAccounts@2026-03-15' existing = { name: cosmosAccountName }
resource images 'Microsoft.Storage/storageAccounts@2026-04-01' existing = { name: imagesAccountName }
resource funcSt 'Microsoft.Storage/storageAccounts@2026-04-01' existing = { name: funcAccountName }
resource srchPublic 'Microsoft.Search/searchServices@2025-05-01' existing = { name: searchPublicName }
resource srchResearch 'Microsoft.Search/searchServices@2025-05-01' existing = { name: searchResearchName }
resource aif 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = { name: foundryName }
resource cs 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = { name: contentSafetyName }
resource kv 'Microsoft.KeyVault/vaults@2026-02-01' existing = { name: keyVaultName }
resource acr 'Microsoft.ContainerRegistry/registries@2025-11-01' existing = { name: registryName }
resource appi 'Microsoft.Insights/components@2020-02-02' existing = { name: appInsightsName }
resource law 'Microsoft.OperationalInsights/workspaces@2026-03-01' existing = { name: workspaceName }
resource projVisitor 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' existing = { parent: aif, name: foundryProjects.visitor }
resource projStaff 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' existing = { parent: aif, name: foundryProjects.staff }

var appsWithImages = [principals.agents, principals.workbench, principals.visitor]
var everyone = [principals.agents, principals.workbench, principals.visitor, principals.saga]

// ---------------------------------------------------------------- the event store (data plane)
// 24b part G (21 Oct 2026): the event store is append-only by role. The agents, the Workbench and the publishing sequence hold MNAR
// Ledger Append-Only at the database, the custom role the demo's writers have held since 9 Oct (Z2), defined here from the same file
// (infra/cosmos-append-only-role.json): readMetadata, items/create, items/read, executeQuery, readChangeFeed - no replace, upsert,
// patch or delete. Their code creates and reads only (CHANGES.md, 24b part G). It replaces the built-in Data Contributor, which may
// delete and rewrite; a redeploy updates the same assignments (same names). The intake job gets the same role on 'events'
// (intake.bicep). Unit 43's event archive keeps its own identity's grants (archive.bicep: Data Reader on 'events'; Data Contributor
// on 'leases', where the change-feed trigger keeps its place). Any delete, replace, upsert or patch that still happens raises an alert (alerts.bicep).
var ledgerRole = loadJsonContent('../../cosmos-append-only-role.json')
resource ledgerAppendOnly 'Microsoft.DocumentDB/databaseAccounts/sqlRoleDefinitions@2026-03-15' = {
  parent: cosmosAcc
  name: guid(cosmosAcc.id, ledgerRole.RoleName)
  properties: {
    roleName: ledgerRole.RoleName
    type: 'CustomRole'
    assignableScopes: ['${cosmosAcc.id}/dbs/museum']
    permissions: [
      { dataActions: ledgerRole.Permissions[0].DataActions }
    ]
  }
}

var ledgerWriters = [principals.agents, principals.workbench, principals.saga]
resource ledgerRa 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2026-03-15' = [for p in ledgerWriters: {
  parent: cosmosAcc
  name: guid(cosmosAcc.id, p, '/dbs/museum')
  properties: {
    roleDefinitionId: ledgerAppendOnly.id
    principalId: p
    scope: '${cosmosAcc.id}/dbs/museum'
  }
}]

// the visitor: its own container only, as before - it upserts the guide's counters there when the page stores them (ADR-003)
var cosmosGrants = [
  { p: principals.visitor, scope: '/dbs/museum/colls/visitor-events' }
]
resource cosmosRa 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2026-03-15' = [for g in cosmosGrants: {
  parent: cosmosAcc
  name: guid(cosmosAcc.id, g.p, g.scope)
  properties: {
    roleDefinitionId: '${cosmosAcc.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000002'
    principalId: g.p
    scope: '${cosmosAcc.id}${g.scope}'
  }
}]

// ---------------------------------------------------------------- the two indexes (the grounding boundary)
var researchGrants = [
  { p: principals.agents, r: roleIds.searchIndexDataReader }
  { p: principals.workbench, r: roleIds.searchIndexDataReader }
  { p: principals.saga, r: roleIds.searchIndexDataContributor }
]
resource raResearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for g in researchGrants: {
  name: guid(srchResearch.id, g.p, g.r)
  scope: srchResearch
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', g.r)
    principalId: g.p
    principalType: 'ServicePrincipal'
  }
}]

var publicGrants = [
  { p: principals.visitor, r: roleIds.searchIndexDataReader }
  { p: principals.saga, r: roleIds.searchIndexDataContributor }
]
resource raPublic 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for g in publicGrants: {
  name: guid(srchPublic.id, g.p, g.r)
  scope: srchPublic
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', g.r)
    principalId: g.p
    principalType: 'ServicePrincipal'
  }
}]

// ---------------------------------------------------------------- storage
resource raImages 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in appsWithImages: {
  name: guid(images.id, p, roleIds.storageBlobDataReader)
  scope: images
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.storageBlobDataReader)
    principalId: p
    principalType: 'ServicePrincipal'
  }
}]

var funcRoles = [roleIds.storageBlobDataOwner, roleIds.storageQueueDataContributor, roleIds.storageTableDataContributor]
resource raFunc 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for r in funcRoles: {
  name: guid(funcSt.id, principals.saga, r)
  scope: funcSt
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', r)
    principalId: principals.saga
    principalType: 'ServicePrincipal'
  }
}]

// unit 43 (20 Oct 2026): the publishing sequence no longer writes the recovery copy. The nightly export it was granted for (F-17) is
// gone: no backup depends on a person's machine, and the event archive writes its container under its own identity (archive.bicep).

// ---------------------------------------------------------------- the models and Content Safety
// Unit 57 (21 Oct 2026): none of the three apps that call gpt-5.4 holds a role on the Foundry resource itself any more - each holds Foundry User on its own
// project (below), and its model calls go through the gateway. On the resource stay the gateway's own identity (its calls to the
// models) and the publishing sequence (the records' embeddings on text-embedding-3-large: outside the projects, never gpt-5.4).
var modelGrants = [
  { p: principals.saga, r: roleIds.cognitiveServicesOpenAIUser }
  { p: apimPrincipalId, r: roleIds.cognitiveServicesOpenAIUser }
]
resource raModels 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for g in modelGrants: {
  name: guid(aif.id, g.p, g.r)
  scope: aif
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', g.r)
    principalId: g.p
    principalType: 'ServicePrincipal'
  }
}]

// Unit 57: the visitor guide on the visitor project ONLY; the agent host and the Workbench on the staff project (Folio, Trace and
// Maquette run there as Foundry agents). The visitor identity holds no role on the staff project; on the Foundry resource, only the
// speech role below, never a model role.
resource raVisitorProject 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(projVisitor.id, principals.visitor, roleIds.foundryUser)
  scope: projVisitor
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.foundryUser)
    principalId: principals.visitor
    principalType: 'ServicePrincipal'
  }
}

// Unit 69 (26 Oct 2026): the guide's voice - the visitor page reads Azure Speech on the Foundry resource with its own identity (the
// visitor's question to text, the guide's answer to speech). Cognitive Services Speech User allows the Speech data actions only, never
// the model deployments, which stay behind the gateway (unit 57). With visitorVoice 'off' the role is not given.
resource raVisitorSpeech 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (voiceOn) {
  name: guid(aif.id, principals.visitor, roleIds.cognitiveServicesSpeechUser)
  scope: aif
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.cognitiveServicesSpeechUser)
    principalId: principals.visitor
    principalType: 'ServicePrincipal'
  }
}

resource raStaffProject 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in [principals.agents, principals.workbench]: {
  name: guid(projStaff.id, p, roleIds.foundryUser)
  scope: projStaff
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.foundryUser)
    principalId: p
    principalType: 'ServicePrincipal'
  }
}]

resource raSafety 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in [principals.agents, principals.visitor]: {
  name: guid(cs.id, p, roleIds.cognitiveServicesUser)
  scope: cs
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.cognitiveServicesUser)
    principalId: p
    principalType: 'ServicePrincipal'
  }
}]

// ---------------------------------------------------------------- secrets, images, telemetry
resource raSecrets 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in appsWithImages: {
  name: guid(kv.id, p, roleIds.keyVaultSecretsUser)
  scope: kv
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.keyVaultSecretsUser)
    principalId: p
    principalType: 'ServicePrincipal'
  }
}]

resource raPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in appsWithImages: {
  name: guid(acr.id, p, roleIds.acrPull)
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.acrPull)
    principalId: p
    principalType: 'ServicePrincipal'
  }
}]

resource raTelemetry 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in everyone: {
  name: guid(appi.id, p, roleIds.monitoringMetricsPublisher)
  scope: appi
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.monitoringMetricsPublisher)
    principalId: p
    principalType: 'ServicePrincipal'
  }
}]

// the Workbench's operator board reads the guide's counts from the logs
resource raLogs 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(law.id, principals.workbench, roleIds.logAnalyticsReader)
  scope: law
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.logAnalyticsReader)
    principalId: principals.workbench
    principalType: 'ServicePrincipal'
  }
}

output ledgerRoleDefinitionId string = ledgerAppendOnly.id
