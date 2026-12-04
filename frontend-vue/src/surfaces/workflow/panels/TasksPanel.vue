<template>
  <div class="wf-panel">
    <!-- ── Task list / kanban (always visible, shrinks when editor slides in) ── -->
    <div class="wf-panel__main wf-zen-surface">
      <header class="wf-unified-header">
        <div class="wf-unified-header__left">
          <p class="wf-standard-header__kicker">User Workflow</p>
          <div class="wf-unified-header__title-row">
            <h2 class="wf-unified-header__title">Tasks</h2>
            <div class="wf-unified-header__badges">
              <UBadge type="info" size="sm">{{ wf.activeTasks.length }} open</UBadge>
              <UBadge v-if="wf.inProgressCount > 0" type="warning" size="sm">{{ wf.inProgressCount }} in progress</UBadge>
              <UBadge v-if="pendingApprovals.length > 0" type="warning" size="sm">{{ pendingApprovals.length }} approvals</UBadge>
            </div>
          </div>
        </div>

        <div class="wf-unified-header__right" role="toolbar" aria-label="Task views and actions">
          <!-- View switcher segmented group -->
          <div class="wf-segmented-group">
            <button
              type="button"
              class="usx-btn wf-segmented-btn"
              :class="{ 'wf-segmented-btn--active': viewMode === 'kanban' }"
              title="Kanban view"
              @click="viewMode = 'kanban'"
            >
              <UIcon name="view_kanban" />
              <span>Kanban</span>
            </button>
            <button
              type="button"
              class="usx-btn wf-segmented-btn"
              :class="{ 'wf-segmented-btn--active': viewMode === 'list' }"
              title="Task rows"
              @click="viewMode = 'list'"
            >
              <UIcon name="table_rows" />
              <span>Rows</span>
            </button>
          </div>

          <!-- Actions -->
          <div class="wf-header-actions">
            <button
              class="usx-btn usx-btn--secondary"
              :disabled="syncingReminders"
              title="Sync enabled task connections"
              @click="triggerRemindersSync"
            >
              <UIcon :name="syncingReminders ? 'sync' : 'alarm'" :class="{ 'wf-spin': syncingReminders }" />
              <span>{{ syncingReminders ? "Syncing..." : "Sync connections" }}</span>
            </button>
            <button class="usx-btn usx-btn--primary" type="button" @click="newTask">
              <UIcon name="add" /> <span>New Task</span>
            </button>
          </div>
        </div>
      </header>

      <div v-if="syncFeedback" class="wf-state font-mono">
        <UIcon name="info" /> {{ syncFeedback }}
      </div>

      <div v-if="wf.loading" class="wf-state wf-state--busy">
        <UIcon name="sync" /> Loading tasks...
      </div>

      <div v-if="wf.taskError" class="wf-state wf-state--error" role="alert">{{ wf.taskError }} <button class="usx-btn" @click="wf.fetchTasks()">Retry</button></div>
      <div v-if="dragError" class="wf-state wf-state--error" role="alert">
        <UIcon name="error" /> {{ dragError }}
      </div>

      <p v-if="wf.activeMissionId" class="task-scope">Mission: {{ wf.missions.find(mission => mission.id === wf.activeMissionId)?.title }} <button class="usx-btn" @click="wf.selectMission('')">All missions</button></p>
      <div class="task-scope" role="toolbar" aria-label="Task filters">

        <label><span>Binder</span><span class="task-scope__select"><select :value="wf.activeBinderId" @change="wf.showList('', ($event.target as HTMLSelectElement).value)" aria-label="Task binder"><option value="">All binders</option><option v-for="binder in wf.binderChoices" :key="binder.id" :value="binder.id">{{ binder.title || binder.id }}</option></select><UIcon name="expand_more" /></span></label>
        <label><span>Show</span><span class="task-scope__select"><select v-model="completionFilter" aria-label="Task completion"><option value="active">Open</option><option value="done">Done</option><option value="all">All</option></select><UIcon name="expand_more" /></span></label>
        <button class="usx-btn" @click="wf.requestBinderCreation()"><UIcon name="add" /> New Binder</button>
        <span>{{ visibleTasks.length }} tasks · {{ wf.scopedTasks.filter(task => task.status === 'completed').length }} done</span>
      </div>
      <div v-if="wf.binderChoices.length" class="task-destinations" aria-label="Move or copy to a Binder"><span>Move to Binder:</span><button v-for="binder in wf.binderChoices" :key="binder.id" class="usx-btn" @click="wf.showList('',binder.id)" @dragover.prevent @drop.prevent="dropInto($event, { binder: binder.id })">{{ binder.title || binder.id }}</button><small>Hold Option/Alt while dropping to copy.</small></div>

      <section v-if="storyTask" class="surface__panel workflow-task-story" aria-label="Workflow Story Form">
        <StoryWizard
          inline
          :steps="[{ title: storyTitle(storyTask), subtitle: storyTask.title }]"
          :finish-label="needsApproval(storyTask) ? 'Approve action' : storyStatus === 'completed' ? 'Complete task' : 'Resume task'"
          :busy="storyBusy"
          @finish="advanceStory"
        >
          <template #step-0>
            <p>{{ storyTask.description || storyTask.summary || 'Complete the required check before advancing this task.' }}</p>
            <div class="workflow-task-story__actions">
              <button class="usx-btn" @click="wf.openTask(storyTask)"><UIcon name="description" /> Open task</button>
              <RouterLink class="usx-btn" to="/system?tab=preferences"><UIcon name="settings" /> System Settings</RouterLink>
              <RouterLink v-if="preferences.advancedView" class="usx-btn" to="/system?tab=pages"><UIcon name="dashboard" /> System Pages</RouterLink>
              <RouterLink v-if="preferences.advancedView" class="usx-btn" to="/system?tab=preferences"><UIcon name="admin_panel_settings" /> Settings</RouterLink>
              <button v-if="needsApproval(storyTask)" class="usx-btn" :disabled="storyBusy" @click="advanceStory(false)"><UIcon name="close" /> Reject action</button>
              <button class="usx-btn" :disabled="storyBusy" @click="storyTask = null"><UIcon name="close" /> Close form</button>
            </div>
            <p v-if="storyError" role="alert">{{ storyError }}</p>
          </template>
        </StoryWizard>
      </section>

      <div v-if="viewMode === 'list'" class="task-list">
        <section v-for="group in taskGroups" :key="group.name" class="task-group" @dragover.prevent @drop.prevent="dropInto($event, { group: group.name === 'Ungrouped' ? '' : group.name })">
          <h3>{{ group.name }} <small>{{ group.tasks.length }}</small></h3>
          <p v-if="!group.tasks.length">Drop tasks here to group them.</p>
          <div v-for="task in group.tasks" :key="task.id" class="task-list__row" :class="{ 'task-list__row--selected': wf.selectedTask?.id === task.id }"
            draggable="true" @dragstart="wf.startTaskDrag($event, task)">
            <input type="checkbox" :checked="task.status === 'completed'" :aria-label="`Complete ${task.title}`" @change="changeTask(task, { status: task.status === 'completed' ? 'todo' : 'completed' })" />
            <button class="task-list__main usx-btn" @click="openTaskEditor(task)"><span class="task-list__copy"><strong>{{ task.title }}</strong><small>{{ wf.binders.find(binder => binder.id === task.binder)?.title || task.binder || "No Binder" }} · {{ formatStatus(task.status) }}</small></span></button>
            <div class="task-list__controls">
              <select :value="task.status" :aria-label="`Status for ${task.title}`" @change="changeTask(task, { status: ($event.target as HTMLSelectElement).value })"><option v-if="!statuses.includes(task.status)" :value="task.status">{{ formatStatus(task.status) }}</option><option v-for="status in statuses" :key="status" :value="status">{{ formatStatus(status) }}</option></select>
              <select :value="task.binder || ''" :aria-label="`Binder for ${task.title}`" @change="changeTask(task, { binder: ($event.target as HTMLSelectElement).value })"><option value="">No binder</option><option v-for="binder in wf.binderChoices" :key="binder.id" :value="binder.id">{{ binder.title || binder.id }}</option></select>
              <button class="usx-btn" :aria-label="`Group ${task.title}`" @click="groupTask(task)"><UIcon name="workspaces" /></button>
              <button class="usx-btn" :aria-label="`Move ${task.title}`" @click="moveTask(task)"><UIcon name="drive_file_move" /></button>
              <button class="usx-btn" :aria-label="`Copy ${task.title}`" @click="copyTask(task)"><UIcon name="content_copy" /></button>
            </div>
          </div>
        </section>
        <p v-if="!visibleTasks.length" class="wf-state wf-state--empty">No tasks match this view.</p>
      </div>

      <div v-else-if="viewMode === 'kanban'" class="kanban-board">
        <div
          v-for="status in statuses"
          :key="status"
          class="kanban-column"
          @dragover.prevent
          @drop.prevent="dropInto($event, { status })"
        >
          <div
            class="kanban-column-header"
            :class="`kanban-column-header--${status}`"
          >
            <span class="kanban-column-header__label">
              <UIcon :name="columnIcon(status)" />
              {{ formatStatus(status as string) }}
            </span>
            <UBadge type="info" size="sm" circle>{{
              visibleByStatus[status]?.length || 0
            }}</UBadge>
          </div>
          <div class="kanban-cards">
            <div
              v-if="(visibleByStatus[status] || []).length === 0"
              class="kanban-empty"
            >
              No tasks
            </div>
            <div
              v-for="task in visibleByStatus[status] || []"
              :key="task.id"
              class="kanban-card"
              :class="{
                'kanban-card--selected': wf.selectedTask?.id === task.id,
              }"
              draggable="true"
              @dragstart="wf.startTaskDrag($event, task)"
              @click="openTaskEditor(task)"
            >
              <div class="kanban-card-top">
                <button type="button" class="usx-btn kanban-card-title" @click.stop="openTaskEditor(task)">
                  {{ task.title }}
                </button>
                <UBadge v-if="task.priority === 'high'" :type="priorityBadgeType(task.priority)">
                  High priority
                </UBadge>
              </div>
              <p v-if="nextKanbanStep(task)" class="kanban-card-next">
                {{ nextKanbanStep(task) }}
              </p>
              <div v-if="task.binder || task.tags.length" class="kanban-card-pills">
                <span v-if="task.binder" class="task-pill task-pill--board">{{ wf.binders.find(binder => binder.id === task.binder)?.title || task.binder }}</span>
                <span
                  v-for="tag in task.tags"
                  :key="tag"
                  class="task-pill task-pill--tag"
                >
                  {{ tag }}
                </span>
              </div>
              <select
                class="kanban-card-status"
                :aria-label="`Status for ${task.title}`"
                :value="task.status"
                @click.stop
                @change="changeKanbanStatus(task, $event)"
              >
                <option v-for="option in statuses" :key="option" :value="option">
                  {{ formatStatus(option) }}
                </option>
              </select>
            </div>
          </div>
        </div>
      </div>

      <div v-if="pendingApprovals.length" class="wf-approvals">
        <section class="wf-approval-section surface__panel">
          <div class="wf-approval-section__header">
            <div class="wf-approval-section__title">
              <UIcon name="gavel" />
              <h3>Needs approval</h3>
            </div>
            <UBadge type="warning" size="sm">{{ pendingApprovals.length }} Pending</UBadge>
          </div>
          <div class="wf-approval-list">
            <div v-for="task in pendingApprovals" :key="task.id" class="wf-approval-card wf-approval-card--approval">
              <div class="wf-approval-card__main">
                <div class="wf-approval-card__header">
                  <span class="wf-approval-card__badge wf-approval-card__badge--autonomous">Needs approval</span>
                  <span class="wf-approval-card__title">{{ task.title }}</span>
                </div>
                <p class="wf-approval-card__desc">{{ task.description || task.summary || 'Review this action before it runs.' }}</p>
                <div v-if="task.action_type" class="wf-approval-card__meta font-mono">
                  <span>Action: {{ task.action_type }}</span>
                </div>
              </div>
              <div class="wf-approval-card__actions">
                <button
                  type="button"
                  class="usx-btn usx-btn--sm usx-btn--primary"
                  @click="openTaskStory(task)"
                >
                  <UIcon name="auto_stories" /> Review in Story Form
                </button>
              </div>
            </div>
          </div>
        </section>

      </div>

    </div>

    <!-- ── Slide-in code editor panel (from right) ── -->

  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { RouterLink } from "vue-router";
