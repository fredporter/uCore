<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from "vue";
import UIcon from "../../skills/atoms/UIcon.vue";
import { createGridUICanvas } from "../../grid-core/gridui-canvas";
import {
  composeTeletextGeneration,
  runTeletextGeneration,
  teletextPages,
  type GenerationPage,
  type LayerId,
} from "./teletextGeneration";
import {
  describeHandoff,
  draftProblem,
  handoffFromCell,
  type HandoffDraft,
  type TeletextHandoff,
} from "./teletextHandoff";

type Decision = "pending" | "approved" | "revise";

const props = defineProps<{ returned?: HandoffDraft | null }>();
const emit = defineEmits<{ (event: "handoff", handoff: TeletextHandoff): void }>();

const page = ref<GenerationPage>(301);
const draft = shallowRef<ReturnType<typeof runTeletextGeneration>>();
const decisions = ref<Record<LayerId, Decision>>({
  header: "pending",
  scene: "pending",
  subject: "pending",
});
const selected = ref<LayerId | "all">("all");
const preview = ref<HTMLDivElement>();
const picked = ref<{ x: number; y: number } | null>(null);

function generate() {
  decisions.value = { header: "pending", scene: "pending", subject: "pending" };
  selected.value = "all";
  picked.value = null;
  draft.value = runTeletextGeneration(page.value);
}

function onCellClick(event: Event) {
  const detail = (event as CustomEvent).detail ?? {};
  const { col, row } = detail;
  if (typeof col !== "number" || typeof row !== "number") return;
  picked.value = { x: col, y: row };
}

/** The handoff for the picked cell, taken from the layer the preview is showing. */
const pickedHandoff = computed<TeletextHandoff | null>(() => {
  const artwork = draft.value;
  if (!artwork || !picked.value) return null;
  for (const layer of artwork.layers) {
    if (selected.value !== "all" && layer.id !== selected.value) continue;
    const handoff = handoffFromCell(artwork.page, layer, picked.value.x, picked.value.y);
    if (handoff) return handoff;
  }
  return null;
});

const pickedNote = computed(() => {
  if (!picked.value) return "";
  return pickedHandoff.value
    ? describeHandoff(pickedHandoff.value)
    : `No mosaic at (${picked.value.x}, ${picked.value.y}).`;
});

/** A returned edit is a draft against the layer it came from, never an approval. */
const returnedNote = computed(() => {
  const draftValue = props.returned;
  if (!draftValue) return "";
  return draftProblem(draftValue) ?? `Edited cell (${draftValue.handoff.origin.x}, ${draftValue.handoff.origin.y}) is waiting for review.`;
});

watch(
  () => props.returned,
  (returned) => {
    if (returned) decisions.value[returned.handoff.layer] = "revise";
  },
  { immediate: true },
);

watch([draft, selected, preview], async () => {
  if (!draft.value || !preview.value) return;
  const layers = draft.value.layers.filter((layer) =>
    selected.value === "all" || layer.id === selected.value,
  );
  const canvas = createGridUICanvas({ cols: 80, rows: 24, font: "bedstead" });
  canvas.setAttribute("fit-container", "false");
  canvas.setBuffer(composeTeletextGeneration(layers));
  preview.value.replaceChildren(canvas);
  await nextTick();
  canvas.refit();
}, { flush: "post" });

function exportApproved() {
  const artwork = draft.value;
  if (!artwork || !artwork.layers.every(({ id }) => decisions.value[id] === "approved")) return;
  const url = URL.createObjectURL(new Blob(
    [JSON.stringify({ ...artwork, approvals: decisions.value }, null, 2)],
    { type: "application/json" },
  ));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `after-hours-${artwork.page}.json`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
</script>

<template>
  <section aria-label="After Hours approvals matrix">
    <label>
      Artwork
      <select v-model.number="page">
        <option v-for="(item, number) in teletextPages" :key="number" :value="Number(number)">
          {{ number }} · {{ item.title }}
        </option>
      </select>
    </label>
    <button type="button" class="usx-btn" @click="generate">
      <UIcon name="grid_on" aria-hidden="true" /> Generate layers
    </button>
    <template v-if="draft">
      <h3>P{{ draft.page }} · {{ teletextPages[draft.page].title }}</h3>
      <label>
        Preview
        <select v-model="selected">
          <option value="all">Composite</option>
          <option v-for="layer in draft.layers" :key="layer.id" :value="layer.id">{{ layer.id }}</option>
        </select>
      </label>
      <div ref="preview" class="teletext-generation-preview" role="img" :aria-label="`Page ${draft.page} ${selected} preview`" @cell-click="onCellClick" />
      <p v-if="picked" class="teletext-generation-note">{{ pickedNote }}</p>
      <button type="button" class="usx-btn" :disabled="!pickedHandoff" @click="pickedHandoff && emit('handoff', pickedHandoff)">
        <UIcon name="edit" aria-hidden="true" /> Edit cell in Pixel Editor
      </button>
      <p v-if="returnedNote" class="teletext-generation-note" role="status">{{ returnedNote }}</p>
      <table aria-label="Layer decisions">
        <thead><tr><th scope="col">Layer</th><th scope="col">Decision</th></tr></thead>
        <tbody>
          <tr v-for="layer in draft.layers" :key="layer.id">
            <th scope="row">{{ layer.id }}</th>
            <td>
              <select v-model="decisions[layer.id]" :aria-label="`${layer.id} decision`">
                <option value="pending">Pending</option>
                <option value="approved">Approved</option>
                <option value="revise">Needs revision</option>
              </select>
            </td>
          </tr>
        </tbody>
      </table>
      <button type="button" class="usx-btn"
        :disabled="!draft.layers.every(({ id }) => decisions[id] === 'approved')"
        @click="exportApproved">
        <UIcon name="download" aria-hidden="true" /> Export approved layers
      </button>
    </template>
  </section>
</template>

<style scoped>
.teletext-generation-note {
  margin: 0.25rem 0;
  font-size: 0.75rem;
  color: var(--usx-color-text-muted);
}

.teletext-generation-preview {
  width: 100%;
  max-width: min(960px, 100vw);
  contain: inline-size;
}

.teletext-generation-preview :deep(gridui-canvas) {
  display: block;
  max-width: 100%;
  height: auto !important;
}

.teletext-generation-preview :deep(gridui-canvas)::part(canvas) {
  width: 100% !important;
  height: auto !important;
}
</style>
