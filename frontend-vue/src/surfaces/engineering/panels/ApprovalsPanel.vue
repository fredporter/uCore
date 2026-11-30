<template>
  <section class="wf-approvals wf-zen-surface" aria-label="Approvals">
    <header class="wf-approvals__header">
      <div>
        <p class="wf-standard-header__kicker">Engineering</p>
        <h2>Approvals</h2>
        <p>
          Cards reconciled against git. A card is only done when its patches are in main;
          replayed commits are matched by patch, not by hash. This view never writes.
        </p>
      </div>
      <div class="wf-approvals__actions">
        <button class="usx-btn" type="button" :disabled="loading" @click="load">
          <UIcon name="refresh" /> Refresh
        </button>
        <a class="usx-btn" :href="boardUrl" target="_blank" rel="noopener noreferrer">
          <UIcon name="open_in_new" /> Open board
        </a>
      </div>
    </header>

    <p v-if="loading" class="wf-approvals__state">Reading the board and the repositories…</p>
    <p v-else-if="error" class="wf-approvals__state wf-approvals__state--error">
      {{ error }}
      <button class="usx-btn" type="button" @click="load">Retry</button>
    </p>
    <p v-else-if="!items.length" class="wf-approvals__state">
      No live cards. Completed cards move out of the board, so nothing needs approval.
    </p>

    <ul v-else class="wf-approvals__list">
      <li v-for="item in items" :key="item.card" class="wf-approvals__row">
        <div class="wf-approvals__head">
          <code class="wf-approvals__id">{{ item.card }}</code>
          <strong class="wf-approvals__title">{{ item.title || 'Untitled card' }}</strong>
          <UBadge :type="badgeType(item.state)" size="sm">{{ stateLabel(item.state) }}</UBadge>
          <span class="wf-approvals__column">{{ item.column.replace('_', ' ') }}</span>
        </div>
        <p class="wf-approvals__meta">
          {{ repoName(item.repository) }} ·
          <code>{{ item.branch || 'no branch' }}</code> ·
          {{ item.commits }} commit{{ item.commits === 1 ? '' : 's' }}
          ({{ item.applied }} on main, {{ item.pending }} pending) ·
          main ahead {{ item.main_ahead }} ·
          {{ formatAge(item.age_seconds) }}
        </p>
        <p v-for="flag in item.flags" :key="flag.code" class="wf-approvals__flag">
          <UIcon name="warning" /> {{ flag.detail }}
        </p>
        <p class="wf-approvals__path">
          <code>{{ item.worktree || 'no card worktree' }}</code>
        </p>
        <div class="wf-approvals__controls">
          <template v-if="previewFor(item.card)">
            <a class="usx-btn" :href="previewFor(item.card)!.url!" target="_blank" rel="noopener noreferrer">
              <UIcon name="open_in_new" /> Open preview
            </a>
            <button class="usx-btn" type="button" :disabled="busy === item.card" @click="stopPreview(item.card)">
              Stop
            </button>
          </template>
          <button v-else class="usx-btn" type="button" :disabled="busy === item.card" @click="startPreview(item.card)">
            <UIcon name="play_arrow" />
            {{ busy === item.card ? 'Starting…' : 'Start preview' }}
          </button>
          <small v-if="previewFor(item.card)?.warning" class="wf-approvals__path">
            {{ previewFor(item.card)!.warning }}
          </small>
          <span v-if="previewError && previewErrorCard === item.card" class="wf-approvals__flag">
            <UIcon name="error" /> {{ previewError }}
          </span>
        </div>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue';
import UBadge from '../../../skills/atoms/UBadge.vue';
import UIcon from '../../../skills/atoms/UIcon.vue';

interface ApprovalFlag {
  code: string;
  detail: string;
}

interface ApprovalItem {
  card: string;
  board: string;
  title: string;
  column: string;
  repository: string;
  branch: string;
  commits: number;
  applied: number;
  pending: number;
  main_ahead: number;
  age_seconds: number;
  state: string;
  flags: ApprovalFlag[];
  worktree: string | null;
}

interface PreviewState {
  status: string;
  url: string | null;
  strategy?: string;
  warning?: string;
}

const boardUrl = 'http://127.0.0.1:3484/ucore';
const items = ref<ApprovalItem[]>([]);
const previews = ref<Record<string, PreviewState>>({});
const loading = ref(true);
const error = ref('');
const busy = ref('');
const previewError = ref('');
const previewErrorCard = ref('');

function previewFor(card: string): PreviewState | null {
  const entry = previews.value[card];
  return entry && entry.status === 'running' && entry.url ? entry : null;
}

async function loadPreviews(): Promise<void> {
  try {
    const response = await fetch('/api/approvals/previews', { signal: AbortSignal.timeout(8000) });
    if (!response.ok) return;
    const payload = await response.json();
    previews.value = payload.items ?? {};
  } catch {
    // The queue still works without preview state.
  }
}

