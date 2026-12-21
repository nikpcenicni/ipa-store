# IPA Store frontend

Vite + React 18 + TypeScript + react-router v6. Plain CSS, mobile-first.

- `npm install && npm run dev` — dev server on :5173, proxying `/api`, `/auth`,
  `/register/profile`, `/register/udid`, `/manifest`, `/ipas`, `/metrics` to `localhost:8000`.
- `npm run build` — typecheck + production build into `dist/`.
- `npm test` — vitest (api wrapper behaviour).
- Docker: multi-stage build, nginx serves `dist` with SPA fallback on port 80.

Backend routes (`/auth/*`, `/register/profile`, `/api/admin/devices/export.txt`) are plain `<a href>` navigations, never router links.
SPA routes: `/`, `/apps`, `/install/:appId`, `/register`, `/admin/devices`, `/admin/sources`.
