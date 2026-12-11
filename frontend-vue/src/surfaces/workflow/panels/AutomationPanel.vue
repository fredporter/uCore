<template>
  <div class="wf-panel wf-zen-surface">
    <header class="wf-standard-header">
      <div>
        <p class="wf-standard-header__kicker">User Workflow</p>
        <h2>Automation</h2>
        <p>Run dependable routines without adding noise to your day.</p>
      </div>
      <button class="usx-btn wf-standard-header__action" type="button" @click="refresh"><UIcon name="refresh" /> Refresh</button>
    </header>

    <section class="wf-section" aria-label="Recipe authoring">
      <header class="wf-section-intro">
        <h4 class="wf-section-title">Recipe</h4>
        <p class="wf-muted">Validate, review, then run once. A reviewed version is immutable; editing makes a new draft.</p>
      </header>
      <CodeEditorCore v-model="draft" filename="recipe.txt" language="text" :read-only="!editable" />
      <p v-if="wf.recipeError" role="alert">{{ wf.recipeError }}</p>
      <ul v-if="wf.recipeDiagnostics.length" class="recipe-diagnostics" aria-label="Recipe diagnostics">
        <li v-for="(diag, index) in wf.recipeDiagnostics" :key="index">Line {{ diag.line }}: {{ diag.message }}</li>
      </ul>
      <div class="recipe-actions">
        <UButton variant="secondary" :disabled="wf.recipeBusy || !editable" @click="validate">Validate</UButton>
        <RouterLink class="usx-btn" :to="{ path: '/workflow', query: { tab: 'queue' } }">Queue</RouterLink>
      </div>
      <template v-if="review">
        <section class="recipe-review" aria-label="Recipe review">
          <h5>Review — {{ review.name }} v{{ review.version }}</h5>
          <p class="wf-muted">Version hash {{ review.version_hash.slice(0, 12) }}…</p>
          <p><strong>Inputs:</strong> {{ Object.entries(review.inputs).map(([k, v]) => `$${k} (${v})`).join(", ") || "none" }}</p>
          <p><strong>Outputs:</strong> {{ Object.entries(review.outputs).map(([k, v]) => `$${k} (${v})`).join(", ") || "none" }}</p>
          <ol>
            <li v-for="(step, index) in review.steps" :key="index">{{ index + 1 }}. {{ step.skill_id }} <span v-if="step.into">→ ${{ step.into }}</span></li>
          </ol>
          <p class="wf-muted">Effects: {{ effects }}</p>
        </section>
        <label class="recipe-file-pick">
          Inbox item (optional)
          <select v-model="selectedItem" :disabled="wf.recipeBusy">
            <option value="">No input file</option>
            <option v-for="item in inboxItems" :key="item.item_id" :value="item.item_id">{{ item.file_name }} — {{ item.status }}</option>
          </select>
        </label>
        <div class="recipe-actions">
          <UButton variant="primary" :disabled="wf.recipeBusy || !editable || !review" @click="saveAndRun">Save &amp; run once</UButton>
          <UButton v-if="wf.recipeRunId" variant="secondary" :disabled="wf.recipeBusy" @click="() => wf.cancelRun(wf.recipeRunId)">Cancel run</UButton>
          <UButton v-if="wf.recipeRunId" variant="secondary" :disabled="wf.recipeBusy" @click="() => wf.resumeRun(wf.recipeRunId)">Resume run</UButton>
        </div>
        <p v-if="runStatus" role="status">Run {{ wf.recipeRunId }}: {{ runStatus }}</p>
        <section class="recipe-trigger" aria-label="On file arrival trigger">
          <h5>On file arrival</h5>
          <p v-if="triggerError" role="alert">{{ triggerError }}</p>
          <p v-else-if="!triggers.length" class="wf-muted">No reviewed trigger configured for this profile.</p>
          <ul v-else class="wf-list">
            <li v-for="trigger in triggers" :key="trigger.trigger_id" class="wf-card">
              <div class="wf-card__body">
                <strong>On file arrival</strong>
                <p class="wf-card__detail">Recipe {{ trigger.recipe_version_hash.slice(0, 8) }} · {{ trigger.enabled ? 'enabled' : 'paused' }}</p>
              </div>
              <UButton variant="secondary" :disabled="triggerBusy" @click="toggleTrigger(trigger)">{{ trigger.enabled ? 'Pause' : 'Enable' }}</UButton>
            </li>
          </ul>
        </section>
      </template>
    </section>

    <div v-if="wf.loading" class="wf-state">Loading workflow automation…</div>
    <div v-else-if="wf.error && !definitions.length" class="wf-state wf-state--error">{{ wf.error }}</div>
    <section v-if="selectedDefinition" class="wf-section" role="region" aria-label="Routine details">
      <h3>{{ selectedDefinition.name }}</h3>
      <p>{{ selectedDefinition.description }}</p>
      <pre>{{ JSON.stringify(selectedDefinition.steps, null, 2) }}</pre>
      <UButton variant="secondary" @click="selectedDefinition = null">Close</UButton>
    </section>
    <template v-else>
      <section class="wf-section">
        <header class="wf-section-intro">
          <h4 class="wf-section-title">Definitions</h4>
          <p class="wf-muted">Available routines.</p>
        </header>
        <p v-if="!definitions.length" class="wf-state">No routines configured.</p>
        <div class="wf-list">
          <article
            v-for="definition in definitions"
            :key="definition.id"
            class="wf-card"
          >
            <div class="wf-card__body">
              <strong>{{ definition.name }}</strong>
              <p class="wf-card__detail">{{ definition.description || "No description" }} · {{ definition.steps.length }} steps · {{ definition.schedule || "manual" }}</p>
            </div>
            <button class="usx-btn usx-btn--ghost wf-canonical-action" type="button" :title="`Open ${definition.name}`" @click="selectedDefinition = definition"><UIcon name="view_sidebar" /></button>
          </article>
        </div>
      </section>

      <section class="wf-section">
        <header class="wf-section-intro">
          <h4 class="wf-section-title">Recent Runs</h4>
          <p class="wf-muted">Latest automation activity and outcomes.</p>
        </header>
        <div v-if="wf.workflowRuns.length" class="wf-list">
          <article v-for="run in wf.workflowRuns" :key="run.run_id" class="wf-card">
            <div class="wf-card__body">
              <strong>{{ run.workflow_name }}</strong>
              <p class="wf-card__detail">{{ run.started_at }}</p>
            </div>
            <UBadge :type="run.status === 'completed' ? 'success' : run.status === 'failed' ? 'error' : 'warning'" size="sm">
              {{ run.status }}
            </UBadge>
          </article>
        </div>
        <div v-else class="wf-state">No workflow runs recorded.</div>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink } from "vue-router";
