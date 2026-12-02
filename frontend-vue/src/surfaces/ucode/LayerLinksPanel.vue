<template>
  <div class="asset-panel__section layer-links" role="group" aria-label="Layer links">
    <h4 class="asset-panel__title">Links</h4>
    <ul v-if="links.length" class="layer-links__list">
      <li
        v-for="(link, index) in links"
        :key="`${link.from.layer}:${link.from.edge}:${index}`"
        class="layer-links__row"
      >
        <span class="layer-links__text">{{ describeLink(grids, link) }}</span>
        <button
          type="button"
          class="usx-btn usx-btn--sm"
          :aria-label="`Remove link ${index + 1}`"
          :title="`Remove link ${index + 1}`"
          @click="remove(index)"
        >
          <UIcon name="link_off" aria-hidden="true" />
        </button>
      </li>
    </ul>
    <p v-else class="layer-map-selector__label">No links</p>

    <template v-if="grids.length >= 2">
      <div class="layer-links__fields">
        <select v-model="fromLayer" class="asset-panel__select" aria-label="Link from grid">
          <option v-for="grid in grids" :key="grid.address" :value="grid.address">{{ grid.name }}</option>
        </select>
        <select
          v-model="fromEdge"
          class="asset-panel__select"
          aria-label="Link from edge"
          @change="toEdge = OPPOSITE[fromEdge]"
        >
          <option v-for="edge in EDGES" :key="edge" :value="edge">{{ edge }}</option>
        </select>
      </div>
      <div class="layer-links__fields">
        <select v-model="toLayer" class="asset-panel__select" aria-label="Link to grid">
          <option v-for="grid in grids" :key="grid.address" :value="grid.address">{{ grid.name }}</option>
        </select>
        <select v-model="toEdge" class="asset-panel__select" aria-label="Link to edge">
          <option v-for="edge in EDGES" :key="edge" :value="edge">{{ edge }}</option>
        </select>
      </div>
      <div class="layer-links__fields layer-links__offset">
        <label class="sidebar-title" for="layer-link-offset">Offset</label>
        <input
          id="layer-link-offset"
          v-model.number="offset"
          class="asset-panel__select"
          type="number"
          step="1"
          :min="-maxOffsetValue"
          :max="maxOffsetValue"
        />
        <button type="button" class="usx-btn usx-btn--sm" :disabled="!canAdd" @click="add"><UIcon name="link" aria-hidden="true" /> Add link</button>
      </div>
      <p v-if="problem" class="layer-links__problem" role="status">{{ problem }}</p>
      <p v-else class="layer-map-selector__label">
        Offset 0 aligns the edges. Range ±{{ maxOffsetValue }}.
      </p>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { EDGES, OPPOSITE, type Edge, type EdgeLink } from "@udos/gridcore/layers/edge-links";
import UIcon from "../../skills/atoms/UIcon.vue";
import { describeLink, draftDefaults, draftLink, maxOffset, type LinkableGrid } from "./layerLinks";

const props = defineProps<{
  grids: LinkableGrid[];
  links: EdgeLink[];
  activeAddress?: string | null;
}>();
const emit = defineEmits<{ (event: "update:links", links: EdgeLink[]): void }>();

const fromLayer = ref("");
const fromEdge = ref<Edge>("east");
const toLayer = ref("");
const toEdge = ref<Edge>("west");
const offset = ref(0);

function applyDefaults(): void {
  const defaults = draftDefaults(props.grids, props.links, props.activeAddress);
  fromLayer.value = defaults.fromLayer;
  fromEdge.value = defaults.fromEdge;
  toLayer.value = defaults.toLayer;
  toEdge.value = defaults.toEdge;
  offset.value = defaults.offset;
}
applyDefaults();

watch(() => props.activeAddress, applyDefaults);
watch(() => props.grids.length, applyDefaults);

const maxOffsetValue = computed(() => maxOffset(fromEdge.value));
const draft = computed(() =>
  draftLink({
    grids: props.grids,
    links: props.links,
    fromLayer: fromLayer.value,
    fromEdge: fromEdge.value,
    toLayer: toLayer.value,
    toEdge: toEdge.value,
    offset: Number.isFinite(offset.value) ? offset.value : 0,
  }),
);
const problem = computed(() => ("problem" in draft.value ? draft.value.problem : ""));
const canAdd = computed(() => "link" in draft.value);

function add(): void {
  if (!("link" in draft.value)) return;
  emit("update:links", [...props.links, draft.value.link]);
  applyDefaults();
}

function remove(index: number): void {
  emit("update:links", props.links.filter((_, position) => position !== index));
}
</script>

<style scoped>
.layer-links {
  display: grid;
  gap: .25rem;
}
.layer-links .asset-panel__title,
.layer-links p {
  margin: 0;
  font-size: .75rem;
}
.layer-links__fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 4.5rem;
  align-items: center;
  gap: .25rem;
}
.layer-links__fields :is(input, select),
.layer-links .usx-btn {
  min-width: 0;
  min-height: 1.75rem;
  height: 1.75rem;
  margin: 0;
  padding: 0 .35rem;
  border-radius: var(--usx-radius-sm);
  font-size: .75rem;
}
.layer-links__fields :is(input, select) {
  width: 100%;
  border: var(--gridcore-border);
  color: var(--gridcore-color-text);
  background: var(--gridcore-color-background-alt);
}
.layer-links__offset {
  grid-template-columns: auto minmax(0, 3.5rem) auto;
  justify-content: start;
}
.layer-links__offset label {
  min-height: 0;
  font-size: .7rem;
}
.layer-links .usx-btn :deep(.u-icon) {
  font-size: 1rem;
}
.layer-links__list {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  margin: 0.25rem 0 0.5rem;
  padding: 0;
  list-style: none;
}

.layer-links__row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
}

.layer-links__text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.75rem;
  color: var(--usx-color-text-muted);
}

.layer-links__problem {
  margin: 0.25rem 0 0;
  font-size: 0.75rem;
  color: var(--usx-color-warning);
}
</style>