import StoryWizard from "../../../skills/organisms/StoryWizard.vue";
import { useSettingsStore } from "../../../stores/settings";
import UIcon from "../../../skills/atoms/UIcon.vue";
import UBadge from "../../../skills/atoms/UBadge.vue";
import { useWorkflowStore, type WorkflowTask } from "../../../stores/workflow";
import { ucoreApi } from "../../../api/client";
import {
  approveTaskAction,
  syncAppleRemindersInbound,
  syncAppleRemindersOutbound,
  syncTaskReminders,
} from "../../browserui/ApiBridge";

const wf = useWorkflowStore();
const preferences = useSettingsStore();
const storyTask = ref<WorkflowTask | null>(null);
const storyBusy = ref(false);
const storyStatus = ref("in-progress");
const storyError = ref("");
const viewMode = ref<"list" | "kanban">("list");
const statuses = ["todo", "in-progress", "review", "blocked", "completed"];
const dragError = ref<string | null>(null);

// ── Reminders & Autonomy state ────────────────────────────────────
const syncingReminders = ref(false);
const syncingSingleRem = ref(false);
const executingAction = ref(false);
const syncFeedback = ref<string | null>(null);


function needsApproval(task: WorkflowTask) {
  return ["pending", "pending_approval"].includes(task.approval_status || "") ||
    (task.workflowType === "autonomous" && task.status === "in-progress");
}

