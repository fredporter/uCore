<template>
  <section class="skills-settings" aria-labelledby="skills-settings">
    <header>
      <h3 id="skills-settings">Skills</h3>
      <button type="button" class="usx-btn" :disabled="loading" @click="load">
        <UIcon name="refresh" aria-hidden="true" /> Refresh
      </button>
    </header>
    <p v-if="loading" role="status">Loading skills…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!skills.length">No skills registered.</p>
    <template v-else>
      <label>
        Filter skills
        <input v-model="query" class="usx-input" type="search" />
      </label>
      <p v-if="!filteredSkills.length">No skills match your filter.</p>
      <details v-for="skill in filteredSkills" :key="skill.id">
        <summary>{{ skill.name }}</summary>
        <p>{{ skill.description }}</p>
        <dl>
          <dt>Owner</dt><dd>{{ skill.owner }}</dd>
          <dt>Category</dt><dd>{{ skill.category }}</dd>
          <dt>Execution lane</dt><dd>{{ skill.lane }}</dd>
          <dt>Risk</dt><dd>{{ skill.risk }}</dd>
          <dt>Lifecycle</dt><dd>{{ skill.lifecycle }}</dd>
          <dt>Skill confirmation</dt><dd>{{ skill.requires_confirmation ? "Required" : "Uses category rules" }}</dd>
        </dl>
      </details>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { UCORE_BASE } from "../../api/base";
import UIcon from "../../skills/atoms/UIcon.vue";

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
    skills.value = data.skills;
  } catch {
    error.value = "Could not load the skill catalogue. Try refreshing.";
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<style scoped>
.skills-settings { display: grid; gap: var(--usx-spacing-sm); }
header { display: flex; align-items: center; justify-content: space-between; gap: var(--usx-spacing-sm); }
header h3, header .usx-btn, dd { margin: 0; }
label { display: grid; gap: var(--usx-spacing-xs); }
details { border-top: 1px solid var(--usx-color-border); padding-block: var(--usx-spacing-sm); }
summary { cursor: pointer; }
dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: var(--usx-spacing-xs) var(--usx-spacing-sm); }
dd { overflow-wrap: anywhere; }
</style>
