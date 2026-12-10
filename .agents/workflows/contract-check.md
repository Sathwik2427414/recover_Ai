# Contract Check Workflow

Steps to verify the API contract:

1. Start the backend: `make up`
2. Run `make api-types`
3. Fail if the generated file changed and was not committed.
4. Run `tsc` on the frontend: `cd frontend && pnpm type-check`

