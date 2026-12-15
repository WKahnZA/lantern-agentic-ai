# The Workbench (`src/workbench`)

The Workbench is the staff web app. Curators, registrars and the rights officer use it to review what the assistants propose and to make every decision that counts. It reads and writes the event store (Azure Cosmos DB): each page is rebuilt from the events, and each decision is a new event with the person as its actor.

## What it shows

| Page | What it is for |
|---|---|
| Queue (`objects`) | The objects waiting for a person, by lane: drafts to review, provenance to read, rights to confirm |
| Object (`object`) | One record with Folio's proposal beside it (current value, proposed value, source, why), Loupe's marks, Trace's chain and Cachet's rights decision, and the event history. A curator accepts, edits or rejects each field, then signs |
| Register and intake (`intake`, `import`) | Register a new object with a photograph and a few facts, or import a batch from a collection system's export |
| Sources (`sources`) | The sources Trace may read, and what each may be used for |
| Licences (`licence`, `invoice`) | A licence from request to signed agreement and invoice, at the museum's rate card |
| Loans and partnerships (`loan`, `partnerships`) | Agree a loan, record the day a work leaves, and keep the signed agreements |
| Exhibitions (`plan`) | Maquette's groupings for a theme and its rating of each loan |
| Dashboards (`boards`) | The museum's figures counted from the event store, for the Director, the Head of Collections and the rights officer |
| Information (`information`) | The museum's practical information, published through the same gate as the collection |

Every page is in French and English.

## Settings

| Setting | What it does |
|---|---|
| `COSMOS_ENDPOINT`, `COSMOS_DATABASE`, `COSMOS_CONTAINER` | The event store |
| `AUTH_MODE` | `entra` (the default): staff sign in with Microsoft Entra ID, using `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, `ENTRA_CLIENT_SECRET` and `REDIRECT_URI`. `persona`: three sample users, for a demonstration without real accounts |
| `SESSION_SECRET` | Signs the session cookie |
| `IMAGES_ACCOUNT_URL`, `IMAGES_CONTAINER` | The museum's photographs |
| `INTAKE_ACCOUNT_URL`, `INTAKE_CONTAINER` | Where bulk imports land before they are checked |
| `DOCUMENTS_ACCOUNT_URL`, `DOCUMENTS_CONTAINER` | The signed loan and partnership agreements |
| `VISITOR_PAGE_URL` | The visitor page, for links from a record |
| `DEFAULT_LANG` | `fr` (the default) or `en` |
| `AZURE_CLIENT_ID` | The managed identity to use when the app has more than one |

`infra/assistant-switches.ps1` turns the assistants' model steps on or off, here and in the agent host.

## Run it

`infra/deploy-workbench.ps1` builds the image in Azure and deploys it to Azure Container Apps. To run it on a machine inside the network:

```
pip install -r src/workbench/requirements.txt
cd src/workbench
uvicorn app.main:app --port 8000
```

## Tests

The suites in `src/workbench/tests` run offline with stand-ins for every service. `render_test.py` renders every page in both languages; the others cover intake, licences, loans, the checker's marks and the exhibition planner. Run them all with `python .github/scripts/run_offline_suites.py` from the repository root.
