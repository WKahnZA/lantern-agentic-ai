# Lantern architecture decisions

Version 1.0, December 2026. Warren Kahn.

## About these records

These records describe Lantern's production design, as the production templates in [`infra/bicep`](../infra/bicep) define it. Each record gives the context, the decision, the options considered, the consequences, the evidence from our trial and a summary to say in one breath. Measured figures come from our trial, on 501 real catalogue records; estimates are ours, at Azure list prices of 19 October 2026. The [solution design](solution-design.md) puts the decisions together.

## The decisions at a glance

| **Record** | **The decision in one line** |
|---|---|
| ADR-001 | Lantern runs on an Azure landing zone as private apps around one event ledger, with Foundry models behind one gateway and Front Door for visitors only. |
| ADR-002 | Lantern runs the five assistants the museum asked for, plus a checker, each at a fixed level: a model reads and proposes, rules decide and guard, a person signs. |
| ADR-003 | Research and public content live in two physically separate Azure AI Search services with separate identities; security trimming is only a second layer inside the public one. |
| ADR-004 | A Durable Functions sequence, started by the ledger's change feed, applies one rule to each object's history, alone writes the public copy, and removes any copy it cannot record. |
| ADR-005 | The event ledger coordinates the assistants; Folio, Trace and Maquette run as Foundry agents, and every model call passes Foundry's AI Gateway. |
| ADR-006 | Models are chosen per task by testing on the museum's records, run as EU Data Zone Standard deployments, and change only when the museum decides. |
| ADR-007 | Staff use Entra ID with MFA, services use managed identities, visitors stay anonymous, answers carry an AI mark, and data is kept in the EU. |
| ADR-008 | Echo drafts and checks every answer in English against the records it cites, retries once, and translates only an answer that passed. |
| ADR-009 | Echo reads the language from the question, its own EU-processed model translates in and out, and duty sentences are fixed in each language. |
| ADR-010 | Lantern reads decisions from the ledger, behaviour from one Log Analytics workspace and quality from dated evaluation runs, in two Workbench views, with alerts. |
| ADR-011 | Cachet's rule table decides every object's rights without a model; the rights officer owns the exceptions; only the publishing sequence publishes. |
| ADR-012 | Practical information is held as records that travel the same path to the public as objects, not as text in the guide's prompt. |
| ADR-013 | Each record has one status; three lanes show what the cataloguing, provenance and rights assistants found; a curator decides once, and only the publishing sequence publishes. |
| ADR-014 | Echo reuses a checked answer only for the same question, language, work and day, once every cited record is confirmed public and unchanged. |

## ADR-001: Lantern runs as private apps around one event ledger

**Decision in one line:** Lantern runs on an Azure landing zone as private apps around one event ledger, with Foundry models behind one gateway and Front Door for visitors only.

### Context

MNAR must catalogue, research, license and publish its collection while its people keep every decision. Data and its processing stay in France or the EU, and records are very uneven.

### Decision

- Shape: a Cloud Adoption Framework landing zone with private endpoints, zone-redundant where the region has zones; France Central by default, and another region by parameter.

- Apps: internal Azure Container Apps with mTLS: the visitor page and guide (2-10 replicas), the Workbench (1-3) and the agent host (one replica, by design). The publishing sequence: Durable Functions, Flex Consumption (0-40 instances).

- Ledger: Azure Cosmos DB for NoSQL keeps every decision as an immutable event, partitioned by object; its change feed drives the read models, including both search indexes (ADR-003). Autoscale to 4,000 RU/s, 30-day continuous backup, an event archive in the partner region.

- Models: Foundry Data Zone Standard deployments inside the EU data zone, behind Foundry's AI Gateway: 150,000 tokens a minute for visitors, 50,000 for staff.

- Edge and identity: Front Door Premium, WAF in Prevention, for visitors only; no app has public ingress. Staff sign in with Microsoft Entra ID, MFA by Conditional Access, and reach the Workbench only from the museum's network, on its private address.

### Options considered

- Azure SQL or PostgreSQL with an outbox: uneven records need a schema or JSON columns, and projections a broker or poller.

