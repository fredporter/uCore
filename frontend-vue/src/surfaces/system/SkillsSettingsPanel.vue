<template>
  <section class="skills-settings" aria-labelledby="skills-settings">
    <h3 id="skills-settings">Skills</h3>
    <SystemCatalogue v-model:query="query" :items="catalogueItems" :selected-id="selectedId"
      filter-label="Filter skills" view-label="Skills view" empty-message="No skills match your filter."
      :unavailable="loading || !!error || !skills.length" @select="showSkill" />
    <p v-if="loading" role="status">Loading skills…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!skills.length">No skills registered.</p>
    <section v-else-if="selectedSkill" class="skill-detail" aria-labelledby="skill-detail-title">
      <h4 id="skill-detail-title" ref="detailTitle" tabindex="-1">{{ selectedSkill.name }}</h4>
      <p>{{ selectedSkill.description }}</p>
      <dl>
        <dt>Owner</dt><dd>{{ selectedSkill.owner }}</dd>
        <dt>Category</dt><dd>{{ selectedSkill.category }}</dd>
        <dt>Execution lane</dt><dd>{{ selectedSkill.lane }}</dd>
        <dt>Risk</dt><dd>{{ selectedSkill.risk }}</dd>
        <dt>Lifecycle</dt><dd>{{ selectedSkill.lifecycle }}</dd>
        <dt>Skill confirmation</dt><dd>{{ selectedSkill.requires_confirmation ? "Required" : "Uses category rules" }}</dd>
      </dl>
    </section>
    <details v-if="!workflowOnly" @toggle="loadUsage">
      <summary>Skill usage · Last 30 days</summary>
      <p v-if="usageError" role="alert">{{ usageError }}</p>
      <p v-else-if="usage && !usage.length">No recorded uCore skill runs.</p>
      <ul v-else-if="usage">
        <li v-for="row in usage" :key="row.skill + row.lane">
          {{ skills.find(skill => skill.id === row.skill)?.name || row.skill }} · {{ row.runs }} runs ·
          {{ row.failures }} failed · {{ Math.round(row.duration_ms / 1000) }} s total
        </li>
      </ul>
    </details>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { UCORE_BASE } from "../../api/base";
import SystemCatalogue from "./SystemCatalogue.vue";

const props = defineProps<{ workflowOnly?: boolean }>();

const workflowSkillIds = new Set([
  "ask_vault", "vault_discovery", "vault_sync", "prose_edit",
  "prose_summarise", "summarise_excerpt", "nugget_discover", "nugget_list",
]);

interface Skill {
  id: string;
  name: string;
  description: string;
  category: string;
  owner: string;
  lane: string;
  risk: string;
  lifecycle: string;
  requires_confirmation: boolean;
}

const skills = ref<Skill[]>([]);
const query = ref("");
const selectedId = ref("");
const detailTitle = ref<HTMLElement | null>(null);
const loading = ref(false);
const error = ref("");
const filteredSkills = computed(() => {
  const search = query.value.trim().toLowerCase();
  return skills.value.filter(skill =>
    [skill.name, skill.id, skill.description, skill.category].some(
      value => value.toLowerCase().includes(search),
    ),
  );
});

const catalogueItems = computed(() => filteredSkills.value.map(skill => ({
  id: skill.id,
  title: skill.name,
  description: skill.description,
  icon: "school",
})));

const selectedSkill = computed(() => filteredSkills.value.find(skill => skill.id === selectedId.value));

async function showSkill(id: string) {
  selectedId.value = id;
  await nextTick();
  detailTitle.value?.focus();
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/skills`, {
      signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) throw new Error("Skill catalogue unavailable");
    const data = await response.json();
    if (!Array.isArray(data.skills)) throw new Error("Invalid skill catalogue");
    skills.value = data.skills.filter((skill: Skill) =>
      skill.lane !== "developer" && (!props.workflowOnly || workflowSkillIds.has(skill.id)),
    );
  } catch {
    error.value = "Could not load the skill catalogue. Reload the page to try again.";
  } finally {
    loading.value = false;
  }
}

const usage = ref<{ skill: string; lane: string; runs: number; failures: number; duration_ms: number }[]>();
const usageError = ref("");
async function loadUsage(event: Event) {
  if (!(event.target as HTMLDetailsElement).open) return;
  usageError.value = "";
  try {
    const response = await fetch(`${UCORE_BASE}/api/skills/usage`, { signal: AbortSignal.timeout(8000) });
    if (!response.ok) throw new Error();
    usage.value = (await response.json()).skills;
  } catch {
    usageError.value = "Skill usage is unavailable.";
  }
}

onMounted(load);
</script>

<style scoped>
.skills-settings {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--usx-spacing-sm);
  min-inline-size: 0;
  padding: 0;
}
h3, h4, dd { margin: 0; }
.skill-detail { padding: var(--usx-spacing-md); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md); }
dl {
  display: grid;
  grid-template-columns: minmax(0, max-content) minmax(0, 1fr);
  gap: var(--usx-spacing-xs) var(--usx-spacing-sm);
  overflow-wrap: anywhere;
}
</style>
