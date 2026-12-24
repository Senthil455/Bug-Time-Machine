import type { SseProgress } from '../api/types'

export interface FeedItem {
  id: number
  stage: string
  message: string
  at: string
  kind?: string
}

let feedCounter = 0

/** Maps an SSE `progress` payload to a feed row; `null` for unusable payloads. */
export function toFeedItem(payload: unknown): FeedItem | null {
  const progress = payload as Partial<SseProgress> | null
  if (!progress || typeof progress !== 'object') return null
  const message = typeof progress.message === 'string' ? progress.message : null
  if (!message) return null
  feedCounter += 1
  return {
    id: feedCounter,
    stage: typeof progress.stage === 'string' ? progress.stage : 'progress',
    message,
    at: new Date().toLocaleTimeString(undefined, { hour12: false }),
    kind: typeof progress.kind === 'string' ? progress.kind : undefined,
  }
}
