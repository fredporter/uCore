<template>
  <section class="snackbar-inbox" aria-label="Inbox">
    <header>
      <div>
        <h2>Inbox</h2>
        <p>Drop a document to stage it for review. Nothing is attached to a Binder until you choose one.</p>
      </div>
      <button class="usx-btn" type="button" :disabled="busy" @click="load">
        <UIcon name="refresh" aria-hidden="true" /> Refresh
      </button>
    </header>

    <div
      class="inbox-dropzone"
      :class="{ 'inbox-dropzone--active': dragging }"
      role="region"
      aria-label="Drop files here or use the file picker"
      tabindex="0"
      @dragenter.prevent="dragging = true"
      @dragover.prevent="dragging = true"
      @dragleave.prevent="dragging = false"
      @drop.prevent="onDrop"
    >
      <p>Drop files here</p>
      <label class="usx-btn" for="inbox-file-input">
        <UIcon name="upload_file" aria-hidden="true" /> Choose files
      </label>
      <input id="inbox-file-input" type="file" multiple hidden @change="onPick" />
    </div>

    <p v-if="outage" role="alert" class="inbox-state inbox-state--error">
      Inbox backend unavailable — files cannot be staged right now. Your existing items are unchanged.
    </p>
    <p v-else-if="busy && !items.length" role="status">Loading inbox…</p>
    <p v-else-if="!items.length" role="status">No files in your Inbox yet.</p>

    <ul v-else class="inbox-list">
      <li v-for="item in items" :key="item.item_id" class="inbox-item">
        <div class="inbox-item__main">
          <strong>{{ item.file_name }}</strong>
          <span class="inbox-item__state">{{ stateLabel(item) }}</span>
          <small v-if="item.error">{{ item.error }}</small>
          <small v-else-if="item.binder_id">Attached to {{ binderLabel(item.binder_id) }}</small>
          <small v-else-if="item.run_id">Run {{ item.run_id }}</small>
        </div>
        <div class="inbox-item__actions">
          <button v-if="canPreview(item)" class="usx-btn" type="button" :disabled="!!busyItem" @click="preview(item)">
            <UIcon name="visibility" aria-hidden="true" /> Preview
          </button>
          <button v-if="canRetry(item)" class="usx-btn" type="button" :disabled="!!busyItem" @click="retry(item)">
            <UIcon name="refresh" aria-hidden="true" /> Retry
          </button>
          <RouterLink v-if="item.run_id" class="usx-btn" :to="{ path: '/workflow', query: { tab: 'queue' } }">
            <UIcon name="pending_actions" aria-hidden="true" /> Queue receipt
          </RouterLink>
          <template v-if="canAttach(item)">
            <label class="inbox-binder-pick">
              Binder
              <select v-model="binderChoice[item.item_id]" :aria-label="`Binder for ${item.file_name}`">
                <option value="" disabled>Choose a Binder</option>
                <option v-for="binder in binders" :key="binder.id" :value="binder.id">{{ binder.title || binder.id }}</option>
              </select>
            </label>
            <button class="usx-btn usx-btn--primary" type="button" :disabled="!!busyItem || !binderChoice[item.item_id]" @click="attach(item)">
              <UIcon name="attach_file" aria-hidden="true" /> Attach
            </button>
          </template>
        </div>
        <pre v-if="openPreviewId === item.item_id && previewText" class="inbox-preview">{{ previewText }}</pre>
      </li>
    </ul>

    <ul v-if="results.length" class="inbox-results" aria-label="Upload results">
      <li v-for="(result, index) in results" :key="index">
        <strong>{{ result.file_name }}</strong>
        <span v-if="result.status === 'staged'">staged</span>
        <span v-else>rejected — {{ result.error }}</span>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { RouterLink } from "vue-router";
import UIcon from "../../../skills/atoms/UIcon.vue";
import { SNACKBAR_BASE } from "../../../api/base";
import { useWorkflowStore } from "../../../stores/workflow";

interface InboxItem {
  item_id: string;
  file_name: string;
  status: string;
  sha256?: string;
  size_bytes?: number;
  preview_ref?: string | null;
  run_id?: string | null;
  binder_id?: string | null;
  error?: string | null;
  preview?: string | null;
}

interface UploadResult { file_name: string; status: string; error?: string }

const API = SNACKBAR_BASE;
const wf = useWorkflowStore();
const items = ref<InboxItem[]>([]);
const results = ref<UploadResult[]>([]);
const binders = ref<Array<{ id: string; title?: string }>>([]);
const busy = ref(false);
const busyItem = ref<string | null>(null);
const outage = ref(false);
const dragging = ref(false);
const openPreviewId = ref<string | null>(null);
const previewText = ref("");
const binderChoice = reactive<Record<string, string>>({});

