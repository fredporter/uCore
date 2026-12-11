<template>
  <section class="workflow-queue">
    <!-- Curtain banner for critical alerts -->
    <Transition name="curtain-slide">
      <div v-if="curtainAlert" class="usx-curtain-banner" :class="`usx-curtain-banner--${curtainAlert.severity}`" role="region" aria-label="System alert">
        <div class="curtain-content">
          <UIcon :name="severityIcon(curtainAlert.severity)" class="curtain-icon" />
          <div class="curtain-text">
            <strong class="curtain-title">{{ curtainAlert.title }}</strong>
            <span class="curtain-msg">{{ curtainAlert.message }}</span>
          </div>
          <button v-if="curtainAlert.actionLabel" class="curtain-action-btn" @click="onCurtainAction">
            {{ curtainAlert.actionLabel }}
          </button>
        </div>
        <button class="curtain-close-btn" aria-label="Dismiss alert" @click="dismissCurtain">
          <UIcon name="close" />
        </button>
      </div>
    </Transition>

    <header class="wf-surface-head">
      <div class="wf-surface-head__copy">
        <p class="wf-surface-head__kicker">User Workflow</p>
        <h2 class="wf-surface-head__title">Queue</h2>
      </div>
      <div class="wf-surface-head__actions">
        <button class="usx-btn" :disabled="refreshing" @click="refresh">
          <UIcon name="refresh" aria-hidden="true" />Refresh queue
        </button>
      </div>
    </header>
    <nav aria-label="Related Snackbar workflows">
      <RouterLink class="usx-btn" :to="{ path: '/workflow', query: { tab: 'feeds', binder: wf.activeBinderId || undefined, mission: wf.activeMissionId || undefined } }">Feeds</RouterLink>
      <RouterLink class="usx-btn" to="/snackbar?tab=automation">Routines</RouterLink>
      <RouterLink class="usx-btn" to="/snackbar?tab=snacks">Snacks</RouterLink>
      <RouterLink class="usx-btn" to="/workflow?tab=skills">Skills</RouterLink>
    </nav>
    <section v-if="wf.activeMissionId" class="queue-section" aria-label="Mission task queue">
      <h3>{{ wf.missions.find(mission => mission.id === wf.activeMissionId)?.title }}</h3>
      <p v-if="!queuedTasks.length" class="wf-state wf-state--empty">No queued tasks for this mission.</p>
      <button v-for="task in queuedTasks" :key="task.id" class="usx-btn wf-row queue-run" @click="wf.openTask(task)">
        <UIcon name="play_circle" aria-hidden="true" />
        <span class="wf-row__copy">
          <strong>{{ task.title }}</strong>
          <small>{{ task.status.replaceAll('-', ' ') }}</small>
        </span>
        <UIcon name="arrow_forward" aria-hidden="true" />
      </button>
    </section>
    <p v-if="error" role="alert" class="wf-state wf-state--error">{{ error }}</p>
    <section class="queue-section" aria-label="Background jobs">
      <h3>Background jobs</h3>
      <p class="queue-jobs-note">Workflow, research, model-download, roundtable, app and sync jobs in one view.
        Queued mission tasks above are work planned; jobs below are work executing or awaiting completion.
        Actions stay in each job's own panel.</p>
      <p v-if="!backgroundJobs.length" class="wf-state wf-state--empty">No background jobs.</p>
      <div v-else class="run-board">
        <section v-for="column in jobColumns" :key="column.label" class="run-board__column" :aria-label="column.label">
          <h4>{{ column.label }} <span>{{ column.jobs.length }}</span></h4>
          <article v-for="job in column.jobs" :key="`${job.kind}:${job.source_id}`" class="wf-row queue-run run-board__card">
            <UIcon name="pending_actions" aria-hidden="true" />
            <div class="wf-row__copy">
              <strong>{{ job.title || job.source_id }}</strong>
              <small>{{ job.kind }} · {{ job.raw_state }}
                <template v-if="job.progress_pct !== null && job.progress_pct !== undefined"> · {{ job.progress_pct }}%</template>
                <template v-if="job.updated_at"> · <time :datetime="job.updated_at">{{ new Date(job.updated_at).toLocaleString() }}</time></template>
              </small>
              <small>Source ID <code>{{ job.source_id }}</code>
                <template v-if="job.mission_id"> · Mission <code>{{ missionLabel(job.mission_id) }}</code></template>
              </small>
              <small v-if="job.auto_retry">Retries automatically
                <template v-if="job.next_retry_at"> · next <time :datetime="job.next_retry_at">{{ new Date(job.next_retry_at).toLocaleString() }}</time></template>
              </small>
              <small v-else-if="job.retry_safe">Retry-safe: retry from its own panel</small>
              <small v-if="job.attempts !== null && job.attempts !== undefined">Attempts {{ job.attempts }}</small>
              <small v-if="job.error" class="queue-job-error">{{ job.error }}</small>
            </div>
          </article>
        </section>
      </div>
    </section>
    <section class="queue-section" aria-label="Workflow runs">
      <h3>Workflow runs</h3>
      <p v-if="!wf.workflowRuns.length" class="wf-state wf-state--empty">No workflow runs yet.</p>
      <div v-else class="run-board">
        <section v-for="column in runColumns" :key="column.label" class="run-board__column" :aria-label="column.label">
          <h4>{{ column.label }} <span>{{ column.runs.length }}</span></h4>
          <article v-for="run in column.runs" :key="run.run_id" class="wf-row queue-run run-board__card">
              <UIcon name="pending_actions" aria-hidden="true" />
              <div class="wf-row__copy">
                <strong>{{ run.workflow_name || run.workflow_id }}</strong>
                <small>
                  {{ run.status }}
                  <template v-if="run.started_at">
                    · <time :datetime="run.started_at">{{ new Date(run.started_at).toLocaleString() }}</time>
                  </template>
                </small>
              </div>
              <details class="run-board__details">
                <summary>Run details</summary>
                <p>Run ID <code>{{ run.run_id }}</code></p>
                <ol v-if="run.steps?.length">
                  <li v-for="step in run.steps" :key="step.index">
                    {{ step.skill_id || step.type }} · {{ step.success ? "Completed" : "Needs attention" }}
                    <p v-if="step.error">{{ step.error }}</p>
                    <p v-if="typeof step.result?.receipt_id === 'string'">Receipt <code>{{ step.result.receipt_id }}</code></p>
                  </li>
                </ol>
              </details>
              <div v-if="run.status === 'running'" class="wf-row__actions queue-run__actions">
                <button
                  class="usx-btn"
                  :disabled="busyRunId === run.run_id"
                  :aria-label="`Cancel run ${run.workflow_name || run.workflow_id}`"
                  @click="act(run.run_id, 'cancel')"
                >
                  <UIcon name="stop_circle" aria-hidden="true" />Cancel
                </button>
              </div>
              <div v-else-if="resumable(run.status)" class="wf-row__actions queue-run__actions">
                <button
                  class="usx-btn"
                  :disabled="busyRunId === run.run_id"
                  :aria-label="`Resume run ${run.workflow_name || run.workflow_id}`"
                  @click="act(run.run_id, 'resume')"
                >
                  <UIcon name="play_circle" aria-hidden="true" />Resume
                </button>
              </div>
          </article>
        </section>
      </div>
    </section>
    <section class="queue-section" aria-label="Scheduled runs">
      <div class="queue-section__head">
        <h3>Scheduled runs</h3>
        <button class="usx-btn" type="button" @click="startCreate">
          <UIcon name="add" aria-hidden="true" />New schedule
        </button>
      </div>
      <p v-if="scheduleError" role="alert" class="wf-state wf-state--error">{{ scheduleError }}</p>

      <form v-if="draft" class="schedule-form" @submit.prevent="saveDraft">
        <label>
          <span>Schedule id</span>
          <input v-model.trim="draft.schedule_id" :disabled="!!editingId" maxlength="64" required />
        </label>
        <label>
          <span>Workflow</span>
          <select v-model="draft.workflow_id" required>
            <option value="" disabled>Choose a workflow</option>
            <option v-for="workflow in wf.workflowDefinitions" :key="workflow.id" :value="workflow.id">
              {{ workflow.name || workflow.id }}
            </option>
          </select>
        </label>
        <label>
          <span>Kind</span>
          <select v-model="draft.kind">
            <option value="calendar">Calendar time</option>
            <option value="delay">Delay</option>
          </select>
        </label>
        <label v-if="draft.kind === 'calendar'">
          <span>Local time</span>
          <input v-model="draft.local_time" type="time" required />
        </label>
        <label v-else>
          <span>Delay (seconds)</span>
          <input v-model.number="draft.delay_seconds" type="number" min="0" step="30" />
        </label>
        <label>
          <span>Timezone</span>
          <input v-model.trim="draft.timezone" list="schedule-zones" required />
          <datalist id="schedule-zones">
            <option v-for="zone in zones" :key="zone" :value="zone" />
          </datalist>
        </label>
        <label class="schedule-form__check">
          <input v-model="draft.enabled" type="checkbox" />
          <span>Enabled</span>
        </label>
        <div class="schedule-form__actions">
          <button class="usx-btn usx-btn--primary" :disabled="saving">
            <UIcon name="check" aria-hidden="true" />{{ editingId ? 'Save changes' : 'Create schedule' }}
          </button>
          <button class="usx-btn" type="button" :disabled="saving" @click="cancelDraft">Cancel</button>
        </div>
      </form>

      <p v-if="!wf.schedules.length && !draft" class="wf-state wf-state--empty">No reviewed schedules.</p>
      <article v-for="schedule in wf.schedules" :key="schedule.schedule_id" class="wf-row queue-run queue-run--schedule">
        <UIcon name="schedule" aria-hidden="true" />
        <div class="wf-row__copy">
          <strong>{{ schedule.schedule_id }}</strong>
          <small>
            {{ schedule.local_time }} {{ schedule.timezone }} ·
            {{ schedule.enabled ? 'enabled' : 'disabled' }} · revision {{ schedule.revision }}
          </small>
          <small v-if="!schedule.occurrences.length">No occurrences planned yet.</small>
          <small v-for="occurrence in schedule.occurrences" :key="occurrence.occurrence_id">
            {{ occurrence.status }} ·
            <time :datetime="occurrence.due_at">{{ new Date(occurrence.due_at).toLocaleString() }}</time>
            <template v-if="occurrence.run_id"> · {{ occurrence.run_id }}</template>
            <template v-if="occurrence.reason"> · {{ occurrence.reason }}</template>
          </small>
        </div>
        <div class="wf-row__actions queue-run__actions">
          <button class="usx-btn" :disabled="saving" @click="startEdit(schedule)">
            <UIcon name="edit" aria-hidden="true" />Edit
          </button>
          <button class="usx-btn" :disabled="saving" @click="toggleEnabled(schedule)">
            <UIcon :name="schedule.enabled ? 'pause' : 'play_arrow'" aria-hidden="true" />
            {{ schedule.enabled ? 'Disable' : 'Enable' }}
          </button>
          <button
            v-if="confirmDelete !== schedule.schedule_id"
            class="usx-btn"
            :disabled="saving"
            @click="confirmDelete = schedule.schedule_id"
          >
            <UIcon name="delete" aria-hidden="true" />Delete
          </button>
          <button v-else class="usx-btn usx-btn--danger" :disabled="saving" @click="removeSchedule(schedule)">
            <UIcon name="warning" aria-hidden="true" />Confirm delete
          </button>
        </div>
      </article>
    </section>
    <BrowserUISurface ref="researchQueue" embedded queue-only :binder-id="wf.activeBinderId || undefined" :mission-id="wf.activeMissionId || undefined" :key="wf.activeBinderId" />
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useWorkflowStore } from '../../../stores/workflow';
import BrowserUISurface from '../../browserui/BrowserUISurface.vue';
import UIcon from '../../../skills/atoms/UIcon.vue';
import { useToast } from '../../../composables/useToast';
import { useOverlay } from '../../../composables/useOverlay';

