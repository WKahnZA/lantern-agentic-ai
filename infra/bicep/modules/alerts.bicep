// alerts.bicep - the production alert set (ADR-010), all to the on-call action group:
//   availability   a standard availability test per public address (/health, three EU locations), alert when 2 locations fail
//   5xx            per app, any 5xx in 5 minutes (Container Apps 'Requests' metric, status code category 5xx)
//   p95 latency    per app, from the request telemetry (AppRequests), above the stated target for 15 minutes
//   host stopped   the agent host's replica count below 1, or the host restarting
//   publishing     the sequence's 30-second scan has not run for 10 minutes (stalled), or a scan failed
//   event archive  (unit 43, when eventArchive) the archiver failing; the change-feed lag over archiveLagSeconds; the daily check failing
// or not run in 26 hours
//   event store    (24b part G, eventStoreDeleteAlert, on by default) any Delete, Replace, Upsert or Patch on the append-only containers
//   voice          (unit 77, when the voice is on) the voice failing or falling back on more than voiceAlertPercent of its questions in an
// hour, when at least voiceAlertMinQuestions were asked by voice - from the visitor app log (ContainerAppConsoleLogs)
// (the budget's own alerts are in budget.bicep)
param location string
param tags object
param actionGroupId string
param workspaceId string
param appInsightsId string
@description('{ workbench, agents, visitor } container app resource ids.')
param appIds object
param functionAppName string
param visitorUrl string
@description('{ workbench, visitor } p95 targets in seconds (measurement plan: the guide at most 6 s at p95; the alert fires above the target with margin).')
param p95Seconds object
@description('The event archive is on (main.bicep: eventArchive; unit 43): its three alerts are added.')
param eventArchive bool = false
@description('Change-feed lag, in seconds, above which the archive alert fires (main.bicep: archiveLagAlertSeconds).')
@minValue(60)
param archiveLagSeconds int = 900
@description('An alert on any Delete, Replace, Upsert or Patch on the event store\'s append-only containers (main.bicep: eventStoreDeleteAlert, on by default; 24b part G).')
param eventStoreDeleteAlert bool = true
@description('Probe locations of the availability tests (main.bicep: from regions.json for the region\'s residency area). At least two: the alert fires when two fail.')
param testLocations array
@description('Unit 77: the voice is on (main.bicep: voiceUsed) - its alert is added.')
param voiceAlert bool = false
@description('Unit 77: the visitor container app, whose log lines carry the voice steps (the page writes one line of types per step).')
param visitorAppName string = ''
@description('Unit 77 [architect]: the voice alert fires when its failures and fallbacks pass this percentage of the questions asked by voice in an hour. Measured on 27 Oct 2026 at 13:24: 1 in 24; with the earlier defaults at 13:16: 4 in 24.')
@minValue(1)
@maxValue(100)
param voiceAlertPercent int = 10
@description('Unit 77 [architect]: at least this many questions asked by voice in the hour before the voice alert can fire (one miss in a quiet hour is not an incident).')
@minValue(1)
param voiceAlertMinQuestions int = 10

var probeLocations = map(testLocations, probe => { Id: probe })

// 21 Oct 2026: the visitor page only. The Workbench has no public address (staff reach it from the museum's network), so an
// availability test from Azure's internet locations cannot reach it; its 5xx and p95 alerts (below) watch it.
var probes = [
  { key: 'visitor', url: '${visitorUrl}/health' }
]

resource webtests 'Microsoft.Insights/webtests@2022-06-15' = [for t in probes: {
  name: 'avail-${t.key}'
  location: location
  tags: union(tags, { 'hidden-link:${appInsightsId}': 'Resource' })
  kind: 'standard'
  properties: {
    SyntheticMonitorId: 'avail-${t.key}'
    Name: 'avail-${t.key}'
    Enabled: true
    Frequency: 300
    Timeout: 30
    Kind: 'standard'
    RetryEnabled: true
    Locations: probeLocations
    Request: {
      RequestUrl: t.url
      HttpVerb: 'GET'
    }
    ValidationRules: {
      ExpectedHttpStatusCode: 200
      SSLCheck: true
      SSLCertRemainingLifetimeCheck: 14
    }
  }
}]

