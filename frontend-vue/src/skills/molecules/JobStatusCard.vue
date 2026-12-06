<template>
  <article
    class="job-status-card"
    :class="[
      `job-status-card--${status}`,
      { 'job-status-card--compact': compact },
    ]"
  >
    <header class="job-status-card__header">
      <div class="job-status-card__identity">
        <span class="job-status-card__badge" :aria-label="`Status: ${status}`">{{ statusLabel }}</span>
        <h3 class="job-status-card__title" v-if="title">{{ title }}</h3>
        <span class="job-status-card__id" v-if="id">{{ id }}</span>
      </div>
      <div class="job-status-card__time" v-if="startedAt || completedAt">
        <span v-if="status === 'running' && startedAt" class="job-status-card__elapsed">
          <UIcon name="timer" size="xs" /> {{ formatElapsed(startedAt) }}
        </span>
        <span v-else-if="completedAt" class="job-status-card__finished">
          <UIcon name="schedule" size="xs" /> {{ formatDate(completedAt) }}
        </span>
      </div>
    </header>

    <div class="job-status-card__progress" v-if="status === 'running' && progress !== undefined">
      <div class="job-status-card__progress-bar" role="progressbar" :aria-valuenow="progress" aria-valuemin="0" aria-valuemax="100">
        <div class="job-status-card__progress-fill" :style="{ width: `${progress}%` }"></div>
      </div>
      <span class="job-status-card__progress-text">{{ progress }}%</span>
    </div>

    <div class="job-status-card__meta" v-if="meta">
      <template v-for="(value, key) in meta" :key="key">
        <div class="job-status-card__meta-row">
          <span class="job-status-card__meta-key">{{ formatKey(key) }}</span>
          <span class="job-status-card__meta-value">{{ formatValue(value) }}</span>
        </div>
      </template>
    </div>

    <div class="job-status-card__error" v-if="status === 'failed' && error">
      <UIcon name="error" size="xs" /> {{ error }}
    </div>

    <footer class="job-status-card__actions" v-if="$slots.actions">
      <slot name="actions" />
    </footer>
  </article>
</template>

<script setup lang="ts">
/**
 * @component JobStatusCard
 * @description Shared job/status card component using the unified job vocabulary.
 * @category skills/molecules
 * @props {JobStatus} status - Current job status
 * @props {string} title - Job title
 * @props {string} id - Job identifier
 * @props {number} startedAt - Start timestamp
 * @props {number} completedAt - Completion timestamp
 * @props {number} progress - Progress percentage (0-100)
 * @props {Record<string, unknown>} meta - Additional metadata
 * @props {string} error - Error message if failed
 * @props {boolean} compact - Compact display mode
 * @slots actions - Action buttons (retry, cancel, view logs, etc.)
 */
import { computed } from "vue";
import UIcon from "../atoms/UIcon.vue";
import type { JobStatus } from "../../composables/usePolling";

interface Props {
  status: JobStatus;
  title?: string;
  id?: string;
  startedAt?: number;
  completedAt?: number;
  progress?: number;
  meta?: Record<string, unknown>;
  error?: string;
  compact?: boolean;
}

const props = withDefaults(defineProps<Props>(), {
  compact: false,
});

