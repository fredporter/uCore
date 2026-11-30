<template>
  <section class="wf-approvals wf-zen-surface" aria-label="Approvals">
    <header class="wf-approvals__header">
      <div>
        <p class="wf-standard-header__kicker">Engineering</p>
        <h2>Approvals</h2>
        <p>
          Cards reconciled against git. A card is only done when its patches are in main;
          replayed commits are matched by patch, not by hash. Approve, reconcile and park
          move the card through the board runtime and leave a receipt.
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
            <button class="usx-btn" type="button" :disabled="busy === item.card" @click="openAnnotate(item.card)">
              <UIcon name="draw" /> Annotate
            </button>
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
        <div v-if="canApprove(item) || canPark(item) || actionNote[item.card]" class="wf-approvals__controls">
          <button
            v-if="canApprove(item)"
            class="usx-btn"
            type="button"
            :disabled="actionBusy === item.card"
            @click="settleRound(item, 'approve')"
          >
            <UIcon name="task_alt" /> Approve round
          </button>
          <button
            v-if="canReconcile(item)"
            class="usx-btn"
            type="button"
            :disabled="actionBusy === item.card"
            @click="settleRound(item, 'reconcile')"
          >
            <UIcon name="sync_alt" /> Reconcile
          </button>
          <button
            v-if="canPark(item)"
            class="usx-btn"
            type="button"
            :disabled="actionBusy === item.card"
            @click="settleRound(item, 'park')"
          >
            Park
          </button>
          <small v-if="actionNote[item.card]" class="wf-approvals__path">{{ actionNote[item.card] }}</small>
        </div>
      </li>
    </ul>
    <dialog ref="dialogRef" class="wf-approvals__dialog" aria-label="Annotate card">
      <form method="dialog" class="wf-approvals__dialog-body" @submit.prevent>
        <header class="wf-approvals__head">
          <strong>Annotate {{ annotating }}</strong>
          <span class="wf-approvals__column">{{ note ? 'note ready' : 'draw a region, then write the note' }}</span>
        </header>
        <p v-if="captureError" class="wf-approvals__flag">{{ captureError }}</p>
        <div class="wf-approvals__stage" v-show="captureUrl">
          <div class="wf-approvals__frame">
            <img ref="imgRef" :src="captureUrl" alt="Preview capture" @load="resetCanvas" />
            <canvas
              ref="canvasRef"
              width="1280"
              height="800"
              @pointerdown="startShape"
              @pointermove="moveShape"
              @pointerup="endShape"
            ></canvas>
          </div>
        </div>
        <label class="wf-approvals__field">
          <span>Note for Cline</span>
          <textarea v-model="note" rows="4" maxlength="4000" placeholder="What should change on this surface?"></textarea>
        </label>
        <p v-if="sendResult" class="wf-approvals__path">{{ sendResult }}</p>
        <footer class="wf-approvals__controls">
          <button class="usx-btn" type="button" :disabled="sending || !note.trim()" @click="sendAnnotation">
            {{ sending ? 'Sending…' : 'Send to Cline' }}
          </button>
          <button class="usx-btn" type="button" @click="closeAnnotate">Close</button>
        </footer>
      </form>
    </dialog>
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
  main_ref?: string;
  main_head?: string;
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

const dialogRef = ref<HTMLDialogElement | null>(null);
const imgRef = ref<HTMLImageElement | null>(null);
const canvasRef = ref<HTMLCanvasElement | null>(null);
const annotating = ref('');
const captureUrl = ref('');
const note = ref('');
const shapes = ref<{ x: number; y: number; w: number; h: number }[]>([]);
const captureError = ref('');
const sendResult = ref('');
const sending = ref(false);
let drawing: { x: number; y: number } | null = null;

