// registry.bicep - the images' registry: Premium (private endpoint, zone redundancy), admin user off (identity pull only - closed
// in the demo on 29 Sept), no public network access; CI pushes through a runner inside the network or a trusted-services task.
param location string
param tags object
param name string
param peSubnetId string
param dnsZoneId string
param workspaceId string
@description('Zone redundancy (main.bicep: from regions.json - a region without zones gets none).')
param zoneRedundant bool = true

resource acr 'Microsoft.ContainerRegistry/registries@2025-11-01' = {
  name: name
  location: location
  tags: tags
  sku: { name: 'Premium' }
  properties: {
    adminUserEnabled: false
    publicNetworkAccess: 'Disabled'
    networkRuleBypassOptions: 'AzureServices'
    zoneRedundancy: zoneRedundant ? 'Enabled' : 'Disabled'
    // anonymous pull: off (the default; the property needs an API version newer than 2023-07-01)
    policies: {
      retentionPolicy: { days: 30, status: 'enabled' }
    }
  }
}

module pe 'pe.bicep' = {
  name: 'pe-${name}'
  params: {
    location: location
    tags: tags
    name: 'pe-${name}'
    subnetId: peSubnetId
    targetId: acr.id
    groupId: 'registry'
    dnsZoneIds: [dnsZoneId]
  }
}

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: acr
  properties: {
    workspaceId: workspaceId
    logs: [
      { categoryGroup: 'audit', enabled: true }
    ]
    metrics: [
      { category: 'AllMetrics', enabled: true }
    ]
  }
}

output name string = acr.name
output loginServer string = acr.properties.loginServer