const statusLabels: Record<JobStatus, string> = {
  queued: "Queued",
  running: "Running",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

const statusColors: Record<JobStatus, string> = {
  queued: "var(--usx-color-warning)",
  running: "var(--usx-color-primary)",
  completed: "var(--usx-color-success)",
  failed: "var(--usx-color-danger)",
  cancelled: "var(--usx-color-on-surface-muted)",
};

const statusLabel = computed(() => statusLabels[props.status]);

function formatElapsed(start: number): string {
  const diff = Date.now() - start;
  const seconds = Math.floor(diff / 1000);
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ${seconds % 60}s`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${minutes % 60}m`;
}

function formatDate(ts: number): string {
  return new Date(ts).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatKey(key: string): string {
  return key
    .replace(/([A-Z])/g, " $1")
    .replace(/^./, (str) => str.toUpperCase())
    .replace(/_/g, " ");
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "-";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
</script>

<style scoped>
.job-status-card {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-md);
  background: var(--usx-color-surface);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  transition: border-color var(--usx-transition-fast), box-shadow var(--usx-transition-fast);
}

.job-status-card:hover {
  box-shadow: var(--usx-shadow-sm);
}

.job-status-card--compact {
  padding: var(--usx-spacing-sm);
  gap: var(--usx-spacing-xs);
}

.job-status-card--queued { border-left: 3px solid var(--usx-color-warning); }
.job-status-card--running { border-left: 3px solid var(--usx-color-primary); }
.job-status-card--completed { border-left: 3px solid var(--usx-color-success); }
.job-status-card--failed { border-left: 3px solid var(--usx-color-danger); }
.job-status-card--cancelled { border-left: 3px solid var(--usx-color-on-surface-muted); }

.job-status-card__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
}

.job-status-card__identity {
  display: flex;
  align-items: flex-start;
  gap: var(--usx-spacing-sm);
  flex: 1;
  min-width: 0;
}

.job-status-card__badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 2px 8px;
  border-radius: var(--usx-radius-full);
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-semibold);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--usx-color-on-primary);
  background: var(--job-status-color);
  flex-shrink: 0;
}

.job-status-card__badge::before {
  content: "";
  --job-status-color: var(--usx-color-primary);
}

.job-status-card--queued .job-status-card__badge { --job-status-color: var(--usx-color-warning); }
.job-status-card--running .job-status-card__badge { --job-status-color: var(--usx-color-primary); }
.job-status-card--completed .job-status-card__badge { --job-status-color: var(--usx-color-success); }
.job-status-card--failed .job-status-card__badge { --job-status-color: var(--usx-color-danger); }
.job-status-card--cancelled .job-status-card__badge { --job-status-color: var(--usx-color-on-surface-muted); }

.job-status-card__title {
  margin: 0;
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.job-status-card__id {
  font-size: var(--usx-font-size-xs);
  font-family: var(--usx-font-family-mono);
  color: var(--usx-color-on-surface-muted);
}

.job-status-card__time {
  flex-shrink: 0;
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
}

.job-status-card__elapsed,
.job-status-card__finished {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.job-status-card__progress {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
}

.job-status-card__progress-bar {
  flex: 1;
  height: 6px;
  background: var(--usx-color-surface-variant);
  border-radius: var(--usx-radius-full);
  overflow: hidden;
}

.job-status-card__progress-fill {
  height: 100%;
  background: var(--usx-color-primary);
  border-radius: var(--usx-radius-full);
  transition: width var(--usx-transition-normal);
}

.job-status-card__progress-text {
  font-size: var(--usx-font-size-xs);
  font-family: var(--usx-font-family-mono);
  color: var(--usx-color-on-surface-muted);
  min-width: 3ch;
  text-align: right;
}

.job-status-card__meta {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-1);
  font-size: var(--usx-font-size-sm);
}

.job-status-card__meta-row {
  display: flex;
  gap: var(--usx-spacing-sm);
}

.job-status-card__meta-key {
  color: var(--usx-color-on-surface-muted);
  min-width: 80px;
}

.job-status-card__meta-value {
  color: var(--usx-color-on-surface);
  font-family: var(--usx-font-family-mono);
  overflow-wrap: anywhere;
}

.job-status-card__error {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  padding: var(--usx-spacing-sm);
  background: color-mix(in srgb, var(--usx-color-danger) 10%, transparent);
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-danger);
  font-size: var(--usx-font-size-sm);
}

.job-status-card__actions {
  display: flex;
  gap: var(--usx-spacing-sm);
  padding-block-start: var(--usx-spacing-sm);
  border-block-start: var(--usx-border-width) solid var(--usx-color-border);
}

.job-status-card--compact .job-status-card__header {
  gap: var(--usx-spacing-xs);
}

.job-status-card--compact .job-status-card__title {
  font-size: var(--usx-font-size-sm);
}

.job-status-card--compact .job-status-card__meta {
  font-size: var(--usx-font-size-xs);
}
</style>
