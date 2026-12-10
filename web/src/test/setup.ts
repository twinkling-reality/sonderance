import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// Silence jsdom unimplemented HTMLCanvasElement.getContext warnings while allowing SentinelCanvas fallback cleanly
if (typeof HTMLCanvasElement !== 'undefined') {
  Object.defineProperty(HTMLCanvasElement.prototype, 'getContext', {
    configurable: true,
    value: vi.fn(() => null),
  })
}

afterEach(() => {
  cleanup()
  if (typeof window !== 'undefined' && window.history) {
    window.history.replaceState({}, '', '/')
  }
})
