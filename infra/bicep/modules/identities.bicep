// identities.bicep - one user-assigned identity per kind of work (ADR-007). Target state (environment.md section 5): the
// Workbench gets its own identity instead of borrowing the agent host's, so "a person decides" is also enforced by permission.
param location string
param tags object
@description('Names keyed by the kind of work: agents, workbench, visitor, saga; archiver and archiveLock (unit 43); intake (unit 46).')
param names object
@description('The event archive (main.bicep: eventArchive): the archiver gets its own identity (unit 43).')
param archiver bool = false
@description('The archive\'s lock (main.bicep: archiveLockPolicy): a separate identity runs it once (unit 43).')
param archiveLock bool = false

resource agents 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = {
  name: names.agents
  location: location
  tags: tags
}

resource workbench 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = {
  name: names.workbench
  location: location
  tags: tags
}

resource visitor 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = {
  name: names.visitor
  location: location
  tags: tags
}

resource saga 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = {
  name: names.saga
  location: location
  tags: tags
}

// unit 43: the event archive's own identity - it reads the event store and writes the archive container, nothing else (archive.bicep)
resource arch 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = if (archiver) {
  name: names.archiver
  location: location
  tags: tags
}

// unit 46: the bulk intake jobs' own identity - it writes the event store's 'events', the images and intake containers, and calls
// Content Safety; nothing else (intake.bicep)
resource intake 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = {
  name: names.intake
  location: location
  tags: tags
}

// unit 43: the identity that locks the archive's retention policy, once (archive.bicep); it may manage that one container only
resource archLock 'Microsoft.ManagedIdentity/userAssignedIdentities@2024-11-30' = if (archiver && archiveLock) {
  name: names.archiveLock
  location: location
  tags: tags
}

output principalIds object = {
  agents: agents.properties.principalId
  workbench: workbench.properties.principalId
  visitor: visitor.properties.principalId
  saga: saga.properties.principalId
}
output clientIds object = {
  agents: agents.properties.clientId
  workbench: workbench.properties.clientId
  visitor: visitor.properties.clientId
  saga: saga.properties.clientId
}
output resourceIds object = {
  agents: agents.id
  workbench: workbench.id
  visitor: visitor.id
  saga: saga.id
}
// unit 43: empty strings when the archive is off
output archiver object = archiver ? {
  principalId: arch!.properties.principalId
  clientId: arch!.properties.clientId
  resourceId: arch.id
} : { principalId: '', clientId: '', resourceId: '' }
output intake object = {
  principalId: intake.properties.principalId
  clientId: intake.properties.clientId
  resourceId: intake.id
}
output archiveLock object = archiver && archiveLock ? {
  principalId: archLock!.properties.principalId
  resourceId: archLock.id
} : { principalId: '', resourceId: '' }
