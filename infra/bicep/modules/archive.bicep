// archive.bicep - unit 43 (20 Oct 2026): layer 4 of the event store's protection, the EVENT ARCHIVE (ADR-001, ADR-007, docs/bcdr.md).
// The first three layers are on the Cosmos DB account itself (zone redundancy, continuous backup, the read copy). This one keeps a
// second, write-once copy of every event OUTSIDE the database and outside the primary region:
//   - the container 'event-archive' in the backup account (the recovery region, from regions.json - nothing regional is fixed here);
// a time-based retention policy with protected append writes: an append blob can only grow; no block can be changed or deleted
//     and no blob overwritten or deleted while it is retained (archiveRetentionDays). The policy starts UNLOCKED;
//   - the archiver's own identity (identities.bicep): it READS the event store (Cosmos DB Built-in Data Reader on 'events'), keeps its
//     place in 'leases' (Cosmos DB Built-in Data Contributor on 'leases' only) and WRITES the archive container only (Storage Blob
//     Data Contributor on 'event-archive', not on the account);
//   - optional and IRREVERSIBLE: lockPolicy locks the retention policy with a one-time deployment script, which runs under its own
//     identity, allowed on this one container. A locked policy can never be removed or shortened, and the storage account can no
//     longer be deleted while the container holds retained data.
// The functions that write and check the archive (src/functions/event_archive.py) run on the publishing sequence's Function app.
// Built-in data-plane role ids (Microsoft Learn, "Azure Cosmos DB for NoSQL data plane security reference", checked 20 Oct 2026):
// 00000000-0000-0000-0000-000000000001 = Cosmos DB Built-in Data Reader (readMetadata, items/read, executeQuery, readChangeFeed);
// 00000000-0000-0000-0000-000000000002 = Cosmos DB Built-in Data Contributor (roles.bicep uses it for the apps).
param location string
param tags object
param backupAccountName string
param cosmosAccountName string
@description('Principal id of the archiver identity (identities.bicep).')
param archiverPrincipalId string
@description('Days each archived blob is retained write-once (main.bicep: archiveRetentionDays).')
@minValue(1)
param retentionDays int = 365
@description('IRREVERSIBLE when true: locks the retention policy (main.bicep: archiveLockPolicy).')
param lockPolicy bool = false
@description('Resource id of the identity that locks the policy (only when lockPolicy).')
param lockIdentityId string = ''
@description('Principal id of that identity (only when lockPolicy).')
param lockPrincipalId string = ''
@description('Role definition ids resolved by name (roles.resolved.json).')
param roleIds object

var containerName = 'event-archive'

resource backup 'Microsoft.Storage/storageAccounts@2026-04-01' existing = {
  name: backupAccountName
}

resource backupBlob 'Microsoft.Storage/storageAccounts/blobServices@2026-04-01' existing = {
  parent: backup
  name: 'default'
}

resource archive 'Microsoft.Storage/storageAccounts/blobServices/containers@2026-04-01' = {
  parent: backupBlob
  name: containerName
  properties: { publicAccess: 'None' }
}

// Write-once: blobs can be created and appended to, never changed or deleted while retained. allowProtectedAppendWrites (append blobs)
// and allowProtectedAppendWritesAll (block blobs too) are mutually exclusive; the archiver writes append blobs only.
resource retention 'Microsoft.Storage/storageAccounts/blobServices/containers/immutabilityPolicies@2026-04-01' = {
  parent: archive
  name: 'default'
  properties: {
    immutabilityPeriodSinceCreationInDays: retentionDays
    allowProtectedAppendWrites: true
  }
}

resource cosmosAcc 'Microsoft.DocumentDB/databaseAccounts@2026-03-15' existing = {
  name: cosmosAccountName
}

// the change feed is read from 'events' (read only); the trigger's leases live in 'leases' (the only container it may write)
var cosmosGrants = [
  { role: '00000000-0000-0000-0000-000000000001', scope: '/dbs/museum/colls/events' }
  { role: '00000000-0000-0000-0000-000000000002', scope: '/dbs/museum/colls/leases' }
]
resource cosmosRa 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2026-03-15' = [for g in cosmosGrants: {
  parent: cosmosAcc
  name: guid(cosmosAcc.id, archiverPrincipalId, g.scope)
  properties: {
    roleDefinitionId: '${cosmosAcc.id}/sqlRoleDefinitions/${g.role}'
    principalId: archiverPrincipalId
    scope: '${cosmosAcc.id}${g.scope}'
  }
}]

// the archive container only - not the account, and nothing else in it
resource raArchive 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(archive.id, archiverPrincipalId, roleIds.storageBlobDataContributor)
  scope: archive
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.storageBlobDataContributor)
    principalId: archiverPrincipalId
    principalType: 'ServicePrincipal'
  }
}

// ---------------------------------------------------------------- the lock: IRREVERSIBLE, only when lockPolicy is true
// An immutability policy is locked by an action, not a property, so a deployment script runs it once. Its identity may manage this
// one container only. The script is idempotent: a policy already locked is left as it is. It retries while the role assignment
// propagates.
resource raLock 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (lockPolicy) {
  name: guid(archive.id, lockPrincipalId, roleIds.storageAccountContributor)
  scope: archive
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.storageAccountContributor)
    principalId: lockPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource lockScript 'Microsoft.Resources/deploymentScripts@2023-08-01' = if (lockPolicy) {
  name: 'lock-event-archive'
  location: location
  tags: tags
  kind: 'AzureCLI'
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${lockIdentityId}': {} }
  }
  properties: {
    azCliVersion: '2.67.0'
    timeout: 'PT30M'
    retentionInterval: 'PT1H'
    cleanupPreference: 'Always'
    environmentVariables: [
      { name: 'RG', value: resourceGroup().name }
      { name: 'ACCOUNT', value: backupAccountName }
      { name: 'CONTAINER', value: containerName }
    ]
    // one line, so the script runs the same whatever line endings the checkout gave this file
    scriptContent: join([
      'set -e'
      'for attempt in 1 2 3 4 5 6 7 8 9 10; do state=$(az storage container immutability-policy show -g "$RG" --account-name "$ACCOUNT" -c "$CONTAINER" --query state -o tsv 2>/dev/null) && break; sleep 30; done'
      'if [ "$state" = "Locked" ]; then echo already-locked; exit 0; fi'
      'etag=$(az storage container immutability-policy show -g "$RG" --account-name "$ACCOUNT" -c "$CONTAINER" --query etag -o tsv)'
      'az storage container immutability-policy lock -g "$RG" --account-name "$ACCOUNT" -c "$CONTAINER" --if-match "$etag" --output none'
      'echo locked'
    ], '; ')
  }
  dependsOn: [retention, raLock]
}

output containerName string = archive.name
