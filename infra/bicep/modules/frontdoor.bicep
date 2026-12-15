// frontdoor.bicep - the public edge: Front Door PREMIUM (global; outside the EU Data Boundary - recorded in environment.md
// section 5 and ADR-007), private link to the internal Container Apps environment (no app is reachable from the internet
// any other way), WAF in Prevention with Microsoft's managed rule sets (default rules + bot protection) and the guide's rate
// limit (300 requests a minute per client address on /ask, as live since 13 Oct). No caching on the app routes.
// 21 Oct 2026: it publishes the VISITOR PAGE ONLY - staff never come through Front Door (Alex, 21 Oct 2026: it is outside the EU Data Boundary; ADR-007).
// The Workbench has no public route: staff reach it on the environment's private address from the museum's network
// (the landing zone's hub, the platform team's; staffdns.bicep: its private name).
// After the first deployment the private-link connection waits for approval on the environment (README, step 6).
param tags object
param profileName string
param wafName string
param environmentId string
@description('Region of the Container Apps environment (the private link is made there).')
param location string
param visitorHost string
@description('{ visitor } custom domain (empty = the endpoint\'s own azurefd.net name). Unit 55 (21 Oct 2026): visitors only - staff never come through Front Door.')
param publicHosts object
param workspaceId string
@description('Requests a minute per client address on /ask before the WAF answers 429.')
param askRateLimit int = 300

resource profile 'Microsoft.Cdn/profiles@2025-12-01' = {
  name: profileName
  location: 'global'
  tags: tags
  sku: { name: 'Premium_AzureFrontDoor' }
  properties: {
    originResponseTimeoutSeconds: 60
  }
}

resource waf 'Microsoft.Network/FrontDoorWebApplicationFirewallPolicies@2026-04-01' = {
  name: wafName
  location: 'global'
  tags: tags
  sku: { name: 'Premium_AzureFrontDoor' }
  properties: {
    policySettings: {
      enabledState: 'Enabled'
      mode: 'Prevention'
      requestBodyCheck: 'Enabled'
    }
    managedRules: {
      managedRuleSets: [
        {
          ruleSetType: 'Microsoft_DefaultRuleSet'
          ruleSetVersion: '2.1'
          ruleSetAction: 'Block'
        }
        {
          ruleSetType: 'Microsoft_BotManagerRuleSet'
          ruleSetVersion: '1.1'
        }
      ]
    }
    customRules: {
      rules: [
        {
          name: 'ratelimitask'
          priority: 10
          enabledState: 'Enabled'
          ruleType: 'RateLimitRule'
          rateLimitDurationInMinutes: 1
          rateLimitThreshold: askRateLimit
          action: 'Block'
          matchConditions: [
            {
              matchVariable: 'RequestUri'
              operator: 'Contains'
              matchValue: ['/ask']
              transforms: ['Lowercase']
            }
          ]
        }
      ]
    }
  }
}

var sites = [
  { key: 'visitor', host: visitorHost, custom: publicHosts.visitor }   // the only site (21 Oct 2026: no staff traffic on Front Door)
]

resource endpoints 'Microsoft.Cdn/profiles/afdEndpoints@2025-12-01' = [for s in sites: {
  parent: profile
  name: 'fde-${s.key}-${profileName}'
  location: 'global'
  tags: tags
  properties: { enabledState: 'Enabled' }
}]

resource originGroups 'Microsoft.Cdn/profiles/originGroups@2025-12-01' = [for s in sites: {
  parent: profile
  name: 'og-${s.key}'
  properties: {
    loadBalancingSettings: {
      sampleSize: 4
      successfulSamplesRequired: 3
      additionalLatencyInMilliseconds: 50
    }
    healthProbeSettings: {
      probePath: '/health'
      probeRequestType: 'GET'
      probeProtocol: 'Https'
      probeIntervalInSeconds: 60
    }
    sessionAffinityState: 'Disabled'
  }
}]

resource origins 'Microsoft.Cdn/profiles/originGroups/origins@2025-12-01' = [for (s, i) in sites: {
  parent: originGroups[i]
  name: '${s.key}-app'
  properties: {
    hostName: s.host
    originHostHeader: s.host
    httpsPort: 443
    priority: 1
    weight: 1000
    enabledState: 'Enabled'
    enforceCertificateNameCheck: true
    sharedPrivateLinkResource: {
      privateLink: { id: environmentId }
      groupId: 'managedEnvironments'
      privateLinkLocation: location
      requestMessage: 'Front Door to the museum apps (${s.key})'
    }
  }
}]

resource customDomains 'Microsoft.Cdn/profiles/customDomains@2025-12-01' = [for s in sites: if (!empty(s.custom)) {
  parent: profile
  name: 'cd-${s.key}'
  properties: {
    hostName: s.custom
    tlsSettings: {
      certificateType: 'ManagedCertificate'
      minimumTlsVersion: 'TLS12'
    }
  }
}]

resource routes 'Microsoft.Cdn/profiles/afdEndpoints/routes@2025-12-01' = [for (s, i) in sites: {
  parent: endpoints[i]
  name: 'route-${s.key}'
  dependsOn: [
    origins[i]
  ]
  properties: {
    originGroup: { id: originGroups[i].id }
    supportedProtocols: ['Http', 'Https']
    patternsToMatch: ['/*']
    forwardingProtocol: 'HttpsOnly'
    httpsRedirect: 'Enabled'
    linkToDefaultDomain: 'Enabled'
    customDomains: empty(s.custom) ? [] : [{ id: customDomains[i].id }]
  }
}]

resource security 'Microsoft.Cdn/profiles/securityPolicies@2025-12-01' = {
  parent: profile
  name: 'sp-${profileName}'
  properties: {
    parameters: {
      type: 'WebApplicationFirewall'
      wafPolicy: { id: waf.id }
      associations: [
        {
          domains: empty(publicHosts.visitor) ? [
            { id: endpoints[0].id }
          ] : [
            { id: endpoints[0].id }
            { id: customDomains[0].id }
          ]
          patternsToMatch: ['/*']
        }
      ]
    }
  }
}

// Diagnostic settings: 2021-05-01-preview is the newest version, and category groups need it; the linter's
// alternative (2016-09-01) is older and cannot set them - a marked exception (README section 8).
#disable-next-line use-recent-api-versions
resource diag 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: profile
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

output frontDoorId string = profile.properties.frontDoorId
output visitorUrl string = 'https://${empty(publicHosts.visitor) ? endpoints[0].properties.hostName : publicHosts.visitor}'
