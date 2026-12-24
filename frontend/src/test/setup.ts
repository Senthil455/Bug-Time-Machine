import '@testing-library/jest-dom/vitest'
import { afterEach } from 'vitest'
import { cleanup } from '@testing-library/react'

afterEach(() => {
  cleanup()
})

/* ------------------------------------------------------------------ */
/* jsdom polyfills used by Recharts and the SSE hook                   */
/* ------------------------------------------------------------------ */

class ResizeObserverStub {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}

if (!('ResizeObserver' in globalThis)) {
  Object.assign(globalThis, { ResizeObserver: ResizeObserverStub })
}

class EventSourceStub {
  readonly CONNECTING = 0
  readonly OPEN = 1
  readonly CLOSED = 2
  url: string
  readyState = 1
  withCredentials = false
  onopen: ((event: Event) => void) | null = null
  onmessage: ((event: MessageEvent<string>) => void) | null = null
  onerror: ((event: Event) => void) | null = null

  constructor(url: string) {
    this.url = url
  }

  addEventListener(_type: string, _listener: (event: MessageEvent<string>) => void): void {}
  removeEventListener(_type: string, _listener: (event: MessageEvent<string>) => void): void {}
  close(): void {}
}

if (!('EventSource' in globalThis)) {
  Object.assign(globalThis, { EventSource: EventSourceStub })
}

// jsdom's SVGElement has no getBBox; Recharts measures text with it.
const svgPrototype = SVGElement.prototype as unknown as { getBBox?: () => DOMRect }
svgPrototype.getBBox = function getBBox(): DOMRect {
  return {
    x: 0,
    y: 0,
    width: 0,
    height: 0,
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    toJSON(): Record<string, unknown> {
      return {}
    },
  } as DOMRect
}

// jsdom does not implement blob URLs; the report export tests spy on these.
if (typeof URL.createObjectURL !== 'function') {
  URL.createObjectURL = () => 'blob:jsdom-stub'
}
if (typeof URL.revokeObjectURL !== 'function') {
  URL.revokeObjectURL = () => {}
}

/* ------------------------------------------------------------------ */
/* React Router data router builds `Request`s with jsdom's AbortSignal, */
/* which Node's undici `Request` rejects. Tolerate foreign signals so  */
/* client-side navigation works under test.                            */
/* ------------------------------------------------------------------ */

const NativeRequest = globalThis.Request

function compatibleInit(init: RequestInit | undefined): RequestInit | undefined {
  if (!init?.signal) return init
  try {
    void new NativeRequest('http://localhost/', { signal: init.signal })
    return init
  } catch {
    const { signal: _foreignSignal, ...rest } = init
    return rest
  }
}

globalThis.Request = class CompatibleRequest extends NativeRequest {
  constructor(input: RequestInfo | URL, init?: RequestInit) {
    super(input, compatibleInit(init))
  }
} as typeof Request
