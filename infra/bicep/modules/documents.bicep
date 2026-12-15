// documents.bicep - unit 48 (20 Oct 2026): the signed agreements of loans and partnerships (Workbench v5.41.3, docs/loan-agreements.md).
// Never deployed to the demo: the demo's one step is infra/loan-documents.ps1. An account of its own, for two reasons:
// write-once retention (immutable storage) cannot be used on an account with point-in-time restore, which the images account has;
//   - the images account's one lifecycle policy belongs to the bulk intake (intake.bicep): no rule written for batches may ever reach a contract.
// The account: identity only (shared keys off, Entra by default), no public network access (a private endpoint), TLS 1.2, nothing
// anonymous; the same redundancy as the images account (zones and the region's pair come from regions.json through main.bicep - nothing
// regional is fixed here); versioning, soft delete for blobs and containers, the change feed and the audit logs; a CanNotDelete lock.
// The container 'documents' is private. The Workbench's identity may write and read it, and nothing else in the account. No search
// indexer reads this account.
// Malware scanning on upload: Microsoft Defender for Storage on this account when the StorageAccounts plan is on (main.bicep:
// defenderPlans). Results are written as blob index tags. The Workbench cannot read index tags (Storage Blob Data Contributor has no
// tags/read): the response is Defender's alert to the security team, and the portal option that soft-deletes a malicious blob - the
// Workbench then shows the file as no longer in storage.
// Retention: retentionYears (main.bicep: contractRetentionYears, 10 by default - the museum's setting). With immutability, a time-based
// retention policy for that many years on the container, deployed UNLOCKED: it can still be shortened or removed while the museum
// confirms it. Locking it is a person's irreversible step (az storage container immutability-policy lock), never this template's.
param location string
param tags object
param name string
param peSubnetId string
param dnsZoneIds object
param workspaceId string
@description('Principal id of the Workbench identity (identities.bicep): Storage Blob Data Contributor on the documents container only.')
param workbenchPrincipalId string
@description('Role definition ids resolved by name (roles.resolved.json).')
param roleIds object
@description('Zones in the primary region (main.bicep: from regions.json). Without zones: GRS or LRS instead of GZRS or ZRS.')
param zoneRedundant bool = true
@description('The primary region has an Azure pair (regions.json): geo-redundant storage replicates to the pair; a nonpaired region gets none.')
param geoRedundant bool = true
@description('Days a deleted or overwritten blob, or a deleted container, can be restored (soft delete); the change feed is kept as long.')
@minValue(1)
@maxValue(365)
param retentionDays int = 30
@description('Years a signed agreement is kept - the museum\'s setting (main.bicep: contractRetentionYears).')
@minValue(1)
@maxValue(100)
param retentionYears int = 10
@description('Write-once retention for retentionYears on the documents container, deployed unlocked (main.bicep: contractImmutability).')
param immutability bool = false
@description('Defender for Storage malware scanning on upload (main.bicep: when the StorageAccounts plan is in defenderPlans).')
param malwareScanning bool = true
@description('Malware scanning: gigabytes scanned a month at most - the cost cap (main.bicep: documentsScanCapGBPerMonth).')
@minValue(1)
param scanCapGBPerMonth int = 10
@description('A CanNotDelete lock on the account (main.bicep: deleteLocks).')
param deleteLock bool = true

var containerName = 'documents'
// The term in days: 365 a year, plus one for each 29 February the term can hold.
var wormDays = retentionYears * 365 + (retentionYears + 3) / 4

resource account 'Microsoft.Storage/storageAccounts@2026-04-01' = {
  name: name
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: zoneRedundant ? (geoRedundant ? 'Standard_GZRS' : 'Standard_ZRS') : (geoRedundant ? 'Standard_GRS' : 'Standard_LRS') }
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

// No restorePolicy: point-in-time restore cannot be combined with write-once retention.
resource blob 'Microsoft.Storage/storageAccounts/blobServices@2026-04-01' = {
  parent: account
  name: 'default'
  properties: {
    isVersioningEnabled: true
    changeFeed: { enabled: true, retentionInDays: retentionDays }
    deleteRetentionPolicy: { enabled: true, days: retentionDays }
    containerDeleteRetentionPolicy: { enabled: true, days: retentionDays }
  }
}

resource container 'Microsoft.Storage/storageAccounts/blobServices/containers@2026-04-01' = {
  parent: blob
  name: containerName
  properties: { publicAccess: 'None' }
}

// Write-once: an agreement can be added, never changed or deleted while it is retained. Block blobs only, so no append writes.
resource worm 'Microsoft.Storage/storageAccounts/blobServices/containers/immutabilityPolicies@2026-04-01' = if (immutability) {
  parent: container
  name: 'default'
  properties: {
    immutabilityPeriodSinceCreationInDays: wormDays
    allowProtectedAppendWrites: false
  }
}

resource raWorkbench 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(container.id, workbenchPrincipalId, roleIds.storageBlobDataContributor)
  scope: container
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.storageBlobDataContributor)
    principalId: workbenchPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource scan 'Microsoft.Security/defenderForStorageSettings@2025-06-01' = if (malwareScanning) {
  name: 'current'
  scope: account
  properties: {
    isEnabled: true
    malwareScanning: {
      onUpload: {
        isEnabled: true
        capGBPerMonth: scanCapGBPerMonth
      }
      blobScanResultsOptions: 'blobIndexTags'
    }
    sensitiveDataDiscovery: {
      isEnabled: true
    }
    overrideSubscriptionLevelSettings: true
  }
}

resource lock 'Microsoft.Authorization/locks@2020-05-01' = if (deleteLock) {
  name: 'do-not-delete'
  scope: account
  properties: {
    level: 'CanNotDelete'
    notes: 'The signed loan and partnership agreements (unit 48). Remove this lock before deleting the account on purpose.'
  }
}

module pe 'pe.bicep' = {
  name: 'pe-blob-${name}'
  params: {
    location: location
    tags: tags
    name: 'pe-blob-${name}'
    subnetId: peSubnetId
    targetId: account.id
    groupId: 'blob'
    dnsZoneIds: [dnsZoneIds.blob]
  }
}

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: blob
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

output accountName string = account.name
output blobEndpoint string = account.properties.primaryEndpoints.blob
