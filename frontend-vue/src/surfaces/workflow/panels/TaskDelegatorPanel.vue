<template>
  <aside class="delegator" aria-label="Task delegator">
    <header class="delegator__header">
      <div>
        <p class="delegator__kicker">Delegator</p>
        <h2>{{ task.title }}</h2>
      </div>
      <button type="button" class="usx-btn" aria-label="Close delegator" @click="wf.toggleDeskThread(false)">
        <UIcon name="close" aria-hidden="true" />
      </button>
    </header>

    <div class="delegator__thread" role="log" aria-live="polite">
      <p v-if="!wf.taskEvidence.length && !wf.evidenceLoading" class="delegator__empty">
        Ask for a draft. The run receives this task, its mission, its binder brief and
        the vault notes that match — nothing else.
      </p>
      <article
        v-for="(record, index) in wf.taskEvidence"
        :key="`${record.ts}-${index}`"
        class="delegator__message"
        :class="`delegator__message--${record.kind}`"
      >
        <span class="delegator__who">{{ record.actor }} · {{ record.kind }}</span>
        <p v-if="record.kind === 'synthesis'" class="delegator__body">{{ record.detail || record.title }}</p>
        <p v-else class="delegator__body">{{ record.title }}</p>
        <small v-if="record.refs?.length" class="delegator__refs">
          {{ record.refs.length }} source(s): {{ record.refs.join(", ") }}
        </small>
      </article>
      <p v-if="wf.delegationBusy" class="delegator__busy">
        <UIcon name="hourglass_top" aria-hidden="true" /> Working on this task…
      </p>
    </div>

    <section v-if="gaps.length" class="delegator__gaps" role="alert">
      <h3>Not ready</h3>
      <p v-for="gap in gaps" :key="gap.name">
        <strong>{{ gap.name }}</strong> — {{ gap.reason }}
        <span v-if="gap.actions.length"> · {{ gap.actions.join("; ") }}</span>
      </p>
      <button type="button" class="usx-btn" :disabled="wf.recheckingCapabilities" @click="wf.retryCapabilityPreflight()">
        <UIcon name="refresh" aria-hidden="true" /> Recheck capability
      </button>
    </section>

    <p v-if="wf.delegationError" role="alert" class="delegator__error">{{ wf.delegationError }}</p>

    <form class="delegator__composer" @submit.prevent="dispatch">
      <label for="delegator-instruction">Instruction</label>
      <textarea
        id="delegator-instruction"
        v-model="instruction"
        rows="3"
        maxlength="2000"
        placeholder="Draft the opening paragraph from my notes"
        :disabled="wf.delegationBusy"
      />
      <button class="usx-btn usx-btn--primary" type="submit" :disabled="wf.delegationBusy || !instruction.trim()">
        <UIcon name="send" aria-hidden="true" /> Delegate
      </button>
      <p class="delegator__note">
        One run at a time. Refusals are recorded in the trail, never retried silently.
      </p>
    </form>
  </aside>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import UIcon from "../../../skills/atoms/UIcon.vue";
import { useWorkflowStore, type WorkflowTask } from "../../../stores/workflow";

const props = defineProps<{ task: WorkflowTask }>();
const wf = useWorkflowStore();
const instruction = ref("");

const gaps = computed(() =>
  Object.entries(wf.delegationGaps).map(([name, item]) => ({
    name,
    reason: item.error || (item.ready ? "ready" : "prerequisites missing"),
    actions: (item.repair || []).map(step => step.action).filter(Boolean),
  })),
);

async function dispatch() {
  const text = instruction.value.trim();
  if (!text || wf.delegationBusy) return;
  await wf.delegateTask(props.task.id, text);
  if (!wf.delegationError) instruction.value = "";
}

onMounted(() => { void wf.fetchTaskEvidence(props.task.id); });
watch(() => props.task.id, id => { void wf.fetchTaskEvidence(id); });
</script>

<style scoped>
.delegator { display: grid; grid-template-rows: auto 1fr auto auto; gap: var(--usx-spacing-sm); min-width: 0; height: 100%; padding: var(--usx-spacing-sm); border-left: var(--usx-border-width) solid var(--usx-color-border); }
.delegator__header { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--usx-spacing-xs); }
.delegator__kicker { margin: 0; color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); text-transform: uppercase; letter-spacing: 0.08em; }
.delegator__header h2 { margin: 2px 0 0; font-size: var(--usx-font-size-base); line-height: 1.3; }

.delegator__thread { display: grid; align-content: start; gap: var(--usx-spacing-sm); min-height: 0; overflow-y: auto; }
.delegator__empty { margin: 0; padding: var(--usx-spacing-md); border: var(--usx-border-width) dashed var(--usx-color-border); border-radius: var(--usx-radius-md); color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-sm); }
.delegator__message { display: grid; gap: 2px; padding: var(--usx-spacing-sm); border-radius: var(--usx-radius-sm); background: var(--usx-color-surface-variant); }
.delegator__message--user { background: transparent; border: var(--usx-border-width) solid var(--usx-color-border); }
.delegator__message--run { background: transparent; border: var(--usx-border-width) solid var(--usx-color-danger); }
.delegator__who { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); text-transform: uppercase; letter-spacing: 0.06em; }
.delegator__body { margin: 0; white-space: pre-wrap; font-size: var(--usx-font-size-sm); line-height: 1.5; }
.delegator__refs { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
.delegator__busy { display: flex; align-items: center; gap: var(--usx-spacing-xs); margin: 0; color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-sm); }

.delegator__gaps { display: grid; gap: var(--usx-spacing-xs); padding: var(--usx-spacing-sm); border: var(--usx-border-width) solid var(--usx-color-warning); border-radius: var(--usx-radius-sm); font-size: var(--usx-font-size-xs); }
.delegator__gaps h3 { margin: 0; font-size: var(--usx-font-size-sm); }
.delegator__gaps p { margin: 0; }
.delegator__error { margin: 0; color: var(--usx-color-danger); font-size: var(--usx-font-size-sm); }

.delegator__composer { display: grid; gap: var(--usx-spacing-xs); padding-top: var(--usx-spacing-sm); border-top: var(--usx-border-width) solid var(--usx-color-border); }
.delegator__composer label { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); text-transform: uppercase; letter-spacing: 0.06em; }
.delegator__composer textarea { width: 100%; box-sizing: border-box; padding: var(--usx-spacing-xs); border: var(--usx-border-width) solid var(--usx-color-border); border-radius: var(--usx-radius-sm); background: var(--usx-color-surface); color: var(--usx-color-on-surface); font: inherit; font-size: var(--usx-font-size-sm); resize: vertical; }
.delegator__note { margin: 0; color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
</style>
