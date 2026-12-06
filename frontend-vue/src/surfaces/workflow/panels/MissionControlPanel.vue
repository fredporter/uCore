<template>
  <section class="mission-dashboard">
    <header class="wf-surface-head">
      <div class="wf-surface-head__copy">
        <p class="wf-surface-head__kicker">User Workflow</p>
        <h2 class="wf-surface-head__title">Mission Dashboard</h2>
        <p>What would you like to do today?</p>
      </div>
    </header>

    <!-- Create Mission Form -->
    <form class="mission-control__form" @submit.prevent="create">
      <label class="wf-field mission-control__objective">
        <span>Mission objective</span>
        <input
          id="mission-objective"
          v-model="objective"
          maxlength="500"
          placeholder="What would you like to achieve?"
          required
        />
      </label>
      <button class="usx-btn usx-btn--primary" :disabled="busy || !objective.trim()">
        <UIcon name="flag" />Set mission
      </button>
    </form>

    <p v-if="wf.loading" class="wf-state wf-state--busy">Loading mission context…</p>
    <p v-if="error" role="alert" class="wf-state wf-state--error">{{ error }}</p>

    <!-- Mission Selector -->
    <label v-if="wf.missions.length" class="wf-field">
      <span>Current mission</span>
      <select :value="wf.activeMissionId" @change="wf.selectMission(($event.target as HTMLSelectElement).value)">
        <option value="">All missions</option>
        <option v-for="mission in wf.missions.filter(item => item.status !== 'archived')" :key="mission.id" :value="mission.id">
          {{ mission.title }} · {{ mission.status }}
        </option>
      </select>
    </label>

    <!-- Selected Mission Detail -->
    <section v-if="selectedMission" class="mission-dashboard__focus">
      <div class="mission-dashboard__header">
        <h3>{{ selectedMission.title }}</h3>
        <span class="mission-dashboard__status" :class="`mission-status--${selectedMission.status}`">{{ selectedMission.status }}</span>
      </div>
      <p class="mission-dashboard__progress">{{ completed }} of {{ wf.missionTasks.length }} tasks done</p>

      <div class="mission-dashboard__actions">
        <button class="usx-btn" @click="wf.setTab('tasks')"><UIcon name="checklist" />Tasks</button>
        <button class="usx-btn" @click="wf.setTab('queue')"><UIcon name="queue" />Queue</button>
        <button class="usx-btn" @click="wf.setTab('binder')"><UIcon name="book" />Binder</button>
        <button class="usx-btn" :disabled="busy" @click="setStatus(selectedMission.status === 'completed' ? 'active' : 'completed')">
          {{ selectedMission.status === 'completed' ? 'Reopen mission' : 'Complete mission' }}
        </button>
      </div>

      <label class="wf-field mission-control__field">
        <span>Result Binder</span>
        <select :value="selectedMission.binder || ''" :disabled="busy" @change="linkBinder(($event.target as HTMLSelectElement).value)">
          <option value="">Choose when ready</option>
          <option v-for="binder in wf.binders" :key="binder.id" :value="binder.id">{{ binder.title || binder.id }}</option>
        </select>
      </label>
      <button class="usx-btn" @click="wf.requestBinderCreation()">
        <UIcon name="create_new_folder" />New Binder for materials
      </button>
    </section>

    <!-- Empty State -->
    <p v-else-if="!wf.missions.length && !wf.loading" class="wf-state wf-state--empty">
      A mission gives the work a purpose. Tasks and research move it forward; a Binder collects the results.
    </p>

    <!-- Next Task -->
    <section v-if="nextTask" class="mission-dashboard__next-section">
      <h3>Up next</h3>
      <button class="usx-btn mission-dashboard__next" @click="wf.openTask(nextTask)">
        <UIcon name="play_circle" />{{ nextTask.title }}<UIcon name="arrow_forward" />
      </button>
      <button
        type="button"
        class="usx-btn mission-dashboard__details-toggle"
        :aria-expanded="showTaskDetails"
        aria-controls="mission-next-details"
        @click="showTaskDetails = !showTaskDetails"
      >
        <UIcon :name="showTaskDetails ? 'expand_less' : 'expand_more'" />
        {{ showTaskDetails ? 'Less details' : 'More details' }}
      </button>
      <div v-show="showTaskDetails" id="mission-next-details" class="mission-dashboard__details">
        <p v-if="nextTask.description || nextTask.summary">{{ nextTask.description || nextTask.summary }}</p>
        <dl>
          <dt>Status</dt><dd>{{ nextTask.status.replaceAll('-', ' ') }}</dd>
          <dt>Priority</dt><dd>{{ nextTask.priority }}</dd>
          <template v-if="nextTask.due"><dt>Due</dt><dd>{{ nextTask.due }}</dd></template>
        </dl>
      </div>
    </section>

    <!-- Quick Actions for No Mission Selected -->
    <section v-else-if="wf.missions.length && !selectedMission" class="mission-dashboard__quick-actions">
      <h3>Quick actions</h3>
      <div class="mission-dashboard__action-grid">
        <button class="usx-btn" @click="wf.setTab('tasks')"><UIcon name="checklist" />All Tasks</button>
        <button class="usx-btn" @click="wf.setTab('binder')"><UIcon name="book" />All Binders</button>
        <button class="usx-btn" @click="wf.setTab('queue')"><UIcon name="queue" />Queue</button>
        <button class="usx-btn" @click="wf.requestBinderCreation()"><UIcon name="create_new_folder" />New Binder</button>
      </div>
    </section>
  </section>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useWorkflowStore } from '../../../stores/workflow';
