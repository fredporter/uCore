<template>
  <StoryWizard v-model="step" :steps="steps" inline :allow-jump="!!question && !submission"
    :busy="busy" :next-disabled="nextDisabled" :finish-label="quick ? 'Start mission story' : 'Create mission and Binder'"
    @finish="finish">
    <template #step-0>
      <label class="intake-field">Research question or objective
        <textarea v-model.trim="question" maxlength="500" :disabled="Boolean(submission)" rows="3" placeholder="What do you want to know?" />
      </label>
    </template>
    <template #step-1>
      <button type="button" class="usx-btn" :disabled="busy" @click="searchLocal">
        <UIcon name="folder_open" /> Search Vault and Knowledge
      </button>
      <p v-if="local.length === 0 && localChecked">No local matches.</p>
      <details @toggle="showSavedJobs">
        <summary>Saved research jobs</summary>
        <p v-if="jobs === null">{{ busy ? "Loading saved research jobs…" : "Saved research jobs unavailable." }}</p>
        <p v-else-if="!jobs.length">No saved research jobs.</p>
        <ul v-else><li v-for="job in jobs" :key="job.id">{{ job.url }} · {{ job.state }}</li></ul>
      </details>
      <ul v-if="local.length"><li v-for="(item, index) in local" :key="index"><strong>{{ item.title }}</strong><p>{{ item.description }}</p></li></ul>
    </template>
    <template #step-2>
      <button type="button" class="usx-btn" :disabled="busy" @click="searchOnline">
        <UIcon name="public" /> Search online
      </button>
      <p v-if="online.length === 0 && onlineChecked">No online matches.</p>
      <ul v-if="online.length"><li v-for="(item, index) in online" :key="index"><strong>{{ item.title }}</strong><p>{{ item.description }}</p></li></ul>
    </template>
    <template #step-3>
      <div class="intake-fields">
        <label class="intake-field">Mission title <input v-model.trim="title" maxlength="500" :disabled="Boolean(submission)" /></label>
        <label class="intake-field">What should the mission deliver? <textarea v-model.trim="outcome" rows="2" :disabled="Boolean(submission)" /></label>
        <label class="intake-field">Tasks, one per line <textarea v-model="taskLines" rows="4" :disabled="Boolean(submission)" /></label>
      </div>
    </template>
    <template #step-4>
      <p v-if="!outcome">Add the mission outcome in Plan the mission before creating the Binder.</p>
      <dl class="intake-review">
        <dt>Mission and Binder</dt><dd>{{ title || question }}</dd>
        <dt>Tasks</dt><dd>{{ taskTitles.length }}</dd>
        <dt>Research matches</dt><dd>{{ local.length }} local · {{ online.length }} online</dd>
      </dl>
      <label v-if="taskTitles.length" class="intake-field">Task due date (optional)
        <input v-model="due" type="date" :disabled="Boolean(submission)" />
      </label>
    </template>
  </StoryWizard>
  <p v-if="error" role="alert">{{ error }}</p>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import StoryWizard from "../../../skills/organisms/StoryWizard.vue";
import UIcon from "../../../skills/atoms/UIcon.vue";
import { UCORE_BASE } from "../../../api/base";
import { ucoreApi } from "../../../api/client";
import { listResearchJobs, searchResearch, type ResearchJob } from "../../browserui/ApiBridge";
import { useWorkflowStore } from "../../../stores/workflow";

const props = defineProps<{ quick?: boolean; initialQuestion?: string }>();
const emit = defineEmits<{ continue: []; created: [binder: string] }>();
const wf = useWorkflowStore();
const question = ref(props.initialQuestion ?? "");
const title = ref("");
const outcome = ref("");
const taskLines = ref("");
const due = ref("");
const step = ref(0);
const busy = ref(false);
const error = ref("");
type Match = { title: string; description: string; url?: string };
const local = ref<Match[]>([]);
const online = ref<Match[]>([]);
const localChecked = ref(false);
const onlineChecked = ref(false);
const jobs = ref<ResearchJob[] | null>(null);
const taskTitles = computed(() => taskLines.value.split("\n").map(line => line.trim()).filter(Boolean));
const submission = ref<{ binder: string; binderCreated: boolean; mission: string; intakeId: string; tasksCreated: number }>();
const steps = computed(() => {
  const first = { title: "What do you want to know?" };
  if (props.quick) return [first];
  return [
    first,
    { title: "What’s here locally?", subtitle: "Search your Vault and Knowledge or continue to the next step." },
    { title: "Enhance online", subtitle: "Send the question to online search only if you choose to search." },
    { title: "Plan the mission" },
    { title: "Create and schedule" },
  ];
});
const nextDisabled = computed(() => !question.value || (step.value >= 3 && !outcome.value));

