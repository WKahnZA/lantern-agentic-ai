// governance.bicep - the subscription's guardrails (subscription scope):
//   Azure Policy  resources and resource groups only in the EU regions listed (deny); every resource group carries the required tags
//                 (deny) and every resource inherits them from its group when missing (modify) - a deny on resources would also
//                 block the resources the platform creates for us (private-endpoint NICs, managed groups)
//   Defender      the plans listed, for the services the solution uses
// Policy definition ids come from roles.resolved.json (resolved by display name at run time).
targetScope = 'subscription'

param allowedLocations array
param requiredTagNames array
@description('{ allowedLocations, allowedLocationsResourceGroups, requireTagOnResourceGroups, inheritTagFromResourceGroup } - full definition ids.')
param policyIds object
@description('[{ name, subPlan }] - Microsoft.Security/pricings names; subPlan empty where the plan has none.')
param defenderPlans array
@description('Role definition id (GUID) of Tag Contributor, for the inherit-tag policy\'s identity.')
param tagContributorRoleId string
param location string

resource allowedLoc 'Microsoft.Authorization/policyAssignments@2025-11-01' = {
  name: 'pa-allowed-locations-eu'
  properties: {
    displayName: 'Resources only in the EU regions listed'
    policyDefinitionId: policyIds.allowedLocations
    parameters: {
      listOfAllowedLocations: { value: allowedLocations }
    }
  }
}

resource allowedLocRg 'Microsoft.Authorization/policyAssignments@2025-11-01' = {
  name: 'pa-allowed-locations-rg-eu'
  properties: {
    displayName: 'Resource groups only in the EU regions listed'
    policyDefinitionId: policyIds.allowedLocationsResourceGroups
    parameters: {
      listOfAllowedLocations: { value: allowedLocations }
    }
  }
}

resource tagOnRg 'Microsoft.Authorization/policyAssignments@2025-11-01' = [for t in requiredTagNames: {
  name: 'pa-rg-tag-${t}'
  properties: {
    displayName: 'Resource groups must carry the tag ${t}'
    policyDefinitionId: policyIds.requireTagOnResourceGroups
    parameters: {
      tagName: { value: t }
    }
  }
}]

resource inheritTag 'Microsoft.Authorization/policyAssignments@2025-11-01' = [for t in requiredTagNames: {
  name: 'pa-inherit-tag-${t}'
  location: location
  identity: { type: 'SystemAssigned' }
  properties: {
    displayName: 'Resources inherit the tag ${t} from their resource group'
    policyDefinitionId: policyIds.inheritTagFromResourceGroup
    parameters: {
      tagName: { value: t }
    }
  }
}]

resource inheritTagRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (t, i) in requiredTagNames: {
  name: guid(subscription().id, 'pa-inherit-tag-${t}', tagContributorRoleId)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', tagContributorRoleId)
    principalId: inheritTag[i].identity.principalId
    principalType: 'ServicePrincipal'
  }
}]

@batchSize(1)
resource defender 'Microsoft.Security/pricings@2026-07-01' = [for p in defenderPlans: {
  name: p.name
  properties: empty(p.subPlan) ? {
    pricingTier: 'Standard'
  } : {
    pricingTier: 'Standard'
    subPlan: p.subPlan
  }
}]