- Event Hubs plus a state store: two services, retention limits, over-engineered for hundreds of events a day.

- A regional WAF for visitors (Application Gateway WAF v2 in France Central): weighed and not chosen; Front Door stays the visitors' edge as a stated exception, because a visitor's question only crosses it in transit and nothing is kept there.

### Consequences

- Losing the ledger stops new decisions, not the guide. Recovery, as designed: point-in-time restore, the event archive, and restore into the partner region.

- **Front Door is a stated exception** to the EU Data Boundary; staff never cross it.

- Model quota is the ceiling, raised per deployment; visitors can never use up the curators' allowance.

- Cost (our estimate, list prices): about €3,129 a month in production; the pilot (six months, the guide for staff only) €1,846 a month.

### Evidence from our trial

- Twenty visitors asking at once, with every model step on: 95 % of answers within 5.97 s and 0 errors, against an 8-second target; the visitors' cap of 150,000 tokens a minute was set by this test (measured in our trial).

### In one breath

One event ledger, private apps around it, and one gateway to the models. Visitors come through Front Door; staff stay on the museum's network.

## ADR-002: Six assistants at fixed levels; rules and people keep every decision

**Decision in one line:** Lantern runs the five assistants the museum asked for, plus a checker, each at a fixed level: a model reads and proposes, rules decide and guard, a person signs.

### Context

The museum asked for five kinds of help: cataloguing, provenance research, rights and licensing, a visitor guide and exhibition planning. Much of it is reading and judgement; every decision must be one the museum can defend.

### Decision

- The rule: a model reasons where the work is reading or judgement, and rules keep every decision; each model step has its own switch, off by default, with the rules as the fallback. Each assistant works at a fixed level, and the museum's people answer for it; permissions, not prompts, hold it there.

- Folio (cataloguing; L2, recommends) proposes metadata, every field from a source. **Loupe**, the checker, reads each proposal before the curator; its marks are advice.

- Trace (provenance research; L2, recommends) grades each link of an object's history assuré, probable or incomplet, and flags gaps touching 1933–1945; a person reads the chain before anything publishes.

- Cachet (rights and licensing; L3, acts within policy) decides by rules alone; a person confirms or overrides, and the rights officer signs rate-card licences.

- Echo (the visitor guide; L3) answers in twelve languages from what is published only, refuses the rest, and says it is AI.

- Maquette (exhibition planning; L1, assists) groups works by meaning and rates each loan GO, CONDITIONAL or NO, with reasons; it writes nothing.

- Hosting: Folio, Trace and Maquette run as Foundry agents; Echo and Loupe's judge call models through the gateway.

### Options considered

- One general assistant: no hand-offs and no checker before the curator.

- A model step in Cachet: rights are decisions, and rules keep every decision.

- A workflow graph: not needed; the event ledger coordinates the assistants.

### Consequences

- People set the pace: nothing reaches the public until a curator signs; Loupe's marks show where to look first.

- Two paths per model step, the model's and the rules', mean more to test.

- Separate allowances: staff work shares 50,000 tokens a minute, Echo has 150,000, and a crowd of visitors can never use up the curators' allowance.

### Evidence from our trial

- Echo: citations 100 %, off-corpus questions refused 11 of 11, the AI disclosure on 60 of 60 pages (measured in our trial).

### In one breath

Folio and Trace recommend, Cachet and Echo act within policy, Maquette assists, and Loupe checks. A model reads and proposes, rules decide and guard, and a person signs.

## ADR-003: Two separate search services keep research text away from the public guide

**Decision in one line:** Research and public content live in two physically separate Azure AI Search services with separate identities; security trimming is only a second layer inside the public one.

### Context

The guide may speak only from what the museum has validated and cleared. French copyright law (CPI L.122-5-3 II) lets the museum keep in-copyright text for research only, so a public agent must never speak from it. For content pushed into Azure AI Search, Microsoft's guidance is a filter on every query.

### Decision

- Research copy: every kept record, including in-copyright and unvalidated material, for staff and the assistants.

- Public copy: only what the publishing sequence has published: signed by a curator, rights clear for the text, no open provenance or content flag, and still in the collection.

