<template>
  <details @toggle="openMenu">
    <summary>Customize Popcorn menu</summary>
    <p>Choose which entries appear in the macOS menu bar, and set their names and order.</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="message" role="status">{{ message }}</p>
    <p v-if="loading" role="status">Loading Popcorn menu…</p>
    <form v-if="items.length" @submit.prevent="save">
      <fieldset :disabled="saving">
        <ul class="menu-list">
          <li v-for="(item, index) in items" :key="item.id" class="menu-setting">
            <label><input v-model="item.visible" type="checkbox" /> {{ fields[item.id] }}</label>
            <input v-model="item.label" :placeholder="fields[item.id]" :aria-label="'Label for ' + fields[item.id]" maxlength="48" />
            <button type="button" class="usx-btn" :aria-label="'Move ' + fields[item.id] + ' up'" :disabled="index === 0" @click="move(index, -1)"><UIcon name="arrow_upward" aria-hidden="true" /></button>
            <button type="button" class="usx-btn" :aria-label="'Move ' + fields[item.id] + ' down'" :disabled="index === items.length - 1" @click="move(index, 1)"><UIcon name="arrow_downward" aria-hidden="true" /></button>
          </li>
        </ul>
        <button type="submit" class="usx-btn usx-btn--primary"><UIcon name="save" aria-hidden="true" /> Save menu</button>
        <button type="button" class="usx-btn" @click="reset">Restore defaults</button>
      </fieldset>
    </form>
  </details>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { UCORE_BASE } from '../../../api/base'
import UIcon from '../../../skills/atoms/UIcon.vue'

interface MenuItem { id: string; label: string; visible: boolean }
interface MenuSettings { fields: Record<string, string>; items: MenuItem[] }

const endpoint = UCORE_BASE + '/api/surfaces/popcorn/menu'
const fields = ref<Record<string, string>>({})
const items = ref<MenuItem[]>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const message = ref('')

async function request(saveItems?: MenuItem[]): Promise<MenuSettings> {
  const response = await fetch(endpoint, saveItems ? {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ items: saveItems }),
  } : { cache: 'no-store' })
  if (!response.ok) throw new Error(await response.text())
  return response.json()
}

async function openMenu(event: Event) {
  if (!(event.currentTarget as HTMLDetailsElement).open || items.value.length || loading.value) return
  loading.value = true
  error.value = ''
  try {
    const data = await request()
    fields.value = data.fields
    items.value = data.items
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'Popcorn settings unavailable.'
  } finally {
    loading.value = false
  }
}

function move(index: number, offset: number) {
  const [item] = items.value.splice(index, 1)
  items.value.splice(index + offset, 0, item)
}

function reset() {
  items.value = Object.keys(fields.value).map(id => ({ id, label: '', visible: true }))
}

async function save() {
  saving.value = true
  error.value = ''
  message.value = ''
  try {
    const data = await request(items.value)
    items.value = data.items
    message.value = 'Saved. Popcorn applies changes on its next refresh.'
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : 'Could not save the Popcorn menu.'
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.menu-list { display: grid; gap: var(--usx-spacing-xs); list-style: none; padding: 0; margin: var(--usx-spacing-sm) 0; }
.menu-setting { display: flex; align-items: center; flex-wrap: wrap; gap: var(--usx-spacing-sm); }
.menu-setting input:not([type="checkbox"]) { width: min(100%, 15rem); }
</style>
