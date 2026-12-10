# Web tests

The web app's tests live inside `packages/web` (vitest co-located `*.test.tsx`
files and Playwright specs in `packages/web/e2e`). This directory exists so
repo-level test orchestration has a stable home for web-related fixtures or
cross-package integration tests.

Run:

```sh
cd packages/web
npm install
npm test
```
