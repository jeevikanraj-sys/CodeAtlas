# Contributing to CodeAtlas

These rules are for the four-person Beyond Binary prototype team. Keep changes focused and integrate early so the demo remains usable.

## Branch ownership

Create each feature branch from the latest main branch. Use the assigned names:

| Branch | Owner | Area |
| --- | --- | --- |
| feature/cobol-parser | Sanjeev Bhat | Parser, symbols, COPYBOOK relationships |
| feature/frontend | Syed Huzaif | React screens and API client |
| feature/diff-validation | Vikramaditya Jason Singh | Diff review, stale-source guard, validation |
| feature/backend-ai | Jeevika N | FastAPI, retrieval, AI and integration |

Coordinate shared API or data contract changes with all affected owners before implementation depends on them. Record agreed shapes in docs/.

## Daily branch workflow

```bash
git switch main
git pull origin main
git switch -c feature/<your-area>
# Make one focused change
git status
git add <specific-files>
git commit -m "Add COPY statement extraction"
git push -u origin feature/<your-area>
```

Open a pull request from your feature branch into main. Include its purpose, key files changed, how to run or check it, observed output/screenshots when useful, and known limitations. After merge, update local main before beginning the next task. Never reuse a feature branch for unrelated work.

## Pull request and review rules

- Never push feature work directly to main. All feature changes go through a PR.
- Keep PRs small and merge working slices promptly.
- One teammate who did not author the PR must review it; authors cannot approve their own changes. Ask for a second look on risky patch application when available.
- Resolve review comments and run the relevant startup or smoke check before merging.
- Review demo impact, API compatibility, secret handling, and whether validation claims match checks actually run.
- Do not merge a change that breaks startup or the current demo path without a team decision and named follow-up owner.
- Use the repository-selected merge method consistently. Do not rebase shared branches after teammates have based work on them.

## Secrets, generated files, and conflicts

- Never commit .env, passwords, API keys, tokens, private legacy source, virtual environments, node_modules, caches, or build output. Keep .env.example free of real credentials.
- If a secret is pushed, revoke or rotate it immediately and notify the team; removing it in a later commit does not make it secret again.
- Before resolving a conflict, fetch the latest main and resolve on your own feature branch. Read both versions; do not blindly choose ours/theirs.
- For unclear conflicts involving business logic, evidence references, patch safety, or a shared interface, ask the affected owner before resolving.
- If an API/data shape changes, update docs/ and notify all affected owners before merging dependent work.

## Integration cadence

- Day 1: agree the API contract, push runnable module skeletons, and surface blockers.
- Day 2: connect frontend, API, parser, and diff against the same sample COBOL program/COPYBOOK.
- Day 3: freeze risky architecture changes, merge demo-critical fixes, and identify the stable demo commit.
