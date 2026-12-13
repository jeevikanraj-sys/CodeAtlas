# CodeAtlas Day 3 Demo Runbook

## Before the demo

1. Start the backend and frontend using the commands in the README.
2. Open `http://127.0.0.1:5173/` and confirm the header shows **API online** and **Groq ready**.
3. Keep the bundled account sample unchanged. It includes a resolved `ACCOUNT-COPY` COPYBOOK.
4. The compiler and automated test runner are not configured. Present their checks as unavailable; do not describe the generated fixture as an executed test.

## Demo sequence

1. Select **Open account-status sample**. Show the source, COPYBOOK tab, resolved COPY badge, and parser status.
2. Ask **Where is account status set?** Select the evidence card to jump to the cited source lines. Point out the DATA DIVISION definition and the consuming `MOVE` statements in the trace.
3. Edit the instruction in the source panel to request the agreed status change. Generate a proposal and show the evidence carried into the patch, target span, source hash, fixture, and unified diff.
4. Select **Reject**. Confirm the source remains unchanged.
5. Generate a fresh proposal, select **Simulate stale source**, then try to accept it. Show that stale input is blocked and no candidate source is returned.
6. Generate a new proposal against the current source and accept it. Show the re-parse result and state that external compiler/test checks did not run.
7. If Groq is unavailable, show the API/Groq status and parser-backed sample only. Clearly label AI generation as unavailable; do not imply a live response.

## Acceptance record

- Backend suite: 84 tests passed after integrating the merged validation-flow PR.
- Frontend: `npm run lint` and `npm run build`.
- API: `GET /health` must report `status: ok`; `groq_configured` reports whether a live AI request is available.
- The acceptance-flow test exercises parse, evidence-backed ask, edit proposal, rejection, stale-source blocking, acceptance, re-parse, and unavailable external checks.
- Accepted changes remain in browser session state; they are not written to the original source file.

## Source snapshot

The current branch is `feature/day3-integration`, fast-forwarded through merged PRs to baseline `7f44459`. The local integration changes remain uncommitted, so this commit is not a final demo SHA. Record a final SHA only after the team approves and creates a commit.
