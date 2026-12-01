<script setup lang="ts">
import { nextTick, ref, shallowRef, watch } from "vue";
import UIcon from "../../skills/atoms/UIcon.vue";
import { createGridUICanvas } from "../../grid-core/gridui-canvas";
import {
  composeTeletextGeneration,
  runTeletextGeneration,
  teletextPages,
  type GenerationPage,
  type LayerId,
} from "./teletextGeneration";

type Decision = "pending" | "approved" | "revise";

const page = ref<GenerationPage>(301);
const draft = shallowRef<ReturnType<typeof runTeletextGeneration>>();
const decisions = ref<Record<LayerId, Decision>>({
  header: "pending",
  scene: "pending",
  subject: "pending",
});
const selected = ref<LayerId | "all">("all");
const preview = ref<HTMLDivElement>();

function generate() {
  decisions.value = { header: "pending", scene: "pending", subject: "pending" };
  selected.value = "all";
  draft.value = runTeletextGeneration(page.value);
}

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
      <div ref="preview" class="teletext-generation-preview" role="img" :aria-label="`Page ${draft.page} ${selected} preview`" />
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
