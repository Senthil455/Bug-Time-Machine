import { render } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { vi } from 'vitest'
import { routes } from '../routes'

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, refetchOnWindowFocus: false, staleTime: 0, gcTime: Infinity },
      mutations: { retry: false },
    },
  })
}

/** Renders the full application at `initialEntry` with an in-memory router. */
export function renderRoute(initialEntry: string) {
  const queryClient = makeQueryClient()
  const router = createMemoryRouter(routes, { initialEntries: [initialEntry] })
  const view = render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return { ...view, router, queryClient }
}

export interface FetchRoute {
  /** Substring matched against the request URL — first match wins. */
  match: string
  body: unknown
  status?: number
}

const DEFAULT_ROUTES: FetchRoute[] = [
  {
    match: '/health',
    body: {
      status: 'ok',
      version: '0.1.0',
      environment: 'test',
      database: 'ok',
      llm_provider: 'stub',
      sentry_enabled: false,
    },
  },
]

/** Replaces `fetch` with a route-based stub (first match wins, then defaults). */
export function stubFetch(routesToMatch: FetchRoute[] = []) {
  const handler = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url =
      typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const all = [...routesToMatch, ...DEFAULT_ROUTES]
    const hit = all.find((route) => url.includes(route.match))
    if (!hit) {
      throw new Error(`Unmocked fetch: ${init?.method ?? 'GET'} ${url}`)
    }
    return new Response(JSON.stringify(hit.body), {
      status: hit.status ?? 200,
      headers: { 'content-type': 'application/json' },
    })
  }
  const fetchMock = vi.fn(handler)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}