const pendingApprovals = computed(() => wf.tasks.filter(needsApproval));

const storyTags: Record<string, string> = {
  "visual-check": "Visual check",
  "user-task": "User action required",
  "key-required": "Credential required",
};

function storyTitle(task: WorkflowTask) {
  for (const tag of task.tags ?? []) {
    if (Object.hasOwn(storyTags, tag)) return storyTags[tag];
  }
  if (needsApproval(task)) return "Approval required";
  if (task.status === "blocked") return "Resolve blocker";
  return task.status === "review" ? "Review required" : "";
}

async function openTaskStory(task: WorkflowTask, status = "in-progress") {
  if (storyBusy.value) return;
  storyError.value = "";
  storyTask.value = task;
  storyStatus.value = status;
  await nextTick();
  document.querySelector(".workflow-task-story")?.scrollIntoView({ block: "nearest" });
}

async function advanceStory(approve = true) {
  const task = storyTask.value;
  if (!task || storyBusy.value) return;
  storyBusy.value = true;
  storyError.value = "";
  try {
    if (needsApproval(task)) {
      const result = approve
        ? await ucoreApi.workflow.approveTask(task.id)
        : await ucoreApi.workflow.rejectTask(task.id, "Rejected by user in Story Form");
      if (!result?.ok) throw new Error("Could not update the task approval.");
      await wf.fetchTasks();
    } else {
      await wf.patchTask(task.id, { status: storyStatus.value });
    }
    storyTask.value = null;
  } catch (error) {
    storyError.value = error instanceof Error ? error.message : "Could not advance this task.";
  } finally {
    storyBusy.value = false;
  }
}