async function startPreview(card: string): Promise<void> {
  busy.value = card;
  previewError.value = '';
  previewErrorCard.value = '';
  try {
    const response = await fetch(`/api/approvals/${card}/preview`, {
      method: 'POST',
      headers: { 'x-ucore-confirm': 'yes' },
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || `Preview failed (${response.status})`);
    await loadPreviews();
    if (payload.url) window.open(payload.url, '_blank', 'noopener');
  } catch (cause) {
    previewErrorCard.value = card;
    previewError.value = cause instanceof Error ? cause.message : 'Preview failed';
  } finally {
    busy.value = '';
  }
}

async function stopPreview(card: string): Promise<void> {
  busy.value = card;
  previewError.value = '';
  previewErrorCard.value = '';
  try {
    const response = await fetch(`/api/approvals/${card}/preview`, {
      method: 'DELETE',
      headers: { 'x-ucore-confirm': 'yes' },
    });
    if (!response.ok) throw new Error(`Stop failed (${response.status})`);
    await loadPreviews();
  } catch (cause) {
    previewErrorCard.value = card;
    previewError.value = cause instanceof Error ? cause.message : 'Stop failed';
  } finally {
    busy.value = '';
  }
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = '';
  try {
    const response = await fetch('/api/approvals', { signal: AbortSignal.timeout(15000) });
    if (response.status === 401) {
      error.value = 'Choose a local profile first.';
      items.value = [];
      return;
    }
    if (!response.ok) throw new Error(`Approvals read failed (${response.status})`);
    const payload = await response.json();
    items.value = Array.isArray(payload.items) ? payload.items : [];
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Approvals read failed';
    items.value = [];
  } finally {
    loading.value = false;
  }
}

function badgeType(state: string): 'success' | 'warning' | 'error' | 'info' {
  if (state === 'landed') return 'success';
  if (state === 'partial') return 'warning';
  if (state === 'no_worktree') return 'error';
  return 'info';
}

function stateLabel(state: string): string {
  if (state === 'landed') return 'on main';
  if (state === 'partial') return 'partly on main';
  if (state === 'not_started') return 'not started';
  if (state === 'no_worktree') return 'no code';
  return 'pending';
}

function repoName(path: string): string {
  return path.split('/').filter(Boolean).pop() ?? path;
}

function formatAge(seconds: number): string {
  if (seconds < 90) return 'just now';
  const minutes = Math.floor(seconds / 60);
  if (minutes < 90) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 36) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

onMounted(() => {
  void load();
  void loadPreviews();
});
</script>

<style scoped>
.wf-approvals { padding: var(--usx-spacing-xl); }
.wf-approvals__header {
  display: flex;
  justify-content: space-between;
  gap: var(--usx-spacing-lg);
  align-items: flex-start;
}
.wf-approvals__header h2 { margin: 0 0 var(--usx-spacing-xs); }
.wf-approvals__header p {
  margin: 0;
  max-width: var(--usx-prose-width);
  color: var(--usx-color-on-surface-muted);
}
.wf-approvals__actions { display: flex; gap: var(--usx-spacing-sm); flex-wrap: wrap; }
.wf-approvals__state { margin-top: var(--usx-spacing-lg); color: var(--usx-color-on-surface-muted); }
.wf-approvals__state--error { color: var(--usx-color-danger, var(--usx-color-on-surface)); }
.wf-approvals__list {
  list-style: none;
  margin: var(--usx-spacing-lg) 0 0;
  padding: 0;
  display: grid;
  gap: var(--usx-spacing-md);
}
.wf-approvals__row {
  list-style: none;
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg, 12px);
  padding: var(--usx-spacing-md) var(--usx-spacing-lg);
}
.wf-approvals__head { display: flex; align-items: center; gap: var(--usx-spacing-sm); flex-wrap: wrap; }
.wf-approvals__id { font-size: var(--usx-font-size-xs); color: var(--usx-color-on-surface-muted); }
.wf-approvals__title { flex: 1 1 16rem; }
.wf-approvals__column {
  font-size: var(--usx-font-size-xs);
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--usx-color-on-surface-muted);
}
.wf-approvals__meta {
  margin: var(--usx-spacing-xs) 0 0;
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}
.wf-approvals__flag {
  margin: var(--usx-spacing-xs) 0 0;
  font-size: var(--usx-font-size-sm);
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  color: var(--usx-color-warning);
}
.wf-approvals__path {
  margin: var(--usx-spacing-xs) 0 0;
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
  overflow-wrap: anywhere;
}
.wf-approvals__controls {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  flex-wrap: wrap;
  margin-top: var(--usx-spacing-sm);
}
</style>

