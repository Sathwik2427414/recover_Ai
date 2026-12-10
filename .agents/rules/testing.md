# Testing Rules

- Write a test for every acceptance line in the current phase.
- Use FakeLLMClient for all CI tests - no real LLM calls in automated tests.
- Use scenario YAML files in tests/scenarios/ for multi-turn behavior tests.
- No network calls in unit tests - mock all external dependencies.
- pytest-asyncio for async tests.
- Test cross-customer data isolation for every endpoint.
- Run make test before marking work complete and include output in the Walkthrough.

