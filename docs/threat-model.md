# Threat model

This is the threat model for Lantern as the code in this repository behaves, and as the production templates (`infra/bicep`) deploy it. Each threat names where it acts, how the design answers it, and what risk remains.

## What is protected

- The museum's authority over what the public sees.
- The integrity of the catalogue and of the event ledger.
- The interests of rights holders.
- Visitors' anonymity.
- Model spend.
- Credentials.

## Trust boundaries

1. **Visitors and the visitor guide.** Front Door, with its web application firewall, is the only public way in. It carries visitors only.
2. **Staff and the Workbench.** Staff sign in with Microsoft Entra ID; the app reads their roles from the token. In production, staff reach the Workbench only from the museum's network.
3. **The assistants and the data.** The agent host writes to the event ledger through an append-only role, reads the research index, and calls the models through the gateway.
4. **Publishing.** Only the publishing sequence writes the public index, and only for a record a person has signed.
5. **Outside sources.** Research sources are reached through the gateway, and only those on the museum's allowed list.

## Threats and how the design answers them

| # | Threat | Where | How the design answers it | What remains |
|---|---|---|---|---|
| T1 | An instruction planted in a record or archive note steers an assistant | Agent host | Assistants only propose: a curator signs before anything is published. Rights come from a rule table, not a model. The host may write only the event types on its allow-list. | A planted note can still bend a proposal that a curator then accepts. |
| T2 | A visitor's question tries to make the guide do something else | Visitor guide | The question screen runs first: local patterns, then Prompt Shields. A question asking for a judgement goes to a person before any model call. The guide searches the public index only; its identity has no role on the research index. A question no record answers is refused before drafting. The answer uses cited passages only, is checked, and falls back to a hand-off sentence. The guide has no tool that writes. | The translation step runs before retrieval: it can steer the search words, never the sources. The guide's own grounding check is the gate. |
| T3 | Research material leaks into the public guide | Indexes, publishing | Two separate search services, so the boundary is a permission, not a filter. Only the publishing identity writes the public index. A record is published only when it is signed, its rights are clear, no provenance or content flag is open, and it is still in the collection. | A person can sign something wrongly. |
| T4 | A publication that cannot be undone | Publishing sequence | A withdrawal removes the public copy, and every step is an event in the ledger. A block that arrives during a run still keeps the copy from going public. | |
| T5 | A leaked secret, or too much permission | Every component | One managed identity per kind of work, each with the least role it needs. No connection strings. Key Vault with a private endpoint, RBAC and purge protection. The registry is pulled by identity. Search, Foundry and the answer cache have their keys off. The build fails on anything that looks like a secret. | The gateway's per-caller keys are app secrets, kept in Key Vault. The answer cache's access policy gives the visitor identity every command on the cache. |
| T6 | Personal data kept or processed outside the agreed frame | Visitor guide, logs, ledger | One EU region by default (any region by parameter), EU Data Zone model deployments, and private endpoints on every data and AI service. No visitor account. A question is kept only as a salted hash. No access log with client addresses. The gateway logs without bodies. The answer cache keeps a question only as an embedding, for 24 hours at most, and never one holding an email address, a telephone-like number or a self-introduction. Photographs of identifiable people are held back. | Front Door is outside the EU Data Boundary: a request may cross an edge outside the EU in transit, though nothing is cached or logged there. Erasure against an append-only ledger needs the museum's data protection officer's decision. An embedding can be partly turned back into words. |
| T7 | Runaway cost | Gateway, guide, assistants | A token cap per caller at the gateway, separate for the guide and for staff. Ten questions a minute per visit, checked before any model call. Early refusals. A budget with alerts. A Front Door rate limit on questions: 300 a minute per address, because visitors share the museum's Wi-Fi. The answer cache serves a repeated question without the model. | The per-visit limit is counted per replica and relies on the visit's cookie. |
| T8 | Model drift, or a bad release | Assistants, guide | A 60-question runner in twelve languages and a model-graded evaluator. Every offline test suite on every push. The code and prompt version on every event. | Answers vary from run to run, and a model judges a model: a person reviews the evaluation. |
| T9 | Hostile content at intake | Intake, assistants, publishing | Azure AI Content Safety screens the record's words, the photograph and the archive note when a record is saved. A hit, or a check that cannot run, flags the record and holds the assistants. A curator clears a flag with a reason. Publishing refuses a record with an open flag. Intake is for staff roles only. | The thresholds let a museum's nudes and battle scenes through (severity 4); a person reads anything above. |
| T10 | The history rewritten | Event ledger | Every writer may create events, never replace them (a custom append-only role). Corrections are new events. Continuous backup. In production, the event archive copies every event, as written, into write-once storage in the partner region, with its own identity, delete locks and an alert. | Append-only stops rewriting, not forging: a stolen assistant token could append an event in a person's name, and the publishing sequence trusts the latest signature event. The archive keeps the original either way. |
| T11 | A crowd of visitors | Guide, model quota | The guide scales out within the replica range the templates set (`scale`), with at least one replica always on. A visitor gets a hand-off sentence, never an error page. Staff apps are separate. Front Door locks the origin. The answer cache absorbs repeated questions. | The model quota sets the ceiling: size it for the museum's busiest hour. |
| T12 | A wrong, stale or poisoned answer served from the cache | Answer cache | Only checked, cited answers are stored. Before a stored answer is served, every record it cites is confirmed still public and unchanged, and the question's numbers, weekdays, names and quoted titles must appear in the answer or its records. The same language and day, and a similarity of 0.95 or more. 24 hours at most, and midnight for anything about the day. A new guide version starts with an empty cache. Only the visitor identity can read or write it. It fails open. | The hit rate and the quality of hits should be measured in the museum's pilot. |
| T13 | The research-sources route used to fetch anything | Workbench, gateway, outside sites | The gateway fetches only from the sites on the allowed list. The list holds public sites only, and only a curator or the head of collections can change it. When the list cannot be read, every fetch is refused. The route is a deployment step, not an option. | Anyone can read which public sites the museum consults; that is public knowledge. |

**The voice.** A spoken question becomes text in the question box and takes the typed path, so a spoken instruction is refused like a typed one. Each visit has its own limits on recordings and read-alouds.

## Out of scope

- Physical security and the museum's own network.
- The collection-management system.
- Misuse by someone with a legitimate role. The ledger names who did what.
- A compromise of the cloud platform itself.

## Where the controls live

- The publishing conditions: `src/functions/publishing.py`.
- The event allow-lists: `src/agents/host.py` and `src/workbench/app/main.py`.
- The rights rules: `src/agents/cachet_core.py` and `src/agents/licensing.py`.
- The question screen and the guide's checks: `src/agents/echo_core.py`.
- The content check at intake: `src/workbench/app/content_check.py`.
- Identities and roles: `infra/bicep/modules/identities.bicep` and `roles.bicep`.
- The network, Front Door and the firewall: `infra/bicep/modules/network.bicep` and `frontdoor.bicep`.
- The event archive and the delete locks: `infra/bicep/modules/archive.bicep` and `locks.bicep`.
