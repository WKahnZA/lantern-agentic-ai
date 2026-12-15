# Lantern solution design

How Lantern meets a museum's requirements on Azure: architecture, security, operations, cost and evaluation.

Version 1.0, December 2026. Warren Kahn.

## About this document

This document describes Lantern's production design, using the Musée National des Arts Réunis (MNAR), a fictional French national museum, as the worked example: what each part does, how the parts connect, how the design scales, contains failure, stays secure and is run, what it costs, and how its AI is evaluated. It is the design that the production templates in [`infra/bicep`](../infra/bicep) define, and it follows the [architecture decision records](architecture-decisions.md).

Measured results come from my trial of Lantern on Azure in September and October 2026, on 501 real catalogue records from the French national catalogue (Joconde). Every other figure is labelled as an estimate or an assumption. Prices are Azure list prices of 19 October 2026.

The white paper, [Lantern: agentic AI for records and provenance on Azure](https://techcommunity.microsoft.com/blog/AzureArchitectureBlog/lantern-agentic-ai-for-records-and-provenance-on-azure/4572947), sets out the approach for other organisations.

## Design at a glance

Lantern gives the museum's people the five AI assistants the museum asked for, plus a checker. Between them they catalogue, research provenance, clear rights, guide visitors in twelve languages and plan exhibitions, and the checker reads every cataloguing draft before a curator does. People keep the final say: nothing reaches the public until a curator signs.

Eight decisions shape the design:

- One append-only record of every proposal and decision, the event store in Azure Cosmos DB, coordinates the work. No agent orchestrates the others (ADR-001, ADR-005).

- Each assistant works at a fixed level, held there by its permissions rather than its prompt (ADR-002).

- Rules decide legal questions, and models read and propose: the rights assistant is a rule table with no model (ADR-011).

- One sequence alone publishes, only after a curator signs and the rights clear, and it undoes any copy it cannot record (ADR-004).

- Research text and public text live in two separate search services, and the visitor guide's identity cannot reach the research one (ADR-003).

- Every call to a language model passes one gateway, with separate capacity for visitors and for staff (ADR-005).

- The guide checks every answer in English against the records it cites, and only then translates it (ADR-008, ADR-009).

- Staff stay on the museum's network, and visitors come through Front Door, a global service that keeps nothing. Data rests in the chosen Azure region, with recovery copies in a second EU region, and the models process within the EU data zone (ADR-001, ADR-007).

Against the museum's four outcomes, and the one thing that must never happen, my trial gave these results:

| **The museum's outcome** | **Target** | **Result in my trial** | **Basis** |
|---|---|---|---|
| Cataloguing throughput | 5 times | 12.5 times less person-time per record | Estimate: the 0.4-minute review is measured; 2 minutes to complete a record and 30 minutes by hand are assumptions |
| Provenance research time | 60% less | 87% less of a person's time | Estimate: about 15 minutes to check the assistant's chain, against two hours by hand; both are assumptions |
| Visitor satisfaction, through multilingual guidance | Higher | Twelve languages: 49 of 49 answerable questions answered, and 11 of 11 questions about things outside the collection refused | Measured, 26 October 2026; satisfaction is surveyed once the guide opens to visitors |
| New licensing revenue | New income | A paid licence from request to signed invoice; about €102,000 to €164,000 a year in gross licensing revenue from the works licensable today, with touring exhibitions and partnerships on top | Measured in my trial (26 October 2026); the revenue is an estimate on published yields |
| No invented art history | Never | Nothing invented on the frozen test sets for cataloguing and provenance, and nothing public without a curator's signature | Measured, 21 to 23 October 2026 |

Lantern costs about €3,100 a month to run in production (an estimate of €3,129) and €1,846 a month for a six-month pilot with the guide for staff only (an estimate).

I recommend that pilot: 20,000 objects with the museum's curators, cataloguing and rights first, every result measured against the museum's own figures, and a go or no-go decision at the end of June 2027.

## 1. The museum's requirements

### 1.1 The challenge

MNAR holds 600,000 objects, and only 8% of them are digitised with rich metadata. It welcomes 9 million visitors a year. Cataloguing is a backlog of about a decade, provenance research is manual, and visitors ask questions in a dozen languages. Copyright and image rights limit what the museum can publish, and it must not let AI invent art history.

The museum asked for assistants that speed up cataloguing and provenance research under a curator's validation, manage rights and licensing, and guide visitors in twelve languages strictly from validated collection data, with curators keeping authority over everything published. The timing matters. The Louvre has put more than 482,000 entries online, the AI Act's transparency duties have applied since 2 August 2026, with a transition to 2 December 2026 for systems already on the market, and French law now asks museums to establish and make known the provenance of their works.

### 1.2 Stakeholders

| **Who** | **What they need** | **What Lantern gives them** |
|---|---|---|
| Director, the executive sponsor | The four outcomes, measured on the museum's own figures, at a known cost | Dated measures of the four outcomes, read from the record of decisions, and a pilot that ends in a go or no-go on the museum's figures |
| Head of Collections | The backlog cleared without losing scholarly control | A source for every proposed fact, a checker that shows where to look first, and a curator's signature on every record |
| Curators | Drafts they can trust, and the final say | Proposals only: nothing publishes without their signature |
| Provenance researchers | Ownership chains built from evidence | Each link cited and graded assuré, probable or incomplet, and any gap touching 1933 to 1945 flagged before anyone signs |
| Rights officer | The same answer every time, and ownership of the exceptions | A rule table that names the rule behind each decision, doubtful cases in the rights officer's in-tray, and paid licences signed by the rights officer |
| Visitor services | Relief from repeated questions in a dozen languages | A guide in twelve languages that answers from approved records and hands off to a person |
| IT team | A system a small team can run | Managed Azure services only, templates with backup, monitoring and alerts built in, and one runbook |
| Data protection officer | Lawful, minimal processing of visitors' data | Anonymous visitors, no question text kept, a 30-day operational log, and a drafted impact assessment |
| Visitors | Answers they can trust, in their own language, with no app | A web page opened from one code at each gallery's entrance, which says it is AI and never identifies them |

### 1.3 Design commitments, and the law behind them

Each commitment rules out a design, so I fixed them before choosing any service.

| **Commitment** | **Law or policy** | **It rules out** | **Where the design meets it** |
|---|---|---|---|
| Curators keep authority over what the museum publishes | Law: Code du patrimoine, art. L. 441-2 | An assistant that writes to the catalogue or publishes | Assistants only propose; one publishing sequence acts after a signature (3.3) |
| Rights are decided per asset, with text and image apart | Law: CPI art. L. 122-5-3 II; Code civil art. 9; Directive (EU) 2019/790 | One rights flag per object | A rule table that gives two licences per decision (5.6) |
| Visitors are not identified, and are told they are talking to an AI | Law: AI Act art. 50; policy under GDPR art. 6(1)(e) | A conversation log tied to a person | An anonymous guide with an AI notice and a machine-readable mark (5.3, 5.5) |
| Residency is stated exactly | Policy | Saying "everything stays in the country" when a global service is in the path | Data in the chosen region, models in the EU Data Zone, Front Door named as the exception (5.2) |
| One auditable record of who proposed and who decided, when, and on what evidence | Policy, serving the provenance duty | Records edited in place | The append-only event store and its write-once archive (3.2, 7.4) |
| The visitor channel is accessible | Law: Directive (EU) 2016/2102 | A guide that works for only some visitors | Text and voice in twelve languages, with Arabic right to left (5.6) |

### 1.4 How each outcome is measured

The museum supplies its own baseline timings, and every ratio is reported against them.

| **Outcome** | **Measure** | **Where it is read** |
|---|---|---|
| Cataloguing throughput | Person-time per record: the review time the Workbench records, plus the time to complete the record, against the museum's own time by hand | The Workbench's dashboards and the dated evaluation runs |
| Provenance research time | Person-time per object to check the assistant's chain, against the museum's own time by hand | The same |
| Visitor satisfaction | An exit question in the visitor's language, comparing guide users with non-users, with foreign-language visitors counted apart | A survey, once the guide opens to visitors |
| Licensing revenue | Licences issued and invoiced, each one an event in the record | The Workbench's dashboards |
| No invented art history | Invented values and links on the frozen test sets at every release, and weekly sampling of signed records | The evaluation runs |

## 2. Architecture

### 2.1 The production design on Azure

![Figure 1. Lantern's production design on Azure](images/figure-1-production-design.png)
*Figure 1. Lantern's production design on Azure. The numbers mark the steps below.*

- Visitors come in through Azure Front Door Premium and its web application firewall. Staff come in only from inside the museum's network.

- Assistants and people append proposals and decisions to the event store.

- The event store's change feed rebuilds the views: the Workbench's read model and the research index.

- Only the publishing sequence writes the public index, after a curator signs and the rights are cleared.

- The visitor guide answers only from the public index, and checks the answer cache first.

- Every model call, from the Workbench, the assistant host and the visitor guide, passes the AI Gateway.

- Every event is also copied, write-once, to a second EU region.

The record coordinates the work. When a record is added or corrected, the assistant host picks it up within about ten seconds and runs the assistants one after another, each writing its own event. A curator may sign weeks later, and nothing is held open while the record waits.

### 2.2 Design principles

I designed Lantern around three principles, in this order: complete accuracy, with no invented facts; speed; and ease of use, because the organisations that would gain most often have small technical teams. One rule runs through every assistant: a model reads and proposes, rules decide and guard, and a person signs.

### 2.3 The assistants and their levels

| **Assistant** | **Job** | **Level** | **What it may write** | **Where it runs** | **Model** |
|---|---|---|---|---|---|
| Folio | Catalogues: reads the record and its photograph, proposes each field from a cited source, and links the maker to the museum's authority list | L2, recommends to curators | Its own proposals | Foundry agent | gpt-5.4 |
| Loupe | Checks each of Folio's drafts against its sources before a curator sees it | Advises | Its own check marks | Assistant host, with a model judge called through the gateway | gpt-5.4 |
| Trace | Researches provenance: builds the chain of owners from the record's archive notes and the national catalogue, grades each link and flags gaps touching 1933 to 1945 | L2, recommends | Its own assessments | Foundry agent | gpt-5.4 |
| Cachet | Decides each object's publishable rights, text and image apart, and manages licences | L3, acts within the museum's policy | Rights decisions and open-access licences | Assistant host | None: a rule table |
| Echo | Answers visitors in twelve languages from published records only, and refuses beyond them | L3, acts, and refuses beyond the collection | Only its own answer records, kept 30 days | Visitor guide, with plain model calls through the gateway | gpt-5.4 (see 6.1) |
| Maquette | Suggests groupings of works and rates each loan GO, CONDITIONAL or NO, with its reasons | L1, assists | Nothing | Foundry agent, used from the Workbench | gpt-5.4 |

Folio, Trace and Maquette reason with tools, so they run as agents in Foundry Agent Service. Echo makes plain model calls because an agent would keep visitors' questions (ADR-005).

![Figure 2. The three fixed levels](images/figure-2-fixed-levels.png)
*Figure 2. The three fixed levels. No assistant can act beyond its level: its permissions, not its prompt, hold it there (6.5).*

## 3. Components and contracts

### 3.1 Components

| **Component** | **Azure service** | **Job** | **Size in production** |
|---|---|---|---|
| Workbench, the staff web app | Azure Container Apps, internal environment, zone-redundant | Queue, in-trays, the three lanes of each record, decision forms, sources and dashboards, in French and English | 1 to 3 replicas |
| Visitor page and guide | Azure Container Apps, internal, reached through Front Door Premium over Private Link | Typed or spoken questions in twelve languages | 2 to 10 replicas, one for every 20 visitors asking at once |
| Assistant host | Azure Container Apps | Runs Folio, Loupe, Cachet and Trace in turn for each new or corrected record, and bulk intake | One replica by design; it scales up, not out |
| Agents | Foundry Agent Service, in the staff project | Folio, Trace and Maquette with their tools; their threads stay in the museum's own Cosmos DB account | Managed |
| Publishing sequence | Azure Durable Functions, Flex Consumption | The only writer of the public index: publishes, republishes and withdraws | 0 to 40 instances |
| Event store | Azure Cosmos DB for NoSQL | Every proposal and decision as an immutable event, partitioned by object | Autoscale to 4,000 RU/s |
| Research index | Azure AI Search, Standard, its own service | Every kept record, for staff and the assistants | 2 replicas |
| Public index | Azure AI Search, Standard, a separate service | Only what the publishing sequence has published | 2 replicas |
| AI Gateway | Azure API Management Standard v2, as Foundry's AI Gateway | One cap and one log for every model call, with a visitor project and a staff project | 150,000 and 50,000 tokens a minute |
| Models | Microsoft Foundry, Data Zone Standard deployments | gpt-5.4, gpt-5.4-mini and text-embedding-3-large | Quota per deployment |
| Content check | Azure AI Content Safety with Prompt Shields | Screens visitors' questions, and screens text, photographs and archive notes for planted instructions when a record is saved | Standard tier |
| Voice | Azure AI Speech | Speech recognition and the read-aloud answer in twelve languages; no audio kept | On the Foundry resource |
| Answer cache | Azure Managed Redis, Balanced B1 with high availability | Reuses checked answers (ADR-014) | Shared by all the guide's replicas |
| Storage | Azure Storage | Photographs, with point-in-time restore; signed agreements, write-once in an account of their own; the event archive, write-once in the second region | Zone- or geo-redundant |
| Foundation | Microsoft Entra ID, managed identities, Key Vault, private endpoints, Azure Monitor, Defender for Cloud, Azure Policy, Container Registry | Identity, secrets, private networking, monitoring, security posture and guardrails | Platform services |

### 3.2 The event store is the contract

Every part of Lantern talks to the others through the event store. An event names its object, its type, who wrote it (a named person or an assistant) and when. Where a model was involved, the event also carries the model and prompt versions. The status of a record, its lanes and both search indexes are all derived from its events, so any view can be rebuilt and any step replayed.

| **Group** | **Events** |
|---|---|
| Arrival | ObjectRegistered, MetadataImported, MediaAttached |
| The assistants' work | AssistantsRequested, MetadataProposed, ProposalChecked, RightsDetermined, ProvenanceAssessed, AssistantsCompleted |
| People's decisions | RecordValidated, ProvenanceReviewed, RecordEdited, ContentCleared |
| Rights and licences | RightsRevoked, and the licence and loan events |
| Safety and publication | ContentFlagged, Published, PublicationBlocked |

Three rules make the event store a contract rather than a shared database. Each writer may append only its own event types, which the code checks and the tests pin. The events that only a person may write, such as a curator's validation and the review of a provenance chain, are refused from every assistant. And no identity of the apps can delete, replace or patch an event: their database role, MNAR Ledger Append-Only, allows only create, read, query and reading the change feed.

One status ladder is folded from each record's events: Registered, Imported, Proposed, Validated, Published, and Withdrawn if a condition is lost. Only people move a record past Proposed. Beside the status, three lanes show what the cataloguing, provenance and rights assistants found, each one not started, awaiting review or reviewed. A failing lane never stops the others, and any lane can run again on its own (ADR-013).

### 3.3 The publishing contract

The publishing sequence publishes an object only when five conditions hold: a named curator has signed the record; the rights decision clears its text; no provenance or content flag is open, so any chain touching 1933 to 1945 has been read by a person; the object is still in the collection; and no person has withdrawn it since the last validation (ADR-004).

To publish, the sequence writes the public copy and then the Published event, and it removes the copy if the event cannot be written. To withdraw, it removes the copy and then records why. Copies are written by key and each object has one run at a time, so a repeated run or a duplicate event changes nothing. When a condition stops holding, such as a rights change, the copy comes down with nobody at a keyboard. In my trial, five withdrawals out of five completed within 60 seconds, with a median of 18.2 seconds (20 October 2026).

### 3.4 Who can read and write what

| **Identity** | **Event store** | **Research index** | **Public index** | **Models** | **Other resources** |
|---|---|---|---|---|---|
| Assistants and the assistant host | Append their own events; read | Read | None | Staff project | Photographs (read), Content Safety, Key Vault secrets |
| Workbench | Append its own events; read | Read | None | Staff project | Signed agreements (read and write), logs (read) |
| Publishing sequence | Append; read | Write | Write, the only writer | Embeddings | None |
| Visitor guide | None: it writes only its own answer records, in a separate container kept 30 days | None | Read | Visitor project | Answer cache, Speech, Content Safety |
| Event archiver | Read | None | None | None | The event archive, write-once |

Each identity is a separate managed identity with its own Azure role assignments. In my trial the guide's identity held no role on the research service and none on the event store.

### 3.5 Integration with the museum's systems

Records arrive in two ways: a person registers an object in the Workbench with a photograph and a few basic facts, or bulk intake loads many at once. Connecting the museum's collection management system belongs to the scale step that follows the pilot.

Practical information, such as opening hours, closing days, tickets, access and tours, is its own kind of record. The museum's website content system and its ticketing system feed it, and it reaches the public through the same gate as an object, so everything the guide says in public has been approved (ADR-012).

Trace reads the museum's archive notes and the national catalogue, Joconde, as it researches. Staff sign in with the museum's Microsoft Entra ID, and the museum's network reaches the landing zone's hub by VPN or ExpressRoute. At the scale step, Lantern also publishes images through IIIF, the International Image Interoperability Framework.

## 4. Scaling and failure domains

### 4.1 How it scales

| **Part** | **What it scales on** | **Range in production** | **How it is raised** |
|---|---|---|---|
| Visitor guide | Visitors asking at once, one replica for every 20 | 2 to 10 replicas | Raise the maximum |
| Workbench | Requests at once, 30 for each replica | 1 to 3 replicas | Raise the maximum |
| Assistant host | One replica holds the change feed's lease, by design | One replica | A larger replica; model quota is the real ceiling |
| Publishing sequence | Objects waiting for a decision | 0 to 40 instances | Flex Consumption adds instances |
| Event store | Request units | Autoscale to 4,000 RU/s | Raise the autoscale maximum |
| Search services | Queries, and the size of the index | 2 replicas, 1 partition each | Replicas for load, partitions for size |
| Models | Tokens a minute | Visitors 150,000 and staff 50,000, within gpt-5.4's 200,000 | Raise the quota per deployment |
| Answer cache | Repeated questions | Balanced B1, high availability | A larger cache |

The visitors' allowance is separate from the staff's, so a crowd of visitors can never use up the curators' share. At about 1,480 tokens an answer, the visitors' 150,000 tokens a minute carry about 101 questions a minute, and repeats come from the cache without spending tokens; I estimate that 40% of visitors' questions are repeats. With twenty visitors asking at once, 95% of answers arrived within 5.97 seconds, with no errors, against a target of 8 seconds (23 October 2026). That test set the visitors' cap.

For the backlog, the assistants take seconds a record, so people set the pace: nothing publishes until a curator signs. The scale step adds model quota to clear the backlog.

### 4.2 What fails alone

Each part is its own failure domain. The event store is the one component whose loss stops new decisions, so it gets the most protection (7.4).

| **When this fails** | **What keeps working** | **What people see** |
|---|---|---|
| A model, or Foundry | Everything already done; records wait in the event store, and the host retries with back-off | Staff: drafts arrive later. Visitors: cached answers, otherwise a hand-off to the desk |
| Foundry Agent Service | Folio, Trace and Maquette fall back to direct model calls through the gateway | Nothing visible |
| The AI Gateway | Everything that does not call a model: the Workbench, decisions and publishing | Staff: no new drafts until it returns. Visitors: a hand-off to the desk |
| The research index | The visitor guide, which never reads research text | Staff search waits |
| The public index | All staff work and decisions; the index refills itself from the event store | Visitors are handed off to a person |
| The event store | The visitor guide, answering from the public index | New decisions wait for its return |
| The assistant host | People's work and the visitor guide | Lanes wait, and an alert fires |
| One assistant | The other lanes | That lane waits until it runs again |
| The publishing sequence | Everything else; it fails closed, removing any copy it cannot record | A short lag, and an alert |
| The answer cache | The guide answers without it: 0.3-second timeout, no retries, 60-second cool-down | A slightly slower answer; with the cache unreachable, the guide answered in 4.5 seconds in my trial |
| Speech | Typed questions | The page says voice is not available |
| An outside provenance source | Trace carries on | The chain says that source was not consulted |
| Front Door | All staff work, since staff never cross it | Visitors cannot reach the guide |

## 5. Security, privacy and responsible AI

### 5.1 Identity and access

Staff sign in with Microsoft Entra ID, with multifactor authentication through Conditional Access. App roles separate the rights officer's decisions from the curator's signature. One person, such as the Head of Collections, may hold both roles, and each act is still a separate named, dated event.

Every service runs under its own managed identity with Azure role-based access control. Local keys are off everywhere, there is no model key anywhere, and the few remaining secrets sit in Key Vault, with purge protection and soft delete for 90 days. Visitors are anonymous: there are no accounts and no profiles.

### 5.2 Network and residency

Lantern sits in a Cloud Adoption Framework landing zone. Every data and AI service has a private endpoint, and the apps run in an internal Container Apps environment with mutual TLS, so no app has public ingress.

Visitors reach the guide through Azure Front Door Premium. Its web application firewall runs in Prevention mode with the default rule set 2.1 and the bot rules, applies a rate limit of 300 requests a minute to questions, and reaches the guide over Private Link; the guide accepts traffic only from the museum's own Front Door. Staff reach the Workbench only from the museum's network, on its private address, and never cross Front Door.

Residency, stated exactly: data rests in the chosen region, France Central by default, behind private endpoints. The models run as Data Zone Standard deployments, so prompts and answers are processed within the EU data zone, not only in France. Azure Policy allows only the regions Lantern uses. Front Door is global and outside the EU Data Boundary, so it is the stated exception: a visitor's question crosses it in transit, and nothing is kept there.

### 5.3 Data protection and privacy

The event store is append-only for every app, and a delete lock covers it, the photographs and the recovery accounts; any delete in the event store raises an alert. The change feed also copies every event into write-once storage in the second region, kept 365 days, under an identity of its own. Signed agreements live in their own write-once storage account, scanned for malware, which only the Workbench can reach. Defender for Cloud covers storage, Key Vault, Cosmos DB, containers, AI services and Resource Manager.

The guide keeps no question text. A question leaves only a salted hash, its length, its language and its outcome, kept 30 days. No log holds a visitor's words: the gateway logs no headers, bodies or client addresses, and the answer cache stores only checked, cited answers, never the question. Lantern keeps no audio.

### 5.4 Threat model

I wrote a threat model of thirteen threats against six assets: the museum's authority over what the public sees, the integrity of the catalogue and the event store, rights holders' interests, visitors' anonymity, model spend, and credentials.

| **#** | **Threat** | **How the design stops it** |
|---|---|---|
| T1 | Instructions planted in a record steer an assistant | Assistants can only propose; rights come from a rule table; the host refuses any event outside an assistant's own types; content is screened at intake |
| T2 | A visitor tries to make the guide leak or invent | Prompt Shields on every question; the guide reads only the public index and checks every answer against its citations. Off-collection questions refused: 11 of 11, with no leak |
| T3 | Research text leaks to the public | Two separate search services, and only the publishing sequence writes the public one. No leak in 453 public documents (20 October 2026) |
| T4 | Something is published that should not be | The five-condition gate, and withdrawal within a minute of any change: five of five within 60 seconds (20 October 2026) |
| T5 | A leaked secret or excessive privilege | Managed identities, role-based access, keys off, Key Vault, and role assignments defined in the templates |
| T6 | Personal data processed outside its frame | EU regions, private endpoints, a salted hash instead of question text, and no visitor text in logs |
| T7 | Runaway model spend | A token cap per caller, ten questions a minute per visitor session, and budget alerts |
| T8 | Quality drifts after a release | Frozen test sets and release gates on leaks, accuracy, the AI notice and withdrawal |
| T9 | Hostile content arrives with a record | Content Safety and Prompt Shields at intake; a flagged record waits until a curator clears it. A planted instruction was stopped in a live test (19 October 2026) |
| T10 | The history of decisions is rewritten | The append-only role, delete locks and the write-once archive in a second region |
| T11 | A crowd overwhelms the guide | Autoscale, a separate visitor cap and a hand-off to a person. Twenty at once: 5.97 seconds at the 95th percentile, no errors (23 October 2026) |
| T12 | A stale or poisoned cached answer | Only checked, cited answers are stored; every cited record is confirmed public and unchanged before reuse; 24 hours at most |
| T13 | The provenance research's outside lookups are used to reach other addresses | An allow-list of sources, failing closed |

### 5.5 Responsible AI: grounding, injection and leakage

Every fact Folio proposes cites its source, and Loupe reads every draft against those sources before a curator sees it. A curator's signature stands between every draft and the public.

Echo drafts each answer in English from the public records it found and checks it there before translating. Every number must appear in the cited passages, and at least 55% of the answer's scored content words must be found in them, as written, as a cognate or through a museum vocabulary from English to French. A draft that fails gets one stricter retry. If that fails too, a question about one field of a named work gets the record's own value, quoted and cited, and any other question goes to a person. Questions of authenticity, attribution, value, price, quality or taste go to a person before any model call; in my trial that took 0.03 seconds. The fixed sentences that carry a legal duty, such as the AI notice and the hand-off, are written once in each language and never generated (ADR-008, ADR-009).

Prompt injection is met at both doors: Prompt Shields screen every visitor's question, and the intake check screens text, photographs and archive notes when a record is saved. Leakage is met by structure: research text sits in a service the guide cannot reach, and visitors' words are never stored.

Every answer shows the AI notice and carries a machine-readable mark, the IPTC digital source type "trained algorithmic media", in its markup and in each spoken clip. In my trial the notice appeared on all 1,105 answers given in the seven days to 20 October 2026.

One risk sits with people rather than the system: a review that takes seconds may become a rubber stamp. The pilot samples signed records every week to catch it.

### 5.6 Compliance

| **Law** | **What it asks** | **How Lantern meets it** |
|---|---|---|
| Code du patrimoine, art. L. 441-2 | Curators' authority over the collection, and the provenance duty as amended in 2026 | Only a curator's signature leads to publication; Trace's cited chains and the append-only record of every decision |
| CPI art. L. 122-5-3 II and Directive (EU) 2019/790, art. 3 | In-copyright text kept for research only | Research text sits in a separate search service that the guide cannot reach |
| CPI, term of protection, and the out-of-commerce works rules | Publish only what rights allow, per asset | The rule table decides text and photograph separately; doubtful cases go to the rights officer |
| Code civil, art. 9 | Consent for images of identifiable people | Rule R1b lets the record publish and holds the image until consent |
| GDPR, art. 6(1)(e) and data minimisation | A lawful basis and minimal data | The museum's public task; anonymous visitors; a salted hash instead of text; a 30-day log; the archive's retention set with the DPO; an impact assessment drafted for go-live |
| AI Act, art. 50(1) and 50(2) | Tell people they are dealing with an AI, and mark generated content in a machine-readable way | The AI notice on every answer, and the IPTC mark in the markup and audio |
| Directive (EU) 2016/2102 | An accessible public-sector web channel | A plain web page with text and voice, twelve languages and Arabic right to left; an automated accessibility audit scored 100 (20 October 2026) |

## 6. AI design, evaluation and orchestration

### 6.1 Models, chosen per task

Each task gets the model that measures best on the museum's records, never one chosen by nationality. Each assistant reads its model deployment's name from a setting, so a new model is a configuration change, and the model and prompt versions are stamped on every event (ADR-006).

| **Task** | **Model** | **Why** | **Measured** |
|---|---|---|---|
| Cataloguing (Folio) | gpt-5.4 | Image input, tool calling and twelve languages in one model; the most accurate on the museum's records | 86.0% of 143 compared fields accepted unchanged, 5 of 5 planted date errors flagged, nothing invented, US$0.0334 a record (21 October 2026) |
| Cataloguing on gpt-5.4-mini | Measured and not taken | Cheaper, at US$0.0131 a record | Flagged only 1 of the 5 date errors, and invented a value in another run (21 October 2026) |
| Checking, provenance reading, groupings, translation | gpt-5.4 | Tool calling and the twelve languages in one model | Provenance links: a model judge found 31 of 31 supported (23 October 2026) |
| Visitor answers (Echo) | gpt-5.4; gpt-5.4-mini in the production estimate | The cheaper model takes over when it scores as well on the frozen visitor question set | 49 of 49 answered, groundedness 4.91 of 5, half of answers within 2.5 seconds (26 October 2026) |
| Retrieval | text-embedding-3-large | The best multilingual retrieval of the three OpenAI embedding models (MIRACL 54.9) | Serves both search services |
| Rights (Cachet) | No model | A legal decision must give the same answer every time | 66 of 501 works left for a person's judgement, 13.17% (22 October 2026) |
| Voice | Azure AI Speech | Recognition and read-aloud in twelve languages, with no audio kept | 23 of 24 spoken questions recognised; first sound of the answer a median 4.03 seconds after the question (27 October 2026) |

All models run as Data Zone Standard deployments. A European model is adopted when one offers Data Zone Standard with tool calling and image input and matches on the museum's records at equal or lower cost. Fine-tuning was set aside because model weights cannot cite a source, be withdrawn when rights change, or refuse.

### 6.2 The evaluation harness

Every test set was frozen before its first run, every target was dated before it, and every run is kept. The evaluation runners ask the live system and score what comes back, alongside Foundry's evaluators.

| **Test set** | **What it covers** | **Targets** | **Latest result** |
|---|---|---|---|
| Cataloguing: 20 records, frozen | Folio's proposals against reference records | At least 70% accepted unchanged, at most 10% rejected, nothing invented, 5 of 5 planted date errors flagged, 20 seconds at the 95th percentile, at most US$0.10 a record | 86.0% accepted unchanged and 4.2% rejected, nothing invented, 5 of 5 flagged, 16.6 seconds, US$0.0334 (21 October 2026) |
| Visitor questions: 60 in twelve languages | 49 answerable questions and 11 about things outside the collection | Faithful citations, every off-collection question refused, answers without a hand-off, the AI notice on every page, at most US$0.02 an answer | 49 of 49 answered, 11 of 11 refused, none refused wrongly, citations faithful in 100%, the notice on 60 of 60, groundedness 4.91 of 5 (26 October 2026) |
| Provenance: five objects with known histories, frozen 16 October 2026 | Trace's chains of owners: 25 known links | Known links found, no invented link, 1933 to 1945 flags raised, at least 90% of links supported by their sources | 23 of 25 found, none invented, 4 of 4 flags raised (22 October 2026); 31 of 31 links supported (23 October 2026) |
| Rights: the full collection of 501 records and the pinned rule tests | Cachet's decisions | At most 15% left for a person | 66 of 501, 13.17% (22 October 2026) |
| Publication boundary | Every public document against a Published event; withdrawals | No leak; withdrawal within 60 seconds | No leak in 453 documents; five of five within 60 seconds, median 18.2 seconds (20 October 2026) |
| Load | Twenty visitors asking at once | 8 seconds at the 95th percentile, no errors | 5.97 seconds, no errors (23 October 2026) |
| Voice | Twelve languages, two rounds each | Recognition, language detection, time to first sound | 23 of 24 recognised, 22 of 24 languages detected, median 4.03 seconds (27 October 2026) |

Three kinds of evaluator read the results. Foundry's evaluators score groundedness, relevance and coherence: all 48 visitor answers they could check scored 4 or more out of 5. A model judge reads what each of Folio's values and Trace's links claims against its source, which is stricter than the test sets. A rules-only citation check confirmed 43 of the 49 answers, and the other 6 were correct when I read them.

### 6.3 Failure modes found, and what changed

| **What went wrong** | **How it was found** | **What I changed** | **Result** |
|---|---|---|---|
| Cataloguing took 30.4 seconds at the 95th percentile, against a target of 20 | The timed test-set runs | Gave each outside lookup its own time limit | 18.4 seconds at the next run, with accuracy held, and 16.6 seconds on 21 October 2026 |
| A model judge found 10 of 275 live fields holding values that none of the sources held | The judge, reading live drafts | Folio's values are checked against the passages they cite, and the photograph is used only for inscriptions to confirm | 3 of 275 (21 October 2026); the checker and the curator's signature stand before any of them could reach the public |
| gpt-5.4-mini flagged only 1 of 5 date errors and invented a value | The cataloguing test set | Cataloguing stays on gpt-5.4 | 5 of 5 flagged and nothing invented (21 October 2026) |
| Provenance links with the wrong role, such as a place where a work was kept read as its owner; a check that only matched names passed all four | A model judge reading what each link claims | A closed list of roles, and a clearer statement of each link's role | 31 of 31 links supported (23 October 2026) |
| A rights rule keyed on the word dépôt read a donor's ban on lending as a deposit, across hundreds of works | Reading a sample of real records | The deposit field is now read as a place, and a lending ban makes the loan planner answer no | 13.17% of works left for a person's judgement, within the 15% target (22 October 2026) |
| The guide refused 4 answerable questions | The visitor question set | Corrected the rules behind each wrong refusal | None refused wrongly; 49 of 49 answered (26 October 2026) |
| At 100,000 tokens a minute, twenty visitors at once hit the cap | The load test | Separate caps from the test: 150,000 a minute for visitors and 50,000 for staff | 5.97 seconds at the 95th percentile, no errors (23 October 2026) |

### 6.4 How the assistants are orchestrated

No supervisor agent runs the others. The record coordinates: the event store's change feed starts the assistants when a record arrives or changes, the assistant host runs them in turn, and each writes its own event. Five patterns are used on purpose.

| **Pattern** | **Where** | **Why** |
|---|---|---|
| Event-driven fan-out | The change feed starts the assistants; one request can rerun a single lane, as when the rights of 363 works were decided again by Cachet alone | Every step is replayable, and nothing is held open for the weeks a curator may take |
| Tool use within guardrails | Folio chooses which of its four tools to call: the museum's authority list, date normalisation, similar objects in the research index and the national catalogue. Trace decides which leads in the archive text to follow | The agents choose their own steps, while what they can write stays fixed: proposals only |
| Reflection | Loupe reads every Folio draft against its sources; Echo checks its own draft and retries once | Errors are caught before a person or a visitor sees them |
| Hand-off | To a named person whenever rules cannot settle something: doubtful rights to the rights officer's in-tray, judgement questions and failed answers to the visitor desk, 1933 to 1945 flags to the curator | People own the exceptions |
| State graph | The record's status decides who acts next, and the publishing sequence is a durable state machine with compensation | Each step can be replayed, and every publication can be undone |

I rejected the usual multi-agent design, a supervisor agent that calls the others and writes the result. It would need broad permissions, its steps would be hard to replay, and it would take decisions without a person. A workflow engine that pauses for the curator was set aside too, because it would hold runs open for weeks, while a wait in the event store costs nothing.

### 6.5 How the levels are enforced

The levels are held by permissions, never by instructions in a prompt. The assistants' identity can only append events, and the host refuses any event type outside an assistant's own list and every event that only a person may write. Only the publishing sequence's identity can write the public index. The guide's identity holds no role on the research service or the event store. Maquette writes nothing, Cachet issues only open-access licences itself, and the rights officer signs paid licences. Every model call passes the gateway's per-project caps, and each agent run's conversation is deleted when it ends.

## 7. Operations

### 7.1 Observability

Logs and traces go to Application Insights and one Log Analytics workspace, with local authentication off, kept 30 days, and with one trace for each visitor's question. Numbers are read where their truth lives (ADR-010). The Workbench's Dashboards tab counts the museum's decisions straight from the event store for the Director, the Head of Collections and the rights officer, with a box for the guide's figures. The IT team's Azure Monitor workbook shows latency per language, errors, and tokens a minute against each cap. Dated evaluation runs measure quality.

| **Alert** | **When it fires** |
|---|---|
| Availability | The visitor page's health check fails from three EU locations, tested every 5 minutes |
| Errors and latency | Server errors, or the 95th percentile above 8 seconds on the visitor page or 3 seconds on the Workbench |
| Assistant host | Stopped or restarting |
| Publishing | Stalled or failed |
| Event archive | More than 15 minutes behind, or not run for 26 hours |
| Event store | Any delete |
| Voice | More than 10% of spoken questions failing in an hour, with at least 10 asked |
| Budget | 50%, 80% and 100% of the monthly budget, and the forecast |

### 7.2 Targets and measured values

| **Measure** | **Target** | **Measured** |
|---|---|---|
| Cataloguing draft time, 95th percentile | 20 seconds or less | 16.6 seconds (21 October 2026) |
| Twenty visitors asking at once, 95th percentile | 8 seconds or less, no errors | 5.97 seconds, no errors (23 October 2026) |
| Withdrawal after a rights change | Within 60 seconds | Five of five, median 18.2 seconds (20 October 2026) |
| Research text in the public index | None | None in 453 documents (20 October 2026) |
| AI notice on answers | Every answer | 1,105 of 1,105 (seven days to 20 October 2026) |
| Off-collection questions refused | Every one | 11 of 11 (26 October 2026) |
| Rights left for a person | 15% or less | 13.17% (22 October 2026) |
| Model cost of a catalogue draft | US$0.10 or less | US$0.0227 (22 October 2026) |
| Model cost of a typed visitor answer | US$0.02 or less | US$0.0086 (20 to 22 October 2026) |

### 7.3 Resilience patterns

| **Pattern** | **Where** | **What it prevents** |
|---|---|---|
| Compensating transaction | The publishing sequence writes the copy, then the event, and removes the copy if the event fails | A public copy that the record cannot justify |
| Idempotency | Copies written by key, one run per object at a time, duplicate events ignored | Double publication when a step is retried |
| Retry with back-off | The assistant host on model errors, and on write conflicts | Lost work during a model outage |
| A time limit per call | Each outside lookup in cataloguing and provenance | One slow source stalling a draft |
| Fail open | The answer cache: 0.3-second timeout, no retries, 60-second cool-down | The cache taking the guide down |
| Fail closed | A record with no rights decision is not cleared; a failed republish removes the copy | Publication on missing or stale facts |
| Bulkheads | Separate token caps for visitors and for staff | A crowd using up the curators' share |
| Queue-based load levelling | The event store queues work for the assistants, and Durable Functions queue the publishing runs | Bursts at intake overwhelming the assistants |

### 7.4 Recovery, as designed

The event store holds the only data that cannot be rebuilt, so the protection goes there. Everything else, the indexes, the read models and the apps, is rebuilt from it and from the code.

| **Component** | **Protection, as designed** |
|---|---|
| Event store | Zone redundancy; continuous backup with 30 days of point-in-time restore; a delete lock; an optional read copy in the second region, turned on by a switch; and the event archive, a write-once copy of every event in the second region, kept 365 days, with its own identity, delete locks and alerts |
| Search indexes and read models | Rebuilt from the event store; the public index refills itself |
| Photographs | Geo-zone-redundant storage with 30 days of point-in-time restore |
| Signed agreements | Write-once storage in an account of their own |
| Key Vault | Soft delete for 90 days and purge protection |
| Apps and functions | Redeployed from the container images and the templates |

For France Central, the second region is Sweden Central; the templates take it from their table of recommended partner regions. The restore procedure is documented in the runbook. Recovery targets are the museum's to set, and the pilot tests the restore against them.

### 7.5 Running it day to day

Lantern uses managed Azure services only, so there are no servers to patch. Images are rebuilt rather than patched in place, model versions are pinned, and the event schema only ever gains fields, so old events always read. Each release is a new Container Apps revision; the previous one stays, and a rollback moves traffic back to it. The runbook covers restarting an app, rolling back a release, rotating secrets, rebuilding the views, restoring, and handling contracts and loans.

For people, the load is light: checking a draft took 0.4 minutes a record in my trial.

## 8. Cost

All figures are estimates at Azure list prices of 19 October 2026, unless they are marked as measured.

| **Scope** | **A month** | **Basis** |
|---|---|---|
| Production | €3,129, within €2,873 to €3,565 (about €37,500 a year) | 20,000 records a year and 150,000 visitor questions a month |
| Six-month pilot, with the guide for staff only | €1,846, within €1,673 to €2,168 (€11,076 in all) | The pilot's sizes |
| Production with the guide on gpt-5.4 | About €3,950 | The model the guide was measured on |

Five lines make up 76.7% of the production month: the two search services, the gateway, the guide's model, Front Door Premium and Defender for Cloud. A cheaper search tier, a smaller model for translation and more caching could save up to €759 a month without weakening security.

| **Unit of value** | **Cost** | **Basis** |
|---|---|---|
| A catalogue draft | US$0.0227 in model calls | Measured, 22 October 2026 |
| A provenance chain | US$0.02734 an object in model calls | Measured, 22 October 2026 |
| A visitor's typed answer | US$0.0086 | Measured on 509 answers, 20 to 22 October 2026 |
| A visitor, for a year | Under half a cent | Estimate: the production year divided by 9 million visitors |

The estimates were checked against a real bill: my trial's Azure bill for 1 to 20 October 2026 was US$312.26, within US$8.08 of my estimate for those days.

## 9. Build, deploy and test

### 9.1 The repository

| **Folder** | **What it holds** |
|---|---|
| src/agents | The assistants (Folio, Loupe, Trace, Cachet and the guide's logic) and the assistant host |
| src/workbench | The Workbench, in French and English, with Maquette |
| src/visitor | The visitor page and the guide's front end, with its voice |
| src/functions | The publishing sequence, the only writer of the public index |
| infra/bicep | The production templates: the main template, its modules, parameters, policies and the regions table |
| infra | Deployment and operations scripts |
| data | Loaders, curated records and labelled test fixtures |
| eval | The measurement tools and the frozen test sets |
| docs | The architecture decision records, diagrams, threat model, recovery design, cost model and runbook |
| .github | The pipeline and the offline test runner |

### 9.2 The production templates

France Central is the default region, and another region is a parameter. One file, the regions table, holds each region's facts with the Microsoft Learn pages they rest on, and every regional choice follows from the region unless it is overridden.

| **Setting** | **Default** | **Can be overridden** |
|---|---|---|
| Region | France Central | Any Azure region |
| Second region, for the backup copy and the read copy | The recommended partner from the regions table: Sweden Central for France Central | Yes |
| Regions Azure Policy allows | The regions used, plus global | Yes |
| Model deployment type | Data Zone Standard | Global Standard or Standard |
| Event store read copy | Off | A switch |
| Availability test locations | From the regions table, by residency area | Yes |
| Languages of the staff interface and of the records | French | Yes |

A read-only pre-flight check reports, item by item, whether the chosen region offers what the templates need, such as Flex Consumption, API Management v2, availability zones and each model with its deployment type. Deployment then follows a fixed order: resolve the role definitions, build the templates, review a what-if against the target subscription, and deploy with the production parameter file.

### 9.3 Pipeline and release

Every push runs lint checks, the offline test suites twice with the network blocked, and a build of the templates with their production parameters. A what-if against production runs on demand, signing in through OpenID Connect, so the pipeline stores no secret. Promotion to production is designed in stages: build and sign the images, deploy to a test environment, run the evaluation gate against the frozen test sets, run smoke and boundary checks, take a release manager's approval, deploy, and roll back automatically if the checks after deployment fail. Each release must pass four gates: no leak at the boundary, cataloguing accuracy, the AI notice on every answer, and withdrawal within 60 seconds.

### 9.4 Tests

The repository holds 80 offline test suites (23 November 2026), which run without Azure, a model or a network, using fakes. They cover the assistants' tools and rules, each writer's allowed event types, the rights rules, the publishing rule and its compensation, the guide's checks in each language, and the templates' parameters. The evaluation runs in section 6.2 sit on top of them.

## 10. Coverage of the museum's requirements

### 10.1 Requirement by requirement

| **The museum's requirement** | **How Lantern meets it** | **Evidence** |
|---|---|---|
| A cataloguing assistant that proposes metadata from images and archives and links authorities, recommending to curators | Folio reads the photograph and the record, proposes each field from a cited source, links makers to the museum's authority list and consults the national catalogue; a curator decides | 86.0% accepted unchanged, nothing invented, 5 of 5 date errors flagged (21 October 2026) |
| A provenance research assistant that traces ownership chains across archives and databases, recommending | Trace reads the archive notes and the national catalogue, cites and grades each link, and flags gaps touching 1933 to 1945 for a person to read before publication | 23 of 25 known links, none invented, 4 of 4 flags (22 October 2026) |
| A rights and licensing assistant that decides publishable rights per object and manages licences, acting within policy | Cachet's rule table decides text and photograph rights per object and issues open-access licences; the rights officer signs paid licences and owns the exceptions | 501 works decided, 13.17% left for a person; a paid licence from request to signed invoice (26 October 2026) |
| A visitor guide that answers from validated data in 12 languages and refuses beyond it | Echo answers only from the public index, checks each answer against its citations and refuses beyond the collection, typed or spoken | 49 of 49 answered, 11 of 11 refused, groundedness 4.91 of 5 (26 October 2026) |
| An exhibition planning assistant that suggests groupings and loan feasibility, assisting | Maquette groups works by meaning and rates each loan GO, CONDITIONAL or NO with its reasons, and writes nothing | Groupings shown live (21 October 2026) |
| A curatorial workbench for validation | The Workbench: queue, in-trays, three lanes per record and decision forms, in French and English | Used for every decision in my trial |
| A visitor agent constrained to the validated corpus, with refusal | Two search services, and a guide identity that reads only the public one | No role on research or the event store; no leak in 453 documents (20 October 2026) |
| A rights engine in the loop for every published asset | Nothing publishes without Cachet's clearance, and a rights change withdraws the copy | Five of five withdrawals within 60 seconds (20 October 2026) |
| Curator sign-off for all metadata | Only a named curator moves a record past Proposed, and only the publishing sequence publishes | Assistants are refused every person's event, pinned by tests |
| Strict grounding and hallucination testing | Frozen test sets, Foundry's evaluators, model judges and release gates | Section 6.2 |
| Copyright checks per asset | Per asset, text and photograph apart, with the rule named in every decision | 501 works decided (22 October 2026) |
| Accessibility for the visitor channel | A plain web page with text and voice, twelve languages and Arabic right to left | Automated accessibility audit: 100 (20 October 2026) |
| GDPR for visitor interactions | Anonymous visitors, a salted hash instead of text, a 30-day log and EU residency | Impact assessment drafted (28 October 2026) |

### 10.2 What the pilot adds

The pilot turns my trial's results into the museum's own, and adds the checks only the museum can make.

- The museum's own baselines: its timings for cataloguing and provenance by hand, so every ratio is reported against its figures, with the go or no-go decision at the end of June 2027.

- Native speakers: in the pilot the guide serves staff in French and English. The other ten languages are built and tested, and each one opens to visitors after a native speaker checks it.

- Visitor satisfaction: surveyed once the guide opens to visitors after the pilot, comparing guide users with non-users.

- More provenance sources: Trace reads the museum's archive and the national catalogue today, and more, such as the Rose-Valland records of looted art, can be added when the museum is ready.

- People checking the system: a rights specialist samples the rule table's decisions, and signed records are sampled every week.

- The museum's formal accessibility audit and its data protection impact assessment, completed with its DPO from my draft.

- The restore, tested against the museum's own recovery targets.

- At the scale step: model quota for the backlog, the link to the collection management system, the guide opened to visitors, and publishing through IIIF.

## 11. Options considered

| **Decision** | **Chosen** | **Set aside, and why** | **Record** |
|---|---|---|---|
| The record of decisions | An event store in Cosmos DB with its change feed | SQL or PostgreSQL with an outbox: uneven records need a schema, and projections a poller. Event Hubs with a state store: two services and retention limits | ADR-001 |
| Coordination | The event store coordinates; the assistants run in turn | A supervisor agent: broad permissions, hard to replay, decisions without a person. A workflow engine paused for the curator: runs held open for weeks | ADR-005, ADR-013 |
| Public and research text | Two search services | One index with a security filter: a missing filter fails open. One service with two indexes: a compromised caller reaches both | ADR-003 |
| Publication | A durable sequence with compensation | A Publish button: the Workbench would need a write role on the public index. One transaction: none spans the two services | ADR-004 |
| Rights | A rule table | A model deciding: not the same answer every time. Publishing by default and removing on complaint: against the museum's rule | ADR-011 |
| Answers in twelve languages | Check in English, then translate | A check per language: twelve checks whose scores do not compare. A model judge on every answer: one more call while the visitor waits | ADR-008 |
| Translation | The guide's own model | Azure AI Translator: one more processor of visitors' words; it stays the fallback for any language the evaluation finds weak | ADR-009 |
| The visitors' entrance | Front Door Premium | Application Gateway WAF v2 in the region: weighed and not chosen, because a question only crosses Front Door in transit and nothing is kept there | ADR-001 |
| Staff access | The museum's network only | Staff through Front Door: their traffic would cross an edge outside the EU Data Boundary | ADR-007 |
| Model access | One gateway with a cap per project | Each app calling models directly: no single cap, key or log | ADR-005 |
| Models | Chosen per task by evaluation, on EU Data Zone deployments | A European model by default: none offered Data Zone Standard with tool calling and image input. Fine-tuning: weights cannot cite, be withdrawn or refuse | ADR-006 |
| Answer cache | The guide's own semantic cache in Azure Managed Redis | API Management's semantic cache: it sees model calls, not answers, and cannot drop an answer when a cited work is withdrawn | ADR-014 |
| Practical information | Its own record kind, through the same gate | Text in the guide's prompt: no audit trail, no owner, and a redeploy for every holiday closure | ADR-012 |
| The AI mark | The IPTC digital source type in markup and audio | Signed C2PA credentials: heavier, with no standard way yet to carry them in an HTML answer | ADR-007 |

## Appendix A. Terms used in this document

| **Term** | **Meaning** |
|---|---|
| Assistant host | The container app that runs the assistants in turn for each new or corrected record |
| Change feed | Cosmos DB's ordered stream of new events, which starts the assistants and rebuilds the views |
| Checker | Loupe, which reads every cataloguing draft against its sources before a curator sees it |
| Compensating transaction | A step that undoes earlier steps when a later one fails, used here so that publication can always be undone |
| Data Zone Standard | A model deployment type that processes prompts and answers only within a data zone, here the EU |
| Event store | The append-only record of every proposal and decision, with who made it and when |
| Lane | One assistant's finding on a record (cataloguing, provenance or rights), shown beside its status |
| Level | How far an assistant may act: L1 assists, L2 recommends to a person, L3 acts within the museum's policy |
| Public index and research index | The two search services: published, cleared records for visitors, and every kept record for staff |
| Publishing sequence | The only component that can write the public index, after a curator signs and the rights clear |
| Workbench | The staff web app where people review, decide and sign |
| 1933 to 1945 | The Nazi era. A work whose ownership is unclear in those years needs a person's reading before it is published |
| Assuré, probable, incomplet | Trace's grades for each link in a chain of owners: certain, probable or incomplete |
| IIIF | The International Image Interoperability Framework, a standard way for museums to publish images |
