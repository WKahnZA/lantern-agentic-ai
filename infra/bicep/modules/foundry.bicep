// foundry.bicep - the Foundry resource (AIServices) with its projects, the model deployments (type
// from a parameter, Data Zone Standard by default), and Azure AI Content Safety (Prompt Shields + groundedness). Keys off on both (Entra RBAC only),
// no public network access: reached through private endpoints (the gateway, the apps and the agent service via the VNet).
// two projects instead of one - `visitor` (the guide) and `staff` (Folio,
// Trace and Maquette as Foundry agents; Loupe's judge) - each with its own tokens-per-minute limit in Foundry's AI Gateway, typed in the
// Foundry portal after the deployment (README section 5, step 11: no Bicep or CLI step is documented). The Agent Service is injected into
// its own subnet, and the account's capability host is declared here; agentservice.bicep declares the staff project's.
param location string
param tags object
param name string
@description('Unit 57: the projects\' names, { visitor, staff } (main.bicep: names.aifProjectVisitor and names.aifProjectStaff).')
param projectNames object
param contentSafetyName string
@description('[{ name, model, version, capacity }] - version as the deployment list reports it (az cognitiveservices account deployment list).')
param deployments array
@description('Deployment type of every model (main.bicep: modelDeploymentType). DataZoneStandard keeps processing inside the data zone.')
param deploymentType string = 'DataZoneStandard'
param peSubnetId string
param dnsZoneIds object
param workspaceId string
@description('Unit 57: the subnet the Agent Service is injected into (network.bicep: snet-agent, delegated to Microsoft.App/environments).')
param agentSubnetId string

resource aif 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: name
  location: location
  tags: tags
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: name
    allowProjectManagement: true
    disableLocalAuth: true
    publicNetworkAccess: 'Disabled'
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'AzureServices'
    }
    networkInjections: [
      {
        scenario: 'agent'
        subnetArmId: agentSubnetId
        useMicrosoftManagedNetwork: false
      }
    ]
  }
}

// Unit 57: one project per audience - each identity holds its role on its own project only (roles.bicep), and each project gets its
// own tokens-per-minute limit on the AI Gateway (main.bicep: aiGatewayVisitorTokensPerMinute, aiGatewayStaffTokensPerMinute).
resource projectVisitor 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: aif
  name: projectNames.visitor
  location: location
  tags: tags
  identity: { type: 'SystemAssigned' }
  properties: {
    displayName: projectNames.visitor
    description: 'The visitor guide (Echo): direct model calls through the AI Gateway, within this project\'s limit. No agents.'
  }
}

resource projectStaff 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: aif
  name: projectNames.staff
  location: location
  tags: tags
  identity: { type: 'SystemAssigned' }
  properties: {
    displayName: projectNames.staff
    description: 'The staff assistants: Folio, Trace and Maquette as Foundry agents, Loupe\'s judge - within this project\'s limit.'
  }
  dependsOn: [projectVisitor]
}

// Unit 57: the account's capability host for Agent Service (the standard setup; agentservice.bicep declares the staff project's).
// Capability hosts cannot be updated once set, so they are in the templates from the start. [to confirm] With network injection,
// Microsoft's private-network sample lets the service create the account's own: if the first what-if reports a conflict, drop this one.
resource capHost 'Microsoft.CognitiveServices/accounts/capabilityHosts@2025-06-01' = {
  parent: aif
  name: 'agents'
  properties: {
    capabilityHostKind: 'Agents'
  }
}

@batchSize(1)
resource deploy 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = [for d in deployments: {
  parent: aif
  name: d.name
  sku: {
    name: deploymentType
    capacity: d.capacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: d.model
      version: d.version
    }
    raiPolicyName: 'Microsoft.DefaultV2'
  }
}]

resource cs 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: contentSafetyName
  location: location
  tags: tags
  kind: 'ContentSafety'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: contentSafetyName
    disableLocalAuth: true
    publicNetworkAccess: 'Disabled'
    networkAcls: {
      defaultAction: 'Deny'
    }
  }
}

module peAif 'pe.bicep' = {
  name: 'pe-${name}'
  params: {
    location: location
    tags: tags
    name: 'pe-${name}'
    subnetId: peSubnetId
    targetId: aif.id
    groupId: 'account'
    dnsZoneIds: [dnsZoneIds.cognitive, dnsZoneIds.openai, dnsZoneIds.aiServices]
  }
}

module peCs 'pe.bicep' = {
  name: 'pe-${contentSafetyName}'
  params: {
    location: location
    tags: tags
    name: 'pe-${contentSafetyName}'
    subnetId: peSubnetId
    targetId: cs.id
    groupId: 'account'
    dnsZoneIds: [dnsZoneIds.cognitive]
  }
}

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource diagAif 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: aif
  properties: {
    workspaceId: workspaceId
    logs: [
      { categoryGroup: 'allLogs', enabled: true }
    ]
    metrics: [
      { category: 'AllMetrics', enabled: true }
    ]
  }
}

#disable-next-line use-recent-api-versions
resource diagCs 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: cs
  properties: {
    workspaceId: workspaceId
    logs: [
      { categoryGroup: 'allLogs', enabled: true }
    ]
    metrics: [
      { category: 'AllMetrics', enabled: true }
    ]
  }
}

output name string = aif.name
output contentSafetyName string = cs.name
output openAiEndpoint string = 'https://${name}.openai.azure.com/'
// unit 57: the two projects (the staff project's endpoint is where the agents are registered and run)
output projectEndpoints object = {
  visitor: 'https://${name}.services.ai.azure.com/api/projects/${projectVisitor.name}'
  staff: 'https://${name}.services.ai.azure.com/api/projects/${projectStaff.name}'
}
output projects object = {
  visitor: projectVisitor.name
  staff: projectStaff.name
}
output staffProjectPrincipalId string = projectStaff.identity.principalId
output capabilityHostName string = capHost.name
output contentSafetyEndpoint string = 'https://${contentSafetyName}.cognitiveservices.azure.com/'
// unit 69 (26 Oct 2026): the guide's voice - Azure Speech on this account, at its own address (its custom subdomain, reached through the
// private endpoint) with the visitor identity's Entra token, which names the account by its id
output id string = aif.id
output speechEndpoint string = 'https://${name}.cognitiveservices.azure.com'
