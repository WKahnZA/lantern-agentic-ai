// apim.bicep - the API gateway in front of the models (ADR-005/010): Standard v2 with VNet integration (outbound into the solution
// VNet, so it reaches Foundry's private endpoint), its own identity to the models (no model key anywhere), and the token cap
// per caller (the budget proof; sized by the crowd test; since each key its own cap, the caps together within the
// model deployment). Each caller has its own subscription; its key is written
// straight into Key Vault by the deployment (never an output, never a file). Logs go to Log Analytics.
// The research-sources facade (unit 14: allowed sites only) is added by infra/add-source-facade.ps1 as a deployment step.
// Unit 57 (21 Oct 2026): this instance is also Foundry's AI Gateway, enabled in the Foundry portal after the deployment (no Bicep or CLI
// step is documented). Hence an inbound private endpoint (the Foundry resource has no public access); the logging rule on every API,
// the one the AI Gateway creates included; and, once the gateway is in force, the per-key subscriptions suspended - the projects'
// limits take their place - with Key Vault's gateway keys holding the projects' keys.
param location string
param tags object
param name string
param publisherName string
param publisherEmail string
param subnetId string
param openAiEndpoint string
@description('Tokens a minute for the visitor guide\'s key (caller-visitor), its own counter (unit 24b).')
param visitorTokensPerMinute int
@description('Tokens a minute for every other key together (caller-agents), one shared counter.')
param staffTokensPerMinute int
@description('The model deployment\'s capacity less the two caps and the allowance for direct calls (main.bicep). Below 0 the caps do not fit: the deployment stops here.')
@minValue(0)
param headroomTokensPerMinute int
param workspaceId string
param keyVaultName string
@description('Scale units of the Standard v2 gateway (main.bicep: gatewayUnits).')
@minValue(1)
param units int = 1
// BEGIN
@description('Unit 57: an inbound private endpoint - the AI Gateway needs API Management privately reachable when the Foundry resource has no public access (Microsoft Learn). On by default (main.bicep: gatewayPrivateEndpoint).')
param privateEndpoint bool = true
param peSubnetId string
@description('The private DNS zone privatelink.azure-api.net (network.bicep).')
param dnsZoneId string
@description('Unit 57: the AI Gateway is in force (main.bicep: aiGatewayUrls and aiGatewayKeys set) - the per-key subscriptions are suspended and Key Vault\'s gateway keys hold the projects\' keys.')
param projectsInForce bool = false
@secure()
@description('Unit 57: the projects\' AI Gateway keys { visitor, staff } from the Foundry portal; written into Key Vault as the apps\' gateway keys while projectsInForce. Never an output.')
param projectKeys object = {}
// END

resource apim 'Microsoft.ApiManagement/service@2024-05-01' = {
  name: name
  location: location
  tags: tags
  sku: {
    name: 'StandardV2'
    capacity: units
  }
  identity: { type: 'SystemAssigned' }
  properties: {
    publisherName: publisherName
    publisherEmail: publisherEmail
    virtualNetworkType: 'External'
    virtualNetworkConfiguration: {
      subnetResourceId: subnetId
    }
    publicNetworkAccess: 'Enabled'
    customProperties: {
      'Microsoft.WindowsAzure.ApiManagement.Gateway.Security.Protocols.Tls10': 'false'
      'Microsoft.WindowsAzure.ApiManagement.Gateway.Security.Protocols.Tls11': 'false'
      'Microsoft.WindowsAzure.ApiManagement.Gateway.Security.Backend.Protocols.Tls10': 'false'
      'Microsoft.WindowsAzure.ApiManagement.Gateway.Security.Backend.Protocols.Tls11': 'false'
    }
  }
}

// The apps call {gateway}/models/openai/deployments/<name>/... with the header api-key (echo_v0.py, folio_v0.py): the API's path
// is 'models' and its backend the Foundry resource's own address, as on the demo gateway since 29 Sept.
// Scheme and host only (foundry.bicep's openAiEndpoint is https://<name>.openai.azure.com/): no trailing slash, no length
// arithmetic (unit 34 v2: the 19 Oct build's BCP329).
var backendUrl = 'https://${split(openAiEndpoint, '/')[2]}'

resource api 'Microsoft.ApiManagement/service/apis@2024-05-01' = {
  parent: apim
  name: 'models'
  properties: {
    displayName: 'Models (Azure OpenAI on Foundry)'
    path: 'models'
    protocols: ['https']
    serviceUrl: backendUrl
    subscriptionRequired: true
    subscriptionKeyParameterNames: {
      header: 'api-key'
      query: 'subscription-key'
    }
  }
}