- Permissions draw the line: Echo's identity reads the public copy only and holds no role on the research service or the ledger. Only the publishing sequence writes the public copy; the assistants write events, never an index.

- Trimming inside the public copy: Echo filters every query to the public scope and the rights statuses whose text may publish. It handles degrees of publication, never the legal line.

- Read models: both copies are built from the ledger and share one schema.

- Production: Standard tier, 2 replicas each, semantic ranker, keys off, private endpoints; replicas for load, partitions for size.

### Options considered

- One index with a security filter: a missing filter, a bug or an injected parameter fails open, with research text in reach. Kept as the second layer.

- Native document-level security: in preview, and not for pushed documents.

- One service, one identity, two indexes: a compromised caller reaches both.

- No research index: loses hybrid and semantic retrieval for staff.

### Consequences

- A second service is a fee, not a second design: one schema and one event stream feed both.

- **The filter is application-enforced and unit-tested;** failing open would show only published text.

- **A withdrawal is one delete;** the answer cache serves an answer only while every record it cites is still public and unchanged.

### Evidence from our trial

- Echo's identity: 0 roles on the research service and 0 on the ledger (measured in our trial).

- 337 public documents, each justified by a Published event: 0 leaks (measured in our trial).

### In one breath

Trimming handles degrees of publication; the legal line is about purpose, so in-copyright research text is never in the index the guide speaks from. A filter can fail open; an index without the data cannot.

## ADR-004: One sequence alone publishes and withdraws, and undoes what it cannot record

**Decision in one line:** A Durable Functions sequence, started by the ledger's change feed, applies one rule to each object's history, alone writes the public copy, and removes any copy it cannot record.

### Context

Nothing reaches the public until a curator signs. Rights change, provenance gaps surface and objects leave the collection, so the public copy must follow within a minute. No transaction spans the ledger and the public index.

### Decision

- One rule: per object and decision, one orchestration on Flex Consumption (0-40 instances) reads the object's events and decides: publish, republish, withdraw or nothing. The boundary check audits with the same rule.

- The gate: a curator's signature, rights clear for the text, no open provenance or content flag, still in the collection, and no person's withdrawal since the last validation.

- Order: to publish, write the copy, then the Published event; remove the copy if the event fails. To withdraw, remove the copy, then record the reason.

- Current by itself: corrections, loans, photograph licences and new schemas republish automatically.

- Safe to repeat: one run per object at a time; copies are written by key; a duplicate event changes nothing.

- Sole writer: of the solution's identities, only the sequence's can write the public index; on the ledger it is append-only. There is no Publish button.

### Options considered

- A Publish button: the Workbench would need a write role on the public index; withdrawals come from decisions, not clicks.

- One transaction: none spans the two services.

- Retries without compensation: a copy whose event keeps failing stays public, unjustified.

- The agent host publishes: its identity holds no write role on the public index.

### Consequences

- A short lag: until the sequence answers, the Workbench and the public index can differ; the Workbench shows it.

- Fail closed: a failed republish removes the copy, earlier version included, until a later run succeeds.

- Event types are guarded in code, as Cosmos DB roles grant create on the whole container; tests pin the allow-lists; the boundary check catches strays.

- Operational parts: queues and tables behind private endpoints; an alert on failed publication.

### Evidence from our trial

- A rights override removed the public copy by the 60 s check; reversing it restored the copy by the 60 s check (measured in our trial).

### In one breath

Publication is a sequence, not a button: when the rule holds, it writes the copy, then the event, and removes the copy if the event fails. When the rule stops holding, the copy comes down, with nobody at a keyboard.

## ADR-005: The event ledger coordinates the assistants, and every model call passes Foundry's AI Gateway

**Decision in one line:** The event ledger coordinates the assistants; Folio, Trace and Maquette run as Foundry agents, and every model call passes Foundry's AI Gateway.

### Context

A curator may sign weeks after an assistant's turn of seconds. Every step must be replayable, and every model call capped and logged in one place.

### Decision

- The event ledger in Azure Cosmos DB coordinates. One agent host on Azure Container Apps (one replica; it scales up, not out) reads its change feed and runs the assistants in turn: Folio drafts the catalogue entry, Loupe checks it, Cachet decides the rights by rule, Trace researches the provenance.

