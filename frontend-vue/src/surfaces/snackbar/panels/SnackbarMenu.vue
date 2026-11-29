<template>
  <nav aria-label="Snackbar menu">
    <ul class="menu-list">
      <li v-for="item in visibleItems" :key="item.id">
        <RouterLink :to="item.to" class="usx-btn menu-link">
          <UIcon :name="item.icon" /> {{ labels[item.id] || item.label }}
        </RouterLink>
      </li>
    </ul>
  </nav>
  <details>
    <summary>Customize menu</summary>
    <ul class="menu-list">
      <li v-for="(item, index) in orderedItems" :key="item.id" class="menu-setting">
        <label><input type="checkbox" :checked="!hidden.includes(item.id)" @change="toggle(item.id)" /> {{ item.label }}</label>
        <input :value="labels[item.id] || ''" :placeholder="item.label" :aria-label="'Label for ' + item.label" maxlength="48" @change="rename(item.id, $event)" />
        <button type="button" class="usx-btn" :aria-label="'Move ' + item.label + ' up'" :disabled="index === 0" @click="move(index, -1)"><UIcon name="arrow_upward" /></button>
        <button type="button" class="usx-btn" :aria-label="'Move ' + item.label + ' down'" :disabled="index === orderedItems.length - 1" @click="move(index, 1)"><UIcon name="arrow_downward" /></button>
      </li>
    </ul>
    <button type="button" class="usx-btn" @click="reset">Reset menu</button>
    <p v-if="storageError" role="status">Menu changes could not be saved in this browser.</p>
  </details>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import UIcon from '../../../skills/atoms/UIcon.vue'

const items = [
  { id: 'dashboard', label: 'Open uCore', icon: 'home', to: '/' },
  { id: 'services', label: 'Services health', icon: 'monitor_heart', to: '/server?tab=services' },
  { id: 'snacks', label: 'SnackMachine', icon: 'restaurant_menu', to: '/snackbar?tab=snacks' },
  { id: 'clipboard', label: 'Clipboard', icon: 'content_paste', to: '/snackbar?tab=clipboard' },
  { id: 'feeds', label: 'Feeds', icon: 'rss_feed', to: '/snackbar?tab=feeds' },
  { id: 'routines', label: 'Routines', icon: 'auto_mode', to: '/snackbar?tab=automation' },
  { id: 'workflow', label: 'Workflow', icon: 'schedule', to: '/workflow' },
  { id: 'vault', label: 'Vault records', icon: 'folder', to: '/vault' },
  { id: 'install', label: 'Install on macOS', icon: 'install_desktop', to: '/snackbar?tab=install' },
]
const storageKey = 'ucore.snackbar.menu.v1'
const order = ref(items.map(item => item.id))
const hidden = ref<string[]>([])
const labels = ref<Record<string, string>>({})
const storageError = ref(false)

try {
  const saved = JSON.parse(localStorage.getItem(storageKey) ?? '{}')
  if (Array.isArray(saved?.order)) {
    order.value = [...new Set<string>([...saved.order.filter((id: unknown) => order.value.some(known => known === id)), ...order.value])]
  }
  if (Array.isArray(saved?.hidden)) hidden.value = order.value.filter(id => saved.hidden.includes(id))
  for (const id of order.value) {
    const label = saved?.labels?.[id]
    if (typeof label === 'string') labels.value[id] = label.trim().slice(0, 48)
  }
} catch {
  // An unreadable preference falls back to the default menu.
}

watch([order, hidden, labels], () => {
  try {
    localStorage.setItem(storageKey, JSON.stringify({ order: order.value, hidden: hidden.value, labels: labels.value }))
    storageError.value = false
  } catch {
    storageError.value = true
  }
}, { deep: true })

const orderedItems = computed(() => order.value.flatMap(id => items.filter(item => item.id === id)))
const visibleItems = computed(() => orderedItems.value.filter(item => !hidden.value.includes(item.id)))

function toggle(id: string) {
  hidden.value = hidden.value.includes(id) ? hidden.value.filter(value => value !== id) : [...hidden.value, id]
}

function rename(id: string, event: Event) {
  labels.value[id] = (event.target as HTMLInputElement).value.trim().slice(0, 48)
}

function move(index: number, offset: number) {
  const next = [...order.value]
  const [id] = next.splice(index, 1)
  next.splice(index + offset, 0, id)
  order.value = next
}

function reset() {
  order.value = items.map(item => item.id)
  hidden.value = []
  labels.value = {}
}
</script>

<style scoped>
.menu-list { display: grid; gap: var(--usx-spacing-xs); list-style: none; padding: 0; margin: var(--usx-spacing-sm) 0; }
.menu-list li { padding: 0; }
.menu-link, .menu-setting { display: flex; align-items: center; gap: var(--usx-spacing-sm); }
.menu-link { justify-content: flex-start; }
.menu-setting { flex-wrap: wrap; margin-block: var(--usx-spacing-xs); }
.menu-setting input:not([type="checkbox"]) { width: min(100%, 15rem); }
</style>