const completionFilter = ref("active");
const visibleTasks = computed(() => wf.orderedContextTasks.filter(task => completionFilter.value === "all" || (completionFilter.value === "done" ? task.status === "completed" : !["completed", "superseded", "cancelled", "archived"].includes(task.status))));
const visibleByStatus = computed(() => Object.fromEntries(statuses.map(status => [status, visibleTasks.value.filter(task => task.status === status)])));
const taskGroups = computed(() => [...new Set(visibleTasks.value.map(task => task.group || "Ungrouped"))].map(name => ({ name, tasks: visibleTasks.value.filter(task => (task.group || "Ungrouped") === name) })));

async function newTask() {
  if (!wf.activeBinderId && !wf.activeMissionId) { wf.requestBinderCreation(); return; }
  const title = window.prompt("Task title");
  if (!title?.trim()) return;
  try { await wf.createTask(title.trim()); }
  catch (error) { dragError.value = error instanceof Error ? error.message : "Could not create task"; }
}
function nextKanbanStep(task: WorkflowTask) {
  return task.steps?.find(step => step.status !== "completed")?.title;
}

async function changeKanbanStatus(task: WorkflowTask, event: Event) {
  const control = event.target as HTMLSelectElement;
  const status = control.value;
  control.value = task.status;
  await changeTask(task, { status });
}

