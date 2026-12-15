// storage.bicep - three accounts, all identity-only (shared keys off), TLS 1.2, no public network access:
//   images   the photographs and thumbnails (staff consultation copies): zone + geo redundant (GZRS; per region, see the sku), versioning, soft delete
// and point-in-time restore for blobs, change feed
//   func     the Functions host storage (Flex Consumption deployment package, Durable Functions queues and tables): ZRS
//   backup   the recovery copy, in the recovery region (same residency area; ADR-007, decision 9j): ZRS, versioning, a 30-day soft
//            delete; reached from the solution VNet through a cross-region private endpoint. It holds the write-once event archive
//            (archive.bicep, unit 43) and any export taken by hand ('event-exports'); no backup depends on a person's machine
param location string
param drLocation string
param tags object
param imagesName string
param funcName string
param backupName string
param peSubnetId string
param dnsZoneIds object
param workspaceId string
@description('Days a deleted or overwritten blob can be restored (soft delete; point-in-time restore is one day less).')
param retentionDays int = 30
@description('Zones in the primary region (main.bicep: from regions.json). Without zones: GRS/LRS instead of GZRS/ZRS.')
param zoneRedundant bool = true
@description('Zones in the recovery region (regions.json).')
param drZoneRedundant bool = true
@description('The primary region has an Azure pair (regions.json): geo-redundant storage replicates to the pair; a nonpaired region gets none.')
param geoRedundant bool = true

var common = {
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

resource images 'Microsoft.Storage/storageAccounts@2026-04-01' = {
  name: imagesName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: zoneRedundant ? (geoRedundant ? 'Standard_GZRS' : 'Standard_ZRS') : (geoRedundant ? 'Standard_GRS' : 'Standard_LRS') }
  properties: union(common, { accessTier: 'Hot' })
}

resource imagesBlob 'Microsoft.Storage/storageAccounts/blobServices@2026-04-01' = {
  parent: images
  name: 'default'
  properties: {
    isVersioningEnabled: true
    changeFeed: { enabled: true, retentionInDays: retentionDays }
    deleteRetentionPolicy: { enabled: true, days: retentionDays }
    containerDeleteRetentionPolicy: { enabled: true, days: retentionDays }
    restorePolicy: { enabled: true, days: retentionDays - 1 }
  }
}

resource imagesContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2026-04-01' = {
  parent: imagesBlob
  name: 'images'
  properties: { publicAccess: 'None' }
}

resource func 'Microsoft.Storage/storageAccounts@2026-04-01' = {
  name: funcName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: zoneRedundant ? 'Standard_ZRS' : 'Standard_LRS' }
  properties: common
}

resource funcBlob 'Microsoft.Storage/storageAccounts/blobServices@2026-04-01' = {
  parent: func
  name: 'default'
  properties: {
    deleteRetentionPolicy: { enabled: true, days: 7 }
  }
}

resource funcDeploy 'Microsoft.Storage/storageAccounts/blobServices/containers@2026-04-01' = {
  parent: funcBlob
  name: 'app-package'
  properties: { publicAccess: 'None' }
}

resource backup 'Microsoft.Storage/storageAccounts@2026-04-01' = {
  name: backupName
  location: drLocation
  tags: tags
  kind: 'StorageV2'
  sku: { name: drZoneRedundant ? 'Standard_ZRS' : 'Standard_LRS' }
  properties: union(common, { accessTier: 'Cool' })
}

resource backupBlob 'Microsoft.Storage/storageAccounts/blobServices@2026-04-01' = {
  parent: backup
  name: 'default'
  properties: {
    isVersioningEnabled: true
    deleteRetentionPolicy: { enabled: true, days: retentionDays }
    containerDeleteRetentionPolicy: { enabled: true, days: retentionDays }
  }
}

resource backupContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2026-04-01' = {
  parent: backupBlob
  name: 'event-exports'
  properties: { publicAccess: 'None' }
}

var endpoints = [
  { account: images.id, name: images.name, group: 'blob' }
  { account: func.id, name: func.name, group: 'blob' }
  { account: func.id, name: func.name, group: 'queue' }
  { account: func.id, name: func.name, group: 'table' }
  { account: backup.id, name: backup.name, group: 'blob' }
]

module pes 'pe.bicep' = [for e in endpoints: {
  name: 'pe-${e.group}-${e.name}'
  params: {
    location: location
    tags: tags
    name: 'pe-${e.group}-${e.name}'
    subnetId: peSubnetId
    targetId: e.account
    groupId: e.group
    dnsZoneIds: [dnsZoneIds[e.group]]
  }
}]

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource diagImages 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: imagesBlob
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

#disable-next-line use-recent-api-versions
resource diagBackup 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: backupBlob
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

#disable-next-line use-recent-api-versions
resource diagFunc 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: funcBlob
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

output imagesAccountName string = images.name
output imagesBlobEndpoint string = images.properties.primaryEndpoints.blob
output funcAccountName string = func.name
output backupAccountName string = backup.name
output backupBlobEndpoint string = backup.properties.primaryEndpoints.blob
