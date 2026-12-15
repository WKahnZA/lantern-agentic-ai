// locks.bicep - unit 43 (20 Oct 2026): CanNotDelete locks on the three accounts that hold the data (main.bicep: deleteLocks, on by
// default) - the event store (Cosmos DB), the photographs (images) and the recovery copy (backup, which holds the event archive).
// A lock stops the account being deleted through Azure Resource Manager, by mistake or by a script; it does not stop data writes or
// data deletes inside the account - those are covered by continuous backup, soft delete, versioning and the archive's retention.
// To delete an account on purpose, an Owner (or a User Access Administrator) removes the lock first.
param cosmosAccountName string
param imagesAccountName string
param backupAccountName string

resource cosmosAcc 'Microsoft.DocumentDB/databaseAccounts@2026-03-15' existing = { name: cosmosAccountName }
resource images 'Microsoft.Storage/storageAccounts@2026-04-01' existing = { name: imagesAccountName }
resource backup 'Microsoft.Storage/storageAccounts@2026-04-01' existing = { name: backupAccountName }

resource lockCosmos 'Microsoft.Authorization/locks@2020-05-01' = {
  name: 'do-not-delete'
  scope: cosmosAcc
  properties: {
    level: 'CanNotDelete'
    notes: 'The event store: the record of every decision (unit 43). Remove this lock before deleting the account on purpose.'
  }
}

resource lockImages 'Microsoft.Authorization/locks@2020-05-01' = {
  name: 'do-not-delete'
  scope: images
  properties: {
    level: 'CanNotDelete'
    notes: 'The photographs and their versions (unit 43). Remove this lock before deleting the account on purpose.'
  }
}

resource lockBackup 'Microsoft.Authorization/locks@2020-05-01' = {
  name: 'do-not-delete'
  scope: backup
  properties: {
    level: 'CanNotDelete'
    notes: 'The recovery copy and the write-once event archive (unit 43). Remove this lock before deleting the account on purpose.'
  }
}