const wf = useWorkflowStore();
const refreshing = ref(false);
const busyRunId = ref('');
const error = ref('');
const RESUMABLE = ['interrupted', 'cancelled', 'timed_out'];

const { toast } = useToast();
const overlay = useOverlay();

// Curtain banner for critical system alerts
const curtainAlert = ref<{ severity: 'info' | 'warning' | 'critical' | 'success'; title: string; message: string; actionLabel?: string } | null>(null);

// Check for system alerts on mount
onMounted(() => {
  checkSystemAlerts();
});

function checkSystemAlerts() {
  // Check budget cap
  // Check Ollama offline
  // Check capability blocked
  // For now, show a demo curtain if there are failed workflow runs
  const failedRuns = wf.workflowRuns.filter(r => r.status === 'failed' || r.status === 'error');
  if (failedRuns.length > 0) {
    curtainAlert.value = {
      severity: 'warning',
      title: 'Workflow Runs Failed',
      message: `${failedRuns.length} workflow run(s) have failed. Check the Logs tab for details.`,
      actionLabel: 'View Logs',
    };
  }
}

function dismissCurtain() {
  curtainAlert.value = null;
}

function onCurtainAction() {
  // Navigate to logs tab
  // This would require router access
  toast('Navigate to Logs tab to view failed runs', 'info');
  dismissCurtain();
}

