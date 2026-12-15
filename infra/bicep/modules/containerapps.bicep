// containerapps.bicep - the three apps on one Container Apps environment that is INTERNAL to the solution VNet (reached from the
// internet only through Front Door Premium's private link), zone-redundant where the region has zones, mTLS between apps, logs to Azure Monitor (no shared
// key). Every app pulls its image with its own identity, reads its secrets as Key Vault references, and sends telemetry to
// Application Insights by identity. Staff sign-in: built-in authentication (Entra ID) in front of the Workbench, which keeps its
// own role checks behind it (AUTH_MODE=entra - two layers); the persona switcher is never configured here.
param location string
param tags object
param deployApps bool
param environmentName string
param infrastructureSubnetId string
param workspaceId string
param appInsightsConnectionString string
param registryServer string
param images object
param scale object
param tenantId string
param workbenchClientId string
param keyVaultUri string
param identityIds object
param identityClientIds object
param appNames object
param endpoints object
@description('Public host names on Front Door: { visitor } - the guide\'s own address. 21 Oct 2026: a workbench key is not used - staff never come through Front Door; the Workbench\'s name is its private one (output workbenchHost).')
param publicHosts object = {
  workbench: ''
  visitor: ''
}
@description('Front Door profile id (X-Azure-FDID) the visitor page accepts; empty on the first deployment, set from its output.')
param frontDoorId string = ''
@description('Zone redundancy of the environment (main.bicep: from regions.json - a region without zones gets none).')
param zoneRedundant bool = true
@description('Workbench language before a person chooses (DEFAULT_LANG).')
param uiLanguage string = 'fr'
@description('Language of the museum\'s catalogue records (ECHO_RECORDS_LANG).')
param recordsLanguage string = 'fr'
@description('The museum\'s photography policy (MUSEUM_PHOTO_POLICY): case-by-case or studio-owned.')
@allowed(['case-by-case', 'studio-owned'])
param photoPolicy string = 'case-by-case'
@description('The credit line of the museum\'s studio (MUSEUM_STUDIO_CREDIT).')
param studioCredit string = ''
@description('Bulk intake (unit 46): the intake container and the proposals budget the Import page uses; empty = the page keeps batches on its replica.')
param intake object = {}
@description('Unit 53: the model steps\' switches (main.bicep modelSteps) - loupeJudge, maquetteModel; each off by default.')
param modelSteps object = {}

var steps = {
  loupeJudge: modelSteps.?loupeJudge ?? false
  maquetteModel: modelSteps.?maquetteModel ?? false
}
// ---- unit 52 BEGIN (21 Oct 2026): the Trace v1.0 model step on the agent host - off by default
@description('TRACE_MODEL: Trace reads the provenance texts with a model (on) or by its rules alone (off, the default).')
param traceModel bool = false
// END --- BEGIN: every model call through Foundry's AI Gateway in production
@description('Unit 57: the registered agents\' names, { folio, trace, maquette } - FOLIO_AGENT_NAME and TRACE_AGENT_NAME on the agent host, MAQUETTE_AGENT_NAME on the Workbench. Empty: that assistant calls its model through the gateway.')
param agentNames object = {}
@description('Unit 57: AGENT_DELETE_CONVERSATIONS - the agent host and the Workbench delete each agent run\'s conversation when the run ends.')
param agentDeleteConversations bool = false
@description('Unit 57: APIM_MODELS_URL per project, { visitor, staff } - the project\'s AI Gateway URL once the gateway is in force; empty = {gateway}/models.')
param modelsUrls object = {}
// END
// ---- unit 69 BEGIN (26 Oct 2026): the guide's voice on the visitor page
@description('Unit 69: the guide\'s voice - { state: on|off (VOICE), table: overrides of voices.json (VOICE_TABLE), endpoint: the Foundry resource\'s own address (SPEECH_ENDPOINT), resourceId: its id (SPEECH_RESOURCE_ID), fastTranscription: on|off (VOICE_FAST_TRANSCRIPTION, unit 77: off where the region has no fast transcription) }.')
param voice object = { state: 'off', table: {}, endpoint: '', resourceId: '', fastTranscription: 'on' }
// END

resource cae 'Microsoft.App/managedEnvironments@2025-01-01' = {
  name: environmentName
  location: location
  tags: tags
  properties: {
    vnetConfiguration: {
      internal: true
      infrastructureSubnetId: infrastructureSubnetId
    }
    zoneRedundant: zoneRedundant
    workloadProfiles: [
      {
        name: 'Consumption'
        workloadProfileType: 'Consumption'
      }
    ]
    appLogsConfiguration: {
      destination: 'azure-monitor'
    }
    peerTrafficConfiguration: {
      encryption: { enabled: true }
    }
  }
}

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource caeDiag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: cae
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

