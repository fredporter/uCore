<template>
  <article class="evidence-doc" aria-label="Task evidence trail">
    <header class="evidence-doc__header">
      <div>
        <p class="evidence-doc__kicker">Evidence</p>
        <h2>{{ task.title }}</h2>
        <p class="evidence-doc__meta">
          {{ wf.taskEvidence.length }} entries · plain JSON Lines beside the task state
        </p>
      </div>
      <button type="button" class="usx-btn" :disabled="wf.evidenceLoading" @click="refresh">
        <UIcon name="refresh" aria-hidden="true" /> Refresh
      </button>
    </header>

    <p v-if="wf.evidenceError" role="alert" class="evidence-doc__error">{{ wf.evidenceError }}</p>
    <p v-else-if="wf.evidenceLoading" class="evidence-doc__empty">Reading the trail…</p>
    <p v-else-if="!wf.taskEvidence.length" class="evidence-doc__empty">
      No trail yet. A delegator run or a status change writes the first entry.
    </p>

    <ol class="evidence-doc__list">
      <li v-for="(record, index) in wf.taskEvidence" :key="`${record.ts}-${index}`" class="evidence-doc__entry">
        <header class="evidence-doc__entry-head">
          <span class="evidence-doc__kind">{{ record.kind }}</span>
          <time :datetime="record.ts">{{ formatTime(record.ts) }}</time>
          <span v-if="record.model" class="evidence-doc__model">{{ record.model }}</span>
        </header>
        <strong>{{ record.title }}</strong>
        <p v-if="record.detail" class="evidence-doc__detail">{{ record.detail }}</p>
        <ul v-if="record.refs?.length" class="evidence-doc__refs">
          <li v-for="reference in record.refs" :key="reference">{{ reference }}</li>
        </ul>
      </li>
    </ol>
  </article>
</template>

<script setup lang="ts">
import { onMounted, watch } from "vue";
import UIcon from "../../../skills/atoms/UIcon.vue";
import { useWorkflowStore, type WorkflowTask } from "../../../stores/workflow";

const props = defineProps<{ task: WorkflowTask }>();
const wf = useWorkflowStore();

function formatTime(ts: string): string {
  const parsed = new Date(ts);
  return Number.isNaN(parsed.getTime()) ? ts : parsed.toLocaleString();
}

async function refresh() {
  await wf.fetchTaskEvidence(props.task.id);
}

onMounted(refresh);
watch(() => props.task.id, refresh);
</script>

<style scoped>
.evidence-doc { display: grid; align-content: start; gap: var(--usx-spacing-md); min-width: 0; padding: var(--usx-spacing-md); overflow-y: auto; }
.evidence-doc__header { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--usx-spacing-sm); }
.evidence-doc__kicker { margin: 0; color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); text-transform: uppercase; letter-spacing: 0.08em; }
.evidence-doc__header h2 { margin: 2px 0 0; font-size: var(--usx-font-size-lg); }
.evidence-doc__meta { margin: 2px 0 0; color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }

.evidence-doc__list { display: grid; gap: var(--usx-spacing-md); margin: 0; padding: 0; list-style: none; }
.evidence-doc__entry { display: grid; gap: 4px; padding-bottom: var(--usx-spacing-md); border-bottom: var(--usx-border-width) solid var(--usx-color-border); }
.evidence-doc__entry:last-child { border-bottom: 0; }
.evidence-doc__entry-head { display: flex; align-items: center; gap: var(--usx-spacing-sm); }
.evidence-doc__kind { padding: 0 var(--usx-spacing-xs); border-radius: var(--usx-radius-sm); background: var(--usx-color-surface-variant); font-size: var(--usx-font-size-xs); text-transform: uppercase; letter-spacing: 0.06em; }
.evidence-doc__entry time,
.evidence-doc__model { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
.evidence-doc__detail { margin: 0; max-width: 68ch; white-space: pre-wrap; font-size: var(--usx-font-size-sm); line-height: 1.55; }
.evidence-doc__refs { display: grid; gap: 2px; margin: 0; padding-left: var(--usx-spacing-md); color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
.evidence-doc__empty { margin: 0; padding: var(--usx-spacing-lg); border: var(--usx-border-width) dashed var(--usx-color-border); border-radius: var(--usx-radius-md); color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-sm); }
.evidence-doc__error { margin: 0; color: var(--usx-color-danger); font-size: var(--usx-font-size-sm); }
</style>