async function openAnnotate(card: string): Promise<void> {
  annotating.value = card;
  captureError.value = '';
  sendResult.value = '';
  note.value = '';
  shapes.value = [];
  captureUrl.value = '';
  busy.value = card;
  try {
    const response = await fetch(`/api/approvals/${card}/capture`, {
      method: 'POST',
      headers: { 'x-ucore-confirm': 'yes' },
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || `Capture failed (${response.status})`);
    captureUrl.value = `/api/approvals/${card}/capture?ts=${Date.now()}`;
    dialogRef.value?.showModal?.();
  } catch (cause) {
    captureError.value = cause instanceof Error ? cause.message : 'Capture failed';
    previewErrorCard.value = card;
    previewError.value = captureError.value;
  } finally {
    busy.value = '';
  }
}

function closeAnnotate(): void {
  dialogRef.value?.close?.();
  captureUrl.value = '';
  shapes.value = [];
  sendResult.value = '';
}

function point(event: PointerEvent) {
  const canvas = canvasRef.value!;
  const rect = canvas.getBoundingClientRect();
  return {
    x: Math.round(((event.clientX - rect.left) / Math.max(1, rect.width)) * canvas.width),
    y: Math.round(((event.clientY - rect.top) / Math.max(1, rect.height)) * canvas.height),
  };
}

function startShape(event: PointerEvent): void {
  if (!canvasRef.value) return;
  drawing = point(event);
  canvasRef.value.setPointerCapture?.(event.pointerId);
}

function moveShape(event: PointerEvent): void {
  if (!drawing) return;
  drawShapes([...shapes.value, rectOf(drawing, point(event))]);
}

function endShape(event: PointerEvent): void {
  if (!drawing) return;
  const shape = rectOf(drawing, point(event));
  drawing = null;
  if (shape.w > 4 && shape.h > 4) shapes.value = [...shapes.value, shape];
  drawShapes(shapes.value);
}

function rectOf(a: { x: number; y: number }, b: { x: number; y: number }) {
  return {
    x: Math.min(a.x, b.x),
    y: Math.min(a.y, b.y),
    w: Math.abs(a.x - b.x),
    h: Math.abs(a.y - b.y),
  };
}

function drawShapes(list: { x: number; y: number; w: number; h: number }[]): void {
  const canvas = canvasRef.value;
  const ctx = canvas?.getContext?.('2d');
  if (!canvas || !ctx) return;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.lineWidth = 4;
  ctx.strokeStyle = '#f85149';
  ctx.fillStyle = 'rgba(248, 81, 73, 0.12)';
  for (const shape of list) {
    ctx.fillRect(shape.x, shape.y, shape.w, shape.h);
    ctx.strokeRect(shape.x, shape.y, shape.w, shape.h);
  }
}

function resetCanvas(): void {
  drawShapes(shapes.value);
}

async function sendAnnotation(): Promise<void> {
  const img = imgRef.value;
  const canvas = canvasRef.value;
  if (!img || !canvas || !annotating.value) return;
  sending.value = true;
  try {
    const composed = document.createElement('canvas');
    composed.width = canvas.width;
    composed.height = canvas.height;
    const ctx = composed.getContext('2d');
    if (!ctx) throw new Error('canvas unavailable');
    ctx.drawImage(img, 0, 0, composed.width, composed.height);
    ctx.drawImage(canvas, 0, 0);
    const image = composed.toDataURL('image/png');
    const surface = previewFor(annotating.value)?.url ?? '';
    const response = await fetch(`/api/approvals/${annotating.value}/annotate`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'x-ucore-confirm': 'yes' },
      body: JSON.stringify({ note: note.value, shapes: shapes.value, image, surface }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || `Send failed (${response.status})`);
    sendResult.value = payload.delivery?.ok
      ? `Delivered to Cline (${payload.id}).`
      : `Stored and queued (${payload.id}): ${payload.delivery?.reason ?? 'no live session'}`;
  } catch (cause) {
    sendResult.value = cause instanceof Error ? cause.message : 'Send failed';
  } finally {
    sending.value = false;
  }
}

const actionBusy = ref('');
const actionNote = ref<Record<string, string>>({});

function canApprove(item: ApprovalItem): boolean {
  return item.state === 'landed' && item.column === 'review';
}

function canReconcile(item: ApprovalItem): boolean {
  return canApprove(item) && item.flags.some((flag) => flag.code === 'landed_while_in_review');
}

function canPark(item: ApprovalItem): boolean {
  return item.column === 'review' || item.column === 'in_progress';
}

async function settleRound(item: ApprovalItem, intent: 'approve' | 'reconcile' | 'park'): Promise<void> {
  const card = item.card;
  let reason = '';
  if (intent === 'park') {
    const answer = window.prompt('Why park this round?');
    if (!answer) return;
    reason = answer.trim();
    if (reason.length < 8) {
      actionNote.value = { ...actionNote.value, [card]: 'A park reason needs at least 8 characters.' };
      return;
    }
  } else {
    const verb = intent === 'reconcile' ? 'Reconcile' : 'Approve';
    const confirmed = window.confirm(
      `${verb} ${card}? ${item.applied} of ${item.commits} commits are already on ${item.main_ref || 'main'} (${item.main_head}). The branch is kept.`,
    );
    if (!confirmed) return;
  }
  actionBusy.value = card;
  try {
    const response = await fetch(`/api/approvals/${card}/round`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'x-ucore-confirm': 'yes' },
      body: JSON.stringify({ intent, reason }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || `Settle failed (${response.status})`);
    actionNote.value = {
      ...actionNote.value,
      [card]: `${intent}: moved ${payload.before.column} → ${payload.after.column} · receipt ${payload.id}`,
    };
    await load();
  } catch (cause) {
    actionNote.value = {
      ...actionNote.value,
      [card]: cause instanceof Error ? cause.message : 'Settle failed',
    };
  } finally {
    actionBusy.value = '';
  }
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
.wf-approvals__dialog {
  width: min(1100px, 94vw);
  max-height: 92vh;
  overflow: auto;
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-lg, 12px);
  padding: var(--usx-spacing-lg);
  background: var(--usx-color-surface, #fff);
  color: var(--usx-color-on-surface);
}
.wf-approvals__dialog::backdrop { background: rgb(0 0 0 / 0.55); }
.wf-approvals__dialog-body { display: grid; gap: var(--usx-spacing-md); }
.wf-approvals__stage { display: flex; justify-content: center; }
.wf-approvals__frame { position: relative; max-width: 100%; line-height: 0; }
.wf-approvals__frame img {
  display: block;
  width: auto;
  max-width: 100%;
  max-height: 52vh;
  height: auto;
  border-radius: 8px;
}
.wf-approvals__frame canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  cursor: crosshair;
  touch-action: none;
}
.wf-approvals__field {
  display: grid;
  gap: var(--usx-spacing-xs);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}
.wf-approvals__field textarea {
  font: inherit;
  padding: var(--usx-spacing-sm);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: 8px;
  background: transparent;
  color: var(--usx-color-on-surface);
}
</style>

