// functions.bicep - the publishing sequence (ADR-004, Durable Functions) on Flex Consumption: VNet integration, its own identity
// for everything (host storage, deployment package, Application Insights, Cosmos DB, Search), no public network access (a private
// endpoint only; its HTTP routes are for operators inside the network).
param location string
param tags object
param planName string
param name string
param storageAccountName string
param subnetId string
param identityId string
param identityClientId string
@description('Further user-assigned identities on the app, as { <resource id>: {} } (unit 43: the event archiver, with eventArchive). Each trigger or client names the one it uses.')
param extraIdentities object = {}
param appInsightsConnectionString string
param maximumInstanceCount int
@description('Memory of each Flex Consumption instance, in MB (main.bicep: scale.functions.instanceMemoryMB, 2048 if absent).')
@allowed([512, 2048, 4096])
param instanceMemoryMB int = 2048
param workspaceId string
@description('App settings of the publishing sequence (endpoints, database, index).')
param settings object
param peSubnetId string = ''
param sitesDnsZoneId string = ''

resource stg 'Microsoft.Storage/storageAccounts@2026-04-01' existing = {
  name: storageAccountName
}

resource plan 'Microsoft.Web/serverfarms@2025-03-01' = {
  name: planName
  location: location
  tags: tags
  kind: 'functionapp'
  sku: {
    name: 'FC1'
    tier: 'FlexConsumption'
  }
  properties: {
    reserved: true
  }
}

var baseSettings = [
  { name: 'AzureWebJobsStorage__accountName', value: stg.name }
  { name: 'AzureWebJobsStorage__credential', value: 'managedidentity' }
  { name: 'AzureWebJobsStorage__clientId', value: identityClientId }
  { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
  { name: 'APPLICATIONINSIGHTS_AUTHENTICATION_STRING', value: 'ClientId=${identityClientId};Authorization=AAD' }
  { name: 'AZURE_CLIENT_ID', value: identityClientId }
]

resource site 'Microsoft.Web/sites@2025-03-01' = {
  name: name
  location: location
  tags: tags
  kind: 'functionapp,linux'
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: union({ '${identityId}': {} }, extraIdentities)
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    publicNetworkAccess: 'Disabled'
    virtualNetworkSubnetId: subnetId
    functionAppConfig: {
      deployment: {
        storage: {
          type: 'blobContainer'
          value: '${stg.properties.primaryEndpoints.blob}app-package'
          authentication: {
            type: 'UserAssignedIdentity'
            userAssignedIdentityResourceId: identityId
          }
        }
      }
      scaleAndConcurrency: {
        maximumInstanceCount: maximumInstanceCount
        instanceMemoryMB: instanceMemoryMB
      }
      runtime: {
        name: 'python'
        version: '3.12'
      }
    }
    siteConfig: {
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: concat(baseSettings, map(items(settings), s => { name: s.key, value: s.value }))
    }
  }
}

module pe 'pe.bicep' = if (!empty(peSubnetId)) {
  name: 'pe-${name}'
  params: {
    location: location
    tags: tags
    name: 'pe-${name}'
    subnetId: peSubnetId
    targetId: site.id
    groupId: 'sites'
    dnsZoneIds: [sitesDnsZoneId]
  }
}

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: site
  properties: {
    workspaceId: workspaceId
    logs: [
      { category: 'FunctionAppLogs', enabled: true }
    ]
    metrics: [
      { category: 'AllMetrics', enabled: true }
    ]
  }
}

output name string = site.name
