# The signed agreement of a loan or a partnership: the PDF, its link, or both
_Lantern · the museum scenario · MNAR · Workbench v5.41.3 · unit 48 · 20 Oct 2026. Alex's decision (decisions log, 20 Oct 17:40): "Upload, or link"._
## 1. The loan path, in short
1. **A partner asks.** The loans office (or a curator) registers the request on the object's page: `LoanRequested`.
2. **The assistant assesses.** Maquette's feasibility is computed live: conditions, rights, the object's state. It never writes a loan event.
3. **A person decides.** The head of collections agrees or declines: `LoanAgreed` or `LoanDeclined`, in their name.
4. **The terms are recorded from the signed agreement.** The basis (fee, cost recovery, no charge), the amount, the partner, the period, and **the signed agreement: its PDF, its link, or both** (`LoanTermsRecorded`).
5. **A partnership may group agreed loans** (an exhibition, or several loans to one partner) and record its income, with its own signed agreement (`PartnershipRecorded`).
6. **The board and the licensing report** count the money once it is recorded. A loan whose agreement is an uploaded PDF counts exactly like one with a link.
## 2. The rules for the PDF
| Rule | How it holds |
|---|---|
| PDF only | Read by its content: the file must start with `%PDF-` and end with `%%EOF`. A text file renamed `.pdf` is refused, and so is a PDF cut short in transit. |
| 20 MB at most | 20,000,000 bytes, the Workbench's other upload limit. A request declared longer than one agreement and its form is refused before it is read. |
| One file per record | One PDF on each `LoanTermsRecorded` and each `PartnershipRecorded`. |
| A second upload is a new version | The next record names the new file with the next version number. The first file stays in storage, and its record stays in the ledger. |
| No new upload | Recording the terms again (a corrected amount, say) carries the file on record forward. |
| A link or a file, never neither | A link typed wrong is still refused, as in v5.40. |
## 3. Where the file is kept, and who opens it
- **The container:** `documents`, private. Access is by identity only: the Workbench uses its managed identity, never a key or a SAS. It is never public, and no search indexer reads it.
- **The name** is made by the Workbench, never taken from the browser: `loans/<object>/request-<n>/<UTC time>-<SHA-256, 12 characters>.pdf`, or `partnerships/<id>/…`. It is written with overwrite off, so a stored agreement is never replaced.
- **The ledger** records `agreement_file` on the event: the path, the size, the **SHA-256** (the fingerprint), an MD5 for a quick check, the original name, who uploaded it and when, and the version. `agreement_url` is kept as before.
- **Who opens it:** staff in the loan roles, meaning those who agree or register loans: head of collections, curator, the loans office (VisitorServices) and admin (`LANE_ROLES["loan_doc"]`). With no Workbench session (a visitor), the answer is 404, so nothing is said about what exists. A signed-in role without loans, such as a documentation officer or a rights officer, gets 403. They still see on the page that an agreement is on record.
- **How it is served:** as an attachment with a safe name (ASCII, plus the real name in UTF-8), `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`, a sandboxing Content-Security-Policy and no referrer. Each download recomputes the SHA-256. A file that no longer matches its fingerprint is not served (409). Each download is logged with who took which file.
- **What the page shows:** "Signed agreement (PDF, 245 KB) — uploaded by Hélène Garnier on 20 Oct 2026", with its version and its fingerprint, and the earlier versions in a fold. A warning appears when the stored file no longer matches its fingerprint, or is no longer in storage. The page asks storage once in ten minutes per file. When storage does not answer, it says nothing rather than something untrue.
## 4. Production: the templates (`infra/bicep/modules/documents.bicep`)
As designed, not deployed to the demo:

- **Its own storage account,** `stdoc<workload><env><region code>`. The images account keeps point-in-time restore, and immutable storage cannot be used with point-in-time restore. Contracts get the account that can hold them write-once.
- **Identity only:** shared keys off, public network access off, a private endpoint, TLS 1.2, no anonymous access, Entra authorisation by default.
- **Protection:** the same redundancy as the images account (zone-redundant, geo-redundant where the region has a pair), blob versioning, soft delete for blobs and containers (`storageRetentionDays`), the change feed, a delete lock when `deleteLocks` is on, and the audit logs to Log Analytics.
- **The Workbench's identity** gets Storage Blob Data Contributor on the `documents` container only: write and read, nothing else in the account.
- **Malware scanning on upload:** Microsoft Defender for Storage, on this account, when the `StorageAccounts` plan is in `defenderPlans`. The monthly cap is `documentsScanCapGBPerMonth` (default 10 GB), and the results are written as blob index tags. The Workbench cannot read those tags: reading them needs a role that it does not have. The response is Defender's alert to the security team, plus, when the museum turns it on in the portal, Defender's option that soft-deletes a malicious blob. The page then shows the file as no longer in storage.
- **Retention:** `contractRetentionYears`, **10 years by default.** It is the museum's own setting, to be confirmed with its legal adviser [to confirm: the museum's retention for loan agreements]. With `contractImmutability` on, the container gets a time-based retention policy for that many years: no file can be changed or deleted before it ends. It is deployed **unlocked**, so the policy can still be shortened or removed while the museum confirms it. **Locking** it is a separate, irreversible step, taken by a person and never by the template: `az storage container immutability-policy lock`. A legal hold is the alternative for a single dispute.
- **Nothing regional:** the region, its code, its zones and its pair come from the shared tables in `main.bicep`, as for every other account.
## 5. The demonstration
- **The step:** `infra\loan-documents.ps1`. It runs as a dry run first; `-Apply` creates the `documents` container in `stmuseumdemo002`, with public access off, and gives `id-agents-museum-demo-frc` Storage Blob Data Contributor on that container. Run again, it changes nothing.
- **No malware scan in the demonstration**, by design: Defender for Storage is not on the demo subscription. Upload only the signed agreements you hold. This is stated as designed and **not tested**.
- **The demo account still allows shared keys** for other tools (`environment.md`, ★). The Workbench reaches the container with its identity only. Production turns shared keys off.
- **Recovery in the demonstration:** blob soft delete for 7 days, and no versioning. A deleted agreement can be undeleted within 7 days. Upload a lost one again from the signed original.
## 6. What it does not do
- It does not read the PDF: no text extraction, no index, no assistant reads it.
- It does not check signatures: it records what was uploaded, by whom, and its fingerprint.
- It does not delete: a wrong upload is followed by the right one, the next version. Removing a file is a storage operation, logged by storage (runbook A10).
- **Personal data:** an agreement names its signatories. It is kept for the contract's retention and opened only by the loan roles. [to confirm: a row for signed agreements in `gdpr-data-map.md`.]