var common = [
  { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
  { name: 'COSMOS_ENDPOINT', value: endpoints.cosmos }
  { name: 'COSMOS_DATABASE', value: 'museum' }
  { name: 'IMAGES_ACCOUNT_URL', value: endpoints.images }
  { name: 'IMAGES_CONTAINER', value: 'images' }
  { name: 'ECHO_RECORDS_LANG', value: recordsLanguage }
]

var kvRef = '${keyVaultUri}secrets/'

// ---------------------------------------------------------------- the Workbench (staff; signed in)
resource workbench 'Microsoft.App/containerApps@2025-01-01' = if (deployApps) {
  name: appNames.workbench
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityIds.workbench}': {} }
  }
  properties: {
    environmentId: cae.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      registries: [
        { server: registryServer, identity: identityIds.workbench }
      ]
      secrets: concat([
        { name: 'session-secret', keyVaultUrl: '${kvRef}workbench-session-secret', identity: identityIds.workbench }
        { name: 'microsoft-provider-authentication-secret', keyVaultUrl: '${kvRef}workbench-client-secret', identity: identityIds.workbench }
      ], steps.maquetteModel ? [
        { name: 'apim-key', keyVaultUrl: '${kvRef}apim-agents-key', identity: identityIds.workbench }   // unit 53: the staff key, only with the Maquette model step
      ] : [])
    }
    template: {
      containers: [
        {
          name: 'workbench'
          image: '${registryServer}/workbench:${images.?workbench ?? 'none'}'
          resources: {
            cpu: json(scale.workbench.cpu)
            memory: scale.workbench.memory
          }
          env: concat(common, [
            { name: 'AZURE_CLIENT_ID', value: identityClientIds.workbench }
            { name: 'OTEL_SERVICE_NAME', value: 'workbench' }
            { name: 'AUTH_MODE', value: 'entra' }
            { name: 'ENTRA_TENANT_ID', value: tenantId }
            { name: 'ENTRA_CLIENT_ID', value: workbenchClientId }
            { name: 'ENTRA_CLIENT_SECRET', secretRef: 'microsoft-provider-authentication-secret' }
            { name: 'SESSION_SECRET', secretRef: 'session-secret' }
            { name: 'REDIRECT_URI', value: 'https://${appNames.workbench}.${cae.properties.defaultDomain}/auth/callback' }   // 21 Oct 2026: the Workbench's private name
            { name: 'COSMOS_CONTAINER', value: 'events' }
            { name: 'SOURCES_CONTAINER', value: 'sources' }
            { name: 'VISITOR_PAGE_URL', value: 'https://${publicHosts.visitor}' }
            { name: 'DEFAULT_LANG', value: uiLanguage }
            { name: 'MUSEUM_PHOTO_POLICY', value: photoPolicy }
            { name: 'MUSEUM_STUDIO_CREDIT', value: studioCredit }
            { name: 'CONTENT_SAFETY_ENDPOINT', value: endpoints.contentSafety }   // unit 46: the content check at intake (it was off: no endpoint)
            { name: 'INTAKE_ACCOUNT_URL', value: endpoints.images }
            { name: 'INTAKE_CONTAINER', value: intake.?container ?? '' }
            { name: 'DOCUMENTS_ACCOUNT_URL', value: endpoints.documents }   // unit 48: the signed agreements (documents.bicep)
            { name: 'DOCUMENTS_CONTAINER', value: 'documents' }
            { name: 'PROPOSALS_DAILY_BUDGET_USD', value: string(intake.?dailyBudgetUsd ?? 50) }
            { name: 'PROPOSALS_MAX_BACKLOG', value: string(intake.?maxBacklog ?? 20) }
            { name: 'MAQUETTE_MODEL', value: steps.maquetteModel ? '1' : '0' }          // unit 53: groups by meaning (off = the word grouping)
            { name: 'MAQUETTE_AGENT_NAME', value: agentNames.?maquette ?? '' }           // unit 57: Maquette's agent in the staff project (used only with MAQUETTE_MODEL)
            { name: 'FOUNDRY_PROJECT_ENDPOINT', value: endpoints.foundryProject }        // unit 57: the staff project
            { name: 'AGENT_DELETE_CONVERSATIONS', value: agentDeleteConversations ? '1' : '0' }   // unit 57: each run's conversation deleted at its end
          ], steps.maquetteModel ? [
            { name: 'APIM_GATEWAY_URL', value: endpoints.gateway }                       // unit 53: the Maquette calls through the staff key
            { name: 'APIM_SUBSCRIPTION_KEY', secretRef: 'apim-key' }
            { name: 'APIM_MODELS_URL', value: modelsUrls.?staff ?? '' }                  // unit 57: the staff project's AI Gateway once in force
            { name: 'SEARCH_RESEARCH_ENDPOINT', value: endpoints.searchResearch }         // the vectors of the research index (RESEARCH reader)
          ] : [])
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/health', port: 8000 }
              periodSeconds: 30
            }
          ]
        }
      ]
      scale: {
        minReplicas: scale.workbench.min
        maxReplicas: scale.workbench.max
        rules: [
          {
            name: 'http-staff'
            http: { metadata: { concurrentRequests: string(scale.workbench.concurrency) } }
          }
        ]
      }
    }
  }
}

