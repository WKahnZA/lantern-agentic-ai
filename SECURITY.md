# Security

Please do not open a public issue for a security problem. Use GitHub's private vulnerability reporting on this repository (Security > Report a vulnerability).

## How the design keeps secrets out

- No key or password is stored in this repository.
- In the production design, services authenticate with Microsoft Entra ID and managed identities, local keys are off everywhere, there is no model key anywhere, and the few remaining secrets sit in Azure Key Vault.
- The pipeline's code-quality scan (`.github/scripts/code_quality_scan.py`) fails a build that adds a secret-like literal.
- The pipeline's optional what-if signs in with OpenID Connect, so no Azure secret is stored in GitHub.

## Identifiers

The subscription, tenant and principal identifiers in this repository are placeholders (`00000000-0000-0000-0000-…`). Replace them with your own; never commit real keys or connection strings.
