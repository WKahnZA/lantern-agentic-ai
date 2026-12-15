// network.bicep - the solution VNet: the apps' subnet (Container Apps, internal), the Functions subnet, the gateway's subnet,
// the private-endpoint subnet; one NSG per subnet; the private DNS zones of every PaaS service, linked to the VNet.
// Target state (environment.md section 5): EVERY data and AI service is reached through a private endpoint - Search and
// Foundry included (the demo leaves those two on public endpoints protected by Entra ID).
// Unit 57 (21 Oct 2026): a fifth subnet for Foundry Agent Service (network injection: the agents' runs reach the museum's private
// Cosmos DB, storage and search), and the private DNS zone of API Management's inbound private endpoint (the AI Gateway).
param location string
param tags object
param vnetName string
param addressPrefix string

// /22 split: apps /23 (Container Apps workload-profile environment), Functions /26, gateway /27, private endpoints /24;
// unit 57: the Agent Service's subnet /25 (the /22's free quarter after the gateway's /27 - Microsoft's sample recommends /24)
var prefixes = {
  apps: cidrSubnet(addressPrefix, 23, 0)
  func: cidrSubnet(addressPrefix, 26, 8)
  apim: cidrSubnet(addressPrefix, 27, 18)
  pe: cidrSubnet(addressPrefix, 24, 3)
  agent: cidrSubnet(addressPrefix, 25, 5)
}

var zones = {
  cosmos: 'privatelink.documents.azure.com'
  blob: 'privatelink.blob.${environment().suffixes.storage}'
  queue: 'privatelink.queue.${environment().suffixes.storage}'
  table: 'privatelink.table.${environment().suffixes.storage}'
  vault: 'privatelink.vaultcore.azure.net'
  search: 'privatelink.search.windows.net'
  cognitive: 'privatelink.cognitiveservices.azure.com'
  openai: 'privatelink.openai.azure.com'
  aiServices: 'privatelink.services.ai.azure.com'
  redis: 'privatelink.redis.azure.net'
  acr: 'privatelink.azurecr.io'
  sites: 'privatelink.azurewebsites.net'
  apim: 'privatelink.azure-api.net'
}

resource nsgs 'Microsoft.Network/networkSecurityGroups@2026-01-01' = [for s in ['apps', 'func', 'apim', 'pe', 'agent']: {
  name: 'nsg-snet-${s}-${vnetName}'
  location: location
  tags: tags
  properties: {
    securityRules: s == 'apim' ? [
      {
        name: 'deny-internet-inbound'
        properties: {
          priority: 4000
          direction: 'Inbound'
          access: 'Deny'
          protocol: '*'
          sourceAddressPrefix: 'Internet'
          sourcePortRange: '*'
          destinationAddressPrefix: '*'
          destinationPortRange: '*'
        }
      }
    ] : []
  }
}]

resource vnet 'Microsoft.Network/virtualNetworks@2026-01-01' = {
  name: vnetName
  location: location
  tags: tags
  properties: {
    addressSpace: {
      addressPrefixes: [addressPrefix]
    }
    subnets: [
      {
        name: 'snet-apps'
        properties: {
          addressPrefix: prefixes.apps
          networkSecurityGroup: { id: nsgs[0].id }
          delegations: [
            {
              name: 'containerapps'
              properties: { serviceName: 'Microsoft.App/environments' }
            }
          ]
        }
      }
      {
        name: 'snet-func'
        properties: {
          addressPrefix: prefixes.func
          networkSecurityGroup: { id: nsgs[1].id }
          delegations: [
            {
              name: 'flexconsumption'
              properties: { serviceName: 'Microsoft.App/environments' }
            }
          ]
        }
      }
      {
        name: 'snet-apim'
        properties: {
          addressPrefix: prefixes.apim
          networkSecurityGroup: { id: nsgs[2].id }
          delegations: [
            {
              name: 'apimv2'
              properties: { serviceName: 'Microsoft.Web/serverFarms' }
            }
          ]
        }
      }
      {
        name: 'snet-pe'
        properties: {
          addressPrefix: prefixes.pe
          networkSecurityGroup: { id: nsgs[3].id }
          privateEndpointNetworkPolicies: 'Enabled'
        }
      }
      {
        name: 'snet-agent'
        properties: {
          addressPrefix: prefixes.agent
          networkSecurityGroup: { id: nsgs[4].id }
          delegations: [
            {
              name: 'agentservice'
              properties: { serviceName: 'Microsoft.App/environments' }
            }
          ]
        }
      }
    ]
  }
}

resource dnsZones 'Microsoft.Network/privateDnsZones@2024-06-01' = [for z in items(zones): {
  name: z.value
  location: 'global'
  tags: tags
}]

resource dnsLinks 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = [for (z, i) in items(zones): {
  parent: dnsZones[i]
  name: 'link-${vnetName}'
  location: 'global'
  tags: tags
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: vnet.id }
  }
}]

output vnetId string = vnet.id
output subnetIds object = {
  apps: vnet.properties.subnets[0].id
  func: vnet.properties.subnets[1].id
  apim: vnet.properties.subnets[2].id
  pe: vnet.properties.subnets[3].id
  agent: vnet.properties.subnets[4].id
}
output dnsZoneIds object = toObject(items(zones), z => z.key, z => resourceId('Microsoft.Network/privateDnsZones', z.value))