watch(question, () => {
  local.value = [];
  online.value = [];
  localChecked.value = false;
  onlineChecked.value = false;
});
watch(step, (value) => {
  error.value = "";
  if (value === 3 && !title.value) title.value = question.value;
});
watch(() => props.quick, (quick) => { if (!quick && question.value) step.value = 1; });

async function run(action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try { await action(); }
  catch (failure) { error.value = failure instanceof Error ? failure.message : "The operation failed."; }
  finally { busy.value = false; }
}

function searchLocal() {
  return run(async () => {
    const response = await ucoreApi.knowledge.search(question.value);
    if (!response.ok) throw new Error("Local search is unavailable.");
    const data = response.data as { results?: Record<string, string>[]; items?: Record<string, string>[] };
    local.value = (data.results || data.items || []).slice(0, 8).map(item => ({
      title: item.title || item.filename || item.path || "Knowledge note",
      description: item.snippet || item.description || item.path || "",
    }));
    localChecked.value = true;
  });
}

function showSavedJobs(event: Event) {
  if (!(event.target as HTMLDetailsElement).open || jobs.value !== null) return;
  return run(async () => { jobs.value = await listResearchJobs(undefined, wf.activeBinderId || undefined); });
}

function searchOnline() {
  return run(async () => {
    online.value = (await searchResearch(question.value)).slice(0, 8);
    onlineChecked.value = true;
  });
}

async function create(path: string, body: object) {
  const response = await fetch(`${UCORE_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(15000),
  });
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || `Could not save (${response.status}).`);
  return payload;
}

function finish() {
  if (props.quick) { emit("continue"); return; }
  if (nextDisabled.value || !outcome.value) return;
  return run(async () => {
    const name = title.value || question.value;
    if (!submission.value) {
      const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 48) || "mission";
      submission.value = { binder: `${slug}-${crypto.randomUUID().slice(0, 8)}`, binderCreated: false, mission: "", intakeId: crypto.randomUUID(), tasksCreated: 0 };
    }
    const progress = submission.value;
    if (!progress.binderCreated) {
      const findings = [...local.value, ...online.value].map(item =>
        `- ${item.title}${item.url ? ` (${item.url})` : ""}${item.description ? ` — ${item.description}` : ""}`);
      const brief = [outcome.value, `## Question\n${question.value}`, findings.length ? `## Research matches\n${findings.join("\n")}` : ""]
        .filter(Boolean).join("\n\n");
      const binder = {
        id: progress.binder, title: name, outcome: brief, document_type: "Mission plan", plan_from_requirements: true,
        requirements: (taskTitles.value.length ? taskTitles.value : [outcome.value]).map((task, index) => ({
          id: `REQ-${index + 1}`, title: task, description: task, status: "pending",
        })),
      };
      try {
        await create("/api/binder/create", binder);
      } catch (failure) {
        const existing = await fetch(`${UCORE_BASE}/api/binder/${encodeURIComponent(progress.binder)}`, {
          signal: AbortSignal.timeout(8000),
        }).then(res => res.ok ? res.json() : null).catch(() => null);
        if (existing?.binder?.metadata?.title !== name || !existing.binder.brief.includes(brief)) throw failure;
      }
      progress.binderCreated = true;
    }
    if (!progress.mission) {
      const { mission } = await create("/api/workflow/missions", { title: name, binder: progress.binder, intake_id: progress.intakeId });
      progress.mission = mission.id;
    }
    while (progress.tasksCreated < taskTitles.value.length) {
      await create("/api/workflow/tasks", {
        title: taskTitles.value[progress.tasksCreated], binder: progress.binder,
        mission: progress.mission, board: "inbox", due: due.value, intake_position: progress.tasksCreated,
      });
      progress.tasksCreated++;
    }
    await wf.fetchAll();
    wf.selectMission(progress.mission);
    emit("created", progress.binder);
  });
}
</script>

<style scoped>
.intake-fields, .intake-field { display: grid; gap: var(--usx-spacing-sm); min-width: 0; }
.intake-field :is(input, textarea) { width: 100%; min-width: 0; box-sizing: border-box; }
.intake-field :is(input, textarea):focus { box-shadow: none; }
.intake-field :is(input, textarea):focus-visible {
  border-color: transparent;
  outline: var(--usx-border-width-thick) solid var(--usx-color-primary);
  outline-offset: calc(-1 * var(--usx-border-width-thick));
}
.intake-review { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: var(--usx-spacing-sm); overflow-wrap: anywhere; }
dd { margin: 0; }
</style>
