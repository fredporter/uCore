<template>
  <section class="task-list-catalogue" aria-label="Tasks">
    <header>
      <h2>{{ heading }}</h2>
      <div class="task-list-actions">
        <button class="usx-btn" @click="showLists"><UIcon name="list_alt" /> All lists</button>
        <button class="usx-btn" :aria-pressed="showBoard" @click="showBoard = !showBoard">
          <UIcon name="view_kanban" /> {{ showBoard ? "Catalogue" : "Task board" }}
        </button>
      </div>
    </header>
    <TasksPanel v-if="showBoard" />
    <template v-else>
      <SystemCatalogue default-view="list" v-model:query="query" :items="items" view-label="Task display" filter-label="Filter tasks"
        :empty-message="query.trim() ? 'No tasks match your filter.' : 'No tasks in this list yet.'"
        @select="openTask" />
      <form class="task-list-actions" @submit.prevent="create">
        <input v-model.trim="title" class="usx-input" aria-label="New task name" placeholder="New task name" required />
        <button class="usx-btn" type="submit" :disabled="busy || !title"><UIcon name="add" /> Create task</button>
      </form>
      <p v-if="error" role="alert">{{ error }}</p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from "vue";
import SystemCatalogue from "../../system/SystemCatalogue.vue";
import UIcon from "../../../skills/atoms/UIcon.vue";
import { useWorkflowStore } from "../../../stores/workflow";

const TasksPanel = defineAsyncComponent(() => import("./TasksPanel.vue"));
const wf = useWorkflowStore();
const query = ref("");
const title = ref("");
const error = ref("");
const busy = ref(false);
const showBoard = ref(false);
const heading = computed(() => wf.missions.find(item => item.id === wf.activeMissionId)?.title
  || wf.binders.find(item => item.id === wf.activeBinderId)?.title || wf.activeList || "Tasks");
const items = computed(() => {
  const filter = query.value.trim().toLowerCase();
  return wf.orderedContextTasks.filter(task => !filter
    || [task.title, task.description, task.status].some(value => value.toLowerCase().includes(filter)))
    .map(task => ({
      id: task.id,
      title: task.title,
      description: [task.status.replaceAll("_", " "), task.due && `Due ${task.due}`, task.description].filter(Boolean).join(" · "),
      icon: task.status === "completed" ? "task_alt" : "checklist",
    }));
});

watch(() => [wf.activeList, wf.activeBinderId, wf.activeMissionId], () => {
  showBoard.value = false;
  query.value = "";
});

function showLists() {
  wf.selectMission("");
  wf.showList();
}

function openTask(id: string) {
  const task = wf.orderedContextTasks.find(item => item.id === id);
  if (task) wf.openTask(task);
}

async function create() {
  if (!title.value || busy.value) return;
  busy.value = true;
  error.value = "";
  try { await wf.createTask(title.value); }
  catch (failure) { error.value = failure instanceof Error ? failure.message : "Could not create task."; }
  finally { busy.value = false; }
}
</script>

<style scoped>
.task-list-catalogue { display: grid; gap: var(--usx-spacing-md); padding: 0; min-width: 0; }
header, .task-list-actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--usx-spacing-sm); }
header { justify-content: space-between; }
h2, .task-list-actions :is(input, button) { margin: 0; }
.task-list-actions input { min-width: 0; max-width: 100%; }
</style>