import UIcon from '../../../skills/atoms/UIcon.vue';
const wf = useWorkflowStore();
const objective = ref(''), busy = ref(false), error = ref('');
const selectedMission = computed(() => wf.missions.find(mission => mission.id === wf.activeMissionId));
const completed = computed(() => wf.missionTasks.filter(task => task.status === 'completed').length);
const nextTask = computed(() => [...wf.missionTasks].filter(task => ['todo', 'in-progress', 'review'].includes(task.status)).sort((a, b) => (a.status === 'in-progress' ? -1 : b.status === 'in-progress' ? 1 : a.title.localeCompare(b.title)))[0]);
const showTaskDetails = ref(false);
watch(() => nextTask.value?.id, () => { showTaskDetails.value = false; });
async function perform(action: () => Promise<void>) { if (busy.value) return; busy.value = true; error.value = ''; try { await action(); } catch (failure) { error.value = failure instanceof Error ? failure.message : 'Could not save mission'; } finally { busy.value = false; } }
async function create() { await perform(async () => { await wf.createMission(objective.value.trim()); objective.value = ''; }); }
async function setStatus(status: string) { if (selectedMission.value) await perform(() => wf.updateMission(selectedMission.value!.id, { status })); }
async function linkBinder(binder: string) { if (selectedMission.value) await perform(async () => { await wf.updateMission(selectedMission.value!.id, { binder }); wf.activeBinderId = binder; }); }
</script>
<style scoped>
/*
 * Presentation comes from the shared Workflow vocabulary in
 * `styles/usx-workflow-zen.css` (`.wf-surface-head`, `.wf-field`, `.wf-state`).
 * Only panel layout lives here.
 */
.mission-dashboard {
  container-type: inline-size;
  display: grid;
  align-content: start;
  gap: var(--usx-spacing-md);
  padding: var(--usx-spacing-md);
  min-width: 0;
}

h2,
h3,
p { margin: 0; }
h3 {
  font-size: var(--usx-font-size-base);
  line-height: 1.4;
  font-weight: var(--usx-font-weight-semibold);
  color: var(--usx-color-on-surface);
}
p {
  font-size: var(--usx-font-size-base);
  line-height: var(--usx-line-height-normal);
}

.mission-dashboard__focus {
  display: grid;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-md);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-md, 12px);
  background: var(--usx-color-surface);
}

.mission-dashboard__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
  flex-wrap: wrap;
}

.mission-dashboard__status {
  font-size: var(--usx-font-size-xs);
  padding: 2px 8px;
  border-radius: var(--usx-radius-full);
  font-weight: var(--usx-font-weight-medium);
  text-transform: capitalize;
}

.mission-status--active { background: var(--usx-color-primary); color: var(--usx-color-on-primary); }
.mission-status--completed { background: var(--usx-color-success); color: var(--usx-color-on-success); }
.mission-status--archived { background: var(--usx-color-on-surface-muted); color: var(--usx-color-surface); }
.mission-status--planning { background: var(--usx-color-info); color: var(--usx-color-on-info); }

.mission-dashboard__progress {
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}

.mission-dashboard__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}

.mission-dashboard__next-section {
  display: grid;
  gap: var(--usx-spacing-sm);
}

.mission-dashboard__next {
  text-align: left;
  white-space: normal;
  width: 100%;
  justify-content: space-between;
}

.mission-dashboard__details {
  padding: var(--usx-spacing-md);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
  overflow-wrap: anywhere;
}

.mission-dashboard__details p {
  margin: 0;
  white-space: pre-wrap;
}

.mission-dashboard__details dl {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: var(--usx-spacing-xs) var(--usx-spacing-md);
  margin: 0;
  font-size: var(--usx-font-size-sm);
}

.mission-dashboard__details p + dl {
  margin-top: var(--usx-spacing-sm);
}

.mission-dashboard__details dd {
  margin: 0;
}

.mission-dashboard__quick-actions {
  display: grid;
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-md);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface);
}

.mission-dashboard__action-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: var(--usx-spacing-sm);
}

@container (max-width: 34rem) {
  .mission-control__form {
    align-items: stretch;
    flex-direction: column;
  }
  .mission-control__objective {
    flex: auto;
  }
  .mission-control__form .usx-btn {
    width: 100%;
    justify-content: center;
  }
}
</style>