function binderLabel(id: string) { return binders.value.find(b => b.id === id)?.title || id; }
function stateLabel(item: InboxItem) {
  if (item.binder_id) return "attached";
  switch (item.status) {
    case "preview_ready": return "ready for review";
    case "validated": return "validated";
    case "needs_attention": return "needs attention";
    case "failed": return "failed";
    default: return "staged";
  }
}
function canPreview(item: InboxItem) { return !item.binder_id && ["staged", "validated", "preview_ready"].includes(item.status); }
function canRetry(item: InboxItem) { return !item.binder_id && ["needs_attention", "failed"].includes(item.status); }
function canAttach(item: InboxItem) { return !item.binder_id && item.status === "preview_ready"; }

async function fetchJson(path: string, init?: RequestInit) {
  const response = await fetch(`${API}${path}`, { signal: AbortSignal.timeout(15000), ...init });
  outage.value = false;
  return response;
}

async function load() {
  busy.value = true;
  try {
    const [itemsRes, bindersRes] = await Promise.all([
      fetchJson("/api/inbox/items"),
      fetchJson("/api/binder/list"),
    ]);
    if (!itemsRes.ok) throw new Error(`HTTP ${itemsRes.status}`);
    const itemData = await itemsRes.json();
    items.value = Array.isArray(itemData.items) ? itemData.items : [];
    if (bindersRes.ok) {
      const binderData = await bindersRes.json();
      binders.value = (binderData.binders || []).map((b: any) => ({ id: b.id || b.name, title: b.title }));
    }
  } catch {
    outage.value = true;
  } finally { busy.value = false; }
}

async function upload(files: FileList | File[]) {
  if (!files.length) return;
  busy.value = true;
  results.value = [];
  try {
    const form = new FormData();
    for (const file of Array.from(files)) form.append("files", file, file.name);
    const response = await fetchJson("/api/inbox/items", { method: "POST", body: form });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    results.value = Array.isArray(data.results) ? data.results : [];
    await load();
  } catch {
    outage.value = true;
  } finally { busy.value = false; }
}

function onPick(event: Event) {
  const input = event.target as HTMLInputElement;
  if (input.files) void upload(input.files);
  input.value = "";
}

function onDrop(event: DragEvent) {
  dragging.value = false;
  if (event.dataTransfer?.files.length) void upload(event.dataTransfer.files);
}

async function preview(item: InboxItem) {
  busyItem.value = item.item_id;
  try {
    const response = await fetchJson(`/api/inbox/items/${encodeURIComponent(item.item_id)}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    previewText.value = data.preview || "No preview captured yet. Run the recipe from Workflow Automation.";
    openPreviewId.value = item.item_id;
  } catch {
    outage.value = true;
  } finally { busyItem.value = null; }
}

async function retry(item: InboxItem) {
  // Preview generation is recipe-driven; retry simply re-loads the item so the
  // user can run the recipe again from Workflow -> Automation.
  await preview(item);
}

async function attach(item: InboxItem) {
  const binderId = binderChoice[item.item_id];
  if (!binderId) return;
  busyItem.value = item.item_id;
  try {
    const response = await fetchJson(`/api/inbox/items/${encodeURIComponent(item.item_id)}/attach`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ binder_id: binderId }),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      item.error = data.error || `Attach failed (HTTP ${response.status})`;
      return;
    }
    const data = await response.json();
    item.binder_id = data.item?.binder_id || binderId;
    item.error = null;
    await load();
  } catch {
    outage.value = true;
  } finally { busyItem.value = null; }
}

onMounted(load);
defineExpose({ items, upload, load });
</script>

<style scoped>
.snackbar-inbox { display: grid; gap: var(--usx-spacing-md); }
.snackbar-inbox header { display: flex; align-items: start; justify-content: space-between; gap: var(--usx-spacing-md); }
.inbox-dropzone { display: grid; gap: var(--usx-spacing-sm); justify-items: center; padding: var(--usx-spacing-xl); border: 1px dashed var(--usx-color-border); border-radius: var(--usx-radius-md); text-align: center; }
.inbox-dropzone--active { border-color: var(--usx-color-primary); }
.inbox-state--error { color: var(--usx-color-warning); }
.inbox-list, .inbox-results { display: grid; gap: var(--usx-spacing-sm); list-style: none; margin: 0; padding: 0; }
.inbox-item { display: grid; gap: var(--usx-spacing-xs); padding: var(--usx-spacing-sm); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md); }
.inbox-item__main { display: flex; flex-wrap: wrap; gap: var(--usx-spacing-sm); align-items: baseline; }
.inbox-item__main small { color: var(--usx-color-on-surface-muted); }
.inbox-item__actions { display: flex; flex-wrap: wrap; gap: var(--usx-spacing-sm); align-items: center; }
.inbox-preview { max-height: 16rem; overflow: auto; padding: var(--usx-spacing-sm); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md); white-space: pre-wrap; }
.inbox-binder-pick { display: inline-flex; gap: var(--usx-spacing-xs); align-items: center; }
</style>