resource opPost 'Microsoft.ApiManagement/service/apis/operations@2024-05-01' = {
  parent: api
  name: 'post-any'
  properties: {
    displayName: 'POST'
    method: 'POST'
    urlTemplate: '/*'
  }
}

resource opGet 'Microsoft.ApiManagement/service/apis/operations@2024-05-01' = {
  parent: api
  name: 'get-any'
  properties: {
    displayName: 'GET'
    method: 'GET'
    urlTemplate: '/*'
  }
}

var policyXml = format(loadTextContent('../policies/openai-gateway.xml'), string(visitorTokensPerMinute), string(staffTokensPerMinute), string(headroomTokensPerMinute))

resource apiPolicy 'Microsoft.ApiManagement/service/apis/policies@2024-05-01' = {
  parent: api
  name: 'policy'
  properties: {
    format: 'rawxml'
    value: policyXml
  }
}

var callers = ['agents', 'visitor']

// unit 57: suspended while the AI Gateway is in force - a key outside the projects could not fit the deployment beside their limits
// (main.bicep: the capacity check). Emptying aiGatewayUrls makes them active again: every caller back on its key and its cap.
resource subs 'Microsoft.ApiManagement/service/subscriptions@2024-05-01' = [for c in callers: {
  parent: apim
  name: 'caller-${c}'
  properties: {
    displayName: 'caller-${c}'
    scope: api.id
    state: projectsInForce ? 'suspended' : 'active'
    allowTracing: false
  }
}]

resource kv 'Microsoft.KeyVault/vaults@2026-02-01' existing = {
  name: keyVaultName
}

resource keys 'Microsoft.KeyVault/vaults/secrets@2026-02-01' = [for (c, i) in callers: if (!projectsInForce) {
  parent: kv
  name: 'apim-${c}-key'
  properties: {
    value: subs[i].listSecrets().primaryKey
    contentType: 'API gateway subscription key (written by the deployment)'
  }
}]

// with the AI Gateway in force, the same secrets hold the projects' keys (the agents' and the Workbench's: the staff project;
// the visitor page's: the visitor project) - the apps read the same Key Vault references, now pointing at their project's gateway.
var projectOf = { agents: 'staff', visitor: 'visitor' }
resource projectKeysKv 'Microsoft.KeyVault/vaults/secrets@2026-02-01' = [for c in callers: if (projectsInForce) {
  parent: kv
  name: 'apim-${c}-key'
  properties: {
    value: projectKeys[projectOf[c]]
    contentType: 'AI Gateway key of the ${projectOf[c]} project (from the Foundry portal; written by the deployment)'
  }
}]

// unit 57: the inbound private endpoint (sub-resource Gateway, zone privatelink.azure-api.net)
module pe 'pe.bicep' = if (privateEndpoint) {
  name: 'pe-${name}'
  params: {
    location: location
    tags: tags
    name: 'pe-${name}'
    subnetId: peSubnetId
    targetId: apim.id
    groupId: 'Gateway'
    dnsZoneIds: [dnsZoneId]
  }
}

// today's logging rule on EVERY API of the gateway - All APIs, so the API the AI Gateway creates is covered too: no headers, no
// message bodies, no client IP (on the demo, infra/gateway-logging.ps1 sets the same on the models API's own diagnostic). An API's own
// diagnostic would win over this one: the read-only check after the portal step lists them (README section 5, step 11).
// After the resource-log setting below, so the gateway's built-in azuremonitor logger is there first.
resource logRule 'Microsoft.ApiManagement/service/diagnostics@2024-05-01' = {
  parent: apim
  name: 'azuremonitor'
  dependsOn: [
    diag
  ]
  properties: {
    loggerId: '${apim.id}/loggers/azuremonitor'
    logClientIp: false
    alwaysLog: 'allErrors'
    verbosity: 'information'
    sampling: {
      samplingType: 'fixed'
      percentage: 100
    }
    frontend: {
      request: { headers: [], body: { bytes: 0 } }
      response: { headers: [], body: { bytes: 0 } }
    }
    backend: {
      request: { headers: [], body: { bytes: 0 } }
      response: { headers: [], body: { bytes: 0 } }
    }
  }
}

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: apim
  properties: {
    workspaceId: workspaceId
    logAnalyticsDestinationType: 'Dedicated'
    logs: [
      { categoryGroup: 'allLogs', enabled: true }
    ]
    metrics: [
      { category: 'AllMetrics', enabled: true }
    ]
  }
}

output gatewayUrl string = apim.properties.gatewayUrl
output principalId string = apim.identity.principalId
output name string = apim.name
