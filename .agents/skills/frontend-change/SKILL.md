---
name: frontend-change
description: Build or modify the React/TypeScript SPA (Vite, react-router) used by iPhone users and admins. Use for any edit under frontend/.
metadata:
  model-tier: balanced
---

# Frontend change

## Map
- `src/api.ts`: the **only** place that calls `fetch`. Sends `credentials: 'same-origin'`, adds `X-Requested-With: ipa-store` on mutating requests, redirects to `/auth/login?next=` on 401. Types mirror `docs/api-contract.md`.
- `src/App.tsx`: layout, navigation, routes. `src/pages/*`: Register, Apps, Install (`thisDevice.ts` finds out which registered device the browser runs on). `src/admin/*`: the admin pages. `src/JobsPanel.tsx`: job polling.
- `src/styles.css`: a single stylesheet; mobile-first; light and dark via `prefers-color-scheme`.

## Rules
- Backend routes (`/auth/*`, `/register/profile`, `/api/admin/devices/export.txt`) are plain `<a href>`, never router links.
- The UI must work one-handed on an iPhone in Safari: check 390×844 first, then desktop.
- Installation and enrollment only work in Safari on iOS. Keep the in-app-browser and non-iOS warnings.
- Admin views must explain the manual Apple-portal step after approval, and offer "Re-sign all apps".
- No new UI framework or heavy dependency without a strong reason.

## Steps
1. Change types in `api.ts` first if the contract changed.
2. Implement it, handling the loading, empty, error (show the backend `detail`) and 403 states.
3. `npm run build` (type-checks) and `npx vitest run` must pass.
4. Visual check: run the backend with dev login (`docs/install/09-local-development.md`), `npm run dev`, take screenshots at iPhone and desktop sizes in light and dark mode, and look at them before finishing. Update `docs/screenshots/` if a page changed noticeably.
