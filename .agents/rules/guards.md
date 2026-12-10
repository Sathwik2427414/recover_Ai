---
glob: backend/app/guards/**,backend/app/agents/composer.py
---
# Guards Rules

- Guard checks G1 to G8 (defined in SPEC.md section 10.2) are NEVER weakened.
- Any new claim type added to the composer MUST have a corresponding guard check and an automated test.
- Templates in guards/templates.py may ONLY use fact-sheet variables - never free text that could contain invented facts.
- The output guard runs on EVERY assistant reply before it is sent. No code path bypasses this.
- On guard failure: first attempt recomposes from templates. Second failure triggers safe fallback and escalation.

