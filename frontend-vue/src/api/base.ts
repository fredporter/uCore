/**
 * @module api/base
 * @description Single source of truth for uCore API base URLs.
 *
 * All stores and API clients should import from here instead of
 * declaring per-file `const X = import.meta.env.VITE_... || fallback`.
 *
 * Supported env vars:
 *   VITE_SNACKBAR_URL  – Snackbar container host (default: the page origin)
 *   VITE_UCORE_URL     – uCore backend host (falls back to VITE_SNACKBAR_URL)
 *   VITE_OLLAMA_URL    – Ollama LLM inference host (default: localhost:11434)
 */

function withoutTrailingSlash(value: string | undefined): string {
  return (value || '').replace(/\/+$/, '')
}

/**
 * Same-origin by default: uCore serves the app and Vite proxies `/api` in
 * development, so the page's own origin is always the right backend. The old
 * default pointed at `http://localhost:8484` while the app ran on `127.0.0.1`,
 * making every request cross-origin; the backend does not allow the
 * `X-Udos-Profile` header, so chat history failed its preflight.
 */
const pageOrigin =
  typeof window !== 'undefined' && window.location?.origin ? window.location.origin : ''

/** Base URL for the Snackbar container orchestrator. */
export const SNACKBAR_BASE: string =
  withoutTrailingSlash(import.meta.env.VITE_SNACKBAR_URL) || pageOrigin

/** Base URL for the uCore backend API. */
export const UCORE_BASE: string =
  withoutTrailingSlash(import.meta.env.VITE_UCORE_URL) || SNACKBAR_BASE

/** Base URL for Ollama local LLM inference. */
export const OLLAMA_BASE: string =
  withoutTrailingSlash(import.meta.env.VITE_OLLAMA_URL) || 'http://localhost:11434'

/** Backward-compatible aliases (prefer the *_BASE names above). */
export const SNACKBAR_API = SNACKBAR_BASE
export const UCORE_API = UCORE_BASE
export const OLLAMA_API = OLLAMA_BASE