<template>
  <section class="mission-dashboard" aria-label="Mission Control">
    <header class="mission-heading">
      <h2>Mission Control</h2>
      <label v-if="wf.missions.length">Mission
        <select :value="wf.activeMissionId" @change="wf.selectMission(($event.target as HTMLSelectElement).value)">
          <option value="">Choose a mission</option>
          <option v-for="mission in wf.missions" :key="mission.id" :value="mission.id">{{ mission.title }}</option>
        </select>
      </label>
    </header>
    <div v-if="wf.activeMissionId || wf.activeBinderId" class="mission-actions">
      <button v-if="wf.activeMissionId" class="usx-btn" @click="wf.showList('', wf.activeBinderId)"><UIcon name="list" /> Mission tasks</button>
      <button v-if="wf.activeBinderId && wf.binders.some(binder => binder.id === wf.activeBinderId)"
        class="usx-btn" @click="wf.showBinder(wf.activeBinderId)"><UIcon name="book" /> Open Binder</button>
    </div>
    <p v-if="created" role="status">Mission and Binder created.</p>
    <button v-if="created" class="usx-btn" @click="created = ''"><UIcon name="add" /> Start another mission</button>
    <MissionIntake v-else :quick="quick" :initial-question="initialQuestion" @continue="quickComplete = true" @created="created = $event" />
    <details v-if="wf.binders.length">
      <summary>Existing Binders</summary>
      <div class="mission-actions">
        <button v-for="binder in wf.binders" :key="binder.id" class="usx-btn" @click="wf.showBinder(binder.id)">
          <UIcon name="book" /> {{ binder.title || binder.id }}
        </button>
      </div>
    </details>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { useWorkflowStore } from "../../../stores/workflow";
import UIcon from "../../../skills/atoms/UIcon.vue";
import MissionIntake from "./MissionIntake.vue";

const wf = useWorkflowStore();
const props = defineProps<{ quickIntake?: boolean; initialQuestion?: string }>();
const quickComplete = ref(false);
const quick = computed(() => props.quickIntake === true && !quickComplete.value);
const created = ref("");
</script>

<style scoped>
.mission-dashboard { display: grid; align-content: start; min-width: 0; gap: var(--usx-spacing-md); padding: 0; }
.mission-heading, .mission-actions { display: flex; align-items: center; flex-wrap: wrap; gap: var(--usx-spacing-sm); }
.mission-heading { justify-content: space-between; }
.mission-heading h2, .mission-actions .usx-btn { margin: 0; }
summary { cursor: pointer; }
</style>
