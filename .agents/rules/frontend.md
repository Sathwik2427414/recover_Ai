---
glob: frontend/src/**/*.{ts,tsx}
---
# Frontend Rules

- Use server and client components appropriately in Next.js App Router.
- Use generated API types only from frontend/src/types/api.d.ts - never hand-edit this file.
- TanStack Query for all server state management.
- Zustand only for UI state (not server data).
- Use design tokens from styles/tokens.css only - no hard-coded colors or sizes.
- Every interactive element must be keyboard reachable and have an accessible label.
- Meet WCAG 2.1 AA contrast and accessibility requirements.
- Run pnpm type-check before marking a task complete.

