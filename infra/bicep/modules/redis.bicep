// redis.bicep - the guide's answer cache (ADR-014): Azure Managed Redis, Balanced, high availability on (zone-redundant where the
// region has zones), RediSearch for the vector lookup, Entra ID access only (access keys off), no public network access.
param location string
param tags object
param name string
param peSubnetId string
param dnsZoneId string
param workspaceId string
@description('Principals (object ids) given the default data access policy - the visitor guide only.')
param readerPrincipalIds array
@description('SKU: Balanced_B1 or larger keeps high availability (B0 is the demo size).')
param skuName string = 'Balanced_B1'

resource cluster 'Microsoft.Cache/redisEnterprise@2025-07-01' = {
  name: name
  location: location
  tags: tags
  sku: { name: skuName }
  properties: {
    highAvailability: 'Enabled'
    minimumTlsVersion: '1.2'
    publicNetworkAccess: 'Disabled'
    encryption: {}
  }
}

resource database 'Microsoft.Cache/redisEnterprise/databases@2025-07-01' = {
  parent: cluster
  name: 'default'
  properties: {
    clientProtocol: 'Encrypted'
    port: 10000
    clusteringPolicy: 'EnterpriseCluster'
    evictionPolicy: 'NoEviction'
    accessKeysAuthentication: 'Disabled'
    modules: [
      { name: 'RediSearch' }
    ]
  }
}

resource access 'Microsoft.Cache/redisEnterprise/databases/accessPolicyAssignments@2025-07-01' = [for (p, i) in readerPrincipalIds: {
  parent: database
  name: 'guide${i}'
  properties: {
    accessPolicyName: 'default'
    user: { objectId: p }
  }
}]

module pe 'pe.bicep' = {
  name: 'pe-${name}'
  params: {
    location: location
    tags: tags
    name: 'pe-${name}'
    subnetId: peSubnetId
    targetId: cluster.id
    groupId: 'redisEnterprise'
    dnsZoneIds: [dnsZoneId]
  }
}

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: cluster
  properties: {
    workspaceId: workspaceId
    metrics: [
      { category: 'AllMetrics', enabled: true }
    ]
  }
}

output endpoint string = '${cluster.properties.hostName}:10000'
