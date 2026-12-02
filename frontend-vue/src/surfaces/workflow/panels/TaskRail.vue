<template>
  <nav class="task-rail" aria-label="Tasks in this location">
    <header class="task-rail__header">
      <p class="task-rail__kicker">{{ scope }}</p>
      <div class="task-rail__title">
        <h2>Tasks</h2>
        <span>{{ completed }} of {{ wf.relatedTasks.length }} done</span>
      </div>
    </header>

    <ul class="task-rail__list">
      <li v-for="task in wf.relatedTasks" :key="task.id" class="task-rail__item">
        <button
          type="button"
          class="usx-btn task-rail__card"
          :class="{ 'task-rail__card--active': task.id === wf.selectedTask?.id }"
          :aria-current="task.id === wf.selectedTask?.id ? 'true' : undefined"
          @click="wf.openTask(task)"
        >
          <span class="task-rail__row">
            <UIcon :name="task.status === 'completed' ? 'check_circle' : 'radio_button_unchecked'" aria-hidden="true" />
            <strong>{{ task.title }}</strong>
            <UBadge :type="badgeType(task.status)" size="sm">{{ formatStatus(task.status) }}</UBadge>
          </span>
          <span v-if="wf.evidenceLine(task.id)" class="task-rail__evidence">{{ wf.evidenceLine(task.id) }}</span>
          <span v-else class="task-rail__meta">{{ task.priority }} · {{ task.board }}</span>
        </button>

        <div v-if="task.id === wf.selectedTask?.id" class="task-rail__active">
          <p v-if="missionTitle" class="task-rail__mission">Mission: {{ missionTitle }}</p>
          <div class="task-rail__actions">
            <button type="button" class="usx-btn" @click="wf.setDeskPane('evidence')">
              <UIcon name="history" aria-hidden="true" /> Trail
            </button>
            <button type="button" class="usx-btn" @click="wf.toggleDeskThread(true)">
              <UIcon name="forum" aria-hidden="true" /> Delegator
            </button>
          </div>
        </div>
      </li>
    </ul>

    <p v-if="!wf.relatedTasks.length" class="task-rail__empty">
      No tasks in this location yet.
    </p>
  </nav>
</template>

<script setup lang="ts">
import { computed, onMounted, watch } from "vue";
import UBadge from "../../../skills/atoms/UBadge.vue";
import UIcon from "../../../skills/atoms/UIcon.vue";
import { useWorkflowStore } from "../../../stores/workflow";

const wf = useWorkflowStore();

const completed = computed(() => wf.relatedTasks.filter(task => task.status === "completed").length);
const scope = computed(() => {
  const binder = wf.binders.find(item => item.id === wf.activeBinderId);
  if (binder?.title) return binder.title;
  if (wf.activeList) return wf.activeList;
  if (wf.activeMissionId) return "Mission";
  return "All tasks";
});
const missionTitle = computed(() =>
  wf.missions.find(mission => mission.id === wf.selectedTask?.mission)?.title || "",
);

const STATUS_LABELS: Record<string, string> = {
  todo: "To do",
  "in-progress": "In progress",
  review: "Review",
  blocked: "Blocked",
  completed: "Done",
};

function formatStatus(status: string): string {
  return STATUS_LABELS[status] || status.replaceAll("-", " ");
}

function badgeType(status: string): "success" | "warning" | "error" | "info" {
  if (status === "completed") return "success";
  if (status === "blocked") return "error";
  if (status === "in-progress" || status === "review") return "warning";
  return "info";
}

onMounted(() => { void wf.fetchEvidenceSummary(); });
watch(() => wf.relatedTasks.map(task => task.id).join(","), () => { void wf.fetchEvidenceSummary(); });
</script>

<style scoped>
.task-rail {
  display: grid;
  align-content: start;
  gap: var(--usx-spacing-sm);
  min-width: 0;
  height: 100%;
  padding: var(--usx-spacing-sm);
  border-right: var(--usx-border-width) solid var(--usx-color-border);
  overflow-y: auto;
}

.task-rail__header { display: grid; gap: 2px; padding: 0 var(--usx-spacing-xs) var(--usx-spacing-sm); }
.task-rail__kicker { margin: 0; color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); text-transform: uppercase; letter-spacing: 0.08em; }
.task-rail__title { display: flex; align-items: baseline; justify-content: space-between; gap: var(--usx-spacing-sm); }
.task-rail__title h2 { margin: 0; font-size: var(--usx-font-size-base); }
.task-rail__title span { color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }

.task-rail__list { display: grid; gap: 2px; margin: 0; padding: 0; list-style: none; }
.task-rail__item { display: grid; gap: 2px; min-width: 0; }

.task-rail__card { display: grid; gap: 2px; width: 100%; min-width: 0; padding: var(--usx-spacing-xs) var(--usx-spacing-sm); border: 0; border-radius: var(--usx-radius-sm); background: transparent; text-align: left; }
.task-rail__card:hover { background: var(--usx-color-surface-variant); }
.task-rail__card--active { background: var(--usx-color-surface-variant); }
.task-rail__row { display: flex; align-items: center; gap: var(--usx-spacing-xs); min-width: 0; }
.task-rail__row strong { flex: 1; overflow: hidden; font-size: var(--usx-font-size-sm); font-weight: var(--usx-font-weight-medium); text-overflow: ellipsis; white-space: nowrap; }
.task-rail__evidence,
.task-rail__meta { overflow: hidden; padding-left: calc(var(--usx-spacing-md) + 4px); color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); text-overflow: ellipsis; white-space: nowrap; }

.task-rail__active { display: grid; gap: var(--usx-spacing-xs); padding: var(--usx-spacing-xs) var(--usx-spacing-sm) var(--usx-spacing-sm); }
.task-rail__mission { margin: 0; color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-xs); }
.task-rail__actions { display: flex; flex-wrap: wrap; gap: var(--usx-spacing-xs); }
.task-rail__actions .usx-btn { font-size: var(--usx-font-size-xs); }

.task-rail__empty { margin: 0; padding: var(--usx-spacing-sm); color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-sm); }
</style>