resource workbenchAuth 'Microsoft.App/containerApps/authConfigs@2025-01-01' = if (deployApps) {
  parent: workbench
  name: 'current'
  properties: {
    platform: { enabled: true }
    globalValidation: {
      unauthenticatedClientAction: 'RedirectToLoginPage'
      redirectToProvider: 'azureactivedirectory'
      excludedPaths: ['/health']
    }
    identityProviders: {
      azureActiveDirectory: {
        enabled: true
        registration: {
          clientId: workbenchClientId
          clientSecretSettingName: 'microsoft-provider-authentication-secret'
          openIdIssuer: '${environment().authentication.loginEndpoint}${tenantId}/v2.0'
        }
        validation: {
          allowedAudiences: ['api://${workbenchClientId}']
        }
      }
    }
    login: {
      preserveUrlFragmentsForLogins: true
    }
    httpSettings: {
      requireHttps: true
      forwardProxy: { convention: 'Standard' }
    }
  }
}

// ---------------------------------------------------------------- the agent host (no ingress; ONE replica by design)
resource agents 'Microsoft.App/containerApps@2025-01-01' = if (deployApps) {
  name: appNames.agents
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityIds.agents}': {} }
  }
  properties: {
    environmentId: cae.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      registries: [
        { server: registryServer, identity: identityIds.agents }
      ]
      secrets: [
        { name: 'apim-key', keyVaultUrl: '${kvRef}apim-agents-key', identity: identityIds.agents }
      ]
    }
    template: {
      containers: [
        {
          name: 'agents'
          image: '${registryServer}/agents:${images.?agents ?? 'none'}'
          resources: {
            cpu: json(scale.agents.cpu)
            memory: scale.agents.memory
          }
          env: concat(common, [
            { name: 'AZURE_CLIENT_ID', value: identityClientIds.agents }
            { name: 'OTEL_SERVICE_NAME', value: 'agents' }
            { name: 'APIM_GATEWAY_URL', value: endpoints.gateway }
            { name: 'APIM_SUBSCRIPTION_KEY', secretRef: 'apim-key' }
            { name: 'SEARCH_RESEARCH_ENDPOINT', value: endpoints.searchResearch }
            { name: 'FOUNDRY_PROJECT_ENDPOINT', value: endpoints.foundryProject }
            { name: 'FOLIO_AGENT_NAME', value: agentNames.?folio ?? 'Folio' }            // unit 57: from the agentNames parameter
            { name: 'CONTENT_SAFETY_ENDPOINT', value: endpoints.contentSafety }
            { name: 'SOURCES_CONTAINER', value: 'sources' }
            { name: 'SOURCES_VIA_GATEWAY', value: '1' }
            { name: 'TRACE_ENABLED', value: '1' }
            { name: 'TRACE_MODEL', value: traceModel ? '1' : '0' }            // unit 52: off by default
            { name: 'LICENSING_ENABLED', value: '1' }
            { name: 'LOUPE_JUDGE', value: steps.loupeJudge ? '1' : '0' }                 // unit 53: the judge beside the Loupe rules
            { name: 'TRACE_AGENT_NAME', value: agentNames.?trace ?? '' }                 // unit 57: Trace's agent (used only with TRACE_MODEL)
            { name: 'AGENT_DELETE_CONVERSATIONS', value: agentDeleteConversations ? '1' : '0' }   // unit 57: each run's conversation deleted at its end
            { name: 'APIM_MODELS_URL', value: modelsUrls.?staff ?? '' }                  // unit 57: the staff project's AI Gateway once in force (the judge, the fallbacks)
            { name: 'MUSEUM_PHOTO_POLICY', value: photoPolicy }
            { name: 'MUSEUM_STUDIO_CREDIT', value: studioCredit }
          ])
        }
      ]
      // the host is the single writer of its lease and its in-tray: min = max = 1 (ADR-005; scaling-and-load.md)
      scale: {
        minReplicas: scale.agents.min
        maxReplicas: scale.agents.max
      }
    }
  }
}

