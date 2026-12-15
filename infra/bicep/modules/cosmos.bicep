// cosmos.bicep - the event store (ADR-001/004): Cosmos DB for NoSQL, zone-redundant where the region has zones, an optional read
// copy in the partner region (readCopy, off by default), continuous backup (point-in-time restore,
// 30 days), keys off (Entra RBAC only), no public network access. Database 'museum'; the append-only event ledger 'events'
// (partition /objectId); 'sources' (unit 14: the research sources a curator adds); 'visitor-events' (the guide's counters, 30-day TTL);
// 'leases' (, with the event archive: the change-feed trigger's place; partition /id, as the trigger requires; it cannot be
// created by the trigger itself when it signs in with an identity).
// Provisioned autoscale, not serverless: serverless has no zone redundancy and caps a container's size - the demo's choice
// (environment.md section 3) is a cost choice, recorded as a deviation.
param location string
param tags object
param name string
param peSubnetId string
param dnsZoneId string
param workspaceId string
@description('Autoscale maximum RU/s of the shared database throughput.')
param maxThroughput int = 4000
@description('Zone redundancy in the primary region (main.bicep: from regions.json - a region without zones gets none).')
param zoneRedundant bool = true
@description('Read copy: a read-only second region with automatic failover (main.bicep: cosmosReadCopy, off by default).')
param readCopy bool = false
@description('Region of the read copy (main.bicep: the recovery region unless cosmosReadRegion is set).')
param readRegion string = ''
@description('Zone redundancy in the read region (regions.json).')
param readZoneRedundant bool = true
@description('The leases container the event archive\'s change-feed trigger keeps its place in (main.bicep: eventArchive; unit 43).')
param leases bool = false
@description('Continuous backup window (main.bicep: cosmosBackupTier).')
@allowed(['Continuous30Days', 'Continuous7Days'])
param backupTier string = 'Continuous30Days'

// Failover priority 0 = the write region; 1 = the read copy, which Azure promotes on a regional outage (automatic failover).
var primaryRegion = [
  {
    locationName: location
    failoverPriority: 0
    isZoneRedundant: zoneRedundant
  }
]
var readCopyRegion = readCopy ? [
  {
    locationName: readRegion
    failoverPriority: 1
    isZoneRedundant: readZoneRedundant
  }
] : []

resource account 'Microsoft.DocumentDB/databaseAccounts@2026-03-15' = {
  name: name
  location: location
  tags: tags
  kind: 'GlobalDocumentDB'
  properties: {
    databaseAccountOfferType: 'Standard'
    locations: concat(primaryRegion, readCopyRegion)
    consistencyPolicy: {
      defaultConsistencyLevel: 'Session'
    }
    backupPolicy: {
      type: 'Continuous'
      continuousModeProperties: {
        tier: backupTier
      }
    }
    disableLocalAuth: true
    disableKeyBasedMetadataWriteAccess: true
    publicNetworkAccess: 'Disabled'
    minimalTlsVersion: 'Tls12'
    enableAutomaticFailover: readCopy
  }
}

resource db 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2026-03-15' = {
  parent: account
  name: 'museum'
  properties: {
    resource: { id: 'museum' }
    options: {
      autoscaleSettings: { maxThroughput: maxThroughput }
    }
  }
}

// partition keys and TTL as the code writes them (the leases container as the Functions trigger requires): events and sources are event streams keyed by objectId (main.py
// write_source_event); visitor-events is keyed by answerId with a 30-day TTL (data/create_visitor_events.py - GDPR: gone in a month)
var containers = concat([
  { name: 'events', pk: '/objectId', ttl: -2 }
  { name: 'sources', pk: '/objectId', ttl: -2 }
  { name: 'visitor-events', pk: '/answerId', ttl: 2592000 }
], leases ? [
  { name: 'leases', pk: '/id', ttl: -2 }
] : [])

resource cont 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2026-03-15' = [for c in containers: {
  parent: db
  name: c.name
  properties: {
    resource: {
      id: c.name
      partitionKey: {
        paths: [c.pk]
        kind: 'Hash'
      }
      defaultTtl: c.ttl == -2 ? null : c.ttl
    }
  }
}]

module pe 'pe.bicep' = {
  name: 'pe-${name}'
  params: {
    location: location
    tags: tags
    name: 'pe-${name}'
    subnetId: peSubnetId
    targetId: account.id
    groupId: 'Sql'
    dnsZoneIds: [dnsZoneId]
  }
}

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
// allLogs includes DataPlaneRequests, and 'Dedicated' (resource-specific) writes them to the table CDBDataPlaneRequests: the event
// store's delete alert reads it (alerts.bicep, 24b part G). Keep both.
#disable-next-line use-recent-api-versions
resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: account
  properties: {
    workspaceId: workspaceId
    logAnalyticsDestinationType: 'Dedicated'
    logs: [
      { categoryGroup: 'allLogs', enabled: true }
    ]
    metrics: [
      { category: 'Requests', enabled: true }
    ]
  }
}

output name string = account.name
output endpoint string = account.properties.documentEndpoint
