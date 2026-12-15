# Lantern: agentic AI for records and provenance on Azure

[![ci](https://github.com/WKahnZA/lantern-agentic-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/WKahnZA/lantern-agentic-ai/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/WKahnZA/lantern-agentic-ai)](https://github.com/WKahnZA/lantern-agentic-ai/releases)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)
[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/WKahnZA/lantern-agentic-ai)

Lantern is for organisations whose experts must describe, prove and explain what they hold. AI assistants draft each record and build its history from cited evidence, an accountable person signs before anything goes out, and a guide explains the signed records to the public. People keep the final say: an assistant only proposes.

This repository is the reference implementation behind the white paper [Lantern: agentic AI for records and provenance on Azure](https://techcommunity.microsoft.com/blog/AzureArchitectureBlog/lantern-agentic-ai-for-records-and-provenance-on-azure/4572947). It implements Lantern for a museum, where it was built and measured. The worked example is the Musée National des Arts Réunis (MNAR), a fictional French national museum whose records are real entries from the French national catalogue, Joconde.

![Lantern's production design on Azure](docs/images/figure-1-production-design.png)

## The assistants, in the museum

| | Assistant | What it does | Level |
|---|---|---|---|
| <img src="docs/images/assistants/folio.png" width="48" alt="Folio"> | **Folio**, cataloguing | Drafts a catalogue record from the object's photograph and sources. Every field names the source it came from. | Recommends; a curator decides |
| <img src="docs/images/assistants/loupe.png" width="48" alt="Loupe"> | **Loupe**, the checker | Reads each of Folio's drafts against its sources before a curator sees it, and marks where to look first. | Advises |
| <img src="docs/images/assistants/trace.png" width="48" alt="Trace"> | **Trace**, provenance research | Builds each object's chain of ownership from cited evidence, grades every link and flags any gap that touches 1933–1945. | Recommends; a person reads the chain |
| <img src="docs/images/assistants/cachet.png" width="48" alt="Cachet"> | **Cachet**, rights and licensing | Decides the rights of each text and image with a rule table and no model, and takes a licence from request to invoice. | Acts within the museum's policy |
| <img src="docs/images/assistants/echo.png" width="48" alt="Echo"> | **Echo**, the visitor guide | Answers visitors in twelve languages, typed or spoken, from published records only. It refuses anything else and says it is AI. | Acts within the museum's policy |
| <img src="docs/images/assistants/maquette.png" width="48" alt="Maquette"> | **Maquette**, exhibition planning | Groups works by meaning for an exhibition and rates each loan GO, CONDITIONAL or NO, with reasons. | Assists; writes nothing |

Each assistant works at a fixed level. Its permissions, not its prompt, hold it there.

## How it works

- **One record of every decision.** Assistants and people append proposals and decisions to an event store in Azure Cosmos DB. No agent orchestrates the others: the event store coordinates the work.
- **People decide.** Curators review drafts in the Workbench. A separate publishing sequence (Azure Durable Functions) is the only thing that writes the public index, and only after a curator signs and the rights clear. It also withdraws a record within a minute when that stops being true.
- **Two search services.** Research text and public text live in two Azure AI Search services. The visitor guide's identity can reach only the public one.
- **One gateway for models.** Every call to a language model passes Azure API Management as the AI gateway, with separate capacity for visitors and for staff. Folio, Trace and Maquette run as agents in Microsoft Foundry Agent Service.
- **Checked, then translated.** The guide drafts and checks every answer in English against the records it cites, and only then translates it.

The [solution design](docs/solution-design.md) and the [architecture decision records](docs/architecture-decisions.md) give the full design.

## Beyond museums

The same four parts apply wherever experts describe, prove and explain what an organisation holds:

| Where | Drafts | Builds the history from evidence | Signs | Explains to |
|---|---|---|---|---|
| Libraries and archives | The catalogue record for a book, a file or a recording | Where each item came from, and who holds its rights | The librarian or archivist | Researchers and the public |
| Auction houses and art dealers | The lot description | Past owners, sales and exhibitions | The specialist | Buyers and sellers |
| Banks | The client's profile | The source of wealth, and who really owns what | The compliance officer | Clients |
| Land and property registries | The property record | The chain of title | The registrar | Owners, buyers and their advisers |
| Supply chains with product passports | The product passport | Where each material and part came from | The person responsible for the product | Buyers, repairers and recyclers |

What changes is the data the assistants read, the rules the evidence must meet and who signs. The platform stays the same: assistants that only propose, one record that keeps every decision, separate doors for staff and the public, and the same templates.

## Results from the trial

Measured on 501 real catalogue records in September and October 2026. Targets are the museum's.

| Outcome | Target | Result | Basis |
|---|---|---|---|
| Cataloguing throughput | 5 times | 12.5 times less person-time per record | Estimate: the 0.4-minute review is measured; 2 minutes to complete a record and 30 minutes by hand are assumptions |
| Provenance research time | 60% less | 87% less of a person's time | Estimate: about 15 minutes to check the assistant's chain, against two hours by hand; both are assumptions |
| Multilingual guidance | Higher satisfaction | 49 of 49 answerable questions answered in twelve languages; 11 of 11 questions about things outside the collection refused | Measured |
| Licensing revenue | New income | A paid licence from request to signed invoice | Measured |
| Invented art history | Never | Nothing invented on the frozen test sets for cataloguing and provenance; nothing public without a curator's signature | Measured |

Running it in production costs about €3,100 a month (an estimate at Azure list prices; see the [solution design](docs/solution-design.md#8-cost)).

## What is in this repository

| Folder | What it holds |
|---|---|
| [`src/workbench`](src/workbench) | The Workbench, the staff web app (FastAPI): the queue, each record with its proposals, rights, licences, loans, exhibitions and dashboards |
| [`src/visitor`](src/visitor) | The visitor page and its guide (FastAPI) |
| [`src/agents`](src/agents) | The assistants and the agent host that runs them when an object is registered |
| [`src/functions`](src/functions) | The publishing sequence and the event archive (Azure Durable Functions) |
| [`data`](data) | Curation, loading and indexing scripts, and the synthetic fixtures |
| [`eval`](eval) | The evaluation sets, runners and scorers |
| [`infra`](infra) | `deploy.py`, which plans and deploys the production templates, and the scripts that build and run the demonstration environment |
| [`infra/bicep`](infra/bicep) | The production templates: the full design at production standard |
| [`docs`](docs) | The solution design, the decision records, the getting-started guide, the operations guide, the threat model and the environment record |
| `run-local.py` | Runs the Workbench and the visitor guide on a laptop, on a sample museum |
| `configure.py`, `lantern.settings.json` | Your Azure names and addresses, in one file, applied everywhere with one command |
| [`.github`](.github) | The pipeline: lint, the offline test suites and the template build |

## Get started

**Try it on your laptop.** No Azure needed; Python 3.11 or later:

```
python run-local.py
```

It installs what the apps need (the first time only), loads a sample museum of 16 objects, and opens the Workbench at http://localhost:8001 with a simulated sign-in. The visitor guide runs at http://localhost:8002 with placeholder answers. The sample already holds the assistants' drafts: running the assistants themselves needs Azure.

**Or try it in your browser.** Open it in GitHub Codespaces (the button at the top). The codespace installs everything and starts both apps, and the Workbench opens in a new tab.

**Run the tests.** Every suite is offline: no Azure, no model, no network.

```
python -m pip install -r .github/requirements-ci.txt
python .github/scripts/run_offline_suites.py --plain
```

On Windows you can also run `powershell -ExecutionPolicy Bypass -File run-tests.ps1`.

**Deploy it on Azure.** Put your names in `lantern.settings.json` and run `python configure.py`. Then plan the production templates with `python infra/deploy.py` and deploy with `--apply`. [docs/getting-started.md](docs/getting-started.md) walks through every step, including the demonstration environment, loading the sample collection and running the evaluations.

## Before you use it with your own records

- Put your own Azure names in `lantern.settings.json` and run `python configure.py`, and your subscription in [docs/environment.md](docs/environment.md).
- Review the rights rules (`src/agents/cachet_core.py`) against your country's law and your organisation's policy.
- Run the evaluations in [`eval`](eval) on your own records before anyone relies on the results.
- Have a native speaker check each language before it opens to visitors.

## Data and licences

- **Code:** MIT licence, see [LICENSE](LICENSE).
- **Catalogue records:** base Joconde, Ministère de la Culture, under the Licence Ouverte / Open Licence 2.0, extracted on 15 September 2026. The records are adapted for the example: the holding institution is replaced by MNAR, and the real holder is kept in `source_museum`. See [NOTICE.md](NOTICE.md).
- **The sample museum** (`data/sample/events.json`): records adapted from the same Joconde extract, and synthetic records marked `isSynthetic`.
- **Assistant portraits:** generated art, made for this project.

## Contributing

Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). This project follows a [code of conduct](CODE_OF_CONDUCT.md). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## About

Lantern was designed and built by Warren Kahn. The views here are the author's own. Lantern is not a Microsoft product and is not supported by Microsoft.

To report a security issue, see [SECURITY.md](SECURITY.md).