import UBadge from "../../../skills/atoms/UBadge.vue";
import UButton from "../../../skills/atoms/UButton.vue";
import UIcon from "../../../skills/atoms/UIcon.vue";
import CodeEditorCore from "../../../skills/molecules/editor/CodeEditorCore.vue";
import { SNACKBAR_BASE } from "../../../api/base";
import { useWorkflowStore } from "../../../stores/workflow";

const STARTER_RECIPE = `RECIPE "Preview incoming document"
VERSION 1
INPUT $FILE AS inbox.item
OUTPUT $PREVIEW AS inbox.preview

STEP "Validate the original"
  USE inbox_validate
  WITH item = $FILE
  INTO $VALIDATED

STEP "Generate a local preview"
  USE inbox_preview
  WITH item = $VALIDATED
  INTO $PREVIEW
`;

const wf = useWorkflowStore();
const draft = ref(wf.recipeText || STARTER_RECIPE);
const editable = ref(true);
const selectedItem = ref("");
const inboxItems = ref<Array<{ item_id: string; file_name: string; status: string }>>([]);
const definitions = computed(() => wf.workflowDefinitions);
const selectedDefinition = ref<(typeof wf.workflowDefinitions)[number] | null>(null);
const review = computed(() => wf.recipeReview);
const effects = computed(() => review.value ? review.value.steps.map(s => s.skill_id).join(", ") : "");
const runStatus = computed(() => wf.workflowRuns.find(r => r.run_id === wf.recipeRunId)?.status || "");

