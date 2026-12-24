import { useEffect, useRef } from 'react'
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseQueryResult,
} from '@tanstack/react-query'
import { apiFetch, apiText, apiUpload, sseUrl } from './client'
import type {
  BenchmarksResponse,
  CommitListResponse,
  EvidenceListResponse,
  ExperimentIn,
  ExperimentOut,
  Health,
  HypothesisListResponse,
  IncidentDetail,
  IncidentIn,
  IncidentOut,
  InvestigationDetail,
  InvestigationIn,
  InvestigationOut,
  InvestigationReport,
  InvestigationStatus,
  Metrics,
  SseEventName,
  TimelineResponse,
} from './types'

/** Central cache keys so invalidation stays consistent. */
export const queryKeys = {
  health: ['health'] as const,
  metrics: ['metrics'] as const,
  benchmarks: ['benchmarks'] as const,
  incidents: ['incidents'] as const,
  incident: (id: string) => ['incident', id] as const,
  investigations: (status?: InvestigationStatus) => ['investigations', status ?? 'all'] as const,
  investigation: (id: string) => ['investigation', id] as const,
  timeline: (id: string) => ['timeline', id] as const,
  hypotheses: (id: string) => ['hypotheses', id] as const,
  evidence: (id: string) => ['evidence', id] as const,
  commits: (id: string) => ['commits', id] as const,
  report: (id: string, format: 'json' | 'markdown') => ['report', id, format] as const,
}

/* ------------------------------------------------------------------ */
/* Queries                                                             */
/* ------------------------------------------------------------------ */

export function useHealth(): UseQueryResult<Health> {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: () => apiFetch<Health>('/health'),
    staleTime: 60_000,
    retry: 1,
  })
}

export function useMetrics(): UseQueryResult<Metrics> {
  return useQuery({
    queryKey: queryKeys.metrics,
    queryFn: () => apiFetch<Metrics>('/metrics'),
  })
}

export function useBenchmarks(): UseQueryResult<BenchmarksResponse> {
  return useQuery({
    queryKey: queryKeys.benchmarks,
    queryFn: () => apiFetch<BenchmarksResponse>('/benchmarks'),
  })
}

export function useIncident(id: string | undefined): UseQueryResult<IncidentDetail> {
  return useQuery({
    queryKey: queryKeys.incident(id ?? 'none'),
    queryFn: () => apiFetch<IncidentDetail>(`/incidents/${id}`),
    enabled: Boolean(id),
  })
}

export function useInvestigation(id: string | undefined): UseQueryResult<InvestigationDetail> {
  return useQuery({
    queryKey: queryKeys.investigation(id ?? 'none'),
    queryFn: () => apiFetch<InvestigationDetail>(`/investigations/${id}`),
    enabled: Boolean(id),
  })
}

export function useTimeline(id: string | undefined): UseQueryResult<TimelineResponse> {
  return useQuery({
    queryKey: queryKeys.timeline(id ?? 'none'),
    queryFn: () => apiFetch<TimelineResponse>(`/investigations/${id}/timeline`),
    enabled: Boolean(id),
  })
}

export function useHypotheses(id: string | undefined): UseQueryResult<HypothesisListResponse> {
  return useQuery({
    queryKey: queryKeys.hypotheses(id ?? 'none'),
    queryFn: () => apiFetch<HypothesisListResponse>(`/investigations/${id}/hypotheses`),
    enabled: Boolean(id),
  })
}

export function useEvidence(id: string | undefined): UseQueryResult<EvidenceListResponse> {
  return useQuery({
    queryKey: queryKeys.evidence(id ?? 'none'),
    queryFn: () => apiFetch<EvidenceListResponse>(`/investigations/${id}/evidence`),
    enabled: Boolean(id),
  })
}

export function useCommits(id: string | undefined): UseQueryResult<CommitListResponse> {
  return useQuery({
    queryKey: queryKeys.commits(id ?? 'none'),
    queryFn: () => apiFetch<CommitListResponse>(`/investigations/${id}/commits`),
    enabled: Boolean(id),
  })
}

