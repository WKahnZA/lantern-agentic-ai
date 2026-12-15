// agentservice.bicep - unit 57 (21 Oct 2026; Alex 18:55, "C: production only"): Foundry Agent Service for the STAFF project, where
// Folio, Trace and Maquette run as Foundry agents in production. The demo keeps today's split (ADR-005, amendment of 21 Oct 2026).
// Never deployed to the demo.
//   1. The standard agent setup (GDPR, Alex 19:01): the agents' state stays in the museum's own resources in the deployment's
//      region - conversations, messages, agent definitions and run state in its Cosmos DB account (the database enterprise_memory, which
// the service creates), files in a storage account of their own (this module), vector stores in the RESEARCH search service (staff
// only, never the public one). Declared through the project's capability host, which cannot be updated once set (the project would
//      have to be recreated): so it is in the templates from the start. The project's own identity gets the roles Microsoft's
//      standard-setup samples give it, on these three resources only.
//   2. The gateway connection: a project connection of category ApiManagement. An agent registered with the model
//      '<connection>/<deployment>' (FOUNDRY_MODEL_CONNECTION at registration: folio_agent.py, trace_agent.py, maquette_agent.py) has its
//      model calls routed through API Management. Before the AI Gateway is in force it targets the gateway's own 'models' API with the
//      staff key, so the per-key cap applies; once the portal step is done (main.bicep: aiGatewayUrls and aiGatewayKeys), the staff
//      project's AI Gateway URL with that project's key. [to confirm] Microsoft Learn does not say that the AI Gateway's per-project
//      limit applies to calls arriving through such a connection: the first run reads it from the gateway's own logs (STEPS) before
// any document says so.
param location string
param tags object
@description('The Foundry resource (foundry.bicep).')
param foundryName string
@description('The staff project (foundry.bicep): its name and its system-assigned identity.')
param staffProjectName string
param staffProjectPrincipalId string
@description('The account\'s capability host (foundry.bicep). The project\'s has the same name and comes after it.')
param accountCapabilityHostName string
@description('The event store\'s Cosmos DB account: the agents\' state goes to a database of its own there (enterprise_memory).')
param cosmosAccountName string
@description('The RESEARCH search service (staff only): the agents\' vector stores.')
param searchName string
param searchEndpoint string
@description('The agents\' file storage account, created here (main.bicep: names.stAgent).')
param storageName string
@description('Zones in the region (regions.json through main.bicep): ZRS with zones, LRS without.')
param zoneRedundant bool = true
param peSubnetId string
param dnsZoneIds object
param workspaceId string
@description('Role definition ids resolved by name (roles.resolved.json).')
param roleIds object
@description('API Management (apim.bicep): its name, its gateway URL and the staff key\'s subscription - the connection before the AI Gateway.')
param apimName string
param gatewayUrl string
param staffSubscriptionName string = 'caller-agents'
@description('Unit 57: the AI Gateway is in force (main.bicep: the portal step done, aiGatewayUrls and aiGatewayKeys set).')
param throughAiGateway bool = false
@description('The staff project\'s AI Gateway URL from the Foundry portal (main.bicep: aiGatewayUrls.staff).')
param aiGatewayStaffUrl string = ''
@secure()
@description('The staff project\'s AI Gateway key from the Foundry portal (main.bicep: aiGatewayKeys.staff). Never an output.')
param aiGatewayStaffKey string = ''
@description('The gateway connection\'s name: an agent\'s model is "<this name>/<deployment>".')
param connectionName string = 'models-gateway'
@description('API version of the model calls through the connection (the code\'s AZURE_OPENAI_API_VERSION default).')
param inferenceApiVersion string = '2024-10-21'

var connections = {
  threads: 'agent-threads'
  files: 'agent-files'
  vectors: 'agent-vectors'
}

resource aif 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: foundryName
}

resource staff 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' existing = {
  parent: aif
  name: staffProjectName
}

resource cosmosAcc 'Microsoft.DocumentDB/databaseAccounts@2026-03-15' existing = {
  name: cosmosAccountName
}

resource search 'Microsoft.Search/searchServices@2025-05-01' existing = {
  name: searchName
}

resource apim 'Microsoft.ApiManagement/service@2024-05-01' existing = {
  name: apimName
}

resource staffKey 'Microsoft.ApiManagement/service/subscriptions@2024-05-01' existing = {
  parent: apim
  name: staffSubscriptionName
}

// ---------------------------------------------------------------- the agents' files: an account of their own
resource files 'Microsoft.Storage/storageAccounts@2026-04-01' = {
  name: storageName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: zoneRedundant ? 'Standard_ZRS' : 'Standard_LRS' }
  properties: {
    accessTier: 'Hot'
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    publicNetworkAccess: 'Disabled'
    supportsHttpsTrafficOnly: true
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'AzureServices'
    }
  }
}

resource filesBlob 'Microsoft.Storage/storageAccounts/blobServices@2026-04-01' = {
  parent: files
  name: 'default'
  properties: {}
}

module pe 'pe.bicep' = {
  name: 'pe-blob-${storageName}'
  params: {
    location: location
    tags: tags
    name: 'pe-blob-${storageName}'
    subnetId: peSubnetId
    targetId: files.id
    groupId: 'blob'
    dnsZoneIds: [dnsZoneIds.blob]
  }
}

