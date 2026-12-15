// pe.bicep - one private endpoint with its DNS zone group (the zone's A record is written by Azure).
param location string
param tags object
param name string
param subnetId string
param targetId string
param groupId string
@description('Private DNS zone ids for this endpoint (most services one; Foundry three).')
param dnsZoneIds array

resource pe 'Microsoft.Network/privateEndpoints@2026-01-01' = {
  name: name
  location: location
  tags: tags
  properties: {
    subnet: { id: subnetId }
    privateLinkServiceConnections: [
      {
        name: name
        properties: {
          privateLinkServiceId: targetId
          groupIds: [groupId]
        }
      }
    ]
  }
}

resource zoneGroup 'Microsoft.Network/privateEndpoints/privateDnsZoneGroups@2026-01-01' = {
  parent: pe
  name: 'default'
  properties: {
    privateDnsZoneConfigs: [for (z, i) in dnsZoneIds: {
      name: 'zone-${i}'
      properties: { privateDnsZoneId: z }
    }]
  }
}

output id string = pe.id
