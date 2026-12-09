<template>
  <section class="skills-settings" aria-labelledby="skills-settings">
    <header class="catalogue-heading">
      <h3 id="skills-settings">Skills</h3>
      <div class="catalogue-actions" role="group" aria-label="Skills view">
        <button type="button" class="usx-btn" :class="{ 'usx-btn--primary': view === 'cards' }" :aria-pressed="view === 'cards'" @click="view = 'cards'">
          <UIcon name="grid_view" aria-hidden="true" /> Cards
        </button>
        <button type="button" class="usx-btn" :class="{ 'usx-btn--primary': view === 'list' }" :aria-pressed="view === 'list'" @click="view = 'list'">
          <UIcon name="view_list" aria-hidden="true" /> List
        </button>
      </div>
    </header>
    <p v-if="loading" role="status">Loading skills…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!skills.length">No skills registered.</p>
    <template v-else>
      <input v-model="query" class="usx-input catalogue-filter" type="search"
        aria-label="Filter skills" placeholder="Filter skills..." />
      <p v-if="!filteredSkills.length">No skills match your filter.</p>
      <ul v-else role="list" class="catalogue" :class="`catalogue--${view}`">
        <li v-for="skill in filteredSkills" :key="skill.id">
          <button type="button" class="catalogue-card usx-btn"
            :aria-pressed="selectedSkill?.id === skill.id" @click="showSkill(skill.id)">
            <UIcon class="catalogue-card-icon" name="school" size="1.25em" aria-hidden="true" />
            <span class="catalogue-card-copy">
              <strong>{{ skill.name }}</strong>
              <span class="catalogue-card-description">{{ skill.description }}</span>
            </span>
          </button>
        </li>
      </ul>
      <section v-if="selectedSkill" class="skill-detail" aria-labelledby="skill-detail-title">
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
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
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
const view = ref<"cards" | "list">("cards");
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
    skills.value = data.skills;
  } catch {
    error.value = "Could not load the skill catalogue. Reload the page to try again.";
  } finally {
    loading.value = false;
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
.catalogue-heading, .catalogue-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--usx-spacing-sm);
}
.catalogue-heading { justify-content: space-between; }
h3, h4, .catalogue-actions .usx-btn, dd { margin: 0; }
.catalogue-filter { box-sizing: border-box; inline-size: 100%; min-inline-size: 0; }
.catalogue {
  display: grid;
  gap: var(--usx-spacing-sm);
  grid-template-columns: minmax(0, 1fr);
  min-inline-size: 0;
  list-style: none;
  padding: 0;
  margin: 0;
}
.catalogue > li { min-inline-size: 0; list-style: none; margin: 0; }
.catalogue--cards {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 14rem), 1fr));
  grid-auto-rows: 1fr;
}
.catalogue-card.usx-btn {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--usx-spacing-xs);
  align-content: start;
  align-items: start;
  justify-items: stretch;
  box-sizing: border-box;
  inline-size: 100%;
  min-inline-size: 0;
  block-size: 100%;
  line-height: 1.5;
  margin: 0;
  padding: var(--usx-spacing-md);
  background: var(--usx-color-surface);
  border: 1px solid var(--usx-color-border);
  border-radius: var(--usx-radius-md);
  text-align: start;
  white-space: normal;
  overflow-wrap: anywhere;
}
.catalogue-card:is(:hover, [aria-pressed="true"]) { border-color: var(--usx-color-primary); }
.skills-settings :is(.usx-input, .usx-btn):focus {
  box-shadow: none;
}
.skills-settings :is(.usx-input, .usx-btn):focus-visible {
  border-color: transparent;
  outline: var(--usx-border-width-thick) solid var(--usx-color-primary);
  outline-offset: calc(-1 * var(--usx-border-width-thick));
}
/* Use the Engineering catalogue icon footprint and center it on the title line. */
.catalogue-card-icon {
  grid-column: 1;
  grid-row: 1;
  inline-size: 1em;
  block-size: 1em;
  margin-block-start: 0.1em;
  color: var(--usx-color-on-surface);
}
.catalogue-card-icon :deep(.u-icon__glyph) { font-size: inherit; }
.catalogue-card-copy {
  grid-column: 2;
  grid-row: 1;
  display: grid;
  gap: var(--usx-spacing-xs);
  min-width: 0;
}
.catalogue-card-description { color: var(--usx-color-on-surface-muted); }
.catalogue--cards .catalogue-card {
  grid-template-columns: minmax(0, 1fr);
  text-align: center;
}
.catalogue--cards .catalogue-card-icon {
  justify-self: center;
  inline-size: 2.5rem;
  block-size: 2.5rem;
  margin: 0 0 var(--usx-spacing-xs);
  color: var(--usx-color-primary);
  background: var(--usx-color-surface-variant);
  border-radius: var(--usx-radius-sm);
}
.catalogue--cards .catalogue-card-copy { grid-column: 1; grid-row: 2; }
.catalogue--cards .catalogue-card-copy > :is(strong, .catalogue-card-description) {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
}
.catalogue--list .catalogue-card { padding-block: var(--usx-spacing-sm); }
.skill-detail { padding: var(--usx-spacing-md); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md); }
dl {
  display: grid;
  grid-template-columns: minmax(0, max-content) minmax(0, 1fr);
  gap: var(--usx-spacing-xs) var(--usx-spacing-sm);
  overflow-wrap: anywhere;
}
</style>
