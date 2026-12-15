// budget.bicep - the resource group's monthly budget: e-mails through the action group at 50 % and 80 % actual, 100 % actual and
// 100 % forecast. A budget warns; it never stops a service (the gateway's token cap is the hard limit on model spend).
param name string
param amount int
param startDate string
param actionGroupId string

var thresholds = [
  { key: 'actual50', t: 50, type: 'Actual' }
  { key: 'actual80', t: 80, type: 'Actual' }
  { key: 'actual100', t: 100, type: 'Actual' }
  { key: 'forecast100', t: 100, type: 'Forecasted' }
]

resource budget 'Microsoft.Consumption/budgets@2026-06-01' = {
  name: name
  properties: {
    category: 'Cost'
    amount: amount
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: startDate
    }
    notifications: toObject(thresholds, t => t.key, t => {
      enabled: true
      operator: 'GreaterThanOrEqualTo'
      threshold: t.t
      thresholdType: t.type
      contactEmails: []
      contactGroups: [actionGroupId]
    })
  }
}