- Nothing reaches the public until a curator signs, and only the publishing sequence writes the public copy. Each assistant works at a fixed level, and the museum's people answer for it. What stops an assistant is its permissions: it can append events, never rewrite them.

- Folio, Trace and Maquette, the exhibition planner, reason with tools, so they run as Foundry agents in the staff project. Echo, the visitor guide, makes plain model calls: an agent would keep visitors' questions.

- Every model call passes Foundry's AI Gateway (API Management Standard v2), with 150,000 tokens a minute for the visitor project and 50,000 for staff, within gpt-5.4's 200,000.

- Model steps sit beside the rules: a model reads and proposes, rules decide, a person signs. Each step is a parameter, off by default, so a deployment works by the rules alone until the museum has measured that step on its own records.

### Options considered

- A central planner: a model step no auditor can replay, for an order the museum already fixes.

- A workflow graph that pauses for the curator: runs held open for weeks; a wait in the ledger costs nothing.

- An assistant that publishes: publication is irreversible, so a state machine does it on a person's signature.

### Consequences

- The project limits take all 200,000 tokens a minute, so no caller has a direct route to the model.

- The agents' conversations and run state stay in the museum's own Cosmos DB account, and each run's conversation is deleted when it ends.

### Evidence from our trial

- The rights of 363 works were decided again by one request to Cachet alone: no other assistant ran and no other record changed (measured in our trial).

### In one breath

The ledger is the conductor; Folio, Trace and Maquette are Foundry agents behind the AI Gateway; a model reads, rules decide, and nothing reaches the public until a curator signs.

## ADR-006: Models are chosen per task by evaluation on the museum's records and run on EU Data Zone deployments

**Decision in one line:** Models are chosen per task by testing on the museum's records, run as EU Data Zone Standard deployments, and change only when the museum decides.

### Context

A French national museum will be asked why it uses an American model. Its data must stay in the EU, and its assistants need image input, tool calling and twelve languages.

### Decision

- Each task gets the model that measures best on the museum's records, never one chosen by nationality. The recommendation is ours; the decision is the museum's.

- Every model runs in Microsoft Foundry as a Data Zone Standard deployment, from France Central by default: processing stays in the EU data zone, not only in France. No Global deployments. The deployment type is a template parameter, so a museum in another region can choose its own.

- gpt-5.4 (200,000 tokens a minute) serves Folio's proposals, Echo's answers and translations, and the model steps of Loupe, Maquette and Trace. gpt-5.4-mini (400,000) is deployed beside it as the lower-cost option, and the production estimate prices the guide on it.

- text-embedding-3-large (450,000 tokens a minute) serves retrieval: the best multilingual retrieval of the three OpenAI embedding models (MIRACL 54.9). Cachet uses no model: a parser reads the death year and the rule decides.

- The evaluation harness scores any candidate on groundedness, refusals, quality by language, latency and cost per answer, in one table, re-run when something changes.

- Each assistant reads its deployment's name from a setting, so a new model is a configuration change; model and prompt versions are stamped on every event.

### Options considered

- A European (Mistral) model by default: none offered Data Zone Standard with tool calling and image input in one model. One that does, and matches on the museum's records at equal or lower cost, is adopted.

- gpt-5.4-mini for cataloguing: measured and not taken; it invented a value and missed wrong dates.

- Fine-tuning on the collection: weights cannot cite, be withdrawn when rights change, or refuse.

### Consequences

- Data Zone deployments cost more than Global ones: accepted, because residency is the museum's constraint.

- One gpt-5.4 deployment serves visitors and staff; the AI Gateway divides it (150,000 and 50,000 tokens a minute), and quota is raised per deployment.

- Lantern is EU-processed on Microsoft Azure, not French-hosted.

### Evidence from our trial

- On cataloguing, gpt-5.4-mini invented one value in one run and flagged 1 of 5 wrong dates in another (measured in our trial).

### In one breath

Where data is processed is a property of the deployment, not the model's passport. We choose per task by testing on the museum's records, and a new model is a configuration change the museum decides.

