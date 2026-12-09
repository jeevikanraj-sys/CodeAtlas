# Contributing to CodeAtlas

These rules are for the four-person Beyond Binary prototype team. Keep changes small and integrate early so the demo remains runnable.

## Branches and ownership

Create each feature branch from the latest main branch. Use these agreed branch names:

| Branch | Owner | Area |
|---|---|---|
| feature/cobol-parser | Sanjeev Bhat | Parser, symbols, COPYBOOK relationships |
| feature/diff-validation | Syed Huzaif | Diff, source hash/span checks, test fixtures, validation |
| feature/frontend | Vikramaditya Jason Singh | React screens and API client |
| feature/backend-ai | Jeevika N | FastAPI, retrieval, AI and integration |

Coordinate before changing a shared contract or another member’s module. Agree the API/data shape early and record it in docs/ before parallel implementation depends on it.

## Daily workflow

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

For later updates to the same branch, use git add <specific-files>, commit, then git push. After a PR merges, update local main before starting the next task. Do not reuse an old feature branch for unrelated work.

## Pull requests

- Open every feature PR with main as the base; use the assigned feature branch as compare.
- Keep PRs focused and merge small working slices promptly.
- Ask one teammate who did not author the changes to review. The author must not approve their own PR. Ask for a second reviewer when time permits for risky patch-application behavior.
- Include purpose, key files changed, how to run/check the change, observed output or screenshot when useful, and known limitations.
- Review startup/demo impact, API compatibility, secret handling, and whether validation claims match checks that actually ran.
- Resolve review comments and run the relevant smoke check before merging.
- Do not merge a change that breaks startup or the current demo path without an explicit team decision and a named follow-up owner.
- Use the repository’s selected merge method consistently. Do not rebase a shared branch after teammates have based work on it.

## Safety and conflicts

- Never push unfinished feature work directly to main; never force-push to main.
- Never commit .env, credentials, API keys, tokens, private sample data, virtual environments, node_modules/, caches, or generated build output.
- If a credential is accidentally pushed, revoke/rotate it immediately and notify the team; deleting it in a later commit does not make it secret again.
- Before resolving conflicts, fetch the latest main and resolve on your own feature branch. Read both sides; do not blindly accept ours/theirs.
- If a conflict changes business logic, evidence references, patch safety, or a shared interface and intent is unclear, ask the affected owner before resolving it.
- If API/data shapes change, update the contract and notify all module owners before merging dependent work.