function severityIcon(severity: string): string {
  switch (severity) {
    case 'success':
      return 'check_circle';
    case 'critical':
    case 'error':
      return 'error';
    case 'warning':
      return 'warning';
    default:
      return 'info';
  }
}

const backgroundJobs = computed(() => wf.queueReceipts);

// Explicit-mission badge: prefer the mission title, fall back to the raw ID
// when the mission is not in the loaded list (F10 polish).
function missionLabel(id: string): string {
  return wf.missions.find((mission) => mission.id === id)?.title || id;
}

const jobColumns = computed(() => {
  const jobs = wf.queueReceipts;
  return [
    { label: 'Queued', jobs: jobs.filter(job => job.bucket === 'queued') },
    { label: 'Executing', jobs: jobs.filter(job => job.bucket === 'executing') },
    { label: 'Needs attention', jobs: jobs.filter(job => job.bucket === 'needs_attention' || job.bucket === 'blocked') },
    { label: 'Completed', jobs: jobs.filter(job => job.bucket === 'completed' || job.bucket === 'cancelled') },
  ];
});

const runColumns = computed(() => {
  const runs = wf.workflowRuns;
  const active = new Set(['queued', 'pending', 'running', 'completed', 'success']);
  return [
    { label: 'Ready', runs: runs.filter(run => run.status === 'queued' || run.status === 'pending') },
    { label: 'Running', runs: runs.filter(run => run.status === 'running') },
    { label: 'Needs attention', runs: runs.filter(run => !active.has(run.status)) },
    { label: 'Completed', runs: runs.filter(run => run.status === 'completed' || run.status === 'success') },
  ];
});

