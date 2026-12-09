<template>
  <section class="workflow-lists" aria-label="Task lists">
    <header><h2>Lists</h2><div class="list-actions">
      <button class="usx-btn" @click="wf.setTab('queue')"><UIcon name="pending_actions" /> Queue</button>
      <button class="usx-btn" @click="wf.setTab('feeds')"><UIcon name="rss_feed" /> Feeds</button>
    </div></header>
    <SystemCatalogue default-view="list" v-model:query="query" :items="items" view-label="List display" filter-label="Filter lists"
      empty-message="No lists match your filter." @select="openList" />
    <form class="list-actions" @submit.prevent="create">
      <input v-model.trim="newList" class="usx-input" aria-label="New list name" placeholder="New list name" required />
      <button class="usx-btn" type="submit" :disabled="busy || !newList"><UIcon name="add" /> Create list</button>
    </form>
    <p v-if="error" role="alert">{{ error }}</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import SystemCatalogue from "../../system/SystemCatalogue.vue";
import UIcon from "../../../skills/atoms/UIcon.vue";
import { useWorkflowStore } from "../../../stores/workflow";

const wf = useWorkflowStore();
const query = ref("");
const newList = ref("");
const busy = ref(false);
const error = ref("");
const items = computed(() => {
  const counts = new Map<string, number>();
  for (const task of wf.tasks) counts.set(task.board, (counts.get(task.board) ?? 0) + 1);
  const filter = query.value.trim().toLowerCase();
  return wf.taskLists.filter(name => name.toLowerCase().includes(filter)).map(name => {
    const count = counts.get(name) ?? 0;
    return { id: name, title: name, description: `${count} ${count === 1 ? "task" : "tasks"}`, icon: "list_alt" };
  });
});

onMounted(async () => {
  try { await wf.fetchLists(); }
  catch (failure) { error.value = failure instanceof Error ? failure.message : "Could not load lists."; }
});

function openList(name: string) {
  wf.selectMission("");
  wf.showList(name);
}

async function create() {
  if (!newList.value || busy.value) return;
  error.value = "";
  busy.value = true;
  try {
    await wf.createList(newList.value);
    wf.activeMissionId = "";
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : "Could not create list.";
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.workflow-lists { display: grid; gap: var(--usx-spacing-md); min-width: 0; padding: 0; }
header, .list-actions { display: flex; flex-wrap: wrap; align-items: center; gap: var(--usx-spacing-sm); }
header { justify-content: space-between; }
h2, .list-actions :is(input, button) { margin: 0; }
.list-actions input { min-width: 0; max-width: 100%; }
</style>
