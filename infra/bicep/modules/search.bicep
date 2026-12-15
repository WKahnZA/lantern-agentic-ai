// search.bicep - the two-index grounding boundary (ADR-003): PUBLIC (published works only; the guide's only source) and RESEARCH
// (every record, staff only) are two separate services, not two indexes on one. Keys off (Entra RBAC only), semantic ranker on,
// private endpoints only, 2+ replicas each for the availability SLA (3 for read-write; the saga writes PUBLIC in the background).
param location string
param tags object
param publicName string
param researchName string
param sku string
param publicReplicas int
param researchReplicas int
@description('Partitions per service (main.bicep: search.partitions, 1 if absent).')
@minValue(1)
param partitions int = 1
param peSubnetId string
param dnsZoneId string
param workspaceId string

var services = [
  { name: publicName, replicas: publicReplicas }
  { name: researchName, replicas: researchReplicas }
]

resource srch 'Microsoft.Search/searchServices@2025-05-01' = [for s in services: {
  name: s.name
  location: location
  tags: tags
  sku: { name: sku }
  properties: {
    replicaCount: s.replicas
    partitionCount: partitions
    hostingMode: 'Default'
    disableLocalAuth: true
    publicNetworkAccess: 'disabled'
    semanticSearch: 'standard'
    networkRuleSet: {
      ipRules: []
    }
  }
}]

module pes 'pe.bicep' = [for (s, i) in services: {
  name: 'pe-${s.name}'
  params: {
    location: location
    tags: tags
    name: 'pe-${s.name}'
    subnetId: peSubnetId
    targetId: srch[i].id
    groupId: 'searchService'
    dnsZoneIds: [dnsZoneId]
  }
}]

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = [for (s, i) in services: {
  name: 'to-log-analytics'
  scope: srch[i]
  properties: {
    workspaceId: workspaceId
    logs: [
      { categoryGroup: 'allLogs', enabled: true }
    ]
    metrics: [
      { category: 'AllMetrics', enabled: true }
    ]
  }
}]

output publicName string = srch[0].name
output researchName string = srch[1].name
output publicEndpoint string = 'https://${srch[0].name}.search.windows.net'
output researchEndpoint string = 'https://${srch[1].name}.search.windows.net'
