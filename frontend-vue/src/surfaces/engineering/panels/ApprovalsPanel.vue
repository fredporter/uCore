<template>
  <section class="wf-approvals wf-zen-surface" aria-label="Approvals">
    <header class="wf-approvals__header">
      <div class="wf-approvals__intro">
        <h2>Approvals</h2>
        <p>
          Review cards against main. Replayed commits are matched by patch, and each decision leaves a receipt.
        </p>
      </div>
      <div class="wf-approvals__actions">
        <button class="usx-btn" type="button" :disabled="loading" @click="load">
          <UIcon name="refresh" /> Refresh
        </button>
        <button class="usx-btn" type="button" :disabled="openingBoard" @click="launchBoard('ucore')">
          <UIcon name="open_in_new" /> Open board in Safari
        </button>
      </div>
    </header>

    <p v-if="boardMessage" role="status">{{ boardMessage }}</p>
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
          <div class="wf-approvals__identity">
            <code class="wf-approvals__id">{{ item.card }}</code>
            <strong class="wf-approvals__title">{{ item.title || 'Untitled card' }}</strong>
          </div>
          <UBadge class="wf-approvals__status" :type="badgeType(item.state)" size="sm">{{ stateLabel(item.state) }}</UBadge>
          <span class="wf-approvals__column">{{ item.column.replace('_', ' ') }}</span>
        </div>
        <p class="wf-approvals__meta">
          {{ repoName(item.repository) }} ·
          <code>{{ item.branch || (item.head ? 'detached at ' + item.head : 'no branch') }}</code> ·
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
            <button class="usx-btn" type="button" @click="showPreview(item.card)">
              <UIcon name="preview" /> Open preview
            </button>
            <button class="usx-btn" type="button" :disabled="busy === item.card" @click="openAnnotate(item.card)">
              <UIcon name="draw" /> Annotate
            </button>
            <button class="usx-btn" type="button" :disabled="busy === item.card" @click="stopPreview(item.card)">
              Stop
            </button>
          </template>
          <button v-else class="usx-btn" type="button" :disabled="!!startingCard || busy === item.card" @click="startPreview(item.card)">
            <UIcon name="play_arrow" />
            {{ startingCard === item.card ? 'Building preview…' : 'Start preview' }}
          </button>
          <small v-if="startingCard === item.card" role="status" class="wf-approvals__path">Building this card’s worktree and waiting for the local server.</small>
          <small v-if="previewFor(item.card)?.warning" class="wf-approvals__path">
            {{ previewFor(item.card)!.warning }}
          </small>
          <span v-if="previewError && previewErrorCard === item.card" class="wf-approvals__flag">
            <UIcon name="error" /> {{ previewError }}
          </span>
        </div>
        <p v-if="canPark(item) && !canApprove(item)" class="wf-approvals__path">
          {{ approvalNextStep(item) }}
        </p>
        <div v-if="canApprove(item) || canPark(item) || actionNote[item.card]" class="wf-approvals__controls">
          <button
            v-if="canApprove(item)"
            class="usx-btn"
            type="button"
            :disabled="actionBusy === item.card"
            @click="requestSettlement(item, 'approve')"
          >
            <UIcon name="task_alt" /> Approve round
          </button>
          <button
            v-if="canReconcile(item)"
            class="usx-btn"
            type="button"
            :disabled="actionBusy === item.card"
            @click="requestSettlement(item, 'reconcile')"
          >
            <UIcon name="sync_alt" /> Reconcile
          </button>
          <button v-if="canPark(item) && !canApprove(item)" class="usx-btn" type="button"
            :disabled="openingBoard" @click="launchBoard(item.board)">
            <UIcon name="open_in_new" aria-hidden="true" /> Continue in Safari
          </button>
          <button
            v-if="canPark(item)"
            class="usx-btn"
            type="button"
            :disabled="actionBusy === item.card"
            @click="requestSettlement(item, 'park')"
          >
            Park
          </button>
          <button v-if="!previewFor(item.card)" class="usx-btn" type="button" :disabled="busy === item.card" @click="openAnnotate(item.card)">
            <UIcon name="draw" /> Add note
          </button>
          <small v-if="actionNote[item.card]" role="status" class="wf-approvals__path">{{ actionNote[item.card] }}</small>
        </div>
      </li>
    </ul>
    <dialog ref="previewDialog" class="wf-approvals__dialog wf-approvals__preview" aria-label="Worktree preview" @close="previewCard = ''">
      <div v-if="previewCard && previewFor(previewCard)" class="wf-approvals__dialog-body wf-approvals__preview-body">
        <header class="wf-approvals__head wf-approvals__preview-head">
          <strong>{{ previewTitle }}</strong>
          <button class="usx-btn" type="button" @click="previewDialog?.close()">Close preview</button>
        </header>
        <p class="wf-approvals__path">Isolated preview from the card’s worktree.</p>
        <iframe ref="previewFrame" :src="previewFor(previewCard)!.url!" @load="syncPreviewTheme" title="Card worktree preview" sandbox="allow-scripts allow-same-origin allow-forms"></iframe>
      </div>
    </dialog>
    <dialog ref="settlementDialog" class="wf-approvals__dialog" aria-label="Review decision">
      <form v-if="settlement" class="wf-approvals__dialog-body" @submit.prevent="submitSettlement">
        <strong>{{ settlement.intent === 'park' ? 'Park' : settlement.intent === 'approve' ? 'Approve' : 'Reconcile' }} {{ settlement.item.card }}</strong>
        <label v-if="settlement.intent === 'park'" class="wf-approvals__field">
          <span>Reason for parking</span>
          <textarea v-model.trim="settlementReason" required minlength="8" rows="3" />
        </label>
        <p v-else>{{ settlement.item.applied }} of {{ settlement.item.commits }} commits are on {{ settlement.item.main_ref || 'main' }}. The branch is kept.</p>
        <div class="wf-approvals__controls">
          <button class="usx-btn" type="submit" :disabled="!!actionBusy || (settlement.intent === 'park' && settlementReason.length < 8)">Confirm</button>
          <button class="usx-btn" type="button" @click="settlementDialog?.close()">Cancel</button>
        </div>
      </form>
    </dialog>
    <dialog ref="dialogRef" class="wf-approvals__dialog" aria-label="Annotate card">
      <form method="dialog" class="wf-approvals__dialog-body" @submit.prevent>
        <header class="wf-approvals__head">
          <strong>Annotate {{ annotating }}</strong>
          <span class="wf-approvals__column">{{ note ? 'note ready' : captureUrl ? 'Draw on the preview or leave a note' : 'Leave a note' }}</span>
        </header>
        <p v-if="busy === annotating" role="status">Capturing preview…</p>
        <p v-if="captureError" class="wf-approvals__flag" role="alert">{{ captureError }} You can still send a note.</p>
        <div v-if="captureUrl" class="wf-approvals__stage">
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
        <p v-if="sendResult" class="wf-approvals__path" role="status">{{ sendResult }}</p>
        <details v-if="savedNotes.length" open>
          <summary>Saved notes</summary>
          <ul>
            <li v-for="saved in savedNotes" :key="saved.id">
              <p>{{ saved.note }}</p>
              <span v-if="saved.delivery?.ok">Delivered to Cline</span>
              <span v-else-if="saved.delivery?.attempted">Delivery uncertain. Check the Cline session.</span>
              <template v-else>
                <span>Saved locally. Resume this card in Cline, then retry.</span>
                <button type="button" class="usx-btn" :disabled="sending" @click="retryNote(saved.id)">Retry delivery</button>
              </template>
            </li>
          </ul>
        </details>
        <footer class="wf-approvals__controls">
          <button class="usx-btn" type="button" :disabled="sending || busy === annotating || !note.trim()" @click="sendAnnotation">
            {{ sending ? 'Sending…' : 'Send to Cline' }}
          </button>
          <button class="usx-btn" type="button" @click="closeAnnotate">Close</button>
        </footer>
      </form>
    </dialog>
  </section>
