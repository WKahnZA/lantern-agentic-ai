// staffdns.bicep - the Workbench's private name (unit 55, 21 Oct 2026: "Staff reach the Workbench from inside the network").
// Staff never come through Front Door: it is outside the EU Data Boundary (Alex, 21 Oct 2026; ADR-007). The Container Apps
// environment is internal, so its apps have private addresses only, and staff reach the Workbench from the museum's network
// through the landing zone's hub. The spoke's connection to the hub and the museum's VPN or ExpressRoute are the platform team's:
// a stated assumption, not built here. The name must resolve there: a private DNS zone named after the environment's default
// domain, every name in it sent to the environment's private address, linked to the solution's VNet and, when main.bicep's
// hubVnetId is set, to the hub's (where the museum's resolvers look); without it, the platform team forwards the zone.

param tags object
@description('The environment\'s default domain (containerapps.bicep: defaultDomain).')
param zoneName string
@description('The environment\'s private address (containerapps.bicep: staticIp).')
param staticIp string
@description('VNets linked to the zone (resource ids): the solution\'s first, then the hub\'s when it is given.')
param vnetIds array
@description('Time to live of the two records, in seconds.')
param ttlSeconds int = 300

resource zone 'Microsoft.Network/privateDnsZones@2024-06-01' = {
  name: zoneName
  location: 'global'
  tags: tags
}

resource wildcard 'Microsoft.Network/privateDnsZones/A@2024-06-01' = {
  parent: zone
  name: '*'
  properties: {
    ttl: ttlSeconds
    aRecords: [
      { ipv4Address: staticIp }
    ]
  }
}

resource apex 'Microsoft.Network/privateDnsZones/A@2024-06-01' = {
  parent: zone
  name: '@'
  properties: {
    ttl: ttlSeconds
    aRecords: [
      { ipv4Address: staticIp }
    ]
  }
}

resource links 'Microsoft.Network/privateDnsZones/virtualNetworkLinks@2024-06-01' = [for (vnetId, i) in vnetIds: {
  parent: zone
  name: 'link-${i}-${last(split(vnetId, '/'))}'
  location: 'global'
  tags: tags
  properties: {
    registrationEnabled: false
    virtualNetwork: { id: vnetId }
  }
}]

output zoneName string = zone.name