resource availAlerts 'Microsoft.Insights/metricAlerts@2026-01-01' = [for (t, i) in probes: {
  name: 'alert-availability-${t.key}'
  location: 'global'
  tags: tags
  properties: {
    description: 'The ${t.key} address does not answer /health from two EU test locations.'
    severity: 1
    enabled: true
    scopes: [webtests[i].id, appInsightsId]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.WebtestLocationAvailabilityCriteria'
      webTestId: webtests[i].id
      componentId: appInsightsId
      failedLocationCount: 2
    }
    actions: [
      { actionGroupId: actionGroupId }
    ]
  }
}]

var apps = [
  { key: 'workbench', id: appIds.workbench }
  { key: 'visitor', id: appIds.visitor }
]

resource fiveXx 'Microsoft.Insights/metricAlerts@2026-01-01' = [for a in apps: {
  name: 'alert-5xx-${a.key}'
  location: 'global'
  tags: tags
  properties: {
    description: 'The ${a.key} app answered with a server error (5xx).'
    severity: 2
    enabled: true
    scopes: [a.id]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'server-errors'
          metricNamespace: 'Microsoft.App/containerApps'
          metricName: 'Requests'
          dimensions: [
            {
              name: 'statusCodeCategory'
              operator: 'Include'
              values: ['5xx']
            }
          ]
          operator: 'GreaterThan'
          threshold: 0
          timeAggregation: 'Total'
        }
      ]
    }
    actions: [
      { actionGroupId: actionGroupId }
    ]
  }
}]

resource hostStopped 'Microsoft.Insights/metricAlerts@2026-01-01' = {
  name: 'alert-host-stopped'
  location: 'global'
  tags: tags
  properties: {
    description: 'The agent host has no running replica: the assistants are not answering.'
    severity: 1
    enabled: true
    scopes: [appIds.agents]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'no-replica'
          metricNamespace: 'Microsoft.App/containerApps'
          metricName: 'Replicas'
          operator: 'LessThan'
          threshold: 1
          timeAggregation: 'Maximum'
        }
      ]
    }
    actions: [
      { actionGroupId: actionGroupId }
    ]
  }
}

resource hostRestarts 'Microsoft.Insights/metricAlerts@2026-01-01' = {
  name: 'alert-host-restarting'
  location: 'global'
  tags: tags
  properties: {
    description: 'The agent host restarted more than twice in 15 minutes.'
    severity: 2
    enabled: true
    scopes: [appIds.agents]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [
        {
          criterionType: 'StaticThresholdCriterion'
          name: 'restarts'
          metricNamespace: 'Microsoft.App/containerApps'
          metricName: 'RestartCount'
          operator: 'GreaterThan'
          threshold: 2
          timeAggregation: 'Maximum'
        }
      ]
    }
    actions: [
      { actionGroupId: actionGroupId }
    ]
  }
}

// log alerts (scheduled query rules) - the same API version infra/alerts.ps1 has used live since 7 Oct
var p95Rules = [
  { key: 'workbench', role: 'workbench', seconds: p95Seconds.workbench }
  { key: 'visitor', role: 'visitor', seconds: p95Seconds.visitor }
]

