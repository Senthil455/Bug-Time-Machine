# Bug Time Machine — Frontend

Dark-first forensic investigation console for the Bug Time Machine platform.
Built with **Vite + React 18 + TypeScript (strict)**, **Tailwind CSS 3.4**,
**React Router 6**, **TanStack Query 5**, **Recharts** and **lucide-react**.

## Prerequisites

- Node.js 20+ (Node 24 recommended)
- The backend API running at `http://localhost:8000` (contract: [`../docs/API.md`](../docs/API.md))

## Setup

```bash
cd frontend
npm install
```

## Commands

| Command | What it does |
| --- | --- |
| `npm run dev` | Start the dev server (default http://localhost:5173) with `/api` proxied to `http://localhost:8000` |
| `npm run build` | Type-check (`tsc --noEmit`) and produce a production build in `dist/` |
| `npm run preview` | Serve the production build locally |
| `npm run lint` | Run ESLint (flat config, `typescript-eslint`) |
| `npm run test` | Run the component test suite once with Vitest + Testing Library |
| `npm run test:watch` | Run tests in watch mode |

## Routes

| Route | Page |
| --- | --- |
| `/` | Dashboard — metrics, recent incidents, activity, success rate |
| `/new` | New investigation — incident form, optional log upload, investigation creation |
| `/investigations/:id` | Investigation workspace — status, SSE activity feed, timeline / evidence / commits / hypotheses panels |
| `/investigations/:id/timeline` | Time machine timeline — interactive chronological events with detail drawer |
| `/investigations/:id/hypotheses` | Hypothesis explorer — ranked cards with confidence, evidence and experiments |
| `/investigations/:id/lab` | Reproduction lab — experiment list and launch form (explicit `confirm` required) |
| `/investigations/:id/report` | Investigation report — structured sections with JSON / Markdown export |
| `/benchmarks` | Benchmark dashboard — baseline vs optimized comparison (never renders demo numbers) |

## Notes

- All server state is fetched through TanStack Query; live progress uses
  `EventSource` against `GET /api/v1/investigations/{id}/events`.
- API errors are surfaced from the `{error:{code,message}}` envelope as
  banners, inline form errors and toasts.
- The benchmark page hides results when the API reports `demo: true` or an
  empty list, so placeholder numbers can never be mistaken for real data.