async function changeTask(task: WorkflowTask, patch: { status?: string; board?: string; group?: string; binder?: string }) {
  dragError.value = null;
  if (storyTitle(task) && (patch.status === "in-progress" || patch.status === "completed")) {
    await openTaskStory(task, patch.status);
    return;
  }
  try { await wf.patchTask(task.id, patch); }
  catch (error) { dragError.value = error instanceof Error ? error.message : "Could not update task"; }
}
async function groupTask(task: WorkflowTask) {
  const group = window.prompt("Group name (leave empty to ungroup)", task.group || "");
  if (group !== null) await changeTask(task, { group: group.trim() });
}
async function moveTask(task: WorkflowTask) {
  const board = window.prompt("Move to Binder ID", task.binder || "");
  if (board?.trim()) await changeTask(task, { binder: board.trim() });
}
async function copyTask(task: WorkflowTask) {
  const board = window.prompt("Copy to Binder ID", task.binder || "");
  if (!board?.trim()) return;
  try { await wf.duplicateTask(task.id, { binder: board.trim() }); }
  catch (error) { dragError.value = error instanceof Error ? error.message : "Could not copy task"; }
}
async function dropInto(event: DragEvent, destination: { board?: string; binder?: string; group?: string; status?: string }) {
  dragError.value = null;
  try { await wf.dropTask(event, { ...(wf.activeBinderId ? { binder: wf.activeBinderId } : {}), ...destination }); }
  catch (error) { dragError.value = error instanceof Error ? error.message : "Could not move task"; }
}

const STATUS_LABELS: Record<string, string> = {
  todo: "To Do",
  "in-progress": "In Progress",
  review: "Review",
  blocked: "Blocked",
  completed: "Done",
};

function formatStatus(status: string): string {
  return STATUS_LABELS[status] || status;
}

const COLUMN_ICONS: Record<string, string> = {
  todo: "radio_button_unchecked",
  "in-progress": "play_circle",
  review: "rate_review",
  blocked: "block",
};

function columnIcon(status: string): string {
  return COLUMN_ICONS[status] || "circle";
}

function truncate(text: string, maxLength: number): string {
  if (!text) return "";
  if (text.length <= maxLength) return text;
  return text.slice(0, maxLength).trim() + "...";
}

function priorityBadgeType(priority: string): "error" | "warning" | "info" {
  if (priority === "high") return "error";
  if (priority === "medium") return "warning";
  return "info";
}

function openTaskEditor(task: WorkflowTask) {
  if (storyTitle(task)) void openTaskStory(task);
  else wf.openTask(task);
}
function openInEditorTab(task: WorkflowTask) { wf.openTask(task); }

async function triggerRemindersSync() {
  syncingReminders.value = true;
  syncFeedback.value = null;
  try {
    const state = await fetch('/api/connections').then(response => { if (!response.ok) throw new Error('Connections unavailable'); return response.json(); });
    const connections = state.connections.filter((item: any) => item.config.collections.tasks);
    if (!connections.length) { syncFeedback.value = 'Choose Apple or Google lists in Settings → Connections.'; return; }
    const results = [];
    for (const item of connections) {
      const response = await fetch(`/api/connections/${item.id}/sync`, { method: 'POST', headers: { 'Content-Type':'application/json' }, body: '{}' });
      if (!response.ok) throw new Error('Connection sync failed');
      const result = await response.json();
      results.push(`${item.provider}: ${result.state}${result.error ? ' · ' + result.error : ''}`);
    }
    syncFeedback.value = results.join(' · ');
    await wf.fetchTasks();
  } catch (err: any) {
    syncFeedback.value = `Sync error: ${err?.message || "Unknown error"}`;
  } finally {
    syncingReminders.value = false;
    setTimeout(() => {
      syncFeedback.value = null;
    }, 5000);
  }
}

async function handleSyncTaskToReminders(task: WorkflowTask) {
  syncingSingleRem.value = true;
  try {
    await syncTaskReminders(task.id, {
      title: task.title,
      notes: task.description || "",
      due_date: task.due,
      list_name: task.binder || "uDos",
    });
    syncFeedback.value = `Pushed "${task.title}" to Apple Reminders`;
  } catch (err: any) {
    syncFeedback.value = `Reminders sync error: ${err?.message || "Failed"}`;
  } finally {
    syncingSingleRem.value = false;
    setTimeout(() => {
      syncFeedback.value = null;
    }, 5000);
  }
}

async function handleApproveAction(task: WorkflowTask) {
  executingAction.value = true;
  try {
    const res = await approveTaskAction(task.id, true);
    if (res.ok) {
      task.approval_status = "executed";
      syncFeedback.value = `Action executed successfully`;
    } else {
      syncFeedback.value = `Action failed: ${res.error || "Unknown error"}`;
    }
  } catch (err: any) {
    syncFeedback.value = `Action execution error: ${err?.message || "Failed"}`;
  } finally {
    executingAction.value = false;
    setTimeout(() => {
      syncFeedback.value = null;
    }, 5000);
  }
}
</script>