// ---------------------------------------------------------------- the visitor page and its guide (public, through Front Door)
resource visitor 'Microsoft.App/containerApps@2025-01-01' = if (deployApps) {
  name: appNames.visitor
  location: location
  tags: tags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identityIds.visitor}': {} }
  }
  properties: {
    environmentId: cae.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        transport: 'auto'
        allowInsecure: false
      }
      registries: [
        { server: registryServer, identity: identityIds.visitor }
      ]
      secrets: [
        { name: 'apim-visitor-key', keyVaultUrl: '${kvRef}apim-visitor-key', identity: identityIds.visitor }
        { name: 'echo-hash-salt', keyVaultUrl: '${kvRef}echo-hash-salt', identity: identityIds.visitor }
      ]
    }
    template: {
      containers: [
        {
          name: 'visitor'
          image: '${registryServer}/visitor:${images.?visitor ?? 'none'}'
          resources: {
            cpu: json(scale.visitor.cpu)
            memory: scale.visitor.memory
          }
          env: concat(common, [
            { name: 'AZURE_CLIENT_ID', value: identityClientIds.visitor }
            { name: 'OTEL_SERVICE_NAME', value: 'visitor' }
            { name: 'APIM_GATEWAY_URL', value: endpoints.gateway }
            { name: 'APIM_SUBSCRIPTION_KEY', secretRef: 'apim-visitor-key' }
            { name: 'AZURE_OPENAI_ENDPOINT', value: endpoints.openAi }
            { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT_NAME', value: 'gpt-5.4' }
            { name: 'SEARCH_PUBLIC_ENDPOINT', value: endpoints.searchPublic }
            { name: 'SEARCH_PUBLIC_INDEX', value: 'museum-public' }
            { name: 'CONTENT_SAFETY_ENDPOINT', value: endpoints.contentSafety }
            { name: 'CONTENT_SAFETY_GROUNDEDNESS', value: '0' }
            { name: 'ECHO_CACHE_ENDPOINT', value: endpoints.redis }
            { name: 'ECHO_CACHE_EMBED_DIRECT', value: '0' }      // unit 57: the cache's embeddings through the gateway too (its API serves POST /*); no role on the Foundry resource
            { name: 'APIM_MODELS_URL', value: modelsUrls.?visitor ?? '' }                // unit 57: the visitor project's AI Gateway once in force
            { name: 'ECHO_HASH_SALT', secretRef: 'echo-hash-salt' }
            { name: 'VISITOR_EVENTS_CONTAINER', value: 'visitor-events' }
            { name: 'FRONTDOOR_ID', value: frontDoorId }
            { name: 'VOICE', value: voice.state }                       // unit 69: the voice of the guide, on or off (off: no microphone, the voice routes 404)
            { name: 'SPEECH_ENDPOINT', value: voice.endpoint }          // the own address of the Foundry resource - through its private endpoint
            { name: 'SPEECH_RESOURCE_ID', value: voice.resourceId }     // the Entra token's form names the resource (aad#<id>#<token>)
            { name: 'VOICE_TABLE', value: string(voice.table) }         // per language, a locale or voice that replaces the one in voices.json ({} = none)
            { name: 'VOICE_FAST_TRANSCRIPTION', value: voice.?fastTranscription ?? 'on' }   // unit 77: off where the region has no fast transcription (regions.json)
          ])
          probes: [
            {
              type: 'Liveness'
              httpGet: { path: '/health', port: 8000 }
              periodSeconds: 30
            }
            {
              type: 'Readiness'
              httpGet: { path: '/health', port: 8000 }
              periodSeconds: 10
            }
          ]
        }
      ]
      // a crowd, not a judge, is the sizing case: a replica per N concurrent requests (E-27; crowd test M16)
      scale: {
        minReplicas: scale.visitor.min
        maxReplicas: scale.visitor.max
        rules: [
          {
            name: 'http-crowd'
            http: { metadata: { concurrentRequests: string(scale.visitor.concurrency) } }
          }
        ]
      }
    }
  }
}

output environmentId string = cae.id
// 21 Oct 2026: the environment is internal - its apps have private addresses only. staffdns.bicep gives its domain a private zone.
output defaultDomain string = cae.properties.defaultDomain
output staticIp string = cae.properties.staticIp
output workbenchFqdn string = deployApps ? workbench!.properties.configuration.ingress.fqdn : ''
output visitorFqdn string = deployApps ? visitor!.properties.configuration.ingress.fqdn : ''
output appIds object = {
  workbench: deployApps ? workbench.id : ''
  agents: deployApps ? agents.id : ''
  visitor: deployApps ? visitor.id : ''
}
