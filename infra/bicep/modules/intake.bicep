// intake.bicep - unit 46 (20 Oct 2026): bulk intake at production scale (docs/bulk-intake.md). Never deployed to the demo.
//   intake container  'intake' in the images account: the batches (batches/<name>/: the export, the photographs, the mapping, the
//                     reports). Private like the account; every file is deleted retentionDays after it was last written, loaded or not.
//   intake job        the Workbench's own image and code (python -m app.bulk_intake), under its own identity, started by an operator after
//                     the dry run: a run loads batchRows objects at most (X), at pacePerSecond at most, within timeoutHours.
//   proposals job     on a schedule: asks the assistants for the loaded objects' proposals, never more than maxBacklog waiting and
//                     never more a day than the budget allows at the measured cost a record.
// Grants: the intake identity writes the event store's 'events' only, the images and intake containers only, and calls Content
// Safety; the Workbench now writes the images container (the one-object intake stores photographs) and calls Content Safety (the
// content check at intake was 'off' without it); the museum's uploaders write the intake container only.
param location string
param tags object
@description('The Container Apps environment (containerapps.bicep): the jobs run inside the solution network.')
param environmentId string
@description('Deploy the two jobs (main.bicep: deployApps): they need the Workbench image.')
param deployJobs bool = false
param registryServer string
@description('The Workbench image the jobs run (the same tag as the app).')
param image string
param identityId string
param identityClientId string
param identityPrincipalId string
param workbenchPrincipalId string
@description('Who may put batches into the intake container (people or groups, object ids): Storage Blob Data Contributor on that container only.')
param uploaderPrincipalIds array = []
param imagesAccountName string
param cosmosAccountName string
@description('The event store\'s append-only role, MNAR Ledger Append-Only (roles.bicep; 24b part G): the job creates and reads events only.')
param ledgerRoleDefinitionId string
param contentSafetyName string
param registryName string
param roleIds object
@description('Names: intake and proposals (each under 32 characters, as Container Apps requires).')
param jobNames object
@description('cosmos, images and contentSafety endpoints.')
param endpoints object
param appInsightsConnectionString string
@minValue(1)
param retentionDays int = 30
@description('X: objects one run of the intake job loads at most (BULK_BATCH_ROWS). docs/bulk-intake.md gives the rule and its time and cost.')
@minValue(1)
param batchRows int = 50000
@minValue(1)
param pacePerSecond int = 10
@minValue(1)
@maxValue(16)
param workers int = 4
@description('Hours one run of the intake job may take (replicaTimeout); the job also stops starting objects at the end of its window.')
@minValue(1)
@maxValue(24)
param timeoutHours int = 8
param proposalsSchedule string = '*/15 * * * *'
@minValue(0)
param proposalsDailyBudgetUsd int = 50
@minValue(1)
param proposalsMaxBacklog int = 20
param studioCredit string = ''

resource images 'Microsoft.Storage/storageAccounts@2026-04-01' existing = {
  name: imagesAccountName
}

resource imagesBlob 'Microsoft.Storage/storageAccounts/blobServices@2026-04-01' existing = {
  parent: images
  name: 'default'
}

resource imagesContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2026-04-01' existing = {
  parent: imagesBlob
  name: 'images'
}

resource intake 'Microsoft.Storage/storageAccounts/blobServices/containers@2026-04-01' = {
  parent: imagesBlob
  name: 'intake'
  properties: { publicAccess: 'None' }
}

// the account's one lifecycle policy: the intake container's files (and their versions) go retentionDays after they were last written
resource lifecycle 'Microsoft.Storage/storageAccounts/managementPolicies@2026-04-01' = {
  parent: images
  name: 'default'
  properties: {
    policy: {
      rules: [
        {
          name: 'intake-retention'
          enabled: true
          type: 'Lifecycle'
          definition: {
            filters: {
              blobTypes: ['blockBlob']
              prefixMatch: ['intake/']
            }
            actions: {
              baseBlob: { delete: { daysAfterModificationGreaterThan: retentionDays } }
              version: { delete: { daysAfterCreationGreaterThan: retentionDays } }
              snapshot: { delete: { daysAfterCreationGreaterThan: retentionDays } }
            }
          }
        }
      ]
    }
  }
}

// ---------------------------------------------------------------- grants
resource cosmosAcc 'Microsoft.DocumentDB/databaseAccounts@2026-03-15' existing = {
  name: cosmosAccountName
}

// the intake identity writes the events container only, append-only: MNAR Ledger Append-Only, as the apps' writers (24b part G, 21 Oct
// 2026; it held the built-in Data Contributor until then). The job creates and reads events only (CosmosStore, app/bulk_intake.py).
resource cosmosRa 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2026-03-15' = {
  parent: cosmosAcc
  name: guid(cosmosAcc.id, identityPrincipalId, '/dbs/museum/colls/events')
  properties: {
    roleDefinitionId: ledgerRoleDefinitionId
    principalId: identityPrincipalId
    scope: '${cosmosAcc.id}/dbs/museum/colls/events'
  }
}

