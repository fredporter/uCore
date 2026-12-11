/**
 * @module api/base
 * @description Single source of truth for uCore API base URLs.
 *
 * No build-time environment variables are read in the browser: the app is
 * always served same-origin by uCore (Vite proxies `/api` in development),
 * so the page origin is the backend. Runtime configuration that genuinely
 * varies per install (e.g. the Groovebox iframe target) is fetched from the
 * backend config API instead of being baked in at build time.
 */

const pageOrigin =
  typeof window !== 'undefined' && window.location?.origin ? window.location.origin : ''

/** Base URL for the Snackbar container orchestrator (same origin). */
export const SNACKBAR_BASE: string = pageOrigin

/** Base URL for the uCore backend API (same origin). */
export const UCORE_BASE: string = pageOrigin

/**
 * Base URL for a local Ollama inference host. Ollama is a separate local
 * service, not served by uCore, so this stays the well-known loopback
 * default; installs that move it configure the backend, which proxies
 * model calls server-side.
 */
export const OLLAMA_BASE: string = 'http://localhost:11434'

/** Backward-compatible aliases (prefer the *_BASE names above). */
export const SNACKBAR_API = SNACKBAR_BASE
export const UCORE_API = UCORE_BASE
export const OLLAMA_API = OLLAMA_BASE
