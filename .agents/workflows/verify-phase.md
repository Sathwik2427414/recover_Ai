# Verify Phase Workflow

Steps to verify a completed phase:

1. Run `make test` and record output.
2. Run `make up` and wait for /readyz to return 200.
3. For each Acceptance line of the current phase, execute it and record pass or fail.
4. For UI phases, use the browser agent to walk the flow and capture screenshots at 1440, 820 and 390 px.
5. Write the Walkthrough with command output, screenshots and any deviations.
6. List items added to docs/DECISIONS.md.