</template>

<script setup lang="ts">
import { openKanbanInSafari } from '../kanban';
import { computed, onMounted, onUnmounted, ref } from 'vue';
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
  head?: string;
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

const openingBoard = ref(false);
const boardMessage = ref('');
const items = ref<ApprovalItem[]>([]);
const previews = ref<Record<string, PreviewState>>({});
const previewCard = ref('');
const previewDialog = ref<HTMLDialogElement | null>(null);

const previewFrame = ref<HTMLIFrameElement | null>(null);

function syncPreviewTheme() {
  const frame = previewFrame.value;
  if (!frame?.contentWindow) return;
  const mode = document.documentElement.dataset.theme;
  const theme = mode === 'light' || mode === 'dark'
    ? mode
    : window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  frame.contentWindow.postMessage({ type: 'ucore:preview-theme', theme }, new URL(frame.src).origin);
}

let themeObserver: MutationObserver | undefined;
onMounted(() => {
  themeObserver = new MutationObserver(syncPreviewTheme);
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
});
onUnmounted(() => themeObserver?.disconnect());

const previewTitle = computed(() => items.value.find(item => item.card === previewCard.value)?.title || previewCard.value);

function showPreview(card: string) {
  const preview = previewFor(card);
  if (!preview?.url) return;
  const destination = new URL(preview.url, window.location.origin);
  if (destination.protocol !== 'http:' || !['127.0.0.1', 'localhost', '[::1]'].includes(destination.hostname)
      || destination.origin === window.location.origin) {
    previewErrorCard.value = card;
    previewError.value = 'The preview must run on a separate local origin.';
    return;
  }
  previewCard.value = card;
  previewDialog.value?.showModal?.();
}
const loading = ref(true);
const error = ref('');
const busy = ref('');
const startingCard = ref('');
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
  if (startingCard.value) return;
  startingCard.value = card;
  previewError.value = '';
  previewErrorCard.value = '';
  try {
    const response = await fetch(`/api/approvals/${card}/preview`, {
      method: 'POST',
      headers: { 'x-ucore-confirm': 'yes' },
      signal: AbortSignal.timeout(310000),
    });
    if (!response.ok) throw new Error(await responseError(response, 'Preview failed'));
    const payload = await response.json();
    if (payload.status !== 'running' || !payload.url) throw new Error('Preview returned without a running server');
    previews.value = { ...previews.value, [card]: payload };
    showPreview(card);
  } catch (cause) {
    previewErrorCard.value = card;
    previewError.value = cause instanceof Error ? cause.message : 'Preview failed';
  } finally {
    startingCard.value = '';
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
    if (!response.ok) throw new Error(await responseError(response, 'Stop failed'));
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
  if (state === 'not_started') return 'no commits to review';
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
type SavedNote = { id: string; note: string; delivery?: { ok: boolean; attempted: boolean } };
const savedNotes = ref<SavedNote[]>([]);

async function loadSavedNotes(card: string) {
  try {
    const response = await fetch(`/api/approvals/${card}/annotations`, { signal: AbortSignal.timeout(8000) });
    if (!response.ok) return;
    const data = await response.json();
    if (annotating.value === card) savedNotes.value = Array.isArray(data.items) ? data.items : [];
  } catch {
    // The current note remains editable when the archive cannot be read.
  }
}

async function retryNote(id: string) {
  const card = annotating.value;
  if (!card || sending.value) return;
  sending.value = true;
  try {
    const response = await fetch(`/api/approvals/${card}/annotations/${id}/retry`, {
      method: 'POST', headers: { 'x-ucore-confirm': 'yes' }, signal: AbortSignal.timeout(30000),
    });
    if (!response.ok) throw new Error(await responseError(response, 'Retry failed'));
    const payload = await response.json();
    sendResult.value = payload.delivery?.ok
      ? `Delivered to Cline (${id}).`
      : `Still saved locally. ${payload.delivery?.reason || 'Resume the Cline card and retry.'}`;
    await loadSavedNotes(card);
  } catch (cause) {
    sendResult.value = cause instanceof Error ? cause.message : 'Retry failed';
  } finally {
    sending.value = false;
  }
}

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
  savedNotes.value = [];
  void loadSavedNotes(card);
  captureError.value = '';
  sendResult.value = '';
  note.value = '';
  shapes.value = [];
  captureUrl.value = '';
  dialogRef.value?.showModal?.();
  if (!previewFor(card)) return;
  busy.value = card;
  try {
    const response = await fetch(`/api/approvals/${card}/capture`, {
      method: 'POST',
      headers: { 'x-ucore-confirm': 'yes' },
    });
    if (!response.ok) throw new Error(await responseError(response, 'Capture failed'));
    captureUrl.value = `/api/approvals/${card}/capture?ts=${Date.now()}`;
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
  if (!annotating.value) return;
  sending.value = true;
  try {
    let image = '';
    if (img?.complete && img.naturalWidth && canvas) {
      const composed = document.createElement('canvas');
      composed.width = canvas.width;
      composed.height = canvas.height;
      const ctx = composed.getContext('2d');
      if (!ctx) throw new Error('Canvas unavailable');
      ctx.drawImage(img, 0, 0, composed.width, composed.height);
      ctx.drawImage(canvas, 0, 0);
      image = composed.toDataURL('image/png');
    }
    const surface = previewFor(annotating.value)?.url ?? '';
    const response = await fetch(`/api/approvals/${annotating.value}/annotate`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'x-ucore-confirm': 'yes' },
      body: JSON.stringify({ note: note.value, shapes: shapes.value, image, surface }),
    });
    if (!response.ok) throw new Error(await responseError(response, 'Send failed'));
    const payload = await response.json();
    sendResult.value = payload.delivery?.ok
      ? `Delivered to Cline (${payload.id}).`
      : `Saved locally (${payload.id}): ${payload.delivery?.reason ?? 'no live session'}`;
    note.value = '';
    await loadSavedNotes(annotating.value);
  } catch (cause) {
    sendResult.value = cause instanceof Error ? cause.message : 'Send failed';
  } finally {
    sending.value = false;
  }
}

