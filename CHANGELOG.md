# Changelog

Notable changes to Lantern. Versions follow [Semantic Versioning](https://semver.org/).

## 1.1.0 - 15 December 2026

- Try Lantern in the browser with GitHub Codespaces: both apps start on the sample museum, with nothing to install.
- Every push now starts both apps on the sample museum and opens every page (`run-local.py --check`), beside the offline test suites.
- Badges under the README title: the build, the latest release, the licence and Codespaces.
- Clearer code comments and Bicep parameter descriptions, with the build-history notes taken out.

## 1.0.0 - 15 December 2026

The first public release.

- Six AI assistants: cataloguing, provenance, rights and licensing, the checker, exhibition planning and the visitor guide. Each works at a fixed level, and a person signs before anything is published.
- The Workbench, where staff review, edit and sign every proposal, and manage rights, licences, loans and exhibitions.
- The visitor guide: answers in twelve languages, typed or spoken, only from signed public records.
- The production design on Azure as Bicep templates (`infra/bicep`), deployable in any region, with a one-command plan and deployment (`infra/deploy.py`).
- Try it on a laptop with one command (`run-local.py`), on a sample museum, without Azure.
- One settings file for every Azure name and address (`lantern.settings.json`), applied everywhere by `configure.py`.
- Offline test suites, run on every push with the network blocked.
- An operations guide and a threat model, in `docs`.
- A contributor guide, a code of conduct, issue templates, Dependabot, and the build's add-ons pinned to exact versions.
