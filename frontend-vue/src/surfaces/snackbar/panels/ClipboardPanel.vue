<template>
  <section aria-labelledby="clipboard-heading">
    <h2 id="clipboard-heading">Clipboard</h2>
    <div class="clipboard-controls">
      <button type="button" class="usx-btn" :disabled="busy" @click="refresh()">
        <UIcon name="refresh" /> Refresh
      </button>
      <button type="button" class="usx-btn" :disabled="busy" @click="mutate('/capture', 'POST', 'Clipboard captured.')">
        <UIcon name="content_paste_go" /> Capture current text
      </button>
    </div>
    <p v-if="message" role="status">{{ message }}</p>
    <p v-if="!entry && !busy && loaded">No clipboard items match.</p>
    <div v-if="entry" ref="card" class="clipboard-card" tabindex="0" aria-label="Clipboard history. Use Left and Right arrows to browse."
      @keydown.enter.self.prevent="useNext(entry)" @keydown.left.prevent="step(-1)" @keydown.right.prevent="step(1)"
      @pointerdown="startSwipe" @pointerup="finishSwipe" @pointercancel="swipeStart = null">
      <nav class="clipboard-controls" aria-label="Browse copies">
        <button type="button" class="usx-btn" :disabled="index === 0" @click="step(-1)"><UIcon name="chevron_left" /> Newer</button>
        <span aria-live="polite">{{ index + 1 }} / {{ matching.length }}</span>
        <button type="button" class="usx-btn" :disabled="index >= matching.length - 1" @click="step(1)">Older <UIcon name="chevron_right" /></button>
      </nav>
      <p class="clipboard-preview">{{ entry.content }}</p>
      <div class="clipboard-controls">
        <button type="button" class="usx-btn" :disabled="busy" @click="useNext(entry)">
          <UIcon name="content_copy" /> Use for next paste
        </button>
        <button type="button" class="usx-btn" :disabled="busy" @click="mutate('/' + encodeURIComponent(entry.id) + '/pin', 'POST', entry.pinned ? 'Item unpinned.' : 'Item pinned.', { pinned: !entry.pinned })">
          <UIcon name="push_pin" /> {{ entry.pinned ? 'Unpin' : 'Pin' }}
        </button>
      </div>
    </div>
    <details>
      <summary>Manage history</summary>
      <div class="clipboard-controls">
        <label>Find in loaded history <input v-model="query" type="search" /></label>
        <label><input v-model="pinnedOnly" type="checkbox" /> Pinned only</label>
      </div>
      <ol class="clipboard-history">
        <li v-for="item in matching" :key="item.id">
          <button type="button" class="usx-btn item-preview" @click="selectedId = item.id">{{ item.content.slice(0, 100) }}</button>
          <button type="button" class="usx-btn" :disabled="busy" aria-label="Remove clipboard item" @click="mutate('/' + encodeURIComponent(item.id), 'DELETE', 'Item removed.')"><UIcon name="delete" /></button>
        </li>
      </ol>
      <button v-if="!confirmClear" type="button" class="usx-btn" :disabled="busy || !items.some(item => !item.pinned)" @click="confirmClear = true">Clear unpinned history</button>
      <div v-else class="clipboard-controls">
        <button type="button" class="usx-btn" :disabled="busy" @click="clearHistory">Confirm clear</button>
        <button type="button" class="usx-btn" @click="confirmClear = false">Cancel</button>
      </div>
    </details>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import UIcon from '../../../skills/atoms/UIcon.vue'
import { SNACKBAR_BASE } from '../../../api/base'

interface ClipboardItem {
  id: string
  content: string
  pinned: boolean
}

const props = defineProps<{ quick?: boolean }>()
const card = ref<HTMLElement | null>(null)
const endpoint = SNACKBAR_BASE + '/api/snacks/clipboard'
const items = ref<ClipboardItem[]>([])
const selectedId = ref('')
const query = ref('')
const pinnedOnly = ref(false)
const busy = ref(false)
const loaded = ref(false)
const message = ref('')
const confirmClear = ref(false)
let swipeStart: { x: number; y: number } | null = null

const matching = computed(() => {
  const term = query.value.trim().toLowerCase()
  return items.value.filter(item => (!pinnedOnly.value || item.pinned) && item.content.toLowerCase().includes(term))
})
const index = computed(() => Math.max(0, matching.value.findIndex(item => item.id === selectedId.value)))
const entry = computed<ClipboardItem | undefined>(() => matching.value[index.value])

function step(direction: number) {
  const target = matching.value[index.value + direction]
  if (target) selectedId.value = target.id
}

function startSwipe(event: PointerEvent) {
  if (event.pointerType !== 'touch' || (event.target as Element).closest('button')) return
  swipeStart = { x: event.clientX, y: event.clientY }
}

function finishSwipe(event: PointerEvent) {
  if (!swipeStart) return
  const distance = event.clientX - swipeStart.x
  if (Math.abs(distance) >= 45 && Math.abs(distance) > Math.abs(event.clientY - swipeStart.y)) {
    step(distance < 0 ? 1 : -1)
  }
  swipeStart = null
}

async function readHistory() {
  const response = await fetch(endpoint + '?limit=100', { cache: 'no-store' })
  if (!response.ok) throw new Error('Clipboard history is unavailable.')
  const data: { items?: ClipboardItem[] } = await response.json()
  items.value = (data.items ?? []).filter(item => typeof item.content === 'string')
  loaded.value = true
}

async function refresh() {
  if (busy.value) return
  busy.value = true
  try {
    await readHistory()
    message.value = ''
  } catch {
    message.value = 'Clipboard history is unavailable.'
  } finally {
    busy.value = false
  }
}

async function mutate(path: string, method: string, success: string, body?: object) {
  if (busy.value) return
  busy.value = true
  try {
    const response = await fetch(endpoint + path, {
      method,
      ...(body && { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
    })
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}))
      throw new Error(typeof payload.error === 'string' ? payload.error : 'Clipboard action failed.')
    }
    message.value = success
    if (path.endsWith('/paste')) return
    await readHistory().catch(() => { message.value = success + ' Refresh to update the history.' })
  } catch (error) {
    message.value = error instanceof Error ? error.message : 'Clipboard action failed.'
  } finally {
    busy.value = false
  }
}

function useNext(item: ClipboardItem) {
  void mutate('/' + encodeURIComponent(item.id) + '/paste', 'POST', 'Ready for your next paste.')
}

function clearHistory() {
  confirmClear.value = false
  void mutate('/clear', 'POST', 'Unpinned history cleared.', { include_pinned: false })
}

onMounted(async () => {
  window.addEventListener('focus', refresh)
  await refresh()
  if (props.quick) {
    await nextTick()
    card.value?.focus()
  }
})
onUnmounted(() => window.removeEventListener('focus', refresh))
</script>

<style scoped>
.clipboard-controls { display: flex; align-items: center; flex-wrap: wrap; gap: var(--usx-spacing-sm); margin-block: var(--usx-spacing-sm); }
.clipboard-card { touch-action: pan-y; border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md); padding: var(--usx-spacing-sm); margin-block: var(--usx-spacing-sm); }
.clipboard-preview { max-height: 12rem; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; }
.clipboard-history { padding-inline-start: var(--usx-spacing-md); max-height: 20rem; overflow: auto; }
.clipboard-history li { display: flex; align-items: center; gap: var(--usx-spacing-sm); margin-block: var(--usx-spacing-xs); }
.item-preview { min-width: 0; overflow-wrap: anywhere; text-align: start; }
</style>