const actionBusy = ref('');
const actionNote = ref<Record<string, string>>({});

async function launchBoard(board: string) {
  openingBoard.value = true;
  boardMessage.value = 'Opening Kanban in Safari…';
  try {
    boardMessage.value = (await openKanbanInSafari(board)).message;
  } catch (error) {
    boardMessage.value = error instanceof Error ? error.message : 'Could not open Kanban in Safari.';
  } finally {
    openingBoard.value = false;
  }
}

function approvalNextStep(item: ApprovalItem): string {
  const base = item.main_ref || 'main';
  if (item.state === 'no_worktree') return 'Open the board to check the card’s worktree and continue the round.';
  if (!item.commits) return 'No commits to approve yet. Continue the round in Cline and commit the completed work.';
  if (item.state !== 'landed') return `Land the pending commits on ${base}, then refresh Approvals.`;
  return 'Move the card to Review in Cline Kanban, then refresh Approvals.';
}

function canApprove(item: ApprovalItem): boolean {
  return item.state === 'landed' && item.column === 'review';
}

function canReconcile(item: ApprovalItem): boolean {
  return canApprove(item) && item.flags.some((flag) => flag.code === 'landed_while_in_review');
}

function canPark(item: ApprovalItem): boolean {
  return item.column === 'review' || item.column === 'in_progress';
}