function resumable(status: string) {
  return RESUMABLE.includes(status);
}

async function act(runId: string, action: 'cancel' | 'resume') {
  busyRunId.value = runId;
  error.value = '';
  try {
    const ok = action === 'cancel' ? await wf.cancelRun(runId) : await wf.resumeRun(runId);
    if (!ok) error.value = `Could not ${action} the run.`;
  } finally {
    busyRunId.value = '';
  }
}
const researchQueue = ref<InstanceType<typeof BrowserUISurface> | null>(null);

type Draft = {
  schedule_id: string;
  workflow_id: string;
  kind: "calendar" | "delay";
  local_time: string;
  delay_seconds: number;
  timezone: string;
  enabled: boolean;
};

const zones = [
  "UTC",
  "Australia/Perth",
  "Australia/Sydney",
  "Europe/London",
  "Europe/Berlin",
  "America/New_York",
  "America/Los_Angeles",
  "Asia/Tokyo",
];

const draft = ref<Draft | null>(null);
const editingId = ref("");
const saving = ref(false);
const scheduleError = ref("");
const confirmDelete = ref("");

function emptyDraft(): Draft {
  return {
    schedule_id: "",
    workflow_id: wf.workflowDefinitions[0]?.id ?? "",
    kind: "calendar",
    local_time: "20:00",
    delay_seconds: 300,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
    enabled: true,
  };
}

