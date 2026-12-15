# Contributing to Lantern

Thank you for helping. Lantern is a reference implementation: AI assistants draft records and trace their history from cited evidence, and people keep the final say. Contributions that keep that promise are welcome.

## Before you start

- **Security problems:** do not open an issue. Follow [SECURITY.md](SECURITY.md).
- **Larger changes:** open an issue first, so that we can agree on the approach before you write the code.
- **Conduct:** this project follows the [code of conduct](CODE_OF_CONDUCT.md).

## Set up

You need Python 3.12 and git. The scripts in `infra/` and `data/` also need PowerShell (Windows PowerShell 5.1 or PowerShell 7) and the Azure CLI.

```
git clone https://github.com/<owner>/lantern-agentic-ai.git
cd lantern-agentic-ai
python -m pip install -r .github/requirements-ci.txt
python .github/scripts/run_offline_suites.py
```

On Windows, `run-tests.ps1` runs the same suites. `python run-local.py --check` starts both apps on the sample museum and opens every page, as the build does on every push. [docs/getting-started.md](docs/getting-started.md) shows how to see the apps running.

## The rules the code keeps

- **Every test runs offline.** The suite runner blocks the network, and each suite stubs the Azure services it uses. A test that needs Azure is a bug.
- **A person signs before anything reaches the public.** A change that lets an assistant publish, approve or decide on its own will not be merged.
- **Each assistant works at a fixed level.** Its permissions, not its prompt, stop it from going further.
- **Every proposed fact names its source.**
- **No secrets in the code.** Services sign in with managed identities. The build's code-quality scan fails on anything that looks like a key or connection string.
- **Open data only.** Sample data must be openly licensed, and [NOTICE.md](NOTICE.md) must say where it came from.

## Making a change

1. Fork the repository and create a branch from `main`.
2. Keep the change focused, and add or update the tests that cover it.
3. Run the offline suites. Every suite must pass.
4. Update the documentation the change affects: the README, `docs/`, or the script's own help.
5. Open a pull request and fill in the template. The checks (lint, tests, the apps check and the template build) must be green.

## Style

- **Python:** `ruff check --select E9,F63,F7,F82 .` must report nothing.
- **PowerShell:** keep Windows line endings in `*.ps1` files. `.gitattributes` does this for you.
- **Bicep:** `az bicep build --file infra/bicep/main.bicep` must pass, linter included.
- **Comments** explain why the code works the way it does. History belongs in commit messages and [CHANGELOG.md](CHANGELOG.md).

## Licence

By contributing, you agree that your contribution is licensed under the [MIT License](LICENSE), like the rest of the project.
