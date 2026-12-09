<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import UBadge from '../../skills/atoms/UBadge.vue'
import UIcon from '../../skills/atoms/UIcon.vue'
import type { CardMatrixRecipe } from '../recipes'
import './cardMatrix.css'

const props = defineProps<{
  recipe: CardMatrixRecipe
}>()

const router = useRouter()
const storageKey = `ucore:card-matrix:${props.recipe.id}`

function readPreferences() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) ?? '{}')
    return {
      view: saved?.view === 'list' ? 'list' as const : 'cards' as const,
      pins: Array.isArray(saved?.pins)
        ? saved.pins.filter((id: unknown): id is string => typeof id === 'string')
        : [],
    }
  } catch {
    return { view: 'cards' as const, pins: [] }
  }
}

const preferences = readPreferences()
const view = ref<'cards' | 'list'>(preferences.view)
const pins = ref<string[]>(preferences.pins)
const orderedCards = computed(() => {
  const rank = new Map(pins.value.map((id, index) => [id, index]))
  return [...props.recipe.cards].sort((a, b) =>
    (rank.get(a.id) ?? pins.value.length) - (rank.get(b.id) ?? pins.value.length)
    || a.title.localeCompare(b.title, undefined, { sensitivity: 'base' }),
  )
})

function togglePin(id: string) {
  pins.value = pins.value.includes(id) ? pins.value.filter(pin => pin !== id) : [...pins.value, id]
}

watch([view, pins], () => {
  try {
    localStorage.setItem(storageKey, JSON.stringify({ view: view.value, pins: pins.value }))
  } catch {
    // Keep the current view and pins usable when browser storage is unavailable.
  }
})
</script>

<template>
  <div class="card-matrix-container">
    <div class="recipe-header">
      <div class="header-left">
        <UIcon class="header-icon" name="dashboard" size="1.75rem" aria-hidden="true" />
        <div>
          <h2 class="recipe-title">{{ recipe.title }}</h2>
          <p class="recipe-desc">{{ recipe.description }}</p>
        </div>
      </div>
    </div>

    <div class="matrix-views" role="group" aria-label="Installed Surfaces view">
      <button type="button" class="usx-btn" :class="{ 'usx-btn--primary': view === 'cards' }"
        :aria-pressed="view === 'cards'" @click="view = 'cards'">
        <UIcon name="grid_view" aria-hidden="true" /> Cards
      </button>
      <button type="button" class="usx-btn" :class="{ 'usx-btn--primary': view === 'list' }"
        :aria-pressed="view === 'list'" @click="view = 'list'">
        <UIcon name="view_list" aria-hidden="true" /> List
      </button>
    </div>

    <div class="matrix-grid" :class="{ 'matrix-grid--list': view === 'list' }">
      <div
        v-for="card in orderedCards"
        :key="card.id"
        class="matrix-card"
      >
        <div class="card-top-row">
          <div class="icon-avatar">
            <UIcon :name="card.icon" size="1.375rem" aria-hidden="true" />
          </div>
          <div class="card-meta">
            <span v-if="card.tag" class="card-tag">{{ card.tag }}</span>
            <button type="button" class="usx-btn card-pin"
              :aria-label="`Pin ${card.title}`" :aria-pressed="pins.includes(card.id)"
              :title="pins.includes(card.id) ? 'Unpin' : 'Pin'" @click="togglePin(card.id)">
              <UIcon name="push_pin" aria-hidden="true" />
            </button>
          </div>
        </div>

        <div class="card-copy">
          <h3 class="card-title">{{ card.title }}</h3>
          <p class="card-description">{{ card.description }}</p>
        </div>

        <div class="card-footer">
          <UBadge v-if="card.metric" pill size="sm" :type="card.metric === 'Running' ? 'success' : 'neutral'">
            {{ card.metric }}
          </UBadge>
          <div class="card-actions" v-if="card.actions?.length">
            <template v-for="action in card.actions" :key="action.label">
              <a
                v-if="action.to && /^https?:\/\//i.test(action.to)"
                class="usx-btn m3-button"
                :class="{ 'm3-button-primary': action.primary }"
                :href="action.to"
                target="_blank"
                rel="noopener"
              >
                {{ action.label }}
              </a>
              <button
                v-else
                type="button"
                class="usx-btn m3-button"
                :class="{ 'm3-button-primary': action.primary }"
                :disabled="!action.to"
                :title="action.to ? action.label : 'Preview only'"
                @click="action.to && router.push(action.to)"
              >
                {{ action.label }}
              </button>
            </template>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.card-matrix-container {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-md);
  width: 100%;
}

.recipe-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.75rem;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.header-icon {
  font-size: 28px;
  color: var(--usx-color-primary, #a8c7fa);
}

.recipe-title {
  margin: 0;
  font-size: var(--usx-font-size-xl);
  font-weight: 600;
  color: var(--usx-color-on-surface, #e2e2e6);
}

.recipe-desc {
  margin: 0.25rem 0 0;
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-variant, #8e9199);
}

.matrix-views {
  display: flex;
  gap: var(--usx-spacing-xs);
}

.matrix-views > .usx-btn { flex: 1; margin: 0; }

.matrix-grid--list { grid-template-columns: minmax(0, 1fr); }

.matrix-grid--list .matrix-card {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
}

.matrix-grid--list .card-top-row { grid-column: 1 / -1; margin: 0; }
.matrix-grid--list .card-description { margin: 0; }
.matrix-grid--list .card-footer { flex-wrap: wrap; align-content: center; padding: 0; }
.card-copy { min-width: 0; flex: 1; overflow-wrap: anywhere; }

.card-meta {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
}

.card-pin.usx-btn { margin: 0; padding: var(--usx-spacing-xs); }
.card-pin[aria-pressed="true"] { color: var(--usx-color-primary); }

.card-top-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.75rem;
}

.icon-avatar {
  width: 40px;
  height: 40px;
  border-radius: 8px;
  background: rgba(168, 199, 250, 0.12);
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--usx-color-primary, #a8c7fa);
}

.card-tag {
  font-size: var(--usx-font-size-xs);
  padding: 0.2rem 0.5rem;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.06);
  color: var(--usx-color-on-surface-variant, #c4c6d0);
  font-weight: 500;
}

.card-title {
  margin: 0 0 0.5rem;
  font-size: var(--usx-font-size-base);
  font-weight: 600;
  color: var(--usx-color-on-surface, #e2e2e6);
}

.card-description {
  margin: 0 0 1.25rem;
  font-size: var(--usx-font-size-sm);
  line-height: 1.45;
  color: var(--usx-color-on-surface-variant, #9aa0a6);
  flex: 1;
}

.card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 0.75rem;
  gap: var(--usx-spacing-xs);
}

.card-actions {
  display: flex;
  gap: 0.5rem;
}

.m3-button {
  padding: 0.35rem 0.75rem;
  font-size: var(--usx-font-size-sm);
  font-weight: 500;
  border-radius: 6px;
  border: 1px solid var(--usx-color-outline-variant, rgba(255, 255, 255, 0.15));
  background: transparent;
  color: var(--usx-color-on-surface, #e2e2e6);
  cursor: pointer;
  text-decoration: none;
  transition: background 0.15s ease;
}

.m3-button:hover {
  background: rgba(255, 255, 255, 0.08);
}

.m3-button-primary {
  background: var(--usx-color-primary, #a8c7fa);
  color: #041e49;
  border-color: transparent;
  font-weight: 600;
}

.m3-button-primary:hover {
  background: #c2e7ff;
}
</style>
