# Contributing to EXILENS

This guide is for team members and anyone the team invites to work on the code. Area owners and reviewers are listed
in [docs/TEAM.md](docs/TEAM.md).

## Workflow

1. Update `main` first: `git switch main` then `git pull`.
2. Create a branch named after the change: `feat/…` for features, `fix/…` for bug fixes, `docs/…` for
   documentation and `chore/…` for tooling and housekeeping. Example: `fix/webhook-retry`.
3. Make small commits. Write the subject in the imperative mood and describe the effect, for example
   "Pause the Telegram global search when Telegram requires Premium". Add the release number in brackets when the
   commit completes a release: "Alert the asset's owner team (1.26.1)".
4. Run the checks below, then push the branch and open a pull request against `main`.
5. CI must be green. The area owner reviews the change; a second member reviews anything that touches
   authentication, tenancy, collectors or alerting.
6. Merge, then delete the branch. Production deploys from `main`.

Add a line to [CHANGELOG.md](CHANGELOG.md) for every change a user or operator would notice.

## Checks before a pull request

```powershell
cd backend
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\ruff check .
.venv\Scripts\python.exe -I -B tools\offline_pytest.py
cd ..\frontend
npm ci
npm run lint
npm run typecheck
npm test
npm run e2e
```

Or run everything at once: `powershell -ExecutionPolicy Bypass -File scripts\run-tests.ps1`.

## Rules

- **No secrets in git.** Configuration comes from environment variables; copy `.env.example` to `.env` (git-ignored)
  for local work. Never commit `.env`, `tunnel.env`, session files, database dumps or real leaked data.
- **Tests stay offline.** The backend suite blocks network sockets. Mock every external service; never call
  Telegram, Brave, Tor or any other live source from a test.
- **Synthetic data only.** Use reserved example domains (`example.com`, `*.example`) and the files in `samples/`.
- **Respect source terms.** Do not add a collector for a source whose terms forbid automated or commercial use, and
  never add code that signs in to, buys from or posts to a source.
- **Do not weaken security to fix a bug.** CSRF, session, tenancy and masking checks stay on; fix the cause instead.
- **Keep the interface translated.** New interface text needs English, Azerbaijani and Russian entries.

## Reporting a vulnerability

Do not open a public issue. Follow [SECURITY.md](SECURITY.md).