watch(draft, (value) => { wf.recipeText = value; });

const triggers = ref<Array<{ trigger_id: string; workflow_id: string; recipe_version_hash: string; enabled: boolean }>>([]);
const triggerBusy = ref(false);
const triggerError = ref("");

async function loadTriggers() {
  try {
    const res = await fetch(`${SNACKBAR_BASE}/api/inbox/triggers`, { signal: AbortSignal.timeout(8000) });
    if (res.ok) {
      const data = await res.json();
      triggers.value = Array.isArray(data.triggers) ? data.triggers : [];
    }
  } catch { /* trigger controls are supplementary until a binding exists */ }
}

async function toggleTrigger(trigger: { trigger_id: string; enabled: boolean }) {
  triggerBusy.value = true;
  triggerError.value = "";
  try {
    const res = await fetch(`${SNACKBAR_BASE}/api/inbox/triggers/${encodeURIComponent(trigger.trigger_id)}/enabled`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: !trigger.enabled }),
      signal: AbortSignal.timeout(8000),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    await loadTriggers();
  } catch (e: any) {
    triggerError.value = e.message || "Trigger change failed";
  } finally { triggerBusy.value = false; }
}

async function refresh() {
  await Promise.all([wf.fetchWorkflowDefinitions(), wf.fetchWorkflowRuns()]);
  try {
    const res = await fetch(`${SNACKBAR_BASE}/api/inbox/items`, { signal: AbortSignal.timeout(8000) });
    if (res.ok) {
      const data = await res.json();
      inboxItems.value = Array.isArray(data.items) ? data.items : [];
    }
  } catch { /* inbox picker is optional context */ }
}

async function validate() {
  const ok = await wf.compileRecipe(draft.value);
  if (ok) editable.value = false;
}

async function saveAndRun() {
  if (!review.value) return;
  const workflowId = wf.recipeWorkflowId || (await wf.saveRecipeWorkflow(draft.value));
  if (!workflowId) return;
  const input: Record<string, string> = {};
  if (selectedItem.value && review.value.inputs.FILE) input.FILE = selectedItem.value;
  await wf.runRecipeOnce(workflowId, input);
}

onMounted(() => { void refresh(); void loadTriggers(); });
</script>

<style scoped>
.wf-panel { display: grid; gap: var(--usx-spacing-xl); overflow: auto; width: min(100%, 60rem); margin: 0 auto; padding: clamp(var(--usx-spacing-md), 4vw, var(--usx-spacing-2xl)); align-content: start; }
.wf-section { display: grid; gap: var(--usx-spacing-sm); padding-top: var(--usx-spacing-lg); border-top: var(--usx-border-width) solid var(--usx-color-border); }
.wf-section-title { margin: 0; }
.wf-section-intro { padding: var(--usx-spacing-sm) var(--usx-spacing-xs); }
.wf-section-intro .wf-muted { margin-top: 2px; }
.wf-muted, .wf-card p, .wf-card__meta { margin: 0; color: var(--usx-color-on-surface-muted); font-size: var(--usx-font-size-sm); }
.wf-list { display: grid; gap: var(--usx-spacing-sm); }
.wf-card { display: flex; align-items: center; justify-content: space-between; gap: var(--usx-spacing-md); min-height: 4rem; padding: var(--usx-spacing-sm) var(--usx-spacing-xs); border: 0; border-bottom: var(--usx-border-width) solid var(--usx-color-border); background: transparent; }
.wf-card__meta { display: flex; align-items: center; gap: var(--usx-spacing-sm); }
.wf-starter { color: var(--usx-color-primary); }
.recipe-diagnostics { color: var(--usx-color-warning); }
.recipe-actions { display: flex; flex-wrap: wrap; gap: var(--usx-spacing-sm); }
.recipe-review { display: grid; gap: var(--usx-spacing-xs); padding: var(--usx-spacing-sm); border: 1px solid var(--usx-color-border); border-radius: var(--usx-radius-md); }
.recipe-file-pick { display: inline-flex; gap: var(--usx-spacing-xs); align-items: center; }
</style>