## ADR-007: Entra ID for staff, managed identities for services, anonymous visitors, data in the EU

**Decision in one line:** Staff use Entra ID with MFA, services use managed identities, visitors stay anonymous, answers carry an AI mark, and data is kept in the EU.

### Context

Lantern holds the catalogue, rights decisions and staff names, and answers anonymous visitors. It works under GDPR, the AI Act and the museum's rule that data stays in the EU.

### Decision

- Staff sign in with Microsoft Entra ID and app roles, with MFA by Conditional Access, and reach the Workbench only from the museum's network, on its private address. Front Door carries visitors only.

- Every service uses its own managed identity and Azure RBAC roles: local keys off, no model key anywhere, the few secrets in Key Vault.

- Permissions draw the boundaries: the guide reads only the public index, only the publishing sequence writes it, and the assistants, the Workbench and the publishing sequence only append events. Every validation names its signer.

- Visitors are anonymous: no accounts, no profiling; a question leaves only a salted hash, its length, language and outcome. Lawful basis: the museum's public task (GDPR Art 6(1)(e)); a 30-day operational log; a DPIA before go-live.

- Every answer shows the AI disclosure (AI Act Art 50(1)) and carries a machine-readable mark (Art 50(2)), the IPTC digital source type "trained algorithmic media", in its markup and each spoken clip.

- France Central is the default region; Azure Policy allows only the EU regions Lantern uses, plus global for Front Door; models use EU Data Zone deployments; data sits behind private endpoints. Recovery is as designed: zone redundancy, 30 days of continuous backup, and an optional read copy and an immutable event archive in the partner region (Sweden Central for France Central).

### Options considered

- Staff through Front Door: their traffic would cross an edge outside the EU Data Boundary.

- Signed C2PA credentials as the mark: heavier, and no standard way yet carries them in an HTML answer.

### Consequences

- Front Door, global and outside the EU Data Boundary, is the stated exception: a visitor's question crosses it in transit, and nothing is kept there.

- The event store and its archive hold staff names and parties to deposits and licences; erasure cannot reach the archive within its retention (365 days by default), set by the museum with its DPO.

### Evidence from our trial

- The AI disclosure appeared on 60 of 60 answer pages in a full run (measured in our trial).

### In one breath

Staff use Entra ID with MFA from the museum's network, services use managed identities, visitors stay anonymous, and data stays in the EU but for Front Door, which keeps nothing.

## ADR-008: The guide drafts and checks every answer in English, then translates only an answer that passed

**Decision in one line:** Echo drafts and checks every answer in English against the records it cites, retries once, and translates only an answer that passed.

### Context

The records are French, visitors write in twelve languages, and the museum will not accept invented art history. Echo, the visitor guide, works at a fixed level: it answers from the validated records and refuses beyond them.

### Decision

- Screening comes first: an empty question or one over 300 characters is refused; questions of authenticity, attribution, value, price, quality or taste go to a person before any model call.

- The model puts the question into English, to draft and check, and French, to search the public index. A question with nothing above the relevance floor, or naming an event the records do not hold, is refused before drafting.

- The check: every number must be in the cited passages, as must at least 55 % of the scored English content words, found as written, as a cognate or through a museum vocabulary from English to French. Content Safety's groundedness detection does the check where configured, else the local check.

- A failed draft gets one stricter retry; the number rule never relaxes. If both fail, a question about one field of a named work gets the record's own value, quoted and cited; any other gets the hand-off to a person.

### Options considered

- No automated check: nothing would stand between an invented fact and the visitor.

- A check per language: twelve checks to build and tune, whose scores do not compare.

- A model judge on every answer: one more call while the visitor waits; it runs offline as the evaluator.

- Drafting in French: Content Safety's groundedness detection reads English only.

### Consequences

- English is checked against French ("watercolour" against « aquarelle »): the museum vocabulary bridges them.

- A question that names an exhibition by an English translation of its title goes to a person rather than risk a wrong match.

- The translation is not re-checked at run time, so code puts back titles, inventory numbers and citation marks.

### Evidence from our trial

- With the museum vocabulary, a full run answered all 49 in-corpus questions in twelve languages (measured in our trial).

