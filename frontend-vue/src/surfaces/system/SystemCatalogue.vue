<template>
  <div class="system-catalogue">
    <div class="catalogue-actions" role="group" :aria-label="viewLabel">
      <button type="button" class="usx-btn" :class="{ 'usx-btn--primary': view === 'cards' }"
        :aria-pressed="view === 'cards'" @click="view = 'cards'">
        <UIcon name="grid_view" aria-hidden="true" /> Cards
      </button>
      <button type="button" class="usx-btn" :class="{ 'usx-btn--primary': view === 'list' }"
        :aria-pressed="view === 'list'" @click="view = 'list'">
        <UIcon name="view_list" aria-hidden="true" /> List
      </button>
    </div>
    <template v-if="!unavailable">
      <input v-model="query" class="usx-input catalogue-filter" type="search"
        :aria-label="filterLabel" :placeholder="filterLabel + '...'" />
      <p v-if="!items.length">{{ emptyMessage }}</p>
      <ul v-else role="list" class="catalogue" :class="`catalogue--${view}`">
        <li v-for="item in items" :key="item.id">
          <component :is="item.to ? RouterLink : 'button'" class="catalogue-card usx-btn"
            v-bind="item.to ? { to: item.to } : { type: 'button', 'aria-pressed': selectedId === item.id }"
            @click="!item.to && $emit('select', item.id)">
            <UIcon class="catalogue-card-icon" :name="item.icon" size="1.25em" aria-hidden="true" />
            <span class="catalogue-card-copy">
              <strong>{{ item.title }}</strong>
              <span class="catalogue-card-description">{{ item.description }}</span>
            </span>
          </component>
        </li>
      </ul>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { RouterLink, type RouteLocationRaw } from "vue-router";
import UIcon from "../../skills/atoms/UIcon.vue";

const props = defineProps<{
  items: { id: string; title: string; description: string; icon: string; to?: RouteLocationRaw }[];
  filterLabel: string;
  viewLabel: string;
  emptyMessage: string;
  selectedId?: string;
  unavailable?: boolean;
  defaultView?: "cards" | "list";
}>();
defineEmits<{ select: [id: string] }>();

const query = defineModel<string>("query", { required: true });
const view = ref<"cards" | "list">(props.defaultView ?? "cards");
</script>

<style scoped>
.system-catalogue {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--usx-spacing-sm);
  min-inline-size: 0;
  text-align: start;
}
.catalogue-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--usx-spacing-sm);
}
.catalogue-actions .usx-btn { margin: 0; }
.catalogue-filter { box-sizing: border-box; inline-size: 100%; min-inline-size: 0; }
.catalogue {
  display: grid;
  gap: var(--usx-spacing-sm);
  grid-template-columns: minmax(0, 1fr);
  min-inline-size: 0;
  list-style: none;
  padding: 0;
  margin: 0;
}
.catalogue > li { min-inline-size: 0; list-style: none; margin: 0; }
.catalogue--cards {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 14rem), 1fr));
  grid-auto-rows: 1fr;
}
.catalogue-card.usx-btn {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--usx-spacing-xs);
  align-content: start;
  align-items: start;
  justify-items: stretch;
  box-sizing: border-box;
  inline-size: 100%;
  min-inline-size: 0;
  block-size: 100%;
  line-height: 1.5;
  margin: 0;
  padding: var(--usx-spacing-md);
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  text-align: start;
  text-decoration: none;
  white-space: normal;
  overflow-wrap: anywhere;
}
.catalogue-card:is(:hover, [aria-pressed="true"]) { border-color: var(--usx-color-primary); }
.system-catalogue :is(.usx-input, .usx-btn):focus {
  box-shadow: none;
}
.system-catalogue :is(.usx-input, .usx-btn):focus-visible {
  border-color: transparent;
  outline: var(--usx-border-width-thick) solid var(--usx-color-primary);
  outline-offset: calc(-1 * var(--usx-border-width-thick));
}
/* Use the Engineering catalogue icon footprint and center it on the title line. */
.catalogue-card-icon {
  grid-column: 1;
  grid-row: 1;
  inline-size: 1em;
  block-size: 1em;
  margin-block-start: 0.1em;
  color: var(--usx-color-on-surface);
}
.catalogue-card-icon :deep(.u-icon__glyph) { font-size: inherit; }
.catalogue-card-copy {
  grid-column: 2;
  grid-row: 1;
  display: grid;
  gap: var(--usx-spacing-xs);
  min-width: 0;
}
.catalogue-card-description { color: var(--usx-color-on-surface-muted); }
.catalogue--cards .catalogue-card {
  grid-template-columns: minmax(0, 1fr);
  text-align: center;
}
.catalogue--cards .catalogue-card-icon {
  justify-self: center;
  inline-size: 2.5rem;
  block-size: 2.5rem;
  margin: 0 0 var(--usx-spacing-xs);
  color: var(--usx-color-primary);
  background: var(--usx-color-surface-variant);
  border-radius: var(--usx-radius-sm);
}
.catalogue--cards .catalogue-card-copy { grid-column: 1; grid-row: 2; }
.catalogue--cards .catalogue-card-copy > :is(strong, .catalogue-card-description) {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
}
.catalogue--list .catalogue-card { padding-block: var(--usx-spacing-sm); }
</style>