type Intent = 'approve' | 'reconcile' | 'park';
const settlementDialog = ref<HTMLDialogElement | null>(null);
const settlement = ref<{ item: ApprovalItem; intent: Intent } | null>(null);
const settlementReason = ref('');

function requestSettlement(item: ApprovalItem, intent: Intent) {
  settlement.value = { item, intent };
  settlementReason.value = '';
  settlementDialog.value?.showModal?.();
}

async function responseError(response: Response, fallback: string) {
  const text = await response.text();
  try { return JSON.parse(text).error || `${fallback} (${response.status})`; }
  catch { return text.trim().slice(0, 400) || `${fallback} (${response.status})`; }
}

async function submitSettlement() {
  if (!settlement.value || actionBusy.value) return;
  const { item, intent } = settlement.value;
  const reason = settlementReason.value;
  if (intent === 'park' && reason.length < 8) return;
  const card = item.card;
  settlementDialog.value?.close?.();
  actionBusy.value = card;
  try {
    const response = await fetch(`/api/approvals/${card}/round`, {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'x-ucore-confirm': 'yes' },
      body: JSON.stringify({ intent, reason }),
    });
    if (!response.ok) throw new Error(await responseError(response, 'Settle failed'));
    const payload = await response.json();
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
.wf-approvals__header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: var(--usx-spacing-sm) var(--usx-spacing-md);
  padding-block: var(--usx-spacing-sm);
}
.wf-approvals__intro { flex: 1 1 min(100%, 28rem); min-width: 0; }
.wf-approvals__header h2 {
  margin: 0 0 var(--usx-spacing-xs);
  font-size: var(--usx-font-size-xl);
}
.wf-approvals__header p {
  margin: 0;
  max-width: var(--usx-prose-width);
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}
.wf-approvals__actions { display: flex; gap: var(--usx-spacing-xs); flex-wrap: wrap; }
.wf-approvals__actions .usx-btn,
.wf-approvals__controls .usx-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  margin: 0;
  font-size: var(--usx-font-size-sm);
  text-decoration: none;
}
.wf-approvals__state { margin-top: var(--usx-spacing-lg); color: var(--usx-color-on-surface-muted); }
.wf-approvals__state--error { color: var(--usx-color-danger, var(--usx-color-on-surface)); }
.wf-approvals__list {
  list-style: none;
  margin: var(--usx-spacing-sm) 0 0;
  padding: 0;
  display: grid;
  gap: var(--usx-spacing-md);
}
.wf-approvals__row {
  list-style: none;
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  padding: var(--usx-spacing-md);
  min-width: 0;
  overflow-wrap: anywhere;
}
.wf-approvals__head { display: flex; align-items: center; gap: var(--usx-spacing-sm); flex-wrap: wrap; }
.wf-approvals__id { font-size: var(--usx-font-size-xs); color: var(--usx-color-on-surface-muted); }
.wf-approvals__identity {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  align-items: start;
  flex: 0 0 100%;
  min-width: 0;
  gap: var(--usx-spacing-sm);
}
.wf-approvals__identity .wf-approvals__id {
  box-sizing: border-box;
  display: inline-grid;
  place-items: center;
  min-block-size: calc(var(--usx-font-size-base) * var(--usx-line-height-normal));
  padding-block: 0;
}
.wf-approvals__title {
  min-width: 0;
  font-size: var(--usx-font-size-base);
  line-height: var(--usx-line-height-normal);
  white-space: normal;
  overflow-wrap: anywhere;
}
.wf-approvals__head .wf-approvals__status,
.wf-approvals__column {
  font-size: 0.625rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
}
.wf-approvals__column {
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
.wf-approvals__preview-body { width: 100%; min-width: 0; }
.wf-approvals__preview-head { justify-content: space-between; }
.wf-approvals__preview-head strong { flex: 1 1 16rem; min-width: 0; overflow-wrap: anywhere; }
.wf-approvals__preview-head button { margin: 0; margin-inline-start: auto; }
.wf-approvals__row code {
  background: var(--usx-color-surface-variant);
  color: var(--usx-color-on-surface-muted);
}
.wf-approvals__preview iframe { display: block; width: 100%; height: 66vh; border: 0; margin-top: var(--usx-spacing-sm); }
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