- Off-corpus questions refused: 11 of 11, with 0 leaks (measured in our trial).

- Foundry's groundedness evaluator scored the answers at a mean of 4.91 of 5 (measured in our trial).

### In one breath

Echo drafts every answer in English from the records it found, checks it there, and translates only an answer that passed: one check, one score, twelve languages.

## ADR-009: The guide's own model handles twelve languages, with no translator service

**Decision in one line:** Echo reads the language from the question, its own EU-processed model translates in and out, and duty sentences are fixed in each language.

### Context

The museum wants twelve languages: French, English, Spanish, German, Italian, Portuguese, Dutch, Chinese, Japanese, Korean, Arabic and Russian. The records are French, and every language carries the AI Act's and GDPR's duties.

### Decision

- Echo translates with the model it already calls, gpt-5.4 on an EU Data Zone deployment, through Foundry's AI Gateway: no translator service receives a visitor's words.

- Echo reads the language from the visitor's words: the script for Japanese, Korean, Chinese, Arabic and Russian, a short word list for the seven Latin-alphabet languages, else the browser's language. A picker overrides it.

- The question goes into English and French before the search, the checked answer into the visitor's language after it: 2 model calls for an English question, 3 for French, 4 for the other ten.

- A title, inventory number or citation mark that a translation drops is put back in code.

- The duty sentences (the AI disclosure, the hand-off to a person, what the guide is, the free-image line) are written once in each language and never generated.

- The whole page follows the visitor's language, Arabic right to left; titles stay as catalogued, with an "Unofficial translation (AI)" line beneath.

### Options considered

- Azure AI Translator: one more resource, role and processor of visitors' words, at $225–470 a month at list prices (our estimate). It stays the fallback for any language the evaluation finds weak.

- A model-written disclosure and hand-off: they carry a legal duty and a promise of help, so they never vary.

### Consequences

- Translation adds model calls: at about 1,480 tokens a question, the visitor project's 150,000 tokens a minute carries about 101 questions a minute, and the answer cache serves repeats.

- Model translation is not deterministic: names, dates and times are kept by instruction only.

- A Japanese question in Chinese characters alone reads as Chinese; the picker overrides it.

### Evidence from our trial

- 49 of 49 answerable questions in twelve languages resolved without a hand-off, every language at 100 % and French 17 of 17 (measured in our trial).

- A judgement question asked in Japanese went to a person in 0.03 s, before any model call (measured in our trial).

### In one breath

Twelve languages, one model, no translator service: the model that drafts the answer translates it, code puts back what must not be lost, and duty sentences never vary.

## ADR-010: Measures read where their truth lives, in two views, with alerts

**Decision in one line:** Lantern reads decisions from the ledger, behaviour from one Log Analytics workspace and quality from dated evaluation runs, in two Workbench views, with alerts.

### Context

The museum set four outcomes: cataloguing throughput up five times, provenance research time down 60 %, visitor satisfaction up with multilingual guidance, and new licensing revenue. One requirement must never fail: no invented art history. A target that no board shows and no run has measured cannot be defended.

### Decision

- The Workbench's Dashboards tab counts the museum's decisions from the ledger, with no second store, for the Director, the Head of Collections and the rights officer; a visitor box adds the guide's figures.

- Application Insights and one Log Analytics workspace, local authentication off, keep logs and traces 30 days, one trace per visitor question. The IT team's view links to an Azure Monitor workbook: latency per language, errors, tokens a minute against each cap (visitors 150,000, staff 50,000).

- Dated evaluation runs measure quality and the headline outcomes against their targets, and every run is kept. Visitor satisfaction is surveyed once the guide opens to visitors, after the pilot.

- Alerts: availability from three EU locations every 5 minutes; 5xx and p95 per app (8 s visitor page, 3 s Workbench); agent host stopped or restarting; publishing stalled or failed; the event archive's lag; monthly budget.

- No visitor text in any log: the guide logs a salted hash of the question, the gateway no headers, bodies or client address.

### Options considered

- One Azure Monitor workbook for both views: it cannot read Cosmos DB, so decisions would need a second copy.

- Business measures as telemetry: two truths, and a 30-day log cannot back a go/no-go that looks back months.

