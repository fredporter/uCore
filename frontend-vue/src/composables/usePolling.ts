/**
 * @module composables/usePolling
 * @description Shared polling composable with configurable interval, backoff,
 * visibility-aware, and online-aware behavior.
 */
import { ref, onMounted, onBeforeUnmount, computed, watch } from "vue";

export interface PollingOptions {
  /** Base interval in ms when tab is active */
  activeInterval?: number;
  /** Base interval in ms when tab is idle/hidden */
  idleInterval?: number;
  /** Maximum interval with exponential backoff */
  maxInterval?: number;
  /** Backoff multiplier */
  backoffMultiplier?: number;
  /** Pause when document is hidden */
  pauseWhenHidden?: boolean;
  /** Pause when offline */
  pauseWhenOffline?: boolean;
  /** Initial delay before first poll */
  initialDelay?: number;
  /** Run immediately on mount */
  immediate?: boolean;
}

export interface PollingState {
  isPolling: boolean;
  lastRun: number | null;
  nextRun: number | null;
  error: Error | null;
  consecutiveErrors: number;
}

/**
 * Creates a polling controller with visibility and online awareness.
 * @param pollFn - Async function to call on each poll
 * @param options - Polling configuration
 */
export function usePolling(
  pollFn: () => Promise<void>,
  options: PollingOptions = {},
) {
  const {
    activeInterval = 3000,
    idleInterval = 15000,
    maxInterval = 60000,
    backoffMultiplier = 2,
    pauseWhenHidden = true,
    pauseWhenOffline = true,
    initialDelay = 0,
    immediate = true,
  } = options;

  const state = ref<PollingState>({
    isPolling: false,
    lastRun: null,
    nextRun: null,
    error: null,
    consecutiveErrors: 0,
  });

  let timerId: ReturnType<typeof setTimeout> | null = null;
  let isPaused = false;
  let currentInterval = activeInterval;
  let isActive = !document.hidden;
  let isOnline = navigator.onLine;

  const effectiveInterval = computed(() => {
    if (isPaused) return Infinity;
    const base = isActive ? activeInterval : idleInterval;
    const withBackoff = Math.min(base * Math.pow(backoffMultiplier, state.value.consecutiveErrors), maxInterval);
    return withBackoff;
  });

  async function runPoll(): Promise<void> {
    if (isPaused) return;
    
    state.value.isPolling = true;
    state.value.error = null;
    
    try {
      await pollFn();
      state.value.lastRun = Date.now();
      state.value.consecutiveErrors = 0;
    } catch (err) {
      state.value.error = err instanceof Error ? err : new Error(String(err));
      state.value.consecutiveErrors++;
    } finally {
      state.value.isPolling = false;
      scheduleNext();
    }
  }

  function scheduleNext(): void {
    if (timerId) clearTimeout(timerId);
    
    const interval = effectiveInterval.value;
    if (interval === Infinity) return;
    
    state.value.nextRun = Date.now() + interval;
    timerId = setTimeout(runPoll, interval);
  }

  function pause(): void {
    isPaused = true;
    if (timerId) clearTimeout(timerId);
    timerId = null;
  }

  function resume(): void {
    isPaused = false;
    scheduleNext();
  }

  function stop(): void {
    pause();
    state.value.isPolling = false;
  }

  function resetBackoff(): void {
    state.value.consecutiveErrors = 0;
  }

  // Visibility handling
  function onVisibilityChange(): void {
    if (!pauseWhenHidden) return;
    isActive = !document.hidden;
    if (isActive) {
      resume();
    } else {
      pause();
    }
  }

  // Online/offline handling
  function onOnline(): void {
    if (!pauseWhenOffline) return;
    isOnline = true;
    resume();
  }

  function onOffline(): void {
    if (!pauseWhenOffline) return;
    isOnline = false;
    pause();
  }

  onMounted(() => {
    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    
    isActive = !document.hidden;
    isOnline = navigator.onLine;
    
    if (immediate) {
      if (initialDelay > 0) {
        setTimeout(runPoll, initialDelay);
      } else {
        runPoll();
      }
    } else {
      scheduleNext();
    }
  });

  onBeforeUnmount(() => {
    document.removeEventListener("visibilitychange", onVisibilityChange);
    window.removeEventListener("online", onOnline);
    window.removeEventListener("offline", onOffline);
    if (timerId) clearTimeout(timerId);
  });

  return {
    state,
    runPoll,
    pause,
    resume,
    stop,
    resetBackoff,
    effectiveInterval,
  };
}

/**
 * Job status vocabulary shared across surfaces.
 */
export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

/**
 * Normalizes various status strings to the shared vocabulary.
 */
export function normalizeJobStatus(status: string): JobStatus {
  const s = status.toLowerCase();
  if (s.includes("run") || s.includes("process") || s === "active") return "running";
  if (s.includes("complete") || s.includes("success") || s === "done") return "completed";
  if (s.includes("fail") || s.includes("error")) return "failed";
  if (s.includes("cancel") || s.includes("abort")) return "cancelled";
  return "queued";
}