<style scoped>
.workflow-task-story__actions { display: flex; flex-wrap: wrap; gap: var(--usx-spacing-sm); }
.task-scope, .task-destinations { display: flex; flex-wrap: wrap; align-items: center; gap: var(--usx-spacing-sm); padding-block: var(--usx-spacing-sm); }
.task-scope label { display: flex; align-items: center; gap: var(--usx-spacing-xs); }
.task-group { min-height: 4rem; border-top: 1px solid var(--usx-color-border); padding: var(--usx-spacing-sm); }
.task-group h3 { font-size: var(--usx-font-size-base); }
.task-list { container-type: inline-size; }
.task-list__controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--usx-spacing-xs);
  min-width: 0;
}
.task-list__controls select { width: auto; max-width: min(10rem, 100%); }
.task-list__copy { text-align: left; overflow-wrap: anywhere; }
.task-list__copy strong { font-size: var(--usx-font-size-sm); line-height: var(--usx-line-height-tight); }
.task-list__row small, .task-destinations small { color: var(--usx-color-on-surface-muted); }

/* ── Panel layout ───────────────────────────────────────────── */

.wf-panel {
  display: flex;
  flex-direction: row;
  gap: 0;
  min-height: 0;
  flex: 1;
  overflow: hidden;
}

.wf-panel__main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-md);
  overflow-y: auto;
  width: min(100%, 60rem);
  margin: 0 auto;
  padding: clamp(var(--usx-spacing-md), 3vw, var(--usx-spacing-xl));
}

/* ── Task list rows ─────────────────────────────────────────── */

.task-list {
  border: 0;
  border-top: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: 0;
  background: transparent;
  overflow: visible;
}

.task-list__row {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  min-height: 3.25rem;
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  cursor: pointer;
}

.task-list__row:last-child {
  border-bottom: none;
}

.task-list__row:hover {
  background: color-mix(in srgb, var(--usx-color-primary) 5%, transparent);
}

.task-list__row--selected {
  background: color-mix(in srgb, var(--usx-color-primary) 10%, transparent);
}

.task-list__main {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  flex: 1;
  min-width: 0;
}

/* ── Pills row (under task name) ────────────────────────────── */

.kanban-card-pills {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  flex-wrap: wrap;
  margin-top: var(--usx-spacing-xs);
}

.task-pill {
  display: inline-flex;
  align-items: center;
  padding: 1px var(--usx-spacing-xs);
  border-radius: var(--usx-radius-sm);
  font-size: var(--usx-font-size-xs);
  font-weight: var(--usx-font-weight-medium);
  line-height: 1.4;
  white-space: nowrap;
  border: var(--usx-border-width) solid transparent;
}

/* Tags stay out of the card surface until the provider field is qualified. */
.task-pill--tag {
  display: none;
}

/* Neutral pills */
.task-pill--board {
  color: var(--usx-color-on-surface-muted);
  background: transparent;
  padding-inline: 0;
}

.kanban-board {
  --kanban-col-min: calc(var(--usx-touch-min) * 5.5);
  display: grid;
  grid-template-columns: repeat(
    auto-fit,
    minmax(min(100%, var(--kanban-col-min)), 1fr)
  );
  gap: var(--usx-spacing-md);
  align-items: start;
  min-width: 0;
}

.kanban-column {
  background: transparent;
  border-radius: 0;
  border: 0;
  border-top: var(--usx-border-width) solid var(--usx-color-border);
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: calc(var(--usx-touch-min) * 5);
}

.kanban-column-header {
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
  font-weight: var(--usx-font-weight-semibold);
  font-size: var(--usx-font-size-sm);
  border-top-style: solid;
  border-top-width: calc(
    var(--usx-border-width) + var(--usx-border-width-thick)
  );
}

.kanban-column-header__label {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
}

.kanban-column-header--completed {
  border-top-color: var(--usx-color-success);
}
.kanban-column-header--in-progress {
  border-top-color: var(--usx-color-primary);
}
.kanban-column-header--review {
  border-top-color: var(--usx-color-warning);
}
.kanban-column-header--blocked {
  border-top-color: var(--usx-color-danger);
}
.kanban-column-header--todo {
  border-top-color: var(--usx-color-on-surface-muted);
}