function startCreate() {
  scheduleError.value = "";
  confirmDelete.value = "";
  editingId.value = "";
  draft.value = emptyDraft();
}

function startEdit(schedule: typeof wf.schedules[number]) {
  scheduleError.value = "";
  confirmDelete.value = "";
  editingId.value = schedule.schedule_id;
  draft.value = {
    schedule_id: schedule.schedule_id,
    workflow_id: schedule.workflow_id,
    kind: schedule.kind === "delay" ? "delay" : "calendar",
    local_time: schedule.local_time,
    delay_seconds: schedule.delay_seconds ?? 0,
    timezone: schedule.timezone,
    enabled: schedule.enabled,
  };
}

function cancelDraft() {
  draft.value = null;
  editingId.value = "";
}

async function saveDraft() {
  if (!draft.value) return;
  scheduleError.value = "";
  saving.value = true;
  try {
    const payload = {
      workflow_id: draft.value.workflow_id,
      kind: draft.value.kind,
      local_time: draft.value.local_time,
      delay_seconds: Number(draft.value.delay_seconds) || 0,
      timezone: draft.value.timezone,
      enabled: draft.value.enabled,
    };
    const failure = editingId.value
      ? await wf.updateSchedule(editingId.value, payload)
      : await wf.createSchedule({ ...payload, schedule_id: draft.value.schedule_id });
    if (failure) {
      scheduleError.value = failure;
      return;
    }
    cancelDraft();
  } finally {
    saving.value = false;
  }
}

async function toggleEnabled(schedule: typeof wf.schedules[number]) {
  scheduleError.value = "";
  saving.value = true;
  try {
    const failure = await wf.updateSchedule(schedule.schedule_id, { enabled: !schedule.enabled });
    if (failure) scheduleError.value = failure;
  } finally {
    saving.value = false;
  }
}

async function removeSchedule(schedule: typeof wf.schedules[number]) {
  scheduleError.value = "";
  saving.value = true;
  try {
    const failure = await wf.deleteSchedule(schedule.schedule_id);
    if (failure) {
      scheduleError.value = failure;
      return;
    }
    confirmDelete.value = "";
    if (editingId.value === schedule.schedule_id) cancelDraft();
  } finally {
    saving.value = false;
  }
}
onMounted(() => {
  if (!wf.schedules.length) void wf.fetchSchedules();
  if (!wf.workflowDefinitions.length) void wf.fetchWorkflowDefinitions();
  void wf.fetchQueue();
});

const queuedTasks = computed(() => wf.missionTasks.filter(
  task => !['completed', 'archived', 'cancelled', 'superseded'].includes(task.status),
));

async function refresh() {
  refreshing.value = true;
  error.value = '';
  try {
    await Promise.all([wf.fetchWorkflowRuns(), wf.fetchQueue(), wf.fetchSchedules(), researchQueue.value?.refreshQueue()]);
  } catch {
    error.value = 'Could not refresh the queue.';
  } finally {
    refreshing.value = false;
  }
}
</script>

<style scoped>
.workflow-queue {
  container: workflow-queue / inline-size;
  display: grid;
  align-content: start;
  gap: var(--usx-spacing-md);
  min-width: 0;
  padding: var(--usx-spacing-md);
}

.queue-section {
  margin: 0;
  padding: 0;
  display: grid;
  gap: var(--usx-spacing-sm);
}

.queue-section__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}