resource p95 'Microsoft.Insights/scheduledQueryRules@2026-03-01' = [for r in p95Rules: {
  name: 'alert-p95-${r.key}'
  location: location
  tags: tags
  properties: {
    displayName: 'p95 latency above ${r.seconds} s - ${r.key}'
    description: 'The ${r.key} app\'s 95th-percentile response time is above its target.'
    severity: 2
    enabled: true
    scopes: [workspaceId]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      allOf: [
        {
          query: 'AppRequests | where AppRoleName has \'${r.role}\' | summarize p95 = percentile(DurationMs, 95) | where p95 > ${r.seconds * 1000}'
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    autoMitigate: true
    actions: {
      actionGroups: [actionGroupId]
    }
  }
}]

resource publishingStalled 'Microsoft.Insights/scheduledQueryRules@2026-03-01' = {
  name: 'alert-publishing-stalled'
  location: location
  tags: tags
  properties: {
    displayName: 'Publishing sequence stalled'
    description: 'The publishing sequence\'s 30-second scan has not run for 10 minutes: withdrawals and publications are not reaching the public copy.'
    severity: 1
    enabled: true
    scopes: [workspaceId]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT10M'
    criteria: {
      allOf: [
        {
          query: 'AppRequests | where AppRoleName has \'${functionAppName}\' and OperationName == \'publish_scan\' | summarize runs = count() | where runs == 0'
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    autoMitigate: true
    actions: {
      actionGroups: [actionGroupId]
    }
  }
}

resource publishingFailed 'Microsoft.Insights/scheduledQueryRules@2026-03-01' = {
  name: 'alert-publishing-failed'
  location: location
  tags: tags
  properties: {
    displayName: 'Publishing scan failed or compensated'
    description: 'A scan of the publishing sequence failed, or a compensation removed a public copy after a failed step (ADR-004).'
    severity: 2
    enabled: true
    scopes: [workspaceId]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      allOf: [
        {
          query: 'AppTraces | where AppRoleName has \'${functionAppName}\' and (Message has \'PublishScanFailed\' or Message has \'PublishCompensated\')'
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    autoMitigate: true
    actions: {
      actionGroups: [actionGroupId]
    }
  }
}

// ---------------------------------------------------------------- unit 43: the event archive (archive.bicep, src/functions/event_archive.py)
// The archiver logs one JSON line per batch (EventArchived, with lag_seconds) or per failure (EventArchiveFailed); the daily check one line
// (EventArchiveCheck, result ok or fail). Trace sampling is off for the Function app when the archive is on (main.bicep), so no line is
// sampled away.
var archiveRules = [
  {
    key: 'archive-failed'
    name: 'Event archive: the archiver failed'
    description: 'The archiver could not append a batch of events to the write-once archive. The trigger retries the batch without limit, so nothing is lost while it fails, but the copy outside the region falls behind (docs/bcdr.md).'
    severity: 1
    frequency: 'PT5M'
    window: 'PT15M'
    query: 'AppTraces | where AppRoleName has \'${functionAppName}\' and Message has \'EventArchiveFailed\''
  }
  {
    key: 'archive-lag'
    name: 'Event archive: change-feed lag'
    description: 'A batch reached the archive more than ${archiveLagSeconds} seconds after it was written to the event store.'
    severity: 2
    frequency: 'PT5M'
    window: 'PT15M'
    query: 'AppTraces | where AppRoleName has \'${functionAppName}\' and Message has \'EventArchived\' | extend lag = toint(parse_json(Message).lag_seconds) | where lag > ${archiveLagSeconds}'
  }
  {
    key: 'archive-check'
    name: 'Event archive: daily check failed or not run'
    description: 'The daily check found events of the previous UTC day missing from the archive, or has not reported for 26 hours.'
    severity: 1
    frequency: 'PT1H'
    window: 'P2D'
    query: 'AppTraces | where TimeGenerated > ago(26h) and AppRoleName has \'${functionAppName}\' and Message has \'EventArchiveCheck\' | extend result = tostring(parse_json(Message).result) | summarize runs = count(), fails = countif(result != \'ok\') | where runs == 0 or fails > 0'
  }
]

resource archiveAlerts 'Microsoft.Insights/scheduledQueryRules@2026-03-01' = [for r in archiveRules: if (eventArchive) {
  name: 'alert-${r.key}'
  location: location
  tags: tags
  properties: {
    displayName: r.name
    description: r.description
    severity: r.severity
    enabled: true
    scopes: [workspaceId]
    evaluationFrequency: r.frequency
    windowSize: r.window
    criteria: {
      allOf: [
        {
          query: r.query
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    autoMitigate: true
    actions: {
      actionGroups: [actionGroupId]
    }
  }
}]

// ---------------------------------------------------------------- 24b part G: any delete or rewrite in the event store
// The apps only create and read events (their role, MNAR Ledger Append-Only, allows nothing else), so any Delete, Replace, Upsert or
// Patch on an append-only container is an incident: an attempt the role refused (403) as much as one that went through. Upsert and
// Patch are in the list because each rewrites a record in place: an upsert on an existing id replaces it whole, a patch changes it
// field by field. The containers: 'events' (the ledger) and 'sources' (the research sources' events). Not 'leases', where the event
// archive's change-feed trigger rewrites its own place all the time, and not 'visitor-events', the guide's counters, which the visitor
// upserts by design. The rows come from the account's diagnostic setting (cosmos.bicep: allLogs, resource-specific - DataPlaneRequests
// in CDBDataPlaneRequests); OperationName, DatabaseName, CollectionName, StatusCode and AadPrincipalId are that table's columns.
resource eventStoreDeletes 'Microsoft.Insights/scheduledQueryRules@2026-03-01' = if (eventStoreDeleteAlert) {
  name: 'alert-event-store-delete'
  location: location
  tags: tags
  properties: {
    displayName: 'Event store: a record deleted or rewritten'
    description: 'A Delete, Replace, Upsert or Patch reached an append-only container of the event store (events, sources). The apps never delete or rewrite an event: treat it as an incident - who (AadPrincipalId), what, and whether it went through (StatusCode); docs/bcdr.md says how to restore.'
    severity: 1
    enabled: true
    scopes: [workspaceId]
    evaluationFrequency: 'PT5M'
    windowSize: 'PT15M'
    criteria: {
      allOf: [
        {
          query: 'CDBDataPlaneRequests | where DatabaseName == \'museum\' and CollectionName in (\'events\', \'sources\') | where OperationName in (\'Delete\', \'Replace\', \'Upsert\', \'Patch\') | summarize n = count() by CollectionName, OperationName, StatusCode, AadPrincipalId'
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    autoMitigate: true
    actions: {
      actionGroups: [actionGroupId]
    }
  }
}

// unit 77 (27 Oct 2026): the voice - failures (no words: Speech failing or late, "voice not available") and fallbacks (the real-time
// words used because the detection was late or failed: stt short_*), from the voice step lines in the visitor app log. The page writes
// one line of types per step (voice.log_line: type, outcome, kind, stt - never words or audio). short_off (no fast transcription in
// the region) is the region setting, not a fallback. Table and categories: Learn, Log storage and monitoring options in Azure
// Container Apps.
resource voiceDegraded 'Microsoft.Insights/scheduledQueryRules@2026-03-01' = if (voiceAlert) {
  name: 'alert-voice-degraded'
  location: location
  tags: tags
  properties: {
    displayName: 'The guide voice failing or falling back'
    description: 'More than ${voiceAlertPercent} % of the questions asked by voice in the last hour failed (no words) or fell back to the real-time words in the browser language (the language detection late or failing), with at least ${voiceAlertMinQuestions} asked. Typing still works. Read /health on the visitor page (voice: last_failure), then the voice check (eval/run_voice_check.py).'
    severity: 2
    enabled: true
    scopes: [workspaceId]
    evaluationFrequency: 'PT15M'
    windowSize: 'PT1H'
    criteria: {
      allOf: [
        {
          query: 'ContainerAppConsoleLogs | where ContainerAppName == \'${visitorAppName}\' and Log has \'VoiceQuestion\' | extend e = parse_json(Log) | where tostring(e.type) == \'VoiceQuestion\' | extend outcome = tostring(e.payload.outcome), stt = tostring(e.payload.stt) | summarize asked = count(), failed = countif(outcome == \'error\'), fellBack = countif(stt startswith \'short_\' and stt != \'short_off\') | where asked >= ${voiceAlertMinQuestions} and (failed + fellBack) * 100.0 / asked > ${voiceAlertPercent}'
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: {
            numberOfEvaluationPeriods: 1
            minFailingPeriodsToAlert: 1
          }
        }
      ]
    }
    autoMitigate: true
    actions: {
      actionGroups: [actionGroupId]
    }
  }
}