export function useReportJson(id: string | undefined): UseQueryResult<InvestigationReport> {
  return useQuery({
    queryKey: queryKeys.report(id ?? 'none', 'json'),
    queryFn: () => apiFetch<InvestigationReport>(`/investigations/${id}/report?format=json`),
    enabled: Boolean(id),
    retry: false,
  })
}

/** Fetches the Markdown flavour of the report (used by the export button). */
export async function fetchReportMarkdown(id: string): Promise<string> {
  return apiText(`/investigations/${id}/report?format=markdown`)
}

/* ------------------------------------------------------------------ */
/* Mutations                                                           */
/* ------------------------------------------------------------------ */

export function useCreateIncident() {
  return useMutation({
    mutationFn: (input: IncidentIn) =>
      apiFetch<IncidentOut>('/incidents', { method: 'POST', body: JSON.stringify(input) }),
  })
}

export function useUploadLogs() {
  return useMutation({
    mutationFn: ({ incidentId, file }: { incidentId: string; file: File }) =>
      apiUpload<IncidentOut>(`/incidents/${incidentId}/logs`, file),
  })
}

export function useCreateInvestigation() {
  return useMutation({
    mutationFn: (input: InvestigationIn) =>
      apiFetch<InvestigationOut>('/investigations', {
        method: 'POST',
        body: JSON.stringify(input),
      }),
  })
}

export function useStartInvestigation(id: string | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      apiFetch<InvestigationOut>(`/investigations/${id}/start`, { method: 'POST', body: '{}' }),
    onSuccess: () => {
      if (id) {
        void queryClient.invalidateQueries({ queryKey: queryKeys.investigation(id) })
        void queryClient.invalidateQueries({ queryKey: queryKeys.metrics })
      }
    },
  })
}

export function useCancelInvestigation(id: string | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () =>
      apiFetch<InvestigationOut>(`/investigations/${id}/cancel`, { method: 'POST', body: '{}' }),
    onSuccess: () => {
      if (id) {
        void queryClient.invalidateQueries({ queryKey: queryKeys.investigation(id) })
        void queryClient.invalidateQueries({ queryKey: queryKeys.metrics })
      }
    },
  })
}

export function useCreateExperiment(id: string | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: ExperimentIn) =>
      apiFetch<ExperimentOut>(`/investigations/${id}/experiments`, {
        method: 'POST',
        body: JSON.stringify(input),
      }),
    onSuccess: () => {
      if (id) void queryClient.invalidateQueries({ queryKey: queryKeys.investigation(id) })
    },
  })
}

/* ------------------------------------------------------------------ */
/* Live event stream (SSE)                                             */
/* ------------------------------------------------------------------ */

export interface EventStreamHandlers {
  onEvent: (payload: unknown, event: SseEventName) => void
  onError?: (error: Event) => void
}

/**
 * Subscribes to `GET /investigations/{id}/events` for the lifetime of the
 * component. The handler is kept in a ref so re-renders never re-open the
 * stream.
 */
export function useInvestigationEvents(
  id: string | undefined,
  handlers: EventStreamHandlers,
): void {
  const handlersRef = useRef(handlers)
  handlersRef.current = handlers

  useEffect(() => {
    if (!id) return
    const source = new EventSource(sseUrl(`/investigations/${id}/events`))

    const handle = (event: SseEventName) => (messageEvent: MessageEvent<string>) => {
      let payload: unknown = messageEvent.data
      try {
        payload = JSON.parse(messageEvent.data)
      } catch {
        // Keep raw string payloads as-is.
      }
      handlersRef.current.onEvent(payload, event)
    }

    source.addEventListener('progress', handle('progress'))
    source.addEventListener('status', handle('status'))
    source.onmessage = handle('message')
    source.onerror = (error) => handlersRef.current.onError?.(error)

    return () => source.close()
  }, [id])
}