.schedule-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 11rem), 1fr));
  gap: var(--usx-spacing-sm);
  padding: var(--usx-spacing-sm);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
}

.schedule-form label {
  display: grid;
  gap: var(--usx-spacing-xs);
  margin: 0;
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}

.schedule-form input,
.schedule-form select {
  margin: 0;
  font-size: var(--usx-font-size-sm);
}

.schedule-form__check {
  grid-auto-flow: column;
  align-items: center;
  justify-content: start;
  gap: var(--usx-spacing-xs);
}

.schedule-form__actions {
  grid-column: 1 / -1;
  display: flex;
  flex-wrap: wrap;
  gap: var(--usx-spacing-sm);
}

h2, h3, p {
  margin: 0;
}

h2 {
  font-size: var(--usx-font-size-xl);
}

h3 {
  font-size: var(--usx-font-size-base);
  font-weight: var(--usx-font-weight-semibold);
}

p {
  color: var(--usx-color-on-surface-muted);
}

/* Box, border and radius for a queue row come from the shared `.wf-row`. */
.queue-run {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
}

.queue-run--schedule {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: start;
}

.queue-run--schedule .queue-run__actions {
  grid-column: 1 / -1;
  margin-inline-start: 0;
}

@container workflow-queue (min-width: 44rem) {
  .queue-run--schedule {
    grid-template-columns: auto minmax(0, 1fr) auto;
  }

  .queue-run--schedule .queue-run__actions {
    grid-column: 3;
  }
}

.queue-jobs-note { font-size: var(--usx-font-size-sm); }
.queue-job-error { color: var(--usx-color-danger); }
.run-board { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 14rem), 1fr)); gap: var(--usx-spacing-sm); }
.run-board__column { display: grid; align-content: start; gap: var(--usx-spacing-xs); min-width: 0; }
.run-board__column h4 { display: flex; justify-content: space-between; margin: 0; }
.run-board__card { display: grid; align-items: start; overflow-wrap: anywhere; }
.run-board__details { font-size: var(--usx-font-size-sm); }

/* Curtain Banner Styles */
.usx-curtain-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: var(--usx-spacing-md) var(--usx-spacing-lg);
  border-radius: var(--usx-radius-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  background: var(--usx-color-surface);
  box-shadow: var(--usx-shadow-lg);
  margin-bottom: var(--usx-spacing-md);
}

.usx-curtain-banner--info {
  border-left: 4px solid var(--usx-color-info);
}
.usx-curtain-banner--warning {
  border-left: 4px solid var(--usx-color-warning);
}
.usx-curtain-banner--critical {
  border-left: 4px solid var(--usx-color-danger);
}
.usx-curtain-banner--success {
  border-left: 4px solid var(--usx-color-success);
}

.curtain-content {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-md);
  flex: 1;
}

.curtain-icon {
  font-size: var(--usx-icon-size-xl);
  flex-shrink: 0;
}

.curtain-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.curtain-title {
  font-size: var(--usx-font-size-base);
  font-weight: 600;
  color: var(--usx-color-on-surface);
}

.curtain-msg {
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface-muted);
}

.curtain-action-btn {
  padding: var(--usx-spacing-xs) var(--usx-spacing-md);
  background: var(--usx-color-primary);
  color: var(--usx-color-on-primary);
  border: none;
  border-radius: var(--usx-radius-sm);
  font-size: var(--usx-font-size-sm);
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
}

.curtain-close-btn {
  background: transparent;
  border: none;
  color: var(--usx-color-on-surface-muted);
  cursor: pointer;
  padding: var(--usx-spacing-xs);
  flex-shrink: 0;
}

.curtain-close-btn:hover {
  color: var(--usx-color-on-surface);
}

.curtain-slide-enter-active,
.curtain-slide-leave-active {
  transition: all 250ms cubic-bezier(0.4, 0, 0.2, 1);
}

.curtain-slide-enter-from,
.curtain-slide-leave-to {
  opacity: 0;
  transform: translateY(-12px);
}
</style>