- A BI tool over a copied ledger: a new service, readers to license, decisions outside the ledger's rules.

- Container Apps' HTTP logs as the visitor log: each record carries the client's IP chain, which is personal data.

### Consequences

- One truth per number: the board and the publishing gate read the same events.

- A parsed log line is a contract: line and query change in the same release.

- Budgets are evaluated every 24 hours, so the real-time spending ceiling is the gateway's token cap.

### In one breath

Every number is read where its truth lives: decisions from the ledger the publishing gate reads, behaviour from one log workspace, quality from dated evaluation runs. Alerts tell the IT team first.

## ADR-011: Rules decide rights, people own the exceptions, the curator signs separately

**Decision in one line:** Cachet's rule table decides every object's rights without a model; the rights officer owns the exceptions; only the publishing sequence publishes.

### Context

The museum wants a rights check in the loop for every published asset. When rights change, the public copy must follow within a minute.

### Decision

- Cachet works at a fixed level, within the museum's policy: its rule table, a pure function of the current record and the date, decides; no model does. Until the rule has decided, an object is "not cleared" and cannot be published.

- Each decision names its rule and version, and carries two licences (text and photograph) and a travel permission.

- Doubtful cases (undetermined works, identifiable people in photographs, out-of-commerce works) go to the rights officer, who confirms, overrides with a reason, or decides again; a person's decision stands.

- A deposit blocks nothing; copyright decides. Its owner is credited and must agree to an onward loan or commercial licence. The deposit field is a place: a work placed elsewhere stays the museum's own. A donor's lending ban makes the loan planner answer no.

- The curator's signature is a separate gate: the publishing sequence publishes only with both, and withdraws the copy and Cachet's open licences when either fails.

- Microsoft Entra ID app roles, with MFA by Conditional Access, keep rights and signature apart.

### Options considered

- A model decides: a legal decision must be the same every time, so a model would be checked against the table anyway.

- Manual clearance: people's time goes on cases the table settles in hundredths of a second.

- Publish by default, remove on complaint: against the museum's rule, "we would rather publish less than publish something we cannot defend".

- One combined approver: rights are a legal judgement, the signature a scientific one.

### Consequences

- A rule knows only what the record says, so doubtful cases go to a person.

- The policy is code: decisions carry the rule version, and unit tests pin the rules.

- One person may hold both roles, such as the Head of Collections; each act is still a separate named, dated event.

### Evidence from our trial

- On 501 real records, the rules left 66 (13.17 %) for a person's judgement (measured in our trial).

- A blocking rights decision removed the public copy by the 60-second check; the reverse restored it (measured in our trial).

### In one breath

A rights decision is legal, so the museum's rule table decides, not a model; the rights officer owns the exceptions, the curator still signs, and only the publishing sequence publishes.

## ADR-012: Practical information is its own record kind, published through the same gate

**Decision in one line:** Practical information is held as records that travel the same path to the public as objects, not as text in the guide's prompt.

### Context

Echo, the visitor guide, must answer questions about the museum itself: hours, closing days, tickets, access, services, tours and exhibitions. At a real desk these are most of the questions.

### Decision

- Practical information is its own record kind, with a category and, when time-bound, an end date.

- It travels the same path as an object: registered, cleared by rule as the museum's own text, signed in the Workbench and published only by the publishing sequence.

- The guide searches it in the same public index. A filter drops entries past their end date, so the model never judges them.

- The museum's website CMS and ticketing system feed it; production holds no synthetic record.

### Options considered

- Text in the system prompt: unauditable, ownerless, a redeploy per holiday closure, and impossible to evaluate per record.

- A separate index loaded by a script: a second writer to the public copy.

### Consequences

- Time-bound entries need an end date, and drop out when it passes.

- Answers cite the practical information with the date it was updated.

### In one breath

Everything the guide says in public, a painting's label or Tuesday's closing time, went through the same approval gate.

## ADR-013: One status per record, three assistant lanes, two gates before publication

**Decision in one line:** Each record has one status; three lanes show what the cataloguing, provenance and rights assistants found; a curator decides once, and only the publishing sequence publishes.

### Context