.kanban-cards {
  flex: 1;
  padding: var(--usx-spacing-sm) var(--usx-spacing-md) var(--usx-spacing-md);
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-sm);
  min-width: 0;
}

.kanban-empty {
  padding: var(--usx-spacing-lg);
  text-align: center;
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
  font-style: italic;
}

.kanban-card {
  padding: var(--usx-spacing-xs) var(--usx-spacing-sm);
  background: var(--usx-color-surface);
  border-radius: var(--usx-radius-sm);
  border: var(--usx-border-width) solid var(--usx-color-border);
  cursor: pointer;
  min-width: 0;
  transition:
    background var(--usx-transition-fast),
    border-color var(--usx-transition-fast),
    box-shadow var(--usx-transition-fast),
    transform var(--usx-transition-fast);
}

.kanban-card:hover {
  background: color-mix(in srgb, var(--usx-color-primary) 5%, transparent);
}

.kanban-card--selected {
  background: color-mix(in srgb, var(--usx-color-primary) 10%, transparent);
}

.kanban-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
}

.kanban-card-title.usx-btn {
  min-width: 0;
  min-height: var(--usx-touch-min-sm);
  justify-content: flex-start;
  padding: 0;
  text-align: start;
  white-space: normal;
  background: transparent;
  border-color: transparent;
  color: var(--usx-color-on-surface);
  font-weight: var(--usx-font-weight-semibold);
  font-size: var(--usx-font-size-sm);
  line-height: var(--usx-line-height-tight);
  overflow-wrap: anywhere;
}

.kanban-card-next {
  margin: 0;
  color: var(--usx-color-on-surface-muted);
  font-size: var(--usx-font-size-sm);
  overflow-wrap: anywhere;
}

.kanban-card-status {
  max-width: 100%;
  min-height: var(--usx-touch-min);
  margin-top: var(--usx-spacing-xs);
}

@media (max-width: 1100px) {
  .task-list__row {
    padding: var(--usx-spacing-sm) var(--usx-spacing-sm);
  }
}

.wf-spin {
  animation: wf-spin 1s linear infinite;
}

@keyframes wf-spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

/* ── Unified Tasks Header ───────────────────── */

.wf-unified-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-md);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  background: var(--usx-color-surface);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  flex-wrap: wrap;
}

.wf-unified-header__left {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.wf-unified-header__title-row {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
  flex-wrap: wrap;
}

.wf-unified-header__title {
  margin: 0;
  font-size: var(--usx-font-size-lg);
  font-weight: 600;
  color: var(--usx-color-on-surface);
}

.wf-unified-header__badges {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
}

.wf-unified-header__right {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-md);
  flex-wrap: wrap;
}

.wf-segmented-group {
  display: inline-flex;
  align-items: center;
  padding: 2px;
  background: var(--usx-color-surface-variant);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  gap: 2px;
}

.wf-segmented-btn {
  display: inline-flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  padding: 0.25rem 0.6rem;
  font-size: var(--usx-font-size-xs);
  font-weight: 500;
  border: none;
  border-radius: var(--usx-radius-sm);
  background: transparent;
  color: var(--usx-color-on-surface-muted);
  cursor: pointer;
  transition: all 0.15s ease;
}

.wf-segmented-btn:hover {
  color: var(--usx-color-on-surface);
  background: color-mix(in srgb, var(--usx-color-surface) 60%, transparent);
}

.wf-segmented-btn--active {
  background: var(--usx-color-surface);
  color: var(--usx-color-primary);
  font-weight: 600;
  box-shadow: 0 1px 2px color-mix(in srgb, var(--usx-color-scrim) 8%, transparent);
}

.wf-header-actions {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
}

/* ── Task approvals ─────────────────────── */

.wf-approvals {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-lg);
  padding: var(--usx-spacing-md);
  overflow-y: auto;
}

.wf-approval-section {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-md);
  padding: var(--usx-spacing-md);
  border-radius: var(--usx-radius-lg);
  border: var(--usx-border-width) solid var(--usx-color-border);
  background: var(--usx-color-surface);
}

.wf-approval-section__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--usx-spacing-sm);
  border-bottom: var(--usx-border-width) solid var(--usx-color-border);
  padding-bottom: var(--usx-spacing-xs);
}

.wf-approval-section__title {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
}