// ---------------------------------------------------------------- the standard setup's connections (the project's identity, no key)
// The connections' API version is the one Microsoft's samples create these categories with (README section 8: the one preview
// version besides diagnostic settings - the GA versions' reference lists no ApiManagement category).
resource connThreads 'Microsoft.CognitiveServices/accounts/projects/connections@2025-04-01-preview' = {
  parent: staff
  name: connections.threads
  properties: {
    category: 'CosmosDb'
    target: cosmosAcc.properties.documentEndpoint
    authType: 'AAD'
    isSharedToAll: false
    metadata: {
      ApiType: 'Azure'
      ResourceId: cosmosAcc.id
      location: cosmosAcc.location
    }
  }
}

resource connFiles 'Microsoft.CognitiveServices/accounts/projects/connections@2025-04-01-preview' = {
  parent: staff
  name: connections.files
  properties: {
    category: 'AzureStorageAccount'
    target: files.properties.primaryEndpoints.blob
    authType: 'AAD'
    isSharedToAll: false
    metadata: {
      ApiType: 'Azure'
      ResourceId: files.id
      location: location
    }
  }
}

resource connVectors 'Microsoft.CognitiveServices/accounts/projects/connections@2025-04-01-preview' = {
  parent: staff
  name: connections.vectors
  properties: {
    category: 'CognitiveSearch'
    target: searchEndpoint
    authType: 'AAD'
    isSharedToAll: false
    metadata: {
      ApiType: 'Azure'
      ResourceId: search.id
      location: search.location
    }
  }
}

// ---------------------------------------------------------------- the gateway connection (the agents' model calls)
// Before the AI Gateway: the gateway's own 'models' API with the staff key - counted on the staff counter, as every staff call.
resource connGateway 'Microsoft.CognitiveServices/accounts/projects/connections@2025-04-01-preview' = if (!throughAiGateway) {
  parent: staff
  name: connectionName
  properties: {
    category: 'ApiManagement'
    target: '${gatewayUrl}/models/openai'
    authType: 'ApiKey'
    isSharedToAll: false
    credentials: {
      key: staffKey.listSecrets().primaryKey
    }
    metadata: {
      deploymentInPath: 'true'
      inferenceAPIVersion: inferenceApiVersion
    }
  }
}

// With the AI Gateway in force: the staff project's own gateway URL and key (the per-key subscriptions are then suspended).
resource connAiGateway 'Microsoft.CognitiveServices/accounts/projects/connections@2025-04-01-preview' = if (throughAiGateway) {
  parent: staff
  name: connectionName
  properties: {
    category: 'ApiManagement'
    target: '${aiGatewayStaffUrl}/openai'
    authType: 'ApiKey'
    isSharedToAll: false
    credentials: {
      key: aiGatewayStaffKey
    }
    metadata: {
      deploymentInPath: 'true'
      inferenceAPIVersion: inferenceApiVersion
    }
  }
}

// ---------------------------------------------------------------- the project's identity on the three resources (before the capability host)
resource raCosmos 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(cosmosAcc.id, staffProjectPrincipalId, roleIds.cosmosDbOperator)
  scope: cosmosAcc
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.cosmosDbOperator)
    principalId: staffProjectPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource raFiles 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(files.id, staffProjectPrincipalId, roleIds.storageBlobDataOwner)
  scope: files
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.storageBlobDataOwner)
    principalId: staffProjectPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource raSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for r in [roleIds.searchIndexDataContributor, roleIds.searchServiceContributor]: {
  name: guid(search.id, staffProjectPrincipalId, r)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', r)
    principalId: staffProjectPrincipalId
    principalType: 'ServicePrincipal'
  }
}]

// ---------------------------------------------------------------- the project's capability host: where the agents' state goes
resource capHost 'Microsoft.CognitiveServices/accounts/projects/capabilityHosts@2025-06-01' = {
  parent: staff
  name: accountCapabilityHostName
  properties: {
    threadStorageConnections: [connThreads.name]
    storageConnections: [connFiles.name]
    vectorStoreConnections: [connVectors.name]
  }
  dependsOn: [raCosmos, raFiles, raSearch]
}

// The state database exists once the capability host has made it: the project's identity reads and writes it, and nothing else in the
// event store's account (the built-in Cosmos DB Data Contributor, scoped to enterprise_memory).
resource raState 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2026-03-15' = {
  parent: cosmosAcc
  name: guid(cosmosAcc.id, staffProjectPrincipalId, 'enterprise_memory')
  properties: {
    roleDefinitionId: '${cosmosAcc.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000002'
    principalId: staffProjectPrincipalId
    scope: '${cosmosAcc.id}/dbs/enterprise_memory'
  }
  dependsOn: [capHost]
}

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: filesBlob
  properties: {
    workspaceId: workspaceId
    logs: [
      { categoryGroup: 'audit', enabled: true }
    ]
    metrics: [
      { category: 'Transaction', enabled: true }
    ]
  }
}

output modelConnection string = connectionName
output filesAccountName string = files.name