A curator must see every assistant's finding before signing. A provenance finding, such as a 1933–45 gap, is a publication gate and must not arrive after the decision.

### Decision

- One ladder, folded from the record's events: Registered → Imported → Proposed → Validated → Published (→ Withdrawn). Only people move it past Proposed: a named curator signs (gate 1); the publishing sequence publishes for them (gate 2).

- Three lanes, derived from events: cataloguing (Folio, checked by Loupe), provenance (Trace) and rights (Cachet), each not started, awaiting review or reviewed.

- The ledger's change feed starts the assistants when a record arrives; a person can ask again from the Workbench. The agent host runs them in turn, each writing its own event; a failing lane never stops the others, and any one can rerun alone.

- Trace reads the provenance fields that arrive with the record, not Folio's draft, so its flag is in view before the curator signs.

- Each assistant works at a fixed level and writes only its own events. Maquette, the planning assistant, writes nothing.

- The publishing sequence publishes only a signed record with rights clear for the text, no open provenance or content flag, still in the collection; it records why it holds anything back, and withdraws what loses a condition.

### Options considered

- Two stages, cataloguing then provenance: the provenance gate would arrive after the curator decides, behind the cataloguing backlog.

- No lanes, only proposals: rights and provenance would surface only when a publication failed.

- A parallel fan-out: shorter per object, but one host running them in turn is simpler and keeps the lanes independent in failure.

### Consequences

- The host runs one replica by design, scaling up, not out; lanes are independent in failure, not in time.

- A new proposal on a published record changes nothing public until a person validates it.

- Only people move the record: the host's writer refuses every person's event, and only the publishing sequence's identity writes the public copy.

### Evidence from our trial

- The rights of 363 works were decided again by Cachet alone, without re-running the other assistants (measured in our trial).

### In one breath

One record, one status, and three assistants whose findings sit beside it before the curator signs; publication runs only when the curator has signed, the rights are clear and no provenance flag is open.

## ADR-014: Echo keeps its own semantic answer cache and never serves a withdrawn record

**Decision in one line:** Echo reuses a checked answer only for the same question, language, work and day, once every cited record is confirmed public and unchanged.

### Context

Each answer costs Echo, the visitor guide, two to four model calls and two to three searches; visitors ask the same things. A cache must never quote a withdrawn record, outlive a day's information or keep visitors' words.

### Decision

- Azure Managed Redis, Balanced B1 with high availability and RediSearch, shared by all the guide's replicas.

- After the safety screen, before any translation, search or model call, the question is embedded (text-embedding-3-large) and matched within its language, work, day and guide version.

- An answer is served only at cosine similarity ≥ 0.95, once one search by ids in the public index returns every cited record unchanged and the question's numbers, names and titles appear in the answer or its records. A withdrawn work never returns, so it is never quoted.

- Only checked, cited answers are stored, never the question's words, and never for a question with personal details. Answers about the day expire at midnight in the museum's time zone, others within 24 hours.

- It fails open: 0.3 s timeout, no retries, 60-second cool-down.

- No access keys: Entra ID admits the guide's identity alone, over a private endpoint.

### Options considered

- API Management's semantic cache: the gateway sees model calls, not answers, cannot drop an answer when a cited work is withdrawn, and would keep visitors' words.

- In memory, per replica: each of 2–10 replicas learns alone; every revision empties it.

- Cosmos DB vector search: the guide has no role on the ledger, by design.

### Consequences

- A repeat skips the model calls, spending no tokens against the visitor cap.

- The floor, the partition and the word checks guard against wrong matches; hits are audited against an uncached re-ask.

- Misses add an embedding and a round trip; each deploy empties the cache.

- An embedding derives from a visitor's words, so it is treated as theirs.

### Evidence from our trial

- An answered question takes about 1,480 tokens and p50 3.3–3.6 s for a single visitor (measured in our trial).

- 40 % of visitor questions are repeats a cache can serve (our estimate).

- With the cache unreachable, the guide still answered, in 4.5 s (measured in our trial).

### In one breath

The cheapest answer is one already checked, reused only for the same question, language, work and day while every cited work stays public; if the cache is down, Echo answers as before.