.wf-approval-section__title h3 {
  margin: 0;
  font-size: var(--usx-font-size-base);
  font-weight: 600;
  color: var(--usx-color-on-surface);
}

.wf-approval-list {
  display: flex;
  flex-direction: column;
  gap: var(--usx-spacing-sm);
}

.wf-approval-card {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--usx-spacing-md);
  padding: var(--usx-spacing-sm) var(--usx-spacing-md);
  border: var(--usx-border-width) solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  background: var(--usx-color-surface-variant);
  transition: border-color 0.15s ease;
}

.wf-approval-card:hover {
  border-color: var(--usx-color-primary);
}

.wf-approval-card--approval {
  border-left: 3px solid var(--usx-color-warning);
}

.wf-approval-card__main {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  flex: 1;
  min-width: 0;
}

.wf-approval-card__header {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  flex-wrap: wrap;
}

.wf-approval-card__badge {
  display: inline-flex;
  align-items: center;
  gap: 0.2rem;
  font-size: 0.7rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  padding: 0.1rem 0.4rem;
  border-radius: var(--usx-radius-sm);
}

.wf-approval-card__badge--autonomous {
  background: color-mix(in srgb, var(--usx-color-warning) 15%, transparent);
  color: var(--usx-color-warning);
}

.wf-approval-card__title {
  font-weight: 600;
  font-size: var(--usx-font-size-sm);
  color: var(--usx-color-on-surface);
}

.wf-approval-card__desc {
  margin: 0.15rem 0 0 0;
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
  line-height: 1.4;
  word-break: break-word;
}

.wf-approval-card__meta {
  font-size: var(--usx-font-size-xs);
  color: var(--usx-color-on-surface-muted);
  margin-top: 0.2rem;
}

.wf-approval-card__actions {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-xs);
  flex-shrink: 0;
}

</style>

<style scoped>
.task-scope { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; min-height: 44px; padding: 6px 0; box-sizing: border-box; white-space: nowrap; font-family: var(--usx-font-family-sans, Inter, sans-serif); font-size: var(--usx-font-size-sm); line-height: 1; }
.task-scope > * { flex: 0 0 auto; margin: 0; }
.task-scope label { display: inline-flex; align-items: center; gap: 6px; min-height: 0; height: 32px; padding: 0; margin: 0; font: inherit; color: var(--usx-color-on-surface-muted); }
.task-scope__select { display: inline-flex; position: relative; align-items: center; height: 32px; }
.task-scope select { appearance: none; box-sizing: border-box; width: auto; max-width: 9rem; height: 32px; min-height: 32px; margin: 0; padding: 0 26px 0 8px; border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-sm); background: var(--usx-color-surface); color: var(--usx-color-on-surface); box-shadow: none; font: inherit; line-height: normal; }
.task-scope__select :deep(.u-icon) { position: absolute; right: 5px; width: 16px; height: 16px; font-size: 16px; line-height: 1; pointer-events: none; }
.task-scope .usx-btn { display: inline-flex; align-items: center; justify-content: center; gap: 4px; box-sizing: border-box; height: 32px; min-height: 32px; margin: 0; padding: 0 8px; border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-sm); background: transparent; box-shadow: none; font: inherit; line-height: 1; }
.task-scope .usx-btn :deep(.u-icon) { width: 18px; height: 18px; font-size: 18px; line-height: 1; }
.task-scope select:focus-visible, .task-scope .usx-btn:focus-visible { outline: 2px solid var(--usx-color-primary); outline-offset: -2px; }
.task-scope > span { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }

/* Compact action row: shared dimensions prevent global button defaults adding height. */
.wf-unified-header__right { flex-wrap: wrap; gap: var(--usx-spacing-xs); max-width: 100%; min-width: 0; padding-block: 2px; }
.wf-segmented-group, .wf-unified-header__right .wf-header-actions { flex-wrap: wrap; max-width: 100%; gap: 4px; }
.wf-segmented-group { padding: 0; border: 0; background: transparent; }
.wf-unified-header__right button { display: inline-flex; align-items: center; justify-content: center; gap: 4px; box-sizing: border-box; height: 36px; min-height: 36px; margin: 0; padding: 0 8px; font-size: var(--usx-font-size-sm); line-height: 1; white-space: nowrap; }
.wf-unified-header__right :deep(.u-icon) { font-size: 20px; width: 20px; height: 20px; line-height: 1; }
</style>