var writers = [identityPrincipalId, workbenchPrincipalId]

resource raImagesWrite 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in writers: {
  name: guid(imagesContainer.id, p, roleIds.storageBlobDataContributor)
  scope: imagesContainer
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.storageBlobDataContributor)
    principalId: p
    principalType: 'ServicePrincipal'
  }
}]

resource raIntakeWrite 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in writers: {
  name: guid(intake.id, p, roleIds.storageBlobDataContributor)
  scope: intake
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.storageBlobDataContributor)
    principalId: p
    principalType: 'ServicePrincipal'
  }
}]

resource raUploaders 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in uploaderPrincipalIds: {
  name: guid(intake.id, p, roleIds.storageBlobDataContributor, 'uploader')
  scope: intake
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.storageBlobDataContributor)
    principalId: p
  }
}]

resource cs 'Microsoft.CognitiveServices/accounts@2025-06-01' existing = {
  name: contentSafetyName
}

resource raSafety 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for p in writers: {
  name: guid(cs.id, p, roleIds.cognitiveServicesUser)
  scope: cs
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.cognitiveServicesUser)
    principalId: p
    principalType: 'ServicePrincipal'
  }
}]

resource acr 'Microsoft.ContainerRegistry/registries@2025-11-01' existing = {
  name: registryName
}

resource raPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, identityPrincipalId, roleIds.acrPull)
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roleIds.acrPull)
    principalId: identityPrincipalId
    principalType: 'ServicePrincipal'
  }
}

// ---------------------------------------------------------------- the two jobs (the Workbench's image; python -m app.bulk_intake)
var env = [
  { name: 'AZURE_CLIENT_ID', value: identityClientId }
  { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
  { name: 'COSMOS_ENDPOINT', value: endpoints.cosmos }
  { name: 'COSMOS_DATABASE', value: 'museum' }
  { name: 'COSMOS_CONTAINER', value: 'events' }
  { name: 'IMAGES_ACCOUNT_URL', value: endpoints.images }
  { name: 'IMAGES_CONTAINER', value: 'images' }
  { name: 'INTAKE_ACCOUNT_URL', value: endpoints.images }
  { name: 'INTAKE_CONTAINER', value: intake.name }
  { name: 'CONTENT_SAFETY_ENDPOINT', value: endpoints.contentSafety }
  { name: 'BULK_BATCH_ROWS', value: string(batchRows) }
  { name: 'BULK_PACE_PER_S', value: string(pacePerSecond) }
  { name: 'BULK_WORKERS', value: string(workers) }
  { name: 'PROPOSALS_DAILY_BUDGET_USD', value: string(proposalsDailyBudgetUsd) }
  { name: 'PROPOSALS_MAX_BACKLOG', value: string(proposalsMaxBacklog) }
  { name: 'MUSEUM_STUDIO_CREDIT', value: studioCredit }
]

resource intakeJob 'Microsoft.App/jobs@2025-01-01' = if (deployJobs) {
  name: jobNames.intake
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityId}': {} }
  }
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: timeoutHours * 3600
      replicaRetryLimit: 0
      manualTriggerConfig: {
        parallelism: 1
        replicaCompletionCount: 1
      }
      registries: [
        { server: registryServer, identity: identityId }
      ]
    }
    template: {
      containers: [
        {
          name: 'intake'
          image: image
          command: ['python', '-m', 'app.bulk_intake']
          args: ['status']
          resources: {
            cpu: json('1.0')
            memory: '2Gi'
          }
          env: concat(env, [{ name: 'BULK_JOB_HOURS', value: string(timeoutHours) }])
        }
      ]
    }
  }
  dependsOn: [cosmosRa, raImagesWrite, raIntakeWrite, raSafety, raPull]
}

resource proposalsJob 'Microsoft.App/jobs@2025-01-01' = if (deployJobs) {
  name: jobNames.proposals
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityId}': {} }
  }
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 600
      replicaRetryLimit: 0
      scheduleTriggerConfig: {
        cronExpression: proposalsSchedule
        parallelism: 1
        replicaCompletionCount: 1
      }
      registries: [
        { server: registryServer, identity: identityId }
      ]
    }
    template: {
      containers: [
        {
          name: 'proposals'
          image: image
          command: ['python', '-m', 'app.bulk_intake']
          args: ['propose']
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: env
        }
      ]
    }
  }
  dependsOn: [cosmosRa, raPull]
}

output containerName string = intake.name
output intakeJobName string = deployJobs ? intakeJob.name : ''
output proposalsJobName string = deployJobs ? proposalsJob.name : ''
